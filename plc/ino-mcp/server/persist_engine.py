#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""常驻 InoProShop 会话引擎（命令/结果文件 IPC）。

思路来自 codesys-mcp-persistent 0.7.1 的 watcher 架构（见 <WORKSPACE>/inoproshop-mcp）：
  * 常驻一个 IDE：watcher.py 起后台线程后立即返回，IDE 不退出；
  * 作业在主线程跑：se.system.execute_on_primary_thread(cb)；
  * 文件 IPC：commands/<id>.json → results/<id>.json，原子写，单飞；
  * 会话接管：MCP 重启后扫 %TEMP%\ino-mcp-persistent，认领还活着的旧会话；
  * 代码指纹（watcher.py + runner_lib.py 的 sha1 前 12 位）不一致就不接管；
  * 先握手再启动：MCP 先回 initialize，第一条作业才拉起 IDE；
  * 毒命令/超时也一定留结果，绝不留下被 1Hz 无限重试的命令文件。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid


def pid_alive(pid) -> bool:
    """进程还活着吗（Windows：OpenProcess + GetExitCodeProcess == STILL_ACTIVE）。"""
    if not pid:
        return False
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        handle = k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            k32.CloseHandle(handle)
    except Exception:
        return False


def read_json_file(path: str):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def write_json_atomic(path: str, obj) -> None:
    tmp = "%s.tmp-%s" % (path, uuid.uuid4().hex[:8])
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.flush()
        try:
            os.fsync(fh.fileno())
        except OSError:
            pass
    for _ in range(40):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(tmp, path)


class PersistentEngine:
    """一个常驻 IDE 会话的生命周期 + 作业收发。"""

    def __init__(self, config_loader, server_dir: str, server_version: str,
                 default_root: str, logger=None):
        self.config = config_loader
        self.server_dir = server_dir
        self.server_version = server_version
        self.default_root = default_root
        self.log = logger or (lambda msg: None)
        self.watcher = os.path.join(server_dir, "watcher.py")
        self.runner_lib = os.path.join(server_dir, "runner_lib.py")
        self.session = None
        self.info = None
        self.last_error = None

    # ------------------------------------------------------------ 指针/元数据
    def root(self) -> str:
        return self.config().get("persist_root") or self.default_root

    def lib_stamp(self) -> str:
        import hashlib

        h = hashlib.sha1()
        for path in (self.watcher, self.runner_lib):
            try:
                with open(path, "rb") as fh:
                    h.update(fh.read())
            except OSError:
                h.update(b"missing")
        return h.hexdigest()[:12]

    def meta(self, session: str) -> dict:
        return read_json_file(os.path.join(session, "ready.signal")) or {}

    def sessions(self) -> list:
        out = []
        try:
            names = sorted(os.listdir(self.root()))
        except OSError:
            return out
        for name in names:
            session = os.path.join(self.root(), name)
            if not os.path.isdir(session):
                continue
            meta = self.meta(session)
            if not meta:
                continue
            meta["session_dir"] = session
            meta["alive"] = pid_alive(meta.get("pid"))
            try:
                meta["age_sec"] = round(time.time() - float(meta.get("started_at") or 0), 1)
            except (TypeError, ValueError):
                meta["age_sec"] = None
            out.append(meta)
        out.sort(key=lambda m: float(m.get("started_at") or 0), reverse=True)
        return out

    @staticmethod
    def _trim(meta: dict) -> dict:
        return {k: meta.get(k) for k in ("session_dir", "pid", "profile", "lib_stamp",
                                         "started_at", "age_sec", "alive",
                                         "python_version", "server_version")}

    # ------------------------------------------------------------ 接管/启动
    def adopt(self):
        cfg = self.config()
        stamp = self.lib_stamp()
        for meta in self.sessions():
            if not meta["alive"] or meta.get("profile") != cfg["profile"]:
                continue
            if meta.get("lib_stamp") != stamp:
                continue  # 代码升级过：旧进程里是旧逻辑，不接管
            session = meta["session_dir"]
            pong = self._submit_raw(session, "__ping__", None, {}, 5.0)
            if pong.get("ok"):
                self.session = session
                self.info = meta
                self.log("adopted persistent IDE pid=%s (%s)" % (meta.get("pid"), session))
                return session
        return None

    def launch(self):
        cfg = self.config()
        session = os.path.join(
            self.root(), "s-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), uuid.uuid4().hex[:6]))
        os.makedirs(os.path.join(session, "commands"), exist_ok=True)
        os.makedirs(os.path.join(session, "results"), exist_ok=True)
        shutil.copy2(self.watcher, os.path.join(session, "watcher.py"))
        write_json_atomic(os.path.join(session, "launch.json"), {
            "server_dir": self.server_dir,
            "exe": cfg["exe"],
            "profile": cfg["profile"],
            "session_id": os.path.basename(session),
            "lib_stamp": self.lib_stamp(),
            "server_version": self.server_version,
            "created": time.time(),
        })
        args = [cfg["exe"], "--profile=%s" % cfg["profile"],
                "--runscript=%s" % os.path.join(session, "watcher.py")]
        self.log("launching persistent IDE: %s" % " ".join(args))
        flags = 0
        if os.name == "nt":
            flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
        timeout = float(cfg.get("ready_timeout_sec", 180))
        started = time.time()
        deadline = started + timeout
        while time.time() < deadline:
            meta = self.meta(session)
            if meta and pid_alive(meta.get("pid")):
                self.session = session
                self.info = meta
                self.log("persistent IDE ready pid=%s in %.1fs"
                         % (meta.get("pid"), time.time() - started))
                return session
            err = read_json_file(os.path.join(session, "error.signal"))
            if err:
                self.last_error = "watcher 启动失败：%s" % (err.get("error") or "")[:800]
                raise RuntimeError(self.last_error)
            time.sleep(0.5)
        self.last_error = "%ss 内没等到 ready.signal（%s）" % (timeout, session)
        raise RuntimeError(self.last_error)

    def ensure(self, allow_launch: bool = True):
        stamp = self.lib_stamp()
        if self.session and pid_alive((self.info or {}).get("pid")):
            if (self.info or {}).get("lib_stamp") == stamp:
                return self.session
            # runner_lib.py / watcher.py 改过：旧进程里 import 的是旧模块，必须换新会话
            self.log("lib_stamp changed: retiring session %s" % self.session)
            self.kill(self.session, "code changed (lib_stamp)")
        self.session = None
        self.info = None
        session = self.adopt()
        if session:
            return session
        if not allow_launch:
            return None
        return self.launch()

    # ------------------------------------------------------------ 命令/结果
    def _submit_raw(self, session: str, op: str, project, payload, timeout: float) -> dict:
        cid = "%s-%s" % (time.strftime("%Y%m%d%H%M%S"), uuid.uuid4().hex[:8])
        cmd_path = os.path.join(session, "commands", cid + ".json")
        res_path = os.path.join(session, "results", cid + ".json")
        write_json_atomic(cmd_path, {
            "id": cid, "op": op, "project": project, "payload": payload or {},
            "timeout_sec": timeout, "created": time.time(),
        })
        deadline = time.time() + timeout
        interval = 0.02
        while time.time() < deadline:
            data = read_json_file(res_path)
            if isinstance(data, dict):
                try:
                    os.remove(res_path)
                except OSError:
                    pass
                return data
            time.sleep(interval)
            interval = min(interval * 1.5, 0.25)
        try:
            os.remove(cmd_path)
        except OSError:
            pass
        return {"ok": False, "timeout": True,
                "error": "常驻 IDE 命令超时（%ss，session=%s）" % (timeout, session)}

    def submit(self, op: str, project, payload=None, timeout=None) -> dict:
        cfg = self.config()
        timeout = float(timeout or cfg.get("command_timeout_sec") or cfg.get("timeout_sec", 600))
        started = time.time()
        try:
            session = self.ensure()
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            return {"ok": False, "engine": "persistent", "engine_error": True,
                    "error": "常驻 IDE 没起来：%s" % exc}
        if not session:
            return {"ok": False, "engine": "persistent", "engine_error": True,
                    "error": "没有可用的常驻 IDE（auto launch 关着）"}
        data = self._submit_raw(session, op, project, dict(payload or {}), timeout)
        data["engine"] = "persistent"
        data["session_dir"] = session
        if data.get("timeout"):
            self.kill(session, "command timeout")
            data.update({"ok": False, "engine_error": True,
                         "next_step": "卡住的常驻 IDE 已被杀掉；下次调用会自动重起一个。"})
            return data
        data["elapsed_sec"] = round(time.time() - started, 1)
        return data

    def kill(self, session=None, why: str = "") -> None:
        session = session or self.session
        if not session:
            return
        pid = self.meta(session).get("pid")
        if pid:
            self.log("killing persistent IDE pid=%s (%s)" % (pid, why))
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                               capture_output=True, timeout=20)
            except Exception:
                pass
        if session == self.session:
            self.session = None
            self.info = None

    def shutdown(self, wait: float = 25.0) -> dict:
        session = self.session
        if not session or not pid_alive((self.info or {}).get("pid")):
            self.session = None
            self.info = None
            return {"ok": True, "already_stopped": True}
        try:
            with open(os.path.join(session, "terminate.signal"), "w", encoding="utf-8") as fh:
                fh.write("stop")
        except OSError:
            pass
        deadline = time.time() + wait
        while time.time() < deadline:
            if not pid_alive((self.info or {}).get("pid")):
                self.session = None
                self.info = None
                return {"ok": True, "session_dir": session}
            time.sleep(0.3)
        self.kill(session, "shutdown timeout")
        return {"ok": True, "forced": True, "session_dir": session}

    def status(self) -> dict:
        cfg = self.config()
        ready = bool(self.session and pid_alive((self.info or {}).get("pid")))
        return {
            "ok": True,
            "mode": cfg.get("mode", "persistent"),
            "ready": ready,
            "session_dir": self.session,
            "pid": (self.info or {}).get("pid"),
            "profile": cfg["profile"],
            "persist_root": self.root(),
            "lib_stamp": self.lib_stamp(),
            "ready_timeout_sec": cfg.get("ready_timeout_sec", 180),
            "command_timeout_sec": cfg.get("command_timeout_sec") or cfg.get("timeout_sec"),
            "sessions": [self._trim(m) for m in self.sessions()],
        }

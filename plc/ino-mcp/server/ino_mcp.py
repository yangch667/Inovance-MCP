#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""InoProShop MCP server（stdio JSON-RPC 2.0）

设计原则（来自 InoProShop_避坑手册）：
  * IDE 可以一直开着：所有「读」都在副本上做，绝不碰正被打开的原件；
  * 默认常驻一个 InoProShop（watcher.py + 命令/结果文件 IPC），作业跑在它里面；
    常驻起不来时自动退回「每次起一个实例跑 runner.py」的 headless 通道；
  * 写/编译默认也走副本，除非调用方明确要求 in_place 且原件没被占用。

工具（共 23 个；以 TOOLS 为准）：
  ino_read_project / ino_write_pou / ino_build / ino_list_templates / ino_open_project
  ino_scaffold / ino_netcfg / ino_install_device / ino_set_tasks / ino_export_native
  ino_native_ladder / ino_bus_order / ino_form / ino_devices / ino_frame / ino_template
  ino_connect / ino_download / ino_read_variable / ino_write_variable
  ino_monitor_variables / ino_eval / ino_ide

行为约定：
  * ino_build / ino_frame / ino_scaffold / ino_template 的顶层 ok 由编译结果决定：
    build.errors>0 或 errors=None 一律 ok=False，并给出 build_errors/build_warnings/build_ok；
    未执行 build 的作业不加这个判定。
  * ino_read_variable 的 STRING/WSTRING 另给 value_text（已去首尾单引号）与 quoted；value/raw 保持原始字面量。
    stable=true 连读两次（约 0.5 s 间隔）并返回 stable/samples；ino_monitor_variables 的 warnings 会提示首帧可能过渡。
  * ino_write_variable 默认 write_mode='write'（set_prepared_value+write_prepared_values，非强制写入值）；
    显式 write_mode='force' 时回包带 warning。ino_monitor_variables 返回 frame_ms / actual_interval_ms 等采样统计。
  * 0.6.1 起：ino_write_pou / ino_set_tasks 默认 mode=copy（原件不改）；ino_download 先过 build gate
    （同工程 ino_build 成功且工程文件未变），下载成功附 post_check；要强制跳过传 skip_build_gate=true。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import uuid

import persist_engine
import native_ladder_lib

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")


def load_cfg() -> dict:
    """每次用到都重读 config.json —— 加型号模板不必重启 MCP 进程。"""
    with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


CFG = load_cfg()
EXE = CFG["exe"]
PROFILE = CFG["profile"]
JOB_ROOT = CFG["job_root"]
TIMEOUT = int(CFG.get("timeout_sec", 180))
RUNNER = os.path.join(HERE, "runner.py")
WATCHER = os.path.join(HERE, "watcher.py")
RUNNER_LIB = os.path.join(HERE, "runner_lib.py")
PERSIST_DEFAULT_ROOT = os.path.join(tempfile.gettempdir(), "ino-mcp-persistent")

SERVER_NAME = "inoproshop"
SERVER_VERSION = "0.6.1"
PROTOCOL = "2024-11-05"


def log(msg: str) -> None:
    sys.stderr.write("[ino-mcp] %s\n" % msg)
    sys.stderr.flush()


# 常驻 IDE 引擎（默认通道）；起不来时 run_job 会退回一次性 headless。
PERSIST = persist_engine.PersistentEngine(
    config_loader=load_cfg,
    server_dir=HERE,
    server_version=SERVER_VERSION,
    default_root=PERSIST_DEFAULT_ROOT,
    logger=log,
)


def is_locked(project: str) -> bool:
    return os.path.exists(project + ".~u")


# ------------------------------------------------------- build gate (0.6.1)
# 只有「同工程、ino_build 通过、工程文件没再变」才允许 ino_download。
# 记录落盘：MCP 重启后仍有效（状态文件放 server 目录，不在 JOB_ROOT 下）。

BUILD_GATE_PATH = os.path.join(HERE, "build_gate_state.json")


def _proj_key(project: str) -> str:
    return os.path.normcase(os.path.abspath(project))


def _load_build_gate() -> dict:
    try:
        with open(BUILD_GATE_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_build_gate(data: dict) -> None:
    try:
        tmp = BUILD_GATE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, BUILD_GATE_PATH)
    except Exception:
        log("build gate state write failed: %s" % traceback.format_exc())


def _file_fingerprint(path: str) -> dict:
    try:
        st = os.stat(path)
        return {"mtime_ns": st.st_mtime_ns, "size": st.st_size}
    except OSError:
        return {}


def _record_build_attempt(project: str, res: dict, mode: str = "compile") -> None:
    gate = _load_build_gate()
    rec = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "ok": bool(res.get("ok")),
        "build_errors": res.get("build_errors"),
        "build_warnings": res.get("build_warnings"),
        "mode": mode,
    }
    rec.update(_file_fingerprint(project))
    gate[_proj_key(project)] = rec
    _save_build_gate(gate)


def _build_gate_check(project: str) -> tuple[bool, str]:
    rec = _load_build_gate().get(_proj_key(project))
    if not rec:
        return False, ("ino_download 被 build gate 拦下：这个工程还没有 ino_build 成功记录。"
                       "先 ino_build(project=...)（默认编译副本、不动原件）；"
                       "确定要跳过就显式传 skip_build_gate=true。")
    if not rec.get("ok"):
        return False, ("ino_download 被 build gate 拦下：最近一次 ino_build 未通过"
                       "（build_errors=%s）。修好再 build；要强制跳过传 skip_build_gate=true。"
                       % rec.get("build_errors"))
    if rec.get("mode") == "check":
        return False, ("ino_download 被 build gate 拦下：最近一次 ino_build 只是 check_only 检查，"
                       "不是 compile 编译。用默认 ino_build 再跑一次；要强制跳过传 skip_build_gate=true。")
    fp = _file_fingerprint(project)
    if fp.get("mtime_ns") != rec.get("mtime_ns") or fp.get("size") != rec.get("size"):
        return False, ("ino_download 被 build gate 拦下：工程在最近一次 ino_build 之后变过"
                       "（mtime/size 不一致）。先重新 ino_build；要强制跳过传 skip_build_gate=true。")
    return True, "build gate OK：ino_build 通过（%s），工程文件未变。" % rec.get("ts")


# ------------------------------------------------------------- 单实例互斥
# 一次只允许一个 InoProShop 作业在跑：两个实例抢同一个 profile 容易互相干扰。

LOCK_PATH = os.path.join(JOB_ROOT, "_busy.lock")
LOCK_WAIT = 40


def acquire_lock(wait: int = LOCK_WAIT) -> bool:
    started = time.time()
    while True:
        try:
            fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, ("%d %s" % (os.getpid(), time.time())).encode())
            os.close(fd)
            return True
        except FileExistsError:
            try:
                age = time.time() - os.path.getmtime(LOCK_PATH)
            except OSError:
                age = 0
            if age > TIMEOUT + 90:  # 上一个作业异常退出，锁过期
                try:
                    os.remove(LOCK_PATH)
                except OSError:
                    pass
                continue
            if time.time() - started > wait:
                return False
            time.sleep(0.5)
        except OSError:
            return False


def release_lock() -> None:
    try:
        os.remove(LOCK_PATH)
    except OSError:
        pass


def resolve_template(spec: str | None) -> str:
    cfg = load_cfg()
    if not spec:
        return cfg.get("default_template", "")
    tpl = cfg.get("templates", {})
    if spec in tpl:
        return tpl[spec].get("path", "")
    return spec


PACKAGE_ROOT = os.path.join(os.path.dirname(HERE), "templates")


def resolve_package(spec) -> str:
    """程序模板包：program-v1 / 绝对路径 / 「无」。返回包目录（含 manifest.json），找不到返回空串。"""
    s = (spec or "").strip()
    if not s or s.lower() in ("无", "none", "null", "-"):
        return ""
    cand = s
    if not os.path.isabs(cand) and not ("/" in cand or "\\" in cand):
        cand = os.path.join(PACKAGE_ROOT, s)
    if not os.path.isdir(cand) or not os.path.exists(os.path.join(cand, "manifest.json")):
        return ""
    return os.path.abspath(cand)


# --------------------------------------------------------------- job runner


def run_job(op: str, project: str, payload: dict | None = None, keep_dir: bool = True) -> dict:
    """带互斥的作业入口：默认走常驻 IDE，起不来再退回一次性 headless。"""
    if not acquire_lock():
        return {
            "ok": False,
            "busy": True,
            "error": "另一个 InoProShop 作业还在跑（锁 %s 未释放），等它结束再试。" % LOCK_PATH,
        }
    try:
        cfg = load_cfg()
        op_name = str(op)
        # online/eval 依赖 watcher 进程里的同一个工程句柄与登录态，
        # headless 每次都是新 IDE，回退过去只会得到「看起来成功但马上断开」
        # 的假结果，所以这两类作业明确拒绝回退。
        if op_name in ("online", "eval") and cfg.get("mode", "persistent") != "persistent":
            return {
                "ok": False,
                "error": "%s 需要常驻 IDE（config mode=persistent）；headless 不在线状态无法保持。" % op_name,
                "next_step": "把 config.json 的 mode 改成 persistent，重启 MCP 后再试。",
            }
        if cfg.get("mode", "persistent") == "persistent":
            res = PERSIST.submit(op, project, payload)
            if res.get("ok") or not res.get("engine_error") or not cfg.get("fallback_headless", True):
                return _gate_build_result(op_name, res)
            if op_name in ("online", "eval"):
                res["fallback_disabled"] = True
                res["next_step"] = (
                    "常驻 IDE 没起来（%s）。在线调试/eval 不能用 headless 回退："
                    "先 ino_ide(action='launch')，或 ino_ide(action='status') 看会话状态。"
                    % res.get("error"))
                return res
            log("常驻通道不可用，退回 headless：%s" % res.get("error"))
            head = _run_job(op, project, payload, keep_dir)
            head["fallback_from"] = "persistent"
            head["persistent_error"] = res.get("error")
            return _gate_build_result(op_name, head)
        return _gate_build_result(op_name, _run_job(op, project, payload, keep_dir))
    finally:
        release_lock()


# ops 的 data 里带 build 汇总的作业：脚本跑完不等于编译通过。
_BUILD_OPS = frozenset(("build", "scaffold", "frame", "template"))


def _build_summary(res: dict) -> dict | None:
    """取作业结果里的 build 汇总；没有就是 None。"""
    data = res.get("data")
    if not isinstance(data, dict):
        return None
    build = data.get("build")
    if isinstance(build, dict):
        return build
    if "errors" in data and "warnings" in data:
        return data
    return None


def _gate_build_result(op: str, res: dict) -> dict:
    """顶层 ok 必须反映编译结果：errors>0 / errors=None 都不算成功。

    之前 watcher.py 只看脚本是否抛异常，op_build/op_frame 编译有错误仍 ok=True；
    调用方只看 ok 会误判。这里把 build.errors/warnings 提为顶层字段，并把
    带编译的实际构建作业按 errors==0 判 ok（未执行 build 的作业不动）。
    """
    if not res.get("ok") or str(op) not in _BUILD_OPS:
        return res
    build = _build_summary(res)
    if build is None:
        return res
    errors = build.get("errors")
    warnings = build.get("warnings")
    res["build_errors"] = errors
    res["build_warnings"] = warnings
    if "build_result" in build:
        res["build_result"] = build.get("build_result")
    if errors is None:
        res["ok"] = False
        res["error"] = ("编译结果未能确认（build.errors=None）：可能没有拿到编译消息类别，"
                         "不能当作编译通过。看 data.build.messages；必要时重跑 ino_build。")
        res.setdefault("build_ok", False)
        return res
    try:
        err_n = int(errors)
    except (TypeError, ValueError):
        err_n = None
    res["build_ok"] = (err_n == 0)
    if err_n != 0:
        msgs = build.get("messages") or []
        preview = "\n".join([str(m) for m in msgs[:5]])
        res["ok"] = False
        res["error"] = ("编译未通过：%s 个错误，%s 个警告%s" % (
            errors, warnings, "\n" + preview if preview else ""))
    return res


def _run_job(op: str, project: str, payload: dict | None = None, keep_dir: bool = True) -> dict:
    """起一个 InoProShop 实例，跑一条作业，返回 result.json 的内容。"""
    payload = dict(payload or {})
    stamp = time.strftime("%Y%m%d-%H%M%S")
    job_dir = os.path.join(JOB_ROOT, "%s-%s-%s" % (stamp, op, uuid.uuid4().hex[:6]))
    os.makedirs(job_dir, exist_ok=True)

    for src in (RUNNER, RUNNER_LIB):
        shutil.copy2(src, os.path.join(job_dir, os.path.basename(src)))
    job = {"op": op, "project": project}
    job.update(payload)
    with open(os.path.join(job_dir, "job.json"), "w", encoding="utf-8") as fh:
        json.dump(job, fh, ensure_ascii=False, indent=2)

    args = [EXE, '--profile=%s' % PROFILE, '--runscript=%s' % os.path.join(job_dir, "runner.py")]
    started = time.time()
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    result_path = os.path.join(job_dir, "result.json")
    deadline = started + TIMEOUT
    try:
        while time.time() < deadline:
            if os.path.exists(result_path):
                # 结果已落盘，给 IDE 一点时间自然退出
                for _ in range(20):
                    if proc.poll() is not None:
                        break
                    time.sleep(0.25)
                break
            if proc.poll() is not None:
                break
            time.sleep(0.4)
    finally:
        if proc.poll() is None:
            log("timeout after %ss, killing pid=%s" % (TIMEOUT, proc.pid))
            proc.kill()
            try:
                proc.wait(timeout=10)
            except Exception:
                pass

    elapsed = round(time.time() - started, 1)
    if not os.path.exists(result_path):
        tail = ""
        logf = os.path.join(job_dir, "runner.log")
        if os.path.exists(logf):
            with open(logf, "r", encoding="utf-8", errors="replace") as fh:
                tail = fh.read()[-1500:]
        return {
            "ok": False,
            "error": "no result.json (elapsed %ss). runner.log tail:\n%s" % (elapsed, tail),
            "job_dir": job_dir,
        }

    with open(result_path, "r", encoding="utf-8") as fh:
        out = json.load(fh)
    out["elapsed_sec"] = elapsed
    out["job_dir"] = job_dir
    if not keep_dir:
        shutil.rmtree(job_dir, ignore_errors=True)
    return out


def stage_copy(project: str, tag: str = "shadow") -> tuple[str, str]:
    """把工程复制到临时目录（同盘，快），返回 (副本路径, 临时目录)。

    副本放在 _jobs 里而不是原件旁边，避免 .opt/.autosave/.projectbackup 污染用户目录。
    """
    stage_dir = os.path.join(JOB_ROOT, "_stage", "%s-%s" % (tag, uuid.uuid4().hex[:8]))
    os.makedirs(stage_dir, exist_ok=True)
    dst = os.path.join(stage_dir, os.path.basename(project))
    shutil.copy2(project, dst)
    return dst, stage_dir


def drop_stage(stage_dir: str) -> None:
    shutil.rmtree(stage_dir, ignore_errors=True)


# ------------------------------------------------------------------- tools

TOOLS = [
    {
        "name": "ino_read_project",
        "description": (
            "读取 InoProShop 工程：返回工程树（设备/应用/任务）和每个 POU 的声明与实现原文。"
            "始终在副本上读取，因此工程正被 IDE 打开也能用。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "xxx.project 的完整路径"},
                "with_source": {"type": "boolean", "default": True, "description": "是否带 POU 源码"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "ino_write_pou",
        "description": (
            "写入 POU 的声明/实现（不存在则新建）。写完会回读校验。"
            "默认 mode=copy：改副本并返回新路径（原件不改，*.edited-HHMMSS.project）；"
            "mode=in_place 才改原件（要求原件没被 IDE 打开，遇到 .~u 锁会被拒绝）。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "pous": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "declaration": {"type": "string"},
                            "implementation": {"type": "string"},
                            "pou_type": {"type": "string", "enum": ["Program", "FunctionBlock", "Function"]},
                        },
                        "required": ["name"],
                    },
                },
                "mode": {"type": "string", "enum": ["in_place", "copy"], "default": "copy"},
            },
            "required": ["project", "pous"],
        },
    },
    {
        "name": "ino_build",
        "description": (
            "编译工程并把编译消息（含错误/警告数）返回。默认在副本上编译，不动原件。"
            "默认走「编译」（generate_code，会真生成代码，报错最全）；check_only=true 走「检查」（快，不生成代码）。"
            "注意：两种方式都只检查**从任务可达**的代码，没挂进任务的 POU 会被跳过——此时返回 ok=false 并在 error 里点名。"
            "顶层 ok 现在也包含编译结果：build.errors>0 或 errors=None → ok=false；同时返回 build_ok/build_errors/build_warnings。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "check_only": {"type": "boolean", "default": False, "description": "true=只「检查」（build，快）；默认「编译」（generate_code）"},
                "rebuild": {"type": "boolean", "default": True, "description": "兼容旧参数；false 等价 check_only=true"},
                "allow_unchecked": {"type": "boolean", "default": False, "description": "true=即使有 POU 没挂进任务也报 ok（默认 false，硬门槛）"},
                "in_place": {"type": "boolean", "default": False},
            },
            "required": ["project"],
        },
    },
    {
        "name": "ino_list_templates",
        "description": "列出可用于 ino_scaffold 的工程模板（名称、PLC 型号、路径、说明）和默认模板。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ino_open_project",
        "description": (
            "用 InoProShop 打开一个工程（给人看结果用），会新起一个 IDE 窗口。"
            "wait_seconds>0 时等若干秒后自动关闭（测试用）。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "wait_seconds": {"type": "number", "default": 0},
            },
            "required": ["project"],
        },
    },
    {
        "name": "ino_scaffold",
        "description": (
            "从模板工程克隆出一个新工程：拷贝 → 重命名设备 → 写入 POU（可选）→ 编译校验。"
            "目标路径为 <dir>/<name>/<name>.project。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "新工程名"},
                "dir": {"type": "string", "description": "放在哪个目录下"},
                "template": {"type": "string", "description": "模板名（见 ino_list_templates）或 .project 路径，缺省用 config 的 default_template"},
                "pous": {"type": "array", "items": {"type": "object"}},
                "build": {"type": "boolean", "default": True},
                "tasks": {
                    "type": "array",
                    "description": "显式指定任务周期：[{name, interval, priority?}]，interval 用 't#2ms' 这种 IEC 时间；缺省用 config.task_defaults",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "interval": {"type": "string"},
                            "priority": {"type": "string"},
                        },
                        "required": ["name"],
                    },
                },
                "task_defaults": {
                    "type": "boolean", "default": True,
                    "description": "true（默认）= 套 config.task_defaults（ETHERCAT/ETHERCAT_C 2ms、MainTask 20ms）；只对存在的任务生效",
                },
            },
            "required": ["name", "dir"],
        },
    },
    {
        "name": "ino_netcfg",
        "description": (
            "按计划建 EtherCAT 网络组态：建主站 → 按列表顺序加从站 → 给伺服轴改名（驱动器名/电机名）。"
            "只动设备树，不碰 POU/任务。"
            "【顺序】新建工程时 **slaves 的数组顺序 = add 顺序 = IDE 树顺序 = 总线顺序**"
            "（2026-11-12 实测：新加 4 从站后树里顺序与传入顺序完全一致）——所以**按物理总线顺序传 slaves** 就对了。"
            "只有工程此前被人手工拖过，树顺序才会与插入顺序不同；用 ino_bus_order 复核。"
            "默认 in_place（要求工程没被 IDE 占用）；mode=copy 改副本并返回新路径；verify_only=true 只回读。"
            "rebuild=true 先删同名从站再重加——注意 dev.remove() 对部分从站会抛 NullReference，不建议用它改顺序。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "master": {
                    "type": "object",
                    "description": "缺省 ETHERCAT / 64 / 0000 1002 / 3.5.11.10（EtherCAT Master SoftMotion）",
                    "properties": {
                        "name": {"type": "string"},
                        "type": {"type": "integer"},
                        "id": {"type": "string"},
                        "version": {"type": "string"},
                    },
                },
                "slaves": {
                    "type": "array",
                    "description": "顺序 = 插入顺序（不是总线顺序；总线顺序请在 IDE 树里核对/拖动）；伺服给 motor（改轴名），非伺服不填",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "type": {"type": "integer", "description": "EtherCAT 从站=65"},
                            "id": {"type": "string", "description": "<vendor>_<product><revision>"},
                            "version": {"type": "string", "description": "Revision=16#<revision>"},
                            "motor": {"type": "string", "description": "电机名（伺服才填，会重命名自动生成的 Axis）"},
                        },
                        "required": ["name", "type", "id", "version"],
                    },
                },
                "rebuild": {"type": "boolean", "default": False},
                "verify_only": {"type": "boolean", "default": False},
                "mode": {"type": "string", "enum": ["in_place", "copy"], "default": "in_place"},
                "device_files": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "建网络前先装进设备仓库的设备描述（CODESYS <DeviceDescription>，即 device.xml）。ESI 装不了，见 ino_install_device。",
                },
                "tasks": {
                    "type": "array",
                    "description": "建完网络顺手设置任务周期（ETHERCAT 任务此时才存在）；缺省套 config.task_defaults",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "interval": {"type": "string"},
                            "priority": {"type": "string"},
                        },
                        "required": ["name"],
                    },
                },
                "task_defaults": {"type": "boolean", "default": True},
            },
            "required": ["project"],
        },
    },
    {
        "name": "ino_install_device",
        "description": (
            "把设备描述装进 InoProShop **设备仓库**（全局设置，不改任何工程）。"
            "files 只接受 CODESYS 设备描述（根节点 `<DeviceDescription>`，即 Repository\\Devices\\<type>\\<id>\\<ver>\\device.xml`）；"
            "**ESI（根节点 `<EtherCATInfo>`）装不了** —— CODESYS 的 ESI 转换器只挂在 IDE「工具 → 设备存储库 → 安装」里："
            "在那台机器上装一次，拿到生成的 device.xml，再用本工具批量装到别的机器。"
            "check 传 `[{name,type,id,version}]` 时只查在不在，返回 present/missing，不落地任何东西。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string"}, "description": "设备描述文件（device.xml）路径列表"},
                "check": {
                    "type": "array",
                    "description": "要检查是否存在仓库里的设备",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "type": {"type": "integer"},
                            "id": {"type": "string"},
                            "version": {"type": "string"},
                        },
                        "required": ["type", "id", "version"],
                    },
                },
            },
        },
    },
    {
        "name": "ino_set_tasks",
        "description": (
            "改现有工程的任务周期/优先级（只动任务配置，不动 POU）。"
            "tasks = [{name, interval, priority?}]，interval 用 IEC 时间字面量（'t#2ms'、't#20ms'）。"
            "2026-11-12 实测：脚本赋值 + 保存 + 重开保持。默认 mode=copy（改副本并返回新路径）；"
            "mode=in_place 才改原件（要求工程没被 IDE 占用）。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "tasks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "interval": {"type": "string"},
                            "priority": {"type": "string"},
                        },
                        "required": ["name"],
                    },
                },
                "mode": {"type": "string", "enum": ["in_place", "copy"], "default": "copy"},
            },
            "required": ["project", "tasks"],
        },
    },
    {
        "name": "ino_export_native",
        "description": (
            "把工程里的对象导出成 CODESYS **native XML**，并给出每个网络用了哪些盒子（`BoxType`）。"
            "用途：**读 LD/FBD/CFC 的实现**——它们的 `textual_implementation` 是空串，只能走这条路"
            "（`export_xml` 在这个 profile 上会报「没有为该对象定义无参数的构造函数」，别用）。"
            "默认在副本上做，不动原件；export 结果落在 `<工程目录>\\_exports\\<工程名>\\`。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "要导出的对象名（POU / 动作 / FB，名字和 IDE 里一致）",
                },
                "out_dir": {"type": "string", "description": "导出目录，缺省 <工程目录>\\_exports\\<工程名>"},
                "summary": {"type": "boolean", "default": True, "description": "顺带解析网络摘要（标题/注释/盒子类型）"},
            },
            "required": ["project", "names"],
        },
    },
    {
        "name": "ino_native_ladder",
        "description": (
            "把 LD/FBD 的 CODESYS native XML（.native）渲染成**每线圈一行**的文字梯形图："
            "触点/串并联、置位 S/复位 R、盒子引脚与 MOVE 的 OUT 目标都会画出来，并带元素计数自检"
            "（渲染数必须等于 XML，否则 ok=false 并列出漏渲染触点）。"
            "入参给 file（现成 .native，最快），或 project + names（没导出就先自动导出，慢约 50s）。"
            "只读；只处理 LD/FBD（ST/CFC 没有 NetworkList）。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "file": {"type": "string", "description": "现成 .native 文件路径"},
                "project": {"type": "string", "description": ".project 路径（与 names 搭配）"},
                "names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "要渲染的对象名（POU / 动作 / FB，名字和 IDE 里一致）",
                },
                "networks": {"type": "string", "description": "可选：逗号分隔的网络序号，如 6,7,12；缺省全部"},
                "max_lines": {"type": "integer", "default": 400, "description": "返回文本最多行数（0=不限）；完整内容用 out_file 落盘"},
                "out_file": {"type": "string", "description": "可选：把完整结果写入这个文件（UTF-8）"},
            },
        },
    },
    {
        "name": "ino_bus_order",
        "description": (
            "读 IDE 设备树里的**总线顺序**（UI Automation 读窗口，不碰工程文件、不需要前台/独占）。"
            "前提：InoProShop 已经打开这个工程。"
            "返回 bus_order = 从站名字按树里显示顺序；传 expected 就比对，返回 matches + 逐位置 diff。"
            "为什么需要它：ino_netcfg 只能保证**插入顺序**，总线顺序由 IDE 树决定，两者可能不同。"
            "顺序不对就在 IDE 里拖（人拖 2 秒），Ctrl+S 后再跑一次本工具确认。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "要核对的工程（按窗口标题定位 IDE 实例）"},
                "master": {"type": "string", "default": "ETHERCAT", "description": "主站设备名"},
                "expected": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "期望的总线顺序（比如 ino_netcfg 返回的 insert_order，或工艺要求的物理顺序）",
                },
            },
            "required": ["project"],
        },
    },
    {
        "name": "ino_form",
        "description": (
            "生成/刷新「新工程 · 框架配置表」xlsx v2（纯标准库写，不依赖 openpyxl）："
            "填表说明 + 01_工程信息 + 02_工位表 + 03_轴表 + 04_IO表 + 05_气缸表 + 06_通讯选项 + 07_ECT网络节点。"
            "03_轴表只列识别信息，轴参数（单位换算/软限位/回零/PDO）在 IDE 里填、不进表。"
            "默认 30 工位；随后用 ino_frame(form=...) 生成工程。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "out": {"type": "string", "description": "输出 xlsx 路径"},
                "stations": {"type": "integer", "default": 30, "description": "工位行数"},
                "axes": {"type": "integer", "default": 30, "description": "轴行数"},
                "overwrite": {"type": "boolean", "default": False},
            },
            "required": ["out"],
        },
    },
    {
        "name": "ino_devices",
        "description": "列出设备仓库里能被 ino_frame 解析的型号（OrderNumber → type/id/version），可按 query 过滤；refresh=true 重扫仓库。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "型号关键字（不区分大小写）"},
                "refresh": {"type": "boolean", "default": False, "description": "强制重扫设备仓库"},
            },
        },
    },
    {
        "name": "ino_frame",
        "description": (
            "按框架配置生成新工程：拷贝模板 → 套程序模板包（默认 program-v1）→ 建 EtherCAT 网络/丢设备"
            " → 挂任务 → 编译验收。工位来源：form=框架配置表.xlsx，或 station_list=[{no,cn,en}]。"
            "程序模板包填「无」时退回旧框架骨架（UM/EM/CM/FC 分层 + POU100 系列）。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "新工程名"},
                "dir": {"type": "string", "description": "放哪个目录（会建 <dir>/<name>/）"},
                "template": {"type": "string", "description": "模板名或 .project 路径"},
                "form": {"type": "string", "description": "xlsx 配置表路径（读 01_工程信息 + 02_工位表）"},
                "station_list": {"type": "array", "description": "直接给工位：[{no,cn,en}]；与 form 二选一",
                                 "items": {"type": "object"}},
                "unit": {"type": "string", "description": "设备单元名，生成 100_<unit>；缺省取表里“设备单元名”或 设备1"},
                "attach_task": {"type": "string", "default": "MainTask", "description": "挂到哪个任务"},
                "build": {"type": "boolean", "default": True, "description": "生成后编译验收"},
                "with_network": {"type": "boolean", "default": True,
                                 "description": "07_ECT网络节点有内容时是否真的建 EtherCAT 网络（false=只建框架）"},
                "package": {"type": "string",
                            "description": "程序模板包（program-v1 / 包目录 / 「无」=旧框架骨架）；缺省读 01_工程信息「程序模板包」，再缺省 program-v1"},
            },
            "required": ["name", "dir"],
        },
    },
    {
        "name": "ino_template",
        "description": (
            "把程序模板包（ino-mcp/templates/<包名>，如 program-v1）套进已有工程："
            "建 01_Variables/02_FB/03_FC → 写基础对象 → 每个工位展开一份 GVL_EMnn + EMnn_<英文名> → "
            "按 manifest 挂任务 →（默认改副本）编译。只写 IEC 程序，不碰设备树/轴参数。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "已有 .project 路径"},
                "package": {"type": "string", "default": "program-v1", "description": "包名、包目录绝对路径，或「无」"},
                "stations": {"type": "array", "description": "[{no,name}]；不传就按 form 的 02_工位表生成 EMnn_<英文名>",
                             "items": {"type": "object"}},
                "form": {"type": "string", "description": "xlsx 配置表路径（读 02_工位表）"},
                "mode": {"type": "string", "enum": ["copy", "in_place"], "default": "copy",
                         "description": "copy=改副本并另存 <名>.tpl-HHMMSS.project；in_place=改原件"},
                "overwrite": {"type": "boolean", "default": True, "description": "同名对象已存在时覆盖"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "ino_connect",
        "description": (
            "在线连接（只在常驻 IDE 内有效）：action=connect 打开工程并 login(Try)；"
            "disconnect 注销并关闭工程句柄；status 查当前登录态。登录后 ino_read_variable / "
            "ino_write_variable / ino_monitor_variables 复用同一个 online application，不会反复打开工程。"
            "有实物时传 ip（设备 IP），会先设网关地址并扫描解析节点；模拟器不用 ip。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["connect", "disconnect", "status"],
                           "default": "status", "description": "要做的动作"},
                "project": {"type": "string", "description": "工程 .project 路径（connect 必填）"},
                "ip": {"type": "string", "description": "PLC 的 IP（如 <PLC_IP>）；模拟器不填"},
                "gateway": {"type": "string", "default": "Gateway-1", "description": "网关名"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "ino_download",
        "description": (
            "登录并下载程序。mode=auto 先 Try（在线修改，失败自动回落 Force 全下载）；"
            "online_change 只做在线修改（Never，失败直接报错）；full 强制全下载（Force）。"
            "下载成功后会尝试 create_boot_application。只在常驻 IDE 内有效。"
            "0.6.1 起有 build gate：同一个工程必须先 ino_build 通过（compile 且工程文件未变），否则拒绝；"
            "下载成功后自动回读 status 附 post_check（ok=true 才表示 state=run）。"
            "确定要绕过 gate 时显式传 skip_build_gate=true。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "工程 .project 路径"},
                "mode": {"type": "string", "enum": ["auto", "online_change", "full"],
                         "default": "auto", "description": "下载策略"},
                "ip": {"type": "string", "description": "PLC 的 IP；不填沿用工程里已设置的地址"},
                "gateway": {"type": "string", "default": "Gateway-1", "description": "网关名"},
                "skip_build_gate": {"type": "boolean", "default": False,
                                    "description": "true=显式跳过 build gate（先想清楚：没通过 ino_build 就下载）"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "ino_read_variable",
        "description": (
            "读一个在线变量。路径用 GVL_Name.var / PRG_Name.var（不要加 Application. 前缀），"
            "结构体成员可 a.b[0].c。需要先 ino_connect 或 ino_download 登录。"
            "STRING/WSTRING 的 value/raw 保留原始单引号字面量；剥壳后的文本看 value_text（quoted=true 表示原值带引号）。"
            "stable=true：隔约 0.5 s 连读两次并比较，顶层返回 stable（是否一致）与 samples（两次采样）；"
            "刚切换状态的第一次读可能混旧值，作判据时传 stable=true 或改用 ino_monitor_variables。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "工程 .project 路径（用于校验会话）"},
                "path": {"type": "string", "description": "变量路径，如 GVL_Main.xRun"},
                "stable": {"type": "boolean", "default": False,
                           "description": "true=连读两次（约 0.5 s 间隔）并返回 stable/samples；状态切换后判值用"},
            },
            "required": ["project", "path"],
        },
    },
    {
        "name": "ino_write_variable",
        "description": (
            "写一个在线变量。InoProShop/CODESYS 没有直接 write_value：用 set_prepared_value + "
            "force_prepared_values，写完变量会被 FORCE 冻结（值为新值，直到 unforce 或重启 runtime）。"
            "unforce=true 会在写后尝试 set_unforce_value(path)（不是所有版本都有）。"
            "value 按 IEC 字面量传：TRUE/FALSE、123、'abc'。"
            "write_mode='write' 走 set_prepared_value + write_prepared_values（非强制写入值，"
            "PLC 程序后续可自行写回；验证按钮位自复位/状态机用这个）。"
            "0.6.1 起默认 write_mode='write'；force 必须显式传，回包会带 warning：FORCE 会盖住程序写回，"
            "unforce 只解除强制、不会恢复原值。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "工程 .project 路径"},
                "path": {"type": "string", "description": "变量路径，如 GVL_Main.xRun"},
                "value": {"type": ["string", "number", "boolean"],
                          "description": "IEC 字面量；BOOL 可传 true/false，脚本会转 TRUE/FALSE"},
                "unforce": {"type": "boolean", "default": False,
                            "description": "写后尝试解除 FORCE（set_unforce_value）"},
                "write_mode": {"type": "string", "enum": ["force", "write"], "default": "write",
                                "description": "write=set_prepared_value+write_prepared_values（默认，非强制，无残留）；force 需显式传（会盖住程序写回）"},
            },
            "required": ["project", "path", "value"],
        },
    },
    {
        "name": "ino_monitor_variables",
        "description": (
            "按固定节拍采样一组在线变量（阻塞调用）。duration_ms 上限 60000，interval_ms 最小 10；"
            "最多返回 max_samples 个样本（默认 500，上限 2000），超出记 truncated=true。"
            "单个变量读失败会写 <error: ...>，连续 5 帧全失败就提前结束。"
            "单帧耗时 frame_ms、实际周期 actual_interval_ms、avg/max_frame_ms 一并返回；"
            "读值本身慢时实际周期会大于 interval_ms，返回 warnings 提示。短脉冲请用 PLC 边沿计数取证。"
            "data.warnings 还会提示：逐变量顺序读不是原子快照，刚切换状态时第 1 帧可能跨过渡期。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "工程 .project 路径"},
                "variables": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 32,
                              "description": "变量路径列表，如 ['GVL_Main.xRun', 'GVL_Main.iCount']"},
                "duration_ms": {"type": "integer", "default": 5000, "minimum": 100, "maximum": 60000},
                "interval_ms": {"type": "integer", "default": 100, "minimum": 10, "maximum": 10000},
                "max_samples": {"type": "integer", "default": 500, "minimum": 1, "maximum": 2000},
            },
            "required": ["project", "variables"],
        },
    },
    {
        "name": "ino_eval",
        "description": (
            "逃生口：在常驻 InoProShop 的主线程脚本上下文里执行任意 Python（IronPython 2.7），"
            "返回值取自变量 result（或 RESULT）。可以 import scriptengine as se、访问 projects/system/ONLINE。"
            "会真的改内存里的工程，调用方自己负责 save/close；不要执行 se.system.exit()。"
            "注意：轴参数/PDO 组属于用户本人在 IDE 设置，不要用 eval 回写。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "要执行的 Python 源码；最后给 result 赋值"},
            },
            "required": ["code"],
        },
    },
    {
        "name": "ino_ide",
        "description": (
            "常驻 InoProShop 会话管理：status 看有没有活着的 IDE；launch 立刻起一个（默认第一条作业才自动起）；"
            "shutdown 关掉；restart 重启；clean 清掉 %TEMP%/ino-mcp-persistent 下已死的会话目录。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "launch", "shutdown", "restart", "clean"],
                           "default": "status", "description": "要做的动作"},
            },
            "required": ["action"],
        },
    },
]


def tool_read(args: dict) -> dict:
    project = args["project"]
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    shadow, stage_dir = stage_copy(project, tag="read")
    try:
        res = run_job("read", shadow, {"with_source": bool(args.get("with_source", True))})
    finally:
        drop_stage(stage_dir)
    if not res.get("ok"):
        return res
    data = res["data"]
    return {
        "ok": True,
        "project": project,
        "elapsed_sec": res.get("elapsed_sec"),
        "children": data.get("children", []),
        "pous": data.get("pous", []),
    }


def tool_write(args: dict) -> dict:
    project = args["project"]
    mode = args.get("mode") or "copy"
    if mode not in ("in_place", "copy"):
        return {"ok": False, "error": "mode 只能是 in_place / copy"}
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}

    if mode == "in_place":
        if is_locked(project):
            return {
                "ok": False,
                "error": "工程正被 IDE 打开（存在 .~u 锁），in_place 写入会冲突；请改用 mode=copy，或先关闭 IDE。",
                "locked": True,
            }
        res = run_job("write", project, {"pous": args["pous"]})
        res["project"] = project
        res["wrote_in_place"] = True
        res["mode"] = "in_place"
        return res

    # mode == copy：在临时目录里改，成功了再把单个 .project 放到原件旁边
    stage, stage_dir = stage_copy(project, tag="edited")
    try:
        res = run_job("write", stage, {"pous": args["pous"]})
        if not res.get("ok"):
            return res
        root = os.path.dirname(project)
        stem = os.path.splitext(os.path.basename(project))[0]
        out = os.path.join(root, "%s.edited-%s.project" % (stem, time.strftime("%H%M%S")))
        shutil.copy2(stage, out)
    finally:
        drop_stage(stage_dir)
    res["project"] = out
    res["wrote_in_place"] = False
    res["mode"] = "copy"
    res["copy_of"] = project
    return res


def tool_list_templates(args: dict) -> dict:
    cfg = load_cfg()
    tpl = cfg.get("templates", {})
    items = []
    for name, meta in tpl.items():
        entry = {"name": name}
        entry.update(meta)
        entry["exists"] = os.path.exists(meta.get("path", ""))
        items.append(entry)
    return {"ok": True, "default": cfg.get("default_template", ""), "templates": items}


def _ide_title(project: str) -> str:
    ver = PROFILE.split("(")[-1].rstrip(")") if "(" in PROFILE else PROFILE
    return "%s - InoProShop(%s)" % (project, ver)


def _find_ide_window(project: str) -> tuple[int, int]:
    """按标题找 IDE 窗口，返回 (hwnd, pid)；找不到返回 (0, 0)。"""
    try:
        import ctypes

        hwnd = ctypes.windll.user32.FindWindowW(None, _ide_title(project))
        if not hwnd:
            return 0, 0
        pid = ctypes.c_ulong(0)
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(hwnd), int(pid.value)
    except Exception:
        log("find window failed: %s" % traceback.format_exc())
        return 0, 0


def _close_ide_window(hwnd: int, wait: float = 5.0) -> bool:
    """WM_CLOSE（不杀进程，让它自己存盘退出）。"""
    try:
        import ctypes

        if not hwnd:
            return False
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        time.sleep(wait)
        return True
    except Exception:
        log("close window failed: %s" % traceback.format_exc())
        return False


def tool_open_project(args: dict) -> dict:
    project = args["project"]
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}

    # 用文件关联打开：InoProShop.exe 直接传路径不会加载工程（实测）
    try:
        os.startfile(project)  # type: ignore[attr-defined]
    except Exception:
        return {"ok": False, "error": "shell open failed: %s" % traceback.format_exc()}

    hwnd = pid = 0
    deadline = time.time() + 60
    while time.time() < deadline:
        hwnd, pid = _find_ide_window(project)
        if hwnd:
            break
        time.sleep(1.0)

    out = {"ok": True, "project": project, "pid": pid, "window_seen": bool(hwnd), "closed": False}
    wait_s = float(args.get("wait_seconds") or 0)
    if hwnd and wait_s > 0:
        time.sleep(wait_s)
        out["closed"] = _close_ide_window(hwnd)
        if out["closed"]:
            time.sleep(2)
            out["still_open"] = bool(_find_ide_window(project)[0])
    return out


def _gate_unchecked(res: dict, args: dict) -> dict:
    """硬门槛：有 POU 没挂进任务时，编译器根本不会检查它 → 不能报 ok。

    「检查」和「编译」都只处理从任务可达的代码（2026-11-11 实测，见避坑手册 INV）。
    """
    if not res.get("ok"):
        return res
    data = res.get("data") or {}
    build = data.get("build") if isinstance(data.get("build"), dict) else data
    unchecked = (build or {}).get("unchecked") or []
    if unchecked and not args.get("allow_unchecked"):
        head = ", ".join(unchecked[:12]) + (" ..." if len(unchecked) > 12 else "")
        out = dict(res)
        out["ok"] = False
        out["error"] = (
            "编译不完整：%d 个 POU 没挂进任务，编译器不会检查它们（%s）。"
            "去 IDE 里把它们加到 MainTask，或用 attach 参数自动挂；确认无误要放行就传 allow_unchecked=true。"
            % (len(unchecked), head))
        return out
    return res


def tool_build(args: dict) -> dict:
    project = args["project"]
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    payload = {"mode": "check" if args.get("check_only") else "compile"}
    if args.get("in_place"):
        res = _gate_unchecked(run_job("build", project, payload), args)
        _record_build_attempt(project, res, payload["mode"])
        return res
    shadow, stage_dir = stage_copy(project, tag="build")
    try:
        res = _gate_unchecked(run_job("build", shadow, payload), args)
    finally:
        drop_stage(stage_dir)
    _record_build_attempt(project, res, payload["mode"])
    return res


def task_defaults_for(template) -> list:
    """config.json 里的 task_defaults → [{name, interval, priority?}]。

    缺省给「EtherCAT 周期任务 2 ms + 慢活 20 ms」，改配置即可，不用重启 MCP。
    """
    cfg = load_cfg()
    defaults = cfg.get("task_defaults") or {}
    out = []
    for name, spec in defaults.items():
        item = {"name": name}
        if isinstance(spec, dict):
            item.update(spec)
        else:
            item["interval"] = spec
        out.append(item)
    return out


def _run_stage_or_inplace(op: str, project: str, payload: dict, mode: str, suffix: str) -> dict:
    """原地改（要求工程没被 IDE 占用）或改副本再拷回工程目录。"""
    if mode == "in_place":
        if is_locked(project):
            return {
                "ok": False,
                "locked": True,
                "error": "工程正被 IDE 打开（存在 .~u 锁）；先关 IDE，或改用 mode=copy。",
            }
        res = run_job(op, project, payload)
        res["project"] = project
        return res

    stage, stage_dir = stage_copy(project, tag=op)
    try:
        res = run_job(op, stage, payload)
        if not res.get("ok"):
            return res
        root = os.path.dirname(project)
        stem = os.path.splitext(os.path.basename(project))[0]
        out = os.path.join(root, "%s.%s-%s.project" % (stem, suffix, time.strftime("%H%M%S")))
        shutil.copy2(stage, out)
    finally:
        drop_stage(stage_dir)
    res["project"] = out
    return res


def tool_set_tasks(args: dict) -> dict:
    """改现有工程的任务周期/优先级。"""
    project = args["project"]
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    tasks = args.get("tasks") or []
    if not tasks:
        return {"ok": False, "error": "tasks 不能为空：给 [{name, interval, priority?}]"}
    mode = args.get("mode") or "copy"
    if mode not in ("in_place", "copy"):
        return {"ok": False, "error": "mode 只能是 in_place / copy"}
    res = _run_stage_or_inplace("settasks", project, {"tasks": tasks}, mode, "tasks")
    res["mode"] = mode
    return res


def tool_scaffold(args: dict) -> dict:
    name = args["name"]
    base_dir = args["dir"]
    template = resolve_template(args.get("template"))
    if not template or not os.path.exists(template):
        return {"ok": False,
                "error": "template not found: %s（用 ino_list_templates 看可用模板）" % (template or "<empty>")}
    proj_dir = os.path.join(base_dir, name)
    target = os.path.join(proj_dir, name + ".project")
    if os.path.exists(target):
        return {"ok": False, "error": "已存在：%s" % target}
    os.makedirs(proj_dir, exist_ok=True)
    shutil.copy2(template, target)
    # attach 缺省 = 把所有 Program 挂进任务，避免「写了但没挂 → 编译不检查」
    attach = args.get("attach")
    if attach is None and args.get("attach_programs", True):
        attach = [p["name"] for p in (args.get("pous") or [])
                  if (p.get("kind") or "pou").lower() == "pou"
                  and (p.get("pou_type") or "Program") == "Program"]
    tasks = args.get("tasks")
    if tasks is None and args.get("task_defaults", True):
        tasks = task_defaults_for(args.get("template"))
    res = run_job("scaffold", target, {
        "name": name,
        "pous": args.get("pous", []),
        "attach": attach,
        "tasks": tasks or [],
        "build": bool(args.get("build", True)),
        "build_args": {"mode": "check" if args.get("check_only") else "compile"},
    })
    if res.get("ok"):
        res["project"] = target
    return _gate_unchecked(res, args)


def _netcfg_order_note(res: dict) -> dict:
    """给 ino_netcfg 的返回标出「顺序语义」。

    2026-11-12 实测（BusOrderTest 新工程，4 从站）：
      add 顺序 == master.get_children() 回读顺序 == IDE 树顺序 == 总线顺序。
    所以新工程按物理顺序传 slaves 就是对的；只有工程被人工拖过之后，
    树顺序才会和插入顺序分叉（AC703_Net 就是这种），此时用 ino_bus_order 读树。
    """
    if not res.get("ok"):
        return res
    data = res.get("data") or {}
    if data.get("missing"):
        # 缺设备、还没建网络：别硬贴「顺序」说明，会误导
        return res
    order = data.get("order") or data.get("after_reload") or data.get("after") or []
    res["order_semantics"] = "insertion_order"
    res["insert_order"] = order
    res["bus_order_verified"] = False
    if order:
        res["next_step"] = (
            "插入顺序：%s。新工程里它与 IDE 树顺序（= 总线顺序）一致；"
            "若这个工程之前被人手工拖过就另说——用 ino_open_project 打开后跑 "
            "ino_bus_order(project=..., expected=insert_order)：matches=true 即确认，false 按 diff 在树里拖，Ctrl+S 后重跑。"
            % (" → ".join(order),)
        )
    else:
        res["next_step"] = "回读顺序为空，请检查工程里是否有 ETHERCAT 主站。"
    return res


def _first_inoproshop_pid() -> int:
    """没有指定工程时，退化成「读当前唯一的 InoProShop 窗口」。"""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq InoProShop.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        ).stdout or ""
    except Exception:
        return 0
    for line in out.splitlines():
        line = line.strip()
        if not line.lower().startswith('"inoproshop'):
            continue
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) >= 2:
            try:
                return int(parts[1])
            except ValueError:
                continue
    return 0


def _run_bus_order_ps(pid: int, master: str) -> dict:
    """调 read_bus_order.ps1（.NET UIAutomation）读树；只读。"""
    ps1 = os.path.join(HERE, "read_bus_order.ps1")
    if not os.path.exists(ps1):
        return {"ok": False, "error": "read_bus_order.ps1 不在：%s" % ps1}
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1,
           "-ProcId", str(pid), "-Master", master]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "UIA 读树超时（>120s）：IDE 可能在忙（编译中）或窗口无响应。"}
    txt = (p.stdout or "").strip()
    for line in reversed(txt.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {"ok": False, "error": "读树失败，没有 JSON 输出",
            "stdout": txt[-1500:], "stderr": (p.stderr or "")[-1500:]}


def _summarize_native(path: str, max_nets: int = 40) -> dict:
    """把 export_native 出来的 XML 压成「每个网络用了什么盒子」的摘要。"""
    import xml.etree.ElementTree as ET

    try:
        root = ET.parse(path).getroot()
    except Exception as exc:  # noqa: BLE001
        return {"error": "解析失败: %s" % exc}

    def txt(node, child_name):
        for ch in list(node):
            if ch.tag == "Single" and ch.get("Name") == child_name:
                return (ch.text or "").strip()
        return ""

    nl = None
    for el in root.iter():
        if el.tag == "List2" and el.get("Name") == "NetworkList":
            nl = el
            break
    if nl is None:
        return {"networks": 0, "items": []}

    nets = list(nl)
    items = []
    for i, n in enumerate(nets[:max_nets], 1):
        boxes = []
        for el in n.iter():
            if el.tag == "Single" and el.get("Name") == "BoxType":
                v = (el.text or "").strip()
                if v:
                    boxes.append(v)
        items.append({
            "index": i,
            "title": txt(n, "Title"),
            "comment": txt(n, "Comment"),
            "commented": txt(n, "OutCommented"),
            "boxes": boxes,
        })
    return {"networks": len(nets), "items": items}


def tool_export_native(args: dict) -> dict:
    """导出对象为 native XML（LD/FBD/CFC 图形内容的唯一脚本通道）。"""
    project = args["project"]
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    names = args.get("names") or []
    if not names:
        return {"ok": False, "error": "names 不能为空：给要导出的对象名列表"}

    stem = os.path.splitext(os.path.basename(project))[0]
    out_dir = args.get("out_dir") or os.path.join(os.path.dirname(project), "_exports", stem)

    shadow, stage_dir = stage_copy(project, tag="export")
    try:
        res = run_job("export", shadow, {"names": names, "out_dir": out_dir})
    finally:
        drop_stage(stage_dir)

    if not res.get("ok"):
        return res
    data = res.get("data") or {}
    res["project"] = project
    res["out_dir"] = out_dir
    if args.get("summary", True):
        for e in data.get("exported") or []:
            e["summary"] = _summarize_native(e["file"])
    if data.get("missing"):
        res["next_step"] = "这些对象没找到：%s（名字要和 IDE 里完全一致）" % ", ".join(data["missing"])
    return res


def _native_paths(project: str, names: list):
    """给 project+names 找 .native；缺的走一次 export。返回 (paths, error_dict|None)。"""
    stem = os.path.splitext(os.path.basename(project))[0]
    outdir = os.path.join(os.path.dirname(os.path.abspath(project)), "_exports", stem)
    paths = [os.path.join(outdir, re.sub(r'[\\/:*?"<>|]', "_", n) + ".native") for n in names]
    if all(os.path.exists(p) for p in paths):
        return paths, None
    res = tool_export_native({"project": project, "names": names, "out_dir": outdir, "summary": False})
    if not res.get("ok"):
        return [], res
    data = res.get("data") or {}
    if data.get("missing"):
        return [], {"ok": False, "error": "这些对象没找到：%s（名字要和 IDE 里完全一致）" % ", ".join(data["missing"])}
    return [e["file"] for e in data.get("exported") or []], None


def tool_native_ladder(args: dict) -> dict:
    """把 LD/FBD 的 .native 渲染成文字梯形图（每线圈一行）。"""
    file_arg = str(args.get("file") or "").strip()
    project = str(args.get("project") or "").strip()
    names = [str(x) for x in (args.get("names") or [])]
    raw = str(args.get("networks") or "").strip()
    only = None
    if raw:
        try:
            only = {int(x) for x in raw.replace("，", ",").split(",") if x.strip()}
        except ValueError:
            return {"ok": False, "error": "networks 用逗号分隔序号，例如 6,7,12"}
    max_lines = int(args.get("max_lines") or 400)
    out_file = str(args.get("out_file") or "").strip()

    if file_arg:
        files = [os.path.abspath(file_arg)]
        if not os.path.exists(files[0]):
            return {"ok": False, "error": "文件不存在: %s" % file_arg}
    elif project and names:
        if not os.path.exists(project):
            return {"ok": False, "error": "project not found: %s" % project}
        files, err = _native_paths(project, names)
        if err:
            return err
    else:
        return {"ok": False, "error": "给 file（现成 .native），或 project + names（自动导出）"}

    chunks, full_chunks, checks = [], [], []
    ok_all = True
    for f in files:
        try:
            r = native_ladder_lib.render_file(f, only)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "解析 %s 失败：%s" % (os.path.basename(f), exc)}
        if r.get("error"):
            return {"ok": False, "error": "%s: %s" % (os.path.basename(f), r["error"]), "files": files}
        full_chunks.append("===== %s =====\n%s" % (os.path.basename(f), r["text"]))
        text = r["text"]
        if max_lines and text.count("\n") + 1 > max_lines:
            text = "\n".join(text.split("\n")[:max_lines]) + "\n…（已截断；用 networks 缩小范围，或调大 max_lines）"
        chunks.append("===== %s =====\n%s" % (os.path.basename(f), text))
        checks.append({
            "file": f,
            "ok": r["ok"],
            "networks": r["networks"],
            "contacts": r["contacts"],
            "coils": r["coils"],
            "boxes": r["boxes"],
            "dangling": r["dangling"],
            "missing_contacts": r["missing_contacts"],
        })
        ok_all = ok_all and r["ok"]

    text = "\n\n".join(chunks)
    if out_file:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(out_file)), exist_ok=True)
            with open(out_file, "w", encoding="utf-8") as fh:
                fh.write("\n\n".join(full_chunks))
            text += "\n\n已写入: %s" % out_file
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "写文件失败：%s" % exc, "check": checks}

    return {"ok": ok_all, "text": text, "check": checks, "files": files}


def tool_bus_order(args: dict) -> dict:
    """读总线顺序（UIA），可选与 expected 比对。"""
    project = args.get("project") or ""
    master = args.get("master") or "ETHERCAT"
    if project:
        if not os.path.exists(project):
            return {"ok": False, "error": "project not found: %s" % project}
        hwnd, pid = _find_ide_window(project)
        if not hwnd:
            return {
                "ok": False,
                "error": "IDE 没打开这个工程（找不到窗口标题）。总线顺序只能从 IDE 树读。",
                "next_step": "先 ino_open_project(project=...) 等窗口出来，再重跑本工具。",
            }
    else:
        pid = _first_inoproshop_pid()
        if not pid:
            return {"ok": False, "error": "没有运行中的 InoProShop；传 project 并先 ino_open_project。"}

    res = _run_bus_order_ps(pid, master)
    if not res.get("ok"):
        return res
    res["project"] = project or None

    expected = args.get("expected") or []
    if expected:
        bus = res.get("devices") or []
        res["expected"] = expected
        res["matches"] = bus == expected
        diff = []
        for i in range(max(len(bus), len(expected))):
            e = expected[i] if i < len(expected) else None
            a = bus[i] if i < len(bus) else None
            if e != a:
                diff.append({"pos": i, "expected": e, "actual": a})
        res["diff"] = diff
        res["next_step"] = (
            "总线顺序与期望一致，可以直接下一步。"
            if res["matches"] else
            "总线顺序与期望不一致（看 diff）：在 IDE 设备树里按住从站拖到正确位置，Ctrl+S 落盘，再重跑本工具确认。"
        )
    return res


def tool_install_device(args: dict) -> dict:
    """把设备描述装进设备仓库 / 查设备在不在。不动任何工程。"""
    files = args.get("files") or []
    check = args.get("check") or []
    if not files and not check:
        return {"ok": False, "error": "files 和 check 至少给一个。"}
    for p in files:
        if not os.path.exists(p):
            return {"ok": False, "error": "file not found: %s" % p}
    res = run_job("devices", "", {"install": files, "check": check})
    if not res.get("ok"):
        return res
    data = res.get("data") or {}
    if data.get("errors"):
        res["ok"] = False
        res["error"] = "有设备没装成功（见 errors）：%s" % "; ".join(
            "%s → %s" % (e.get("file"), e.get("error")) for e in data["errors"][:3])
    if data.get("missing"):
        res["next_step"] = (
            "这些设备仓库里没有：%s。ESI 必须先在那台机器上用 IDE「工具 → 设备存储库 → 安装」转换一次，"
            "再把生成的 device.xml 拿来装。" % ", ".join(m.get("name") or "%s/%s" % (m.get("id"), m.get("version"))
                                                     for m in data["missing"])
        )
    return res


def tool_netcfg(args: dict) -> dict:
    """EtherCAT 网络组态：建主站 + 按顺序加从站 + 轴改名。"""
    project = args["project"]
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}

    install_info = None
    dev_files = args.get("device_files") or []
    if dev_files:
        inst = run_job("devices", "", {"install": dev_files})
        install_info = inst.get("data") or inst
        if not inst.get("ok") or (install_info or {}).get("errors"):
            return {
                "ok": False,
                "error": "设备描述没装上，网络组态没开始。见 device_install。",
                "device_install": install_info,
            }

    payload = {
        "master": args.get("master") or {},
        "slaves": args.get("slaves") or [],
        "rebuild": bool(args.get("rebuild")),
        "verify_only": bool(args.get("verify_only")),
    }
    tasks = args.get("tasks")
    if tasks is None and args.get("task_defaults", True):
        tasks = task_defaults_for(None)
    if tasks:
        payload["tasks"] = tasks
    res = _netcfg_run(args, project, payload)
    if install_info is not None:
        res["device_install"] = install_info
    data = res.get("data") or {}
    if data.get("missing"):
        res["ok"] = False
        res["error"] = ("设备仓库里缺这些设备，工程没动：%s。"
                        "先 ino_install_device 装 device.xml（ESI 要先在 IDE 里转换一次）。"
                        % ", ".join(m.get("name") or "%s/%s" % (m.get("id"), m.get("version"))
                                    for m in data["missing"]))
        res["missing"] = data["missing"]
    return res


def _netcfg_run(args: dict, project: str, payload: dict) -> dict:
    """按 mode 决定原地改还是改副本。"""
    res = _run_stage_or_inplace("netcfg", project, payload,
                                args.get("mode", "in_place"), "netcfg")
    return _netcfg_order_note(res)


# ---------------------------------------------------------------- xlsx / frame


_XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_XLSX_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def read_xlsx(path: str) -> dict:
    """极简 xlsx 读取（纯标准库）：返回 {sheet名: {行号: {列字母: 值}}}。"""
    import zipfile
    import xml.etree.ElementTree as ET

    zf = zipfile.ZipFile(path)
    names = set(zf.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in root.findall(_XLSX_NS + "si"):
            shared.append("".join(t.text or "" for t in si.iter(_XLSX_NS + "t")))
    rels = {}
    if "xl/_rels/workbook.xml.rels" in names:
        for rel in ET.fromstring(zf.read("xl/_rels/workbook.xml.rels")):
            rels[rel.get("Id")] = rel.get("Target") or ""
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    out = {}
    for sh in wb.find(_XLSX_NS + "sheets"):
        rid = sh.get(_XLSX_R + "id")
        target = rels.get(rid, "")
        if target.startswith("/"):
            target = target[1:]
        elif not target.startswith("xl/"):
            target = "xl/" + target
        if target not in names:
            continue
        rows = {}
        for row in ET.fromstring(zf.read(target)).iter(_XLSX_NS + "row"):
            rnum = int(row.get("r") or 0)
            cells = {}
            for c in row.findall(_XLSX_NS + "c"):
                ref = c.get("r") or ""
                col = "".join(ch for ch in ref if ch.isalpha())
                t = c.get("t")
                v = c.find(_XLSX_NS + "v")
                val = ""
                if t == "s" and v is not None:
                    idx = int(v.text or 0)
                    val = shared[idx] if idx < len(shared) else ""
                elif v is not None:
                    val = v.text or ""
                else:
                    isel = c.find(_XLSX_NS + "is")
                    if isel is not None:
                        val = "".join(x.text or "" for x in isel.iter(_XLSX_NS + "t"))
                if val != "":
                    cells[col] = val
            if cells:
                rows[rnum] = cells
        out[sh.get("name")] = rows
    return out


# ---------------------------------------------------------------- xlsx writer (stdlib)


def _xml_escape(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;").replace("'", "&apos;"))


def _col_letter(n: int) -> str:
    out = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


_STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="3">'
    '<font><sz val="11"/><name val="宋体"/></font>'
    '<font><b/><sz val="11"/><name val="宋体"/></font>'
    '<font><b/><sz val="13"/><name val="宋体"/></font>'
    '</fonts>'
    '<fills count="4">'
    '<fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF2CC"/><bgColor indexed="64"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/><bgColor indexed="64"/></patternFill></fill>'
    '</fills>'
    '<borders count="2">'
    '<border/>'
    '<border><left style="thin"><color rgb="FFBFBFBF"/></left><right style="thin"><color rgb="FFBFBFBF"/></right>'
    '<top style="thin"><color rgb="FFBFBFBF"/></top><bottom style="thin"><color rgb="FFBFBFBF"/></bottom></border>'
    '</borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="5">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"/>'
    '<xf numFmtId="0" fontId="0" fillId="2" borderId="1" xfId="0" applyFill="1" applyBorder="1"/>'
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>'
    '</cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    '</styleSheet>'
)


def _sheet_xml(rows, widths) -> str:
    cols = ""
    if widths:
        cols = "<cols>" + "".join(
            '<col min="%d" max="%d" width="%s" customWidth="1"/>' % (i + 1, i + 1, w)
            for i, w in enumerate(widths)) + "</cols>"
    body = []
    for ri, row in enumerate(rows, start=1):
        cells = []
        for ci, cell in enumerate(row, start=1):
            if cell is None:
                continue
            if isinstance(cell, tuple):
                val, style = cell
            else:
                val, style = cell, 0
            if val is None or val == "":
                continue
            ref = "%s%d" % (_col_letter(ci), ri)
            s_attr = ' s="%d"' % style if style else ""
            if isinstance(val, bool):
                val = 1 if val else 0
            if isinstance(val, (int, float)):
                cells.append('<c r="%s"%s><v>%s</v></c>' % (ref, s_attr, val))
            else:
                cells.append('<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>'
                             % (ref, s_attr, _xml_escape(str(val))))
        if cells:
            body.append('<row r="%d">%s</row>' % (ri, "".join(cells)))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            + cols + "<sheetData>" + "".join(body) + "</sheetData></worksheet>")


def write_xlsx(path: str, sheets) -> None:
    import zipfile
    names = [s[0] for s in sheets]
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    for i in range(len(sheets)):
        ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" '
                  'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1))
    ct.append('</Types>')
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdStyle" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>']
    for i, nm in enumerate(names):
        wb.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (_xml_escape(nm), i + 1, i + 1))
        rels.append('<Relationship Id="rId%d" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                    'Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1))
    wb.append("</sheets></workbook>")
    rels.append("</Relationships>")
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" '
                 'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                 'Target="xl/workbook.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))
        z.writestr("xl/styles.xml", _STYLES_XML)
        for i, (_nm, rows, widths) in enumerate(sheets):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet_xml(rows, widths))


def build_form_sheets(n_stations: int, n_axes: int) -> list:
    T, H, IN, F = 3, 1, 2, 4  # title / header / input / bordered

    def hdr(cols):
        return [(c, H) for c in cols]

    explain = [
        [("新工程 · 框架配置填报表（模板版本 v2）", T)],
        [],
        [("怎么用：黄底=你填；灰底=表头；白底=我预置，别改。填完运行 ino_frame(form=本文件) 建工程。", 0)],
        [],
        [("01_工程信息 —— 工程名、放哪、PLC 型号、程序模板包、几个设备单元、几个工位（默认 30）。", 0)],
        [("02_工位表 —— 每个工位一行：中文名、英文名、类型、轴数/气缸数。英文名用于建 EM01_xSelector 这类文件夹。", 0)],
        [("03_轴表 —— 只列识别信息（工位/轴名称/电机名/伺服型号/轴号）。单位换算/软限位/速度/回零等轴参数由你在 IDE 里填，不进表、脚本也不回写。", 0)],
        [("04_IO表 —— 物理点，按地址顺序写；不填就只生成空 GVL_IO。", 0)],
        [("05_气缸表 —— 气缸清单，单/双线圈决定 CM 层生成哪种适配器。", 0)],
        [("06_通讯选项 —— 打勾决定建哪些通讯（现在只处理 EtherCAT 主站 + 从站）。", 0)],
        [("07_ECT网络节点 —— 从上到下＝总线物理顺序；型号要和设备仓库里的名字对得上（先用 ino_devices 查）。表里 40 行，够 32 节点用。", 0)],
        [("　　模块（如 GL20-4DA）单独一行：型号写模块型号，「父设备」写它挂在哪个耦合器/从站名下；耦合器下至少要有一个模块，否则编译报「从站设备后至少得挂一个模块」。", 0)],
        [],
        [("命名规则：工位=EMnn_中文名；判断层=EMnn_x英文名；动作层=EMnn_act英文名；工位动作=EMnn_EM英文名。", 0)],
        [("所有新建 FB/FC/PRG 头部注释 Author 固定 DEMO-TEC；改旧文件只把 Author 的 AI 改成 DEMO-TEC。", 0)],
    ]
    info = [
        [("一、工程信息", T)],
        hdr(["项目", "填写", "说明"]),
        [("工程名", F), ("NewProject", IN), ("不含路径；目录是 <保存目录>/<工程名>", F)],
        [("保存目录", F), ("<WORKSPACE>", IN), ("独立目录，不要放 InoProShop 安装目录", F)],
        [("PLC 型号", F), ("AC703", IN), ("AC703 / AC702 / AM521", F)],
        [("模板", F), ("ac703-st", IN), ("ino_list_templates 里的名字", F)],
        [("程序模板包", F), ("program-v1", IN), ("ino-mcp/templates 下的包名；填「无」= 旧框架骨架", F)],
        [("设备单元名", F), ("设备1", IN), ("生成 100_设备1_<名字>", F)],
        [("工位数量", F), (n_stations, IN), ("02_工位表只读前 N 行", F)],
        [("总线任务周期", F), ("t#2ms", IN), ("ETHERCAT / ETHERCAT_C", F)],
        [("主任务周期", F), ("t#20ms", IN), ("MainTask", F)],
        [("是否生成示例工位", F), ("否", IN), ("是=按 02 表前 3 行建成可编译的完整示例", F)],
    ]
    st = [[("二、工位清单（一行一个工位，序号即 EM01…EMnn）", T)],
          hdr(["序号", "工位名称(中文)", "英文名", "所属单元", "类型", "轴数", "气缸数", "启用", "备注"])]
    for i in range(1, n_stations + 1):
        st.append([("EM%02d" % i, F), (None, IN), (None, IN), ("设备1", IN), (None, IN),
                   (None, IN), (None, IN), ("是", IN), (None, IN)])
    ax = [[("三、伺服轴识别表（轴参数在 IDE 里填；这张表只说明轴挂在哪、叫什么、配哪台伺服）", T)],
          hdr(["序号", "工位", "轴名称", "电机名", "伺服型号", "轴号", "备注"])]
    for i in range(1, n_axes + 1):
        ax.append([("AX%02d" % i, F)] + [(None, IN)] * 6)
    io = [[("四、物理 IO 表（不填就只生成空的 GVL_IO）", T)], hdr(["序号", "信号名", "方向", "地址", "工位", "注释"])]
    for i in range(1, 21):
        io.append([("IO%02d" % i, F)] + [(None, IN)] * 5)
    cy = [[("五、气缸清单（单/双线圈决定 CM 层生成哪种适配器）", T)], hdr(["序号", "气缸名", "类型", "阀输出", "到位输入", "工位", "备注"])]
    for i in range(1, 31):
        cy.append([("CY%02d" % i, F)] + [(None, IN)] * 6)

    comm = [[("六、控制器通讯选项（打勾＝这台机器要用的）", T)],
            hdr(["序号", "通讯选项", "默认", "是否勾选", "挂在哪一侧", "说明"])]
    comm_rows = [
        ("ModbusTCP 从站", "默认", "是", "从站（PLC 提供服务）", "上位机/触摸屏读 PLC；DEMO01 叫 MODBUS_TCP"),
        ("EtherCAT 主站", "默认", "是", "主站", "伺服与远程 IO 走这条总线；DEMO01：23 伺服 + 4xGR20T"),
        ("EtherNet/IP 从站", "默认", "是", "从站（PLC 被扫描）", "DEMO01：Ethernet_A → EtherNetIPSlave_A"),
        ("EtherNet/IP 主站", "", "否", "主站", "扫描别家 EIP 从站时勾"),
        ("ModbusTCP 主站", "", "否", "主站", "主动连 ModbusTCP 从站时勾"),
        ("OPC UA 服务器", "", "否", "—", "上位走 OPC UA 时勾"),
    ]
    for i, (nm, dflt, on, side, note) in enumerate(comm_rows, start=1):
        comm.append([(i, F), (nm, F), (dflt, F), (on, IN), (side, IN), (note, F)])

    ect = [[("七、ECT 网络节点（从上到下＝总线物理顺序；伺服写电机名，驱动器名称留空按 型号_电机名 拼；模块填「父设备」）", T)],
           hdr(["序号", "名称(电机名/模块名)", "类型", "型号", "驱动器名称(可空)", "设备描述文件(第三方)", "父设备(模块用)", "备注"])]
    for i in range(1, 41):
        ect.append([(i, F), (None, IN), (None, IN), (None, IN), (None, IN), (None, IN), (None, IN), (None, IN)])

    return [
        ("填表说明", explain, [110]),
        ("01_工程信息", info, [24, 34, 52]),
        ("02_工位表", st, [6, 18, 18, 14, 12, 8, 8, 8, 26]),
        ("03_轴表", ax, [6, 10, 16, 18, 16, 7, 26]),
        ("04_IO表", io, [6, 20, 10, 14, 10, 30]),
        ("05_气缸表", cy, [6, 18, 12, 16, 16, 10, 26]),
        ("06_通讯选项", comm, [6, 22, 8, 10, 18, 46]),
        ("07_ECT网络节点", ect, [6, 20, 10, 18, 22, 40, 22, 24]),
    ]


def tool_form(args: dict) -> dict:
    out = args["out"]
    if os.path.exists(out) and not args.get("overwrite"):
        return {"ok": False, "error": "已存在：%s（要覆盖传 overwrite=true）" % out}
    n_st = int(args.get("stations") or 30)
    n_ax = int(args.get("axes") or 30)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    write_xlsx(out, build_form_sheets(n_st, n_ax))
    info, stations, axes = parse_frame_form(out)
    return {"ok": True, "path": out, "station_rows": n_st, "axis_rows": n_ax,
            "filled_stations": len(stations), "filled_axes": len(axes),
            "sheets": [s[0] for s in build_form_sheets(n_st, n_ax)],
            "bytes": os.path.getsize(out)}


_FORM_A_HEADERS = {"序号", "项目", "填写"}
_FORM_B_HEADERS = {"工位名称(中文)", "名称(电机名/模块名)", "通讯选项"}


def _form_header_row(cells) -> bool:
    """跳过标题带/说明带/表头行——好看的表有分节带，不能当数据。"""
    import re as _re
    a = (cells.get("A") or "").strip()
    b = (cells.get("B") or "").strip()
    c = (cells.get("C") or "").strip()
    if a in _FORM_A_HEADERS or b in _FORM_B_HEADERS:
        return True
    if b == "工位" and c == "轴名称":
        return True
    if _re.match(r"^[一二三四五六七八九十]+、", a):
        return True
    return False


def _parse_info_stations_axes(sheets):
    info = {}
    for rnum, cells in sorted((sheets.get("01_工程信息") or {}).items()):
        if rnum < 3 or _form_header_row(cells):
            continue
        key = (cells.get("A") or "").strip()
        val = (cells.get("B") or "").strip()
        if key:
            info[key] = val
    stations = []
    for rnum, cells in sorted((sheets.get("02_工位表") or {}).items()):
        if rnum < 3 or _form_header_row(cells):
            continue
        cn = (cells.get("B") or "").strip()
        if not cn:
            continue
        enable = (cells.get("H") or "").strip()
        if enable and enable not in ("是", "yes", "Y", "TRUE", "True", "1"):
            continue
        seq = (cells.get("A") or "").strip()
        digits = "".join(ch for ch in seq if ch.isdigit())
        no = int(digits) if digits else len(stations) + 1
        stations.append({"no": no, "cn": cn, "en": (cells.get("C") or "").strip()})
    axes = []
    for rnum, cells in sorted((sheets.get("03_轴表") or {}).items()):
        if rnum < 3 or _form_header_row(cells):
            continue
        name = (cells.get("C") or "").strip()
        if not name:
            continue
        axes.append({
            "em": (cells.get("B") or "").strip(),
            "name": name,
            "motor": (cells.get("D") or "").strip(),
            "model": (cells.get("E") or "").strip(),
            "axis_no": (cells.get("F") or "").strip(),
            "mode": (cells.get("G") or "").strip(),
            "encoder": (cells.get("H") or "").strip(),
            "units": (cells.get("I") or "").strip(),
            "soft_en": (cells.get("J") or "").strip(),
            "soft_neg": (cells.get("K") or "").strip(),
            "soft_pos": (cells.get("L") or "").strip(),
            "vel": (cells.get("M") or "").strip(),
            "acc": (cells.get("N") or "").strip(),
            "dec": (cells.get("O") or "").strip(),
            "jerk": (cells.get("P") or "").strip(),
            "home_mode": (cells.get("Q") or "").strip(),
            "home_vel": (cells.get("R") or "").strip(),
            "home_off": (cells.get("S") or "").strip(),
            "lag": (cells.get("T") or "").strip(),
        })
    return info, stations, axes


# ---------------------------------------------------------------- network / device index


DEVICE_REPO = r"C:\Inovance Control\InoProShop\CODESYS\Repository\Devices"
DEVICE_INDEX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "devices_index.json")


def _norm_model(s: str) -> str:
    return (s or "").strip().lower().replace("_", "-").replace(" ", "")


def refresh_device_index(force: bool = False) -> dict:
    """扫设备仓库建 型号→(type,id,version) 索引，缓存到 server/devices_index.json。"""
    import re as _re
    try:
        repo_mtime = os.path.getmtime(DEVICE_REPO)
    except OSError:
        repo_mtime = 0
    if not force and os.path.exists(DEVICE_INDEX):
        try:
            with open(DEVICE_INDEX, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("v") == 2 and data.get("repo_mtime") == repo_mtime and data.get("items"):
                return data
        except Exception:
            pass
    items = []
    types = sorted(os.listdir(DEVICE_REPO)) if os.path.isdir(DEVICE_REPO) else []
    for type_name in types:
        tdir = os.path.join(DEVICE_REPO, type_name)
        if not os.path.isdir(tdir) or not type_name.isdigit():
            continue
        for dev_id in sorted(os.listdir(tdir)):
            ddir = os.path.join(tdir, dev_id)
            if not os.path.isdir(ddir):
                continue
            for ver in sorted(os.listdir(ddir)):
                f = os.path.join(ddir, ver, "device.xml")
                if not os.path.exists(f):
                    continue
                try:
                    with open(f, "r", encoding="utf-8-sig", errors="replace") as fh:
                        s = fh.read()
                    m = _re.search(r"<DeviceInfo>(.*?)</DeviceInfo>", s, _re.S)
                    block = m.group(1) if m else s

                    def tag(name, blk=block):
                        mm = _re.search(r"<%s>([^<]*)</%s>" % (name, name), blk)
                        return mm.group(1).strip() if mm else ""

                    def tag_any(name):
                        mm = _re.search(r"<%s>([^<]*)</%s>" % (name, name), s)
                        return mm.group(1).strip() if mm else ""

                    from urllib.parse import unquote
                    items.append({
                        "type": int(type_name),
                        "id": tag_any("Id") or unquote(dev_id),
                        "version": tag_any("Version") or unquote(ver),
                        "order": tag("OrderNumber"),
                        "instance": tag("DefaultInstanceName"),
                        "name": tag("Name"),
                    })
                except Exception:
                    continue
    data = {"repo": DEVICE_REPO, "repo_mtime": repo_mtime, "v": 2, "items": items}
    try:
        with open(DEVICE_INDEX, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
    except Exception:
        pass
    return data


def resolve_device(index: dict, model: str) -> dict | None:
    want = _norm_model(model)
    if not want:
        return None
    items = index.get("items") or []
    for key in ("order", "instance", "name"):
        exact = [x for x in items if _norm_model(x.get(key) or "") == want]
        if exact:
            return exact[0]
    return None


def _parse_network(sheets) -> dict:
    comm = []
    for rnum, cells in sorted((sheets.get("06_通讯选项") or {}).items()):
        if rnum < 3 or _form_header_row(cells):
            continue
        name = (cells.get("B") or "").strip()
        if not name:
            continue
        on = (cells.get("D") or "").strip()
        comm.append({"name": name, "on": on in ("是", "yes", "Y", "TRUE", "True", "1"),
                     "side": (cells.get("E") or "").strip()})
    sheet = sheets.get("07_ECT网络节点") or {}
    # v2 起 07 表第 7 列是「父设备(模块用)」，备注挪到第 8 列；旧表只有 7 列（备注）。
    wide = False
    for rnum, cells in sorted(sheet.items()):
        if _form_header_row(cells):
            wide = ("父设备" in (cells.get("G") or "")) or ("H" in cells and bool(cells.get("H")))
            break
    nodes = []
    for rnum, cells in sorted(sheet.items()):
        if rnum < 3 or _form_header_row(cells):
            continue
        nm = (cells.get("B") or "").strip()
        if not nm:
            continue
        if wide:
            parent = (cells.get("G") or "").strip()
            note = (cells.get("H") or "").strip()
        else:
            parent = ""
            note = (cells.get("G") or "").strip()
        nodes.append({"name": nm,
                      "kind": (cells.get("C") or "").strip(),
                      "model": (cells.get("D") or "").strip(),
                      "driver": (cells.get("E") or "").strip(),
                      "file": (cells.get("F") or "").strip(),
                      "parent": parent,
                      "note": note})
    return {"comm": comm, "nodes": nodes}


def build_network_plan(network: dict, index: dict, axis_motors: list) -> tuple[list, list, list]:
    """节点表 → ino_netcfg 的 slaves；返回 (slaves, problems, warnings)。

    父设备（模块）：
      - 07 表「父设备(模块用)」非空 = 模块，建在该从站下面（parent 字段）。
      - 顺序：主站下按表顺序放顶层设备，每个设备后面紧跟它的模块。
      - 耦合器（类型里带「耦合器」）没有模块 → warning（编译会报「从站设备后至少得挂一个模块」）。
    """
    tops, kids, problems, warnings, seen = [], {}, [], [], set()
    kinds = {}
    for i, nd in enumerate(network.get("nodes") or []):
        model = nd.get("model") or nd.get("name")
        dev = resolve_device(index, model)
        kind = nd.get("kind") or ""
        servo = "伺服" in kind
        name = nd.get("driver") or ((model + "_" + nd.get("name")) if servo else nd.get("name"))
        if not dev:
            problems.append({"row": i + 1, "name": nd.get("name"), "model": model,
                             "error": "设备仓库里找不到该型号（先用 ino_devices 看可用型号，或装描述文件）"})
            continue
        if name in seen:
            problems.append({"row": i + 1, "name": name, "error": "设备名称重复"})
            continue
        seen.add(name)
        item = {"name": name, "type": int(dev["type"]), "id": dev["id"], "version": dev["version"]}
        if servo:
            item["motor"] = nd.get("name")
        parent = (nd.get("parent") or "").strip()
        if parent:
            item["parent"] = parent
            kids.setdefault(parent, []).append(item)
        else:
            tops.append(item)
            kinds[name] = kind
    plan = []
    for t in tops:
        plan.append(t)
        for c in kids.get(t["name"], []):
            plan.append(c)
    for parent in kids:
        if parent not in [t["name"] for t in tops]:
            problems.append({"parent": parent,
                             "error": "模块写了一个 07 表里没有的父设备（父设备必须是顶层从站）"})
    for t in tops:
        if "耦合器" in kinds.get(t["name"], "") and not kids.get(t["name"]):
            warnings.append({"name": t["name"],
                             "warning": "耦合器下没有模块：编译会报「从站设备后至少得挂一个模块」。"
                                        "在 07 表加一行模块（父设备=%s），或在 IDE 里插入 IO 模块。" % t["name"]})
    motors = set(n.get("name") for n in (network.get("nodes") or [])
                 if "伺服" in (n.get("kind") or "") and not (n.get("parent") or "").strip())
    for m in axis_motors:
        if m and m not in motors:
            problems.append({"axis": m, "error": "03_轴表 的电机名在 07_ECT网络节点 里找不到"})
    return plan, problems, warnings


def parse_form_sheets(sheets) -> tuple[dict, list, list, dict]:
    info, stations, axes = _parse_info_stations_axes(sheets)
    return info, stations, axes, _parse_network(sheets)


def parse_frame_form(path: str) -> tuple[dict, list]:
    """从框架配置表读（工程信息, 工位列表）；兼容旧调用。"""
    info, stations, axes, _net = parse_form_sheets(read_xlsx(path))
    return info, stations, axes


def tool_devices(args: dict) -> dict:
    idx = refresh_device_index(force=bool(args.get("refresh")))
    q = (args.get("query") or "").strip().lower()
    items = []
    for x in idx.get("items") or []:
        label = x.get("order") or x.get("instance") or x.get("name") or ""
        if q and q not in label.lower() and q not in (x.get("id") or "").lower():
            continue
        items.append({"model": label, "type": x.get("type"), "id": x.get("id"), "version": x.get("version")})
    items.sort(key=lambda r: r["model"])
    return {"ok": True, "count": len(items), "items": items[:200], "repo": DEVICE_REPO}


def tool_template(args: dict) -> dict:
    """把程序模板包套进已有工程（只写 IEC 程序，不碰设备树/轴参数）。"""
    project = args["project"]
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    spec = args.get("package") or "program-v1"
    pkg = resolve_package(spec)
    if not pkg:
        return {"ok": False, "error": "模板包找不到：%s（在 %s 下找 manifest.json）" % (spec, PACKAGE_ROOT)}

    stations = [dict(x) for x in (args.get("stations") or [])]
    if not stations and args.get("form"):
        form = args["form"]
        if not os.path.exists(form):
            return {"ok": False, "error": "form not found: %s" % form}
        _info, st_rows, _axes = parse_frame_form(form)
        for i, st in enumerate(st_rows):
            no = int(st.get("no") or (i + 1))
            en = (st.get("en") or "").strip().replace(" ", "_") or ("Station%02d" % no)
            stations.append({"no": no, "name": "EM%02d_%s" % (no, en)})
    if not stations:
        return {"ok": False, "error": "没有工位：传 stations=[{no,name}] 或 form=xlsx（读 02_工位表）"}

    payload = {
        "package": pkg,
        "stations": stations,
        "overwrite": bool(args.get("overwrite", True)),
    }
    res = _run_stage_or_inplace("template", project, payload, args.get("mode") or "copy", "tpl")
    res["package"] = pkg
    res["stations"] = len(stations)
    return res


def tool_frame(args: dict) -> dict:
    name = args["name"]
    base_dir = args["dir"]
    template = resolve_template(args.get("template"))
    if not template or not os.path.exists(template):
        return {"ok": False, "error": "template not found: %s（先用 ino_list_templates 看）" % (template or "<empty>")}

    info, stations, axes, network = {}, [], [], {"comm": [], "nodes": []}
    form = args.get("form")
    if form:
        if not os.path.exists(form):
            return {"ok": False, "error": "form not found: %s" % form}
        info, stations, axes, network = parse_form_sheets(read_xlsx(form))
    if args.get("station_list"):
        stations = [dict(x) for x in args["station_list"]]
    if not stations:
        return {"ok": False, "error": "没有工位：传 form=xlsx 或 station_list=[{no,cn,en}]"}

    pkg_spec = args.get("package")
    if pkg_spec is None and info:
        pkg_spec = info.get("程序模板包")
    if pkg_spec is None or (isinstance(pkg_spec, str) and not pkg_spec.strip()):
        pkg_spec = "program-v1"
    pkg = resolve_package(pkg_spec)
    no_pkg = isinstance(pkg_spec, str) and pkg_spec.strip().lower() in ("无", "none", "null", "-")
    if pkg_spec and not pkg and not no_pkg:
        return {"ok": False,
                "error": "模板包找不到：%s（在 %s 下找 manifest.json；填「无」可退回旧框架骨架）"
                         % (pkg_spec, PACKAGE_ROOT)}
    tpl_stations = []
    if pkg:
        for i, st in enumerate(stations):
            no = int(st.get("no") or (i + 1))
            en = (st.get("en") or "").strip().replace(" ", "_") or ("Station%02d" % no)
            tpl_stations.append({"no": no, "name": "EM%02d_%s" % (no, en)})

    unit = args.get("unit") or info.get("设备单元名") or "设备1"
    max_em = 30
    try:
        max_em = int(info.get("工位数量") or 30)
    except Exception:
        max_em = 30
    for st in stations:
        max_em = max(max_em, int(st.get("no") or 0))

    with_network = bool(args.get("with_network", True))
    net_plan, net_check = [], {}
    if network.get("nodes"):
        index = refresh_device_index()
        net_plan, net_problems, net_warnings = build_network_plan(
            network, index, [a.get("motor") or a.get("name") for a in axes])
        net_check = {"nodes": len(network["nodes"]), "resolved": len(net_plan),
                     "slaves": net_plan, "problems": net_problems, "warnings": net_warnings,
                     "comm_unhandled": [c["name"] for c in (network.get("comm") or [])
                                        if c.get("on") and "EtherCAT" not in c["name"]]}
        if net_problems and with_network:
            return {"ok": False, "error": "网络表有问题，本次没有建工程（先修表，或传 with_network=false 只建框架）",
                    "network_check": net_check}

    proj_dir = os.path.join(base_dir, name)
    target = os.path.join(proj_dir, name + ".project")
    if os.path.exists(target):
        return {"ok": False, "error": "已存在：%s" % target}
    os.makedirs(proj_dir, exist_ok=True)
    shutil.copy2(template, target)

    payload = {
        "package": pkg,
        "unit": unit,
        "stations": tpl_stations if pkg else stations,
        "max_em": max_em,
        "attach_task": args.get("attach_task") or ("ETHERCAT_C" if (with_network and net_plan) else "MainTask"),
        "axes": axes,
        "max_ax": max(32, len(axes)),
        "network": {
            "slaves": net_plan,
            "install": [n["file"] for n in (network.get("nodes") or [])
                        if n.get("file") and os.path.exists(n["file"])],
            "tasks": task_defaults_for(None),
        } if (with_network and net_plan) else {},
        "build": bool(args.get("build", True)),
        "date": time.strftime("%Y-%m-%d"),
    }
    res = run_job("frame", target, payload)
    res["network_check"] = net_check
    res["project"] = target
    res["unit"] = unit
    res["stations"] = len(stations)
    res["max_em"] = max_em
    res["package"] = pkg or "(旧框架骨架)"
    if pkg:
        res["template_stations"] = [s["name"] for s in tpl_stations]
    return res


def _online_project(args: dict) -> str:
    project = args.get("project") or ""
    if project and not os.path.exists(project):
        return ""
    return project


def tool_connect(args: dict) -> dict:
    """在线连接三态：connect / disconnect / status。"""
    action = str(args.get("action") or "status").lower()
    if action not in ("connect", "disconnect", "status"):
        return {"ok": False, "error": "action 只能是 connect / disconnect / status"}
    if action in ("connect", "disconnect"):
        project = args.get("project")
        if not project:
            return {"ok": False, "error": "%s 需要 project 路径" % action}
        if not os.path.exists(project):
            return {"ok": False, "error": "project not found: %s" % project}
        payload = {"action": action}
        if action == "connect":
            payload["ip"] = args.get("ip") or ""
            payload["gateway"] = args.get("gateway") or "Gateway-1"
        return run_job("online", project, payload)
    return run_job("online", "", {"action": "status"})


def _download_post_check() -> dict:
    """下载成功后回读状态：只有 state == run 才算 post_check.ok。"""
    st = run_job("online", "", {"action": "status"})
    d = st.get("data") if isinstance(st.get("data"), dict) else {}
    return {
        "ok": bool(st.get("ok")) and d.get("state") == "run",
        "state": d.get("state"),
        "connected": d.get("connected"),
        "application": d.get("application"),
    }


def tool_download(args: dict) -> dict:
    project = args.get("project")
    if not project:
        return {"ok": False, "error": "ino_download 需要 project"}
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    mode = str(args.get("mode") or "auto").lower()
    if mode not in ("auto", "online_change", "full"):
        return {"ok": False, "error": "mode 只能是 auto / online_change / full"}
    skip_gate = bool(args.get("skip_build_gate"))
    if not skip_gate:
        gate_ok, gate_msg = _build_gate_check(project)
        if not gate_ok:
            return {"ok": False, "error": gate_msg, "build_gate": "blocked",
                    "next_step": "先 ino_build(project=...)；确认要绕过 build gate 再传 skip_build_gate=true。"}
    else:
        gate_msg = "skipped by skip_build_gate=true"
    payload = {"action": "download", "mode": mode,
               "ip": args.get("ip") or "", "gateway": args.get("gateway") or "Gateway-1"}
    res = run_job("online", project, payload)
    res["build_gate"] = "skipped" if skip_gate else "passed"
    res["build_gate_detail"] = gate_msg
    if res.get("ok"):
        post = _download_post_check()
        res["post_check"] = post
        if not post.get("ok"):
            res.setdefault("warnings", []).append(
                "下载返回 ok，但下载后回读 state 不是 run（state=%s）；先 ino_connect status 确认，别当作已生效。"
                % post.get("state"))
    return res


def _read_sample(res: dict) -> dict:
    d = res.get("data") if isinstance(res.get("data"), dict) else {}
    return {k: d[k] for k in ("path", "value", "value_text", "quoted", "type") if k in d}


def _stable_read(project: str, path: str, first: dict) -> dict:
    """stable=true：隔 0.5 s 连读两次；状态切换后第一次读可能混旧值（TSC-119）。"""
    time.sleep(0.5)
    second = run_job("online", project, {"action": "read", "path": path})
    if not second.get("ok"):
        second.setdefault("warnings", []).append("stable 读：第二次读失败，不能判稳，请重试。")
        return second
    a, b = _read_sample(first), _read_sample(second)
    sig = lambda x: json.dumps(x, sort_keys=True, ensure_ascii=False, default=str)
    stable = sig(a) == sig(b)
    out = dict(second)
    out["stable"] = stable
    out["attempts"] = 2
    out["samples"] = [a, b]
    if not stable:
        out.setdefault("warnings", []).append(
            "stable 读：两次读值不一致（状态可能正在切换）；等稳定后再读。")
    return out


def tool_read_variable(args: dict) -> dict:
    project = args.get("project")
    path = args.get("path")
    if not project or not path:
        return {"ok": False, "error": "ino_read_variable 需要 project 和 path"}
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    first = run_job("online", project, {"action": "read", "path": path})
    if args.get("stable"):
        if not first.get("ok"):
            return first
        return _stable_read(project, path, first)
    return first


def tool_write_variable(args: dict) -> dict:
    project = args.get("project")
    path = args.get("path")
    if not project or not path:
        return {"ok": False, "error": "ino_write_variable 需要 project 和 path"}
    if "value" not in args:
        return {"ok": False, "error": "ino_write_variable 需要 value"}
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    payload = {"action": "write", "path": path, "value": args["value"],
               "unforce": bool(args.get("unforce", False)),
               "write_mode": args.get("write_mode") or "write"}
    if payload["write_mode"] not in ("force", "write"):
        return {"ok": False, "error": "write_mode 只能是 force / write"}
    res = run_job("online", project, payload)
    if res.get("ok") and payload["write_mode"] == "force":
        res.setdefault("warnings", []).append(
            "本次是 write_mode=force：值被 FORCE 冻结，PLC 程序对同一变量的写回会被盖住；"
            "unforce 只解除强制、不会恢复原值。验证自动复位请用 write_mode='write' 或看行为。")
    return res


def tool_monitor_variables(args: dict) -> dict:
    project = args.get("project")
    variables = args.get("variables") or []
    if not project:
        return {"ok": False, "error": "ino_monitor_variables 需要 project"}
    if not isinstance(variables, list) or not variables:
        return {"ok": False, "error": "variables 必须是非空数组"}
    if len(variables) > 32:
        return {"ok": False, "error": "variables 最多 32 个（本次 %d 个）" % len(variables)}
    if not os.path.exists(project):
        return {"ok": False, "error": "project not found: %s" % project}
    try:
        duration_ms = int(args.get("duration_ms") or 5000)
        interval_ms = int(args.get("interval_ms") or 100)
        max_samples = int(args.get("max_samples") or 500)
    except (TypeError, ValueError):
        return {"ok": False, "error": "duration_ms / interval_ms / max_samples 必须是整数"}
    if duration_ms < 100 or duration_ms > 60000:
        return {"ok": False, "error": "duration_ms 必须在 100..60000 之间（收到 %s）" % duration_ms}
    if interval_ms < 10 or interval_ms > 10000:
        return {"ok": False, "error": "interval_ms 必须在 10..10000 之间（收到 %s）" % interval_ms}
    if max_samples < 1 or max_samples > 2000:
        return {"ok": False, "error": "max_samples 必须在 1..2000 之间（收到 %s）" % max_samples}
    payload = {
        "action": "monitor",
        "variables": variables,
        "duration_ms": duration_ms,
        "interval_ms": interval_ms,
        "max_samples": max_samples,
    }
    res = run_job("online", project, payload)
    d = res.get("data") if isinstance(res.get("data"), dict) else None
    if res.get("ok") and d is not None:
        ws = d.setdefault("warnings", [])
        if isinstance(ws, list):
            ws.append("monitor 逐变量顺序读，不是原子快照；刚切换状态时第 1 帧可能跨过渡期，别用第 1 帧下结论。")
        d["first_frame_may_be_transitional"] = True
        res["first_frame_may_be_transitional"] = True
    return res


def tool_eval(args: dict) -> dict:
    cfg = load_cfg()
    if not cfg.get("allow_eval", True):
        return {"ok": False, "error": "config.json 里 allow_eval=false，已禁用 ino_eval。"}
    code = args.get("code") or ""
    if not str(code).strip():
        return {"ok": False, "error": "ino_eval 需要 code"}
    res = run_job("eval", "", {"code": code})
    if res.get("ok") and isinstance(res.get("data"), dict) and res["data"].get("system_exit"):
        res["warning"] = "eval 捕获到 SystemExit；如果 IDE 开始退出，用 ino_ide(action='launch') 重起。"
    return res


def tool_ide(args: dict) -> dict:
    action = str(args.get("action") or "status").lower()
    if action == "status":
        return PERSIST.status()
    if action == "launch":
        try:
            session = PERSIST.ensure()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "起常驻 IDE 失败：%s" % exc, "status": PERSIST.status()}
        return {"ok": True, "session_dir": session, "status": PERSIST.status()}
    if action == "shutdown":
        res = PERSIST.shutdown()
        res["status"] = PERSIST.status()
        return res
    if action == "restart":
        PERSIST.shutdown()
        try:
            session = PERSIST.ensure()
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "重启常驻 IDE 失败：%s" % exc, "status": PERSIST.status()}
        return {"ok": True, "session_dir": session, "status": PERSIST.status()}
    if action == "clean":
        removed, kept = [], []
        for meta in PERSIST.sessions():
            name = os.path.basename(meta["session_dir"])
            if meta.get("alive") or meta["session_dir"] == PERSIST.session:
                kept.append(name)
                continue
            shutil.rmtree(meta["session_dir"], ignore_errors=True)
            removed.append(name)
        return {"ok": True, "root": PERSIST.root(), "removed": removed, "kept": kept}
    return {"ok": False, "error": "unknown action: %s" % action}


HANDLERS = {
    "ino_read_project": tool_read,
    "ino_write_pou": tool_write,
    "ino_build": tool_build,
    "ino_scaffold": tool_scaffold,
    "ino_netcfg": tool_netcfg,
    "ino_install_device": tool_install_device,
    "ino_set_tasks": tool_set_tasks,
    "ino_export_native": tool_export_native,
    "ino_native_ladder": tool_native_ladder,
    "ino_bus_order": tool_bus_order,
    "ino_list_templates": tool_list_templates,
    "ino_open_project": tool_open_project,
    "ino_frame": tool_frame,
    "ino_template": tool_template,
    "ino_form": tool_form,
    "ino_devices": tool_devices,
    "ino_connect": tool_connect,
    "ino_download": tool_download,
    "ino_read_variable": tool_read_variable,
    "ino_write_variable": tool_write_variable,
    "ino_monitor_variables": tool_monitor_variables,
    "ino_eval": tool_eval,
    "ino_ide": tool_ide,
}


# ------------------------------------------------------------------ JSON-RPC


def send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def reply(req_id, result=None, error=None) -> None:
    msg = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        msg["error"] = error
    else:
        msg["result"] = result
    send(msg)


def handle(req: dict) -> None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "initialize":
        reply(req_id, {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
        return
    if method in ("notifications/initialized", "initialized"):
        return
    if method == "ping":
        reply(req_id, {})
        return
    if method == "tools/list":
        reply(req_id, {"tools": TOOLS})
        return
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        handler = HANDLERS.get(name)
        if handler is None:
            reply(req_id, error={"code": -32601, "message": "unknown tool: %s" % name})
            return
        try:
            out = handler(args)
        except Exception:
            out = {"ok": False, "error": traceback.format_exc()}
        reply(req_id, {
            "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
            "isError": not bool(out.get("ok")),
        })
        return
    if req_id is not None:
        reply(req_id, error={"code": -32601, "message": "unknown method: %s" % method})


def main() -> None:
    # stdio 必须是 UTF-8（Windows 上管道默认会退化成 gbk，中文一写就炸）
    for stream, kwargs in ((sys.stdin, {"encoding": "utf-8"}),
                           (sys.stdout, {"encoding": "utf-8", "newline": "\n"}),
                           (sys.stderr, {"encoding": "utf-8"})):
        try:
            stream.reconfigure(**kwargs)
        except Exception:
            pass
    os.makedirs(JOB_ROOT, exist_ok=True)
    log("started, exe=%s" % EXE)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        try:
            handle(req)
        except Exception:
            log("handler crashed: %s" % traceback.format_exc())


if __name__ == "__main__":
    main()

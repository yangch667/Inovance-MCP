# -*- coding: utf-8 -*-
"""ino-mcp persistent watcher (IronPython 2.7, ASCII only).

Started by ino_mcp.py as:
    InoProShop.exe --profile=<profile> --runscript=<session>/watcher.py

The script binds the ScriptEngine globals into runner_lib, publishes
ready.signal, starts a worker thread and returns, so the IDE stays open.

Worker protocol (one command at a time, files written atomically):
    <session>/commands/<id>.json   {"id", "op", "project", "payload", "timeout_sec"}
    <session>/results/<id>.json    {"id", "ok", "data", "error", "trace", "elapsed_sec"}
    <session>/terminate.signal     clean shutdown request

Jobs run on the IDE primary thread via se.system.execute_on_primary_thread();
the worker never prints (printing from a background thread kills CODESYS).
"""
import io
import json
import os
import sys
import time
import traceback
import uuid

import scriptengine as se

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCH_PATH = os.path.join(HERE, "launch.json")
READY_PATH = os.path.join(HERE, "ready.signal")
TERMINATE_PATH = os.path.join(HERE, "terminate.signal")
HEART_PATH = os.path.join(HERE, "heartbeat")
ERROR_PATH = os.path.join(HERE, "error.signal")
STOPPED_PATH = os.path.join(HERE, "stopped.signal")
LOG_PATH = os.path.join(HERE, "watcher.log")
CMD_DIR = os.path.join(HERE, "commands")
RES_DIR = os.path.join(HERE, "results")

runner_lib = None
QUARANTINE = {"why": None}


# ---------------------------------------------------------------- file io


def log(msg):
    try:
        f = io.open(LOG_PATH, "a", encoding="utf-8")
        try:
            f.write(u"%s %s\n" % (time.strftime(u"%Y-%m-%d %H:%M:%S"), msg))
        finally:
            f.close()
    except Exception:
        pass


def _to_bytes(text):
    if isinstance(text, unicode):
        return text.encode("utf-8")
    return text


def _to_unicode(text):
    """Decode a byte string as UTF-8; never let a traceback become mojibake."""
    if isinstance(text, unicode):
        return text
    try:
        return text.decode("utf-8")
    except Exception:
        try:
            return text.decode("cp1252")
        except Exception:
            return text.decode("latin-1", "replace")


def write_json(path, obj):
    """Atomic write: unique .tmp -> rename (retry, Windows share violations)."""
    tmp = "%s.tmp-%s" % (path, uuid.uuid4().hex[:8])
    data = json.dumps(obj, ensure_ascii=False, default=str)
    f = io.open(tmp, "wb")
    try:
        f.write(_to_bytes(data))
    finally:
        f.close()
    for i in range(20):
        try:
            if os.path.exists(path):
                os.remove(path)
            os.rename(tmp, path)
            return True
        except Exception:
            if i == 19:
                log(u"write_json failed: %s" % path)
                return False
            time.sleep(0.05)


def read_json(path):
    f = io.open(path, "r", encoding="utf-8")
    try:
        return json.loads(f.read())
    finally:
        f.close()


def safe_remove(path):
    try:
        os.remove(path)
    except Exception:
        pass


class Capture(object):
    """Collects anything the job prints (print goes to sys.stdout)."""

    def __init__(self):
        self.parts = []

    def write(self, s):
        if not s:
            return
        try:
            self.parts.append(unicode(s))
        except Exception:
            try:
                self.parts.append(s.decode("utf-8", "replace"))
            except Exception:
                self.parts.append(u"<bytes>")

    def flush(self):
        pass

    def getvalue(self):
        return u"".join(self.parts)


# ---------------------------------------------------------------- execution


def run_on_primary(fn, timeout_sec):
    """Run fn() on the IDE primary thread; returns (finished, error_trace)."""
    from System.Threading import ManualResetEvent

    done = ManualResetEvent(False)
    box = {"error": None}

    def callback():
        try:
            fn()
        except Exception:
            box["error"] = traceback.format_exc()
        finally:
            try:
                done.Set()
            except Exception:
                pass

    try:
        se.system.execute_on_primary_thread(callback)
    except Exception:
        return False, traceback.format_exc()
    return bool(done.WaitOne(int(float(timeout_sec) * 1000))), box["error"]


def heartbeat(state):
    write_json(HEART_PATH, {"ts": time.time(), "pid": os.getpid(), "state": state})


def handle_command(path, name):
    cid = name[:-5] if name.endswith(".json") else name
    started = time.time()
    try:
        cmd = read_json(path)
    except Exception:
        # poison command: always answer, otherwise the server retries forever
        msg = _to_unicode(traceback.format_exc().splitlines()[-1])
        write_json(os.path.join(RES_DIR, cid + ".json"),
                   {"id": cid, "ok": False, "error": u"unreadable command: " + msg})
        safe_remove(path)
        return

    cid = cmd.get("id") or cid
    op = cmd.get("op") or u"read"
    timeout_sec = float(cmd.get("timeout_sec") or 600)

    if op == u"__ping__":
        write_json(os.path.join(RES_DIR, cid + ".json"),
                   {"id": cid, "ok": True, "pong": True, "pid": os.getpid(),
                    "python_version": sys.version})
        safe_remove(path)
        return

    if QUARANTINE["why"]:
        write_json(os.path.join(RES_DIR, cid + ".json"),
                   {"id": cid, "ok": False, "error": u"watcher quarantined: " + QUARANTINE["why"]})
        safe_remove(path)
        return

    state = {"ok": False, "data": None, "error": None, "trace": None}

    def job():
        state["data"] = runner_lib.execute(op, cmd.get("project"), cmd.get("payload") or {})
        state["ok"] = True

    cap = Capture()
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = cap, cap
    try:
        finished, err = run_on_primary(job, timeout_sec)
        if not finished:
            QUARANTINE["why"] = u"command %s timed out after %ss" % (cid, timeout_sec)
            state["error"] = QUARANTINE["why"]
        elif err is not None and not state["ok"]:
            state["trace"] = _to_unicode(err)
            state["error"] = state["trace"].splitlines()[-1]
    except Exception:
        state["trace"] = _to_unicode(traceback.format_exc())
        state["error"] = state["trace"].splitlines()[-1]
    finally:
        sys.stdout, sys.stderr = old_out, old_err

    elapsed = round(time.time() - started, 2)
    res = {
        "id": cid,
        "ok": bool(state["ok"]),
        "data": state["data"],
        "error": state["error"],
        "trace": state["trace"],
        "elapsed_sec": elapsed,
        "finished_at": time.time(),
    }
    out = cap.getvalue()
    if out:
        res["output"] = out[-4000:]
    ok_write = write_json(os.path.join(RES_DIR, cid + ".json"), res)
    if ok_write:
        safe_remove(path)
    log(u"%s %s ok=%s elapsed=%.2fs" % (op, cid, res["ok"], elapsed))


def shutdown():
    log(u"shutdown requested")

    def do_it():
        try:
            prj = se.projects.primary
            if prj is not None:
                prj.close()
        except Exception:
            log(u"close on shutdown failed")
        try:
            se.system.exit()
        except Exception:
            log(u"system.exit failed")

    try:
        run_on_primary(do_it, 20)
    except Exception:
        log(u"shutdown primary call failed: " + unicode(traceback.format_exc().splitlines()[-1]))
    try:
        write_json(STOPPED_PATH, {"ts": time.time()})
    except Exception:
        pass


def worker():
    log(u"worker started")
    last_beat = 0.0
    while True:
        try:
            if os.path.exists(TERMINATE_PATH):
                shutdown()
                return
            names = []
            try:
                names = sorted([n for n in os.listdir(CMD_DIR) if n.endswith(".json")])
            except Exception:
                names = []
            if names:
                handle_command(os.path.join(CMD_DIR, names[0]), names[0])
                continue
            now = time.time()
            if now - last_beat >= 2.0:
                last_beat = now
                heartbeat(u"idle")
            time.sleep(0.05)
        except Exception:
            log(u"worker loop error: " + unicode(traceback.format_exc().splitlines()[-1]))
            time.sleep(0.3)


def start():
    launch = read_json(LAUNCH_PATH)
    server_dir = launch.get("server_dir")
    if server_dir and server_dir not in sys.path:
        sys.path.insert(0, server_dir)
    global runner_lib
    import runner_lib as _rl
    runner_lib = _rl
    missing = runner_lib.bind(globals())
    runner_lib.set_paths(HERE)
    info = {
        "pid": os.getpid(),
        "session_id": launch.get("session_id"),
        "profile": launch.get("profile"),
        "lib_stamp": launch.get("lib_stamp"),
        "python_version": sys.version,
        "started_at": time.time(),
        "server_version": launch.get("server_version"),
    }
    write_json(READY_PATH, info)
    log(u"ready pid=%s profile=%s missing=%s" % (os.getpid(), launch.get("profile"), u",".join(missing or [])))
    from System.Threading import Thread, ThreadStart
    t = Thread(ThreadStart(worker))
    t.IsBackground = True
    t.Start()


try:
    start()
except Exception:
    log(u"startup failed: " + unicode(traceback.format_exc()))
    try:
        write_json(ERROR_PATH, {"error": unicode(traceback.format_exc())})
    except Exception:
        pass

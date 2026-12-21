#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""0.6.1 guardrails 单测：假 run_job，不启动 InoProShop、不碰 PLC。"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ino_mcp as m

ORIG_RUN_JOB = m.run_job
ORIG_JOB_ROOT = m.JOB_ROOT
ORIG_GATE = m.BUILD_GATE_PATH


class Fixture:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="inog-")
        self.proj = os.path.join(self.tmp, "demo.project")
        with open(self.proj, "w", encoding="utf-8") as fh:
            fh.write("project-v1")
        self.calls = []
        m.JOB_ROOT = self.tmp
        m.BUILD_GATE_PATH = os.path.join(self.tmp, "build_gate_state.json")

    def fake(self, responder):
        def run_job(op, project, payload=None, keep_dir=True):
            self.calls.append((op, project, dict(payload or {})))
            return responder(op, project, payload or {})
        m.run_job = run_job

    def close(self):
        m.run_job = ORIG_RUN_JOB
        m.JOB_ROOT = ORIG_JOB_ROOT
        m.BUILD_GATE_PATH = ORIG_GATE
        shutil.rmtree(self.tmp, ignore_errors=True)


def _gate_file(fx):
    with open(m.BUILD_GATE_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def test_default_copy_write_pou():
    fx = Fixture()
    try:
        def responder(op, project, payload):
            return {"ok": True, "data": {"touched": project}}
        fx.fake(responder)
        res = m.tool_write({"project": fx.proj, "pous": [{"name": "PRG_X", "implementation": "x := 1;"}]})
        assert res["ok"] and res["wrote_in_place"] is False, res
        assert res["mode"] == "copy" and res["copy_of"] == fx.proj
        assert res["project"] != fx.proj and os.path.exists(res["project"])
        assert open(fx.proj, encoding="utf-8").read() == "project-v1", "原件被改了"
        assert fx.calls[0][1] != fx.proj, "默认 copy 却把原件传给了 run_job"
        # explicit in_place works only after lock gone
        with open(fx.proj + ".~u", "w") as fh:
            fh.write("lock")
        r2 = m.tool_write({"project": fx.proj, "pous": [], "mode": "in_place"})
        assert not r2["ok"] and r2.get("locked") is True, r2
        os.remove(fx.proj + ".~u")
        r3 = m.tool_write({"project": fx.proj, "pous": [], "mode": "in_place"})
        assert r3["ok"] and r3["wrote_in_place"] is True and fx.calls[-1][1] == fx.proj
    finally:
        fx.close()


def test_default_copy_set_tasks():
    fx = Fixture()
    try:
        fx.fake(lambda op, project, payload: {"ok": True, "data": {"op": op}})
        res = m.tool_set_tasks({"project": fx.proj, "tasks": [{"name": "MainTask", "interval": "t#4ms"}]})
        assert res["ok"] and res["mode"] == "copy", res
        assert res["project"] != fx.proj and os.path.exists(res["project"])
        assert open(fx.proj, encoding="utf-8").read() == "project-v1"
        assert fx.calls[0][0] == "settasks" and fx.calls[0][1] != fx.proj
    finally:
        fx.close()


def test_write_mode_default_and_force_warning():
    fx = Fixture()
    try:
        def responder(op, project, payload):
            wm = payload.get("write_mode")
            return {"ok": True, "data": {"write_mode": wm, "forced": wm == "force"}}
        fx.fake(responder)
        r = m.tool_write_variable({"project": fx.proj, "path": "GVL.x", "value": "TRUE"})
        assert fx.calls[-1][2]["write_mode"] == "write", "默认 write_mode 不是 write"
        assert "warnings" not in r, r
        r2 = m.tool_write_variable({"project": fx.proj, "path": "GVL.x", "value": "TRUE", "write_mode": "force"})
        assert r2["ok"] and r2.get("warnings"), "显式 force 没有 warning"
        assert "FORCE" in r2["warnings"][0] and "unforce" in r2["warnings"][0]
        r3 = m.tool_write_variable({"project": fx.proj, "path": "GVL.x", "value": "TRUE", "write_mode": "write"})
        assert "warnings" not in r3
    finally:
        fx.close()


def test_stable_read():
    fx = Fixture()
    try:
        seq = [5, 5, 5, 6, 5]
        def responder(op, project, payload):
            return {"ok": True, "data": {"path": payload.get("path"), "value": seq.pop(0), "type": "INT"}}
        fx.fake(responder)
        r = m.tool_read_variable({"project": fx.proj, "path": "GVL.x", "stable": True})
        assert r["stable"] is True and r["attempts"] == 2 and len(r["samples"]) == 2, r
        assert r["samples"][0]["value"] == 5 and r["samples"][1]["value"] == 5
        assert len(fx.calls) == 2, "stable=true 应只读两次"
        r2 = m.tool_read_variable({"project": fx.proj, "path": "GVL.x", "stable": True})
        assert r2["stable"] is False and r2.get("warnings"), r2
        assert "不一致" in r2["warnings"][0]
        n0 = len(fx.calls)
        m.tool_read_variable({"project": fx.proj, "path": "GVL.x"})
        assert len(fx.calls) == n0 + 1, "稳定读不应影响默认单读"
    finally:
        fx.close()


def test_monitor_first_frame_warning():
    fx = Fixture()
    try:
        fx.fake(lambda op, project, payload: {"ok": True, "data": {"warnings": ["已有警告"], "samples": []}})
        r = m.tool_monitor_variables({"project": fx.proj, "variables": ["GVL.x"], "duration_ms": 1000})
        assert r["ok"] and r["first_frame_may_be_transitional"] is True
        assert any("第 1 帧" in w for w in r["data"]["warnings"])
        assert "已有警告" in r["data"]["warnings"]
        assert r["data"]["first_frame_may_be_transitional"] is True
    finally:
        fx.close()


def _build_ok(errors=0):
    return {"ok": errors == 0, "build_errors": errors, "build_warnings": 0, "build_ok": errors == 0,
            "data": {"errors": errors, "warnings": 0, "unchecked": []}}


def test_build_gate():
    fx = Fixture()
    try:
        state = {"build": _build_ok(0)}
        def responder(op, project, payload):
            act = payload.get("action")
            if op == "build":
                return dict(state["build"])
            if act == "download":
                return {"ok": True, "data": {"state": "run", "mode": "try"}}
            if act == "status":
                return {"ok": True, "data": {"state": "run", "connected": True, "application": "App"}}
            raise AssertionError("unexpected call %s %s" % (op, payload))
        fx.fake(responder)
        # (1) no build record -> blocked, no run_job at all
        r = m.tool_download({"project": fx.proj})
        assert not r["ok"] and r["build_gate"] == "blocked" and "build gate" in r["error"], r
        assert len(fx.calls) == 0
        # (2) build ok -> gate pass, download passes, post_check
        rb = m.tool_build({"project": fx.proj})
        assert rb["ok"], rb
        rec = _gate_file(fx)[m._proj_key(fx.proj)]
        assert rec["ok"] and rec["mode"] == "compile"
        ok, msg = m._build_gate_check(fx.proj)
        assert ok and "OK" in msg, msg
        rd = m.tool_download({"project": fx.proj})
        assert rd["ok"] and rd["build_gate"] == "passed" and rd["post_check"]["ok"] is True, rd
        # (3) file changed after build -> blocked
        with open(fx.proj, "a", encoding="utf-8") as fh:
            fh.write("x")
        ok2, msg2 = m._build_gate_check(fx.proj)
        assert not ok2 and "变过" in msg2, msg2
        # (4) skip flag bypasses
        n = len(fx.calls)
        rs = m.tool_download({"project": fx.proj, "skip_build_gate": True})
        assert rs["ok"] and rs["build_gate"] == "skipped" and len(fx.calls) > n, rs
        # (5) check_only does not satisfy gate
        state["build"] = _build_ok(0)
        rc = m.tool_build({"project": fx.proj, "check_only": True})
        assert rc["ok"], rc
        ok3, msg3 = m._build_gate_check(fx.proj)
        assert not ok3 and "check_only" in msg3, msg3
        # (6) failed build overwrites record with ok=False
        state["build"] = _build_ok(2)
        rf = m.tool_build({"project": fx.proj})
        assert not rf["ok"]
        ok4, msg4 = m._build_gate_check(fx.proj)
        assert not ok4 and "未通过" in msg4, msg4
        # (7) post_check reports non-run state as warning, not silent
        state["build"] = _build_ok(0)
        m.tool_build({"project": fx.proj})
        def bad_status(op, project, payload):
            if op == "build":
                return dict(state["build"])
            if payload.get("action") == "download":
                return {"ok": True, "data": {"state": "stop"}}
            if payload.get("action") == "status":
                return {"ok": True, "data": {"state": "stop", "connected": True}}
            raise AssertionError("unexpected")
        fx.fake(bad_status)
        rp = m.tool_download({"project": fx.proj})
        assert rp["ok"] and rp["post_check"]["ok"] is False
        assert any("state" in w for w in rp.get("warnings", [])), rp.get("warnings")
    finally:
        fx.close()


def test_tool_schema():
    t = {x["name"]: x for x in m.TOOLS}
    assert m.SERVER_VERSION == "0.6.1"
    assert t["ino_write_pou"]["inputSchema"]["properties"]["mode"]["default"] == "copy"
    assert t["ino_set_tasks"]["inputSchema"]["properties"]["mode"]["default"] == "copy"
    assert t["ino_write_variable"]["inputSchema"]["properties"]["write_mode"]["default"] == "write"
    assert "stable" in t["ino_read_variable"]["inputSchema"]["properties"]
    assert "skip_build_gate" in t["ino_download"]["inputSchema"]["properties"]
    assert "默认 mode=copy" in t["ino_write_pou"]["description"]
    assert "默认 write_mode" in t["ino_write_variable"]["description"]


TESTS = [test_default_copy_write_pou, test_default_copy_set_tasks, test_write_mode_default_and_force_warning,
         test_stable_read, test_monitor_first_frame_warning, test_build_gate, test_tool_schema]


if __name__ == "__main__":
    for fn in TESTS:
        fn()
        print("PASS", fn.__name__)
    print("ALL PASS: %d tests" % len(TESTS))

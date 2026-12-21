#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自检：握手 → 列工具 → 调 list_templates，结果写 selftest.json（不依赖控制台编码）。"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "ino_mcp.py")
OUT = os.path.join(HERE, "selftest.json")


def main():
    p = subprocess.Popen([sys.executable, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, encoding="utf-8")
    report = {}

    def send(obj):
        p.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        p.stdin.flush()

    def recv(timeout=180):
        t0 = time.time()
        while time.time() - t0 < timeout:
            line = p.stdout.readline()
            if not line:
                return None
            line = line.strip()
            if line:
                return json.loads(line)
        return None

    send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
          "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "selftest", "version": "1"}}})
    report["initialize"] = recv()

    send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tl = recv()
    report["tools"] = [t["name"] for t in tl["result"]["tools"]] if tl else []

    send({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
          "params": {"name": "ino_list_templates", "arguments": {}}})
    r = recv()
    report["list_templates_ok"] = bool(r and r["result"] and not r["result"].get("isError"))

    p.stdin.close()
    p.terminate()

    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print("selftest ok:", report.get("list_templates_ok"), "tools:", len(report.get("tools", [])))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 服务器冒烟测试：起 server，握手，列工具，调一个工具。"""
import json
import subprocess
import sys
import time

PY = sys.executable
SERVER = r"<INO_MCP_ROOT>\server\ino_mcp.py"


def main():
    tool = sys.argv[1] if len(sys.argv) > 1 else "ino_read_project"
    if len(sys.argv) > 2:
        raw = sys.argv[2]
        if raw.lower().endswith(".json"):
            with open(raw, "r", encoding="utf-8-sig") as fh:
                args = json.load(fh)
        else:
            args = json.loads(raw)
    else:
        args = {"project": r"<WORKSPACE>\InoProShop_ST_Demo_20261111\InoProShop_ST_Demo_20261111.project"}

    p = subprocess.Popen([PY, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, encoding="utf-8")

    def send(obj):
        p.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        p.stdin.flush()

    def recv(timeout=120):
        t0 = time.time()
        while time.time() - t0 < timeout:
            line = p.stdout.readline()
            if not line:
                return None
            line = line.strip()
            if not line:
                continue
            return json.loads(line)
        return None

    send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
          "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}})
    print("initialize ->", json.dumps(recv(), ensure_ascii=False)[:300])

    send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    r = recv()
    print("tools/list ->", [t["name"] for t in r["result"]["tools"]])

    t0 = time.time()
    send({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": tool, "arguments": args}})
    r = recv(timeout=200)
    print("elapsed %.1fs" % (time.time() - t0))
    if r is None:
        print("NO RESPONSE")
    else:
        text = r["result"]["content"][0]["text"]
        print("isError:", r["result"].get("isError"))
        print(text[:3000])
        with open(r"<INO_MCP_ROOT>\server\last_response.json", "w", encoding="utf-8") as fh:
            fh.write(text)

    p.stdin.close()
    p.terminate()
    try:
        err = p.stderr.read()
    except Exception:
        err = ""
    if err:
        print("--- server stderr ---")
        print(err[:2000])


if __name__ == "__main__":
    main()

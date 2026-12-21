# ino-mcp — InoProShop MCP（0.6.1）

把 InoProShop（汇川 AM/中型 PLC，CODESYS 3.5.11 内核）的读工程、改 POU、编译、建 EtherCAT、组态和在线调试封装成 MCP stdio server，共 **23 个工具**。本目录是公开仓库版，只包含可复现所需的 `server/` 核心源码和 5 套模板工程（3 个可用型号模板 + `_base` + `program-v1`）。

## 环境

- Windows + InoProShop（实测 V1.9.1.6，CODESYS V3.5.11.51）
- CPython 3.11+（server 只用标准库，无 pip 依赖）；InoProShop 内部用 IronPython 2.7 跑 `runner*.py` / `watcher.py`
- 使用前请先读 [`docs/InoProShop_避坑手册.agent.md`](../../docs/InoProShop_避坑手册.agent.md)

## 首次配置（必做）

1. 把仓库放到你本机一个独立目录（例如 `C:\tools\ino-mcp`），**不要**放在 InoProShop 安装目录里。
2. 编辑 `server/config.json`：
   - 把所有 `<INO_MCP_ROOT>` 换成本目录的绝对路径（Windows 路径用双反斜杠）；
   - `exe` → 本机 `InoProShop.exe` 的绝对路径；
   - `profile` → 列 `%ProgramFiles%\...\CODESYS\Profiles\*.profile` 里**实际存在**的 profile 名（不同机器不同，勿照抄）；
   - `job_root` → 可写目录（例如 `C:\tools\ino-mcp\_jobs`）；
   - `templates` 保留随包的 `ac703-st` / `am521-st` / `frame-30` 即可。
3. 启动（stdio，不是 HTTP 服务，不需要端口）：

```powershell
python .\server\ino_mcp.py
```

4. 在 MCP 客户端里登记一个 stdio server：command 用你的 Python，args 指向 `server\ino_mcp.py` 的绝对路径。例如通用 `mcpServers` 形式：

```json
{
  "mcpServers": {
    "inoproshop": {
      "command": "python",
      "args": ["C:\\tools\\ino-mcp\\plc\\ino-mcp\\server\\ino_mcp.py"]
    }
  }
}
```

## 自测

```powershell
python .\server\selftest.py                 # 握手 + tools/list(23) + ino_list_templates；写 selftest.json
python .\server\test_guardrails_0_6_1.py      # 0.6.1 护栏离线单测（假 run_job，不启动 IDE）
```

`selftest.py` 只走协议握手和模板列表，不启动 InoProShop；前提是先在 `config.json` 填好路径。

## 0.6.1 默认护栏（兼容性要点）

- `ino_write_pou` / `ino_set_tasks`：默认 `mode=copy`，写副本（路径形如 `*.edited-HHMMSS.project`），原件不动；显式 `mode=in_place` 才改原件。
- `ino_write_variable`：默认 `write_mode=write`（`set_prepared_value` + `write_prepared_values`，非强制）；显式 `write_mode=force` 才强制，并在回包中警告。
- `ino_read_variable(stable=true)`：约 0.5s 后连读两次，返回 `stable` / `attempts` / `samples`；`ino_monitor_variables` 会提示逐变量顺序读不是原子快照、首帧可能过渡。
- `ino_download`：先过 build gate（同一工程最近一次 `ino_build` 的 compile 成功且工程文件未变；`skip_build_gate=true` 可显式跳过），成功后附 `post_check`（state==run）。
- `ino_export_native` / `ino_native_ladder`：LD/FBD/CFC 的文字梯形图与 native XML 可在不改工程的前提下读。

## 目录

```text
plc/ino-mcp/
├── README.md                  ← 本文件
├── server/                    ← MCP 服务器核心
│   ├── ino_mcp.py             ← stdio JSON-RPC，23 个工具（以 TOOLS 为准）
│   ├── runner.py / runner_lib.py / watcher.py / persist_engine.py
│   ├── native_ladder_lib.py / new_template.py / read_bus_order.ps1
│   ├── config.json            ← 首次使用要改这里的路径
│   ├── devices_index.json
│   ├── selftest.py / test_client.py / test_guardrails_0_6_1.py
│   └── README.md              ← 工具参数与返回值的详细说明
└── templates/
    ├── AC703/AC703.project
    ├── AM521/AM521.project
    ├── FRAME30/FRAME30.project
    ├── _base/base.project
    └── program-v1/{manifest.json,objects.json}
```

开发机里的自包含 `runtime/python`、`_jobs`、`out`、`doctor.ps1` 等 DSH 专用脚本/日志未随公开仓库发布。

## 进一步阅读

- `server/README.md`：23 个工具逐个参数、返回格式、模板库和已知限制。
- `../../docs/InoProShop_避坑手册.agent.md`：INV 规则表 / 现象→动作 / 错误码速查。
- 工具行为以 `server/ino_mcp.py` 的 `TOOLS` 定义为准。

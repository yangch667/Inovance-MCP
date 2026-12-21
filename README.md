# 汇川MCP — PLC + 触摸屏 MCP 与避坑手册

> 公开脱敏版。面向汇川 PLC（InoProShop / CODESYS）和触摸屏（InoTouchPad / IT7070）的 MCP 工具集合。

仓库里有两套互相独立的 MCP 服务器（都是本地 stdio，不需要服务器或联网）：

| 目录 | 是什么 |
|---|---|
| [`plc/ino-mcp/`](plc/ino-mcp/README.md) | **InoProShop MCP 0.6.1**：23 个工具，读写 POU、编译、建 EtherCAT 网络、在线读写变量等 |
| [`hmi/it7070-mcp-poc-kit-v1.0.0/`](hmi/it7070-mcp-poc-kit-v1.0.0/README.md) | **IT7070 触摸屏 MCP PoC 套件**：基于 itpeasy 0.7.9 + 本地护栏（`0.7.9+guardrails.20261221`），含 32 个 MCP 工具、复现脚本与基线 |
| [`docs/`](docs/) | 两本对应的避坑手册（公开脱敏版） |

## 先看哪里

- 做 PLC → [`plc/ino-mcp/README.md`](plc/ino-mcp/README.md)，再读 [`docs/InoProShop_避坑手册.agent.md`](docs/InoProShop_避坑手册.agent.md)
- 做触摸屏 → [`hmi/it7070-mcp-poc-kit-v1.0.0/README.md`](hmi/it7070-mcp-poc-kit-v1.0.0/README.md)，再读 [`docs/触摸屏_避坑手册.agent.md`](docs/触摸屏_避坑手册.agent.md)
- 只看踩过的坑 → `docs/` 里按编号查（INV-xx / TSC-xx）

## 实测环境（不是硬性要求）

- Windows 10/11 x64
- PLC：InoProShop V1.9.1.6，CODESYS V3.5.11.51
- 触摸屏：InoTouchPad V1R8C01SPC0Beta（exe 1.8.1.0-5），IT7070E（800×480，非旋转）
- Python 3.11+（PLC server 只用标准库；触摸屏 kit 用 Python 3.11+ 和自带 wheel）

其它版本/型号请先按对应手册做门禁验证，不要直接假设兼容。

## PLC：3 步启动

1. 打开 [`plc/ino-mcp/server/config.json`](plc/ino-mcp/server/config.json)，把 `<INO_MCP_ROOT>` 换成本目录的绝对路径，并按本机改 `exe` / `profile`（`profile` 用 InoProShop 的 Profiles 目录里实际文件名）和 `job_root`。
2. 在一个终端里启动 stdio server：`python plc\ino-mcp\server\ino_mcp.py`（不要双击运行；它等 MCP 客户端通过 stdin/stdout 说话）。
3. 在你的 MCP 客户端里登记这个 stdio command。通用 `mcpServers` 写法示例：

```json
{
  "mcpServers": {
    "inoproshop": {
      "command": "python",
      "args": ["<仓库绝对路径>\\plc\\ino-mcp\\server\\ino_mcp.py"]
    }
  }
}
```

更详细：`plc/ino-mcp/README.md` 与 `plc/ino-mcp/server/README.md`。

## 触摸屏：3 步启动

在 PowerShell 中进入 `hmi\it7070-mcp-poc-kit-v1.0.0\`：

```powershell
.\scripts\bootstrap.ps1 -PythonExe '<PYTHON_EXE>'   # 只在本目录建 .venv，离线安装带护栏的 wheel
.\.venv\Scripts\python.exe .\scripts\check_environment.py
.\.venv\Scripts\python.exe .\scripts\run_poc.py --tag first
```

只有 `check_environment.py` 最后一行是 `RESULT: READY_FOR_POC` 才继续。bootstrap 会生成 `mcp-config.local.json`（通用 stdio 启动配置，不自动注册到任何软件）。

这需要 **InoTouchPad V1R8C01SPC0Beta + IT7070E**；其它版本请停下，不要升级/降级或盲用。若只想接 MCP 直接调工具，看 kit README 的“接入”与 `GUARDRAILS_20261221.md`。

## 安全提醒（动手前请读）

- `ino_download` / `ino_write_variable` / `ino_eval` / `itp_hmiproj_*` 写入类工具可能改 PLC 程序或工程文件。**默认先改副本、先读手册；在线下载/写入前先确认目标**。
- PLC 0.6.1 默认保护：`ino_write_pou` / `ino_set_tasks` 默认 `mode=copy`；`ino_write_variable` 默认 `write_mode=write`（非强制）；`ino_download` 要过 build gate；`ino_read_variable(stable=true)` 做双读。
- 触摸屏 itpeasy 对 `.hmiproj` 的直接读写属于其上游自述的非官方接口，可能受厂商条款约束；只在批准用的隔离副本上试，并先看 `SOURCES.md`。

## 脱敏说明

为了公开分享，本仓库做过去敏：不含 `.venv`、运行时 Python、node_modules、日志、真实工程与原始报告；客户名称、现场内网 IP、主机名/用户名、口令措辞、本机绝对路径及部分项目代号/现场条码已被替换或删除。

文中常见占位符：`<INO_MCP_ROOT>`（PLC 根目录）、`<KIT_ROOT>`（触摸屏 kit 根目录）、`<PROJECT_ROOT>`、`<PLC_IP>`、`<HMI_IP>`、`<PC_NAME>`、`<USERNAME>`、`<USER_HOME>`。请替换成你的本机值。

## 许可与第三方

- 本仓库新增的源码与文档（除特别说明外）：MIT，见 [`LICENSE`](LICENSE)。
- `itpeasy` 0.7.9：MIT，Copyright (c) 2026 itpeasy contributors — https://github.com/zhiliaooo/itpeasy ；许可见 [`third_party/itpeasy-LICENSE.txt`](hmi/it7070-mcp-poc-kit-v1.0.0/third_party/itpeasy-LICENSE.txt)。本仓库分发的是**加了本地补丁**的 wheel，原版在 `dist/upstream/`，差异在 `patches/`。
- InoProShop、CODESYS、InoTouchPad、IT7070 等名称/软件归各自权利人；本仓库不含它们的安装包，与厂商无关联/未获背书。

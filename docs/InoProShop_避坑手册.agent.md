---
title: InoProShop 操作与避坑手册（Agent 速读版）
doc_type: agent_brief
app: InoProShop V1.9.1.6
kernel: CODESYS V3.5.11
last_updated: 2026-12-21（结构简化索引 + 0.6.1 护栏 INV-97…100）
status: authoritative（2026-11-13 用户决定：唯一权威版，用户本人也只读这份）
archive: ./InoProShop_避坑手册.md, ./InoProShop_避坑手册.html（历史归档，不再维护）
plugin_doc: ./插件_避坑手册.agent.md（DSH 插件 / 内置 CUA / dsh-pilot 的通用口径；wincu 已停用）
tags:
  - InoProShop
  - CODESYS
  - ST
  - PLC
  - ModbusTCP
  - HMI
  - ComputerUse
---

# InoProShop Agent Brief

> **公开脱敏版**：客户名称、内网 IP、机器名/用户名、口令措辞与本机绝对路径已替换为占位符（如 `<PLC_IP>`、`<USERNAME>`、`<PROJECT_ROOT>`）。部分客户相关的编码/品番已改为占位符；原始记录保留在作者本地。


> **2026-11-13 起：本文件是唯一权威版**（用户本人也只读这一份）。规则用 `MUST / MUST NOT`，故障用“现象 → 动作”。
> **2026-12-15 结构简化**：88 条规则编号不变；§0.5 索引（编号→一句话）→ §1 规则表（每条 ≤300 字符）→ 长条目完整原文在文末「附录 A. 规则详情」。原文备份在 `<WORKSPACE>\_handbook_simplify_backup_20261215\`。
> `InoProShop_避坑手册.md` / `.html` 与各版交接文档**不再维护**，只作历史归档；新规矩一律追加到本文件（INV 表 + 对应 §）。

## 0. 读取顺序

> 快查：先看 §0.5「规则索引」；完整规则在 §1 表，长条目原文在 附录 A 详情。

1. 先读 [硬约束](#1-硬约束)，再执行任何工程操作。
2. 新建/改 ST：读 [ST 工作流](#2-st-工作流)。
3. 遇到报错：直接查 [现象 → 动作](#3-现象--动作) 和 [错误码](#4-错误码速查)。
4. 涉及通讯/HMI：读 [通讯](#5-通讯要点) 和 [HMI 符号](#6-hmi-符号配置)。
5. 用 Computer Use 操作 GUI：读 [桌面操作协议](#7-computer-use-协议)。

## 0.5 规则索引（编号 → 一句话；完整规则见 §1 表，长条目原文见 附录 A 详情）

| 编号 | 一句话（定位用） |
|---|---|
| INV-01 | 工程 `MUST` 放在独立目录，例如 `<WORKSPACE>\...`；`MUST NOT` 放在 InoProShop 安装目录或… |
| INV-02 | 同一个 `.project` `MUST` 只开一个 IDE 实例；工程被 IDE 占用时，外部脚本访问可能无限卡住且无日志 |
| INV-03 | 新建工程后 `MUST` 先另存 `_基线.project`；每次完成一个功能再另存带日期的版本 |
| INV-04 | PLC 型号/固件 `MUST` 和现场一致；不要因为默认型号能建工程就直接沿用 |
| INV-05 | `F11` 是增量编译；改了库、设备树、任务配置后 `MUST` 用 `Ctrl+Shift+F11` 全量重新生成 |
| INV-06 | 在线修改只适用于 ST 程序体和部分变量初值；加/删/改变量、改任务、改 POU 接口、改库/设备树 `MUST` 重新下载 |
| INV-07 | 改结构后下载，`MUST NOT` 勾“保持变量”，避免脏数据 |
| INV-08 | ST 代码 `MUST` 写在实现区；声明区只放 `PROGRAM ... VAR ... END_VAR` |
| INV-09 | `TON.Q` 是电平不是脉冲；`IN` 一直 TRUE 时 `Q` 到时间后一直 TRUE |
| INV-10 | 串口参数 `MUST` 和枪一致，常见 `9600 / 8 / N / 1`；收数 `MUST` 按结束符切帧，不能假设“一次读=一帧” |
| INV-11 | 串口读 `MUST NOT` 放在 2ms 任务里；放 10–20ms 任务或单独通讯任务 |
| INV-12 | Modbus TCP 中枪做 Server、PLC 做 Client；`MUST` 核对 IP、功能码、起始地址、通道长度、I/O 映射 |
| INV-13 | 枪的 Modbus 结果区是低字节在前；解析 `MUST` 先取低字节再取高字节 |
| INV-14 | CODESYS `STRING` 下标从 0 开始；`MUST NOT` 按 1 起始赋值，否则第 0 字节恒为 0 |
| INV-15 | HMI 要读的变量 `MUST` 进符号配置，并且至少被一个 POU 使用；改完 `MUST` 全量编译生成 XML |
| INV-16 | 脚本 `MUST NOT` 在工程被 IDE 打开时跑 `projects.open`；会报 NullReference 或卡死 |
| INV-17 | 脚本改工程 `MUST` 先改副本，改完回读关键行；校验编译 `MUST` 用… |
| INV-18 | 编辑 LD/CFC 的声明区可能卡死 IDE；脚本只改 ST 对象 |
| INV-19 | 任何下载、删除、覆盖、在线写入 `MUST` 先得到用户明确确认；默认只做离线编译和保存 |
| INV-20 | 用 Computer Use 时，输入前 `MUST` 先确认前台窗口；布局变化后 `MUST` 重新截图，不能复用旧坐标 |
| INV-21 | IDE `MUST` 默认常开：改完只 `Ctrl+S`，不关进程/不关工程 |
| INV-22 | 需要跑 `--runscript` 时 `MUST` 走「接管协议」：存盘 → 确认 `.projectbackup` 更新 →… |
| INV-23 | 常开时跑脚本 `MUST` 用副本（`run_shadow_read.ps1`）；`MUST NOT` 对正被 IDE 打开的原件… |
| INV-24 | 目标窗口最小化时 `AppActivate`/`SetForegroundWindow` 无效，`MUST` 先… |
| INV-25 | MCP 桥条目在 `cordis.patch.yml` 里 `MUST` 写成 `- insert:` + `name:… |
| INV-26 | 加 PLC 型号模板 `MUST` 走脚本：`device_repository.create_device_identification(… |
| INV-27 | IDE「检查/编译」只检查任务可达的代码；新 POU 必须挂任务，否则 0 错误也漏检 |
| INV-28 | 用脚本建对象时 `MUST` 给 GVL/DUT 显式 `kind`（`gvl`/`dut`）；漏了会按默认 `pou` 建成… |
| INV-29 | 用户常开 Computer Use 并在用这台机器：代理有手和眼，需要时 `MAY` 直接接管键盘鼠标（截图→定位→点击/输入，按… |
| INV-30 | `@jiyr0119/dsh-workspace-explorer`（工作区文件面板）只给 UI、不给代理工具（`tools:… |
| INV-31 | 三次原则 |
| INV-32 | 用户新开项目时，`MUST` 先让他按 [`InoProShop_MCP_新项目开工.md`](InoProShop_MCP_新项目开工.m… |
| INV-33 | 桌面操作（2026-12-15 起；CAD 画图除外）默认用内置「自动电脑操作」CUA |
| INV-34 | EtherCAT 主站的 `网络名称` `MUST` 填真实网卡名（或留空） |
| INV-35 | EtherCAT 从站加设备用 master.add(name,type,id,version,"") 5 参；从站 type=65 |
| INV-36 | ino-mcp 资产全在 <INO_MCP_ROOT>，用自包含解释器，不依赖 .dsh |
| INV-37 | 读总线顺序 `MUST` 用 `ino_bus_order`（UIA 读 IDE 树），不要靠 `get_children()`。 |
| INV-38 | 改了 `ino_mcp.py`（加工具/改描述）后，当前 DSH 会话的工具表不会自己变——`initialize` 握手时定死 |
| INV-39 | 装设备描述用全局对象 device_repository（不是 system/projects） |
| INV-40 | 任务 interval/priority 可脚本改；读回格式不统一别按字符串比大小，用 ino_set_tasks |
| INV-41 | LD/FBD/CFC 的图形代码能脚本读了 |
| INV-42 | textual_declaration/implementation 是 ScriptTextDocument，正文取 .text… |
| INV-43 | ESI（`<EtherCATInfo>`）只能走 IDE 对话框装，但流程是确定的 |
| INV-44 | 用户决定（2026-11-12，别再问 / 别擅自改工程） |
| INV-45 | 设备仓库「型号」解析（合并表单 / 自动建网络的地基，2026-11-12 实测） |
| INV-46 | 合并建工程（`ino_frame(form=...)` 建框架 + 建 EtherCAT 网络，2026-11-12 实测） |
| INV-47 | 表单：好看的表格也能解析（2026-11-12） |
| INV-48 | 耦合器/远程 IO 必须自带模块（2026-11-12 实测） |
| INV-49 | 大工程的耗时与超时（2026-11-12 实测） |
| INV-50 | 接口与耦合器子模块（2026-11-12 实测） |
| INV-51 | GUI 输入前先确认焦点（2026-11-12 教训） |
| INV-52 | 桌面后端现状（2026-12-15 更新） |
| INV-53 | IO 映射 CSV 的真实格式（2026-11-13 实测：设备树右键「导出映射到CSV…」） |
| INV-54 | 「从CSV导入映射」的真实语义（2026-11-13 实测：改 2 行变量名 → 导入 → Ctrl+S → 重开导出 → native… |
| INV-55 | 文档单一入口（2026-11-13 用户决定） |
| INV-56 | 分工：伺服/电机参数归用户（2026-11-13 用户决定，基于 IO 映射 CSV 实测） |
| INV-57 | GVL 也能用 `ino_write_pou` 写（2026-11-13 实测：DEMO01_New 的 `GVL_IO` 一次写 171 点） |
| INV-58 | 模板包写入（`op_template`，2026-11-13 实测） |
| INV-59 | NIC 只能人工填 + 手与眼 OCR 已坏（2026-11-13） |
| INV-60 | 编译消息类别必须硬编码兜底（2026-11-16，借鉴 codesys-mcp-persistent 并在常驻会话实测） |
| INV-61 | `/* */` 块注释 SP11 不支持（2026-11-16） |
| INV-62 | 常驻会话（watcher）硬事实（2026-11-16 探针四 + 实测，V1.9.1.6） |
| INV-63 | ino-mcp 0.2.0 常驻引擎（2026-11-16 实测） |
| INV-64 | 模板包工具化 + 表单 v2 + 模块父设备（2026-11-16，ino-mcp 0.3.0 实测） |
| INV-65 | 参考实现 codesys-mcp-persistent 0.7.1 在汇川上的设备/编译对照（2026-11-16 实跑… |
| INV-66 | 术语（2026-11-16 用户定义，别再混） |
| INV-67 | 在线调试与 eval 逃生口（ino-mcp 0.4.0，2026-11-16 落地/首测） |
| INV-68 | GVL 新增带 `AT %MB` 的全局量：地址冲突要按「符号 XML + GVL 声明」全集判断（2026-11-20 实测，DEMO01） |
| INV-69 | 上位机（C#/MES）↔ PLC 联调验证口径（2026-11-21 DEMO01 实测，实物 PLC） |
| INV-70 | C# 上位机（DEMO01-TEC）改码/编译/部署（2026-11-21 实测） |
| INV-71 | 把改造过的 FB/GVL 移植到另一台机的工程（2026-11-21 三代 DEMO01 实测口径） |
| INV-72 | 上位机工程目录会被用户改名：以「运行中进程路径」为准（2026-11-21 踩坑） |
| INV-73 | wincu 桌面自动化（WinForms 上位机）新细节（2026-11-21 实测；wincu 已于 2026-12-15 停用… |
| INV-74 | LD/FBD 出文字梯形图 `ino_native_ladder`（2026-12-04 实测，DEMO01） |
| INV-75 | `ino_download` 的 create_boot_application 在 V1.9.1.6 上必失败（2026-12-09… |
| INV-76 | CODESYS/InoProShop ST 字符串函数实测口径（2026-12-09，扫码枪工程 `PRG_ST_PROBE` 真机跑出… |
| INV-77 | 在线写入 / 下载 / RETAIN 的真口径（2026-12-10 实测，扫码枪工程 AC703） |
| INV-78 | 需要人手时直接开口（2026-12-10 主人明确要求，长期有效） |
| INV-79 | 在线读一条变量约 5.5 s + 短脉冲必须靠 PLC 边沿计数取证（2026-12-10 实测，<示例项目> AC703） |
| INV-80 | 写工程前先 disconnect + 别信 ino_build 的 ok（2026-12-10 实测，<示例项目>） |
| INV-81 | 任务周期要在工程里实测，脉宽会被量化（2026-12-10，<示例项目>） |
| INV-82 | 强制写会盖住「程序写回」的状态位，验证清理逻辑只能看行为（2026-12-10 实测踩坑） |
| INV-83 | InoTouchPad 的变量来自 InoProShop「符号配置」导出的 XML，不是自动同步（2026-12-10 实测） |
| INV-84 | 取消强制 ≠ 恢复原值；断电重启后 8 位归 0 会把本体锁成 1 号（2026-12-11 实测，<示例项目>） |
| INV-85 | D2 = 字符数 + 2；「75」先问清是哪一个（2026-12-14 实测，<示例项目>） |
| INV-86 | 把「静默早停」做成可观测位（2026-12-14，<示例项目> FB_HikIDH3000） |
| INV-87 | 不用强制的「写入值」脚本路径（2026-12-15 <示例项目>实测） |
| INV-88 | ino-mcp 0.6.0 真机：write_mode=write 非强制写且 PLC 自复位；value_text 去引号… |

## 1. 硬约束

| ID | 规则 |
|---|---|
| INV-01 | 工程 `MUST` 放在独立目录，例如 `<WORKSPACE>\...`；`MUST NOT` 放在 InoProShop 安装目录或 `Program Files` 下。 |
| INV-02 | 同一个 `.project` `MUST` 只开一个 IDE 实例；工程被 IDE 占用时，外部脚本访问可能无限卡住且无日志。 |
| INV-03 | 新建工程后 `MUST` 先另存 `_基线.project`；每次完成一个功能再另存带日期的版本。 |
| INV-04 | PLC 型号/固件 `MUST` 和现场一致；不要因为默认型号能建工程就直接沿用。 |
| INV-05 | `F11` 是增量编译；改了库、设备树、任务配置后 `MUST` 用 `Ctrl+Shift+F11` 全量重新生成。 |
| INV-06 | 在线修改只适用于 ST 程序体和部分变量初值；加/删/改变量、改任务、改 POU 接口、改库/设备树 `MUST` 重新下载。 |
| INV-07 | 改结构后下载，`MUST NOT` 勾“保持变量”，避免脏数据。 |
| INV-08 | ST 代码 `MUST` 写在实现区；声明区只放 `PROGRAM ... VAR ... END_VAR`。 |
| INV-09 | `TON.Q` 是电平不是脉冲；`IN` 一直 TRUE 时 `Q` 到时间后一直 TRUE。要计次 `MUST` 自己复位 `IN` 或用 `R_TRIG`。 |
| INV-10 | 串口参数 `MUST` 和枪一致，常见 `9600 / 8 / N / 1`；收数 `MUST` 按结束符切帧，不能假设“一次读=一帧”。 |
| INV-11 | 串口读 `MUST NOT` 放在 2ms 任务里；放 10–20ms 任务或单独通讯任务。 |
| INV-12 | Modbus TCP 中枪做 Server、PLC 做 Client；`MUST` 核对 IP、功能码、起始地址、通道长度、I/O 映射。 |
| INV-13 | 枪的 Modbus 结果区是低字节在前；解析 `MUST` 先取低字节再取高字节。 |
| INV-14 | CODESYS `STRING` 下标从 0 开始；`MUST NOT` 按 1 起始赋值，否则第 0 字节恒为 0。 |
| INV-15 | HMI 要读的变量 `MUST` 进符号配置，并且至少被一个 POU 使用；改完 `MUST` 全量编译生成 XML。 |
| INV-16 | 脚本 `MUST NOT` 在工程被 IDE 打开时跑 `projects.open`；会报 NullReference 或卡死。 |
| INV-17 | 脚本改工程 `MUST` 先改副本，改完回读关键行；校验编译 `MUST` 用 `system.get_messages(guid)`（`guid` 来自 `system.get_message_categories(True)`），不要再靠截图。 |
| INV-18 | 编辑 LD/CFC 的声明区可能卡死 IDE；脚本只改 ST 对象。 |
| INV-19 | 任何下载、删除、覆盖、在线写入 `MUST` 先得到用户明确确认；默认只做离线编译和保存。 |
| INV-20 | 用 Computer Use 时，输入前 `MUST` 先确认前台窗口；布局变化后 `MUST` 重新截图，不能复用旧坐标。 |
| INV-21 | IDE `MUST` 默认**常开**：改完只 `Ctrl+S`，不关进程/不关工程。 |
| INV-22 | 需要跑 `--runscript` 时 `MUST` 走「接管协议」：存盘 → 确认 `.projectbackup` 更新 → 用户同意后关 IDE → 跑脚本 → 重开并截图确认。 |
| INV-23 | 常开时跑脚本 `MUST` 用**副本**（`run_shadow_read.ps1`）；`MUST NOT` 对正被 IDE 打开的原件 `projects.open`。 |
| INV-24 | 目标窗口最小化时 `AppActivate`/`SetForegroundWindow` 无效，`MUST` 先 `ShowWindow(hwnd, 9)` 恢复；确认前台标题后才输入。 |
| INV-25 | MCP 桥条目在 `cordis.patch.yml` 里 `MUST` 写成 `- insert:` + `name: "@deepseek-ai/dsh-mcp-client"`；只写 `- id:` 不给 `name` 会被 loader **静默丢弃**（YAML 正常、`selftest.py` 全过，但工具就是不出现）。改前备份，存盘即热加载，不用重启 DSH。 |
| INV-26 | 加 PLC 型号模板 `MUST` 走脚本：`device_repository.create_device_identification(type, id, version)` + 根设备 `dev.update(id, u"")` + `save()`（`server\new_template.py`）；三元组从 `Repository\Devices\<type>\<id>\<version>` 目录名取。`MUST NOT` 手工在 GUI 里搭模板，也 `MUST NOT` 反编译 `.project` 改型号。 |
| INV-27 | **IDE「检查/编译」只检查任务可达的代码；新 POU 必须挂任务，否则 0 错误也漏检**（详见 §INV-27） |
| INV-28 | 用脚本建对象时 `MUST` 给 GVL/DUT 显式 `kind`（`gvl`/`dut`）；漏了会按默认 `pou` 建成 PROGRAM，全局量全部不存在（症状：一编几百个「没有定义标识符」）。 |
| INV-29 | 用户常开 Computer Use 并在用这台机器：**代理有手和眼**，需要时 `MAY` 直接接管键盘鼠标（截图→定位→点击/输入，按 INV-20 先确认前台窗口、布局变了重新截图）。接管前 `MUST` 先说明要做什么；破坏性操作仍按 INV-19 先确认。 |
| INV-30 | `@jiyr0119/dsh-workspace-explorer`（工作区文件面板）**只给 UI、不给代理工具**（`tools: []`/`skills: []`），代理找文件 `MUST` 仍走 `glob`/`grep`/`read`。2026-11-11 接管键鼠实测它**是能用的**：树正常、文件名搜索 11 项、内容搜索 53 行带行号；**点文件 = 往输入框插 `@引用`（不是预览）**。面板打开后 `MUST` 等 1–2 秒再看，否则会误判成空白（我第一版就误判过，写进了手册又改回来）。 |
| INV-31 | **三次原则**：同一个问题连续 3 次尝试仍没找到答案/最优解，`MUST` 停下来向用户求助——说清「试过什么 + 现在报什么 + 我的两个候选判断」，`MUST NOT` 闷头试第 4 次。这个 MCP 是用户和代理**一起搭**的（用户原话：任重而道远），卡住了要一起定方向，不要独自硬扛。 |
| INV-32 | 用户新开项目时，`MUST` 先让他按 `InoProShop_MCP_新项目开工.md`（开发机文档，未随仓库发布） §1 给「形态/工程/目标/验收」四要素；**缺哪项就只问哪项**，`MUST NOT` 靠猜开工。 |
| INV-33 | **桌面操作（2026-12-15 起；CAD 画图除外）默认用内置「自动电脑操作」CUA**（详见 §INV-33） |
| INV-34 | EtherCAT 主站的 `网络名称` `MUST` 填**真实网卡名**（或留空）。2026-11-12 三态实测：**真名 `以太网` → 「编译」0 错误 1 警告 39.8 s「准备下载」**；留空 → 编译 1 错误（`还没有设置Ethercat NIC`）但能跑完；填瞎编的 `aaa` → 「检查」0 错误，而「编译」`generate_code` **卡死 >180 s**。`浏览...` 报「网关配置不正确」时先给根设备配网关。填不进去就交给用户（wincu 当年写不进这个框；CUA 能否写入尚未复测 → 先 GUI 手填/脚本）。 |
| INV-35 | **EtherCAT 从站加设备用 master.add(name,type,id,version,"") 5 参；从站 type=65**（详见 §INV-35） |
| INV-36 | **ino-mcp 资产全在 <INO_MCP_ROOT>，用自包含解释器，不依赖 .dsh**（详见 §INV-36） |
| INV-37 | **读总线顺序 `MUST` 用 `ino_bus_order`（UIA 读 IDE 树），不要靠 `get_children()`。**（详见 §INV-37） |
| INV-38 | 改了 `ino_mcp.py`（加工具/改描述）后，**当前 DSH 会话的工具表不会自己变**——`initialize` 握手时定死。`MUST` 跑 `ino-mcp\restart_mcp.ps1`：杀 `python.exe ... ino_mcp.py` → 桥的 `reconnect` 1 秒内拉起新进程 → 工具表当场刷新，**不用重开 DSH**（2026-11-12 三次实测，含一次加 `ino_bus_order`）。判别法：进程启动时间早于 `ino_mcp.py` 的修改时间 = 老进程。 |
| INV-39 | **装设备描述用全局对象 device_repository（不是 system/projects）**（详见 §INV-39） |
| INV-40 | **任务 interval/priority 可脚本改；读回格式不统一别按字符串比大小，用 ino_set_tasks**（详见 §INV-40） |
| INV-41 | **LD/FBD/CFC 的图形代码能脚本读了**（详见 §INV-41） |
| INV-42 | **textual_declaration/implementation 是 ScriptTextDocument，正文取 .text；任务成员用 list(task.pous)**（详见 §INV-42） |
| INV-43 | **ESI（`<EtherCATInfo>`）只能走 IDE 对话框装，但流程是确定的**（详见 §INV-43） |
| INV-44 | **用户决定（2026-11-12，别再问 / 别擅自改工程）**（详见 §INV-44） |
| INV-45 | **设备仓库「型号」解析（合并表单 / 自动建网络的地基，2026-11-12 实测）**（详见 §INV-45） |
| INV-46 | **合并建工程（`ino_frame(form=...)` 建框架 + 建 EtherCAT 网络，2026-11-12 实测）**（详见 §INV-46） |
| INV-47 | **表单：好看的表格也能解析（2026-11-12）**：`ino_mcp.py` 新增 `_form_header_row()`，连接解析时会跳过**标题带 / 说明带 / 分节带（`一、…`）/ 表头行**，所以配置表可以做成 `新工程_初始网络组态.xlsx` 那种深蓝标题 + 浅蓝分节的样式（数据从第 6 行起也没问题），旧的白色平表仍兼容。**改解析器后必须重启 MCP**（INV-38）。 |
| INV-48 | **耦合器/远程 IO 必须自带模块（2026-11-12 实测）**：`ino_netcfg` 只能往主站下加**顶层从站**；`GL20-RTU-ECT`、`GL20(GL20S)-RTU-ECT32` 这类耦合器加进去后，**底下至少还得挂一个 IO 模块**（`GL20-4DA`/`8ER`…，type 68 的子设备），否则编译报 `从站设备后至少得挂一个模块`。脚本加不了子模块 → 表里先写 07 行，建完在 IDE 里补模块（DEMO01_New 的 2 个错误之一就是它）。 |
| INV-49 | **大工程的耗时与超时（2026-11-12 实测）**（详见 §INV-49） |
| INV-50 | **接口与耦合器子模块（2026-11-12 实测）**（详见 §INV-50） |
| INV-51 | **GUI 输入前先确认焦点（2026-11-12 教训）**（详见 §INV-51） |
| INV-52 | **桌面后端现状（2026-12-15 更新）**（详见 §INV-52） |
| INV-53 | **IO 映射 CSV 的真实格式（2026-11-13 实测：设备树右键「导出映射到CSV…」）**（详见 §INV-53） |
| INV-54 | **「从CSV导入映射」的真实语义（2026-11-13 实测：改 2 行变量名 → 导入 → Ctrl+S → 重开导出 → native XML 逐字节对照）**（详见 §INV-54） |
| INV-55 | **文档单一入口（2026-11-13 用户决定）**：`<WORKSPACE>\InoProShop_避坑手册.agent.md` 是**唯一权威手册**——用户自己也只读这一份，Agent 新知识必须写进这里（INV 表 + 对应 §）。`InoProShop_避坑手册.md`（全文档）/`.html`、各版 `InoProShop_MCP_交接_*.md` **不再维护**，只作历史归档；交接文档只写“当前状态与待办”，**规矩不写进交接**。发现同一事实两处不一致时，以本文件为准并就地改掉旧文。 |
| INV-56 | **分工：伺服/电机参数归用户（2026-11-13 用户决定，基于 IO 映射 CSV 实测）**（详见 §INV-56） |
| INV-57 | **GVL 也能用 `ino_write_pou` 写（2026-11-13 实测：DEMO01_New 的 `GVL_IO` 一次写 171 点）**（详见 §INV-57） |
| INV-58 | **模板包写入（`op_template`，2026-11-13 实测）**（详见 §INV-58） |
| INV-59 | **NIC 只能人工填 + 手与眼 OCR 已坏（2026-11-13）**（详见 §INV-59） |
| INV-60 | **编译消息类别必须硬编码兜底（2026-11-16，借鉴 codesys-mcp-persistent 并在常驻会话实测）**（详见 §INV-60） |
| INV-61 | **`/* */` 块注释 SP11 不支持（2026-11-16）**：它是 IEC 第三版特性，InoProShop V1.9.x 会把它当代码解析，一段 banner 能炸十几条错；只能用 `(* *)` 或 `//`。现在 `ino_write_pou` 对含 `/*` 的声明/实现会返回 `warnings`（**不自动改写**，免得误伤字符串里的 `/*`），写完先看这个字段 |
| INV-62 | **常驻会话（watcher）硬事实（2026-11-16 探针四 + 实测，V1.9.1.6）**（详见 §INV-62） |
| INV-63 | **ino-mcp 0.2.0 常驻引擎（2026-11-16 实测）**（详见 §INV-63） |
| INV-64 | **模板包工具化 + 表单 v2 + 模块父设备（2026-11-16，ino-mcp 0.3.0 实测）**（详见 §INV-64） |
| INV-65 | **参考实现 codesys-mcp-persistent 0.7.1 在汇川上的设备/编译对照（2026-11-16 实跑，InoProShop V1.9.1.6）**（详见 §INV-65） |
| INV-66 | **术语（2026-11-16 用户定义，别再混）**：① **工站 = 设备模块**，指 EtherCAT 从站上的 ECT/IO 模块这类**需要做 IO 映射**的设备（如 GL20-4DA、GR20T-1616EMN）；说“摆工站”就是摆这些从站/模块。② **工位 = 工序程序**，指带工序逻辑、动作序列和工位变量的单元（EM01…）；“加工位”是生成/挂程序，不是加设备。③ 设备树/网络组态里的从站/模块一律叫工站；`ino_form` 的 `02_工位表` 是工位，`07_ECT网络节点` 是工站。 |
| INV-67 | **在线调试与 eval 逃生口（ino-mcp 0.4.0，2026-11-16 落地/首测）**（详见 §INV-67） |
| INV-68 | **GVL 新增带 `AT %MB` 的全局量：地址冲突要按「符号 XML + GVL 声明」全集判断（2026-11-20 实测，DEMO01）**（详见 §INV-68） |
| INV-69 | **上位机（C#/MES）↔ PLC 联调验证口径（2026-11-21 DEMO01 实测，实物 PLC）**（详见 §INV-69） |
| INV-70 | **C# 上位机（DEMO01-TEC）改码/编译/部署（2026-11-21 实测）**（详见 §INV-70） |
| INV-71 | **把改造过的 FB/GVL 移植到另一台机的工程（2026-11-21 三代 DEMO01 实测口径）**（详见 §INV-71） |
| INV-72 | **上位机工程目录会被用户改名：以「运行中进程路径」为准（2026-11-21 踩坑）**（详见 §INV-72） |
| INV-73 | **wincu 桌面自动化（WinForms 上位机）新细节（2026-11-21 实测；wincu 已于 2026-12-15 停用，以下仅历史）**（详见 §INV-73） |
| INV-74 | **LD/FBD 出文字梯形图 `ino_native_ladder`（2026-12-04 实测，DEMO01）**（详见 §INV-74） |
| INV-75 | **`ino_download` 的 create_boot_application 在 V1.9.1.6 上必失败（2026-12-09 实测，<示例项目>工程）**（详见 §INV-75） |
| INV-76 | **CODESYS/InoProShop ST 字符串函数实测口径（2026-12-09，扫码枪工程 `PRG_ST_PROBE` 真机跑出，别再靠猜）**（详见 §INV-76） |
| INV-77 | **在线写入 / 下载 / RETAIN 的真口径（2026-12-10 实测，扫码枪工程 AC703）**（详见 §INV-77） |
| INV-78 | **需要人手时直接开口（2026-12-10 主人明确要求，长期有效）**（详见 §INV-78） |
| INV-79 | **在线读一条变量约 5.5 s + 短脉冲必须靠 PLC 边沿计数取证（2026-12-10 实测，<示例项目> AC703）**（详见 §INV-79） |
| INV-80 | **写工程前先 disconnect + 别信 ino_build 的 ok（2026-12-10 实测，<示例项目>）**（详见 §INV-80） |
| INV-81 | **任务周期要在工程里实测，脉宽会被量化（2026-12-10，<示例项目>）**：① eval 里 prj.find("MainTask", True)[0].interval 返回一个数字（本例 4，单位 ms）——别照模板默认值猜（我按 20ms 推过，结论全错）。② 脉宽按任务周期量化：4ms 任务下设「10ms」实际 12ms、设「5ms」实际 8ms，所以外部设备「5ms 被忽略、10ms 有效」，真实下限在 8~12ms 之间。③ 写实测结论必须写「实际输出宽度」，不能照设定值写。 |
| INV-82 | **强制写会盖住「程序写回」的状态位，验证清理逻辑只能看行为（2026-12-10 实测踩坑）**：① 为清拒绝标志先强制写 xSwitchRejected=FALSE，结果程序置 TRUE 被盖住，读回永远 FALSE，差点判「修复无效」。② 用强制写触发命令后，程序写回 FALSE 同样被盖住——「命令清没清」读不出来。③ 正确取证：看行为结果（nDone 是否被重置、REMOTE 是否真的落下、序列是否继续、再按一次是否还有效），或请主人用「写入值」触发。④ 判据：凡是被程序写回的变量，强制期间读到的都是测试环境，不是程序逻辑。 |
| INV-83 | **InoTouchPad 的变量来自 InoProShop「符号配置」导出的 XML，不是自动同步（2026-12-10 实测）**（详见 §INV-83） |
| INV-84 | **取消强制 ≠ 恢复原值；断电重启后 8 位归 0 会把本体锁成 1 号（2026-12-11 实测，<示例项目>）**（详见 §INV-84） |
| INV-85 | **D2 = 字符数 + 2；「75」先问清是哪一个（2026-12-14 实测，<示例项目>）**（详见 §INV-85） |
| INV-86 | **把「静默早停」做成可观测位（2026-12-14，<示例项目> FB_HikIDH3000）**（详见 §INV-86） |
| INV-87 | **不用强制的「写入值」脚本路径（2026-12-15 <示例项目>实测）**（详见 §INV-87） |
| INV-88 | **ino-mcp 0.6.0 真机：write_mode=write 非强制写且 PLC 自复位；value_text 去引号；monitor 单帧近 3 s 会警告；编译 errors>0→ok=false**（详见 §INV-88） |


## 附录 A. 规则详情（长条目完整原文；短条目全文已在 §1 表内）

> 规则表里的粗体短句是速查索引；本区每条正文与拆分前逐字一致（全部实测细节/路径/命令保留）。有歧义以本区原文为准。

### INV-27 IDE「检查/编译」只检查任务可达的代码；新 POU 必须挂任务，否则 0 错误也漏检

IDE 有两个入口：**「检查」**=`app.build()`（只做代码典型化，快） / **「编译」**=`app.generate_code()`（真生成代码，报错最全，末尾会出现「构建完成--N错误」）。两者都**只处理从任务可达的代码**：没人调用的 POU 连语法错误都不报（实测 `IF THEN` 在孤立 POU 里，build/rebuild/generate_code 全是 0 错误）。新写的 POU `MUST` 挂进任务（`task.pous.add(name, u"")`，或 `ino_scaffold`/`ino_write_pou` 的 `attach`），否则 `unchecked` 非空、`ino_build` 返回 `ok:false`。

### INV-33 桌面操作（2026-12-15 起；CAD 画图除外）默认用内置「自动电脑操作」CUA

**桌面操作（2026-12-15 起；CAD 画图除外）默认用内置「自动电脑操作」CUA**（`cua` 工具，`@deepseek-ai/dsh-cua`；`run_code` 里 `connectCua(() => tools.cua)` 桥接）。`dsh-computer-use-win`（wincu，`mcp__wincu__*`）已于 2026-12-15 停用（用户放弃，已从 desktop profile bundles 移除）→ 旧 wincu 实测一律按历史读；**CAD 画图 → `@momasiku/dsh-pilot`**（`screen_view`/`desktop_control`/`desktop_sequence`，真前台键鼠；用户 2026-12-15 明确它是用来画 CAD 的，不是备用）。CUA 与 pilot `MUST NOT` 同时驱动桌面。`dsh-hands-eyes`（`mcp__hands__*`）早已移除。CUA 已保存应用权限（始终允许）：InoTouchPad、InoProShop。旧 wincu 的 InoProShop UIA 读法（`accessibility_tree(processId, viewMode:"control")` 曾能读，108 节点 / 5 s，设备树在 `_treeTableView` 下）**尚未在 CUA 上复测**；CUA 上要走 `cua.getApp(exe)` → `app.getWindows()` → `win.getAccessibilityTree()`。`activate_window` 回 `activated:true` 不等于到最前，坐标点击前 MUST 确认前台（也看 `isOnScreen`）。

### INV-35 EtherCAT 从站加设备用 master.add(name,type,id,version,"") 5 参；从站 type=65

加 EtherCAT 从站 `MUST` 走脚本 `master.add(name, type, id, version, u"")`（5 参版，一次成功）：主站 `(64, "0000 1002", "3.5.11.10")`（EtherCAT Master SoftMotion），EtherCAT 从站 `type=65`、`id` = `<vendor>_<product><revision>`、`version` = `Revision=16#<revision>`（例：`100000_000C011200010000` / `Revision=16#00010000`）。顺序：**总线顺序 = IDE 树顺序**（2026-11-12 亲测：树里拖拽即改、`Ctrl+S` 落盘、关掉重开顺序不变）。**新建工程时** `add` 顺序、`get_children()` 回读顺序、IDE 树顺序三者一致（`BusOrderTest` 4 从站实测）——所以按物理总线顺序传 `slaves` 就是对的；工程被人工拖过之后三者分叉（`AC703_Net`），`get_children()` 仍回原来的插入顺序，`MUST NOT` 拿它当总线顺序判据，改读树（`ino_bus_order`，见 INV-37）。调顺序 `MUST` 在 IDE 树里拖（自动化拖拽落点不可靠，拖时树会自动滚动，很容易拖错）；`remove()` 对部分从站会抛 `NullReference`，“删了重加”这条路不可靠。伺服 add 完会自动生成 `Axis` 子设备，`MUST` 改名成电机名（`rename` 不改顺序）。该 profile 上 `device_identification` / `device_parameters` 都取不到值，三元组只能从 `.project` 明文串或仓库目录名反读。

### INV-36 ino-mcp 资产全在 <INO_MCP_ROOT>，用自包含解释器，不依赖 .dsh

MCP 资产（server / templates / runtime / 文档）`MUST` 全在 `<INO_MCP_ROOT>`，**不依赖 `.dsh`**：解释器用 `ino-mcp\runtime\python\python.exe`（自包含，2026-11-11 起），`MUST NOT` 指回 `.dsh\dsh-runtimes`。`.dsh` 里只允许留「桥注册行」。升级 DSH 前 `MUST` 跑 `doctor.ps1 -Backup`：它检查记忆库 `<USER_HOME>\.dsh\stratagate` 在不在/可不可写，并拷到 `<WORKSPACE>\backup\stratagate-<日期>`（**不备份 = 升级后日记和记忆全丢**）。DSH 升级后 `MUST` 先跑 `ino-mcp\doctor.ps1`；桥行丢了跑 `restore_bridge.ps1`（模板 `backup\bridge-row.yml`）。

### INV-37 读总线顺序 `MUST` 用 `ino_bus_order`（UIA 读 IDE 树），不要靠 `get_children()`。

**读总线顺序 `MUST` 用 `ino_bus_order`（UIA 读 IDE 树），不要靠 `get_children()`。** 实现：`ino-mcp\server\read_bus_order.ps1`（PowerShell 加载 .NET `UIAutomationClient`）→ 找 `AutomationId=_treeTableView` → 取名为 `ETHERCAT` 或 `ETHERCAT (...)` 的**最浅**节点（任务配置下还有一个同名 task 节点，深度更深，别选中它）→ 收集深度+1 的子节点名，去掉尾部 ` (类型)`。InoProShop 是 WinForms 壳（`WindowsForms10.*`），树节点是 `controlType=Custom / automationId="node N"`，**中文名能读**（前提：见 §3 的 UTF-8/BOM 那条）。2026-11-12 实测 AC703_Net 得到 `GR20T_ECT_1616EMN → OW-EC2A → InoSV630N_一侧插壳X轴 → InoSV630N_选线器`，`expected` 比对 `matches` 正确。前提：**IDE 必须开着该工程**（工具按窗口标题定位实例，找不到会返回 `next_step` 让你先 `ino_open_project`）。

### INV-39 装设备描述用全局对象 device_repository（不是 system/projects）

装设备描述：脚本入口是全局对象 **`device_repository`**（`ScriptDeviceRepository`），不是 `system.*` / `projects.*`（那两条路全是 AttributeError）。可用：`sources[0]`（"System Repository"）、`create_device_identification(type,id,version)`、`get_device(id)`（**不存在返回 None**，最便宜的"在不在"判断）、`import_device(path, source, save_cache)`、`remove_device`。**`import_device` 只吃 CODESYS `<DeviceDescription>`**，喂 ESI（`<EtherCATInfo>`）报 `Invalid device description: Node 'DeviceDescription' not found.`；ESI 转换器只挂在 IDE「工具 → 设备存储库 → 安装」里（脚本侧 78 个 factory 里没有转换器）。Repository 里的 `device.xml` 被 IDE 锁着读不了 → 先复制再导入（5 MB 约 3 s）。工具：`ino_install_device(files, check)`、`ino_netcfg(device_files=[...])`；建网络前先查设备在不在，缺就早退、不改工程。

### INV-40 任务 interval/priority 可脚本改；读回格式不统一别按字符串比大小，用 ino_set_tasks

任务周期**可以脚本改**：任务对象的 `interval` / `priority` 是字符串属性，`interval` 用 IEC 时间字面量（`t#2ms` / `t#20ms`），赋值 + `prj.save()` + 重开保持（2026-11-12 实测）。读回来格式不统一：模板里是 `'4'`（ms）或 `'4000'`（µs），EIP 任务是 `'t#10ms'`——**别拿字符串比大小**。工具：`ino_set_tasks`；`ino_scaffold` / `ino_netcfg` 默认套 `config.task_defaults`（ETHERCAT/ETHERCAT_C 2 ms、MainTask 20 ms），只对存在的任务生效，缺的进 `missing`。**反面**：`eth.device_parameters`（`ScriptMappableDeviceParameterSet`）**一碰就挂**——`dir()` 都不返回、IDE 卡死（2026-11-12 复现，只能杀进程），所以 NIC 名称**仍然只能 GUI 填**（INV-34）。

### INV-41 LD/FBD/CFC 的图形代码能脚本读了

**LD/FBD/CFC 的图形代码能脚本读了**（2026-11-12 实测）：`textual_implementation` 对它们返回空串，但 **`obj.export_native(path)`** 能导出 `IArchivable` XML，里面每个网络都有 `BoxType` / `InputParam.Names` / `InputItems` 操作数——**`export_xml` 反而报「没有为该对象定义无参数的构造函数」，别用**。解析套路：`EntryList → Object → Implementation → List2[NetworkList] → 每个 Single`；盒子 = `Single Name=BoxType`，引脚名在同级 `InputParam/List2[Names]`，实参按顺序在同级 `RValue → InputItems` 的 `Single Name=Operand` 里，父链定位后即可做「引脚 ← 操作数」对照。**已固化成工具 `ino_export_native(project, names[], out_dir?, summary?)`**（默认在副本上导出到 `<工程目录>\_exports\<工程名>`，并返回每个网络的标题/注释/盒子类型）。手工脚本在 `ino-mcp\_work\DEMO01_native_summary.py` / `DEMO01_pins.py` / `DEMO01_axcheck.py`。

### INV-42 textual_declaration/implementation 是 ScriptTextDocument，正文取 .text；任务成员用 list(task.pous)

读对象还有两个坑（2026-11-12）：① `obj.textual_declaration` / `textual_implementation` 返回 **`ScriptTextDocument`**，正文在 **`.text`**——直接 `len()` 得到 136（类型名长度），写文件时会写出对象而不是源码；② 任务成员用 **`list(task.pous)`** 取（`ScriptPouObjectList`，`dir` 只有 GetEnumerator/add/insert/remove/replace；**直接 `for p in task.pous` 会抛异常/返回空**，`task.get_children(False)` 也返回 0 —— 2026-11-12 踩过两次）。DEMO01 实测：`list(task.pous)` → ETHERCAT_C 19 个、MainTask 4 个，`pous[0]` 是元组 `('名字','')`；③ 判断某网络是否被注释看 `Single Name=OutCommented`… 正确名是 `OutCommented`；整块 LD 被注释时 47/47 都是 True（POU108 实测），别误以为「老版还在跑」。

### INV-43 ESI（`<EtherCATInfo>`）只能走 IDE 对话框装，但流程是确定的

**ESI（`<EtherCATInfo>`）只能走 IDE 对话框装，但流程是确定的**（2026-11-12 全程实测）：`工具(Tools) → 设备存储库` → 窗口「设备库」（automationId `DeviceRepositoryDialog`）→ 按钮「安装(I)...」（`_installButton`）→ 文件对话框「安装设备描述」（`#32770`）→ 在「文件名(N):」填**完整路径**回车。成功标志是对话框底部出现 `Device '<名字>' installed to device repository.`，列表多一行。装完 `CODESYS\Repository\Devices\65\<id>\<version>` 下会有**两个文件**：`device.xml`（CODESYS 格式，脚本可 `import_device` 复用到别的机器）+ 原始 ESI。**验证**：`ino_install_device(check=[{type:65,id:"…",version:"Revision=16#…"}])`。**卸载**：`device_repository.remove_device(ident, device_repository.sources[0])`——**必须两个参数**（一个参数报 `takes at least 2 arguments`），成功后 `get_device` 返回 None、仓库目录消失。实测样例：`SV670_EOE_1Axis_05003_220801.xml` → `100000_000C011E00010000 / Revision=16#00010000`，装完 `ino_netcfg` 能直接把它当从站加进工程并改轴名。

### INV-44 用户决定（2026-11-12，别再问 / 别擅自改工程）

**用户决定（2026-11-12，别再问 / 别擅自改工程）**：① `POU108_CylinderControl_ST` **不挂进 `ETHERCAT_C`** —— DEMO01 在慢慢优化，气缸驱动层悬空是已知状态；② DEMO01 走查的 7 条疑点（POU107 网络 05 的 `vi_noAxis`、Sv23 寸动的 `h_xMoveAbsBut`、`g_lrReadTag[476]` 空槽、`REAL_TO_DINT` 截断、`0` 当哨兵、气缸无宿主、工位调度空转）**只记录、不修改**，清单在 `DEMO01_走查索引.md`；③ 新工程一律 ST，老梯形图后面按批换。**要动 DEMO01 工程 MUST 先问用户。** || INV-45 | **设备仓库「型号」解析（合并表单 / 自动建网络的地基，2026-11-12 实测）**：① 表里填的"型号"要能对上 `device.xml` 的 **`<OrderNumber>`**（如 `InoSV630N`、`GR20T-ECT-1616EMN`、`OW-EC2A`）；`<Id>`/`<Version>` 是三元组另两项，在同一个文件里。② **仓库目录名是 URL 编码的**：`...\65\100000_000C011200010000\Revision%3D16%2300010000` —— 直接把目录名当 `version` 传给 `ino_netcfg` 会 4/4 全报 missing（`device_present` 比的是 `Revision=16#00010000`）。要么 `unquote`，要么读 XML 里的 `<Version>`。③ **匹配必须「归一化 + 精确」**：表单写 `GR20T_ECT_1616EMN`（下划线），仓库里是 `GR20T-ECT-1616EMN`（横线），不归一化就是 0 命中；反过来子串匹配会误伤（`InoSV630N` 会连带 `InoSV630ND`）。④ 索引缓存在 `ino-mcp\server\devices_index.json`（按仓库 mtime 失效，69 个 type-65 设备，首扫约 1–2 s）。

### INV-45 设备仓库「型号」解析（合并表单 / 自动建网络的地基，2026-11-12 实测）

**设备仓库「型号」解析（合并表单 / 自动建网络的地基，2026-11-12 实测）**：① 表里填的“型号”要能对上 `device.xml` 的 **`<OrderNumber>`**（如 `InoSV630N`、`GR20T-ECT-1616EMN`、`OW-EC2A`）；`<Id>`/`<Version>` 是三元组另两项，在同一个文件里。② **仓库目录名是 URL 编码的**：`...\65\100000_000C011200010000\Revision%3D16%2300010000` —— 直接把目录名当 `version` 传给 `ino_netcfg` 会 4/4 全报 missing（`device_present` 比的是 `Revision=16#00010000`）。要么 `unquote`，要么读 XML 里的 `<Version>`。③ **匹配必须「归一化 + 精确」**：表单写 `GR20T_ECT_1616EMN`（下划线），仓库里是 `GR20T-ECT-1616EMN`（横线），不归一化就是 0 命中；反过来子串匹配会误伤（`InoSV630N` 会连带 `INoSV630ND`）。④ 索引缓存在 `ino-mcp\server\devices_index.json`（按仓库 mtime 失效，69 个 type-65 设备，首扫约 1–2 s）。

### INV-46 合并建工程（`ino_frame(form=...)` 建框架 + 建 EtherCAT 网络，2026-11-12 实测）

**合并建工程（`ino_frame(form=...)` 建框架 + 建 EtherCAT 网络，2026-11-12 实测）**：① 一张表 7 个 sheet（01 工程信息 / 02 工位表 / 03 轴表 / 04_IO / 05 气缸 / 06 通讯选项 / 07_ECT网络节点），`ino_frame` 先建框架再调 `op_devices`+`op_netcfg`，**一次 IDE 启动**完成（4 从站+3 工位 87.9 s）。② **新工程建网络出来的周期任务叫 `ETHERCAT`，不是 `ETHERCAT_C`** —— 挂任务要按 `ETHERCAT_C → ETHERCAT → MainTask` 链找，否则全部落到 MainTask；`config.task_defaults` 里的 `ETHERCAT_C` 会出现在 `missing`，属正常。③ 建了主站但没填「网络名称」→ 编译必报 **1 错误** `还没有设置Ethercat NIC！源Mac等于00-00-00-00-00-00!`；这是**唯一手工步骤**（`eth.device_parameters` 一碰挂，见 INV-40），工具结果里带 `build.hint` 提醒：IDE 里选 ETHERCAT → 网络名称 填 `以太网` → Ctrl+S → 再 `ino_build` 验收。④ 顺序=07 表行序（新建工程 add 顺序=树顺序，INV-35）；伺服驱动器名留空就按 `型号_电机名` 拼，电机名 = 表里的名称列，且会去改自动生成的 `Axis`。

### INV-49 大工程的耗时与超时（2026-11-12 实测）

**大工程的耗时与超时（2026-11-12 实测）**：23 伺服 + 4×GR20T + GL20 + OW + 3 阀岛 = **32 从站**，配 10 工位，`ino_frame` 端到端 **约 100 s**（15:55:21 → 15:57）。① MCP `config.json.timeout_sec` 已 **180 → 600**，改完必须 `restart_mcp.ps1`（模块导入时读一次）；② DSH 侧 `run_code` 默认 **120 s** 同样会截断长调用——跑 `ino_frame`/`ino_build` 要显式 `timeoutMs ≥ 300000`，否则客户端超时但**服务端任务照样跑完**，结果去 `ino-mcp\\_jobs\\<时间>-frame-<id>\\result.json` 取。

### INV-50 接口与耦合器子模块（2026-11-12 实测）

**接口与耦合器子模块（2026-11-12 实测）**：① `INTERFACE` 声明 **不要写 `END_INTERFACE`** —— CODESYS/InoProShop 的接口没有结尾关键字，写了会报 `C0212 / C0036 / C0031`（"未知数据类型"），`ino_frame` 原模板就踩了这个坑；生成器已改（`runner.py` 只写 `INTERFACE I_EmModule`），老工程手工删掉该行即 0 错误。② **耦合器下面的模块脚本加不了**（`ino_netcfg` 只能加顶层从站）：在 IDE 设备树里右键耦合器 → `添加设备…` → 过滤器填 `4DA` → 选 `GL20-4DA` → 名称 `GL20_4DA` → 「添加设备」。成功标志：树里出现缩进子节点、编译报错 `从站设备后至少得挂一个模块` 消失。③ NIC 填 `以太网` + 加完模块后，DEMO01_New 编译 **0 错误 1 警告**（仅 CmpLog）。

### INV-51 GUI 输入前先确认焦点（2026-11-12 教训）

**GUI 输入前先确认焦点（2026-11-12 教训）**：用 Click/Type 往 InoProShop 对话框填字时，坐标偏一点焦点就留在代码编辑器里；编辑器若是全选状态，一打字整段声明就被替换（这次 `I_EmModule` 一度被 `GL20_4DA` 顶掉，靠 `Ctrl+Z` 复原；因为接口还没被 FB 引用，编译不报错，**更危险**）。规矩：① 输入前先点目标控件并截图确认，或先点「添加设备」按钮再动列表；② 误输入立刻 `Ctrl+Z`，然后**从磁盘复读**（`ino_read_project`）核对，别看编辑器截图猜；③ 编辑器里 `Ctrl+A` 后禁止直接打字；④ **动手前先把 InoProShop 切到前台**（用户 2026-11-12 要求：他会全程盯着看，别在后台盲操作）。

### INV-52 桌面后端现状（2026-12-15 更新）

**桌面后端现状（2026-12-15 更新）**：现行 = 内置「自动电脑操作」CUA（`@deepseek-ai/dsh-cua`；设置 → 内置插件配置 →「自动电脑操作」已开；`cua-windows`/`cua-animations` active，`cua-macos` 在 Windows disabled 属正常）。`dsh-computer-use-win`（wincu）已于 2026-12-15 停用（从 desktop profile bundles 移除）；`@momasiku/dsh-pilot` 0.7.8 仍启用，**CAD 画图专用**；CUA 与 pilot MUST NOT 并发驱动桌面。历史：2026-11-18 wincu + pilot 分工；2026-11-13 手与眼（已卸载，曾提供剪贴板/进程/注册表/Toast 等，当前要用这些用 PowerShell）；更早的「老插件能枚举并写入 InoProShop 控件」没有保留为现行能力。

### INV-53 IO 映射 CSV 的真实格式（2026-11-13 实测：设备树右键「导出映射到CSV…」）

**IO 映射 CSV 的真实格式（2026-11-13 实测：设备树右键「导出映射到CSV…」）**：① 头 3 行是 `////CoDeSys Mapping Export V1.2` + 两行 `//` 注释；第 2 行的列名用 `;` 串在**同一个单元格**里，但**数据行是逗号分隔**（本机中文区域 = 列表分隔符 `,`；手册写的「分号」是欧洲口径），每行固定 **6 列**：映射变量、参数名、单位、描述、IEC 地址、设备名；② 编码实测**两份不一致**：驱动器 `InoSV630N_选线器.csv` = ANSI/GBK（15 801 B / 419 行，含中文设备名），Axis 的 `选线器.csv` = UTF-8 with BOM（245 B，无中文，只有 3 行表头 = 该节点没有 IO 映射）；③ 同名参数跨 PDO 块自动加序号（`Bit0` → `Bit0@1`）；④ 地址是自动分配的（`%QW2`/`%QD2`…），文件自注释写明「只改第 1/3/4/5 列，或把变量名加在第一个分号之前」。→ **生成器别从零造 CSV**：拿 IDE 导出的原文件当模板、只填第 1 列（变量名），保分隔符、保编码。**导入回写已测，见 INV-54**。

### INV-54 「从CSV导入映射」的真实语义（2026-11-13 实测：改 2 行变量名 → 导入 → Ctrl+S → 重开导出 → native XML 逐字节对照）

**「从CSV导入映射」的真实语义（2026-11-13 实测：改 2 行变量名 → 导入 → Ctrl+S → 重开导出 → native XML 逐字节对照）**：① **纯增量、不破坏**——1530 个通道的 `Mappings` 节点一个没少（`/>` 1530 → 1528，另 2 个填了 `Name="Variable"`），只写第 1 列变量名，外加 2 处 `LmGuid` 变化，**没有任何删除、没有改 PDO 组**；② **持久化确认**——在重新打开的副本上导出，映射仍在，不是内存态；③ **CSV 里有、工程里没有的通道被静默忽略**（不报错、不提示）：真机 `InoSV630N` 是 16 个 PDO 块，`ino_netcfg` 按 ESI 默认建出来的从站只有 13 组，缺 `0x60FF Target velocity`(33 行) / `0x6071 Target torque`(17) / `0x606C Velocity actual value`(33) = 83 行被丢掉，其余 13 块地址（`%QW2`…`%IX35.7`）逐行不变 → **灌映射前必须先对齐 PDO 组**，否则速度/转矩反馈变量在代码里是空的；④ **脚本只能认命令不能执行**：`system.commands` 查得到 `从CSV导入映射…`=`6aa1fb55-612d-4295-af34-77ffd904fa44`、`导出映射到CSV…`=`e898828e-47a5-4e5c-bc0f-4008ff1999eb`，但 `IScriptCommand` 只有 `name/description/tokens/guid`、**没有 execute** → 只能 GUI（32 从站 = 64 次对话框）；纯脚本替代路线是 `dev.export_native` → 改 `List2 Name="Mappings"` XML → `import_native` 回写（未测）。详见 `<WORKSPACE>\IO与轴参数_导入导出_手册研究.md` §6/§7。

### INV-56 分工：伺服/电机参数归用户（2026-11-13 用户决定，基于 IO 映射 CSV 实测）

**分工：伺服/电机参数归用户（2026-11-13 用户决定，基于 IO 映射 CSV 实测）**：① **轴参数**（单位换算/软限位/回零/限速/超限响应）、**驱动器 PDO 组选择**（如是否需要 `0x60FF Target velocity`/`0x6071 Target torque`/`0x606C Velocity actual value`）、伺服电机参数，一律**由用户本人在 IDE 里设置**；Agent `MUST NOT` 代填、`MUST NOT` 用脚本或改 native XML 回写。② Agent 只交**基础框架**：工程骨架与分层命名、POU/变量表结构、设备树与 EtherCAT 组态（主站/从站顺序/命名/轴改名）、任务周期、IO 与工位表结构、编译验收。③ 每份交付物末尾附一张**「待人工设置清单」**（轴参数、PDO 组、NIC、模块补挂…），把剩下的活说清楚，不代劳。④ 灌 IO 映射 CSV **前**先确认用户已把 PDO 组对齐（INV-54：PDO 组不同的通道被静默忽略、不报错），否则速度/转矩反馈变量在代码里是空的。

### INV-57 GVL 也能用 `ino_write_pou` 写（2026-11-13 实测：DEMO01_New 的 `GVL_IO` 一次写 171 点）

**GVL 也能用 `ino_write_pou` 写（2026-11-13 实测：DEMO01_New 的 `GVL_IO` 一次写 171 点）**：① 工具 schema 只列了 `pou_type`，但 `pous[i].kind`（`gvl`/`dut`/`interface`/`method`）会被**透传**给 `runner.op_write` → `create_object()` → `create_gvl(name)`；已存在的 GVL 由 `pick_pou` 按名找到（GVL 没有 `textual_implementation`，走 `textual_declaration` 的 fallback 分支），直接 `textual_declaration.replace()` 换正文。② 实测：171 个 BOOL（声明 9 816 字符 / 187 行）写入 **42.8 s**，返回 `created=false`、`decl_ok=true`、`decl_len=9816`；再起一次 `read` 作业复核（45.6 s）确认落盘、变量数 171，随后 `ino_build` **0 错误 1 警告**、`unchecked` 空。③ **GVL 的 header 注释也是 declaration 原文的一部分**（`(*~~~~ Header Files~~~~ ... *)`），改正文要连 header 一起写回，否则丢注释、`headers_bad`。④ 替换占位 GVL 前先确认没人引用：本次 `g_xIO : ARRAY[0..63] OF BOOL` 只在 GVL_IO 自己的声明里出现，删掉安全（用一次 `read` 作业 + 本地扫 `g_xIO` 即可确认，别开 IDE 翻）。⑤ 写原件前先 `copy` 一份 `.project` 备份；`mode=in_place` 遇到 `.~u` 锁会拒绝。

### INV-58 模板包写入（`op_template`，2026-11-13 实测）

**模板包写入（`op_template`，2026-11-13 实测）**：① 生成器能按 kind 把对象建到**指定分层目录**（`_put_object(folder,item)`，GVL/DUT→`01_Variables`、FB→`02_FB`、PROGRAM→`03_FC`），`op_write` 做不到（它 `container = app`，只能建在 Application 根）。② GVL/DUT 的 item **不能带 `implementation` 键**，否则 `AttributeError: 'ScriptObject' object has no attribute 'textual_implementation'`。③ 挂任务用 `t.pous.add(name,"")` 按顺序追加；`replace=true` 先逐个 `t.pous.remove` 再挂。④ **任务成员名写法因工程而异**：新工程 `EtherCAT_Task` 可解析；AC703_Net 里已有成员显示名是 `ETHERCAT.EtherCAT_Task`，写简单名会报 `没有定义标识符` 且 `EtherCAT_Task需要放在ETHERCAT第一位置！` → 模板只追加、不动已有首成员。⑤ 幂等：重复写同对象 `created=false, decl_ok=true`。⑥ 验收：AC703_Net 副本 35 对象 → 0 错误 1 警告 / 40.6 s；从零 10 工位 49 对象 → 仅剩 NIC 1 错误。

### INV-59 NIC 只能人工填 + 手与眼 OCR 已坏（2026-11-13）

**NIC 只能人工填 + 手与眼 OCR 已坏（2026-11-13）**：① `runner.py:1356` 只给提示，脚本无 NIC 写入 API；新工程 `ino_build` 必然报 `还没有设置Ethercat NIC！源Mac等于00-00-00-00-00-00!`，需 IDE 里选中主站把 `网络名称` 改成真实网卡名（本机 `以太网`）再 Ctrl+S。② `desktop_ocr` 在 0.6.0 上直接失败：`OCR helper compile failed ... error CS1010: 常量中有换行符`，别再调它；`desktop_accessibility_tree` 在 IDE 加载完成后可读（MainForm），但 `_treeTableView` 是 Custom 控件、子项为空，树内控件只能靠截图坐标。

### INV-60 编译消息类别必须硬编码兜底（2026-11-16，借鉴 codesys-mcp-persistent 并在常驻会话实测）

**编译消息类别必须硬编码兜底（2026-11-16，借鉴 codesys-mcp-persistent 并在常驻会话实测）**：① `system.get_message_categories(True)` 在**首次 build 之前**常只枚举出 Script messages / Precompile、**缺 Build 类别**；只按枚举结果读 → 编译错误瞒报成 0（参考实现真机遇过 288 条报 0）→ 必须**无条件并上** 3 条 GUID：Build `97f48d64-a2a3-4856-b640-75c046e37ea9`、Additional code checks `220493a1-f49b-4416-9a3f-a545db707cbe`、Precompile `217bc73e-759b-4a3c-bfa1-991c938a6541`（`server/runner_lib.py` 的 `BUILD_GUIDS`）。② `Application` 是 ScriptObject，**没有 `get_message_objects`**；只能 `system.get_messages(guid)`，**不传 guid 恒返回 0 条**。③ 返回集合**不支持切片**（`got[:30]` 报 `expected int, got slice`），只能 for 迭代。④ 要 clear_messages 再编译，否则历史消息叠加。⑤ 现在输出 `BUILD RESULT: N error(s), M warning(s)` + `done_marker`（消息含「构建完成」）；2026-11-16 AC703 模板实测 13 条消息 / 0 错误 1 警告（CmpLog）

### INV-62 常驻会话（watcher）硬事实（2026-11-16 探针四 + 实测，V1.9.1.6）

**常驻会话（watcher）硬事实（2026-11-16 探针四 + 实测，V1.9.1.6）**：① `--runscript` 脚本返回后 **IDE 不退出**，后台 .NET 线程继续跑；线程结束进程才退 → 常驻必须用不退出线程。② 后台线程调 `se.system.execute_on_primary_thread(cb)` 是**同步**的（cb 在主线程跑完才返回）。③ `import scriptengine as se` 能拿到全部注入对象，但 `sys.path[0]` 是 `...\CODESYS\ScriptLib\3.5.10.40`、**不是脚本目录** → 自带模块要自己 `sys.path.insert(0, HERE)`；被 import 的模块**拿不到注入全局**，必须显式 `se.projects` 绑定（`runner_lib.bind()`）。④ `se.projects` 是 ScriptProjects、**不可迭代**；无工程时 `se.projects.primary is None`；`ScriptProject` 没有 `get_name()`。⑤ 后台线程里 `print` 会崩 CODESYS → watcher 只写日志文件；`watcher.py` 必须**纯 ASCII**；结果写盘必须 `json.dumps(ensure_ascii=False)` + 显式 `encode("utf-8")` 写二进制（IPy2.7 用 `open(...,"w")` 写 unicode 会按 ascii 编码，中文直接 UnicodeEncodeError，结果写不出 → 命令文件留成毒消息 → 1 Hz 无限重试烧满 CPU，参考实现踩过）

### INV-63 ino-mcp 0.2.0 常驻引擎（2026-11-16 实测）

**ino-mcp 0.2.0 常驻引擎（2026-11-16 实测）**：① 链路：`ino_mcp.py` → `server/persist_engine.py`（Python3）→ `%TEMP%\ino-mcp-persistent\s-<时间>-<uuid>`（`commands/`、`results/`、`ready.signal`、`heartbeat`、`terminate.signal`）→ `server/watcher.py`（IronPython 常驻）→ `execute_on_primary_thread` → `runner_lib.execute()`。② 实测：watcher ready **12.5–14.6 s**（冷启动）；第一个作业含启动 34.5 s；**温读 4.2–4.4 s**（AC703 模板，原来每次 30 s+）；同一会话编译 57.5 s。③ 接管 adopt = 进程存活 + profile 相同 + 代码指纹 `lib_stamp`（`watcher.py`+`runner_lib.py` 的 sha1[:12]）相同 + `__ping__` 通；MCP 重启**不会**叠第二个 IDE。④ 命令超时（`command_timeout_sec`，默认 600）或起不来 → 杀会话并回 `engine_error`，`run_job` 自动退回 headless（每作业一个 `--runscript=runner.py` 实例）；`ino_ide` 的 `action=status/launch/shutdown/restart/clean` 管会话。⑤ headless 通道现在也把 `runner_lib.py` 拷进作业目录（`runner.py` 只是薄壳）。⑥ `config.json` 新增 `mode`、`ready_timeout_sec`、`command_timeout_sec`、`fallback_headless`、`persist_root`

### INV-64 模板包工具化 + 表单 v2 + 模块父设备（2026-11-16，ino-mcp 0.3.0 实测）

**模板包工具化 + 表单 v2 + 模块父设备（2026-11-16，ino-mcp 0.3.0 实测）**：① 工具：`ino_template`（project/package/stations/form/mode/overwrite）只写 IEC 程序；`ino_frame` 加 `package`（缺省 `program-v1`，可被表单 `01_工程信息` 的「程序模板包」覆盖，填「无」退回旧骨架）；包目录 `<INO_MCP_ROOT>\templates\<包名>` 必须有 `manifest.json`。② **同名任务必须合并成一条规格**：manifest 的 `ETHERCAT` 与 `MainTask` 两条都落到同一真实任务时（无主站工程 → ETHERCAT 回退 MainTask），按顺序应用会「replace 先清空、后一条 added=[]」→ 13 个程序哪个任务都不在，**unchecked 仍为空、照样 0 错误**。修法=`_package_tasks` 先按 `_task_index` 解析真实任务名、同名合并（members 去重、`replace` 取或、`fallback_from` 提示）。③ 表单 v2：`01` 加「程序模板包」；`03_轴表` 缩到 **7 列**（序号/工位/轴名称/电机名/伺服型号/轴号/备注）——**轴参数不进表**（INV-56）；`07_ECT网络节点` 8 列（40 行），新增「父设备(模块用)」，旧 7 列表按表头自动识别（G 列是否含「父设备」）。④ 模块：耦合器（GL20_RTU_ECT 等）下没有模块 → 编译必报「从站设备后至少得挂一个模块」；`op_netcfg` 的 `slaves` 支持 `parent=<父设备名>`，两遍建（先顶层、后模块），父设备不在 → `failed_detail`；GL20-4DA 实测 `type 68 / id "100000_10F41040_Analog Out_GL20-4DA" / version "0"`。`build_network_plan` 对「耦合器无模块」只给 warning、不拦生成。⑤ 实测：AC703（无网络）3 工位 35 对象 22.2 s → 0 错 1 警 `unchecked=[]`；真实表 10 工位 → 49 对象 + 32 从站 + ETHERCAT 20 成员，107.7 s，2 错（NIC + GL20 无模块）→ 补 GL20_4DA 后 **1 错 1 警 `unchecked=[]`**。NIC 与模块仍是人工/表内两件事（INV-59）。⑥ 改 `server/runner_lib.py` / `watcher.py` 后**不必手动重启**：0.3.0 起 `ensure()` 比对 `lib_stamp`（两文件 sha1），发现变了就先杀旧会话再起新的（实测 16.0 s）；改 `ino_mcp.py` / `persist_engine.py` 仍要 `restart_mcp.ps1`。

### INV-65 参考实现 codesys-mcp-persistent 0.7.1 在汇川上的设备/编译对照（2026-11-16 实跑，InoProShop V1.9.1.6）

**参考实现 codesys-mcp-persistent 0.7.1 在汇川上的设备/编译对照（2026-11-16 实跑，InoProShop V1.9.1.6）**：① 它的 `add_device` 工具在 InoProShop **必失败**——`Device` 和 `Device/ETHERCAT` 都只有 `add(name,type,string_id,version,"")`，**没有 `add_device` 方法**；实测报 `TypeError: Object ... does not expose add_device`。② 工具 schema 的 `deviceId` 只收**整数**，而汇川设备 ID 是字符串（GR20T `100000_10F4300200000000`、主站 `0000 1002`）→ 参数层就表达不了。③ `list_device_repository` 本机枚举到 730 条，但 name/vendor **全为 null**，`nameContains=GR20T` 返回 0 → 不能用来查 ID。④ 唯一可行路径是 `eval_python`：它 exec 的 globals **没有注入的 `projects`**，必须 `import scriptengine as se; se.projects.primary`；用 `dev.add(...)` 可加主站 + 4 个 GR20T（本次 `_work/refmcp_probe/RefStation.project` 即如此建成）。⑤ 编译计数不可信：同一 `RefStation.project`，参考实现报 **122 错 2 警**（含大量 `Tparam_...` 未知类型），我们的 `ino_build` 报 **1 错 1 警**（唯一真实错误=EtherCAT 未设 NIC）；它扫**所有** message category 并计数，把非 Build 类的设备参数生成错误也算进来。计数以「构建完成」标记为准（INV-60）。⑥ 加完从站后树顺序仍是乱的（GR20T_2/base/_3/_1），再次证明脚本 add 顺序≠总线顺序（INV-35）。⑦ 结论：常驻 IPC/接管可借鉴，**设备树与编译计数不要照抄**；摆工站/从站仍走 `ino_netcfg`（本次同题 6.9 s，1 错 1 警）。

### INV-67 在线调试与 eval 逃生口（ino-mcp 0.4.0，2026-11-16 落地/首测）

**在线调试与 eval 逃生口（ino-mcp 0.4.0，2026-11-16 落地/首测）**：① 6 个工具：`ino_connect`(connect/disconnect/status)、`ino_download`(auto/online_change/full)、`ino_read_variable`、`ino_write_variable`、`ino_monitor_variables`、`ino_eval`。**只能走常驻会话**：登录态和 online application 在 watcher 进程里，headless 每次新 IDE；常驻失败时 online/eval 明确不回退（`fallback_disabled=true`）。② `connect` 打开工程 + `create_online_application` + `login(Try)`，会保留工程句柄，`disconnect` 才注销并关闭；连接期间普通工程操作会报「先 disconnect」。③ **本地化坑**：汇川把 `Stack empty` 报成中文「堆栈为空」；`_ensure_online_app` / `_set_device_address` 必须两种都认，否则不会走 `_with_executor` 重试，直接报「堆栈为空」；已加 `_stack_empty`。④ 无硬件实测：connect 24.1 s 走到 login 后报 `login(Try) 失败：...网关配置不正确...`；download auto 先 Try 再 Force，报 `login(Force)`；disconnect 0.7–2.2 s 清理干净。⑤ `read` 路径 `GVL.var`（不加 `Application.`，会自动剥前缀重试）；`write` 只能 `set_prepared_value` + `force_prepared_values`，**写入即 FORCE**，`unforce:true` 才尝试 `set_unforce_value`；`monitor` 在主线程循环读，**阻塞 IDE**，duration ≤ 60 s，实机建议 3–5 s。⑥ `eval` 在常驻 IDE 主线程 exec，`allow_eval` 默认 true；捕获 SystemExit 但**不要主动 `se.system.exit()`**；改动只在内存，需自己 `save()`；轴参数/PDO 仍归用户（INV-56）。⑦ 真机 connect / download / read / write / monitor 的在线实测仍待用户接实物。

### INV-68 GVL 新增带 `AT %MB` 的全局量：地址冲突要按「符号 XML + GVL 声明」全集判断（2026-11-20 实测，DEMO01）

**GVL 新增带 `AT %MB` 的全局量：地址冲突要按「符号 XML + GVL 声明」全集判断（2026-11-20 实测，DEMO01）**：① **只查目标 GVL 内部的空档会踩坑**——`LwordTag`（T_LWORD，%MB131320..131327）、`BoolTag/IntTag/RealTag…` 这些 tag 变量在**别的 GVL** 里占着同一段地址；我按 GVL_AutoData 内部空档把 `g_lrWtInsertX3Pos` 放到 `%MB131320` 后，全量编译报 `“LwordTag”地址重复(重复地址范围为：%MB131320~%MB131327)`，换 `%MB131432` 又报 `“g_atSensorDisableDelay”地址重复(%MB131424~131603)`、`“g_iDA_CH0Temp”地址重复(%MB131422~131423)`。② **正确做法**：全量编译一次后读 `<工程名>.Device.Application.xml` 里所有 `directaddress="%MB…"` 的节点（**只含已发布 symbol 的变量**），再并上 GVL 声明里所有 `AT %MB…` 行（未发布的变量只在声明里出现，例如上面两个），两者并集才等于真实占用图。③ **汇川/CODESYS 不会给没有 `AT` 的 GVL 全局量自动分配 `%MB` 地址**（符号 XML 里这类变量只有 `<Node name=…/>`、没有 `directaddress`），所以「新变量不写地址」= 放弃地址访问、只保留符号名访问；C# WinForm 用 `Application__GVL_AutoData__xxx` 这类符号 Tag 时够用，若 HMI/C# 按地址读写则必须显式给一段确认空闲的 `%MB`。

### INV-69 上位机（C#/MES）↔ PLC 联调验证口径（2026-11-21 DEMO01 实测，实物 PLC）

**上位机（C#/MES）↔ PLC 联调验证口径（2026-11-21 DEMO01 实测，实物 PLC）**：① **写 PLC 和更新界面缓存有先后**——DEMO01 的 MES PUT（`MES\ValuesController.cs:224`）先 `await BatchWriteToPlcAsync(updates)`，**之后**才在 UI 线程更新 `ClassVariable`（238 行起），所以任何挂在「写 PLC」上的重算逻辑若读界面缓存或写完立刻回读 PLC，拿到的都是**旧值**，必须只用本次请求带的原始值（DEMO01 已改成 `RecomputeInsertArrayForSideAsync(isSideB, updates)`）。② 写 PLC 不等于 PLC 会重算：FB 靠 `g_xPositionCal` 上升沿（DEMO01 的 FB 算完自己 `bExecute:=FALSE`），要给它 0→1 的边沿，且两个 FB 不能共用同一个触发（共用时后面那个永远拿不到边沿）。③ 按侧参数要灌进 FB 真正读的**共用**变量：DEMO01 的 17 个 VAR_IN_OUT 绑的是共用全局，MES 只写按侧 A/B 变量时 FB 看不到，得先同步共用再触发。④ **判断 PLC 真值不看界面蓝色缓存行**：DEMO01 点阵圆点走 `HandleRadioChecked(index)`（SystemSetting.cs:9082）从 PLC 回读单点填「根据当前位置快捷保存」，是可靠读数手段；**点完要等 ≥0.8 s 再截图**，否则框里还是上一次的值（我因此误判过「改了没生效」）。⑤ 交叉/使能这类 **BOOL 非保持量重启即为 False**，按钮颜色只是界面缓存，不能当状态源；要开必须在界面点一次。⑥ MES 接口：`GET ?id=740&id=741` 必须**重复 id 参数**（逗号写法 404），`PUT` body 是**字符串值**数组 `[{"id":"740","value":"30.5"}]`。

### INV-70 C# 上位机（DEMO01-TEC）改码/编译/部署（2026-11-21 实测）

**C# 上位机（DEMO01-TEC）改码/编译/部署（2026-11-21 实测）**：① 编译用 `MSBuild /t:Rebuild /p:Configuration=Release /p:Platform=x64`；工程路径含中文与空格，**必须写成 .ps1 再 `powershell -NoProfile -File` 调用**（直接拼在命令行里会解析失败；pwsh 工具内也不能再调 `pwsh`）。② 复制到 `bin\x64\Release` 时若报 `MSB3027/MSB3021 文件被锁定`，**只影响复制、代码是好的**；占用者可能是 `DEMO01-TEC.exe`，也可能是 **VS 调试宿主 devenv**（标题带「(正在运行)」）——后者要 Shift+F5 停调试（`keypress` 投不进 VS，用 P/Invoke `SetForegroundWindow` + `SendKeys('+{F5}')`）。③ 改源码前备份 `*.bak_<用途>_<时间戳>`；源文件是 **UTF-8 BOM + CRLF**，python 打补丁按 `newline=""` 读写并保持 BOM/CRLF，多行匹配先整体转 LF 再断言唯一命中。④ 界面上回车：WinForms 收不到 `keypress(["enter"])`，要先 `activate_window` 真实点进文本框，再 `Add-Type -AssemblyName System.Windows.Forms; [SendKeys]::SendWait("{ENTER}")`（不激活按键会落到 DSH 窗口）。⑤ 改完要验「真改到了」：C# 看写入后的源码/文件大小 + `bin` 里 exe 的 LastWriteTime；PLC 侧看 `ino_export_native` 导出的 native XML（编译 0/0 不能证明）。

### INV-71 把改造过的 FB/GVL 移植到另一台机的工程（2026-11-21 三代 DEMO01 实测口径）

**把改造过的 FB/GVL 移植到另一台机的工程（2026-11-21 三代 DEMO01 实测口径）**：① **目标工程先 diff，别以为和源工程一样**——三代里 `FB_WirePositionCalculatorA1` decl 1961 / impl 6737，与二代「改动前原文」逐字符相同，但 `GVL_AutoData` **没有** `g_lrWtInsertX3Pos/Z3Pos`、LD 却已经把 4 个基准脚接好（`X2Pos[0]→BaseX2_1`、`Z2Pos[0]→BaseZ2_1`、`X2Pos[1]→BaseX2_2`、`Z2Pos[1]→BaseZ2_2`）→ 先确认「哪些已就位、哪些要补」，再动手。② **存盘状态必须先核**：磁盘 `.project` 11,399,187 B（11-09）而 `.autosave` 12,524,232 B（当天 16:54）且有 `.~u` 锁 → 说明 IDE 里有未保存内容，此时写盘会把它冲掉。正确做法：让用户在 IDE 里 Ctrl+S，确认 `.project` 的**大小和 mtime 都变了**再往下走（本次变成 12,524,232 B / 17:15:24）。③ **先在目标工程的副本上试写 + 编译**（`ino_write_pou` 写副本 → `ino_build(check_only=true)` 79 s、再 `check_only=false` 106 s 都 0/0），证明写法和机制可行后再动真工程；真工程流程照旧：Stop-Process 该 IDE → 删 `.project.~u` → `ino_write_pou(mode=in_place)` → 全量 `ino_build(check_only=false, allow_unchecked=true)`（三代 96.1 s，0 错 0 警）。④ **`ino_write_pou` 可以直接写 GVL**（用 `declaration` 一项；机制见 INV-57 的 kind 透传），不是只能写 ST 对象——本次就是用它一次写进了 A1、旧 FB、GVL 三个对象。⑤ **跨工程搬 GVL 变量必须去掉 `AT %MB`**：两台机的 `%MB` 布局不同（三代换了硬件、IO 定义全变），带地址搬过去极易地址重复（INV-68）；三代加的 `g_lrWtInsertX3Pos/Z3Pos` 因此不带 AT，只保留 `{attribute 'symbol':='readwrite'}` 走符号访问。⑥ **编译 0/0 不等于移植成功**：必须 `ino_export_native` 导 native XML 逐项计数（三代：A1 里 `iEffRows`×15、`X3Pos`×3、`RInterval`×4；旧 FB 只剩注释 + `bPrevExecute`、`FOR iClearIndex` 计数 0；GVL 里 X3/Z3 各 1；`POU103_Auto` 四个基准脚与 `g_xPositionCal`×2 未变）。

### INV-72 上位机工程目录会被用户改名：以「运行中进程路径」为准（2026-11-21 踩坑）

**上位机工程目录会被用户改名：以「运行中进程路径」为准（2026-11-21 踩坑）**：① 我把 C# 改在 `<上位机工作区>\<供应商A>需要修改的二代版本\DEMO01-TEC最后修改版 -国际化`，用户中途把它改名成 `<上位机工作区>\二代版本\DEMO01-TEC最后修改版 -国际化`，于是脚本里写死的 SysLog 路径失效，查询报 `sqlite3.OperationalError: unable to open database file`——**这不是库没建/没表，是路径过期**。② 权威路径用 `(Get-Process DEMO01-TEC).Path` 取（本次 = `…\二代版本\DEMO01-TEC最后修改版 -国际化\bin\x64\Release\DEMO01-TEC.exe`），sqlite 就在同一 `bin\x64\Release` 下（`AutomaticStoreMotion.sqlite` 存 SysLog，`AutomaticStoreUser.sqlite` 存账号）。③ 目录改名后要同步改：`<WORKSPACE>\_work\build_DEMO01.ps1` 里的 `$proj`、`q_syslog.py` 里的 sqlite 路径、交接文档里的路径表。④ 判断「跑的是不是新编的 exe」：比 exe 的 `LastWriteTime` + 大小（本次 11,875,840 B / 16:44:03），别只看文件夹。

### INV-73 wincu 桌面自动化（WinForms 上位机）新细节（2026-11-21 实测；wincu 已于 2026-12-15 停用，以下仅历史）

**wincu 桌面自动化（WinForms 上位机）新细节（2026-11-21 实测；wincu 已于 2026-12-15 停用，以下仅历史）**：① `windows_computer_use_invoke` 的 `action` 只接受 `default/expand/collapse/scroll_into_view`，传 `click` 直接 `INVALID_ARGUMENTS`；点按钮用 `action='default'`。② **读控件数值别截图**：`element_info` 传屏幕点即可拿到该控件的 `automationId` 与 `name`——DEMO01 的「根据当前位置快捷保存」两个框 automationId 是 `INXShowNow`/`INZShowNow`，`name` 就是 PLC 回读值；配合点阵圆点（`HandleRadioChecked`）可全程不截图读点位。③ **点阵圆点坐标不均匀**，相邻 x 可能落在同一个点上（实测 x=330 与 400 都读到 6.5/20.5），所以**不能用「第 n 个坐标=第 n 点」推断**，必须以回读值反证索引。④ **上下交叉按钮只改标志、不重算阵列**：连续点两次切错方向后会出现「标志=False 但数组还是交错」的不一致；还原时要么最后再触发一次阵列（写任一基准点回车），要么靠 SysLog 的 `点击了N侧上下交叉按钮,工位状态变化:True--->False` 行核对最终方向。⑤ 写文本框的稳定套路仍是：按 automationId `find` → 点中心 → `set_value` → `pwsh` 里 `SendKeys('{ENTER}')`；UIA 偶尔取不到刚用过的控件，重试 3–4 次（每次等 0.8 s）即可。

### INV-74 LD/FBD 出文字梯形图 `ino_native_ladder`（2026-12-04 实测，DEMO01）

**LD/FBD 出文字梯形图 `ino_native_ladder`（2026-12-04 实测，DEMO01）**：① 入口两种：`file`（现成 `.native`，最快）或 `project`+`names`（缺导出时自动调 `ino_export_native`，约 50s）；`networks` 只出某几个网络，`out_file` 落盘全文，`max_lines` 默认 400 行截断。② 语义（DEMO01 标定）：触点 `Flags` 0/1/16 = 常开/常闭/上升沿；线圈 0/2/3 = 普通/置位 S/复位 R；串联 = `AND` 隐含盒 / `Input` 前驱链，并联 = `Trees` 兄弟（输出 `(A OR B)`）；`MOVE` 等盒子的写入目标在 `OutputItems`（不是线圈），已一并画出。③ 自检硬门槛：渲染出的触点/线圈/盒子数必须与 XML 逐项相等，否则 `ok=false` 并列出漏渲染触点 id（开发期靠它抓出「Input 里再套分支项」「盒子 InputItems 里套 item」两类漏遍历）。④ 已验证 8 个 DEMO01 POU 计数全对（含 `ACT_气缸` 290 触点/278 线圈/102 盒）；ST/CFC 没有 `NetworkList` 不支持；网络序号是导出顺序，不等于 IDE 显示编号。

### INV-75 `ino_download` 的 create_boot_application 在 V1.9.1.6 上必失败（2026-12-09 实测，<示例项目>工程）

**`ino_download` 的 create_boot_application 在 V1.9.1.6 上必失败（2026-12-09 实测，<示例项目>工程）**：① `runner_lib.py:2200` 的无参调用 `_with_executor(app.create_boot_application)` 在脚本执行器里抛 `未将对象引用设置到对象的实例`（NullReference）；**下载本身是成功的**（`state=run`），只是 boot 应用没建 → 断电重启会加载旧程序，而工具只回 `boot_application:false`。② **正确调用要带一个字符串参数**：eval 里 `prj = se.projects.primary` → `prj.active_application.create_boot_application(u"")` 返回 OK、boot 重建（实测通过）。③ 对象必须是 `prj.active_application`（在线应用）；拿 `prj.find("Application",True)[0]` 那个离线对象调同名方法会报 `takes at least 1 argument (0 given)`，传 bool 报 `expected str, got bool`。④ 修法：把那行改成 `_with_executor(app.create_boot_application, u"")`。⑤ 交班提醒：`ino_download` 之后**必须看一眼 `boot_application` 字段**，false 就用 eval 补一次。另：Force 全量下载**会保留变量值**（本次 nDone/iCurProg 等原样留着），所以别把它当“清空环境”用。

### INV-76 CODESYS/InoProShop ST 字符串函数实测口径（2026-12-09，扫码枪工程 `PRG_ST_PROBE` 真机跑出，别再靠猜）

**CODESYS/InoProShop ST 字符串函数实测口径（2026-12-09，扫码枪工程 `PRG_ST_PROBE` 真机跑出，别再靠猜）**：① **没有 `CHAR` 类型**——声明 `x : CHAR` 直接报「未知类型: 'CHAR'」，字符一律用 `BYTE`/`SINT`。② **`s[i]` 是 0 基索引，返回 `BYTE`**（`sTest[2] = 16#1D` 可直接比较，实测 TRUE）；赋给 `SINT` 会报「BYTE→SINT 隐含转换」警告。③ **`FIND(s, sub)` 返回 1 基位置**，找不到返回 0：`FIND('AB\x1DCD','C')` = 4、`FIND(...,'$1D')` = 3。④ **`MID(IN, LEN, POS)` 参数顺序是「长度在前、位置在后」，而且 POS 是 1 基**——按 IEC 习惯写 `MID(s, pos, len)` 会得到完全错的结果（本次实测 `MID(sTest,1,2)` 得 'B'，即 LEN=1、POS=2 的 1 基）。⑤ `LEFT(s,n)` 正常。⑥ **字符串字面量支持 `$hh` 十六进制转义**：`'AB$1DCD'` 长度 = 5（GS 占 1 字节），另支持命名转义 `$R`(CR)/`$N`/`$T`；**这是把 GS/RS/EOT 写进 ST 字面量的唯一可行方式**。⑦ 在线监视把控制符显示成 `$1D` 形式——注意与现场软件导出的 `$0029`（**十进制**）长得像但不是一个东西，别混。

### INV-77 在线写入 / 下载 / RETAIN 的真口径（2026-12-10 实测，扫码枪工程 AC703）

**在线写入 / 下载 / RETAIN 的真口径（2026-12-10 实测，扫码枪工程 AC703）**：① `ino_write_variable` **只有强制一条路**（set_prepared_value + force_prepared_values）；`unforce:true` 在本机**不生效**（`set_unforce_value` / `unforce_all` 在脚本对象上都不存在，eval 里也调不到），要解强制只能在 IDE 菜单「在线 → 强制值 → 取消全部强制」。② **强制值会盖住程序对同一变量的赋值**：实测程序里每周期都写 `GVL_TEST.xStart := FALSE;`，变量却一直读 TRUE，直到在 IDE 里取消强制。所以「程序自动复位自己的输入量」这种设计，验证时**必须用「写入值」**，用强制写永远验不出来。③ **在线变更下载（Try）保留变量值、也保留强制值**；**全量下载（Force）在本工程把变量重置成初值（含 RETAIN）**——两次实测都如此，所以「下载能清强制」这个假设不成立。④ **`DINT_TO_TIME` 存在**（DINT 毫秒 → TIME），`VAR_GLOBAL RETAIN ... END_VAR` 语法也吃，编译 0 错误。⑤ **AC703 的 RETAIN 真能掉电保存**：用「写入值」把 `diStartHoldMs` 写成 3000 → 断电 10 秒 → 上电读回 **3000**（主人操作）。这条推翻了交接文档里「RETAIN 与 PERSISTENT 在汇川上不是一回事、未实测」的悬置项——**P3 的品番表可以直接放 RETAIN 区**。

### INV-78 需要人手时直接开口（2026-12-10 主人明确要求，长期有效）

**需要人手时直接开口（2026-12-10 主人明确要求，长期有效）**：凡是**我做不了、或者做了也不可信**的动作——在 IDE 点菜单/按钮、在监视表里「写入值」（非强制写）、断电重启、扫码枪实物扫码、插拔线、按本体按键——**直接叫主人做，不要自己绕**。主人原话：「以后需要我帮助直接和我说，我如果要离开就会提前和你说的，否则就是在看着你干活，想点击按钮，打开关闭，扫码这种，你就把我当成子代理来用就好」。⚠ 反例（本次实测白兜了半天）：为验证「程序自动复位 xStart」，我用 MCP 强制写 xStart=TRUE，**强制值把程序写的 FALSE 盖住了**，怎么都验不出来；正确做法是直接请主人在 IDE 里用「写入值」，两分钟就验完（见 INV-77 ②）。判断标准：**只要这个动作的结果里包含「物理世界」或「非强制写」，就交给人**，并且开口时把「做什么、看到他看什么、预期是什么」一次说清。

### INV-79 在线读一条变量约 5.5 s + 短脉冲必须靠 PLC 边沿计数取证（2026-12-10 实测，<示例项目> AC703）

**在线读一条变量约 5.5 s + 短脉冲必须靠 PLC 边沿计数取证（2026-12-10 实测，<示例项目> AC703）**：① `ino_read_variable` 单条往返实测 5.4–5.6 s；100 ms~3 s 的脉冲用读变量根本抓不到，会误判成「设备没反应」（本次差点把已打通的示教判成失败）。正确做法：**在 PLC 里做边沿计数，读计数器差分**（本次 `PRG_LT31TEST.nTOEdge`），或者把脉宽放到 ≥10 s 再读。② `ino_monitor_variables` 受同一限制：`interval_ms` 设 20 ms，实际每样本仍约 5 s，且只输出「状态变化」的样本，不能当示波器用。③ 强制写 BOOL/DINT 会长期盖住程序赋值（INV-77② 延伸），测完必须请主人在 IDE 取消全部强制。④ 计数器差分本次证出三条结论：3 脚是电平式 TEACH 模式切换、10 ms 有效/5 ms 无效、REMOTE=TRUE 是受理门槛——单靠读变量一条都看不出来。

### INV-80 写工程前先 disconnect + 别信 ino_build 的 ok（2026-12-10 实测，<示例项目>）

**写工程前先 disconnect + 别信 ino_build 的 ok（2026-12-10 实测，<示例项目>）**：① ino_download / ino_connect 会把工程开在常驻 IDE 里，之后 ino_write_pou(mode=in_place) 直接报「工程正被 IDE 打开（存在 .~u 锁）」——先 ino_connect(action=disconnect) 再写，写完重新 download。② ino_build 返回的 ok 只代表调用成功：本轮 ok:true 而 build_result 是「4 error(s)」，直到 download 才炸（login(Force) 失败）；判定编译是否成功必须看 data.errors / build_result。③ 本轮 4 个错误的根因是 ST 注释结尾写成全角括号「调）」，*) 没闭合，把后面整段吞进注释——改完 ST 顺手数 (* 与 *) 是否配平。

### INV-83 InoTouchPad 的变量来自 InoProShop「符号配置」导出的 XML，不是自动同步（2026-12-10 实测）

**InoTouchPad 的变量来自 InoProShop「符号配置」导出的 XML，不是自动同步（2026-12-10 实测）**：① HMI 工程 DevXml\1.xml 就是那份符号配置，只含勾选过的变量；新建 GVL 不勾选在触摸屏里根本看不到。② 符号配置对象（Application 下 Symbols）脚本只暴露 get_children，没有添加接口，只能在 IDE 里点。③ .hmiproj 与 obj\*.sr 都是二进制，脚本改不了画面。④ 流程：勾选 → 编译 → 导出 XML（本例输出 <工程名>.Device.Application.xml）→ InoTouchPad 标签变量组_301「导入」→「同步」→ 编译。⑤ **2026-12-15 实测闭环（<示例项目>）**：`write_tags` 直接补的 20 个 GVL_HMI 标签仍报「变量标签地址在标签文件中不存在！配置的索引变量不生效！」——因为 `DevXml\1.xml` 还是旧 2240 B（GVL_HMI 0 个）。InoProShop 符号配置页确认 GVL_HMI 已勾 →「导出」（7032 B、129 符号）→ InoTouchPad 标签变量组_301「导入」该 XML（提示「标签通讯_301 导入成功！」）→「同步」→ F5，旧警告消失（0 错 1 警，余下 CN005 溢出）。副作用：22 条 Tags.Comment 被清空、TableTrigger 5→28；详见 `<WORKSPACE>\触摸屏_避坑手册.agent.md` TSC-26/27。

### INV-84 取消强制 ≠ 恢复原值；断电重启后 8 位归 0 会把本体锁成 1 号（2026-12-11 实测，<示例项目>）

**取消强制 ≠ 恢复原值；断电重启后 8 位归 0 会把本体锁成 1 号（2026-12-11 实测，<示例项目>）**：① 取消强制后变量**保留强制期间的值**——本次 diTeachMaxHoldMs 600000→强制 8000→取消后仍 8000，iTo 1→强制 10→取消后仍 10；必须用 IDE「写入值」覆盖，别以为取消强制就回初值。② PLC 断电/重启后 `o_xBIT0..7` 全 FALSE（8 位输出初始 0），若本体同时被 TEACH/REMOTE 边沿触发，会把 0 锁存成**程序号 1**；重启后必须核对本体屏幕号，需要时重新切番。③ 判定「本体号是不是被程序改的」：先读 `iActiveNo`/`iSwitchCount`（非 RETAIN，重启后 0；程序切过番才会 >0）——本次两者全 0、8 位全 0，判定是重启锁存而非切番动作。

### INV-85 D2 = 字符数 + 2；「75」先问清是哪一个（2026-12-14 实测，<示例项目>）

**D2 = 字符数 + 2；「75」先问清是哪一个（2026-12-14 实测，<示例项目>）**：① 读码器把一帧分两处写——D2 一个长度、D3 起内容，且 **D2 把结尾 CR+LF 也算进去**。实测：定长帧 D2=75 / 实取 73 字符、APPL 帧 D2=23 / 实取 21 字符，恒差 2。② 于是「D2 报 75」与「格式书列号 75 格」是两个毫不相干的 75（一个含 CRLF 的字节数、一个表格格子数），拿它们互相解释会推出「少了 2 个空格」这种错结论。③ **`ino_read_variable` 读 `STRING`/`WSTRING` 返回的是 CODESYS 字面量，带首尾单引号**（实测首尾都是 ASCII 39）；`LEN` 之前必须剥掉，否则正好多 2——与 D2 的 2 撞在一起最容易得出错判断（本轮第一次就被骗到报了个 75）。④ 判据：`nFrameLen - nChar` 应恒为 2；`FB_HikIDH3000` 已加输出 `xShortFrame`（差值 >2 且非 `xOverflow` 时单周期置 TRUE）。⑤ 想核字符数先读 FB 实例的 `nChar`（`PLC_PRG.fbScan.nChar`），比数引号可靠。

### INV-86 把「静默早停」做成可观测位（2026-12-14，<示例项目> FB_HikIDH3000）

**把「静默早停」做成可观测位（2026-12-14，<示例项目> FB_HikIDH3000）**：① 凡是「按报文声明的长度读、遇终止符就停」的解析器，都有同一种静默失败——声明长度 100、数据在 74 处就断了，循环照样停、照样交出一个看似正常的短串，`xOK` 还是 TRUE，谁都发现不了；上位比对照样算通过与不通过。② 修法：把「声明长度 vs 实际取到长度」做成一个输出位。判据写 `实际 < 声明 - 正常尾部`，**用 `<` 不要用 `<>`**——换设备后尾部可能只发 CR（差 1），`<>` 会天天误报。③ 我们自己截断缓存（overflow）时必须跳过这条判据：那是「我们截的」，不是「对方给少了」，两种故障不能混成一个灯。④ 与内容层的 NG 码分工：完整性属于「拿数据」环节，结构/长度是否合规属于「判数据」环节——混在一起就没法定位到底该查线还是查料。⑤ 它是单周期脉冲（与 xEmpty/xNoRead 同法，每周期开头复位），要长期记录得由 HMI 自己锁存计数。

### INV-87 不用强制的「写入值」脚本路径（2026-12-15 <示例项目>实测）

**不用强制的「写入值」脚本路径（2026-12-15 <示例项目>实测）**：`ino_write_variable` 只能 force（程序写回会被强制值盖住）。要像 IDE「写入值」那样写：`ino_eval` 里 `app=ONLINE.get('app'); app.set_prepared_value('GVL_HMI.xTeachCancelBtn','TRUE'); app.write_prepared_values()` —— 成功让 PLC 取消分支受理并自行写回 FALSE，没留强制。本版本 app 还暴露 `set_unforce_value`/`unforce_all_values` 属性（未单独验）。另：`ino_connect` 在别的 IDE 占工程时报「所选工程正在被'<USERNAME>'在'<PC_NAME>'上使用」→ 保存并关掉那个 InoProShop 窗口（保存提示选是 → 退出确定）；本次关后重试 75.6s 连上、读变量 1–1.7s/条。

### INV-88 ino-mcp 0.6.0 真机：write_mode=write 非强制写且 PLC 自复位；value_text 去引号；monitor 单帧近 3 s 会警告；编译 errors>0→ok=false

**ino-mcp 0.6.0 真机实测（2026-12-15 <示例项目> PLC <PLC_IP>，GR20T_ECT_1616EMN 节点 0058）**：① **`ino_write_variable` 新增 `write_mode='write'`** → `set_prepared_value + write_prepared_values`（非强制，`forced:false`，无残留）；写 `GVL_HMI.xTeachCancelBtn=TRUE` 后 PLC 自行复位回 FALSE、`xCanOperate=TRUE`/状态机无变化。0.6.1 起默认改为 `write`（见 INV-98）；`force` 仍是 `force_prepared_values`（程序写回会被强制值盖住）。② **`ino_read_variable` 返回形状**：本版本 CODESYS 的 `val` 没有 `.type` 属性，`val.value` 是字面量——BOOL 读作 `TRUE`/`FALSE`、INT 读作 `INT#2`、UDINT 读作 `UDINT#12`、STRING 单引号、WSTRING 双引号；0.6.0 的 `_read_one` 已把 `value`/`type` 分开取并按整串首尾单/双引号识别 STRING/WSTRING → `value_text`（去壳）与 `quoted`（旧 `value/raw` 原样保留）。**判定 STRING 不要看 `.type`**。③ **`ino_monitor_variables` 不能抓短脉冲**：真机 3 变量 1 帧 `frame_ms=2922`，请求 `interval_ms=100` 实际做不到；0.6.0 返回 `frame_ms`/`actual_interval_ms`/`avg_frame_ms`/`max_frame_ms`/`warnings`（单帧峰值 > interval 也警告：`MONITOR_SLOW_SINGLE_TESTS_OK`）。脉冲仍须用 PLC 边沿计数（INV-79）。④ **编译门禁已落地（0.6.0）**：`ino_build/ino_frame/ino_scaffold/ino_template` 的顶层 `ok` 由 `build.errors==0` 决定，`errors>0` 或 `errors=None` → `ok:false` 并返回 `build_ok/build_errors/build_warnings`；真机实测 `ino_build` 正常工程 ok:true/0错0警；临时工程写 `xA := ;` → ok:false/build_errors=1；未挂 MainTask 的 POU 仍被原有 `_gate_unchecked` 拦下（ok:false）。⑤ **改了 `ino_mcp.py` 要 `restart_mcp.ps1`；改了 `runner_lib.py` 只重启 MCP 不够**——常驻会话的 `runner_lib.py` 是从 `server_dir` 导入的，改后新起的 watcher 才加载到新逻辑；本次第一次真机读没出现 `value_text` 就是旧会话所致，`ino_ide(action='restart')` 后生效（会重启常驻 IDE，先 disconnect 再操作）。⑥ **真机在线时不能同时跑 build**：`ino_build` 会报「当前还在线连接中…先 ino_connect(action='disconnect') 再跑 build」——先 disconnect。

### INV-89 符号配置勾选新 GVL_HMI 变量 / ino_eval 小抄（2026-12-16 <示例客户>，TRIG+RSET 轮）

**新加 GVL_HMI 变量后，ino_build 的「已发布变量总计」不会自动变大**（26→27→28 要 manual）。InoProShop 符号配置页先点「编译」，再展开 GVL_HMI（UIA node id 每次变，找 expanded=false 的 GVL_HMI 行 → ExpandCollapse.Expand）；新变量行的 checkbox 在 UIA 里没有节点，得用窗口截图按坐标点（InoProShop 1920 宽窗口的 UIA bounds × 0.933 = CUA 1792 截图坐标；本轮新行 `xTrigLevel` 的 checkbox 在 1792 截图约 (410,624)，`xResetBtn` 约 (410,407)）；勾上后 Ctrl+S → 点「导出」→ 成功框点「确定」；导出文件 7032→7628→8150 B。**勾选前要确认符号配置页已「编译」过**，否则新变量不出现。

**ino_eval 小抄（本轮实测）**：① 传 `projects.open(...)` 后，ino_connect 会报工程被占用 → 先 `p=projects.primary; p.save(); p.close()`。② eval 里 `projects.primary` 有 get_children(False)/find 等；`find('MainTask')` 从根搜回 0 个，要 get_children 递归遍历找 name=='MainTask'，读 `interval=4, interval_unit='ms', priority=2`。③ exec code 里的 def 看不到 loc 变量（gv 用默认参数 `def gv(name,_app=app)` 或不要判闭包）。④ 直接 `app.read_value` 连续读是旧值（同一段 eval 里 97,642 次全 FALSE、nReset 却已增）；`_with_executor(app.read_value, path)` 才过主线程但每次约 0.5s。短脉冲/边沿请用 PLC 自己的计数。⑤ `app.set_prepared_value/path + app.write_prepared_values()` 在 eval 里也可用作非强制写入。

**测量例子**：RSET 是 `tonReset PT=T#50MS` 的脉冲；v13 加 `iResetScans:UINT`（xResetActive 每扫描 +1）：写 `GVL_HMI.xResetBtn` TRUE（write_mode=write） → 回读 xResetBtn FALSE 自清 → `PRG_LT31TEST.nReset` 12→13、`PRG_LT31TEST.iResetScans`=14 → 14×4ms=56ms ✅。


### INV-90 <示例项目> v14：PLC_PRG 配方校验段 / ST 命名 / 新GVL符号导出 / 在线真值表手法

**2026-12-17 <示例项目> v14 实测（AC703，AM521同平台；candidate_v14 已下载实物）**：① **PLC_PRG 新局部量不要用短名 sT/by**：初版用 sT（与ST冲突）和 by（FOR…BY保留字）触发300个级联编译错；改名 sTermText/sApplText/byCh 后0错0警。② v14 在GVL_HMI新加11个变量（iVerifyResult/iVerifyReason/xVerifyPass/xVerifyBtn/xVerifyClearBtn/xCapTerminalBtn/xCapApplBtn/sVerifyPartNo/sVerifyApplNo/sVerifyTerminalCode/sVerifyApplCode，STRING(200)支持HMI可写），ino_build 显示发布变量仍28，不会自动变大——用户须在符号配置勾选并导出XML（本轮10443B、42Node、11新变量；导出→拷到HMI DevXml/1.xml并改LabelTagSetting.TimeStamp）。③ 校验逻辑在PLC_PRG第5段：xVerifyBtn上升沿（结尾 xVerPrevBtn:=xVerifyBtn; xVerifyBtn:=FALSE;）→读5个输入→原因码（1/2/3/10/11/12/20/21/22/23）→xVerifyPass/iVerifyResult/iVerifyReason；保存快照，输入变自动清。取码命令用 WSTRING_TO_STRING(GVL.aaa) 写STRING快照，且仅在 GVL.xScanOK=TRUE 才覆盖。④ 在线真值表用 ino_write_variable(write_mode='write') 逐字段写 GVL_HMI STRING（单引号）/WSTRING（双引号）/INT；写 xVerifyBtn=TRUE 后读结果（命令自清）；17/17通过，通过样例 7/<端子品番A-格式化>/<APPL样码A> + terminal <端子品番A> + #C<端子品番A><APPL样码A>。含控制符字面量用 $1D/$1E/$04；读回 value_text 可能显示转义形但PLC仍正确。⑤ HMI SetBit→PLC回读有1–2秒延迟，VNC点后至少等2秒再判。⑥ **未收尾**：内置配方 Load 外部 GVL_HMI String 标签在设备上会写坏 iTargetNo/sVerifyApplNo（之后值还会继续变）；即便修了预置 payload 404→402B 仍复现，根因未确认，不要写回/投用。详见 <WORKSPACE>/<示例项目>触摸屏_校验配方_交接_20261217.md §4–§5、触摸屏手册 TSC-53…59。


## 2026-12-18 补充：ino_download 不重置非保持变量 / warm reset 的脚本入口

- **ino_download(mode='full') 后非保持变量不自动回初值**：2026-12-18 <示例客户> candidate_v15 实测，下载前后 xRecipeLoaded=TRUE、udiRecipeRev/iSwitchCount、iActiveNo=21 等保持原值。不要用下载来模拟上电/重启；首扫描初始化代码（xRcpFirst等）只有真实复位后才按初值运行。
- **在 ino_eval 里做应用暖复位**：app=ONLINE['app']（ONLINE 是 dict）；从 app.GetType().GetMethods() 取 Name=='reset' 的 overload，用 from System import Enum; Enum.Parse(paramType,'Warm') 得到 ResetOption（Warm/Cold/Original），app.reset(opt, False)，再 app.start()。实测 reset 后非保持变量回初值、RETAIN 的 iActiveNo 保留；stop 后不 start 不会处理 PLC 扫描。reset 后 HMI 曾停在 GIF 开机动画，F7 重下 HMIPROJ 才恢复。
- **ino_eval 的 exec globals/locals 分离**：在代码里 def 的递归函数看不到同段代码的局部 list；要用栈迭代或把可变容器作为默认参数传入。ONLINE 是 dict：ONLINE['app']、ONLINE['prj']。


## 2026-12-21 下午补充：大 RETAIN 数组实测/在线修改下载/多发读回（INV-91…93）

- **INV-91 AC703 上 `VAR_GLOBAL RETAIN PERSISTENT` 大 STRUCT 数组真的掉电保持（编译内存区域报告不能当判据）**：12-21 在<示例客户> v19 加 `ST_RCP_STORE`（32B×999≈32KB）+ `GVL_RCP_STORE.astRcpStore : ARRAY[1..999] OF ST_RCP_STORE` 声明在 `VAR_GLOBAL RETAIN PERSISTENT`（带 6 条初始值）。ino_build `0 error 0 warning`；但消息里「内存区域1包含 保持数据：大小4096字节，最高使用的地址为20」「内存区域2包含 掉电保持数据：4096字节，最高使用的地址为17」与未加数组的 v18 **完全相同**（只有数据总大小 316,996→349,109，+32,113B，进了普通数据统计）。**实测**：先 ino_download(auto)（返回 mode=try、15s、state run，初始值 6 条已在）→ ino_eval app.reset('Warm',false) 后数组（含新增槽7 TSTV1）全在 → 用户断电约 10s 再上电：iRcpStoreCount 回到 6、槽1..6 全字段正确、非保持状态全归 0。**⇒ 不要用「保持区用量没变」判定 RETAIN 不生效，也不要只看 4096 字节就以为装不下；大数组在 RETAIN PERSISTENT 下能保持。**（count 用每周期 FOR 999 统计 xUsed，避免 count 自身 RETAIN 失效/初值问题。）
- **INV-92 ino_download(mode=auto) 加 DUT/GVL/接口/新变量也能走 try 在线修改成功**：v19 新增 DUT/GVL/10 个 GVL_HMI 变量后 `ino_download auto` 返回 `mode:'try'`、connected true、state run、15.4s、boot_application false；初始值（6 条种子）已生效；之后仅改 PLC_PRG 实现再 ino_download auto → try 成功 47s 且 `boot_application:true`。断电重启后确认仍运行新程序（有 iRcpStoreCount、array 全在）。改完记得读回验证；boot_application 偶发 false 时用 eval `prj.active_application.create_boot_application(u'')` 补。**没测**：再次 Force 全量下载会不会清 RETAIN 数组（前科说 Force 会把含 RETAIN 变量重置成初值→大改 PLC 重下前先假设会清）。
- **INV-93 状态切换后的 ino_read_variable 第一次可能混旧值；断电后需重连**：12-21 扫完 <背番号A>（VNC 屏已 88/1.75/0.86/<端子品番A>）后立刻顺序读 `GVL_HMI.iRecipeTargetNo/rRecipeStdCH/rRecipeStrokeMargin` 得到 121/1.12/0.86 的「旧+新混合」、再读一次才全对；加载 <背番号A> 后第一次读 margin=0.5、复读 0.86。判读以 VNC/稳定后二次读为准。另：断电上电后 `ino_connect status` 报 connected true/state run，但 ino_read_variable 报 `Application not logged in!` → 先 ino_connect(action=disconnect, project=…) 再 connect(37.7s) 后正常。`ino_eval` 里 `app.set_prepared_value('GVL_RCP_STORE.astRcpStore[i].xUsed','TRUE')` 循环 991 条 + `write_prepared_values()` 是一次调用成功的（0.7s）→ 满 999 边界测试后可同样写 FALSE 回滚（本次测完回滚 count=6）。

- **INV-94 新会话只读复核 v19 PLC 配方表的最快读法：`ino_monitor_variables` 批量读，不要逐条 `ino_read_variable`**：12-21 13:07 新会话 `ino_connect status` → connected=false（新会话无常驻登录）→ `ino_connect(action='connect', project='<PLC_PROJECT_ROOT>\PLC\扫码枪测试.project')` 39.7s → state run/mode try。一次 `ino_monitor_variables` 读 18 个 GVL_HMI 标量（duration_ms=2000）实际 13.7s、只出 1 帧 `frame_ms=13637` → 单条 5.5s 的逐条读法不划算。读数组用 `GVL_RCP_STORE.astRcpStore[i].xUsed/.sBackNo/.iTarget/.rCH/.rMargin/.sPartNo`，6 槽×6=36 个拆 2 组（≤32/组，1..3 与 4..6）一次读到；读回 iRcpStoreCount=6、state50、<背番号A>=88/1.75/.86/<端子品番A>、槽1..6 全对。读完 `ino_connect(action='disconnect', project=…)` 2.7s → connected=false，只读不改状态。**monitor 仍不是原子快照（TSC-119）**，判读以稳定后二读为准。


### INV-95 2026-12-21 v19 实物验证的 ino 口径（本轮实测）

- `ino_monitor_variables` 22 变量 1 帧 frame_ms≈20120ms（duration_ms=1000 也只采到 1 帧）；36 个槽字段分两组（≤32/组）各 ~2-20s。状态刚切换后第一帧可能混旧值 → 以 VNC 屏 + 稳定后再读为准。
- `ino_write_variable(write_mode='write')` 写 `GVL_HMI` 的 HMI 输入字段（sRecipeBackNo/iRecipeTargetNo/rRecipeStdCH/rRecipeStrokeMargin/sVerifyPartNo）：HMI 屏 ~立刻刷新；**同一返回的 readback 可能仍是旧值**（写 iRecipeTargetNo=90 返回 readback INT#88），下一次 ino_monitor 才 90。每次 write≈3.4s。REAL 用 "1.8"/"0.9"，STRING 用带单引号 "'<未知背番号>'"。
- 在 state50 下改这些字段会立即触发 state50 监工：state0 / xRecipeLoaded FALSE / iVerifyResult2 / iVerifyReason34 / xVerifyPass FALSE / xProhibitCrimp TRUE / sActiveBackNo ''（字段保持改后的值）。这是设计，不是写坏。
- v19 screen6 VNC 坐标（800×480）：端子盘导入 (725,137)、APPL 导入 (725,199)、校验 (500,260)、清除/复位 (629,260)、重新受理 (732,260)；screen5：查找/加载 (243,134)、保存/新建 (346,134)、删除… (63,329)、确认删除出现后 (176,329)、返回主界面 (730,22)、main 02 配方管理 (594,163)、main 03 扫码作业 (206,252)、screen6 返回主界面 (703,23)。
- VNC 用 DSH 自带 python（带 Pillow）：`<USER_HOME>\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`；it7070 venv 的 python 没 Pillow。本轮脚本 `_test\phys_20261221\phys_vnc.py`（shot / click x y wait shot / seq）。
- 同码重扫不出 xNew 的口径（FB_HikIDH3000 判 D2 长度+数据字变化；D1.8 手持不置位）见 TSC-135；要重新触发当前 sRaw 必须按 screen6「重新受理」(732,260)（xReacceptBtn→xRcpRearm→awLast[2]:=0）。


### INV-96 2026-12-21 v20 远程改 PLC_PRG + 在线下载的实测口径
- `ino_write_pou(mode='in_place', pous=[{name:'PLC_PRG', declaration:<原样>, implementation:<改后>, pou_type:'Program'}])` 可在常驻 IDE 未占原件时直接写回；回 `impl_ok/decl_ok true`、`wrote_in_place true`。写前必须把原 declaration/implementation 从 `ino_read_project(with_source=True)` 取全（原 implementation 31437 字符）；改后回读只有 PLC_PRG 的 implementation 变（31437→31712），declaration/其他 POU 均未变。再 ino_build → 0 error/0 warning（看 build_errors/build_warnings 也要 0）。
- ino_download(mode='auto') 走 mode=try（在线修改），本轮 32.0s、boot_application=true、state=run；下载后在线读回 state50/<背番号A>/88/rev11/switch11/iActiveNo88/count6 **没丢**（与上次 v19b 的 try 经验一致）。下载/写 POU 后 .project SHA 会变（v19b 249D1D25…→v20 AB8F3F7E…，1,179,576 B）——记录新 hash，不拿旧 hash 判坏。
- v20 改后首次读 state 正常；修改的前后差异用 `ino_read_project` 逐 POU 比 implementation/declaration 更可靠。备份目录 `_test\uxfix_20261221\backup_v19b_before_uxfix\`（15 文件）。


## 2026-12-21 16:20 追加：ino-mcp 0.6.1 把四条护栏写进入口层（INV-97…100）

> 2026-12-21 16:15–16:18 实机（AC703 <PLC_IP>，v21 主工程；只读 + 默认 shadow build，未下载）：restart_mcp.ps1 后 server 0.6.1，connect 后 state=run；`PLC_PRG.iRcpState` 读 `INT#50`；`stable:true` 两次 samples 都 `INT#50`；monitor（1s，1 帧 1102ms）warnings 有旧慢警告 + 新首帧警告；`ino_build` 0 error / 0 warning 31.2s → build_gate_state.json 记录 ok / mode compile / size 1181090；重连后 iRcpState 仍 50。离线 `test_guardrails_0_6_1.py` 7 组 PASS、`selftest.py` 23 工具 PASS。

- **INV-97 写入默认 copy**：`ino_write_pou` / `ino_set_tasks` 省略 mode → **copy**（`wrote_in_place:false`、`mode:"copy"`，`project` 是新副本路径）；要改原件必须显式 `mode:"in_place"`（有 .~u 锁会拒）。旧「默认 in_place」作废。
- **INV-98 写在线变量默认 write，force 显式且回包 warning**：`ino_write_variable` 省略 `write_mode` → `write`（非强制）。显式 `write_mode:"force"` 成功后顶层 `warnings` 提示 FORCE 盖住程序写回、unforce 不恢复原值。只有真要冻结才用 force。
- **INV-99 读值护栏：stable 双读 + monitor 首帧 warning**：`ino_read_variable(..., stable:true)` 隔 ~0.5 s 连读两次 → 顶层 `stable`（两次一致才 true）/`attempts:2`/`samples`（两次）；不一致带 warning。`ino_monitor_variables` 的 `data.warnings` 追加「逐变量顺序读不是原子快照，第 1 帧可能跨过渡期」并置 `first_frame_may_be_transitional:true`。默认 read 仍单读（要用才传 stable:true）。
- **INV-100 ino_download build gate + post_check**：先查 `server/build_gate_state.json`（normcase abspath 键）：最近一次 `ino_build` 须 ok、mode=compile（check_only 不算）、工程 mtime_ns/size 未变，否则 `ok:false / build_gate:"blocked"`；通过 → `passed`；成功下载后自动回读 status 给 `post_check`（ok=true 当且仅当 state=run），非 run 写 warnings。绕过传 `skip_build_gate:true`。记录只由 `ino_build` 写；`ino_connect` 在线时不能 build（先 disconnect，本来如此）。

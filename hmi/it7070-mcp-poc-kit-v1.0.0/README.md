# IT7070 MCP PoC 交接说明（给公司电脑上的 AI）

> 交接日期：2026-12-15。配套压缩包：`it7070-mcp-poc-kit-v1.0.0.zip`。
> **2026-12-21 本地护栏补丁**：见同目录 `GUARDRAILS_20261221.md` —— itp_hmiproj_append 默认 auto_fix（tag_id/i18n_1·3/R8 画布偏移）、itp_hmiproj_info tag_query 子串回退、ITP_PROJECT_OPEN 全路径守卫、新增 itp_hmiproj_symbol_sync 工具（tools/list=32）。
> 本文件可直接阅读，不依赖原聊天记录。文中所有相对路径都以**解压后的工具包根目录 <KIT_ROOT>** 为起点（zip 解压后得到 `it7070-mcp-poc-kit-v1.0.0/`）。

## 0. 你的任务，以及成功口径

用户要把已验证的 **汇川 IT7070 触摸屏 AI 组态最小 PoC** 拿到公司电脑复现。请先读本说明和包内的 `START_HERE_FOR_AI.md`，再按第 2–3 节检查环境、复跑并如实回报。

- **在家里电脑已实测**：Windows + InoTouchPad **V1R8C01SPC0Beta**（exe 产品版本 1.8.1.0-5）+ **IT7070E**（800×480、非旋转），用开源 itpeasy 0.7.9 的 stdio MCP 生成了 1 页原生可编辑控件，经 R8 坐标适配后在 InoTouchPad 自带 HMISimulator 中显示，自动化点击使内部 Int16/Bit 变量发生读写并回到预期状态。
- **公司电脑尚未验证**。公司电脑的版本、路径、系统状态都可能不同。**不要因为家里成功就宣称公司电脑通过**；也不要为了追求同版本而擅自升级/降级软件。
- 这个 PoC **不需要物理触摸屏，不需要真实 PLC，不需要联网、账号、付费或向任何人发送数据**。它验证到 PC 模拟器 + 内部软元件为止，不等于已下载真机或已与 PLC 通讯。

## 1. 家里电脑已实测的结果（参考基线）

| 项目 | 实测值 |
|---|---|
| 组态软件 | InoTouchPad V1R8C01SPC0Beta，安装登记与 MCP detected_version 一致；InoTouchPad.exe=1.8.1.0-5 |
| 目标型号 | 在新建工程对话框选 IT7000 分类 → IT7070E；画布 800×480，旋转 0°，device_type=2 |
| MCP 引擎 | itpeasy 0.7.9 的本地护栏版（0.7.9+guardrails.20261221，MIT，见 GUARDRAILS_20261221.md）；stdio JSON-RPC，protocolVersion 2025-06-18，tools/list=32 个工具（2026-12-21 本地护栏新增 itp_hmiproj_symbol_sync） |
| 设计输入 | `artifacts/poc-spec.json`：dsl_version=1.0，1 个屏、18 个 authored 控件、3 个事件、2 个标签（Demo_Setpoint Int16=42；Demo_Run Bit=true） |
| 生成结果 | `itp_hmiproj_rebuild` 返回 screens_created=1，widgets_created=18，events_created=3 |
| 编译 | `itp_hmiproj_verify` 的 compile.status=compiled，约 4.3 秒；obj/runtime.bin 等产物齐全（不同硬件耗时会不同） |
| 模拟器 | status=passed，reacted_count=4；HMISimulator 窗口画面 1044×788，屏区 800×480 |
| 重复性 | 在全新目录用 `run_poc.py --tag repro1` 从头再做，成功；关键截图 SHA-256 与首份一致 |

### 点击前后实际读数（不是只看工具返回）

| 步骤（画布坐标） | 期望/实际读数 |
|---|---|
| 初始 | Demo_Setpoint = 42，Demo_Run = ON |
| 点「写入 123」(138,336) | 数字变 123，ON |
| 点「复位 42」(304,336) | 数字回 42，ON |
| 点「切换 Demo_Run」(532,336) | 数字 42，状态 OFF |
| 再点一次 (532,336) | 数字 42，状态回 ON |

参考截图在 `reference/evidence/`：`01_initial_42_ON.png`、`02_after_write123_123_ON.png`、`03_after_reset_42_ON.png`、`04_after_toggle_OFF.png`、`05_after_toggle_again_ON.png`。包内 `reference/known_good_hashes.json` 有 9 张过程截图与 initial.png 的完整 SHA-256 清单。第一次运行`check_result.py` 时会核对这次新产出的 PNG 是否与家里参考**逐字节一致**。

> 说明：在 InoTouchPad 的**编辑设计态**里，输入框可能显示 00000、指示灯为 OFF，这是绑定变量控件的设计占位；只有 F5/HMISimulator 才是运行初值。不要拿设计态截图误判失败。

## 2. 先做环境门禁（不要跳过）

把 zip 解压到公司电脑允许写入的新目录，例如 `D:/work/it7070-mcp-poc/`；解压后进入 `it7070-mcp-poc-kit-v1.0.0/`。原 zip 保持不改。

### 2.1 找 Python（3.11+）

优先用当前 DSH 自带的运行时 Python（家里用的是 DSH 的 `dependencies/python/python.exe`，3.12.14；公司路径可能不同），不要下载安装新 Python，也不要往系统 Python 里装包。可用 PowerShell 找：
`Get-Command python -ErrorAction SilentlyContinue`，或向用户/DSH 运行时目录询问。后续把该可执行文件的真实路径记作 `<PYTHON_EXE>`。

### 2.2 只在本工具包内创建 venv 并离线安装 wheel

在 PowerShell 里（工作目录为 <KIT_ROOT>）：
```powershell
.\scripts\bootstrap.ps1 -PythonExe '<PYTHON_EXE>'
```
脚本用 `python -m venv <KIT_ROOT>/.venv`，再用包内 wheel 离线安装：`pip install --no-index --no-deps --force-reinstall dist/itpeasy-0.7.9+guardrails.20261221-py3-none-any.whl`。它只写 <KIT_ROOT> 内，不改系统 Python/InoTouchPad/DSH 配置。若 PowerShell 脚本被执行策略阻止，可由用户批准后运行，或手工执行等价两条命令：
```powershell
& '<PYTHON_EXE>' -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\dist\itpeasy-0.7.9+guardrails.20261221-py3-none-any.whl
```

### 2.3 预检：版本、型号目录、venv 都匹配才继续

```powershell
.\.venv\Scripts\python.exe .\scripts\check_environment.py
```
最后一行为 `RESULT: READY_FOR_POC` 才继续。脚本报告：Windows、Python≥3.11、wheel SHA、venv 内 itpeasy、InoTouchPad 路径/版本、设备目录是否有 `<DeviceTypeName>IT7070E</DeviceTypeName>`。

- 必须看到 InoTouchPad 版本 = **V1R8C01SPC0Beta** 且设备目录含 **IT7070E**。若是别的版本：**停下**，把实际版本/路径/输出回报给用户；不要升级、降级、破解或把这套补丁盲用到其它版本。
- 若 InoTouchPad 装在非默认位置导致找不到：先确认其真实 exe 路径，再传给 `check_environment.py --itp-exe 'C:/实际路径/InoTouchPad.exe'`。默认安装是 `%LOCALAPPDATA%/Inovance Control/InoTouchPad/InoTouchPad.exe`。
- itpeasy doctor 对这个版本可能会显示 `profile_status: unsupported`，detected_version 却是 V1R8C01SPC0Beta。这在**这次 PoC 里是正常的、预期的**（上游 0.7.9 只把 V1R7C03SPC2 列为已知 profile；R8 只是 static_assessed）。家里实测离线路经仍可 rebuild/verify，不要因此直接放弃；但也别把此结果外推到其它版本。
- `check_environment.py` 会把 doctor 输出保存在 `logs/check-environment-doctor.*.txt`，便于你看完整字段。预检失败时以实际字段为准，别猜。

## 3. 实际复跑（推荐顺序）

### 3.1 一键最小闭环

选一个**从未使用过的 ASCII 标签**，例如 company1（脚本会拒绝已存在的输出目录和 verify 目录；重跑请换新 tag）：

```powershell
.\.venv\Scripts\python.exe .\scripts\run_poc.py --tag company1
.\.venv\Scripts\python.exe .\scripts\check_result.py --tag company1
```

`run_poc.py` 约 10–20 秒（不同机器可能更久），依次执行：

1. 启动 `<KIT_ROOT>/.venv/Scripts/python.exe -m itpeasy mcp` 的 stdio MCP 会话，initialize、tools/list（应 32），调用 `itp_hmiproj_rebuild`。输入是包内 `artifacts/poc-spec.json` 与完整基线 `artifacts/IT7070_PoC.baseline/IT7070_PoC.hmiproj`；输出新建到 `work/IT7070_PoC_company1/`。要求 widgets=18、events=3；不是则报错退出。
2. 运行 `scripts/patch_positions.py <新项目.hmiproj> 800 480`：只对**这个新副本** ScreenId=1 的 19 行 `Screen.Data` 里的 `pos` 加 (+800,+480)，其它不改；重新加密并原子替换临时文件，保留 `.preposfix.bak`。这是 R8 适配的关键。
3. MCP `itp_hmiproj_verify(project_dir=<新项目目录>, auto_compile=true, force_compile=true, run_simulator=true, output_dir=<KIT_ROOT>/artifacts/verify-company1, settle_seconds=5, steps=9步...)`：用隐藏桌面启动 InoTouchPad F5 编译，再启动 HMISimulator 做初始抓图→点击「写入123」→抓图→点击「复位42」→抓图→点击「切换Demo_Run」→抓图→再点一次→抓图。
4. 写 `artifacts/repro-company1-summary.json` 和 `logs/ops-company1-*.json`、截图目录 `artifacts/verify-company1/step_01..09*.png`。成功退出码 0。

`check_result.py` 会核对：rebuild=18/3/1、patch 行数记录为 19；compile=compiled、simulator_status=passed、reacted_count=4，并将 **新生成的全部 PNG** 与 `reference/known_good_hashes.json` 逐个比较。只有打印 `RESULT: KNOWN_GOOD_EVIDENCE_CONFIRMED` 才算证据层通过。

### 3.2 必须自己看图确认（强验收）

就算两个脚本都 exit 0，也请用 read_image 查看新目录的截图并读出实际文字/数值：
`artifacts/verify-company1/step_01_initial.png`（42 / ON）、`step_03_after_write_123.png`（123 / ON）、`step_05_after_reset_42.png`（42 / ON）、`step_07_after_toggle_run.png`（42 / OFF）、`step_09_after_toggle_run_again.png`（42 / ON）。画面应为两卡片蓝白界面：左设定值数字+「写入 123」「复位 42」；右状态灯+「切换 Demo_Run」。

- **哈希不一致 / 任一阶段失败**：不要报成功。保存实际 stderr、日志和截图，指出失败阶段和原始错误文本；看是新图变化还是环境不匹配。不要修改参考哈希来“让它过”。
- 若工具返回 passed 但画面空白：这正是 known trap。看第 5 节，不要只信 status。 
- 如果只拿到一部分截图/看不到图像：向用户说明证据不完整，并请求能查看图片的模型/环境；不要声称看过。

### 3.3 可选：直接看 MCP 工具清单 / 运行 doctor

```powershell
.\.venv\Scripts\python.exe .\scripts\mcp_probe.py
```
会经 stdio 做 initialize、tools/list，把工具 schema 写到 `artifacts/mcp-tools.json`，并通过 MCP 调 `itp_doctor` 把响应写到 `artifacts/mcp-doctor-response.txt`。这只证明 MCP 协议可通话，不等同画面成功。

bootstrap 后已生成 `mcp-config.local.json`（仅一个通用 stdio 启动配置：command=<本机实际存在的 .venv python 绝对路径>；args=["-m","itpeasy","mcp"]；env.ITP_DATA_DIR=<kit>/itpeasy-data）。**它不会自动注册进 DSH 或修改任何配置**；只有用户明确要求接入时再按其 harness 的 MCP 管理方式处理。直接交互 MCP 的通用小工具是 `scripts/mcp_ops.py <tag> <ops.json>`（例子可参考 `scripts/mcp_probe.py` / `scripts/run_poc.py` 的实现）。

## 4. 输入/输出是什么

- `artifacts/poc-spec.json`：可移植的**统一画面模型**（IT7070 AI-HMI 最小验证）。不是截图、也不是厂商私有工程；它是 itpeasy DSL 1.0 的 ProjectSpec。含 18 个 authored 控件：3 个底色矩形、若干 text、1 number_field（Demo_Setpoint）、1 bit_indicator（Demo_Run）、3 个 button；3 个事件分别为 set_value 123、set_value 42、invert_bit。
- `artifacts/IT7070_PoC.baseline/`：家里用 InoTouchPad 新建的 **IT7070E 800×480** 空白基线完整目录，含加密 SQLite 的 IT7070_PoC.hmiproj、.bak、.bak_copy、alarmtable.db、runtime.ini、images/default_logo.png/fonts。脚本把它作为 rebuild 的 base_project。**不要改这个基线**；每次 run_poc 都从它生成新副本。
- `dist/itpeasy-0.7.9+guardrails.20261221-py3-none-any.whl`：上游 itpeasy 0.7.9（MIT）+ 本地补丁后的离线安装包；上游原件保留在 `dist/upstream/itpeasy-0.7.9-py3-none-any.whl` 供对比。差异见 `patches/itpeasy-0.7.9-guardrails.20261221.diff`，行为说明见 `GUARDRAILS_20261221.md`。
- `itpeasy-data/cache/...exe`：上游 itpeasy 在本机生成的 32 位 sqlite 桥接缓存（15KB 量级）。脚本用 ITP_DATA_DIR 把缓存固定到本包 so 不写 %LOCALAPPDATA% 的 itpeasy 数据目录。若它在公司机器不兼容/缺失，查看 itpeasy 报错，不要手动拷系统 DLL/改安装目录；可先尝试用空的 ITP_DATA_DIR 调用 doctor 让 itpeasy 重建缓存。
- `reference/home_run_summary.json`、`reference/known_good_hashes.json`、`reference/evidence/*.png`：家里已验证运行的摘要、哈希和 5 张关键状态截图。只是历史证据，不是公司 PC 的实测。
- 运行时生成：`.venv/`（仅本包内，不打包进 zip）、`mcp-config.local.json`、`logs/`、`work/`、`artifacts/verify-<tag>/`。原 zip 里不含 .venv（因为 venv 写死了本机路径）。
- `SHA256SUMS.txt`：本包核心文件的 SHA-256（解压后自行核对）。`SOURCES.md`：上游来源和许可证。

## 5. 关键坑位（下次别重新踩）

1. **不要只看 `itp_hmiproj_verify` 的 status=passed**。它的 capture 步骤不判断画面非空，第一次无适配的工程编译通过但模拟器只显示浅蓝背景，status 仍是 passed、ok=true；延长等待 10s 仍空白。必须读图/哈希验证。
2. **R8 的坐标约定**：itpeasy 0.7.9 导出/生成用局部坐标（如 bg_header pos=(24,20)），但这台 R8 Beta 压缩/显示期望页面偏移后的坐标；InoTouchPad F5 会把旧官方样例的 pos 也归一化 +800,+480（对照官方 sample 实测）。所以原始生成虽然 hmiproj 结构/完整性 OK、控件真实存在，在编辑器里都挤在画布上方，模拟器里落在画布外看不到。我们先在副本 raw `Screen.Data` 给 pos 加 (+800,+480)（19行），F5 后 `sceneBoundingRect` 与 pos 对齐，画面正常。**不要直接把 spec 的 x/y 全加偏移再 rebuild**：itpeasy 内部二次校验会用默认 1024×768，出现 `OUT_OF_CANVAS ... 1024.0x768.0` 只创建 7 个控件并跳过事件。正确顺序是先 rebuild，再对副本 hmiproj 跑 patch_positions（run_poc 已封装）。
3. **source 模式会 zero widgets**：`itp_hmiproj_rebuild(source_project=baseline, spec=...)` 因为 baseline 无 provenance 旧控件，返回 ok=true 但 widgets_created=0/events=0。不要用这种返回当成功。本包用 base_project=基线 + 无 source_project 的 from-spec 路。
4. **版本门禁**：itpeasy doctor 对本机 R8 报 unsupported（known ['V1R7C03SPC2']），文档称 R8 仅 static_assessed / 默认未知拦截；本次离线路由实测 rebuild/verify 可用、没有改安装目录/没注册/没授权绕过。但这个“可用”只在刚才那台机和该版本；它不是厂商支持承诺。未知版本不保证复现。
5. **编辑器设计态占位**：见第1节末尾。判断运行值看模拟器截图。
6. **不要在主工程/原目录上试**：run_poc 拒绝已有 out_dir；必须保留 baseline 作原始输入。不要在 ITP 中打开与公司验证目标同名同路径的生成工程再让隐藏编译同时写它（本次公司工程是不同路径，家里可见 ITP 还开着旧项目也成功；更稳的是关掉同路径工程）。
7. **许可/合规**：itpeasy 对 `.hmiproj` 的直读写据其 README 自述是逆向/非官方授权接口，可能触及 Inovance EULA；仅在公司批准的隔离试验数据上用，处理真实工程前先让用户/合规确认。本包不含 InoTouchPad 安装包、没有绕过许可证。所有生成/编译只写 <KIT_ROOT> 内副本。

## 6. 明确未验证（不要补脑为通过）

- 任何物理 IT7070S/T/E-INT/4G/EH 等真机下载、上电、触控、字体、启动时间、长期稳定；这里只在 PC 上跑了 InoTouchPad 自带 HMISimulator。
- 真实 PLC/InovanceUD 驱动、真实变量地址、通讯/DL 类型、报警确认、断电保持、权限；Demo_Setpoint Word LW0 / Demo_Run Bit LB0 是 ITP 给内部软元件分配，无外部连接。
- 其它 IT7070 后缀、其它分辨率/旋转/DPI、其它软件/语言/Windows 版本。只选并测了 IT7070E 800×480 非旋转这一组。
- itpeasy 其它控件、复杂矢量/模板、多画面、弹窗、报警、配方、趋势、脚本、数据库、Web HMI、桌面剪贴板桥、UIAccess 等全部没验。
- 公司电脑上是否第一次运行会弹 UAC/许可/欢迎页、策略限制等未知；若 itpeasy 的隐藏桌面自动化被拦截，记录实际错误并回报，不要盲重试或修改系统安全设置。
- 产品化封装（权限白名单、回滚、审计、并发锁）未完成；当前是把已验证步骤串起来的 PoC 脚本 + 现成 itpeasy MCP server。

## 7. 下一步建议（按价值排序，不是本轮已做）

1. 在**目标物理 IT7070 真屏**用同一个工程做一次下载/触摸/重启 smoke test，再估计是否需要调整字体/启动/网络。
2. 接真实 PLC 前先用软件内部变量完成验收；之后先接 1 个 Word 和 1 个 Bit 只读/按钮切换，确认真实地址表/轮询周期/掉线重连；别一开始就整机权限。
3. 若要把这变成日常 MCP，保留 itpeasy 为 MCP server，外层自定义高层工具：`read_project_info` / `upsert_screen(spec, 仅写新副本)` / R8 位置适配 / `compile_and_simulate` / 截图断言 / 回读。不要直接把 32 个低层工具任意暴露给模型改生产工程。
4. 若公司升级 ITP 或换型号，重新做版本/坐标/控件回归；不要假定 +800/+480 仍成立。

## 8. 原始来源与证据索引

- itpeasy 仓库 https://github.com/zhiliaooo/itpeasy ，release v0.7.9；上游 wheel SHA-256=be4dfb07bf2512552e83774a93d767c04f5bd26743a7c530e4436ccaff7ef327、本地护栏 wheel SHA-256=a93a62dc34901c8b8814c748d0d3b85a40134b5d638623959c63913b8bcbdf14；MIT 许可证副本 third_party/itpeasy-LICENSE.txt。上游文档 docs/COMPATIBILITY.md 和 docs/STATUS.md 对 R8 的标记见第5节。
- 汇川官方 IT7070E 产品页 https://www.inovance.com/global/content/details_816_556334.html 与 IT7000 系列页 https://www.inovance.com/portal/product/details?productId=948 （只看过公开页面/帮助；本包未再分发安装程序或官方文档）。
- 家里实测完整证据：`reference/home_run_summary.json`（含每步 diff_ratio、reacted、9 张截图哈希）；`reference/evidence/` 中 5 张关键截图。原始家里工程输出曾在 <HMI_WORKSPACE>/it7070-poc/work/IT7070_PoC_repro（公司电脑不需要也不应假设这个路径存在）。

## 9. 给公司电脑上的 AI：如何向用户回报

- 预检不过：一句话说明卡在哪（例如 InoTouchPad 未安装/版本是 X，不是已验证的 V1R8C01SPC0Beta；或设备目录无 IT7070E），附实际命令输出，请用户决定，不擅自安装/降级。
- 预检过且 run+check+看图：说明“公司电脑本次实测：MCP 32工具…编译 compiled…模拟器读数 42/ON→123/ON→42/ON→OFF→ON，截图在…；哈希校验通过”。仍保留边界“仅 PC模拟器/内部变量，真机和 PLC 未验”。
- 任何步骤失败：贴原错误文本、退出码、最后日志路径和已拿到的截图；明确“未通过/部分通过”，不要用推测补齐。先不要修改代码或参考哈希来掩盖失败。

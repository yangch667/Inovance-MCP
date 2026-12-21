# SOURCES — 来源、许可与修改说明

核对日期：2026-12-15（Asia/Shanghai）。本文件说明 `it7070-mcp-poc-kit-v1.0.0` 中哪些来自上游、哪些是本 PoC 新增、哪些为本机生成。没有捆绑 InoTouchPad 安装程序、官方 CHM/PDF，也没有改 InoTouchPad 安装目录。

## 1. 第三方核心：itpeasy 0.7.9 + 本地补丁（MIT）

- 项目：https://github.com/zhiliaooo/itpeasy
- 固定版本：v0.7.9，发布于 2026-12-12（GitHub release 页面/API 当时的公开信息）。
- 上游原件：`dist/upstream/itpeasy-0.7.9-py3-none-any.whl`（811,059 字节），来自该仓库 v0.7.9 的 release asset，文件本身未修改。上游 wheel SHA-256：`be4dfb07bf2512552e83774a93d767c04f5bd26743a7c530e4436ccaff7ef327`。
- 本仓库实际使用：`dist/itpeasy-0.7.9+guardrails.20261221-py3-none-any.whl`（810,782 字节），SHA-256：`a93a62dc34901c8b8814c748d0d3b85a40134b5d638623959c63913b8bcbdf14`。
  它基于上游 wheel 修改了 10 个文件并新增 1 个文件 `itpeasy/app/symbol_sync.py`，版本号为 `0.7.9+guardrails.20261221`；差异全文见 `patches/itpeasy-0.7.9-guardrails.20261221.diff`，行为说明见 `GUARDRAILS_20261221.md`。包含 2026-12-15 的 R8 适配补丁与 2026-12-21 的护栏。
- 许可证：MIT；Copyright (c) 2026 itpeasy contributors。完整原文 `third_party/itpeasy-LICENSE.txt`，也保留在 wheel 的 dist-info 内。
- 上游描述：AI-first MCP server / skill / 离线 .hmiproj backend / Windows Desktop Bridge for Inovance InoTouchPad。上游要求 Python ≥3.11，核心纯标准库。
- 本包**有修改** itpeasy 源码（见上）；not affiliated/endorsed by upstream or Inovance。升级上游版本时须重做回归，本地补丁不是上游承诺。

### 上游文档里与本 PoC 相关的已知声明（截至 2026-12-15，了解其限制）

- README 与 docs/COMPATIBILITY.md 把 V1R7C03SPC2 列为精确已验证 profile；V1R8C01SPC0Beta 只做 static_assessed、未注册 profile、默认拦截；V1R7C03* 有 family_fallback。
- README/COMPATIBILITY 说设备型号模板库只实测标定 IT7150E (DeviceType=10) 与 AP70X (=13)；其他型号需注册/提供模板。
- docs/STATUS.md 自述 V1R8 未做真机；报告/复杂控件的边界、HiddenDesktop 受高完整性窗口影响；作者自测测试数仅为作者声明，本包没有复跑。
- README 自述 .hmiproj 直读写非汇川官方授权/支持接口，可能触及 EULA；建议只操作副本/备份，评估合规。本次是小范围隔离 PoC。
- 以上为上游公开文档的陈述，不是汇川官方背书。实际 R8/IT7070E 可用链路由本包附录证据证明，且只在家里那台电脑上。

## 2. 本 PoC 原创新增的内容（非 itpeasy 上游）

- `START_HERE_FOR_AI.md` / `README.md`：独立交接说明（两份相同），另在工作区根有一份 `IT7070-MCP-交接说明.md`。
- `scripts/run_poc.py`、`patch_positions.py`、`inspect_positions.py`、`mcp_ops.py`、`mcp_probe.py`：基于 itpeasy 已公开的公开 API 写的编排/探测/读取脚本；`run_poc` 串起 rebuild→坐标补丁→编译/模拟器验证→哈希记录。改编自本次 PoC 会话的代码，无第三方再分发。
- `scripts/bootstrap.ps1`、`check_environment.py`、`check_result.py`：安装到本包 .venv、环境预检、严格记录/PNG 哈希核对。由本次 PoC 原创。
- `artifacts/poc-spec.json`：本次手写的 itpeasy DSL 1.0 ProjectSpec（18 个 authored 控件、3 events、2 tags 的内部变量 Demo 示例）；不是官方示例，不含真实客户/公司数据。其 .provenance 文件带本机路径，未打包。
- `artifacts/IT7070_PoC.baseline/`：在家里电脑用官方 InoTouchPad V1R8C01SPC0Beta 的界面新建的 **IT7070E 800×480 空白工程完整副本**（未含个人业务数据），包括私有 .hmiproj 格式文件、alarmtable.db、runtime.ini、images 等。厂商格式/工具版权归汇川；仅作本 PoC 输入，是否可再分发请按公司政策和汇川条款确认。
- `reference/evidence/*.png` 与 `reference/home_run_summary.json`、`known_good_hashes.json`：家里电脑 2026-12-15 实测产生的截图与摘要/哈希（摘要内主机路径已替换为占位）。不是官方样例。
- `itpeasy-data/cache/sqlite_bridge_x86_d5a4fb41fb1b3023.exe`：itpeasy 首次 doctor 在 itpeasy 数据目录生成的 32 位 SQLite 桥接缓存（15,360 字节，SHA-256=252b7c0dc3fa8ccdd0f4d5091ac58482ca3dee53cb310556117b3e7a85e2614e），本次复制到包内固定 ITP_DATA_DIR。如目标机不适用可由 itpeasy 另行重建。
- `SHA256SUMS.txt`：打包前本工具包核心原文件的 SHA-256 清单，格式为“hex  相对路径”（UTF-8）。它是完整性辅助，不替代来源/安全评估。

## 3. 公有产品页面（只引用链接/事实，未搬运内容）

- 汇川 IT7070E 官方产品页：https://www.inovance.com/global/content/details_816_556334.html
- 汇川 IT7000 系列页：https://www.inovance.com/portal/product/details?productId=948
- 汇川公开的 InoTouchPad 帮助/下载页面（未打包官方文件）：见上系列页。

## 4. 支持本次实测结论的本地证据与日志

- 设计输入：`artifacts/poc-spec.json`。
- 预检、MCP initialize/tools/list、rebuild、verify 的实际原始响应：运行后在 `logs/` 下；家里原始文件仍留在 <HMI_WORKSPACE>\it7070-poc\logs，不要求公司电脑有。
- 可审计的结果摘要：`reference/home_run_summary.json`；已知好哈希：`reference/known_good_hashes.json`。
- 安全说明：zip 不含任何 API key、密码、session、账号资料；MCP 只通过 stdio 本机运行，不需要互联网络。脚本不会上传任何文件。

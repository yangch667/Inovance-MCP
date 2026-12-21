# itpeasy MCP 入口层护栏（2026-12-21）

> 打包说明（2026-12-21）：`dist/itpeasy-0.7.9+guardrails.20261221-py3-none-any.whl` 已把 `.venv/Lib/site-packages/itpeasy` 中验证过的补丁打进 wheel；`dist/upstream/` 保留上游 0.7.9 原始 wheel；差异见 `patches/itpeasy-0.7.9-guardrails.20261221.diff`。本文中出现的 `.venv` 是开发机路径。

本轮把触摸屏侧的 4 个手工避坑点写进 itpeasy MCP 的工具行为。只改 kit 的 .venv/Lib/site-packages/itpeasy + kit 文档；未重装 itpeasy、未升级、未下载 F7、未改<示例客户> HMI 真工程（测试全在临时 out_dir）。

## 改动

1. **itp_hmiproj_append：auto_fix 默认 true**
   - 新参数 auto_fix (bool，默认 true) / page_offset ([dx,dy] 可选，覆盖自动检测；[0,0] 不偏移但保留 tag/i18n 修复)。auto_fix=false = 旧行为。
   - tag_id：复用 rebuild 的 apply_spec_tag_bindings —— widget.tag → tagId、visibility.tag → viTagId、语义动作 params.tag → params.tag_id；短名按无歧义末段别名解析。
   - i18n：只为新增 widget 的 ScreenScene 行 / 新 ScreenList 行补 i18n_1、i18n_3（用 i18n_2）；**不要填满这个工程的 32 个 i18n 列**。
   - 画布偏移：项目里非负 pos 的 widget ≥60%（至少 5 个）越过 canvas 时，判为 InoTouchPad R8 的 +canvas 页偏移，只给返回的 widget_ids 的 pos 加 +800/+480；旧行不碰、已 ≥dx 的新行不二次加。
   - 回包新增 auto_fix: {enabled, page_offset, offset_applied, tag_bindings_resolved, i18n_blank_remaining, i18n_filled_columns, canvas}。
   - 代码：backend/file/append.py (_apply_append_autofix 等) + app/file_ops.append_hmiproj_spec + mcp_server/server.py 的 schema/handler。
2. **itp_hmiproj_info 的 tag_query 0 命中回退子串**：summarize_tags 先按原 match_tag_names（全名/末段），无命中再大小写不敏感子串；返回新增 query_fallback="substring"。实测 GVL_HMI 旧 0→matched69（tags_count94）。正常末段 xUseScanner matched1 无 fallback。
3. **ITP_PROJECT_OPEN 全路径守卫**：itp_preflight.check_itp_open 与 runtime/controller 的 find_project_windows（含按文件名回退）→ 已有 find_exact_project_windows（resolved path + samefile）。同名不同目录不再误报；真正被打开的同路径仍硬拦。
4. **新 MCP 工具 itp_hmiproj_symbol_sync（只读，tools/list 31→32）**：从 scripts/check_symbol_sync.py 移植到 itpeasy/app/symbol_sync.py。比对 DevXml/*.xml ↔ 外部 PLC symbol XML（缺省 LabelTagSetting.TargetPath），看 AC800TagsAccess 标签 Address 是否有 symbol 节点；返回 problems/warnings、missing_symbols、missing_in_devxml、devxml_matches_export_hash、changed_symbols（devxml vs export 逐符号）等。
5. 文档：触摸屏_避坑手册 TSC-148…151；kit README/START_HERE_FOR_AI 的 31→32；itp-hmi-designer SKILL.md 的 auto_fix 用法行；artifacts/mcp-tools.json 重生成 32 工具。

## 实测（2026-12-21 16:35–16:43，HMI 只读源目录 + 临时 out_dir）

- 基础：当前 HMI 11 屏、94 Tags、235 个有 pos 的 widget 里 232 个 offset-like → 自动检测 offset=[800,480]。
- screen append（3 widgets，含 short tag、visibility short tag、set_bit 事件无 tag_id）：ok / audit passed；auto_fix={offset_applied:3, tag_bindings_resolved:3, i18n_blank_remaining:0, page_offset:[800,480]}；旧 237 行 SHA0 变化；新 widget pos 800/480、810/484、870/532；i18n_1/3 全部有字；viTagId=1000072；事件 Args=(Application.GVL_HMI.xReacceptBtn#1000059%1)。
- number_field 短名 iVerifyResult：tagId 1000029 正确（20,60→820,540）。
- action=widgets：新 text pos 12,34→812,514，旧行 0 变。
- auto_fix=false：pos 仍 10,4、i18n_1/3 仍空、无 auto_fix 字段 = 旧行为。
- 窗口守卫假窗口单测：exact(原工程)=0，旧 name-only(原工程)=1；写原工程不硬拦；写真的开着 copy 仍 ITP_PROJECT_OPEN；ack true 放行。
- MCP stdio（scripts/mcp_probe.McpSession）：tools/list=32；append schema default auto_fix=true；itp_hmiproj_info(tag_query=GVL_HMI) matched69/fallback substring；itp_hmiproj_symbol_sync 可调；MCP 调 append auto_fix offset_applied1。
- 测试脚本：<PROJECT_ROOT>\_work_hmi_mcp_guardrails_20261221\test_autofix_screen.py / test_autofix_more.py / test_autofix_number.py / test_window_guard.py / test_mcp_stdio.py；输出 JSON 在同目录（autofix_screen_result.json 等）。

## ⚠ 当前 HMI 的 symbol sync 实况（工具如实报告，未改）

- ok=false；missing_symbols=[]；devxml_symbol_count=75；export symbols=75。
- 唯一 changed_symbols: Application.GVL.aaa — devxml access=Read，export access=ReadWrite；其余全同。
- 原因：15:04 用户改了 PLC 符号配置（GVL.aaa 去掉 symbol=read），HMI DevXml\1.xml 仍是旧导出（16975 B vs PLC export 16980 B）。
- 建议：在 InoTouchPad 里按流程重新导入/同步 PLC 符号 XML 后再 F5；这不是本轮自动修的（会要用户操作）。

## 备份 / 回滚

- 改前备份：<KIT_ROOT>\backup\itpeasy_mcp_guardrails_20261221\（原文件 + manifest.json 原 sha256）。
- 回滚：把 backup 里对应文件覆盖回 .venv/Lib/site-packages/itpeasy 同相对路径即可（本轮未改 dist-info / 版本号）。

## 注意 / 未做

- offset 检测是启发式（≥60% 且 ≥5 个非负 pos 越 canvas）；对普通工程不会触发；万一误触可 auto_fix=false 或 page_offset=[0,0]。
- 未改 itpeasy 主版本的其余工具/接口；未动旧的 scripts/check_symbol_sync.py（仍可用；新 MCP 工具用包内副本）。
- 未测 InoTouchPad F5/模拟器（本轮改动都是 DB/工具层，append 的 row audit 已跑）；后续要真实 HMI 流程时按原流程验证。
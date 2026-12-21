# InoProShop MCP 服务器

把 InoProShop（V1.9.1.6 / CODESYS 3.5.11.51）的「读工程 / 改 POU / 编译 / 搭框架」封装成 MCP 工具，
**用户的 IDE 可以一直开着**——普通工程操作都在副本上做，或另起一个独立实例；在线调试在常驻实例里直接打开目标工程。


> **公开仓库版注记**：本文件保留 0.6.1 的原详细说明。文中 `<INO_MCP_ROOT>` 请替换为 `plc/ino-mcp` 的绝对路径；`runtime/`（自包含 Python）、`doctor.ps1`、`restore_bridge.ps1`、`args_*.json` 样例、日志等开发机专用内容未随公开仓库收录。请用本机 Python 3.11+ 运行 `server/ino_mcp.py`（只用标准库）。

## 工具

| 工具 | 作用 | 典型耗时 |
|---|---|---|
| `ino_read_project` | 读工程树 + 每个 POU 的声明与实现原文（在副本上读） | ~30s |
| `ino_write_pou` | 改或新建 POU/GVL/DUT/接口，写完回读校验；0.6.1 起默认 `mode=copy`（改副本，原件不动） | ~30s |
| `ino_build` | 编译，返回消息与错误/警告数（默认在副本上编）；`build.errors>0` 时顶层 `ok=false` | ~45s |
| `ino_scaffold` | 从模板克隆新工程：改名 → 写对象 → 编译；编译有错时顶层 `ok=false` | ~50s |
| `ino_netcfg` | 建 EtherCAT 主站/从站（支持 `parent` 挂 IO 模块）、伺服轴改名、回读；可先装 `device_files`、顺手设任务周期 | ~35s |
| `ino_frame` | 按配置表 xlsx 生成新工程：模板包对象 + 设备树/网络 + 任务 + 编译；编译有错时顶层 `ok=false` | 100s+（32 从站） |
| `ino_template` | 只把程序模板包写进已有工程（不动设备树、不碰轴参数）；编译有错时顶层 `ok=false` | 20~60s |
| `ino_form` | 生成「新工程·框架配置表」xlsx（v2：程序模板包、07 父设备列） | 即时 |
| `ino_devices` | 查设备仓库型号 → type/id/version（可 `refresh`） | 1~2s |
| `ino_export_native` | 导出对象 native XML（LD/FBD/CFC 的实现只能这样读） | ~30s |
| `ino_native_ladder` | 把 LD/FBD 的 `.native` 渲染成每线圈一行的文字梯形图（带元素计数自检；只读） | 即时 / 自动导出约 50s |
| `ino_install_device` | 设备描述装进设备仓库（只吃 CODESYS `device.xml`，ESI 装不了）/ 查在不在 | ~15s |
| `ino_set_tasks` | 改任务周期/优先级（`t#2ms`、`t#20ms`），重开保持；0.6.1 起默认 `mode=copy` | ~25s |
| `ino_bus_order` | UIA 读 IDE 设备树的总线顺序，可与 `expected` 比对（IDE 要开着该工程） | ~3s |
| `ino_list_templates` | 列出模板库（名称/型号/路径/是否存在） | 即时 |
| `ino_open_project` | 用 IDE 打开工程（给人看），可 wait_seconds 后自动关 | 30~40s |
| `ino_connect` | 在线连接：connect / disconnect / status；登录态保存在常驻 IDE 里 | 连接 15~25s |
| `ino_download` | 登录并下载：auto / online_change / full；成功后尝试 create_boot_application；0.6.1 起要先过 build gate，附 post_check | 20~60s |
| `ino_read_variable` | 读在线变量（路径 `GVL_Name.var`，不加 `Application.`）；`stable=true` 双读给 stable/samples | 即时 |
| `ino_write_variable` | 写在线变量；0.6.1 起默认 `write_mode='write'`（非强制 `write_prepared_values`，PLC 可自行写回）；显式 `force` 会回 warning | 即时 |
| `ino_monitor_variables` | 按节拍采样一组变量，返回 samples（阻塞，duration 上限 60s）；另返回 frame_ms/actual_interval_ms/avg_frame_ms/max_frame_ms/warnings（含首帧可能过渡的提示） | 按 duration |
| `ino_eval` | 逃生口：在常驻 IDE 主线程执行任意 IronPython 2.7 代码 | 即时 |
| `ino_ide` | 常驻会话管理：status / launch / shutdown / restart / clean | 即时 |

> **0.6.1（2026-12-21）固化护栏**：`ino_write_pou` / `ino_set_tasks` 默认 `mode=copy`；`ino_write_variable` 默认 `write_mode='write'`（显式 force 回包 warning）；`ino_read_variable(stable=true)` 双读给 `stable/samples`、`ino_monitor_variables` 的 warnings 带首帧过渡提示；`ino_download` 过 build gate（先 `ino_build` compile 成功且工程 mtime/size 未变；`skip_build_gate=true` 可显式跳过）并附 `post_check`（state==run）。测试：`test_guardrails_0_6_1.py`（假 run_job 7 组）+ `selftest.py`。

**0.2.0 起默认常驻一个 InoProShop**（`config.json` 的 `mode: persistent`）：第一条作业时后台拉起
`InoProShop.exe --profile=... --runscript=<会话目录>\watcher.py`，watcher 起线程后立刻返回；
之后每个作业只是往 `commands/<id>.json` 写一条命令，主线程跑完把结果写回 `results/<id>.json`。
同一会话里第二次作业是**温的**（读 3~5 s、编译 20 s 级，见避坑手册 INV-63）。

会话目录 `%TEMP%\ino-mcp-persistent\s-<时间>-<uuid6>\`；MCP 重启会按
「pid 存活 + profile 相同 + `lib_stamp`（watcher.py/runner_lib.py 的 sha1[:12]）相同 + `__ping__` 通」接管旧会话，
不会叠第二个 IDE。起不来或命令超时 → 杀会话；**普通工程作业自动退回 headless**（每作业一个 `--runscript=runner.py` 实例，和 0.1.x 一样），**online/eval 不回退**（登录态只能在常驻进程里，返回 `fallback_disabled=true`）。

> 改了 `watcher.py` / `runner_lib.py`：下一次作业 `ensure()` 发现 `lib_stamp` 变了会**先杀旧会话再起新的**（0.3.0 起），不用手动重启；
> 改 `ino_mcp.py` / `persist_engine.py` 仍要跑 `restart_mcp.ps1`（它们只在 MCP 进程启动时 import）。

`config.json` 新增键：`mode`（persistent/headless）、`ready_timeout_sec`（默认 180）、`command_timeout_sec`（默认 = `timeout_sec` = 600）、`fallback_headless`（默认 true）、`persist_root`（空 = `%TEMP%\ino-mcp-persistent`）、`allow_eval`（默认 true；false 时 `ino_eval` 直接拒绝）。

全局互斥锁 `_jobs\_busy.lock` 保证同一时刻只有一个作业。

> `ino_open_project` 必须走文件关联（`os.startfile`）。直接 `InoProShop.exe <路径>` 只会开一个空窗口，不加载工程。
> `ino_bus_order` 是例外：不起实例，只读当前开着的 IDE 窗口（按标题定位）。
> 改了 `ino_mcp.py` 之后，当前 DSH 会话的工具表不会自动变（`initialize` 时定死）→ 跑 `ino-mcp\restart_mcp.ps1`（杀进程 → 桥 1 秒拉起新的），不用重开 DSH。

## 在线调试与 eval（0.4.0）

在线工具**只能在常驻会话里用**：登录态、`online application` 和打开的工程句柄都在 watcher 进程里；
headless 每次新建 IDE，无法保持在线状态，所以 `online` / `eval` 在常驻引擎失败时**不会**回退 headless，
而是返回 `next_step` 让你先 `ino_ide(action='launch')`。

```jsonc
// ino_connect
{ "action": "connect", "project": "D:\\path\\xxx.project", "ip": "<PLC_IP>" }
{ "action": "status" }
{ "action": "disconnect", "project": "D:\\path\\xxx.project" }

// ino_download
{ "project": "...", "mode": "auto" }          // auto=Try 失败再 Force；full=Force；online_change=Never

// ino_read_variable / ino_write_variable
{ "project": "...", "path": "GVL_Main.xRun" }
{ "project": "...", "path": "GVL_Main.iCount", "value": 12, "unforce": false }
// 非强制写入（模拟 IDE 的「写入值」；程序可在后续周期写回按钮位，验证自复位必须用这个）
{ "project": "...", "path": "GVL_HMI.xTeachCancelBtn", "value": true, "write_mode": "write" }

// ino_monitor_variables
{ "project": "...", "variables": ["GVL_Main.xRun", "GVL_Main.iCount"],
  "duration_ms": 5000, "interval_ms": 100, "max_samples": 500 }
```

行为要点：

- `connect` 会打开工程并 `login(Try)`；`disconnect` 注销并关闭工程句柄；`status` 可随时查。
  重复调用 `connect` 不会重复打开工程；连接期间做普通读写/编译会报错，要求先 disconnect。
- 需要实物时传 `ip`：先 `set_gateway_and_address`，再扫描网关解析节点地址；没有网关/IP 时
  `login` 会报 `网关配置不正确`（本机无硬件实测），模拟器请先在 IDE 里开仿真。
- `read` 路径用 `GVL_Name.var` / `PRG_Name.var`；`Application.` 前缀会自动剥掉重试。
  STRING/WSTRING 的 `value`/`raw` 保留 CODESYS 原始单引号字面量（如 `'abc'`）；去壳文本看 `value_text`，`quoted` 标出原值是否带引号。
  `stable=true` 隔 0.5 s 连读两次，顶层 `stable`（一致才 true）/`attempts=2`/`samples`；默认仍单读。`monitor` 的 `data.warnings` 会带第 1 帧可能过渡的提示。
- `write` 在 InoProShop 上没有直接写 API：优先 `set_prepared_value` + `force_prepared_values`，
  **写进去的值是 FORCE 状态**，直到 `set_unforce_value`（`unforce:true`）或重启 runtime。
  实机 `set_unforce_value` 不生效；需要真正非强制时传 `write_mode='write'`（`set_prepared_value` + `write_prepared_values`，
  2026-12-15 <示例项目>实测无强制残留，适合验证由 PLC 程序自行复位的按钮位）。0.6.1 起默认就是 `write_mode='write'`；显式 `force` 的回包顶层 `warnings` 会提示 FORCE 盖程序写回、unforce 不恢复原值。
- `monitor` 在 IDE 主线程里循环读，**会阻塞 IDE**；`duration_ms` 上限 60000，建议实机先用 3~5s。
  单个变量失败写 `<error: ...>`，连续 5 帧全失败提前结束。
  当前单帧读耗时若大于 `interval_ms`，实际周期会被拉长：结果带 `actual_interval_ms`、`avg_frame_ms`、`max_frame_ms`、
  每帧 `frame_ms` 与 `warnings`。短脉冲不要靠 monitor/read_variable 抓，必须在 PLC 做边沿计数。
- `ino_download` 0.6.1 起先查 `server/build_gate_state.json`：同工程（normcase abspath）须最近一次 `ino_build` ok、compile（`check_only` 不算）、且工程 mtime_ns/size 未变；否则 `ok:false, build_gate:"blocked"`。通过后 `build_gate:"passed"`，成功后自动 `post_check`（回读 status；ok=true 当且仅当 state=run），非 run 会写 warnings。确要绕过传 `skip_build_gate=true`（`build_gate:"skipped"`）。gate 只由 `ino_build` 记录；`ino_connect` 后不能 build，先 disconnect。
- `eval` 会在常驻 IDE 的主线程执行任意 IronPython 2.7；可以 `import scriptengine as se`、访问 `ONLINE`，
  也会真的改内存里的工程。**不要执行 `se.system.exit()`**；需要落盘时自己 `prj.save()`。
  轴参数 / PDO 组仍按 INV-56 由用户本人在 IDE 设置，不要用 eval 回写。

## 参数速查

```jsonc
// ino_read_project
{ "project": "D:\\path\\xxx.project" }

// ino_list_templates  —— 无参数

// ino_open_project
{ "project": "D:\\path\\xxx.project", "wait_seconds": 0 }

// ino_write_pou
{
  "project": "D:\\path\\xxx.project",
  "mode": "copy",                           // 默认 copy；改原件要显式 "in_place"
  "pous": [
    { "name": "FB_Blink", "kind": "pou", "pou_type": "FunctionBlock",
      "declaration": "FUNCTION_BLOCK FB_Blink\n...",
      "implementation": "..." },
    { "name": "GVL_Data", "kind": "gvl", "declaration": "VAR_GLOBAL ... END_VAR" },
    { "name": "ST_Result", "kind": "dut", "dut_type": "Structure",
      "declaration": "TYPE ST_Result :\nSTRUCT ... END_STRUCT\nEND_TYPE" }
  ]
}

// ino_build
{ "project": "...", "rebuild": true }       // 默认 true（全量）。false = 增量，会漏
```

### ⚠️ `ino_build` 的「0 错误」只覆盖被编译到的代码

这个 IDE 从**任务调用图**出发编译：**没人调用的 POU 不做类型检查**，
`build` / `rebuild` / `generate_code` 一律返回 0 错误（2026-11-11 实测，见避坑手册 §14.5）。

所以：

- `ino_build` 默认走 `rebuild`，并返回 **`unchecked`**：静态找出的「没被任何任务/其他对象引用」的 POU 名单；
- `unchecked` 非空 ⇒ 那部分**没被验证**。它是启发式，接口/数组间接调用的 POU 会误报；
- **新写的 POU 必须先被调用**（哪怕临时在 `PLC_PRG` 里加一句 `POUxxx();`），这样那次编译才真的看过它。

```json
// ino_build 返回片段
{ "ok": true, "build_ok": true, "build_errors": 0, "build_warnings": 1,
  "data": { "errors": 0, "warnings": 1, "mode": "rebuild",
            "unchecked": ["POU104_Estop"], "messages": ["..."] } }
// 若 errors>0 或 errors=null：MCP 返回 ok=false、build_ok=false，error 里带错误数与消息预览；
// data.build 原样保留（frame/scaffold/template 的嵌套 build 同样会被提到顶层）。
```

```jsonc
// ino_scaffold
{ "name": "MCP_Frame_20261111", "dir": "<INO_MCP_ROOT>\\out",
  "template": "ac702-st",                    // 模板名，或直接给 .project 全路径
  "pous": [ ...同上... ], "build": true }

// ino_template —— 只写程序，不动设备树
{ "project": "D:\\path\\xxx.project", "package": "program-v1",
  "stations": [{ "no": 1, "name": "EM01_Selector" }], "mode": "copy" }

// ino_netcfg —— 给耦合器挂 IO 模块
{ "project": "...",
  "slaves": [{ "name": "GL20_4DA", "type": 68,
               "id": "100000_10F41040_Analog Out_GL20-4DA", "version": "0",
               "parent": "GL20_RTU_ECT" }] }
```

## 模板库

`config.json` 的 `templates` 段（**进程每次调用都重读，加模板不用重启**）：

| 名称 | 型号 | 设备标识（type / id / version） | 说明 |
|---|---|---|---|
| `ac702-st` | AC702 | 4102 / 10f4 0817 / 3.5.11.51 | 最小可编译 ST 工程 |
| `mcp-frame` | AC702 | 同上 | 带 GVL+FB+DUT 的框架样例 |
| `ac703-st` | AC703 | 4102 / 10f4 0818 / 3.5.11.51 | 最小可编译 ST 工程 |
| `am521-st` | AM521 | 4102 / 10f4 0051 / 3.5.11.50 | 最小可编译 ST 工程（AM521-0808TN） |

```json
"ac703-st": { "path": "<INO_MCP_ROOT>\\templates\\AC703\\AC703.project",
              "plc": "AC703", "language": "ST", "task": "MainTask 4ms",
              "device_id": "4102 / 10f4 0818 / 3.5.11.51", "note": "..." }
```

`default_template` = **`ac703-st`**（2026-11-11 起；AC702 只是历史底稿，不再当默认）。
生成器的底稿是 `templates\_base\base.project`（一份中性的最小工程，不依赖任何用户工程）。

### 程序模板包（`program-v1`）

`..\templates\program-v1\` 是「程序固定模板 v1」的对象包：`manifest.json`（对象清单/建到哪个目录/任务成员/每工位模板）
＋ `objects.json`（29 个基础对象的声明与实现）。

- `ino_template`：把包里的对象写进**已有工程**，按 `stations` 每工位展开 `GVL_EMxx` + `EMxx_<名字>`；
  只写 IEC 程序，不碰设备树/轴参数。
- `ino_frame` 的 `package` 参数（缺省 `program-v1`，可被表单 `01_工程信息` 的「程序模板包」覆盖）：
  一次完成「复制模板 → 设备树/网络 → 模板包对象 → 任务 → 编译」。填「无」退回旧框架骨架。
- 工位名建议 `EM%02d_<英文名>`（与 `ino_frame` 自动拼的一致）。
- **同一真实任务只应用一条规格**：manifest 里的 `ETHERCAT` 任务在没建主站的工程里会回退到 `MainTask`，
  与 `MainTask` 自己的规格合并（`replace` 取或），否则后一条 `added=[]`、程序会悬空。

表单 v2 的三处变化：`01_工程信息` 多一行「程序模板包」；`03_轴表` 缩成 7 列（**轴参数不填表**，在 IDE 里设）；
`07_ECT网络节点` 8 列，末两列「父设备(模块用)」「备注」——耦合器下必须至少挂一个模块，否则编译报
「从站设备后至少得挂一个模块」。

> 改了 `runner_lib.py` 后要重启常驻会话才会生效：`ino_ide` 的 `restart`（或 `PERSIST.shutdown()` → `ensure()`）。

### 新增一个型号（不用点 GUI）

型号三元组在设备仓库目录里就能看到：
`...\CODESYS\Repository\Devices\<type>\<id>\<version>\device.xml`

1. 在 `new_template_job.json`（开发机示例，未随仓库发布） 的 `jobs` 里加一条（`name/type/id/version`）；
2. 跑一次：

   ```powershell
   $exe = "C:\Inovance Control\InoProShop\CODESYS\Common\InoProShop.exe"
   Start-Process $exe -ArgumentList '--profile="InoProShop(V1.9.1.6)"',
       '--runscript="<INO_MCP_ROOT>\server\new_template.py"'
   Get-Content <INO_MCP_ROOT>\server\new_template_result.json
   ```

3. 它会「复制底稿 → `device_repository.create_device_identification()` → 根设备 `update()` → 存盘 → 重开复核 id」，结果里 `ok: true` 就说明落盘了；
4. 把新模板写进 `config.json`（`plc`/`device_id`/`note`），`ino_list_templates` 立刻能看到。

`kind` 支持：`pou`（Program/FunctionBlock/Function）、`gvl`、`dut`、`interface`、`method`。
**建 GVL/DUT 必须显式给 `kind`**：漏了会按默认 `pou` 建成 PROGRAM，全局量全部不存在。

## 编译与「挂任务」（最容易踩的坑）

IDE 里「检查」和「编译」是两个功能，脚本层对应两个 API：

| IDE 按钮 | API | 行为 |
|---|---|---|
| 检查 | `app.build()` | 只做代码典型化，快 |
| 编译 | `app.generate_code()` | 真生成代码，报错最全 |

**两者都只处理从任务可达的代码**：没挂进任务的 POU 连语法错误都不报。
`ino_build` 默认走「编译」，并返回 `unchecked`（没被引用的 POU）；**`unchecked` 非空时直接 `ok:false`**。

要让新 POU 真被检查：

- IDE 里：MainTask → 右键「添加 POU」；
- MCP 里：`ino_scaffold` / `ino_write_pou` 传 `"attach": ["POU104_Estop"]`
  （`ino_scaffold` 默认会自动挂上本次写入的所有 Program）。

确认无误要放行：`ino_build` / `ino_scaffold` 传 `"allow_unchecked": true`。

## 返回

统一 JSON，`ok` 为布尔值；失败时带 `error`。`ino_build` 的返回示例：

```json
{ "ok": true,
  "data": { "mode": "compile(generate_code)", "errors": 0, "warnings": 1, "seconds": 9.2,
            "unchecked": [],
            "messages": ["------ 开始构建应用程序 X.Application -------",
                         "代码典型化 ...",
                         "生成代码...",
                         "构建完成--0错误,1警告：准备下载!"] } }
```

## 目录

```text
server/
  ino_mcp.py            MCP stdio 服务器（CPython 3）
  persist_engine.py     常驻会话引擎：launch/adopt/文件 IPC/超时（CPython 3）
  watcher.py            常驻端：扫命令、execute_on_primary_thread、写结果（IronPython 2.7，纯 ASCII）
  runner_lib.py         所有 op 实现（IronPython 2.7）
  runner.py             headless 通道的薄壳：读 job.json → runner_lib.execute() → 写 result.json
  config.json           exe / profile / 超时 / 模板库（每次调用重读）
  new_template.py       按型号生成模板工程（IronPython，跑在 IDE 里）
  new_template_job.json 型号清单（name/type/id/version）
  new_template.log/.result.json  生成日志与复核结果
  test_client.py        冒烟测试（不需要 MCP 客户端）
  args_*.json           测试用参数

..\templates\<MODEL>\<MODEL>.project   生成的模板工程
```

## 接入 DSH

已写入 `~/.dsh/profiles/desktop/cordis.patch.yml`（**`name` 不能省**，否则整行被静默丢弃）：

```yaml
- insert:
    - id: inoproshop-mcp-bridge
      name: "@deepseek-ai/dsh-mcp-client"
      disabled: false
      config:
        serverName: inoproshop
        transport: stdio
        command: '<INO_MCP_ROOT>\runtime\python\python.exe'
        args: ['<INO_MCP_ROOT>\server\ino_mcp.py']
        toolCallTimeoutMs: 300000
        failOnStartupError: false
        reconnect: { enabled: true, initialDelayMs: 500, maxDelayMs: 30000, maxAttempts: 10 }
```

改完**存盘即热加载**：约 1 秒后工具出现，不用重启 DSH。
要强制重启桥进程（例如改了 `ino_mcp.py`），把这一行临时改成 `disabled: true` 存盘、等 5 秒、再改回 `false`。

## 自包含运行时 / DSH 升级安全（2026-11-11）

问题：DSH 升级可能重置 `~/.dsh`（profile、runtimes），以前解释器就指在 `~/.dsh` 里，一升级全断。

现在：

- 解释器**自带**：`..\runtime\python\python.exe`（3.12.14 精简拷贝，34 MB / 587 文件，只含标准库 + DLLs，剔除 `site-packages`）；
  `ino_mcp.py` 只用标准库，所以这份足够，且**不再依赖 `.dsh`**；
- 桥注册行备份在 `..\backup\bridge-row.yml`；
- `..\restore_bridge.ps1`：profile 被重置后一条命令补回桥行（先备份、校验 `command` 存在、`-Force` 整段重写）；
- `..\doctor.ps1`：五步体检（python / 服务器与配置 / 模板 / 桥行 / 协议自检），退出码 0=可控。

升级后的标准动作：

```powershell
powershell -ExecutionPolicy Bypass -File <INO_MCP_ROOT>\doctor.ps1
powershell -ExecutionPolicy Bypass -File <INO_MCP_ROOT>\restore_bridge.ps1   # doctor 报桥行 FAIL 时
```

> 重建 `runtime\python` 的办法（万一被删）：从 `<USER_HOME>\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python`
> 拷 `python.exe`、`python3.dll`、`python312.dll`、`vcruntime140*.dll`、`DLLs\`、`Lib\`（排除 `site-packages`、`__pycache__`、`ensurepip`、`idlelib`、`venv`、`tkinter`）。

## 自测

```powershell
$py = "<INO_MCP_ROOT>\runtime\python\python.exe"
& $py <INO_MCP_ROOT>\server\test_client.py ino_scaffold <INO_MCP_ROOT>\server\args_scaffold2.json
& $py <INO_MCP_ROOT>\server\selftest.py     # 握手 + 23 工具 + 模板
& $py <INO_MCP_ROOT>\server\test_guardrails_0_6_1.py  # 0.6.1 护栏离线单测（假 run_job）
```

## 限制（2026-11-11）

- 0.2.0 起常驻一个 IDE：首个作业冷启动 15~35 s，之后温作业读 3~5 s、编译 20~60 s；`mode: headless` 时仍是每工具一个实例（2026-11-11 的 30~50 s）。批量操作仍应合并进一次 `ino_write_pou`。
- 编译消息只有文本（`不能将类型 'UDINT' 转换为类型'INT'`），**没有行号/对象名**，定位要靠上下文。
- `ino_write_pou` 在 `mode=in_place` 且工程被 IDE 打开时会直接报错（`存在 .~u 锁`），改用 `mode=copy`。
- 模板决定了 PLC 型号与任务配置——换型号用 `new_template.py` 生成新模板（见「模板库」），不要手工搭；`projects.create()` 只能建空工程，没有设备。
- 不能改 LD/CFC 的声明（会卡死），只支持文本语言对象。
- **设备描述只能装 CODESYS `<DeviceDescription>`（device.xml）**：ESI（`<EtherCATInfo>`）的转换器只挂在 IDE「工具 → 设备存储库 → 安装」里，脚本侧没有（2026-11-12 实测：78 个 `system.factories` 里没有转换器；`import_device` 报 `Node 'DeviceDescription' not found`）。
- **`eth.device_parameters` 不要碰**：`dir()` 都不返回，IDE 直接卡死只能杀进程（2026-11-12 复现）→ EtherCAT 主站的「网络名称」仍只能 GUI 填。
- `textual_declaration` / `textual_implementation` 返回的是 `ScriptTextDocument`，正文取 **`.text`**；直接转字符串只会得到类型名。

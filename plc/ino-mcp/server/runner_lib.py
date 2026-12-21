# -*- coding: utf-8 -*-
"""IronPython 2.7 —— ino-mcp 的作业实现（常驻 watcher 与一次性 runner 共用）。

两条通道都调本模块，保证语义一致：
  * 一次性（headless）：runner.py 读 job.json → execute/OPS → result.json → system.exit()
  * 常驻（persistent）：watcher.py 起后台线程，从命令目录取作业 → 同一个 execute()

ScriptEngine 注入的全局名（projects/system/DutType/PouType/device_repository）
不会自动出现在被 import 的模块里，必须先 bind(globals()) 绑定。
"""
import io
import json
import os
import re
import shutil
import time
import traceback

import scriptengine as se

HERE = os.path.dirname(os.path.abspath(__file__))
WORK_DIR = HERE
JOB_PATH = os.path.join(HERE, "job.json")
RESULT_PATH = os.path.join(HERE, "result.json")
LOG_PATH = os.path.join(HERE, "runner.log")

STATE = {"messages": []}

# ---------------------------------------------------------------- bind

_INJECTED = (u"projects", u"system", u"DutType", u"PouType", u"device_repository")

projects = None
system = None
DutType = None
PouType = None
device_repository = None


def bind(namespace=None):
    """把注入的全局名绑到本模块：优先调用方 globals，退回 scriptengine 模块属性。"""
    g = globals()
    ns = namespace or {}
    missing = []
    for name in _INJECTED:
        val = ns.get(name)
        if val is None:
            val = getattr(se, name, None)
        if val is not None:
            g[name] = val
        if g.get(name) is None:
            missing.append(name)
    return missing


def set_paths(work_dir):
    """日志/结果落哪个目录（一次性 runner 用作业目录；watcher 用会话目录）。"""
    global WORK_DIR, JOB_PATH, RESULT_PATH, LOG_PATH
    WORK_DIR = work_dir
    JOB_PATH = os.path.join(work_dir, "job.json")
    RESULT_PATH = os.path.join(work_dir, "result.json")
    LOG_PATH = os.path.join(work_dir, "runner.log")


def log(msg):
    try:
        f = io.open(LOG_PATH, "a", encoding="utf-8")
        try:
            f.write(u"%s %s\n" % (time.strftime(u"%H:%M:%S"), msg))
        finally:
            f.close()
    except Exception:
        pass


def last_exc():
    return traceback.format_exc().splitlines()[-1]


def load_job():
    f = io.open(JOB_PATH, "r", encoding="utf-8")
    try:
        return json.loads(f.read())
    finally:
        f.close()


def save_result(payload):
    f = io.open(RESULT_PATH, "w", encoding="utf-8")
    try:
        f.write(unicode(json.dumps(payload, ensure_ascii=False, indent=2)))
    finally:
        f.close()

# ---------------------------------------------------------------- helpers


def find_all(prj, name):
    try:
        hits = prj.find(name, True)
        return list(hits)
    except Exception:
        return []


def pick_pou(prj, name):
    """按名字找 POU；优先挑有 textual_implementation 的那个。"""
    cands = find_all(prj, name)
    fallback = None
    for c in cands:
        try:
            impl = c.textual_implementation
            if impl is not None:
                return c
        except Exception:
            pass
        try:
            if c.textual_declaration is not None:
                fallback = c
        except Exception:
            pass
    return fallback


def get_app(prj):
    cands = find_all(prj, u"Application")
    for c in cands:
        try:
            if c.is_application:
                return c
        except Exception:
            pass
    return cands[0] if cands else None


def node_info(obj, depth):
    info = {u"depth": depth}
    try:
        info[u"name"] = obj.get_name()
    except Exception:
        info[u"name"] = u"?"
    try:
        info[u"guid"] = u"%s" % obj.guid
    except Exception:
        pass
    for flag in (u"is_device", u"is_application", u"is_task_configuration", u"is_task", u"is_folder"):
        try:
            info[flag] = bool(getattr(obj, flag))
        except Exception:
            pass
    # POU 类型（有的话）
    try:
        info[u"pou_type"] = u"%s" % obj.pou_type
    except Exception:
        pass
    return info


def collect(prj, with_source):
    nodes = []
    pous = []

    def walk(obj, depth):
        info = node_info(obj, depth)
        if with_source:
            decl = impl = None
            try:
                if obj.textual_declaration is not None:
                    decl = obj.textual_declaration.text
            except Exception:
                decl = None
            try:
                if obj.textual_implementation is not None:
                    impl = obj.textual_implementation.text
            except Exception:
                impl = None
            if decl is not None or impl is not None:
                info[u"has_decl"] = decl is not None
                info[u"has_impl"] = impl is not None
                pous.append({
                    u"name": info.get(u"name"),
                    u"guid": info.get(u"guid"),
                    u"declaration": decl,
                    u"implementation": impl,
                })
        nodes.append(info)
        try:
            kids = obj.get_children(False)
        except Exception:
            kids = []
        for k in kids:
            walk(k, depth + 1)

    try:
        roots = prj.get_children(False)
    except Exception:
        roots = []
    for r in roots:
        walk(r, 0)
    return nodes, pous


BUILD_GUIDS = (
    u"97f48d64-a2a3-4856-b640-75c046e37ea9",  # Build
    u"220493a1-f49b-4416-9a3f-a545db707cbe",  # Additional code checks
    u"217bc73e-759b-4a3c-bfa1-991c938a6541",  # Precompile
)


def _guid(text):
    try:
        from System import Guid
        return Guid(text)
    except Exception:
        return text


def _cat_key(cat):
    try:
        return (u"%s" % cat).strip().lower()
    except Exception:
        return u""


def read_messages():
    """返回 (messages, categories_enumerated, categories_with_messages)。

    get_messages 必须传 category Guid；**不传 guid 恒返回 0 条**。V1.9.0.1/V1.9.1.6
    在第一次 build 之前 get_message_categories(True) 往往只枚举出 Script messages /
    Precompile，**没有 Build 类别** —— 此时只读枚举结果，编译错误会被直接瞒报成 0
    （参考实现 codesys-mcp-persistent 踩过同一个坑：288 条错误报 0）。所以这里无条件
    把 Build / Additional code checks / Precompile 三条 GUID 并进来，按消息文本去重。
    """
    out = []
    seen = {}
    try:
        cats = list(system.get_message_categories(True))
    except Exception:
        log(u"get_message_categories !! %s" % last_exc())
        cats = []
    keys = [_cat_key(c) for c in cats]
    buckets = list(cats)
    for text in BUILD_GUIDS:
        if text in keys:
            continue
        buckets.append(_guid(text))
        keys.append(text)
    used = 0
    for bucket in buckets:
        try:
            msgs = system.get_messages(bucket)
        except Exception:
            msgs = []
        got = False
        if msgs:
            for m in msgs:
                line = u"%s" % m
                if line in seen:
                    continue
                seen[line] = True
                out.append(line)
                got = True
        if got:
            used += 1
    return out, len(cats), used


ERR_RE = re.compile(u"(\\d+)\\s*错误")
WARN_RE = re.compile(u"(\\d+)\\s*警告")


def parse_counts(messages):
    """解析错误/警告计数：优先「构建完成--N错误,M警告」这类汇总行（Build 类别）。"""
    errors = warnings = None
    for line in reversed(messages):
        if u"构建完成" in line or u"BUILD RESULT" in line:
            m = ERR_RE.search(line)
            w = WARN_RE.search(line)
            if m or w:
                if m:
                    errors = int(m.group(1))
                if w:
                    warnings = int(w.group(1))
                return errors, warnings
    for line in messages:
        m = ERR_RE.search(line)
        if m:
            errors = int(m.group(1))
        m = WARN_RE.search(line)
        if m:
            warnings = int(m.group(1))
    return errors, warnings



# ---------------------------------------------------------------- ops


def op_read(prj, job):
    nodes, pous = collect(prj, True)
    log(u"read nodes=%d pous=%d" % (len(nodes), len(pous)))
    return {u"children": nodes, u"pous": pous}


def create_object(container, item):
    """按 kind 建对象：pou / gvl / dut / interface / method。"""
    name = item[u"name"]
    kind = (item.get(u"kind") or u"pou").lower()
    if kind == u"gvl":
        return container.create_gvl(name)
    if kind == u"dut":
        return container.create_dut(name, getattr(DutType, item.get(u"dut_type", u"Structure")))
    if kind == u"interface":
        return container.create_interface(name, item.get(u"extends", u""))
    if kind == u"method":
        return container.create_method(name, item.get(u"return_type", u""))
    return container.create_pou(name, getattr(PouType, item.get(u"pou_type", u"Program")))


def op_write(prj, job):
    app = get_app(prj)
    container = app if app is not None else prj
    done = []
    warns = []
    for item in job.get(u"pous", []):
        name = item[u"name"]
        target = pick_pou(prj, name)
        created = False
        if target is None:
            created = True
            log(u"create %s kind=%s on %r" % (name, item.get(u"kind", u"pou"), container is app))
            target = create_object(container, item)
            log(u"created: %r" % (target is not None))
        if u"declaration" in item and item[u"declaration"] is not None:
            td = target.textual_declaration
            td.replace(0, td.length, item[u"declaration"])
        if u"implementation" in item and item[u"implementation"] is not None:
            ti = target.textual_implementation
            ti.replace(0, ti.length, item[u"implementation"])
        # SP11 不支持 /* */ 块注释（IEC 第三版特性）：会被当代码解析，一段 banner 炸十几条错
        for field in (u"declaration", u"implementation"):
            body = item.get(field)
            if body and u"/*" in body:
                warns.append({u"pou": name, u"field": field,
                              u"warning": u"含 /* */ 块注释：InoProShop(SP11) 不支持，"
                                          u"会被当代码解析并报错；请改成 (* *) 或 //"})
        # 回读校验
        back_decl = None
        back_impl = None
        try:
            back_decl = target.textual_declaration.text
        except Exception:
            pass
        try:
            back_impl = target.textual_implementation.text
        except Exception:
            pass
        ok_decl = (item.get(u"declaration") is None) or (back_decl == item[u"declaration"])
        ok_impl = (item.get(u"implementation") is None) or (back_impl == item[u"implementation"])
        done.append({
            u"name": name,
            u"created": created,
            u"decl_ok": ok_decl,
            u"impl_ok": ok_impl,
            u"decl_len": len(back_decl or u""),
            u"impl_len": len(back_impl or u""),
        })
    # 挂任务（可选）：没挂进任务的 POU，「检查/编译」都不会检查它
    attach = job.get(u"attach")
    if attach:
        done_attach = attach_to_task(prj, attach)
        log(u"attach -> %r" % (done_attach,))
    else:
        done_attach = None

    prj.save()
    log(u"write saved")
    return {u"pous": done, u"attach": done_attach, u"warnings": warns}


def _safe_text(obj, attr):
    try:
        return getattr(obj, attr).text or u""
    except Exception:
        return u""


def unchecked_pous(prj):
    """列出「没有任何任务/其他 POU 引用」的 POU。

    这个 IDE 的编译是**从任务调用图出发**的：没人调用的 POU 压根不参与编译，
    语法/类型错误全被吞掉（2026-11-11 实测：把 `IF THEN` 写进没有调用者的 POU，
    build/rebuild/generate_code 全是 0 错误；一旦从 PLC_PRG 调用它，立刻报 2 错误）。
    所以 errors==0 不等于「全工程干净」，这里把漏检的 POU 显式列出来。
    """
    objs = []

    def walk(node):
        try:
            kids = node.get_children(False)
        except Exception:
            return
        for c in kids:
            objs.append(c)
            walk(c)

    walk(prj)

    roots = set()
    for o in objs:
        try:
            if o.is_task:
                for c in o.get_children(False):
                    roots.add(c.get_name())
        except Exception:
            pass

    texts = {}
    for o in objs:
        try:
            n = o.get_name()
        except Exception:
            continue
        impl = _safe_text(o, u"textual_implementation")
        decl = _safe_text(o, u"textual_declaration")
        if not (impl.strip() or decl.strip()):
            continue
        texts[n] = texts.get(n, u"") + decl + u"\n" + impl

    impl_names = set()
    for o in objs:
        try:
            if _safe_text(o, u"textual_implementation").strip():
                impl_names.add(o.get_name())
        except Exception:
            pass

    out = []
    for n in sorted(impl_names):
        if n in roots:
            continue
        pat = re.compile(u"\\b" + re.escape(n) + u"\\b")
        hit = False
        for m, other in texts.items():
            if m == n:
                continue
            if pat.search(other):
                hit = True
                break
        if not hit:
            out.append(n)
    return out


def find_task(prj):
    """返回第一个任务对象（MainTask 之类）。"""
    queue = [prj]
    while queue:
        n = queue.pop(0)
        try:
            kids = n.get_children(False)
        except Exception:
            continue
        for c in kids:
            try:
                if c.is_task:
                    return c
            except Exception:
                pass
            queue.append(c)
    return None


def all_tasks(prj):
    """所有任务对象（MainTask / ETHERCAT / EIP 任务…）。"""
    out = []
    queue = [prj]
    while queue:
        n = queue.pop(0)
        try:
            kids = n.get_children(False)
        except Exception:
            continue
        for c in kids:
            try:
                if c.is_task:
                    out.append(c)
            except Exception:
                pass
            queue.append(c)
    return out


def apply_tasks(prj, specs):
    """设置任务周期/优先级。

    specs: [{name, interval, priority}]，interval 用 IEC 时间字面量（'t#2ms'），
    也可以给裸数字（'4000' = 4000 µs，这是 IDE 自己的存法）。
    2026-11-12 实测：脚本赋值 + save + 重开保持不变。
    """
    res = {u"set": [], u"missing": [], u"bad": []}
    by_name = {}
    for t in all_tasks(prj):
        try:
            by_name[u"%s" % t.get_name()] = t
        except Exception:
            pass
    for spec in specs or []:
        name = spec.get(u"name")
        t = by_name.get(name)
        if t is None:
            res[u"missing"].append(name)
            continue
        changed = {}
        for k in (u"interval", u"priority"):
            v = spec.get(k)
            if v is None or v == u"":
                continue
            try:
                setattr(t, k, u"%s" % v)
                changed[k] = u"%s" % v
            except Exception:
                res[u"bad"].append({u"name": name, u"attr": k, u"error": u"%s" % last_exc()})
        if changed:
            res[u"set"].append({u"name": name, u"changed": changed})
    res[u"tasks"] = []
    for t in all_tasks(prj):
        try:
            res[u"tasks"].append({u"name": u"%s" % t.get_name(),
                                  u"interval": u"%s" % getattr(t, u"interval", u""),
                                  u"priority": u"%s" % getattr(t, u"priority", u"")})
        except Exception:
            pass
    return res


def attach_to_task(prj, names):
    """把 POU 挂到任务里（= 在 IDE 的 MainTask 下添加 POU 调用）。

    这一步是必须的：这个 IDE 的「检查」和「编译」都只处理**从任务可达**的代码，
    没挂进任务的 POU 连语法错误都不会报（2026-11-11 实测）。
    """
    task = find_task(prj)
    if task is None:
        return {u"task": None, u"added": [], u"error": u"no task found"}
    try:
        col = task.pous
        have = set()
        for c in task.get_children(False):
            try:
                have.add(c.get_name())
            except Exception:
                pass
        added = []
        for n in names:
            if not n or n in have:
                continue
            try:
                col.add(n, u"")
                added.append(n)
            except Exception:
                log(u"attach %s !! %s" % (n, last_exc()))
        return {u"task": task.get_name(), u"added": added, u"present": sorted(have)}
    except Exception:
        return {u"task": None, u"added": [], u"error": last_exc()}


def op_build(prj, job):
    app = get_app(prj)
    if app is None:
        raise Exception(u"Application not found")
    t0 = time.time()
    # mode:
    #   compile（默认，= IDE 的「编译」按钮）→ generate_code()，会真生成代码，报错最全
    #   check（= IDE 的「检查」按钮）        → build()，只做典型化，快但不生成代码
    #   clean / rebuild                      → 备用
    mode = job.get(u"mode")
    if not mode:
        mode = u"compile" if job.get(u"rebuild", True) else u"check"
    done = mode
    if mode == u"check":
        app.build()
        done = u"check(build)"
    elif mode == u"rebuild":
        app.rebuild()
        done = u"rebuild"
    elif mode == u"clean":
        app.clean()
        app.build()
        done = u"clean+build"
    else:
        try:
            app.generate_code()
            done = u"compile(generate_code)"
        except Exception:
            log(u"generate_code !! %s -- 退回 build()" % last_exc())
            app.build()
            done = u"check(build, fallback)"
    cost = time.time() - t0
    msgs, ncat, nused = read_messages()
    errors, warnings = parse_counts(msgs)
    done_marker = any(u"构建完成" in line for line in msgs)
    build_result = u"BUILD RESULT: %s error(s), %s warning(s)" % (
        u"?" if errors is None else errors, u"?" if warnings is None else warnings)
    log(build_result)
    try:
        unchecked = unchecked_pous(prj)
    except Exception:
        unchecked = []
        log(u"unchecked_pous !! %s" % last_exc())
    log(u"build(%s) %.1fs errors=%r warnings=%r msgs=%d unchecked=%d"
        % (done, cost, errors, warnings, len(msgs), len(unchecked)))
    return {
        u"mode": done,
        u"seconds": round(cost, 1),
        u"errors": errors,
        u"warnings": warnings,
        u"messages": msgs,
        u"categories": ncat,
        u"categories_with_messages": nused,
        u"build_result": build_result,
        u"done_marker": done_marker,
        u"unchecked": unchecked,
    }


def op_scaffold(prj, job):
    out = {}
    new_name = job.get(u"name")
    if new_name:
        dev = None
        for c in prj.get_children(False):
            try:
                if c.is_device:
                    dev = c
                    break
            except Exception:
                pass
        if dev is not None:
            old = dev.get_name()
            dev.rename(new_name)
            out[u"device_renamed"] = [old, dev.get_name()]
            log(u"renamed device %s -> %s" % (old, dev.get_name()))

    if job.get(u"pous"):
        w = op_write(prj, {u"pous": job[u"pous"]})
        out[u"written"] = w[u"pous"]

    # 把 POU 挂进任务：不挂进任务，「检查/编译」都不会检查它（见 attach_to_task 注释）
    attach = job.get(u"attach")
    if attach:
        out[u"attach"] = attach_to_task(prj, attach)
        log(u"attach -> %r" % (out[u"attach"],))

    if job.get(u"tasks"):
        out[u"tasks_set"] = apply_tasks(prj, job[u"tasks"])
        log(u"tasks -> %r" % (out[u"tasks_set"],))

    app = get_app(prj)
    if app is not None and job.get(u"build", True):
        out[u"build"] = op_build(prj, dict(job.get(u"build_args") or {}))

    prj.save()
    return out


# ---------------------------------------------------------------- netcfg

MASTER_SOFTMOTION = {u"name": u"ETHERCAT", u"type": 64,
                     u"id": u"0000 1002", u"version": u"3.5.11.10"}


def _find_device_by_name(prj, name):
    try:
        hits = prj.find(name, True)
    except Exception:
        return None
    for h in hits:
        try:
            if h.is_device and u"%s" % h.get_name() == name:
                return h
        except Exception:
            pass
    return None


def _root_device(prj):
    for c in prj.get_children(False):
        try:
            if c.is_device:
                return c
        except Exception:
            pass
    return None


def _add_device(parent, name, typ, ident, ver):
    """5 参 add 一次成；失败再退 IDeviceId / 4 参。成功返回用的姿势，全失败返回 None。"""
    try:
        parent.add(name, typ, ident, ver, u"")
        return u'add(name,type,id,version,"")'
    except Exception:
        log(u"add5 %s !! %s" % (name, last_exc()))
    try:
        did = device_repository.create_device_identification(typ, ident, ver)
        parent.add(name, did, u"")
        return u"add(name,IDeviceId,'')"
    except Exception:
        log(u"addId %s !! %s" % (name, last_exc()))
    try:
        parent.add(name, typ, ident, ver)
        return u"add(name,type,id,version)"
    except Exception:
        log(u"add4 %s !! %s" % (name, last_exc()))
    return None


def _slave_names(master):
    out = []
    try:
        kids = master.get_children(False)
    except Exception:
        kids = []
    for c in kids:
        try:
            if c.is_device:
                out.append(c.get_name())
        except Exception:
            pass
    return out


# ---------------------------------------------------------------- 设备仓库


def _file_kind(path):
    """看设备文件是 ESI(<EtherCATInfo>) 还是 CODESYS 设备描述(<DeviceDescription>)。"""
    head = b""
    try:
        f = open(path, "rb")
        try:
            head = f.read(8192)
        finally:
            f.close()
    except Exception:
        return u"unreadable"
    if (b"<EtherCATInfo" in head) or (u"<EtherCATInfo".encode("utf-16-le") in head):
        return u"esi"
    if (b"<DeviceDescription" in head) or (u"<DeviceDescription".encode("utf-16-le") in head):
        return u"devdesc"
    return u"unknown"


def _device_present(typ, ident, ver):
    """设备仓库里有没有这个 (type,id,version)。注意：设备描述取不到 name，只能判存在。"""
    try:
        did = device_repository.create_device_identification(int(typ), u"%s" % ident, u"%s" % ver)
        return device_repository.get_device(did) is not None
    except Exception:
        return False


def op_devices(prj, job):
    """设备仓库：导入设备描述 / 查设备在不在。不动工程（prj 为 None）。

    job:
      install : [设备描述文件路径]，只接受 CODESYS <DeviceDescription>
      check   : [{name,type,id,version}]，返回 present / missing
    """
    out = {u"installed": [], u"errors": [], u"present": [], u"missing": []}
    try:
        src = device_repository.sources[0]
    except Exception:
        raise Exception(u"device_repository.sources 取不到：%s" % last_exc())

    for path in job.get(u"install") or []:
        if not os.path.exists(path):
            out[u"errors"].append({u"file": path, u"kind": u"missing", u"error": u"文件不存在"})
            continue
        kind = _file_kind(path)
        if kind == u"esi":
            out[u"errors"].append({
                u"file": path, u"kind": u"esi",
                u"error": (u"ESI（<EtherCATInfo>）不能由脚本导入：只能走 IDE「工具 → 设备存储库 → 安装」，"
                           u"在「文件名」里填完整路径回车；成功会显示 \"Device '...' installed to device repository.\"。"
                           u"装完 Repository\\Devices\\<type>\\<新目录名> 就是 (id, version)，device.xml 之后可以脚本复用。"
                           u"卸载：device_repository.remove_device(ident, device_repository.sources[0])（两个参数）。"),
            })
            continue
        if kind != u"devdesc":
            out[u"errors"].append({u"file": path, u"kind": kind,
                                   u"error": u"无法识别（既不是 <DeviceDescription> 也不是 ESI）"})
            continue
        # Repository 里的 device.xml 会被 IDE 锁住 → 先复制到作业目录再导入
        tmp = os.path.join(HERE, u"import_" + os.path.basename(path))
        try:
            shutil.copyfile(path, tmp)
        except Exception:
            tmp = path
        try:
            did = device_repository.import_device(tmp, src, True)
            out[u"installed"].append({
                u"file": path,
                u"type": int(did.type),
                u"id": u"%s" % did.id,
                u"version": u"%s" % did.version,
            })
        except Exception:
            out[u"errors"].append({u"file": path, u"kind": kind, u"error": u"%s" % last_exc()})
        finally:
            try:
                if tmp != path:
                    os.remove(tmp)
            except Exception:
                pass

    for spec in job.get(u"check") or []:
        item = {
            u"name": spec.get(u"name"),
            u"type": spec.get(u"type"),
            u"id": spec.get(u"id"),
            u"version": spec.get(u"version"),
        }
        if _device_present(spec.get(u"type"), spec.get(u"id"), spec.get(u"version")):
            out[u"present"].append(item)
        else:
            out[u"missing"].append(item)
    return out


def op_netcfg(prj, job):
    """EtherCAT 网络组态：建主站 → 按列表顺序加从站 → 伺服轴改名。

    job:
      master      : {name, type, id, version}；缺省 = EtherCAT Master SoftMotion
      slaves      : [{name, type, id, version, motor}]，**列表顺序 = 总线物理顺序**
      rebuild     : true 时先把本次涉及的同名从站删掉再按顺序重加（修顺序用）
      verify_only : 只回读现状，不修改
    """
    out = {u"added": [], u"failed": [], u"renamed": [], u"removed": [], u"how": {}}
    root = _root_device(prj)
    if root is None:
        raise Exception(u"root device not found")
    out[u"root"] = u"%s" % root.get_name()

    mspec = job.get(u"master") or dict(MASTER_SOFTMOTION)
    for k in (u"name", u"type", u"id", u"version"):
        if not mspec.get(k):
            mspec[k] = MASTER_SOFTMOTION[k]
    mname = mspec[u"name"]

    master = _find_device_by_name(prj, mname)
    plan = job.get(u"slaves") or []

    # 先查设备仓库：缺设备就早退，别建了一半留下半条总线
    if not job.get(u"verify_only"):
        missing = []
        for spec in plan:
            if _find_device_by_name(prj, spec[u"name"]) is not None:
                continue
            if not _device_present(spec.get(u"type"), spec.get(u"id"), spec.get(u"version")):
                missing.append({
                    u"name": spec[u"name"],
                    u"type": spec.get(u"type"),
                    u"id": spec.get(u"id"),
                    u"version": spec.get(u"version"),
                })
        if missing:
            out[u"missing"] = missing
            out[u"note"] = (u"设备仓库里没有这些设备，本次没有改动工程。"
                            u"先装设备描述（ino_install_device；ESI 需要先在 IDE 里装一次）再建网络。")
            return out

    if job.get(u"verify_only"):
        if master is None:
            raise Exception(u"master %s not found" % mname)
        out[u"order"] = _slave_names(master)
        return out

    if master is None:
        how = _add_device(root, mname, int(mspec[u"type"]), mspec[u"id"], mspec[u"version"])
        if how is None:
            raise Exception(u"add master %s failed" % mname)
        out[u"how"][mname] = how
        out[u"added"].append(mname)
        master = _find_device_by_name(prj, mname)
        if master is None:
            raise Exception(u"master added but not found by name")

    if job.get(u"rebuild"):
        for spec in plan:
            d = _find_device_by_name(prj, spec[u"name"])
            if d is None:
                continue
            try:
                d.remove()
                out[u"removed"].append(spec[u"name"])
            except Exception:
                log(u"remove %s !! %s" % (spec[u"name"], last_exc()))

    # 两遍：先顶层从站，再模块（模块挂在父设备下）；顺序仍按 plan
    def _add_one(spec, parent_dev):
        name = spec[u"name"]
        if _find_device_by_name(prj, name) is not None:
            out[u"existing"] = out.get(u"existing") or []
            out[u"existing"].append(name)
            return True
        how = _add_device(parent_dev, name, int(spec[u"type"]),
                          spec.get(u"id"), spec.get(u"version"))
        if how is None:
            out[u"failed"].append(name)
            return False
        out[u"how"][name] = how
        out[u"added"].append(name)
        return True

    for want_parent in (False, True):
        for spec in plan:
            has_parent = bool(spec.get(u"parent"))
            if has_parent != want_parent:
                continue
            if not has_parent:
                _add_one(spec, master)
                continue
            pname = spec.get(u"parent")
            pdev = _find_device_by_name(prj, pname)
            if pdev is None:
                out[u"failed"].append(spec[u"name"])
                detail = out.get(u"failed_detail") or []
                detail.append({u"name": spec[u"name"],
                               u"error": u"父设备 %s 不在工程里（先建父设备，或检查 07 表）" % pname})
                out[u"failed_detail"] = detail
                continue
            _add_one(spec, pdev)

    for spec in plan:
        name = spec[u"name"]
        motor = spec.get(u"motor")
        if not motor:
            continue
        d = _find_device_by_name(prj, name)
        if d is None:
            continue
        for c in d.get_children(False):
            try:
                if not c.is_device:
                    continue
                old = u"%s" % c.get_name()
                if old != motor:
                    c.rename(motor)
                    out[u"renamed"].append([name, old, motor])
            except Exception:
                log(u"axis rename %s !! %s" % (name, last_exc()))
            break

    prj.save()
    out[u"saved"] = True
    if job.get(u"tasks"):
        out[u"tasks_set"] = apply_tasks(prj, job[u"tasks"])
        prj.save()
        log(u"tasks -> %r" % (out[u"tasks_set"],))
    out[u"order"] = _slave_names(master)
    return out


def op_export(prj, job):
    """把对象导出成 CODESYS native XML（LD/FBD/CFC 的图形内容全在里面）。

    job: {out_dir, names[]}
    ⚠️ 只有 export_native 可用；export_xml 在这个 profile 上报
       「没有为该对象定义无参数的构造函数」。
    """
    out = {u"exported": [], u"missing": [], u"failed": []}
    outdir = job.get(u"out_dir")
    if not outdir:
        raise Exception(u"out_dir 必填")
    if not os.path.isdir(outdir):
        os.makedirs(outdir)
    out[u"dir"] = outdir

    names = job.get(u"names") or []
    found = {}
    queue = [prj]
    while queue:
        n = queue.pop(0)
        try:
            kids = n.get_children(False)
        except Exception:
            continue
        for c in kids:
            try:
                nm = u"%s" % c.get_name()
            except Exception:
                nm = None
            if nm in names and nm not in found:
                found[nm] = c
            queue.append(c)

    for nm in names:
        obj = found.get(nm)
        if obj is None:
            out[u"missing"].append(nm)
            continue
        safe = re.sub(u'[\\\\/:*?"<>|]', u"_", nm)   # 只去 Windows 非法字符，中文保留
        path = os.path.join(outdir, safe + u".native")
        try:
            obj.export_native(path)
            out[u"exported"].append({
                u"name": nm,
                u"file": path,
                u"size": os.path.getsize(path) if os.path.exists(path) else -1,
            })
        except Exception:
            out[u"failed"].append({u"name": nm, u"error": u"%s" % last_exc()})
    return out


def op_settasks(prj, job):
    """给现有工程改任务周期/优先级（不动 POU）。job: {tasks: [{name, interval, priority}]}"""
    out = apply_tasks(prj, job.get(u"tasks") or [])
    prj.save()
    out[u"saved"] = True
    return out


# ---------------------------------------------------------------- frame

FRAME_HDR = u"""(*~~~~~~~~ Header Files~~~~~~~~
*Copyright:DEMO
*Function:%(fn)s
*Author:  DEMO-TEC
*Created: %(date)s
*Version: 1.0.0
*Description:
*  · %(desc)s
*EditHistory:
*%(date)s 新建
*)
"""


def frame_hdr(fn, desc, date):
    return FRAME_HDR % {u"fn": fn, u"desc": desc, u"date": date}


def child_of(parent, name):
    try:
        for k in parent.get_children(False):
            try:
                if u"%s" % k.get_name() == name:
                    return k
            except Exception:
                pass
    except Exception:
        pass
    return None


def ensure_folder(parent, name):
    got = child_of(parent, name)
    if got is not None:
        return got
    try:
        parent.create_folder(name)
    except Exception:
        log(u"create_folder %s !! %s" % (name, last_exc()))
    return child_of(parent, name)


def ensure_path(parent, parts):
    cur = parent
    for p in parts:
        cur = ensure_folder(cur, p)
        if cur is None:
            return None
    return cur


def frame_put(folder, name, kind, decl, impl, overwrite):
    if folder is None:
        return None, False
    obj = child_of(folder, name)
    created = False
    if obj is None:
        try:
            if kind == u"gvl":
                obj = folder.create_gvl(name)
            elif kind == u"struct":
                obj = folder.create_dut(name, DutType.Structure)
            elif kind == u"enum":
                obj = folder.create_dut(name, DutType.Enumeration)
            elif kind == u"itf":
                obj = folder.create_interface(name, u"")
            elif kind == u"fb":
                obj = folder.create_pou(name, PouType.FunctionBlock)
            elif kind == u"fc":
                obj = folder.create_pou(name, PouType.Function, None, u"BOOL")
            else:
                obj = folder.create_pou(name, PouType.Program)
            created = True
        except Exception:
            log(u"create %s kind=%s !! %s" % (name, kind, last_exc()))
            return None, False
    if created or overwrite:
        if decl is not None:
            try:
                td = obj.textual_declaration
                td.replace(0, td.length, decl)
            except Exception:
                log(u"decl %s !! %s" % (name, last_exc()))
        if impl:
            try:
                ti = obj.textual_implementation
                ti.replace(0, ti.length, impl)
            except Exception:
                log(u"impl %s !! %s" % (name, last_exc()))
    return obj, created


def station_body(no, en, fc_x, fc_act):
    return (
        u"CASE diStep OF\n"
        u"    0:  (* 待机：等自动/初始化 *)\n"
        u"        IF g_xAuto AND NOT g_xEStop THEN\n"
        u"            diStep := 10;\n"
        u"        END_IF\n"
        u"    10: (* 初始化：条件满足再进动作 *)\n"
        u"        IF %s(TRUE) THEN\n"
        u"            diStep := 20;\n"
        u"        END_IF\n"
        u"    20: (* 动作：本工位的工艺步序在此展开 *)\n"
        u"        IF %s(TRUE) THEN\n"
        u"            diStep := 90;\n"
        u"        END_IF\n"
        u"    90: (* 完成：回待机 *)\n"
        u"        diStep := 0;\n"
        u"ELSE\n"
        u"    diStep := 0;\n"
        u"END_CASE\n"
    ) % (fc_x, fc_act)


def numlit(v, default=u"0.0"):
    s = u"%s" % (v or u"").strip()
    if not s:
        return default
    try:
        return u"%s" % float(s)
    except Exception:
        return default


def boollit(v):
    s = u"%s" % (v or u"").strip().lower()
    return u"TRUE" if s in (u"是", u"true", u"1", u"yes", u"y") else u"FALSE"


def strlit(v):
    s = u"%s" % (v or u"")
    return u"'" + s.replace(u"'", u"''") + u"'"


def axis_program(axes):
    lines = []
    for i, ax in enumerate(axes):
        n = i + 1
        lines.append(u"    g_astAxisCfg[%d].sName := %s;" % (n, strlit(ax.get(u"name"))))
        lines.append(u"    g_astAxisCfg[%d].sMotor := %s;" % (n, strlit(ax.get(u"motor"))))
        lines.append(u"    g_astAxisCfg[%d].sModel := %s;" % (n, strlit(ax.get(u"model"))))
        lines.append(u"    g_astAxisCfg[%d].sEm := %s;" % (n, strlit(ax.get(u"em"))))
        lines.append(u"    g_astAxisCfg[%d].diNo := %s;" % (n, u"%s" % (int(ax.get(u"axis_no") or n))))
        lines.append(u"    g_astAxisCfg[%d].xLinear := %s;" % (n, u"FALSE" if u"旋转" in u"%s" % ax.get(u"mode") else u"TRUE"))
        lines.append(u"    g_astAxisCfg[%d].sEncoder := %s;" % (n, strlit(ax.get(u"encoder"))))
        lines.append(u"    g_astAxisCfg[%d].lrUnits := %s;" % (n, numlit(ax.get(u"units"))))
        lines.append(u"    g_astAxisCfg[%d].xSoftEn := %s;" % (n, boollit(ax.get(u"soft_en"))))
        lines.append(u"    g_astAxisCfg[%d].lrSoftNeg := %s;" % (n, numlit(ax.get(u"soft_neg"))))
        lines.append(u"    g_astAxisCfg[%d].lrSoftPos := %s;" % (n, numlit(ax.get(u"soft_pos"))))
        lines.append(u"    g_astAxisCfg[%d].lrVel := %s;" % (n, numlit(ax.get(u"vel"))))
        lines.append(u"    g_astAxisCfg[%d].lrAcc := %s;" % (n, numlit(ax.get(u"acc"))))
        lines.append(u"    g_astAxisCfg[%d].lrDec := %s;" % (n, numlit(ax.get(u"dec"))))
        lines.append(u"    g_astAxisCfg[%d].lrJerk := %s;" % (n, numlit(ax.get(u"jerk"))))
        lines.append(u"    g_astAxisCfg[%d].sHomeMode := %s;" % (n, strlit(ax.get(u"home_mode"))))
        lines.append(u"    g_astAxisCfg[%d].lrHomeVel := %s;" % (n, numlit(ax.get(u"home_vel"))))
        lines.append(u"    g_astAxisCfg[%d].lrHomeOff := %s;" % (n, numlit(ax.get(u"home_off"))))
        lines.append(u"    g_astAxisCfg[%d].sLagMode := %s;" % (n, strlit(ax.get(u"lag"))))
    return u"\n".join(lines) + u"\n"


def count_folders(node):
    n = 0
    try:
        kids = node.get_children(False)
    except Exception:
        return 0
    for k in kids:
        try:
            if k.is_folder:
                n += 1
            n += count_folders(k)
        except Exception:
            pass
    return n


def _op_frame_template(prj, job):
    """ino_frame 的模板包通道：套模板包 → 建网（可选）→ 挂 manifest 任务 → 编译。"""
    app = get_app(prj)
    if app is None:
        raise Exception(u"Application not found")
    unit = job.get(u"unit") or u"设备1"
    stations = job.get(u"stations") or []
    res = {u"folders": 0, u"objects": [], u"failed": [], u"skipped": [], u"unit": unit}
    for p in (u"01_Variables", u"02_FB", u"03_FC"):
        ensure_path(app, p.split(u"/"))
    man, results, snames = _package_objects(app, job[u"package"], stations, True)
    res[u"objects"] = [r[u"name"] for r in results if r.get(u"created")]
    res[u"skipped"] = [r[u"name"] for r in results if not r.get(u"created")]
    res[u"failed"] = [r for r in results if r.get(u"error")]
    res[u"template"] = {
        u"package": man.get(u"id"), u"version": man.get(u"version"),
        u"objects": len(results), u"new_count": len(res[u"objects"]),
        u"stations": snames,
        u"decl_bad": [r[u"name"] for r in results if not r.get(u"decl_ok")],
        u"impl_bad": [r[u"name"] for r in results if not r.get(u"impl_ok")],
    }

    net = job.get(u"network") or {}
    if net.get(u"slaves"):
        inst = net.get(u"install") or []
        if inst:
            res[u"install"] = op_devices(None, {u"install": inst})
        res[u"network"] = op_netcfg(prj, {
            u"slaves": net.get(u"slaves") or [],
            u"master": net.get(u"master"),
            u"tasks": net.get(u"tasks"),
            u"rebuild": net.get(u"rebuild"),
        })
        prj.save()

    res[u"task_specs"] = _package_tasks(prj, man, snames)
    res[u"task"] = u"(模板包 manifest)"
    res[u"folders"] = count_folders(app)
    res[u"objects_created"] = len(res[u"objects"])
    prj.save()
    res[u"saved"] = True

    if job.get(u"build"):
        app.generate_code()
        msgs, ncat, _nused = read_messages()
        errors, warnings = parse_counts(msgs)
        try:
            unchecked = unchecked_pous(prj)
        except Exception:
            unchecked = []
        res[u"build"] = {u"errors": errors, u"warnings": warnings, u"unchecked": unchecked,
                         u"messages": msgs[-12:], u"categories": ncat}
        for m in msgs:
            if u"Ethercat NIC" in m or u"EtherCAT NIC" in m:
                res[u"build"][u"hint"] = (u"EtherCAT 主站的「网络名称」还没填（只能 GUI 填）："
                                          u"IDE 里选中 ETHERCAT → 网络名称 填本机网卡名 → Ctrl+S，再跑 ino_build。")
                break
    return res


def op_frame(prj, job):
    app = get_app(prj)
    if app is None:
        raise Exception(u"Application not found")
    if job.get(u"package"):
        return _op_frame_template(prj, job)
    date = job.get(u"date") or time.strftime(u"%Y-%m-%d")
    unit = job.get(u"unit") or u"设备1"
    stations = job.get(u"stations") or []
    max_em = int(job.get(u"max_em") or 30)
    if max_em < len(stations):
        max_em = len(stations)
    overwrite = bool(job.get(u"overwrite"))
    res = {u"folders": 0, u"objects": [], u"failed": [], u"skipped": []}

    base = u"100_" + unit
    paths = [
        [base, u"101_Unit Machine(设备单元)"],
        [base, u"102_Equipment Module(模块单元)"],
        [base, u"103_Control Module(控制单元)"],
        [u"01_Variables", u"Sys", u"Struct"],
        [u"01_Variables", u"Sys", u"Enum"],
        [u"01_Variables", u"Sys", u"Union"],
        [u"02_FB", u"System"],
        [u"02_FB", u"AxisControl"],
        [u"02_FB", u"CyControl"],
        [u"04_ITF"],
        [u"800_其它程序"],
    ]
    for st in stations:
        no = int(st[u"no"])
        cn = st[u"cn"]
        en = st.get(u"en") or (u"Station%02d" % no)
        paths.append([u"03_FC", u"EM%02d_%s" % (no, cn), u"EM%02d_x%s" % (no, en), u"模式判断"])
        paths.append([u"03_FC", u"EM%02d_%s" % (no, cn), u"EM%02d_x%s" % (no, en), cn])
        paths.append([u"03_FC", u"EM%02d_%s" % (no, cn), u"EM%02d_act%s" % (no, en), cn])
    for p in paths:
        if ensure_path(app, p) is None:
            res[u"failed"].append({u"folder": u"/".join(p)})

    def put(folder_path, name, kind, decl, impl=None):
        folder = ensure_path(app, folder_path)
        obj, created = frame_put(folder, name, kind, decl, impl, overwrite)
        if obj is None:
            res[u"failed"].append({u"name": name})
        else:
            if created:
                res[u"objects"].append(name)
                try:
                    txt = obj.textual_declaration.text or u""
                except Exception:
                    txt = u""
                if decl and txt.startswith(u"(*~~~~~~~~ Header Files"):
                    res.setdefault(u"headers_ok", []).append(name)
                else:
                    res.setdefault(u"headers_bad", []).append(name)
            else:
                res[u"skipped"].append(name)
        return obj

    # ---- GVL / DUT / ITF ----
    put([u"01_Variables"], u"GVL_Global", u"gvl",
        frame_hdr(u"全局变量", u"运行/急停/自动模式/工位步号", date)
        + u"VAR_GLOBAL\n"
        u"    g_xRun : BOOL;\n"
        u"    g_xEStop : BOOL;\n"
        u"    g_xAuto : BOOL;\n"
        u"    g_xManual : BOOL;\n"
        u"    g_xInit : BOOL;\n"
        u"    g_diEmStep : ARRAY[1..%d] OF DINT;\n"
        u"END_VAR\n" % max_em)
    put([u"01_Variables"], u"GVL_Em", u"gvl",
        frame_hdr(u"工位状态", u"每工位一份 ST_EmState", date)
        + u"VAR_GLOBAL\n    g_astEmState : ARRAY[1..%d] OF ST_EmState;\nEND_VAR\n" % max_em)
    put([u"01_Variables"], u"GVL_IO", u"gvl",
        frame_hdr(u"IO 映像", u"物理点统一映射到这里", date)
        + u"VAR_GLOBAL\n    g_xIO : ARRAY[0..63] OF BOOL;\nEND_VAR\n")
    put([u"01_Variables"], u"GVL_Alarm", u"gvl",
        frame_hdr(u"报警区", u"报警号与总汇", date)
        + u"VAR_GLOBAL\n    g_diAlarmCount : DINT;\n    g_xAlarm : BOOL;\nEND_VAR\n")
    put([u"01_Variables", u"Sys", u"Struct"], u"ST_EmState", u"struct",
        frame_hdr(u"工位状态结构", u"就绪/忙/报警/步号", date)
        + u"TYPE ST_EmState :\nSTRUCT\n    xReady : BOOL;\n    xBusy : BOOL;\n"
        u"    xFault : BOOL;\n    diStep : DINT;\nEND_STRUCT\nEND_TYPE\n")
    put([u"01_Variables", u"Sys", u"Enum"], u"E_EmMode", u"enum",
        frame_hdr(u"工位模式", u"待机/手动/自动", date)
        + u"TYPE E_EmMode :\n(\n    IDLE := 0,\n    MANUAL := 1,\n    AUTO := 2\n);\nEND_TYPE\n")
    put([u"04_ITF"], u"I_EmModule", u"itf",
        frame_hdr(u"工位接口", u"调度层只认接口，不认具体工位", date)
        + u"INTERFACE I_EmModule\n")

    # ---- FB ----
    put([u"02_FB", u"System"], u"FB_EmBase", u"fb",
        frame_hdr(u"工位基类", u"EM 层骨架，工位派生只写步序", date)
        + u"FUNCTION_BLOCK FB_EmBase\nVAR_INPUT\n    xEnable : BOOL;\nEND_VAR\n"
        u"VAR_OUTPUT\n    xReady : BOOL;\n    xBusy : BOOL;\nEND_VAR\n",
        u"IF NOT xEnable THEN\n    xReady := FALSE;\n    xBusy := FALSE;\n    RETURN;\nEND_IF\n"
        u"xReady := TRUE;\n")

    # ---- UM / EM / CM 程序 ----
    put([base, u"101_Unit Machine(设备单元)"], u"POU100_SystemState", u"pou",
        frame_hdr(u"设备状态", u"首扫描/运行/急停/模式总汇", date)
        + u"PROGRAM POU100_SystemState\nVAR\n    xFirstScan : BOOL := TRUE;\nEND_VAR\n",
        u"IF xFirstScan THEN\n    g_xRun := FALSE;\n    g_xAuto := FALSE;\n"
        u"    g_xManual := FALSE;\n    xFirstScan := FALSE;\nEND_IF\n"
        u"g_xRun := NOT g_xEStop;\n")
    put([base, u"101_Unit Machine(设备单元)"], u"POU104_EStop", u"pou",
        frame_hdr(u"急停", u"急停时清对工位的命令", date)
        + u"PROGRAM POU104_EStop\nVAR\nEND_VAR\n",
        u"IF g_xEStop THEN\n    g_xAuto := FALSE;\n    g_xRun := FALSE;\nEND_IF\n")
    put([base, u"102_Equipment Module(模块单元)"], u"POU103_Auto", u"pou",
        frame_hdr(u"自动调度", u"总模式与工位步号清零", date)
        + u"PROGRAM POU103_Auto\nVAR\n    i : INT;\n    fbEmBase : FB_EmBase;\nEND_VAR\n",
        u"IF g_xEStop THEN\n    FOR i := 1 TO %d DO\n        g_diEmStep[i] := 0;\n"
        u"    END_FOR\nEND_IF\n"
        u"fbEmBase(xEnable := NOT g_xEStop);\n" % max_em)
    put([base, u"102_Equipment Module(模块单元)"], u"POU101_Manual", u"pou",
        frame_hdr(u"手动", u"手动逻辑在此展开", date)
        + u"PROGRAM POU101_Manual\nVAR\nEND_VAR\n",
        u"(* 手动按钮 -> 工位命令，在此展开 *)\n")
    put([base, u"103_Control Module(控制单元)"], u"POU107_AxisCtrl", u"pou",
        frame_hdr(u"轴控制", u"CM：轴使能/回零/定位统一入口", date)
        + u"PROGRAM POU107_AxisCtrl\nVAR\nEND_VAR\n",
        u"(* 轴控制集中在这里，工位只调本层 *)\n")
    put([base, u"103_Control Module(控制单元)"], u"POU108_CyCtrl", u"pou",
        frame_hdr(u"气缸控制", u"CM：单/双线圈适配与周期驱动", date)
        + u"PROGRAM POU108_CyCtrl\nVAR\nEND_VAR\n",
        u"(* 气缸周期驱动集中在这里 *)\n")

    # ---- 每工位骨架 ----
    attach_names = [u"POU100_SystemState", u"POU104_EStop", u"POU103_Auto",
                    u"POU101_Manual", u"POU107_AxisCtrl", u"POU108_CyCtrl"]

    # ---- 轴参数：进代码（IDE 里的驱动器参数仍要人工过一遍，见设计文档 §8）----
    axes = job.get(u"axes") or []
    if axes:
        max_ax = int(job.get(u"max_ax") or 0)
        if max_ax < len(axes):
            max_ax = len(axes)
        put([u"01_Variables", u"Sys", u"Struct"], u"ST_AxisCfg", u"struct",
            frame_hdr(u"轴配置结构", u"轴号/单位/软限位/速度/回零，与现场核对", date)
            + u"TYPE ST_AxisCfg :\nSTRUCT\n"
            u"    sName : STRING[40];\n"
            u"    sMotor : STRING[40];\n"
            u"    sModel : STRING[40];\n"
            u"    sEm : STRING[16];\n"
            u"    diNo : DINT;\n"
            u"    xLinear : BOOL;\n"
            u"    sEncoder : STRING[20];\n"
            u"    lrUnits : LREAL;\n"
            u"    xSoftEn : BOOL;\n"
            u"    lrSoftNeg : LREAL;\n"
            u"    lrSoftPos : LREAL;\n"
            u"    lrVel : LREAL;\n"
            u"    lrAcc : LREAL;\n"
            u"    lrDec : LREAL;\n"
            u"    lrJerk : LREAL;\n"
            u"    sHomeMode : STRING[20];\n"
            u"    lrHomeVel : LREAL;\n"
            u"    lrHomeOff : LREAL;\n"
            u"    sLagMode : STRING[20];\n"
            u"END_STRUCT\nEND_TYPE\n")
        put([u"01_Variables"], u"GVL_Axis", u"gvl",
            frame_hdr(u"轴配置表", u"每轴一份，值来自框架配置表 03_轴表", date)
            + u"VAR_GLOBAL\n    g_astAxisCfg : ARRAY[1..%d] OF ST_AxisCfg;\nEND_VAR\n" % max_ax)
        put([base, u"103_Control Module(控制单元)"], u"POU109_AxisCfg", u"pou",
            frame_hdr(u"轴参数下发", u"首扫描把配置表写进 g_astAxisCfg", date)
            + u"PROGRAM POU109_AxisCfg\nVAR\n    xDone : BOOL;\nEND_VAR\n",
            u"IF NOT xDone THEN\n" + axis_program(axes) + u"    xDone := TRUE;\nEND_IF\n")
        attach_names.append(u"POU109_AxisCfg")
    for st in stations:
        no = int(st[u"no"])
        cn = st[u"cn"]
        en = st.get(u"en") or (u"Station%02d" % no)
        fc_x = u"FC_EM%02d_x%s_Mode" % (no, en)
        fc_act = u"FC_EM%02d_act%s_Step" % (no, en)
        prg = u"EM%02d_EM%s" % (no, en)
        put([u"03_FC", u"EM%02d_%s" % (no, cn), u"EM%02d_x%s" % (no, en), u"模式判断"],
            fc_x, u"fc",
            frame_hdr(u"条件：模式判断", u"%s：手动/自动条件是否满足" % cn, date)
            + u"FUNCTION %s : BOOL\nVAR_INPUT\n    xEnable : BOOL := TRUE;\nEND_VAR\n" % fc_x,
            u"%s := xEnable AND g_xAuto;\n" % fc_x)
        put([u"03_FC", u"EM%02d_%s" % (no, cn), u"EM%02d_act%s" % (no, en), cn],
            fc_act, u"fc",
            frame_hdr(u"动作：工位步", u"%s：一步动作，完成返回 TRUE" % cn, date)
            + u"FUNCTION %s : BOOL\nVAR_INPUT\n    xEnable : BOOL := TRUE;\nEND_VAR\n" % fc_act,
            u"%s := xEnable;\n" % fc_act)
        put([base, u"102_Equipment Module(模块单元)"], prg, u"pou",
            frame_hdr(u"工位：%s" % cn, u"EM 层步序骨架，只写工艺流程", date)
            + u"PROGRAM %s\nVAR\n    diStep : DINT := 0;\nEND_VAR\n" % prg,
            station_body(no, en, fc_x, fc_act))
        attach_names.append(prg)

    # ---- 网络（可选：先把设备装进仓库，再建主站/从站）----
    net = job.get(u"network") or {}
    if net.get(u"slaves"):
        inst = net.get(u"install") or []
        if inst:
            res[u"install"] = op_devices(None, {u"install": inst})
        res[u"network"] = op_netcfg(prj, {
            u"slaves": net.get(u"slaves") or [],
            u"master": net.get(u"master"),
            u"tasks": net.get(u"tasks"),
            u"rebuild": net.get(u"rebuild"),
        })
        prj.save()

    # ---- 挂任务 ----
    auto = u"MainTask"
    if (job.get(u"network") or {}).get(u"slaves"):
        names = []
        for t in all_tasks(prj):
            try:
                names.append(u"%s" % t.get_name())
            except Exception:
                pass
        if u"ETHERCAT_C" in names:
            auto = u"ETHERCAT_C"
        elif u"ETHERCAT" in names:
            auto = u"ETHERCAT"
    task_name = job.get(u"attach_task") or auto
    task = None
    for t in all_tasks(prj):
        try:
            if u"%s" % t.get_name() == task_name:
                task = t
        except Exception:
            pass
    if task is None:
        for want in (u"ETHERCAT_C", u"ETHERCAT"):
            for t in all_tasks(prj):
                try:
                    if u"%s" % t.get_name() == want:
                        task = t
                        task_name = want
                except Exception:
                    pass
            if task is not None:
                break
    if task is None:
        task = find_task(prj)
        task_name = u"%s" % task.get_name() if task is not None else u""
    added = []
    if task is not None:
        have = set()
        try:
            for it in list(task.pous):
                try:
                    have.add(u"%s" % it[0])
                except Exception:
                    pass
        except Exception:
            log(u"list(task.pous) !! %s" % last_exc())
        for n in attach_names:
            if n in have:
                continue
            try:
                task.pous.add(n, u"")
                added.append(n)
            except Exception:
                log(u"attach %s !! %s" % (n, last_exc()))
    res[u"task"] = task_name
    res[u"attached"] = added
    res[u"folders"] = count_folders(app)
    res[u"folder_paths"] = len(paths)
    res[u"objects_created"] = len(res[u"objects"])
    res[u"headers_ok"] = len(res.get(u"headers_ok") or [])
    res[u"headers_bad"] = res.get(u"headers_bad") or []
    prj.save()
    res[u"saved"] = True

    if job.get(u"build"):
        app.generate_code()
        msgs, ncat, _nused = read_messages()
        errors, warnings = parse_counts(msgs)
        try:
            unchecked = unchecked_pous(prj)
        except Exception:
            unchecked = []
        res[u"build"] = {u"errors": errors, u"warnings": warnings, u"unchecked": unchecked,
                         u"messages": msgs[-12:], u"categories": ncat}
        for m in msgs:
            if u"Ethercat NIC" in m or u"Ethercat NIC" in m:
                res[u"build"][u"hint"] = (u"EtherCAT 主站的「网络名称」还没填（只能 GUI 填，脚本写不进去）："
                                          u"IDE 里选中 ETHERCAT → 网络名称 填真网卡名（本机「以太网」）→ Ctrl+S，"
                                          u"再跑 ino_build 验收。")
                break
    return res


def _task_index(prj):
    out = {}
    for t in all_tasks(prj):
        try:
            out[u"%s" % t.get_name()] = t
        except Exception:
            pass
    return out


def _apply_task_specs(prj, specs):
    by = _task_index(prj)
    out = []
    for spec in specs:
        name = spec.get(u"name")
        t = by.get(name)
        if t is None:
            out.append({u"name": name, u"error": u"task not found"})
            continue
        entry = {u"name": name, u"removed": [], u"added": [], u"failed": []}
        have = []
        for c in t.get_children(False):
            try:
                have.append(u"%s" % c.get_name())
            except Exception:
                pass
        if spec.get(u"replace"):
            for n in have:
                try:
                    t.pous.remove(n)
                    entry[u"removed"].append(n)
                except Exception:
                    entry[u"failed"].append(n)
            have = []
        for n in spec.get(u"members", []):
            if n in have:
                continue
            try:
                t.pous.add(n, u"")
                entry[u"added"].append(n)
                have.append(n)
            except Exception:
                log(u"attach %s !! %s" % (n, last_exc()))
                entry[u"failed"].append(n)
        out.append(entry)
    return out


def _put_object(folder, item, overwrite):
    """在指定 folder 里建/写对象；GVL/DUT 不碰 textual_implementation。"""
    name = item[u"name"]
    kind = (item.get(u"kind") or u"pou").lower()
    obj = child_of(folder, name) if folder is not None else None
    created = False
    if obj is None:
        if folder is None:
            return None, {u"name": name, u"error": u"folder not found"}
        if kind == u"gvl":
            obj = folder.create_gvl(name)
        elif kind == u"dut":
            obj = folder.create_dut(name, getattr(DutType, item.get(u"dut_type", u"Structure")))
        elif kind == u"interface":
            obj = folder.create_interface(name, item.get(u"extends", u""))
        else:
            obj = folder.create_pou(name, getattr(PouType, item.get(u"pou_type", u"Program")))
        created = True
    decl = item.get(u"declaration")
    impl = item.get(u"implementation")
    if (created or overwrite) and decl is not None:
        td = obj.textual_declaration
        td.replace(0, td.length, decl)
    if (created or overwrite) and impl:
        ti = obj.textual_implementation
        ti.replace(0, ti.length, impl)
    back_decl = _safe_text(obj, u"textual_declaration")
    back_impl = _safe_text(obj, u"textual_implementation")
    return obj, {
        u"name": name, u"created": created,
        u"decl_ok": (decl is None) or (back_decl == decl),
        u"impl_ok": (not impl) or (back_impl == impl),
        u"decl_len": len(back_decl), u"impl_len": len(back_impl),
    }


def _expand_station(tpl, no, name):
    nn = u"%02d" % int(no)
    g = dict(tpl[u"gvl"])
    g[u"name"] = u"GVL_EM" + nn
    g[u"declaration"] = g[u"declaration"].replace(u"GVL_EM01", g[u"name"])
    g[u"folder"] = u"01_Variables"
    p = dict(tpl[u"prg"])
    p[u"name"] = name
    p[u"declaration"] = (p[u"declaration"].replace(u"GVL_EM01", g[u"name"])
                         .replace(u"EM01_Select", name))
    p[u"declaration"] = re.sub(r"(c_diEmNo\s*:\s*INT\s*:=\s*)1\b",
                               u"\\g<1>%d" % int(no), p[u"declaration"])
    p[u"implementation"] = p[u"implementation"].replace(u"GVL_EM01", g[u"name"])
    p[u"folder"] = u"03_FC"
    return g, p


def _package_objects(app, pkg, stations, overwrite):
    """套模板包的「对象」部分：基础对象 + 按工位展开的 GVL/程序。返回 (manifest, results, snames)。"""
    man = json.load(io.open(os.path.join(pkg, u"manifest.json"), encoding=u"utf-8"))
    base = json.load(io.open(os.path.join(pkg, man.get(u"objects", u"objects.json")),
                             encoding=u"utf-8"))
    objs = list(base)
    snames = []
    for st in stations:
        no = int(st[u"no"])
        nm = st.get(u"name") or (u"EM%02d_Station" % no)
        snames.append(nm)
        g, p = _expand_station(man[u"station_template"], no, nm)
        objs.append(g)
        objs.append(p)

    results = []
    cache = {}
    for item in objs:
        fpath = item.get(u"folder") or u""
        if fpath not in cache:
            cache[fpath] = ensure_path(app, fpath.split(u"/")) if fpath else app
        obj, rep = _put_object(cache[fpath], item, overwrite)
        rep[u"folder"] = fpath
        results.append(rep)
    return man, results, snames


def _package_tasks(prj, man, snames):
    """挂 manifest 里的任务成员。

    * 先把每条规格解析到工程的真实任务名，再按任务合并 —— 没有 EtherCAT 任务时
      ETHERCAT 规格会落到 MainTask，两条规格合并成一次「清空 + 全量添加」，
      否则 replace 会把另一条刚加的程序又清掉；
    * 任务名对不上时依次试 MainTask / <名>_C / 去掉 _C —— 建主站建出来的任务名可能不同；
    * 对不上就留 error（编译前的 unchecked 门槛会兜底）。
    """
    by = _task_index(prj)
    order = []
    merged = {}
    for spec in man.get(u"tasks", []):
        want = spec[u"name"]
        name = want
        if name not in by:
            alts = []
            if name.startswith(u"ETHERCAT"):
                alts.append(u"MainTask")
            alts.extend([name + u"_C", name.replace(u"_C", u"")])
            for alt in alts:
                if alt and alt in by:
                    name = alt
                    break
        members = []
        for m in spec.get(u"members", []):
            if m == u"$STATIONS":
                members.extend(snames)
            else:
                members.append(m)
        if name not in merged:
            merged[name] = {u"members": [], u"replace": False, u"fallback": name != want}
            order.append(name)
        entry = merged[name]
        entry[u"replace"] = entry[u"replace"] or bool(spec.get(u"replace"))
        entry[u"fallback"] = entry[u"fallback"] and (name != want)
        for m in list(spec.get(u"keep_head", [])) + members:
            if m not in entry[u"members"]:
                entry[u"members"].append(m)

    specs = []
    for name in order:
        e = merged[name]
        s2 = {u"name": name, u"members": e[u"members"]}
        if e[u"replace"]:
            s2[u"replace"] = True
        specs.append(s2)

    out = _apply_task_specs(prj, specs)
    for entry, name in zip(out, order):
        if entry.get(u"error"):
            entry[u"hint"] = u"模板包要求的任务不在工程里：先建 EtherCAT 主站/任务，或改 manifest.tasks"
        elif merged.get(name, {}).get(u"fallback"):
            entry[u"fallback_from"] = u"ETHERCAT"
            entry[u"hint"] = u"工程里没有 EtherCAT 任务，这批程序暂挂在 MainTask；建好主站后再跑一次 ino_template 会迁到 ETHERCAT。"
    return out


def op_template(prj, job):
    """套用「程序固定模板包」：按 manifest 写对象到分层目录 + 按工位数展开 + 挂任务。"""
    app = get_app(prj)
    if app is None:
        raise Exception(u"Application not found")
    pkg = job[u"package"]
    stations = job.get(u"stations") or [{u"no": 1, u"name": u"EM01_Select"}]
    man, results, snames = _package_objects(app, pkg, stations, job.get(u"overwrite", True))
    tasks = _package_tasks(prj, man, snames)
    prj.save()
    log(u"template saved: objects=%d tasks=%d" % (len(results), len(tasks)))
    return {
        u"package": man.get(u"id"), u"version": man.get(u"version"),
        u"pous": results, u"tasks": tasks, u"stations": snames,
        u"new_count": len([r for r in results if r.get(u"created")]),
    }


# ---------------------------------------------------------------- online
#
# 在线调试只在「常驻 IDE」里有意义：login/read/write/monitor 都作用在
# watcher 进程里的同一个工程句柄上。headless 每次都是新 IDE，登录态
# 随进程退出而消失，所以 ino_mcp.run_job 不对 online/eval 做 headless
# 回退（见 ino_mcp.py）。
#
# 与参考实现 codesys-mcp-persistent 相同：CODESYS 的脚本执行栈在 IPC
# 驱动的调用里经常是空的（"Stack empty"），所有 scriptengine.online
# 调用都包一层 _with_executor（反射拿 _executor，用 ExecuteSource 把
# 调用送进主线程执行帧）。

ONLINE = {
    u"project": None,      # 打开着的工程路径
    u"prj": None,          # IProject 句柄
    u"target": None,       # Application 对象
    u"app": None,          # IScriptOnlineApplication
    u"connected": False,   # 是否已经 login
    u"ip": None,
    u"gateway": None,
}


def _norm_path(p):
    try:
        return os.path.normcase(os.path.abspath(u"%s" % p))
    except Exception:
        return u"%s" % p


def _online_reset():
    ONLINE[u"project"] = None
    ONLINE[u"prj"] = None
    ONLINE[u"target"] = None
    ONLINE[u"app"] = None
    ONLINE[u"connected"] = False


def _close_online_project():
    """关闭在线期间打开的工程句柄（不 logout；调用方先 logout）。"""
    prj = ONLINE.get(u"prj")
    if prj is not None:
        try:
            prj.close()
        except Exception:
            log(u"online project close failed: %s" % last_exc())
    _online_reset()


def _online_logout(silent=False):
    """尽量 logout；返回警告文本（没有则 None）。不关闭工程。"""
    app = ONLINE.get(u"app")
    warn = None
    if app is not None and hasattr(app, u"logout"):
        try:
            _with_executor(app.logout)
        except Exception as exc:
            warn = u"logout 失败：%s" % exc
            log(u"online logout !! %s" % exc)
            if not silent:
                raise Exception(warn)
    ONLINE[u"app"] = None
    ONLINE[u"connected"] = False
    return warn


def _online_disconnect(close_project=True):
    warn = _online_logout(True)
    if close_project:
        _close_online_project()
    return warn


def _target_app(prj):
    target = None
    try:
        target = prj.active_application
    except Exception:
        target = None
    if not target:
        try:
            for child in prj.get_children(True):
                try:
                    if child.is_application:
                        target = child
                        break
                except Exception:
                    pass
        except Exception:
            target = None
    if not target:
        raise Exception(u"工程里没有 Application；先在 IDE 里设置活动应用。")
    try:
        prj.active_application = target
    except Exception:
        log(u"set active_application failed: %s" % last_exc())
    return target


def _get_online_executor():
    """反射 scriptengine.online._executor；拿不到返回 None。"""
    try:
        import clr
        from System.Reflection import BindingFlags
        if not hasattr(se, u"online"):
            return None
        flags = (BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance)
        field = clr.GetClrType(type(se.online)).GetField("_executor", flags)
        if field is None:
            return None
        executor = field.GetValue(se.online)
        if not hasattr(executor, "ExecuteSource"):
            return None
        return executor
    except Exception:
        return None


def _with_executor(fn, *args):
    """把 fn(*args) 送进 CODESYS 的脚本执行帧；反射失败则直接调用。"""
    executor = _get_online_executor()
    if executor is None:
        return fn(*args)
    import __builtin__ as _b
    _b._mcp_online_fn = fn
    _b._mcp_online_args = args
    _b._mcp_online_result = None
    _b._mcp_online_exc = None
    try:
        inner = (
            "import __builtin__ as _b\n"
            "try:\n"
            "    _b._mcp_online_result = _b._mcp_online_fn(*_b._mcp_online_args)\n"
            "except BaseException as _e:\n"
            "    _b._mcp_online_exc = _e\n"
        )
        executor.ExecuteSource(inner)
        if _b._mcp_online_exc is not None:
            raise _b._mcp_online_exc
        return _b._mcp_online_result
    finally:
        for _n in ("_mcp_online_fn", "_mcp_online_args",
                   "_mcp_online_result", "_mcp_online_exc"):
            try:
                delattr(_b, _n)
            except Exception:
                pass


def _ensure_online_project(project):
    """按路径复用已打开的工程；换了工程就先关旧的再开新的。"""
    if not project:
        raise Exception(u"在线调试需要 project 路径")
    norm = _norm_path(project)
    if ONLINE.get(u"prj") is not None and ONLINE.get(u"project") == norm:
        return ONLINE[u"prj"], ONLINE[u"target"]
    if ONLINE.get(u"connected"):
        raise Exception(u"当前已在线连接；先 ino_connect(action='disconnect') 再换工程。")
    if ONLINE.get(u"prj") is not None:
        _close_online_project()
    prj = open_project(project)
    ONLINE[u"project"] = norm
    ONLINE[u"prj"] = prj
    try:
        target = _target_app(prj)
    except Exception:
        _close_online_project()
        raise
    ONLINE[u"target"] = target
    log(u"online project opened: %s" % project)
    return prj, target


def _stack_empty(exc):
    """CODESYS 在非英文界面会把 Stack empty 本地化成中文，两种都要认。"""
    text = u"%s" % exc
    return (u"stack empty" in text.lower()) or (u"堆栈为空" in text)


def _flat_text(value):
    """把多行异常压成一行，避免工具只显示最后一行的半句话。"""
    text = u"%s" % value
    return u" ".join(text.replace(u"\r", u" ").replace(u"\n", u" ").split())


def _ensure_online_app(target):
    app = ONLINE.get(u"app")
    if app is not None:
        return app
    if not hasattr(se, u"online"):
        raise Exception(u"当前 InoProShop 不提供 scriptengine.online（需要 V3 SP14+）。")
    try:
        app = se.online.create_online_application(target)
    except Exception as exc:
        if not _stack_empty(exc):
            raise Exception(
                u"create_online_application 失败：%s。"
                u"模拟器先开仿真；真机先确认设备的网关/IP 已设置。" % _flat_text(exc))
        log(u"create_online_application Stack empty/堆栈为空; retry via ExecuteSource")
        app = _with_executor(se.online.create_online_application, target)
    if app is None:
        raise Exception(u"create_online_application 返回 None。")
    ONLINE[u"app"] = app
    return app


def _online_state(app):
    if not hasattr(app, u"application_state"):
        return None
    try:
        return u"%s" % _with_executor(lambda: app.application_state)
    except Exception:
        return None


def _online_login(app, opt_name):
    """opt_name: Try / Force / Never / Keep；失败抛异常。"""
    if ONLINE.get(u"connected"):
        _online_logout(True)
    if not hasattr(app, u"login"):
        raise Exception(u"Online application 不支持 login()。")
    opt = None
    if hasattr(se, u"OnlineChangeOption"):
        try:
            opt = getattr(se.OnlineChangeOption, opt_name)
        except Exception:
            opt = None
    try:
        if opt is None:
            _with_executor(app.login)
        else:
            _with_executor(app.login, opt, False)
    except Exception as exc:
        ONLINE[u"connected"] = False
        raise Exception(u"login(%s) 失败：%s" % (opt_name, _flat_text(exc)))
    ONLINE[u"connected"] = True
    return opt


def _set_device_address(prj, ip, gateway):
    """设置网关/IP，并尽量把地址解析成 Network/Block-Driver 节点形式。"""
    if not ip:
        return None
    device = None
    try:
        for child in prj.get_children(True):
            if hasattr(child, u"set_gateway_and_address"):
                device = child
                break
    except Exception:
        device = None
    if device is None:
        raise Exception(u"工程里没有支持 set_gateway_and_address 的设备。")
    gw = gateway or u"Gateway-1"
    try:
        device.set_gateway_and_address(gw, ip)
    except Exception as exc:
        if _stack_empty(exc):
            _with_executor(device.set_gateway_and_address, gw, ip)
        else:
            raise
    node_addr = _resolve_device_address(prj)
    return {
        u"ip": ip,
        u"gateway": gw,
        u"node_address": node_addr,
        u"device": u"%s" % getattr(device, "get_name", lambda: u"?")()
    }


def _resolve_device_address(prj):
    """网关扫描，把 IP 形式换成登录层路由用的节点地址；失败返回 None。"""
    device = None
    try:
        for child in prj.get_children(True):
            if hasattr(child, u"set_gateway_and_address") and hasattr(child, u"get_gateway"):
                device = child
                break
    except Exception:
        return None
    if device is None:
        return None
    try:
        gw_guid = device.get_gateway()
    except Exception:
        return None
    if gw_guid is None or not hasattr(se, u"online"):
        return None
    target_gw = None
    try:
        for g in se.online.gateways:
            try:
                if g.guid == gw_guid:
                    target_gw = g
                    break
            except Exception:
                continue
    except Exception:
        return None
    if target_gw is None:
        return None
    try:
        nodes = list(target_gw.perform_network_scan())
    except Exception as exc:
        log(u"network scan failed: %s" % exc)
        return None
    if not nodes:
        log(u"network scan returned 0 nodes")
        return None
    target = nodes[0]
    if len(nodes) > 1:
        hint = u""
        for attr in (u"get_device_identification", u"get_device_id"):
            if hasattr(device, attr):
                try:
                    hint = (u"%s" % getattr(device, attr)()).lower()
                    break
                except Exception:
                    continue
        if hint:
            for n in nodes:
                dn = (u"%s" % getattr(n, "device_name", u"")).lower()
                if dn and dn in hint:
                    target = n
                    break
    addr = getattr(target, u"address", None)
    if not addr:
        return None
    try:
        device.set_gateway_and_address(target_gw.name, addr)
    except Exception as exc:
        log(u"set resolved address failed: %s" % exc)
        return None
    return u"%s" % addr


def _read_one(app, path):
    try:
        val = _with_executor(app.read_value, path)
    except Exception:
        if path.startswith(u"Application."):
            val = _with_executor(app.read_value, path[len(u"Application."):])
        else:
            raise
    info = {u"path": path}
    # val.value 与 val.type 分开取：部分版本/包装只有 value，没有 .type 属性
    try:
        info[u"value"] = val.value
    except Exception:
        info[u"value"] = val
    try:
        info[u"type"] = u"%s" % val.type
    except Exception:
        pass
    try:
        info[u"raw"] = u"%s" % val
    except Exception:
        info[u"raw"] = repr(val)
    # CODESYS 的 STRING/WSTRING 在线值带字面量首尾引号（STRING 单引号、WSTRING 双引号）；
    # 用 value_text 给出已验证去壳的文本，原 value/raw 保持原样以兼容旧调用方。
    # 无 type 时按整串首尾引号识别（避免把数字/BOOL 误认）；有 type 时按 STRING 类型。
    vtype = (u"%s" % info.get(u"type", u"")).upper()
    vraw = info.get(u"value")
    quoted = None
    if isinstance(vraw, basestring):
        q = None
        if len(vraw) >= 2 and vraw[0] == u"\"" and vraw[-1] == u"\"":
            q = u"\""
        elif len(vraw) >= 2 and vraw[0] == u"'" and vraw[-1] == u"'":
            q = u"'"
        if q is not None and (u"STRING" in vtype or not vtype):
            quoted = True
            info[u"value_text"] = vraw[1:-1]
            info[u"quoted"] = True
        elif u"STRING" in vtype:
            quoted = False
            info[u"value_text"] = vraw
            info[u"quoted"] = False
        else:
            # 有明确 type（非 STRING）或普通数字/BOOL/枚举 token：不吞，退回原值
            info[u"quoted"] = False
    return info


def _online_connected_app():
    app = ONLINE.get(u"app")
    if not ONLINE.get(u"connected") or app is None:
        raise Exception(
            u"尚未在线连接：先 ino_connect(action='connect', project=...) "
            u"或 ino_download(...) 登录。")
    return app


def _online_status():
    app = ONLINE.get(u"app")
    return {
        u"connected": bool(ONLINE.get(u"connected")),
        u"project": ONLINE.get(u"project"),
        u"application": u"%s" % getattr(ONLINE.get(u"target"), "get_name", lambda: u"")()
        if ONLINE.get(u"target") is not None else None,
        u"state": _online_state(app) if app is not None else None,
        u"ip": ONLINE.get(u"ip"),
        u"gateway": ONLINE.get(u"gateway"),
        u"online_api": hasattr(se, u"online"),
    }


def op_online(prj, job):
    """在线调试：connect / disconnect / status / download / read / write / monitor。"""
    action = (job.get(u"action") or u"status").lower()
    project = job.get(u"project") or ONLINE.get(u"project")
    if action == u"status":
        return _online_status()

    if action == u"disconnect":
        warn = _online_disconnect(True)
        out = {u"connected": False, u"project": project}
        if warn:
            out[u"warning"] = warn
        return out

    if action in (u"connect", u"download"):
        prj, target = _ensure_online_project(project)
        addr = _set_device_address(prj, job.get(u"ip"), job.get(u"gateway"))
        if addr:
            ONLINE[u"ip"] = addr.get(u"ip")
            ONLINE[u"gateway"] = addr.get(u"gateway")
        app = _ensure_online_app(target)
        if action == u"connect":
            if ONLINE.get(u"connected"):
                return _online_status()
            _online_login(app, u"Try")
            return {
                u"connected": True,
                u"project": project,
                u"application": u"%s" % getattr(target, "get_name", lambda: u"?")()
                ,
                u"state": _online_state(app),
                u"address": addr,
                u"mode": u"try",
            }
        # download
        mode = (job.get(u"mode") or u"auto").lower()
        used = mode
        fallback = False
        if mode == u"auto":
            try:
                _online_login(app, u"Try")
                used = u"try"
            except Exception:
                _online_login(app, u"Force")
                used = u"force"
                fallback = True
        elif mode == u"full":
            _online_login(app, u"Force")
            used = u"force"
        elif mode == u"online_change":
            _online_login(app, u"Never")
            used = u"never"
        elif mode == u"keep":
            _online_login(app, u"Keep")
            used = u"keep"
        else:
            raise Exception(u"未知 download mode=%s（auto / online_change / full / keep）" % mode)
        boot = False
        boot_err = None
        if hasattr(app, u"create_boot_application"):
            try:
                _with_executor(app.create_boot_application)
                boot = True
            except Exception as exc:
                boot_err = u"%s" % exc
                log(u"create_boot_application failed: %s" % exc)
        return {
            u"connected": True,
            u"project": project,
            u"application": u"%s" % getattr(target, "get_name", lambda: u"?")()
            ,
            u"state": _online_state(app),
            u"mode": used,
            u"requested_mode": mode,
            u"fallback_to_force": fallback,
            u"boot_application": boot,
            u"boot_error": boot_err,
            u"address": addr,
        }

    app = _online_connected_app()

    if action in (u"read", u"write", u"monitor"):
        if not project:
            raise Exception(u"%s 需要 project 路径" % action)
        want = _norm_path(project)
        current = ONLINE.get(u"project")
        if current != want:
            raise Exception(
                u"当前登录的工程是 %s，不是 %s；先 ino_connect(action='disconnect') 再连目标工程。"
                % (current or u"<未连接>", want))

    if action == u"read":
        path = job.get(u"path")
        if not path:
            raise Exception(u"read 需要 path（如 GVL_Main.xRun）")
        info = _read_one(app, path)
        info[u"application"] = u"%s" % getattr(ONLINE.get(u"target"), "get_name", lambda: u"?")()
        return info

    if action == u"write":
        path = job.get(u"path")
        if not path:
            raise Exception(u"write 需要 path")
        if u"value" not in job:
            raise Exception(u"write 需要 value")
        value = job.get(u"value")
        if isinstance(value, bool):
            text = u"TRUE" if value else u"FALSE"
        elif isinstance(value, (int, float)):
            text = u"%s" % value
        else:
            text = u"%s" % value
        write_mode = (u"%s" % (job.get(u"write_mode") or u"force")).lower()
        if write_mode not in (u"force", u"write"):
            raise Exception(u"write_mode 只能是 force / write（收到 %s）" % write_mode)
        if write_mode == u"write" and hasattr(app, u"set_prepared_value") and hasattr(app, u"write_prepared_values"):
            # 非强制「写入值」：PLC 程序可以在后续周期写回该变量（如按钮位自复位）。
            _with_executor(app.set_prepared_value, path, text)
            _with_executor(app.write_prepared_values)
            method = u"set_prepared_value+write_prepared_values"
            forced = False
        elif hasattr(app, u"set_prepared_value") and hasattr(app, u"force_prepared_values"):
            _with_executor(app.set_prepared_value, path, text)
            _with_executor(app.force_prepared_values)
            method = u"set_prepared_value+force"
            forced = True
        elif hasattr(app, u"write_value"):
            _with_executor(app.write_value, path, text)
            method = u"write_value"
            forced = False
        elif hasattr(app, u"write"):
            _with_executor(app.write, path, text)
            method = u"write"
            forced = False
        else:
            raise Exception(u"Online application 不支持写变量（没有 set_prepared_value / write_value / write）。")
        unforced = False
        unforce_err = None
        if job.get(u"unforce") and forced:
            if hasattr(app, u"set_unforce_value"):
                try:
                    _with_executor(app.set_unforce_value, path)
                    unforced = True
                except Exception as exc:
                    unforce_err = u"%s" % exc
            else:
                unforce_err = u"该版本没有 set_unforce_value"
        readback = None
        try:
            readback = _read_one(app, path)
        except Exception:
            readback = None
        return {
            u"path": path,
            u"value": text,
            u"method": method,
            u"write_mode": write_mode,
            u"forced": forced and not unforced,
            u"unforced": unforced,
            u"unforce_error": unforce_err,
            u"readback": readback,
            u"application": u"%s" % getattr(ONLINE.get(u"target"), "get_name", lambda: u"?")()
            ,
        }

    if action == u"monitor":
        variables = [u"%s" % x for x in (job.get(u"variables") or [])]
        if not variables:
            raise Exception(u"monitor 需要 variables 列表")
        try:
            duration = int(job.get(u"duration_ms") or 5000)
        except Exception:
            duration = 5000
        duration = max(100, min(60000, duration))
        try:
            interval = int(job.get(u"interval_ms") or 100)
        except Exception:
            interval = 100
        interval = max(10, interval)
        try:
            max_samples = int(job.get(u"max_samples") or 500)
        except Exception:
            max_samples = 500
        max_samples = max(1, min(2000, max_samples))
        samples = []
        errors = 0
        started = time.time()
        deadline = started + duration / 1000.0
        truncated = False
        while time.time() < deadline:
            t_ms = int(round((time.time() - started) * 1000))
            _frame_started = time.time()
            values = {}
            frame_ok = True
            for path in variables:
                try:
                    values[path] = _read_one(app, path).get(u"value")
                except Exception as exc:
                    frame_ok = False
                    values[path] = u"<error: %s>" % exc
            frame_cost_ms = int(round((time.time() - _frame_started) * 1000))
            samples.append({u"t_ms": t_ms, u"frame_ms": frame_cost_ms, u"values": values})
            errors = 0 if frame_ok else errors + 1
            if len(samples) >= max_samples:
                truncated = True
                break
            if errors >= 5:
                break
            elapsed = time.time() - started
            next_at = len(samples) * (interval / 1000.0)
            nap = next_at - elapsed
            if nap > 0:
                time.sleep(nap)
        actual = int(round((time.time() - started) * 1000))
        if len(samples) >= 2:
            span = samples[-1][u"t_ms"] - samples[0][u"t_ms"]
            actual_interval_ms = int(round(float(span) / (len(samples) - 1)))
        else:
            actual_interval_ms = None
        frame_costs = [s.get(u"frame_ms") for s in samples if s.get(u"frame_ms") is not None]
        max_frame_ms = max(frame_costs) if frame_costs else None
        avg_frame_ms = int(round(float(sum(frame_costs)) / len(frame_costs))) if frame_costs else None
        warnings = []
        slow = []
        if actual_interval_ms is not None and actual_interval_ms > interval:
            slow.append(u"实际采样周期 %sms" % actual_interval_ms)
        if max_frame_ms is not None and max_frame_ms > interval:
            slow.append(u"单帧耗时峰值 %sms" % max_frame_ms)
        if slow:
            warnings.append(u"%s 大于请求的 interval_ms=%sms：capture 低于请求节拍，样本可能被拉长；短脉冲请在 PLC 做边沿计数。" % (u"、".join(slow), interval))
        if errors:
            warnings.append(u"最后一帧有读取失败（%s 次全失败提前结束）" % errors)
        return {
            u"application": u"%s" % getattr(ONLINE.get(u"target"), "get_name", lambda: u"?")()
            ,
            u"variables": variables,
            u"samples": samples,
            u"sample_count": len(samples),
            u"duration_ms_requested": duration,
            u"duration_ms_actual": actual,
            u"interval_ms": interval,
            u"actual_interval_ms": actual_interval_ms,
            u"avg_frame_ms": avg_frame_ms,
            u"max_frame_ms": max_frame_ms,
            u"truncated": truncated,
            u"consecutive_errors": errors,
            u"warnings": warnings,
        }

    raise Exception(u"未知 online action=%s（status/connect/disconnect/download/read/write/monitor）" % action)


def _eval_value(value):
    if value is None or isinstance(value, (bool, int, float, basestring)):
        return value
    try:
        return u"%s" % value
    except Exception:
        return repr(value)


def op_eval(prj, job):
    """在常驻 IDE 的主线程脚本上下文里执行任意 Python，返回 result / RESULT。"""
    code = job.get(u"code") or u""
    if not code.strip():
        raise Exception(u"eval 需要 code")
    g = dict(globals())
    g[u"__name__"] = u"__ino_eval__"
    g[u"se"] = se
    g[u"result"] = None
    g[u"RESULT"] = None
    g[u"ONLINE"] = ONLINE
    g[u"open_project"] = open_project
    loc = {}
    system_exit = False
    try:
        exec code in g, loc
    except SystemExit:
        system_exit = True
    out = loc.get(u"result", g.get(u"result"))
    if out is None:
        out = loc.get(u"RESULT", g.get(u"RESULT"))
    return {
        u"result": _eval_value(out),
        u"result_type": type(out).__name__,
        u"system_exit": system_exit,
        u"names": sorted([x for x in loc.keys() if not x.startswith(u"_")]),
    }


OPS = {
    u"read": op_read,
    u"template": op_template,
    u"frame": op_frame,
    u"write": op_write,
    u"build": op_build,
    u"scaffold": op_scaffold,
    u"netcfg": op_netcfg,
    u"devices": op_devices,
    u"settasks": op_settasks,
    u"export": op_export,
    u"online": op_online,
    u"eval": op_eval,
}

# 不需要打开工程的作业（设备仓库是全局的）
PROJECTLESS_OPS = (u"devices",)




# ---------------------------------------------------------------- 统一入口


def open_project(project):
    """打开工程：常驻 IDE 里尽量用 NoUpdates|SilentMode，避免升级/提示框卡住主线程。"""
    flags = None
    try:
        flags = se.VersionUpdateFlags.NoUpdates | se.VersionUpdateFlags.SilentMode
    except Exception:
        flags = None
    if flags is not None:
        try:
            return projects.open(project, update_flags=flags)
        except TypeError:
            log(u"open(update_flags=) 不支持，退回 projects.open(path)")
        except Exception:
            raise
    return projects.open(project)


def execute(op, project, job):
    """执行一条作业并返回 data（不写 result.json、不关 IDE；异常向上抛）。"""
    op = u"%s" % op
    job = dict(job or {})
    job[u"op"] = op
    if project:
        job[u"project"] = project
    log(u"=== %s %s" % (op, project))
    handler = OPS.get(op)
    if handler is None:
        raise Exception(u"未知作业 op=%s（可选：%s）" % (op, u", ".join(sorted(OPS.keys()))))
    # online/eval 自己管理工程生命周期：online 要一直保持登录态与工程句柄，
    # eval 是逃生口，允许调用方自己 se.projects.open。两条路径都不能走
    # 下面「open → handler → finally close」的通用流程。
    if op == u"online":
        return handler(None, job)
    if op == u"eval":
        return handler(None, job)
    if ONLINE.get(u"connected"):
        raise Exception(
            u"当前还在线连接中（%s）；先 ino_connect(action='disconnect') 再跑 %s。"
            % (ONLINE.get(u"project"), op))
    if ONLINE.get(u"prj") is not None:
        # 上一次 connect 失败后残留的工程句柄，先清掉，避免 projects.open 冲突
        _close_online_project()
    if op in PROJECTLESS_OPS:
        return handler(None, job)
    if not project:
        raise Exception(u"作业 %s 需要 project 路径" % op)
    prj = open_project(project)
    log(u"opened")
    try:
        return handler(prj, job)
    finally:
        try:
            prj.close()
        except Exception:
            log(u"close failed")

# 0.3.0: module parent / package task merge (lib_stamp probe)

# -*- coding: utf-8 -*-
"""new_template: 按型号生成「最小可编译」模板工程（IronPython 2.7，跑在 InoProShop 里）。

机制（2026-11-11 实测）：
  * 脚本层有裸全局 `device_repository`（ScriptDeviceRepository）；
  * `device_repository.create_device_identification(type, id, version)` 造 IDeviceId；
  * 打开一份底稿工程（默认 templates\_base\base.project），对根设备调用 `dev.update(ident, "")` 即「更换设备型号」；
  * 存盘后重开复核 id，确认真的落盘。

用法（PowerShell）：
  $exe = "C:\Inovance Control\InoProShop\CODESYS\Common\InoProShop.exe"
  Start-Process $exe -ArgumentList '--profile="InoProShop(V1.9.1.6)"','--runscript="<INO_MCP_ROOT>\server\new_template.py"'
  结果看 new_template_result.json / new_template.log

作业文件 new_template_job.json：
  {
    "out_root": "<INO_MCP_ROOT>\\templates",
    "base":     "<INO_MCP_ROOT>\\templates\\_base\\base.project",
    "jobs": [
      {"name": "AC703", "type": 4102, "id": "10f4 0818", "version": "3.5.11.51"},
      {"name": "AM521", "type": 4102, "id": "10f4 0051", "version": "3.5.11.50"}
    ]
  }

`base` 是一份中性的最小工程（当前 = AC703 模板的副本，放在 templates\_base\），
不依赖任何用户工程；生成时只是「复制底稿 → 换设备 → 存盘」。

型号三元组怎么找：
  C:\Inovance Control\InoProShop\CODESYS\Repository\Devices\\<type>\\<id>\\<version>\\device.xml
  目录名就是三元组；device.xml 里的 <DeviceInfo><Name> 是型号名。
"""
import io
import json
import os
import shutil
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
JOB_PATH = os.path.join(HERE, "new_template_job.json")
RESULT_PATH = os.path.join(HERE, "new_template_result.json")
LOG_PATH = os.path.join(HERE, "new_template.log")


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


def root_device(p):
    for c in p.get_children(False):
        try:
            if c.is_device:
                return c
        except Exception:
            pass
    return None


def ident_tuple(ident):
    out = {}
    for attr in ("type", "id", "version"):
        try:
            out[attr] = getattr(ident, attr)
        except Exception:
            out[attr] = None
    return out


def read_job():
    f = io.open(JOB_PATH, "r", encoding="utf-8")
    try:
        return json.loads(f.read())
    finally:
        f.close()


def write_result(payload):
    f = io.open(RESULT_PATH, "w", encoding="utf-8")
    try:
        f.write(unicode(json.dumps(payload, ensure_ascii=False, indent=2)))
    finally:
        f.close()


def main():
    log(u"")
    log(u"=== new_template %s ===" % time.ctime())
    try:
        job = read_job()
    except Exception:
        log(u"read job !! %s" % last_exc())
        write_result({"ok": False, "error": "cannot read new_template_job.json"})
        return

    out_root = job.get("out_root", r"<INO_MCP_ROOT>\templates")
    base = job.get("base", r"<INO_MCP_ROOT>\templates\_base\base.project")
    log(u"base = %s (exists=%s)" % (base, os.path.exists(base)))
    log(u"out_root = %s" % out_root)

    try:
        repo = device_repository
    except Exception:
        log(u"device_repository !! %s" % last_exc())
        write_result({"ok": False, "error": "device_repository not available"})
        return

    results = []
    for j in job.get("jobs", []):
        name = j.get("name")
        item = {"name": name, "ok": False}
        try:
            ident = repo.create_device_identification(int(j["type"]), unicode(j["id"]),
                                                      unicode(j["version"]))
            item["device_id"] = ident_tuple(ident)
            log(u"%s target %s" % (name, item["device_id"]))

            outdir = os.path.join(out_root, name)
            if not os.path.isdir(outdir):
                os.makedirs(outdir)
            dst = os.path.join(outdir, u"%s.project" % name)
            if os.path.exists(dst):
                os.remove(dst)
            shutil.copyfile(base, dst)
            item["path"] = dst
            log(u"%s copied -> %s (%s bytes)" % (name, dst, os.path.getsize(dst)))

            p = projects.open(dst)
            dev = root_device(p)
            log(u"%s root device = %r" % (name, dev.get_name() if dev is not None else None))
            if dev is None:
                raise RuntimeError("no root device in base project")
            dev.update(ident, u"")
            item["applied_in_mem"] = ident_tuple(dev.get_device_identification())
            p.save()
            p.close()

            p2 = projects.open(dst)
            d2 = root_device(p2)
            got = ident_tuple(d2.get_device_identification())
            p2.close()
            item["on_disk"] = got
            item["ok"] = (got.get("id") == unicode(j["id"])
                          and got.get("version") == unicode(j["version"])
                          and str(got.get("type")) == str(j["type"]))
            log(u"%s on-disk %s -> ok=%s" % (name, got, item["ok"]))
        except Exception:
            item["error"] = last_exc()
            log(u"%s !! %s" % (name, item["error"]))
        results.append(item)

    ok_all = all(r.get("ok") for r in results) if results else False
    write_result({"ok": ok_all, "templates": results})
    log(u"=== new_template end ok=%s ===" % ok_all)


main()
try:
    system.exit()
except Exception:
    pass

# -*- coding: utf-8 -*-
"""IronPython 2.7 —— 一次性作业入口（headless 通道）。

服务端把 runner.py + runner_lib.py + job.json 放进同一个作业目录，然后：
    InoProShop.exe --profile="..." --runscript="<job_dir>/runner.py"

op 实现在 runner_lib.py 里；常驻通道 watcher.py 复用同一套实现。
"""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import runner_lib as R


def main():
    R.bind(globals())
    R.set_paths(HERE)
    job = R.load_job()
    op = job.get(u"op", u"read")
    R.log(u"=== %s %s" % (op, job.get(u"project")))
    if op in R.PROJECTLESS_OPS:
        data = R.OPS[op](None, job)
    else:
        prj = R.open_project(job[u"project"])
        R.log(u"opened")
        try:
            data = R.OPS[op](prj, job)
        finally:
            try:
                prj.close()
            except Exception:
                R.log(u"close failed")
    R.save_result({u"ok": True, "data": data})
    R.log(u"done")


try:
    main()
except Exception:
    msg = traceback.format_exc()
    try:
        R.log(u"FATAL %s" % msg.splitlines()[-1])
    except Exception:
        pass
    try:
        R.save_result({u"ok": False, "error": msg})
    except Exception:
        pass

try:
    R.system.exit()
except Exception:
    pass

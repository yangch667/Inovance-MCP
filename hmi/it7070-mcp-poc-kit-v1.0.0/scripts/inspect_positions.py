import os, sys, json
from pathlib import Path
from itpeasy.backend.file.codec import NativeSqliteCodec
from itpeasy.qt.datastream import parse_property_stream
path=Path(sys.argv[1])
codec=NativeSqliteCodec()
with codec.open_working_db(path, write=False) as con:
    rows=con.execute('SELECT Id,ScreenId,Name,ClassName,Data FROM Screen WHERE ScreenId=1 ORDER BY Id').fetchall()
    for rid,sid,name,cls,data in rows:
        props=parse_property_stream(bytes(data), qt_major=4)
        d={p.key:p for p in props}
        def val(k):
            p=d.get(k); return None if p is None else repr(p.value)
        print(json.dumps({'id':rid,'name':name,'cls':cls,'len':len(data),'keys':[p.key for p in props],'pos':val('pos'),'sceneBoundingRect':val('sceneBoundingRect'),'geometry':val('geometry'),'rect':val('rect')},ensure_ascii=False))
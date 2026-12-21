import sys, os, json, sqlite3, shutil, hashlib
from pathlib import Path
from itpeasy.backend.file.codec import NativeSqliteCodec
from itpeasy.backend.file.project.components import rewrite_widget_position
from itpeasy.qt.datastream import parse_property_stream
src=Path(sys.argv[1]).resolve()
dx=float(sys.argv[2]); dy=float(sys.argv[3])
tmp=src.with_name(src.name+'.posfix.tmp')
if tmp.exists(): tmp.unlink()
codec=NativeSqliteCodec()
changes=[]
with codec.open_working_db(src, out=tmp, write=True, force=True) as con:
    rows=con.execute('SELECT Id,Name,ClassName,Data FROM Screen WHERE ScreenId=1 ORDER BY Id').fetchall()
    print('rows',len(rows))
    for rid,name,cls,data in rows:
        old=bytes(data); props=parse_property_stream(old,qt_major=4); d={p.key:p.value for p in props}
        if 'pos' not in d: raise SystemExit('no pos on '+name)
        x,y=d['pos']; nx,ny=x+dx,y+dy
        new=rewrite_widget_position(old,x=nx,y=ny,qt_major=4)
        con.execute('UPDATE Screen SET Data=? WHERE Id=? AND ScreenId=1',(sqlite3.Binary(new),rid))
        changes.append({'id':rid,'name':name,'class':cls,'old_pos':[x,y],'new_pos':[nx,ny],'old_len':len(old),'new_len':len(new)})
    con.commit()
    bad=con.execute('PRAGMA integrity_check').fetchall(); print('integrity',bad[:1])
pre=src.read_bytes(); sha_pre=hashlib.sha256(pre).hexdigest()
shutil.copy2(src, src.with_name(src.name+'.preposfix.bak'))
os.replace(tmp,src)
sha_post=hashlib.sha256(src.read_bytes()).hexdigest()
print(json.dumps({'src':str(src),'dx':dx,'dy':dy,'sha_before':sha_pre,'sha_after':sha_post,'changes':changes[:4],'count':len(changes)},ensure_ascii=False,indent=1))
with codec.open_working_db(src, write=False) as con2:
    ok=con2.execute('PRAGMA integrity_check').fetchall(); print('post_integrity',ok[:1])
    check=[]
    for rid,name,cls,data in con2.execute('SELECT Id,Name,ClassName,Data FROM Screen WHERE ScreenId=1 ORDER BY Id').fetchall():
        d={p.key:p.value for p in parse_property_stream(bytes(data),qt_major=4)}; check.append((name,tuple(d['pos'])))
    print('post_positions',json.dumps(check,ensure_ascii=False))
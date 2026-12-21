import json, sys
from pathlib import Path
from mcp_probe import McpSession, ART, LOG

def main():
    tag, spec_path = sys.argv[1], sys.argv[2]
    spec = json.loads(Path(spec_path).read_text(encoding='utf-8'))
    s = McpSession('mcp-' + tag)
    results = []
    try:
        results.append({'method':'initialize','resp':s.init()})
        for i, op in enumerate(spec):
            if op.get('list_tools'):
                tl = s.send('tools/list'); results.append({'method':'tools/list','count':len(tl['result']['tools'])}); continue
            txt, iserr, raw = s.call_text(op['name'], op.get('args', {}))
            results.append({'index':i,'name':op['name'],'isError':iserr,'text':txt})
            print(f"[{i}] {op['name']} isError={iserr} chars={len(txt)}")
            if op.get('print_chars', 1400): print(txt[:op.get('print_chars', 1400)])
    finally:
        s.close()
    (LOG / f'ops-{tag}.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__': main()
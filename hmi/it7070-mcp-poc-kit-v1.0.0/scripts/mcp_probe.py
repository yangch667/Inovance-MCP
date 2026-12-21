import json, os, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / '.venv' / 'Scripts' / 'python.exe'
DATA = ROOT / 'itpeasy-data'
ART = ROOT / 'artifacts'
LOG = ROOT / 'logs'

class McpSession:
    def __init__(self, tag):
        env = os.environ.copy()
        env['ITP_DATA_DIR'] = str(DATA)
        env['PYTHONIOENCODING'] = 'utf-8'
        env['PYTHONUTF8'] = '1'
        self.errlog = open(LOG / f'{tag}.stderr.log', 'w', encoding='utf-8')
        self.p = subprocess.Popen([str(PY), '-m', 'itpeasy', 'mcp'], cwd=str(ROOT), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', bufsize=1)
        self.next_id = 1
        def drain():
            for ln in self.p.stderr:
                self.errlog.write(ln); self.errlog.flush()
        self.th = threading.Thread(target=drain, daemon=True); self.th.start()
    def send(self, method, params=None):
        rid = self.next_id; self.next_id += 1
        msg = {'jsonrpc':'2.0','id':rid,'method':method}
        if params is not None: msg['params'] = params
        self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + '\n'); self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line: raise RuntimeError('MCP server stdout closed; stderr log=' + str(self.errlog.name))
        obj = json.loads(line)
        if obj.get('id') != rid: raise RuntimeError(f'id mismatch {rid} -> {obj}')
        return obj
    def notify(self, method, params=None):
        msg = {'jsonrpc':'2.0','method':method}
        if params is not None: msg['params'] = params
        self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + '\n'); self.p.stdin.flush()
    def init(self):
        r = self.send('initialize', {'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'dsh-it7070-poc','version':'0.1'}})
        self.notify('notifications/initialized')
        return r
    def call_text(self, name, arguments=None):
        r = self.send('tools/call', {'name':name, 'arguments':arguments or {}})
        if 'error' in r: raise RuntimeError(json.dumps(r['error'], ensure_ascii=False))
        out = r.get('result', {})
        texts = [c.get('text','') for c in out.get('content', []) if c.get('type')=='text']
        return '\n'.join(texts), out.get('isError', False), r
    def close(self):
        try: self.p.stdin.close()
        except Exception: pass
        try: self.p.wait(timeout=5)
        except Exception: self.p.kill()
        self.errlog.close()

def main():
    s = McpSession('mcp-probe')
    try:
        init = s.init(); print('INIT', json.dumps(init, ensure_ascii=False)[:800])
        tl = s.send('tools/list'); tools = tl['result']['tools']
        (ART/'mcp-tools.json').write_text(json.dumps(tools, ensure_ascii=False, indent=2), encoding='utf-8')
        print('TOOLS', len(tools))
        for t in tools:
            print(t['name'], '-', (t.get('description') or '').splitlines()[0][:140])
        txt, err, full = s.call_text('itp_doctor', {'probe_bridge':False})
        (ART/'mcp-doctor-response.txt').write_text(txt, encoding='utf-8')
        print('DOCTOR via MCP isError=', err, 'chars=', len(txt))
        try:
            j = json.loads(txt); print('doctor summary', j.get('ok'), j.get('itp',{}).get('profile',{}).get('status'), j.get('file_backend',{}).get('ready'))
        except Exception as e: print('doctor text prefix', txt[:500])
    finally: s.close()

if __name__ == '__main__': main()
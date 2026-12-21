#!/usr/bin/env python
"""Repeat the IT7070 PoC: MCP rebuild -> R8 position fix -> compile -> scripted clicks."""
from __future__ import annotations
import argparse, hashlib, json, os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
os.environ['ITP_DATA_DIR'] = str(ROOT / 'itpeasy-data')
os.environ['PYTHONIOENCODING'] = 'utf-8'
os.environ['PYTHONUTF8'] = '1'
from mcp_probe import McpSession
def save_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding='utf-8')
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tag', default='local1', help='fresh run name (ASCII letters/digits/_/-)')
    ap.add_argument('--out-dir', default=None, help='fresh output directory; default: work/IT7070_PoC_<tag>')
    args = ap.parse_args()
    tag = args.tag
    if not tag or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in tag):
        raise SystemExit('--tag must be a simple ASCII name using letters/digits/_/- only')
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (ROOT / 'work' / ('IT7070_PoC_' + tag)).resolve()
    if out_dir.exists(): raise SystemExit(f'refusing existing out_dir: {out_dir}')
    tagdir = ROOT / 'artifacts' / ('verify-' + tag)
    tagdir.mkdir(parents=True, exist_ok=False)
    base = ROOT / 'artifacts' / 'IT7070_PoC.baseline' / 'IT7070_PoC.hmiproj'
    spec = ROOT / 'artifacts' / 'poc-spec.json'
    print('[1/4] MCP initialize + tools/list + itp_hmiproj_rebuild', flush=True)
    s = McpSession('mcp-' + tag)
    try:
        init = s.init()
        tl = s.send('tools/list')
        tool_names = [t['name'] for t in tl['result']['tools']]
        txt, err, raw = s.call_text('itp_hmiproj_rebuild', {'spec': str(spec), 'base_project': str(base), 'out_dir': str(out_dir), 'force': False})
        if err: raise RuntimeError(txt)
        rebuild = json.loads(txt)
        save_json(ROOT / 'logs' / ('ops-' + tag + '-rebuild.json'), {'initialize': init, 'tool_count': len(tool_names), 'tools': tool_names, 'result': rebuild})
        assert rebuild.get('widgets_created') == 18 and rebuild.get('events_created') == 3, rebuild.get('warnings')
        project = Path(rebuild['out_project'])
        print('      tools=%d widgets=%d events=%d -> %s' % (len(tool_names), rebuild['widgets_created'], rebuild['events_created'], project))
        print('[2/4] patch precompile widget pos by +800,+480', flush=True)
        pr = subprocess.run([sys.executable, str(SCRIPTS / 'patch_positions.py'), str(project), '800', '480'], capture_output=True, text=True, encoding='utf-8')
        (ROOT / 'logs' / ('patch-' + tag + '.log')).write_text(pr.stdout + ('\nSTDERR\n' + pr.stderr if pr.stderr else ''), encoding='utf-8')
        if pr.returncode != 0: raise RuntimeError(pr.stderr or pr.stdout)
        print(pr.stdout.splitlines()[2] if len(pr.stdout.splitlines()) > 2 else pr.stdout[:300])
        print('[3/4] MCP itp_hmiproj_verify: hidden compile + simulator clicks', flush=True)
        steps = [
            {'name':'initial','action':'capture'},
            {'name':'click_write_123','action':'click','x':138,'y':336,'wait_s':1.0},
            {'name':'after_write_123','action':'capture'},
            {'name':'click_reset_42','action':'click','x':304,'y':336,'wait_s':1.0},
            {'name':'after_reset_42','action':'capture'},
            {'name':'click_toggle_run','action':'click','x':532,'y':336,'wait_s':1.0},
            {'name':'after_toggle_run','action':'capture'},
            {'name':'click_toggle_run_again','action':'click','x':532,'y':336,'wait_s':1.0},
            {'name':'after_toggle_run_again','action':'capture'},
        ]
        args_v = {'project_dir': str(out_dir), 'auto_compile': True, 'force_compile': True, 'compile_timeout_s': 120, 'run_simulator': True, 'steps': steps, 'screen_size': [800,480], 'output_dir': str(tagdir), 'window_timeout_s': 30, 'settle_seconds': 5, 'inline_images': False}
        txt, err, raw = s.call_text('itp_hmiproj_verify', args_v)
        if err: raise RuntimeError(txt)
        verify = json.loads(txt)
        save_json(ROOT / 'logs' / ('ops-' + tag + '-verify.json'), {'initialize': init, 'tools_list_count': len(tool_names), 'call': txt, 'parsed': verify})
    finally:
        s.close()
    print('      compile=%s elapsed=%ss simulator=%s reacted=%s' % (verify.get('compile',{}).get('status'), verify.get('compile',{}).get('elapsed_s'), verify.get('status'), verify.get('reacted_count')))
    print('[4/4] record evidence', flush=True)
    result = {'version':'itpeasy 0.7.9 / InoTouchPad V1R8C01SPC0Beta / IT7070E 800x480','out_dir':str(out_dir),'project':str(project),'tools':len(tool_names),'rebuild':{'widgets_created':18,'events_created':3,'screens_created':1},'patch':{'dx':800,'dy':480,'widget_rows':19},'compile':verify.get('compile',{}).get('status'),'simulator_status':verify.get('status'),'reacted_count':verify.get('reacted_count'),'steps':[{'name':z.get('name'),'action':z.get('action'),'reacted':z.get('reacted'),'diff_ratio':z.get('diff_ratio'),'screenshot_path':z.get('screenshot_path')} for z in verify.get('steps',[])],'hashes':{}}
    for f in sorted(tagdir.glob('*.png')): result['hashes'][f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    save_json(ROOT / 'artifacts' / ('repro-' + tag + '-summary.json'), result)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    print('[check] Now run: ' + sys.executable + ' ' + str(SCRIPTS / 'check_result.py') + ' --tag ' + tag, flush=True)
    ok = verify.get('status') == 'passed' and verify.get('reacted_count') == 4 and (verify.get('compile') or {}).get('status') == 'compiled'
    raise SystemExit(0 if ok else 2)
if __name__ == '__main__': main()
import io, sys, os, tempfile, threading, json, base64, importlib, time, urllib.request, urllib.error, socket, ast
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.dont_write_bytecode = True
repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# syntax check all py files
bad = []
for dp, ds, fs in os.walk(repo):
    ds[:] = [d for d in ds if d not in ('.git', '__pycache__')]
    for f in fs:
        if f.endswith('.py'):
            p = os.path.join(dp, f)
            try: ast.parse(io.open(p, encoding='utf-8').read())
            except SyntaxError as e: bad.append((os.path.relpath(p, repo), str(e)[:100]))
print('python syntax errors:', bad if bad else 'none')
sys.path.insert(0, repo + '/libs'); sys.path.insert(0, repo + '/services/tf_bridge')
tmp = tempfile.mkdtemp(prefix='cqtest_')
def redir(p):
    try: s = os.fspath(p)
    except TypeError: return p
    if isinstance(s, str) and s.replace('/', '\\').lower().startswith('d:\\longjiang'):
        return os.path.join(tmp, s.replace('/', '\\')[len('D:\\LongJiang'):].lstrip('\\'))
    return p
import builtins, auth as _auth
_auth.STATE = os.path.join(tmp, 'state', 'auth')
_o, _m = builtins.open, os.makedirs
builtins.open = lambda *a, **k: _o(*((redir(a[0]),) + a[1:]), **k)
os.makedirs = lambda *a, **k: _m(*((redir(a[0]),) + a[1:]), **k)
import bridge
bridge.STATE = os.path.join(tmp, 'state'); bridge.CLIENT_JOBS = os.path.join(tmp, 'state', 'client_jobs.jsonl'); bridge.CLIENT_RESULTS_DIR = os.path.join(tmp, 'state', 'client_results')
bridge.CMDFILE = os.path.join(tmp, 'state', 'bot_cmd.jsonl'); bridge.OUTFILE = os.path.join(tmp, 'state', 'bot_out.jsonl'); bridge.UIFILE = os.path.join(tmp, 'state', 'bot_ui.json')
bridge.TOKEN_FILE = os.path.join(tmp, 'none'); bridge.BRIDGE_TOKEN = 'testtok'
from http.server import ThreadingHTTPServer
srv = ThreadingHTTPServer(('127.0.0.1', 0), bridge.Handler); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
def call(path, method='GET', body=None, token='testtok'):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=data, method=method, headers={'X-Bot-Token': token, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
ok = True
def check(name, cond, extra=''):
    global ok; ok = ok and bool(cond); print(('PASS ' if cond else 'FAIL ') + name, str(extra)[:110])
code, raw = call('/ui'); j = json.loads(raw); check('/ui advertises client_pipeline', code == 200 and j.get('client_pipeline') is True, raw[:120])
wf = {'3': {'class_type': 'KSampler', 'inputs': {'seed': 1}}, '4': {'class_type': 'CheckpointLoaderSimple', 'inputs': {'ckpt_name': 'dream.safetensors'}}}
code, raw = call('/client/gen', 'POST', {'workflow': wf, 'prompt': 'a cat', 'negative': 'lowres', 'text': '正向提示词：a cat', 'client_id': 'cangqiong-web'}); j = json.loads(raw); cid = j.get('cmd_id')
check('/client/gen queues workflow command', code == 200 and j.get('ok') and cid, raw[:140])
try:
    lines = [json.loads(l) for l in _o(os.path.join(tmp, 'state', 'bot_cmd.jsonl'), encoding='utf-8') if l.strip()]
except Exception as e:
    lines = []
cmd = lines[-1] if lines else {}
check('queued command carries workflow + source', cmd.get('kind') == 'gen' and cmd.get('source') == 'client_comfyui' and cmd.get('workflow', {}).get('3', {}).get('class_type') == 'KSampler' and cmd.get('id') == cid, {k: cmd.get(k) for k in ('kind', 'source', 'cmd_id')})
code, raw = call('/client/gen', 'POST', {'prompt': 'no wf'}); check('/client/gen rejects missing workflow', code == 400, raw[:100])
code, raw = call('/client/gen', 'POST', {'workflow': wf}, token='bad'); check('/client/gen enforces token', code == 401, str(code))
code, raw = call('/client/status'); j = json.loads(raw); check('/client/status still reports no server inference', code == 200 and j.get('server_side_inference') is False, raw[:120])
# ---- rate limiting: /client/gen shares the generation rate bucket with /gen (non-local clients only) ----
bridge._hits.clear(); bridge._bans.clear(); bridge._violations.clear()
class _FakeH:
    def __init__(self):
        self.client_address = ('203.0.113.9', 5555)
        self.headers = {}
        self.path = '/client/gen'
res = []
for i in range(bridge.RATE_GEN[0] + 1):
    res.append(bridge.rate_check(_FakeH(), '/client/gen')[0])
check('rate_check counts /client/gen in the generation bucket', res.count(True) == bridge.RATE_GEN[0] and res[-1] is False, {'allowed': res.count(True), 'limit': bridge.RATE_GEN[0]})
check('rate_check /gen and /client/gen share one bucket', bridge.rate_check(_FakeH(), '/gen')[0] is False, 'same bucket enforced')
class _LocalH(_FakeH):
    def __init__(self):
        self.client_address = ('127.0.0.1', 5555); self.headers = {}; self.path = '/client/gen'
check('loopback still exempt from rate limiting', all(bridge.rate_check(_LocalH(), '/client/gen')[0] for _ in range(50)), 'local exempt')
# ---- queue cap: when MAX_PENDING_GEN unfinished gen commands exist, /client/gen returns 429 queue_full ----
import time as _time
def _count_gen_lines():
    try:
        return sum(1 for l in _o(bridge.CMDFILE, encoding='utf-8') if '"kind": "gen"' in l)
    except Exception:
        return 0
_start_gen = _count_gen_lines()
while _count_gen_lines() - _start_gen < bridge.MAX_PENDING_GEN:
    code, raw = call('/client/gen', 'POST', {'workflow': {'3': {'class_type': 'KSampler', 'inputs': {}}}, 'text': 'fill', 'prompt': 'fill'})
    if code != 200: break
check('queue fills up to MAX_PENDING_GEN', bridge.pending_gen_count() >= bridge.MAX_PENDING_GEN, {'pending': bridge.pending_gen_count(), 'max': bridge.MAX_PENDING_GEN})
code, raw = call('/client/gen', 'POST', {'workflow': {'3': {'class_type': 'KSampler', 'inputs': {}}}, 'text': 'overflow', 'prompt': 'overflow'})
jq = json.loads(raw)
check('/client/gen returns 429 queue_full when queue is full', code == 429 and jq.get('error') == 'queue_full' and jq.get('retry_after') == 5, {'code': code, 'body': jq})
code, raw = call('/gen', 'POST', {'text': 'overflow2'})
check('/gen also rejected while queue full (shared cap)', code == 429 and b'queue_full' in raw, {'code': code})
# drain: mark all pending gen commands as done -> /client/gen accepted again
import json as _json
for _l in _o(bridge.CMDFILE, encoding='utf-8').read().splitlines():
    if '"kind": "gen"' in _l:
        try:
            _o2 = _json.loads(_l)
            bridge._append_out({'cmd_id': _o2.get('id'), 'kind': 'gen_done', 'text': 'test drain'})
        except Exception: pass
check('queue drains after gen_done', bridge.pending_gen_count() == 0, bridge.pending_gen_count())
code, raw = call('/client/gen', 'POST', {'workflow': {'3': {'class_type': 'KSampler', 'inputs': {}}}, 'text': 'after drain', 'prompt': 'after drain'})
check('/client/gen accepted again after queue drains', code == 200 and b'ok' in raw, {'code': code})
# ---- workflow size cap on /client/gen (same 512 KB limit as /client/submit) ----
big_wf = {'1': {'class_type': 'CLIPTextEncode', 'inputs': {'text': 'x' * (600 * 1024)}}}
code, raw = call('/client/gen', 'POST', {'workflow': big_wf, 'text': 'too big', 'prompt': 'too big'})
check('/client/gen rejects oversized workflow (413 workflow_too_large)', code == 413 and b'workflow_too_large' in raw, {'code': code, 'body': raw[:100]})
try:
    _lines_after_big = [l for l in _o(bridge.CMDFILE, encoding='utf-8') if 'too big' in l]
except Exception:
    _lines_after_big = []
check('oversized /client/gen command is not queued', len(_lines_after_big) == 0, len(_lines_after_big))

# ---- /stop: server execution place stop path queues a stop command for the plugin (plugin cancels its queue/running workflow) ----
bridge._hits.clear(); bridge._bans.clear(); bridge._violations.clear()
# 起一个本地 mock ComfyUI 承接 /interrupt 与 /queue（不替换全局 urlopen，避免影响测试客户端自身）
from http.server import BaseHTTPRequestHandler as _BH, ThreadingHTTPServer as _THS
_calls = []
class _ComfyStopMock(_BH):
    def log_message(self, *a): pass
    def _ok(self):
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', '2'); self.end_headers(); self.wfile.write(b'{}')
    def do_POST(self):
        ln = int(self.headers.get('Content-Length') or 0); body = self.rfile.read(ln) if ln else b''
        _calls.append((self.path, body[:60]))
        self._ok()
_mock_srv = _THS(('127.0.0.1', 0), _ComfyStopMock); _mock_port = _mock_srv.server_address[1]
threading.Thread(target=_mock_srv.serve_forever, daemon=True).start()
_orig_comfy = bridge.COMFY
bridge.COMFY = 'http://127.0.0.1:%d' % _mock_port
# /stop 仅对已登录用户开放（匿名返回 403）；测试里模拟一个已登录用户
_orig_resolve = bridge._auth.resolve
bridge._auth.resolve = lambda tok: {'name': 'tester', 'perm': '终梦', 'anon': False}
try:
    _before = len([l for l in _o(bridge.CMDFILE, encoding='utf-8') if '"kind": "stop"' in l]) if os.path.exists(bridge.CMDFILE) else 0
    code, raw = call('/stop', 'POST', {})
    js = json.loads(raw)
    _after = [json.loads(l) for l in _o(bridge.CMDFILE, encoding='utf-8') if '"kind": "stop"' in l]
    check('/stop returns ok with interrupt/clear detail', code == 200 and js.get('ok') is True and js.get('detail', {}).get('interrupt') == 200 and js.get('detail', {}).get('clear') == 200, {'code': code, 'body': js})
    check('stop command queued for plugin (cancels server-side queue/running workflow)', len(_after) - _before == 1 and _after[-1].get('kind') == 'stop', _after[-1] if _after else None)
    check('/stop forwards interrupt + clear to ComfyUI', any(p == '/interrupt' for p, _ in _calls) and any(p == '/queue' and b'clear' in b for p, b in _calls), _calls[:4])
finally:
    bridge.COMFY = _orig_comfy
    bridge._auth.resolve = _orig_resolve
    _mock_srv.shutdown()
# 匿名用户调用 /stop 应被拒绝（403 forbidden），且不写入 stop 命令
code, raw = call('/stop', 'POST', {}, token='testtok')
check('/stop requires login (anon -> 403 forbidden)', code == 403 and b'forbidden' in raw, {'code': code, 'body': raw[:80]})
# ---- /out delivers plugin-written receipts (gen_done with images) to the polling page ----
bridge._append_out({'cmd_id': 'plugin-wf-1', 'kind': 'gen_progress', 'text': '已提交客户端工作流到 ComfyUI'})
bridge._append_out({'cmd_id': 'plugin-wf-1', 'kind': 'gen_done', 'text': '客户端工作流完成', 'images': ['1798324588_out_0001.png']})
code, raw = call('/out?since=0&cid=test-page-1')
jo = json.loads(raw)
kinds = [it.get('kind') for it in jo.get('items', [])]
done_items = [it for it in jo.get('items', []) if it.get('kind') == 'gen_done']
check('/out delivers plugin gen_done receipts with images', code == 200 and 'gen_progress' in kinds and any(it.get('cmd_id') == 'plugin-wf-1' and it.get('images') == ['1798324588_out_0001.png'] for it in done_items), {'kinds': kinds[-4:], 'done': done_items[-1] if done_items else None})
code2, raw2 = call('/out?since=0&cid=test-page-2')
jo2 = json.loads(raw2)
check('/out is per-client: second client receives the same receipts independently', code2 == 200 and any(it.get('kind') == 'gen_done' and it.get('cmd_id') == 'plugin-wf-1' for it in jo2.get('items', [])), len(jo2.get('items', [])))

srv.shutdown()
print('ALL OK' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)

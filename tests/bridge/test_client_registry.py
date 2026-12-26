import io, sys, os, tempfile, threading, json, base64, importlib, time, urllib.request, urllib.error, socket
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.dont_write_bytecode = True
repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, repo + '/libs'); sys.path.insert(0, repo + '/services/tf_bridge')
tmp = tempfile.mkdtemp(prefix='cqtest_')
import builtins
_open = builtins.open
# bridge module-level constants are fixed to D:\LongJiang; monkeypatch STATE paths after import by redirecting opens/makedirs under D:\LongJiang to tmp
def redir(p):
    try: s = os.fspath(p)
    except TypeError: return p
    if isinstance(s, str) and s.replace('/', '\\').lower().startswith('d:\\longjiang'):
        return os.path.join(tmp, s.replace('/', '\\')[len('D:\\LongJiang'):].lstrip('\\'))
    return p
import auth as _auth
# redirect inside auth module constants
for name in ('STATE',):
    setattr(_auth, name, os.path.join(tmp, 'state', 'auth'))
for fn, n in ((builtins.open, 1), (os.makedirs, 1)):
    def make(fn, n):
        def w(*a, **k):
            a = tuple(redir(x) if i < n else x for i, x in enumerate(a))
            return fn(*a, **k)
        return w
    if fn is builtins.open: builtins.open = make(fn, 1)
    else: os.makedirs = make(fn, 1)
import bridge
bridge.STATE = os.path.join(tmp, 'state')
bridge.CLIENT_JOBS = os.path.join(tmp, 'state', 'client_jobs.jsonl')
bridge.CLIENT_RESULTS_DIR = os.path.join(tmp, 'state', 'client_results')
bridge.TOKEN_FILE = os.path.join(tmp, 'no_token')
bridge.BRIDGE_TOKEN = 'testtok'
from http.server import ThreadingHTTPServer
srv = ThreadingHTTPServer(('127.0.0.1', 0), bridge.Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
def call(path, method='GET', body=None, token='testtok'):
    url = f'http://127.0.0.1:{port}{path}'
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={'X-Bot-Token': token, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
ok = True
def check(name, cond, extra=''):
    global ok
    ok = ok and bool(cond)
    print(('PASS ' if cond else 'FAIL ') + name, extra)
# 1. status
code, raw = call('/client/status')
j = json.loads(raw); check('GET /client/status', code == 200 and j.get('server_side_inference') is False and j.get('client_jobs') == 0, raw[:120])
# 2. submit without workflow -> 400
code, raw = call('/client/submit', 'POST', {'prompt': 'x'})
check('submit rejects empty workflow', code == 400 and b'bad_workflow' in raw, raw[:100])
# 3. submit valid workflow
wf = {'3': {'class_type': 'KSampler', 'inputs': {'seed': 1}}, '4': {'class_type': 'CheckpointLoaderSimple', 'inputs': {'ckpt_name': 'dream.safetensors'}}}
code, raw = call('/client/submit', 'POST', {'kind': 'image', 'prompt': 'a cat', 'negative': 'lowres', 'workflow': wf, 'width': 768, 'height': 1024, 'steps': 20, 'cfg': 7, 'seed': 1, 'model': 'dream.safetensors', 'comfy_url': 'http://127.0.0.1:8188', 'client': 'cangqiong-web'})
j = json.loads(raw); jid = j.get('id'); check('submit stores workflow snapshot', code == 200 and j.get('ok') and jid and jid.startswith('cl-') and j.get('status') == 'client_done', raw[:160])
# 4. unauthorized without token
code, raw = call('/client/status', token='wrong')
check('token enforced', code == 401, str(code))
# 5. result upload + download
png = base64.b64encode(b'\x89PNG\r\n\x1a\nfakepngdata').decode()
code, raw = call('/client/result', 'POST', {'job_id': 'p1', 'image': 'data:image/png;base64,' + png})
j = json.loads(raw); check('upload client result', code == 200 and j.get('ok') and j.get('file') == 'p1.png', raw[:120])
code, raw = call('/client/result/p1.png')
check('download client result', code == 200 and raw.startswith(b'\x89PNG'), str(code) + ' ' + repr(raw[:16]))
# 6. jobs list
code, raw = call('/client/jobs'); j = json.loads(raw)
check('jobs list contains snapshot', code == 200 and len(j.get('jobs', [])) == 1 and j['jobs'][0]['workflow']['3']['class_type'] == 'KSampler' and j['jobs'][0]['source'] == 'client_comfyui', raw[:200])
# 7. result with too-large / empty
code, raw = call('/client/result', 'POST', {'job_id': 'x', 'image': ''})
check('empty image rejected', code == 400, raw[:80])
# 8. traversal attempt on result route
code, raw = call('/client/result/..%2F..%2Fetc%2Fpasswd')
check('result route blocks traversal', code == 404, str(code))
# 9. /cangqiong serves unified product (apps/cangqiong/web/cangqiong.html) with token injected
code, raw = call('/cangqiong')
check('GET /cangqiong serves unified build', code == 200 and b'__TOKEN__' not in raw and b'testtok' in raw and b'CQClientPipeline' in raw and b'navMore' in raw, str(code) + ' len=' + str(len(raw)))
# 10. /plan3d still works
code, raw = call('/plan3d')
check('GET /plan3d still serves', code == 200 and b'__TOKEN__' not in raw, str(code))
# 10b. image validation: non-image bytes and bad base64 are rejected; JPEG gets sniffed content-type
code, raw = call('/client/result', 'POST', {'job_id': 'bad1', 'image': base64.b64encode(b'<script>alert(1)</script>').decode()})
check('non-image bytes rejected (not_an_image)', code == 400 and b'not_an_image' in raw, raw[:100])
code, raw = call('/client/result', 'POST', {'job_id': 'bad2', 'image': 'data:image/png;base64,@@@notbase64@@@'})
check('invalid base64 rejected', code == 400 and b'bad_image' in raw, raw[:100])
jpg = b'\xff\xd8\xff\xe0' + b'\x00' * 24
code, raw = call('/client/result', 'POST', {'job_id': 'photo', 'image': 'data:image/jpeg;base64,' + base64.b64encode(jpg).decode()})
jf = json.loads(raw); check('JPEG upload accepted', code == 200 and jf.get('file') == 'photo.png', raw[:100])
code, raw = call('/client/result/photo.png')
check('JPEG served with sniffed image/jpeg + nosniff', code == 200 and raw[:3] == b'\xff\xd8\xff', {'code': code, 'len': len(raw)})
def call_h(path, method='GET', body=None, token='testtok'):
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=(json.dumps(body).encode() if body is not None else None), method=method, headers={'X-Bot-Token': token, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
code_h, hdr_h, raw_h = call_h('/client/result/photo.png')
check('result download has nosniff + sandbox CSP headers', code_h == 200 and hdr_h.get('X-Content-Type-Options') == 'nosniff' and 'sandbox' in (hdr_h.get('Content-Security-Policy') or '') and hdr_h.get('Content-Type') == 'image/jpeg', {k: hdr_h.get(k) for k in ('Content-Type', 'X-Content-Type-Options', 'Content-Security-Policy')})
code, raw = call('/client/result/photo.png', token='wrong')
check('result download requires token', code == 401, str(code))
# 10c. submit validation: oversized workflow rejected (413), numeric fields clamped/sanitised
big = {'1': {'class_type': 'CLIPTextEncode', 'inputs': {'text': 'x' * (600 * 1024)}}}
code, raw = call('/client/submit', 'POST', {'workflow': big})
check('oversized workflow snapshot rejected (413 workflow_too_large)', code == 413 and b'workflow_too_large' in raw, {'code': code, 'body': raw[:100]})
code, raw = call('/client/submit', 'POST', {'workflow': {'3': {'class_type': 'KSampler', 'inputs': {}}}, 'prompt': 'bounds', 'width': '999999', 'height': -5, 'steps': 'abc', 'cfg': 1e9, 'seed': '123.7'})
jb = json.loads(raw)
jobs_now = json.loads(call('/client/jobs')[1])['jobs']
last = [x for x in jobs_now if x.get('prompt') == 'bounds'][-1]
check('numeric fields clamped: width<=16384, height>=16, steps non-numeric->None, cfg<=100, seed int', last.get('width') == 16384 and last.get('height') == 16 and last.get('steps') is None and last.get('cfg') == 100.0 and last.get('seed') == 124, {k: last.get(k) for k in ('width', 'height', 'steps', 'cfg', 'seed')})
code, raw = call('/client/submit', 'POST', {'workflow': {'3': {'class_type': 'KSampler', 'inputs': {}}}, 'prompt': 'bools', 'width': True, 'cfg': float('nan')})
jobs_now = json.loads(call('/client/jobs')[1])['jobs']
last2 = [x for x in jobs_now if x.get('prompt') == 'bools'][-1]
check('bool / NaN numeric fields dropped to None', last2.get('width') is None and last2.get('cfg') is None, {k: last2.get(k) for k in ('width', 'cfg')})
# 10d. /client/jobs query param robustness: non-numeric limit/offset fall back to defaults, oversized limit clamped, huge offset -> empty list
code, raw = call('/client/jobs?limit=abc&offset=xyz'); jq = json.loads(raw)
check('/client/jobs invalid limit/offset falls back to defaults', code == 200 and jq.get('total', 0) >= 3 and len(jq.get('jobs', [])) == jq.get('total'), {'code': code, 'total': jq.get('total'), 'len': len(jq.get('jobs', []))})
code, raw = call('/client/jobs?limit=99999'); jq = json.loads(raw)
check('/client/jobs oversized limit clamped (still returns available rows)', code == 200 and len(jq.get('jobs', [])) == jq.get('total') and jq.get('total', 0) >= 3, {'code': code, 'len': len(jq.get('jobs', [])), 'total': jq.get('total')})
code, raw = call('/client/jobs?offset=999'); jq = json.loads(raw)
check('/client/jobs offset beyond total returns empty list', code == 200 and jq.get('jobs') == [] and jq.get('total', 0) >= 3, {'code': code, 'jobs': jq.get('jobs'), 'total': jq.get('total')})
# 11. retention: job registry keeps only the latest 200 entries; pagination works; results pruned to 100
for i in range(215):
    bridge.append_client_job({'prompt': 'p%d' % i, 'workflow': {'1': {'class_type': 'X'}}})
allj = bridge._client_jobs_all()
check('job registry capped at 200 entries', len(allj) == 200 and allj[-1]['prompt'] == 'p214' and allj[0]['prompt'] == 'p15', {'count': len(allj), 'first': allj[0]['prompt'], 'last': allj[-1]['prompt']})
code, raw = call('/client/jobs?limit=10&offset=0'); j = json.loads(raw)
check('/client/jobs pagination: limit/offset/total', code == 200 and j.get('total') == 200 and len(j.get('jobs', [])) == 10 and j['jobs'][-1]['prompt'] == 'p214', {'total': j.get('total'), 'len': len(j.get('jobs', []))})
code, raw = call('/client/jobs?limit=10&offset=10'); j2 = json.loads(raw)
check('/client/jobs pagination: second window', code == 200 and j2['jobs'][-1]['prompt'] == 'p204', {'last': j2['jobs'][-1]['prompt']})
code, raw = call('/client/status'); js = json.loads(raw)
check('/client/status reports total registered jobs', code == 200 and js.get('client_jobs') == 200 and len(js.get('latest', [])) == 5, {'client_jobs': js.get('client_jobs')})
# 用独立子目录验证清理逻辑（不受前面 /client/result 上传文件的影响）
_old_dir = bridge.CLIENT_RESULTS_DIR
bridge.CLIENT_RESULTS_DIR = os.path.join(tmp, 'prune_test')
os.makedirs(bridge.CLIENT_RESULTS_DIR, exist_ok=True)
for i in range(105):
    bridge.save_client_result('job%03d' % i, b'\x89PNG' + bytes([i % 256]) * 16)
    try: os.utime(os.path.join(bridge.CLIENT_RESULTS_DIR, 'job%03d.png' % i), (1000 + i, 1000 + i))
    except Exception: pass
removed = bridge.prune_client_results(100)
left = sorted(os.listdir(bridge.CLIENT_RESULTS_DIR))
bridge.CLIENT_RESULTS_DIR = _old_dir
check('result registry pruned to latest 100 files', removed == 5 and len(left) == 100 and left[0] == 'job005.png', {'removed': removed, 'left': len(left), 'oldest': left[0] if left else ''})
srv.shutdown()
print('ALL OK' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)

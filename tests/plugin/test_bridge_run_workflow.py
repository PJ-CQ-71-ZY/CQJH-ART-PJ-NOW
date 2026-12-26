import ast, asyncio, base64, io, json, os, sys, threading, tempfile, time, types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
pp = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'plugins', 'astrbot_plugin_SDGen', 'main.py')
src = io.open(pp, encoding='utf-8').read()
tree = ast.parse(src)
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SDGenerator')
m = next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == '_bridge_run_workflow')
method_src = ast.get_source_segment(src, m)
# ---- mock ComfyUI ----
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
state = {'prompt': None, 'polls': 0, 'interrupted': False}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, obj):
        b = json.dumps(obj).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        ln = int(self.headers.get('Content-Length') or 0); body = self.rfile.read(ln) if ln else b''
        if self.path == '/prompt': state['prompt'] = json.loads(body); return self._json({'prompt_id': 'pid-1'})
        if self.path == '/interrupt': state['interrupted'] = True; return self._json({'ok': True})
        self.send_response(404); self.end_headers()
    def do_GET(self):
        if self.path.startswith('/history/pid-1'):
            state['polls'] += 1
            if state['polls'] < 2: return self._json({})
            return self._json({'pid-1': {'status': {'status_str': 'success'}, 'outputs': {'9': {'images': [{'filename': 'out_0001.png', 'subfolder': '', 'type': 'output'}]}}}})
        if self.path.startswith('/view?'):
            self.send_response(200); self.send_header('Content-Type', 'image/png'); self.send_header('Content-Length', str(len(PNG))); self.end_headers(); self.wfile.write(PNG); return
        self.send_response(404); self.end_headers()
srv = ThreadingHTTPServer(('127.0.0.1', 0), H); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp(prefix='cqplug_')
emitted = []
class Fake:
    BRIDGE_DIR = tmp
    def __init__(self):
        self.config = {'webui_api': f'http://127.0.0.1:{port}'}
        self._stop_ids = set(); self._running_cmd = ''
    def _bridge_emit(self, payload): emitted.append(payload)
ns = {'asyncio': asyncio, 'logger': types.SimpleNamespace(info=lambda *a: None, error=lambda *a: None)}
exec(method_src, ns)
Fake._bridge_run_workflow = ns['_bridge_run_workflow']
async def main():
    f = Fake()
    wf = {'3': {'class_type': 'KSampler', 'inputs': {'seed': 7}}, '4': {'class_type': 'CheckpointLoaderSimple', 'inputs': {'ckpt_name': 'dream.safetensors'}}}
    prog = []
    await f._bridge_run_workflow(wf, 'cid-1', lambda s: prog.append(s))
    return wf, prog
wf, prog = asyncio.run(main())
srv.shutdown()
ok = True
def check(name, cond, extra=''):
    global ok; ok = ok and bool(cond); print(('PASS ' if cond else 'FAIL ') + name, str(extra)[:160])
check('workflow posted to comfy /prompt', state['prompt'] and state['prompt'].get('prompt', {}).get('4', {}).get('inputs', {}).get('ckpt_name') == 'dream.safetensors', state['prompt'] and list(state['prompt'].keys()))
check('polled history until ready', state['polls'] >= 2, state['polls'])
done = [e for e in emitted if e.get('kind') == 'gen_done']
check('emits gen_done with saved image', len(done) == 1 and len(done[0].get('images', [])) == 1 and done[0]['images'][0].endswith('out_0001.png'), emitted)
saved = os.path.join(tmp, 'bot_images', done[0]['images'][0]) if done else ''
check('image bytes written from /view', bool(saved) and os.path.isfile(saved) and open(saved, 'rb').read() == PNG, saved)
check('progress emitted', len(prog) >= 1, prog)

# ---- error path: ComfyUI returns status_str=error ----
class HErr(H):
    def do_GET(self):
        if self.path.startswith('/history/pid-1'):
            return self._json({'pid-1': {'status': {'status_str': 'error', 'messages': ['execution_error: CUDA OOM']}, 'outputs': {}}})
        return super().do_GET()
srv2 = ThreadingHTTPServer(('127.0.0.1', 0), HErr); port2 = srv2.server_address[1]
threading.Thread(target=srv2.serve_forever, daemon=True).start()
emitted.clear(); state['polls'] = 0
class FakeErr(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': f'http://127.0.0.1:{port2}'}
FakeErr._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_err():
    f = FakeErr(); await f._bridge_run_workflow(wf, 'cid-err', lambda s: None); return f
f_err = asyncio.run(main_err())
srv2.shutdown()
errs = [e for e in emitted if e.get('kind') == 'gen_error']
check('comfy execution error -> gen_error (no gen_done)', len(errs) == 1 and 'CUDA OOM' in errs[0].get('text', '') and not any(e.get('kind') == 'gen_done' for e in emitted), emitted)
check('running_cmd cleared after error', f_err._running_cmd == '', repr(f_err._running_cmd))
# ---- error path: comfy unreachable -> gen_error ----
emitted.clear()
class FakeDown(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': 'http://127.0.0.1:1'}
FakeDown._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_down():
    f = FakeDown(); await f._bridge_run_workflow(wf, 'cid-down', lambda s: None); return f
f_down = asyncio.run(main_down())
errs = [e for e in emitted if e.get('kind') == 'gen_error']
check('comfy unreachable -> gen_error', len(errs) == 1 and '生成失败' in errs[0].get('text', ''), emitted)
check('running_cmd cleared after unreachable', f_down._running_cmd == '', repr(f_down._running_cmd))
# ---- empty workflow rejected before any HTTP ----
emitted.clear()
async def main_empty():
    f = Fake(); await f._bridge_run_workflow({}, 'cid-empty', lambda s: None)
asyncio.run(main_empty())
errs = [e for e in emitted if e.get('kind') == 'gen_error']
check('empty workflow -> gen_error', len(errs) == 1 and '工作流为空' in errs[0].get('text', ''), emitted)
# ---- stop path: cid in _stop_ids during polling -> interrupt + cancelled ----
emitted.clear(); state['polls'] = 0; state['interrupted'] = False
class HFakeSlow(H):
    def do_GET(self):
        if self.path.startswith('/history/pid-1'):
            state['polls'] += 1; return self._json({})
        return super().do_GET()
srv3 = ThreadingHTTPServer(('127.0.0.1', 0), HFakeSlow); port3 = srv3.server_address[1]
threading.Thread(target=srv3.serve_forever, daemon=True).start()
class FakeStop(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': f'http://127.0.0.1:{port3}'}; self._stop_ids = {'cid-stop'}
FakeStop._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_stop():
    f = FakeStop(); await asyncio.wait_for(f._bridge_run_workflow(wf, 'cid-stop', lambda s: None), 15); return f
f_stop = asyncio.run(main_stop())
srv3.shutdown()
canc = [e for e in emitted if e.get('kind') == 'gen_error' and '取消' in e.get('text', '')]
check('stop during polling -> interrupt sent + cancelled', state['interrupted'] and len(canc) == 1, {'interrupted': state['interrupted'], 'emitted': emitted})
check('stop clears _stop_ids and running_cmd', 'cid-stop' not in f_stop._stop_ids and f_stop._running_cmd == '', {'ids': list(f_stop._stop_ids), 'running': f_stop._running_cmd})
# ---- error path: /prompt returns no prompt_id ----
emitted.clear()
class HNoPid(H):
    def do_POST(self):
        ln = int(self.headers.get('Content-Length') or 0); self.rfile.read(ln) if ln else b''
        if self.path == '/prompt': return self._json({'error': 'invalid prompt'})
        return super().do_POST()
srv4 = ThreadingHTTPServer(('127.0.0.1', 0), HNoPid); port4 = srv4.server_address[1]
threading.Thread(target=srv4.serve_forever, daemon=True).start()
class FakeNoPid(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': f'http://127.0.0.1:{port4}'}
FakeNoPid._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_nopid():
    f = FakeNoPid(); await f._bridge_run_workflow(wf, 'cid-nopid', lambda s: None); return f
f_np = asyncio.run(main_nopid())
srv4.shutdown()
errs = [e for e in emitted if e.get('kind') == 'gen_error']
check('prompt rejected with error -> gen_error carrying error message', len(errs) == 1 and 'ComfyUI 拒绝工作流' in errs[0].get('text', '') and 'invalid prompt' in errs[0].get('text', '') and not any(e.get('kind') == 'gen_done' for e in emitted), emitted)
check('running_cmd cleared after missing prompt_id', f_np._running_cmd == '', repr(f_np._running_cmd))

# ---- error path: /prompt returns 200 but no prompt_id (and no error) ----
emitted.clear()
class HNoPid2(H):
    def do_POST(self):
        ln = int(self.headers.get('Content-Length') or 0); self.rfile.read(ln) if ln else b''
        if self.path == '/prompt': return self._json({'node_errors': {}})
        return super().do_POST()
srv4b = ThreadingHTTPServer(('127.0.0.1', 0), HNoPid2); port4b = srv4b.server_address[1]
threading.Thread(target=srv4b.serve_forever, daemon=True).start()
class FakeNoPid2(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': f'http://127.0.0.1:{port4b}'}
FakeNoPid2._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_nopid2():
    f = FakeNoPid2(); await f._bridge_run_workflow(wf, 'cid-nopid2', lambda s: None); return f
f_np2 = asyncio.run(main_nopid2())
srv4b.shutdown()
errs = [e for e in emitted if e.get('kind') == 'gen_error']
check('response without prompt_id -> gen_error (未返回 prompt_id)', len(errs) == 1 and '未返回 prompt_id' in errs[0].get('text', '') and f_np2._running_cmd == '', emitted)

# ---- error path: /view download fails -> gen_error, no partial gen_done ----
emitted.clear(); state['polls'] = 0
class HViewFail(H):
    def do_GET(self):
        if self.path.startswith('/view?'):
            self.send_response(500); self.send_header('Content-Length', '0'); self.end_headers(); return
        return super().do_GET()
srv5 = ThreadingHTTPServer(('127.0.0.1', 0), HViewFail); port5 = srv5.server_address[1]
threading.Thread(target=srv5.serve_forever, daemon=True).start()
class FakeViewFail(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': f'http://127.0.0.1:{port5}'}
FakeViewFail._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_viewfail():
    f = FakeViewFail(); await f._bridge_run_workflow(wf, 'cid-vf', lambda s: None); return f
f_vf = asyncio.run(main_viewfail())
srv5.shutdown()
errs = [e for e in emitted if e.get('kind') == 'gen_error']
check('/view failure -> gen_error, no gen_done', len(errs) == 1 and not any(e.get('kind') == 'gen_done' for e in emitted), emitted)
check('running_cmd cleared after /view failure', f_vf._running_cmd == '', repr(f_vf._running_cmd))

# ---- error path: /view returns 200 but non-image bytes (e.g. HTML error page) -> gen_error, nothing saved ----
emitted.clear(); state['polls'] = 0
class HViewHtml(H):
    def do_GET(self):
        if self.path.startswith('/view?'):
            body = b'<html>gateway error</html>'
            self.send_response(200); self.send_header('Content-Type', 'text/html'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body); return
        return super().do_GET()
srv7 = ThreadingHTTPServer(('127.0.0.1', 0), HViewHtml); port7 = srv7.server_address[1]
threading.Thread(target=srv7.serve_forever, daemon=True).start()
class FakeViewHtml(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': f'http://127.0.0.1:{port7}'}
FakeViewHtml._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_viewhtml():
    f = FakeViewHtml(); await f._bridge_run_workflow(wf, 'cid-vh', lambda s: None); return f
f_vh = asyncio.run(main_viewhtml())
srv7.shutdown()
errs = [e for e in emitted if e.get('kind') == 'gen_error']
check('non-image /view body -> gen_error (no gen_done, no file saved)', len(errs) == 1 and '不是有效图片' in errs[0].get('text', '') and not any(e.get('kind') == 'gen_done' for e in emitted), emitted)
import glob as _glob
saved_html = [x for x in _glob.glob(os.path.join(tmp, 'bot_images', '*')) if os.path.basename(x).endswith('out_0001.png') and os.path.getsize(x) != len(PNG)]
check('non-image /view body is not written to bot_images', len(saved_html) == 0 and f_vh._running_cmd == '', saved_html[:2])

# ---- error path: entry has no output images -> gen_error ----
emitted.clear(); state['polls'] = 0
class HNoImg(H):
    def do_GET(self):
        if self.path.startswith('/history/pid-1'):
            return self._json({'pid-1': {'status': {'status_str': 'success'}, 'outputs': {}}})
        return super().do_GET()
srv6 = ThreadingHTTPServer(('127.0.0.1', 0), HNoImg); port6 = srv6.server_address[1]
threading.Thread(target=srv6.serve_forever, daemon=True).start()
class FakeNoImg(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': f'http://127.0.0.1:{port6}'}
FakeNoImg._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_noimg():
    f = FakeNoImg(); await f._bridge_run_workflow(wf, 'cid-noimg', lambda s: None); return f
f_ni = asyncio.run(main_noimg())
srv6.shutdown()
errs = [e for e in emitted if e.get('kind') == 'gen_error']
check('no output images -> gen_error', len(errs) == 1 and '未产出图片' in errs[0].get('text', ''), emitted)
check('running_cmd cleared after no output', f_ni._running_cmd == '', repr(f_ni._running_cmd))
# ---- multiple output images: all saved, order preserved, both names reported ----
emitted.clear(); state['polls'] = 0
PNG_B = b'\x89PNG\r\n\x1a\n' + b'\x01' * 20
class HMulti(H):
    def do_GET(self):
        if self.path.startswith('/history/pid-1'):
            return self._json({'pid-1': {'status': {'status_str': 'success'}, 'outputs': {'9': {'images': [{'filename': 'out_0001.png', 'subfolder': '', 'type': 'output'}, {'filename': 'out_0002.png', 'subfolder': 'sub', 'type': 'output'}]}}}})
        if self.path.startswith('/view?'):
            if 'out_0002.png' in self.path:
                self.send_response(200); self.send_header('Content-Type', 'image/png'); self.send_header('Content-Length', str(len(PNG_B))); self.end_headers(); self.wfile.write(PNG_B); return
        return super().do_GET()
srv8 = ThreadingHTTPServer(('127.0.0.1', 0), HMulti); port8 = srv8.server_address[1]
threading.Thread(target=srv8.serve_forever, daemon=True).start()
class FakeMulti(Fake):
    def __init__(self):
        super().__init__(); self.config = {'comfy_url': f'http://127.0.0.1:{port8}'}
FakeMulti._bridge_run_workflow = ns['_bridge_run_workflow']
async def main_multi():
    f = FakeMulti(); await f._bridge_run_workflow(wf, 'cid-multi', lambda s: None); return f
f_m = asyncio.run(main_multi())
srv8.shutdown()
done = [e for e in emitted if e.get('kind') == 'gen_done']
imgs = done[0].get('images', []) if done else []
check('multiple outputs: one gen_done lists both images in order', len(done) == 1 and len(imgs) == 2 and imgs[0].endswith('out_0001.png') and imgs[1].endswith('out_0002.png'), imgs)
ok_bytes = len(imgs) == 2 and open(os.path.join(tmp, 'bot_images', imgs[0]), 'rb').read() == PNG and open(os.path.join(tmp, 'bot_images', imgs[1]), 'rb').read() == PNG_B
check('multiple outputs: each file saved with its own bytes', ok_bytes and f_m._running_cmd == '', imgs)
print('ALL OK' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)

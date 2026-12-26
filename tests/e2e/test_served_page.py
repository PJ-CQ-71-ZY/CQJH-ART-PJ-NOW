#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端冒烟：启动真实的桥接 HTTP 服务（bridge.Handler，随机端口、临时目录），
   让无头浏览器加载它托管的 /cangqiong 页面，并通过页面里的 api() 与同一桥接交互。

- 不触碰真实运行目录：与 tests/bridge 相同，把 D:\\LongJiang 重定向到临时目录；
- 出站网络被桩掉（只允许 127.0.0.1），验证页面加载不依赖外网；
- 需要 Node.js + playwright-core + Chromium，缺失时 SKIP（退出码 0）。
"""
import builtins
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(REPO, "libs"))
sys.path.insert(0, os.path.join(REPO, "services", "tf_bridge"))

TOKEN = "e2e-token-123"


def main():
    tmp = tempfile.mkdtemp(prefix="cq-e2e-")
    real_open, real_makedirs = builtins.open, os.makedirs

    def redir(p):
        try:
            s = os.fspath(p)
        except TypeError:
            return p
        if isinstance(s, str) and s.replace("/", "\\").lower().startswith("d:\\longjiang"):
            return os.path.join(tmp, s.replace("/", "\\")[len("D:\\LongJiang"):].lstrip("\\"))
        return p

    import auth as _auth
    _auth.STATE = os.path.join(tmp, "state", "auth")
    builtins.open = lambda *a, **k: real_open(*((redir(a[0]),) + a[1:]), **k)
    os.makedirs = lambda *a, **k: real_makedirs(*((redir(a[0]),) + a[1:]), **k)
    import bridge
    bridge.STATE = os.path.join(tmp, "state")
    bridge.CLIENT_JOBS = os.path.join(tmp, "state", "client_jobs.jsonl")
    bridge.CLIENT_RESULTS_DIR = os.path.join(tmp, "state", "client_results")
    bridge.CMDFILE = os.path.join(tmp, "state", "bot_cmd.jsonl")
    bridge.OUTFILE = os.path.join(tmp, "state", "bot_out.jsonl")
    bridge.UIFILE = os.path.join(tmp, "state", "bot_ui.json")
    bridge.TOKEN_FILE = os.path.join(tmp, "none")
    bridge.BRIDGE_TOKEN = TOKEN

    # 桩掉出站网络：只允许本机回环，验证页面加载完全不依赖外网
    import urllib.request as _u
    _orig = _u.urlopen

    def _guarded(req, *a, **k):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url.startswith("http://127.0.0.1") or url.startswith("http://localhost"):
            return _orig(req, *a, **k)
        raise OSError("outbound network blocked in e2e")

    _u.urlopen = _guarded

    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % port

    node = shutil.which("node")
    if not node:
        print("SKIP 未找到 node")
        srv.shutdown()
        return 0
    env = dict(os.environ)
    env.update({"E2E_BASE": base, "E2E_TOKEN": TOKEN})
    try:
        r = subprocess.run([node, os.path.join(HERE, "served_page_check.js")], env=env, capture_output=True, timeout=180)
        out = (r.stdout or b"").decode("utf-8", "replace")
        err = (r.stderr or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        out = ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace")
        err = ""
        r = type("R", (), {"returncode": 124})()
    srv.shutdown()
    if "未找到 playwright-core" in out or "未找到 playwright-core" in err:
        print("SKIP 缺少 playwright-core")
        return 0
    if "未找到 Chromium" in out or "未找到 Chromium" in err:
        print("SKIP 缺少 Chromium")
        return 0
    print(out.rstrip())
    if r.returncode != 0 and err.strip():
        print(err[-800:])
    return 0 if r.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

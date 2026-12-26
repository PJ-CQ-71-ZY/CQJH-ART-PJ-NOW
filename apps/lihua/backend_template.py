#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""梨花 · 本地后端适配器模板（Python 3 标准库，无第三方依赖）

运行：
    python backend_template.py
默认监听 http://127.0.0.1:7861

这个文件现在返回的是占位 SVG 图片，只用于让「梨花」界面跑通流程 / 自测。
真正对接本地模型时，只需要改 generate()：
  - kind == "txt2img" 时，把 payload 转成你的本地模型请求
  - kind == "img2img" 时，payload 额外带有 .image（data URL）和 .denoise
最后返回 {"images": [图片地址或 data URL, ...], "seed": int} 即可。
也可以改得像真实后端一样返回 {"task_id": "..."}，再在内存/数据库里维护任务状态。
详细协议见 BOT_GUIDE.md。
"""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
import base64
import html
import json
import os
import sys
import threading
import time
import uuid

HOST = "127.0.0.1"
PORT = int(os.environ.get("LIHUA_PORT", "7861"))
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
TASKS = {}
LOCK = threading.Lock()


def generate(payload, kind="txt2img"):
    """把这里替换成你的本地模型调用。

    约定：
      输入 payload：
        model: str | None
        prompt: str
        negative: str
        width: int, height: int, steps: int, cfg: float
        seed: int | None
        kind == img2img 时额外有 image(data URL), denoise(float)
      输出：
        {"images": [url 或 data:image/...;base64,...], "seed": int|None}
        images 里可以是本服务可访问的相对路径 /outputs/xxx.svg，也可是完整 URL / data URL。
    """
    # ---- 以下是占位演示图，替换成真实模型调用后删除 ----
    title = "梨花 · 本地绘图占位图"
    prompt = str(payload.get("prompt") or "")
    negative = str(payload.get("negative") or "")
    seed = payload.get("seed")
    if seed is None:
        seed = int(time.time() * 1000) % 1000000000
    w = int(payload.get("width") or 1024)
    h = int(payload.get("height") or 1024)
    # 用较小画布生成演示 SVG（避免巨大的文本文件）
    lines = [
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{min(w, 1400)}' height='{min(h, 1400)}' viewBox='0 0 1024 768'>",
        "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop stop-color='#f6dde3'/><stop offset='1' stop-color='#e8efe8'/></linearGradient></defs>",
        "<rect width='1024' height='768' fill='url(#g)'/>",
        "<circle cx='512' cy='300' r='185' fill='#ffffff' opacity='.38'/>",
        "<text x='512' y='310' text-anchor='middle' font-size='88' fill='#c45e7d'>❀</text>",
        f"<text x='512' y='460' text-anchor='middle' font-size='30' fill='#5b4654'>{html.escape(title)}</text>",
        f"<text x='512' y='506' text-anchor='middle' font-size='21' fill='#77626e'>kind: {html.escape(kind)} · {w}×{h} · seed {html.escape(str(seed))}</text>",
        f"<text x='512' y='550' text-anchor='middle' font-size='18' fill='#8d7b85'>{html.escape(prompt[:90])}</text>",
        f"<text x='512' y='582' text-anchor='middle' font-size='15' fill='#9a8993'>negative: {html.escape(negative[:80])}</text>",
        "<text x='512' y='710' text-anchor='middle' font-size='16' fill='#9b818c'>backend_template.py 占位图 —— 请替换 generate() 接入本地模型</text>",
        "</svg>",
    ]
    os.makedirs(OUT_DIR, exist_ok=True)
    name = uuid.uuid4().hex[:12] + ".svg"
    with open(os.path.join(OUT_DIR, name), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return {"images": ["/outputs/" + name], "seed": seed}


def run_task(task_id, payload, kind):
    with LOCK:
        if task_id in TASKS:
            TASKS[task_id].update({"status": "running", "progress": 15, "message": "本地模型正在生成…"})
    try:
        # 这里只是模拟一点延迟，方便看到进度条。
        time.sleep(0.8)
        result = generate(payload, kind)
        result = dict(result or {})
        result.setdefault("seed", payload.get("seed"))
        with LOCK:
            TASKS[task_id].update({"status": "done", "progress": 100, "message": "完成", "images": result.get("images") or [], "seed": result.get("seed")})
    except Exception as e:
        with LOCK:
            TASKS[task_id].update({"status": "error", "error": str(e), "message": str(e)})


class Handler(BaseHTTPRequestHandler):
    server_version = "LihuaBackendExample/1.0"

    def log_message(self, fmt, *args):
        pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, ctype):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except Exception:
            self._send(404, {"error": "not_found"})
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            return self._send(200, {"ok": True, "service": "lihua-backend-example"})
        if path == "/models":
            return self._send(200, {"models": [{"id": "demo", "name": "演示模型（请替换成你的本地模型）"}]})
        if path.startswith("/tasks/"):
            tid = path[len("/tasks/"):]
            with LOCK:
                t = TASKS.get(tid)
                if not t:
                    return self._send(404, {"status": "error", "error": "task_not_found"})
                return self._send(200, dict(t))
        if path.startswith("/outputs/"):
            name = os.path.basename(path[len("/outputs/"):])
            if not name or not name.endswith(".svg"):
                return self._send(404, {"error": "not_found"})
            return self._file(os.path.join(OUT_DIR, name), "image/svg+xml; charset=utf-8")
        return self._send(404, {"error": "not_found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/txt2img", "/img2img"):
            return self._send(404, {"error": "not_found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 80 * 1024 * 1024:
                return self._send(413, {"error": "body_too_large"})
            payload = json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception as e:
            return self._send(400, {"error": "bad_json", "message": str(e)[:120]})
        if not str(payload.get("prompt") or "").strip():
            return self._send(400, {"error": "empty_prompt", "message": "请填写正向提示词"})
        kind = "img2img" if path == "/img2img" else "txt2img"
        if kind == "img2img" and not str(payload.get("image") or "").strip():
            return self._send(400, {"error": "empty_image", "message": "图生图缺少 image data URL"})
        tid = uuid.uuid4().hex[:16]
        with LOCK:
            TASKS[tid] = {"status": "queued", "progress": 0, "message": "排队中…"}
        threading.Thread(target=run_task, args=(tid, payload, kind), daemon=True).start()
        return self._send(200, {"task_id": tid})


if __name__ == "__main__":
    print("梨花本地示例后端: http://%s:%d" % (HOST, PORT))
    print("打开 index.html 即可；真正对接本地模型请改 generate()。")
    try:
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass

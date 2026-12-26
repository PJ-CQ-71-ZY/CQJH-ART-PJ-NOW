# -*- coding: utf-8 -*-
"""苍穹小站 · 绘忆 —— 本地绘图桌面应用（pywebview 外壳）

后端固定：http://127.0.0.1:1211（龙江桥接）
界面：web/cangqiong.html
"""
import os
import sys
import webview

APP_TITLE = "苍穹小站 · 绘忆"
DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Cangqiong")
ASSETS_DIR = os.path.join(DATA_DIR, "assets")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
os.makedirs(ASSETS_DIR, exist_ok=True)


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            import json as _json
            return _json.load(f)
    except Exception:
        return {}


def save_settings(d):
    import json as _json
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            _json.dump(d, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def data_url(path, mime="image/jpeg"):
    import base64
    with open(path, "rb") as f:
        return "data:%s;base64,%s" % (mime, base64.b64encode(f.read()).decode())


def res_path(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def read_token():
    _here = os.path.dirname(os.path.abspath(__file__))
    _exe = os.path.dirname(os.path.abspath(sys.executable))
    for p in (
        os.path.join(_here, "bridge_token.txt"),
        os.path.join(_exe, "bridge_token.txt"),
        os.path.join(_exe, "_internal", "bridge_token.txt"),
    ):
        try:
            with open(p, encoding="utf-8") as f:
                t = f.read().strip()
                if t:
                    return t
        except Exception:
            continue
    return ""



class Api:
    """暴露给前端 JS 的原生能力"""

    def _choose_file(self):
        try:
            w = webview.windows[0]
            fd = getattr(webview, "FileDialog", None)
            if fd is not None:
                res = w.create_file_dialog(fd.OPEN, allow_multiple=False)
            else:
                res = w.create_file_dialog(webview.OPEN_DIALOG)
            if not res:
                return None
            return res[0] if isinstance(res, (list, tuple)) else res
        except Exception:
            return None

    def _save_pick(self, kind, name):
        import shutil
        src = self._choose_file()
        if not src:
            return {"ok": False, "error": "cancelled"}
        try:
            dst = os.path.join(ASSETS_DIR, name)
            shutil.copy2(src, dst)
            cfg = load_settings()
            cfg[kind] = dst
            save_settings(cfg)
            mime = "image/png" if name.endswith(".png") else "image/jpeg"
            return {"ok": True, "path": dst, "data": data_url(dst, mime)}
        except Exception as e:
            return {"ok": False, "error": str(e)[:120]}


    def debug_log(self, msg):
        import time as _t
        line = "%s %s\n" % (_t.strftime("%H:%M:%S"), str(msg)[:400])
        for _p in (os.path.join(_LOG_DIR, "ui_click.log"),):
            try:
                with open(_p, "a", encoding="utf-8") as f:
                    f.write(line)
            except Exception:
                pass
        return {"ok": True}

    def save_chat_file(self, name, data_b64):
        """聊天附件保存到 下载\苍穹小站\，返回完整路径"""
        try:
            import base64 as _b64, os as _os, time as _t
            raw = str(data_b64 or "")
            if "," in raw:
                raw = raw.split(",", 1)[1]
            data = _b64.b64decode(raw)
            safe = "".join(c for c in _os.path.basename(str(name or "file")) if c.isalnum() or c in "._- ").strip() or "file"
            outdir = _os.path.join(_os.path.expanduser("~"), "Downloads", "苍穹小站")
            _os.makedirs(outdir, exist_ok=True)
            dst = _os.path.join(outdir, safe)
            base, ext = _os.path.splitext(safe)
            n = 1
            while _os.path.exists(dst):
                dst = _os.path.join(outdir, "%s(%d)%s" % (base, n, ext))
                n += 1
            with open(dst, "wb") as f:
                f.write(data)
            return {"ok": True, "path": dst, "size": len(data)}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}

    def pick_cover(self):
        return self._save_pick("cover", "cover.png")

    def pick_bg(self):
        return self._save_pick("bg", "bg.jpg")

    def set_title(self, text):
        cfg = load_settings()
        cfg["title"] = str(text or "").strip()[:30] or "苍穹小站·绘忆"
        save_settings(cfg)
        return {"ok": True, "title": cfg["title"]}

    def get_settings(self):
        cfg = load_settings()
        return {"ok": True, "title": cfg.get("title") or "苍穹小站·绘忆"}


    def save_image(self, file):
        import os
        import urllib.parse
        import urllib.request

        token = read_token()
        bases = ["http://127.0.0.1:1211", "https://desktop-ndrsn54.tail3527b6.ts.net"]
        err = ""
        for base in bases:
            try:
                url = (base + "/image/" + urllib.parse.quote(str(file))
                       + "?token=" + urllib.parse.quote(token))
                data = urllib.request.urlopen(url, timeout=60).read()
                if not data:
                    raise RuntimeError("空文件")
                home = os.environ.get("USERPROFILE", os.path.expanduser("~"))
                folder = os.path.join(home, "Downloads")
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, "cangqiong_" + os.path.basename(str(file)))
                with open(path, "wb") as f:
                    f.write(data)
                return {"ok": True, "path": path, "size": len(data)}
            except Exception as e:
                err = "%s: %s" % (base, e)
        return {"ok": False, "error": err}


# ================= 启动日志（白屏排查用） =================
_LOG_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Cangqiong")
try:
    os.makedirs(_LOG_DIR, exist_ok=True)
except Exception:
    _LOG_DIR = os.path.expanduser("~")
_LOG_FILE = os.path.join(_LOG_DIR, "startup.log")


def _log_startup(msg):
    try:
        import time as _t
        try:
            if os.path.getsize(_LOG_FILE) > 512 * 1024:
                os.replace(_LOG_FILE, _LOG_FILE + ".old")
        except Exception:
            pass
        with open(_LOG_FILE, "a", encoding="utf-8") as lf:
            lf.write("[%s] %s\n" % (_t.strftime("%Y-%m-%d %H:%M:%S"), str(msg)[:4000]))
    except Exception:
        pass


def _show_error(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(text), "苍穹小站", 0x10)
    except Exception:
        pass


def _log_uncaught(exc_type, exc, tb):
    import traceback as _tb
    _log_startup("UNCAUGHT %s: %s\n%s" % (exc_type.__name__, exc, "".join(_tb.format_tb(tb))))


import sys as _sys
_sys.excepthook = _log_uncaught
try:
    import threading as _th
    _th.excepthook = lambda a: _log_startup("THREAD ERROR %r" % (a,))
except Exception:
    pass


def _webview2_present():
    try:
        import glob
        pats = [
            os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                         "Microsoft", "EdgeWebView", "Application", "*", "msedgewebview2.exe"),
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                         "Microsoft", "EdgeWebView", "Application", "*", "msedgewebview2.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""),
                         "Microsoft", "EdgeWebView", "Application", "*", "msedgewebview2.exe"),
        ]
        for pat in pats:
            if glob.glob(pat):
                return True
    except Exception:
        pass
    return False


_WIN_SIZE_FILE = os.path.join(_LOG_DIR, "window.json")
_DEFAULT_W, _DEFAULT_H = 1740, 960


def _load_win_size():
    try:
        import json as _json
        with open(_WIN_SIZE_FILE, "r", encoding="utf-8") as f:
            d = _json.load(f)
        w, h = int(d.get("w") or 0), int(d.get("h") or 0)
        if 900 <= w <= 3840 and 600 <= h <= 2160:
            return w, h
    except Exception:
        pass
    return _DEFAULT_W, _DEFAULT_H


def _save_win_size(w, h):
    try:
        import json as _json
        w, h = int(w), int(h)
        # 最大化/最小化尺寸不保存
        if w < 900 or h < 600 or (w >= 1900 and h >= 1050):
            return
        with open(_WIN_SIZE_FILE, "w", encoding="utf-8") as f:
            _json.dump({"w": w, "h": h}, f)
    except Exception:
        pass


def main():
    import traceback as _tb2
    try:
        with open(res_path("VERSION"), encoding="utf-8") as _vf:
            _ver = _vf.read().strip()
    except Exception:
        _ver = "?"
    _log_startup("=== 启动 V" + _ver + " ===")
    _log_startup("exe=%s" % (_sys.executable,))
    _log_startup("cwd=%s" % (os.getcwd(),))
    _log_startup("frozen=%s  meipass=%s" % (getattr(_sys, "frozen", False), getattr(_sys, "_MEIPASS", "")))
    _log_startup("TEMP=%s  LOCALAPPDATA=%s" % (os.environ.get("TEMP"), os.environ.get("LOCALAPPDATA")))
    _log_startup("webview2=%s" % (_webview2_present(),))
    try:
        html_path = res_path("web", "cangqiong.html")
        with open(html_path, encoding="utf-8") as f:
            html = f.read()
        _log_startup("html loaded: %s (%d chars)" % (html_path, len(html)))
    except Exception:
        _log_startup("HTML 读取失败\n" + _tb2.format_exc())
        _show_error("找不到页面文件 _internal\\web\\cangqiong.html，请重新解压完整压缩包。\n\n日志：%s" % _LOG_FILE)
        return

    cfg = load_settings()

    def _asset(name, default_rel, mime="image/jpeg"):
        fp = os.path.join(ASSETS_DIR, name)
        if os.path.exists(fp) and os.path.getsize(fp) > 1024:
            return data_url(fp, mime)
        try:
            return data_url(res_path("web", default_rel), mime)
        except Exception:
            return ""

    # 令牌不写入临时页面文件：保留占位符，由 URL 片段 #token=… 传给页面脚本读取
    _token = read_token()
    html = html.replace("__TITLE__", (cfg.get("title") or "").strip() or "苍穹小站·绘忆")
    bg_url = _asset("bg.jpg", "bg.jpg")
    try:
        html = html.replace("__CONTACT_AVATAR__", data_url(res_path("web", "contact_avatar.png"), "image/png"))
    except Exception:
        html = html.replace("__CONTACT_AVATAR__", "")
    html = html.replace("__BG__", bg_url)
    html = html.replace("__MIKU__", bg_url)

    import base64
    for _i in range(1, 7):
        for _ext, _mime in ((".png", "image/png"), (".webp", "image/webp"), (".jpg", "image/jpeg")):
            try:
                with open(res_path("web", "layers", "l%d%s" % (_i, _ext)), "rb") as f:
                    _b = base64.b64encode(f.read()).decode()
                html = html.replace("__L%d__" % _i, "data:%s;base64,%s" % (_mime, _b))
                break
            except Exception:
                continue

    # 白屏排查：把页面 JS 错误写进日志
    try:
        _hook = ("<script>window.addEventListener('error',function(e){try{window.pywebview.api.debug_log("
                 "'JSERR '+e.message+' @'+e.lineno)}catch(_){}});"
                 "window.addEventListener('unhandledrejection',function(e){try{window.pywebview.api.debug_log("
                 "'JSREJ '+((e.reason&&(e.reason.message||e.reason))||''))}catch(_){}});</script>")
        if "<head>" in html:
            html = html.replace("<head>", "<head>" + _hook, 1)
    except Exception:
        pass

    # 自定义封面（只在有自定义文件时覆盖第一层）
    try:
        cover_fp = os.path.join(ASSETS_DIR, "cover.png")
        if os.path.exists(cover_fp) and os.path.getsize(cover_fp) > 1024:
            html = html.replace("__L5__", data_url(cover_fp, "image/png"))
    except Exception:
        pass

    # ---- 选一个可写的临时目录（Temp 被拒时逐级回退）----
    import tempfile
    import traceback
    _startup_log = _log_startup

    cands = []
    try:
        cands.append(tempfile.gettempdir())
    except Exception:
        pass
    try:
        cands.append(os.path.join(os.environ.get("TEMP") or "", "cangqiong")) if os.environ.get("TEMP") else None
    except Exception:
        pass
    cands.append(os.path.join(_LOG_DIR, "tmp"))
    try:
        cands.append(os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "tmp"))
    except Exception:
        pass
    cands.append(os.getcwd())

    url = None
    for _d in cands:
        if not _d:
            continue
        try:
            os.makedirs(_d, exist_ok=True)
            _p = os.path.join(_d, "cangqiong_app.html")
            with open(_p, "w", encoding="utf-8") as f:
                f.write(html)
            if os.path.getsize(_p) > 10000:
                url = "file:///" + _p.replace("\\", "/").replace(" ", "%20")
                _startup_log("page written: " + _p + " (%d bytes)" % os.path.getsize(_p))
                break
        except Exception:
            _startup_log("write failed at %s\n%s" % (_d, traceback.format_exc()))

    # 全部目录都写不了：起一个本机 HTTP 服务兜底
    if not url:
        try:
            import http.server, socketserver, threading
            _page = html.encode("utf-8")

            class _H(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(_page)))
                    self.end_headers()
                    self.wfile.write(_page)
                def log_message(self, *a):
                    pass

            _srv = socketserver.TCPServer(("127.0.0.1", 0), _H)
            threading.Thread(target=_srv.serve_forever, daemon=True).start()
            url = "http://127.0.0.1:%d/" % _srv.server_address[1]
            _startup_log("page served over http: " + url)
        except Exception:
            _startup_log("http fallback failed\n" + traceback.format_exc())

    if not url:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "无法写入临时页面，请查看 %s\\startup.log" % _LOG_DIR, "苍穹小站", 0x10)
        except Exception:
            pass
        return

    if _token and url:
        try:
            import urllib.parse as _up
            url = url + "#token=" + _up.quote(_token, safe="")
        except Exception:
            pass

    try:
        _w, _h = _load_win_size()
        _win = webview.create_window(
            APP_TITLE,
            url=url,
            width=_w,
            height=_h,
            min_size=(1100, 720),
            text_select=True,
            js_api=Api(),
        )
        try:
            def _on_resized(width, height):
                try:
                    _save_win_size(width, height)
                except Exception:
                    pass
            _win.events.resized += _on_resized
        except Exception:
            pass
        webview.start()
    except Exception:
        _startup_log("webview failed\n" + traceback.format_exc())
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "启动失败，请查看 %s\\startup.log" % _LOG_DIR, "苍穹小站", 0x10)
        except Exception:
            pass


if __name__ == "__main__":
    main()

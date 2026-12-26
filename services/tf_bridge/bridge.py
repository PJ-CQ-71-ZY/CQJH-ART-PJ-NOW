# -*- coding: utf-8 -*-
"""龙江 BOT 本地桥接（仅 127.0.0.1:1211）

设计：
- 客户端（TF 本地构建）只与本桥接通信，桥接不产生任何聊天消息
- 桥接通过状态文件与 AstrBot 插件通信（插件侧轮询），实现“静默发送”
- 队列、权限、模型切换等真实逻辑都在 AstrBot 插件侧，桥接只做转发

状态文件（D:\\LongJiang\\state\\）：
  bot_manifest.json   插件/类别/模型清单（由 gen_bot_manifest 生成）
  bot_cmd.jsonl       桥接 -> 插件 的命令队列（插件消费）
  bot_out.jsonl       插件 -> 桥接 的回执/消息（桥接消费，按 uid 分发）
  bot_ui.json         客户端界面状态（LLM 开关、当前 case/model）

启动：
  python bridge.py            # 监听 127.0.0.1:1211
"""
from __future__ import annotations

import base64
import hashlib
import json
import io
import shutil
import uuid
import os
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.request
from urllib.parse import parse_qs, urlparse

import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "libs"))
import auth as _auth
import chat as _chat
import friends as _friends
import privacy as _privacy
import plaza as _plaza
import plan3d as _plan3d
try:
    import cq_crypto as _cq_crypto
except Exception:
    _cq_crypto = None


def _cq_read_maybe(path):
    """读取普通图片或 .cangqiong 加密图片，返回明文图片字节。"""
    with open(path, "rb") as _f:
        _raw = _f.read()
    if _cq_crypto is not None and _cq_crypto.is_encrypted_bytes(_raw):
        return _cq_crypto.decrypt_bytes(_raw)
    return _raw


def _cq_clean_share(data):
    """分享到好图广场的图片去掉 prompt/workflow 等元数据，避免绕过加密被解析。"""
    try:
        if data.startswith(b"\x89PNG"):
            ext = ".png"
        elif data.startswith(b"\xff\xd8"):
            ext = ".jpg"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            ext = ".webp"
        else:
            return data
        import quchu
        out, _changed = quchu.strip_image(data, ext)
        return out
    except Exception:
        return data

STATE = r"D:\LongJiang\state"
MANIFEST = os.path.join(STATE, "bot_manifest.json")
CMDFILE = os.path.join(STATE, "bot_cmd.jsonl")
OUTFILE = os.path.join(STATE, "bot_out.jsonl")
UIFILE = os.path.join(STATE, "bot_ui.json")
CLIENT_JOBS = os.path.join(STATE, "client_jobs.jsonl")   # 客户端 ComfyUI 工作流提交队列（由 /client/submit 追加）
CLIENT_RESULTS_DIR = os.path.join(STATE, "client_results")  # 客户端回传的成品图（由 /client/result 写入，供 /image 下载）

os.makedirs(STATE, exist_ok=True)

TOKEN_FILE = os.path.join(STATE, "bridge_token.txt")
MAINT_FILE = os.path.join(STATE, "bot_offline.flag")
PROXY_URL = "http://127.0.0.1:7890"
PAY_FLAG = os.path.join(STATE, "pay_open.flag")
THUMB_DIR = os.path.join(STATE, "bot_thumbs")
MINVER_FILE = os.path.join(STATE, "min_client_version.txt")
PAY_DIR = r"D:\LongJiang\assets"
MAINT_MSG = "很抱歉，舟叶暂时无法做到全天候开启龙江，请联系舟叶开启 QQ:3589697324"
MOBILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "mobile")
HIDDEN_OWNER = "舟叶"
HIDDEN_PERM = "终梦"
VISIBLE_PERM = "苍穹"
AVATAR_DIR = os.path.join(STATE, "avatars")
try:
    with open(TOKEN_FILE, encoding="utf-8") as _f:
        BRIDGE_TOKEN = _f.read().strip()
except Exception:
    BRIDGE_TOKEN = ""


_NET_LOCK = threading.Lock()
_NET_CUM = {}      # key(u|ip) -> {"in":bytes,"out":bytes,"user":..,"ip":..}
_NET_PREV = {}     # key -> {"in":..,"out":..,"ts":..}
_TOK_CACHE = {}    # token -> (user, ts)


def _tok_user(handler, body=None):
    """尽力把请求归到某个用户（会话令牌），失败返回空"""
    import time as _t
    tok = ""
    try:
        tok = handler.headers.get("X-Auth-Token", "") or ""
        if not tok:
            q = parse_qs(urlparse(handler.path).query)
            tok = (q.get("ut") or [""])[0]
        if not tok and body:
            tok = str(body.get("token") or "")
    except Exception:
        tok = ""
    if not tok:
        return ""
    c = _TOK_CACHE.get(tok)
    if c and _t.time() - c[1] < 60:
        return c[0]
    try:
        u = _auth.resolve(tok)
        name = "" if u.get("anon") else u.get("name", "")
        _TOK_CACHE[tok] = (name, _t.time())
        return name
    except Exception:
        return ""


def _net_add(handler, out=0, inc=0):
    try:
        ip = _req_ip(handler)
    except Exception:
        ip = "?"
    try:
        user = _tok_user(handler) or "未登录"
    except Exception:
        user = "未登录"
    if not out and not inc:
        return
    is_local = False
    try:
        _cli = handler.client_address[0]
        _hdr = handler.headers
        is_local = (_cli in ("127.0.0.1", "::1")
                    and not _hdr.get("X-Forwarded-For")
                    and not _hdr.get("CF-Connecting-IP"))
    except Exception:
        is_local = False
    key = (user, ip, is_local)
    with _NET_LOCK:
        rec = _NET_CUM.setdefault(key, {"in": 0, "out": 0, "user": user, "ip": ip, "local": is_local})
        rec["in"] += int(inc or 0)
        rec["out"] += int(out or 0)


def _net_live(window=2.0):
    """返回各用户上下行速率（字节/秒），window 仅用于首次采样间隔"""
    import time as _t
    now = _t.time()
    rows = []
    with _NET_LOCK:
        for key, rec in list(_NET_CUM.items()):
            prev = _NET_PREV.get(key)
            if not prev:
                _NET_PREV[key] = {"in": rec["in"], "out": rec["out"], "ts": now}
                continue
            dt = max(0.2, now - prev["ts"])
            din = rec["in"] - prev["in"]
            dout = rec["out"] - prev["out"]
            _NET_PREV[key] = {"in": rec["in"], "out": rec["out"], "ts": now}
            rows.append({"user": rec.get("user") or "未登录", "ip": rec.get("ip") or "?",
                         "local": bool(rec.get("local")),
                         "up_bps": max(0, din) / dt, "down_bps": max(0, dout) / dt,
                         "total_in": rec["in"], "total_out": rec["out"]})
    rows.sort(key=lambda x: -(x["down_bps"] + x["up_bps"]))
    return rows


def _check_token(handler) -> bool:
    """未配置 token 时放行；配置了则要求 X-Bot-Token 或 ?token="""
    if not BRIDGE_TOKEN:
        return True
    got = handler.headers.get("X-Bot-Token", "")
    if not got:
        q = parse_qs(urlparse(handler.path).query)
        got = (q.get("token") or q.get("t") or [""])[0]
    return got == BRIDGE_TOKEN
_lock = threading.Lock()

DEFAULTS_UI = {
    "llm_translate": True,
    "case": None,
    "model": None,
    "client_id": None,
}


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, data, tmp_suffix=".tmp"):
    tmp = path + tmp_suffix
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


I18N_CACHE_FILE = os.path.join(STATE, "i18n_cache.json")
_I18N_CACHE = None
_I18N_LOCK = threading.Lock()


def _i18n_request(texts, lang):
    """批量翻译界面文本（Google 公共接口；只翻译短界面字符串）。"""
    import urllib.parse as _up
    sep = "\n⟦CQSEP⟧\n"
    chunks = []
    cur = []
    size = 0
    for t in texts:
        t = str(t)
        if cur and (len(cur) >= 35 or size + len(t) > 1200):
            chunks.append(cur)
            cur = []
            size = 0
        cur.append(t)
        size += len(t) + 12
    if cur:
        chunks.append(cur)
    out = []
    for chunk in chunks:
        url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=zh-CN&tl="
               + _up.quote(lang) + "&dt=t&q=" + _up.quote(sep.join(chunk)))
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            j = json.loads(resp.read().decode("utf-8"))
        tr = "".join(seg[0] for seg in (j[0] if j and isinstance(j[0], list) else []) if seg and seg[0])
        parts = tr.split("⟦CQSEP⟧")
        if len(parts) != len(chunk):
            raise ValueError("translate_split_mismatch")
        out.extend(part.strip() for part in parts)
    return out


def _i18n_get_cache():
    global _I18N_CACHE
    if _I18N_CACHE is None:
        try:
            _I18N_CACHE = _read_json(I18N_CACHE_FILE, {})
        except Exception:
            _I18N_CACHE = {}
        if not isinstance(_I18N_CACHE, dict):
            _I18N_CACHE = {}
    return _I18N_CACHE


def read_ui():
    ui = _read_json(UIFILE, {})
    out = dict(DEFAULTS_UI)
    out.update(ui if isinstance(ui, dict) else {})
    out["client_pipeline"] = True   # 服务端支持客户端 ComfyUI 管线：登记工作流快照与回传成品（服务端不推理）
    return out


def append_cmd(cmd: dict):
    with _lock:
        if not cmd.get("id"):
            cmd["id"] = uuid.uuid4().hex[:12]
        cmd["ts"] = time.time()
        with open(CMDFILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(cmd, ensure_ascii=False) + "\n")
        return cmd["id"]



def client_jobs_path() -> str:
    return CLIENT_JOBS


def append_client_job(job: dict) -> str:
    """客户端本地 ComfyUI 跑完工作流后提交的成品：只保存结果与溯源信息，服务端不再执行生成。"""
    import secrets as _secrets
    job = dict(job or {})
    job["id"] = "cl-" + _secrets.token_hex(6)
    job["ts"] = time.time()
    job.setdefault("status", "client_done")
    os.makedirs(CLIENT_RESULTS_DIR, exist_ok=True)
    with _lock:
        with open(CLIENT_JOBS, "a", encoding="utf-8") as f:
            f.write(json.dumps(job, ensure_ascii=False) + "\n")
    try:
        prune_client_jobs(200)   # 只保留最近 200 条登记，避免文件无限增长
    except Exception:
        pass
    return job["id"]


def _client_jobs_all():
    """读取全部已登记的客户端任务（按写入顺序）。供分页与清理使用；文件不存在返回空列表。"""
    out = []
    try:
        with open(CLIENT_JOBS, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    out.append(json.loads(ln))
                except Exception:
                    pass
    except FileNotFoundError:
        pass
    return out


def read_client_jobs(limit: int = 200, offset: int = 0):
    """返回最近 limit 条中从末尾往前偏移 offset 的窗口：offset=0 即最后 limit 条。"""
    all_jobs = _client_jobs_all()
    if offset > 0:
        end = len(all_jobs) - offset
        if end <= 0:
            return []
        all_jobs = all_jobs[:end]
    return all_jobs[-limit:]


def prune_client_jobs(keep: int = 200) -> int:
    """只保留最近 keep 条任务登记，返回删除条数；防止 client_jobs.jsonl 无限增长。"""
    try:
        keep = max(1, int(keep))
    except Exception:
        keep = 200
    # 读-改-写全程持锁：与 append_client_job 的追加互斥，避免并发写入时丢行
    with _lock:
        all_jobs = _client_jobs_all()
        if len(all_jobs) <= keep:
            return 0
        removed = len(all_jobs) - keep
        tmp = CLIENT_JOBS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for job in all_jobs[-keep:]:
                f.write(json.dumps(job, ensure_ascii=False) + "\n")
        os.replace(tmp, CLIENT_JOBS)
        return removed


def save_client_result(job_id: str, data: bytes) -> str:
    import secrets as _secrets
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "", str(job_id or "")) or ("res-" + _secrets.token_hex(4))
    os.makedirs(CLIENT_RESULTS_DIR, exist_ok=True)
    name = safe_id + ".png"
    with open(os.path.join(CLIENT_RESULTS_DIR, name), "wb") as f:
        f.write(data)
    return name


OUT_OFFSET_FILE = os.path.join(STATE, "bot_out.offset")
_CLIENT_OFFSETS = {}
LAST_PROGRESS = {"text": "", "ts": 0, "cmd_id": "", "status": "idle"}


def prune_client_results(keep: int = 100) -> int:
    """只保留最近 keep 个客户端回传成品，返回删除个数。"""
    try:
        keep = max(1, int(keep))
        names = [n for n in os.listdir(CLIENT_RESULTS_DIR) if n.lower().endswith(".png")]
    except Exception:
        return 0
    if len(names) <= keep:
        return 0
    names.sort(key=lambda n: os.path.getmtime(os.path.join(CLIENT_RESULTS_DIR, n)))
    removed = 0
    for n in names[:-keep]:
        try:
            os.remove(os.path.join(CLIENT_RESULTS_DIR, n))
            removed += 1
        except Exception:
            pass
    return removed


def read_out_since(since: float, client: str = "default"):
    """按客户端独立偏移增量读取（每个客户端各自只收一次回执）"""
    items = []
    try:
        pos = _CLIENT_OFFSETS.get(client, 0)
        if pos == 0:
            try:
                with open(OUT_OFFSET_FILE, "r", encoding="utf-8") as f:
                    pos = int(f.read().strip() or 0)
            except Exception:
                pos = 0
        size = os.path.getsize(OUTFILE)
        if pos > size:
            pos = 0
        with open(OUTFILE, encoding="utf-8") as f:
            f.seek(pos)
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                items.append(obj)
                _k = obj.get("kind")
                _c = obj.get("cmd_id")
                if _k == "gen_progress":
                    LAST_PROGRESS["text"] = str(obj.get("text") or "")
                    LAST_PROGRESS["ts"] = obj.get("ts") or time.time()
                    LAST_PROGRESS["cmd_id"] = _c or ""
                    LAST_PROGRESS["status"] = "running"
                    _auth.audit_update(_c, "generating")
                elif _k == "queue":
                    for _i, _it in enumerate(obj.get("items") or []):
                        if _it.get("cmd_id"):
                            _auth.audit_update(_it["cmd_id"], "queued",
                                               {"queue_pos": _i + 1})
                elif _k == "gen_done":
                    _auth.audit_update(_c, "done", {"images": obj.get("images") or []})
                elif _k == "gen_error":
                    _t = str(obj.get("text") or "")
                    _auth.audit_update(_c, "cancelled" if ("取消" in _t or "停止" in _t) else "failed",
                                       {"error": _t[:200]})
                elif obj.get("kind") == "gen_done":
                    LAST_PROGRESS["text"] = "✅ 生成完成"
                    LAST_PROGRESS["ts"] = obj.get("ts") or time.time()
                    LAST_PROGRESS["status"] = "done"
                elif obj.get("kind") == "gen_error":
                    LAST_PROGRESS["text"] = "❌ " + str(obj.get("text") or "生成失败")[:120]
                    LAST_PROGRESS["ts"] = obj.get("ts") or time.time()
                    LAST_PROGRESS["status"] = "error"
            newpos = f.tell()
        _CLIENT_OFFSETS[client] = newpos
        if client == "default":
            try:
                with open(OUT_OFFSET_FILE, "w", encoding="utf-8") as f:
                    f.write(str(newpos))
            except Exception:
                pass
        try:
            for _o in items:
                if _o.get("kind") == "gen_done" and _o.get("cmd_id") and _o.get("images"):
                    _auth.add_images(_o["cmd_id"], _o["images"])
        except Exception:
            pass
        return items, time.time()
    except FileNotFoundError:
        return [], since




def read_last_out(kind: str, limit: int = 4000):
    """从 bot_out.jsonl 里找最后一条指定 kind 的回执"""
    try:
        with open(OUTFILE, encoding="utf-8") as f:
            lines = f.readlines()[-limit:]
    except FileNotFoundError:
        return None
    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("kind") == kind:
            return obj
    return None


_last_queue_req = [0.0]



# ================= 反滥用（限流 / 封禁 / 队列保护）=================
RATE_GEN = (10, 60)         # /gen：每个用户 60 秒内最多 10 次
RATE_GEN_HOUR = (120, 3600) # /gen：每个用户 1 小时最多 120 次
RATE_ANY = (300, 60)        # 其它接口：每个用户 60 秒最多 300 次
MAX_PENDING_GEN = 5         # 队列里最多同时 5 个待生成（全站共享）
BAN_AFTER = 12              # 每个用户 10 分钟内违规 12 次 -> 封禁
BAN_SECONDS = 1800          # 封禁 30 分钟

_rate_lock = threading.Lock()
_hits = {}      # 用户 -> list[ts]
_bans = {}      # 用户 -> until_ts
_violations = {}  # 用户 -> list[ts]


def _serve_cached_image(handler, root, name, cache_dir):
    import mimetypes, hashlib
    from urllib.parse import parse_qs
    path = os.path.join(root, name)
    if not os.path.isfile(path):
        return handler._send(404, {"error": "not_found"})
    qs = parse_qs(handler.path.split("?", 1)[1] if "?" in handler.path else "")
    ctype = mimetypes.guess_type(name)[0] or "image/png"
    data = None
    if qs.get("thumb", [""])[0]:
        try:
            w = int(qs.get("w", ["512"])[0] or 512)
            w = max(64, min(1600, w))
            os.makedirs(cache_dir, exist_ok=True)
            cp = os.path.join(cache_dir, hashlib.md5((name + "|" + str(w)).encode("utf-8")).hexdigest() + ".webp")
            if not os.path.isfile(cp) or os.path.getmtime(cp) < os.path.getmtime(path):
                from PIL import Image, ImageOps
                im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
                im.thumbnail((w, w), Image.LANCZOS)
                im.save(cp, "WEBP", quality=82, method=4)
            data = open(cp, "rb").read()
            ctype = "image/webp"
        except Exception:
            data = None
    if data is None:
        data = open(path, "rb").read()
    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Cache-Control", "public, max-age=31536000, immutable")
    handler.end_headers()
    handler.wfile.write(data)


def _client_ip(handler) -> str:
    """返回“用户”标识：优先 Funnel 写入的真实来源，本地直连则用回环地址。

    限流、违规累计、封禁都按这个标识分别计数，
    一个用户被限流或封禁不会影响其他用户。
    """
    try:
        for h in ("X-Forwarded-For", "X-Real-IP"):
            raw = handler.headers.get(h, "")
            if raw:
                return raw.split(",")[0].strip()
        return handler.client_address[0]
    except Exception:
        return "?"


def _is_loopback(handler) -> bool:
    try:
        return handler.client_address[0] in ("127.0.0.1", "::1") and not handler.headers.get("X-Forwarded-For")
    except Exception:
        return False


def rate_check(handler, path: str):
    """返回 (ok, retry_after, reason)；本机回环请求不限流"""
    try:
        if handler.client_address[0] in ("127.0.0.1", "::1"):
            return True, 0, ""
    except Exception:
        pass
    user = _client_ip(handler)
    now = time.time()
    with _rate_lock:
        until = _bans.get(user, 0)
        if until > now:
            return False, int(until - now), "banned"

        is_gen = path.startswith("/gen") or path.startswith("/client/gen")
        rules = [RATE_GEN, RATE_GEN_HOUR] if is_gen else [RATE_ANY]
        bucket = user + ("|gen" if is_gen else "|any")

        seq = _hits.setdefault(bucket, [])
        seq[:] = [t for t in seq if now - t < 3600]
        for limit, window in rules:
            cnt = sum(1 for t in seq if now - t < window)
            if cnt >= limit:
                v = _violations.setdefault(user, [])
                v[:] = [t for t in v if now - t < 600]
                v.append(now)
                if len(v) >= BAN_AFTER:
                    _bans[user] = now + BAN_SECONDS
                    try:
                        with open(os.path.join(STATE, "bridge_bans.log"), "a", encoding="utf-8") as f:
                            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} BAN user={user} "
                                    f"duration={BAN_SECONDS // 60}min violations={len(v)}\n")
                    except Exception:
                        pass
                return False, window, "rate_limited"
        seq.append(now)
        return True, 0, ""


def pending_gen_count() -> int:
    """按 cmd_id 精确计算未完成的生成请求数"""
    try:
        done_ids = set()
        try:
            with open(OUTFILE, encoding="utf-8") as f:
                for line in f.readlines()[-500:]:
                    if '"kind": "gen_done"' in line or '"kind": "gen_error"' in line:
                        try:
                            o = json.loads(line)
                            if o.get("cmd_id"):
                                done_ids.add(o["cmd_id"])
                        except Exception:
                            pass
        except FileNotFoundError:
            pass
        pend = 0
        now = time.time()
        try:
            with open(CMDFILE, encoding="utf-8") as f:
                for line in f.readlines()[-500:]:
                    if '"kind": "gen"' not in line:
                        continue
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    cid = o.get("id")
                    ts = float(o.get("ts") or 0)
                    if cid and cid not in done_ids and now - ts < 900:
                        pend += 1
        except FileNotFoundError:
            pass
        return pend
    except Exception:
        return 0


def _decode_img_field(img):
    img = str(img or "")
    if not img:
        return None, ".png"
    mime = "image/png"
    if "," in img:
        head, b64 = img.split(",", 1)
        mime = head.split(";")[0].replace("data:", "") or "image/png"
    else:
        b64 = img
    data = base64.b64decode(b64)
    if len(data) > 25 * 1024 * 1024:
        raise ValueError("too_large")
    return data, {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime, ".png")


def _parse_denoise_field(v):
    if v is None or v == "":
        return None
    try:
        return max(0.1, min(1.0, float(v)))
    except Exception:
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "LongJiangBridge/1.0"

    def log_message(self, fmt, *args):
        pass

    def _reqlog(self, tag):
        try:
            with open(os.path.join(STATE, "bridge_requests.log"), "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {tag} {self.path} from {self.client_address[0]}\n")
        except Exception:
            pass

    def _log_status(self, code):
        try:
            if "/out" in self.path or "/queue" in self.path or "/health" in self.path:
                return
            with open(os.path.join(STATE, "bridge_requests.log"), "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')}   -> {code} {self.path[:120]}\n")
        except Exception:
            pass

    def _send(self, code, obj):
        self._log_status(code)
        body = json.dumps(obj, ensure_ascii=False).encode()
        try:
            _net_add(self, out=len(body))
        except Exception:
            pass
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code, obj, extra_headers=None):
        """JSON 响应；extra_headers 用于按角色/开关附加的响应头（如客户端管线能力）。"""
        self._log_status(code)
        body = json.dumps(obj, ensure_ascii=False).encode()
        try:
            _net_add(self, out=len(body))
        except Exception:
            pass
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        for _k, _v in (extra_headers or {}).items():
            self.send_header(_k, _v)
        self.end_headers()
        self.wfile.write(body)

    def _plaza_pub(self, it, viewer):
        users = _auth.users_all()
        au = users.get(it.get("author", "")) or {}
        perm = au.get("perm", "")
        if it.get("author") == HIDDEN_OWNER and viewer != HIDDEN_OWNER:
            perm = VISIBLE_PERM
        out = dict(it)
        out["author_perm"] = perm
        out["author_avatar"] = au.get("avatar", "")
        return out

    def _public_users(self, viewer):
        rows = []
        ips = {}
        try:
            import json as _json
            with open(_auth.AUDIT, encoding="utf-8") as _f:
                for _line in _f:
                    try:
                        _o = _json.loads(_line)
                        _u = str(_o.get("user") or "")
                        _ip = str(_o.get("ip") or "")
                        if _u and _ip and _ip not in ("127.0.0.1", "::1", "localhost"):
                            ips[_u] = _ip
                    except Exception:
                        pass
        except Exception:
            pass
        for k, v in _auth.users_all().items():
            pu = _auth.public_user(k, v)
            pu["ip"] = ips.get(k) or v.get("last_ip", "")
            if k == HIDDEN_OWNER and viewer != HIDDEN_OWNER:
                pu["perm"] = VISIBLE_PERM
            rows.append(pu)
        return rows

    def _mask_audit(self, items, viewer):
        if viewer != HIDDEN_OWNER:
            for it in items:
                if it.get("user") == HIDDEN_OWNER and "perm" in it:
                    it["perm"] = VISIBLE_PERM
        return items

    def _serve_mobile(self):
        from urllib.parse import unquote, unquote as _unquote
        path = urlparse(self.path).path
        if path == "/m":
            self.send_response(301)
            self.send_header("Location", "/m/")
            self.end_headers()
            return
        rel = unquote(path[3:]) if path.startswith("/m/") else ""
        if rel in ("", "/"):
            rel = "index.html"
        base = os.path.realpath(MOBILE_DIR)
        fp = os.path.realpath(os.path.join(base, rel))
        if not (fp == base or fp.startswith(base + os.sep)) or not os.path.isfile(fp):
            return self._send(404, {"error": "not_found"})
        ext = os.path.splitext(fp)[1].lower()
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".webmanifest": "application/manifest+json; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".css": "text/css; charset=utf-8",
            ".svg": "image/svg+xml",
            ".mobileconfig": "application/x-apple-aspen-config",
        }.get(ext, "application/octet-stream")
        try:
            with open(fp, "rb") as f:
                body = f.read()
        except Exception as e:
            return self._send(500, {"error": str(e)})
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if ext in (".html", ".js", ".webmanifest", ".mobileconfig"):
            self.send_header("Cache-Control", "no-store")
        else:
            self.send_header("Cache-Control", "public, max-age=3600")
        if rel.endswith("sw.js"):
            self.send_header("Service-Worker-Allowed", "/m/")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            raw = self.rfile.read(n).decode("utf-8", "ignore")
            try:
                _net_add(self, inc=n)
            except Exception:
                pass
            return json.loads(raw or "{}")
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()

    def do_GET(self):
        self._reqlog("GET")
        if self.path.split("?", 1)[0] == "/m/sw.js":
            # 旧手机 PWA 的 service worker 更新入口：返回清理脚本，不能重定向到 HTML
            return self._serve_mobile()
        if self.path == "/m" or self.path.startswith("/m/"):
            # 手机端统一使用完整版（含好图广场/聊天/审批/流量）
            self.send_response(302)
            self.send_header("Location", "/cangqiong")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path in ("/cangqiong", "/cangqiong/"):
            try:
                import os as _os2
                # 网页端与桌面端共用同一份前端产物（唯一来源：apps/cangqiong/web/cangqiong.html）
                _here = _os2.path.dirname(_os2.path.abspath(__file__))
                page = _os2.path.join(_here, "..", "..", "apps", "cangqiong", "web", "cangqiong.html")
                _webdir = _os2.path.dirname(page)
                if not _os2.path.isfile(page):
                    _legacy = _os2.path.join(_here, "web", "cangqiong.html")
                    if _os2.path.isfile(_legacy):
                        page = _legacy
                        _webdir = _os2.path.dirname(page)
                with open(page, encoding="utf-8") as f:
                    html = f.read().replace("__TOKEN__", BRIDGE_TOKEN)
                try:
                    _av = os.path.join(_os2.path.dirname(page), "contact_avatar.png")
                    if _os2.path.exists(_av):
                        with open(_av, "rb") as _af:
                            html = html.replace("__CONTACT_AVATAR__", "data:image/png;base64," + base64.b64encode(_af.read()).decode())
                except Exception:
                    pass
                # 桌面端启动时由 app.py 注入的外观素材，网页端也要做同样注入
                try:
                    import base64 as _ab64, json as _ajson, os as _aos
                    _appdata = _aos.path.join(_aos.environ.get("APPDATA", _aos.path.expanduser("~")), "Cangqiong")
                    _assets = _aos.path.join(_appdata, "assets")
                    def _adurl(_fp, _mime="image/jpeg"):
                        try:
                            with open(_fp, "rb") as _af:
                                return "data:%s;base64,%s" % (_mime, _ab64.b64encode(_af.read()).decode())
                        except Exception:
                            return ""
                    def _aasset(_name, _default_rel, _mime="image/jpeg"):
                        _fp = _aos.path.join(_assets, _name)
                        try:
                            if _aos.path.isfile(_fp) and _aos.path.getsize(_fp) > 1024:
                                return _adurl(_fp, _mime)
                        except Exception:
                            pass
                        return _adurl(_aos.path.join(_webdir, _default_rel), _mime)
                    _title = "苍穹小站·绘忆"
                    try:
                        _cfgfp = _aos.path.join(_appdata, "settings.json")
                        if _aos.path.isfile(_cfgfp):
                            with open(_cfgfp, encoding="utf-8") as _cf:
                                _cfg = _ajson.load(_cf)
                            _title = str(_cfg.get("title") or "").strip() or _title
                    except Exception:
                        pass
                    html = html.replace("__TITLE__", _title)
                    _bg = _aasset("bg.jpg", "bg.jpg")
                    html = html.replace("__BG__", _bg).replace("__MIKU__", _bg)
                    for _i in range(1, 7):
                        for _ext, _mime in ((".png", "image/png"), (".webp", "image/webp"), (".jpg", "image/jpeg")):
                            _lp = _aos.path.join(_webdir, "layers", "l%d%s" % (_i, _ext))
                            if _aos.path.isfile(_lp):
                                html = html.replace("__L%d__" % _i, _adurl(_lp, _mime))
                                break
                    _cover = _aos.path.join(_assets, "cover.png")
                    try:
                        if _aos.path.isfile(_cover) and _aos.path.getsize(_cover) > 1024:
                            html = html.replace("__L5__", _adurl(_cover, "image/png"))
                    except Exception:
                        pass
                except Exception:
                    pass
                body = html.encode("utf-8")
                _gz = "gzip" in (self.headers.get("Accept-Encoding") or "")
                if _gz:
                    import gzip as _gzip
                    body = _gzip.compress(body, 6)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                if _gz:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                # 说明：页面本身不做按用户的流量记账（_net_add 会解析令牌并写状态文件，页面 GET 不需要）
                return
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if urlparse(self.path).path in ("/plan3d", "/plan3d/"):
            try:
                import os as _os2
                page = _os2.path.join(_os2.path.dirname(_os2.path.abspath(__file__)), "web", "plan3d.html")
                with open(page, encoding="utf-8") as f:
                    html = f.read().replace("__TOKEN__", BRIDGE_TOKEN)
                body = html.encode("utf-8")
                _gz = "gzip" in (self.headers.get("Accept-Encoding") or "")
                if _gz:
                    import gzip as _gzip
                    body = _gzip.compress(body, 6)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                if _gz:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if urlparse(self.path).path in ("/plan3d/ai3d", "/plan3d/ai3d/"):
            try:
                import os as _osai
                _pageai = _osai.path.join(_osai.path.dirname(_osai.path.abspath(__file__)), "web", "plan3d", "ai3d.html")
                with open(_pageai, encoding="utf-8") as f:
                    _htmlai = f.read().replace("__TOKEN__", BRIDGE_TOKEN)
                _bodyai = _htmlai.encode("utf-8")
                _gzai = "gzip" in (self.headers.get("Accept-Encoding") or "")
                if _gzai:
                    import gzip as _gzipai
                    _bodyai = _gzipai.compress(_bodyai, 6)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(_bodyai)))
                if _gzai:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(_bodyai)
                return
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if urlparse(self.path).path in ("/plan3d/models", "/plan3d/models/"):
            try:
                import os as _os3
                page = _os3.path.join(_os3.path.dirname(_os3.path.abspath(__file__)), "web", "plan3d", "models.html")
                with open(page, encoding="utf-8") as f:
                    html = f.read().replace("__TOKEN__", BRIDGE_TOKEN)
                body = html.encode("utf-8")
                _gz = "gzip" in (self.headers.get("Accept-Encoding") or "")
                if _gz:
                    import gzip as _gzip
                    body = _gzip.compress(body, 6)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                if _gz:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if self.path.startswith("/plan3d/static/"):
            try:
                from urllib.parse import unquote as _unq
                rel = _unq(urlparse(self.path).path[len("/plan3d/static/"):])
                return _plan3d.serve_static(self, rel)
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if self.path in ("/", "/app", "/app/", "/index.html"):
            # 网页端默认展示与桌面端同步的完整版苍穹小站
            self.send_response(302)
            self.send_header("Location", "/cangqiong")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if os.path.exists(MAINT_FILE):
            # 暂停期间仍允许登录 / 支付开关 / 权限查询，方便管理
            _p = urlparse(self.path).path
            _allow = ("/auth/login", "/auth/register", "/auth/me", "/pay/config",
                      "/pay/toggle", "/users", "/audit", "/i18n/translate", "/source/export")
            if _p not in _allow:
                return self._send(503, {"error": "maintenance", "message": MAINT_MSG})
        if not self.path.startswith("/health") and not _check_token(self):
            return self._send(401, {"error": "unauthorized"})
        # ---------- GET：账号 / 审计 / 人员 ----------
        _u_get = urlparse(self.path)
        if _u_get.path == "/net/live":
            _q = parse_qs(_u_get.query)
            try:
                _w = float((_q.get("window") or ["2"])[0])
            except Exception:
                _w = 2.0
            return self._send(200, {"ok": True, "ts": time.time(), "users": _net_live(_w)})
        if _u_get.path == "/whoami":
            hdrs = {k: v for k, v in self.headers.items()}
            return self._send(200, {"ok": True, "client": self.client_address[0], "headers": hdrs})
        if _u_get.path == "/source/export":
            _sq = parse_qs(_u_get.query)
            user = _auth.resolve(_req_token(self) or ((_sq.get("token") or [""])[0]))
            if _auth.rank(user.get("perm")) < 6:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹/终梦可整理源码"})
            try:
                import source_export as _source_export
                _data, _count = _source_export.build_zip_bytes()
                _fn = _source_export.make_filename()
                if ((_sq.get("save") or [""])[0] or "").lower() in ("1", "true", "yes"):
                    _dst = _source_export.save_to_downloads(_data, _fn)
                    return self._send(200, {"ok": True, "path": _dst, "filename": os.path.basename(_dst), "size": len(_data), "files": _count})
                from urllib.parse import quote as _quote
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(len(_data)))
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + _quote(_fn))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Expose-Headers", "Content-Disposition")
                self.end_headers()
                self.wfile.write(_data)
                return
            except Exception as e:
                return self._send(500, {"error": "export_failed", "message": str(e)[:240]})
        if _u_get.path == "/auth/me":
            user = _auth.resolve(_req_token(self))
            return self._send(200, {"ok": True, "user": user})
        if _u_get.path == "/policy":
            try:
                _mv = open(MINVER_FILE, encoding="utf-8").read().strip()
            except Exception:
                _mv = ""
            return self._send(200, {"ok": True, "min_version": _mv})
        if _u_get.path == "/i2i/meta":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _qq = parse_qs(_u_get.query)
            _name = (_qq.get("name") or [""])[0]
            _prompt = ""; _neg = ""
            if _name:
                for _it in reversed(_auth.audit_list(5000)):
                    _imgs = _it.get("images") or []
                    if _name in _imgs or _name in [str(x) for x in _imgs]:
                        _prompt = _it.get("prompt") or ""; _neg = _it.get("negative") or ""
                        break
            return self._send(200, {"ok": True, "found": bool(_prompt), "prompt": _prompt, "negative": _neg})
        if _u_get.path == "/audit":
            user = _auth.resolve(_req_token(self))
            if _auth.rank(user.get("perm")) < 5:
                return self._send(403, {"error": "forbidden"})
            items = _auth.audit_list(5000)
            for it in items:
                try:
                    _imgs = _auth.get_images(it.get("cmd_id", ""))
                    if not _imgs:
                        _imgs = it.get("images") or []
                    if not isinstance(_imgs, list):
                        _imgs = []
                    it["images"] = _imgs
                except Exception:
                    it["images"] = []
            items = self._mask_audit(items, user.get("name", ""))
            return self._send(200, {"ok": True, "items": items})
        if _u_get.path == "/users":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 1:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹/终梦可查看人员名单"})
            return self._send(200, {"ok": True, "users": self._public_users(user.get("name", ""))})

        if _u_get.path == "/prefs":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            return self._send(200, {"ok": True, "prefs": _auth.get_prefs(user.get("name"))})
        if _u_get.path == "/friends":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            return self._send(200, {"ok": True, "friends": _friends.entries(user.get("name", ""))})
        if _u_get.path == "/friends/search":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _qq = parse_qs(_u_get.query)
            _q = (_qq.get("q") or [""])[0]
            return self._send(200, {"ok": True, "users": _friends.search(user.get("name", ""), _q)})
        if _u_get.path == "/friends/requests":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _items = _friends.requests_for(user.get("name", ""))
            return self._send(200, {"ok": True, "items": _items, "count": len(_items)})
        if _u_get.path == "/friends/circle":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _items = _friends.circle(user.get("name", ""))
            return self._send(200, {"ok": True, "items": [self._plaza_pub(x, user.get("name", "")) for x in _items]})
        if _u_get.path == "/chat/status":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _qq = parse_qs(_u_get.query)
            _peer = (_qq.get("peer") or ["舟叶"])[0]
            return self._send(200, {"ok": True, "status": _chat.status(user.get("name", ""), _peer),
                                    "punish": _chat.punish_state(user.get("name", ""))})
        if _u_get.path.startswith("/chat/file/"):
            _q3 = parse_qs(_u_get.query)
            _ut = self.headers.get("X-Auth-Token", "") or ((_q3.get("ut") or [""])[0])
            user = _auth.resolve(_ut)
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _stored = os.path.basename(_u_get.path[len("/chat/file/"):])
            _fp = _chat.file_path(_stored)
            if not _fp:
                return self._send(404, {"error": "not_found"})
            import mimetypes as _mt
            with open(_fp, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", _mt.guess_type(_fp)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Disposition", "inline; filename=\"%s\"" % _stored)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            try:
                _net_add(self, out=len(data))
            except Exception:
                pass
            return
        if _u_get.path == "/reports":
            user = _auth.resolve(_req_token(self))
            if _auth.rank(user.get("perm")) < 6:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹/终梦可查看举报"})
            return self._send(200, {"ok": True, "items": _chat.reports(100)})
        if _u_get.path == "/chat/list":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            return self._send(200, {"ok": True, "contacts": _chat.contacts(user.get("name", ""))})
        if _u_get.path == "/chat/history":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _qq = parse_qs(_u_get.query)
            _peer = (_qq.get("peer") or ["舟叶"])[0]
            return self._send(200, {"ok": True, "peer": _peer, "messages": _chat.history(user.get("name", ""), _peer)})
        if _u_get.path == "/plaza":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _items = _plaza.list_for(user.get("name", ""))
            items = [self._plaza_pub(x, user.get("name", "")) for x in _items]
            return self._send(200, {"ok": True, "items": items})
        if _u_get.path == "/plaza/user":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            _qq = parse_qs(_u_get.query)
            _nm = (_qq.get("user") or [""])[0]
            _items = _plaza.list_user(_nm)
            return self._send(200, {"ok": True, "items": [self._plaza_pub(x, user.get("name", "")) for x in _items]})
        if _u_get.path == "/images":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            _dir = os.path.join(STATE, "bot_images")
            try:
                _files = sorted(os.listdir(_dir), reverse=True)
            except Exception:
                _files = []
            return self._send(200, {"ok": True, "files": _files})
        if _u_get.path == "/plaza/item":
            user = _auth.resolve(_req_token(self))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            _qq = parse_qs(_u_get.query)
            try:
                _iid = int((_qq.get("id") or ["0"])[0])
            except Exception:
                _iid = 0
            it = _plaza.get(_iid)
            if not it:
                return self._send(404, {"error": "not_found"})
            _rank = _auth.rank(user.get("perm"))
            if it.get("status") != "approved" and it.get("author") != user.get("name") and _rank < 4:
                return self._send(404, {"error": "not_found"})
            return self._send(200, {"ok": True, "item": self._plaza_pub(it, user.get("name", ""))})
        if _u_get.path == "/plaza/review":
            user = _auth.resolve(_req_token(self))
            if _auth.rank(user.get("perm")) < 4:
                return self._send(403, {"error": "forbidden"})
            items = [self._plaza_pub(x, user.get("name", "")) for x in _plaza.pending()]
            return self._send(200, {"ok": True, "items": items})
        if _u_get.path == "/plaza/traffic":
            user = _auth.resolve(_req_token(self))
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            items = [self._plaza_pub(x, user.get("name", "")) for x in _plaza.traffic()]
            return self._send(200, {"ok": True, "items": items})

        if not self.path.startswith("/health"):
            ok, retry, why = rate_check(self, urlparse(self.path).path)
            if not ok:
                self.send_response(429)
                body = json.dumps({"error": why, "retry_after": retry,
                                   "message": "请求过于频繁，请稍后再试"}, ensure_ascii=False).encode()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Retry-After", str(retry))
                self.end_headers()
                self.wfile.write(body)
                return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/health":
            _server_public_ip_async()
            return self._send(200, {"ok": True, "ts": time.time()})
        if u.path == "/manifest":
            manifest = _read_json(MANIFEST, {"plugins": []})
            return self._send(200, manifest)
        if u.path == "/rankings/models":
            try:
                _mr = _read_json(os.path.join(STATE, "model_rankings.json"), {"by_case": {}})
                _qq = parse_qs(u.query)
                _cd = str((_qq.get("case") or [""])[0])
                return self._send(200, {"ok": True, "models": _mr.get("by_case", {}).get(_cd, [])})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if u.path == "/rankings":
            _mm = _read_json(MANIFEST, {"plugins": []})
            _cs = []
            for _pl in _mm.get("plugins", []):
                for _c in _pl.get("cases", []):
                    _cs.append({"display": _c.get("display"), "rank": _c.get("rank", _c.get("display")),
                                "name": _c.get("name", ""), "intro": _c.get("intro", ""),
                                "category": _c.get("category", "单一"), "internal": _c.get("internal")})
            return self._send(200, {"ok": True, "cases": _cs})
        if u.path == "/ui":
            return self._send(200, read_ui())
        if u.path == "/progress":
            snap = read_last_out("queue") or {}
            _pend = pending_gen_count()
            _status = LAST_PROGRESS.get("status", "idle")
            if _pend > 0:
                _status = "running"
            return self._send(200, {"ok": True,
                                    "queue": snap.get("items", []),
                                    "pending": _pend,
                                    "status": _status,
                                    "last": LAST_PROGRESS.get("text", ""),
                                    "last_ts": LAST_PROGRESS.get("ts", 0)})
        if u.path == "/queue":
            # 顺带让插件刷新一次快照（每 2 秒最多一次）
            now = time.time()
            if now - _last_queue_req[0] > 2.0:
                _last_queue_req[0] = now
                append_cmd({"kind": "queue", "client": "web"})
            snap = read_last_out("queue") or {}
            return self._send(200, {
                "policy": snap.get("policy", 1),
                "items": snap.get("items", []),
            })
        if u.path == "/pay/config":
            _u = _auth.resolve(_req_token(self) or (q.get("token") or [""])[0])
            if _auth.rank(_u.get("perm")) < 7:
                return self._send(200, {"ok": True, "enabled": False, "reason": "forbidden"})
            _wx = os.path.join(PAY_DIR, "pay_wechat.png")
            _ali = os.path.join(PAY_DIR, "pay_alipay.png")
            def _qr_ok2(p):
                try:
                    return os.path.isfile(p) and os.path.getsize(p) > 10 * 1024
                except Exception:
                    return False
            _ok_wx, _ok_ali = _qr_ok2(_wx), _qr_ok2(_ali)
            _flag = os.path.exists(PAY_FLAG)
            _reason = "ok"
            if not _flag:
                _reason = "flag_off"
            elif not (_ok_wx and _ok_ali):
                _reason = "qr_missing"
            _on = _flag and _ok_wx and _ok_ali and _auth.rank(_u.get("perm")) >= 7
            return self._send(200, {"ok": True, "enabled": bool(_on),
                                    "reason": _reason,
                                    "qr_wx": _ok_wx, "qr_ali": _ok_ali})
        if u.path.startswith("/pay/qr/"):
            _u = _auth.resolve(_req_token(self) or (q.get("token") or [""])[0])
            if not os.path.exists(PAY_FLAG) or _auth.rank(_u.get("perm")) < 7:
                return self._send(404, {"error": "not_found"})
            _which = u.path.split("/pay/qr/")[-1]
            _fn = {"wx": "pay_wechat.png", "ali": "pay_alipay.png"}.get(_which, "")
            _fp = os.path.join(PAY_DIR, _fn) if _fn else ""
            if not _fp or not os.path.isfile(_fp) or os.path.getsize(_fp) <= 10 * 1024:
                return self._send(404, {"error": "not_found"})
            with open(_fp, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path.startswith("/thumb/"):
            name = os.path.basename(u.path[len("/thumb/"):])
            src = os.path.join(STATE, "bot_images", name)
            if not os.path.isfile(src):
                return self._send(404, {"error": "not_found"})
            try:
                import os as _os
                _os.makedirs(THUMB_DIR, exist_ok=True)
                dst = _os.path.join(THUMB_DIR, name + ".webp")
                if (not _os.path.isfile(dst)) or _os.path.getmtime(dst) < _os.path.getmtime(src):
                    from PIL import Image
                    _raw_thumb = _cq_read_maybe(src)
                    im = Image.open(io.BytesIO(_raw_thumb)).convert("RGB")
                    im.thumbnail((480, 480))
                    im.save(dst, "WEBP", quality=78, method=4)
                with open(dst, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/webp")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=604800")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)
                try:
                    _net_add(self, out=len(data))
                except Exception:
                    pass
                return
            except Exception as e:
                # 失败就退回原图
                pass
        if u.path.startswith("/client/result/"):
            # 客户端本地 ComfyUI 产出、经 /client/result 回传的成品图
            name = os.path.basename(u.path[len("/client/result/"):])
            path = os.path.join(CLIENT_RESULTS_DIR, name)
            if not os.path.isfile(path):
                return self._send(404, {"error": "not_found"})
            try:
                with open(path, "rb") as _cf:
                    _cdata = _cf.read()
                _mime = "image/png"
                if _cdata[:3] == b"\xff\xd8\xff": _mime = "image/jpeg"
                elif _cdata[:4] == b"RIFF" and _cdata[8:12] == b"WEBP": _mime = "image/webp"
                elif _cdata[:6] in (b"GIF87a", b"GIF89a"): _mime = "image/gif"
                self.send_response(200)
                self.send_header("Content-Type", _mime)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(_cdata)))
                self.send_header("Cache-Control", "no-store")
                
                self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(_cdata)
                return
            except Exception as e:
                return self._send(500, {"error": str(e)[:120]})
        if u.path.startswith("/image/"):
            import mimetypes
            name = os.path.basename(u.path[len("/image/"):])
            path = os.path.join(STATE, "bot_images", name)
            if not os.path.isfile(path):
                return self._send(404, {"error": "not_found"})
            try:
                _raw_img = _cq_read_maybe(path)
            except Exception:
                return self._send(500, {"error": "decrypt_failed"})
            # 大图转 WebP 缓存（PNG 4-5MB → 300-600KB）
            try:
                import os as _os
                _os.makedirs(THUMB_DIR, exist_ok=True)
                dst = _os.path.join(THUMB_DIR, name + ".full.webp")
                if (not _os.path.isfile(dst)) or _os.path.getmtime(dst) < _os.path.getmtime(path):
                    from PIL import Image
                    im = Image.open(io.BytesIO(_raw_img)).convert("RGB")
                    if max(im.size) > 1600:
                        im.thumbnail((1600, 1600))
                    im.save(dst, "WEBP", quality=86, method=4)
                with open(dst, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/webp")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=2592000, immutable")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)
                try:
                    _net_add(self, out=len(data))
                except Exception:
                    pass
                return
            except Exception:
                data = _raw_img
                self.send_response(200)
                self.send_header("Content-Type", "image/png" if name.lower().endswith(".cangqiong") else (mimetypes.guess_type(name)[0] or "image/png"))
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=2592000, immutable")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)
                return
        if u.path.startswith("/plaza/img/"):
            import mimetypes
            name = os.path.basename(u.path[len("/plaza/img/"):])
            path = os.path.join(_plaza.IMG_DIR, name)
            if not os.path.isfile(path):
                return self._send(404, {"error": "not_found"})
            with open(path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path.startswith("/avatar/"):
            import mimetypes
            from urllib.parse import unquote
            name = unquote(u.path[len("/avatar/"):])
            users = _auth.users_all()
            uu = users.get(name) or {}
            fn = uu.get("avatar", "")
            path = os.path.join(AVATAR_DIR, os.path.basename(fn)) if fn else ""
            if not path or not os.path.isfile(path):
                return self._send(404, {"error": "not_found"})
            with open(path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(fn)[0] or "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path == "/client/status":
            # 客户端本地 ComfyUI 管线：服务端只负责登记回传结果，不执行工作流
            _all = _client_jobs_all()
            jobs = _all[-50:]
            _server_public_ip_async()
            return self._send(200, {"ok": True, "server_side_inference": False, "client_jobs": len(_all),
                                     "latest": jobs[-5:]})
        if u.path == "/client/jobs":
            try:
                _lim = max(1, min(200, int((q.get("limit") or ["200"])[0])))
                _off = max(0, int((q.get("offset") or ["0"])[0]))
            except Exception:
                _lim, _off = 200, 0
            _all = _client_jobs_all()
            return self._send(200, {"ok": True, "total": len(_all), "jobs": read_client_jobs(_lim, _off)})
        if u.path == "/out":
            since = float((q.get("since") or ["0"])[0] or 0)
            client = (q.get("cid") or ["default"])[0] or "default"
            items, newest = read_out_since(since, client)
            return self._send(200, {"items": items, "since": newest})
        return self._send(404, {"error": "not_found"})

    def do_POST(self):
        self._reqlog("POST")
        if os.path.exists(MAINT_FILE):
            _p2 = urlparse(self.path).path
            _allow2 = ("/auth/login", "/auth/register", "/auth/me",
                       "/pay/config", "/pay/toggle", "/users", "/audit", "/i18n/translate")
            if _p2 not in _allow2:
                return self._send(503, {"error": "maintenance", "message": MAINT_MSG})
        if not _check_token(self):
            return self._send(401, {"error": "unauthorized"})
        _p = urlparse(self.path).path
        ok, retry, why = rate_check(self, _p)
        if not ok:
            self.send_response(429)
            body = json.dumps({"error": why, "retry_after": retry,
                               "message": "请求过于频繁，请稍后再试"}, ensure_ascii=False).encode()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Retry-After", str(retry))
            self.end_headers()
            self.wfile.write(body)
            return
        if _p in ("/gen", "/client/gen") and pending_gen_count() >= MAX_PENDING_GEN:
            return self._send(429, {"error": "queue_full", "retry_after": 5,
                                    "message": f"队列已满（最多 {MAX_PENDING_GEN} 个排队），请稍后再试"})
        u = urlparse(self.path)
        body = self._body()
        if u.path.startswith("/plan3d/"):
            _p3user = _auth.resolve(_req_token(self, body))
            try:
                _p3rank = _auth.rank(_p3user.get("perm"))
            except Exception:
                _p3rank = 0
            return _plan3d.handle_post(self, u.path, body, _p3user, rank=_p3rank)
        if u.path == "/client/submit":
            # 客户端已在本机 ComfyUI 完成生成，提交工作流快照与成品图引用；服务端不做任何推理
            try:
                wf = body.get("workflow")
                if not isinstance(wf, (dict, list)) or not wf:
                    return self._send(400, {"error": "bad_workflow", "message": "缺少有效的 ComfyUI 工作流"})
                # 工作流快照大小上限（512 KB 序列化后），避免超大/恶意载荷写满登记文件
                try:
                    _wf_size = len(json.dumps(wf, ensure_ascii=False).encode("utf-8"))
                except Exception:
                    return self._send(400, {"error": "bad_workflow", "message": "工作流无法序列化"})
                if _wf_size > 512 * 1024:
                    return self._send(413, {"error": "workflow_too_large", "message": "工作流快照过大（上限 512 KB）"})
                user = _auth.resolve(_req_token(self, body))
                def _num(key, lo, hi, integer=False):
                    """把可选数值字段限制在合理区间；非数值/缺失返回 None，不抛异常。"""
                    v = body.get(key)
                    if v is None or isinstance(v, bool):
                        return None
                    try:
                        x = float(v)
                    except Exception:
                        return None
                    if x != x or x in (float("inf"), float("-inf")):
                        return None
                    x = max(lo, min(hi, x))
                    return int(round(x)) if integer else x
                job = {
                    "kind": str(body.get("kind") or "image")[:20],
                    "prompt": str(body.get("prompt") or "")[:4000],
                    "negative": str(body.get("negative") or "")[:2000],
                    "workflow": wf,
                    "width": _num("width", 16, 16384, True), "height": _num("height", 16, 16384, True),
                    "steps": _num("steps", 1, 200, True), "cfg": _num("cfg", 0, 100),
                    "seed": _num("seed", 0, 2 ** 63, True),
                    "model": str(body.get("model") or "")[:200],
                    "client": str(body.get("client") or "")[:120],
                    "comfy_url": str(body.get("comfy_url") or "")[:200],
                    "user": user.get("name") or "",
                    "source": "client_comfyui",
                }
                jid = append_client_job(job)
                return self._send(200, {"ok": True, "id": jid, "status": "client_done"})
            except Exception as e:
                return self._send(400, {"error": "bad_request", "message": str(e)[:200]})
        if u.path == "/client/result":
            # 客户端上传本地 ComfyUI 产出的成品图（data URL 或 base64），服务端只落盘
            try:
                raw_b64 = str(body.get("image") or "")
                if "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                data = base64.b64decode(raw_b64, validate=True)
                if not data:
                    return self._send(400, {"error": "empty_image"})
                if len(data) > 25 * 1024 * 1024:
                    return self._send(413, {"error": "too_large"})
                # 只接受真实图片的魔数（PNG / JPEG / WebP / GIF），避免把任意二进制存成 .png 供下载
                if not (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" or (data[:4] == b"RIFF" and data[8:12] == b"WEBP") or data[:6] in (b"GIF87a", b"GIF89a")):
                    return self._send(400, {"error": "not_an_image"})
                name = save_client_result(str(body.get("job_id") or ""), data)
                try:
                    prune_client_results(100)
                except Exception:
                    pass
                return self._send(200, {"ok": True, "file": name})
            except Exception as e:
                return self._send(400, {"error": "bad_image", "message": str(e)[:160]})
        if u.path == "/select_case":
            case = body.get("case")
            ui = read_ui()
            ui["case"] = case
            _write_json(UIFILE, ui)
            cid = append_cmd({"kind": "select_case", "case": case})
            return self._send(200, {"ok": True, "cmd_id": cid})
        if u.path == "/select_model":
            case = body.get("case")
            model = body.get("model")
            index = body.get("index")
            ui = read_ui()
            ui["case"] = case
            ui["model"] = model
            if index is not None:
                ui["model_index"] = index
            _write_json(UIFILE, ui)
            cid = append_cmd({"kind": "select_model", "case": case,
                              "model": model, "index": index})
            return self._send(200, {"ok": True, "cmd_id": cid})
        if u.path == "/llm":
            enabled = bool(body.get("enabled"))
            ui = read_ui()
            ui["llm_translate"] = enabled
            _write_json(UIFILE, ui)
            cid = append_cmd({"kind": "set_llm", "enabled": enabled})
            return self._send(200, {"ok": True, "enabled": enabled, "cmd_id": cid})
        if u.path == "/res":
            try:
                w = int(body.get("width") or 0)
                h = int(body.get("height") or 0)
            except Exception:
                return self._send(400, {"error": "bad_res"})
            if w <= 0 or h <= 0:
                return self._send(400, {"error": "bad_res"})
            cid = append_cmd({"kind": "set_res", "width": w, "height": h})
            return self._send(200, {"ok": True, "width": w, "height": h, "cmd_id": cid})
        if u.path == "/queue":
            cid = append_cmd({"kind": "queue", "client": body.get("client_id")})
            return self._send(200, {"ok": True, "cmd_id": cid})
        if u.path == "/help":
            cid = append_cmd({"kind": "help", "client": body.get("client_id")})
            return self._send(200, {"ok": True, "cmd_id": cid})
        if u.path == "/queue/move":
            _u = _auth.resolve(_req_token(self, body))
            if _auth.rank(_u.get("perm")) < 5:
                return self._send(403, {"error": "forbidden", "message": "仅云顶/苍穹可调整顺序"})
            try:
                _idx = int(body.get("index") or 0)
            except Exception:
                return self._send(400, {"error": "bad_index"})
            if _idx <= 0:
                return self._send(400, {"error": "bad_index"})
            append_cmd({"kind": "queue_move", "cmd_id": str(body.get("cmd_id") or ""),
                        "index": _idx})
            return self._send(200, {"ok": True})
        if u.path in ("/stop", "/interrupt"):
            _u = _auth.resolve(_req_token(self, body))
            if _u.get("anon"):
                return self._send(403, {"error": "forbidden", "message": "请先登录"})
            try:
                with open(os.path.join(STATE, "bridge_requests.log"), "a", encoding="utf-8") as _f:
                    _f.write("%s stop-client ua=%s ref=%s\n" % (
                        time.strftime("%H:%M:%S"),
                        (self.headers.get("User-Agent") or "")[:80],
                        (self.headers.get("Referer") or "")[:80]))
            except Exception:
                pass
            results = {}
            try:
                req = urllib.request.Request(COMFY + "/interrupt", data=b"{}",
                                             headers={"Content-Type": "application/json"})
                results["interrupt"] = urllib.request.urlopen(req, timeout=10).getcode()
            except Exception as e:
                results["interrupt"] = str(e)[:80]
            try:
                req = urllib.request.Request(COMFY + "/queue",
                                             data=json.dumps({"clear": True}).encode(),
                                             headers={"Content-Type": "application/json"})
                results["clear"] = urllib.request.urlopen(req, timeout=10).getcode()
            except Exception as e:
                results["clear"] = str(e)[:80]
            append_cmd({"kind": "stop"})
            # 模型加载阶段 interrupt 可能空放，1.5 秒后补一次
            def _retry_stop():
                import time as _t3
                _t3.sleep(1.5)
                try:
                    _r2 = urllib.request.Request(COMFY + "/interrupt", data=b"{}",
                                                 headers={"Content-Type": "application/json"})
                    urllib.request.urlopen(_r2, timeout=8).read()
                    _r3 = urllib.request.Request(COMFY + "/queue",
                                                 data=json.dumps({"clear": True}).encode(),
                                                 headers={"Content-Type": "application/json"})
                    urllib.request.urlopen(_r3, timeout=8).read()
                except Exception:
                    pass
            threading.Thread(target=_retry_stop, daemon=True).start()
            _append_out({"cmd_id": "stop", "kind": "gen_progress", "text": "已发送应急停堆指令"})
            return self._send(200, {"ok": True, "detail": results})
        if u.path in ("/steps", "/level"):
            try:
                v = int(body.get("value") or 0)
            except Exception:
                return self._send(400, {"error": "bad_value"})
            if v <= 0:
                return self._send(400, {"error": "bad_value"})
            kind = "set_steps" if u.path == "/steps" else "set_level"
            cid = append_cmd({"kind": kind, "value": v})
            return self._send(200, {"ok": True, "cmd_id": cid, "value": v})
        if u.path in ("/video_gen", "/music_gen"):
            if not (body.get("prompt") or body.get("tags") or (u.path == "/video_gen" and body.get("image"))):
                return self._send(400, {"error": "empty_prompt"})
            if u.path == "/video_gen" and body.get("image"):
                _img = str(body.get("image") or "")
                try:
                    _raw = base64.b64decode(_img.split(",", 1)[1] if "," in _img else _img)
                except Exception:
                    return self._send(400, {"error": "bad_image", "message": "参考图片格式无效"})
                if len(_raw) > 8 * 1024 * 1024:
                    return self._send(400, {"error": "image_too_large", "message": "参考图片过大（上限 8MB）"})
            cid = uuid.uuid4().hex[:12]
            kind = "video" if u.path == "/video_gen" else "music"
            _append_out({"cmd_id": cid, "kind": "gen_progress", "text": "已提交，等待 GPU…"})
            threading.Thread(target=_media_worker, args=(cid, kind, body), daemon=True).start()
            return self._send(200, {"ok": True, "cmd_id": cid})
        if u.path == "/set_loras":
            loras = (body.get("loras") or "").strip()
            if not loras:
                return self._send(400, {"error": "empty_loras"})
            cid = append_cmd({"kind": "set_loras", "loras": loras})
            return self._send(200, {"ok": True, "cmd_id": cid})
        if u.path == "/set_loras_list":
            return self._send(200, {"ok": True})
        if u.path == "/i2i":
            img = (body.get("image") or "")
            if "," in img:
                img = img.split(",", 1)[1]
            prompt = (body.get("prompt") or "").strip()
            neg = (body.get("negative") or "").strip()
            if not img or not prompt:
                return self._send(400, {"error": "empty"})
            try:
                raw = base64.b64decode(img)
            except Exception:
                return self._send(400, {"error": "bad_image"})
            w = int(body.get("width") or 768)
            h = int(body.get("height") or 1024)
            w = max(256, min(1536, w // 16 * 16))
            h = max(256, min(1536, h // 16 * 16))
            denoise = float(body.get("denoise") or 0.55)
            denoise = max(0.1, min(1.0, denoise))
            _user, _ip, _err = _gate(self, body, "图生图")
            if _err:
                return self._send(429 if _err.get("error") == "limited" else 403, _err)
            prompt = _strip_a1111_args(prompt)
            os.makedirs(I2I_UPLOAD_DIR, exist_ok=True)
            _ext = ".jpg" if raw[:3] == b"\xff\xd8\xff" else ".png"
            _path = os.path.join(I2I_UPLOAD_DIR, "i2i_%s%s" % (uuid.uuid4().hex, _ext))
            try:
                with open(_path, "wb") as _f:
                    _f.write(raw)
            except Exception as e:
                return self._send(500, {"error": "save_failed", "detail": str(e)[:120]})
            cid = uuid.uuid4().hex[:12]
            _auth.audit_add(_ip, "图生图", _user.get("name", "未登录"),
                            {"prompt": prompt[:20000], "negative": (neg or "")[:20000],
                             "denoise": denoise, "cmd_id": cid})
            append_cmd({"id": cid, "kind": "i2i", "image_path": _path,
                        "prompt": prompt, "negative": neg,
                        "width": w, "height": h, "denoise": denoise})
            return self._send(200, {"ok": True, "cmd_id": cid})


        if u.path == "/policy/min_version":
            _u = _auth.resolve(_req_token(self, body))
            if _auth.rank(_u.get("perm")) < 6:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹可设置"})
            import re as _re
            _v = str(body.get("version") or "").strip()
            if _v and not _re.fullmatch(r"[Vv]?\d+\.\d+\.\d+", _v):
                return self._send(400, {"error": "bad_version"})
            try:
                with open(MINVER_FILE, "w", encoding="utf-8") as f:
                    f.write(_v)
            except Exception as e:
                return self._send(500, {"error": str(e)[:120]})
            _auth.audit_add(_req_ip(self), "版本管控", _u.get("name", ""), {"min_version": _v})
            return self._send(200, {"ok": True, "min_version": _v})

        # ---------- 支付（仅苍穹 + 本地开关控制） ----------
        if u.path == "/pay/config":
            _u = _auth.resolve(_req_token(self, body))
            if _auth.rank(_u.get("perm")) < 7:
                return self._send(200, {"ok": True, "enabled": False, "reason": "forbidden"})
            _wx = os.path.join(PAY_DIR, "pay_wechat.png")
            _ali = os.path.join(PAY_DIR, "pay_alipay.png")
            def _qr_ok(p):
                try:
                    return os.path.isfile(p) and os.path.getsize(p) > 10 * 1024
                except Exception:
                    return False
            _ok_wx, _ok_ali = _qr_ok(_wx), _qr_ok(_ali)
            _flag = os.path.exists(PAY_FLAG)
            _reason = "ok"
            if not _flag:
                _reason = "flag_off"
            elif not (_ok_wx and _ok_ali):
                _reason = "qr_missing"
            _on = _flag and _ok_wx and _ok_ali and _auth.rank(_u.get("perm")) >= 7
            return self._send(200, {"ok": True, "enabled": bool(_on),
                                    "reason": _reason,
                                    "qr_wx": _ok_wx, "qr_ali": _ok_ali})
        if u.path == "/pay/toggle":
            _u = _auth.resolve(_req_token(self, body))
            if _auth.rank(_u.get("perm")) < 7:
                return self._send(403, {"error": "forbidden", "message": "仅终梦可操作"})
            try:
                if body.get("enabled"):
                    os.makedirs(os.path.dirname(PAY_FLAG), exist_ok=True)
                    open(PAY_FLAG, "w", encoding="utf-8").write("1")
                else:
                    if os.path.exists(PAY_FLAG):
                        os.remove(PAY_FLAG)
            except Exception as e:
                return self._send(500, {"error": str(e)[:120]})
            try:
                _auth.audit_add(_req_ip(self), "支付开关",
                                _u.get("name", ""),
                                {"enabled": os.path.exists(PAY_FLAG)})
            except Exception:
                pass
            return self._send(200, {"ok": True, "enabled": os.path.exists(PAY_FLAG)})

        # ---------- 账号 ----------
        if u.path == "/audit_add":
            _auth.audit_add(str(body.get("ip") or "qq"), str(body.get("kind") or "文生图"),
                            str(body.get("user") or "龙江-QQ"))
            return self._send(200, {"ok": True})
        if u.path == "/auth/login":
            _ip = _client_ip(self)
            _nm = (body.get("name") or "").strip()
            r = _auth.login(_nm, body.get("password") or "", _ip)
            if r.get("ok"):
                _auth.audit_add(_ip, "登录", _nm)
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/auth/register":
            _ip = _client_ip(self)
            _nm = (body.get("name") or "").strip()
            r = _auth.register(_nm, body.get("password") or "", _ip)
            if r.get("ok"):
                _auth.audit_add(_ip, "注册", _nm)
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/auth/me":
            user = _auth.resolve(_req_token(self, body))
            if not user.get("anon"):
                _auth.set_last_ip(user.get("name"), _client_ip(self))
            return self._send(200, {"ok": True, "user": user})
        if u.path == "/prefs":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            r = _auth.set_prefs(user.get("name"), body.get("prefs") or {})
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/users":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 1:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹/终梦可查看人员名单"})
            return self._send(200, {"ok": True, "users": self._public_users(user.get("name", ""))})
        if u.path == "/users/delete":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            _target = (body.get("user") or "").strip()
            if _auth.users_all().get(_target, {}).get("perm") == HIDDEN_PERM and user.get("perm") != HIDDEN_PERM:
                return self._send(403, {"error": "forbidden"})
            r = _auth.delete_user(_target, user.get("name", ""))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/users/perm":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            _target = (body.get("user") or "").strip()
            _newperm = (body.get("perm") or "").strip()
            if _target == "舟叶" and _newperm != "终梦":
                return self._send(403, {"error": "不能修改舟叶的权限"})
            _users = _auth.users_all()
            if user.get("perm") != HIDDEN_PERM:
                if _newperm == HIDDEN_PERM or _users.get(_target, {}).get("perm") == HIDDEN_PERM:
                    return self._send(403, {"error": "forbidden"})
            r = _auth.set_perm(_target, _newperm)
            return self._send(200 if r.get("ok") else 400, r)
        # ---------- 审计 ----------
        if u.path == "/audit":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 5:
                return self._send(403, {"error": "forbidden"})
            return self._send(200, {"ok": True, "items": self._mask_audit(_auth.audit_list(5000), user.get("name", ""))})
        if u.path == "/audit/clear":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 6:
                return self._send(403, {"error": "forbidden"})
            return self._send(200, _auth.clear_audit())
        if u.path == "/audit/delete":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 6:
                return self._send(403, {"error": "forbidden"})
            try:
                ts = float(body.get("ts") or 0)
            except Exception:
                return self._send(400, {"error": "bad_ts"})
            return self._send(200, _auth.delete_audit(ts))
        if u.path == "/admin/warn":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            _target = (body.get("user") or "").strip()
            if _auth.users_all().get(_target, {}).get("perm") == HIDDEN_PERM and user.get("perm") != HIDDEN_PERM:
                return self._send(403, {"error": "forbidden"})
            r = _auth.warn(_target, user.get("name", ""),
                           (body.get("reason") or "").strip())
            return self._send(200, r)
        if u.path == "/admin/ban":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹级可封禁"})
            _target = (body.get("user") or "").strip()
            if _auth.users_all().get(_target, {}).get("perm") == HIDDEN_PERM and user.get("perm") != HIDDEN_PERM:
                return self._send(403, {"error": "forbidden"})
            r = _auth.ban((body.get("ip") or "").strip(), _target)
            if (body.get("user") or "").strip():
                _auth.set_banned_flag(body["user"].strip(), True)
            _auth.warn((body.get("user") or "").strip(), user.get("name", ""), "封禁")
            return self._send(200, r)
        if u.path == "/admin/unban":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            _target = (body.get("user") or "").strip()
            if _auth.users_all().get(_target, {}).get("perm") == HIDDEN_PERM and user.get("perm") != HIDDEN_PERM:
                return self._send(403, {"error": "forbidden"})
            r = _auth.unban((body.get("ip") or "").strip(), _target)
            if (body.get("user") or "").strip():
                _auth.set_banned_flag(body["user"].strip(), False)
            return self._send(200, r)
        if u.path == "/admin/limit":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            _target = (body.get("user") or "").strip()
            if _auth.users_all().get(_target, {}).get("perm") == HIDDEN_PERM and user.get("perm") != HIDDEN_PERM:
                return self._send(403, {"error": "forbidden"})
            try:
                cnt = int(body.get("count") or 0)
                mins = int(body.get("minutes") or 0)
            except Exception:
                return self._send(400, {"error": "bad_limit"})
            if cnt <= 0 or mins <= 0:
                return self._send(400, {"error": "bad_limit"})
            return self._send(200, _auth.set_limit((body.get("user") or "").strip(), cnt, mins))
        if u.path == "/avatar":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            img = str(body.get("image_data") or "")
            if not img:
                return self._send(400, {"error": "empty"})
            if "," in img:
                head, b64 = img.split(",", 1)
                mime = head.split(";")[0].replace("data:", "") or "image/png"
            else:
                b64, mime = img, "image/png"
            try:
                raw = base64.b64decode(b64)
            except Exception:
                return self._send(400, {"error": "bad_image"})
            if len(raw) > 8 * 1024 * 1024:
                return self._send(400, {"error": "too_large"})
            ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime, ".png")
            os.makedirs(AVATAR_DIR, exist_ok=True)
            fn = "%s_%s%s" % (hashlib.md5(user.get("name", "").encode()).hexdigest()[:10], uuid.uuid4().hex[:8], ext)
            with open(os.path.join(AVATAR_DIR, fn), "wb") as f:
                f.write(raw)
            r = _auth.set_avatar(user.get("name", ""), fn)
            return self._send(200, r)
        if u.path == "/plaza/upload":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            prompt = str(body.get("prompt") or "").strip()
            model = str(body.get("model") or "").strip()
            if not prompt:
                return self._send(400, {"error": "empty_prompt"})
            data = None
            ext = ".png"
            image_file = str(body.get("image_file") or "").strip()
            if image_file:
                fn = os.path.basename(image_file)
                fp = os.path.join(IMG_DIR, fn)
                if not os.path.isfile(fp) or os.path.getsize(fp) > 25 * 1024 * 1024:
                    return self._send(400, {"error": "bad_image"})
                data = _cq_read_maybe(fp)
                ext = ".png" if fn.lower().endswith(".cangqiong") else (os.path.splitext(fn)[1].lower() or ".png")
            else:
                img = str(body.get("image_data") or "")
                if not img:
                    return self._send(400, {"error": "empty_image"})
                if "," in img:
                    head, b64 = img.split(",", 1)
                    mime = head.split(";")[0].replace("data:", "") or "image/png"
                else:
                    b64, mime = img, "image/png"
                try:
                    data = base64.b64decode(b64)
                except Exception:
                    return self._send(400, {"error": "bad_image"})
                if len(data) > 25 * 1024 * 1024:
                    return self._send(400, {"error": "too_large"})
                ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime, ".png")
            try:
                _ref_data, _ref_ext = _decode_img_field(body.get("ref_data"))
            except Exception:
                return self._send(400, {"error": "bad_ref"})
            _denoise = _parse_denoise_field(body.get("denoise"))
            if data:
                data = _cq_clean_share(data)
            rec = _plaza.add(user.get("name", ""), prompt, model, data, ext,
                             width=body.get("width"), height=body.get("height"),
                             steps=body.get("steps"), tier=body.get("tier"), title=body.get("title"),
                             ref_data=_ref_data, ref_ext=_ref_ext, denoise=_denoise)
            try:
                _auth.audit_add(_req_ip(self), "好图广场", user.get("name", ""), {"id": rec["id"]})
            except Exception:
                pass
            return self._send(200, {"ok": True, "id": rec["id"], "status": "pending"})
        if u.path == "/friends/respond":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            r = _friends.respond(str(body.get("id") or ""), user.get("name", ""),
                                 bool(body.get("accept")))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/friends/add":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            r = _friends.add(user.get("name", ""), str(body.get("user") or ""))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/rankings/models/loras":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹及以上可编辑排名"})
            try:
                _mr = _read_json(os.path.join(STATE, "model_rankings.json"), {"by_case": {}})
                _mid = str(body.get("id") or "")
                _loras = str(body.get("loras") or "").strip()
                _done = False
                for _arr in _mr.get("by_case", {}).values():
                    for _e in _arr:
                        if str(_e.get("id")) == _mid:
                            _e["loras"] = _loras
                            _done = True
                            break
                    if _done: break
                if not _done:
                    return self._send(404, {"error": "not_found"})
                io.open(os.path.join(STATE, "model_rankings.json"), "w", encoding="utf-8").write(json.dumps(_mr, ensure_ascii=False, indent=2))
                return self._send(200, {"ok": True})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if u.path == "/rankings/models/add":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹及以上可编辑排名"})
            try:
                _mr = _read_json(os.path.join(STATE, "model_rankings.json"), {"by_case": {}})
                _cd = str(body.get("case") or "")
                _name = str(body.get("name") or "").strip()
                _model = str(body.get("model") or "").strip()
                if not _cd or not _name:
                    return self._send(400, {"error": "bad_request"})
                _arr = _mr.setdefault("by_case", {}).setdefault(_cd, [])
                if any(str(e.get("name", "")).lower() == _name.lower() for e in _arr):
                    return self._send(409, {"error": "exists"})
                _max_no = max([int(e.get("rank") or 0) for e in _arr if (e.get("category") or "单一") == "单一"] or [0])
                _id = "%s:s:%d" % (_cd, len(_arr))
                while any(str(e.get("id")) == _id for e in _arr):
                    _id = "%s:s:%d" % (_cd, int(_id.rsplit(":", 1)[1]) + 1)
                _arr.append({"id": _id, "name": _name, "rank": _max_no + 1, "desc": "",
                             "category": "单一", "loras": "", "model": _model or (_name + ".safetensors")})
                io.open(os.path.join(STATE, "model_rankings.json"), "w", encoding="utf-8").write(json.dumps(_mr, ensure_ascii=False, indent=2))
                return self._send(200, {"ok": True, "id": _id})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if u.path == "/rankings/models/delete":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹及以上可编辑排名"})
            try:
                _mr = _read_json(os.path.join(STATE, "model_rankings.json"), {"by_case": {}})
                _mid = str(body.get("id") or "")
                _done = False
                for _arr in _mr.get("by_case", {}).values():
                    for _i, _e in enumerate(list(_arr)):
                        if str(_e.get("id")) == _mid:
                            del _arr[_i]
                            _done = True
                            break
                    if _done: break
                if not _done:
                    return self._send(404, {"error": "not_found"})
                io.open(os.path.join(STATE, "model_rankings.json"), "w", encoding="utf-8").write(json.dumps(_mr, ensure_ascii=False, indent=2))
                return self._send(200, {"ok": True})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if u.path == "/rankings/models/save":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹及以上可编辑排名"})
            try:
                _mr = _read_json(os.path.join(STATE, "model_rankings.json"), {"by_case": {}})
                _mid = str(body.get("id") or "")
                _target = None
                _target_arr = None
                for _arr in _mr.get("by_case", {}).values():
                    for _e in _arr:
                        if str(_e.get("id")) == _mid:
                            _target = _e
                            _target_arr = _arr
                            break
                    if _target is not None:
                        break
                if _target is None:
                    return self._send(404, {"error": "not_found"})
                if body.get("name") is not None: _target["name"] = str(body.get("name"))
                if body.get("desc") is not None: _target["desc"] = str(body.get("desc"))
                if body.get("category") in ("组合", "单一"): _target["category"] = body.get("category")
                _new_cat = _target.get("category") or "单一"
                # rank 是“目标类别中的名次”（1 = 最前），不是并列比较值。
                _want = None
                if body.get("rank") is not None:
                    try: _want = int(body.get("rank"))
                    except Exception: _want = None
                # 其余条目保持原有相对顺序；相同 rank 时使用稳定排序，不能靠 id 字典序，
                # 否则相邻两项 rank 相同时会永远由 id 决定先后，看起来就是“改不了排名”。
                for _cat in ("组合", "单一"):
                    if _cat == _new_cat:
                        continue
                    _sub = [e for e in _target_arr if e is not _target and (e.get("category") or "单一") == _cat]
                    _sub.sort(key=lambda e: int(e.get("rank") or 999))
                    for _i, _e in enumerate(_sub, 1):
                        _e["rank"] = _i
                _sub = [e for e in _target_arr if e is not _target and (e.get("category") or "单一") == _new_cat]
                _sub.sort(key=lambda e: int(e.get("rank") or 999))
                if _want is None:
                    _want = len(_sub) + 1
                _pos = max(1, min(len(_sub) + 1, _want)) - 1
                _sub.insert(_pos, _target)
                for _i, _e in enumerate(_sub, 1):
                    _e["rank"] = _i
                io.open(os.path.join(STATE, "model_rankings.json"), "w", encoding="utf-8").write(json.dumps(_mr, ensure_ascii=False, indent=2))
                return self._send(200, {"ok": True})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if u.path == "/rankings/save":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹及以上可编辑排名"})
            try:
                _md = _read_json(MANIFEST, {"plugins": []})
                _disp = int(body.get("display") or 0)
                _done = False
                for _pl in _md.get("plugins", []):
                    for _c in _pl.get("cases", []):
                        if int(_c.get("display", 0)) == _disp:
                            if body.get("rank") is not None:
                                try: _c["rank"] = int(body.get("rank"))
                                except Exception: pass
                            if body.get("name") is not None: _c["name"] = str(body.get("name"))
                            if body.get("intro") is not None: _c["intro"] = str(body.get("intro"))
                            if body.get("category") in ("组合", "单一"): _c["category"] = body.get("category")
                            _done = True
                            break
                    if _done: break
                if not _done:
                    return self._send(404, {"error": "not_found"})
                io.open(MANIFEST, "w", encoding="utf-8").write(json.dumps(_md, ensure_ascii=False, indent=2))
                return self._send(200, {"ok": True})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if u.path == "/chat/send":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            r = _chat.send(user.get("name", ""), str(body.get("to") or ""),
                           str(body.get("text") or ""),
                           type=str(body.get("type") or "text"),
                           file=str(body.get("file") or ""),
                           name=str(body.get("name") or ""),
                           size=int(body.get("size") or 0))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/chat/upload":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            raw = str(body.get("data") or "")
            if "," in raw:
                raw = raw.split(",", 1)[1]
            try:
                data = base64.b64decode(raw)
            except Exception:
                return self._send(400, {"error": "bad_data"})
            if len(data) > 25 * 1024 * 1024:
                return self._send(400, {"error": "too_large", "message": "文件不能超过 25MB"})
            nm = str(body.get("name") or "file")
            ext = os.path.splitext(nm)[1].lower()
            allow = {".png", ".jpg", ".jpeg", ".webp", ".gif",
                     ".pdf", ".zip", ".7z", ".rar", ".txt", ".md",
                     ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
                     ".mp3", ".wav", ".flac", ".mp4", ".webm"}
            if ext not in allow:
                return self._send(400, {"error": "bad_type", "message": "不支持的文件类型"})
            r = _chat.save_upload(data, nm)
            return self._send(200, r)
        if u.path == "/chat/report":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            r = _chat.report(user.get("name", ""), str(body.get("peer") or ""),
                             str(body.get("reason") or ""),
                             str(body.get("context") or ""))
            try:
                _auth.audit_add(_req_ip(self), "举报", user.get("name", ""), {"target": body.get("peer")})
            except Exception:
                pass
            return self._send(200, r)
        if u.path == "/chat/block":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            return self._send(200, _chat.block(user.get("name", ""), str(body.get("peer") or ""),
                                               bool(body.get("on"))))
        if u.path == "/chat/delete":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            return self._send(200, _chat.hide_conversation(user.get("name", ""), str(body.get("peer") or "")))
        if u.path == "/chat/mute":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            return self._send(200, _chat.set_mute(user.get("name", ""), str(body.get("peer") or ""),
                                                  bool(body.get("on"))))
        if u.path == "/chat/punish":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 6:
                return self._send(403, {"error": "forbidden", "message": "仅苍穹/终梦可处理举报"})
            r = _chat.punish(str(body.get("user") or ""), str(body.get("action") or ""),
                             int(body.get("hours") or 0), str(body.get("reason") or ""),
                             user.get("name", ""))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/plaza/review":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 4:
                return self._send(403, {"error": "forbidden"})
            r = _plaza.review(body.get("id"), str(body.get("action") or ""), user.get("name", ""), str(body.get("reason") or ""))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/plaza/takedown":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 5:
                return self._send(403, {"error": "forbidden"})
            r = _plaza.takedown(body.get("id"), user.get("name", ""), str(body.get("reason") or "管理员下架"))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/plaza/resubmit":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            prompt = str(body.get("prompt") or "").strip()
            model = str(body.get("model") or "").strip()
            if not prompt:
                return self._send(400, {"error": "empty_prompt"})
            data = None
            ext = ".png"
            image_file = str(body.get("image_file") or "").strip()
            if image_file:
                fn = os.path.basename(image_file)
                fp = os.path.join(IMG_DIR, fn)
                if os.path.isfile(fp) and os.path.getsize(fp) <= 25 * 1024 * 1024:
                    data = _cq_read_maybe(fp)
                    ext = ".png" if fn.lower().endswith(".cangqiong") else (os.path.splitext(fn)[1].lower() or ".png")
            else:
                img = str(body.get("image_data") or "")
                if img:
                    if "," in img:
                        head, b64 = img.split(",", 1)
                        mime = head.split(";")[0].replace("data:", "") or "image/png"
                    else:
                        b64, mime = img, "image/png"
                    try:
                        data = base64.b64decode(b64)
                    except Exception:
                        data = None
                    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime, ".png")
            try:
                _ref_data, _ref_ext = _decode_img_field(body.get("ref_data"))
            except Exception:
                return self._send(400, {"error": "bad_ref"})
            _denoise = _parse_denoise_field(body.get("denoise"))
            if data:
                data = _cq_clean_share(data)
            r = _plaza.resubmit(body.get("id"), user.get("name", ""), prompt, model, data, ext,
                                width=body.get("width"), height=body.get("height"),
                                steps=body.get("steps"), tier=body.get("tier"),
                                ref_data=_ref_data, ref_ext=_ref_ext, denoise=_denoise,
                                ref_remove=bool(body.get("ref_remove")))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/plaza/update":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            prompt = str(body.get("prompt") or "").strip()
            if not prompt:
                return self._send(400, {"error": "empty_prompt"})
            data = None
            ext = ".png"
            image_file = str(body.get("image_file") or "").strip()
            if image_file:
                fn = os.path.basename(image_file)
                fp = os.path.join(IMG_DIR, fn)
                if os.path.isfile(fp):
                    data = _cq_read_maybe(fp)
                    ext = ".png" if fn.lower().endswith(".cangqiong") else (os.path.splitext(fn)[1].lower() or ".png")
            else:
                img = str(body.get("image_data") or "")
                if img:
                    if "," in img:
                        head, b64 = img.split(",", 1)
                        mime = head.split(";")[0].replace("data:", "") or "image/png"
                    else:
                        b64, mime = img, "image/png"
                    try:
                        data = base64.b64decode(b64)
                    except Exception:
                        data = None
                    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(mime, ".png")
            try:
                _ref_data, _ref_ext = _decode_img_field(body.get("ref_data"))
            except Exception:
                return self._send(400, {"error": "bad_ref"})
            _denoise = _parse_denoise_field(body.get("denoise"))
            if data:
                data = _cq_clean_share(data)
            r = _plaza.update(body.get("id"), user.get("name", ""), str(body.get("title") or ""), prompt,
                              str(body.get("model") or ""), data, ext,
                              width=body.get("width"), height=body.get("height"),
                              steps=body.get("steps"), tier=body.get("tier"),
                              ref_data=_ref_data, ref_ext=_ref_ext, denoise=_denoise,
                              ref_remove=bool(body.get("ref_remove")))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/plaza/delete":
            user = _auth.resolve(_req_token(self, body))
            if user.get("anon"):
                return self._send(401, {"error": "unauthorized"})
            r = _plaza.remove(body.get("id"), user.get("name", ""))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/plaza/pin":
            user = _auth.resolve(_req_token(self, body))
            if _auth.rank(user.get("perm")) < 7:
                return self._send(403, {"error": "forbidden"})
            r = _plaza.set_pin(body.get("id"), body.get("amount"), body.get("time"))
            return self._send(200 if r.get("ok") else 400, r)
        if u.path == "/i18n/translate":
            lang = str(body.get("lang") or "").strip()
            raw = body.get("texts")
            texts = [str(x) for x in (raw if isinstance(raw, list) else [])][:200]
            if lang not in ("zh-TW", "ja", "en", "ko"):
                return self._send(200, {"ok": True, "lang": lang, "results": texts})
            with _I18N_LOCK:
                cache = _i18n_get_cache()
                if not isinstance(cache.get(lang), dict):
                    cache[lang] = {}
                cmap = cache[lang]
                miss = []
                for t in texts:
                    if t and t not in cmap and t not in miss:
                        miss.append(t)
                if miss:
                    got = None
                    try:
                        got = _i18n_request(miss, lang)
                    except Exception:
                        got = None
                    if got is not None and len(got) == len(miss):
                        for s, d in zip(miss, got):
                            cmap[s] = d
                    else:
                        for s in miss:
                            try:
                                g = _i18n_request([s], lang)
                                cmap[s] = g[0] if g else s
                            except Exception:
                                cmap[s] = s
                    try:
                        _write_json(I18N_CACHE_FILE, cache)
                    except Exception:
                        pass
                results = [cmap.get(t, t) for t in texts]
            return self._send(200, {"ok": True, "lang": lang, "results": results})

        if u.path == "/client/gen":
            # 客户端 ComfyUI 管线：客户端把工作流与参数发给桥接，桥接只做校验/转发到服务端 ComfyUI 执行。
            # 说明：本接口是 /gen 的姊妹入口，客户端不直接暴露 ComfyUI 时使用；工作流仍由客户端构造。
            try:
                wf = body.get("workflow")
                if not isinstance(wf, dict) or not wf:
                    return self._send(400, {"error": "bad_workflow", "message": "缺少有效的 ComfyUI 工作流"})
                # 与 /client/submit 一致的快照大小上限：工作流会写入 bot_cmd.jsonl 并转发给插件执行，超限直接拒绝
                try:
                    _wf_size = len(json.dumps(wf, ensure_ascii=False).encode("utf-8"))
                except Exception:
                    return self._send(400, {"error": "bad_workflow", "message": "工作流无法序列化"})
                if _wf_size > 512 * 1024:
                    return self._send(413, {"error": "workflow_too_large", "message": "工作流过大（上限 512 KB）"})
                _user, _ip, _err = _gate(self, body, "文生图")
                if _err:
                    return self._send(429 if _err.get("error") == "limited" else 403, _err)
                cid = append_cmd({"kind": "gen", "text": str(body.get("text") or ""), "workflow": wf,
                                  "client": body.get("client_id") or "cangqiong-client",
                                  "source": "client_comfyui"})
                _auth.audit_add(_ip, "文生图", _user.get("name", "未登录"),
                                {"prompt": str(body.get("prompt") or "")[:20000], "negative": str(body.get("negative") or "")[:20000],
                                 "cmd_id": cid, "status": "queued", "queue_pos": pending_gen_count() + 1,
                                 "perm": _user.get("perm", "")})
                return self._send(200, {"ok": True, "cmd_id": cid})
            except Exception as e:
                return self._send(400, {"error": "bad_request", "message": str(e)[:200]})
        if u.path == "/gen":
            text = (body.get("text") or "").strip()
            if not text:
                return self._send(400, {"error": "empty_text"})
            _user, _ip, _err = _gate(self, body, "文生图")
            if _err:
                return self._send(429 if _err.get("error") == "limited" else 403, _err)
            text = _strip_a1111_args(text)
            cid = append_cmd({"kind": "gen", "text": text, "client": body.get("client_id")})
            _pos = pending_gen_count() + 1
            _apos, _aneg = _split_pos_neg(text)
            _auth.audit_add(_ip, "文生图", _user.get("name", "未登录"),
                            {"prompt": _apos[:20000], "negative": _aneg[:20000], "cmd_id": cid,
                             "status": "queued", "queue_pos": _pos,
                             "perm": _user.get("perm", "")})
            return self._send(200, {"ok": True, "cmd_id": cid})
        if u.path == "/say":
            text = (body.get("text") or "").strip()
            if not text:
                return self._send(400, {"error": "empty_text"})
            cid = append_cmd({"kind": "say", "text": text, "client": body.get("client_id")})
            return self._send(200, {"ok": True, "cmd_id": cid})
        return self._send(404, {"error": "not_found"})




# ================= 图生图（直连 ComfyUI） =================
COMFY = "http://127.0.0.1:8188"
IMG_DIR = os.path.join(STATE, "bot_images")
I2I_UPLOAD_DIR = os.path.join(STATE, "i2i_uploads")
I2I_LORAS = [
    ("krea2_turbo_lora_rank_64_bf16.safetensors", 0.2),
    ("Krea2_Beautiful.safetensors", 1.2),
    ("Krea2_Hanaru.safetensors", 0.5),
    ("z3zz4-k2-5_c1-st6000.safetensors", 0.5),
    ("Detailer-KREA2.safetensors", 0.5),
    ("Krea2_DetailDoF.safetensors", 0.8),
    ("BreastSlider-KREA2-v2.safetensors", 0.8),
]




def _split_pos_neg(text: str):
    """从“正向提示词：X 反向提示词：Y 种子：Z”里拆出正/反向"""
    t = str(text or "")
    neg = ""
    m = re.search(r"反向提示词[：:]\s*(.*)", t, re.S)
    if m:
        neg = m.group(1)
        t = t[:m.start()]
    t = re.sub(r"^正向提示词[：:]\s*", "", t.strip())
    # 去掉 种子/参数尾巴
    for kw in ("种子：", "种子:", " 种子"):
        i = t.find(kw)
        if i > 0:
            t = t[:i]
    t = re.sub(r"\s+", " ", t).strip()
    neg = re.sub(r"\s+", " ", neg).strip()
    return t, neg


def _strip_a1111_args(text: str) -> str:
    """去掉 A1111 的 --ar/--width/--sampler 等参数，避免它们混进提示词"""
    import re as _re
    t = str(text or "")
    t = _re.sub(r"\s--(?:ar|width|height|cfg|steps|sampler|seed|negative_prompt|hires|denoise)\b[^-]*", " ", t)
    return " ".join(t.split())

def _append_out(obj):
    try:
        with open(OUTFILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _comfy_upload(name, raw):
    boundary = "----bridge" + uuid.uuid4().hex
    body = b""
    body += ("--%s\r\nContent-Disposition: form-data; name=\"image\"; filename=\"%s\"\r\n"
             "Content-Type: image/png\r\n\r\n" % (boundary, name)).encode()
    body += raw + b"\r\n"
    body += ("--%s\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n" % boundary).encode()
    body += ("--%s--\r\n" % boundary).encode()
    req = urllib.request.Request(COMFY + "/upload/image", data=body,
                                headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    d = json.loads(urllib.request.urlopen(req, timeout=60).read())
    return d.get("name")


def _i2i_worker(cid, image_name, prompt, negative, w, h, denoise):
    try:
        wf = {
            "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "krea2_turbo_fp8_scaled.safetensors", "weight_dtype": "default"}},
            "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_4b_fp8_scaled.safetensors", "type": "krea2"}},
            "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
            "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
            "5": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["2", 0]}},
            "40": {"class_type": "LoadImage", "inputs": {"image": image_name}},
            "41": {"class_type": "ImageScale", "inputs": {"image": ["40", 0], "upscale_method": "lanczos", "width": w, "height": h, "crop": "disabled"}},
            "42": {"class_type": "VAEEncode", "inputs": {"pixels": ["41", 0], "vae": ["3", 0]}},
        }
        prev, stage = ["1", 0], 20
        for n, wt in I2I_LORAS:
            wf[str(stage)] = {"class_type": "LoraLoaderModelOnly",
                              "inputs": {"model": prev, "lora_name": n, "strength_model": wt}}
            prev = [str(stage), 0]
            stage += 1
        wf["7"] = {"class_type": "KSampler", "inputs": {
            "model": prev, "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["42", 0],
            "seed": uuid.uuid4().int % 2147483647, "steps": 8, "cfg": 1.0,
            "sampler_name": "er_sde", "scheduler": "simple", "denoise": denoise}}
        wf["8"] = {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}}
        wf["9"] = {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": "%year%-%month%-%day%/I2I"}}
        _append_out({"cmd_id": cid, "kind": "gen_progress", "text": "图生图：已提交 ComfyUI"})
        req = urllib.request.Request(COMFY + "/prompt",
                                     data=json.dumps({"prompt": wf, "client_id": uuid.uuid4().hex}).encode(),
                                     headers={"Content-Type": "application/json"})
        pid = json.loads(urllib.request.urlopen(req, timeout=120).read())["prompt_id"]
        t0 = time.time()
        while time.time() - t0 < 600:
            hh = json.loads(urllib.request.urlopen(COMFY + "/history/" + pid, timeout=30).read())
            if pid in hh:
                files = [im["filename"] for node in hh[pid].get("outputs", {}).values()
                         for im in (node.get("images") or [])]
                outs = []
                for f in files:
                    src = os.path.join(r"C:\ComfyUI\ComfyUI_windows_portable\ComfyUI\output", f)
                    if not os.path.exists(src):
                        continue
                    dstname = "%d_i2i_%s" % (int(time.time()), f)
                    shutil.copy2(src, os.path.join(IMG_DIR, dstname))
                    # 同时归档到 D:\LongJiang\outputs\YYYY-MM-DD（与 SDGen 的输出目录一致）
                    try:
                        _now = time.localtime()
                        _day = time.strftime("%Y-%m-%d", _now)
                        _ad = os.path.join(r"D:\LongJiang\outputs", _day)
                        os.makedirs(_ad, exist_ok=True)
                        _ts = time.strftime("%H%M%S", _now)
                        _dst = os.path.join(_ad, "%s_%s" % (_ts, f))
                        _n = 1
                        while os.path.exists(_dst):
                            _n += 1
                            _dst = os.path.join(_ad, "%s_%s_%d" % (_ts, f, _n))
                        shutil.copy2(src, _dst)
                    except Exception:
                        pass
                    outs.append(dstname)
                _append_out({"cmd_id": cid, "kind": "gen_done", "images": outs,
                             "text": "图生图完成"})
                return
            time.sleep(4)
        _append_out({"cmd_id": cid, "kind": "gen_error", "text": "图生图超时"})
    except Exception as e:
        _append_out({"cmd_id": cid, "kind": "gen_error", "text": "图生图失败：" + str(e)[:200]})




# ================= 账号 / 权限 / 审计 =================


_server_pub = {"ts": 0.0, "ip": ""}


def _server_public_ip():
    """缓存 1 小时：本机出网公网 IP"""
    import urllib.request as _u
    import time as _t
    now = _t.time()
    if _server_pub["ip"] and now - _server_pub["ts"] < 3600:
        return _server_pub["ip"]
    proxies = []
    if PROXY_URL:
        proxies.append({"http": PROXY_URL, "https": PROXY_URL})
    proxies.append(None)   # 直连兜底（代理没开时）
    for p in proxies:
        for url in ("https://api.ipify.org", "https://ipv4.icanhazip.com", "http://ip-api.com/line?fields=query"):
            try:
                op = _u.build_opener(_u.ProxyHandler(p or {}))
                ip = op.open(url, timeout=8).read().decode().strip()
                if ip and len(ip) < 40 and ":" not in ip:
                    _server_pub["ip"] = ip
                    _server_pub["ts"] = now
                    return ip
            except Exception:
                continue
    return ""



def _server_public_ip_async():
    """后台线程刷新服务器公网 IP（非阻塞）。仅当已成功缓存过一次才触发刷新，避免外网不可达时反复尝试。"""
    try:
        if not _server_pub.get("ip"):
            return
        if time.time() - float(_server_pub.get("ts") or 0) < 3600:
            return
        if _server_pub.get("refreshing"):
            return
        _server_pub["refreshing"] = True
        def _work():
            try:
                _server_pub["ip"] = ""
                _server_pub["ts"] = 0.0
                _server_public_ip()
            finally:
                _server_pub["refreshing"] = False
        threading.Thread(target=_work, daemon=True).start()
    except Exception:
        pass

def _req_ip(handler) -> str:
    """请求来源地址（审计/限流用）。

    绝不在请求线程里做任何出站网络调用：本机直连（127.0.0.1）不再同步查询 api.ipify.org 等
    第三方服务来“替代”公网 IP（外网不可达时代理超时会让每个本机请求挂起数十秒）。
    服务器自身公网 IP 只读取后台线程刷新的缓存；未刷新时直接用回环地址。
    """
    try:
        pub = (handler.headers.get("X-Public-IP", "") or "").strip()
        if pub:
            return pub
        xff = handler.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()
        ip = handler.client_address[0]
        if ip in ("127.0.0.1", "::1"):
            return _server_pub.get("ip") or "127.0.0.1"
        return ip
    except Exception:
        return "?"


def _req_token(handler, body=None) -> str:
    t = handler.headers.get("X-Auth-Token", "")
    if t:
        return t
    if body:
        return str(body.get("token") or "")
    return ""


def _gate(handler, body, kind_label):
    """校验身份/封禁/限制，返回 (user_dict, ip, err_obj)"""
    ip = _req_ip(handler)
    tok = _req_token(handler, body)
    user = _auth.resolve(tok)
    if user.get("anon"):
        user = {"name": "龙江-TF", "perm": "步青", "anon": True}
    _is_local = False
    try:
        _is_local = handler.client_address[0] in ("127.0.0.1", "::1")
    except Exception:
        pass
    if (not _is_local) and _auth.is_banned(ip, user.get("name", "")):
        return user, ip, {"error": "banned", "message": "你已被封禁"}
    lim = _auth.check_limit(user.get("name", ""))
    if not lim.get("ok", True):
        return user, ip, {"error": "limited", "message": "已达使用限制",
                          "used": lim.get("used"), "count": lim.get("count"),
                          "retry_after": lim.get("retry")}
    return user, ip, None




# ================= 视频 / 音乐（Wan2.2 / ACE-Step） =================
def _comfy_post(wf):
    req = urllib.request.Request(
        COMFY + "/prompt",
        data=json.dumps({"prompt": wf, "client_id": uuid.uuid4().hex}).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=180).read())["prompt_id"]


def _comfy_wait(pid, timeout=1800):
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = json.loads(urllib.request.urlopen(COMFY + "/history/" + pid, timeout=30).read())
        if pid in h:
            return h[pid]
        time.sleep(6)
    return None


def _collect_files(entry):
    out = []
    for node in (entry or {}).get("outputs", {}).values():
        for key in ("images", "audio", "video"):
            for f in (node.get(key) or []):
                if isinstance(f, dict) and f.get("filename"):
                    out.append(f["filename"])
    return out


def _archive_output_daily(src, filename):
    r"""Mirror generated media into the familiar D:\LongJiang\outputs\YYYY-MM-DD folder."""
    try:
        now = time.localtime()
        day = time.strftime("%Y-%m-%d", now)
        folder = os.path.join(r"D:\LongJiang\outputs", day)
        os.makedirs(folder, exist_ok=True)
        ts = time.strftime("%H%M%S", now)
        base = os.path.basename(filename or "output.bin")
        dst = os.path.join(folder, "%s_%s" % (ts, base))
        n = 1
        while os.path.exists(dst):
            n += 1
            dst = os.path.join(folder, "%s_%s_%d" % (ts, base, n))
        shutil.copy2(src, dst)
        return dst
    except Exception:
        return None


def _media_worker(cid, kind, req):
    try:
        os.makedirs(IMG_DIR, exist_ok=True)
        if kind == "video":
            w = int(req.get("width") or 640) // 16 * 16
            h = int(req.get("height") or 368) // 16 * 16
            frames = int(req.get("frames") or 33)
            steps = int(req.get("steps") or 8)
            fps = float(req.get("fps") or 16)
            seed = int(req.get("seed") or uuid.uuid4().int % 2**31)
            prompt_text = str(req.get("prompt") or req.get("tags") or "让参考图自然运动，镜头缓慢推进").strip()
            ref_name = None
            _img = req.get("image") or ""
            if _img:
                try:
                    _raw = base64.b64decode(_img.split(",", 1)[1] if "," in _img else _img)
                    _ext = "jpg" if (("data:image/jpeg" in _img) or ("data:image/jpg" in _img)) else "png"
                    ref_name = _comfy_upload("video_ref_%s.%s" % (cid, _ext), _raw)
                except Exception as e:
                    raise RuntimeError("视频参考图上传失败：" + str(e)[:120])
            wf = {
                "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-TI2V-5B-Q4_K_M.gguf"}},
                "2": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": 5.0}},
                "3": {"class_type": "CLIPLoader",
                      "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan"}},
                "4": {"class_type": "CLIPTextEncode",
                      "inputs": {"text": prompt_text, "clip": ["3", 0]}},
                "5": {"class_type": "CLIPTextEncode",
                      "inputs": {"text": req.get("negative") or "low quality, blurry, watermark", "clip": ["3", 0]}},
                "6": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
                "7": {"class_type": "Wan22ImageToVideoLatent",
                      "inputs": {"vae": ["6", 0], "width": w, "height": h, "length": frames, "batch_size": 1}},
                "8": {"class_type": "KSampler",
                      "inputs": {"model": ["2", 0], "positive": ["4", 0], "negative": ["5", 0],
                                 "latent_image": ["7", 0], "seed": seed, "steps": steps, "cfg": 5.0,
                                 "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
                "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["6", 0]}},
                "10": {"class_type": "CreateVideo", "inputs": {"images": ["9", 0], "fps": fps, "codec": "h264"}},
                "11": {"class_type": "SaveVideo",
                       "inputs": {"video": ["10", 0], "filename_prefix": "LJ_VIDEO", "format": "mp4", "codec": "h264"}},
            }
            if ref_name:
                wf["12"] = {"class_type": "LoadImage", "inputs": {"image": ref_name}}
                wf["7"]["inputs"]["start_image"] = ["12", 0]
            _append_out({"cmd_id": cid, "kind": "gen_progress",
                         "text": "视频生成中：%dx%d / %d 帧 / %d 步%s（约 1-4 分钟）" %
                                  (w, h, frames, steps, "，已带起始参考图" if ref_name else "")})
        else:
            dur = float(req.get("duration") or 30)
            bpm = int(req.get("bpm") or 90)
            seed = int(req.get("seed") or uuid.uuid4().int % 2**31)
            tags = req.get("tags") or "warm piano, soft strings, gentle"
            lyrics = req.get("lyrics") or ""

            def enc(t, ly, neg=False):
                return {"class_type": "TextEncodeAceStepAudio1.5",
                        "inputs": {"clip": ["1", 1], "tags": t, "lyrics": ly, "seed": seed,
                                   "bpm": bpm, "duration": dur, "timesignature": "4",
                                   "language": "zh", "keyscale": "C major",
                                   "generate_audio_codes": (not neg),
                                   "cfg_scale": 2.0, "temperature": 0.85, "top_p": 0.9,
                                   "top_k": 0, "min_p": 0.0}}

            wf = {
                "1": {"class_type": "CheckpointLoaderSimple",
                      "inputs": {"ckpt_name": "ace_step_1.5_turbo_aio.safetensors"}},
                "20": enc(tags, lyrics),
                "21": enc("noise, low quality, distorted", "", neg=True),
                "22": {"class_type": "EmptyAceStep1.5LatentAudio",
                       "inputs": {"seconds": dur, "batch_size": 1}},
                "23": {"class_type": "KSampler",
                       "inputs": {"model": ["1", 0], "positive": ["20", 0], "negative": ["21", 0],
                                  "latent_image": ["22", 0], "seed": seed, "steps": 8, "cfg": 1.0,
                                  "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
                "24": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["23", 0], "vae": ["1", 2]}},
                "25": {"class_type": "SaveAudio",
                       "inputs": {"audio": ["24", 0], "filename_prefix": "LJ_MUSIC"}},
            }
            _append_out({"cmd_id": cid, "kind": "gen_progress",
                         "text": "音乐生成中：%.0f 秒 / BPM %d（约 30-90 秒）" % (dur, bpm)})

        pid = _comfy_post(wf)
        entry = _comfy_wait(pid)
        files = _collect_files(entry)
        if not files:
            _append_out({"cmd_id": cid, "kind": "gen_error", "text": "生成失败（无输出）"})
            return
        saved = []
        outdir = r"C:\ComfyUI\ComfyUI_windows_portable\ComfyUI\output"
        for f in files:
            src = os.path.join(outdir, f)
            if not os.path.exists(src):
                continue
            name = "%d_%s_%s" % (int(time.time()), kind, f)
            shutil.copy2(src, os.path.join(IMG_DIR, name))
            _archive_output_daily(src, f)
            saved.append(name)
        if kind == "video":
            _append_out({"cmd_id": cid, "kind": "gen_done", "videos": saved, "images": []})
        else:
            _append_out({"cmd_id": cid, "kind": "gen_done", "audios": saved, "images": []})
    except Exception as e:
        _append_out({"cmd_id": cid, "kind": "gen_error", "text": "%s失败：%s" % (kind, str(e)[:200])})


privacy_started = False

def main():
    host, port = "127.0.0.1", 1211
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"bridge listening on http://{host}:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

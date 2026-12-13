# -*- coding: utf-8 -*-
import json, os, time, threading, uuid
from auth import STATE as _AUTH_STATE
import friends as _friends

STATE = os.path.dirname(_AUTH_STATE)
CHAT = os.path.join(STATE, "chat.json")
FILES = os.path.join(STATE, "chat_files")
OWNER = "舟叶"
_lock = threading.Lock()
os.makedirs(FILES, exist_ok=True)


def _load():
    try:
        with open(CHAT, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    d.setdefault("messages", [])
    d.setdefault("blocks", {})
    d.setdefault("mutes", {})
    d.setdefault("chat_bans", {})
    d.setdefault("chat_limits", {})
    d.setdefault("warns", {})
    d.setdefault("hidden", {})
    d.setdefault("reports", [])
    return d


def _save(d):
    tmp = CHAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CHAT)


def _unread(peer, user):
    return sum(1 for m in _load().get("messages", [])
               if m.get("from") == peer and m.get("to") == user and not m.get("read"))


def contacts(user):
    d = _load()
    if user != OWNER:
        names = _friends.of(user)
    else:
        names = [OWNER] + [n for n in _friends.of(OWNER) if n not in (OWNER,)]
        for m in d.get("messages", []):
            frm, to = m.get("from"), m.get("to")
            if frm == OWNER and to and to not in names:
                names.append(to)
            if to == OWNER and frm and frm not in names:
                names.append(frm)
    out = []
    for n in names:
        st = status(user, n)
        _un = 0 if (n == OWNER or st.get("muted")) else _unread(n, user)
        out.append({"name": n, "unread": _un,
                    "blocked": st.get("blocked", False), "muted": st.get("muted", False)})
    return out


def _hidden_ts(d, user, peer):
    return float((d.get("hidden", {}).get(user, {}) or {}).get(peer, 0) or 0)


def history(a, b, limit=300):
    d = _load()
    cut = _hidden_ts(d, a, b)
    ms = [m for m in d.get("messages", [])
          if {m.get("from"), m.get("to")} == {a, b} and float(m.get("ts", 0)) > cut]
    ids = {m["id"] for m in ms if m.get("to") == a and not m.get("read")}
    if ids:
        with _lock:
            dd = _load()
            for mm in dd.get("messages", []):
                if mm.get("id") in ids:
                    mm["read"] = True
            _save(dd)
    return ms[-limit:]


def status(user, peer):
    d = _load()
    blocks = d.get("blocks", {})
    muted = d.get("mutes", {})
    ban = d.get("chat_bans", {}).get(user) or {}
    lim = d.get("chat_limits", {}).get(user) or {}
    return {
        "blocked": peer in (blocks.get(user) or []),
        "blocked_by": user in (blocks.get(peer) or []),
        "muted": (muted.get(user) or {}).get(peer, False),
        "chat_banned": bool(ban.get("until", 0) > time.time()) if ban else False,
        "limit_until": float(lim.get("until", 0) or 0),
    }


def can_send(user, to):
    d = _load()
    ban = d.get("chat_bans", {}).get(user) or {}
    if ban.get("until", 0) > time.time():
        return {"ok": False, "error": "你已被聊天封禁"}
    lim = d.get("chat_limits", {}).get(user) or {}
    if lim.get("until", 0) > time.time():
        if lim.get("count", 0) > 0:
            n = lim.get("used", 0)
            if n >= lim["count"]:
                return {"ok": False, "error": "聊天受限，请稍后再试"}
    if to in (d.get("blocks", {}).get(user) or []):
        return {"ok": False, "error": "你已拉黑对方，请先解除"}
    if user in (d.get("blocks", {}).get(to) or []):
        return {"ok": False, "error": "对方拒收消息"}
    return {"ok": True}


def send(frm, to, text="", type="text", file="", name="", size=0):
    frm = (frm or "").strip()
    to = (to or "").strip()
    text = (text or "").strip()
    if not frm or not to:
        return {"ok": False, "error": "参数错误"}
    if type not in ("text", "image", "file"):
        type = "text"
    if type == "text" and not text:
        return {"ok": False, "error": "消息为空"}
    if len(text) > 2000:
        text = text[:2000]
    if frm != OWNER and to not in _friends.of(frm) and to != OWNER:
        return {"ok": False, "error": "只能和好友聊天"}
    chk = can_send(frm, to)
    if not chk.get("ok"):
        return chk
    with _lock:
        d = _load()
        lim = d.setdefault("chat_limits", {}).get(frm) or {}
        if lim.get("until", 0) > time.time():
            lim["used"] = int(lim.get("used", 0)) + 1
            d["chat_limits"][frm] = lim
        ms = d.setdefault("messages", [])
        msg = {"id": "m%d" % int(time.time() * 1000), "from": frm, "to": to,
               "type": type, "text": text, "ts": time.time(), "read": False}
        if type != "text":
            msg.update({"file": file, "name": name, "size": int(size or 0)})
        ms.append(msg)
        d["messages"] = ms[-5000:]
        _save(d)
    return {"ok": True, "message": msg}


def block(user, peer, on):
    with _lock:
        d = _load()
        arr = d.setdefault("blocks", {}).setdefault(user, [])
        if on and peer not in arr:
            arr.append(peer)
        if (not on) and peer in arr:
            arr.remove(peer)
        _save(d)
    return {"ok": True}


def hide_conversation(user, peer):
    with _lock:
        d = _load()
        d.setdefault("hidden", {}).setdefault(user, {})[peer] = time.time()
        _save(d)
    return {"ok": True}


def set_mute(user, peer, on):
    with _lock:
        d = _load()
        d.setdefault("mutes", {}).setdefault(user, {})[peer] = bool(on)
        _save(d)
    return {"ok": True}


def report(frm, peer, reason, context=""):
    with _lock:
        d = _load()
        rec = {"id": uuid.uuid4().hex[:12], "from": frm, "to": peer,
               "ts": time.time(), "reason": (reason or "")[:500],
               "context": (context or "")[:2000], "status": "pending"}
        d.setdefault("reports", []).append(rec)
        d["reports"] = d["reports"][-2000:]
        _save(d)
    return {"ok": True, "report": rec}


def reports(limit=100):
    d = _load()
    return list(reversed(d.get("reports", [])))[:limit]


def punish(user, action, hours=0, reason="", by=""):
    with _lock:
        d = _load()
        now = time.time()
        if action == "ban":
            d.setdefault("chat_bans", {})[user] = {"until": now + 3650 * 86400,
                                                   "by": by, "reason": reason[:200], "ts": now}
        elif action == "limit":
            h = max(1, int(hours or 1))
            d.setdefault("chat_limits", {})[user] = {"until": now + h * 3600,
                                                     "count": 0, "used": 0,
                                                     "by": by, "reason": reason[:200], "ts": now}
        elif action == "warn":
            d.setdefault("warns", {}).setdefault(user, []).append(
                {"ts": now, "by": by, "reason": reason[:200]})
        elif action == "unban":
            d.get("chat_bans", {}).pop(user, None)
            d.get("chat_limits", {}).pop(user, None)
        else:
            return {"ok": False, "error": "未知操作"}
        _save(d)
    return {"ok": True}


def punish_state(user):
    d = _load()
    return {"ban": d.get("chat_bans", {}).get(user),
            "limit": d.get("chat_limits", {}).get(user),
            "warns": d.get("warns", {}).get(user, [])}


def save_upload(data, filename):
    safe = "".join(c for c in os.path.basename(filename or "file") if c.isalnum() or c in "._- ")[:80]
    if not safe:
        safe = "file"
    ext = os.path.splitext(safe)[1].lower()
    stored = uuid.uuid4().hex + ext
    with open(os.path.join(FILES, stored), "wb") as f:
        f.write(data)
    return {"ok": True, "file": stored, "name": safe, "size": len(data)}


def file_path(stored):
    p = os.path.join(FILES, os.path.basename(stored or ""))
    return p if os.path.isfile(p) else ""

# -*- coding: utf-8 -*-
"""苍穹小站 · 账号 / 权限 / 调用日志 / 封禁限制（桥接侧）"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time

STATE = os.environ.get("CQJH_STATE", r"D:\LongJiang\state") + os.sep + "auth"
USERS = os.path.join(STATE, "users.json")
AUDIT = os.path.join(STATE, "audit.jsonl")
BANS = os.path.join(STATE, "bans.json")
LIMITS = os.path.join(STATE, "limits.json")
SESS = os.path.join(STATE, "sessions.json")
WARNS = os.path.join(STATE, "warns.json")
IMG_MAP = os.path.join(STATE, "audit_images.json")

PERM_RANK = {"终梦": 7, "苍穹": 6, "云顶": 5, "潮汐": 4, "回廊": 3, "步青": 2, "尘间": 1}
_lock = threading.Lock()

os.makedirs(STATE, exist_ok=True)


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def hash_pw(pw: str, salt: str = "") -> str:
    salt = salt or secrets.token_hex(8)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 120000)
    return "%s$%s" % (salt, dk.hex())


def check_pw(pw: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except Exception:
        return False
    return secrets.compare_digest(hash_pw(pw, salt), stored)


def ensure_defaults():
    with _lock:
        users = _load(USERS, {})
        if "舟叶" not in users:
            users["舟叶"] = {"pw": hash_pw(os.environ.get("CQJH_ADMIN_PW", "change-me-please")), "perm": "苍穹",
                           "created": time.time(), "banned": False}
            _save(USERS, users)
        if not os.path.exists(AUDIT):
            open(AUDIT, "a", encoding="utf-8").close()
        _assign_uids(users)


def users_all() -> dict:
    return _load(USERS, {})




def _assign_uids(users=None):
    """按注册时间从 1 连续分配 UID（删除后自动补位）"""
    users = users if users is not None else _load(USERS, {})
    order = sorted(users.items(), key=lambda kv: (kv[1].get("created", 0), kv[0]))
    changed = False
    for idx, (k, v) in enumerate(order, 1):
        if v.get("uid") != idx:
            v["uid"] = idx
            changed = True
    if changed or users is not None:
        _save(USERS, users)
    return users

def public_user(name: str, u: dict) -> dict:
    return {"name": name, "uid": u.get("uid", 0), "perm": u.get("perm", "尘间"),
            "banned": bool(u.get("banned")), "created": u.get("created", 0),
            "avatar": u.get("avatar", "")}


# ---------------- 会话 ----------------
def _sessions() -> dict:
    return _load(SESS, {})


def login(name: str, pw: str, ip: str = ""):
    users = users_all()
    u = users.get(name)
    if not u or not check_pw(pw, u.get("pw", "")):
        return {"ok": False, "error": "账号或密码错误"}
    if u.get("banned"):
        return {"ok": False, "error": "该账号已被封禁"}
    if ip and ip not in ("127.0.0.1", "::1", "localhost"):
        with _lock:
            _all = users_all()
            if name in _all:
                _all[name]["last_ip"] = ip
                _save(USERS, _all)
    token = secrets.token_hex(16)
    with _lock:
        s = _sessions()
        now = time.time()
        s = {k: v for k, v in s.items() if v.get("ts", 0) > now - 7 * 86400}
        s[token] = {"user": name, "ts": now}
        _save(SESS, s)
    return {"ok": True, "token": token, "user": public_user(name, u)}


def register(name: str, pw: str, ip: str = ""):
    name = (name or "").strip()
    if not (2 <= len(name) <= 20):
        return {"ok": False, "error": "用户名长度需 2-20 个字符"}
    if len(pw or "") < 4:
        return {"ok": False, "error": "密码至少 4 位"}
    with _lock:
        users = users_all()
        if name in users:
            return {"ok": False, "error": "该用户名已存在"}
        users[name] = {"pw": hash_pw(pw), "perm": "尘间", "created": time.time(), "banned": False}
        if ip and ip not in ("127.0.0.1", "::1", "localhost"):
            users[name]["last_ip"] = ip
        _assign_uids(users)
        _save(USERS, users)
    return login(name, pw, ip)


def set_last_ip(name: str, ip: str):
    if not name or not ip or ip in ("127.0.0.1", "::1", "localhost"):
        return
    with _lock:
        users = users_all()
        if name in users and users[name].get("last_ip") != ip:
            users[name]["last_ip"] = ip
            _save(USERS, users)


def resolve(token: str):
    if not token:
        return {"name": "未登录", "perm": "尘间", "anon": True}
    s = _sessions()
    rec = s.get(token)
    if not rec:
        return {"name": "未登录", "perm": "尘间", "anon": True}
    users = users_all()
    u = users.get(rec["user"])
    if not u:
        return {"name": "未登录", "perm": "尘间", "anon": True}
    return {"name": rec["user"], "perm": u.get("perm", "尘间"),
            "avatar": u.get("avatar", ""), "anon": False}


PREFS_KEYS = ("bgAlpha", "cardAlpha", "textAlpha", "fontColor",
              "glassOn", "glassBlur", "wallBlur")


def get_prefs(name: str):
    users = _load(USERS, {})
    u = users.get(name) or {}
    p = u.get("prefs") or {}
    if not isinstance(p, dict):
        return {}
    return {k: p[k] for k in PREFS_KEYS if k in p}


def set_prefs(name: str, prefs):
    clean = {}
    if isinstance(prefs, dict):
        for k in ("bgAlpha", "cardAlpha", "textAlpha"):
            if k in prefs:
                try:
                    clean[k] = max(0, min(100, int(float(prefs[k]))))
                except Exception:
                    pass
        for k in ("glassBlur", "wallBlur"):
            if k in prefs:
                try:
                    clean[k] = max(0, min(24, int(float(prefs[k]))))
                except Exception:
                    pass
        if "glassOn" in prefs:
            clean["glassOn"] = bool(prefs.get("glassOn"))
        c = str(prefs.get("fontColor") or "").strip()
        if len(c) == 7 and c[0] == "#" and all(x in "0123456789abcdefABCDEF" for x in c[1:]):
            clean["fontColor"] = c.lower()
    with _lock:
        users = _load(USERS, {})
        u = users.get(name)
        if not u:
            return {"ok": False, "error": "not_found"}
        u["prefs"] = clean
        _save(USERS, users)
    return {"ok": True, "prefs": clean}


def rank(perm: str) -> int:
    return PERM_RANK.get(perm, 0)


# ---------------- 封禁 / 限制 / 警告 ----------------
def _bans():
    return _load(BANS, {"ips": [], "users": []})


def is_banned(ip: str, user: str) -> bool:
    b = _bans()
    return (ip in b.get("ips", [])) or (user in b.get("users", []))


def ban(ip: str = "", user: str = ""):
    with _lock:
        b = _bans()
        if ip and ip not in b.setdefault("ips", []):
            b["ips"].append(ip)
        if user and user not in b.setdefault("users", []):
            b["users"].append(user)
        _save(BANS, b)
    return {"ok": True}


def unban(ip: str = "", user: str = ""):
    with _lock:
        b = _bans()
        b["ips"] = [x for x in b.get("ips", []) if x != ip]
        b["users"] = [x for x in b.get("users", []) if x != user]
        _save(BANS, b)
    return {"ok": True}


def _limits():
    return _load(LIMITS, {})


def set_limit(user: str, count: int, minutes: int):
    with _lock:
        d = _limits()
        d[user] = {"count": int(count), "minutes": int(minutes)}
        _save(LIMITS, d)
    return {"ok": True}


def check_limit(user: str) -> dict:
    """返回 {ok, retry, used, count}"""
    rule = _limits().get(user)
    if not rule:
        return {"ok": True}
    window = max(1, int(rule.get("minutes", 60))) * 60
    count = max(1, int(rule.get("count", 10)))
    now = time.time()
    used = 0
    try:
        with open(AUDIT, encoding="utf-8") as f:
            for line in f:
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                if o.get("user") == user and now - float(o.get("ts", 0)) < window:
                    used += 1
    except FileNotFoundError:
        pass
    if used >= count:
        return {"ok": False, "used": used, "count": count,
                "retry": int(window - (now % window))}
    return {"ok": True, "used": used, "count": count}


def warn(user: str, by: str, reason: str = ""):
    with _lock:
        d = _load(WARNS, {})
        arr = d.setdefault(user, [])
        arr.append({"ts": time.time(), "by": by, "reason": reason})
        _save(WARNS, d)
    return {"ok": True, "count": len(arr)}


# ---------------- 审计 ----------------
def audit_add(ip: str, kind: str, user: str, extra: dict = None):
    rec = {"ts": time.time(), "ip": ip, "kind": kind, "user": user}
    if extra:
        rec.update(extra)
    try:
        with open(AUDIT, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass




def clear_audit():
    with _lock:
        try:
            open(AUDIT, "w", encoding="utf-8").close()
        except Exception as e:
            return {"ok": False, "error": str(e)}
    return {"ok": True}


def delete_audit(ts):
    with _lock:
        try:
            rows = []
            with open(AUDIT, encoding="utf-8") as f:
                for line in f:
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    if abs(float(o.get("ts", 0)) - float(ts)) < 0.0001:
                        continue
                    rows.append(o)
            with open(AUDIT, "w", encoding="utf-8") as f:
                for o in rows:
                    f.write(json.dumps(o, ensure_ascii=False) + "\n")
        except Exception as e:
            return {"ok": False, "error": str(e)}
    return {"ok": True}

def audit_list(limit: int = 300):
    rows = []
    try:
        with open(AUDIT, encoding="utf-8") as f:
            for line in f.readlines()[-2000:]:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    except FileNotFoundError:
        pass
    return rows[-limit:][::-1]




def delete_user(name: str, operator: str = ""):
    name = (name or "").strip()
    with _lock:
        users = users_all()
        if name not in users:
            return {"ok": False, "error": "用户不存在"}
        if name == operator:
            return {"ok": False, "error": "不能删除自己"}
        left = [k for k, v in users.items() if v.get("perm") == "苍穹" and k != name]
        if users[name].get("perm") == "苍穹" and not left:
            return {"ok": False, "error": "至少保留一个苍穹账号"}
        del users[name]
        _assign_uids(users)
        _save(USERS, users)
    return {"ok": True}



def add_images(cmd_id: str, files):
    if not cmd_id or not files:
        return
    with _lock:
        d = _load(IMG_MAP, {})
        d[cmd_id] = list(files)[:8]
        _save(IMG_MAP, d)


def get_images(cmd_id: str):
    if not cmd_id:
        return []
    return _load(IMG_MAP, {}).get(cmd_id, [])

def set_avatar(name: str, fname: str):
    with _lock:
        users = _load(USERS, {})
        if name not in users:
            return {"ok": False, "error": "not_found"}
        users[name]["avatar"] = fname
        _save(USERS, users)
    return {"ok": True, "avatar": fname}


def set_perm(user: str, perm: str):
    if perm not in PERM_RANK:
        return {"ok": False, "error": "无效权限"}
    with _lock:
        users = users_all()
        if user not in users:
            return {"ok": False, "error": "用户不存在"}
        users[user]["perm"] = perm
        _save(USERS, users)
    return {"ok": True}


def set_banned_flag(user: str, banned: bool):
    with _lock:
        users = users_all()
        if user not in users:
            return {"ok": False, "error": "用户不存在"}
        users[user]["banned"] = bool(banned)
        _save(USERS, users)
    return {"ok": True}


ensure_defaults()


def audit_update(cmd_id: str, status: str = "", extra: dict = None):
    """按 cmd_id 更新最近一条调用记录的状态（队列中/生成中/完成/失败）"""
    if not cmd_id:
        return
    with _lock:
        rows = []
        try:
            with open(AUDIT, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rows.append(json.loads(line))
                    except Exception:
                        continue
        except FileNotFoundError:
            return
        changed = False
        for o in reversed(rows):
            if o.get("cmd_id") == cmd_id:
                if status:
                    o["status"] = status
                    o["updated"] = time.time()
                if extra:
                    o.update(extra)
                changed = True
                break
        if changed:
            try:
                with open(AUDIT, "w", encoding="utf-8") as f:
                    for o in rows:
                        f.write(json.dumps(o, ensure_ascii=False) + "\n")
            except Exception:
                pass

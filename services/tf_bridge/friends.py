# -*- coding: utf-8 -*-
import json, os, time, uuid
import auth as _auth
import plaza as _plaza

STATE = os.path.dirname(_auth.STATE)
FRIENDS = os.path.join(STATE, "friends.json")
OWNER = "舟叶"


def _load():
    try:
        with open(FRIENDS, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        d = {}
    d.setdefault("by_user", {})
    d.setdefault("requests", [])
    return d


def _save(d):
    tmp = FRIENDS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, FRIENDS)


def of(user):
    names = list(_load().get("by_user", {}).get(user, []))
    if user != OWNER and OWNER not in names:
        names.insert(0, OWNER)
    return [n for n in names if n and n != user]


def is_friend(user, other):
    return other in of(user)


def entries(user):
    users = _auth.users_all()
    out = []
    for n in of(user):
        u = users.get(n) or {}
        out.append({"name": n, "uid": u.get("uid", 0), "perm": u.get("perm", ""), "avatar": u.get("avatar", "")})
    return out


def search(user, q):
    q = (q or "").strip().lower()
    users = _auth.users_all()
    out = []
    for n, u in users.items():
        if n == user:
            continue
        if q and q not in n.lower() and q not in str(u.get("uid", "")):
            continue
        out.append({"name": n, "uid": u.get("uid", 0), "perm": u.get("perm", ""), "avatar": u.get("avatar", "")})
        if len(out) >= 30:
            break
    return out


def add(user, friend):
    """发起好友申请（不再直接建立关系）"""
    users = _auth.users_all()
    friend = (friend or "").strip()
    if not friend or friend == user or friend not in users:
        return {"ok": False, "error": "用户不存在"}
    if is_friend(user, friend):
        return {"ok": True, "already": True, "message": "你们已经是好友"}
    d = _load()
    for r in d.get("requests", []):
        if r.get("from") == user and r.get("to") == friend and r.get("status") == "pending":
            return {"ok": True, "pending": True, "message": "申请已发送，等待对方通过"}
    req = {"id": uuid.uuid4().hex[:10], "from": user, "to": friend,
           "ts": time.time(), "status": "pending"}
    d.setdefault("requests", []).append(req)
    d["requests"] = d["requests"][-1000:]
    _save(d)
    return {"ok": True, "pending": True, "request": req, "message": "申请已发送，等待对方通过"}


def requests_for(user):
    d = _load()
    users = _auth.users_all()
    out = []
    for r in d.get("requests", []):
        if r.get("to") != user or r.get("status") != "pending":
            continue
        u = users.get(r.get("from")) or {}
        out.append({"id": r["id"], "from": r.get("from"), "uid": u.get("uid", 0),
                    "ts": r.get("ts", 0)})
    out.sort(key=lambda x: -x["ts"])
    return out


def request_count(user):
    return len(requests_for(user))


def respond(req_id, user, accept=True):
    with_id = (req_id or "").strip()
    d = _load()
    target = None
    for r in d.get("requests", []):
        if r.get("id") == with_id:
            target = r
            break
    if not target:
        # 允许用 from 名字直接处理
        for r in d.get("requests", []):
            if r.get("from") == with_id and r.get("to") == user and r.get("status") == "pending":
                target = r
                break
    if not target or target.get("to") != user:
        return {"ok": False, "error": "申请不存在"}
    if target.get("status") != "pending":
        return {"ok": False, "error": "该申请已处理"}
    frm = target.get("from")
    target["status"] = "accepted" if accept else "rejected"
    target["handled"] = time.time()
    if accept:
        d.setdefault("by_user", {}).setdefault(user, [])
        if frm not in d["by_user"][user]:
            d["by_user"][user].append(frm)
        d["by_user"].setdefault(frm, [])
        if user not in d["by_user"][frm]:
            d["by_user"][frm].append(user)
        for r in d.get("requests", []):
            if r.get("from") == user and r.get("to") == frm and r.get("status") == "pending":
                r["status"] = "accepted"
    _save(d)
    return {"ok": True, "accepted": bool(accept), "from": frm}


def circle(user):
    friends = set(of(user))
    d = _plaza._load()
    items = [x for x in d.get("items", []) if x.get("author") in friends and x.get("status") == "approved"]
    items.sort(key=lambda w: w.get("created", 0), reverse=True)
    return items

# -*- coding: utf-8 -*-
"""落尘计划 · 模型库存储。

模型由 AI 生成或 3D 工坊保存产生；一条记录就是一个可预览的 3D 场景。
- 我的模型：私有、审核中、已公开、已打回都在这里；置顶值仅影响本人的排序。
- 模型广场：只展示审核通过的模型，不暴露置顶值。
- 公开 / 撤回公开 / 审核 均走 records 里的 status 字段。
"""
import datetime
import json
import math
import os
import re
import threading
import time

STATE_DIR = r"D:\LongJiang\state\plan3d"
FILE = os.path.join(STATE_DIR, "models.json")
SCENE_DIR = os.path.join(STATE_DIR, "scenes")
LOCK = threading.RLock()
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,32}$")
VALID_STATUS = ("private", "pending", "approved", "rejected")


def _now():
    return time.time()


def _load():
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError()
        if not isinstance(d.get("items"), dict):
            d["items"] = {}
        d.setdefault("version", 1)
        d.setdefault("migrated", False)
    except Exception:
        d = {"version": 1, "migrated": False, "items": {}}
    if not d.get("migrated"):
        _migrate_saved_scenes(d)
        d["migrated"] = True
        _save(d)
    return d


def _save(d):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, FILE)


def _num(v, default=0.0):
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except Exception:
        return default


def _clean_instances(instances):
    out = []
    if not isinstance(instances, (list, tuple)):
        return out
    for it in instances[:64]:
        if not isinstance(it, dict):
            continue
        aid = str(it.get("asset") or "")[:64]
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", aid):
            continue
        out.append({
            "iid": str(it.get("iid") or ("b%d" % (len(out) + 1)))[:32],
            "asset": aid,
            "x": round(_num(it.get("x"), 0.0), 2),
            "z": round(_num(it.get("z"), 0.0), 2),
            "rot": int(round(_num(it.get("rot"), 0.0))) % 360,
        })
    return out


def _scene_snapshot(scene):
    if not isinstance(scene, dict):
        return {"layout": "", "instances": []}
    return {
        "layout": str(scene.get("layout") or "")[:40],
        "instances": _clean_instances(scene.get("instances")),
    }


def _fingerprint(rec):
    return json.dumps({
        "title": rec.get("title", ""),
        "description": rec.get("description", ""),
        "prompt": rec.get("prompt", ""),
        "scene": rec.get("scene", {}),
    }, ensure_ascii=False, sort_keys=True)


def _epoch_from_text(text, fallback=None):
    s = str(text or "").strip()
    if s:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.datetime.strptime(s, fmt).timestamp()
            except Exception:
                pass
    return fallback if fallback is not None else _now()


def _migrate_saved_scenes(d):
    """把已有的 3D 工坊已保存方案接入模型库（跳过未登录方案）。"""
    try:
        names = sorted(n for n in os.listdir(SCENE_DIR) if n.endswith(".json"))
    except Exception:
        names = []
    for name in names:
        sid = name[:-5]
        if not ID_RE.fullmatch(sid) or sid in d["items"]:
            continue
        try:
            fp = os.path.join(SCENE_DIR, name)
            with open(fp, encoding="utf-8") as f:
                scene = json.load(f)
            author = str(scene.get("saved_by") or "").strip()
            if not author or author in ("未登录", "anon"):
                continue
            inst = _clean_instances(scene.get("instances"))
            if not inst:
                continue
            mtime = os.path.getmtime(fp)
            title = str(scene.get("title") or "")[:100]
            desc = str(scene.get("description") or "")[:1000]
            rec = {
                "id": sid,
                "author": author,
                "title": title,
                "description": desc,
                "prompt": str(scene.get("prompt") or "")[:4000],
                "scene": {"layout": str(scene.get("layout") or "")[:40], "instances": inst},
                "status": "private",
                "pin": 0,
                "created": _epoch_from_text(scene.get("created_at"), mtime),
                "updated": mtime,
                "submitted_at": 0,
                "reviewed_at": 0,
                "reviewed_by": "",
                "reject_reason": "",
                "approved_at": 0,
            }
            d["items"][sid] = rec
        except Exception:
            continue


def _count(rec):
    try:
        return len((rec.get("scene") or {}).get("instances") or [])
    except Exception:
        return 0


def _mine_view(rec):
    out = {
        "id": rec.get("id"),
        "author": rec.get("author", ""),
        "title": rec.get("title", ""),
        "description": rec.get("description", ""),
        "prompt": rec.get("prompt", ""),
        "scene": rec.get("scene") or {"layout": "", "instances": []},
        "count": _count(rec),
        "status": rec.get("status", "private"),
        "pin": int(rec.get("pin", 0) or 0),
        "created": rec.get("created", 0),
        "updated": rec.get("updated", 0),
        "submitted_at": rec.get("submitted_at", 0),
        "reviewed_at": rec.get("reviewed_at", 0),
        "reviewed_by": rec.get("reviewed_by", ""),
        "approved_at": rec.get("approved_at", 0),
    }
    if rec.get("status") == "rejected":
        out["reject_reason"] = rec.get("reject_reason", "")
    return out


def _public_view(rec):
    out = {
        "id": rec.get("id"),
        "author": rec.get("author", ""),
        "title": rec.get("title", ""),
        "description": rec.get("description", ""),
        "prompt": rec.get("prompt", ""),
        "scene": rec.get("scene") or {"layout": "", "instances": []},
        "count": _count(rec),
        "created": rec.get("created", 0),
        "updated": rec.get("updated", 0),
        "approved_at": rec.get("approved_at", 0),
    }
    return out


def _review_view(rec):
    return {
        "id": rec.get("id"),
        "author": rec.get("author", ""),
        "title": rec.get("title", ""),
        "description": rec.get("description", ""),
        "prompt": rec.get("prompt", ""),
        "scene": rec.get("scene") or {"layout": "", "instances": []},
        "count": _count(rec),
        "created": rec.get("created", 0),
        "updated": rec.get("updated", 0),
        "submitted_at": rec.get("submitted_at", 0),
    }


def _sort_mine(items):
    return sorted(items, key=lambda x: (int(x.get("pin", 0) or 0), float(x.get("updated", 0) or 0)), reverse=True)


def _sort_plaza(items):
    return sorted(items, key=lambda x: (float(x.get("approved_at", 0) or 0), float(x.get("updated", 0) or 0)), reverse=True)


def upsert_from_scene(scene, author, prompt=None):
    """AI 生成 / AI 修改 / 手动保存后登记到模型库。

    返回 (record_or_None, created_bool, changed_bool)。未登录、无实例、非本人既有记录时返回 None。
    """
    author = str(author or "").strip()
    if not author or author in ("未登录", "anon") or not isinstance(scene, dict):
        return None, False, False
    sid = str(scene.get("id") or "").strip()
    if not ID_RE.fullmatch(sid):
        return None, False, False
    snap = _scene_snapshot(scene)
    if not snap["instances"]:
        return None, False, False
    title = str(scene.get("title") or "")[:100]
    desc = str(scene.get("description") or "")[:1000]
    if prompt is not None:
        prompt = str(prompt or "")[:4000]
    with LOCK:
        d = _load()
        old = d["items"].get(sid)
        if old and old.get("author") != author:
            return None, False, False
        now = _now()
        if old is None:
            rec = {
                "id": sid,
                "author": author,
                "title": title,
                "description": desc,
                "prompt": prompt if prompt is not None else str(scene.get("prompt") or "")[:4000],
                "scene": snap,
                "status": "private",
                "pin": 0,
                "created": now,
                "updated": now,
                "submitted_at": 0,
                "reviewed_at": 0,
                "reviewed_by": "",
                "reject_reason": "",
                "approved_at": 0,
            }
            d["items"][sid] = rec
            _save(d)
            return dict(rec), True, True
        old_fp = _fingerprint(old)
        new_title = title if title else old.get("title", "")
        new_desc = desc if desc else old.get("description", "")
        new_prompt = prompt if prompt is not None else old.get("prompt", "")
        new_rec = {
            **old,
            "title": new_title,
            "description": new_desc,
            "prompt": new_prompt,
            "scene": snap,
        }
        changed = _fingerprint(new_rec) != old_fp
        if not changed:
            return dict(old), False, False
        # 公开内容变更后需重新审核，避免绕过审批。
        if old.get("status") in ("pending", "approved"):
            new_rec["status"] = "private"
            new_rec["submitted_at"] = 0
            new_rec["reviewed_at"] = 0
            new_rec["reviewed_by"] = ""
            new_rec["reject_reason"] = ""
            new_rec["approved_at"] = 0
        new_rec["updated"] = now
        d["items"][sid] = new_rec
        _save(d)
        return dict(new_rec), False, True


def list_mine(author):
    author = str(author or "").strip()
    with LOCK:
        d = _load()
        items = [dict(x) for x in d["items"].values() if x.get("author") == author]
        return [_mine_view(x) for x in _sort_mine(items)]


def list_plaza():
    with LOCK:
        d = _load()
        items = [dict(x) for x in d["items"].values() if x.get("status") == "approved"]
        return [_public_view(x) for x in _sort_plaza(items)]


def list_pending():
    with LOCK:
        d = _load()
        items = [dict(x) for x in d["items"].values() if x.get("status") == "pending"]
        return [_review_view(x) for x in sorted(items, key=lambda x: float(x.get("submitted_at", 0) or x.get("updated", 0) or 0))]


def get_for_viewer(sid, viewer, rank=0):
    sid = str(sid or "")
    with LOCK:
        d = _load()
        rec = d["items"].get(sid)
        if not rec:
            return None
        viewer = str(viewer or "")
        status = rec.get("status")
        is_owner = viewer and rec.get("author") == viewer
        if status == "approved":
            return _public_view(rec)
        if is_owner:
            return _mine_view(rec)
        if int(rank or 0) >= 4:
            return _review_view(rec)
        return None


def set_public(sid, author):
    with LOCK:
        d = _load()
        rec = d["items"].get(str(sid or ""))
        if not rec:
            return {"ok": False, "error": "not_found"}
        if rec.get("author") != str(author or ""):
            return {"ok": False, "error": "forbidden"}
        if rec.get("status") in ("pending", "approved"):
            return {"ok": True, "status": rec.get("status"), "item": _mine_view(rec)}
        rec["status"] = "pending"
        rec["submitted_at"] = _now()
        rec["reviewed_at"] = 0
        rec["reviewed_by"] = ""
        rec["reject_reason"] = ""
        d["items"][rec["id"]] = rec
        _save(d)
        return {"ok": True, "status": "pending", "item": _mine_view(rec)}


def withdraw(sid, author):
    with LOCK:
        d = _load()
        rec = d["items"].get(str(sid or ""))
        if not rec:
            return {"ok": False, "error": "not_found"}
        if rec.get("author") != str(author or ""):
            return {"ok": False, "error": "forbidden"}
        if rec.get("status") in ("pending", "approved"):
            rec["status"] = "private"
            rec["submitted_at"] = 0
            rec["reviewed_at"] = 0
            rec["reviewed_by"] = ""
            rec["reject_reason"] = ""
            rec["approved_at"] = 0
            rec["updated"] = _now()
            d["items"][rec["id"]] = rec
            _save(d)
        return {"ok": True, "status": rec.get("status"), "item": _mine_view(rec)}


def set_pin(sid, author, amount):
    with LOCK:
        d = _load()
        rec = d["items"].get(str(sid or ""))
        if not rec:
            return {"ok": False, "error": "not_found"}
        if rec.get("author") != str(author or ""):
            return {"ok": False, "error": "forbidden"}
        try:
            val = int(amount)
        except Exception:
            return {"ok": False, "error": "bad_amount"}
        val = max(0, min(999999, val))
        rec["pin"] = val
        d["items"][rec["id"]] = rec
        _save(d)
        return {"ok": True, "pin": val, "item": _mine_view(rec)}


def remove(sid, author):
    with LOCK:
        d = _load()
        sid = str(sid or "")
        rec = d["items"].get(sid)
        if not rec:
            return {"ok": False, "error": "not_found"}
        if rec.get("author") != str(author or ""):
            return {"ok": False, "error": "forbidden"}
        del d["items"][sid]
        _save(d)
        return {"ok": True, "item": _mine_view(rec)}


def review(sid, action, reviewer, reason=""):
    if action not in ("approve", "reject"):
        return {"ok": False, "error": "bad_action"}
    with LOCK:
        d = _load()
        rec = d["items"].get(str(sid or ""))
        if not rec:
            return {"ok": False, "error": "not_found"}
        if rec.get("status") != "pending":
            return {"ok": False, "error": "not_pending"}
        rec["reviewed_by"] = str(reviewer or "")
        rec["reviewed_at"] = _now()
        if action == "approve":
            rec["status"] = "approved"
            rec["approved_at"] = rec["reviewed_at"]
            rec["reject_reason"] = ""
        else:
            rec["status"] = "rejected"
            rec["approved_at"] = 0
            rec["reject_reason"] = str(reason or "")[:500]
        d["items"][rec["id"]] = rec
        _save(d)
        return {"ok": True, "item": _review_view(rec)}


def pending_count():
    try:
        return len(list_pending())
    except Exception:
        return 0

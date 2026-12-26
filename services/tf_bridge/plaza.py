# -*- coding: utf-8 -*-
"""好图广场存储：作品 / 审批 / 置顶。"""
import json
import os
import threading
import time
import uuid

STATE = r"D:\LongJiang\state"
FILE = os.path.join(STATE, "plaza.json")
IMG_DIR = os.path.join(STATE, "plaza_images")
LOCK = threading.RLock()


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            raise ValueError()
        d.setdefault("next_id", 1)
        d.setdefault("items", [])
        return d
    except Exception:
        return {"next_id": 1, "items": []}


def _save(d):
    os.makedirs(STATE, exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, FILE)


def _clamp_dn(v):
    try:
        d = float(v)
    except Exception:
        return 0.0
    if d <= 0:
        return 0.0
    return max(0.1, min(1.0, d))


def _active_pin(it):
    try:
        amount = int(it.get("pin", 0) or 0)
    except Exception:
        amount = 0
    until = float(it.get("pin_until", 0) or 0)
    if until and until <= time.time():
        return 0
    return max(0, amount)


def _sorted(items):
    return sorted(items, key=lambda x: (_active_pin(x), float(x.get("created", 0) or 0)), reverse=True)


def add(author, prompt, model, data, ext=".png", width=0, height=0, steps=0, tier=0, title="",
        ref_data=None, ref_ext=".png", denoise=None):
    with LOCK:
        d = _load()
        try:
            i = int(d.get("next_id") or 1)
        except Exception:
            i = 1
        d["next_id"] = i + 1
        os.makedirs(IMG_DIR, exist_ok=True)
        ext = ext if ext in (".png", ".jpg", ".jpeg", ".webp") else ".png"
        fname = "%d_%s%s" % (i, uuid.uuid4().hex[:8], ext)
        with open(os.path.join(IMG_DIR, fname), "wb") as f:
            f.write(data)
        ref_fname = ""
        if ref_data:
            ref_ext = ref_ext if ref_ext in (".png", ".jpg", ".jpeg", ".webp") else ".png"
            ref_fname = "ref_%d_%s%s" % (i, uuid.uuid4().hex[:8], ref_ext)
            with open(os.path.join(IMG_DIR, ref_fname), "wb") as f:
                f.write(ref_data)
        rec = {
            "id": i, "author": author, "prompt": str(prompt or "")[:4000],
            "title": str(title or "")[:100],
            "model": str(model or "")[:200], "image": fname,
            "ref_image": ref_fname, "denoise": _clamp_dn(denoise),
            "width": int(width or 0), "height": int(height or 0),
            "steps": int(steps or 0), "tier": int(tier or 0),
            "status": "pending", "created": time.time(),
            "pin": 0, "pin_until": 0, "reviewed_by": "", "reviewed_at": 0,
        }
        d["items"].append(rec)
        _save(d)
        return rec


def list_for(viewer):
    with LOCK:
        d = _load()
    items = [x for x in d.get("items", []) if x.get("status") == "approved" or x.get("author") == viewer]
    return _sorted(items)


def list_user(name: str):
    d = _load()
    items = [x for x in d.get("items", []) if x.get("author") == name]
    return _sorted(items)


def pending():
    with LOCK:
        d = _load()
    items = [x for x in d.get("items", []) if x.get("status") == "pending"]
    return sorted(items, key=lambda x: float(x.get("created", 0) or 0))


def get(item_id):
    try:
        item_id = int(item_id)
    except Exception:
        return None
    with LOCK:
        d = _load()
    for x in d.get("items", []):
        if int(x.get("id", 0) or 0) == item_id:
            return x
    return None


def review(item_id, action, reviewer, reason=""):
    if action not in ("approve", "reject"):
        return {"ok": False, "error": "bad_action"}
    with LOCK:
        d = _load()
        for x in d.get("items", []):
            if int(x.get("id", 0) or 0) == int(item_id or 0):
                x["status"] = "approved" if action == "approve" else "rejected"
                x["reject_reason"] = (str(reason or "")[:500] if action == "reject" else "")
                x["reviewed_by"] = reviewer
                x["reviewed_at"] = time.time()
                _save(d)
                return {"ok": True, "item": x}
    return {"ok": False, "error": "not_found"}



def takedown(item_id, reviewer, reason="管理员下架"):
    with LOCK:
        d = _load()
        for x in d.get("items", []):
            if int(x.get("id", 0) or 0) == int(item_id or 0):
                x["status"] = "rejected"
                x["reject_reason"] = str(reason or "管理员下架")[:500]
                x["reviewed_by"] = reviewer
                x["reviewed_at"] = time.time()
                _save(d)
                return {"ok": True, "item": x}
    return {"ok": False, "error": "not_found"}


def resubmit(item_id, author, prompt, model, data=None, ext=None, width=0, height=0, steps=0, tier=0,
             ref_data=None, ref_ext=".png", denoise=None, ref_remove=False):
    with LOCK:
        d = _load()
        for x in d.get("items", []):
            if int(x.get("id", 0) or 0) != int(item_id or 0):
                continue
            if x.get("author") != author:
                return {"ok": False, "error": "forbidden"}
            if x.get("status") == "approved":
                return {"ok": False, "error": "already_approved"}
            os.makedirs(IMG_DIR, exist_ok=True)
            if data:
                ext = ext if ext in (".png", ".jpg", ".jpeg", ".webp") else ".png"
                fname = "%d_%s%s" % (int(item_id), uuid.uuid4().hex[:8], ext)
                with open(os.path.join(IMG_DIR, fname), "wb") as f:
                    f.write(data)
                x["image"] = fname
            if ref_data:
                old_ref = x.get("ref_image", "")
                ref_ext = ref_ext if ref_ext in (".png", ".jpg", ".jpeg", ".webp") else ".png"
                rf = "ref_%d_%s%s" % (int(item_id), uuid.uuid4().hex[:8], ref_ext)
                with open(os.path.join(IMG_DIR, rf), "wb") as f:
                    f.write(ref_data)
                x["ref_image"] = rf
                if old_ref and old_ref != rf:
                    try:
                        fp = os.path.join(IMG_DIR, os.path.basename(old_ref))
                        if os.path.isfile(fp):
                            os.remove(fp)
                    except Exception:
                        pass
            elif ref_remove:
                old_ref = x.get("ref_image", "")
                if old_ref:
                    try:
                        fp = os.path.join(IMG_DIR, os.path.basename(old_ref))
                        if os.path.isfile(fp):
                            os.remove(fp)
                    except Exception:
                        pass
                x["ref_image"] = ""
            if denoise is not None:
                x["denoise"] = _clamp_dn(denoise)
            x["prompt"] = str(prompt or "")[:4000]
            x["model"] = str(model or "")[:200]
            x["width"] = int(width or 0)
            x["height"] = int(height or 0)
            x["steps"] = int(steps or 0)
            x["tier"] = int(tier or 0)
            x["status"] = "pending"
            x["reject_reason"] = ""
            x["reviewed_by"] = ""
            x["reviewed_at"] = 0
            x["created"] = time.time()
            x["pin"] = 0
            x["pin_until"] = 0
            _save(d)
            return {"ok": True, "item": x}
    return {"ok": False, "error": "not_found"}


def update(item_id, author, title, prompt, model, data=None, ext=None, width=0, height=0, steps=0, tier=0,
           ref_data=None, ref_ext=".png", denoise=None, ref_remove=False):
    with LOCK:
        d = _load()
        for x in d.get("items", []):
            if int(x.get("id", 0) or 0) != int(item_id or 0):
                continue
            if x.get("author") != author:
                return {"ok": False, "error": "forbidden"}
            os.makedirs(IMG_DIR, exist_ok=True)
            if data:
                ext = ext if ext in (".png", ".jpg", ".jpeg", ".webp") else ".png"
                fname = "%d_%s%s" % (int(item_id), uuid.uuid4().hex[:8], ext)
                with open(os.path.join(IMG_DIR, fname), "wb") as f:
                    f.write(data)
                x["image"] = fname
            if ref_data:
                old_ref = x.get("ref_image", "")
                ref_ext = ref_ext if ref_ext in (".png", ".jpg", ".jpeg", ".webp") else ".png"
                rf = "ref_%d_%s%s" % (int(item_id), uuid.uuid4().hex[:8], ref_ext)
                with open(os.path.join(IMG_DIR, rf), "wb") as f:
                    f.write(ref_data)
                x["ref_image"] = rf
                if old_ref and old_ref != rf:
                    try:
                        fp = os.path.join(IMG_DIR, os.path.basename(old_ref))
                        if os.path.isfile(fp):
                            os.remove(fp)
                    except Exception:
                        pass
            elif ref_remove:
                old_ref = x.get("ref_image", "")
                if old_ref:
                    try:
                        fp = os.path.join(IMG_DIR, os.path.basename(old_ref))
                        if os.path.isfile(fp):
                            os.remove(fp)
                    except Exception:
                        pass
                x["ref_image"] = ""
            if denoise is not None:
                x["denoise"] = _clamp_dn(denoise)
            x["title"] = str(title or "")[:100]
            x["prompt"] = str(prompt or "")[:4000]
            x["model"] = str(model or "")[:200]
            x["width"] = int(width or 0)
            x["height"] = int(height or 0)
            x["steps"] = int(steps or 0)
            x["tier"] = int(tier or 0)
            x["status"] = "pending"
            x["reject_reason"] = ""
            x["reviewed_by"] = ""
            x["reviewed_at"] = 0
            x["created"] = time.time()
            x["pin"] = 0
            x["pin_until"] = 0
            _save(d)
            return {"ok": True, "item": x}
    return {"ok": False, "error": "not_found"}


def remove(item_id, author):
    with LOCK:
        d = _load()
        for x in d.get("items", []):
            if int(x.get("id", 0) or 0) != int(item_id or 0):
                continue
            if x.get("author") != author:
                return {"ok": False, "error": "forbidden"}
            try:
                fp = os.path.join(IMG_DIR, os.path.basename(x.get("image", "")))
                if os.path.isfile(fp):
                    os.remove(fp)
            except Exception:
                pass
            try:
                rfp = os.path.join(IMG_DIR, os.path.basename(x.get("ref_image", "")))
                if x.get("ref_image") and os.path.isfile(rfp):
                    os.remove(rfp)
            except Exception:
                pass
            d["items"] = [y for y in d.get("items", []) if int(y.get("id", 0) or 0) != int(item_id)]
            _save(d)
            return {"ok": True}
    return {"ok": False, "error": "not_found"}

def traffic():
    with LOCK:
        d = _load()
    items = [x for x in d.get("items", []) if x.get("status") == "approved"]
    return sorted(items, key=lambda x: int(x.get("id", 0) or 0))


def set_pin(item_id, amount, time_text):
    try:
        amount = max(0, min(999999, int(amount or 0)))
    except Exception:
        return {"ok": False, "error": "bad_amount"}
    tt = str(time_text or "").strip().upper()
    if tt in ("INF", "∞", "永久", ""):
        until = 0
    else:
        try:
            hours = float(tt)
        except Exception:
            return {"ok": False, "error": "bad_time"}
        until = time.time() + max(0.0, hours) * 3600 if hours > 0 else 0
    with LOCK:
        d = _load()
        for x in d.get("items", []):
            if int(x.get("id", 0) or 0) == int(item_id or 0):
                x["pin"] = amount
                x["pin_until"] = until
                _save(d)
                return {"ok": True, "item": x}
    return {"ok": False, "error": "not_found"}

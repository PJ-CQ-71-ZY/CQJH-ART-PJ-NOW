# -*- coding: utf-8 -*-
"""落尘计划 · 3D 工坊后端：文字 -> FH6 资产场景，以及场景修改/保存。

对外只暴露给本机回环或已登录的苍穹小站用户；AI 使用 AstrBot 中已配置的
DeepSeek 供应商，不在代码/日志里保存密钥。
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
import datetime

import models3d as _models3d

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_ROOT = os.path.join(HERE, "web", "plan3d")
MANIFEST_PATH = os.path.join(WEB_ROOT, "manifest.json")
SCENE_DIR = r"D:\LongJiang\state\plan3d\scenes"
LOG_PATH = r"D:\LongJiang\logs\plan3d.log"
ASTRBOT_CONFIG = r"D:\AstrBot\data\cmd_config.json"
LLM_MODEL = "deepseek-v4-pro"

PLOT_HALF = 90.0
PLOT_EDGE = 2.0
ROAD_HALF = 7.0
PLAZA_HALF = 16.0
CLEARANCE = 1.0
MAX_INSTANCES = 9

# East open lot inside the FH6 Shibuya map (UE local metres).
SITE_X = 220.0
SITE_Z = 50.0
SITE_BASE_Z_CM = 0.0
AI_INSTALL_PREFIX = "AI_Plan3D_"

UE_EXE = r"C:\3D\UE5\UE_5.1\Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
UE_PROJECT = r"D:\LongJiang\ue5\ShinkuCars\ShinkuCars.uproject"
UE_INSTALL_SCRIPT = r"D:\LongJiang\tools\ue_ai_install_scene_main.py"
UE_MAP_PATH = "/Game/City/Maps/City_Shibuya"
UE_MAP_DIR = r"D:\LongJiang\ue5\ShinkuCars\Content\City\Maps"
UE_PREFAB_DIR = r"D:\LongJiang\ue5\ShinkuCars\Content\City\AIPrefabs"
INSTALL_STATE_DIR = r"D:\LongJiang\state\plan3d"
PENDING_INSTALL_FILE = os.path.join(INSTALL_STATE_DIR, "pending_install.json")
INSTALL_RESULT_FILE = os.path.join(INSTALL_STATE_DIR, "last_install_result.json")
INSTALL_STATUS_FILE = os.path.join(INSTALL_STATE_DIR, "install_status.json")
BACKUP_ROOT = r"D:\LongJiang\backups"
UE_LOG_DIR = r"D:\LongJiang\logs"

_manifest_cache = {"mtime": None, "data": None}
_install_guard = threading.Lock()
_install_state = {"status": "idle", "scene_id": "", "message": "", "log": "",
                  "started": None, "finished": None, "spawned": 0, "removed": 0}


def _log(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), str(msg)[:1000]))
    except Exception:
        pass


def _model_author_meta(name):
    try:
        import auth as _auth
        users = _auth.users_all()
        u = users.get(str(name or "")) or {}
        return str(u.get("perm") or ""), str(u.get("avatar") or "")
    except Exception:
        return "", ""


def _model_enrich(it):
    out = dict(it)
    perm, avatar = _model_author_meta(out.get("author", ""))
    out["author_perm"] = perm
    out["author_avatar"] = avatar
    return out


def _model_user(user):
    return "" if (not user or user.get("anon")) else str(user.get("name") or "")


def _remove_owned_scene_file(scene_id, author):
    """删除模型时同步清理该用户自己的已保存方案；不动别人的方案。"""
    try:
        p = os.path.join(SCENE_DIR, str(scene_id) + ".json")
        if not os.path.isfile(p):
            return
        with open(p, encoding="utf-8") as f:
            sc = json.load(f)
        if str(sc.get("saved_by") or "") == str(author or ""):
            os.remove(p)
    except Exception:
        pass


def _models_result(handler, r):
    if r.get("ok"):
        if r.get("item"):
            r["item"] = _model_enrich(r["item"])
        return handler._send(200, r)
    err = r.get("error") or "bad_request"
    code = 404 if err == "not_found" else (403 if err == "forbidden" else 400)
    return handler._send(code, {"error": err, "message": "操作失败：" + err})


def is_local(handler):
    """本机直连（没有经过 Funnel/Cloudflare 转发）"""
    try:
        if handler.client_address[0] not in ("127.0.0.1", "::1"):
            return False
        for h in ("X-Forwarded-For", "CF-Connecting-IP", "X-Real-IP"):
            if handler.headers.get(h):
                return False
        return True
    except Exception:
        return False


def load_manifest():
    try:
        mtime = os.path.getmtime(MANIFEST_PATH)
    except Exception:
        mtime = None
    if _manifest_cache["data"] is not None and _manifest_cache["mtime"] == mtime:
        return _manifest_cache["data"]
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        data = json.load(f)
    # 一些有用的索引
    data["_by_id"] = {a["id"]: a for a in data.get("assets", [])}
    _manifest_cache.update(mtime=mtime, data=data)
    return data


def _asset_size(asset):
    s = asset.get("size_xyz") or [1, 1, 1]
    return float(s[0]), float(s[2])


def _footprint(asset, rot):
    w, d = _asset_size(asset)
    r = int(round(float(rot) / 90.0)) % 2
    if r:
        w, d = d, w
    return w / 2.0, d / 2.0


def _norm_rot(v):
    try:
        r = int(round(float(v) / 90.0)) * 90
    except Exception:
        r = 0
    return r % 360


def _valid_spot(asset, x, z, rot, placed):
    hw, hd = _footprint(asset, rot)
    lim = PLOT_HALF - PLOT_EDGE
    if x - hw < -lim or x + hw > lim or z - hd < -lim or z + hd > lim:
        return False
    # 十字道路（沿 x=0 和 z=0，宽 2*ROAD_HALF）
    if x - hw < ROAD_HALF and x + hw > -ROAD_HALF:
        return False
    if z - hd < ROAD_HALF and z + hd > -ROAD_HALF:
        return False
    # 中央广场（方形近似，前端画成圆形/广场）
    if (x - hw < PLAZA_HALF and x + hw > -PLAZA_HALF and
            z - hd < PLAZA_HALF and z + hd > -PLAZA_HALF):
        return False
    for p in placed:
        phw, phd = _footprint(p["asset_obj"], p["rot"])
        if (abs(x - p["x"]) < hw + phw + CLEARANCE and
                abs(z - p["z"]) < hd + phd + CLEARANCE):
            return False
    return True


def _candidate_positions(tx, tz):
    """先试目标点附近的 4m 网格，再逐渐离目标更远。"""
    lim = PLOT_HALF - PLOT_EDGE
    pts = []
    step = 4.0
    x = -lim
    while x <= lim + 1e-6:
        z = -lim
        while z <= lim + 1e-6:
            pts.append((x, z, (x - tx) ** 2 + (z - tz) ** 2))
            z += step
        x += step
    pts.sort(key=lambda t: t[2])
    return [(p[0], p[1]) for p in pts]


def _layout_instances(instances, manifest):
    """把 AI 给的摆放修成不越界/不压路/不重叠的。保留原点优先，挤占时移到最近空位。"""
    by_id = manifest["_by_id"]
    work = []
    for it in instances:
        aid = str(it.get("asset") or "")
        if aid not in by_id:
            continue
        try:
            tx = float(it.get("x", 0.0))
            tz = float(it.get("z", 0.0))
        except Exception:
            tx, tz = 0.0, 0.0
        rot = _norm_rot(it.get("rot", 0))
        asset = by_id[aid]
        w, d = _asset_size(asset)
        work.append({"asset": aid, "asset_obj": asset, "tx": tx, "tz": tz, "rot": rot,
                     "area": w * d, "iid": it.get("iid")})
    work.sort(key=lambda t: -t["area"])
    placed = []
    warnings = []
    for w in work:
        found = None
        if _valid_spot(w["asset_obj"], w["tx"], w["tz"], w["rot"], placed):
            found = (w["tx"], w["tz"], w["rot"])
        if found is None:
            rots = []
            for k in range(4):
                r = (w["rot"] + 90 * k) % 360
                if r not in rots:
                    rots.append(r)
            for (cx, cz) in _candidate_positions(w["tx"], w["tz"]):
                for r in rots:
                    if _valid_spot(w["asset_obj"], cx, cz, r, placed):
                        found = (cx, cz, r)
                        break
                if found is not None:
                    break
        if found is None:
            warnings.append("资产 %s 放不下，已跳过" % w["asset"])
            continue
        x, z, r = found
        placed.append({"asset": w["asset"], "asset_obj": w["asset_obj"], "x": round(x, 2),
                       "z": round(z, 2), "rot": r})
    placed.sort(key=lambda p: p["asset"])
    out = []
    for i, p in enumerate(placed):
        out.append({"iid": "b%d" % (i + 1), "asset": p["asset"], "x": p["x"], "z": p["z"], "rot": p["rot"]})
    return out, warnings


def _extract_json(text):
    if not isinstance(text, str):
        raise ValueError("empty_ai_content")
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        pass
    # 兼容前后有说明文字
    start = t.find("{")
    end = t.rfind("}")
    if start >= 0 and end > start:
        return json.loads(t[start:end + 1])
    raise ValueError("ai_not_json")


def _llm_messages(user_prompt, system_prompt, current_scene=None, instruction=None):
    """调用 AstrBot 中已配置的 DeepSeek 供应商。"""
    cfg = json.load(open(ASTRBOT_CONFIG, encoding="utf-8-sig"))
    src = [s for s in cfg.get("provider_sources", []) if s.get("id") == "deepseek"]
    if not src:
        raise RuntimeError("未找到 DeepSeek 供应商配置")
    src = src[0]
    key = src.get("key")
    if isinstance(key, list):
        key = key[0] if key else ""
    base = (src.get("api_base") or "https://api.deepseek.com/v1").rstrip("/")
    if not key:
        raise RuntimeError("DeepSeek 未配置密钥")
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
    body = {
        "model": LLM_MODEL,
        "messages": messages,
        "max_tokens": 1400,
        "temperature": 0.65,
        "reasoning_effort": "none",
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(base + "/chat/completions",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + key,
                                          "User-Agent": "CQJH-Plan3D/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            detail = e.read()[:300].decode("utf-8", "replace")
        except Exception:
            detail = ""
        raise RuntimeError("AI 接口错误 %s %s" % (e.code, detail))
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = msg.get("content") or ""
    if not content:
        raise RuntimeError("AI 返回了空内容")
    return content, data.get("usage") or {}


def _catalog_lines(manifest):
    lines = []
    for a in sorted(manifest.get("assets", []), key=lambda x: x["id"]):
        s = a.get("size_xyz") or [0, 0, 0]
        lines.append("- %s | %s | 占地 %.0f x %.0f m | 高 %.0f m" % (
            a["id"], a.get("label", a["id"]), s[0], s[2], a.get("height", s[1])))
    return "\n".join(lines)


def _gen_system(manifest):
    return (
        "你是「落尘计划」的三维城市场景编排助手。你只能从下列 FH6 东京涩谷资产库中选择资产，"
        "不能编造资产 id，不要返回解释、markdown 或额外文字。\n"
        "场景坐标系：x、z 为水平坐标，单位米，场地范围 -90..90；地面 y=0。\n"
        "场地中央有十字道路：沿 x=0 和 z=0 各一条 14 米宽道路；路口有半径 16 米的中央广场。"
        "建筑不能压到道路或中央广场。每栋建筑不能越界，建筑之间至少留 1 米空隙。\n"
        "rot 只能是 0、90、180、270。rot=90/270 时占地宽深互换。\n"
        "只返回 JSON：{\"title\":\"中文场景名\",\"description\":\"中文一句话描述\","
        "\"instances\":[{\"asset\":\"frame_xxxx\",\"x\":0,\"z\":0,\"rot\":0}]}\n"
        "使用 4 到 8 栋建筑，至少使用两种不同资产，注意高低错落和城市天际线。\n"
        "资产库：\n" + _catalog_lines(manifest)
    )


def _edit_system(manifest):
    return (
        "你是「落尘计划」的三维编辑器助手。用户会给出当前场景和修改要求。"
        "你只能使用给定 FH6 资产库里的资产，返回修改后的完整场景。"
        "完整场景必须遵循：x/z 单位米，场地 -90..90；建筑不能压到中央 14 米宽十字道路"
        "（x=0 与 z=0）和半径 16 米中央广场；不能越界或互相重叠；rot 只能是 0/90/180/270。\n"
        "未经要求的建筑尽量保持原位置和朝向；可以新增、删除、移动、旋转、复制。\n"
        "只返回 JSON：{\"title\":\"...\",\"description\":\"...\","
        "\"instances\":[{\"asset\":\"frame_xxxx\",\"x\":0,\"z\":0,\"rot\":0}]}\n"
        "资产库：\n" + _catalog_lines(manifest)
    )


def _normalize_plan(raw, manifest, fallback_title="", fallback_desc=""):
    if not isinstance(raw, dict):
        raise ValueError("AI 返回格式错误")
    insts = raw.get("instances")
    if not isinstance(insts, list) or not insts:
        raise ValueError("AI 没有给出建筑列表")
    cleaned = []
    for it in insts[:MAX_INSTANCES + 3]:
        if not isinstance(it, dict):
            continue
        aid = str(it.get("asset") or "")
        if aid not in manifest["_by_id"]:
            continue
        try:
            x = float(it.get("x", 0.0)); z = float(it.get("z", 0.0))
        except Exception:
            x, z = 0.0, 0.0
        if not math.isfinite(x) or not math.isfinite(z):
            x, z = 0.0, 0.0
        cleaned.append({"asset": aid, "x": x, "z": z, "rot": _norm_rot(it.get("rot", 0))})
    if not cleaned:
        raise ValueError("AI 返回中没有可用资产")
    placed, warnings = _layout_instances(cleaned[:MAX_INSTANCES], manifest)
    if not placed:
        raise ValueError("建筑无法放入场地")
    title = str(raw.get("title") or fallback_title or "FH6 城市场景")[:80]
    desc = str(raw.get("description") or fallback_desc or "")[:240]
    scene = {
        "id": uuid.uuid4().hex[:12],
        "title": title,
        "description": desc,
        "layout": "city_cross",
        "instances": placed,
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    return scene, warnings


def generate_scene(prompt):
    manifest = load_manifest()
    if not prompt or len(prompt) > 4000:
        raise ValueError("请输入 1 到 4000 字的场景描述")
    user = "根据资产库生成一个场景。用户需求：" + prompt
    content, usage = _llm_messages(user, _gen_system(manifest))
    raw = _extract_json(content)
    scene, warnings = _normalize_plan(raw, manifest)
    return {"ok": True, "scene": scene, "warnings": warnings, "usage": usage}


def edit_scene(scene, instruction):
    manifest = load_manifest()
    if not isinstance(scene, dict):
        raise ValueError("缺少当前场景")
    if not instruction or len(instruction) > 2000:
        raise ValueError("请输入修改要求")
    # 精简当前场景，避免把无关字段交给模型
    slim = []
    for it in scene.get("instances", []):
        if not isinstance(it, dict):
            continue
        aid = str(it.get("asset") or "")
        if aid not in manifest["_by_id"]:
            continue
        slim.append({"asset": aid, "x": it.get("x", 0), "z": it.get("z", 0), "rot": it.get("rot", 0)})
    if not slim:
        raise ValueError("当前场景为空")
    user = ("当前场景（JSON）：\n" + json.dumps({"title": scene.get("title", ""), "instances": slim}, ensure_ascii=False) +
            "\n\n修改要求：" + instruction)
    content, usage = _llm_messages(user, _edit_system(manifest))
    raw = _extract_json(content)
    out, warnings = _normalize_plan(raw, manifest, fallback_title=scene.get("title", ""),
                                    fallback_desc=scene.get("description", ""))
    # 改场景沿用原场景 id，便于前端保持当前编辑对象
    out["id"] = str(scene.get("id") or out["id"])
    return {"ok": True, "scene": out, "warnings": warnings, "usage": usage}


def _clean_scene(scene, manifest, enforce_layout=False):
    if not isinstance(scene, dict):
        raise ValueError("缺少场景")
    clean = []
    placed = []
    for it in scene.get("instances", []):
        if not isinstance(it, dict):
            continue
        aid = str(it.get("asset") or "")
        if aid not in manifest["_by_id"]:
            continue
        try:
            x = float(it.get("x", 0.0)); z = float(it.get("z", 0.0))
        except Exception:
            continue
        if not math.isfinite(x) or not math.isfinite(z):
            continue
        rot = _norm_rot(it.get("rot", 0))
        asset = manifest["_by_id"][aid]
        if enforce_layout:
            hw, hd = _footprint(asset, rot)
            if abs(x) + hw > PLOT_HALF or abs(z) + hd > PLOT_HALF:
                raise ValueError("建筑 %s 超出 %dm 安装区范围" % (aid, int(PLOT_HALF * 2)))
            if not _valid_spot(asset, x, z, rot, placed):
                raise ValueError("当前方案中有建筑压到道路/广场、越界或互相重叠，请先在编辑模式修正")
            placed.append({"asset_obj": asset, "x": x, "z": z, "rot": rot})
        clean.append({"iid": str(it.get("iid") or "b%d" % (len(clean) + 1)),
                      "asset": aid, "x": round(x, 2), "z": round(z, 2),
                      "rot": rot})
    if not clean:
        raise ValueError("场景中没有可安装的建筑")
    return clean


def _safe_scene_id(sid):
    s = str(sid or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{6,32}", s):
        return s
    return uuid.uuid4().hex[:12]


def save_scene(scene, user):
    manifest = load_manifest()
    clean = _clean_scene(scene, manifest, enforce_layout=False)
    scene = dict(scene)
    scene["instances"] = clean
    scene["id"] = _safe_scene_id(scene.get("id"))
    scene.setdefault("created_at", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    scene["saved_by"] = (user or {}).get("name", "")
    os.makedirs(SCENE_DIR, exist_ok=True)
    p = os.path.join(SCENE_DIR, scene["id"] + ".json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(scene, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return {"ok": True, "scene_id": scene["id"], "status": "saved", "path": "state/plan3d/scenes/%s.json" % scene["id"]}


def get_scene(scene_id):
    p = os.path.join(SCENE_DIR, str(scene_id) + ".json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def list_scenes(limit=12):
    try:
        names = sorted((n for n in os.listdir(SCENE_DIR) if n.endswith(".json")),
                       key=lambda n: os.path.getmtime(os.path.join(SCENE_DIR, n)), reverse=True)
    except Exception:
        return []
    out = []
    for n in names[:limit]:
        try:
            s = get_scene(n[:-5])
            out.append({"id": s.get("id"), "title": s.get("title"), "description": s.get("description"),
                        "created_at": s.get("created_at"), "count": len(s.get("instances", []))})
        except Exception:
            pass
    return out


def _set_install_state(**kw):
    with _install_guard:
        _install_state.update(kw)
        return dict(_install_state)


def install_status():
    with _install_guard:
        return dict(_install_state)


def _install_backup(scene_id):
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dst = os.path.join(BACKUP_ROOT, "plan3d_install_%s_%s" % (stamp, str(scene_id)[:8]))
    os.makedirs(dst, exist_ok=True)
    if not os.path.isdir(UE_MAP_DIR):
        raise RuntimeError("UE 地图目录不存在: " + UE_MAP_DIR)
    shutil.copytree(UE_MAP_DIR, os.path.join(dst, "Maps"))
    return dst


def _write_pending(scene, backup_dir):
    os.makedirs(INSTALL_STATE_DIR, exist_ok=True)
    data = {
        "scene_id": scene.get("id", ""),
        "scene": scene,
        "site": {"x_m": SITE_X, "z_m": SITE_Z, "base_z_cm": SITE_BASE_Z_CM,
                 "plot_half_m": PLOT_HALF},
        "map": UE_MAP_PATH,
        "label_prefix": AI_INSTALL_PREFIX,
        "backup": backup_dir,
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    tmp = PENDING_INSTALL_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, PENDING_INSTALL_FILE)


def _install_worker(scene_id, scene, backup_dir):
    log_path = os.path.join(UE_LOG_DIR, "ue_ai_install_%s.log" % scene_id)
    err_path = os.path.join(UE_LOG_DIR, "ue_ai_install_%s.err.log" % scene_id)
    try:
        if os.path.exists(INSTALL_RESULT_FILE):
            os.remove(INSTALL_RESULT_FILE)
        cmd = [UE_EXE, UE_PROJECT, "-run=pythonscript", "-script=" + UE_INSTALL_SCRIPT,
               "-unattended", "-nosplash", "-nosound", "-stdout"]
        with open(log_path, "w", encoding="utf-8", errors="replace") as out, \
                open(err_path, "w", encoding="utf-8", errors="replace") as err:
            proc = subprocess.run(cmd, stdout=out, stderr=err, timeout=1200,
                                  cwd=os.path.dirname(UE_PROJECT),
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        result = {}
        if os.path.isfile(INSTALL_RESULT_FILE):
            try:
                with open(INSTALL_RESULT_FILE, encoding="utf-8") as f:
                    result = json.load(f)
            except Exception:
                result = {}
        if result.get("ok"):
            _set_install_state(status="done", scene_id=scene_id, log=log_path,
                               finished=time.strftime("%Y-%m-%d %H:%M:%S"),
                               spawned=int(result.get("spawned") or 0),
                               removed=int(result.get("removed") or 0),
                               message=str(result.get("message") or "安装完成，重新打开城市地图后生效"))
        else:
            msg = str(result.get("message") or "")
            if not msg:
                msg = "UE 返回码 %s，请查看日志" % proc.returncode
            if result.get("errors"):
                msg = msg + "：" + str(result["errors"][-1]).replace("\n", " ")[:300]
            _set_install_state(status="failed", scene_id=scene_id, log=log_path,
                               finished=time.strftime("%Y-%m-%d %H:%M:%S"),
                               message=msg[:500])
    except subprocess.TimeoutExpired:
        _set_install_state(status="failed", scene_id=scene_id, log=log_path,
                           finished=time.strftime("%Y-%m-%d %H:%M:%S"),
                           message="UE 安装超时，请检查日志")
    except Exception as e:
        _log("install worker error: " + repr(e)[:700])
        _set_install_state(status="failed", scene_id=scene_id, log=log_path,
                           finished=time.strftime("%Y-%m-%d %H:%M:%S"),
                           message=("安装失败：" + str(e))[:500])


def _ue_editor_running():
    """返回正在运行的 UE 编辑器 exe 名称；检测失败时返回空字符串。"""
    try:
        out = subprocess.check_output(
            ["tasklist", "/FO", "CSV", "/NH"],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=8,
        )
        if isinstance(out, bytes):
            out = out.decode("mbcs", "ignore")
        for line in out.splitlines():
            name = line.split(",", 1)[0].strip().strip('"').lower()
            if name in ("unrealeditor.exe", "unrealeditor-cmd.exe"):
                return name
    except Exception:
        pass
    return ""


def start_install(scene, user):
    manifest = load_manifest()
    clean = _clean_scene(scene, manifest, enforce_layout=True)
    if len(clean) > MAX_INSTANCES:
        raise ValueError("一次最多安装 %d 栋建筑" % MAX_INSTANCES)
    missing = []
    for it in clean:
        fid = str(it.get("asset", "")).split("_")[-1]
        p = os.path.join(UE_PREFAB_DIR, "SM_Frame_%s.uasset" % fid)
        if not os.path.isfile(p):
            missing.append("frame_" + fid)
    if missing:
        raise ValueError("UE 预制体尚未导入：" + ", ".join(sorted(set(missing))))
    running = _ue_editor_running()
    if running:
        raise ValueError("检测到 UE 进程 %s 正在运行；请先关闭 UE 编辑器/运行中的工程，再点安装。" % running)
    with _install_guard:
        if _install_state.get("status") in ("starting", "installing"):
            busy = dict(_install_state)
            busy["busy"] = True
            return busy
        _install_state.update(status="starting", scene_id="", message="", log="",
                              started=time.strftime("%Y-%m-%d %H:%M:%S"), finished=None,
                              spawned=0, removed=0)
    backup_dir = ""
    try:
        payload = dict(scene)
        payload["instances"] = clean
        if not payload.get("id"):
            payload["id"] = uuid.uuid4().hex[:12]
        saved = save_scene(payload, user)
        scene_id = saved["scene_id"]
        canonical = get_scene(scene_id)
        backup_dir = _install_backup(scene_id)
        _write_pending(canonical, backup_dir)
        _set_install_state(status="installing", scene_id=scene_id, message="正在安装到 UE 城市…",
                           log=os.path.join(UE_LOG_DIR, "ue_ai_install_%s.log" % scene_id))
        t = threading.Thread(target=_install_worker, args=(scene_id, canonical, backup_dir),
                             daemon=True)
        t.start()
        return {"ok": True, "status": "installing", "scene_id": scene_id,
                "message": "正在安装到 UE 城市…", "backup": backup_dir}
    except Exception as e:
        _log("start_install error: " + repr(e)[:700])
        _set_install_state(status="failed", message=("安装启动失败：" + str(e))[:500])
        raise


# ------------------------------------------------------------------ HTTP 部分
_MIME = {
    ".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8", ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml",
}


def serve_static(handler, rel):
    root = os.path.realpath(WEB_ROOT)
    fp = os.path.realpath(os.path.join(root, rel))
    if not (fp == root or fp.startswith(root + os.sep)) or not os.path.isfile(fp):
        return handler._send(404, {"error": "not_found"})
    ext = os.path.splitext(fp)[1].lower()
    ctype = _MIME.get(ext, "application/octet-stream")
    try:
        size = os.path.getsize(fp)
    except Exception:
        return handler._send(404, {"error": "not_found"})
    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(size))
    handler.send_header("Access-Control-Allow-Origin", "*")
    # 资产/三方库可缓存；manifest 每次刷新
    if rel.endswith("manifest.json"):
        handler.send_header("Cache-Control", "no-store")
    elif rel.startswith("assets/") or rel.startswith("assets_opt/") or rel.startswith("vendor/"):
        handler.send_header("Cache-Control", "public, max-age=31536000, immutable")
    else:
        handler.send_header("Cache-Control", "public, max-age=3600")
    handler.end_headers()
    try:
        with open(fp, "rb") as f:
            while True:
                chunk = f.read(128 * 1024)
                if not chunk:
                    break
                handler.wfile.write(chunk)
    except Exception:
        pass


def handle_post(handler, path, body, user, rank=0):
    local = is_local(handler)
    if not local and (not user or user.get("anon")):
        return handler._send(403, {"error": "forbidden", "message": "请先在苍穹小站登录"})
    if path in ("/plan3d/install", "/plan3d/install_status") and not local:
        try:
            rk = int(rank or 0)
        except Exception:
            rk = 0
        if rk < 6:
            return handler._send(403, {"error": "forbidden",
                                       "message": "只有苍穹及以上账号可以把方案安装到 UE 城市（本机直接访问不受限）"})
    try:
        if path.startswith("/plan3d/ai3d/"):
            import ai3d as _ai3d
            return _ai3d.handle_post(handler, path, body, user, rank)
        if path == "/plan3d/generate":
            prompt = str(body.get("prompt") or "").strip()
            res = generate_scene(prompt)
            # AI 生成后自动登记到本人的「我的模型」（未登录的本地直连除外）
            try:
                _models3d.upsert_from_scene(res.get("scene") or {}, _model_user(user), prompt=prompt)
            except Exception as e:
                _log("model upsert(generate) error: " + repr(e)[:300])
            return handler._send(200, res)
        if path == "/plan3d/edit":
            scene = body.get("scene")
            instruction = str(body.get("instruction") or "").strip()
            res = edit_scene(scene, instruction)
            try:
                _models3d.upsert_from_scene(res.get("scene") or {}, _model_user(user), prompt=None)
            except Exception as e:
                _log("model upsert(edit) error: " + repr(e)[:300])
            return handler._send(200, res)
        if path == "/plan3d/save":
            scene = body.get("scene")
            res = save_scene(scene, user)
            try:
                saved = get_scene(res.get("scene_id"))
                _models3d.upsert_from_scene(saved, _model_user(user), prompt=None)
            except Exception as e:
                _log("model upsert(save) error: " + repr(e)[:300])
            return handler._send(200, res)
        if path == "/plan3d/install":
            scene = body.get("scene")
            res = start_install(scene, user)
            if res.get("busy"):
                return handler._send(409, {"error": "busy", "message": "已有安装任务在进行中，请稍候",
                                            "status": res.get("status"), "scene_id": res.get("scene_id")})
            return handler._send(200, res)
        if path == "/plan3d/install_status":
            st = install_status()
            st.setdefault("ok", True)
            return handler._send(200, st)
        if path.startswith("/plan3d/models/"):
            uname = _model_user(user)
            if path == "/plan3d/models/mine":
                if not uname:
                    return handler._send(403, {"error": "forbidden", "message": "请先在苍穹小站登录后查看我的模型"})
                items = [_model_enrich(x) for x in _models3d.list_mine(uname)]
                return handler._send(200, {"ok": True, "items": items, "me": uname})
            if path == "/plan3d/models/plaza":
                if not uname:
                    return handler._send(403, {"error": "forbidden", "message": "请先在苍穹小站登录后查看模型广场"})
                items = [_model_enrich(x) for x in _models3d.list_plaza()]
                return handler._send(200, {"ok": True, "items": items, "me": uname})
            if path == "/plan3d/models/detail":
                sid = str(body.get("id") or "")
                if not re.fullmatch(r"[A-Za-z0-9_-]{6,32}", sid):
                    return handler._send(400, {"error": "bad_request", "message": "模型编号无效"})
                item = _models3d.get_for_viewer(sid, uname, rank)
                if not item:
                    return handler._send(404, {"error": "not_found", "message": "模型不存在或无权查看"})
                return handler._send(200, {"ok": True, "item": _model_enrich(item)})
            if path == "/plan3d/models/public":
                if not uname:
                    return handler._send(403, {"error": "forbidden", "message": "请先登录"})
                return _models_result(handler, _models3d.set_public(str(body.get("id") or ""), uname))
            if path == "/plan3d/models/withdraw":
                if not uname:
                    return handler._send(403, {"error": "forbidden", "message": "请先登录"})
                return _models_result(handler, _models3d.withdraw(str(body.get("id") or ""), uname))
            if path == "/plan3d/models/pin":
                if not uname:
                    return handler._send(403, {"error": "forbidden", "message": "请先登录"})
                return _models_result(handler, _models3d.set_pin(str(body.get("id") or ""), uname, body.get("amount")))
            if path == "/plan3d/models/delete":
                if not uname:
                    return handler._send(403, {"error": "forbidden", "message": "请先登录"})
                sid = str(body.get("id") or "")
                r = _models3d.remove(sid, uname)
                if r.get("ok"):
                    _remove_owned_scene_file(sid, uname)
                return _models_result(handler, r)
            if path == "/plan3d/models/review_list":
                if int(rank or 0) < 4:
                    return handler._send(403, {"error": "forbidden", "message": "只有潮汐及以上账号可以审核模型"})
                items = [_model_enrich(x) for x in _models3d.list_pending()]
                return handler._send(200, {"ok": True, "items": items})
            if path == "/plan3d/models/review":
                if int(rank or 0) < 4:
                    return handler._send(403, {"error": "forbidden", "message": "只有潮汐及以上账号可以审核模型"})
                r = _models3d.review(str(body.get("id") or ""), str(body.get("action") or ""),
                                     uname, str(body.get("reason") or ""))
                return _models_result(handler, r)
            return handler._send(404, {"error": "not_found"})
        if path == "/plan3d/scenes":
            return handler._send(200, {"ok": True, "items": list_scenes()})
        if path == "/plan3d/load":
            sid = str(body.get("id") or "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{6,32}", sid):
                return handler._send(400, {"error": "bad_request", "message": "场景编号无效"})
            try:
                scene = get_scene(sid)
            except Exception:
                return handler._send(404, {"error": "not_found", "message": "没有找到这个方案"})
            return handler._send(200, {"ok": True, "scene": scene})
        return handler._send(404, {"error": "not_found"})
    except ValueError as e:
        return handler._send(400, {"error": "bad_request", "message": str(e)[:300]})
    except Exception as e:
        _log("plan3d error: " + repr(e)[:700])
        return handler._send(502, {"error": "install_failed", "message": str(e)[:400]})

# -*- coding: utf-8 -*-
"""落尘计划 · AI 3D 工坊后端。

本地链路：文字 -> Krea2 参考图 -> ComfyUI 原生 Hunyuan3D 2.1 形状 -> Blender 减面归一化。
规则：
- 新工坊不使用涩谷/Shibuya；不使用未收录地标（例如东京塔）。
- 只做单件资产与最多两件 AI 资产的小场景；城市/巨型场景直接拒绝。
- 车辆仅支持 AMG，且只由小场景使用，不作为生成资产。
- PBR 纹理生成插件本次不作为前置依赖；先用单色 PBR 材质 + 参考图。
"""
from __future__ import annotations

import base64
import datetime
import io
import json
import math
import os
import queue
import random
import re
import shutil
import subprocess
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_ROOT = os.path.join(HERE, "web", "plan3d")
ASSET_DIR = os.path.join(WEB_ROOT, "assets", "ai3d")
STATE_DIR = r"D:\LongJiang\state\plan3d\ai3d"
SCENES_DIR = os.path.join(STATE_DIR, "scenes")
CATALOG_PATH = os.path.join(STATE_DIR, "assets.json")
RAW_DIR = r"D:\LongJiang\data\ai3d\raw"
LOG_PATH = r"D:\LongJiang\logs\ai3d.log"

COMFY = "http://127.0.0.1:8188"
COMFY_OUTPUT = r"C:\ComfyUI\ComfyUI_windows_portable\ComfyUI\output"
COMFY_INPUT = r"C:\ComfyUI\ComfyUI_windows_portable\ComfyUI\input"
BLENDER_EXE = r"D:\LongJiang\tools\blender42\blender-4.2.9-windows-x64\blender.exe"
BLENDER_SCRIPT = r"D:\LongJiang\tools\ai3d_blender.py"
BLENDER_TERRAIN_SCRIPT = r"D:\LongJiang\tools\ai3d_terrain.py"
ASTRBOT_CONFIG = r"D:\AstrBot\data\cmd_config.json"
LLM_MODEL = "deepseek-v4-pro"

MAX_ASSETS_PER_SCENE = 2
TARGET_TRIS = 50000
ASSET_ID_RE = re.compile(r"^a3d_[A-Za-z0-9]{8,24}$")

_BAN_LANDMARK = [
    "涩谷", "渋谷", "shibuya",
    "东京塔", "东京铁塔", "東京タワー", "tokyo tower", "tokyotower",
]
_BIG_SCENE = [
    "整座城市", "整个城市", "一座城市", "城市全景", "城市群", "城市级", "大都市", "天际线",
    "整个街区", "整条街", "整片城区", "整座城", "开放世界", "整个地图", "整张地图",
    "megacity", "whole city", "entire city", "city skyline", "cityscape", "open world",
    "entire map", "whole map",
]
_NON_AMG_BRANDS = [
    "法拉利", "兰博基尼", "保时捷", "布加迪", "迈凯伦", "迈凯伦", "宝马", "奥迪", "特斯拉",
    "丰田", "本田", "日产", "福特", "雪佛兰", "路虎", "捷豹", "阿斯顿马丁",
    "ferrari", "lamborghini", "porsche", "bugatti", "mclaren", "bmw", "audi",
    "tesla", "toyota", "honda", "nissan", "ford", "chevrolet", "land rover",
    "aston martin",
]
_CAR_WORDS = [
    "汽车", "车辆", "跑车", "轿车", "赛车", "车", "car", "vehicle", "automobile",
    "suv", "truck", "amg", "奔驰", "梅赛德斯",
]

_jobs_lock = threading.Lock()
_jobs = {}
_job_queue = queue.Queue()
_worker_started = False
_worker_lock = threading.Lock()
_catalog_lock = threading.Lock()

_ALLOWED_CATEGORIES = {"prop", "building", "terrain"}
_ALLOWED_GROUND = {"grass", "stone", "sand", "dark", "snow"}


class _Rejected(Exception):
    pass


def _log(msg):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), str(msg)[:2000]))
    except Exception:
        pass


def _ensure_dirs():
    for d in (ASSET_DIR, STATE_DIR, SCENES_DIR, RAW_DIR):
        os.makedirs(d, exist_ok=True)


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _extract_json(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("AI 返回了空内容")
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        pass
    start = t.find("{")
    end = t.rfind("}")
    if start >= 0 and end > start:
        return json.loads(t[start:end + 1])
    raise ValueError("AI 返回的不是 JSON")


# ---------------------------------------------------------------- 资产库
def _read_catalog():
    try:
        with open(CATALOG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("items") or []
    except Exception:
        pass
    return []


def _write_catalog(items):
    _ensure_dirs()
    p = CATALOG_PATH
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "updated_at": _now(), "items": items}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def list_assets(limit=60):
    with _catalog_lock:
        items = _read_catalog()
    items = sorted(items, key=lambda x: x.get("created_at") or "", reverse=True)
    return items[:limit]


def get_asset(aid):
    if not ASSET_ID_RE.match(str(aid or "")):
        return None
    with _catalog_lock:
        for it in _read_catalog():
            if it.get("id") == aid:
                return it
    return None


def _add_asset(rec):
    with _catalog_lock:
        items = _read_catalog()
        items = [x for x in items if x.get("id") != rec.get("id")]
        items.append(rec)
        _write_catalog(items)


def _save_scene(scene):
    _ensure_dirs()
    p = os.path.join(SCENES_DIR, str(scene["id"]) + ".json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(scene, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


# ---------------------------------------------------------------- LLM
def _llm_json(system_prompt, user_prompt, max_tokens=1600, temperature=0.25):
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
    body = {
        "model": LLM_MODEL,
        "messages": [{"role": "system", "content": system_prompt},
                     {"role": "user", "content": user_prompt}],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "reasoning_effort": "none",
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(base + "/chat/completions",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + key,
                                          "User-Agent": "CQJH-AI3D/1.0"})
    data = None
    last_err = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.loads(r.read())
            last_err = None
            break
        except urllib.error.HTTPError as e:
            try:
                detail = e.read()[:500].decode("utf-8", "replace")
            except Exception:
                detail = ""
            last_err = "HTTP %s %s" % (e.code, detail[:240])
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError("AI 接口错误 %s %s" % (e.code, detail[:300]))
        except Exception as e:
            last_err = repr(e)
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
    if data is None:
        raise RuntimeError("AI 接口连接失败：" + str(last_err)[:240])
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = msg.get("content") or ""
    return _extract_json(content)


# ---------------------------------------------------------------- 请求规则
def _hard_reject(text):
    t = str(text or "").strip()
    low = t.lower()
    for w in _BAN_LANDMARK:
        if w.lower() in low:
            if w in ("涩谷", "渋谷", "shibuya"):
                return "涩谷/Shibuya 已从新 AI 3D 工坊禁用。"
            return "东京塔暂未收录，目前不补找，也不生成替代品。"
    for w in _BIG_SCENE:
        if w.lower() in low:
            return "城市级/巨型场景直接拒绝；请改成单件小资产，或最多两件小物件的小场景。"
    for w in _NON_AMG_BRANDS:
        if w.lower() in low:
            return "车辆目前只支持 AMG；其他品牌暂不支持。"
    return ""


def _contains_car(text):
    low = str(text or "").lower()
    return any(w.lower() in low for w in _CAR_WORDS)


# ---------------------------------------------------------------- ComfyUI
def _comfy_http(path, data=None, timeout=90):
    req = urllib.request.Request(COMFY + path,
                                 data=(json.dumps(data).encode("utf-8") if data is not None else None),
                                 headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def _comfy_prompt(wf):
    try:
        r = _comfy_http("/prompt", {"prompt": wf, "client_id": uuid.uuid4().hex}, timeout=120)
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            detail = ""
        raise RuntimeError("提交 ComfyUI 失败：%s %s" % (e.code, detail[:500]))
    pid = r.get("prompt_id")
    if not pid:
        raise RuntimeError("ComfyUI 未返回任务编号：%s" % str(r)[:300])
    if r.get("node_errors"):
        raise RuntimeError("ComfyUI 工作流校验失败：%s" % str(r.get("node_errors"))[:500])
    return pid


def _comfy_error_from_history(h):
    try:
        msgs = ((h.get("status") or {}).get("messages") or [])
        for m in msgs:
            if isinstance(m, list) and len(m) >= 2 and m[0] == "execution_error":
                d = m[1] or {}
                return ("%s: %s" % (d.get("node_type") or d.get("node_id") or "node",
                                    d.get("exception_message") or "执行失败"))[:500]
    except Exception:
        pass
    return "ComfyUI 执行失败"


def _comfy_wait(pid, timeout=900, progress=None):
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(2.0)
        h = _comfy_http("/history/" + pid, timeout=30)
        if pid in h:
            entry = h[pid]
            st = entry.get("status") or {}
            if st.get("status_str") == "error" or not st.get("completed", True):
                raise RuntimeError("ComfyUI 生成失败：" + _comfy_error_from_history(entry))
            return entry.get("outputs") or {}
        if progress:
            progress()
    raise RuntimeError("ComfyUI 生成超时")


def _t2i(image_prompt, prefix):
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "krea2_turbo_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_4b_fp8_scaled.safetensors", "type": "krea2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": image_prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "6": {"class_type": "EmptyLatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
            "seed": int(time.time() * 1000) % 2147483647, "steps": 8, "cfg": 1.0,
            "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }
    pid = _comfy_prompt(wf)
    outs = _comfy_wait(pid, timeout=600)
    files = []
    for node in outs.values():
        if isinstance(node, dict):
            files.extend(node.get("images") or [])
    if not files:
        raise RuntimeError("ComfyUI 未返回参考图")
    f = files[0]
    return os.path.join(COMFY_OUTPUT, f.get("subfolder") or "", f["filename"])


def _shape(image_file, prefix):
    wf = {
        "1": {"class_type": "ImageOnlyCheckpointLoader", "inputs": {"ckpt_name": "hunyuan_3d_v2.1.safetensors"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": image_file}},
        "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 1.0, "sampling": "flow"}},
        "4": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["1", 1], "image": ["2", 0], "crop": "center"}},
        "5": {"class_type": "Hunyuan3Dv2Conditioning", "inputs": {"clip_vision_output": ["4", 0]}},
        "6": {"class_type": "EmptyLatentHunyuan3Dv2", "inputs": {"resolution": 2048, "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {
            "model": ["3", 0], "positive": ["5", 0], "negative": ["5", 1], "latent_image": ["6", 0],
            "seed": 1234, "steps": 20, "cfg": 5.0, "sampler_name": "euler", "scheduler": "normal", "denoise": 1.0}},
        "8": {"class_type": "VAEDecodeHunyuan3D", "inputs": {"samples": ["7", 0], "vae": ["1", 2], "num_chunks": 8000, "octree_resolution": 256}},
        "9": {"class_type": "VoxelToMesh", "inputs": {"voxel": ["8", 0], "algorithm": "surface net", "threshold": 0.6}},
        "10": {"class_type": "SaveGLB", "inputs": {"mesh": ["9", 0], "filename_prefix": prefix}},
    }
    pid = _comfy_prompt(wf)
    outs = _comfy_wait(pid, timeout=1200)
    arr = ((outs.get("10") or {}).get("3d") or [])
    if not arr:
        raise RuntimeError("ComfyUI 未返回 GLB")
    f = arr[0]
    return os.path.join(COMFY_OUTPUT, f.get("subfolder") or "", f["filename"])


# ---------------------------------------------------------------- 图像
def _data_url_bytes(value, max_bytes=8 * 1024 * 1024):
    s = str(value or "")
    m = re.match(r"^data:image/(png|jpeg|jpg|webp);base64,(.+)$", s, re.S)
    if not m:
        raise ValueError("上传图片格式无效，只支持 PNG/JPEG/WebP")
    raw = base64.b64decode(m.group(2))
    if len(raw) > max_bytes:
        raise ValueError("上传图片过大（上限 8MB）")
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
    except Exception:
        raise ValueError("上传图片无法读取")
    return im


def _save_reference(im, path, size=1024):
    im = im.convert("RGBA")
    bg = Image.new("RGB", im.size, (255, 255, 255))
    try:
        bg.paste(im, mask=im.split()[3])
    except Exception:
        bg = im.convert("RGB")
    bg.thumbnail((size, size), Image.LANCZOS)
    bg.save(path, "PNG")


def _avg_color(path):
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((128, 128), Image.LANCZOS)
        px = list(im.getdata())
        keep = [p for p in px if not (p[0] > 238 and p[1] > 238 and p[2] > 238)]
        if not keep:
            keep = px
        n = max(1, len(keep))
        r = int(sum(p[0] for p in keep) / n)
        g = int(sum(p[1] for p in keep) / n)
        b = int(sum(p[2] for p in keep) / n)
        return "%02x%02x%02x" % (r, g, b)
    except Exception:
        return "909090"


def _glb_info(path):
    raw = open(path, "rb").read()
    if raw[:4] != b"glTF":
        raise RuntimeError("GLB 文件无效")
    jlen = int.from_bytes(raw[12:16], "little")
    doc = json.loads(raw[20:20 + jlen].decode("utf-8"))
    faces = 0
    verts = 0
    for m in doc.get("meshes", []):
        for p in m.get("primitives", []):
            pos = doc.get("accessors", [])[p.get("attributes", {}).get("POSITION", 0)]
            verts += int(pos.get("count", 0))
            if p.get("indices") is not None:
                faces += doc.get("accessors", [])[p["indices"]].get("count", 0) // 3
            else:
                faces += int(pos.get("count", 0)) // 3
    return {"faces": faces, "verts": verts, "bytes": len(raw)}


def _blender_process(raw_glb, out_glb, meta_path, color_hex):
    args = [BLENDER_EXE, "-b", "--factory-startup", "--python", BLENDER_SCRIPT, "--",
            raw_glb, out_glb, meta_path, "#" + color_hex, str(TARGET_TRIS)]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=300, creationflags=flags)
    if p.returncode != 0 or not os.path.exists(out_glb):
        raise RuntimeError("Blender 归一化失败：" + ((p.stderr or p.stdout or "")[-500:]))
    try:
        with open(meta_path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _terrain_vegetation(text):
    t = (text or "").lower()
    if any(k in t for k in ("竹", "bamboo")):
        return "bamboo"
    if any(k in t for k in ("草", "grass", "meadow")):
        return "grass"
    if any(k in t for k in ("树", "林", "forest", "tree", "wood", "grove")):
        return "trees"
    # Mountains get sparse low-poly plants by default, as requested.
    return "trees"


def _terrain_process(out_glb, meta_path, height_hint, vegetation):
    seed = random.randint(1, 2 ** 31 - 1)
    args = [BLENDER_EXE, "-b", "--factory-startup", "--python", BLENDER_TERRAIN_SCRIPT, "--",
            out_glb, meta_path, str(seed), str(max(2.0, min(30.0, float(height_hint)))), vegetation]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=300, creationflags=flags)
    if p.returncode != 0 or not os.path.exists(out_glb) or not os.path.exists(meta_path):
        raise RuntimeError("程序化山体生成失败：" + ((p.stderr or p.stdout or "")[-500:]))
    with open(meta_path, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------- 资产生成
ASSET_SYSTEM = (
    "你是「落尘计划」AI 3D 工坊的资产需求校验与英文提示词改写器。"
    "只判断并改写“单个独立原创小型3D资产”的请求。\n"
    "允许：单件道具、器物、家具、灯具、植物、小动物、独立雕像、单栋小型建筑、小范围自然地形（小山、竹林山等）。\n"
    "拒绝：任何城市/都市/街区/建筑群/巨型场景；多个物件的组合；整张地图；开放世界；人物形象；"
    "涩谷/Shibuya（已完全禁用）；东京塔等未收录的现实地标；任何车辆（车辆只有 AMG，只能在小场景模式里添加）。\n"
    "你只返回 JSON，不要解释。\n"
    "拒绝时：{\"decision\":\"reject\",\"reason\":\"一句中文原因\"}\n"
    "允许时：{\"decision\":\"allow\",\"label\":\"不超过20字的中文短名\","
    "\"category\":\"prop|building|terrain\","
    "\"image_prompt\":\"English prompt describing ONE isolated object, centered, full object in frame, "
    "pure white background, clear silhouette, studio product lighting, no ground, no text, no extra objects\"}\n"
    "image_prompt 必须完全英文；不要出现场景背景、人物、车辆、地面、文字或多件物品。"
    "如果用户给了具体特征，保留它们；不要添加城市或大规模结构。\n"
    "重要：只要主体是一件明确的小物件/小建筑/小山，即使请求里附带“单件、纯白背景、棚拍、"
    "制作参考图”等制作要求，也必须允许；不要因为出现这些背景词而拒绝。只有确实无法判断主体、"
    "或包含被禁止的城市/地标/车辆/多人/多物件时，才拒绝。\n"
    "山体/地形规则：category 必须填 terrain。系统会用随机高度与 Perlin/fBm 噪声程序化生成山体，"
    "再用固定最小间距的泊松盘采样按高度/坡度遮罩散布植物（竹林等）。image_prompt 只作为缩略参考图，"
    "写“小山/山体 + 有间距的植被”即可，不要要求生成整座山或密集团块。\n"
    "竹林、森林、云朵等密集物体必须留出间距，禁止写成单个密集团块；instance 间距由系统强制。"
)


def _validate_asset_brief(raw, prompt, has_image):
    if not isinstance(raw, dict):
        raise _Rejected("AI 返回格式异常，请稍后重试。")
    if str(raw.get("decision") or "") != "allow":
        raise _Rejected(str(raw.get("reason") or "该请求目前不适合生成单件资产。"))
    label = str(raw.get("label") or prompt or "原创资产").strip()[:24]
    category = str(raw.get("category") or "prop").strip().lower()
    if category not in _ALLOWED_CATEGORIES:
        category = "prop"
    image_prompt = str(raw.get("image_prompt") or "").strip()
    if not image_prompt:
        if has_image:
            image_prompt = "single isolated object, pure white background, product photo"
        else:
            raise _Rejected("AI 未给出可用的参考图提示词。")
    for w in _BAN_LANDMARK:
        if w.lower() in (label + " " + image_prompt + " " + prompt).lower():
            raise _Rejected("该请求包含已禁用的地标，不能生成。")
    if not re.search(r"[A-Za-z]{3,}", image_prompt):
        raise _Rejected("参考图提示词需要为英文，请重试。")
    image_prompt = image_prompt.strip()
    if "single isolated" not in image_prompt.lower() and "isolated object" not in image_prompt.lower():
        image_prompt += ", single isolated object, pure white background, centered, full object visible, studio lighting, no text, no extra objects"
    return {"label": label, "category": category, "image_prompt": image_prompt}


def _asset_prompt_for_llm(prompt):
    return (
        "用户请求：" + (prompt or "（无文字说明，仅上传参考图）") +
        "\n\n请判断是否允许生成单件原创资产，并返回指定 JSON。若用户请求车辆、城市、涩谷、东京塔、"
        "多个物体或巨大场景，必须拒绝。"
    )


def _make_asset_record(prompt, label, category, image_prompt, ref_static_path,
                       raw_glb, processed_glb, meta, color_hex, author, has_uploaded_image=False):
    aid = "a3d_" + uuid.uuid4().hex[:12]
    # The output/static path should use the id.
    return aid


def _generate_asset(job, prompt, label, category, image_prompt, user_image=None,
                    source="text", job_cb=None, author="本机", height_hint_m=6.0):
    """Generate one asset; returns public asset record."""
    _ensure_dirs()
    aid = "a3d_" + uuid.uuid4().hex[:12]
    ref_static = os.path.join(ASSET_DIR, aid + "_ref.png")
    ref_tmp = os.path.join(STATE_DIR, aid + "_ref_tmp.png")
    raw_glb = os.path.join(RAW_DIR, aid + ".glb")
    proc_glb = os.path.join(ASSET_DIR, aid + ".glb")
    meta_path = os.path.join(STATE_DIR, aid + "_meta.json")
    job_id = job.get("id", "job")
    t0 = time.time()

    if user_image is not None:
        _cb(job, "整理上传的参考图…", 18, job_cb)
        _save_reference(user_image, ref_static)
        ref_for_shape = os.path.join(COMFY_INPUT, "ai3d_%s_ref.png" % aid)
        shutil.copy2(ref_static, ref_for_shape)
        image_prompt = image_prompt or "uploaded reference"
        source = "image"
    else:
        _cb(job, "正在生成参考图（本地 Krea2）…", 16, job_cb)
        t2i_prompt = image_prompt.strip()
        ref_path = _t2i(t2i_prompt, "plan3d/ref_%s" % aid)
        with Image.open(ref_path) as im:
            _save_reference(im, ref_static)
        ref_for_shape = os.path.join(COMFY_INPUT, "ai3d_%s_ref.png" % aid)
        shutil.copy2(ref_static, ref_for_shape)

    terrain_info = None
    if category == "terrain":
        veg = _terrain_vegetation((prompt or "") + " " + (label or "") + " " + (image_prompt or ""))
        _cb(job, "用 Perlin/fBm 噪声生成山体，并按泊松盘间距散布植被…", 55, job_cb)
        meta = _terrain_process(proc_glb, meta_path, height_hint_m, veg)
        info = _glb_info(proc_glb)
        color_hex = {"bamboo": "3b5a2e", "trees": "3d5632", "grass": "486234"}.get(veg, "486234")
        terrain_info = {
            "vegetation": veg,
            "spacing_m": meta.get("spacing_m"),
            "points_total": meta.get("points_total"),
            "bamboo_count": meta.get("bamboo_count"),
            "seed": meta.get("seed"),
            "noise": meta.get("noise"),
            "height_hint_m": height_hint_m,
        }
        model_source = "procedural-terrain"
    else:
        _cb(job, "正在生成 3D 形状（本地 Hunyuan3D 2.1）…", 46, job_cb)
        raw_path = _shape(os.path.basename(ref_for_shape), "plan3d/mesh_%s" % aid)
        if not os.path.exists(raw_path):
            raise RuntimeError("3D 原始文件生成后未找到")
        shutil.copy2(raw_path, raw_glb)

        _cb(job, "减面、归一化与材质处理…", 78, job_cb)
        color_hex = _avg_color(ref_static)
        meta = _blender_process(raw_glb, proc_glb, meta_path, color_hex)
        info = _glb_info(proc_glb)
        model_source = "hunyuan3d-2.1-shape"
    rec = {
        "id": aid,
        "label": label[:32] or "原创资产",
        "category": category or "prop",
        "source": model_source,
        "prompt": prompt[:2000],
        "image_prompt": image_prompt[:2000],
        "ref_url": "/plan3d/static/assets/ai3d/" + aid + "_ref.png",
        "glb_url": "/plan3d/static/assets/ai3d/" + aid + ".glb",
        "color": "#" + color_hex,
        "faces": int(info.get("faces", 0)),
        "verts": int(info.get("verts", 0)),
        "file_bytes": int(info.get("bytes", 0)),
        "height_norm": 1.0,
        "size_yup": meta.get("size_yup") or [],
        "faces_before": int(meta.get("faces_before", 0)),
        "terrain": terrain_info,
        "created_at": _now(),
        "author": author or "本机",
        "generation_source": source,
        "license": "Hunyuan3D-2.1 Community License; generated locally",
        "elapsed_s": round(time.time() - t0, 1),
    }
    _add_asset(rec)
    _log("asset generated %s label=%s faces=%s elapsed=%s" % (aid, rec["label"], rec["faces"], rec["elapsed_s"]))
    return rec


# ---------------------------------------------------------------- 场景规划
SCENE_SYSTEM = (
    "你是「落尘计划」AI 3D 工坊的场景规划器。只允许制作小型原创展示场景。\n"
    "硬性规则，必须全部遵守：\n"
    "1. 禁止涩谷/Shibuya（已完全禁用）；禁止东京塔/東京タワー（未收录，不补找）；禁止调用任何 FH6 地标、街景或城市参考。\n"
    "2. 禁止无明确地标支撑的整座城市、街区群、天际线、巨型场景、开放世界。允许小山、竹林山等小范围自然地形。\n"
    "3. 最多 2 件 AI 生成资产；每件是单一独立物件（道具/小建筑/地形），不要让人物出现。\n"
    "4. 车辆只支持 AMG。用户提到车时，填写 vehicle 字段；assets 中不得出现车辆。出现其他汽车品牌时必须拒绝。\n"
    "5. 如果用户要更多资产或更大场面，必须拒绝，并让他拆成更小场景。\n"
    "6. 不要生成多个物件的合集；assets 只描述单个物件，不要把场景背景写进 image_prompt。\n"
    "7. 真实地标（如埃菲尔铁塔、自由女神像、富士山等）都不在本地参考库里，拒绝。\n"
    "8. 山体/地形：category 必须填 terrain；系统会用随机高度与 Perlin/fBm 噪声程序化生成山体，"
    "并按固定最小间距的泊松盘采样、在高度/坡度遮罩上散布植物。竹林、森林、云朵等密集物体必须留出间距，"
    "禁止写成单个密集团块；image_prompt 只用于缩略参考图，写清山体或有间距的植被即可，"
    "不要要求生成整座山模型或密集成团竹林。\n"
    "只返回 JSON，不要解释。\n"
    "拒绝时：{\"decision\":\"reject\",\"reason\":\"一句中文原因\"}\n"
    "允许时：{\"decision\":\"allow\",\"title\":\"中文标题\",\"description\":\"一句中文描述\","
    "\"ground\":\"grass|stone|sand|dark|snow\","
    "\"assets\":[{\"key\":\"a1\",\"label\":\"中文短名\",\"category\":\"prop|building|terrain\","
    "\"height_m\":1.2,\"image_prompt\":\"English prompt: one isolated object, pure white background, centered, full object visible, studio lighting, no text\"}],"
    "\"placements\":[{\"asset\":\"a1\",\"x\":0.0,\"z\":0.0,\"rot\":0.0}],"
    "\"vehicle\":null}\n"
    "如果加 AMG：\"vehicle\":{\"x\":4.0,\"z\":2.0,\"rot\":90.0}。\n"
    "坐标范围 x,z 为 -10..10，单位米；高度 height_m 中 prop 约 0.3..4，building 约 2..14，地形约 1..25。"
    "每个 asset 在 placements 里只能出现一次，避免物件重叠；车辆约长 4.6m、宽 2.1m，给它留出空间。"
)


def _scene_prompt(prompt):
    return (
        "用户的小场景请求：" + prompt +
        "\n\n请严格遵守规则。如果它要求整座城市、巨大场景、涩谷、东京塔、超过两件 AI 资产、其他车辆品牌，"
        "必须拒绝。若只是一个小场景/小地形，请返回指定 JSON。"
    )


def _norm_rot(v):
    try:
        x = float(v)
    except Exception:
        x = 0.0
    if not math.isfinite(x):
        x = 0.0
    return round(x % 360.0, 1)


def _clamp(v, lo, hi, default=0.0):
    try:
        x = float(v)
    except Exception:
        return default
    if not math.isfinite(x):
        return default
    return max(lo, min(hi, x))


def _validate_scene_plan(raw, prompt):
    if not isinstance(raw, dict):
        raise _Rejected("AI 返回格式异常，请稍后重试。")
    if str(raw.get("decision") or "") != "allow":
        raise _Rejected(str(raw.get("reason") or "这个请求目前不适合制作小场景。"))
    assets = raw.get("assets")
    if not isinstance(assets, list):
        raise _Rejected("场景方案缺少资产列表。")
    assets = [a for a in assets if isinstance(a, dict)]
    if len(assets) > MAX_ASSETS_PER_SCENE:
        raise _Rejected("第一版小场景最多生成两件 AI 资产，请拆小一点。")
    if not assets:
        raise _Rejected("场景里没有可生成的资产；请描述一件小物件或小地形。")
    clean_assets = []
    keys = set()
    for a in assets:
        key = str(a.get("key") or "").strip()
        if not key or key in keys:
            raise _Rejected("场景资产编号重复或缺失。")
        keys.add(key)
        label = str(a.get("label") or "原创资产").strip()[:24]
        category = str(a.get("category") or "prop").strip().lower()
        if category not in _ALLOWED_CATEGORIES:
            category = "prop"
        image_prompt = str(a.get("image_prompt") or "").strip()
        if not image_prompt or not re.search(r"[A-Za-z]{3,}", image_prompt):
            raise _Rejected("资产的参考图提示词需要为英文。")
        h = _clamp(a.get("height_m"), 0.2, 25.0, 1.2)
        clean_assets.append({"key": key, "label": label, "category": category,
                             "height_m": round(h, 2), "image_prompt": image_prompt})
    placements = raw.get("placements")
    if not isinstance(placements, list):
        placements = []
    got = {}
    for p in placements:
        if not isinstance(p, dict):
            continue
        key = str(p.get("asset") or "")
        if key in keys:
            got[key] = {"x": round(_clamp(p.get("x"), -10.0, 10.0), 2),
                        "z": round(_clamp(p.get("z"), -10.0, 10.0), 2),
                        "rot": _norm_rot(p.get("rot"))}
    for i, a in enumerate(clean_assets):
        p = got.get(a["key"]) or {"x": (i - (len(clean_assets) - 1) / 2.0) * 3.0, "z": 0.0, "rot": 0.0}
        a["x"], a["z"], a["rot"] = p["x"], p["z"], p["rot"]
    vehicle = raw.get("vehicle")
    if isinstance(vehicle, dict):
        veh = {"model": "amg", "x": round(_clamp(vehicle.get("x"), -10.0, 10.0), 2),
               "z": round(_clamp(vehicle.get("z"), -10.0, 10.0), 2),
               "rot": _norm_rot(vehicle.get("rot"))}
    else:
        veh = None
    ground = str(raw.get("ground") or "grass").strip().lower()
    if ground not in _ALLOWED_GROUND:
        ground = "grass"
    title = str(raw.get("title") or prompt[:32] or "AI 小场景").strip()[:60]
    description = str(raw.get("description") or "").strip()[:300]
    return {"title": title, "description": description, "ground": ground,
            "assets": clean_assets, "vehicle": veh}


# ---------------------------------------------------------------- 任务执行
def _cb(job, msg, pct=None, cb=None):
    if cb:
        try:
            cb(msg, pct)
        except Exception:
            pass
    else:
        _update_job(job.get("id"), message=msg, progress=pct)


def _update_job(jid, **kw):
    with _jobs_lock:
        j = _jobs.get(jid)
        if not j:
            return None
        j.update(kw)
        j["updated_at"] = _now()
        return dict(j)


def _run_asset_job(job):
    payload = job.get("payload") or {}
    prompt = str(payload.get("prompt") or "").strip()
    image_data = payload.get("image_data")
    image = None
    if image_data:
        try:
            image = _data_url_bytes(image_data)
        except Exception as e:
            raise _Rejected(str(e))
    _cb(job, "校验请求与规则…", 5)
    bad = _hard_reject(prompt)
    if bad:
        raise _Rejected(bad)
    if image is not None and not prompt:
        # LLM cannot see the image; use a neutral label and allow image-only generation.
        brief = {"label": "上传参考图", "category": "prop", "image_prompt": "single isolated object"}
    else:
        if _contains_car(prompt):
            raise _Rejected("单件模式不生成车辆；车辆目前只有 AMG，请到 AI 小场景中添加。")
        raw = _llm_json(ASSET_SYSTEM, _asset_prompt_for_llm(prompt), max_tokens=900, temperature=0.0)
        if str(raw.get("decision") or "") != "allow":
            _reason = str(raw.get("reason") or "")
            if any(k in _reason for k in ("不明确", "无法识别", "无法判断", "无法确定")):
                raw = _llm_json(ASSET_SYSTEM, _asset_prompt_for_llm(prompt) +
                                "\n\n注意：这是一个明确的单件资产请求。请忽略“单件、纯白背景、制作参考图”等制作要求，"
                                "把它当作允许的单件物品重新判断；只有确实包含城市/地标/车辆/多物件时才拒绝。",
                                max_tokens=900, temperature=0.0)
        brief = _validate_asset_brief(raw, prompt, image is not None)
    # Preserve the source image reference; for text, T2I happens inside _generate_asset.
    rec = _generate_asset(job, prompt=prompt, label=brief["label"], category=brief["category"],
                          image_prompt=brief["image_prompt"], user_image=image,
                          source="text" if image is None else "image",
                          author=job.get("owner") or "本机",
                          height_hint_m=(random.uniform(5.5, 9.5) if brief["category"] == "terrain" else 6.0))
    return {"ok": True, "asset": rec, "message": "资产已生成并加入原创资产库。"}


def _scene_aabb(objects):
    """Resolve simple AABB overlaps for the small AI scene (terrain first, then objects, then AMG)."""
    for o in objects:
        c = abs(math.cos(math.radians(o["rot"])))
        s = abs(math.sin(math.radians(o["rot"])))
        o["hx"] = c * o["sx"] + s * o["sz"]
        o["hz"] = s * o["sx"] + c * o["sz"]
        o["x"] = o["x0"]
        o["z"] = o["z0"]
    # Terrains first, then buildings/props, vehicle last
    def order(o):
        if o.get("category") == "terrain":
            return 0
        if o.get("kind") == "vehicle":
            return 2
        return 1
    objects.sort(key=order)
    placed = []
    limit = 14.0
    # Sort candidate grid by distance from the requested point, generated lazily per object.
    for o in objects:
        def collides(x, z, skip=None):
            for p in placed:
                if skip is not None and p is skip:
                    continue
                if abs(x - p["x"]) < o["hx"] + p["hx"] + 0.35 and abs(z - p["z"]) < o["hz"] + p["hz"] + 0.35:
                    return True
            return False
        def in_bounds(x, z):
            return abs(x) + o["hx"] <= 22.0 and abs(z) + o["hz"] <= 22.0
        x, z = o["x"], o["z"]
        if not (in_bounds(x, z) and not collides(x, z)):
            best = None
            for xi in range(-14, 15):
                for zi in range(-14, 15):
                    cx, cz = float(xi), float(zi)
                    if not in_bounds(cx, cz):
                        continue
                    if collides(cx, cz):
                        continue
                    d = (cx - x) ** 2 + (cz - z) ** 2
                    if best is None or d < best[0]:
                        best = (d, cx, cz)
            if best is not None:
                o["x"], o["z"] = best[1], best[2]
        o["moved"] = (abs(o["x"] - o["x0"]) > 1e-6 or abs(o["z"] - o["z0"]) > 1e-6)
        placed.append(o)
    return {o["key"]: o for o in objects if o.get("kind") != "vehicle"}, next((o for o in objects if o.get("kind") == "vehicle"), None)


def _run_scene_job(job):
    payload = job.get("payload") or {}
    prompt = str(payload.get("prompt") or "").strip()
    _cb(job, "校验场景规则…", 5)
    bad = _hard_reject(prompt)
    if bad:
        raise _Rejected(bad)
    raw = _llm_json(SCENE_SYSTEM, _scene_prompt(prompt), max_tokens=1700, temperature=0.35)
    plan = _validate_scene_plan(raw, prompt)
    n = len(plan["assets"])
    generated = []
    for i, a in enumerate(plan["assets"]):
        base = 15 + int(75 * i / max(1, n))
        _cb(job, "生成小场景资产 %d/%d：%s…" % (i + 1, n, a["label"]), base)
        img_prompt = a["image_prompt"]
        if a["category"] == "terrain":
            # Randomize the target height a little so mountains do not all share one scale.
            a["height_m"] = round(max(1.0, min(25.0, float(a["height_m"]) * random.uniform(0.85, 1.15))), 2)
            if "spacing" not in img_prompt.lower() and "间距" not in img_prompt:
                img_prompt += ", plants spaced naturally with visible gaps, no overlapping clumps"
        if "single isolated" not in img_prompt.lower() and "isolated object" not in img_prompt.lower():
            img_prompt += ", single isolated object, pure white background, centered, full object visible, studio lighting, no text, no extra objects"
        rec = _generate_asset(job, prompt=prompt, label=a["label"], category=a["category"],
                              image_prompt=img_prompt, user_image=None, source="scene",
                              author=job.get("owner") or "本机",
                              height_hint_m=(float(a["height_m"]) if a["category"] == "terrain" else 6.0))
        generated.append((a, rec))
    # Resolve obvious AI placement overlaps using the actual generated footprints.
    objects = []
    for a, rec in generated:
        sz = rec.get("size_yup") or [1.0, 1.0, 1.0]
        h = float(a.get("height_m") or 1.0)
        objects.append({
            "kind": "asset", "key": a["key"], "asset_id": rec["id"], "category": a["category"],
            "x0": float(a["x"]), "z0": float(a["z"]), "rot": float(a["rot"]),
            "sx": max(0.05, float(sz[0]) * h * 0.5), "sz": max(0.05, float(sz[2]) * h * 0.5),
            "height_m": h,
        })
    plan_vehicle = plan.get("vehicle")
    if plan_vehicle:
        objects.append({
            "kind": "vehicle", "key": "vehicle", "category": "vehicle",
            "x0": float(plan_vehicle["x"]), "z0": float(plan_vehicle["z"]), "rot": float(plan_vehicle["rot"]),
            "sx": 4.619394779205322 * 0.5, "sz": 2.1544249057769775 * 0.5,
        })
    placed_assets, placed_vehicle = _scene_aabb(objects)
    instances = []
    for a, rec in generated:
        o = placed_assets.get(a["key"]) or {}
        instances.append({"asset": rec["id"],
                          "x": round(float(o.get("x", a["x"])), 2),
                          "z": round(float(o.get("z", a["z"])), 2),
                          "rot": o.get("rot", a["rot"]),
                          "height_m": a["height_m"]})
    vehicle = None
    if plan_vehicle and placed_vehicle:
        vehicle = {"model": "amg",
                   "x": round(float(placed_vehicle["x"]), 2),
                   "z": round(float(placed_vehicle["z"]), 2),
                   "rot": placed_vehicle.get("rot", plan_vehicle["rot"])}
    scene = {
        "id": "a3dscene_" + uuid.uuid4().hex[:10],
        "kind": "ai3d_scene",
        "title": plan["title"],
        "description": plan["description"],
        "prompt": prompt,
        "ground": plan["ground"],
        "instances": instances,
        "vehicle": vehicle,
        "assets": [r for _, r in generated],
        "created_at": _now(),
        "author": job.get("owner") or "本机",
    }
    _save_scene(scene)
    _cb(job, "场景已保存", 96)
    return {"ok": True, "scene": scene, "message": "小场景已生成并保存。"}


def _worker_loop():
    while True:
        jid = _job_queue.get()
        try:
            with _jobs_lock:
                job = _jobs.get(jid)
                if not job:
                    continue
                job["status"] = "running"
                job["message"] = "开始执行…"
                job["progress"] = 2
                job["updated_at"] = _now()
                kind = job.get("kind")
                snapshot = dict(job)
            _log("job start %s kind=%s owner=%s" % (jid, kind, snapshot.get("owner")))
            if kind == "asset":
                result = _run_asset_job(snapshot)
            elif kind == "scene":
                result = _run_scene_job(snapshot)
            else:
                raise RuntimeError("未知任务类型")
            _update_job(jid, status="done", progress=100, message="完成", result=result)
        except _Rejected as e:
            _update_job(jid, status="rejected", progress=100, message=str(e),
                        result={"ok": False, "rejected": True, "message": str(e)})
        except Exception as e:
            _log("job error %s: %s\n%s" % (jid, e, traceback.format_exc()[:4000]))
            _update_job(jid, status="error", progress=100, message="生成失败：" + str(e)[:240],
                        result={"ok": False, "message": "生成失败：" + str(e)[:300]})
        finally:
            _job_queue.task_done()


def _ensure_worker():
    global _worker_started
    with _worker_lock:
        if _worker_started:
            return
        t = threading.Thread(target=_worker_loop, name="ai3d-worker", daemon=True)
        t.start()
        _worker_started = True


def _submit(kind, payload, user):
    _ensure_worker()
    owner = ""
    try:
        owner = str((user or {}).get("name") or "")
    except Exception:
        owner = ""
    if not owner:
        owner = "本机"
    with _jobs_lock:
        active = [j for j in _jobs.values() if j.get("status") in ("queued", "running")]
        if len(active) >= 3:
            raise ValueError("AI 3D 任务队列已满，请稍后再试。")
        mine = [j for j in active if j.get("owner") == owner]
        if mine:
            raise ValueError("你已有一个 AI 3D 任务在进行中，请等它完成。")
        jid = "a3djob_" + uuid.uuid4().hex[:12]
        job = {"id": jid, "kind": kind, "payload": payload, "owner": owner,
               "status": "queued", "message": "排队中…", "progress": 0,
               "created_at": _now(), "updated_at": _now(), "result": None}
        _jobs[jid] = job
    _job_queue.put(jid)
    return {"ok": True, "job_id": jid}


def _public_job(job):
    if not job:
        return None
    return {k: job.get(k) for k in ("id", "kind", "status", "message", "progress",
                                    "created_at", "updated_at", "result")}


# ---------------------------------------------------------------- HTTP 入口
def handle_post(handler, path, body, user, rank=0):
    try:
        if path == "/plan3d/ai3d/generate_asset":
            prompt = str(body.get("prompt") or "").strip()
            image_data = body.get("image") or None
            if len(prompt) > 2000:
                raise ValueError("描述过长（上限 2000 字）")
            if not prompt and not image_data:
                raise ValueError("请输入描述或上传一张参考图")
            if image_data:
                _data_url_bytes(image_data)  # validate early
            res = _submit("asset", {"prompt": prompt, "image_data": image_data}, user)
            return handler._send(200, res)
        if path == "/plan3d/ai3d/generate_scene":
            prompt = str(body.get("prompt") or "").strip()
            if not prompt:
                raise ValueError("请输入小场景描述")
            if len(prompt) > 2000:
                raise ValueError("描述过长（上限 2000 字）")
            res = _submit("scene", {"prompt": prompt}, user)
            return handler._send(200, res)
        if path == "/plan3d/ai3d/status":
            jid = str(body.get("id") or "")
            with _jobs_lock:
                job = _jobs.get(jid)
            if not job:
                return handler._send(404, {"error": "not_found", "message": "任务不存在"})
            return handler._send(200, {"ok": True, "job": _public_job(job)})
        if path == "/plan3d/ai3d/assets":
            return handler._send(200, {"ok": True, "items": list_assets(60)})
        if path == "/plan3d/ai3d/scenes":
            items = []
            try:
                for n in sorted(os.listdir(SCENES_DIR), reverse=True)[:12]:
                    if n.endswith(".json"):
                        with open(os.path.join(SCENES_DIR, n), encoding="utf-8") as f:
                            s = json.load(f)
                        items.append({"id": s.get("id"), "title": s.get("title"),
                                      "description": s.get("description"), "created_at": s.get("created_at"),
                                      "count": len(s.get("instances") or [])})
            except Exception:
                pass
            return handler._send(200, {"ok": True, "items": items})
        if path == "/plan3d/ai3d/scene":
            sid = str(body.get("id") or "")
            if not sid or ".." in sid or "/" in sid or "\\" in sid:
                raise ValueError("场景编号无效")
            p = os.path.join(SCENES_DIR, sid + ".json")
            if not os.path.isfile(p):
                return handler._send(404, {"error": "not_found"})
            with open(p, encoding="utf-8") as f:
                return handler._send(200, {"ok": True, "scene": json.load(f)})
        return handler._send(404, {"error": "not_found"})
    except ValueError as e:
        return handler._send(400, {"error": "bad_request", "message": str(e)[:300]})
    except Exception as e:
        _log("ai3d http error: " + repr(e)[:700])
        return handler._send(502, {"error": "ai3d_error", "message": str(e)[:400]})


_ensure_dirs()
_ensure_worker()

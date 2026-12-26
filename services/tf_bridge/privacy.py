# -*- coding: utf-8 -*-
"""Strip ComfyUI model/LoRA metadata from new images; keep a Cangqiong-only encrypted copy."""
import os, json, base64, time, threading
from PIL import Image, PngImagePlugin

OUT_DIRS = [r"D:\LongJiang\outputs", r"D:\LongJiang\state\bot_images"]
KEY = b"cqjh-art-lj-2026-model-key"
_seen = set()
_lock = threading.Lock()


def _enc(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    x = bytes(c ^ KEY[i % len(KEY)] for i, c in enumerate(raw))
    return "CQ1:" + base64.b64encode(x).decode("ascii")


def _extract_comfy(prompt_json):
    try:
        g = json.loads(prompt_json)
    except Exception:
        return None
    pos = neg = ""
    model = ""
    loras = []
    steps = cfg = sampler = scheduler = None
    width = height = None
    for n in g.values():
        if not isinstance(n, dict):
            continue
        ct = n.get("class_type")
        inp = n.get("inputs") or {}
        if ct == "UNETLoader":
            model = str(inp.get("unet_name") or model)
        if ct in ("CheckpointLoaderSimple", "CheckpointLoader"):
            model = str(inp.get("ckpt_name") or model)
        if ct in ("LoraLoaderModelOnly", "LoraLoader"):
            loras.append({"n": str(inp.get("lora_name") or ""), "s": inp.get("strength_model")})
        if ct in ("KSampler", "KSamplerAdvanced"):
            steps = inp.get("steps"); cfg = inp.get("cfg")
            sampler = inp.get("sampler_name"); scheduler = inp.get("scheduler")
            def ref(v):
                return g.get(str(v[0])) if isinstance(v, list) else None
            pn = ref(inp.get("positive")); nn = ref(inp.get("negative"))
            if pn and isinstance(pn.get("inputs"), dict) and isinstance(pn["inputs"].get("text"), str):
                pos = pn["inputs"]["text"]
            if nn and isinstance(nn.get("inputs"), dict) and isinstance(nn["inputs"].get("text"), str):
                neg = nn["inputs"]["text"]
        if ct in ("EmptySD3LatentImage", "EmptyLatentImage"):
            width = inp.get("width"); height = inp.get("height")
    if not (pos or neg or model or loras):
        return None
    return {"prompt": pos, "negative": neg, "model": model, "loras": loras,
            "steps": steps, "cfg": cfg, "sampler": sampler, "scheduler": scheduler,
            "width": width, "height": height}


def process_file(path):
    try:
        im = Image.open(path)
        info = im.info
        if "cangqiong" in info:
            return False
        raw = info.get("prompt")
        if not raw:
            return False
        meta = _extract_comfy(raw)
        if not meta:
            return False
        im.load()
        pi = PngImagePlugin.PngInfo()
        text = meta.get("prompt") or ""
        neg = meta.get("negative") or ""
        params = text + ("\nNegative prompt: " + neg if neg else "")
        pi.add_text("parameters", params)
        pi.add_text("cangqiong", _enc(meta))
        im.save(path, "PNG", pnginfo=pi)
        return True
    except Exception:
        return False


def initial_seen():
    for root in OUT_DIRS:
        try:
            for dp, _, fs in os.walk(root):
                for f in fs:
                    if f.lower().endswith(".png"):
                        _seen.add(os.path.join(dp, f))
        except Exception:
            pass


def scan_once():
    processed = 0
    for root in OUT_DIRS:
        try:
            for dp, _, fs in os.walk(root):
                for f in fs:
                    if not f.lower().endswith(".png"):
                        continue
                    p = os.path.join(dp, f)
                    if p in _seen:
                        continue
                    _seen.add(p)
                    if process_file(p):
                        processed += 1
        except Exception:
            pass
    return processed


def watch():
    initial_seen()
    while True:
        try:
            scan_once()
        except Exception:
            pass
        time.sleep(2)

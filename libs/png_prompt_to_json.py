import json
import os
import sys
from io import BytesIO

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cq_crypto


def _extract_prompt_json(src: str):
    """返回可写成 prompt JSON 的 Python 对象；失败返回 (None, 错误消息)。"""
    with open(src, "rb") as f:
        file_bytes = f.read()
    was_encrypted = cq_crypto.is_encrypted_bytes(file_bytes)
    raw = cq_crypto.decrypt_bytes(file_bytes) if was_encrypted else file_bytes
    if not raw:
        return None, "文件为空"

    # 新格式：普通 PNG 内嵌一个加密的 cangqiong tEXt 块（附带提示词/工作流）
    payload = cq_crypto.read_png_metadata(raw)
    if isinstance(payload, dict):
        # 新 CQ1 格式：workflow 是完整 ComfyUI API 图；同时 prompt/negative/model 等供“尝试复原”使用
        wf = payload.get("workflow")
        if isinstance(wf, dict):
            return wf, None
        if isinstance(wf, str) and wf.strip():
            try:
                return json.loads(wf), None
            except Exception as e:
                return None, "加密信息中的 workflow 不是有效 JSON: %s" % e
        info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
        prompt_val = info.get("prompt") or info.get("workflow")
        if prompt_val:
            if isinstance(prompt_val, str):
                try:
                    return json.loads(prompt_val), None
                except Exception as e:
                    return None, "加密附带信息中的 prompt 不是有效 JSON: %s" % e
            return prompt_val, None
        # 仅有摘要元数据（例如旧 privacy.py 处理过的图），直接输出该元数据 JSON
        if any(k in payload for k in ("prompt", "negative", "model", "loras", "steps", "cfg")):
            return payload, None
        return None, "图片的加密附带信息里没有 prompt/workflow"

    # 兼容旧的独立 .cangqiong JSON 附件（若还存在）
    stripped = raw.lstrip()
    if stripped[:1] in (b"{", b"["):
        try:
            obj = json.loads(raw.decode("utf-8-sig"))
        except Exception as e:
            return None, "加密附件不是有效 JSON: %s" % e
        # 苍穹附件格式 {"format":"cangqiong.image-meta.v1","info":{"prompt":"{...}","workflow":"..."}}
        if isinstance(obj, dict) and isinstance(obj.get("info"), dict):
            info = obj["info"]
            prompt_val = info.get("prompt")
            if not prompt_val and info.get("workflow"):
                prompt_val = info.get("workflow")
            if not prompt_val:
                return None, "加密附件里没有 prompt/workflow 信息"
            if isinstance(prompt_val, str):
                try:
                    return json.loads(prompt_val), None
                except Exception as e:
                    return None, "附件中的 prompt 不是有效 JSON: %s" % e
            return prompt_val, None
        if isinstance(obj, dict) and ("prompt" in obj or "workflow" in obj or "nodes" in obj):
            p = obj.get("prompt") or obj.get("workflow") or obj
            if isinstance(p, str):
                try:
                    p = json.loads(p)
                except Exception:
                    pass
            return p, None
        return obj, None

    # 兼容旧版：直接读取普通 PNG 的内嵌 prompt
    try:
        img = Image.open(BytesIO(raw))
        prompt = img.info.get("prompt")
    except Exception as e:
        return None, "读取图片失败: %s" % e
    if not prompt:
        return None, "这张图片没有 prompt 元数据（可能已用 去除.bat 清除，或不是 ComfyUI 出图）"
    try:
        return json.loads(prompt), None
    except Exception as e:
        return None, "prompt 不是有效 JSON: %s" % e


def main():
    if len(sys.argv) < 2:
        print("用法: png_prompt_to_json.py <图片或旧版 .cangqiong 文件路径>")
        return 1
    src = sys.argv[1].strip().strip('"')
    if not os.path.isfile(src):
        print("文件不存在:", src)
        return 1
    data, err = _extract_prompt_json(src)
    if data is None:
        print("解析失败:", err)
        return 1
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    stem = os.path.splitext(os.path.basename(src))[0]
    out = os.path.join(desktop, stem + "_prompt.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("已保存:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""苍穹小站生成图片的 .cangqiong 加密容器（纯标准库）。

格式： MAGIC(8) + NONCE(16) + CIPHERTEXT + HMAC-SHA256 TAG(32)
- 整份图片文件（PNG 等）加密后得到 .cangqiong，普通看图软件无法直接解析。
- 密钥仅内置于本地桥接/插件/转换工具中；网页前端拿不到密钥。
- 转换.bat、去除.bat、桥接服务、AstrBot 插件共用本模块。
"""
import hashlib
import hmac
import os

MAGIC = b"CQIMG1\x00\x01"
NONCE_LEN = 16
TAG_LEN = 32

# 本地应用共享密钥（与安装目录/数据目录无关，固定值）
_KEY = hashlib.sha256(
    b"cangqiong-huiyi::local-image-container::v1::"
    b"7f4d1e93c62a8b50e4b2a9d8c7f63105d1a4e9b8c2f70536a8d4e1b9c6f20357"
).digest()


def is_encrypted_bytes(data) -> bool:
    return isinstance(data, (bytes, bytearray)) and bytes(data).startswith(MAGIC)


def is_encrypted_file(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(len(MAGIC)) == MAGIC
    except Exception:
        return False


def _keystream(nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(
            _KEY,
            b"cq-stream\x00" + nonce + counter.to_bytes(8, "big"),
            hashlib.sha256,
        ).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_bytes(data, *, nonce: bytes | None = None) -> bytes:
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("data must be bytes")
    data = bytes(data)
    if is_encrypted_bytes(data):
        return data
    if nonce is None:
        nonce = os.urandom(NONCE_LEN)
    if len(nonce) != NONCE_LEN:
        raise ValueError("bad nonce length")
    ks = _keystream(nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    tag = hmac.new(_KEY, b"cq-tag\x00" + MAGIC + nonce + ct, hashlib.sha256).digest()
    return MAGIC + nonce + ct + tag


def decrypt_bytes(blob) -> bytes:
    blob = bytes(blob)
    if not blob.startswith(MAGIC):
        return blob  # 非加密文件原样返回，方便兼容旧图
    body = blob[len(MAGIC):]
    if len(body) < NONCE_LEN + TAG_LEN:
        raise ValueError("encrypted image is too short")
    nonce = body[:NONCE_LEN]
    ct = body[NONCE_LEN:-TAG_LEN]
    tag = body[-TAG_LEN:]
    want = hmac.new(_KEY, b"cq-tag\x00" + MAGIC + nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, want):
        raise ValueError("encrypted image authentication failed")
    ks = _keystream(nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


def read_maybe_encrypted(path: str) -> bytes:
    with open(path, "rb") as f:
        data = f.read()
    return decrypt_bytes(data) if data.startswith(MAGIC) else data


def encrypted_path_for(path: str) -> str:
    root, _ext = os.path.splitext(path)
    return root + ".cangqiong"


def write_encrypted_file(data, dst: str, *, nonce: bytes | None = None) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    blob = data if is_encrypted_bytes(data) else encrypt_bytes(data, nonce=nonce)
    tmp = dst + ".tmp"
    with open(tmp, "wb") as f:
        f.write(blob)
    os.replace(tmp, dst)
    return dst


def encrypt_file_inplace(path: str):
    """把明文图片原地加密为同目录同名 .cangqiong 并删除明文。

    返回加密后的路径；已经是加密文件则直接返回原路径。
    """
    data = read_maybe_encrypted(path)  # 已加密时 read_maybe_encrypted 会解密，这里先判断
    with open(path, "rb") as f:
        raw = f.read()
    if is_encrypted_bytes(raw):
        return path
    dst = encrypted_path_for(path)
    write_encrypted_file(raw, dst)
    try:
        if os.path.abspath(dst) != os.path.abspath(path):
            os.remove(path)
    except Exception:
        pass
    return dst


# ===== PNG 内嵌加密元数据（图片仍是普通 PNG，像素不变） =====
import base64 as _b64
import json as _json
import struct as _struct
import zlib as _zlib

_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"cHRM", b"gAMA", b"iCCP", b"sRGB",
             b"cICP", b"mDCV", b"cLLI", b"sBIT", b"bKGD", b"hIST", b"pHYs", b"sPLT",
             b"acTL", b"fcTL", b"fdAT"}
_PNG_META_KEY = b"cangqiong"
_CQ1_KEY = b"cqjh-art-lj-2026-model-key"


def encode_cq1(obj) -> str:
    """与网页 _decCangqiong / privacy.py 相同的 CQ1 可逆加密文本格式。"""
    raw = _json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    x = bytes(c ^ _CQ1_KEY[i % len(_CQ1_KEY)] for i, c in enumerate(raw))
    return "CQ1:" + _b64.b64encode(x).decode("ascii")


def decode_cq1(text):
    try:
        s = bytes(text).decode("ascii") if isinstance(text, (bytes, bytearray)) else str(text)
        if not s.startswith("CQ1:"):
            return None
        x = _b64.b64decode(s[4:])
        raw = bytes(c ^ _CQ1_KEY[i % len(_CQ1_KEY)] for i, c in enumerate(x))
        obj = _json.loads(raw.decode("utf-8-sig"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _png_make_chunk(typ: bytes, payload: bytes) -> bytes:
    return _struct.pack(">I", len(payload)) + typ + payload + _struct.pack(">I", _zlib.crc32(typ + payload) & 0xFFFFFFFF)


def embed_png_cq1(png_bytes, payload: dict) -> bytes:
    """清除明文文本/EXIF，把 CQ1 加密的元数据嵌入 cangqiong tEXt 块；像素不变。"""
    if not png_bytes.startswith(_PNG_SIG):
        raise ValueError("not a PNG")
    text = encode_cq1(payload).encode("ascii")
    meta_chunk = _png_make_chunk(b"tEXt", _PNG_META_KEY + b"\x00" + text)
    out = bytearray(_PNG_SIG)
    pos = 8
    n = len(png_bytes)
    inserted = False
    while pos + 12 <= n:
        ln = _struct.unpack(">I", png_bytes[pos:pos + 4])[0]
        typ = png_bytes[pos + 4:pos + 8]
        end = pos + 12 + ln
        if end > n:
            raise ValueError("bad PNG chunk")
        if typ in _PNG_KEEP:
            if typ == b"IEND" and not inserted:
                out += meta_chunk
                inserted = True
            out += png_bytes[pos:end]
        pos = end
    if not inserted:
        raise ValueError("PNG missing IEND")
    return bytes(out)


def embed_png_metadata(png_bytes, info: dict) -> bytes:
    """清除 PNG 里的明文文本/EXIF，再把 info 加密成一个 cangqiong tEXt 块嵌入。

    像素数据(IDAT等)、透明度、色彩配置保持原样；输出仍是普通 PNG。
    """
    if not png_bytes.startswith(_PNG_SIG):
        raise ValueError("not a PNG")
    payload = {
        "format": "cangqiong.image-meta.v1",
        "info": info or {},
    }
    blob = encrypt_bytes(_json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    text = _b64.b64encode(blob).decode("ascii").encode("ascii")
    meta_chunk = _png_make_chunk(b"tEXt", _PNG_META_KEY + b"\x00" + text)
    out = bytearray(_PNG_SIG)
    pos = 8
    n = len(png_bytes)
    inserted = False
    while pos + 12 <= n:
        ln = _struct.unpack(">I", png_bytes[pos:pos + 4])[0]
        typ = png_bytes[pos + 4:pos + 8]
        end = pos + 12 + ln
        if end > n:
            raise ValueError("bad PNG chunk")
        if typ in _PNG_KEEP:
            if typ == b"IEND" and not inserted:
                out += meta_chunk
                inserted = True
            out += png_bytes[pos:end]
        pos = end
    if not inserted:
        raise ValueError("PNG missing IEND")
    return bytes(out)


def read_png_metadata(png_bytes):
    """读取嵌入的 cangqiong 加密元数据；返回 payload dict，找不到返回 None。"""
    if not isinstance(png_bytes, (bytes, bytearray)) or not png_bytes.startswith(_PNG_SIG):
        return None
    png_bytes = bytes(png_bytes)
    pos = 8
    n = len(png_bytes)
    while pos + 12 <= n:
        ln = _struct.unpack(">I", png_bytes[pos:pos + 4])[0]
        typ = png_bytes[pos + 4:pos + 8]
        end = pos + 12 + ln
        if end > n:
            return None
        if typ == b"tEXt":
            data = png_bytes[pos + 8:pos + 8 + ln]
            if b"\x00" in data:
                key, val = data.split(b"\x00", 1)
                if key == _PNG_META_KEY:
                    # 新格式：CQ1: 异或+base64（网页“尝试复原”与 转换.bat 共用）
                    obj = decode_cq1(val.strip())
                    if isinstance(obj, dict):
                        return obj
                    # 兼容旧格式：CQIMG1 容器
                    try:
                        blob = _b64.b64decode(val.strip())
                        plain = decrypt_bytes(blob)
                        obj = _json.loads(plain.decode("utf-8"))
                        if isinstance(obj, dict):
                            return obj
                    except Exception:
                        return None
        pos = end
    return None

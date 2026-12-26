# -*- coding: utf-8 -*-
"""去除.bat 的实际逻辑：解密 .cangqiong / 清理图片元数据，只把干净图片放进桌面 去除完成。

- 支持拖入单个文件或文件夹（文件夹会递归）
- 支持  新生成的 .cangqiong 加密容器 和 旧版普通 PNG/JPG/WebP
- 输出文件名统一为 插画.png / 插画2.png ...（保持格式）
- 每次运行先清空 去除完成 里的所有内容；原文件不动
"""
import os
from io import BytesIO
from pathlib import Path
import shutil
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cq_crypto

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
SUPPORTED_STRIP = {".png", ".jpg", ".jpeg", ".webp"}


def strip_png(b: bytes):
    if len(b) < 8 or b[:8] != b"\x89PNG\r\n\x1a\n":
        return b, False
    keep = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"cHRM", b"gAMA", b"iCCP", b"sRGB",
            b"cICP", b"mDCV", b"cLLI", b"sBIT", b"bKGD", b"hIST", b"pHYs", b"sPLT",
            b"acTL", b"fcTL", b"fdAT"}
    out = bytearray(b[:8])
    pos = 8
    changed = False
    n = len(b)
    while pos + 12 <= n:
        ln = int.from_bytes(b[pos:pos + 4], "big")
        typ = b[pos + 4:pos + 8]
        end = pos + 12 + ln
        if end > n:
            return b, False
        if typ in keep:
            out += b[pos:end]
        else:
            changed = True
        pos = end
    if pos != n:
        return b, False
    return bytes(out), changed


def strip_jpeg(b: bytes):
    if len(b) < 4 or b[0] != 0xFF or b[1] != 0xD8:
        return b, False
    out = bytearray(b[:2])
    pos = 2
    changed = False
    n = len(b)
    while pos < n:
        if b[pos] != 0xFF:
            return b, False
        while pos < n and b[pos] == 0xFF:
            pos += 1
        if pos >= n:
            return b, False
        marker = b[pos]
        pos += 1
        if marker == 0xDA:  # SOS：压缩数据原样保留
            out += b"\xff\xda"
            out += b[pos:]
            pos = n
            break
        if marker == 0xD9:
            out += b"\xff\xd9"
            break
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            out += bytes((0xFF, marker))
            continue
        if pos + 2 > n:
            return b, False
        seglen = (b[pos] << 8) | b[pos + 1]
        if seglen < 2 or pos + seglen > n:
            return b, False
        # APP1=EXIF/XMP, APP12/13=厂商/IPTC, COM=注释；保留 APP0/APP2(ICC)/APP14 等色彩技术段
        drop = marker in (0xE1, 0xEC, 0xED, 0xFE)
        if drop:
            changed = True
        else:
            out += bytes((0xFF, marker))
            out += b[pos:pos + seglen]
        pos += seglen
    if not changed:
        return b, False
    return bytes(out), True


def strip_webp(b: bytes):
    if len(b) < 12 or b[:4] != b"RIFF" or b[8:12] != b"WEBP":
        return b, False
    out = bytearray(b[:12])
    pos = 12
    changed = False
    n = len(b)
    while pos + 8 <= n:
        fourcc = b[pos:pos + 4]
        size = int.from_bytes(b[pos + 4:pos + 8], "little", signed=True)
        if size < 0 or pos + 8 + size > n:
            return b, False
        pad = size & 1
        if fourcc in (b"EXIF", b"XMP "):
            changed = True
        else:
            out += fourcc
            out += b[pos + 4:pos + 8]
            if fourcc == b"VP8X" and size >= 10:
                flag = b[pos + 8] & ~0x0C
                out.append(flag)
                out += b[pos + 9:pos + 8 + size]
            else:
                out += b[pos + 8:pos + 8 + size]
            if pad:
                out.append(0)
        pos += 8 + size + pad
    if pos != n or not changed:
        return b, False
    # 更新 RIFF 长度（小端）
    riff_len = (len(out) - 8).to_bytes(4, "little")
    out[4:8] = riff_len
    return bytes(out), True


def strip_image(raw: bytes, ext: str):
    ext = ext.lower()
    if ext == ".png":
        return strip_png(raw)
    if ext in (".jpg", ".jpeg"):
        return strip_jpeg(raw)
    if ext == ".webp":
        return strip_webp(raw)
    return raw, False


def detect_ext(raw: bytes, filename: str, was_encrypted: bool):
    if not was_encrypted:
        return os.path.splitext(filename)[1].lower()
    try:
        im = Image.open(BytesIO(raw))
        fmt = (im.format or "").upper()
        return {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "GIF": ".gif", "BMP": ".bmp",
                "TIFF": ".tif"}.get(fmt, ".png")
    except Exception:
        return ".png"


def main():
    if len(sys.argv) < 2 or not str(sys.argv[1]).strip():
        print("用法: quchu.py <图片或文件夹路径>")
        return 1
    target = str(sys.argv[1]).strip().strip('"')
    target = os.path.abspath(target)
    if not os.path.exists(target):
        print("找不到路径:", target)
        return 1

    desktop = Path(os.environ.get("QUCHU_OUT") or (Path.home() / "Desktop"))
    out_root = desktop / "去除完成"

    # 收集图片
    entries = []  # (source_path, relative_path)
    if os.path.isfile(target):
        _ext = os.path.splitext(target)[1].lower()
        if _ext in IMAGE_EXTS:
            entries.append((target, os.path.basename(target)))
        elif _ext == ".cangqiong":
            # 仅兼容旧版整图加密；新版 .cangqiong 是加密的提示词/工作流附件，不是图片
            try:
                with open(target, "rb") as _f:
                    _raw = _f.read()
                _dec = cq_crypto.decrypt_bytes(_raw) if cq_crypto.is_encrypted_bytes(_raw) else _raw
                if _dec.startswith(b"\x89PNG") or _dec.startswith(b"\xff\xd8") or (_dec[:4] == b"RIFF" and _dec[8:12] == b"WEBP"):
                    entries.append((target, os.path.basename(target)))
                else:
                    print("这是加密的提示词/工作流附件（不是图片）；请拖入对应的 PNG 图片或整个文件夹。")
                    return 1
            except Exception as e:
                print("读取附件失败:", e)
                return 1
        else:
            print("不是图片文件:", target)
            return 1
    else:
        for dp, ds, fs in os.walk(target):
            ds[:] = sorted(ds)
            # 如果输出目录刚好在来源里，跳过它
            ds[:] = [d for d in ds if os.path.abspath(os.path.join(dp, d)) != os.path.abspath(str(out_root))]
            for f in sorted(fs):
                # 新格式的 .cangqiong 是提示词/工作流附件，不复制；只处理真正的图片文件
                if os.path.splitext(f)[1].lower() in IMAGE_EXTS:
                    p = os.path.join(dp, f)
                    rel = os.path.relpath(p, target)
                    entries.append((p, rel))

    print("========== 去除（只留图片） ==========")
    print("来源：" + target)
    print("图片：%d 个（清除提示词 / 工作流 / EXIF / XMP 等，包括图片内加密的附带信息）" % len(entries))
    print("输出位置：%s（会先清空其中原有内容）" % out_root)

    # 清空原输出目录
    if out_root.exists():
        for child in out_root.iterdir():
            try:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            except Exception as e:
                print("清空输出目录失败:", e)
                return 1
    out_root.mkdir(parents=True, exist_ok=True)

    used_names = {}  # (dest_dir, stem?) -> set of names used
    cleaned = 0
    already = 0
    unsupported = 0
    failed = 0
    for src, rel in entries:
        try:
            with open(src, "rb") as f:
                file_raw = f.read()
            was_encrypted = cq_crypto.is_encrypted_bytes(file_raw)
            raw = cq_crypto.decrypt_bytes(file_raw) if was_encrypted else file_raw
            ext = detect_ext(raw, src, was_encrypted)
            if ext == ".jpeg":
                ext = ".jpg"
            if ext not in IMAGE_EXTS:
                ext = ".png"
            if ext in SUPPORTED_STRIP and ext != ".cangqiong":
                new_raw, changed = strip_image(raw, ext)
                if changed:
                    cleaned += 1
                else:
                    already += 1
                    new_raw = raw
            else:
                new_raw = raw
                unsupported += 1

            dest_dir = out_root / (Path(rel).parent if rel else Path("."))
            dest_dir.mkdir(parents=True, exist_ok=True)
            # 输出文件名：插画.ext、插画2.ext、插画3.ext...（按目录内已有文件递增）
            num = 1
            while True:
                base = "插画" if num == 1 else "插画%d" % num
                dest = dest_dir / (base + ext)
                if not dest.exists():
                    break
                num += 1
            dest.write_bytes(new_raw)
            print("已处理并复制：" + str(dest))
        except Exception as e:
            failed += 1
            print("图片处理失败：" + src + " -> " + str(e))

    print()
    print("完成：输出 %d 张图片到 %s" % (len(entries) - failed, out_root))
    print("      去除元数据 %d 张；本来就干净 %d 张；未处理格式 %d 张；失败 %d 张" % (cleaned, already, unsupported, failed))
    if unsupported:
        print("提示：BMP/GIF/TIFF 原样复制，未清除内嵌信息；PNG/JPG/JPEG/WebP 已处理。")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main())

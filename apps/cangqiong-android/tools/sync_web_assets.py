#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把仓库内桌面端前端资源（apps/cangqiong/web）同步进 Android 工程的 assets/web。

用法：
    python tools/sync_web_assets.py [桌面版 web 目录] [--token-file 令牌文件]

默认源目录：<仓库>/apps/cangqiong/web（与桌面端、桥接服务共用同一份构建产物）
令牌：优先 --token-file，其次环境变量 CQJH_BRIDGE_TOKEN；都没有时写空字符串（不把令牌提交进仓库）。
"""

import argparse
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(PROJECT))
DEFAULT_SRC = os.path.join(REPO, "apps", "cangqiong", "web")
DST = os.path.join(PROJECT, "app", "src", "main", "assets", "web")

PLACEHOLDERS = {
    "__BG__": "bg.jpg",
    "__MIKU__": "miku_intro.jpg",
    "__CONTACT_AVATAR__": "contact_avatar.png",
    "__L1__": "layers/l1.png",
    "__L2__": "layers/l2.png",
    "__L3__": "layers/l3.png",
    "__L4__": "layers/l4.png",
    "__L5__": "layers/l5.webp",
    "__TITLE__": "苍穹小站 · 绘忆",
}

COPY_FILES = [
    "bg.jpg",
    "miku_intro.jpg",
    "layers/l1.png",
    "layers/l2.png",
    "layers/l3.png",
    "layers/l4.png",
]


def read_token(token_file=None):
    if token_file:
        return open(token_file, encoding="utf-8").read().strip()
    env = os.environ.get("CQJH_BRIDGE_TOKEN", "").strip()
    if env:
        return env
    for cand in (os.path.join(os.path.dirname(DEFAULT_SRC), "bridge_token.txt"), os.path.join(PROJECT, "bridge_token.txt")):
        try:
            t = open(cand, encoding="utf-8").read().strip()
            if t:
                return t
        except OSError:
            continue
    return ""


def main():
    ap = argparse.ArgumentParser(description="同步桌面端前端资源到 Android 工程")
    ap.add_argument("src", nargs="?", default=None, help="桌面版 web 目录（默认仓库 apps/cangqiong/web）")
    ap.add_argument("--token-file", default=None, help="bridge_token.txt 路径（不指定则用环境变量 CQJH_BRIDGE_TOKEN 或仓库内令牌文件）")
    args = ap.parse_args()
    src = os.path.abspath(args.src) if args.src else os.path.abspath(DEFAULT_SRC)
    if not os.path.isdir(src):
        print("找不到桌面版 web 目录：" + src)
        return 1

    token = read_token(args.token_file)
    if not token:
        print("提示：未提供令牌，__TOKEN__ 将写为空字符串（构建自用包时可传 --token-file 或设置 CQJH_BRIDGE_TOKEN）")

    os.makedirs(os.path.join(DST, "layers"), exist_ok=True)

    html = open(os.path.join(src, "cangqiong.html"), encoding="utf-8").read()
    for key, value in PLACEHOLDERS.items():
        html = html.replace(key, value)
    html = html.replace("__TOKEN__", token)

    html = html.replace(
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">',
    )
    inject = ('<link rel="stylesheet" href="mobile.css">\n'
              '<script src="bridge.js"></script>\n')
    if "mobile.css" not in html:
        html = html.replace("</title>", "</title>\n" + inject, 1)

    with open(os.path.join(DST, "cangqiong.html"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(html)

    for name in COPY_FILES:
        source = os.path.join(src, name.replace("/", os.sep))
        target = os.path.join(DST, name.replace("/", os.sep))
        with open(source, "rb") as fin, open(target, "wb") as fout:
            fout.write(fin.read())

    layer5 = Image.open(os.path.join(src, "layers", "l5.png")).convert("RGB")
    if layer5.width > 1080:
        layer5 = layer5.resize((1080, round(layer5.height * 1080 / layer5.width)), Image.LANCZOS)
    layer5.save(os.path.join(DST, "layers", "l5.webp"), "WEBP", quality=85, method=6)

    avatar = Image.open(os.path.join(src, "contact_avatar.png")).convert("RGBA")
    avatar.thumbnail((256, 256), Image.LANCZOS)
    avatar.save(os.path.join(DST, "contact_avatar.png"), "PNG", optimize=True)

    leftover = [key for key in list(PLACEHOLDERS) + ["__TOKEN__"] if key in html]
    print("同步完成 ->", DST)
    print("剩余占位符：", leftover if leftover else "无")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

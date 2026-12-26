#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 apps/cangqiong/web/src/ 下的模块化前端构建为单文件 apps/cangqiong/web/cangqiong.html。

- 样式按 index.html 中 <link rel="stylesheet"> 的顺序内联
- 脚本按 index.html 中 <script src> 的顺序内联（经典脚本，共享全局作用域）
- 图标 / 背景 / 图层 / 角标图片以 base64 data URL 注入
- 版本号来自 apps/cangqiong/VERSION
- 产物是唯一需要提交给运行时的文件；services/tf_bridge 直接复用这份产物（不再单独保存副本）

用法：
    python tools/release/build_web.py            # 构建
    python tools/release/build_web.py --check    # 只校验产物是否与源码同步（不写文件）
"""
import argparse
import base64
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WEB = os.path.join(REPO, "apps", "cangqiong", "web")
SRC = os.path.join(WEB, "src")
OUT = os.path.join(WEB, "cangqiong.html")
VERSION_FILE = os.path.join(REPO, "apps", "cangqiong", "VERSION")
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml"}


def read_version():
    try:
        with open(VERSION_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "0.0.0"


def data_url(path):
    ext = os.path.splitext(path)[1].lower()
    mime = MIME.get(ext)
    if not mime:
        raise SystemExit("不支持的图片类型: " + path)
    with open(path, "rb") as f:
        return "data:%s;base64,%s" % (mime, base64.b64encode(f.read()).decode("ascii"))


def build():
    with open(os.path.join(SRC, "index.html"), encoding="utf-8") as f:
        html = f.read()

    # ---- CSS ----
    def css_sub(m):
        href = m.group(1)
        p = os.path.join(SRC, *href.split("/"))
        with open(p, encoding="utf-8") as f:
            return "<style>\n" + f.read().strip() + "\n</style>"

    html = re.sub(r'<link rel="stylesheet" href="([^"]+)">', css_sub, html)

    # ---- JS ----
    def js_sub(m):
        src = m.group(1)
        p = os.path.join(SRC, *src.split("/"))
        with open(p, encoding="utf-8") as f:
            code = f.read().strip()
        if "</script" in code.lower():
            raise SystemExit("脚本中出现 </script 字面量，无法内联: " + src)
        return "<script>\n" + code + "\n</script>"

    html = re.sub(r'<script src="([^"]+)"></script>', js_sub, html)

    # ---- 图标占位符 ----
    icons_dir = os.path.join(SRC, "assets", "icons")

    def icon_sub(m):
        name = m.group(1)
        return data_url(os.path.join(icons_dir, name + ".png"))

    html = re.sub(r"__ICON:([a-z0-9-]+)__", icon_sub, html)

    # ---- 角标图片 ----
    for ph, fname in (("__BORDER_TL_DATA__", "border_tl.png"), ("__BORDER_BR_DATA__", "border_br.png")):
        if ph in html:
            html = html.replace(ph, data_url(os.path.join(WEB, fname)))

    # ---- 版本号 ----
    ver = read_version()
    html = html.replace("__APP_VERSION__", "V" + ver)

    # ---- 其余运行时占位符保持原样：__TITLE__ __TOKEN__ __BG__ __MIKU__ __CONTACT_AVATAR__ __L1__..__L5__ ----
    return html


def main():
    ap = argparse.ArgumentParser(description="构建苍穹小站前端单文件产物")
    ap.add_argument("--check", action="store_true", help="只校验产物是否为最新，不写文件")
    args = ap.parse_args()
    html = build()
    if args.check:
        try:
            cur = open(OUT, encoding="utf-8").read()
        except OSError:
            cur = ""
        if cur != html:
            print("产物与源码不同步，请运行 python tools/release/build_web.py", file=sys.stderr)
            return 1
        print("产物与源码同步：%d 字符" % len(html))
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print("已构建 %s（%d 字符）" % (OUT, len(html)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

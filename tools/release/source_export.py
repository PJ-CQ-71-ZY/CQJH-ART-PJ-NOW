# -*- coding: utf-8 -*-
"""整理苍穹小站项目源码并生成 ZIP（仅白名单源码/资源，不含任何 Token、用户数据、模型或密钥）。

用法：
    python source_export.py                  # 打包本仓库，ZIP 存到 ~/Downloads
    python source_export.py --out 路径.zip    # 打包到指定位置
    python source_export.py --docs-only       # 只刷新仓库根目录的 README_SOURCE.md 与 source_manifest.txt
"""
import argparse
import io
import os
import time
import zipfile

ROOT = "cangqiong-source"
HOME = os.path.expanduser("~")
DESKTOP = os.path.join(HOME, "Desktop")
DOWNLOADS = os.path.join(HOME, "Downloads")
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOC_FILES = ("README_SOURCE.md", "source_manifest.txt")


def _skip_name(name: str) -> bool:
    low = name.lower()
    if ".bak" in low or low.endswith((".pyc", ".pyo", ".log", ".tmp", ".pem", ".key")):
        return True
    if low in ("__pycache__", ".git", ".idea", ".vscode", "node_modules", "outputs", ".venv", ".env"):
        return True
    # Android / Python 构建缓存与产物目录（绝不进源码包）
    if low in ("build", ".gradle", ".kotlin", "dist", "release", "tmp", "kotlin", "intermediates", "generated"):
        return True
    if low.endswith((".apk", ".aab", ".exe", ".dll", ".pyd", ".pyz", ".msi", ".pdb", ".keystore")):
        return True
    # 绝不打包的敏感/运行时数据
    if "bridge_token" in low or low in ("users.json", "sessions.json", "audit.jsonl", "pay_open.flag"):
        return True
    if low.startswith(("pay_wechat", "pay_alipay", "astrbot_plugin_sdgen_config")):
        return True
    return False


def _iter_files(repo_root: str):
    """按稳定顺序产出 (相对路径, 绝对路径)；跳过文档与敏感/运行时文件。"""
    for dp, ds, fs in os.walk(repo_root):
        ds[:] = sorted(d for d in ds if not _skip_name(d))
        for f in sorted(fs):
            if _skip_name(f):
                continue
            full = os.path.join(dp, f)
            rel = os.path.relpath(full, repo_root).replace(os.sep, "/")
            if rel in DOC_FILES:
                continue
            yield rel, full


README_TEMPLATE = """# 苍穹小站 项目源码包

整理时间：{now}

本仓库只包含白名单源码与运行所需的小型静态资源，便于接手开发/继续整理。
不包含以下内容：
- bridge_token.txt、账号/会话/审计、API 密钥、配置文件
- pay_wechat.png / pay_alipay.png 等收款码
- 运行数据（D:\\LongJiang\\state、D:\\LongJiang\\outputs）、用户上传文件
- 模型权重文件（safetensors/gguf 等）
- 历史 .bak 备份与 __pycache__
- 前端源码不内嵌的运行时占位符（__TOKEN__ 等），由桌面端/桥接服务在运行时注入

目录结构：
- apps/cangqiong/                 桌面端 app.py、spec、web/cangqiong.html（构建产物）与图层资源
- apps/cangqiong/web/src/          前端模块化源码：index.html 入口 + styles/ + js/ + core/ + features/ + i18n/ + assets/icons/
- apps/lihua/                     独立“梨花”本地绘图工具（文生图/图生图）
- apps/cangqiong-android/         Android 端工程（Kotlin WebView 外壳 + assets/web 同步产物 + tools/sync_web_assets.py + build-apk.ps1）
- services/tf_bridge/             本地桥接服务、网页端、plan3d 静态资源
- plugins/astrbot_plugin_SDGen/   AstrBot 绘图插件
- libs/                           公共模块 cq_crypto.py、quchu.py、png_prompt_to_json.py
- tools/release/                  打包/发布脚本：build_web.py（前端构建）、source_export.py、build_release.ps1、prepackage_check.ps1、build_windows_release.py（桌面端一键包/安装包）
- scripts/                        桌面 转换.bat、去除.bat
- tests/                          回归测试：run_all.py 入口 + web/（无头浏览器）+ bridge/（桥接接口）+ plugin/（插件队列/入口/工作流）+ e2e/（真实桥接托管页面）+ helpers/（预览生成）；当前 12 项 / 240 条断言
- docs/                           设计/发布文档（CLIENT_COMFYUI_PIPELINE.md、DUAL_PLATFORM_RELEASE.md）
- source_manifest.txt             本清单（仓库内全部文件的相对路径）

说明：
- libs/ 与 services/tf_bridge/ 由脚本按相对路径定位，桥接与插件的导入不依赖仓库所在盘符。
- 运行时数据目录（D:\\LongJiang\\state、D:\\LongJiang\\outputs 等）仍是原机器的绝对路径，
  换机器部署时需要按实际环境调整。
- 修改前端：编辑 apps/cangqiong/web/src/ 下的模块化源码，然后运行 python tools/release/build_web.py
  重新生成 apps/cangqiong/web/cangqiong.html；该产物同时被桌面端与桥接服务 /cangqiong 使用（桥接服务不再保存副本）。
- 主题：styles/tokens.css 中的 :root 与 [data-theme=lihua] 两套设计令牌，组件样式只引用变量，不使用强制优先级覆盖。
- 交互：所有事件通过 data-action / data-action-change 等属性 + js/actions-registry.js 声明式注册，模板中不拼接内联事件代码。
- 回归测试：python tests/run_all.py（共 12 项 / 240 条断言；浏览器与 e2e 部分需 Node.js + playwright-core + Chromium，依赖按当前用户目录自动探测，也可用 PLAYWRIGHT_CORE / CHROMIUM_EXE 指定，详见 tests/README.md）。
- 重新打包：python tools/release/source_export.py
"""


def build_docs(repo_root=None, now=None):
    """返回 (readme, manifest, files)；manifest 与 ZIP 内清单保持同一顺序。"""
    repo_root = repo_root or REPO_ROOT
    now = now or time.strftime("%Y-%m-%d %H:%M:%S")
    files = list(_iter_files(repo_root))
    readme = README_TEMPLATE.format(now=now)
    manifest = "\n".join(rel for rel, _ in files) + "\n"
    return readme, manifest, files


def build_zip_bytes(repo_root=None, now=None):
    """把仓库按 ROOT/ 前缀打包为 ZIP 字节串，返回 (bytes, 文件数)。"""
    readme, manifest, files = build_docs(repo_root, now)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel, full in files:
            z.write(full, ROOT + "/" + rel)
        z.writestr(ROOT + "/README_SOURCE.md", readme)
        z.writestr(ROOT + "/source_manifest.txt", manifest)
    return buf.getvalue(), len(files)


def make_filename():
    return "苍穹小站-源码-" + time.strftime("%Y%m%d-%H%M%S") + ".zip"


def save_to(path, data):
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    return path


def save_to_downloads(data, filename=None):
    filename = os.path.basename(filename or make_filename())
    return save_to(os.path.join(DOWNLOADS, filename), data)


def main():
    ap = argparse.ArgumentParser(description="整理苍穹小站项目源码并生成 ZIP")
    ap.add_argument("--out", help="ZIP 输出路径（默认 ~/Downloads/苍穹小站-源码-时间.zip）")
    ap.add_argument("--docs-only", action="store_true", help="只刷新仓库根目录的 README_SOURCE.md 与 source_manifest.txt")
    args = ap.parse_args()
    if args.docs_only:
        readme, manifest, files = build_docs()
        for name, text in (("README_SOURCE.md", readme), ("source_manifest.txt", manifest)):
            with open(os.path.join(REPO_ROOT, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        print("已更新说明与清单：%d 个文件" % len(files))
        return 0
    data, n = build_zip_bytes()
    dst = args.out or os.path.join(DOWNLOADS, make_filename())
    save_to(dst, data)
    print("已打包 %d 个文件：%s（%d 字节）" % (n, dst, len(data)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""苍穹小站 回归测试入口（tests/run_all.py）

用法：
    python tests/run_all.py              # 跑全部
    python tests/run_all.py --skip-web   # 只跑 Python 侧（桥接 / 插件）
    python tests/run_all.py --only web   # 只跑浏览器测试

依赖：
    - Python 3.9+（标准库即可）
    - 浏览器测试需要 Node.js 18+、playwright-core 与 Chromium（见 tests/web/harness.js 的环境变量）
      PLAYWRIGHT_CORE  指向 playwright-core 模块目录
      CHROMIUM_EXE     指向 chrome-headless-shell / chromium 可执行文件
    - 找不到依赖时浏览器测试会被标记为 SKIP（退出码仍为 0，除非出现 FAIL）

流程：
    1. python tools/release/build_web.py --check   构建产物与源码同步
    2. tests/web/*.js                              无头浏览器：UI 回归 / 行为 / 客户端管线 / 图生图上传
    3. tests/bridge/*.py                           桥接接口集成（mock ComfyUI / 重定向运行目录到临时目录）
    4. tests/plugin/*.py                           插件工作流执行方法（AST 提取 + mock ComfyUI）
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PY = sys.executable or "python"


def run(cmd, env=None, timeout=600, cwd=REPO):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace"), time.time() - t0
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace")
        return 124, out + "\n[TIMEOUT]", time.time() - t0
    except FileNotFoundError as e:
        return 127, str(e), time.time() - t0


def parse_summary(out):
    if out.lstrip().startswith("SKIP"):
        return {"pass": 0, "fail": 0, "errors": 0, "skip": True}
    """从输出中取最后一行 SUMMARY，或统计 PASS/FAIL 行。"""
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("SUMMARY "):
            d = {}
            for part in line.split()[1:]:
                k, _, v = part.partition("=")
                if v.lstrip("-").isdigit():
                    d[k] = int(v)
            return d
    p = sum(1 for l in out.splitlines() if l.startswith("PASS "))
    f = sum(1 for l in out.splitlines() if l.startswith("FAIL "))
    return {"pass": p, "fail": f, "errors": 0}


def main():
    ap = argparse.ArgumentParser(description="苍穹小站回归测试")
    ap.add_argument("--skip-web", action="store_true")
    ap.add_argument("--skip-python", action="store_true")
    ap.add_argument("--only", choices=["web", "bridge", "plugin", "e2e", "build"])
    ap.add_argument("--verbose", "-v", action="store_true")
    args = ap.parse_args()

    results = []  # (name, status, detail, seconds)

    # ---------- 1. 构建同步 ----------
    if args.only in (None, "build"):
        code, out, dt = run([PY, os.path.join("tools", "release", "build_web.py"), "--check"])
        ok = code == 0
        results.append(("build_web --check", "PASS" if ok else "FAIL", out.strip().splitlines()[-1][:120] if out.strip() else "", dt))
        if args.verbose or not ok:
            print(out)

    # ---------- 2. 浏览器测试 ----------
    web_dir = os.path.join(HERE, "web")
    if not args.skip_web and not args.skip_python and args.only in (None, "web"):
        node = shutil.which("node")
        if not node:
            results.append(("web/*", "SKIP", "未找到 node", 0))
        else:
            # 能力探测：没有 playwright-core 或 Chromium 时直接标记 SKIP，而不是逐个脚本失败
            missing = []
            probe = "const h=require('./tests/web/harness.js');process.exit(h.findBrowserExecutable()?0:4)"
            code_p, out_p, _ = run([node, "-e", probe], env=dict(os.environ, CQ_PREVIEW=os.path.join(HERE, 'helpers', 'make_preview.py'), CQ_PREVIEW_RAW='x'), timeout=90)
            if code_p != 0:
                if '未找到 playwright-core' in out_p or 'Cannot find module' in out_p:
                    missing.append("playwright-core")
                elif '未找到 Chromium' in out_p:
                    missing.append("Chromium")
                else:
                    missing.append("浏览器运行环境（%s）" % out_p.strip().splitlines()[-1][:60] if out_p.strip() else "浏览器运行环境")
            if missing:
                results.append(("web/*", "SKIP", "缺少 " + ", ".join(missing) + "（见 tests/README.md）", 0))
                web_dir = None
        if node and web_dir and os.path.isdir(web_dir):
            work = tempfile.mkdtemp(prefix="cq-web-test-")
            shots = os.path.join(work, "shots")
            os.makedirs(shots, exist_ok=True)
            env = dict(os.environ)
            env.update({"CQ_ROOT": REPO, "CQ_WORK": work, "CQ_SHOTS": shots, "PYTHON": PY})
            # 预生成预览页（也可由 harness.js 自动触发）
            code, out, dt = run([PY, os.path.join(HERE, "helpers", "make_preview.py"), "--root", REPO, "--out-dir", work], env=env, timeout=120)
            if code != 0:
                results.append(("preview", "FAIL", out.strip()[-200:], dt))
            else:
                env["CQ_PREVIEW"] = os.path.join(work, "preview.html")
                env["CQ_PREVIEW_RAW"] = os.path.join(work, "preview_raw.html")
                for name in sorted(os.listdir(web_dir)):
                    if not name.startswith("test_") or not name.endswith(".js"):
                        continue
                    code, out, dt = run([node, os.path.join(web_dir, name)], env=env, timeout=300)
                    if code == 127 or ("Cannot find module" in out and "harness" in out):
                        results.append((name, "SKIP", "缺少 playwright-core / 浏览器", dt))
                    else:
                        s = parse_summary(out)
                        ok = code == 0 and s.get("fail", 0) == 0 and s.get("errors", 0) == 0
                        results.append((name, "PASS" if ok else "FAIL", "pass=%d fail=%d errors=%d" % (s.get("pass", 0), s.get("fail", 0), s.get("errors", 0)), dt))
                        if args.verbose or not ok:
                            print("---- " + name + " ----")
                            print(out[-3000:])
            # 截图默认保留在临时目录，仅当设置 CQ_KEEP_SHOTS 时打印路径
            if os.environ.get("CQ_KEEP_SHOTS"):
                print("screenshots:", shots)

    # ---------- 3. Python 侧测试 ----------
    if not args.skip_python and args.only in (None, "bridge", "plugin", "e2e"):
        groups = ["bridge", "plugin", "e2e"] if args.only is None else [args.only]
        for g in groups:
            d = os.path.join(HERE, g)
            if not os.path.isdir(d):
                continue
            for name in sorted(os.listdir(d)):
                if not name.startswith("test_") or not name.endswith(".py"):
                    continue
                code, out, dt = run([PY, os.path.join(d, name)], timeout=240)
                s = parse_summary(out)
                ok = code == 0
                status = "SKIP" if s.get("skip") else ("PASS" if ok else "FAIL")
                results.append((g + "/" + name, status, "SKIP 缺少浏览器依赖" if s.get("skip") else "pass=%d fail=%d" % (s.get("pass", 0), s.get("fail", 0)), dt))
                if args.verbose or not ok:
                    print("---- " + name + " ----")
                    print(out[-3000:])

    # ---------- 汇总 ----------
    print("")
    print("=" * 72)
    width = max(len(r[0]) for r in results) if results else 10
    for name, status, detail, dt in results:
        print("%-6s %-*s %-34s %6.1fs" % (status, width, name, detail, dt))
    print("=" * 72)
    passed = sum(1 for r in results if r[1] == "PASS")
    failed = sum(1 for r in results if r[1] == "FAIL")
    skipped = sum(1 for r in results if r[1] == "SKIP")
    print("TOTAL %d  PASS %d  FAIL %d  SKIP %d" % (len(results), passed, failed, skipped))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

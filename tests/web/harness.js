/* 测试公共设施：定位仓库、定位浏览器、生成预览页、统一结果输出。
   约定（由 tests/run_all.py 设置）：
     CQ_ROOT    仓库根目录（cangqiong-source/）
     CQ_WORK    临时工作目录（构建的预览页、截图）
     CQ_SHOTS   截图目录
     CQ_PREVIEW 已注入资源（token/title/背景/图层/头像）的预览页绝对路径
     CQ_PREVIEW_RAW 未替换 __TOKEN__ 的预览页（用于令牌从 URL 片段读取的测试）
     PLAYWRIGHT_CORE   playwright-core 模块目录（可选；否则尝试常见安装位置）
     CHROMIUM_EXE     浏览器可执行文件（可选；否则自动探测）
   独立运行：node tests/web/test_ui_regression.js（自动初始化工作目录并生成预览）。 */
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const { execFileSync } = require('child_process');

const REPO = path.resolve(__dirname, '..', '..');
// 自动探测本机 Playwright 浏览器缓存（Windows：%LOCALAPPDATA%/ms-playwright 或 %USERPROFILE%/AppData/Local/ms-playwright），不写死用户名
function detectPlaywrightBrowsers() {
  const roots = [process.env.PLAYWRIGHT_BROWSERS_PATH, process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, 'ms-playwright') : '', path.join(os.homedir(), 'AppData', 'Local', 'ms-playwright'), path.join(os.homedir(), '.cache', 'ms-playwright')].filter(Boolean);
  const out = [];
  for (const root of roots) {
    let names = [];
    try { names = fs.readdirSync(root); } catch (e) { continue; }
    for (const name of names) {
      if (name.startsWith('chromium_headless_shell-')) {
        for (const sub of ['chrome-headless-shell-win64/chrome-headless-shell.exe', 'chrome-headless-shell-linux64/chrome-headless-shell', 'chrome-headless-shell-mac-x64/chrome-headless-shell', 'chrome-headless-shell-mac-arm64/chrome-headless-shell']) out.push(path.join(root, name, sub));
      } else if (name.startsWith('chromium-')) {
        for (const sub of ['chrome-win64/chrome.exe', 'chrome-win/chrome.exe', 'chrome-linux64/chrome', 'chrome-linux/chrome', 'chrome-mac/Chromium.app/Contents/MacOS/Chromium']) out.push(path.join(root, name, sub));
      }
    }
  }
  return out;
}
const CANDIDATE_BROWSERS = [process.env.CHROMIUM_EXE].concat(detectPlaywrightBrowsers(), [
  '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
]).filter(Boolean);

function findBrowserExecutable() {
  for (const p of CANDIDATE_BROWSERS) { try { if (fs.existsSync(p)) return p; } catch (e) {} }
  throw new Error('未找到 Chromium 可执行文件：请设置环境变量 CHROMIUM_EXE');
}

function loadPlaywright() {
  // 仅在未显式指定 PLAYWRIGHT_CORE 时才回退到本机已知路径（按当前用户目录推导），便于测试“缺少依赖”的场景
  const dirs = [process.env.PLAYWRIGHT_CORE || 'playwright-core', 'playwright'];
  if (!process.env.PLAYWRIGHT_CORE) dirs.push(path.join(os.homedir(), '.dsh', 'profiles', 'desktop', 'node_modules', 'playwright-core'));
  for (const d of dirs) {
    try {
      const m = require(d);
      if (m && typeof m.chromium === 'object' && m.chromium && typeof m.chromium.launch === 'function') return m;
      if (m && typeof m.chromium === 'object' && m.chromium && typeof m.chromium.launch === 'function') return m;
    } catch (e) {}
  }
  throw new Error('未找到 playwright-core：请 npm i -D playwright-core 或设置环境变量 PLAYWRIGHT_CORE');
}

function ensurePreview() {
  if (process.env.CQ_PREVIEW && fs.existsSync(process.env.CQ_PREVIEW)) return;
  const root = REPO;
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'cq-web-test-'));
  const py = process.env.PYTHON || 'python';
  const script = path.join(__dirname, '..', 'helpers', 'make_preview.py');
  execFileSync(py, [script, '--root', root, '--out-dir', work], { stdio: 'inherit' });
  process.env.CQ_ROOT = root;
  process.env.CQ_WORK = work;
  process.env.CQ_SHOTS = path.join(work, 'shots');
  fs.mkdirSync(process.env.CQ_SHOTS, { recursive: true });
  process.env.CQ_PREVIEW = path.join(work, 'preview.html');
  process.env.CQ_PREVIEW_RAW = path.join(work, 'preview_raw.html');
}

module.exports = { loadPlaywright, findBrowserExecutable, ensurePreview, REPO, get chromium() { return chromium; }, CQ: { get PAGE() { return "file:///" + process.env.CQ_PREVIEW; }, get PAGE_RAW() { return "file:///" + process.env.CQ_PREVIEW_RAW; }, get ROOT() { return process.env.CQ_ROOT; }, get OUT() { return process.env.CQ_SHOTS; }, get EXE() { return findBrowserExecutable(); } } };

// 模块加载即准备预览页并解析 playwright（供各测试脚本直接 require）
ensurePreview();
const { chromium } = loadPlaywright();

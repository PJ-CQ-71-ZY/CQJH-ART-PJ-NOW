/* 双端适配回归（Android WebView 来源 + 本地成品保存 + 窄屏设置）
   - 用 Playwright route 伪造 https://appassets.androidplatform.net/assets/web/cangqiong.html 文档响应，
     模拟 Android WebView 的页面来源；验证新前端不把 API 指向 asset 域，而是回退到内置远端；
   - 注入 Android bridge.js 与 window.Android 桩，验证本地 ComfyUI 成品「保存到本机」走 save_chat_file（PNG base64）；
   - 自定义 androidServer → __CQ_REMOTE_BASE__ → REMOTE_BASE；返回键先关管理菜单；390px 窄屏设置不溢出。 */
const { chromium, findBrowserExecutable } = require('./harness.js');
const fs = require('fs');
const path = require('path');
const ROOT = process.env.CQ_ROOT;
const EXE = findBrowserExecutable();
const PAGE = 'file:///' + process.env.CQ_PREVIEW;
const ANDROID_URL = 'https://appassets.androidplatform.net/assets/web/cangqiong.html';
const BRIDGE_JS = path.join(ROOT, 'apps', 'cangqiong-android', 'app', 'src', 'main', 'assets', 'web', 'bridge.js');
const PNG_1PX = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
const MANIFEST = { plugins: [{ name: 'anima', label: 'ANIMA', cases: [{ display: 3, name: 'ANIMA 基础', intro: 'x', models: ['a.safetensors'] }] }] };
const ME = { ok: true, user: { name: '舟叶', perm: '终梦', uid: 1001, avatar: '' } };
function finish(out, errors) {
  let failed = 0;
  for (const line of out) { console.log(line); if (line.startsWith('FAIL')) failed++; }
  if (errors.length) { console.log('ERRORS: ' + JSON.stringify(errors)); failed += errors.length; }
  console.log('SUMMARY pass=' + out.filter(l => l.startsWith('PASS')).length + ' fail=' + out.filter(l => l.startsWith('FAIL')).length + ' errors=' + errors.length);
  process.exitCode = failed ? 1 : 0;
}
(async () => {
  const browser = await chromium.launch({ executablePath: EXE, headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push('PAGEERROR: ' + e.message));
  const requested = [];
  const html = fs.readFileSync(process.env.CQ_PREVIEW, 'utf8');
  const bridgeSrc = fs.readFileSync(BRIDGE_JS, 'utf8');
  await page.route('**/*', async route => {
    const req = route.request(); const u = req.url();
    if (u === ANDROID_URL) return route.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: html });
    if (u.startsWith('file://') || u.startsWith('data:') || u.startsWith('blob:')) return route.continue();
    requested.push(u);
    if (u.startsWith('http://127.0.0.1:8188')) {
      const p = new URL(u).pathname;
      if (p === '/system_stats') return route.fulfill({ status: 200, contentType: 'application/json', body: '{"system":{"comfyui_version":"0.3.test"}}' });
      if (p === '/prompt') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ prompt_id: 'p1' }) });
      if (p === '/history/p1') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ p1: { status: { status_str: 'success' }, outputs: { '9': { images: [{ filename: 'android_out.png', subfolder: '', type: 'output' }] } } } }) });
      if (p === '/view') return route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from(PNG_1PX, 'base64') });
      return route.fulfill({ status: 404, body: 'no' });
    }
    if (u.startsWith('https://longjiang.cqjh-art-lj.top') || u.startsWith('http://127.0.0.1:1211') || u.startsWith('http://192.168.1.10:1211')) {
      const p = new URL(u).pathname;
      const m = { '/health': { ok: true }, '/auth/me': ME, '/manifest': MANIFEST, '/ui': { llm_translate: true }, '/out': { since: 1, items: [] }, '/progress': { status: 'idle', pending: 0 }, '/policy': { ok: true, min_version: '' } };
      if (m[p]) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(m[p]) });
      return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    }
    return route.abort();
  });
  // 注入 Android 桥（pywebview 模拟层）与 window.Android 桩，在页面脚本之前执行
  await page.addInitScript({ content: bridgeSrc });
  await page.addInitScript({ content: `window.__saved=[]; window.__dl=[]; window.Android = { saveChatFile: function(name,b64,id){ window.__saved.push({name:name,b64:b64}); window.__bridgeResolve(id, JSON.stringify({ok:true,path:'Pictures/苍穹小站/'+name})); }, getSettings:function(id){ window.__bridgeResolve(id, JSON.stringify({title:'苍穹小站 · 绘忆'})); }, setTitle:function(t,id){ window.__bridgeResolve(id, '{"ok":true}'); }, pickImage:function(k,id){ window.__bridgeResolve(id, '{"error":"已取消"}'); }, downloadUrl:function(u,n){ window.__dl.push({u:u,n:n}); }, debugLog:function(m){}, openImage:function(u){} };` });
  await page.addInitScript(() => { try { localStorage.setItem('authToken', 'test-token'); localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify({ mode: 'client', comfyUrl: 'http://127.0.0.1:8188', model: 'dream.safetensors', sampler: 'euler', scheduler: 'normal', steps: 20, cfg: 7, width: 768, height: 1024, uploadResult: false, timeoutSec: 60, clientExec: 'local' })); } catch (e) {} });
  await page.goto(ANDROID_URL, { waitUntil: 'load' });
  await page.waitForTimeout(1500);
  await page.click('#startBtn'); await page.waitForTimeout(2600);
  const out = [];
  const check = (name, cond, extra) => out.push((cond ? 'PASS ' : 'FAIL ') + name + (extra !== undefined ? ' :: ' + JSON.stringify(extra).slice(0, 260) : ''));
  const baseInfo = await page.evaluate(() => ({ base: (typeof BASE !== 'undefined') ? BASE : null, remote: (typeof REMOTE_BASE !== 'undefined') ? REMOTE_BASE : null, origin: location.origin, hasBridge: !!(window.pywebview && window.pywebview.api) }));
  check('Android asset origin detected as WebView shell', baseInfo.origin === 'https://appassets.androidplatform.net', baseInfo.origin);
  check('Android remote base falls back to built-in server (not asset origin)', baseInfo.remote === 'https://longjiang.cqjh-art-lj.top', { base: baseInfo.base, remote: baseInfo.remote });
  check('API requests go to built-in remote, not appassets', requested.some(u => u.startsWith('https://longjiang.cqjh-art-lj.top/')) && !requested.some(u => u.startsWith('https://appassets.androidplatform.net/')), requested.filter(u => u.includes('appassets')).slice(0, 3));
  check('Android bridge injected window.pywebview.api', baseInfo.hasBridge === true, baseInfo.hasBridge);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  await page.fill('#pos', 'android save test');
  await page.click('#genBtn');
  await page.waitForFunction(() => !!document.querySelector('#meta .client-save-btn'), null, { timeout: 15000 }).catch(() => {});
  const afterGen = await page.evaluate(() => ({ meta: document.getElementById('meta').textContent, btn: !!document.querySelector('#meta .client-save-btn'), stageImg: !!document.querySelector('#stage img') }));
  check('client pipeline result shows local-save button in preview meta', afterGen.btn && afterGen.stageImg && /android_out\.png/.test(afterGen.meta), afterGen);
  await page.click('#meta .client-save-btn');
  await page.waitForTimeout(800);
  const saved = await page.evaluate(() => window.__saved || []);
  check('save to local device calls Android bridge save_chat_file with .png name', saved.length === 1 && /\.png$/.test(saved[0].name), saved[0] && { name: saved[0].name, len: saved[0].b64.length });
  check('saved payload is PNG base64 (iVBORw0KGgo...)', saved.length === 1 && saved[0].b64.indexOf('iVBORw0KGgo') === 0, saved[0] && saved[0].b64.slice(0, 16));
  // --- 自定义服务器：写入 androidServer 后重载，确认 REMOTE_BASE 采用自定义地址 ---
  await page.evaluate(() => { try { localStorage.setItem('androidServer', 'http://192.168.1.10:1211'); } catch (e) {} });
  requested.length = 0;
  await page.reload({ waitUntil: 'load' });
  await page.waitForTimeout(1500);
  await page.click('#startBtn'); await page.waitForTimeout(2000);
  const custom = await page.evaluate(() => ({ base: (typeof BASE !== 'undefined') ? BASE : null, remote: (typeof REMOTE_BASE !== 'undefined') ? REMOTE_BASE : null }));
  check('custom androidServer becomes REMOTE_BASE via __CQ_REMOTE_BASE__', custom.remote === 'http://192.168.1.10:1211' && custom.base === 'http://192.168.1.10:1211', custom);
  // --- 返回键：打开管理菜单后 __androidBack 应先关闭菜单 ---
  await page.click('#navMoreBtn'); await page.waitForTimeout(300);
  const menuOpen = await page.evaluate(() => document.getElementById('navMore').classList.contains('open'));
  const back1 = await page.evaluate(() => window.__androidBack());
  const menuClosed = await page.evaluate(() => !document.getElementById('navMore').classList.contains('open'));
  check('android back closes open nav-more menu first', menuOpen && back1 === true && menuClosed, { menuOpen, back1, menuClosed });
  // --- 窄屏：设置页管线分区不撑破视口 ---
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(400);
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(800);
  const narrow = await page.evaluate(() => {
    const pane = document.getElementById('clientPipeSection');
    if (!pane) return { missing: true };
    const vw = window.innerWidth;
    const bad = [];
    pane.querySelectorAll('input,select,textarea,button').forEach(el => { const r = el.getBoundingClientRect(); if (r.width > 0 && (r.right > vw + 1 || r.left < -1)) bad.push({ tag: el.tagName, id: el.id, right: Math.round(r.right), vw }); });
    const r = pane.getBoundingClientRect();
    return { vw, paneRight: Math.round(r.right), scrollW: document.documentElement.scrollWidth, bad: bad.slice(0, 6) };
  });
  check('narrow viewport: pipeline settings controls stay inside viewport', !narrow.missing && narrow.bad.length === 0 && narrow.paneRight <= narrow.vw + 1, narrow);
  await browser.close();
  finish(out, errors);
})().catch(e => { console.error('FATAL', e); process.exit(1); });

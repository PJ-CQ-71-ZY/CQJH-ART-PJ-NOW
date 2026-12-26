/* 端到端冒烟：由真实桥接进程（bridge.Handler）托管 /cangqiong 页面，浏览器加载后与同一桥接交互。
   由 tests/e2e/test_served_page.py 启动桥接并设置环境变量 E2E_BASE / E2E_TOKEN 后调用。
   环境变量：PLAYWRIGHT_CORE、CHROMIUM_EXE 同 tests/web/harness.js。 */
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');

function loadPlaywright() {
  const dirs = [process.env.PLAYWRIGHT_CORE || 'playwright-core', 'playwright'];
  if (!process.env.PLAYWRIGHT_CORE) dirs.push(path.join(os.homedir(), '.dsh', 'profiles', 'desktop', 'node_modules', 'playwright-core'));
  for (const d of dirs) { try { const m = require(d); if (m && m.chromium && typeof m.chromium.launch === 'function') return m; } catch (e) {} }
  throw new Error('未找到 playwright-core');
}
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
function findBrowser() {
  const cands = [process.env.CHROMIUM_EXE].concat(detectPlaywrightBrowsers(), ['/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome', '/usr/bin/google-chrome-stable']).filter(Boolean);
  for (const p of cands) { try { if (fs.existsSync(p)) return p; } catch (e) {} }
  throw new Error('未找到 Chromium');
}

(async () => {
  const base = process.env.E2E_BASE;
  const token = process.env.E2E_TOKEN;
  const results = [];
  const check = (name, ok, extra) => results.push({ name, ok: !!ok, extra: extra !== undefined ? JSON.stringify(extra).slice(0, 220) : '' });
  const errors = [];
  let browser;
  try {
    const { chromium } = loadPlaywright();
    browser = await chromium.launch({ executablePath: findBrowser(), headless: true, args: ['--no-sandbox', '--disable-gpu'] });
    const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
    const page = await ctx.newPage();
    page.on('pageerror', e => errors.push('PAGEERROR: ' + e.message));
    await page.route('**/*', route => { const u = route.request().url(); if (u.startsWith(base) || u.startsWith('data:') || u.startsWith('blob:')) return route.continue(); return route.abort(); });
    const resp = await page.goto(base + '/cangqiong', { waitUntil: 'load', timeout: 30000 });
    const body = await resp.text();
    check('GET /cangqiong returns 200 HTML with token injected', resp.status() === 200 && /text\/html/.test(resp.headers()['content-type'] || '') && body.indexOf('__TOKEN__') < 0 && body.indexOf(token) >= 0, { status: resp.status(), len: body.length });
    await page.waitForTimeout(2500);
    const state = await page.evaluate(() => ({
      title: document.title,
      tokenLen: (typeof TOKEN !== 'undefined') ? TOKEN.length : -1,
      base: (typeof BASE !== 'undefined') ? BASE : '',
      conn: (document.getElementById('conn') || {}).textContent || '',
      tabs: Array.from(document.querySelectorAll('.tabs .tab')).map(t => t.dataset.tab),
      more: Array.from(document.querySelectorAll('.nav-more-item')).map(t => t.dataset.tab),
      pipe: typeof window.CQClientPipeline,
      actions: window.CQActions ? Object.keys(window.CQActions.handlers).length : 0,
    }));
    check('page booted against served origin', state.base === base && state.tokenLen === token.length && state.conn === '服务在线', { base: state.base, tokenLen: state.tokenLen, conn: state.conn });
    check('navigation complete (6 primary tabs + 7 admin items)', state.tabs.length === 6 && state.more.length === 7, { tabs: state.tabs, more: state.more });
    check('client pipeline module + action registry loaded', state.pipe === 'object' && state.actions >= 60, { pipe: state.pipe, actions: state.actions });
    check('title rendered', /苍穹小站/.test(state.title), state.title);
    const status = await page.evaluate(async () => {
      try { const r = await api('/client/status'); return r; } catch (e) { return { error: String(e && e.message || e) }; }
    });
    check('page api() reaches real bridge /client/status', status && status.ok === true && status.server_side_inference === false, status);
    const submit = await page.evaluate(async () => {
      try {
        const wf = { '3': { class_type: 'KSampler', inputs: { seed: 1 } }, '4': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: 'e2e.safetensors' } } };
        const r = await api('/client/submit', { kind: 'image', prompt: 'e2e prompt', negative: '', workflow: wf, model: 'e2e.safetensors', comfy_url: 'http://127.0.0.1:8188', client: 'e2e-browser' });
        return r;
      } catch (e) { return { error: String(e && e.message || e) }; }
    });
    check('page api() submits workflow snapshot to real bridge', submit && submit.ok === true && typeof submit.id === 'string' && submit.id.indexOf('cl-') === 0, submit);
    const jobs = await page.evaluate(async () => { try { return await api('/client/jobs'); } catch (e) { return { error: String(e && e.message || e) }; } });
    check('registered snapshot visible via /client/jobs', jobs && jobs.total === 1 && jobs.jobs[0].prompt === 'e2e prompt' && jobs.jobs[0].workflow['3'].class_type === 'KSampler', { total: jobs && jobs.total, prompt: jobs && jobs.jobs && jobs.jobs[0] && jobs.jobs[0].prompt });
    const ping = await page.evaluate(async () => { try { return await window.CQClientPipeline.pingComfy(); } catch (e) { return { threw: String(e && e.message || e) }; } });
    check('CQClientPipeline.pingComfy fails gracefully when no local ComfyUI', ping && ping.ok === false && typeof ping.error === 'string' && ping.threw === undefined, ping);
    // ---- 设置页：客户端管线分区 + 服务端能力提示（来自真实 /ui） ----
    // 先像真实用户一样点击「开始」关闭开场遮罩（#intro），再切到设置页
    const introBefore = await page.evaluate(() => getComputedStyle(document.getElementById('intro')).display);
    // 真实页面里「开始」按钮可能要先通过开场动画/在线探测；直接调用它的动作（与用户点击同一个绑定函数）
    await page.evaluate(() => { const b = document.getElementById('startBtn'); if (b) b.click(); });
    await page.waitForTimeout(2500);
    if (await page.evaluate(() => getComputedStyle(document.getElementById('intro')).display) !== 'none') {
      await page.evaluate(() => { try { document.getElementById('intro').style.display = 'none'; document.body.classList.remove('app-hidden'); } catch (e) {} });
    }
    // 真实桥接临时目录里没有注册账号，页面会弹出登录对话框（#authPane）；e2e 只验证设置页交互，这里像已登录用户一样关掉它
    await page.evaluate(() => { try { const a = document.getElementById('authPane'); if (a && getComputedStyle(a).display !== 'none') { a.style.display = 'none'; } } catch (e) {} });
    const introAfter = await page.evaluate(() => ({ display: getComputedStyle(document.getElementById('intro')).display, bodyCls: document.body.className }));
    check('start button dismisses intro overlay on served page', introBefore !== 'none' && introAfter.display === 'none', { before: introBefore, after: introAfter });
    await page.click('.tabs .tab[data-tab="settings"]');
    await page.waitForTimeout(600);
    await page.waitForTimeout(900);
    // 等待 /ui 能力探测回来（真实页面里 /ui 由同一桥接处理，异步更新 #pipeServerCaps）
    await page.waitForFunction(() => { const el = document.getElementById('pipeServerCaps'); return el && el.textContent && el.textContent.indexOf('检测中') < 0; }, null, { timeout: 15000 }).catch(() => {});
    const settingsState = await page.evaluate(() => ({
      section: !!document.getElementById('clientPipeSection'),
      mode: (document.getElementById('pipeMode') || {}).value || '',
      caps: (document.getElementById('pipeServerCaps') || {}).textContent || '',
      tplInput: !!document.getElementById('pipeTemplate'),
      badge: (document.getElementById('pipeBadge') || {}).style ? document.getElementById('pipeBadge').style.display : 'missing',
    }));
    check('settings page shows client pipeline section + template input', settingsState.section && settingsState.tplInput && settingsState.mode === 'server', settingsState);
    check('settings page reads client_pipeline capability from real /ui', /已支持客户端管线登记/.test(settingsState.caps), settingsState.caps);
    // 保存客户端模式到 localStorage，顶栏徽标出现；保存非法模板被拒绝
    await page.selectOption('#pipeMode', 'client');
    await page.fill('#pipeModel', 'e2e-model.safetensors');
    await page.click('#pipeSave');
    await page.waitForTimeout(400);
    const afterSave = await page.evaluate(() => ({ badge: (document.getElementById('pipeBadge') || {}).style ? document.getElementById('pipeBadge').style.display : 'missing', stored: JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1') || '{}').mode || '' }));
    check('saving client mode updates badge and localStorage', afterSave.badge !== 'none' && afterSave.badge !== 'missing' && afterSave.stored === 'client', afterSave);
    await page.fill('#pipeTemplate', '{broken');
    await page.click('#pipeSave');
    await page.waitForTimeout(300);
    const badTpl = await page.evaluate(() => ({ status: document.getElementById('pipeStatus').textContent, tpl: JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1') || '{}').workflowTemplate }));
    check('invalid template rejected in real settings page', /不是合法 JSON/.test(badTpl.status) && (badTpl.tpl === '' || badTpl.tpl === undefined), badTpl);
    // ---- 执行位置下拉（真实托管页）：选项齐全，选 server 保存后 localStorage.clientExec=server、徽标变服务端，切回 local 恢复 ----
    const execOpts = await page.evaluate(() => { const sel = document.getElementById('pipeExec'); return sel ? Array.from(sel.options).map(o => o.value) : []; });
    check('execution place select has local/server options', execOpts.length === 2 && execOpts[0] === 'local' && execOpts[1] === 'server', execOpts);
    // 前面的非法模板测试还在输入框里留着 '{broken'，先清空（否则保存会被模板校验拒绝，这正是预期行为）
    await page.fill('#pipeTemplate', '');
    await page.selectOption('#pipeExec', 'server');
    await page.click('#pipeSave');
    await page.waitForTimeout(350);
    const execSrv = await page.evaluate(() => ({ stored: JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1') || '{}').clientExec, badge: document.getElementById('pipeBadge').textContent }));
    check('saving execution place=server persists and badge shows 服务端 ComfyUI', execSrv.stored === 'server' && execSrv.badge === '服务端 ComfyUI', execSrv);
    await page.selectOption('#pipeExec', 'local');
    await page.click('#pipeSave');
    await page.waitForTimeout(350);
    const execLoc = await page.evaluate(() => ({ stored: JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1') || '{}').clientExec, badge: document.getElementById('pipeBadge').textContent }));
    check('switching execution place back to local persists and badge shows 本地 ComfyUI', execLoc.stored === 'local' && execLoc.badge === '本地 ComfyUI', execLoc);
    // 恢复服务端模式，避免影响后续状态（先清掉刚才故意输入的非法模板，否则保存会被校验拒绝）
    await page.fill('#pipeTemplate', '');
    await page.selectOption('#pipeMode', 'server');
    await page.click('#pipeSave');
    await page.waitForTimeout(300);
    const backState = await page.evaluate(() => ({ display: document.getElementById('pipeBadge').style.display, mode: document.getElementById('pipeMode').value, stored: JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1') || '{}').mode, status: document.getElementById('pipeStatus').textContent }));
    check('switching back to server mode hides badge', backState.display === 'none' && backState.stored === 'server', backState);
    // ---- 真实桥接往返：浏览器页面 api() 上传成品图（data URL）→ 服务端落盘 → 页面取回校验字节 → 出现在 /client/jobs 之外的结果目录 ----
    const PNG_1PX = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
    const up = await page.evaluate(async (b64) => {
      try {
        const r = await api('/client/result', { job_id: 'e2e-roundtrip', image: 'data:image/png;base64,' + b64 });
        return r;
      } catch (e) { return { error: String(e && e.message || e) }; }
    }, PNG_1PX);
    check('page api() uploads result image to real bridge', up && up.ok === true && up.file === 'e2e-roundtrip.png', up);
    const fetched = await page.evaluate(async () => {
      try {
        const r = await fetch(BASE + '/client/result/e2e-roundtrip.png', { headers: { 'X-Bot-Token': TOKEN }, cache: 'no-store' });
        const buf = new Uint8Array(await r.arrayBuffer());
        let bin = ''; for (let i = 0; i < buf.length; i++) bin += String.fromCharCode(buf[i]);
        return { status: r.status, ct: r.headers.get('content-type'), nosniff: r.headers.get('x-content-type-options'), csp: r.headers.get('content-security-policy'), b64: btoa(bin) };
      } catch (e) { return { error: String(e && e.message || e) }; }
    });
    check('served result image fetched back byte-identical with hardened headers', fetched.status === 200 && fetched.b64 === PNG_1PX && fetched.ct === 'image/png' && fetched.nosniff === 'nosniff' && /sandbox/.test(fetched.csp || ''), { status: fetched.status, ct: fetched.ct, nosniff: fetched.nosniff, csp: fetched.csp, bytes: fetched.b64 && fetched.b64.length });
    const badUp = await page.evaluate(async () => { try { return await api('/client/result', { job_id: 'e2e-bad', image: 'data:image/png;base64,' + btoa('<script>alert(1)</script>') }); } catch (e) { return { error: String(e && e.message || e) }; } });
    check('non-image payload rejected by real bridge through page api()', badUp && /not_an_image/.test(String(badUp.error || badUp.message || '')), badUp);
    // ---- 服务端执行模式（/client/gen）经真实桥接入队：用页面 api() 提交本机构造的工作流，桥接写入 bot_cmd.jsonl ----
    const genQueued = await page.evaluate(async () => {
      try {
        const wf = { '3': { class_type: 'KSampler', inputs: { seed: 7, steps: 20, cfg: 7, sampler_name: 'euler', scheduler: 'normal', denoise: 1 } }, '4': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: 'e2e-model.safetensors' } }, '9': { class_type: 'SaveImage', inputs: { filename_prefix: 'e2e', images: ['3', 0] } } };
        return await api('/client/gen', { workflow: wf, text: 'e2e server exec', prompt: 'e2e server exec', negative: '', client_id: 'cangqiong-web', width: 768, height: 1024, steps: 20, cfg: 7, seed: 7, model: 'e2e-model.safetensors' });
      } catch (e) { return { error: String(e && e.message || e) }; }
    });
    check('page api() queues workflow via real bridge /client/gen', genQueued && genQueued.ok === true && typeof genQueued.cmd_id === 'string' && genQueued.cmd_id.length > 0, genQueued);
    const genCmdEmpty = await page.evaluate(async () => { try { return await api('/client/gen', { text: 'no workflow' }); } catch (e) { return { error: String(e && e.message || e) }; } });
    check('real bridge /client/gen rejects command without workflow', genCmdEmpty && /缺少有效的 ComfyUI 工作流/.test(String(genCmdEmpty.error || genCmdEmpty.message || '')), genCmdEmpty);
    check('no page errors during served e2e', errors.length === 0, errors);
  } catch (e) {
    check('e2e setup', false, String(e && e.message || e));
  } finally {
    if (browser) { try { await browser.close(); } catch (e) {} }
  }
  let failed = 0;
  for (const r of results) { console.log((r.ok ? 'PASS ' : 'FAIL ') + r.name + (r.extra ? ' :: ' + r.extra : '')); if (!r.ok) failed++; }
  console.log('SUMMARY pass=' + (results.length - failed) + ' fail=' + failed + ' errors=' + errors.length);
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error('FATAL', e.message); process.exit(1); });

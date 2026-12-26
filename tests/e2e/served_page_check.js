/* 端到端冒烟：由真实桥接进程（bridge.Handler）托管 /cangqiong 页面，浏览器加载后与同一桥接交互。
   由 tests/e2e/test_served_page.py 启动桥接并设置环境变量 E2E_BASE / E2E_TOKEN 后调用。
   环境变量：PLAYWRIGHT_CORE、CHROMIUM_EXE 同 tests/web/harness.js。 */
'use strict';
const fs = require('fs');

function loadPlaywright() {
  const dirs = [process.env.PLAYWRIGHT_CORE || 'playwright-core', 'playwright'];
  if (!process.env.PLAYWRIGHT_CORE) dirs.push('C:/Users/Administrator/.dsh/profiles/desktop/node_modules/playwright-core');
  for (const d of dirs) { try { const m = require(d); if (m && m.chromium && typeof m.chromium.launch === 'function') return m; } catch (e) {} }
  throw new Error('未找到 playwright-core');
}
function findBrowser() {
  const cands = [process.env.CHROMIUM_EXE,
    'C:/Users/Administrator/AppData/Local/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-win64/chrome-headless-shell.exe',
    'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1234/chrome-win64/chrome.exe',
    '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/google-chrome'].filter(Boolean);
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

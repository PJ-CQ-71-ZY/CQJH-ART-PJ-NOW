const { chromium, findBrowserExecutable } = require('./harness.js');
const fs = require('fs');
const ROOT = process.env.CQ_ROOT;
const OUT = process.env.CQ_SHOTS;
const EXE = findBrowserExecutable();
const PAGE = 'file:///' + process.env.CQ_PREVIEW;
function finish(results, errors) {
  let failed = 0;
  for (const r of results) { console.log((r.ok ? 'PASS ' : 'FAIL ') + r.name + (r.extra ? ' :: ' + r.extra : '')); if (!r.ok) failed++; }
  if (errors.length) { console.log('ERRORS: ' + JSON.stringify(errors)); failed += errors.length; }
  console.log('SUMMARY pass=' + (results.length - results.filter(r => !r.ok).length) + ' fail=' + results.filter(r => !r.ok).length + ' errors=' + errors.length);
  process.exitCode = failed ? 1 : 0;
}
const MANIFEST = { plugins: [
  { name: 'anima', label: 'ANIMA', cases: [
    { display: 3, name: 'ANIMA 基础', intro: '二次元插画基础模型', models: ['anima-base-v1.0.safetensors', 'Deyui.safetensors'] },
    { display: 4, name: 'KREA 2', intro: '写实/电影光', models: ['krea2_turbo.safetensors', 'Krea2_Beautiful.safetensors'] }
  ]},
  { name: 'flux', label: 'FLUX', cases: [ { display: 1, name: 'FLUX.1', intro: '通用高质量', models: ['flux1-dev.safetensors'] } ]}
]};
const USERS = { ok: true, users: [
  { uid: 1001, name: "舟叶", perm: "终梦", banned: 0, created: 1764000000, ip: "10.0.0.1" },
  { uid: 1002, name: "测试用户'\"<x>", perm: "尘间", banned: 0, created: 1764000100, ip: "10.0.0.2" }
]};
const ME = { ok: true, user: { name: "舟叶", perm: "终梦", uid: 1001, avatar: "" } };
const AUDIT = { ok: true, items: [
  { ts: 1764000200, ip: '10.0.0.2', kind: 'image', user: "测试用户'\"<x>", status: 'done' },
  { ts: 1764000300, ip: '10.0.0.3', kind: 'image', user: '舟叶', status: 'queued', cmd_id: "c'\"x", queue_pos: 2 }
], total: 2 };
function mock(url) {
  const u = new URL(url); const p = u.pathname;
  if (p === '/health') return { ok: true };
  if (p === '/auth/me') return ME;
  if (p === '/manifest') return MANIFEST;
  if (p === '/ui') return { llm_translate: true };
  if (p === '/out') return { since: Date.now() / 1000, items: [] };
  if (p === '/progress') return { status: 'idle', pending: 0 };
  if (p === '/policy') return { ok: true, min_version: '' };
  if (p === '/users') return USERS;
  if (p === '/audit') return AUDIT;
  if (p === '/pay/config') return { ok: true, enabled: false };
  if (p === '/prefs') return { ok: true, prefs: {} };
  if (p === '/rankings') return { ok: true, cases: [] };
  if (p === '/rankings/models') return { ok: true, models: [] };
  if (p === '/plaza') return { ok: true, items: [] };
  if (p === '/plaza/traffic') return { ok: true, items: [] };
  if (p === '/reports') return { ok: true, items: [] };
  if (p === '/chat/list') return { ok: true, contacts: [] };
  if (p === '/chat/status') return { ok: true, status: {} };
  if (p === '/friends/requests') return { ok: true, items: [] };
  if (p === '/friends/circle') return { ok: true, items: [] };
  return { ok: true };
}
(async () => {
  const browser = await chromium.launch({ executablePath: EXE, headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => { errors.push('PAGEERROR: ' + e.message); console.log('STACK:', (e.stack || '').split('\n').slice(0, 12).join(' | ')); });
  page.on('console', m => { if (m.type() === 'error' && !/ERR_FAILED/.test(m.text())) errors.push('CONSOLE: ' + m.text().slice(0, 200)); });
  await page.route('**/*', route => { const u = route.request().url(); if (u.startsWith('file://')) return route.continue(); if (u.startsWith('http://127.0.0.1:1211') || u.startsWith('https://longjiang.cqjh-art-lj.top')) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mock(u)) }); return route.abort(); });
  await ctx.addInitScript(() => { try { localStorage.setItem('authToken', 'test-token'); } catch (e) {} });
  await page.goto(PAGE, { waitUntil: 'load' });
  await page.waitForTimeout(1200);
  await page.click('#startBtn');
  await page.waitForTimeout(2600);
  const results = [];
  const check = (name, cond, extra) => { results.push({ name, ok: !!cond, extra: extra !== undefined ? JSON.stringify(extra).slice(0, 240) : '' }); };
  const visiblePane = () => page.evaluate(() => Array.from(document.querySelectorAll('#viewWrap > *, body > .page, body > .media-page')).filter(el => { const cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden'; }).map(el => el.id));
  // ---- tabs ----
  for (const k of ['i2i','video','music','settings','t2i']) {
    await page.click('.tabs .tab[data-tab="' + k + '"]');
    await page.waitForTimeout(650);
    const st = await page.evaluate((k) => ({ active: document.querySelector('.tabs .tab.active') && document.querySelector('.tabs .tab.active').dataset.tab, shown: Array.from(document.querySelectorAll('#mainLayout,#settingsPane,#videoPane,#musicPane')).filter(el => getComputedStyle(el).display !== 'none').map(el => el.id), i2i: getComputedStyle(document.getElementById('i2iBox')).display, bodyCls: document.body.className }), k);
    check('tab ' + k, st.active === k && st.shown.length === 1, st);
  }
  // ---- admin dropdown ----
  await page.click('#navMoreBtn');
  await page.waitForTimeout(200);
  const menuOpen = await page.evaluate(() => ({ open: document.getElementById('navMore').classList.contains('open'), expanded: document.getElementById('navMoreBtn').getAttribute('aria-expanded'), items: Array.from(document.querySelectorAll('.nav-more-item')).map(x => ({ id: x.id, hidden: x.hidden })) }));
  check('navMore opens', menuOpen.open && menuOpen.expanded === 'true', menuOpen);
  await page.screenshot({ path: OUT + '/new_menu.png' });
  await page.keyboard.press('Escape'); await page.waitForTimeout(150);
  for (const k of ['plaza','plan','terminal','review','traffic','audit','users']) {
    await page.click('#navMoreBtn'); await page.waitForTimeout(200);
    await page.click('.nav-more-item[data-tab="' + k + '"]');
    await page.waitForTimeout(700);
    const st = await page.evaluate((k) => ({ pane: (window.PANE_IDS || []).find(id => { const el = document.getElementById(id); return el && getComputedStyle(el).display !== 'none'; }), active: (document.querySelector('.tab.active, .nav-more-item.active') || {}).dataset ? document.querySelector('.tab.active, .nav-more-item.active').dataset.tab : null, menuOpen: document.getElementById('navMore').classList.contains('open') }), k);
    check('admin ' + k, st.active === k && st.menuOpen === false, st);
    if (k === 'audit' || k === 'users') await page.screenshot({ path: OUT + '/new_' + k + '.png' });
  }
  // ---- XSS: rendered onclick attributes must be absent; data-action attributes must carry raw names ----
  const inject = await page.evaluate(() => {
    const rows = document.querySelectorAll('#auditBody tr');
    const users = document.querySelectorAll('#usersBody tr');
    const attrs = [];
    rows.forEach(r => r.querySelectorAll('button,input,select').forEach(el => { Array.from(el.attributes).forEach(a => { if (/^on/i.test(a.name)) attrs.push(a.name); }); }));
    users.forEach(r => r.querySelectorAll('button,input,select').forEach(el => { Array.from(el.attributes).forEach(a => { if (/^on/i.test(a.name)) attrs.push(a.name); }); }));
    return { inlineHandlers: attrs, auditButtons: rows.length ? rows[1].querySelectorAll('button').length : 0, auditAction: rows.length ? rows[1].querySelector('button').getAttribute('data-action') : null, userNames: Array.from(users).map(r => r.cells[1] && r.cells[1].textContent) };
  });
  check('no inline handlers in admin tables', inject.inlineHandlers.length === 0, inject);
  check('malicious username rendered as text', inject.userNames && inject.userNames.some(n => n === "测试用户'\"<x>"), inject.userNames);
  // ---- click action via delegation: audit page 删除 uses data-action; just ensure handler registered ----
  const handlers = await page.evaluate(() => Object.keys(window.CQActions.handlers).sort());
  check('action registry populated', handlers.length >= 40, handlers.length);
  // ---- theme switch ----
  await page.click('.tabs .tab[data-tab="settings"]'); await page.waitForTimeout(500);
  await page.selectOption('#themeSel', 'lihua'); await page.waitForTimeout(500);
  await page.screenshot({ path: OUT + '/new_settings_lihua.png' });
  const themeInfo = await page.evaluate(() => ({ theme: document.documentElement.getAttribute('data-theme'), panelBg: getComputedStyle(document.querySelector('#settingsPane')).backgroundColor, txt: getComputedStyle(document.body).color }));
  check('theme lihua applied', themeInfo.theme === 'lihua', themeInfo);
  await page.selectOption('#themeSel', 'default'); await page.waitForTimeout(300);
  // ---- narrow viewport ----
  await page.setViewportSize({ width: 420, height: 860 });
  await page.click('.tabs .tab[data-tab="t2i"]'); await page.waitForTimeout(700);
  await page.screenshot({ path: OUT + '/new_mobile.png' });
  const mob = await page.evaluate(() => ({ overflowX: document.documentElement.scrollWidth - window.innerWidth, genW: document.getElementById('genBtn').getBoundingClientRect().width, ctlCols: getComputedStyle(document.getElementById('controls')).gridTemplateColumns }));
  check('mobile no horizontal overflow', mob.overflowX <= 2, mob);
  await browser.close();
  finish(results, errors);
})().catch(e => { console.error('FATAL', e); process.exit(1); });

const { chromium, findBrowserExecutable } = require('./harness.js');
const ROOT = process.env.CQ_ROOT;
const EXE = findBrowserExecutable();
const PAGE = 'file:///' + process.env.CQ_PREVIEW;
const PAGE_RAW = 'file:///' + process.env.CQ_PREVIEW_RAW;
function finish(out, errors) {
  let failed = 0;
  for (const line of out) { console.log(line); if (line.startsWith('FAIL')) failed++; }
  if (errors.length) { console.log('ERRORS: ' + JSON.stringify(errors)); failed += errors.length; }
  console.log('SUMMARY pass=' + out.filter(l => l.startsWith('PASS')).length + ' fail=' + out.filter(l => l.startsWith('FAIL')).length + ' errors=' + errors.length);
  process.exitCode = failed ? 1 : 0;
}
const MANIFEST = { plugins: [{ name: 'anima', label: 'ANIMA', cases: [{ display: 3, name: 'ANIMA 基础', intro: '二次元插画基础模型', models: ['anima-base-v1.0.safetensors', 'Deyui.safetensors'] }] }] };
const ME = { ok: true, user: { name: "舟叶", perm: "终梦", uid: 1001, avatar: "" } };
function mock(url) {
  const u = new URL(url); const p = u.pathname;
  if (p === '/health') return { ok: true };
  if (p === '/auth/me') return ME;
  if (p === '/manifest') return MANIFEST;
  if (p === '/ui') return { llm_translate: true };
  if (p === '/out') return { since: Date.now() / 1000, items: [] };
  if (p === '/progress') return { status: 'idle', pending: 0 };
  if (p === '/policy') return { ok: true, min_version: '' };
  if (p === '/users') return { ok: true, users: [] };
  if (p === '/audit') return { ok: true, items: [], total: 0 };
  if (p === '/pay/config') return { ok: true, enabled: false };
  if (p === '/prefs') return { ok: true, prefs: {} };
  if (p === '/rankings') return { ok: true, cases: [] };
  if (p === '/rankings/models') return { ok: true, models: [] };
  if (p === '/plaza') return { ok: true, items: [] };
  if (p === '/plaza/traffic') return { ok: true, items: [] };
  if (p === '/chat/list') return { ok: true, contacts: [] };
  if (p === '/chat/status') return { ok: true, status: {} };
  if (p === '/friends/requests') return { ok: true, items: [] };
  if (p === '/friends/circle') return { ok: true, items: [] };
  if (p === '/reports') return { ok: true, items: [] };
  return { ok: true };
}
(async () => {
  const browser = await chromium.launch({ executablePath: EXE, headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push('PAGEERROR: ' + e.message));
  page.on('console', m => { if (m.type() === 'error' && !/ERR_FAILED/.test(m.text())) errors.push('CONSOLE: ' + m.text().slice(0, 200)); });
  await page.route('**/*', route => { const u = route.request().url(); if (u.startsWith('file://')) return route.continue(); if (u.startsWith('http://127.0.0.1:1211') || u.startsWith('https://longjiang.cqjh-art-lj.top')) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mock(u)) }); return route.abort(); });
  const out = [];
  const check = (name, cond, extra) => { out.push((cond ? 'PASS ' : 'FAIL ') + name + (extra !== undefined ? ' :: ' + JSON.stringify(extra) : '')); };
  // ============ Test 1: no token, local bridge down, remote cached -> must probe and choose remote ============
  {
    const ctx1 = await browser.newContext({ viewport: { width: 1200, height: 800 } });
    const p1 = await ctx1.newPage();
    let localCalls = 0;
    await p1.route('**/*', route => { const u = route.request().url(); if (u.startsWith('file://')) return route.continue(); if (u.startsWith('http://127.0.0.1:1211')) { localCalls++; return route.abort(); } if (u.startsWith('https://longjiang.cqjh-art-lj.top')) return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"plugins":[],"items":[]}' }); return route.abort(); });
    await ctx1.addInitScript(() => { try { localStorage.setItem('backendChoice', 'remote'); localStorage.removeItem('authToken'); } catch (e) {} });
    await p1.goto(PAGE, { waitUntil: 'load' });
    await p1.waitForTimeout(1500);
    const r = await p1.evaluate(() => ({ base: BASE, choice: localStorage.getItem('backendChoice') }));
    check('backend: cached remote, local down -> remote', r.base === 'https://longjiang.cqjh-art-lj.top' && r.choice === 'remote', r);
    await ctx1.close();
  }
  // ============ Test 2: cached remote but local bridge is up -> must switch to local (no sticky cache) ============
  {
    const ctx2 = await browser.newContext({ viewport: { width: 1200, height: 800 } });
    const p2 = await ctx2.newPage();
    let localHealth = 0, remoteCalls = 0;
    await p2.route('**/*', route => { const u = route.request().url(); if (u.startsWith('file://')) return route.continue(); if (u.startsWith('http://127.0.0.1:1211')) { if (u.includes('/health')) localHealth++; return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mock(u)) }); } if (u.startsWith('https://longjiang.cqjh-art-lj.top')) { remoteCalls++; return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' }); } return route.abort(); });
    await ctx2.addInitScript(() => { try { localStorage.setItem('backendChoice', 'remote'); localStorage.removeItem('authToken'); } catch (e) {} });
    await p2.goto(PAGE, { waitUntil: 'load' });
    await p2.waitForTimeout(1800);
    const r = await p2.evaluate(() => ({ base: BASE, choice: localStorage.getItem('backendChoice') }));
    check('backend: cached remote, local up -> local (sticky cache fixed)', r.base === 'http://127.0.0.1:1211' && r.choice === 'local' && localHealth >= 1, { r, localHealth, remoteCalls });
    await ctx2.close();
  }
  // ============ Test 3: no third-party IP requests on boot / generate / login ============
  {
    const ctx3 = await browser.newContext({ viewport: { width: 1200, height: 800 } });
    const p3 = await ctx3.newPage();
    const thirdParty = [];
    await p3.route('**/*', route => { const u = route.request().url(); if (u.startsWith('file://')) return route.continue(); if (u.startsWith('http://127.0.0.1:1211')) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mock(u)) }); if (/ipify|ipapi|ipinfo|ifconfig|icanhazip/.test(u)) thirdParty.push(u); return route.abort(); });
    await ctx3.addInitScript(() => { try { localStorage.removeItem('authToken'); } catch (e) {} });
    await p3.goto(PAGE, { waitUntil: 'load' });
    await p3.waitForTimeout(1500);
    const src = await p3.evaluate(() => fetchPublicIP.toString());
    check('no third-party IP lookup at boot', thirdParty.length === 0, thirdParty);
    check('fetchPublicIP no longer calls ipify/ipapi', !/ipify|ipapi/.test(src), src.slice(0, 80));
    const genCalls = await p3.evaluate(() => { try { generate(); } catch (e) {} return 1; });
    await p3.waitForTimeout(500);
    check('no third-party IP lookup on generate', thirdParty.length === 0, thirdParty);
    await ctx3.close();
  }
  // ============ Test 4: action delegation & alert replacement ============
  {
    const ctx4 = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
    const p4 = await ctx4.newPage();
    let alerts = 0;
    await p4.route('**/*', route => { const u = route.request().url(); if (u.startsWith('file://')) return route.continue(); if (u.startsWith('http://127.0.0.1:1211') || u.startsWith('https://longjiang.cqjh-art-lj.top')) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mock(u)) }); return route.abort(); });
    await ctx4.addInitScript(() => { try { localStorage.setItem('authToken', 'test-token'); } catch (e) {} });
    p4.on('dialog', async d => { alerts++; await d.dismiss(); });
    await p4.goto(PAGE, { waitUntil: 'load' });
    await p4.waitForTimeout(1200);
    await p4.click('#startBtn'); await p4.waitForTimeout(2400);
    // trigger cqAlert via data-action (i2i replicate without image) -> toast not dialog
    await p4.click('.tabs .tab[data-tab="i2i"]'); await p4.waitForTimeout(600);
    await p4.click('#i2iReplicateTop'); await p4.waitForTimeout(400);
    const toastText = await p4.evaluate(() => Array.from(document.querySelectorAll('#toastWrap .toast')).map(t => t.textContent));
    check('cqAlert shows toast instead of blocking alert', alerts === 0 && toastText.length > 0, { alerts, toastText });
    // delegated action: click i2iReplicateTop triggered i2iReplicate (data-action) -> toast proves handler ran
    // keyboard navigation on tablist
    await p4.focus('.tabs .tab[data-tab="i2i"]');
    await p4.keyboard.press('ArrowRight'); await p4.waitForTimeout(700);
    const activeAfterKey = await p4.evaluate(() => document.querySelector('.tabs .tab.active').dataset.tab);
    check('keyboard ArrowRight moves tab', activeAfterKey === 'video', activeAfterKey);
    // reduced motion
    await p4.emulateMedia({ reducedMotion: 'reduce' });
    const rm = await p4.evaluate(() => _prefersReducedMotion());
    check('prefers-reduced-motion detected', rm === true, rm);
    // theme variables: no !important in built css
    const cssInfo = await p4.evaluate(() => ({ imp: Array.from(document.querySelectorAll('style')).map(s => (s.textContent.match(/!important/g) || []).length).reduce((a, b) => a + b, 0), sheets: document.styleSheets.length }));
    check('zero !important in built styles', cssInfo.imp === 0, cssInfo);
    await ctx4.close();
  }
  // ============ Test 5: token read from URL hash when placeholder is not substituted ============
  {
    const ctx5 = await browser.newContext({ viewport: { width: 1200, height: 800 } });
    const p5 = await ctx5.newPage();
    const sent = [];
    await p5.route('**/*', route => { const u = route.request().url(); if (u.startsWith('file://')) return route.continue(); if (u.startsWith('http://127.0.0.1:1211')) { sent.push({ url: u.replace('http://127.0.0.1:1211', ''), tok: route.request().headers()['x-bot-token'] }); return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(mock(u)) }); } return route.abort(); });
    await ctx5.addInitScript(() => { try { localStorage.removeItem('authToken'); } catch (e) {} });
    await p5.goto(PAGE_RAW + '#token=abc%2B123%2Fxyz', { waitUntil: 'load' });
    await p5.waitForTimeout(1500);
    const r = await p5.evaluate(() => ({ token: TOKEN }));
    check('token read from URL hash', r.token === 'abc+123/xyz', r);
    const m = sent.find(x => x.url === '/manifest');
    check('manifest request carries token header', !!m && m.tok === 'abc+123/xyz', m);
    await ctx5.close();
  }
  // ============ Test 6: no login fallback duplicates / boot errors ============
  await browser.close();
  finish(out, errors);
})().catch(e => { console.error('FATAL', e); process.exit(1); });

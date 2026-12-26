const { chromium, findBrowserExecutable } = require('./harness.js');
const fs = require('fs');
const ROOT = process.env.CQ_ROOT;
const EXE = findBrowserExecutable();
const PAGE = 'file:///' + process.env.CQ_PREVIEW;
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
  let posted = null, uploadName = null, uploadedContentType = null, submitted = null;
  await page.route('**/*', async route => {
    const req = route.request(); const u = req.url();
    if (u.startsWith('file://')) return route.continue();
    if (u.startsWith('http://127.0.0.1:8188')) {
      const p = new URL(u).pathname;
      if (p === '/system_stats') return route.fulfill({ status: 200, contentType: 'application/json', body: '{"system":{"comfyui_version":"0.3.test"}}' });
      if (p === '/upload/image') { uploadName = 'cangqiong_ref_123.png'; uploadedContentType = req.headers()['content-type'] || ''; return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ name: uploadName, subfolder: '', type: 'input' }) }); }
      if (p === '/prompt') { posted = JSON.parse(req.postData()); return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ prompt_id: 'p2' }) }); }
      if (p === '/history/p2') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ p2: { status: { status_str: 'success' }, outputs: { '9': { images: [{ filename: 'i2i_out.png', subfolder: '', type: 'output' }] } } } }) });
      if (p === '/view') return route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from(PNG_1PX, 'base64') });
      return route.fulfill({ status: 404, body: 'no' });
    }
    if (u.startsWith('http://127.0.0.1:1211') || u.startsWith('https://longjiang.cqjh-art-lj.top')) {
      const p = new URL(u).pathname;
      if (p === '/client/submit') { submitted = JSON.parse(req.postData()); return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"id":"cl-x"}' }); }
      if (p === '/client/result') return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"file":"p2.png"}' });
      const m = { '/health': { ok: true }, '/auth/me': ME, '/manifest': MANIFEST, '/ui': { llm_translate: true }, '/out': { since: 1, items: [] }, '/progress': { status: 'idle', pending: 0 }, '/policy': { ok: true, min_version: '' }, '/prefs': { ok: true, prefs: {} }, '/pay/config': { ok: true, enabled: false }, '/users': { ok: true, users: [] }, '/audit': { ok: true, items: [], total: 0 }, '/chat/list': { ok: true, contacts: [] }, '/chat/status': { ok: true, status: {} }, '/friends/requests': { ok: true, items: [] }, '/friends/circle': { ok: true, items: [] }, '/reports': { ok: true, items: [] } }[p] || { ok: true };
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(m) });
    }
    return route.abort();
  });
  await ctx.addInitScript(() => { try { localStorage.setItem('authToken', 'test-token'); localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify({ mode: 'client', comfyUrl: 'http://127.0.0.1:8188', model: 'dream.safetensors', sampler: 'euler', steps: 20, cfg: 7, width: 768, height: 1024, uploadResult: true })); } catch (e) {} });
  await page.goto(PAGE, { waitUntil: 'load' });
  await page.waitForTimeout(1200);
  await page.click('#startBtn'); await page.waitForTimeout(2400);
  const out = [];
  const check = (name, cond, extra) => out.push((cond ? 'PASS ' : 'FAIL ') + name + (extra !== undefined ? ' :: ' + JSON.stringify(extra).slice(0, 240) : ''));
  await page.click('.tabs .tab[data-tab="i2i"]'); await page.waitForTimeout(700);
  // provide reference image through the hidden file input (real change event)
  const pngBuf = Buffer.from(PNG_1PX, 'base64');
  await page.setInputFiles('#fileInput', { name: 'ref.png', mimeType: 'image/png', buffer: pngBuf });
  await page.waitForTimeout(900);
  const loaded = await page.evaluate(() => ({ hasImg: !!i2iImage, preview: getComputedStyle(document.getElementById('i2iPreview')).display, name: document.getElementById('i2iName').textContent }));
  check('reference image loaded in i2i tab', loaded.hasImg && loaded.preview === 'flex', loaded);
  await page.fill('#pos', 'make it oil painting');
  await page.click('#genBtn');
  await page.waitForTimeout(5000);
  check('reference uploaded to local ComfyUI /upload/image (multipart)', !!uploadName && /multipart\/form-data/.test(uploadedContentType), uploadedContentType);
  const wf = posted && posted.prompt;
  check('i2i workflow includes LoadImage + ImageScale + VAEEncode + denoise', !!wf && wf['10'].class_type === 'LoadImage' && wf['10'].inputs.image === uploadName && wf['12'].class_type === 'ImageScale' && wf['11'].class_type === 'VAEEncode' && wf['3'].inputs.latent_image[0] === '11' && wf['3'].inputs.denoise > 0 && wf['3'].inputs.denoise < 1, wf && { load: wf['10'].inputs, denoise: wf['3'].inputs.denoise, latent: wf['3'].inputs.latent_image });
  check('i2i workflow snapshot registered on server', !!submitted && submitted.workflow && submitted.workflow['10'] && submitted.workflow['10'].class_type === 'LoadImage', submitted && Object.keys(submitted.workflow || {}));
  const stage = await page.evaluate(() => ({ img: !!document.querySelector('#stage img'), meta: document.getElementById('meta').textContent }));
  check('i2i result shown in preview', stage.img, stage);
  await browser.close();
  finish(out, errors);
})().catch(e => { console.error('FATAL', e); process.exit(1); });

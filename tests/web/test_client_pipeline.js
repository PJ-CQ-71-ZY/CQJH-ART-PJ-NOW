const { chromium, findBrowserExecutable } = require('./harness.js');
const fs = require('fs');
const ROOT = process.env.CQ_ROOT;
const OUT = process.env.CQ_SHOTS;
const EXE = findBrowserExecutable();
const PAGE = 'file:///' + process.env.CQ_PREVIEW;
const MANIFEST = { plugins: [{ name: 'anima', label: 'ANIMA', cases: [{ display: 3, name: 'ANIMA 基础', intro: 'x', models: ['a.safetensors'] }] }] };
const ME = { ok: true, user: { name: '舟叶', perm: '终梦', uid: 1001, avatar: '' } };
const PNG_1PX = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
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
  page.on('console', m => { if (m.type() === 'error' && !/ERR_FAILED|Failed to load resource/.test(m.text())) errors.push('CONSOLE: ' + m.text().slice(0, 200)); });
  const calls = [];
  let comfyPromptPosted = null, clientSubmitted = null, clientResult = null, serverGenCalled = false;
  await page.route('**/*', async route => {
    const req = route.request(); const u = req.url();
    if (u.startsWith('file://')) return route.continue();
    if (u.startsWith('http://127.0.0.1:8188')) {
      const p = new URL(u).pathname;
      calls.push('COMFY ' + req.method() + ' ' + p);
      if (p === '/system_stats') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ system: { comfyui_version: '0.3.test', os: 'nt' } }) });
      if (p === '/object_info/CheckpointLoaderSimple') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ CheckpointLoaderSimple: { input: { required: { ckpt_name: [['dream.safetensors', 'other.safetensors']] } } } }) });
      if (p === '/prompt') { global.__promptCount = (global.__promptCount || 0) + 1; comfyPromptPosted = JSON.parse(req.postData()); return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ prompt_id: 'p1' }) }); }
      if (p === '/upload/image') { global.__uploadCount = (global.__uploadCount || 0) + 1; return route.fulfill({ status: 200, contentType: 'application/json', body: '{"name":"cangqiong_ref_1.png","subfolder":"","type":"input"}' }); }
      if (p === '/interrupt') { global.__interrupted = (global.__interrupted || 0) + 1; return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }); }
      if (p === '/queue') { global.__queueCleared = JSON.parse(req.postData() || '{}'); return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }); }
      if (p === '/history/p1') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ p1: { status: { status_str: 'success' }, outputs: { '9': { images: [{ filename: 'cangqiong_client_00001_.png', subfolder: '', type: 'output' }] } } } }) });
      if (p === '/view') return route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from(PNG_1PX, 'base64') });
      return route.fulfill({ status: 404, body: 'no' });
    }
    if (u.startsWith('http://127.0.0.1:1211') || u.startsWith('https://longjiang.cqjh-art-lj.top')) {
      const p = new URL(u).pathname;
      if (p === '/gen') { serverGenCalled = true; return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"cmd_id":"x"}' }); }
      if (p === '/client/gen') { global.__clientGenCount = (global.__clientGenCount || 0) + 1; global.__clientGenPosted = JSON.parse(req.postData() || '{}'); return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"cmd_id":"cl-test123"}' }); }
      if (p === '/client/submit') { global.__submitCount = (global.__submitCount || 0) + 1; clientSubmitted = JSON.parse(req.postData()); return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"id":"cl-test","status":"client_done"}' }); }
      if (p === '/client/result') { global.__resultCount = (global.__resultCount || 0) + 1; clientResult = JSON.parse(req.postData()); return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"file":"p1.png"}' }); }
      if (p === '/out') global.__outCount = (global.__outCount || 0) + 1;
      if (p === '/out' && global.__fakeDone) { const fd = global.__fakeDone; global.__fakeDone = null; return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ since: Date.now() / 1000, items: [{ kind: 'gen_done', cmd_id: fd.cmd, images: [fd.file], text: 'server exec done' }] }) }); }
      const m = { '/health': { ok: true }, '/auth/me': ME, '/manifest': MANIFEST, '/ui': { llm_translate: true, client_pipeline: true }, '/out': { since: 1, items: [] }, '/progress': { status: 'idle', pending: 0 }, '/policy': { ok: true, min_version: '' }, '/prefs': { ok: true, prefs: {} }, '/pay/config': { ok: true, enabled: false }, '/users': { ok: true, users: [] }, '/audit': { ok: true, items: [], total: 0 }, '/chat/list': { ok: true, contacts: [] }, '/chat/status': { ok: true, status: {} }, '/friends/requests': { ok: true, items: [] }, '/friends/circle': { ok: true, items: [] }, '/reports': { ok: true, items: [] } }[p] || { ok: true };
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(m) });
    }
    return route.abort();
  });
  await ctx.addInitScript(() => { try { localStorage.setItem('authToken', 'test-token'); } catch (e) {} });
  await page.goto(PAGE, { waitUntil: 'load' });
  await page.waitForTimeout(1200);
  await page.click('#startBtn'); await page.waitForTimeout(2400);
  const out = [];
  const check = (name, cond, extra) => out.push((cond ? 'PASS ' : 'FAIL ') + name + (extra !== undefined ? ' :: ' + JSON.stringify(extra).slice(0, 260) : ''));
  // open settings
  await page.click('.tabs .tab[data-tab="settings"]'); await page.waitForTimeout(500);
  const hasSection = await page.evaluate(() => !!document.getElementById('clientPipeSection'));
  check('pipeline settings section present', hasSection);
  await page.selectOption('#pipeMode', 'client');
  await page.fill('#pipeComfyUrl', 'http://127.0.0.1:8188');
  await page.fill('#pipeModel', 'dream.safetensors');
  await page.fill('#pipeSampler', 'euler');
  await page.fill('#pipeSteps', '20'); await page.fill('#pipeCfg', '7');
  await page.fill('#pipeTimeout', '120');
  await page.click('#pipeSave'); await page.waitForTimeout(300);
  const ls = await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')));
  check('config saved to localStorage only (incl. timeout)', ls && ls.mode === 'client' && ls.model === 'dream.safetensors' && ls.comfyUrl === 'http://127.0.0.1:8188' && ls.timeoutSec === 120, { mode: ls && ls.mode, model: ls && ls.model, timeoutSec: ls && ls.timeoutSec });
  await page.click('#pipeTest'); await page.waitForTimeout(600);
  const statusTxt = await page.textContent('#pipeStatus');
  check('ComfyUI connection test', /已连接/.test(statusTxt), statusTxt);
  await page.click('#pipeListModels'); await page.waitForTimeout(500);
  check('model list read from local ComfyUI', (await page.inputValue('#pipeModel')) === 'dream.safetensors', await page.textContent('#pipeStatus'));
  await page.screenshot({ path: OUT + '/new_pipeline_settings.png' });
  // go back to t2i and generate
  await page.click('.tabs .tab[data-tab="t2i"]'); await page.waitForTimeout(600);
  await page.fill('#pos', 'a cute cat, 测试提示词');
  await page.fill('#neg', 'lowres');
  await page.click('#genBtn');
  await page.waitForTimeout(4500);
  await page.evaluate((p) => { window.__posted = p; }, comfyPromptPosted && comfyPromptPosted.prompt);
  check('workflow posted to local ComfyUI /prompt', !!comfyPromptPosted && !!comfyPromptPosted.prompt, comfyPromptPosted && Object.keys(comfyPromptPosted.prompt));
  const wf = comfyPromptPosted && comfyPromptPosted.prompt;
  check('workflow has CheckpointLoaderSimple + KSampler + SaveImage', wf && wf['4'].class_type === 'CheckpointLoaderSimple' && wf['3'].class_type === 'KSampler' && wf['9'].class_type === 'SaveImage', wf && { ckpt: wf['4'].inputs.ckpt_name, pos: wf['6'].inputs.text, neg: wf['7'].inputs.text, seed: wf['3'].inputs.seed });
  check('server /gen not called in client mode', serverGenCalled === false);
  check('workflow snapshot submitted to server', !!clientSubmitted && clientSubmitted.workflow && clientSubmitted.workflow['3'].class_type === 'KSampler' && clientSubmitted.model === 'dream.safetensors' && clientSubmitted.source === undefined, clientSubmitted && { model: clientSubmitted.model, prompt: clientSubmitted.prompt, comfy_url: clientSubmitted.comfy_url });
  check('result image uploaded to server registry', !!clientResult && /^data:image\/png;base64,/.test(clientResult.image) && clientResult.job_id === 'p1', clientResult && { job: clientResult.job_id, len: clientResult.image.length });
  const sizes = await page.evaluate(() => { const wf = (window.__posted || {}); return wf; });
  check('workflow size uses UI width/height inputs (768x1024)', wf && wf['5'] && wf['5'].inputs.width === 768 && wf['5'].inputs.height === 1024, wf && wf['5'] && wf['5'].inputs);
  const gal = await page.evaluate(() => { const g = document.getElementById('gallery'); const im = g && g.querySelector('img[data-client-src]'); return { count: g ? g.querySelectorAll('img').length : 0, src: im ? im.src.slice(0, 22) : '', title: im ? im.title : '' }; });
  check('local result thumbnail added to gallery from data URL', gal.count >= 1 && gal.src.indexOf('data:image/png;base64,') === 0 && /本地 ComfyUI/.test(gal.title), gal);
  const stage = await page.evaluate(() => ({ img: !!document.querySelector('#stage img'), meta: document.getElementById('meta').textContent }));
  check('result image shown in preview stage', stage.img, stage);
  // 日志面板由 buildRail('log') 在进入日志步骤时渲染；这里检查内存中的日志记录（logLine 写入 S.logs）
  const logs = await page.evaluate(() => (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : '').slice(0, 600));
  check('client pipeline log lines present', /客户端管线|本地 ComfyUI/.test(logs), logs);
  // ---- emergency stop in client mode -> local ComfyUI /interrupt + /queue {clear:true}, server /stop not called ----
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  let serverStopCalled = false;
  await page.route('**/stop', async route => { serverStopCalled = true; return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' }); });
  await page.evaluate(() => { window.confirm = () => true; });
  await page.click('#stopBtn');
  await page.waitForTimeout(900);
  const stopLogs = await page.evaluate(() => (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''));
  check('emergency stop in client mode interrupts local ComfyUI (not server)', global.__interrupted >= 1 && global.__queueCleared && global.__queueCleared.clear === true && serverStopCalled === false, { interrupted: global.__interrupted, queue: global.__queueCleared, serverStopCalled });
  check('emergency stop logs local interrupt', /本地 ComfyUI 发送中断/.test(stopLogs), stopLogs.slice(-80));
  // ---- settings UI exposes workflow template textarea: invalid JSON rejected, valid template saved to localStorage ----
  await page.click('.tabs .tab[data-tab="settings"]'); await page.waitForTimeout(500);
  check('settings UI has workflow template textarea', await page.locator('#pipeTemplate').count() === 1, await page.locator('#pipeTemplate').count());
  await page.fill('#pipeTemplate', '{not json'); await page.click('#pipeSave'); await page.waitForTimeout(300);
  const tplErr = await page.evaluate(() => ({ status: document.getElementById('pipeStatus').textContent, stored: JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).workflowTemplate }));
  check('invalid template rejected in settings UI (not saved)', /不是合法 JSON/.test(tplErr.status) && tplErr.stored === '', tplErr);
  const goodTpl = JSON.stringify({ '4': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: '__MODEL__' } }, '9': { class_type: 'SaveImage', inputs: { filename_prefix: 'ui_tpl', images: ['4', 0] } } });
  await page.fill('#pipeTemplate', goodTpl); await page.click('#pipeSave'); await page.waitForTimeout(300);
  const tplOk = await page.evaluate(() => { const c = JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')); return { status: document.getElementById('pipeStatus').textContent, stored: c.workflowTemplate === JSON.stringify({ '4': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: '__MODEL__' } }, '9': { class_type: 'SaveImage', inputs: { filename_prefix: 'ui_tpl', images: ['4', 0] } } }) }; });
  check('valid template saved from settings UI to localStorage', tplOk.stored === true && /已保存到本机/.test(tplOk.status), tplOk);
  await page.fill('#pipeTemplate', ''); await page.click('#pipeSave'); await page.waitForTimeout(300);
  check('clearing template falls back to built-in workflow', await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).workflowTemplate) === '', await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).workflowTemplate));
  // ---- config normalization: out-of-range / malicious localStorage values are clamped and sanitized on load ----
  const norm = await page.evaluate(() => {
    const P = window.CQClientPipeline;
    const savedRaw = localStorage.getItem(P.LS_KEY);
    try {
      localStorage.setItem(P.LS_KEY, JSON.stringify({ mode: 'evil', comfyUrl: 'javascript:alert(1)', steps: 99999, cfg: -50, width: 3, height: 999999, timeoutSec: 1, uploadResult: 'yes', model: 123, sampler: null, workflowTemplate: { bad: 1 } }));
      const c = P.load();
      return c;
    } finally { if (savedRaw !== null) localStorage.setItem(P.LS_KEY, savedRaw); }
  });
  check('config load normalizes mode/url/numbers', norm.mode === 'server' && norm.comfyUrl === 'http://127.0.0.1:8188' && norm.steps === 200 && norm.cfg === 0 && norm.width === 64 && norm.height === 8192 && norm.timeoutSec === 10, { mode: norm.mode, url: norm.comfyUrl, steps: norm.steps, cfg: norm.cfg, width: norm.width, height: norm.height, timeout: norm.timeoutSec });
  check('config load coerces types: uploadResult boolean, model string, sampler default, template string', norm.uploadResult === true && norm.model === '123' && norm.sampler === 'euler' && norm.workflowTemplate === '', { uploadResult: norm.uploadResult, model: norm.model, sampler: norm.sampler, template: norm.workflowTemplate });
  const norm2 = await page.evaluate(() => { const P = window.CQClientPipeline; const savedRaw = localStorage.getItem(P.LS_KEY); try { const c = P.save({ mode: 'client', comfyUrl: 'https://comfy.example.com/', steps: 0, cfg: 'abc', timeoutSec: 99999 }); return { steps: c.steps, cfg: c.cfg, timeout: c.timeoutSec, url: c.comfyUrl, stored: JSON.parse(localStorage.getItem(P.LS_KEY)).steps }; } finally { if (savedRaw !== null) localStorage.setItem(P.LS_KEY, savedRaw); } });
  check('config save clamps values before writing localStorage', norm2.steps === 1 && norm2.cfg === 7 && norm2.timeout === 3600 && norm2.url === 'https://comfy.example.com/' && norm2.stored === 1, norm2);
  // ---- mode badge in topbar reflects client pipeline state ----
  const badge1 = await page.evaluate(() => { const b = document.getElementById('pipeBadge'); return b ? { display: b.style.display, text: b.textContent } : null; });
  check('topbar shows local ComfyUI badge in client mode', badge1 && badge1.display !== 'none' && badge1.text === '本地 ComfyUI', badge1);
  await page.click('.tabs .tab[data-tab="settings"]'); await page.waitForTimeout(500);
  await page.selectOption('#pipeMode', 'server'); await page.click('#pipeSave'); await page.waitForTimeout(300);
  const badge2 = await page.evaluate(() => { const b = document.getElementById('pipeBadge'); return b ? b.style.display : 'missing'; });
  check('badge hides when pipeline is server', badge2 === 'none', badge2);
  await page.selectOption('#pipeMode', 'client'); await page.click('#pipeSave'); await page.waitForTimeout(300);
  // ---- pure-local mode (uploadResult=false): no /client/result and no /client/submit ----
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.evaluate(() => { var c = JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')); c.uploadResult = false; c.timeoutSec = 300; localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify(c)); });
  clientResult = null; clientSubmitted = null;
  await page.fill('#pos', 'pure local test');
  await page.click('#genBtn');
  await page.waitForTimeout(4000);
  const pureState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), img: !!document.querySelector('#stage img') }));
  check('pure-local mode: result shown but nothing uploaded/registered', pureState.img === true && clientResult === null && clientSubmitted === null && /纯本地模式/.test(pureState.logs), { uploaded: clientResult, submitted: clientSubmitted, img: pureState.img });
  await page.evaluate(() => { var c = JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')); c.uploadResult = true; localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify(c)); });
  // ---- pure-local mode must not send anything to the server: no /client/*, no /gen, no /out polls during the run ----
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  await page.evaluate(() => { var c = JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')); c.uploadResult = false; c.timeoutSec = 300; localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify(c)); });
  const beforePure = { out: global.__outCount || 0, submit: (global.__submitCount || 0), result: (global.__resultCount || 0) };
  await page.fill('#pos', 'pure local network check');
  await page.click('#genBtn');
  await page.waitForTimeout(4500);
  const afterPure = { out: global.__outCount || 0, submit: (global.__submitCount || 0), result: (global.__resultCount || 0) };
  const pureNet = { before: beforePure, after: afterPure, img: await page.evaluate(() => !!document.querySelector('#stage img')) };
  check('pure-local: server sees zero submit/result calls during the run (only background /out poll)', afterPure.submit === beforePure.submit && afterPure.result === beforePure.result && pureNet.img === true, pureNet);
  await page.evaluate(() => { var c = JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')); c.uploadResult = true; localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify(c)); });
  // ---- buildWorkflow numeric robustness: empty/non-numeric/negative seed -> non-negative integer; zero/NaN steps/cfg fall back to defaults; cfg=0 preserved ----
  const bnum = await page.evaluate(() => {
    const P = window.CQClientPipeline; const savedRaw = localStorage.getItem(P.LS_KEY);
    try {
      const wf1 = P.buildWorkflow('p', '', { model: 'm.safetensors', seed: 'abc', steps: 0, cfg: 'xyz', denoise: 'oops', width: 0, height: -1 });
      const wf2 = P.buildWorkflow('p', '', { model: 'm.safetensors', seed: '-5', steps: 30, cfg: 0 });
      const wf3 = P.buildWorkflow('p', '', { model: 'm.safetensors', seed: ' 42.9 ', steps: 25, cfg: 8.5 });
      return { s1: wf1.workflow['3'].inputs, s2: wf2.workflow['3'].inputs, s3: wf3.workflow['3'].inputs, wh1: wf1.workflow['5'].inputs, seedRet: wf3.seed };
    } finally { if (savedRaw !== null) localStorage.setItem(P.LS_KEY, savedRaw); }
  });
  check('bad seed becomes non-negative integer; NaN steps/cfg/denoise fall back to defaults', Number.isInteger(bnum.s1.seed) && bnum.s1.seed >= 0 && bnum.s1.seed <= 2147483647 && bnum.s1.steps === 20 && bnum.s1.cfg === 7 && bnum.s1.denoise === 1, { seed: bnum.s1.seed, steps: bnum.s1.steps, cfg: bnum.s1.cfg, denoise: bnum.s1.denoise });
  check('negative seed is replaced; explicit cfg=0 is preserved (not coerced to 7)', bnum.s2.seed >= 0 && Number.isInteger(bnum.s2.seed) && bnum.s2.cfg === 0 && bnum.s2.steps === 30, { seed: bnum.s2.seed, cfg: bnum.s2.cfg, steps: bnum.s2.steps });
  check('numeric string seed is floored; fractional cfg kept', bnum.s3.seed === 42 && bnum.seedRet === 42 && bnum.s3.cfg === 8.5 && bnum.s3.steps === 25, { seed: bnum.s3.seed, cfg: bnum.s3.cfg, steps: bnum.s3.steps });
  // ---- i2i tab without a reference image: client mode must warn and NOT silently fall back to text-to-image ----
  await page.evaluate(() => { try { switchTab('i2i'); } catch (e) {} });
  await page.waitForTimeout(600);
  const preCounts = { prompts: global.__promptCount || 0, submit: global.__submitCount || 0 };
  await page.fill('#pos', 'should not run as t2i');
  await page.evaluate(() => { try { i2iImage = null; } catch (e) {} });
  await page.click('#genBtn');
  await page.waitForTimeout(1800);
  const i2iGuard = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), mode: JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1') || '{}').mode, disabled: document.getElementById('genBtn').disabled, stage: document.getElementById('stage').textContent.slice(0, 40) }));
  const postCounts = { prompts: global.__promptCount || 0, submit: global.__submitCount || 0 };
  check('i2i tab without reference warns in client mode and does not post /prompt', /图生图还没有选择参考图/.test(i2iGuard.logs) && postCounts.prompts === preCounts.prompts && i2iGuard.disabled === false, { logs: i2iGuard.logs.slice(-120), promptsBefore: preCounts.prompts, promptsAfter: postCounts.prompts, disabled: i2iGuard.disabled });
  check('i2i tab guard does not register a server snapshot either', postCounts.submit === preCounts.submit, { before: preCounts.submit, after: postCounts.submit });
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  // ---- execution place = server: client builds workflow and POSTs to bridge /client/gen, no direct ComfyUI calls ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  check('settings UI exposes execution place select (local/server)', await page.locator('#pipeExec').count() === 1, await page.locator('#pipeExec').count());
  await page.selectOption('#pipeExec', 'server');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  check('clientExec=server persisted to localStorage', await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).clientExec) === 'server', await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).clientExec));
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.fill('#pos', 'server exec test');
  const beforeSrv = { prompts: global.__promptCount || 0, submit: global.__submitCount || 0 };
  await page.click('#genBtn');
  await page.waitForTimeout(1800);
  const srvState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), disabled: document.getElementById('genBtn').disabled, progress: document.getElementById('liveProgress').textContent }));
  check('server exec mode posts workflow to bridge /client/gen', !!global.__clientGenPosted && global.__clientGenPosted.workflow && global.__clientGenPosted.workflow['3'] && global.__clientGenPosted.workflow['3'].class_type === 'KSampler' && /已入队 cl-/.test(srvState.logs), { cmd: global.__clientGenPosted && global.__clientGenPosted.text, keys: global.__clientGenPosted && Object.keys(global.__clientGenPosted.workflow || {}).length });
  check('server exec mode never calls local ComfyUI /prompt or /client/submit', (global.__promptCount || 0) === beforeSrv.prompts && (global.__submitCount || 0) === beforeSrv.submit && srvState.disabled === false, { promptsBefore: beforeSrv.prompts, promptsAfter: global.__promptCount || 0, submitBefore: beforeSrv.submit, submitAfter: global.__submitCount || 0 });
  check('server exec mode log mentions /client/gen and cmd id', /提交工作流到服务端 ComfyUI/.test(srvState.logs) && /已入队 cl-/.test(srvState.logs), srvState.logs.slice(-140));
  // restore local mode
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'local');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  check('clientExec restored to local', await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).clientExec) === 'local', await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).clientExec));
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- i2i tab with reference image while execution place = server: warn, no local /upload/image, no /client/gen ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'server');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('i2i'); } catch (e) {} });
  await page.waitForTimeout(600);
  const pngBuf2 = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');
  await page.setInputFiles('#fileInput', { name: 'ref2.png', mimeType: 'image/png', buffer: pngBuf2 });
  await page.waitForTimeout(800);
  const beforeI2iSrv = { prompts: global.__promptCount || 0, clientGen: (global.__clientGenCount || 0), upload: (global.__uploadCount || 0) };
  global.__clientGenPosted = null;
  await page.fill('#pos', 'i2i in server mode should warn');
  await page.click('#genBtn');
  await page.waitForTimeout(1500);
  const i2iSrvState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), disabled: document.getElementById('genBtn').disabled }));
  check('server exec mode + i2i reference warns clearly instead of uploading locally', /服务端执行模式暂不支持图生图/.test(i2iSrvState.logs) && i2iSrvState.disabled === false, { log: i2iSrvState.logs.slice(-110), disabled: i2iSrvState.disabled });
  check('server exec mode + i2i reference sends nothing: no /upload/image, no /client/gen, no /prompt', (global.__uploadCount || 0) === beforeI2iSrv.upload && global.__clientGenPosted === null && (global.__promptCount || 0) === beforeI2iSrv.prompts, { uploadBefore: beforeI2iSrv.upload, uploadAfter: global.__uploadCount || 0, clientGenPosted: global.__clientGenPosted !== null, promptsBefore: beforeI2iSrv.prompts, promptsAfter: global.__promptCount || 0 });
  // restore: clear reference and execution place
  await page.evaluate(() => { try { i2iImage = null; } catch (e) {} try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'local');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- server execution place: emergency stop must call server /stop, NOT local ComfyUI /interrupt ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'server');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  const intrBefore = global.__interrupted || 0;
  let srvStopCalled = false;
  await page.route('**/stop', async route => { srvStopCalled = true; return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' }); });
  await page.evaluate(() => { window.confirm = () => true; });
  await page.evaluate(() => { const b = document.getElementById('stopBtn'); b.style.display = ''; b.click(); });
  await page.waitForTimeout(1200);
  const srvStopLogs = await page.evaluate(() => (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''));
  check('server exec mode: emergency stop calls server /stop and not local ComfyUI /interrupt', srvStopCalled === true && (global.__interrupted || 0) === intrBefore, { serverStop: srvStopCalled, localInterruptsBefore: intrBefore, localInterruptsAfter: global.__interrupted || 0 });
  check('server exec mode: stop log mentions server interrupt', /已发送应急停堆/.test(srvStopLogs), srvStopLogs.slice(-90));
  // restore local mode
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'local');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- badge text reflects execution place: server mode shows 服务端 ComfyUI (not 本地) ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'server');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  const badgeSrv = await page.evaluate(() => ({ text: document.getElementById('pipeBadge').textContent, title: document.getElementById('pipeBadge').title, display: document.getElementById('pipeBadge').style.display }));
  check('badge shows 服务端 ComfyUI when execution place is server', badgeSrv.text === '服务端 ComfyUI' && badgeSrv.display !== 'none' && /经服务端 ComfyUI 执行/.test(badgeSrv.title), badgeSrv);
  await page.selectOption('#pipeExec', 'local');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  const badgeLoc = await page.evaluate(() => ({ text: document.getElementById('pipeBadge').textContent, title: document.getElementById('pipeBadge').title }));
  check('badge returns to 本地 ComfyUI when execution place is local', badgeLoc.text === '本地 ComfyUI' && /直连本地 ComfyUI/.test(badgeLoc.title), badgeLoc);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- error paths from local ComfyUI after submission: /history reports execution error, /view returns 500 ----
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.evaluate(() => { var c = JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')); c.mode = 'client'; c.clientExec = 'local'; c.uploadResult = true; c.timeoutSec = 300; localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify(c)); });
  let errHandler;
  errHandler = async route => {
    const p = new URL(route.request().url()).pathname;
    if (p === '/prompt') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ prompt_id: global.__comfyErrKind === 'view' ? 'p-viewfail' : 'p-err' }) });
    if (p === '/history/p-err') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ 'p-err': { status: { status_str: 'error', messages: ['execution_error: CUDA out of memory'] }, outputs: {} } }) });
    if (p === '/history/p-viewfail') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ 'p-viewfail': { status: { status_str: 'success' }, outputs: { '9': { images: [{ filename: 'vf_0001.png', subfolder: '', type: 'output' }] } } } }) });
    if (p === '/view') return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: 'view failed' }) });
    return route.fallback();
  };
  await page.route('http://127.0.0.1:8188/**', errHandler);
  // (a) execution error in /history
  global.__comfyErrKind = 'history';
  const beforeErr = { submit: global.__submitCount || 0, result: global.__resultCount || 0 };
  await page.fill('#pos', 'comfy execution error test');
  await page.click('#genBtn');
  await page.waitForTimeout(3200);
  const errState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), progress: document.getElementById('liveProgress').textContent, disabled: document.getElementById('genBtn').disabled }));
  check('ComfyUI execution error surfaces in log and progress (本地 ComfyUI), button restored', /ComfyUI 执行失败/.test(errState.logs) && /本地 ComfyUI 失败：ComfyUI 执行失败/.test(errState.progress) && errState.disabled === false, { progress: errState.progress.slice(0, 60), disabled: errState.disabled });
  check('ComfyUI execution error: nothing uploaded or registered', (global.__submitCount || 0) === beforeErr.submit && (global.__resultCount || 0) === beforeErr.result, { submitBefore: beforeErr.submit, submitAfter: global.__submitCount || 0, resultBefore: beforeErr.result, resultAfter: global.__resultCount || 0 });
  // (b) /view fails after history reports success
  global.__comfyErrKind = 'view';
  const beforeView = { submit: global.__submitCount || 0, result: global.__resultCount || 0 };
  await page.fill('#pos', 'comfy view failure test');
  await page.click('#genBtn');
  await page.waitForTimeout(3200);
  const viewState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), progress: document.getElementById('liveProgress').textContent, disabled: document.getElementById('genBtn').disabled }));
  check('/view failure surfaces error (view failed) and restores button', /view failed/.test(viewState.logs) && /view failed/.test(viewState.progress) && viewState.disabled === false, { progress: viewState.progress.slice(0, 60), disabled: viewState.disabled });
  check('/view failure: nothing uploaded or registered', (global.__submitCount || 0) === beforeView.submit && (global.__resultCount || 0) === beforeView.result, { submitBefore: beforeView.submit, submitAfter: global.__submitCount || 0, resultBefore: beforeView.result, resultAfter: global.__resultCount || 0 });
  await page.unroute('http://127.0.0.1:8188/**', errHandler);
  // ---- saving from settings UI preserves explicit cfg=0 (previously || 7 turned 0 into 7) ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.fill('#pipeCfg', '0');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  check('settings save keeps explicit cfg=0 (not coerced to 7)', await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).cfg) === 0, await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).cfg));
  await page.fill('#pipeCfg', '');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  check('empty cfg field falls back to 7 on save', await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).cfg) === 7, await page.evaluate(() => JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')).cfg));
  await page.fill('#pipeCfg', '7');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- server execution place: bridge /client/gen returns 429 queue_full -> error surfaced in log/progress, button restored, no local /prompt ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'server');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  let genRouteMode = 'queue_full';
  const genErrHandler = async route => {
    if (genRouteMode === 'queue_full') return route.fulfill({ status: 429, contentType: 'application/json', body: JSON.stringify({ error: 'queue_full', message: '队列已满（最多 5 个排队），请稍后再试' }) });
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, cmd_id: 'cl-recovered-1' }) });
  };
  await page.route('**/client/gen', genErrHandler);
  const beforeGenErr = { prompts: global.__promptCount || 0, submit: global.__submitCount || 0 };
  await page.fill('#pos', 'server queue full test');
  await page.click('#genBtn');
  await page.waitForTimeout(1500);
  const genErrState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), progress: document.getElementById('liveProgress').textContent, disabled: document.getElementById('genBtn').disabled }));
  check('server exec mode: /client/gen queue_full error surfaced as 服务端 ComfyUI (not 本地) and button restored', /队列已满/.test(genErrState.logs) && /服务端 ComfyUI 失败：队列已满/.test(genErrState.progress) && !/本地 ComfyUI 失败/.test(genErrState.progress) && genErrState.disabled === false, { progress: genErrState.progress.slice(0, 80), disabled: genErrState.disabled });
  check('server exec mode: queue_full sends no local /prompt and no /client/submit', (global.__promptCount || 0) === beforeGenErr.prompts && (global.__submitCount || 0) === beforeGenErr.submit, { promptsBefore: beforeGenErr.prompts, promptsAfter: global.__promptCount || 0, submitBefore: beforeGenErr.submit, submitAfter: global.__submitCount || 0 });
  // recovery: next attempt succeeds and logs the cmd id
  genRouteMode = 'ok';
  await page.click('#genBtn');
  await page.waitForTimeout(1200);
  const genRecState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), disabled: document.getElementById('genBtn').disabled }));
  check('server exec mode: retry after queue_full succeeds and logs cmd id', /已入队 cl-recovered-1/.test(genRecState.logs) && genRecState.disabled === false, genRecState.logs.slice(-90));
  await page.unroute('**/client/gen', genErrHandler);
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'local');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- server execution place: /client/gen queue -> simulate plugin writing gen_done to bot_out -> page /out poll shows the image (browser mock /out returns gen_done) ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'server');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  global.__fakeDone = { cmd: 'cl-done-1', file: 'server_out_0001.png' };
  await page.fill('#pos', 'server exec done test');
  await page.click('#genBtn');
  await page.waitForTimeout(4200);
  const doneState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), meta: document.getElementById('meta').textContent, stageImgs: document.querySelectorAll('#stage img').length, disabled: document.getElementById('genBtn').disabled }));
  check('server exec mode: gen_done from /out poll renders the image in stage', /已入队 cl-test123/.test(doneState.logs) && doneState.stageImgs >= 1 && /server_out_0001.png/.test(doneState.meta), { meta: doneState.meta, stageImgs: doneState.stageImgs });
  check('server exec mode: completion logged via /out gen_done', /生成完成/.test(doneState.logs), doneState.logs.slice(-120));
  global.__fakeDone = null;
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeExec', 'local');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- custom template + i2i: __IMAGE__ and __DENOISE__ placeholders filled from i2i filename and denoise ----
  const tplI2i = await page.evaluate(() => {
    const P = window.CQClientPipeline; const savedRaw = localStorage.getItem(P.LS_KEY);
    try {
      const tpl = { '10': { class_type: 'LoadImage', inputs: { image: '__IMAGE__' } }, '3': { class_type: 'KSampler', inputs: { denoise: '__DENOISE__', seed: '__SEED__' } } };
      P.save({ workflowTemplate: JSON.stringify(tpl) });
      const out = P.buildWorkflow('p', '', { model: 'm', seed: 1, denoise: 0.42, i2iImage: true, i2iFileName: 'cangqiong_ref_99.png' });
      return { load: out.workflow['10'].inputs.image, denoise: out.workflow['3'].inputs.denoise, template: out.template };
    } finally { P.save({ workflowTemplate: savedRaw || '' }); }
  });
  check('template __IMAGE__ / __DENOISE__ filled for i2i (string + number)', tplI2i.template === true && tplI2i.load === 'cangqiong_ref_99.png' && tplI2i.denoise === 0.42, tplI2i);
  // ---- theme switch (lihua) keeps client pipeline settings section and values intact ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.evaluate(() => { try { applyTheme('lihua'); } catch (e) {} });
  await page.waitForTimeout(400);
  const themeState = await page.evaluate(() => ({ theme: document.documentElement.getAttribute('data-theme'), section: !!document.getElementById('clientPipeSection'), exec: !!document.getElementById('pipeExec'), tpl: !!document.getElementById('pipeTemplate'), save: !!document.getElementById('pipeSave'), bg: getComputedStyle(document.body).backgroundColor }));
  check('lihua theme: pipeline section and controls remain present', themeState.theme === 'lihua' && themeState.section && themeState.exec && themeState.tpl && themeState.save, themeState);
  await page.evaluate(() => { try { applyTheme('default'); } catch (e) {} });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- storage event (another tab changed pipeline config): badge updates without reload ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.selectOption('#pipeMode', 'client');
  await page.selectOption('#pipeExec', 'local');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  const badgeBeforeStorage = await page.evaluate(() => ({ text: document.getElementById('pipeBadge').textContent, display: document.getElementById('pipeBadge').style.display }));
  check('badge is 本地 ComfyUI in client/local mode before storage event', badgeBeforeStorage.text === '本地 ComfyUI' && badgeBeforeStorage.display !== 'none', badgeBeforeStorage);
  // 模拟另一个标签页把配置改为 server 执行位置：浏览器派发 storage 事件，本页徽标应同步更新
  await page.evaluate(() => { var c = JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')); c.clientExec = 'server'; localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify(c)); window.dispatchEvent(new StorageEvent('storage', { key: 'cangqiong.clientPipeline.v1' })); });
  await page.waitForTimeout(300);
  const badgeAfterStorage = await page.evaluate(() => ({ text: document.getElementById('pipeBadge').textContent, display: document.getElementById('pipeBadge').style.display }));
  check('storage event from another tab updates badge to 服务端 ComfyUI without reload', badgeAfterStorage.text === '服务端 ComfyUI' && badgeAfterStorage.display !== 'none', badgeAfterStorage);
  // restore
  await page.selectOption('#pipeExec', 'local');
  await page.selectOption('#pipeMode', 'client');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(300);
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(400);
  // ---- custom workflow template: placeholders replaced with typed values (number stays number) ----
  const tplCheck = await page.evaluate(() => {
    const P = window.CQClientPipeline;
    const saved = P.load();
    const template = { '4': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: '__MODEL__' } }, '6': { class_type: 'CLIPTextEncode', inputs: { text: 'masterpiece, __PROMPT__', clip: ['4', 1] } }, '7': { class_type: 'CLIPTextEncode', inputs: { text: '__NEGATIVE__', clip: ['4', 1] } }, '5': { class_type: 'EmptyLatentImage', inputs: { width: '__WIDTH__', height: '__HEIGHT__', batch_size: 1 } }, '3': { class_type: 'KSampler', inputs: { seed: '__SEED__', steps: '__STEPS__', cfg: '__CFG__', denoise: '__DENOISE__', sampler_name: 'euler', scheduler: 'normal', model: ['4', 0], positive: ['6', 0], negative: ['7', 0], latent_image: ['5', 0] } }, '8': { class_type: 'VAEDecode', inputs: { samples: ['3', 0], vae: ['4', 2] } }, '9': { class_type: 'SaveImage', inputs: { filename_prefix: 'my_style', images: ['8', 0] } } };
    P.save({ workflowTemplate: JSON.stringify(template) });
    let out;
    try { out = P.buildWorkflow('一只猫', 'lowres', { model: 'mymodel.safetensors', steps: 28, cfg: 4.5, width: 640, height: 960, seed: 12345, denoise: 1 }); } finally { P.save({ workflowTemplate: saved.workflowTemplate || '' }); }
    return { template: out.template, wf: out.workflow, seed: out.seed };
  });
  check('custom template is used when configured', tplCheck.template === true && tplCheck.wf['9'].inputs.filename_prefix === 'my_style', { template: tplCheck.template, prefix: tplCheck.wf['9'].inputs.filename_prefix });
  check('template placeholders typed: seed/steps/cfg/width/height numbers, prompt substring filled', typeof tplCheck.wf['3'].inputs.seed === 'number' && tplCheck.wf['3'].inputs.seed === 12345 && tplCheck.wf['3'].inputs.steps === 28 && tplCheck.wf['3'].inputs.cfg === 4.5 && tplCheck.wf['5'].inputs.width === 640 && tplCheck.wf['5'].inputs.height === 960 && tplCheck.wf['6'].inputs.text === 'masterpiece, 一只猫' && tplCheck.wf['7'].inputs.text === 'lowres' && tplCheck.wf['4'].inputs.ckpt_name === 'mymodel.safetensors', tplCheck.wf['3'].inputs);
  const tplBad = await page.evaluate(() => { const P = window.CQClientPipeline; P.save({ workflowTemplate: '{not json' }); const out = P.buildWorkflow('fallback test', '', { model: 'dream.safetensors', steps: 20, cfg: 7 }); P.save({ workflowTemplate: '' }); return { template: !!out.template, hasK: !!(out.workflow['3'] && out.workflow['3'].class_type === 'KSampler') }; });
  check('invalid template falls back to built-in workflow', tplBad.template === false && tplBad.hasK, tplBad);
  // ---- error path: ComfyUI validation error surfaces in UI ----
  await page.route('http://127.0.0.1:8188/prompt', async route => {
    if (global.__failNextPrompt) { global.__failNextPrompt = false; return route.fulfill({ status: 400, contentType: 'application/json', body: JSON.stringify({ error: { type: 'prompt_outputs_failed_validation', message: 'Prompt outputs failed validation', details: 'CheckpointLoaderSimple.ckpt_name: model not found' }, node_errors: {} }) }); }
    return route.continue();
  });
  await page.route('http://127.0.0.1:8188/system_stats', async route => { if (global.__failNextStats) { global.__failNextStats = false; return route.abort('connectionrefused'); } return route.continue(); });
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.fill('#pos', 'validation error test');
  global.__failNextPrompt = true;
  await page.click('#genBtn');
  await page.waitForTimeout(1200);
  const errLogs = await page.evaluate(() => (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''));
  check('comfy validation error surfaces with friendly message', /工作流校验失败/.test(errLogs) && /Prompt outputs failed validation/.test(errLogs), errLogs.slice(-160));
  // ---- connection failure: /system_stats refused -> 测试连接 shows failure hint ----
  await page.click('.tabs .tab[data-tab="settings"]'); await page.waitForTimeout(600);
  global.__failNextStats = true;
  await page.click('#pipeTest'); await page.waitForTimeout(900);
  const stTxt = await page.textContent('#pipeStatus');
  check('connection failure hint mentions ComfyUI startup / CORS', /连接失败/.test(stTxt), stTxt);
  await page.click('.tabs .tab[data-tab="t2i"]'); await page.waitForTimeout(500);
  // ---- redirect hardening: a 302 from /system_stats is not followed; pingComfy reports a clean failure ----
  let redirectFollowed = false;
  await page.route('http://127.0.0.1:8188/system_stats', async route => {
    if (global.__redirectMode) return route.fulfill({ status: 302, headers: { Location: 'http://127.0.0.1:8188/evil-target' }, body: '' });
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{"system":{"comfyui_version":"0.3.test"}}' });
  });
  await page.route('http://127.0.0.1:8188/evil-target', async route => { redirectFollowed = true; return route.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true}' }); });
  global.__redirectMode = true;
  const pingRedir = await page.evaluate(async () => { try { return await window.CQClientPipeline.pingComfy(); } catch (e) { return { threw: String(e && e.message || e) }; } });
  global.__redirectMode = false;
  check('redirected ComfyUI response is not followed (pingComfy fails cleanly)', pingRedir && pingRedir.ok === false && redirectFollowed === false && typeof pingRedir.error === 'string', { ok: pingRedir && pingRedir.ok, followed: redirectFollowed, error: (pingRedir && pingRedir.error || '').slice(0, 60) });
  check('after redirect scenario normal ping still works', (await page.evaluate(async () => await window.CQClientPipeline.pingComfy())).ok === true, 'recovered');
  // ---- settings shows server capability hint from /ui.client_pipeline ----
  await page.click('.tabs .tab[data-tab="settings"]'); await page.waitForTimeout(800);
  const caps = await page.textContent('#pipeServerCaps');
  check('settings shows server supports client pipeline (from /ui)', /已支持客户端管线登记/.test(caps), caps);
  // ---- queue-position progress: /queue reports pending ahead, then running; /history resolves after 5 polls ----
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(500);
  await page.fill('#pos', 'queue progress test');
  await page.evaluate(() => { window.__progSeen = []; if (window.__progTimer) clearInterval(window.__progTimer); window.__progTimer = setInterval(() => { const el = document.getElementById('liveProgress'); if (el && el.textContent) window.__progSeen.push(el.textContent); }, 250); });
  let qh = 0, qq = 0;
  await page.route('http://127.0.0.1:8188/**', async route => {
    if (!global.__queueMode) return route.fallback();
    const p = new URL(route.request().url()).pathname;
    if (p === '/prompt') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ prompt_id: 'p-queue' }) });
    if (p === '/history/p-queue') { qh++; if (qh <= 5) return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }); return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ 'p-queue': { status: { status_str: 'success' }, outputs: { '9': { images: [{ filename: 'queued_0001.png', subfolder: '', type: 'output' }] } } } }) }); }
    if (p === '/queue') { qq++; if (qq === 1) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ queue_running: [], queue_pending: [[1, 'other'], [2, 'p-queue']] }) }); return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ queue_running: [[1, 'p-queue']], queue_pending: [] }) }); }
    return route.fallback();
  });
  global.__queueMode = true;
  await page.click('#genBtn');
  await page.waitForFunction(() => !document.getElementById('genBtn').disabled && document.getElementById('meta').textContent.indexOf('queued_0001.png') >= 0, null, { timeout: 30000 });
  global.__queueMode = false;
  const progSeen = await page.evaluate(() => { clearInterval(window.__progTimer); return window.__progSeen.slice(); });
  const progText = progSeen.join(' | ');
  check('queue progress shows pending position ahead', /排队中（前面还有 1 个任务）/.test(progText), progText.slice(0, 200));
  check('queue progress shows running state from /queue', /本地 ComfyUI 执行中/.test(progText), progText.slice(0, 260));
  check('queue scenario still completes and shows image', await page.evaluate(() => ({ img: !!document.querySelector('#stage img'), meta: document.getElementById('meta').textContent })).then(s => s.img && /queued_0001.png/.test(s.meta)), 'queued_0001.png');
  // ---- timeout path: workflow never finishes -> waitForImage times out with configured seconds ----
  await page.evaluate(() => { try { switchTab('t2i'); } catch (e) {} });
  await page.waitForTimeout(600);
  await page.fill('#pos', 'timeout test');
  // reconfigure mock: /prompt returns p-timeout, /history always empty; shorten timeout via localStorage
  await page.evaluate(() => { var c = JSON.parse(localStorage.getItem('cangqiong.clientPipeline.v1')); c.timeoutSec = 10; localStorage.setItem('cangqiong.clientPipeline.v1', JSON.stringify(c)); });
  const origRoute = page.route;
  // use a new route handler that intercepts the next comfy calls
  await page.route('http://127.0.0.1:8188/**', async route => {
    const u = route.request().url(); const p = new URL(u).pathname;
    if (p === '/prompt') return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ prompt_id: 'p-timeout' }) });
    if (p.startsWith('/history/')) return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });
  const t0 = Date.now();
  await page.click('#genBtn');
  await page.waitForTimeout(12500);
  const timeoutState = await page.evaluate(() => ({ logs: (Array.isArray(S.logs) ? S.logs.map(l => l.text).join(' | ') : ''), progress: document.getElementById('liveProgress').textContent, btnDisabled: document.getElementById('genBtn').disabled }));
  check('timeout path reports configured timeout and re-enables button', /超时/.test(timeoutState.logs) && /超时/.test(timeoutState.progress) && timeoutState.btnDisabled === false, { took: Math.round((Date.now() - t0) / 1000), progress: timeoutState.progress, btnDisabled: timeoutState.btnDisabled });
  // ---- reload persistence (placed last: reload resets page state): client mode + server exec + model/steps/cfg/timeout survive a full reload ----
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(600);
  await page.selectOption('#pipeMode', 'client');
  await page.selectOption('#pipeExec', 'server');
  await page.fill('#pipeModel', 'persist-model.safetensors');
  await page.fill('#pipeSteps', '33');
  await page.fill('#pipeCfg', '4.5');
  await page.fill('#pipeTimeout', '222');
  await page.evaluate(() => { document.getElementById('pipeSave').click(); });
  await page.waitForTimeout(400);
  await page.reload({ waitUntil: 'load' });
  await page.waitForTimeout(1500);
  await page.click('#startBtn');
  await page.waitForTimeout(2400);
  await page.evaluate(() => { try { switchTab('settings'); } catch (e) {} });
  await page.waitForTimeout(800);
  const persist = await page.evaluate(() => ({ mode: (document.getElementById('pipeMode') || {}).value, exec: (document.getElementById('pipeExec') || {}).value, model: (document.getElementById('pipeModel') || {}).value, steps: (document.getElementById('pipeSteps') || {}).value, cfg: (document.getElementById('pipeCfg') || {}).value, timeout: (document.getElementById('pipeTimeout') || {}).value, badge: document.getElementById('pipeBadge') ? document.getElementById('pipeBadge').textContent : 'missing' }));
  check('after reload: client mode, server exec place and model/steps/cfg/timeout restored from localStorage', persist.mode === 'client' && persist.exec === 'server' && persist.model === 'persist-model.safetensors' && persist.steps === '33' && persist.cfg === '4.5' && persist.timeout === '222', persist);
  check('after reload: topbar badge shows 服务端 ComfyUI for server execution place', persist.badge === '服务端 ComfyUI', persist.badge);
  await browser.close();
  finish(out, errors);
})().catch(e => { console.error('FATAL', e); process.exit(1); });

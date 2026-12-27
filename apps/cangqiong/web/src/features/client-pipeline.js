/* ============================================================
   客户端 ComfyUI 管线（feature/client-comfyui-pipeline 分支）
   ------------------------------------------------------------
   设计目标：
   - 生图算力在「客户端」：浏览器把提示词按本地 ComfyUI 的 /prompt 格式提交到客户端配置的 ComfyUI 地址
     （默认 http://127.0.0.1:8188），轮询 /history/{prompt_id}，下载 /view?filename=… 取回成品；
   - 服务端只提供有限模块：登记工作流快照与生成参数、接收客户端回传的成品图、在设置/状态中显示管线开关；
     服务端不持有模型、不执行工作流、不代客户端连 ComfyUI；
   - 客户端配置（ComfyUI 地址、模型名、CLIP/VAE、采样器、是否自动上传成品）全部保存在浏览器本地 localStorage，
     不随账号同步到服务端。
   启用方式：设置 → 生图管线 → 选择「客户端 ComfyUI（本机）」。
   ============================================================ */
(function () {
  'use strict';
  var LS = 'cangqiong.clientPipeline.v1';
  var DEFAULTS = {
    mode: 'server',              // server | client
    comfyUrl: 'http://127.0.0.1:8188',
    model: '',                   // Checkpoint 文件名（客户端本地）
    clip: '', vae: '',
    sampler: 'euler', scheduler: 'normal', steps: 20, cfg: 7, width: 768, height: 1024,
    uploadResult: true,          // 成品回传服务端登记（服务端只存不推理）
    timeoutSec: 300,             // 等待本地 ComfyUI 完成的最长秒数（大图/慢卡可调大）
    clientExec: 'local'           // local = 直连本地 ComfyUI；server = 只构造工作流经桥接 /client/gen 交给服务端 ComfyUI
  };

  function clampNum(v, lo, hi, dflt) {
    var n = Number(v);
    if (!isFinite(n)) n = dflt;
    return Math.max(lo, Math.min(hi, n));
  }
  // 清洗本地配置：数值钳制到合理区间，comfyUrl 只允许 http(s)，mode 只允许 server/client
  function normalize(o) {
    var c = Object.assign({}, DEFAULTS, (o && typeof o === 'object') ? o : {});
    c.mode = (c.mode === 'client') ? 'client' : 'server';
    var u = String(c.comfyUrl || '').trim();
    if (!/^https?:\/\/[^\s]+$/i.test(u)) u = DEFAULTS.comfyUrl;
    c.comfyUrl = u;
    c.steps = Math.round(clampNum(c.steps, 1, 200, DEFAULTS.steps));
    c.cfg = clampNum(c.cfg, 0, 100, DEFAULTS.cfg);
    c.width = Math.round(clampNum(c.width, 64, 8192, DEFAULTS.width));
    c.height = Math.round(clampNum(c.height, 64, 8192, DEFAULTS.height));
    c.timeoutSec = Math.round(clampNum(c.timeoutSec, 10, 3600, DEFAULTS.timeoutSec));
    c.uploadResult = !!c.uploadResult;
    // 客户端管线执行位置：local = 直连本地 ComfyUI；server = 只构造工作流经桥接 /client/gen 交给服务端 ComfyUI
    c.clientExec = (c.clientExec === 'server') ? 'server' : 'local';
    c.model = String(c.model || '');
    c.sampler = String(c.sampler || DEFAULTS.sampler);
    c.scheduler = String(c.scheduler || DEFAULTS.scheduler);
    if (typeof c.workflowTemplate !== 'string') c.workflowTemplate = '';
    return c;
  }
  function load() {
    try {
      var raw = localStorage.getItem(LS);
      var o = raw ? JSON.parse(raw) : {};
      return normalize(o);
    } catch (e) { return Object.assign({}, DEFAULTS); }
  }
  function save(patch) {
    var cur = load();
    Object.assign(cur, patch || {});
    cur = normalize(cur);
    try { localStorage.setItem(LS, JSON.stringify(cur)); } catch (e) {}
    return cur;
  }
  function enabled() { return load().mode === 'client'; }
  function base() { return String(load().comfyUrl || DEFAULTS.comfyUrl).replace(/\/+$/, ''); }

  // ---- 构造本地 ComfyUI 的 API 工作流（最小可运行图：Checkpoint → CLIP 编码 → KSampler → VAE 解码 → 保存） ----
  function buildWorkflow(prompt, negative, opts) {
    var p = load();
    opts = opts || {};
    var model = opts.model || p.model || '';
    var w = Math.round(Number(opts.width || p.width || 768));
    var h = Math.round(Number(opts.height || p.height || 1024));
    var seedRaw = (opts.seed !== undefined && opts.seed !== null && String(opts.seed).trim() !== '') ? Number(opts.seed) : NaN;
    // 种子：留空 / 非数值 / 负数时随机生成（ComfyUI 种子为非负整数）
    var seed = (isFinite(seedRaw) && seedRaw >= 0) ? Math.floor(seedRaw) : Math.floor(Math.random() * 2147483647);
    // 自定义工作流模板（可选）：localStorage 中 workflowTemplate 为 ComfyUI API 格式 JSON；
    // 支持占位符替换：字符串值中的 __PROMPT__ / __NEGATIVE__ / __SEED__ / __STEPS__ / __CFG__ / __WIDTH__ / __HEIGHT__ / __MODEL__ / __DENOISE__ / __IMAGE__
    var tpl = null;
    try { if (typeof p.workflowTemplate === 'string' && p.workflowTemplate.trim()) tpl = JSON.parse(p.workflowTemplate); } catch (e) { tpl = null; }
    if (tpl && typeof tpl === 'object' && !Array.isArray(tpl) && Object.keys(tpl).length) {
      var stepsV = Math.round(Number(opts.steps !== undefined ? opts.steps : p.steps));
      if (!isFinite(stepsV) || stepsV < 1) stepsV = 20;
      var cfgV = Number(opts.cfg !== undefined ? opts.cfg : p.cfg);
      if (!isFinite(cfgV)) cfgV = 7;
      var denoiseV = opts.denoise !== undefined ? Number(opts.denoise) : 1;
      if (!isFinite(denoiseV)) denoiseV = 1;
      // 值可以是字符串或数字：整串等于占位符时按目标类型替换，子串出现时按字符串拼接
      var rep = { '__PROMPT__': String(prompt || ''), '__NEGATIVE__': String(negative || ''), '__SEED__': seed, '__STEPS__': stepsV, '__CFG__': cfgV, '__WIDTH__': w, '__HEIGHT__': h, '__MODEL__': String(model || ''), '__DENOISE__': denoiseV, '__IMAGE__': String(opts.i2iFileName || 'cangqiong_input.png') };
      var fill = function (v) {
        if (typeof v === 'string') {
          if (Object.prototype.hasOwnProperty.call(rep, v)) return rep[v];
          for (var k in rep) { if (v.indexOf(k) >= 0) v = v.split(k).join(String(rep[k])); }
          return v;
        }
        if (Array.isArray(v)) return v.map(fill);
        if (v && typeof v === 'object') { var o = {}; for (var kk in v) o[kk] = fill(v[kk]); return o; }
        return v;
      };
      var filled = fill(tpl);
      return { workflow: filled, seed: seed, width: w, height: h, model: model, template: true };
    }
    var wf = {
      '4': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: model || 'model.safetensors' } },
      '5': { class_type: 'EmptyLatentImage', inputs: { width: w, height: h, batch_size: 1 } },
      '6': { class_type: 'CLIPTextEncode', inputs: { text: String(prompt || ''), clip: ['4', 1] } },
      '7': { class_type: 'CLIPTextEncode', inputs: { text: String(negative || ''), clip: ['4', 1] } },
      '3': { class_type: 'KSampler', inputs: { seed: seed, steps: (function(){ var v = Math.round(Number(opts.steps !== undefined ? opts.steps : p.steps)); return (isFinite(v) && v >= 1) ? v : 20; })(), cfg: (function(){ var v = Number(opts.cfg !== undefined ? opts.cfg : p.cfg); return isFinite(v) ? v : 7; })(), sampler_name: p.sampler || 'euler', scheduler: p.scheduler || 'normal', denoise: (opts.denoise !== undefined && isFinite(Number(opts.denoise))) ? Number(opts.denoise) : 1, model: ['4', 0], positive: ['6', 0], negative: ['7', 0], latent_image: ['5', 0] } },
      '8': { class_type: 'VAEDecode', inputs: { samples: ['3', 0], vae: ['4', 2] } },
      '9': { class_type: 'SaveImage', inputs: { filename_prefix: 'cangqiong_client', images: ['8', 0] } }
    };
    if (opts.i2iImage) {
      // 参考图：LoadImage → ImageScale(对齐目标宽高) → VAEEncode → KSampler.latent_image
      wf['10'] = { class_type: 'LoadImage', inputs: { image: opts.i2iFileName || 'cangqiong_input.png' } };
      wf['12'] = { class_type: 'ImageScale', inputs: { image: ['10', 0], upscale_method: 'lanczos', width: w, height: h, crop: 'disabled' } };
      wf['11'] = { class_type: 'VAEEncode', inputs: { pixels: ['12', 0], vae: ['4', 2] } };
      wf['3'].inputs.latent_image = ['11', 0];
      wf['3'].inputs.denoise = opts.denoise !== undefined ? Number(opts.denoise) : 0.55;
    }
    return { workflow: wf, seed: seed, width: w, height: h, model: model };
  }

  function toastSafe(msg, kind) { try { if (typeof window.toast === 'function') window.toast(msg, kind); } catch (e) {} }
  function logSafe(msg, cls) { try { if (typeof window.logLine === 'function') window.logLine(msg, cls); } catch (e) {} }

  async function comfyFetch(path, opts, timeoutMs) {
    var ctl = new AbortController();
    var timedOut = false;
    var t = setTimeout(function () { timedOut = true; ctl.abort(); }, timeoutMs || 8000);
    try {
      var r;
      try {
        // redirect: 'error' —— 不跟随重定向，避免配置被指向恶意地址时被 302 带到意外目标（也防止 307 把带凭据的 POST 转走）
        r = await fetch(base() + path, Object.assign({ cache: 'no-store', redirect: 'error', credentials: 'omit', signal: ctl.signal }, opts || {}));
      } catch (e) {
        if (timedOut) throw new Error('请求本地 ComfyUI 超时（' + path + '，' + Math.round((timeoutMs || 8000) / 1000) + ' 秒）');
        throw new Error('无法连接本地 ComfyUI（' + base() + '）：请确认 ComfyUI 已启动、地址正确，并在启动参数加 --enable-cors-header "*"');
      }
      if (!r.ok) {
        var m = 'HTTP ' + r.status;
        try {
          var j = await r.json();
          if (j && j.error) {
            var err = j.error;
            if (err && err.message) {
              m = String(err.message);
              if (err.type === 'prompt_outputs_failed_validation') m = '工作流校验失败：' + m + '（请检查 Checkpoint 名称或节点参数）';
              else if (err.details) m += '：' + String(err.details).slice(0, 160);
            } else { m = String(err); }
          }
        } catch (e) {}
        throw new Error(String(m));
      }
      return r;
    } finally { clearTimeout(t); }
  }
  async function pingComfy() {
    try {
      var r = await comfyFetch('/system_stats', null, 3000);
      var j = await r.json().catch(function () { return {}; });
      return { ok: true, device: (j && j.system && (j.system.comfyui_version || j.system.os)) || 'ok' };
    } catch (e) { return { ok: false, error: String(e && e.message || e) }; }
  }
  async function listCheckpoints() {
    try {
      var r = await comfyFetch('/object_info/CheckpointLoaderSimple', null, 5000);
      var j = await r.json();
      var arr = (j && j.CheckpointLoaderSimple && j.CheckpointLoaderSimple.input && j.CheckpointLoaderSimple.input.required && j.CheckpointLoaderSimple.input.required.ckpt_name) || [];
      return Array.isArray(arr[0]) ? arr[0] : [];
    } catch (e) { return []; }
  }
  function sleep(ms) { return new Promise(function (res) { setTimeout(res, ms); }); }
  async function waitForImage(promptId, onProgress, timeoutSec) {
    var deadline = Date.now() + Math.max(10, Number(timeoutSec || 300)) * 1000;
    for (var i = 0; Date.now() < deadline; i++) {
      await sleep(1500);
      var r = await comfyFetch('/history/' + encodeURIComponent(promptId), null, 8000);
      var j = await r.json();
      var entry = j && j[promptId];
      if (!entry) {
        if (onProgress) {
          if (i % 2 === 1) {
            try {
              var qr = await comfyFetch('/queue', null, 5000);
              var qj = await qr.json();
              var running = (qj.queue_running || []).some(function (item) { return item[1] === promptId; });
              var pending = qj.queue_pending || [];
              var pos = -1;
              for (var pi = 0; pi < pending.length; pi++) { if (pending[pi][1] === promptId) { pos = pi; break; } }
              if (running) onProgress('本地 ComfyUI 执行中…');
              else if (pos >= 0) onProgress('本地 ComfyUI 排队中（前面还有 ' + pos + ' 个任务）…');
              else onProgress('等待 ComfyUI 完成…');
            } catch (e) { onProgress('等待 ComfyUI 完成…'); }
          } else onProgress('等待 ComfyUI 完成…');
        }
        continue;
      }
      if (entry.status && entry.status.status_str === 'error') throw new Error('ComfyUI 执行失败');
      var outputs = entry.outputs || {};
      for (var k in outputs) {
        var imgs = outputs[k] && outputs[k].images;
        if (imgs && imgs.length) return imgs[0];
      }
      if (onProgress) onProgress('ComfyUI 已排队/执行中…');
    }
    throw new Error('等待 ComfyUI 超时（' + Math.round(Math.max(10, Number(timeoutSec || 300))) + ' 秒）');
  }
  async function fetchImageAsDataUrl(img) {
    var q = '?filename=' + encodeURIComponent(img.filename) + '&subfolder=' + encodeURIComponent(img.subfolder || '') + '&type=' + encodeURIComponent(img.type || 'output');
    var r = await comfyFetch('/view' + q, null, 30000);
    var blob = await r.blob();
    return await new Promise(function (resolve, reject) {
      var fr = new FileReader();
      fr.onload = function () { resolve(String(fr.result || '')); };
      fr.onerror = function () { reject(new Error('读取成品图失败')); };
      fr.readAsDataURL(blob);
    });
  }

  // ---- 参考图上传：data URL → 本地 ComfyUI /upload/image → 返回 LoadImage 可用的文件名 ----
  async function uploadReference(dataUrl) {
    var m = /^data:([^;]+);base64,(.*)$/.exec(String(dataUrl || ''));
    if (!m) throw new Error('参考图数据无效');
    var bin = atob(m[2]); var len = bin.length; var arr = new Uint8Array(len);
    for (var i = 0; i < len; i++) arr[i] = bin.charCodeAt(i);
    var mime = m[1] || 'image/png';
    var ext = mime === 'image/png' ? '.png' : (mime === 'image/webp' ? '.webp' : '.jpg');
    var name = 'cangqiong_ref_' + Date.now() + ext;
    var fd = new FormData();
    fd.append('image', new Blob([arr], { type: mime }), name);
    fd.append('overwrite', 'true');
    var r = await comfyFetch('/upload/image', { method: 'POST', body: fd }, 30000);
    var j = await r.json();
    if (!j || !j.name) throw new Error('ComfyUI 未返回参考图文件名');
    return j.name;
  }

  // ---- 中断本地 ComfyUI 当前任务并清空其队列（对应服务端的 /stop） ----
  async function interrupt() {
    var out = { ok: false, interrupted: false, cleared: false };
    try { await comfyFetch('/interrupt', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }, 8000); out.interrupted = true; } catch (e) { out.error = String(e && e.message || e); }
    try { await comfyFetch('/queue', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clear: true }) }, 8000); out.cleared = true; } catch (e) { out.error = out.error || String(e && e.message || e); }
    out.ok = out.interrupted || out.cleared;
    return out;
  }

  // ---- 主流程：本地 ComfyUI 生成 →（可选）成品回传服务端登记 ----
  async function generate(opts) {
    opts = opts || {};
    var btn = document.getElementById('genBtn');
    var pos = (document.getElementById('pos') && document.getElementById('pos').value || '').trim();
    // 图生图标签页但尚未选参考图：与文生图路径一致地提示，不悄悄退化成文生图
    if (opts.wantI2I && !opts.i2iImage) { logSafe('图生图还没有选择参考图，请先上传参考图，或切回「文生图」再生成', 'warn'); toastSafe('图生图还没有选择参考图：请先上传参考图，或切回「文生图」再生成', 'warn'); return; }
    if (!pos && !opts.i2iImage) { logSafe('请先写正向提示词', 'warn'); return; }
    var neg = (document.getElementById('neg') && document.getElementById('neg').value || '').trim();
    var cfg = load();
    if (!cfg.model) { toastSafe('请先在「设置 → 生图管线」填写本地 ComfyUI 的 Checkpoint 模型名', 'err'); try { switchTab('settings'); } catch (e) {} return; }
    // 服务端执行模式：参考图上传到本地 ComfyUI 不适用（浏览器不直连任何 ComfyUI），明确提示而不是上传到错误位置
    if (cfg.clientExec === 'server' && opts.i2iImage) {
      logSafe('服务端执行模式暂不支持图生图参考图上传：请把「执行位置」切回直连本地 ComfyUI，或改用文生图', 'warn');
      toastSafe('服务端执行模式暂不支持图生图：请切回直连本地 ComfyUI 或改用文生图', 'warn');
      return;
    }
    if (btn) btn.disabled = true;
    try {
      var denoiseVal = (opts.denoise !== undefined) ? Number(opts.denoise) : ((document.getElementById('denoise') && parseFloat(document.getElementById('denoise').value)) || 0.55);
      var refName = null;
      if (opts.i2iImage) {
        logSafe('客户端管线：上传参考图到本地 ComfyUI…', 'ok');
        try { if (typeof setLiveProgress === 'function') setLiveProgress('⏳ 上传参考图到本地 ComfyUI…', false); } catch (e) {}
        refName = await uploadReference(opts.i2iImage);
      }
      // 宽高优先取界面上的「宽 × 高」输入框，缺省回落到本地管线配置；步数/CFG 使用本地管线配置
      var uiW = parseInt((document.getElementById('w') || {}).value, 10) || 0;
      var uiH = parseInt((document.getElementById('h') || {}).value, 10) || 0;
      var built = buildWorkflow(pos, neg, { model: cfg.model, steps: cfg.steps, cfg: cfg.cfg, width: (uiW >= 64 ? uiW : cfg.width), height: (uiH >= 64 ? uiH : cfg.height), seed: (document.getElementById('seed') || {}).value, denoise: denoiseVal, i2iImage: !!opts.i2iImage, i2iFileName: refName || undefined });
      // 执行位置 = 服务端：只把本机构造的工作流经桥接 /client/gen 入队，由插件转发给服务端 ComfyUI 执行（浏览器不直连任何 ComfyUI）
      if (cfg.clientExec === 'server') {
        logSafe('客户端管线：提交工作流到服务端 ComfyUI（/client/gen）', 'ok');
        try { if (typeof setLiveProgress === 'function') setLiveProgress('⏳ 已提交服务端 ComfyUI 队列，等待执行…', false); } catch (e) {}
        var queued = await api('/client/gen', { workflow: built.workflow, text: pos, prompt: pos, negative: neg, client_id: 'cangqiong-web', width: built.width, height: built.height, steps: built.steps, cfg: built.cfg, seed: built.seed, model: built.model });
        if (!queued || !queued.cmd_id) throw new Error((queued && (queued.message || queued.error)) || '服务端未返回 cmd_id');
        logSafe('已入队 ' + queued.cmd_id + '（由服务端 ComfyUI 执行，成品经 /out 轮询返回）', 'ok');
        toastSafe('已提交服务端 ComfyUI 队列', 'ok');
        return { ok: true, queued: queued.cmd_id, server: true };
      }
      logSafe('客户端管线：提交到本地 ComfyUI ' + base(), 'ok');
      try { if (typeof setLiveProgress === 'function') setLiveProgress('⏳ 本地 ComfyUI 生成中…', false); } catch (e) {}
      var r = await comfyFetch('/prompt', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt: built.workflow, client_id: 'cangqiong-web-' + Math.random().toString(36).slice(2, 8) }) }, 15000);
      var j = await r.json();
      if (!j || !j.prompt_id) throw new Error((j && j.error && (j.error.message || j.error)) || 'ComfyUI 未返回 prompt_id');
      var img = await waitForImage(j.prompt_id, function (m) { try { if (typeof setLiveProgress === 'function') setLiveProgress('⏳ ' + m, false); } catch (e) {} }, cfg.timeoutSec);
      var dataUrl = await fetchImageAsDataUrl(img);
      // 展示成品
      try {
        var stage = document.getElementById('stage');
        if (stage) { stage.innerHTML = ''; var im = document.createElement('img'); im.alt = '本地 ComfyUI 成品'; im.src = dataUrl; stage.appendChild(im); }
        var meta = document.getElementById('meta');
        if (meta) {
          meta.textContent = '';
          var _mn = document.createElement('span'); _mn.textContent = img.filename + ' · 本地 ComfyUI'; meta.appendChild(_mn);
          // 本地成品保存：直连本地 ComfyUI 的成品只存在于页面 data URL 中（未回传服务端登记时服务端没有 /image/<file>）
          var _sb = document.createElement('button'); _sb.type = 'button'; _sb.className = 'btn ghost client-save-btn';
          _sb.textContent = '保存到本机'; _sb.title = '把本地 ComfyUI 成品保存到本机（不经过服务端）';
          _sb.style.cssText = 'margin-left:10px;padding:2px 10px;font-size:12px';
          _sb.onclick = function () { if (typeof window.saveLocalImage === 'function') window.saveLocalImage(dataUrl, img.filename); };
          meta.appendChild(_sb);
        }
        var gal = document.getElementById('gallery');
        if (gal && !gal.querySelector('img[data-client-src="' + img.filename + '"]')) { var th = document.createElement('img'); th.src = dataUrl; th.alt = img.filename; th.title = img.filename + ' · 本地 ComfyUI'; th.dataset.clientSrc = img.filename; th.onclick = function(){ stage.innerHTML = ''; var im2 = document.createElement('img'); im2.alt = '本地 ComfyUI 成品'; im2.src = dataUrl; stage.appendChild(im2); try { ensureLocalSaveBtn(); } catch (e) {} }; gal.prepend(th); }
      } catch (e) {}
      // 成品回传服务端登记（服务端只保存，不推理）
      var uploaded = null;
      if (cfg.uploadResult) {
        try {
          var resUp = await api('/client/result', { job_id: j.prompt_id, image: dataUrl });
          if (resUp && resUp.ok) uploaded = resUp.file;
        } catch (e) { logSafe('成品回传服务端失败（仅保留本地结果）：' + (e.message || e), 'warn'); }
      }
      // 提交工作流快照给服务端留档（不含客户端配置中的任何凭据；仅 ComfyUI 地址与模型名用于溯源）
      // 纯本地模式（uploadResult=false）：不上传成品也不登记快照，整个过程不向服务端发送任何生成数据
      if (cfg.uploadResult) {
        try {
          await api('/client/submit', { kind: 'image', prompt: pos, negative: neg, workflow: built.workflow, width: built.width, height: built.height, steps: built.steps, cfg: built.cfg, seed: built.seed, model: built.model, comfy_url: base(), client: 'cangqiong-web', result_file: uploaded });
        } catch (e) { logSafe('工作流快照登记失败：' + (e.message || e), 'warn'); }
      }
      logSafe('本地 ComfyUI 生成完成：' + img.filename + (uploaded ? '（已回传服务端登记）' : '（纯本地模式，未上传服务端）'), 'ok');
      toastSafe('生成完成（本地 ComfyUI）', 'ok');
      try { if (typeof setLiveProgress === 'function') setLiveProgress('✅ 本地 ComfyUI 生成完成', true); setTimeout(function () { try { setLiveProgress(''); } catch (e) {} }, 6000); } catch (e) {}
      return { ok: true, filename: img.filename, uploaded: uploaded, dataUrl: dataUrl };
    } catch (e) {
      var msg = String(e && e.message || e);
      // 错误文案随执行位置变化：服务端执行模式不提示「本地 ComfyUI」，避免误导排查方向
      var where = (cfg.clientExec === 'server') ? '服务端 ComfyUI' : '本地 ComfyUI';
      logSafe('客户端管线（' + where + '）生成失败：' + msg, 'err');
      toastSafe(where + ' 生成失败：' + msg, 'err');
      try { if (typeof setLiveProgress === 'function') setLiveProgress('❌ ' + where + ' 失败：' + msg, true); } catch (e2) {}
    } finally { if (btn) btn.disabled = false; }
  }

  // ---- 设置界面：在设置页追加「生图管线」分区（仅在客户端模式下展示输入框） ----
  function ensureSettingsUI() {
    var pane = document.getElementById('settingsPane');
    if (!pane || document.getElementById('clientPipeSection')) return;
    var cfg = load();
    var sec = document.createElement('div');
    sec.id = 'clientPipeSection';
    sec.innerHTML = [
      '<h3 style="margin-top:18px">生图管线</h3>',
      '<div class="row"><label for="pipeMode">管线</label>',
      '<div class="row"><label for="pipeExec">执行位置</label><select id="pipeExec"><option value="local">直连本地 ComfyUI（默认）</option><option value="server">经服务端 ComfyUI 执行（/client/gen，插件转发）</option></select><span class="hint" style="color:var(--sub);font-size:var(--fs-xs)">仅影响执行位置：工作流始终由本机构造</span></div>',
      '  <select id="pipeMode"><option value="server">服务端（原逻辑）</option><option value="client">客户端 ComfyUI（本机）</option></select></div>',
      '<div class="row"><label for="pipeComfyUrl">ComfyUI 地址</label><input id="pipeComfyUrl" type="text" placeholder="http://127.0.0.1:8188" style="flex:1"></div>',
      '<div class="row"><label for="pipeModel">Checkpoint</label><input id="pipeModel" type="text" placeholder="model.safetensors" style="flex:1"><button type="button" class="btn ghost" id="pipeListModels">读取模型列表</button></div>',
      '<div class="row"><label for="pipeSampler">采样器</label><input id="pipeSampler" type="text" placeholder="euler" style="width:120px"><label for="pipeSteps" style="width:auto">步数</label><input id="pipeSteps" type="number" min="1" max="200" style="width:74px"><label for="pipeCfg" style="width:auto">CFG</label><input id="pipeCfg" type="number" min="0" max="30" step="0.5" style="width:74px"></div>',
      '<div class="row"><label></label><label style="width:auto"><input type="checkbox" id="pipeUpload"> 成品回传服务端登记（服务端只保存不推理）</label></div>',
      '<div class="row"><label for="pipeTimeout">等待超时(秒)</label><input id="pipeTimeout" type="number" min="10" max="3600" step="10" style="width:90px"><span class="hint" style="color:var(--sub);font-size:var(--fs-xs)">本地 ComfyUI 排队+执行的最长等待时间，大图/慢卡可调大</span></div>',
      '<div class="row" style="align-items:flex-start"><label for="pipeTemplate" style="padding-top:6px">工作流模板</label><textarea id="pipeTemplate" rows="3" placeholder="可选：粘贴 ComfyUI API 格式 JSON，用 __PROMPT__ / __SEED__ 等占位符；留空使用内置最小工作流" style="flex:1;min-height:64px;font:var(--fs-xs)/1.5 var(--font-mono);resize:vertical"></textarea></div>',
      '<div class="row"><label>服务端能力</label><span id="pipeServerCaps" style="color:var(--sub);font-size:var(--fs-xs)">检测中…</span></div>',
      '<div class="row appearance-actions"><label></label><button type="button" class="btn" id="pipeSave">保存管线配置（仅本机）</button><button type="button" class="btn ghost" id="pipeTest">测试 ComfyUI 连接</button><span id="pipeStatus" class="hint" role="status" aria-live="polite"></span></div>',
      '<div class="hint" style="color:var(--sub);font-size:var(--fs-xs);margin-bottom:12px">管线配置只保存在本机浏览器（localStorage），不上传账号；服务端只登记工作流快照与成品图。</div>'
    ].join('');
    pane.appendChild(sec);
    try { ensureModeBadge(); } catch (e) {}
    document.getElementById('pipeMode').value = cfg.mode;
    document.getElementById('pipeExec').value = cfg.clientExec || 'local';
    document.getElementById('pipeComfyUrl').value = cfg.comfyUrl;
    document.getElementById('pipeModel').value = cfg.model;
    document.getElementById('pipeSampler').value = cfg.sampler;
    document.getElementById('pipeSteps').value = cfg.steps;
    document.getElementById('pipeCfg').value = cfg.cfg;
    document.getElementById('pipeUpload').checked = !!cfg.uploadResult;
    document.getElementById('pipeTimeout').value = cfg.timeoutSec || 300;
    document.getElementById('pipeTemplate').value = (typeof cfg.workflowTemplate === 'string') ? cfg.workflowTemplate : '';
    // 探测服务端能力：/ui 返回 client_pipeline=true 说明桥接已支持客户端工作流登记（只提示，不影响本地设置）
    function probeServerCaps() {
      try {
        Promise.resolve(api('/ui')).then(function (ui) {
          var el = document.getElementById('pipeServerCaps');
          if (!el) return;
          el.textContent = (ui && ui.client_pipeline) ? '已支持客户端管线登记（/client/*）' : '未声明客户端管线能力（旧版桥接仍可使用纯本地模式）';
          el.title = '来自 /ui 的 client_pipeline 字段';
        }).catch(function () { var el = document.getElementById('pipeServerCaps'); if (el) el.textContent = '无法读取 /ui（不影响本地 ComfyUI 直连）'; });
      } catch (e) {}
    }
    probeServerCaps();
    document.getElementById('pipeSave').addEventListener('click', function () {
      var _tplRaw = (document.getElementById('pipeTemplate').value || '').trim();
      var _tplErr = '';
      if (_tplRaw) { try { var _t = JSON.parse(_tplRaw); if (!_t || typeof _t !== 'object' || Array.isArray(_t)) _tplErr = '工作流模板必须是 JSON 对象'; } catch (e) { _tplErr = '工作流模板不是合法 JSON：' + e.message; } }
      if (_tplErr) { document.getElementById('pipeStatus').textContent = _tplErr; toastSafe(_tplErr, 'err'); return; }
      save({ workflowTemplate: _tplRaw, clientExec: document.getElementById('pipeExec').value, mode: document.getElementById('pipeMode').value, comfyUrl: document.getElementById('pipeComfyUrl').value.trim() || DEFAULTS.comfyUrl, model: document.getElementById('pipeModel').value.trim(), sampler: document.getElementById('pipeSampler').value.trim() || 'euler', steps: Number(document.getElementById('pipeSteps').value) || 20, cfg: (function(){ var v = Number(document.getElementById('pipeCfg').value); return (document.getElementById('pipeCfg').value !== '' && isFinite(v)) ? v : 7; })(), uploadResult: !!document.getElementById('pipeUpload').checked, timeoutSec: Math.max(10, Number(document.getElementById('pipeTimeout').value) || 300) });
      document.getElementById('pipeStatus').textContent = '已保存到本机';
      try { ensureModeBadge(); } catch (e) {}
      probeServerCaps();
      toastSafe('生图管线配置已保存到本机', 'ok');
    });
    document.getElementById('pipeTest').addEventListener('click', async function () {
      var st = document.getElementById('pipeStatus'); st.textContent = '检测中…';
      var r = await pingComfy();
      st.textContent = r.ok ? 'ComfyUI 已连接（' + r.device + '）' : '连接失败：' + r.error;
    });
    document.getElementById('pipeListModels').addEventListener('click', async function () {
      var st = document.getElementById('pipeStatus'); st.textContent = '读取模型列表…';
      var arr = await listCheckpoints();
      if (!arr.length) { st.textContent = '未读取到模型（请确认 ComfyUI 已启动且有 Checkpoint）'; return; }
      document.getElementById('pipeModel').value = arr[0];
      st.textContent = '发现 ' + arr.length + ' 个模型，已填入第一个：' + arr[0];
    });
  }
  // ---- 本地成品保存按钮：若预览区当前展示的是客户端成品（data URL）且没有保存按钮，则补一个（例如从图库缩略图重新点开时） ----
  function ensureLocalSaveBtn() {
    var stage = document.getElementById('stage');
    var meta = document.getElementById('meta');
    if (!stage || !meta) return;
    var im = stage.querySelector('img');
    if (!im) return;
    var src = String(im.getAttribute('src') || '');
    if (src.indexOf('data:') !== 0 && src.indexOf('blob:') !== 0) return;
    if (meta.querySelector('.client-save-btn')) return;
    var name = 'cangqiong_comfy_' + Date.now() + '.png';
    var th = document.querySelector('#gallery img[data-client-src]');
    if (th && th.dataset.clientSrc) name = String(th.dataset.clientSrc);
    var sb = document.createElement('button');
    sb.type = 'button'; sb.className = 'btn ghost client-save-btn';
    sb.textContent = '保存到本机'; sb.title = '把本地 ComfyUI 成品保存到本机（不经过服务端）';
    sb.style.cssText = 'margin-left:10px;padding:2px 10px;font-size:12px';
    sb.onclick = function () { if (typeof window.saveLocalImage === 'function') window.saveLocalImage(src, name); };
    meta.appendChild(sb);
  }

  // ---- 顶栏管线徽标：客户端 ComfyUI 模式时显示「本地 ComfyUI」，让用户一眼知道生成不经过服务端 ----
  function ensureModeBadge() {
    var bar = document.querySelector('.topbar');
    if (!bar) return;
    var b = document.getElementById('pipeBadge');
    if (!b) {
      b = document.createElement('span');
      b.id = 'pipeBadge';
      b.className = 'badge pipe-badge';
      b.title = '当前生图管线（点击进入设置）';
      b.textContent = '本地 ComfyUI';
      b.style.display = 'none';
      b.addEventListener('click', function () { try { switchTab('settings'); } catch (e) {} });
      var ver = document.getElementById('appVer');
      if (ver && ver.parentNode) ver.parentNode.insertBefore(b, ver); else bar.appendChild(b);
    }
    // 徽标文案随执行位置变化：直连本地 / 经服务端（/client/gen）；服务端模式下不显示「本地」以免误导
    var _c = load();
    if (enabled()) {
      if (_c.clientExec === 'server') { b.textContent = '服务端 ComfyUI'; b.title = '当前生图管线：经服务端 ComfyUI 执行（/client/gen，插件转发），点击进入设置'; }
      else { b.textContent = '本地 ComfyUI'; b.title = '当前生图管线：直连本地 ComfyUI，点击进入设置'; }
    }
    b.style.display = enabled() ? '' : 'none';
  }
  window.addEventListener('storage', function () { try { ensureModeBadge(); } catch (e) {} });
  ensureModeBadge();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ensureSettingsUI); else ensureSettingsUI();

  window.CQClientPipeline = { load: load, save: save, enabled: enabled, generate: generate, interrupt: interrupt, buildWorkflow: buildWorkflow, uploadReference: uploadReference, pingComfy: pingComfy, listCheckpoints: listCheckpoints, DEFAULTS: DEFAULTS, LS_KEY: LS };
})();

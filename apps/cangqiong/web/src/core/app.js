

window.addEventListener('error', function(ev){
  var m = (ev && ev.message) ? ev.message : 'error';
  document.title = 'JSERR: ' + String(m).slice(0, 80);
});
window.addEventListener('unhandledrejection', function(ev){
  document.title = 'JSERR-reject: ' + String((ev.reason && ev.reason.message) || ev.reason).slice(0, 80);
});

// ---------- 后端：本机优先，否则远端 ----------
const LOCAL_BASE  = "http://127.0.0.1:1211";
// 网页端通过任意已绑定的子域名访问时，API 跟随当前站点；桌面端 file:// 仍回退到原主站。
// Android 端：页面由 WebView 以 https://appassets.androidplatform.net 加载（origin 是 asset 域而不是后端），
// 此时同样回退到内置远端；若用户在「设置 → 服务器」保存了自定义后端，Android 桥会提前写入 window.__CQ_REMOTE_BASE__。
function resolveRemoteBase(){
  try{
    if (window.__CQ_REMOTE_BASE__) return String(window.__CQ_REMOTE_BASE__).replace(/\/+$/, '');
    var p = location.protocol, h = location.hostname || '';
    if ((p === "http:" || p === "https:") && h && h !== "appassets.androidplatform.net") return location.origin;
  }catch(e){}
  return "https://longjiang.cqjh-art-lj.top";
}
const REMOTE_BASE = resolveRemoteBase();
// 桌面端：app.py 不把令牌写入临时 HTML，而是放在 URL 片段 #token=… 中由这里读取
// 网页端：bridge.py 仍会在服务端把占位符替换为真实令牌
const TOKEN = (function(){
  var t = "__TOKEN__";
  if (t.indexOf("__") === 0 && t.slice(-2) === "__"){
    try{ var m = /[#&]token=([^&]+)/.exec(location.hash || ""); return m ? decodeURIComponent(m[1]) : ""; }catch(e){ return ""; }
  }
  return t;
})();
const NOTICE = "很抱歉，舟叶暂时无法做到全天候开启龙江，请联系舟叶开启 QQ:3589697324";
let BASE = REMOTE_BASE;

async function _probeLocal(){
  // 每次启动都重新探测本机桥接：localStorage 只记录上次结果用于日志与排序，绝不作为“粘滞”依据
  try{
    const ctl = new AbortController();
    const t = setTimeout(()=>ctl.abort(), 900);
    const r = await fetch(LOCAL_BASE + "/health", {signal: ctl.signal, cache:'no-store'});
    clearTimeout(t);
    if (r.ok){
      BASE = LOCAL_BASE;
      try{ localStorage.setItem('backendChoice','local'); }catch(e){}
      return "local";
    }
  }catch(e){}
  BASE = REMOTE_BASE;
  try{ localStorage.setItem('backendChoice','remote'); }catch(e){}
  return "remote";
}
async function pickBackend(){ return await _probeLocal(); }
async function recheckBackend(){
  const prev = BASE;
  const where = await _probeLocal();
  if (BASE !== prev){ logLine('已切换后端：' + (where==='local' ? '本机 127.0.0.1:1211' : '舟叶远端设备'), 'ok'); }
  return where;
}

const $ = id => document.getElementById(id);
const S = {
  manifest:null, cases:[], step:'cases',   // cases | models | log
  caseSel:null, modelSel:null,
  since: Date.now()/1000, online:false, pending:0,
  logs:[], gallery:[], llm:true, lastGen:null
};

// ---------- 通用请求 ----------
async function api(path, body){
  const opt = body ? {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)} : {method:'GET'};
  opt.headers = Object.assign({'X-Bot-Token':TOKEN}, opt.headers || {});
  opt.headers = Object.assign({}, (opt && opt.headers) || {}, authHeaders());
  const r = await fetch(BASE + path, Object.assign({cache:'no-store'}, opt));
  if (!r.ok){
    let m = 'HTTP ' + r.status;
    try{ const j = await r.json(); m = j.message || j.error || m; }catch(e){}
    throw new Error(m);
  }
  return r.json();
}

// ---------- 日志 ----------
let LAST_LOG = {text: "", t: 0};
function logLine(text, cls){
  const now = Date.now();
  if (cls === undefined && text === LAST_LOG.text && now - LAST_LOG.t < 1500) return;
  LAST_LOG = {text: text, t: now};
  S.logs.push({t:new Date().toLocaleTimeString(), text, cls});
  if (S.logs.length > 400) S.logs.shift();
  const line = `[${S.logs[S.logs.length-1].t}] ${text}`;
  const box = document.querySelector('#rail .log-body');
  if (box){
    const d = document.createElement('div');
    if (cls) d.className = 'l-' + cls;
    d.textContent = line;
    box.appendChild(d);
    box.scrollTop = box.scrollHeight;
  }
  document.querySelectorAll('.media-log').forEach(mlog => {
    if (mlog.offsetParent === null) return;
    const md = document.createElement('div');
    if (cls) md.className = 'l-' + cls;
    md.textContent = line;
    mlog.appendChild(md);
    mlog.scrollTop = mlog.scrollHeight;
  });
}

// ---------- 左侧轨动画 ----------
function slideTo(step){
  const rail = $('rail');
  const cur = rail.querySelector('.rail-panel');
  S.step = step;
  const next = buildRail(step);
  next.classList.add('rail-panel','enter');
  rail.appendChild(next);
  requestAnimationFrame(()=>{
    if (cur) cur.classList.add('leave');
    next.classList.remove('enter');
    next.classList.add('active');
  });
  setTimeout(()=>{ if (cur && cur.parentNode) cur.remove(); }, 320);
}

async function syncCaseRankings(display){
  try{
    var r = await authApi('/rankings/models?case=' + encodeURIComponent(display), {}, 'GET');
    var arr = (r && r.models) || [];
    if (!arr.length) return false;
    var disp = Number(display);
    if (!COMBOS[disp]) COMBOS[disp] = [];
    var combos = COMBOS[disp];
    var oldComboNames = combos.map(function(x){ return String(x.name || ''); });
    var builtinIds = {};
    var keepDynamic = {};
    arr.forEach(function(e){
      var id = String((e && e.id) || '');
      var mm = id.match(/^(\d+):c:(\d+)$/);
      if (!mm || Number(mm[1]) !== disp) return;
      var idx = Number(mm[2]);
      var cb = combos[idx];
      if (!cb) return;
      var oldName = String(cb.name || '');
      cb.id = id;
      if (e.name) cb.name = String(e.name);
      if (e.rank !== undefined && e.rank !== null && !isNaN(Number(e.rank))) cb.rank = Number(e.rank);
      if (e.desc !== undefined) cb.desc = String(e.desc || '');
      if (e.loras) cb.loras = String(e.loras);
      builtinIds[id] = true;
      try{
        if (S.modelSel && S.modelSel.combo && S.modelSel.name === oldName){
          S.modelSel.name = cb.name;
          S.modelSel.loras = cb.loras;
        }
      }catch(_){}
    });
    // 额外组合：通过“添加插件”新增、改成分类“组合”并填了 LoRA 的条目（id 不是 :c: 形式）。
    arr.forEach(function(e){
      var id = String((e && e.id) || '');
      if (builtinIds[id]) return;
      if ((e.category || '单一') !== '组合') return;
      var loras = String(e.loras || '').trim();
      if (!loras) return;
      var cb2 = null;
      for (var k=0; k<combos.length; k++){
        if (combos[k] && combos[k]._dynamic && String(combos[k].id) === id){ cb2 = combos[k]; break; }
      }
      if (!cb2){
        cb2 = {id: id, _dynamic: true, name: e.name || id, rank: e.rank || 99, desc: e.desc || '', loras: loras};
        combos.push(cb2);
      } else {
        var oldName2 = String(cb2.name || '');
        if (e.name) cb2.name = String(e.name);
        if (e.rank !== undefined && e.rank !== null && !isNaN(Number(e.rank))) cb2.rank = Number(e.rank);
        if (e.desc !== undefined) cb2.desc = String(e.desc || '');
        cb2.loras = loras;
        try{
          if (S.modelSel && S.modelSel.combo && S.modelSel.name === oldName2){
            S.modelSel.name = cb2.name;
            S.modelSel.loras = cb2.loras;
          }
        }catch(_){}
      }
      keepDynamic[id] = true;
    });
    for (var ci=combos.length-1; ci>=0; ci--){
      var cbo = combos[ci];
      if (cbo && cbo._dynamic && !keepDynamic[String(cbo.id)]) combos.splice(ci,1);
    }
    var c = (S.cases || []).find(function(x){ return String(x.display) === String(display); });
    if (c){
      var singles = arr.filter(function(e){
        var id = String((e && e.id) || '');
        return !/:c:\d+$/.test(id) && (e.category || '单一') !== '组合' && String(e.model || '').trim();
      });
      singles.sort(function(a,b){ return (Number(a.rank)||999) - (Number(b.rank)||999); });
      if (singles.length){
        var listed = singles.map(function(e){ return String(e.model).trim(); });
        var curComboNames = combos.map(function(x){ return String(x.name || ''); });
        var extras = (c.models || []).filter(function(m){
          var mm = String(m);
          return listed.indexOf(mm) < 0 && oldComboNames.indexOf(mm) < 0 && curComboNames.indexOf(mm) < 0;
        });
        c.models = listed.concat(extras);
      }
    }
    return true;
  }catch(e){ return false; }
}
async function syncAllRankings(){
  var cases = S.cases || [];
  for (var i=0; i<cases.length; i++){
    try{ await syncCaseRankings(cases[i].display); }catch(e){}
  }
}
var _railCategoryLock = false;
var _applyingSelection = false;
function buildRail(step){
  const p = document.createElement('div');
  p.className = 'rail-panel active';
  if (step === 'cases'){
    p.innerHTML = '<div class="rail-title">选择类别</div>';
    const scroll = document.createElement('div'); scroll.className='rail-scroll';
    S.cases.forEach(c=>{
      const b = document.createElement('div');
      b.className = 'rail-btn';
      b.innerHTML = `<div class="no">${esc(c.label || c.display)}</div><div class="t"><b>${esc(c.name)}</b><span>${esc(c.intro||'')}</span></div>`;
      b.onclick = async ()=>{
        if (_railCategoryLock) return;
        _railCategoryLock = true;
        S.caseSel = c; S.modelSel = null;
        try{ await syncCaseRankings(c.display); slideTo('models'); }
        finally{ setTimeout(function(){ _railCategoryLock = false; }, 420); }
      };
      scroll.appendChild(b);
    });
    p.appendChild(scroll);
    return p;
  }
  if (step === 'models'){
    const c = S.caseSel;
    p.innerHTML = `<div class="rail-title">${esc(c ? c.name : '')}</div>`;
    const scroll = document.createElement('div'); scroll.className='rail-scroll';
    // 组合（单选，选它就清空普通多选；按模型质量排行里保存的 rank 排序显示）
    ((c && COMBOS[c.display]) || []).slice().sort(function(a,b){ return (Number(a.rank)||999) - (Number(b.rank)||999); }).forEach(cb=>{
      const b = document.createElement('div');
      b.className = 'rail-btn model combo' + (S.modelSel && S.modelSel.combo && S.modelSel.name === cb.name ? ' sel' : '');
      b.innerHTML = `<div class="no">★</div><div class="t"><b>${esc(cb.name)}</b><span>组合排名${cb.rank} · 单选</span></div>`;
      b.onclick = ()=>{ MULTI = []; S.modelSel = {combo:true, name:cb.name, loras:cb.loras, index:0}; refreshModelSel(); };
      scroll.appendChild(b);
    });
    // 普通模型（可多选；KREA 类别会叠加成 LoRA 链）
    // 推荐组合已经在上面以 ★ 卡片显示，普通列表里要排除同名条目，避免重复。
    const _comboNames = new Set(((c && COMBOS[c.display]) || []).map(cb => cb.name));
    const _plainModels = (c && c.models || []).filter(m => !_comboNames.has(String(m).split(' [')[0]));
    _plainModels.forEach((m,i)=>{
      const nm = String(m).split(' [')[0];
      const b = document.createElement('div');
      const on = MULTI.includes(nm) || (S.modelSel && !S.modelSel.combo && S.modelSel.name === nm);
      b.className = 'rail-btn model' + (on ? ' sel' : '');
      b.innerHTML = `<div class="no">${i+1}</div><div class="t"><b>${esc(nm)}</b><span>排名 ${i+1} · 可多选</span></div>`;
      b.onclick = ()=>{
        S.modelSel = null;
        const k = MULTI.indexOf(nm);
        if (k >= 0) MULTI.splice(k, 1); else MULTI.push(nm);
        refreshModelSel();
      };
      scroll.appendChild(b);
    });
    if (!_plainModels.length && !((c && COMBOS[c.display]) || []).length){
      const empty = document.createElement('div');
      empty.className='hint'; empty.textContent='该类别没有可选模型';
      scroll.appendChild(empty);
    }
    p.appendChild(scroll);

    
        
        const foot = document.createElement('div'); foot.className='rail-foot';
    const back = document.createElement('button');
    back.className='btn ghost'; back.textContent='上一步';
    back.onclick = ()=>{ S.caseSel = null; S.modelSel = null; slideTo('cases'); };
    const ok = document.createElement('button');
    ok.className='btn'; ok.textContent='确定';
    ok.onclick = async ()=>{
      if (!S.modelSel && !MULTI.length){ logLine('先选一个模型（可多选）', 'warn'); return; }
      if (_applyingSelection) return;
      ok.disabled = true;
      try{ await applySelection(); slideTo('log'); }
      finally{ try{ ok.disabled = false; }catch(e){} }
    };
    foot.appendChild(back); foot.appendChild(ok);
    p.appendChild(foot);
    return p;
  }
  // 日志视图
  p.innerHTML = `
    <div class="log-panel">
      <div class="log-head">
        <span>日志</span><span class="spacer"></span>
        <button class="btn ghost" id="railLogPick" style="font-size:var(--fs-xs);padding:2px 8px">选择模型</button>
        <span class="hint" id="railSel"></span>
      </div>
      <div class="log-body" id="logBody"></div>
      <div class="log-foot"><button class="btn ghost" id="railLogBack">上一步</button></div>
    </div>`;
  const box = p.querySelector('#logBody');
  S.logs.forEach(l=>{
    const d = document.createElement('div');
    if (l.cls) d.className = 'l-' + l.cls;
    d.textContent = `[${l.t}] ${l.text}`;
    box.appendChild(d);
  });
  box.scrollTop = box.scrollHeight;
  const sel = p.querySelector('#railSel');
  if (sel && S.caseSel) sel.textContent = `${S.caseSel.label || S.caseSel.display} · ${S.modelSel ? S.modelSel.name : ''}`;
  const back = p.querySelector('#railLogBack');
  if (back) back.onclick = ()=>{ S.modelSel = null; slideTo('models'); };
  const pick = p.querySelector('#railLogPick');
  if (pick) pick.onclick = ()=>{ slideTo('models'); };   // 保留已选模型，只回到选择页
  return p;
}

function refreshModelSel(){
  document.querySelectorAll('#rail .rail-btn.model').forEach(b=>{
    const nm = b.querySelector('.t b').textContent;
    const isCombo = b.classList.contains('combo');
    let on;
    if (isCombo) on = S.modelSel && S.modelSel.combo && S.modelSel.name === nm;
    else on = MULTI.includes(nm);
    b.classList.toggle('sel', !!on);
  });
}


async function applyMulti(c, names, quiet){
  // KREA：多选 LoRA 叠加；其它类别只取第一个
  if (Number(c.display) === 4){
    const loras = names.map(n => n.replace(/\.safetensors$/i, '') + ':0.6').join(', ');
    await api('/set_loras', {loras});
    if (!quiet) logLine('多选 LoRA 已叠加（' + names.length + ' 个）：' + names.join(' / '), 'ok');
    return;
  }
  const first = names[0];
  await api('/select_model', {case:c.display, index:0, model:first});
  if (names.length > 1 && !quiet) logLine('该类别仅支持单模型，已使用：' + first, 'warn');
}

async function applySelection(){
  if (_applyingSelection) return;
  _applyingSelection = true;
  const c = S.caseSel;
  try{
    await api('/select_case', {case:c.display});
    let _picked = '';
    if (S.modelSel && S.modelSel.combo){
      await api('/set_loras', {loras: S.modelSel.loras});
      if (S.modelSel.base) await api('/select_model', {case:c.display, index:0, model:S.modelSel.base});
      _picked = S.modelSel.name;
    } else if (MULTI.length){
      await applyMulti(c, MULTI, true);
      _picked = MULTI.join(' + ');
    }
    await api('/llm', {enabled: $('llmSw').checked});
    logLine(`已选择：${c.display} · ${c.name} / ${_picked || '（未选）'}`, 'ok');
  }catch(e){ logLine('选择失败：'+e.message, 'err'); }
  finally{ _applyingSelection = false; }
}

// ---------- 生成 ----------
async function generate(){
  // 客户端 ComfyUI 管线（可选）：若在「设置 → 生图管线」里启用了本地 ComfyUI，则工作流在浏览器/本机完成，
  // 服务端只负责接收成品与工作流快照；未启用时保持原有服务端生成逻辑不变。
  if (typeof window.CQClientPipeline !== 'undefined' && window.CQClientPipeline.enabled && window.CQClientPipeline.enabled()){
    return await window.CQClientPipeline.generate({ useI2I: (document.body.classList.contains('i2i-mode') && !!i2iImage), wantI2I: document.body.classList.contains('i2i-mode'), i2iImage: i2iImage });
  }
  if (!S.caseSel || (!S.modelSel && !MULTI.length)){ logLine('先在左边选类别和模型', 'warn'); return; }
  const _selName = (S.modelSel && S.modelSel.name) ? S.modelSel.name : MULTI.join(' + ');
  let pos = $('pos').value.trim();
  if (!pos){ logLine('请先写正向提示词', 'warn'); return; }
  S.lastGen = { prompt: pos, model: ((S.caseSel.label || S.caseSel.display) + ' · ' + _selName), case: S.caseSel.display, file: '', ts: Date.now(),
    width: +$('w').value || 768, height: +$('h').value || 1024,
    steps: +(document.getElementById('stepRange') ? document.getElementById('stepRange').value : 0) || 0,
    tier: +(document.getElementById('levelRange') ? document.getElementById('levelRange').value : 0) || 0 };
  const _i2iBox = $('i2iBox');
  const _i2iTab = !!(_i2iBox && !_i2iBox.hidden && _i2iBox.style.display !== 'none');
  if (_i2iTab && !i2iImage){
    logLine('图生图还没有选择参考图，请先上传参考图', 'warn');
    cqAlert('图生图还没有选择参考图：请先上传参考图，或切回「文生图」再生成');
    return;
  }
  const useI2I = !!(_i2iTab && i2iImage);
  const _i2iDnEl = document.getElementById('denoise');
  const _i2iDnVal = _i2iDnEl ? parseFloat(_i2iDnEl.value) : 0.55;
  if (S.lastGen){ S.lastGen.ref = useI2I ? i2iImage : ''; S.lastGen.denoise = useI2I ? _i2iDnVal : 0; }
  $('genBtn').disabled = true;
  S.pending++;
  $('stage').innerHTML = '<div class="placeholder">生成中…（左侧日志有实时进度）</div>';
  $('meta').innerHTML = '';
  try{
    const w = +$('w').value || 768, h = +$('h').value || 1024;
    await api('/res', {width:w, height:h});
    await api('/select_case', {case:S.caseSel.display});
    if (S.modelSel && S.modelSel.combo){
      await api('/set_loras', {loras: S.modelSel.loras});
      if (S.modelSel.base) await api('/select_model', {case:S.caseSel.display, index:0, model:S.modelSel.base});
    } else if (MULTI.length){
      await applyMulti(S.caseSel, MULTI);
    }
    await api('/llm', {enabled: $('llmSw').checked});
    const seed = $('seed').value.trim();
    if (S.modelSel && S.modelSel.combo && S.modelSel.trigger && String(pos).indexOf(S.modelSel.trigger) < 0) pos = S.modelSel.trigger + ', ' + pos;
    let text = '正向提示词：' + pos;
    const neg = $('neg').value.trim();
    if (S.lastGen) S.lastGen.negative = neg;
    if (neg) text += ' 反向提示词：' + neg;
    if (seed) text += ' 种子：' + seed;
    let r;
    if (useI2I){
      logLine('图生图提交（参考图已就绪）', 'ok');
      r = await api('/i2i', {
        image: i2iImage, prompt: pos, negative: neg,
        width: Math.round(w/16)*16, height: Math.round(h/16)*16,
        denoise: (function(){ var _d = document.getElementById('denoise'); return _d ? parseFloat(_d.value) : 0.55; })()
      });
    } else {
      r = await api('/gen', {text});
    }
    logLine('已入队 ' + (r.cmd_id || ''), 'ok');
    setLiveProgress('⏳ 已入队，等待 GPU…', false);
    updateStopBtn();
  }catch(e){
    S.pending = Math.max(0, S.pending - 1);
    $('genBtn').disabled = false;
    const _em = String((e && e.message) || e || '');
    const _friendly = /Failed to fetch|NetworkError|Load failed|network/i.test(_em)
      ? '网络中断或上传超时（参考图已自动压缩，可直接重试）'
      : _em;
    logLine('提交失败：' + _friendly + (_friendly !== _em ? (' [' + _em + ']') : ''), 'err');
    $('stage').innerHTML = '<div class="placeholder">提交失败<br>' + _friendly + '</div>';
  }
}

// ---------- 轮询 ----------
let POLL_STARTED = false;
let LAST_PROG_SYNC = 0;
async function poll(){
  if (POLL_STARTED) return;
  POLL_STARTED = true;
  setInterval(async ()=>{
    try{
      const r = await api('/out?since=' + S.since + '&cid=' + POLL_CID);
      if (r.since) S.since = r.since;
      for (const it of (r.items || [])){
        if (it.kind === 'gen_progress'){ logLine(it.text || ''); setLiveProgress('⏳ ' + (it.text || ''), false); }
        else if (it.kind === 'gen_done'){
          S.pending = Math.max(0, S.pending - 1);
          $('genBtn').disabled = false;
          for (const f of (it.images || [])) showImage(f);
          if (it.images && it.images.length && S.lastGen){ S.lastGen.file = it.images[it.images.length - 1]; }
          for (const f of (it.videos || [])) showVideo(f);
          for (const f of (it.audios || [])) showAudio(f);
          logLine('生成完成', 'ok');
          updateStopBtn();
          setLiveProgress('✅ 生成完成（' + new Date().toLocaleTimeString() + '）', true);
          setTimeout(()=>{ setLiveProgress(''); }, 6000);
        } else if (it.kind === 'client_done'){
          S.pending = Math.max(0, S.pending - 1);
          $('genBtn').disabled = false;
          for (const f of (it.images || [])) showImage(f);
          if (it.images && it.images.length && S.lastGen){ S.lastGen.file = it.images[it.images.length - 1]; }
          logLine('本地 ComfyUI 生成完成' + (it.text ? '：' + it.text : ''), 'ok');
          updateStopBtn();
          setLiveProgress('✅ 本地 ComfyUI 生成完成（' + new Date().toLocaleTimeString() + '）', true);
          setTimeout(()=>{ setLiveProgress(''); }, 6000);
        } else if (it.kind === 'gen_error'){
          S.pending = Math.max(0, S.pending - 1);
          $('genBtn').disabled = false;
          logLine('生成失败：' + (it.text || ''), 'err');
          updateStopBtn();
          setLiveProgress('❌ 生成失败', true);
          $('stage').innerHTML = '<div class="placeholder">生成失败<br>' + esc(it.text || '') + '</div>';
        }
      }
      setOnline(true);
      // 每 4 秒同步一次服务端是否在生成 → 决定停止按钮是否显示
      if (Date.now() - LAST_PROG_SYNC > 4000){
        LAST_PROG_SYNC = Date.now();
        try{
          const p = await api('/progress');
          if (p && (p.status === 'running' || (p.pending || 0) > 0)){
            S.pending = Math.max(S.pending, 1);
          }
          updateStopBtn();
        }catch(e){}
      }
    }catch(e){ setOnline(false); }
  }, (BASE === REMOTE_BASE ? 2600 : 1500));
}

function setOnline(on){
  S.online = on;
  $('dot').className = 'dot ' + (on ? 'on' : 'off');
  $('conn').textContent = on ? '服务在线' : '离线';
}

const SEEN_IMAGES = new Set();
function showImage(file, force){
  if (!force && SEEN_IMAGES.has(file)) return;
  SEEN_IMAGES.add(file);
  const url = BASE + '/image/' + file + '?token=' + encodeURIComponent(TOKEN) + '&thumb=1&w=1024';
  $('stage').innerHTML = '';
  const img = document.createElement('img'); img.src = url;
  $('stage').appendChild(img);
  $('meta').innerHTML = '';
  const name = document.createElement('span'); name.textContent = file; $('meta').appendChild(name);
  const btn = document.createElement('button');
  btn.className = 'btn ghost';
  btn.textContent = '保存';
  btn.style.marginLeft = '10px';
  btn.style.padding = '2px 10px';
  btn.style.fontSize = '12px';
  btn.onclick = ()=> saveImage(file);
  $('meta').appendChild(btn);
  const th = document.createElement('img'); th.src = thumbUrl(file); th.loading='lazy'; th.title = file; th.onclick = ()=>showImage(file, true);
  $('gallery').prepend(th);
}

// ---------- 透明度 ----------
const THEME_KEY = 'cangqiong.theme.v1';
function applyTheme(theme){
  theme = theme === 'lihua' ? 'lihua' : 'default';
  if (theme === 'lihua') document.documentElement.setAttribute('data-theme', 'lihua');
  else document.documentElement.removeAttribute('data-theme');
  try{ localStorage.setItem(THEME_KEY, theme); }catch(e){}
  const sel = document.getElementById('themeSel');
  if (sel) sel.value = theme;
}

function applyAlpha(v){
  v = Math.max(0, Math.min(100, Number(v)||0));
  $('alphaRange').value = v; $('alphaNum').value = v;
  document.documentElement.style.setProperty('--bg-alpha', (v/100).toFixed(2));
  localStorage.setItem('bgAlpha', String(v));
}
function applyCard(v){
  v = Math.max(0, Math.min(100, Number(v)||0));
  $('cardRange').value = v; $('cardNum').value = v;
  document.documentElement.style.setProperty('--card-alpha', (v/100).toFixed(2));
  localStorage.setItem('cardAlpha', String(v));
}


// ---------- 文字不透明度 / 字体颜色 ----------
function applyText(v){
  v = Math.max(0, Math.min(100, Number(v)||0));
  $('textRange').value = v; $('textNum').value = v;
  document.documentElement.style.setProperty('--text-alpha-pct', v + '%');
  localStorage.setItem('textAlpha', String(v));
}

let FONT_DEFAULT = '#ffffff';
let FONT_COLOR = '#ffffff';
let FONT_CTX = null;
let FONT_DRAGGING = false;

function rgbToHex(r,g,b){
  return '#' + [r,g,b].map(v=>{
    v = Math.max(0, Math.min(255, Math.round(Number(v)||0)));
    return v.toString(16).padStart(2,'0');
  }).join('');
}
function hexToRgb(hex){
  let h = String(hex||'').trim().replace('#','');
  if (h.length === 3) h = h.split('').map(c=>c+c).join('');
  if (!/^[0-9a-f]{6}$/i.test(h)) return null;
  return [parseInt(h.slice(0,2),16), parseInt(h.slice(2,4),16), parseInt(h.slice(4,6),16)];
}
function rgbToHsl(r,g,b){
  r/=255; g/=255; b/=255;
  const max=Math.max(r,g,b), min=Math.min(r,g,b);
  let h=0; const l=(max+min)/2;
  if (max !== min){
    const d=max-min;
    const s = l > .5 ? d/(2-max-min) : d/(max+min);
    switch(max){
      case r: h=(g-b)/d + (g<b?6:0); break;
      case g: h=(b-r)/d + 2; break;
      default: h=(r-g)/d + 4;
    }
    h *= 60;
  }
  return {h:h, l:l};
}
function defaultFontColor(){ return '#ffffff'; }
function placeFontDot(hex){
  const rgb = hexToRgb(hex), dot = $('fontColorDot');
  if (!rgb || !dot) return;
  const hsl = rgbToHsl(rgb[0],rgb[1],rgb[2]);
  const x = Math.max(0.02, Math.min(0.98, hsl.h/360));
  const y = Math.max(0.02, Math.min(0.98, 1 - hsl.l));
  dot.style.left = (x*100).toFixed(2) + '%';
  dot.style.top  = (y*100).toFixed(2) + '%';
  dot.style.background = hex;
}
function updateFontMeta(hex){
  const sw = $('fontColorSwatch'); if (sw) sw.style.background = hex;
  const hx = $('fontColorHex'); if (hx) hx.textContent = String(hex).toUpperCase();
  const rgb = hexToRgb(hex);
  if (rgb){
    const _r=$('fontColorR'), _g=$('fontColorG'), _b=$('fontColorB');
    if (_r) _r.value = rgb[0]; if (_g) _g.value = rgb[1]; if (_b) _b.value = rgb[2];
  }

  const dot = $('fontColorDot'); if (dot) dot.style.background = hex;
}
function setFontColor(hex, persist, pos){
  const rgb = hexToRgb(hex);
  if (!rgb) return;
  hex = rgbToHex(rgb[0],rgb[1],rgb[2]);
  FONT_COLOR = hex;
  document.documentElement.style.setProperty('--user-font-color', hex);
  document.body.classList.add('font-custom');
  updateFontMeta(hex);
  if (pos){
    const dot = $('fontColorDot');
    if (dot){
      const px = Math.max(0.02, Math.min(0.98, Number(pos.x) || 0));
      const py = Math.max(0.02, Math.min(0.98, Number(pos.y) || 0));
      dot.style.left=(px*100).toFixed(2)+'%'; dot.style.top=(py*100).toFixed(2)+'%';
    }
  } else {
    placeFontDot(hex);
  }
  if (persist) { try{ localStorage.setItem('fontColor', hex); }catch(e){} }
}

function applyFontColorRGB(){
  function _c(id){ const el=$(id); const v=parseInt(el && el.value, 10); return isNaN(v) ? 0 : Math.max(0, Math.min(255, v)); }
  setFontColor(rgbToHex(_c('fontColorR'), _c('fontColorG'), _c('fontColorB')), true);
}

function clearFontColor(persist){
  FONT_COLOR = FONT_DEFAULT;
  document.body.classList.remove('font-custom');
  document.documentElement.style.setProperty('--user-font-color', FONT_DEFAULT);
  updateFontMeta(FONT_DEFAULT);
  placeFontDot(FONT_DEFAULT);
  if (persist) { try{ localStorage.removeItem('fontColor'); }catch(e){} }
}
function drawFontPicker(){
  const bar = $('fontColorBar'), canvas = $('fontColorCanvas');
  if (!bar || !canvas) return;
  const w = bar.clientWidth, h = bar.clientHeight;
  if (w < 2 || h < 2) return;
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const g = ctx.createLinearGradient(0,0,w,0);
  g.addColorStop(0,'#ff0000'); g.addColorStop(1/6,'#ffff00'); g.addColorStop(2/6,'#00ff00');
  g.addColorStop(3/6,'#00ffff'); g.addColorStop(4/6,'#0000ff'); g.addColorStop(5/6,'#ff00ff'); g.addColorStop(1,'#ff0000');
  ctx.fillStyle = g; ctx.fillRect(0,0,w,h);
  const gw = ctx.createLinearGradient(0,0,0,h/2);
  gw.addColorStop(0,'#ffffff'); gw.addColorStop(1,'rgba(255,255,255,0)');
  ctx.fillStyle = gw; ctx.fillRect(0,0,w,h/2);
  const gb = ctx.createLinearGradient(0,h/2,0,h);
  gb.addColorStop(0,'rgba(0,0,0,0)'); gb.addColorStop(1,'#000000');
  ctx.fillStyle = gb; ctx.fillRect(0,h/2,w,h/2);
  FONT_CTX = ctx;
}
function pickFontColor(clientX, clientY){
  const bar = $('fontColorBar'), canvas = $('fontColorCanvas'), ctx = FONT_CTX;
  if (!bar || !canvas || !ctx) return;
  const rect = canvas.getBoundingClientRect();
  if (rect.width < 1 || rect.height < 1) return;
  const fx = Math.max(0, Math.min(1, (clientX - rect.left)/rect.width));
  const fy = Math.max(0, Math.min(1, (clientY - rect.top)/rect.height));
  let px;
  try{
    px = ctx.getImageData(Math.min(canvas.width-1, Math.floor(fx*canvas.width)),
                          Math.min(canvas.height-1, Math.floor(fy*canvas.height)), 1, 1).data;
  }catch(e){ return; }
  setFontColor(rgbToHex(px[0],px[1],px[2]), true, {x:fx, y:fy});
}
function initFontPicker(){
  FONT_DEFAULT = defaultFontColor();
  FONT_COLOR = FONT_DEFAULT;
  const bar = $('fontColorBar'), canvas = $('fontColorCanvas');
  if (!bar || !canvas) return;
  let saved = null;
  try{ saved = localStorage.getItem('fontColor'); }catch(e){}
  if (saved && hexToRgb(saved)) setFontColor(saved, false);
  else setFontColor(FONT_DEFAULT, false);
  const down = (e)=>{
    FONT_DRAGGING = true;
    if (bar.setPointerCapture){ try{ bar.setPointerCapture(e.pointerId); }catch(_e){} }
    pickFontColor(e.clientX, e.clientY);
    e.preventDefault();
  };
  const move = (e)=>{
    if (FONT_DRAGGING){ pickFontColor(e.clientX, e.clientY); e.preventDefault(); }
  };
  const up = ()=>{ FONT_DRAGGING = false; };
  bar.addEventListener('pointerdown', down);
  bar.addEventListener('pointermove', move);
  bar.addEventListener('pointerup', up);
  bar.addEventListener('pointercancel', up);
  bar.addEventListener('lostpointercapture', up);
  if (window.ResizeObserver){
    try{ new ResizeObserver(()=>drawFontPicker()).observe(bar); }catch(e){}
  }
  drawFontPicker();
}
function resetAppearance(){
  applyAlpha(15); applyCard(30); applyText(100);
  setFontColor(FONT_DEFAULT, true);
  drawFontPicker();
}
function collectAppearance(){
  const bg = $('alphaRange'), card = $('cardRange'), text = $('textRange');
  return {
    bgAlpha: bg ? Number(bg.value) : 15,
    cardAlpha: card ? Number(card.value) : 30,
    textAlpha: text ? Number(text.value) : 100,
    fontColor: FONT_COLOR || '#ffffff'
  };
}
function applyAppearance(p){
  if (!p || typeof p !== 'object') return;
  if (p.bgAlpha !== undefined) applyAlpha(p.bgAlpha);
  if (p.cardAlpha !== undefined) applyCard(p.cardAlpha);
  if (p.textAlpha !== undefined) applyText(p.textAlpha);
  if (p.fontColor && hexToRgb(p.fontColor)) setFontColor(p.fontColor, true);
  drawFontPicker();
}
async function loadAccountPrefs(){
  if (!AUTH || !AUTH.name) return false;
  try{
    const r = await authApi('/prefs', null, 'GET');
    if (r && r.ok && r.prefs && typeof r.prefs === 'object'){
      applyAppearance(r.prefs);
      return true;
    }
  }catch(e){}
  return false;
}
async function saveAppearance(){
  const p = collectAppearance();
  try{
    localStorage.setItem('bgAlpha', String(p.bgAlpha));
    localStorage.setItem('cardAlpha', String(p.cardAlpha));
    localStorage.setItem('textAlpha', String(p.textAlpha));
    localStorage.setItem('fontColor', String(p.fontColor));
  }catch(e){}
  const btn = $('saveAppearance');
  if (!AUTH || !AUTH.name){
    logLine('未登录，已保存到本机', 'warn');
    return;
  }
  if (btn){ btn.disabled = true; btn.textContent = '保存中…'; }
  try{
    const r = await authApi('/prefs', {prefs: p}, 'POST');
    if (r && r.ok){
      logLine('外观已保存到账号', 'ok');
      if (btn){ btn.textContent = '已保存'; setTimeout(()=>{ btn.textContent='保存'; btn.disabled=false; }, 1400); }
    } else {
      logLine('保存失败：' + ((r && r.error) || '未知错误'), 'err');
      if (btn){ btn.textContent = '保存失败'; setTimeout(()=>{ btn.textContent='保存'; btn.disabled=false; }, 1800); }
    }
  }catch(e){
    logLine('保存失败：' + e.message, 'err');
    if (btn){ btn.textContent = '保存失败'; setTimeout(()=>{ btn.textContent='保存'; btn.disabled=false; }, 1800); }
  }
}

// ---------- 启动 ----------
async function boot(){
  // 外观
  applyAlpha(localStorage.getItem('bgAlpha') ?? 15);
  applyCard(localStorage.getItem('cardAlpha') ?? 30);
  applyText(localStorage.getItem('textAlpha') ?? 100);
  initFontPicker();
  $('alphaRange').oninput = ()=>applyAlpha($('alphaRange').value);
  $('alphaNum').oninput  = ()=>applyAlpha($('alphaNum').value);
  $('cardRange').oninput = ()=>applyCard($('cardRange').value);
  $('cardNum').oninput   = ()=>applyCard($('cardNum').value);
  $('textRange').oninput = ()=>applyText($('textRange').value);
  $('textNum').oninput   = ()=>applyText($('textNum').value);
  $('resetAlpha').onclick = resetAppearance;
  $('saveAppearance').onclick = saveAppearance;
  $('copyContact').onclick = async ()=>{
    const t = 'TouchFish：zhouye  QQ:3589697324';
    try{ await navigator.clipboard.writeText(t); logLine('已复制联系方式','ok'); }catch(e){ logLine(t,'ok'); }
  };

  // 搜索框输入 -> 分页（原先写在 HTML 的 oninput 属性里，现由这里绑定）
  [['auditSearch', 'auditBody', 'auditPager', 'audit'], ['usersSearch', 'usersBody', 'usersPager', 'users']].forEach(function(t){
    var el = document.getElementById(t[0]);
    if (el && !el.__searchBound){ el.__searchBound = true; el.addEventListener('input', function(){ try{ paginateTable(t[1], t[0], t[2], t[3], true); }catch(e){} }); }
  });
  // 数据刷新按钮（原先通过 onclick 属性赋值，现统一走 data-action）
  [['refreshAuditBtn', function(){ openAudit(); }], ['refreshUsersBtn', function(){ loadUsers(); }]].forEach(function(t){
    var el = document.getElementById(t[0]);
    if (el && !el.__actBound){ el.__actBound = true; el.addEventListener('click', function(ev){ ev.preventDefault(); t[1](); }); }
  });
  // 导航（统一路由 + 键盘）
  initNav();

  var _av = $('appVer'); if (_av) _av.textContent = APP_VER;
  // 恢复登录
  try{ await restoreAuth(); }catch(e){}
  applyAuthUI();
  try{ await checkClientPolicy(); }catch(e){}
  if (AUTH && AUTH.name){ try{ await loadAccountPrefs(); }catch(e){} }
  try{ await initCustom(); }catch(e){}

  // 后端 + 清单
  const where = await pickBackend();
  logLine('后端：' + (where==='local' ? '本机 127.0.0.1:1211' : '舟叶远端设备'), 'ok');
  try{
    await api('/health'); setOnline(true);
    try{
      const cached = sessionStorage.getItem('manifestCache');
      if (cached){
        const mf0 = JSON.parse(cached);
        S.manifest = mf0;
        S.cases = (mf0.plugins||[]).flatMap(p=>(p.cases||[]).map(c=>({...c, plugin:p.label||p.name})));
        try{ await syncAllRankings(); }catch(e){}
        slideTo('cases');
      }
    }catch(e){}
    const mf = await api('/manifest');
    try{ sessionStorage.setItem('manifestCache', JSON.stringify(mf)); }catch(e){}
    S.manifest = mf;
    S.cases = (mf.plugins||[]).flatMap(p=>(p.cases||[]).map(c=>({...c, plugin:p.label||p.name})));
    try{ await syncAllRankings(); }catch(e){}
    const ui = await api('/ui');
    if (ui && typeof ui.llm_translate === 'boolean') $('llmSw').checked = ui.llm_translate;
    slideTo('cases');
    logLine('已连接，选择类别开始', 'ok');
  }catch(e){
    setOnline(false);
    logLine(NOTICE, 'err');
    $('stage').innerHTML = '<div class="placeholder">' + esc(NOTICE) + '</div>';
  }
  initI2I();
  // 登录相关
  if (document.getElementById('authGo')){
    document.getElementById('authGo').onclick = ()=> doAuth(document.querySelector('.auth-tab.active').dataset.auth);
    document.querySelectorAll('.auth-tab').forEach(t=>{
      t.onclick = ()=>{
        document.querySelectorAll('.auth-tab').forEach(x=>x.classList.remove('active'));
        t.classList.add('active');
        document.getElementById('authGo').textContent = t.dataset.auth === 'login' ? '登录' : '注册';
        renderAuthHistory();
      };
    });
    document.getElementById('authPw').addEventListener('keydown', e=>{
      if (e.key === 'Enter') doAuth(document.querySelector('.auth-tab.active').dataset.auth);
    });
    document.getElementById('limitCancel').onclick = ()=> document.getElementById('limitMask').style.display='none';
    document.getElementById('limitOk').onclick = submitLimit;
    document.getElementById('detailClose').onclick = ()=> document.getElementById('detailMask').style.display='none';
    document.getElementById('imgClose').onclick = ()=> document.getElementById('imgMask').style.display='none';
    document.getElementById('logoutBtn').onclick = logout;
    document.getElementById('clearAuditBtn').onclick = clearAudit;
    document.getElementById('refreshAuditBtn').onclick = openAudit;
    document.getElementById('refreshUsersBtn').onclick = ()=> loadUsers();
  }


  // 步数 / 档位滑条
  const stepR = $('stepRange'), levelR = $('levelRange');
  if (stepR){
    stepR.oninput = ()=>{ $('stepVal').textContent = stepR.value; };
    stepR.onchange = async ()=>{
      try{ await api('/steps', {value:+stepR.value}); logLine('步数已设为 ' + stepR.value, 'ok'); }
      catch(e){ logLine('步数设置失败：' + e.message, 'err'); }
    };
    levelR.oninput = ()=>{ $('levelVal').textContent = levelR.value; };
    levelR.onchange = async ()=>{
      try{ await api('/level', {value:+levelR.value}); logLine('画质档位已设为 ' + levelR.value, 'ok'); }
      catch(e){ logLine('档位设置失败：' + e.message, 'err'); }
    };
  }

  const _themeSel = $('themeSel');
  if (_themeSel){
    _themeSel.value = document.documentElement.getAttribute('data-theme') === 'lihua' ? 'lihua' : 'default';
    _themeSel.onchange = ()=> applyTheme(_themeSel.value);
  }
  $('genBtn').onclick = generate;
  const _vg = $('videoGo'); if (_vg) _vg.onclick = videoGenerate;
  const _mg = $('musicGo'); if (_mg) _mg.onclick = musicGenerate;
  document.querySelectorAll('#musicTags .chipbtn').forEach(c=>{
    c.onclick = ()=> c.classList.toggle('on');
  });
  const _pay = $('payBtn'); if (_pay) _pay.onclick = openPay;
  const _pg = $('payGateBtn'); if (_pg) _pg.onclick = togglePayGate;
  const _sb = $('stopBtn'); if (_sb) _sb.onclick = emergencyStop;
  const _pb = $('progBtn'); if (_pb) _pb.onclick = queryProgress;
  const _mv = $('minVerBtn'); if (_mv) _mv.onclick = openMinVer;
  $('clearBtn').onclick = ()=>{ S.logs = []; const b=document.querySelector('#rail .log-body'); if (b) b.innerHTML=''; };
  $('randSeed').onclick = ()=>$('seed').value = String(Math.floor(Math.random()*2147483647));
  poll();
}


// ================= 开场 / 回到开场 =================
const introEl = () => document.getElementById('intro');

function playIntroWipe(){
  try{
    if (document.getElementById('introWipe')) return;
    var w = document.createElement('div');
    w.id = 'introWipe';
    w.innerHTML = '<span class="wbase"></span><span class="wp w1"></span><span class="wp w2"></span><span class="wp w3"></span><span class="wp w4"></span><span class="wp w5"></span><span class="wp w6"></span><span class="wp w7"></span><span class="wp w8"></span><span class="wp w9"></span>';
    document.body.appendChild(w);
    requestAnimationFrame(function(){ w.classList.add('go'); });
    setTimeout(function(){ w.classList.add('out'); }, 980);
    setTimeout(function(){ w.remove(); }, 2100);
  }catch(e){}
}

function enterWorkspace(){
  var _anim2 = false;
  try{ _anim2 = (localStorage.getItem('introAnim')||'1') === '2'; }catch(e){}
  const el = introEl(); if (!el) return;
  if (_anim2){
    playIntroWipe();
    document.body.classList.remove('app-hidden');
    var _sb2 = document.getElementById('startBtn');
    if (_sb2){ _sb2.style.opacity = '0'; _sb2.style.pointerEvents = 'none'; }
    setTimeout(function(){
      try{
        el.style.display = 'none';
        el.classList.remove('leaving','bgout');
        if (_sb2){ _sb2.style.opacity = ''; _sb2.style.pointerEvents = ''; }
      }catch(e){}
    }, 900);
    return;
  }
  const btn = document.getElementById('startBtn');
  if (btn){ btn.style.opacity = '0'; btn.style.pointerEvents = 'none'; }
  // 按钮淡出（约 280ms）之后再开始图层动画
  setTimeout(()=>{
    el.classList.add('leaving');
    // 4 层滑完（0.3s + 0.42s≈0.75s）后，白色停留一瞬再整体淡出
    setTimeout(()=>{
      el.classList.add('bgout');
      document.body.classList.remove('app-hidden');
      setTimeout(()=>{
        el.style.display='none';
        el.classList.remove('leaving','bgout');
        if (btn){ btn.style.opacity=''; btn.style.pointerEvents=''; }
      }, 760);
    }, 800);
  }, 300);
}
function backToIntro(){
  const el = introEl(); if (!el) return;
  document.body.classList.add('app-hidden');
  el.style.display='block';
  el.classList.remove('leaving','bgout');
  const btn = document.getElementById('startBtn');
  if (btn){ btn.style.opacity='0'; }
  el.classList.add('entering');
  void el.offsetWidth;
  requestAnimationFrame(()=>{
    el.classList.remove('entering');
    if (btn) requestAnimationFrame(()=>{ btn.style.opacity='1'; });
  });
}
document.addEventListener('click', (ev)=>{
  const t = ev.target;
  if (t && t.id === 'startBtn'){
    if (AUTH.name){ enterWorkspace(); }
    else { showAuth(true); }
  }
  if (t && (t.id === 'brandHome' || (t.closest && t.closest('#brandHome')))){ backToIntro(); }
});



// 推荐组合（放在模型列表最上面）
const COMBOS = {
  3: [   // ANIMA 基础模型
    { name: "Deyui Art Style", rank: 1, desc: "ANIMA 基础模型 · Deyui 画风，柔和彩色插画与细线稿，适合角色立绘/日常氛围；建议权重 0.8。",
      loras: "Deyui.safetensors:0.8", base: "anima-base-v1.0.safetensors", trigger: "deyui" },
    { name: "艾莉同学画风！", rank: 1, desc: "ANIMA 基础模型 · Momoco Haru 画风（LoKr），日系插画、柔和上色与角色表现；触发词 @momoco，建议权重 0.8。",
      loras: "momoco_1a_anima_lork.safetensors:0.8", base: "anima-base-v1.0.safetensors", trigger: "@momoco" },
  ],
  4: [   // case 显示编号 4 = KREA
    { name: "推荐组合1 · 二次元", rank: 1,
      loras: "krea2_turbo_lora_rank_64_bf16.safetensors:0.25, Krea2_Beautiful.safetensors:1.2, Krea2_Hanaru.safetensors:0.5, z3zz4-k2-5_c1-st6000.safetensors:0.5, Detailer-KREA2.safetensors:0.5, Krea2_DetailDoF.safetensors:0.8, BreastSlider-KREA2-v2.safetensors:0.8, V67_Krea2_Aesthetic.safetensors:0.83" },
    { name: "推荐组合2 · 厚涂", rank: 2,
      loras: "Beautiful_V2.safetensors:1.0, Krea2_Hanaru.safetensors:0.4, z3zz4-k2-5_c1-st6000.safetensors:0.4, Detailer-KREA2.safetensors:4.0, Krea2_DetailDoF.safetensors:0.4, BreastSlider-KREA2-v2.safetensors:0.8" },
    { name: "推荐组合3 · 电影光", rank: 3,
      loras: "Krea2_Beautiful.safetensors:1.2, Krea2_CinematicLayout.safetensors:0.25, Krea2_DetailDoF.safetensors:1.2, Krea2_MangaTint_FilmBloom.safetensors:0.15, LightRays.safetensors:0.35, kms_in the dark_IL-000003.safetensors:0.35" },
    { name: "推荐组合4 · 写实风景", rank: 4,
      loras: "Krea2_Beautiful.safetensors:0.8, Krea2_DetailDoF.safetensors:0.5, V67_Krea2_Aesthetic.safetensors:0.22" },
  ],
};



async function saveImage(file){
  try{
    if (window.pywebview && window.pywebview.api && window.pywebview.api.save_image){
      const r = await window.pywebview.api.save_image(file);
      if (r && r.ok){
        logLine('已保存：' + r.path, 'ok');
        cqAlert('已保存到：\n' + r.path);
      } else {
        logLine('保存失败：' + (r && r.error || '未知错误'), 'err');
        cqAlert('保存失败：' + (r && r.error || ''));
      }
      return;
    }
    const url = BASE + '/image/' + file + '?token=' + encodeURIComponent(TOKEN);
    const resp = await fetch(url);
    if (!resp.ok) throw new Error('HTTP ' + resp.status);
    const blob = await resp.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'cangqiong_' + file;
    document.body.appendChild(a);
    a.click();
    setTimeout(()=>{ URL.revokeObjectURL(a.href); a.remove(); }, 3000);
    logLine('已开始下载：cangqiong_' + file, 'ok');
  }catch(e){
    logLine('保存失败：' + e.message, 'err');
    cqAlert('保存失败：' + e.message);
  }
}

// ---------- 本地成品保存（客户端 ComfyUI 直连结果：data URL / blob URL，不经过服务端） ----------
function _localSaveName(name){
  var n = String(name || '').replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').trim();
  if (!n) n = 'cangqiong_comfy_' + Date.now();
  if (!/\.(png|jpe?g|webp|gif)$/i.test(n)) n += '.png';
  return n.slice(-120);
}
async function saveLocalImage(src, name){
  try{
    if (!src || !(String(src).indexOf('data:') === 0 || String(src).indexOf('blob:') === 0)) throw new Error('不是本地图片数据');
    var resp = await fetch(src);
    if (!resp.ok) throw new Error('读取本地图片失败 HTTP ' + resp.status);
    var blob = await resp.blob();
    var fn = _localSaveName(name);
    var m = /^data:image\/([a-z0-9.+-]+)/i.exec(String(src));
    var ext = m ? ({ 'jpeg': 'jpg', 'jpg': 'jpg', 'png': 'png', 'webp': 'webp', 'gif': 'gif' }[m[1].toLowerCase()] || '') : '';
    if (ext && !/\.(png|jpe?g|webp|gif)$/i.test(fn)) fn = fn.replace(/\.[a-z0-9]+$/i, '') + '.' + ext;
    var b64 = await new Promise(function(res, rej){
      try{
        var fr = new FileReader();
        fr.onload = function(){ var t = String(fr.result || ''); res(t.indexOf(',') >= 0 ? t.slice(t.indexOf(',') + 1) : t); };
        fr.onerror = function(){ rej(new Error('读取本地图片失败')); };
        fr.readAsDataURL(blob);
      }catch(e){ rej(e); }
    });
    if (hasNative() && window.pywebview.api.save_chat_file){
      var r = await window.pywebview.api.save_chat_file(fn, b64);
      if (r && r.ok){ logLine('已保存到本机：' + r.path, 'ok'); try{ cqAlert('已保存到本机：\n' + r.path); }catch(e){} }
      else { logLine('保存失败：' + ((r && r.error) || '未知错误'), 'err'); try{ cqAlert('保存失败：' + ((r && r.error) || '')); }catch(e){} }
      return r;
    }
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = fn;
    document.body.appendChild(a);
    a.click();
    setTimeout(function(){ try{ URL.revokeObjectURL(a.href); }catch(e){} a.remove(); }, 3000);
    logLine('已开始下载：' + fn, 'ok');
  }catch(e){
    logLine('保存失败：' + (e && e.message || e), 'err');
    try{ cqAlert('保存失败：' + (e && e.message || e)); }catch(e2){}
  }
}
window.saveLocalImage = saveLocalImage;

// ================= 应急停堆 / 进度查询 =================

function updateStopBtn(){
  const btn = document.getElementById('stopBtn');
  if (!btn) return;
  // 登录后常驻显示（所有登录用户，含尘间/潮汐）；匿名隐藏
  btn.style.display = AUTH.name ? '' : 'none';
  btn.disabled = !AUTH.name;
  btn.title = '中断当前生成并清空队列';
}


function _verTuple(v){
  const m = String(v||'').match(/(\d+)\.(\d+)\.(\d+)/);
  return m ? [+m[1], +m[2], +m[3]] : null;
}
function verLess(a, b){
  const x = _verTuple(a), y = _verTuple(b);
  if (!x || !y) return false;
  for (let i = 0; i < 3; i++){ if (x[i] !== y[i]) return x[i] < y[i]; }
  return false;
}
async function checkClientPolicy(){
  try{
    const r = await api('/policy');
    const min = r && r.min_version;
    const block = document.getElementById('verBlockMask');
    if (!block) return;
    if (!AUTH || !AUTH.name){ block.style.display = 'none'; return; }
    if (min && verLess(APP_VER, min) && permRank(AUTH.perm) < 6){
      document.getElementById('verBlockText').innerHTML =
        '当前版本 <b>' + APP_VER + '</b><br>服务器要求最低版本 <b>' + min + '</b><br><br>请联系舟叶获取新版客户端<br><br>QQ：3589697324　TouchFish：zhouye';
      block.style.display = 'flex';
    } else {
      block.style.display = 'none';
    }
  }catch(e){}
}
function copyVerContact(){
  var t = 'QQ:3589697324  TouchFish:zhouye';
  try{
    if (navigator.clipboard && navigator.clipboard.writeText){
      navigator.clipboard.writeText(t).then(function(){ cqAlert('联系方式已复制'); }).catch(function(){ prompt('复制联系方式', t); });
    } else { prompt('复制联系方式', t); }
  }catch(e){ prompt('复制联系方式', t); }
}
async function openMinVer(){
  const el = document.getElementById('minVerMask');
  if (!el) return;
  try{
    const r = await api('/policy');
    document.getElementById('minVerInput').value = (r && r.min_version) || '';
  }catch(e){}
  el.style.display = 'flex';
}
async function saveMinVer(){
  const v = document.getElementById('minVerInput').value.trim();
  try{
    await authApi('/policy/min_version', {version: v});
    logLine(v ? ('已设置最低版本 ' + v) : '已取消版本限制', 'ok');
    document.getElementById('minVerMask').style.display = 'none';
    checkClientPolicy();
  }catch(e){ cqAlert('保存失败：' + e.message); }
}

async function refreshPayEntry(){
  const btn = document.getElementById('payBtn');
  if (!btn) return;
  if (permRank(AUTH.perm) < 7){ btn.style.display = 'none'; return; }
  try{
    const r = await authApi('/pay/config', {}, 'GET');
    btn.style.display = (r && r.enabled) ? '' : 'none';
    if (r && r.reason === 'qr_missing' && !PAY_WARNED){
      PAY_WARNED = true;
      logLine('⚠️ 收款码缺失（文件不存在或小于 10KB），充值入口已自动隐藏', 'err');
    }
  }catch(e){ btn.style.display = 'none'; }
}

async function loadPayQr(){
  const jobs = [['wx','payQrWx'],['ali','payQrAli']];
  let ok = 0;
  for (const item of jobs){
    const kind = item[0], id = item[1];
    const img = document.getElementById(id);
    if (img){
      img.style.display = 'none';
      if (img.dataset && img.dataset.url){ try{ URL.revokeObjectURL(img.dataset.url); }catch(e){} delete img.dataset.url; }
      img.removeAttribute('src');
    }
    try{
      const r = await fetch(BASE + '/pay/qr/' + kind, {headers:{'X-Bot-Token':TOKEN, 'X-Auth-Token':AUTH.token}, cache:'no-store'});
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const blob = await r.blob();
      if (img){
        const u = URL.createObjectURL(blob);
        img.dataset.url = u;
        img.src = u;
        img.style.display = '';
      }
      ok++;
    }catch(e){
      if (img) img.style.display = 'none';
    }
  }
  const tip = document.getElementById('payQrTip');
  if (tip) tip.textContent = ok === 2 ? '' : '收款码未加载（' + ok + '/2）';
}
async function openPay(){
  const u = document.getElementById('payUser'); if (u) u.textContent = AUTH.name || '';
  try{
    const r = await authApi('/pay/config', {}, 'GET');
    if (!r || !r.ok || !r.enabled){ cqAlert('支付入口暂未开启'); return; }
  }catch(e){ cqAlert('支付入口暂不可用：' + e.message); return; }
  document.getElementById('payMask').style.display = 'flex';
  await loadPayQr();
}

async function emergencyStop(){
  // 客户端 ComfyUI 管线（直连本地执行位置）：中断的是本机 ComfyUI（/interrupt + /queue clear），不调用服务端 /stop。
  // 若「执行位置」选了经服务端 ComfyUI（/client/gen），任务在服务端跑，应走下面的服务端 /stop 路径。
  if (typeof window.CQClientPipeline !== 'undefined' && window.CQClientPipeline.enabled() && window.CQClientPipeline.load().clientExec !== 'server'){
    if (!confirm('确定要应急停堆吗？会中断本地 ComfyUI 当前任务并清空其队列')) return;
    try{
      const r = await window.CQClientPipeline.interrupt();
      if (r.ok){ logLine('🛑 已向本地 ComfyUI 发送中断并清空队列', 'err'); }
      else { logLine('停堆失败：' + (r.error || '本地 ComfyUI 未响应'), 'err'); }
      S.pending = 0;
      $('genBtn').disabled = false;
      $('stage').innerHTML = '<div class="placeholder">已停堆</div>';
    }catch(e){ logLine('停堆失败：' + e.message, 'err'); }
    return;
  }
  if (!AUTH.name){ cqAlert('请先登录'); return; }
  if (!confirm('确定要应急停堆吗？会中断当前生成并清空队列')) return;
  try{
    const r = await authApi('/stop', {});
    logLine('🛑 已发送应急停堆（ComfyUI interrupt + 清队列）', 'err');
    if (r && r.detail) logLine('   详情：' + JSON.stringify(r.detail), '');
    S.pending = 0;
    $('genBtn').disabled = false;
    $('stage').innerHTML = '<div class="placeholder">已停堆</div>';
  }catch(e){
    logLine('停堆失败：' + e.message, 'err');
  }
}
async function queryProgress(){
  try{
    const p = await api('/progress');
    const q = p.queue || [];
    const ago = p.last_ts ? Math.max(0, Math.round(Date.now()/1000 - p.last_ts)) : -1;
    if (p.status === 'running'){
      logLine('📊 正在生成' + (p.pending ? '（前有 ' + p.pending + ' 个）' : ''), 'ok');
      logLine('📈 最新进度（' + ago + ' 秒前）：' + (p.last || '等待上报…'), 'ok');
    } else if (p.status === 'done'){
      logLine('✅ 空闲：上次生成已完成（' + ago + ' 秒前）', 'ok');
    } else if (p.status === 'error'){
      logLine('❌ 上次生成失败（' + ago + ' 秒前）：' + (p.last || ''), 'err');
    } else {
      logLine('📊 空闲：暂无生成记录', 'ok');
    }
  }catch(e){
    logLine('查询失败：' + e.message, 'err');
  }
}

// ================= 图生图 =================

let i2iOrigFile = null;
let i2iOrigW = 0, i2iOrigH = 0;
function _pngTexts(buf){
  const u8 = new Uint8Array(buf), dv = new DataView(buf), out = {};
  if (u8.length < 8 || u8[0] !== 0x89 || u8[1] !== 0x50) return out;
  let off = 8;
  while (off + 12 <= u8.length){
    const len = dv.getUint32(off);
    if (off + 12 + len > u8.length) break;
    const type = String.fromCharCode(u8[off+4], u8[off+5], u8[off+6], u8[off+7]);
    const data = u8.subarray(off+8, off+8+len);
    if (type === 'tEXt'){
      const raw = new TextDecoder('latin1').decode(data), i = raw.indexOf('\0');
      if (i >= 0) out[raw.slice(0, i)] = new TextDecoder('utf-8').decode(data.subarray(i+1));
    } else if (type === 'iTXt'){
      const raw = new TextDecoder('latin1').decode(data), i = raw.indexOf('\0');
      if (i >= 0 && data[i+1] === 0){
        let j = i + 3;
        while (j < data.length && data[j] !== 0) j++; j++;
        while (j < data.length && data[j] !== 0) j++; j++;
        out[raw.slice(0, i)] = new TextDecoder('utf-8').decode(data.subarray(j));
      }
    }
    off += 12 + len;
  }
  return out;
}
function _decCangqiong(s){
  try{
    if (!s || s.indexOf("CQ1:") !== 0) return null;
    const bin = atob(s.slice(4)), key = "cqjh-art-lj-2026-model-key";
    let raw = "";
    for (let i = 0; i < bin.length; i++) raw += String.fromCharCode(bin.charCodeAt(i) ^ key.charCodeAt(i % key.length));
    return JSON.parse(decodeURIComponent(escape(raw)));
  }catch(e){ return null; }
}
function _splitLoras(s){
  return String(s || "").split(",").map(x => x.trim()).filter(Boolean).map(x => {
    const i = x.lastIndexOf(":");
    return {n: i >= 0 ? x.slice(0, i) : x, s: i >= 0 ? parseFloat(x.slice(i + 1)) : 1};
  });
}
function _comboExpectedBase(c, cb){
  if (cb && cb.base) return String(cb.base);
  if (c && Number(c.display) === 4) return "krea2_turbo_fp8_scaled.safetensors";
  return "";
}
function _matchCombo(meta){
  const wantList = [...new Set((meta.loras || []).map(l => String(l && l.n || "").trim()).filter(Boolean))];
  if (!wantList.length) return null;
  const wantSet = new Set(wantList);
  const wantKey = [...wantSet].sort().join("|");
  let best = null;
  for (const c of (S.cases || [])){
    for (const cb of (COMBOS[c.display] || [])){
      const expectedBase = _comboExpectedBase(c, cb);
      if (expectedBase && meta.model && String(meta.model) !== expectedBase) continue;
      const gotList = [...new Set(_splitLoras(cb.loras).map(l => l.n).filter(Boolean))];
      if (!gotList.length) continue;
      const gotSet = new Set(gotList);
      const gotKey = [...gotSet].sort().join("|");
      if (gotKey === wantKey) return {c, cb, exact: true};
      let overlap = 0;
      wantSet.forEach(n => { if (gotSet.has(n)) overlap++; });
      if (!overlap) continue;
      const cand = {c, cb, exact: false, overlap: overlap, scoreWant: overlap / wantSet.size, scoreGot: overlap / gotSet.size};
      if (!best || cand.overlap > best.overlap || (cand.overlap === best.overlap && cand.scoreGot > best.scoreGot)) best = cand;
    }
  }
  // 旧图可能用旧版组合（比如旧 KREA #1 的 6 个 LoRA，新版 #1 有 8 个），按重合度匹配最接近的预设。
  if (best && best.scoreWant >= 0.5) return best;
  return null;
}
async function applyReplicaModel(meta){
  if (!meta) return;
  var m = _matchReplica(meta);
  if (!m){
    var msg = '模型未能匹配' + (meta.model ? '：' + meta.model : '');
    logLine(msg, 'warn');
    cqAlert(msg);
    return;
  }
  if (m.combo){
    var curCombo = S.caseSel && String(S.caseSel.display) === String(m.c.display) &&
                   S.modelSel && S.modelSel.combo && S.modelSel.name === m.combo.name;
    if (curCombo){
      logLine('当前已经是图片中的模型组合：' + m.combo.name, 'ok');
      return;
    }
    S.caseSel = m.c;
    S.modelSel = {combo:true, name:m.combo.name, loras:m.combo.loras, index:0};
    MULTI = [];
    try{ if (typeof slideTo === 'function') slideTo('models'); }catch(e){}
    try{ refreshModelSel(); }catch(e){}
    logLine('已按图片切换模型组合：' + m.combo.name + (m.exact === false ? '（最接近的预设）' : ''), 'ok');
  } else {
    var curSingle = S.caseSel && String(S.caseSel.display) === String(m.c.display) &&
                    !S.modelSel && MULTI.length === 1 && MULTI[0] === m.base;
    if (curSingle){
      logLine('当前已经是图片中的模型：' + m.base, 'ok');
      return;
    }
    S.caseSel = m.c; S.modelSel = null; MULTI = [m.base];
    try{ if (typeof slideTo === 'function') slideTo('models'); }catch(e){}
    try{ refreshModelSel(); }catch(e){}
    logLine('已按图片切换模型：' + m.base, 'ok');
  }
}
function _matchReplica(meta){
  var combo = _matchCombo(meta);
  if (combo) return {c: combo.c, combo: combo.cb, base: combo.cb.base || meta.model || '', exact: combo.exact};
  var base = String(meta.model || '').trim();
  if (base){
    for (var i = 0; i < (S.cases || []).length; i++){
      var c = S.cases[i];
      if ((c.models || []).indexOf(base) >= 0) return {c: c, combo: null, base: base};
    }
  }
  return null;
}
function _comfyPromptFromGraph(raw){
  try{
    const g = JSON.parse(raw);
    let pos = "", neg = "", model = "", loras = [], steps = null;
    for (const k in g){
      const n = g[k];
      if (!n) continue;
      const inp = n.inputs || {};
      if (n.class_type === "UNETLoader") model = String(inp.unet_name || model);
      if (n.class_type === "CheckpointLoaderSimple" || n.class_type === "CheckpointLoader") model = String(inp.ckpt_name || model);
      if (n.class_type === "LoraLoaderModelOnly" || n.class_type === "LoraLoader") loras.push({n: String(inp.lora_name || ""), s: inp.strength_model});
      if (n.class_type !== "KSampler" && n.class_type !== "KSamplerAdvanced") continue;
      const ref = v => (Array.isArray(v) ? g[String(v[0])] : null);
      const pn = ref(inp.positive), nn = ref(inp.negative);
      if (pn && pn.inputs && typeof pn.inputs.text === "string") pos = pn.inputs.text;
      if (nn && nn.inputs && typeof nn.inputs.text === "string") neg = nn.inputs.text;
      if (inp.steps) steps = inp.steps;
    }
    return {prompt: pos.trim(), negative: neg.trim(), model: model, loras: loras, steps: steps};
  }catch(e){ return {prompt:"", negative:""}; }
}
function _a1111(text){
  let pos = String(text || ''), neg = '';
  const m = pos.match(/\nNegative prompt:\s*([\s\S]*?)(?:\nSteps:|$)/i);
  if (m){ neg = m[1].trim(); pos = pos.slice(0, m.index); }
  const si = pos.search(/\nSteps:/i); if (si >= 0) pos = pos.slice(0, si);
  return {prompt: pos.trim(), negative: neg.trim()};
}
function alignI2IRes(){
  if (!i2iOrigW || !i2iOrigH) return;
  let W = i2iOrigW, H = i2iOrigH;
  const sc = Math.min(1, 1536 / Math.max(W, H)); W *= sc; H *= sc;
  if (Math.min(W, H) < 256){ const up = 256 / Math.min(W, H); W *= up; H *= up; }
  const r16 = v => Math.max(256, Math.min(1536, Math.round(v / 16) * 16));
  if (W > H){ W = H * (i2iOrigW / i2iOrigH); } else { H = W * (i2iOrigH / i2iOrigW); }
  W = r16(W); H = r16(H);
  $('w').value = W; $('h').value = H;
  logLine('分辨率已对齐参考图：' + W + '×' + H, 'ok');
}
async function i2iReplicate(){
  if (!i2iOrigFile){ cqAlert('请先选择参考图'); return; }
  let cqMeta = null, prompt = '', negative = '';
  try{
    const texts = _pngTexts(await i2iOrigFile.arrayBuffer());
    if (texts.cangqiong) cqMeta = _decCangqiong(texts.cangqiong);
    if (cqMeta){
      prompt = cqMeta.prompt || '';
      negative = cqMeta.negative || '';
    }
    if (!prompt){
      const raw = texts.parameters || texts.Parameters || texts.Comment || texts.comment || '';
      if (raw){ const r = _a1111(raw); prompt = r.prompt; negative = r.negative; }
    }
    if (!prompt && texts.prompt){
      const r = _comfyPromptFromGraph(texts.prompt);
      prompt = r.prompt || '';
      if (r.negative) negative = r.negative;
      if (!cqMeta && ((r.loras && r.loras.length) || r.model)) cqMeta = r;
    }
  }catch(e){}
  if (!prompt){
    try{
      const r = await api('/i2i/meta?name=' + encodeURIComponent(i2iOrigFile.name));
      if (r && r.found){ prompt = r.prompt || ''; negative = r.negative || ''; }
    }catch(e){}
  }
  const hasModel = !!(cqMeta && (cqMeta.model || (cqMeta.loras && cqMeta.loras.length)));
  if (!prompt && !hasModel){
    logLine('这张图片没有提示词/模型记录', 'warn');
    cqAlert('没有读取到提示词或模型信息：请使用带 ComfyUI 元数据的原始 PNG（JPG / 截图读不到）');
    return;
  }
  if (prompt){ $('pos').value = prompt; $('neg').value = negative || ''; }
  if (hasModel) await applyReplicaModel(cqMeta);
  alignI2IRes();
  if (prompt) logLine('已填入正向/反向提示词并同步分辨率', 'ok');
  else logLine('已按图片切换模型；这张图片没有提示词记录', 'warn');
}

let i2iImage = null;   // dataURL
function initI2I(){
  const dz = $('dropZone'), fi = $('fileInput'), pv = $('i2iPreview');
  if (!dz) return;
  dz.onclick = ()=> fi.click();
  fi.onchange = ()=> { if (fi.files && fi.files[0]) loadI2IFile(fi.files[0]); };
  ['dragenter','dragover'].forEach(ev=> dz.addEventListener(ev, e=>{ e.preventDefault(); dz.classList.add('over'); }));
  ['dragleave','drop'].forEach(ev=> dz.addEventListener(ev, e=>{ e.preventDefault(); dz.classList.remove('over'); }));
  dz.addEventListener('drop', e=>{
    const f = e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) loadI2IFile(f);
  });
  $('i2iClear').onclick = ()=> clearI2I();
  const _rp = $('i2iReplicate'); if (_rp) _rp.onclick = ()=> i2iReplicate();
}
function loadI2IFile(file){
  i2iOrigFile = file;
  if (!file.type.startsWith('image/')) { logLine('不是图片文件', 'warn'); return; }
  const _show = (dataUrl, label)=>{
    i2iImage = dataUrl;
    $('i2iImg').src = dataUrl;
    $('i2iName').textContent = label;
    $('i2iPreview').style.display = 'flex';
    $('dropZone').style.display = 'none';
  };
  // 远端用户上传原图经常超时：先在本地压到最长边 1280、JPEG 0.85
  const img = new Image();
  const objUrl = URL.createObjectURL(file);
  img.onload = ()=>{
    i2iOrigW = img.width; i2iOrigH = img.height;
    try{
      const max = 1280;
      let w = img.width, h = img.height;
      const sc = Math.min(1, max / Math.max(w, h));
      w = Math.round(w * sc); h = Math.round(h * sc);
      const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
      cv.getContext('2d').drawImage(img, 0, 0, w, h);
      const q = (file.size > 6 * 1024 * 1024) ? 0.8 : 0.85;
      const out = cv.toDataURL('image/jpeg', q);
      URL.revokeObjectURL(objUrl);
      const kb = Math.round((out.length * 0.75) / 1024);
      _show(out, file.name + '  ' + Math.round(file.size / 1024) + ' KB → ' + w + '×' + h + ' / ' + kb + ' KB');
      logLine('已载入参考图（已压缩）：' + file.name + ' → ' + kb + ' KB', 'ok');
    }catch(e){
      URL.revokeObjectURL(objUrl);
      const r = new FileReader();
      r.onload = ()=>{ _show(r.result, file.name + '  ' + Math.round(file.size/1024) + ' KB'); logLine('已载入参考图：' + file.name, 'ok'); };
      r.readAsDataURL(file);
    }
  };
  img.onerror = ()=>{
    URL.revokeObjectURL(objUrl);
    const r = new FileReader();
    r.onload = ()=>{ _show(r.result, file.name + '  ' + Math.round(file.size/1024) + ' KB'); logLine('已载入参考图：' + file.name, 'ok'); };
    r.readAsDataURL(file);
  };
  img.src = objUrl;
}
function clearI2I(){
  i2iImage = null;
  i2iOrigFile = null;
  i2iOrigW = 0; i2iOrigH = 0;
  $('i2iPreview').style.display = 'none';
  $('dropZone').style.display = 'block';
  $('fileInput').value = '';
}


// ================= 账号 / 权限 / 调用日志 / 人员名单 =================
const PERM_RANK_JS = {"终梦":7, "苍穹":6, "云顶":5, "潮汐":4, "回廊":3, "步青":2, "尘间":1};
let AUTH = { token: "", name: "", perm: "", avatar: "" };
let PUBLIC_IP = "";
let MULTI = [];
const APP_VER = '__APP_VERSION__';
const POLL_CID = 'app-' + Math.random().toString(36).slice(2, 10);
let LIMIT_TARGET = "";


function fetchPublicIP(){
  // 不在启动/生成时访问任何第三方 IP 服务：公网 IP 只来自本平台桥接服务的回显（登录响应 / whoami）
  try{ localStorage.removeItem('publicIP'); }catch(e){}
  PUBLIC_IP = '';
  return Promise.resolve('');
}
function _noteServerIP(ip){
  ip = String(ip || '').trim();
  if (!ip) return;
  PUBLIC_IP = ip;
  try{ localStorage.setItem('publicIP', ip); }catch(e){}
}
function authHeaders(){
  const h = {};
  try { if (typeof AUTH !== 'undefined' && AUTH && AUTH.token) h['X-Auth-Token'] = AUTH.token; } catch(e){}
  return h;
}
async function authApi(path, body, method){
  const m = method || (body ? 'POST' : 'GET');
  const h = Object.assign({'X-Bot-Token':TOKEN, 'Content-Type':'application/json'}, authHeaders());
  const upper = String(m).toUpperCase();
  const opts = {method: upper, headers: h, cache: 'no-store'};
  if (upper !== 'GET' && upper !== 'HEAD') opts.body = JSON.stringify(body || {});
  const r = await fetch(BASE + path, opts);
  let j = null;
  try{ j = await r.json(); }catch(e){}
  if (!r.ok) throw new Error((j && (j.message||j.error)) || ('HTTP '+r.status));
  return j;
}

// ---------- 历史登录（仅本机记录，不涉及后端账号） ----------
function getAuthHistory(){
  try{
    const raw = localStorage.getItem('authHistory');
    const arr = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(arr)) return [];
    const seen = new Set(), out = [];
    arr.forEach(v=>{
      const n = String(v || '').trim();
      if (n && !seen.has(n)){ seen.add(n); out.push(n); }
    });
    return out.slice(0, 10);
  }catch(e){ return []; }
}
function writeAuthHistory(list){
  try{ localStorage.setItem('authHistory', JSON.stringify(list.slice(0,10))); }catch(e){}
}
function rememberAuthName(name){
  name = String(name || '').trim();
  if (!name) return;
  const list = getAuthHistory().filter(n=>n !== name);
  list.unshift(name);
  writeAuthHistory(list);
  renderAuthHistory();
}
function forgetAuthName(name){
  writeAuthHistory(getAuthHistory().filter(n=>n !== name));
  renderAuthHistory();
}
function renderAuthHistory(){
  const box = document.getElementById('authHistory');
  const listEl = document.getElementById('authHistoryList');
  if (!box || !listEl) return;
  const active = document.querySelector('.auth-tab.active');
  const isLogin = !active || active.dataset.auth === 'login';
  const list = getAuthHistory();
  listEl.innerHTML = '';
  if (!isLogin || !list.length){ box.classList.remove('show'); return; }
  box.classList.add('show');
  list.forEach(name=>{
    const row = document.createElement('div');
    row.className = 'auth-history-item';
    row.tabIndex = 0;
    row.setAttribute('role', 'button');
    row.dataset.name = name;
    const nm = document.createElement('span');
    nm.className = 'ah-name';
    nm.textContent = name;
    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'ah-del';
    del.title = '删除本机记录（后端账号保留）';
    del.setAttribute('aria-label', '删除本机记录');
    del.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>';
    const fill = ()=>{
      const n = document.getElementById('authName');
      const p = document.getElementById('authPw');
      const e = document.getElementById('authErr');
      if (n) n.value = name;
      if (p){ p.value = ''; p.focus(); }
      if (e) e.textContent = '';
    };
    row.addEventListener('click', ev=>{
      if (ev.target.closest('.ah-del')) return;
      fill();
    });
    row.addEventListener('keydown', ev=>{
      if (ev.target !== row) return;
      if (ev.key === 'Enter' || ev.key === ' '){ ev.preventDefault(); fill(); }
    });
    del.addEventListener('click', ev=>{ ev.stopPropagation(); forgetAuthName(name); });
    row.appendChild(nm);
    row.appendChild(del);
    listEl.appendChild(row);
  });
}

function showAuth(show){
  const el = document.getElementById('authPane');
  if (el) el.style.display = show ? 'flex' : 'none';
  if (show) renderAuthHistory();
  document.title = show ? 'AUTH-OPEN' : '苍穹小站·绘忆';
}

async function doAuth(mode){
  var _go = document.getElementById('authGo');
  if (_go){ _go.disabled = true; _go.textContent = '登录中…'; }
  setTimeout(function(){
    try{
      var g = document.getElementById('authGo');
      if (g && g.style.display !== 'none'){
        g.disabled = false;
        var t = document.querySelector('.auth-tab.active');
        g.textContent = (t && t.dataset.auth === 'register') ? '注册' : '登录';
      }
    }catch(e){}
  }, 2500);
  const name = document.getElementById('authName').value.trim();
  const pw = document.getElementById('authPw').value;
  const err = document.getElementById('authErr');
  err.textContent = '';
  if (!name || !pw){ err.textContent = '请填写用户名和密码'; return; }
  try{
    const r = await authApi('/auth/' + mode, {name, password: pw});
    if (!r || !r.ok){ err.textContent = (r && r.error) || '失败'; return; }
    AUTH.token = r.token;
    AUTH.name = r.user.name;
    AUTH.perm = r.user.perm;
    AUTH.avatar = r.user.avatar || '';
    if (r.ip) _noteServerIP(r.ip);
    rememberAuthName(AUTH.name);
    localStorage.setItem('authToken', AUTH.token);
    try{ resetSharedView(); }catch(_e){ try{ _uilog('resetSharedView err: '+_e.message); }catch(_){} }
    try{ applyAuthUI(); }catch(_e){ try{ _uilog('applyAuthUI err: '+_e.message); }catch(_){} }
    try{ _uilog('login ok: ' + AUTH.name); }catch(_){}
    checkClientPolicy().catch(()=>{});
    showAuth(false);
    enterWorkspace();
    // 兜底：动画链若 2.4 秒后仍未进入工作区，再强制显示
    setTimeout(function(){
      try{
        if (document.body.classList.contains('app-hidden')){
          var _ie = document.getElementById('intro');
          if (_ie){ _ie.style.display='none'; _ie.classList.remove('leaving','bgout'); }
          document.body.classList.remove('app-hidden');
          var _sb = document.getElementById('startBtn');
          if (_sb){ _sb.style.opacity=''; _sb.style.pointerEvents=''; }
        }
      }catch(_e){}
    }, 2400);
    loadAccountPrefs().catch(()=>{});
  }catch(e){
    const m = String(e && e.message || '');
    if (/fetch|network|load failed|failed to fetch/i.test(m) || !BASE){
      err.textContent = NOTICE;
      logLine(NOTICE, 'err');
    } else {
      err.textContent = m;
    }
  }
}


var PERM_COLOR = {"终梦": "#FDFFFF", "苍穹": "#000102", "云顶": "#00DDE2", "潮汐": "#550081", "回廊": "#C012FE", "步青": "#5D32FF", "尘间": "#4774FF"};
function permColorHtml(perm){
  var c = PERM_COLOR[perm] || 'var(--sub)';
  return '<span style="color:' + c + ';-webkit-text-fill-color:' + c + ';font-weight:600">' + esc(perm || '') + '</span>';
}

function _setNavVisible(id, on){
  var el = document.getElementById(id);
  if (!el) return;
  el.hidden = !on;
  el.style.display = '';
}
function _syncNavMore(){
  var box = document.getElementById('navMore'); var btn = document.getElementById('navMoreBtn');
  if (!box || !btn) return;
  var any = Array.prototype.some.call(box.querySelectorAll('.nav-more-item'), function(el){ return !el.hidden; });
  btn.hidden = !any;
  box.style.display = any ? '' : 'none';
  if (!any) closeNavMore();
}
function applyAuthUI(){
  const chip = document.getElementById('userChip');
  if (chip) chip.innerHTML = AUTH.name ? (esc(AUTH.name) + ' · ' + permColorHtml(AUTH.perm)) : '';
  const r = permRank(AUTH.perm);
  _setNavVisible('tabAudit', r >= 5);
  _setNavVisible('tabUsers', !!AUTH.name);
  _setNavVisible('tabPlaza', !!AUTH.name);
  _setNavVisible('tabPlan', !!AUTH.name);
  _setNavVisible('tabTerminal', r >= 5);
  _setNavVisible('tabReview', r >= 4);
  _setNavVisible('tabTraffic', r >= 7);
  _syncNavMore();
  const td = document.getElementById('plazaTakedownBtn');
  if (td) td.style.display = r >= 5 ? '' : 'none';
  const ca = document.getElementById('clearAuditBtn');
  if (ca) ca.style.display = r >= 6 ? '' : 'none';
  const mv = document.getElementById('minVerBtn');
  if (mv) mv.style.display = r >= 6 ? '' : 'none';
  const canNative = r >= 5;
  ['customHead','rowTitle','rowCover','rowBg'].forEach(function(id){
    const el = document.getElementById(id);
    if (el) el.style.display = canNative ? '' : 'none';
  });
  if (typeof updateStopBtn === 'function') updateStopBtn();
  if (typeof refreshPayEntry === 'function') refreshPayEntry().catch(function(){});
  if (typeof refreshAvatarPreview === 'function') { try{ refreshAvatarPreview(); }catch(e){} }
}
async function restoreAuth(){
  const t = localStorage.getItem('authToken');
  if (!t) return false;
  AUTH.token = t;
  try{
    const r = await authApi('/auth/me', {token:t});
    if (r && r.ok && r.user && !r.user.anon){
      AUTH.name = r.user.name; AUTH.perm = r.user.perm; AUTH.avatar = r.user.avatar || '';
      if (r.ip) _noteServerIP(r.ip);
      // 公网 IP 仅来自本平台桥接服务的回显（/whoami），不访问任何第三方服务
      api('/whoami').then(function(w){ if (w && w.client) _noteServerIP(w.client); }).catch(function(){});
      return true;
    }
  }catch(e){}
  localStorage.removeItem('authToken');
  AUTH = {token:'', name:'', perm:'', avatar:''};
  return false;
}

function fmtTime(ts){
  const d = new Date((ts||0)*1000);
  const p = n => String(n).padStart(2,'0');
  return d.getMonth()+1 + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}



async function moveQueue(cmdId, index){
  const i = parseInt(index) || 0;
  if (i <= 0){ cqAlert('请输入大于 0 的整数'); return; }
  try{
    await authApi('/queue/move', {cmd_id: cmdId, index: i});
    logLine('已将 ' + cmdId + ' 调整到第 ' + i + ' 位', 'ok');
    setTimeout(openAudit, 400);
  }catch(e){ cqAlert('调整失败：' + e.message); }
}


async function stopFromAudit(cmdId){
  if (!confirm('停止该任务？会同时中断当前生成并清空队列')) return;
  try{
    await authApi('/stop', {});
    logLine('已停止任务 ' + cmdId, 'err');
    setTimeout(openAudit, 500);
  }catch(e){ cqAlert('停止失败：' + e.message); }
}
async function deleteAudit(ts){
  if (!confirm('删除这条调用记录？')) return;
  try{ await authApi('/audit/delete', {ts}); logLine('已删除 1 条调用记录', 'warn'); openAudit(); }
  catch(e){ cqAlert('删除失败：' + e.message); }
}
async function clearAudit(){
  if (!confirm('清空全部调用日志？（不可恢复）')) return;
  try{ await authApi('/audit/clear', {}); logLine('已清空调用日志', 'err'); openAudit(); }
  catch(e){ cqAlert('清空失败：' + e.message); }
}
function resetSharedView(){
  try{
    S.gallery = [];
    S.logs = [];
    S.lastGen = null;
    S.pending = 0;
    LAST_LOG = {text:'', t:0};
    SEEN_IMAGES.clear();
    i2iImage = null;
    const g = document.getElementById('gallery'); if (g) g.innerHTML = '';
    const stage = document.getElementById('stage');
    if (stage) stage.innerHTML = '<div class="placeholder">还没有作品<br>左侧选好类别与模型，点「生成图像」</div>';
    const meta = document.getElementById('meta'); if (meta) meta.innerHTML = '';
    const log1 = document.getElementById('logBody'); if (log1) log1.innerHTML = '';
    const log2 = document.querySelector('#rail .log-body'); if (log2) log2.innerHTML = '';
    const live = document.getElementById('liveProgress');
    if (live){ live.style.display='none'; live.textContent=''; }
    const gen = document.getElementById('genBtn'); if (gen) gen.disabled = false;
    const pos = document.getElementById('pos'); if (pos) pos.value = '';
    const neg = document.getElementById('neg'); if (neg) neg.value = '';
    const pv = document.getElementById('i2iPreview'); if (pv) pv.style.display = 'none';
    const dz = document.getElementById('dropZone'); if (dz) dz.style.display = 'block';
    const fi = document.getElementById('fileInput'); if (fi) fi.value = '';
    const im = document.getElementById('i2iImg'); if (im) im.removeAttribute('src');
    const nm = document.getElementById('i2iName'); if (nm) nm.textContent = '';
    const vs = document.getElementById('videoStage');
    if (vs) vs.innerHTML = '<span style="color:var(--sub)">生成后这里显示视频</span>';
    const ms = document.getElementById('musicStage');
    if (ms) ms.innerHTML = '<span style="color:var(--sub)">生成后这里显示音频</span>';
  }catch(e){}
}
function logout(){
  resetSharedView();
  AUTH = {token:'', name:'', perm:'', avatar:''};
  localStorage.removeItem('authToken');
  applyAuthUI();
  backToIntro();
}
var _softRefreshBusy = false;
async function refreshPage(){
  if (_softRefreshBusy) return;
  _softRefreshBusy = true;
  var btn = document.getElementById('refreshBtn');
  var btnText = btn ? btn.textContent : '';
  if (btn){ btn.disabled = true; btn.textContent = '刷新中…'; }
  try{
    await api('/health'); setOnline(true);
    try{
      if (AUTH && AUTH.token){
        var me = await authApi('/auth/me', {token:AUTH.token});
        if (me && me.ok && me.user && !me.user.anon){
          AUTH.name = me.user.name; AUTH.perm = me.user.perm; AUTH.avatar = me.user.avatar || '';
        }
      }
    }catch(e){}
    try{ applyAuthUI(); }catch(e){}
    var mf = await api('/manifest');
    S.manifest = mf;
    var _wasDisplay = S.caseSel ? S.caseSel.display : null;
    var _wasStep = S.step;
    S.cases = (mf.plugins||[]).flatMap(p=>(p.cases||[]).map(c=>({...c, plugin:p.label||p.name})));
    try{ sessionStorage.setItem('manifestCache', JSON.stringify(mf)); }catch(e){}
    try{ await syncAllRankings(); }catch(e){}
    if (_wasDisplay !== null){
      var _nc = (S.cases || []).find(function(c){ return String(c.display) === String(_wasDisplay); });
      if (_nc) S.caseSel = _nc;
    }
    try{ if (_wasStep) slideTo(_wasStep); }catch(e){}
    try{
      var ui = await api('/ui');
      if (ui && typeof ui.llm_translate === 'boolean' && $('llmSw')) $('llmSw').checked = ui.llm_translate;
    }catch(e){}
    try{ if (AUTH && AUTH.name && typeof loadAccountPrefs === 'function') await loadAccountPrefs(); }catch(e){}
    try{ if (typeof refreshPayEntry === 'function') await refreshPayEntry(); }catch(e){}
    function _shown(id){
      var el = document.getElementById(id); if (!el) return false;
      try{ var cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden'; }catch(e){ return el.style.display !== 'none'; }
    }
    if (_shown('modelRankPage')){
      try{ await openRankModels(MODEL_CASE); }catch(e){}
    } else if (_shown('rankPage')){
      try{ await openRankEdit(); }catch(e){}
    } else if (_shown('usersPage')){
      try{ await loadUsers(); }catch(e){}
    } else if (_shown('auditPage')){
      try{ await openAudit(); }catch(e){}
    } else if (_shown('settingsPane')){
      try{ await initCustom(); }catch(e){}
      try{ if (typeof loadMyPlaza === 'function') await loadMyPlaza(); }catch(e){}
    } else if (CURRENT_TAB === 'plaza'){ try{ await loadPlaza(); }catch(e){} }
    else if (CURRENT_TAB === 'review'){ try{ await loadReview(); }catch(e){} }
    else if (CURRENT_TAB === 'traffic'){ try{ await loadTraffic(); }catch(e){} }
    else if (CURRENT_TAB === 'plan'){ try{ planRender(); }catch(e){} }
    else if (CURRENT_TAB === 'terminal'){ try{ terminalRender(); }catch(e){} }
    else if (CURRENT_TAB === 'chat'){ try{ await chatInit(); }catch(e){} }
    logLine('已刷新（保留登录）：清单、排行和当前页面已更新', 'ok');
    if (typeof toast === 'function'){ try{ toast('已刷新', 'ok'); }catch(e){} }
  }catch(e){
    logLine('刷新失败：' + ((e && e.message) || e), 'err');
    cqAlert('刷新失败：' + ((e && e.message) || e));
  }finally{
    _softRefreshBusy = false;
    if (btn){ btn.disabled = false; btn.textContent = btnText || '刷新'; }
  }
}

async function openAudit(){
  showPane('audit');
  const body = document.getElementById('auditBody');
  body.innerHTML = '<tr><td colspan="7" style="color:var(--sub)">加载中…</td></tr>';
  try{
    const r = await authApi('/audit', {}, 'GET');
    const items = (r && r.items) || [];
    if (!items.length){ body.innerHTML = '<tr><td colspan="7" style="color:var(--sub)">暂无记录</td></tr>'; return; }
    const canOrder = permRank(AUTH.perm) >= 5;
    body.innerHTML = items.map(it=>{
      const st = it.status || 'external';
      const stText = ({queued:'队列中', generating:'生成中', done:'已完成', failed:'失败',
                       cancelled:'已取消', external:'—'})[st] || st;
      const stColor = ({queued:'var(--sub)', generating:'var(--accent)', done:'var(--ok)',
                        failed:'var(--err)', cancelled:'var(--warn)', external:'var(--sub)'})[st] || 'var(--sub)';
      let stCell = `<span style="color:${stColor}">${esc(stText)}</span>`;
      if (st === 'queued'){
        stCell += ` <span style="color:var(--sub)">#${it.queue_pos || '?'}</span>`;
        if (canOrder && it.cmd_id){
          stCell += ` <input type="number" min="1" value="${it.queue_pos || 1}" title="输入第 i 位（排第几个生成）" aria-label="队列位置"
            class="queue-pos-input" data-action-change="moveQueue" data-id="${esc(it.cmd_id)}">`;
        }
      }
      if ((st === 'queued' || st === 'generating') && canOrder && it.cmd_id){
        stCell += ` <button type="button" class="btn danger btn-xs" data-action="stopFromAudit" data-id="${esc(it.cmd_id)}">停止</button>`;
      }
      const canBan = AUTH.perm === '终梦';
      const banBtn = canBan
        ? `<button type="button" class="btn danger" data-action="auditBan" data-ip="${esc(it.ip||'')}" data-user="${esc(it.user||'')}">封禁</button>`
        : '';
      return `<tr>
        <td>${fmtTime(it.ts)}</td>
        <td>${esc(it.ip||'')}</td>
        <td>${esc(it.kind||'')}</td>
        <td>${esc(it.user||'未登录')}</td>
        <td>${stCell}</td>
        <td><div class="act">
          ${banBtn}
          ${canBan ? `<button type="button" class="btn ghost" data-action="openLimit" data-user="${esc(it.user||'')}">限制</button>` : ''}
          ${canBan ? `<button type="button" class="btn ghost" data-action="jumpUser" data-user="${esc(it.user||'')}">查看用户</button>` : ''}
          ${canBan ? `<button type="button" class="btn white" data-action="auditWarn" data-user="${esc(it.user||'')}">警告</button>` : ''}
          <button type="button" class="btn ghost" data-action="openAuditImages" data-user="${esc(it.user||'')}" data-ts="${it.ts}">查看图片</button>
          ${permRank(AUTH.perm) >= 6 ? `<button type="button" class="btn danger" data-action="deleteAudit" data-ts="${it.ts}">删除</button>` : ''}
        </div></td></tr>`;
    }).join('');
  }catch(e){
    body.innerHTML = '<tr><td colspan="7" style="color:var(--err)">' + esc(e.message) + '</td></tr>';
  }
}

async function auditBan(ip, user){
  if (!confirm('封禁该用户/IP？')) return;
  try{ await authApi('/admin/ban', {ip, user}); logLine('已封禁 ' + (user||ip), 'err'); openAudit(); }
  catch(e){ cqAlert('失败：' + e.message); }
}
async function auditWarn(user){
  try{ await authApi('/admin/warn', {user, reason:'管理员警告'}); logLine('已警告 ' + user, 'warn'); }
  catch(e){ cqAlert('失败：' + e.message); }
}
function openLimit(user){
  LIMIT_TARGET = user;
  document.getElementById('limitUser').textContent = user || '未登录';
  document.getElementById('limitMask').style.display = 'flex';
}
async function submitLimit(){
  const count = +document.getElementById('limitCount').value || 0;
  const minutes = +document.getElementById('limitMinutes').value || 0;
  if (count <= 0 || minutes <= 0){ cqAlert('请填写正整数'); return; }
  try{
    await authApi('/admin/limit', {user: LIMIT_TARGET, count, minutes});
    document.getElementById('limitMask').style.display = 'none';
    logLine(`已限制 ${LIMIT_TARGET}：${minutes} 分钟内最多 ${count} 次`, 'warn');
  }catch(e){ cqAlert('失败：' + e.message); }
}
function jumpUser(name){
  showPane('users');
  loadUsers(name);
}


let PAY_WARNED = false;
async function refreshPayStatus(){
  const el = document.getElementById('payStatus');
  if (!el) return;
  if (permRank(AUTH.perm) < 7){ el.textContent = ''; return; }
  try{
    const r = await authApi('/pay/config', {}, 'GET');
    const qr = (r.qr_wx ? 1 : 0) + (r.qr_ali ? 1 : 0);
    const state = r.enabled ? '已开启' : (r.reason === 'qr_missing' ? '缺少收款码' : '已关闭');
    el.textContent = '支付入口：' + state + ' · 收款码 ' + qr + '/2';
    const g = document.getElementById('payGateBtn');
    if (g){
      g.textContent = r.enabled ? '关闭充值入口' : '开启充值入口';
      g.className = 'btn danger';
      g.style.display = (permRank(AUTH.perm) >= 7) ? '' : 'none';
    }
    el.style.color = r.enabled ? 'var(--ok)' : (r.reason === 'qr_missing' ? 'var(--err)' : 'var(--sub)');
    if (r.reason === 'qr_missing' && !PAY_WARNED){
      PAY_WARNED = true;
      logLine('⚠️ 收款码缺失（文件不存在或小于 10KB），充值入口已自动隐藏', 'err');
    }
  }catch(e){ el.textContent = ''; }
}

async function togglePayGate(){
  try{
    const r = await authApi('/pay/config', {}, 'GET');
    const want = !(r && r.enabled);
    if (!want && !confirm('关闭充值入口？所有人（包括你）都将看不到充值按钮')) return;
    await authApi('/pay/toggle', {enabled: want});
    logLine(want ? '充值入口已开启' : '充值入口已关闭', 'ok');
    await refreshPayStatus();
    refreshPayEntry();
  }catch(e){ cqAlert('操作失败：' + e.message); }
}
// 人员名单顶部按钮显隐
if (typeof applyAuthUI === 'function'){
  const _oldApply = applyAuthUI;
  applyAuthUI = function(){
    _oldApply();
    const g = document.getElementById('payGateBtn');
    if (g) g.style.display = (permRank(AUTH.perm) >= 7) ? '' : 'none';
  };
}
async function loadUsers(highlight){
  try { await refreshPayStatus(); } catch(e){}
  const body = document.getElementById('usersBody');
  body.innerHTML = '<tr><td colspan="7" style="color:var(--sub)">加载中…</td></tr>';
  try{
    const r = await authApi('/users', {}, 'GET');
    const users = (r && r.users) || [];
    const canEdit = AUTH.perm === '终梦';
    const _re = document.getElementById('rankEditBtn'); if (_re){ _re.style.display = 'block'; _re.textContent = canEdit ? '编辑排名' : '查看模型质量排行'; }
    const permOptions = (AUTH.perm === '终梦')
      ? ["尘间","步青","回廊","潮汐","云顶","苍穹","终梦"]
      : ["尘间","步青","回廊","潮汐","云顶","苍穹"];
    body.innerHTML = users.map(u=>{
      const sel = `<select data-action-change="setPerm" data-user="${esc(u.name)}" aria-label="权限" ${canEdit?'':'disabled'}>
        ${permOptions.map(p=>`<option ${p===u.perm?'selected':''}>${p}</option>`).join('')}
      </select>`;
      const act = canEdit
        ? `<button type="button" class="btn ghost" data-action="toggleBan" data-user="${esc(u.name)}" data-banned="${u.banned?1:0}" data-name="${esc(u.name)}" >${u.banned?'解封':'封禁'}</button>
           <button type="button" class="btn white" data-action="openDetail" data-user="${esc(u.name)}" data-name="${esc(u.name)}" >调用次数详情</button>
           <button type="button" class="btn ghost" data-action="openUserImages" data-user="${esc(u.name)}" data-name="${esc(u.name)}" >查看图片</button>
           <button type="button" class="btn danger" data-action="deleteUser" data-user="${esc(u.name)}" data-name="${esc(u.name)}" >删除</button>`
        : '';
      const hl = highlight && highlight === u.name ? ' style="background:rgba(63,208,201,.10)"' : '';
      const _created = u.created ? new Date(u.created * 1000) : null;
      const _date = _created ? (_created.getFullYear() + '/' + (_created.getMonth() + 1) + '/' + _created.getDate()) : '-';
      return `<tr${hl}><td>#${esc(String(u.uid||0))}</td><td>${esc(u.name)}</td>
        <td>${permColorHtml(u.perm)}</td>
        <td>${u.banned?'<span class="badge" style="color:var(--err)">已封禁</span>':'正常'}</td>
        <td style="color:var(--sub);font-size:var(--fs-xs)">${_date}</td>
        <td style="color:var(--sub);font-size:var(--fs-xs)">${esc(u.ip || '-')}</td>
        <td><div class="act">${sel}${act}</div></td></tr>`;
    }).join('');
  }catch(e){
    body.innerHTML = '<tr><td colspan="7" style="color:var(--err)">' + esc(e.message) + '</td></tr>';
  }
}




async function openAuditImages(user, ts){
  try{
    const r = await authApi('/audit', {}, 'GET');
    const row = ((r && r.items) || []).find(x => Math.abs((x.ts||0) - ts) < 0.001) || {};
    let pos = row.prompt || '';
    let neg = row.negative || '';
    // 兼容旧记录：prompt 字段里可能混着“反向提示词：”
    if (!neg && pos.indexOf('反向提示词') >= 0){
      const i = pos.indexOf('反向提示词');
      neg = pos.slice(i).replace(/^反向提示词[：:]\s*/, '');
      pos = pos.slice(0, i);
    }
    pos = String(pos).replace(/^正向提示词[：:]\s*/, '').trim();
    openImages((user||'未登录') + '（' + ((row.images||[]).length) + ' 张）', row.images || [],
               { prompt: pos, negative: String(neg).trim(), kind: row.kind || '' });
  }catch(e){ cqAlert('获取失败：' + e.message); }
}

function openImages(title, files, meta){
  document.getElementById('imgTitle').textContent = title || '';
  const body = document.getElementById('imgBody');
  body.innerHTML = '';
  if (meta && (meta.prompt || meta.negative)){
    const box = document.createElement('div');
    box.className = 'audit-prompt-full';
    let h = '';
    if (meta.prompt) h += '<div><b style="color:var(--accent)">正向：</b>' + esc(meta.prompt) + '</div>';
    if (meta.negative) h += '<div style="margin-top:8px"><b style="color:var(--warn)">反向：</b>' + esc(meta.negative) + '</div>';
    if (!meta.negative) h += '<div style="margin-top:6px;color:var(--sub);font-size:var(--fs-xs)">（该记录生成较早，未保存反向提示词）</div>';
    box.innerHTML = h;
    const cp = document.createElement('button');
    cp.className = 'btn ghost';
    cp.textContent = '复制提示词';
    cp.style.cssText = 'position:absolute;right:8px;top:8px;font-size:var(--fs-xs);padding:2px 8px';
    cp.onclick = function(ev){
      ev.stopPropagation();
      try{
        navigator.clipboard.writeText('正向：' + (meta.prompt||'') + (meta.negative ? ('\n反向：' + meta.negative) : ''));
        toast('已复制提示词','ok');
      }catch(e){ toast('复制失败：'+e.message,'err'); }
    };
    box.appendChild(cp);
    body.appendChild(box);
  }
  if (!files || !files.length){
    const d = document.createElement('div');
    d.style.color = 'var(--sub)';
    d.textContent = '暂无图片';
    body.appendChild(d);
  } else {
    files.forEach(f=>{
      const img = document.createElement('img');
      img.loading = 'lazy';
      img.src = BASE + '/image/' + f + '?token=' + encodeURIComponent(TOKEN) + '&thumb=1&w=512';
      img.onerror = function(){
        if (this.dataset.plaza) return;
        this.dataset.plaza = '1';
        this.src = BASE + '/plaza/img/' + encodeURIComponent(f) + '?token=' + encodeURIComponent(TOKEN) + '&thumb=1&w=512';
        this.onclick = ()=> window.open(BASE + '/plaza/img/' + encodeURIComponent(f) + '?token=' + encodeURIComponent(TOKEN), '_blank');
      };
      img.style.cssText = 'height:150px;border-radius:8px;border:1px solid var(--line);cursor:pointer';
      img.onclick = ()=> window.open(BASE + '/image/' + f + '?token=' + encodeURIComponent(TOKEN), '_blank');
      body.appendChild(img);
    });
  }
  document.getElementById('imgMask').style.display = 'flex';
}
async function openUserImages(name){
  try{
    const r = await authApi('/audit', {}, 'GET');
    const rows = ((r && r.items) || []).filter(x => (x.user||'未登录') === name);
    const files = [];
    rows.forEach(x => (x.images||[]).forEach(f => files.includes(f) || files.push(f)));
    try {
      const wr = await authApi('/plaza/user?user=' + encodeURIComponent(name), {}, 'GET');
      ((wr && wr.items) || []).forEach(w => {
        if (w.image && !files.includes(w.image)) files.push(w.image);
      });
    } catch(e){}
    if (name === AUTH.name) {
      try {
        const ir = await authApi('/images', {}, 'GET');
        ((ir && ir.files) || []).forEach(f => { if (!files.includes(f)) files.push(f); });
      } catch(e){}
    }
    openImages(name + '（' + files.length + ' 张）', files);
  }catch(e){ cqAlert('获取失败：' + e.message); }
}

async function openDetail(name){
  document.getElementById('detailUser').textContent = name || '未登录';
  document.getElementById('detailBody').textContent = '加载中…';
  document.getElementById('detailCount').textContent = '';
  document.getElementById('detailMask').style.display = 'flex';
  try{
    const r = await authApi('/audit', {}, 'GET');
    const rows = ((r && r.items) || []).filter(x => (x.user||'未登录') === (name||'未登录'));
    const body = document.getElementById('detailBody');
    document.getElementById('detailCount').textContent = '共 ' + rows.length + ' 次';
    if (!rows.length){ body.innerHTML = '<span style="color:var(--sub)">暂无调用记录</span>'; return; }
    body.innerHTML = rows.map(x => {
      const t = fmtTime(x.ts);
      const ip = esc(x.ip || '');
      const pr = esc((x.prompt || x.kind || '').slice(0, 80));
      return `<div>${t} | ${pr} | ${ip}</div>`;
    }).join('');
  }catch(e){
    document.getElementById('detailBody').textContent = '加载失败：' + e.message;
  }
}

async function deleteUser(user){
  if (!confirm('删除用户「' + user + '」？\n删除后 UID 会自动重新排列')) return;
  try{
    await authApi('/users/delete', {user});
    logLine('已删除用户：' + user + '（UID 已重排）', 'warn');
    loadUsers();
  }catch(e){ cqAlert('删除失败：' + e.message); }
}

async function setPerm(user, perm){
  try{ await authApi('/users/perm', {user, perm}); logLine(`${user} 权限改为 ${perm}`, 'ok'); }
  catch(e){ cqAlert('失败：' + e.message); }
}
async function toggleBan(user, banned){
  try{
    await authApi(banned ? '/admin/unban' : '/admin/ban', {user});
    loadUsers(user);
  }catch(e){ cqAlert('失败：' + e.message); }
}



function hasNative(){ return !!(window.pywebview && window.pywebview.api); }

async function initCustom(){
  const t = document.getElementById('titleInput');
  if (!t) return;
  try{
    if (hasNative() && window.pywebview.api.get_settings){
      const r = await window.pywebview.api.get_settings();
      if (r && r.title) t.value = r.title;
    }
  }catch(e){}
  document.getElementById('saveTitle').onclick = async ()=>{
    const v = (t.value || '').trim() || '苍穹小站·绘忆';
    const it = document.getElementById('introTitle');
    const bt = document.getElementById('brandTitle');
    if (it) it.textContent = v;
    if (bt) bt.textContent = v;
    try{
      if (hasNative() && window.pywebview.api.set_title) await window.pywebview.api.set_title(v);
      logLine('标题已保存：' + v, 'ok');
    }catch(e){ logLine('保存失败：' + e.message, 'err'); }
  };

  document.getElementById('pickCover').onclick = async ()=>{
    if (!hasNative()){ cqAlert('仅桌面版支持选择图片'); return; }
    try{
      const r = await window.pywebview.api.pick_cover();
      if (r && r.ok){
        const wheat = document.querySelector('#intro .wheat');
        if (wheat) wheat.style.backgroundImage = 'url(' + r.data + ')';
        document.getElementById('coverName').textContent = '已自定义';
        logLine('封面图已更新（重启后保留）', 'ok');
      } else if (r && r.error) { logLine('选择取消/失败：' + r.error, 'warn'); }
    }catch(e){ logLine('选择失败：' + e.message, 'err'); }
  };

  document.getElementById('pickBg').onclick = async ()=>{
    if (!hasNative()){ cqAlert('仅桌面版支持选择图片'); return; }
    try{
      const r = await window.pywebview.api.pick_bg();
      if (r && r.ok){
        document.body.style.setProperty('--custom-bg', 'url(' + r.data + ')');
        document.body.classList.add('has-custom-bg');
        const st = document.createElement('style');
        st.textContent = 'body::before{background-image:url("' + r.data + '") !important}';
        document.head.appendChild(st);
        document.getElementById('bgName').textContent = '已自定义';
        logLine('背景图已更新（重启后保留）', 'ok');
      } else if (r && r.error) { logLine('选择取消/失败：' + r.error, 'warn'); }
    }catch(e){ logLine('选择失败：' + e.message, 'err'); }
  };
}


// 直接绑定开始创作（避免事件委托被遮挡）
window.__startBound = false;
function bindStart(){
  const b = document.getElementById('startBtn');
  if (!b || b.__bound) return;
  b.__bound = true;
  b.addEventListener('click', function(ev){
    ev.stopPropagation();
    try{
      if (window.pywebview && window.pywebview.api && window.pywebview.api.debug_log)
        window.pywebview.api.debug_log('start-click');
    }catch(e){}
    if (AUTH && AUTH.name){ enterWorkspace(); } else { showAuth(true); }
  });
  window.__startBound = true;
}
document.addEventListener('DOMContentLoaded', bindStart);
setTimeout(bindStart, 300);




function setLiveProgress(text, done){
  const el = document.getElementById('liveProgress');
  if (!el) return;
  if (!text){ el.style.display = 'none'; el.textContent = ''; return; }
  el.style.display = 'block';
  el.textContent = text;
  el.style.color = done ? 'var(--ok)' : 'var(--accent)';
}

function thumbUrl(f){ return BASE + '/thumb/' + encodeURIComponent(f) + '?token=' + encodeURIComponent(TOKEN); }
function mediaUrl(f){
  return BASE + '/image/' + encodeURIComponent(f) + '?token=' + encodeURIComponent(TOKEN);
}
function showVideo(file){
  const box = document.getElementById('videoStage');
  box.innerHTML = '';
  const v = document.createElement('video');
  v.src = mediaUrl(file);
  v.controls = true; v.autoplay = true; v.loop = true;
  v.style.maxWidth = '100%'; v.style.borderRadius = '10px';
  box.appendChild(v);
  const vg = document.getElementById('videoGo'); if (vg) vg.disabled = false;
  const a = document.createElement('a'); a.href = mediaUrl(file); a.download = file;
  a.textContent = '保存视频'; a.style.color = 'var(--accent)'; a.style.fontSize = '12px';
  box.appendChild(a);
  logLine('视频已生成：' + file, 'ok');
}
function showAudio(file){
  const box = document.getElementById('musicStage');
  box.innerHTML = '';
  const au = document.createElement('audio');
  au.src = mediaUrl(file);
  au.controls = true; au.autoplay = true;
  au.style.width = '90%';
  box.appendChild(au);
  const mg = document.getElementById('musicGo'); if (mg) mg.disabled = false;
  const a = document.createElement('a'); a.href = mediaUrl(file); a.download = file;
  a.textContent = '保存音频'; a.style.color = 'var(--accent)'; a.style.fontSize = '12px';
  box.appendChild(a);
  logLine('音乐已生成：' + file, 'ok');
}

var videoRefData = "";
function videoRefSet(dataUrl, label){
  videoRefData = dataUrl || "";
  const img = document.getElementById('videoRefImg');
  const name = document.getElementById('videoRefName');
  const pv = document.getElementById('videoRefPreview');
  const cl = document.getElementById('videoRefClear');
  if (img) img.src = videoRefData;
  if (name) name.textContent = label || '';
  if (pv) pv.style.display = videoRefData ? 'block' : 'none';
  if (cl) cl.style.display = videoRefData ? 'inline-block' : 'none';
}
function videoRefPick(input){
  const f = input && input.files && input.files[0];
  if (!f) return;
  videoRefOpen(f, input);
}
function videoRefOpen(f, input){
  if (!f) return;
  if (!f.type || f.type.indexOf('image/') !== 0){ cqAlert('请选择图片文件'); if (input) input.value = ''; return; }
  const url = URL.createObjectURL(f);
  const im = new Image();
  im.onload = function(){
    try{
      const max = 1280, w0 = im.width, h0 = im.height;
      const sc = Math.min(1, max / Math.max(w0, h0));
      const w = Math.round(w0 * sc), h = Math.round(h0 * sc);
      const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
      const ctx = cv.getContext('2d');
      ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, w, h); ctx.drawImage(im, 0, 0, w, h);
      videoRefSet(cv.toDataURL('image/jpeg', 0.88), (f.name || '参考图') + ' · ' + w + '×' + h);
      URL.revokeObjectURL(url);
      logLine('已添加视频参考图：' + (f.name || '参考图'), 'ok');
    }catch(e){
      URL.revokeObjectURL(url);
      const fr = new FileReader();
      fr.onload = function(){ videoRefSet(fr.result, (f.name || '参考图')); logLine('已添加视频参考图：' + (f.name || '参考图'), 'ok'); };
      fr.onerror = function(){ cqAlert('图片读取失败'); };
      fr.readAsDataURL(f);
    }
  };
  im.onerror = function(){
    URL.revokeObjectURL(url);
    cqAlert('图片读取失败，请换一张试');
    if (input) input.value = '';
  };
  im.src = url;
}
function videoRefDrag(e, over){
  if (e){ e.preventDefault(); e.stopPropagation(); }
  const dz = document.getElementById('videoRefDrop');
  if (dz) dz.classList.toggle('over', !!over);
}
function videoRefDrop(e){
  if (e){ e.preventDefault(); e.stopPropagation(); }
  const dz = document.getElementById('videoRefDrop');
  if (dz) dz.classList.remove('over');
  const f = e && e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
  if (f) videoRefOpen(f, null);
}
function clearVideoRef(){
  videoRefSet('', '');
  const inp = document.getElementById('videoRefFile'); if (inp) inp.value = '';
}

async function videoGenerate(){
  const prompt = (document.getElementById('videoPrompt').value || '').trim();
  if (!prompt && !videoRefData){ cqAlert('请先写画面描述或选择参考图片'); return; }
  const res = document.getElementById('videoRes').value;
  const len = document.getElementById('videoLen').value;
  const fps = +document.getElementById('videoFps').value || 24;
  const frames = Math.round((parseInt(len) || 5) * fps / 4) * 4 + 1;
  const width = res === '480p' ? 640 : 960;
  const height = res === '480p' ? 368 : 544;
  const btn = document.getElementById('videoGo');
  btn.disabled = true;
  document.getElementById('videoStage').innerHTML = '<span style="color:var(--sub)">视频生成中…（看左侧日志）</span>';
  try{
    const payload = {
      prompt: prompt || '让参考图自然运动，镜头缓慢推进',
      negative: (document.getElementById('videoNeg').value || ''),
      width, height, frames, fps, steps: 8
    };
    if (videoRefData) payload.image = videoRefData;
    const r = await api('/video_gen', payload);
    logLine('视频任务已提交' + (videoRefData ? '（含参考图）' : '') + '：' + (r.cmd_id || ''), 'ok');
  }catch(e){
    btn.disabled = false;
    logLine('视频提交失败：' + e.message, 'err');
    document.getElementById('videoStage').innerHTML = '<span style="color:var(--err)">提交失败：' + esc(e.message) + '</span>';
  }
}

async function musicGenerate(){
  const tags = (document.getElementById('musicPrompt').value || '').trim();
  if (!tags){ cqAlert('请先写音乐描述'); return; }
  const chipTags = [...document.querySelectorAll('#musicTags .chipbtn.on')].map(x=>x.textContent).join(', ');
  const lyrics = document.getElementById('musicLyrics').value || '';
  const dur = parseInt(document.getElementById('musicLen').value) || 60;
  const bpm = +document.getElementById('musicBpm').value || 90;
  const btn = document.getElementById('musicGo');
  btn.disabled = true;
  document.getElementById('musicStage').innerHTML = '<span style="color:var(--sub)">音乐生成中…（看左侧日志）</span>';
  try{
    const r = await api('/music_gen', {
      tags: chipTags ? (tags + ', ' + chipTags) : tags,
      lyrics, duration: dur, bpm
    });
    logLine('音乐任务已提交：' + (r.cmd_id || ''), 'ok');
  }catch(e){
    btn.disabled = false;
    logLine('音乐提交失败：' + e.message, 'err');
    document.getElementById('musicStage').innerHTML = '<span style="color:var(--err)">提交失败：' + esc(e.message) + '</span>';
  }
}

// ================= 路由（唯一入口：switchTab） =================
// 所有页面都是 #viewWrap 或 body 下的平级面板，由 ROUTES 表统一描述：
//   pane  : 目标面板 id
//   after : 进入后执行的数据加载
//   nav   : 高亮哪个导航项（默认 key 本身）
const ROUTES = {
  t2i:       {pane:'mainLayout',    nav:'t2i'},
  i2i:       {pane:'mainLayout',    nav:'i2i'},
  video:     {pane:'videoPane',     nav:'video'},
  music:     {pane:'musicPane',     nav:'music'},
  settings:  {pane:'settingsPane',  nav:'settings', after:function(){ if (typeof loadMyPlaza === 'function') loadMyPlaza(); }},
  chat:      {pane:'chatPage',      nav:'chat',     after:function(){ if (typeof chatInit === 'function') chatInit(); }},
  plaza:     {pane:'plazaPage',     nav:'plaza',    after:function(){ if (typeof loadPlaza === 'function') loadPlaza(); }},
  plan:      {pane:'planPage',      nav:'plan',     after:function(){ if (typeof planRender === 'function') planRender(); }},
  terminal:  {pane:'terminalPage',  nav:'terminal', after:function(){ if (typeof terminalRender === 'function') terminalRender(); }},
  review:    {pane:'reviewPage',    nav:'review',   after:function(){ if (typeof loadReview === 'function') loadReview(); }},
  traffic:   {pane:'trafficPage',   nav:'traffic',  after:function(){ if (typeof loadTraffic === 'function') loadTraffic(); }},
  audit:     {pane:'auditPage',     nav:'audit',    after:function(){ if (typeof openAudit === 'function') openAudit(); }},
  users:     {pane:'usersPage',     nav:'users',    after:function(){ if (typeof loadUsers === 'function') loadUsers(); }},
  rank:      {pane:'rankPage',      nav:'users'},
  modelRank: {pane:'modelRankPage', nav:'users'}
};
const PANE_IDS = ['mainLayout','settingsPane','videoPane','musicPane','plazaPage','planPage','terminalPage','chatPage','reviewPage','trafficPage','auditPage','usersPage','rankPage','modelRankPage'];
let CURRENT_TAB = 't2i';
let SWITCHING = false;

function _prefersReducedMotion(){
  try{ return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }catch(e){ return false; }
}
function _navItems(){
  return Array.from(document.querySelectorAll('.tab[data-tab], .nav-more-item[data-tab]'));
}
function _setNavActive(key){
  _navItems().forEach(function(el){
    var on = (el.dataset.tab || '') === key;
    el.classList.toggle('active', on);
    if (el.getAttribute('role') === 'tab') el.setAttribute('aria-selected', on ? 'true' : 'false');
    if (on && el.classList.contains('nav-more-item')){
      var more = document.getElementById('navMoreBtn');
      if (more) more.classList.add('has-active');
    }
  });
}
function _showPane(id){
  PANE_IDS.forEach(function(x){
    var el = document.getElementById(x);
    if (!el) return;
    if (x !== id){ el.style.display = 'none'; return; }
    el.style.display = (x === 'mainLayout') ? 'grid' : ((x === 'planPage') ? 'flex' : 'block');
  });
  if (id === 'settingsPane') requestAnimationFrame(function(){ try{ drawFontPicker(); }catch(e){} });
}
function _enter(key, opts){
  var r = ROUTES[key];
  _setNavActive(r.nav || key);
  _showPane(r.pane);
  var box = document.getElementById('i2iBox');
  if (box) box.style.display = (key === 'i2i') ? 'block' : 'none';
  document.body.classList.toggle('i2i-mode', key === 'i2i');
  try{ if (opts && opts.after) opts.after(); else if (r.after) r.after(); }catch(e){ if (window.console) console.error(e); }
}

// 唯一切换入口：switchTab(key, opts?)
function switchTab(key, opts){
  if (!ROUTES[key]) key = 't2i';
  var prevKey = CURRENT_TAB;
  var prev = ROUTES[prevKey];
  var next = ROUTES[key];
  CURRENT_TAB = key;
  try{ closeNavMore(); }catch(e){}
  var wrap = document.getElementById('viewWrap');
  var bothInWrap = wrap && prev && next && prev.pane !== next.pane &&
      wrap.contains(document.getElementById(prev.pane)) && wrap.contains(document.getElementById(next.pane));
  if (!bothInWrap || _prefersReducedMotion() || SWITCHING){
    _enter(key, opts);
    return;
  }
  SWITCHING = true;
  var prevEl = document.getElementById(prev.pane);
  var nextEl = document.getElementById(next.pane);
  // 计算方向：按导航顺序判断，越靠右的入口 → 内容左移
  var order = ['t2i','i2i','video','music','settings','plaza','plan','terminal','chat','review','traffic','audit','users'];
  var dir = order.indexOf(key) >= order.indexOf(prevKey) ? 1 : -1;
  try{
    if (prevEl){ prevEl.style.transition = 'transform .2s ease, opacity .2s ease'; prevEl.style.transform = 'translateX(' + (-70 * dir) + 'px)'; prevEl.style.opacity = '.2'; }
    if (nextEl){ nextEl.style.display = (next.pane === 'mainLayout') ? 'grid' : ((next.pane === 'planPage') ? 'flex' : 'block'); nextEl.style.transition = 'none'; nextEl.style.transform = 'translateX(' + (70 * dir) + 'px)'; nextEl.style.opacity = '.2'; }
  }catch(e){}
  setTimeout(function(){
    try{
      if (prevEl){ prevEl.style.transition = ''; prevEl.style.transform = ''; prevEl.style.opacity = ''; }
      _enter(key, opts);
      if (nextEl){
        nextEl.style.transition = 'none'; nextEl.style.transform = 'translateX(' + (-70 * dir) + 'px)'; nextEl.style.opacity = '.2';
        requestAnimationFrame(function(){
          nextEl.style.transition = 'transform .22s ease, opacity .22s ease';
          nextEl.style.transform = 'translateX(0)'; nextEl.style.opacity = '1';
          setTimeout(function(){ nextEl.style.transition = ''; nextEl.style.transform = ''; nextEl.style.opacity = ''; SWITCHING = false; }, 240);
        });
      } else { SWITCHING = false; }
    }catch(e){ SWITCHING = false; }
  }, 200);
}

// 兼容旧调用：showPane('main'|'settings'|'audit'|'users'|'rank'|'modelRank'|'plaza'|...)
// 仅切换可见面板与导航高亮，不触发路由的 after 数据加载（避免与 openAudit/loadUsers 互相递归）
function showPane(which){
  if (which === 'main') which = 't2i';
  if (!ROUTES[which]) which = 't2i';
  CURRENT_TAB = which;
  _enter(which, {after: function(){}});
}

// ---------- 管理下拉菜单 ----------
function openNavMore(){
  var box = document.getElementById('navMore'); var btn = document.getElementById('navMoreBtn');
  if (!box || !btn) return;
  box.classList.add('open'); btn.setAttribute('aria-expanded', 'true');
  var first = box.querySelector('.nav-more-item:not([hidden])');
  if (first) try{ first.focus(); }catch(e){}
}
function closeNavMore(){
  var box = document.getElementById('navMore'); var btn = document.getElementById('navMoreBtn');
  if (!box || !btn || !box.classList.contains('open')) return;
  box.classList.remove('open'); btn.setAttribute('aria-expanded', 'false');
}

// ---------- 导航初始化：点击 + 键盘（方向键 / Home / End / Esc） ----------
function initNav(){
  var items = _navItems();
  items.forEach(function(el){
    if (el.__navBound) return;
    el.__navBound = true;
    el.addEventListener('click', function(){ switchTab(el.dataset.tab || 't2i'); });
  });
  var moreBtn = document.getElementById('navMoreBtn');
  if (moreBtn && !moreBtn.__bound){
    moreBtn.__bound = true;
    moreBtn.addEventListener('click', function(ev){
      ev.stopPropagation();
      var box = document.getElementById('navMore');
      if (box && box.classList.contains('open')) closeNavMore(); else openNavMore();
    });
    document.addEventListener('click', function(ev){
      var box = document.getElementById('navMore');
      if (box && box.classList.contains('open') && !box.contains(ev.target)) closeNavMore();
    });
    document.addEventListener('keydown', function(ev){ if (ev.key === 'Escape') closeNavMore(); });
  }
  var tablist = document.querySelector('.tabs[role="tablist"]');
  if (tablist && !tablist.__keyBound){
    tablist.__keyBound = true;
    tablist.addEventListener('keydown', function(ev){
      var tabs = Array.from(tablist.querySelectorAll('.tab[data-tab]')).filter(function(t){ return !t.hidden; });
      var i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      var n = -1;
      if (ev.key === 'ArrowRight') n = (i + 1) % tabs.length;
      else if (ev.key === 'ArrowLeft') n = (i - 1 + tabs.length) % tabs.length;
      else if (ev.key === 'Home') n = 0;
      else if (ev.key === 'End') n = tabs.length - 1;
      if (n >= 0){ ev.preventDefault(); tabs[n].focus(); switchTab(tabs[n].dataset.tab); }
    });
  }
  _setNavActive(CURRENT_TAB);
  var menu = document.getElementById('navMoreMenu');
  if (menu && !menu.__keyBound){
    menu.__keyBound = true;
    menu.addEventListener('keydown', function(ev){
      var its = Array.from(menu.querySelectorAll('.nav-more-item')).filter(function(t){ return !t.hidden; });
      var i = its.indexOf(document.activeElement);
      if (i < 0) return;
      if (ev.key === 'ArrowDown'){ ev.preventDefault(); its[(i + 1) % its.length].focus(); }
      else if (ev.key === 'ArrowUp'){ ev.preventDefault(); its[(i - 1 + its.length) % its.length].focus(); }
      else if (ev.key === 'Escape'){ ev.preventDefault(); closeNavMore(); var b = document.getElementById('navMoreBtn'); if (b) b.focus(); }
    });
  }
}

function esc(s){ return String(s ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }

// boot 由 js/main.js 在全部功能模块加载完成后统一调用，保证 monkey-patch 生效
window.__CQ_BOOT__ = boot;

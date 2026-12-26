
/* ================= 好图广场 / 审批 / 流量 ================= */
var PLAZA_UP = { file: '', data: '', ref: '', refRemove: false };

function plazaImg(file, w){
  var u = BASE + '/plaza/img/' + encodeURIComponent(file) + '?token=' + encodeURIComponent(TOKEN);
  if (w) u += '&thumb=1&w=' + w;
  return u;
}
function avatarUrl(name){
  return BASE + '/avatar/' + encodeURIComponent(name) + '?token=' + encodeURIComponent(TOKEN);
}
function avatarHtml(name, avatar){
  if (avatar) return '<img class="plaza-avatar" src="' + avatarUrl(name) + '" alt="">';
  return '<span class="plaza-avatar plaza-avatar-fb">' + esc((name || '?').slice(0, 1)) + '</span>';
}
function plazaStatusText(s){
  return ({pending:'审批中', approved:'已通过', rejected:'已打回'})[s] || s || '';
}
function plazaPinText(it){
  if (!it || !it.pin) return '';
  if (it.pin_until) return '置顶 ' + it.pin + ' · 至 ' + new Date(it.pin_until * 1000).toLocaleString();
  return '置顶 ' + it.pin + ' · 永久';
}
function plazaSpecText(it){
  var parts = [];
  if (it.width && it.height) parts.push(it.width + '×' + it.height);
  parts.push('步数 ' + (it.steps ? it.steps : '-'));
  parts.push('画质档位 ' + (it.tier ? it.tier : '-'));
  return parts.join(' · ');
}
function plazaRefRow(it){
  var hasRef = !!it.ref_image;
  var dn = (it.denoise !== undefined && it.denoise !== null && Number(it.denoise) > 0) ? Number(it.denoise) : 0;
  if (!hasRef && !dn) return '';
  var h = '<div class="plaza-refrow">';
  if (hasRef) h += '<img class="plaza-refthumb" src="' + plazaImg(it.ref_image, 256) + '" loading="lazy" alt="原图" title="原图">';
  if (dn) h += '<span class="plaza-denoise">重绘幅度 ' + dn.toFixed(2) + '</span>';
  return h + '</div>';
}
function plazaCard(it, mine){
  var av = avatarHtml(it.author, it.author_avatar);
  var pin = plazaPinText(it);
  var _click = (PLAZA_TAKEDOWN && it.status === 'approved') ? 'data-action="takedownPlaza"' : 'data-action="openPlazaItem"';
  var _repub = it.status === 'rejected' ? ('<button type="button" class="btn" style="font-size:var(--fs-xs);padding:2px 8px" data-action="resubmitPlaza" data-stop="1" data-id="' + it.id + '">重新发布</button>') : '';
  var _mine = '';
  var _title = it.title ? ('<div data-no-i18n="1" style="font-size:var(--fs-xs);color:var(--accent);font-weight:600;margin-top:6px">' + esc(it.title) + '</div>') : '';
  return '<div class="plaza-card" ' + _click + ' data-id="' + it.id + '" role="button" tabindex="0">' +
    '<img class="plaza-cover" src="' + plazaImg(it.image, 512) + '" loading="lazy" alt="">' +
    '<div class="plaza-card-body">' +
      '<div class="plaza-card-top"><span class="plaza-id">#' + it.id + '</span>' + av +
        '<b>' + esc(it.author || '') + '</b>' +
        '<span class="badge p' + permRank(it.author_perm) + '">' + esc(it.author_perm || '') + '</span>' +
        '<span class="spacer"></span>' + _repub + _mine +
        (it.status === 'approved' ? '' : '<span class="plaza-status ' + esc(it.status || '') + '">' + esc(plazaStatusText(it.status)) + '</span>') + '</div>' +
      _title +
      '<div class="plaza-card-prompt">' + esc((it.prompt || '').slice(0, 160)) + '</div>' +
      plazaRefRow(it) +
      '<div class="plaza-card-meta">' + esc([plazaSpecText(it), it.model].filter(Boolean).join(' · ')) + (pin ? ' · ' + esc(pin) : '') + '</div>' +
      (it.status === 'rejected' && it.reject_reason ? '<div class="plaza-card-meta" style="color:var(--err)">打回理由：' + esc(it.reject_reason) + '</div>' : '') +
    '</div></div>';
}
async function loadPlaza(){
  var box = document.getElementById('plazaGrid');
  if (!box) return;
  box.innerHTML = '<div class="hint">加载中…</div>';
  try{
    var r = await authApi('/plaza', null, 'GET');
    var items = ((r && r.items) || []).filter(function(it){ return it.status === 'approved'; });
    var _q = ((document.getElementById('plazaSearch') || {}).value || '').trim().toLowerCase();
    if (_q) items = items.filter(function(it){
      return String(it.id).indexOf(_q) >= 0 || String(it.author || '').toLowerCase().indexOf(_q) >= 0 || String(it.title || '').toLowerCase().indexOf(_q) >= 0;
    });
    if (!items.length){
      box.innerHTML = '<div class="hint">还没有作品，点右上角「分享作品」发第一张。</div>';
      return;
    }
    box.innerHTML = items.map(plazaCard).join('');
  }catch(e){
    box.innerHTML = '<div class="hint" style="color:var(--err)">加载失败：' + esc(e.message) + '</div>';
  }
}
async function loadMyPlaza(){
  var box = document.getElementById('myPlazaGrid');
  if (!box) return;
  box.innerHTML = '<div class="hint">加载中…</div>';
  try{
    var r = await authApi('/plaza', null, 'GET');
    var items = ((r && r.items) || []).filter(function(it){ return it.author === AUTH.name; });
    if (!items.length){
      box.innerHTML = '<div class="hint">你还没有发布作品，点「分享作品」发第一张。</div>';
      return;
    }
    box.innerHTML = items.map(function(it){ return plazaCard(it, true); }).join('');
  }catch(e){
    box.innerHTML = '<div class="hint" style="color:var(--err)">加载失败：' + esc(e.message) + '</div>';
  }
}
async function openPlazaItem(id){
  try{
    var r = await authApi('/plaza/item?id=' + encodeURIComponent(id), null, 'GET');
    var it = r && r.item;
    if (!it) throw new Error('作品不存在');
    document.getElementById('plazaDId').textContent = it.id;
    document.getElementById('plazaDAuthor').textContent = it.author || '';
    document.getElementById('plazaDPerm').textContent = it.author_perm || '';
    document.getElementById('plazaDPerm').className = 'badge p' + permRank(it.author_perm);
    document.getElementById('plazaDAvatarBox').innerHTML = avatarHtml(it.author, it.author_avatar);
    var _dt = document.getElementById('plazaDTitle'); if (_dt) _dt.textContent = it.title || '';
    document.getElementById('plazaDStatus').textContent = plazaStatusText(it.status);
    document.getElementById('plazaDStatus').className = 'plaza-status ' + (it.status || '');
    document.getElementById('plazaDImage').src = plazaImg(it.image, 1024);
    (function(){
      var _rw = document.getElementById('plazaDRefWrap');
      var _ri = document.getElementById('plazaDRef');
      var _rd = document.getElementById('plazaDDenoise');
      var _hasRef = !!it.ref_image;
      var _dn = (it.denoise !== undefined && it.denoise !== null && Number(it.denoise) > 0) ? Number(it.denoise) : 0;
      if (_rw) _rw.style.display = (_hasRef || _dn) ? '' : 'none';
      if (_ri){ if (_hasRef){ _ri.src = plazaImg(it.ref_image, 1024); _ri.style.display = ''; } else { _ri.removeAttribute('src'); _ri.style.display = 'none'; } }
      if (_rd) _rd.textContent = _dn ? ('重绘幅度 ' + _dn.toFixed(2)) : '';
    })();
    document.getElementById('plazaDPrompt').textContent = it.prompt || '';
    var _spec = plazaSpecText(it);
    document.getElementById('plazaDModel').textContent = (_spec ? _spec + ' · ' : '') + '模型：' + (it.model || '');
    var _pinText = plazaPinText(it);
    if (it.status === 'rejected' && it.reject_reason) _pinText += ( _pinText ? ' · ' : '') + '打回理由：' + it.reject_reason;
    document.getElementById('plazaDPin').textContent = _pinText;
    var _dl = document.getElementById('plazaDDownload');
    if (_dl){ _dl.href = plazaImg(it.image); _dl.setAttribute('download', (it.author || 'work') + '_' + it.id + '.png'); }
    var _own = it.author === AUTH.name;
    var _ed = document.getElementById('plazaDEdit');
    if (_ed){ _ed.style.display = _own ? '' : 'none'; _ed.onclick = function(){ document.getElementById('plazaDetailMask').style.display = 'none'; resubmitPlaza(it.id); }; }
    var _del = document.getElementById('plazaDDelete');
    if (_del){ _del.style.display = _own ? '' : 'none'; _del.onclick = function(){ document.getElementById('plazaDetailMask').style.display = 'none'; deletePlaza(it.id); }; }
    document.getElementById('plazaDetailMask').style.display = 'flex';
  }catch(e){ cqAlert('加载失败：' + e.message); }
}
async function loadReview(){
  var box = document.getElementById('reviewList');
  if (!box) return;
  box.innerHTML = '<div class="hint">加载中…</div>';
  try{
    var r = await authApi('/plaza/review', null, 'GET');
    var items = (r && r.items) || [];
    if (!items.length){ box.innerHTML = '<div class="hint">暂无待审批作品。</div>'; return; }
    box.innerHTML = items.map(function(it){
      return '<div class="plaza-card" style="cursor:default">' +
        '<img class="plaza-cover" src="' + plazaImg(it.image, 512) + '" loading="lazy" alt="">' +
        '<div class="plaza-card-body">' +
          '<div class="plaza-card-top"><span class="plaza-id">#' + it.id + '</span>' + avatarHtml(it.author, it.author_avatar) +
            '<b>' + esc(it.author || '') + '</b><span class="badge p' + permRank(it.author_perm) + '">' + esc(it.author_perm || '') + '</span></div>' +
          (it.title ? '<div data-no-i18n="1" style="font-size:var(--fs-xs);color:var(--accent);font-weight:600;margin-top:5px">' + esc(it.title) + '</div>' : '') +
          '<div class="plaza-card-prompt">' + esc((it.prompt || '').slice(0, 200)) + '</div>' +
          '<div class="plaza-card-meta">' + esc([plazaSpecText(it), it.model].filter(Boolean).join(' · ')) + '</div>' +
          plazaRefRow(it) +
          '<div class="plaza-review-btns">' +
            '<button type="button" class="btn" data-action="reviewPlaza" data-id="' + it.id + '" data-verdict="approve">通过</button>' +
            '<button type="button" class="btn danger" data-action="showRejectBox" data-id="' + it.id + '">打回</button>' +
          '</div>' +
          '<div id="rejectBox' + it.id + '" style="display:none;margin-top:6px">' +
            '<textarea id="rejectReason' + it.id + '" placeholder="填写打回理由" style="min-height:52px"></textarea>' +
            '<div style="display:flex;justify-content:flex-end;gap:6px;margin-top:6px">' +
              '<button type="button" class="btn ghost" data-action="hideRejectBox" data-id="' + it.id + '">取消</button>' +
              '<button type="button" class="btn danger" data-action="confirmReject" data-id="' + it.id + '">确认打回</button>' +
            '</div>' +
          '</div>' +
        '</div></div>';
    }).join('');
  }catch(e){ box.innerHTML = '<div class="hint" style="color:var(--err)">加载失败：' + esc(e.message) + '</div>'; }
  try { loadModelReview(); } catch(e){}
}
function showRejectBox(id){
  var el = document.getElementById('rejectBox' + id);
  if (el) el.style.display = 'block';
}
function hideRejectBox(id){
  var el = document.getElementById('rejectBox' + id);
  if (el) el.style.display = 'none';
}
async function confirmReject(id){
  var el = document.getElementById('rejectReason' + id);
  var reason = el ? el.value.trim() : '';
  if (!reason){ cqAlert('请填写打回理由'); return; }
  await reviewPlaza(id, 'reject', reason);
}
async function reviewPlaza(id, action, reason){
  try{
    var body = {id: id, action: action};
    if (action === 'reject') body.reason = reason || '';
    await authApi('/plaza/review', body);
    logLine('审批 #' + id + (action === 'approve' ? ' 已通过' : ' 已打回'), 'ok');
    loadReview();
    loadPlaza();
    loadMyPlaza();
  }catch(e){ cqAlert('操作失败：' + e.message); }
}
async function loadTraffic(){
  var box = document.getElementById('trafficList');
  if (!box) return;
  box.innerHTML = '<div class="hint">加载中…</div>';
  try{
    var r = await authApi('/plaza/traffic', null, 'GET');
    var items = (r && r.items) || [];
    if (!items.length){ box.innerHTML = '<div class="hint">暂无可置顶作品。</div>'; return; }
    box.innerHTML = items.map(function(it){
      var cur = it.pin ? ('当前：置顶 ' + it.pin + ' · ' + (it.pin_until ? new Date(it.pin_until * 1000).toLocaleString() : '永久')) : '当前：未置顶';
      return '<div class="traffic-row">' +
        '<div><b>#' + it.id + '</b></div>' +
        '<div class="traffic-author">' + avatarHtml(it.author, it.author_avatar) + '<b>' + esc(it.author || '') + '</b>' +
          '<span class="badge p' + permRank(it.author_perm) + '">' + esc(it.author_perm || '') + '</span>' +
          (it.title ? '<span data-no-i18n="1" style="color:var(--accent);font-size:var(--fs-xs)">' + esc(it.title) + '</span>' : '') +
          '<span class="hint" style="color:var(--sub);font-size:var(--fs-xs)">' + esc(cur) + '</span></div>' +
        '<input id="pinA' + it.id + '" type="number" min="0" value="' + (it.pin || 0) + '" placeholder="置顶量" title="置顶量（越大越靠前）">' +
        '<input id="pinT' + it.id + '" type="text" value="' + (it.pin_until ? '' : 'INF') + '" placeholder="小时 / INF" title="置顶时间">' +
        '<button type="button" class="btn" data-action="savePin" data-id="' + it.id + '">保存</button>' +
        '<button type="button" class="btn ghost" data-action="openPlazaItem" data-id="' + it.id + '">查看详情</button>' +
      '</div>';
    }).join('');
  }catch(e){ box.innerHTML = '<div class="hint" style="color:var(--err)">加载失败：' + esc(e.message) + '</div>'; }
}
async function savePin(id){
  var amount = (document.getElementById('pinA' + id) || {}).value || '0';
  var time = (document.getElementById('pinT' + id) || {}).value || 'INF';
  try{
    await authApi('/plaza/pin', {id: id, amount: amount, time: time});
    logLine('已更新 #' + id + ' 置顶', 'ok');
    loadTraffic();
    loadPlaza();
  }catch(e){ cqAlert('保存失败：' + e.message); }
}
var PLAZA_TAKEDOWN = false;
function toggleTakedown(){
  PLAZA_TAKEDOWN = !PLAZA_TAKEDOWN;
  var b = document.getElementById('plazaTakedownBtn');
  if (b){ b.textContent = PLAZA_TAKEDOWN ? '取消下架' : '下架'; b.className = PLAZA_TAKEDOWN ? 'btn ghost' : 'btn danger'; }
  loadPlaza();
}
async function takedownPlaza(id){
  if (!confirm('确定下架该作品？下架后作者个人空间会显示已打回。')) return;
  try{
    await authApi('/plaza/takedown', {id: id, reason: '管理员下架'});
    PLAZA_TAKEDOWN = false;
    var b = document.getElementById('plazaTakedownBtn');
    if (b){ b.textContent = '下架'; b.className = 'btn danger'; }
    loadPlaza();
    loadMyPlaza();
  }catch(e){ cqAlert('下架失败：' + e.message); }
}
var PLAZA_EDIT_ID = null;
async function resubmitPlaza(id){
  try{
    var r = await authApi('/plaza/item?id=' + encodeURIComponent(id), null, 'GET');
    var it = r && r.item;
    if (!it) throw new Error('作品不存在');
    PLAZA_EDIT_ID = id;
    PLAZA_UP = {file:'', data:'', ref:'', refRemove:false};
    var q = function(x){ return document.getElementById(x); };
    q('plazaUpPreview').src = plazaImg(it.image, 1024);
    var _rp2 = q('plazaUpRefPreview');
    if (_rp2){ if (it.ref_image) _rp2.src = plazaImg(it.ref_image, 512); else _rp2.removeAttribute('src'); }
    q('plazaUpDenoise').value = (it.denoise !== undefined && it.denoise !== null && Number(it.denoise) > 0) ? Number(it.denoise).toFixed(2) : '';
    q('plazaUpTitle').value = it.title || '';
    q('plazaUpPrompt').value = it.prompt || '';
    q('plazaUpModel').value = it.model || '';
    q('plazaUpW').value = it.width || '';
    q('plazaUpH').value = it.height || '';
    q('plazaUpSteps').value = it.steps || '';
    q('plazaUpTier').value = it.tier || '';
    q('plazaUpMsg').textContent = '编辑/重新发布：修改后提交，会重新进入审批';
    q('plazaUploadMask').style.display = 'flex';
  }catch(e){ cqAlert('打开失败：' + e.message); }
}
async function deletePlaza(id){
  if (!confirm('确定删除作品 #' + id + '？删除后不可恢复。')) return;
  try{
    await authApi('/plaza/delete', {id: id});
    loadMyPlaza();
    loadPlaza();
  }catch(e){ cqAlert('删除失败：' + e.message); }
}
function openPlazaUpload(){
  PLAZA_EDIT_ID = null;
  PLAZA_UP = {file:'', data:'', ref:'', refRemove:false};
  var _rp0 = document.getElementById('plazaUpRefPreview'); if (_rp0) _rp0.removeAttribute('src');
  var _rf0 = document.getElementById('plazaUpRefFile'); if (_rf0) _rf0.value = '';
  var _pd0 = document.getElementById('plazaUpDenoise'); if (_pd0) _pd0.value = '';
  document.getElementById('plazaUpPreview').removeAttribute('src');
  document.getElementById('plazaUpTitle').value = '';
  document.getElementById('plazaUpPrompt').value = '';
  document.getElementById('plazaUpModel').value = '';
  ['plazaUpW','plazaUpH','plazaUpSteps','plazaUpTier'].forEach(function(id){ var el=document.getElementById(id); if(el) el.value=''; });
  document.getElementById('plazaUpMsg').textContent = '';
  document.getElementById('plazaUploadMask').style.display = 'flex';
}
function useLatestPlaza(){
  var g = S.lastGen;
  if (!g || !g.file){ cqAlert('还没有生成完成的图片，先生成一张'); return; }
  PLAZA_UP = {file: g.file, data: '', ref: g.ref || '', refRemove: false};
  document.getElementById('plazaUpPreview').src = BASE + '/image/' + encodeURIComponent(g.file) + '?token=' + encodeURIComponent(TOKEN) + '&thumb=1&w=1024';
  var _rp = document.getElementById('plazaUpRefPreview'); if (_rp){ if (g.ref) _rp.src = g.ref; else _rp.removeAttribute('src'); }
  var _pdn = document.getElementById('plazaUpDenoise');
  if (_pdn) _pdn.value = (g.denoise !== undefined && g.denoise !== null && Number(g.denoise) > 0) ? Number(g.denoise).toFixed(2) : '';
  var _p = '正向提示词：' + (g.prompt || '');
  if (g.negative) _p += ' 反向提示词：' + g.negative;
  document.getElementById('plazaUpPrompt').value = _p;
  document.getElementById('plazaUpModel').value = g.model || '';
  var _spec = {plazaUpW:g.width, plazaUpH:g.height, plazaUpSteps:g.steps, plazaUpTier:g.tier};
  Object.keys(_spec).forEach(function(id){ var el=document.getElementById(id); if(el) el.value = _spec[id] || ''; });
  document.getElementById('plazaUpMsg').textContent = '已读取最新生成：' + g.file;
}
async function submitPlaza(){
  var title = document.getElementById('plazaUpTitle').value.trim();
  var prompt = document.getElementById('plazaUpPrompt').value.trim();
  var model = document.getElementById('plazaUpModel').value.trim();
  var msg = document.getElementById('plazaUpMsg');
  if (!prompt){ msg.textContent = '请填写完整提示词'; return; }
  if (!PLAZA_UP.file && !PLAZA_UP.data && !PLAZA_EDIT_ID){ msg.textContent = '请选择图片或点「最新生成」'; return; }
  function _num(id){ var el=document.getElementById(id); return el ? (parseInt(el.value) || 0) : 0; }
  var width=_num('plazaUpW'), height=_num('plazaUpH'), steps=_num('plazaUpSteps'), tier=_num('plazaUpTier');
  var body = {title: title, prompt: prompt, model: model, width: width, height: height, steps: steps, tier: tier};
  var _pdn = document.getElementById('plazaUpDenoise');
  if (_pdn && _pdn.value !== ''){ var _dnv = parseFloat(_pdn.value); if (!isNaN(_dnv)) body.denoise = _dnv; }
  if (PLAZA_UP.ref) body.ref_data = PLAZA_UP.ref;
  if (PLAZA_UP.refRemove) body.ref_remove = true;
  if (PLAZA_UP.file) body.image_file = PLAZA_UP.file;
  else if (PLAZA_UP.data) body.image_data = PLAZA_UP.data;
  msg.textContent = '上传中…';
  try{
    var _api = PLAZA_EDIT_ID ? '/plaza/update' : '/plaza/upload';
    if (PLAZA_EDIT_ID) body.id = PLAZA_EDIT_ID;
    var r = await authApi(_api, body);
    msg.textContent = '已提交 #' + (r.id || PLAZA_EDIT_ID || '') + '，审批中…';
    PLAZA_EDIT_ID = null;
    setTimeout(function(){
      document.getElementById('plazaUploadMask').style.display = 'none';
      loadPlaza();
    }, 1200);
  }catch(e){ msg.textContent = '上传失败：' + e.message; }
}
function refreshAvatarPreview(){
  var p = document.getElementById('avatarPreview');
  if (!p) return;
  if (AUTH && AUTH.name && AUTH.avatar){
    p.style.display = '';
    p.src = avatarUrl(AUTH.name) + '&t=' + Date.now();
  } else {
    p.style.display = 'none';
    p.removeAttribute('src');
  }
}
function bindAvatar(){
  var b = document.getElementById('avatarPick');
  var f = document.getElementById('avatarFile');
  if (!b || !f) return;
  b.onclick = function(){ f.click(); };
  f.onchange = function(){
    var file = f.files && f.files[0];
    if (!file) return;
    var rd = new FileReader();
    rd.onload = async function(){
      var msg = document.getElementById('avatarMsg');
      try{
        var r = await authApi('/avatar', {image_data: rd.result});
        AUTH.avatar = (r && r.avatar) || '';
        document.getElementById('avatarPreview').src = avatarUrl(AUTH.name) + '&t=' + Date.now();
        document.getElementById('avatarPreview').style.display = '';
        if (msg) msg.textContent = '头像已保存';
      }catch(e){ if (msg) msg.textContent = '保存失败：' + e.message; }
    };
    rd.readAsDataURL(file);
  };
}
(function(){
  var q = function(id){ return document.getElementById(id); };
  if (q('plazaTakedownBtn')) q('plazaTakedownBtn').onclick = toggleTakedown;
  if (q('plazaRefreshBtn')) q('plazaRefreshBtn').onclick = loadPlaza;
  if (q('myPlazaRefresh')) q('myPlazaRefresh').onclick = loadMyPlaza;
  if (q('myPlazaUpload')) q('myPlazaUpload').onclick = openPlazaUpload;
  if (q('plazaUploadBtn')) q('plazaUploadBtn').onclick = openPlazaUpload;
  if (q('plazaUpPick')) q('plazaUpPick').onclick = function(){ q('plazaUpFile').click(); };
  if (q('plazaUpFile')) q('plazaUpFile').onchange = function(){
    var file = q('plazaUpFile').files && q('plazaUpFile').files[0];
    if (!file) return;
    var rd = new FileReader();
    rd.onload = function(){
      PLAZA_UP = {file:'', data: rd.result};
      q('plazaUpPreview').src = rd.result;
      q('plazaUpMsg').textContent = '已选择图片：' + file.name;
    };
    rd.readAsDataURL(file);
  };
  if (q('plazaUpRefPick')) q('plazaUpRefPick').onclick = function(){ q('plazaUpRefFile').click(); };
  if (q('plazaUpRefFile')) q('plazaUpRefFile').onchange = function(){
    var file = q('plazaUpRefFile').files && q('plazaUpRefFile').files[0];
    if (!file) return;
    var rd = new FileReader();
    rd.onload = function(){ PLAZA_UP.ref = rd.result; PLAZA_UP.refRemove = false; q('plazaUpRefPreview').src = rd.result; };
    rd.readAsDataURL(file);
  };
  if (q('plazaUpRefClear')) q('plazaUpRefClear').onclick = function(){ PLAZA_UP.ref = ''; PLAZA_UP.refRemove = true; q('plazaUpRefPreview').removeAttribute('src'); };
  if (q('plazaUpLatest')) q('plazaUpLatest').onclick = useLatestPlaza;
  if (q('plazaUpSubmit')) q('plazaUpSubmit').onclick = submitPlaza;
  if (q('plazaUpCancel')) q('plazaUpCancel').onclick = function(){ q('plazaUploadMask').style.display = 'none'; };
  if (q('plazaDClose')) q('plazaDClose').onclick = function(){ q('plazaDetailMask').style.display = 'none'; };
  if (q('reviewRefresh')) q('reviewRefresh').onclick = loadReview;
  if (q('trafficRefresh')) q('trafficRefresh').onclick = loadTraffic;
  bindAvatar();
  refreshAvatarPreview();
})();

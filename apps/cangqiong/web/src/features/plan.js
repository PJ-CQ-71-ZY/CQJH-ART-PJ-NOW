
// ================= 落尘计划 / 落尘终端（示例数据，接口接通后替换） =================
var PLAN = {
  stats: { steps: 4, objects: 3, users: 3, stream: '待接入' },
  steps: [
    { step: 4, time: '12-15 21:02', user: '舟叶', rank: '终梦', action: 'place', obj: '风车站', reported: true, reason: '挡住道路' },
    { step: 3, time: '12-15 20:58', user: 'zrtppp', rank: '云顶', action: 'move', obj: '灯塔', reported: false },
    { step: 2, time: '12-15 20:51', user: 'mxbl', rank: '云顶', action: 'place', obj: '麦田小屋', reported: false },
    { step: 1, time: '12-15 20:40', user: '于望', rank: '潮汐', action: 'place', obj: '石桥', reported: true, reason: '与地面重叠' }
  ]
};
function planRankColor(rank){
  try { return (window.PERM_COLOR && window.PERM_COLOR[rank]) || 'var(--txt)'; } catch(e){ return 'var(--txt)'; }
}
function planStepRow(it, admin){
  var st = it.deleted ? '<span style="color:var(--err)">已隐藏</span>' : (it.reported ? '<span class="step-flag" title="被举报">!</span>' : '');
  var reason = it.reported && it.reason ? '<span class="step-reason">举报：' + esc(it.reason) + '</span>' : '';
  var btns = '';
  if (admin && it.reported && !it.deleted){
    btns = '<button type="button" class="btn ghost step-btn" data-action="planKeep" data-step="' + it.step + '">保留</button>'
         + '<button type="button" class="btn danger step-btn" data-action="planDelete" data-step="' + it.step + '">删除</button>';
  } else if (!admin && !it.deleted && it.user !== AUTH.name){
    btns = '<button type="button" class="btn ghost step-btn" data-action="planReport" data-step="' + it.step + '">举报</button>';
  }
  return '<div class="step-row"><span class="step-no">#' + it.step + '</span>'
       + '<span class="step-time">' + esc(it.time) + '</span>'
       + '<span class="step-user" style="color:' + planRankColor(it.rank) + '">' + esc(it.user) + '</span>'
       + '<span class="step-act">' + esc(it.action) + '</span>'
       + '<span class="step-obj">' + esc(it.obj) + '</span>'
       + st + reason + btns + '</div>';
}
function planRender(){
  var f = document.getElementById('planBlackholeFrame');
  if (!f) return;
  if (f.getAttribute('data-loaded') !== '1'){
    f.src = plan3dBase() + '/plan3d/?embed=1&_=' + Date.now();
    f.setAttribute('data-loaded', '1');
  }
}
function planToggleFullscreen(){
  try{
    var el = document.getElementById('planView');
    if (!el) return;
    if (!document.fullscreenElement){
      el.requestFullscreen().catch(function(){ toast('无法进入全屏','err'); });
    } else {
      document.exitFullscreen();
    }
  }catch(e){ toast('全屏失败：' + e.message, 'err'); }
}
function plan3dBase(){
  try { return (typeof BASE !== 'undefined' && BASE) ? BASE : ((typeof LOCAL_BASE !== 'undefined') ? LOCAL_BASE : ''); }
  catch(e){ return ''; }
}
function planOpen3D(prompt, target){
  try{
    if (document.fullscreenElement && document.exitFullscreen) { try { document.exitFullscreen(); } catch(e){} }
    var ov = document.getElementById('plan3dOverlay');
    var f = document.getElementById('plan3dFrame');
    if (!ov || !f) return;
    var isAi = target === 'ai3d';
    var url = plan3dBase() + (isAi ? '/plan3d/ai3d?embed=1' : '/plan3d?embed=1');
    if (prompt) url += '&prompt=' + encodeURIComponent(String(prompt).slice(0, 2000)) + '&auto=1' + (isAi ? '&mode=scene' : '');
    else url += '&_=' + Date.now();
    // 如果 CQJH 页面和 3D 页面不同源（例如桌面端 file:// 外壳），
    // 通过 URL fragment 把登录令牌带进 iframe；fragment 不会发到服务器。
    try {
      var _origin = new URL(url).origin;
      if (location.origin !== _origin && typeof AUTH !== 'undefined' && AUTH && AUTH.token) {
        url += '#ut=' + encodeURIComponent(AUTH.token);
      }
    } catch(e){}
    try {
      var ttl = ov.querySelector('.ttl'), sub = ov.querySelector('.sub');
      if (ttl) ttl.textContent = isAi ? '落尘计划 · AI 3D 工坊' : '落尘计划 · 3D 工坊';
      if (sub) sub.textContent = isAi
        ? '本地 Hunyuan3D 2.1 · 小件原创 · 城市级拒绝 · 仅 AMG'
        : 'FH6 Shibuya 资产 · 文字生成 / G 编辑 / 预览后再安装';
    } catch(e){}
    f.src = url;
    ov.classList.add('show');
    var c = document.getElementById('plan3dCloseBtn');
    if (c) c.focus();
  }catch(e){ try { toast('3D 工坊打开失败：' + e.message, 'err'); }catch(_){} }
}
function planOpenAI3D(prompt){ planOpen3D(prompt, 'ai3d'); }
function planClose3D(){
  try{
    var ov = document.getElementById('plan3dOverlay');
    var f = document.getElementById('plan3dFrame');
    if (ov) ov.classList.remove('show');
    if (f) f.src = 'about:blank';
  }catch(e){}
  try { refreshModelGallery(); } catch(e){}
}
function planSendCmd(){
  try{
    var el = document.getElementById('planCmdInput');
    if (!el) return;
    var v = el.value.trim();
    if (!v){ toast('请先输入要生成/改变的内容', 'warn'); return; }
    el.value = '';
    planOpen3D(v);
  }catch(e){}
}
document.addEventListener('fullscreenchange', function(){
  var b = document.getElementById('planFullBtn');
  if (b) b.textContent = document.fullscreenElement ? '退出全屏' : '全屏';
});
function planReport(step){
  var it = PLAN.steps.filter(function(x){ return x.step === step; })[0];
  if (!it) return;
  it.reported = true; it.reason = it.reason || '用户举报';
  toast('已举报步骤 #' + step + '（示例）', 'ok');
  planRender();
}
function planKeep(step){
  var it = PLAN.steps.filter(function(x){ return x.step === step; })[0];
  if (!it) return;
  it.reported = false; it.reason = '';
  toast('已保留步骤 #' + step, 'ok');
  planRender(); terminalRender();
}
function planDelete(step){
  var it = PLAN.steps.filter(function(x){ return x.step === step; })[0];
  if (!it) return;
  it.deleted = true; it.reported = false;
  toast('已软删除步骤 #' + step + '（记录保留）', 'ok');
  planRender(); terminalRender();
}
function terminalRender(){
  var box = document.getElementById('termStats');
  if (!box) return;
  if (permRank(AUTH.perm) < 5) { box.innerHTML = '<div style="color:var(--sub);font-size:var(--fs-sm)">仅云顶及以上可见</div>'; return; }
  var reported = PLAN.steps.filter(function(x){ return x.reported && !x.deleted; });
  var hidden = PLAN.steps.filter(function(x){ return x.deleted; });
  box.innerHTML =
      '<div class="plan-stat"><div class="v">' + reported.length + '</div><div class="k">待处理举报</div></div>'
    + '<div class="plan-stat"><div class="v">' + hidden.length + '</div><div class="k">已隐藏（软删除）</div></div>'
    + '<div class="plan-stat"><div class="v">' + PLAN.steps.length + '</div><div class="k">总步骤</div></div>'
    + '<div class="plan-stat"><div class="v" style="font-size:16px">' + esc(PLAN.stats.stream) + '</div><div class="k">云流状态</div></div>';
  var list = document.getElementById('termList');
  if (!list) return;
  var rows = PLAN.steps.filter(function(x){ return x.reported || x.deleted; });
  list.innerHTML = rows.map(function(it){ return planStepRow(it, true); }).join('') || '<div style="color:var(--sub);font-size:var(--fs-sm)">暂无举报</div>';
}
(function(){
  var _st = window.switchTab;
  if (typeof _st === 'function'){
    window.switchTab = function(key, opts){
      _st(key, opts);
      try { if (key === 'plan') planRender(); if (key === 'terminal') terminalRender();
            var _p3ov = document.getElementById('plan3dOverlay');
            if (_p3ov && _p3ov.classList.contains('show')) planClose3D(); }catch(e){}
    };
  }
  setTimeout(function(){ try{ planRender(); }catch(e){} }, 1200);
  var _cmd = document.getElementById('planCmdInput');
  if (_cmd) _cmd.addEventListener('keydown', function(ev){ if (ev.key === 'Enter'){ ev.preventDefault(); planSendCmd(); } });
})();

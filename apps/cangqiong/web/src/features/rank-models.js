
var RANK_MODELS = [];
var MODEL_EDIT = {};
var MODEL_CASE = 0;
async function openRankModels(d){
  if (!AUTH.name){ cqAlert("请先登录"); return; }
  try{
    MODEL_CASE = d;
    var r = await authApi('/rankings/models?case=' + d, {}, 'GET');
    RANK_MODELS = (r && r.models) || [];
    RANK_MODELS.sort(function(a,b){ var ca=(a.category==='组合')?0:1, cb=(b.category==='组合')?0:1; if(ca!==cb) return ca-cb; return (Number(a.rank)||999) - (Number(b.rank)||999); });
    MODEL_EDIT = {};
    showPane('modelRank');
    renderModelRank();
  }catch(e){ cqAlert('加载失败：' + e.message); }
}
function closeModelRank(){ showPane('rank'); }
function editRankCaseFromModels(){ showPane('rank'); rankEditOpen(MODEL_CASE); }
function renderModelRank(){
  var box = document.getElementById('modelRankList'); if (!box) return;
  var canEdit = AUTH.perm === '终梦';
  var _ra = document.getElementById('rankAddBtn'); if (_ra) _ra.style.display = canEdit ? '' : 'none';
  var _rd = document.getElementById('rankDelBtn'); if (_rd) _rd.style.display = canEdit ? '' : 'none';
  var _rc = document.getElementById('modelCaseEditBtn'); if (_rc) _rc.style.display = canEdit ? '' : 'none';
  var caseTitle = document.getElementById('modelRankCase');
  if (caseTitle){ var c0 = RANK_CASES.find(function(x){return x.display==MODEL_CASE;}); caseTitle.textContent = c0 ? ('· ' + (c0.name || '')) : ''; }
  if (!RANK_MODELS.length){ box.innerHTML = '<div style="color:var(--sub);font-size:var(--fs-xs)">暂无模型</div>'; return; }
  box.innerHTML = RANK_MODELS.map(function(m){
    var id = m.id;
    var ed = MODEL_EDIT[id];
    var num = (ed && ed.rank) ? ed.rank : (m.rank || 0);
    var cat = m.category || '单一';
    var head = '<div class="rank-card"' + (canEdit ? ' style="cursor:pointer" data-action="modelEditOpen" data-id="' + id + '"' : '') + '><div class="rank-no">' + esc(String(num)) + '</div><div class="rank-body">' +
      '<div class="rank-name">' + esc(m.name || '') + '<span class="rank-cat">' + esc(cat) + '</span></div>' +
      '<div class="rank-intro">' + esc(m.desc || '') + '</div>';
    var drop = '<div class="model-drop" data-action="modelWorkflowPick" data-stop="1" data-id="' + id + '" data-action-dragover="workflowDrag" data-action-dragleave="workflowDrag" data-action-drop="modelWorkflowDrop">拖入工作流<br>.json</div>';
    if (!canEdit) return head + '</div></div>';
    if (!ed){
      return head + '<div class="rank-actions" style="margin-top:8px"><button class="btn ghost" style="font-size:var(--fs-xs);padding:3px 10px" data-action="modelEditOpen" data-stop="1" data-id="' + id + '">修改</button></div>' + '</div>' + drop + '</div>';
    }
    return head + '<div class="rank-edit">' +
      '<input id="mEdNo_' + id + '" data-stop="1" type="number" min="1" max="999" value="' + esc(String(num)) + '" placeholder="排名">' +
      '<input id="mEdName_' + id + '" data-stop="1" value="' + esc(m.name || '') + '" placeholder="名称">' +
      '<textarea id="mEdDesc_' + id + '" data-stop="1" placeholder="描述">' + esc(m.desc || '') + '</textarea>' +
      '<div class="rank-cat-btns"><span style="font-size:var(--fs-xs);color:var(--sub)">类别：</span>' +
      '<button class="btn ghost ' + (cat === '组合' ? 'on' : '') + '" data-cat="组合" data-action="modelSetCat" data-stop="1" data-id="' + id + '" data-cat="组合">组合</button>' +
      '<button class="btn ghost ' + (cat === '单一' ? 'on' : '') + '" data-cat="单一" data-action="modelSetCat" data-stop="1" data-id="' + id + '" data-cat="单一">单一</button></div>' +
      '<div class="rank-actions"><button class="btn" style="font-size:var(--fs-xs);padding:3px 10px" data-action="modelSave" data-stop="1" data-id="' + id + '">保存</button>' +
      '<button class="btn ghost" style="font-size:var(--fs-xs);padding:3px 10px" data-action="modelCancel" data-stop="1" data-id="' + id + '">取消</button></div>' +
      '</div></div></div>';
  }).join('');
}
function modelEditOpen(id){ if (AUTH.perm !== '终梦') return; var m = RANK_MODELS.find(function(x){return String(x.id)===String(id);}) || {}; MODEL_EDIT[id] = {category: m.category || '单一'}; renderModelRank(); }
function modelCancel(id){ delete MODEL_EDIT[id]; renderModelRank(); }
function modelSetCat(id, cat){ if (!MODEL_EDIT[id]) MODEL_EDIT[id] = {}; if (MODEL_EDIT[id].category === cat) return; MODEL_EDIT[id].category = cat; var max = 0; RANK_MODELS.forEach(function(x){ if (String(x.id) !== String(id) && (x.category || '单一') === cat) max = Math.max(max, Number(x.rank) || 0); }); MODEL_EDIT[id].rank = max + 1; renderModelRank(); }
async function modelSave(id){
  try{
    var m = RANK_MODELS.find(function(x){return String(x.id)===String(id);}) || {};
    var ed = MODEL_EDIT[id] || {};
    var no = parseInt(document.getElementById('mEdNo_' + id).value, 10) || 1;
    var name = document.getElementById('mEdName_' + id).value.trim();
    var desc = document.getElementById('mEdDesc_' + id).value.trim();
    var cat = ed.category || m.category || '单一';
    var r = await authApi('/rankings/models/save', {id:id, rank:no, name:name, desc:desc, category:cat}, 'POST');
    if (r && r.ok){ delete MODEL_EDIT[id]; await openRankModels(MODEL_CASE); try{ await syncCaseRankings(MODEL_CASE); }catch(e){} }
    else cqAlert((r&&r.error)||'保存失败');
  }catch(e){ cqAlert('保存失败：' + e.message); }
}

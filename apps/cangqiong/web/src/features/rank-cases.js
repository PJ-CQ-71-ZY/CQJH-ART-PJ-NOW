
var RANK_CASES = [];
var RANK_EDIT = {};
async function openRankEdit(){
  if (!AUTH.name){ cqAlert("请先登录"); return; }
  try{
    var r = await authApi('/rankings', {}, 'GET');
    RANK_CASES = (r && r.cases) || [];
    RANK_CASES.sort(function(a,b){ return (Number(a.rank)||99) - (Number(b.rank)||99); });
    RANK_EDIT = {};
    showPane('rank');
    renderRankList();
  }catch(e){ cqAlert('加载失败：' + e.message); }
}
function closeRankEdit(){ showPane('users'); }
function renderRankList(){
  var box = document.getElementById('rankList'); if (!box) return;
  if (!RANK_CASES.length){ box.innerHTML = '<div style="color:var(--sub);font-size:var(--fs-xs)">暂无模型</div>'; return; }
  var canEdit = AUTH.perm === '终梦';
  box.innerHTML = RANK_CASES.map(function(c){
    var d = c.display;
    var ed = RANK_EDIT[d];
    var num = (ed && ed.rank) ? ed.rank : (c.rank || c.display);
    var cat = c.category || '单一';
    var head = '<div class="rank-card" style="cursor:pointer" data-action="openRankModels" data-id="' + d + '"><div class="rank-no">' + esc(String(num)) + '</div><div class="rank-body">' +
      '<div class="rank-name">' + esc(c.name || '') + '<span class="rank-cat">' + esc(cat) + '</span></div>' +
      '<div class="rank-intro">' + esc(c.intro || '') + '</div>';
    if (!canEdit) return head + '</div></div>';
    if (!ed){
      return head + '<div class="rank-actions" style="margin-top:8px"><button class="btn ghost" style="font-size:var(--fs-xs);padding:3px 10px" data-action="rankEditOpen" data-stop="1" data-id="' + d + '">修改</button></div></div></div>';
    }
    return head + '<div class="rank-edit">' +
      '<input id="rankEdNo_' + d + '" data-stop="1" type="number" min="1" max="99" value="' + esc(String(num)) + '" placeholder="排名">' +
      '<input id="rankEdName_' + d + '" data-stop="1" value="' + esc(c.name || '') + '" placeholder="名称">' +
      '<textarea id="rankEdIntro_' + d + '" data-stop="1" placeholder="描述">' + esc(c.intro || '') + '</textarea>' +
      '<div class="rank-cat-btns"><span style="font-size:var(--fs-xs);color:var(--sub)">类别：</span>' +
      '<button class="btn ghost ' + (cat === '组合' ? 'on' : '') + '" data-d="' + d + '" data-cat="组合" data-action="rankSetCat" data-stop="1" data-id="' + d + '">组合</button>' +
      '<button class="btn ghost ' + (cat === '单一' ? 'on' : '') + '" data-d="' + d + '" data-cat="单一" data-action="rankSetCat" data-stop="1" data-id="' + d + '">单一</button></div>' +
      '<div class="rank-actions"><button class="btn" style="font-size:var(--fs-xs);padding:3px 10px" data-action="rankSave" data-stop="1" data-id="' + d + '">保存</button>' +
      '<button class="btn ghost" style="font-size:var(--fs-xs);padding:3px 10px" data-action="rankCancel" data-stop="1" data-id="' + d + '">取消</button></div>' +
      '</div></div></div>';
  }).join('');
}
function rankEditOpen(d){ if (AUTH.perm !== '终梦') return; RANK_EDIT[d] = {category: (RANK_CASES.find(function(c){return c.display==d;})||{}).category || '单一'}; renderRankList(); }
function rankCancel(d){ delete RANK_EDIT[d]; renderRankList(); }
function rankSetCat(d, cat){
  if (!RANK_EDIT[d]) RANK_EDIT[d] = {};
  if (RANK_EDIT[d].category === cat) return;
  RANK_EDIT[d].category = cat; var max = 0;
  RANK_CASES.forEach(function(x){ if (Number(x.display) !== Number(d) && (x.category || '单一') === cat) max = Math.max(max, Number(x.rank) || 0); });
  RANK_EDIT[d].rank = max + 1; renderRankList();
}
async function rankSave(d){
  try{
    var c = RANK_CASES.find(function(x){return x.display==d;}) || {};
    var ed = RANK_EDIT[d] || {};
    var no = parseInt(document.getElementById('rankEdNo_' + d).value, 10) || 1;
    var name = document.getElementById('rankEdName_' + d).value.trim();
    var intro = document.getElementById('rankEdIntro_' + d).value.trim();
    var cat = ed.category || c.category || '单一';
    var r = await authApi('/rankings/save', {display:d, rank:no, name:name, intro:intro, category:cat}, 'POST');
    if (r && r.ok){ delete RANK_EDIT[d]; await openRankEdit(); }
    else cqAlert((r&&r.error)||'保存失败');
  }catch(e){ cqAlert('保存失败：' + e.message); }
}

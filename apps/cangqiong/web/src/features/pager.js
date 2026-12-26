
/* 调用日志 / 人员名单：50 条一页 + 查询 */
var PAGE_SIZE = 50;
var PAGER = {};
function paginateTable(bodyId, searchId, pagerId, key, reset){
  var tb = document.getElementById(bodyId);
  if (!tb) return;
  var q = ((document.getElementById(searchId) || {}).value || '').trim().toLowerCase();
  var rows = Array.prototype.slice.call(tb.rows);
  var dataRows = rows.filter(function(r){ return r.cells && r.cells.length > 1; });
  if (!dataRows.length){ var pe = document.getElementById(pagerId); if (pe) pe.innerHTML = ''; return; }
  var matched = dataRows.filter(function(r){ return !q || r.textContent.toLowerCase().indexOf(q) >= 0; });
  var pages = Math.max(1, Math.ceil(matched.length / PAGE_SIZE));
  if (!PAGER[key] || reset) PAGER[key] = {page: 1};
  var st = PAGER[key];
  st.page = Math.min(Math.max(1, st.page), pages);
  dataRows.forEach(function(r){ r.style.display = 'none'; });
  matched.slice((st.page-1)*PAGE_SIZE, st.page*PAGE_SIZE).forEach(function(r){ r.style.display = ''; });
  var p = document.getElementById(pagerId);
  if (p){
    p.innerHTML = '共 ' + matched.length + ' 条 · 第 ' + st.page + '/' + pages + ' 页 ' +
      '<button type="button" class="btn ghost" data-action="pageTable" data-key="'+key+'" data-delta="-1">上一页</button>' +
      '<button type="button" class="btn ghost" data-action="pageTable" data-key="'+key+'" data-delta="1">下一页</button>';
  }
}
function pageTable(key, d){
  var st = PAGER[key]; if (!st) return;
  st.page += d;
  if (key === 'audit') paginateTable('auditBody','auditSearch','auditPager','audit');
  else paginateTable('usersBody','usersSearch','usersPager','users');
}
(function(){
  var _oa = openAudit;
  openAudit = async function(){ await _oa(); paginateTable('auditBody','auditSearch','auditPager','audit'); };
  var _lu = loadUsers;
  loadUsers = async function(h){ await _lu(h); paginateTable('usersBody','usersSearch','usersPager','users'); };
})();

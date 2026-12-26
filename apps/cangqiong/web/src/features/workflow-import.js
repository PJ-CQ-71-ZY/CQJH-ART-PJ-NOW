
var _wfParseTimer = null;
function _hideWfResult(){
  var mask = document.getElementById('wfParseMask');
  if (mask) mask.style.display = 'none';
  if (_wfParseTimer){ clearTimeout(_wfParseTimer); _wfParseTimer = null; }
}
function _showWfResult(ok, msg){
  var mask = document.getElementById('wfParseMask');
  if (!mask){
    mask = document.createElement('div');
    mask.className = 'iplimit-mask';
    mask.id = 'wfParseMask';
    mask.innerHTML = '<div class="iplimit-box" role="dialog" aria-modal="true" aria-labelledby="wfParseTitle" style="width:360px;max-width:calc(100vw - 32px)">' +
      '<h3 id="wfParseTitle" style="margin:0 0 10px"></h3>' +
      '<div id="wfParseText" style="font-size:var(--fs-sm);line-height:1.65;white-space:pre-line;word-break:break-word;color:var(--txt)"></div>' +
      '<div style="text-align:right;margin-top:14px"><button class="btn" id="wfParseOk" type="button">确定</button></div></div>';
    document.body.appendChild(mask);
    document.getElementById('wfParseOk').onclick = _hideWfResult;
    mask.addEventListener('click', function(ev){ if (ev.target === mask) _hideWfResult(); });
  }
  var title = document.getElementById('wfParseTitle');
  title.textContent = ok ? '解析成功' : '解析失败';
  title.style.color = ok ? 'var(--ok)' : 'var(--err)';
  document.getElementById('wfParseText').textContent = msg || '';
  mask.style.display = 'flex';
  if (_wfParseTimer) clearTimeout(_wfParseTimer);
  _wfParseTimer = setTimeout(_hideWfResult, 2000);
}
async function _saveModelLoras(id, loras){
  var m = RANK_MODELS.find(function(x){return String(x.id)===String(id);});
  if (m) m.loras = loras;
  var parts = String(id).split(':');
  if (parts[1] === 'c'){
    var caseD = Number(parts[0]);
    var idx = Number(parts[2] || 0);
    var combos = COMBOS[caseD] || [];
    if (combos[idx]) combos[idx].loras = loras;
    try{ if (S.modelSel && S.modelSel.combo && S.modelSel.name === (combos[idx] && combos[idx].name)) S.modelSel.loras = loras; }catch(e){}
    try{ refreshModelSel(); }catch(e){}
  }
  try{ await authApi('/rankings/models/loras', {id:id, loras:loras}, 'POST'); }
  catch(e){
    _showWfResult(false, '解析成功，但保存失败：' + (e.message || e));
    return false;
  }
  renderModelRank();
  logLine('模型工作流已更新（名称/简介不变）', 'ok');
  try{ await syncCaseRankings(Number(parts[0])); }catch(e){}
  return true;
}
function modelWorkflowPick(id){
  if (permRank(AUTH.perm) < 7){ cqAlert('仅终梦可编辑'); return; }
  var f = document.createElement('input'); f.type = 'file'; f.accept = '.json';
  f.onchange = function(){ if (f.files[0]) modelWorkflowFile(id, f.files[0]); };
  f.click();
}
function modelWorkflowDrop(ev, id){
  ev.preventDefault(); ev.stopPropagation();
  if (permRank(AUTH.perm) < 7){ cqAlert('仅终梦可编辑'); return; }
  var el = ev.currentTarget; if (el) el.classList.remove('over');
  if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0]) modelWorkflowFile(id, ev.dataTransfer.files[0]);
}
function modelWorkflowFile(id, file){
  var reader = new FileReader();
  reader.onload = async function(){
    var loras = [];
    try{
      var obj = JSON.parse(reader.result);
      loras = _readWorkflowLoras(obj);
    }catch(e){
      _showWfResult(false, '工作流 JSON 解析失败：' + (e.message || e));
      return;
    }
    if (!loras.length){ _showWfResult(false, '这个工作流里没有找到 LoRA 节点'); return; }
    var m = (RANK_MODELS || []).find(function(x){ return String(x.id) === String(id); });
    try{
      var saved = await _saveModelLoras(id, loras.join(', '));
      if (saved) _showWfResult(true, '找到 ' + loras.length + ' 个 LoRA\n已更新：' + (m ? m.name : id));
    }catch(e){
      _showWfResult(false, '解析成功，但保存失败：' + (e.message || e));
    }
  };
  reader.onerror = function(){ _showWfResult(false, '读取文件失败'); };
  reader.readAsText(file);
}

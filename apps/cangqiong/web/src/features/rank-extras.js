
function _kreaCombo1(){
  try{ return COMBOS[4].find(function(c){ return c && c.rank === 1; }); }catch(e){ return null; }
}
async function _saveKreaCombo1Loras(loras){
  var cb = _kreaCombo1(); if (!cb) return;
  cb.loras = loras;
  try{
    if (S.modelSel && S.modelSel.combo && S.modelSel.name === cb.name) S.modelSel.loras = loras;
    if (typeof refreshModelSel === 'function') refreshModelSel();
  }catch(e){}
  try{ await authApi('/rankings/models/loras', {id:'4:c:0', loras:loras}, 'POST'); }catch(e){}
  logLine('KREA-2 第1组合工作流已更新（名称/简介不变）', 'ok');
}
async function rankAddPlugin(){
  if (permRank(AUTH.perm) < 7){ cqAlert('仅终梦可编辑'); return; }
  var name = prompt('输入要添加的模型 / LoRA 名称（例如 Beautiful_V2，可省略 .safetensors）:');
  if (!name) return;
  name = name.trim(); if (!name) return;
  var base = name.replace(/\.(safetensors|pt|ckpt)$/i, '');
  var file = /\.(safetensors|pt|ckpt)$/i.test(name) ? name : base + '.safetensors';
  if ((RANK_MODELS || []).some(function(m){ return String(m.name || '').toLowerCase() === base.toLowerCase(); })){
    cqAlert('这个模型已经在当前类别里'); return;
  }
  try{
    await authApi('/rankings/models/add', {case: MODEL_CASE, name: base, model: file}, 'POST');
    await openRankModels(MODEL_CASE);
    try{ await syncCaseRankings(MODEL_CASE); }catch(e){}
  }catch(e){ cqAlert('添加失败：' + e.message); }
}
async function rankDelPlugin(){
  if (permRank(AUTH.perm) < 7){ cqAlert('仅终梦可编辑'); return; }
  var name = prompt('输入要删除的模型 / LoRA 名称（例如 Beautiful_V2，可省略 .safetensors）:');
  if (!name) return;
  name = name.trim(); if (!name) return;
  var base = name.replace(/\.(safetensors|pt|ckpt)$/i, '');
  var m = (RANK_MODELS || []).find(function(x){
    return String(x.name || '').toLowerCase() === base.toLowerCase() ||
           String(x.name || '').toLowerCase() === name.toLowerCase();
  });
  if (!m){ cqAlert('当前类别里没有这个模型'); return; }
  if (!confirm('从模型列表中移除「' + m.name + '」？\n只移除列表项，不会删除 LoRA 文件。')) return;
  try{
    await authApi('/rankings/models/delete', {id: m.id}, 'POST');
    await openRankModels(MODEL_CASE);
    try{ await syncCaseRankings(MODEL_CASE); }catch(e){}
  }catch(e){ cqAlert('删除失败：' + e.message); }
}
function _readWorkflowLoras(obj){
  var out = [], seen = {};
  function push(t, name, strength){
    if (t !== 'LoraLoaderModelOnly' && t !== 'LoraLoader') return;
    if (!name) return;
    if (strength === undefined || strength === null || strength === '') strength = 0.8;
    var key = String(name) + ':' + strength;
    if (seen[key]) return;
    seen[key] = true;
    out.push(key);
  }
  if (!obj || typeof obj !== 'object') return out;
  // 1) ComfyUI 编辑器导出的 UI workflow：{nodes:[...]}
  if (Array.isArray(obj.nodes)){
    obj.nodes.forEach(function(n){
      if (!n) return;
      var t = n.type || n.class_type;
      var w = n.widgets_values_named || {};
      var name = w.lora_name;
      if (!name && Array.isArray(n.widgets_values)) name = n.widgets_values[0];
      if (!name && n.inputs) name = n.inputs.lora_name;
      var strength = w.strength_model;
      if (strength === undefined && Array.isArray(n.widgets_values)) strength = n.widgets_values[1];
      if (strength === undefined && n.inputs) strength = n.inputs.strength_model;
      push(t, name, strength);
    });
    if (out.length) return out;
  }
  // 2) ComfyUI API prompt JSON：{ "20": {class_type:"LoraLoaderModelOnly", inputs:{...}}, ... }
  //    也兼容外面再包一层 prompt 的形式。
  var graph = null;
  if (obj.prompt && typeof obj.prompt === 'object' && !Array.isArray(obj.prompt) && !obj.class_type) graph = obj.prompt;
  else if (!Array.isArray(obj.nodes)) graph = obj;
  if (!graph || typeof graph !== 'object') return out;
  var nodes = {}, ids = [];
  Object.keys(graph).forEach(function(k){
    var n = graph[k];
    if (!n || typeof n !== 'object' || !n.class_type) return;
    nodes[String(k)] = n; ids.push(String(k));
  });
  if (!ids.length) return out;
  var memo = {};
  function depth(id, stack){
    id = String(id);
    if (memo[id] !== undefined) return memo[id];
    if (stack[id]) return 0;
    var n = nodes[id]; if (!n) return 0;
    var inp = n.inputs || {};
    var ref = inp.model;
    var parent = Array.isArray(ref) ? String(ref[0]) : '';
    var base = 0;
    if (parent && nodes[parent]){
      stack[id] = true;
      var pt = String(nodes[parent].class_type || '');
      var pd = depth(parent, stack);
      base = pd + ((pt === 'LoraLoaderModelOnly' || pt === 'LoraLoader') ? 1 : 0);
      delete stack[id];
    }
    memo[id] = base;
    return base;
  }
  ids.sort(function(a,b){
    var da = depth(a, {}), db = depth(b, {});
    if (da !== db) return da - db;
    var na = Number(a), nb = Number(b);
    if (!isNaN(na) && !isNaN(nb) && na !== nb) return na - nb;
    return a < b ? -1 : (a > b ? 1 : 0);
  });
  ids.forEach(function(id){
    var n = nodes[id], t = String(n.class_type || '');
    if (t !== 'LoraLoaderModelOnly' && t !== 'LoraLoader') return;
    var inp = n.inputs || {};
    var strength = inp.strength_model;
    if (strength === undefined || strength === null) strength = inp.strength_clip;
    push(t, inp.lora_name, strength);
  });
  return out;
}

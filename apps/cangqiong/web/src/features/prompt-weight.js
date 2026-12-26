
(function(){
  function weight(str){
    var w = 0;
    for (var i = 0; i < str.length; i++){
      var c = str.charCodeAt(i);
      // 中文/全角按 2，英文字母按 1
      if ((c >= 0x4E00 && c <= 0x9FFF) || (c >= 0x3000 && c <= 0x303F) || (c >= 0xFF00 && c <= 0xFFEF)) w += 2;
      else w += 1;
    }
    return w;
  }
  function bind(id, hintId, label){
    var el = document.getElementById(id);
    if (!el) return;
    var hint = document.getElementById(hintId);
    if (!hint){
      hint = document.createElement('div');
      hint.id = hintId;
      hint.style.cssText = 'margin-top:4px;font-size:var(--fs-xs);color:var(--sub)';
      el.parentNode.insertBefore(hint, el.nextSibling);
    }
    function upd(){
      var w = weight(el.value);
      if (w > 10000){
        hint.textContent = label + '已超出建议长度（' + w + ' / 10000），仍可发送，但超出部分可能被模型忽略';
        hint.style.color = 'var(--warn)';
      } else {
        hint.textContent = label + '长度 ' + w + ' / 10000（中文 1 字=2，英文 1 字母=1）';
        hint.style.color = 'var(--sub)';
      }
    }
    el.addEventListener('input', upd);
    upd();
  }
  document.addEventListener('DOMContentLoaded', function(){ bind('pos','posLenHint','正向：'); bind('neg','negLenHint','反向：'); });
  setTimeout(function(){ bind('pos','posLenHint','正向：'); bind('neg','negLenHint','反向：'); }, 500);
})();

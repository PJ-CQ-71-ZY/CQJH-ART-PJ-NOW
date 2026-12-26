
(function(){
  function bind(){
    var pv = document.querySelector('.preview'); if (!pv || pv.__noCopyBound) return;
    pv.__noCopyBound = true;
    ['copy','cut','dragstart'].forEach(function(n){ pv.addEventListener(n, function(e){ e.preventDefault(); }); });
    pv.addEventListener('contextmenu', function(e){ e.preventDefault(); });
    Array.prototype.forEach.call(pv.querySelectorAll('img'), function(im){ im.draggable = false; });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bind); else bind();
})();

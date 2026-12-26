
(function(){
  try{
    var sel = document.getElementById('introAnimSel');
    if (!sel) return;
    var v = localStorage.getItem('introAnim') || '1';
    sel.value = v;
    sel.onchange = function(){
      try{
        localStorage.setItem('introAnim', sel.value);
        if (sel.value === '2'){ playIntroWipe(); }
        toast('开场动画已切换', 'ok');
      }catch(e){}
    };
  }catch(e){}
})();

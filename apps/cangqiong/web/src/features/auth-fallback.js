
// ---------- V6.1.4 登录自愈与错误记录 ----------
function _uilog(msg){
  try{
    if (window.pywebview && window.pywebview.api && window.pywebview.api.debug_log)
      window.pywebview.api.debug_log(msg);
  }catch(e){}
}
window.addEventListener('error', function(ev){
  _uilog('JSERR ' + (ev.message||'') + ' @line ' + (ev.lineno||0) + ' ' + (ev.filename||'').split('/').pop());
});
window.addEventListener('unhandledrejection', function(ev){
  var r = ev.reason; _uilog('REJECT ' + ((r && (r.message||r))||''));
});

function bindAuthFallback(){
  var g = document.getElementById('authGo');
  if (!g){ _uilog('bootcheck: authGo missing'); return; }
  _uilog('bootcheck: authGo ok onclick=' + (!!g.onclick));
  if (!g.onclick){
    g.onclick = function(){
      var mode = 'login';
      try{ mode = document.querySelector('.auth-tab.active').dataset.auth || 'login'; }catch(e){}
      _uilog('auth fallback click ' + mode);
      try{ doAuth(mode); }catch(e){ _uilog('doAuth throw ' + e.message); }
    };
    _uilog('authGo fallback bound');
  }
}
setTimeout(function(){
  var tabs=document.querySelectorAll('.auth-tab');
  tabs.forEach(function(t){
    if(t.__fbTab) return; t.__fbTab=1;
    t.addEventListener('click', function(){
      tabs.forEach(function(x){ x.classList.remove('active'); });
      t.classList.add('active');
      var g=document.getElementById('authGo');
      if(g) g.textContent = (t.dataset.auth==='login'?'登录':'注册');
      try{ if(typeof renderAuthHistory==='function') renderAuthHistory(); }catch(e){}
    });
  });
}, 200);
setTimeout(bindAuthFallback, 200);
setTimeout(bindAuthFallback, 600);
setTimeout(bindAuthFallback, 1500);

// 如果 authGo 的 keydown 也没绑，补一个回车提交
setTimeout(function(){
  var pw = document.getElementById('authPw');
  if (pw && !pw.__fbKey){
    pw.__fbKey = 1;
    pw.addEventListener('keydown', function(e){
      if (e.key === 'Enter'){
        var g = document.getElementById('authGo');
        if (g && typeof g.onclick === 'function'){ g.onclick(); }
      }
    });
  }
}, 1800);

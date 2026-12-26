
async function friendSearch(){
  var q=(document.getElementById('friendSearch').value||'').trim();
  var box=document.getElementById('friendResults'); if(!box) return;
  if(!q){ box.innerHTML=''; return; }
  try{ var r=await authApi('/friends/search?q='+encodeURIComponent(q),{},'GET'); var users=(r&&r.users)||[];
    box.innerHTML=users.map(function(u){
      return '<div class="friend-row"><span>'+esc(u.name)+' <span class="badge">UID '+u.uid+'</span></span><button class="btn ghost" style="font-size:var(--fs-xs);padding:2px 8px" data-name="'+esc(u.name)+'" data-action="friendAdd">添加</button></div>';
    }).join('') || '<div style="color:var(--sub);font-size:var(--fs-xs);padding:4px 0">没有找到</div>';
  }catch(e){ box.innerHTML='<div style="color:var(--err);font-size:var(--fs-xs)">查找失败：'+esc(e.message)+'</div>'; }
}
async function friendAdd(name){
  try{ var r=await authApi('/friends/add',{user:name},'POST');
    if(r&&r.ok){ await loadFriendCircle(); if(typeof chatLoadContacts==='function') await chatLoadContacts(); }
    else cqAlert((r&&r.error)||'添加失败');
  }catch(e){ cqAlert('添加失败：'+e.message); }
}
async function loadFriendCircle(){
  var box=document.getElementById('friendCircle'); if(!box) return;
  try{ var r=await authApi('/friends/circle',{},'GET'); var items=(r&&r.items)||[];
    box.innerHTML=items.length?items.map(function(it){ return plazaCard(it,false); }).join(''):'<div style="color:var(--sub);font-size:var(--fs-xs)">好友圈暂时没有作品</div>';
  }catch(e){ box.innerHTML='<div style="color:var(--sub);font-size:var(--fs-xs)">加载失败：'+esc(e.message)+'</div>'; }
}
(function(){
  var inp=document.getElementById('friendSearch'), btn=document.getElementById('friendSearchBtn');
  if(btn && !btn.__fsBound){ btn.__fsBound=true; btn.addEventListener('click', friendSearch); }
  if(inp && !inp.__fsKey){ inp.__fsKey=true; inp.addEventListener('keydown', function(e){ if(e.key==='Enter'){ e.preventDefault(); friendSearch(); } }); }
  var _ci=null;
  if(typeof chatInit==='function'){
    _ci=chatInit;
    chatInit=async function(){ await _ci(); await loadFriendCircle(); };
  }
})();


// ---------- 好友申请 / 审批 ----------
function friendReqInit(){
  var side=document.querySelector('#chatPage .chat-side');
  if(!side) return;
  var wrap=document.getElementById('friendReqWrap');
  if(!wrap){
    wrap=document.createElement('div');
    wrap.id='friendReqWrap';
    wrap.innerHTML='<button id="friendReqBtn">好友申请（0）</button><div id="friendReqList"></div>';
    var contacts=document.getElementById('chatContacts');
    if(contacts && contacts.parentNode) contacts.parentNode.insertBefore(wrap, contacts);
    else side.appendChild(wrap);
    document.getElementById('friendReqBtn').onclick=function(){
      var l=document.getElementById('friendReqList');
      l.style.display = (l.style.display==='flex'||l.style.display==='block') ? 'none' : 'flex';
    };
  }
}
async function loadFriendRequests(){
  friendReqInit();
  var wrap=document.getElementById('friendReqWrap'), btn=document.getElementById('friendReqBtn'), list=document.getElementById('friendReqList');
  if(!wrap||!btn) return;
  try{
    var r=await authApi('/friends/requests',{},'GET');
    var items=(r&&r.items)||[];
    btn.textContent='好友申请（'+items.length+'）';
    // 始终显示入口，哪怕 0 条，用户才知道在哪里申请/审批
    wrap.style.display='block';
    list.innerHTML=items.map(function(x){
      return '<div class="freq-row"><b>'+esc(x.from)+' <span class="badge">UID '+x.uid+'</span></b>'+
        '<button class="btn" style="font-size:var(--fs-xs);padding:2px 8px" data-action="friendRespond" data-id="'+esc(x.id)+'" data-accept="1">通过</button>'+
        '<button class="btn ghost" style="font-size:var(--fs-xs);padding:2px 8px" data-action="friendRespond" data-id="'+esc(x.id)+'" data-accept="0">拒绝</button></div>';
    }).join('') || '<div style="color:var(--sub);font-size:var(--fs-xs)">暂无申请</div>';
  }catch(e){}
}
async function friendRespond(id, accept){
  try{
    var r=await authApi('/friends/respond',{id:id,accept:!!accept},'POST');
    if(r&&r.ok){
      toast(accept?('已通过 '+r.from+' 的好友申请'):'已拒绝该申请','ok');
      await loadFriendRequests();
      try{ await loadFriendCircle(); }catch(e){}
      try{ if(typeof chatLoadContacts==='function') await chatLoadContacts(); }catch(e){}
    } else { toast('处理失败：'+((r&&r.error)||''),'err'); }
  }catch(e){ toast('处理失败：'+e.message,'err'); }
}
window.loadFriendRequests=loadFriendRequests;
window.friendRespond=friendRespond;

// 好友添加：改为“申请已发送”
friendAdd = async function(name){
  try{
    var r=await authApi('/friends/add',{user:name},'POST');
    if(r && r.ok){
      if(r.already) toast('你们已经是好友','ok');
      else if(r.pending) toast('好友申请已发送：'+name+'（等待对方通过）','ok');
      else toast('添加成功：'+name,'ok');
      try{ await loadFriendCircle(); }catch(e){}
      try{ if(typeof chatLoadContacts==='function') await chatLoadContacts(); }catch(e){}
      try{ await loadFriendRequests(); }catch(e){}
    } else {
      toast('添加失败：'+((r&&r.error)||'未知错误'),'err');
    }
  }catch(e){ toast('添加失败：'+e.message,'err'); }
};

(function(){
  var _ci=window.chatInit;
  if(typeof _ci==='function'){
    window.chatInit=async function(){ await _ci(); await loadFriendRequests(); };
  }
  var _cp=window.chatPoll;
  if(typeof _cp==='function'){
    window.chatPoll=async function(){ await _cp(); await loadFriendRequests(); };
  }
  setTimeout(loadFriendRequests, 1200);
})();

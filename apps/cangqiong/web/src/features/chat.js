
var CHAT = {peer:'舟叶', contacts:[], messages:[], timer:null};
function chatLoadContacts(){
  return authApi('/chat/list',{},'GET').then(function(r){
    CHAT.contacts=(r&&r.contacts)||[]; chatRenderContacts();
  }).catch(function(){ CHAT.contacts=[]; chatRenderContacts(); });
}
function chatRenderContacts(){
  var box=document.getElementById('chatContacts'); if(!box) return;
  box.innerHTML=CHAT.contacts.map(function(c){
    var un=c.unread?' <span class="badge">'+c.unread+'</span>':'';
    return '<button type="button" class="chat-contact'+(c.name===CHAT.peer?' on':'')+'" data-action="chatOpen" data-peer="'+esc(c.name)+'">'+esc(c.name)+un+'</button>';
  }).join('') || '<span style="color:var(--sub);font-size:var(--fs-xs)">暂无会话</span>';
}
function chatRenderMessages(){
  var box=document.getElementById('chatMessages'); if(!box) return;
  if(!CHAT.messages.length){ box.innerHTML='<div class="chat-empty">和'+esc(CHAT.peer)+'打个招呼吧</div>'; return; }
  box.innerHTML=CHAT.messages.map(function(m){
    var me=m.from===AUTH.name;
    return '<div class="chat-msg '+(me?'me':'peer')+'">'+esc(m.text)+'<span class="ct">'+fmtTime(m.ts)+'</span></div>';
  }).join('');
  box.scrollTop=box.scrollHeight;
}
async function chatOpen(peer){
  CHAT.peer=peer||'舟叶';
  var p=document.getElementById('chatPeer'); if(p) p.textContent=CHAT.peer;
  try{ var r=await authApi('/chat/history?peer='+encodeURIComponent(CHAT.peer),{},'GET'); CHAT.messages=(r&&r.messages)||[]; }
  catch(e){ CHAT.messages=[]; }
  chatRenderMessages(); chatRenderContacts();
  var inp=document.getElementById('chatInput'); if(inp) inp.placeholder='发消息给'+CHAT.peer;
}
async function chatSend(){
  var inp=document.getElementById('chatInput'); if(!inp) return;
  var text=(inp.value||'').trim(); if(!text) return;
  inp.value='';
  try{ var r=await authApi('/chat/send',{to:CHAT.peer,text:text},'POST');
    if(r&&r.ok){ await chatOpen(CHAT.peer); } else { cqAlert((r&&r.error)||'发送失败'); inp.value=text; }
  }catch(e){ cqAlert('发送失败：'+e.message); inp.value=text; }
}
async function chatInit(){
  await chatLoadContacts();
  if(!CHAT.peer) CHAT.peer='舟叶';
  await chatOpen(CHAT.peer);
  if(!CHAT.timer) CHAT.timer=setInterval(chatPoll,5000);
}
async function chatPoll(){
  var pg=document.getElementById('chatPage');
  if(!pg || pg.style.display==='none' || !CHAT.peer) return;
  try{ var r=await authApi('/chat/history?peer='+encodeURIComponent(CHAT.peer),{},'GET'); var ms=(r&&r.messages)||[];
    if(JSON.stringify(ms)!==JSON.stringify(CHAT.messages)){ CHAT.messages=ms; chatRenderMessages(); }
  }catch(e){}
  chatLoadContacts();
}
(function(){
  var inp=document.getElementById('chatInput'); var btn=document.getElementById('chatSendBtn');
  if(btn) btn.onclick=chatSend;
  if(inp) inp.addEventListener('keydown', function(e){ if(e.key==='Enter' && !e.shiftKey){ e.preventDefault(); chatSend(); } });
})();


// ---------- V6.1.4 前端增强 ----------
function toast(msg, kind){
  var w=document.getElementById('toastWrap');
  if(!w){ w=document.createElement('div'); w.id='toastWrap'; w.setAttribute('role','status'); w.setAttribute('aria-live','polite'); document.body.appendChild(w); }
  var t=document.createElement('div'); t.className='toast '+(kind||''); t.textContent=msg;
  w.appendChild(t);
  requestAnimationFrame(function(){ t.classList.add('show'); });
  setTimeout(function(){ t.classList.remove('show'); setTimeout(function(){ try{t.remove();}catch(e){} },220); }, 2600);
}
window.toast=toast;

/* P1: 保证工作台可见 */
function forceWorkspace(){
  document.body.classList.remove('app-hidden');
  var el=document.getElementById('intro');
  if(el){ el.style.display='none'; el.classList.remove('leaving','bgout','entering'); }
  var ml=document.getElementById('mainLayout');
  if(ml && (!ml.style.display || ml.style.display==='none')){ ml.style.display='grid'; }
  var st=document.getElementById('stage');
  if(st && !st.innerHTML.trim()){ st.innerHTML='<div class="placeholder">选择类别与模型，然后生成</div>'; }
}
(function(){
  var _ew = enterWorkspace;
  enterWorkspace = function(){
    try{ _ew(); }catch(e){ forceWorkspace(); return; }
    setTimeout(function(){
      if(document.body.classList.contains('app-hidden')) forceWorkspace();
    }, 2400);
    setTimeout(forceWorkspace, 3200);
  };
  var _boot = boot;
  boot = async function(){
    await _boot();
    setTimeout(function(){
      if(AUTH && AUTH.name && document.body.classList.contains('app-hidden')){
        try{ enterWorkspace(); }catch(e){ forceWorkspace(); }
      }
    }, 500);
  };
})();

/* P2: 好友添加提示 */
friendAdd = async function(name){
  try{
    var r=await authApi('/friends/add',{user:name},'POST');
    if(r && r.ok){
      toast('添加成功：'+name,'ok');
      try{ await loadFriendCircle(); }catch(e){}
      try{ if(typeof chatLoadContacts==='function') await chatLoadContacts(); }catch(e){}
    } else {
      toast('添加失败：'+((r&&r.error)||'未知错误'),'err');
    }
  }catch(e){ toast('添加失败：'+e.message,'err'); }
};

/* P5 / P3: 聊天增强 */
function chatFileUrl(f){
  var ut = (typeof AUTH !== 'undefined' && AUTH && AUTH.token) ? AUTH.token : '';
  return BASE + '/chat/file/' + encodeURIComponent(f) + '?token=' + encodeURIComponent(TOKEN) + '&ut=' + encodeURIComponent(ut);
}
function chatMsgHtml(m){
  var me = m.from===AUTH.name;
  var inner='';
  var t=m.type||'text';
  if(t==='image' && m.file){
    var _u=chatFileUrl(m.file);
    inner='<span class="chat-img-wrap"><img class="chat-img" src="'+_u+'" data-action="chatShowImg" data-action-error="chatImgFail">'+
          '<a class="chat-img-dl" href="javascript:void(0)" title="下载图片" data-url="'+_u+'" data-name="'+esc(m.name||'chat-image.jpg')+'" data-stop="1" data-action="chatDownload">⤓</a></span>';
    if(m.text) inner+='<span>'+esc(m.text)+'</span>';
  } else if(t==='file' && m.file){
    var kb=(m.size||0)/1024; var sz=kb>1024?(kb/1024).toFixed(1)+' MB':kb.toFixed(0)+' KB';
    inner='<div class="chat-file">📎 <a href="'+chatFileUrl(m.file)+'" download="'+esc(m.name||'file')+'">'+esc(m.name||'file')+'</a><span style="color:var(--sub)">'+sz+'</span></div>';
  } else {
    inner=esc(m.text||'');
  }
  return '<div class="chat-msg '+(me?'me':'peer')+'">'+inner+'<span class="ct">'+fmtTime(m.ts)+'</span></div>';
}
chatRenderMessages=function(){
  var box=document.getElementById('chatMessages'); if(!box) return;
  if(!CHAT.messages.length){ box.innerHTML='<div class="chat-empty">和'+esc(CHAT.peer)+'打个招呼吧</div>'; return; }
  box.innerHTML=CHAT.messages.map(chatMsgHtml).join('');
  box.scrollTop=box.scrollHeight;
};


async function chatDownload(url, name){
  var wrap=document.getElementById('chatDlWrap');
  var bar=document.getElementById('chatDlBarInner');
  var txt=document.getElementById('chatDlText');
  if(!wrap){
    wrap=document.createElement('div');
    wrap.id='chatDlWrap';
    wrap.innerHTML='<div id="chatDlText">准备下载…</div><div id="chatDlBarOuter"><div id="chatDlBarInner"></div></div>';
    var head=document.querySelector('#chatPanel .chat-head');
    if(head && head.parentNode){ head.parentNode.insertBefore(wrap, head.nextSibling); }
    else { document.getElementById('chatPage').prepend(wrap); }
    bar=document.getElementById('chatDlBarInner'); txt=document.getElementById('chatDlText');
  }
  function show(pct, label){
    wrap.style.display='block';
    if(bar) bar.style.width=Math.max(0,Math.min(100,pct))+'%';
    if(txt) txt.textContent=label;
  }
  function hideLater(){
    setTimeout(function(){ wrap.style.display='none'; if(bar) bar.style.width='0%'; }, 3500);
  }
  try{
    show(0,'开始下载：'+(name||'文件'));
    var resp=await fetch(url);
    if(!resp.ok){ show(0,'下载失败：HTTP '+resp.status); hideLater(); return; }
    var total=+(resp.headers.get('Content-Length')||0);
    var chunks=[]; var got=0;
    if(resp.body && resp.body.getReader){
      var reader=resp.body.getReader();
      while(true){
        var r=await reader.read();
        if(r.done) break;
        chunks.push(r.value); got+=r.value.length;
        var pct=total?Math.min(99,got*100/total):Math.min(95,got/1048576*10);
        show(pct, '下载中：'+(name||'文件')+'  '+pct.toFixed(0)+'%  '+(got/1048576).toFixed(2)+' MB'+(total?(' / '+(total/1048576).toFixed(2)+' MB'):''));
      }
    } else {
      var b=await resp.blob(); chunks.push(new Uint8Array(await b.arrayBuffer()));
      got=b.size;
    }
    var buf=new Uint8Array(got); var off=0;
    for(var i=0;i<chunks.length;i++){ buf.set(chunks[i],off); off+=chunks[i].length; }
    var blob=new Blob([buf]);
    var saved=false;
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.save_chat_file){
        var b64=await new Promise(function(res){
          var fr=new FileReader();
          fr.onload=function(){ var s=String(fr.result||''); res(s.indexOf(',')>=0?s.split(',')[1]:s); };
          fr.readAsDataURL(blob);
        });
        var r2=await window.pywebview.api.save_chat_file(name||'chat-file', b64);
        if(r2 && r2.ok){ saved=true; show(100,'已保存到：'+r2.path); toast('已保存到：'+r2.path,'ok'); }
        else { show(0,'保存失败：'+((r2&&r2.error)||'')); }
      }
    }catch(e){}
    if(!saved){
      var a=document.createElement('a');
      a.href=URL.createObjectURL(blob);
      a.download=name||'chat-file';
      document.body.appendChild(a); a.click();
      setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); },1500);
      show(100,'已交给浏览器下载（默认在“下载”目录）');
      toast('已开始下载，浏览器默认保存到“下载”目录','ok');
    }
    hideLater();
  }catch(e){
    show(0,'下载失败：'+e.message); hideLater();
  }
}

function chatImgFail(img){
  try{
    img.style.display='none';
    var d=document.createElement('div');
    d.className='chat-file';
        d.innerHTML='📷 图片加载失败 <a href="javascript:void(0)" data-action="chatImgRetry">重试</a>';
    img.parentNode.appendChild(d);
  }catch(e){}
}

function chatShowImg(src){
  var m=document.getElementById('chatImgMask');
  if(!m){ m=document.createElement('div'); m.id='chatImgMask'; m.innerHTML='<img><a class="chat-img-dl" title="下载图片">⤓</a>'; document.body.appendChild(m);
    m.onclick=function(){ m.style.display='none'; }; }
  m.querySelector('img').src=src;
  var dl=m.querySelector('a.chat-img-dl');
  if(dl){ dl.href=src; dl.download='chat-image.jpg'; dl.onclick=function(ev){ ev.stopPropagation(); }; }
  m.style.display='flex';
}

var CHAT_UI={blocked:false,muted:false,pending:null};
async function chatLoadStatus(){
  try{
    var r=await authApi('/chat/status?peer='+encodeURIComponent(CHAT.peer),{},'GET');
    var st=(r&&r.status)||{};
    CHAT_UI.blocked=!!st.blocked; CHAT_UI.muted=!!st.muted;
    var bb=document.getElementById('chatBlockBtn'); if(bb) bb.textContent=CHAT_UI.blocked?'解除拉黑':'拉黑';
    var mb=document.getElementById('chatMuteBtn'); if(mb) mb.textContent=CHAT_UI.muted?'恢复提醒':'不提醒';
    var banned=(r&&r.punish&&r.punish.ban&&r.punish.ban.until>(Date.now()/1000));
    var inp=document.getElementById('chatInput'); var sb=document.getElementById('chatSendBtn'); var fb=document.getElementById('chatFileBtn');
    if(inp) inp.disabled=!!banned; if(sb) sb.disabled=!!banned; if(fb) fb.disabled=!!banned;
    var note=document.getElementById('chatBlockedNote');
    if(!note){ note=document.createElement('div'); note.id='chatBlockedNote'; note.className='chat-blocked';
      var head=document.querySelector('#chatPanel .chat-head'); if(head&&head.parentNode) head.parentNode.insertBefore(note, head.nextSibling); }
    note.textContent = banned ? '你当前被聊天封禁' : (st.blocked_by ? '对方已拒收你的消息' : '');
    note.style.display = (banned||st.blocked_by)?'block':'none';
  }catch(e){}
}
var _chatOpen = chatOpen;
chatOpen = async function(peer){ await _chatOpen(peer); await chatLoadStatus(); };
var _chatInit = chatInit;
chatInit = async function(){ await _chatInit(); await chatLoadStatus(); };

document.getElementById('chatReportBtn') && (document.getElementById('chatReportBtn').onclick=async function(){
  var reason=prompt('举报原因（将附上最近聊天上下文）','');
  if(reason===null) return;
  if(!reason.trim()){ toast('请填写举报原因','err'); return; }
  var ctx=CHAT.messages.slice(-10).map(function(m){return m.from+': '+(m.text||m.name||'');}).join('\n').slice(0,1800);
  try{ var r=await authApi('/chat/report',{peer:CHAT.peer,reason:reason,context:ctx},'POST');
    toast(r&&r.ok?'举报已提交':'举报失败：'+((r&&r.error)||''), (r&&r.ok)?'ok':'err'); }
  catch(e){ toast('举报失败：'+e.message,'err'); }
});
document.getElementById('chatBlockBtn') && (document.getElementById('chatBlockBtn').onclick=async function(){
  var on=!CHAT_UI.blocked;
  try{ await authApi('/chat/block',{peer:CHAT.peer,on:on},'POST');
    toast(on?('已拉黑 '+CHAT.peer):('已解除拉黑 '+CHAT.peer),'ok'); await chatLoadStatus(); chatLoadContacts(); }
  catch(e){ toast('操作失败：'+e.message,'err'); }
});
document.getElementById('chatMuteBtn') && (document.getElementById('chatMuteBtn').onclick=async function(){
  var on=!CHAT_UI.muted;
  try{ await authApi('/chat/mute',{peer:CHAT.peer,on:on},'POST');
    toast(on?'已关闭该会话提醒':'已恢复提醒','ok'); await chatLoadStatus(); chatLoadContacts(); }
  catch(e){ toast('操作失败：'+e.message,'err'); }
});
document.getElementById('chatDeleteBtn') && (document.getElementById('chatDeleteBtn').onclick=async function(){
  if(!confirm('删除当前会话记录？（只影响你自己）')) return;
  try{ await authApi('/chat/delete',{peer:CHAT.peer},'POST');
    toast('会话已删除','ok'); await chatOpen(CHAT.peer); }
  catch(e){ toast('删除失败：'+e.message,'err'); }
});

/* 附件发送（V6.1.4：图片自动压缩，避免大图上传失败/太慢） */
(function(){
  var fb=document.getElementById('chatFileBtn'), fi=document.getElementById('chatFile');
  if(!fb||!fi) return;
  fb.onclick=function(){ fi.click(); };

  function compressImage(file){
    return new Promise(function(resolve){
      try{
        var img=new Image();
        var url=URL.createObjectURL(file);
        img.onload=function(){
          try{
            var max=1600, w=img.width, h=img.height;
            var scale=Math.min(1, max/Math.max(w,h));
            w=Math.round(w*scale); h=Math.round(h*scale);
            var cv=document.createElement('canvas'); cv.width=w; cv.height=h;
            cv.getContext('2d').drawImage(img,0,0,w,h);
            cv.toBlob(function(blob){
              URL.revokeObjectURL(url);
              if(!blob){ resolve(null); return; }
              var fr=new FileReader();
              fr.onload=function(){ resolve({data:fr.result, name:(file.name||'image').replace(/\.[^.]+$/,'')+'.jpg', size:blob.size}); };
              fr.readAsDataURL(blob);
            }, 'image/jpeg', 0.85);
          }catch(e){ URL.revokeObjectURL(url); resolve(null); }
        };
        img.onerror=function(){ URL.revokeObjectURL(url); resolve(null); };
        img.src=url;
      }catch(e){ resolve(null); }
    });
  }

  async function uploadAndSend(file, data, name){
    try{
      var r=await authApi('/chat/upload',{name:name,data:data},'POST');
      if(!r||!r.ok){
        _uilog('chat upload fail: '+((r&&r.error)||''));
        toast('上传失败：'+((r&&r.error)||'未知错误'),'err');
        return;
      }
      _uilog('chat upload ok: '+r.file+' '+r.size+'B');
      var isImg=/^image\//.test(file.type) || /\.(png|jpe?g|webp|gif)$/i.test(name);
      var rr=await authApi('/chat/send',{to:CHAT.peer,type:isImg?'image':'file',
        text:'',file:r.file,name:r.name,size:r.size},'POST');
      if(rr&&rr.ok){ toast('已发送','ok'); await chatOpen(CHAT.peer); }
      else {
        _uilog('chat send fail: '+((rr&&rr.error)||''));
        toast('发送失败（消息）：'+((rr&&rr.error)||'未知错误'),'err');
      }
    }catch(e){
      _uilog('chat upload/send throw: '+e.message);
      toast('发送失败：'+e.message,'err');
    }
  }

  fi.onchange=async function(){
    var f=fi.files&&fi.files[0]; if(!f){ return; }
    try{
      if(/^image\//.test(f.type)){
        toast('处理图片…','');
        var c=await compressImage(f);
        if(c){ await uploadAndSend(f, c.data, c.name); }
        else {
          if(f.size>25*1024*1024){ toast('图片不能超过 25MB','err'); return; }
          var rd=new FileReader();
          rd.onload=function(){ uploadAndSend(f, rd.result, f.name); };
          rd.readAsDataURL(f);
        }
      } else {
        if(f.size>25*1024*1024){ toast('文件不能超过 25MB','err'); return; }
        toast('上传中…','');
        var rd2=new FileReader();
        rd2.onload=function(){ uploadAndSend(f, rd2.result, f.name); };
        rd2.readAsDataURL(f);
      }
    } finally {
      fi.value='';
    }
  };
})();

/* P4: 管理员举报中心 */
async function openReports(){
  var mask=document.getElementById('reportMask');
  if(!mask){
    mask=document.createElement('div'); mask.id='reportMask';
    mask.innerHTML='<div class="panel"><h3 style="margin:0 0 10px">最近举报（100 条）</h3><div id="reportList" style="font-size:var(--fs-xs);color:var(--sub)">加载中…</div><div style="text-align:right;margin-top:12px"><button class="btn ghost" type="button" id="reportCloseBtn">关闭</button></div></div>';
    document.body.appendChild(mask);
    document.getElementById('reportCloseBtn').onclick=function(){ mask.style.display='none'; };
    mask.onclick=function(ev){ if(ev.target===mask) mask.style.display='none'; };
  }
  mask.style.display='flex';
  var box=document.getElementById('reportList');
  try{
    var r=await authApi('/reports',{},'GET'); var items=(r&&r.items)||[];
    if(!items.length){ box.innerHTML='暂无举报'; return; }
    box.innerHTML=items.map(function(x){
      var d=new Date((x.ts||0)*1000); var t=d.getMonth()+1+'-'+d.getDate()+' '+String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
      return '<div class="report-row"><b>'+esc(x.from||'')+' → '+esc(x.to||'')+'</b><div class="sub">'+t+' · 状态 '+esc(x.status||'pending')+'</div>'+
        '<div>原因：'+esc(x.reason||'')+'</div>'+
        '<div class="sub" style="white-space:pre-wrap;max-height:80px;overflow:auto">'+esc((x.context||'').slice(0,600))+'</div>'+
        '<div class="report-actions">'+
          '<button class="btn danger" data-action="punishUser" data-user="'+esc(x.to||'')+'" data-punish="ban">封禁</button>'+
          '<button class="btn ghost" data-action="punishUser" data-user="'+esc(x.to||'')+'" data-punish="limit">限制</button>'+
          '<button class="btn ghost" data-action="punishUser" data-user="'+esc(x.to||'')+'" data-punish="warn">警告</button>'+
          '<button class="btn ghost" data-action="punishUser" data-user="'+esc(x.to||'')+'" data-punish="unban">解除</button>'+
        '</div></div>';
    }).join('');
  }catch(e){ box.innerHTML='<span style="color:var(--err)">加载失败：'+esc(e.message)+'</span>'; }
}
window.openReports=openReports;
async function exportSource(){
  const btn = document.getElementById('exportSourceBtn');
  if (!btn) return;
  const oldText = btn.textContent;
  btn.disabled = true; btn.textContent = '整理中…';
  try{
    const native = !!(window.pywebview && window.pywebview.api);
    const url = BASE + '/source/export' + (native ? '?save=1&_=' : '?_=') + Date.now();
    const resp = await fetch(url, {method:'GET', headers:Object.assign({'X-Bot-Token':TOKEN}, authHeaders()), cache:'no-store'});
    if (!resp.ok){
      let msg = 'HTTP ' + resp.status;
      try{ const j = await resp.json(); msg = j.message || j.error || msg; }catch(e){}
      throw new Error(msg);
    }
    if (native){
      const r = await resp.json();
      if (!r || !r.ok) throw new Error((r && (r.message || r.error)) || '整理失败');
      cqAlert('源码 ZIP 已生成：\n' + r.path);
      logLine('源码 ZIP 已生成：' + r.path, 'ok');
    } else {
      const blob = await resp.blob();
      let fn = '苍穹小站-源码.zip';
      const cd = resp.headers.get('Content-Disposition') || '';
      const m = cd.match(/filename\*=UTF-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i);
      if (m){ try{ fn = decodeURIComponent(m[1]); }catch(e){ fn = m[1]; } }
      const a = document.createElement('a');
      const u = URL.createObjectURL(blob);
      a.href = u; a.download = fn; document.body.appendChild(a); a.click();
      setTimeout(function(){ URL.revokeObjectURL(u); a.remove(); }, 4000);
      logLine('源码 ZIP 已开始下载：' + fn, 'ok');
    }
  }catch(e){
    cqAlert('整理源码失败：' + e.message);
    logLine('整理源码失败：' + e.message, 'err');
  }finally{
    btn.disabled = false; btn.textContent = oldText || '整理源码';
  }
}
window.exportSource = exportSource;

async function punishUser(user, action){
  var hours=0;
  if(action==='limit'){ var h=prompt('限制多少小时？','24'); if(h===null) return; hours=parseInt(h)||0; if(hours<=0){ toast('请输入有效小时数','err'); return; } }
  if(!confirm((action==='ban'?'封禁':action==='limit'?'限制 '+hours+' 小时':action==='warn'?'警告':'解除处罚')+' → '+user+' ?')) return;
  try{ var r=await authApi('/chat/punish',{user:user,action:action,hours:hours,reason:'来自举报处理'},'POST');
    toast(r&&r.ok?'已执行':'操作失败：'+((r&&r.error)||''), (r&&r.ok)?'ok':'err'); openReports(); }
  catch(e){ toast('操作失败：'+e.message,'err'); }
}
window.punishUser=punishUser;

(function(){
  var btn=document.getElementById('reportsBtn');
  if(btn){ btn.onclick=openReports; }
  var eb=document.getElementById('exportSourceBtn');
  if(eb){ eb.onclick=exportSource; }
  var _aa=applyAuthUI;
  applyAuthUI=function(){ _aa(); var b=document.getElementById('reportsBtn'); if(b) b.style.display=(permRank(AUTH.perm)>=6)?'':'none'; var e=document.getElementById('exportSourceBtn'); if(e) e.style.display=(permRank(AUTH.perm)>=6)?'':'none'; };
})();

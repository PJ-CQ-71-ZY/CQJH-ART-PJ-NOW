
// ================= 新消息通知（参考 TF：标签红点 + toast） =================
(function(){
  var LAST_UNREAD = 0;
  var POLLING = false;

  function ensureTabBadge(){
    var tab = document.getElementById('tabChat');
    if (!tab) return null;
    var b = document.getElementById('chatTabBadge');
    if (!b){
      b = document.createElement('span');
      b.id = 'chatTabBadge';
      b.style.cssText = 'margin-left:6px;background:var(--err);color:#fff;border-radius:9px;padding:0 6px;font-size:var(--fs-xs);line-height:16px;display:none';
      tab.appendChild(b);
    }
    return b;
  }

  async function pollUnread(){
    if (POLLING) return;
    if (!AUTH || !AUTH.name) return;
    POLLING = true;
    try{
      var r = await authApi('/chat/list', {}, 'GET');
      var list = (r && r.contacts) || [];
      var total = 0;
      for (var i = 0; i < list.length; i++) total += (+list[i].unread || 0);
      var b = ensureTabBadge();
      if (b){
        b.textContent = total > 99 ? '99+' : String(total);
        b.style.display = total > 0 ? 'inline-block' : 'none';
      }
      if (total > LAST_UNREAD && CURRENT_TAB !== 'chat'){
        var diff = total - LAST_UNREAD;
        toast('收到 ' + diff + ' 条新消息', 'ok');
        // 标题闪一下，方便发现
        try{
          var old = document.title, n = 0;
          var it = setInterval(function(){
            n++;
            document.title = (n % 2 ? '【新消息】' : old);
            if (n >= 6){ clearInterval(it); document.title = old; }
          }, 600);
        }catch(e){}
      }
      LAST_UNREAD = total;
    }catch(e){}
    POLLING = false;
  }

  window.startUnreadPoll = function(){
    try{ localStorage.setItem('unreadPollOn', '1'); }catch(e){}
    if (window.__unreadTimer) return;
    window.__unreadTimer = setInterval(pollUnread, 8000);
    setTimeout(pollUnread, 1200);
  };
  window.stopUnreadPoll = function(){
    try{ localStorage.setItem('unreadPollOn', '0'); }catch(e){}
    if (window.__unreadTimer){ clearInterval(window.__unreadTimer); window.__unreadTimer = null; }
    var b = document.getElementById('chatTabBadge'); if (b) b.style.display='none';
    LAST_UNREAD = 0;
  };
  // 聊天页内已读后清零
  var _co = window.chatOpen;
  if (typeof _co === 'function'){
    window.chatOpen = async function(peer){ await _co(peer); LAST_UNREAD = 0; var b = document.getElementById('chatTabBadge'); if (b) b.style.display='none'; };
  }
  // 登录后启动、退登停止
  var _au = window.applyAuthUI;
  if (typeof _au === 'function'){
    window.applyAuthUI = function(){
      _au();
      if (AUTH && AUTH.name) startUnreadPoll(); else stopUnreadPoll();
    };
  }
  if (AUTH && AUTH.name) setTimeout(startUnreadPoll, 1500);
})();

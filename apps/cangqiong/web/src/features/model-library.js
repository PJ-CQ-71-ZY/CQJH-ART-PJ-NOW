
/* ===== 落尘模型库：iframe 接入 / 3D 预览浮层 / 模型审核 ===== */
(function(){
  function modelGalleryBase(){
    try {
      return (typeof plan3dBase === 'function' ? plan3dBase() : (typeof BASE !== 'undefined' ? BASE : '')) + '/plan3d/models';
    } catch(e){ return '/plan3d/models'; }
  }
  function modelUrlWithAuth(url){
    try {
      var o = new URL(url).origin;
      if (location.origin !== o && typeof AUTH !== 'undefined' && AUTH && AUTH.token){
        url += (url.indexOf('#') >= 0 ? '&' : '#') + 'ut=' + encodeURIComponent(AUTH.token);
      }
    } catch(e){}
    return url;
  }
  window.ensureModelGalleryFrame = function(){
    var f = document.getElementById('modelGalleryFrame');
    if (!f) return;
    var src = f.getAttribute('src') || '';
    if (!src || src === 'about:blank'){
      f.src = modelUrlWithAuth(modelGalleryBase() + '?embed=1&_=' + Date.now());
    }
  };
  window.postModelGallery = function(msg){
    try {
      var f = document.getElementById('modelGalleryFrame');
      if (f && f.contentWindow) f.contentWindow.postMessage(msg || {}, '*');
    } catch(e){}
  };
  window.refreshModelGallery = function(){ window.postModelGallery({type:'models:refresh'}); };
  window.openModelPreview = function(id, title){
    try {
      var ov = document.getElementById('modelPreviewOverlay');
      var f = document.getElementById('modelPreviewFrame');
      if (!ov || !f) return;
      var t = document.getElementById('modelPreviewTitle');
      if (t) t.textContent = title ? ('模型 3D 预览 · ' + title) : '模型 3D 预览';
      f.src = modelUrlWithAuth(modelGalleryBase() + '?preview=' + encodeURIComponent(String(id || '')) + '&embed=1&_=' + Date.now());
      ov.classList.add('show');
      var c = document.getElementById('modelPreviewClose'); if (c) c.focus();
    } catch(e){}
  };
  window.closeModelPreview = function(){
    try {
      var ov = document.getElementById('modelPreviewOverlay');
      var f = document.getElementById('modelPreviewFrame');
      if (ov) ov.classList.remove('show');
      if (f) f.src = 'about:blank';
    } catch(e){}
  };
  window.loadModelReview = async function(){
    var box = document.getElementById('modelReviewList');
    if (!box) return;
    box.innerHTML = '<div class="hint">加载中…</div>';
    try {
      var r = await authApi('/plan3d/models/review_list', {});
      var items = (r && r.items) || [];
      if (!items.length){
        box.innerHTML = '<div class="hint">暂无待审核模型。</div>';
        return;
      }
      box.innerHTML = items.map(function(it){
        var id = esc(String(it.id || ''));
        var title = esc(it.title || '未命名模型');
        var av = avatarHtml(it.author, it.author_avatar);
        var perm = esc(it.author_perm || '');
        return '<div class="model-review-card">' +
          '<div class="model-review-cover">3D 模型 · ' + (Number(it.count) || 0) + ' 栋建筑</div>' +
          '<div class="model-review-body">' +
            '<div class="plaza-card-top" style="display:flex;align-items:center;gap:6px">' + av +
              '<b>' + esc(it.author || '') + '</b>' +
              (perm ? '<span class="badge p' + permRank(it.author_perm) + '">' + perm + '</span>' : '') +
              '<span class="spacer" style="flex:1"></span><span class="plaza-id">#' + id + '</span></div>' +
            '<div class="mr-title">' + title + '</div>' +
            (it.description ? '<div class="mr-desc">' + esc(it.description) + '</div>' : '') +
            (it.prompt ? '<div class="mr-prompt">' + esc(String(it.prompt).slice(0, 300)) + '</div>' : '') +
            '<div class="mr-meta">已提交：' + (it.submitted_at ? new Date(Number(it.submitted_at) * 1000).toLocaleString() : '') + '</div>' +
            '<div class="model-review-btns">' +
              '<button class="btn ghost" data-mr-preview="' + id + '">3D 预览</button>' +
              '<button class="btn" data-mr-approve="' + id + '">通过</button>' +
              '<button class="btn danger" data-mr-reject="' + id + '">打回</button>' +
            '</div>' +
            '<div class="mr-reject" id="mrrej_' + id + '">' +
              '<textarea placeholder="填写打回理由"></textarea>' +
              '<div class="mr-reject-actions">' +
                '<button class="btn ghost" data-mr-cancel="' + id + '">取消</button>' +
                '<button class="btn danger" data-mr-confirm="' + id + '">确认打回</button>' +
              '</div>' +
            '</div>' +
          '</div>' +
        '</div>';
      }).join('');
    } catch(e){
      box.innerHTML = '<div class="hint" style="color:var(--err)">加载失败：' + esc(e.message || e) + '</div>';
    }
  };
  window.reviewModelAction = async function(id, action, reason){
    try {
      await authApi('/plan3d/models/review', {id:id, action:action, reason:reason || ''});
      if (typeof loadReview === 'function') loadReview();
      if (typeof window.loadModelReview === 'function') window.loadModelReview();
      try { window.refreshModelGallery(); } catch(e){}
    } catch(e){
      cqAlert('操作失败：' + (e.message || e));
    }
  };
  (function bindModelReview(){
    var box = document.getElementById('modelReviewList');
    if (!box) return;
    box.addEventListener('click', function(e){
      var b = e.target.closest('button');
      if (!b) return;
      var p = b.getAttribute('data-mr-preview');
      if (p){ window.openModelPreview(p); return; }
      var a = b.getAttribute('data-mr-approve');
      if (a){ window.reviewModelAction(a, 'approve'); return; }
      var r = b.getAttribute('data-mr-reject');
      if (r){
        var el = document.getElementById('mrrej_' + r);
        if (el) el.style.display = 'block';
        return;
      }
      var c = b.getAttribute('data-mr-cancel');
      if (c){
        var el2 = document.getElementById('mrrej_' + c);
        if (el2) el2.style.display = 'none';
        return;
      }
      var f = b.getAttribute('data-mr-confirm');
      if (f){
        var wrap = document.getElementById('mrrej_' + f);
        var ta = wrap ? wrap.querySelector('textarea') : null;
        var reason = ta ? ta.value.trim() : '';
        if (!reason){ cqAlert('请填写打回理由'); return; }
        window.reviewModelAction(f, 'reject', reason);
      }
    });
  })();
  (function ensureGalleryOnPlan(){
    var prev = window.switchTab;
    if (typeof prev !== 'function') return;
    window.switchTab = function(key, opts){
      var r = prev.apply(this, arguments);
      try {
        if (key === 'plan'){
          try{ planRender(); }catch(e){}
        } else {
          window.postModelGallery({type:'models:visibility', visible:false});
          if (key === 'review'){
            setTimeout(function(){
              try { if (typeof window.loadModelReview === 'function') window.loadModelReview(); } catch(e){}
            }, 350);
          }
        }
      } catch(e){}
      return r;
    };
  })();
  (function bindReviewRefresh(){
    var rb = document.getElementById('reviewRefresh');
    if (!rb) return;
    rb.onclick = function(){
      try { if (typeof loadReview === 'function') loadReview(); } catch(e){}
      try { if (typeof window.loadModelReview === 'function') window.loadModelReview(); } catch(e){}
    };
  })();
})();


(function(){
  'use strict';
  var LANGS = ['zh-CN','zh-TW','ja','en','ko'];
  // 专有名词不翻译：等级、品牌、用户名；后面还会从 /users 动态补充用户名
  var PROTECTED = new Set(['尘间','步青','回廊','潮汐','云顶','苍穹','终梦','苍穹小站','苍穹小站 · 绘忆','苍穹小站·绘忆','绘忆','舟叶','千望']);
  var TITLE_MAP = {'zh-CN':'苍穹小站 · 绘忆','zh-TW':'苍穹小站 · 绘忆','ja':'苍穹小站 · 绘忆','en':'苍穹小站 · 绘忆','ko':'苍穹小站 · 绘忆'};
  var LS_KEY = 'cangqiong.lang.v1';
  function addProtected(w){ w = String(w || ''); if (w) PROTECTED.add(w); }
  function maskProtected(s){
    var out = String(s == null ? '' : s), terms = [], arr = [];
    PROTECTED.forEach(function(w){ if (w) arr.push(w); });
    arr.sort(function(a,b){ return b.length - a.length; });
    for (var i = 0; i < arr.length; i++){
      var w = arr[i];
      if (out.indexOf(w) < 0) continue;
      var token = '⟦CQ' + terms.length + '⟧';
      out = out.split(w).join(token);
      terms.push(w);
    }
    return {masked:out, terms:terms};
  }
  function unmaskProtected(s, terms){
    var out = String(s);
    for (var i = 0; i < terms.length; i++) out = out.split('⟦CQ' + i + '⟧').join(terms[i]);
    return out;
  }
  var ATTRS = ['placeholder','title','aria-label','alt'];
  var CJK = /[\u3400-\u9fff\uf900-\ufaff]/;
  var SKIP = '#langSel, script, style, noscript, #rail .rail-btn .t b, #musicTags .chipbtn, .plaza-card-prompt, .plaza-prompt-full, .mr-prompt, .mr-title, .mr-desc, #detailBody, #imgBody, #plazaDTitle, #plazaDPrompt, [data-no-i18n]';
  var current = 'zh-CN';

  function detectSystemLang(){
    var raw = '';
    try{ raw = String((navigator.languages && navigator.languages[0]) || navigator.language || 'en'); }catch(e){ raw = 'en'; }
    raw = raw.toLowerCase().replace(/_/g, '-');
    if (raw.indexOf('zh-tw') === 0 || raw.indexOf('zh-hk') === 0 || raw.indexOf('zh-mo') === 0 || raw.indexOf('zh-hant') >= 0) return 'zh-TW';
    if (raw.indexOf('zh') === 0) return 'zh-CN';
    if (raw.indexOf('ja') === 0) return 'ja';
    if (raw.indexOf('ko') === 0) return 'ko';
    // 不在上面 5 种里的系统语言，默认英文
    return 'en';
  }
  try{
    var saved = localStorage.getItem(LS_KEY);
    current = (saved && LANGS.indexOf(saved) >= 0) ? saved : detectSystemLang();
  }catch(e){ current = detectSystemLang(); }

  var memo = Object.create(null);
  var textState = new WeakMap();
  var attrState = new WeakMap();
  var trackedText = new Set();
  var trackedAttrs = new Set();
  var queue = [];
  var timer = null;
  var observer = null;
  var draining = false;

  function hasCJK(s){ return CJK.test(String(s || '')); }
  function keyOf(lang, text){ return lang + '\u0001' + text; }
  function trimParts(s){
    var m = /^([\s]*)([\s\S]*?)([\s]*)$/.exec(String(s == null ? '' : s));
    return m ? {pre:m[1], core:m[2], suf:m[3]} : {pre:'', core:String(s || ''), suf:''};
  }
  function isSkipped(el){
    if (!el) return true;
    try{ return !!(el.closest && el.closest(SKIP)); }catch(e){ return false; }
  }
  function ensureOptionValue(el){
    if (!el || el.tagName !== 'OPTION') return;
    if (el.closest && el.closest('#langSel')) return;
    try{ if (!el.hasAttribute('value')) el.setAttribute('value', el.value); }catch(e){}
  }

  function considerText(node){
    if (!node || node.nodeType !== 3) return false;
    var parent = node.parentElement;
    if (!parent || isSkipped(parent)) return false;
    if (parent.tagName === 'OPTION') ensureOptionValue(parent);
    var val = node.nodeValue || '';
    var st = textState.get(node);
    if (st && st.lang === current && val === st.dst) return false;
    var src = val;
    if (st && (val === st.dst || val === st.src)) src = st.src;
    var parts = trimParts(src);
    if (!hasCJK(parts.core)) return false;
    if (!hasCJK(maskProtected(parts.core).masked)) return false;
    if (!st){ st = {el:parent}; textState.set(node, st); trackedText.add(node); }
    st.src = src; st.core = parts.core; st.pre = parts.pre; st.suf = parts.suf;
    queue.push({kind:'text', node:node, src:src, core:parts.core, pre:parts.pre, suf:parts.suf});
    return true;
  }

  function considerAttrs(el){
    if (!el || el.nodeType !== 1 || isSkipped(el)) return false;
    var st = attrState.get(el);
    if (!st){ st = {}; attrState.set(el, st); }
    var changed = false;
    function one(a, val){
      val = String(val == null ? '' : val);
      if (!hasCJK(val)) return;
      var rec = st[a];
      if (rec && rec.lang === current && val === rec.dst) return;
      var src = val;
      if (rec && (val === rec.dst || val === rec.src)) src = rec.src;
      var parts = trimParts(src);
      if (!hasCJK(parts.core)) return;
      if (!hasCJK(maskProtected(parts.core).masked)) return;
      if (!rec){ rec = {el:el, attr:a}; st[a] = rec; trackedAttrs.add(rec); }
      rec.src = src; rec.core = parts.core; rec.pre = parts.pre; rec.suf = parts.suf;
      queue.push({kind:'attr', rec:rec, src:src, core:parts.core, pre:parts.pre, suf:parts.suf});
      changed = true;
    }
    for (var i = 0; i < ATTRS.length; i++){
      var a = ATTRS[i];
      if (el.hasAttribute && el.hasAttribute(a)) one(a, el.getAttribute(a) || '');
    }
    if (el.tagName === 'INPUT' && /^(button|submit|reset)$/i.test(el.type || '')) one('value', el.value || '');
    return changed;
  }

  function walkSubtree(root){
    var changed = false;
    if (!root) return false;
    if (root.nodeType === 3) return considerText(root);
    if (root.nodeType !== 1) return false;
    if (isSkipped(root)) return false;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
    var n;
    while ((n = walker.nextNode())){ if (considerText(n)) changed = true; }
    var els = [root].concat(Array.prototype.slice.call(root.getElementsByTagName('*')));
    for (var i = 0; i < els.length; i++){ if (considerAttrs(els[i])) changed = true; }
    return changed;
  }
  function walkAll(){ var changed = walkSubtree(document.body); if (changed) flushQueue(); }

  function flushQueue(){
    if (current === 'zh-CN' || timer || draining) return;
    timer = setTimeout(function(){ timer = null; drainQueue(); }, 35);
  }

  async function requestTranslations(texts, lang){
    var jobs = [], seen = {};
    for (var i = 0; i < texts.length; i++){
      var t = String(texts[i]), k = keyOf(lang, t);
      if (memo[k] || seen[k]) continue;
      seen[k] = 1;
      var mk = maskProtected(t);
      if (!hasCJK(mk.masked)){ memo[k] = t; continue; }
      jobs.push({src:t, masked:mk.masked, terms:mk.terms});
    }
    var chunks = [], cur = [], size = 0;
    for (var j = 0; j < jobs.length; j++){
      var lt = jobs[j].masked.length;
      if (cur.length && (cur.length >= 30 || size + lt > 1000)){ chunks.push(cur); cur = []; size = 0; }
      cur.push(jobs[j]); size += lt + 12;
    }
    if (cur.length) chunks.push(cur);
    for (var ci = 0; ci < chunks.length; ci++){
      try{
        var hdr = {'Content-Type':'application/json','X-Bot-Token': (typeof TOKEN !== 'undefined' ? TOKEN : '')};
        try{ if (typeof authHeaders === 'function'){ var ah = authHeaders() || {}; for (var kk in ah) hdr[kk] = ah[kk]; } }catch(e){}
        var payload = chunks[ci].map(function(j){ return j.masked; });
        var resp = await fetch(BASE + '/i18n/translate', {method:'POST', headers:hdr, body:JSON.stringify({lang:lang, texts:payload})});
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        var jr = await resp.json();
        var results = (jr && jr.results) || [];
        for (var ti = 0; ti < chunks[ci].length; ti++){
          if (results[ti] !== undefined && results[ti] !== null) memo[keyOf(lang, chunks[ci][ti].src)] = unmaskProtected(String(results[ti]), chunks[ci][ti].terms);
        }
      }catch(e){}
    }
  }

  function applyEntry(it, dst, lang){
    if (it.kind === 'text'){
      var node = it.node;
      if (!node || !node.isConnected || !node.parentElement) return;
      var st = textState.get(node);
      if (!st) return;
      var cur = node.nodeValue || '';
      if (cur !== it.src && cur !== st.dst) return;
      st.dst = it.pre + dst + it.suf;
      st.lang = lang;
      node.nodeValue = st.dst;
    } else {
      var rec = it.rec;
      if (!rec || !rec.el || !rec.el.isConnected) return;
      var cur2 = rec.el.getAttribute(rec.attr) || '';
      if (cur2 !== it.src && cur2 !== rec.dst) return;
      rec.dst = it.pre + dst + it.suf;
      rec.lang = lang;
      rec.el.setAttribute(rec.attr, rec.dst);
    }
  }

  async function drainQueue(){
    if (draining) return;
    if (current === 'zh-CN'){ queue = []; return; }
    draining = true;
    try{
      while (queue.length){
        var lang = current;
        var items = queue.splice(0);
        if (lang === 'zh-CN') break;
        var wanted = [], seen = {};
        for (var i = 0; i < items.length; i++){
          var it = items[i], k = keyOf(lang, it.core);
          if (!memo[k] && !seen[k]){ seen[k] = 1; wanted.push(it.core); }
        }
        if (wanted.length) await requestTranslations(wanted, lang);
        if (lang !== current) continue;
        for (var j = 0; j < items.length; j++){
          var e = items[j], dst = memo[keyOf(lang, e.core)];
          if (dst === undefined || dst === null || dst === '') continue;
          applyEntry(e, String(dst), lang);
        }
      }
    } finally {
      draining = false;
      if (queue.length && current !== 'zh-CN') flushQueue();
    }
  }

  function startObserver(){
    if (observer) return;
    observer = new MutationObserver(function(muts){
      if (current === 'zh-CN') return;
      var changed = false;
      for (var i = 0; i < muts.length; i++){
        var m = muts[i];
        if (m.type === 'characterData'){
          if (considerText(m.target)) changed = true;
        } else if (m.type === 'childList'){
          for (var j = 0; j < m.addedNodes.length; j++){
            var n = m.addedNodes[j];
            if (n.nodeType === 3){ if (considerText(n)) changed = true; }
            else if (n.nodeType === 1){ if (walkSubtree(n)) changed = true; }
          }
        } else if (m.type === 'attributes'){
          if (considerAttrs(m.target)) changed = true;
        }
      }
      if (changed) flushQueue();
    });
    observer.observe(document.body, {childList:true, subtree:true, characterData:true, attributes:true, attributeFilter:['placeholder','title','aria-label','alt']});
  }
  function stopObserver(){ if (observer){ try{ observer.disconnect(); }catch(e){} observer = null; } }

  function restoreOriginal(){
    if (timer){ clearTimeout(timer); timer = null; }
    queue = [];
    trackedText.forEach(function(node){
      var st = textState.get(node);
      if (!st) return;
      try{ if (node.isConnected){ node.nodeValue = st.src; st.dst = st.src; st.lang = 'zh-CN'; } }catch(e){}
    });
    trackedAttrs.forEach(function(rec){
      if (!rec || !rec.el) return;
      try{ if (rec.el.isConnected){ rec.el.setAttribute(rec.attr, rec.src); rec.dst = rec.src; rec.lang = 'zh-CN'; } }catch(e){}
    });
  }
  function applyDocTitle(){
    try{
      if (current === 'zh-CN'){ if (document.title !== 'AUTH-OPEN') document.title = TITLE_MAP['zh-CN']; }
      else if (document.title !== 'AUTH-OPEN' && TITLE_MAP[current]) document.title = TITLE_MAP[current];
    }catch(e){}
  }
  function refreshProtectedNames(){
    var before = PROTECTED.size;
    try{ if (typeof AUTH !== 'undefined' && AUTH && AUTH.name) addProtected(AUTH.name); }catch(e){}
    return new Promise(function(resolve){
      try{
        var hdr = {'X-Bot-Token': (typeof TOKEN !== 'undefined' ? TOKEN : '')};
        try{ if (typeof authHeaders === 'function'){ var ah = authHeaders() || {}; for (var k in ah) hdr[k] = ah[k]; } }catch(e){}
        fetch(BASE + '/users', {headers:hdr, cache:'no-store'}).then(function(resp){
          return resp.ok ? resp.json() : null;
        }).then(function(j){
          if (j && j.users) j.users.forEach(function(u){ if (u && u.name) addProtected(String(u.name)); });
          resolve(PROTECTED.size !== before);
        }).catch(function(){ resolve(PROTECTED.size !== before); });
      }catch(e){ resolve(PROTECTED.size !== before); }
    });
  }
  function retryWalk(){
    if (current === 'zh-CN') return;
    refreshProtectedNames().then(function(changed){
      if (current === 'zh-CN') return;
      if (changed) restoreOriginal();
      walkAll(); applyDocTitle();
    });
  }

  window.setLanguage = function(lang){
    if (LANGS.indexOf(lang) < 0) lang = 'zh-CN';
    try{ localStorage.setItem(LS_KEY, lang); }catch(e){}
    current = lang;
    try{ document.documentElement.lang = (lang === 'zh-TW' ? 'zh-Hant' : lang); }catch(e){}
    var sel = document.getElementById('langSel');
    if (sel && sel.value !== lang) sel.value = lang;
    applyDocTitle();
    if (lang === 'zh-CN'){
      restoreOriginal();
      stopObserver();
    } else {
      startObserver();
      refreshProtectedNames().then(function(){ if (current === lang) walkAll(); });
      setTimeout(retryWalk, 1500);
      setTimeout(retryWalk, 3500);
    }
  };

  function init(){
    var sel = document.getElementById('langSel');
    if (sel){
      sel.value = current;
      sel.addEventListener('change', function(){ window.setLanguage(this.value); });
    }
    try{ document.documentElement.lang = (current === 'zh-TW' ? 'zh-Hant' : current); }catch(e){}
    applyDocTitle();
    if (current !== 'zh-CN'){
      setInterval(function(){ if (current !== 'zh-CN' && /[\u4e00-\u9fff]/.test(document.title) && document.title !== 'AUTH-OPEN') applyDocTitle(); }, 1000);
      setTimeout(function(){
        startObserver();
        refreshProtectedNames().then(function(){ if (current !== 'zh-CN') walkAll(); });
        setTimeout(retryWalk, 1500);
        setTimeout(retryWalk, 3500);
      }, 60);
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();


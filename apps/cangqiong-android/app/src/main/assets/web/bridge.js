/* ===========================================================
   苍穹小站 · 绘忆 — Android 原生桥（替换桌面版 pywebview）
   暴露 window.pywebview.api.*（与桌面 Python 侧同名同语义）
   =========================================================== */
(function () {
  "use strict";

  /* ---------- 自定义后端（先于 app.js 执行）：把本机保存的服务器地址暴露给前端 ---------- */
  var override = "";
  try { override = localStorage.getItem("androidServer") || ""; } catch (e) {}
  if (override) {
    try { window.__CQ_REMOTE_BASE__ = String(override).replace(/\/+$/, ""); } catch (e) {}
  }

  var seq = 0;
  var pending = {};
  var android = function () {
    try { return window.Android || null; } catch (e) { return null; }
  };

  /** 直接调用 Java 桥方法（不用 apply，兼容老版本 WebView） */
  function invoke(name, args, id) {
    var obj = android();
    if (!obj) return false;
    switch (name) {
      case "downloadMedia": obj.downloadMedia(String(args[0]), String(args[1]), id); return true;
      case "saveChatFile": obj.saveChatFile(String(args[0]), String(args[1]), id); return true;
      case "getSettings": obj.getSettings(id); return true;
      case "setTitle": obj.setTitle(String(args[0] || ""), id); return true;
      case "pickImage": obj.pickImage(String(args[0] || "cover"), id); return true;
      default: return false;
    }
  }

  function call(name, args) {
    return new Promise(function (resolve) {
      var id = "cb" + (++seq) + "_" + Date.now();
      pending[id] = resolve;
      try {
        if (!invoke(name, args, id)) {
          delete pending[id];
          resolve(null);
        }
      } catch (e) {
        delete pending[id];
        resolve(null);
      }
    });
  }

  /** 原生侧异步返回：window.__bridgeResolve(id, json, isError) */
  window.__bridgeResolve = function (id, json) {
    var resolve = pending[id];
    if (!resolve) return;
    delete pending[id];
    var data = null;
    try { data = json ? JSON.parse(json) : null; } catch (e) { data = null; }
    resolve(data);
  };

  function mediaUrl(file, prefix) {
    var base = (typeof BASE !== "undefined" && BASE) ? BASE : "";
    var token = (typeof TOKEN !== "undefined" && TOKEN) ? TOKEN : "";
    return base + prefix + encodeURIComponent(String(file)) + "?token=" + encodeURIComponent(token);
  }
  window.__mediaUrl = mediaUrl;

  window.pywebview = {
    api: {
      save_image: function (file) {
        return call("downloadMedia", [mediaUrl(file, "/image/"), String(file || "image")]);
      },
      save_chat_file: function (name, dataB64) {
        return call("saveChatFile", [String(name || "chat-file"), String(dataB64 || "")]);
      },
      get_settings: function () { return call("getSettings", []); },
      set_title: function (t) { return call("setTitle", [String(t || "")]); },
      pick_cover: function () { return call("pickImage", ["cover"]); },
      pick_bg: function () { return call("pickImage", ["bg"]); },
      debug_log: function (m) {
        try { var a = android(); if (a) a.debugLog(String(m)); } catch (e) {}
      }
    }
  };

  /* window.open → 原生图片预览（原页面用它看大图） */
  window.open = function (url) {
    try { var a = android(); if (a) a.openImage(String(url)); } catch (e) {}
    return null;
  };

  /* 页面加载完成后，用本机保存的自定义标题 / 背景 / 封面覆盖 */
  window.__applyNativeSettings = function (title, bg, cover) {
    try {
      if (title) {
        var input = document.getElementById("titleInput");
        if (input && !input.value) input.value = title;
        var intro = document.getElementById("introTitle");
        if (intro) intro.textContent = title;
        var brand = document.getElementById("brandTitle");
        if (brand) brand.textContent = title;
        document.title = title;
      }
      if (bg) {
        var old = document.getElementById("nativeBgStyle");
        if (old && old.parentNode) old.parentNode.removeChild(old);
        var st = document.createElement("style");
        st.id = "nativeBgStyle";
        st.textContent = 'body::before{background-image:url("' + bg + '") !important}';
        document.head.appendChild(st);
      }
      if (cover) {
        var wheat = document.querySelector("#intro .wheat");
        if (wheat) wheat.style.backgroundImage = 'url("' + cover + '")';
      }
    } catch (e) {}
  };

  /* 系统返回键：先关弹层，再回文生图，最后交给原生退出 */
  window.__androidBack = function () {
    try {
      // 新前端的动态弹层：模型 3D 预览 / 管理菜单 / 举报中心 / 工作流解析结果
      var ov = document.getElementById("modelPreviewOverlay");
      if (ov && ov.classList && ov.classList.contains("show")) { try { window.closeModelPreview(); } catch (e) {} return true; }
      var nm = document.getElementById("navMore");
      if (nm && nm.classList && nm.classList.contains("open")) { try { window.closeNavMore(); } catch (e) {} return true; }
      var closable = [".iplimit-mask", "#authPane", "#payMask", "#chatImgMask", "#reportMask", "#wfParseMask"];
      var found = null;
      for (var i = 0; i < closable.length; i++) {
        var list = document.querySelectorAll(closable[i]);
        for (var j = 0; j < list.length; j++) {
          var el = list[j];
          var st = window.getComputedStyle(el);
          if (!st || st.display === "none" || st.visibility === "hidden") continue;
          var rect = el.getBoundingClientRect();
          if (rect.width < 2 || rect.height < 2) continue;
          if (el.id === "verBlockMask" || el.id === "minVerMask") continue;
          found = el;
        }
      }
      if (found) { found.style.display = "none"; return true; }

      var active = document.querySelector(".tab.active");
      if (active && active.getAttribute("data-tab") !== "t2i") {
        var home = document.querySelector('.tab[data-tab="t2i"]');
        if (home) { home.click(); return true; }
      }
    } catch (e) {}
    return false;
  };

  /* 下载链接统一交给原生保存（blob: 走 base64 传输） */
  document.addEventListener("click", function (ev) {
    var el = ev.target;
    while (el && el !== document && !(el.tagName && el.tagName.toUpperCase() === "A")) {
      el = el.parentNode;
    }
    if (!el || !el.tagName || el.tagName.toUpperCase() !== "A") return;
    if (!el.hasAttribute("download")) return;
    var href = el.getAttribute("href") || "";
    var name = el.getAttribute("download") || "file";
    if (!href) return;
    ev.preventDefault();
    ev.stopPropagation();
    var a = android();
    if (!a) return;
    if (href.indexOf("blob:") === 0) {
      fetch(href).then(function (r) { return r.blob(); }).then(function (b) {
        var fr = new FileReader();
        fr.onload = function () {
          var s = String(fr.result || "");
          var b64 = s.substring(s.indexOf(",") + 1);
          window.pywebview.api.save_chat_file(name, b64);
        };
        fr.readAsDataURL(b);
      }).catch(function () {});
    } else {
      try { a.downloadUrl(href, name); } catch (e) {}
    }
  }, true);

  /* ---------- 可选：自定义后端地址（override 已在文件开头读取） ---------- */

  function rewriteUrl(raw) {
    if (!override || !raw) return raw;
    try {
      var u = new URL(raw, location.href);
      var host = u.hostname;
      if (host === "127.0.0.1" || host === "localhost" || host.indexOf("tail3527b6.ts.net") >= 0) {
        var base = new URL(override, location.href);
        return base.origin + u.pathname + u.search;
      }
    } catch (e) {}
    return raw;
  }

  if (override && typeof window.fetch === "function") {
    var realFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
      try {
        if (typeof input === "string") return realFetch(rewriteUrl(input), init);
        if (input && input.url && window.Request) {
          return realFetch(new window.Request(rewriteUrl(input.url), input), init);
        }
      } catch (e) {}
      return realFetch(input, init);
    };
  }

  window.__androidEnsureServer = function () {
    if (!override) return;
    try { window.__CQ_REMOTE_BASE__ = String(override).replace(/\/+$/, ""); } catch (e) {}
    try { BASE = String(override).replace(/\/+$/, ""); } catch (e) {}
    try {
      window.pickBackend = function () {
        try { BASE = String(override).replace(/\/+$/, ""); } catch (e) {}
        return Promise.resolve("custom");
      };
    } catch (e) {}
  };

  function mountServerRow() {
    try {
      var pane = document.getElementById("settingsPane");
      if (!pane || document.getElementById("androidServerRow")) return;
      var row = document.createElement("div");
      row.className = "row";
      row.id = "androidServerRow";
      row.innerHTML = "<label>服务器</label>" +
        '<input id="androidServerInput" type="text" placeholder="留空 = 内置远端（Tailscale）" style="flex:1;min-width:0">' +
        '<button class="btn ghost" id="androidServerSave" type="button">保存</button>' +
        '<button class="btn ghost" id="androidServerReset" type="button">默认</button>';
      pane.insertBefore(row, pane.firstChild);
      var input = row.querySelector("#androidServerInput");
      input.value = override;
      row.querySelector("#androidServerSave").onclick = function () {
        var value = (input.value || "").trim().replace(/\/+$/, "");
        if (value && !/^https?:\/\/[^\s/]+/i.test(value)) { alert("服务器地址需以 http:// 或 https:// 开头"); return; }
        try { localStorage.setItem("androidServer", value); } catch (e) {}
        alert(value ? "服务器已设为：" + value + "\n页面将重新加载" : "已恢复内置远端服务器，页面将重新加载");
        location.reload();
      };
      row.querySelector("#androidServerReset").onclick = function () {
        try { localStorage.removeItem("androidServer"); } catch (e) {}
        location.reload();
      };
    } catch (e) {}
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      window.__androidEnsureServer();
      mountServerRow();
    });
  } else {
    window.__androidEnsureServer();
    mountServerRow();
  }

})();

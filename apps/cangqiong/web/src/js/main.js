/* ============================================================
   启动顺序：所有功能模块加载完毕后再执行 boot()
   （原单文件里 boot() 在最后一个脚本块之前调用，导致部分 monkey-patch 从未生效）
   ============================================================ */
(function () {
  'use strict';
  var started = false;
  function start() {
    if (started) return;
    started = true;
    try { if (typeof window.__CQ_BOOT__ === 'function') window.__CQ_BOOT__(); } catch (e) {
      if (window.console && console.error) console.error('[boot]', e);
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();

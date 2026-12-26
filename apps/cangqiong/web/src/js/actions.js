/* ============================================================
   声明式动作委托（替代内联 onclick / onchange / oninput …）
   - 标记写法：data-action="name" data-arg="值"（可多个 data-* 参数）
   - 冒泡阶段统一分发，不再向 HTML 字符串里拼接可执行代码
   - 事件名映射：click / change / input / dragover / dragleave / drop
   - data-stop="1" 阻止冒泡（卡片内按钮不触发卡片点击）
   ============================================================ */
(function () {
  'use strict';
  var handlers = Object.create(null);
  var ATTR = { click: 'data-action', change: 'data-action-change', input: 'data-action-input', dragover: 'data-action-dragover', dragleave: 'data-action-dragleave', drop: 'data-action-drop' };

  function register(map) {
    for (var k in map) {
      if (Object.prototype.hasOwnProperty.call(map, k) && typeof map[k] === 'function') handlers[k] = map[k];
    }
  }

  function dispatch(ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var type = ev.type;
    var attr = ATTR[type];
    var el = t.closest('[' + attr + ']');
    if (!el) return;
    var name = el.getAttribute(attr);
    var fn = handlers[name];
    if (!fn) return;
    if (el.disabled) return;
    if (el.getAttribute('data-stop') === '1') ev.stopPropagation();
    try { fn.call(el, el, ev); } catch (e) {
      if (window.console && console.error) console.error('[action:' + name + ']', e);
      if (typeof window.toast === 'function') { try { window.toast('操作失败：' + ((e && e.message) || e), 'err'); } catch (_) {} }
    }
  }

  var TYPES = ['click', 'change', 'input', 'dragover', 'dragleave', 'drop'];
  TYPES.forEach(function (type) {
    document.addEventListener(type, function (ev) {
      var t = ev.target;
      if (type === 'dragover' && t && t.closest && t.closest('[data-action-dragover]')) ev.preventDefault();
      dispatch(ev);
    }, type === 'dragover');
  });

  window.CQActions = { register: register, handlers: handlers };

  // 统一提示：默认用右下角 toast，不再弹出阻塞式 alert
  window.cqAlert = function (msg, kind) {
    try { if (typeof window.toast === 'function') { window.toast(String(msg == null ? '' : msg), kind || 'err'); return; } } catch (e) {}
    try { window.alert(String(msg == null ? '' : msg)); } catch (e) {}
  };
})();

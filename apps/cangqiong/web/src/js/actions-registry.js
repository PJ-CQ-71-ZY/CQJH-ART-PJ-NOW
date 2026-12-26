/* ============================================================
   动作注册表：把原来散落在内联 onclick/onchange 中的调用集中到一处
   每个处理器签名：(el, ev) => void
   ============================================================ */
(function () {
  'use strict';
  if (!window.CQActions) return;
  function attr(el, name) { return el.getAttribute('data-' + name); }
  function num(el, name) { var v = Number(attr(el, name)); return isFinite(v) ? v : 0; }

  // ---- 通用 ----
  CQActions.register({
    refreshPage: function () { refreshPage(); },
    logout: function () { logout(); },
    closePay: function () { var el = document.getElementById('payMask'); if (el) el.style.display = 'none'; },
    closeMinVer: function () { var el = document.getElementById('minVerMask'); if (el) el.style.display = 'none'; },
    saveMinVer: function () { saveMinVer(); },
    copyVerContact: function () { copyVerContact(); },
    terminalRender: function () { terminalRender(); },
    fontColorRGB: function () { applyFontColorRGB(); },
    closeRankEdit: function () { closeRankEdit(); },
    rankAddPlugin: function () { rankAddPlugin(); },
    rankDelPlugin: function () { rankDelPlugin(); },
    editRankCaseFromModels: function () { editRankCaseFromModels(); },
    closeModelRank: function () { closeModelRank(); },
    openRankEdit: function () { openRankEdit(); },
    planClose3D: function () { planClose3D(); },
    closeModelPreview: function () { closeModelPreview(); },
    i2iReplicate: function () { i2iReplicate(); },
    clearVideoRef: function () { clearVideoRef(); }
  });

  // ---- 调用日志 / 人员名单 ----
  CQActions.register({
    moveQueue: function (el) { moveQueue(attr(el, 'id'), el.value); },
    stopFromAudit: function (el) { stopFromAudit(attr(el, 'id')); },
    auditBan: function (el) { auditBan(attr(el, 'ip'), attr(el, 'user')); },
    openLimit: function (el) { openLimit(attr(el, 'user')); },
    jumpUser: function (el) { jumpUser(attr(el, 'user')); },
    auditWarn: function (el) { auditWarn(attr(el, 'user')); },
    openAuditImages: function (el) { openAuditImages(attr(el, 'user'), Number(attr(el, 'ts')) || 0); },
    deleteAudit: function (el) { deleteAudit(Number(attr(el, 'ts')) || 0); },
    setPerm: function (el) { setPerm(attr(el, 'user'), el.value); },
    toggleBan: function (el) { toggleBan(attr(el, 'user'), Number(attr(el, 'banned')) || 0); },
    openDetail: function (el) { openDetail(attr(el, 'user')); },
    openUserImages: function (el) { openUserImages(attr(el, 'user')); },
    deleteUser: function (el) { deleteUser(attr(el, 'user')); },
    punishUser: function (el) { punishUser(attr(el, 'user'), attr(el, 'punish')); }
  });

  // ---- 分页 / 搜索 ----
  CQActions.register({
    pageTable: function (el) { pageTable(attr(el, 'key'), num(el, 'delta')); },
    auditSearch: function (el) { paginateTable('auditBody', 'auditSearch', 'auditPager', 'audit', true); },
    usersSearch: function (el) { paginateTable('usersBody', 'usersSearch', 'usersPager', 'users', true); },
    plazaSearch: function (el) { loadPlaza(); }
  });

  // ---- 聊天 / 好友 / 举报 ----
  CQActions.register({
    chatOpen: function (el) { chatOpen(attr(el, 'peer')); },
    chatShowImg: function (el) { chatShowImg(el.getAttribute('src')); },
    chatImgFail: function (el) { chatImgFail(el); },
    chatImgRetry: function (el) { var box = el.closest('.chat-msg'); var img = box && box.querySelector('img'); if (img) img.style.display = 'block'; },
    chatDownload: function (el) { chatDownload(attr(el, 'url'), attr(el, 'name')); },
    friendAdd: function (el) { friendAdd(attr(el, 'name')); },
    friendRespond: function (el) { friendRespond(attr(el, 'id'), attr(el, 'accept') === '1'); }
  });

  // ---- 好图广场 / 审批 / 流量 ----
  CQActions.register({
    openPlazaItem: function (el) { openPlazaItem(Number(attr(el, 'id')) || 0); },
    takedownPlaza: function (el) { takedownPlaza(Number(attr(el, 'id')) || 0); },
    resubmitPlaza: function (el) { resubmitPlaza(Number(attr(el, 'id')) || 0); },
    reviewPlaza: function (el) { reviewPlaza(Number(attr(el, 'id')) || 0, attr(el, 'verdict') || 'approve'); },
    showRejectBox: function (el) { showRejectBox(Number(attr(el, 'id')) || 0); },
    hideRejectBox: function (el) { hideRejectBox(Number(attr(el, 'id')) || 0); },
    confirmReject: function (el) { confirmReject(Number(attr(el, 'id')) || 0); },
    savePin: function (el) { savePin(Number(attr(el, 'id')) || 0); }
  });

  // ---- 落尘计划 ----
  CQActions.register({
    planKeep: function (el) { planKeep(num(el, 'step')); },
    planDelete: function (el) { planDelete(num(el, 'step')); },
    planReport: function (el) { planReport(num(el, 'step')); }
  });

  // ---- 模型质量排行 ----
  CQActions.register({
    openRankModels: function (el) { openRankModels(Number(attr(el, 'id')) || 0); },
    rankEditOpen: function (el) { rankEditOpen(Number(attr(el, 'id')) || 0); },
    rankSetCat: function (el) { rankSetCat(Number(attr(el, 'id')) || 0, attr(el, 'cat')); },
    rankSave: function (el) { rankSave(Number(attr(el, 'id')) || 0); },
    rankCancel: function (el) { rankCancel(Number(attr(el, 'id')) || 0); },
    modelEditOpen: function (el) { modelEditOpen(attr(el, 'id')); },
    modelSetCat: function (el) { modelSetCat(attr(el, 'id'), attr(el, 'cat')); },
    modelSave: function (el) { modelSave(attr(el, 'id')); },
    modelCancel: function (el) { modelCancel(attr(el, 'id')); },
    modelWorkflowPick: function (el) { modelWorkflowPick(attr(el, 'id')); },
    modelWorkflowDrop: function (el, ev) { modelWorkflowDrop(ev, attr(el, 'id')); },
    workflowDrag: function (el, ev) {
      if (!el) return;
      if (ev && ev.type === 'dragover') el.classList.add('over'); else el.classList.remove('over');
    }
  });

  // ---- 视频参考图（旧的 inline 签名是 videoRefDrag(event, true/false)） ----
  CQActions.register({
    videoRefDrag: function (el, ev) {
      if (ev && ev.preventDefault) ev.preventDefault();
      var dz = document.getElementById('videoRefDrop');
      if (dz) dz.classList.toggle('over', !!(ev && ev.type === 'dragover'));
    },
    videoRefDrop: function (el, ev) {
      if (ev && ev.preventDefault) ev.preventDefault();
      var dz = document.getElementById('videoRefDrop');
      if (dz) dz.classList.remove('over');
      var f = ev && ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
      if (f) videoRefOpen(f, null);
    },
    videoRefPick: function (el) { videoRefPick(el); }
  });
})();

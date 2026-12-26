
/* 早期权限映射：供 boot() 在执行阶段调用，避免 permRank is not defined */
window.PERM_RANK_JS = window.PERM_RANK_JS || {"终梦":7,"苍穹":6,"云顶":5,"潮汐":4,"回廊":3,"步青":2,"尘间":1};
window.permRank = window.permRank || function(p){ return window.PERM_RANK_JS[p] || 0; };
function permRank(p){ return window.PERM_RANK_JS[p] || 0; }

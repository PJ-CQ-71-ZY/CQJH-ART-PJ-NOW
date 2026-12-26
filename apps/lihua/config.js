// 给本地模型桥接器/AI 的配置入口：改这里即可。
// 后端地址也可以直接在页面上点「后端」修改，会保存在浏览器本地。
window.LIHUA_CONFIG = {
  defaultBackend: "http://127.0.0.1:7861",
  defaults: {
    width: 1024,
    height: 1024,
    steps: 28,
    cfg: 3.5,
    denoise: 0.55
  }
};

# 苍穹小站 回归测试（tests/）

本目录是仓库自带的回归测试，覆盖无头浏览器渲染、交互行为、桥接接口与插件方法。全部用临时目录与 mock 服务，不读写真实运行数据（`D:\LongJiang` / `APPDATA` 等）。

## 一键运行

```bash
# 仓库根目录（cangqiong-source/）下
python tests/run_all.py              # 全部：构建同步 + 浏览器 + 桥接 + 插件
python tests/run_all.py --skip-web   # 只跑 Python 侧（桥接 / 插件），无需 Node
python tests/run_all.py --only web   # 只跑浏览器测试
python tests/run_all.py --skip-python # 只跑构建校验 + 浏览器测试（不需要 Python 侧用例）
python tests/run_all.py --only build # 只校验构建产物是否最新
```

退出码：0 = 全部通过（允许 SKIP），1 = 有 FAIL。

当前规模：**12 个测试项 / 240 条断言**（构建校验 1、浏览器 118、桥接 50、插件 43、真实桥接 e2e 24 条浏览器侧 + 4 条服务端侧）。各测试的断言明细见 `docs/CLIENT_COMFYUI_PIPELINE.md` 的验证矩阵。

## 依赖

| 测试 | 需要 |
|---|---|
| `tools/release/build_web.py --check`、`tests/bridge/*.py`、`tests/plugin/*.py` | Python 3.9+（仅标准库） |
| `tests/web/*.js` | Node.js 18+、`playwright-core`（或 `playwright`）、Chromium / chrome-headless-shell。缺少依赖时 `run_all.py` 会把浏览器测试标记为 SKIP 并在汇总中说明缺什么 |
| `tests/e2e/test_served_page.py` | 同上（Python 侧仅标准库；真实启动桥接 Handler 并用无头浏览器访问它托管的 `/cangqiong` 页面） |

浏览器定位规则见 `tests/web/harness.js`：
- `PLAYWRIGHT_CORE`：指向 `playwright-core` 模块目录（未设置时尝试 `require('playwright-core')`、`require('playwright')`，再回退到当前用户目录下的 `~/.dsh/profiles/desktop/node_modules/playwright-core`；显式设置了该变量但无效时不会回退，便于验证「缺少依赖 → SKIP」）
- `CHROMIUM_EXE`：指向 `chrome-headless-shell.exe` / `chrome.exe` / chromium（未设置时按当前用户的 Playwright 缓存目录自动探测：`%LOCALAPPDATA%/ms-playwright`、`~/AppData/Local/ms-playwright`、`~/.cache/ms-playwright`，以及系统常见安装路径）
- `PLAYWRIGHT_BROWSERS_PATH`：Playwright 浏览器缓存根目录（可选）
- `CQ_KEEP_SHOTS=1`：运行结束后打印截图目录（默认截图留在系统临时目录的 `cq-web-test-*/shots`）

示例（PowerShell）：

```powershell
$env:PLAYWRIGHT_CORE = "C:\path\to\node_modules\playwright-core"
python tests/run_all.py
```

## 目录

```
tests/
├── run_all.py                     统一入口：构建校验 → 浏览器 → 桥接 → 插件
├── helpers/make_preview.py        把构建产物注入 token/标题/背景/图层/头像，生成离线预览页（仅测试用）
├── web/
│   ├── harness.js                 公共：定位仓库、浏览器、playwright；自动生成预览页
│   ├── test_ui_regression.js      UI 回归：标签/管理菜单/无内联事件/主题/移动端
│   ├── test_behavior.js           行为：后端探测、隐私、提示统一、键盘、reduced-motion、令牌片段
│   ├── test_client_pipeline.js    客户端 ComfyUI 管线（文生图）
│   ├── test_client_pipeline_i2i.js 客户端 ComfyUI 管线（图生图参考图上传）
│   └── test_dual_platform.js      双端适配：Android asset 来源回退/自定义后端、本地成品保存、返回键、390px 窄屏设置
├── e2e/
│   ├── test_served_page.py       真实桥接进程托管 /cangqiong → 无头浏览器加载 → 经页面 api() 调用 /client/status、/client/submit、/client/jobs、pingComfy
│   └── served_page_check.js      上述 e2e 的浏览器侧脚本（由 Python 以环境变量 E2E_BASE/E2E_TOKEN 驱动）
├── bridge/
│   ├── test_client_registry.py    /client/status|submit|result|jobs、鉴权、/cangqiong、/plan3d
│   └── test_client_gen.py         /ui 能力标记、/client/gen 入队、全仓 Python 语法
└── plugin/
    ├── test_bridge_run_workflow.py 插件工作流执行：成功/执行失败/连接失败/空工作流/取消/缺少 prompt_id/view 下载失败/无输出
    ├── test_bridge_queue.py        插件 _bridge_run_gen 队列/取消/工作流分派/纯文本路径
    └── test_bridge_handle_gen.py   _bridge_handle gen 入口：仅工作流命令入队、空命令拒绝、去重、缓存清理
```

## 说明

- 浏览器测试加载的是 **构建产物** `apps/cangqiong/web/cangqiong.html`；改动 `web/src/` 后先运行 `python tools/release/build_web.py`，否则 `build_web --check` 会失败。
- 桥接测试通过重定向 `builtins.open` / `os.makedirs` 把 `D:\LongJiang` 运行目录映射到临时目录，并临时改写模块里的 `STATE` 等常量；不会触碰真实数据。
- 插件测试用 AST 从 `plugins/astrbot_plugin_SDGen/main.py` 提取 `SDGenerator._bridge_run_workflow` 方法源码执行，不需要安装 AstrBot 依赖。
- 截图仅用于人工核查，断言全部基于 DOM / 网络请求 / 返回值。
- `tests/e2e/test_served_page.py` 不生成预览页：它启动真实的 `bridge.Handler`（随机端口），出站网络被桩掉（只允许 127.0.0.1），页面通过 `http://127.0.0.1:<port>/cangqiong` 加载并由页面内的 `api()` 与同一桥接交互。

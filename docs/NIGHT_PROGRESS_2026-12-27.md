# 夜间自主推进记录（2026-12-27 01:10 → 11:00）

> 用户睡前指令：在 2026-12-27 上午 11:00 前自主找有价值的事做，保持 `feature/client-comfyui-pipeline` 分支可构建、回归全绿，每完成一项提交 git。本文件记录这一晚做了什么、怎么验证、还剩什么。

## 醒来先看（30 秒版）

- 当前检出 `feature/client-comfyui-pipeline`，工作区干净，最新提交见 `git log -1`；`main` 也已修掉同一个桥接阻塞 bug（`4044296`）。
- 全量回归：`python tests/run_all.py` → **11 项 / 230 条断言全过**（构建校验 + 浏览器 4 项 + 桥接 2 项 + 插件 3 项 + 真实桥接 e2e 1 项）；依赖按当前用户目录自动探测，也可用 `PLAYWRIGHT_CORE` / `CHROMIUM_EXE` 指定。
- 你最初要求的四件事都已完成：① 生图底层改为客户端可用的 ComfyUI（浏览器构造工作流直连本地 ComfyUI；可切「经服务端 ComfyUI」走 `/client/gen`）；② 服务端只保留有限模块（登记快照/成品、状态、可选转发）；③ 客户端配置只保存在浏览器 localStorage；④ 回归测试全部迁入 `tests/` 并文档化。
- 额外修复的实质问题：桥接 `_req_ip` 外网查询阻塞请求线程（同步 main）、设置页能力提示只在保存后刷新、客户端模式图生图缺参考图静默退化成文生图、服务端执行模式停堆走错目标、`cfg=0` 被吞、工作流数值边界（NaN/负种子/steps<1）、插件仅工作流命令被拒、插件错误详情丢失、非图片 `/view` 被落盘、`/client/gen` 缺工作流大小上限、`run_all --skip-python` 误跳过浏览器测试。
- 未在真实 AstrBot + 真实 ComfyUI 上端到端跑过（限制见第四节）；所有验证基于 mock ComfyUI / 桩网络 / 真实桥接 Handler + 无头浏览器，并在打包解压到全新目录后复验通过。
- 最完整的细节：`docs/CLIENT_COMFYUI_PIPELINE.md`（用法、接口、配置、模板、验证矩阵、限制）。

## 一、这一晚解决的问题（按发现顺序）

### 1. 桥接请求线程被公网 IP 查询阻塞（根因 bug，已同步到 main）
- 现象：`/client/status` 等接口间歇性超时（6 次里 2–3 次，每次挂 5–25 秒）。
- 根因：`services/tf_bridge/bridge.py` 的 `_req_ip()` 对本机直连（127.0.0.1）会同步调用 `_server_public_ip()`，后者依次请求 `api.ipify.org`、`ipv4.icanhazip.com`、`ip-api.com`（各 8 秒超时、还先走代理）。外网不可达/代理挂起时，每个本机请求都会在请求线程里阻塞数十秒。
- 修复：`_req_ip()` 只返回回环地址或已缓存的公网 IP，绝不做网络 IO；新增 `_server_public_ip_async()` 由后台守护线程在已缓存过一次后异步刷新（`/health`、`/client/status` 触发，不阻塞请求）。
- 验证：连续 6 次登记测试全过；桩掉外网后 `/health` 延迟 1–4 ms、`/client/status` 2 ms。
- 提交：`4044296`（main，feature 分支已变基到其上）。

### 2. 客户端 ComfyUI 管线功能补全
- 图生图：参考图经浏览器压缩为 data URL → `POST /upload/image`（multipart）→ 工作流追加 `LoadImage` + `ImageScale(lanczos)` + `VAEEncode`，`KSampler.latent_image` 指向编码结果，`denoise` 取界面滑条（默认 0.55）。
- 界面宽高优先：客户端模式用「宽 × 高」输入框的值构造 `EmptyLatentImage`/`ImageScale`，缺省回落本地管线配置。
- 本地画廊：成品除预览外，以本地 data URL 追加缩略图（`data-client-src` 标记），点击切回预览。
- 可配置等待超时：`timeoutSec`（默认 300 秒，设置页「等待超时(秒)」），超时提示「等待 ComfyUI 超时（N 秒）」并恢复生成按钮。
- 应急停堆：客户端模式下 `emergencyStop()` 改为调用本地 ComfyUI `POST /interrupt` + `POST /queue {clear:true}`，不调用服务端 `/stop`。
- 纯本地模式：取消勾选「成品回传服务端登记」后，不调用 `/client/result` 也不调用 `/client/submit`，生成数据不离开本机。
- 自定义工作流模板：`workflowTemplate`（localStorage，可在设置页文本框粘贴编辑）支持占位符 `__PROMPT__/__NEGATIVE__/__SEED__/__STEPS__/__CFG__/__WIDTH__/__HEIGHT__/__MODEL__/__DENOISE__/__IMAGE__`；整串为占位符时按数字类型替换，子串出现按字符串拼接；非法 JSON 在设置页保存时被拒绝，存储层非法模板回退内置工作流。
- 错误提示：连接失败提示检查 ComfyUI 是否启动、地址与 `--enable-cors-header "*"`；ComfyUI 校验失败（`prompt_outputs_failed_validation`）显示为「工作流校验失败：…（请检查 Checkpoint 名称或节点参数）」。
- 状态展示：顶栏在客户端模式显示「本地 ComfyUI」徽标（点击进设置），服务端模式隐藏；等待期间轮询 `/queue` 显示「排队中（前面还有 N 个任务）」/「本地 ComfyUI 执行中」；设置页读取 `/ui.client_pipeline` 显示服务端能力提示。

### 3. 插件 `_bridge_run_workflow` 加固
- `_bridge_handle` 的 gen 分支允许「只带 workflow、没有 text」的命令入队执行（此前 `if not text` 会直接拒绝，客户端仅工作流的命令永远到不了执行器）。
- `_bridge_run_workflow`：优先读配置 `comfy_url`，缺省回落 `webui_api` 或 `http://127.0.0.1:8188`；处理 `status_str=error`（回执 gen_error 并带详情）、空工作流、连接失败、用户取消（发 `/interrupt` 后回执「已取消（用户停止）」）；用 `finally` 统一清理 `_running_cmd`，取消路径同时丢弃 `_stop_ids`。
- 用 AST 提取方法源码 + mock ComfyUI 做了单元级验证（12 条断言）。

### 4. 服务端接口加固
- `/client/jobs?limit=&offset=` 分页并返回 `total`；`/client/status` 的 `client_jobs` 改为已登记总数（`latest` 仍为最近 5 条）。
- 登记保留上限：`client_jobs.jsonl` 只保留最近 200 条，`client_results/` 只保留最近 100 个成品（按 mtime）；清理全程持同一把 `_lock`（读-改-写），8 线程 × 60 次并发追加压测 0 错误、200 条唯一 id。
- `/client/gen` 与 `/gen` 共用生成限流桶（`RATE_GEN` 每 60 秒 10 次、`RATE_GEN_HOUR` 每小时 120 次；本机回环豁免）与全站队列上限（`MAX_PENDING_GEN=5`，满时 429 `queue_full`）。
- 静态 GET（`/client/result/<file>`、`/cangqiong`）不再做按用户流量记账（原 `_net_add` 会解析令牌/写状态文件）。

### 5. 测试全部迁入仓库 `tests/`（可移植）

> 注：02:31 之后又完成了多轮加固（`/client/result` 图片魔数校验与 sandbox CSP、`/client/submit` 快照 512 KB 上限与数值钳制、客户端配置清洗、ComfyUI 请求不跟随重定向、纯本地模式网络隔离测试、插件更多错误路径、`.gitignore` 与取消跟踪 pyc、工作流数值健壮性（非法种子随机化 / steps<1 回落 / cfg=0 保留）、设置页「执行位置」切换（直连本地 / 经服务端 ComfyUI `/client/gen`）等），均已在 `git log` 中，测试矩阵见下。
- 入口 `tests/run_all.py`：构建校验 → 浏览器（web）→ 桥接（bridge）→ 插件（plugin）→ 端到端（e2e），汇总 PASS/FAIL/SKIP 并设退出码；`--only web|bridge|plugin|e2e|build`、`--skip-web`、`-v`。
- 浏览器依赖探测：缺 `playwright-core` 或 Chromium 时标记 SKIP 并说明缺什么（`PLAYWRIGHT_CORE`、`CHROMIUM_EXE` 可指定；未设置时回退已知本机路径）。
- 新增 `tests/e2e/test_served_page.py`：启动真实桥接 `Handler`（随机端口、临时目录、桩掉出站网络），无头浏览器加载它托管的 `/cangqiong` 页面并验证：页面 200 且注入令牌、页面在托管源启动、6 主标签 + 7 管理项、管线模块与 69 个动作加载、页面 `api()` 调通 `/client/status`/`/client/submit`/`/client/jobs`、`pingComfy` 无本地 ComfyUI 时优雅失败、无页面错误；后续又扩展为真实点击设置页、成品图往返与服务端侧独立校验（见下方测试矩阵）。

## 二、当前测试矩阵（`python tests/run_all.py`）

| 测试 | 断言数 | 内容 |
|---|---|---|
| `tools/release/build_web.py --check` | 1 | 构建产物与源码同步 |
| `tests/web/test_ui_regression.js` | 18 | 标签/管理菜单/无内联事件/主题/移动端 |
| `tests/web/test_behavior.js` | 11 | 后端探测、无第三方 IP、toast、键盘、reduced-motion、零 `!important`、令牌片段 |
| `tests/web/test_client_pipeline.js` | 72 | 设置分区、配置仅存 localStorage、连接测试、模型列表、`/prompt`、节点、界面宽高、画廊、未调 `/gen`、快照/成品登记、预览、日志、应急停堆、模板（占位符/回退/设置页校验）、排队进度、服务端能力提示、配置清洗、重定向加固、纯本地模式网络隔离、校验/连接错误、超时、徽标、图生图标签未选参考图时提示且不退化文生图、执行位置切换（clientExec 选择、服务端执行模式 POST /client/gen 入队且不直连本地 ComfyUI、服务端模式下带参考图生成提示且零网络请求）、服务端执行模式下应急停堆走服务端 /stop 而不中断本地 ComfyUI、顶栏徽标随执行位置切换文案、本地 ComfyUI 执行失败与 /view 取图失败路径、设置页保存 cfg=0 保留、整页重载后设置与徽标恢复、服务端执行模式队列满错误提示与重试恢复、服务端执行模式 /out 轮询 gen_done 展示成品、模板 i2i 占位符 __IMAGE__/__DENOISE__、lihua 主题下管线控件仍存在、storage 事件跨标签页同步徽标 | 72 |
| `tests/web/test_client_pipeline_i2i.js` | 7 | 参考图上传（multipart）、图生图工作流、快照、预览、上传失败路径（不发 `/prompt`、不登记快照、按钮恢复） |
| `tests/bridge/test_client_registry.py` | 28 | `/client/status|submit|result|jobs`、鉴权、`/cangqiong`、`/plan3d`、保留上限与分页、成品图片校验与响应头、`/client/submit` 快照大小与数值钳制 |
| `tests/bridge/test_client_gen.py` | 22 | `/ui` 能力、`/client/gen` 入队/校验/鉴权、限流桶、队列上限与恢复 |
| `tests/plugin/test_bridge_run_workflow.py` | 23 | 成功、执行失败、连接失败、空工作流、取消、`/prompt` 返回 error（回执带 ComfyUI 错误消息与详情）、响应缺少 prompt_id、`/view` 下载失败、`/view` 返回非图片内容（拒绝落盘并回执错误）、无输出图片、状态清理 |
| `tests/plugin/test_bridge_queue.py` | 9 | 插件 `_bridge_run_gen`：工作流命令直接分派、队列排队顺序、等待中取消、队首取消、纯文本路径 `gen_done` 与状态清理、生成异常 |
| `tests/plugin/test_bridge_handle_gen.py` | 11 | 插件 `_bridge_handle` gen 入口：仅工作流无文本命令入队并透传、空命令拒绝、纯文本路径、重复 cmd_id 去重、提示词缓存清理 |
| `tests/e2e/test_served_page.py` | 28 | 真实桥接托管页面 + 浏览器经页面 api() 调通客户端接口；点击「开始」关闭开场遮罩；设置页分区/模板输入/真实 `/ui` 能力提示/保存模式更新徽标与 localStorage/非法模板拒绝/切回服务端隐藏徽标；成品图经页面 `api()` 上传→取回字节一致且带 nosniff+sandbox CSP；非图片载荷被真实桥接拒绝；服务端侧独立校验快照落盘 / PNG 魔数落盘 / 被拒文件未落盘；服务端执行模式经真实桥接 `/client/gen` 入队（缺工作流被拒），服务端侧确认 `bot_cmd.jsonl` 仅含 1 条 `source: client_comfyui` 命令、真实设置页执行位置下拉切换与徽标联动 | 28 |
| **合计** | **230** | **11 项全过（2026-12-27 07:08 最后一次全量）** |

## 三、怎么复核

```powershell
cd G:\codings\zy\cangqiong-source
git branch --show-current                 # feature/client-comfyui-pipeline
git log --oneline -25
python tools/release/build_web.py --check
# 测试依赖按当前用户目录自动探测（~/.dsh/.../playwright-core、%LOCALAPPDATA%/ms-playwright）；需要显式指定时：
$env:PLAYWRIGHT_CORE = "<你的 node_modules\playwright-core 路径>"
$env:CHROMIUM_EXE = "<你的 chrome-headless-shell.exe 路径>"   # 可选
python tests/run_all.py                    # 全部 11 项 / 230 条断言
python tests/run_all.py --skip-web         # 只跑 Python 侧（构建 + 桥接 + 插件 + e2e）
python tests/run_all.py --only web         # 只跑浏览器测试
```

## 3.1 可移植性实测（2026-12-27 06:45 复验，针对 226 条断言的代码树）

- 用 `python tools/release/source_export.py --out ../_work/portable-check5.zip` 打包（132 文件，约 20.75 MB），解压到工作区外的一个全新目录（非 git 仓库、路径完全不同）。
- 在该目录直接运行 `python tests/run_all.py`（带 `PLAYWRIGHT_CORE`）：**TOTAL 11 PASS 11 FAIL 0 SKIP 0**，当时全部 **226 条断言**通过（之后又新增 storage 事件徽标同步 2 条与 `/out` 回执交付 2 条测试，当前为 **230 条**，见测试矩阵）——证明测试与构建产物不依赖原仓库路径或 git 历史。
- 不带 `PLAYWRIGHT_CORE` 时：`tests/run_all.py --skip-web` 的 7 项（构建校验 + 桥接 + 插件 + 端到端）全部通过；浏览器测试组在缺少依赖时标记 SKIP。
- 测试的 Playwright/Chromium 探测已去硬编码：按当前用户目录（`~/.dsh/...`、`%LOCALAPPDATA%/ms-playwright` 等）自动推导，`tests/` 下无用户名或机器路径硬编码。

## 四、已知限制（未在真实环境端到端验证）

- 未在真实 AstrBot + 真实 ComfyUI 上跑过完整链路：桥接/插件/前端均以 mock ComfyUI 或桩网络验证；真实 ComfyUI 需要 `--enable-cors-header "*"` 或走反向代理。 本机核查（2026-12-27 06:59）：没有 `C:\ComfyUI` 安装目录，`127.0.0.1:8188` 无服务在听（仅有 `G:\sd-cpp` 模型目录，非 ComfyUI），因此真实 ComfyUI 端到端无法在本机执行；待真实环境就绪后按 `docs/CLIENT_COMFYUI_PIPELINE.md` 第 2、4 节验证即可。
- 客户端管线只接管文生图 / 图生图；视频、音乐仍走原服务端流程。
- 服务端登记保留上限是固定常量（200 条 / 100 个），暂未做成配置项。
- `services/tf_bridge/web/cangqiong.html` 旧副本仍在盘上（桥接已不再读取，保留无害）。

## 五、最终复核清单（2026-12-27 07:09）

- [x] `feature/client-comfyui-pipeline` 工作区干净、全部改动已提交（`git log --oneline | wc -l` 查总数、`git log -1` 查最新；含变基后的 `4044296` 基础修复）
- [x] `main` 分支 `python tools/release/build_web.py --check` 同步、Python 语法通过
- [x] 功能分支 `python tests/run_all.py`：**11 项全过 / 230 条断言 / 0 失败 / 0 跳过**（2026-12-27 07:08 全量）
- [x] 打包导出（132 文件）解压到工作区外全新目录后可独立运行测试（完整含浏览器 11 项全过，见 3.1；06:45 实测时为 226 条，之后新增 storage 事件徽标同步 2 条与 `/out` 回执交付 2 条测试，当前 230 条）
- [x] 文档同步：`docs/CLIENT_COMFYUI_PIPELINE.md`、`docs/NIGHT_PROGRESS_2026-12-27.md`、`tests/README.md`、`README_SOURCE.md`、`source_manifest.txt`
- [x] 仓库卫生：`.gitignore` 已添加，误跟踪的 `__pycache__/*.pyc` 已从索引移除；测试目录无硬编码用户名/机器路径；敏感信息模式复查 0 命中
- [x] 未在真实 AstrBot + 真实 ComfyUI 上端到端验证（见上节限制）；所有验证基于 mock ComfyUI / 桩网络 / 真实桥接 Handler + 无头浏览器

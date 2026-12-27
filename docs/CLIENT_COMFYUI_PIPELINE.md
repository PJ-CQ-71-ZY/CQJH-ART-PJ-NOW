# 客户端 ComfyUI 生图管线（feature/client-comfyui-pipeline）

> 分支：`feature/client-comfyui-pipeline`（从修复后的 `main` 拉出）
> 目标：把生图算力下沉到**客户端本地 ComfyUI**；**服务端只保留有限职责**（登记工作流快照、接收回传成品、状态查询），不再承担推理。
> 客户端配置只保存在浏览器 `localStorage`，不随账号同步到服务端。

## 1. 角色与边界

| 角色 | 位置 | 职责 |
|---|---|---|
| 客户端前端 | `apps/cangqiong/web/src/features/client-pipeline.js`（构建进 `web/cangqiong.html`） | 构造 ComfyUI API 工作流；按客户端本地配置（地址 / Checkpoint / 采样器 / 步数 / CFG）直接调用本地 ComfyUI；取回成品；可选回传服务端登记 |
| 本地 ComfyUI | 客户端机器（默认 `http://127.0.0.1:8188`） | 真正执行工作流、出图（`/prompt`、`/history/{id}`、`/view`、`/system_stats`、`/object_info/CheckpointLoaderSimple`、`/upload/image`） |
| 桥接服务 | `services/tf_bridge/bridge.py` | 只做有限模块：`/client/status` 状态、`/client/submit` 登记工作流快照、`/client/result` 接收成品图、`/client/jobs` 列表、`/client/gen` 客户端工作流转发、`/ui` 暴露 `client_pipeline: true` 能力标记；**不加载模型、不执行推理** |
| AstrBot 插件 | `plugins/astrbot_plugin_SDGen/main.py` | 当桥接队列中出现带 `workflow` 的 `gen` 命令（`source: client_comfyui`）时，由 `_bridge_run_workflow` 把该工作流原样转发给服务端 ComfyUI 执行并回执 `gen_done`；不经过 LLM 提示词翻译 |

两种使用方式（二选一）：

1. **直连本地 ComfyUI（默认）**：客户端浏览器直接访问自己机器上的 ComfyUI（需在 ComfyUI 启动参数里允许跨域，见第 4 节），完成后把成品与工作流快照回传桥接服务登记。服务端完全不参与推理。
2. **经服务端 ComfyUI 执行（可选）**：客户端只构造工作流，POST 到桥接 `/client/gen`，由桥接入队、插件转发给服务端 ComfyUI；服务端仅作为执行器。

## 2. 使用步骤（客户端）

1. 打开工作台（桌面端 `cangqiong.html` 或网页端 `/cangqiong`）→「设置」→ 新增的「生图管线」分区。
2. 「管线」选择 **客户端 ComfyUI（本机）**。
   - 「执行位置」默认 **直连本地 ComfyUI**；也可选 **经服务端 ComfyUI 执行（/client/gen，插件转发）**：浏览器只构造工作流并 POST 到桥接 `/client/gen`，不访问本地 ComfyUI，工作流由服务端插件转发给服务端 ComfyUI，成品经原有 `/out` 轮询返回。
3. 填写：
   - **ComfyUI 地址**：默认 `http://127.0.0.1:8188`；
   - **Checkpoint**：本地模型文件名（如 `dream.safetensors`），可点「读取模型列表」自动从本地 ComfyUI 的 `/object_info/CheckpointLoaderSimple` 拉取；
   - **采样器 / 步数 / CFG**：默认 `euler / 20 / 7`；
   - **成品回传服务端登记**：勾选后会把成品图与工作流快照上传到桥接服务登记（服务端只保存不推理）；**取消勾选即纯本地模式**——成品只在本地显示，不调用 `/client/result`，也不调用 `/client/submit` 登记快照，生成数据不离开本机。 浏览器仍会维持原有的后台 `/out` 轮询（页面在线状态），但生成结果与工作流快照不会发往服务端。
4. 可选：设置「等待超时(秒)」（默认 300，大图/慢卡可调大）；点「保存管线配置（仅本机）」（写入 `localStorage["cangqiong.clientPipeline.v1"]`），可点「测试 ComfyUI 连接」验证。
5. 回到「文生图」，写提示词，点「生成图像」：此时不再调用服务端 `/gen`，而是把工作流提交到本地 ComfyUI；预览区显示本地成品，日志出现「客户端管线 / 本地 ComfyUI」记录。 生成过程中点「应急停堆」会调用本地 ComfyUI 的 `POST /interrupt` 与 `POST /queue {clear:true}`，不会调用服务端 `/stop`；超过等待超时会提示「等待 ComfyUI 超时（N 秒）」并恢复生成按钮。 启用客户端管线时顶栏会显示「本地 ComfyUI」徽标（点击进入管线设置），切回服务端模式后徽标隐藏。 「应急停堆」按执行位置分流：直连本地模式中断本地 ComfyUI（`/interrupt` + `/queue clear`），服务端执行模式调用服务端 `/stop`。 生成失败的日志/提示/进度文案也按执行位置显示「本地 ComfyUI」或「服务端 ComfyUI」。 顶栏徽标也随执行位置显示为「本地 ComfyUI」或「服务端 ComfyUI」。 设置页还会读取 `/ui` 的 `client_pipeline` 字段显示服务端能力提示（旧版桥接不声明该字段时仍可使用纯本地模式）。

未启用客户端管线（管线保持「服务端（原逻辑）」）时，行为与改造前完全一致。

## 3. 工作流格式

`buildWorkflow()` 生成标准 ComfyUI API 格式（节点编号 → `{class_type, inputs}`）；数值参数做了健壮性处理：种子留空/非数值/负数时随机生成非负整数，`steps < 1` 或非数值回落 20，`cfg` 非数值回落 7 但显式的 `cfg = 0` 会保留（不强行改默认值），`denoise` 非数值时文生图取 1、图生图取 0.55。

```
4 CheckpointLoaderSimple(ckpt_name)
5 EmptyLatentImage(width,height,batch_size=1)
6 CLIPTextEncode(正向提示词)
7 CLIPTextEncode(反向提示词)
3 KSampler(seed,steps,cfg,sampler_name,scheduler,denoise,model,positive,negative,latent_image)
8 VAEDecode(samples,vae)
9 SaveImage(filename_prefix="cangqiong_client")
```

图生图时先调用本地 ComfyUI 的 `POST /upload/image`（上传期间进度条显示「上传参考图到本地 ComfyUI…」；上传失败会在日志与进度条提示错误并恢复生成按钮，不会提交工作流或登记快照）（multipart 字段 `image`，`overwrite=true`）上传参考图，再追加 `10 LoadImage` + `12 ImageScale`（lanczos，缩放到目标宽高）+ `11 VAEEncode`，并让 `KSampler.latent_image` 指向 `["11",0]`、`denoise` 取界面滑条值（0.05–1.0）。参考图由浏览器端压缩后的 data URL 解码上传，文件名形如 `cangqiong_ref_<时间戳>.png`。

界面「宽 × 高」输入框的值优先用于工作流的 `EmptyLatentImage` 与 `ImageScale`（步数、CFG、采样器、Checkpoint 使用本地管线配置）；成品除在预览区显示外，还会以本地 data URL 形式追加到下方画廊缩略图（带 `data-client-src` 标记，点击可切回预览）。

## 3.1 自定义工作流模板（可选）

如果内置的最小工作流不满足需求（例如想用 LoRA、精修、其他采样节点），可在本地 `localStorage["cangqiong.clientPipeline.v1"]` 中额外写入 `workflowTemplate`：一段 ComfyUI API 格式的 JSON 字符串（节点编号 → `{class_type, inputs}`）。启用模板后，`buildWorkflow()` 不再生成默认图，而是把模板中的占位符替换为本次生成的参数：

| 占位符 | 替换为 | 类型 |
|---|---|---|
| `__PROMPT__` / `__NEGATIVE__` | 正向 / 反向提示词 | 字符串（可出现在子串中，如 `"masterpiece, __PROMPT__"`） |
| `__SEED__` / `__STEPS__` / `__CFG__` / `__WIDTH__` / `__HEIGHT__` / `__DENOISE__` | 种子、步数、CFG、宽、高、重绘幅度 | 数字（值整个等于占位符时按数字替换） |
| `__MODEL__` | Checkpoint 文件名 | 字符串 |
| `__IMAGE__` | 上传后的参考图文件名 | 字符串 |

模板可在「设置 → 生图管线 → 工作流模板」文本框中直接粘贴编辑：保存时会校验 JSON，非法内容会被拒绝并提示；留空则使用内置最小工作流。存储层面，模板非法（不是合法 JSON 或不是对象）时 `buildWorkflow()` 也会自动回退到内置工作流。模板只保存在本机浏览器，不随账号同步。

示例（最小可运行模板）：

```json
{
  "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "__MODEL__"}},
  "5": {"class_type": "EmptyLatentImage", "inputs": {"width": "__WIDTH__", "height": "__HEIGHT__", "batch_size": 1}},
  "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "__PROMPT__", "clip": ["4", 1]}},
  "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "__NEGATIVE__", "clip": ["4", 1]}},
  "3": {"class_type": "KSampler", "inputs": {"seed": "__SEED__", "steps": "__STEPS__", "cfg": "__CFG__", "sampler_name": "euler", "scheduler": "normal", "denoise": "__DENOISE__", "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
  "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
  "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "my_style", "images": ["8", 0]}}
}
```

## 4. 本地 ComfyUI 的 CORS

浏览器直连本地 ComfyUI 需要其允许跨域。启动 ComfyUI 时加参数：

```bat
python main.py --enable-cors-header "*"
```

（或把 `*` 换成你实际访问网页的源，例如 `http://127.0.0.1:1211`。）

## 5. 服务端接口（桥接）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/client/status` | `{ok, server_side_inference:false, client_jobs, latest}` |
| GET | `/client/jobs?limit=&offset=` | 已登记的工作流快照列表，返回 `{ok,total,jobs}`；`limit` 1–200（默认 200），`offset` 从最新往前跳过条数，默认 0 |
| POST | `/client/submit` | 登记客户端已完成的生成：`{kind,prompt,negative,workflow,width,height,steps,cfg,seed,model,comfy_url,client}`；`workflow` 必填，返回 `{ok,id,status:"client_done"}`；工作流快照序列化后上限 512 KB（超出返回 413 `workflow_too_large`）；`width/height` 钳制到 16–16384、`steps` 1–200、`cfg` 0–100（显式 0 会保留）、`seed` 0–2^63 取整，非数值/bool/NaN 记为 null |
| POST | `/client/result` | 上传客户端成品图：`{job_id,image:"data:image/png;base64,..."}`，返回 `{ok,file}`；仅接受 PNG/JPEG/WebP/GIF 的真实图片字节（魔数校验，否则 400 `not_an_image`），非法 base64 返回 400 `bad_image`，超过 25 MB 返回 413 `too_large`；存储于 `state/client_results/` |
| GET | `/client/result/<file>` | 下载已登记的客户端成品图（需鉴权；按魔数返回 `image/png|jpeg|webp|gif`，并带 `X-Content-Type-Options: nosniff` 与 `Content-Security-Policy: default-src 'none'; sandbox`） |
| POST | `/client/gen` | （可选执行模式）把客户端构造的工作流入队，交给插件转发给服务端 ComfyUI；与 `/gen` 共用鉴权、生成限流桶（每用户 60 秒 10 次 / 1 小时 120 次，本机回环豁免）与队列上限（全站最多 5 个待生成）；`workflow` 序列化后上限 512 KB（超出返回 413 `workflow_too_large`，不入队） |
| GET | `/ui` | 响应新增 `"client_pipeline": true`，前端据此显示能力 |

所有接口沿用桥接原有 `X-Bot-Token` 鉴权与限流；`/client/result/<file>` 做了 `basename` 防目录穿越。

## 6. 客户端配置字段（localStorage）

```json
{
  "mode": "client",
  "comfyUrl": "http://127.0.0.1:8188",
  "model": "dream.safetensors",
  "sampler": "euler", "scheduler": "normal", "steps": 20, "cfg": 7,
  "width": 768, "height": 1024,
  "uploadResult": true,
  "timeoutSec": 300,
  "clientExec": "local"
}
```

配置键：`cangqiong.clientPipeline.v1`。仅保存在当前浏览器；不写入服务端 `bot_ui.json`，不随 `/prefs` 同步。 读取/保存时会做清洗：`mode` 仅 `server|client`；`comfyUrl` 必须是 `http(s)://` 否则回退默认；`steps` 1–200、`cfg` 0–100（显式 0 会保留）、`width/height` 64–8192、`timeoutSec` 10–3600，非数值回落默认值；`uploadResult` 归一为布尔；`clientExec` 仅 `local|server`（默认 `local`）。

## 7. 验证（全部在仓库 `tests/` 内，可移植）

统一入口：`python tests/run_all.py`（浏览器部分需 Node.js + playwright-core + Chromium，见 `tests/README.md`）。

| 测试 | 覆盖 | 断言数 |
|---|---|---|
| `tests/web/test_client_pipeline.js` | 管线设置分区、配置仅存 localStorage、连接测试、模型列表、`/prompt` 提交、工作流节点、界面宽高生效、本地画廊缩略图、服务端 /gen 未被调用、工作流快照登记、成品回传登记、预览显示、日志、应急停堆中断本地 ComfyUI、纯本地模式（不上传成品/不登记快照）、顶栏「本地 ComfyUI」模式徽标显隐、自定义工作流模板（占位符类型化替换、非法模板回退）、设置界面模板输入框（非法 JSON 拒绝、合法保存、清空回退）、排队进度（`/queue` 显示前面排队人数与执行中）、设置页服务端能力提示（读取 `/ui.client_pipeline`）、本地配置清洗（数值钳制、URL 协议校验、类型归一）、重定向加固（`redirect: error`，302 不被跟随）、纯本地模式网络隔离（服务端零 submit/result 调用）、工作流数值健壮性（非法/负种子随机化、steps<1 或非数值回落 20、cfg=0 保留）、图生图标签未选参考图时提示且不退化文生图、执行位置切换（设置页 `clientExec` 选择、服务端执行模式 POST `/client/gen` 入队且不直连本地 ComfyUI、服务端模式下带参考图生成给出明确提示且零网络请求、服务端模式下应急停堆走服务端 `/stop` 而不中断本地 ComfyUI、顶栏徽标随执行位置切换「本地 ComfyUI」/「服务端 ComfyUI」）、校验错误与连接失败提示、超时错误路径、本地 ComfyUI 执行失败（/history 报 error）与 /view 取图失败两条错误路径（提示错误、恢复按钮、不上传不登记）、设置页保存 cfg=0 保留与空值回落 7、整页重载后客户端模式/执行位置/模型/步数/CFG/超时与顶栏徽标从 localStorage 恢复、服务端执行模式队列满错误（提示「服务端 ComfyUI 失败：队列已满」、不回落本地 /prompt、不登记、重试恢复并记录 cmd_id）、服务端执行模式 /out 轮询收到 gen_done 后展示成品图与完成日志、自定义模板在 i2i 下 `__IMAGE__`（字符串）与 `__DENOISE__`（数字）占位符正确替换、切换 lihua 主题后管线设置分区与控件仍在、storage 事件（另一标签页改配置）后顶栏徽标无需刷新即同步更新 | 72 |
| `tests/web/test_client_pipeline_i2i.js` | 参考图载入、multipart 上传到 `/upload/image`、图生图工作流（LoadImage+ImageScale+VAEEncode+denoise）、快照登记、预览；上传失败路径（错误提示、按钮恢复、不发 `/prompt`、不登记快照） | 7 |
| `tests/web/test_ui_regression.js` | 主标签与 7 个管理页切换、管理下拉菜单、无内联事件、恶意用户名按文本渲染、动作注册表、主题切换、移动端无横向溢出 | 18 |
| `tests/web/test_behavior.js` | 后端探测不粘滞（两方向）、无第三方 IP 请求、cqAlert 走 toast、键盘方向键切标签、reduced-motion、零 `!important`、令牌从 URL 片段读取 | 11 |
| `tests/bridge/test_client_registry.py` | `/client/status`、`/client/submit`、`/client/result`（上传/下载/空图拒绝/目录穿越拦截）、`/client/jobs`（含 limit/offset/total 分页）、鉴权、`/cangqiong` 统一构建、`/plan3d`、登记保留上限（任务 200 条 / 成品 100 个）、工作流快照边界（>512 KB 返回 413、数值字段区间钳制、bool/NaN 丢弃）、成品图片校验（拒绝非图片字节与非法 base64、按魔数嗅探 Content-Type、下载需鉴权、`nosniff` + sandbox CSP）、`/client/jobs` 查询参数健壮性（非数字 limit/offset 回退默认、超大 limit 钳制、offset 越界返回空列表） | 28 |
| `tests/bridge/test_client_gen.py` | 全仓 Python 语法、`/ui` 能力标记、`/client/gen` 入队与命令内容、缺工作流拒绝、鉴权、`/client/status`、`/client/gen` 与 `/gen` 共用生成限流桶（本机回环豁免）、队列上限（满 5 个返回 429 `queue_full`、完成后恢复）、`/client/gen` 超大工作流 413 `workflow_too_large` 且不入队；`/stop`（服务端执行模式停堆）转发 ComfyUI `/interrupt` + `/queue clear`、入队 `kind=stop` 命令供插件取消服务端队列/运行中任务、匿名用户 403；`/out` 向轮询页面交付插件写入的 `gen_done` 回执（含图片，按客户端独立偏移） | 22 |
| `tests/plugin/test_bridge_run_workflow.py` | 插件工作流执行：提交、轮询、取图落盘、回执；`/prompt` 返回 error 时回执携带 ComfyUI 错误消息与详情、响应无 prompt_id、ComfyUI 执行失败、连接失败、空工作流、用户取消、/view 下载失败、/view 返回非图片内容（拒绝落盘并回执错误）、无输出图片、状态清理、多张输出图片（顺序保留、各自字节正确落盘） | 23 |
| `tests/plugin/test_bridge_queue.py` | 插件 `_bridge_run_gen`：工作流命令直接分派（不走文本生成）、队列排队顺序、等待中取消、队首取消、纯文本路径 `gen_done` 与状态清理、生成异常 `gen_error` | 9 |
| `tests/plugin/test_bridge_handle_gen.py` | 插件 `_bridge_handle` gen 入口：仅工作流无文本命令正常入队并透传 workflow、空命令与空 dict 工作流拒绝 `empty_text`、纯文本命令 `wf=None`、重复 cmd_id 去重、入队前清空 `bridge:tf` 提示词缓存；`stop` 命令清空排队并对每个排队项回执取消、把运行中命令加入 `_stop_ids`、空闲时无副作用 | 11 |
| `tools/release/build_web.py --check` | 构建产物与源码同步 | 1 |
| `tests/e2e/test_served_page.py` | 真实桥接进程托管 `/cangqiong`：页面 200 且注入令牌、页面在托管源启动、6 主标签 + 7 管理项、管线模块与动作注册表加载、页面 `api()` 调通 `/client/status` `/client/submit` `/client/jobs`、`pingComfy` 无本地 ComfyUI 时优雅失败、点击「开始」关闭开场遮罩、设置页分区与模板输入、真实 `/ui` 能力提示、保存客户端模式更新徽标与 localStorage、非法模板被拒、切回服务端模式隐藏徽标、成品图上传/取回字节一致且响应头加固、非图片载荷被拒、无页面错误；服务端执行模式经真实桥接 `/client/gen` 入队（缺工作流被拒）；服务端侧独立校验（`client_jobs.jsonl` 仅含浏览器提交的 1 条快照、回传 PNG 以魔数落盘、被拒的非图片未落盘、`bot_cmd.jsonl` 仅含浏览器入队的 1 条 `source: client_comfyui` 工作流命令）、真实设置页执行位置下拉（选项 local/server、保存 server 后 localStorage 与徽标变服务端、切回 local 恢复） | 28 |

合计 12 个测试项 / 240 条断言，当前全部通过（`python tests/run_all.py`）。新增的双端适配用例在 `tests/web/test_dual_platform.js`（10 条）。

## 8. 已知限制 / 后续

- 直连模式要求本地 ComfyUI 开启 CORS；否则请用「经服务端 ComfyUI 执行」模式，或给本地 ComfyUI 加反向代理。 浏览器端对本地 ComfyUI 的请求使用 `redirect: 'error'`、`credentials: 'omit'`，不会跟随重定向（避免配置被指向恶意地址时被 302 带到其他目标）。
- 客户端工作流使用标准节点（CheckpointLoaderSimple / CLIPTextEncode / KSampler / VAEDecode / SaveImage / LoadImage / ImageScale / VAEEncode）；如果本地 ComfyUI 缺少对应节点或模型，由 ComfyUI 的校验错误返回给前端提示。
- 插件 `_bridge_run_workflow` 已用 mock ComfyUI 做过单元级验证（成功、执行失败、连接失败、空工作流、用户取消、`/prompt` 返回 error、响应缺少 prompt_id、/view 下载失败、/view 返回非图片内容、无输出图片十条路径，见 `tests/plugin/test_bridge_run_workflow.py`）；`_bridge_run_gen` 的队列/取消/工作流分派路径见 `tests/plugin/test_bridge_queue.py`，但尚未在真实 AstrBot 实例上端到端跑过；它读取配置项 `comfy_url`，缺省回落到 `webui_api` 或 `http://127.0.0.1:8188`。
- 服务端登记的工作流快照与成品图保存在 `state/client_jobs.jsonl` 与 `state/client_results/`：写入时自动只保留最近 200 条任务登记与最近 100 个成品图（按修改时间），超出部分会被清理；`/client/jobs?limit=&offset=` 可分页查询。
- 客户端管线目前只接管文生图 / 图生图；视频、音乐仍走原服务端流程。
- 客户端管线的「执行位置」可在设置页选择：`local`（默认，直连本地 ComfyUI）或 `server`（经桥接 `/client/gen` 入队，由插件转发给服务端 ComfyUI 执行；浏览器不直连 ComfyUI，成品由既有 `/out` 轮询返回）。服务端执行模式下自定义模板同样可用，但服务端 ComfyUI 必须安装对应节点与模型；服务端执行模式下图生图（参考图上传）暂未支持：在「图生图」标签带参考图生成时会明确提示切回直连本地模式或改用文生图，不会把参考图上传到本地 ComfyUI。

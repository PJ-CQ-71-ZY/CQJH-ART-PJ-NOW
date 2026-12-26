# 客户端 ComfyUI 生图管线（feature/client-comfyui-pipeline）

> 分支：`feature/client-comfyui-pipeline`（从修复后的 `main` 拉出）
> 目标：把生图算力下沉到**客户端本地 ComfyUI**；**服务端只保留有限职责**（登记工作流快照、接收回传成品、状态查询），不再承担推理。
> 客户端配置只保存在浏览器 `localStorage`，不随账号同步到服务端。

## 1. 角色与边界

| 角色 | 位置 | 职责 |
|---|---|---|
| 客户端前端 | `apps/cangqiong/web/src/features/client-pipeline.js`（构建进 `web/cangqiong.html`） | 构造 ComfyUI API 工作流；按客户端本地配置（地址 / Checkpoint / 采样器 / 步数 / CFG）直接调用本地 ComfyUI；取回成品；可选回传服务端登记 |
| 本地 ComfyUI | 客户端机器（默认 `http://127.0.0.1:8188`） | 真正执行工作流、出图（`/prompt`、`/history/{id}`、`/view`、`/system_stats`、`/object_info/CheckpointLoaderSimple`） |
| 桥接服务 | `services/tf_bridge/bridge.py` | 只做有限模块：`/client/status` 状态、`/client/submit` 登记工作流快照、`/client/result` 接收成品图、`/client/jobs` 列表、`/client/gen` 客户端工作流转发、`/ui` 暴露 `client_pipeline: true` 能力标记；**不加载模型、不执行推理** |
| AstrBot 插件 | `plugins/astrbot_plugin_SDGen/main.py` | 当桥接队列中出现带 `workflow` 的 `gen` 命令（`source: client_comfyui`）时，由 `_bridge_run_workflow` 把该工作流原样转发给服务端 ComfyUI 执行并回执 `gen_done`；不经过 LLM 提示词翻译 |

两种使用方式（二选一）：

1. **直连本地 ComfyUI（默认）**：客户端浏览器直接访问自己机器上的 ComfyUI（需在 ComfyUI 启动参数里允许跨域，见第 4 节），完成后把成品与工作流快照回传桥接服务登记。服务端完全不参与推理。
2. **经服务端 ComfyUI 执行（可选）**：客户端只构造工作流，POST 到桥接 `/client/gen`，由桥接入队、插件转发给服务端 ComfyUI；服务端仅作为执行器。

## 2. 使用步骤（客户端）

1. 打开工作台（桌面端 `cangqiong.html` 或网页端 `/cangqiong`）→「设置」→ 新增的「生图管线」分区。
2. 「管线」选择 **客户端 ComfyUI（本机）**。
3. 填写：
   - **ComfyUI 地址**：默认 `http://127.0.0.1:8188`；
   - **Checkpoint**：本地模型文件名（如 `dream.safetensors`），可点「读取模型列表」自动从本地 ComfyUI 的 `/object_info/CheckpointLoaderSimple` 拉取；
   - **采样器 / 步数 / CFG**：默认 `euler / 20 / 7`；
   - **成品回传服务端登记**：勾选后会把成品图与工作流快照上传到桥接服务登记（服务端只保存不推理），不勾选则只在本地显示。
4. 点「保存管线配置（仅本机）」（写入 `localStorage["cangqiong.clientPipeline.v1"]`），可点「测试 ComfyUI 连接」验证。
5. 回到「文生图」，写提示词，点「生成图像」：此时不再调用服务端 `/gen`，而是把工作流提交到本地 ComfyUI；预览区显示本地成品，日志出现「客户端管线 / 本地 ComfyUI」记录。

未启用客户端管线（管线保持「服务端（原逻辑）」）时，行为与改造前完全一致。

## 3. 工作流格式

`buildWorkflow()` 生成标准 ComfyUI API 格式（节点编号 → `{class_type, inputs}`）：

```
4 CheckpointLoaderSimple(ckpt_name)
5 EmptyLatentImage(width,height,batch_size=1)
6 CLIPTextEncode(正向提示词)
7 CLIPTextEncode(反向提示词)
3 KSampler(seed,steps,cfg,sampler_name,scheduler,denoise,model,positive,negative,latent_image)
8 VAEDecode(samples,vae)
9 SaveImage(filename_prefix="cangqiong_client")
```

图生图时追加 `10 LoadImage` + `11 VAEEncode`，并让 `KSampler.latent_image` 指向 `["11",0]`、`denoise` 取界面滑条值。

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
| GET | `/client/jobs` | 已登记的工作流快照列表（最多 200 条） |
| POST | `/client/submit` | 登记客户端已完成的生成：`{kind,prompt,negative,workflow,width,height,steps,cfg,seed,model,comfy_url,client}`；`workflow` 必填，返回 `{ok,id,status:"client_done"}` |
| POST | `/client/result` | 上传客户端成品图：`{job_id,image:"data:image/png;base64,..."}`，返回 `{ok,file}`；存储于 `state/client_results/` |
| GET | `/client/result/<file>` | 下载已登记的客户端成品图 |
| POST | `/client/gen` | （可选执行模式）把客户端构造的工作流入队，交给插件转发给服务端 ComfyUI |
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
  "uploadResult": true
}
```

配置键：`cangqiong.clientPipeline.v1`。仅保存在当前浏览器；不写入服务端 `bot_ui.json`，不随 `/prefs` 同步。

## 7. 验证

- 浏览器端到端（mock 本地 ComfyUI 与桥接）：`_work/render_clientpipe.js` 覆盖连接测试、模型列表、`/prompt` 提交、`/history` 轮询、`/view` 取图、成品回传登记、工作流快照登记、预览显示。
- 桥接接口集成：`_work/test_bridge_client.py`、`_work/test_bridge_client2.py` 覆盖 `/client/status`、`/client/submit`、`/client/result`、`/client/gen`、鉴权、目录穿越拦截与统一页面托管。
- 原有回归：`_work/render2.js`（18 项）、`_work/render3.js`（11 项）在分支上仍全部通过。

## 8. 已知限制 / 后续

- 直连模式要求本地 ComfyUI 开启 CORS；否则请用「经服务端 ComfyUI 执行」模式，或给本地 ComfyUI 加反向代理。
- 图生图在客户端管线中会构造 `LoadImage` 节点，但参考图上传到本地 ComfyUI 的 `/upload/image` 尚未接入（目前文生图路径完整可用）。
- 插件 `_bridge_run_workflow` 使用配置项 `webui_api` 作为 ComfyUI 地址（缺省 `http://127.0.0.1:8188`），未在真实 AstrBot 实例上端到端验证。
- 服务端登记的工作流快照与成品图会持续占用 `state/client_jobs.jsonl` 与 `state/client_results/`，需要定期清理策略。

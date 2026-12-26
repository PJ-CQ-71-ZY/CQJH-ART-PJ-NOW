# 给 AI / 本地机器人看：梨花后端对接说明

梨花是一个**纯静态前端**，没有登录、账号、广场、聊天、管理员、支付、数据库等任何功能。它只做两件事：

- 文生图：`POST /txt2img`
- 图生图：`POST /img2img`

前端在 `index.html`（样式和逻辑都在里面，单文件），默认去找 **`http://127.0.0.1:7861`** 的后端。用户也可以在页面右上角「后端」里改地址（保存在浏览器 localStorage）。`config.js` 可以改默认端口和默认宽高/步数/CFG/重绘强度。

> 当前 ZIP 里没有模型权重，也没有任何真实推理代码。`backend_template.py` 只是返回占位 SVG 的参考实现/测试桩；请替换 `generate()` 或在别的语言里实现同样的 HTTP 接口。

---

## 1. 必须实现的接口（最小集）

所有请求发到 `API_BASE`（默认 `http://127.0.0.1:7861`），全部是 JSON（图生图的参考图是 data URL 字符串）。

### GET `/health`

返回 200 JSON 即可，例如：

```json
{"ok": true, "service": "my-local-model"}
```

### GET `/models`（可选但推荐）

```json
{"models": [{"id": "my-model", "label": "我的本地模型"}]}
```

也可以直接返回字符串数组 `["my-model", ...]`。`id` 会作为下面的 `model` 字段发给后端；选「默认模型」时前端发 `model: null`。

### POST `/txt2img`

请求：

```json
{
  "model": "my-model",
  "prompt": "masterpiece, 1girl, ...",
  "negative": "lowres, blurry",
  "width": 1024,
  "height": 1024,
  "steps": 28,
  "cfg": 3.5,
  "seed": 123456
}
```

`seed` 为 `null` 表示让后端随机。  
响应可以直接返回图片（同步）：

```json
{"images": ["/outputs/xxx.png"], "seed": 123456}
```

或者返回任务 id（异步，推荐）：

```json
{"task_id": "abc123"}
```

### POST `/img2img`

请求在 `/txt2img` 的字段基础上增加：

```json
{
  "image": "data:image/jpeg;base64,/9j/4AAQ...",
  "denoise": 0.55
}
```

`image` 是参考图的 data URL（可能是 PNG/JPEG/WebP）；`denoise` 是重绘强度 `0.05~1.0`。响应格式与 `/txt2img` 相同。

### GET `/tasks/{task_id}`

如果 POST 返回了 `task_id`，前端每 0.85 秒左右轮询一次：

```json
{
  "status": "running",
  "progress": 42,
  "message": "sampling 12/28",
  "images": [],
  "seed": 123456
}
```

- `status`: `queued` / `running` / `done` / `error`（也兼容 `completed`/`failed`）
- `progress`: 0–100，可选
- 完成后：`{"status":"done","progress":100,"images":["..."],"seed":123456}`
- 出错：`{"status":"error","error":"具体错误"}` 或 `message`

图片元素可以是：

1. 后端同源相对路径：`"/outputs/a.png"`（前端会拼成 `API_BASE + "/outputs/a.png"`）
2. 完整 URL：`"http://127.0.0.1:7861/..."`（或 https）
3. data URL：`"data:image/png;base64,..."`

支持多张：`images: ["/outputs/1.png", "/outputs/2.png"]`。

---

## 2. CORS（非常重要）

前端很多用户会直接双击 `index.html`，这时页面是 `file://`，浏览器发出的 `Origin` 可能是 `null`。后端请对所有响应加：

```
Access-Control-Allow-Origin: *
Access-Control-Allow-Headers: Content-Type
Access-Control-Allow-Methods: GET,POST,OPTIONS
```

并对 `OPTIONS` 请求返回 204。不要要求任何 token / cookie / 登录。

---

## 3. 接入本地模型的最小改法

### 方案 A：A1111 / Forge（`http://127.0.0.1:7860`）

- `/txt2img` 收到后转：

```python
requests.post("http://127.0.0.1:7860/sdapi/v1/txt2img", json={
    "prompt": payload["prompt"],
    "negative_prompt": payload["negative"],
    "width": payload["width"], "height": payload["height"],
    "steps": payload["steps"], "cfg_scale": payload["cfg"],
    "seed": payload.get("seed") or -1,  # A1111 的 -1 是随机
    "sampler_name": "Euler a",          # 按本地模型喜好改
})
```

返回里的 `images` 是**不带前缀的 base64**；转成 `data:image/png;base64,...` 返回给梨花即可。

- `/img2img` 转 `/sdapi/v1/img2img`：把 `image` 去掉 `data:image/...;base64,` 后放进 `init_images: [base64]`，`denoise` 传 `denoising_strength`，其余同上。A1111 是同步的，直接返回 `{"images": [...], "seed": ...}` 即可，不用实现任务轮询。

### 方案 B：ComfyUI（`http://127.0.0.1:8188`）

1. 把你的 workflow 导出为 **API prompt JSON**（ComfyUI 的 Save (API Format) 或 `/prompt` 接受的字典格式）。
2. `/txt2img`：把 `prompt` / `negative` 写进正向/负向 `CLIPTextEncode`（或你工作流里的 text/prompt 节点）；`seed` 写进 KSampler；`width`/`height` 写进 `EmptyLatentImage`/`EmptySD3LatentImage` 等。POST `/prompt`，拿 `prompt_id` 当 `task_id` 返回。
3. `/img2img`：先 `POST /upload/image`（multipart，字段名 `image`，把 data URL 解成二进制）得到 `/input` 里的文件名，替换工作流 `LoadImage.inputs.image`，其他同上。
4. `/tasks/{id}`：轮询 `GET /history/{prompt_id}`；完成后从 `outputs[*].images[*]` 取 `filename` / `subfolder` / `type`，拼成 `API_BASE + "/view?filename=...&subfolder=...&type=output"` 返回。注意 `/view` 允许匿名 GET（或只监听本机）并加 CORS 头即可，浏览器 `<img>` 加载不强制 CORS 但下载/同源更稳。

> 也可以不转发，直接让后端按上面的极简 HTTP 协议调用任何本地推理框架（Diffusers、ComfyUI、A1111、SD.Next、自己写的模型服务都行）。关键是**不要改梨花前端的请求/响应字段名**。

---

## 4. 验证

ZIP 里的 `backend_template.py` 可以直接运行测试界面（只返回占位 SVG）：

```bash
python backend_template.py
# 打开 index.html，右上角应显示「后端已连接」
```

接口自测（PowerShell）：

```powershell
Invoke-RestMethod http://127.0.0.1:7861/health
Invoke-RestMethod http://127.0.0.1:7861/models
$body = @{prompt="test, 1girl"; negative="lowres"; width=1024; height=1024; steps=28; cfg=3.5; seed=$null} | ConvertTo-Json
Invoke-RestMethod -Method Post -ContentType 'application/json' -Body $body http://127.0.0.1:7861/txt2img
```

接真正模型之前，请确认：

- [ ] `http://127.0.0.1:7861/health`、`/models` 正常，CORS 头存在
- [ ] 文生图能返回图片
- [ ] 图生图能正确解析 `image` data URL 与 `denoise`
- [ ] 不添加登录、不引入外部 CDN 依赖、不改掉「文生图 / 图生图」两个入口

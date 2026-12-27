# 双端适配与发布说明（V6.3.20，2026-12-27）

本文件记录把 `feature/client-comfyui-pipeline` 合入 `main` 后，对 **Windows 桌面端（pywebview）** 与 **Android 端（Kotlin WebView 外壳）** 做的适配、打包方式与校验结果。

## 1. 本次双端适配改了什么

### 1.1 公共前端（apps/cangqiong/web/src，构建产物 apps/cangqiong/web/cangqiong.html）

| 改动 | 说明 |
| --- | --- |
| `core/app.js` 的 `resolveRemoteBase()` | 原来 `http/https` 页面一律用 `location.origin` 作远端；Android WebView 用 `https://appassets.androidplatform.net/assets/web/cangqiong.html` 加载页面时，origin 是 asset 域而不是后端，会把 API 打到 asset 域。现在遇到 `appassets.androidplatform.net` 回退到内置远端 `https://longjiang.cqjh-art-lj.top`；若存在 `window.__CQ_REMOTE_BASE__`（Android 桥在自定义服务器时提前注入）则优先使用。桌面端 `file://`、网页端同源访问的行为不变。 |
| `features/client-pipeline.js` 预览区 `#meta` | 本地 ComfyUI 直连成品原来只显示「文件名 · 本地 ComfyUI」和缩略图，没有保存入口。现在 meta 里附带「保存到本机」按钮（`.client-save-btn`）；从图库缩略图重新点开时由 `ensureLocalSaveBtn()` 补上按钮。 |
| `core/app.js` 新增 `saveLocalImage(src, name)` | 接收 data URL / blob URL：原生环境（桌面 `pywebview.api.save_chat_file` / Android `window.pywebview.api.save_chat_file`）把 PNG 字节交给原生保存；纯网页端走 `<a download>` 兜底。文件名清洗并保证图片扩展名。**纯本地模式（uploadResult=false）下成品不经过服务端**，这是保存本地成品的唯一入口。 |

### 1.2 Windows 桌面端（apps/cangqiong）

- `app.py` **无需改动**：`REMOTE_BASE` 在 `file://` 下仍回退主站；令牌仍通过 URL 片段 `#token=…` 传入，不写进临时 HTML（已实测临时页面不含令牌）。
- `苍穹小站--绘忆.spec` 重写：`datas` 加入 `VERSION`；`bridge_token.txt` 改为**仅当构建机上存在时**才打包（仓库不提交令牌）；显式 `hiddenimports` 覆盖 `webview.platforms.edgechromium / winforms`、`clr_loader`、`pythonnet`；图标用绝对路径。
- 构建：Python 3.11 + PyInstaller 6.22.3 + pywebview 6.2.1（本机 pip 安装），输出 onedir。产物里 `_internal/webview/lib`（含 WebView2Loader 三个架构）、`clr_loader/ffi/dlls`、`pythonnet/runtime`、`webview/js` 均已收集，`_internal/VERSION` = 6.3.20。

### 1.3 Android 端（apps/cangqiong-android，从原 `G:\Downloads\zy\cangqiong-android` 复制入仓）

| 改动 | 说明 |
| --- | --- |
| `app/build.gradle.kts` | `versionCode 3→4`，`versionName 5.0.2→6.3.20`。 |
| `tools/sync_web_assets.py` 重写 | 默认源改为仓库 `apps/cangqiong/web`；新增替换 `__CONTACT_AVATAR__`；令牌来源：`--token-file` > 环境变量 `CQJH_BRIDGE_TOKEN` > 仓库内 `bridge_token.txt` > 空字符串（不提交令牌）。 |
| 同步 6.3.20 前端 | `assets/web/cangqiong.html` 由新构建产物同步（已替换全部占位符，注入 `mobile.css` + `bridge.js`，viewport 加 `viewport-fit=cover`）；图层 l1–l4、压缩后的 l5.webp、256px 头像、背景图同步更新。 |
| `assets/web/bridge.js` | ① 文件开头先读取 `localStorage.androidServer` 并写入 `window.__CQ_REMOTE_BASE__`（在 app.js 之前执行），自定义服务器因此直接成为 `REMOTE_BASE`；② `__androidEnsureServer` 同步更新该变量并保留 `pickBackend` 覆盖；③ `__androidBack` 优先关闭新前端动态弹层：模型 3D 预览 `#modelPreviewOverlay.show`、管理菜单 `#navMore.open`，并补充 `#reportMask`、`#wfParseMask`；④ 保存服务器地址时校验必须以 `http://` 或 `https://` 开头。 |
| `assets/web/mobile.css` | 追加 6.3.20 新控件的窄屏规则：管线徽标 `.pipe-badge`、设置页「生图管线」分区（下拉/文本/数字/多行模板 `max-width:100%`、`min-width:0`、按钮换行加高）、预览区 meta 的「保存到本机」按钮换行与触控高度。 |
| `MainActivity.kt` | `saveChatFile` 兼容 data URL 前缀、按扩展名/字节嗅探 MIME（本地成品 `cangqiong_comfy_*.png` 进 `Pictures/苍穹小站`），失败时返回 `{ok:false,error}`；`downloadToAlbum` 支持 `data:` URL 的 MIME 回填。 |
| `build-apk.ps1` | 改为纯 ASCII 文本（原文件 UTF-8 中文注释在 Windows PowerShell 5.1 下被按 ANSI 解析导致语法错误），并写明 `-Toolchain`/`-Task` 用法。 |

## 2. 构建与产物（本机 2026-12-27 实测）

工作区 `G:\codings\zy\dist\`：

| 产物 | 大小 | 说明 |
| --- | --- | --- |
| `苍穹小站-绘忆-V6.3.20-win-x64-一键包.zip` | 23,718,991 字节 | 便携一键包：解压后含 `苍穹小站--绘忆/`（exe + `_internal` + `启动苍穹小站.cmd` + `运行说明.txt`），共 127 个文件条目 |
| `苍穹小站-绘忆-V6.3.20-win-x64-安装包.exe` | 22,363,924 字节 | Inno Setup 6.7.3 安装程序：默认安装到 `%LOCALAPPDATA%\Programs\苍穹小站-绘忆`，开始菜单 + 可选桌面快捷方式 + 卸载器；`PrivilegesRequired=lowest`（无需管理员）；界面消息为简体中文 |
| `苍穹小站-绘忆-V6.3.20-android-release.apk` | 4,262,767 字节 | Android release 包：`versionCode=4`、`versionName=6.3.20`、minSdk 24 / targetSdk 35、内嵌 6.3.20 前端与移动适配 |
| `SHA256SUMS.txt` | 202 字节 | 上述三个产物的 SHA-256 |

复现命令：

```bash
# 1) 前端
python tools/release/build_web.py
# 2) 桌面端（构建机上放好 bridge_token.txt 后）
cd apps/cangqiong && python -m PyInstaller --noconfirm --clean 苍穹小站--绘忆.spec
# 3) 一键包 / 安装包见 tools/release/README 或本文第 4 节说明
# 4) Android
cd apps/cangqiong-android
python tools/sync_web_assets.py --token-file <bridge_token.txt>   # 自用构建可内置令牌；缺省为空
powershell -ExecutionPolicy Bypass -File .\build-apk.ps1 -Toolchain G:\Downloads\zy\tools -Task assembleRelease
```

## 3. 校验结果

### 3.1 回归测试

`python tests/run_all.py`（带 `PLAYWRIGHT_CORE`）→ **12 项 / 240 条断言全部通过**：

- 原有 11 项 / 230 条（构建 1、UI 18、行为 11、客户端管线 72、图生图 7、桥接 gen 22、桥接 registry 28、插件 workflow 23、插件 queue 9、插件 handle 11、e2e 24+4）全部保持通过；
- 新增 `tests/web/test_dual_platform.js` 10 条：Android asset 来源识别与远端回退、API 不打向 asset 域、bridge 注入、本地成品保存按钮出现、点击后 `save_chat_file` 收到 `.png` 文件名与 PNG base64、`androidServer` → `__CQ_REMOTE_BASE__` → `REMOTE_BASE`、返回键先关管理菜单、390px 窄屏管线设置控件全部在视口内（`paneRight=365 ≤ 390`，`scrollWidth=390`）。

### 3.2 桌面端实测

- PyInstaller 构建成功（耗时约 37 秒），产物 125 个文件、约 41 MB；`_internal/VERSION`=6.3.20；`_internal/bridge_token.txt` 存在（仅最终自用包，不入库）。
- 把产物复制到普通目录 `D:\Apps\苍穹小站-绘忆-test-6320` 启动：`startup.log` 记录 `=== 启动 V6.3.20 ===`、`webview2=True`、`html loaded … (1008278 chars)`、`page written … (4183757 bytes)`；`ui_click.log` 记录 `authGo fallback bound`、`bootcheck: authGo ok onclick=true`，无 JSERR/异常；窗口标题「苍穹小站 · 绘忆」、Responding=True。
- 临时页面 `%TEMP%\cangqiong_app.html` 中不含令牌（令牌仅在窗口 URL 片段）。
- 安装包静默安装到 `D:\Apps\cq-install-test` 退出码 0（Inno 日志 `Installation process succeeded`），安装后的 exe 启动同样 `启动 V6.3.20 / webview2=True / html loaded / page written`，窗口 Responding=True；卸载器 `/VERYSILENT` 退出码 0。

### 3.3 Android 实测

- `assembleRelease` 构建成功；`aapt dump badging`：`package: name='com.cangqiong.huiyi' versionCode='4' versionName='6.3.20' compileSdkVersion='35'`、`sdkVersion:'24'`、`targetSdkVersion:'35'`。
- APK 内 `assets/web/`：`cangqiong.html` 1,028,005 字节（V6.3.20、含 mobile.css/bridge.js/saveLocalImage/resolveRemoteBase）、`bridge.js` 10,381、`mobile.css` 6,653、bg.jpg、miku_intro.jpg、contact_avatar.png（256px）、layers/l1–l4.png、l5.webp 117,318 字节。
- APK 内 `__TOKEN__` 写为空字符串（未内置任何令牌；自用构建可用 `--token-file` 或 `CQJH_BRIDGE_TOKEN` 重新同步后再打包）。
- **未做真机/模拟器运行**：本机无 Android 设备与模拟器，Android 端验证到「编译通过 + aapt 版本/资源校验 + 无头浏览器模拟 WebView 来源与 bridge.js 的 10 条回归」。

## 4. 已知限制与注意

1. **Android 签名**：沿用原工程的 `keystore/debug.keystore`（`localDebug` 签名配置），与旧版 V5.0.2 APK 不是同一证书，不能覆盖安装旧版，需要先卸载旧版；仅适合自用分发，上架请换正式签名。
2. **Android 令牌**：仓库不保存令牌，默认 APK 的 `__TOKEN__` 为空；如果后端配置了 `BRIDGE_TOKEN`，需要在构建自用 APK 时传入 `--token-file` 或设置 `CQJH_BRIDGE_TOKEN`，或在前端通过登录/设置流程使用（详见 `bridge.py` 的 `_check_token`：未配置 token 时放行）。
3. **Windows 安装包为自签名/未签名**：Inno Setup 产物未做 Authenticode 签名，SmartScreen 可能提示未知发布者。
4. **本地 ComfyUI**：Android 端「直连本地 ComfyUI」只在手机能访问到该地址时有效（例如局域网 `http://192.168.x.x:8188` 且 ComfyUI 开启 CORS）；默认 `127.0.0.1:8188` 在手机上指向手机自身。服务端执行模式（`/client/gen`）不受此限。
5. **真实环境**：本机无真实 ComfyUI / AstrBot / Android 设备，230→240 条回归全部在 mock 与无头浏览器环境；桌面端启动只验证到窗口加载与日志，未做人工点击全流程。
6. **远端仓库**：`main` 与 `feature/client-comfyui-pipeline` 均已推送到 `https://github.com/PJ-CQ-71-ZY/CQJH-ART-PJ-NOW`（最新提交 `96de609`，含本次双端适配）；远端原 V5.0.9 历史备份在分支 `backup/v5.0.9-main`，原 Releases（V5.0.8/V5.0.9）保留不动。本次发布见 `V6.3.20` Release（https://github.com/PJ-CQ-71-ZY/CQJH-ART-PJ-NOW/releases/tag/V6.3.20；资产为 ASCII 文件名：`cqjh-huiyi-V6.3.20-win-x64-setup.exe`、`cqjh-huiyi-V6.3.20-win-x64-portable.zip`、`cqjh-huiyi-V6.3.20-android-release.apk`、`SHA256SUMS.txt`，与工作区 `dist/` 内文件字节一致）。

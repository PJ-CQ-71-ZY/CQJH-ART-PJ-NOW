# 苍穹小站 · 绘忆 — Android 版（基于 V5.0.2）

把 Windows 桌面版「苍穹小站--绘忆」（Python + pywebview，V5.0.2）移植成可安装的安卓应用。
手机端功能与桌面版一一对应：文生图、图生图、视频、音乐、设置、好图广场、聊天
（含好友 / 群圈 / 举报）、审批大厅、流量大厅、调用日志、人员名单。

---

## 一、方案：原生外壳 + 内嵌 V5 前端 + 原生桥

V5.0.2 的前端 `cangqiong.html` 已经涨到 66 万字符、10 个页签、几十处原生交互，
而桌面版本身就是「WebView + Python 桥」的架构（pywebview）。
因此安卓版沿用同一架构，只是把 Python 桥换成 Kotlin 桥：

```
桌面版： pywebview(WebView2)  +  Python  桥（save_image / pick_cover / …）
安卓版： Android WebView     +  Kotlin  桥（同样的 7 个接口）
```

这样做的好处：

- 界面、交互、接口协议 100% 与桌面版一致，不会出现「安卓版少功能」；
- 只需要维护一套前端，桌面版更新后同步一次资源即可重新打包；
- 原生能力（相册保存、相册选图、返回键、后台暂停、常亮）由 Kotlin 补齐。

---

## 二、目录结构

```
cangqiong-android/
├─ app/src/main/assets/web/            # 从桌面版同步过来的前端
│  ├─ cangqiong.html                  # V5.0.2 主页面（占位符已替换）
│  ├─ mobile.css                      # 手机端适配样式（新增）
│  ├─ bridge.js                       # pywebview → Android 桥（新增）
│  ├─ bg.jpg / miku_intro.jpg
│  ├─ contact_avatar.png
│  └─ layers/l1…l5                     # 开场分层图
├─ app/src/main/java/com/cangqiong/huiyi/
│  ├─ MainActivity.kt                 # WebView 外壳、桥、返回键、文件选择、大图预览
│  ├─ MediaSaver.kt                   # 保存到相册 / 下载目录（MediaStore）
│  └─ Prefs.kt                        # 标题、自定义封面/背景持久化
├─ tools/sync_web_assets.py           # 从桌面版重新同步前端资源
├─ build-apk.ps1                      # 一键构建
├─ keystore/debug.keystore            # 签名（可换成你自己的正式签名）
└─ dist/                              # 构建产物副本
```

---

## 三、桌面桥 → 安卓实现对照

| 桌面 pywebview.api | 安卓实现 | 说明 |
|---|---|---|
| `save_image(file)` | `MediaSaver` | 下载 `/image/<file>` 后写入 `Pictures/苍穹小站`，Android 10+ 不需要存储权限 |
| `save_chat_file(name, b64)` | `MediaSaver.saveBytes` | 聊天里的图片/文件写入 `Download/苍穹小站` |
| `get_settings()` | `Prefs.title` | 返回本机保存的标题 |
| `set_title(t)` | `Prefs.title` | 保存标题，下次启动自动应用 |
| `pick_cover()` | 系统相册选择器 | 返回 `{ok, data}`（data URL），并保存到应用私有目录 |
| `pick_bg()` | 系统相册选择器 | 同上，用于工作台底层背景 |
| `debug_log(msg)` | Logcat `Cangqiong` | 调试用 |

除桥之外，外壳还补了：

- **文件选择**：`<input type=file>`（图生图参考图、广场上传、头像）走系统相册；
- **下载拦截**：`<a download>` 链接（视频 / 音频 / 聊天文件）交给原生保存，blob 链接走 base64；
- **大图预览**：`window.open` 被接管为原生全屏图片弹窗（可长按/点保存）；
- **返回键**：先关弹层 → 再回「文生图」→ 最后退出；
- **JS 弹窗**：`alert / confirm / prompt` 用原生对话框；
- **常亮**：生成长任务时屏幕不熄；
- **后台暂停**：切到后台暂停 WebView 的轮询，省电。

---

## 四、手机端适配（mobile.css）

只做「窄屏修正」，不改桌面布局：

- 顶栏 10 个页签放不下 → 品牌一行、页签一行横向滑动；
- 左侧「类别 / 模型」滑轨在单列布局下高度为 0 → 给固定高度 + 内部滚动；
- 内容页高度改为自适应，交给整页滚动；
- 广场卡片、流量表格、聊天窗口、设置项在窄屏下的列数与换行；
- 弹窗最大宽度限制为 94vw，避免超出屏幕；
- 表格横向滚动；
- 触控友好：按钮加大、去掉点击高亮、禁用双击缩放；
- 输入框字号 15px，聚焦不跳动；
- 支持刘海屏安全区（viewport-fit=cover + safe-area）。

---

## 五、构建

环境要求：JDK 17、Android SDK（platform 35 + build-tools 35.0.0）、Gradle 8.11.1。
本机工具链已准备好，直接运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\build-apk.ps1
```

产物：`app/build/outputs/apk/debug/app-debug.apk`（约 4.4 MB，已用 `keystore/debug.keystore` 签名）。

如果要出正式包：把 `app/build.gradle.kts` 里的 `signingConfigs` 换成你自己的 keystore，
然后执行 `-Task assembleRelease`。

---

## 六、安装与首次使用

1. 把 APK 传到手机安装（允许「未知来源」）。
2. 网络：桌面版默认连舟叶的 Tailscale 远端 `https://desktop-ndrsn54.tail3527b6.ts.net`。
   - 手机装 Tailscale 并登录同一账号即可直接使用；
   - 不装 Tailscale 的话，进 App「设置 → 服务器」填局域网地址，例如 `http://192.168.1.10:1211`，保存后页面自动重载。
3. 打开 App → 点「开始创作」→ 登录 / 注册。
4. 生成完成后点「保存到相册」，图片进 `Pictures/苍穹小站`，视频进 `Movies/苍穹小站`，
   聊天文件进 `Download/苍穹小站`。

---

## 七、桌面版更新后如何同步

```powershell
python tools/sync_web_assets.py "G:\path\to\苍穹小站--绘忆-V5\_internal\web"
powershell -ExecutionPolicy Bypass -File .\build-apk.ps1
```

脚本会自动：替换 `__BG__ / __MIKU__ / __L1__~__L5__ / __TITLE__ / __TOKEN__`、
注入 `mobile.css` 与 `bridge.js`、压缩开场分层图和头像。

---

## 八、已知限制

- **CORS**：页面来源是 `https://appassets.androidplatform.net`，后端需要允许跨域
  （桌面版用的是随机 localhost 端口，同样依赖后端 CORS）。若后端限制来源，需要放行该域或改为 `*`。
- **未做真机实测**：本机没有连接安卓设备/模拟器，只验证到「编译通过 + APK 签名 + 桥接口单测」。
  首次运行若遇到问题，可以用 Chrome 打开 `chrome://inspect` 调试 WebView。
- **WebView 版本**：建议 Android 10+（Chrome 内核 90+）；Android 7/8 也能装，
  但 `color-mix()` 等新 CSS 特性不生效，文字颜色会退回默认色。
- **横屏**：已声明 `configChanges`，旋转不会重建页面，但桌面版布局本身按横屏设计，竖屏才是主场景。

---

## 九、本次构建产物（V5.0.2）

| 文件 | 大小 | 说明 |
|---|---|---|
| `dist/苍穹小站-绘忆-V5.0.2.apk` | 3.75 MB | 正式包（未开 R8 压缩），日常安装用这个 |
| `dist/苍穹小站-绘忆-V5.0.2-debug.apk` | 4.42 MB | 调试包，支持 `chrome://inspect` 调试 WebView |

签名证书（SHA-256）：`ef85ddb130b3cfd36f2633167a80006d7a60f3dacb90d89f085e876fb60c8523`

正式包 SHA-256：`26A191B1E1FF8BC0DA9E96B72255DB5A76D867F36E28BAD3EC3CB3EADFE99FBE`

> 这个包用的是 `keystore/debug.keystore`（自签名），可以直接安装；
> 想上架或长期升级，换成你自己的 keystore 再 `assembleRelease`。

---

## 十、版本记录

| 版本 | 变更 |
|---|---|
| 5.0.2（versionCode 3） | 同步桌面版 V5.0.2 前端；后端 exe 更新，前端同样只有版本号变化 |
| 5.0.1（versionCode 2） | 同步桌面版 V5.0.1 前端；后端 exe 更新，前端仅有版本号变化 |
| 5.0.0（versionCode 1） | 首个安卓移植版，覆盖桌面版全部 10 个页签 |

升级说明：桌面版更新后，跑一次 `tools/sync_web_assets.py` + `build-apk.ps1`，
把 `app/build.gradle.kts` 里的 `versionCode` 加 1 即可覆盖安装（签名一致时保留登录状态与设置）。
# CQJH-ART-PJ-NOW

苍穹小站 · 绘忆 — 最新版本源码（V5.0.8）

注意**是源码不能直接运行！**

可直接运行的请移步https://github.com/PJ-CQ-71-ZY/CQJH-ART-PJ

本仓库只存放**源码与资源**，不提交打包产物（`_internal/`、`dist/`、`build/`、`*.exe`、`*.pyd`）。
发布可执行版本请使用 **GitHub Releases** 上传 zip，不要直接 commit 二进制。

## 目录

```
.
├─ VERSION                  # 5.0.8
├─ app/                     # 桌面端（Windows，PyWebView + PyInstaller）
│  ├─ app.py                # 入口：注入资源、启动窗口、原生 API
│  ├─ 苍穹小站--绘忆.spec    # PyInstaller 配置
│  ├─ icon.ico / icon_src.jpg
│  ├─ requirements.txt      # pywebview
│  ├─ run.bat / build.bat
│  └─ web/                  # 前端页面与图片资源
└─ server/                  # 服务端（Python 标准库 HTTP 服务）
   ├─ bridge.py             # 主服务：生成/聊天/广场/好友/管理接口
   ├─ auth.py               # 账号、会话、审计
   ├─ plaza.py              # 好图广场
   ├─ chat.py               # 聊天
   ├─ friends.py            # 好友与好友申请
   └─ web/                  # 服务端分发的页面（与 app/web 基本一致）
```

## 桌面端

```bash
cd app
pip install -r requirements.txt
python app.py
```

- 需要 Windows 10/11 + Edge WebView2 Runtime
- 前端默认连 `http://127.0.0.1:1211`，失败回退 `https://longjiang.cqjh-art-lj.top`
- 首次运行会把页面写到 `%TEMP%`，失败自动回退 `%LOCALAPPDATA%\Cangqiong\tmp`
- 启动日志：`%LOCALAPPDATA%\Cangqiong\startup.log`

打包：

```bash
cd app
pip install pyinstaller
pyinstaller --noconfirm --clean 苍穹小站--绘忆.spec
```

## 服务端

```bash
cd server
python bridge.py
```

- 默认监听 `127.0.0.1:1211`
- 账号/聊天/广场数据默认写在 `D:\LongJiang\state`，可用环境变量 `CQJH_STATE` 覆盖；资源目录用 `CQJH_ASSETS` 覆盖
- 首次初始化管理员账号时用环境变量 `CQJH_ADMIN_PW` 设置密码（不设置则为 `change-me-please`，务必修改）
- 公网访问通过 Cloudflare Tunnel 反代到 1211，不要直接把端口暴露到公网
- 机器令牌在运行时读取 `state/bridge_token.txt`，**不要提交到仓库**

## 版本与更新

- 版本号统一维护在 `VERSION` 与页面里的 `appVer`
- 只更新页面时，替换 `app/web/cangqiong.html` 与 `server/web/cangqiong.html` 即可
- 桌面端原地升级：替换已安装目录下的 `_internal/web/cangqiong.html`

## 不要提交的内容

```
_internal/  dist/  build/  *.exe  *.pyd  *.dll
bridge_token.txt  pay_*.png  state/  logs/  *.log
__pycache__/  *.bak-*
```

已写入 `.gitignore`。

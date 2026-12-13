# CQJH-ART-PJ-NOW

苍穹小站 · 绘忆 — 最新版本源码（V5.0.9）

注意**是源码不能直接运行！**

可直接运行的请移步https://github.com/PJ-CQ-71-ZY/CQJH-ART-PJ

（DSH给我弄的不知道啥东西不管了先留着吧↓）

## 本版更新（V5.0.9）

- 设置 → 外观新增「毛玻璃」滑块（0–24 px）与开关，调到 0 px 或取消勾选即完全关闭
- 新增「壁纸模糊」滑块（0–24 px），作用于底层壁纸
- 壁纸行改为「壁纸 / 选择图片 / 恢复默认」，不再受权限等级限制
- 壁纸存本机 localStorage，桌面端、网页端、安卓端通用；桌面端仍支持原生选图写盘
- 安卓端横屏适配：仅命中 (orientation:landscape) and (max-height:600px)，竖屏与桌面端渲染不变

### 仓库主人的梗图

![不查就会交的才是好悲子](docs/meme/v5.0.9-bu-cha-jiu-hui-jiao.jpg)

## 目录

```
.
├─ VERSION                  # 5.0.9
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

## 不要提交的内容

```
_internal/  dist/  build/  *.exe  *.pyd  *.dll
bridge_token.txt  pay_*.png  state/  logs/  *.log
__pycache__/  *.bak-*
```

已写入 `.gitignore`。

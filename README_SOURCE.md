# 苍穹小站 项目源码包

整理时间：2026-12-26 22:00:02

本仓库只包含白名单源码与运行所需的小型静态资源，便于接手开发/继续整理。
不包含以下内容：
- bridge_token.txt、账号/会话/审计、API 密钥、配置文件
- pay_wechat.png / pay_alipay.png 等收款码
- 运行数据（D:\LongJiang\state、D:\LongJiang\outputs）、用户上传文件
- 模型权重文件（safetensors/gguf 等）
- 历史 .bak 备份与 __pycache__

目录结构：
- apps/cangqiong/                 桌面端 app.py、spec、web 前端与图层资源
- apps/lihua/                     独立“梨花”本地绘图工具（文生图/图生图）
- services/tf_bridge/             本地桥接服务、网页端、plan3d 静态资源
- plugins/astrbot_plugin_SDGen/   AstrBot 绘图插件
- libs/                           公共模块 cq_crypto.py、quchu.py、png_prompt_to_json.py
- tools/release/                  打包/发布脚本 source_export.py、build_release.ps1、prepackage_check.ps1
- scripts/                        桌面 转换.bat、去除.bat
- source_manifest.txt             本清单（仓库内全部文件的相对路径）

说明：
- libs/ 与 services/tf_bridge/ 由脚本按相对路径定位，桥接与插件的导入不依赖仓库所在盘符。
- 运行时数据目录（D:\LongJiang\state、D:\LongJiang\outputs 等）仍是原机器的绝对路径，
  换机器部署时需要按实际环境调整。
- 重新打包：python tools/release/source_export.py

# -*- mode: python ; coding: utf-8 -*-
import os as _os

_here = os.path.dirname(os.path.abspath(SPEC))

# 运行时数据：web 资源 + VERSION；bridge_token.txt 不提交仓库，仅在构建机上存在时打进包（或用环境变量 CQJH_BRIDGE_TOKEN 生成临时令牌文件）
_datas = [(_os.path.join(_here, 'web'), 'web'), (_os.path.join(_here, 'VERSION'), '.')]
_token_src = _os.path.join(_here, 'bridge_token.txt')
if _os.path.isfile(_token_src):
    _datas.append((_token_src, '.'))

a = Analysis(
    ['app.py'],
    pathex=[_here],
    binaries=[],
    datas=_datas,
    hiddenimports=['webview.platforms.edgechromium', 'webview.platforms.winforms', 'clr_loader', 'pythonnet'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='苍穹小站--绘忆',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[_os.path.join(_here, 'icon.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='苍穹小站--绘忆',
)

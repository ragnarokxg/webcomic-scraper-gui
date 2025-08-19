# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['gui_optimized.py'],
    pathex=[],
    binaries=[],
    datas=[('icons', 'icons')],
    hiddenimports=[
        'requests',
        'urllib3',
        'charset_normalizer',
        'idna',
        'certifi',
        'utils.scraper',
        'utils.memory',
        'utils.network',
        'utils.progress',
        'utils.error_handling',
        'persistence.checkpoint',
        'img_scraper'
    ],
    hookspath=['.'],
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
    a.binaries,
    a.datas,
    [],
    name='gui_optimized',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icons/app_icon.ico'],
)

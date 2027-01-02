# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
IS_WIN = sys.platform.startswith('win')
IS_MAC = sys.platform == 'darwin'

hiddenimports = [
    'pystray',
    'PIL',
    'PIL.Image',
    'PIL.ImageTk',
    'aiohttp',
    'qrcode',
    'qrcode.image.pil',
    'cryptography',
    'cryptography.x509',
    'cryptography.hazmat.primitives',
    'cryptography.hazmat.primitives.asymmetric',
    'cryptography.hazmat.primitives.asymmetric.rsa',
    'cryptography.hazmat.primitives.serialization',
    'cryptography.hazmat.primitives.hashes',
    'cryptography.x509.oid',
    'cryptography.hazmat.bindings._rust',
    'sounddevice',
    'av',
    'numpy',
    'src.core.driver_check',
]
if IS_WIN:
    hiddenimports.extend([
        'pystray._win32',
        'src.core.platform.windows',
        'src.core.platform.windows_audio',
    ])
elif IS_MAC:
    hiddenimports.extend([
        'pystray._darwin',
        'src.core.platform.macos',
    ])
else:
    hiddenimports.extend([
        'pystray._xorg',
        'pystray._appindicator',
        'pystray._gtk',
        'src.core.platform.linux',
    ])

a = Analysis(
    ['app.py'],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[('static', 'static'), ('assets', 'assets'), ('src/i18n/locales', 'i18n/locales')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

if IS_MAC:
    # macOS：生成 onedir + VOBE.app（Bundle），图标 assets/logo.icns 由 CI/本机脚本生成。
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name='VOBE',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name='VOBE',
    )
    bundle_kwargs = dict(
        name='VOBE.app',
        bundle_identifier='com.vobe.app',
        info_plist={
            'CFBundleDisplayName': 'VOBE',
            'CFBundleName': 'VOBE',
            'CFBundleShortVersionString': '1.0.0',
            'CFBundleVersion': '1',
            'NSHighResolutionCapable': True,
            'LSMinimumSystemVersion': '11.0',
            'NSAppleEventsUsageDescription': 'VOBE 需要向系统注入键鼠与音频控制事件。',
        },
    )
    icns = ROOT / 'assets' / 'logo.icns'
    if icns.exists():
        bundle_kwargs['icon'] = str(icns)
    app = BUNDLE(coll, **bundle_kwargs)
else:
    exe_kwargs = dict(
        name='VOBE',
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
    )
    if IS_WIN:
        exe_kwargs['icon'] = str(ROOT / 'assets' / 'logo.ico')

    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        **exe_kwargs,
    )

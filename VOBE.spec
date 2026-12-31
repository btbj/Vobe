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
    'src.core.platform.windows',
    'src.core.platform.windows_audio',
    'src.core.platform.macos',
    'src.core.platform.linux',
    'sounddevice',
    'av',
    'numpy',
]
if IS_WIN:
    hiddenimports.append('pystray._win32')
elif IS_MAC:
    hiddenimports.extend(['pystray._darwin'])
else:
    hiddenimports.extend(['pystray._xorg', 'pystray._appindicator', 'pystray._gtk'])

a = Analysis(
    ['app.py'],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[('static', 'static'), ('assets', 'assets'), ('config.json', '.')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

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

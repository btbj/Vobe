@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo [VOBE] 未检测到 Python，请先安装 Python 3.10+ 并加入 PATH。
  pause
  exit /b 1
)

python -c "import aiohttp, qrcode, PIL" >nul 2>nul
if errorlevel 1 (
  echo [VOBE] 首次运行，正在安装依赖...
  python -m pip install -r requirements.txt
)

start "" "http://127.0.0.1:8080/"
python -m src.main

pause

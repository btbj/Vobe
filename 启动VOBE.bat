@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"

set "PYTHON_CMD="
where python >nul 2>nul && set "PYTHON_CMD=python"

if not defined PYTHON_CMD (
  where py >nul 2>nul && set "PYTHON_CMD=py"
)

if not defined PYTHON_CMD (
  echo [VOBE] 未检测到 Python。
  echo 请先安装 Python 3.10+，安装时勾选 "Add Python to PATH"，然后重新打开本脚本。
  pause
  exit /b 1
)

%PYTHON_CMD% -c "import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 10) else 1)"
if errorlevel 1 (
  echo [VOBE] Python 版本过低，请使用 Python 3.10 或更高版本。
  %PYTHON_CMD% --version
  pause
  exit /b 1
)

%PYTHON_CMD% -c "import aiohttp, qrcode, PIL" >nul 2>nul
if errorlevel 1 (
  echo [VOBE] 首次运行，正在安装依赖...
  %PYTHON_CMD% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo [VOBE] 依赖安装失败，请查看上方日志。可手动执行：
    echo   %PYTHON_CMD% -m pip install -r requirements.txt
    pause
    exit /b 1
  )
)

echo [VOBE] 正在启动服务...
echo [VOBE] 本机页面: http://127.0.0.1:8080/
start "" "http://127.0.0.1:8080/"
%PYTHON_CMD% -m src.main

if errorlevel 1 (
  echo.
  echo [VOBE] 服务异常退出，请查看上方错误日志。
  pause
  exit /b 1
)

pause

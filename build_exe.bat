@echo off
chcp 65001 >nul
rem 固定使用带完整 Tcl/Tk、且已安装 cryptography 的 Python 3.15；不要回退到沙箱 Python 3.13。
set "PY=C:\Users\btbj\AppData\Local\Python\pythoncore-3.15-64\python.exe"
if not exist "%PY%" set "PY=py"
"%PY%" -m PyInstaller VOBE.spec --noconfirm --clean
pause

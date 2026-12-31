@echo off
chcp 65001 >nul
rem 优先使用带完整 Tcl/Tk 的标准 Python；若默认 python 缺 tkinter，PyInstaller 会排除 GUI。
where py >nul 2>nul && set "PY=py" || set "PY=python"
%PY% -m PyInstaller VOBE.spec --noconfirm --clean
pause

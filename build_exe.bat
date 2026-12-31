# 打包脚本（Windows）：在标准 Python 3.10+（含完整 Tcl/Tk）环境执行。
# 当前沙箱 Python 缺少 Tcl/Tk 运行库，PyInstaller 会排除 tkinter，需在目标标准环境重新打包。
python -m PyInstaller VOBE.spec --noconfirm --clean

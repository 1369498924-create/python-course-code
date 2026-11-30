@echo off
set "PATH=%PATH%;%SystemRoot%\System32"
"%SystemRoot%\System32\chcp.com" 65001 >nul 2>nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo 正在创建虚拟环境...
    python -m venv .venv
)
echo 正在安装依赖...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r 依赖清单.txt
echo 完成。
pause
@echo off
set "PATH=%PATH%;%SystemRoot%\System32"
"%SystemRoot%\System32\chcp.com" 65001 >nul 2>nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
echo ========================================
echo   校园食堂营养助手 - HTTPS 启动
echo ========================================

if not exist "证书\server.crt" (
    echo 缺少 证书\server.crt
    echo 请先按 部署\HTTPS上线说明.md 申请证书并放入 证书 目录。
    pause
    exit /b 1
)
if not exist "证书\server.key" (
    echo 缺少 证书\server.key
    pause
    exit /b 1
)

set "PY_EXE="
if exist "%~dp0..\.venv\Scripts\python.exe" set "PY_EXE=%~dp0..\.venv\Scripts\python.exe"
if not defined PY_EXE set "PY_EXE=python"

echo 使用 Python：%PY_EXE%
echo 访问地址：https://127.0.0.1:8000
echo 关闭这个窗口即停止服务。
echo.
"%PY_EXE%" -m uvicorn 应用.主程序:app --host 0.0.0.0 --port 8000 --ssl-keyfile "证书\server.key" --ssl-certfile "证书\server.crt"
if errorlevel 1 (
    echo.
    echo HTTPS 启动失败，请检查证书和端口占用。
    pause
)

@echo off
set "PATH=%PATH%;%SystemRoot%\System32"
"%SystemRoot%\System32\chcp.com" 65001 >nul 2>nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
echo ========================================
echo   校园食堂营养助手 - FastAPI 后端启动
echo ========================================
echo.

rem 8000 端口已经有服务时，不要重复启动，直接打开管理页
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if not errorlevel 1 (
    echo 后端已经在运行：http://127.0.0.1:8000
    echo 数据后台：http://127.0.0.1:8000/admin
    echo.
    echo 如需重启，请先关闭原来的后端窗口，或在任务管理器结束占用 8000 端口的 python 进程。
    if "%NO_BROWSER%"=="1" (
        echo 管理页：http://127.0.0.1:8000/admin
    ) else (
        start "" "http://127.0.0.1:8000/admin"
    )
    pause
    exit /b 0
)

rem 依次寻找真正能导入 uvicorn 的 Python，避免选到损坏的 .venv
set "PY_EXE="
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import uvicorn" >nul 2>nul
    if not errorlevel 1 set "PY_EXE=.venv\Scripts\python.exe"
)
if not defined PY_EXE (
    if exist "%~dp0..\.venv\Scripts\python.exe" (
        "%~dp0..\.venv\Scripts\python.exe" -c "import uvicorn" >nul 2>nul
        if not errorlevel 1 set "PY_EXE=%~dp0..\.venv\Scripts\python.exe"
    )
)
if not defined PY_EXE (
    python -c "import uvicorn" >nul 2>nul
    if not errorlevel 1 set "PY_EXE=python"
)
if not defined PY_EXE (
    echo 没有找到可用的 Python 环境（需要 uvicorn）。
    echo 请重新创建虚拟环境，或在项目目录执行：
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r 依赖清单.txt
    pause
    exit /b 1
)

echo 使用 Python：%PY_EXE%
"%PY_EXE%" -c "import 应用.主程序" >nul 2>nul
if errorlevel 1 (
    echo 后端代码导入失败，错误如下：
    "%PY_EXE%" -c "import 应用.主程序"
    pause
    exit /b 1
)

echo.
echo 接口文档：http://127.0.0.1:8000/docs
echo 数据后台：http://127.0.0.1:8000/admin
echo 关闭这个窗口即停止服务。
echo.
"%PY_EXE%" -m uvicorn 应用.主程序:app --host 0.0.0.0 --port 8000
if errorlevel 1 (
    echo.
    echo 后端启动失败，请把上面的错误信息发给开发者。
    pause
)

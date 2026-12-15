@echo off
chcp 65001 >nul 2>&1
setlocal EnableDelayedExpansion
cd /d "%~dp0.."
rem ======================================
rem  Docker- BAT 
rem API + Celery Worker
rem : run-native.bat [-SkipWorker] [-Eager]
rem -SkipWorker Celery Worker
rem -Eager Celery  Worker
rem UTF-8 BOM + CRLF
rem  ASCII 
rem ======================================

set SKIP_WORKER=0
set EAGER=0

rem ---- ----
:parse_args
if "%~1"=="" goto :args_done
if /i "%~1"=="-SkipWorker" set SKIP_WORKER=1
if /i "%~1"=="/SkipWorker" set SKIP_WORKER=1
if /i "%~1"=="--skip-worker" set SKIP_WORKER=1
if /i "%~1"=="-Eager" set EAGER=1
if /i "%~1"=="/Eager" set EAGER=1
if /i "%~1"=="--eager" set EAGER=1
shift
goto :parse_args
:args_done

echo ======================================
echo  通用知识库 - 原生环境启动
echo ======================================
echo.

rem ---- 1. .env ----
if not exist ".env" (
    if exist ".env.native" (
        echo [INFO] 未找到 .env，从 .env.native 复制...
        copy /y ".env.native" ".env" >nul
        echo [INFO] 请编辑 .env 填入 LLM_API_KEY 后重新运行
        exit /b 1
    ) else (
        echo [ERROR] 未找到 .env 或 .env.native
        exit /b 1
    )
)

rem ---- 2. Eager ----
if %EAGER%==1 (
    echo [INFO] 启用 Celery Eager 模式，任务同步执行
    set CELERY_TASK_ALWAYS_EAGER=true
    set SKIP_WORKER=1
)

rem ---- 3. ----
echo [1/3] 初始化数据库表...
python -c "from app.database import init_db; init_db()"
if errorlevel 1 (
    echo [FAIL] 数据库初始化失败，请先运行 scripts\init-db.bat 并检查 .env 配置
    exit /b 1
)
echo   数据库表已就绪

rem ---- 4. Celery Worker Eager ----
if %SKIP_WORKER%==0 (
    echo [2/3] 启动 Celery Worker，独立窗口运行，关闭该窗口即停止 Worker
    start "Celery Worker" celery -A app.tasks.celery_app worker --loglevel=info --pool=solo
) else (
    echo [2/3] 跳过 Celery Worker，Eager 模式或 -SkipWorker
)

rem ---- 5. API ----
echo [3/3] 启动 API 服务...
echo.
echo ======================================
echo  Web 界面:  http://localhost:8000
echo  API 文档:  http://localhost:8000/docs
echo  健康检查:  http://localhost:8000/api/health
echo ======================================
echo.
echo 按 Ctrl+C 停止服务
echo.

uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

endlocal

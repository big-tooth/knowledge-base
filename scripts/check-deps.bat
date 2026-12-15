@echo off
chcp 65001 >nul 2>&1
setlocal EnableDelayedExpansion
cd /d "%~dp0.."
rem ==========================================================
rem  ISO Knowledge Base - native dependency check (BAT)
rem  Checks Python / PostgreSQL-or-MySQL / Redis / Python deps
rem  Usage: check-deps.bat
rem  DB backend is chosen by DATABASE_URL prefix in .env
rem  (postgresql+... or mysql+...), overridable via env DB_TYPE
rem  Encoding: UTF-8 no BOM + CRLF. Never expand variables on
rem  lines containing CJK text. rem comments stay ASCII only.
rem ==========================================================

rem ---- resolve DB_TYPE: env DB_TYPE > .env DATABASE_URL > postgresql ----
if not "%DB_TYPE%"=="" goto db_type_ready
set DB_TYPE=postgresql
if exist ".env" (
    findstr /b /i /c:"DATABASE_URL=mysql" ".env" >nul 2>&1 && set DB_TYPE=mysql
)
:db_type_ready
if /i "!DB_TYPE!"=="postgres" set DB_TYPE=postgresql
if /i not "!DB_TYPE!"=="mysql" if /i not "!DB_TYPE!"=="postgresql" (
    echo [FAIL] 未知数据库类型，仅支持 postgresql / mysql
    exit /b 1
)

echo ======================================
echo  通用知识库 - 原生环境依赖检查
echo ======================================
echo.

set ALL_OK=1

rem 1. Python
echo [1/4] 检查 Python...
where python >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] 未找到 Python，请安装 3.10+
    set ALL_OK=0
) else (
    for /f "delims=" %%v in ('python --version 2^>^&1') do set PYVER=%%v
    echo   [OK] !PYVER!
)

rem 2. Database: PostgreSQL (pgvector) or MySQL (JSON vectors)
echo [2/4] 检查数据库...
echo     DB_TYPE=!DB_TYPE!
if /i "!DB_TYPE!"=="mysql" goto check_mysql
goto check_pg

:check_mysql
where mysql >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] 未找到 mysql，请安装 MySQL 8.0+ 并将其 bin 目录加入 PATH
    set ALL_OK=0
    goto check_redis
)
mysql -u root -e "SELECT 1" >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] 无法连接 MySQL
    echo   请确认服务运行中且 root 可登录，或设置 MYSQL_PWD 环境变量
    set ALL_OK=0
    goto check_redis
)
echo   [OK] MySQL 连接成功
echo   [OK] MySQL 模式无需向量扩展，向量由应用层存取与检索
goto check_redis

:check_pg
where psql >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] 未找到 psql，请安装 PostgreSQL 并将其 bin 目录加入 PATH
    set ALL_OK=0
    goto check_redis
)
psql -U postgres -c "SELECT 1" >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] 无法连接 PostgreSQL
    echo   请确认服务运行中，且 postgres 密码已配置
    set ALL_OK=0
    goto check_redis
)
echo   [OK] PostgreSQL 连接成功
set PGVECTOR=
for /f "delims=" %%r in ('psql -U postgres -d iso_knowledge -t -A -c "SELECT extname FROM pg_extension WHERE extname='vector'" 2^>^&1') do set PGVECTOR=%%r
if /i "!PGVECTOR!"=="vector" (
    echo   [OK] pgvector 扩展已安装
) else (
    echo   [WARN] pgvector 扩展未安装，需执行:
    echo     psql -U postgres -d iso_knowledge -c "CREATE EXTENSION IF NOT EXISTS vector;"
    set ALL_OK=0
)

rem 3. Redis
:check_redis
echo [3/4] 检查 Redis...
where redis-cli >nul 2>&1
if errorlevel 1 (
    echo   [FAIL] 未找到 redis-cli，请安装 Memurai 或 Redis for Windows
    set ALL_OK=0
) else (
    set RPING=
    for /f "delims=" %%r in ('redis-cli ping 2^>^&1') do set RPING=%%r
    if /i "!RPING!"=="PONG" (
        echo   [OK] Redis 连接成功
    ) else (
        echo   [FAIL] 无法连接 Redis
        echo     redis-cli ping = !RPING!
        echo   请安装 Memurai 或 Redis for Windows 并确保服务运行中
        set ALL_OK=0
    )
)

rem 4. Python deps
echo [4/4] 检查 Python 依赖...
set DEPS=fastapi uvicorn celery sqlalchemy numpy openai pymupdf
if /i "!DB_TYPE!"=="mysql" (
    set DEPS=!DEPS! pymysql
) else (
    set DEPS=!DEPS! psycopg2 pgvector
)
set MISSING=
for %%d in (!DEPS!) do (
    python -c "import %%d" >nul 2>&1
    if errorlevel 1 set "MISSING=!MISSING! %%d"
)
if "!MISSING!"=="" (
    echo   [OK] 所有 Python 依赖已安装
) else (
    echo   [WARN] 缺少以下依赖:
    echo     !MISSING!
    echo   执行: pip install -e ".[dev]"
    set ALL_OK=0
)

echo.
echo ======================================
if "!ALL_OK!"=="1" (
    echo  环境就绪！可执行 run-native.bat 启动
) else (
    echo  存在缺失项，请按提示修复后重试
)
echo ======================================

endlocal

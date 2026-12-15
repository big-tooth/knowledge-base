@echo off
chcp 65001 >nul 2>&1
setlocal EnableDelayedExpansion
cd /d "%~dp0.."
rem ==========================================================
rem  Init database for either PostgreSQL or MySQL (BAT)
rem  Creates the database and (PG only) enables pgvector
rem  Usage: init-db.bat [DBType] [User] [Password] [DbName]
rem    DBType : postgresql (default) | mysql
rem    User   : postgres | root (default depends on DBType)
rem    DbName : iso_knowledge (default)
rem  DBType resolution order: arg > env DB_TYPE > .env DATABASE_URL
rem  Encoding: UTF-8 no BOM + CRLF. Never expand variables on
rem  lines containing CJK text. rem comments stay ASCII only.
rem ==========================================================

rem ---- resolve DB type ----
if not "%~1"=="" set DB_TYPE=%~1
if not "%DB_TYPE%"=="" goto db_type_ready
set DB_TYPE=postgresql
if exist ".env" (
    findstr /b /i /c:"DATABASE_URL=mysql" ".env" >nul 2>&1 && set DB_TYPE=mysql
)
:db_type_ready
if /i "!DB_TYPE!"=="postgres" set DB_TYPE=postgresql
if /i not "!DB_TYPE!"=="mysql" if /i not "!DB_TYPE!"=="postgresql" (
    echo [FAIL] 未知数据库类型，仅支持 postgresql / mysql
    echo  用法: init-db.bat [postgresql^|mysql] [User] [Password] [DbName]
    exit /b 1
)

rem ---- resolve user / password / db name ----
if not "%~2"=="" set DBUSER=%~2
if not defined DBUSER (
    if /i "!DB_TYPE!"=="mysql" (set DBUSER=root) else (set DBUSER=postgres)
)
if not "%~3"=="" set DBPASS=%~3
if not "%~4"=="" set DBNAME=%~4
if not defined DBNAME set DBNAME=iso_knowledge

echo ======================================
echo  初始化数据库
echo  DBTYPE=%DB_TYPE%  DBUSER=%DBUSER%  DBNAME=%DBNAME%
echo ======================================
echo.

if /i "!DB_TYPE!"=="mysql" goto init_mysql
goto init_pg

rem ---------- MySQL ----------
:init_mysql
where mysql >nul 2>&1
if errorlevel 1 (
    echo [FAIL] 未找到 mysql，请安装 MySQL 8.0+ 并将其 bin 目录加入 PATH
    exit /b 1
)
echo 创建数据库...
set CREATEDB=CREATE DATABASE %DBNAME% CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
if defined DBPASS (
    mysql -u %DBUSER% -p%DBPASS% -e "%CREATEDB%;"
) else (
    mysql -u %DBUSER% -e "%CREATEDB%;"
)
if errorlevel 1 (
    echo   数据库可能已存在或连接失败，继续尝试后续步骤...
) else (
    echo   数据库已创建
)
echo   MySQL 模式无需向量扩展，跳过 pgvector
goto create_tables

rem ---------- PostgreSQL ----------
:init_pg
where psql >nul 2>&1
if errorlevel 1 (
    echo [FAIL] 未找到 psql，请安装 PostgreSQL 并将其 bin 目录加入 PATH
    exit /b 1
)
if defined DBPASS set PGPASSWORD=%DBPASS%
echo 创建数据库...
psql -U %DBUSER% -c "CREATE DATABASE %DBNAME%;" >nul 2>&1
if errorlevel 1 (
    echo   数据库可能已存在或连接失败，继续尝试后续步骤...
) else (
    echo   数据库已创建
)
echo 启用 pgvector 扩展...
psql -U %DBUSER% -d %DBNAME% -c "CREATE EXTENSION IF NOT EXISTS vector;"
if errorlevel 1 (
    echo   [FAIL] pgvector 扩展安装失败
    echo   请手动安装: https://github.com/pgvector/pgvector#installation
    exit /b 1
)
echo   pgvector 扩展已启用

rem ---------- create app tables ----------
:create_tables
echo 创建应用数据表...
python -c "from app.database import init_db; init_db()"
if errorlevel 1 (
    echo   [FAIL] 建表失败，请检查 DATABASE_URL 配置
    exit /b 1
)
echo   数据表已创建

echo.
echo 数据库初始化完成。现在可以运行 scripts\run-native.bat 启动应用
endlocal

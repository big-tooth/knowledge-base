# 一键初始化数据库（PostgreSQL 或 MySQL 二选一）
# PostgreSQL: 创建数据库并启用 pgvector 扩展
# MySQL:      创建 utf8mb4 数据库（向量存 JSON 字段，无需扩展）
# 最后统一调用 init_db 创建应用数据表

param(
    [string]$DbType = "",
    [string]$DbUser = "",
    [string]$DbPassword = "",
    [string]$DbName = "iso_knowledge"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# 推断数据库类型：参数 > 环境变量 DB_TYPE > .env 的 DATABASE_URL > postgresql
if (-not $DbType) { $DbType = $env:DB_TYPE }
if (-not $DbType) {
    $DbType = "postgresql"
    if ((Test-Path ".env") -and (Select-String -Path ".env" -Pattern '^DATABASE_URL=mysql' -Quiet)) {
        $DbType = "mysql"
    }
}
if ($DbType -eq "postgres") { $DbType = "postgresql" }
if ($DbType -notin @("postgresql", "mysql")) {
    Write-Host "[FAIL] 未知数据库类型 $DbType，仅支持 postgresql / mysql" -ForegroundColor Red
    exit 1
}
if (-not $DbUser) {
    if ($DbType -eq "mysql") { $DbUser = "root" } else { $DbUser = "postgres" }
}

Write-Host "初始化数据库..." -ForegroundColor Cyan
Write-Host "  DBTYPE=$DbType  DBUSER=$DbUser  DBNAME=$DbName"

if ($DbType -eq "mysql") {
    # ---- MySQL ----
    if (-not (Get-Command mysql -ErrorAction SilentlyContinue)) {
        Write-Host "[FAIL] 未找到 mysql，请安装 MySQL 8.0+ 并将其 bin 目录加入 PATH" -ForegroundColor Red
        exit 1
    }
    $env:MYSQL_PWD = $DbPassword
    Write-Host "创建数据库 $DbName..." -ForegroundColor Yellow
    & mysql -u $DbUser -e "CREATE DATABASE $DbName CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;" 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "  数据库已创建" -ForegroundColor Green
    } else {
        Write-Host "  数据库可能已存在或连接失败，继续..." -ForegroundColor Yellow
    }
    Write-Host "  MySQL 模式无需向量扩展，跳过 pgvector" -ForegroundColor Green
} else {
    # ---- PostgreSQL ----
    if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
        Write-Host "[FAIL] 未找到 psql，请安装 PostgreSQL 并将其 bin 目录加入 PATH" -ForegroundColor Red
        exit 1
    }
    if ($DbPassword) { $env:PGPASSWORD = $DbPassword }

    # 创建数据库（如果不存在）
    Write-Host "创建数据库 $DbName..." -ForegroundColor Yellow
    & psql -U $DbUser -c "CREATE DATABASE $DbName;" 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "  数据库已创建" -ForegroundColor Green
    } else {
        Write-Host "  数据库可能已存在，继续..." -ForegroundColor Yellow
    }

    # 启用 pgvector 扩展
    Write-Host "启用 pgvector 扩展..." -ForegroundColor Yellow
    & psql -U $DbUser -d $DbName -c "CREATE EXTENSION IF NOT EXISTS vector;"
    if ($LASTEXITCODE -eq 0) {
        Write-Host "  pgvector 扩展已启用" -ForegroundColor Green
    } else {
        Write-Host "  FAIL: pgvector 扩展安装失败" -ForegroundColor Red
        Write-Host "  请手动安装: https://github.com/pgvector/pgvector#installation" -ForegroundColor Yellow
        exit 1
    }
}

# 建表
Write-Host "创建应用数据表..." -ForegroundColor Yellow
python -c "from app.database import init_db; init_db(); print('  数据表已创建')"
if ($LASTEXITCODE -eq 0) {
    Write-Host "  完成！" -ForegroundColor Green
} else {
    Write-Host "  FAIL: 建表失败，请检查 DATABASE_URL 配置" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "数据库初始化完成。现在可以运行 scripts\run-native.ps1 启动应用" -ForegroundColor Green

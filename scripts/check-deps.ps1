# 原生环境依赖检查脚本
# 检查 Python、PostgreSQL/MySQL、Redis、Python 依赖是否就绪
# 数据库类型由 .env 中 DATABASE_URL 前缀决定（postgresql / mysql），
# 可用环境变量 DB_TYPE 或 -DbType 参数覆盖

param(
    [string]$DbType = ""
)

$ErrorActionPreference = "Continue"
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

Write-Host "======================================" -ForegroundColor Cyan
Write-Host " 通用知识库 - 原生环境依赖检查" -ForegroundColor Cyan
Write-Host "======================================" -ForegroundColor Cyan
Write-Host ""

$allOk = $true

# 1. 检查 Python
Write-Host "[1/4] 检查 Python..." -ForegroundColor Yellow
try {
    $pyVer = python --version 2>&1
    Write-Host "  OK: $pyVer" -ForegroundColor Green
} catch {
    Write-Host "  FAIL: 未找到 Python，请安装 3.10+" -ForegroundColor Red
    $allOk = $false
}

# 2. 检查数据库（PostgreSQL 或 MySQL）
Write-Host "[2/4] 检查数据库..." -ForegroundColor Yellow
Write-Host "  DB_TYPE: $DbType"
if ($DbType -eq "mysql") {
    try {
        $myReady = & mysql -u root -e "SELECT 1" 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  OK: MySQL 连接成功" -ForegroundColor Green
            Write-Host "  OK: MySQL 模式无需向量扩展，向量由应用层存取与检索" -ForegroundColor Green
        } else {
            Write-Host "  FAIL: 无法连接 MySQL" -ForegroundColor Red
            Write-Host "  请确认服务运行中且 root 可登录，或设置 MYSQL_PWD 环境变量" -ForegroundColor Yellow
            $allOk = $false
        }
    } catch {
        Write-Host "  FAIL: 未找到 mysql，请安装 MySQL 8.0+ 并将其 bin 目录加入 PATH" -ForegroundColor Red
        $allOk = $false
    }
} else {
    try {
        $pgReady = & psql -U postgres -c "SELECT 1" 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  OK: PostgreSQL 连接成功" -ForegroundColor Green

            # 检查 pgvector 扩展
            $pgvector = & psql -U postgres -d iso_knowledge -c "SELECT * FROM pg_extension WHERE extname='vector'" 2>&1
            if ($pgvector -match "vector") {
                Write-Host "  OK: pgvector 扩展已安装" -ForegroundColor Green
            } else {
                Write-Host "  WARN: pgvector 扩展未安装，需执行:" -ForegroundColor Yellow
                Write-Host "    psql -U postgres -d iso_knowledge -c `"CREATE EXTENSION IF NOT EXISTS vector;`""
                $allOk = $false
            }
        }
    } catch {
        Write-Host "  FAIL: 无法连接 PostgreSQL" -ForegroundColor Red
        Write-Host "  请安装 PostgreSQL 并确保服务运行中" -ForegroundColor Yellow
        $allOk = $false
    }
}

# 3. 检查 Redis
Write-Host "[3/4] 检查 Redis..." -ForegroundColor Yellow
try {
    $redisPing = & redis-cli ping 2>&1
    if ($redisPing -match "PONG") {
        Write-Host "  OK: Redis 连接成功" -ForegroundColor Green
    }
} catch {
    Write-Host "  FAIL: 无法连接 Redis" -ForegroundColor Red
    Write-Host "  请安装 Memurai 或 Redis for Windows" -ForegroundColor Yellow
    $allOk = $false
}

# 4. 检查 Python 依赖
Write-Host "[4/4] 检查 Python 依赖..." -ForegroundColor Yellow
$deps = @("fastapi", "uvicorn", "celery", "sqlalchemy", "numpy", "openai", "pymupdf")
if ($DbType -eq "mysql") {
    $deps += "pymysql"
} else {
    $deps += @("psycopg2", "pgvector")
}
$missing = @()
foreach ($dep in $deps) {
    $result = python -c "import $($dep.Replace('-','_'))" 2>&1
    if ($LASTEXITCODE -ne 0) {
        $missing += $dep
    }
}
if ($missing.Count -eq 0) {
    Write-Host "  OK: 所有 Python 依赖已安装" -ForegroundColor Green
} else {
    Write-Host "  WARN: 缺少依赖: $($missing -join ', ')" -ForegroundColor Yellow
    Write-Host "  执行: pip install -e `".[dev]`"" -ForegroundColor Yellow
    $allOk = $false
}

Write-Host ""
Write-Host "======================================" -ForegroundColor Cyan
if ($allOk) {
    Write-Host " 环境就绪！可执行 run-native.ps1 启动" -ForegroundColor Green
} else {
    Write-Host " 存在缺失项，请按提示修复后重试" -ForegroundColor Yellow
}
Write-Host "======================================" -ForegroundColor Cyan

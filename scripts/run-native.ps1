# 原生环境启动脚本（不用 Docker）
# 启动 API 服务 + Celery Worker

param(
    [switch]$SkipWorker,
    [switch]$Eager
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "======================================" -ForegroundColor Cyan
Write-Host " 通用知识库 - 原生环境启动" -ForegroundColor Cyan
Write-Host "======================================" -ForegroundColor Cyan

# 1. 检查 .env
if (-not (Test-Path ".env")) {
    if (Test-Path ".env.native") {
        Write-Host "[INFO] 未找到 .env，从 .env.native 复制..." -ForegroundColor Yellow
        Copy-Item ".env.native" ".env"
        Write-Host "[INFO] 请编辑 .env 填入 LLM_API_KEY 后重新运行" -ForegroundColor Yellow
        exit 1
    } else {
        Write-Host "[ERROR] 未找到 .env 或 .env.native" -ForegroundColor Red
        exit 1
    }
}

# 2. Eager 模式设置
if ($Eager) {
    Write-Host "[INFO] 启用 Celery Eager 模式（任务同步执行）" -ForegroundColor Yellow
    $env:CELERY_TASK_ALWAYS_EAGER = "true"
    $SkipWorker = $true
}

# 3. 初始化数据库
Write-Host "[1/3] 初始化数据库表..." -ForegroundColor Yellow
python -c "from app.database import init_db; init_db(); print('  数据库表已就绪')"

# 4. 启动 Celery Worker（非 Eager 模式时）
if (-not $SkipWorker) {
    Write-Host "[2/3] 启动 Celery Worker..." -ForegroundColor Yellow
    Start-Process -NoNewWindow -FilePath "celery" -ArgumentList "-A", "app.tasks.celery_app", "worker", "--loglevel=info", "--pool=solo"
    Start-Sleep -Seconds 2
    Write-Host "  Celery Worker 已启动 (PID: $((Get-Process celery -ErrorAction SilentlyContinue | Select-Object -First 1).Id))" -ForegroundColor Green
} else {
    Write-Host "[2/3] 跳过 Celery Worker（Eager 模式）" -ForegroundColor Yellow
}

# 5. 启动 API 服务
Write-Host "[3/3] 启动 API 服务..." -ForegroundColor Yellow
Write-Host ""
Write-Host "======================================" -ForegroundColor Green
Write-Host " Web 界面:  http://localhost:8000" -ForegroundColor Green
Write-Host " API 文档:  http://localhost:8000/docs" -ForegroundColor Green
Write-Host " 健康检查:  http://localhost:8000/api/health" -ForegroundColor Green
Write-Host "======================================" -ForegroundColor Green
Write-Host ""
Write-Host "按 Ctrl+C 停止服务" -ForegroundColor Yellow
Write-Host ""

uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

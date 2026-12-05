# 前后端联调：先确保 SPA 构建，再启动 console（默认 8788）
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path "frontend\package.json")) {
  Write-Error "未找到 frontend/"
}

Push-Location frontend
if (-not (Test-Path "node_modules")) {
  npm install
}
npm run build
Pop-Location

$hostName = if ($env:IFB_HOST) { $env:IFB_HOST } else { "127.0.0.1" }
$port = if ($env:IFB_PORT) { $env:IFB_PORT } else { "8788" }

Write-Host "启动控制台 http://${hostName}:${port}/dashboard"
uv run issue-fix-bot console serve --host $hostName --port $port --skip-costs @args

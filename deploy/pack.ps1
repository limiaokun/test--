# Pack project for scp upload (excludes venv/node_modules/.git)
$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$Out = Join-Path $Root "deploy\issue-fix-bot-deploy.tgz"
$Staging = Join-Path $env:TEMP ("issue-fix-bot-pack-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Staging | Out-Null
try {
  $exclude = @(
    ".venv", "venv", "node_modules", ".git", ".issue-fix-bot",
    "__pycache__", ".pytest_cache", "dist", ".ruff_cache",
    "deploy\issue-fix-bot-deploy.tgz", "*.pyc"
  )
  # robocopy mirrors needed tree
  $null = robocopy $Root $Staging /MIR /XD .venv venv node_modules .git .issue-fix-bot __pycache__ .pytest_cache .ruff_cache .agents .cursor /XF *.pyc /NFL /NDL /NJH /NJS /nc /ns /np
  if ($LASTEXITCODE -ge 8) { throw "robocopy failed: $LASTEXITCODE" }
  if (Test-Path $Out) { Remove-Item $Out -Force }
  tar -czf $Out -C $Staging .
  Write-Host "Packed: $Out"
  Get-Item $Out | Format-List FullName, Length
} finally {
  Remove-Item -Recurse -Force $Staging -ErrorAction SilentlyContinue
}

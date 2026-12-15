# Start backend + frontend for local development (Windows).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path "backend\.venv")) {
    Write-Host "creating venv..."
    python -m venv backend\.venv
}
Write-Host "installing backend deps..."
& backend\.venv\Scripts\python.exe -m pip install --quiet -r backend\requirements.txt

if (-not (Test-Path "frontend\node_modules")) {
    Write-Host "installing frontend deps..."
    Push-Location frontend
    npm install --no-audit --no-fund
    Pop-Location
}

Write-Host "starting backend on http://127.0.0.1:8000 ..."
$backend = Start-Process -FilePath "backend\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000" `
    -WorkingDirectory "$root\backend" -PassThru

try {
    Push-Location frontend
    npm run dev
}
finally {
    Pop-Location
    if ($backend -and -not $backend.HasExited) { Stop-Process -Id $backend.Id }
}

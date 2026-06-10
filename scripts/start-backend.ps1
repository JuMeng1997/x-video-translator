$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
Set-Location $backend

if (!(Test-Path ".venv")) {
  python -m venv .venv
}

.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

if (!(Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
  Write-Host "Created backend\.env. You can configure translation API settings from the extension Settings page."
}

$envText = Get-Content -LiteralPath ".env" -Raw
if ($envText -match "SUB2API_API_KEY=\s*(\r?\n|$)") {
  Write-Host "NOTE: SUB2API_API_KEY is empty in backend\.env. Translation will need an API key configured in the extension Settings page."
}

uvicorn app.main:app --host 127.0.0.1 --port 8766 --reload

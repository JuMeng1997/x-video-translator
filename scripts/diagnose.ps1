$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
Set-Location $backend

Write-Host "Python:"
python --version

Write-Host "`nPackages:"
@'
import importlib.util
mods = ["fastapi", "uvicorn", "pydantic", "pydantic_settings", "httpx", "yt_dlp", "faster_whisper"]
for mod in mods:
    print(f"{mod}: {'found' if importlib.util.find_spec(mod) else 'missing'}")
'@ | python -

Write-Host "`nLocal sub2api (optional):"
try {
  Invoke-RestMethod -Uri "http://127.0.0.1:8080/health" -Method Get | ConvertTo-Json -Depth 4
} catch {
  Write-Host "sub2api health failed: $($_.Exception.Message)"
}

Write-Host "`nBackend:"
try {
  Invoke-RestMethod -Uri "http://127.0.0.1:8766/health" -Method Get | ConvertTo-Json -Depth 4
  Invoke-RestMethod -Uri "http://127.0.0.1:8766/api/settings" -Method Get | ConvertTo-Json -Depth 6
  Invoke-RestMethod -Uri "http://127.0.0.1:8766/api/diagnostics" -Method Get | ConvertTo-Json -Depth 6
} catch {
  Write-Host "backend is not running or diagnostics failed: $($_.Exception.Message)"
}

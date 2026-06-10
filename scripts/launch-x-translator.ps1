$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendDir = Join-Path $ProjectRoot "backend"
$Sub2ApiDir = $env:XVT_SUB2API_DIR
$BackendHealthUrl = "http://127.0.0.1:8766/health"
$Sub2ApiHealthUrl = "http://127.0.0.1:8080/health"
$XUrl = "https://x.com/home"

function Test-HttpOk {
  param([string]$Url, [int]$TimeoutSec = 3)
  try {
    $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec $TimeoutSec
    return [int]$response.StatusCode -ge 200 -and [int]$response.StatusCode -lt 300
  } catch {
    return $false
  }
}

function Wait-HttpOk {
  param([string]$Url, [string]$Name, [int]$TimeoutSec = 60)
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while ((Get-Date) -lt $deadline) {
    if (Test-HttpOk -Url $Url -TimeoutSec 3) {
      Write-Host "$Name is ready: $Url"
      return $true
    }
    Start-Sleep -Seconds 2
  }
  Write-Warning "$Name did not become ready within $TimeoutSec seconds: $Url"
  return $false
}

function Set-EnvFileValue {
  param(
    [string]$Path,
    [string]$Name,
    [string]$Value
  )
  $lines = @()
  if (Test-Path -LiteralPath $Path) {
    $lines = @(Get-Content -LiteralPath $Path)
  }
  $line = "$Name=$Value"
  $found = $false
  for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -like "$Name=*") {
      $lines[$i] = $line
      $found = $true
      break
    }
  }
  if (!$found) {
    $lines += $line
  }
  Set-Content -LiteralPath $Path -Value $lines -Encoding UTF8
}

function Ensure-BackendEnv {
  $envFile = Join-Path $BackendDir ".env"
  $example = Join-Path $BackendDir ".env.example"
  if (!(Test-Path -LiteralPath $envFile)) {
    Copy-Item -LiteralPath $example -Destination $envFile
    Write-Host "Created backend .env from .env.example"
  }

  Set-EnvFileValue -Path $envFile -Name "ASR_MODEL" -Value "tiny"
  Set-EnvFileValue -Path $envFile -Name "ASR_DEVICE" -Value "cpu"
  Set-EnvFileValue -Path $envFile -Name "ASR_COMPUTE_TYPE" -Value "int8"
  Set-EnvFileValue -Path $envFile -Name "PREVIEW_SECONDS" -Value "25"
  Set-EnvFileValue -Path $envFile -Name "YTDLP_PREFER_BROWSER_COOKIES" -Value "false"
  Set-EnvFileValue -Path $envFile -Name "YTDLP_FORMAT" -Value "bestaudio[abr<=64]/worstaudio/bestaudio/worst*[acodec!=none]/best[acodec!=none]/best"

  $envText = Get-Content -LiteralPath $envFile -Raw
  if ($envText -match "(?m)^SUB2API_API_KEY=\s*$") {
    Write-Host "Translation API key is not set in backend\.env."
    Write-Host "You can configure it later from the extension Settings page."
  }
}

function Ensure-DockerReady {
  if (!(Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Warning "Docker command was not found. Start sub2api manually, then rerun this launcher."
    return $false
  }

  & docker info *> $null
  if ($LASTEXITCODE -eq 0) {
    return $true
  }

  $dockerDesktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
  if (Test-Path -LiteralPath $dockerDesktop) {
    Write-Host "Starting Docker Desktop..."
    Start-Process -FilePath $dockerDesktop | Out-Null
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline) {
      & docker info *> $null
      if ($LASTEXITCODE -eq 0) {
        return $true
      }
      Start-Sleep -Seconds 3
    }
  }

  Write-Warning "Docker daemon is not ready. Start Docker Desktop manually if sub2api is offline."
  return $false
}

function Start-Sub2ApiIfNeeded {
  if (Test-HttpOk -Url $Sub2ApiHealthUrl -TimeoutSec 3) {
    Write-Host "sub2api is already running."
    return
  }

  if ([string]::IsNullOrWhiteSpace($Sub2ApiDir)) {
    Write-Host "XVT_SUB2API_DIR is not set; skipping optional sub2api auto-start."
    return
  }

  if (!(Test-Path -LiteralPath $Sub2ApiDir)) {
    Write-Warning "sub2api directory was not found: $Sub2ApiDir"
    return
  }

  if (!(Ensure-DockerReady)) {
    return
  }

  Write-Host "Starting sub2api with docker compose..."
  Push-Location -LiteralPath $Sub2ApiDir
  try {
    & docker compose up -d
    if ($LASTEXITCODE -ne 0) {
      throw "docker compose up -d failed."
    }
  } finally {
    Pop-Location
  }
  Wait-HttpOk -Url $Sub2ApiHealthUrl -Name "sub2api" -TimeoutSec 90 | Out-Null
}

function Start-BackendIfNeeded {
  Ensure-BackendEnv

  if (Test-HttpOk -Url $BackendHealthUrl -TimeoutSec 3) {
    Write-Host "Translator backend is already running."
    return
  }

  $python = Join-Path $BackendDir ".venv\Scripts\python.exe"
  if (!(Test-Path -LiteralPath $python)) {
    Write-Host "Creating backend virtual environment..."
    Push-Location -LiteralPath $BackendDir
    try {
      python -m venv .venv
      & $python -m pip install -r requirements.txt
    } finally {
      Pop-Location
    }
  }

  $pidFile = Join-Path $BackendDir "backend.pid"
  if (Test-Path -LiteralPath $pidFile) {
    $oldPid = Get-Content -LiteralPath $pidFile -ErrorAction SilentlyContinue
    if ($oldPid) {
      $oldProc = Get-Process -Id ([int]$oldPid) -ErrorAction SilentlyContinue
      if ($oldProc) {
        Stop-Process -Id $oldProc.Id -Force
      }
    }
  }

  Write-Host "Starting translator backend..."
  $proc = Start-Process -FilePath $python `
    -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8766") `
    -WorkingDirectory $BackendDir `
    -WindowStyle Hidden `
    -PassThru
  Set-Content -LiteralPath $pidFile -Value $proc.Id
  Wait-HttpOk -Url $BackendHealthUrl -Name "translator backend" -TimeoutSec 90 | Out-Null
}

function Open-X {
  try {
    Start-Process ("microsoft-edge:" + $XUrl)
    return
  } catch {
    Write-Host "Could not open Edge protocol directly, trying msedge.exe..."
  }

  $edgePaths = @()
  if ($env:LOCALAPPDATA) {
    $edgePaths += Join-Path $env:LOCALAPPDATA "Microsoft\Edge\Application\msedge.exe"
  }
  if (${env:ProgramFiles(x86)}) {
    $edgePaths += Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"
  }
  if ($env:ProgramFiles) {
    $edgePaths += Join-Path $env:ProgramFiles "Microsoft\Edge\Application\msedge.exe"
  }

  foreach ($edgePath in $edgePaths) {
    if (Test-Path -LiteralPath $edgePath) {
      Start-Process -FilePath $edgePath -ArgumentList $XUrl
      return
    }
  }

  Start-Process $XUrl
}

Write-Host "=== X Video Translator Launcher ==="
Start-Sub2ApiIfNeeded
Start-BackendIfNeeded
Open-X
Write-Host "Done. X is opening in Edge."
Start-Sleep -Seconds 2

[CmdletBinding()]
param(
    [switch]$Setup,
    [switch]$SetupOnly,
    [switch]$SkipModelDownload,
    [string]$Video,
    [string]$Model = 'moondream',
    [int]$Camera = 0,
    [ValidateRange(2,10)][int]$HoldSeconds = 6,
    [switch]$EnablePose,
    [string]$PosePython = '',
    [ValidateRange(1,65535)][int]$Port = 8000
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if ($Setup -or $SetupOnly) {
        if (!(Test-Path $python)) {
            if (Get-Command py -ErrorAction SilentlyContinue) { & py -3.11 -m venv .venv }
            else { & python -m venv .venv }
            if ($LASTEXITCODE) { throw 'Python environment creation failed. Install Python 3.11.' }
        }
        & $python -m pip install -r requirements.txt
        if ($LASTEXITCODE) { throw 'Python dependency installation failed.' }
        if (!$SkipModelDownload) {
            if (Get-Command ollama -ErrorAction SilentlyContinue) {
                & ollama pull $Model
                if ($LASTEXITCODE) { Write-Warning 'Model setup failed. SOS still works without VLM. Start Ollama and retry the model pull.' }
            } else { Write-Warning 'Ollama not found. SOS works, but VLM analysis will be unavailable.' }
        }
        if ($SetupOnly) { return }
    }
    if (!(Test-Path $python)) { throw 'Run .\Start-SilentSOS.ps1 -Setup once to prepare this workstation.' }
    if (!(Test-Path 'frontend\public\index.html')) { throw 'Dashboard files are missing. Extract the complete archive.' }
    $saved = @{}
    foreach ($key in @('SILENTSOS_VIDEO','SILENTSOS_CAMERA_INDEX','SILENTSOS_MODEL','SILENTSOS_ENABLE_POSE','SILENTSOS_HOLD_SECONDS','SILENTSOS_POSE_PYTHON')) { $saved[$key] = [Environment]::GetEnvironmentVariable($key,'Process') }
    try {
        if ($Video) { $env:SILENTSOS_VIDEO = (Resolve-Path -LiteralPath $Video).Path }
        else { Remove-Item Env:SILENTSOS_VIDEO -ErrorAction SilentlyContinue }
        $env:SILENTSOS_CAMERA_INDEX = [string]$Camera
        $env:SILENTSOS_MODEL = $Model
        $env:SILENTSOS_HOLD_SECONDS = [string]$HoldSeconds
        $env:SILENTSOS_ENABLE_POSE = if ($EnablePose) { '1' } else { '0' }
        if ($EnablePose -and !$PosePython) {
            $existing = Join-Path $env:USERPROFILE 'hackaton\.venv\Scripts\python.exe'
            $local = Join-Path $PSScriptRoot '.pose-venv\Scripts\python.exe'
            if (Test-Path $local) { $PosePython = $local }
            elseif (Test-Path $existing) { $PosePython = $existing }
            else { $PosePython = $python }
        }
        if ($PosePython) { $env:SILENTSOS_POSE_PYTHON = (Resolve-Path -LiteralPath $PosePython).Path }
        else { Remove-Item Env:SILENTSOS_POSE_PYTHON -ErrorAction SilentlyContinue }
        Write-Host "SilentSOS operator dashboard: http://127.0.0.1:$Port"
        Write-Host 'No Node.js, CDN or frontend build required. Press Ctrl+C to stop.'
        & $python -m uvicorn backend.main:app --host 127.0.0.1 --port $Port --workers 1
        if ($LASTEXITCODE -and $LASTEXITCODE -ne 130) { throw "Station exited with code $LASTEXITCODE." }
    } finally {
        foreach ($key in $saved.Keys) { [Environment]::SetEnvironmentVariable($key,$saved[$key],'Process') }
    }
} finally { Pop-Location }

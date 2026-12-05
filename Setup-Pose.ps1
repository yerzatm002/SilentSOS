[CmdletBinding()]
param([string]$FocoosPython = '', [switch]$Install)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (!$FocoosPython) {
        $existing = Join-Path $env:USERPROFILE 'hackaton\.venv\Scripts\python.exe'
        $local = Join-Path $PSScriptRoot '.pose-venv\Scripts\python.exe'
        if (Test-Path $local) { $FocoosPython = $local }
        elseif ($Install) {
            if (Get-Command py -ErrorAction SilentlyContinue) { & py -3.11 -m venv .pose-venv }
            else { & python -m venv .pose-venv }
            if ($LASTEXITCODE) { throw 'Focoos venv creation failed.' }
            $FocoosPython = $local
        } elseif (Test-Path $existing) { $FocoosPython = $existing }
        else { throw 'Pass -FocoosPython with your existing Focoos Python executable, or run with -Install to create a separate environment.' }
    }
    $FocoosPython = (Resolve-Path -LiteralPath $FocoosPython).Path
    if ($Install) {
        & $FocoosPython -m pip install 'focoos @ git+https://github.com/FocoosAI/focoos.git'
        if ($LASTEXITCODE) { throw 'Focoos installation failed. The original gesture pipeline can still run.' }
    }
    $oldCuda = $env:CUDA_VISIBLE_DEVICES
    try {
        $env:CUDA_VISIBLE_DEVICES = '-1'
        & $FocoosPython backend\pose_worker.py --setup
        if ($LASTEXITCODE) { throw 'RTMO setup failed. Review the error above. SOS remains usable without pose mode.' }
    } finally { $env:CUDA_VISIBLE_DEVICES = $oldCuda }
    Write-Host 'RTMO weights prepared. Start SilentSOS with:'
    Write-Host "powershell -ExecutionPolicy Bypass -File .\Start-SilentSOS.ps1 -EnablePose -PosePython `"$FocoosPython`""
} finally { Pop-Location }

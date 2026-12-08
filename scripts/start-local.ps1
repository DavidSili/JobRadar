$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root '.local-logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null

try {
    $python = Join-Path $root '.venv\Scripts\python.exe'
    $manage = Join-Path $root 'manage.py'
    $sass = Join-Path $root 'node_modules\sass\sass.js'
    $node = (Get-Command node.exe).Source
    $env:JOBRADAR_SQLITE = '1'

    $watcher = Get-CimInstance Win32_Process -Filter "Name = 'node.exe'" |
        Where-Object { $_.CommandLine -like "*$sass*" -and $_.CommandLine -like '*--watch*' }
    if (-not $watcher) {
        Start-Process -FilePath $node -ArgumentList @(
            ('"{0}"' -f $sass), '--watch', '--embed-sources', 'scss:apps/jobs/static/jobradar'
        ) -WorkingDirectory $root -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $logDir 'sass.out.log') `
            -RedirectStandardError (Join-Path $logDir 'sass.err.log')
    }

    if (-not (Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue)) {
        Start-Process -FilePath $python -ArgumentList @(
            ('"{0}"' -f $manage), 'runserver', '127.0.0.1:8766', '--noreload'
        ) -WorkingDirectory $root -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $logDir 'django.out.log') `
            -RedirectStandardError (Join-Path $logDir 'django.err.log')
    }
} catch {
    Add-Content -LiteralPath (Join-Path $logDir 'startup.log') -Value "$(Get-Date -Format o) $_"
    throw
}

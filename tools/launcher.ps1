$ErrorActionPreference = "Continue"
$inv = $MyInvocation.MyCommand.Path
if (-not $inv) { $inv = $PSCommandPath }
$toolsDir = Split-Path -Parent $inv
$packDir = Split-Path -Parent $toolsDir

$hostExe = $null

# 1) Python bundled with this package (works without installing anything)
$bundled = Join-Path $packDir "python\python.exe"
try {
    if ([System.IO.File]::Exists($bundled)) {
        if ([System.IO.FileInfo]::new($bundled).Length -gt 10000) { $hostExe = $bundled }
    }
} catch { }

# 2) Fallback: look for a system Python 3
if (-not $hostExe) {
    $cands = @()
    try { $cands += (Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source) } catch { }
    foreach ($v in @("314","313","312","311","310","39")) {
        $cands += "$env:LOCALAPPDATA\Programs\Python\Python$v\python.exe"
        $cands += "C:\Python$v\python.exe"
        $cands += "$env:ProgramFiles\Python$v\python.exe"
    }
    foreach ($c in $cands) {
        if (-not $c) { continue }
        try {
            if (-not [System.IO.File]::Exists($c)) { continue }
            if ([System.IO.FileInfo]::new($c).Length -lt 10000) { continue }
            $out = & $c -c "import sys;print(sys.version_info[0])" 2>$null
            if ("$out".Trim() -eq "3") { $hostExe = $c; break }
        } catch { continue }
    }
}

if (-not $hostExe) {
    Write-Host ""
    Write-Host "  [!] Python not found." -ForegroundColor Yellow
    Write-Host "      The 'python' folder in this package seems to be missing."
    Write-Host "      Please unzip the package again and keep all files together."
    Write-Host ""
    Read-Host "Press Enter to exit" | Out-Null
    return
}

$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"
Set-Location -LiteralPath $packDir

& $hostExe (Join-Path $packDir "vrc_play.py") @args
Write-Host ""
Write-Host "Server stopped. Press Enter to close"
Read-Host | Out-Null
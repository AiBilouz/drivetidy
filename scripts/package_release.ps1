# Build DriveTidy Windows x64 Setup installer, Portable ZIP, and SHA256SUMS.txt into release/
param(
    [string]$Version = "2.1.0"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$DistSrc  = Join-Path $RepoRoot "DriveTidy"
$Release  = Join-Path $RepoRoot "release"
$IssFile  = Join-Path $PSScriptRoot "drivetidy.iss"

if (-not (Test-Path (Join-Path $DistSrc "DriveTidy.exe"))) {
    throw "DriveTidy.exe not found in $DistSrc"
}
if (-not (Test-Path (Join-Path $DistSrc "runtime\python.exe"))) {
    throw "Bundled runtime not found in $DistSrc\runtime"
}

New-Item -ItemType Directory -Force -Path $Release | Out-Null

# 1. Build Windows Setup Installer via Inno Setup
$iscc = Get-Command iscc -ErrorAction SilentlyContinue
if (-not $iscc) {
    throw "Inno Setup Compiler (iscc) was not found on PATH."
}
Write-Host "Building DriveTidy-$Version-Setup-x64.exe with Inno Setup..." -ForegroundColor Cyan
& $iscc.Source $IssFile
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup failed with exit code $LASTEXITCODE"
}

# 2. Build clean Portable ZIP (excluding __pycache__ and *.pyc) via 7-Zip
$sevenZip = Get-Command 7z -ErrorAction SilentlyContinue
if (-not $sevenZip) {
    throw "7-Zip (7z) was not found on PATH."
}
$zipPath = Join-Path $Release "DriveTidy-$Version-Portable-x64.zip"
if (Test-Path $zipPath) {
    Remove-Item -Force $zipPath
}
Write-Host "Building DriveTidy-$Version-Portable-x64.zip with 7-Zip..." -ForegroundColor Cyan
Push-Location $RepoRoot
try {
    & $sevenZip.Source a -tzip -mx=7 $zipPath "DriveTidy\*" "-xr!__pycache__" "-xr!*.pyc" "-xr!*.pyo"
    if ($LASTEXITCODE -ne 0) {
        throw "7-Zip failed with exit code $LASTEXITCODE"
    }
} finally {
    Pop-Location
}

# 3. Generate SHA256SUMS.txt matching ForgeDeck format
$setupName = "DriveTidy-$Version-Setup-x64.exe"
$portName  = "DriveTidy-$Version-Portable-x64.zip"
$setupFile = Join-Path $Release $setupName
$portFile  = Join-Path $Release $portName

$lines = @()
foreach ($name in @($setupName, $portName)) {
    $full = Join-Path $Release $name
    $hash = (Get-FileHash -Algorithm SHA256 -Path $full).Hash.ToLowerInvariant()
    $lines += "$hash  $name"
}
$shaFile = Join-Path $Release "SHA256SUMS.txt"
[System.IO.File]::WriteAllText($shaFile, ($lines -join "`n") + "`n", (New-Object System.Text.UTF8Encoding($false)))

Write-Host "`nRelease artifacts ready in ${Release}:" -ForegroundColor Green
Get-ChildItem $Release | Select-Object Name, @{Name='SizeMB';Expression={[math]::Round($_.Length / 1MB, 2)}} | Format-Table -AutoSize
Get-Content $shaFile

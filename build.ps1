param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host '==> Running syntax check and unit tests...'
$pyFiles = Get-ChildItem -Recurse -Filter *.py | Where-Object { $_.FullName -notmatch '\\(build|dist|__pycache__|\.venv|venv)\\' } | ForEach-Object { $_.FullName }
python -m pyflakes @pyFiles
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host '==> Building LumaKeys.exe via PyInstaller...'
if (Test-Path dist) { Remove-Item dist -Recurse -Force }
if (Test-Path build) { Remove-Item build -Recurse -Force }

python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name LumaKeys `
    --icon lumakeys.ico `
    --add-data "lumakeys.ico;." `
    --add-data "app.ico;." `
    --add-data "app_32.png;." `
    --add-data "profiles.json;." `
    main.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

try {
    Copy-Item "dist\LumaKeys.exe" "LumaKeys.exe" -Force -ErrorAction Stop
} catch {
    Write-Warning "Could not overwrite .\LumaKeys.exe (file is in use). Fresh build is in dist\LumaKeys.exe."
}

if (-not $SkipInstaller) {
    $iscc = @(
        (Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    ) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

    if (-not $iscc) {
        throw "Inno Setup compiler (ISCC.exe) not found. Install JRSoftware.InnoSetup or pass -SkipInstaller."
    }

    Write-Host "==> Building Windows installer via $iscc..."
    & $iscc "installer\LumaKeys.iss"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host '==> Generating SHA256SUMS.txt...'
$artifacts = Get-ChildItem -Path dist -Filter *.exe | Sort-Object Name
$lines = foreach ($file in $artifacts) {
    $hash = (Get-FileHash -Path $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $($file.Name)"
}
$lines | Set-Content -Path "dist\SHA256SUMS.txt" -Encoding ASCII
Get-Content "dist\SHA256SUMS.txt"

# Build the Windows installer (Inno Setup) and a portable ZIP from dist\CrispClip By FastAli.
$ErrorActionPreference = "Stop"

$version = (python -c "import crispclip; print(crispclip.VERSION)").Trim()
$name = "CrispClip-Windows"  # fixed name: the website and updater link to it
New-Item -ItemType Directory -Force release | Out-Null

Compress-Archive -Path "dist\CrispClip By FastAli" -DestinationPath "release\$name-Portable.zip" -Force

$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) {
    choco install innosetup --no-progress -y | Out-Null
}
if (-not (Test-Path $iscc)) { throw "Inno Setup (ISCC.exe) not found" }

$env:CRISPCLIP_VERSION = $version
& $iscc "packaging\installer.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Move-Item "dist\$name-Setup.exe" "release\" -Force
Get-ChildItem release

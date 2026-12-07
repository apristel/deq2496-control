$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    py -3 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the build environment." }
}
& $python -m pip install -q -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw "Could not install build dependencies." }
& $python -m PyInstaller --noconfirm --clean --windowed --name DEQ2496Control `
    --add-data "assets;assets" --add-data "docs;docs" `
    --add-data "deqctl/web;deqctl/web" --collect-submodules rtmidi `
    DEQ2496Control.py
if ($LASTEXITCODE -ne 0) { throw "Could not build DEQ2496 Control." }

Write-Host "Built dist\DEQ2496Control\DEQ2496Control.exe"

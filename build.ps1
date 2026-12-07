# Builds a stand-alone Windows app into dist\DEQ2496Control\DEQ2496Control.exe
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv\Scripts\python.exe)) { py -3 -m venv .venv }
.venv\Scripts\python -m pip install -q -r requirements.txt pyinstaller
.venv\Scripts\python -m PyInstaller --noconfirm --clean --windowed --name DEQ2496Control `
  --add-data "assets;assets" --add-data "docs;docs" `
  --collect-submodules rtmidi `
  DEQ2496Control.py
Write-Host "Built: dist\DEQ2496Control\DEQ2496Control.exe"

# Build the ela CLI, ela desktop, and the Windows installer.
# Requirements: Python 3.13 venv (.venv-desktop) with PyInstaller + pyloid,
# and Inno Setup 6 (ISCC.exe). Run from the repository root:
#   pwsh -File packaging\build.ps1 [-SkipApps]

param(
  [switch]$SkipApps,
  [string]$InnoCompiler = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv-desktop\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "missing .venv-desktop Python: $python" }

if (-not $SkipApps) {
  Write-Host "[1/4] Rendering SVG logo -> ICO/PNG"
  & $python packaging\make_icon.py

  Write-Host "[2/4] Building ela.exe (CLI)"
  & $python -m PyInstaller --noconfirm --clean --onefile --console `
    --name ela --icon ela\assets\ela.ico --paths . `
    --exclude-module pyloid --exclude-module PySide6 --exclude-module shiboken6 `
    --exclude-module PyQt5 --exclude-module PyQt6 `
    --distpath dist --workpath build\cli packaging\cli_entry.py

  Write-Host "[3/4] Building ela-desktop.exe (desktop)"
  & $python -m PyInstaller --noconfirm --clean --windowed `
    --name ela-desktop --icon ela\assets\ela.ico --paths . `
    --add-data "ela\assets;ela\assets" `
    --add-data "ela\desktop\web;ela\desktop\web" `
    --collect-all pyloid --collect-all tiktoken `
    --hidden-import PySide6.QtWebEngineWidgets `
    --hidden-import PySide6.QtWebEngineCore `
    --hidden-import PySide6.QtWebChannel `
    --hidden-import PySide6.QtSvg `
    --hidden-import PySide6.QtNetwork `
    --hidden-import PySide6.QtPrintSupport `
    --hidden-import PySide6.QtPositioning `
    --hidden-import PySide6.QtOpenGL `
    --hidden-import PySide6.QtQuick `
    --hidden-import PySide6.QtQml `
    --hidden-import PySide6.QtWidgets `
    --hidden-import PySide6.QtCore `
    --hidden-import PySide6.QtGui `
    --distpath dist --workpath build\desktop packaging\desktop_entry.py
}

if (-not $InnoCompiler) {
  $candidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
  )
  $InnoCompiler = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $InnoCompiler -or -not (Test-Path $InnoCompiler)) {
  throw "ISCC.exe not found. Install Inno Setup 6: winget install JRSoftware.InnoSetup"
}

Write-Host "[4/4] Compiling installer with $InnoCompiler"
& $InnoCompiler packaging\ela.iss
Write-Host "Done. Installer: dist\installer\ela-setup-0.1.0.exe"

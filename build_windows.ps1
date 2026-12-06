param([string]$Python = "python")

$ErrorActionPreference = "Stop"

Push-Location -LiteralPath $PSScriptRoot
try {
    $icon = Join-Path $PSScriptRoot "assets/database-viewer.ico"
    $logo = Join-Path $PSScriptRoot "assets/database-viewer.png"
    & $Python -B -m PyInstaller `
        --noconfirm `
        --onefile `
        --windowed `
        --name "Database-Viewer-Windows-x64" `
        --icon $icon `
        --version-file (Join-Path $PSScriptRoot "windows_version.txt") `
        --add-data "${icon}:assets" `
        --add-data "${logo}:assets" `
        --workpath ".build" `
        --specpath ".build" `
        --distpath "dist" `
        (Join-Path $PSScriptRoot "viewer.py")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE." }
} finally {
    Pop-Location
}

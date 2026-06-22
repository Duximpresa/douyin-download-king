param(
    [string]$Version = "0.2.0"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$PythonPrefix = (python -c "import sys; print(sys.prefix)").Trim()
$PythonLibraryBin = Join-Path $PythonPrefix "Library\bin"
if (Test-Path $PythonLibraryBin) {
    $env:PATH = "$PythonLibraryBin;$env:PATH"
}

function Remove-PackageItem {
    param([Parameter(Mandatory=$true)][string]$Path)
    if (Test-Path $Path) {
        Remove-Item -LiteralPath $Path -Recurse -Force
    }
}

function Optimize-QtPackage {
    param([Parameter(Mandatory=$true)][string]$PackageDir)
    $PySideDir = Join-Path $PackageDir "_internal\PySide6"
    if (-not (Test-Path $PySideDir)) { return }
    Remove-PackageItem (Join-Path $PySideDir "translations")
    Remove-PackageItem (Join-Path $PySideDir "opengl32sw.dll")
    Remove-PackageItem (Join-Path $PySideDir "Qt6Quick.dll")
    Remove-PackageItem (Join-Path $PySideDir "Qt6Qml.dll")
    Remove-PackageItem (Join-Path $PySideDir "Qt6QmlMeta.dll")
    Remove-PackageItem (Join-Path $PySideDir "Qt6QmlModels.dll")
    Remove-PackageItem (Join-Path $PySideDir "Qt6QmlWorkerScript.dll")
    Remove-PackageItem (Join-Path $PySideDir "Qt6Pdf.dll")
    $Platforms = Join-Path $PySideDir "plugins\platforms"
    if (Test-Path $Platforms) {
        Get-ChildItem -LiteralPath $Platforms -File |
            Where-Object { $_.Name -ne "qwindows.dll" } |
            Remove-Item -Force
    }
}

python -m pytest
python -m compileall -q main.py douyin_download_king tests
python -m PyInstaller --noconfirm --clean DouyinDownloadKing.spec

$BuiltExe = Join-Path $Root "dist\DouyinDownloadKing\DouyinDownloadKing.exe"
if (-not (Test-Path $BuiltExe)) {
    throw "Missing built executable: $BuiltExe"
}
$Process = Start-Process -FilePath $BuiltExe -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 5
if ($Process.HasExited) {
    throw "Executable smoke test failed with exit code $($Process.ExitCode)"
}
Stop-Process -Id $Process.Id -Force

$PackageName = "DouyinDownloadKing-v$Version-Windows-x64"
$PackageDir = Join-Path $Root "release\$PackageName"
$Archive = Join-Path $Root "release\$PackageName.zip"
Remove-PackageItem $PackageDir
if (Test-Path $Archive) { Remove-Item -LiteralPath $Archive -Force }
New-Item -ItemType Directory -Force $PackageDir | Out-Null
Copy-Item "dist\DouyinDownloadKing\*" $PackageDir -Recurse
Optimize-QtPackage $PackageDir
Copy-Item "README.md","THIRD_PARTY_NOTICES.md" $PackageDir
New-Item -ItemType Directory -Force `
    (Join-Path $PackageDir "config"), `
    (Join-Path $PackageDir "downloads"), `
    (Join-Path $PackageDir "data") | Out-Null
Compress-Archive -Path "$PackageDir\*" -DestinationPath $Archive -CompressionLevel Optimal
$Hash = (Get-FileHash -Algorithm SHA256 $Archive).Hash
Write-Host "Release created: $Archive"
Write-Host "SHA256: $Hash"

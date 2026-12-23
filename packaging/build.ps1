# Run from a PowerShell prompt on the development machine only.
$ErrorActionPreference = 'Stop'
$previousPythonPath = $env:PYTHONPATH
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $python = (Resolve-Path '.venv\Scripts\python.exe').Path
    if (Test-Path '.local\build-tools\PyInstaller') {
        $env:PYTHONPATH = (Resolve-Path '.local\build-tools').Path
    }
    if (!(Test-Path '.local\audio\00.wav') -or !(Test-Path '.local\audio\04.wav')) {
        & $python -X utf8 -m bench.prepare
        if ($LASTEXITCODE) { throw 'Could not generate the synthetic examples' }
    }
    & $python -X utf8 packaging/make_icon.py
    if ($LASTEXITCODE) { throw 'Could not build the icon' }
    & $python -X utf8 -m PyInstaller --noconfirm --distpath build/payload --workpath build/pyinstaller packaging/assistant.spec
    if ($LASTEXITCODE) { throw 'Could not freeze the Windows app' }
    & $python -X utf8 -u packaging/bundle.py
    if ($LASTEXITCODE) { throw 'Could not package the offline archive' }
    # Refresh the compiled catalog only for an existing shortcut to this build.
    $link = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Реплика.lnk'
    if (Test-Path -LiteralPath $link) {
        $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
        if ($shortcut.TargetPath -eq (Join-Path $env:LOCALAPPDATA 'Replika\QuickStart.exe') -and
            $shortcut.Arguments -eq ('"' + (Resolve-Path 'dist\Реплика.exe').Path + '"')) {
            & "$PSScriptRoot\install-shortcut.ps1"
        }
    }
}
finally {
    $env:PYTHONPATH = $previousPythonPath
    Pop-Location
}

# Optional fast shortcut on the build machine. The offline EXE is still standalone.
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $package = (Resolve-Path 'dist\Реплика.exe').Path
    $folder = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Replika'
    $launcher = Join-Path $folder 'QuickStart.exe'
    $link = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Реплика.lnk'
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    if ((Test-Path -LiteralPath $link) -and $shortcut.TargetPath -notin @($package, $launcher)) {
        throw 'An unrelated shortcut already uses this name'
    }
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /define:QUICK_START '/resource:build\catalog.tsv,Catalog' /win32icon:build\Replika.ico /r:System.IO.Compression.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /out:build\QuickStart.exe packaging\Launcher.cs
    if ($LASTEXITCODE) { throw 'Could not build the desktop launcher' }
    [void][IO.Directory]::CreateDirectory($folder)
    Copy-Item -LiteralPath build\QuickStart.exe -Destination $launcher
    $shortcut.TargetPath = $launcher
    $shortcut.Arguments = '"' + $package + '"'
    $shortcut.IconLocation = "$launcher,0"
    $shortcut.WorkingDirectory = $folder
    $shortcut.Description = 'Реплика 0.5.2 — помощник для собеседований'
    $shortcut.WindowStyle = 1
    $shortcut.Save()
}
finally {
    Pop-Location
}

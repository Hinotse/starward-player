param([string]$Version = '', [string]$Python = 'python')

$ErrorActionPreference = 'Stop'
$appFolder = $PSScriptRoot
$compilerPath = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not $Version) { $Version = (Get-Content -LiteralPath (Join-Path $appFolder 'VERSION') -Raw).Trim() }
if ($Version -notmatch '^(\d+)\.(\d+)\.(\d+)(?:-[0-9A-Za-z.-]+)?$') { throw 'Use a semantic version such as 0.1.0.' }
$assemblyVersion = "$($Matches[1]).$($Matches[2]).$($Matches[3]).0"
$buildFolder = Join-Path $appFolder '.artifacts\build'
New-Item -ItemType Directory -Path $buildFolder -Force | Out-Null
$assemblyInfo = Join-Path $buildFolder 'AssemblyInfo.cs'
$attributes = @"
using System.Reflection;
[assembly: AssemblyTitle("Starward Player")]
[assembly: AssemblyProduct("Starward Player")]
[assembly: AssemblyDescription("Starward custom music player extension")]
[assembly: AssemblyVersion("$assemblyVersion")]
[assembly: AssemblyFileVersion("$assemblyVersion")]
[assembly: AssemblyInformationalVersion("$Version")]
"@
[IO.File]::WriteAllText($assemblyInfo, $attributes, (New-Object Text.UTF8Encoding($false)))
& $compilerPath /nologo /target:winexe /platform:x64 "/win32icon:$(Join-Path $appFolder 'assets\app-icon.ico')" /reference:System.Web.Extensions.dll /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll "/out:$(Join-Path $appFolder 'StarwardPlayer.Updater.exe')" (Join-Path $appFolder 'UpdateHelper.cs') $assemblyInfo
if ($LASTEXITCODE -ne 0) { throw 'The update helper could not be built.' }
& $compilerPath /nologo /target:winexe /platform:x64 "/win32icon:$(Join-Path $appFolder 'assets\app-icon.ico')" /reference:System.Windows.Forms.dll /reference:System.Web.Extensions.dll "/out:$(Join-Path $appFolder 'StarwardWithBGM.exe')" (Join-Path $appFolder 'GameLauncher.cs') $assemblyInfo
if ($LASTEXITCODE -ne 0) { throw 'The embedded game launcher could not be built.' }

$buildPython = Join-Path $appFolder '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $buildPython)) {
    & $Python -m venv (Join-Path $appFolder '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the standalone build environment.' }
}
& $buildPython -c "import importlib.metadata as m; assert m.version('pygame-ce') == '2.5.8'; assert m.version('PyInstaller') == '6.22.3'" 2>$null
if ($LASTEXITCODE -ne 0) {
    & $buildPython -m pip install --only-binary=:all: -r (Join-Path $appFolder 'requirements-build.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the standalone build dependencies.' }
}
$licenses = Join-Path $buildFolder 'BUNDLED-LICENSES.txt'
& $buildPython (Join-Path $appFolder 'bundle_licenses.py') $licenses
if ($LASTEXITCODE -ne 0) { throw 'Could not collect the bundled runtime licenses.' }
$versionInfo = Join-Path $buildFolder 'version_info.txt'
$versionTuple = $assemblyVersion.Replace('.', ', ')
$versionData = @"
VSVersionInfo(ffi=FixedFileInfo(filevers=($versionTuple), prodvers=($versionTuple), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)), kids=[StringFileInfo([StringTable('040904B0', [StringStruct('CompanyName', 'Hinotse'), StringStruct('FileDescription', 'Starward Player'), StringStruct('ProductName', 'Starward Player'), StringStruct('FileVersion', '$Version'), StringStruct('ProductVersion', '$Version')])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"@
[IO.File]::WriteAllText($versionInfo, $versionData, (New-Object Text.UTF8Encoding($false)))
$buildLog = Join-Path $buildFolder 'pyinstaller.log'
$previousErrorPreference = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& $buildPython -m PyInstaller --noconfirm --onefile --windowed --noupx --name StarwardPlayer --icon (Join-Path $appFolder 'assets\app-icon.ico') --distpath (Join-Path $buildFolder 'dist') --workpath (Join-Path $buildFolder 'pyinstaller') --specpath $buildFolder --additional-hooks-dir (Join-Path $appFolder 'build_hooks') --version-file $versionInfo --add-data "$(Join-Path $appFolder 'VERSION'):." --add-data "$(Join-Path $appFolder 'StarwardPlayer.Updater.exe'):." --add-data "$(Join-Path $appFolder 'StarwardWithBGM.exe'):." --add-data "$(Join-Path $appFolder 'LaunchStarward.bat'):." --add-data "$(Join-Path $appFolder 'THIRD_PARTY_NOTICES.txt'):." --add-data "${licenses}:." --add-data "$(Join-Path $appFolder 'assets\app-icon.ico'):assets" --add-data "$(Join-Path $appFolder 'assets\app-icon-64.png'):assets" --exclude-module pefile --exclude-module capstone --exclude-module pygame.tests --exclude-module pygame.font --exclude-module pygame.freetype --exclude-module pygame._freetype --exclude-module pygame.image --exclude-module pygame.imageext --exclude-module pygame.midi --exclude-module pygame.pypm --exclude-module pygame.camera --exclude-module pygame._camera --exclude-module pygame._camera_opencv --exclude-module pygame.gfxdraw (Join-Path $appFolder 'bootstrap.py') *> $buildLog
$buildResult = $LASTEXITCODE
$ErrorActionPreference = $previousErrorPreference
if ($buildResult -ne 0) { Get-Content -LiteralPath $buildLog -Tail 40; throw 'The standalone application could not be built.' }
Copy-Item -LiteralPath (Join-Path $buildFolder 'dist\StarwardPlayer.exe') -Destination (Join-Path $appFolder 'StarwardPlayer.exe') -Force
& $compilerPath /nologo /target:exe /platform:x64 "/win32icon:$(Join-Path $appFolder 'assets\app-icon.ico')" "/out:$(Join-Path $appFolder 'StarwardPlayer.Diagnostics.exe')" (Join-Path $appFolder 'DiagnosticsHost.cs') $assemblyInfo
if ($LASTEXITCODE -ne 0) { throw 'The diagnostic launcher could not be built.' }
Write-Output "Built $(Join-Path $appFolder 'StarwardPlayer.exe')"

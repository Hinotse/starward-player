param([string]$Version = '')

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

& $compilerPath /nologo /target:winexe /platform:x64 "/out:$(Join-Path $appFolder 'StarwardPlayer.exe')" (Join-Path $appFolder 'Host.cs') $assemblyInfo
if ($LASTEXITCODE -ne 0) { throw 'The launcher could not be built.' }
& $compilerPath /nologo /target:exe /platform:x64 "/out:$(Join-Path $appFolder 'StarwardPlayer.Diagnostics.exe')" (Join-Path $appFolder 'Host.cs') $assemblyInfo
if ($LASTEXITCODE -ne 0) { throw 'The diagnostic launcher could not be built.' }
& $compilerPath /nologo /target:winexe /platform:x64 /reference:System.Windows.Forms.dll "/out:$(Join-Path $appFolder 'StarwardWithBGM.exe')" (Join-Path $appFolder 'GameLauncher.cs') $assemblyInfo
if ($LASTEXITCODE -ne 0) { throw 'The game companion launcher could not be built.' }
& $compilerPath /nologo /target:winexe /platform:x64 /reference:System.Web.Extensions.dll /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll "/out:$(Join-Path $appFolder 'StarwardPlayer.Updater.exe')" (Join-Path $appFolder 'UpdateHelper.cs') $assemblyInfo
if ($LASTEXITCODE -ne 0) { throw 'The update helper could not be built.' }
Write-Output "Built $(Join-Path $appFolder 'StarwardPlayer.exe')"

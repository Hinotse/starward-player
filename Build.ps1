$ErrorActionPreference = 'Stop'
$appFolder = $PSScriptRoot
$compilerPath = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'

& $compilerPath /nologo /target:winexe /platform:x64 "/out:$(Join-Path $appFolder 'StarwardPlayer.exe')" (Join-Path $appFolder 'Host.cs')
if ($LASTEXITCODE -ne 0) { throw 'The launcher could not be built.' }
& $compilerPath /nologo /target:exe /platform:x64 "/out:$(Join-Path $appFolder 'StarwardPlayer.Diagnostics.exe')" (Join-Path $appFolder 'Host.cs')
if ($LASTEXITCODE -ne 0) { throw 'The diagnostic launcher could not be built.' }
& $compilerPath /nologo /target:winexe /platform:x64 /reference:System.Windows.Forms.dll "/out:$(Join-Path $appFolder 'StarwardWithBGM.exe')" (Join-Path $appFolder 'GameLauncher.cs')
if ($LASTEXITCODE -ne 0) { throw 'The game companion launcher could not be built.' }
Write-Output "Built $(Join-Path $appFolder 'StarwardPlayer.exe')"

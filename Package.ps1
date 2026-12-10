param([string]$Version = '')

$ErrorActionPreference = 'Stop'
$appFolder = $PSScriptRoot
if (-not $Version) { $Version = (Get-Content -LiteralPath (Join-Path $appFolder 'VERSION') -Raw).Trim() }
if ($Version -notmatch '^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$') { throw 'Use a semantic version such as 0.1.0.' }
if ($Version -ne (Get-Content -LiteralPath (Join-Path $appFolder 'VERSION') -Raw).Trim()) { throw 'Update the VERSION file before packaging that version.' }
$dirty = @(git -C $appFolder status --porcelain)
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the source checkout.' }
if ($dirty.Count) { throw 'Commit source changes before creating a release package.' }
$commit = (git -C $appFolder rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Could not identify the source commit.' }

& (Join-Path $appFolder 'Build.ps1') -Version $Version

$packageName = "StarwardPlayer-v$Version-win-x64"
$artifactFolder = Join-Path $appFolder '.artifacts'
$stageRoot = Join-Path $artifactFolder ('staging\' + [Guid]::NewGuid().ToString('N'))
$packageFolder = Join-Path $stageRoot $packageName
$releaseFolder = Join-Path $artifactFolder 'releases'
New-Item -ItemType Directory -Path $packageFolder -Force | Out-Null
New-Item -ItemType Directory -Path $releaseFolder -Force | Out-Null

# Explicit list: personal settings, music and original program files never enter
# this package. GameLauncher.cs is used by the existing installation script.
$files = @(
    'StarwardPlayer.exe','StarwardPlayer.Diagnostics.exe','StarwardWithBGM.exe','StarwardPlayer.Updater.exe',
    'Install.ps1','GameLauncher.cs','LaunchStarward.bat','bootstrap.py','modern_ui.py','player_extension.py','app_paths.py','player_core.py','native_drop.py',
    'automatic_flow.py','battle_music.py','training_flow.py','state_source.py','runtime_inspector.py',
    'outcome_observer.py','result_gate.py','game_lifecycle.py','update_service.py',
    'integration_checks.py','diagnostic_audio.py','ui_checks.py','README.md','NOTICE.txt','USAGE.txt',
    'INSTALL.txt','VERSION','THIRD_PARTY_NOTICES.txt','BUNDLED-LICENSES.txt'
)
$entries = @()
foreach ($name in $files) {
    $source = Join-Path $appFolder $name
    if ($name -eq 'BUNDLED-LICENSES.txt') { $source = Join-Path $appFolder '.artifacts\build\BUNDLED-LICENSES.txt' }
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "Missing release file: $name" }
    Copy-Item -LiteralPath $source -Destination (Join-Path $packageFolder $name)
    $entries += [ordered]@{ path = $name; sha256 = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant() }
}
$manifest = [ordered]@{
    product = 'Starward Player'
    version = $Version
    platform = 'windows-x64'
    source_commit = $commit
    standalone = $true
    required_runtime = 'None. CPython, Tcl/Tk and pygame-ce are bundled in the application.'
    files = $entries
}
[IO.File]::WriteAllText((Join-Path $packageFolder 'release-manifest.json'), ($manifest | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
$zipPath = Join-Path $releaseFolder ($packageName + '.zip')
if ((Get-Item -LiteralPath (Join-Path $packageFolder 'StarwardPlayer.exe')).Length -gt 16777216) { throw 'The executable exceeds the v0.2 updater compatibility limit.' }
Compress-Archive -LiteralPath $packageFolder -DestinationPath $zipPath -CompressionLevel Optimal -Force
$checksum = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
$checksumPath = Join-Path $releaseFolder 'SHA256SUMS.txt'
[IO.File]::WriteAllText($checksumPath, "$checksum  $packageName.zip`n", (New-Object Text.UTF8Encoding($false)))
Write-Output "Release package: $zipPath"
Write-Output "SHA-256: $checksum"

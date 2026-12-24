param([string]$Version = '', [string]$OutputDirectory = '')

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
$releaseFolder = if ($OutputDirectory) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory) } else { Join-Path $artifactFolder 'releases' }
New-Item -ItemType Directory -Path $releaseFolder -Force | Out-Null
$executable = Join-Path $appFolder 'StarwardPlayer.exe'
if ((Get-Item -LiteralPath $executable).Length -gt 16777216) { throw 'The executable exceeds the older updater compatibility limit.' }
$download = Join-Path $releaseFolder 'StarwardPlayer.exe'
Copy-Item -LiteralPath $executable -Destination $download -Force
$checksums = @("$((Get-FileHash -LiteralPath $download).Hash.ToLowerInvariant())  StarwardPlayer.exe")

# Compatibility transport only: existing updaters require these old filenames.
# The normal public download is the single StarwardPlayer.exe above.
$stageRoot = Join-Path $artifactFolder ('staging\' + [Guid]::NewGuid().ToString('N'))
$packageFolder = Join-Path $stageRoot $packageName
New-Item -ItemType Directory -Path $packageFolder -Force | Out-Null
$files = @('StarwardPlayer.exe','StarwardWithBGM.exe','StarwardPlayer.Updater.exe','VERSION','bootstrap.py','modern_ui.py','update_service.py')
$entries = @()
foreach ($name in $files) {
    $source = Join-Path $appFolder $name
    Copy-Item -LiteralPath $source -Destination (Join-Path $packageFolder $name)
    $entries += [ordered]@{ path = $name; sha256 = (Get-FileHash -LiteralPath $source).Hash.ToLowerInvariant() }
}
$manifest = [ordered]@{ product='Starward Player'; version=$Version; platform='windows-x64'; source_commit=$commit; package_format=1; standalone=$true; files=$entries }
[IO.File]::WriteAllText((Join-Path $packageFolder 'release-manifest.json'), ($manifest | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
$zipName = $packageName + '.zip'
$zipPath = Join-Path $releaseFolder $zipName
Compress-Archive -LiteralPath $packageFolder -DestinationPath $zipPath -CompressionLevel Optimal -Force
$checksums += "$((Get-FileHash -LiteralPath $zipPath).Hash.ToLowerInvariant())  $zipName"
[IO.File]::WriteAllText((Join-Path $releaseFolder 'SHA256SUMS.txt'), (($checksums -join "`n")+"`n"), (New-Object Text.UTF8Encoding($false)))
Write-Output "Single executable: $download"
Write-Output "Compatibility update package: $zipPath"

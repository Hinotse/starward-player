param([string]$Destination = 'C:\SteamLibrary\steamapps\common\StarWings\NEW_SWplayer')

$ErrorActionPreference = 'Stop'
$sourceFolder = $PSScriptRoot
$destinationFolder = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination).TrimEnd('\')
if ($destinationFolder -eq $sourceFolder.TrimEnd('\')) { throw 'Choose a destination different from the extracted release folder.' }
New-Item -ItemType Directory -Path $destinationFolder -Force | Out-Null
$mainName = if ((Test-Path -LiteralPath (Join-Path $destinationFolder 'NEW_SWplayer.exe')) -or (Split-Path -Leaf $destinationFolder) -eq 'NEW_SWplayer') { 'NEW_SWplayer.exe' } else { 'StarwardPlayer.exe' }
$mainPath = Join-Path $destinationFolder $mainName
foreach ($process in (Get-Process -Name NEW_SWplayer,StarwardPlayer,StarwardWithBGM -ErrorAction SilentlyContinue)) {
    if ($process.Path -and (Split-Path -Parent $process.Path) -eq $destinationFolder) { throw 'Close Starward Player and its game companion launcher before installing.' }
}
$backupFolder = Join-Path $destinationFolder ('profile\updates\manual-install-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $backupFolder -Force | Out-Null
$profileFolder = Join-Path $destinationFolder 'profile'
New-Item -ItemType Directory -Path $profileFolder -Force | Out-Null
$sourceExe = Join-Path $sourceFolder 'StarwardPlayer.exe'
if (-not (Test-Path -LiteralPath $sourceExe)) { throw 'Build StarwardPlayer.exe first.' }
if (Test-Path -LiteralPath $mainPath) { Copy-Item -LiteralPath $mainPath -Destination (Join-Path $backupFolder $mainName) }
$profilePath = Join-Path $profileFolder 'new_swplayer_config.json'
if (Test-Path -LiteralPath $profilePath) { Copy-Item -LiteralPath $profilePath -Destination (Join-Path $backupFolder 'settings.backup.json') }
# Optional settings-only migration from the legacy application. This is not a
# runtime dependency: a fresh standalone installation needs no legacy files.
$legacyConfig = Join-Path $destinationFolder '_internal\new_swplayer_config.json'
if (-not (Test-Path -LiteralPath $profilePath) -and (Test-Path -LiteralPath $legacyConfig)) {
    $config = Get-Content -LiteralPath $legacyConfig -Raw -Encoding utf8 | ConvertFrom-Json
    foreach ($playlist in $config.tracks.PSObject.Properties) {
        if ($playlist.Value.files) {
            $playlist.Value.files = @($playlist.Value.files | ForEach-Object {
                if ([IO.Path]::IsPathRooted($_)) { $_ } else { [IO.Path]::GetFullPath((Join-Path (Join-Path $destinationFolder '_internal') $_)) }
            })
        }
        if ($playlist.Value.path -and -not [IO.Path]::IsPathRooted($playlist.Value.path)) {
            $playlist.Value.path = [IO.Path]::GetFullPath((Join-Path (Join-Path $destinationFolder '_internal') $playlist.Value.path))
        }
    }
    [IO.File]::WriteAllText($profilePath, ($config | ConvertTo-Json -Depth 30), (New-Object Text.UTF8Encoding($false)))
}
Copy-Item -LiteralPath $sourceExe -Destination $mainPath -Force
$manifest = [ordered]@{ product = 'Starward Player'; standalone = $true; version = (Get-Content -LiteralPath (Join-Path $sourceFolder 'VERSION') -Raw).Trim(); launcher = $mainName; installed_at = (Get-Date).ToString('o'); backup_folder = $backupFolder }
$manifest | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $destinationFolder 'standalone-install.json') -Encoding utf8
$restore = @'
$ErrorActionPreference = 'Stop'
$installFolder = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..'))
foreach ($process in (Get-Process -Name NEW_SWplayer,StarwardPlayer,StarwardWithBGM -ErrorAction SilentlyContinue)) {
    if ($process.Path -and (Split-Path -Parent $process.Path) -eq $installFolder) { throw 'Close the player and companion launcher before restoring.' }
}
Get-ChildItem -LiteralPath $PSScriptRoot -File | Where-Object { $_.Name -notin @('Restore.ps1','settings.backup.json') } | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $installFolder $_.Name) -Force
}
Write-Output 'Restored previous program files. Your current settings were preserved.'
'@
[IO.File]::WriteAllText((Join-Path $backupFolder 'Restore.ps1'), $restore, (New-Object Text.UTF8Encoding($false)))
Write-Output "Installed standalone Starward Player at $mainPath"
Write-Output "Previous files: $backupFolder"

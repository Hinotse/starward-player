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
$backupFolder = Join-Path $destinationFolder ('Backup-before-standalone-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backupFolder | Out-Null
$files = @('bootstrap.py','app_paths.py','player_core.py','native_drop.py','player_extension.py','state_source.py','result_gate.py','runtime_inspector.py','outcome_observer.py','integration_checks.py','diagnostic_audio.py','modern_ui.py','ui_checks.py','automatic_flow.py','game_lifecycle.py','battle_music.py','training_flow.py','update_service.py','StarwardPlayer.Updater.exe','StarwardPlayer.Diagnostics.exe','StarwardWithBGM.exe','LaunchStarward.bat','VERSION')
$copies = @(@{ source = 'StarwardPlayer.exe'; destination = $mainName })
foreach ($name in $files) { $copies += @{ source = $name; destination = $name } }
$copies += @{ source = 'GameLauncher.cs'; destination = 'StarwardWithBGM.cs' }
foreach ($name in @('README.md','NOTICE.txt','USAGE.txt','INSTALL.txt','THIRD_PARTY_NOTICES.txt')) { $copies += @{ source = $name; destination = 'StarwardPlayer.'+$name } }
$licenseSource = Join-Path $sourceFolder 'BUNDLED-LICENSES.txt'
if (-not (Test-Path -LiteralPath $licenseSource)) { $licenseSource = Join-Path $sourceFolder '.artifacts\build\BUNDLED-LICENSES.txt' }
if (-not (Test-Path -LiteralPath $licenseSource)) { throw 'The standalone runtime license file is missing. Extract the complete release first.' }
foreach ($entry in $copies) {
    if (-not (Test-Path -LiteralPath (Join-Path $sourceFolder $entry.source))) { throw "Missing release file: $($entry.source)" }
}
foreach ($entry in $copies) {
    $existing = Join-Path $destinationFolder $entry.destination
    if (Test-Path -LiteralPath $existing -PathType Leaf) { Copy-Item -LiteralPath $existing -Destination (Join-Path $backupFolder $entry.destination) }
}
$profileFolder = Join-Path $destinationFolder 'profile'
New-Item -ItemType Directory -Path $profileFolder -Force | Out-Null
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
foreach ($entry in $copies) { Copy-Item -LiteralPath (Join-Path $sourceFolder $entry.source) -Destination (Join-Path $destinationFolder $entry.destination) -Force }
Copy-Item -LiteralPath $licenseSource -Destination (Join-Path $destinationFolder 'StarwardPlayer.BUNDLED-LICENSES.txt') -Force
$manifest = [ordered]@{ product = 'Starward Player'; standalone = $true; version = (Get-Content -LiteralPath (Join-Path $sourceFolder 'VERSION') -Raw).Trim(); launcher = $mainName; installed_at = (Get-Date).ToString('o'); backup_folder = $backupFolder }
$manifest | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $destinationFolder 'standalone-install.json') -Encoding utf8
$restore = @'
$ErrorActionPreference = 'Stop'
$installFolder = Split-Path -Parent $PSScriptRoot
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

param(
    [string]$Destination = 'C:\SteamLibrary\steamapps\common\StarWings\NEW_SWplayer'
)

$ErrorActionPreference = 'Stop'
$sourceFolder = $PSScriptRoot
$destinationFolder = (Resolve-Path -LiteralPath $Destination).Path.TrimEnd('\')
$mainPath = Join-Path $destinationFolder 'NEW_SWplayer.exe'
$backendPath = Join-Path $destinationFolder 'NEW_SWplayer.original.exe'
$runtimePath = Join-Path $destinationFolder '_internal\python311.dll'
if (-not (Test-Path -LiteralPath $runtimePath)) { throw 'The destination is not an existing NEW-SWplayer installation.' }
if (-not (Test-Path -LiteralPath $mainPath)) { throw 'The existing player executable is missing.' }

$running = Get-Process -Name NEW_SWplayer,NEW_SWplayer_Direct,StarwardPlayer -ErrorAction SilentlyContinue
foreach ($process in $running) {
    if ($process.Path -eq $mainPath -or $process.Path -eq (Join-Path $sourceFolder 'StarwardPlayer.exe')) {
        throw 'Close the music player before installing. The game can stay open.'
    }
}
$activeCompanion = Get-Process -Name StarwardWithBGM -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -eq (Join-Path $destinationFolder 'StarwardWithBGM.exe')
}
if ($activeCompanion) { throw 'Close Starward before updating its companion launcher.' }

$backupFolder = Join-Path $destinationFolder ('Backup-before-instant-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backupFolder | Out-Null
Copy-Item -LiteralPath $mainPath -Destination (Join-Path $backupFolder 'NEW_SWplayer.exe')
Copy-Item -LiteralPath (Join-Path $destinationFolder '_internal\new_swplayer_config.json') -Destination (Join-Path $backupFolder 'new_swplayer_config.json')
if (-not (Test-Path -LiteralPath $backendPath)) {
    if ((Get-Item -LiteralPath $mainPath).Length -lt 100000) { throw 'An original packaged player is needed as the runtime backend.' }
    Copy-Item -LiteralPath $mainPath -Destination $backendPath
}

$supportFiles = @('bootstrap.py','player_extension.py','state_source.py','result_gate.py','runtime_inspector.py','outcome_observer.py','integration_checks.py','modern_ui.py','ui_checks.py','automatic_flow.py','game_lifecycle.py','battle_music.py','training_flow.py','update_service.py','StarwardPlayer.Updater.exe','VERSION')
foreach ($filename in $supportFiles) {
    $targetPath = Join-Path $destinationFolder $filename
    if (Test-Path -LiteralPath $targetPath) { Copy-Item -LiteralPath $targetPath -Destination (Join-Path $backupFolder $filename) }
    Copy-Item -LiteralPath (Join-Path $sourceFolder $filename) -Destination $targetPath
}
foreach ($filename in @('original-player.txt','original-archive.txt')) {
    $targetPath = Join-Path $destinationFolder $filename
    if (Test-Path -LiteralPath $targetPath) { Copy-Item -LiteralPath $targetPath -Destination (Join-Path $backupFolder $filename) }
}

$profileFolder = Join-Path $destinationFolder 'profile'
if (-not (Test-Path -LiteralPath $profileFolder)) {
    New-Item -ItemType Directory -Path $profileFolder | Out-Null
    $sourceProfile = Join-Path $sourceFolder 'profile\new_swplayer_config.json'
    if (-not (Test-Path -LiteralPath $sourceProfile)) { $sourceProfile = Join-Path $destinationFolder '_internal\new_swplayer_config.json' }
    Copy-Item -LiteralPath $sourceProfile -Destination (Join-Path $profileFolder 'new_swplayer_config.json')
    Copy-Item -LiteralPath (Join-Path $destinationFolder '_internal\new_swplayer_config.json') -Destination (Join-Path $profileFolder 'original-config.backup.json')
    $profileConfigPath = Join-Path $profileFolder 'new_swplayer_config.json'
    $profileConfig = Get-Content -LiteralPath $profileConfigPath -Raw -Encoding utf8 | ConvertFrom-Json
    foreach ($playlist in $profileConfig.tracks.PSObject.Properties) {
        if ($playlist.Value.files) {
            $playlist.Value.files = @($playlist.Value.files | ForEach-Object {
                if ([IO.Path]::IsPathRooted($_)) { $_ } else { [IO.Path]::GetFullPath((Join-Path (Join-Path $destinationFolder '_internal') $_)) }
            })
        }
    }
    $profileConfig.annotation_log = Join-Path $profileFolder 'annotations.csv'
    $profileJson = $profileConfig | ConvertTo-Json -Depth 30
    [IO.File]::WriteAllText($profileConfigPath, $profileJson, (New-Object Text.UTF8Encoding($false)))
}

Set-Content -LiteralPath (Join-Path $destinationFolder 'original-player.txt') -Value '.' -Encoding utf8
Set-Content -LiteralPath (Join-Path $destinationFolder 'original-archive.txt') -Value 'NEW_SWplayer.original.exe' -Encoding utf8
Copy-Item -LiteralPath (Join-Path $sourceFolder 'StarwardPlayer.exe') -Destination $mainPath -Force
foreach ($filename in @('StarwardWithBGM.exe','StarwardWithBGM.cs')) {
    $existing = Join-Path $destinationFolder $filename
    if (Test-Path -LiteralPath $existing) { Copy-Item -LiteralPath $existing -Destination (Join-Path $backupFolder $filename) }
}
Copy-Item -LiteralPath (Join-Path $sourceFolder 'StarwardWithBGM.exe') -Destination (Join-Path $destinationFolder 'StarwardWithBGM.exe') -Force
Copy-Item -LiteralPath (Join-Path $sourceFolder 'GameLauncher.cs') -Destination (Join-Path $destinationFolder 'StarwardWithBGM.cs') -Force

$installedReadme = @'
Starward Player
===============

Open NEW_SWplayer.exe as usual. The existing Steam game launcher also opens
this updated version automatically. Monitoring starts automatically.
When the game closes, the player saves its settings and closes too.

The Taiwan Traditional Chinese interface shows "已連線" after connecting to Starward.
Victory/defeat music uses the game's earlier final-knockout result. The later
log result does not restart it. Other playlists retain the original behavior.

Your current settings and playlists are in profile/new_swplayer_config.json.
The original configuration remains in _internal/new_swplayer_config.json.

Keep NEW_SWplayer.original.exe, _internal, profile, and the companion .py files.
The updated launcher needs the original packaged program and runtime to work.

A Backup-before-instant-* folder contains the previous executable and a
Restore.ps1 script. Close the music player before running that restore script.
Close Starward as well when restoring the companion launcher.

diagnostics/events.jsonl records direct outcomes and suppressed duplicate
results. Direct state detection targets the currently inspected Steam build;
an unsupported game update falls back to the original log result detection.
'@
Set-Content -LiteralPath (Join-Path $destinationFolder 'Instant-Results-Readme.txt') -Value $installedReadme -Encoding utf8

$manifest = [ordered]@{
    installed_at = (Get-Date).ToString('o')
    launcher = $mainPath
    original_backend = $backendPath
    backup_folder = $backupFolder
    launcher_sha256 = (Get-FileHash -LiteralPath $mainPath -Algorithm SHA256).Hash
    backend_sha256 = (Get-FileHash -LiteralPath $backendPath -Algorithm SHA256).Hash
    game_companion_launcher = (Join-Path $destinationFolder 'StarwardWithBGM.exe')
    version = (Get-Content -LiteralPath (Join-Path $sourceFolder 'VERSION') -Raw).Trim()
}
$manifest | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $destinationFolder 'instant-results-install.json') -Encoding utf8
$restore = @'
$ErrorActionPreference = 'Stop'
$installFolder = Split-Path -Parent $PSScriptRoot
$targetExe = Join-Path $installFolder 'NEW_SWplayer.exe'
$active = Get-Process -Name NEW_SWplayer -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $targetExe }
if ($active) { throw 'Close the music player before restoring. The game can stay open.' }
$companion = Get-Process -Name StarwardWithBGM -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq (Join-Path $installFolder 'StarwardWithBGM.exe') }
if ($companion) { throw 'Close Starward before restoring its companion launcher.' }
Get-ChildItem -LiteralPath $PSScriptRoot -File | Where-Object { $_.Name -notin @('Restore.ps1','new_swplayer_config.json') } | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $installFolder $_.Name) -Force
}
Write-Output 'Restored the previous player executable.'
'@
Set-Content -LiteralPath (Join-Path $backupFolder 'Restore.ps1') -Value $restore -Encoding utf8

Write-Output "Installed new player at $mainPath"
Write-Output "Original player backup: $backupFolder"

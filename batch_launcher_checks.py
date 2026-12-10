"""Exercise the relative BAT via Windows' file association, as a Steam wrapper."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

repo=Path(__file__).resolve().parent
sys.path.insert(0,str(repo))
from launcher_checks import GAME, PLAYER
from game_lifecycle import close_event_name
folder=repo/'.artifacts'/('batch-test-'+uuid.uuid4().hex[:6])/'遊戲 with spaces'
player=folder/'NEW_SWplayer'
player.mkdir(parents=True)
compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
for name,source,exe in [('Game',GAME,folder/'XZYPlay.exe'),('Player',PLAYER,player/'NEW_SWplayer.exe')]:
    if name=='Game':source=source.replace('Thread.Sleep(2200)','Thread.Sleep(5000)')
    code=folder/(name+'.cs');code.write_text(source,encoding='utf-8')
    subprocess.run([str(compiler),'/nologo','/target:winexe','/out:'+str(exe),str(code)],check=True,capture_output=True)
shutil.copy2(repo/'StarwardWithBGM.exe',player/'StarwardWithBGM.exe')
(player/'close-event.txt').write_text(close_event_name(player/'NEW_SWplayer.exe'))
(player/'LaunchStarward.bat').write_bytes((repo/'LaunchStarward.bat').read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
script=folder/'Test.ps1'
script.write_text('''param([string]$GameRoot)
$ErrorActionPreference = 'Stop'
$env:STARWARD_PLAYER_HEADLESS = '1'
Set-Location -LiteralPath $GameRoot
$arguments = '"' + (Join-Path $GameRoot 'XZYPlay.exe') + '" "two words" "繁體中文"'
$timer = [Diagnostics.Stopwatch]::StartNew()
$test = Start-Process -FilePath '.\\NEW_SWplayer\\LaunchStarward.bat' -ArgumentList $arguments -WorkingDirectory $GameRoot -PassThru -WindowStyle Hidden
if (-not $test.WaitForExit(1500)) { throw 'The command window did not exit promptly.' }
$timer.Stop()
@{ cmd_closed = $true; elapsed_ms = $timer.ElapsedMilliseconds } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $GameRoot 'batch-exit.json') -Encoding utf8
exit $test.ExitCode
'''.replace('\n+','\n'),encoding='utf-8-sig')
result=subprocess.run(['powershell.exe','-NoProfile','-File',str(script),'-GameRoot',str(folder)],
                      creationflags=subprocess.CREATE_NO_WINDOW,timeout=20)
assert result.returncode==0,result.returncode
early=json.loads((folder/'batch-exit.json').read_text(encoding='utf-8-sig'))
assert early['cmd_closed'] and early['elapsed_ms']<1500,early
deadline=time.monotonic()+2
while not (folder/'game-started.txt').exists() and time.monotonic()<deadline:time.sleep(.05)
assert (folder/'game-started.txt').is_file()
assert not (player/'player-exited.txt').exists(),'The game/player should still be running when CMD exits'
deadline=time.monotonic()+15
while not (player/'player-exited.txt').exists() and time.monotonic()<deadline:time.sleep(.05)
assert (player/'player-exited.txt').read_text()=='closed'
arguments=[base64.b64decode(line).decode() for line in (folder/'game-arguments.txt').read_text().splitlines()]
assert arguments==['two words','繁體中文'],arguments
report={'passed':True,'cmd_exited_before_game':True,'cmd_elapsed_ms':early['elapsed_ms'],'relative_batch_via_windows_association':True,'spaced_game_path':True,'arguments_preserved':True,'player_closed_with_game':True}
(repo/'diagnostics').mkdir(exist_ok=True)
(repo/'diagnostics/batch-launcher-checks.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))

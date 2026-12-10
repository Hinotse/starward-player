"""Exercise real single-EXE Steam launch mode with isolated test games."""
import base64
import ctypes as C
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

from game_lifecycle import K32, close_event_name
from launcher_checks import GAME
from player_core import default_config, save_config

K32.OpenEventW.argtypes = [C.c_ulong, C.c_int, C.c_wchar_p]
K32.OpenEventW.restype = C.c_void_p


def ready(executable):
    name = close_event_name(executable).replace(".Close.", ".Running.")
    handle = K32.OpenEventW(0x100000, False, name)
    if handle:
        K32.CloseHandle(handle)
    return bool(handle)


def wait(predicate, message, seconds=15):
    deadline = time.monotonic()+seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.05)
    raise AssertionError(message)


def close(executable):
    handle = K32.CreateEventW(None, False, False, close_event_name(executable))
    K32.SetEvent(handle)
    K32.CloseHandle(handle)


def run(modes=("direct", "already_open", "relative_batch", "relative_batch_compatibility", "outside_game_folder")):
    root = Path(__file__).resolve().parent
    compiler = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    environment = dict(os.environ, STARWARD_PLAYER_HEADLESS="1", PYINSTALLER_RESET_ENVIRONMENT="1")
    cases = []
    for mode in modes:
        game_root = root/"diagnostics/single-exe-checks"/(mode+"-"+uuid.uuid4().hex[:6])/"遊戲 with spaces"
        app = game_root/"StarwardPlayer"
        if mode == "outside_game_folder":
            app = game_root.parent/"獨立工具/Player folder"
        game_root.mkdir(parents=True, exist_ok=True)
        app.mkdir(parents=True)
        exe = app/("NEW_SWplayer.exe" if mode == "relative_batch_compatibility" else "StarwardPlayer.exe")
        shutil.copy2(root/"StarwardPlayer.exe", exe)
        config = default_config()
        config["log_sources"][0]["game_root"] = str(game_root)
        if mode == "outside_game_folder":
            config["log_sources"][0]["game_root"] = str(game_root.parent/"outdated-game-root")
        config["check_updates_on_start"] = False
        save_config(config, app/"profile/new_swplayer_config.json")
        source = game_root/"Game.cs"
        source.write_text(GAME.replace("Thread.Sleep(2200)", "Thread.Sleep(4500)"), encoding="utf-8")
        game = game_root/"XZYPlay.exe"
        subprocess.run([str(compiler), "/nologo", "/target:winexe", "/out:"+str(game), str(source)],
                       check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        preexisting = None
        launcher = None
        args = ["two words", "繁體中文"]
        try:
            if mode == "already_open":
                preexisting = subprocess.Popen([str(exe)], env=environment, creationflags=subprocess.CREATE_NO_WINDOW)
                wait(lambda: ready(exe) and (app/"profile/obs/status.json").is_file(), "Initial player did not start")
            if mode.startswith("relative_batch"):
                subprocess.run([str(exe), "--inspect"], env=environment, check=True, timeout=15,
                               creationflags=subprocess.CREATE_NO_WINDOW)
                command = '"'+str(Path(os.environ["WINDIR"])/"System32/cmd.exe")+'" /d /s /c "".\\StarwardPlayer\\LaunchStarward.bat" "'+str(game)+'" "two words" "繁體中文""'
                launcher = subprocess.Popen(command, cwd=game_root, env=environment, creationflags=subprocess.CREATE_NO_WINDOW)
                assert launcher.wait(timeout=2) == 0, "Batch window did not close promptly"
            else:
                launcher = subprocess.Popen([str(exe), "--launch-game", str(game), *args], env=environment,
                                            creationflags=subprocess.CREATE_NO_WINDOW)
            wait(lambda: (game_root/"game-started.txt").is_file(), "Steam mode did not start the game")
            wait(lambda: ready(exe) and (app/"profile/obs/status.json").is_file(), "Steam mode did not start the music player")
            if not mode.startswith("relative_batch"):
                assert launcher.wait(timeout=20) == 0
            wait(lambda: not ready(exe), "The player did not close after the game")
            if preexisting:
                assert preexisting.wait(timeout=15) == 0
            events = [json.loads(line) for line in (app/"profile/diagnostics/events.jsonl").read_text().splitlines()]
            assert sum(event["event"] == "monitor_started" for event in events) == 1, "Duplicate player was started"
            observed = [base64.b64decode(line).decode() for line in (game_root/"game-arguments.txt").read_text().splitlines()]
            assert observed == args, observed
            assert len((game_root/"game-started.txt").read_text().splitlines()) == 1
            saved = json.loads((app/"profile/new_swplayer_config.json").read_text(encoding="utf-8"))
            assert saved["log_sources"][0]["game_root"] == str(game_root), "Game source did not follow the Steam process"
            assert {path.name for path in app.iterdir() if path.is_file()} == {exe.name, "LaunchStarward.bat"}
            cases.append({"mode": mode, "game_and_player_started": True, "closed_with_game": True,
                          "single_ui_instance": True, "arguments_preserved": True, "no_external_helpers": True})
        finally:
            close(exe)
            if launcher and launcher.poll() is None:
                launcher.wait(timeout=20)
            if preexisting and preexisting.poll() is None:
                preexisting.wait(timeout=15)
    report = {"passed": True, "cases": cases}
    (root/"diagnostics/single-exe-checks.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    run()

"""Exercise the companion launcher with isolated, short-lived test programs."""

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

from game_lifecycle import close_event_name

GAME = r'''
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
class FakeGame {
    static void Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        File.AppendAllText(Path.Combine(root, "game-started.txt"), Process.GetCurrentProcess().Id+"\n");
        var encoded = Array.ConvertAll(args, s => Convert.ToBase64String(Encoding.UTF8.GetBytes(s)));
        File.WriteAllLines(Path.Combine(root, "game-arguments.txt"), encoded);
        Thread.Sleep(2200);
    }
}
'''
PLAYER = r'''
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
class FakePlayer {
    static int Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string name = File.ReadAllText(Path.Combine(root, "close-event.txt")).Trim();
        using (var close = new EventWaitHandle(false, EventResetMode.AutoReset, name)) {
            File.AppendAllText(Path.Combine(root, "player-started.txt"), Process.GetCurrentProcess().Id+"\n");
            bool signaled = close.WaitOne(12000);
            File.WriteAllText(Path.Combine(root, "player-exited.txt"), signaled ? "closed" : "timeout");
            return signaled ? 0 : 7;
        }
    }
}
'''


def run():
    app = Path(__file__).parent.resolve()
    compiler = Path(os.environ["WINDIR"])/"Microsoft.NET"/"Framework64"/"v4.0.30319"/"csc.exe"
    environment = dict(os.environ, STARWARD_PLAYER_HEADLESS="1")
    results = []
    for filename, existing in (("NEW_SWplayer.exe", False), ("NEW_SWplayer.exe", True), ("StarwardPlayer.exe", False), ("StarwardPlayer.exe", True)):
        game_folder = app/"diagnostics"/"launcher-checks"/("測試 session "+uuid.uuid4().hex)
        player_folder = game_folder/"NEW_SWplayer"
        player_folder.mkdir(parents=True)
        game_exe = game_folder/"XZYPlay.exe"
        player_exe = player_folder/filename
        for name, source, target in [("FakeGame", GAME, game_exe), ("FakePlayer", PLAYER, player_exe)]:
            code = game_folder/(name+".cs")
            code.write_text(source, encoding="utf-8")
            subprocess.run([str(compiler), "/nologo", "/target:winexe", "/platform:x64", "/out:"+str(target), str(code)], check=True, capture_output=True)
        launcher = player_folder/"StarwardWithBGM.exe"
        shutil.copy2(app/"StarwardWithBGM.exe", launcher)
        (player_folder/"close-event.txt").write_text(close_event_name(player_exe), encoding="utf-8")
        preexisting = None
        if existing:
            preexisting = subprocess.Popen([str(player_exe)], creationflags=subprocess.CREATE_NO_WINDOW)
            deadline = time.monotonic()+5
            while not (player_folder/"player-started.txt").exists() and time.monotonic()<deadline:
                time.sleep(.02)
            assert (player_folder/"player-started.txt").exists()
        arguments = ["two words", 'quote"inside', "trailing slash\\", "繁體中文"]
        first = subprocess.Popen([str(launcher), str(game_exe), *arguments], creationflags=subprocess.CREATE_NO_WINDOW, env=environment)
        second = None
        if existing:
            time.sleep(.3)
            second = subprocess.Popen([str(launcher), str(game_exe)], creationflags=subprocess.CREATE_NO_WINDOW, env=environment)
        assert first.wait(timeout=15) == 0
        if second:
            assert second.wait(timeout=15) == 0
        if preexisting:
            assert preexisting.wait(timeout=15) == 0
        deadline = time.monotonic()+5
        while not (player_folder/"player-exited.txt").exists() and time.monotonic()<deadline:
            time.sleep(.02)
        assert (player_folder/"player-exited.txt").read_text() == "closed"
        assert len((player_folder/"player-started.txt").read_text().splitlines()) == 1
        assert len((game_folder/"game-started.txt").read_text().splitlines()) == 1
        observed = [base64.b64decode(line).decode("utf-8") for line in (game_folder/"game-arguments.txt").read_text().splitlines()]
        assert observed == arguments, observed
        session = json.loads((player_folder/"profile"/"game-session.json").read_text(encoding="utf-8-sig"))
        assert session["pid"] > 0 and session["creation_time"] > 0
        results.append({"preexisting_player": existing, "opens_player": True, "closes_player": True,
                        "no_duplicate_processes": True, "arguments_preserved": True})
    report = {"passed": True, "cases": results}
    (app/"diagnostics"/"launcher-checks.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    run()

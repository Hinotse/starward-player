import json
from pathlib import Path
import subprocess
import sys
import unittest
import uuid
from unittest.mock import Mock, patch

from game_lifecycle import GameLifecycle, K32, ProcessWatch, apply_session_game_root


class FakeRoot:
    def __init__(self):
        self.callbacks = []

    def after(self, delay, callback):
        self.callbacks.append(callback)


class FakeWindow:
    def __init__(self):
        self.closed = False
        self.saved = False
        self.root = FakeRoot()

    def close(self):
        self.saved = True
        self.closed = True


class GameLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(__file__).parent/"diagnostics"/"lifecycle-tests"/uuid.uuid4().hex
        (self.folder/"profile").mkdir(parents=True)
        self.children = []
        self.lifecycles = []

    def tearDown(self):
        for lifecycle in self.lifecycles:
            lifecycle.close()
        for child in self.children:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=5)

    def child(self):
        child = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"], creationflags=subprocess.CREATE_NO_WINDOW)
        self.children.append(child)
        return child

    def lifecycle(self):
        lifecycle = GameLifecycle(FakeWindow(), self.folder, self.folder/"Player.exe", {"log_sources": []})
        lifecycle.allowed_paths = [Path(sys.executable)]
        self.lifecycles.append(lifecycle)
        return lifecycle

    def session(self, child):
        watch = ProcessWatch(child.pid, [sys.executable])
        try:
            data = {"pid": child.pid, "creation_time": watch.creation_time}
        finally:
            watch.close()
        (self.folder/"profile"/"game-session.json").write_text(json.dumps(data), encoding="utf-8")

    def test_process_watch_follows_exact_process_and_rejects_reused_identity(self):
        child = self.child()
        watch = ProcessWatch(child.pid, [sys.executable])
        try:
            self.assertFalse(watch.exited)
            with self.assertRaises(ValueError):
                ProcessWatch(child.pid, [sys.executable], watch.creation_time+1)
            child.terminate()
            child.wait(timeout=5)
            self.assertTrue(watch.exited)
        finally:
            watch.close()

    def test_unrelated_executable_is_rejected(self):
        child = self.child()
        with self.assertRaises(ValueError):
            ProcessWatch(child.pid, [self.folder/"XZYPlay.exe"])

    def test_manually_opened_player_waits_until_game_or_close_request(self):
        lifecycle = self.lifecycle()
        self.assertFalse(lifecycle.poll_once())
        K32.SetEvent(lifecycle.event)
        self.assertTrue(lifecycle.poll_once())

    def test_newer_game_session_prevents_old_exit_closing_player(self):
        first = self.child()
        second = self.child()
        lifecycle = self.lifecycle()
        self.session(first)
        self.assertFalse(lifecycle.poll_once())
        self.session(second)
        first.terminate()
        first.wait(timeout=5)
        self.assertFalse(lifecycle.poll_once())
        self.assertEqual(lifecycle.watch.pid, second.pid)
        K32.SetEvent(lifecycle.event)
        self.assertFalse(lifecycle.poll_once())
        second.terminate()
        second.wait(timeout=5)
        self.assertTrue(lifecycle.poll_once())

    def test_game_exit_uses_the_normal_gui_close_callback(self):
        child = self.child()
        lifecycle = self.lifecycle()
        self.session(child)
        self.assertFalse(lifecycle.poll_once())
        lifecycle.start()
        child.terminate()
        child.wait(timeout=5)
        lifecycle.window.root.callbacks.pop(0)()
        self.assertTrue(lifecycle.window.saved)
        self.assertTrue(lifecycle.window.closed)

    def test_session_updates_game_root_when_player_is_outside_game_folder(self):
        executable = Path(r"E:\Games\StarWings\XZYPlay.exe")
        data = {"pid": 321, "creation_time": 456, "game_executable": str(executable)}
        (self.folder/"profile/game-session.json").write_text(json.dumps(data))
        config = {"log_sources": [{"name": "StarWings Steam", "game_root": "outdated folder"}], "player_name": "keep"}
        watch = Mock(exited=False)
        with patch("game_lifecycle.ProcessWatch", return_value=watch) as create:
            self.assertTrue(apply_session_game_root(config, self.folder, 321))
        create.assert_called_once_with(321, [executable], 456)
        watch.close.assert_called_once()
        self.assertEqual(str(executable.parent), config["log_sources"][0]["game_root"])
        self.assertEqual("keep", config["player_name"])

    def test_stale_or_unrelated_session_does_not_change_configuration(self):
        data = {"pid": 321, "creation_time": 456, "game_executable": r"E:\Games\StarWings\XZYPlay.exe"}
        (self.folder/"profile/game-session.json").write_text(json.dumps(data))
        config = {"log_sources": []}
        with patch("game_lifecycle.ProcessWatch") as create:
            self.assertFalse(apply_session_game_root(config, self.folder, 999))
            create.assert_not_called()
        with patch("game_lifecycle.ProcessWatch", side_effect=ValueError("process replaced")):
            self.assertFalse(apply_session_game_root(config, self.folder, 321))
        self.assertEqual([], config["log_sources"])


if __name__ == "__main__":
    unittest.main()

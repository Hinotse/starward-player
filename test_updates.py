"""Offline update checks, package validation and installation/rollback tests."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import stat
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import zipfile

from update_service import UpdateService, REPOSITORY, version_tuple


ROOT = Path(__file__).resolve().parent
HELPER = ROOT/"StarwardPlayer.Updater.exe"


class UpdateServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root/"VERSION").write_text("0.2.0", encoding="utf-8")
        self.service = UpdateService(self.root, self.root/"profile")

    def finish(self):
        self.service.worker.join(timeout=3)
        self.assertFalse(self.service.worker.is_alive())
        self.service.poll()

    def test_numeric_version_comparison_and_stable_only(self):
        self.assertGreater(version_tuple("v0.10.0"), version_tuple("0.2.9"))
        for value in ("1.0", "0.3.0-beta", "../1.0.0"):
            with self.assertRaises(ValueError):
                version_tuple(value)

    def test_newer_current_and_older_releases(self):
        for version, state in (("0.3.0", "available"), ("0.2.0", "current"), ("0.1.1", "current")):
            self.service._call = Mock(return_value={"version": version, "repository": REPOSITORY})
            self.service.check()
            self.finish()
            self.assertEqual(state, self.service.state)

    def test_failed_check_leaves_player_usable_and_can_retry(self):
        self.service._call = Mock(side_effect=OSError("offline"))
        self.service.check()
        self.finish()
        self.assertEqual("error", self.service.state)
        self.assertEqual("network_error", self.service.error)
        self.service._call = Mock(return_value={"version": "0.2.0", "repository": REPOSITORY})
        self.service.check()
        self.finish()
        self.assertEqual("current", self.service.state)

    def test_bad_metadata_does_not_leave_check_stuck(self):
        self.service._call = Mock(return_value={"repository": "another/repo", "version": "0.3.0"})
        self.service.check()
        self.finish()
        self.assertEqual("invalid_release", self.service.error)
        self.service._call = Mock(return_value={"repository": REPOSITORY})
        self.service.check()
        self.finish()
        self.assertEqual("error", self.service.state)

    def test_no_install_for_source_checkout(self):
        self.service.state, self.service.release = "available", {"version": "0.3.0"}
        self.assertFalse(self.service.download())
        self.assertEqual("not_installed", self.service.error)

    def test_portable_folder_is_updatable_but_git_checkout_is_protected(self):
        (self.root/"StarwardPlayer.exe").touch()
        self.assertTrue(UpdateService(self.root, self.root/"profile").installed)
        (self.root/".git").mkdir()
        self.assertFalse(UpdateService(self.root, self.root/"profile").installed)

    def test_duplicate_operations_do_not_overlap(self):
        for state in ("checking", "downloading", "scheduling", "scheduled", "installing"):
            self.service.state = state
            self.assertFalse(self.service.check())

    def test_scheduled_install_waits_for_helper_before_closing(self):
        self.service.state = "scheduled"
        self.service.apply_process = Mock()
        self.service.apply_process.poll.return_value = None
        self.service._read_result = Mock(return_value={"status": "waiting"})
        self.assertFalse(self.service.poll())
        self.assertEqual("scheduled", self.service.state)
        self.service._read_result.return_value = {"status": "closing"}
        self.assertTrue(self.service.poll())
        self.assertEqual("installing", self.service.state)

    def test_existing_update_keeps_its_status_and_does_not_start_another_job(self):
        self.service.installed = True
        self.service.profile.mkdir()
        status = self.service.profile/"update-status.json"
        waiting = '{"status":"waiting","version":"0.3.0"}'
        status.write_text(waiting)
        self.service._call = Mock(return_value={"game_running": True, "update_running": True})
        self.service.release = {"version": "0.3.0"}
        self.service.prepared = {"version": "0.3.0"}
        for state, action in (("available", self.service.download), ("ready", self.service.install)):
            with self.subTest(state=state):
                self.service.state = state
                self.assertTrue(action())
                self.finish()
                self.assertEqual("scheduled", self.service.state)
                self.assertIsNone(self.service.apply_process)
                self.assertEqual(waiting, status.read_text())
                self.service._call.assert_called_once_with("--status", "--target", self.root)
                self.service._call.reset_mock()

    def test_live_install_restarts_only_after_the_helper_swaps_the_player(self):
        job = self.root/"profile/updates/test-job"
        job.mkdir(parents=True)
        self.service.helper.touch()
        self.service.state = "ready"
        self.service.installed = True
        self.service.prepared = {"job": str(job), "version": "0.3.0"}
        self.service._call = Mock(return_value={"game_running": True, "update_running": False})
        resume = {"battle_id": 123, "track": "battle/song.ogg"}
        with patch("update_service.subprocess.Popen") as launch:
            launch.return_value.poll.return_value = None
            self.assertTrue(self.service.install(345, resume))
            self.finish()
        plan = json.loads((job/"install-plan.json").read_text(encoding="utf-8"))
        self.assertTrue(plan["restart"])
        self.assertEqual(345, plan["game_pid"])
        self.assertEqual(resume, plan["resume_battle"])
        self.assertEqual(["--parent-pid", str(os.getpid())], launch.call_args.args[0][-2:])
        self.assertEqual("scheduled", self.service.state)
        self.service._read_result = Mock(return_value={"status":"error","code":"checksum_mismatch"})
        self.assertTrue(self.service.poll())
        self.assertEqual(("error", "checksum_mismatch"), (self.service.state, self.service.error))


@unittest.skipUnless(os.name == "nt" and HELPER.is_file(), "Build.ps1 is needed for Windows updater checks")
class UpdateHelperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="Starward-update-test-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.target = self.folder/"NEW_SWplayer"
        self.target.mkdir()
        for name, data in {"NEW_SWplayer.exe": b"old-player", "NEW_SWplayer.original.exe": b"original-backend",
                           "_internal/python311.dll": b"original-runtime", "VERSION": b"0.2.0",
                           "profile/new_swplayer_config.json": b'{"music":"personal"}',
                           "Sound/music.ogg": b"personal-music", "original-player.txt": b"."}.items():
            path = self.target/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.job = self.target/"profile"/"updates"/"test-job"
        self.job.mkdir(parents=True)

    def package(self, changes=None, extra=None, wrong_hash=False, production=False):
        files = {"StarwardPlayer.exe": b"new-player", "modern_ui.py": b"new-ui", "bootstrap.py": b"new-bootstrap",
                 "StarwardWithBGM.exe": b"new-game-launcher", "StarwardPlayer.Updater.exe": b"new-updater",
                 "update_service.py": b"new-update-service", "VERSION": b"0.3.0"}
        if production:
            for name in ("modern_ui.py", "bootstrap.py", "update_service.py"):
                del files[name]
            files.update({"LaunchStarward.bat": b"steam launcher", "README.md": b"usage",
                          "THIRD_PARTY_NOTICES.txt": b"notices", "BUNDLED-LICENSES.txt": b"licenses"})
        files.update(changes or {})
        manifest = {"product": "Starward Player", "platform": "windows-x64", "version": "0.3.0", "files": [
            {"path": name, "sha256": hashlib.sha256(data).hexdigest()} for name, data in files.items()]}
        if production:
            manifest["package_format"] = 2
        if wrong_hash:
            manifest["files"][0]["sha256"] = "0"*64
        archive = self.job/"StarwardPlayer-v0.3.0-win-x64.zip"
        with zipfile.ZipFile(archive, "w") as output:
            for name, data in files.items():
                output.writestr("StarwardPlayer-v0.3.0-win-x64/"+name, data)
            output.writestr("StarwardPlayer-v0.3.0-win-x64/release-manifest.json", json.dumps(manifest))
            for name, data in (extra or {}).items():
                output.writestr(name, data)
        return archive

    def call(self, *arguments):
        result = subprocess.run([str(HELPER), *map(str, arguments)], creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
        return result.returncode

    def verify(self, archive):
        output = self.job/"verify.json"
        code = self.call("--verify", "--zip", archive, "--stage", self.job/"verify", "--version", "0.3.0", "--output", output)
        return code, json.loads(output.read_text(encoding="utf-8-sig"))

    def plan(self, archive):
        plan = {"target": str(self.target), "job": str(self.job), "stage": str(self.job/"package"),
                "zip": str(archive), "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(), "version": "0.3.0", "restart": False}
        path = self.job/"plan.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        return path

    def test_valid_package_verifies(self):
        code, response = self.verify(self.package())
        self.assertEqual(0, code, response)
        self.assertEqual("verified", response["status"])

    def test_production_package_needs_no_external_python_files(self):
        code, response = self.verify(self.package(production=True))
        self.assertEqual(0, code, response)

    def test_declared_support_files_are_verified_but_never_installed(self):
        archive = self.package(changes={"unnecessary.py": b"source code"})
        self.assertEqual(0, self.call("--apply", "--plan", self.plan(archive)))
        self.assertFalse((self.target/"unnecessary.py").exists())

    def test_changed_package_content_is_rejected(self):
        code, response = self.verify(self.package(wrong_hash=True))
        self.assertEqual(1, code)
        self.assertEqual("checksum_mismatch", response["code"])

    def test_archive_escape_is_rejected(self):
        code, response = self.verify(self.package(extra={"StarwardPlayer-v0.3.0-win-x64/../../escape.py": b"bad"}))
        self.assertEqual(1, code)
        self.assertEqual("invalid_package", response["code"])
        self.assertFalse((self.folder/"escape.py").exists())

    def test_undeclared_file_is_rejected(self):
        code, response = self.verify(self.package(extra={"StarwardPlayer-v0.3.0-win-x64/unlisted.py": b"bad"}))
        self.assertEqual(1, code)
        self.assertEqual("invalid_package", response["code"])

    def test_install_updates_code_preserves_user_files_and_backs_up(self):
        archive = self.package()
        personal = {name: (self.target/name).read_bytes() for name in (
            "NEW_SWplayer.original.exe", "_internal/python311.dll", "profile/new_swplayer_config.json", "Sound/music.ogg", "original-player.txt")}
        self.assertEqual(0, self.call("--apply", "--plan", self.plan(archive)))
        result = json.loads((self.target/"profile/update-status.json").read_text())
        self.assertEqual("installed", result["status"])
        self.assertEqual(b"new-player", (self.target/"NEW_SWplayer.exe").read_bytes())
        self.assertEqual(b"0.2.0", (self.target/"VERSION").read_bytes())  # Legacy marker is not used by the new executable.
        self.assertEqual(b"old-player", (Path(result["backup"])/"NEW_SWplayer.exe").read_bytes())
        for name, data in personal.items():
            self.assertEqual(data, (self.target/name).read_bytes(), name)

    def test_standalone_folder_updates_without_original_runtime(self):
        (self.target/"NEW_SWplayer.exe").rename(self.target/"StarwardPlayer.exe")
        for name in ("NEW_SWplayer.original.exe", "_internal/python311.dll", "original-player.txt"):
            (self.target/name).unlink()
        (self.target/"_internal").rmdir()
        archive = self.package()
        self.assertEqual(0, self.call("--apply", "--plan", self.plan(archive)))
        self.assertEqual(b"new-player", (self.target/"StarwardPlayer.exe").read_bytes())
        self.assertFalse((self.target/"_internal").exists())
        self.assertFalse((self.target/"NEW_SWplayer.exe").exists())

    def test_update_installs_only_the_bundled_executable(self):
        batch = b'@echo off\r\nstart "" /b "%~dp0StarwardWithBGM.exe" %*\r\n'
        archive = self.package(changes={"LaunchStarward.bat": batch})
        self.assertEqual(0, self.call("--apply", "--plan", self.plan(archive)))
        self.assertFalse((self.target/"LaunchStarward.bat").exists())
        self.assertFalse((self.target/"modern_ui.py").exists())
        self.assertFalse((self.target/"StarwardPlayer.Updater.exe").exists())

    def test_readonly_destination_preserves_the_existing_executable(self):
        archive = self.package()
        destination = self.target/"NEW_SWplayer.exe"
        destination.chmod(stat.S_IREAD)
        try:
            self.assertEqual(1, self.call("--apply", "--plan", self.plan(archive)))
        finally:
            destination.chmod(stat.S_IREAD|stat.S_IWRITE)
        self.assertEqual(b"old-player", (self.target/"NEW_SWplayer.exe").read_bytes())
        self.assertEqual(b"0.2.0", (self.target/"VERSION").read_bytes())
        result = json.loads((self.target/"profile/update-status.json").read_text())
        self.assertEqual("error", result["status"])

    def test_cached_zip_tampering_is_rejected_before_copy(self):
        archive = self.package()
        plan = self.plan(archive)
        archive.write_bytes(archive.read_bytes()+b"changed")
        self.assertEqual(1, self.call("--apply", "--plan", plan))
        result = json.loads((self.target/"profile/update-status.json").read_text())
        self.assertEqual("checksum_mismatch", result["code"])
        self.assertEqual(b"old-player", (self.target/"NEW_SWplayer.exe").read_bytes())

    def test_downgrades_are_rejected(self):
        (self.target/"VERSION").write_text("0.4.0")
        archive = self.package()
        self.assertEqual(1, self.call("--apply", "--plan", self.plan(archive)))
        result = json.loads((self.target/"profile/update-status.json").read_text())
        self.assertEqual("already_current", result["code"])
        self.assertEqual(b"old-player", (self.target/"NEW_SWplayer.exe").read_bytes())

    def test_running_game_and_steam_wrapper_survive_installation(self):
        # The player UI and its Steam wrapper run from the same mapped EXE.
        # Use a separate copy for the game, and let only the UI exit.
        source = self.folder/"Fixture.cs"
        source.write_text("""
using System;
using System.IO;
using System.Threading;
class Fixture {
    static void Main(string[] args) {
        while (!File.Exists(args[0])) Thread.Sleep(20);
    }
}
""")
        compiler = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        game_exe = self.folder/"XZYPlay.exe"
        subprocess.run([str(compiler), "/nologo", "/target:winexe", "/out:"+str(game_exe), str(source)],
                       check=True, creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True)
        player = self.target/"NEW_SWplayer.exe"
        old = game_exe.read_bytes()
        player.write_bytes(old)
        archive = self.package()
        game_done, ui_done = self.folder/"game-close", self.folder/"ui-close"
        def launch(exe, *args):
            return subprocess.Popen([str(exe), *map(str, args)], creationflags=subprocess.CREATE_NO_WINDOW)
        game = launch(game_exe, game_done)
        wrapper = launch(player, game_done)
        ui = launch(player, ui_done)
        apply = launch(HELPER, "--apply", "--plan", self.plan(archive), "--parent-pid", ui.pid)
        try:
            result = self.target/"profile/update-status.json"
            deadline = time.monotonic()+6
            while not result.exists() and time.monotonic() < deadline and apply.poll() is None:
                time.sleep(.03)
            self.assertTrue(result.exists())
            status = json.loads(result.read_text())
            self.assertEqual("closing", status["status"], status)
            self.assertEqual(old, (Path(status["backup"])/player.name).read_bytes())
            self.assertEqual(b"new-player", player.read_bytes())
            query = self.job/"status.json"
            self.assertEqual(0, self.call("--status", "--target", self.target, "--output", query))
            self.assertTrue(json.loads(query.read_text())["update_running"])
            self.assertTrue(json.loads(query.read_text())["game_running"])
            self.assertIsNone(ui.poll())
            ui_done.touch()
            self.assertEqual(0, apply.wait(timeout=8))
            self.assertEqual("installed", json.loads(result.read_text())["status"])
            self.assertIsNone(game.poll())
            self.assertIsNone(wrapper.poll())
            self.assertEqual(0, self.call("--status", "--target", self.target, "--output", query))
            self.assertFalse(json.loads(query.read_text())["update_running"])
        finally:
            game_done.touch(exist_ok=True)
            ui_done.touch(exist_ok=True)
            for process in (ui, game, wrapper, apply):
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    def test_rejects_unrelated_parent_before_swapping(self):
        self.assertEqual(1, self.call("--apply", "--plan", self.plan(self.package()), "--parent-pid", os.getpid()))
        self.assertEqual(b"old-player", (self.target/"NEW_SWplayer.exe").read_bytes())
        self.assertEqual("invalid_target", json.loads((self.target/"profile/update-status.json").read_text())["code"])


if __name__ == "__main__":
    unittest.main()

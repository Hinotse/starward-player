"""Check the real Tk interface and its playback controls in a scratch profile."""

import json
from pathlib import Path
import time
import shutil
from sound_library import FOLDERS
from steam_setup import steam_launch_option


def run(window, app_root):
    checks = []
    report = {"passed": False, "checks": checks}
    target = Path(app_root)/"diagnostics"/"ui-checks.json"

    def pump_until(predicate, message):
        deadline = time.monotonic()+2
        while time.monotonic() < deadline:
            window.root.update()
            if predicate():
                checks.append(message)
                return
            time.sleep(.01)
        raise AssertionError(message)

    def contained(widget, parent, name):
        window.root.update_idletasks()
        bounds = (widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height())
        outer = (parent.winfo_rootx(), parent.winfo_rooty(), parent.winfo_width(), parent.winfo_height())
        assert bounds[0] >= outer[0] and bounds[1] >= outer[1] and bounds[0]+bounds[2] <= outer[0]+outer[2]+1 and bounds[1]+bounds[3] <= outer[1]+outer[3]+1, (name, bounds, outer)
        checks.append(name+" fully visible")

    try:
        window.root.geometry("980x740")
        assert window.icon_loaded, "The bundled character icon did not load"
        assert window.native_icons_applied, "Native caption/task-switcher icons were not applied"
        checks.append("Sky Saber icon initializes from bundled assets")
        assert all((window.sound_root/name).is_dir() for name in FOLDERS.values())
        checks.append("Sound category folders exist and no file-import workflow is required")
        window.show("overview")
        assert not hasattr(window, "mode_buttons") and not hasattr(window, "listen_button")
        assert window.config["monitor_mode"] == "auto"
        checks.append("Manual mode section is removed and automatic detection is enabled")
        contained(window.cue_RESULT_LOSE, window.views, "Defeat music card at minimum size")
        window.show("settings")
        contained(window.save_button, window.views, "Save settings button at minimum size")
        contained(window.licenses_button, window.views, "Bundled license access at minimum size")
        window.save_settings()
        saved = json.loads(window.config_path.read_text(encoding="utf-8"))
        assert saved["ui_language"] == "zh-TW"
        checks.append("Traditional Chinese Taiwan settings persist")
        window.show("steam")
        contained(window.copy_steam_button, window.views, "Copy Steam command button at minimum size")
        contained(window.steam_view.winfo_children()[-1], window.views, "Steam setup instructions at minimum size")
        self_command = steam_launch_option()
        assert window.steam_command_text.get("1.0", "end-1c") == self_command
        original_clear, original_append = window.root.clipboard_clear, window.root.clipboard_append
        copied = []
        window.root.clipboard_clear = lambda: copied.clear()
        window.root.clipboard_append = copied.append
        try:
            window.copy_steam_option()
            assert copied == [self_command]
        finally:
            window.root.clipboard_clear, window.root.clipboard_append = original_clear, original_append
        checks.append("Steam copy button uses the actual executable path without changing the user's clipboard during tests")
        window.show("updates")
        contained(window.update_action, window.views, "Update controls at minimum size")
        assert window.updates.version != "0.0.0"
        original_auto = window.config["check_updates_on_start"]
        window.update_auto_var.set(False)
        window.change_update_check()
        saved = json.loads(window.config_path.read_text(encoding="utf-8"))
        assert saved["check_updates_on_start"] is False
        window.update_auto_var.set(original_auto)
        window.change_update_check()
        checks.append("Startup update preference persists")
        service = window.updates
        service.release = {"version": "0.3.0", "notes": "更新說明\n測試繁體中文與長篇說明。"*40}
        for state, enabled in (("available", True), ("downloading", False), ("ready", True), ("scheduled", False), ("error", False), ("current", False)):
            service.state = state
            window._render_updates()
            assert (str(window.update_action.cget("state")) == "normal") == enabled
            if state == "ready":
                assert "只會重新啟動播放器" in window.update_detail.cget("text")
            if state == "scheduled":
                assert "無須關閉遊戲" in window.update_detail.cget("text")
            contained(window.update_action, window.views, "Update action in "+state+" state")
        checks.append("Release notes and update state controls render without installation")
        service.state, service.release = "idle", None
        window._render_updates()
        window.show("playlists")
        window.select_category("IN_GAME")
        window.root.update_idletasks()
        assert window.shuffle_check.winfo_ismapped()
        original_shuffle = window.config.get("battle_shuffle", True)
        for value in (False, True):
            window.shuffle_var.set(value)
            window.change_shuffle()
            saved = json.loads(window.config_path.read_text(encoding="utf-8"))
            assert saved["battle_shuffle"] is value
            pump_until(lambda v=value: window.monitor.config.get("battle_shuffle") is v,
                       "Battle shuffle preference reaches the playback worker")
        window.shuffle_var.set(original_shuffle)
        window.change_shuffle()
        checks.append("Battle random selection switch persists and applies")
        window.select_category("MATCHING")
        window.root.update_idletasks()
        assert not window.shuffle_check.winfo_ismapped()
        checks.append("Random battle selection control is hidden for other playlists")
        initial = window._files()
        example = window._files("IN_GAME")[0]
        added = window.sound_root/FOLDERS["MATCHING"]/"added-from-folder.wav"
        shutil.copy2(example, added)
        pump_until(lambda: str(added.resolve()) in window._files(), "New audio files appear automatically without import")
        pump_until(lambda: any(track.path == added.resolve() for track in window.monitor.playlists["MATCHING"]), "Folder changes reach the playback worker")
        added.unlink()
        pump_until(lambda: window._files() == initial, "Removed files disappear automatically without deleting other music")
        saved = json.loads(window.config_path.read_text(encoding="utf-8"))
        assert all("files" not in item for item in saved["tracks"].values())
        checks.append("Settings retain loop preferences rather than imported path lists")
        assert Path(example).is_file()
        if window.listening:
            window.toggle_listening()
        pump_until(lambda: not window.monitor.direct_listening, "Automatic switching pauses through the worker")
        window.preview_path(example, "IN_GAME")
        pump_until(lambda: window.monitor.player.playing, "Song preview starts the real silent mixer")
        window.toggle_play()
        pump_until(lambda: window.monitor.player.paused, "Pause control works")
        window.toggle_play()
        pump_until(lambda: not window.monitor.player.paused, "Resume control works")
        window.set_volume("17")
        pump_until(lambda: abs(window.monitor.player.volume-.17)<.001, "Volume control reaches the playback worker")
        assert "Starward Player" in window.root.title()
        checks.append("Starward Player branding is displayed")
        assert not hasattr(window, "open_mini") and not hasattr(window, "top_var")
        checks.append("Mini player and its settings are removed")
        pump_until(lambda: json.loads((window.config_path.parent/"obs"/"status.json").read_text(encoding="utf-8"))["title"] == Path(example).stem,
                   "OBS text output follows current playback")
        window.monitor.detected_mode = "replay"
        pump_until(lambda: "對戰回放" in window.now_badge.cget("text")
                   and (window.config_path.parent/"obs"/"scene.txt").read_text(encoding="utf-8") == "對戰回放",
                   "Replay mode appears in the player and OBS")
        window.monitor.detected_mode = None
        window.show("overview")
        report["passed"] = True
    except BaseException as error:
        report["error"] = str(error)
        raise
    finally:
        target.write_text(json.dumps(report, indent=2), encoding="utf-8")

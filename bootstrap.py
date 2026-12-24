"""Standalone Starward Player entry point; no original-player loader."""
import ctypes as C
import json
import os
from pathlib import Path
import sys
import traceback

from app_paths import app_root


def diagnostic_config(root):
    """Generate our own silent test audio and game-folder fixture."""
    import struct
    import wave
    import shutil
    import player_core as core
    from sound_library import FOLDERS, ensure_folders, apply_folder_lists
    folder = root/"diagnostics/fixtures"
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for index in range(3):
        path = folder/f"測試音訊-{index}.wav"
        with wave.open(str(path), "wb") as audio:
            audio.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            audio.writeframes(struct.pack("<h", 0)*22050*2)
        files.append(str(path))
    (folder/"XZYPlay.exe").touch()
    config = core.default_config()
    config.update(player_name="Test Player", crossfade_ms=0, check_updates_on_start=False)
    config["log_sources"][0]["game_root"] = str(folder)
    sound = root/"diagnostics/fixture-library/Sound"
    ensure_folders(sound)
    config["_sound_root"] = str(sound)
    config["sound_library_version"] = 1
    for state, entry in config["tracks"].items():
        for filename in files if state == "IN_GAME" else [files[0]]:
            shutil.copy2(filename, sound/FOLDERS[state]/Path(filename).name)
    apply_folder_lists(config, sound)
    return config


def main():
    root = app_root()
    if len(sys.argv) > 1 and sys.argv[1] == "--launch-game":
        from launch_mode import launch_game
        executable = Path(sys.executable) if getattr(sys, "frozen", False) else root/"StarwardPlayer.exe"
        return launch_game(root, executable, sys.argv[2:])
    diagnostic = any(flag in sys.argv for flag in ("--self-test", "--check-ui", "--preview-ui", "--inspect"))
    kernel = C.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [C.c_void_p, C.c_int, C.c_wchar_p]
    kernel.CreateMutexW.restype = C.c_void_p
    kernel.ReleaseMutex.argtypes = [C.c_void_p]
    kernel.CloseHandle.argtypes = [C.c_void_p]
    kernel.CreateEventW.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_wchar_p]
    kernel.CreateEventW.restype = C.c_void_p
    instance = None
    running = None
    if not diagnostic:
        instance = kernel.CreateMutexW(None, True, "Local\\StarwardPlayer")
        if not instance:
            raise C.WinError(C.get_last_error())
        if C.get_last_error() == 183:
            kernel.CloseHandle(instance)
            return 0
        import hashlib
        executable = sys.executable if getattr(sys, "frozen", False) else str(root/"StarwardPlayer.exe")
        identity = os.path.abspath(executable).lower().replace("/", "\\")
        scope = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        running = kernel.CreateEventW(None, False, False, "Local\\StarwardPlayer.Running."+scope)
        if not running:
            raise C.WinError(C.get_last_error())
    try:
        log_root = root if diagnostic else root/"profile"
        (log_root/"diagnostics").mkdir(parents=True, exist_ok=True)
        log_name = "self-test-launcher.log" if "--self-test" in sys.argv else "ui-check-launcher.log" if "--check-ui" in sys.argv else "preview-launcher.log" if "--preview-ui" in sys.argv else "launcher.log"
        sys.stdout = sys.stderr = (log_root/"diagnostics"/log_name).open("w", encoding="utf-8", buffering=1)
        os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
        if diagnostic:
            os.environ["SDL_AUDIODRIVER"] = "dummy"
        if getattr(sys, "frozen", False):
            # Support copying just the self-contained EXE to a new folder.
            # The updater is our own bundled helper, never a legacy dependency.
            import hashlib
            for name in ("LaunchStarward.bat",):
                source, target = Path(sys._MEIPASS)/name, root/name
                if not target.is_file() or hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(target.read_bytes()).digest():
                    temporary = target.with_suffix(target.suffix+".tmp")
                    temporary.write_bytes(source.read_bytes())
                    temporary.replace(target)
            from production_layout import archive_retired_files
            archive_retired_files(root)
        import player_core as core
        import player_extension
        from update_service import current_version
        if "--inspect" in sys.argv:
            (root/"diagnostics/runtime.json").write_text(json.dumps({
                "standalone": True, "version": current_version(root), "python": sys.version,
                "executable": sys.executable, "bundled_runtime": getattr(sys, "_MEIPASS", None),
                "core": core.__file__, "original_player_required": False}, indent=2), encoding="utf-8")
            return 0
        preview = "--preview-ui" in sys.argv
        testing = any(flag in sys.argv for flag in ("--self-test", "--check-ui"))
        profile = root/("ui-check" if testing else "ui-preview" if preview else "profile")
        profile.mkdir(exist_ok=True)
        config_path = profile/"new_swplayer_config.json"
        if testing:
            config = diagnostic_config(root)
        elif preview:
            config = core.load_config(root/"profile/new_swplayer_config.json")
        else:
            config = core.load_config(config_path)
        if not diagnostic:
            from sound_library import prepare_library
            migration = prepare_library(root/"Sound", config, config_path)
            if migration is not None:
                core.save_config(config, config_path)
        elif preview:
            from sound_library import apply_folder_lists
            config["_sound_root"] = str(root/"Sound")
            apply_folder_lists(config, root/"Sound")
        if not diagnostic:
            from game_lifecycle import apply_session_game_root
            game_pid = int(sys.argv[sys.argv.index("--game-pid")+1]) if "--game-pid" in sys.argv else None
            linked = apply_session_game_root(config, root, game_pid)
            if "--after-update" in sys.argv and game_pid is not None:
                # A Steam session might have ended while the player restarted.
                if not linked:
                    return 0
                config["_minimize_after_update"] = True
                try:
                    update = json.loads((profile/"update-status.json").read_text(encoding="utf-8-sig"))
                    if isinstance(update.get("resume_battle"), dict):
                        config["_resume_battle"] = update["resume_battle"]
                except (OSError, ValueError, AttributeError):
                    pass
        if testing or preview or not config_path.exists():
            core.save_config(config, config_path)
        event_name = "self-test-events.jsonl" if "--self-test" in sys.argv else "ui-check-events.jsonl" if testing else "preview-events.jsonl" if preview else "events.jsonl"
        player_extension.install(core, log_root, event_filename=event_name)
        if "--self-test" in sys.argv:
            import integration_checks
            integration_checks.run(core, player_extension, config, root)
            return 0
        from modern_ui import PlayerWindow
        window = PlayerWindow(core, config, config_path, dry_run="--dry-run" in sys.argv, preview=preview)
        lifecycle = None
        if not diagnostic:
            from game_lifecycle import GameLifecycle
            executable = sys.executable if getattr(sys, "frozen", False) else root/"StarwardPlayer.exe"
            lifecycle = GameLifecycle(window, root, executable, config, game_pid)
            window.lifecycle = lifecycle
            lifecycle.start()
        if "--check-ui" in sys.argv:
            def check_ui():
                try:
                    import ui_checks
                    ui_checks.run(window, root)
                finally:
                    window.close()
            window.root.after(500, check_ui)
        try:
            window.run()
            if "--check-ui" in sys.argv:
                report = json.loads((root/"diagnostics/ui-checks.json").read_text(encoding="utf-8"))
                if not report.get("passed"):
                    raise RuntimeError("Interface checks failed: "+report.get("error", "unknown"))
        finally:
            if lifecycle:
                lifecycle.close()
            window.monitor.stop()
        return 0
    except Exception:
        detail = traceback.format_exc()
        error_path = root/"launch-error.txt" if diagnostic else root/"profile/diagnostics/launch-error.txt"
        error_path.parent.mkdir(parents=True, exist_ok=True)
        error_path.write_text(detail, encoding="utf-8")
        if sys.stderr:
            print(detail, file=sys.stderr)
        return 1
    finally:
        if running:
            kernel.CloseHandle(running)
        if instance:
            kernel.ReleaseMutex(instance)
            kernel.CloseHandle(instance)


if __name__ == "__main__":
    sys.exit(main())

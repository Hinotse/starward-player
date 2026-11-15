"""Load the user's installed player and apply the local direct-state extension."""

import sys
import os

APP_ROOT = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(APP_ROOT, "diagnostics"), exist_ok=True)
_log_name = "self-test-launcher.log" if "--self-test" in sys.argv else "ui-check-launcher.log" if "--check-ui" in sys.argv else "preview-launcher.log" if "--preview-ui" in sys.argv else "inspect-launcher.log" if "--inspect" in sys.argv else "launcher.log"
_output = open(os.path.join(APP_ROOT, "diagnostics", _log_name), "w", encoding="utf-8", buffering=1)
sys.stdout = _output
sys.stderr = _output

try:
    import marshal
    import _struct as struct
    import zlib
    import _frozen_importlib

    with open(os.path.join(APP_ROOT, "original-player.txt"), encoding="utf-8-sig") as source:
        configured_player = source.read().strip()
        PLAYER_ROOT = os.path.abspath(configured_player if os.path.isabs(configured_player) else os.path.join(APP_ROOT, configured_player))
    INTERNAL = os.path.join(PLAYER_ROOT, "_internal")
    sys._MEIPASS = INTERNAL
    sys.frozen = True
    sys.path.insert(0, INTERNAL)
    _dll_directories = [os.add_dll_directory(INTERNAL)]
    archive_selector = os.path.join(APP_ROOT, "original-archive.txt")
    if os.path.isfile(archive_selector):
        with open(archive_selector, encoding="utf-8-sig") as source:
            configured_archive = source.read().strip()
        archive_path = configured_archive if os.path.isabs(configured_archive) else os.path.join(PLAYER_ROOT, configured_archive)
    else:
        archive_path = os.path.join(PLAYER_ROOT, "NEW_SWplayer.exe")
    with open(archive_path, "rb") as source:
        executable = source.read()
    cookie = executable.rfind(b"MEI\x0c\x0b\x0a\x0b\x0e")
    if cookie < 0:
        raise RuntimeError("The installed player is not a supported packaged build")
    _, archive_size, toc_offset, toc_size, python_version, _ = struct.unpack("!8sIIII64s", executable[cookie:cookie+88])
    if python_version != 311 or sys.version_info[:2] != (3, 11):
        raise RuntimeError("This extension requires the installed player's Python 3.11 runtime")
    archive_base = cookie + 88 - archive_size
    position = archive_base + toc_offset
    archive = {}
    while position < archive_base + toc_offset + toc_size:
        length, offset, stored, unpacked, compressed, entry_type = struct.unpack("!iIIIBc", executable[position:position+18])
        name = executable[position+18:position+length].split(b"\0", 1)[0].decode()
        data = executable[archive_base+offset:archive_base+offset+stored]
        archive[name] = (entry_type, zlib.decompress(data) if compressed else data)
        position += length
    pyz = archive["PYZ.pyz"][1]
    pyz_toc = dict(marshal.loads(pyz[struct.unpack("!i", pyz[8:12])[0]:]))

    class InstalledPlayerImporter:
        def find_spec(self, fullname, path=None, target=None):
            if fullname in pyz_toc:
                package, offset, size = pyz_toc[fullname]
            elif fullname in archive and archive[fullname][0] in (b"m", b"M"):
                package = archive[fullname][0] == b"M"
            else:
                return None
            spec = _frozen_importlib.ModuleSpec(fullname, self, is_package=bool(package))
            spec.origin = os.path.join(INTERNAL, *fullname.split("."), "__init__.pyc") if package else os.path.join(INTERNAL, *fullname.split(".")) + ".pyc"
            spec.has_location = True
            return spec

        def create_module(self, spec):
            return None

        def exec_module(self, module):
            if module.__spec__.submodule_search_locations is not None:
                module.__path__ = [os.path.dirname(module.__file__)]
            code = self.get_code(module.__name__)
            exec(code, module.__dict__)

        def get_code(self, fullname):
            if fullname in archive and archive[fullname][0] in (b"m", b"M"):
                return marshal.loads(archive[fullname][1])
            package, offset, size = pyz_toc[fullname]
            return marshal.loads(zlib.decompress(pyz[offset:offset+size]))

    _importer = InstalledPlayerImporter()
    sys.meta_path.insert(0, _importer)
    for name, (entry_type, data) in archive.items():
        if entry_type == b"s" and name.startswith("pyi_rth_"):
            exec(marshal.loads(data), {"__name__": name, "__file__": os.path.join(INTERNAL, name + ".py")})
    entry = {"__name__": "new_swplayer_entry", "__file__": os.path.join(INTERNAL, "new_swplayer.py")}
    exec(marshal.loads(archive["new_swplayer"][1]), entry)
    core = entry["core"]
    gui = entry["aero_gui"]

    if "--inspect" in sys.argv:
        import inspect
        import dis
        with open(os.path.join(APP_ROOT, "diagnostics", "api.txt"), "w", encoding="utf-8") as report:
            for cls_name, methods in {
                "LogBgmMonitor": ["__init__", "_run", "start", "stop"],
                "AudioPlayer": ["__init__", "play", "stop"],
                "PlaylistManager": ["choose"],
                "LogStateDetector": ["feed", "_accept"],
                "StateEvent": ["__init__"],
            }.items():
                cls = getattr(core, cls_name)
                for method_name in methods:
                    function = getattr(cls, method_name)
                    print(cls_name + "." + method_name, inspect.signature(function), file=report)
                    dis.dis(function, file=report)
            print("WINDOW", [(n, str(inspect.signature(getattr(gui.BgmPlayerWindow, n)))) for n in ["__init__", "start", "stop"]], file=report)
            print("ENTRY NAMES", list(entry), file=report)
            print("ENTRY BOOT TAIL", file=report)
            for instruction in list(dis.get_instructions(marshal.loads(archive["new_swplayer"][1])))[-65:]:
                print(instruction, file=report)
            print("GUI FUNCTIONS", [n for n,v in vars(gui).items() if inspect.isfunction(v)], file=report)
            if hasattr(core, "main"):
                print("ENTRY MAIN", core.main.__module__, inspect.signature(core.main), file=report)
                dis.dis(core.main, file=report)
            print("CONFIG GLOBALS", [(module.__name__, name, str(value)) for module in [core, gui] for name, value in vars(module).items() if "CONFIG" in name and not isinstance(value, dict)], file=report)
            for name in ["parse_args", "build_parser", "load_config", "save_config"]:
                if hasattr(core, name):
                    print("CORE FUNCTION", name, inspect.signature(getattr(core, name)), file=report)
                    dis.dis(getattr(core, name), file=report)
            print("PUBLIC AUDIO API", [(n, str(inspect.signature(v)) if callable(v) else type(v).__name__) for n,v in vars(core.AudioPlayer).items() if not n.startswith("_")], file=report)
            print("GUI CLASSES", [(n,str(inspect.signature(v))) for n,v in vars(gui).items() if inspect.isclass(v) and v.__module__ == gui.__name__], file=report)
            print("DURATION", inspect.signature(gui.read_audio_duration), file=report)
        print("Player loaded successfully for inspection")
    else:
        from pathlib import Path
        import json
        import shutil

        profile = Path(APP_ROOT) / "profile"
        profile.mkdir(exist_ok=True)
        profile_config = profile / "new_swplayer_config.json"
        if not profile_config.exists():
            source_config = Path(INTERNAL) / "new_swplayer_config.json"
            config = json.loads(source_config.read_text(encoding="utf-8-sig"))
            for playlist in config.get("tracks", {}).values():
                if isinstance(playlist, dict):
                    if "files" in playlist:
                        playlist["files"] = [str((Path(INTERNAL) / filename).resolve()) for filename in playlist["files"]]
                    if "path" in playlist:
                        playlist["path"] = str((Path(INTERNAL) / playlist["path"]).resolve())
            config["start_at_end"] = True
            config["direct_auto_start"] = True
            config["annotation_log"] = str(profile / "annotations.csv")
            profile_config.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
            shutil.copy2(source_config, profile / "original-config.backup.json")
        config = core.load_config(str(profile_config))
        preview = "--preview-ui" in sys.argv
        if preview or "--check-ui" in sys.argv:
            import copy
            config = copy.deepcopy(config)
            preview_folder = Path(APP_ROOT) / ("ui-preview" if preview else "ui-check")
            preview_folder.mkdir(exist_ok=True)
            profile_config = preview_folder / "new_swplayer_config.json"
            core.save_config(config, str(profile_config))
        import player_extension
        _event_name = "self-test-events.jsonl" if "--self-test" in sys.argv else "ui-check-events.jsonl" if "--check-ui" in sys.argv else "preview-events.jsonl" if preview else "events.jsonl"
        player_extension.install(core, gui, PLAYER_ROOT, APP_ROOT, event_filename=_event_name)
        if "--self-test" in sys.argv:
            import integration_checks
            integration_checks.run(core, player_extension, config, APP_ROOT)
        else:
            if "--check-ui" in sys.argv or preview:
                os.environ["SDL_AUDIODRIVER"] = "dummy"
            if "--legacy-ui" in sys.argv:
                window = gui.BgmPlayerWindow(config, profile_config, dry_run="--dry-run" in sys.argv)
            else:
                from modern_ui import PlayerWindow
                window = PlayerWindow(core, gui, config, profile_config, dry_run="--dry-run" in sys.argv, preview=preview)
            lifecycle = None
            if not preview and "--check-ui" not in sys.argv:
                from game_lifecycle import GameLifecycle
                game_pid = None
                if "--game-pid" in sys.argv:
                    game_pid = int(sys.argv[sys.argv.index("--game-pid")+1])
                lifecycle = GameLifecycle(window, APP_ROOT, sys.executable, config, game_pid)
                lifecycle.start()
            if "--check-ui" in sys.argv:
                def finish_ui_check():
                    try:
                        import ui_checks
                        ui_checks.run(window, APP_ROOT)
                    finally:
                        if hasattr(window, "close"):
                            window.close()
                        else:
                            window.stop()
                            window.root.destroy()
                window.root.after(500, finish_ui_check)
            try:
                window.run()
                if "--check-ui" in sys.argv:
                    report = json.loads((Path(APP_ROOT)/"diagnostics"/"ui-checks.json").read_text(encoding="utf-8"))
                    if not report.get("passed"):
                        raise RuntimeError("Interface checks failed: " + report.get("error", "unknown error"))
            finally:
                if lifecycle:
                    lifecycle.close()
                if getattr(window, "monitor", None):
                    window.monitor.stop()
except BaseException:
    import traceback
    traceback.print_exc()
    raise

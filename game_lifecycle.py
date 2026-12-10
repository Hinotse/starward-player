"""Coordinate the player with the exact game process started by its launcher."""

import ctypes as C
import hashlib
import json
import os
from pathlib import Path

from runtime_inspector import K32, W

K32.CreateEventW.argtypes = [C.c_void_p, W.BOOL, W.BOOL, C.c_wchar_p]
K32.CreateEventW.restype = W.HANDLE
K32.SetEvent.argtypes = [W.HANDLE]
K32.SetEvent.restype = W.BOOL
K32.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
K32.WaitForSingleObject.restype = W.DWORD
K32.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, C.c_wchar_p, C.POINTER(W.DWORD)]
K32.QueryFullProcessImageNameW.restype = W.BOOL
K32.GetProcessTimes.argtypes = [W.HANDLE, C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]
K32.GetProcessTimes.restype = W.BOOL


def close_event_name(executable):
    identity = os.path.abspath(str(executable)).lower().replace("/", "\\")
    return "Local\\StarwardPlayer.Close."+hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]


class ProcessWatch:
    def __init__(self, pid, allowed_paths, creation_time=None):
        self.handle = K32.OpenProcess(0x100000 | 0x1000, False, int(pid))
        if not self.handle:
            raise C.WinError(C.get_last_error())
        try:
            length = W.DWORD(32768)
            path = C.create_unicode_buffer(length.value)
            if not K32.QueryFullProcessImageNameW(self.handle, 0, path, C.byref(length)):
                raise C.WinError(C.get_last_error())
            allowed = {os.path.normcase(os.path.abspath(str(p))) for p in allowed_paths}
            if os.path.normcase(os.path.abspath(path.value)) not in allowed:
                raise ValueError("The session does not identify the configured game")
            stamps = [C.c_ulonglong() for _ in range(4)]
            if not K32.GetProcessTimes(self.handle, *[C.byref(value) for value in stamps]):
                raise C.WinError(C.get_last_error())
            self.creation_time = stamps[0].value
            if creation_time is not None and self.creation_time != int(creation_time):
                raise ValueError("The recorded game process has been replaced")
            self.pid = int(pid)
        except BaseException:
            self.close()
            raise

    @property
    def exited(self):
        result = K32.WaitForSingleObject(self.handle, 0)
        if result == 0xFFFFFFFF:
            raise C.WinError(C.get_last_error())
        return result == 0

    def close(self):
        if self.handle:
            K32.CloseHandle(self.handle)
            self.handle = None


def apply_session_game_root(config, app_root, requested_pid=None):
    """Follow the verified Steam game process, independent of the app location."""
    try:
        session = json.loads((Path(app_root)/"profile/game-session.json").read_text(encoding="utf-8-sig"))
        pid = int(session["pid"])
        if requested_pid is not None and pid != int(requested_pid):
            return False
        executable = Path(session["game_executable"])
        if not executable.is_absolute() or executable.name.lower() not in ("xzyplay.exe", "xzyjplauncher.exe"):
            return False
        watch = ProcessWatch(pid, [executable], session["creation_time"])
        try:
            if watch.exited:
                return False
        finally:
            watch.close()
        steam = executable.name.lower() == "xzyplay.exe"
        name = "StarWings Steam" if steam else "XZYJP Launcher"
        relative = "XZYPlay_Data/Logs" if steam else "XzyjpLauncher_Data/Logs"
        sources = config.setdefault("log_sources", [])
        source = next((item for item in sources if item.get("name") == name), None)
        if source is None:
            source = {"name": name, "log_relative_folder": relative}
            sources.append(source)
        source["game_root"] = str(executable.parent)
        source["log_relative_folder"] = relative
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


class GameLifecycle:
    def __init__(self, window, app_root, executable, config, game_pid=None):
        self.window = window
        self.session_path = Path(app_root)/"profile"/"game-session.json"
        self.allowed_paths = [Path(source["game_root"])/exe for source in config.get("log_sources", [])
                              if source.get("game_root") for exe in ("XZYPlay.exe", "XzyjpLauncher.exe")]
        self.event = K32.CreateEventW(None, False, False, close_event_name(executable))
        if not self.event:
            raise C.WinError(C.get_last_error())
        self.watch = None
        self.session_key = None
        self.closed = False
        self._read_session()
        if self.watch is None and game_pid is not None:
            try:
                self.watch = ProcessWatch(game_pid, self.allowed_paths)
            except (OSError, ValueError):
                # The game may already have exited while the player was loading.
                K32.SetEvent(self.event)

    def _read_session(self):
        try:
            session = json.loads(self.session_path.read_text(encoding="utf-8-sig"))
            key = (int(session["pid"]), int(session["creation_time"]))
            if key != self.session_key:
                watch = ProcessWatch(key[0], self.allowed_paths, key[1])
                if watch.exited:
                    watch.close()
                    return
                if self.watch:
                    self.watch.close()
                self.watch = watch
                self.session_key = key
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def poll_once(self):
        self._read_session()
        requested = K32.WaitForSingleObject(self.event, 0) == 0
        if self.watch:
            return self.watch.exited
        return requested

    def start(self):
        def tick():
            if self.closed or self.window.closed:
                return
            if self.poll_once():
                self.window.close()
                return
            self.window.root.after(250, tick)
        self.window.root.after(250, tick)

    def close(self):
        self.closed = True
        if self.watch:
            self.watch.close()
            self.watch = None
        if self.event:
            K32.CloseHandle(self.event)
            self.event = None

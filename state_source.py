"""Automatic attachment to the configured Starward process; read-only access."""

import ctypes as C
import hashlib
from pathlib import Path
import struct
import time

from runtime_inspector import Reader, K32, W
from outcome_observer import SUPPORTED_GAME_ASSEMBLY, OutcomeDetector, find_core, snapshot
from training_flow import TrainingSessionDetector
from automatic_flow import LobbySessionDetector


class PROCESSENTRY32W(C.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                ("th32DefaultHeapID", C.c_size_t), ("th32ModuleID", W.DWORD),
                ("cntThreads", W.DWORD), ("th32ParentProcessID", W.DWORD),
                ("pcPriClassBase", W.LONG), ("dwFlags", W.DWORD), ("szExeFile", W.WCHAR * 260)]


K32.Process32FirstW.argtypes = [W.HANDLE, C.POINTER(PROCESSENTRY32W)]
K32.Process32NextW.argtypes = [W.HANDLE, C.POINTER(PROCESSENTRY32W)]
K32.GetExitCodeProcess.argtypes = [W.HANDLE, C.POINTER(W.DWORD)]
K32.GetExitCodeProcess.restype = W.BOOL


def game_processes():
    handle = K32.CreateToolhelp32Snapshot(2, 0)
    if handle == C.c_void_p(-1).value:
        raise C.WinError(C.get_last_error())
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = C.sizeof(entry)
        more = K32.Process32FirstW(handle, C.byref(entry))
        while more:
            if entry.szExeFile.lower() in ("xzyplay.exe", "xzyjplauncher.exe"):
                yield entry.th32ProcessID
            more = K32.Process32NextW(handle, C.byref(entry))
    finally:
        K32.CloseHandle(handle)


class StateSource:
    def __init__(self, config, notify):
        self.roots = {Path(s["game_root"]).resolve() for s in config.get("log_sources", []) if s.get("game_root")}
        self.notify = notify
        self.reader = None
        self.core = None
        self.detector = OutcomeDetector()
        self.training = TrainingSessionDetector()
        self.lobby = LobbySessionDetector()
        self.next_attach = 0
        self.blocked = set()
        self.game_root = None

    def close(self):
        if self.reader:
            self.reader.close()
            self.reader = None
        self.core = None
        self.detector = OutcomeDetector()
        self.training = TrainingSessionDetector()
        self.lobby = LobbySessionDetector()

    def _attach(self, now):
        self.next_attach = now + 2
        for pid in game_processes():
            if pid in self.blocked:
                continue
            reader = None
            try:
                reader = Reader(pid)
                binary = Path(reader.modules["gameassembly.dll"]["path"])
                if binary.parent.resolve() not in self.roots:
                    reader.close()
                    continue
                with binary.open("rb") as source:
                    fingerprint = hashlib.file_digest(source, "sha256").hexdigest()
                if fingerprint != SUPPORTED_GAME_ASSEMBLY:
                    self.blocked.add(pid)
                    self.notify("direct_unavailable", reason="Game version not supported; using log results")
                    reader.close()
                    continue
                core = find_core(reader)
                self.reader, self.core = reader, core
                self.game_root = binary.parent
                self.detector = OutcomeDetector()
                self.training = TrainingSessionDetector()
                self.notify("direct_attached", pid=pid, game_root=str(self.game_root))
                return
            except (OSError, ValueError, KeyError, StopIteration, RuntimeError, struct.error) as error:
                if reader:
                    reader.close()
                if "field layout has changed" in str(error):
                    self.blocked.add(pid)
                    self.notify("direct_unavailable", reason="Game layout changed; using log results")
                else:
                    self.notify("direct_waiting", reason=str(error))

    def poll(self, now=None):
        now = time.monotonic() if now is None else now
        if not self.reader:
            if now >= self.next_attach:
                self._attach(now)
            if not self.reader:
                return []
        exit_code = W.DWORD()
        if not K32.GetExitCodeProcess(self.reader.handle, C.byref(exit_code)) or exit_code.value != 259:
            self.close()
            self.next_attach = now + 1
            self.notify("direct_waiting", reason="Waiting for Starward")
            return []
        try:
            data = snapshot(self.reader, self.core)
            events = self.training.update(data)+self.lobby.update(data)
            return events if data.get("training") else events+self.detector.update(data)
        except (OSError, ValueError, KeyError, StopIteration, struct.error):
            # Scene objects can be destroyed during a read. Try the next sample.
            return []

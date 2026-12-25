"""Starward Player's independent configuration, audio, playlists and log engine.

This module loads no code or libraries from NEW-SWplayer. Only documented
pygame APIs, Python's standard library and observed game log events are used.
"""
from dataclasses import dataclass
import copy
import fnmatch
import json
import os
from pathlib import Path
import random
import re
import threading

from automatic_flow import accepts_transition, ACTIVE_PAGE
from offline_flow import LOADING_CLOSED, offline_entry
from sound_library import apply_folder_lists

STATES = ("LOBBY", "MATCHING", "PREPARE", "BAN", "LOADING", "IN_GAME", "RESULT_WIN", "RESULT_LOSE")
direct_status = {"code": "waiting"}


def discover_game():
    candidates = [Path(__file__).resolve().parent.parent, Path(r"C:\SteamLibrary\steamapps\common\StarWings")]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        libraries = [steam]
        library_file = steam/"steamapps/libraryfolders.vdf"
        if library_file.is_file():
            libraries += [Path(value.replace("\\\\", "\\")) for value in re.findall(r'"path"\s+"([^"]+)"', library_file.read_text(encoding="utf-8"))]
        candidates += [library/"steamapps/common/StarWings" for library in libraries]
    except (OSError, ImportError):
        pass
    return next((str(path) for path in candidates if (path/"XZYPlay.exe").is_file()), "")


def default_config():
    return {
        "player_name": "", "player_name_2": "", "volume": .1, "crossfade_ms": 600,
        "poll_interval_sec": .2, "encoding": "utf-8", "start_at_end": True,
        "monitor_mode": "auto", "log_file_pattern": "Log_*.txt", "direct_auto_start": True,
        "battle_shuffle": True, "check_updates_on_start": True, "ui_language": "zh-TW", "ui_theme": "dark",
        "log_sources": [{"name": "StarWings Steam", "game_root": discover_game(), "log_relative_folder": "XZYPlay_Data/Logs"},
                        {"name": "XZYJP Launcher", "game_root": "", "log_relative_folder": "XzyjpLauncher_Data/Logs"}],
        "tracks": {state: {"files": [], "loop": state not in ("RESULT_WIN", "RESULT_LOSE")} for state in STATES},
    }


def load_config(path):
    path = Path(path)
    config = default_config()
    if path.is_file():
        saved = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(saved, dict):
            raise ValueError("The settings file must contain a JSON object")
        config.update(saved)
        for state in STATES:
            entry = saved.get("tracks", {}).get(state, {})
            files = entry.get("files", [entry["path"]] if entry.get("path") else [])
            config["tracks"][state] = {"files": [str((path.parent/name).resolve()) if not Path(name).is_absolute() else name for name in files],
                                       "loop": bool(entry.get("loop", state not in ("RESULT_WIN", "RESULT_LOSE")))}
    config["monitor_mode"] = "auto"
    config["volume"] = max(0, min(1, float(config["volume"])))
    return config


def save_config(config, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    saved = {key: value for key, value in config.items() if not key.startswith("_")}
    if config.get("sound_library_version") == 1:
        saved["tracks"] = {state: {"loop": bool(value.get("loop", False))} for state, value in config["tracks"].items()}
    temporary.write_text(json.dumps(saved, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    temporary.replace(path)


@dataclass(frozen=True)
class Track:
    state: str
    path: Path
    title: str
    loop: bool = False


@dataclass(frozen=True)
class StateEvent:
    source: str
    state: str
    line: str
    path: Path


class PlaylistManager:
    def __init__(self, playlists):
        self.playlists = playlists
        self.bags = {}
        self.last = {}
        self.random = random.Random()

    def choose(self, state):
        tracks = [track for track in self.playlists.get(state, []) if track.path.is_file()]
        if not tracks:
            return None
        bag = self.bags.get(state)
        if not bag:
            bag = list(tracks)
            self.random.shuffle(bag)
            if len(bag) > 1 and bag[-1].path == self.last.get(state):
                bag[0], bag[-1] = bag[-1], bag[0]
            self.bags[state] = bag
        track = bag.pop()
        self.last[state] = track.path
        return track

    def update(self, playlists):
        for state in set(self.playlists) | set(playlists):
            if self.playlists.get(state) != playlists.get(state):
                self.bags.pop(state, None)
        self.playlists = playlists


class AudioPlayer:
    def __init__(self, volume=.1, crossfade_ms=600, dry_run=False):
        self.volume = volume
        self.crossfade_ms = crossfade_ms
        self.dry_run = dry_run
        self._current = None
        self._paused = False
        self._resume_offset = 0
        self._mixer = None

    def _ready(self):
        if self._mixer is None:
            os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
            import pygame.mixer
            self._mixer = pygame.mixer
        if not self._mixer.get_init():
            self._mixer.init(frequency=48000, size=-16, channels=2, buffer=512)
        return self._mixer

    @property
    def current(self):
        return self._current

    @property
    def paused(self):
        return self._paused

    @property
    def playing(self):
        return bool(self._current and (self.dry_run or self._paused or
                    (self._mixer and self._mixer.get_init() and self._mixer.music.get_busy())))

    def play(self, track):
        if self._current == track and self.playing:
            return
        if not self.dry_run:
            mixer = self._ready()
            mixer.music.load(str(track.path))
            mixer.music.set_volume(self.volume)
            mixer.music.play(loops=-1 if track.loop else 0, fade_ms=max(0, self.crossfade_ms))
        self._current, self._paused = track, False
        self._resume_offset = 0

    def stop(self):
        if self._mixer and self._mixer.get_init():
            self._mixer.music.stop()
            self._mixer.music.unload()
        self._current, self._paused = None, False
        self._resume_offset = 0

    def toggle_pause(self):
        if not self._current:
            return
        self._paused = not self._paused
        if not self.dry_run and self._mixer and self._mixer.get_init():
            (self._mixer.music.pause if self._paused else self._mixer.music.unpause)()

    def resume_position(self, seconds):
        if self.dry_run or not self._current or not self.playing:
            return
        # SDL_mixer has format-dependent seeking support. Keep the same
        # track playing from the start when this decoder cannot seek.
        from pygame import error as MixerError
        try:
            position = float(seconds)
            if 0 < position < 86400 and self._current.path.suffix.lower() in (".ogg", ".mp3"):
                self._mixer.music.set_pos(position)
                self._resume_offset = position
        except (TypeError, ValueError, OverflowError, MixerError):
            pass

    def set_volume(self, value):
        self.volume = max(0, min(1, value))
        if self._mixer and self._mixer.get_init():
            self._mixer.music.set_volume(self.volume)

    def position_seconds(self):
        return self._resume_offset + max(0, self._mixer.music.get_pos()/1000) if self._mixer and self._mixer.get_init() else 0

    def duration_seconds(self, track):
        return self._ready().Sound(str(track.path)).get_length() if not self.dry_run else None


class LogStateDetector:
    def __init__(self, player_name="", player_name_2="", monitor_mode="auto"):
        self.monitor_mode = "auto"
        self.set_player_name(player_name)
        self.set_player_name_2(player_name_2)
        self.reset()

    def reset(self):
        self._phase = None
        self.offline_mode = None
        self._battle_end_seen = self._result_signal_seen = False

    def offline_phase(self, mode, phase):
        # Both the game state and the log can report the same visit, in
        # either order. Never regress from playback to a late loading event.
        if self.offline_mode == mode and self._phase in (phase, "IN_GAME"):
            return None
        self.offline_mode = mode
        self._phase = phase
        self._battle_end_seen = self._result_signal_seen = False
        return phase

    def set_player_name(self, value):
        self.player_names = set(filter(None, (name.strip() for name in value.splitlines())))

    def set_player_name_2(self, value):
        self.player_names_2 = set(filter(None, (name.strip() for name in value.splitlines())))

    @property
    def phase(self):
        return self._phase

    def result_started(self):
        # A player opened mid-match may not have seen ON GAME START. Treat
        # matchmaking teardown as part of the result until the real lobby.
        self._phase = "RESULT_PENDING"

    def _accept(self, state, text):
        return accepts_transition(self._phase, state, text, self._battle_end_seen, self._result_signal_seen)

    def feed(self, line):
        mode = offline_entry(line)
        if mode:
            return self.offline_phase(mode, "LOADING")
        if self.offline_mode:
            if LOADING_CLOSED.search(line) or "ON GAME START" in line:
                return self.offline_phase(self.offline_mode, "IN_GAME")
            if "Load State StateBattleNet" in line:
                self.reset()
                return None
            if "Load State StateLobby" in line or "LoadSceneAsync: LobbyMain" in line:
                self.reset()
            else:
                # Recorded events and matchmaking teardown are not live results.
                return None
        target = None
        if "Load State StateLobby" in line or "LoadSceneAsync: LobbyMain" in line:
            target = "LOBBY"
        elif "ON BATTLE END PUSH" in line:
            self._battle_end_seen = True
            if self._phase == "IN_GAME":
                self._phase = "RESULT_PENDING"
        elif "ON BATTLE RESULT PUSH" in line:
            self._result_signal_seen = True
        elif "upload sdk battle player " in line:
            result = re.search(r"upload sdk battle player (.*?) SubChannelId:.*?\bResult:(Win|Lose)\b", line)
            if result and result[1] in self.player_names | self.player_names_2:
                target = "RESULT_WIN" if result[2] == "Win" else "RESULT_LOSE"
        elif "ON GAME START" in line:
            target = "IN_GAME"
        elif ACTIVE_PAGE.search(line):
            if "PageBattleLoading.prefab" in line:
                target = "LOADING"
            elif "PageBattleBanPick" in line:
                target = "BAN"
            elif "PageMatchConfirm" in line:
                target = "PREPARE"
            elif "PageLobbyMain.prefab" in line:
                target = "LOBBY"
        elif "UpdateMatchDataInGamePush" in line or line.startswith("State:"):
            match = re.search(r"\bState:(Matching|Confirm(?:ed)?|Canceling|None)\b", line)
            if match:
                target = {"Matching": "MATCHING", "Confirm": "PREPARE", "Confirmed": "PREPARE", "Canceling": "LOBBY", "None": "LOBBY"}[match[1]]
        if not target or not self._accept(target, line):
            return None
        previous, self._phase = self._phase, target
        if target in ("LOBBY", "LOADING"):
            self._battle_end_seen = self._result_signal_seen = False
        # Duplicate game-start notifications are returned to the monitor, which
        # owns per-match song selection. Other duplicates need no notification.
        return target if target != previous or target == "IN_GAME" else None


def _load_log_sources(config):
    return [dict(source, folder=Path(source["game_root"])/source.get("log_relative_folder", "XZYPlay_Data/Logs"))
            for source in config.get("log_sources", []) if source.get("game_root")]


class LogTailer:
    """Tail the newest active game log; handle partial UTF-8 lines and rotation."""
    def __init__(self, config):
        self.sources = _load_log_sources(config)
        self.pattern = config.get("log_file_pattern", "Log_*.txt")
        # Existing installations store a regex; fresh standalone profiles use
        # a glob. Preserve either form instead of silently finding no log files.
        kind = config.get("log_file_pattern_type")
        if kind is None:
            kind = "regex" if "\\" in self.pattern or ".*" in self.pattern or any(token in self.pattern for token in "^$(){}") else "glob"
        if kind not in ("regex", "glob"):
            raise ValueError("Unknown game-log filename pattern type")
        self.filename_regex = re.compile(self.pattern, re.IGNORECASE) if kind == "regex" else None
        self.encoding = config.get("encoding", "utf-8")
        self.start_at_end = config.get("start_at_end", True)
        self.reset()

    def reset(self):
        self.current_path = None
        self.offset = 0
        self.partial = b""
        self.identity = None
        self.initial = True

    def poll(self):
        candidates = []
        for source in self.sources:
            try:
                for path in source["folder"].iterdir():
                    matches = self.filename_regex.fullmatch(path.name) if self.filename_regex else fnmatch.fnmatchcase(path.name.casefold(), self.pattern.casefold())
                    if matches and path.is_file():
                        candidates.append((path.stat().st_mtime_ns, path, source["name"]))
            except OSError:
                continue
        if not candidates:
            return []
        _, path, name = max(candidates, key=lambda item: (item[0], str(item[1])))
        try:
            with path.open("rb") as log:
                stat = os.fstat(log.fileno())
                identity = (stat.st_dev, stat.st_ino)
                changed = path != self.current_path or identity != self.identity
                if changed or stat.st_size < self.offset:
                    self.offset, self.partial = 0, b""
                    if self.initial and self.start_at_end:
                        self.offset = stat.st_size
                    self.initial = False
                self.current_path, self.identity = path, identity
                log.seek(self.offset)
                data = log.read(2*1024*1024)
                self.offset = log.tell()
            parts = (self.partial+data).split(b"\n")
            self.partial = parts.pop()[-1024*1024:]
            return [(name, path, part.decode(self.encoding, errors="replace").rstrip("\r")) for part in parts]
        except OSError:
            return []


class LogBgmMonitor:
    def __init__(self, config, on_event=None, dry_run=False, base_dir=None):
        self.config = copy.deepcopy(config)
        self.on_event = on_event
        self.base_dir = Path(base_dir or ".")
        self.stop_event = threading.Event()
        self.thread = None
        self.player = AudioPlayer(config.get("volume", .1), config.get("crossfade_ms", 600), dry_run)
        self.detector = LogStateDetector(config.get("player_name", ""), config.get("player_name_2", ""))
        self.tailer = LogTailer(config)
        self.poll_interval = max(.01, float(config.get("poll_interval_sec", .2)))
        self._last_event_path = None
        self.reload_playlists(config)

    def reload_playlists(self, config):
        self.sound_root = Path(config.get("_sound_root", self.base_dir.parent/"Sound"))
        apply_folder_lists(config, self.sound_root)
        playlists = {state: [Track(state, Path(name), Path(name).stem, bool(value.get("loop", False)))
                                 for name in value.get("files", [])] for state, value in config["tracks"].items()}
        changed = getattr(self, "playlists", None) != playlists
        self.playlists = playlists
        if hasattr(self, "playlist_manager"):
            self.playlist_manager.update(playlists)
        else:
            self.playlist_manager = PlaylistManager(playlists)
        return changed

    def _run(self):
        raise RuntimeError("The Starward event worker has not been initialized")

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, daemon=True, name="starward-playback")
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
            if self.thread.is_alive():
                return
            self.thread = None
        self.player.stop()

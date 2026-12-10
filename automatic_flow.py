"""Follow observed game events without a manually selected match mode."""

import re
from training_flow import install_training_flow, is_training_entry


MODE_LABELS = {"rank": "排位對戰", "casual": "休閒對戰", "custom": "自訂對戰", "training": "訓練場"}
TERMINAL = {"RESULT_WIN", "RESULT_LOSE"}
TYPE_PATTERN = re.compile(r"\bType:(\w+)")
ACTIVE_PAGE = re.compile(r"\[UI_LOG\].*\.prefab(?: IsShow:True|:Active)(?:\s|$)")


def accepts_transition(current, target, line, battle_end=False, result_signal=False):
    """Permit ranked, casual and room sequences while rejecting stale teardown."""
    if target == "LOBBY":
        if "Load State StateLobby" in line or "LoadSceneAsync: LobbyMain" in line:
            return True
        return current in {None, "LOBBY", "MATCHING", "PREPARE"} or (
            current == "BAN" and "State:Canceling" in line
        )
    if target in TERMINAL:
        return (battle_end or result_signal) and current in {"IN_GAME", "RESULT_PENDING"}
    allowed = {
        "MATCHING": {None, "LOBBY", "MATCHING"} | TERMINAL,
        "PREPARE": {None, "LOBBY", "MATCHING", "PREPARE"} | TERMINAL,
        "BAN": {None, "LOBBY", "MATCHING", "PREPARE", "BAN"} | TERMINAL,
        "LOADING": {None, "LOBBY", "MATCHING", "PREPARE", "BAN", "LOADING"} | TERMINAL,
        "IN_GAME": {None, "LOBBY", "MATCHING", "PREPARE", "BAN", "LOADING", "IN_GAME"},
    }
    return current in allowed.get(target, set())


def install_automatic_flow(core):
    def accept(detector, state, text):
        return accepts_transition(
            detector._phase, state, text,
            getattr(detector, "_battle_end_seen", False),
            getattr(detector, "_result_signal_seen", False),
        )

    core.LogStateDetector._accept = accept
    install_training_flow(core)


class MatchModeObserver:
    """Informational mode labels; playback never depends on identifying one."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.mode = None
        self.matchmaking_seen = False

    def observe(self, line):
        previous = self.mode
        if is_training_entry(line):
            self.mode = "training"
            self.matchmaking_seen = False
        if "Load State StateLobby" in line or "LoadSceneAsync: LobbyMain" in line:
            self.mode = None
            self.matchmaking_seen = False
        if "UpdateMatchDataInGamePush" in line:
            if "State:Matching" in line or "State:Confirm" in line:
                self.matchmaking_seen = True
            match = TYPE_PATTERN.search(line)
            if match:
                kind = match.group(1).lower()
                if any(token in kind for token in ("custom", "room", "league")):
                    self.mode = "custom"
                elif any(token in kind for token in ("rank", "ladder", "rated")):
                    self.mode = "rank"
                elif kind.startswith("normal") or "casual" in kind:
                    self.mode = "casual"
        if ACTIVE_PAGE.search(line):
            if "PageCustomRoom" in line or "PageLeagueMatch" in line:
                self.mode = "custom"
            elif "PageBattleBanPick" in line:
                if self.mode != "custom":
                    self.mode = "rank" if self.matchmaking_seen else "custom"
        return self.mode != previous


class LobbySessionDetector:
    """Announce entering the real lobby, including attachment after loading."""
    def __init__(self):
        self.state = None

    def update(self, data):
        state = data.get("state")
        if not state:
            return []
        previous, self.state = self.state, state
        return [{"event": "lobby_entered"}] if state == "StateLobby" and previous != state else []

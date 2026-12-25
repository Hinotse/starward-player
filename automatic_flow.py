"""Follow observed game events without a manually selected match mode."""

import re
from offline_flow import offline_entry


MODE_LABELS = {"rank": "排位對戰", "casual": "休閒對戰", "custom": "自訂對戰",
               "training": "訓練場", "replay": "對戰回放"}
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


class MatchModeObserver:
    """Informational mode labels; playback never depends on identifying one."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.mode = None
        self.matchmaking_seen = False

    def observe(self, line):
        previous = self.mode
        offline = offline_entry(line)
        if offline:
            self.mode = offline
            self.matchmaking_seen = False
        if self.mode in ("training", "replay"):
            if "Load State StateBattleNet" in line:
                self.reset()
            elif "Load State StateLobby" not in line and "LoadSceneAsync: LobbyMain" not in line:
                return self.mode != previous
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

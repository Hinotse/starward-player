"""Training and replay sessions have no normal online match-start event."""

import re


TRAINING_STATES = {"StateBattleTraining", "StateBattleTrainingV2"}
REPLAY_STATE = "StateBattleReplay"
ENTRY = re.compile(r"\bLoad State (?:[A-Za-z_]\w*\.)*(StateBattleTrainingV2|StateBattleTraining|StateBattleReplay)\b")
LOADING_CLOSED = re.compile(r"\[UI_LOG\]\s+PageBattleLoading\.prefab(?::(?:DisActive|Destory|Destroy)| IsShow:False)(?:\s|$)")


def offline_entry(line):
    match = ENTRY.search(line)
    if match:
        return "replay" if match[1] == REPLAY_STATE else "training"
    return None


class OfflineSessionDetector:
    """Emit one start per visit, even when playback is paused or repositioned."""

    def __init__(self):
        self.mode = None
        self.started = False

    def update(self, data):
        mode = next((key for key in ("replay", "training") if data.get(key)), None)
        state = data.get("state")
        if not mode and not state:
            return []
        events = []
        first = self.mode != mode
        if first:
            if self.mode:
                events.append({"event": self.mode+"_exited", "state": state})
            self.mode, self.started = mode, False
        if mode and not self.started:
            if data.get("ready"):
                self.started = True
                events.append({"event": mode+"_started"})
            elif first and not data.get("ended"):
                events.append({"event": mode+"_loading"})
        return events

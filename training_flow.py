"""Training-ground readiness, separate from online match-start notifications."""

import re

TRAINING_STATES = {"StateBattleTraining", "StateBattleTrainingV2"}
ENTRY = re.compile(r"\bLoad State (?:(?:[A-Za-z_]\w*)\.)*(StateBattleTrainingV2|StateBattleTraining)\b")
LOADING_CLOSED = re.compile(r"\[UI_LOG\]\s+PageBattleLoading\.prefab:(?:DisActive|Destory|Destroy)(?:\s|$)")


def is_training_entry(line):
    return bool(ENTRY.search(line))


def set_training_phase(detector, phase):
    detector._training_active = True
    detector._training_started = phase == "IN_GAME"
    detector._phase = phase
    detector._battle_end_seen = False
    detector._result_signal_seen = False


def clear_training(detector):
    detector._training_active = False
    detector._training_started = False


def install_training_flow(core):
    original_feed = core.LogStateDetector.feed
    original_reset = core.LogStateDetector.reset

    def reset(detector):
        original_reset(detector)
        clear_training(detector)

    def feed(detector, line):
        if is_training_entry(line):
            set_training_phase(detector, "LOADING")
            return "LOADING"
        if getattr(detector, "_training_active", False):
            if LOADING_CLOSED.search(line):
                if not getattr(detector, "_training_started", False):
                    set_training_phase(detector, "IN_GAME")
                    return "IN_GAME"
                return None
            if "Load State StateLobby" in line or "LoadSceneAsync: LobbyMain" in line:
                clear_training(detector)
                # Offline training has no battle-end/result notification to
                # unlock the original detector's return-to-lobby guard.
                detector._phase = "LOBBY"
                detector._battle_end_seen = False
                detector._result_signal_seen = False
                return "LOBBY"
            elif "Load State StateBattleNet" in line:
                clear_training(detector)
                detector._phase = None
        return original_feed(detector, line)

    core.LogStateDetector.reset = reset
    core.LogStateDetector.feed = feed


class TrainingSessionDetector:
    def __init__(self):
        self.active = False
        self.started = False

    def update(self, data):
        if not data.get("training"):
            if self.active:
                self.active = self.started = False
                return [{"event": "training_exited", "state": data.get("state")}]
            return []
        first = not self.active
        self.active = True
        if data.get("ready") and not self.started:
            self.started = True
            return [{"event": "training_started"}]
        if first and not data.get("ready"):
            return [{"event": "training_loading"}]
        return []

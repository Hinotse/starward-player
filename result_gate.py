"""Keep direct and later log results from restarting the same result music."""


class ResultGate:
    def __init__(self):
        self.battle_id = None
        self.played_state = None

    def attach(self, battle_id):
        if self.battle_id != battle_id:
            self.battle_id = battle_id
            self.played_state = None

    def new_log_battle(self):
        # The direct reader can attach before the delayed IN_GAME log arrives.
        # Keep that battle identity while rearming playback for the new match.
        self.played_state = None

    def allows_result(self, state):
        return state not in ("RESULT_WIN", "RESULT_LOSE") or self.played_state is None

    def played(self, state):
        if state in ("RESULT_WIN", "RESULT_LOSE"):
            self.played_state = state

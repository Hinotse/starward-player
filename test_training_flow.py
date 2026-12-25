import unittest

from automatic_flow import MatchModeObserver
from offline_flow import OfflineSessionDetector, offline_entry


class TrainingFlowTests(unittest.TestCase):
    def test_training_state_is_distinct_from_a_training_named_map_or_menu(self):
        self.assertEqual("training", offline_entry("[Info]:12:00:00:000 Load State TrainingV2.StateBattleTrainingV2 False"))
        self.assertEqual("training", offline_entry("Load State StateBattleTraining False"))
        for line in ["LoadSceneAsync: trainingV2", "[UI_LOG] PageTrainEnter.prefab:Active", "Load State StateBattleNet False"]:
            self.assertIsNone(offline_entry(line))

    def test_mode_label_uses_the_actual_state(self):
        mode = MatchModeObserver()
        mode.observe("UpdateMatchDataInGamePush State:Matching Type:Rank_2v2")
        mode.observe("LoadSceneAsync: trainingV2")
        self.assertEqual(mode.mode, "rank")
        mode.observe("Load State TrainingV2.StateBattleTrainingV2 False")
        self.assertEqual(mode.mode, "training")

    def test_ready_on_attachment_starts_music_once(self):
        tracker = OfflineSessionDetector()
        data = {"training": True, "ready": True, "state": "StateBattleTrainingV2"}
        self.assertEqual(tracker.update(data), [{"event": "training_started"}])
        self.assertEqual(tracker.update(data), [])

    def test_reset_or_practice_knockdown_does_not_change_song_or_emit_result(self):
        tracker = OfflineSessionDetector()
        tracker.update({"training": True, "ready": True})
        self.assertEqual(tracker.update({"training": True, "ready": False}), [])
        self.assertEqual(tracker.update({"training": True, "ready": True, "team_result": [1, 0]}), [])

    def test_exit_and_reentry_start_a_new_training_visit(self):
        tracker = OfflineSessionDetector()
        self.assertEqual(tracker.update({"training": True, "ready": False}), [{"event": "training_loading"}])
        self.assertEqual(tracker.update({"training": True, "ready": True}), [{"event": "training_started"}])
        self.assertEqual(tracker.update({"state": "StateLobby"}), [{"event": "training_exited", "state": "StateLobby"}])
        self.assertEqual(tracker.update({"state": "StateLobby"}), [])
        self.assertEqual(tracker.update({"training": True, "ready": True}), [{"event": "training_started"}])

    def test_switch_to_online_battle_does_not_force_lobby_music(self):
        tracker = OfflineSessionDetector()
        tracker.update({"training": True, "ready": True})
        self.assertEqual(tracker.update({"state": "StateBattleNet"}), [{"event": "training_exited", "state": "StateBattleNet"}])


if __name__ == "__main__":
    unittest.main()

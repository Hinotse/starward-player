import unittest

from automatic_flow import MatchModeObserver
from offline_flow import OfflineSessionDetector, offline_entry
from player_core import LogStateDetector


ENTRY = "[Info]:13:51:02:534  Load State StateBattleReplay False"
READY = "[Info]:13:51:14:911  [UI_LOG] PageBattleLoading.prefab:DisActive"
LOBBY = "Load State StateLobby False"


class ReplayTests(unittest.TestCase):
    def test_replay_menu_and_map_do_not_count_as_a_replay(self):
        observer = MatchModeObserver()
        for line in ("[REQUEST] Replay-10", "LoadSceneAsync: caveV2", "Load State StateBattleReplayMenu False",
                     "[UI_LOG] PageBattleReplay.prefab:Active", "Load State StateBattleNet False"):
            self.assertIsNone(offline_entry(line))
            self.assertFalse(observer.observe(line))
        self.assertTrue(observer.observe(ENTRY))
        self.assertEqual("replay", observer.mode)
        self.assertFalse(observer.observe("UpdateMatchDataInGamePush State:None Type:Normal_2v2"))
        self.assertTrue(observer.observe(LOBBY))
        self.assertIsNone(observer.mode)

    def test_two_visits_use_one_song_each_and_ignore_recorded_results(self):
        detector = LogStateDetector("Local")
        for _ in range(2):
            lines = [ENTRY, "[UI_LOG] PageBattleLoading.prefab IsShow:True", "LoadSceneAsync: caveV2",
                     READY, "[UI_LOG] PageBattleLoading.prefab:Destory", ENTRY, READY, "ON GAME START",
                     "ON BATTLE END PUSH", "ON BATTLE RESULT PUSH",
                     "upload sdk battle player Local SubChannelId:1 Result:Win", LOBBY, "LoadSceneAsync: LobbyMain"]
            self.assertEqual(["LOADING", "IN_GAME", "LOBBY"], list(filter(None, map(detector.feed, lines))))
        self.assertIsNone(detector.offline_mode)

    def test_only_replay_or_training_can_start_from_the_loading_page_close(self):
        for suffix in (":DisActive", ":Destory", ":Destroy", " IsShow:False"):
            detector = LogStateDetector()
            close = "[UI_LOG] PageBattleLoading.prefab"+suffix
            self.assertIsNone(detector.feed(close))
            detector.feed(ENTRY)
            self.assertEqual("IN_GAME", detector.feed(close))
            self.assertIsNone(detector.feed(close))

    def test_ready_before_log_does_not_restart_or_regress_to_loading(self):
        detector = LogStateDetector()
        self.assertEqual("IN_GAME", detector.offline_phase("replay", "IN_GAME"))
        for line in (ENTRY, READY, "[UI_LOG] PageBattleLoading.prefab:Active"):
            self.assertIsNone(detector.feed(line))
        self.assertIsNone(detector.offline_phase("replay", "LOADING"))
        self.assertEqual("IN_GAME", detector.phase)
        self.assertEqual("LOBBY", detector.feed(LOBBY))

    def test_replay_to_live_match_rearms_live_result(self):
        detector = LogStateDetector("Local")
        detector.feed(ENTRY)
        detector.feed(READY)
        detector.feed("Load State StateBattleNet False")
        self.assertIsNone(detector.feed(READY))
        self.assertEqual("IN_GAME", detector.feed("ON GAME START"))
        detector.feed("ON BATTLE END PUSH")
        self.assertEqual("RESULT_LOSE", detector.feed("upload sdk battle player Local SubChannelId:1 Result:Lose"))

    def test_seeking_pausing_and_end_do_not_reselect_or_trigger_result(self):
        detector = OfflineSessionDetector()
        playing = dict(state="StateBattleReplay", replay=True, ready=True)
        self.assertEqual([{"event": "replay_started"}], detector.update(playing))
        for transient in (dict(ready=False), dict(ready=True), dict(ended=True, ready=False), dict(team_result=(1, 0))):
            self.assertEqual([], detector.update(dict(playing, **transient)))
        self.assertEqual([], detector.update({}))
        self.assertEqual([{"event": "replay_exited", "state": "StateLobby"}], detector.update({"state": "StateLobby"}))
        self.assertEqual([{"event": "replay_loading"}], detector.update(dict(playing, ready=False)))
        self.assertEqual([{"event": "replay_started"}], detector.update(playing))

    def test_open_after_replay_ends_does_not_play_loading_music(self):
        tracker = OfflineSessionDetector()
        self.assertEqual([], tracker.update(dict(state="StateBattleReplay", replay=True, ready=False, ended=True)))
        self.assertEqual([{"event": "replay_started"}], tracker.update(dict(state="StateBattleReplay", replay=True, ready=True)))

    def test_leaving_during_loading_and_entering_training(self):
        detector = LogStateDetector()
        self.assertEqual("LOADING", detector.feed(ENTRY))
        self.assertEqual("LOBBY", detector.feed(LOBBY))
        self.assertIsNone(detector.feed(READY))
        self.assertEqual("LOADING", detector.feed("Load State TrainingV2.StateBattleTrainingV2 False"))
        self.assertEqual("IN_GAME", detector.feed(READY))
        self.assertEqual("training", detector.offline_mode)

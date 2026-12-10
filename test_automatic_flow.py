import unittest

from automatic_flow import MatchModeObserver, LobbySessionDetector, accepts_transition


class AutomaticFlowTests(unittest.TestCase):
    def test_lobby_attachment_and_reentry_emit_once_without_replaying_each_poll(self):
        detector = LobbySessionDetector()
        self.assertEqual([{"event": "lobby_entered"}], detector.update({"state": "StateLobby"}))
        self.assertEqual([], detector.update({"state": "StateLobby"}))
        self.assertEqual([], detector.update({}))
        self.assertEqual([], detector.update({"state": "StateLobby"}))
        self.assertEqual([], detector.update({"state": "StateBattleNet"}))
        self.assertEqual([{"event": "lobby_entered"}], detector.update({"state": "StateLobby"}))

    def test_ranked_casual_and_custom_paths(self):
        sequences = [
            ["LOBBY", "MATCHING", "PREPARE", "BAN", "LOADING", "IN_GAME"],
            ["LOBBY", "MATCHING", "PREPARE", "LOADING", "IN_GAME"],
            ["LOBBY", "BAN", "LOADING", "IN_GAME"],
            ["LOBBY", "LOADING", "IN_GAME"],
        ]
        for sequence in sequences:
            current = None
            for target in sequence:
                line = "Load State StateLobby" if target == "LOBBY" else "active game event"
                self.assertTrue(accepts_transition(current, target, line), (current, target))
                current = target

    def test_cancel_and_stale_teardown_do_not_interrupt_battle(self):
        for current in ("IN_GAME", "RESULT_PENDING", "RESULT_WIN", "RESULT_LOSE"):
            self.assertFalse(accepts_transition(current, "LOBBY", "State:None"))
        for target in ("MATCHING", "PREPARE", "BAN", "LOADING"):
            self.assertFalse(accepts_transition("IN_GAME", target, "stale page teardown"))
        self.assertTrue(accepts_transition("MATCHING", "LOBBY", "State:Canceling"))
        self.assertTrue(accepts_transition("IN_GAME", "LOBBY", "Load State StateLobby"))

    def test_result_requires_end_signal_and_does_not_repeat(self):
        self.assertFalse(accepts_transition("IN_GAME", "RESULT_WIN", "result"))
        self.assertTrue(accepts_transition("IN_GAME", "RESULT_WIN", "result", result_signal=True))
        self.assertTrue(accepts_transition("RESULT_PENDING", "RESULT_LOSE", "result", battle_end=True))
        self.assertFalse(accepts_transition("RESULT_WIN", "RESULT_WIN", "result", battle_end=True))

    def test_mode_labels_follow_game_not_the_saved_setting(self):
        observer = MatchModeObserver()
        observer.observe("UpdateMatchDataInGamePush State:Matching Type:Normal_2v2 Timestamp:1")
        self.assertEqual(observer.mode, "casual")
        observer.observe("Load State StateLobby")
        observer.observe("UpdateMatchDataInGamePush State:Matching Type:Rank_2v2 Timestamp:2")
        self.assertEqual(observer.mode, "rank")
        observer.observe("Load State StateLobby")
        observer.observe("[UI_LOG] PageCustomRoom.prefab IsShow:True")
        self.assertEqual(observer.mode, "custom")

    def test_custom_and_ranked_ban_inference_ignores_page_teardown(self):
        observer = MatchModeObserver()
        observer.observe("[UI_LOG] PageBattleBanPick1V1.prefab IsShow:True")
        self.assertEqual(observer.mode, "custom")
        observer.observe("Load State StateLobby")
        observer.observe("UpdateMatchDataInGamePush State:Matching Type:UnknownNewMode")
        observer.observe("[UI_LOG] PageBattleBanPick2V2.prefab:Active")
        self.assertEqual(observer.mode, "rank")
        observer.observe("Load State StateLobby")
        observer.observe("[UI_LOG] PageBattleBanPick2V2.prefab:DisActive")
        self.assertIsNone(observer.mode)


if __name__ == "__main__":
    unittest.main()

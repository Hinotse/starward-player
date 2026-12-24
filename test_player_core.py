import copy
import json
from pathlib import Path
import tempfile
import unittest

from player_core import LogStateDetector, LogTailer, PlaylistManager, Track, default_config, load_config, save_config


class IndependentEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_fresh_profile_needs_no_original_program_and_preserves_import(self):
        path = self.root/"profile/settings.json"
        config = load_config(path)
        self.assertEqual(set(config["tracks"]), {"LOBBY", "MATCHING", "PREPARE", "BAN", "LOADING", "IN_GAME", "RESULT_WIN", "RESULT_LOSE"})
        config["player_name"] = "測試玩家"
        config["tracks"]["IN_GAME"]["files"] = ["song.mp3"]
        config["custom_preference"] = "keep"
        save_config(config, path)
        restored = load_config(path)
        self.assertEqual(restored["player_name"], "測試玩家")
        self.assertEqual(restored["custom_preference"], "keep")
        self.assertEqual(restored["tracks"]["IN_GAME"]["files"], [str((path.parent/"song.mp3").resolve())])
        self.assertFalse((self.root/"_internal").exists())

    def test_partial_legacy_config_gets_all_missing_playlists(self):
        path = self.root/"settings.json"
        path.write_text(json.dumps({"tracks": {"IN_GAME": {"files": ["song.mp3"], "loop": False}}}))
        config = load_config(path)
        self.assertEqual(len(config["tracks"]), 8)
        self.assertFalse(config["tracks"]["IN_GAME"]["loop"])

    def test_result_matches_exact_configured_account_after_end(self):
        detector = LogStateDetector("玩家\nAnother Account", "Other Player")
        detector.feed("ON GAME START")
        self.assertIsNone(detector.feed("upload sdk battle player 玩家 SubChannelId:1 Result:Win"))
        detector.feed("ON BATTLE END PUSH")
        self.assertIsNone(detector.feed("upload sdk battle player 玩家2 SubChannelId:1 Result:Lose"))
        self.assertEqual(detector.feed("upload sdk battle player 玩家 SubChannelId:1 Result:Win"), "RESULT_WIN")
        self.assertIsNone(detector.feed("upload sdk battle player 玩家 SubChannelId:1 Result:Win"))

    def test_second_account_and_unicode_spaces(self):
        detector = LogStateDetector("Main", "測試 玩家")
        detector.feed("ON GAME START")
        detector.feed("ON BATTLE RESULT PUSH")
        self.assertEqual("RESULT_LOSE", detector.feed("upload sdk battle player 測試 玩家 SubChannelId:1 Result:Lose"))

    def test_mid_match_attach_ignores_matchmaking_reset_until_real_lobby(self):
        detector = LogStateDetector("Local")
        detector.result_started()
        self.assertIsNone(detector.feed("UpdateMatchDataInGamePush State:None Type:None Timestamp:0"))
        self.assertIsNone(detector.feed("ON GAME START"))
        self.assertIsNone(detector.feed("ON BATTLE END PUSH"))
        self.assertIsNone(detector.feed("ON BATTLE RESULT PUSH"))
        self.assertEqual("RESULT_WIN", detector.feed("upload sdk battle player Local SubChannelId:1 Result:Win"))
        self.assertEqual("LOBBY", detector.feed("Load State StateLobby False"))

    def test_page_teardown_does_not_start_another_song(self):
        detector = LogStateDetector()
        self.assertIsNone(detector.feed("[UI_LOG] PageBattleLoading.prefab:DisActive"))
        self.assertEqual("LOADING", detector.feed("[UI_LOG] PageBattleLoading.prefab:Active"))
        self.assertEqual("IN_GAME", detector.feed("ON GAME START"))
        self.assertIsNone(detector.feed("[UI_LOG] PageBattleLoading.prefab IsShow:True"))

    def test_shuffle_bag_exhaustion_and_no_repeat_between_bags(self):
        files = [self.root/f"{index}.wav" for index in range(3)]
        for path in files:
            path.touch()
        manager = PlaylistManager({"IN_GAME": [Track("IN_GAME", path, path.stem) for path in files]})
        manager.random.seed(12)
        songs = [manager.choose("IN_GAME").path for _ in range(18)]
        for start in range(0, 18, 3):
            self.assertEqual(set(files), set(songs[start:start+3]))
        self.assertTrue(all(a != b for a, b in zip(songs, songs[1:])))

    def tailer(self, start_at_end=True):
        config = default_config()
        config["log_sources"] = [{"name": "Test", "game_root": str(self.root), "log_relative_folder": "logs"}]
        config["start_at_end"] = start_at_end
        (self.root/"logs").mkdir(exist_ok=True)
        return LogTailer(config)

    def test_tail_skips_history_keeps_partial_utf8_and_handles_truncation(self):
        tailer = self.tailer()
        path = self.root/"logs/Log_1.txt"
        path.write_bytes(b"old result\n")
        self.assertEqual([], tailer.poll())
        value = "玩家開始\n".encode()
        with path.open("ab") as output:
            output.write(value[:4])
        self.assertEqual([], tailer.poll())
        with path.open("ab") as output:
            output.write(value[4:])
        self.assertEqual("玩家開始", tailer.poll()[0][2])
        path.write_bytes(b"new\n")
        self.assertEqual("new", tailer.poll()[0][2])

    def test_new_log_is_read_from_start_after_rotation(self):
        tailer = self.tailer()
        first = self.root/"logs/Log_1.txt"
        first.write_bytes(b"old\n")
        tailer.poll()
        second = self.root/"logs/Log_2.txt"
        second.write_bytes(b"ON GAME START\n")
        self.assertEqual("ON GAME START", tailer.poll()[0][2])
        self.assertEqual(second, tailer.current_path)

    def test_existing_regex_profile_finds_the_daily_log_and_filters_other_files(self):
        tailer = self.tailer(False)
        config = default_config()
        config.update(log_file_pattern=r"Log_\d{4}_\d{2}_\d{2}\.txt", start_at_end=False)
        config["log_sources"] = [{"name": "Test", "game_root": str(self.root), "log_relative_folder": "logs"}]
        (self.root/"logs/Log_2026_12_10.txt").write_text("ON GAME START\n")
        (self.root/"logs/Log_invalid.txt").write_text("wrong file\n")
        tailer = LogTailer(config)
        self.assertEqual(["ON GAME START"], [line for _, _, line in tailer.poll()])
        self.assertEqual("Log_2026_12_10.txt", tailer.current_path.name)

    def test_legacy_regex_still_skips_old_results_and_reads_new_events(self):
        self.tailer()
        config = default_config()
        config["log_file_pattern"] = r"Log_\d{4}_\d{2}_\d{2}\.txt"
        config["log_sources"] = [{"name": "Test", "game_root": str(self.root), "log_relative_folder": "logs"}]
        path = self.root/"logs/Log_2026_12_10.txt"
        path.write_text("ON BATTLE RESULT PUSH\n")
        tailer = LogTailer(config)
        self.assertEqual([], tailer.poll())
        self.assertEqual(path, tailer.current_path)
        with path.open("a") as output:
            output.write("Load State StateLobby\n")
        self.assertEqual("Load State StateLobby", tailer.poll()[0][2])

    def test_explicit_glob_pattern_type_is_respected(self):
        self.tailer()
        config = default_config()
        config.update(log_file_pattern="Log.*", log_file_pattern_type="glob", start_at_end=False)
        config["log_sources"] = [{"name": "Test", "game_root": str(self.root), "log_relative_folder": "logs"}]
        (self.root/"logs/Log.txt").write_text("expected\n")
        (self.root/"logs/Log_2026_12_10.txt").write_text("not a glob match\n")
        self.assertEqual("expected", LogTailer(config).poll()[0][2])


if __name__ == "__main__":
    unittest.main()

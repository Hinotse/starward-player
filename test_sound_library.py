import json
from pathlib import Path
import tempfile
import unittest

from player_core import default_config, save_config, PlaylistManager, Track
from sound_library import FOLDERS, apply_folder_lists, ensure_folders, prepare_library, scan_folders


class SoundLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = Path(self.temp.name)
        self.sound = self.app/"Sound"
        self.settings = self.app/"profile/settings.json"

    def audio(self, name, content=b"audio"):
        path = self.app/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_categories_and_rank_selection_folder_are_created(self):
        ensure_folders(self.sound)
        self.assertEqual("rank", FOLDERS["BAN"])
        self.assertTrue({"lobby", "battle", "loading", "win", "lose", "rank"}.issubset({path.name for path in self.sound.iterdir()}))

    def test_scan_reads_audio_recursively_and_tracks_additions_and_removals(self):
        ensure_folders(self.sound)
        second = self.audio("Sound/battle/song2.MP3")
        tenth = self.audio("Sound/battle/song10.ogg")
        nested = self.audio("Sound/lobby/album/曲目.wav")
        self.audio("Sound/battle/readme.txt")
        self.audio("Sound/unclassified.mp3")
        lists = scan_folders(self.sound)
        self.assertEqual([second, tenth], lists["IN_GAME"])
        self.assertEqual([nested], lists["LOBBY"])
        second.unlink()
        self.assertEqual([tenth], scan_folders(self.sound)["IN_GAME"])

    def test_migration_moves_local_music_and_copies_external_music_without_losing_bytes(self):
        battle = self.audio("Sound/bgm/戰鬥.mp3", b"battle bytes")
        win = self.audio("external/victory.wav", b"win bytes")
        config = default_config()
        config["tracks"]["IN_GAME"].update(files=[str(battle)], loop=False)
        config["tracks"]["RESULT_WIN"]["files"] = [str(win)]
        save_config(config, self.settings)
        old_settings = self.settings.read_bytes()
        report = prepare_library(self.sound, config, self.settings)
        self.assertFalse(report["errors"])
        self.assertFalse(battle.exists())
        self.assertEqual(b"battle bytes", (self.sound/"battle/戰鬥.mp3").read_bytes())
        self.assertEqual(b"win bytes", (self.sound/"win/victory.wav").read_bytes())
        self.assertTrue(win.exists())
        self.assertFalse(config["tracks"]["IN_GAME"]["loop"])
        backup = next(self.settings.parent.glob("maintenance/music-folders-*/settings-before.json"))
        self.assertEqual(old_settings, backup.read_bytes())

    def test_same_named_different_songs_are_not_overwritten(self):
        original = self.audio("Sound/battle/song.mp3", b"existing song")
        old = self.audio("Sound/bgm/song.mp3", b"different song")
        config = default_config()
        config["tracks"]["IN_GAME"]["files"] = [str(old)]
        report = prepare_library(self.sound, config, self.settings)
        self.assertFalse(report["errors"])
        self.assertEqual(b"existing song", original.read_bytes())
        self.assertEqual({b"existing song", b"different song"}, {path.read_bytes() for path in (self.sound/"battle").glob("*.mp3")})

    def test_one_source_used_by_multiple_phases_remains_available(self):
        old = self.audio("Sound/common.mp3")
        config = default_config()
        for state in ("RESULT_WIN", "RESULT_LOSE"):
            config["tracks"][state]["files"] = [str(old)]
        prepare_library(self.sound, config, self.settings)
        self.assertTrue(old.exists())
        self.assertTrue((self.sound/"win/common.mp3").exists())
        self.assertTrue((self.sound/"lose/common.mp3").exists())

    def test_folder_mode_does_not_persist_imported_paths_or_restore_deleted_songs(self):
        external = self.audio("external/song.mp3")
        config = default_config()
        config["tracks"]["LOBBY"]["files"] = [str(external)]
        prepare_library(self.sound, config, self.settings)
        save_config(config, self.settings)
        saved = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertNotIn("_sound_root", saved)
        self.assertTrue(all("files" not in item for item in saved["tracks"].values()))
        (self.sound/"lobby/song.mp3").unlink()
        prepare_library(self.sound, config, self.settings)
        self.assertEqual([], config["tracks"]["LOBBY"]["files"])
        self.assertTrue(external.exists())

    def test_unrelated_folder_changes_preserve_battle_shuffle_bag(self):
        a = self.audio("Sound/battle/a.mp3")
        b = self.audio("Sound/battle/b.mp3")
        battle = [Track("IN_GAME", path, path.stem) for path in (a, b)]
        manager = PlaylistManager({"IN_GAME": battle, "LOBBY": []})
        manager.choose("IN_GAME")
        remaining = list(manager.bags["IN_GAME"])
        lobby = self.audio("Sound/lobby/new.mp3")
        manager.update({"IN_GAME": battle, "LOBBY": [Track("LOBBY", lobby, lobby.stem)]})
        self.assertEqual(remaining, manager.bags["IN_GAME"])


if __name__ == "__main__":
    unittest.main()

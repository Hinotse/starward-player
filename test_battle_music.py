from pathlib import Path
from types import SimpleNamespace
import unittest

from battle_music import choose_battle_track


def monitor(shuffle=True):
    tracks = [SimpleNamespace(path=Path(name)) for name in ("a.mp3", "b.mp3", "c.mp3")]
    return SimpleNamespace(config={"battle_shuffle": shuffle}, playlists={"IN_GAME": tracks},
                           playlist_manager=SimpleNamespace(choose=lambda state: tracks[2]))


class BattleMusicTests(unittest.TestCase):
    def test_shuffle_uses_existing_engine_bag(self):
        state = monitor()
        self.assertEqual(choose_battle_track(state).path, Path("c.mp3"))

    def test_ordered_mode_follows_playlist_and_wraps(self):
        state = monitor(False)
        self.assertEqual([choose_battle_track(state).path.name for _ in range(4)], ["a.mp3", "b.mp3", "c.mp3", "a.mp3"])

    def test_changed_playlist_and_mode_reset_order(self):
        state = monitor(False)
        choose_battle_track(state)
        state.playlists["IN_GAME"].reverse()
        self.assertEqual(choose_battle_track(state).path.name, "c.mp3")
        state.config["battle_shuffle"] = True
        choose_battle_track(state)
        state.config["battle_shuffle"] = False
        self.assertEqual(choose_battle_track(state).path.name, "c.mp3")

    def test_empty_playlist_is_supported(self):
        state = monitor()
        state.playlists["IN_GAME"] = []
        self.assertIsNone(choose_battle_track(state))


if __name__ == "__main__":
    unittest.main()

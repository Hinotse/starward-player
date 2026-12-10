from pathlib import Path
from unittest.mock import patch
import unittest

from steam_setup import executable_path, steam_launch_option


class SteamSetupTests(unittest.TestCase):
    def test_exact_quoted_command_supports_spaces_and_unicode(self):
        executable = Path(r"D:\工具與音樂\Player folder\StarwardPlayer.exe")
        self.assertEqual(f'"{executable}" --launch-game %command%', steam_launch_option(executable))

    def test_command_tracks_the_current_executable_after_relocation(self):
        first = str(Path(r"D:\Apps\StarwardPlayer.exe"))
        second = str(Path(r"E:\Other folder\StarwardPlayer.exe"))
        with patch("steam_setup.sys.frozen", True, create=True), patch("steam_setup.sys.executable", first):
            self.assertIn(first, steam_launch_option())
        with patch("steam_setup.sys.frozen", True, create=True), patch("steam_setup.sys.executable", second):
            self.assertEqual(Path(second), executable_path())
            self.assertIn(second, steam_launch_option())
            self.assertNotIn(first, steam_launch_option())

    def test_percent_command_is_not_quoted_as_one_literal_argument(self):
        command = steam_launch_option(Path(r"C:\Player\StarwardPlayer.exe"))
        self.assertTrue(command.endswith(" --launch-game %command%"))
        self.assertNotIn('"%command%"', command)


if __name__ == "__main__":
    unittest.main()

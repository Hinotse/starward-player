import json
from pathlib import Path
import tempfile
import unittest

from production_layout import archive_retired_files


class ProductionLayoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def owned(self):
        (self.root/"standalone-install.json").write_text(json.dumps({"product": "Starward Player"}))

    def test_known_support_files_are_recoverable_and_personal_files_are_preserved(self):
        self.owned()
        for name in ("bootstrap.py", "modern_ui.py", "StarwardPlayer.Diagnostics.exe", "__pycache__/bootstrap.cpython-312.pyc"):
            path = self.root/name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"old support code")
        personal = {"profile/new_swplayer_config.json": b"personal settings", "Sound/music.ogg": b"personal music",
                    "custom_script.py": b"custom code", "StarwardPlayer.exe": b"active application", "LaunchStarward.bat": b"steam launch"}
        for name, data in personal.items():
            path = self.root/name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
        originals = {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        moved = archive_retired_files(self.root)
        self.assertEqual(5, len(moved))
        archive = next(path for path in (self.root/"profile/maintenance").iterdir() if path.is_dir())
        for entry in moved:
            self.assertEqual(originals[entry["path"]], (archive/entry["path"]).read_bytes())
            self.assertFalse((self.root/entry["path"]).exists())
        for name, data in personal.items():
            self.assertEqual(data, (self.root/name).read_bytes())
        self.assertEqual([], archive_retired_files(self.root))

    def test_git_checkout_is_never_cleaned(self):
        self.owned()
        (self.root/".git").write_text("gitdir: elsewhere")
        (self.root/"bootstrap.py").write_text("source code")
        self.assertEqual([], archive_retired_files(self.root))
        self.assertTrue((self.root/"bootstrap.py").exists())

    def test_arbitrary_folder_without_application_marker_is_not_cleaned(self):
        (self.root/"bootstrap.py").write_text("unrelated source")
        self.assertEqual([], archive_retired_files(self.root))
        self.assertTrue((self.root/"bootstrap.py").exists())

    def test_links_to_other_files_are_not_moved(self):
        self.owned()
        original = self.root/"personal.txt"
        original.write_text("personal data")
        link = self.root/"bootstrap.py"
        try:
            link.symlink_to(original)
        except OSError:
            self.skipTest("Creating symbolic links is not permitted on this Windows installation")
        moved = archive_retired_files(self.root)
        self.assertFalse(any(entry["path"] == "bootstrap.py" for entry in moved))
        self.assertTrue(link.is_symlink())
        self.assertEqual("personal data", original.read_text())


if __name__ == "__main__":
    unittest.main()

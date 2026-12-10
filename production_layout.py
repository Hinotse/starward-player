"""Retire external development files from older application installations."""
import hashlib
import json
import os
from pathlib import Path


RETIRED_FILES = (
    "app_paths.py", "automatic_flow.py", "battle_music.py", "bootstrap.py",
    "diagnostic_audio.py", "game_lifecycle.py", "integration_checks.py",
    "modern_ui.py", "native_drop.py", "outcome_observer.py", "player_core.py",
    "player_extension.py", "production_layout.py", "result_gate.py",
    "runtime_inspector.py", "state_source.py", "training_flow.py", "ui_checks.py",
    "update_service.py", "GameLauncher.cs", "StarwardWithBGM.cs", "Install.ps1",
    "StarwardPlayer.Diagnostics.exe", "INSTALL.txt", "USAGE.txt", "NOTICE.txt",
    "StarwardPlayer.INSTALL.txt", "StarwardPlayer.USAGE.txt", "StarwardPlayer.NOTICE.txt",
    "StarwardPlayer.README.md", "StarwardPlayer.THIRD_PARTY_NOTICES.txt",
    "StarwardPlayer.BUNDLED-LICENSES.txt",
    # Preserve existing Steam shortcuts which directly name the old launcher.
    "StarwardPlayer.Updater.exe", "VERSION",
    "README.md", "THIRD_PARTY_NOTICES.txt", "BUNDLED-LICENSES.txt",
    "release-manifest.json", "standalone-install.json",
)


def archive_retired_files(root):
    """Move only known old support files into a recoverable profile archive.

    User music, settings, custom files, runtime files and Git checkouts are
    excluded. Nothing is recursively removed or moved through filesystem links.
    """
    root = Path(root).resolve()
    if (root/".git").exists():
        return []
    owned = False
    for name in ("standalone-install.json", "release-manifest.json", "profile/maintenance/layout-migration.json"):
        try:
            marker = json.loads((root/name).read_text(encoding="utf-8-sig"))
            owned = owned or marker.get("product") == "Starward Player"
        except (OSError, ValueError, AttributeError):
            continue
    if not owned:
        return []
    candidates = [root/name for name in RETIRED_FILES]
    cache = root/"__pycache__"
    if cache.is_dir() and not cache.is_symlink() and not getattr(cache, "is_junction", lambda: False)():
        stems = {Path(name).stem for name in RETIRED_FILES if name.endswith(".py")}
        try:
            candidates += [path for path in cache.iterdir() if path.suffix == ".pyc" and path.name.split(".")[0] in stems]
        except OSError:
            pass
    archive = root/"profile/maintenance"/("retired-support-"+os.urandom(8).hex())
    if not archive.resolve().is_relative_to(root):
        return []
    moved = []
    for path in candidates:
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root):
            continue
        relative = path.relative_to(root)
        target = archive/relative
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            path.rename(target)
            moved.append({"path": str(relative), "sha256": digest})
        except OSError:
            # A running diagnostic host or a read-only old file can be retried
            # next startup without stopping the player.
            continue
    if moved:
        try:
            (archive/"manifest.json").write_text(json.dumps({"files": moved}, ensure_ascii=False, indent=2), encoding="utf-8")
            (root/"profile/maintenance/layout-migration.json").write_text(json.dumps({"product": "Starward Player"}), encoding="utf-8")
        except OSError:
            pass
    if cache.is_dir() and not cache.is_symlink() and not getattr(cache, "is_junction", lambda: False)():
        try:
            cache.rmdir()
        except OSError:
            pass
    return moved

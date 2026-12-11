"""Audio lists derived from the Sound directory, never imported song lists."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import shutil


FOLDERS = {
    "LOBBY": "lobby", "MATCHING": "matching", "PREPARE": "prepare", "BAN": "rank",
    "LOADING": "loading", "IN_GAME": "battle", "RESULT_WIN": "win", "RESULT_LOSE": "lose",
}
AUDIO_TYPES = {".mp3", ".ogg", ".wav"}


def ensure_folders(root):
    root = Path(root)
    for name in FOLDERS.values():
        (root/name).mkdir(parents=True, exist_ok=True)


def _sort_key(path):
    return [int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", str(path))]


def scan_folders(root):
    root = Path(root)
    result = {}
    for state, name in FOLDERS.items():
        files = []
        for folder, directories, names in os.walk(root/name, followlinks=False):
            directories[:] = [item for item in directories if not item.startswith(".")]
            for filename in names:
                path = Path(folder)/filename
                if not filename.startswith(".") and path.suffix.lower() in AUDIO_TYPES and path.is_file():
                    files.append(path.resolve())
        result[state] = sorted(set(files), key=_sort_key)
    return result


def apply_folder_lists(config, root):
    lists = scan_folders(root)
    for state, paths in lists.items():
        config.setdefault("tracks", {}).setdefault(state, {"loop": state not in ("RESULT_WIN", "RESULT_LOSE")})["files"] = [str(path) for path in paths]
    return lists


def _digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def prepare_library(root, config, config_path):
    """One-time, journalled migration of old selections into their folders.

    Files already in the right folder are left alone. Old files inside Sound
    can be renamed into place; external/shared files are copied and verified.
    Existing destinations are never overwritten and original settings remain
    recoverable in profile/maintenance.
    """
    root, config_path = Path(root).resolve(), Path(config_path)
    ensure_folders(root)
    config["_sound_root"] = str(root)
    if config.get("sound_library_version") == 1:
        apply_folder_lists(config, root)
        return None
    old = [(state, Path(os.path.abspath(filename))) for state in FOLDERS
           for filename in config.get("tracks", {}).get(state, {}).get("files", [])]
    counts = Counter(path for _, path in old)
    journal = {"source": "legacy selections", "sound_root": str(root), "actions": [], "errors": []}
    directory = config_path.parent/"maintenance"/("music-folders-"+os.urandom(8).hex())
    if old:
        directory.mkdir(parents=True, exist_ok=True)
        if config_path.is_file():
            shutil.copy2(config_path, directory/"settings-before.json")
    for state, source in old:
        try:
            folder = (root/FOLDERS[state]).resolve()
            if source.is_relative_to(folder):
                continue
            if not source.is_file():
                journal["errors"].append({"source": str(source), "reason": "file missing"})
                continue
            digest = _digest(source)
            target = folder/source.name
            suffix = 0
            while target.exists() and _digest(target) != digest:
                suffix += 1
                target = folder/(source.stem+"-"+digest[:8]+("-"+str(suffix) if suffix>1 else "")+source.suffix)
            if not target.resolve().is_relative_to(root):
                raise ValueError("Destination escapes the Sound directory")
            if target.exists():
                journal["actions"].append({"source": str(source), "target": str(target), "action": "already present"})
                continue
            action = "move" if source.is_relative_to(root) and source.resolve().is_relative_to(root) and counts[source] == 1 and not source.is_symlink() else "copy"
            entry = {"source": str(source), "target": str(target), "sha256": digest, "action": action, "complete": False}
            journal["actions"].append(entry)
            (directory/"migration.json").write_text(json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8")
            if action == "move":
                source.rename(target)
            else:
                shutil.copy2(source, target)
            if _digest(target) != digest:
                raise OSError("Copied audio checksum mismatch")
            entry["complete"] = True
        except (OSError, ValueError) as error:
            journal["errors"].append({"source": str(source), "reason": str(error)})
    if old:
        (directory/"migration.json").write_text(json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8")
        legacy = root/"bgm"
        if legacy.is_dir() and not legacy.is_symlink() and legacy.resolve().is_relative_to(root):
            try:
                legacy.rmdir()
            except OSError:
                pass
    config["sound_library_version"] = 1
    apply_folder_lists(config, root)
    return journal

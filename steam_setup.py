"""Steam command text based on the executable's current location."""
from pathlib import Path
import sys

from app_paths import app_root


def executable_path():
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else app_root()/"StarwardPlayer.exe"


def steam_launch_option(executable=None):
    path = Path(executable) if executable is not None else executable_path()
    return f'"{path}" --launch-game %command%'

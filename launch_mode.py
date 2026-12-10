"""Steam entry mode for the same executable that runs the player interface."""
import os
from pathlib import Path
import subprocess

from support_paths import bundle_root


def launch_game(root, executable, arguments):
    helper = bundle_root()/"StarwardWithBGM.exe"
    if arguments:
        arguments = [str(Path(arguments[0]).resolve()), *arguments[1:]]
    result = subprocess.run(
        [str(helper), "--player-exe", str(executable), *arguments],
        cwd=str(root), env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return result.returncode

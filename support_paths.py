"""Locations of helpers embedded in the single-file application."""
from pathlib import Path
import sys


def bundle_root():
    return Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def export_licenses(root):
    path = Path(root)/"profile/licenses.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    paths = [bundle_root()/name for name in ("THIRD_PARTY_NOTICES.txt", "BUNDLED-LICENSES.txt")]
    if not paths[1].is_file():
        paths[1] = bundle_root()/".artifacts/build/BUNDLED-LICENSES.txt"
    parts = [path.read_text(encoding="utf-8") for path in paths]
    path.write_text("\n\n".join(parts), encoding="utf-8")
    return path

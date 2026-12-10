"""Bundle audio support only; the interface uses Tk, not SDL video or fonts."""
from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs

audio_libraries = {"sdl2.dll", "sdl2_mixer.dll", "libogg-0.dll", "libopus-0.dll", "libopusfile-0.dll", "libwavpack-1.dll", "libxmp.dll"}
binaries = [(source, target) for source, target in collect_dynamic_libs("pygame") if Path(source).name.lower() in audio_libraries]

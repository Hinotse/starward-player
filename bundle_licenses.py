"""Collect redistribution notices from the independently obtained runtime."""
import hashlib
import importlib.metadata
import io
import json
from pathlib import Path
import sys
import tarfile
import urllib.request


def get(url):
    cache = Path(__file__).resolve().parent/".artifacts/license-cache"/hashlib.sha256(url.encode()).hexdigest()
    if cache.is_file():
        return cache.read_bytes()
    with urllib.request.urlopen(url, timeout=40) as response:
        data = response.read()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(data)
    return data


def main():
    output = Path(sys.argv[1])
    sections = ["Starward Player bundled third-party licenses\n\n"
                "Built from separately obtained CPython, Tcl/Tk and pygame-ce.\n"
                "No NEW-SWplayer binaries or runtime files are included.\n"]
    python_license = Path(sys.base_prefix)/"LICENSE.txt"
    if not python_license.is_file():
        python_license = Path(sys.base_prefix)/"LICENSE"
    sections.append("CPython "+sys.version+"\n"+python_license.read_text(encoding="utf-8"))
    version = importlib.metadata.version("pygame-ce")
    metadata = json.loads(get(f"https://pypi.org/pypi/pygame-ce/{version}/json"))
    source = next(item for item in metadata["urls"] if item["packagetype"] == "sdist")
    data = get(source["url"])
    if hashlib.sha256(data).hexdigest() != source["digests"]["sha256"]:
        raise ValueError("pygame-ce source checksum mismatch")
    sections.append("pygame-ce "+version+"\nSource: "+source["url"]+"\nhttps://github.com/pygame-community/pygame-ce\n")
    count = 0
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for entry in archive.getmembers():
            name = entry.name.lower()
            if entry.isfile() and ("docs/licenses/" in name or "lgpl" in name or "copying" in name):
                sections.append(entry.name+"\n"+archive.extractfile(entry).read().decode("utf-8", "replace"))
                count += 1
    if count < 20:
        raise ValueError("Missing pygame-ce dependency license files")
    for project, url in (
        ("WavPack", "https://raw.githubusercontent.com/dbry/WavPack/5.7.0/license.txt"),
        ("libxmp", "https://raw.githubusercontent.com/libxmp/libxmp/libxmp-4.6.3/README"),
    ):
        sections.append(project+"\n"+url+"\n"+get(url).decode("utf-8"))
    import tkinter
    tcl_version = tkinter.Tcl().call("info", "patchlevel")
    for project in ("tcl", "tk"):
        url = f"https://raw.githubusercontent.com/tcltk/{project}/core-{tcl_version.replace('.', '-')}/license.terms"
        local = Path(sys.base_prefix)/"tcl"/(project+"8.6")/"license.terms"
        terms = local.read_text(encoding="utf-8") if local.is_file() else get(url).decode("utf-8")
        sections.append(project+" "+tcl_version+"\n"+url+"\n"+terms)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n\n"+("\n\n"+"="*72+"\n\n").join(sections), encoding="utf-8")


if __name__ == "__main__":
    main()

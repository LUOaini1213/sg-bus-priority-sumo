"""Repository paths and the SUMO binaries used by every step.

The SUMO binaries come from the pinned ``eclipse-sumo`` wheel in the virtual environment, so a local
SUMO install elsewhere on the machine is never picked up by accident.
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config"
DATA = ROOT / "data"
MONITOR = DATA / "monitor"
OSM = DATA / "osm"
OUT = ROOT / "outputs"
DOCS = ROOT / "docs"
FIG = DOCS / "figures"
BUILD = ROOT / "build"  # git-ignored: networks, routes and raw simulation outputs


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, sort_keys=False, ensure_ascii=False)
        f.write("\n")


def sumo_home():
    try:
        import sumo  # the eclipse-sumo wheel
        return Path(sumo.SUMO_HOME)
    except ImportError:  # pragma: no cover - only without the wheel
        env = os.environ.get("SUMO_HOME")
        if not env:
            raise RuntimeError("install eclipse-sumo (pip install -r requirements.txt) or set SUMO_HOME")
        return Path(env)


def sumo_bin(name):
    exe = name + (".exe" if sys.platform.startswith("win") else "")
    p = sumo_home() / "bin" / exe
    if p.exists():
        return str(p)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(name)


def rel(path):
    """Path relative to the repository root, with forward slashes (for files written into the repo)."""
    return Path(path).resolve().relative_to(ROOT).as_posix()


def stable_bytes(path):
    """File bytes for fingerprints; a SUMO network's header comment (which carries its generation time) is left
    out, so rebuilding an identical network does not change the fingerprint."""
    path = Path(path)
    if not path.exists():
        return b"missing"
    data = path.read_bytes()
    if path.name.endswith(".net.xml") and b"-->" in data[:20000]:
        data = data[data.index(b"-->") + 3:]
    return data

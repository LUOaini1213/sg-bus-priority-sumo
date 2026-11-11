"""Inputs from the bus-priority screen in LUOaini1213/sg-bus-network-monitor, pinned to one commit.

``python -m sgbp.monitor fetch`` downloads the files below from GitHub at MONITOR_COMMIT (the default branch
HEAD when this study was set up), checks them against the Git blob ids GitHub reports for that commit, and
stores gzip copies under data/monitor/. ``python -m sgbp.monitor verify`` re-checks the committed copies
against data/monitor/manifest.json. The local clone of that repository is never read.

The screen ranks stop-to-stop bus links by scheduled bus-hours lost per hour, from LTA DataMall traffic speed
bands (AM peak 07:30-09:30 against a night reference). Data derived from LTA DataMall stays under the
Singapore Open Data Licence; see docs/sources.md.
"""
import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import sys
import urllib.request

import pandas as pd

from .paths import MONITOR, load_json, write_json

REPO = "LUOaini1213/sg-bus-network-monitor"
MONITOR_COMMIT = "afe1a35fc3b56e6cc36a5c9f71f5e9846de87b0c"
FILES = {
    # path in the monitor repo -> committed copy here
    "outputs/priority_screen.csv": "priority_screen.csv.gz",
    "outputs/priority_by_morning.csv": "priority_by_morning.csv.gz",
    "outputs/priority_stability.json": "priority_stability.json.gz",
    "outputs/priority_screen_metadata.json": "priority_screen_metadata.json.gz",
    "outputs/corridor_links.csv": "corridor_links.csv.gz",
    "data/reference/busroutes_20260422.csv.gz": "busroutes_20260422.csv.gz",  # already gzip upstream
    "outputs/stop_profile_2026-08.csv": "stop_profile_2026-08.csv.gz",
}
STOP_DTYPES = {"from_stop": str, "to_stop": str, "BusStopCode": str, "ServiceNo": str, "stop": str}


def git_blob_sha1(content):
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sg-bus-priority-sumo"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def fetch():
    tree = json.loads(_get(f"https://api.github.com/repos/{REPO}/git/trees/{MONITOR_COMMIT}?recursive=1"))
    blobs = {e["path"]: e["sha"] for e in tree["tree"] if e["type"] == "blob"}
    MONITOR.mkdir(parents=True, exist_ok=True)
    entries = []
    for src, dst in FILES.items():
        content = _get(f"https://raw.githubusercontent.com/{REPO}/{MONITOR_COMMIT}/{src}")
        if git_blob_sha1(content) != blobs[src]:
            raise SystemExit(f"{src}: content does not match the blob id at {MONITOR_COMMIT}")
        out = MONITOR / dst
        if src.endswith(".gz"):
            out.write_bytes(content)
        else:
            with gzip.GzipFile(out, "wb", mtime=0) as f:
                f.write(content)
        entries.append({"path": src, "file": f"data/monitor/{dst}", "git_blob_sha1": blobs[src],
                        "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)})
        print(f"{src}: {len(content):,} bytes")
    write_json(MONITOR / "manifest.json", {
        "repository": f"https://github.com/{REPO}",
        "commit": MONITOR_COMMIT,
        "branch": "main (default branch HEAD at retrieval)",
        "retrieved_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": entries,
    })


def raw_bytes(src):
    """Upstream bytes of a pinned file (as served by GitHub)."""
    p = MONITOR / FILES[src]
    data = p.read_bytes()
    return data if src.endswith(".gz") else gzip.decompress(data)


def verify():
    man = load_json(MONITOR / "manifest.json")
    bad = []
    for e in man["files"]:
        content = raw_bytes(e["path"])
        if hashlib.sha256(content).hexdigest() != e["sha256"] or git_blob_sha1(content) != e["git_blob_sha1"]:
            bad.append(e["path"])
    meta = json.loads(raw_bytes("outputs/priority_screen_metadata.json"))
    screen_sha = hashlib.sha256(raw_bytes("outputs/priority_screen.csv")).hexdigest()
    if meta["csv_sha256"] != screen_sha:
        bad.append("priority_screen.csv does not match the hash in priority_screen_metadata.json")
    return bad


def read_csv(src, **kw):
    data = raw_bytes(src)
    if src.endswith(".gz"):
        data = gzip.decompress(data)
    return pd.read_csv(io.BytesIO(data), dtype=STOP_DTYPES, **kw)


def read_json(src):
    return json.loads(raw_bytes(src))


def screen():
    s = read_csv("outputs/priority_screen.csv")
    s.insert(0, "screen_rank", range(1, len(s) + 1))
    return s


def by_morning():
    return read_csv("outputs/priority_by_morning.csv")


def corridor_links():
    return read_csv("outputs/corridor_links.csv")


def bus_routes():
    return read_csv("data/reference/busroutes_20260422.csv.gz")


def stop_profile():
    return read_csv("outputs/stop_profile_2026-08.csv")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["fetch", "verify"])
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        fetch()
    bad = verify()
    print("verify:", "ok" if not bad else bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

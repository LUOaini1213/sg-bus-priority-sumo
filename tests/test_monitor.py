"""Pinned inputs from the monitor repository: hashes, Git blob ids and the screen's own metadata hash."""
import gzip
import hashlib
import json
import shutil

import pytest

from sgbp import monitor
from sgbp.paths import DATA


def test_git_blob_sha1_matches_git():
    # `git hash-object` of an empty file and of "hello\n"
    assert monitor.git_blob_sha1(b"") == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
    assert monitor.git_blob_sha1(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_committed_inputs_match_manifest():
    assert monitor.verify() == []
    man = json.load(open(DATA / "monitor" / "manifest.json", encoding="utf-8"))
    assert man["commit"] == monitor.MONITOR_COMMIT
    assert {e["path"] for e in man["files"]} == set(monitor.FILES)


def test_verify_detects_a_changed_file(tmp_path, monkeypatch):
    for p in (DATA / "monitor").iterdir():
        shutil.copy(p, tmp_path / p.name)
    monkeypatch.setattr(monitor, "MONITOR", tmp_path)
    assert monitor.verify() == []
    raw = gzip.decompress((tmp_path / "priority_screen.csv.gz").read_bytes()).replace(b"72019", b"72018", 1)
    with gzip.GzipFile(tmp_path / "priority_screen.csv.gz", "wb", mtime=0) as f:
        f.write(raw)
    bad = monitor.verify()
    assert "outputs/priority_screen.csv" in bad
    assert any("metadata" in b for b in bad)


def test_screen_rank_and_types():
    s = monitor.screen()
    assert list(s.screen_rank[:3]) == [1, 2, 3]
    assert all(isinstance(x, str) for x in s.from_stop) and s.from_stop.str.len().eq(5).all()  # leading zeros kept
    assert "03059" in set(s.from_stop)
    assert s.bus_h_lost_per_h.is_monotonic_decreasing


def test_screen_hash_is_the_one_the_monitor_recorded():
    meta = monitor.read_json("outputs/priority_screen_metadata.json")
    assert hashlib.sha256(monitor.raw_bytes("outputs/priority_screen.csv")).hexdigest() == meta["csv_sha256"]
    assert meta["eligible_links"] == len(monitor.screen())


@pytest.mark.parametrize("src", sorted(monitor.FILES))
def test_every_pinned_file_is_committed(src):
    assert (DATA / "monitor" / monitor.FILES[src]).exists()

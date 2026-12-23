"""The README is generated: every number in it comes from a committed result or input file."""
import re

import pytest

from sgbp import report
from sgbp.paths import DOCS, ROOT

TEMPLATE = (DOCS / "templates" / "README.md").read_text(encoding="utf-8")


def test_readme_is_the_rendered_template():
    data = report.load_data()
    assert (ROOT / "README.md").read_text(encoding="utf-8") == report.render(TEMPLATE, data)


def test_sources_page_is_the_rendered_template():
    data = report.load_data()
    tpl = (DOCS / "templates" / "sources.md").read_text(encoding="utf-8")
    assert (DOCS / "sources.md").read_text(encoding="utf-8") == report.render(tpl, data)


def test_template_has_no_hand_typed_numbers():
    """Outside placeholders, code spans and link targets, the template contains no digits at all."""
    text = report.strip_allowed(TEMPLATE)
    found = re.findall(r"[^\n]{0,30}\d[^\n]{0,30}", text)
    assert found == []


def test_strip_allowed_keeps_prose_digits():
    assert re.search(r"\d", report.strip_allowed("a 12 b")) is not None
    assert re.search(r"\d", report.strip_allowed("a {{ x | .1f }} `v1.2` [t](u/1.png) https://e.org/3")) is None
    assert re.search(r"\d", report.strip_allowed("P90 and 95% CI, marking A1")) is None
    assert re.search(r"\d", report.strip_allowed("P90 of 300 s")) is not None


def test_every_placeholder_resolves():
    data = report.load_data()
    for key, spec in report.PLACEHOLDER.findall(TEMPLATE):
        key = key.strip()
        if key.startswith("table:"):
            assert key[6:] in report.TABLES
        else:
            report.fmt(report.lookup(data, key), spec or None)


@pytest.mark.parametrize("spec,value,out", [("pct0", 0.256, "26%"), ("pct1", 0.256, "25.6%"), (".1f", 2.25, "2.2"),
                                            ("+.1f", -3.0, "-3.0"), ("abs0", -1234.4, "1,234"), ("join", [1, 2], "1, 2")])
def test_formats(spec, value, out):
    assert report.fmt(value, spec) == out


def test_figures_and_result_files_linked_from_the_readme_exist():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)#]+)\)", text):
        if target.startswith("http"):
            continue
        assert (ROOT / target).exists(), target


def test_baseline_bus_speed_uses_the_stop_to_stop_distance():
    """Bus time runs from leaving the first stop to arriving at the last; the road sections are longer than that."""
    d = report.load_data()
    rows = {r["stop"]: float(r["chainage_m"]) for r in report._csv(report.OUT / "network" / "corridor_stops_signals.csv")}
    dist = rows["07329"] - rows["60179"]
    assert dist < d["lane"]["corridor_length_m"]
    mean = d["res"]["results"]["baseline"]["bus_tt_mean_s"]["mean"]
    assert d["derived"]["baseline_bus_kmh"] == pytest.approx(3.6 * dist / mean)
    assert f"{3.6 * dist / mean:.1f} km/h with dwell" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_summary_line_follows_the_intervals():
    d = report.load_data()
    assert "No scheme tested made buses measurably faster" in report.summary_line(d)
    iv = d["res"]["results"]["tsp"]["bus_tt_mean_s"]["vs_baseline"]
    iv.update(lo=-9.0, hi=-1.0)
    line = report.summary_line(d)
    assert "faster buses on average than on the road as it is: (c) Transit signal priority." in line
    assert "No scheme" not in line


def test_hidden_costs_lists_only_intervals_above_zero():
    d = report.load_data()
    text = report.hidden_costs(d["res"], d["derived"])
    assert "(b) Bus lane extended over the corridor: car time through the four-lane section" in text
    assert "no detectable change" not in text and "(b)+(c)" not in text
    for k in ("bus_lane_extended", "tsp"):
        for m in ("car_corridor_tt_mean_s", "car_delay_all_edges_veh_h", "bus_tt_sd_s"):
            d["res"]["results"][k][m]["vs_baseline"]["lo"] = -1.0
    assert report.hidden_costs(d["res"], d["derived"]) == ""

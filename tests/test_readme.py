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

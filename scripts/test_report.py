"""Run the whole test suite once and record the counts in outputs/qa/tests.json (used by the README).

    python scripts/test_report.py
"""
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    junit = ROOT / "build" / "junit.xml"
    junit.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={junit}"],
                       cwd=ROOT, capture_output=True, text=True)
    suite = ET.parse(junit).getroot()
    suite = suite if suite.tag == "testsuite" else suite.find("testsuite")
    total, failures, errors, skipped = (int(suite.get(k)) for k in ("tests", "failures", "errors", "skipped"))
    sumo = sum(1 for tc in suite.iter("testcase") if tc.get("classname", "").endswith("test_network_sumo"))
    out = {"total": total, "passed": total - failures - errors - skipped, "failed": failures + errors,
           "skipped": skipped, "sumo_tests": sumo, "command": "python -m pytest -q"}
    (ROOT / "outputs" / "qa").mkdir(parents=True, exist_ok=True)
    (ROOT / "outputs" / "qa" / "tests.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(out)
    print(r.stdout[-600:])
    return 0 if out["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

"""Stands in for an AI command: reads its prompt from stdin, finds the brief and saves one finding.

With a file name as argument, its first run saves the script badly, and its second run repairs it.
"""
import json
import re
import sys
from pathlib import Path

prompt = sys.stdin.read()
brief = Path(re.search(r"Your brief is at (.+?BRIEF\.md)\.", prompt).group(1))
assert "add two numbers" in brief.read_text(encoding="utf-8")
folder = brief.parent / "findings" / "F1"
folder.mkdir(exist_ok=True)
marker = Path(sys.argv[1]) if len(sys.argv) > 1 else None
broken = marker is not None and not marker.exists()
if marker and not broken:
    assert "An earlier reviewer" in prompt and "repro.py did not end" in prompt
if broken:
    marker.touch()
(folder / "repro.py").write_text(
    "import sys\nsys.path.insert(0, '.')\nimport calc\nr = calc.add(1, 2)\nprint('expected: 3')\nprint('actual:', r)\n"
    "print('FRESH-EYES: ' + ('NOT REPRODUCED' if r == 3 else 'REPRODUCED'))\nsys.exit(0 if r == 3 else 1)\n", encoding="utf-8")
if broken:
    (folder / "repro.py").write_text("print('oops')\\nimport sys", encoding="utf-8")
else:
    (brief.parent / "findings/weak-tests.json").write_text("[]", encoding="utf-8")
(folder / "finding.json").write_text(json.dumps(dict(
    title="add subtracts", severity="high", file="calc.py", line=2, expected="3", actual="-1", affects="all", basis="request")), encoding="utf-8")
(brief.parent / "findings/report.json").write_text(json.dumps(dict(checklist=[], not_tested=[], embedded_instructions=[])), encoding="utf-8")

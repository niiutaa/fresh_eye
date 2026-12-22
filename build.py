#!/usr/bin/env python3
"""Builds the parts that the Claude Code skill and the portable skill share.

python3 build.py          writes skills/fresh-eyes/references/reviewer.md and dist/fresh-eyes.zip
python3 build.py --check  fails if reviewer.md is out of date
"""
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE / "skills/fresh-eyes"
REVIEWER = SKILL / "references/reviewer.md"


def read(path):
    return path.read_text(encoding="utf-8")


def swap(text, *pairs):
    for old, new in pairs:
        if text.count(old) != 1:
            sys.exit("build.py: expected exactly one: %r" % old)
        text = text.replace(old, new)
    return text


def reviewer():
    body = re.sub(r"\A---\n.*?\n---\n+", "", read(HERE / "agents/fresh-eyes-reviewer.md"), flags=re.S)
    return swap(body, ("Read it first: every other call is refused until you do. It holds", "Read it first. It holds"))


def skill():
    """The portable SKILL.md: its own start, then the shared steps from the Claude Code skill."""
    shared = read(SKILL / "SKILL.md")
    shared = shared[shared.index("## 4. Verify every finding"):]
    shared = re.sub(r" Add in one line that Claude Code may by itself.*?\n", "\n", shared)
    return read(HERE / "portable/intro.md") + shared


def files():
    """Every file of the portable skill, by its path inside the skill folder."""
    out = {"SKILL.md": skill(), "LICENSE": read(HERE / "LICENSE"), "references/reviewer.md": reviewer(),
           "agents/openai.yaml": read(HERE / "portable/agents/openai.yaml")}
    for p in sorted((SKILL / "scripts").glob("*.py")):
        out["scripts/" + p.name] = read(p)
    return out


def main():
    if "--check" in sys.argv:
        sys.exit(0 if REVIEWER.is_file() and read(REVIEWER) == reviewer() else "Run build.py: reviewer.md is out of date.")
    REVIEWER.parent.mkdir(exist_ok=True)
    REVIEWER.write_text(reviewer(), encoding="utf-8")
    (HERE / "dist").mkdir(exist_ok=True)
    with zipfile.ZipFile(HERE / "dist/fresh-eyes.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files().items():
            z.writestr(zipfile.ZipInfo("fresh-eyes/" + name, (2026, 1, 1, 0, 0, 0)), text)
    print("Built references/reviewer.md and dist/fresh-eyes.zip")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Installs fresh-eyes for the current user. Run it again to update.

python3 install.py            for the tools found on this computer
python3 install.py claude     Claude Code
python3 install.py agents     Codex, ChatGPT desktop, Gemini CLI and other tools that read ~/.agents/skills
python3 install.py all        both
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import build

HERE, HOME = Path(__file__).resolve().parent, Path.home()


def write(folder, files):
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text.encode("utf-8"))
    print("Installed", folder)


def claude():
    skill = HERE / "skills/fresh-eyes"
    files = {p.relative_to(skill).as_posix(): build.read(p) for p in skill.rglob("*") if p.suffix in (".md", ".py")}
    write(HOME / ".claude/skills/fresh-eyes", files)
    write(HOME / ".claude/agents", {"fresh-eyes-reviewer.md": build.read(HERE / "agents/fresh-eyes-reviewer.md")})
    print("  Start a new Claude Code session and type /fresh-eyes")


def agents():
    write(HOME / ".agents/skills/fresh-eyes", build.files())
    print("  In Codex type $fresh-eyes, in ChatGPT desktop @fresh-eyes. In other tools, ask for fresh-eyes.")


def main():
    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 or later is required.")
    if not shutil.which("git"):
        sys.exit("git is required.")
    choice = sys.argv[1] if len(sys.argv) > 1 else None
    if choice not in (None, "claude", "agents", "all"):
        sys.exit(__doc__)
    want_claude = choice in ("claude", "all") or (choice is None and (HOME / ".claude").is_dir())
    want_agents = choice in ("agents", "all") or (choice is None and any((HOME / d).is_dir() for d in (".codex", ".agents", ".gemini")))
    if want_claude:
        claude()
    if want_agents:
        agents()
    if not (want_claude or want_agents):
        sys.exit("No supported tool was found. Name one:\n" + __doc__)
    script = HERE / "skills/fresh-eyes/scripts/fresh_eyes.py"
    found = subprocess.run([sys.executable, "-I", "-B", str(script), "doctor"], stdout=subprocess.PIPE).stdout
    box = json.loads(found.decode("utf-8")).get("sandbox_used") if found else None
    print("Sandbox:", box or "NONE WORKS HERE. Your files would not be protected: see Install in README.md.")


if __name__ == "__main__":
    main()

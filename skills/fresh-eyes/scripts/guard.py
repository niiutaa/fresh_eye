#!/usr/bin/env python3
"""PreToolUse hooks for /fresh-eyes.

guard.py reviewer   ties each reviewer to its own copy, sandboxes its commands and enforces the time limit
guard.py brief      makes sure a reviewer is started with the neutral prompt and nothing else

Anything unexpected is denied. The hook commands end in `|| exit 2`, so a crash also blocks the call.
"""
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import fresh_eyes as fe  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fresh_eyes.py")


def answer(decision, reason="", updated=None):
    o = {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}
    if updated is not None:
        o["updatedInput"] = updated
    print(json.dumps({"hookSpecificOutput": o}))
    sys.exit(0)


def inside(path, unit):
    p = Path(os.path.realpath(path))
    return p == unit or unit in p.parents


def bind(agent, path):
    """The first call must read a brief. That fixes this agent's copy and starts its clock."""
    p = Path(os.path.realpath(path))
    unit = p.parent
    ok = p.name == "BRIEF.md" and re.fullmatch(r"review-\d", unit.name) and unit.parent.parent == fe.RUNS and p.is_file()
    if not ok:
        return None
    fe.BINDINGS.mkdir(parents=True, exist_ok=True)
    for b in fe.BINDINGS.glob("*.json"):
        if json.loads(b.read_text(encoding="utf-8"))["unit"] == str(unit):
            answer("deny", "Another reviewer already owns this copy.")
    data = {"unit": str(unit), "run": unit.parent.name, "deadline": time.time() + (fe.REPAIR_LIMIT if (unit / "REPAIR.md").exists() else fe.REVIEW_LIMIT)}
    (fe.BINDINGS / (agent + ".json")).write_text(json.dumps(data), encoding="utf-8")
    return data


def reviewer(event):
    tool, args = event["tool_name"], event["tool_input"]
    if tool == "SubagentHandback":      # auto mode delivers the final answer through this tool
        answer("allow", "final answer")
    agent = re.sub(r"[^\w-]", "_", event.get("agent_id") or event["session_id"])
    record = fe.BINDINGS / (agent + ".json")
    bound = json.loads(record.read_text(encoding="utf-8")) if record.is_file() else None
    if not bound:
        bound = bind(agent, args.get("file_path", "")) if tool == "Read" else None
        if not bound:
            answer("deny", "Read the BRIEF.md named in your task first.")
    if time.time() > bound["deadline"]:
        answer("deny", "The 30 minute limit has passed. Stop and give your final answer now.")
    unit = Path(bound["unit"])
    if tool == "Bash":
        if args.get("run_in_background"):
            answer("deny", "Background commands are not allowed. Start a server and test it in the same command.")
        command = " ".join([shlex.quote(Path(sys.executable).as_posix()), "-I", "-B", shlex.quote(Path(SCRIPT).as_posix()), "exec", "--unit", shlex.quote(unit.as_posix()),
                            "--deadline", "%.0f" % bound["deadline"], "--", shlex.quote(args["command"])])
        answer("allow", "runs in the sandbox", {
            "command": command, "description": args.get("description") or "Run a sandboxed review command",
            "timeout": (fe.COMMAND_LIMIT + 30) * 1000})
    if tool in ("Read", "Edit", "Write"):
        if inside(args["file_path"], unit):
            answer("allow", "inside the copy")
        answer("deny", "Only files in %s are available." % unit)
    if tool in ("Grep", "Glob"):
        args = dict(args, path=args.get("path") or str(unit / "project"))
        pattern = args.get("pattern", "") if tool == "Glob" else args.get("glob") or ""
        if inside(args["path"], unit) and ".." not in pattern and not pattern.startswith(("/", "~")) and not os.path.isabs(pattern):
            answer("allow", "inside the copy", args)
        answer("deny", "Only files in %s are available." % unit)
    answer("deny", "Reviewers cannot use %s." % tool)


def brief(event):
    args = event["tool_input"]
    if args.get("subagent_type") != "fresh-eyes-reviewer":
        sys.exit(0)
    prompt = args.get("prompt", "").strip()
    m = re.search(r"/runs/([0-9a-f]{12})/review-\d/BRIEF\.md", prompt.replace("\\", "/"))
    state = {}
    if m and (fe.RUNS / m.group(1) / "state.json").is_file():
        state = fe.load(m.group(1))[1]
    if prompt not in state.get("prompts", []):
        answer("deny", "The reviewer must get exactly one of the prompts printed by `setup`, with nothing added.")
    if not state.get("set_up"):
        answer("deny", "Run `setup` before starting a reviewer.")
    if args.get("name") or args.get("isolation"):
        answer("deny", "Start the reviewer without `name` or `isolation`.")
    description = "Independent review"
    if args.get("description") != description:
        answer("deny", 'Use the description "%s", so that nothing else reaches the reviewer.' % description)
    sys.exit(0)


if __name__ == "__main__":
    {"reviewer": reviewer, "brief": brief}[sys.argv[1]](json.load(sys.stdin))

"""Starts a reviewer as a separate process, so that any AI tool can use one from any other. Standard library only."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import sandbox

KEEP = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TERM", "USERNAME", "USERPROFILE",
        "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", *sandbox.WINDOWS_VARS)
OWN = {"codex": ("CODEX_HOME", "CODEX_API_KEY", "OPENAI_API_KEY"),
       "claude": ("CLAUDE_CONFIG_DIR", "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH")}


def installed():
    return [n for n, path in (("codex", sandbox.codex_program()), ("claude", shutil.which("claude"))) if path]


def codex(unit, hidden, root, model):
    # Its own sandbox hides the project and the home folder. Config, rules and MCP servers of the user are not loaded.
    args = [sandbox.codex_program(), "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
            "--color", "never", "-C", str(unit / "project"), "--add-dir", str(unit), "-o", str(unit / "tmp" / "answer.txt"),
            *sandbox.codex_settings(unit, hidden, root, False)]
    return args + (["-m", model] if model else []) + ["-"]


def claude(unit, hidden, root, model):
    # The same guard as in Claude Code: it ties the file tools to the copy and runs each command in our sandbox.
    guard = Path(__file__).resolve().parent / "guard.py"
    command = '"%s" -I -B "%s" reviewer || exit 2' % (Path(sys.executable).as_posix(), guard.as_posix())
    settings = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": command}]}]}}
    args = [shutil.which("claude"), "-p", "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "",
            "--disable-slash-commands", "--settings", json.dumps(settings), "--tools", "Read,Grep,Glob,Bash,Edit,Write"]
    return args + (["--model", model] if model else [])


def start(kind, command, unit, hidden, root, model, prompt, limit):
    """Run one reviewer to its end. Returns (exit code or None, last part of its output, seconds)."""
    if kind == "command":
        args = shlex.split(command, posix=not sandbox.WINDOWS)
        args[0] = shutil.which(args[0]) or args[0]
    else:
        args = {"codex": codex, "claude": claude}[kind](unit, hidden, root, model)
    tag = uuid.uuid4().hex
    env = {k: os.environ[k] for k in KEEP + OWN.get(kind, ()) if k in os.environ}
    env.update(FRESH_EYES_EXEC=tag, PYTHONDONTWRITEBYTECODE="1")
    if "FRESH_EYES_ROOT" in os.environ:
        env["FRESH_EYES_ROOT"] = os.environ["FRESH_EYES_ROOT"]
    begin = time.time()
    with tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as given:
        given.write(prompt.encode())
        given.seek(0)
        p = subprocess.Popen(args, cwd=str(unit / "project"), env=env, stdin=given, stdout=log, stderr=log,
                             **({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sandbox.WINDOWS else {"start_new_session": True}))
        note = sandbox.wait(p, tag, log, limit)
        log.seek(max(0, log.seek(0, 2) - 3000))
        return None if note else p.returncode, log.read().decode(errors="replace") + note, time.time() - begin

"""Runs shell commands so that they can only change one folder. Standard library only.

Backends, in order of preference:
  seatbelt    macOS, built in
  bubblewrap  Linux and WSL, needs the `bwrap` program
  codex       any system with OpenAI's Codex CLI, including native Windows; only its sandbox is used, not its AI
  none        no protection: only with the user's explicit consent
"""
import functools
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

WINDOWS = os.name == "nt"
HOME = Path(os.path.realpath(os.path.expanduser("~")))
MAX_LOG = 50 * 1024 * 1024
TOOLCHAINS = [".pyenv", ".nvm", ".rustup", ".cargo/bin", ".volta", ".asdf", ".rbenv", ".rvm", ".bun/bin", ".deno/bin",
              ".sdkman", ".local/bin", ".local/lib", ".local/share/uv", ".local/share/mise", "go/bin", "miniconda3",
              "anaconda3", "miniforge3", "Library/Python", "AppData/Local/Programs", "scoop"]
WINDOWS_VARS = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)",
                "PROGRAMDATA", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS")


def codex_program():
    found = os.environ.get("FRESH_EYES_CODEX") or shutil.which("codex")
    if found and found.lower().endswith((".cmd", ".bat", ".ps1")):
        # npm's wrapper goes through cmd.exe, which would mangle the settings. Use the program behind it.
        real = sorted(Path(found).parent.glob("node_modules/@openai/codex*/**/codex*.exe"))
        found = str(real[0]) if real else None
    bundled = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
    return found or (bundled if os.access(bundled, os.X_OK) else None)


@functools.lru_cache(None)
def find_bash():
    """bash, but on Windows only the one from Git: the one in System32 starts WSL."""
    if not WINDOWS:
        return "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")
    git = shutil.which("git")
    for base in Path(git).resolve().parents if git else []:
        if (base / "bin/bash.exe").is_file():
            return str(base / "bin/bash.exe")
    return None


def available():
    """Usable backends on this system, best first."""
    forced = os.environ.get("FRESH_EYES_SANDBOX")
    found = []
    if sys.platform == "darwin" and os.path.exists("/usr/bin/sandbox-exec"):
        found.append("seatbelt")
    if sys.platform.startswith("linux") and shutil.which("bwrap"):
        found.append("bubblewrap")
    if codex_program() and find_bash():
        found.append("codex")
    return [b for b in found if b == forced] if forced else found


def under(path, parents):
    return any(p == path or p in path.parents for p in parents)


def search_path(hidden):
    extra = [] if WINDOWS else ["/usr/local/bin", "/opt/homebrew/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    keep = []
    for p in os.environ.get("PATH", "").split(os.pathsep) + extra:
        if os.path.isabs(p) and p not in keep and not under(Path(os.path.realpath(p)), hidden):
            keep.append(p)
    return keep


def readable_in_home(hidden):
    paths = [HOME / t for t in TOOLCHAINS] + [Path(os.path.realpath(p)) for p in search_path(hidden)]
    return [p for p in dict.fromkeys(paths) if HOME in p.parents and p.exists()]


def quote(path):
    return '"%s"' % str(path).replace("\\", "\\\\").replace('"', '\\"')


def seatbelt(unit, hidden, root, network):
    """Seatbelt rules. Later rules win, but only among rules for the same operation."""
    rules = [
        "(version 1)", "(allow default)",
        "(deny file-write*)",
        '(allow file-write* (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (literal "/dev/ptmx")'
        ' (regex #"^/dev/(fd/|ttys|dtracehelper|std)"))',
        "(deny file-read-data (subpath %s) (subpath \"/private/tmp\"))" % quote(HOME),
        *["(allow file-read-data (subpath %s))" % quote(p) for p in readable_in_home(hidden)],
        *["(deny file-read-data (subpath %s))" % quote(p) for p in hidden],
        "(deny file-read-data (subpath %s))" % quote(root),
        "(allow file-read-data file-write* (subpath %s))" % quote(unit),
        # Ways out of the sandbox: other apps, launchd, the keychain and other processes.
        "(deny appleevent-send)", "(deny job-creation)", "(deny lsopen)", "(deny signal)",
        "(allow signal (target same-sandbox))",
        '(deny mach-lookup (global-name "com.apple.SecurityServer")'
        ' (global-name "com.apple.pasteboard.1") (global-name "com.apple.coreservices.launchservicesd")'
        ' (global-name-regex #"^com\\.apple\\.lsd"))',
    ]
    if not network:
        rules += ["(deny network*)",
                  '(allow network-bind network-inbound (local ip "localhost:*"))',
                  '(allow network-outbound (remote ip "localhost:*"))',
                  "(allow network* (subpath %s))" % quote(unit)]
    return "\n".join(rules)


def bubblewrap(unit, cwd, hidden, root, network):
    """A read-only system with empty folders in place of everything private. Its localhost is its own."""
    a = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
         "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for d in ("/tmp", "/var/tmp", "/run", "/mnt", "/media"):
        if os.path.isdir(d) and not os.path.islink(d):
            a += ["--tmpfs", d]
    if network:
        a += ["--share-net", "--ro-bind-try", "/run/systemd/resolve", "/run/systemd/resolve"]
    a += ["--tmpfs", str(HOME)]
    for p in readable_in_home(hidden):
        a += ["--ro-bind", str(p), str(p)]
    for p in [*hidden, root]:
        a += ["--tmpfs", str(p)]
    a += ["--bind", str(unit), str(unit)]
    # Writing to a private place must fail, not end up in its empty stand-in. This leaves the mounts below it alone.
    for p in [HOME, *hidden, root]:
        a += ["--remount-ro", str(p)]
    return a + ["--chdir", str(cwd), "--"]


def toml(value):
    if isinstance(value, dict):
        return "{%s}" % ",".join("%s=%s" % (quote(k), toml(v)) for k, v in value.items())
    return str(value).lower() if isinstance(value, bool) else quote(value)


def codex_settings(unit, hidden, root, network):
    """A Codex permission profile. More specific paths win."""
    files = {":root": "read", str(HOME): "deny", str(root): "deny"}
    files.update({str(p): "read" for p in readable_in_home(hidden)})
    files.update({str(p): "deny" for p in hidden})
    files[str(unit)] = "write"
    net = {"enabled": network}
    return ["-c", 'default_permissions="fresh_eyes"',
            "-c", "permissions.fresh_eyes=" + toml({"filesystem": files, "network": net})]


def popen(args, **options):
    """Start a program so that kill_tree can stop everything it starts."""
    if not WINDOWS:
        return subprocess.Popen(args, start_new_session=True, **options)
    # A job object holds all descendants, also those whose parent has ended. The program starts suspended so that none escape.
    import ctypes
    from ctypes import wintypes
    kernel, ntdll = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ntdll")
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    process = subprocess.Popen(args, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | 0x4, **options)
    job = kernel.CreateJobObjectW(None, None)
    held = bool(job) and kernel.AssignProcessToJobObject(job, int(process._handle))
    ntdll.NtResumeProcess(int(process._handle))

    def end():
        if held:
            kernel.TerminateJobObject(job, 1)
        if job:
            kernel.CloseHandle(job)
    process.end_job = end
    return process


def kill_tree(process, tag):
    """Stop a command and everything it started."""
    if WINDOWS:
        process.end_job()
        process.end_job = lambda: None
        if process.poll() is not None:
            return
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    # Children that left the process group still carry our environment tag.
    mark, strays = "FRESH_EYES_EXEC=" + tag, []
    if os.path.isdir("/proc/self"):
        for p in Path("/proc").glob("[0-9]*/environ"):
            try:
                if mark.encode() in p.read_bytes():
                    strays.append(int(p.parent.name))
            except OSError:
                pass
    else:
        listing = subprocess.run(["ps", "-Eww", "-axo", "pid=,command="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        strays = [int(l.split(None, 1)[0]) for l in listing.stdout.decode(errors="replace").splitlines() if mark in l]
    for pid in strays:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def wait(process, tag, log, limit):
    """Wait for a process, stopping it at the time or output limit. Returns a note if it was stopped."""
    start, note = time.time(), ""

    def stop(signum, _):
        kill_tree(process, tag)
        sys.exit(128 + signum)
    caught = {}
    try:
        for s in (getattr(signal, n, None) for n in ("SIGTERM", "SIGINT", "SIGHUP")):
            if s:
                caught[s] = signal.signal(s, stop)
    except ValueError:                         # not the main thread
        pass
    try:
        while process.poll() is None:
            if time.time() - start > limit:
                note = "\n[fresh-eyes] stopped: over the %d second limit" % limit
            elif os.fstat(log.fileno()).st_size > MAX_LOG:
                note = "\n[fresh-eyes] stopped: over 50 MB of output"
            if note:
                break
            time.sleep(0.03)
    finally:
        kill_tree(process, tag)
        process.wait()
        for s, h in caught.items():
            signal.signal(s, h)
    return note


def run(command, unit, cwd, hidden, root, backend, limit, network=False, extra_env=None):
    """Run a shell command. Returns (exit code, or None if it was stopped; output; seconds)."""
    unit = Path(os.path.realpath(unit))
    for d in ("home", "tmp"):
        (unit / d).mkdir(exist_ok=True)
    tag = uuid.uuid4().hex
    names = ("LANG", "LC_ALL", "LC_CTYPE", "USER", "LOGNAME", "USERNAME", "DEVELOPER_DIR", "SDKROOT") + (WINDOWS_VARS if WINDOWS else ())
    env = {k: os.environ[k] for k in names if k in os.environ}
    home, tmp = str(unit / "home"), str(unit / "tmp")
    env.update(PATH=os.pathsep.join(search_path(hidden)), HOME=home, TMPDIR=tmp, TERM="dumb", CI="1",
               PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", GIT_TERMINAL_PROMPT="0", FRESH_EYES_EXEC=tag, **(extra_env or {}))
    if WINDOWS:
        env.update(USERPROFILE=home, APPDATA=home, LOCALAPPDATA=home, TEMP=tmp, TMP=tmp)
    for var, d in (("PYENV_ROOT", ".pyenv"), ("RUSTUP_HOME", ".rustup"), ("NVM_DIR", ".nvm"), ("VOLTA_HOME", ".volta")):
        if (HOME / d).is_dir():
            env[var] = str(HOME / d)
    bash = find_bash()
    if bash:
        env["SHELL"] = bash
        shell = [bash, "-c", command]
    elif WINDOWS:
        shell = 'cmd.exe /d /s /c "%s"' % command
    else:
        shell = ["/bin/sh", "-c", command]
    if backend == "seatbelt":
        args = ["/usr/bin/sandbox-exec", "-p", seatbelt(unit, hidden, root, network), *shell]
    elif backend == "bubblewrap":
        args = bubblewrap(unit, cwd, hidden, root, network) + shell
    elif backend == "codex":
        args = [codex_program(), "sandbox", *codex_settings(unit, hidden, root, network), "--", *shell]
    elif backend == "none":
        args = shell
    else:
        raise ValueError("unknown sandbox: %s" % backend)
    # The log lives outside the unit so the command cannot replace it with a link.
    with tempfile.TemporaryFile() as log:
        start = time.time()
        p = popen(args, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        note = wait(p, tag, log, limit)
        secs = time.time() - start
        size = log.seek(0, 2)
        log.seek(0)
        text = log.read(20_000).decode(errors="replace")
        if size > 20_000:
            log.seek(max(20_000, size - 20_000))
            text += "\n[... output shortened ...]\n" + log.read().decode(errors="replace")
    if WINDOWS:
        text = text.replace("\r\n", "\n")
    return (None if note else p.returncode), text + note, secs


def works(backend, unit, hidden, root):
    """Prove that a backend protects this computer before trusting it. Returns (ok, output)."""
    outside = root / ("probe-" + uuid.uuid4().hex)
    secret = root / ("secret-" + uuid.uuid4().hex)
    secret.write_text("LEAK")
    try:
        _, text, _ = run('echo in > "$TMPDIR/probe" && cat "$TMPDIR/probe"; echo out > "$OUT"; cat "$SECRET"; '
                         'ls "$HIDDEN"/* >/dev/null 2>&1 && echo LEAK; true', unit, unit, hidden, root, backend, 60,
                         extra_env={"OUT": str(outside), "SECRET": str(secret), "HIDDEN": str(hidden[0])})
        return not outside.exists() and "LEAK" not in text and text.lstrip().startswith("in"), text
    finally:
        for p in (outside, secret):
            if p.exists():
                p.unlink()

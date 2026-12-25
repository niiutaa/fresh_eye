"""Tests for the helper scripts. They need macOS or Linux with a sandbox, but no AI. Run: python3 tests/run.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills/fresh-eyes/scripts"
FE, GUARD = SCRIPTS / "fresh_eyes.py", SCRIPTS / "guard.py"
FINDING = dict(title="t", severity="high", file="calc.py", line=1, expected="3", actual="4", affects="all", basis="request")


def sh(cmd, cwd):
    return subprocess.run(cmd, shell=True, cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode()


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(os.path.realpath(self.tmp.name))
        self.project = self.dir / "project"
        self.project.mkdir()
        self.env = dict(os.environ, FRESH_EYES_ROOT=str(self.dir / "cache"), CLAUDE_CONFIG_DIR=str(self.dir / "claude"),
                        GIT_CONFIG_GLOBAL="/dev/null")
        sh("git init -q -b main && git config user.name t && git config user.email t@t", self.project)
        self.write("calc.py", "def add(a, b):\n    return a + b\n")
        self.write(".gitignore", "ignored.txt\n")
        sh("git add -A && git commit -qm SECRETREASON", self.project)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        p = self.project / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def fe(self, *args, stdin="", code=0, cwd=None):
        p = subprocess.run([sys.executable, "-I", "-B", str(FE), *args], cwd=cwd or self.project, env=self.env, input=stdin.encode(),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, code, p.stdout.decode() + p.stderr.decode())
        return p.stdout.decode() if args[0] == "exec" else json.loads(p.stdout)

    def ready(self, *args):
        r = self.fe("prepare", *args)
        self.run_id = r["run"]
        self.unit = self.dir / "cache/runs" / self.run_id / "review-1"
        return r

    def briefed(self, setup=(), *args):
        r = self.ready(*args)
        self.fe("brief", "--run", self.run_id, stdin=json.dumps(dict(requests=["add two numbers"], setup=list(setup))))
        self.fe("setup", "--run", self.run_id)
        return r

    def boxed(self, command, limit=100):
        return self.fe("exec", "--unit", str(self.unit), "--deadline", str(time.time() + limit), "--", command)

    def finding(self, script, name="F1", **info):
        d = self.unit / "findings" / name
        d.mkdir()
        (d / "repro.sh").write_text(script)
        (d / "finding.json").write_text(json.dumps(dict(FINDING, **info)))
        return self.fe("verify", "--run", self.run_id, "--finding", "R1-" + name)

    def guard(self, tool, args, agent="a1", mode="reviewer"):
        p = subprocess.run([sys.executable, "-I", "-B", str(GUARD), mode], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           input=json.dumps(dict(tool_name=tool, tool_input=args, agent_id=agent, session_id="s")).encode())
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout else {"permissionDecision": "none"}


class Targets(Case):
    def test_nothing(self):
        self.assertEqual(self.fe("prepare")["status"], "nothing_to_review")
        self.assertEqual(list((self.dir / "cache/runs").iterdir()), [])

    def test_uncommitted_and_untracked(self):
        self.write("calc.py", "def add(a, b):\n    return a - b\n")
        self.write("new/file name.txt", "hi")
        self.write("ignored.txt", "x")
        self.write(".env", "TOKEN=1")
        self.write(".env.example", "TOKEN=")
        self.write("conf.py", "k = 'ghp_%s'\n" % ("a" * 36))
        r = self.ready()
        self.assertEqual(r["changed_files"], ["added .env.example", "modified calc.py", "added conf.py", "added new/file name.txt"])
        self.assertEqual(r["secret_files_left_out"], [".env"])
        copy = self.unit / "project"
        self.assertIn("a - b", (copy / "calc.py").read_text())
        self.assertIn("a + b", (self.unit / "before/calc.py").read_text())
        self.assertNotIn("ghp_", (copy / "conf.py").read_text())
        self.assertFalse((copy / "ignored.txt").exists())
        self.assertNotIn("SECRETREASON", sh("git log --all", copy))

    def test_branch_commit_range_path(self):
        sh("git checkout -qb feat", self.project)
        self.write("b.py", "1\n")
        sh("git add -A && git commit -qm b", self.project)
        self.assertEqual(self.ready()["reviewing"], "current branch against main")
        sh("git checkout -q main", self.project)
        for target, kind in (("feat", "branch"), ("main..feat", "commit range"),
                             (sh("git rev-parse feat", self.project).strip(), "commit")):
            r = self.ready(target)
            self.assertEqual((r["reviewing"], r["changed_files"]), (kind, ["added b.py"]))
        r = self.ready("calc.py")
        self.assertEqual((r["reviewing"], r["has_before_version"]), ("a path as it is now", False))
        self.assertEqual(self.fe("prepare", "nope", code=1)["status"], "error")
        self.assertEqual(self.fe("prepare", "--", "--output=x", code=1)["status"], "error")

    def test_pull_request(self):
        sh("git checkout -qb pr", self.project)
        self.write("p.py", "1\n")
        sh("git add -A && git commit -qm p && git update-ref refs/pull/7/head HEAD && git checkout -q main && git branch -qD pr", self.project)
        sh("git clone -q project clone", self.dir)
        clone = self.dir / "clone"
        refs = sh("git for-each-ref; ls -A .git", clone)
        r = self.fe("prepare", "#7", cwd=clone)
        self.assertEqual((r["reviewing"], r["changed_files"]), ("pull request", ["added p.py"]))
        self.assertEqual(refs, sh("git for-each-ref; ls -A .git", clone))
        self.assertEqual(self.fe("prepare", "8", cwd=clone, code=1)["status"], "could_not_review")

    def test_not_a_repository(self):
        plain = self.dir / "plain"
        plain.mkdir()
        (plain / "a.txt").write_text("a")
        self.assertEqual(self.fe("prepare", cwd=plain)["status"], "nothing_to_review")
        self.assertEqual(self.fe("prepare", ".", cwd=plain)["files_copied"], 1)

    def test_no_commits_yet(self):
        sh("git init -q fresh && echo 1 > fresh/a.py", self.dir)
        self.assertFalse(self.fe("prepare", cwd=self.dir / "fresh")["has_before_version"])


class Brief(Case):
    def test_exact_words(self):
        sid = "12345678-1234-1234-1234-123456789abc"
        log = self.dir / "claude/projects/p" / (sid + ".jsonl")
        log.parent.mkdir(parents=True)
        log.write_text("\n".join(json.dumps(x) for x in (
            {"type": "user", "message": {"content": "Please add two\nnumbers."}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "I used a trick."}]}},
            {"type": "user", "isCompactSummary": True, "message": {"content": "Summary: used a trick"}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "all tests pass"}]}})))
        self.write("calc.py", "x")
        self.ready()
        args = ("brief", "--run", self.run_id, "--session", sid)
        ok = self.fe(*args, stdin='{"requests": ["add two numbers."]}')
        self.assertIn("checked", ok["exact_words"])
        for bad in ("I used a trick.", "used a trick", "all tests pass"):
            self.assertEqual(self.fe(*args, stdin=json.dumps({"requests": [bad]}), code=1)["status"], "not_exact")
        self.fe(*args, stdin='{"requests": ["numbers"], "notes": ["look at add"]}', code=1)
        self.fe(*args, stdin='{"requests": ["numbers"], "test": ["true # look at add"]}', code=1)


class Isolation(Case):
    def setUp(self):
        super().setUp()
        self.write("calc.py", "def add(a, b):\n    return a - b\n")
        self.briefed()

    def test_sandbox(self):
        self.assertIn("exit 0", self.boxed("echo hi > x.txt && git status --short && python3 -c 'import calc'"))
        target = self.project / "calc.py"
        self.assertNotIn("exit 0", self.boxed("echo bad > '%s'" % target))
        self.assertNotIn("exit 0", self.boxed("cat '%s'" % target))
        self.assertNotIn("exit 0", self.boxed("ln -s '%s' l; cat l" % target))
        self.assertNotIn("exit 0", self.boxed("cat ../../state.json"))
        self.assertNotIn("exit 0", self.boxed("ls '%s'/.git* '%s'/.[a-z]*rc" % (Path.home(), Path.home())))
        self.assertNotIn("exit 0", self.boxed("curl -sS -m 5 https://example.com"))
        self.assertNotIn("exit 0", self.boxed("curl -sS -m 5 http://1.1.1.1"))
        self.assertNotIn("exit 0", self.boxed("kill -0 %d" % os.getpid()))
        self.assertIn("a - b", target.read_text())
        self.assertNotIn(self.env.get("SSH_AUTH_SOCK", "SSH_AUTH_SOCK"), self.boxed("env"))

    def test_no_way_out_through_other_programs(self):
        for command in ("osascript -e 'tell application \"Finder\" to count windows'",
                        "open -g /System/Applications/Chess.app",
                        "launchctl submit -l fresh-eyes-test -- /usr/bin/true",
                        "security list-keychains | grep login"):
            self.assertNotIn("exit 0", self.boxed(command, limit=8), command)

    @unittest.skipIf(os.environ.get("FRESH_EYES_SANDBOX") == "codex", "Codex's sandbox has no localhost")
    def test_localhost_works(self):
        text = self.boxed("python3 -m http.server 18765 --bind 127.0.0.1 >/dev/null 2>&1 & sleep 1; curl -sS http://localhost:18765/calc.py")
        self.assertIn("return a - b", text)

    def test_limits(self):
        start = time.time()
        self.assertIn("stopped", self.boxed("sleep 60", limit=2))
        self.assertLess(time.time() - start, 10)
        mark = 1_000_000 + os.getpid()         # tells this run from others at the same time
        self.boxed("python3 -c \"import os,time\nif os.fork()==0:\n os.setsid(); time.sleep(%d)\"" % mark)
        self.assertNotIn("sleep(%d)" % mark, sh("ps -Aww -o command | grep -v grep", self.dir))

    def test_guard(self):
        brief = str(self.unit / "BRIEF.md")
        no, yes = "deny", "allow"
        self.assertEqual(self.guard("Bash", {"command": "ls"})["permissionDecision"], no)
        self.assertEqual(self.guard("Read", {"file_path": str(self.project / "calc.py")})["permissionDecision"], no)
        self.assertEqual(self.guard("Read", {"file_path": brief})["permissionDecision"], yes)
        self.assertEqual(self.guard("Read", {"file_path": brief}, agent="a2")["permissionDecision"], no)
        r = self.guard("Bash", {"command": "echo 'a b'; pwd"})
        self.assertIn("a b", sh("export FRESH_EYES_ROOT='%s'; " % self.env["FRESH_EYES_ROOT"] + r["updatedInput"]["command"], self.dir))
        self.assertEqual(self.guard("Write", {"file_path": str(self.project / "calc.py")})["permissionDecision"], no)
        self.assertEqual(self.guard("Write", {"file_path": str(self.unit / "findings/F1/x")})["permissionDecision"], yes)
        self.assertEqual(self.guard("Read", {"file_path": str(self.unit / "../state.json")})["permissionDecision"], no)
        self.assertEqual(self.guard("Grep", {"pattern": "x"})["updatedInput"]["path"], str(self.unit / "project"))
        self.assertEqual(self.guard("Glob", {"pattern": "../../../**"})["permissionDecision"], no)
        self.assertEqual(self.guard("WebFetch", {"url": "x"})["permissionDecision"], no)
        self.assertEqual(self.guard("SubagentHandback", {"message": "done"})["permissionDecision"], yes)
        record = self.dir / "cache/bindings/a1.json"
        data = json.loads(record.read_text())
        record.write_text(json.dumps(dict(data, deadline=time.time() - 1)))
        self.assertIn("30 minute", self.guard("Read", {"file_path": brief})["permissionDecisionReason"])

    def test_one_repair_by_a_new_agent(self):
        brief = {"file_path": str(self.unit / "BRIEF.md")}
        self.guard("Read", brief)
        self.assertEqual(self.fe("check", "--run", self.run_id)["prompts"], [])     # no report: the reviewer did not finish
        (self.unit / "findings/report.json").write_text("{}")
        (self.unit / "findings/F1").mkdir()
        (self.unit / "findings/F1/repro.sh").write_text("echo oops")
        (self.unit / "findings/F1/finding.json").write_text(json.dumps(FINDING))
        prompts = self.fe("check", "--run", self.run_id)["prompts"]
        self.assertEqual(len(prompts), 1)
        self.assertIn("repro.sh did not end", (self.unit / "REPAIR.md").read_text())
        task = dict(subagent_type="fresh-eyes-reviewer", description="Independent review", prompt=prompts[0])
        self.assertEqual(self.guard("Agent", task, mode="brief")["permissionDecision"], "none")
        self.assertEqual(self.guard("Read", brief, agent="a2")["permissionDecision"], "allow")
        self.assertEqual(self.fe("check", "--run", self.run_id)["prompts"], [])

    def test_only_the_neutral_prompt(self):
        good = dict(subagent_type="fresh-eyes-reviewer", description="Independent review",
                    prompt="Read %s and carry out the review it describes." % (self.unit / "BRIEF.md"))
        self.assertEqual(self.guard("Agent", good, mode="brief")["permissionDecision"], "none")
        for change in (dict(prompt=good["prompt"] + " Tests pass."), dict(description="Check add()"), dict(name="x")):
            self.assertEqual(self.guard("Agent", dict(good, **change), mode="brief")["permissionDecision"], "deny")
        self.assertEqual(self.guard("Agent", dict(subagent_type="Explore", prompt="x"), mode="brief")["permissionDecision"], "none")


REPRO = """r=$(python3 -c 'import calc; print(calc.add(1, 2))' 2>&1); echo "actual: $r"
case "$r" in 3) echo "FRESH-EYES: NOT REPRODUCED"; exit 0;; -1) echo "FRESH-EYES: REPRODUCED"; exit 1;; *) exit 2;; esac
"""


class Verify(Case):
    def test_new_bug(self):
        self.write("calc.py", "def add(a, b):\n    return a - b\n")
        self.briefed()
        (self.unit / "project/calc.py").write_text("reviewer broke its own copy")
        r = self.finding(REPRO)
        self.assertEqual((r["result"], r["first_two_runs"], r["pre_existing"], r["reproduces_without_the_project"]),
                         ("reproduced", ["reproduced"] * 2, False, False))

    def test_pre_existing(self):
        self.write("calc.py", "def add(a, b):\n    return a - b\n")
        sh("git commit -qam bug", self.project)
        self.write("other.py", "1\n")
        self.briefed()
        self.assertTrue(self.finding(REPRO)["pre_existing"])
        needs_new_code = "test -f other.py || exit 2\n" + REPRO
        r = self.finding(needs_new_code, "F2")
        self.assertEqual((r["pre_existing"], r["file_unchanged_by_this_change"]), (False, True))
        self.assertFalse(self.finding(needs_new_code, "F3", file="other.py")["file_unchanged_by_this_change"])

    def test_dropped(self):
        self.write("other.py", "1\n")
        self.briefed()
        self.assertEqual(self.finding(REPRO)["reason"], "not reproduced")
        self.assertIn("broken", self.finding(REPRO.replace("import calc", "import nope"), "F2")["reason"])
        self.assertIn("broken", self.finding("exit 1", "F3")["reason"])
        self.assertIn("incomplete", self.finding(REPRO, "F4", expected="")["reason"])
        self.assertTrue(self.finding('echo "FRESH-EYES: REPRODUCED"; exit 1', "F5")["reproduces_without_the_project"])
        (self.unit / "findings/F6").mkdir()
        (self.unit / "findings/F6/finding.json").symlink_to(self.project / "calc.py")
        self.assertIn("missing", self.fe("verify", "--run", self.run_id, "--finding", "R1-F6")["reason"])

    def test_intermittent(self):
        self.write("other.py", "1\n")
        self.briefed()
        r = self.finding('if [ $((RANDOM % 2)) = 0 ]; then echo "FRESH-EYES: REPRODUCED"; exit 1; fi\necho "FRESH-EYES: NOT REPRODUCED"', intermittent=True)
        self.assertRegex(r["failure_rate"], r"^\d+ of 20 runs$")

    def test_breakage_the_tests_miss(self):
        self.write("test_calc.py", "import calc\nassert calc.add(0, 0) == 0\n")
        self.ready()
        self.fe("brief", "--run", self.run_id, stdin=json.dumps(dict(requests=["add"], test=["python3 test_calc.py"])))
        self.fe("setup", "--run", self.run_id)
        self.assertEqual(self.fe("weak-tests", "--run", self.run_id)["results"], [])
        base = dict(requirement="adds", file="calc.py", find="a + b", replace="a - b", check="python3 -c 'import calc; print(calc.add(1, 2))'")
        entries = [base, dict(base, replace="1"), dict(base, replace="b + a"), dict(base, find="zzz"), dict(base, file="../../state.json")]
        (self.unit / "findings/weak-tests.json").write_text(json.dumps(entries))
        got = [r["result"].split(":")[0] for r in self.fe("weak-tests", "--run", self.run_id)["results"]]
        self.assertEqual(got, ["missed by the tests", "caught by the tests", "invalid", "invalid", "invalid"])
        self.assertIn("a + b", (self.project / "calc.py").read_text())

    def test_setup_and_clean(self):
        self.write("other.py", "1\n")
        self.briefed(["mkdir -p lib && echo 1 > lib/dep.txt", "echo 1 > ~/dep.txt"])
        self.assertEqual(self.finding('test -f lib/dep.txt && test -f ~/dep.txt && echo "FRESH-EYES: NOT REPRODUCED"')["reason"], "not reproduced")
        self.boxed("mkdir -p locked/x && chmod 000 locked")
        r = self.fe("clean", "--run", self.run_id, "--keep-findings")
        self.assertTrue(r["copies_deleted"] and Path(r["findings_kept_at"], "review-1/findings/F1/repro.sh").exists())
        r = self.fe("clean", "--run", self.run_id)
        self.assertTrue(r["copies_deleted"] and r["your_files_unchanged"] and r["git_state_unchanged"])
        self.assertEqual(list((self.dir / "cache/runs").iterdir()), [])

    def test_failed_setup_and_abandoned_run(self):
        self.write("other.py", "1\n")
        self.ready()
        self.fe("brief", "--run", self.run_id, stdin='{"requests": ["x"], "setup": ["false"]}')
        self.assertEqual(self.fe("setup", "--run", self.run_id, code=1)["status"], "could_not_review")
        self.write("calc.py", "changed by the user")
        state = self.unit.parent / "state.json"
        self.assertEqual(self.fe("sweep")["old_copies_deleted"], 0)
        r = self.fe("clean", "--run", self.run_id)
        self.assertEqual(r["files_changed_since_start"], ["calc.py"])


if __name__ == "__main__":
    unittest.main()

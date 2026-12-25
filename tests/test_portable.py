"""Tests that run on every system, with whatever sandbox it has. Run: python -m unittest test_portable"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "skills/fresh-eyes/scripts")]
import build  # noqa: E402
import sandbox  # noqa: E402

FE = HERE.parent / "skills/fresh-eyes/scripts/fresh_eyes.py"
SAFE = [] if sandbox.available() else ["--no-sandbox"]


class Portable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(os.path.realpath(self.tmp.name))
        self.project = self.dir / "my project"
        (self.project / "sub").mkdir(parents=True)
        self.env = dict(os.environ, FRESH_EYES_ROOT=str(self.dir / "cache"), GIT_CONFIG_GLOBAL=str(self.dir / "gitconfig"))
        (self.dir / "gitconfig").touch()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@localhost")
        self.write("calc.py", "def add(a, b):\n    return a + b\n")
        self.write("test_calc.py", "import calc\nassert calc.add(0, 0) == 0\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "first")
        self.write("calc.py", "def add(a, b):\n    return a - b\n")
        self.write("sub/nëw file.txt", "héllo\n")
        self.write(".env", "TOKEN=1\n")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.project, env=self.env, check=True)

    def write(self, name, text):
        (self.project / name).write_bytes(text.encode("utf-8"))

    def fe(self, *args, stdin="", code=0):
        p = subprocess.run([sys.executable, "-I", "-B", str(FE), *args], cwd=self.project, env=self.env, input=stdin.encode("utf-8"),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        text = p.stdout.decode("utf-8")
        self.assertEqual(p.returncode, code, text + p.stderr.decode(errors="replace"))
        return text if args[0] == "exec" else json.loads(text)

    def ready(self):
        r = self.fe("prepare", *SAFE)
        self.run_id = r["run"]
        self.unit = self.dir / "cache/runs" / r["run"] / "review-1"
        self.fe("brief", "--run", r["run"], stdin=json.dumps(dict(requests=["add two numbers — précisément"], test=["%s test_calc.py" % self.python()])))
        self.fe("setup", "--run", r["run"])
        return r

    @staticmethod
    def python():
        return "python" if sandbox.WINDOWS else "python3"

    def test_whole_review_with_another_command(self):
        r = self.ready()
        print("sandbox:", r["sandbox"])
        self.assertEqual(r["changed_files"], ["modified calc.py", "added sub/nëw file.txt"])
        self.assertEqual(r["secret_files_left_out"], [".env"])
        fake = '"%s" "%s"' % (Path(sys.executable).as_posix(), (HERE / "fake_reviewer.py").as_posix())
        r = self.fe("review", "--run", self.run_id, "--command", fake)
        self.assertEqual(r["status"], "reviewed", r)
        self.assertIn("NOTHING", r["contained_by"])
        r = self.fe("verify", "--run", self.run_id, "--finding", "R1-F1")
        self.assertEqual((r["result"], r["pre_existing"], r["reproduces_without_the_project"]), ("reproduced", False, False), r)
        weak = [dict(requirement="adds", file="calc.py", find="a - b", replace="a * b", check="%s -c \"import calc; print(calc.add(1, 2))\"" % self.python())]
        (self.unit / "findings/weak-tests.json").write_text(json.dumps(weak), encoding="utf-8")
        self.assertEqual(self.fe("weak-tests", "--run", self.run_id)["results"][0]["result"], "missed by the tests")
        r = self.fe("clean", "--run", self.run_id)
        self.assertTrue(r["copies_deleted"] and r["your_files_unchanged"] and r["git_state_unchanged"], r)
        self.assertEqual(list((self.dir / "cache/runs").iterdir()), [])

    def test_export_and_import(self):
        self.ready()
        r = self.fe("export", "--run", self.run_id)
        text = Path(r["file"]).read_text(encoding="utf-8")
        for part in ("add two numbers — précisément", "return a - b", "-    return a + b", "héllo", "FRESH-EYES: REPRODUCED"):
            self.assertIn(part, text)
        self.assertNotIn("TOKEN=1", text)
        self.assertNotIn(str(self.dir), text)
        repro = "import sys\nimport calc\nprint('FRESH-EYES: REPRODUCED' if calc.add(1, 2) == -1 else 'FRESH-EYES: NOT REPRODUCED')\nsys.exit(calc.add(1, 2) == -1)"
        item = dict(title="t", severity="high", file="calc.py", expected="3", actual="-1", affects="all", basis="request", repro_language="python", repro=repro)
        answer = "Here it is:\n```json\n%s\n```" % json.dumps(dict(findings=[item, dict(item, repro="print('no')")], report={}))
        self.fe("import", "--run", self.run_id, stdin="sorry, no", code=1)
        self.assertEqual(self.fe("import", "--run", self.run_id, stdin=answer)["findings"], 2)
        self.assertEqual(self.fe("verify", "--run", self.run_id, "--finding", "R1-F1")["result"], "reproduced")
        self.assertEqual(self.fe("verify", "--run", self.run_id, "--finding", "R1-F2")["result"], "dropped")
        self.fe("clean", "--run", self.run_id)
        self.assertFalse(Path(r["file"]).exists())

    def test_badly_saved_findings_get_one_repair(self):
        self.ready()
        fake = '"%s" "%s" "%s"' % (Path(sys.executable).as_posix(), (HERE / "fake_reviewer.py").as_posix(), (self.dir / "first-try").as_posix())
        r = self.fe("review", "--run", self.run_id, "--command", fake)["results"][0]
        self.assertEqual((len(r["repaired"]), r["repair_exit"]), (2, 0), r)      # the script and weak-tests.json
        self.assertEqual(self.fe("verify", "--run", self.run_id, "--finding", "R1-F1")["result"], "reproduced")

    def test_time_limit_and_exec(self):
        self.ready()
        out = self.fe("exec", "--unit", str(self.unit), "--deadline", "%d" % (__import__("time").time() + 4), "--",
                      "%s -c \"import time; print('begin', flush=True); time.sleep(60)\"" % self.python())
        self.assertIn("begin", out)
        self.assertIn("stopped", out)
        self.assertIn("exit 0", self.fe("exec", "--unit", str(self.unit), "--", "git status --short"))

    @unittest.skipIf(SAFE, "no sandbox on this system")
    def test_project_is_protected(self):
        self.ready()
        code = "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text('x')"
        for action in (code, code.replace("write_text('x')", "read_text()")):
            out = self.fe("exec", "--unit", str(self.unit), "--", '%s -c "%s" "%s"' % (self.python(), action, (self.project / "calc.py").as_posix()))
            self.assertNotIn("exit 0", out)
        self.assertIn("a - b", (self.project / "calc.py").read_text())

    def test_line_endings_are_not_changes(self):
        self.git("config", "core.autocrlf", "true")
        self.write("test_calc.py", "import calc\r\nassert calc.add(0, 0) == 0\r\n")
        self.assertEqual(self.fe("prepare", *SAFE)["changed_files"], ["modified calc.py", "added sub/nëw file.txt"])

    def test_nothing_keeps_running(self):
        self.ready()
        late = self.unit / "project/late.txt"
        self.fe("exec", "--unit", str(self.unit), "--", "(sleep 3; echo x > late.txt) & echo started")
        __import__("time").sleep(4)
        self.assertFalse(late.exists())

    def test_doctor(self):
        r = self.fe("doctor")
        self.assertEqual(r["status"], "no_sandbox" if SAFE else "ok", r)
        self.assertTrue(r["git"].startswith("git version"))

    def test_refuses_without_a_sandbox(self):
        self.env["FRESH_EYES_SANDBOX"] = "missing"
        self.assertEqual(self.fe("prepare", code=1)["status"], "no_sandbox")
        r = self.fe("prepare", "--no-sandbox")
        self.assertEqual(r["sandbox"], "none")

    def test_package(self):
        self.assertEqual(build.read(build.REVIEWER), build.reviewer())
        with tempfile.TemporaryDirectory() as t:
            env = dict(os.environ, HOME=t, USERPROFILE=t)
            subprocess.run([sys.executable, "-B", str(HERE.parent / "install.py"), "all"], env=env, check=True, stdout=subprocess.DEVNULL)
            skill = (Path(t) / ".agents/skills/fresh-eyes/SKILL.md").read_text(encoding="utf-8")
            self.assertTrue((Path(t) / ".claude/agents/fresh-eyes-reviewer.md").is_file())
        head = skill.split("---")[1]
        self.assertEqual({l.split(":")[0] for l in head.strip().splitlines()}, {"name", "description", "license", "compatibility"})
        for claude_only in ("${CLAUDE", "$ARGUMENTS", "Agent tool"):
            self.assertNotIn(claude_only, skill)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Runs all tests in parallel, on any system. Set FRESH_EYES_SANDBOX to test one sandbox."""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def names(module):
    group = None
    for line in (HERE / (module + ".py")).read_text(encoding="utf-8").splitlines():
        c, t = re.match(r"class (\w+)\(", line), re.match(r"    def (test_\w+)", line)
        group = c.group(1) if c else group
        if t:
            yield "%s.%s.%s" % (module, group, t.group(1))


def run(name):
    p = subprocess.run([sys.executable, "-B", "-m", "unittest", name], cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = p.stdout.decode("utf-8", errors="replace")
    return name, p.returncode, "skipped=" in text, text


def main():
    modules = ["test_portable"] + ([] if os.name == "nt" else ["test_scripts"])     # test_scripts needs bash and a sandbox
    with ThreadPoolExecutor(min(8, 2 * (os.cpu_count() or 2))) as pool:
        results = list(pool.map(run, [n for m in modules for n in names(m)]))
    failed = [r for r in results if r[1]]
    skipped = [r[0] for r in results if r[2] and not r[1]]
    for name, _, _, text in failed:
        print("FAILED %s\n%s" % (name, text))
        if os.environ.get("GITHUB_ACTIONS"):     # shown on the run's page
            tail = text[-3000:].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
            print("::error title=%s::%s" % (name, tail))
    print("%d of %d tests passed%s" % (len(results) - len(failed) - len(skipped), len(results),
                                       ", skipped: " + ", ".join(skipped) if skipped else ""))
    sys.exit(bool(failed))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()

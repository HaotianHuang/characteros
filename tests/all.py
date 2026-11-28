#!/usr/bin/env python3
"""Runs everything: the logic tests here on the host, then each desktop test inside the
VM through the bridge. Stop live mode first: only one daemon can own the browser port, and the
desktop tests clear every browser away when they finish. (With live mode running it runs only the
two that keep to ports, folders and a browser of their own, and says so.)

  python3 tests/all.py            # everything
  python3 tests/all.py --fast     # logic tests only
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
VM_TESTS = ["first_trick", "physics", "teacher_moment", "duet", "fox_life", "senses", "desk", "bedtime", "session", "settings_panel", "talk", "apps", "doodle", "homework", "kindness", "browse", "sitelimit", "siblings", "grownup", "owl", "drift", "ask", "glance", "recording", "dropin", "remember", "monkey", "hands", "post", "den", "twoseats", "pagesense", "words", "eyes", "cowrite", "together", "picture", "depth", "recall", "margin", "mood", "undo", "threads", "night", "fireplace", "twopage", "twoapp", "tape", "pencil", "writemargin", "yank", "hand", "star"]
BESIDE_LIVE = ["pagesense", "words", "eyes", "cowrite", "together", "picture", "depth", "recall", "margin", "mood", "undo", "threads", "night", "fireplace", "twopage", "twoapp", "tape", "pencil", "writemargin", "yank", "hand", "star"]   # (ports, folders and browsers of their own: safe while live mode runs)
LINT = "python3 -m pyflakes chard shell art desktop/household-set desktop/poke.py vm/*.py bridge/*.py tests/all.py tests/vm/*.py"


def main():
    failed = []
    unit = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests/unit", "-t", "."],
                          cwd=REPO, capture_output=True, text=True)
    print("logic tests:", unit.stderr.strip().splitlines()[-1], "|", unit.stderr.strip().splitlines()[-3])
    if unit.returncode:
        failed.append("logic")
    if "--fast" not in sys.argv:
        # The daemon's main loop only runs for real in the VM, so a slip there (a name used
        # before it is set, a variable hiding a module) is caught here first, in a second.
        lint = subprocess.run([sys.executable, "bridge/run.py", "--timeout", "60", "--", "bash", "-c", LINT],
                              cwd=REPO, capture_output=True, text=True)
        found = [line for line in lint.stdout.splitlines() if ".py:" in line or "household-set:" in line]
        print(f"{'lint':>15}: {'PASS: nothing found' if not found and not lint.returncode else 'FAILED'}")
        if found or lint.returncode:
            failed.append("lint")
            print("\n".join("    " + line for line in (found or lint.stdout.splitlines()[-5:])))
        # The other desktop tests clear away every browser and character when they finish, which
        # would take live mode's with them: beside live mode, only the ones that keep to their own.
        live = subprocess.run([sys.executable, "bridge/run.py", "--timeout", "30", "--", "pgrep", "-f", "vm/[l]ive.py"],
                              cwd=REPO, capture_output=True, text=True)
        tests = VM_TESTS
        if live.returncode == 0 and live.stdout.strip():
            tests = [t for t in VM_TESTS if t in BESIDE_LIVE]
            print(f"{'live mode':>15}: running, so only {', '.join(tests)} (stop it for the rest: pkill -f vm/live.py)")
        for name in tests:
            run = subprocess.run([sys.executable, "bridge/run.py", "--timeout", "240", "--",
                                  "python3", f"tests/vm/{name}.py"], cwd=REPO, capture_output=True, text=True)
            verdict = next((line for line in run.stdout.splitlines() if line.startswith("PASS")), None)
            print(f"{name:>15}: {verdict or 'FAILED'}")
            if run.returncode:
                failed.append(name)
                print("\n".join("    " + line for line in run.stdout.splitlines()[-8:]))
    print("all passed" if not failed else f"FAILED: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

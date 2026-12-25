#!/usr/bin/env python3
"""cachy-console heal: putting back what a console session left on the desktop.

A session that never got to clean up (the PC restarted in console mode, the
reaper took the launcher down) leaves a small file for each change it made.
These tests load the launcher with a throwaway home and runtime folder, and
stub every step that would act -- Steam, the display helper, the games -- so
what is checked is which steps run, and when: never under a running session,
except the steps that wait for it by themselves when that session is the one
ending.
"""

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "..", "bin", "cachy-console")
ROOT = tempfile.mkdtemp(prefix="cachy-heal-test-")
os.environ.update(HOME=ROOT, XDG_CONFIG_HOME=os.path.join(ROOT, "config"),
                  XDG_STATE_HOME=os.path.join(ROOT, "state"),
                  XDG_RUNTIME_DIR=os.path.join(ROOT, "run"),
                  XDG_DATA_HOME=os.path.join(ROOT, "data"))
os.makedirs(os.path.join(ROOT, "run"))
loader = importlib.machinery.SourceFileLoader("cc_heal", TARGET)
cc = importlib.util.module_from_spec(importlib.util.spec_from_loader("cc_heal", loader))
loader.exec_module(cc)

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


steps = []
state = {"running": False}
cc.session_running = lambda: state["running"]
cc.restore_player_one = lambda: steps.append("controllers")
cc.finish_game_fixes = lambda: steps.append("input modes")
cc.restore_leftover_hdr = lambda: steps.append("hdr")
cc.run = lambda argv, **kw: steps.append(argv[-1])


def touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").close()


def quiet(func, *args, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        result = func(*args, **kw)
    return result, out.getvalue()


ALL = ["controllers", "input modes", "hdr", "audio-restore", "screen-sleep"]

print("what is left")
check("a clean desktop has nothing left", cc.leftover_files(), [])
touch(os.path.join(ROOT, "state", "cachy-console", "ps-support-saved"))
touch(os.path.join(ROOT, "run", "cachy-console", "screen-wake.json"))
check("a restart mid-session leaves the controller setting and the TV",
      [what for what, _ in cc.leftover_files()],
      ["PlayStation controllers' Steam Input setting", "TV switched or powered on"])

print()
print("heal")
steps.clear()
rc, said = quiet(cc.heal_command)
check("heal puts back every kind of leftover", (rc, steps), (0, ALL))
check("and says what", ("putting back: PlayStation" in said, "TV switched" in said),
      (True, True))

steps.clear()
state["running"] = True
rc, said = quiet(cc.heal_command)
check("never while console mode runs: that session puts its own back",
      (rc, steps, "running" in said), (0, [], True))

steps.clear()
quiet(cc.heal_leftovers, ending=True)
check("a session ending runs the steps that wait for it, not the ones that act at once",
      steps, ["controllers", "input modes", "hdr"])
state["running"] = False

steps.clear()
quiet(cc.heal_leftovers, ending=True)
check("once it is gone, all of them", steps, ALL)

print()
print("status")
touch(os.path.join(ROOT, "state", "cachy-console", "ps-support-saved"))
warned, said = quiet(cc.status_leftovers)
check("status warns about leftovers and says how to fix them",
      (warned, "PlayStation" in said, "cachy-console heal" in said), (1, True, True))
os.remove(os.path.join(ROOT, "state", "cachy-console", "ps-support-saved"))
os.remove(os.path.join(ROOT, "run", "cachy-console", "screen-wake.json"))
check("and is quiet with none", quiet(cc.status_leftovers)[0], 0)

shutil.rmtree(ROOT, ignore_errors=True)
print()
if FAILURES:
    print(f"{len(FAILURES)} check(s) failed.")
    sys.exit(1)
print("All heal checks passed.")

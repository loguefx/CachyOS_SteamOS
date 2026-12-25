#!/usr/bin/env python3
"""The KWin script that keeps console mode's window on the saved screen.

Runs the real script, as cachy-console writes it, in Node against a fake KWin
workspace whose screens can come and go. What is pinned: the window goes to
the saved screen fullscreen; when that screen disappears (a TV switched off,
or its HDMI not lit again after a GPU reset), the window is hidden rather than
left on a desk monitor; and it comes back onto the TV, fullscreen, when the TV
returns. Skipped where Node is not installed.
"""

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "..", "bin", "cachy-console")
ROOT = tempfile.mkdtemp(prefix="cachy-place-test-")
os.environ.update(HOME=ROOT, XDG_CONFIG_HOME=os.path.join(ROOT, "config"),
                  XDG_STATE_HOME=os.path.join(ROOT, "state"),
                  XDG_RUNTIME_DIR=os.path.join(ROOT, "run"))
loader = importlib.machinery.SourceFileLoader("cc_place", TARGET)
cc = importlib.util.module_from_spec(importlib.util.spec_from_loader("cc_place", loader))
loader.exec_module(cc)

NODE = shutil.which("node")
if not NODE:
    print("  (skipped: Node is not installed, so the KWin script cannot be run here)")
    sys.exit(0)

FAKE_KWIN = r"""
function signal() {
    const fns = [];
    return { connect(f) { fns.push(f); },
             fire(...args) { fns.slice().forEach(f => f(...args)); } };
}
const screens = { TV: {name: "HDMI-A-1"}, DESK: {name: "DP-1"}, SIDE: {name: "DP-2"} };
const workspace = {
    screens: [screens.DESK, screens.SIDE, screens.TV],
    _windows: [], windowAdded: signal(), screensChanged: signal(),
    windowList() { return this._windows.slice(); },
    sendClientToScreen(w, o) { w._set("output", o); },
};
function makeWindow(pid, output) {
    const w = { pid, resourceClass: "gamescope", keepAbove: false,
                outputChanged: signal(), fullScreenChanged: signal(),
                frameGeometryChanged: signal(), minimizedChanged: signal() };
    const state = { output, fullScreen: false, minimized: false };
    const sig = { output: "outputChanged", fullScreen: "fullScreenChanged",
                  minimized: "minimizedChanged" };
    for (const k of Object.keys(state))
        Object.defineProperty(w, k, { get: () => state[k], set: v => w._set(k, v) });
    w._set = (k, v) => { if (state[k] === v) return; state[k] = v; w[sig[k]].fire(); };
    return w;
}
const log = [];
function print(m) { log.push(m); }
function where(w) {
    return { output: w.output.name, fullScreen: w.fullScreen, minimized: w.minimized };
}
const results = {};
const game = makeWindow(4242, screens.DESK);
const other = makeWindow(1, screens.DESK);
workspace._windows.push(other);
// --- the script, as cachy-console writes it ---
SCRIPT
// --- the story ---
workspace._windows.push(game); workspace.windowAdded.fire(game);
results.opened = where(game);
results.other = where(other);
// The TV goes: KWin takes it out of the list and moves its windows to the desk.
workspace.screens = [screens.DESK, screens.SIDE];
game._set("output", screens.DESK);
workspace.screensChanged.fire();
results.tvGone = where(game);
// Someone opens it from the taskbar while the TV is still gone.
game._set("minimized", false);
results.reopened = where(game);
// The TV comes back.
workspace.screens = [screens.DESK, screens.SIDE, screens.TV];
workspace.screensChanged.fire();
results.tvBack = where(game);
results.log = log;
console.log(JSON.stringify(results));
"""

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


script = cc.PLACE_SCRIPT % {"pid": 4242, "output": json.dumps("HDMI-A-1"),
                            "cover": "false", "wmclass": json.dumps("")}
harness = os.path.join(ROOT, "harness.js")
with open(harness, "w") as fh:
    fh.write(FAKE_KWIN.replace("SCRIPT", script))
res = subprocess.run([NODE, harness], capture_output=True, text=True, timeout=30)
if res.returncode != 0:
    print(res.stderr)
    check("the script runs", res.returncode, 0)
    sys.exit(1)
r = json.loads(res.stdout)
TV = {"output": "HDMI-A-1", "fullScreen": True, "minimized": False}

print("the placement script")
check("console mode opens fullscreen on the saved screen, not where KWin put it",
      r["opened"], TV)
check("other windows are left alone",
      r["other"], {"output": "DP-1", "fullScreen": False, "minimized": False})
check("when the TV goes away, it is hidden rather than left on a desk monitor",
      r["tvGone"]["minimized"], True)
check("and stays hidden if opened from the taskbar while the TV is gone",
      r["reopened"]["minimized"], True)
check("when the TV comes back, it is on it again, fullscreen", r["tvBack"], TV)
check("each change is said in KWin's journal",
      r["log"], ["cachy-console: HDMI-A-1 is gone; console mode hidden until it is back",
                 "cachy-console: HDMI-A-1 is back; console mode is on it again"])

shutil.rmtree(ROOT, ignore_errors=True)
print()
if FAILURES:
    print(f"{len(FAILURES)} check(s) failed.")
    sys.exit(1)
print("All placement checks passed.")

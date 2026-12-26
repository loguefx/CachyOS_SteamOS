#!/usr/bin/env python3
"""The in-game menu (hold Select): the emulators' hotkeys it adds, the hold,
the menu's presses, pausing the game and letting it go, quitting, the
screenshot's place. Settings files are copies in a throwaway folder; the
"game" is a sleep; no display, controller or emulator of this PC is used."""

import importlib.machinery
import importlib.util
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(os.path.dirname(HERE), "bin")
ROOT = tempfile.mkdtemp(prefix="cachy-gamemenu-test-")
os.environ.update(XDG_STATE_HOME=os.path.join(ROOT, "state"),
                  CACHY_PICTURES=os.path.join(ROOT, "Pictures"),
                  CACHY_EMULATOR_PATH="", CACHY_FLATPAK_APPS="")
FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got:  {got!r}\n        want: {want!r}")
        FAILURES.append(label)


loader = importlib.machinery.SourceFileLoader("ccgm", os.path.join(BIN, "cachy-console-gamemenu"))
gm = importlib.util.module_from_spec(importlib.util.spec_from_loader("ccgm", loader))
loader.exec_module(gm)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    return path


def read(path):
    with open(path) as fh:
        return fh.read()


DOLPHIN = """[Hotkeys]
Device = SDL/0/Steam Virtual Gamepad
General/Toggle Pause = @(Back+`Button S`)
General/Stop = @(Back+`Button W`)
General/Take Screenshot = F9
Load State/Load from Selected Slot = @(Back+`Shoulder L`)
Save State/Save to Selected Slot = @(Back+`Shoulder R`)

[Other]
Keep = me
"""

PCSX2 = """[UI]
ConfirmShutdown = false

[Hotkeys]
Screenshot = Keyboard/F8
LoadStateFromSlot = SDL-0/Back & SDL-0/LeftShoulder
SaveStateToSlot = SDL-0/Back & SDL-0/RightShoulder
ShutdownVM = SDL-0/Back & SDL-0/Start
OpenPauseMenu = SDL-0/Back & SDL-0/RightStick


[Pad]
Type = DualShock2
"""

PPSSPP = """[ControlMapping]
Up = 1-19,10-19
Save State = 10-196:10-192,1-132
Load State = 10-196:10-193,1-133
Pause = 10-196:10-107,1-111
"""


def test_bindings():
    print("The menu's keys go into each emulator's hotkeys, beside EmuDeck's")
    path = write(os.path.join(ROOT, "dolphin", "Hotkeys.ini"), DOLPHIN)
    got = gm.bind("dolphin", {"dolphin": path})
    text = read(path)
    check("Dolphin: save, load and quit", got, {"save", "load", "quit"})
    check("its Select combos kept, our key beside them, on Dolphin's X keyboard",
          [line for line in text.splitlines() if "Selected Slot" in line or "Stop" in line],
          ["General/Stop = @(Back+`Button W`) | `XInput2/0/Virtual core pointer:Pause`",
           "Load State/Load from Selected Slot = @(Back+`Shoulder L`) | "
           "`XInput2/0/Virtual core pointer:Next`",
           "Save State/Save to Selected Slot = @(Back+`Shoulder R`) | "
           "`XInput2/0/Virtual core pointer:Prior`"])
    check("everything else as it was", (text.count("[Other]"), "Keep = me" in text,
                                        "General/Take Screenshot = F9" in text),
          (1, True, True))
    before = os.stat(path).st_mtime_ns
    time.sleep(0.01)
    gm.bind("dolphin", {"dolphin": path})
    check("added once: the next game changes nothing", (read(path), os.stat(path).st_mtime_ns),
          (text, before))
    fresh = os.path.join(ROOT, "dolphin2", "Hotkeys.ini")
    gm.bind("dolphin", {"dolphin": fresh})
    check("no hotkeys file yet: made with just these",
          read(fresh).splitlines()[0:2],
          ["[Hotkeys]", "Save State/Save to Selected Slot = "
                        "`XInput2/0/Virtual core pointer:Prior`"])

    p2 = write(os.path.join(ROOT, "pcsx2", "PCSX2.ini"), PCSX2)
    check("PCSX2: save, load, its pause menu, quit", gm.bind("pcsx2", {"pcsx2": p2}),
          {"save", "load", "menu", "quit"})
    lines = read(p2).splitlines()
    i = lines.index("SaveStateToSlot = SDL-0/Back & SDL-0/RightShoulder")
    check("a second binding right after the first, in its own key names", lines[i + 1],
          "SaveStateToSlot = Keyboard/PageUp")
    check("each one added", sorted(x for x in lines if "Keyboard/Page" in x or x.endswith(("/ScrollLock", "/Pause"))),
          ["LoadStateFromSlot = Keyboard/PageDown", "OpenPauseMenu = Keyboard/ScrollLock",
           "SaveStateToSlot = Keyboard/PageUp", "ShutdownVM = Keyboard/Pause"])
    check("the [Pad] section and the blank lines before it kept",
          read(p2).endswith("\n\n\n[Pad]\nType = DualShock2\n"), True)
    once = read(p2)
    gm.bind("pcsx2", {"pcsx2": p2})
    check("PCSX2 added once", read(p2), once)
    missing = os.path.join(ROOT, "duck", "settings.ini")
    check("DuckStation never started: nothing made, nothing offered",
          (gm.bind("duckstation", {"duckstation": missing}), os.path.exists(missing)),
          (set(), False))
    d = write(missing, "[Main]\nConfirmPowerOff = true\n")
    gm.bind("duckstation", {"duckstation": d})
    check("DuckStation with no [Hotkeys] yet: the section made",
          read(d).splitlines()[3:],
          ["[Hotkeys]", "SaveSelectedSaveState = Keyboard/PageUp",
           "LoadSelectedSaveState = Keyboard/PageDown",
           "OpenPauseMenu = Keyboard/ScrollLock", "PowerOff = Keyboard/Pause"])

    pp = write(os.path.join(ROOT, "ppsspp", "controls.ini"), PPSSPP)
    check("PPSSPP: save, load, its pause menu, quit", gm.bind("ppsspp", {"ppsspp": pp}),
          {"save", "load", "menu", "quit"})
    check("keypad codes added to the lists",
          read(pp).splitlines(),
          ["[ControlMapping]", "Up = 1-19,10-19", "Save State = 10-196:10-192,1-132,1-92",
           "Load State = 10-196:10-193,1-133,1-93", "Pause = 10-196:10-107,1-111,1-116",
           "Exit App = 1-121"])
    once = read(pp)
    gm.bind("ppsspp", {"ppsspp": pp})
    check("PPSSPP added once", read(pp), once)

    check("RetroArch: its network commands", gm.bind("retroarch", {}),
          {"save", "load", "menu", "quit"})
    args = gm.extra_args("retroarch")
    check("turned on for this game only, by an extra settings file",
          (len(args), args[0].startswith("--appendconfig="),
           'network_cmd_enable = "true"' in read(args[0].split("=", 1)[1])), (1, True, True))
    check("an emulator the menu doesn't reach: no actions, no args",
          (gm.bind("cemu", {}), gm.extra_args("cemu")), (set(), []))
    check("its menu: resume, screenshot and quit still",
          [a for a, _ in gm.items(set())], ["resume", "screenshot", "quit"])
    check("Dolphin's menu", [a for a, _ in gm.items({"save", "load", "quit"})],
          ["resume", "save", "load", "screenshot", "quit"])


def test_hold_and_nav():
    print("Select held on its own for a second opens it; the menu's presses")
    S, A = gm.BTN_SELECT, 0x130
    h = gm.Hold(1.0)
    h.key(S, 1, 10.0)
    check("held 0.5 s: not yet", h.due(10.5), False)
    check("held 1 s: opens", h.due(11.0), True)
    check("once per hold", h.due(12.0), False)
    h.key(S, 0, 12.1)
    h.key(S, 1, 13.0)
    check("let go and held again: opens again", h.due(14.1), True)
    h = gm.Hold(1.0)
    h.key(S, 1, 1.0)
    h.key(A, 1, 1.2)
    check("Select + A (an EmuDeck hotkey): never", h.due(5.0), False)
    h = gm.Hold(1.0)
    h.key(A, 1, 1.0)
    h.key(S, 1, 1.1)
    check("Select pressed while A is held: never", h.due(5.0), False)
    h = gm.Hold(1.0)
    h.key(S, 1, 1.0)
    h.key(S, 0, 1.3)
    check("a tap: never", h.due(5.0), False)
    h = gm.Hold(1.0)
    h.key(S, 1, 1.0)
    h.key(S, 1, 1.4)            # Steam's virtual pad repeating the real one
    check("the same press from two devices: timed from the first", h.due(2.0), True)

    n = gm.Nav({7: (0, 32767)})
    check("D-pad down", n.feed(3, gm.EV_KEY, 0x221, 1, 1.0), "down")
    check("the same press again from Steam's pad (within 150 ms): dropped",
          n.feed(4, gm.EV_KEY, 0x221, 1, 1.05), None)
    check("a hat", n.feed(3, gm.EV_ABS, gm.ABS_HAT0Y, -1, 2.0), "up")
    check("the stick pushed up", n.feed(7, gm.EV_ABS, gm.ABS_Y, -30000, 3.0), "up")
    check("held there: once", n.feed(7, gm.EV_ABS, gm.ABS_Y, -31000, 3.5), None)
    n.feed(7, gm.EV_ABS, gm.ABS_Y, 0, 4.0)
    check("back to the middle and down", n.feed(7, gm.EV_ABS, gm.ABS_Y, 30000, 4.5), "down")
    check("a stick whose range isn't known: ignored",
          n.feed(9, gm.EV_ABS, gm.ABS_Y, 250, 5.0), None)
    check("A, B, ☰", [n.feed(3, gm.EV_KEY, c, 1, 6.0 + i) for i, c in
                      enumerate((0x130, 0x131, 0x13b))], ["a", "b", "start"])
    check("a release is no press", n.feed(3, gm.EV_KEY, 0x130, 0, 9.0), None)


class FakePads:
    def __init__(self, script=()):
        self.script, self.grabbed, self.grabs, self.centre = list(script), False, [], {}
        self.down = False

    def grab(self, on):
        self.grabbed = on
        self.grabs.append(on)

    def any_down(self):
        return self.down

    def rescan(self):
        pass

    def events(self, timeout=0.2):
        if self.script:
            return [self.script.pop(0)]
        time.sleep(0.02)
        return []


def state(pid):
    with open(f"/proc/{pid}/stat") as fh:
        return fh.read().rsplit(")", 1)[1].split()[0]


def test_pause_and_quit():
    print("The game paused while the menu is open, always let go; quitting")
    game = subprocess.Popen(["sh", "-c", "sleep 60 & wait"])
    time.sleep(0.2)
    pids = gm.game_pids(game.pid)
    check("the emulator and what it started", len(pids), 2)
    pads = FakePads()
    m = gm.GameMenu(game.pid, "cemu", ":99", "Game", actions=set(), pads=pads)
    m.open = True
    m.pause()
    time.sleep(0.1)
    check("paused: every process stopped", sorted(state(p) for p in pids), ["T", "T"])
    pads.down = True
    m.grab_when_up()
    check("the controllers not grabbed while a button is still down (Steam sees it come up)",
          pads.grabbed, False)
    pads.down = False
    m.grab_when_up()
    check("grabbed once every button is up", pads.grabbed, True)
    m.open = False
    m.resume()
    time.sleep(0.1)
    check("resumed: running again, the controllers let go",
          (sorted(state(p) for p in pids) != ["T", "T"], pads.grabbed), (True, False))

    m.open = True
    m.pause()
    m.stop.set()
    m.watch()
    time.sleep(0.1)
    check("the menu stopped while the game was paused: the game is let go",
          (all(state(p) != "T" for p in pids), pads.grabbed), (True, False))

    gm.QUIT_WAIT, gm.TERM_WAIT = 0.5, 3
    m = gm.GameMenu(game.pid, "cemu", ":99", "Game", actions=set(), pads=FakePads())
    start = time.time()
    m.quit()
    game.wait(5)
    check("quit with no way to ask it (no display here): SIGTERM after the wait",
          (game.returncode is not None, time.time() - start < 5), (True, True))
    for p in pids:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass

    stopped = subprocess.Popen(["sleep", "30"])
    m = gm.GameMenu(stopped.pid, "cemu", ":99", "Game", actions=set(),
                    pads=FakePads([(5, gm.EV_KEY, gm.BTN_SELECT, 1)]))
    gm.HOLD = 0.2
    import threading
    t = threading.Thread(target=m.watch, daemon=True)
    old_hold = gm.Hold.__init__.__defaults__
    gm.Hold.__init__.__defaults__ = (0.2,)
    try:
        t.start()
        time.sleep(0.6)
        check("Select held: the menu opens and the game is paused",
              (m.open, state(stopped.pid)), (True, "T"))
        m.closed("resume")
        time.sleep(0.1)
        check("Resume: the game going again", state(stopped.pid) != "T", True)
    finally:
        gm.Hold.__init__.__defaults__ = old_hold
        m.stop.set()
        t.join(3)
        stopped.kill()
        stopped.wait()


def test_screenshot_place():
    print("A screenshot goes to Pictures › Cachy Console › the game")
    shot = write(os.path.join(ROOT, "tmp", "gamescope.png"), "png")
    dest = gm.keep_screenshot(shot, "Zelda: Wind Waker / HD", now=0)
    check("in a folder of the game's name, safe for any file system",
          os.path.relpath(dest, os.environ["CACHY_PICTURES"]).split(os.sep)[:2],
          ["Cachy Console", "Zelda Wind Waker HD"])
    check("moved, not copied", (os.path.exists(dest), os.path.exists(shot)), (True, False))
    shot = write(os.path.join(ROOT, "tmp", "gamescope.png"), "png2")
    dest2 = gm.keep_screenshot(shot, "Zelda: Wind Waker / HD", now=0)
    check("two in the same second: both kept", (dest2 != dest, dest2.endswith(" (2).png")),
          (True, True))


def test_wanted():
    print("Only in console mode, and it can be turned off")
    os.environ["CACHY_GAME_MENU"] = "off"
    check("off for tests and by hand", gm.wanted(), None)
    del os.environ["CACHY_GAME_MENU"]
    gm.console_display = lambda: ":1"
    check("console mode: gamescope's display", gm.wanted({}), ":1")
    check("GAME_MENU=off in the settings", gm.wanted({"GAME_MENU": "off"}), None)
    gm.console_display = lambda: None
    check("on the desktop: never", gm.wanted({}), None)


for test in (test_bindings, test_hold_and_nav, test_pause_and_quit, test_screenshot_place,
             test_wanted):
    try:
        test()
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        FAILURES.append(f"{test.__name__}: {exc}")

shutil.rmtree(ROOT, ignore_errors=True)
if FAILURES:
    print(f"\n{len(FAILURES)} failure(s):")
    for f in FAILURES:
        print("  -", f)
    sys.exit(1)
print("\nAll in-game menu tests passed.")

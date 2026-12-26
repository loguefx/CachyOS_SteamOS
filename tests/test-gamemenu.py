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
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(os.path.dirname(HERE), "bin")
ROOT = tempfile.mkdtemp(prefix="cachy-gamemenu-test-")
os.environ.update(XDG_STATE_HOME=os.path.join(ROOT, "state"),
                  XDG_CONFIG_HOME=os.path.join(ROOT, "config"),     # never this PC's sign-ins
                  XDG_CACHE_HOME=os.path.join(ROOT, "cache"),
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
    check("Dolphin: save, load, quit, its controls and graphics", got,
          {"save", "load", "quit", "controls", "graphics"})
    check("the hidden spot for a controls change on Scroll Lock (slot 10)",
          "Save State/Save State Slot 10 = `XInput2/0/Virtual core pointer:Scroll_Lock`"
          in text, True)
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
    check("Cemu: only its controls (no state keys), no args",
          (gm.bind("cemu", {}), gm.extra_args("cemu")), ({"controls"}, []))
    check("an emulator the menu doesn't reach: no actions",
          gm.bind("rpcs3", {}), set())
    az = write(os.path.join(ROOT, "azahar", "qt-config.ini"), AZAHAR_SHORTCUTS)
    check("Azahar: quick save and load, its controls", gm.bind("azahar", {"azahar": az}),
          {"save", "load", "controls"})
    check("on Page Up and Scroll Lock (Page Down is its leave-full-screen), not defaults",
          [x for x in read(az).splitlines() if "Quick" in x],
          ["Shortcuts\\Main%20Window\\Quick%20Load\\KeySeq=ScrollLock",
           "Shortcuts\\Main%20Window\\Quick%20Load\\KeySeq\\default=false",
           "Shortcuts\\Main%20Window\\Quick%20Save\\KeySeq=PgUp",
           "Shortcuts\\Main%20Window\\Quick%20Save\\KeySeq\\default=false"])
    check("Azahar without these shortcuts: just its controls",
          gm.bind("azahar", {"azahar": write(os.path.join(ROOT, "az2", "qt-config.ini"),
                                             "[Shortcuts]\n")}), {"controls"})
    check("Cemu's menu: its controls in place of the emulator's menu",
          [a for a, _ in gm.items({"controls"})], ["resume", "screenshot", "controls", "quit"])
    check("its menu: resume, screenshot and quit still",
          [a for a, _ in gm.items(set())], ["resume", "screenshot", "quit"])
    check("Dolphin's menu", [a for a, _ in gm.items({"save", "load", "quit", "controls"})],
          ["resume", "save", "load", "screenshot", "controls", "quit"])


AZAHAR_SHORTCUTS = """[Shortcuts]
Shortcuts\\Main%20Window\\Quick%20Load\\KeySeq=
Shortcuts\\Main%20Window\\Quick%20Load\\KeySeq\\default=true
Shortcuts\\Main%20Window\\Quick%20Save\\KeySeq=
Shortcuts\\Main%20Window\\Quick%20Save\\KeySeq\\default=true
"""
GCPAD = """[GCPad1]
Device = SDL/0/Steam Virtual Gamepad
Buttons/A = `Button E`
Buttons/B = `Button S`
Buttons/X = `Button N`
Buttons/Y = `Button W`
Buttons/Z = `Shoulder R`
Buttons/Start = Start
Main Stick/Up = `Axis 1-`
Triggers/L = `Trigger L`
Triggers/R = `Trigger R`
Triggers/L-Analog = `Trigger L`
Triggers/R-Analog = `Trigger R`
D-Pad/Up = `Pad N`
D-Pad/Down = `Pad S`
D-Pad/Left = `Pad W`
D-Pad/Right = `Pad E`
[GCPad2]
Device = SDL/1/Steam Virtual Gamepad
Buttons/A = `Button E`
"""
WIIMOTE = """[Wiimote1]
Device = SDL/0/Steam Virtual Gamepad
Buttons/A = `Button S`|`Thumb R`|`XInput2/0/Virtual core pointer:Click 1`
Buttons/B = `Button E`
Buttons/- = Back
Buttons/+ = Start
Extension = Nunchuk
Nunchuk/Buttons/C = `Shoulder R`
Nunchuk/Buttons/Z = `Trigger R`
"""
CEMU = """<?xml version="1.0" encoding="UTF-8"?>
<emulated_controller>
\t<type>Wii U Pro Controller</type>
\t<controller>
\t\t<api>DSUController</api>
\t\t<mappings>
\t\t\t<entry>
\t\t\t\t<mapping>1</mapping>
\t\t\t\t<button>99</button>
\t\t\t</entry>
\t\t</mappings>
\t</controller>
\t<controller>
\t\t<api>SDLController</api>
\t\t<uuid>0_030079f6de280000ff11000001000000</uuid>
\t\t<mappings>
\t\t\t<entry>
\t\t\t\t<mapping>1</mapping>
\t\t\t\t<button>1</button>
\t\t\t</entry>
\t\t\t<entry>
\t\t\t\t<mapping>7</mapping>
\t\t\t\t<button>42</button>
\t\t\t</entry>
\t\t</mappings>
\t</controller>
</emulated_controller>
"""
STEAM_GUID = "030079f6de280000ff11000001000000"
EDEN_GUID = "03000000de280000ff11000001000000"
EDEN = f"""[Controls]
player_0_button_a="engine:sdl,port:0,guid:{EDEN_GUID},button:1"
player_0_button_a\\default=false
player_0_button_b="engine:sdl,port:0,guid:{EDEN_GUID},button:0"
player_0_button_zl="engine:sdl,port:0,guid:{EDEN_GUID},axis:2,threshold:0.500000,invert:+"
player_0_button_dup="engine:sdl,port:0,guid:{EDEN_GUID},hat:0,direction:up"
player_0_button_home="engine:sdl,port:0,guid:{EDEN_GUID},button:8"
player_1_button_a="engine:sdl,port:1,guid:{EDEN_GUID},button:1"
"""
AZAHAR = f"""[Controls]
profile=1
profiles\\0\\button_a="code:65,engine:keyboard"
profiles\\1\\button_a="button:1,engine:sdl,guid:{STEAM_GUID},port:0"
profiles\\1\\button_a\\default=true
profiles\\1\\button_l="axis:2,direction:+,engine:sdl,guid:{STEAM_GUID},port:0,threshold:0.5"
profiles\\1\\button_up="direction:up,engine:sdl,guid:{STEAM_GUID},hat:0,port:0"
"""


def labels(c):
    return {r[0]: r[2] for r in c.rows}


def test_controls():
    print("Change controls: each emulator's player 1, read and written as it keeps them")
    folder = os.path.join(ROOT, "dolphin-pads")
    write(os.path.join(folder, "GCPadNew.ini"), GCPAD)
    c = gm.controls_for("dolphin", "gc", [], {"dolphin": folder})
    check("Dolphin GameCube: read by position", (c.title, labels(c)["A"], labels(c)["B"],
                                                 labels(c)["L"], labels(c)["D-pad left"]),
          ("GameCube controller", "east", "south", "ltrigger", "dleft"))
    check("nothing changed: nothing written", c.save(), False)
    c.set("Buttons/A", "south")
    c.set("Buttons/B", "east")
    c.set("Triggers/L", "lshoulder")
    check("changed: written", c.save(), True)
    text = read(os.path.join(folder, "GCPadNew.ini"))
    check("the new buttons in Dolphin's names, the analog L with L",
          [x for x in text.splitlines()[:12] if x.startswith(("Buttons/A", "Buttons/B",
                                                               "Triggers/L"))],
          ["Buttons/A = `Button S`", "Buttons/B = `Button E`", "Triggers/L = `Shoulder L`",
           "Triggers/L-Analog = `Shoulder L`"])
    check("player 2 and the sticks untouched",
          ("[GCPad2]\nDevice = SDL/1/Steam Virtual Gamepad\nButtons/A = `Button E`" in text,
           "Main Stick/Up = `Axis 1-`" in text), (True, True))
    again = gm.controls_for("dolphin", "gc", [], {"dolphin": folder})
    check("read back as set", (labels(again)["A"], labels(again)["L"]), ("south", "lshoulder"))
    again.put_back()
    check("put back how they were: back to what was read", again.changed(), {})

    write(os.path.join(folder, "WiimoteNew.ini"), WIIMOTE)
    w = gm.controls_for("dolphin", "wii", [], {"dolphin": folder})
    check("Wii Remote with the Nunchuk's buttons", (w.title, labels(w)["A"],
                                                    labels(w)["Nunchuk Z"], labels(w)["Home"]),
          ("Wii Remote", "south", "rtrigger", None))
    w.set("Buttons/A", "north")
    w.set("Buttons/Home", "guide")
    w.save()
    lines = read(os.path.join(folder, "WiimoteNew.ini")).splitlines()
    check("only the controller's part of A changed, its other inputs kept",
          lines[2], "Buttons/A = `Button N`|`Thumb R`|`XInput2/0/Virtual core pointer:Click 1`")
    check("a button it didn't have: added to its section",
          "Buttons/Home = Guide" in lines, True)
    try:
        gm.controls_for("dolphin", "gc", [], {"dolphin": os.path.join(ROOT, "none")})
        check("Dolphin never set up: said", "no error", "error")
    except OSError as exc:
        check("Dolphin never set up: said", "start a game once" in str(exc), True)

    cemu = os.path.join(ROOT, "cemu")
    write(os.path.join(cemu, "controller0.xml"), CEMU)
    c = gm.controls_for("cemu", "", [], {"cemu": cemu})
    check("Cemu Pro Controller: from the SDL controller, not the motion one",
          (c.title, labels(c)["A"], labels(c)["ZL"], labels(c)["B"]),
          ("Wii U Pro Controller", "east", "ltrigger", None))
    c.set(1, "south")
    c.set(2, "rtrigger")
    c.save()
    x = read(os.path.join(cemu, "controller0.xml"))
    check("A on SDL button 0, B added on Cemu's right trigger (43)",
          ("<mapping>1</mapping>\n\t\t\t\t<button>0</button>" in x,
           "<mapping>2</mapping>\n\t\t\t\t<button>43</button>" in x,
           "<button>99</button>" in x), (True, True, True))
    check("still Cemu's XML", x.count("<entry>"), 4)
    write(os.path.join(cemu, "controller0.xml"),
          CEMU.replace("Wii U Pro Controller", "Wii U GamePad"))
    g2 = gm.controls_for("cemu", "", [], {"cemu": cemu})
    check("the GamePad's own numbers (its Home is 27)",
          (g2.title, [r[1] for r in g2.rows if r[0] == "Home"]), ("Wii U GamePad", [27]))

    eden = write(os.path.join(ROOT, "eden", "qt-config.ini"), EDEN)
    c = gm.controls_for("eden", "", [], {"eden": eden})
    check("Eden: raw inputs read through Steam's pad layout",
          (labels(c)["A"], labels(c)["B"], labels(c)["ZL"], labels(c)["D-pad up"],
           labels(c)["Home"]), ("east", "south", "ltrigger", "dup", "guide"))
    c.set("a", "south")
    c.set("b", "rtrigger")
    c.set("zl", "dleft")
    c.set("x", "north")
    c.save()
    t = read(eden)
    check("written as Eden writes them",
          [x for x in t.splitlines() if x.startswith(("player_0_button_a=", "player_0_button_b=",
                                                     "player_0_button_zl=",
                                                     "player_0_button_x="))],
          [f'player_0_button_a="engine:sdl,port:0,guid:{EDEN_GUID},button:0"',
           f'player_0_button_b="engine:sdl,port:0,guid:{EDEN_GUID},axis:5,'
           'threshold:0.500000,invert:+"',
           f'player_0_button_zl="engine:sdl,port:0,guid:{EDEN_GUID},hat:0,direction:left"',
           f'player_0_button_x="engine:sdl,port:0,guid:{EDEN_GUID},button:3"'])
    check("player 2 untouched, the default flag kept false",
          (f'player_1_button_a="engine:sdl,port:1,guid:{EDEN_GUID},button:1"' in t,
           "player_0_button_a\\default=false" in t), (True, True))

    az = write(os.path.join(ROOT, "azahar2", "qt-config.ini"), AZAHAR)
    c = gm.controls_for("azahar", "", [], {"azahar": az})
    check("Azahar: the profile in use", (labels(c)["A"], labels(c)["L"], labels(c)["D-pad up"]),
          ("east", "ltrigger", "dup"))
    c.set("a", "west")
    c.save()
    t = read(az)
    check("written in its sorted form, no longer marked default",
          (f'profiles\\1\\button_a="button:2,engine:sdl,guid:{STEAM_GUID},port:0"' in t,
           "profiles\\1\\button_a\\default=false" in t,
           'profiles\\0\\button_a="code:65,engine:keyboard"' in t), (True, True, True))
    try:
        gm.controls_for("pcsx2", "", [], {})
        check("PCSX2: its own menu", "no error", "error")
    except OSError:
        check("PCSX2: its own menu", True, True)


def test_controls_presses():
    print("The controls screen's presses: by position, once, nothing else moving")

    class P:
        xbox = {3: True, 4: False}
        triggers = {(3, gm.ABS_Z): (0, 255)}
        centre = {3: (0, 32768)}
    pp = gm.PadPress(P())
    feed = []
    for fd, t, code, v in [(3, gm.EV_KEY, 0x133, 1), (4, gm.EV_KEY, 0x133, 1),
                           (3, gm.EV_ABS, gm.ABS_Z, 200), (3, gm.EV_ABS, gm.ABS_Z, 120),
                           (3, gm.EV_ABS, gm.ABS_Z, 0), (3, gm.EV_ABS, gm.ABS_HAT0X, -1),
                           (3, gm.EV_ABS, gm.ABS_HAT0X, 0), (3, gm.EV_ABS, gm.ABS_Y, -30000)]:
        feed.append(pp.feed(fd, t, code, v, len(feed)))
    check("Xbox-style BTN_X is the left button; others follow the kernel; trigger once; "
          "D-pad hat; stick moves",
          feed, ["west", "north", "ltrigger", None, None, "dleft", None, "stick_up"])
    pp2 = gm.PadPress(P())
    check("the same press from two devices counted once",
          [pp2.feed(3, gm.EV_KEY, 0x130, 1, 1.0), pp2.feed(4, gm.EV_KEY, 0x130, 1, 1.05)],
          ["south", None])

    folder = os.path.join(ROOT, "dolphin-press")
    write(os.path.join(folder, "GCPadNew.ini"), GCPAD)
    c = gm.controls_for("dolphin", "gc", [], {"dolphin": folder})
    import types
    screen = types.SimpleNamespace(ctl=c, ctl_pos=0, ctl_wait=False, ctl_done=threading.Event(),
                                   ctl_result="cancel", ctl_labels=[0] * (len(c.rows) + 3),
                                   _draw_controls=lambda: None)
    for name in ("south", "east"):            # choose A, then press B for it
        gm.Menu.press(screen, name)
    check("A picked, then the button pressed is A's (even B)", (labels(c)["A"], screen.ctl_wait),
          ("east", False))
    gm.Menu.press(screen, "south")
    gm.Menu.press(screen, "guide")
    check("Guide is never taken (Steam's)", (labels(c)["A"], screen.ctl_wait), ("east", True))
    gm.Menu.press(screen, "rtrigger")
    check("and a trigger is", labels(c)["A"], "rtrigger")
    gm.Menu.press(screen, "ddown")
    gm.Menu.press(screen, "stick_up")
    gm.Menu.press(screen, "stick_up")
    check("moving wraps to the end (Back to the game)",
          gm.CONTROLS_END[screen.ctl_pos - len(c.rows)][0], "cancel")
    gm.Menu.press(screen, "stick_up")
    gm.Menu.press(screen, "south")
    check("Put back how they were", (labels(c)["A"], screen.ctl_done.is_set()), ("east", False))
    gm.Menu.press(screen, "ddown")
    gm.Menu.press(screen, "ddown")
    gm.Menu.press(screen, "ddown")
    gm.Menu.press(screen, "south")
    check("down from the end wraps to the first rows (B picked here)",
          (screen.ctl_pos, screen.ctl_wait, screen.ctl_done.is_set()), (1, True, False))
    gm.Menu.press(screen, "south")
    check("B now on the bottom button", labels(c)["B"], "south")
    screen.ctl_pos = len(c.rows)
    gm.Menu.press(screen, "south")
    check("Done: saved", (screen.ctl_done.is_set(), screen.ctl_result), (True, "save"))
    screen.ctl_done.clear()
    gm.Menu.press(screen, "east")
    check("B leaves without changes", (screen.ctl_done.is_set(), screen.ctl_result),
          (True, "cancel"))


def test_restart():
    print("The game closed for its controls comes back, Dolphin at its exact spot")
    pid = 4242
    check("nothing pending", (gm.restart_pending(pid), gm.take_restart(pid)), (False, None))
    gm.write_restart(pid, {"pending": True})
    check("pending while the screen is up", gm.restart_pending(pid), True)
    check("the menu gone without finishing: the game isn't started again",
          (gm.take_restart(pid), gm.restart_pending(pid)), (None, False))
    gm.write_restart(pid, {"again": True, "state": "/x.sav", "changed": True})
    check("finished: started again, once", (gm.take_restart(pid)["changed"],
                                            gm.take_restart(pid)), (True, None))
    state = write(os.path.join(ROOT, "st", "s.sav"), "x")
    check("Dolphin loads the spot kept", gm.resume_args("dolphin", {"state": state}),
          [f"--save_state={state}"])
    check("not for a missing file or another emulator",
          (gm.resume_args("dolphin", {"state": "/gone.sav"}),
           gm.resume_args("cemu", {"state": state})), ([], []))

    saves = os.path.join(ROOT, "StateSaves")
    write(os.path.join(saves, "GZLE01.s10"), "players own slot 10")
    rom = write(os.path.join(ROOT, "roms", "ww.iso"), "GZLE01" + "\0" * 64)
    menu = gm.GameMenu(1, "dolphin", ":0", "Wind Waker", actions=set(), pads=FakePads(),
                       rom=rom)
    pressed = []

    def press(display, key):
        pressed.append(key)
        assert not os.path.exists(os.path.join(saves, "GZLE01.s10")), "slot 10 not set aside"
        write(os.path.join(saves, "GZLE01.s10"), "the hidden spot")
    real = gm.press_key
    gm.press_key = press
    try:
        out = menu.hidden_save(saves, wait=5)
    finally:
        gm.press_key = real
    check("saved with Scroll Lock, kept apart from the player's states",
          (pressed, read(out), os.path.dirname(out) == gm.STATE_DIR), (["Scroll_Lock"],
                                                                       "the hidden spot", True))
    check("the player's own slot 10 put back", read(os.path.join(saves, "GZLE01.s10")),
          "players own slot 10")
    gm.press_key = lambda d, k: None
    try:
        check("no state made: None, slot 10 still the player's",
              (menu.hidden_save(saves, wait=1.2), read(os.path.join(saves, "GZLE01.s10"))),
              (None, "players own slot 10"))
    finally:
        gm.press_key = real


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


def test_resume_and_extras():
    print("Quick Resume's quit, the achievements screen, PrimeHack")
    check("a quit that keeps the spot says so; a resumed game can start from its save",
          [label for _a, label in gm.items({"save", "load", "quit", "keep", "fresh",
                                             "achievements"})],
          ["Resume", "Save state", "Load state", "Achievements", "Take a screenshot",
           "Start from your save instead", "Quit (your spot is kept)"])
    check("without them, as before", [a for a, _l in gm.items({"quit"})],
          ["resume", "screenshot", "quit"])
    pid = 5151
    check("no spot kept: None", gm.take_quit(pid), None)
    state = write(os.path.join(ROOT, "st", "quit.sav"), "spot")
    gm.write_quit(pid, state)
    check("the spot from the menu's quit, read once", (gm.take_quit(pid), gm.take_quit(pid)),
          (state, None))
    gm.write_quit(pid, os.path.join(ROOT, "st", "gone.sav"))
    check("a spot whose file is gone: None", gm.take_quit(pid), None)
    saves = os.path.join(ROOT, "QuitStates")
    rom = write(os.path.join(ROOT, "roms", "ww2.iso"), "GZLE01" + "\0" * 64)
    menu = gm.GameMenu(1, "dolphin", ":0", "Wind Waker", actions={"quit", "keep"},
                       pads=FakePads(), rom=rom)
    real = gm.press_key
    gm.press_key = lambda d, k: write(os.path.join(saves, "GZLE01.s10"), "at quit")
    try:
        out = menu.hidden_save(saves, wait=5, name="quit")
    finally:
        gm.press_key = real
    check("its own file, apart from the controls change's", os.path.basename(out),
          "quit-GZLE01.sav")
    ph = write(os.path.join(ROOT, "primehack", "Hotkeys.ini"), DOLPHIN)
    check("PrimeHack: Dolphin's keys in its own Hotkeys.ini",
          (gm.bind("primehack", {"primehack": ph}),
           "Save State/Save State Slot 10 = `XInput2/0/Virtual core pointer:Scroll_Lock`"
           in read(ph)), ({"save", "load", "quit", "controls", "graphics"}, True))
    check("and its state keys are Dolphin's", gm.EMU_KEYS["primehack"], gm.DOLPHIN_KEYS)
    write(os.path.join(ROOT, "primehack", "WiimoteNew.ini"), WIIMOTE)
    check("PrimeHack's controls are Dolphin's, in its folder",
          type(gm.controls_for("primehack", "wii",
                               files={"primehack": os.path.join(ROOT, "primehack")})).__name__,
          "DolphinControls")
    check("no achievements without RetroAchievements signed in",
          gm.achievements_wanted("snes", {"RETROACHIEVEMENTS": "on"}), False)

    class FakeAch:
        RA_SYSTEMS = {"snes": ()}

        @staticmethod
        def load_account():
            return {"user": "u", "key": "k"}

        @staticmethod
        def library_counts(acct, games):
            return {"this": {"ra": 7}} if games[0]["title"] == "Known" else {}

        @staticmethod
        def game_progress(acct, gid):
            return {"List": [{"Title": "First", "Description": "a", "Points": 5},
                             {"Title": "Second", "Description": "b", "Points": 10,
                              "DateEarned": "2026-12-01"}]}
    real_load = gm._load
    gm._load = lambda module, filename: FakeAch if "achievements" in filename else \
        real_load(module, filename)
    try:
        check("signed in and switched on: shown", gm.achievements_wanted(
            "snes", {"RETROACHIEVEMENTS": "on"}), True)
        check("switched off in Settings: not", gm.achievements_wanted(
            "snes", {"RETROACHIEVEMENTS": "off"}), False)
        check("unlocked first, with the count and points",
              gm.fetch_achievements("snes", "Known", ""),
              ("1 of 2 unlocked  ·  10 points", [(True, "Second", "b"),
                                                  (False, "First", "a")]))
        check("a game RetroAchievements doesn't know: said",
              gm.fetch_achievements("snes", "Unknown", "").startswith(
                  "RetroAchievements has no achievements"), True)
    finally:
        gm._load = real_load


def test_ports_graphics_melonds():
    print("A port's menu, Dolphin's graphics, melonDS's states")
    check("a port with its own settings menu: Port settings",
          [a for a, _l in gm.items({"portmenu"})], ["resume", "screenshot", "portmenu", "quit"])
    check("key combinations: modifiers held, then the key",
          (gm.key_combo("Shift+F1"), gm.key_combo("F1"), gm.key_combo("ctrl+alt+Delete"),
           gm.key_combo("plus")), (["Shift_L", "F1"], ["F1"],
                                   ["Control_L", "Alt_L", "Delete"], ["plus"]))
    check("melonDS: save and load state, by its own menu's shortcuts",
          (gm.bind("melonds"), gm.EMU_KEYS["melonds"]),
          ({"save", "load"}, {"save": "Shift+F1", "load": "F1"}))
    ini = os.path.join(ROOT, "GameSettings", "GZLE01.ini")
    write(ini, "[Core]\nCPUThread = True\n\n[Video_Settings]\nSafeTextureCacheColorSamples = 0\n")
    check("nothing set for the game yet", gm.read_graphics(ini), {"res": None, "wide": None})
    g = gm.next_graphics({"res": None, "wide": None}, "res")
    g = gm.next_graphics(gm.next_graphics(g, "res"), "wide")
    check("Ⓐ steps through the choices", g, {"res": 2, "wide": True})
    check("Dolphin's own setting comes round again",
          gm.next_graphics({"res": 6}, "res")["res"], None)
    check("shown in words", [label for _a, label in gm.graphics_entries(g)][:2],
          ["Resolution: 2× (720p)", "Widescreen hack: On"])
    gm.write_graphics(ini, 2, True)
    text = read(ini)
    check("kept in the game's own settings, its other lines untouched",
          ("CPUThread = True" in text, "SafeTextureCacheColorSamples = 0" in text,
           gm.read_graphics(ini)), (True, True, {"res": 2, "wide": True}))
    gm.write_graphics(ini, None, False)
    check("back to Dolphin's own: the line goes", ("InternalResolution" in read(ini),
                                                   gm.read_graphics(ini)),
          (False, {"res": None, "wide": False}))


for test in (test_bindings, test_controls, test_controls_presses, test_restart,
             test_hold_and_nav, test_pause_and_quit, test_screenshot_place, test_wanted,
             test_resume_and_extras, test_ports_graphics_melonds):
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

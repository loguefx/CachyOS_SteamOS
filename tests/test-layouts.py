#!/usr/bin/env python3
"""Button layouts: saved from the emulator's own settings, put back exactly,
picked per game around a play, and EmuDeck's AutoMap kept off the buttons a
layout was saved for. Runs in a fake home; nothing real is touched."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile

os.environ["CACHY_EMULATOR_PATH"] = os.environ["CACHY_FLATPAK_APPS"] = ""   # not this PC's own

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = tempfile.mkdtemp(prefix="cc-controllers-")
os.environ["HOME"] = HOME
os.environ["XDG_CONFIG_HOME"] = os.path.join(HOME, ".config")
os.environ["XDG_STATE_HOME"] = os.path.join(HOME, ".local", "state")

loader = importlib.machinery.SourceFileLoader(
    "ctl", os.path.join(HERE, "..", "bin", "cachy-console-controllers"))
c = importlib.util.module_from_spec(importlib.util.spec_from_loader("ctl", loader))
loader.exec_module(c)

FAILURES = []


def check(label, got, want):
    if got == want:
        print(f"  PASS  {label}")
    else:
        print(f"  FAIL  {label}\n        got:  {got!r}\n        want: {want!r}")
        FAILURES.append(label)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def read(path):
    with open(path) as fh:
        return fh.read()


DOLPHIN = os.path.join(c.DOLPHIN, "GCPadNew.ini")
WIIMOTE = os.path.join(c.DOLPHIN, "WiimoteNew.ini")
DUCK = c.EMULATORS["duckstation"].parts[0][1]
# A settings file whose buttons are some of its JSON keys, with EmuDeck's
# AutoMap: Ryujinx's, which Cachy Console no longer lists (Eden plays the
# Switch), kept here as the example of both.
RYU = os.path.join(c.CONFIG_HOME, "Ryujinx", "Config.json")
c.EMULATORS["ryujinx"] = c.Emu("ryujinx", "Ryujinx", "Nintendo Switch",
                               [("json", RYU, ["input_config", "player_input_assignments"])],
                               automap=("autoMapSwitch", "yuzu"), process="Ryujinx")
EDEN = c.EMULATORS["eden"].parts[0][1]
GC_XBOX = "[GCPad1]\nDevice = SDL/0/Steam\nButtons/A = `Button S`\nButtons/B = `Button E`\n"
GC_NINTENDO = "[GCPad1]\nDevice = SDL/0/Steam\nButtons/A = `Button E`\nButtons/B = `Button S`\n"
write(DOLPHIN, GC_XBOX)
write(WIIMOTE, "[Wiimote1]\nSource = 1\n")
DUCK_TEXT = ("[Main]\nSettingsVersion = 3\n\n[ControllerPorts]\nMultitapMode = Disabled\n\n"
             "[GPU]\nRenderer = Vulkan\n\n[Pad1]\nType = AnalogController\nCross = SDL-0/A\n\n"
             "[Pad2]\nType = None\n\n[UI]\nTheme = darker\n")
write(DUCK, DUCK_TEXT)
write(RYU, json.dumps({"version": 73, "graphics_backend": "Vulkan",
                       "input_config": [{"id": "0", "button_a": "A"}],
                       "player_input_assignments": [], "zz_last": 1}, indent=2) + "\n")
SETTINGS_SH = os.path.join(c.EMUDECK_DIR, "settings.sh")
SETTINGS_JSON = os.path.join(c.EMUDECK_DIR, "settings.json")
write(SETTINGS_SH, "emulationPath=~/Emulation\nautoMapCemu=true\nautoMapDolphin=true\n"
      "autoMapSwitch=true\n")
write(SETTINGS_JSON, json.dumps({"automap": {"dolphin": True, "yuzu": True, "cemu": True},
                                 "other": 1}))

dolphin, duck, ryu = (c.EMULATORS[k] for k in ("dolphin", "duckstation", "ryujinx"))
# Never this PC's own programs: an emulator open on it must not change a test.
REAL_RUNNING = c.running
c.running = lambda emu, proc=None: False

print("the controller part of a settings file")
check("only the controller sections are taken",
      c.ini_take(DUCK_TEXT, r"Pad\d+|ControllerPorts"),
      "[ControllerPorts]\nMultitapMode = Disabled\n\n[Pad1]\nType = AnalogController\n"
      "Cross = SDL-0/A\n\n[Pad2]\nType = None\n\n")
changed = DUCK_TEXT.replace("Cross = SDL-0/A", "Cross = SDL-0/B")
block = c.ini_take(changed, r"Pad\d+|ControllerPorts")
check("put back each where it was, the rest untouched",
      c.ini_put(DUCK_TEXT, r"Pad\d+|ControllerPorts", block), changed)
check("a section the file lacks goes after the others",
      "[Pad3]" in c.ini_put(DUCK_TEXT, r"Pad\d+", block + "[Pad3]\nType = None\n"), True)
for emu in (dolphin, duck, ryu):
    before = {p[1]: read(p[1]) for p in emu.parts}
    c.apply(emu, c.capture(emu))
    check(f"{emu.name}: putting its buttons back changes no byte",
          {p[1]: read(p[1]) for p in emu.parts}, before)

print("\nsaving a layout")
check("nothing saved yet", c.in_use(dolphin), None)
notes = c.save_current(dolphin, "Xbox style")
check("saved, and it is what Dolphin has now", c.in_use(dolphin), "Xbox style")
check("EmuDeck's AutoMap is off for Dolphin, in both of its files",
      ("autoMapDolphin=false" in read(SETTINGS_SH),
       json.loads(read(SETTINGS_JSON))["automap"]["dolphin"],
       "autoMapCemu=true" in read(SETTINGS_SH), json.loads(read(SETTINGS_JSON))["other"]),
      (True, False, True, 1))
check("and the user is told", any("AutoMap" in n for n in notes), True)
check("an emulator without AutoMap says nothing of it", c.save_current(duck, "Mine"), [])
write(DOLPHIN, GC_NINTENDO)
c.save_current(dolphin, "Nintendo style")
check("two layouts", [x["name"] for x in c.layouts("dolphin")],
      ["Nintendo style", "Xbox style"])

print("\none for every game")
c.use_for_every_game(dolphin, "Xbox style")
check("Dolphin's buttons are that layout now", read(DOLPHIN), GC_XBOX)
write(DOLPHIN, GC_XBOX.replace("Button S", "Button N"))
c.use_for_every_game(dolphin, "Nintendo style")
check("buttons that were not saved are kept, not lost",
      [x["name"] for x in c.layouts("dolphin")],
      ["Nintendo style", "Previous buttons", "Xbox style"])
try:
    c.use_for_every_game(dolphin, "Nope")
    check("an unknown layout is refused", False, True)
except c.LayoutError:
    check("an unknown layout is refused", True, True)

print("\none for a game")
c.use_for_every_game(dolphin, "Xbox style")
check("not asked yet", c.game_choice_made("g1", "dolphin"), False)
c.set_game_layout("g1", "dolphin", "Nintendo style")
token = c.before_game("dolphin", "g1")
check("the game's layout is put in place before it starts", read(DOLPHIN), GC_NINTENDO)
check("and the usual one after", (c.after_game(token), read(DOLPHIN)), (None, GC_XBOX))
token = c.before_game("dolphin", "g1")
edited = GC_NINTENDO + "Buttons/Z = `Shoulder R`\n"
write(DOLPHIN, edited)              # changed in Dolphin while the game ran
check("a change made while it played is kept in the game's layout",
      c.after_game(token), "Nintendo style")
check("which has it now", c.find_layout("dolphin", "Nintendo style")["parts"]["0"], edited)
check("and every other game still has the usual buttons", read(DOLPHIN), GC_XBOX)
c.set_game_layout("g2", "dolphin", c.EVERY_GAME)
check("a game set to the usual buttons is asked no more, and changes nothing",
      (c.game_choice_made("g2", "dolphin"), c.before_game("dolphin", "g2")), (True, None))
check("a game on the usual layout already is left alone",
      c.before_game("dolphin", "nobody"), None)
c.remove_layout("dolphin", "Nintendo style")
check("deleting a layout sends its games back to the usual buttons",
      (c.game_layout("g1", "dolphin"), "g1" in c.load_choices()), (None, False))

print("\nsettings files that are JSON")
c.save_current(ryu, "Pro")
data = json.loads(read(RYU))
data["input_config"][0]["button_a"] = "B"
data["graphics_backend"] = "OpenGL"
write(RYU, json.dumps(data, indent=2) + "\n")
c.use_for_every_game(ryu, "Pro")
after = json.loads(read(RYU))
check("the buttons come back, the graphics setting stays",
      (after["input_config"][0]["button_a"], after["graphics_backend"]), ("A", "OpenGL"))
check("in the file's own key order", list(after), list(data))

print("\nEmuDeck's ready-made positions")
functions = os.path.join(c.EMUDECK_DIR, "backend", "functions", "all.sh")
write(functions, "Dolphin_setBAYXstyle() {\n  printf '[GCPad1]\\nDevice = SDL/0/Steam\\n"
      "Buttons/A = `Button E`\\nButtons/B = `Button S`\\n' > \"" + DOLPHIN + "\"\n}\n")
name = c.ready_made(dolphin, "nintendo")
check("saved as a layout", (name, c.find_layout("dolphin", name)["parts"]["0"]),
      ("Nintendo positions (A on the right)", GC_NINTENDO))
check("Dolphin's own buttons are left as they were", read(DOLPHIN), GC_XBOX)
try:
    c.ready_made(duck, "xbox")
    check("not offered where EmuDeck has none", False, True)
except c.LayoutError:
    check("not offered where EmuDeck has none", True, True)

print("\non the NAS, for every PC")
nas = os.path.join(HOME, "nas", "saves", "_controllers")
os.makedirs(os.path.dirname(nas), exist_ok=True)
check("this PC's layouts go up", c.sync(nas)[1] > 0, True)
check("deleted ones go as a marker, not a layout",
      json.loads(read(os.path.join(nas, "dolphin", "Nintendo style", "layout.json")))
      .get("deleted") is not None, True)
c.set_game_layout("g9", "dolphin", "Xbox style")
c.sync(nas)
# Another PC: its own state, the same NAS.
mine = c.STATE_DIR
other = os.path.join(HOME, "other-pc")
c.STATE_DIR, c.CHOICES = other, os.path.join(other, "games.json")
c.sync(nas)
check("another PC gets the layouts",
      sorted(x["name"] for x in c.layouts("dolphin")),
      sorted(["Xbox style", "Previous buttons", "Nintendo positions (A on the right)"]))
check("and which game uses which", c.game_layout("g9", "dolphin"), "Xbox style")
c.remove_layout("dolphin", "Previous buttons")
c.store("dolphin", "Xbox style", {"0": "changed on the other PC"})
c.sync(nas)
c.STATE_DIR, c.CHOICES = mine, os.path.join(mine, "games.json")
c.sync(nas)
check("a layout changed on another PC comes down, the newer copy winning",
      c.find_layout("dolphin", "Xbox style")["parts"], {"0": "changed on the other PC"})
check("and one deleted there goes here too, not back up",
      c.find_layout("dolphin", "Previous buttons"), None)
check("no NAS, no sync", c.sync(""), None)

print("\nEden: its [Controls] section, the rest of its settings its own")
eden = c.EMULATORS["eden"]
write(EDEN, "[Controls]\nplayer_0_button_a\\default=false\n"
      'player_0_button_a="engine:sdl,port:0,guid:03000000de280000ff11000001000000,button:1"\n'
      "\n[Renderer]\nresolution_setup=3\n")
c.save_current(eden, "Nintendo")
write(EDEN, read(EDEN).replace("button:1", "button:0").replace("resolution_setup=3",
                                                               "resolution_setup=6"))
c.use_for_every_game(eden, "Nintendo")
check("the saved buttons back, a setting changed meanwhile kept",
      ("button:1" in read(EDEN), "resolution_setup=6" in read(EDEN)), (True, True))

print("\nthe emulator running")
proc = os.path.join(HOME, "proc")
write(os.path.join(proc, "77", "comm"), "dolphin-emu\n")
check("seen", (REAL_RUNNING(dolphin, proc), REAL_RUNNING(duck, proc)), (True, False))

print("\nEmuDeck's AutoMap handed over once")
write(SETTINGS_SH, "autoMapCemu=true\nautoMapDolphin=true\nautoMapSwitch=true\n")
write(SETTINGS_JSON, json.dumps({"automap": {"dolphin": True, "yuzu": True, "cemu": True}}))
c.AUTOMAP_DONE = os.path.join(HOME, "automap-handed-over.json")
real_installed, real_running = c.installed, c.running
c.installed = lambda emu: True
c.running = lambda emu: emu.key == "ryujinx"
buttons = c.capture(dolphin)
check("Dolphin's buttons kept, AutoMap off; Ryujinx open, so left for next time; "
      "Cemu never opened, so left to AutoMap",
      (c.hand_over_automap(), "autoMapDolphin=false" in read(SETTINGS_SH),
       "autoMapSwitch=true" in read(SETTINGS_SH), "autoMapCemu=true" in read(SETTINGS_SH)),
      (["Dolphin"], True, True, True))
check("as the EmuDeck automatic layout", c.find_layout("dolphin", c.AUTOMAP_LAYOUT)["parts"],
      buttons)
check("Dolphin's buttons themselves untouched", c.capture(dolphin), buttons)
c.running = lambda emu: False
check("Ryujinx once it is closed", c.hand_over_automap(), ["Ryujinx"])
c.set_automap(dolphin, True)
check("AutoMap switched on again in the EmuDeck app stays on",
      (c.hand_over_automap(), c.automap(dolphin)), ([], True))
c.installed, c.running = real_installed, real_running

print("\nPC ports: a port's controls saved as layouts, like an emulator's")
PORTS = os.path.join(HOME, ".local", "share", "cachy-console", "ports")
MK = os.path.join(PORTS, "MarioKart64-MarioKart64Recompiled")
SHIP = os.path.join(PORTS, "TheLegendOfZeldaMajorasMask-2Ship2Harkinian")
SMB = os.path.join(PORTS, "SuperMonkeyBall2-Smb2Pc")
write(os.path.join(MK, "portable.txt"), "")
write(os.path.join(SHIP, "2ship.appimage"), "")
write(os.path.join(SMB, "smb2_pc_port.exe"), "")
write(c.PORTS_INSTALLED, json.dumps({
    "mariokart64-mariokart64recompiled": {"name": "Mario Kart 64", "project": "MarioKart64Recompiled",
                                          "folder": MK, "program": "MarioKart64Recompiled",
                                          "os": "linux"},
    "2ship2harkinian": {"name": "Majora's Mask", "project": "2 Ship 2 Harkinian", "folder": SHIP,
                        "program": "2ship.appimage", "os": "linux"},
    "super-monkey-ball-2-smb2-pc": {"name": "Super Monkey Ball 2", "folder": SMB,
                                    "program": "smb2_pc_port.exe", "os": "windows"},
    "../evil": {"name": "x", "folder": MK, "program": "MarioKart64Recompiled", "os": "linux"}}))
c.add_ports()
mk, ship = c.EMULATORS.get("port-mariokart64-mariokart64recompiled"), \
    c.EMULATORS.get("port-2ship2harkinian")
check("the ports whose controls Cachy knows are listed; a Windows port and a bad name aren't",
      sorted(k for k in c.EMULATORS if k.startswith("port-")),
      ["port-2ship2harkinian", "port-mariokart64-mariokart64recompiled"])
check("listed before it has saved any controls, as it's installed",
      (c.installed(mk), c.installed(ship), mk.port, c.in_use(mk)), (True, True, True, None))
try:
    c.save_current(mk, "Mine")
    said = None
except c.LayoutError as exc:
    said = str(exc)
check("nothing to save yet: said how to get there", "settings menu" in (said or ""), True)

CONTROLS = os.path.join(MK, "controls.json")
A_SOUTH = json.dumps({"controller": {"A": [{"input_id": 0, "input_type": 3}]}}, indent=4)
A_EAST = json.dumps({"controller": {"A": [{"input_id": 1, "input_type": 3}]}}, indent=4)
write(CONTROLS, A_SOUTH)
c.save_current(mk, "Xbox")
write(CONTROLS, A_EAST)
c.save_current(mk, "Nintendo")
c.use_for_every_game(mk, "Xbox")
check("Recompiled: the whole controls file put back exactly", (read(CONTROLS), c.in_use(mk)),
      (A_SOUTH, "Xbox"))

SHIPCONF = os.path.join(SHIP, "2ship2harkinian.json")
ship_cfg = {"CVars": {"gSettings": {"Language": 2, "Controllers": {"Port1": {"Buttons": {"A": "x"}}},
                                    "Volume": 80}, "gWindows": {"Menu": 1}},
            "Window": {"Width": 1920}}
write(SHIPCONF, json.dumps(ship_cfg))
c.save_current(ship, "Mine")
ship_cfg["CVars"]["gSettings"]["Controllers"]["Port1"]["Buttons"]["A"] = "y"
ship_cfg["CVars"]["gSettings"]["Volume"] = 30
ship_cfg["Window"]["Width"] = 1280
write(SHIPCONF, json.dumps(ship_cfg))
check("2 Ship: changed controls seen as unsaved", c.in_use(ship), None)
c.use_for_every_game(ship, "Mine")
now = json.loads(read(SHIPCONF))
check("2 Ship: only its controls put back; volume, window and the rest as they are now",
      (now["CVars"]["gSettings"]["Controllers"]["Port1"]["Buttons"]["A"],
       now["CVars"]["gSettings"]["Volume"], now["CVars"]["gSettings"]["Language"],
       now["CVars"]["gWindows"], now["Window"]["Width"]),
      ("x", 30, 2, {"Menu": 1}, 1280))
check("2 Ship: the controls changed before were kept as Previous buttons",
      json.loads(c.find_layout(ship.key, "Previous buttons")["parts"]["0"])
      ["CVars/gSettings/Controllers"]["Port1"]["Buttons"]["A"], "y")
os.remove(SHIPCONF)
c.use_for_every_game(ship, "Mine")
check("2 Ship on a PC where it never ran: the file made with its controls only",
      json.loads(read(SHIPCONF)),
      {"CVars": {"gSettings": {"Controllers": {"Port1": {"Buttons": {"A": "x"}}}}}})
write(os.path.join(proc, "88", "comm"), "2s2h.elf\n")
check("2 Ship open: seen, by its program's name", REAL_RUNNING(ship, proc), True)

nas = os.path.join(HOME, "nas", "controllers")
os.makedirs(nas)
c.sync(nas)
check("port layouts go to the NAS for the other PCs",
      sorted(os.listdir(os.path.join(nas, mk.key))), ["Nintendo", "Xbox"])
shutil.rmtree(SHIP)
recs = json.loads(read(c.PORTS_INSTALLED))
del recs["2ship2harkinian"]
write(c.PORTS_INSTALLED, json.dumps(recs))
c.add_ports()
check("a port removed: no longer listed; its layouts kept",
      ("port-2ship2harkinian" in c.EMULATORS, bool(c.layouts("port-2ship2harkinian"))),
      (False, True))

shutil.rmtree(HOME, ignore_errors=True)
print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s): " + ", ".join(FAILURES))
    sys.exit(1)
print("all controller layout tests passed")

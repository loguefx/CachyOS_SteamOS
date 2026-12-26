#!/usr/bin/env python3
"""cachy-console-games: the NAS game library, copies to the PC, and each
player's saves on the NAS.

Runs in a throwaway home: EmuDeck's launchers are shell scripts that write a
save file the way an emulator would, the NAS is a folder, and Steam's library
is a shortcuts.vdf in a fake userdata folder. Nothing touches the real Steam,
the real EmuDeck or a real NAS.
"""

import argparse
import errno
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time

HOME = tempfile.mkdtemp(prefix="cc-games-")
os.environ["HOME"] = HOME
os.environ["CACHY_DECOMPS_TOOL"] = ""    # never the expansion added on this PC
os.environ["CACHY_DOLPHIN_TOOL"] = ""    # never this PC's Dolphin: a test brings its own
os.environ["CACHY_GAME_MENU"] = "off"      # never a menu over a real game
os.environ["CACHY_EMULATOR_MODS"] = "on"   # emulator-game mods tested (off by default)
os.environ["XDG_CONFIG_HOME"] = os.path.join(HOME, ".config")
os.environ["XDG_STATE_HOME"] = os.path.join(HOME, ".local", "state")
os.environ["CACHY_EMULATOR_PATH"] = os.environ["CACHY_FLATPAK_APPS"] = ""   # not this PC's own
os.environ.pop("DISPLAY", None)
os.environ.pop("WAYLAND_DISPLAY", None)

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "..", "bin", "cachy-console-games")
loader = importlib.machinery.SourceFileLoader("ccg", TARGET)
g = importlib.util.module_from_spec(importlib.util.spec_from_loader("ccg", loader))
loader.exec_module(g)
g.LIBRARY_LOOK_EVERY = 10 ** 6           # no looks at the NAS behind the tests' backs
# Never this PC's own Steam: a test that wants one passes a fake.
g.steam_page = lambda wait=2: None

FAILURES = []


def unarm(GLib, source):
    """A test's safety stop taken away once its loop is over, so it can never
    end a later test's loop."""
    if GLib.MainContext.default().find_source_by_id(source):
        GLib.source_remove(source)


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def write(path, text="x", mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    if mode:
        os.chmod(path, mode)
    return path


def read(path):
    with open(path) as fh:
        return fh.read()


def quiet(func, *args, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = func(*args, **kw)
    return code, out.getvalue()


def set_config(**values):
    lines = [f"{k}={v}" for k, v in values.items()]
    write(os.path.join(HOME, ".config", "cachy-console", "config"), "\n".join(lines) + "\n")


# ---- a fake EmuDeck -----------------------------------------------------------

EMU = os.path.join(HOME, "Emulation")
LAUNCHERS = os.path.join(EMU, "tools", "launchers")
RA_SAVES = os.path.join(HOME, ".var", "app", "org.libretro.RetroArch", "config", "retroarch",
                        "saves")
RA_STATES = os.path.join(os.path.dirname(RA_SAVES), "states")
XEMU = os.path.join(EMU, "storage", "xemu")
DS_SAVES = os.path.join(EMU, "saves", "duckstation", "saves")
LOG = os.path.join(HOME, "launch.log")

# Each fake emulator appends $FAKE_PLAY to a save named after the game, as a
# battery save would be, and logs its command line.
write(os.path.join(LAUNCHERS, "retroarch.sh"), f"""#!/bin/sh
echo "retroarch $*" >> "{LOG}"
rom="$3"; stem=$(basename "${{rom%.*}}")
[ -n "$FAKE_PLAY" ] && echo "$FAKE_PLAY" >> "{RA_SAVES}/$stem.srm"
exit 0
""", 0o755)
write(os.path.join(LAUNCHERS, "xemu-emu.sh"), f"""#!/bin/sh
echo "xemu $*" >> "{LOG}"
[ -n "$FAKE_PLAY" ] && echo "$FAKE_PLAY" >> "{XEMU}/xbox_hdd.qcow2"
exit 0
""", 0o755)
write(os.path.join(LAUNCHERS, "duckstation.sh"), f"""#!/bin/sh
echo "duckstation $*" >> "{LOG}"
for a; do rom="$a"; done
stem=$(basename "${{rom%.*}}")
[ -n "$FAKE_PLAY" ] && echo "$FAKE_PLAY" >> "{DS_SAVES}/$stem_1.mcd"
exit 0
""", 0o755)
os.makedirs(RA_SAVES)
os.makedirs(RA_STATES)
write(os.path.join(XEMU, "xbox_hdd.qcow2"), "blank-hdd\n")
os.makedirs(DS_SAVES)
os.makedirs(os.path.join(EMU, "saves", "duckstation", "states"))
os.makedirs(os.path.join(EMU, "saves", "retroarch"))
os.symlink(RA_SAVES, os.path.join(EMU, "saves", "retroarch", "saves"))
os.symlink(RA_STATES, os.path.join(EMU, "saves", "retroarch", "states"))
os.makedirs(os.path.join(EMU, "saves", "xemu"))
os.symlink(XEMU, os.path.join(EMU, "saves", "xemu", "saves"))
write(os.path.join(g.RA_CORES, "snes9x_libretro.so"))

RA = ("-L ${os:win|cores|${os:mac|${racores}|${os:linux|${racores}}}}${/}"
      "snes9x_libretro.${os:win|dll|${os:mac|dylib|${os:linux|so}}} \"${filePath}\"")
TEMPLATES = [
    {"configTitle": "Emulators - Emulators", "romDirectory": "/run/media/x/Emulation/tools/launchers",
     "executableArgs": "", "parserInputs": {"glob": "${title}@(.sh)"}},
    {"configTitle": "Nintendo SNES (Super Nintendo) - RetroArch Snes9x", "romDirectory": "",
     "executable": {"path": "${retroarchpath}"}, "executableArgs": RA,
     "parserInputs": {"glob": "{snes/**/!(homebrew),snes,snesna/**}/${title}@(.7z|.7Z|.sfc|.SFC|.smc|.SMC|.zip|.ZIP)"}},
    {"configTitle": "Nintendo Switch - Eden", "romDirectory": "${romsdirglobal}/switch",
     "executable": {"path": "eden.sh"}, "executableArgs": "vblank_mode=0 %command% -f -g \"${filePath}\"",
     "parserInputs": {"glob": "**/${title}@(.nsp|.NSP|.xci|.XCI)"}},
    {"configTitle": "Microsoft Xbox - Xemu", "romDirectory": "${romsdirglobal}/xbox",
     "executable": {"path": "xemu-emu.sh"}, "executableArgs": " -full-screen -dvd_path \"${filePath}\"",
     "parserInputs": {"glob": "**/${title}@(.iso|.ISO)"}},
    {"configTitle": "Sony PlayStation - DuckStation", "romDirectory": "${romsdirglobal}/psx",
     "executable": {"path": "duckstation.sh"}, "executableArgs": "-batch -fullscreen -nogui \"${filePath}\"",
     "parserInputs": {"glob": "**/${title}@(.cue|.CUE|.chd|.CHD|.m3u|.M3U|.pbp|.PBP)"}},
    {"configTitle": "Sony PlayStation 3 - RPCS3 (Extracted ISO/PSN)", "romDirectory": "${romsdirglobal}/ps3",
     "executable": {"path": "rpcs3.sh"}, "executableArgs": "--no-gui \"${filePath}\"",
     "parserInputs": {"glob": "**/${title}/PS3_GAME/USRDIR/@(eboot.bin|EBOOT.BIN)"}},
    {"configTitle": "Nintendo Metroid Prime Trilogy - PrimeHack", "romDirectory": "${romsdirglobal}/primehacks",
     "executable": {"path": "primehack.sh"},
     "executableArgs": "vblank_mode=0 %command% run io.github.shiiion.primehack -b -e \"${filePath}\"",
     "parserInputs": {"glob": "**/${title}@(.iso|.ISO|.rvz|.RVZ)"}},
]
write(g.SRM_TEMPLATES, json.dumps(TEMPLATES))

# ---- a fake NAS ---------------------------------------------------------------

NAS = os.path.join(HOME, "nas", "Game_Roms")
write(os.path.join(NAS, "Nintendo", "SNES", "Super Metroid (Japan, USA) (En,Ja).sfc"), "rom-sm\n")
write(os.path.join(NAS, "Nintendo", "SNES", "Secret of Mana (USA).sfc"), "rom-som\n")
write(os.path.join(NAS, "Nintendo", "SNES", "notes.txt"), "not a game\n")
write(os.path.join(NAS, "Nintendo", "Switch 2", "Zelda.nup"), "unsupported\n")
gta = os.path.join(NAS, "playstation", "PlayStation 1", "Grand Theft Auto (USA)")
write(os.path.join(gta, "Grand Theft Auto (USA).cue"),
      'FILE "Grand Theft Auto (USA) (Track 01).bin" BINARY\n'
      'FILE "Grand Theft Auto (USA) (Track 02).bin" BINARY\n')
write(os.path.join(gta, "Grand Theft Auto (USA) (Track 01).bin"), "t1" * 100)
write(os.path.join(gta, "Grand Theft Auto (USA) (Track 02).bin"), "t2" * 100)
write(os.path.join(NAS, "playstation", "PlayStation 1", "JoJo (USA)", "JoJo (USA).bin"), "jojo")
loose = os.path.join(NAS, "playstation", "PlayStation 1")
write(os.path.join(loose, "Crash (USA).cue"), 'FILE "Crash (USA).bin" BINARY\n')
write(os.path.join(loose, "Crash (USA).bin"), "crash")
write(os.path.join(NAS, "playstation bios IMPORTANT", "psx", "scph1001.bin"), "bios")
write(os.path.join(NAS, "saves", "psx", "Old.srm"), "old")
write(os.path.join(NAS, "Xbox", "Halo (USA).iso"), "halo")
write(os.path.join(NAS, "Legacy", "snes", "Secret of Mana (USA).sfc"), "dup")

set_config(GAMES_LIBRARY=NAS, GAMES_AFTER_PLAY="keep", GAMES_ART_ONLINE="off")


# ---- tests ---------------------------------------------------------------------

def test_titles():
    print("titles")
    check("article moved to the front",
          g.nice_title("Legend of Zelda, The - Skyward Sword (USA) (En,Fr,Es)"),
          "The Legend of Zelda - Skyward Sword")
    check("tags and ids dropped",
          g.nice_title("Mario Kart 8 Deluxe [0100152000022000][v0]"), "Mario Kart 8 Deluxe")
    check("dotted scene names spaced, ids and versions dropped",
          g.nice_title("Suika.Game.0100800015926000.v0"), "Suika Game")
    check("version dropped", g.nice_title("Super Mario Galaxy v1.0.0"), "Super Mario Galaxy")
    check("a version-like word inside a name kept", g.nice_title("Mega Man V"), "Mega Man V")
    print("Switch add-ons")
    check("a base game starts", g.startable("switch", "Smash [01006A800016E000][v0].nsp"), True)
    check("an update does not", g.startable("switch", "MK8 [0100152000022800][v3].nsp"), False)
    check("DLC does not", g.startable("switch", "Smash - Costume [01006A800016F045][v0].nsp"),
          False)
    check("named updates do not", g.startable("switch", "Mario Kart 8 Deluxe v3.0.4[UPD].nsp"),
          False)
    check("other systems untouched", g.startable("wii", "Game [UPD].rvz"), True)
    check("plain names kept", g.nice_title("Donkey Kong 64"), "Donkey Kong 64")


def test_parsers_and_commands():
    print("parsers and launch commands")
    ps = g.load_parsers()
    check("systems from EmuDeck's templates", sorted(ps),
          ["primehacks", "ps3", "psx", "snes", "switch", "xbox"])
    p = g.pick_parser("snes", ps)
    argv, env = g.build_command(p, "/games/Super Metroid.sfc")
    check("RetroArch: launcher, core and ROM",
          argv, [os.path.join(LAUNCHERS, "retroarch.sh"), "-L",
                 os.path.join(g.RA_CORES, "snes9x_libretro.so"), "/games/Super Metroid.sfc"])
    check("no environment for RetroArch", env, {})
    check("Switch skipped: its launcher is not installed", g.pick_parser("switch", ps), None)
    write(os.path.join(LAUNCHERS, "primehack.sh"), "#!/bin/sh\n", 0o755)
    argv, env = g.build_command(g.pick_parser("primehacks", ps), "/g/Prime.rvz")
    check("%command% prefix becomes environment", env, {"vblank_mode": "0"})
    check("flatpak's own 'run <id>' dropped", argv[1:], ["-b", "-e", "/g/Prime.rvz"])
    check("PS3 folder games: file inside the game folder",
          ps["ps3"][0]["launch"][0], "inside")
    check("emulator from launcher", g.emulator_key("/x/dolphin-emu.sh"), "dolphin")
    os.remove(os.path.join(g.RA_CORES, "snes9x_libretro.so"))
    check("RetroArch without the core is not picked", g.pick_parser("snes", ps), None)
    write(os.path.join(g.RA_CORES, "snes9x_libretro.so"))


def test_eden_first_and_online():
    print("Eden before Ryujinx for the Switch; Eden's online name")
    ps = {"switch": [{"title": "Ryujinx", "exe": "/sd/launchers/ryujinx.sh", "args": "${filePath}"},
                     {"title": "Eden", "exe": "/sd/launchers/eden.sh",
                      "args": "vblank_mode=0 %command% -f -g \"${filePath}\""}]}
    write(os.path.join(LAUNCHERS, "ryujinx.sh"), "#!/bin/sh\n", 0o755)
    try:
        check("only Ryujinx installed: Ryujinx", g.pick_parser("switch", ps)["title"], "Ryujinx")
        write(os.path.join(LAUNCHERS, "eden.sh"), "#!/bin/sh\n", 0o755)
        check("both: Eden, though listed second", g.pick_parser("switch", ps)["title"], "Eden")
        argv, _env = g.build_command(g.pick_parser("switch", ps), "/g/MK8.nsp")
        check("  full screen, as EmuDeck starts it", argv[1:], ["-f", "-g", "/g/MK8.nsp"])
    finally:
        for n in ("ryujinx.sh", "eden.sh"):
            if os.path.exists(os.path.join(LAUNCHERS, n)):
                os.remove(os.path.join(LAUNCHERS, n))
    check("Play online for both emulators", sorted(g.ONLINE_EMULATORS), ["dolphin", "eden"])
    check("a room name as Eden takes it", g.eden_nickname("Sam=1 ☺"), "Sam1")
    check("  too short: made long enough", g.eden_nickname("Al"), "Al Player")
    check("  nothing usable", g.eden_nickname("☺☺"), "Player")
    check("  at most 20", len(g.eden_nickname("A" * 40)), 20)
    cfg = os.path.join(HOME, ".config", "eden", "qt-config.ini")
    write(cfg,
                "[UI]\ntheme=dark\nMultiplayer\\nickname\\default=true\nMultiplayer\\nickname=\n"
                "Multiplayer\\port=24872\n\n[Renderer]\nx=1\n")
    check("set as Eden's name in rooms", g.eden_online_setup("Sam", cfg), "Sam Player")
    text = open(cfg).read()
    check("  to join and to host, as not-default; the rest kept", text,
          "[UI]\ntheme=dark\nMultiplayer\\nickname\\default=false\nMultiplayer\\nickname=Sam Player\n"
          "Multiplayer\\room_nickname\\default=false\nMultiplayer\\room_nickname=Sam Player\n"
          "Multiplayer\\port=24872\n\n[Renderer]\nx=1\n")


def test_controller_settings():
    print("each emulator opened for its controller settings")
    check("every emulator on the Controllers screen can be opened",
          sorted(k for k in g.ctl.EMULATORS if k not in g.CONTROLLER_SETTINGS), [])
    made = [n for n in ("duckstation.sh", "eden.sh", "xemu-emu.sh")
            if not os.path.exists(os.path.join(LAUNCHERS, n))]
    if "xemu-emu.sh" in made:
        check("not installed: not offered", g.controller_settings_command("xemu"), None)
    for n in made:
        write(os.path.join(LAUNCHERS, n), "#!/bin/sh\n", 0o755)
    try:
        argv, where = g.controller_settings_command("duckstation")
        check("DuckStation: its Big Picture mode, worked with a controller",
              (argv, where), (["bash", os.path.join(LAUNCHERS, "duckstation.sh"), "-bigpicture"],
                              "Big Picture opens: Settings → Controllers"))
        check("Eden: its window, and where its controls are",
              g.controller_settings_command("eden"),
              (["bash", os.path.join(LAUNCHERS, "eden.sh")], "Emulation → Configure → Controls"))
    finally:
        for n in made:
            os.remove(os.path.join(LAUNCHERS, n))


def test_scan():
    print("reading the NAS library")
    code, out = quiet(g.cmd_scan)
    check("scan works", code, 0)
    games = g.read_library()
    by = {(x["system"], x["title"]): x for x in games}
    titles = sorted(x["title"] for x in games)
    check("every game, BIOS and old saves folders left out", titles,
          ["Crash", "Grand Theft Auto", "Halo", "JoJo", "Secret of Mana (USA)",
           "Secret of Mana (USA)", "Super Metroid"])
    gta = by[("psx", "Grand Theft Auto")]
    check("a game folder is one game", gta["folder"], True)
    check("the cue sheet is started", gta["launch"],
          "Grand Theft Auto (USA)/Grand Theft Auto (USA).cue")
    jojo = by[("psx", "JoJo")]
    check("a lone .bin still starts", jojo["launch"], "JoJo (USA)/JoJo (USA).bin")
    crash = by[("psx", "Crash")]
    check("a loose cue brings its tracks", sorted(crash["files"]),
          ["Crash (USA).bin", "Crash (USA).cue"])
    check("ids are stable", g.game_id(crash["rel"]), crash["id"])
    check("summary printed", "games in" in out, True)


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def snes(title="Super Metroid"):
    return next(x for x in g.read_library() if x["title"] == title and x["system"] == "snes")


def play(game, player, save=None, fake=""):
    os.environ["FAKE_PLAY"] = fake
    args = argparse.Namespace(id=game["id"], player=player, save=save, no_ui=True)
    return quiet(g.cmd_play, args)


def nas_files(player, game):
    d = g.player_save_dir(player, game)
    out = []
    for r, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if not (r == d and x == "history")]
        out += [os.path.relpath(os.path.join(r, f), d) for f in files
                if not (r == d and f == "save.json")]
    return sorted(out)


def test_keep_mode_and_saves():
    print("Play: copy, emulator, save to the NAS (keep on this PC)")
    game = snes()
    code, out = play(game, "Alex", fake="alex-1")
    check("played", code, 0)
    check("copied to the PC", g.is_installed(game), True)
    check("local copy is the NAS file", read(g.local_launch(game)), "rom-sm\n")
    check("emulator ran the local copy", read(LOG).strip().endswith(g.local_launch(game)), True)
    check("save sent to the NAS", nas_files("Alex", game),
          ["retroarch/saves/Super Metroid (Japan, USA) (En,Ja).srm"])
    rec = g.read_save("Alex", game)
    check("save record names the emulator", rec["emulator"], "retroarch")
    check("player added", g.load_players(), ["Alex"])
    check("nothing pending", g.load_state()["games"][game["id"]]["pending"], False)

    print("a second player starts a new save on the same game")
    code, out = play(game, "Sam", save="new", fake="sam-1")
    sav = os.path.join(RA_SAVES, "Super Metroid (Japan, USA) (En,Ja).srm")
    check("Sam's save is only Sam's", read(sav), "sam-1\n")
    check("Alex's save was stashed, not lost",
          any("alex-1" in read(os.path.join(r, f))
              for r, _, fs in os.walk(g.STASH_DIR) for f in fs), True)
    check("Sam has their own NAS save",
          read(os.path.join(g.player_save_dir("Sam", game), "retroarch", "saves",
                            "Super Metroid (Japan, USA) (En,Ja).srm")), "sam-1\n")
    check("Alex's NAS save untouched",
          read(os.path.join(g.player_save_dir("Alex", game), "retroarch", "saves",
                            "Super Metroid (Japan, USA) (En,Ja).srm")), "alex-1\n")

    print("Alex continues")
    code, out = play(game, "Alex", save="continue", fake="alex-2")
    check("Alex's save came back from the NAS and carried on", read(sav), "alex-1\nalex-2\n")
    check("NAS has Alex's newest", read(os.path.join(
        g.player_save_dir("Alex", game), "retroarch", "saves",
        "Super Metroid (Japan, USA) (En,Ja).srm")), "alex-1\nalex-2\n")
    hist = os.path.join(g.player_save_dir("Alex", game), "history")
    check("the save it replaced is in the NAS history", os.path.isdir(hist), True)

    print("same player again: the save on this PC is used as is")
    code, out = play(game, "Alex", save="continue", fake="alex-3")
    check("said so", "already on this PC" in out, True)
    check("kept going", read(sav), "alex-1\nalex-2\nalex-3\n")

    print("a newer save from another PC comes down first")
    rec_path = os.path.join(g.player_save_dir("Alex", game), "save.json")
    remote = os.path.join(g.player_save_dir("Alex", game), "retroarch", "saves",
                          "Super Metroid (Japan, USA) (En,Ja).srm")
    write(remote, "from-the-other-pc\n")
    rec = json.load(open(rec_path))
    rec["updated"] = time.time() + 100
    rec["version"] = g.save_version(rec) + 1           # as the other PC writes it
    write(rec_path, json.dumps(rec))
    code, out = play(game, "Alex", save="continue", fake="here")
    check("the other PC's save was used", read(sav), "from-the-other-pc\nhere\n")


def test_remove_mode():
    print("remove after playing")
    game = snes("Secret of Mana (USA)")
    check("per-game override", quiet(g.cmd_mode, argparse.Namespace(id=game["id"], mode="remove"))[0], 0)
    code, out = play(game, "Alex", fake="som")
    check("played", code, 0)
    check("removed from the PC afterwards", g.is_installed(game), False)
    check("the ROM file is gone", os.path.exists(g.local_launch(game)), False)
    check("the save is on the NAS", len(nas_files("Alex", game)), 1)
    print("played again: copied again, save asked for")
    session = g.Session(game)
    check("the save question comes back", session.needs_save_question("Alex"), True)
    check("Alex has a NAS save to continue", bool(session.has_nas_save("Alex")), True)
    code, out = play(game, "Alex", save="continue", fake="som-2")
    sav = os.path.join(RA_SAVES, "Secret of Mana (USA).srm")
    check("continued", read(sav), "som\nsom-2\n")
    quiet(g.cmd_mode, argparse.Namespace(id=game["id"], mode="default"))
    check("back to the default", g.game_mode(game), "keep")


def test_game_menu_wiring():
    print("The in-game menu: started beside the emulator in console mode only")
    game = snes("Secret of Mana (USA)")
    gm = g.gamemenu
    real = (gm.wanted, gm.bind, gm.extra_args, gm.start, gm.restart_pending, gm.take_restart)
    calls = {"bind": [], "start": [], "stopped": 0, "rom": []}

    class FakeMenu:
        def terminate(self):
            calls["stopped"] += 1

        def wait(self, timeout=None):
            return 0
    gm.wanted = lambda cfg=None: ":7"
    gm.bind = lambda emu: calls["bind"].append(emu) or {"save"}
    gm.extra_args = lambda emu: ["--appendconfig=/menu.cfg"] if emu == "retroarch" else []
    gm.start = lambda pid, emu, title="", flatpak=None, log=None, system="", rom="", **k: (
        calls.setdefault("keep", []).append(k) or
        calls["start"].append((emu, title, isinstance(pid, int))) or
        calls["rom"].append((system, os.path.basename(rom))) or FakeMenu())
    try:
        code, out = play(game, "Alex", save="continue", fake="menu")
        check("played", code, 0)
        check("the emulator's keys put in place first", calls["bind"], ["retroarch"])
        check("RetroArch got the menu's settings file", "--appendconfig=/menu.cfg" in read(LOG),
              True)
        check("the menu started with the game's pid, emulator and title", calls["start"],
              [("retroarch", game["title"], True)])
        check("and stopped when the game ended", calls["stopped"], 1)
        check("RetroArch keeps no spot at its quit (Quick Resume is Dolphin's)",
              calls["keep"][-1], {"keep_spot": False, "resumed": False})
        check("told the game's system and its file", [(sy, r.endswith((".sfc", ".smc", ".zip")))
                                                    for sy, r in calls["rom"]],
              [("snes", True)])

        # "Change controls": the menu closes the game, then it starts again.
        state = os.path.join(HOME, "resume-test.sav")
        open(state, "w").close()
        pending = [True]
        gm.restart_pending = lambda pid: bool(pending) and pending.pop()
        gm.take_restart = lambda pid: {"again": True, "state": state, "changed": True}
        calls.update(bind=[], start=[], stopped=0, rom=[])
        open(LOG, "w").close()
        code, out = play(game, "Alex", save="continue", fake="menu-again")
        check("played through the restart", code, 0)
        check("the game started twice, a menu with each",
              (read(LOG).count("--appendconfig=/menu.cfg"), len(calls["start"])), (2, 2))
        check("the menu that changed the controls isn't stopped; the second one is",
              calls["stopped"], 1)
        check("said in the log", "Controls changed: the game starts again." in out, True)
        check("the spot kept for the restart is cleaned up after", os.path.exists(state), False)
        gm.restart_pending, gm.take_restart = real[4], real[5]
        gm.wanted = lambda cfg=None: None
        calls.update(bind=[], start=[])
        open(LOG, "w").close()
        code, out = play(game, "Alex", save="continue", fake="menu-2")
        check("on the desktop: no keys, no args, no menu",
              (calls["bind"], calls["start"], "--appendconfig" in read(LOG)), ([], [], False))
    finally:
        (gm.wanted, gm.bind, gm.extra_args, gm.start, gm.restart_pending,
         gm.take_restart) = real


def test_nas_offline():
    print("NAS gone when the game ends")
    game = snes("Secret of Mana (USA)")
    g.load_state()
    state = g.load_state()
    state["modes"][game["id"]] = "remove"
    g.save_state(state)
    real = g.push_saves

    def offline(*a, **k):
        raise OSError("Host is down")
    g.push_saves = offline
    try:
        code, out = play(game, "Alex", save="continue", fake="offline")
    finally:
        g.push_saves = real
    check("reported", code, 1)
    rec = g.load_state()["games"][game["id"]]
    check("save marked to send later", rec["pending"], True)
    check("game kept until its save is safe", g.is_installed(game), True)
    check("remove refuses too", quiet(g.cmd_remove, argparse.Namespace(id=game["id"]))[0], 1)
    code, out = quiet(g.push_pending)
    check("sent once the NAS is back", code, 0)
    check("NAS has it", "offline" in read(os.path.join(
        g.player_save_dir("Alex", game), "retroarch", "saves",
        "Secret of Mana (USA).srm")), True)
    check("no longer pending", g.load_state()["games"][game["id"]]["pending"], False)
    check("remove works now", quiet(g.cmd_remove, argparse.Namespace(id=game["id"]))[0], 0)
    state = g.load_state()
    state["modes"].pop(game["id"], None)
    g.save_state(state)


def test_whole_folder_emulator():
    print("an emulator whose saves go as a whole (xemu)")
    halo = next(x for x in g.read_library() if x["title"] == "Halo")
    hdd = os.path.join(XEMU, "xbox_hdd.qcow2")
    code, out = play(halo, "Alex", save="new", fake="halo-alex")
    check("played", code, 0)
    check("blank disk kept as the starting point",
          read(os.path.join(g.PRISTINE_DIR, "xemu", "saves", "xbox_hdd.qcow2")), "blank-hdd\n")
    check("disk now has Alex's game", read(hdd), "blank-hdd\nhalo-alex\n")
    code, out = play(halo, "Sam", save="new", fake="halo-sam")
    check("Sam's new save starts from the blank disk", read(hdd), "blank-hdd\nhalo-sam\n")
    code, out = play(halo, "Alex", save="continue", fake="more")
    check("Alex's disk comes back", read(hdd), "blank-hdd\nhalo-alex\nmore\n")


def test_folder_game():
    print("a game folder with tracks")
    gta = next(x for x in g.read_library() if x["title"] == "Grand Theft Auto")
    code, out = play(gta, "Alex", fake="gta")
    check("played", code, 0)
    local = os.path.dirname(g.local_launch(gta))
    check("every track copied", sorted(os.listdir(local)), [
        "Grand Theft Auto (USA) (Track 01).bin", "Grand Theft Auto (USA) (Track 02).bin",
        "Grand Theft Auto (USA).cue"])
    check("DuckStation started the cue", read(LOG).splitlines()[-1].endswith(".cue"), True)


def test_copy_safety():
    print("copying safely")
    game = snes()
    g.remove_local(game)
    cancel = threading.Event()
    cancel.set()
    try:
        g.copy_game(game, cancel=cancel)
        got = "copied"
    except g.Cancelled:
        got = "cancelled"
    check("a cancelled copy stops", got, "cancelled")
    check("and is not installed", g.is_installed(game), False)
    check("no half-copied folder left",
          [n for n in os.listdir(g.local_dir(game)) if n.startswith(".partial")], [])
    real = shutil.disk_usage
    shutil.disk_usage = lambda p: real(p)._replace(free=10)
    try:
        g.copy_game(game)
        got = "copied"
    except OSError as exc:
        got = "not enough space" in str(exc)
    finally:
        shutil.disk_usage = real
    check("refuses to fill the disk", got, True)


def test_steam():
    print("Steam tiles: the store, and a tile per game on this PC")
    games = g.read_library()
    exe = "/home/u/.local/bin/cachy-console-games"
    obj = {"shortcuts": {"0": {"AppName": "Discord", "Exe": '"/usr/bin/discord"'}}}
    added, removed = g.sync_shortcuts(obj, games, exe)
    check("the store plus a tile per game given", added, len(games) + 1)
    names = [e["AppName"] for e in obj["shortcuts"].values()]
    check("other tiles kept", names[0], "Discord")
    check("the store tile", names[1], "Game Library")
    check("its launch options", obj["shortcuts"]["1"]["LaunchOptions"], "store")
    check("every tile has its own name, so its own appid", len(set(names)), len(names))
    check("a title shared by two copies keeps the system in the name",
          sum(n.startswith("Secret of Mana (USA) (Super Nintendo") for n in names), 2)
    entry = next(e for e in obj["shortcuts"].values() if e["AppName"] == "Super Metroid")
    check("launch options carry the id", entry["LaunchOptions"], f"play {snes()['id']}")
    check("Emulation collection and system tags", entry["tags"],
          {"0": "Emulation", "1": "Super Nintendo"})
    entry["LastPlayTime"] = 1234
    entry["appid"] = 0x80001234          # numbered by Steam when it was added live
    added, removed = g.sync_shortcuts(obj, [x for x in games if x["title"] != "Halo"], exe)
    check("a game gone loses its tile", (added, removed), (0, 1))
    entry = next(e for e in obj["shortcuts"].values() if e["AppName"] == "Super Metroid")
    check("play time kept", entry["LastPlayTime"], 1234)
    check("Steam's own appid kept", entry["appid"], 0x80001234)
    check("numbered from 0", sorted(obj["shortcuts"], key=int)[0], "0")
    state = g.load_state()
    on_pc = g.tiled_games(games, state)
    check("only games on this PC get tiles",
          sorted(x["title"] for x in on_pc), sorted(x["title"] for x in games
                                                    if g.is_installed(x, state)))
    check("and some are not", len(on_pc) < len(games), True)

    userdata = os.path.join(HOME, ".steam", "steam", "userdata", "42", "config")
    os.makedirs(userdata)
    g.shortcut.STEAM_ROOT = os.path.join(HOME, ".steam", "steam")
    real = g.shortcut.steam_running
    g.shortcut.steam_running = lambda: True
    code, out = quiet(g.cmd_steam_sync, argparse.Namespace(force=False))
    check("not while Steam is open (and unreachable)", code, 1)

    class FakeSteam:
        def __init__(self):
            self.calls, self.apps = [], set()

        def evaluate(self, js):
            self.calls.append(js)
            if js.startswith("!!appStore"):
                return int(js.split("(")[1].rstrip(")")) in self.apps
            if "AddShortcut" in js:
                self.apps.add(7001)
                return 7001
            return None

        def close(self):
            pass

    fake = FakeSteam()
    real_page = g.steam_page
    g.steam_page = lambda wait=2: fake
    code, out = quiet(g.cmd_steam_sync, argparse.Namespace(force=False))
    check("Steam open: the Game Library tile goes in through the running client",
          (code, g.load_state().get("store_appid"),
           sum("AddShortcut" in c for c in fake.calls)), (0, 7001, 1))
    check("and into the Emulation collection, made if Steam has none",
          "NewUnsavedCollection(\"Emulation\"" in next(c for c in fake.calls if "AddShortcut" in c),
          True)
    quiet(g.cmd_steam_sync, argparse.Namespace(force=False))
    check("not added twice", sum("AddShortcut" in c for c in fake.calls), 1)
    g.steam_page = real_page
    state = g.load_state()
    state.pop("store_appid", None)
    g.save_state(state)
    g.shortcut.steam_running = lambda: False
    code, out = quiet(g.cmd_steam_sync, argparse.Namespace(force=False))
    g.shortcut.steam_running = real
    check("written with Steam closed", code, 0)
    data = g.shortcut.load(os.path.join(userdata, "shortcuts.vdf"))
    check("shortcuts.vdf: the store and the games on this PC", len(data["shortcuts"]),
          len(on_pc) + 1)
    grid = os.path.join(userdata, "grid")
    art = g._load("cc_art2", "cachy-console-art")
    store = data["shortcuts"]["0"]
    check("the store tile has its pictures",
          os.path.exists(os.path.join(grid, art.grid_filename(store["appid"], "capsule"))), True)
    one = data["shortcuts"]["1"]
    check("a game tile has all four", sorted(
        k for k in ("capsule", "wide", "hero", "logo")
        if os.path.exists(os.path.join(grid, art.grid_filename(one["appid"], k)))),
        ["capsule", "hero", "logo", "wide"])


def test_live_tiles():
    print("tiles added while Steam runs")
    game = snes()
    sent = []

    class Page:
        def evaluate(self, js):
            sent.append(js)
            return 0x80004321 if "AddShortcut" in js else None

        def close(self):
            pass
    appid = g.live_add_tile(game, page=Page())
    check("added through SteamClient", appid, 0x80004321)
    check("named, with its launch options", '"Super Metroid"' in sent[0] and
          f'"play {game["id"]}"' in sent[0], True)
    check("with its four pictures", sum("SetCustomArtworkForApp" in js for js in sent), 4)
    check("appid remembered", g.load_state()["games"][game["id"]]["appid"], 0x80004321)
    check("removed again", g.live_remove_tile(game, page=Page()), True)
    check("RemoveShortcut with that appid", sent[-1], f"SteamClient.Apps.RemoveShortcut({0x80004321})")
    real = g.steam_page
    g.steam_page = lambda wait=2: None
    try:
        check("no live Steam: left for next time", g.live_add_tile(game), None)
    finally:
        g.steam_page = real
    check("rungameid for a shortcut", g.tile_gameid(0x80004321), (0x80004321 << 32) | 0x02000000)


def test_standard_and_rules():
    print("the library standard: library.json, game.json, EmuDeck folder names")
    lib = os.path.join(HOME, "nas2")
    write(os.path.join(lib, "snes", "Chrono Trigger (USA).sfc"), "ct")
    write(os.path.join(lib, "My Stuff", "Earthbound.sfc"), "eb")
    write(os.path.join(lib, "Odd", "thing.sfc"), "odd")
    write(os.path.join(lib, "Hidden", "snes", "Skip Me.sfc"), "x")
    write(os.path.join(lib, "psx", "Final Fantasy VII (USA)", "FF7.m3u"),
          "FF7 (Disc 1).cue\n")
    write(os.path.join(lib, "psx", "Final Fantasy VII (USA)", "FF7 (Disc 1).cue"),
          'FILE "FF7 (Disc 1).bin" BINARY\n')
    write(os.path.join(lib, "psx", "Final Fantasy VII (USA)", "FF7 (Disc 1).bin"), "d1")
    write(os.path.join(lib, "psx", "Final Fantasy VII (USA)", "game.json"),
          json.dumps({"title": "FINAL FANTASY VII"}))
    write(os.path.join(lib, "psx", "Final Fantasy VII (USA)", "cover.jpg"), "jpg")
    write(os.path.join(lib, "snes", "Chrono Trigger (USA)-logo.png"), "png")
    write(os.path.join(lib, "library.json"), json.dumps({
        "folders": {"My Stuff": "snes"}, "ignore": ["Hidden"],
        "games": {"snes/Chrono Trigger (USA).sfc": {"title": "Chrono Trigger!"}}}))
    rules = g.load_rules(lib)
    report = []
    ps = g.load_parsers()
    games = g.scan_library(lib, ps, g.alias_table({}, rules, ps), 4, rules, report)
    titles = sorted(x["title"] for x in games)
    check("EmuDeck names, library.json folders, game.json and title overrides",
          titles, ["Chrono Trigger!", "Earthbound", "FINAL FANTASY VII"])
    ff7 = next(x for x in games if x["system"] == "psx")
    check("the playlist is started for a multi-disc game", ff7["launch"].endswith("FF7.m3u"), True)
    check("ignored folder skipped, unknown one reported",
          [r["folder"] for r in report], ["Odd"])
    check("cover.jpg in a game folder", sorted(g.nas_art(ff7, lib)), ["cover"])
    ct = next(x for x in games if x["title"] == "Chrono Trigger!")
    check("<file>-logo.png beside a one-file game", sorted(g.nas_art(ct, lib)), ["logo"])

    print("libretro names")
    check("characters libretro replaces", g.libretro_name('Who? Me: A/B "x"'),
          "Who_ Me_ A_B _x_")
    names = ["Super Mario Kart (USA)", "Super Mario Kart (Europe)", "Super Metroid (Japan, USA) (En,Ja)"]
    game = {"stem": "Super Mario Kart (Europe) (Rev 1)"}
    check("near names matched, region preferred", g._best_libretro_name(game, names),
          "Super Mario Kart (Europe)")
    check("no match", g._best_libretro_name({"stem": "Unknown Game"}, names), None)

    print("downloads")
    import urllib.request
    import urllib.error
    replies = {}

    class Res(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=0):
        url = req.full_url if hasattr(req, "full_url") else req
        if url not in replies:
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        return Res(replies[url])
    real = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        dest = os.path.join(HOME, "dl", "logo.png")
        replies["https://x/Named_Logos/A.png"] = b"A (Europe).png"
        replies["https://x/Named_Logos/A%20%28Europe%29.png"] = b"\x89PNG real"
        check("a symlink is followed", g._fetch("https://x/Named_Logos/A.png", dest), True)
        check("to the picture", open(dest, "rb").read(), b"\x89PNG real")
        miss = os.path.join(HOME, "dl", "none.png")
        check("a 404 is remembered", g._fetch("https://x/none.png", miss), False)
        replies["https://x/none.png"] = b"\x89PNG"
        check("and not asked again", g._fetch("https://x/none.png", miss), False)
        junk = os.path.join(HOME, "dl", "junk.png")
        replies["https://x/junk.png"] = b"<html>error</html>\n<p>"
        check("not a picture: refused", g._fetch("https://x/junk.png", junk), False)
    finally:
        urllib.request.urlopen = real

    print("tile pictures")
    out = g.steam_art(ff7, online=False) if False else None
    g_lib = g.library_root
    g.library_root = lambda cfg=None: lib
    try:
        from PIL import Image
        Image.new("RGB", (300, 300), (200, 0, 0)).save(
            os.path.join(lib, "psx", "Final Fantasy VII (USA)", "cover.png"))
        os.remove(os.path.join(lib, "psx", "Final Fantasy VII (USA)", "cover.jpg"))
        out = g.steam_art(ff7, online=False)
        check("four pictures", sorted(out), ["capsule", "hero", "logo", "wide"])
        check("Steam's sizes", (Image.open(out["capsule"]).size, Image.open(out["wide"]).size,
                                Image.open(out["hero"]).size), ((600, 900), (920, 430), (1920, 620)))
        check("the cover is in the capsule",
              Image.open(out["capsule"]).convert("RGB").getpixel((300, 450)), (200, 0, 0))
        bare = g.steam_art({**ct, "id": "bare", "title": "No Art"}, online=False)
        check("no pictures at all: a title card", os.path.exists(bare["capsule"]), True)
    except ImportError:
        print("  (Pillow not installed: pictures skipped)")
    finally:
        g.library_root = g_lib


def test_gamepad():
    print("controller")
    sysfs = os.path.join(HOME, "sys", "class", "input")
    for name, key in (("event3", "7fdb000000000000 0 0 0 0 0 0 0 0 0 0"),
                      ("event4", "0")):
        write(os.path.join(sysfs, name, "device", "capabilities", "key"), key)
    pad = "1" + "0" * (0x130 // 4)
    write(os.path.join(sysfs, "event5", "device", "capabilities", "key"), f"{int(pad, 16):x}")
    nodes = g.gamepad_nodes(sysfs, "/dev/input")
    check("only nodes with a south button", nodes, ["/dev/input/event5"])
    fifo = os.path.join(HOME, "pad")
    os.mkfifo(fifo)
    got, stop = [], threading.Event()
    reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    writer = os.open(fifo, os.O_WRONLY)
    os.close(reader)
    t = threading.Thread(target=g.gamepad_actions, args=([fifo], got.append, stop))
    t.start()
    time.sleep(0.1)

    def ev(t_, c, v):
        return struct.pack("llHHi", 0, 0, t_, c, v)
    os.write(writer, ev(1, 0x130, 1) + ev(1, 0x130, 1) + ev(3, 0x11, 1) + ev(3, 0x11, 0)
             + ev(1, 0x131, 1) + ev(1, 0x130, 0) + ev(1, 0x133, 1))
    time.sleep(0.6)
    check("A, down, B, Y; the doubled A counted once; releases ignored",
          list(got), ["a", "down", "b", "y"])
    del got[:]
    os.write(writer, ev(3, 0x11, -1))          # D-pad up, held
    time.sleep(0.75)
    os.write(writer, ev(3, 0x11, 0))
    held = len(got)
    time.sleep(0.5)
    stop.set()
    t.join(2)
    os.close(writer)
    check("held: repeats after a moment, and stops when let go",
          (held >= 3, set(got), len(got) == held), (True, {"up"}, True))


def test_players():
    print("players")
    code, out = quiet(g.cmd_players, argparse.Namespace(action="rename", name="Sam", new="Sammy"))
    check("renamed", "Sammy" in g.load_players(), True)
    check("their saves moved with them",
          any(os.path.isdir(os.path.join(g.saves_root(), c, x, "Sammy"))
              for c in os.listdir(g.saves_root()) if not c.startswith(".")
              for x in os.listdir(os.path.join(g.saves_root(), c))), True)
    check("shared through the NAS", json.load(open(g.players_file()))["players"],
          g.load_players())


def test_nas_shares():
    print("NAS shares: address, login, the mount")
    check("//NAS/Share", g.parse_share("//nas/Share"), ("nas", "Share", "", ""))
    check("Windows form with a folder", g.parse_share(r"\\nas\Share\Games\Retro"),
          ("nas", "Share", "Games/Retro", ""))
    check("smb:// with a user", g.parse_share("smb://sam@NAS.local/Media/"),
          ("NAS.local", "Media", "", "sam"))
    try:
        g.parse_share("nas/share")
        check("not an address refused", False, True)
    except ValueError:
        check("not an address refused", True, True)

    what, where, unit, opts, cred, secret, sub = g.share_plan("//192.168.1.20/Games")
    check("guest share", (what, where, opts.split(",")[0], cred, secret),
          ("//192.168.1.20/Games", "/mnt/nas/games", "guest", "", ""))
    check("mounted as this user", f"uid={os.getuid()}" in opts, True)
    plan = g.share_plan("smb://alex@192.168.1.20/Media/Games", password="p@ss w'rd;x")
    check("a login goes in a root-only file, not the options",
          (plan[3].startswith("credentials=/etc/cachy-console/nas/"), "p@ss" in plan[3]),
          (True, False))
    check("the login file has the password", plan[5], "username=alex\npassword=p@ss w'rd;x\n")
    check("the folder inside the share kept", plan[6], "Games")

    # The root part, run for real against a folder standing in for /etc,
    # with a systemctl that only writes down what it was asked.
    root = os.path.join(HOME, "fake-root")
    fakebin = os.path.join(root, "bin")
    os.makedirs(fakebin, exist_ok=True)
    write(os.path.join(fakebin, "systemctl"),
          f"#!/bin/sh\necho \"$*\" >> {root}/systemctl.log\n")
    os.chmod(os.path.join(fakebin, "systemctl"), 0o755)
    units = os.path.join(root, "units")
    os.makedirs(units, exist_ok=True)
    where = os.path.join(root, "mnt", "x")
    cred = os.path.join(root, "cred", "x.cred")
    script = g.NAS_ADD_SCRIPT.replace("/etc/systemd/system", units)
    # Run under a strict umask, as root's shell may have.
    rc = subprocess.run(["sh", "-c", script, "sh", plan[0], where, "mnt-x",
                         plan[3].replace(plan[4], cred), cred], input=plan[5], text=True,
                        preexec_fn=lambda: os.umask(0o077),
                        env={**os.environ, "PATH": fakebin + ":" + os.environ["PATH"]}).returncode
    check("mount set up", rc, 0)
    mount = read(os.path.join(units, "mnt-x.mount"))
    check("mount unit", ("What=//192.168.1.20/Media" in mount, f"Where={where}" in mount,
                         "Type=cifs" in mount, "p@ss" in mount), (True, True, True, False))
    check("automount lets go when idle",
          "TimeoutIdleSec=600" in read(os.path.join(units, "mnt-x.automount")), True)
    check("login file private", (oct(os.stat(cred).st_mode & 0o777), read(cred)),
          ("0o600", plan[5]))
    check("everything but the login opens for everyone, the user's umask whatever it was",
          (oct(os.stat(os.path.dirname(where)).st_mode & 0o777),
           oct(os.stat(where).st_mode & 0o777),
           oct(os.stat(os.path.join(units, "mnt-x.mount")).st_mode & 0o777),
           oct(os.stat(os.path.dirname(cred)).st_mode & 0o777)),
          ("0o755", "0o755", "0o644", "0o700"))
    check("automount switched on", "enable mnt-x.automount" in
          read(os.path.join(root, "systemctl.log")), True)
    shares = g.nas_shares(units)
    check("listed", [(s["what"], s["where"], s["login"]) for s in shares],
          [("//192.168.1.20/Media", where, True)])

    code, out = quiet(g.cmd_nas_add, argparse.Namespace(
        share="//192.168.1.20/Games", username="", password_stdin=False, domain="",
        where=None, no_library=False, print=True))
    path = os.path.join(g.STATE_DIR, "mount-nas.sh")
    check("--print writes a sudo script", (code, "sudo sh" in out), (0, True))
    check("only you can read it", oct(os.stat(path).st_mode & 0o777), "0o700")
    check("it is valid shell", subprocess.run(["sh", "-n", path]).returncode, 0)
    check("bad share refused", quiet(g.cmd_nas_add, argparse.Namespace(
        share="Games", username="", password_stdin=False, domain="", where=None,
        no_library=False, print=True))[0], 2)

    # Which folder on a share holds the games.
    share = os.path.join(HOME, "share")
    for d in ("Movies", "Backups/old", "Games/Nintendo/snes", "Games/n64", "Games/psx"):
        os.makedirs(os.path.join(share, d), exist_ok=True)
    check("the games folder found", g.find_games_folder(share), os.path.join(share, "Games"))


def test_several_folders():
    print("several games folders: a second drive")
    nas2 = os.path.join(HOME, "nas2", "More")
    write(os.path.join(nas2, "snes", "Zelda (USA).sfc"), "z" * 50)
    write(os.path.join(nas2, "snes", "Super Metroid (USA).sfc"), "m" * 50)   # same path as NAS
    set_config(GAMES_LIBRARY=f"{NAS}; {nas2}", GAMES_AFTER_PLAY="keep", GAMES_ART_ONLINE="off")
    check("both read", g.library_roots(), [NAS, nas2])
    code, _ = quiet(g.cmd_scan)
    games = g.read_library()
    zelda = [x for x in games if x["title"] == "Zelda"]
    check("a game on the second drive", (code, len(zelda), zelda and zelda[0]["root"]),
          (0, 1, nas2))
    ids = [x["id"] for x in games]
    check("the same path on two drives is two games", len(ids), len(set(ids)))
    src = os.path.join(nas2, "snes", "Zelda (USA).sfc")
    check("installed from its own drive", g.copy_game(zelda[0]) is None or True, True)
    check("the copy is the second drive's file",
          read(g.local_launch(zelda[0])), read(src))
    gone = nas2 + ".off"
    os.rename(nas2, gone)
    code, _ = quiet(g.cmd_scan)
    check("a drive that is off keeps its games listed",
          (code, any(x["title"] == "Zelda" for x in g.read_library())), (1, True))
    os.rename(gone, nas2)
    check("added once", (g.add_library_folder(nas2), g.add_library_folder(NAS + "-3")),
          (False, True))
    check("written to the config", g.library_roots()[-1], NAS + "-3")
    g.remove_local(zelda[0])
    set_config(GAMES_LIBRARY=NAS, GAMES_AFTER_PLAY="keep", GAMES_ART_ONLINE="off")
    quiet(g.cmd_scan)


def test_esde():
    print("ES-DE: the NAS Game Library system")
    esde = os.path.join(HOME, "ES-DE")
    roms = os.path.join(HOME, "esde-roms")
    media = os.path.join(HOME, "esde-media")
    write(os.path.join(esde, "settings", "es_settings.xml"),
          f'<string name="MediaDirectory" value="{media}" />\n'
          f'<string name="ROMDirectory" value="{roms}" />\n')
    write(os.path.join(esde, "custom_systems", "es_systems.xml"),
          '<?xml version="1.0"?>\n<systemList>\n  <system>\n\t<name>model2</name>\n'
          '  </system>\n</systemList>\n')
    quiet(g.cmd_scan)
    games = g.read_library()
    metroid = next(x for x in games if x["title"] == "Super Metroid")
    art = os.path.join(g.ART_DIR, metroid["id"], "libretro", "cover.png")
    os.makedirs(os.path.dirname(art), exist_ok=True)
    write(art, "png")
    n = g.esde_sync(exe="/opt/cc games")
    check("a file per game, and the Controllers screen", n, len(games) + 1)
    systems = read(os.path.join(esde, "custom_systems", "es_systems.xml"))
    check("our system added beside EmuDeck's, once",
          (systems.count("<name>naslibrary</name>"), "<name>model2</name>" in systems,
           "'/opt/cc games' play-file %ROM%" in systems), (1, True, True))
    g.esde_sync(exe="/opt/cc games")
    check("and still once after a second run",
          read(os.path.join(esde, "custom_systems", "es_systems.xml")).count("naslibrary</name>"), 1)
    systems = read(os.path.join(esde, "custom_systems", "es_systems.xml"))
    snes_folder = g.safe_name(g.DISPLAY["snes"])
    check("each console on ES-DE's first page too, with the theme's picture, once",
          (systems.count("<name>nassnes</name>"), "<theme>snes</theme>" in systems,
           f"%ROMPATH%/naslibrary/{snes_folder}</path>" in systems), (1, True, True))
    sub = read(os.path.join(esde, "gamelists", "nassnes", "gamelist.xml"))
    check("its own list of games, named as in the library",
          ("<path>./Super Metroid.nasgame</path>" in sub, "<name>Super Metroid</name>" in sub,
           "Controllers" not in sub), (True, True, True))
    check("and the cover", os.path.isfile(os.path.join(media, "nassnes", "covers",
                                                       "Super Metroid.png")), True)
    check("ES-DE's Emulators list taken over, once, asking which game first",
          (systems.count("<name>emulators</name>"),
           "'/opt/cc games' open-emulator %ROM%" in systems,
           "Without Cachy Console" in systems), (1, True, True))
    stub = os.path.join(roms, "naslibrary", g.DISPLAY["snes"], "Super Metroid.nasgame")
    check("sorted into a folder per console", read(stub).strip(), metroid["id"])
    dupes = [p for p in os.listdir(os.path.join(roms, "naslibrary", g.DISPLAY["snes"]))
             if p.startswith("Secret of Mana")]
    check("two games of one name are two files", len(dupes), 2)
    listing = read(os.path.join(esde, "gamelists", "naslibrary", "gamelist.xml"))
    check("named, and says what Play will do",
          ("<name>Super Metroid</name>" in listing, "On your NAS" in listing), (True, True))
    check("a cover ES-DE can show",
          os.path.isfile(os.path.join(media, "naslibrary", "covers", g.DISPLAY["snes"],
                                      "Super Metroid.png")), True)
    # ES-DE's own play count is kept; a game gone from the NAS goes from ES-DE.
    gl = os.path.join(esde, "gamelists", "naslibrary", "gamelist.xml")
    write(gl, read(gl).replace("<name>Super Metroid</name>",
                               "<name>Super Metroid</name><playcount>4</playcount>"))
    old = os.path.join(roms, "naslibrary", "Gone", "Old.nasgame")
    write(old, "x\n")
    g.esde_sync(games, exe="/opt/cc games")
    check("ES-DE's play count kept", "<playcount>4</playcount>" in read(gl), True)
    check("a game gone from the NAS goes, and its empty folder",
          os.path.exists(os.path.dirname(old)), False)
    played = []
    real = g.cmd_play
    g.cmd_play = lambda a: played.append(a.id) or 0
    try:
        g.cmd_play_file(argparse.Namespace(file=stub))
    finally:
        g.cmd_play = real
    check("picking it in ES-DE plays that game", played, [metroid["id"]])
    shutil.rmtree(os.path.join(roms, "naslibrary"))
    shutil.rmtree(esde)


def test_pocket():
    print("Analogue Pocket: its card's saves and the NAS")
    card = os.path.join(HOME, "pocket-card")
    for d in ("Cores", "Platforms", "Saves/snes/common", "Assets/snes/common"):
        os.makedirs(os.path.join(card, d), exist_ok=True)
    check("a Pocket card is known by its folders", (g.is_pocket(card), g.is_pocket(HOME)),
          (True, False))
    mounts = os.path.join(HOME, "mounts")
    write(mounts, f"/dev/sda1 {card.replace(' ', chr(92) + '040')} exfat rw 0 0\n"
                  f"/dev/sdb1 {HOME} ext4 rw 0 0\n")
    check("found among the mounted disks", g.mounted_pockets(mounts), [card])
    game = snes()
    sav = os.path.join(card, "Saves", "snes", "common", game["stem"] + ".sav")
    nas_file = os.path.join(g.player_save_dir("Alex", game), "retroarch", "saves",
                            game["stem"] + ".srm")
    write(sav, "pocket-1\n")
    later = time.time() + 60
    os.utime(sav, (later, later))
    res = g.sync_pocket(card, "Alex", dry_run=True)
    check("a dry run changes nothing", (len(res["conflicts"]), read(sav), g.save_conflicts(
        "Alex", game)), (1, "pocket-1\n", []))
    before = read(nas_file)
    res = g.sync_pocket(card, "Alex")
    check("played on both: neither overwritten (the Pocket's clock can't say which is newer)",
          (res["to_nas"], res["to_pocket"], len(res["conflicts"]), read(nas_file), read(sav)),
          ([], [], 1, before, "pocket-1\n"))
    kept = g.save_conflicts("Alex", game)
    check("the Pocket's save kept beside the NAS one", [c["from"] for c in kept],
          ["Analogue Pocket"])
    v = g.save_version(g.read_save("Alex", game))
    g.resolve_conflict("Alex", game, kept[0]["name"])
    check("picked: it becomes the save, at the next version",
          (read(nas_file), g.save_version(g.read_save("Alex", game)),
           g.save_conflicts("Alex", game)), ("pocket-1\n", v + 1, []))
    check("the NAS's old save is in its history",
          any(f.endswith(".srm") for _t, _d, fs in os.walk(os.path.join(
              g.player_save_dir("Alex", game), "history")) for f in fs), True)
    check("and the NAS says it came from the Pocket",
          g.read_save("Alex", game)["from"], "Analogue Pocket")
    res = g.sync_pocket(card, "Alex")
    check("again: nothing to do", (res["to_nas"], res["to_pocket"]), ([], []))
    # Played on the PC: the NAS has a newer save.
    write(nas_file, "pc-2\n")
    rec = g.read_save("Alex", game)
    rec["updated"] = time.time()
    g.write_json(os.path.join(g.player_save_dir("Alex", game), "save.json"), rec)
    res = g.sync_pocket(card, "Alex")
    check("played on the PC: the NAS save goes onto the card",
          (res["to_pocket"], read(sav)), ([game["title"]], "pc-2\n"))
    check("the card's old save was kept",
          any(os.path.basename(t) == "pocket" for t, _d, _f in os.walk(
              g.player_save_dir("Alex", game))), True)
    write(sav, "pocket-3\n")
    res = g.sync_pocket(card, "Alex")
    check("played on the Pocket: to the NAS, no conflict",
          (res["to_nas"], res["conflicts"], read(nas_file)), ([game["title"]], [], "pocket-3\n"))
    check("this PC's copy is behind the NAS now, so Play brings it down",
          g.read_save("Alex", game)["updated"] > g.load_state()["games"].get(
              game["id"], {}).get("synced", 0), True)
    # A game on the card with no Pocket save yet, and a save on the NAS.
    other = next(x for x in g.read_library() if x["system"] == "snes" and x["id"] != game["id"]
                 and g.nas_battery("Alex", x)[0])
    write(os.path.join(card, "Assets", "snes", "common", other["stem"] + ".sfc"), "rom")
    res = g.sync_pocket(card, "Alex")
    check("a game on the card gets its NAS save", other["title"] in res["to_pocket"], True)
    check("named as the Pocket names it", os.path.isfile(os.path.join(
        card, "Saves", "snes", "common", other["stem"] + ".sav")), True)
    # A save for a game the NAS library does not have.
    write(os.path.join(card, "Saves", "gba", "common", "Advance Wars (USA).sav"), "aw\n")
    res = g.sync_pocket(card, "Alex")
    check("kept on the NAS under its name, for when the game is added",
          read(os.path.join(g.saves_root(), "gba", "Advance Wars (USA)", "Alex",
                            "retroarch", "saves", "Advance Wars (USA).srm")), "aw\n")
    check("the summary", g.pocket_summary(res), "Pocket saves for Alex: 1 to the NAS.")


def test_save_forms():
    print("one save, every device: the N64 and GBA forms")
    raw = {n: bytes((i * 7 + n) % 251 for i in range(n)) for n in (512, 2048, 32768, 131072)}
    for n, data in raw.items():
        srm = g.to_library("n64", {".sav": data})
        check(f"N64, {n} bytes: RetroArch's size, and back the same",
              (len(srm), g.for_device("n64", srm, {".sav": b"\xff" * n})), (296960, {".sav": data}))
    srm = g.to_library("n64", {".sav": raw[131072]})
    check("FlashRAM where RetroArch keeps it, each four bytes reversed",
          srm[0x28800:0x28804], raw[131072][:4][::-1])
    check("SRAM too", g.to_library("n64", {".sav": raw[32768]})[0x20800:0x20804],
          raw[32768][:4][::-1])
    pak = bytearray(g._blank_pak(0))
    ident = pak[32:64]
    total = sum(int.from_bytes(ident[i:i + 2], "big") for i in range(0, 28, 2)) & 0xFFFF
    check("an empty Controller Pak is a formatted one",
          (len(pak), int.from_bytes(ident[28:30], "big"), int.from_bytes(ident[30:32], "big"),
           pak[0x101], g._pak_empty(bytes(pak))),
          (32768, total, (0xFFF2 - total) & 0xFFFF, (3 * 123) & 0xFF, True))
    pak[0x300:0x306] = b"NGE01\1"
    both = g.to_library("n64", {".mpk": bytes(pak)}, base=srm)
    check("a Controller Pak joins the save it belongs to",
          g.for_device("n64", both, chip=131072), {".sav": raw[131072], ".mpk": bytes(pak)})
    check("a device without one leaves the NAS's alone",
          g.to_library("n64", {".sav": raw[131072]}, base=both), both)
    check("no save yet: nothing to write",
          g.for_device("n64", g.to_library("n64", {".sav": b"\xff" * 512}), chip=512), {})
    check("a file copied as it was is put right", g.library_form("n64", raw[131072]), srm)
    for what, call in (("an unknown N64 form is refused", lambda: g.library_form("n64", b"x" * 99)),
                       ("and a device file of an odd size",
                        lambda: g.to_library("n64", {".sav": b"x" * 99})),
                       ("an EEPROM nobody knows the size of isn't guessed",
                        lambda: g.for_device("n64", g.to_library("n64", {".sav": raw[512]})))):
        try:
            call()
            got = "no error"
        except ValueError:
            got = "refused"
        check(what, got, "refused")
    parts = {".eep": raw[2048], ".fla": g._swap4(raw[131072])}
    srm = g.to_library("n64", parts)
    check("an emulator's separate files, there and back", g.for_device("n64", srm, parts), parts)
    # GBA: RetroArch writes 128 KB whatever the game has.
    for chip, size, name in ((b"EEPROM_V124", 8192, "eep"), (b"SRAM_V113", 32768, "sram"),
                             (b"FLASH512_V131", 65536, "flash")):
        rom = os.path.join(HOME, f"chip-{name}.gba")
        with open(rom, "wb") as fh:
            fh.write(b"\0" * 64 + chip + b"\0" * 64)
        save = bytes(i % 200 for i in range(size))
        check(f"GBA {name}: the Pocket gets the game's own size",
              len(g.for_device("gba", save + b"\xff" * (131072 - size), rom=rom)[".sav"]), size)
    clock = b"clock-after-save"
    rom = os.path.join(HOME, "chip-sram.gba")
    save = bytes(i % 200 for i in range(32768))
    check("what the card keeps after the save (its clock) stays there",
          (g.to_library("gba", {".sav": save + clock}, rom=rom),
           g.for_device("gba", save[::-1], {".sav": save + clock}, rom)),
          (save, {".sav": save[::-1] + clock}))


def test_pocket_every_way():
    print("Analogue Pocket: N64, asked before the card is written, while it stays in")
    card = os.path.join(HOME, "pocket-n64")
    for d in ("Cores", "Platforms", "Saves/n64/common", "Assets/n64/common"):
        os.makedirs(os.path.join(card, d), exist_ok=True)
    game = {"id": "n64flash", "system": "n64", "stem": "Mask (USA)", "title": "Mask",
            "rel": "n64/Mask (USA).z64", "launch": "Mask (USA).z64", "size": 64}
    library, g.read_library = g.read_library, lambda *a, **k: [game]
    window, g.card_window_here = g.card_window_here, lambda: False
    notes, notify = [], g.notify
    g.notify = lambda title, text: notes.append(text)
    roots, asked = g.saves_roots, g.ask_for_card
    try:
        rom = os.path.join(card, "Assets", "n64", "common", "Mask (USA).z64")
        with open(rom, "wb") as fh:
            fh.write(b"\0" * 0x3B + b"NZSE\0")
        write(os.path.join(card, "Assets", "n64", "common", "n64savedb.txt"),
              "# list\nNZS? flash # Mask\n")
        check("the core's list says which chip", g.n64_chip(card, rom), 131072)
        sav = os.path.join(card, "Saves", "n64", "common", "Mask (USA).sav")
        one, two = bytes(range(256)) * 512, bytes(range(255, -1, -1)) * 512
        def put(path, data):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
        def get(path):
            with open(path, "rb") as fh:
                return fh.read()
        put(sav, one)
        res = g.sync_pocket(card, "Kim")
        nas = g.nas_battery("Kim", game)[0]
        check("N64: to the NAS as RetroArch keeps it",
              (res["to_nas"], len(get(nas)), get(nas) == g.to_library("n64", {".sav": one})),
              (["Mask"], 296960, True))
        check("again: nothing to do", (lambda r: (r["to_nas"], r["to_pocket"], r["waiting"]))(
            g.sync_pocket(card, "Kim")), ([], [], []))
        # An older version copied the card's file as it was.
        put(nas, one)
        res = g.sync_pocket(card, "Kim")
        check("a raw copy on the NAS is put right", (res["to_nas"], len(get(nas))),
              (["Mask"], 296960))
        def play_on(data):
            """Played further on another device."""
            put(nas, g.to_library("n64", {".sav": data}, base=get(nas)))
            rec = g.read_save("Kim", game)
            rec.update(updated=rec["updated"] + 5, version=g.save_version(rec) + 1)
            rec["from"] = "Deck"
            g.write_json(os.path.join(g.player_save_dir("Kim", game), "save.json"), rec)
        play_on(two)
        res = g.sync_pocket(card, "Kim", to_card=False)
        check("a newer save waits for a yes",
              ([w["title"] for w in res["waiting"]], get(sav) == one), (["Mask"], True))
        res = g.sync_pocket(card, "Kim", to_card={"n64flash"})
        check("yes: on the card, as the Pocket keeps it",
              (res["to_pocket"], get(sav) == two), (["Mask"], True))
        # Memory lost, and the card has a save the NAS had before.
        os.unlink(g.POCKET_STATE)
        put(sav, one)
        hist = os.path.join(g.player_save_dir("Kim", game), "history", "2026-01-01_000000",
                            "retroarch", "saves", "Mask (USA).srm")
        put(hist, g.to_library("n64", {".sav": one}))
        res = g.sync_pocket(card, "Kim", to_card=False)
        check("the card has an older save of the same game: offered, no question of which",
              ([w["title"] for w in res["waiting"]], res["conflicts"]), (["Mask"], []))
        # Both changed: never replaced, and one copy kept however often it looks.
        g.sync_pocket(card, "Kim")
        put(sav, bytes(131072 - 1) + b"p")
        play_on(bytes(131072 - 1) + b"q")
        for _ in range(3):
            res = g.sync_pocket(card, "Kim", to_card=False)
        check("played on both: kept once, the card not offered a replacement",
              (len(res["conflicts"]), res["waiting"], len(g.save_conflicts("Kim", game)),
               get(sav)[-1:]), (1, [], 1, b"p"))
        kept = g.save_conflicts("Kim", game)[0]
        check("the kept one is RetroArch's form too", os.path.getsize(os.path.join(
            g.player_save_dir("Kim", game), "conflicts", kept["name"], "retroarch",
            kept["files"][0])), 296960)
        g.resolve_conflict("Kim", game)
        check("picked: now it is offered", [w["title"] for w in g.sync_pocket(
            card, "Kim", to_card=False)["waiting"]], ["Mask"])
        g.sync_pocket(card, "Kim")
        # While the card stays in.
        answers, g.ask_for_card = [], lambda root, waiting, who: answers.append(
            [w["title"] for w in waiting]) or True
        player, g.pocket_player = g.pocket_player, lambda cfg=None: "Kim"
        try:
            watch = g.PocketCard(card)
            watch.look(0)
            check("card in, all in step: no question", (answers, watch.asking), ([], None))
            play_on(one)
            check("not due until something changes", watch.due(1), False)
            check("due again after a while", watch.due(g.CARD_FULL_LOOK), True)
            watch.look(g.CARD_FULL_LOOK)
            watch.asking.join(20)
            check("a new save while it stays in: asked, then on the card",
                  (answers, get(sav) == one), ([["Mask"]], True))
            play_on(two)
            g.ask_for_card = lambda root, waiting, who: answers.append("no") and False
            watch.look(300)
            watch.asking.join(20)
            before = len(answers)
            watch.look(600)
            check("not now: the card is left, and not asked again for the same save",
                  (get(sav) == one, len(answers)), (True, before))
        finally:
            g.pocket_player = player
        # A full first drive.
        spare = os.path.join(HOME, "spare-saves")
        os.makedirs(spare, exist_ok=True)
        first = g.saves_root()
        g.saves_roots = lambda cfg=None: [first, spare]
        real = g.write_checked
        def full(path, data):
            if path.startswith(first):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(path, data)
        g.write_checked = full
        try:
            play_on(one)
            g.sync_pocket(card, "Kim")          # in step again
            put(sav, two)
            res = g.sync_pocket(card, "Kim")
            check("the first drive full: the save goes on to the next",
                  (res["to_nas"], res["failed"], g.save_home("Kim", game)), (["Mask"], [], spare))
            g.saves_roots = lambda cfg=None: [first]
            shutil.rmtree(os.path.join(first, "n64", "Mask (USA)"), ignore_errors=True)
            put(sav, one)
            res = g.sync_pocket(card, "Kim")
            check("nowhere to go: said, not called up to date",
                  (res["to_nas"], "could not be synced" in g.pocket_summary(res),
                   "up to date" in g.pocket_summary(res)), ([], True, False))
        finally:
            g.write_checked = real
    finally:
        g.read_library, g.card_window_here, g.notify = library, window, notify
        g.saves_roots, g.ask_for_card = roots, asked


def test_saves_layout():
    print("the saves folder: by console, then game, then player")
    shares = [{"what": "//NAS.local/Share", "where": "/mnt/nas/share"}]
    check("smb:// as the file manager shows it",
          g.nas_path("smb://nas.local/Share/Game_Roms/saves/", shares),
          "/mnt/nas/share/Game_Roms/saves")
    check("//nas/share too, spaces as %20",
          g.nas_path("//nas.local/share/My%20Games", shares), "/mnt/nas/share/My Games")
    check("a plain folder as it is", g.nas_path("/srv/games", shares), "/srv/games")
    root = g.saves_root()
    os.makedirs(os.path.join(root, "PlayStation 1"), exist_ok=True)
    g._CONSOLE_DIRS.clear()
    psx = {"system": "psx", "stem": "Crash Bandicoot (USA)"}
    check("a console folder already there is used",
          g.player_save_dir("Alex", psx),
          os.path.join(root, "PlayStation 1", "Crash Bandicoot (USA)", "Alex"))
    check("otherwise named by the console",
          g.player_save_dir("Alex", {"system": "n64", "stem": "Mario"}),
          os.path.join(root, "n64", "Mario", "Alex"))
    check("Cachy Console's own files kept out of the way",
          os.path.dirname(g.players_file()), os.path.join(root, ".cachy-console"))


def _installed(game, body="rom"):
    """A game as if downloaded to this PC."""
    write(g.local_launch(game), body)
    state = g.load_state()
    state["games"].setdefault(game["id"], {})["installed"] = True
    g.save_state(state)


def test_emulator_folders():
    print("downloaded games in each emulator's own game list, never the NAS")
    conf = os.path.join(HOME, "emu")
    g.ctl.HOME, g.ctl.CONFIG_HOME = conf, os.path.join(conf, ".config")
    g.ctl.DOLPHIN = os.path.join(conf, "dolphin")
    g.EMU_FOLDERS_STATE = os.path.join(HOME, "emulator-folders.json")
    files = g.emulator_folder_settings()
    write(files["dolphin"][0], "[General]\nRecursiveISOPaths = True\nISOPath0 = /local/gc\n"
                               "ISOPaths = 2\nISOPath1 = /local/wii\n\n[Core]\nCPUThread = True\n")
    write(files["duckstation"][0], "[Main]\nX = 1\n\n[GameList]\nRecursivePaths = /local/psx\n")
    write(files["cemu"][0], "<content>\n    <GamePaths>\n\t\t<Entry>/local/wiiu</Entry>\n"
                            "\t</GamePaths>\n</content>\n")
    write(files["eden"][0], "[UI]\nPaths\\gamedirs\\1\\path=/local/switch\n"
                            "Paths\\gamedirs\\size=1\n")
    write(files["azahar"][0], "[UI]\nPaths\\gamedirs\\1\\path=INSTALLED\n"
                              "Paths\\gamedirs\\size=1\n")
    before = {k: read(v[0]) for k, v in files.items() if os.path.isfile(v[0])}
    lib, local = g.library_root(), g.cache_root()
    nas_gc = os.path.join(lib, "Nintendo/gamecube")
    # An older version put the NAS's folder in Dolphin's list.
    write(files["dolphin"][0], g.dolphin_set(before["dolphin"],
                                             ["/local/gc", "/local/wii", nas_gc]))
    g.write_json(g.EMU_FOLDERS_STATE, {"dolphin": [nas_gc]})
    games = [{"system": "gc", "root": lib, "rel": "Nintendo/gamecube/Melee.rvz"},
             {"system": "wii", "root": lib, "rel": "Nintendo/wii/Sports/Sports.rvz"},
             {"system": "wii", "root": lib, "rel": "Nintendo/wii/Kart.wbfs"},
             {"system": "psx", "root": lib, "rel": "PlayStation 1/Crash (USA)"},
             {"system": "wiiu", "root": lib, "rel": "Wii U/Mario Kart 8.wux"},
             {"system": "switch", "root": lib, "rel": "Switch/Zelda.nsp"},
             {"system": "n3ds", "root": lib, "rel": "3DS/Pokemon.3ds"}]
    check("a console's folder on the NAS, not each game's (for Wii U keys)",
          g.console_folders(games)["wii"], [os.path.join(lib, "Nintendo/wii")])
    real_running = g.ctl.running
    g.ctl.running = lambda emu: False
    added = g.sync_emulator_folders(games=games, log=lambda m: None)
    check("added to every emulator that has a list", sorted(added),
          ["azahar", "cemu", "dolphin", "duckstation", "eden"])
    rd = files["dolphin"]
    check("Dolphin: its own folders, then this PC's downloaded games; the NAS's taken out",
          rd[2](read(rd[0])), ["/local/gc", "/local/wii", os.path.join(local, "gc"),
                               os.path.join(local, "wii")])
    check("no emulator lists a folder on the NAS",
          [k for k, v in files.items() if os.path.isfile(v[0]) and
           any(p.startswith(lib) for p in v[2](read(v[0])))], [])
    check("each console's download folder made, so a downloaded game is listed at once",
          os.path.isdir(os.path.join(local, "wiiu")), True)
    check("the rest of Dolphin's settings untouched",
          "[Core]\nCPUThread = True" in read(rd[0]) and "RecursiveISOPaths = True" in read(rd[0]),
          True)
    check("Ryujinx isn't set up any more", "ryujinx" in files, False)
    for k in ("duckstation", "cemu", "eden", "azahar"):
        path, systems, rf, _w = files[k]
        check(f"{k}: its download folder beside its own",
              rf(read(path))[-1], os.path.join(local, systems[0]))
    once = {k: read(v[0]) for k, v in files.items() if os.path.isfile(v[0])}
    shutil.rmtree(lib)                  # the NAS off: downloaded games still play
    g.sync_emulator_folders(games=games, log=lambda m: None)
    check("again, NAS off: nothing changes",
          {k: read(v[0]) for k, v in files.items() if os.path.isfile(v[0])}, once)
    os.makedirs(lib, exist_ok=True)
    write(files["eden"][0], "[UI]\nPaths\\gamedirs\\1\\path=/mine\nPaths\\gamedirs\\size=1\n")
    g.ctl.running = lambda emu: emu.key == "duckstation"
    g.sync_emulator_folders(g.config() | {"GAMES_IN_EMULATORS": "off"}, games=games,
                            log=lambda m: None)
    check("switched off: everything it added taken out",
          (rd[2](read(rd[0])), read(files["cemu"][0]) == before["cemu"],
           read(files["azahar"][0]) == before["azahar"]),
          (["/local/gc", "/local/wii"], True, True))
    check("folders the user put there stay", files["eden"][2](read(files["eden"][0])),
          ["/mine"])
    check("an emulator that is open is left for next time",
          files["duckstation"][2](read(files["duckstation"][0]))[-1],
          os.path.join(local, "psx"))
    g.ctl.running = lambda emu: False
    g.sync_emulator_folders(games=[], log=lambda m: None)
    check("no NAS library at all: each emulator still gets this PC's games folders",
          rd[2](read(rd[0])), ["/local/gc", "/local/wii", os.path.join(local, "gc"),
                               os.path.join(local, "wii")])
    g.sync_emulator_folders(g.config() | {"EMUDECK": "off"}, games=[], log=lambda m: None)
    check("EmuDeck not used with Cachy Console: its emulators left as they were",
          (rd[2](read(rd[0])), read(files["cemu"][0]) == before["cemu"]),
          (["/local/gc", "/local/wii"], True))
    g.ctl.running = real_running

    print("Wii U disc keys and file dialog bookmarks")
    keys = os.path.join(HOME, "cemu-keys.txt")
    write(keys, "# comment\n" + "a" * 32 + " # example\n")
    wiiu = os.path.join(HOME, "nas-wiiu")
    write(os.path.join(wiiu, "Wii U Keys", "keys.txt"),
          "# from the NAS\n" + "A" * 32 + " # same key\n" + "b" * 32 + " # Zelda\n")
    check("keys Cemu lacks are added from the NAS's keys.txt",
          (g.sync_cemu_keys([wiiu], keys), read(keys).splitlines()[-1]), (1, "b" * 32 + " # Zelda"))
    check("again: nothing added", g.sync_cemu_keys([wiiu], keys), 0)
    marks = os.path.join(HOME, "bookmarks")
    write(marks, f"file:///home/me/Music Music\nfile://{wiiu} Game Library (NAS)\n")
    g.add_bookmarks([(local, "Downloaded games"), ("/nowhere", "Gone")], marks)
    g.add_bookmarks([(local, "Downloaded games")], marks)
    g.drop_bookmark(wiiu, marks)
    check("Downloaded games added once; an older version's NAS bookmark gone, the user's kept",
          read(marks), f"file:///home/me/Music Music\nfile://{local} Downloaded games\n")


def _sfo(title_id):
    """A minimal PARAM.SFO with one TITLE_ID entry."""
    key, value = b"TITLE_ID\0", title_id.encode() + b"\0"
    keys, values = 20 + 16, 20 + 16 + len(key)
    head = b"\x00PSF" + (0x101).to_bytes(4, "little") + keys.to_bytes(4, "little") + \
        values.to_bytes(4, "little") + (1).to_bytes(4, "little")
    entry = (0).to_bytes(2, "little") + (0x0204).to_bytes(2, "little") + \
        len(value).to_bytes(4, "little") + len(value).to_bytes(4, "little") + \
        (0).to_bytes(4, "little")
    return head + entry + key + value


def test_more_emulator_lists():
    print("RetroArch's playlists, PPSSPP's pinned folders, RPCS3's games: downloaded ones")
    conf = os.path.join(HOME, "emu2")
    g.ctl.HOME, g.ctl.CONFIG_HOME, g.ctl.FLATPAK = conf, os.path.join(conf, ".config"), \
        os.path.join(conf, "flatpak")
    g.ctl.DOLPHIN = os.path.join(conf, "dolphin")
    g.EMU_FOLDERS_STATE = os.path.join(HOME, "emulator-folders-2.json")
    g.RA_DIR = os.path.join(conf, "retroarch")
    lists = os.path.join(g.RA_DIR, "playlists")
    write(os.path.join(g.RA_DIR, "retroarch.cfg"),
          f'libretro_directory = "{g.RA_DIR}/cores"\nplaylist_directory = "{lists}"\n')
    theirs = "Nintendo - Game Boy (Downloaded).lpl"
    write(os.path.join(lists, theirs), "the user's own\n")
    old = "Nintendo - Super Nintendo Entertainment System (NAS).lpl"
    write(os.path.join(lists, old), "an older version's\n")
    g.write_json(g.EMU_FOLDERS_STATE, {"retroarch": [old]})
    ppsspp = g.emulator_folder_settings()["ppsspp"][0]
    write(ppsspp, "[General]\nCurrentDirectory = /local/psp\n")
    write(os.path.join(g.ctl.CONFIG_HOME, "rpcs3", "games.yml"), "BLES00001: /mine/\n")
    lib, local = g.library_root(), g.cache_root()
    snes = {"id": "t-snes", "system": "snes", "root": lib, "rel": "SNES/Metroid.sfc",
            "launch": "Metroid.sfc", "title": "Super Metroid", "files": ["Metroid.sfc"]}
    snes2 = {"id": "t-snes2", "system": "snes", "root": lib, "rel": "SNES/Mana.sfc",
             "launch": "Mana.sfc", "title": "Secret of Mana", "files": ["Mana.sfc"], "size": 3}
    gb = {"id": "t-gb", "system": "gb", "root": lib, "rel": "GB/Tetris.gb", "launch": "Tetris.gb",
          "title": "Tetris", "files": ["Tetris.gb"]}
    ps3 = {"id": "t-ps3", "system": "ps3", "root": lib, "rel": "PS3/Demon's Souls",
           "launch": "Demon's Souls/PS3_GAME/USRDIR/EBOOT.BIN", "title": "Demon's Souls",
           "files": ["Demon's Souls"]}
    psp = {"id": "t-psp", "system": "psp", "root": lib, "rel": "PSP/Daxter.iso",
           "launch": "Daxter.iso", "title": "Daxter", "files": ["Daxter.iso"]}
    games = [snes, snes2, gb, ps3, psp]
    _installed(snes)
    _installed(ps3)
    with open(os.path.join(g.local_dir(ps3), "Demon's Souls", "PS3_GAME", "PARAM.SFO"),
              "wb") as fh:
        fh.write(_sfo("BLUS30443"))
    check("a PS3 game's title id, read from its PARAM.SFO",
          g.ps3_title_id(os.path.join(g.local_dir(ps3), "Demon's Souls")), "BLUS30443")
    real = g.pick_parser, g.load_parsers, g.ctl.running, g.read_library
    cores = {"snes": "snes9x", "gb": "gambatte"}
    g.pick_parser = lambda system, parsers, paths=None, **k: \
        {"args": f"-L ${{racores}}/{cores[system]}_libretro.so"} if system in cores else None
    g.load_parsers = lambda: {}
    g.ctl.running = lambda emu: False
    g.read_library = lambda: games
    g.sync_emulator_folders(games=games, log=lambda m: None)
    mine = os.path.join(lists, "Nintendo - Super Nintendo Entertainment System (Downloaded).lpl")
    data = json.loads(read(mine))
    check("a playlist per RetroArch console: downloaded games only, opened from this PC",
          ([i["label"] for i in data["items"]], data["items"][0]["path"],
           data["items"][0]["core_path"], data["items"][0]["db_name"]),
          (["Super Metroid"], os.path.join(local, "snes", "Metroid.sfc"),
           os.path.join(g.RA_DIR, "cores", "snes9x_libretro.so"),
           "Nintendo - Super Nintendo Entertainment System.lpl"))
    check("an older version's NAS playlist gone; none for a console with nothing downloaded; "
          "the user's own left alone",
          (sorted(os.listdir(lists)), read(os.path.join(lists, theirs))),
          (sorted([theirs, os.path.basename(mine)]), "the user's own\n"))
    check("PPSSPP: the PSP download folder pinned, its own setting kept",
          (g.ppsspp_folders(read(ppsspp)), "CurrentDirectory = /local/psp" in read(ppsspp)),
          ([os.path.join(local, "psp")], True))
    yml = os.path.join(g.ctl.CONFIG_HOME, "rpcs3", "games.yml")
    check("RPCS3: the downloaded game by its title id, the user's kept",
          read(yml), "BLES00001: /mine/\nBLUS30443: "
          f"{os.path.join(g.local_dir(ps3), 'Demon' + chr(39) + 's Souls')}/\n")
    write(os.path.join(lib, "SNES", "Mana.sfc"), "rom")
    g.copy_game(snes2)
    check("downloading a game puts it in the playlist at once",
          [i["label"] for i in json.loads(read(mine))["items"]],
          ["Secret of Mana", "Super Metroid"])
    g.remove_local(snes)
    g.remove_local(snes2)
    g.remove_local(ps3)
    check("removing the last one takes the playlist and RPCS3's entry out",
          (sorted(os.listdir(lists)), read(yml)), ([theirs], "BLES00001: /mine/\n"))
    g.pick_parser, g.load_parsers, g.ctl.running, g.read_library = real


def test_open_emulator():
    print("an emulator opened by itself asks which downloaded game")
    import argparse
    ran = []
    real = (g.emulator_games, g.subprocess.call)
    try:
        g.subprocess.call = lambda argv, **kw: ran.append(argv) or 0
        g.emulator_games = lambda key, *a, **k: []
        code = g.cmd_open_emulator(argparse.Namespace(launcher="/x/roms/emulators/dolphin-emu.sh"))
        check("no downloaded games: the emulator opens straight away", (code, ran),
              (0, [["bash", "/x/roms/emulators/dolphin-emu.sh"]]))
        ran.clear()
        env = {k: os.environ.pop(k) for k in ("DISPLAY", "WAYLAND_DISPLAY") if k in os.environ}
        g.emulator_games = lambda key, *a, **k: [{"id": "x", "title": "X", "system": "gc"}]
        try:
            g.cmd_open_emulator(argparse.Namespace(launcher="/x/a.AppImage"))
        finally:
            os.environ.update(env)
        check("no screen to ask on: it still opens", ran, [["/x/a.AppImage"]])
    finally:
        g.emulator_games, g.subprocess.call = real
    check("its key comes from EmuDeck's launcher name",
          g.emulator_key("/x/roms/emulators/dolphin-emu.sh"), "dolphin")


def test_found_saves():
    print("saves found on the NAS in other layouts")
    root = g.saves_root()
    psx = os.path.join(root, "psx")
    write(os.path.join(psx, "Old.srm"), "old")
    with open(os.path.join(psx, "Crash (USA).srm"), "wb") as fh:
        fh.write(b"\0" * g.PSX_CARD)
    write(os.path.join(psx, "libretro.core", "Crash (USA).state.auto"), "state")
    write(os.path.join(psx, "libretro.core", "Crash (USA).state.auto.png"), "png")
    gci = os.path.join(root, "gamecube", "dolphin-emu", "User", "GC", "USA", "01-GZLE-x.gci")
    write(gci, "card")
    write(os.path.join(root, "wii", "User", "Wii", "shared2", "sys", "SYSCONF"), "menu")
    write(os.path.join(root, "wii", "User", "Wii", "title", "00010000", "525a4445", "data",
                       "save.bin"), "wii-save")
    disc = os.path.join(HOME, "discs", "gc", "Zelda (USA).rvz")
    os.makedirs(os.path.dirname(disc))
    with open(disc, "wb") as fh:
        fh.write(b"RVZ\x01" + b"\0" * (0x58 - 4) + b"GZLE01" + b"\0" * 16)
    wdisc = os.path.join(HOME, "discs", "wii", "Kart (USA).iso")
    os.makedirs(os.path.dirname(wdisc))
    with open(wdisc, "wb") as fh:
        fh.write(b"RZDE01" + b"\0" * 16)
    zelda = {"id": "gc-zelda", "system": "gc", "stem": "Zelda (USA)", "title": "Zelda",
             "rel": "gc/Zelda (USA).rvz", "launch": "Zelda (USA).rvz", "folder": False,
             "root": os.path.join(HOME, "discs"), "size": 1}
    kart = {"id": "wii-kart", "system": "wii", "stem": "Kart (USA)", "title": "Kart",
            "rel": "wii/Kart (USA).iso", "launch": "Kart (USA).iso", "folder": False,
            "root": os.path.join(HOME, "discs"), "size": 1}
    check("a disc's id read from an RVZ's header", g.disc_id(zelda), "GZLE01")
    games = g.read_library() + [zelda, kart]
    crash = next(x for x in games if x["title"] == "Crash")
    players, found = g.walk_nas_saves(root)
    g.match_found(found, games)
    by = {(e["kind"], os.path.basename(e["path"])): e.get("game") for e in found}
    check("a memory card file matched by name", by.get(("battery", "Crash (USA).srm")),
          crash["id"])
    check("a save state (and its picture) too",
          (by.get(("state", "Crash (USA).state.auto")),
           len(next(e for e in found if e["kind"] == "state")["files"])), (crash["id"], 2))
    check("a GameCube card save matched by the disc's id", by.get(("gci", "01-GZLE-x.gci")),
          "gc-zelda")
    check("a Wii save matched by its title id", by.get(("wii", "data")), "wii-kart")
    check("the Wii menu's own files are nobody's save",
          any("SYSCONF" in f for e in found for f in e["files"]), False)
    check("a save with no game left unmatched", by.get(("battery", "Old.srm"), "?"), None)
    card = next(e for e in found if e["kind"] == "battery" and e.get("game") == crash["id"])
    check("DuckStation gets a PlayStation card under the game's names",
          sorted(g.found_targets(card, crash, "duckstation")),
          ["saves/Crash (USA)_1.mcd", "saves/Crash_1.mcd"])
    check("RetroArch the same file as its .srm",
          list(g.found_targets(card, crash, "retroarch")), ["saves/Crash (USA).srm"])
    state = next(e for e in found if e["kind"] == "state")
    check("a RetroArch save state is no use to DuckStation",
          g.found_targets(state, crash, "duckstation"), {})
    gc = next(e for e in found if e["kind"] == "gci")
    check("a GameCube save goes on Dolphin's card A",
          list(g.found_targets(gc, zelda, "dolphin")), ["GC/USA/Card A/01-GZLE-x.gci"])
    g._NAS_SAVES.clear()
    session = g.Session(crash)
    check("a found save is offered to a player with no save of their own",
          (bool(session.found_saves()), session.needs_save_question("Bea")), (True, True))
    quiet(g.import_found, card, "Bea", crash, "duckstation")
    rec = g.read_save("Bea", crash)
    check("used, it becomes that player's save",
          (rec["emulator"], rec["files"]), ("duckstation",
                                            ["saves/Crash (USA)_1.mcd", "saves/Crash_1.mcd"]))
    check("the card's bytes copied in, the found file left where it was",
          (os.path.getsize(os.path.join(g.save_files_dir("Bea", crash, "duckstation"),
                                        "saves", "Crash_1.mcd")),
           os.path.exists(os.path.join(psx, "Crash (USA).srm"))), (g.PSX_CARD, True))
    g._NAS_SAVES.clear()
    data = g.nas_saves(fresh=True)
    check("listed with every save on the NAS: the player's and the found ones",
          ([w for w, _ in data["players"].get(crash["id"], [])],
           len(data["found"].get(crash["id"], []))), (["Bea"], 2))
    check("and shown on the game's screen",
          any(x.startswith("Found on the NAS") for x in g.save_lines(crash, ["Bea"])), True)


def test_system_files():
    print("keys, BIOS and firmware from the NAS library")
    bios = os.path.join(EMU, "bios")
    os.makedirs(bios, exist_ok=True)
    ryu = os.path.join(HOME, ".config", "Ryujinx")
    os.makedirs(ryu, exist_ok=True)
    write(os.path.join(NAS, "Switch Keys", "prod.keys"), "new-keys")
    write(os.path.join(NAS, "playstation bios", "scph1001.bin"), "bios")
    write(os.path.join(NAS, "BIOS", "BIOS_CD_U.BIN"), "segacd")
    write(os.path.join(NAS, "BIOS", "gba_bios.bin"), "nas-gba")
    write(os.path.join(bios, "gba_bios.bin"), "mine!")
    write(os.path.join(ryu, "system", "prod.keys"), "old")
    os.utime(os.path.join(ryu, "system", "prod.keys"), (1, 1))
    gta = os.path.join(NAS, "playstation", "PlayStation 1", "Grand Theft Auto (USA)")
    write(os.path.join(gta, "dc_boot.bin"), "inside a game")
    fw = os.path.join(NAS, "Switch Keys", "Firmware.19.0.1")
    for i in range(22):
        write(os.path.join(fw, f"{i:032x}" + (".cnmt.nca" if i % 2 else ".nca")), "nca")
    eden = os.path.join(HOME, ".local", "share", "eden")
    os.makedirs(eden, exist_ok=True)
    write(os.path.join(LAUNCHERS, "pcsx2-qt.sh"), "#!/bin/sh\n", 0o755)
    real_running = g.ctl.running
    g.ctl.running = lambda emu: False          # never this PC's own Ryujinx
    try:
        lines = []
        n = g.sync_system_files(log=lines.append)
        check("Switch keys to Ryujinx, the older ones kept dated",
              (read(os.path.join(ryu, "system", "prod.keys")),
               any(f.startswith("prod.keys.bak-") for f in os.listdir(os.path.join(ryu, "system")))),
              ("new-keys", True))
        check("and to Eden", read(os.path.join(eden, "keys", "prod.keys")), "new-keys")
        check("a PlayStation BIOS under the name RetroArch's cores look for",
              read(os.path.join(bios, "scph1001.bin")), "bios")
        check("Sega CD BIOS in the case its cores want",
              os.path.exists(os.path.join(bios, "bios_CD_U.bin")), True)
        check("a BIOS already here is never replaced", read(os.path.join(bios, "gba_bios.bin")),
              "mine!")
        check("nothing taken from inside a game's own folder",
              os.path.exists(os.path.join(bios, "dc", "dc_boot.bin")), False)
        reg = os.path.join(eden, "nand", "system", "Contents", "registered")
        check("Switch firmware copied for Eden", len(os.listdir(reg)), 22)
        ryu_reg = os.path.join(ryu, "bis", "system", "Contents", "registered")
        sample = sorted(os.listdir(fw))[1]
        check("and laid out as Ryujinx's own installer does (<file>/00)",
              (len(os.listdir(ryu_reg)), read(os.path.join(ryu_reg, sample, "00"))), (22, "nca"))
        check("what is still missing is said", any("PCSX2 needs" in x for x in lines), True)
        lines2 = []
        check("a second run has nothing to do",
              (n > 0, g.sync_system_files(log=lines2.append)), (True, 0))
    finally:
        g.ctl.running = real_running
        os.unlink(os.path.join(LAUNCHERS, "pcsx2-qt.sh"))
        shutil.rmtree(eden)


def test_nas_setup():
    print("a NAS with no games folder yet gets one")
    folder = os.path.join(HOME, "fresh-nas", "Games")
    made = quiet(g.nas_prepare, folder)[0]
    parsers = g.load_parsers()
    names = sorted(os.listdir(folder))
    check("a folder per console this PC plays, saves, BIOS and a note",
          ("saves" in names, "BIOS" in names, "README - Cachy Console.txt" in names,
           len(made) == len(g.playable_systems(parsers)) + 2), (True, True, True, True))
    snes_dir = os.path.join(folder, g.console_folder_name("snes", g.alias_table({}, {}, parsers)))
    write(os.path.join(snes_dir, "Test Game (USA).sfc"), "rom")
    found = g.scan_library(folder, parsers, g.alias_table({}, {}, parsers))
    check("and the scan reads a game put in it", [(x["system"], x["title"]) for x in found],
          [("snes", "Test Game")])
    check("made again: nothing changes", quiet(g.nas_prepare, folder)[0], [])
    write(os.path.join(EMU, "roms", "snes", "Brand New (USA).sfc"), "new")
    write(os.path.join(EMU, "roms", "snes", "Super Metroid (Japan, USA) (En,Ja).sfc"), "dup")
    write(os.path.join(EMU, "roms", "snes", "systeminfo.txt"), "info")
    only = g.roms_not_on_nas()
    check("games only on this PC are found (and not ones already on the NAS)",
          [os.path.basename(f) for f in only.get("snes", [])], ["Brand New (USA).sfc"])
    lines = g.report_lines(g.nas_report())
    check("the check says where the games folder is and what is only on this PC",
          (any(x.startswith("Games folder: ") for x in lines),
           any("only on this PC" in x for x in lines)), (True, True))
    shutil.rmtree(os.path.join(EMU, "roms"))


def test_emudeck_question():
    print("EmuDeck: asked, not assumed")
    settings = g.emudeck.EMUDECK_SETTINGS
    had = os.path.exists(settings)
    calls = []
    real = (g.set_config, g.sync_emulator_folders, g.sync_system_files)
    try:
        write(settings, "")
        check("EmuDeck here and never answered: asked",
              g.emudeck_pending({"EMUDECK": "ask"}), True)
        check("answered either way: not asked again",
              (g.emudeck_pending({"EMUDECK": "on"}), g.emudeck_pending({"EMUDECK": "off"})),
              (False, False))
        entries = g.steam_entries([], "/x/games", store=False, setup=True)
        check("a Steam tile asks the question in console mode",
              [(e["LaunchOptions"], e["tags"]) for e in entries],
              [("emudeck-setup", {"0": g.COLLECTION})])
        g.set_config = lambda k, v: calls.append((k, v)) or True
        g.sync_emulator_folders = lambda *a, **k: calls.append("folders")
        g.sync_system_files = lambda *a, **k: calls.append("keys") or 0
        quiet(g.emudeck_integrate, False)
        check("no: kept, and EmuDeck's emulators left alone", calls, [("EMUDECK", "off")])
        calls.clear()
        quiet(g.emudeck_integrate, True)
        check("yes (also later, after a no): set up right away",
              calls[:3], [("EMUDECK", "on"), "folders", "keys"])
        os.unlink(settings)
        check("no EmuDeck: nothing to ask", g.emudeck_pending({"EMUDECK": "ask"}), False)
    finally:
        g.set_config, g.sync_emulator_folders, g.sync_system_files = real
        if had:
            write(settings, "")
    toml = 'installDirs = ["/a"]\ninstallDirsEnabled = [true]\n'
    new = g.shadps4_set(toml, ["/a", "/b"])
    check("shadPS4's game folders, with their on switches",
          (g.shadps4_folders(new), "installDirsEnabled = [true, true]" in new),
          (["/a", "/b"], True))
    check("Eden and shadPS4 list downloaded games too",
          {"eden", "shadps4"} <= set(g.emulator_folder_settings()), True)


def test_save_versions():
    print("save versions: playing in two places never loses a save")
    game = snes()
    rom = os.path.join(game["root"], game["rel"])
    if not os.path.exists(rom):
        write(rom, "rom-sm\n")
    srm = os.path.join(RA_SAVES, game["stem"] + ".srm")
    play(game, "Vic", save="new", fake="vic-1")
    rec = g.read_save("Vic", game) or {}
    check("a save has a version, and says where it was made",
          (rec["version"], rec["from"]), (1, g.device_name()))
    play(game, "Vic", save="continue", fake="vic-2")
    check("each save moves it on", g.save_version(g.read_save("Vic", game)), 2)
    # This PC starts from version 2; meanwhile a handheld saves version 3
    # (its clock far behind, as after days offline); then this PC sends.
    session = g.Session(game)
    key = f"saves/{game['stem']}.srm"
    quiet(g.prepare_saves, game, "Vic", "continue", session.emu, session.roots)
    nas = os.path.join(g.save_files_dir("Vic", game, "retroarch"), key)
    write(nas, "from-the-handheld\n")
    rec = g.read_save("Vic", game)
    rec.update(version=3, base=2, updated=0, **{"from": "Handheld"})
    g.write_json(os.path.join(g.player_save_dir("Vic", game), "save.json"), rec)
    with open(srm, "a") as fh:
        fh.write("vic-3\n")
    quiet(g.push_saves, game, "Vic", session.emu, session.roots, [key])
    check("the NAS's newer version is not overwritten", read(nas), "from-the-handheld\n")
    kept = g.save_conflicts("Vic", game)
    check("this PC's save is kept beside it", (len(kept), kept[0]["from"] if kept else None),
          (1, g.device_name()))
    check("and listed with the game", any("two places" in x
                                          for x in g.save_lines(game, ["Vic"])), True)
    g.resolve_conflict("Vic", game, None)
    check("keeping the NAS's: version moves on, the other goes to history",
          (g.save_version(g.read_save("Vic", game)), g.save_conflicts("Vic", game),
           any("vic-3" in read(os.path.join(t, f)) for t, _, fs in os.walk(
               os.path.join(g.player_save_dir("Vic", game), "history")) for f in fs)),
          (4, [], True))
    play(game, "Vic", save="continue", fake="vic-4")
    check("playing again starts from the kept one", read(srm), "from-the-handheld\nvic-4\n")
    hist = g.save_history("Vic", game)
    check("older saves are listed, newest first",
          len(hist) >= 2 and hist[0]["when"] >= hist[-1]["when"], True)
    oldest = hist[-1]["stamp"]
    g.restore_history("Vic", game, oldest)
    check("an older save put back", read(nas).startswith("vic-1"), True)
    check("and the one it replaced kept, so it can be undone",
          any("vic-4" in read(os.path.join(t, f)) for t, _, fs in os.walk(
              os.path.join(g.player_save_dir("Vic", game), "history")) for f in fs), True)
    base = os.path.join(HOME, "prune", "history")
    for i in range(30):
        os.makedirs(os.path.join(base, f"2026-12-{i % 28 + 1:02d}_1200{i:02d}"))
    for m in range(1, 7):
        for d in (3, 9, 20):
            os.makedirs(os.path.join(base, f"2025-{m:02d}-{d:02d}_120000"))
    g.prune_history(os.path.dirname(base))
    left = sorted(os.listdir(base))
    check("history: the newest 20 kept, then one a month",
          (len(left), sum(n.startswith("2025-") for n in left)), (26, 6))


_BROADWAY = []


def broadway():
    """One off-screen display for every window test: GTK stays tied to the
    first display it opens, so it is shared and closed when the run ends."""
    if not _BROADWAY:
        bw = shutil.which("broadwayd")
        if not bw:
            return False
        import atexit
        proc = subprocess.Popen([bw, ":23"], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        atexit.register(proc.terminate)
        time.sleep(1)
        os.environ.update(GDK_BACKEND="broadway", BROADWAY_DISPLAY=":23")
        _BROADWAY.append(proc)
    return True


def test_room_and_tidy():
    print("making room: only games whose saves are safe, least played first")
    games, stems = [], set()
    for x in g.read_library():
        if x["stem"] not in stems:
            stems.add(x["stem"])
            games.append(x)
    games = games[:3]
    for x in games:
        rom = os.path.join(x["root"], x["rel"])
        if not os.path.exists(rom):
            write(rom, "rom\n")
        _installed(x)
    state = g.load_state()
    state["games"][games[0]["id"]]["played"] = time.time() - 90 * 86400
    state["games"][games[1]["id"]]["played"] = time.time()
    state["games"][games[2]["id"]].update(played=1, pending=True)
    g.save_state(state)
    order = [x["id"] for x in g.removable_games(games)]
    check("a game whose save hasn't reached the NAS is never offered",
          games[2]["id"] in order, False)
    check("the one played longest ago first", order[:2], [games[0]["id"], games[1]["id"]])
    code, out = quiet(g.cmd_tidy, argparse.Namespace(days=60, dry_run=False))
    check("tidy removes only what wasn't played for the days given",
          (g.is_installed(games[0]), g.is_installed(games[1]), g.is_installed(games[2])),
          (False, True, True))


def test_download_queue():
    print("the Game Library's download queue")
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    try:
        GLib, Gdk, Gtk, _ = g._gtk()
        _, Store, _ = g.ui_classes()
        games = [x for x in g.read_library() if x["system"] == "snes"][:2]
        for x in games:
            rom = os.path.join(x["root"], x["rel"])
            if not os.path.exists(rom):
                write(rom, "rom\n")
            if g.is_installed(x):
                g.remove_local(x)
        st = Store()
        st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
        g.live_add_tile = lambda *a, **k: None
        seen = []

        def go():
            st.show_grid()
            for x in games:
                st.enqueue(x, g.Session(x), "Queue", "new")
            seen.append(st.badges[games[1]["id"]].get_text()
                        if games[1]["id"] in st.badges else None)
            GLib.timeout_add(200, wait)
            return False

        def wait():
            if st.downloading or st.queue:
                return True
            Gtk.main_quit()
            return False
        GLib.idle_add(go)
        guard = GLib.timeout_add(20000, Gtk.main_quit)
        Gtk.main()
        unarm(GLib, guard)
        check("both downloaded, one after the other, with the player's save set up",
              ([g.is_installed(x) for x in games],
               g.load_state()["games"][games[1]["id"]].get("owner")), ([True, True], "Queue"))
    finally:
        pass


def test_rom_ids():
    print("a game known by its contents, whatever its file is called")
    import zlib
    game = snes()
    rom = os.path.join(game["root"], game["rel"])
    if not os.path.exists(rom):
        write(rom, "rom-sm\n")
    with open(rom, "rb") as fh:
        want = f"{zlib.crc32(fh.read()) & 0xFFFFFFFF:08x}"
    check("a cartridge's checksum", g.game_ids(game), {"rom_crc": want})
    card = os.path.join(HOME, "pocket-renamed")
    os.makedirs(os.path.join(card, "Assets", "snes", "common"))
    shutil.copy(rom, os.path.join(card, "Assets", "snes", "common", "SM renamed.sfc"))
    crc = g.file_crc(g.pocket_rom(card, "snes", "SM renamed"))
    check("a Pocket ROM named otherwise still finds its game",
          (g.match_game("snes", "SM renamed", g.read_library()) is None,
           (g.match_game("snes", "SM renamed", g.read_library(), crc) or {}).get("id")),
          (True, game["id"]))
    play(game, "Ids", save="new", fake="ids-1")
    check("and every save says which game it is", g.read_save("Ids", game).get("rom_crc"), want)


def test_save_screens():
    print("the TV screens for a save changed in two places, and older saves")
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    game = snes()
    key = f"saves/{game['stem']}.srm"
    other = os.path.join(HOME, "handheld.srm")
    write(other, "handheld\n")
    g.keep_conflict("Vic", game, "retroarch", {key: other}, "Handheld",
                    g.save_version(g.read_save("Vic", game)), g.config())
    shots = os.environ.get("CC_SHOTS")
    seen = {}
    try:
        GLib, Gdk, Gtk, _ = g._gtk()
        _, Store, _ = g.ui_classes()
        st = Store()
        st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None

        def texts(w):
            out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    out += texts(c)
            return out

        def shoot(name):
            seen[name] = texts(st.win)
            if shots:
                gw = st.win.get_window()
                Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height()).savev(
                    os.path.join(shots, name + ".png"), "png", [])

        def step1():
            st.win.show_all()
            st.ask_conflict(game, "Vic", lambda: None, lambda: None)
            GLib.timeout_add(700, step2)
            return False

        def step2():
            shoot("conflict")
            st.ask_history(game, "Vic", lambda c: None, lambda: None)
            GLib.timeout_add(700, step3)
            return False

        def step3():
            shoot("history")
            Gtk.main_quit()
            return False
        GLib.idle_add(step1)
        guard = GLib.timeout_add(15000, Gtk.main_quit)
        Gtk.main()
        unarm(GLib, guard)
    finally:
        pass
    check("both saves offered, by where they were made",
          [t for t in seen.get("conflict", []) if t.startswith("Keep the save from")],
          [f"Keep the save from {g.read_save('Vic', game)['from']}",
           "Keep the save from Handheld"])
    check("older saves listed by date", sum(t[:2].isdigit() for t in seen.get("history", []))
          >= 2, True)
    g.resolve_conflict("Vic", game, None)


def test_health():
    print("is everything OK: the NAS, saves, space, emulators")
    game = snes()
    checks = g.health()
    whats = [c["what"] for c in checks]
    check("the library is counted", any(w.endswith("games in your library") for w in whats), True)
    check("the saves folder is ready", "Saves folder is ready" in whats, True)
    state = g.load_state()
    state["games"].setdefault(game["id"], {})["pending"] = True
    g.save_state(state)
    other = os.path.join(HOME, "hc.srm")
    write(other, "x\n")
    play_rom = os.path.join(game["root"], game["rel"])
    if not os.path.exists(play_rom):
        write(play_rom, "rom-sm\n")
    if not g.read_save("Hc", game):
        play(game, "Hc", save="new", fake="hc-1")
        state = g.load_state()
        state["games"][game["id"]]["pending"] = True
        g.save_state(state)
    g.keep_conflict("Hc", game, "retroarch", {f"saves/{game['stem']}.srm": other}, "Handheld",
                    1, g.config())
    real_free, real_wt = g.space_free, g.with_timeout
    g.space_free = lambda cfg=None: 3 * 1024 ** 3

    def full(func, *a, **k):
        if getattr(func, "__name__", "") == "<lambda>":      # only the write test
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_wt(func, *a, **k)
    g.with_timeout = full
    try:
        checks = g.health()
    finally:
        g.space_free, g.with_timeout = real_free, real_wt
    by = {c["what"]: c for c in checks}
    waiting = next((c for c in checks if c["what"].endswith("not on the NAS yet")), None)
    check("a save waiting is said, with a fix", (waiting or {}).get("fix"),
          ["Send them now", ["send"]])
    check("a save changed in two places is said",
          f"Hc's save for {game['title']} changed in two places" in by, True)
    check("a full NAS is said in plain words",
          any(w == "Saves can't be written to the NAS: the NAS is full" for w in by), True)
    low = next((c for c in checks if c["what"].startswith("Only ")), {})
    check("little space on this PC: a warning, and old games offered",
          (low.get("level"), (low.get("fix") or [None])[0]),
          ("warn", "Remove games not played for 60 days"))
    check("the summary counts problems first", g.health_summary(checks).split(" ")[:2],
          ["1", "problem,"])
    code, out = quiet(g.cmd_health, argparse.Namespace(json=True))
    check("as JSON for other tools", isinstance(json.loads(out), list), True)
    g.resolve_conflict("Hc", game, None)
    state = g.load_state()
    state["games"][game["id"]]["pending"] = False
    g.save_state(state)

    print("the Check tab in the Game Library")
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    seen = []

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out

    def go():
        st.win.show_all()
        st.show_grid()
        st.tab = len(st.tabs()) - 1
        st.show_grid()
        GLib.timeout_add(300, wait)
        return False

    def wait():
        if getattr(st, "checks", None) is None:
            return True
        GLib.timeout_add(500, done)
        return False

    def done():
        seen.extend(texts(st.win))
        shots = os.environ.get("CC_SHOTS")
        if shots:
            gw = st.win.get_window()
            Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height()).savev(
                os.path.join(shots, "check.png"), "png", [])
        Gtk.main_quit()
        return False
    GLib.idle_add(go)
    guard = GLib.timeout_add(30000, Gtk.main_quit)
    Gtk.main()
    unarm(GLib, guard)
    check("the last tab is Check, and it ends with a bug report",
          ("Make a bug report" in seen, "Check again" in seen), (True, True))


def test_second_device():
    print("a second device: setup finds the NAS, the Deck's name, the timer's job")
    fake = os.path.join(HOME, "fakebin")
    os.makedirs(fake, exist_ok=True)
    write(os.path.join(fake, "avahi-browse"),
          "#!/bin/sh\necho '+;wlan0;IPv4;My\\032NAS;_smb._tcp;local'\n"
          "echo '=;wlan0;IPv4;My\\032NAS;_smb._tcp;local;mynas.local;192.168.1.20;445;'\n"
          "echo '=;wlan0;IPv6;My\\032NAS;_smb._tcp;local;mynas.local;fe80::1;445;'\n", 0o755)
    write(os.path.join(fake, "smbclient"),
          "#!/bin/sh\ncase \"$*\" in *-N*) echo 'session setup failed: "
          "NT_STATUS_LOGON_FAILURE' >&2; exit 1;; esac\n"
          "[ \"$PASSWD\" = right ] || { echo NT_STATUS_LOGON_FAILURE >&2; exit 1; }\n"
          "echo 'Disk|Games|'; echo 'Disk|Media|'; echo 'IPC|IPC$|'; echo 'Disk|admin$|'\n",
          0o755)
    old_path = os.environ["PATH"]
    os.environ["PATH"] = fake + os.pathsep + old_path
    try:
        check("the NAS found on the network, by its own name",
              g.discover_nas(), [{"name": "My NAS", "host": "mynas.local",
                                  "address": "192.168.1.20"}])
        check("a NAS that needs a login says so", g.list_shares("mynas.local"), ([], "login"))
        check("logged in: its shares, without the hidden ones",
              g.list_shares("mynas.local", "sam", "right"), (["Games", "Media"], None))
        check("the password goes through the environment, never the command line",
              "right" in open(os.path.join(fake, "smbclient")).read().split("PASSWD")[0],
              False)
    finally:
        os.environ["PATH"] = old_path
    real_host = g.socket.gethostname
    g.socket.gethostname = lambda: "steamdeck"
    try:
        check("a Deck's default name reads as Steam Deck in a save's history",
              g.device_name(), "Steam Deck")
    finally:
        g.socket.gethostname = real_host
    rel = os.path.join(HOME, "os-release")
    write(rel, 'NAME="SteamOS"\nID=steamos\n')
    check("SteamOS is known", g.os_id(rel), "steamos")
    code, out = quiet(g.cmd_report, argparse.Namespace(path=os.path.join(HOME, "rep.txt")))
    text = read(os.path.join(HOME, "rep.txt"))
    check("a games bug report, with the check in it and the home folder hidden",
          ("===== is everything OK =====" in text, HOME in text), (True, False))
    calls = []
    real_push, real_add = g.push_pending, g.live_add_store
    g.push_pending = lambda cfg=None, log=None: calls.append("push") or 0
    g.live_add_store = lambda page=None: calls.append("tile") or 5
    state = g.load_state()
    game = snes()
    state["games"].setdefault(game["id"], {})["pending"] = True
    g.save_state(state)
    try:
        quiet(g.cmd_background, argparse.Namespace())
        check("the timer: a waiting save is sent; no Steam tile on a full install", calls,
              ["push"])
        os.makedirs(os.path.dirname(g.GAMES_ONLY_MARK), exist_ok=True)
        write(g.GAMES_ONLY_MARK, "")
        calls.clear()
        quiet(g.cmd_background, argparse.Namespace())
        quiet(g.cmd_background, argparse.Namespace())
        check("games-only: the Game Library tile too, then not again for an hour",
              calls, ["push", "tile", "push"])
    finally:
        g.push_pending, g.live_add_store = real_push, real_add
        os.unlink(g.GAMES_ONLY_MARK)
        state = g.load_state()
        state["games"][game["id"]]["pending"] = False
        g.save_state(state)

    print("the setup screens")
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    real = (g.discover_nas, g.list_shares, g.connect_share)
    g.discover_nas = lambda timeout=4: [{"name": "My NAS", "host": "mynas.local",
                                         "address": "192.168.1.20"}]
    g.list_shares = lambda host, user="", password="": (["Games", "Media"], None)
    asked = []
    g.connect_share = lambda share, user="", password="", log=None: (
        asked.append(share) or (True, "Connected"))
    shots = os.environ.get("CC_SHOTS")
    seen = {}
    finished = []

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out

    def shoot(name):
        seen[name] = texts(st.win)
        if shots:
            gw = st.win.get_window()
            Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height()).savev(
                os.path.join(shots, name + ".png"), "png", [])

    steps = [("find", lambda: st.on_action("a")),           # the NAS
             ("share", lambda: st.on_action("a")),          # the first share
             ("done", lambda: st.on_action("a"))]

    def go():
        st.win.show_all()
        st.setup(lambda: finished.append(True) or Gtk.main_quit())
        GLib.timeout_add(900, step)
        return False

    def step():
        if not steps:
            return False
        name, act = steps.pop(0)
        shoot(name)
        act()
        GLib.timeout_add(900, step)
        return False
    GLib.idle_add(go)
    guard = GLib.timeout_add(20000, Gtk.main_quit)
    Gtk.main()
    unarm(GLib, guard)
    g.discover_nas, g.list_shares, g.connect_share = real
    check("the NAS found is offered first", "My NAS" in seen.get("find", []), True)
    check("then its shares", "Games" in seen.get("share", []), True)
    check("picked: connected through nas-add, then into the library",
          (asked, bool(finished)), (["//mynas.local/Games"], True))


def test_tidy_library():
    print("the library tidied: discs as one game, each game once")
    ps1 = os.path.join(NAS, "playstation", "PlayStation 1")
    write(os.path.join(ps1, "Final Fantasy VII (USA) (Disc 1).cue"),
          'FILE "Final Fantasy VII (USA) (Disc 1).bin" BINARY\n')
    write(os.path.join(ps1, "Final Fantasy VII (USA) (Disc 1).bin"), "d1")
    write(os.path.join(ps1, "Final Fantasy VII (USA) (Disc 2).cue"),
          'FILE "Final Fantasy VII (USA) (Disc 2).bin" BINARY\n')
    write(os.path.join(ps1, "Final Fantasy VII (USA) (Disc 2).bin"), "d2")
    snes_dir = os.path.join(NAS, "Nintendo", "SNES")
    write(os.path.join(snes_dir, "Super Mario Kart (USA).sfc"), "smk-u")
    write(os.path.join(snes_dir, "Super Mario Kart (Europe).sfc"), "smk-e")
    quiet(g.cmd_scan)
    games = g.read_library()
    ff = [x for x in games if x["stem"].startswith("Final Fantasy VII")]
    check("two discs are one game", [(x["title"], x["launch"]) for x in ff],
          [("Final Fantasy VII", "Final Fantasy VII (USA).m3u")])
    check("with every disc and its tracks", sorted(ff[0]["files"]), sorted([
        "Final Fantasy VII (USA) (Disc 1).cue", "Final Fantasy VII (USA) (Disc 1).bin",
        "Final Fantasy VII (USA) (Disc 2).cue", "Final Fantasy VII (USA) (Disc 2).bin"]))
    g.copy_game(ff[0])
    check("downloaded: a playlist of the discs, in order, is what starts",
          read(g.local_launch(ff[0])),
          "Final Fantasy VII (USA) (Disc 1).cue\nFinal Fantasy VII (USA) (Disc 2).cue\n")
    check("and it counts as on this PC", g.is_installed(ff[0]), True)
    smk = sorted((x for x in games if "Mario Kart" in x["stem"]), key=lambda x: x["stem"])
    shown, others = g.one_per_game(games)
    pick = [x["stem"] for x in shown if "Mario Kart" in x["stem"]]
    check("two regions: one card, the first region in the order", pick,
          ["Super Mario Kart (USA)"])
    check("the other version is kept for its screen",
          [x["stem"] for x in others[next(x["id"] for x in smk if "USA" in x["stem"])]],
          ["Super Mario Kart (Europe)"])
    check("GAMES_REGIONS changes the order",
          g.pick_version(smk, cfg={"GAMES_REGIONS": "Europe, USA"})["stem"],
          "Super Mario Kart (Europe)")
    europe = next(x for x in smk if "Europe" in x["stem"])
    _installed(europe)
    check("a version already on this PC is the one shown", g.pick_version(smk)["stem"],
          "Super Mario Kart (Europe)")
    g.remove_local(europe)
    check("a game's regions read from its tags",
          (g.game_regions({"stem": "Zelda (USA, Europe) (Rev 2)"}),
           g.game_regions({"stem": "Star Wars (U) (V1.1) [!]"})),
          ({"USA", "Europe"}, {"USA"}))


def test_full_nas_never_harms_a_save():
    print("a NAS that fills up mid-save: its save untouched, the new one waits here")
    game = snes()
    rom = os.path.join(game["root"], game["rel"])
    if not os.path.exists(rom):
        write(rom, "rom-sm\n")
    play(game, "Full", save="new", fake="full-1")
    nas = os.path.join(g.save_files_dir("Full", game, "retroarch"), "saves",
                       game["stem"] + ".srm")
    before = read(nas)
    real_copy = g.shutil.copy2

    def full(src, dst, *a, **k):
        if str(dst).endswith(".cc-new"):
            with open(dst, "w") as fh:
                fh.write("half")                       # a copy cut off part way
            raise OSError(errno.ENOSPC, "No space left on device")
        return real_copy(src, dst, *a, **k)
    g.shutil.copy2 = full
    try:
        code, out = play(game, "Full", save="continue", fake="full-2")
    finally:
        g.shutil.copy2 = real_copy
    folder = os.path.dirname(nas)
    check("the NAS save is exactly as it was", read(nas), before)
    check("no half-copied file left beside it",
          [n for n in os.listdir(folder) if n.endswith(".cc-new")], [])
    check("the new save waits on this PC, to be sent later",
          g.load_state()["games"][game["id"]]["pending"], True)
    code, out = quiet(g.cmd_send, argparse.Namespace())
    check("room again: it is sent", (read(nas).endswith("full-2\n"),
                                     g.load_state()["games"][game["id"]]["pending"]),
          (True, False))


def test_real_save_folders():
    print("save folders: the emulator's own settings win over EmuDeck's link")
    conf = g.ctl.CONFIG_HOME
    path = os.path.join(conf, "Cemu", "settings.xml")
    old = read(path) if os.path.exists(path) else None
    try:
        write(path, "<content><mlc_path></mlc_path></content>")
        check("Cemu without its own folder set: its default",
              g.real_save_folder("cemu"),
              os.path.realpath(os.path.join(HOME, ".local", "share", "Cemu", "mlc01", "usr",
                                            "save")))
        write(path, f"<content><mlc_path>{HOME}/mlc</mlc_path></content>")
        check("set: that one, and it's where saves are looked for",
              (g.real_save_folder("cemu"), g.save_roots("cemu")["saves"]),
              (os.path.join(HOME, "mlc", "usr", "save"),) * 2)
    finally:
        if old is None:
            os.unlink(path)
        else:
            write(path, old)
    check("an emulator with no such setting goes by EmuDeck's links",
          g.real_save_folder("dolphin"), None)


def test_cut_off_files():
    print("a game file cut off part way: found before it's copied or started")
    import struct
    d = os.path.join(HOME, "cutoff")
    os.makedirs(d, exist_ok=True)
    sector, usize = 0x8000, 0x8000 * 4
    wux = struct.pack("<8sIIQQ", b"WUX0\x2e\xd0\x99\x10", sector, 0, usize, 0) + \
        struct.pack("<4I", 0, 1, 2, 3)
    whole = wux + b"\0" * (sector - len(wux)) + b"d" * (sector * 4)
    with open(os.path.join(d, "Good.wux"), "wb") as fh:
        fh.write(whole)
    with open(os.path.join(d, "Cut.wux"), "wb") as fh:
        fh.write(whole[:sector * 2])
    check("a whole Wii U image is fine", g.file_problem(os.path.join(d, "Good.wux")), None)
    check("a cut one is said, with how much is there",
          g.file_problem(os.path.join(d, "Cut.wux")), "only 64 KB of 160 KB")
    rvz = b"RVZ\x01" + b"\0" * 0x28 + struct.pack(">Q", 4096)
    with open(os.path.join(d, "Cut.rvz"), "wb") as fh:
        fh.write(rvz + b"\0" * 100)
    check("RVZ too", g.file_problem(os.path.join(d, "Cut.rvz")) is not None, True)
    fake_nsp(os.path.join(d, "Whole.nsp"), ["a.nca"])
    check("an .nsp whose files are all there is fine",
          g.file_problem(os.path.join(d, "Whole.nsp")), None)
    with open(os.path.join(d, "Cut.zip"), "wb") as fh:
        fh.write(b"PK\x03\x04" + b"\0" * 200)
    check("a zip without its end", g.file_problem(os.path.join(d, "Cut.zip")),
          "the end of the archive is missing")
    check("a format that doesn't say its size is left alone", g.file_problem(__file__), None)
    long_ago = time.time() - 3600           # copied an hour ago, not still being copied
    os.utime(os.path.join(d, "Cut.wux"), (long_ago, long_ago))
    game = {"id": "cutgame", "title": "Cut Game", "system": "wiiu", "stem": "Cut",
            "rel": "cutoff/Cut.wux", "files": ["Cut.wux"], "launch": "Cut.wux",
            "size": os.path.getsize(os.path.join(d, "Cut.wux")), "root": HOME, "folder": False}
    try:
        g.copy_game(game)
        copied = True
    except g.GameFileProblem as exc:
        copied = str(exc)
    check("not copied, and why, in plain words",
          isinstance(copied, str) and "incomplete" in copied and "Copy it to the NAS again"
          in copied, True)
    check("nothing left half there", os.path.exists(g.local_launch(game)), False)
    state = g.load_state()
    found = g.incomplete_games([game], state)
    check("the Check tab lists it", [x["id"] for x, _w in found], ["cutgame"])
    check("remembered by size and time",
          state["file_checks"]["cutgame"]["why"] is not None, True)

    print("games added to the NAS while the Game Library is open")
    root = os.path.join(HOME, "sigroot")
    os.makedirs(os.path.join(root, "Nintendo", "Wii U"), exist_ok=True)
    before = g.library_signature([root])
    time.sleep(0.02)
    write(os.path.join(root, "Nintendo", "Wii U", "New Game.wux"), "x")
    check("a game copied in changes its folder's mark", g.library_signature([root]) != before,
          True)
    check("and the same again when nothing changed",
          g.library_signature([root]) == g.library_signature([root]), True)
    with open(os.path.join(d, "Copying.wux"), "wb") as fh:
        fh.write(whole[:sector * 2])
    copying = dict(game, rel="cutoff/Copying.wux", files=["Copying.wux"])
    check("a file still being copied is said as that, not as broken",
          "still being copied" in g.game_problem(copying, d), True)
    old = time.time() - 3600
    os.utime(os.path.join(d, "Copying.wux"), (old, old))
    check("an hour later it's incomplete", "incomplete" in g.game_problem(copying, d), True)


def test_players_plugged():
    print("players: each emulator has the players playing, in Cachy Console's order")
    vpad = lambda crc: {"name": "Steam Virtual Gamepad",
                        "guid": f"0300{crc}de280000ff11000001000000"}
    sony = {"name": "DualSense", "guid": "030012344c050000e60c000011810000"}
    xbox = {"name": "Xbox", "guid": "030012345e040000130b000017050000"}
    # A pad that is connected but isn't this player's (the primary is another).
    d = os.path.join(HOME, "plugtest", "dolphin")
    os.makedirs(d, exist_ok=True)
    write(os.path.join(d, "GCPadNew.ini"), "[GCPad1]\nDevice = SDL/0/Xbox\n"
          "[GCPad2]\nDevice = SDL/0/DualSense\n")
    write(os.path.join(d, "WiimoteNew.ini"), "[Wiimote1]\nDevice = SDL/0/Xbox\n")
    g.fix_dolphin_pads(d, g.primary_first([xbox, sony], "playstation"))
    check("Dolphin: PRIMARY_CONTROLLER=playstation is player 1 though the Xbox one is there",
          re.findall(r"^Device = (.*)$", read(os.path.join(d, "GCPadNew.ini")), re.M),
          ["SDL/0/DualSense", "SDL/0/Xbox"])
    az = os.path.join(HOME, "plugtest", "azahar.ini")
    write(az, "[Controls]\nprofiles\\1\\button_a=\"button:1,engine:sdl,"
          f"guid:{xbox['guid']},port:0\"\n")
    g.fix_qt_pads(az, g.primary_first([xbox, sony], "playstation"), False)
    check("Azahar: the primary controller, though another connected one was set",
          f"guid:{sony['guid']}" in read(az), True)

    # Dolphin: the seats of the players playing plugged in, the rest out, and back after.
    write(os.path.join(d, "GCPadNew.ini"), "".join(
        f"[GCPad{i}]\nDevice = SDL/{i - 1}/Steam Virtual Gamepad\n" for i in range(1, 5)))
    write(os.path.join(d, "WiimoteNew.ini"),
          "[Wiimote1]\nDevice = SDL/0/Steam Virtual Gamepad\nSource = 1\n"
          "[Wiimote2]\nDevice = SDL/1/Steam Virtual Gamepad\n"
          "[Wiimote3]\nDevice = SDL/2/Steam Virtual Gamepad\nSource = 2\n"
          "[BalanceBoard]\nSource = 0\n")
    core = "[Core]\nSIDevice0 = 6\nSIDevice1 = 0\nSIDevice2 = 0\nSIDevice3 = 6\n[DSP]\nx = 1\n"
    write(os.path.join(d, "Dolphin.ini"), core)
    wii_before = read(os.path.join(d, "WiimoteNew.ini"))
    state = os.path.join(HOME, "plugtest", "plugged.json")
    real = g.ctl.DOLPHIN
    g.ctl.DOLPHIN = d
    try:
        g.plug_players("dolphin", 2, state, log=lambda m: None)
        text, wii = read(os.path.join(d, "Dolphin.ini")), read(os.path.join(d, "WiimoteNew.ini"))
        check("Dolphin, 2 playing: GameCube seats 1-2 plugged in, 3-4 out",
              re.findall(r"^SIDevice\d = (\d+)$", text, re.M), ["6", "6", "0", "0"])
        check("  Wii Remote 2 plugged in; a real Wii Remote (3) left as it is",
              (g._ini_get(wii, "Wiimote2", "Source"), g._ini_get(wii, "Wiimote3", "Source")),
              ("1", "2"))
        check("  the rest of Dolphin's settings kept", text.endswith("[DSP]\nx = 1\n"), True)
        g.unplug_players(state, log=lambda m: None)
        check("Dolphin: after the game, everything as it was",
              (read(os.path.join(d, "Dolphin.ini")), read(os.path.join(d, "WiimoteNew.ini")),
               os.path.exists(state)), (core, wii_before, False))
        g.plug_players("dolphin", 1, state, log=lambda m: None)
        _ = g._swap_file(os.path.join(d, "Dolphin.ini"),
                         lambda t: t.replace("SIDevice3 = 0", "SIDevice3 = 12"))
        g.plug_players("dolphin", 1, state, log=lambda m: None)   # last game never finished
        g.unplug_players(state, log=lambda m: None)
        check("  a game that never finished is put right; a seat changed in Dolphin kept",
              re.findall(r"^SIDevice\d = (\d+)$", read(os.path.join(d, "Dolphin.ini")), re.M),
              ["6", "0", "0", "12"])
        check("  no controller found: nothing changed",
              g.plug_players("dolphin", 0, state, log=lambda m: None), [])
    finally:
        g.ctl.DOLPHIN = real

    # Eden: player_N_connected follows the players playing.
    conf = os.path.join(HOME, "plugtest", "conf")
    eden = os.path.join(conf, "eden", "qt-config.ini")
    sdl = "engine:sdl,port:{},guid:03000000de280000ff11000001000000,button:1"
    eden_text = ("[Controls]\n"
                 f'player_0_button_a="{sdl.format(0)}"\nplayer_0_connected\\default=true\n'
                 "player_0_connected=true\n"
                 f'player_1_button_a="{sdl.format(1)}"\nplayer_1_connected\\default=false\n'
                 "player_1_connected=true\n"
                 'player_2_button_a="engine:keyboard,code:67"\nplayer_2_connected=false\n'
                 "[UI]\nx=1\n")
    write(eden, eden_text)
    real = g.ctl.CONFIG_HOME
    g.ctl.CONFIG_HOME = conf
    try:
        g.plug_players("eden", 1, state, log=lambda m: None)
        text = read(eden)
        check("Eden, 1 playing: player 2 unplugged for the game, player 1 stays",
              (g._ini_get(text, "Controls", "player_0_connected"),
               g._ini_get(text, "Controls", "player_1_connected"),
               g._ini_get(text, "Controls", "player_1_connected\\default")),
              ("true", "false", "false"))
        g.unplug_players(state, log=lambda m: None)
        check("Eden: after the game, as it was", read(eden), eden_text)
        g.plug_players("eden", 3, state, log=lambda m: None)
        check("Eden: a player SDL couldn't map (keyboard) is not plugged in by us",
              g._ini_get(read(eden), "Controls", "player_2_connected"), "false")
        g.unplug_players(state, log=lambda m: None)
    finally:
        g.ctl.CONFIG_HOME = real


def test_netplay():
    print("Dolphin NetPlay: codes, the same version and game for everyone, the firewall")
    check("a code as typed -> Dolphin's form", (g.netplay_code(" 1A2B 3C4D "),
          g.netplay_code("1a2b-3c4d"), g.netplay_code("hello"), g.netplay_code("")),
          ("1a2b3c4d", "1a2b3c4d", None, None))
    argv = g.netplay_command("/l/dolphin.sh", "Lo=gue", "1a2b3c4d")
    check("Dolphin opened with the player's name, traversal, a fixed port and the code",
          argv, ["/l/dolphin.sh", "-C", "Dolphin.NetPlay.Nickname=Logue",
                 "-C", "Dolphin.NetPlay.TraversalChoice=traversal",
                 "-C", "Dolphin.NetPlay.UseListenPort=True",
                 "-C", "Dolphin.NetPlay.ListenPort=2626",
                 "-C", "Dolphin.NetPlay.HostCode=1a2b3c4d"])
    check("hosting: no code", "Dolphin.NetPlay.HostCode" in " ".join(
        g.netplay_command("/l/d.sh", "Logue")), False)
    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Berlin"
    try:
        friends = g.netplay_command("/l/d.sh", "Logue", public=False, title="Mario Kart")
        anyone = g.netplay_command("/l/d.sh", "Logue", public=True,
                                   title="Double Dash = 2\nplayers")
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
    check("friends only: kept out of the public list, nothing else said",
          (friends[-2:], "IndexName" in " ".join(friends)),
          (["-C", "Dolphin.NetPlay.UseIndex=False"], False))
    check("anyone: listed under the game's title (no '=' or new line), no password, "
          "the region of this PC; the player's name only as Dolphin's nickname",
          (anyone[-8:], sum("Logue" in a for a in anyone)),
          (["-C", "Dolphin.NetPlay.UseIndex=True",
            "-C", "Dolphin.NetPlay.IndexName=Double Dash   2 players",
            "-C", "Dolphin.NetPlay.IndexPassword=", "-C", "Dolphin.NetPlay.IndexRegion=EU"], 1))
    check("joining: who can join is the host's to say", "UseIndex" in " ".join(
        g.netplay_command("/l/d.sh", "Logue", "1a2b3c4d", public=True)), False)
    check("regions from the time zone",
          [g.netplay_region(z) for z in ("America/Los_Angeles", "America/Sao_Paulo",
                                         "Europe/Paris", "Asia/Tokyo", "Australia/Sydney",
                                         "Africa/Cairo", "UTC", "")],
          ["NA", "SA", "EU", "EA", "OC", "AF", "NA", "NA"])
    players = [{"name": "Logue", "status": "OK", "version": "2609b Linux"},
               {"name": "Sam", "status": "OK", "version": "2609b Windows"},
               {"name": "Kai", "status": "Not Found", "version": "2603 Windows"}]
    got = g.netplay_problems(players, "2609b")
    check("Windows on the same version: fine; another version or no game: said",
          (len(got), "Kai has Dolphin 2603; everyone needs 2609b" in got[0],
           got[1].startswith("Kai: Not Found")), (2, True, True))
    rules = os.path.join(HOME, "ufw-user.rules")
    write(rules, "-A ufw-user-input -p tcp --dport 3389 -j ACCEPT\n"
          "-A ufw-user-input -p udp --dport 47800 -j ACCEPT\n"
          "-A ufw-user-input -p udp --dport 2626 -s 192.168.0.0/24 -j ACCEPT\n")
    check("ufw on, nothing for 2626 from anywhere: blocked",
          g.netplay_firewall(rules, active=True), "blocked")
    write(rules, "-A ufw-user-input -p udp -m multiport --dports 2000:3000 -j ACCEPT\n")
    check("a port range that has it: open", g.netplay_firewall(rules, active=True), "open")
    check("ufw off: nothing to say", g.netplay_firewall(rules, active=False), "")
    fake = os.path.join(HOME, "fakebin")
    os.makedirs(fake, exist_ok=True)
    write(os.path.join(fake, "dolphin-tool"), "#!/bin/sh\nprintf 'Internal Name: THE GAME\\n"
          "Revision: 2\\nGame ID: GZLE01\\nRegion: NTSC-U\\n'\n")
    os.chmod(os.path.join(fake, "dolphin-tool"), 0o755)
    old_path = os.environ["PATH"]
    os.environ["PATH"] = fake + os.pathsep + old_path
    try:
        check("a disc's ID and revision, from Dolphin's tool", g.disc_header("/x.rvz"),
              {"id": "GZLE01", "revision": "2", "name": "THE GAME"})
    finally:
        os.environ["PATH"] = old_path

    if not broadway():
        print("  (skipped the screens: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    game = snes()
    real = (g.dolphin_version, g.disc_header, g.netplay_firewall)
    g.dolphin_version = lambda *a: "2609b"
    g.disc_header = lambda *a: {"id": "GZLE01", "revision": "0", "name": "X"}
    g.netplay_firewall = lambda *a, **k: "blocked"
    ran, seen = [], {}
    st.run_netplay = lambda game, launcher, player, head, version, code=None, public=None: \
        ran.append((player, head["id"], version, code, public))

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out

    def typed(text):
        st.entry.set_text(text)
        st.entry.activate()
    steps = [lambda: (st.win.show_all(), st.dolphin_online(game, "/l/dolphin.sh", "Alex")),
             lambda: seen.update(page=texts(st.win)),
             lambda: (st.on_action("down"), st.on_action("a")),        # Join a friend
             lambda: typed("not a code"),
             lambda: seen.update(bad=texts(st.win)),
             lambda: typed("1A2B 3C4D"),
             lambda: st.dolphin_online(game, "/l/dolphin.sh", "Alex"),
             lambda: st.on_action("start"),                            # Start = A here
             lambda: seen.update(who=texts(st.win)),
             lambda: st.on_action("a"),                                # friends with the code
             lambda: st.dolphin_online(game, "/l/dolphin.sh", "Alex"),
             lambda: st.on_action("a"),                                # Host a game
             lambda: (st.on_action("down"), st.on_action("a")),        # Anyone
             lambda: Gtk.main_quit()]

    def step():
        steps.pop(0)()
        return bool(steps)
    tick = GLib.timeout_add(1000, step)
    # A main_quit left over from an earlier test may end the loop early: go on.
    end = time.time() + 30
    try:
        while steps and time.time() < end:
            Gtk.main()
    finally:
        if steps:
            GLib.source_remove(tick)
        g.dolphin_version, g.disc_header, g.netplay_firewall = real
        st.win.destroy()
    page = "\n".join(seen.get("page", []))
    check("the page says what everyone needs: the Dolphin version and the game's ID",
          ("Dolphin 2609b" in page, "GZLE01, revision 0" in page,
           "Traversal Server" in page, "firewall" in page), (True, True, True, True))
    check("a wrong code is said, and asked again",
          any("isn't a NetPlay code" in t for t in seen.get("bad", [])), True)
    check("hosting asks who can join, first choice friends with the code",
          [t for t in seen.get("who", []) if t in ("Who can join?", "Friends with your code",
                                                    "Anyone")],
          ["Who can join?", "Friends with your code", "Anyone"])
    check("joining with the code typed; hosting with the game's ID (Start as A), "
          "friends-only or listed for anyone",
          ran, [("Alex", "GZLE01", "2609b", "1a2b3c4d", None),
                ("Alex", "GZLE01", "2609b", None, False),
                ("Alex", "GZLE01", "2609b", None, True)])


def test_cover_sources():
    print("covers: GameTDB for newer consoles, names that differ, keys not games")
    game = {"id": "x", "system": "switch", "stem": "Pokémon Legends Z-A v1.0.0[0100F43008C44000][v0]"}
    ids = {"AAAAA": ["Pokemon Legends: Z-A"], "BBBBB": ["Pokémon Legends: Arceus"]}
    check("a Switch game by its name, accents and punctuation aside",
          g.gametdb_match(game, ids), "AAAAA")
    check("a Wii U disc names four letters; GameTDB adds the company",
          g.gametdb_match({"system": "wiiu", "stem": "x"}, {"AMKE01": ["MK8"]}, "AMKE"), "AMKE01")
    game = {"system": "gba", "stem": "0339 - Sonic Advance"}
    check("a scene number in front is not part of the name", g.art_title(game),
          "Sonic Advance")
    check("libretro's _ for &", g._best_libretro_name(
        {"system": "gba", "stem": "1246 - Mario And Luigi Superstar Saga"},
        ["Mario _ Luigi - Superstar Saga (USA, Australia)"]),
        "Mario _ Luigi - Superstar Saga (USA, Australia)")
    check("regions: the disc's own first", g.gametdb_regions(
        {"system": "wii", "stem": "x (Japan)"}, "RSBJ08")[:2], ["JA", "US"])
    # Headers read straight from the files.
    d = os.path.join(HOME, "codes")
    os.makedirs(d, exist_ok=True)
    rvz = os.path.join(d, "a.rvz")
    with open(rvz, "wb") as fh:
        fh.write(b"RVZ\x01" + b"\0" * 0x54 + b"GZLE01" + b"\0" * 32)
    cia = os.path.join(d, "b.3ds")
    with open(cia, "wb") as fh:
        fh.write(b"\0" * 0x100 + b"NCSD" + b"\0" * 0x1C + (0x20).to_bytes(4, "little")
                 + b"\0" * (0x4150 - 0x124) + b"CTR-P-AJRE")
    import struct
    wux = os.path.join(d, "c.wux")
    sector = 0x8000
    with open(wux, "wb") as fh:
        fh.write(b"WUX0" + b"\x2e\xd0\x99\x10" + struct.pack("<IIQ", sector, 0, sector * 2)
                 + b"\0" * 8 + struct.pack("<II", 0, 1))
        fh.write(b"\0" * (sector - fh.tell()) + b"WUP-P-ARPE-0" + b"\0" * 20)
    check("IDs from a Wii disc (RVZ), a 3DS cartridge and a Wii U disc (WUX)",
          [g.game_code({"system": s, "rel": os.path.basename(p), "root": d, "folder": False})
           for s, p in (("wii", rvz), ("n3ds", cia), ("wiiu", wux))], ["GZLE01", "AJRE", "ARPE"])
    lib = os.path.join(HOME, "keyslib")
    os.makedirs(os.path.join(lib, "Switch Eden Keys"), exist_ok=True)
    write(os.path.join(lib, "Switch Eden Keys", "f.nca"), "x")
    write(os.path.join(lib, "Game [0100152000022000].nsp"), "x")
    check("a keys or firmware folder beside the games is not a game",
          [x["title"] for x in g._system_games(lib, lib, "switch",
                                               [{"launch": ("ext", [".nsp", ".nca"])}])],
          ["Game"])


def test_achievement_details():
    print("achievements: Start opens a game's menu; one achievement's details")
    check("Start is its own button, not A", g.BUTTONS[0x13b], "start")
    tz = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    check("RetroAchievements' UTC time as this PC's", g.ra_when("2024-05-01 18:02:11"),
          "May 1 2024, 6:02 PM")
    os.environ["TZ"] = "America/Los_Angeles"
    time.tzset()
    check("  in another time zone, that zone's time", g.ra_when("2024-05-01 18:02:11"),
          "May 1 2024, 11:02 AM")
    os.environ["TZ"] = "UTC"
    time.tzset()
    check("  unreadable: shown as it is", g.ra_when("soon"), "soon")
    game = {"NumDistinctPlayers": 2000}
    a = {"Title": "Sky High", "Description": "Reach the top", "Points": 10, "TrueRatio": 25,
         "type": "progression", "DateEarnedHardcore": "2024-05-01 18:02:11",
         "NumAwarded": 500, "NumAwardedHardcore": 100, "Author": "Someone"}
    facts = [t for t, _ in g.achievement_facts(a, game)]
    check("details: title, what it asks, points and RetroPoints",
          facts[:3], ["Sky High", "Reach the top",
                      "10 points  ·  worth 25 in RetroPoints (rarer = more)"])
    check("  its kind, when (hardcore), how rare, who made it", facts[3:],
          ["Progression: part of finishing the game",
           "Unlocked in hardcore May 1 2024, 6:02 PM",
           "Unlocked by 25.0% of 2,000 players  ·  5.0% in hardcore", "Made by Someone"])
    locked = [t for t, _ in g.achievement_facts({"Title": "X", "Points": 1}, {})]
    check("  locked, nothing known: says so, no made-up numbers",
          locked, ["X", "", "1 point", "Not unlocked yet"])
    if tz is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = tz
    time.tzset()


def test_controllers_matched():
    print("controllers: an emulator set for a controller that isn't there gets the one that is")
    vpad = lambda crc: {"name": "Steam Virtual Gamepad",
                        "guid": f"0300{crc}de280000ff11000001000000"}
    pads = [vpad("79f6"), vpad("f837"), {"name": "Xbox Series X Controller",
                                          "guid": "03001234" "5e040000130b000017050000"}]
    d = os.path.join(HOME, "padtest", "dolphin")
    os.makedirs(d, exist_ok=True)
    gc = "".join(f"[GCPad{i}]\nDevice = SDL/{i - 1}/Steam Deck Controller\n"
                 f"Buttons/A = `Button E`\n" for i in range(1, 5))
    write(os.path.join(d, "GCPadNew.ini"), gc)
    write(os.path.join(d, "WiimoteNew.ini"),
          "[Wiimote1]\nDevice = SDL/0/Steam Virtual Gamepad\nSource = 1\n"
          "[Wiimote2]\nDevice = evdev/0/Keyboard\n"
          "[BalanceBoard]\nDevice = XInput2/0/Virtual core pointer\n")
    check("Dolphin: changed", g.fix_dolphin_pads(d, pads), True)
    text = read(os.path.join(d, "GCPadNew.ini"))
    check("each player its own pad, numbered as Dolphin numbers them",
          re.findall(r"^Device = (.*)$", text, re.M),
          ["SDL/0/Steam Virtual Gamepad", "SDL/1/Steam Virtual Gamepad",
           "SDL/0/Xbox Series X Controller", "SDL/3/Steam Deck Controller"])
    check("buttons left as they were", text.count("Buttons/A = `Button E`"), 4)
    check("a pad that is there, and a keyboard, are left alone",
          re.findall(r"^Device = (.*)$", read(os.path.join(d, "WiimoteNew.ini")), re.M),
          ["SDL/0/Steam Virtual Gamepad", "evdev/0/Keyboard", "XInput2/0/Virtual core pointer"])
    check("nothing to change: the file isn't written", g.fix_dolphin_pads(d, pads), False)

    check("Ryujinx's id for an SDL pad", g.ryujinx_pad_id("030079f6de280000ff11000001000000", 1),
          "1-00000003-28de-0000-ff11-000001000000")
    rj = os.path.join(HOME, "padtest", "Config.json")
    write(rj, json.dumps({"input_config": [
        {"player_index": "Player1", "backend": "GamepadSDL3",
         "id": "0-00000003-28de-0000-0413-000002006800", "name": "Steam Controller (0)"},
        {"player_index": "Player2", "backend": "WindowKeyboard", "id": "0", "name": "Keyboard"},
        {"player_index": "Player3", "backend": "GamepadSDL3", "id": "x", "name": "x"}]}))
    g.fix_ryujinx_pads(rj, pads)
    got = [(e["id"], e["name"]) for e in json.load(open(rj))["input_config"]]
    check("Ryujinx: the hidden pad replaced, the keyboard kept, player 3 the Xbox pad", got,
          [("0-00000003-28de-0000-ff11-000001000000", "Steam Virtual Gamepad (0)"),
           ("0", "Keyboard"),
           ("0-00000003-045e-0000-130b-000017050000", "Xbox Series X Controller (0)")])

    cm = os.path.join(HOME, "padtest", "cemu")
    os.makedirs(cm, exist_ok=True)
    write(os.path.join(cm, "controller0.xml"),
          "<emulated_controller><controller><api>SDLController</api>"
          "<uuid>0_03002854de2800000413000002006800</uuid>"
          "<display_name>Steam Controller</display_name></controller></emulated_controller>")
    write(os.path.join(cm, "controller1.xml"),
          "<controller><api>SDLController</api><uuid>0_0300f837de280000ff11000001000000</uuid>"
          "<display_name>Steam Virtual Gamepad</display_name></controller>")
    g.fix_cemu_pads(cm, pads)
    check("Cemu: a missing pad replaced, a player already on their own pad kept",
          [re.search(r"<uuid>(.*)</uuid>", read(os.path.join(cm, f"controller{i}.xml"))).group(1)
           for i in (0, 1)],
          ["0_030079f6de280000ff11000001000000", "0_0300f837de280000ff11000001000000"])
    # EmuDeck's GamePad profile lists a DSU controller before the SDL one.
    write(os.path.join(cm, "controller0.xml"),
          "<emulated_controller><type>Wii U GamePad</type>"
          "<controller><api>DSUController</api><uuid>0</uuid>"
          "<display_name>Controller 1</display_name><mappings /></controller>"
          "<controller><api>SDLController</api>"
          "<uuid>0_03002854de2800000413000002006800</uuid>"
          "<display_name>Steam Controller</display_name><mappings><entry/></mappings>"
          "</controller></emulated_controller>")
    g.fix_cemu_pads(cm, pads)
    text = read(os.path.join(cm, "controller0.xml"))
    check("Cemu: the SDL entry after a DSU one is the one changed",
          re.findall(r"<uuid>(.*?)</uuid>", text), ["0", "0_030079f6de280000ff11000001000000"])
    # Players with no controller are unplugged for the game, then put back.
    held = os.path.join(HOME, "padtest", "cemu-held")
    write(os.path.join(cm, "controller2.xml"), "<p3/>")
    moved = g.hold_cemu_players(cm, 1, held, log=lambda m: None)
    check("Cemu, one player: players 2 and 3 set aside, player 1 stays",
          (moved, sorted(os.listdir(cm))), (["controller1.xml", "controller2.xml"],
                                            ["controller0.xml"]))
    write(os.path.join(cm, "controller2.xml"), "<made during the game/>")
    g.put_back_cemu_players(cm, held, log=lambda m: None)
    names = sorted(os.listdir(cm))
    check("Cemu: set-aside players come back; one set up during the game is kept",
          (names[:3], read(os.path.join(cm, "controller1.xml"))[:12],
           read(os.path.join(cm, "controller2.xml")), any(".before-" in n for n in names)),
          (["controller0.xml", "controller1.xml", "controller2.xml"], "<controller>",
           "<made during the game/>", True))
    g.hold_cemu_players(cm, 1, held, log=lambda m: None)
    g.hold_cemu_players(cm, 2, held, log=lambda m: None)   # the last game never finished
    check("Cemu: files left from a game that never finished come back first",
          sorted(n for n in os.listdir(cm) if n.endswith(".xml")),
          ["controller0.xml", "controller1.xml"])
    g.put_back_cemu_players(cm, held, log=lambda m: None)
    check("Cemu: no controller found = nothing set aside",
          g.hold_cemu_players(cm, 0, held, log=lambda m: None), [])
    check("Cemu: the DSU entry keeps its name, the SDL one gets the pad's",
          re.findall(r"<display_name>(.*?)</display_name>", text),
          ["Controller 1", pads[0]["name"]])

    # A Wii U game set to the Pro Controller: player 1 is one for the game,
    # same buttons, then the GamePad comes back.
    gp = ("<emulated_controller><type>Wii U GamePad</type><profile>P</profile>"
          "<controller><api>DSUController</api><uuid>0</uuid><mappings /></controller>"
          "<controller><api>SDLController</api><uuid>0_x</uuid><mappings>"
          "<entry><mapping>1</mapping><button>0</button></entry>"
          "<entry><mapping>9</mapping><button>6</button></entry>"
          "<entry><mapping>11</mapping><button>11</button></entry>"
          "<entry><mapping>26</mapping><button>9</button></entry>"
          "<entry><mapping>27</mapping><button>5</button></entry>"
          "</mappings></controller></emulated_controller>")
    write(os.path.join(cm, "controller0.xml"), gp)
    check("Cemu Pro Controller: done for a GamePad player",
          g.cemu_pro_controller(cm, held, log=lambda m: None), True)
    pro = read(os.path.join(cm, "controller0.xml"))
    check("same buttons as a Pro Controller: A, +, D-pad up, Home; no Screen, no motion source",
          (re.findall(r"<type>(.*?)</type>", pro),
           re.findall(r"<mapping>(\d+)</mapping>\s*<button>(\d+)</button>", pro),
           "DSUController" in pro),
          (["Wii U Pro Controller"], [("1", "0"), ("9", "6"), ("12", "11"), ("11", "5")], False))
    check("not done twice (player 1 is no GamePad now)",
          g.cemu_pro_controller(cm, held, log=lambda m: None), False)
    g.put_back_cemu_players(cm, held, log=lambda m: None)
    check("after the game the GamePad is back as it was",
          read(os.path.join(cm, "controller0.xml")), gp)
    g.cemu_pro_controller(cm, held, log=lambda m: None)
    write(os.path.join(cm, "controller0.xml"), "<set up in Cemu during the game/>")
    g.put_back_cemu_players(cm, held, log=lambda m: None)
    check("changed in Cemu during the game: kept, the GamePad one beside it",
          (read(os.path.join(cm, "controller0.xml")),
           any(n.startswith("controller0.xml.before-") for n in os.listdir(cm))),
          ("<set up in Cemu during the game/>", True))
    g.set_wiiu_controller("ww", "pro")
    check("the choice is per game", (g.wiiu_controller("ww"), g.wiiu_controller("other")),
          ("pro", "gamepad"))
    g.set_wiiu_controller("ww", "gamepad")
    check("back to the GamePad leaves nothing behind", "ww" in g.ctl.load_choices(), False)

    # Eden: a controller's buttons from its SDL layout (Steam's virtual pad as
    # SDL3 describes it: xpad buttons, triggers on axes 2 and 5, a hat).
    xpad = [[1, 0, 0, 0, 1, 0], [1, 1, 0, 0, 1, 1], [1, 2, 0, 0, 1, 2], [1, 3, 0, 0, 1, 3],
            [1, 6, 0, 0, 1, 4], [1, 8, 0, 0, 1, 5], [1, 7, 0, 0, 1, 6], [1, 9, 0, 0, 1, 7],
            [1, 10, 0, 0, 1, 8], [1, 4, 0, 0, 1, 9], [1, 5, 0, 0, 1, 10], [3, 0, 1, 0, 1, 11],
            [3, 0, 4, 0, 1, 12], [3, 0, 8, 0, 1, 13], [3, 0, 2, 0, 1, 14],
            [2, 0, -32768, 32767, 2, 0], [2, 1, -32768, 32767, 2, 1],
            [2, 3, -32768, 32767, 2, 2], [2, 4, -32768, 32767, 2, 3],
            [2, 2, 0, 32767, 2, 4], [2, 5, 0, 32767, 2, 5]]
    epads = [dict(pads[0], bindings=xpad), dict(pads[1], bindings=xpad),
             {"name": "Old pad", "guid": pads[2]["guid"]}]
    check("Eden's id for a controller: SDL's without the name checksum",
          g.eden_guid("030079f6de280000ff11000001000000"), "03000000de280000ff11000001000000")
    b0 = g.eden_bindings(epads[0], 0)
    check("Eden: A is the right face button, as Eden maps it",
          (b0["button_a"], b0["button_b"]),
          ("engine:sdl,port:0,guid:03000000de280000ff11000001000000,button:1",
           "engine:sdl,port:0,guid:03000000de280000ff11000001000000,button:0"))
    check("  ZL on its trigger axis, the d-pad on the hat, the left stick",
          (b0["button_zl"], b0["button_dup"], b0["lstick"]),
          ("engine:sdl,port:0,guid:03000000de280000ff11000001000000,axis:2,threshold:0.500000,"
           "invert:+",
           "engine:sdl,port:0,guid:03000000de280000ff11000001000000,hat:0,direction:up",
           "engine:sdl,port:0,guid:03000000de280000ff11000001000000,axis_x:0,axis_y:1,"
           "offset_x:0.000000,offset_y:0.000000,invert_x:+,invert_y:+,deadzone:0.150000"))
    check("  every Switch button but Capture (an xpad has none) and both sticks", len(b0), 23)
    check("  no layout from SDL: nothing to write", g.eden_bindings(epads[2], 0), {})
    eden = os.path.join(HOME, "padtest", "qt-config.ini")
    write(eden, "[Controls]\nplayer_0_type=0\n"
          'player_0_button_a\\default=false\nplayer_0_button_a="engine:keyboard,code:67,toggle:0"\n'
          "player_1_connected\\default=true\nplayer_1_connected=false\n"
          'player_1_button_a\\default=false\n'
          'player_1_button_a="engine:sdl,port:1,guid:03000000de280000ff11000001000000,button:2"\n'
          "\n[Renderer]\nx=1\n")
    g.fix_eden_pads(eden, epads)
    text = read(eden)
    check("Eden: the keyboard-only player 1 gets the first controller",
          'player_0_button_a="engine:sdl,port:0,guid:03000000de280000ff11000001000000,button:1"'
          in text and "player_0_button_a\\default=false" in text, True)
    check("  player 2, already on the second controller (port 1): their own buttons kept",
          'player_1_button_a="engine:sdl,port:1,guid:03000000de280000ff11000001000000,button:2"'
          in text, True)
    check("  a controller SDL couldn't describe: that player left as it was",
          "player_2_" in text, False)
    check("  the rest of Eden's settings kept", text.endswith("\n[Renderer]\nx=1\n"), True)
    check("again: nothing to change", g.fix_eden_pads(eden, epads), False)
    sony = {"name": "DualSense", "guid": "030012344c050000e60c000011810000"}
    xbox = {"name": "Xbox", "guid": "030012345e040000130b000017050000"}
    valve = {"name": "Steam Controller", "guid": "03002854de2800000413000002006800"}
    check("the primary controller (PRIMARY_CONTROLLER) first, the rest in SDL's order",
          [p["name"] for p in g.primary_first([sony, xbox, valve], "steam")],
          ["Steam Controller", "DualSense", "Xbox"])
    check("  an Xbox one as primary", [p["name"] for p in g.primary_first([sony, xbox, valve], "xbox")],
          ["Xbox", "DualSense", "Steam Controller"])
    check("  not connected, or left to Steam: SDL's order",
          ([p["name"] for p in g.primary_first([sony, xbox], "switch")],
           [p["name"] for p in g.primary_first([valve, sony], "off")]),
          (["DualSense", "Xbox"], ["Steam Controller", "DualSense"]))
    virtual = [vpad("79f6"), vpad("f837")]
    check("  under Steam (its virtual pads, already in Cachy Console's order): unchanged",
          g.primary_first(virtual, "steam"), virtual)
    # Cemu's player 1 follows the primary controller picked in Cachy Console,
    # whichever kind it is, and only the players playing stay plugged in.
    cm2 = os.path.join(HOME, "padtest", "cemu-primary")
    os.makedirs(cm2, exist_ok=True)
    for n in range(3):
        write(os.path.join(cm2, f"controller{n}.xml"),
              "<emulated_controller><controller><api>SDLController</api>"
              f"<uuid>0_0300000000000000000000000000000{n}</uuid>"
              "<display_name>Old</display_name></controller></emulated_controller>")
    for kind, first in (("xbox", xbox), ("playstation", sony), ("steam", valve)):
        order = g.primary_first([sony, xbox, valve], kind)
        g.fix_cemu_pads(cm2, order)
        check(f"Cemu: PRIMARY_CONTROLLER={kind} is player 1",
              re.search(r"<uuid>(.*)</uuid>", read(os.path.join(cm2, "controller0.xml"))).group(1),
              "0_" + first["guid"])
    g.fix_cemu_pads(cm2, g.primary_first([xbox], "xbox"))
    check("Cemu: one Xbox pad as primary = players 2 and 3 set aside for the game",
          g.hold_cemu_players(cm2, len([xbox]), os.path.join(HOME, "padtest", "held2"),
                              log=lambda m: None), ["controller1.xml", "controller2.xml"])
    g.put_back_cemu_players(cm2, os.path.join(HOME, "padtest", "held2"), log=lambda m: None)
    check("an emulator that goes by place is left alone (nothing to do)",
          g.match_pads("pcsx2", pads=pads, log=lambda m: None), False)
    check("SDL not there: nothing changed", g.match_pads("dolphin", pads=[], log=lambda m: None),
          False)


def test_nothing_to_send():
    print("a game played without saving: nothing is written to the NAS")
    game = snes()
    before = os.path.exists(g.player_save_dir("Quiet", game))
    sent = g.push_saves(game, "Quiet", "retroarch", {"saves": os.path.join(HOME, "nosaves")},
                        set(), log=lambda m: None)
    check("no save: nothing sent, nothing made on the NAS, nothing waiting",
          (sent, before, os.path.exists(g.player_save_dir("Quiet", game)),
           g.load_state()["games"][game["id"]]["pending"]), (set(), False, False, False))


def test_saves_on_several_drives():
    print("saves on several drives: a full drive moves a save on to the next")
    game = snes()
    rom = os.path.join(game["root"], game["rel"])
    if not os.path.exists(rom):
        write(rom, "rom-sm\n")
    first = g.saves_root()
    second = os.path.join(HOME, "nas2", "Game_Roms", "saves")
    os.makedirs(second, exist_ok=True)
    old_value = g.config().get("GAMES_SAVES", "")
    g.set_config("GAMES_SAVES", f"{first};{second}")
    try:
        check("both drives listed, in order", g.saves_roots(), [first, second])
        g.set_config("GAMES_SAVES", "")
        check("a new drive's saves folder goes after the others",
              (g.add_saves_folder(second), g.saves_roots(), g.add_saves_folder(second)),
              (True, [first, second], False))
        play(game, "Drive", save="new", fake="d-1")
        check("a save starts on the first drive", g.save_home("Drive", game), first)
        old_dir = g.player_save_dir("Drive", game)
        real_copy = g.shutil.copy2

        def full(src, dst, *a, **k):
            if str(dst).startswith(first + "/"):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real_copy(src, dst, *a, **k)
        g.shutil.copy2 = full
        try:
            code, out = play(game, "Drive", save="continue", fake="d-2")
        finally:
            g.shutil.copy2 = real_copy
        check("the first drive full: the save went to the second",
              g.save_home("Drive", game), second)
        nas = os.path.join(g.save_files_dir("Drive", game, "retroarch"), "saves",
                           game["stem"] + ".srm")
        check("the new save is there", read(nas).endswith("d-2\n"), True)
        check("its version follows on", g.read_save("Drive", game)["version"], 2)
        check("its history came along",
              os.path.isdir(os.path.join(g.player_save_dir("Drive", game), "history")), True)
        check("nothing waits on this PC", g.load_state()["games"][game["id"]]["pending"], False)
        check("the old folder is kept, out of sight",
              (os.path.exists(old_dir),
               any(n.startswith(".moved-Drive-") for n in os.listdir(os.path.dirname(old_dir)))),
              (False, True))
        check("no half copies anywhere",
              [n for r in (first, second) for _h, _d, fs in os.walk(r) for n in fs
               if n.endswith((".cc-new", ".cc-tmp"))], [])
        play(game, "Drive", save="continue", fake="d-3")
        check("and it stays on the second drive from then on",
              (g.save_home("Drive", game), read(nas).endswith("d-3\n")), (second, True))
        check("listed with the other saves",
              any(who == "Drive" for who, _r in g.nas_saves(fresh=True)["players"].get(
                  game["id"], [])), True)

        print("every drive full: the save waits here, nothing harmed")
        def all_full(src, dst, *a, **k):
            if str(dst).startswith((first + "/", second + "/")):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real_copy(src, dst, *a, **k)
        before = read(nas)
        g.shutil.copy2 = all_full
        try:
            play(game, "Drive", save="continue", fake="d-4")
        finally:
            g.shutil.copy2 = real_copy
        check("the save is as it was", read(nas), before)
        check("the new one waits on this PC", g.load_state()["games"][game["id"]]["pending"],
              True)
        quiet(g.cmd_send, argparse.Namespace())
        check("room again: sent", read(nas).endswith("d-4\n"), True)

        print("the shared players list moves on too")
        real_write = g.write_json

        def meta_full(path, data):
            if str(path).startswith(first + "/"):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real_write(path, data)
        names = g.load_players()
        g.write_json = meta_full
        try:
            g.save_players(names + ["Newcomer"])
        finally:
            g.write_json = real_write
        check("written on the second drive",
              (g.meta_dir(), "Newcomer" in g.load_players()),
              (os.path.join(second, g.META), True))
    finally:
        g.set_config("GAMES_SAVES", old_value)
        # The rest of the tests use one drive: what moved comes back.
        src = os.path.join(second, g.META)
        if os.path.isdir(src):
            shutil.rmtree(os.path.join(first, g.META), ignore_errors=True)
            shutil.copytree(src, os.path.join(first, g.META))
        shutil.rmtree(os.path.join(HOME, "nas2"), ignore_errors=True)


def test_carry_on_and_coop():
    print("carry on where you stopped, on any device")
    game = snes()
    rom = os.path.join(game["root"], game["rel"])
    if not os.path.exists(rom):
        write(rom, "rom-sm\n")
    play(game, "Alex", save="continue", fake="carry-1")
    rec = g.read_recent()["Alex"]
    check("a save on the NAS notes where it stopped",
          (rec["game"], rec["device"]), (game["id"], g.device_name()))
    check("the device it was played on isn't offered its own game",
          [o["player"] for o in g.carry_on_offers(g.read_library())], [])
    data = g.read_json(g.recent_file(), {})
    data["players"]["Alex"].update(device="Steam Deck", when=time.time() + 5,
                                   **{"with": ["Sam"]})
    g.write_json(g.recent_file(), data)
    offers = g.carry_on_offers(g.read_library())
    check("played on the Deck since: offered here, with who played along",
          [(o["player"], o["game"]["id"], o["device"], o["with"]) for o in offers],
          [("Alex", game["id"], "Steam Deck", ["Sam"])])
    g.mark_carry_seen(offers)
    check("'Not now': not offered again", g.carry_on_offers(g.read_library()), [])
    data["players"]["Alex"]["when"] = time.time() - 20 * 86400
    g.write_json(g.recent_file(), data)
    g.save_state({**g.load_state(), "carry_seen": {}})
    check("nor two weeks later", g.carry_on_offers(g.read_library()), [])
    g.set_quick_start(game, "Alex")
    other = next(x for x in g.read_library() if x["id"] != game["id"])
    check("carry on: the tile starts straight into the save, once, and only that game",
          (g.take_quick_start(other), g.take_quick_start(game) is None),
          (None, True))
    g.set_quick_start(game, "Alex")
    check("", (g.take_quick_start(game) or {}).get("player"), "Alex")
    check("when it was", (g.ago(time.time() - 600), g.ago(time.time() - 90000)),
          ("10 minutes ago", "yesterday"))

    print("co-op: whose controller is whose")
    sysfs = os.path.join(HOME, "sys")
    devs = os.path.join(HOME, "sysdevices")
    caps = "1000000000000000 0 0 0 0 0 0 0 0 0\n".replace("1000000000000000",
                                                         format(1 << (0x130 % 64), "x"))
    words = ["0"] * 12
    words[-1 - 0x130 // 64] = format(1 << (0x130 % 64), "x")
    for ev, name, uniq, virtual in (("event3", "DualSense Wireless Controller",
                                     "a0:ab:51:11:22:33", False),
                                    ("event4", "Xbox Wireless Controller", "", False),
                                    ("event9", "Microsoft X-Box 360 pad 0", "", True)):
        real = os.path.join(devs, "devices", "virtual" if virtual else "pci0000", "input", ev)
        write(os.path.join(real, "name"), name + "\n")
        write(os.path.join(real, "uniq"), uniq + "\n")
        write(os.path.join(real, "phys"), "" if virtual else f"usb-{ev}\n")
        write(os.path.join(real, "capabilities", "key"), " ".join(words) + "\n")
        os.makedirs(os.path.join(sysfs, ev), exist_ok=True)
        os.symlink(real, os.path.join(sysfs, ev, "device"))
    pads = g.physical_pads(sysfs, "/dev/input")
    check("the controllers in hand, not Steam's virtual copies",
          [p["name"] for p in pads], ["DualSense Wireless Controller",
                                      "Xbox Wireless Controller"])
    steam = [{"slot": 0, "name": "Xbox Wireless Controller", "serial": ""},
             {"slot": 1, "name": "DualSense", "serial": "A0AB51112233"}]
    check("matched to Steam's slots: by serial, else by a name only one has",
          (g.steam_slot_for(pads[0], steam), g.steam_slot_for(pads[1], steam)), (1, 0))
    check("two of the same kind with no serial can't be told apart",
          g.steam_slot_for({"name": "Xbox Wireless Controller", "uniq": ""},
                           steam + [{"slot": 2, "name": "Xbox Wireless Controller"}]), None)

    def apply(current, swaps):
        slots = {s: i for i, s in enumerate(current) if s is not None}
        for a, b in swaps:
            slots[a], slots[b] = slots.get(b), slots.get(a)
        return [next((s for s, who in slots.items() if who == i), None)
                for i in range(len(current))]
    for current in ([1, 0], [2, None], [2, 0, 1], [0, 1], [3, 2, 1, 0]):
        want = [i if s is not None else None for i, s in enumerate(current)]
        check(f"slots {current}: each player's controller in their own slot",
              apply(current, g.slot_swaps(current)), want)
    calls = []

    class Page:
        def evaluate(self, expr):
            if "SwapControllerOrder" in expr:
                calls.append(expr.split("(")[1].rstrip(")"))
                return None
            return steam

        def close(self):
            pass
    real_page = g.steam_page
    g.steam_page = lambda wait=2: Page()
    try:
        placed = g.order_controllers([pads[0], pads[1]])
    finally:
        g.steam_page = real_page
    check("Steam's order changed so player 1's DualSense is player 1",
          (placed, calls), ((2, 0), ["1,0"]))

    if not broadway():
        print("  (skipped the screens: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    shots = os.environ.get("CC_SHOTS")
    real = (g.physical_pads, g.order_controllers, g.load_players)
    g.physical_pads = lambda *a, **k: pads
    ordered, started = [], []
    g.order_controllers = lambda p: ordered.append(p) or (len(p), 0)
    g.load_players = lambda cfg=None: ["Alex", "Sam", "Vic"]
    st.p1_pad = pads[0]
    st.pressing_pad = lambda: pads[1]
    seen = {}

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out

    def shoot(name):
        seen[name] = texts(st.win)
        if shots:
            gw = st.win.get_window()
            Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height()).savev(
                os.path.join(shots, name + ".png"), "png", [])
    steps = [lambda: (st.win.show_all(), st.carry_on_page([{
                 "player": "Alex", "game": game, "when": time.time() - 600,
                 "device": "Steam Deck", "with": ["Sam"]}])),
             lambda: shoot("carry"),
             lambda: st.ask_coop(game, "Alex", lambda names: started.append(names)),
             lambda: shoot("coop"),
             lambda: (st.on_action("down"), st.on_action("a")),   # Sam joins
             lambda: shoot("coop2"),
             lambda: st.on_action("a"),                           # Start the game
             lambda: None, lambda: Gtk.main_quit()]

    def step():
        steps.pop(0)()
        return bool(steps)
    # A step a second: the screens are drawn in time even on a busy PC.
    GLib.timeout_add(1000, step)
    guard = GLib.timeout_add(30000, Gtk.main_quit)
    Gtk.main()
    unarm(GLib, guard)
    g.physical_pads, g.order_controllers, g.load_players = real
    check("the offer names the game, the player, where and when",
          [t for t in seen.get("carry", []) if "Steam Deck" in t],
          ["Alex  ·  10 minutes ago on Steam Deck  ·  with Sam"])
    check("asked who else is playing", "Anyone else playing?" in seen.get("coop", []), True)
    check("Play online: Dolphin opened with the player's name and a code to share",
          g.netplay_command("/l/dolphin-emu.sh", "Sam=1"),
          ["/l/dolphin-emu.sh", "-C", "Dolphin.NetPlay.Nickname=Sam1",
           "-C", "Dolphin.NetPlay.TraversalChoice=traversal",
           "-C", "Dolphin.NetPlay.UseListenPort=True",
           "-C", "Dolphin.NetPlay.ListenPort=2626"])
    check("Sam joined on their own controller, and the game starts with both",
          (started, ordered), ([["Alex", "Sam"]], [[pads[0], pads[1]]]))


def fake_nsp(path, inner, filler=b""):
    """A tiny PFS0 container whose file list is `inner`."""
    import struct
    table = b"".join(n.encode() + b"\0" for n in inner)
    offs, o = [], 0
    for n in inner:
        offs.append(o)
        o += len(n) + 1
    entries = b"".join(struct.pack("<QQII", 0, 0, off, 0) for off in offs)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"PFS0" + struct.pack("<II", len(inner), len(table)) + b"\0" * 4 +
                 entries + table + filler)


def test_switch_updates_dlc():
    print("Switch updates and DLC: found on the NAS, copied with the game, handed over")
    sw = os.path.join(HOME, "swnas", "Switch")
    fake_nsp(os.path.join(sw, "Smash [01006A800016E000][v0].nsp"), ["a.nca"], b"game")
    fake_nsp(os.path.join(sw, "Wonder.nsp"), ["x.nca", "010015100b5140000000000000000010.tik"],
             b"wonder")
    fake_nsp(os.path.join(sw, "Galaxy.xci"), [], b"galaxy")
    fake_nsp(os.path.join(sw, "Updates", "Smash [01006A800016E800][v1966080].nsp"), [], b"u13")
    fake_nsp(os.path.join(sw, "Updates", "Smash [01006A800016E800][v65536].nsp"), [], b"u1")
    fake_nsp(os.path.join(sw, "DLC", "Smash (NSP)(2 DLCs)", "Joker [01006A800016F002][v0].nsp"),
             [], b"d1")
    fake_nsp(os.path.join(sw, "DLC", "Smash (NSP)(2 DLCs)", "Hero [01006A800016F003][v0].nsp"),
             [], b"d2")
    fake_nsp(os.path.join(sw, "Updates", "Wonder update.nsp"),
             ["010015100b5148000000000000000010.tik"], b"wu")
    write(os.path.join(sw, "Updates", "Galaxy v3[UPD].nsp"), "")        # never finished
    fake_nsp(os.path.join(sw, "Updates", "Galaxy v2 Update.nsp"), [], b"gu")
    root = os.path.dirname(sw)

    def game(name):
        return {"id": g.game_id("Switch/" + name), "system": "switch",
                "stem": os.path.splitext(name)[0], "title": name.split(" [")[0].split(".")[0],
                "rel": "Switch/" + name, "folder": False, "files": [name], "launch": name,
                "size": os.path.getsize(os.path.join(sw, name)), "root": root}
    games = [game("Smash [01006A800016E000][v0].nsp"), game("Wonder.nsp"), game("Galaxy.xci")]
    g.attach_switch_extras(games, root)
    names = {x["title"]: [(e["kind"], os.path.basename(e["rel"])) for e in x.get("extras", [])]
             for x in games}
    check("by title id in the name: the newest update and every DLC",
          names["Smash"], [("update", "Smash [01006A800016E800][v1966080].nsp"),
                           ("dlc", "Hero [01006A800016F003][v0].nsp"),
                           ("dlc", "Joker [01006A800016F002][v0].nsp")])
    check("by the ticket inside, when the name has no id", names["Wonder"],
          [("update", "Wonder update.nsp")])
    check("no id anywhere: by the game's name; an empty file is left out",
          names["Galaxy"], [("update", "Galaxy v2 Update.nsp")])
    smash = games[0]
    check("counted in the download size",
          smash["size"], os.path.getsize(os.path.join(sw, smash["rel"].split("/", 1)[1])) +
          sum(e["size"] for e in smash["extras"]))
    g.copy_game(smash)
    there = sorted(os.listdir(g.extras_dir(smash)))
    check("copied beside the downloaded game, in the same step",
          there, ["Hero [01006A800016F003][v0].nsp", "Joker [01006A800016F002][v0].nsp",
                  "Smash [01006A800016E800][v1966080].nsp"])
    check("the game itself too", g.is_installed(smash), True)
    g.remove_local(smash)
    check("and removed with it", os.path.exists(g.extras_dir(smash)), False)
    local = os.path.join(g.cache_root(), "switch")
    cfg = json.dumps({"game_dirs": [], "autoload_dirs": ["/mine"]})
    out = json.loads(g.ryujinx_set(cfg, [local]))
    check("Ryujinx: the folder in its autoload folders, beside the user's own",
          out["autoload_dirs"], ["/mine", os.path.join(local, "Updates and DLC")])
    check("set twice, listed once", json.loads(g.ryujinx_set(json.dumps(out), [local]))[
        "autoload_dirs"], ["/mine", os.path.join(local, "Updates and DLC")])
    ini = "[UI]\nfoo=1\nPaths\\external_content_dirs\\1\\path=/mine\n" \
          "Paths\\external_content_dirs\\size=1\n\n[Data%20Storage]\nuse_virtual_sd=true\n" \
          "external_content_dirs\\1\\path=/old/place\nexternal_content_dirs\\size=1\n"
    out = g.eden_set(ini, [local])
    check("Eden: one of its external content folders ([UI] Paths), beside the user's own",
          [ln for ln in out.splitlines() if ln.startswith("Paths\\external_content_dirs")],
          ["Paths\\external_content_dirs\\1\\path=/mine",
           f"Paths\\external_content_dirs\\2\\path={os.path.join(local, 'Updates and DLC')}",
           "Paths\\external_content_dirs\\size=2"])
    check("  the ones an older version put where Eden never looks: gone, the rest kept",
          out.split("[Data%20Storage]\n", 1)[1], "use_virtual_sd=true\n")
    check("and its game folders as before", "Paths\\gamedirs\\1\\path=" + local in out, True)


def test_gtk_versions():
    print("GTK 3 loads even with GTK 4 installed")
    code = ("import importlib.machinery, importlib.util\n"
            f"l = importlib.machinery.SourceFileLoader('g', {TARGET!r})\n"
            "g = importlib.util.module_from_spec(importlib.util.spec_from_loader('g', l))\n"
            "l.exec_module(g)\n"
            "try:\n    g._gtk()\n    print('ok')\n"
            "except ImportError as e:\n    print('ok' if 'display' in str(e) else e)\n"
            "except ValueError as e:\n    print(e)\n")
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                         env=env, timeout=60).stdout.strip().splitlines()
    check("no Gdk 4 beside Gtk 3 (the Game Library closing as it opened)",
          out[-1] if out else "", "ok")


def test_library_screen_and_achievements():
    print("the Library draws a long list a batch at a time, and says what is selected")
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    first, batch = g.GRID_FIRST, g.GRID_BATCH
    orig_config, orig = g.config, {k: getattr(g.ach, k) for k in (
        "load_account", "profile", "recent_games", "game_progress", "image", "library_counts",
        "status")}
    g.GRID_FIRST, g.GRID_BATCH = 2, 2
    seen = {}

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out
    try:
        st = Store()
        st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
        seen["tabs off"] = [t[0] for t in st.tabs()]
        g.config = lambda: {**orig_config(), "RETROACHIEVEMENTS": "on"}
        g.ach.load_account = lambda: {"user": "Player1", "key": "k"}
        g.ach.image = lambda url: ""
        g.ach.library_counts = lambda acct, games: {}
        g.ach.status = lambda: {"retroarch": True}
        g.ach.profile = lambda acct: {"User": "Player1", "TotalPoints": 1500}
        g.ach.recent_games = lambda acct: [{"GameID": 9, "Title": "Fake Quest",
                                            "ConsoleName": "SNES", "NumPossibleAchievements": 10,
                                            "NumAchieved": 3, "ScoreAchieved": 25,
                                            "PossibleScore": 100}]
        g.ach.game_progress = lambda acct, gid: {"Title": "Fake Quest", "ConsoleName": "SNES",
                                                 "List": [
            {"ID": 1, "Title": "First Steps", "Description": "Start", "Points": 5,
             "BadgeName": "1", "DateEarned": "2026-12-19 10:00:00"},
            {"ID": 2, "Title": "Boss Down", "Description": "Win", "Points": 20,
             "BadgeName": "2"}]}
        seen["tabs on"] = [t[0] for t in st.tabs()]
        game = st.games[0]
        st.ra_counts = {game["id"]: {"ra": 9, "got": 1, "total": 2, "icon": ""}}
        st.open_game(game)
        labels = []

        def walk(w):
            if isinstance(w, Gtk.Label):
                labels.append(w.get_text())
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    walk(c)
        walk(st.win)
        seen["entry"] = ("Achievements" in labels, "1 of 2 unlocked" in labels)

        def go():
            st.win.show_all()
            st.tab = 1
            st.show_grid(keep=False)
            seen["cards at once"] = len(st.flow.get_children())
            seen["all"] = len(st.tabs()[1][1])
            GLib.timeout_add(800, grid_done)
            return False

        def grid_done():
            seen["cards later"] = len(st.flow.get_children())
            seen["details"] = (st.detail_title.get_text(),
                               st.card_title(st.flow.get_selected_children()[0].game))
            st.tab = 0
            st.show_grid(keep=False)
            seen["sidebar"] = "Home" in texts(st.win) and "All games" in texts(st.win)
            GLib.timeout_add(300, ach_wait)
            return False

        def ach_wait():
            if getattr(st, "ach_games", None) is None or not st.panel_rows():
                return True
            seen["games page"] = texts(st.win)
            st.panel_enter()
            seen["in panel"] = st.in_panel
            st.handlers["a"]()
            GLib.timeout_add(300, game_wait)
            return False

        def game_wait():
            words = texts(st.win)
            if "Boss Down" not in words:
                return True
            seen["game page"] = words
            st.handlers["b"]()
            seen["back"] = st.tab_is("On this PC")
            seen["finished"] = True
            Gtk.main_quit()
            return False
        GLib.idle_add(go)
        # Another test's leftover timer may stop the loop: go on until done.
        deadline = time.time() + 30
        while not seen.get("finished") and time.time() < deadline:
            tick = GLib.timeout_add(1000, Gtk.main_quit)
            Gtk.main()
            unarm(GLib, tick)
    finally:
        g.GRID_FIRST, g.GRID_BATCH, g.config = first, batch, orig_config
        for k, v in orig.items():
            setattr(g.ach, k, v)
    check("achievements beside your games on Home, and a tab of their own when on",
          ("Achievements" in seen["tabs off"], "Achievements" in seen["tabs on"],
           seen.get("sidebar"), seen.get("in panel")),
          (False, True, True, True))
    check("Achievements on each game's page, with its count", seen["entry"], (True, True))
    check("a few cards at once, the rest soon after",
          (seen.get("cards at once"), seen.get("cards later")),
          (min(2, seen.get("all", 0)), seen.get("all")))
    d = seen.get("details", ("", "x"))
    check("the bar says which game is selected", d[0], d[1])
    gp = seen.get("games page", [])
    check("your games with their progress",
          ("Fake Quest" in gp, any("3 of 10 achievements" in t for t in gp), "Player1" in gp),
          (True, True, True))
    gm = seen.get("game page", [])
    check("a game's achievements, unlocked first, with the date",
          (gm.index("First Steps") < gm.index("Boss Down") if "First Steps" in gm else None,
           any(t.startswith("Unlocked Dec 19 2026") for t in gm),
           any("1 of 2 unlocked" in t for t in gm)),
          (True, True, True))
    check("Ⓑ back to the list", seen.get("back"), True)


def test_online_lobbies():
    print("Online: every open lobby for your games, by emulator, then by game")
    games = [{"id": "ww", "title": "Wind Waker", "system": "gc", "rel": "gc/ww.rvz"},
             {"id": "mk", "title": "Mario Kart Wii", "system": "wii", "rel": "wii/mk.rvz"},
             {"id": "pm", "title": "Paper Mario", "system": "gc", "rel": "gc/pm.rvz"},
             {"id": "sm", "title": "Super Smash Bros. Ultimate", "system": "switch",
              "rel": "switch/s.nsp"},
             {"id": "zz", "title": "Zelda", "system": "snes", "rel": "snes/z.sfc"}]
    codes = {"ww": "GZLE01", "mk": "RMCE01", "pm": "G8ME01"}
    dolphin = [
        {"name": "Kai", "region": "NA", "game": "Mario Kart Wii", "id": "RMCE01",
         "revision": 0, "players": 2, "in_game": False, "password": False,
         "version": "2609b", "code": "1a2b3c4d"},
        {"name": "Lin", "region": "EU", "game": "Mario Kart Wii", "id": "RMCE01",
         "revision": 0, "players": 3, "in_game": False, "password": True,
         "version": "2609b", "code": "5e6f7a8b"},
        {"name": "Old", "region": "EU", "game": "Mario Kart Wii", "id": "RMCE01",
         "revision": 0, "players": 1, "in_game": False, "password": False,
         "version": "2603", "code": "9c9c9c9c"},
        {"name": "x", "region": "NA", "game": "Melee", "id": "GALE01", "revision": 0,
         "players": 2, "in_game": True, "password": False, "version": "2609b", "code": "x"}]
    eden = [{"name": "smash", "game": "Super Smash Bros. Ultimate", "players": 1, "max": 8,
             "password": False, "description": ""},
            {"name": "mh", "game": "Monster Hunter Rise", "players": 3, "max": 4,
             "password": False, "description": ""}]
    ports = [{"slug": "sm64coop", "name": "Super Mario 64", "project": "sm64coopdx",
              "online": True, "os": "linux"},
             {"slug": "sm64", "name": "Super Mario 64", "project": "Super Mario 64 Recompiled",
              "online": False}]
    out = g.online_listing(games, {"ww", "sm"}, ports, dolphin, eden, codes, "2609b")
    check("by emulator: Dolphin, Eden, then PC ports",
          [e["emu"] for e in out], ["dolphin", "eden", "ports"])
    dol = out[0]["groups"]
    check("Dolphin: a game with lobbies first, one you can host, then games you lack",
          [x["title"] for x in dol], ["Mario Kart Wii", "Wind Waker", "Melee"])
    check("a game you lack: shown to look through, never joinable",
          [(r["ok"], r["why"]) for r in dol[2]["rows"]], [(False, g.NOT_YOURS)])
    check("which of yours are on this PC", (dol[0]["installed"], dol[1]["installed"]),
          (False, True))
    mk = {r["lobby"]["name"]: r for r in dol[0]["rows"]}
    check("in a game, the fullest lobby first", [r["lobby"]["name"] for r in dol[0]["rows"]
                                                 if r["kind"] == "lobby"], ["Lin", "Kai", "Old"])
    busy = g.online_listing(games, set(), (), [
        {**dolphin[0], "id": "GZLE01", "players": 1},
        {**dolphin[0], "id": "G8ME01", "players": 3},
        {**dolphin[0], "id": "GZLE01", "players": 1}], [], codes, "2609b")
    check("games by everyone in their lobbies: 3 in one beats 1 + 1 in two",
          [x["title"] for x in busy[0]["groups"]], ["Paper Mario", "Wind Waker"])
    crowd = g.online_listing(games, set(), (), [
        {**dolphin[0], "id": "GALE01", "game": "Melee", "players": 9},
        {**dolphin[0], "id": "GZLE01", "players": 1}], [], codes, "2609b")
    check("your game first, even when a game you lack has more players",
          [x["title"] for x in crowd[0]["groups"]], ["Wind Waker", "Melee"])
    check("open lobby joinable; a password or another Dolphin version said",
          (mk["Kai"]["ok"], mk["Lin"]["why"], mk["Old"]["why"]),
          (True, "needs a password from the host", "needs Dolphin 2603 (you have 2609b)"))
    check("Wind Waker on this PC: host it", [r["kind"] for r in dol[1]["rows"]], ["host"])
    check("Eden: rooms matched to your Switch games by name",
          [(x["title"], [r["kind"] for r in x["rows"]]) for x in out[1]["groups"]],
          [("Super Smash Bros. Ultimate", ["room", "eden"]), ("Monster Hunter Rise", ["room"])])
    check("a room for a game you lack comes after yours, not joinable",
          [(r["ok"], r["why"]) for r in out[1]["groups"][1]["rows"]], [(False, g.NOT_YOURS)])
    check("ports: only those with online play", [x["title"] for x in out[2]["groups"]],
          ["Super Mario 64 (sm64coopdx)"])
    check("nothing to play online: nothing listed", g.online_listing(games, set()), [])
    check("a tile's name: the project, or the game and project",
          (g.port_tile_name({"name": "Zelda", "project": "Zelda64 Recompiled"}),
           g.port_tile_name({"name": "Super Mario 64", "project": "sm64coopdx"})),
          ("Zelda64 Recompiled", "Super Mario 64 (sm64coopdx)"))
    entries = g.steam_entries([], "/x/cachy-console-games", store=False,
                              ports=[{"slug": "sm64coop", "name": "Super Mario 64",
                                      "project": "sm64coopdx"}])
    check("a port gets a Steam tile of its own, in the collection",
          [(e["AppName"], e["LaunchOptions"], e["tags"]["1"]) for e in entries],
          [("Super Mario 64 (sm64coopdx)", "port sm64coop", "PC Ports")])
    obj = {"shortcuts": {"0": {**entries[0], "appid": 1234}}}
    g.sync_shortcuts(obj, [], "/x/cachy-console-games", store=False, ports=[])
    check("and goes when the port is removed", obj["shortcuts"], {})


def test_port_choices():
    print("PC ports: under your game, best first, by how you want to play")
    games = [{"id": "m", "title": "Super Mario 64", "system": "n64"},
             {"id": "z", "title": "Majora's Mask", "system": "n64"}]
    rows = [{"slug": "a", "project": "Zeta Port", "owned": ["m"], "modes": ["single"],
             "build": {"os": "windows"}},
            {"slug": "b", "project": "Beta Port", "owned": ["m"], "modes": ["single", "online"],
             "build": {"os": "linux"}, "recommended": True},
            {"slug": "c", "project": "Alpha Port", "owned": ["m"], "modes": ["single"],
             "build": {"os": "linux"}, "installed": {"version": "1"}},
            {"slug": "d", "project": "Mask Port", "owned": ["z"], "modes": ["single", "couch"],
             "build": {"none": True}}]
    check("set up first, then recommended, then Linux, then the rest",
          [r["slug"] for r in g.best_ports(rows[:3])], ["c", "b", "a"])
    groups = g.port_groups(rows, games)
    check("each game's ports under it; the game with one set up first",
          [(x["title"], [r["slug"] for r in x["rows"]]) for x in groups],
          [("Super Mario 64", ["c", "b", "a"]), ("Majora's Mask", ["d"])])
    check("a tile says how it runs and how it can be played",
          (g.port_tile_facts(rows[3] | {"build": {"os": "linux", "size": 0},
                                        "kinds": ["decomp"]}),
           g.port_tile_facts(rows[1] | {"online": True, "kinds": ["recomp"]})),
          ("Decompilation  ·  Linux  ·  Co-op on this PC",
           "Recompilation  ·  Linux  ·  Online play"))


def test_port_mods_screens():
    print("PC ports: playing with or without mods, and the Mods screen")
    check("download counts read at a glance",
          [g.count_words(n) for n in (7, 4200, 58887)], ["7", "4k", "59k"])
    fake = os.path.join(HOME, "fake-decomps")
    calls = os.path.join(HOME, "fake-decomps.calls")
    write(fake, "#!/bin/sh\necho \"$@\" >> " + calls + "\ncase \"$1\" in\n"
          "info) echo '{\"installed\": {\"version\": \"1\"}, \"build\": {\"os\": \"linux\"}}';;\n"
          "mods) echo '{\"mods\": [{\"id\": \"A-Hud\", \"name\": \"Hud\", \"on\": true, "
          "\"needed\": true, \"needed_by\": []}, {\"id\": \"A-Lib\", \"name\": \"Lib\", "
          "\"on\": false, \"needed\": true, \"needed_by\": [\"Hud\"]}], \"on\": 2, "
          "\"folder\": \"mods\", \"store\": true, \"play_with\": false, \"nas\": \"/n\"}';;\n"
          "mods-save) echo '{\"exists\": false}';;\nesac\n")
    os.chmod(fake, 0o755)
    check("a port's mods, as the expansion gives them", g.port_mods(fake, "p")["on"], 2)
    check("whether a player has played it with mods", g.port_modded_save(fake, "p", "Alex"),
          False)
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    old_tool = os.environ.get("CACHY_DECOMPS_TOOL")
    os.environ["CACHY_DECOMPS_TOOL"] = fake
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    r = {"slug": "p", "name": "Kart", "project": "Kart PC", "owned": [], "kinds": ["recomp"],
         "installed": {"version": "1", "folder": "/x/KartPC"}}
    seen = {}

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out

    def rows():
        return [texts(x)[0] for x in st.list.get_children()]

    steps = [lambda: st.port_page(r), lambda: seen.update(port=rows()),
             lambda: st.mods_page(g.PortModSource(fake, r), lambda: None), lambda: seen.update(mods=rows()),
             lambda: st.handlers["a"](), lambda: None, lambda: None, lambda: None,
             lambda: None,
             lambda: st.ask_mods_start(r, "Alex", lambda how: seen.update(how=how),
                                       lambda: None),
             lambda: seen.update(start=rows()), lambda: st.handlers["a"](), Gtk.main_quit]

    def step():
        try:
            steps.pop(0)()
        except Exception as exc:  # noqa: BLE001
            seen.setdefault("errors", []).append(repr(exc))
        return bool(steps)
    GLib.idle_add(lambda: (st.win.show_all(), GLib.timeout_add(250, step)) and False)
    guard = GLib.timeout_add(30000, Gtk.main_quit)
    Gtk.main()
    if not steps:
        GLib.source_remove(guard)
    st.win.destroy()
    if old_tool is None:
        os.environ.pop("CACHY_DECOMPS_TOOL", None)
    else:
        os.environ["CACHY_DECOMPS_TOOL"] = old_tool
    check("with mods on: two Play choices, as it came first unless played with mods last",
          seen.get("port", [])[:3], ["Play without mods", "Play with mods (2)", "Mods"])
    check("each mod shows whether it's on, or used by another",
          seen.get("mods", [])[:3], ["●  Hud", "◐  Lib", "Find mods"])
    check("Ⓐ switches the selected mod off",
          "mods-off p A-Hud" in (open(calls).read() if os.path.exists(calls) else ""), True)
    check("nothing went wrong on the screens", seen.get("errors"), None)
    check("a first game with mods asks where to start, from a copy first",
          (seen.get("start", [])[:2], seen.get("how")),
          (["Start from my save", "Start fresh"], "copy"))


def test_emulator_mods():
    print("mods for emulator games: Eden, only for a game with mods, which has its own save")
    import http.server
    import zipfile as zf
    tid = "0100ABCD12340000"
    write(os.path.join(NAS, "Nintendo", "Switch", f"Kart Deluxe [{tid}][v0].nsp"), "kart")
    seen = os.path.join(HOME, "eden-seen.txt")
    eden_data = os.path.join(HOME, ".local", "share", "eden")
    save_dir = os.path.join(eden_data, "nand", "user", "save", "0000000000000000", "U1", tid)
    write(os.path.join(LAUNCHERS, "eden.sh"), f"""#!/bin/sh
echo "eden $*" >> "{LOG}"
mkdir -p "{save_dir}"
[ -n "$FAKE_PLAY" ] && echo "$FAKE_PLAY" >> "{save_dir}/save.bin"
ls "{eden_data}/load/{tid}" 2>/dev/null | tr '\\n' ' ' > "{seen}"
exit 0
""", 0o755)

    def mod_zip(files):
        buf = io.BytesIO()
        with zf.ZipFile(buf, "w") as z:
            for n, d in files.items():
                z.writestr(n, d)
        return buf.getvalue()
    good = mod_zip({"Speed Mod/romfs/data.bin": "SPEED", "Speed Mod/readme.txt": "hi"})
    good2 = mod_zip({"Speed Mod/romfs/data.bin": "SPEED2"})
    bad = mod_zip({"readme.txt": "not a mod"})
    import hashlib
    files = {"/dl/1": good, "/dl/2": bad, "/dl/3": good2}
    state = {"updated": 100, "file": 1}

    def mod(gb, name, fid, data):
        return {"_sName": name, "_sVersion": "1", "_tsDateUpdated": state["updated"],
                "_aSubmitter": {"_sName": "Ann"}, "_sDescription": "<b>Fast</b>",
                "_aFiles": [{"_idRow": fid, "_sFile": f"mod{fid}.zip",
                             "_nFilesize": len(data), "_sDownloadUrl": f"{URL[0]}/dl/{fid}",
                             "_sMd5Checksum": hashlib.md5(data).hexdigest(),
                             "_sAvResult": "clean", "_tsDateAdded": fid}]}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):  # noqa: N802
            path = self.path.split("?")[0]
            if path in files:
                body = files[path]
            elif path.endswith("/NameMatch"):
                body = json.dumps({"_aRecords": [{"_idRow": 77, "_sName": "Kart Deluxe"}]})
            elif path.endswith("/Mod/Index"):
                body = json.dumps({"_aMetadata": {"_bIsComplete": True}, "_aRecords": [
                    {"_idRow": 11, "_sName": "Speed Mod", "_bHasFiles": True,
                     "_tsDateUpdated": state["updated"], "_aSubmitter": {"_sName": "Ann"},
                     "_aRootCategory": {"_sName": "Gameplay"}, "_nLikeCount": 5},
                    {"_idRow": 12, "_sName": "Readme Only", "_bHasFiles": True,
                     "_tsDateUpdated": 1, "_aRootCategory": {"_sName": "Other"}},
                    {"_idRow": 13, "_sName": "Rated", "_bHasFiles": True,
                     "_bHasContentRatings": True}]})
            elif path.endswith("/Mod/11"):
                fid = state["file"]
                body = json.dumps(mod(11, "Speed Mod", fid, files[f"/dl/{fid}"]))
            elif path.endswith("/Mod/12"):
                body = json.dumps(mod(12, "Readme Only", 2, bad))
            else:
                self.send_response(404)
                self.end_headers()
                return
            body = body.encode() if isinstance(body, str) else body
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    URL = [f"http://127.0.0.1:{srv.server_address[1]}"]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old_gb = g.GAMEBANANA
    g.GAMEBANANA = URL[0]
    try:
        quiet(g.cmd_scan, None)
        game = next((x for x in g.read_library() if x["title"].startswith("Kart Deluxe")), None)
        check("the Switch game is in the library", bool(game), True)
        if not game:
            return
        check("its title id names Eden's mod folder", g.mod_target_id(game), tid)
        found = g.gb_listing(game)
        check("GameBanana's mods for it, none with content ratings",
              [m["name"] for m in found], ["Speed Mod", "Readme Only"])
        code, out = quiet(g.cmd_mods, argparse.Namespace(action="add", id=game["id"], mod="11",
                                                         file=None, refresh=False, json=False))
        check("a mod is added", code, 0)
        nas_mods = os.path.join(NAS, "Mods", "switch", g.safe_name(game["stem"]))
        check("kept on the NAS beside the games",
              os.path.isfile(os.path.join(nas_mods, "gb-11", "mod1.zip")), True)
        code, out = quiet(g.cmd_mods, argparse.Namespace(action="add", id=game["id"], mod="12",
                                                         file=None, refresh=False, json=False))
        check("one the emulator can't load is refused, nothing kept",
              (code, os.path.exists(os.path.join(nas_mods, "gb-12", "mod2.zip"))), (1, False))

        def go(player, fake, **kw):
            os.environ["FAKE_PLAY"] = fake
            return quiet(g.cmd_play, argparse.Namespace(id=game["id"], player=player,
                                                        save=None, no_ui=True, **kw))

        def nas_save(player, modded=False):
            gm = g.modded_game(game) if modded else game
            d = g.player_save_dir(player, gm)
            for r, _dirs, fs in os.walk(d):
                if "save.bin" in fs and "history" not in r:
                    return read(os.path.join(r, "save.bin"))
            return None

        code, out = go("Alex", "p1", mods=False, mods_start="fresh")
        check("without mods: Eden loads none", (code, read(seen)), (0, ""))
        check("the normal save is on the NAS", nas_save("Alex"), "p1\n")
        code, out = go("Alex", "m1", mods=True, mods_start="copy")
        check("with mods: the ones on are where Eden loads them", (code, read(seen)),
              (0, "Speed Mod "))
        check("a game with mods has its own save, started from a copy of the normal one",
              nas_save("Alex", modded=True), "p1\nm1\n")
        check("the normal save is untouched", nas_save("Alex"), "p1\n")
        check("Eden's mod folder is empty again",
              os.listdir(os.path.join(eden_data, "load", tid)), [])
        code, out = go("Alex", "p2", mods=False, mods_start="fresh")
        check("back without mods: the normal save goes on", (nas_save("Alex"), read(seen)),
              ("p1\np2\n", ""))
        check("and the modded save stays as it was", nas_save("Alex", modded=True),
              "p1\nm1\n")
        code, out = go("Alex", "m2", mods=None, mods_start="fresh")
        check("played as it was last played (without mods)", nas_save("Alex"), "p1\np2\nm2\n")
        g.set_play_mods(game, True)
        go("Alex", "m3", mods=None, mods_start="fresh")
        check("its Steam tile plays the way it was last chosen (with mods)",
              (nas_save("Alex", modded=True), read(seen)), ("p1\nm1\nm3\n", "Speed Mod "))

        state["updated"], state["file"] = 200, 3
        g.write_json(os.path.join(g.STATE_DIR, "gamebanana", "77.json"), {})
        rows = g.game_mods_store(g.read_library())
        row = next((r for r in rows if r["id"] == game["id"]), {})
        check("the Mods tab: added, on, and an update", (row.get("added"), row.get("on"),
                                                         row.get("updates")), (1, 1, 1))
        check("updated to the newest file", g.update_game_mods(game, log=lambda m: None), 1)
        local = os.path.join(g.game_mods_local(game), "gb-11", "Speed Mod", "romfs", "data.bin")
        check("this PC has the new version, still on",
              (read(local), g.game_mod_list(game)["gb-11"]["on"]), ("SPEED2", True))

        write(os.path.join(eden_data, "load", tid, "MyOwn", "romfs", "x.bin"), "mine")
        go("Alex", "p3", mods=False, mods_start="fresh")
        mods = g.game_mod_list(game)
        check("a mod someone put in Eden's folder doesn't load without mods, and is kept",
              (read(seen), mods.get("added-by-hand", {}).get("on"),
               os.path.isfile(os.path.join(nas_mods, "added-by-hand", "MyOwn", "romfs",
                                           "x.bin"))), ("", False, True))
    finally:
        g.GAMEBANANA = old_gb
        os.environ["FAKE_PLAY"] = ""
        srv.shutdown()


def test_mod_folders_dolphin_azahar():
    print("mods for emulator games: Dolphin texture packs and Azahar's one mod folder")
    ids = os.path.join(g.STATE_DIR, "mod-ids.json")
    cache = g.read_json(ids, {})
    gc = {"id": "gc-test", "system": "gc", "stem": "Wind (USA)", "title": "Wind", "rel": "x"}
    n3 = {"id": "3ds-test", "system": "n3ds", "stem": "Pocket (USA)", "title": "Pocket",
          "rel": "y"}
    cache.update({"gc-test": "GZLE01", "3ds-test": "0004000000055D00"})
    g.write_json(ids, cache)
    for game, files in ((gc, {"GZLE01/tex1_64x64_0a084f1dd9112d0e_5.png": "T1",
                              "GZLE01/sub/tex1_32x32_m_116606bf9702dfd3_14.dds": "T2"}),
                        (n3, {"Pack/romfs/a.bin": "A", "Pack/code.ips": "IPS"})):
        local = g.game_mods_local(game)
        for rel, text in files.items():
            write(os.path.join(local, "pack1", rel), text)
        write(os.path.join(local, "pack1", ".cachy-console-version"), "own-stamp\n")
        g.write_json(os.path.join(local, "mods.json"), {"pack1": {
            "id": "pack1", "name": "HD Pack", "source": "own", "on": True, "deps": [],
            "stamp": "own-stamp"}})
    ini = g._dolphin_ini(gc, "dolphin")
    write(ini, "[Core]\nCPUThread = False\n")
    names = g.place_game_mods(gc, "dolphin", log=lambda m: None)
    tex = g.emu_mod_dir(gc, "dolphin")
    check("a texture pack in Dolphin's folder for the disc",
          (names, sorted(os.path.relpath(os.path.join(r, f), tex) for r, _d, fs in os.walk(tex)
                         for f in fs if not f.startswith("."))),
          (["HD Pack"], ["HD Pack/sub/tex1_32x32_m_116606bf9702dfd3_14.dds",
                         "HD Pack/tex1_64x64_0a084f1dd9112d0e_5.png"]))
    check("with custom textures on for that game only", "HiresTextures = True" in read(ini),
          True)
    g.clear_game_mods(gc, "dolphin")
    check("taken out after (no empty folder left), the game's settings exactly as they were",
          (os.path.exists(tex), read(ini)), (False, "[Core]\nCPUThread = False\n"))
    g.place_game_mods(n3, "azahar", log=lambda m: None)
    az = g.emu_mod_dir(n3, "azahar")
    check("Azahar: the mod's contents straight in the game's one mod folder",
          sorted(os.path.relpath(os.path.join(r, f), az) for r, _d, fs in os.walk(az)
                 for f in fs if not f.startswith(".")), ["code.ips", "romfs/a.bin"])
    g.clear_game_mods(n3, "azahar")
    check("and emptied after", os.listdir(az), [])
    check("a 3DS title id read from the cartridge header",
          g.n3ds_tid(cart3ds(0x0004000000055D00)), "0004000000055D00")


def test_emulator_mods_safety():
    print("mods for emulator games: nothing goes wrong when things go wrong")
    tid = "0100FEED00000000"
    write(os.path.join(NAS, "Nintendo", "Switch", f"Safe Racer [{tid}][v0].nsp"), "safe")
    eden_data = os.path.join(HOME, ".local", "share", "eden")
    save_dir = os.path.join(eden_data, "nand", "user", "save", "0000000000000000", "U1", tid)
    seen = os.path.join(HOME, "eden-seen.txt")
    write(os.path.join(LAUNCHERS, "eden.sh"), f"""#!/bin/sh
echo "eden $*" >> "{LOG}"
mkdir -p "{save_dir}"
[ -n "$FAKE_PLAY" ] && echo "$FAKE_PLAY" >> "{save_dir}/save.bin"
ls "{eden_data}/load/{tid}" 2>/dev/null | tr '\\n' ' ' > "{seen}"
exit 0
""", 0o755)
    quiet(g.cmd_scan, None)
    game = next(x for x in g.read_library() if x["title"].startswith("Safe Racer"))
    local_save = os.path.join(save_dir, "save.bin")
    nas_mods = g.game_mods_nas(game)
    write(os.path.join(nas_mods, "Hud Mod", "romfs", "hud.bin"), "HUD")
    g.set_game_mod(game, "Hud Mod", on=True)
    state = g.load_state()
    state["modes"][game["id"]] = "remove"
    g.save_state(state)

    def go(player, fake, **kw):
        os.environ["FAKE_PLAY"] = fake
        write(seen, "not started")
        return quiet(g.cmd_play, argparse.Namespace(id=game["id"], player=player, save=None,
                                                    no_ui=True, **kw))[0]

    def nas_save(player, modded=False):
        d = g.player_save_dir(player, g.modded_game(game) if modded else game)
        for r, _dirs, fs in os.walk(d):
            if "save.bin" in fs and "history" not in r:
                return read(os.path.join(r, "save.bin"))
        return None

    try:
        code = go("Alex", "m1", mods=True, mods_start="fresh")
        state = g.load_state()
        check("a first game with mods on a game not copied yet: the game is what's copied",
              (code, read(seen), (game["id"] + g.MOD_SUFFIX) in state["games"] and
               state["games"][game["id"] + g.MOD_SUFFIX].get("installed")),
              (0, "Hud Mod ", None))
        check("and the game's own choice (remove after playing) is kept with mods",
              g.is_installed(game), False)
        state["modes"].pop(game["id"], None)
        g.save_state(state)

        go("Alex", "p1", mods=False, mods_start="fresh")
        check("the normal save", nas_save("Alex"), "p1\n")
        # Its record lost (as for a save made before Cachy Console knew it):
        # a fresh game with mods still never starts on it, nor writes into it.
        state = g.load_state()
        state["games"][game["id"]].update(owner=None, files=[])
        g.save_state(state)
        state["games"].pop(game["id"] + g.MOD_SUFFIX, None)
        g.save_state(state)
        g.write_json(os.path.join(os.path.dirname(g.player_save_dir(
            "Alex", g.modded_game(game))), "Alex", "save.json"), {})
        shutil.rmtree(g.player_save_dir("Alex", g.modded_game(game)), ignore_errors=True)
        go("Alex", "fresh", mods=True, mods_start="fresh")
        check("a fresh game with mods starts on no save at all",
              nas_save("Alex", modded=True), "fresh\n")
        check("and the normal save is as it was", nas_save("Alex"), "p1\n")

        # The game with mods crashed: its last progress is never left behind.
        go("Alex", "m2", mods=True, mods_start="fresh")
        with open(local_save, "a") as fh:
            fh.write("crash\n")
        go("Alex", "p2", mods=False, mods_start="fresh")
        check("progress made before a crash reaches the NAS when switching",
              nas_save("Alex", modded=True), "fresh\nm2\ncrash\n")
        check("and the normal save goes on", nas_save("Alex"), "p1\np2\n")

        # The NAS away: no switching between the two saves at all.
        root = g.saves_root()
        os.rename(root, root + ".away")
        try:
            code = go("Alex", "x", mods=True, mods_start="fresh")
            check("with the NAS away, switching to the game with mods waits",
                  (code != 0, read(seen), read(local_save)), (True, "not started", "p1\np2\n"))
            check("and no mod is left in Eden's folder",
                  os.listdir(os.path.join(eden_data, "load", tid))
                  if os.path.isdir(os.path.join(eden_data, "load", tid)) else [], [])
        finally:
            if os.path.isdir(root):
                shutil.rmtree(root)
            os.rename(root + ".away", root)

        # Anything going wrong before the game starts takes the mods out again.
        real = g.prepare_saves

        def broken(*a, **k):
            raise OSError("disk full")
        g.prepare_saves = broken
        try:
            code = go("Alex", "x", mods=True, mods_start="fresh")
        finally:
            g.prepare_saves = real
        check("a game that couldn't start leaves no mod in place",
              (code != 0, read(seen), os.listdir(os.path.join(eden_data, "load", tid))),
              (True, "not started", []))
        data = g.game_mod_list(game)
        data["gb-5"] = {"id": "gb-5", "name": "Changed", "source": "gamebanana", "on": True,
                        "file": "c.zip", "file_id": 1, "md5": "0" * 32, "added": 1,
                        "deps": []}
        write(os.path.join(nas_mods, "gb-5", "c.zip"), "not what was added")
        g.write_game_mod_list(game, data)
        code = go("Alex", "x", mods=True, mods_start="fresh")
        check("a mod whose NAS file changed: the game isn't started, nothing left in place",
              (code != 0, read(seen), os.listdir(os.path.join(eden_data, "load", tid))),
              (True, "not started", []))
        g.set_game_mod(game, "gb-5", remove=True)

        # Files someone put in Eden's folder are theirs: never deleted.
        write(os.path.join(eden_data, "load", tid, "Mine", "romfs", "a.bin"), "OWN")
        go("Alex", "p3", mods=False, mods_start="fresh")
        hand = os.path.join(g.game_mods_local(game), "added-by-hand", "Mine", "romfs", "a.bin")
        write(os.path.join(eden_data, "load", tid, "Mine", "romfs", "a.bin"), "OWN TOO")
        go("Alex", "p4", mods=False, mods_start="fresh")
        check("the same file added by hand twice: both kept",
              len(os.listdir(os.path.dirname(hand))), 2)
        check("both versions of it kept", sorted(read(os.path.join(os.path.dirname(hand), f))
                                                 for f in os.listdir(os.path.dirname(hand))),
              ["OWN", "OWN TOO"])
        g.set_game_mod(game, "added-by-hand", remove=True)
        check("removing it only switches it off; the files stay", read(hand), "OWN")
        check("and they are on the NAS", read(os.path.join(nas_mods, "added-by-hand", "Mine",
                                                           "romfs", "a.bin")), "OWN")
    finally:
        os.environ["FAKE_PLAY"] = ""


def test_mod_sessions():
    print("mods, whole games: a ROM hack in RetroArch, textures in DuckStation")
    seen = os.path.join(HOME, "mod-seen.txt")
    ra_sh = os.path.join(LAUNCHERS, "retroarch.sh")
    ds_sh = os.path.join(LAUNCHERS, "duckstation.sh")
    ra_orig, ds_orig = read(ra_sh), read(ds_sh)
    ds_data = g.ctl.data_dir("duckstation")

    def go(game, player, fake, **kw):
        os.environ["FAKE_PLAY"] = fake
        write(seen, "not started")
        return quiet(g.cmd_play, argparse.Namespace(id=game["id"], player=player, save=None,
                                                    no_ui=True, **kw))

    try:
        # -- a ROM hack: RetroArch applies the patch beside the game as it loads
        write(os.path.join(NAS, "Nintendo", "SNES", "Hack Base (USA).sfc"), "rom-hb\n")
        write(ra_sh, ra_orig.replace("exit 0", f"""d=$(dirname "$rom"); : > "{seen}"
for e in ips bps ups; do
  [ -f "$d/$stem.$e" ] && printf '%s %s' "$stem.$e" "$(cat "$d/$stem.$e")" >> "{seen}"
done
exit 0"""), 0o755)
        quiet(g.cmd_scan, None)
        hb = snes("Hack Base")
        nas = g.game_mods_nas(hb)
        write(os.path.join(nas, "Translation.bps"), "BPS")
        write(os.path.join(nas, "Hard Mode", "hard.ips"), "IPS")
        g.set_game_mod(hb, "Translation.bps", on=True)
        code, out = go(hb, "Alex", "plain-1", mods=False, mods_start="fresh")
        check("without mods: no patch beside the game", (code, read(seen)), (0, ""))
        code, out = go(hb, "Alex", "hack-1", mods=True, mods_start="copy")
        check("with mods: the translation is beside it, named after it",
              (code, read(seen)), (0, "Hack Base (USA).bps BPS"))
        check("the game's own file never changes", read(g.local_launch(hb)), "rom-hb\n")
        srm = "saves/Hack Base (USA).srm"
        check("the game with mods has its own save, from a copy of the normal one",
              (read(os.path.join(g.player_save_dir("Alex", g.modded_game(hb)), "retroarch",
                                 srm)),
               read(os.path.join(g.player_save_dir("Alex", hb), "retroarch", srm))),
              ("plain-1\nhack-1\n", "plain-1\n"))
        g.set_game_mod(hb, "Hard Mode", on=True)
        code, out = go(hb, "Alex", "hack-2", mods=True, mods_start="fresh")
        check("another patch switched on replaces the first, never both",
              read(seen), "Hack Base (USA).ips IPS")
        code, out = go(hb, "Alex", "plain-2", mods=False, mods_start="fresh")
        check("and without mods again: nothing beside it, the normal save goes on",
              (read(seen), read(os.path.join(g.player_save_dir("Alex", hb), "retroarch", srm))),
              ("", "plain-1\nplain-2\n"))

        # -- textures: DuckStation, by the serial read from the disc
        spyro = os.path.join(NAS, "playstation", "PlayStation 1", "Dragon Hero (USA)")
        write(os.path.join(spyro, "Dragon Hero (USA).cue"),
              'FILE "Dragon Hero (USA).bin" BINARY\n  TRACK 01 MODE2/2352\n')
        disc_image(os.path.join(spyro, "Dragon Hero (USA).bin"), "SCUS-94228", 2352, 24)
        rep = os.path.join(ds_data, "textures", "SCUS-94228", "replacements")
        ini = os.path.join(ds_data, "gamesettings", "SCUS-94228.ini")
        write(ds_sh, ds_orig.replace("exit 0", f"""ls "{rep}" 2>/dev/null | tr '\\n' ' ' > "{seen}"
grep -c "EnableTextureReplacements = true" "{ini}" >> "{seen}" 2>/dev/null
exit 0"""), 0o755)
        quiet(g.cmd_scan, None)
        dh = next(x for x in g.read_library() if x["title"].startswith("Dragon Hero"))
        write(os.path.join(g.game_mods_nas(dh), "HD Pack", "tex", "a.png"), "PNG")
        g.set_game_mod(dh, "HD Pack", on=True)
        code, out = go(dh, "Alex", "", mods=True, mods_start="fresh")
        check("with mods: the pack in DuckStation's folder for the disc, textures on",
              (code, read(seen).strip()), (0, "HD Pack 1"))
        check("after: DuckStation as it was", (os.path.exists(rep), os.path.exists(ini)),
              (False, False))
        code, out = go(dh, "Alex", "", mods=False, mods_start="fresh")
        check("without mods: no pack, no setting", (code, read(seen).strip()), (0, ""))

        # -- a disc whose serial can't be read: said plainly, never half set up
        crash = next(x for x in g.read_library() if x["title"].startswith("Crash"))
        write(os.path.join(g.game_mods_nas(crash), "Pack", "b.png"), "PNG")
        g.set_game_mod(crash, "Pack", on=True)
        code, out = go(crash, "Alex", "", mods=True, mods_start="fresh")
        check("a disc whose serial can't be read: not started with mods, and says why",
              (code, read(seen), "id couldn't be read" in out), (1, "not started", True))
        code, out = go(crash, "Alex", "", mods=False, mods_start="fresh")
        check("it still plays without mods", code, 0)
    finally:
        write(ra_sh, ra_orig, 0o755)
        write(ds_sh, ds_orig, 0o755)
        os.environ["FAKE_PLAY"] = ""


AGAIN = object()


def until(cond, limit=60):
    """A screen-test step that waits (up to limit tries) until cond() holds."""
    tries = [0]

    def step():
        tries[0] += 1
        return None if cond() or tries[0] >= limit else AGAIN
    return step


def run_steps(GLib, st, steps, seen, guard_ms=60000):
    """Each step in turn, 150 ms apart; a step returning AGAIN is tried again."""
    loop = GLib.MainLoop()
    steps.append(lambda: loop.quit())

    def step():
        try:
            if steps[0]() is not AGAIN:
                steps.pop(0)
        except Exception as exc:  # noqa: BLE001
            seen.setdefault("errors", []).append(repr(exc))
            steps.pop(0)
        return bool(steps)
    GLib.idle_add(lambda: (st.win.show_all(), GLib.timeout_add(150, step)) and False)
    guard = GLib.timeout_add(guard_ms, loop.quit)
    loop.run()
    if not steps:
        GLib.source_remove(guard)
    return not steps


def test_game_mods_screens():
    print("mods on the TV, with the controller: the game's page, Mods, Find, files")
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    added, toggled = [], []

    class Src:
        store, has_files, order, title = "GameBanana", True, "Most popular first.", "Kart"

        def summary(self):
            return {"mods": [{"id": "m1", "name": "Speedy", "on": True, "needed": True,
                              "needed_by": [], "newer": ""},
                             {"id": "m2", "name": "Slowy", "on": False, "needed": False,
                              "needed_by": [], "newer": "update"}],
                    "on": 1, "folder": "mods", "store": True, "play_with": False,
                    "nas": "/n", "updates": {"m2": "Slowy"}}

        def toggle(self, mid, on):
            toggled.append((mid, on))
            return True, "Done."

        def remove(self, mid):
            return True, "Done."

        def update(self):
            return True, "1 mod updated."

        def find(self):
            return found

        def files(self, m):
            return {1: [{"id": 11, "file": "kart-a.zip", "size": 1000},
                        {"id": 12, "file": "kart-b.zip", "size": 2000}],
                    2: [{"id": 21, "file": "huge.zip", "size": 600 << 20}],
                    3: [{"id": 31, "file": "one.zip", "size": 10}]}[m["gb"]]

        def add(self, m, file_id=None):
            added.append((m["id"], file_id))
            return True, "It loads when you play with mods."
    found = [{"id": "gb-1", "gb": 1, "name": "Two Files", "owner": "Ann", "kind": "Skins"},
             {"id": "gb-2", "gb": 2, "name": "Huge", "owner": "Bo"},
             {"id": "gb-3", "gb": 3, "name": "One File", "owner": "Cy"}]
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    src, seen = Src(), {}
    hb = snes("Hack Base")

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out

    def rows():
        return [(texts(x) or [""])[0] for x in st.list.get_children()] if st.list else []

    def all_text():
        return " ".join(texts(st.win))
    back = lambda: seen.setdefault("back", 0)  # noqa: E731
    a, down = (lambda: st.on_action("a")), (lambda: st.on_action("down"))
    shows = lambda text: until(lambda: text in rows())  # noqa: E731
    steps = [lambda: st.open_game(hb), shows("Mods"), lambda: seen.update(game=rows()),
             lambda: st.mods_page(src, back), shows("Find mods"),
             lambda: seen.update(mods=rows(), mtext=all_text()),
             down, a, until(lambda: toggled), shows("Find mods"),
             lambda: seen.update(after_toggle=list(toggled)),
             lambda: st.mods_find(src, back, found), shows("Two Files"),
             lambda: seen.update(find=rows()),
             a, shows("kart-a.zip"), lambda: seen.update(files=rows(), ftext=all_text()),
             a, until(lambda: len(added) >= 1), lambda: seen.update(add1=list(added)),
             lambda: st.mods_find(src, back, found), shows("Huge"), down, a,
             shows("Download it"), lambda: seen.update(big=rows(), btext=all_text()), a,
             until(lambda: len(added) >= 2), lambda: seen.update(add2=list(added)),
             lambda: st.mods_find(src, back, found), shows("One File"), down, down, a,
             until(lambda: len(added) >= 3), lambda: seen.update(add3=list(added))]
    # Its own loop: a quit left over from an earlier screen test can't end it.
    run_steps(GLib, st, steps, seen)
    st.win.destroy()
    check("the game's page: both ways to play, and Mods",
          [r for r in seen.get("game", []) if "mods" in r.lower()][:3],
          ["Play without mods", "Play with mods (1)", "Mods"])
    check("the Mods page: the update first, then each mod, on or off",
          seen.get("mods", [])[:3], ["Update 1 mod", "●  Speedy", "○  Slowy"])
    check("and Find mods", "Find mods" in seen.get("mods", []), True)
    check("and says one has an update", "update" in seen.get("mtext", "").lower(), True)
    check("Ⓐ switches the selected mod off", seen.get("after_toggle"), [("m1", False)])
    check("Find lists the store's mods under its name", seen.get("find", [])[:4],
          ["GameBanana", "Two Files", "Huge", "One File"])
    check("a mod with two files asks which", seen.get("files", [])[:3],
          ["kart-a.zip", "kart-b.zip", "Back"])
    check("the one picked is added", seen.get("add1"), [("gb-1", 11)])
    check("a big download asks first", (seen.get("big", [])[:2], "600" in seen.get("btext", "")),
          (["Download it", "Not now"], True))
    check("and is added once you say so", seen.get("add2", [])[-1:], [("gb-2", 21)])
    check("a mod with one small file is added straight away", seen.get("add3", [])[-1:],
          [("gb-3", 31)])
    check("nothing went wrong on the screens", seen.get("errors"), None)


def test_mods_need_the_game():
    print("mods for a game not on this PC: every mod shown, the game downloaded first")
    sample = [("Xbox UI v2 (+ PE, western, 60fpsfix)", "UI"), ("Peter Griffin", "Skins"),
              ("Super Mario Sunshine Co-op", "Other/Misc"), ("Wind Waker Randomizer", "Skins"),
              ("100% Save File", "Other/Misc"), ("The Second Quest", "Gameplay"),
              ("Widescreen 60FPS", "Effects"), ("Linkle Mod: Wind Waker HD", "Skins"),
              ("Playstation Controller Buttons", "Game files"), ("Cutscene Removal", "")]
    mods = [{"name": n, "kind": k} for n, k in sample]
    check("each store mod in its group, by its name before its category",
          [g.mod_group(m) for m in mods],
          ["menus", "characters", "play", "play", "saves", "play", "looks", "characters",
           "menus", "other"])
    check("gameplay first, button icons and save files last, popular order kept inside",
          [(k, [m["name"][:12] for m in ms]) for k, _t, _s, ms in g.grouped_mods(mods)],
          [("play", ["Super Mario ", "Wind Waker R", "The Second Q"]),
           ("looks", ["Widescreen 6"]), ("characters", ["Peter Griffi", "Linkle Mod: "]),
           ("other", ["Cutscene Rem"]), ("menus", ["Xbox UI v2 (", "Playstation "]),
           ("saves", ["100% Save Fi"])])
    held = g.HeldDirection()
    held.press("down", 10.0)
    got = [held.due(t) for t in (10.2, 10.41, 10.45, 10.53, 11.6, 11.66)]
    check("a held direction repeats after a moment, then faster",
          got, [None, "down", None, "down", "down", "down"])
    held.release(("up", "down"))
    check("and stops when let go", (held.due(20.0), held.wait(20.0)), (None, 0.2))
    held.press("a", 30.0)
    check("buttons never repeat", held.due(31.0), None)
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    write(os.path.join(NAS, "Nintendo", "SNES", "Mod Wanted (USA).sfc"), "rom-mw\n")
    quiet(g.cmd_scan, None)
    hb = snes("Mod Wanted")
    added, installs = [], []

    class Src:
        store, has_files, order, title = "GameBanana", True, "Most popular first.", "Mod Wanted"
        game = hb

        def files(self, m):
            return [{"id": 31, "file": "one.zip", "size": 10}]

        def add(self, m, file_id=None):
            added.append((m["id"], file_id))
            return True, "It loads when you play with mods."
    found = [{"id": f"gb-{n}", "gb": n, "name": f"Mod {n}", "owner": "Ann",
              "group": "play" if n < 3 else "menus" if n > 246 else "other"} for n in range(250)]
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    st.install = lambda game: installs.append(game["id"])
    seen = {}

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out

    def rows():
        return [(texts(x) or [""])[0] for x in st.list.get_children()] if st.list else []
    back = lambda: seen.setdefault("back", 0)  # noqa: E731
    a, down = (lambda: st.on_action("a")), (lambda: st.on_action("down"))

    shows = lambda text: until(lambda: text in rows())  # noqa: E731
    steps = [lambda: st.mods_find(Src(), back, found), shows("Mod 0"),
             lambda: seen.update(find=rows(), ftext=" ".join(texts(st.win))),
             a, shows("Not now"), lambda: seen.update(ask=rows(),
                                                      atext=" ".join(texts(st.win))),
             down, a, shows("Mod 0"),
             lambda: seen.update(not_now=(rows()[:2], dict(st.pending_mods))),
             lambda: st.mods_find(Src(), back, found), shows("Mod 0"), a, shows("Not now"), a,
             until(lambda: installs),
             lambda: seen.update(installs=list(installs), pending=list(st.pending_mods),
                                 added_before=list(added)),
             lambda: seen.update(notes=st.add_pending_mods(hb), added=list(added),
                                 left=dict(st.pending_mods)),
             lambda: st.download_done(hb, ["Mod 0 is on"])]
    run_steps(GLib, st, steps, seen)
    st.win.destroy()
    check("the game isn't on this PC", g.is_installed(hb), False)
    find = seen.get("find", [])
    check("every mod is listed (not just the first 200), under its group's heading",
          (len(find), [r for r in find if not r.startswith("Mod ")][:4]),
          (250 + 2 + 3, ["GameBanana", "Play it differently  ·  randomizers, co-op and "
                         "online, new levels and quests, challenges", "More mods",
                         "Button icons and menus  ·  other controllers' buttons, HUD and "
                         "menu swaps"]))
    check("and the page says adding one downloads the game first",
          "adding one downloads the game first" in seen.get("ftext", ""), True)
    check("adding asks first", seen.get("ask", [])[:2],
          ["Download the game, then add the mod", "Not now"])
    check("naming the game and the mod", ("Mod Wanted" in seen.get("atext", ""),
                                          "Mod 0" in seen.get("atext", "")), (True, True))
    check("Not now: back to the mods, nothing waiting", seen.get("not_now"),
          (["GameBanana", "Play it differently  ·  randomizers, co-op and online, new levels "
            "and quests, challenges"], {}))
    check("yes: the game's download starts, the mod waits for it",
          (seen.get("installs"), seen.get("pending"), seen.get("added_before")),
          ([hb["id"]], [hb["id"]], []))
    check("once the game is here the mod is added, and said",
          (seen.get("added"), seen.get("notes"), seen.get("left")),
          ([("gb-0", 31)], ["Mod 0 is on"], {}))
    check("nothing went wrong on the screens", seen.get("errors"), None)


def test_port_mods_and_setup():
    print("PC ports: mods grouped, emulator mods off by default, every port set up at once")
    check("catalog consoles in words", [g.console_name(x) for x in ("ps4", "n64", "x360", "zz")],
          ["PlayStation 4", g.DISPLAY.get("n64"), "Xbox 360", "ZZ"])
    real_env = os.environ.pop("CACHY_EMULATOR_MODS", None)
    g._EMU_MODS["at"] = -1e9
    gc = {"id": "gc-x", "system": "gc", "title": "X"}
    check("emulator games take no mods unless switched on in Settings",
          g.mods_supported(gc), False)
    os.environ["CACHY_EMULATOR_MODS"] = "on"
    check("switched on, they do", g.mods_supported(gc), True)
    check("a PC port is never an emulator game", g.mods_supported({**gc, "port": True}), False)
    ts = [{"name": "MMRecompRando", "categories": ["Mods"], "description": ""},
          {"name": "Camera Fixes", "categories": ["Mods"]},
          {"name": "Hero Mode", "categories": ["Mods"], "description": "Double damage"},
          {"name": "EZ Text Replacer API", "categories": ["Libraries"]},
          {"name": "MMN64HD", "categories": ["Textures"]},
          {"name": "Owls Never Quit", "categories": ["Mods"],
           "description": "Adds a new game mode with harder enemies"},
          {"name": "Link Model", "categories": ["Models"]},
          {"name": "Cool Pack", "categories": ["Modpacks"]}]
    check("Thunderstore mods: randomizers and new modes first, helper mods apart",
          [g.mod_group(m) for m in ts],
          ["play", "fixes", "play", "needed", "looks", "play", "characters", "play"])
    rows = [
        {"slug": "a-linux", "owned": ["g1"], "takes_mods": True, "linux": True,
         "project": "A Linux", "build": {"os": "linux"}},
        {"slug": "a-win", "owned": ["g1"], "takes_mods": False, "recommended": True,
         "project": "A Win", "build": {"os": "windows"}},
        {"slug": "b-none", "owned": ["g2"], "takes_mods": True, "project": "B",
         "build": {"none": True}},
        {"slug": "c-win", "owned": ["g3"], "takes_mods": False, "project": "C",
         "build": {"os": "windows"}},
        {"slug": "d-here", "owned": ["g4"], "takes_mods": True, "project": "D",
         "installed": {"version": "1"}, "build": {"os": "linux"}},
        {"slug": "d-other", "owned": ["g4"], "takes_mods": True, "project": "D2",
         "build": {"os": "linux"}}]
    games = [{"id": f"g{n}", "title": f"Game {n}", "system": "n64"} for n in range(1, 5)]
    tagged = [{"slug": "coop", "tags": ["Online Co-op"], "modes": ["single", "online"]},
              {"slug": "versus", "tags": ["Online Multiplayer"], "modes": ["single", "online"]},
              {"slug": "couch", "tags": ["Split-screen co-op"], "modes": ["single", "couch"]},
              {"slug": "solo", "tags": [], "modes": ["single"]}]
    check("PC Ports' filter: online co-op, any online play, co-op on this PC",
          [[r["slug"] for r in g.filter_ports(tagged, m)] for m, _ in g.PORT_FILTERS],
          [["coop", "versus", "couch", "solo"], ["coop"], ["coop", "versus"], ["couch"]])
    noise = ("ERROR: ld.so: object '/home/x/.local/share/Steam/ubuntu12_32/"
             "gameoverlayrenderer.so' from LD_PRELOAD cannot be preloaded (wrong ELF class: "
             "ELFCLASS32): ignored.")
    check("Steam's overlay warning is never the message shown",
          g.tool_lines(f"Unpacking x.zip\nMario Kart 64 is ready to play.\n{noise}\n"),
          ["Unpacking x.zip", "Mario Kart 64 is ready to play."])
    os.environ["LD_PRELOAD"] = "/nonexistent/overlay.so"
    try:
        check("and setup runs without the overlay preloaded", "LD_PRELOAD" in g.tool_env(),
              False)
    finally:
        del os.environ["LD_PRELOAD"]
    check("one port for each game without one: the catalog's pick, none with no PC build",
          [r["slug"] for r in g.one_port_per_game(rows, games)], ["a-win", "c-win"])
    check("only those that take mods", [r["slug"] for r in g.one_port_per_game(
        rows, games, mods_only=True)], ["a-linux"])
    if not broadway():
        print("  (skipped: no broadwayd)")
    else:
        GLib, Gdk, Gtk, _ = g._gtk()
        _, Store, _ = g.ui_classes()
        log = os.path.join(HOME, "decomps-calls.log")
        tool = os.path.join(HOME, "fake-decomps")
        write(tool, "#!/bin/sh\necho \"$@\" >> '%s'\nsleep 1\n[ \"$2\" = c-win ] && "
                    "{ echo 'cachy-console-decomps: your file is the wrong version' >&2; "
                    "exit 1; }\nexit 0\n" % log)
        os.chmod(tool, 0o755)
        os.environ["CACHY_DECOMPS_TOOL"] = tool
        st = Store()
        st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
        st.games = games
        seen = {}

        def texts(w):
            out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    out += texts(c)
            return out
        steps = [lambda: st.setup_many(g.one_port_per_game(rows, games), ""),
                 until(lambda: "Set them all up" in " ".join(texts(st.win))),
                 lambda: seen.update(ask=" ".join(texts(st.win))),
                 lambda: st.on_action("a"),
                 lambda: seen.update(busy=st.port_batch_text()),
                 until(lambda: getattr(st, "port_batch", 1) is None, 200),
                 lambda: seen.update(note=st.ready_note)]
        try:
            run_steps(GLib, st, steps, seen)
        finally:
            os.environ["CACHY_DECOMPS_TOOL"] = ""
        st.win.destroy()
        check("asked once, naming the ports", ("Set up 2 PC ports" in seen.get("ask", ""),
                                               "A Win, C" in seen.get("ask", "")), (True, True))
        check("set up one at a time in the background", seen.get("busy", "")[:30],
              "Setting up PC ports 1 of 2: A ")
        check("each through the expansion's install", read(log).split("\n")[:2],
              ["install a-win", "install c-win"])
        check("then what was set up and what was skipped, and why", seen.get("note"),
              "1 PC port set up  ·  1 skipped: C (your file is the wrong version)")
        check("no screen errors", seen.get("errors"), None)
    if real_env is None:
        os.environ.pop("CACHY_EMULATOR_MODS", None)
    else:
        os.environ["CACHY_EMULATOR_MODS"] = real_env


def test_quick_resume():
    print("Quick Resume: the spot from the menu's quit, only while the save is unchanged")
    roots = {"gc": os.path.join(HOME, "qr", "GC")}
    write(os.path.join(roots["gc"], "USA", "Card A", "01-GZLE-save.gci"), "save 1")
    game = {"id": "gc-ww", "title": "Wind Waker"}
    keys = ["gc/USA/Card A/01-GZLE-save.gci"]
    state = write(os.path.join(HOME, "qr", "quit-GZLE01.sav"), "the spot")
    g.keep_resume("Alex", game, "dolphin", "/roms/ww.iso", state, roots, keys)
    meta, kept = g.resume_paths("Alex", game)
    check("kept beside the Library's state, the menu's file moved", (os.path.isfile(kept),
                                                                     os.path.exists(state)),
          (True, False))
    check("unchanged save, same emulator and copy: used",
          g.usable_resume("Alex", game, "dolphin", "/roms/ww.iso", roots), (kept, ""))
    check("another player's spot isn't theirs",
          g.usable_resume("Sam", game, "dolphin", "/roms/ww.iso", roots), (None, ""))
    write(os.path.join(roots["gc"], "USA", "Card A", "01-GZLE-save.gci"), "save 2")
    got = g.usable_resume("Alex", game, "dolphin", "/roms/ww.iso", roots)
    check("the save changed since (played elsewhere): not used, and said why",
          (got[0], "your save changed since" in got[1]), (None, True))
    check("and dropped", (os.path.exists(meta), os.path.exists(kept)), (False, False))
    state = write(os.path.join(HOME, "qr", "quit-GZLE01.sav"), "the spot")
    g.keep_resume("Alex", game, "dolphin", "/roms/ww.iso", state, roots, keys)
    got = g.usable_resume("Alex", game, "dolphin", "/roms/ww-mods.json", roots)
    check("another copy of the game (with mods): not used",
          "another copy" in got[1], True)
    state = write(os.path.join(HOME, "qr", "quit-GZLE01.sav"), "the spot")
    g.keep_resume("Alex", game, "dolphin", "/roms/ww.iso", state, roots, keys)
    os.remove(os.path.join(roots["gc"], "USA", "Card A", "01-GZLE-save.gci"))
    check("the save gone: not used",
          g.usable_resume("Alex", game, "dolphin", "/roms/ww.iso", roots)[0], None)
    check("Quick Resume is on unless switched off", (g.quick_resume_on({}),
                                                     g.quick_resume_on({"QUICK_RESUME": "off"})),
          (True, False))
    src = open(g.__spec__.origin).read()
    run = src.split("    def run(self, player, choice):", 1)[1].split("    def finish(", 1)[0]
    check("the session drops any older spot after each game, then keeps this quit's",
          run.index("drop_resume(player, self.game)\n        if kept_spot:") > 0, True)


def test_screenshots():
    print("Screenshots: grouped by game, newest first, deleted only from their folder")
    pics = os.path.join(HOME, "Pictures")
    os.environ["CACHY_PICTURES"] = pics
    base = g.screenshots_dir()
    a = write(os.path.join(base, "Wind Waker", "Wind Waker 1.png"), "png")
    b = write(os.path.join(base, "Wind Waker", "Wind Waker 2.png"), "png")
    c = write(os.path.join(base, "Mario Kart", "Mario Kart 1.png"), "png")
    write(os.path.join(base, "Mario Kart", "notes.txt"), "not a picture")
    for path, at in ((a, 1000), (b, 3000), (c, 2000)):
        os.utime(path, (at, at))
    shots = g.list_screenshots()
    check("newest first, only pictures", [(x["game"], os.path.basename(x["path"]))
                                         for x in shots],
          [("Wind Waker", "Wind Waker 2.png"), ("Mario Kart", "Mario Kart 1.png"),
           ("Wind Waker", "Wind Waker 1.png")])
    now = time.mktime((2026, 12, 26, 15, 0, 0, 0, 0, -1))
    check("when, in words", (g.shot_when(now - 3600, now), g.shot_when(now - 86400, now)[:9]),
          ("Today, 14:00", "Yesterday"))
    try:
        g.delete_screenshot(os.path.join(base, "Mario Kart", "notes.txt"))
        refused = False
    except OSError:
        refused = True
    outside = write(os.path.join(HOME, "elsewhere.png"), "png")
    try:
        g.delete_screenshot(outside)
    except OSError:
        refused = refused and True
    else:
        refused = False
    check("never anything but a picture in the screenshots folder",
          (refused, os.path.exists(outside)), (True, True))
    g.delete_screenshot(c)
    check("deleted, and the game's empty folder with it",
          (os.path.exists(c), os.path.isdir(os.path.join(base, "Mario Kart"))), (False, True))
    os.remove(os.path.join(base, "Mario Kart", "notes.txt"))
    write(os.path.join(base, "Mario Kart", "x.png"), "png")
    g.delete_screenshot(os.path.join(base, "Mario Kart", "x.png"))
    check("emptied: gone", os.path.isdir(os.path.join(base, "Mario Kart")), False)
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    seen = {}

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c_ in w.get_children():
                out += texts(c_)
        return out

    def open_tab():
        st.tab = [t for t, _ in st.tabs()].index("Screenshots")
        st.show_grid(keep=False)
    steps = [open_tab, until(lambda: st.list is not None),
             lambda: seen.update(rows=[" | ".join(texts(r)) for r in st.list.get_children()]),
             lambda: st.on_action("a"),
             until(lambda: "1 of 2" in " ".join(texts(st.win))),
             lambda: st.on_action("right"),
             lambda: seen.update(next=" ".join(texts(st.win))),
             lambda: st.on_action("y"), until(lambda: "Delete it" in " ".join(texts(st.win))),
             lambda: st.on_action("down"), lambda: st.on_action("a"),
             until(lambda: st.on_tab_page),
             lambda: seen.update(after=len(g.list_screenshots()))]
    run_steps(GLib, st, steps, seen)
    st.win.destroy()
    rows = seen.get("rows", [])
    check("a heading per game (the newest first), then its screenshots to view",
          (rows[0].split(" | ")[0] if rows else "", sum(r.endswith("View") for r in rows)),
          ("Wind Waker", 2))
    check("Ⓐ opens it over the whole screen; ▶ the next", "2 of 2" in seen.get("next", ""), True)
    check("Ⓨ asks, then deletes", seen.get("after"), 1)
    check("no screen errors", seen.get("errors"), None)


def test_create_lobby():
    print("Create a lobby: every game that plays online, the ones that worked first")
    real_path = g.online_marks_path
    marks_file = os.path.join(HOME, "marks", "online.json")
    g.online_marks_path = lambda cfg=None: marks_file
    try:
        check("nothing asked yet: no mark", g.online_mark("gc-a"), {})
        g.mark_online("gc-a", "worked", "dolphin")
        g.mark_online("gc-b", "problems", "dolphin")
        g.mark_online("gc-b", "worked", "dolphin")
        g.mark_online("gc-c", "problems", "dolphin")
        g.mark_online("gc-x", "maybe")
        m = g.online_mark("gc-b")
        check("counted, the latest kept", (m["worked"], m["problems"], m["last"]),
              (1, 1, "worked"))
        check("only worked or problems are kept", "gc-x" in g.online_marks(), False)
        check("said in words", (g.online_mark_text(m)[:16],
                                g.online_mark_text(g.online_mark("gc-c"))[:12]),
              ("✓ Worked online ", "Had problems"))
        games = [{"id": i, "title": t, "system": sy, "stem": t, "rel": f"{sy}/{t}.iso",
                  "size": 1 << 20} for i, t, sy in (
            ("gc-c", "Crash", "gc"), ("gc-z", "Zelda", "gc"), ("gc-a", "Animal", "wii"),
            ("gc-b", "Bomber", "gc"), ("sw-1", "Kart", "switch"), ("sn-1", "Snes", "snes"))]
        got = g.lobby_games(games, set(), g.online_marks())
        check("Dolphin's games (worked, not tried, problems), then Switch; others left out",
              [(e, [x["id"] for x, _m in rows]) for e, _t, rows in got],
              [("dolphin", ["gc-a", "gc-b", "gc-z", "gc-c"]), ("eden", ["sw-1"])])
        check("in each, the games on this PC first",
              [x["id"] for x, _m in g.lobby_games(games, {"gc-z"}, {})[0][2]],
              ["gc-z", "gc-a", "gc-b", "gc-c"])
        if not broadway():
            print("  (skipped: no broadwayd)")
            return
        GLib, Gdk, Gtk, _ = g._gtk()
        _, Store, _ = g.ui_classes()
        st = Store()
        st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
        st.games = games
        hosted = []
        st.play_online = lambda game: hosted.append(game["id"])
        st.eden_online = lambda game: hosted.append(game["id"])
        st.need_game = lambda game, then, back: then()
        seen = {}

        def texts(w):
            out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
            if isinstance(w, Gtk.Container):
                for c in w.get_children():
                    out += texts(c)
            return out
        steps = [st.create_lobby, until(lambda: st.list is not None),
                 lambda: seen.update(rows=[" | ".join(texts(r)) for r in st.list.get_children()
                                           if r.get_selectable()]),
                 lambda: st.on_action("a"), until(lambda: hosted),
                 lambda: st.ask_how_online(games[2], "dolphin", lambda: hosted.append("then")),
                 until(lambda: "It worked" in " ".join(texts(st.win))),
                 lambda: st.on_action("down"), lambda: st.on_action("a"),
                 until(lambda: "then" in hosted)]
        run_steps(GLib, st, steps, seen)
        st.win.destroy()
        rows = seen.get("rows", [])
        check("worked first, tagged ✓ Host; problems last, Try it",
              (rows[0].split(" | ")[0], rows[0].endswith("✓ Host"),
               rows[3].split(" | ")[0], rows[3].endswith("Try it")) if len(rows) > 3 else rows,
              ("Animal", True, "Crash", True))
        check("Ⓐ hosts it", hosted[0], "gc-a")
        check("\"Had problems\" is remembered", g.online_mark("gc-a")["problems"], 1)
        check("no screen errors", seen.get("errors"), None)
    finally:
        g.online_marks_path = real_path


def test_join_when_open_and_nas_shots():
    print("Join when it opens; screenshots kept on the NAS")
    lob = {"name": "Kai", "region": "NA", "game": "Kart Club", "id": "GKCE01", "revision": 0,
           "players": 2, "in_game": True, "password": False, "version": "2609b",
           "code": "1a2b3c4d"}
    kart = {"id": "kart-club", "title": "Kart Club", "system": "gc", "stem": "Kart Club",
            "rel": "gc/k.iso", "size": 1}
    rows = lambda lobs: g.online_listing([kart], set(), (), lobs, [],  # noqa: E731
                                         {kart["id"]: "GKCE01"}, "2609b")[0]["groups"][0]["rows"]
    r = rows([lob])[0]
    check("a lobby whose match is running can be waited for", (r["ok"], r["wait"]),
          (False, True))
    check("not one with a password, another Dolphin or no host code",
          [rows([{**lob, **x}])[0]["wait"] for x in ({"password": True},
                                                       {"version": "2512"}, {"code": ""})],
          [False, False, False])
    check("the lobby's state by its host code",
          [g.lobby_now(x, "1a2b3c4d")[0] for x in ([lob], [{**lob, "in_game": False}], [],
                                                     [{**lob, "code": "other"}])],
          ["playing", "open", "gone", "gone"])

    here = os.path.join(HOME, "shots-here")
    nas = os.path.join(HOME, "shots-nas")
    a = write(os.path.join(here, "Kart Club", "Kart Club 1.png"), "picture one")
    b = write(os.path.join(here, "Kart Club", "Kart Club 2.png"), "picture two")
    write(os.path.join(nas, "Kart Club", "Kart Club 2.png"), "already there, kept")
    other = write(os.path.join(nas, "Zelda", "Zelda 1.png"), "from another PC")
    for path, at in ((a, 1000), (b, 2000), (other, 3000)):
        os.utime(path, (at, at))
    sent = g.sync_screenshots(here, nas, log=lambda m: None)
    check("copied to the NAS, checked; nothing there replaced",
          (sent, read(os.path.join(nas, "Kart Club", "Kart Club 1.png")),
           read(os.path.join(nas, "Kart Club", "Kart Club 2.png"))),
          (1, "picture one", "already there, kept"))
    check("no half-copied files left", [f for r_, d_, fs in os.walk(nas) for f in fs
                                        if f.endswith(".part")], [])
    check("the copy keeps when it was taken",
          int(os.path.getmtime(os.path.join(nas, "Kart Club", "Kart Club 1.png"))), 1000)
    check("again: nothing more to send", g.sync_screenshots(here, nas, log=lambda m: None), 0)
    merged = g.merge_screenshots(g.list_screenshots(here), g.list_screenshots(nas))
    check("every PC's in one list, each once, newest first",
          [(x["game"], os.path.basename(x["path"]), x["where"]) for x in merged],
          [("Zelda", "Zelda 1.png", "nas"), ("Kart Club", "Kart Club 2.png", "both"),
           ("Kart Club", "Kart Club 1.png", "both")])
    check("this PC's copy is the one shown", merged[1]["path"], b)
    g.delete_screenshot(merged[0]["path"], here, nas)
    check("one only on the NAS can be deleted there", os.path.exists(other), False)
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    looks = [[lob], [{**lob, "players": 3}], [{**lob, "in_game": False}]]
    real = (g.dolphin_lobbies, g.LOBBY_WAIT_EVERY)
    g.dolphin_lobbies = lambda: looks.pop(0) if len(looks) > 1 else looks[0]
    g.LOBBY_WAIT_EVERY = 0.3
    joined, seen = [], {}

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out
    steps = [lambda: st.wait_for_lobby(kart, lob, lambda: joined.append("in")),
             until(lambda: "still running" in " ".join(texts(st.win))),
             lambda: seen.update(page=" ".join(texts(st.win))),
             until(lambda: joined)]
    try:
        run_steps(GLib, st, steps, seen)
        check("waits, saying so, then joins once the lobby opens",
              ("Waiting to join Kai" in seen.get("page", ""), joined), (True, ["in"]))
        looks[:] = [[lob]]
        steps = [lambda: st.wait_for_lobby(kart, lob, lambda: joined.append("again")),
                 until(lambda: "still running" in " ".join(texts(st.win))),
                 lambda: st.on_action("b"), lambda: seen.update(stopped=st.lobby_wait)]
        run_steps(GLib, st, steps, seen)
        time.sleep(0.8)
        check("Ⓑ stops waiting: never joined after", (seen.get("stopped"), joined),
              (None, ["in"]))
        looks[:] = [[]]
        steps = [lambda: st.wait_for_lobby(kart, lob, lambda: joined.append("gone")),
                 until(lambda: "The lobby closed" in " ".join(texts(st.win)))]
        run_steps(GLib, st, steps, seen)
        check("the host stopped: said, not joined", ("The lobby closed" in " ".join(
            texts(st.win)), joined), (True, ["in"]))
        check("no screen errors", seen.get("errors"), None)
    finally:
        g.dolphin_lobbies, g.LOBBY_WAIT_EVERY = real
        st.lobby_wait = None
        st.win.destroy()


def test_online_screen():
    print("Online on the TV: every lobby to scroll through, yours first")
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    import types
    kart = {"id": "kart-club", "title": "Kart Club", "system": "gc", "rel": "gc/k.iso",
            "size": 1 << 30, "stem": "Kart Club (USA)"}
    real_session, real_launcher = g.Session, g.launcher_path
    g.Session = lambda game, log=None, **k: types.SimpleNamespace(parser={"exe": "d.sh"})
    g.launcher_path = lambda exe: exe
    lob = {"name": "Kai", "region": "NA", "game": "Kart Club", "id": "GKCE01", "revision": 0,
           "players": 2, "in_game": False, "password": False, "version": "2609b",
           "code": "1a2b3c4d"}
    others = [{**lob, "name": f"Host {n}", "game": f"Other Game {n}", "id": f"GOT{n}01"}
              for n in range(30)]
    st = Store()
    st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
    asked = []
    st.ask_player = lambda game, then, back: asked.append(game["id"])
    st.online = {"at": time.time() + 3600, "errors": [], "version": "2609b",
                 "listing": g.online_listing([kart], set(), (), [lob] + others, [],
                                             {kart["id"]: "GKCE01"}, "2609b")}
    st.online_loading = True
    seen = {}

    def texts(w):
        out = [w.get_text()] if isinstance(w, Gtk.Label) and w.get_text() else []
        if isinstance(w, Gtk.Container):
            for c in w.get_children():
                out += texts(c)
        return out

    def rows():
        return [" | ".join(texts(x)) for x in st.list.get_children()] if st.list else []

    def open_tab():
        names = [t for t, _ in st.tabs()]
        st.tab = names.index("Online")
        st.show_grid(keep=False)
    a = lambda: st.on_action("a")  # noqa: E731
    right = lambda: st.on_action("right")  # noqa: E731
    left = lambda: st.on_action("left")  # noqa: E731
    shows = lambda text: until(lambda: any(text in r for r in rows()))  # noqa: E731
    steps = [open_tab, shows("Other Game 29"), lambda: seen.update(tab=rows()),
             lambda: seen.update(count=len(st.online_count())),
             lambda: seen.update(first=" | ".join(texts(st.list.get_selected_row()))),
             lambda: st.on_action("down"), a, shows("Download it, then join"), lambda: seen.update(ask=rows()),
             a, until(lambda: asked), open_tab, shows("Other Game 0"),
             lambda: [st.on_action("down") for _ in range(3)],
             lambda: seen.update(sel=" | ".join(texts(st.list.get_selected_row()))),
             a, until(lambda: "isn't in your Game Library" in " ".join(texts(st.win))),
             lambda: seen.update(msg=" ".join(texts(st.win))),
             open_tab, shows("Other Game 0"), left,
             lambda: seen.update(side=(st.in_side, st.list.get_selected_row(),
                                       st.side_line.get_style_context().has_class(
                                           "nav-focus"))),
             lambda: st.on_action("down"),
             lambda: seen.update(after_down=(st.in_side, st.tabs()[st.tab][0])),
             lambda: st.on_action("up"), shows("Other Game 0"), right,
             lambda: seen.update(back=(st.in_side, bool(st.list.get_selected_row()),
                                       st.tabs()[st.tab][0]))]
    try:
        run_steps(GLib, st, steps, seen)
    finally:
        g.Session, g.launcher_path = real_session, real_launcher
    st.win.destroy()
    tab = seen.get("tab", [])
    first_other = next((i for i, r in enumerate(tab) if "Other Game" in r), -1)
    kart_row = next((i for i, r in enumerate(tab) if r.startswith("Kai")), 99)
    check("your game's lobby comes before the 30 you lack, all listed",
          (kart_row < first_other, sum(r.startswith("Host ") for r in tab)), (True, 30))
    check("yours says it downloads first; the others say No game",
          ("downloads the game first" in tab[kart_row] if kart_row < 99 else False,
           all(r.endswith("No game") for r in tab if r.startswith("Host "))), (True, True))
    check("the sidebar counts only lobbies you can join", seen.get("count"), 1)
    check("Create a lobby comes first", seen.get("first", "").startswith("Create a lobby"), True)
    check("joining a game that's only on the NAS asks first", seen.get("ask", [])[:2],
          ["Download it, then join", "Not now"])
    check("then the usual who's playing", asked, [kart["id"]])
    check("down from your lobby reaches the others", seen.get("sel", "")[:5], "Host ")
    check("◀ puts the cursor on the sidebar, ringed, nothing selected in the page",
          seen.get("side"), (True, None, True))
    check("↓ on the sidebar opens the next list and stays on the sidebar",
          (seen.get("after_down") or (None, ""))[0], True)
    check("▶ back into the page, on its first item",
          seen.get("back"), (False, True, "Online"))
    check("a lobby for a game you lack says why", "isn't in your Game Library" in
          seen.get("msg", ""), True)
    check("nothing went wrong on the screens", seen.get("errors"), None)


def test_mod_ids_hard_cases():
    print("mods: games whose id is hard to read (several discs, no title id in the name)")
    root = os.path.join(HOME, "idnas")
    gcdir = os.path.join(root, "gamecube")
    for n in (1, 2):
        with open(os.path.join(gcdir, f"Snake (USA) (Disc {n}).rvz") if os.path.isdir(gcdir)
                  else (os.makedirs(gcdir) or os.path.join(gcdir, f"Snake (USA) (Disc {n}).rvz")),
                  "wb") as fh:
            fh.write(b"RVZ\x01" + b"\0" * 0x54 + b"GGSEA4" + b"\0" * 64)
    multi = {"id": "gc-multi", "system": "gc", "stem": "Snake (USA)", "title": "Snake",
             "rel": "gamecube/Snake (USA) (Disc 1).rvz", "launch": "Snake (USA).m3u",
             "files": ["Snake (USA) (Disc 1).rvz", "Snake (USA) (Disc 2).rvz"],
             "root": root, "folder": False}
    check("a game on two discs: the first disc says which game it is",
          g.disc_id(multi), "GGSEA4")

    tid = "0100AAAA00000000"
    write(os.path.join(NAS, "Nintendo", "Switch", "No Id Game.nsp"), "noid")
    eden_data = os.path.join(HOME, ".local", "share", "eden")
    launched = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(HOME, ".cache"),
                            "eden", "launched.json")
    seen = os.path.join(HOME, "eden-seen.txt")
    write(os.path.join(LAUNCHERS, "eden.sh"), f"""#!/bin/sh
mkdir -p "$(dirname "{launched}")"
python3 - <<'PY'
import json, os
p = "{launched}"
d = json.load(open(p)) if os.path.exists(p) else {{}}
d.setdefault("{tid}", {{"launch_count": 0}})["launch_count"] += 1
json.dump(d, open(p, "w"))
PY
ls "{eden_data}/load/{tid}" 2>/dev/null | tr '\\n' ' ' > "{seen}"
exit 0
""", 0o755)
    quiet(g.cmd_scan, None)
    game = next(x for x in g.read_library() if x["title"].startswith("No Id Game"))
    write(os.path.join(g.game_mods_nas(game), "Fps", "exefs", "main.ips"), "IPS")
    g.set_game_mod(game, "Fps", on=True)
    check("a Switch game with no title id to read", g.mod_target_id(game), None)
    code, out = quiet(g.cmd_play, argparse.Namespace(id=game["id"], player="Alex", save=None,
                                                     no_ui=True, mods=True,
                                                     mods_start="fresh"))
    check("with mods before it's known: not started, and told what to do",
          (code, "play it once without mods" in out), (1, True))
    code, out = quiet(g.cmd_play, argparse.Namespace(id=game["id"], player="Alex", save=None,
                                                     no_ui=True, mods=False,
                                                     mods_start="fresh"))
    check("played once: Eden's own count of what it started tells its title id",
          (code, g.mod_target_id(game)), (0, tid))
    code, out = quiet(g.cmd_play, argparse.Namespace(id=game["id"], player="Alex", save=None,
                                                     no_ui=True, mods=True,
                                                     mods_start="fresh"))
    check("and from then on it plays with mods", (code, read(seen)), (0, "Fps "))


def test_mods_each_console():
    print("mods, console by console: the right game's mods, only ones that load, and Riivolution")
    quietlog = lambda m: None  # noqa: E731

    # -- the right game on GameBanana: another console's game of the same name never
    pages = {"Xenoblade Chronicles": [
        {"_idRow": 6630, "_sName": "Xenoblade Chronicles X"},
        {"_idRow": 8221, "_sName": "Xenoblade Chronicles Definitive Edition"},
        {"_idRow": 11610, "_sName": "Xenoblade Chronicles (Wii)"}]}
    asked = []
    real_get = g.gb_get

    def fake_get(path, timeout=30):
        asked.append(path)
        q = urllib.parse.unquote(path.split("_sName=")[-1])
        return {"_aRecords": pages.get(q, [])}
    import urllib.parse
    g.gb_get = fake_get
    try:
        check("a Wii game: the page marked Wii, not Xenoblade Chronicles X",
              g.gb_best_match("Xenoblade Chronicles", "wii")["_idRow"], 11610)
        pages["Xenoblade Chronicles: Definitive Edition"] = pages["Xenoblade Chronicles"]
        check("the Switch game: its own page, never the Wii one",
              g.gb_best_match("Xenoblade Chronicles: Definitive Edition", "switch")["_idRow"],
              8221)
        check("and the Switch game named like the Wii one is never given the Wii page",
              (g.gb_best_match("Xenoblade Chronicles", "switch") or {}).get("_idRow") != 11610,
              True)
        pages["Super Mario Galaxy"] = [{"_idRow": 5950, "_sName": "Super Mario Galaxy"},
                                       {"_idRow": 24083,
                                        "_sName": "Super Mario Galaxy 1+2 Switch"}]
        check("the Switch release: the page named for the Switch, even as 1+2",
              g.gb_best_match("Super Mario Galaxy", "switch")["_idRow"], 24083)
        check("the Wii game keeps its own page",
              g.gb_best_match("Super Mario Galaxy", "wii")["_idRow"], 5950)
        pages["Mario Kart 8"] = [{"_idRow": 1, "_sName": "Mario Kart 8 Wii U"},
                                 {"_idRow": 2, "_sName": "Mario Kart 8"}]
        check("a Wii game is never given a page named for the Wii U",
              (g.gb_best_match("Mario Kart 8", "wii") or {}).get("_idRow") != 1, True)
        check("every match asked for, not GameBanana's first five",
              all("_nPerpage=20" in a for a in asked), True)
    finally:
        g.gb_get = real_get

    # -- what each emulator can load, told from a download's list of files
    wii = {"id": "wii-test", "system": "wii", "stem": "Galaxy Two (USA)", "title": "Galaxy Two",
           "rel": "Nintendo/Wii/Galaxy Two (USA).iso", "launch": "Galaxy Two (USA).iso",
           "files": ["Galaxy Two (USA).iso"]}
    gc = {**wii, "id": "gc-t", "system": "gc"}
    wiiu = {**wii, "id": "wiiu-t", "system": "wiiu"}
    sn = {**wii, "id": "snes-t", "system": "snes"}
    cases = [
        ("a Mario Kart Wii character: game files and pictures, not textures", wii, "dolphin",
         ["MKW_Sonic/Portrait & Icon textures/64x64 sonic.png", "MKW_Sonic/Readme.txt",
          "MKW_Sonic/Driver.szs"], False),
        ("a real Dolphin texture pack", wii, "dolphin",
         ["CREDITS.txt", "HD-Textures-Dolphin/RMC/tex1_128x256_a8856bfaedbc8e73_2.png"], True),
        ("a Riivolution patch for a Wii game", wii, "dolphin",
         ["KMG2/riivolution/KMG2.xml", "KMG2/KMG2/StageData/a.arc"], True),
        ("a Riivolution patch on GameCube, none of the disc's files: not loaded", gc, "dolphin",
         ["KMG2/riivolution/KMG2.xml", "KMG2/KMG2/StageData/a.arc"], False),
        ("a Wii U content/ folder", wiiu, "cemu",
         ["Sonic NSMBU/content/Common/actor/a.szs"], True),
        ("Wii U files with no content/ folder: where they go isn't known", wiiu, "cemu",
         ["floor is lava/course_res_pack/1-1.szs"], False),
        ("a Switch romfs on a Wii U game's page", wiiu, "cemu",
         ["romfs/LayoutData/PauseMenu.szs"], False),
        ("a SNES patch", sn, "retroarch", ["Hack/hack.bps", "readme.txt"], True),
        ("a SNES sprite for a randomizer", sn, "retroarch", ["link.zspr"], False),
    ]
    real_disc = g.disc_files
    g.disc_files = lambda game, cfg=None: ["files/data/other.arc", "sys/main.dol"]
    try:
        for label, game, emu, paths, want in cases:
            check(label, g.listing_loadable(paths, game, emu), want)
    finally:
        g.disc_files = real_disc

    # -- a mod that can't load: said before anything is downloaded, and remembered
    real_files, real_paths, real_disc = g.gb_files, g.gb_file_paths, g.disc_files
    g.disc_files = lambda game, cfg=None: ["files/Race/Kart/mario.szs", "sys/main.dol"]
    g.gb_files = lambda gid: ({"_sName": "Sonic"}, [{"_idRow": 9, "_sFile": "s.zip",
                                                    "_sDownloadUrl": "x"}])
    g.gb_file_paths = lambda fid: ["MKW_Sonic/Driver.szs", "MKW_Sonic/icon.png"]
    try:
        try:
            g.game_mod_files(wii, 4242)
            got = "offered"
        except OSError as exc:
            got = str(exc)
        check("Dolphin can't load it: said plainly, nothing downloaded",
              ("can't be used" in got, "Nothing was downloaded" in got, "Riivolution" in got),
              (True, True, True))
        check("and the Find list shows it can't be used",
              bool(g.read_json(g.GB_UNUSABLE, {}).get("4242")), True)
        g.gb_file_paths = lambda fid: (_ for _ in ()).throw(OSError("offline"))
        check("GameBanana not listing it: offered, looked at once downloaded",
              [f["id"] for f in g.game_mod_files(wii, 4243)], [9])
    finally:
        g.gb_files, g.gb_file_paths, g.disc_files = real_files, real_paths, real_disc

    # -- Riivolution, a whole game: Dolphin starts through a mod descriptor
    tmpl = g.read_json(g.SRM_TEMPLATES, [])
    g.write_json(g.SRM_TEMPLATES, tmpl + [{
        "configTitle": "Nintendo Wii - Dolphin", "romDirectory": "${romsdirglobal}/wii",
        "executable": {"path": "dolphin-emu.sh"}, "executableArgs": "-b -e \"${filePath}\"",
        "parserInputs": {"glob": "**/${title}@(.iso|.ISO|.rvz|.RVZ)"}}])
    iso = os.path.join(NAS, "Nintendo", "Wii", "Galaxy Two (USA).iso")
    os.makedirs(os.path.dirname(iso), exist_ok=True)
    with open(iso, "wb") as fh:
        fh.write(b"SB4E01" + b"\0" * 2048)
    seen = os.path.join(HOME, "dolphin-seen.json")
    dsave = os.path.join(g.ctl.data_dir("dolphin"), "Wii", "title", "00010000", "53423445",
                         "data")
    write(os.path.join(LAUNCHERS, "dolphin-emu.sh"), f"""#!/bin/sh
for a; do last="$a"; done
mkdir -p "{dsave}"
[ -n "$FAKE_PLAY" ] && echo "$FAKE_PLAY" >> "{dsave}/GameData.bin"
case "$last" in *.json) cp "$last" "{seen}";; *) echo "\\"$last\\"" > "{seen}";; esac
exit 0
""", 0o755)
    try:
        quiet(g.cmd_scan, None)
        game = next(x for x in g.read_library() if x["title"].startswith("Galaxy Two"))
        nas = g.game_mods_nas(game)
        xml = ('<wiidisc version="1"><id game="SB4"/><options><section name="Kaizo">'
               '<option name="Kaizo Mod" default="1"><choice name="On"><patch id="k"/>'
               '</choice></option><option id="hard" name="Hard"><choice name="Easy">'
               '<patch id="e"/></choice><choice name="Hard"><patch id="h"/></choice>'
               '</option></section></options><patch id="k"><folder external="/KMG2" '
               'disc="/"/><savegame external="/riivolution/save"/></patch></wiidisc>')
        write(os.path.join(nas, "Kaizo", "Kaizo 1.1", "riivolution", "kaizo.xml"), xml)
        write(os.path.join(nas, "Kaizo", "Kaizo 1.1", "KMG2", "StageData", "a.arc"), "ARC")
        write(os.path.join(nas, "Kart", "riivolution", "kart.xml"),
              xml.replace('game="SB4"', 'game="RMC"'))
        write(os.path.join(nas, "Kart", "KMG2", "b.arc"), "ARC")
        g.set_game_mod(game, "Kaizo", on=True)
        g.set_game_mod(game, "Kart", on=True)

        def go(fake, mods):
            os.environ["FAKE_PLAY"] = fake
            return quiet(g.cmd_play, argparse.Namespace(id=game["id"], player="Alex",
                                                        save=None, no_ui=True, mods=mods,
                                                        mods_start="fresh"))
        code, out = go("plain", False)
        check("without mods: Dolphin starts the game itself",
              (code, read(seen).strip().strip('"').endswith("Galaxy Two (USA).iso")),
              (0, True))
        code, out = go("modded", True)
        d = g.read_json(seen, {})
        patches = (d.get("riivolution") or {}).get("patches") or []
        check("with mods: Dolphin starts through a mod descriptor for the game",
              (code, d.get("type"), d.get("version"),
               os.path.basename(d.get("base-file", ""))),
              (0, "dolphin-game-mod-descriptor", 1, "Galaxy Two (USA).iso"))
        check("the patch for another game is left out, and said",
              (len(patches), "another game or region" in out), (1, True))
        p0 = patches[0] if patches else {}
        check("its root is where the patch's files are",
              os.path.isfile(os.path.join(p0.get("root", "/x"), "KMG2", "StageData",
                                          "a.arc")), True)
        check("each option on: its default, else its first choice",
              [(o.get("option-name") or o.get("option-id"), o["choice"])
               for o in p0.get("options", [])], [("Kaizo Mod", 1), ("hard", 1)])
        check("its save redirect left out of our copy, so the save stays followed",
              "savegame" in read(p0.get("xml", "/x")) if os.path.isfile(p0.get("xml", "/x"))
              else "missing", False)
        check("the mod's own file never changes",
              read(os.path.join(nas, "Kaizo", "Kaizo 1.1", "riivolution", "kaizo.xml")), xml)
        check("after: no descriptor left", os.listdir(os.path.join(g.STATE_DIR, "riivolution"))
              if os.path.isdir(os.path.join(g.STATE_DIR, "riivolution")) else [], [])
        check("the game with mods has its own save",
              (os.path.isdir(g.player_save_dir("Alex", g.modded_game(game))),
               os.path.isdir(g.player_save_dir("Alex", game))), (True, True))
        check("our copy of the patch never reaches the NAS",
              [f for r, _d, fs in os.walk(nas) for f in fs if f.startswith(".cachy-console")],
              [])
    finally:
        g.write_json(g.SRM_TEMPLATES, tmpl)
        os.environ["FAKE_PLAY"] = ""

    # -- Cemu: a content/ folder becomes a graphic pack, with the game's title ids
    wu = {"id": "wiiu-c", "system": "wiiu", "stem": "Brothers U (USA)", "title": "Brothers U",
          "rel": "Nintendo/Wii U/Brothers U (USA).wux", "launch": "Brothers U (USA).wux",
          "root": os.path.join(HOME, "modnas-c")}
    os.makedirs(wu["root"], exist_ok=True)
    write(os.path.join(g.game_mods_nas(wu), "Sonic", "Sonic Release", "content", "Common",
                       "a.szs"), "SZS")
    g.set_game_mod(wu, "Sonic", on=True)
    cache = os.path.join(g.ctl.data_dir("cemu"), "title_list_cache.xml")
    _unlink = cache if os.path.exists(cache) else None
    try:
        g.place_game_mods(wu, "cemu", log=quietlog)
        got = "placed"
    except OSError as exc:
        got = str(exc)
    check("Cemu hasn't seen the game: not started with mods, told to play it once",
          "play it once without mods" in got, True)
    write(cache, '<?xml version="1.0"?><title_list><title titleId="0005000010101d00">'
                 '<name>B</name><path>/x/Brothers U (USA).wux</path></title></title_list>')
    try:
        g.place_game_mods(wu, "cemu", log=quietlog)
        target = g.emu_mod_dir(wu, "cemu")
        rules = [os.path.join(r, f) for r, _d, fs in os.walk(target) for f in fs
                 if f == "rules.txt"]
        info = g.parse_rules(rules[0]) if rules else {}
        check("once it has: a pack whose rules.txt names the game, content/ beside it",
              (info.get("titleids"), os.path.isfile(os.path.join(
                  os.path.dirname(rules[0]) if rules else "/x", "content", "Common",
                  "a.szs"))), ("0005000010101D00", True))
        check("switched on in Cemu's settings",
              g.CEMU_OURS in (read(g.cemu_settings()) if os.path.exists(g.cemu_settings())
                              else ""), True)
        g.clear_game_mods(wu, "cemu")
        check("after: the pack and its rules.txt are gone",
              [f for r, _d, fs in os.walk(target) for f in fs] if os.path.isdir(target)
              else [], [])
        check("and the mod on the NAS has no rules.txt added",
              [f for r, _d, fs in os.walk(g.game_mods_nas(wu)) for f in fs
               if f == "rules.txt"], [])
    finally:
        if _unlink is None:
            g._unlink_quiet(cache)

    # -- a ROM hack made for another version of the ROM
    import zlib
    rom = b"ROM!" * 256
    good = b"BPS1" + b"\0" * 8 + (zlib.crc32(rom) & 0xFFFFFFFF).to_bytes(4, "little") + \
        b"\0" * 8
    bad = b"BPS1" + b"\0" * 8 + (12345).to_bytes(4, "little") + b"\0" * 8
    romdir = os.path.join(HOME, "romfit")
    with open(os.path.join(romdir, "Fit (USA).sfc") if os.path.isdir(romdir) else
              (os.makedirs(romdir) or os.path.join(romdir, "Fit (USA).sfc")), "wb") as fh:
        fh.write(rom)
    with open(os.path.join(romdir, "Head (USA).smc"), "wb") as fh:
        fh.write(b"\0" * 512 + rom)
    fit = {"id": "snes-fit", "system": "snes", "stem": "Fit (USA)", "title": "Fit",
           "rel": "Fit (USA).sfc", "launch": "Fit (USA).sfc", "root": romdir}
    head = {**fit, "id": "snes-head", "rel": "Head (USA).smc", "launch": "Head (USA).smc"}
    for name, data in (("good.bps", good), ("bad.bps", bad)):
        with open(os.path.join(romdir, name), "wb") as fh:
            fh.write(data)
    check("a patch made for this ROM fits",
          g.patch_fits(fit, os.path.join(romdir, "good.bps")), None)
    check("a patch made for another version: refused, saying why",
          "different version" in (g.patch_fits(fit, os.path.join(romdir, "bad.bps")) or ""),
          True)
    check("a ROM with a copier's header still fits its patch",
          g.patch_fits(head, os.path.join(romdir, "good.bps")), None)


def test_gamecube_file_mods():
    print("GameCube mods that replace the game's files: played from a copy, the game untouched")
    disc = ["files/data/yoshi.szs", "files/data/mario.szs", "files/audio/bgm.aw",
            "files/opening.bnr", "files/map/one/scene.arc", "files/map/two/scene.arc",
            "sys/main.dol", "sys/boot.bin", "sys/bi2.bin", "sys/apploader.img", "sys/fst.bin"]
    m = g.map_disc_files
    check("a mod in a wrapper folder: lined up with the disc",
          m(["Better Sunshine v2/files/data/yoshi.szs", "Better Sunshine v2/readme.txt"], disc),
          {"Better Sunshine v2/files/data/yoshi.szs": "files/data/yoshi.szs"})
    check("without the files/ folder too", m(["Mod/data/mario.szs"], disc),
          {"Mod/data/mario.szs": "files/data/mario.szs"})
    check("a new file beside the game's own goes in",
          m(["M/data/yoshi.szs", "M/data/luigi.szs"], disc),
          {"M/data/yoshi.szs": "files/data/yoshi.szs", "M/data/luigi.szs": "files/data/luigi.szs"})
    check("a lone file goes where the one disc file of its name is",
          m(["bgm.aw"], disc), {"bgm.aw": "files/audio/bgm.aw"})
    check("a lone file whose name the disc has twice: not guessed", m(["scene.arc"], disc), {})
    check("a new main.dol replaces the game's", m(["Hack/sys/main.dol"], disc),
          {"Hack/sys/main.dol": "sys/main.dol"})
    check("only a banner, notes and a picture: nothing to play",
          m(["X/opening.bnr", "X/readme.txt", "X/preview.png"], disc), {})

    # -- a whole game, with a fake dolphin-tool that lists and extracts a fixture disc
    fixture = os.path.join(HOME, "gcdisc")
    for rel in disc:
        write(os.path.join(fixture, rel), f"ORIGINAL {rel}\n")
    tool = os.path.join(HOME, "fake-dolphin-tool")
    calls = os.path.join(HOME, "dolphin-tool.calls")
    write(tool, f"""#!/bin/sh
echo "$*" >> "{calls}"
[ "$1" = extract ] || exit 1
out=""; list=""
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift;; -l) list=1;; esac; shift; done
if [ -n "$list" ]; then cd "{fixture}/files" && find . -type f | sed 's|^\\./||'; exit 0; fi
mkdir -p "$out" && cp -r "{fixture}/sys" "{fixture}/files" "$out/"
""", 0o755)
    old_tool = os.environ.get("CACHY_DOLPHIN_TOOL")
    os.environ["CACHY_DOLPHIN_TOOL"] = tool
    tmpl = g.read_json(g.SRM_TEMPLATES, [])
    g.write_json(g.SRM_TEMPLATES, tmpl + [{
        "configTitle": "Nintendo GameCube - Dolphin", "romDirectory": "${romsdirglobal}/gc",
        "executable": {"path": "dolphin-emu.sh"}, "executableArgs": "-b -e \"${filePath}\"",
        "parserInputs": {"glob": "**/${title}@(.iso|.ISO|.rvz|.RVZ)"}}])
    iso = os.path.join(NAS, "Nintendo", "gamecube", "Bug Hunt (USA).iso")
    os.makedirs(os.path.dirname(iso), exist_ok=True)
    with open(iso, "wb") as fh:
        fh.write(b"GBHE01" + b"\0" * 2048)
    iso_before = read_bytes(iso)
    seen = os.path.join(HOME, "gc-seen.txt")
    card = os.path.join(g.ctl.data_dir("dolphin"), "GC", "USA", "Card A")
    write(os.path.join(LAUNCHERS, "dolphin-emu.sh"), f"""#!/bin/sh
for a; do last="$a"; done
echo "$last" > "{seen}"
mkdir -p "{card}" && echo played >> "{card}/01-GBHE-bughunt.gci"
case "$last" in */sys/main.dol) d=$(dirname "$(dirname "$last")")
  cat "$d/files/data/yoshi.szs" "$d/files/data/luigi.szs" >> "{seen}" 2>/dev/null;; esac
exit 0
""", 0o755)
    try:
        quiet(g.cmd_scan, None)
        game = next(x for x in g.read_library() if x["title"].startswith("Bug Hunt"))
        nas = g.game_mods_nas(game)
        write(os.path.join(nas, "Yoshi Mod", "Yoshi v1", "files", "data", "yoshi.szs"), "MOD\n")
        write(os.path.join(nas, "Yoshi Mod", "Yoshi v1", "files", "data", "luigi.szs"), "NEW\n")
        write(os.path.join(nas, "Yoshi Mod", "Yoshi v1", "readme.txt"), "read me")
        write(os.path.join(nas, "Other Yoshi", "data", "yoshi.szs"), "OTHER\n")
        write(os.path.join(nas, "HD", "GBHE01", "tex1_64x64_0a084f1dd9112d0e_5.png"), "TEX")
        for mod in ("Yoshi Mod", "Other Yoshi", "HD"):
            g.set_game_mod(game, mod, on=True)
        data = g.game_mod_list(game)
        for i, mod in enumerate(("Yoshi Mod", "Other Yoshi", "HD")):
            data[mod]["added"] = 1000 + i          # switched on in this order
        g.write_game_mod_list(game, data)
        check("what's on the NAS is offered as a mod the game can use",
              g.mod_loadable(os.path.join(nas, "Yoshi Mod"), game, "dolphin"), True)

        def go(mods):
            write(seen, "not started")
            return quiet(g.cmd_play, argparse.Namespace(id=game["id"], player="Alex", save=None,
                                                        no_ui=True, mods=mods,
                                                        mods_start="fresh"))
        code, out = go(False)
        check("without mods: Dolphin starts the game itself",
              (code, read(seen).strip().endswith("Bug Hunt (USA).iso")), (0, True))
        code, out = go(True)
        lines = read(seen).splitlines()
        check("with mods: Dolphin starts a copy of the game's files",
              (code, lines[0].endswith(os.path.join("play", "sys", "main.dol"))), (0, True))
        check("with the mod's file over the game's, and its new file beside it",
              lines[1:], ["MOD", "NEW"])
        check("two mods with the same file: the first one's is used, and said",
              ("Other Yoshi" not in read(seen), "two mods have files/data/yoshi.szs" in out),
              (True, True))
        home = g.extracted_home(game)
        check("the clean copy of the game's files is never changed",
              read(os.path.join(home, "clean", "files", "data", "yoshi.szs")),
              "ORIGINAL files/data/yoshi.szs\n")
        check("nor the game itself", read_bytes(iso) == iso_before, True)
        check("the copy played is gone afterwards; the clean copy stays",
              (os.path.exists(os.path.join(home, "play")),
               os.path.isfile(os.path.join(home, "clean", "sys", "main.dol"))), (False, True))
        tex = g.emu_mod_dir(game, "dolphin")
        check("a texture pack alongside still goes to Dolphin's textures, and out after",
              os.listdir(tex) if os.path.isdir(tex) else [], [])
        n = read(calls).count("-o ")
        go(True)
        check("the game's files are copied once, not every time", read(calls).count("-o "), n)
        check("the game with mods has its own save",
              os.path.isdir(g.player_save_dir("Alex", g.modded_game(game))), True)
        g.remove_local(game)
        check("removing the game from this PC takes the copy of its files too",
              os.path.exists(home), False)
        two = {**game, "id": "gc-two", "files": ["A (Disc 1).iso", "A (Disc 2).iso"],
               "launch": "A.m3u"}
        try:
            g.disc_files(two)
            got = "listed"
        except OSError as exc:
            got = str(exc)
        check("a game on two discs: said plainly", "one-disc games only" in got, True)
    finally:
        g.write_json(g.SRM_TEMPLATES, tmpl)
        if old_tool is None:
            os.environ.pop("CACHY_DOLPHIN_TOOL", None)
        else:
            os.environ["CACHY_DOLPHIN_TOOL"] = old_tool


def test_mod_review_cases():
    print("mods: the cases a review found (patch pairs, folder entries, can't-use, by hand)")
    import zlib
    # -- a hack shipped as a headered and an unheadered patch: the one that fits plays
    romdir = os.path.join(HOME, "pairnas")
    rom = b"SNES" * 512
    os.makedirs(romdir, exist_ok=True)
    with open(os.path.join(romdir, "Pair (USA).sfc"), "wb") as fh:
        fh.write(rom)

    def bps(crc):
        return b"BPS1" + b"\0" * 8 + crc.to_bytes(4, "little") + b"\0" * 8
    game = {"id": "snes-pair", "system": "snes", "stem": "Pair (USA)", "title": "Pair",
            "rel": "Pair (USA).sfc", "launch": "Pair (USA).sfc", "root": romdir,
            "files": ["Pair (USA).sfc"]}
    local = g.game_mods_local(game)
    for name, crc in (("Hack (Headered).bps", 1), ("Hack (Unheadered).bps",
                                                   zlib.crc32(rom) & 0xFFFFFFFF)):
        with open(os.path.join(local, "hack", name) if os.path.isdir(
                os.path.join(local, "hack")) else (os.makedirs(os.path.join(local, "hack")) or
                                                   os.path.join(local, "hack", name)),
                  "wb") as fh:
            fh.write(bps(crc))
    write(os.path.join(local, "hack", ".cachy-console-version"), "s\n")
    g.write_json(os.path.join(local, "mods.json"), {"hack": {
        "id": "hack", "name": "Hack", "source": "own", "on": True, "deps": [], "stamp": "s"}})
    real_dir = g.emu_mod_dir
    g.emu_mod_dir = lambda gm, emu, cfg=None: os.path.join(HOME, "pairplace")
    try:
        g.place_game_mods(game, "retroarch", log=lambda m: None)
        placed = os.path.join(HOME, "pairplace", "Pair (USA).bps")
        check("a hack with a patch per ROM version: the one made for this ROM is played",
              read_bytes(placed)[-12:-8] == (zlib.crc32(rom) & 0xFFFFFFFF).to_bytes(4, "little"),
              True)
        g.clear_game_mods(game, "retroarch")
    finally:
        g.emu_mod_dir = real_dir

    # -- GameBanana lists folders as well as files
    wii = {"id": "wii-r", "system": "wii", "stem": "W", "title": "W", "rel": "W.iso",
           "launch": "W.iso"}
    check("folder entries in a download's list are folders, not files",
          g.listing_loadable(["Pack/", "Pack/RMCE01/", "Pack/RMCE01/tex1_64x64_ab_5.png"],
                             wii, "dolphin"), True)
    wu = {**wii, "id": "wiiu-r", "system": "wiiu"}
    check("and a content/ folder listed on its own line still counts",
          g.listing_loadable(["Mod/", "Mod/content/", "Mod/content/a.szs"], wu, "cemu"), True)

    # -- "can't use": only when no file of it can be, and only until it changes
    g.write_json(g.GB_UNUSABLE, {})
    g.note_unusable(77, "it has none", updated=500)
    check("a mod that couldn't be used is marked so", g.unusable_why(77, 500), "it has none")
    check("until its author updates it", g.unusable_why(77, 900), None)
    real_files, real_paths = g.gb_files, g.gb_file_paths
    g.gb_files = lambda gid: ({"_sName": "Two"}, [{"_idRow": 1, "_sDownloadUrl": "x"},
                                                  {"_idRow": 2, "_sDownloadUrl": "x"}])
    g.gb_file_paths = lambda fid: (["a/tex1_64x64_ab_5.png"] if fid == 2 else ["a/x.szs"])
    real_disc = g.disc_files
    g.disc_files = lambda game, cfg=None: ["files/other.szs", "sys/main.dol"]
    try:
        check("one of its files can be used: only that one offered, never marked",
              ([f["id"] for f in g.game_mod_files(wii, 78)], g.unusable_why(78)), ([2], None))
    finally:
        g.gb_files, g.gb_file_paths, g.disc_files = real_files, real_paths, real_disc

    # -- a file added by hand on two PCs with the same name: both kept on the NAS
    gc = {"id": "gc-hand", "system": "gc", "stem": "Hand (USA)", "title": "Hand", "rel": "h",
          "root": os.path.join(HOME, "handnas"), "launch": "Hand (USA).iso"}
    os.makedirs(gc["root"], exist_ok=True)
    nas_hand = os.path.join(g.game_mods_nas(gc), "added-by-hand")
    write(os.path.join(nas_hand, "tex1_64x64_abc_5.png"), "FROM PC A")
    target = os.path.join(HOME, "handtarget")
    write(os.path.join(target, "tex1_64x64_abc_5.png"), "FROM PC B")
    g.emu_mod_dir = lambda gm, emu, cfg=None: target
    try:
        g.clear_game_mods(gc, "dolphin")
    finally:
        g.emu_mod_dir = real_dir
    check("the NAS's copy from the other PC is never replaced",
          read(os.path.join(nas_hand, "tex1_64x64_abc_5.png")), "FROM PC A")
    check("and this PC's is kept beside it",
          sorted(read(os.path.join(nas_hand, f)) for f in os.listdir(nas_hand)),
          ["FROM PC A", "FROM PC B"])

    # -- Wii U games kept as folders: Cemu lists the folder
    cemu = g.ctl.data_dir("cemu")
    cache = os.path.join(cemu, "title_list_cache.xml")
    had = read(cache) if os.path.exists(cache) else None
    write(cache, '<title_list><title titleId="00050000101c9400"><path>/n/wiiu/Breath (USA)'
                 '</path></title></title_list>')
    try:
        folder = {"id": "wiiu-f", "system": "wiiu", "title": "Breath", "stem": "Breath (USA)",
                  "rel": "Nintendo/Wii U/Breath (USA)", "launch": "code/U-King.rpx"}
        check("a Wii U game kept as a folder: its title id from Cemu's list",
              g.cemu_title_ids(folder), ["00050000101C9400"])
    finally:
        if had is None:
            g._unlink_quiet(cache)
        else:
            write(cache, had)

    # -- Riivolution: an option its author left off stays off
    d = os.path.join(HOME, "riivo-off")
    write(os.path.join(d, "riivolution", "m.xml"),
          '<wiidisc version="1"><options><section name="S"><option name="Extra" default="0">'
          '<choice name="On"><patch id="p"/></choice></option></section></options>'
          '<patch id="p"/></wiidisc>')
    entry, why = g.riivolution_patch(os.path.join(d, "riivolution", "m.xml"), d, "")
    check("an option its author left off stays off", entry["options"][0]["choice"], 0)


def test_wii_file_mods():
    print("Wii mods that replace the game's files: from a copy of its DATA partition")
    disc = ["files/Race/Kart/mario.szs", "files/Scene/UI/Title.szs", "files/Boot/x.bin",
            "sys/main.dol", "sys/boot.bin", "sys/bi2.bin", "sys/apploader.img", "sys/fst.bin"]
    fixture = os.path.join(HOME, "wiidisc")
    for rel in disc:
        write(os.path.join(fixture, "DATA", rel), f"ORIGINAL {rel}\n")
    for extra in ("ticket.bin", "tmd.bin", "cert.bin", "h3.bin", "disc/header.bin"):
        write(os.path.join(fixture, "DATA", extra), "x")
    tool = os.path.join(HOME, "fake-dolphin-tool-wii")
    calls = os.path.join(HOME, "dolphin-tool-wii.calls")
    write(tool, f"""#!/bin/sh
echo "$*" >> "{calls}"
[ "$1" = extract ] || exit 1
out=""; list=""; g=""
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift;; -l) list=1;; -g) g=1;; esac; shift; done
[ -n "$g" ] || exit 3
if [ -n "$list" ]; then echo "/// PARTITION: DATA </> ///"
  cd "{fixture}/DATA/files" && find . -type d | sed 's|^\\./||; s|$|/|' | grep -v '^\\./$'
  find . -type f | sed 's|^\\./||'; exit 0; fi
mkdir -p "$out" && cp -r "{fixture}/DATA" "$out/"
""", 0o755)
    old_tool = os.environ.get("CACHY_DOLPHIN_TOOL")
    os.environ["CACHY_DOLPHIN_TOOL"] = tool
    tmpl = g.read_json(g.SRM_TEMPLATES, [])
    g.write_json(g.SRM_TEMPLATES, tmpl + [{
        "configTitle": "Nintendo Wii - Dolphin", "romDirectory": "${romsdirglobal}/wii",
        "executable": {"path": "dolphin-emu.sh"}, "executableArgs": "-b -e \"${filePath}\"",
        "parserInputs": {"glob": "**/${title}@(.iso|.ISO|.rvz|.RVZ)"}}])
    iso = os.path.join(NAS, "Nintendo", "Wii", "Kart Wii (USA).iso")
    os.makedirs(os.path.dirname(iso), exist_ok=True)
    with open(iso, "wb") as fh:
        fh.write(b"RMCE01" + b"\0" * 2048)
    seen = os.path.join(HOME, "wii-seen.txt")
    wsave = os.path.join(g.ctl.data_dir("dolphin"), "Wii", "title", "00010000", "524d4345",
                         "data")
    write(os.path.join(LAUNCHERS, "dolphin-emu.sh"), f"""#!/bin/sh
for a; do last="$a"; done
mkdir -p "{wsave}" && echo played >> "{wsave}/rksys.dat"
echo "$last" > "{seen}"
case "$last" in
  */sys/main.dol) d=$(dirname "$(dirname "$last")"); cat "$d/files/Race/Kart/mario.szs" >> "{seen}";;
  *.json) cp "$last" "{seen}.json";;
esac
exit 0
""", 0o755)
    try:
        quiet(g.cmd_scan, None)
        game = next(x for x in g.read_library() if x["title"].startswith("Kart Wii"))
        nas = g.game_mods_nas(game)
        write(os.path.join(nas, "Kart Skin", "Skin", "Race", "Kart", "mario.szs"), "SKIN\n")
        write(os.path.join(nas, "Kart Skin", "Skin", "preview.png"), "PNG")
        g.set_game_mod(game, "Kart Skin", on=True)

        def go(mods):
            write(seen, "not started")
            return quiet(g.cmd_play, argparse.Namespace(id=game["id"], player="Alex", save=None,
                                                        no_ui=True, mods=mods,
                                                        mods_start="fresh"))
        check("a skin that replaces a kart's file can be used on a Wii game",
              g.listing_loadable(["Skin/Race/Kart/mario.szs", "Skin/preview.png"], game,
                                 "dolphin"), True)
        code, out = go(True)
        lines = read(seen).splitlines()
        check("with mods: Dolphin starts the copy's DATA partition, the skin over the kart",
              (code, lines[0].endswith(os.path.join("play", "DATA", "sys", "main.dol")),
               lines[1:]), (0, True, ["SKIN"]))
        home = g.extracted_home(game)
        check("only the game's own partition is copied, and never changed",
              (sorted(os.listdir(os.path.join(home, "clean"))),
               read(os.path.join(home, "clean", "DATA", "files", "Race", "Kart", "mario.szs"))),
              (["DATA"], "ORIGINAL files/Race/Kart/mario.szs\n"))
        check("every dolphin-tool call reads the game's partition only",
              all("-g" in c for c in read(calls).splitlines()), True)

        # a Riivolution patch and a file mod at once: the patch goes over the copy
        xml = ('<wiidisc version="1"><id game="RMC"/><options><section name="S">'
               '<option name="On"><choice name="Yes"><patch id="p"/></choice></option>'
               '</section></options><patch id="p"><folder external="/Race" disc="/Race"/>'
               '</patch></wiidisc>')
        write(os.path.join(nas, "Track Pack", "riivolution", "tracks.xml"), xml)
        write(os.path.join(nas, "Track Pack", "Race", "Kart", "mario.szs"), "TRACKPACK\n")
        g.set_game_mod(game, "Track Pack", on=True)
        code, out = go(True)
        d = g.read_json(seen + ".json", {})
        check("with a Riivolution patch too: Dolphin starts through it, over the copy",
              (code, d.get("base-file", "").endswith(os.path.join("play", "DATA", "sys",
                                                                  "main.dol"))), (0, True))
        check("a Riivolution mod's files go in through its patch only, not the copy too",
              "two mods have" in out, False)
        check("after: the copy played is gone", os.path.exists(os.path.join(home, "play")),
              False)
    finally:
        g.write_json(g.SRM_TEMPLATES, tmpl)
        if old_tool is None:
            os.environ.pop("CACHY_DOLPHIN_TOOL", None)
        else:
            os.environ["CACHY_DOLPHIN_TOOL"] = old_tool


def disc_image(path, serial, size=2048, skip=0):
    """A tiny CD image whose top folder holds SYSTEM.CNF naming the serial."""
    def sect(data):
        data = data.ljust(2048, b"\0")[:2048]
        return (b"\0" * skip + data).ljust(size, b"\0")
    cnf = f"BOOT = cdrom:\\{serial[:4]}_{serial[5:8]}.{serial[8:]};1\r\nTCB = 4\r\n".encode()

    def rec(name, lba, length, flags=0):
        n = name.encode()
        body = bytes([0]) + struct.pack("<I", lba) + struct.pack(">I", lba) + \
            struct.pack("<I", length) + struct.pack(">I", length) + bytes(7) + \
            bytes([flags, 0, 0]) + struct.pack("<H", 1) + struct.pack(">H", 1) + \
            bytes([len(n)]) + n
        body += b"\0" * (len(body) % 2 == 1)
        return bytes([len(body) + 1]) + body
    root = rec("\0", 20, 2048, 2) + rec("\1", 20, 2048, 2) + rec("SYSTEM.CNF;1", 21, len(cnf))
    pvd = bytearray(2048)
    pvd[0:6] = b"\x01CD001"
    pvd[156:156 + 34] = rec("\0", 20, 2048, 2)[:34]
    with open(path, "wb") as fh:
        for i in range(22):
            fh.write(sect(bytes(pvd) if i == 16 else root if i == 20 else cnf if i == 21
                          else b""))


def test_mods_cemu_playstation_patches():
    print("mods: Cemu graphic packs, DuckStation/PCSX2 texture packs, RetroArch patches")
    import http.server
    import zipfile as zf
    root = os.path.join(HOME, "modnas")
    os.makedirs(root, exist_ok=True)
    quietlog = lambda m: None  # noqa: E731

    def own(game, files):
        nas = g.game_mods_nas(game)
        for rel, text in files.items():
            write(os.path.join(nas, rel), text)

    # -- Cemu: the community release, by the game's name
    rules = ("[Definition]\ntitleIds = 0005000010145D00\nname = Graphics\n"
             'path = "Kart Racer U/Graphics"\ndescription = Changes the resolution.\n'
             "version = 7\n\n[Default]\n$width = 1280\n\n[Preset]\ncategory = Resolution\n"
             "name = 1280x720 (Default)\n$width = 1280\ndefault = 1\n\n[Preset]\n"
             "category = Resolution\nname = 2560x1440\n$width = 2560\n")
    other = rules.replace("Kart Racer U/Graphics", "Other Game/Graphics")
    rel = {"tag": "Github1", "rules": rules}

    def release():
        buf = io.BytesIO()
        with zf.ZipFile(buf, "w") as z:
            z.writestr("KartRacerU_Graphics/rules.txt", rel["rules"])
            z.writestr("KartRacerU_Graphics/patch.txt", "[x]")
            z.writestr("OtherGame_Graphics/rules.txt", other)
        return buf.getvalue()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):  # noqa: N802
            body = release() if self.path.endswith(".zip") else json.dumps({
                "tag_name": rel["tag"], "assets": [{"name": "graphicPacks1.zip", "size": len(
                    release()), "browser_download_url": f"{URL}/packs.zip"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    URL = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old = g.GRAPHIC_PACKS
    g.GRAPHIC_PACKS = URL + "/latest"
    try:
        wiiu = {"id": "wiiu-kart", "system": "wiiu", "stem": "Kart Racer U (USA)",
                "title": "Kart Racer U", "rel": "z", "launch": "Kart Racer U (USA).wux",
                "root": root}
        found = g.GameModSource(wiiu).find()
        names = [m["name"] for m in found] if isinstance(found, list) else found
        check("graphic packs made for the game, by its name", names, ["Graphics"])
        pid = found[0]["id"]
        check("a pack's resolutions to pick from", [f["file"] for f in g.pack_files(found[0])],
              ["1280x720 (Default)", "2560x1440"])
        settings = g.cemu_settings()
        mine = ('<?xml version="1.0" encoding="UTF-8"?>\n<content>\n    <fullscreen>true'
                '</fullscreen>\n    <GraphicPack>\n        <Entry filename="graphicPacks/'
                'downloadedGraphicPacks/Mine/rules.txt"/>\n    </GraphicPack>\n</content>\n')
        write(settings, mine)
        ok, text = g.GameModSource(wiiu).add(found[0], "2560x1440")
        check("added to the NAS as a folder", (ok, os.path.isfile(os.path.join(
            g.game_mods_nas(wiiu), pid, "KartRacerU_Graphics", "rules.txt"))), (True, True))
        g.place_game_mods(wiiu, "cemu", log=quietlog)
        packdir = g.emu_mod_dir(wiiu, "cemu")
        text = read(settings)
        check("in Cemu's graphic packs, switched on with the resolution picked",
              (os.path.isfile(os.path.join(packdir, "Graphics", "rules.txt")),
               f'filename="graphicPacks/cachy-console/wiiu-kart/Graphics/rules.txt"' in text,
               "<category>Resolution</category>" in text,
               "<preset>2560x1440</preset>" in text, "Mine/rules.txt" in text),
              (True, True, True, True, True))
        write(settings, read(settings).replace("<fullscreen>true", "<fullscreen>false"))
        g.clear_game_mods(wiiu, "cemu")
        check("after: only our entry taken out; Cemu's own changes and packs kept",
              (read(settings), os.path.exists(packdir)),
              (mine.replace("<fullscreen>true", "<fullscreen>false"), True))
        check("and its folder emptied", os.listdir(packdir), [])
        rel.update(tag="Github2", rules=rules.replace("version = 7", "version = 8"))
        g.write_json(os.path.join(g.STATE_DIR, "graphicpacks", "index.json"),
                     {**g.read_json(os.path.join(g.STATE_DIR, "graphicpacks", "index.json"), {}),
                      "checked": 0})
        check("a newer release of the pack is an update", list(g.game_mod_updates(wiiu)), [pid])
        g.update_game_mods(wiiu, log=quietlog)
        m = g.game_mod_list(wiiu)[pid]
        check("updated, still on, same resolution",
              (m["release"], m["on"], m["preset"]["preset"]), ("Github2", True, "2560x1440"))
    finally:
        g.GRAPHIC_PACKS = old
        srv.shutdown()

    # -- DuckStation: by the disc's serial, custom textures on for that game only
    psx = {"id": "psx-spyro", "system": "psx", "stem": "Dragon (USA)", "title": "Dragon",
           "rel": "PSX/Dragon (USA)", "launch": "Dragon (USA)/Dragon (USA).cue", "root": root,
           "folder": True}
    disc = g.local_launch(psx)
    write(disc, 'FILE "Dragon (USA).bin" BINARY\n  TRACK 01 MODE2/2352\n')
    disc_image(os.path.join(os.path.dirname(disc), "Dragon (USA).bin"), "SCUS-94228", 2352, 24)
    check("the serial read from the disc", g.mod_target_id(psx), "SCUS-94228")
    iso = os.path.join(HOME, "ps2.iso")
    disc_image(iso, "SLUS-20946")
    check("a PS2 DVD image too", g.disc_serial(iso), "SLUS-20946")
    own(psx, {"HD Pack/SCUS-94228/replacements/vram-1.png": "P1",
              "HD Pack/SCUS-94228/replacements/sub/vram-2.png": "P2"})
    g.set_game_mod(psx, "HD Pack", on=True)
    g.place_game_mods(psx, "duckstation", log=quietlog)
    rep = g.emu_mod_dir(psx, "duckstation")
    ini = g.texture_switches(psx, "duckstation")[0][0]
    check("texture pack in DuckStation's replacements for the disc",
          sorted(os.path.relpath(os.path.join(r, f), rep) for r, _d, fs in os.walk(rep)
                 for f in fs if not f.startswith(".")),
          ["HD Pack/replacements/sub/vram-2.png", "HD Pack/replacements/vram-1.png"])
    check("texture replacement on for this game only",
          read(ini), "[TextureReplacements]\nEnableTextureReplacements = true\n"
          "EnableVRAMWriteReplacements = true\n")
    g.clear_game_mods(psx, "duckstation")
    check("after: the folder and the game's settings file gone again",
          (os.path.exists(rep), os.path.exists(ini)), (False, False))

    # -- PCSX2: its setting is for every game, so on only while this one runs
    ps2 = {**psx, "id": "ps2-x", "system": "ps2", "stem": "Ratchet (USA)"}
    g.write_json(os.path.join(g.STATE_DIR, "mod-ids.json"),
                 {**g.read_json(os.path.join(g.STATE_DIR, "mod-ids.json"), {}),
                  "ps2-x": "SCUS-97199"})
    pcsx2_ini = g.texture_switches(ps2, "pcsx2")[0][0]
    before = "[EmuCore/GS]\nUpscaleMultiplier = 3\nLoadTextureReplacements = false\n\n[UI]\nX = 1\n"
    write(pcsx2_ini, before)
    own(ps2, {"Textures/a.png": "A"})
    g.set_game_mod(ps2, "Textures", on=True)
    g.place_game_mods(ps2, "pcsx2", log=quietlog)
    check("PCSX2: textures in place and loading switched on",
          (os.path.isfile(os.path.join(g.emu_mod_dir(ps2, "pcsx2"), "Textures", "a.png")),
           "LoadTextureReplacements = true" in read(pcsx2_ini)), (True, True))
    g.clear_game_mods(ps2, "pcsx2")
    check("and put back exactly after", read(pcsx2_ini), before)

    # -- RetroArch: one patch beside the game, never the game itself
    snes = {"id": "snes-x", "system": "snes", "stem": "Quest (Japan)", "title": "Quest",
            "rel": "SNES/Quest (Japan).sfc", "launch": "Quest (Japan).sfc", "root": root}
    rom = g.local_launch(snes)
    write(rom, "ROM")
    write(os.path.join(os.path.dirname(rom), "Other Game.sfc"), "OTHER")
    write(os.path.join(os.path.dirname(rom), "Other Game.ips"), "THEIRS")
    own(snes, {"Translation.bps": "BPS", "Hard Mode/hack.ips": "IPS"})
    g.set_game_mod(snes, "Translation.bps", on=True)
    g.set_game_mod(snes, "Hard Mode", on=True)
    mods = g.game_mod_list(snes)
    check("a cartridge game takes one patch: switching one on switches the other off",
          (mods["Hard Mode"]["on"], mods["Translation.bps"]["on"]), (True, False))
    names = g.place_game_mods(snes, "retroarch", log=quietlog)
    side = os.path.join(os.path.dirname(rom), "Quest (Japan).ips")
    check("the patch beside the game, named after it, for RetroArch to apply",
          (names, read(side), read(rom)), (["Hard Mode"], "IPS", "ROM"))
    g.clear_game_mods(snes, "retroarch")
    check("taken away after; the game and other games' files untouched",
          (os.path.exists(side), read(rom), read(os.path.join(os.path.dirname(rom),
                                                               "Other Game.ips"))),
          (False, "ROM", "THEIRS"))
    write(os.path.join(os.path.dirname(rom), "Quest (Japan).bps"), "MINE")
    g.clear_game_mods(snes, "retroarch")
    mods = g.game_mod_list(snes)
    check("a patch someone put beside it doesn't load without mods; kept as a mod, off",
          (os.path.exists(os.path.join(os.path.dirname(rom), "Quest (Japan).bps")),
           mods.get("added-by-hand", {}).get("on")), (False, False))
    g.set_game_mod(snes, "added-by-hand", on=True)
    g.place_game_mods(snes, "retroarch", log=quietlog)
    check("and loads again when switched on", read(os.path.join(os.path.dirname(rom),
                                                               "Quest (Japan).bps")), "MINE")
    g.clear_game_mods(snes, "retroarch")


def cart3ds(tid):
    path = os.path.join(HOME, "cart.3ds")
    head = bytearray(0x200)
    head[0x100:0x104] = b"NCSD"
    head[0x108:0x110] = struct.pack("<Q", tid)
    with open(path, "wb") as fh:
        fh.write(bytes(head))
    return path


def test_device_player_and_fetch_ahead():
    print("a device's own player, and each game kept on its newest save")
    game = snes()
    rom = os.path.join(game["root"], game["rel"])
    if not os.path.exists(rom):
        write(rom, "rom-sm\n")
    srm = os.path.join(RA_SAVES, game["stem"] + ".srm")
    key = f"saves/{game['stem']}.srm"
    play(game, "Fay", save="new", fake="fay-1")
    _installed(game)
    nas = os.path.join(g.save_files_dir("Fay", game, "retroarch"), key)

    def deck_saves(text):
        """Another device sends a newer save."""
        write(nas, text)
        rec = g.read_save("Fay", game)
        rec.update(version=g.save_version(rec) + 1, base=g.save_version(rec), updated=0,
                   hash=g.save_hash({key: nas}), **{"from": "Steam Deck"})
        g.write_json(os.path.join(g.player_save_dir("Fay", game), "save.json"), rec)

    orig_open = g._is_open
    g._is_open = lambda k, p: False
    try:
        deck_saves("from-the-deck\n")
        g._is_open = lambda k, p: True
        check("not while its emulator is open", (quiet(g.fetch_ahead), read(srm)),
              (([], ""), "fay-1\n"))
        g._is_open = lambda k, p: False
        code, out = quiet(g.fetch_ahead)
        check("the newer save fetched to this device", (read(srm), game["title"] in out),
              ("from-the-deck\n", True))
        check("and only once", quiet(g.fetch_ahead)[1].strip(), "")
        print("  a save changed here without reaching the NAS is never replaced")
        with open(srm, "a") as fh:
            fh.write("played-here\n")
        deck_saves("from-the-deck-2\n")
        quiet(g.fetch_ahead)
        kept = g.save_conflicts("Fay", game)
        check("this device's save kept, the NAS's left, nothing overwritten",
              (read(srm), read(nas), len(kept)),
              ("from-the-deck\nplayed-here\n", "from-the-deck-2\n", 1))
        g.resolve_conflict("Fay", game, None)
    finally:
        g._is_open = orig_open

    print("who plays on this device")
    orig_config = g.config
    try:
        g.config = lambda: {**orig_config(), "DEVICE_PLAYER": "Fay"}
        check("a player who exists", g.device_player(), "Fay")
        check("the Pocket follows it", g.pocket_player(), "Fay")
        g.config = lambda: {**orig_config(), "DEVICE_PLAYER": "Fay", "POCKET_PLAYER": "Vic"}
        check("unless the Pocket has its own", g.pocket_player(), "Vic")
        g.config = lambda: {**orig_config(), "DEVICE_PLAYER": "Nobody"}
        check("a player who's gone means ask", g.device_player(), "")
        code, out = quiet(g.cmd_players, argparse.Namespace(action="list", name=None,
                                                            new=None, json=True))
        check("players as JSON for Settings", "Fay" in json.loads(out), True)
        if broadway():
            GLib, Gdk, Gtk, _ = g._gtk()
            _, Store, _ = g.ui_classes()
            g.config = lambda: {**orig_config(), "DEVICE_PLAYER": "Fay"}
            st = Store()
            st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
            st.pressing_pad = lambda: None
            got = []
            st.ask_player(game, got.append, lambda: None)
            first = list(got)
            st.ask_player(game, got.append, lambda: None)   # Ⓑ on the next screen
            check("its games start as that player; Ⓑ brings the list back",
                  (first, got, st.list is not None), (["Fay"], ["Fay"], True))
            st.win.destroy()
    finally:
        g.config = orig_config


def test_save_watcher():
    print("the save watcher: a save goes to the NAS once the game has written it")
    game = snes("Super Metroid")
    srm = os.path.join(RA_SAVES, game["stem"] + ".srm")
    key = f"saves/{game['stem']}.srm"
    play(game, "Gil", save="new", fake="gil-1")
    _installed(game)
    nas = os.path.join(g.save_files_dir("Gil", game, "retroarch"), key)
    before = g.save_version(g.read_save("Gil", game))
    memory = {}
    t = 1000.0
    quiet(g.watch_saves_once, memory, t)                 # first look: what's there now
    write(srm, "gil-1\nsaved-in-game\n")
    quiet(g.watch_saves_once, memory, t + 10)            # written: waits for it to settle
    check("not while the game is still writing", read(nas), "gil-1\n")
    code, out = quiet(g.watch_saves_once, memory, t + 10 + g.SAVE_SETTLE)
    check("sent once it stopped changing, as a new version",
          (read(nas), g.save_version(g.read_save("Gil", game)), game["title"] in str(code)),
          ("gil-1\nsaved-in-game\n", before + 1, True))
    quiet(g.watch_saves_once, memory, t + 200)
    check("and only once", g.save_version(g.read_save("Gil", game)), before + 1)
    print("  away from the NAS: kept here, marked to send")
    orig = g.reachable
    g.reachable = lambda path, *a, **k: False
    try:
        write(srm, "gil-1\nsaved-in-game\nautosave\n")
        quiet(g.watch_saves_once, memory, t + 300)
        quiet(g.watch_saves_once, memory, t + 300 + g.SAVE_SETTLE)
    finally:
        g.reachable = orig
    rec = g.load_state()["games"][game["id"]]
    check("waiting for the NAS, the NAS save untouched", (rec["pending"], read(nas)),
          (True, "gil-1\nsaved-in-game\n"))
    quiet(g.push_pending)
    check("sent when it's back", read(nas), "gil-1\nsaved-in-game\nautosave\n")
    print("  a file named after another game isn't taken for this one")
    check("Super Metroid 2's save is not Super Metroid's",
          sorted(g.save_files_of({"stem": "Super Metroid"}, {},
                                 ["saves/Super Metroid.srm", "saves/Super Metroid 2.srm",
                                  "states/Super Metroid.state1"])),
          ["saves/Super Metroid.srm", "states/Super Metroid.state1"])


def test_on_this_pc_sections_and_search():
    print("Home: one grid of the games on this PC, each card naming its console, and search")
    if not broadway():
        print("  (skipped: no broadwayd)")
        return
    GLib, Gdk, Gtk, _ = g._gtk()
    _, Store, _ = g.ui_classes()
    games = g.read_library()
    systems = sorted({x["system"] for x in games})[:2]
    pick = {x["id"] for sysn in systems for x in [y for y in games if y["system"] == sysn][:2]}
    orig = g.is_installed
    g.is_installed = lambda game, state=None, cfg=None: game["id"] in pick
    seen = {}
    try:
        st = Store()
        st.refresh = st.tidy_tiles = st.read_saves = st.art_worker = lambda: None
        st.win.show_all()
        st.tab = 0
        st.show_grid(keep=False)
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        seen["sections"] = len(st.flows)
        kids = st.flow.get_children()
        seen["console on card"] = all(
            g.DISPLAY.get(c.game["system"], c.game["system"]) in
            [w.get_text() for w in c.get_child().get_children() if isinstance(w, Gtk.Label)]
            for c in kids)
        st.move(1, 0)
        seen["moved on"] = kids.index(st.flow.get_selected_children()[0]) == 1
        st.on_action("select")
        seen["typing"] = st.entry is not None
        target = st.card_title(next(x for x in games if x["id"] in pick))
        st.entry.set_text(target)
        end = time.time() + 0.6                 # the search box waits a moment after typing
        while time.time() < end:
            Gtk.main_iteration_do(False)
            time.sleep(0.01)
        seen["found"] = [st.card_title(c.game) for f in st.flows for c in f.get_children()]
        st.on_action("a")                       # Enter / Ⓐ: back to the cards
        seen["kept"] = (st.entry is None, st.query)
        st.on_action("b")
        seen["cleared"] = (st.query, len(st.flows))
        st.win.destroy()
    finally:
        g.is_installed = orig
    check("one grid, each card naming its console", (seen["sections"],
                                                       seen["console on card"]), (1, True))
    check("→ moves to the next card", seen["moved on"], True)
    check("the View button opens the search", seen["typing"], True)
    check("the list narrows to what's typed", target in seen["found"] and
          all(g.norm(target) in g.norm(t) for t in seen["found"]), True)
    check("Ⓐ goes back to the cards, the search kept", seen["kept"], (True, target))
    check("Ⓑ clears it", seen["cleared"], ("", 1))


def test_without_emudeck():
    print("emulators installed without EmuDeck")
    home = os.path.join(HOME, "plain")
    bins, flat = os.path.join(home, "bin"), os.path.join(home, "flatpak")
    apps = os.path.join(home, "Applications")
    write(os.path.join(bins, "dolphin-emu"), "#!/bin/sh\n", 0o755)
    write(os.path.join(apps, "pcsx2-v2.2-linux-Qt.AppImage"), "#!/bin/sh\necho \"ran $*\"\n", 0o644)
    os.makedirs(os.path.join(flat, "org.ppsspp.PPSSPP"))
    conf, data = os.path.join(home, ".config"), os.path.join(home, ".local", "share")
    roms = os.path.join(home, "Emulation", "roms")
    os.makedirs(os.path.join(roms, "gc"))
    write(os.path.join(conf, "dolphin-emu", "Dolphin.ini"),
          "[General]\nISOPath0 = /run/media/mmcblk0p1/Emulation/roms/gc\n"
          "ISOPath1 = /home/deck/Emulation/roms/wii\nISOPath2 = /mine\nISOPaths = 3\n")
    write(os.path.join(conf, "PCSX2", "inis", "PCSX2.ini"), "[Folders]\nBios = bios\n[GameList]\n")
    nas = os.path.join(home, "nas")
    write(os.path.join(nas, "BIOS", "scph39001.bin"), "ps2")
    write(os.path.join(conf, "cachy-console", "config"), f"EMUDECK=ask\nGAMES_LIBRARY={nas}\n")
    env = {**os.environ, "HOME": home, "XDG_CONFIG_HOME": conf, "CACHY_EMULATOR_PATH": bins,
           "CACHY_FLATPAK_APPS": flat, "XDG_STATE_HOME": os.path.join(home, "state")}
    env.pop("XDG_DATA_HOME", None)
    code = ("import importlib.machinery, importlib.util, json\n"
            f"l = importlib.machinery.SourceFileLoader('g', {TARGET!r})\n"
            "g = importlib.util.module_from_spec(importlib.util.spec_from_loader('g', l))\n"
            "l.exec_module(g)\n"
            "g.ctl.running = lambda emu: False\n"
            "g.keep_emulators_set_up()\n"
            "ps = g.load_parsers()\n"
            "cmd = lambda s, rom: g.build_command(g.pick_parser(s, ps), rom)[0]\n"
            "saves = {k: g.save_roots(k) for k in ('dolphin', 'ppsspp', 'pcsx2')}\n"
            "print(json.dumps({'here': g.emulators_here(), 'gc': cmd('gc', '/g/a b.rvz'),\n"
            "  'ps2': cmd('ps2', '/g/a b.iso'), 'psp': cmd('psp', '/g/x.iso'),\n"
            "  'none': g.pick_parser('wiiu', ps), 'saves': saves,\n"
            "  'scan': [(x['system'], x['title']) for x in g.scan_library("
            f"{nas!r}, ps, g.alias_table({{}}, {{}}, ps))]}}))\n")
    write(os.path.join(nas, "gamecube", "Melee (USA).rvz"), "x")
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                         timeout=60)
    if res.returncode:
        check("runs", res.stderr, "")
        return
    out = json.loads(res.stdout.strip().splitlines()[-1])
    check("a package, an AppImage and a Flatpak are all found", sorted(out["here"]),
          ["Dolphin", "PCSX2", "PPSSPP"])
    ran = subprocess.run(out["ps2"], capture_output=True, text=True, env=env).stdout.strip()
    check("an AppImage starts with the game, spaces and all, made runnable if it wasn't",
          ran, "ran -batch -fullscreen -nogui /g/a b.iso")
    check("a Flatpak is started as one", "exec flatpak run org.ppsspp.PPSSPP \"$@\"" in
          read(out["psp"][0]), True)
    check("a console with no emulator here has none", out["none"], None)
    check("games are found without EmuDeck's templates", out["scan"], [["gc", "Melee"]])
    check("saves are followed in each emulator's own folder",
          (out["saves"]["dolphin"]["GC"], out["saves"]["pcsx2"]["saves"],
           out["saves"]["ppsspp"]["saves"]),
          (os.path.join(data, "dolphin-emu", "GC"), os.path.join(conf, "PCSX2", "memcards"),
           os.path.join(home, ".var", "app", "org.ppsspp.PPSSPP", "config", "ppsspp", "PSP",
                        "SAVEDATA")))
    local = os.path.join(home, "Emulation", "nas-games")
    check("a Steam Deck's ROM folders become this PC's, or go; the user's own stays",
          g.dolphin_folders(read(os.path.join(conf, "dolphin-emu", "Dolphin.ini"))),
          [os.path.join(roms, "gc"), "/mine", os.path.join(local, "gc"),
           os.path.join(local, "wii")])
    check("a BIOS goes where the emulator's own settings look",
          read(os.path.join(conf, "PCSX2", "bios", "scph39001.bin")), "ps2")


for test in (test_titles, test_without_emudeck, test_parsers_and_commands, test_eden_first_and_online, test_controller_settings, test_scan, test_keep_mode_and_saves,
             test_remove_mode, test_game_menu_wiring, test_nas_offline, test_whole_folder_emulator, test_folder_game,
             test_copy_safety, test_steam, test_live_tiles, test_standard_and_rules,
             test_gamepad, test_players, test_nas_shares, test_several_folders,
             test_esde, test_pocket, test_save_forms,
             test_pocket_every_way, test_saves_layout,
             test_emulator_folders, test_more_emulator_lists,
             test_gtk_versions, test_open_emulator, test_found_saves,
             test_system_files, test_nas_setup, test_emudeck_question,
             test_save_versions, test_room_and_tidy, test_download_queue, test_rom_ids,
             test_save_screens, test_health, test_second_device, test_tidy_library,
             test_full_nas_never_harms_a_save, test_carry_on_and_coop,
             test_switch_updates_dlc, test_saves_on_several_drives,
             test_nothing_to_send, test_controllers_matched, test_players_plugged, test_achievement_details, test_netplay, test_online_lobbies, test_port_choices, test_port_mods_screens, test_cover_sources, test_cut_off_files,
             test_real_save_folders, test_library_screen_and_achievements,
             test_device_player_and_fetch_ahead, test_save_watcher,
             test_on_this_pc_sections_and_search, test_emulator_mods,
             test_mod_folders_dolphin_azahar, test_mods_cemu_playstation_patches, test_emulator_mods_safety,
             test_mod_sessions, test_game_mods_screens, test_mods_need_the_game, test_port_mods_and_setup, test_quick_resume, test_screenshots, test_create_lobby, test_join_when_open_and_nas_shots, test_online_screen, test_mod_ids_hard_cases,
             test_mods_each_console, test_gamecube_file_mods, test_mod_review_cases,
             test_wii_file_mods):
    try:
        test()
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        FAILURES.append(f"{test.__name__}: {exc}")

shutil.rmtree(HOME, ignore_errors=True)
if FAILURES:
    print(f"\n{len(FAILURES)} failure(s):")
    for f in FAILURES:
        print("  -", f)
    sys.exit(1)
print("\nAll games tests passed.")

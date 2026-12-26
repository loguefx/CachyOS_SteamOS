#!/usr/bin/env python3
"""cachy-console-emudeck: EmuDeck's folders, new ROMs into Steam, ROMs from a
NAS, and saves kept on the NAS like a local cloud save.

Everything runs in a throwaway home with a fake Steam ROM Manager and a NAS
that is just another folder; the Steam and game checks are stubbed, since the
machine running the tests may well have Steam open.
"""

import argparse
import importlib.machinery
import importlib.util
import io
import contextlib
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "..", "bin", "cachy-console-emudeck")
# Set before the tool loads: it and every tool it loads find their folders
# from these, never the real ones.
HOME_DIR = tempfile.mkdtemp()
os.environ.update(HOME=HOME_DIR, XDG_CONFIG_HOME=os.path.join(HOME_DIR, ".config"),
                  XDG_STATE_HOME=os.path.join(HOME_DIR, ".local", "state"),
                  XDG_DATA_HOME=os.path.join(HOME_DIR, ".local", "share"))
os.environ["CACHY_DECOMPS_TOOL"] = ""    # never the expansion added on this PC
loader = importlib.machinery.SourceFileLoader("ced", TARGET)
ed = importlib.util.module_from_spec(importlib.util.spec_from_loader("ced", loader))
loader.exec_module(ed)

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def write(path, text="x", mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def read(path):
    with open(path) as fh:
        return fh.read()


def quiet(func, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = func(*args)
    return code, out.getvalue()


home = HOME_DIR
ed.HOME = home
ed.EMUDECK_DIR = os.path.join(home, ".config", "EmuDeck")
ed.EMUDECK_SETTINGS = os.path.join(ed.EMUDECK_DIR, "settings.sh")
ed.CONFIG_PATH = os.path.join(home, ".config", "cachy-console", "config")
ed.STATE_DIR = os.path.join(home, ".local", "state", "cachy-console")
ed.ROMS_STAMP = os.path.join(ed.STATE_DIR, "emudeck-roms.sha1")
ed.steam_running = lambda: False
ed.game_running = lambda: False


def config(text):
    write(ed.CONFIG_PATH, text)


print("EmuDeck's folders")
paths = ed.emudeck_paths()
check("with no EmuDeck settings, its own defaults under ~/Emulation",
      (paths["romsPath"], paths["srm"]),
      (os.path.join(home, "Emulation", "roms"),
       os.path.join(home, "Emulation", "tools", "Steam-ROM-Manager.AppImage")))
emu = os.path.join(home, "Games", "Emulation")
write(ed.EMUDECK_SETTINGS, f'#!/bin/bash\nexpert=false\nemulationPath="$HOME/Games/Emulation"\n'
      f"romsPath=$HOME/Games/Emulation/roms\ntoolsPath='{emu}/tools'\n"
      "savesPath=~/Games/Emulation/saves\nrm -rf / # never run, only read\n")
paths = ed.emudeck_paths()
check("a moved Emulation folder is read from settings.sh, $HOME, ~ and quotes and all",
      (paths["emulationPath"], paths["romsPath"], paths["toolsPath"], paths["savesPath"]),
      (emu, f"{emu}/roms", f"{emu}/tools", f"{emu}/saves"))
check("and Steam ROM Manager and the launchers follow the tools folder",
      (paths["srm"], paths["launchers"]),
      (f"{emu}/tools/Steam-ROM-Manager.AppImage", f"{emu}/tools/launchers"))

print()
print("noticing new ROMs")
roms = paths["romsPath"]
write(os.path.join(roms, "gc", "Melee.iso"), "melee")
check("never run before means changed", ed.roms_changed(roms), True)
ed.write_stamp(roms)
check("after a run, the same ROMs are not a change", ed.roms_changed(roms), False)
write(os.path.join(roms, "wii", "Brawl.iso"), "brawl")
check("a new ROM is", ed.roms_changed(roms), True)
ed.write_stamp(roms)
os.symlink(roms, os.path.join(roms, "wii", "loop"))
check("a link back up the tree is walked once, not forever", ed.roms_changed(roms), False)

print()
print("adding new ROMs to Steam (Steam ROM Manager)")
calls = os.path.join(home, "srm-calls")
fake_srm = paths["srm"]


def make_srm(body="exit 0"):
    write(fake_srm, f'#!/usr/bin/env bash\necho "$@" >> "{calls}"\n{body}\n')
    os.chmod(fake_srm, 0o755)


def srm_calls():
    try:
        return read(calls).split("\n")[:-1]
    except OSError:
        return []


args = argparse.Namespace(force=False, timeout=10)
os.remove(os.path.join(roms, "wii", "loop"))
code, _ = quiet(ed.cmd_update_games, args)
check("with no Steam ROM Manager installed there is nothing to do, and that is fine",
      (code, srm_calls()), (0, []))
make_srm()
ed.steam_running = lambda: True
code, _ = quiet(ed.cmd_update_games, args)
check("with Steam running it refuses: Steam ROM Manager needs Steam closed",
      (code, srm_calls()), (1, []))
ed.steam_running = lambda: False
code, out = quiet(ed.cmd_update_games, args)
check("unchanged ROMs skip it, so an ordinary start never waits",
      (code, srm_calls(), "No new ROMs" in out), (0, [], True))
write(os.path.join(roms, "ps2", "Okami.iso"), "okami")
code, _ = quiet(ed.cmd_update_games, args)
check("a new ROM runs `Steam-ROM-Manager.AppImage add`", (code, srm_calls()), (0, ["add"]))
check("and remembers the ROMs it added", ed.roms_changed(roms), False)
write(os.path.join(roms, "ps2", "Ico.iso"), "ico")
make_srm("exit 3")
code, _ = quiet(ed.cmd_update_games, args)
check("a failed run is reported and not remembered, so it is tried again next time",
      (code, ed.roms_changed(roms)), (1, True))
make_srm("sleep 5")
code, out = quiet(ed.cmd_update_games, argparse.Namespace(force=False, timeout=0.5))
check("a run that hangs is cut off at its timeout and console mode carries on",
      (code, "longer than" in out), (1, True))
make_srm()
os.remove(calls)
code, _ = quiet(ed.cmd_update_games, argparse.Namespace(force=True, timeout=10))
check("--force runs it even with nothing new", srm_calls(), ["add"])

if not shutil.which("rsync"):
    print("\n  (rsync is not installed here; the NAS copies are not tested)")
else:
    print()
    print("ROMs from the NAS")
    nas = os.path.join(home, "nas")
    nas_roms = os.path.join(nas, "roms")
    write(os.path.join(nas_roms, "gc", "Melee.iso"), "melee from the NAS, different")
    write(os.path.join(nas_roms, "gba", "Minish Cap.gba"), "minish")
    write(os.path.join(roms, "local-only", "Homebrew.nes"), "mine")
    config("EMUDECK=on\n")
    code, out = quiet(ed.cmd_sync_roms, argparse.Namespace())
    check("with no NAS folder set, nothing is copied and that is not an error",
          (code, os.path.exists(os.path.join(roms, "gba"))), (0, False))
    config(f"EMUDECK=on\nEMUDECK_ROMS_FROM={nas}/gone\n")
    code, out = quiet(ed.cmd_sync_roms, argparse.Namespace())
    check("a NAS folder that is not there is said plainly", (code, "not reachable" in out),
          (1, True))
    config(f"EMUDECK=on\nEMUDECK_ROMS_FROM={nas_roms}\n")
    code, _ = quiet(ed.cmd_sync_roms, argparse.Namespace())
    check("a ROM only on the NAS is copied to the PC",
          (code, read(os.path.join(roms, "gba", "Minish Cap.gba"))), (0, "minish"))
    check("a ROM already on the PC is never overwritten",
          read(os.path.join(roms, "gc", "Melee.iso")), "melee")
    check("and nothing on the PC is deleted for not being on the NAS",
          os.path.exists(os.path.join(roms, "local-only", "Homebrew.nes")), True)
    check("which is a change console mode will add to Steam next time",
          ed.roms_changed(roms), True)

    print()
    print("saves kept on the NAS")
    saves = paths["savesPath"]
    store = os.path.join(nas, "saves")
    os.makedirs(store)
    now = time.time()
    # EmuDeck keeps some saves behind links into an emulator's own folder.
    real = os.path.join(home, ".var", "app", "dolphin", "GC")
    write(os.path.join(real, "MemoryCardA.raw"), "card v1", now - 300)
    os.makedirs(saves, exist_ok=True)
    os.symlink(real, os.path.join(saves, "dolphin-gc"))
    write(os.path.join(saves, "pcsx2", "Okami.ps2"), "okami pc", now - 100)
    write(os.path.join(store, "current", "pcsx2", "Okami.ps2"), "okami newer elsewhere", now)
    config(f"EMUDECK=on\nEMUDECK_SAVES_TO={store}\n")
    code, _ = quiet(ed.cmd_push_saves, argparse.Namespace(timeout=30))
    check("after playing, saves go to the NAS -- the files behind EmuDeck's links too",
          (code, read(os.path.join(store, "current", "dolphin-gc", "MemoryCardA.raw"))),
          (0, "card v1"))
    check("a newer save already on the NAS is never overwritten by an older one",
          read(os.path.join(store, "current", "pcsx2", "Okami.ps2")), "okami newer elsewhere")
    write(os.path.join(real, "MemoryCardA.raw"), "card v2", now + 60)
    code, _ = quiet(ed.cmd_push_saves, argparse.Namespace(timeout=30))
    hist = os.listdir(os.path.join(store, "history"))
    check("and a save the next session replaces on the NAS is kept, dated",
          (read(os.path.join(store, "current", "dolphin-gc", "MemoryCardA.raw")), len(hist),
           read(os.path.join(store, "history", hist[0], "dolphin-gc", "MemoryCardA.raw"))),
          ("card v2", 1, "card v1"))

    ed.game_running = lambda: True
    code, out = quiet(ed.cmd_pull_saves, argparse.Namespace(timeout=30))
    check("with a game open, saves are never pulled in under it",
          (code, read(os.path.join(saves, "pcsx2", "Okami.ps2"))), (1, "okami pc"))
    ed.game_running = lambda: False
    code, _ = quiet(ed.cmd_pull_saves, argparse.Namespace(timeout=30))
    check("before playing, a newer save from the NAS comes to the PC",
          (code, read(os.path.join(saves, "pcsx2", "Okami.ps2"))), (0, "okami newer elsewhere"))
    check("written through EmuDeck's link, which stays a link",
          os.path.islink(os.path.join(saves, "dolphin-gc")), True)
    local_hist = os.path.join(ed.STATE_DIR, "save-history")
    stamp = os.listdir(local_hist)[0]
    check("and the PC's older copy is kept in the local history first",
          read(os.path.join(local_hist, stamp, "pcsx2", "Okami.ps2")), "okami pc")
    write(os.path.join(saves, "pcsx2", "Okami.ps2"), "played on, newest", now + 600)
    quiet(ed.cmd_pull_saves, argparse.Namespace(timeout=30))
    check("a save newer on the PC than on the NAS is left alone",
          read(os.path.join(saves, "pcsx2", "Okami.ps2")), "played on, newest")

    code, out = quiet(ed.cmd_history, argparse.Namespace())
    check("history lists both places' dated folders",
          ("(NAS)" in out, "(PC)" in out), (True, True))
    nas_stamp = hist[0]
    code, out = quiet(ed.cmd_restore_saves, argparse.Namespace(stamp=nas_stamp))
    check("restore-saves puts a dated set back",
          (code, read(os.path.join(real, "MemoryCardA.raw"))), (0, "card v1"))
    befores = [d for d in os.listdir(local_hist) if d.endswith("-before-restore")]
    check("keeping what it replaced, in case the restore was the mistake",
          bool(befores) and read(os.path.join(local_hist, befores[0], "dolphin-gc",
                                              "MemoryCardA.raw")), "card v2")
    code, out = quiet(ed.cmd_restore_saves, argparse.Namespace(stamp="1999-01-01_000000"))
    check("an unknown stamp is refused", code, 1)
    ed.game_running = lambda: True
    code, _ = quiet(ed.cmd_restore_saves, argparse.Namespace(stamp=nas_stamp))
    check("and nothing is restored with a game open", code, 1)
    ed.game_running = lambda: False

    print()
    print("console mode's two hooks")
    order = []
    real_pull, real_push = ed.cmd_pull_saves, ed.cmd_push_saves
    real_update, real_sync = ed.cmd_update_games, ed.cmd_sync_roms
    ed.cmd_pull_saves = lambda a: order.append("pull") or 0
    ed.cmd_push_saves = lambda a: order.append("push") or 0
    ed.cmd_update_games = lambda a: order.append("update") or 0
    ed.cmd_sync_roms = lambda a: order.append("sync") or 0
    real_load = ed.load_tool
    ed.load_tool = lambda name: argparse.Namespace(
        hand_over_automap=lambda: order.append("automap") or [])
    config(f"EMUDECK=off\nEMUDECK_SAVES_TO={store}\nEMUDECK_ROMS_FROM={nas_roms}\n")
    ed.cmd_before_session(argparse.Namespace())
    ed.cmd_after_session(argparse.Namespace())
    check("with EMUDECK off, neither hook does anything", order, [])
    config(f"EMUDECK=on\nEMUDECK_SAVES_TO={store}\nEMUDECK_ROMS_FROM={nas_roms}\n")
    ed.cmd_before_session(argparse.Namespace())
    check("starting: saves first, so a game launched at once has the newest, then new "
          "ROMs; then EmuDeck's AutoMap handed over",
          order, ["pull", "update", "automap"])
    order.clear()
    ed.cmd_after_session(argparse.Namespace())
    check("finishing: saves to the NAS first, then ROMs from it", order, ["push", "sync"])
    order.clear()
    config("EMUDECK=on\nEMUDECK_UPDATE_GAMES=off\n")
    ed.cmd_before_session(argparse.Namespace())
    ed.cmd_after_session(argparse.Namespace())
    check("with no NAS folders and new-ROM adding off, only the AutoMap check runs",
          order, ["automap"])
    order.clear()
    config("EMUDECK=on\nEMUDECK_UPDATE_GAMES=off\nEMUDECK_AUTOMAP=emudeck\n")
    ed.cmd_before_session(argparse.Namespace())
    check("AutoMap left to EmuDeck when asked", order, [])
    ed.load_tool = real_load
    config(f"EMUDECK=on\nEMUDECK_SAVES_TO={store}\n")
    import fcntl
    held = open(os.path.join(ed.STATE_DIR, "emudeck-after-session.lock"), "w")
    fcntl.flock(held, fcntl.LOCK_EX)
    code, out = quiet(ed.cmd_after_session, argparse.Namespace())
    check("two exits ending one session never copy twice at once",
          (code, order), (0, []))
    held.close()
    ed.cmd_pull_saves, ed.cmd_push_saves = real_pull, real_push
    ed.cmd_update_games, ed.cmd_sync_roms = real_update, real_sync

print()
print("status")
config("EMUDECK=on\nEMUDECK_ROMS_FROM=/nowhere/roms\n")
ed.collection_size = lambda wait=2: 12
ed.steam_running = lambda: True
st = ed.collect_status()
check("what is set up and what is not, in one place",
      (st["enabled"], st["installed"], st["srm"], st["roms_from_ok"], st["collection"]),
      (True, True, True, False, 12))
code, out = quiet(ed.cmd_status, argparse.Namespace(json=False))
check("an unreachable NAS folder is called out",
      "NOT REACHABLE" in out and '"Emulation" collection' in out, True)

print("ES-DE's Emulators list")
roms = os.path.join(home, "esde-roms")
lists = os.path.join(home, "esde-gamelists")
os.makedirs(os.path.join(roms, "emulators"), exist_ok=True)
for n in ("dolphin-emu.sh", "ryujinx.sh", "pcsx2-qt.sh", "my-own.sh", "metadata.txt"):
    open(os.path.join(roms, "emulators", n), "w").close()
os.makedirs(os.path.join(lists, "emulators"), exist_ok=True)
with open(os.path.join(lists, "emulators", "gamelist.xml"), "w") as fh:
    fh.write('<?xml version="1.0"?>\n<gameList>\n'
             '<game><path>./dolphin-emu.sh</path><name>dolphin-emu</name>'
             '<playcount>3</playcount></game>\n'
             '<game><path>./pcsx2-qt.sh</path><name>My PS2</name></game>\n</gameList>\n')
changed = ed.name_esde_emulators(roms, lists, check_running=False)
check("each emulator named with its consoles, and the Controllers screen there",
      sorted(changed), ["Dolphin (GameCube & Wii)", "Ryujinx (Nintendo Switch)",
                        "⚙ Controllers & players"])
script = os.path.join(roms, "emulators", "cachy-console-controllers.sh")
check("which ES-DE can run", (os.access(script, os.X_OK),
                              "cachy-console-games' controllers" in open(script).read()
                              or "cachy-console-games controllers" in open(script).read()),
      (True, True))
with open(os.path.join(lists, "emulators", "gamelist.xml")) as fh:
    text = fh.read()
check("its play count kept, a name typed in ES-DE kept, unknown ones left alone",
      ("<playcount>3</playcount>" in text, "My PS2" in text, "my-own" in text),
      (True, True, False))
check("nothing to do the second time",
      ed.name_esde_emulators(roms, lists, check_running=False), [])
proc = os.path.join(home, "proc")
os.makedirs(os.path.join(proc, "42"), exist_ok=True)
with open(os.path.join(proc, "42", "comm"), "w") as fh:
    fh.write("es-de\n")
check("ES-DE open is seen", (ed.esde_running(proc), ed.esde_running(lists)), (True, False))

shutil.rmtree(home, ignore_errors=True)
print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s): " + ", ".join(FAILURES))
    sys.exit(1)
print("all EmuDeck tests passed")

#!/usr/bin/env python3
"""cachy-console-emulators: emulator updates, rollback, their own update
prompts off, and Ryujinx pointed at the NAS's Switch updates and DLC.

Everything runs in a throwaway home: the "releases" are fake API answers whose
downloads are local files (file:// URLs), so the real download, checksum and
swap code runs without the network or any real emulator.
"""
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "..", "bin", "cachy-console-emulators")
HOME_DIR = tempfile.mkdtemp()
os.environ.update(HOME=HOME_DIR, XDG_CONFIG_HOME=os.path.join(HOME_DIR, ".config"),
                  XDG_STATE_HOME=os.path.join(HOME_DIR, ".local", "state"),
                  XDG_DATA_HOME=os.path.join(HOME_DIR, ".local", "share"),
                  CACHY_EMULATORS_DIR=os.path.join(HOME_DIR, "Applications"))
loader = importlib.machinery.SourceFileLoader("cem", TARGET)
em = importlib.util.module_from_spec(importlib.util.spec_from_loader("cem", loader))
loader.exec_module(em)

FAILURES = []
APPS = os.environ["CACHY_EMULATORS_DIR"]
DL = os.path.join(HOME_DIR, "downloads")
os.makedirs(APPS)
os.makedirs(DL)


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w") as fh:
        fh.write(data)
    return path


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def elf(tag):
    return b"\x7fELF" + tag.encode() * 50


RELEASES = {}       # repo -> list of releases, as GitHub/Forgejo answer


def release(repo, tag, name, data, sha=True, asset_id=1):
    path = write(os.path.join(DL, f"{repo.replace('/', '_')}-{asset_id}-{name}"), data)
    asset = {"name": name, "browser_download_url": "file://" + path, "size": len(data),
             "id": asset_id, "updated_at": f"2026-12-{asset_id:02d}"}
    if sha:
        asset["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
    RELEASES[repo] = [{"tag_name": tag, "assets": [asset]}]
    return asset


def fake_fetch(url):
    for repo, rels in RELEASES.items():
        if repo in url:
            return rels[0] if url.endswith("/latest") else rels
    raise OSError(f"no fake release for {url}")


em.fetch_json = fake_fetch
RUNNING = set()
em.running = lambda path: os.path.realpath(path) in RUNNING


def only(key):
    """One emulator, Flatpaks left out (no flatpak in the tests)."""
    return em.update(only={key}, log=lambda m: None)


def tar_publish(tag):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in (("publish/Ryujinx", elf(tag)), ("publish/Ryujinx.sh", b"#!/bin/sh\n"),
                           ("publish/lib.so", tag.encode())):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_appimage_updates():
    print("AppImages: first seen, updated, rolling tags, checksums")
    duck = os.path.join(APPS, "DuckStation.AppImage")
    write(duck, elf("old"))
    # The newest is exactly what is there (its checksum): EmuDeck just put it in.
    a = release("stenzek/duckstation", "preview", "DuckStation-x64.AppImage", elf("old"))
    os.unlink(a["browser_download_url"][7:])          # proves nothing is downloaded
    res = only("duckstation")
    check("same size as the newest: taken as up to date", res["duckstation"], "up to date (preview)")
    check("  and the file is untouched", read(duck), elf("old"))
    # A new build under the same rolling tag, a different size.
    release("stenzek/duckstation", "preview", "DuckStation-x64.AppImage", elf("newer!"), asset_id=2)
    res = only("duckstation")
    check("a new build under the same tag is installed", res["duckstation"],
          "updated preview -> preview")
    check("  the new file is in place", read(duck), elf("newer!"))
    check("  and runnable", os.access(duck, os.X_OK), True)
    check("  the old one kept for rollback", read(duck + ".bak"), elf("old"))
    check("  nothing left over in Applications",
          sorted(n for n in os.listdir(APPS) if n.startswith(".")), [])
    res = only("duckstation")
    check("asked again: up to date", res["duckstation"], "up to date (preview)")

    # A download that doesn't match the release's checksum changes nothing.
    pcsx2 = write(os.path.join(APPS, "pcsx2-Qt.AppImage"), elf("pcsx2-old"))
    a = release("PCSX2/pcsx2", "v2.9.1", "pcsx2-v2.9.1-linux-appimage-x64-Qt.AppImage",
                elf("pcsx2-new"), asset_id=3)
    write(a["browser_download_url"][7:], elf("pcsx2-BAD"))      # same size, other bytes
    res = only("pcsx2")
    check("bad checksum: not updated", res["pcsx2"].startswith("not updated"), True)
    check("  the emulator is as it was", read(pcsx2), elf("pcsx2-old"))
    check("  no .bak made", os.path.exists(pcsx2 + ".bak"), False)
    check("  nothing left over", sorted(n for n in os.listdir(APPS) if n.startswith(".")), [])

    # Not while it runs.
    write(a["browser_download_url"][7:], elf("pcsx2-new"))
    RUNNING.add(os.path.realpath(pcsx2))
    res = only("pcsx2")
    check("running: waits", res["pcsx2"], "v2.9.1 waits: PCSX2 is running")
    check("  untouched", read(pcsx2), elf("pcsx2-old"))
    RUNNING.clear()
    res = only("pcsx2")
    check("closed: updated", res["pcsx2"], "updated ? -> v2.9.1")
    check("  new file", read(pcsx2), elf("pcsx2-new"))


def test_rollback():
    print("Rollback, and a rolled-back build is not installed again")
    pcsx2 = os.path.join(APPS, "pcsx2-Qt.AppImage")
    em.rollback("pcsx2")
    check("the earlier version is back", read(pcsx2), elf("pcsx2-old"))
    check("  the bad one kept as .bak", read(pcsx2 + ".bak"), elf("pcsx2-new"))
    res = only("pcsx2")
    check("the same bad build is not put back", res["pcsx2"].startswith("kept on"), True)
    release("PCSX2/pcsx2", "v2.9.2", "pcsx2-v2.9.2-linux-appimage-x64-Qt.AppImage",
            elf("pcsx2-fixed"), asset_id=4)
    res = only("pcsx2")
    check("a newer build is installed again", res["pcsx2"], "updated ? -> v2.9.2")
    check("  file", read(pcsx2), elf("pcsx2-fixed"))


def test_ryujinx_folder():
    print("Ryujinx: the publish folder swapped as a whole")
    pub = os.path.join(APPS, "publish")
    write(os.path.join(pub, "Ryujinx"), elf("1.4.11"))
    write(os.path.join(pub, "old-only.so"), b"x")
    logs = os.path.join(HOME_DIR, ".config", "Ryujinx", "Logs")
    write(os.path.join(logs, "Ryujinx_Canary_1.4.11_2026-12-19_14-48-09.log"), "")
    release("Ryubing/Canary", "1.4.14", "ryujinx-canary-1.4.14-linux_x64.tar.gz",
            tar_publish("1.4.14"), sha=False, asset_id=5)
    res = only("ryujinx")
    check("1.4.11 -> 1.4.14", res["ryujinx"], "updated 1.4.11 -> 1.4.14")
    check("  the new Ryujinx", read(os.path.join(pub, "Ryujinx")), elf("1.4.14"))
    check("  runnable", os.access(os.path.join(pub, "Ryujinx"), os.X_OK), True)
    check("  no leftovers of the old folder in the new", os.path.exists(os.path.join(pub, "old-only.so")),
          False)
    check("  the old folder kept", read(os.path.join(pub + ".bak", "Ryujinx")), elf("1.4.11"))
    # A Ryujinx whose log already names the newest is not downloaded again.
    shutil.rmtree(os.path.join(HOME_DIR, ".local", "state"), ignore_errors=True)
    write(os.path.join(logs, "Ryujinx_Canary_1.4.14_2026-12-19_15-02-45.log"), "")
    os.utime(os.path.join(logs, "Ryujinx_Canary_1.4.14_2026-12-19_15-02-45.log"),
             (time.time() + 5, time.time() + 5))
    res = only("ryujinx")
    check("version from its log: up to date", res["ryujinx"], "up to date (1.4.14)")


def test_shadps4_zip():
    print("ShadPS4: the AppImage inside the zip")
    path = write(os.path.join(APPS, "Shadps4-qt.AppImage"), elf("s-old"))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("shadPS4QtLauncher-qt-x.AppImage", elf("s-new"))
    release("shadps4-emu/shadps4-qtlauncher", "shadPS4QtLauncher-2026-12-12",
            "shadPS4QtLauncher-linux-qt-2026-12-12.zip", buf.getvalue(), asset_id=6)
    res = only("shadps4")
    check("updated from the zip", res["shadps4"].startswith("updated"), True)
    check("  file", read(path), elf("s-new"))


def test_quiet():
    print("Their own update prompts off")
    c = os.path.join(HOME_DIR, ".config")
    d = os.path.join(HOME_DIR, ".local", "share")
    ryu = write(os.path.join(c, "Ryujinx", "Config.json"),
                json.dumps({"version": 73, "update_checker_type": "PromptAtStartup",
                            "check_updates_on_start": True, "autoload_dirs": []}, indent=2))
    duck = write(os.path.join(d, "duckstation", "settings.ini"), "[Main]\nSettingsVersion = 3\n")
    pcsx2 = write(os.path.join(c, "PCSX2", "inis", "PCSX2.ini"),
                  "[UI]\nTheme = x\n\n[AutoUpdater]\nCheckAtStartup = true\nUpdateChannel = Nightly\n")
    cemu = write(os.path.join(c, "Cemu", "settings.xml"),
                 "<content>\n    <check_update>true</check_update>\n</content>\n")
    az = write(os.path.join(c, "azahar-emu", "qt-config.ini"),
               "[Miscellaneous]\ncheck_for_update_on_start=true\ncheck_for_update_on_start\\default=true\n"
               "[UI]\nUpdater\\check_for_update_on_start=true\nUpdater\\check_for_update_on_start\\default=true\n")
    shad = write(os.path.join(d, "shadPS4", "config.toml"), "[General]\nautoUpdate = true\n")
    RUNNING.add(os.path.realpath(os.path.join(APPS, "publish")))
    done = em.quiet(log=lambda m: None)
    check("Ryujinx running: its settings left (it writes them back on closing)",
          json.load(open(ryu))["update_checker_type"], "PromptAtStartup")
    check("the others switched off", sorted(done), ["Azahar", "Cemu", "DuckStation", "PCSX2", "ShadPS4"])
    RUNNING.clear()
    em.quiet(log=lambda m: None)
    r = json.load(open(ryu))
    check("Ryujinx: off", (r["update_checker_type"], r["check_updates_on_start"]), ("Off", False))
    check("  its other settings kept", r["version"], 73)
    check("DuckStation: section added",
          read(duck).decode(), "[Main]\nSettingsVersion = 3\n\n[AutoUpdater]\nCheckAtStartup = false\n")
    check("PCSX2: the one key changed",
          read(pcsx2).decode(),
          "[UI]\nTheme = x\n\n[AutoUpdater]\nCheckAtStartup = false\nUpdateChannel = Nightly\n")
    check("Cemu", "<check_update>false</check_update>" in read(cemu).decode(), True)
    check("Azahar: both, as not-default",
          read(az).decode(),
          "[Miscellaneous]\ncheck_for_update_on_start=false\ncheck_for_update_on_start\\default=false\n"
          "[UI]\nUpdater\\check_for_update_on_start=false\nUpdater\\check_for_update_on_start\\default=false\n")
    check("ShadPS4", read(shad).decode(), "[General]\nautoUpdate = false\n")
    check("second time: nothing to change", em.quiet(log=lambda m: None), [])


def test_switch_content():
    print("Ryujinx: the NAS's Switch updates and DLC")
    nas = os.path.join(HOME_DIR, "nas", "Game_Roms", "Nintendo", "Switch")
    for f in ("Game_Updates/Mario Kart 8 Deluxe v3.0.4[UPD].nsp",
              "DLC/Super Smash Bros Ultimate (NSP)(99 DLCs)/a.nsp",
              "Xenoblade Chronicles 3 (NSP)(Updated 4 DLCs)/base.nsp",
              "Switch Eden Keys/prod.keys", "Mario Kart 8 Deluxe [0100152000022000][v0].nsp"):
        write(os.path.join(nas, f), b"x")
    got = em._update_folders(nas)
    check("update and DLC folders found (and the DLC sets inside)",
          [os.path.relpath(p, nas) for p in got],
          ["DLC", "DLC/Super Smash Bros Ultimate (NSP)(99 DLCs)", "Game_Updates",
           "Xenoblade Chronicles 3 (NSP)(Updated 4 DLCs)"])
    ryu = os.path.join(HOME_DIR, ".config", "Ryujinx", "Config.json")
    c = json.load(open(ryu))
    c["autoload_dirs"] = ["/my/own/folder"]
    em.write_json(ryu, c, indent=2)
    new = em.switch_content(folders=got, log=lambda m: None)
    check("added to Ryujinx", len(new), 4)
    check("  a folder added by hand is kept first", json.load(open(ryu))["autoload_dirs"][0],
          "/my/own/folder")
    check("again: nothing new", em.switch_content(folders=got, log=lambda m: None), [])
    RUNNING.add(os.path.realpath(os.path.join(APPS, "publish")))
    check("not while Ryujinx runs", em.switch_content(folders=[nas + "/Other"], log=lambda m: None), [])
    RUNNING.clear()


def test_daily():
    print("The daily run: settings and once a day")
    calls = []
    real_update = em.update
    em.update = lambda *a, **k: calls.append(1) or {}
    em.switch_content = lambda *a, **k: []
    cfgdir = os.path.join(HOME_DIR, ".config", "cachy-console")
    write(os.path.join(HOME_DIR, ".config", "EmuDeck", "settings.sh"), "emulationPath=~/Emulation\n")
    write(os.path.join(cfgdir, "config"), "EMUDECK=on\nEMULATOR_UPDATES=off\n")
    em.cmd_daily(type("A", (), {"force": False})())
    check("EMULATOR_UPDATES off: nothing", calls, [])
    write(os.path.join(cfgdir, "config"), "EMUDECK=on\n")
    st = em.load_state()
    st["last_run"] = time.time() - 3600
    em.write_json(em.STATE, st)
    em.cmd_daily(type("A", (), {"force": False})())
    check("on by default, but already ran an hour ago: nothing", calls, [])
    st["last_run"] = time.time() - 25 * 3600
    em.write_json(em.STATE, st)
    em.cmd_daily(type("A", (), {"force": False})())
    check("a day later: updates", calls, [1])
    write(os.path.join(cfgdir, "config"), "EMUDECK=off\n")
    em.cmd_daily(type("A", (), {"force": True})())
    check("EmuDeck not used with Cachy Console: nothing", calls, [1])
    em.update = real_update


def test_real_running_check():
    print("The running check itself")
    ld = importlib.machinery.SourceFileLoader("cem2", TARGET)
    real = importlib.util.module_from_spec(importlib.util.spec_from_loader("cem2", ld))
    ld.exec_module(real)
    check("this test's own python counts as running from its path",
          real.running(os.path.realpath(sys.executable)), True)
    check("a folder that only shares a name prefix doesn't",
          real.running(os.path.realpath(sys.executable) + ".bak"), False)


def main():
    try:
        test_appimage_updates()
        test_rollback()
        test_ryujinx_folder()
        test_shadps4_zip()
        test_quiet()
        test_switch_content()
        test_daily()
        test_real_running_check()
    finally:
        shutil.rmtree(HOME_DIR, ignore_errors=True)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed.")
        return 1
    print("All emulator update checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

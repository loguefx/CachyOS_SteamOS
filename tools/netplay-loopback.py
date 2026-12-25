#!/usr/bin/env python3
"""Checks Cachy Console's Dolphin NetPlay driver against the real Dolphin:
two throwaway Dolphins (their own settings folders, off-screen in headless
gamescope), one hosts GAME_FILE's game, the other joins over this PC's
loopback (direct, so nothing goes to the internet), the host presses Start,
and both must end up running the game. Your own Dolphin settings are not used.

    tools/netplay-loopback.py "/path/to/game.rvz"
"""
import importlib.machinery
import importlib.util
import os
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
APP = "org.DolphinEmu.dolphin-emu"


def load():
    loader = importlib.machinery.SourceFileLoader(
        "ccg", os.path.join(HERE, "..", "bin", "cachy-console-games"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("ccg", loader))
    loader.exec_module(mod)
    return mod


def main():
    game = os.path.abspath(sys.argv[1])
    g = load()
    head = g.disc_header(game)
    print("game:", head)
    # The flatpak can't see /tmp: the throwaway folders live in its own cache.
    top = os.path.expanduser(f"~/.var/app/{APP}/cache/cachy-netplay-test-{os.getpid()}")
    procs = []
    try:
        for who in ("host", "client"):
            os.makedirs(os.path.join(top, who, "Config"))
            with open(os.path.join(top, who, "Config", "Dolphin.ini"), "w") as fh:
                fh.write(f"[General]\nISOPath0 = {os.path.dirname(game)}\nISOPaths = 1\n"
                         f"[Interface]\nConfirmStop = False\n"
                         f"[NetPlay]\nTraversalChoice = direct\nNickname = {who}\n"
                         "ConnectAddress = 127.0.0.1\n")
            procs.append(subprocess.Popen(
                ["gamescope", "--backend", "headless", "-W", "1280", "-H", "720", "--",
                 "env", "QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1", "flatpak", "run", APP,
                 "-u", os.path.join(top, who)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True))
            if who == "host":
                host = g.DolphinNetplay(which=min)
                host.host(head["id"])
                print("hosting:", host.lobby())
        client = g.DolphinNetplay(which=max)

        def two():
            desk = client.A.get_desktop(0)
            apps = [desk.get_child_at_index(i) for i in range(desk.get_child_count())]
            apps = [a for a in apps if a is not None and a.get_name() == "dolphin-emu"]
            return len(apps) == 2 and client.find(client.app(), "menu item", "Start NetPlay...")
        if not client.wait(two, 90):
            print("FAIL: the second Dolphin didn't open")
            return 1
        client.join("127.0.0.1")
        lob = host.wait(lambda: (lambda l: l if l and len(l["players"]) == 2 else None)(
            host.lobby()), 30)
        print("lobby:", lob)
        print("problems:", g.netplay_problems(lob["players"], g.dolphin_version()) if lob
              else "nobody joined")
        host.start()

        def displays():
            out = []
            for pid in os.listdir("/proc"):
                try:
                    cmd = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
                    if cmd[0] != b"dolphin-emu" or top.encode() not in b" ".join(cmd):
                        continue
                    env = dict(kv.split(b"=", 1) for kv in
                               open(f"/proc/{pid}/environ", "rb").read().split(b"\0")
                               if b"=" in kv)
                    out.append(env[b"DISPLAY"].decode())
                except (OSError, KeyError, IndexError):
                    continue
            return out
        shown = displays()
        print("displays:", shown)
        ok = len(shown) == 2 and all(
            host.wait(lambda n=n: g.DolphinNetplay.playing(n), 90) for n in shown)
        print("PASS: both are playing" if ok else "FAIL: the game didn't start on both")
        return 0 if ok else 1
    finally:
        # flatpak's sandbox leaves gamescope's process group: stop Dolphin by its folder.
        subprocess.run(["pkill", "-f", f"dolphin-emu -u {top}"])
        for p in procs:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        time.sleep(3)
        subprocess.run(["pkill", "-9", "-f", f"dolphin-emu -u {top}"])
        subprocess.run(["pkill", "-9", "-f", f"dolphin-emu-wrapper -u {top}"])
        for p in procs:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        shutil.rmtree(top, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""install.sh on a second device (a Steam Deck): the Game Library and saves only.

What has to hold: on SteamOS it picks the games-only install by itself, puts
only the games tool and what it loads in place, never runs sudo or pacman,
switches on the Pocket watcher and the save timer, and an update keeps it a
games-only install. Everything happens in a throwaway home folder, with
systemctl, sudo and pacman replaced by fakes that only record their calls.
"""

import os
import shutil
import subprocess
import sys
import tempfile

os.environ["CACHY_EMULATOR_PATH"] = os.environ["CACHY_FLATPAK_APPS"] = ""   # not this PC's own

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def main():
    home = tempfile.mkdtemp(prefix="cc-games-only-")
    try:
        fake = os.path.join(home, "fakebin")
        log = os.path.join(home, "calls.log")
        os.makedirs(fake)
        for tool in ("systemctl", "sudo", "pacman", "pkexec"):
            path = os.path.join(fake, tool)
            with open(path, "w") as fh:
                fh.write(f'#!/bin/sh\necho "{tool} $*" >> "{log}"\n')
            os.chmod(path, 0o755)
        release = os.path.join(home, "os-release")
        with open(release, "w") as fh:
            fh.write('NAME="SteamOS"\nID=steamos\n')
        os.makedirs(os.path.join(home, ".local", "share", "Steam"))
        env = {"HOME": home, "PATH": fake + os.pathsep + "/usr/bin:/bin",
               "CACHY_OS_RELEASE": release, "LANG": "C.UTF-8",
               "CACHY_EMULATOR_PATH": "", "CACHY_FLATPAK_APPS": ""}

        def run(*args):
            return subprocess.run([os.path.join(ROOT, "install.sh"), *args], env=env,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  timeout=300)
        print("install.sh on SteamOS")
        res = run()
        check("finishes", res.returncode, 0)
        if res.returncode:
            print(res.stdout[-2000:], res.stderr[-2000:])
        bin_dir = os.path.join(home, ".local", "bin")
        have = sorted(n for n in os.listdir(bin_dir) if n != "__pycache__") \
            if os.path.isdir(bin_dir) else []
        check("only the games tool and what it loads",
              have, sorted(["cachy-console-games", "cachy-console-emudeck",
                            "cachy-console-shortcut", "cachy-console-controllers",
                            "cachy-console-art", "cachy-console-pads",
                            "cachy-console-display", "cachy-console-achievements",
                            "cachy-console-gamemenu",
                            "cachy-console-emulators", "cachy-console-expansions"]))
        calls = open(log).read().splitlines() if os.path.exists(log) else []
        check("never sudo, pacman or pkexec",
              [c for c in calls if c.split()[0] in ("sudo", "pacman", "pkexec")], [])
        check("the Pocket watcher and the save timer switched on",
              any("enable --now cachy-console-pocket.service cachy-console-games-sync.timer "
                  "cachy-console-saves.service cachy-console-emulators.timer "
                  "cachy-console-achievements.service" in c
                  for c in calls), True)
        units = os.path.join(home, ".local", "share", "systemd", "user")
        check("the timer is installed", sorted(os.listdir(units)),
              ["cachy-console-achievements.service",
               "cachy-console-emulators.service", "cachy-console-emulators.timer",
               "cachy-console-games-sync.service", "cachy-console-games-sync.timer",
               "cachy-console-pocket.service", "cachy-console-saves.service"])
        check("marked as a games-only install", os.path.exists(os.path.join(
            home, ".local", "lib", "cachy-console", "games-only")), True)
        check("a Game Library entry in the app menu", os.path.exists(os.path.join(
            home, ".local", "share", "applications", "cachy-console-games.desktop")), True)
        check("Steam's local DevTools port asked for (the Game Library tile)",
              os.path.exists(os.path.join(home, ".local", "share", "Steam",
                                          ".cef-enable-remote-debugging")), True)
        check("says what to do next", "cachy-console-games setup" in res.stdout, True)

        print("an update keeps it games-only, even off SteamOS")
        with open(release, "w") as fh:
            fh.write("ID=cachyos\n")
        res = run("--update")
        check("finishes", res.returncode, 0)
        check("still only the games tools", "cachy-console" in os.listdir(bin_dir), False)
    finally:
        shutil.rmtree(home, ignore_errors=True)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} failure(s):")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("All games-only install tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

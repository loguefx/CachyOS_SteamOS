#!/usr/bin/env python3
"""The package and ./install.sh put the same things in place.

The two are written apart, and the package once went out without the save
services and the Game Library's menu entry. So both are run here, each into a
throwaway folder, and compared: commands, services, menu entries, and what the
package's first-run switches on. install.sh is also run with and without
emulators, which is what decides the Game Library's place in the menu.

systemctl, sudo, pacman and steam are fakes that only write down their calls.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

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


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    if mode:
        os.chmod(path, mode)


def read(path):
    try:
        with open(path) as fh:
            return fh.read()
    except OSError:
        return ""


def names(folder):
    return sorted(n for n in os.listdir(folder) if n != "__pycache__") \
        if os.path.isdir(folder) else []


def fake_home(top, name):
    """A home folder, and the environment that keeps a run inside it."""
    home = os.path.join(top, name)
    fake = os.path.join(home, "fakebin")
    for tool in ("systemctl", "sudo", "pacman", "pkexec", "steam", "gamescope", "getcap",
                 "pactl", "xprop"):
        write(os.path.join(fake, tool),
              f'#!/bin/sh\necho "{tool} $*" >> "{home}/calls.log"\n', 0o755)
    return home, {"HOME": home, "PATH": f"{fake}:/usr/bin:/bin", "LANG": "C.UTF-8",
                  "XDG_RUNTIME_DIR": home, "CACHY_OS_RELEASE": os.path.join(home, "none"),
                  # None of this PC's own emulators.
                  "CACHY_EMULATOR_PATH": os.path.join(home, "emulators"),
                  "CACHY_FLATPAK_APPS": ""}


def run(argv, env):
    return subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=300)


def install(env, *args):
    res = run([os.path.join(ROOT, "install.sh"), "--no-setup", *args], env)
    if res.returncode:
        print(res.stdout[-2000:], res.stderr[-2000:])
    return res


def enabled(calls):
    """The units a run switched on."""
    out = set()
    for line in calls.splitlines():
        if line.startswith("systemctl --user enable"):
            out |= {w for w in line.split() if w.endswith((".service", ".timer"))}
    return sorted(out)


def main():
    top = tempfile.mkdtemp(prefix="cc-packaging-")
    try:
        print("the package")
        pkg = os.path.join(top, "pkg")
        res = run(["bash", os.path.join(ROOT, "packaging", "install-files.sh")],
                  {**os.environ, "DESTDIR": pkg, "PREFIX": "/usr"})
        check("builds", res.returncode, 0)
        units = os.path.join(pkg, "usr", "lib", "systemd", "user")
        check("every service and timer there is", names(units),
              names(os.path.join(ROOT, "systemd")))
        bad = []
        for unit in names(units):
            text = read(os.path.join(units, unit))
            if ".local/bin" in text:
                bad.append(f"{unit}: the home folder's copy")
            for exe in re.findall(r"^Exec\w+=-?(/\S+)", text, re.M):
                if exe.startswith("/usr/bin/cachy") and not os.access(pkg + exe, os.X_OK):
                    bad.append(f"{unit}: {exe}")
        check("each runs a command the package has", bad, [])
        check("every command in bin/", [n for n in names(os.path.join(ROOT, "bin"))
                                        if n != "steamos-session-select" and
                                        n not in names(os.path.join(pkg, "usr", "bin"))], [])
        check("every menu entry", names(os.path.join(pkg, "usr", "share", "applications")),
              names(os.path.join(ROOT, "share", "applications")))

        print("./install.sh, no emulators")
        home, env = fake_home(top, "plain")
        check("finishes", install(env).returncode, 0)
        local = os.path.join(home, ".local")
        apps = os.path.join(local, "share", "applications")
        check("the same commands as the package", names(os.path.join(local, "bin")),
              names(os.path.join(pkg, "usr", "bin")))
        check("the same services", names(os.path.join(local, "share", "systemd", "user")),
              names(units))
        check("no Game Library entry: nothing to play its games with",
              "cachy-console-games.desktop" in names(apps), False)
        here = enabled(read(os.path.join(home, "calls.log")))
        check("the save sync timer is switched on",
              "cachy-console-games-sync.timer" in here, True)

        print("the package's first-run")
        home, env = fake_home(top, "first-run")
        write(os.path.join(home, ".config", "cachy-console", "config"), "DISPLAY=HDMI-A-1\n")
        res = run([os.path.join(pkg, "usr", "bin", "cachy-console"), "first-run", "--terminal",
                   "--no-tiles"], env)
        check("finishes", res.returncode, 0)
        check("switches on what ./install.sh does",
              enabled(read(os.path.join(home, "calls.log"))), here)

        print("./install.sh, an emulator but no EmuDeck")
        home, env = fake_home(top, "duck")
        write(os.path.join(home, "emulators", "duckstation-qt"), "#!/bin/sh\n", 0o755)
        ini = os.path.join(home, ".local", "share", "duckstation", "settings.ini")
        write(ini, "[GameList]\nRecursivePaths = /mine\n")
        nas = os.path.join(home, "nas")
        write(os.path.join(nas, "BIOS", "scph5501.bin"), "bios")
        write(os.path.join(home, ".config", "cachy-console", "config"),
              f"GAMES_LIBRARY={nas}\n")
        res = install(env)
        check("finishes", res.returncode, 0)
        apps = os.path.join(home, ".local", "share", "applications")
        entry = read(os.path.join(apps, "cachy-console-games.desktop"))
        check("the Game Library is in the menu, started from where it was installed",
              f"Exec={home}/.local/bin/cachy-console-games store" in entry, True)
        check("the emulator lists downloaded games, beside its own folder",
              re.findall(r"^RecursivePaths = (.*)$", read(ini), re.M),
              ["/mine", os.path.join(home, "Emulation", "nas-games", "psx")])
        check("its BIOS is where it looks",
              read(os.path.join(home, ".local", "share", "duckstation", "bios", "scph5501.bin")),
              "bios")

        print("./install.sh with EmuDeck, and no terminal to ask in")
        home, env = fake_home(top, "deck")
        write(os.path.join(home, ".config", "EmuDeck", "settings.sh"),
              'emulationPath="$HOME/Emulation"\n')
        check("finishes", install(env).returncode, 0)
        check("the Game Library is in the menu", "cachy-console-games.desktop" in names(
            os.path.join(home, ".local", "share", "applications")), True)
        check("EmuDeck is not answered for: asked about later", "EMUDECK=o" in read(
            os.path.join(home, ".config", "cachy-console", "config")), False)
    finally:
        shutil.rmtree(top, ignore_errors=True)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} failure(s):")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("All packaging tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

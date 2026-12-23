#!/usr/bin/env python3
"""`cachy-console version` and `cachy-console report`.

The version has to be right in three places that do not share code: a checkout
(VERSION plus git), an install (the file install.sh or the package writes) and
the release PKGBUILD. The report has to leave secrets and the home folder out,
since its whole purpose is to be posted in a public issue.

Runs against a throwaway HOME, so no real config is read and nothing starts.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

os.environ["CACHY_EMULATOR_PATH"] = os.environ["CACHY_FLATPAK_APPS"] = ""   # not this PC's own

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
WRAPPER = os.path.join(ROOT, "bin", "cachy-console")

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def cli(home, *args, wrapper=WRAPPER, env_extra=None):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("XDG_CONFIG", "CACHY_CONSOLE"))}
    env.update(HOME=home, XDG_CONFIG_HOME=os.path.join(home, ".config"))
    env.update(env_extra or {})
    # Never the real systemctl: first-run hands variables to the user's systemd
    # manager, and a test's fake WAYLAND_DISPLAY landing in the real one left
    # every console-mode session after it seeing no screens at all. The stub
    # only writes down what it was asked.
    stub = os.path.join(home, ".stub-bin")
    os.makedirs(stub, exist_ok=True)
    with open(os.path.join(stub, "systemctl"), "w") as fh:
        fh.write('#!/bin/sh\necho "$*" >> "%s"\n'
                 '[ "$*" = "--user show-environment" ] && [ -f "%s" ] && cat "%s" && exit 0\n'
                 'exit 1\n' % (os.path.join(home, "systemctl.log"),
                                os.path.join(home, "sd-env"), os.path.join(home, "sd-env")))
    os.chmod(os.path.join(stub, "systemctl"), 0o755)
    env["PATH"] = stub + os.pathsep + env.get("PATH", "")
    return subprocess.run([sys.executable, wrapper, *args], env=env,
                          stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=300)


with open(os.path.join(ROOT, "VERSION")) as fh:
    VERSION = fh.read().strip()

print("version:")
check("VERSION is a plain x.y.z", bool(re.fullmatch(r"\d+\.\d+\.\d+", VERSION)), True)
with open(os.path.join(ROOT, "packaging", "cachyos", "PKGBUILD")) as fh:
    pkgver = re.search(r"(?m)^pkgver=(\S+)", fh.read()).group(1)
check("the release PKGBUILD builds the version VERSION names", pkgver, VERSION)

with tempfile.TemporaryDirectory() as home:
    for flag in ("--version", "-V", "version"):
        res = cli(home, flag)
        check(f"`{flag}` names the checkout's version and exits 0",
              (res.returncode, res.stdout.startswith(f"cachy-console {VERSION}")),
              (0, True))

    # An install has no VERSION or .git next to it; it reads the lib file.
    inst = os.path.join(home, "inst")
    os.makedirs(os.path.join(inst, "bin"))
    os.makedirs(os.path.join(inst, "lib"))
    copy = os.path.join(inst, "bin", "cachy-console")
    shutil.copy(WRAPPER, copy)
    with open(os.path.join(inst, "lib", "version"), "w") as fh:
        fh.write("9.8.7+r42.abc1234\n")
    res = cli(home, "version", wrapper=copy,
              env_extra={"CACHY_CONSOLE_LIB": os.path.join(inst, "lib")})
    check("an install reports the version file it was given",
          res.stdout.strip(), "cachy-console 9.8.7+r42.abc1234")

print()
print("report:")
with tempfile.TemporaryDirectory() as home:
    conf = os.path.join(home, ".config", "cachy-console")
    os.makedirs(conf)
    with open(os.path.join(conf, "config"), "w") as fh:
        fh.write("DISPLAY=HDMI-A-1\n"
                 "SCREEN_PJLINK=192.0.2.10\n"
                 "SCREEN_PJLINK_PASSWORD=hunter2\n"
                 f"SOME_PATH={home}/games\n")
    out = os.path.join(home, "report.txt")
    res = cli(home, "report", out)
    check("report exits 0 and says where it saved",
          (res.returncode, f"Saved {out}" in res.stdout), (0, True))
    text = open(out).read() if os.path.exists(out) else ""
    check("a password never reaches the file", "hunter2" in text, False)
    check("and its line says it was removed",
          "SCREEN_PJLINK_PASSWORD=<removed>" in text, True)
    check("ordinary settings are kept", "DISPLAY=HDMI-A-1" in text, True)
    check("the home folder is written as ~", home in text, False)
    check("every section is there",
          [s for s in ("version", "system", "packages", "config", "status",
                       "services", "session log (last console mode run)",
                       "journal (this boot)")
           if f"===== {s} =====" not in text], [])

print()
print("tray icon:")
TRAY = os.path.join(ROOT, "bin", "cachy-console-tray")
dead = subprocess.Popen(["true"])
dead.wait()
# With the start it belongs to already gone, it must leave at once -- with or
# without a desktop and the GTK libraries, which CI has neither of.
t0 = __import__("time").monotonic()
res = subprocess.run([sys.executable, TRAY, "--screen", "TV", "--owner", str(dead.pid)],
                     capture_output=True, text=True, timeout=30,
                     env={**os.environ, "DISPLAY": "", "WAYLAND_DISPLAY": ""})
check("the tray leaves by itself when its session has ended",
      (res.returncode, __import__("time").monotonic() - t0 < 10), (0, True))
with open(WRAPPER) as fh:
    wrapper = fh.read()
check("TRAY_ICON has a default and a line in the config template",
      ('"TRAY_ICON": "on"' in wrapper, "TRAY_ICON={TRAY_ICON}" in wrapper),
      (True, True))
for path in ("install.sh", "uninstall.sh", "packaging/install-files.sh"):
    with open(os.path.join(ROOT, path)) as fh:
        check(f"{path} knows about cachy-console-tray",
              "cachy-console-tray" in fh.read(), True)

print()
print("CPU power in the overlay:")
with tempfile.TemporaryDirectory() as home:
    cap = os.path.join(home, "powercap")

    def cpu(*args, mode=None):
        if mode is not None:
            os.makedirs(os.path.join(cap, "intel-rapl:0"), exist_ok=True)
            counter = os.path.join(cap, "intel-rapl:0", "energy_uj")
            if os.path.exists(counter):
                os.remove(counter)
            with open(counter, "w") as fh:
                fh.write("123\n")
            os.chmod(counter, mode)
        return cli(home, "cpu-power", *args, env_extra={"CACHY_CONSOLE_POWERCAP": cap})

    res = cli(home, "cpu-power", "status",
              env_extra={"CACHY_CONSOLE_POWERCAP": os.path.join(home, "none")})
    check("no RAPL counter is reported, not an error",
          (res.returncode, "none" in res.stdout), (0, True))
    # The real counter is root's; ours is the test's own, so "unreadable" is
    # mode 000 here. Root reads anything, so these need an ordinary user.
    if os.geteuid() != 0:
        res = cpu("status", mode=0o000)
        check("a root-only counter is off, with the command that turns it on",
              ("overlay: off" in res.stdout, "cpu-power on" in res.stdout), (True, True))
    res = cpu("status", mode=0o440)
    check("a readable counter is on", "overlay: on" in res.stdout, True)
    if os.geteuid() != 0:
        res = cpu("on", "--dry-run", mode=0o000)
        rule = res.stdout
        check("the rule only lets this user's group read it, never everyone",
              ("chmod 0440" in rule, "o+r" not in rule, "chgrp " in rule), (True, True, True))

print()
print("first-run:")
with tempfile.TemporaryDirectory() as home:
    # --terminal must never open the guide, whatever session it is in, and
    # --no-tiles must leave Steam's shortcuts alone. No services exist here, so
    # it only gets as far as saying so -- the point is what it did not run.
    conf = os.path.join(home, ".config", "cachy-console")
    os.makedirs(conf)
    with open(os.path.join(conf, "config"), "w") as fh:
        fh.write("DISPLAY=HDMI-A-1\n")
    res = cli(home, "first-run", "--terminal", "--no-tiles",
              env_extra={"WAYLAND_DISPLAY": "wayland-test",
                         # A real X display beside it (CI has none), so
                         # there is something to hand the services.
                         "DISPLAY": ":0",
                         # No compositor here at all, so there is nothing live
                         # to repair the dead name to.
                         "XDG_RUNTIME_DIR": home,
                         "PATH": os.path.join(home, "nothing") + ":/usr/bin:/bin"})
    check("--terminal stays in the terminal",
          ("setup guide" in res.stdout, "display already saved: HDMI-A-1" in res.stdout),
          (False, True))
    try:
        with open(os.path.join(home, "systemctl.log")) as fh:
            asked = fh.read()
    except OSError:
        asked = ""
    check("a WAYLAND_DISPLAY with no socket behind it is never handed to the services",
          ("import-environment" in asked, "WAYLAND_DISPLAY" in asked), (True, False))
    check("and the user's real systemd manager is never touched by the tests",
          os.popen("systemctl --user show-environment 2>/dev/null").read().count(
              "WAYLAND_DISPLAY=wayland-test"), 0)
print()
print("status and the services' environment:")
with tempfile.TemporaryDirectory() as home:
    os.makedirs(os.path.join(home, ".config", "cachy-console"))
    with open(os.path.join(home, ".config", "cachy-console", "config"), "w") as fh:
        fh.write("DISPLAY=HDMI-A-1\n")
    with open(os.path.join(home, "sd-env"), "w") as fh:
        fh.write("DISPLAY=:0\nXAUTHORITY=/run/user/1000/xauth\nWAYLAND_DISPLAY=wayland-test\n")
    res = cli(home, "status", env_extra={"XDG_RUNTIME_DIR": home})
    check("a WAYLAND_DISPLAY the services have that does not exist is called broken, with the fix",
          ("service environment  BROKEN" in res.stdout,
           "systemctl --user set-environment WAYLAND_DISPLAY=" in res.stdout), (True, True))
    open(os.path.join(home, "wayland-test"), "w").close()
    res = cli(home, "status", env_extra={"XDG_RUNTIME_DIR": home})
    check("and one whose socket is there is fine", "service environment  ok" in res.stdout, True)

with open(os.path.join(ROOT, "share", "applications",
                       "cachy-console-settings.desktop")) as fh:
    check("the app-menu entry offers the setup guide",
          "Exec=cachy-console-settings --setup" in fh.read(), True)
for path in ("install.sh", "uninstall.sh", "packaging/install-files.sh"):
    with open(os.path.join(ROOT, path)) as fh:
        check(f"{path} knows about cachy-console-guide",
              "cachy-console-guide" in fh.read(), True)

print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s)")
    sys.exit(1)
print("all version and report tests passed")

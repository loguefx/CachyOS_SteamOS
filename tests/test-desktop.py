#!/usr/bin/env python3
"""The app-menu entries, the way both installs leave them.

There are two ways in: ./install.sh into the home directory, and the package
(AUR or release) into /usr. Both are run here for real, into temporary trees --
install.sh with a temporary HOME and stand-ins for systemctl and sudo, so the
desk's own services and files are never touched -- and what they leave behind is
checked the way a menu would read it: every entry valid by the freedesktop spec
(which GNOME, KDE and every other desktop follow), every Exec and TryExec,
right-click actions included, naming a program that is really there, and the
icon installed where icon themes look for it.
"""

import configparser
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, ".."))
VALIDATE = shutil.which("desktop-file-validate")

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def entry(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(path)
    return parser


def execs(parser):
    """Every program a menu would run or test for, actions included."""
    found = []
    for section in parser.sections():
        for key in ("Exec", "TryExec"):
            if parser.has_option(section, key):
                found.append((section, key, shlex.split(parser.get(section, key))[0]))
    return found


def validate(path):
    if not VALIDATE:
        return ""
    res = subprocess.run([VALIDATE, path], capture_output=True, text=True)
    return (res.stdout + res.stderr).strip()


def write_exe(path, body):
    with open(path, "w") as fh:
        fh.write(body)
    os.chmod(path, 0o755)


ENTRIES = ("cachy-console.desktop", "cachy-console-settings.desktop")

print("the entries as they are in the repository")
for name in ENTRIES + ("../autostart/cachy-console-session-env.desktop",):
    path = os.path.normpath(os.path.join(SRC, "share", "applications", name))
    check(f"{os.path.basename(path)} is valid, with no warnings or hints",
          validate(path), "")
settings = entry(os.path.join(SRC, "share", "applications", "cachy-console-settings.desktop"))
check("Cachy Console is in one menu category only",
      [c for c in settings.get("Desktop Entry", "Categories").split(";") if c], ["Game"])
check("with Start and Leave on its right-click menu",
      [settings.get(f"Desktop Action {a}", "Name") for a in ("start", "leave")],
      ["Start console mode", "Leave console mode"])
check("and its own icon", settings.get("Desktop Entry", "Icon"), "cachy-console")
if not VALIDATE:
    print("  SKIP  desktop-file-validate is not installed (desktop-file-utils)")

print()
print("the package, into /usr")
root = tempfile.mkdtemp(prefix="cachy-desktop-pkg-")
res = subprocess.run(["bash", os.path.join(SRC, "packaging", "install-files.sh")],
                     env=dict(os.environ, DESTDIR=root, PREFIX="/usr"),
                     capture_output=True, text=True)
check("install-files.sh succeeds", (res.returncode, res.stderr.strip()), (0, ""))
for name in ENTRIES:
    path = os.path.join(root, "usr", "share", "applications", name)
    check(f"{name} is installed", os.path.isfile(path), True)
    if not os.path.isfile(path):
        continue
    check(f"and valid", validate(path), "")
    missing = [f"{s}: {k}={prog}" for s, k, prog in execs(entry(path))
               if not os.access(os.path.join(root, "usr", "bin", prog), os.X_OK)]
    check(f"every Exec in it is a program the package puts in /usr/bin", missing, [])
check("the icon is in the hicolor theme every desktop falls back to",
      os.path.isfile(os.path.join(root, "usr", "share", "icons", "hicolor", "scalable",
                                  "apps", "cachy-console.svg")), True)
shutil.rmtree(root, ignore_errors=True)

print()
print("./install.sh, into a home directory")
home = tempfile.mkdtemp(prefix="cachy-desktop-home-")
stubs = os.path.join(home, "stubs")
os.makedirs(stubs)
# The desk's user manager is not this test's to change, and nothing is granted.
write_exe(os.path.join(stubs, "systemctl"), "#!/bin/sh\nexit 0\n")
write_exe(os.path.join(stubs, "sudo"), "#!/bin/sh\nexit 1\n")
# What install.sh checks for before it starts, so a build machine without Steam
# installs the same as a desk with it. None of them is run for anything else.
for name in ("steam", "gamescope", "xprop", "pactl"):
    if not shutil.which(name):
        write_exe(os.path.join(stubs, name), "#!/bin/sh\nexit 0\n")
apps = os.path.join(home, ".local", "share", "applications")
os.makedirs(apps)
# An entry from an older version, still in the menu.
with open(os.path.join(apps, "cachy-console-exit.desktop"), "w") as fh:
    fh.write("[Desktop Entry]\nType=Application\nName=Exit Console Mode\nExec=true\n")
env = {k: v for k, v in os.environ.items()
       if not k.startswith("XDG_") or k in ("XDG_RUNTIME_DIR", "XDG_SESSION_TYPE",
                                            "XDG_CURRENT_DESKTOP")}
env.update(HOME=home, PATH=stubs + os.pathsep + os.environ.get("PATH", ""))
res = subprocess.run(["bash", os.path.join(SRC, "install.sh"), "--no-setup"],
                     input="n\n" * 10, env=env, capture_output=True, text=True, timeout=300)
check("install.sh succeeds", res.returncode, 0)
if res.returncode:
    print(res.stdout[-1500:], res.stderr[-1500:])
bin_dir = os.path.join(home, ".local", "bin")
for name in ENTRIES:
    path = os.path.join(apps, name)
    check(f"{name} is installed", os.path.isfile(path), True)
    if not os.path.isfile(path):
        continue
    check("and valid", validate(path), "")
    found = execs(entry(path))
    # Plasma's menu does not search ~/.local/bin, so a bare name would not run.
    check("every Exec, actions included, is an absolute path into ~/.local/bin",
          [f"{s}: {k}={prog}" for s, k, prog in found
           if os.path.dirname(prog) != bin_dir or not os.access(prog, os.X_OK)], [])
check("the old Exit Console Mode entry is gone from the menu",
      os.path.exists(os.path.join(apps, "cachy-console-exit.desktop")), False)
check("the icon is in the user's hicolor theme",
      os.path.isfile(os.path.join(home, ".local", "share", "icons", "hicolor", "scalable",
                                  "apps", "cachy-console.svg")), True)

res = subprocess.run(["bash", os.path.join(SRC, "uninstall.sh")], input="y\n" * 5,
                     env=env, capture_output=True, text=True, timeout=120)
check("uninstall.sh takes the entries and the icon back out",
      [p for p in [os.path.join(apps, n) for n in ENTRIES]
       + [os.path.join(home, ".local", "share", "icons", "hicolor", "scalable", "apps",
                       "cachy-console.svg")] if os.path.exists(p)], [])
shutil.rmtree(home, ignore_errors=True)

print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s)")
    sys.exit(1)
print("all desktop entry tests passed")

#!/usr/bin/env python3
"""`cachy-console party-check`, end to end, with fake helpers beside it.

The helpers' own scanning is tested in test-pads.py and test-display.py; this
checks what the command makes of their answers: what it says, what it counts
as something to sort out, and its exit code. Nothing real is read or changed.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REAL = os.path.join(HERE, "..", "bin", "cachy-console")
FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def helper(path, body):
    with open(path, "w") as fh:
        fh.write("#!/usr/bin/env bash\n" + body)
    os.chmod(path, 0o755)


def party(scan, steam=None, config="", modules_ok=True):
    root = tempfile.mkdtemp()
    try:
        bindir = os.path.join(root, "bin")
        os.makedirs(bindir)
        shutil.copy(REAL, os.path.join(bindir, "cachy-console"))
        helper(os.path.join(bindir, "cachy-console-pads"),
               f"[ \"$1\" = party ] && cat <<'EOF'\n{json.dumps(scan)}\nEOF\n")
        steam = steam or {"xbox_support": False, "hidraw_overrides": []}
        helper(os.path.join(bindir, "cachy-console-display"),
               'case "$1" in\n'
               '  steam-checks) cat <<\'EOF\'\n' + json.dumps(steam) + '\nEOF\n;;\n'
               '  audio-input-list) echo "  microphones:"; echo "    USB mic  microphone";;\n'
               'esac\n')
        cfgdir = os.path.join(root, "config", "cachy-console")
        os.makedirs(cfgdir)
        with open(os.path.join(cfgdir, "config"), "w") as fh:
            fh.write(config)
        modules = os.path.join(root, "modules")
        os.makedirs(os.path.join(modules, os.uname().release if modules_ok else "6.0.0-other"))
        env = dict(os.environ, XDG_CONFIG_HOME=os.path.join(root, "config"),
                   CACHY_CONSOLE_MODULES_ROOT=modules, PATH=bindir + os.pathsep + "/usr/bin:/bin")
        res = subprocess.run([os.path.join(bindir, "cachy-console"), "party-check"],
                             capture_output=True, text=True, env=env, timeout=60)
        return res.returncode, res.stdout + res.stderr
    finally:
        shutil.rmtree(root, ignore_errors=True)


GUITAR = {"name": "CRKD Guitar", "role": "instrument", "protocol": "xinput",
          "what": "guitar", "slot": True, "link": "usb", "bus": "1-4"}
PS3 = {"name": "Guitar Hero Guitar", "role": "instrument", "protocol": "hid",
       "what": "PS3 Guitar Hero guitar", "slot": False, "link": "usb", "bus": "1-5",
       "hidraw": [["hidraw5", True]]}
PAD = {"name": "DualSense", "role": "pad", "kind": "playstation", "slot": True,
       "link": "bluetooth"}
STEAM = {"name": "Steam Controller Puck", "role": "pad", "kind": "steam", "slot": True,
         "link": "usb", "bus": "5-2"}


def scan(*devices, drops=()):
    return {"devices": list(devices), "xinput_slots": sum(d["slot"] for d in devices),
            "xinput_max": 4, "drops": list(drops)}


print("a band that is ready")
rule_present = any(os.path.exists(p) for p in (
    "/etc/udev/rules.d/61-cachy-console-instruments.rules",
    "/usr/lib/udev/rules.d/61-cachy-console-instruments.rules"))
code, out = party(scan(GUITAR, PS3, PAD, STEAM), config="PRIMARY_ONLY=off\n")
check("every player is listed with how it reaches the game",
      all(s in out for s in ("CRKD Guitar", "guitar, Xbox 360 style -- uses an Xbox slot",
                             "PS3 Guitar Hero guitar -- read directly by the game",
                             "Bluetooth, uses an Xbox slot", "3 of 4")), True)
check("the microphones come from the display helper", "USB mic" in out, True)
if rule_present:
    check("nothing to sort out, so it says ready and exits 0",
          (code, "Ready to play." in out), (0, True))

print()
print("what it flags")
code, out = party(scan(GUITAR, GUITAR, PAD, STEAM, dict(PAD, name="Pro Controller",
                                                         kind="switch")),
                  config="PRIMARY_ONLY=off\n")
check("five Xbox-style controllers is more than games can see",
      "5 Xbox-style controllers, and games only see the first 4." in out, True)
check("and that is something to sort out", code, 1)

code, out = party(scan(GUITAR, PAD, STEAM, PAD))
check("exactly four is said, but is not a problem on its own",
      ("All four are in use" in out, "Xbox-style controllers, and games" in out),
      (True, False))

code, out = party(scan(GUITAR), config="PRIMARY_ONLY=on\n")
check("hiding other controllers is flagged, since friends' pads would go",
      "friends' pads will not work" in out and code == 1, True)

code, out = party(scan(dict(PS3, hidraw=[["hidraw5", False]])), config="PRIMARY_ONLY=off\n")
if rule_present:
    check("an instrument the user cannot open says to replug it",
          "the game cannot read Guitar Hero Guitar (hidraw5)" in out, True)
code, out = party(scan(PS3), config="PRIMARY_ONLY=off\nINSTRUMENTS=off\n")
check("instruments present with INSTRUMENTS off is flagged",
      "INSTRUMENTS is off" in out and code == 1, True)

code, out = party(scan(GUITAR), steam={"xbox_support": True, "hidraw_overrides": [
    {"appid": "4452700", "name": "STAGE TOUR",
     "options": "PROTON_ENABLE_HIDRAW=0x12ba/0x0100 %command%"}]},
    config="PRIMARY_ONLY=off\n")
check("Xbox Configuration Support on is flagged",
      "Xbox Configuration Support is on" in out, True)
check("and a launch option that replaces the instrument list names the game",
      "STAGE TOUR sets PROTON_ENABLE_HIDRAW" in out
      and "PROTON_ENABLE_HIDRAW=0x12ba/0x0100 %command%" in out, True)

code, out = party(scan(GUITAR, drops=[{"name": "CRKD Guitar", "times": 2}]),
                  config="PRIMARY_ONLY=off\n")
check("a guitar that dropped out is flagged with the likely cause",
      "CRKD Guitar disconnected 2 times" in out and "powered USB hub" in out, True)

code, out = party(scan(GUITAR), config="PRIMARY_ONLY=off\n", modules_ok=False)
check("a pending restart after a kernel update is flagged",
      "restart the computer first" in out and code == 1, True)

code, out = party(scan(), config="PRIMARY_ONLY=off\n")
check("with nothing plugged in it says so rather than listing nothing",
      "nothing connected yet" in out, True)

print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s): " + ", ".join(FAILURES))
    sys.exit(1)
print("all party-check tests passed")

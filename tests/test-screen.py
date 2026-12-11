#!/usr/bin/env python3
"""Waking the TV: the output switched on, PJLink, HDMI-CEC -- and putting it back.

Everything a real screen does is faked: KWin's outputs come from a fake
kscreen-doctor whose state is a file, a projector is a small PJLink server on
localhost speaking the real protocol (with and without a password), and a TV
answers a fake cec-client or cec-ctl. Told to power on, each of them makes the
screen "appear" -- connected, switched off -- the way a real one does once it
has warmed up. The rules being pinned: only what applies is used, a screen that
was already on is left alone, and leaving puts back exactly what was done.
"""

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import socket
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, "..", "bin")

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


ROOT = tempfile.mkdtemp(prefix="cachy-screen-")
STATE = os.path.join(ROOT, "tv")          # the TV: "gone", "off" or "on"
LOG = os.path.join(ROOT, "log")
FAKES = os.path.join(ROOT, "bin")
os.makedirs(FAKES)
os.makedirs(os.path.join(ROOT, "config", "cachy-console"))
os.makedirs(os.path.join(ROOT, "run"))
# An empty /sys and /dev until the CEC cases make their own, so a real USB-CEC
# adapter on the machine running the tests is never found -- or sent a real
# power-on through the real cec-client.
os.makedirs(os.path.join(ROOT, "nosys", "class", "tty"))
os.makedirs(os.path.join(ROOT, "nodev"))
os.environ.update(CACHY_CONSOLE_SYSFS=os.path.join(ROOT, "nosys"),
                  CACHY_CONSOLE_DEV=os.path.join(ROOT, "nodev"))
os.environ.update(XDG_CONFIG_HOME=os.path.join(ROOT, "config"),
                  XDG_RUNTIME_DIR=os.path.join(ROOT, "run"),
                  XDG_CURRENT_DESKTOP="KDE",
                  CACHY_TEST_TV=STATE, CACHY_TEST_LOG=LOG,
                  PATH=FAKES + os.pathsep + os.environ.get("PATH", ""))

KSCREEN = r"""#!/bin/bash
tv="$(cat "$CACHY_TEST_TV")"
if [[ "$1" == -j ]]; then
    case "$tv" in
        gone) echo '{"outputs": [{"name": "DP-1", "connected": true, "enabled": true}]}' ;;
        off)  echo '{"outputs": [{"name": "DP-1", "connected": true, "enabled": true},
                                {"name": "HDMI-A-1", "connected": true, "enabled": false}]}' ;;
        on)   echo '{"outputs": [{"name": "DP-1", "connected": true, "enabled": true},
                                {"name": "HDMI-A-1", "connected": true, "enabled": true}]}' ;;
    esac
    exit 0
fi
echo "kscreen-doctor $*" >> "$CACHY_TEST_LOG"
case "$1" in
    output.HDMI-A-1.enable)  [[ "$tv" != gone ]] && echo on > "$CACHY_TEST_TV" ;;
    output.HDMI-A-1.disable) [[ "$tv" != gone ]] && echo off > "$CACHY_TEST_TV" ;;
esac
"""

# libcec's client: lists one adapter, and powers the TV on or off from stdin.
# With CACHY_TEST_CEC_DEAF set the TV's CEC is asleep (Eco standby, HDMI Link
# off): nothing acknowledges, and cec-client still exits 0, as the real one does.
CEC_CLIENT = r"""#!/bin/bash
if [[ "$1" == -l ]]; then echo "Found devices: 1"; exit 0; fi
read -r line
echo "cec-client $* <<< $line" >> "$CACHY_TEST_LOG"
echo "DEBUG:   [  251]	<< Broadcast (F) -> TV (0): POLL"
if [[ -n "$CACHY_TEST_CEC_DEAF" ]]; then
    echo "DEBUG:   [  388]	CEC transmission - received response - TRANSMIT_FAILED_ACK"
    echo "DEBUG:   [  471]	TV (0): device status changed into 'not present'"
    exit 0
fi
echo "DEBUG:   [  390]	TV (0): device status changed into 'present'"
[[ "$line" == "on 0" && "$(cat "$CACHY_TEST_TV")" == gone ]] && echo off > "$CACHY_TEST_TV"
exit 0
"""

CEC_CTL = r"""#!/bin/bash
echo "cec-ctl $*" >> "$CACHY_TEST_LOG"
if [[ -n "$CACHY_TEST_CEC_DEAF" ]]; then
    echo "	Tx, Not Acknowledged (4), Max Retries"
    exit 0
fi
[[ "$*" == *--image-view-on* && "$(cat "$CACHY_TEST_TV")" == gone ]] && echo off > "$CACHY_TEST_TV"
exit 0
"""


def install_fake(name, body):
    path = os.path.join(FAKES, name)
    with open(path, "w") as fh:
        fh.write(body)
    os.chmod(path, 0o755)


def remove_fake(name):
    try:
        os.remove(os.path.join(FAKES, name))
    except OSError:
        pass


install_fake("kscreen-doctor", KSCREEN)


class Projector:
    """A PJLink class 1 projector on localhost."""

    def __init__(self, password=None):
        self.password = password
        self.commands = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(5)
                seed = "498e4a67"
                conn.sendall(f"PJLINK {'1 ' + seed if self.password else '0'}\r".encode())
                # Lines end in a carriage return alone, as the standard says.
                data = b""
                try:
                    while not data.endswith(b"\r"):
                        chunk = conn.recv(1)
                        if not chunk:
                            break
                        data += chunk
                except OSError:
                    continue
                line = data.decode().strip()
                if self.password:
                    want = hashlib.md5((seed + self.password).encode()).hexdigest()
                    if not line.startswith(want):
                        conn.sendall(b"PJLINK ERRA\r")
                        continue
                    line = line[len(want):]
                self.commands.append(line)
                if line == "%1POWR 1":
                    if tv() == "gone":
                        set_tv("off")
                    conn.sendall(b"%1POWR=OK\r")
                elif line == "%1POWR 0":
                    conn.sendall(b"%1POWR=OK\r")
                elif line == "%1POWR ?":
                    conn.sendall(b"%1POWR=0\r")
                else:
                    conn.sendall((line.split() or ["%1"])[0].encode() + b"=ERR1\r")

    def close(self):
        self.sock.close()


def tv():
    with open(STATE) as fh:
        return fh.read().strip()


def set_tv(value):
    with open(STATE, "w") as fh:
        fh.write(value + "\n")


def log():
    try:
        with open(LOG) as fh:
            return [l.rstrip("\n") for l in fh]
    except OSError:
        return []


def configure(text):
    with open(os.path.join(ROOT, "config", "cachy-console", "config"), "w") as fh:
        fh.write("DISPLAY=HDMI-A-1\nSCREEN_WAKE_WAIT=5\n" + text)
    try:
        os.remove(LOG)
    except OSError:
        pass


loader = importlib.machinery.SourceFileLoader("ccd", os.path.join(BIN, "cachy-console-display"))
spec = importlib.util.spec_from_loader("ccd", loader)
ccd = importlib.util.module_from_spec(spec)
loader.exec_module(ccd)
ccd.cec_devices = lambda: []          # no kernel CEC device unless a case says so


# Only the fake CEC tools exist, whether or not libcec is installed here.
class _Shutil:
    def __getattr__(self, name):
        return getattr(shutil, name)

    @staticmethod
    def which(name, *a, **k):
        found = shutil.which(name, *a, **k)
        if name in ("cec-client", "cec-ctl") and found and \
                os.path.dirname(found) != FAKES:
            return None
        return found


ccd.shutil = _Shutil()


class Args:
    name = None


def wake():
    try:
        return ccd.cmd_screen_wake(Args()), ""
    except ccd.DisplayError as exc:
        return 2, str(exc)


def sleep():
    return ccd.cmd_screen_sleep(Args())


def record():
    return ccd.read_screen_state()


print("a TV that is connected but switched off in Display Settings")
configure("")
set_tv("off")
rc, _ = wake()
check("its output is switched on", (rc, tv()), (0, "on"))
check("and that is written down", record(), {"connector": "HDMI-A-1", "output": True})
sleep()
check("leaving switches it back off", tv(), "off")
check("and forgets what it did", record(), {})

print()
print("a TV that was already on")
configure("")
set_tv("on")
rc, _ = wake()
check("is left alone", (rc, log(), record()), (0, [], {}))
sleep()
check("and is still on afterwards, nothing put back that console mode did not do",
      (tv(), log()), ("on", []))

print()
print("a TV the PC cannot see at all, with nothing configured")
configure("")
set_tv("gone")
rc, why = wake()
check("is refused, not guessed at", (rc, log()), (2, []))
check("and the message says what would make it work",
      all(w in why for w in ("Active or", "PJLink", "USB-CEC", "TV power tab")), True)

configure("SCREEN_WAKE=off\n")
set_tv("off")
rc, why = wake()
check("SCREEN_WAKE=off never switches anything", (rc, tv(), "SCREEN_WAKE is off" in why),
      (2, "off", True))

print()
print("a projector on the network (PJLink)")
projector = Projector()
configure(f"SCREEN_PJLINK=127.0.0.1:{projector.port}\n")
set_tv("gone")
rc, _ = wake()
check("is sent PJLink's power-on", projector.commands[:1], ["%1POWR 1"])
check("waited for, and switched on once it appears", (rc, tv()), (0, "on"))
check("both are written down", record(),
      {"connector": "HDMI-A-1", "pjlink": True, "output": True})
sleep()
check("leaving switches the output off and puts it in standby",
      (tv(), projector.commands[-1]), ("off", "%1POWR 0"))

configure(f"SCREEN_PJLINK=127.0.0.1:{projector.port}\nSCREEN_OFF_AFTER=off\n")
set_tv("gone")
projector.commands.clear()
wake()
sleep()
check("SCREEN_OFF_AFTER=off leaves its power alone", projector.commands, ["%1POWR 1"])
projector.close()

locked = Projector(password="secret")
configure(f"SCREEN_PJLINK=127.0.0.1:{locked.port}\nSCREEN_PJLINK_PASSWORD=secret\n")
set_tv("gone")
rc, _ = wake()
check("a projector with a PJLink password is answered with the right digest",
      (rc, locked.commands[:1]), (0, ["%1POWR 1"]))
configure(f"SCREEN_PJLINK=127.0.0.1:{locked.port}\nSCREEN_PJLINK_PASSWORD=wrong\n")
set_tv("gone")
try:
    ccd.pjlink_power(ccd.read_config(), True)
    said = ""
except ccd.PJLinkError as exc:
    said = str(exc)
check("and a wrong password is said as such", "password is wrong" in said, True)
locked.close()

configure("SCREEN_PJLINK=127.0.0.1:1\n")
set_tv("gone")
rc, why = wake()
check("a projector that does not answer is a clear failure, not a hang",
      (rc, "cannot see" in why), (2, True))

print()
print("a TV through HDMI-CEC")

# A pretend /sys and /dev holding one Pulse-Eight adapter (USB vendor 2548),
# whose serial port this user may or may not be allowed to open.
SYS = os.path.join(ROOT, "sys")
DEV = os.path.join(ROOT, "dev")
usb = os.path.join(SYS, "devices", "usb1", "1-1")
os.makedirs(os.path.join(usb, "1-1:1.0"))
with open(os.path.join(usb, "idVendor"), "w") as fh:
    fh.write("2548\n")
os.makedirs(os.path.join(SYS, "class", "tty", "ttyACM0"))
os.symlink(os.path.join(usb, "1-1:1.0"), os.path.join(SYS, "class", "tty", "ttyACM0", "device"))
os.makedirs(DEV)
NODE = os.path.join(DEV, "ttyACM0")
open(NODE, "w").close()
os.environ.update(CACHY_CONSOLE_SYSFS=SYS, CACHY_CONSOLE_DEV=DEV)

os.chmod(NODE, 0o000)
configure("")
set_tv("gone")
rc, why = wake()
check("an adapter with no libcec to drive it says to install it",
      (rc, "sudo pacman -S libcec" in why), (2, True))

install_fake("cec-client", CEC_CLIENT)
rc, why = wake()
check("an adapter this user cannot open is said as such, with the fix",
      (rc, "cannot open it" in why and "install.sh" in why, log()), (2, True, []))
os.chmod(NODE, 0o600)

configure("")
set_tv("gone")
rc, _ = wake()
check("once it can be opened, libcec's client powers the TV on, as a playback device",
      [l for l in log() if l.startswith("cec-client")], ["cec-client -t p -s -d 17 <<< on 0"])
check("and once it appears its output is switched on", (rc, tv()), (0, "on"))
sleep()
check("leaving puts it in standby the same way",
      [l for l in log() if l.startswith("cec-client")][-1],
      "cec-client -t p -s -d 17 <<< standby 0")

# Eco standby, or HDMI Link off: cec-client exits 0 though nothing answered.
configure("")
set_tv("gone")
os.environ["CACHY_TEST_CEC_DEAF"] = "1"
rc, why = wake()
del os.environ["CACHY_TEST_CEC_DEAF"]
check("a TV that never acknowledges is a failure that says so, not a 60s wait",
      (rc, "did not answer on HDMI-CEC" in why, "HDMI Link" in why, "Eco" in why,
       record().get("cec")),
      (2, True, True, True, None))

configure("SCREEN_CEC=off\n")
set_tv("gone")
rc, _ = wake()
check("SCREEN_CEC=off never uses the adapter", (rc, log()), (2, []))
remove_fake("cec-client")

install_fake("cec-ctl", CEC_CTL)
ccd.cec_devices = lambda: ["/dev/cec0"]
configure("")
set_tv("gone")
rc, _ = wake()
check("a kernel CEC device is driven with cec-ctl, as a playback device",
      [l for l in log() if l.startswith("cec-ctl")],
      ["cec-ctl -d /dev/cec0 --playback --to 0 --image-view-on"])
sleep()
check("and put in standby with it",
      [l for l in log() if l.startswith("cec-ctl")][-1],
      "cec-ctl -d /dev/cec0 --playback --to 0 --standby")
configure("")
set_tv("gone")
os.environ["CACHY_TEST_CEC_DEAF"] = "1"
rc, why = wake()
del os.environ["CACHY_TEST_CEC_DEAF"]
check("and a TV that does not acknowledge cec-ctl is said as such too",
      (rc, "did not answer on HDMI-CEC" in why), (2, True))
ccd.cec_devices = lambda: []
remove_fake("cec-ctl")

print()
print("the Steam button's watcher")
wloader = importlib.machinery.SourceFileLoader("ccw", os.path.join(BIN, "cachy-console-watch"))
wspec = importlib.util.spec_from_loader("ccw", wloader)
ccw = importlib.util.module_from_spec(wspec)
wloader.exec_module(ccw)
notes = []
ccw.notify = lambda summary, body: notes.append(summary)
ccw.log = lambda *a, **k: None

# A helper whose `has` is the TV being on, and whose screen-wake switches it on.
helper = os.path.join(FAKES, "fake-display-helper")
install_fake("fake-display-helper", r"""#!/bin/bash
case "$1" in
    has)         [[ "$(cat "$CACHY_TEST_TV")" == on ]] ;;
    screen-wake) echo "screen-wake $2" >> "$CACHY_TEST_LOG"
                 [[ "$(cat "$CACHY_TEST_TV")" == off ]] && echo on > "$CACHY_TEST_TV"
                 if [[ "$(cat "$CACHY_TEST_TV")" == gone ]]; then
                     echo "cachy-console-display: PJLink: cannot reach 10.0.0.9:4352" >&2
                     echo "cachy-console-display: The PC cannot see $2 while it is in standby." >&2
                     exit 2
                 fi ;;
esac
""")
configure("")
set_tv("off")
session = ccw.Session("cachy-console", helper, "HDMI-A-1")
check("a TV switched off is woken when the Steam button is pressed",
      (session.connected(), log()), (True, ["screen-wake HDMI-A-1"]))
check("with a notification, since a TV takes a while to come up",
      notes, ["Turning on the TV"])

set_tv("gone")
session = ccw.Session("cachy-console", helper, "HDMI-A-1")
first = session.connected()
check("one that cannot be woken keeps the reason, for the notification",
      session.wake_error, "The PC cannot see HDMI-A-1 while it is in standby.")
second = session.connected()
check("one that cannot be woken is tried once, not on every poll",
      (first, second, log().count("screen-wake HDMI-A-1")), (False, False, 2))

set_tv("on")
session = ccw.Session("cachy-console", helper, "HDMI-A-1")
os.remove(LOG)
check("and a TV already on is never asked", (session.connected(), log()), (True, []))

shutil.rmtree(ROOT, ignore_errors=True)
print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s)")
    sys.exit(1)
print("all screen wake tests passed")

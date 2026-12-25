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
if [[ "$line" == "pow 0" ]]; then
    # Warming for CACHY_TEST_WARM questions, then on, as a real TV says.
    n=$(( $(cat "$CACHY_TEST_LOG.pow" 2>/dev/null || echo 0) + 1 ))
    echo "$n" > "$CACHY_TEST_LOG.pow"
    if (( n <= ${CACHY_TEST_WARM:-0} )); then
        echo "power status: in transition from standby to on"
    else
        echo "power status: on"
    fi
    exit 0
fi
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
if [[ "$*" == *--give-device-power-status* ]]; then
    n=$(( $(cat "$CACHY_TEST_LOG.pow" 2>/dev/null || echo 0) + 1 ))
    echo "$n" > "$CACHY_TEST_LOG.pow"
    if (( n <= ${CACHY_TEST_WARM:-0} )); then state="to-on (0x02)"; else state="on (0x00)"; fi
    echo "	CEC_MSG_REPORT_POWER_STATUS (0x90):"
    echo "		pwr-state: $state"
    exit 0
fi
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
        self.power = "0"
        self.warm_polls = 0     # "POWR ?" answers of warming before on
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
                    self.power = "3"
                    conn.sendall(b"%1POWR=OK\r")
                elif line == "%1POWR 0":
                    self.power = "0"
                    conn.sendall(b"%1POWR=OK\r")
                elif line == "%1POWR ?":
                    if self.power == "3":
                        if self.warm_polls <= 0:
                            self.power = "1"
                        self.warm_polls -= 1
                    conn.sendall(f"%1POWR={self.power}\r".encode())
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
    for path in (LOG, LOG + ".pow"):
        try:
            os.remove(path)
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
check("SCREEN_OFF_AFTER=off leaves its power alone",
      [c for c in projector.commands if c != "%1POWR ?"], ["%1POWR 1"])

print()
print("a screen still starting when its HDMI connects")
import time as _time
configure(f"SCREEN_PJLINK=127.0.0.1:{projector.port}\n")
set_tv("gone")
projector.commands.clear()
projector.warm_polls = 2
real_sleep = _time.sleep
naps = []
ccd.time.sleep = lambda n: naps.append(n)
try:
    rc, _ = wake()
finally:
    ccd.time.sleep = real_sleep
check("a projector warming up is asked until it says it is on, before Big Picture",
      (rc, projector.commands.count("%1POWR ?"), projector.power), (0, 3, "1"))
configure(f"SCREEN_PJLINK=127.0.0.1:{projector.port}\nSCREEN_WAIT_WARM=off\n")
set_tv("gone")
projector.commands.clear()
projector.warm_polls = 5
wake()
check("SCREEN_WAIT_WARM=off does not wait for it", projector.commands.count("%1POWR ?"), 0)
sleep()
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
os.environ["CACHY_TEST_WARM"] = "2"
configure("")
set_tv("gone")
ccd.time.sleep = lambda n: None
try:
    rc, _ = wake()
finally:
    ccd.time.sleep = real_sleep
    del os.environ["CACHY_TEST_WARM"]
check("over HDMI-CEC, Big Picture waits until the TV stops saying it is starting",
      (rc, open(LOG + ".pow").read().strip()), (0, "3"))
sleep()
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
print("a projector plugged into a Home Assistant smart plug")
import http.server
import time


class HomeAssistant:
    """Home Assistant's REST API on localhost: a plug, a lamp, a sensor."""

    def __init__(self, token="abc123", direct_power_on=True):
        self.token, self.direct = token, direct_power_on
        self.calls = []
        self.states = {"switch.projector_plug": "off", "light.lamp": "on",
                       "sensor.temperature": "21"}
        # Everything a real install mixes in with the plug that powers a screen.
        def ent(entity_id, device=None, **more):
            return dict({"entity_id": entity_id, "device_id": device, "area_id": None,
                         "entity_category": None, "disabled_by": None, "hidden_by": None,
                         "name": None, "original_name": None, "device_class": None,
                         "original_device_class": None}, **more)
        self.entities = [
            ent("switch.projector_plug", "plug1", original_device_class="outlet"),
            ent("switch.projector_plug_child_lock", "plug1", entity_category="config",
                original_name="Child lock"),
            ent("sensor.projector_plug_power", "plug1"),
            ent("switch.strip_socket_1", "strip", original_device_class="outlet"),
            ent("switch.strip_socket_2", "strip", original_device_class="outlet"),
            ent("switch.garage_relay", "relay1"),
            ent("light.hall_relay", "relay2"),
            ent("light.lamp", "bulb"),
            ent("switch.adguard_protection", "adguard"),
            ent("switch.old_plug", "plug2", disabled_by="user"),
            ent("switch.hidden_plug", "plug3", hidden_by="user"),
            ent("input_boolean.guest_mode"),
            ent("switch.template_thing"),
        ]
        self.devices = [
            {"id": "plug1", "name": "Smart Plug 3", "name_by_user": "Projector Plug",
             "area_id": "living", "entry_type": None, "disabled_by": None},
            {"id": "strip", "name": "Power Strip", "name_by_user": None,
             "area_id": "office", "entry_type": None, "disabled_by": None},
            {"id": "relay1", "name": "Garage Relay", "name_by_user": None,
             "area_id": None, "entry_type": None, "disabled_by": None},
            {"id": "relay2", "name": "Hall Relay", "name_by_user": None,
             "area_id": None, "entry_type": None, "disabled_by": None},
            {"id": "bulb", "name": "Lamp", "name_by_user": None,
             "area_id": "living", "entry_type": None, "disabled_by": None},
            {"id": "adguard", "name": "AdGuard Home", "name_by_user": None,
             "area_id": None, "entry_type": "service", "disabled_by": None},
            {"id": "plug2", "name": "Old Plug", "name_by_user": None,
             "area_id": None, "entry_type": None, "disabled_by": None},
            {"id": "plug3", "name": "Hidden Plug", "name_by_user": None,
             "area_id": None, "entry_type": None, "disabled_by": None},
        ]
        self.areas = [{"area_id": "living", "name": "Living Room"},
                      {"area_id": "office", "name": "Office"}]
        for e in self.entities:
            self.states.setdefault(e["entity_id"], "off")
        self.states["switch.garage_relay"] = "unavailable"
        self.attributes = {
            "light.lamp": {"supported_color_modes": ["color_temp", "hs"]},
            "light.hall_relay": {"supported_color_modes": ["onoff"]},
            "switch.strip_socket_1": {"friendly_name": "Power Strip Socket 1"},
            "switch.strip_socket_2": {"friendly_name": "Power Strip Socket 2"},
        }
        ha = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def authorised(self):
                if self.headers.get("Authorization") != f"Bearer {ha.token}":
                    self.reply(401, {"message": "Unauthorized"})
                    return False
                return True

            def do_GET(self):
                if self.path == "/api/websocket":
                    return self.websocket()
                if not self.authorised():
                    return
                names = {"switch.projector_plug": "Projector plug", "light.lamp": "Lamp"}
                items = [{"entity_id": e, "state": st,
                          "last_changed": "2026-01-01T00:00:00.000000+00:00",
                          "attributes": {"friendly_name": names.get(e, e)}}
                         for e, st in ha.states.items()]
                if self.path == "/api/states":
                    return self.reply(200, items)
                entity = self.path.rsplit("/", 1)[-1]
                hit = [i for i in items if i["entity_id"] == entity]
                self.reply(200, hit[0]) if hit else self.reply(404, {"message": "not found"})

            # Home Assistant's websocket: auth, then registry and state lists.
            def websocket(self):
                import base64
                key = self.headers["Sec-WebSocket-Key"]
                accept = base64.b64encode(hashlib.sha1(
                    (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
                self.send_response(101)
                self.send_header("Upgrade", "websocket")
                self.send_header("Connection", "Upgrade")
                self.send_header("Sec-WebSocket-Accept", accept)
                self.end_headers()
                self.wfile.flush()

                def send(msg):
                    data = json.dumps(msg).encode()
                    n = len(data)
                    head = bytes([0x81]) + (bytes([n]) if n < 126 else
                                            bytes([126]) + n.to_bytes(2, "big") if n < 65536 else
                                            bytes([127]) + n.to_bytes(8, "big"))
                    self.wfile.write(head + data)
                    self.wfile.flush()

                def recv():
                    b0, b1 = self.rfile.read(2)
                    n = b1 & 0x7F
                    if n == 126:
                        n = int.from_bytes(self.rfile.read(2), "big")
                    elif n == 127:
                        n = int.from_bytes(self.rfile.read(8), "big")
                    mask = self.rfile.read(4)
                    data = bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(n)))
                    return json.loads(data)

                send({"type": "auth_required"})
                if recv().get("access_token") != ha.token:
                    return send({"type": "auth_invalid"})
                send({"type": "auth_ok"})
                answers = {"config/entity_registry/list": ha.entities,
                           "config/device_registry/list": ha.devices,
                           "config/area_registry/list": ha.areas,
                           "get_states": [{"entity_id": e, "state": st,
                                           "attributes": ha.attributes.get(e, {})}
                                          for e, st in ha.states.items()]}
                try:
                    while True:
                        msg = recv()
                        send({"id": msg["id"], "type": "result", "success": True,
                              "result": answers[msg["type"]]})
                except (ValueError, OSError):
                    return

            def do_POST(self):
                if not self.authorised():
                    return
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                action = self.path.rsplit("_", 1)[-1]
                ha.calls.append((action, body["entity_id"]))
                ha.states[body["entity_id"]] = action
                if body["entity_id"] == "switch.projector_plug" and action == "on" \
                        and ha.direct and tv() == "gone":
                    set_tv("off")
                if body["entity_id"] == "switch.projector_plug" and action == "off":
                    set_tv("gone")
                self.reply(200, [])

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


hass = HomeAssistant()
ha_conf = (f"SCREEN_HA_URL={hass.url}\nSCREEN_HA_TOKEN=abc123\n"
           "SCREEN_HA_ENTITY=switch.projector_plug\nSCREEN_HA_SETTLE=3\n"
           "SCREEN_LAMP_CARE=off\n")
configure("")
config = ccd.read_config()
config.update(SCREEN_HA_URL=hass.url, SCREEN_HA_TOKEN="abc123")
found = ccd.ha_devices(config)
check("only switches that power a device are listed: plugs first, by room and name",
      [(r["entity"], r["kind"], r["name"], r["area"]) for r in found],
      [("switch.projector_plug", "plug", "Projector Plug", "Living Room"),
       ("switch.strip_socket_1", "plug", "Power Strip Socket 1", "Office"),
       ("switch.strip_socket_2", "plug", "Power Strip Socket 2", "Office"),
       ("switch.garage_relay", "switch", "Garage Relay", ""),
       ("light.hall_relay", "relay", "Hall Relay", "")])
check("so no sensors, settings switches, bulbs, services, helpers, hidden or disabled",
      {e["entity_id"] for e in hass.entities} - {r["entity"] for r in found},
      {"switch.projector_plug_child_lock", "sensor.projector_plug_power", "light.lamp",
       "switch.adguard_protection", "switch.old_plug", "switch.hidden_plug",
       "input_boolean.guest_mode", "switch.template_thing"})
hass.entities += [{"entity_id": f"sensor.thing_{i}", "device_id": "plug1",
                   "entity_category": "diagnostic"} for i in range(3000)]
check("a big install's registry (frames over 64 KiB) reads the same",
      [r["entity"] for r in ccd.ha_devices(config)], [r["entity"] for r in found])
del hass.entities[-3000:]
check("an offline plug says so", ccd.ha_device_label(found[3]), "Garage Relay  (offline)")
check("and the rest name their room", ccd.ha_device_label(found[0]),
      "Projector Plug — Living Room  (off)")
config["SCREEN_HA_TOKEN"] = "wrong"
try:
    ccd.ha_devices(config)
    said = ""
except ccd.HomeAssistantError as exc:
    said = str(exc)
check("a wrong token is said as such", "refused the access token" in said, True)

configure(ha_conf + "SCREEN_HA_OFF_DELAY=0\n")
set_tv("gone")
rc, _ = wake()
check("the plug is switched on, and the screen it powers is switched on",
      (rc, hass.calls, tv()), (0, [("on", "switch.projector_plug")], "on"))
check("and that is written down", record(),
      {"connector": "HDMI-A-1", "ha": True, "output": True})
sleep()
check("leaving switches the output off and the plug off",
      (hass.calls[-1], hass.states["switch.projector_plug"]),
      (("off", "switch.projector_plug"), "off"))

hass.calls.clear()
hass.states["switch.projector_plug"] = "on"
configure(ha_conf + "SCREEN_HA_OFF_DELAY=0\n")
set_tv("gone")
wake()
sleep()
check("a plug someone else had on is never touched", hass.calls, [])

# Without Direct Power On the projector sits in standby once powered, until
# PJLink (or CEC) turns it on.
hass.direct = False
hass.calls.clear()
hass.states["switch.projector_plug"] = "off"
projector = Projector()
configure(ha_conf + f"SCREEN_PJLINK=127.0.0.1:{projector.port}\nSCREEN_HA_OFF_DELAY=0\n")
set_tv("gone")
rc, _ = wake()
check("a projector that waits in standby is powered, then turned on with PJLink",
      (rc, hass.calls, projector.commands[:1], tv()),
      (0, [("on", "switch.projector_plug")], ["%1POWR 1"], "on"))
sleep()
check("and leaving puts it in standby before the plug goes off",
      (projector.commands[-1], hass.calls[-1]), ("%1POWR 0", ("off", "switch.projector_plug")))
projector.close()
hass.direct = True

# The real delay: in the background, and cancelled by coming straight back.
hass.calls.clear()
hass.states["switch.projector_plug"] = "off"
configure(ha_conf + "SCREEN_HA_OFF_DELAY=1\n")
set_tv("gone")
wake()
sleep()
check("leaving does not wait for the cool-down", hass.calls, [("on", "switch.projector_plug")])
time.sleep(4)
check("and the plug goes off once it has passed", hass.calls[-1], ("off", "switch.projector_plug"))

hass.calls.clear()
hass.states["switch.projector_plug"] = "off"
configure(ha_conf + "SCREEN_HA_OFF_DELAY=2\n")
set_tv("gone")
wake()
sleep()
set_tv("off")                       # still powered, as it would be
rc, _ = wake()
time.sleep(4)
check("coming back within the cool-down cancels the switch-off",
      (rc, hass.calls), (0, [("on", "switch.projector_plug")]))
check("and the plug is still console mode's to switch off", record().get("ha"), True)
configure(ha_conf + "SCREEN_HA_OFF_DELAY=0\n")
sleep()
check("which it does on the next leaving", hass.calls[-1], ("off", "switch.projector_plug"))

print()
print("never cutting a projector's power while it is hot")


def cool(curve, delay=120, sensor=("sensor.projector_plug_power", "W"), says=None,
         wanted=lambda t: True, limit=3600):
    """(may the power be cut, seconds that took, reminders)"""
    clock = {"t": 0.0}
    names = ("ha_power_sensor", "ha_watts", "pjlink_power_status", "cec_power_status")
    real = {n: getattr(ccd, n) for n in names}
    reminders = []

    def at(points):
        return [v for t, v in points if t <= clock["t"]][-1]
    ccd.ha_power_sensor = lambda c: sensor
    ccd.ha_watts = lambda c, s: at(curve)
    ccd.pjlink_power_status = lambda c: at(says) if says else None
    ccd.cec_power_status = lambda c: None
    try:
        ok = ccd.wait_for_cool({}, delay, lambda: wanted(clock["t"]),
                               lambda: reminders.append(clock["t"]), limit=limit,
                               clock=lambda: clock["t"],
                               nap=lambda n: clock.__setitem__("t", clock["t"] + n))
    finally:
        for n, f in real.items():
            setattr(ccd, n, f)
    return ok, round(clock["t"]), len(reminders)


# Measured on the real Optoma turned off with its plug on: 276 W, 11 W, 0 W.
ok, t, said = cool([(0, 276.5), (300, 11.3), (308, 0.0)])
check("the cool-down counts from the lamp going out, not from leaving", (ok, t, said),
      (True, 420, 0))
check("a lamp that stays lit is never cut, and that is said once",
      cool([(0, 276.5)]), (False, 3600, 1))
check("a delay of 0 still leaves it a minute", cool([(0, 0.0)], delay=0)[:2], (True, 60))
ok, t, _ = cool([(0, 276.5), (10, 5.0), (60, 270.0), (200, 0.0)])
check("lit again meanwhile starts the cool-down over", (ok, t), (True, 320))
ok, t, _ = cool([(0, 0.0), (100, None), (200, 0.0)])
check("readings lost meanwhile do not count as cooling", (ok, t), (True, 320))
ok, t, _ = cool([(0, 30.0), (110, 18.0), (130, 6.0)])
check("a fan still slowing down is waited for", (ok, t > 145), (True, True))
check("nothing to tell by: the power stays on", cool([(0, None)], sensor=None)[0], False)
ok, t, _ = cool([(0, None)], sensor=None,
                says=[(0, "on"), (10, "cooling"), (90, "standby")])
check("PJLink's own cooling and standby are enough without a reading", (ok, t), (True, 210))
ok, t, _ = cool([(0, 11.0)], says=[(0, "cooling"), (90, "standby")])
check("and its cooling is believed over a low reading", (ok, t), (True, 210))
check("called off while it waits", cool([(0, 0.0)], wanted=lambda t: t < 50)[:2], (False, 50))

# The real background process, with a plug that reads a lit lamp.
care = ha_conf.replace("SCREEN_LAMP_CARE=off\n", "")
hass.states["sensor.projector_plug_power"] = "276.5"
hass.attributes["sensor.projector_plug_power"] = {"device_class": "power",
                                                  "unit_of_measurement": "W"}
hass.calls.clear()
hass.states["switch.projector_plug"] = "off"
configure(care + "SCREEN_WAIT_WARM=off\nSCREEN_HA_OFF_DELAY=0\n")
set_tv("gone")
wake()
set_tv("on")
with open(ccd.SCREEN_STATE, "w") as fh:     # KWin switched it on by itself
    json.dump({"connector": "HDMI-A-1", "ha": True}, fh)
sleep()
time.sleep(3)
check("leaving with the lamp lit leaves its power on, whatever the delay", hass.calls,
      [("on", "switch.projector_plug")])
check("and takes its signal away, so the projector turns itself off", tv(), "off")
check("coming back calls the switch-off off", (ccd.ha_cancel_pending(),
                                               os.path.exists(ccd.HA_PENDING)), (True, False))


def by_hand(*more):
    args = type("A", (), {"after": 0, "pending": False, "state": "off", "force": bool(more)})
    try:
        return ccd.cmd_ha_power(args)
    except ccd.DisplayError as exc:
        return "lamp is lit" in str(exc)


check("ha-power off refuses a lit lamp", (by_hand(), hass.calls[-1][0]), (True, "on"))
check("unless forced", (by_hand("force"), hass.calls[-1][0]), (0, "off"))

# Back while it is in standby on our plug, with nothing else to wake it.
hass.states["sensor.projector_plug_power"] = "0.0"
hass.states["switch.projector_plug"] = "on"
hass.calls.clear()
try:
    check("a cooled projector in standby is restarted from its plug",
          (ccd.restart_by_plug(ccd.read_config(), "HDMI-A-1", nap=lambda n: None),
           [c[0] for c in hass.calls]), (True, ["off", "on"]))
    hass.states["sensor.projector_plug_power"] = "276.5"
    hass.calls.clear()
    check("a lit one never is", (ccd.restart_by_plug(ccd.read_config(), "HDMI-A-1"), hass.calls),
          (False, []))
    configure(care + "SCREEN_WAIT_WARM=off\n")
    hass.calls.clear()
    set_tv("gone")
    rc, _ = wake()
    check("a lit projector that is not seen is not restarted from a plug left on",
          (rc, hass.calls), (2, []))
    hass.states["sensor.projector_plug_power"] = "0.0"
    rc, _ = wake()
    check("one that is just off, its plug on, is: and the plug is ours afterwards",
          (rc, [c[0] for c in hass.calls], tv(), record().get("ha")),
          (0, ["off", "on"], "on", True))
finally:
    if os.path.exists(ccd.SCREEN_STATE):
        os.remove(ccd.SCREEN_STATE)
del hass.attributes["sensor.projector_plug_power"]
hass.states["sensor.projector_plug_power"] = "off"
hass.states["switch.projector_plug"] = "off"
set_tv("gone")

print()
print("waiting for a projector's lamp, from its plug's power reading")
# Measured on the real Optoma, 2026-12-18: seconds after the plug went on, and
# the plug's reading (it reports every 5 s). HDMI connected at 41 s.
CURVE = [(0, 0.0), (8, 6.2), (13, 9.5), (18, 84.2), (28, 95.1), (33, 107.1), (38, 124.1),
         (43, 137.2), (48, 148.6), (53, 160.1), (58, 176.3), (63, 188.4), (68, 200.9),
         (73, 218.3), (78, 230.5), (83, 242.3), (88, 254.2), (93, 276.7)]


def replay(curve, full=None, start=41, limit=150, sensor=("sensor.projector_plug_power", "W")):
    clock = {"t": float(start)}
    real = (ccd.ha_power_sensor, ccd.ha_watts, ccd.read_full_power, ccd.write_full_power)
    learned = []
    ccd.ha_power_sensor = lambda c: sensor
    ccd.ha_watts = lambda c, s: [w for t, w in curve if t <= clock["t"]][-1]
    ccd.read_full_power = lambda s: full
    ccd.write_full_power = lambda s, w: learned.append(w)
    try:
        said = ccd.wait_for_warm({"SCREEN_WARM_WAIT": str(limit)}, "HDMI-A-1",
                                 clock=lambda: clock["t"],
                                 nap=lambda n: clock.__setitem__("t", clock["t"] + n))
    finally:
        ccd.ha_power_sensor, ccd.ha_watts, ccd.read_full_power, ccd.write_full_power = real
    return round(clock["t"]), said, learned


t, said, learned = replay(CURVE)
check("the first time, Big Picture waits for the draw to stop climbing, not for HDMI",
      (93 <= t <= 110, "warmed up (276.7 W" in said), (True, True))
check("and the full draw is remembered", learned, [276.7])
t, said, _ = replay(CURVE, full=276.7)
check("after that it starts as soon as the lamp is near full", (t, "warmed up" in said), (93, True))
eco = [(t0, w * 0.7) for t0, w in CURVE]
t, said, learned = replay(eco, full=276.7)
check("in Eco lamp mode (less than remembered) it still starts once the draw settles",
      (93 <= t <= 110, [round(w, 1) for w in learned]), (True, [193.7]))
t, said, _ = replay([(0, 0.0), (8, 6.2)], limit=30)
check("a lamp that never lights is waited for only SCREEN_WARM_WAIT, then it starts anyway",
      (t - 41 >= 30 and t - 41 < 34, "starting anyway" in said), (True, True))
t, said, _ = replay(CURVE, sensor=None)
check("a plug that does not measure power is not waited on at all", (t, said), (41, ""))
config = {"SCREEN_WAIT_WARM": "off"}
check("and SCREEN_WAIT_WARM=off never waits", ccd.wait_for_warm(config, "HDMI-A-1"), "")

# Console mode starts while the lamp warms, unless told to wait for it.
real_warm = ccd.wait_for_warm
asked = []
ccd.wait_for_warm = lambda config, connector, **k: asked.append(connector) or "warmed up"
try:
    said = ccd.wait_until_ready({}, "HDMI-A-1", (), plugged=True, nap=lambda n: None)
    check("by default the lamp isn't waited for: Big Picture comes up as it warms",
          (asked, said), ([], []))
    said = ccd.wait_until_ready({"SCREEN_WAIT_WARM": "full"}, "HDMI-A-1", (), plugged=True,
                                nap=lambda n: None)
    check("SCREEN_WAIT_WARM=full waits for it", (asked, said), (["HDMI-A-1"], ["warmed up"]))
finally:
    ccd.wait_for_warm = real_warm

# The sensor is found on the plug's own device, by its power device class.
hass.attributes["sensor.projector_plug_power"] = {"device_class": "power",
                                                  "unit_of_measurement": "W"}
configure(ha_conf)
check("the plug's own power sensor is found on its Home Assistant device",
      ccd.ha_power_sensor(ccd.read_config()), ("sensor.projector_plug_power", "W"))
del hass.attributes["sensor.projector_plug_power"]

hass.close()
configure(f"SCREEN_HA_URL=http://127.0.0.1:1\nSCREEN_HA_TOKEN=x\n"
          "SCREEN_HA_ENTITY=switch.projector_plug\n")
set_tv("gone")
rc, why = wake()
check("Home Assistant not answering is a clear failure that says so",
      (rc, "cannot reach Home Assistant" in why), (2, True))

print()
print("relighting the TV after a GPU reset")
configure("")


def relight():
    return ccd.cmd_screen_relight(Args(), sleep=lambda _s: None)


set_tv("on")
check("a TV that is on is switched off and on again, and left on",
      (relight(), log(), open(STATE).read().strip()),
      (0, ["kscreen-doctor output.HDMI-A-1.disable",
           "kscreen-doctor output.HDMI-A-1.enable"], "on"))
for state in ("off", "gone"):
    configure("")
    set_tv(state)
    check(f"one that is {state} is left exactly as it is", (relight(), log()), (0, []))

configure("")
set_tv("on")
real_switch = ccd.switch_output
tries = []


def flaky(connector, enable):
    tries.append(enable)
    return not enable or tries.count(True) >= 2


ccd.switch_output = flaky
check("switching it back on is tried again if KWin is still busy",
      (relight(), tries), (0, [False, True, True]))
ccd.switch_output = lambda connector, enable: not enable
rc = relight()
ccd.switch_output = real_switch
check("and a TV that would not come back on is a failure, not a silent off", rc, 1)

print()
print("the Steam button's watcher")
wloader = importlib.machinery.SourceFileLoader("ccw", os.path.join(BIN, "cachy-console-watch"))
wspec = importlib.util.spec_from_loader("ccw", wloader)
ccw = importlib.util.module_from_spec(wspec)
wloader.exec_module(ccw)
notes = []
ccw.notify = lambda summary, body: notes.append(summary)
# Never the real Steam client from a test.
steam_asked = []
ccw.leave_big_picture = lambda: steam_asked.append("close")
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
    screen-sleep) echo "screen-sleep" >> "$CACHY_TEST_LOG" ;;
esac
""")
configure("")
set_tv("off")
session = ccw.Session("cachy-console", helper, "HDMI-A-1")
check("a TV switched off is woken when the Steam button is pressed",
      (session.connected(), log()), (True, ["screen-wake HDMI-A-1"]))
check("with a notification, since a TV takes a while to come up",
      notes, ["Turning on the TV"])
check("and the desktop's Big Picture is left first, not kept on the desk while it wakes",
      steam_asked, ["close"])

set_tv("gone")
session = ccw.Session("cachy-console", helper, "HDMI-A-1")
first = session.connected()
check("one that cannot be woken keeps the reason, for the notification",
      session.wake_error, "The PC cannot see HDMI-A-1 while it is in standby.")
check("and Big Picture is not opened again on the desk (it looped every minute)",
      steam_asked[-1:], ["close"])
check("and what the failed wake did (a plug switched on) is put back at once",
      log().count("screen-sleep"), 1)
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

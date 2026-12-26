#!/usr/bin/env python3
"""Player one: cachy-console-pads against a stand-in Steam client.

The real helper speaks to the Steam client's DevTools port. Here that port is
a small fake that holds a controller list and a PlayStation setting, and
answers the handful of expressions the helper evaluates, so the reorder and
the save-and-restore of the setting can be driven without a Steam client.
"""

import base64
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "..", "bin", "cachy-console-pads")

loader = importlib.machinery.SourceFileLoader("pads", TARGET)
spec = importlib.util.spec_from_loader("pads", loader)
pads = importlib.util.module_from_spec(spec)
loader.exec_module(pads)

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


STEAM_CONTROLLER = {"index": 1, "type": 10, "name": "Steam Controller"}
DUALSENSE = {"index": 5, "type": 45, "name": "DualSense Wireless Controller"}
XBOX = {"index": 6, "type": 32, "name": "Xbox Wireless Controller"}


def pad(base, slot):
    return dict(base, slot=slot)


def decode_varint(data, pos):
    n = shift = 0
    while True:
        b = data[pos]
        pos += 1
        n |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return n, pos


class FakeSteam:
    """Enough of the client's SharedJSContext for the helper."""

    def __init__(self, controllers, ps_support=1):
        self.controllers = controllers
        self.ps_support = ps_support
        self.swaps = []
        self.conns = set()
        self.lock = threading.Lock()
        fake = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                fake.serve(self.request)

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        # Like the client exiting: every open connection goes with it.
        for conn in list(self.conns):
            try:
                conn.shutdown(socket.SHUT_RDWR)
                conn.close()
            except OSError:
                pass

    def evaluate(self, expr):
        with self.lock:
            if expr.startswith("typeof SteamClient"):
                return True
            if "m_controllerList" in expr:
                return [dict(c) for c in self.controllers]
            if "controller_ps_support" in expr:
                return self.ps_support
            m = re.match(r"SteamClient\.Settings\.SetSetting\('([^']*)'\)", expr)
            if m:
                data = base64.b64decode(m.group(1))
                tag, pos = decode_varint(data, 0)
                value, _ = decode_varint(data, pos)
                if tag >> 3 == 14003 and not getattr(self, "refuse", False):
                    self.ps_support = value
                return None
            m = re.match(r"SteamClient\.Input\.SwapControllerOrder\((-?\d+),(-?\d+)\)", expr)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                self.swaps.append((a, b))
                for c in self.controllers:
                    if c["slot"] == a:
                        c["slot"] = b
                    elif c["slot"] == b:
                        c["slot"] = a
                return None
            raise ValueError(f"unexpected expression: {expr[:60]}")

    def serve(self, conn):
        self.conns.add(conn)
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = conn.recv(4096)
            if not chunk:
                return
            head += chunk
        request = head.decode(errors="replace")
        path = request.split(" ", 2)[1]
        if path == "/json":
            body = json.dumps([{"title": "SharedJSContext", "type": "page",
                                "webSocketDebuggerUrl":
                                f"ws://127.0.0.1:{self.port}/devtools/page/X"}]).encode()
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                         + f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
            return
        key = re.search(r"Sec-WebSocket-Key: (\S+)", request).group(1)
        accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        conn.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                      f"Connection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        buf = head.split(b"\r\n\r\n", 1)[1]

        def read(n):
            nonlocal buf
            while len(buf) < n:
                chunk = conn.recv(65536)
                if not chunk:
                    raise ConnectionError
                buf += chunk
            out, buf = buf[:n], buf[n:]
            return out

        try:
            while True:
                b0, b1 = read(2)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack("!H", read(2))[0]
                elif n == 127:
                    n = struct.unpack("!Q", read(8))[0]
                mask = read(4)
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(read(n)))
                msg = json.loads(data)
                value = self.evaluate(msg["params"]["expression"])
                reply = json.dumps({"id": msg["id"], "result": {
                    "result": {"type": "object", "value": value}}}).encode()
                if len(reply) < 126:
                    hdr = struct.pack("!BB", 0x81, len(reply))
                else:
                    hdr = struct.pack("!BBH", 0x81, 126, len(reply))
                conn.sendall(hdr + reply)
        except (ConnectionError, OSError, ValueError):
            pass


class World:
    def __init__(self, controllers, ps_support=1):
        self.dir = tempfile.mkdtemp(prefix="cachy-pads-")
        self.steam = FakeSteam(controllers, ps_support)

    def env(self, **extra):
        env = dict(os.environ)
        # notify-send here writes to a file: a test never shows a notification
        # on the desktop of the person running it.
        fake = os.path.join(self.dir, "bin")
        os.makedirs(fake, exist_ok=True)
        with open(os.path.join(fake, "notify-send"), "w") as fh:
            fh.write(f"#!/bin/sh\necho \"$@\" >> {self.dir}/notified\n")
        os.chmod(os.path.join(fake, "notify-send"), 0o755)
        env["PATH"] = fake + os.pathsep + env.get("PATH", "")
        env["CACHY_CONSOLE_CDP_PORT"] = str(self.steam.port)
        env["XDG_STATE_HOME"] = self.dir
        env["CACHY_CONSOLE_PADS_RECONNECT"] = "1"
        env["CACHY_CONSOLE_GAMESCOPE_COMM"] = "cachy-test-no-such-comm"
        env.update(extra)
        return env

    def notified(self):
        path = os.path.join(self.dir, "notified")
        return open(path).read() if os.path.exists(path) else ""

    @property
    def saved_path(self):
        return os.path.join(self.dir, "cachy-console", "ps-support-saved")

    def saved(self):
        try:
            with open(self.saved_path) as fh:
                return fh.read().strip()
        except OSError:
            return None

    def watch(self, primary="steam", only=False, **extra):
        cmd = [TARGET, "watch", "--primary", primary,
               "--wait", "5", "--interval", "0.1"]
        if only:
            cmd.append("--only")
        return subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                env=self.env(**extra))

    def settle(self, until, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if until():
                return True
            time.sleep(0.05)
        return False

    def clean(self):
        try:
            self.steam.stop()
        except OSError:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)


def finish(proc):
    proc.terminate()
    try:
        return proc.communicate(timeout=5)[0]
    except subprocess.TimeoutExpired:
        proc.kill()
        return proc.communicate()[0]


print("Who counts as what")
check("the Steam Controller is Steam hardware",
      pads.is_kind(pad(STEAM_CONTROLLER, 0), "steam"), True)
check("a DualSense is a PlayStation controller",
      pads.is_kind(pad(DUALSENSE, 0), "playstation"), True)
check("and not an Xbox one", pads.is_kind(pad(DUALSENSE, 0), "xbox"), False)
check("an XInput-mode DualSense is still found by its name",
      pads.is_kind({"type": 30, "name": "DualSense (XInput)", "slot": 0}, "playstation"), True)
check("unknown settings are refused rather than guessed",
      (pads.normalize("DualSense"), pads.normalize(" Steam ")), ("", "steam"))

print()
print("Which swap puts the chosen one first")
check("DualSense in player one and the Steam Controller second: swap them",
      pads.swap_needed([pad(DUALSENSE, 0), pad(STEAM_CONTROLLER, 1)], "steam"), (1, 0))
check("already first: nothing to do",
      pads.swap_needed([pad(STEAM_CONTROLLER, 0), pad(DUALSENSE, 1)], "steam"), None)
check("a controller outside Steam Input has no slot to move",
      pads.swap_needed([pad(DUALSENSE, 0), pad(STEAM_CONTROLLER, -1)], "steam"), None)
check("none of the chosen kind connected: nothing to do",
      pads.swap_needed([pad(DUALSENSE, 0), pad(XBOX, 1)], "steam"), None)
check("the other way round works too",
      pads.swap_needed([pad(STEAM_CONTROLLER, 0), pad(DUALSENSE, 1)], "playstation"), (1, 0))
check("the setting message is field 14003 as a varint",
      base64.b64decode(pads.ps_support_message(2)), bytes([0x98, 0xEB, 0x06, 0x02]))

print()
print("The watch, against a stand-in Steam")
w = World([pad(DUALSENSE, 0), pad(STEAM_CONTROLLER, 1)])
proc = w.watch()
moved = w.settle(lambda: w.steam.swaps)
check("the DualSense was player one; the Steam Controller is moved there",
      w.steam.swaps[:1], [(1, 0)])
check("PlayStation controllers are put through Steam Input for the session",
      w.steam.ps_support, 2)
check("and the setting the user had is written down", w.saved(), "1")
# The user moves them back by hand in the Quick Access menu.
w.steam.evaluate("SteamClient.Input.SwapControllerOrder(0,1)")
time.sleep(0.6)
check("a reorder made by hand afterwards is left alone", len(w.steam.swaps), 2)
# A third controller turning up is a new arrangement, decided again.
with w.steam.lock:
    w.steam.controllers.append(pad(XBOX, 2))
w.settle(lambda: len(w.steam.swaps) > 2)
check("but a controller connecting is, and the Steam Controller is first again",
      [c["slot"] for c in w.steam.controllers if c["index"] == 1], [0])
out = finish(proc)
check("what it did is said", "to player one" in out, True)
w.clean()

w = World([pad(DUALSENSE, 0), pad(STEAM_CONTROLLER, 1)])
proc = w.watch()
w.settle(lambda: w.steam.swaps)
w.steam.stop()
try:
    code = proc.wait(timeout=10)
except subprocess.TimeoutExpired:
    proc.kill()
    code = None
check("when Steam goes away, the watch ends by itself", code, 0)
w.clean()

w = World([pad(STEAM_CONTROLLER, 0), pad(DUALSENSE, 1)], ps_support=2)
proc = w.watch()
time.sleep(0.8)
finish(proc)
check("already in order: nothing is swapped", w.steam.swaps, [])
check("with PlayStation Steam Input already always on, nothing is written down",
      w.saved(), None)
w.clean()

w = World([pad(DUALSENSE, 0), pad(STEAM_CONTROLLER, 1)], ps_support=2)
os.makedirs(os.path.dirname(w.saved_path))
with open(w.saved_path, "w") as fh:
    fh.write("0\n")
proc = w.watch()
w.settle(lambda: w.steam.swaps)
finish(proc)
check("a value left by an earlier session is kept, not replaced by ours",
      w.saved(), "0")
w.clean()

w = World([pad(DUALSENSE, 0), pad(STEAM_CONTROLLER, 1)])
res = subprocess.run([TARGET, "watch", "--primary", "off"], capture_output=True,
                     text=True, timeout=10, env=w.env())
check("off does nothing at all", (res.returncode, w.steam.swaps, w.steam.ps_support),
      (0, [], 1))
res = subprocess.run([TARGET, "watch", "--primary", "dualsense"], capture_output=True,
                     text=True, timeout=10, env=w.env())
check("an unknown choice is refused, with the ones there are",
      (res.returncode, "playstation" in res.stdout), (2, True))
w.clean()

print()
print("Putting the setting back")
w = World([pad(STEAM_CONTROLLER, 0)], ps_support=2)
os.makedirs(os.path.dirname(w.saved_path))
with open(w.saved_path, "w") as fh:
    fh.write("1\n")
res = subprocess.run([TARGET, "restore", "--wait", "10"], capture_output=True,
                     text=True, timeout=30, env=w.env())
check("the desktop client gets the user's setting back", w.steam.ps_support, 1)
check("and the note is cleared once it has taken", w.saved(), None)
w.clean()

w = World([pad(STEAM_CONTROLLER, 0)], ps_support=2)
os.makedirs(os.path.dirname(w.saved_path))
with open(w.saved_path, "w") as fh:
    fh.write("1\n")
w.steam.refuse = True
res = subprocess.run([TARGET, "restore", "--wait", "4"], capture_output=True,
                     text=True, timeout=30, env=w.env())
check("a desktop client that won't keep it: then, and only then, a notification",
      (res.returncode, "not put back" in w.notified(), w.saved()), (1, True, "1"))
w.clean()

w = World([pad(STEAM_CONTROLLER, 0)], ps_support=2)
os.makedirs(os.path.dirname(w.saved_path))
with open(w.saved_path, "w") as fh:
    fh.write("1\n")
res = subprocess.run([TARGET, "restore", "--wait", "3"], capture_output=True, text=True,
                     timeout=30, env=w.env(CACHY_CONSOLE_CDP_PORT="1"))
check("no desktop Steam answering: it waits for the next login, without a notification",
      (res.returncode, w.notified(), w.saved()), (1, "", "1"))
w.clean()

w = World([pad(STEAM_CONTROLLER, 0)], ps_support=2)
res = subprocess.run([TARGET, "restore", "--wait", "3"], capture_output=True,
                     text=True, timeout=30, env=w.env())
check("with nothing written down, nothing is changed",
      (res.returncode, w.steam.ps_support), (0, 2))
w.clean()

# A console session still up: its client is the one answering, and the
# setting it needs must not be taken away from under it.
w = World([pad(STEAM_CONTROLLER, 0)], ps_support=2)
os.makedirs(os.path.dirname(w.saved_path))
with open(w.saved_path, "w") as fh:
    fh.write("1\n")
gs_bin = os.path.join(w.dir, "cachy-fake-gs")
shutil.copy("/bin/sleep", gs_bin)
fake_gs = subprocess.Popen([gs_bin, "30"])
res = subprocess.run([TARGET, "restore", "--wait", "3"], capture_output=True,
                     text=True, timeout=30,
                     env=w.env(CACHY_CONSOLE_GAMESCOPE_COMM="cachy-fake-gs"))
check("while console mode is running, the session's client is left alone",
      (w.steam.ps_support, w.saved()), (2, "1"))
check("and nobody is told something went wrong: that session puts it back itself",
      (res.returncode, w.notified()), (0, ""))
fake_gs.kill()
fake_gs.wait()
w.clean()

print()
print("Hiding every controller but player one")


def write_attr(path, name, value):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, name), "w") as fh:
        fh.write(value + "\n")


def fake_usb(root, devices):
    """A throwaway /sys/bus/usb/devices the helper's scanner will accept."""
    for spec in devices:
        dev = os.path.join(root, spec["name"])
        write_attr(dev, "idVendor", spec["vendor"])
        write_attr(dev, "idProduct", spec.get("product", "0000"))
        write_attr(dev, "bDeviceClass", spec.get("class", "00"))
        write_attr(dev, "authorized", spec.get("authorized", "1"))
        if "desc" in spec:
            with open(os.path.join(dev, "descriptors"), "wb") as fh:
                fh.write(spec["desc"])
        for iface in spec.get("ifaces", []):
            ipath = os.path.join(root, spec["name"] + ":" + iface["n"])
            write_attr(ipath, "bInterfaceClass", iface["class"])
            write_attr(ipath, "bInterfaceSubClass", iface.get("sub", "00"))
            write_attr(ipath, "bInterfaceProtocol", iface.get("proto", "00"))
            write_attr(ipath, "authorized", iface.get("authorized", "1"))
            if iface.get("js"):
                js = os.path.join(ipath, "input", "input1", "js0")
                os.makedirs(js, exist_ok=True)
    return root


usb = tempfile.mkdtemp()
pads.USB_DEVICES = usb
fake_usb(usb, [
    {"name": "5-2", "vendor": "054c", "product": "0ce6",
     "ifaces": [{"n": "1.0", "class": "03"}]},
    {"name": "5-3", "vendor": "28de", "product": "1142",
     "ifaces": [{"n": "1.0", "class": "03", "sub": "01", "proto": "01"}]},
    {"name": "3-2", "vendor": "045e", "product": "028e",
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d"}]},
    {"name": "5-1", "vendor": "31e3", "product": "1400",
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d"},
                {"n": "1.1", "class": "03", "sub": "01", "proto": "01"}]},
    {"name": "usb5", "vendor": "1d6b", "class": "09"},
])
found = {(c["kind"], tuple(c["targets"])) for c in pads.usb_controllers()}
check("a DualSense is a PlayStation pad to hide as a whole device",
      ("playstation", ("5-2",)) in found, True)
check("a Steam dongle is Steam, even though the kernel only sees a keyboard",
      ("steam", ("5-3",)) in found, True)
check("an Xbox pad is Xbox", ("xbox", ("3-2",)) in found, True)
check("a keyboard's gamepad is only its Xbox interface, so it still types",
      ("xbox", ("5-1:1.0",)) in found, True)
check("and a hub is never a controller",
      any("usb5" in c["targets"] or c["targets"] == ("usb5",) for c in pads.usb_controllers()),
      False)

print()
print("guitars and drums are never another controller")
inst = tempfile.mkdtemp()
pads.USB_DEVICES = inst
fake_usb(inst, [
    {"name": "1-4", "vendor": "12ba", "product": "0100",
     "ifaces": [{"n": "1.0", "class": "03", "js": True}]},
    {"name": "1-5", "vendor": "0e6f", "product": "024a",
     "ifaces": [{"n": "1.0", "class": "03", "js": True}]},
    {"name": "1-6", "vendor": "0f0d", "product": "00c1",
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d"}]},
])
found = {tuple(c["targets"]) for c in pads.usb_controllers()}
check("a PS3 guitar and a Riffmaster are left alone, so player-one mode never "
      "switches a band's instruments off",
      (("1-4",) in found, ("1-5",) in found), (False, False))
check("while an ordinary third-party pad is still a controller", ("1-6",) in found, True)
pads.USB_DEVICES = usb


def xinput_desc(subtype, iface=(0xFF, 0x5D, 0x01)):
    """Raw sysfs descriptors: device, configuration, interface, then XInput's
    0x21 class descriptor with its subtype in the fifth byte."""
    device = bytes([18, 0x01]) + bytes(16)
    config = bytes([9, 0x02, 0, 0, 1, 1, 0, 0xA0, 0xFA])
    interface = bytes([9, 0x04, 0, 0, 2, *iface, 0])
    xusb = bytes([0x11, 0x21, 0x00, 0x01, subtype, 0x25, 0x81, 0x14,
                  3, 3, 3, 4, 0x13, 2, 8, 3, 3])
    endpoint = bytes([7, 0x05, 0x81, 3, 0x20, 0, 4])
    return device + config + interface + xusb + endpoint


xi = tempfile.mkdtemp()
pads.USB_DEVICES = xi
fake_usb(xi, [
    # A CRKD guitar on its PC setting: Microsoft's own pad id.
    {"name": "1-4", "vendor": "045e", "product": "028e", "desc": xinput_desc(0x07),
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d", "proto": "01"}]},
    {"name": "1-5", "vendor": "1430", "product": "4748", "desc": xinput_desc(0x08),
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d", "proto": "01"}]},
    {"name": "1-6", "vendor": "045e", "product": "028e", "desc": xinput_desc(0x01),
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d", "proto": "01"}]},
    # A guitar-looking byte on some other vendor interface proves nothing.
    {"name": "1-7", "vendor": "0f0d", "product": "00c1",
     "desc": xinput_desc(0x07, iface=(0xFF, 0x47, 0xD0)),
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "47"}]},
])
found = {tuple(c["targets"]) for c in pads.usb_controllers()}
check("an Xbox 360 guitar and drum kit are told from pads by their XInput "
      "subtype and never switched off, even with a pad's id",
      (("1-4",) in found, ("1-5",) in found), (False, False))
check("while an Xbox 360 pad with the same id is still a controller",
      ("1-6",) in found, True)
check("and so is anything whose subtype is not on an XInput interface",
      ("1-7",) in found, True)
check("a device with no descriptors to read has no subtype",
      pads.xinput_subtype(os.path.join(xi, "nothing")), None)
os.makedirs(os.path.join(xi, "1-8"))
with open(os.path.join(xi, "1-8", "descriptors"), "wb") as fh:
    fh.write(xinput_desc(0x07)[:30] + bytes([0, 0x21]))
check("a cut-off or zero-length descriptor ends the walk rather than raising",
      pads.xinput_subtype(os.path.join(xi, "1-8")), None)
pads.USB_DEVICES = usb

ids = pads.hidraw_ids().split(",")
check("Proton gets every instrument, written the way it parses them",
      all(re.fullmatch(r"0x[0-9a-f]{4}/0x[0-9a-f]{4}", i) for i in ids)
      and len(ids) == len(pads.INSTRUMENTS), True)

# The udev rule and the list must agree, or Proton is told to open a node the
# user is not allowed to read.
rule_file = os.path.join(HERE, "..", "share", "root", "61-cachy-console-instruments.rules")
rules = []
with open(rule_file) as fh:
    for line in fh:
        if line.startswith("SUBSYSTEM"):
            v = re.search(r'idVendor\}=="([^"]+)"', line).group(1)
            p = re.search(r'idProduct\}=="([^"]+)"', line)
            rules.append((v.split("|"), p.group(1).split("|") if p else None))
uncovered = [f"{v}:{p}" for v, p, _ in pads.INSTRUMENTS
             if not any(v in vs and (ps is None or p in ps) for vs, ps in rules)]
check("the udev rule lets the user read every instrument in the list", uncovered, [])
print()

off, on = pads.plan("steam", True, set())
check("with a Steam Controller present, the DualSense and the Xbox pad go",
      set(off), {"5-2", "3-2", "5-1:1.0"})
check("and nothing is restored that we did not hide", on, [])
off, on = pads.plan("steam", True, {"5-2"})
check("one already off is not switched off again",
      "5-2" not in off and "3-2" in off, True)
shutil.rmtree(os.path.join(usb, "3-2:1.0"))
write_attr(os.path.join(usb, "3-2"), "authorized", "0")
off, on = pads.plan("steam", True, {"3-2"})
check("an Xbox pad switched off loses its interfaces but stays off",
      (off, on), (["5-1:1.0", "5-2"], []))
off, on = pads.plan("steam", False, {"5-2", "3-2"})
check("when player one is gone, what we hid comes back",
      (off, set(on)), ([], {"5-2", "3-2"}))
shutil.rmtree(usb)

usb = tempfile.mkdtemp()
fake_usb(usb, [
    {"name": "5-2", "vendor": "054c", "product": "0ce6",
     "ifaces": [{"n": "1.0", "class": "03"}]},
])
helper = os.path.join(usb, "helper")
log = os.path.join(usb, "calls")
with open(helper, "w") as fh:
    fh.write("#!/bin/bash\n"
             f"printf '%s\\n' \"$*\" >> {log!r}\n"
             "val=$1; shift\n"
             "for n; do printf '%s\\n' \"$val\" "
             "> \"$CACHY_CONSOLE_USB_DEVICES/$n/authorized\"; done\n")
os.chmod(helper, 0o755)
w = World([pad(DUALSENSE, 0), pad(STEAM_CONTROLLER, 1)])
proc = w.watch(only=True, CACHY_CONSOLE_USB_DEVICES=usb,
               CACHY_CONSOLE_USB_HELPER=helper, CACHY_CONSOLE_PKEXEC="")
w.settle(lambda: os.path.exists(log) and "0 5-2" in open(log).read())
check("the DualSense is switched off once the Steam Controller is player one",
      os.path.exists(log) and "0 5-2" in open(log).read(), True)
check("and stays off on the bus",
      open(os.path.join(usb, "5-2", "authorized")).read().strip(), "0")
finish(proc)
check("leaving the session switches it back on",
      open(os.path.join(usb, "5-2", "authorized")).read().strip(), "1")
w.clean()

# gamescope gone without anyone stopping the watcher: the desktop client that
# comes back answers the same port, and the DualSense must not stay switched off.
open(log, "w").close()
w = World([pad(DUALSENSE, 0), pad(STEAM_CONTROLLER, 1)])
gs_bin = os.path.join(w.dir, "cachy-fake-gs")
shutil.copy("/bin/sleep", gs_bin)
fake_gs = subprocess.Popen([gs_bin, "60"])
proc = w.watch(only=True, CACHY_CONSOLE_USB_DEVICES=usb,
               CACHY_CONSOLE_USB_HELPER=helper, CACHY_CONSOLE_PKEXEC="",
               CACHY_CONSOLE_GAMESCOPE_COMM="cachy-fake-gs")
w.settle(lambda: "0 5-2" in open(log).read())
check("during a session the DualSense is switched off",
      open(os.path.join(usb, "5-2", "authorized")).read().strip(), "0")
fake_gs.kill()
fake_gs.wait()
try:
    out = proc.communicate(timeout=10)[0]
    exited = True
except subprocess.TimeoutExpired:
    exited = False
    out = finish(proc)
check("when console mode ends, the watcher stops on its own", exited, True)
check("and the DualSense is switched back on",
      open(os.path.join(usb, "5-2", "authorized")).read().strip(), "1")
check("saying why", "console mode has ended" in out, True)
w.clean()
shutil.rmtree(usb)

print()
print("party check: what a room full of players has plugged in")
party = tempfile.mkdtemp()
devnodes = tempfile.mkdtemp()
pads.USB_DEVICES = party
pads.DEV_DIR = devnodes
pads.INPUT_CLASS = os.path.join(party, "no-input-class")
fake_usb(party, [
    {"name": "1-1", "vendor": "12ba", "product": "0100",
     "ifaces": [{"n": "1.0", "class": "03", "js": True}]},
    {"name": "1-2", "vendor": "045e", "product": "028e", "desc": xinput_desc(0x08),
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d", "proto": "01"}]},
    {"name": "1-3", "vendor": "054c", "product": "0ce6",
     "ifaces": [{"n": "1.0", "class": "03"}]},
    {"name": "1-4", "vendor": "045e", "product": "028e", "desc": xinput_desc(0x01),
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d", "proto": "01"}]},
    # A keyboard whose gamepad interface hide-controllers has switched off.
    {"name": "1-5", "vendor": "31e3", "product": "1400",
     "ifaces": [{"n": "1.0", "class": "ff", "sub": "5d", "authorized": "0"},
                {"n": "1.1", "class": "03", "sub": "01", "proto": "01"}]},
    {"name": "1-6", "vendor": "046d", "product": "c54d",
     "ifaces": [{"n": "1.0", "class": "03", "sub": "01", "proto": "02"}]},
])
for node, mode in (("hidraw5", 0o600), ("hidraw6", 0o000)):
    os.makedirs(os.path.join(party, "1-1:1.0", "0003:12BA:0100.0001", "hidraw", node))
    path = os.path.join(devnodes, node)
    open(path, "w").close()
    os.chmod(path, mode)
# The scanner reaches interfaces through the device's own folder, as in sysfs.
os.symlink(os.path.join(party, "1-1:1.0"), os.path.join(party, "1-1", "1-1:1.0"))
real_drops = pads.recent_drops
pads.recent_drops = lambda hours=3: []
scan = pads.party_scan()
pads.recent_drops = real_drops
byname = {d["bus"]: d for d in scan["devices"]}
check("a PS3 guitar is an instrument the game reads raw, taking no Xbox slot",
      (byname["1-1"]["role"], byname["1-1"]["protocol"], byname["1-1"]["slot"]),
      ("instrument", "hid", False))
if os.geteuid() != 0:
    check("and each of its hidraw nodes says whether this user may open it",
          byname["1-1"]["hidraw"], [("hidraw5", True), ("hidraw6", False)])
check("Xbox 360 drums on a pad's id are a drum kit that does take a slot",
      (byname["1-2"]["role"], byname["1-2"]["what"], byname["1-2"]["slot"]),
      ("instrument", "drum kit", True))
check("a DualSense and an Xbox pad are pads with a slot each",
      [(byname[b]["kind"], byname[b]["slot"]) for b in ("1-3", "1-4")],
      [("playstation", True), ("xbox", True)])
check("a keyboard whose gamepad side is switched off, and a mouse receiver, "
      "are not players", ("1-5" in byname, "1-6" in byname), (False, False))
check("the slots used are counted: drums, DualSense, Xbox pad",
      (scan["xinput_slots"], scan["xinput_max"]), (3, 4))

log = """Dec 11 01:03:19 host kernel: usb 1-4: New USB device found, idVendor=045e, idProduct=028e
Dec 11 01:03:19 host kernel: usb 1-4: Product: CRKD Guitar
Dec 11 01:20:01 host kernel: usb 1-4: USB disconnect, device number 7
Dec 11 01:21:00 host kernel: usb 1-4: New USB device found, idVendor=045e, idProduct=028e
Dec 11 01:21:00 host kernel: usb 1-4: Product: CRKD Guitar
Dec 11 01:30:00 host kernel: usb 1-4: USB disconnect, device number 8
Dec 11 01:31:00 host kernel: usb 3-2: New USB device found, idVendor=0781, idProduct=5581
Dec 11 01:31:00 host kernel: usb 3-2: USB disconnect, device number 9
Dec 11 01:32:00 host kernel: usb 3-3: New USB device found, idVendor=0781, idProduct=5581
Dec 11 01:32:00 host kernel: usb 3-3: Product: SanDisk Ultra
Dec 11 01:33:00 host kernel: usb 3-3: USB disconnect, device number 10
"""
drops = pads.parse_usb_drops(log)
check("a guitar that dropped out twice is counted twice",
      drops.get("1-4"), ("CRKD Guitar", 2))
check("a device that never said its name is not guessed at", "3-2" in drops, False)
check("and only game devices are reported, not a USB stick",
      [n for n, _ in drops.values() if pads.GAME_WORDS.search(n)], ["CRKD Guitar"])
pads.USB_DEVICES = usb

print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s): {', '.join(FAILURES)}")
    sys.exit(1)
print("all player-one tests passed")

#!/usr/bin/env python3
"""Drive cachy-console-watch's state machine with fakes. No X11, no gamescope.

usage: ./test-watch.py [path-to-cachy-console-watch]

Defaults to the copy in ../bin, so a bare run exercises the working tree rather
than whatever happens to be installed.
"""

import importlib.machinery
import importlib.util
import os
import re
import sys
import types

DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "bin", "cachy-console-watch")
TARGET = sys.argv[1] if len(sys.argv) > 1 else DEFAULT

loader = importlib.machinery.SourceFileLoader("pw", TARGET)
spec = importlib.util.spec_from_loader("pw", loader)
pw = importlib.util.module_from_spec(spec)
loader.exec_module(pw)

BPM = {"id": "1", "classes": {"steam", "steamwebhelper"},
       "name": "Steam Big Picture Mode"}
DESKTOP = {"id": "2", "classes": {"steam", "steamwebhelper"}, "name": "Steam"}
GAME = {"id": "3", "classes": {"steam_app_1623730"}, "name": "Pal"}
OTHER = {"id": "4", "classes": {"firefox"}, "name": "Web"}
NOPROPS = {"id": "5", "classes": set(), "name": ""}
# gamescope's own window on the host: the title says Big Picture but the class
# is gamescope, so it must never be read as a request for another session.
GSWIN = {"id": "6", "classes": {"gamescope"}, "name": "Steam Big Picture Mode"}


class FakeXprop:
    """Each script entry is the set of windows mapped at that poll."""

    def __init__(self, script):
        self.script = [s if isinstance(s, list) else [s] for s in script]
        self.i = 0

    def _current(self):
        return self.script[self.i] if self.i < len(self.script) else []

    def client_list(self):
        return [w["id"] for w in self._current()]

    def active_window(self):
        wins = self._current()
        return wins[0]["id"] if wins else None

    def window(self, wid):
        for w in self._current():
            if w["id"] == wid:
                return w
        return None


class FakeSession:
    """Records what the loop asked for, and fakes gamescope's lifetime.

    `up_after` is how many polls gamescope takes to appear once started;
    `lifetime` is how many polls it then stays up. None means "never dies".
    """

    def __init__(self, connected=True, start_ok=True, up_after=1,
                 lifetime=None):
        self.actions = []
        self.started_on = []
        self.display = "HDMI-1"
        self._connected = connected
        self._start_ok = start_ok
        self._up_after = up_after
        self._lifetime = lifetime
        self._started_at = None
        self._alive = False
        self.clock = 0
        self.log_path = "/tmp/fake.log"

    def connected(self):
        return self._connected

    def refresh_target(self):
        return self.display

    def running(self):
        if self._started_at is None:
            return self._alive
        elapsed = self.clock - self._started_at
        if elapsed < self._up_after:
            return False
        if self._lifetime is not None and elapsed >= self._up_after + self._lifetime:
            return False
        return True

    def start(self):
        self.actions.append("start")
        self.started_on.append(self.display)
        if self._start_ok:
            self._started_at = self.clock
        return self._start_ok

    def restore_audio(self):
        self.actions.append("restore-audio")

    def ask_close_games(self, games, family="steam"):
        self.actions.append("ask-close")
        self.asked = games
        self.asked_family = family
        return True

    def relaunch_desktop_steam(self):
        self.actions.append("relaunch-steam")
        self._started_at = None
        self._alive = False


def run(script, **kw):
    """What the loop did, which is what almost every test here is about."""
    return run_session(script, **kw).actions


class FakeGuide:
    """Fires a double-press on the listed clock ticks."""

    def __init__(self, ticks=()):
        self.ticks = set(ticks)

    def double_pressed(self, now):
        return now in self.ticks

    def close(self):
        pass


def run_session(script, connected=True, engage_polls=2, start_ok=True, up_after=1,
                lifetime=None, max_starts=3, start_window=300.0, polls=None,
                display="HDMI-1", guide=None):
    """The session itself, for the few tests that also care what was said."""
    xprop = FakeXprop(script)
    session = FakeSession(connected, start_ok, up_after, lifetime)
    session.display = display
    args = types.SimpleNamespace(
        interval=0, engage_polls=engage_polls,
        start_timeout=10, max_starts=max_starts,
        start_window=start_window)
    stopping = {"now": False}
    limit = polls if polls is not None else len(script)
    ticks = {"n": 0}

    def now():
        return float(ticks["n"])

    def sleep(_secs):
        ticks["n"] += 1
        session.clock = ticks["n"]
        xprop.i = min(ticks["n"], len(script) - 1) if script else 0
        if ticks["n"] >= limit:
            stopping["now"] = True

    said = []
    pw.run_loop(xprop, session, re.compile("big.?picture", re.I), args,
                stopping, sleep, now,
                announce=lambda summary, body: said.append((summary, body)),
                guide=guide)
    session.announced = said
    return session


FAILURES = 0


def check(name, got, want):
    global FAILURES
    ok = got == want
    if not ok:
        FAILURES += 1
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"          got  {got}\n          want {want}")


print("starting a session:")

check("desktop only never starts anything",
      run([DESKTOP] * 8), [])

print()
print("Steam button without Big Picture:")
check("two presses start a session even when Steam is not focused",
      run([DESKTOP] * 8, guide=FakeGuide({2})), ["start"])
check("a desktop game is never closed unasked: the press asks instead",
      run([GAME] * 8, guide=FakeGuide({2})), ["ask-close"])
s = run_session([[GAME, DESKTOP]] * 8, guide=FakeGuide({2}))
check("and it is told which game, by appid and title",
      s.asked, [("1623730", "Pal")])
check("with the console display off it only says so, never asks",
      run_session([GAME] * 8, guide=FakeGuide({2}), connected=False).announced[:1],
      [("Close your game first",
        "Pal is running. Close it, then press the Steam button twice to "
        "open console mode.")])

class FamilyGuide(FakeGuide):
    def __init__(self, ticks, family):
        super().__init__(ticks)
        self.last_family = family


s = run_session([GAME] * 8, guide=FamilyGuide({2}, "playstation"))
check("the prompt shows the buttons of the pad that was pressed",
      s.asked_family, "playstation")
s = run_session([GAME] * 8, guide=FamilyGuide({2}, "xbox"), connected=False)
check("and the fallback names its guide button",
      s.announced[0][1].endswith("press the Xbox button twice to open console mode."),
      True)
check("the primary controller from Cachy Console wins over the device",
      pw.pad_family("xbox", {"PRIMARY_CONTROLLER": "steam"}), "steam")
check("PRIMARY_CONTROLLER=off falls back to the device",
      pw.pad_family("switch", {"PRIMARY_CONTROLLER": "off"}), "switch")
check("and with neither, Steam's own",
      pw.pad_family(None, {}), "steam")
check("no presses, no question",
      run([GAME] * 8), [])

print()
print("double-press timing:")
d = pw.DoublePress(window=0.55, debounce=0.04)
check("one press is not enough", d.feed(1.0), False)
check("a second press inside the window is", d.feed(1.4), True)
check("and the pair is consumed", d.feed(1.41), False)
d = pw.DoublePress(window=0.55, debounce=0.04)
d.feed(1.0)
check("the same press seen twice is ignored", d.feed(1.02), False)
d = pw.DoublePress(window=0.55, debounce=0.04)
d.feed(1.0)
check("a late second press is not a double", d.feed(1.7), False)

check("a game launched from the desktop never starts anything",
      run([GAME] * 8), [])

check("one Big Picture poll is not enough (debounce)",
      run([BPM, DESKTOP, DESKTOP, DESKTOP, DESKTOP]), [])

check("two Big Picture polls start a gamescope session",
      run([BPM] * 6, lifetime=None), ["start"])

check("chosen display switched off: stays on the desktop, never starts",
      run([BPM] * 10, connected=False), [])

check("no display saved: never starts, will not pick another screen",
      run([BPM] * 10, display=""), [])

check("window with no properties never starts anything",
      run([NOPROPS] * 8), [])

check("Big Picture behind an unrelated focused window still starts",
      run([[NOPROPS, BPM]] * 6), ["start"])

print()
print("gamescope's own window:")

# The regression this guards: gamescope's host window is titled "Steam Big
# Picture Mode". Reading that as Big Picture would start a session on top of
# the session that owns the window.
check("gamescope's own window is not mistaken for Big Picture",
      run([GSWIN] * 10), [])

print()
print("leaving and re-entering:")

# gamescope comes up after 1 poll and lives for 3, so the loop should notice it
# died and put the desktop client back. Leftover Big Picture after that is
# Steam restoring itself — not a new Steam-button press.
check("session ending relaunches the desktop Steam client",
      run([BPM] * 20, up_after=1, lifetime=3, polls=20),
      ["start", "restore-audio", "relaunch-steam"])

check("leftover Big Picture after exit does not start another session",
      run([BPM] * 24, up_after=1, lifetime=3, polls=24),
      ["start", "restore-audio", "relaunch-steam"])

# Real second press: Big Picture has to go away (desktop) and come back.
def bpm_roundtrip(sessions):
    seq = []
    for _ in range(sessions):
        seq += [BPM] * 8 + [DESKTOP] * 4
    return seq

check("a second Big Picture press after it has closed starts a second session",
      run(bpm_roundtrip(2), up_after=1, lifetime=3, polls=24),
      ["start", "restore-audio", "relaunch-steam",
       "start", "restore-audio", "relaunch-steam"])

check("--no-steam-relaunch equivalent: session end without relaunch is still IDLE",
      run([BPM] * 12, up_after=1, lifetime=3)[:1], ["start"])

print()
print("failure handling:")

# A start that fails must leave the loop in IDLE so it can try again, rather
# than waiting forever for a gamescope that was never launched.
retried = run([BPM] * 12, start_ok=False, engage_polls=2, max_starts=99)
check("a failed start is retried, never wedges",
      (set(retried), len(retried) >= 4), ({"start"}, True))

# gamescope never appearing must time out rather than hanging forever. With a
# 10-poll timeout over 30 polls there is room for several attempts.
timed_out = run([BPM] * 30, up_after=999, lifetime=None, polls=30,
                max_starts=99)
check("gamescope never appearing times out and retries",
      (set(timed_out), len(timed_out) >= 2), ({"start"}, True))

# A session that never comes up says why, in the launcher's own words, on the
# desk: three silent 90-second waits on a screen the launcher could not see
# looked exactly like the Steam button doing nothing.
FakeSession.last_error = lambda self: "saved display HDMI-1 is off or unplugged; not using another screen (connected: none)"
silent = run_session([BPM] * 30, up_after=999, lifetime=None, polls=30, max_starts=99)
check("a start that never comes up is announced with the launcher's reason",
      ("Console mode did not start",
       "saved display HDMI-1 is off or unplugged; not using another screen (connected: none)")
      in silent.announced, True)
throttled = run_session([BPM] * 60, up_after=999, lifetime=None, polls=60, max_starts=2)
said = " ".join(body for _, body in throttled.announced)
check("and when it stops retrying it says what the last one said, not to change a Steam setting first",
      ("connected: none" in said, "not starting another for now" in said), (True, True))
del FakeSession.last_error

print()
print("loop protection:")

# Steam set to open in Big Picture would otherwise restart forever. After a
# session, leftover Big Picture is ignored, so persistent BPM is no longer a
# restart loop — throttle still applies when BPM closes and reopens.
check("repeated sessions are throttled by --max-starts",
      run(bpm_roundtrip(5), up_after=1, lifetime=1, max_starts=2, polls=60),
      ["start", "restore-audio", "relaunch-steam",
       "start", "restore-audio", "relaunch-steam"])

check("a wide --start-window still allows the configured number of starts",
      run(bpm_roundtrip(5), up_after=1, lifetime=1, max_starts=3, polls=60),
      ["start", "restore-audio", "relaunch-steam"] * 3)

print()
print("zombie detection:")

# The regression: an exited gamescope stays
# in /proc as our unreaped child, still reporting its name. Counting it kept the
# watcher in GAME forever and the desktop Steam client was never restored.
import subprocess as _sp
import time as _time

_zombie = _sp.Popen(["true"])
for _ in range(50):
    _time.sleep(0.02)
    if pw.proc_state(_zombie.pid) == "Z":
        break
check("an unreaped exited process is seen as a zombie",
      pw.proc_state(_zombie.pid), "Z")
check("gamescope_pids never includes a zombie",
      _zombie.pid in pw.gamescope_pids(), False)
_zombie.wait()
check("a reaped process has no state at all",
      pw.proc_state(_zombie.pid) in (None, "Z"), True)

check("a live process reports a non-zombie state",
      pw.proc_state(os.getpid()) not in (None, "Z"), True)

print()
print("handing the desktop client back to the wrapper:")


class FakePopen:
    """Records a launch instead of performing one."""

    calls = []

    def __init__(self, argv, **kwargs):
        FakePopen.calls.append((argv, kwargs))


def relaunch(**kwargs):
    FakePopen.calls.clear()
    real, pw.subprocess.Popen = pw.subprocess.Popen, FakePopen
    try:
        pw.Session("/opt/bin/cachy-console", "/opt/bin/cachy-console-display",
                   "HDMI-1", **kwargs).relaunch_desktop_steam()
    finally:
        pw.subprocess.Popen = real
    return list(FakePopen.calls)


# The watcher used to start Steam itself, with an extest preload nobody asked
# for and no idea what console mode had exported into Steam's environment. That
# knowledge lives in the wrapper, which also has to do this from its own exit
# path, so there is one implementation and the watcher calls it.
launched = relaunch()
check("the client is put back by the wrapper, not started here",
      [argv for argv, _ in launched],
      [["/opt/bin/cachy-console", "restart-steam"]])
check("and detached, so restarting this service cannot take it down again",
      launched[0][1].get("start_new_session"), True)
check("a dry run only says what it would do",
      relaunch(dry_run=True), [])
check("--no-steam-relaunch leaves Steam alone",
      relaunch(relaunch_steam=False), [])

print()
print("saying on screen what the journal already knew")
# The reason for all of this: with the projector off, the button leaves Big
# Picture on a desktop monitor, which is indistinguishable from console mode
# having opened on the wrong screen. A stand-down nobody can see is how that
# gets reported as a display bug three times over.
off = run_session([BPM] * 4, connected=False, display="HDMI-A-1")
check("a screen that is off is announced, not just logged",
      [s for s, _ in off.announced], ["Console mode is waiting for HDMI-A-1"])
check("and the notification names the screen and what to do about it",
      [("HDMI-A-1" in b, "Turn it on" in b) for _, b in off.announced],
      [(True, True)])
check("nothing was started on another screen",
      off.actions, [])

quiet = run_session([BPM] * 3)
check("a start that works says nothing on screen",
      quiet.announced, [])

# One per stand-down, not one per poll: stand_down already dedupes by reason,
# and the notification follows it rather than the loop.
insistent = run_session([BPM] * 12, connected=False)
check("a long wait still only notifies once",
      len(insistent.announced), 1)

nothing_saved = run_session([BPM] * 3, display="")
check("no saved screen is announced too, since nothing will ever start",
      [s for s, _ in nothing_saved.announced],
      ["Console mode has no screen saved"])

broken = run_session([BPM] * 3, start_ok=False)
check("a session that refuses to start says so on screen",
      [s for s, _ in broken.announced], ["Console mode could not start"])
check("and points at the log that has the reason",
      ["/tmp/fake.log" in b for _, b in broken.announced], [True])

print()
print("polling fast for the button without paying for it")


def idle_scans(polls, interval=0.2):
    """/proc scans made over `polls` idle polls on a clock that keeps real time."""
    session = FakeSession()
    scans = {"n": 0}
    real_running = session.running

    def counted():
        scans["n"] += 1
        return real_running()

    session.running = counted
    clock = {"t": 0.0, "polls": 0}
    stopping = {"now": False}

    def sleep(secs):
        clock["t"] += secs
        clock["polls"] += 1
        if clock["polls"] >= polls:
            stopping["now"] = True

    args = types.SimpleNamespace(interval=interval, engage_polls=2,
                                 start_timeout=10, max_starts=3,
                                 start_window=300.0)
    pw.run_loop(FakeXprop([OTHER]), session, re.compile("big.?picture", re.I),
                args, stopping, sleep, lambda: clock["t"],
                announce=lambda *_: None)
    return scans["n"]


# Five polls a second is what makes the Steam button feel immediate. The scan for
# a gamescope nobody told us about does not need to keep that pace.
check("ten seconds idle at 0.2s is fifty polls but only ten /proc scans",
      idle_scans(50), 10)


def hand_started(ends_at_poll, polls, interval=0.2):
    """A gamescope already running when the watcher looks, ending on its own."""
    session = FakeSession()
    session._alive = True
    clock = {"t": 0.0, "polls": 0}
    stopping = {"now": False}

    def sleep(secs):
        clock["t"] += secs
        clock["polls"] += 1
        if clock["polls"] == ends_at_poll:
            session._alive = False
        if clock["polls"] >= polls:
            stopping["now"] = True

    args = types.SimpleNamespace(interval=interval, engage_polls=2,
                                 start_timeout=10, max_starts=3,
                                 start_window=300.0)
    pw.run_loop(FakeXprop([OTHER]), session, re.compile("big.?picture", re.I),
                args, stopping, sleep, lambda: clock["t"],
                announce=lambda *_: None)
    return session.actions


check("a session started by hand is still tracked, and the desktop client "
      "comes back when it ends",
      hand_started(ends_at_poll=3, polls=8), ["restore-audio", "relaunch-steam"])

print()
print("guide buttons on every pad, not only Valve")

import struct as _struct
import tempfile as _tempfile

check("BTN_MODE is the bit the kernel names for a guide / PS / Home button",
      pw.BTN_MODE, 0x13C)
# 0x13C = 316, word 4 bit 60. Highest word first, so the first hex long.
btn_mode_cap = f"{1 << 60:x} 0 0 0 0"
check("a capabilities/key bitmap with only BTN_MODE is recognised",
      pw.keycap_has_bit(btn_mode_cap, pw.BTN_MODE), True)
check("and a keyboard bitmap without that bit is not",
      pw.keycap_has_bit("20000 0 0 0 0", pw.BTN_MODE), False)
check("vendor ids match with or without the leading zero sysfs prints",
      (pw.norm_vendor("054c"), pw.norm_vendor("045e"), pw.norm_vendor("28de")),
      ("54c", "45e", "28de"))


def fake_pad(root, name, vendor, cap=None, hid=False, events=b""):
    sysdir = os.path.join(root, "sys-hidraw" if hid else "sys-input")
    devdir = os.path.join(root, "hidraw" if hid else "input")
    node = os.path.join(sysdir, name, "device")
    os.makedirs(os.path.join(node, "id"), exist_ok=True)
    os.makedirs(devdir, exist_ok=True)
    with open(os.path.join(node, "id", "vendor"), "w") as fh:
        fh.write(vendor + "\n")
    if cap is not None:
        os.makedirs(os.path.join(node, "capabilities"), exist_ok=True)
        with open(os.path.join(node, "capabilities", "key"), "w") as fh:
            fh.write(cap + "\n")
    path = os.path.join(devdir, name)
    with open(path, "wb") as fh:
        fh.write(events)
    return path


def evdev_press():
    return _struct.pack(pw.EVENT_FORMAT, 0, 0, pw.EV_KEY, pw.BTN_MODE, 1)


with _tempfile.TemporaryDirectory() as tmp:
    fake_pad(tmp, "event0", "054c", cap=btn_mode_cap, events=evdev_press())
    fake_pad(tmp, "event1", "045e", cap=btn_mode_cap, events=evdev_press())
    fake_pad(tmp, "event2", "0001", cap="20000 0 0 0 0")
    fake_pad(tmp, "hidraw0", "28de", hid=True, events=b"\x00" * 16)
    fake_pad(tmp, "hidraw1", "054c", hid=True, events=b"\xff" * 16)
    guide = pw.GuideButtons(
        evdev_root=os.path.join(tmp, "input"),
        hidraw_root=os.path.join(tmp, "hidraw"),
        sys_input=os.path.join(tmp, "sys-input"),
        sys_hidraw=os.path.join(tmp, "sys-hidraw"),
    )
    try:
        watched = {os.path.basename(p) for p in guide._fds}
        check("PlayStation and Xbox evdev nodes are watched",
              {"event0", "event1"} <= watched, True)
        check("a keyboard without BTN_MODE is left alone",
              "event2" in watched, False)
        check("Valve hidraw is still the grabbed-Steam-Controller path",
              "hidraw0" in watched, True)
        check("and a DualSense hidraw is not parsed as a Steam logo",
              "hidraw1" in watched, False)
        check("one PS-button press is not a double",
              guide.double_pressed(1.0), False)
        # The regular files were consumed on the first read. A second press
        # is fed the same way the real loop feeds a later evdev edge.
        check("two presses inside the window start console mode",
              guide._presses.feed(1.2), True)
    finally:
        guide.close()

print()
print("only the primary controller starts console mode:")
check("by default only the primary controller's kind counts",
      pw.trigger_families({"PRIMARY_CONTROLLER": "steam"}), {"steam"})
check("GUIDE_PRIMARY_ONLY=off lets any pad do it",
      pw.trigger_families({"PRIMARY_CONTROLLER": "steam",
                           "GUIDE_PRIMARY_ONLY": "off"}), None)
check("with no primary controller picked, any pad does",
      (pw.trigger_families({}), pw.trigger_families({"PRIMARY_CONTROLLER": "off"})),
      (None, None))
with _tempfile.TemporaryDirectory() as tmp:
    fake_pad(tmp, "event0", "045e", cap=btn_mode_cap,
             events=evdev_press() + evdev_press())
    guide = pw.GuideButtons(
        evdev_root=os.path.join(tmp, "input"),
        hidraw_root=os.path.join(tmp, "hidraw"),
        sys_input=os.path.join(tmp, "sys-input"),
        sys_hidraw=os.path.join(tmp, "sys-hidraw"),
        families={"steam"})
    try:
        guide.double_pressed(1.0)
        check("an Xbox pad at the desk does not count toward a double press",
              guide._presses.times, [])
    finally:
        guide.close()
with _tempfile.TemporaryDirectory() as tmp:
    fake_pad(tmp, "event0", "045e", cap=btn_mode_cap, events=evdev_press())
    guide = pw.GuideButtons(
        evdev_root=os.path.join(tmp, "input"),
        hidraw_root=os.path.join(tmp, "hidraw"),
        sys_input=os.path.join(tmp, "sys-input"),
        sys_hidraw=os.path.join(tmp, "sys-hidraw"),
        families={"xbox"})
    try:
        guide.double_pressed(1.0)
        check("while the primary kind still does",
              len(guide._presses.times), 1)
    finally:
        guide.close()

print()
print("console mode runs in a unit of its own:")
_rt = _tempfile.mkdtemp()
_saved = os.environ.get("XDG_RUNTIME_DIR")
os.environ["XDG_RUNTIME_DIR"] = _rt
check("without a reachable user manager it runs plainly, as before",
      pw.in_own_scope(["cachy-console"]), ["cachy-console"])
os.makedirs(os.path.join(_rt, "systemd"))
open(os.path.join(_rt, "systemd", "private"), "w").close()
_argv = pw.in_own_scope(["cachy-console", "--display", "HDMI-A-1"])
if pw.shutil.which("systemd-run"):
    check("with one, it is a transient scope that execs the session",
          (_argv[:5], _argv[-4:]),
          (["systemd-run", "--user", "--quiet", "--collect", "--scope"],
           ["--", "cachy-console", "--display", "HDMI-A-1"]))
    check("named so it can be found",
          any(a.startswith("--unit=cachy-console-session-") for a in _argv), True)
if _saved is None:
    del os.environ["XDG_RUNTIME_DIR"]
else:
    os.environ["XDG_RUNTIME_DIR"] = _saved

print()
print("only a real gamescope counts as a session:")
_fake_dir = _tempfile.mkdtemp()
_fake = os.path.join(_fake_dir, "gamescope")
with open(_fake, "w") as _fh:
    _fh.write("#!/bin/bash\nsleep 5\n")
os.chmod(_fake, 0o755)
import subprocess as _sp
_p = _sp.Popen([_fake])
import time as _time
_time.sleep(0.3)
check("a script named gamescope is not taken for a session",
      _p.pid in pw.gamescope_pids(), False)
_p.kill()
_p.wait()

print()
print("the running kernel's modules deleted by an update:")
_mods = _tempfile.mkdtemp()
# What a kernel update leaves: the new kernel's folder, not the running one's.
os.mkdir(os.path.join(_mods, "10.0.0-new"))


class _Dialog:
    def __init__(self):
        self.open = True

    def poll(self):
        return None if self.open else 0


def _kernel(release, unclaimed, busy=None):
    log = {"notes": [], "dialogs": []}

    def prompt(title, text):
        d = _Dialog()
        log["dialogs"].append((title, text, d))
        return d
    k = pw.KernelModules(announce=lambda t, b: log["notes"].append(t),
                         prompt=prompt, busy=busy or (lambda: False),
                         root=_mods, release=release,
                         scan=lambda: dict(unclaimed))
    return k, log


_unclaimed = {}
_k, _log = _kernel("9.9.9-test", _unclaimed)
_k.check(0.0)
check("a pending restart asks with a dialog",
      [t for t, _, _ in _log["dialogs"]], ["Restart needed"])
check("in plain words",
      "restart" in _log["dialogs"][0][1] and "kernel" not in _log["dialogs"][0][1], True)
check("and no notification on top of it", _log["notes"], [])
_k.check(1.0)
_k.check(500.0)
check("only once, however long it stays that way", len(_log["dialogs"]), 1)
_log["dialogs"][0][2].open = False  # Later

_unclaimed["/sys/hid/0003:054C:0CE6.0002"] = \
    "Sony Interactive Entertainment DualSense Wireless Controller"
_k.check(502.0)
check("a pad still probing is not reported yet", len(_log["dialogs"]), 1)
_k.check(507.0)
check("a pad left with no driver asks again, by name",
      _log["dialogs"][-1][0], "Restart to use your PS5 controller")
_k.check(530.0)
check("once per plug-in", len(_log["dialogs"]), 2)
_unclaimed.clear()
_k.check(533.0)
_unclaimed["/sys/hid/0003:054C:0CE6.0003"] = \
    "Sony Interactive Entertainment DualSense Wireless Controller"
_k.check(536.0)
_k.check(541.0)
check("a dialog still open is never stacked on", len(_log["dialogs"]), 2)
_log["dialogs"][-1][2].open = False
_unclaimed.clear()
_k.check(544.0)
_unclaimed["/sys/usb/1-4:1.0"] = "Some Gadget"
_k.check(547.0)
_k.check(552.0)
check("anything else gets a general title",
      _log["dialogs"][-1][0], "Restart to use what you plugged in")

print()
print("never over a game:")
_playing = {"now": True}
_unclaimed.clear()
_kg, _glog = _kernel("7.7.7-test", _unclaimed, busy=lambda: _playing["now"])
_kg.check(0.0)
check("while a game runs it is a notification", _glog["notes"], ["Restart needed"])
check("and no dialog", _glog["dialogs"], [])
_kg.check(3.0)
check("still none while the game is open", _glog["dialogs"], [])
_playing["now"] = False
_kg.check(6.0)
check("the dialog comes once the game is closed",
      [t for t, _, _ in _glog["dialogs"]], ["Restart needed"])
_kg.check(9.0)
check("and only that once", len(_glog["dialogs"]), 1)
_kc, _clog = _kernel("6.6.6-test", {})
_kc.check(0.0, in_session=True)
check("console mode counts as playing", (_clog["notes"], _clog["dialogs"]),
      (["Restart needed"], []))
_kc.check(3.0, in_session=False)
check("and the dialog follows it", len(_clog["dialogs"]), 1)
_kn = pw.KernelModules(announce=lambda t, b: _clog["notes"].append("fallback"),
                       prompt=lambda t, b: None, root=_mods, release="5.5.5-test",
                       scan=dict)
_kn.check(0.0)
check("no dialog program: a notification instead", _clog["notes"][-1], "fallback")

print()
_unclaimed.clear()
_unclaimed["/sys/hid/already"] = "Old Pad"
_k3, _log3 = _kernel("8.8.8-test", _unclaimed)
_k3.check(0.0)
_k3.check(10.0)
check("what was already unclaimed is covered by the first question",
      [t for t, _, _ in _log3["dialogs"]], ["Restart needed"])

os.mkdir(os.path.join(_mods, "4.4.4-test"))
_unclaimed["/sys/hid/x"] = "Sony Interactive Entertainment DualSense Wireless Controller"
_k2, _log2 = _kernel("4.4.4-test", _unclaimed)
_k2.check(0.0)
_k2.check(10.0)
check("with the kernel's modules present nothing is ever said",
      (_log2["notes"], _log2["dialogs"]), ([], []))

print()
print("other distributions:")
_said_other = []
_empty = _tempfile.mkdtemp()
_kx = pw.KernelModules(announce=lambda t, b: _said_other.append(t),
                       prompt=lambda t, b: _said_other.append(t),
                       root=_empty, release="1.0.0", scan=dict)
_kx.check(0.0)
check("no module folders where we look (NixOS): never asks", _said_other, [])
_ky = pw.KernelModules(announce=lambda t, b: _said_other.append(t),
                       prompt=lambda t, b: _said_other.append(t),
                       root=os.path.join(_empty, "nope"), release="1.0.0", scan=dict)
_ky.check(0.0)
check("no such folder at all: never asks", _said_other, [])
os.mkdir(os.path.join(_empty, "1.0.0"))
os.mkdir(os.path.join(_empty, "2.0.0"))
_kz = pw.KernelModules(announce=lambda t, b: _said_other.append(t),
                       prompt=lambda t, b: _said_other.append(t),
                       root=_empty, release="1.0.0", scan=dict)
_kz.check(0.0)
check("old kernel kept beside the new (Fedora, Ubuntu): never asks",
      _said_other, [])
_real = pw.KernelModules(scan=dict)
check("this machine: nothing missing", _real.missing(), False)

print()
print("finding devices left without a driver:")
_sys = _tempfile.mkdtemp()
_hid = os.path.join(_sys, "hid"); _usb = os.path.join(_sys, "usb")
def _mk(path, files, driver=False):
    os.makedirs(path, exist_ok=True)
    for k, v in files.items():
        with open(os.path.join(path, k), "w") as fh:
            fh.write(v)
    if driver:
        os.makedirs(os.path.join(path, "driver"), exist_ok=True)
_mk(os.path.join(_hid, "0003:054C:0CE6.0001"),
    {"uevent": "HID_ID=0003:0000054C:00000CE6\nHID_NAME=Sony Interactive "
               "Entertainment DualSense Wireless Controller\n"})
_mk(os.path.join(_hid, "0003:28DE:1304.0002"),
    {"uevent": "HID_NAME=Valve Software Steam Controller Puck\n"}, driver=True)
_mk(os.path.join(_usb, "1-3"), {"product": "DualSense Wireless Controller\n"})
_mk(os.path.join(_usb, "1-3:1.0"), {"bInterfaceClass": "01\n"})
_mk(os.path.join(_usb, "1-3:1.3"), {"bInterfaceClass": "03\n"}, driver=True)
_mk(os.path.join(_usb, "5-1"), {"product": "Wooting 80HE\n"})
_mk(os.path.join(_usb, "5-1:1.2"), {"bInterfaceClass": "03\n", "authorized": "0\n"})
_found = pw.stranded_devices(_hid, _usb)
check("the DualSense with no HID driver is found, nothing else",
      sorted(_found.values()),
      ["Sony Interactive Entertainment DualSense Wireless Controller"])
check("and called a PS5 controller", pw.friendly_name(list(_found.values())[0]),
      "PS5 controller")

print()
print("leaving console mode does not start it again:")


class RecordingGuide(FakeGuide):
    """Double presses on the given ticks, and a note of every tick it was read."""

    def __init__(self, ticks):
        super().__init__(ticks)
        self.read_on = []

    def double_pressed(self, now):
        self.read_on.append(now)
        return super().double_pressed(now)


# Pressed at tick 2, up at 3, gone at 6. The press at 7 is what the controller
# had queued from presses inside the session (the Steam menu, Quick Access); the
# one at 12 is someone asking for console mode again.
g = RecordingGuide({2, 7, 12})
started_at = []
_real_start = FakeSession.start
FakeSession.start = lambda self: (started_at.append(self.clock), _real_start(self))[1]
try:
    s = run_session([DESKTOP] * 16, guide=g, lifetime=3)
finally:
    FakeSession.start = _real_start
check("a press read the moment a session ends is not a request for another, and "
      "one a few seconds later still is",
      started_at, [2, 12])
check("and the controller is read all through the session, so nothing queues up",
      all(t in g.read_on for t in (3.0, 4.0, 5.0)), True)

print()
print("starting before the desktop is up:")
# At login the service can start before Xwayland has any windows. It used to
# exit at once and leave a "Failed" unit on every boot; it now waits.


class LateXprop:
    """No windows for the first `empty` openings of the display."""

    opened = 0
    closed = 0

    def __init__(self, empty):
        LateXprop.opened += 1
        self.ready = LateXprop.opened > empty

    def active_window(self):
        return "1" if self.ready else None

    def client_list(self):
        return ["1"] if self.ready else []

    def close(self):
        LateXprop.closed += 1


def startup(empty, wait):
    """main()'s exit code, and how many displays were opened and closed.

    --discover is stubbed to stop as soon as the display check is passed."""
    LateXprop.opened = LateXprop.closed = 0
    clock = [0.0]

    def tick():
        clock[0] += 1.0
        return clock[0]

    def stop(*_a, **_k):
        raise SystemExit(0)

    names = ("window_source", "ensure_session_env", "read_config", "discover")
    saved = {n: getattr(pw, n) for n in names}
    saved_time = (pw.time.sleep, pw.time.monotonic)
    saved_argv, saved_env = sys.argv, os.environ.get("CACHY_X11_WAIT")
    pw.window_source = lambda: LateXprop(empty)
    pw.ensure_session_env = lambda: None
    pw.read_config = lambda: {}
    pw.discover = stop
    pw.time.sleep, pw.time.monotonic = (lambda _s: None), tick
    sys.argv = ["cachy-console-watch", "--discover"]
    os.environ["CACHY_X11_WAIT"] = str(wait)
    try:
        try:
            code = pw.main()
        except SystemExit as e:
            code = e.code
        return code, LateXprop.opened, LateXprop.closed
    finally:
        for n, v in saved.items():
            setattr(pw, n, v)
        pw.time.sleep, pw.time.monotonic = saved_time
        sys.argv = saved_argv
        if saved_env is None:
            os.environ.pop("CACHY_X11_WAIT", None)
        else:
            os.environ["CACHY_X11_WAIT"] = saved_env


check("a desktop that shows up a few seconds late is waited for",
      startup(empty=3, wait=20), (0, 4, 3))
check("one that never does still fails, so systemd can restart it",
      startup(empty=999, wait=5)[0], 1)

print()
print("waking from sleep:")
clock = {"mono": 100.0, "boot": 150.0}
rd = pw.ResumeDetector(mono=lambda: clock["mono"], boot=lambda: clock["boot"])
clock["mono"] += 1
clock["boot"] += 1
check("an ordinary poll is not a wake", rd.resumed(), False)
clock["mono"] += 1
clock["boot"] += 1 + 600  # ten minutes asleep: boottime ran, monotonic did not
check("time asleep is noticed", rd.resumed(), True)
clock["mono"] += 1
clock["boot"] += 1
check("once, not on every poll after it", rd.resumed(), False)
clock["mono"] += 1
clock["boot"] += 3
check("a hiccup of a couple of seconds is not a wake", rd.resumed(), False)

print()
print("unlocking after a wake in console mode:")


class FakeLogin:
    def __init__(self, locked="no"):
        self.locked, self.calls = locked, []

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == "show-user":
            return "2"
        if args[0] == "show-session":
            return self.locked
        if args[0] == "unlock-session":
            self.locked = "no"
        return ""


def unlocks(login):
    return [c for c in login.calls if c[0] == "unlock-session"]


login = FakeLogin("no")
wu = pw.WakeUnlock(loginctl=login, enabled=True)
wu.tick(0.0, in_session=True)
check("the desktop is noticed as unlocked during console mode", wu.was_unlocked, True)
check("a wake after that watches for a lock", wu.woke(10.0), True)
login.locked = "yes"  # something locks it a few seconds after the wake
check("a lock right after the wake is undone",
      (wu.tick(14.0, in_session=True), unlocks(login)), ("unlocked", [("unlock-session", "2")]))
login.locked = "yes"
wu.tick(30.0, in_session=True)
check("once: a later lock is the person's own and stays", len(unlocks(login)), 1)

login = FakeLogin("yes")
wu = pw.WakeUnlock(loginctl=login, enabled=True)
wu.tick(0.0, in_session=True)
check("a screen locked before the sleep is not watched", wu.woke(10.0), False)
wu.tick(14.0, in_session=True)
check("and stays locked", unlocks(login), [])

login = FakeLogin("no")
wu = pw.WakeUnlock(loginctl=login, enabled=True)
wu.tick(0.0, in_session=True)
wu.woke(10.0)
login.locked = "yes"
wu.tick(10.0 + pw.WakeUnlock.UNLOCK_WINDOW + 1, in_session=True)
check("a lock long after the wake is left alone", unlocks(login), [])

login = FakeLogin("no")
wu = pw.WakeUnlock(loginctl=login, enabled=False)
wu.tick(0.0, in_session=True)
check("UNLOCK_AFTER_WAKE=off does nothing", wu.woke(10.0), False)

login = FakeLogin("no")
wu = pw.WakeUnlock(loginctl=login, enabled=True)
wu.tick(0.0, in_session=False)
check("outside console mode nothing is remembered or unlocked",
      (wu.was_unlocked, wu.woke(10.0)), (None, False))

def test_woke_screen():
    s = types.SimpleNamespace()
    check("a session that didn't wake the screen", pw.session_woke_screen(s), False)
    s._woke_at = _time.monotonic()
    check("one that just did: console audio is put on the screen across the first minute",
          pw.session_woke_screen(s), True)
    s._woke_at = _time.monotonic() - 3600
    check("an hour ago doesn't count", pw.session_woke_screen(s), False)


test_woke_screen()


print()
print("games that remember their input mode")


def closed_on_desktop(script):
    """App ids the watcher reported closed while idle, over one poll per entry."""
    seen = []
    closed = pw.ClosedGames(seen.append)
    session = FakeSession()
    clock = {"t": 0.0, "polls": 0}
    stopping = {"now": False}

    def sleep(secs):
        clock["t"] += 1.0          # every poll is a scan poll
        clock["polls"] += 1
        if clock["polls"] >= len(script):
            stopping["now"] = True

    args = types.SimpleNamespace(interval=0.2, engage_polls=99,
                                 start_timeout=10, max_starts=3, start_window=300.0)
    xprop = FakeXprop(script)
    real_sleep = sleep

    def stepping(secs):
        real_sleep(secs)
        xprop.i += 1

    pw.run_loop(xprop, session, re.compile("big.?picture", re.I), args, stopping,
                stepping, lambda: clock["t"], announce=lambda *_: None, closed=closed)
    return seen


check("a game closing on the desktop is reported once, by app id",
      closed_on_desktop([[GAME, OTHER], [GAME, OTHER], [OTHER], [OTHER]]), ["1623730"])
check("nothing is reported while it stays open",
      closed_on_desktop([[GAME], [GAME], [GAME]]), [])

calls = []
pw.reset_input_mode("2694490", config={"GAME_FIXES": "on"},
                    popen=lambda argv, **kw: calls.append(argv[1:]))
check("the compat helper is asked to put keyboard mode back once the game is gone",
      calls, [["input-mode", "desktop", "2694490", "--quiet", "--wait", "120"]])
calls.clear()
pw.reset_input_mode("2694490", config={"GAME_FIXES": "off"},
                    popen=lambda argv, **kw: calls.append(argv))
check("and not with GAME_FIXES off", calls, [])

print()
print("a GPU reset")

UDEV = (b"monitor will print the received events for:\nKERNEL - the kernel uevent\n\n"
        b"KERNEL[89625.6] change   /devices/pci0000:00/drm/card1 (drm)\nACTION=change\n"
        b"DEVPATH=/devices/pci0000:00/drm/card1\nSUBSYSTEM=drm\nHOTPLUG=1\n\n")
WEDGED = (b"KERNEL[89625.9] change   /devices/pci0000:00/drm/card1 (drm)\nACTION=change\n"
          b"SUBSYSTEM=drm\nWEDGED=none\nDEVNAME=/dev/dri/card1\n\n")
g = pw.GpuResets(popen=lambda *a, **k: (_ for _ in ()).throw(OSError("no udevadm")))
check("without udevadm nothing is ever reported", g.reset_seen(), False)
check("a hotplug is not a reset", g.feed(UDEV), False)
check("the kernel's wedged event is", g.feed(WEDGED), True)
check("even when it arrives in pieces",
      (g.feed(WEDGED[:40]), g.feed(WEDGED[40:])), (False, True))


class FakeGpu:
    def __init__(self, resets_at):
        self.resets_at = set(resets_at)
        self.poll = 0

    def reset_seen(self):
        self.poll += 1
        return self.poll in self.resets_at


def relights(resets_at, polls, settle=8.0):
    """Seconds (on the loop's clock) at which the TV was relit."""
    session = FakeSession()
    clock = {"t": 0.0, "polls": 0}
    done = []
    session.relight = lambda: done.append(clock["t"]) or "relit HDMI-A-1 after the GPU reset"
    stopping = {"now": False}

    def sleep(secs):
        clock["t"] += 1.0
        clock["polls"] += 1
        if clock["polls"] >= polls:
            stopping["now"] = True

    args = types.SimpleNamespace(interval=1.0, engage_polls=99, start_timeout=10,
                                 max_starts=3, start_window=300.0)
    old = pw.RELIGHT_SETTLE
    pw.RELIGHT_SETTLE = settle
    try:
        pw.run_loop(FakeXprop([OTHER]), session, re.compile("big.?picture", re.I), args,
                    stopping, sleep, lambda: clock["t"], announce=lambda *_: None,
                    gpu=FakeGpu(resets_at))
    finally:
        pw.RELIGHT_SETTLE = old
    return done


check("the TV is relit once the reset has settled", relights([3], 20), [10.0])
check("a reset that sends its event three times relights once, after the last",
      relights([3, 5, 10], 30), [17.0])
check("no reset, no relight", relights([], 20), [])

print()
print("an X server that goes away")


class BrokenSource:
    broken = True

    def client_list(self):
        raise AssertionError("a broken connection must not be used")


class LiveSource:
    broken = False

    def client_list(self):
        return ["0x1"]

    def active_window(self):
        return "0x1"

    def window(self, wid):
        return {"id": wid, "classes": {"steam"}, "name": "Steam"}


tries = []
clock = {"t": 0.0}


def factory():
    tries.append(clock["t"])
    if len(tries) < 3:
        raise OSError("cannot open the X display")
    return LiveSource()


sx = pw.SurvivingX(BrokenSource(), factory=factory, mono=lambda: clock["t"])
check("a dead X server reads as no windows, never as a crash", sx.client_list(), [])
check("and is tried again no more than once a second",
      (sx.client_list(), len(tries)), ([], 1))
clock["t"] = 1.5
sx.client_list()
clock["t"] = 3.0
check("once KWin has started Xwayland again, windows are read from it",
      (sx.client_list(), sx.active_window(), len(tries)), (["0x1"], "0x1", 3))
check("a live source is used as it is",
      pw.SurvivingX(LiveSource(), factory=factory).client_list(), ["0x1"])

print()
if FAILURES:
    print(f"{FAILURES} failure(s)")
    sys.exit(1)
print("all state machine tests passed")

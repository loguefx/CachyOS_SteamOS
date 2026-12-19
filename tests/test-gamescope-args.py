#!/usr/bin/env python3
"""What console mode actually asks gamescope for.

Two of these decide whether the session is usable at all, and neither shows up
as an error when it is wrong -- the screen just looks wrong, or nothing can be
clicked.

The screen is chosen by *index*, because the SDL backend has no other way to
name an output, and an index only means anything for one arrangement of
monitors. The cursor is the other one: --force-grab-cursor is what makes a nested
gamescope draw a cursor of its own instead of leaving it to the desktop holding
the window, so without it there is nothing in the session to aim with a trackpad.
It is on unless turned off, and these pin that down both ways.

Everything here runs `start --dry-run` against a fake display helper and a fake
gamescope, so no session is started and no display or audio device is touched.
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WRAPPER = os.path.join(HERE, "..", "bin", "cachy-console")
REAL_DISPLAY = os.path.abspath(os.path.join(HERE, "..", "bin", "cachy-console-display"))
SESSION_SELECT = os.path.join(HERE, "..", "bin", "steamos-session-select")

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


# A display helper that can also behave like screens in motion. Two knobs, both
# written by the test as files in $CACHY_TEST_STATE:
#
#   strict-fails  how many `resolve --strict` calls refuse before answering,
#                 which is what a layout caught mid-change looks like
#   answer2       the answer to give once `flip-after` resolves have been
#                 answered -- a screen waking or sleeping after the index was
#                 first worked out, which renumbers the list with nothing to
#                 notice
HELPER = """#!/bin/bash
state="${CACHY_TEST_STATE:-}"

answer() {
    if [[ -n "$state" && -f "$state/answer2" && -f "$state/flip-after" ]] \
            && (( $(< "$state/resolves") > $(< "$state/flip-after") )); then
        cat "$state/answer2"
    else
        echo "2 1920 1080 240 HDMI-A-1"
    fi
}

case "$1" in
  saved)         echo "HDMI-A-1" ;;
  resolve)
    if [[ -n "$state" ]]; then
        n=0; [[ -f "$state/resolves" ]] && n="$(< "$state/resolves")"
        echo $(( n + 1 )) > "$state/resolves"
    fi
    if [[ "$2" == "--strict" && -n "$state" && -f "$state/strict-fails" ]]; then
        left="$(< "$state/strict-fails")"
        if (( left > 0 )); then
            printf '%s\n' "$(( left - 1 ))" > "$state/strict-fails"
            echo "displays are still arranging themselves (DP-2, HDMI-A-1)" >&2
            exit 1
        fi
    fi
    answer ;;
  kwin-resolve)  exec python3 "$CACHY_REAL_DISPLAY" "$@" ;;
  audio-route)   echo "SINK alsa_output.fake" ;;
  pad-layouts)
    if [[ -n "$state" ]]; then
        if [[ -f "$state/desktop-steam" ]]; then
            echo "pad-layouts with steam running" >> "$state/sequence"
        else
            echo "pad-layouts" >> "$state/sequence"
        fi
    fi ;;
  screen-wake|screen-sleep)
    [[ -n "$state" ]] && echo "$1" >> "$state/sequence" ;;
  audio-input-resolve) echo "alsa_input.fake" ;;
  audio-resolve) echo "alsa_output.fake" ;;
  has)           exit 0 ;;
  *)             exit 0 ;;
esac
"""

# Enough of gamescope for the capability probes, which read --help and the
# dynamic section rather than starting anything.
GAMESCOPE = """#!/bin/bash
echo "  --rt  use realtime scheduling"
echo "  --force-grab-cursor  always use relative mouse mode"
"""


# gamescope writes down what it was asked for, then runs its child the way the
# real one does, so steam-in-session runs too.
def gamescope_recorder(state):
    return GAMESCOPE + f"""printf "%s\\n" "$@" > {state}/gamescope-argv
printf "%s\\n" "${{SDL_APP_ID:-}}" "${{SDL_VIDEO_X11_WMCLASS:-}}" > {state}/gamescope-class
echo $$ > {state}/gamescope-pid
echo "${{PATH%%:*}}" > {state}/first-path
echo "$*" >> {state}/gamescope-runs
echo gamescope >> {state}/sequence
# What the desk's KWin holds while the session runs, read from inside it.
if command -v kreadconfig6 >/dev/null; then
    kreadconfig6 --file "$XDG_CONFIG_HOME/kwinrulesrc" --group cachy-console-gamescope-wayland \\
        --key acceptfocus > {state}/wayland-rule-during
fi
cat {state}/kscreen-hdr > {state}/hdr-during 2>/dev/null
cat "$XDG_STATE_HOME/cachy-console/hdr-switched-on" > {state}/hdr-note-during 2>/dev/null
cat {state}/kscreen-sdr > {state}/sdr-during 2>/dev/null || echo 200 > {state}/sdr-during
if [[ -n "${{MANGOHUD_CONFIGFILE:-}}" ]]; then
    cat "$MANGOHUD_CONFIGFILE" > {state}/mangohud-during
fi
while (( $# )) && [[ "$1" != "--" ]]; do shift; done
shift
"$@"
"""


# A desktop client that is running until asked to quit, and a Steam started in
# the session that writes down what it inherited.
STEAM = """#!/bin/bash
state="$CACHY_TEST_STATE"
echo "steam $*" >> "$state/sequence"
case "$1" in
  -shutdown)  rm -f "$state/desktop-steam" ;;
  -steamos3|-gamepadui) env | grep -E '^(PULSE_SINK|PULSE_SOURCE|PULSE_PROP|PIPEWIRE_PROPS|LD_PRELOAD|CACHY_CONSOLE_PRELOAD|PATH)=' \
                  | sort > "$state/steam-env" ;;
esac
exit 0
"""

# Writes down how it was started, and stays up like the real watcher until
# something stops it.
PADS = """#!/bin/bash
echo "pads $*" >> "$CACHY_TEST_STATE/sequence"
[[ "$1" == watch ]] || exit 0
trap 'echo "pads stopped" >> "$CACHY_TEST_STATE/sequence"; exit 0' TERM
sleep 30 & wait
"""

# KWin's own view of the screens: the desk's monitor and the television, whose HDR
# is whatever $CACHY_TEST_STATE/kscreen-hdr says (on, off, or none for a screen
# that cannot). Turning it on or off is written down and remembered.
KSCREEN = r"""#!/bin/bash
state="$CACHY_TEST_STATE"
if [[ "$1" == -j ]]; then
    hdr="$(cat "$state/kscreen-hdr" 2>/dev/null || echo off)"
    case "$hdr" in none) key="" ;; on) key='"hdr": true,' ;; *) key='"hdr": false,' ;; esac
    key="$key \"sdr-brightness\": $(cat "$state/kscreen-sdr" 2>/dev/null || echo 200),"
    cat <<EOF
{"outputs": [
 {"name": "DP-1", "connected": true, "enabled": true, "currentModeId": "1",
  "modes": [{"id": "1", "refreshRate": 239.99, "size": {"width": 5120, "height": 1440}}],
  "pos": {"x": 1920, "y": 0}, "rotation": 1},
 {"name": "HDMI-A-1", "connected": true, "enabled": true, $key "currentModeId": "7",
  "modes": [{"id": "7", "refreshRate": 119.88, "size": {"width": 3840, "height": 2160}}],
  "pos": {"x": 7040, "y": 0}, "rotation": 1}
]}
EOF
    exit 0
fi
echo "kscreen-doctor $*" >> "$state/sequence"
case "$1" in
    *.hdr.enable)  echo on > "$state/kscreen-hdr" ;;
    *.hdr.disable) echo off > "$state/kscreen-hdr" ;;
    *.sdr-brightness.*) echo "${1##*.}" > "$state/kscreen-sdr" ;;
esac
"""

# KWin's scripting interface: a script it is asked to load is kept for the test
# to read, and answered with an id -- or refused, the way a KWin with scripting
# switched off answers.
QDBUS_KWIN = r"""#!/bin/bash
echo "qdbus6 $*" >> "$CACHY_TEST_STATE/kwin"
if [[ "$3" == org.kde.kwin.Scripting.loadScript ]]; then
    [[ -f "$CACHY_TEST_STATE/kwin-refuses" ]] && { echo -1; exit 0; }
    cp "$4" "$CACHY_TEST_STATE/place.js"
    echo 5
fi
exit 0
"""

# Decky's loader, as its installer leaves it in ~/homebrew/services. It writes
# down how it was started and stays up, like the real one, until it is stopped.
DECKY = r"""#!/bin/bash
echo "decky started $UNPRIVILEGED_PATH $(pwd)" >> "$CACHY_TEST_STATE/sequence"
trap 'echo "decky stopped" >> "$CACHY_TEST_STATE/sequence"; exit 0' TERM
sleep 30 & wait
"""

# Only Decky's system service is asked about; it is running when the test says so.
SYSTEMCTL = r"""#!/bin/bash
if [[ "$1" == is-active && "$2" == plugin_loader.service ]]; then
    [[ -f "$CACHY_TEST_STATE/decky-service" ]] && { echo active; exit 0; }
    echo inactive; exit 3
fi
exit 0
"""

PGREP = """#!/bin/bash
[[ "$1" == -P ]] && exec /usr/bin/pgrep "$@"
[[ "$*" == "-x steam" && -f "$CACHY_TEST_STATE/desktop-steam" ]] && exit 0
exit 1
"""


class World:
    """A cachy-console with fake helpers beside it and a config of our own."""

    def __init__(self, config="", strict_fails=0, answer2=None, flip_after=None,
                 desktop_steam=False, extest_guard=True, pads=False,
                 wayland=False, hdr="off", kwin_refuses=False, mangoapp=False,
                 decky=None):
        # The SDL backend unless a case is about the Wayland one: these tests
        # run on desks with a real KWin, and nothing here should reach it.
        if not wayland and "BACKEND=" not in config:
            config = "BACKEND=sdl\n" + config
        self.dir = tempfile.mkdtemp(prefix="cachy-args-")
        self.bin = os.path.join(self.dir, "bin")
        os.makedirs(self.bin)
        self.lib = os.path.join(self.dir, "lib")
        os.makedirs(self.lib)
        shutil.copy(SESSION_SELECT, os.path.join(self.lib, "steamos-session-select"))
        os.chmod(os.path.join(self.lib, "steamos-session-select"), 0o755)
        self.state = os.path.join(self.dir, "state")
        self.run = os.path.join(self.dir, "run")
        os.makedirs(self.state)
        os.makedirs(self.run)
        if strict_fails:
            self.write(os.path.join(self.state, "strict-fails"), str(strict_fails))
        if answer2:
            self.write(os.path.join(self.state, "answer2"), answer2)
        if flip_after is not None:
            self.write(os.path.join(self.state, "flip-after"), str(flip_after))
        if desktop_steam:
            self.write(os.path.join(self.state, "desktop-steam"), "")
        shutil.copy(WRAPPER, os.path.join(self.bin, "cachy-console"))
        for name, body in (("cachy-console-display", HELPER),
                           ("gamescope", gamescope_recorder(self.state)),
                           ("steam", STEAM),
                           ("pgrep", PGREP),
                           ("cachy-console-exit", "#!/bin/bash\nexit 1\n"),
                           # KWin is the desk's, not ours: a reload is written
                           # down, never sent.
                           ("qdbus6", '#!/bin/bash\necho "qdbus6 $*" >> "$CACHY_TEST_STATE/kwin"\n'),
                           ("dbus-send", '#!/bin/bash\necho "dbus-send $*" >> "$CACHY_TEST_STATE/kwin"\n')):
            path = os.path.join(self.bin, name)
            with open(path, "w") as fh:
                fh.write(body)
            os.chmod(path, 0o755)
        if wayland:
            for name, body in (("kscreen-doctor", KSCREEN), ("qdbus6", QDBUS_KWIN)):
                path = os.path.join(self.bin, name)
                with open(path, "w") as fh:
                    fh.write(body)
                os.chmod(path, 0o755)
            self.write(os.path.join(self.state, "kscreen-hdr"), hdr)
            if kwin_refuses:
                self.write(os.path.join(self.state, "kwin-refuses"), "")
        if pads:
            path = os.path.join(self.bin, "cachy-console-pads")
            with open(path, "w") as fh:
                fh.write(PADS)
            os.chmod(path, 0o755)
        # Decky: None (not installed), "stopped" (installed, its service off) or
        # "service" (its system service running, as the installer leaves it).
        self.decky_home = os.path.join(self.dir, "homebrew")
        if decky:
            services = os.path.join(self.decky_home, "services")
            os.makedirs(services)
            path = os.path.join(services, "PluginLoader")
            with open(path, "w") as fh:
                fh.write(DECKY)
            os.chmod(path, 0o755)
            path = os.path.join(self.bin, "systemctl")
            with open(path, "w") as fh:
                fh.write(SYSTEMCTL)
            os.chmod(path, 0o755)
            if decky == "service":
                self.write(os.path.join(self.state, "decky-service"), "")
        if mangoapp:
            path = os.path.join(self.bin, "mangoapp")
            with open(path, "w") as fh:
                fh.write("#!/bin/bash\nexit 0\n")
            os.chmod(path, 0o755)
        self.steam_root = os.path.join(self.dir, "steamroot")
        os.makedirs(self.steam_root)

        self.guard = os.path.join(self.dir, "guard")
        if extest_guard:
            os.makedirs(os.path.join(self.guard, "lib32"))
            self.write(os.path.join(self.guard, "lib32", "libcachy-extest-init.so"), "")

        conf_dir = os.path.join(self.dir, "config", "cachy-console")
        os.makedirs(conf_dir)
        with open(os.path.join(conf_dir, "config"), "w") as fh:
            fh.write(config)
        self.config_home = os.path.join(self.dir, "config")

    @staticmethod
    def write(path, text):
        with open(path, "w") as fh:
            fh.write(text + "\n")

    def env(self):
        env = dict(os.environ)
        env["XDG_CONFIG_HOME"] = self.config_home
        env["XDG_RUNTIME_DIR"] = self.run
        # The HDR note lives here; never in the real ~/.local/state.
        env["XDG_STATE_HOME"] = os.path.join(self.dir, "xdgstate")
        env["CACHY_TEST_STATE"] = self.state
        env["PATH"] = self.bin + os.pathsep + env.get("PATH", "")
        # Nothing on this desk's real screen is to be taken for Big Picture.
        env["CACHY_CONSOLE_BPM_PATTERN"] = "^cachy-test-never-matches$"
        env["CACHY_CONSOLE_STEAM_TIMEOUT"] = "1"
        env["CACHY_CONSOLE_EXTEST_INIT"] = self.guard
        env["WAYLAND_DISPLAY"] = "wayland-desk"
        env["CACHY_CONSOLE_STEAM_ROOT"] = self.steam_root
        env["CACHY_CONSOLE_LIB"] = self.lib
        env["XDG_CURRENT_DESKTOP"] = "KDE"
        env["CACHY_REAL_DISPLAY"] = REAL_DISPLAY
        env["CACHY_CONSOLE_DECKY_HOME"] = self.decky_home
        return env

    def read(self, name):
        path = os.path.join(self.state, name)
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [line.rstrip("\n") for line in fh]

    def argv(self):
        """The gamescope command line `start --dry-run` would run."""
        res = subprocess.run([os.path.join(self.bin, "cachy-console"),
                              "start", "--dry-run"],
                             capture_output=True, text=True, timeout=60,
                             env=self.env())
        self.output = res.stdout + res.stderr
        for line in res.stdout.splitlines():
            if line.lstrip().startswith("gamescope ") and "--backend" in line:
                return line.strip().split()
        return []

    def started(self):
        """The command line a real `start` handed gamescope."""
        res = subprocess.run([os.path.join(self.bin, "cachy-console"), "start"],
                             capture_output=True, text=True, timeout=120,
                             env=self.env())
        self.output = res.stdout + res.stderr
        recorded = os.path.join(self.state, "gamescope-argv")
        if not os.path.exists(recorded):
            return []
        with open(recorded) as fh:
            return [line.rstrip("\n") for line in fh]

    def rule(self, group, key):
        res = subprocess.run(["kreadconfig6", "--file",
                              os.path.join(self.config_home, "kwinrulesrc"),
                              "--group", group, "--key", key],
                             capture_output=True, text=True)
        return res.stdout.strip()

    def clean(self):
        shutil.rmtree(self.dir, ignore_errors=True)


print("the screen gamescope is pointed at")
w = World("DISPLAY=HDMI-A-1\n")
argv = w.argv()
check("the resolved index is passed through",
      argv[argv.index("--display-index") + 1] if "--display-index" in argv else None,
      "2")
check("and the connector by name as well, for a backend that can use it",
      argv[argv.index("--prefer-output") + 1] if "--prefer-output" in argv else None,
      "HDMI-A-1")
check("the nested size matches the television, so a DLC or store window cannot "
      "shrink the session to a postage stamp in the corner",
      (argv[argv.index("-w") + 1], argv[argv.index("-h") + 1],
       argv[argv.index("-W") + 1], argv[argv.index("-H") + 1]),
      (argv[argv.index("-W") + 1], argv[argv.index("-H") + 1],
       argv[argv.index("-W") + 1], argv[argv.index("-H") + 1]))
check("and every window is forced to that size",
      "--force-windows-fullscreen" in argv, True)
check("a second Xwayland holds the game, so opening Discord is not a focus loss",
      argv[argv.index("--xwayland-count") + 1] if "--xwayland-count" in argv else None,
      "2")
check("and Steam is told to put games there",
      "STEAM_MULTIPLE_XWAYLANDS=1" in argv, True)
check("file dialogs stay in the program's window, not the desktop's portal",
      all(v in argv for v in ("QT_NO_XDG_DESKTOP_PORTAL=1", "GTK_USE_PORTAL=0",
                              "GDK_DEBUG=no-portals")), True)
w.clean()

print()
print("the cursor a controller needs")
w = World("DISPLAY=HDMI-A-1\n")
check("the pointer is grabbed by default, so gamescope draws the cursor itself",
      "--force-grab-cursor" in w.argv(), True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nGRAB_CURSOR=on\n")
check("asking for it explicitly is the same as not saying it",
      "--force-grab-cursor" in w.argv(), True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nGRAB_CURSOR=off\n")
check("and turning it off leaves the cursor to the desktop",
      "--force-grab-cursor" in w.argv(), False)
w.clean()

print()
print("the controller games are shown")
SPOOF = "PROTON_SPOOF_STEAMINPUT_VIDPID=1"
w = World("DISPLAY=HDMI-A-1\n")
argv = w.argv()
check("games see Steam's pad as an Xbox 360 pad by default, so ones that only "
      "take pads they know still take it",
      SPOOF in argv, True)
check("set in the environment Steam starts with, which its games inherit",
      argv.index(SPOOF) > argv.index("env") and argv.index(SPOOF) < len(argv) - 2,
      True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nSTEAM_PAD_AS_XBOX=off\n")
check("and off leaves Proton showing the real Steam pad",
      SPOOF in w.argv(), False)
w.clean()

print()
print("guitars and drums every game can read")
REAL_PADS = os.path.join(HERE, "..", "bin", "cachy-console-pads")
w = World("DISPLAY=HDMI-A-1\n")
shutil.copy(REAL_PADS, os.path.join(w.bin, "cachy-console-pads"))
argv = w.argv()
hid = [a for a in argv if a.startswith("PROTON_ENABLE_HIDRAW=")]
check("every game is told it may open the known instruments raw",
      len(hid) == 1 and "0x12ba/0x0100" in hid[0] and "0x0e6f/0x024a" in hid[0], True)
check("in the environment Steam starts with, beside the other game settings",
      bool(hid) and argv.index(hid[0]) > argv.index("env"), True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nINSTRUMENTS=off\n")
shutil.copy(REAL_PADS, os.path.join(w.bin, "cachy-console-pads"))
check("and off leaves Proton's own default alone",
      [a for a in w.argv() if a.startswith("PROTON_ENABLE_HIDRAW=")], [])
w.clean()

print()
print("EmuDeck in the gap between the two clients")
EMUDECK = '#!/bin/bash\necho "emudeck $*" >> "$CACHY_TEST_STATE/sequence"\n'
def emudeck_installed(world):
    os.makedirs(os.path.join(world.config_home, "EmuDeck"), exist_ok=True)
    open(os.path.join(world.config_home, "EmuDeck", "settings.sh"), "w").close()


w = World("DISPLAY=HDMI-A-1\nEMUDECK=on\n", desktop_steam=True)
emudeck_installed(w)
path = os.path.join(w.bin, "cachy-console-emudeck")
with open(path, "w") as fh:
    fh.write(EMUDECK)
os.chmod(path, 0o755)
w.started()
order = w.read("sequence")
def at(entry):
    return order.index(entry) if entry in order else None
check("said yes to and installed: saves and new ROMs are brought in "
      "with Steam closed: after the desktop "
      "client quits, before the session's starts",
      (at("emudeck before-session") is not None
       and at("steam -shutdown") < at("emudeck before-session")
       < at("steam -steamos3 -gamepadui")), True)
w.clean()
for config, installed, label in (
        ("EMUDECK=off\n", True, "with EMUDECK off it is never run"),
        ("EMUDECK=ask\n", True, "nor while EmuDeck is not answered for yet"),
        ("", False, "and without EmuDeck installed it is never run")):
    w = World("DISPLAY=HDMI-A-1\n" + config, desktop_steam=True)
    if installed:
        emudeck_installed(w)
    path = os.path.join(w.bin, "cachy-console-emudeck")
    with open(path, "w") as fh:
        fh.write(EMUDECK)
    os.chmod(path, 0o755)
    w.started()
    check(label, [e for e in w.read("sequence") if e.startswith("emudeck")], [])
    w.clean()

GAMES = '#!/bin/bash\necho "games $*" >> "$CACHY_TEST_STATE/sequence"\n'
w = World("DISPLAY=HDMI-A-1\nGAMES_LIBRARY=/mnt/nas/Game_Roms\n", desktop_steam=True)
path = os.path.join(w.bin, "cachy-console-games")
with open(path, "w") as fh:
    fh.write(GAMES)
os.chmod(path, 0o755)
w.started()
order = w.read("sequence")
check("the NAS library's Steam tiles are written with Steam closed",
      (at("games before-session") is not None
       and at("steam -shutdown") < at("games before-session")
       < at("steam -steamos3 -gamepadui")), True)
w.clean()
w = World("DISPLAY=HDMI-A-1\n", desktop_steam=True)
path = os.path.join(w.bin, "cachy-console-games")
with open(path, "w") as fh:
    fh.write(GAMES)
os.chmod(path, 0o755)
w.started()
check("and with no GAMES_LIBRARY it is never run",
      [e for e in w.read("sequence") if e.startswith("games ")], [])
w.clean()

print()
print("the trackpad Steam drives through XTEST")


def preloaded(argv):
    """The extest preload handed on for Steam. Never as LD_PRELOAD on the
    command line: gamescope's capabilities make glibc strip that."""
    return [a for a in argv if a.startswith(("LD_PRELOAD=", "CACHY_CONSOLE_PRELOAD="))]


w = World("DISPLAY=HDMI-A-1\n")
check("by default the trackpad stays inside gamescope, so the desktop cursor "
      "is a different pointer",
      preloaded(w.argv()), [])
w.clean()

# Only meaningful where extest exists: the wrapper will not preload a library
# that is not installed, and refusing to is the correct behaviour there.
if os.path.exists("/usr/lib/libextest.so") or os.path.exists("/usr/lib32/libextest.so"):
    w = World("DISPLAY=HDMI-A-1\nTRACKPAD_FIX=on\n")
    argv = w.argv()
    check("asking for the old host-mouse path preloads extest, with the guard "
          "in front of it",
          preloaded(argv),
          [f"CACHY_CONSOLE_PRELOAD={w.guard}/$LIB/libcachy-extest-init.so:libextest.so"])
    check("and the guard is told the desktop's compositor, the one extest can "
          "size its device against",
          [a for a in argv if a.startswith("CACHY_CONSOLE_EXTEST_WAYLAND=")],
          ["CACHY_CONSOLE_EXTEST_WAYLAND=wayland-desk"])
    check("while Steam itself still gets no WAYLAND_DISPLAY",
          "WAYLAND_DISPLAY" in argv[argv.index("-u") + 1:argv.index("-u") + 2], True)
    w.clean()

    w = World("DISPLAY=HDMI-A-1\nTRACKPAD_FIX=on\n", extest_guard=False)
    argv = w.argv()
    check("without the guard extest is left off: alone, it aborts Steam at the "
          "first trackpad movement",
          preloaded(argv), [])
    check("and says why", "extest guard is not built" in w.output, True)
    w.clean()
else:
    print("  SKIP  extest is not installed here")

w = World("DISPLAY=HDMI-A-1\nTRACKPAD_FIX=off\n")
check("and nothing is preloaded when it is turned off",
      preloaded(w.argv()), [])
w.clean()

print()
print("screens that are still moving when the button is pressed")


def index_of(argv):
    return argv[argv.index("--display-index") + 1] if "--display-index" in argv else None


# Turn the projector on, press the Steam button straight away, and the layout is
# mid-change: resolve refuses until it holds still. The point is that waiting is
# what happens, rather than an index resolved against a list about to change.
w = World("DISPLAY=HDMI-A-1\n", strict_fails=3)
argv = w.argv()
check("an unsettled layout is waited out rather than resolved against",
      index_of(argv), "2")
check("and it says so, because the wait is otherwise unexplained",
      "Waiting for the displays to settle" in w.output, True)
w.clean()

# Nothing refuses here, it just never holds still, which is also what genuinely
# mirrored screens look like. Starting is better than refusing to; saying the
# screen may be wrong is better than not.
w = World("DISPLAY=HDMI-A-1\n", strict_fails=99)
argv = w.argv()
check("screens that never settle still start, on the ordinary answer",
      index_of(argv), "2")
check("with a warning that the screen may not be the right one",
      "never settled" in w.output, True)
w.clean()

print()
print("the index is read again as late as it can be")
# A screen sleeping or waking after the index was first worked out renumbers the
# list. SDL resolves the index when it creates the window: stale, it silently
# uses display 0 -- the monitor being played on. Two resolves settle the first
# answer, so the change lands on the check made just before gamescope starts.
w = World("DISPLAY=HDMI-A-1\n", answer2="1 1920 1080 60 HDMI-A-1", flip_after=2)
argv = w.started()
check("gamescope is given the index resolved last, not the one resolved first",
      index_of(argv), "1")
check("and the mode that came with it",
      argv[argv.index("-r") + 1] if "-r" in argv else None, "60")
check("with the change said out loud, since it explains a slower start",
      "renumbered" in w.output, True)
w.clean()

w = World("DISPLAY=HDMI-A-1\n")
argv = w.started()
check("a layout that held still is not announced as having changed",
      (index_of(argv), "renumbered" in w.output), ("2", False))
w.clean()

print()
print("the screen changes before Steam has finished quitting")
# Quitting the desktop client was 3.3s of a 10s start, all of it with the old
# screen still showing. gamescope now comes up first, and its child starts Big
# Picture once the desktop client is gone.
w = World("DISPLAY=HDMI-A-1\n", desktop_steam=True)
w.started()
order = w.read("sequence")
def at(entry):
    return order.index(entry) if entry in order else None
check("gamescope is started before the desktop client is asked to quit",
      (at("gamescope") is not None and at("steam -shutdown") is not None
       and at("gamescope") < at("steam -shutdown")), True)
check("and Big Picture only once the desktop client has gone",
      (at("steam -steamos3 -gamepadui") is not None
       and at("steam -shutdown") < at("steam -steamos3 -gamepadui")), True)
check("the trackpad mouse layouts are written between the two clients, the "
      "only time Steam will not write over them",
      (at("pad-layouts") is not None
       and at("steam -shutdown") < at("pad-layouts") < at("steam -steamos3 -gamepadui")),
      True)
got = w.read("steam-env")
check("Steam in the session still plays and listens where the settings say",
      [e for e in got if e.startswith(("PULSE_SINK", "PULSE_SOURCE"))],
      ["PULSE_SINK=alsa_output.fake", "PULSE_SOURCE=alsa_input.fake"])
# WirePlumber remembers a stream's move by application name, so moving the
# session's Chromium or Firefox to the television sent the desk's copy there
# too, long after Big Picture closed. Marked streams are moved but never
# remembered.
check("its streams are marked so moving them to the TV is not remembered",
      [e for e in got if e.startswith(("PULSE_PROP", "PIPEWIRE_PROPS"))],
      ["PIPEWIRE_PROPS={ state.restore-target=false state.restore-props=false }",
       "PULSE_PROP=state.restore-target=false state.restore-props=false"])
check("and does not turn the trackpad into a desktop mouse",
      [e for e in got if "PRELOAD" in e], [])
path = next((e[5:] for e in got if e.startswith("PATH=")), "")
check("Switch to Desktop reaches our helper, not a login-session one",
      path.split(":")[0] if path else "", w.lib)
w.clean()

print()
print("Steam exits and leaves something behind")
# A Steam that crashed used to leave its apps re-parented to gamescopereaper,
# which waits for them, so the session stayed up frozen on their last frame.
w = World("DISPLAY=HDMI-A-1\n")
# Like the real one: a subreaper, so what Steam leaves behind becomes its child,
# and it only returns once every child has gone.
reaper = os.path.join(w.dir, "gamescopereaper")
with open(reaper + ".c", "w") as fh:
    fh.write("""
#include <sys/prctl.h>
#include <sys/wait.h>
#include <unistd.h>
int main(int argc, char **argv) {
    prctl(PR_SET_CHILD_SUBREAPER, 1);
    if (fork() == 0) { execv(argv[1], argv + 1); _exit(127); }
    while (wait(NULL) > 0) {}
    return 0;
}
""")
built = subprocess.run(["gcc", "-o", reaper, reaper + ".c"],
                       capture_output=True).returncode == 0
if not built:
    print("  SKIP  no gcc to build a stand-in gamescopereaper")
else:
    with open(os.path.join(w.bin, "steam"), "w") as fh:
        fh.write('#!/bin/bash\n(exec -a orphan-app sleep 300 >/dev/null 2>&1 &)\n'
                 'exit 134\n')
    try:
        res = subprocess.run([reaper, os.path.join(w.bin, "cachy-console"),
                              "steam-in-session"],
                             capture_output=True, text=True, timeout=30, env=w.env())
        closed, said = True, res.stdout + res.stderr
    except subprocess.TimeoutExpired:
        closed, said = False, ""
    check("what Steam left running is closed once Steam has gone, so the "
          "session can end", closed, True)
    check("and a crash is said out loud", "Steam exited with status 134" in said, True)
    subprocess.run(["pkill", "-f", "^orphan-app"])
w.clean()

w = World("DISPLAY=HDMI-A-1\n")
with open(os.path.join(w.bin, "steam"), "w") as fh:
    fh.write('#!/bin/bash\n(exec -a orphan-app-2 sleep 300 >/dev/null 2>&1 &)\nexit 0\n')
subprocess.run([os.path.join(w.bin, "cachy-console"), "steam-in-session"],
               capture_output=True, text=True, timeout=60, env=w.env())
left = subprocess.run(["pgrep", "-f", "^orphan-app-2"], capture_output=True).returncode == 0
check("outside gamescope nothing is touched, since the parent is not its reaper",
      left, True)
subprocess.run(["pkill", "-f", "^orphan-app-2"])
w.clean()

w = World("DISPLAY=HDMI-A-1\n")
w.started()
check("with no desktop client running, Big Picture starts straight away",
      "steam -steamos3 -gamepadui" in w.read("sequence"), True)
w.clean()

print()
print("Player one")
import time
w = World("DISPLAY=HDMI-A-1\n", pads=True)
w.started()
time.sleep(0.5)
seq = w.read("sequence")
check("by default the Steam Controller is kept in player one for the session",
      [e for e in seq if e.startswith("pads watch")],
      ["pads watch --primary steam --only"])
check("and the watch ends with the session's Steam", "pads stopped" in seq, True)
check("Steam's DevTools port is turned on before the client that reads it starts",
      os.path.exists(os.path.join(w.steam_root, ".cef-enable-remote-debugging")), True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nPRIMARY_CONTROLLER=PlayStation\n", pads=True)
w.started()
time.sleep(0.5)
check("the choice comes from the config, in any case",
      [e for e in w.read("sequence") if e.startswith("pads watch")],
      ["pads watch --primary playstation --only"])
w.clean()

w = World("DISPLAY=HDMI-A-1\nPRIMARY_ONLY=off\n", pads=True)
w.started()
time.sleep(0.5)
check("turning PRIMARY_ONLY off still reorders, and leaves the others connected",
      [e for e in w.read("sequence") if e.startswith("pads watch")],
      ["pads watch --primary steam"])
w.clean()

w = World("DISPLAY=HDMI-A-1\nPRIMARY_CONTROLLER=off\n", pads=True)
w.started()
time.sleep(0.5)
seq = w.read("sequence")
check("off leaves Steam's order alone and starts no watch",
      [e for e in seq if e.startswith("pads watch")], [])
check("though leaving still puts back a setting an earlier session changed",
      "pads restore" in seq, True)
check("and does not turn the DevTools port on",
      os.path.exists(os.path.join(w.steam_root, ".cef-enable-remote-debugging")), False)
check("nor warns about an unknown setting", "unknown setting" in w.output, False)
w.clean()

w = World("DISPLAY=HDMI-A-1\n")
w.started()
check("with no helper beside it, a session still starts, and nothing on PATH "
      "is borrowed", "steam -steamos3 -gamepadui" in w.read("sequence"), True)
w.clean()

print()
print("two people at once: the desk keeps its mouse and keyboard")
w = World("DISPLAY=HDMI-A-1\n")
check("Steam and its games do not inherit gamescope's window class",
      ["-u", "SDL_APP_ID", "-u", "SDL_VIDEO_X11_WMCLASS"]
      == w.argv()[w.argv().index("env") + 3:w.argv().index("env") + 7], True)
if shutil.which("kreadconfig6") and shutil.which("kwriteconfig6"):
    w.started()
    check("gamescope's window carries a class of its own",
          w.read("gamescope-class"), ["cachy-console-gamescope"] * 2)
    check("a KWin rule for that class, and only that class, refuses it focus",
          (w.rule("General", "rules"), w.rule("General", "count"),
           w.rule("cachy-console-gamescope", "wmclass"),
           w.rule("cachy-console-gamescope", "wmclassmatch"),
           w.rule("cachy-console-gamescope", "acceptfocus"),
           w.rule("cachy-console-gamescope", "acceptfocusrule")),
          ("cachy-console-gamescope", "1", "cachy-console-gamescope", "1",
           "false", "2"))
    check("and KWin is told to reload its rules", len(w.read("kwin")), 1)
    w.started()
    check("a second start finds the rule in place and leaves KWin alone",
          len(w.read("kwin")), 1)
    w.clean()

    w = World("DISPLAY=HDMI-A-1\n")
    subprocess.run(["kwriteconfig6", "--file",
                    os.path.join(w.config_home, "kwinrulesrc"),
                    "--group", "General", "--key", "rules", "mine"])
    subprocess.run(["kwriteconfig6", "--file",
                    os.path.join(w.config_home, "kwinrulesrc"),
                    "--group", "General", "--key", "count", "1"])
    w.started()
    check("the user's own rules are kept beside it",
          (w.rule("General", "rules"), w.rule("General", "count")),
          ("mine,cachy-console-gamescope", "2"))
    with open(os.path.join(w.config_home, "cachy-console", "config"), "a") as fh:
        fh.write("SHARE_DESK=off\n")
    w.started()
    check("SHARE_DESK=off takes the rule out again, theirs left alone",
          (w.rule("General", "rules"), w.rule("General", "count"),
           w.rule("cachy-console-gamescope", "acceptfocus")),
          ("mine", "1", ""))
    check("nor warns about an unknown setting", "unknown setting" in w.output, False)
    w.clean()

    w = World("DISPLAY=HDMI-A-1\n")
    env = w.env()
    env["XDG_CURRENT_DESKTOP"] = "GNOME"
    subprocess.run([os.path.join(w.bin, "cachy-console"), "start"],
                   capture_output=True, text=True, timeout=120, env=env)
    check("outside KDE no rule is written",
          os.path.exists(os.path.join(w.config_home, "kwinrulesrc")), False)
    w.clean()
else:
    print("  SKIP  KWin rule (kreadconfig6/kwriteconfig6 not installed)")

print()
print("the Wayland backend: KWin puts the session on the television")
w = World("DISPLAY=HDMI-A-1\n", wayland=True)
argv = w.argv()
check("on KDE the default is gamescope's Wayland backend",
      argv[argv.index("--backend") + 1] if "--backend" in argv else None, "wayland")
check("with no SDL index, which is what used to go stale",
      "--display-index" in argv, False)
check("the mode is KWin's own for that screen, refresh rounded",
      (argv[argv.index("-W") + 1], argv[argv.index("-H") + 1], argv[argv.index("-r") + 1]),
      ("3840", "2160", "120"))
check("and gamescope does not ask for fullscreen itself, which would be granted "
      "on the desk's monitor before the window is moved",
      "--fullscreen" in argv, False)
check("the dry run says which backend, and where KWin puts it",
      "backend: wayland (KWin puts the window on HDMI-A-1)" in w.output, True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nBACKEND=sdl\n", wayland=True)
argv = w.argv()
check("BACKEND=sdl keeps the old backend even on KDE",
      (argv[argv.index("--backend") + 1], "--display-index" in argv), ("sdl", True))
w.clean()

w = World("DISPLAY=HDMI-A-1\nBACKEND=wayland\n", wayland=True)
env = w.env()
env["XDG_CURRENT_DESKTOP"] = "GNOME"
res = subprocess.run([os.path.join(w.bin, "cachy-console"), "start", "--dry-run"],
                     capture_output=True, text=True, timeout=60, env=env)
check("outside KDE there is no KWin to place the window, so it is SDL, and says why",
      ("--backend sdl" in res.stdout, "needs KDE Plasma" in res.stderr), (True, True))
w.clean()

w = World("DISPLAY=HDMI-A-1\n", wayland=True)
w.started()
pid = (w.read("gamescope-pid") or [""])[0]
script = open(os.path.join(w.state, "place.js")).read() if os.path.exists(
    os.path.join(w.state, "place.js")) else ""
check("a started session loads a placement script for this gamescope's pid",
      f"const PID = {pid};" in script and bool(pid), True)
check("aimed at the saved screen by name", 'const OUTPUT = "HDMI-A-1";' in script, True)
calls = w.read("kwin")
loads = [i for i, c in enumerate(calls) if "Scripting.loadScript" in c]
unloads = [i for i, c in enumerate(calls) if "Scripting.unloadScript cachy-console-place" in c]
check("the script runs once loaded", any("/Scripting/Script5 org.kde.kwin.Script.run" in c
                                         for c in calls), True)
check("and is unloaded when the session ends",
      bool(loads) and bool(unloads) and unloads[-1] > loads[-1], True)
if shutil.which("kreadconfig6") and shutil.which("kwriteconfig6"):
    check("while the session runs, the Wayland window never takes the desk's focus",
          w.read("wayland-rule-during"), ["false"])
    check("and that rule, which matches every gamescope, is gone once it ends",
          (w.rule("cachy-console-gamescope-wayland", "wmclass"),
           "cachy-console-gamescope-wayland" in w.rule("General", "Order")),
          ("", False))
w.clean()

w = World("DISPLAY=HDMI-A-1\n", wayland=True, kwin_refuses=True)
argv = w.started()
check("a KWin that will not load the script gets the SDL backend instead",
      (argv[argv.index("--backend") + 1] if "--backend" in argv else None,
       "--display-index" in argv), ("sdl", True))
check("and says so", "using the SDL backend instead" in w.output, True)
w.clean()

print()
print("HDR follows the television")
w = World("DISPLAY=HDMI-A-1\n", wayland=True, hdr="on")
argv = w.argv()
check("HDR on for that screen in Display Settings makes the session HDR by default",
      "--hdr-enabled" in argv, True)
check("and DXVK games are told to present it, and Steam to offer it",
      ("DXVK_HDR=1" in argv, "STEAM_GAMESCOPE_HDR_SUPPORTED=1" in argv), (True, True))
w.clean()

w = World("DISPLAY=HDMI-A-1\n", wayland=True, hdr="off")
argv = w.argv()
check("HDR off for the screen leaves the session SDR", "--hdr-enabled" in argv, False)
check("and the dry run says Plasma has it off, and what turns it on",
      ("Plasma, which has HDR off for HDMI-A-1" in w.output,
       "HDR=on turns it on for console mode only" in w.output), (True, True))
w.clean()

w = World("DISPLAY=HDMI-A-1\nHDR=on\n", wayland=True, hdr="off")
argv = w.started()
seq = w.read("sequence")
check("HDR=on switches the screen's HDR on before gamescope starts",
      ("kscreen-doctor output.HDMI-A-1.hdr.enable" in seq and "gamescope" in seq
       and seq.index("kscreen-doctor output.HDMI-A-1.hdr.enable") < seq.index("gamescope")),
      True)
check("so gamescope comes up in HDR", ("--hdr-enabled" in argv, w.read("hdr-during")),
      (True, ["on"]))
check("and it is switched back off when the session ends",
      ("kscreen-doctor output.HDMI-A-1.hdr.disable" in seq, w.read("kscreen-hdr")),
      (True, ["off"]))
note = os.path.join(w.dir, "xdgstate", "cachy-console", "hdr-switched-on")
check("a note names the screen while the session runs, and is gone after",
      (w.read("hdr-note-during"), os.path.exists(note)), (["HDMI-A-1"], False))
w.clean()

print()
print("HDR never outlives console mode")
# A session that died with HDR on (killed, crashed, power cut) left its note.
# KWin saves the switch, so without this the desktop would stay HDR for good.
w = World("DISPLAY=HDMI-A-1\nHDR=on\n", wayland=True, hdr="on")
note = os.path.join(w.dir, "xdgstate", "cachy-console", "hdr-switched-on")
os.makedirs(os.path.dirname(note))
w.write(note, "HDMI-A-1")
res = subprocess.run([os.path.join(w.bin, "cachy-console"), "restore-hdr"],
                     capture_output=True, text=True, timeout=60, env=w.env())
check("restore-hdr switches a dead session's HDR off and drops the note",
      (w.read("kscreen-hdr"), os.path.exists(note)), (["off"], False))
check("and says what it did", "the last console mode session did not get to do it"
      in res.stdout, True)
res = subprocess.run([os.path.join(w.bin, "cachy-console"), "restore-hdr"],
                     capture_output=True, text=True, timeout=60, env=w.env())
check("with no note it touches nothing",
      [c for c in w.read("sequence") if "hdr." in c],
      ["kscreen-doctor output.HDMI-A-1.hdr.disable"])
w.clean()

print()
print("SDR brightness while console mode is HDR")
w = World("DISPLAY=HDMI-A-1\nHDR=on\nSDR_BRIGHTNESS=150\n", wayland=True, hdr="off")
w.started()
check("the chosen brightness is used during an HDR session",
      w.read("sdr-during"), ["150"])
check("and the desktop's own value comes back afterwards, with no note left",
      (w.read("kscreen-sdr"),
       os.path.exists(os.path.join(w.dir, "xdgstate", "cachy-console",
                                   "sdr-brightness-previous"))),
      (["200"], False))
w.clean()

w = World("DISPLAY=HDMI-A-1\nHDR=off\nSDR_BRIGHTNESS=150\n", wayland=True, hdr="on")
w.started()
check("an SDR session never touches it",
      [c for c in w.read("sequence") if "sdr-brightness" in c], [])
w.clean()

w = World("DISPLAY=HDMI-A-1\nHDR=on\n", wayland=True, hdr="off")
w.started()
check("auto leaves Plasma's value alone",
      [c for c in w.read("sequence") if "sdr-brightness" in c], [])
w.clean()

w = World("DISPLAY=HDMI-A-1\n", wayland=True, hdr="off")
w.write(os.path.join(w.state, "kscreen-sdr"), "150")
note = os.path.join(w.dir, "xdgstate", "cachy-console", "sdr-brightness-previous")
os.makedirs(os.path.dirname(note))
w.write(note, "HDMI-A-1 200")
subprocess.run([os.path.join(w.bin, "cachy-console"), "restore-hdr"],
               capture_output=True, text=True, timeout=60, env=w.env())
check("a dead session's brightness is put back by the cleanup",
      (w.read("kscreen-sdr"), os.path.exists(note)), (["200"], False))
w.clean()

# HDR the user turned on in Plasma is theirs: no note, so nothing is undone.
w = World("DISPLAY=HDMI-A-1\n", wayland=True, hdr="on")
subprocess.run([os.path.join(w.bin, "cachy-console"), "restore-hdr"],
               capture_output=True, text=True, timeout=60, env=w.env())
check("HDR switched on in Plasma by hand is left alone",
      (w.read("kscreen-hdr"), [c for c in w.read("sequence") if "hdr." in c]),
      (["on"], []))
w.clean()

w = World("DISPLAY=HDMI-A-1\nHDR=on\n", wayland=True, hdr="on")
w.started()
check("a screen already in HDR is left in HDR afterwards",
      ("kscreen-doctor output.HDMI-A-1.hdr.disable" in w.read("sequence"),
       w.read("kscreen-hdr")), (False, ["on"]))
w.clean()

w = World("DISPLAY=HDMI-A-1\nHDR=on\n", wayland=True, hdr="none")
argv = w.started()
check("a screen that cannot do HDR is never asked to, and the session is SDR",
      ([c for c in w.read("sequence") if "hdr." in c], "--hdr-enabled" in argv), ([], False))
check("with a warning that says why", "does not report HDR support" in w.output, True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nHDR=off\n", wayland=True, hdr="on")
check("HDR=off keeps the session SDR whatever the screen is set to",
      "--hdr-enabled" in w.argv(), False)
w.clean()

print()
print("Quick Access → Performance")
w = World("DISPLAY=HDMI-A-1\n", mangoapp=True)
argv = w.argv()
check("with mangohud installed, the performance overlay is started with the session",
      argv.count("--mangoapp"), 1)
check("and Steam is told it can drive it, presets and all",
      [e for e in ("STEAM_USE_MANGOAPP=1", "STEAM_MANGOAPP_PRESETS_SUPPORTED=1")
       if e in argv], ["STEAM_USE_MANGOAPP=1", "STEAM_MANGOAPP_PRESETS_SUPPORTED=1"])
check("Steam offers the scaling filters gamescope applies",
      ("STEAM_GAMESCOPE_FANCY_SCALING_SUPPORT=1" in argv,
       "STEAM_GAMESCOPE_NIS_SUPPORTED=1" in argv), (True, True))
check("and the VRR toggle, since VRR is on",
      "STEAM_GAMESCOPE_VRR_SUPPORTED=1" in argv, True)
check("no frame limit or filter is imposed unless asked for",
      ("--framerate-limit" in argv, "-F" in argv), (False, False))
w.clean()

w = World("DISPLAY=HDMI-A-1\n", mangoapp=True)
wrapper = os.path.join(w.lib, "session-bin", "mangoapp")
os.makedirs(os.path.dirname(wrapper))
shutil.copy(os.path.join(HERE, "..", "share", "session-bin", "mangoapp"), wrapper)
os.chmod(wrapper, 0o755)
w.started()
check("the overlay starts hidden: its settings file says so before mangoapp reads it",
      w.read("mangohud-during"), ["no_display"])
# gamescope hands mangoapp XDG_SESSION_TYPE=wayland, and mangoapp then segfaulted
# dozens of times a minute while gamescope restarted it. The wrapper says x11.
check("gamescope finds the session's own mangoapp first, the one that says x11",
      w.read("first-path"), [os.path.dirname(wrapper)])
fake_real = os.path.join(w.dir, "real")
os.makedirs(fake_real)
with open(os.path.join(fake_real, "mangoapp"), "w") as fh:
    fh.write('#!/bin/sh\necho "$XDG_SESSION_TYPE $*"\n')
os.chmod(os.path.join(fake_real, "mangoapp"), 0o755)
res = subprocess.run([wrapper, "--a"], capture_output=True, text=True, timeout=10,
                     env=dict(os.environ, XDG_SESSION_TYPE="wayland",
                              PATH=f"{os.path.dirname(wrapper)}:{fake_real}:/usr/bin:/bin"))
check("which starts the real one, told x11, with its arguments, and not itself",
      res.stdout.strip(), "x11 --a")
w.clean()

w = World("DISPLAY=HDMI-A-1\nPERF_OVERLAY=off\n", mangoapp=True)
argv = w.argv()
check("PERF_OVERLAY=off leaves the overlay out",
      ("--mangoapp" in argv, "STEAM_USE_MANGOAPP=1" in argv), (False, False))
w.clean()

w = World("DISPLAY=HDMI-A-1\nEXTRA_GAMESCOPE_ARGS=--mangoapp\n", mangoapp=True)
check("an old EXTRA_GAMESCOPE_ARGS=--mangoapp does not start a second overlay",
      w.argv().count("--mangoapp"), 1)
w.clean()

w = World("DISPLAY=HDMI-A-1\nFPS_LIMIT=40\nUPSCALE_FILTER=FSR\nVRR=off\n")
argv = w.argv()
check("FPS_LIMIT and UPSCALE_FILTER are the session's starting points",
      (argv[argv.index("--framerate-limit") + 1] if "--framerate-limit" in argv else None,
       argv[argv.index("-F") + 1] if "-F" in argv else None), ("40", "fsr"))
check("with VRR off, Steam is not offered a VRR toggle that does nothing",
      "STEAM_GAMESCOPE_VRR_SUPPORTED=1" in argv, False)
w.clean()

w = World("DISPLAY=HDMI-A-1\nFPS_LIMIT=fast\nUPSCALE_FILTER=sharp\n")
argv = w.argv()
check("values gamescope would not understand are left out rather than passed on",
      ("--framerate-limit" in argv, "-F" in argv), (False, False))
check("nor warned about as unknown settings", "unknown setting" in w.output, False)
w.clean()

print()
print("waking the TV")
w = World("DISPLAY=HDMI-A-1\n")
w.argv()
check("a dry run never switches the TV on", "screen-wake" in w.read("sequence"), False)
w.started()
seq = w.read("sequence")
check("a real start wakes it before gamescope opens on it",
      ("screen-wake" in seq and "gamescope" in seq
       and seq.index("screen-wake") < seq.index("gamescope")), True)
check("and puts it back once the session is over",
      ("screen-sleep" in seq and seq.index("screen-sleep") > seq.index("gamescope")), True)
w.clean()

print()
print("Decky Loader")
devtools = lambda w: os.path.exists(os.path.join(w.steam_root, ".cef-enable-remote-debugging"))

w = World("DISPLAY=HDMI-A-1\nPRIMARY_CONTROLLER=off\n", decky="stopped")
w.started()
time.sleep(0.5)
seq = w.read("sequence")
check("installed with its service stopped, Decky is started with the session",
      [e for e in seq if e.startswith("decky started")],
      [f"decky started {w.decky_home} {os.path.join(w.decky_home, 'services')}"])
check("and stopped with it", "decky stopped" in seq, True)
check("Steam's DevTools port is on for it even with player-one ordering off",
      devtools(w), True)
w.argv()
check("and the dry run says what it will do",
      "Decky Loader: on, started with console mode" in w.output, True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nPRIMARY_CONTROLLER=off\n", decky="service")
w.started()
time.sleep(0.5)
check("with Decky's own service running, a second loader is never started",
      [e for e in w.read("sequence") if e.startswith("decky")], [])
check("though the DevTools port it needs is still turned on", devtools(w), True)
w.clean()

w = World("DISPLAY=HDMI-A-1\nPRIMARY_CONTROLLER=off\nDECKY=off\n", decky="stopped")
w.started()
time.sleep(0.5)
check("DECKY=off never starts it, nor turns the DevTools port on for it",
      ([e for e in w.read("sequence") if e.startswith("decky")], devtools(w)), ([], False))
w.clean()

w = World("DISPLAY=HDMI-A-1\nPRIMARY_CONTROLLER=off\n")
w.started()
check("without Decky installed nothing is started and no port is opened",
      ([e for e in w.read("sequence") if e.startswith("decky")], devtools(w)), ([], False))
w.clean()

print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s): {', '.join(FAILURES)}")
    sys.exit(1)
print("all passed")

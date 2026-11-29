#!/usr/bin/env python3
"""What the Cachy Console window's "All settings" section reads and writes.

The controls are built from one table, so these test the table and the two
functions behind it: that every setting reads back what the config says (or its
default), that saving writes only what changed and leaves the rest of the file
alone, and that a change to a setting a background service reads restarts that
service -- and nothing else. systemctl is replaced, so no real service is
touched, and the config lives in a temporary directory.
"""

import importlib.machinery
import importlib.util
import os
import re
import sys
import tempfile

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


config_home = tempfile.mkdtemp(prefix="cachy-settings-")
os.environ["XDG_CONFIG_HOME"] = config_home
config_path = os.path.join(config_home, "cachy-console", "config")
os.makedirs(os.path.dirname(config_path))

loader = importlib.machinery.SourceFileLoader(
    "settings", os.path.join(BIN, "cachy-console-settings"))
spec = importlib.util.spec_from_loader("settings", loader)
settings = importlib.util.module_from_spec(spec)
loader.exec_module(settings)

restarted = []


class FakeRun:
    def __call__(self, argv, **_kw):
        if argv[:3] == ["systemctl", "--user", "try-restart"]:
            restarted.append(argv[3])
        return None


settings.subprocess.run = FakeRun()
settings.console_running = lambda: False


def write(text):
    with open(config_path, "w") as fh:
        fh.write(text)


def read():
    with open(config_path) as fh:
        return fh.read()


print("reading the config")
write("")
values = settings.load_all()
check("an empty config reads as every default",
      values, {s.key: s.default for s in settings.all_settings()})

write("HDR=ON\nBACKEND=x11\nVRR=no\nDECKY=off\nMOUSE_LAYOUT_APPS=\nAUDIO_FOCUS=\n")
values = settings.load_all()
check("choices are read case-insensitively", values["HDR"], "on")
check("a choice that is not one falls back to its default", values["BACKEND"], "auto")
check("any off word is off", values["VRR"], "off")
check("Decky's on value is auto, the one the main script expects",
      (values["DECKY"], settings.is_active(values["DECKY"])), ("off", False))
check("an empty text setting stays empty, which means off",
      values["MOUSE_LAYOUT_APPS"], "")
check("an empty switch is its default", values["AUDIO_FOCUS"], "on")

print()
print("saving")
write("# mine\nDISPLAY=HDMI-A-1\nHDR=auto\nAUDIO_NEVER_MUTE=Discord, 12345\n")
restarted.clear()
values = settings.load_all()
message = settings.save_all(values)
check("saving what was read changes nothing", (read().count("\n"), message), (4, ""))

values["HDR"] = "on"
values["EXTRA_GAMESCOPE_ARGS"] = "  --hdr-itm-enabled   # not a comment\n"
message = settings.save_all(values)
text = read()
check("only the changed keys are written",
      sorted(re.findall(r"^(\w+)=", text, re.M)),
      sorted(["DISPLAY", "HDR", "AUDIO_NEVER_MUTE", "EXTRA_GAMESCOPE_ARGS"]))
check("the user's own lines are kept", text.startswith("# mine\nDISPLAY=HDMI-A-1\n"), True)
check("text is one line with no '#', which every reader would cut off",
      re.search(r"^EXTRA_GAMESCOPE_ARGS=(.*)$", text, re.M).group(1),
      "--hdr-itm-enabled not a comment")
check("a setting only console mode reads restarts no service", restarted, [])
check("and says when it applies", "next time console mode starts" in message, True)

values = settings.load_all()
values["AUDIO_NEVER_MUTE"] = "Discord"
values["STEAM_BUTTON"] = "off"
settings.save_all(values)
check("a setting the services read restarts each of them, once",
      restarted, ["cachy-console-audio.service", "cachy-console-watch.service"])

restarted.clear()
settings.console_running = lambda: True
values = settings.load_all()
values["AUDIO_FOCUS"] = "off"
message = settings.save_all(values)
check("never in the middle of a session", restarted, [])
check("which it says", "after you leave console mode" in message, True)

print()
print("the table and the main script agree")
main = open(os.path.join(BIN, "cachy-console")).read()
known = set(re.findall(r'^\s+"([A-Z_]+)": ', main.split("CFG = {", 1)[1].split("}", 1)[0], re.M))
known |= set(re.findall(r'"([A-Z_]+)"', main.split("SERVICE_KEYS = frozenset(", 1)[1].split(")", 1)[0]))
check("every setting in the window is one cachy-console knows",
      [s.key for s in settings.all_settings() if s.key not in known], [])
shown = {s.key for s in settings.all_settings()} | {
    "DISPLAY", "DISPLAY_MODEL", "AUDIO_DEVICE", "AUDIO_INPUT_DEVICE", "PRIMARY_CONTROLLER",
    "PRIMARY_ONLY", "FPS_LIMIT", "UPSCALE_FILTER", "PERF_OVERLAY"}
check("and every setting cachy-console knows is somewhere in the window",
      sorted(known - shown), [])

print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s)")
    sys.exit(1)
print("all settings tests passed")

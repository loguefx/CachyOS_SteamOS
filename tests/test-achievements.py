#!/usr/bin/env python3
"""RetroAchievements: the RetroArch sign-in taken to the other emulators, the
account kept private, the Web API asked properly, unlocks found once, the popup
and the Settings tab. No network: every request is answered here. Every file
lives in a throwaway home."""

import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time

os.environ["CACHY_EMULATOR_PATH"] = os.environ["CACHY_FLATPAK_APPS"] = ""   # not this PC's own
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, "..", "bin")
TMP = tempfile.mkdtemp(prefix="cc-ach-")
os.environ.update(HOME=TMP, XDG_CONFIG_HOME=os.path.join(TMP, ".config"),
                  XDG_CACHE_HOME=os.path.join(TMP, ".cache"),
                  XDG_DATA_HOME=os.path.join(TMP, ".local", "share"))

FAILS = []


def check(what, got, want):
    if got == want:
        print(f"  ok  {what}")
    else:
        print(f"  FAIL {what}: got {got!r}, want {want!r}")
        FAILS.append(what)


def load(module, name):
    loader = importlib.machinery.SourceFileLoader(module, os.path.join(BIN, name))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(module, loader))
    loader.exec_module(mod)
    return mod


a = load("cc_ach_test", "cachy-console-achievements")
a._running = lambda key: False


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


def read(path):
    with open(path) as fh:
        return fh.read()


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def emulators(signed_in=True, duck_user=""):
    write(a.RETROARCH_CFG, 'video_driver = "vulkan"\ncheevos_enable = "false"\n'
          f'cheevos_username = "{"Player1" if signed_in else ""}"\ncheevos_password = ""\n'
          f'cheevos_token = "{"tok123" if signed_in else ""}"\n'
          'cheevos_visibility_unlock = "true"\n')
    write(a.DOLPHIN_INI, "[Achievements]\nEnabled = False\nHardcoreEnabled = False\n"
          "Username = \nApiToken = \n")
    write(a.PCSX2_INI, "[UI]\nTheme = dark\n\n[Achievements]\nEnabled = false\n"
          "ChallengeMode = false\nNotifications = true\n\n[Folders]\nBios = bios\n")
    write(a.DUCKSTATION_INI, f"[Main]\nX = 1\n\n[Cheevos]\nEnabled = false\n"
          f"Username = {duck_user}\nNotifications = true\n")
    write(os.path.join(a.PPSSPP_SYSTEM, "ppsspp.ini"),
          "[General]\nLanguage = en_US\n[Achievements]\nAchievementsEnable = False\n"
          "AchievementsUserName = \n[Graphics]\nVSync = True\n")


def test_ini_editing():
    print("ini editing keeps everything else where it was")
    text = "[A]\nx = 1\n\n[B]\ny = 2\n"
    check("a key changed in place", a.set_ini(text, "A", {"x": "9"}), "[A]\nx = 9\n\n[B]\ny = 2\n")
    check("a new key at the end of its section",
          a.set_ini(text, "A", {"z": "3"}), "[A]\nx = 1\nz = 3\n\n[B]\ny = 2\n")
    check("a missing section added at the end",
          a.set_ini(text, "C", {"k": "v"}), "[A]\nx = 1\n\n[B]\ny = 2\n\n[C]\nk = v\n")
    check("value read from the right section", a.ini_value(text, "B", "y"), "2")
    check("retroarch line changed", a.set_flat('a = "1"\nb = "2"\n', {"b": "x"}),
          'a = "1"\nb = "x"\n')
    check("retroarch line added", a.set_flat('a = "1"\n', {"c": "3"}), 'a = "1"\nc = "3"\n')


def test_sync():
    print("RetroArch's sign-in taken to Dolphin, PCSX2 and PPSSPP")
    emulators(signed_in=False)
    before = {p: read(p) for p in (a.DOLPHIN_INI, a.PCSX2_INI)}
    out = a.sync_emulators(log=lambda m: None)
    check("not signed in to RetroArch: nothing changed",
          (out, {p: read(p) for p in before}), ({"retroarch": "not signed in"}, before))
    emulators(signed_in=True)
    out = a.sync_emulators(log=lambda m: None)
    check("each emulator signed in", {k: out[k] for k in ("retroarch", "dolphin", "pcsx2",
                                                          "ppsspp")},
          dict.fromkeys(("retroarch", "dolphin", "pcsx2", "ppsspp"), "signed in"))
    check("DuckStation asked to sign in once itself", out["duckstation"],
          "sign in once in DuckStation")
    ra = read(a.RETROARCH_CFG)
    check("RetroArch: on, its own popup off, the rest kept",
          ('cheevos_enable = "true"' in ra, 'cheevos_visibility_unlock = "false"' in ra,
           'video_driver = "vulkan"' in ra, 'cheevos_token = "tok123"' in ra),
          (True, True, True, True))
    d = read(a.DOLPHIN_INI)
    check("Dolphin: on, user and token, hardcore as it was",
          (a.ini_value(d, "Achievements", "Enabled"), a.ini_value(d, "Achievements", "Username"),
           a.ini_value(d, "Achievements", "ApiToken"),
           a.ini_value(d, "Achievements", "HardcoreEnabled")),
          ("True", "Player1", "tok123", "False"))
    check("Dolphin's file readable only by you", mode(a.DOLPHIN_INI), 0o600)
    x = read(a.PCSX2_INI)
    check("PCSX2: on, popup off, user and token, other sections kept",
          (a.ini_value(x, "Achievements", "Enabled"),
           a.ini_value(x, "Achievements", "Notifications"),
           a.ini_value(x, "Achievements", "Username"), a.ini_value(x, "Achievements", "Token"),
           a.ini_value(x, "Folders", "Bios"), a.ini_value(x, "UI", "Theme")),
          ("true", "false", "Player1", "tok123", "bios", "dark"))
    p = read(os.path.join(a.PPSSPP_SYSTEM, "ppsspp.ini"))
    secret = os.path.join(a.PPSSPP_SYSTEM, "ppsspp_retroachievements.dat")
    check("PPSSPP: on, user in the ini, token in its secret file only",
          (a.ini_value(p, "Achievements", "AchievementsEnable"),
           a.ini_value(p, "Achievements", "AchievementsUserName"), "tok123" in p,
           read(secret), mode(secret), a.ini_value(p, "Graphics", "VSync")),
          ("True", "Player1", False, "tok123", 0o600, "True"))
    check("status reads them all back", a.status(),
          {"retroarch": True, "dolphin": True, "pcsx2": True, "ppsspp": True,
           "duckstation": False})
    again = {q: read(q) for q in (a.DOLPHIN_INI, a.RETROARCH_CFG, secret)}
    a.sync_emulators(log=lambda m: None)
    check("a second sync changes nothing", {q: read(q) for q in again}, again)

    print("DuckStation signed in by itself: achievements on, its popup off")
    emulators(signed_in=True, duck_user="Player1")
    out = a.sync_emulators(log=lambda m: None)
    k = read(a.DUCKSTATION_INI)
    check("DuckStation", (out["duckstation"], a.ini_value(k, "Cheevos", "Enabled"),
                          a.ini_value(k, "Cheevos", "Notifications"),
                          a.ini_value(k, "Main", "X")), ("signed in", "true", "false", "1"))

    print("an emulator that's open is left alone until next time")
    emulators(signed_in=True)
    before = read(a.PCSX2_INI)
    a._running = lambda key: key == "pcsx2"
    try:
        out = a.sync_emulators(log=lambda m: None)
    finally:
        a._running = lambda key: False
    check("PCSX2 untouched while open", (out["pcsx2"], read(a.PCSX2_INI)),
          ("open: done next time", before))

    print("switched off: the emulators' own popups come back")
    a.sync_emulators(log=lambda m: None)
    a.give_back_popups()
    check("popups back on, sign-in kept",
          ('cheevos_visibility_unlock = "true"' in read(a.RETROARCH_CFG),
           a.ini_value(read(a.PCSX2_INI), "Achievements", "Notifications"),
           a.ini_value(read(a.PCSX2_INI), "Achievements", "Username")),
          (True, "true", "Player1"))

    print("emulators that aren't installed are only reported")
    for path in (a.DOLPHIN_INI, a.PCSX2_INI, a.DUCKSTATION_INI):
        os.unlink(path)
    shutil.rmtree(os.path.dirname(a.DOLPHIN_INI))
    out = a.sync_emulators(log=lambda m: None)
    check("not installed", (out["dolphin"], out["pcsx2"], out["duckstation"],
                            os.path.exists(a.DOLPHIN_INI)),
          ("not installed", "not installed", "not installed", False))


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_net(answers):
    """urllib answered from `answers` {API name: JSON or an HTTP code}; the
    requests made are recorded."""
    asked = []

    def urlopen(req, timeout=None):
        url = req.full_url
        asked.append((url, req.get_header("User-agent")))
        if "media.retroachievements.org" in url:
            return Answer(b"\x89PNG fake")
        name = url.split("/API/API_", 1)[1].split(".php", 1)[0]
        ans = answers.get(name)
        if isinstance(ans, int):
            raise urllib.error.HTTPError(url, ans, "no", {}, None)
        return Answer(json.dumps(ans).encode())
    a.urllib.request.urlopen = urlopen
    return asked


def test_account():
    print("the account: checked, then kept readable only by you")
    asked = fake_net({"GetUserProfile": 401})
    try:
        a.check_account("Player1", "badkey")
        check("a wrong key refused", "no error", "error")
    except a.RAError as exc:
        check("a wrong key refused", "didn't accept" in str(exc), True)
    check("nothing kept after a refusal", a.load_account(), None)
    asked = fake_net({"GetUserProfile": {"User": "Player1", "TotalPoints": 1234,
                                         "UserPic": "/UserPic/Player1.png"}})
    prof = a.check_account("player1", "goodkey")
    a.save_account(prof["User"], "goodkey", prof)
    check("kept", (a.load_account()["user"], a.load_account()["key"], mode(a.ACCOUNT)),
          ("Player1", "goodkey", 0o600))
    url, agent = asked[-1]
    check("asked only retroachievements.org, saying only what the client is",
          (url.startswith("https://retroachievements.org/API/API_GetUserProfile.php?"),
           "u=player1" in url, "y=goodkey" in url, agent), (True, True, True, "CachyConsole/1.0"))

    print("the menu's data")
    fake_net({"GetUserRecentlyPlayedGames": [{"GameID": 1, "Title": "Game A",
                                              "NumPossibleAchievements": 10, "NumAchieved": 3}],
              "GetGameInfoAndUserProgress": {"Title": "Game A", "Achievements": {
                  "7": {"ID": 7, "Title": "Second", "DisplayOrder": 2},
                  "5": {"ID": 5, "Title": "First", "DisplayOrder": 1,
                        "DateEarned": "2026-12-19 10:00:00"}}}})
    acct = a.load_account()
    check("recent games", [x["Title"] for x in a.recent_games(acct)], ["Game A"])
    check("a game's achievements in its own order",
          [x["Title"] for x in a.game_progress(acct, 1)["List"]], ["First", "Second"])
    path = a.image(a.badge_url("123", locked=True))
    check("badges fetched once and kept", (os.path.isfile(path), path.endswith("_lock.png"),
                                           a.image(a.badge_url("123", locked=True)) == path),
          (True, True, True))
    check("a picture path from the API made a full address",
          a.media_url("/Images/1.png"), "https://media.retroachievements.org/Images/1.png")


def test_new_unlocks():
    print("an unlock pops up once, and earlier ones don't")
    now = time.time()
    stamp = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))  # noqa: E731
    seen = {1}
    found = [{"AchievementID": 1, "Date": stamp(now - 5)},
             {"AchievementID": 2, "Date": stamp(now - 3600)},
             {"AchievementID": 4, "Date": stamp(now + 2)},
             {"AchievementID": 3, "Date": stamp(now - 1)}]
    check("only the new ones, oldest first",
          [x["AchievementID"] for x in a.new_unlocks(found, seen, now - 30)], [3, 4])
    check("and never twice", a.new_unlocks(found, seen, now - 30), [])


def test_popup():
    print("the popup draws: badge, name, description, points")
    bw = shutil.which("broadwayd")
    if not bw:
        print("  skip (no broadwayd)")
        return
    proc = subprocess.Popen([bw, ":24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1)
        code = ("import importlib.machinery, importlib.util, sys\n"
                f"l = importlib.machinery.SourceFileLoader('m', {os.path.join(BIN, 'cachy-console-achievements')!r})\n"
                "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('m', l))\n"
                "l.exec_module(m)\n"
                "m.play_sound = lambda: None\n"
                "p = m.Popups(None)\n"
                "win = p.window_for({'Title': 'First Steps', 'Description': 'Did a thing',"
                " 'Points': 10, 'GameTitle': 'Game A', 'badge_path': ''})\n"
                "texts = []\n"
                "def walk(w):\n"
                "    if hasattr(w, 'get_label') and w.get_label(): texts.append(w.get_label())\n"
                "    if hasattr(w, 'get_children'):\n"
                "        for c in w.get_children(): walk(c)\n"
                "walk(win)\n"
                "print('|'.join(texts))\n")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             timeout=60, env={**os.environ, "GDK_BACKEND": "broadway",
                                              "BROADWAY_DISPLAY": ":24"})
        check("its words", out.stdout.strip(),
              "ACHIEVEMENT UNLOCKED|First Steps|Did a thing|10 points  ·  Game A")
    finally:
        proc.terminate()
        proc.wait()


def test_settings_save():
    print("Settings: Save checks the account, keeps it only if it works")
    s = load("cc_settings_ach", "cachy-console-settings")
    s._RA = a
    os.unlink(a.ACCOUNT)
    emulators(signed_in=True)
    fake_net({"GetUserProfile": 401})
    ok, text = s.save_achievements(True, False, "Player1", "wrong")
    check("failure said, nothing kept", (ok, "not saved" in text, a.load_account()),
          (False, True, None))
    ok, text = s.save_achievements(True, False, "", "")
    check("empty boxes asked for", (ok, "fill in" in text), (False, True))
    fake_net({"GetUserProfile": {"User": "Player1", "TotalPoints": 50}})
    ok, text = s.save_achievements(True, False, " Player1 ", " right ")
    check("success said and kept", (ok, "signed in as Player1" in text,
                                    a.load_account()["key"]), (True, True, "right"))
    check("and the emulators signed in", a.status()["dolphin"], True)
    asked = fake_net({})
    ok, text = s.save_achievements(True, True, "Player1", "right")
    check("the same account isn't asked again", (ok, asked), (True, []))
    ok, text = s.save_achievements(False, True, "Player1", "right")
    check("off: popups given back", (ok, 'cheevos_visibility_unlock = "true"' in
                                     read(a.RETROARCH_CFG)), (True, True))
    check("emulator line", s.ra_emulator_text({"retroarch": True, "dolphin": False,
                                               "pcsx2": None}),
          "Signed in:  RetroArch ✓   Dolphin ✗")


def test_library_counts():
    print("achievement counts for the games on this PC")
    rom = os.path.join(TMP, "roms", "Metroid II.gb")
    write(rom, "gameboy-rom-bytes")
    import hashlib
    md5 = hashlib.md5(b"gameboy-rom-bytes").hexdigest()
    shutil.rmtree(a.COUNT_CACHE, ignore_errors=True)
    asked = fake_net({
        "GetConsoleIDs": [{"ID": 4, "Name": "Game Boy"}, {"ID": 6, "Name": "Game Boy Color"},
                          {"ID": 3, "Name": "SNES/Super Famicom"}],
        "GetGameList": [{"ID": 10, "Title": "Metroid II: Return of Samus", "NumAchievements": 40,
                         "Hashes": [md5]},
                        {"ID": 11, "Title": "Legend of Zelda, The: Link's Awakening",
                         "NumAchievements": 30, "Hashes": []}],
        "GetUserCompletionProgress": {"Total": 1, "Results": [
            {"GameID": 10, "NumAwarded": 12, "NumAwardedHardcore": 5, "MaxPossible": 40}]}})
    acct = {"user": "Player1", "key": "k"}
    out = a.library_counts(acct, [
        {"id": "a", "system": "gb", "title": "Metroid 2 (renamed)", "path": rom},
        {"id": "b", "system": "gb", "title": "The Legend of Zelda - Link's Awakening (USA)",
         "path": ""},
        {"id": "c", "system": "gb", "title": "Not On RetroAchievements", "path": ""}])
    check("matched by the ROM's fingerprint, with your progress", out.get("a"),
          {"ra": 10, "got": 12, "total": 40, "icon": ""})
    check("matched by title when the file can't say", out.get("b"),
          {"ra": 11, "got": 0, "total": 30, "icon": ""})
    check("a game without achievements left out", "c" in out, False)
    check("Game Boy isn't taken for Game Boy Color", a.console_id(acct, "gbc"), 6)
    check("SNES found in a two-name console", a.console_id(acct, "snes"), 3)
    n = len(asked)
    a.library_counts(acct, [{"id": "a", "system": "gb", "title": "x", "path": rom}])
    check("lists kept, not asked again straight away", len(asked), n)


FAKE_RETROARCH = r"""#!/usr/bin/env python3
# Stands in for RetroArch: signs in when the password is right, writes its
# settings (the token, the password gone) when told QUIT on its command port.
import re, socket, sys, time
cfg = next(x.split("=", 1)[1] for x in sys.argv if x.startswith("--config="))
text = open(cfg).read()
pw = re.search(r'cheevos_password = "([^"]*)"', text).group(1)
port = int(re.search(r'network_cmd_port = "(\d+)"', text).group(1))
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("127.0.0.1", port))
print("[RCHEEVOS] logged in successfully" if pw == "goodpass" else
      "[RCHEEVOS] RetroAchievements login failed: Invalid User/Password combination.",
      flush=True)
s.settimeout(30)
if s.recv(64) == b"QUIT" and pw == "goodpass":
    open(cfg, "w").write(text.replace('cheevos_password = "goodpass"', 'cheevos_password = ""')
                         .replace('cheevos_token = ""', 'cheevos_token = "tok-fresh"'))
"""


def test_signin():
    print("signing the emulators in: RetroArch does it, the password is kept nowhere")
    rom = a.tiny_gb_rom()
    check("the sign-in ROM: 32 KiB, a correct header checksum",
          (len(rom), (-sum(b + 1 for b in rom[0x134:0x14d])) & 0xFF), (32768, rom[0x14d]))
    check("  and no Nintendo logo in it", rom[0x104:0x134], bytes(48))
    try:
        a._ra_value('pa"ss')
        check("a password with a quote mark is refused", False, True)
    except a.RAError:
        check("a password with a quote mark is refused", True, True)
    tools = os.path.join(TMP, "fake-ra")
    cores = os.path.join(tools, "cores")
    os.makedirs(cores, exist_ok=True)
    exe = os.path.join(tools, "retroarch")
    write(exe, FAKE_RETROARCH)
    os.chmod(exe, 0o755)
    command = ([sys.executable, exe], cores, os.path.join(tools, "cache"))
    try:
        a.signin_retroarch("Player1", "goodpass", command=command)
        check("no Game Boy core: said, not tried", False, True)
    except a.RAError as exc:
        check("no Game Boy core: said, not tried", "core" in str(exc), True)
    write(os.path.join(cores, a.SIGNIN_CORE), "")
    try:
        a.signin_retroarch("Player1", "wrong", command=command, timeout=20)
        check("a wrong password: RetroAchievements' words", False, True)
    except a.RAError as exc:
        check("a wrong password: RetroAchievements' words", "Invalid User/Password" in str(exc),
              True)
    emulators(signed_in=False)
    out = a.signin_emulators("Player1", "goodpass", command=command)
    cfg = read(a.RETROARCH_CFG)
    check("RetroArch keeps the sign-in it got, not the password",
          ('cheevos_token = "tok-fresh"' in cfg, "goodpass" in cfg,
           'cheevos_username = "Player1"' in cfg, 'cheevos_enable = "true"' in cfg),
          (True, False, True, True))
    check("  the others get it too", (out.get("dolphin"), out.get("pcsx2")),
          ("signed in", "signed in"))
    check("  Dolphin's token", "ApiToken = tok-fresh" in read(a.DOLPHIN_INI), True)
    check("  the sign-in's own folder is gone", os.listdir(os.path.join(tools, "cache")), [])
    leftovers = []
    for root, _dirs, files in os.walk(TMP):
        for f in files:
            try:
                if "goodpass" in read(os.path.join(root, f)) and f != "retroarch":
                    leftovers.append(f)
            except (OSError, UnicodeDecodeError):
                pass
    check("  the password is in no file", leftovers, [])


def test_one_watcher():
    print("popups: one watcher, however the game was started")
    first = a.watch_lock()
    check("the first watcher gets the lock", first is not None, True)
    check("a second one doesn't (no double popups)", a.watch_lock(), None)
    first.close()
    again = a.watch_lock()
    check("free again once the first is done", again is not None, True)
    again.close()
    proc = os.path.join(TMP, "proc")
    for pid, comm in (("10", "bash"), ("22", "pcsx2-qt"), ("31", "kwin_wayland")):
        write(os.path.join(proc, pid, "comm"), comm + "\n")
    check("an emulator that earns achievements is found", a.emulator_running(proc), 22)
    os.remove(os.path.join(proc, "22", "comm"))
    check("none open: none", a.emulator_running(proc), None)
    write(os.path.join(a.CONFIG_HOME, a.NAME, "config"), "X=1\nRETROACHIEVEMENTS=on\n")
    check("switched on in Settings", a.achievements_switched_on(), True)
    write(os.path.join(a.CONFIG_HOME, a.NAME, "config"), "RETROACHIEVEMENTS=off\n")
    check("switched off", a.achievements_switched_on(), False)


def main():
    try:
        test_ini_editing()
        test_sync()
        test_account()
        test_new_unlocks()
        test_library_counts()
        test_popup()
        test_settings_save()
        test_signin()
        test_one_watcher()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    if FAILS:
        print(f"\n{len(FAILS)} failed: {', '.join(FAILS)}")
        return 1
    print("\nAll achievements tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

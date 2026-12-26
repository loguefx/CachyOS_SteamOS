#!/usr/bin/env python3
"""Expansions, and the Decomps & PC ports expansion.

Everything runs in a throwaway home: the expansions come from this checkout
or from a local stand-in for GitHub's archive, the port catalog is a local
HTTP server, the Game Library is a small fake module and the NAS is a
folder. Nothing reaches the internet, systemd, Steam or the real library.
"""

import hashlib
import http.server
import io
import json
import os
import shutil
import subprocess
import types
import sys
import tarfile
import tempfile
import threading
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
EXP = os.path.join(REPO, "bin", "cachy-console-expansions")
DECOMPS = os.path.join(REPO, "expansions", "decomps", "cachy-console-decomps")
ROOT = tempfile.mkdtemp(prefix="cachy-expansions-test-")
FAILURES = []
os.environ["CACHY_DOLPHIN_TOOL"] = ""      # never the real Dolphin


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got:  {got!r}\n        want: {want!r}")
        FAILURES.append(label)


def base_env(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CACHY_", "XDG_"))}
    env.update(HOME=ROOT, XDG_DATA_HOME=os.path.join(ROOT, "data"),
               XDG_CONFIG_HOME=os.path.join(ROOT, "config"),
               XDG_CACHE_HOME=os.path.join(ROOT, "cache"),
               XDG_STATE_HOME=os.path.join(ROOT, "state"),
               XDG_BIN_HOME=os.path.join(ROOT, "bin"),
               CACHY_EXPANSIONS_NO_SYSTEMD="1", CACHY_NO_STEAM="1",
               PATH=os.environ.get("PATH", ""))
    env.update(extra)
    return env


def run(argv, **env):
    return subprocess.run(argv, capture_output=True, text=True, env=base_env(**env),
                          timeout=120)


# ---- a local web server: GitHub's archive and the port catalog --------------

ROUTES = {}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        body = ROUTES.get(path)
        if body is None and path.startswith("/archive/"):
            body = ROUTES.get("/archive/*")         # whichever commit the app asks for
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        if callable(body):
            body = body()
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_address[1]}"


def tar_gz(files):
    """files: {name: (bytes, mode)} -> a .tar.gz's bytes."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, (data, mode) in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


# ---- expansions -------------------------------------------------------------

def test_add_from_checkout():
    print("an expansion added from the folder Cachy Console was installed from")
    r = run([EXP, "add", "decomps"], CACHY_EXPANSIONS_FROM=REPO)
    check("added", (r.returncode, "added" in r.stdout), (0, True))
    dest = os.path.join(ROOT, "data", "cachy-console", "expansions", "decomps")
    info = json.load(open(os.path.join(dest, "installed.json")))
    check("it says where it came from", info["from"], REPO)
    link = os.path.join(ROOT, "bin", "cachy-console-decomps")
    check("its program is on the PATH", os.path.realpath(link),
          os.path.realpath(os.path.join(dest, "cachy-console-decomps")))
    unit = open(os.path.join(ROOT, "data", "systemd", "user",
                             "cachy-console-decomps.service")).read()
    check("its units start the linked program", os.path.join(ROOT, "bin") in unit, True)
    listing = json.loads(run([EXP, "list", "--json"]).stdout)
    check("listed as in", [(e["name"], e["installed"]) for e in listing],
          [("decomps", True)])
    check("`installed` answers yes", run([EXP, "installed", "decomps"]).returncode, 0)
    r = run([EXP, "update"], CACHY_EXPANSIONS_FROM=REPO)
    check("update fetches it again", (r.returncode, "updated" in r.stdout), (0, True))
    r = run([EXP, "remove", "decomps"])
    check("removed", (r.returncode, os.path.exists(dest), os.path.lexists(link),
                      os.path.exists(os.path.join(ROOT, "data", "systemd", "user",
                                                  "cachy-console-decomps.timer"))),
          (0, False, False, False))
    check("`installed` answers no", run([EXP, "installed", "decomps"]).returncode, 1)
    check("an unknown expansion is refused", run([EXP, "add", "nope"]).returncode, 2)


def test_add_from_github():
    print("an expansion downloaded at the app's own version, and only its own folder")
    src = os.path.join(REPO, "expansions", "decomps")
    files = {}
    for name in ("expansion.json", "cachy-console-decomps",
                 "systemd/cachy-console-decomps.service",
                 "systemd/cachy-console-decomps.timer"):
        files[f"CachyOS_SteamOS-abc/expansions/decomps/{name}"] = (
            open(os.path.join(src, name), "rb").read(), 0o644)
    files["CachyOS_SteamOS-abc/expansions/decomps/../../evil"] = (b"x", 0o644)
    files["CachyOS_SteamOS-abc/bin/cachy-console"] = (b"not this", 0o755)
    ROUTES["/archive/*"] = tar_gz(files)
    empty = os.path.join(ROOT, "no-source")
    os.makedirs(empty, exist_ok=True)
    r = run([EXP, "add", "decomps"], CACHY_EXPANSIONS_FROM=empty,
            CACHY_EXPANSIONS_URL=URL + "/archive/{ref}", CACHY_CONSOLE_LIB=empty)
    dest = os.path.join(ROOT, "data", "cachy-console", "expansions", "decomps")
    check("downloaded", (r.returncode, os.path.isfile(os.path.join(dest, "expansion.json"))),
          (0, True))
    check("its program can run", os.access(os.path.join(dest, "cachy-console-decomps"),
                                           os.X_OK), True)
    check("nothing outside its folder", (os.path.exists(os.path.join(ROOT, "evil")),
                                         os.path.exists(os.path.join(dest, "bin"))),
          (False, False))
    run([EXP, "remove", "decomps"])
    ROUTES.pop("/archive/*")
    r = run([EXP, "add", "decomps"], CACHY_EXPANSIONS_FROM=empty,
            CACHY_EXPANSIONS_URL=URL + "/archive/{ref}", CACHY_CONSOLE_LIB=empty)
    check("no download, nothing half-added", (r.returncode, os.path.exists(dest)), (1, False))


# ---- the Decomps & PC ports expansion ---------------------------------------

NAS = os.path.join(ROOT, "nas")
GAMES = os.path.join(NAS, "Game_Roms")
FAKE_GAMES = os.path.join(ROOT, "fake-games")
ROM = b"FAKE KART ROM US 1.0" * 100
OTHER = b"another dump"


def fake_library():
    os.makedirs(os.path.join(GAMES, "n64"), exist_ok=True)
    with open(os.path.join(GAMES, "n64", "Fake Kart (USA).z64"), "wb") as fh:
        fh.write(ROM)
    with open(os.path.join(GAMES, "n64", "Other Quest (Europe).z64"), "wb") as fh:
        fh.write(OTHER)
    lib = [{"id": "k1", "system": "n64", "title": "Fake Kart", "stem": "Fake Kart (USA)",
            "root": GAMES, "rel": "n64/Fake Kart (USA).z64", "folder": False, "files": []},
           {"id": "q1", "system": "n64", "title": "Other Quest", "stem": "Other Quest (Europe)",
            "root": GAMES, "rel": "n64/Other Quest (Europe).z64", "folder": False, "files": []}]
    with open(FAKE_GAMES, "w") as fh:
        fh.write(f'''import re
def config():
    return {{"GAMES_LIBRARY": {GAMES!r}}}
def read_library():
    return {lib!r}
def fold(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())
def art_title(g):
    return g["title"]
def library_roots(cfg=None):
    return [{GAMES!r}]
''')


def port(slug, title, sha1, folder, tags=("decomp", "online multiplayer")):
    return {"slug": slug, "name": title, "projectName": f"{title} PC",
            "basedOn": {"console": "n64"}, "consoles": ["n64"], "games": [{"title": title}],
            "supportedOS": ["linux"], "tags": list(tags), "description": "A port.",
            "verified": {"version": "v1"},
            "launcher": {"folderName": folder, "filesToAdd": ["portable.txt"],
                         "preferredExecutables": {"linux": ["game"]},
                         "setupFiles": [{"id": "rom", "label": f"{title} ROM",
                                         "accepted": [{"algo": "sha1", "value": sha1,
                                                       "label": "US 1.0"}],
                                         "destination": "baserom.z64", "extensions": ["z64"]}]}}


def release(slug, version, program, good=True):
    data = tar_gz({"Game/game": (program, 0o755), "Game/assets/data.bin": (b"assets", 0o644)})
    ROUTES[f"/files/{slug}-{version}.tar.gz"] = data
    digest = hashlib.sha256(data if good else b"something else").hexdigest()
    ROUTES[f"/apps/{slug}/releases"] = {"items": [{
        "version": version, "prerelease": False, "releasedAt": 1000 + len(version),
        "assets": [{"os": "linux", "architecture": "x64", "filename": f"{slug}-{version}.tar.gz",
                    "url": f"{URL}/files/{slug}-{version}.tar.gz", "size": len(data),
                    "checksum": f"sha256:{digest}"}]}], "isDone": True, "nextCursor": None}


def decomps(*args):
    return run([DECOMPS, *args], CACHY_DECOMPS_API=URL, CACHY_GAMES_TOOL=FAKE_GAMES)


PROGRAM = b"#!/bin/sh\necho \"$@\" > \"$HOME/played\"\nexit 0\n"


def test_decomps():
    print("Decomps: ports of your games, checked, downloaded to the NAS, installed here")
    fake_library()
    kart = port("fake-kart", "Fake Kart", hashlib.sha1(ROM).hexdigest(), "FakeKart")
    quest = port("other-quest", "Other Quest", "0" * 40, "OtherQuest", tags=("recomp",))
    unowned = port("nobody", "Not Mine", "1" * 40, "NotMine")
    ROUTES["/apps"] = {"items": [kart, quest, unowned], "isDone": True, "nextCursor": None}
    release("fake-kart", "v1", PROGRAM)
    release("other-quest", "v1", PROGRAM, good=False)

    rows = json.loads(decomps("list", "--owned", "--json").stdout)
    check("ports of the games you have, with their tags",
          sorted((r["slug"], r["online"], tuple(r["kinds"])) for r in rows),
          [("fake-kart", True, ("decomp",)), ("other-quest", False, ("recomp",))])
    check("online only", [r["slug"] for r in json.loads(
        decomps("list", "--online", "--owned", "--json").stdout)], ["fake-kart"])
    ok = json.loads(decomps("check", "fake-kart", "--json").stdout)
    check("your dump is the one it needs", (ok[0]["ok"], ok[0]["dump"]), (True, "US 1.0"))
    bad = decomps("check", "other-quest", "--json")
    check("another dump is named as such", (bad.returncode,
                                            "different version" in json.loads(bad.stdout)[0]["why"]),
          (1, True))

    r = decomps("download", "other-quest")
    check("a build that isn't the one the catalog checked is refused",
          (r.returncode, "thrown away" in r.stderr), (1, True))
    check("and nothing of it is left", os.listdir(os.path.join(GAMES, "PC Ports", "OtherQuest",
                                                               "v1")), [])
    r = decomps("download", "fake-kart")
    stored = os.path.join(GAMES, "PC Ports", "FakeKart", "v1", "fake-kart-v1.tar.gz")
    check("downloaded to the NAS", (r.returncode, os.path.isfile(stored)), (0, True))
    meta = json.load(open(os.path.join(GAMES, "PC Ports", "FakeKart", "port.json")))
    check("with what it is", (meta["slug"], meta["online"], meta["versions"][0]["version"]),
          ("fake-kart", True, "v1"))

    r = decomps("install", "fake-kart")
    inst = os.path.join(ROOT, "data", "cachy-console", "ports", "FakeKart")
    check("installed here", (r.returncode, os.access(os.path.join(inst, "game"), os.X_OK)),
          (0, True))
    check("your game file where the port reads it",
          open(os.path.join(inst, "baserom.z64"), "rb").read() == ROM, True)
    check("and the files the catalog adds", os.path.isfile(os.path.join(inst, "portable.txt")),
          True)
    r = decomps("install", "other-quest")
    check("a port is never set up with the wrong dump", r.returncode, 1)
    for verb in ("download", "install"):
        r = decomps(verb, "nobody")
        check(f"no {verb} of a port of a game that isn't in your library",
              (r.returncode, "isn't in your library" in r.stderr), (1, True))
    check("and nothing of it on the NAS", os.path.exists(os.path.join(GAMES, "PC Ports",
                                                                      "NotMine")), False)

    r = decomps("play", "fake-kart")
    if r.returncode:
        print(r.stdout, r.stderr)
    check("it plays", (r.returncode, os.path.isfile(os.path.join(ROOT, "played"))), (0, True))

    # A save the port wrote, then a new version: the save comes along.
    with open(os.path.join(inst, "save.dat"), "w") as fh:
        fh.write("my progress")
    release("fake-kart", "v2", PROGRAM + b"# v2\n")
    decomps("download", "fake-kart")
    r = decomps("install", "fake-kart")
    check("updated", (r.returncode, b"# v2" in open(os.path.join(inst, "game"), "rb").read()),
          (0, True))
    check("the save came along", open(os.path.join(inst, "save.dat")).read(), "my progress")
    check("the version before is kept until the new one has run",
          os.path.isfile(os.path.join(inst + ".previous", "save.dat")), True)
    check("two versions kept on the NAS", sorted(
        d for d in os.listdir(os.path.join(GAMES, "PC Ports", "FakeKart")) if d != "port.json"),
        ["v1", "v2"])

    release("fake-kart", "v3", PROGRAM + b"# v3\n")
    r = decomps("sync")
    check("the daily sync updates a port that is set up",
          (r.returncode, b"# v3" in open(os.path.join(inst, "game"), "rb").read()), (0, True))
    check("and never makes one nobody picked",
          sorted(os.listdir(os.path.join(GAMES, "PC Ports", "OtherQuest", "v1"))), [])

    r = decomps("uninstall", "fake-kart")
    kept = os.path.join(ROOT, "state", "cachy-console", "decomps", "kept")
    saved = [os.path.join(d, f) for d, _s, fs in os.walk(kept) for f in fs]
    check("removed, its save kept", (r.returncode, os.path.exists(inst),
                                     [open(p).read() for p in saved if p.endswith("save.dat")]),
          (0, False, ["my progress"]))
    check("its own files are not taken for saves",
          [os.path.basename(p) for p in saved if not p.endswith("save.dat")], [])

    before = sorted(os.listdir(os.path.join(GAMES, "PC Ports")))
    r = decomps("sync")
    check("with nothing set up, the sync downloads nothing",
          (r.returncode, sorted(os.listdir(os.path.join(GAMES, "PC Ports")))), (0, before))
    env = {"DECOMPS_AUTO_UPDATE": "off"}
    with open(FAKE_GAMES, "a") as fh:
        fh.write(f"_c = config\ndef config():\n    return {{**_c(), **{env!r}}}\n")
    r = decomps("sync")
    check("updates can be turned off", (r.returncode, "off" in r.stdout), (0, True))


def test_torch_port_rom():
    print("A Torch port (Mario Kart 64 PC Ultimate): your ROM beside it, its question answered")
    d = load_decomps()
    work = os.path.join(ROOT, "torch")
    port = os.path.join(work, "port")
    os.makedirs(port, exist_ok=True)
    d.HASHES = os.path.join(work, "hashes.json")
    z64 = b"\x80\x37\x12\x40" + bytes(range(256)) * 64
    v64 = d.n64_fixed(z64, "v64")             # the same game, every two bytes swapped
    sha = hashlib.sha1(z64).hexdigest()
    with open(os.path.join(port, "config.yml"), "w") as fh:
        fh.write(f"{sha}:\n  name: Kart [US]\n  config:\n    output:\n      binary: kart.o2r\n"
                 f"      headers: include\n{'0' * 40}:\n  name: Kart [JP]\n  config:\n"
                 "    output:\n      binary: kart-jp.o2r\n")
    check("the ROMs it takes and what each makes", d.torch_roms(port),
          {sha: "kart.o2r", "0" * 40: "kart-jp.o2r"})
    check("not a Torch port: nothing", d.torch_roms(work), {})
    nas = os.path.join(work, "nas")
    os.makedirs(nas)
    with open(os.path.join(nas, "Kart (USA).v64"), "wb") as fh:
        fh.write(v64)
    game = {"root": nas, "rel": "Kart (USA).v64", "id": "k", "title": "Kart", "system": "n64"}
    other = {"root": nas, "rel": "Other.v64", "id": "o", "title": "Other", "system": "n64"}
    with open(os.path.join(nas, "Other.v64"), "wb") as fh:
        fh.write(d.n64_fixed(b"\x80\x37\x12\x40" + b"\1" * 1024, "v64"))
    dest = d.place_torch_rom(port, [other, game], log=lambda m: None)
    check("your ROM beside the program, put in order and checked",
          (os.path.basename(dest), open(dest, "rb").read() == z64,
           open(os.path.join(nas, "Kart (USA).v64"), "rb").read() == v64),
          ("Kart (USA).z64", True, True))
    check("again: the same one, not copied twice",
          d.place_torch_rom(port, [game], log=lambda m: None), dest)
    check("no other game is taken for it", d.place_torch_rom(port, [other], log=lambda m: None)
          if not os.remove(dest) else None, "")
    with open(os.path.join(port, "kart.o2r"), "w") as fh:
        fh.write("made")
    check("once its game data is made: nothing more",
          (d.torch_data_made(port), d.place_torch_rom(port, [game], log=lambda m: None)),
          (True, ""))
    rec = {"folder": port, "files": {"config.yml": [1, 1]}, "saves": {}, "slug": "kart"}
    keys = ["app/kart.o2r", "app/Kart (USA).z64", "app/instance-locks/a", "app/save/kart.sav"]
    check("the ROM and the data made from it are never saves",
          sorted(d.save_keys(keys, d.save_places(rec), rec)), ["app/save/kart.sav"])

    os.remove(os.path.join(port, "kart.o2r"))
    pressed = []

    class Menu:
        @staticmethod
        def console_display():
            return ":9"

        @staticmethod
        def press_key(display, key):
            pressed.append((display, key))
            if len(pressed) == 2:            # the port makes its data after the second Yes
                with open(os.path.join(port, "kart.o2r"), "w") as fh:
                    fh.write("made")
    looks = []

    def asking(display, title):
        looks.append(title)
        return len(looks) % 3 == 0           # the question is up only some of the time

    class Proc:
        @staticmethod
        def poll():
            return None
    real = d.time.sleep
    d.time.sleep = lambda s: real(0.01)
    try:
        t = d.answer_first_start(port, Proc, types.SimpleNamespace(gamemenu=Menu),
                                 log=lambda m: None, asking=asking)
        t.join(5)
    finally:
        d.time.sleep = real
    check("its question answered Yes until the data is there, then left alone",
          pressed, [(":9", "Return"), (":9", "Return")])
    check("Enter only while the question is on the screen",
          (len(looks), set(looks)), (6, {"No O2R Files"}))
    check("not when the data is already there",
          d.answer_first_start(port, Proc, types.SimpleNamespace(gamemenu=Menu)), None)


def load_decomps():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("ccdecomps", DECOMPS)
    spec = importlib.util.spec_from_loader("ccdecomps", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_port_wrong_version():
    print("A game file that isn't the one a port needs: said what it is, and what takes it")
    d = load_decomps()
    work = os.path.join(ROOT, "wrong-version")
    os.makedirs(work, exist_ok=True)
    d.CATALOG = os.path.join(work, "catalog.json")
    d.HASHES = os.path.join(work, "hashes.json")

    def rom(region, rev=0):
        head = bytearray(b"\x80\x37\x12\x40" + b"\0" * 0x3C)
        head[0x20:0x2B] = b"FAKE KART  "
        head[0x3E], head[0x3F] = ord(region), rev
        return bytes(head) + bytes(range(256)) * 16

    us, eu, jp = rom("E"), rom("P", 1), rom("J")
    sha = lambda b: hashlib.sha1(b).hexdigest()  # noqa: E731

    def entry(slug, name, accepted):
        return {"slug": slug, "projectName": name, "launcher": {"setupFiles": [{
            "id": "rom", "label": "ROM", "extensions": ["z64", "v64", "n64"],
            "destination": "baserom.z64",
            "accepted": [{"algo": "sha1", "value": v, "label": lab} for v, lab in accepted]}]}}
    kart = entry("kart", "Kart PC", [(sha(us), "USA 1.0")])
    other = entry("kart-recomp", "Kart Recompiled", [(sha(us), "USA 1.0"), (sha(eu), "Europe 1.1")])
    d.write_json(d.CATALOG, {"at": 0, "items": [kart, other]})

    def check_with(name, data):
        path = os.path.join(work, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return d.check_setup(kart, [{"root": work, "rel": name, "folder": False}])[0]

    r = check_with("Kart (Europe).z64", eu)
    check("a version another port lists: named, with the port that takes it",
          (r["ok"], r["why"]),
          (False, "the Europe 1.1 version; it needs USA 1.0. Kart Recompiled takes your copy"))
    r = check_with("Kart (Japan).z64", jp)
    check("a version no port lists: told from the ROM's own header",
          (r["ok"], r["why"]), (False, "the Japan version; it needs USA 1.0"))
    r = check_with("Kart (Europe) (Rev 1) [h].z64", rom("P", 1)[:-1] + b"\x01")
    check("its revision too", r["why"], "the Europe version (revision 1); it needs USA 1.0")
    r = check_with("Odd.z64", b"not a rom at all")
    check("a file with nothing to tell it by: as before", r["why"],
          "a different version; it needs USA 1.0")
    with open(os.path.join(work, "x.iso"), "wb") as fh:
        fh.write(b"GKTP01" + b"\0" * 64)
    check("a GameCube disc: told by its game id", d.header_version(os.path.join(work, "x.iso")),
          "the Europe version")

    with open(os.path.join(work, "x.rvz"), "wb") as fh:
        fh.write(b"RVZ\x01" + b"\0" * 64)
    check("a packed disc with no Dolphin to read it: nothing guessed",
          d.header_version(os.path.join(work, "x.rvz")), "")
    gba = bytearray(0xC0)
    gba[0xAC:0xB0], gba[0xB2], gba[0xBC] = b"AXVP", 0x96, 2
    with open(os.path.join(work, "x.gba"), "wb") as fh:
        fh.write(bytes(gba))
    check("a GBA ROM: region and revision from its header",
          d.header_version(os.path.join(work, "x.gba")), "the Europe version (revision 2)")

    def cart(flag):
        b = bytearray(0x400)
        b[0x100:0x104] = b"NCSD"
        b[0x120:0x124] = (1).to_bytes(4, "little")          # partition 0 at 0x200
        b[0x300:0x304] = b"NCCH"
        b[0x200 + 0x188 + 7] = flag
        return bytes(b)
    for name, flag, want in (("enc.3ds", 0x0, "an encrypted copy"), ("dec.3ds", 0x4, "")):
        with open(os.path.join(work, name), "wb") as fh:
            fh.write(cart(flag))
        check(f"a 3DS cartridge {'still encrypted' if want else 'decrypted'}",
              d.header_version(os.path.join(work, name)), want)

    # the right game in another byte order: taken, and the port gets it in order
    v64 = bytearray(us)
    v64[0::2], v64[1::2] = us[1::2], us[0::2]
    n64 = bytearray(us)
    n64[0::4], n64[1::4], n64[2::4], n64[3::4] = us[3::4], us[2::4], us[1::4], us[0::4]
    for name, data, order in (("Kart (USA).v64", bytes(v64), "v64"),
                              ("Kart (USA).n64", bytes(n64), "n64")):
        r = check_with(name, data)
        check(f"the right game as .{order}: taken", (r["ok"], r["label"], r.get("order")),
              (True, "USA 1.0", order))
        folder = os.path.join(work, "port-" + order)
        os.makedirs(folder, exist_ok=True)
        d.place_setup_files(kart, None, folder, [r])
        check(f"the port's copy is in .z64 order; the .{order} on the NAS untouched",
              (open(os.path.join(folder, "baserom.z64"), "rb").read() == us,
               open(os.path.join(work, name), "rb").read() == data), (True, True))
    swapped_eu = bytearray(eu)
    swapped_eu[0::2], swapped_eu[1::2] = eu[1::2], eu[0::2]
    r = check_with("Kart (Europe).v64", bytes(swapped_eu))
    check("another version as .v64: not taken, and named", (r["ok"], r["why"].split(";")[0]),
          (False, "the Europe 1.1 version"))


FAKE_DOLPHIN_TOOL = """#!/usr/bin/env python3
import hashlib, os, sys
a = sys.argv[1:]
opt = lambda f: a[a.index(f) + 1]
data = open(opt("-i"), "rb").read()
whole = data[4:] * 3                       # the disc, unpacked
with open(os.environ["FAKE_DT_LOG"], "a") as fh:
    fh.write(a[0] + "\\n")
if a[0] == "convert":
    if os.environ.get("FAKE_DT_FULL"):
        print("Failed to write the output file. Check that you have enough space "
              "available on the target drive.")
        sys.exit(1)
    with open(opt("-o"), "wb") as fh:
        fh.write(whole + (b"x" if os.environ.get("FAKE_DT_BAD") else b""))
elif a[0] == "verify":
    print("SHA1: " + hashlib.sha1(whole).hexdigest())
elif a[0] == "header":
    print("Game ID: " + data[4:10].decode())
"""


def test_packed_discs():
    print("Packed GameCube/Wii discs (RVZ...): the port gets the whole disc, checked first")
    d = load_decomps()
    work = os.path.join(ROOT, "packed")
    nas = os.path.join(work, "nas")
    os.makedirs(nas)
    d.CATALOG = os.path.join(work, "catalog.json")
    d.HASHES = os.path.join(work, "hashes.json")
    d.CACHE = os.path.join(work, "cache")
    tool, log = os.path.join(work, "dolphin-tool"), os.path.join(work, "tool.log")
    with open(tool, "w") as fh:
        fh.write(FAKE_DOLPHIN_TOOL)
    os.chmod(tool, 0o755)
    os.environ.update(CACHY_DOLPHIN_TOOL=tool, FAKE_DT_LOG=log)
    sha1 = lambda b: hashlib.sha1(b).hexdigest()  # noqa: E731
    sha256 = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    usa = b"RVZ\x01GPXE01" + bytes(range(256)) * 8
    whole = usa[4:] * 3
    eu = b"RVZ\x01GPXP01" + bytes(range(255, -1, -1)) * 8

    def entry(slug, exts, accepted, dest=None, flag=None):
        slot = {"id": "disc", "label": "Disc image", "extensions": exts,
                "accepted": [{"algo": a, "value": v, "label": lab} for a, v, lab in accepted]}
        if dest:
            slot["destination"] = dest
        if flag:
            slot["flag"] = flag
        return {"slug": slug, "projectName": slug.title(), "launcher": {"setupFiles": [slot]}}

    def nas_file(name, data):
        with open(os.path.join(nas, name), "wb") as fh:
            fh.write(data)
        return [{"root": nas, "rel": name, "folder": False}]

    def tool_calls():
        try:
            with open(log) as fh:
                return fh.read().split()
        finally:
            open(log, "w").close()

    def read(path):
        with open(path, "rb") as fh:
            return fh.read()
    try:
        colo = entry("colo", ["iso", "rvz", "wbfs", "gcm"], [("sha256", sha256(whole), "USA")],
                     flag="-Iso")
        d.write_json(d.CATALOG, {"at": 0, "items": [colo]})
        games = nas_file("Colosseum (USA).rvz", usa)
        r = d.check_setup(colo, games)[0]
        check("the right disc, packed, the port's list naming the whole disc: taken",
              (r["ok"], r["label"], r.get("whole"), r.get("want")),
              (True, "USA", True, {"sha256": sha256(whole)}))
        check("the disc written out to check it is gone again",
              [f for f in os.listdir(d.CACHE) if f.endswith((".iso", ".part"))], [])
        tool_calls()
        check("checked again: remembered, nothing read again",
              (d.check_setup(colo, games)[0]["ok"], tool_calls()), (True, []))

        folder = os.path.join(work, "port")
        os.makedirs(folder)
        args, _env, extra = d.place_setup_files(colo, None, folder, [r])
        iso = os.path.join(folder, "_game", "Colosseum (USA).iso")
        check("the port gets the whole disc as .iso, handed to it",
              (read(iso) == whole, args, extra), (True, ["-Iso", iso], ["_game/Colosseum (USA).iso"]))
        check("the file on the NAS untouched, nothing half-written left",
              (read(os.path.join(nas, "Colosseum (USA).rvz")) == usa,
               os.path.exists(iso + ".part")), (True, False))
        tool_calls()
        d.place_setup_files(colo, None, folder, [r])
        check("set up again: the right disc already there is kept", "convert" in tool_calls(),
              False)
        with open(iso, "ab") as fh:
            fh.write(b"damaged")
        d.place_setup_files(colo, None, folder, [r])
        check("a copy there that isn't right: made again", read(iso) == whole, True)

        os.unlink(iso)
        for knob, words in (("FAKE_DT_BAD", "didn't check out"),
                            ("FAKE_DT_FULL", "not enough free space")):
            os.environ[knob] = "1"
            try:
                d.place_setup_files(colo, None, folder, [r])
                err = ""
            except OSError as exc:
                err = str(exc)
            finally:
                del os.environ[knob]
            check(f"{knob[8:].lower()} unpacking: refused ({words}), nothing put in place",
                  (words in err, os.path.exists(iso), os.path.exists(iso + ".part")),
                  (True, False, False))

        rec = entry("rec", ["iso", "gcm"], [("sha1", sha1(whole), "USA")], dest="game.iso")
        games2 = nas_file("Colosseum (USA) (copy).rvz", usa)
        tool_calls()
        r = d.check_setup(rec, games2)[0]
        check("a port listing SHA-1: Dolphin's own check, nothing written out",
              (r["ok"], r.get("whole"), tool_calls()), (True, True, ["verify"]))
        d.place_setup_files(rec, None, folder, [r])
        check("its destination gets the whole disc", read(os.path.join(folder, "game.iso")),
              whole)

        plain = entry("plain", ["iso"], [], dest="dump/GAME.iso")
        r = d.check_setup(plain, games)[0]
        check("a port wanting an .iso with no list: the whole disc too", (r["ok"], r["whole"]),
              (True, True))
        d.place_setup_files(plain, None, folder, [r])
        check("checked against Dolphin's own check of the disc",
              read(os.path.join(folder, "dump", "GAME.iso")), whole)
        reads = entry("reads", ["iso", "rvz"], [])
        r = d.check_setup(reads, games)[0]
        check("a port that reads RVZ itself: given the file as it is", (r["ok"], r["whole"]),
              (True, False))
        d.place_setup_files(reads, None, folder, [r])
        check("copied unchanged", read(os.path.join(folder, "_game", "Colosseum (USA).rvz")),
              usa)
        n64 = entry("n64", ["z64"], [])
        check("a cartridge port: a packed disc is no game of its",
              d.check_setup(n64, games)[0]["ok"], False)

        r = d.check_setup(colo, nas_file("Colosseum (Europe).rvz", eu))[0]
        check("another version, packed: named from the disc's header",
              (r["ok"], r["why"]), (False, "the Europe version; it needs USA"))
    finally:
        os.environ["CACHY_DOLPHIN_TOOL"] = ""
        os.environ.pop("FAKE_DT_LOG", None)


def test_builds_and_unpacking():
    print("Builds: the one this PC runs, unpacked by what it is")
    d = load_decomps()
    entry = {"slug": "x", "launcher": {}}

    def asset(os_, name, arch="unknown"):
        return {"os": os_, "filename": name, "architecture": arch, "checksum": "sha256:0"}
    pick = lambda *a: (d.pick_asset(entry, {"assets": list(a)}) or {}).get("filename")  # noqa: E731
    check("an architecture the catalog doesn't know is fine",
          pick(asset("linux", "Port-Linux.zip"), asset("macos", "Port-Mac.zip")),
          "Port-Linux.zip")
    check("but not an ARM, Android or handheld build",
          (pick(asset("linux", "port-arm64.zip")), pick(asset("windows", "sms-rg351p-portmaster.zip")),
           pick(asset("android", "port.apk"))), (None, None, None))
    check("a plain build before its Flatpak; a name with no extension is fine",
          pick(asset("linux", "Kart-v1-Flatpak-X64-Release"), asset("linux", "Kart-v1-Linux-X64-Release")),
          "Kart-v1-Linux-X64-Release")
    check("a setup program when nothing else is offered, never before an archive",
          (pick(asset("windows", "Game-Setup.exe")),
           pick(asset("windows", "Game-Setup.exe"), asset("windows", "Game-win64.zip"))),
          ("Game-Setup.exe", "Game-win64.zip"))
    check("Linux first", pick(asset("windows", "g.zip"), asset("linux", "g.tar.gz")), "g.tar.gz")

    work = tempfile.mkdtemp(dir=ROOT)
    inner = tar_gz({"Game/game": (b"#!/bin/sh\n", 0o755)})
    buf = io.BytesIO()
    import zipfile
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Game.tar.gz", inner)
    arch = os.path.join(work, "Kart-v1-Linux-X64-Release")       # no extension at all
    with open(arch, "wb") as fh:
        fh.write(buf.getvalue())
    out = os.path.join(work, "out")
    d.unpack(arch, out)
    check("a zip around a .tar.gz, named with no extension: unpacked to the program",
          (sorted(os.listdir(out)), os.access(os.path.join(out, "game"), os.X_OK)),
          (["game"], True))

    check("saves the catalog doesn't place: the port is kept to its own folder",
          (d.keeps_own_saves({}), d.keeps_own_saves({"locations": [{"root": "app"}]}),
           d.keeps_own_saves({"locations": [{"root": "config", "path": "X"}]})),
          (True, True, False))
    win = {"slug": "w", "os": "windows", "folder": os.path.join(work, "w"), "files": {}}
    labels = [p[0] for p in d.save_places(win)]
    check("a Windows port the catalog says nothing about: its folder and its own prefix",
          labels[:3], ["app", "win-Roaming", "win-Local"])
    keys = {"win-Roaming/SMB2/smb2_pc_port/memcard.bin", "win-Local/Temp/x.tmp",
            "win-Local/D3DSCache/a/b", "win-Roaming/Microsoft/x", "app/memcard.raw",
            "app/settings.ini"}
    check("what it writes there is its save; Windows' own clutter isn't",
          sorted(d.save_keys(keys, d.save_places(win), win)),
          ["app/memcard.raw", "win-Roaming/SMB2/smb2_pc_port/memcard.bin"])
    rec = {"slug": "l", "os": "linux", "folder": "/ports/l", "program": "game", "saves": {}}
    cmd, env = d.command(rec)
    check("Harbour Masters' ports keep their data in their folder", env.get("SHIP_HOME"),
          "/ports/l")
    check("modes from the tags", (d.modes({"tags": ["split screen"]}),
                                  d.modes({"tags": ["online co-op"]}), d.modes({"tags": []})),
          (["single", "couch"], ["single", "online"], ["single"]))


SAVES = os.path.join(NAS, "saves")
SAVE_PROGRAM = (b"#!/bin/sh\nmkdir -p \"$XDG_DATA_HOME/SaveKart\" saves\n"
                b"printf x >> \"$XDG_DATA_HOME/SaveKart/slot1.sav\"\n"
                b"printf y >> saves/a.sav\necho '{}' > general.json\nexit 0\n")


def real(*args):
    """The expansion with the real Game Library, in the throwaway home."""
    return run([DECOMPS, *args], CACHY_DECOMPS_API=URL, CACHY_THUNDERSTORE=URL,
               CACHY_GAMEBANANA=URL,
               CACHY_GAMES_TOOL=os.path.join(REPO, "bin", "cachy-console-games"),
               CACHY_EMULATOR_PATH="", CACHY_FLATPAK_APPS="", CACHY_DECOMPS_TOOL="")


def test_port_saves():
    print("a port's saves go to the NAS like every other game's")
    os.makedirs(os.path.join(ROOT, "config", "cachy-console"), exist_ok=True)
    with open(os.path.join(ROOT, "config", "cachy-console", "config"), "w") as fh:
        fh.write(f"GAMES_LIBRARY={GAMES}\nGAMES_SAVES={SAVES}\nEMUDECK=off\n")
    os.makedirs(SAVES, exist_ok=True)
    state_dir = os.path.join(ROOT, "state", "cachy-console", "games")
    os.makedirs(state_dir, exist_ok=True)
    with open(os.path.join(state_dir, "library.json"), "w") as fh:
        json.dump({"games": [{"id": "k1", "system": "n64", "title": "Fake Kart",
                              "stem": "Fake Kart (USA)", "root": GAMES,
                              "rel": "n64/Fake Kart (USA).z64", "folder": False,
                              "files": [], "launch": "Fake Kart (USA).z64",
                              "size": len(ROM)}]}, fh)
    kart = port("save-kart", "Fake Kart", hashlib.sha1(ROM).hexdigest(), "SaveKart")
    kart["launcher"]["saves"] = {"locations": [{"root": "data", "path": "SaveKart/*.sav"}]}
    plain = port("plain-kart", "Fake Kart", hashlib.sha1(ROM).hexdigest(), "PlainKart")
    ROUTES["/apps"] = {"items": [kart, plain], "isDone": True, "nextCursor": None}
    release("save-kart", "v1", SAVE_PROGRAM)
    release("plain-kart", "v1", SAVE_PROGRAM)
    r = real("install", "save-kart")
    check("installed with the real library", r.returncode, 0)
    if r.returncode:
        print(r.stdout, r.stderr)
        return
    nas_dir = os.path.join(SAVES, "n64", "SaveKart")
    nas_file = os.path.join(nas_dir, "Alex", "port", "data-SaveKart", "slot1.sav")
    local = os.path.join(ROOT, "data", "SaveKart", "slot1.sav")

    r = real("play", "save-kart", "--player", "Alex")
    check("played", r.returncode, 0)
    check("the save is on the NAS, in Alex's folder for the port",
          open(nas_file).read() if os.path.isfile(nas_file) else None, "x")
    rec = json.load(open(os.path.join(nas_dir, "Alex", "save.json")))
    check("with a version, like every save", (rec["version"], rec["emulator"]), (1, "port"))
    check("only where the catalog says saves are (not its settings)",
          rec["files"], ["data-SaveKart/slot1.sav"])

    # Another device played on: the NAS is newer, so its save comes in first.
    with open(nas_file, "w") as fh:
        fh.write("OTHER")
    rec.update(version=2, base=1, hash="other")
    with open(os.path.join(nas_dir, "Alex", "save.json"), "w") as fh:
        json.dump(rec, fh)
    real("play", "save-kart", "--player", "Alex")
    check("a newer save from another device is played on", open(nas_file).read(), "OTHERx")

    real("play", "save-kart", "--player", "Bea")
    bea = os.path.join(nas_dir, "Bea", "port", "data-SaveKart", "slot1.sav")
    check("another player starts their own save", open(bea).read() if os.path.isfile(bea)
          else None, "x")
    check("and Alex's is untouched", open(nas_file).read(), "OTHERx")

    # The NAS refuses writes: the save waits on this PC, then goes.
    os.chmod(os.path.join(nas_dir, "Alex", "port", "data-SaveKart"), 0o500)
    try:
        r = real("play", "save-kart", "--player", "Alex")
        check("a save that can't reach the NAS waits", ("until the NAS answers" in r.stderr,
                                                        open(nas_file).read()),
              (True, "OTHERx"))
    finally:
        os.chmod(os.path.join(nas_dir, "Alex", "port", "data-SaveKart"), 0o755)
    check("Alex's save is back on this PC for the next go", open(local).read(), "OTHERxx")
    r = real("push-pending")
    check("and is sent once the NAS answers", (r.returncode, open(nas_file).read()),
          (0, "OTHERxx"))
    hist = os.path.join(nas_dir, "Alex", "history")
    check("what it replaced is in the history", os.path.isdir(hist), True)

    real("install", "plain-kart")
    real("play", "plain-kart", "--player", "Alex")
    plain_rec = json.load(open(os.path.join(SAVES, "n64", "PlainKart", "Alex", "save.json")))
    check("a port the catalog says nothing about: what it made in its folder, "
          "not its settings", plain_rec["files"], ["app/saves/a.sav"])

    # Played outside Cachy Console: the save watcher sends it all the same.
    plain_dir = os.path.join(ROOT, "data", "cachy-console", "ports", "PlainKart")
    plain_nas = os.path.join(SAVES, "n64", "PlainKart", "Alex", "port", "app", "saves",
                             "a.sav")
    release("third-kart", "v1", SAVE_PROGRAM)
    third = port("third-kart", "Fake Kart", hashlib.sha1(ROM).hexdigest(), "ThirdKart")
    ROUTES["/apps"] = {"items": [kart, plain, third], "isDone": True, "nextCursor": None}
    real("catalog", "--refresh")
    real("install", "third-kart")
    third_dir = os.path.join(ROOT, "data", "cachy-console", "ports", "ThirdKart")
    r = games_hooks("watch", lambda: (run_port(plain_dir), run_port(third_dir)))
    check("the watcher ran", r.returncode, 0)
    if r.returncode:
        print(r.stdout, r.stderr)
    check("a port played outside Cachy Console: its save reaches the NAS by itself",
          open(plain_nas).read() if os.path.isfile(plain_nas) else None, "yy")
    third_nas = os.path.join(SAVES, "n64", "ThirdKart", "Alex", "port", "app", "saves",
                             "a.sav")
    check("one never played through it goes up as this PC's player",
          open(third_nas).read() if os.path.isfile(third_nas) else None, "y")

    # Another PC moved Alex's save on: brought here ahead of the next game.
    meta = os.path.join(SAVES, "n64", "PlainKart", "Alex", "save.json")
    rec = json.load(open(meta))
    with open(plain_nas, "w") as fh:
        fh.write("FROM THE OTHER PC")
    rec.update(version=rec["version"] + 1, base=rec["version"], hash="elsewhere")
    with open(meta, "w") as fh:
        json.dump(rec, fh)
    r = games_hooks("fetch")
    check("the newest save from another PC is on this one before it's played",
          (r.returncode, open(os.path.join(plain_dir, "saves", "a.sav")).read()),
          (0, "FROM THE OTHER PC"))


MOD_PROGRAM = (b"#!/bin/sh\nmkdir -p saves\nprintf y >> saves/a.sav\n"
               b"ls mods 2>/dev/null | tr '\\n' ' ' > \"$XDG_DATA_HOME/modkart-seen.txt\"\n"
               b"exit 0\n")


def mod_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_port_mods():
    print("mods: only for a game with mods, which has saves of its own")
    speed = mod_zip({"manifest.json": "{}", "icon.png": "png", "speed.nrm": "SPEED"})
    lib = mod_zip({"manifest.json": "{}", "lib.nrm": "LIB"})
    ROUTES["/package/download/Ann/Speed/1.0.0/"] = speed
    ROUTES["/package/download/Ann/Lib/1.0.0/"] = lib
    ROUTES["/c/mod-kart/api/v1/package/"] = [
        {"full_name": "Ann-Speed", "name": "Speed", "owner": "Ann", "rating_score": 3,
         "is_deprecated": False, "has_nsfw_content": False, "categories": [],
         "versions": [{"version_number": "1.0.0", "description": "Faster karts.",
                       "download_url": f"{URL}/package/download/Ann/Speed/1.0.0/",
                       "file_size": len(speed), "downloads": 50, "icon": "",
                       "dependencies": ["Ann-Lib-1.0.0"]}]},
        {"full_name": "Ann-Lib", "name": "Lib", "owner": "Ann", "rating_score": 1,
         "is_deprecated": False, "has_nsfw_content": False, "categories": [],
         "versions": [{"version_number": "1.0.0", "description": "Needed by others.",
                       "download_url": f"{URL}/package/download/Ann/Lib/1.0.0/",
                       "file_size": len(lib), "downloads": 70, "icon": "",
                       "dependencies": []}]},
        {"full_name": "Bad-Old", "name": "Old", "owner": "Bad", "is_deprecated": True,
         "has_nsfw_content": False, "versions": [{"version_number": "1", "dependencies": [],
                                                  "download_url": "", "file_size": 1}]}]
    kart = port("mod-kart", "Fake Kart", hashlib.sha1(ROM).hexdigest(), "ModKart")
    kart["launcher"]["mods"] = {"path": "mods", "sources": [
        {"provider": "thunderstore", "sourceUrl": "https://thunderstore.io/c/mod-kart/"},
        {"provider": "gamebanana", "sourceUrl": "https://gamebanana.com/games/555"}]}
    items = ROUTES["/apps"]["items"]
    ROUTES["/apps"] = {"items": [*items, kart], "isDone": True, "nextCursor": None}
    release("mod-kart", "v1", MOD_PROGRAM)
    real("catalog", "--refresh")
    r = real("install", "mod-kart")
    check("installed", r.returncode, 0)
    if r.returncode:
        print(r.stdout, r.stderr)
        return
    folder = os.path.join(ROOT, "data", "cachy-console", "ports", "ModKart")
    program = open(os.path.join(folder, "game"), "rb").read()
    seen = os.path.join(ROOT, "data", "modkart-seen.txt")
    nas_plain = os.path.join(SAVES, "n64", "ModKart", "Alex", "port", "app", "saves", "a.sav")
    nas_mods = os.path.join(SAVES, "n64", "ModKart (mods)", "Alex", "port", "app", "saves",
                            "a.sav")
    local = os.path.join(folder, "saves", "a.sav")

    def text(path):
        return open(path).read() if os.path.isfile(path) else None

    r = real("mods-find", "mod-kart", "--json")
    found = json.loads(r.stdout or "[]")
    check("Thunderstore's mods for the port, busiest first, none deprecated",
          [m["id"] for m in found], ["Ann-Lib", "Ann-Speed"])
    r = real("mods-add", "mod-kart", "Ann-Speed")
    check("a mod is added", r.returncode, 0)
    if r.returncode:
        print(r.stdout, r.stderr)
    nas_mod_dir = os.path.join(GAMES, "Mods", "n64", "ModKart")
    check("kept on the NAS, with what it needs",
          sorted(os.listdir(nas_mod_dir)) if os.path.isdir(nas_mod_dir) else None,
          ["Ann-Lib", "Ann-Speed", "mods.json"])
    info = json.loads(real("mods", "mod-kart", "--json").stdout or "{}")
    by = {m["id"]: m for m in info.get("mods", [])}
    check("the one picked is on; the one it needs is used for it",
          (by["Ann-Speed"]["on"], by["Ann-Lib"]["on"], by["Ann-Lib"]["needed_by"], info["on"]),
          (True, False, ["Speed"], 2))
    check("nothing is in the port's mods folder yet",
          os.listdir(os.path.join(folder, "mods")) if os.path.isdir(
              os.path.join(folder, "mods")) else [], [])

    real("play", "mod-kart", "--player", "Alex", "--no-mods")
    check("without mods: the port as it came", text(seen), "")
    check("its save is the normal one", text(nas_plain), "y")

    r = real("play", "mod-kart", "--player", "Alex", "--mods", "--mods-start", "fresh")
    check("played with mods", r.returncode, 0)
    if r.returncode:
        print(r.stdout, r.stderr)
    check("with mods: the ones on, and what they need, are in place", text(seen),
          "lib.nrm speed.nrm ")
    check("a game with mods has a save of its own on the NAS", text(nas_mods), "y")
    check("the normal save on the NAS is untouched", text(nas_plain), "y")
    check("and the normal save is back on this PC after", text(local), "y")
    check("the mods folder is empty again", sorted(os.listdir(os.path.join(folder, "mods")))
          if os.path.isdir(os.path.join(folder, "mods")) else [], [])
    check("the port's own files never change", open(os.path.join(folder, "game"), "rb").read(),
          program)

    real("play", "mod-kart", "--player", "Alex", "--no-mods")
    check("back without mods: the normal save goes on", (text(nas_plain), text(seen)),
          ("yy", ""))
    check("and the modded save is untouched", text(nas_mods), "y")
    real("play", "mod-kart", "--player", "Alex", "--mods")
    check("with mods again: the modded save goes on", (text(nas_mods), text(nas_plain)),
          ("yy", "yy"))
    r = real("play", "mod-kart", "--player", "Alex")
    check("played the way it was last played (with mods)", text(nas_mods), "yyy")

    real("play", "mod-kart", "--player", "Bea", "--no-mods")
    r = real("play", "mod-kart", "--player", "Bea", "--mods", "--mods-start", "copy")
    bea_mods = os.path.join(SAVES, "n64", "ModKart (mods)", "Bea", "port", "app", "saves",
                            "a.sav")
    bea_plain = os.path.join(SAVES, "n64", "ModKart", "Bea", "port", "app", "saves", "a.sav")
    check("a first game with mods can start from a copy of the normal save",
          (text(bea_mods), text(bea_plain)), ("yy", "y"))
    r = real("mods-save", "mod-kart", "--player", "Cat", "--json")
    check("someone who never played with mods has no modded save",
          json.loads(r.stdout or "{}").get("exists"), False)

    # A crash mid-swap: the marker says what was half done; it is finished.
    slot = os.path.join(ROOT, "state", "cachy-console", "decomps", "slots", "mod-kart")
    os.makedirs(os.path.join(slot, "plain", "app", "saves"), exist_ok=True)
    with open(os.path.join(slot, "plain", "app", "saves", "a.sav"), "w") as fh:
        fh.write("PLAIN")
    os.unlink(local)
    with open(os.path.join(slot, "in-place"), "w") as fh:
        fh.write("plain:in\n")
    real("push-pending")
    check("a swap a crash left half done is finished", (text(local), text(
        os.path.join(slot, "in-place")).strip()), ("PLAIN", "plain"))
    with open(local, "w") as fh:
        fh.write("y")                    # as it was

    with open(os.path.join(folder, "mods", "hand.nrm") if os.path.isdir(
            os.path.join(folder, "mods")) else os.path.join(ROOT, "nope"), "w") as fh:
        fh.write("HAND")
    real("play", "mod-kart", "--player", "Alex", "--no-mods")
    info = json.loads(real("mods", "mod-kart", "--json").stdout or "{}")
    by = {m["id"]: m for m in info.get("mods", [])}
    check("a mod put in the port's folder by hand doesn't load without mods", text(seen), "")
    check("it is kept, on the NAS, as a mod to switch on",
          ("added-by-hand" in by, os.path.isfile(os.path.join(nas_mod_dir, "added-by-hand",
                                                              "hand.nrm"))), (True, True))
    real("mods-off", "mod-kart", "Ann-Speed")
    r = real("play", "mod-kart", "--player", "Alex", "--mods")
    check("with every mod off, it plays as it came", ("No mods" in r.stdout, text(seen)),
          (True, ""))

    # A newer version on Thunderstore: found, updated on the NAS, still off.
    speed2 = mod_zip({"manifest.json": "{}", "speed.nrm": "SPEED2"})
    ROUTES["/package/download/Ann/Speed/1.1.0/"] = speed2
    listing = ROUTES["/c/mod-kart/api/v1/package/"]
    listing[0]["versions"].insert(0, {**listing[0]["versions"][0], "version_number": "1.1.0",
                                      "file_size": len(speed2), "download_url":
                                      f"{URL}/package/download/Ann/Speed/1.1.0/"})
    real("mods-find", "mod-kart", "--refresh")
    store = json.loads(real("mods-store", "--json").stdout or "[]")
    row = next((x for x in store if x["slug"] == "mod-kart"), {})
    check("the Mods tab: the game, its mods, and that one is newer",
          (row.get("added"), row.get("updates")), (3, 1))
    r = real("mods-update")
    info = json.loads(real("mods", "mod-kart", "--json").stdout or "{}")
    by = {m["id"]: m for m in info.get("mods", [])}
    check("updated to the newest version, on the NAS",
          (r.returncode, by["Ann-Speed"]["version"],
           os.path.isfile(os.path.join(nas_mod_dir, "Ann-Speed", "Ann-Speed-1.1.0.zip")),
           os.path.isfile(os.path.join(nas_mod_dir, "Ann-Speed", "Ann-Speed-1.0.0.zip"))),
          (0, "1.1.0", True, False))
    check("and switched on or off as it was", by["Ann-Speed"]["on"], False)
    real("mods-on", "mod-kart", "Ann-Speed")
    real("play", "mod-kart", "--player", "Alex", "--mods")
    placed = os.path.join(ROOT, "data", "cachy-console", "mods", "mod-kart", "Ann-Speed",
                          "speed.nrm")
    check("the new version is the one played", text(placed), "SPEED2")
    check("nothing newer is left", real("mods-update").stdout.strip(),
          "Every mod is up to date.")


def test_port_gamebanana():
    print("mods for a port from GameBanana too: checked, unwrapped, updated")
    folder = os.path.join(ROOT, "data", "cachy-console", "ports", "ModKart")
    seen = os.path.join(ROOT, "data", "modkart-seen.txt")
    nas_mod_dir = os.path.join(GAMES, "Mods", "n64", "ModKart")
    v1 = mod_zip({"Retro Karts/retro.nrm": "RETRO1", "Retro Karts/readme.txt": "hi"})
    hd1 = mod_zip({"Retro Karts HD/retro.nrm": "HD1"})
    notes = mod_zip({"readme.txt": "only words"})
    files = {1: ("retro-v1.zip", v1), 2: ("retro-hd-v1.zip", hd1), 9: ("notes.zip", notes)}
    when = {"updated": 100}

    def file_rec(fid):
        name, data = files[fid]
        ROUTES[f"/dl/{fid}"] = data
        return {"_idRow": fid, "_sFile": name, "_nFilesize": len(data),
                "_sDownloadUrl": f"{URL}/dl/{fid}", "_tsDateAdded": fid,
                "_sMd5Checksum": hashlib.md5(data).hexdigest(), "_sAvResult": "clean"}
    ROUTES["/apiv11/Mod/Index"] = lambda: {"_aMetadata": {"_bIsComplete": True}, "_aRecords": [
        {"_idRow": 901, "_sName": "Retro Karts", "_bHasFiles": True, "_sVersion": "1.0",
         "_tsDateUpdated": when["updated"], "_aSubmitter": {"_sName": "Bo"},
         "_aRootCategory": {"_sName": "Skins"}},
        {"_idRow": 902, "_sName": "Notes Only", "_bHasFiles": True, "_tsDateUpdated": 1},
        {"_idRow": 903, "_sName": "Rated", "_bHasFiles": True, "_bHasContentRatings": True}]}
    ROUTES["/apiv11/Mod/901"] = lambda: {
        "_sName": "Retro Karts", "_sVersion": "1.0", "_tsDateUpdated": when["updated"],
        "_aSubmitter": {"_sName": "Bo"},
        "_aFiles": [file_rec(f) for f in sorted(files) if f != 9 and f in when.get(
            "files", (1, 2))]}
    ROUTES["/apiv11/Mod/902"] = lambda: {"_sName": "Notes Only", "_aFiles": [file_rec(9)]}

    found = json.loads(real("mods-find", "mod-kart", "--refresh", "--json").stdout or "[]")
    check("Thunderstore's and GameBanana's mods together, none with content ratings",
          sorted(m["id"] for m in found), ["Ann-Lib", "Ann-Speed", "gb-901", "gb-902"])
    rows = json.loads(real("mods-files", "mod-kart", "gb-901", "--json").stdout or "[]")
    check("a mod with several files lists them", [f["file"] for f in rows],
          ["retro-hd-v1.zip", "retro-v1.zip"])
    r = real("mods-add", "mod-kart", "gb-901", "1")
    check("the file picked is added", r.returncode, 0)
    if r.returncode:
        print(r.stdout, r.stderr)
    check("kept on the NAS", os.path.isfile(os.path.join(nas_mod_dir, "gb-901", "retro-v1.zip")),
          True)
    r = real("mods-add", "mod-kart", "gb-902")
    check("one with nothing but notes is refused, nothing kept",
          (r.returncode != 0, os.path.exists(os.path.join(nas_mod_dir, "gb-902",
                                                          "notes.zip"))), (True, False))
    real("mods-off", "mod-kart", "Ann-Speed")
    real("play", "mod-kart", "--player", "Alex", "--mods")
    check("played with it: its wrapper folder taken away, as the port loads mods",
          open(seen).read(), "retro.nrm ")
    check("the mods folder is empty again", sorted(os.listdir(os.path.join(folder, "mods"))),
          [])
    when.update(updated=200, files=(3, 4))
    files[3] = ("retro-v2.zip", mod_zip({"Retro Karts/retro.nrm": "RETRO2"}))
    files[4] = ("retro-hd-v2.zip", mod_zip({"Retro Karts HD/retro.nrm": "HD2"}))
    store = json.loads(real("mods-store", "--json").stdout or "[]")
    real("mods-find", "mod-kart", "--refresh")
    store = json.loads(real("mods-store", "--json").stdout or "[]")
    row = next((x for x in store if x["slug"] == "mod-kart"), {})
    check("an update on GameBanana is found", (row.get("updates"), row.get("stores")),
          (1, ["Thunderstore", "GameBanana"]))
    real("mods-update", "mod-kart")
    real("play", "mod-kart", "--player", "Alex", "--mods")
    local = os.path.join(ROOT, "data", "cachy-console", "mods", "mod-kart", "gb-901",
                         "retro.nrm")
    check("updated to the new version of the same file (not the HD one), still on",
          (open(local).read() if os.path.isfile(local) else None,
           os.listdir(os.path.join(nas_mod_dir, "gb-901"))), ("RETRO2", ["retro-v2.zip"]))


def test_port_mods_safety():
    print("mods for a port: nothing goes wrong when things go wrong")
    folder = os.path.join(ROOT, "data", "cachy-console", "ports", "ModKart")
    seen = os.path.join(ROOT, "data", "modkart-seen.txt")
    local = os.path.join(folder, "saves", "a.sav")
    mods_dir = os.path.join(folder, "mods")
    nas_mod_dir = os.path.join(GAMES, "Mods", "n64", "ModKart")
    marker = os.path.join(ROOT, "state", "cachy-console", "decomps", "slots", "mod-kart",
                          "in-place")

    def text(path):
        return open(path).read() if os.path.isfile(path) else None

    def write(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(data)

    real("play", "mod-kart", "--player", "Alex", "--no-mods")
    save_before = text(local)

    # Already open (started some other way, or the Game Library closed under it):
    # Play again changes nothing under the running game.
    write(os.path.join(mods_dir, "running.nrm"), "IN USE")
    with open(os.path.join(mods_dir, ".cachy-console-mods.json"), "w") as fh:
        json.dump({"placed": ["running.nrm"]}, fh)
    hold = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                             os.path.join(folder, "game")])
    try:
        write(seen, "untouched")
        r = real("play", "mod-kart", "--player", "Alex", "--mods")
        check("Play while it is already open is refused",
              (r.returncode != 0, "already open" in r.stderr + r.stdout), (True, True))
        check("and nothing is taken from under the running game",
              (text(os.path.join(mods_dir, "running.nrm")), text(local), text(seen)),
              ("IN USE", save_before, "untouched"))
        r = real("push-pending")
        check("the save watcher keeps off it too", text(os.path.join(mods_dir, "running.nrm")),
              "IN USE")
    finally:
        hold.kill()
        hold.wait()
    real("play", "mod-kart", "--player", "Alex", "--no-mods")
    check("once it has closed, what it left is put right",
          os.path.exists(os.path.join(mods_dir, "running.nrm")), False)
    save_before = text(local)

    # A mod's file on the NAS changed: the game with mods doesn't start at all.
    zpath = os.path.join(nas_mod_dir, "gb-901", "retro-v2.zip")
    good = open(zpath, "rb").read()
    shutil.rmtree(os.path.join(ROOT, "data", "cachy-console", "mods", "mod-kart", "gb-901"))
    with open(zpath, "ab") as fh:
        fh.write(b"tampered")
    try:
        write(seen, "untouched")
        r = real("play", "mod-kart", "--player", "Alex", "--mods")
        check("a mod that can't be put in place: the game isn't started",
              (r.returncode != 0, text(seen)), (True, "untouched"))
        check("and says why", "mods couldn't be put in place" in r.stderr + r.stdout, True)
        check("the normal save is back in place, the swap undone",
              (text(local), text(marker).strip()), (save_before, "plain"))
        check("the mods folder is empty", [f for f in os.listdir(mods_dir)], [])
    finally:
        with open(zpath, "wb") as fh:
            fh.write(good)

    # A file the port itself ships in its mods folder is never taken away.
    installed = os.path.join(ROOT, "state", "cachy-console", "decomps", "installed.json")
    recs = json.load(open(installed))
    recs["mod-kart"].setdefault("files", {})["mods/shipped.nrm"] = [7, 0]
    with open(installed, "w") as fh:
        json.dump(recs, fh)
    write(os.path.join(mods_dir, "shipped.nrm"), "SHIPPED")
    write(os.path.join(nas_mod_dir, "shipped.nrm"), "A MOD OF THE SAME NAME")
    real("mods", "mod-kart")
    real("mods-on", "mod-kart", "shipped.nrm")
    real("play", "mod-kart", "--player", "Alex", "--mods")
    check("a mod named like a file the port ships: the port's own file stays",
          text(os.path.join(mods_dir, "shipped.nrm")), "SHIPPED")
    real("mods-off", "mod-kart", "shipped.nrm")

    # "Added by hand" is someone's own: never deleted, new files reach the NAS.
    hand = os.path.join(ROOT, "data", "cachy-console", "mods", "mod-kart", "added-by-hand")
    write(os.path.join(hand, "only-here.nrm"), "MINE")
    real("mods-on", "mod-kart", "added-by-hand")
    real("play", "mod-kart", "--player", "Alex", "--mods")
    check("a file added by hand on this PC alone is played",
          "only-here.nrm" in (text(seen) or ""), True)
    check("and copied to the NAS, so every PC has it",
          text(os.path.join(nas_mod_dir, "added-by-hand", "only-here.nrm")), "MINE")
    real("mods-remove", "mod-kart", "added-by-hand")
    check("removing it only switches it off; the files stay",
          (text(os.path.join(hand, "only-here.nrm")),
           text(os.path.join(nas_mod_dir, "added-by-hand", "only-here.nrm"))),
          ("MINE", "MINE"))

    # The NAS away and the save on this PC someone else's: never played on.
    real("play", "mod-kart", "--player", "Alex", "--no-mods")
    alex_save = text(local)
    os.rename(SAVES, SAVES + ".away")
    try:
        write(seen, "untouched")
        r = real("play", "mod-kart", "--player", "Bea", "--no-mods")
        check("with the NAS away, Bea's save isn't replaced by a new one, nor Alex's used",
              (r.returncode != 0, text(local), text(seen)), (True, alex_save, "untouched"))
        check("and nothing is written where the NAS should be", os.path.exists(SAVES), False)
    finally:
        if os.path.isdir(SAVES):
            shutil.rmtree(SAVES)
        os.rename(SAVES + ".away", SAVES)


def run_port(folder):
    subprocess.run(["sh", os.path.join(folder, "game")], cwd=folder, check=True,
                   env={**os.environ, "HOME": ROOT, "XDG_DATA_HOME": os.path.join(ROOT, "data")},
                   capture_output=True)


HOOKS = """
import importlib.machinery, importlib.util, json, sys
loader = importlib.machinery.SourceFileLoader("g", sys.argv[1])
g = importlib.util.module_from_spec(importlib.util.spec_from_loader("g", loader))
loader.exec_module(g)
if sys.argv[2] == "watch":
    memory = {}
    g.watch_saves_once(memory, 1000)
    print("RUN", flush=True)
    sys.stdin.readline()
    g.watch_saves_once(memory, 1010)
    print(g.watch_saves_once(memory, 1011 + g.SAVE_SETTLE))
else:
    print(g.fetch_ahead())
"""


def games_hooks(what, between=None):
    """The Game Library's save watcher or fetch-ahead, in the throwaway home."""
    script = os.path.join(ROOT, "hooks.py")
    with open(script, "w") as fh:
        fh.write(HOOKS)
    env = base_env(CACHY_DECOMPS_API=URL,
                   CACHY_GAMES_TOOL=os.path.join(REPO, "bin", "cachy-console-games"),
                   CACHY_DECOMPS_TOOL=DECOMPS, CACHY_EMULATOR_PATH="", CACHY_FLATPAK_APPS="")
    proc = subprocess.Popen([sys.executable, script, os.path.join(REPO, "bin",
                                                                   "cachy-console-games"),
                             what], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    if between:
        line = proc.stdout.readline()
        if line.strip() == "RUN":
            between()
        else:
            print("  hooks said:", line, proc.stderr.read()[-2000:])
        try:
            proc.stdin.write("\n")
            proc.stdin.flush()
        except BrokenPipeError:
            pass
    out, err = proc.communicate(timeout=120)
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)


for test in (test_add_from_checkout, test_add_from_github, test_decomps,
             test_builds_and_unpacking, test_port_saves, test_port_mods,
             test_port_gamebanana, test_port_mods_safety, test_port_wrong_version,
             test_packed_discs, test_torch_port_rom):
    try:
        test()
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        FAILURES.append(f"{test.__name__}: {exc}")

server.shutdown()
shutil.rmtree(ROOT, ignore_errors=True)
if FAILURES:
    print(f"\n{len(FAILURES)} failure(s):")
    for f in FAILURES:
        print("  -", f)
    sys.exit(1)
print("\nAll expansion tests passed.")

#!/usr/bin/env python3
"""`cachy-console update`, against a throwaway origin and release feed.

What has to hold: it never moves someone's working copy (another branch, or
local changes), it never runs while console mode is up, a package install is
pointed at its package manager, and a plain copy of main is fast-forwarded to
the release tag and installed. The fake origin's install.sh only leaves a
mark, so nothing is installed for real and no network is used.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
WRAPPER = os.path.join(ROOT, "bin", "cachy-console")

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    os.chmod(path, mode)


tmp = tempfile.mkdtemp(prefix="cc-update-")
try:
    home = os.path.join(tmp, "home")
    os.makedirs(home)
    env_git = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
               "GIT_CONFIG_GLOBAL": os.path.join(tmp, "gitconfig")}
    os.environ.update(env_git)
    write(os.path.join(tmp, "gitconfig"), "[init]\n\tdefaultBranch = main\n")

    # Upstream: 0.1.0, then a 0.2.0 commit tagged v0.2.0.
    up = os.path.join(tmp, "upstream")
    os.makedirs(up)
    git(up, "init", "-q")
    write(os.path.join(up, "VERSION"), "0.1.0\n")
    write(os.path.join(up, "install.sh"),
          "#!/bin/sh\n[ \"$1\" = --update ] && "
          "cat \"$(dirname \"$0\")/VERSION\" > \"$HOME/installed\"\n",
          0o755)
    git(up, "add", "-A")
    git(up, "commit", "-qm", "0.1.0")
    write(os.path.join(up, "VERSION"), "0.2.0\n")
    git(up, "commit", "-qam", "0.2.0")
    git(up, "tag", "v0.2.0")
    git(up, "reset", "-q", "--hard", "HEAD~1")  # main itself stays behind the tag

    src = os.path.join(tmp, "src")
    subprocess.run(["git", "clone", "-q", up, src], check=True)

    # The install: this cachy-console with stub helpers beside it, no VERSION
    # or .git near it, and lib files saying where it came from.
    bindir = os.path.join(tmp, "inst", "bin")
    lib = os.path.join(tmp, "inst", "lib")
    os.makedirs(bindir)
    shutil.copy(WRAPPER, os.path.join(bindir, "cachy-console"))
    write(os.path.join(bindir, "cachy-console-display"), "#!/bin/sh\nexit 0\n", 0o755)
    running_flag = os.path.join(tmp, "running")
    write(os.path.join(bindir, "cachy-console-exit"),
          f"#!/bin/sh\n[ -e '{running_flag}' ]\n", 0o755)
    write(os.path.join(lib, "version"), "0.1.0+r1.abc\n")
    write(os.path.join(lib, "source"), src + "\n")
    feed = os.path.join(tmp, "latest.json")

    def update(*args, tag="v0.2.0"):
        if tag is None:
            url = "file://" + os.path.join(tmp, "no-such-file")
        else:
            write(feed, json.dumps({"tag_name": tag}))
            url = "file://" + feed
        env = {k: v for k, v in os.environ.items() if not k.startswith("CACHY_CONSOLE")}
        env.update(HOME=home, XDG_CONFIG_HOME=os.path.join(home, ".config"),
                   CACHY_CONSOLE_LIB=lib, CACHY_CONSOLE_RELEASES_URL=url,
                   PATH="/usr/bin:/bin")
        res = subprocess.run([sys.executable, os.path.join(bindir, "cachy-console"),
                              "update", *args], env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=120)
        return res.returncode, res.stdout + res.stderr

    installed = os.path.join(home, "installed")

    print("checking:")
    rc, out = update("--json")
    info = json.loads(out)
    check("a newer release is noticed", (info["latest"], info["newer"]), ("0.2.0", True))
    rc, out = update("--json", tag="v0.1.0")
    check("the same version is not news", json.loads(out)["newer"], False)
    rc, out = update("--check", tag=None)
    check("an unreachable feed is an error, not 'up to date'",
          (rc, "could not reach GitHub" in out), (1, True))
    rc, out = update("--check")
    check("--check only looks", (rc, git(src, "describe", "--tags", "--always")
                                 != "v0.2.0"), (0, True))

    print()
    print("leaving working copies alone:")
    git(src, "checkout", "-qb", "my-branch")
    rc, out = update()
    check("a checkout on another branch is not touched",
          (rc, "not main" in out, os.path.exists(installed)), (1, True, False))
    git(src, "checkout", "-q", "main")
    write(os.path.join(src, "VERSION"), "0.1.0-mine\n")
    rc, out = update()
    check("nor one with changes of its own",
          (rc, "changes of its own" in out, os.path.exists(installed)),
          (1, True, False))
    git(src, "checkout", "-q", "--", "VERSION")

    print()
    print("not while playing:")
    write(running_flag, "")
    rc, out = update()
    check("console mode running: asks to leave it first",
          (rc, "Leave console mode first" in out), (1, True))
    os.remove(running_flag)

    print()
    print("updating:")
    rc, out = update()
    check("main is fast-forwarded to the tag and installed",
          (rc, git(src, "describe", "--tags"), open(installed).read().strip()
           if os.path.exists(installed) else ""),
          (0, "v0.2.0", "0.2.0"))
    check("and stays on main, so the next update can do it again",
          git(src, "rev-parse", "--abbrev-ref", "HEAD"), "main")

    print()
    print("install.sh with nobody to answer it:")
    # The real one, with nothing it needs on PATH: its first question must be
    # answered no by itself, not hang or die on a read from nowhere.
    tools = os.path.join(tmp, "tools")
    os.makedirs(tools)
    for c in ("bash", "sh", "cat", "sed", "grep", "dirname", "printf", "mkdir"):
        found = shutil.which(c)
        if found:
            os.symlink(found, os.path.join(tools, c))
    res = subprocess.run(["bash", os.path.join(ROOT, "install.sh"), "--update"],
                         env={"HOME": home, "PATH": tools}, stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, timeout=60)
    check("install.sh --update answers its own questions and stops cleanly",
          (res.returncode, "no terminal to ask in" in res.stdout), (1, True))

    print()
    print("tools/release.sh, dry runs only:")
    origin = os.path.join(tmp, "origin.git")
    subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
    work = os.path.join(tmp, "work")
    os.makedirs(os.path.join(work, "tools"))
    os.makedirs(os.path.join(work, "packaging", "cachyos"))
    shutil.copy(os.path.join(ROOT, "tools", "release.sh"), os.path.join(work, "tools"))
    write(os.path.join(work, "VERSION"), "0.1.0\n")
    write(os.path.join(work, "packaging", "cachyos", "PKGBUILD"), "pkgver=0.1.0\npkgrel=1\n")
    git(work, "init", "-q")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "first")
    git(work, "remote", "add", "origin", origin)
    git(work, "push", "-q", "origin", "main")
    git(work, "tag", "-a", "v0.1.0", "-m", "0.1.0")
    git(work, "push", "-q", "origin", "v0.1.0")
    git(work, "checkout", "-qb", "dev")
    write(os.path.join(work, "feature"), "x\n")
    git(work, "add", "feature")
    git(work, "commit", "-qm", "A new feature")
    git(work, "push", "-q", "origin", "dev")

    def release(*args):
        res = subprocess.run(["bash", os.path.join(work, "tools", "release.sh"), *args],
                             capture_output=True, text=True, timeout=60)
        return res.returncode, res.stdout + res.stderr

    rc, out = release("0.2.0", "--dry-run")
    check("a dry run lists the commits since the last release, and changes nothing",
          (rc, "- A new feature" in out, git(work, "tag", "-l", "v0.2.0"),
           open(os.path.join(work, "VERSION")).read().strip()),
          (0, True, "", "0.1.0"))
    rc, out = release("0.0.9", "--dry-run")
    check("an older version is refused", (rc, "not newer" in out), (1, True))
    rc, out = release("0.1.0", "--dry-run")
    check("so is the same one", rc, 1)
    rc, out = release("two", "--dry-run")
    check("and anything that is not X.Y.Z", (rc, "usage" in out), (1, True))
    write(os.path.join(work, "feature"), "y\n")
    git(work, "commit", "-qam", "Not pushed yet")
    rc, out = release("0.2.0", "--dry-run")
    check("unpushed work is refused", (rc, "push dev first" in out), (1, True))
    git(work, "checkout", "-q", "main")
    rc, out = release("0.2.0", "--dry-run")
    check("and so is running it on main", (rc, "not main" in out), (1, True))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
if FAILURES:
    print(f"{len(FAILURES)} failure(s)")
    sys.exit(1)
print("all update tests passed")

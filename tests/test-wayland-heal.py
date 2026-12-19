#!/usr/bin/env python3
"""A WAYLAND_DISPLAY naming a dead compositor is swapped for the live one, in
both the launcher and the watcher; one that works is never touched."""

import importlib.machinery
import importlib.util
import os
import shutil
import socket
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"        got  = {got!r}")
        print(f"        want = {want!r}")
        FAILURES.append(label)


def load(name):
    path = os.path.join(HERE, "..", "bin", name)
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    saved = sys.argv
    sys.argv = [path]
    try:
        loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


def listen(path):
    s = socket.socket(socket.AF_UNIX)
    s.bind(path)
    return s


for script in ("cachy-console", "cachy-console-watch"):
    heal = load(script).heal_wayland_display
    print(script)
    runtime = tempfile.mkdtemp()
    live = listen(os.path.join(runtime, "wayland-1"))
    open(os.path.join(runtime, "wayland-1.lock"), "w").close()

    env = {"WAYLAND_DISPLAY": "wayland-test"}
    check("a dead name is swapped for the one live compositor",
          (heal(env, runtime), env["WAYLAND_DISPLAY"]), ("wayland-1", "wayland-1"))
    env = {"WAYLAND_DISPLAY": "wayland-1"}
    check("a working name is never touched", (heal(env, runtime), env["WAYLAND_DISPLAY"]),
          ("", "wayland-1"))
    env = {}
    check("no Wayland at all (an X11 desktop) stays that way", (heal(env, runtime), env), ("", {}))
    open(os.path.join(runtime, "wayland-9"), "w").close()
    env = {"WAYLAND_DISPLAY": "wayland-test"}
    check("a plain file called wayland-9 is not a compositor",
          (heal(env, runtime), env["WAYLAND_DISPLAY"]), ("wayland-1", "wayland-1"))
    second = listen(os.path.join(runtime, "wayland-2"))
    env = {"WAYLAND_DISPLAY": "wayland-test"}
    check("with two live compositors it does not guess",
          (heal(env, runtime), env["WAYLAND_DISPLAY"]), ("", "wayland-test"))
    live.close()
    second.close()
    shutil.rmtree(runtime)
    print()

if FAILURES:
    print(f"{len(FAILURES)} failure(s)")
    sys.exit(1)
print("all Wayland repair tests passed")

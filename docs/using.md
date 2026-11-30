# Using cachy-console

[← Back to the README](../README.md)

Everyday use beyond the double press: getting back to the desktop, voice chat and music tiles, the trackpad, and what happens at each step.

```bash
cachy-console            # start console mode
cachy-console exit       # back to the desktop
cachy-console status     # check everything, and show what would run
cachy-console displays   # list displays, their modes, and gamescope's indices
cachy-console decky      # Decky Loader in console mode: whether it is in, and how
cachy-console settings   # pick the display (saved until you change it)
cachy-console setup      # same, from a terminal
```

Or press the Steam, PlayStation, Xbox or Home button twice on a controller,
which is the point.

## Getting out again

From the Power menu, pick **Switch to Desktop**. Console mode starts Steam as a
SteamOS client (`-steamos3`), so that button runs our `steamos-session-select`
and closes the session the same way the old exit tile did. Steam still hides
**Exit Steam** and **Exit Big Picture** whenever it sees gamescope — those items
are meant for a desktop client, not a session compositor — which is why the
working item is Switch to Desktop.

The helper is kept off your ordinary `PATH`. Only the Steam we start sees it, so
a real CachyOS gamescope login session keeps its own Switch to Desktop.

From a terminal the same leave path is `cachy-console exit`. An older
"Exit Console Mode" library tile is removed the next time Steam is not
holding `shortcuts.vdf`.

Leaving asks Steam to close itself rather than signalling gamescope. Steam is
gamescope's primary child, so the session follows it out, which takes a couple of
seconds instead of the ten that signalling took — gamescope ignores `SIGTERM`, so
it had to be killed once the grace period ran out, and Steam came back up
convinced it had crashed. Signals are still the fallback for a Steam that will
not answer, which is mostly a Steam with a game still running.

If there is no session to leave, it closes Big Picture instead. That happens when
Big Picture is open on the desktop rather than in gamescope — the Steam button
does not launch anything, it asks the client that is already running to switch to
Big Picture, so with the watcher stopped you get Big Picture on whichever screen
the desktop client chose. Answering "console mode is not running" used to leave
you in Big Picture with no way out.

Either way you get your ordinary Steam back with it, minimised to the tray, so
the next double press on the Steam button opens console mode again without your
having to go and start Steam first. Turn that off with `RESTART_STEAM=off`.

If Steam is running, `cachy-console shortcut` queues the entry and writes it
the next time Steam is not — the watcher flushes that queue, and so does
leaving console mode. You can still pass `--force` to write immediately, which
Steam will discard when it exits. `cachy-console shortcut --queue-defaults`
queues Discord and Spotify, and removes an older Exit Console Mode tile.

## Voice chat

**Big Picture appears on the desktop for a moment before console mode opens, and
that is the trigger rather than a fault.** The Steam button does not launch
anything: it flips the *already running* desktop client into Big Picture, on
whichever screen that window was on. That window appearing is the only signal
there is, so console mode cannot be started before it exists. What used to happen
next was the annoying part — the window sat on the wrong monitor for as long as
Steam took to quit, which looked like console mode had opened on the wrong screen
and moved over some seconds later. Steam is now asked to leave Big Picture first,
which clears that screen in about a second, and only then asked to quit.

The wait after that is Steam starting up again inside gamescope, and there is no
way around it: gamescope cannot adopt a window from another compositor, so Steam
has to be relaunched as its child. What there *is* a way around is waiting for
the old client to finish quitting before anything appears. gamescope is started
straight away, with a small launcher as its child in place of Steam; the
launcher waits for the desktop client to exit and then starts the new one. So
the chosen screen goes black and belongs to console mode within a couple of
seconds of the press, and Steam's own shutdown (often ten seconds or more)
happens behind it instead of in front of it. Before this, the whole chain was
serial and took about 25 seconds.

The watcher also looks for the Big Picture window five times a second instead of
twice, reading window properties straight from the X server rather than running
`xprop` for each one, which is about thirty times cheaper per look. Scanning
`/proc` for a hand-started session stays at once a second, and while a game runs
it slows to twice a second, since nothing there needs a quick answer.

That was thirty seconds longer until the relaunch lock stopped leaking. The lock
exists so that two things racing to put the desktop client back cannot start two
clients, and it is held on a file descriptor — which a child inherits, so the
Steam client it started carried it for as long as Steam ran. The next start waits
on that lock before touching Steam, and so waited out its whole timeout every
time, in silence, with Big Picture sitting on whichever screen it had opened on
for the duration. It now says when it waits, and the client no longer takes the
lock with it.

**The Discord already open on your desktop cannot be moved into console mode.**
A window belongs to the compositor its client connected to, and gamescope is a
separate nested one — the same reason Big Picture has to be relaunched rather
than moved. So it is one Discord at a time, which follows you in and out:

```bash
cachy-console shortcut --name Discord --exe /usr/bin/discord   # Steam closed
```

Spotify works the same way, with two extra options:

```bash
cachy-console shortcut --name Spotify --exe /usr/bin/spotify-launcher \
    --process spotify --color 121212                           # Steam closed
```

`--process spotify` because the tile runs `spotify-launcher`, which becomes a
program called `spotify`. Nothing about the launcher's name says so, and without
being told the wrapper would not recognise a Spotify already open on the desktop:
the tile's copy would hand off to it and exit. `--color 121212` puts the tile on
Spotify's own near-black instead of the icon's green, which on a green backdrop
is a green circle on green. Spotify also ignores `SIGTERM`, `SIGINT` and `SIGHUP`
alike, so a signal only ever ends it with a kill 15 seconds later; the wrapper
asks any MPRIS media player belonging to the app to quit over D-Bus first, which
Spotify does in about a second. `Spotify` is in `AUDIO_NEVER_MUTE` and
`MOUSE_LAYOUT_APPS` by default, so music keeps playing while a game has focus
and the trackpad is a mouse over it.

The tile launches through `cachy-console-app`, which handles the two things a
desktop application needs before it behaves like a library entry.

It quits the copy running on your desktop first. Discord keeps a
single-instance lock, so a second copy hands its arguments to the first one,
prints "Quitting secondary instance" and exits about a second later — Steam
sees the process it started exit almost immediately and puts the tile back to
"Play", while the window it raised is on the desktop, behind console mode. The
tile looks like it failed to start. You do not have to remember to quit Discord
before switching any more; it is quit for you, with the signal it treats as a
clean shutdown.

And it quits Discord for real when you close the window. Discord's close button
does not quit it: unless you turn `MINIMIZE_TO_TRAY` off, which is on by
default, it hides the window and keeps running. Console mode has no tray, so
the window would be gone for good while Steam still showed the tile running
with a Stop button — and the hidden copy would still hold the lock, so the next
launch would fail in the way described above and stay broken until you found a
process with no window and killed it. Instead, the wrapper watches the windows
gamescope reports as focusable, and once Discord has shown one and then has
none left, it quits it. Steam sees the exit, the tile goes back to "Play", and
Big Picture has the screen again.

It also corrects two things in the environment Steam hands a tile. Both stop a
desktop application dead, and both look the same from the couch: you press the
tile and nothing appears.

Steam preloads its in-game overlay into everything it launches, and the library
does not survive Electron starting up. Discord's zygote segfaults inside it while
the dynamic linker is still initialising it, and with no zygote there is never a
renderer, so no window is ever created — Discord is left running with no window
on any display, holding its lock, and the next launch only hands off to that copy
and exits. Turning the overlay off on the shortcut is not enough: `AllowOverlay
= 0` disables the overlay's UI and Steam goes on preloading the library anyway.
So it comes out of `LD_PRELOAD` here. Anything else you have put there is left
alone, and the same applies to the `xprop` calls behind the window watch above,
which died in it on the way out of every call.

And it pins the application to gamescope's X11 display. Console mode unsets
`WAYLAND_DISPLAY`, which reads like a safeguard but is not one: a Wayland client
with no `WAYLAND_DISPLAY` does not settle for X11, it connects to `wayland-0` in
`XDG_RUNTIME_DIR`, which is your desktop's compositor. That is how Discord came
up as a window on the desktop, on whichever screen the desktop chose, while
console mode showed Big Picture with nothing else in it. `XDG_SESSION_TYPE` is
what Chromium reads to choose a platform, and the session it inherits says
wayland, so the wrapper sets it to `x11` alongside Electron's own platform hint.
The window then lands in the session, where gamescope lists it as focusable and
the task switcher can reach it.

This applies to any tile you add this way, not just Discord. Pass `--no-wrap`
to launch a program directly, and `--keep-running` in the launch options for
something that is meant to live in a tray.

Adding the entry also gives the tile its picture. A shortcut Steam has no artwork
for is drawn as a grey placeholder with the name printed across it, which from
a sofa is barely distinguishable from the entry beside it. `cachy-console-art`
finds the program's installed icon under `/usr/share/icons`, takes the
background colour from the icon itself — Discord's own blurple, in its case —
and renders the four files Steam asks for: the 600x900 capsule that fills the
library grid, the 920x430 header used in rows and search, the 1920x620 hero
behind the app's page, and a transparent logo drawn over it. They go into
`userdata/<id>/config/grid`, named after the same appid as the library entry.
Nothing is downloaded, and any shortcut whose program ships an icon gets the
same treatment. This is the one part that wants `python-pillow`; without it
the entry is still added, just without the artwork.

Steam reads that directory when it starts, so the tile appears on its next
launch rather than immediately. Pass `--icon PATH` to build the artwork from
a different image, `--no-art` to leave the tile plain, and `--revert` to take
both the entry and its artwork away again.

Big Picture's task switcher then flips between Discord and your game with the
controller. It plays through whatever `AUDIO_DEVICE` console mode is using,
because it inherits `PULSE_SINK` from the session, and it records from
`AUDIO_INPUT_DEVICE` if you picked one.

Note the entry in `AUDIO_NEVER_MUTE`. A library shortcut is a Steam app like any
other, so without that exemption per-game audio focus counts Discord as a game
and mutes it the moment you look at the one you are playing.

Discord also keeps its own output and input choice, which means inheriting
`PULSE_SINK` and `PULSE_SOURCE` only decides where it *starts*: if its saved
device differs, the next call goes there instead — often a headset at the desk
while you are across the room. `AUDIO_PIN_VOICE` closes that by moving the
stream itself, which is the one thing an application cannot overrule, and
re-checking every poll so a stream that wanders back is moved again. It only
does this while a session is running, and only to the copy started inside it,
so a Discord or Spotify someone has open at the desk keeps its own speakers and
microphone even while console mode runs.

Expect Discord's own **Voice & Video** screen to keep naming the devices it
saved at your desk while this is happening. It is not reading them back from the
stream, and the stream is what you hear and what is heard: checked on a call
here, Discord showed a desk interface for both while its capture sat on the
console's microphone and its playback on the television. Believe
`cachy-console-audio --status` over that screen — it prints the device each
stream is actually on.

**Mouse, keyboard and calls all work in a tile; screen sharing does not.** The
keyboard is the easy half: Steam types through XTEST against gamescope's own X
server, and that arrives whatever else is set — measured here, Ctrl+K opened
Discord's quick switcher and Escape closed it again.

The trackpad needs three things, and each is silent when it is missing. The
first is a layout that makes it a mouse at all. Steam applies a controller
layout per app to whatever has focus, and Discord is a non-Steam shortcut with
none chosen, so it gets Steam's last-resort *Gamepad FPS* template: the right
trackpad drives the right stick of a virtual gamepad and the left one a d-pad.
Discord ignores gamepads, so the cursor that moved over Big Picture a moment
earlier stops dead the moment Discord has focus. Console mode fills in Steam's
*Web Browser* template for the shortcuts named in `MOUSE_LAYOUT_APPS` (Discord and Spotify by
default) on the Steam Controller:

| Control | In Discord |
| --- | --- |
| Right trackpad | moves the cursor; pressing it clicks |
| Right trigger / left trigger | left click / right click |
| Left trackpad | scrolls |
| A / B / X | Enter / back / Steam keyboard |

It only fills a layout in where you have not picked one, so a layout chosen in
Steam's controller settings wins. It is written in the gap between the desktop
client exiting and the session's starting, because Steam writes these files back
from memory when it exits. They name a non-Steam shortcut by its lowercased name
(`discord`), not its appid; an appid entry is ignored and the fallback template
applies anyway.

The other two are `TRACKPAD_FIX` and `GRAB_CURSOR`:

- **`TRACKPAD_FIX=off`** because this gamescope already turns Steam's trackpad
  XTEST into its own cursor, so Discord and Spotify follow that pointer and the
  desk mouse stays put. `on` preloads extest, which makes the trackpad a real
  mouse on the desktop seat — the two cursors become the same pointer. Only
  needed if gamescope was built without libeis.
- **`GRAB_CURSOR=on`** because a gamescope nested on a desktop does not draw a
  cursor of its own. It hands the image to whatever is hosting its window and
  lets that draw one, which KWin does — at the *desktop's* pointer, and only
  while that is over the session's window. On another screen there is no cursor
  in the session at all. Asking for the grab is what makes gamescope draw its
  own, and it keeps the pointer from sliding out onto the desk's monitor.

Two people can use the PC at once: one on console mode, one at the desk playing
something else. That works because of `SHARE_DESK=on`. The grab above only holds
the pointer while gamescope's window has keyboard focus, and KWin hands focus to
every window that opens, so without it the desk's mouse and keyboard disappeared
into the television the moment console mode started. Console mode's gamescope
window gets its own class (`cachy-console-gamescope`) and a KWin rule (in
`~/.config/kwinrulesrc`, removed by `./uninstall.sh`) says it never takes focus.
The controller and trackpad still drive Big Picture, Discord and Spotify through
gamescope's own cursor; the desk keeps its pointer and keyboard, and clicking the
television does nothing. Turn it off to drive the session from a desk keyboard.

One limit to know: under the grab, gamescope takes relative motion and ignores
absolute warps, so a trackpad configured as an *absolute* pad (touch a corner,
the cursor goes to that corner) will not move anything. The default relative
behaviour is what works.

Sharing a screen is the one that cannot be made to work from inside the session,
and the reason is not Discord. Its X11 capture reads the display's root window,
and an Xwayland server does not keep one to read — this is true of the desktop's
Xwayland as much as gamescope's. Individual windows fare no better for the case
that matters: Steam and anything built on Vulkan hand the compositor a buffer
rather than drawing into an X pixmap, so a capture of the window comes back
black. The route that does work is the PipeWire portal, and the portal's source
picker is a window on the *desktop* compositor, which is exactly the thing a
session on the television cannot reach. So: share from the Discord at your desk,
where picking the television as the source captures console mode along with it.

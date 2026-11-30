# cachy-console

A console experience for CachyOS. Press the Steam button, land in Big Picture on
your TV at its full refresh rate, play, and drop back to your desktop when you
are done.

CachyOS is a desktop distro, and Steam's Big Picture on a normal desktop is not
the same thing as SteamOS: the compositor is busy driving your other monitors,
the Steam overlay is rendered by a browser process on top of that, and the
result is the sluggish menus and uneven frame pacing that make a Steam Deck feel
like a different product. This runs Big Picture inside **gamescope** on one
display instead, which is the same compositor SteamOS uses, while the rest of
your desktop carries on untouched.

It is a mode you switch into, not a way to boot the machine. Nothing about your
normal desktop changes.

## Controller shortcuts

The guide button is the Steam button on a Steam Controller, the PS button on a
PlayStation pad, the Xbox button on an Xbox pad and Home on a Switch pad.

**Console mode**

| Do this | What happens |
| --- | --- |
| Press the guide button twice, from the desktop | Opens console mode on the TV. By default only the player-one kind of controller does this (`PRIMARY_CONTROLLER`, `GUIDE_PRIMARY_ONLY=off` lets any) |
| Press the guide button twice with a game open on the desktop | Asks *Close all games?* first. A (✕ on PlayStation) closes them and opens console mode, B (○) goes back to the game |
| Guide button → Power → **Switch to Desktop** | Leaves console mode |

**Steam's guide-button chords:** hold the guide button, then press the second
button.

| Action | Steam Controller | PlayStation (DualSense, DualShock 4) | Xbox |
| --- | --- | --- | --- |
| Steam menu | Steam (press once) | PS (press once) | Xbox (press once) |
| Quick Access menu | ⋯ button | PS + ✕ | Xbox + A |
| **On-screen keyboard** | **Steam + X** | **PS + □** | **Xbox + X** |
| Force-quit the game | Steam + hold B (2–3 s) | — (use Steam menu → Exit game) | Xbox + hold B (2–3 s) |
| Turn the controller off | Steam + Y | PS + △ | Xbox + Y |
| Screenshot | Steam + R1 | PS + R2 | Xbox + RT |
| Magnifier | Steam + hold L1 | PS + L2 | Xbox + LT |
| Move the mouse | Steam + right trackpad, or Steam + right stick | PS + touchpad, or PS + right stick | Xbox + right stick |
| Left / right click | Steam + R2 / L2 (or click the trackpad) | PS + R1 / L1 (or click the touchpad) | Xbox + RB / LB |
| Volume up / down | Steam + left stick up / down | PS + left stick up / down | Xbox + left stick up / down |
| Switch window (Alt-Tab) | Steam + View | PS + Create (Share on DualShock 4) | Xbox + View |
| Enter / Tab / Escape | Steam + D-pad right / down / left | — | — |
| Recording: save clip | Steam + D-pad up | PS + D-pad right | Xbox + D-pad right |
| Recording: start/stop, marker | Steam + upper / lower left back button | PS + D-pad down / up | Xbox + D-pad down / up |
| Next / previous track, play/pause | — | PS + left stick right / left, L3 | Xbox + left stick right / left, LS click |

Switch Pro and other pads use the Xbox column, by button position: the
keyboard is the guide button plus the left face button. These are Steam's
default chord layouts, read from `~/.local/share/Steam/controller_base/chord_*.vdf`.
Change them in *Settings → Controller → Steam Button Chord Layout*.

Chords work on any controller Steam reads. In console mode PlayStation pads always
go through Steam Input, so they work in every game. If a chord does nothing on an
Xbox or Switch pad inside a game, turn on Steam Input for that kind of controller
in *Settings → Controller*.

A game that has a text box but never opens the keyboard (Assassin's Creed's
*Create Profile*, older games in general) still gets typing from the
on-screen keyboard chord above.

## What you get

- **Big Picture in gamescope**, so menus and the in-game overlay stay responsive
- **A native Wayland window on Plasma**, which KWin can put straight on the TV
  without compositing it along with your desktop, with VRR and HDR
- **HDR when your TV has it on** — turn HDR on for that screen in Display
  Settings and console mode is HDR too; `HDR=on` switches it on just for the
  session
- **Your display's real settings** — whatever resolution and refresh rate that
  screen is set to is what console mode runs at. 1080p60, 1440p165, 4K120: no
  configuration, and nothing to update when you change it
- **Any display you like**, chosen once, including one that is not your primary
- **The Steam / PS / Xbox / Home button opens it**, the same double-press that
  already opens Big Picture
- **Switch to Desktop leaves it**, the same Power menu item SteamOS uses, wired
  to close the session instead of a login you never started
- **One game's audio at a time** — with two games running, you only hear the one
  you switched to, while voice chat stays audible through all of it
- **Discord on the couch**, launched from your library and using the same
  speakers and microphone console mode does
- **A working way out**, which Big Picture itself does not give you
- **No trackpad permission prompts** from the Steam controller

Your other monitors keep running the desktop the whole time.

## Requirements

- CachyOS, or any Arch-based system
- GNOME or KDE Plasma on Wayland
- Steam, and gamescope

Nothing here talks to a specific compositor: displays come from SDL, windows
from XWayland, audio from PipeWire. It is written for **GNOME** and **KDE
Plasma** on Wayland (CachyOS ships Plasma by default). The same saved TV works
on both: Plasma may list it as `HDMI-A-1` and GNOME as `HDMI-1`, and those are
treated as the same port. Search the app menu for **Cachy Console** (or run
`cachy-console settings`) and pick from that list. That saved display is the
only one console mode will ever use. If you turn it off, the Steam button
leaves Big Picture on the desktop until that same display comes back — it will
not pick another screen by itself.

`cachy-console status` checks the things most likely to differ between
desktops, including whether systemd can see your session.

If you change the display while console mode is already open, the live session
stays where it is. Exit with `cachy-console exit` (or the library shortcut),
then press the Steam button twice to open gamescope on the new display.

## Install

On CachyOS or Arch, the package is the path that updates with the system
once it is on the AUR. **AUR registration is closed right now**, so
`paru -S cachy-console-git` will not find it yet. Until then, build it
from this repo:

```bash
git clone https://github.com/loguefx/CachyOS_SteamOS.git
cd CachyOS_SteamOS/aur/cachy-console-git
makepkg -si
cachy-console first-run
```

When the AUR accepts new accounts again:

```bash
paru -S cachy-console-git
cachy-console first-run
```

`packaging/cachyos/PKGBUILD` is the release package, `cachy-console`, built
from a tagged version rather than the main branch. It is the form a
distribution repository takes, CachyOS's own included, and builds the same
files into `/usr`. To build it from a release tag yourself:

```bash
cd packaging/cachyos && makepkg -si
```

`first-run` enables the Steam-button and audio services, picks a display, and
queues Discord / Spotify library tiles. Steam rewrites its shortcut file
from memory when it quits, so those tiles are written the next time Steam is
not running — you do not have to close it first.

The older one-command home install still works. **pacman** installs the
dependencies; the script clones this repo and copies files into your home
directory.

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/loguefx/CachyOS_SteamOS/main/get.sh)
```

That will:

1. `sudo pacman -S --needed git steam gamescope sdl2 libpulse xorg-xprop tk`
2. Clone this repo to `~/CachyOS_SteamOS` (or update it if it is already there)
3. Run `./install.sh`, which copies the commands into `~/.local/bin`, enables
   two user services, and walks you through choosing a display

Root is used for pacman, and once more if you let it grant gamescope realtime
scheduling. If you already have `paru` or `yay`, it will offer **libextest**
from the AUR (trackpad permission prompt). It will not install an AUR helper
or add a third-party repo.

Uninstall with `~/CachyOS_SteamOS/uninstall.sh`. To clone somewhere else:

```bash
CACHY_CONSOLE_SRC=~/src/CachyOS_SteamOS bash <(curl -fsSL https://raw.githubusercontent.com/loguefx/CachyOS_SteamOS/main/get.sh)
```

### Step by step

```bash
sudo pacman -S --needed steam gamescope sdl2 libpulse xorg-xprop tk
# optional, AUR:  paru -S libextest-git
git clone https://github.com/loguefx/CachyOS_SteamOS.git
cd CachyOS_SteamOS
./install.sh
```

## Using it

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

### Getting out again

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

### Voice chat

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

## Configuration

`~/.config/cachy-console/config`, written by `cachy-console settings` and safe to
edit by hand. `cachy-console setup` and `./install.sh` only update the display,
VRR and HDR; they leave `AUDIO_NEVER_MUTE` and the rest as you set them.

Every setting below is also in the **Cachy Console** window, in tabs:
**Video** (the display, backend, HDR, VRR), **Audio** (output, microphone, which
games are heard), **Controllers** (player one and the rest of input),
**Performance**, **TV power**, and **Steam** (the Steam button, Decky, library
tiles, extra gamescope arguments). Saving writes only what you changed, and restarts the Steam-button
or audio service when you change a setting it reads, unless console mode is
running, in which case that waits until you leave it.

| Setting | Default | Meaning |
| --- | --- | --- |
| `DISPLAY` | *(required)* | Connector to use, e.g. `HDMI-1`. Never `auto` and never an index: if this display is off, console mode waits instead of using another screen |
| `RESOLUTION` | `auto` | Follow the display's current setting, or force e.g. `1920x1080` |
| `REFRESH` | `auto` | Follow the display's current setting, or force e.g. `120` |
| `BACKEND` | `auto` | `auto` is gamescope's Wayland backend on KDE Plasma, placed on `DISPLAY` by a KWin script, and the SDL backend anywhere else. `sdl` forces the older nested X11 window. `wayland` asks for Wayland and says why when it cannot have it |
| `VRR` | `on` | FreeSync / G-Sync inside console mode |
| `HDR` | `auto` | `auto` follows the TV: HDR when it is on for that screen in Display Settings. `on` also switches it on for the screen while console mode runs, and back off after. `off` is always SDR. Needs the Wayland backend. Configs written before this have `HDR=off`; change it to `auto` |
| `TRACKPAD_FIX` | `off` | Preload libextest so the trackpad is also a mouse on the desk. Off (the default) keeps the session cursor and the desktop cursor as two pointers. On only for a gamescope built without libeis |
| `MOUSE_LAYOUT_APPS` | `Discord, Spotify` | Non-Steam shortcuts, by name or appid, that get a trackpad mouse layout on the Steam Controller unless you picked one. Empty turns it off |
| `GRAB_CURSOR` | `on` | Hold gamescope in relative mouse mode, which is what makes a nested gamescope draw its own cursor and keeps the pointer in the session. Off hands the cursor back to the desktop, which draws one only while the desktop's pointer is over the session's window |
| `SHARE_DESK` | `on` | Console mode's window never takes focus on the desktop, so someone at the desk keeps their mouse and keyboard while the controller drives the session. Off lets a desk keyboard and mouse into the session. KDE only |
| `STEAM_BUTTON` | `on` | Let the Steam button open console mode |
| `GUIDE_PRIMARY_ONLY` | `on` | Only the `PRIMARY_CONTROLLER` kind of pad starts console mode with a double guide press, so someone playing at the desk with their own gamepad cannot put it on the TV. Off lets any controller do it |
| `RESTART_STEAM` | `on` | Start the desktop Steam client again when console mode ends, minimised to the tray, so the Steam button has a client to open Big Picture in next time |
| `AUDIO_FOCUS` | `on` | Mute games you are not looking at |
| `AUDIO_DEVICE` | *(follows display)* | HDMI monitor name (`Optoma UHD`) or device (`RODECaster Duo`). Kept until you change it in **Cachy Console** settings |
| `AUDIO_NEVER_MUTE` | `Discord, Spotify` | Left audible even though Steam started it. Comma-separated names or appids. Read by the audio service, so restart it after editing |
| `AUDIO_PIN_VOICE` | `on` | Hold those streams on `AUDIO_DEVICE` / `AUDIO_INPUT_DEVICE`, moving them back if the app sends them elsewhere. Only while a session is running, and only copies started inside it |
| `AUDIO_INPUT_DEVICE` | *(session default)* | Microphone for console mode, e.g. `HyperX Cloud III S Wireless`. Empty leaves input alone |
| `IGNORE_CONTROLLERS` | empty | Devices console mode should not treat as gamepads, as `0x31e3/0x1400`, comma separated. List them with `cachy-console controllers`. Hides them from Steam only; `cachy-console hide-controllers` hides them from games too |
| `PRIMARY_CONTROLLER` | `steam` | Which controller is player one when several are connected: `steam`, `playstation`, `xbox`, `switch`, or `off` for Steam's own order. Also in Cachy Console |
| `PRIMARY_ONLY` | `on` | Hide every other controller while that one is connected, so Big Picture and games only see player one. Off for local multiplayer. Needs the USB helper `./install.sh` can grant |
| `STEAM_PAD_AS_XBOX` | `on` | Show games Steam's controller as an Xbox 360 pad (`045e:028e`) instead of Steam's own virtual pad (`28de:11ff`), which older games that only accept pads they know refuse — Dead Rising 2 among them. Off only for a game that needs to see the real Steam pad |
| `GAME_FIXES` | `on` | Apply known per-game controller fixes when console mode starts, for installed games whose own input code ignores the controller (Assassin's Creed: EaglePatch). See them with `cachy-console compat` |
| `PERF_OVERLAY` | `auto` | Start the performance overlay (mangoapp, from `mangohud`) hidden, so its level slider in Quick Access → Performance works. `off` leaves it out |
| `FPS_LIMIT` | `off` | Frame limit every game starts with, e.g. `40`. Quick Access → Performance changes it per game. Also in Cachy Console |
| `UPSCALE_FILTER` | `auto` | Filter for games rendering below the TV's resolution: `fsr`, `nis`, `pixel`, `nearest`, or `auto` for gamescope's linear. Also in Cachy Console |
| `SCREEN_WAKE` | `auto` | Wake the saved screen when console mode starts: switch its output on, then PJLink or HDMI-CEC if set up. `off` never touches it. See *Turning the TV on* below |
| `SCREEN_PJLINK` | empty | A networked projector's address (`192.168.1.50`, or with `:port`), powered on and off with PJLink. `SCREEN_PJLINK_PASSWORD` if it has one |
| `SCREEN_CEC` | `auto` | Use a USB-CEC adapter when one is plugged in (HDMI Link, Anynet+, SimpLink…). `off` never does |
| `SCREEN_OFF_AFTER` | `on` | Afterwards, put back what console mode turned on. `off` switches the output off but leaves the screen's power alone |
| `SCREEN_WAKE_WAIT` | `60` | Seconds to wait for a screen powered on over PJLink or CEC to appear |
| `DECKY` | `auto` | Decky Loader's Quick Access plugins. With Decky installed and its own `plugin_loader` service stopped, console mode runs it for the session only. With the service running it is already everywhere, and is left alone. `off` never starts it. See `cachy-console decky` |
| `EXTRA_GAMESCOPE_ARGS` | empty | Passed straight through, quotes honoured, e.g. `--hdr-itm-enabled` |

## How it works

**Two backends, and why Plasma gets the Wayland one.** Nested on SDL, the
session is an X11 window: every frame goes through XWayland and is composited
by KWin along with the rest of the desktop, and an X11 window has no way to say
it is HDR. gamescope's **Wayland backend** hands KWin a native surface instead.
KWin can scan that out directly when it covers the screen, drive VRR for it as
a fullscreen game, and take HDR from it through color management. That is the
default on Plasma (`BACKEND=auto`).

The catch is that the Wayland backend cannot choose a screen: its window opens
where KWin opens new windows, which is the monitor being played on. So console
mode loads a small KWin script for the length of the session. It finds
gamescope's window by **process id** — so no other gamescope can be caught —
and puts it on the saved screen by **connector name**, fullscreen, as it is
added, and again whenever the screens change (a TV that slept and woke comes
back as a new output). There is no SDL index on this path, so none of the
index trouble below applies; the screen's mode comes from KWin itself
(`cachy-console-display kwin-resolve`). The script is unloaded when the session
ends.

Its window's app id is always plain `gamescope`, and there is nothing gamescope
can be told that changes it. The KWin rule that keeps it from taking the desk's
focus (`SHARE_DESK`) would therefore catch a gamescope someone at the desk
starts for their own game, so on this backend that rule only exists while
console mode runs, and is removed on the way out. If KWin will not load the
script, console mode says so and starts on the SDL backend instead. On GNOME
there is no KWin to place the window, so it is always SDL.

**HDR.** With `HDR=auto`, console mode is HDR when KWin has HDR on for that
screen, and SDR otherwise, so nothing changes until you turn it on in Display
Settings. With `HDR=on` it switches HDR on for that screen with
`kscreen-doctor` before gamescope starts, and back off when you leave — the
TV is console mode's screen for that time anyway. A screen that does not report
HDR is never asked to. When the session is HDR, games are started with
`DXVK_HDR=1` and Steam is told it can offer its HDR settings.

**Quick Access → Performance.** On a Steam Deck that tab drives gamescope: the
frame limit, the scaling filter, VRR and the overlay level are all gamescope's,
set by Steam through X atoms, and a nested gamescope honours them just the same.
Steam only shows the controls a session says it has, so console mode tells it
the ones that work here (`STEAM_GAMESCOPE_FANCY_SCALING_SUPPORT`,
`…_NIS_SUPPORTED`, `…_VRR_SUPPORTED` with VRR on, the mangoapp presets). The
refresh-rate slider is left out, because that needs gamescope to own the screen.
The overlay is mangoapp, started by gamescope with `--mangoapp`; Steam writes
the chosen level to `MANGOHUD_CONFIGFILE`, which console mode creates first
saying `no_display`, so the overlay opens hidden rather than at full detail.

**Starting Steam.** From the Steam button to Big Picture takes about eight
seconds, measured: half a second for the watcher to act, about one for console
mode to find the TV and start gamescope, three or four for the desktop Steam
client to quit (it has to, before another can start), and three for the new one
to draw Big Picture. gamescope's own window only appears once that has happened,
so the TV used to go on showing the desktop's wallpaper for all of it, which
looked like nothing had happened. Now a *Starting Steam* screen covers the TV
within about half a second of console mode starting: a window of the desktop's
(`cachy-console-splash`), made fullscreen on the TV by a KWin script, kept
above, and refused focus by a KWin rule for its own class so the desk keeps its
keyboard. Inside the session, a watcher closes it as soon as Big Picture's
window exists. On the SDL backend, or outside KDE, there is no KWin to put it
there, so it is not shown.

**Turning the TV on.** Console mode can only use a screen the desktop can see,
so when the Steam button is pressed and the saved screen is not there, it wakes
it, using whichever of these the screen supports:

1. **The output is switched off in Display Settings** (connected, but not
   used by the desktop): console mode switches it on, through KWin. A TV or
   projector with a wake-on-signal setting — Optoma's *Signal Power On*,
   Epson's and BenQ's *Auto Power On* — then powers up by itself. This needs
   its standby set to **Active** or **Network**, not **Eco**: in Eco standby the
   HDMI port is powered down, the PC sees nothing connected, and there is no
   output to switch on.
2. **A projector on the network:** set `SCREEN_PJLINK` to its address and
   console mode sends it PJLink's power-on, then waits for it to warm up.
   PJLink is the network standard Epson, Optoma, BenQ, Sony, NEC, Panasonic
   and most other projectors speak. `SCREEN_PJLINK_PASSWORD` if it has one.
3. **HDMI-CEC** — Optoma's *HDMI Link*, Samsung's *Anynet+*, LG's *SimpLink*,
   Sony's *Bravia Sync*. PC graphics cards do not carry CEC on their HDMI
   ports, so this needs a USB-CEC adapter (Pulse-Eight's, driven by
   `cec-client` from `libcec`, or a kernel `/dev/cec*` device with `cec-ctl`
   from `v4l-utils`). Used automatically when one is plugged in. A Pulse-Eight
   is a USB serial port that Arch gives only to root and the `uucp` group, so
   the package (or `./install.sh`, once, with sudo) adds a udev rule giving it
   to whoever is at the computer and keeping ModemManager off it.
   `cachy-console screen status` says if the adapter is there but `libcec` is
   missing or the rule is not in yet.

Leaving console mode puts back exactly what it did, and nothing else: the
output is switched back off, and with `SCREEN_OFF_AFTER=on` a screen it
powered on over PJLink or CEC goes back to standby. A TV someone else had on is
never switched off. `cachy-console screen status` shows which of these your
screen can use; `cachy-console screen on` and `screen off` try them by hand. All
of it is on Cachy Console's **TV power** tab.

**Decky Loader.** Decky adds plugins to Quick Access, as on a Steam Deck. It
is a separate program, PluginLoader, that attaches to Steam's interface over
the same DevTools port player-one ordering uses. Its official installer
(from [decky.xyz](https://decky.xyz); it needs root, so console mode never
runs it) puts it in `~/homebrew` with a system service that runs all the time
and attaches to whichever Steam is up, desktop included. To have it only on the
couch, stop that service:

```bash
sudo systemctl disable --now plugin_loader
```

Console mode then starts `~/homebrew/services/PluginLoader` as you, beside the
session's Steam, and stops it when the session ends. Either way the DevTools
port is turned on before the session's Steam starts, so Decky can attach.
`cachy-console decky` says which of these you have.

**Picking the display (SDL backend).** gamescope's `--display-index` is an SDL index, so SDL
is asked directly rather than any compositor — that is why the same build works
on GNOME and Plasma. SDL is asked twice, because neither backend tells the
whole truth: its **x11** backend names displays by connector and numbers them
the way gamescope expects, but under XWayland it can report 60Hz for a 240Hz
screen, while its **wayland** backend reports the true mode but names displays
by manufacturer. Names and indices come from the first, everything about the
screen itself from the second. Connector names are normalized so Plasma's
`HDMI-A-1` and GNOME's `HDMI-1` stay the same saved display.

Lining the two views up is not as simple as matching positions, because
**XWayland multiplies the whole desktop by the largest scale any screen uses**.
One screen set to 125% therefore renames every position on the desktop: a
5120x1440 monitor at +1920 is reported as 6400x1800 at +2400, and its 240Hz
comes out as 12Hz. Matching positions for equality merges only whichever screen
sits at the origin, and the rest are left described by numbers belonging to no
screen at all. What the multiplication cannot do is reorder the screens, so they
are paired by rank in position order instead — and only when the two views agree
on how many screens there are, on which of them sit against an axis, on a single
multiplier between their positions, and on each mode fitting inside the box x11
draws around it. If they do not line up, `resolve --strict` refuses rather than
answer with a mode it cannot vouch for.

The index is the only lever there is, and it is a sharp one. `--prefer-output`
is read by gamescope's DRM backend alone; nested, the connector name is passed
and ignored, and the index goes straight to SDL as the display to put the window
on. SDL, handed an index that is not there, does not fail — it resolves it to
display ID 0 and uses the primary screen, which is the monitor you game on. So
every way of getting the index wrong has exactly one symptom: console mode opens
on the wrong screen, with nothing anywhere saying so.

An index is only meaningful for one arrangement of screens, and turning the
television on changes the arrangement while you are reaching for the Steam
button. Two things follow from that, and both used to happen:

- **A layout read mid-change.** A screen that has just woken is placed at 0,0,
  on top of whatever is really there, until the arrangement is applied. Pairing
  the two SDL views while that is true attributes one screen's mode to another —
  how a projector came to be asked for 240Hz — so a view with two screens at one
  position is not paired against at all. Readings taken during
  it also agree with each other perfectly while describing a layout about to
  change, so agreement alone is not enough: a reading with two screens at one
  position is refused, and console mode waits for the arrangement to hold.
- **An index that goes stale before it is used.** SDL resolves it when it
  creates the window, not when we choose it, and leaving Big Picture happens in
  between, which is long enough for a screen to sleep or wake and renumber the
  list. So the display is checked again immediately before gamescope starts
  (and fully re-resolved if anything moved), and the session says which index
  it used:
  `Console mode on HDMI-A-1 (display 2) at 1920x1080@60Hz`. A screen named in
  that line with the session on a different monitor is this fault; the number is
  what tells them apart.

The same wake brings the screen's HDMI audio port up a little after the screen,
so the saved audio device matches nothing and sound stays wherever the desktop
had it — the same fault wearing different clothes, and it looks just as much
like the saved settings being ignored. The audio route is retried for a few
seconds rather than given up on at the first miss. None of this costs anything
noticeable when the screens were already on.

**Session environment.** The Steam-button watcher and per-game audio run as
systemd user services. GNOME usually exports `DISPLAY` and `XAUTHORITY` into
that manager; Plasma often does not. An autostart entry and a small wrapper
fill those in from the sockets your session already created, on both desktops.

**The Steam button.** Pressing it twice does not launch anything — it flips the
*already running* Steam client into Big Picture, so there is no command to
intercept. Steam only does that flip when its own window is focused, so a
double press over a browser used to do nothing. The watcher also reads the
guide button from the controller itself — Steam logo, PlayStation, Xbox,
Switch Home — and starts console mode from that, whether Steam is focused or
sitting in the tray. gamescope still cannot adopt a window owned by another
compositor, so an already-open Big Picture is relaunched inside gamescope the
same way.

**A game already open on the desktop.** Console mode restarts Steam, which
would take the game down with it, so a double press while a game is running
never starts it unasked. Instead a console-style prompt covers the console
display — *Close all games?* — answered with the controller alone. It never
takes keyboard focus and never moves the mouse pointer, so someone at the desk
keeps typing into their own window, and their Enter or Escape cannot answer it.
A and B are read straight from the controller (while a game runs, Steam
presents any controller it drives as its own virtual pad), and only from the
kind of controller that pressed the guide button, so a desk player's own
gamepad cannot answer it either.
Confirm (A on Steam and Xbox pads, ✕ on PlayStation, A on the right of a Switch
pad) closes every game, politely first and then the way Steam's Stop button
does, then shows *Starting up Steam Big Picture…* and opens console mode. Back
(B / ○) returns to the game. The buttons shown follow the primary controller
picked in Cachy Console; with that set to *off*, they follow the pad whose
guide button was pressed. If the console display is off, a desktop
notification says to close the game first instead.

**Getting a Steam button back.** The same fact runs the other way when you
leave: the button needs a client to talk to, and leaving console mode kills
gamescope, which takes the Steam inside it down too. `RESTART_STEAM` starts the
ordinary desktop client again, `-silent` so it returns to the tray rather than
throwing a window over whatever you went back to, and with none of what console
mode arranged for the television — `PULSE_SINK`, `PULSE_SOURCE`, gamescope's
nested-session workarounds — following it back to the desk. The desktop's HDMI
audio profile is restored first, so the client does not enumerate its devices
while the GPU still points at the TV.

Both `cachy-console` and `cachy-console-watch` do this, because which of them
outlives a session depends on how it ended: clicking the exit tile from inside
Big Picture has gamescope's reaper take the wrapper's process group down with
it, and the watcher is not running at all with `STEAM_BUTTON=off`. A lock
decides which one actually starts the client, and the client is started in its
own transient scope so that restarting the watcher service cannot take it with
it. Steam's second instance hands its arguments to the client that already holds
the IPC socket and exits, so the relaunch waits for gamescope's Steam to finish
dying before starting one, and tries again if what it started never appeared.

**HDMI audio.** GPU HDMI/DP audio's stereo profiles open one screen at a time,
so Steam's output list would only ever hold one of them, named after the
graphics card (`Navi 31 HDMI/DP Audio`). Console mode switches the card to its
pro-audio profile instead, which opens every port at once, and a WirePlumber
rule (`52-cachy-console-hdmi-outputs.conf`) names each one after its screen's
ELD (Optoma UHD, Odyssey G93SC, …) in stereo. WirePlumber only reads rules when
it starts, so it is restarted the first time a set of screens is seen. Settings
save an `AUDIO_DEVICE` (the projector, a headset, or another HDMI monitor);
console mode points Steam at it with `PULSE_SINK`, which its games inherit,
and moves the session's own streams onto it. The desktop's default output is
left alone, so someone at the desk keeps their sound where it was: their game,
browser and Discord are never moved to the television. **Console mode's output
is chosen in Cachy Console**, and while a session runs the audio service keeps
every stream in it there: one that ignores `PULSE_SINK`, or one moved by Big
Picture's own output picker, is put back. Big Picture's picker also sets the
desktop-wide default; if it makes the TV the default, the desk gets its own
output back. A new output saved in Cachy Console mid-session takes effect at
once. When you leave, the desktop gets back the HDMI profile and the output
it had before console mode started, whatever Big Picture's picker changed it to
in between. A card with no pro-audio
profile falls back to switching its one stereo profile to the saved screen.

**Per-game audio.** gamescope publishes which app it has focused; PipeWire can
mute one stream. A stream is treated as a game's only when its process, or one
of its ancestors, was started by Steam with `SteamGameId` set, so browsers,
music and Steam's own interface sounds are never touched. Nothing is muted
unless two or more games are actually producing audio, and every mute is undone
when the games close or the service stops. `AUDIO_NEVER_MUTE` exempts anything
that is technically a Steam app but is not a game — voice chat, which is worse
than useless if it goes quiet whenever you look at what you are playing. Names
there are matched against the stream's own label and against the process behind
it, because an Electron app's audio process is not reliably named after the app.

**The microphone.** `AUDIO_INPUT_DEVICE` is exported as `PULSE_SOURCE` to what
console mode starts, and nothing else: the desktop's default input is never
changed, so the mic at your desk keeps working for everything else. Only real
capture devices are offered, never the `.monitor` loopback PipeWire publishes
for every output. Leaving it empty leaves input alone entirely.

**Which controller is player one.** A game assigns players in the order the
kernel numbered the gamepads, so whatever holds `js0` is player one whether or
not it ever sends an event. That is a problem when something is only nominally a
gamepad. Keyboards with an analog mode — Wooting's, for one — publish a gamepad
endpoint as part of their USB descriptor, so it is there from boot, while Steam
Input's virtual pad cannot appear until Steam is up and therefore always lands
behind it. The symptom is a controller that moves nothing in the menus because
it is player two, and a player one that is a keyboard pretending to be a pad.
`IGNORE_CONTROLLERS` hides such a device by USB id, via SDL's own ignore list,
which is what Steam reads. It is appended to rather than replacing what Steam
puts there, since Steam uses the same list to hide the physical controller it
presents through Steam Input. This applies to console mode only, so the device
is still a gamepad on the desktop:

```bash
cachy-console controllers   # names, USB ids, and which slot each one holds
```

That hides it from Steam, not from the games Steam starts. Steam writes its own
list into every game's environment, replacing this one, and that variable is
the only per-device filter Proton's input layer has — so under Proton the
keyboard is still an Xbox pad, and can still be player one. For a device whose
gamepad is its own Xbox-protocol USB interface, as the Wooting's is (a separate
`xpad` interface beside the keyboard's HID ones), this hides it from everything:

```bash
cachy-console hide-controllers   # asks for your password once
```

It writes a udev rule switching off just that interface for each device in
`IGNORE_CONTROLLERS`, and switches it off now. The keyboard keeps typing; the
pad is gone system-wide, desktop included, which is the point for a keyboard
that is only ever a keyboard. Take the id out of the list and run it again to
get the pad back. A device whose gamepad shares a HID interface with its keys
cannot be split this way, and is left alone.

**Steam Controller first, even with a DualSense connected.** Among real
controllers, Steam gives out player slots in the order the controllers turn up.
A DualSense is there the moment Steam starts, while a Steam Controller still
has to reach its dongle, so the DualSense became player one. In a single-player
game like Dead Rising 2, the Steam Controller then drove nothing at all. On top
of that, in games Steam thinks can read a PlayStation pad themselves, the
DualSense skipped Steam Input entirely and went to the game through Proton,
outside Steam's order.

`PRIMARY_CONTROLLER` (default `steam`, also in Cachy Console under *Player one*)
fixes both for the session. `cachy-console-pads` runs next to the session's
Steam, puts PlayStation controllers through Steam Input in every game so there
is one order to change, and moves the chosen kind into player one with Steam's
own *Rearrange controller order*. It does this again whenever a controller
connects, but a reorder you make by hand in the Quick Access menu afterwards is
left alone. Your PlayStation setting is written down first and put back once
the desktop client is up again.

`PRIMARY_ONLY` (default `on`, the *Hide other controllers* box in Cachy Console)
then switches every other physical pad off at USB, so Big Picture and Proton
games cannot see them either. Steam's own ignore list never reaches a game
Steam starts, which is why a DualSense still stole player one in Dead Rising 2
after the reorder alone. The others come back when player one disconnects, when
the session ends, or when the box is off (local multiplayer). A keyboard that
is also a pad is only switched off at its gamepad interface, so it still types.
This needs the USB helper `./install.sh` grants once.

Steam only offers that reorder through its UI, so the helper reaches it over the
client's DevTools port. That port is turned on by
`~/.local/share/Steam/.cef-enable-remote-debugging`, the same file Decky Loader
uses, and listens on `127.0.0.1` only. `PRIMARY_CONTROLLER=off` never creates
it, but it doesn't remove one that is already there.

**The trackpad, and why `TRACKPAD_FIX` is off.** Steam moves the trackpad cursor
by making XTEST calls against whatever X server it is on. This gamescope hosts
an emulated-input socket and turns those calls into its own pointer, so Discord
and Spotify follow the session cursor and the desk mouse stays where you left
it. `TRACKPAD_FIX=on` intercepts the same calls with extest and writes them to
`/dev/uinput` on the desktop seat instead — one pointer, shared. That is the
fallback for a gamescope built without libeis, not the usual path.

The grab still matters: gamescope draws its cursor only in relative mouse mode.
An absolute pad (touch a corner, the cursor goes to that corner) will not move
anything. The default relative behaviour is what works.

Note where the preload is set: on the `env` that gamescope
execs, never exported. gamescope carries `CAP_SYS_NICE` for realtime scheduling,
and file capabilities put a process into glibc's secure-execution mode, where
`LD_PRELOAD` is only honoured for set-user-ID libraries. glibc does not merely
ignore it there, it *strips* it from the environment so it cannot reach children
— so an exported one reaches neither gamescope nor the Steam it starts, with the
only clue a single `cannot be preloaded` line.

**Why extest has a guard in front of it.** libextest sizes its device from the
Wayland outputs, once, on the first XTEST call — the first time the trackpad
moves. Inside console mode that lookup cannot succeed: Steam gets no
`WAYLAND_DISPLAY` (with gamescope's own socket, games show a Vulkan error), and
gamescope's socket has no `zxdg_output_manager_v1` anyway. libextest panics on
either, the panic aborts Steam, and Steam Input goes with it, so the touch
you'd feel on the pad and the cursor both stop. Whatever Steam had started
(Discord, say) is then left orphaned in a session with nothing to draw it.

`libcachy-extest-init.so`, built by `install.sh` into
`~/.local/lib/cachy-console/{lib,lib32}` and preloaded ahead of libextest, does
that lookup at Steam's start instead. It points it at the desktop compositor,
KWin, and then takes the variable away again, so Steam and its games still see
no `WAYLAND_DISPLAY`. It only acts inside the 32-bit Steam client and only when
the desktop socket answers. If it isn't built, extest is left off and `status`
says so, because a trackpad that does nothing is better than one that crashes
Steam. Separately, when Steam exits inside the session, whatever it left running
is closed, so gamescope ends instead of freezing on the last frame.

**The trackpad prompt.** Steam drives the controller trackpad through XTEST. On
Wayland, XWayland turns that into an xdg-desktop-portal request — the "allow
remote interaction" dialog — and the permission dies with the Steam process, so
it returns on every restart. libextest implements those calls against
`/dev/uinput` instead, so there is nothing to approve.

## Troubleshooting

**A controller I plugged in does nothing (a PS5 controller works as a headset
but not as a gamepad).** A system update probably installed a new kernel and
you have not restarted since. Until you do, the kernel cannot load drivers it
has not loaded already, so a controller plugged in afterwards is never
detected. Restart and it works. Cachy Console tells you when this happens: a
**Restart needed** notification when the update lands, and **Restart to use
your PS5 controller** (or whichever) when you plug one in that cannot work.
Click either to restart. `cachy-console check` shows it as **restart needed:
YES**. To stop it happening at all, install `kernel-modules-hook`
(`./install.sh` offers it), which keeps controllers working until you restart.
This is an Arch-family thing (CachyOS, Arch, EndeavourOS, Garuda): their kernel
updates replace the running kernel in place. Fedora, Ubuntu and the like keep
the old kernel installed, so it does not happen there, and Cachy Console never
asks them to restart. The installer only offers the package where `pacman` is.

**It opened on the wrong screen.** Search for **Cachy Console**, save the
display you want, then if gamescope is already running exit and Steam-button
twice so the next session uses it.

If the saved display is already right, check what the session thought it was
doing — the first line names both the screen and the index it used:

```bash
head -1 /run/user/$(id -u)/cachy-console-session.log
```

A screen there that is not where the session opened means the index was read
against a different arrangement of monitors than the one SDL saw a moment later,
and SDL puts a window with an index it cannot place on the primary screen without
complaining. That is resolved as late as it can be now, and a layout still
settling is waited out rather than trusted, so it should not recur — but the
window is never quite zero, and that line is how to tell.

Two other things that look identical from the couch: the display being turned off
*during* a session, after which the desktop moves the window to a screen that is
still there and gamescope neither notices nor minds; and Big Picture opening on
the desktop rather than in console mode at all, which is the next entry.

**The saved screen was off, and Big Picture stayed on the desktop.** This is
deliberate — console mode will not quietly use a different screen — and it is
also the single most convincing impostor of the bug above, because what you see
is full-screen Steam on the wrong monitor. It is not a session: nothing was
started, and the watcher keeps checking, so turning the screen on while Big
Picture is still open starts console mode there with no second press.

The watcher now says so on screen as well as in the journal, once per wait:
*Console mode is waiting for HDMI-A-1*. If you never see notifications from it,
check that your desktop can show them at all before blaming the watcher — on
Plasma, `org.freedesktop.Notifications` is claimed by plasmashell's Notifications
widget, and with that widget missing from the panel the name is never claimed,
activation times out, and every notification from every application is silently
dropped:

```bash
busctl --user list | grep Notifications   # "(activatable)" with no owner means nothing is listening
```

Add the Notifications widget back to the system tray and the messages appear.

**It opened on the wrong screen and "Exit Console Mode" does nothing.** Those two
together mean it is not console mode at all: it is Big Picture on the desktop,
and there is no session for the tile to end. A double press on the Steam button
does not launch anything — it asks the running client to switch to Big Picture —
so when the watcher is not there to turn that into a session, you get Big Picture
wherever the desktop client put it, usually the primary screen. Check with
`cachy-console status`, which says so in the services section, and start it again
if it has stopped:

```bash
systemctl --user start cachy-console-watch
```

The services come back on their own now, including from a plain kill, so this
should be self-correcting; it was not before, and the symptoms pointed at
displays rather than at a service.

**Audio is on the wrong monitor.** Search for **Cachy Console** and pick the
audio output (the projector, a headset, or another HDMI screen). That choice
is kept until you change it. If console mode is already running, Save switches
audio immediately; a new session also uses it.

**The refresh rate looks wrong.** `cachy-console-display probe` shows both SDL
views separately. If they disagree, set `REFRESH` explicitly.

**Nothing happens on the Steam button.** If Big Picture is already open on the
desktop, close it first. The button does not launch anything — it flips the
running client into Big Picture — so with that window already up the press
changes nothing for the watcher to react to, and after a session has ended the
watcher deliberately ignores a Big Picture it has not seen close, so that a
client restoring itself into one cannot start console mode in a loop.
`journalctl --user -u cachy-console-watch` says so when this is what is
happening.

```bash
systemctl --user status cachy-console-watch
journalctl --user -u cachy-console-watch -f
```

The watcher stands down when your chosen display is switched off, so Big Picture
stays on the desktop rather than opening somewhere you cannot see.

**Steam did not come back after leaving console mode.** The button has nothing
to open without it, so check `RESTART_STEAM` is not `off`, then:

```bash
cachy-console status                        # says whether the client comes back
journalctl --user -u cachy-console-watch    # "bringing the desktop Steam client back"
```

It comes back minimised to the tray, so an empty taskbar is not a failure — look
for the tray icon, or `pgrep -x steam`. If it really is missing, starting Steam
by hand is enough: from then on the Steam button works as usual.

**A Gamescope WSI Layer Error dialog appears and the controller cannot click
OK.** The game opened a Vulkan window on the desktop instead of inside
gamescope, and the cursor was grabbed by the nested session. Console mode now
starts Steam without the host `WAYLAND_DISPLAY` so that dialog stays on
gamescope's X11, where the trackpad/right-stick mouse can dismiss it. Exit and
Steam-button twice to pick up the change.

**It refuses to start.** Starting console mode restarts Steam, which would close
a running game, so it stops and says so. Quit the game, or set
`CACHY_CONSOLE_FORCE=1`.

**A game is silent when it should not be.**

```bash
cachy-console-audio --status    # streams, their games, and the focused app
```

Stopping the service unmutes everything it muted.

**The controller is player two and cannot move the menus.** Something else is
holding the first controller slot — usually a keyboard with an analog gamepad
mode, which is a gamepad to the kernel from boot:

```bash
cachy-console controllers   # the one on js0 is player one
```

Put that device's USB id in `IGNORE_CONTROLLERS`, then exit and Steam-button
twice. It stays a gamepad on the desktop. If it is still player one inside
games, run `cachy-console hide-controllers`; Steam does not pass the list on to
them.

**The Steam Controller does nothing in a game while a DualSense is on.** The
DualSense has player one. Check that *Player one* in Cachy Console (or
`PRIMARY_CONTROLLER`) is *Steam Controller*, and look at what the helper did:

```bash
cachy-console-pads list     # each controller's player slot (0 is player one)
grep cachy-console-pads "$XDG_RUNTIME_DIR/cachy-console-session.log"
```

**A DLC, store, or overlay page shrinks to a postage stamp in the corner.**
That window is a few hundred pixels across, and without a nested size gamescope
shows it at 1:1 on the television. Console mode sets the nested size to the
display and `--force-windows-fullscreen`, so those windows fill the screen.

**Switching from Discord back to a game leaves the game tiny in the corner.**
Discord and the game used to share one Xwayland. Opening Discord is an X11
focus loss; Proton drops exclusive fullscreen and comes back presenting a
small image in a black 1920×1080 window. `--force-windows-fullscreen` cannot
fix that: it resizes the window, not the game's swapchain. Console mode
gives Steam two Xwaylands (the SteamOS layout): the game stays fullscreen on
`STEAM_GAME_DISPLAY_0` (the second), Discord and Big Picture live on Steam's
own `DISPLAY` (the first), and the switch is only a compositor change. The
library wrapper puts Discord on that first display even when Steam launched
the tile as a game on the second. Needs a new session if this one started
before two Xwaylands were the default.

**An older game ignores the controller that works in Big Picture.** Some games
only accept gamepads whose USB id they know, and Steam's virtual pad (`28de:11ff`)
is not one of them; Dead Rising 2 is one ("Unsupported gamepad"), with its own
*Controller* switch in PC Settings greyed out. Console mode has Proton present
the pad as an Xbox 360 controller instead, for every game, which is what
`STEAM_PAD_AS_XBOX=on` does; check it is not off. Proton itself does this for only
a few titles, so on the desktop, or with it off, the same thing per game is
this as the launch options:

```text
PROTON_SPOOF_STEAMINPUT_VIDPID=1 %command%
```

What a game loses by it is the real pad's identity: an SDL game running under
Proton shows Xbox button prompts rather than PlayStation ones for a DualSense
going through Steam Input.

**A game sees the controller but does nothing with it.** Some games read only
one input device, picked in their own options, and start on the keyboard.
Assassin's Creed (2008) is one: it finds the pad, then polls it and throws the
input away until the player finds *Options > Controls*. Nothing in the session
can change that, so console mode carries a short list of games like this and
the community patch for each, and puts it in when console mode starts
(`GAME_FIXES=on`):

```bash
cachy-console compat                 # installed games with a known fix, and its state
cachy-console compat apply 15100     # apply one now (the game must be closed)
cachy-console compat remove 15100    # take it back out, exactly as it was
```

A fix only goes onto the exact game build it was made for (checked by hash, or,
where the patch's author publishes no hashes, by the same check the patch itself
makes before it changes anything),
only from downloads pinned by SHA-256, and never over a file it did not put
there: another mod's `dinput8.dll` is reported as a conflict and left alone. A
game must have been started once, so it has a Wine prefix for the DLL override.

| Game | Fix | What it changes |
| --- | --- | --- |
| Assassin's Creed: Director's Cut (`15100`) | [EaglePatchAC1](https://github.com/Sergeanur/EaglePatch) 1.1 with Ultimate ASI Loader 4.68 | Pad and keyboard/mouse work together, any XInput controller, hot-plug. `scripts/EaglePatchAC1.ini` in the game folder holds its options (`PS3Controls`, `SkipIntroVideos`); your edits there are kept |
| Assassin's Creed II (`33230`) | [EaglePatchAC2](https://github.com/Sergeanur/EaglePatch) 1.1 with Ultimate ASI Loader 4.68 | The same controller fixes, plus the patch's own extras (longer draw distance, sharper shadows, the UPlay bonus items), each switchable in `scripts/EaglePatchAC2.ini`. Only for the digital UPlay or retail 1.01 build, which is what the patch supports |

To tell a game problem from a session one: with the game running,
`DISPLAY=:2 xprop -root GAMESCOPE_FOCUSED_APP` should name the game's app id
(not `769`, Big Picture), and Steam's `logs/controller.txt` should show
`Queueing activation for controller: 1 app: <its id>`. If both do, the pad is
reaching the game and it is the game's own input that needs a fix.

**The cursor works in Big Picture but stops in Discord.** That is Discord's
controller layout, not the cursor: with none chosen it is a gamepad layout.
The startup output should say `Discord (…): trackpad mouse layout in …` the first
time; if it does not, the shortcut is not named Discord (add its name to
`MOUSE_LAYOUT_APPS`), or you chose a layout for it yourself, which is kept. Steam
logs the one it used in `~/.local/share/Steam/logs/controller_ui.txt`:
`Local Selection Path ... controller_neptune_webbrowser.vdf` is the mouse layout,
`Last Resort Path ... gamepad_fps` the gamepad one.

**No cursor at all from the trackpad.** Check the controller first, because a
Steam Controller switches itself off after a few minutes and nothing on screen
says so: Big Picture is still there, the Steam keyboard still types, and the
trackpad is simply dead.

```bash
cachy-console controllers   # says when a dongle has nothing connected to it
cachy-console status        # the "trackpad" section checks the rest
```

Press the controller's Steam button to wake it. If it is awake, `GRAB_CURSOR`
has to be on so gamescope draws a cursor of its own, and `TRACKPAD_FIX` should
stay off so that cursor is not the desktop's. `status` warns for either one
being the wrong way around. A third cause is a leftover extest preload: if
`TRACKPAD_FIX` is on and you see `cannot be preloaded` in the startup output,
run `sudo ldconfig`, or check that `/dev/uinput` is writable.

| | `TRACKPAD_FIX=off` | `TRACKPAD_FIX=on` |
| --- | --- | --- |
| `GRAB_CURSOR=off` | gamescope cursor, drawn only while the desktop pointer is over the window | one pointer: the desktop's |
| `GRAB_CURSOR=on` | two pointers: trackpad in the session, mouse on the desk | one pointer: the trackpad moves the desk mouse |

## Not supported

- **X11 sessions.** Some of this works, but it is built and tested for Wayland.
- **Turning your other monitors off.** Doing that needs compositor-specific
  code, and gamescope can target a display without it.
- **Replacing your session.** This is not a SteamOS-style boot-to-Steam setup.

## License

MIT. See [LICENSE](LICENSE).

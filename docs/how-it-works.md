# How it works

[← Back to the README](../README.md)

What console mode does behind the double press, and why each piece is there.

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

**HDR.** Whether the picture is HDR is decided by the PC: a TV or projector
with HDR on in its own menu still shows SDR unless KWin sends HDR. With
`HDR=on` console mode switches HDR on for its screen with `kscreen-doctor`
before gamescope starts, and back off when you leave, so the desktop stays SDR.
KWin saves that switch, so a session that died without cleaning up would leave
the desktop in HDR even after a reboot; a note in
`~/.local/state/cachy-console/hdr-switched-on` names the screen while HDR is on
for console mode, and the next cleanup (Steam coming back to the desktop, or the
watcher at login) switches it off. HDR you turn on in Plasma yourself has no
note and is never touched. With `HDR=auto`, console mode simply follows
Plasma's setting for that screen. A screen that does not report HDR is never
asked to, and one that refuses the switch leaves the session SDR. When the session is HDR, games are started with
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
4. **A Home Assistant smart plug** the screen is plugged into: set
   an access token on the TV power tab and pick the plug from the list that
   appears (Home Assistant is found on the network by itself). The list comes
   from Home Assistant's device and entity registries, so it holds only switches
   that power a real device: no sensors, helpers, a plug's own settings
   switches, bulbs or cloud services. The plug
   is switched on first. A projector set to power up when it gets power
   (Optoma's *Direct Power On*) then comes on by itself; one that waits in
   standby is turned on with PJLink or CEC as above, a few seconds later. On
   leaving, PJLink or CEC put it in standby first; without them its HDMI signal
   is switched off, and the projector's own *Auto Power Off* does it. The plug
   goes off `SCREEN_HA_OFF_DELAY` seconds (120 by default) after the lamp is
   seen to be out, from the plug's power reading, PJLink or CEC. A lamp that
   stays lit, or a projector nothing can ask, keeps its power
   (`SCREEN_LAMP_CARE`). A plug someone else had on is left on, with one
   exception: a projector that is off on a plug that is on, with no PJLink or
   CEC to wake it, is restarted from the plug (its reading must show the lamp
   out and cool), and the plug is then switched off afterwards as usual.

**Waiting for the picture.** A screen's HDMI connects before its picture is
ready: a TV is still starting, and a projector's lamp takes a minute or more to
warm up (on an Optoma, about 50 seconds after its HDMI connects). So when
console mode turned the screen on, Big Picture waits until the screen says it
is on over HDMI-CEC or PJLink. A projector's lamp is not waited for: the
picture is there, dim, as soon as its HDMI connects, and console mode takes
about as long to start as the lamp takes to warm, so Big Picture comes up while
it does; console audio is moved onto the screen's HDMI audio when that comes
back. `SCREEN_WAIT_WARM=full` waits for the lamp too, with a smart plug that
measures power (until the draw stops climbing, at most `SCREEN_WARM_WAIT`
seconds). The Big Picture the Steam button opened on the desk is closed
straight away, so the desktop is not taken over while it waits, and opened
again there if the screen cannot be woken.

Leaving console mode puts back exactly what it did, and nothing else: the
output is switched back off, and with `SCREEN_OFF_AFTER=on` a screen it
powered on over PJLink or CEC goes back to standby (and a Home Assistant plug
console mode switched on goes off after the cool-down). A TV someone else had on is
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

**How the NAS game library finds a game's save.** Every emulator keeps saves
its own way: RetroArch a file per game, Dolphin and PCSX2 a memory card several
games share, RPCS3 and Vita3K folders named by title id. EmuDeck already links
each emulator's save folders under `~/Emulation/saves/<emulator>`, so
`cachy-console-games` looks there: before the emulator starts it notes the
size and time of every file in those folders, and afterwards whatever changed
is that game's save, for that player. Files shared by every game (Dolphin's Wii
system menu, settings and Miis) are never anyone's save. Next time, those files
are what gets swapped: put aside for a new save or another player's, and
brought back from the NAS to continue. A shared memory card simply becomes one
card per game per player. Two emulators cannot be split like that — xemu keeps
every Xbox save in one hard-disk image, and Ryujinx keeps an index of all its
saves — so for those the whole save folder is the save, and a new save starts
from the folder as it was before the first game was played through here.

Which emulator runs a system, and with what arguments, comes from EmuDeck's own
Steam ROM Manager parsers (the ones enabled in Steam ROM Manager first), so
every system EmuDeck supports is covered and follows EmuDeck when it changes.

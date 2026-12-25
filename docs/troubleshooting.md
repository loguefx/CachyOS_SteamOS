# Troubleshooting

[← Back to the README](../README.md)

Start with `cachy-console status`: it checks the things most likely to be wrong and says how to fix them. For games, saves and the NAS, the Game Library's **Check** tab (or `cachy-console games health`) does the same: whether the NAS is connected and has room, whether saves can be written there, saves still waiting to be sent, saves changed in two places, space on this PC, emulators missing for games you have, and keys or BIOS still needed. A problem with a fix has it as the choice (Ⓐ); `cachy-console games send` sends waiting saves now. If that does not explain it, `cachy-console report` (or **Save a bug report** in the Cachy Console window, or **Make a bug report** on the Game Library's Check tab) saves everything an issue needs into one file, with passwords left out.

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

**The Steam button does nothing, or console mode never opens on the TV.**
Run `cachy-console status` and look at **service environment**. If it says
**BROKEN**, the background services were handed a Wayland address that no longer
exists, so every session saw no screens; it prints the one command that fixes
it. Console mode now repairs this by itself each time it starts, and a start
that fails puts the reason in a desk notification. The last two attempts are in
`/run/user/1000/cachy-console-session.log` and `.log.1`. Also check the
projector is really on: an Optoma in Eco standby disappears from HDMI entirely,
so `cachy-console displays` lists it as off.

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

**Something on the desktop is still how console mode set it.** A controller
acting differently in desktop games, HDR still on, the TV's plug still on. A
session that never got to clean up (the PC restarted or was switched off in
console mode) leaves its changes behind. `cachy-console status` lists them on
its "left from a session" line, and this puts them back:

```bash
cachy-console heal
```

It also runs by itself at login, at the end of every session, and after a TV
that could not be woken, and does nothing while console mode is running.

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

**Friends are over and a guitar, drum kit or pad does nothing.** Run this
with everything plugged in and switched on:

```
cachy-console party-check
```

It lists every instrument, pad and microphone and how each reaches the game,
and names anything that would stop one: more than four Xbox-style controllers
(games only see four; the Steam Controller counts as one, PS3, Wii and Rock
Band 4 instruments do not), *Hide other controllers* on, Steam's Xbox
Configuration Support on (it turns Xbox 360 guitars into plain gamepads), a
game whose launch options set `PROTON_ENABLE_HIDRAW` itself, an instrument
that dropped out of USB (power: use a powered hub), or a restart waiting after
a system update. It only reads, so it is safe with console mode running,
and it exits 1 when there is something to sort out.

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

**A game shows controller prompts on the desktop.** Some games start in
whatever input they were last played with, controller or not. Path of Exile 2
played once with a controller comes back on the desktop with button prompts
and the controller HUD, and no pad plugged in. With `GAME_FIXES=on`, console
mode puts these games in gamepad mode before a session and gives back the
keyboard mode you chose (WASD or click to move) after it, and the watcher does
the same when one closes on the desktop. Only that one line in the game's
settings file changes, and only while the game is closed, since it rewrites the
file as it exits. By hand:

```bash
cachy-console compat input-mode desktop 2694490   # keyboard mode now (game closed)
cachy-console compat input-mode console 2694490   # gamepad mode
```

| Game | File | Line |
| --- | --- | --- |
| Path of Exile 2 (`2694490`) | `My Games/Path of Exile 2/poe2_production_Config.ini` in its Wine prefix | `user_input_mode`, set from `last_selected_KBM_input_mode` on the desktop |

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

**The trackpad does nothing in ES-DE or an emulator.** ES-DE's tile gets
"Gamepad with Mouse Trackpad" (`EmulationStationDE:gamepad` in
`MOUSE_LAYOUT_APPS`) the next time console mode starts; the right trackpad then
moves a pointer in the emulators ES-DE starts. ES-DE itself is driven with the
buttons: it has no pointer support of its own.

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

**Console mode takes a long time to start.** Every start writes how long each
step took, counted from the button press, to the session log:

```bash
grep timing "$XDG_RUNTIME_DIR/cachy-console-session.log"
```

The desktop Steam client quitting and the new one starting inside gamescope
are usually most of it. Attach those lines to an issue if one step looks
wrong.

**The TV stays dark after the PC wakes from sleep.** Steam's Power → Sleep
works from console mode, and when the PC wakes the watcher turns the TV on
again the way a start does (its output, PJLink or HDMI-CEC). A TV or projector
in an Eco standby cannot be seen by the PC at all; set its standby to Active
or Network. To wake the PC with a controller, its USB receiver has to be
allowed to: `cat /sys/bus/usb/devices/*/power/wakeup` lists which are.


## A controller does nothing in Dolphin, Ryujinx, Cemu, Eden or Azahar

These emulators remember a controller by its name or id. Through Steam Input
every controller (Steam Controller, DualSense, DualShock 4, Xbox) is a "Steam
Virtual Gamepad"; EmuDeck's settings name a Steam Deck's controller; a pad set
up on the desktop has its own name. A remembered controller that isn't there
means no buttons at all. Each time a game starts from the Game Library, the
controllers are listed the way the emulator will see them, and a player whose
controller isn't among them gets the one in their place (player 1 the first,
and so on). Button choices stay as they are, and so does a controller that is
connected. The game's log says "Controllers set to the ones connected" when
this happened. PCSX2, DuckStation, RetroArch, PPSSPP and RPCS3 go by place (or
by Steam's own virtual pads) and need none of this.

## A game crashes as it starts, or "can't launch the game path"

Usually the game's file on the NAS was cut off while being copied (a NAS that
filled up part way does this). `cachy-console-games check-files` lists every such
file; copy those games to the NAS again. Cemu's log says "Failed to read hashed
FST block" for a cut-off Wii U image.

## A save never reaches the NAS

Each emulator's saves are looked for where its own settings say (Cemu's
mlc_path, RetroArch's savefile_directory, PCSX2's and DuckStation's memory card
folders, Azahar's SD card, RPCS3's dev_hdd0), and where EmuDeck's links point
otherwise. If an emulator was set to keep saves somewhere else, `cachy-console-games
status` shows the folders it watches.

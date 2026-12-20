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

## Emulators (EmuDeck)

Console mode works with [EmuDeck](https://www.emudeck.com/). Cachy Console
asks before it changes anything of EmuDeck's: the installer and the setup guide
ask when EmuDeck is already installed. If you install EmuDeck later, you're
asked the next time you open the Cachy Console window, open the Game Library,
or start console mode (a **Set up EmuDeck** tile in the Emulation collection).
**Not now** asks again next time.

Saying yes sets every EmuDeck emulator up straight away:

- each one lists the games you download (`~/Emulation/nas-games/<console>`),
- keys, BIOS and firmware found in your NAS library are put where each
  emulator reads them (see [Keys, BIOS and firmware](#keys-bios-and-firmware)),
- opening an emulator from ES-DE's Emulators list asks which game and who is
  playing, so saves follow each player.

Said no by mistake? Turn **Use EmuDeck with Cachy Console** on in
**Cachy Console → Emulators** and press Save: it is set up right away. From a
terminal: `cachy-console-games emudeck-integrate` (`--off` to undo).

No EmuDeck yet:

```
cachy-console emudeck install   # Flathub for your user, then EmuDeck's installer page
cachy-console emudeck status    # what is set up, and what is missing
```

EmuDeck installs the emulators and Steam ROM Manager. Steam ROM Manager adds
every emulator and ES-DE to Big Picture's **Emulation** collection (Library →
Collections) and each system's games to their own collection. It only works
while Steam is closed, so console mode runs it for you in the moment Steam is
closed as it starts, whenever the ROM folders have changed.

**ROMs on a NAS.** Set `EMUDECK_ROMS_FROM` to the mounted NAS folder (laid out
like `~/Emulation/roms`). After each session the new ROMs are copied to the PC,
quietly and at the lowest priority, so games load from a local disk; the next
start adds them to Steam. Nothing is ever deleted on either side.
`cachy-console emudeck sync-roms` copies now.

**Saves on the NAS, like a cloud save.** Set `EMUDECK_SAVES_TO` to a NAS
folder. When you finish playing, saves go to the NAS; when you start, any newer
ones there (from another machine) come back. The newer copy of each file wins,
both ways, and a save either side replaces is kept in a dated folder first:

```
cachy-console emudeck history               # the dated folders, newest first
cachy-console emudeck restore-saves STAMP   # put one back (with no game open)
cachy-console emudeck push-saves            # send them now
```

### Emulators without EmuDeck

Emulators you installed yourself work too, from a package, Flathub or an AppImage
in `~/Applications`: RetroArch, Dolphin, PPSSPP, DuckStation, PCSX2, Cemu,
Azahar, RPCS3 and Eden. The installer finds them, adds the **Game Library** to
the app menu, and sets them up the same way: the folder downloaded games go to is
added to each one's game list, and keys, BIOS and firmware go where its own
settings look. Nothing is asked, since only folders are added and yours stay.

An emulator you install or first open later, or a NAS you connect later, is
picked up within about ten minutes by the save timer
(`cachy-console-games-sync.timer`), or at once with:

```
cachy-console-games emulators-setup          # set them up now
cachy-console-games emulators-setup --list   # only name the ones found
```

An emulator keeps its settings file only once it has been opened, so open a new
one once. EmuDeck's ready-made settings can name a Steam Deck's folders
(`/run/media/mmcblk0p1/Emulation/roms/...`); on any other PC those are changed
to your own ROM folder, or taken out when you have none for that console. To
leave the game lists alone, set `GAMES_IN_EMULATORS=off`.

### Keys, BIOS and firmware

Some emulators need files from the console itself before games start: Switch
`prod.keys`/`title.keys` and firmware, Wii U `keys.txt`, 3DS `aes_keys.txt`,
PlayStation BIOS (`scph*.bin`), Sega CD, Dreamcast and other BIOS. Keep them
anywhere in your NAS games folder (a `BIOS` or `Switch Keys` folder is fine).
As console mode starts, and within ten minutes of a NAS or an emulator being
added, each one is copied to the emulators you have:

| Files | Go to |
|---|---|
| `prod.keys`, `title.keys` | Ryujinx (`~/.config/Ryujinx/system`) and Eden (`~/.local/share/eden/keys`) |
| Switch firmware (a folder of `.nca` files) | Eden, as it is, and Ryujinx, laid out as its own installer does (not while Ryujinx is open) |
| Wii U `keys.txt` | merged into Cemu's `keys.txt` |
| `aes_keys.txt`, `seeddb.bin` | Azahar |
| BIOS files (`scph5501.bin`, `gba_bios.bin`, `bios_CD_U.bin`...) | `~/Emulation/bios`, read by RetroArch, DuckStation and PCSX2, named as their cores expect; and the BIOS folder each one's own settings name, if that is another |
| `PS3UPDAT.PUP` | RPCS3's own installer, which shows a window: run by **Check NAS folders → Put keys and BIOS in place now**, or `system-files --install-firmware` |

A file already on the PC is never replaced, except key files, where a newer
copy replaces the old one and the old one is kept with a date. What an
installed emulator still needs is said too, e.g. "PCSX2 needs a PlayStation 2
BIOS". Now rather than at the next start:

```
cachy-console-games system-files            # copy them now
cachy-console-games system-files --dry-run  # only show what would go where
```

### Your NAS game library

Games stay on the NAS. The **Game Library** tile in Big Picture is a store for
them: browse every game by system with its box art, install one to the PC (with
the save you pick, put straight into the emulator's own save folders), and it
gets a tile of its own. Each player's saves live on the NAS.

1. Connect the NAS: **Cachy Console → Emulators → NAS game library → Connect a
   NAS share**. Type its address (`//192.168.1.20/Share`, `smb://nas/Share` or
   `\\nas\Share`), and a username and password if the NAS asks for one; press
   **Connect** and give your own password once. Or from a terminal:

   ```
   cachy-console games nas-add //192.168.1.20/Games
   cachy-console games nas-add //nas/Games2 --username sam    # asks for the NAS password
   cachy-console games nas-list
   cachy-console games nas-remove //nas/Games2
   ```

   The share mounts at `/mnt/nas/<share>` the first time something looks there
   and lets go after ten idle minutes. The NAS login is kept in
   `/etc/cachy-console/nas/`, readable only by root, never in Cachy Console's
   config. Without polkit, `--print` writes a script to run with `sudo`.
2. The folder of games on the share is found and added to **Games folders on the
   NAS** for you (or name it in the address: `//nas/Share/Game_Roms`). **More than
   one folder** — a second drive when the first fills up, another share —
   goes in the same box separated by `;`:
   `/mnt/nas/games/Game_Roms; /mnt/nas/games2/Games`. Every folder is
   one library; a drive that is off keeps its games listed until it is back.
3. Start console mode and open **Game Library** (Library → Collections →
   Emulation).

**In the Game Library**: Ⓛ Ⓡ switch between *On this PC*, *All games*, each
system, and *Not recognised*; Ⓐ opens a game. A game shows who has saves for it. A game in
more than one region shows once (the region order is `GAMES_REGIONS`), with
the others under **Other versions**; a game on several discs (`(Disc 1)`,
`(Disc 2)` side by side) is one game, downloaded with every disc and started
from a playlist, so the emulator changes discs by itself. The **Check** tab says
whether everything is OK.
**Install** asks who's playing and which save (**Continue my save** from the
NAS, or **Start a new save**), then downloads the game in the background: keep
browsing and install more, they wait their turn. The library's top line shows
the progress, each game's card says **Downloading** or **Waiting to download**,
and its screen offers **Cancel the download**. When it's done the save is put in
place and the game gets its tile. (Downloads stop if the Game Library is
closed.) **Remove from this PC** deletes the copy; its saves stay on the NAS.

**Not enough space:** the Game Library offers to remove games whose saves are
all on the NAS, the one played longest ago first, until the new one fits. A game
whose last save hasn't reached the NAS is never offered.

**On a game's own tile**, Play asks who's playing (and which save, when the save
on the PC is someone else's), starts EmuDeck's emulator, and when you quit,
sends your save to the NAS. With **Remove after playing** the game is then
deleted from the PC (its tile goes the next time the Game Library opens); with
**Keep on this PC** it stays. Ⓨ switches that per game.

If the NAS is off when you finish, the save stays on the PC, the game is kept
until it is safe, and the save is sent the next time console mode starts.
Nothing is ever deleted to make room for another player's save: what was there
is kept in `~/.local/state/cachy-console/games/stash` for 30 days.

```
cachy-console games status          # library, players, saves not sent yet
cachy-console games scan            # read the NAS again; lists folders it left out
cachy-console games list            # every game, its id, and whether it is on the PC
cachy-console games players rename "Player 2" Sam
cachy-console games remove ID       # delete a game's copy now (its saves stay on the NAS)
cachy-console games tidy --days 60  # remove games not played for 60 days (--dry-run to see)
cachy-console games health         # is everything OK? (the Game Library's Check tab)
cachy-console games send           # send saves that couldn't reach the NAS
cachy-console games setup          # find the NAS on the network and connect it
```

#### Carry on anywhere, and co-op

**Carry on where you stopped.** Each save that reaches the NAS notes who played
what, when and on which device. Open the Game Library on another device and it
first offers **Carry on with Super Metroid — Alex, 10 minutes ago on Steam
Deck**: one press downloads the game if needed and starts it with that save, no
questions. **Not now** opens the library and doesn't offer it again. Name each
device with `GAMES_DEVICE_NAME` ("Living room TV"); otherwise its computer name
is used (a Deck's is shown as "Steam Deck").

**New games show up by themselves.** While the Game Library is open it looks at
the NAS folders every minute (just when each last changed, a few dozen quick
looks); when one changed, it reads the library again and the new games appear in
the grid, where you are, with "New on your NAS: …" at the top. A game still being
copied says so if you try it before the copy has finished.

**ES-DE.** Every game on the NAS is in ES-DE's **NAS Game Library**, a folder per
console, and each console is also on ES-DE's first page with the theme's own
picture for it (GameCube, Wii U, …): picking a game there copies it here and
plays it, as the Game Library does.

**A game file that was cut off.** A copy to a NAS that filled up part way leaves a
file that looks fine but stops short; the game then can't be opened, or crashes
when it reads past the end. Most game formats (Wii U .wux/.wud, Switch .nsp/.xci,
3DS .3ds/.cia, GameCube/Wii .rvz/.gcz, .chd, .cso, PlayStation .iso, .7z and .zip)
say in their header how big they are, so such a file is found before it is copied
or started and said plainly ("only 2.3 GB of 2.7 GB -- copy it to the NAS
again"); the Check tab lists them, and so does `cachy-console-games check-files`.

**More than one drive.** When the NAS fills up, give the library and the saves
another drive: make the same layout (a `Game_Roms` folder with console folders,
and a `saves` folder) on another share and connect it with `cachy-console-games
nas-add smb://nas/OtherShare/Game_Roms`. It uses the login of the share already
set up on that NAS, adds the games folder to the library and the `saves` folder
after the others. Games from every drive show together. A save whose drive is
full moves on to the next drive with room, whole and checked first; if every
drive is full, the save waits on this PC and is sent once there's room.

**Switch updates and DLC.** Put a Switch game's update and DLC files anywhere
in or under the Switch folder on the NAS (a "DLC" or "Updates" folder, or a
folder per game). They're matched to the game by the title id in the file
name, or inside the file when the name has none, and downloaded with it: the
newest update and every DLC. Eden is pointed at them (its external content
folders, also the NAS's update and DLC folders themselves) and applies them
itself, so nothing is installed by hand. The game's screen says what
comes with it.

**Play online.** A GameCube or Wii game's screen in the Game Library has **Play
online**: it asks who's playing, downloads the game if needed, and opens Dolphin
with that player's name as the NetPlay nickname and the traversal server set
(friends join with a code, no router setup) -- for that run only. In Dolphin:
Tools → Start NetPlay, then Host (pick the game, share the code) or Join (enter
a friend's code); Tools → Browse NetPlay Sessions lists public games anyone
can join. Everyone needs the same game file and Dolphin version. Online play
doesn't change saves. The Game Library comes back when Dolphin closes.

A Switch game's screen has **Play online** too, through Eden's online rooms,
for games with local wireless (LAN) play such as Mario Kart 8 Deluxe. The game
starts as usual (the player's save fetched first, sent to the NAS after), with
Eden in a window so its menus can be reached and the player's name as their
name in rooms. In Eden: Multiplayer → Browse Public Game Lobby (join a room)
or Direct Connect (a friend's own room), or Emulation → Multiplayer → Create
Room to host (friends outside your home need port 24872 forwarded on your
router). Then pick the game's local wireless play. Everyone needs the same
game version. Games that need Nintendo's own servers can't be played online.

**Eden for the Switch.** Eden is the Switch emulator: with EmuDeck and
**Keep the emulators up to date** on, Cachy Console installs it when missing
(EmuDeck no longer does), with its launcher, the Switch keys and firmware from
the NAS, and its game folders, and keeps it up to date
(`cachy-console-emulators eden` does it at once). Ryujinx, if installed, stays
on the PC but is no longer used for Switch games, updated or set up.

**Co-op.** With two or more controllers connected, a game asks **Anyone else
playing?** before it starts. Whoever picked their name is player 1, on the
controller they pressed with; to join, pick your name and press Ⓐ on *your own*
controller. Steam's controller order is then set to match, so each controller
drives its own player in the game. The save is player 1's. A controller that
can't be told apart from another of the same kind (no serial, same name) keeps
Steam's order. Its last co-op partners are shown with a carry-on offer.

#### Controllers: players and buttons

Open **⚙ Controllers & players** at the top of ES-DE's NAS Game Library (or Ⓨ in
the Game Library, or `cachy-console games controllers`).

- **Players.** Every game and emulator sees Steam's controllers in one order.
  Pick a player to make it player 1, 2, 3 or 4: another controller joining is
  the next player.
- **Buttons, per emulator.** **Open <emulator>'s controller settings** opens
  the emulator by itself, says where its controls are, and with your
  controllers already matched (player 1 is the primary controller set in
  Settings → Controllers). DuckStation and PCSX2 open in their Big Picture
  mode, worked with a controller; the others open their window (in console
  mode the Steam Controller's right trackpad is a mouse). When it closes with
  the buttons changed, the Game Library offers to keep them as a layout. Or
  change them in the emulator any time, then **Save its buttons now** under a
  name. Save as many layouts as you like.
  **Use for every game** picks the one games use; buttons not saved are kept
  as "Previous buttons" first, so nothing is lost. For Dolphin, Cemu and
  Azahar and melonDS, **Add ready-made** gives EmuDeck's Xbox or Nintendo button
  positions.
- **Buttons, per game.** When an emulator has two or more layouts, a game asks
  once which it plays with, and keeps it (change it on the game's page in the
  Game Library). It is put in place just before the game starts and the usual
  one comes back after; a change made to the buttons while that game ran is
  kept in its layout.
- **Kept.** EmuDeck's AutoMap resets Dolphin's, Cemu's and Ryujinx's buttons
  every time they start; saving a layout turns that off for that emulator, so
  your buttons stay. `cachy-console-controllers automap dolphin on` hands it back.
- **On the NAS.** Layouts, and which game uses which, are kept beside the
  saves folder (`<saves>/.cachy-console/controllers`), so every PC has them. The newer copy
  wins; a layout deleted on one PC is deleted on the others.

RetroArch keeps its own layouts per game: in a game open the Quick Menu, then
Controls → Manage Remap Files → Save Game Remap File.

```
cachy-console-controllers list               every emulator's layouts
cachy-console-controllers save dolphin "Mario Kart"
cachy-console-controllers use dolphin "Xbox style"
cachy-console-controllers sync               to and from the NAS now
```

#### In each emulator's own game list

Games always play from this PC: download one first from the **Game Library**
(its tile in Steam's Emulation collection: **Install** copies it here, **Play**
copies it and starts it) or from ES-DE's **NAS Game Library**. Downloads go to
`~/Emulation/nas-games/<console>/` (**Where downloaded games go on this PC**).

Each emulator opened on its own lists that folder for its consoles: Dolphin
(GameCube, Wii), Cemu (Wii U), Eden (Switch), DuckStation (PlayStation),
PCSX2 (PlayStation 2), Azahar (3DS), PPSSPP (PSP, pinned in its browser) and
RPCS3 (PS3). RetroArch gets a "<console> (Downloaded)" playlist for each console
it plays, each game opening with the core EmuDeck picked; a playlist you made
is never touched. A game is listed as soon as it is downloaded, and gone once
removed. File dialogs get "Downloaded games" in their side bar. Wii U disc
images (`.wux`, `.wud`) need their key: a `keys.txt` anywhere in the Wii U
folder on the NAS is added to Cemu's. A game started from an emulator's own
list keeps its save on this PC only; start it from the Game Library or ES-DE
for your save to follow you. (**Show downloaded games in each emulator's own
list**, `GAMES_IN_EMULATORS`.)

EmuDeck's AutoMap rewrites Dolphin's, Cemu's and Ryujinx's buttons each time
one starts, and says so in a popup. Cachy Console switches it off once per
emulator, keeping the buttons it had set as the "EmuDeck automatic" layout
(**Controller buttons in Dolphin, Cemu and Ryujinx**, `EMUDECK_AUTOMAP`).

#### Where saves go

Every emulator's saves go into one folder on the NAS (**Where game saves go
on the NAS**; empty means `saves` inside your games folder), sorted by console:

```
saves/
  snes/Super Metroid (Japan, USA) (En,Ja)/Alex/retroarch/saves/….srm
  gamecube/Super Smash Bros. Melee (USA)/Alex/dolphin/…
  psx/Crash Bandicoot (USA)/Sam/duckstation/…
  .cachy-console/      players and button layouts
```

A console folder you already have under a usual name (`psx`, `gamecube`,
`PlayStation 1`) is used as it is. Each player's folder has `save.json`
(when, where and which version it was last saved) and `history/`, where every
replaced save is kept, dated, with the device it came from.

**Played in two places.** Each save on the NAS has a version number, and each
device remembers the version it last had. A device that sends a save made
from an older version than the NAS has (the handheld played offline in the
car, then the PC played too) never overwrites it: both are kept, and the next
time that player picks the game, **your save changed in two places** asks
which to carry on with. The other goes into the history. Clocks don't decide,
so a device whose clock is wrong can't lose a save.

**Older saves.** The save question offers **Older saves…**, and the game's
screen in the Game Library has **Saves**: pick a date and it is put back; the
save it replaces goes into the history too, so that can be undone. The newest
20 are kept, then one a month. From a terminal:
`cachy-console-games saves-history PLAYER ID [--restore STAMP]` and
`saves-resolve PLAYER ID [--keep current|NAME]`.

**Which game.** Each save also records the game's own fingerprint (a
cartridge's checksum, a GameCube or Wii disc's id), so a ROM named differently
on another device (the Pocket's card, say) still finds its save. The address can be typed as the file manager shows it, e.g.
`smb://nas.local/Games/saves`, once that share is connected.

**Saves already on the NAS.** Saves put there before, by hand or by an older
EmuDeck copy (`psx/Crash (USA).srm`, a RetroArch save state,
`gamecube/…/GC/USA/01-GZLE-….gci`, a Wii save in `Wii/title/…`), are found
and matched to their game: by file name, or for GameCube and Wii by the disc's
own id. They are listed in the Game Library's **Saves** tab and on the game's
screen, and the save question offers **Use the save found on the NAS**: it
becomes that player's save, put where their emulator reads it (a RetroArch
PlayStation card works in DuckStation too). The files found are never moved or
changed. `cachy-console-games saves` lists every save on the NAS.

#### Setting up a NAS

**Cachy Console → Emulators → Connect a NAS share**, then **Check NAS
folders**. It says in plain words what is where -- the games folder and each
console in it, folders it left out and why, the saves folder, keys and BIOS,
and games that are only on this PC -- and offers the next step as a button:

- **Make a games folder on the NAS**, when the share has none: a folder per
  console this PC plays, `saves`, `BIOS`, and a note saying what goes where.
- **Add the missing console folders** to a games folder you already have.
- **Copy this PC's games to the NAS**: games in EmuDeck's ROM folders that the
  NAS doesn't have (nothing on the NAS is replaced).
- **Put keys and BIOS in place now**.

From a terminal: `cachy-console-games nas-check`, `nas-prepare <folder>`,
`nas-upload [--dry-run]`.

**No NAS set yet?** The Game Library starts with its own setup: it finds the
NAS on your network by itself (as a file manager does), lists its shares, asks
for the login if it needs one, connects it and finds the games folder on it.
Players already on the NAS are there straight away. In a terminal:
`cachy-console-games setup --text`. Connecting asks for this device's own
password once, to set the share up; that window can't show inside Steam's
Game Mode, so do the first setup on the desktop.

#### On a Steam Deck, or another device

The same Game Library and saves work on a second device, so you can carry on
a game where you left it:

```
./install.sh --games-only     # the default on SteamOS
cachy-console-games setup     # find the NAS, pick its share
```

That installs only the games part, in your home folder: nothing needs sudo,
and SteamOS's read-only system is left alone. Steam's own Game Mode stays as
it is. You get:

- **Game Library** in Steam's library (after Steam's next start) and in the app menu
- the same players, saves and save history as every other device, with saves
  shown as made on "Steam Deck"
- saves made offline (on a trip, say) sent by themselves every few minutes once
  the NAS is reachable again; played elsewhere meanwhile, both are kept and
  you're asked which to keep
- the Analogue Pocket sync when its card goes in

GTK for Python (`python-gobject`) is needed for the screens; the installer and
`cachy-console-games health` say if it is missing. Not tried on a real Deck yet.

#### RetroAchievements

Optional, and off until you turn it on. With it on, the Game Library has an
**Achievements** tab (your games, how far you are in each, and every
achievement with its badge), and a popup shows over the game the moment you
unlock one, with its name, description and points.

1. **Cachy Console → Achievements**: tick **Use RetroAchievements**, fill in your
   RetroAchievements username and **Web API key** (on retroachievements.org,
   Settings → Keys), and press **Save**. It checks them with RetroAchievements
   and says whether they worked; they're kept (readable only by you) only if
   they did. Your password is never asked for or kept.
2. **Sign in once in RetroArch** (Settings → Achievements). Cachy Console takes
   that sign-in to Dolphin, PCSX2 and PPSSPP and turns achievements on in each;
   DuckStation asks you to sign in once by itself. The Achievements tab in
   Settings shows which emulators are signed in.

The emulators earn the achievements themselves, as RetroAchievements asks; Cachy
Console only reads your progress. Its popup replaces the emulators' own, so you
don't see two; turn RetroAchievements off and theirs come back.

From a terminal: `cachy-console-achievements status`, `sync`, `recent`, or
`popup "Test"` to see the popup.

#### Saves go up as soon as you save

A small background service (`cachy-console-saves.service`) watches the save
folders of the games on this device. Save in the game, or let it autosave, and
about half a minute after it stops writing that save is on the NAS as the
player's save -- while you're still playing, and however the game was started
(the Game Library, a Steam tile, ES-DE, or the emulator's own list). Away from
the NAS, it waits and goes as soon as the NAS is back. Each save sent is a new
version, so it's never mixed up with one from another device. Switch it off with
**Send each save to the NAS as soon as the game saves** (`GAMES_SAVE_WATCH`).
Ryujinx and xemu, which keep every game's saves in one place, still send when the
game is closed from the Game Library.

#### Finding a game

**On this PC** is split into a section per console, in order; ↓ at the end of
one moves straight into the next. **Search** works on every list: the View
(Select) button, or `/` or Ctrl+F on a keyboard, opens a box at the top; type
with Steam's on-screen keyboard (Steam + X) or a real one and the cards narrow
as you type. Ⓐ or ↓ goes back to the cards with the search kept; Ⓑ clears it.

With RetroAchievements on, each card on **On this PC** shows 🏆 unlocked / total
for that game (gold when you have them all). Games are matched to
RetroAchievements by the ROM's own fingerprint where the format allows (Game Boy,
GBA, NES, SNES, N64, Genesis, Master System, Game Gear), otherwise by title.

#### Who plays on this device, and the newest saves

**Who plays on this device** (Cachy Console → Emulators → Games on your NAS,
`DEVICE_PLAYER`): pick a player and their games start without the Who's
playing? screen, and their saves are the ones this device keeps up to date.
Someone else playing: press Ⓑ on the next screen for the full list. "Ask each
time" suits a device everyone shares.

**The newest saves, kept on each device** (`GAMES_FETCH_AHEAD`, on). Every few
minutes, while the NAS is reachable, each game on the device gets its player's
newest save from the NAS: a Deck picked up for a trip carries on from what you
played on the TV last night, without the NAS. A save is never lost doing it:

- Versions decide, never file times: each save on the NAS has a number that
  goes up by one each time it's sent, and each device remembers the number it
  last had. Only a higher number is fetched.
- A save that changed on the device and never reached the NAS (played offline,
  or in the emulator outside Cachy Console) is sent first. If the NAS moved on
  meanwhile, both are kept and you pick one the next time you play.
- A game whose emulator is open is left until it closes, and whatever a fetch
  replaces is put aside first, as at the start of a game.

`cachy-console-games fetch` does it now.

#### Analogue Pocket

Put the Pocket's microSD card in this PC and its saves are synced with the NAS
by themselves (a notification says what moved; eject the card before taking it
out). Game Boy, Game Boy Color, GBA, NES, SNES, Master System, Game Gear and
N64 (with its Controller Pak). Where the Pocket's cores and RetroArch keep a
save differently (N64, the size of a GBA save) it is turned into the other's
form on the way; a file in a form that isn't known is left alone, and said.

- A save played on the Pocket goes to the NAS as that player's save; the next
  time the game is played here it comes down, as from any other PC.
- A save played here, or on any other device, is offered for the card, for
  every game whose ROM is on it: a popup asks whether to add the new saves, also
  while the card stays in the PC. "Not now" is remembered until there is a newer
  one. (With Retro Game Library's card helper installed its window asks, for
  every handheld's card, with the games to tick.)
- The card's old save is kept before it is replaced. A save that can't be
  copied is said in the notification, with the reason.
- Played on both since the last sync: neither is overwritten. The card keeps
  its save, the NAS keeps both, and the next time the game is played here you
  are asked which to keep; the one picked then goes onto the card too.
- Saves are matched by ROM name, or by the ROM's checksum when the Pocket's
  copy (`Assets/<console>/common/`) is named differently. A save for a game the NAS
  does not have yet is kept under its name, ready for when it is added.
- Whose saves: **Cachy Console → Emulators → Whose saves are on the Pocket**,
  a list of your players (`POCKET_PLAYER`). "Whoever plays on this device"
  follows **Who plays on this device** below.
- Which save is newer is never decided by the Pocket's clock (it can be
  anything after time away, and the card's file times carry no time zone).
  For each save, the PC remembers what the card and the NAS held the last
  time the card was here; whichever side changed since then goes to the
  other. Only when both changed is it a choice, and then both are kept.
- `cachy-console games pocket --dry-run` shows what a sync would do;
  `cachy-console games pocket` syncs now, both ways, without asking.

Cartridge saves stay on the cartridge, and Memories (save states) are the
Pocket's own; neither is synced.

#### Laying out the NAS

Any layout with folders named after systems works: `Nintendo/n64`,
`playstation/PlayStation 1`, `SNES`, `GameBoy Advanced`… This is the layout
that always works, Jellyfin-style:

```
Games/                                  GAMES_LIBRARY
  library.json                          optional, see below
  snes/                                 a system: EmuDeck's folder name, or its usual name
    Super Metroid (USA).sfc             a game that is one file
    Super Metroid (USA)-cover.png       optional pictures beside it: -cover -hero -logo -banner
    Chrono Trigger (USA)/               or a folder per game, copied whole
      Chrono Trigger (USA).sfc
      cover.png  hero.png  logo.png     optional pictures (also poster, fanart, clearlogo…)
      game.json                         optional: {"title": "…", "launch": "file to start"}
  psx/
    Final Fantasy VII (USA)/            several discs: one folder with an .m3u playlist
      Final Fantasy VII (USA).m3u
      Final Fantasy VII (USA) (Disc 1).cue / .bin …
  switch/
    Super Mario Odyssey [0100000000010000].nsp   updates and DLC beside it are copied,
                                                 not listed as games
```

System folder names: EmuDeck's (`nes snes n64 gb gbc gba nds n3ds gc wii wiiu
switch psx ps2 ps3 psp psvita xbox xbox360 genesis mastersystem gamegear segacd
sega32x saturn dreamcast mame` and the rest of `~/Emulation/roms`), or the usual
names (Super Nintendo, GameCube, PlayStation 2, Game Boy Advance, 3DS, Mega
Drive…). Name files as No-Intro and Redump do ("Title (Region)") and box art is
found on its own.

`library.json` at the top of the library is shared by every PC that reads it:

```json
{
  "folders": {"My Arcade": "mame", "Sega/Old Stuff": "genesis"},
  "ignore":  ["PC Decomps", "Nintendo/Switch 2"],
  "games":   {"snes/Chrono Trigger (USA).sfc": {"title": "Chrono Trigger"}}
}
```

`folders` names a folder by its name or by its path in the library; `ignore`
leaves folders out; `games` renames a game or picks which file it starts. The
Game Library's **Not recognised** list, and `cachy-console games scan`, show
every folder with files in it that was left out.

**Pictures** come from the NAS first, then (unless **Box art from libretro** is
off) from libretro's free thumbnail collection, matched by the game's file
name. A game with neither gets a title card in its system's colour.


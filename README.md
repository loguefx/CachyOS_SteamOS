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
| Hold **Select** (View, Share, Minus) for a second in a Game Library game | Pauses the game and opens its menu: **Resume**, **Save state**, **Load state**, **Achievements**, **Take a screenshot**, **Change controls**, **Quit to the Library** |

The in-game menu works in console mode with every emulator. Save and load
state follow the slot picked in the emulator (Dolphin, PrimeHack, PCSX2,
DuckStation, PPSSPP and RetroArch), and Azahar's quick save. Change controls opens the
emulator's own controller-friendly menu where it has one (PCSX2, DuckStation,
PPSSPP, RetroArch). melonDS gets save and load state too (its slot 1).

PC ports get the menu as well. Ports with their own settings menu (Ship of
Harkinian, 2 Ship 2 Harkinian, Starship, Mario Kart 64 PC Ultimate and the
other Harbour Masters-based ports) have **Port settings**: it opens that menu
(F1) over the game, where their randomizer, online and enhancement options
are, all usable with the controller.

**Graphics** (Dolphin and PrimeHack) sets the game's resolution (native up to
6×, 4K) and widescreen hack, for that game only. They are kept in Dolphin's
own per-game settings, so Dolphin's other settings stay as they are, and
"Dolphin's setting" puts one back to Dolphin's own. **Done** closes the game
and brings it back at the same spot with them, as Change controls does.

**Achievements** (with RetroAchievements on in Settings) lists the game's
achievements over the paused game, unlocked first, with how many you have and
your points; ↑↓ scroll, Ⓑ back to the menu. It is looked up fresh each time,
so one unlocked a minute ago shows.

**Quick Resume** (GameCube and Wii, in Dolphin and PrimeHack; `QUICK_RESUME`,
on by default): **Quit (your spot is kept)** keeps the game's exact spot, and
the next time you play it, from the Library or its Steam tile, it carries on
from there. A state brings back the game's memory as it was, so the spot is
only used while your save files are byte for byte what they were at that
quit. Played since, here or on another PC, another save, or the game with
mods instead, and the spot is dropped and the game starts from your save as
always, so an old spot can never write over a newer save. Each player has
their own. A game that came back to its spot has **Start from your save
instead** in its menu.

Dolphin, PrimeHack, Cemu, Eden and Azahar get Cachy Console's own **Change controls**
screen instead. It lists player one's buttons (A → the button on your
controller). Pick one with A, then press the button you want for it. **Done**
starts the game again with the new buttons, and **Put back how they were**
undoes your changes on this screen. The emulator is closed while its controls
change:

- **Dolphin** comes back at the exact spot. It keeps a hidden save state for
  this, and your own state slots are left alone.
- **Cemu, Eden and Azahar** have no state the menu can keep, so the menu asks
  first: anything not saved in the game itself is lost.

Screenshots go to **Pictures › Cachy Console › the game**, and the Game
Library's **Screenshots** list shows them by game, newest first, with the
selected one beside the list: Ⓐ opens it over the whole screen (◀ ▶ the
others), Ⓨ deletes it after asking. They are copied to `Screenshots/<game>/`
in the NAS library after each game and when the Library opens
(`SCREENSHOTS_TO_NAS`, on by default), each copy checked byte for byte before
it counts, so every PC's Game Library shows every PC's screenshots. Deleting
one asks first and then removes it from this PC and the NAS. Quit
closes the emulator its own way, so the save goes to the NAS as usual. A tap of
Select still reaches the game, and EmuDeck's Select + button hotkeys keep
working. To do this, Cachy Console adds Page Up, Page Down, Scroll Lock and
Pause to those emulators' hotkeys. In Azahar it uses Page Up and Scroll Lock,
because Page Down leaves full screen there. `GAME_MENU=off` in the config turns
the menu off.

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
- **HDR in console mode only** — pick *On in console mode only* and the TV
  switches to HDR when console mode starts and back to SDR when you leave;
  your desktop never stays in HDR
- **Your NAS games, playable from the couch** — a Game Library that downloads
  them, starts the right emulator and keeps each player's saves on the NAS. It
  works with EmuDeck, or with emulators you installed yourself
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

`first-run` opens the **setup guide**: a short window that asks which screen
is the TV, plays a test sound on the output you pick, asks which controller is
player one, and offers HDR and the extras. It then enables the Steam-button and
audio services, saves the display, and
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

1. `sudo pacman -S --needed git steam gamescope sdl2 libpulse xorg-xprop tk python-gobject gtk3 python-pillow cifs-utils libnotify rsync`
2. Clone this repo to `~/CachyOS_SteamOS` (or update it if it is already there)
3. Run `./install.sh`, which checks for anything still missing (and offers to
   install it), copies the commands into `~/.local/bin`, enables the user
   services, and walks you through choosing a display
4. If you have any emulators, add the Game Library and set them up: each lists
   the games you download to this PC (`~/Emulation/nas-games/<console>`) and
   gets its keys, BIOS and firmware from your NAS. With EmuDeck it asks first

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
sudo pacman -S --needed steam gamescope sdl2 libpulse xorg-xprop tk \
    python-gobject gtk3 python-pillow cifs-utils libnotify rsync
# optional, AUR:  paru -S libextest-git
git clone https://github.com/loguefx/CachyOS_SteamOS.git
cd CachyOS_SteamOS
./install.sh
```

### On a Steam Deck (games and saves only)

```bash
git clone https://github.com/loguefx/CachyOS_SteamOS.git
cd CachyOS_SteamOS
./install.sh            # on SteamOS this is --games-only: nothing needs sudo
cachy-console-games setup
```

The Game Library and every player's saves, shared with your other devices
through the NAS; Steam's Game Mode stays as it is. See
[docs/using.md](docs/using.md#on-a-steam-deck-or-another-device).

### Expansions

Optional parts you can add when installing (`./install.sh` asks) or any time
later in **Cachy Console → Expansions**:

- **Decomps & PC ports**: play a game from your NAS as a native PC port
  (decompilations, recompilations and remakes). On a game's page, **Play as a
  PC port** asks how you want to play (on your own, co-op on this PC, or
  online with friends) and offers the best port for it. Nothing is set up
  until you pick one: the port is made from your own copy of the game, which
  is checked first when the port needs one exact version, and only the
  ports you set up are kept up to date. Works with Quiver Launcher's
  catalog; only builds it verified are used, each checked against its pinned
  checksum, and no game files are ever downloaded. Each port you set up gets
  its own tile in Steam, and its saves sync to the NAS per player like every
  other game's. **PC Ports** in the sidebar lists them all, by game; Ⓨ
  there filters them: **Online co-op** (ports the catalog says play co-op
  online), **Any online play** (co-op or versus) and **Co-op on this PC**.
  The online filters also list the catalog's online ports for games not in
  your library yet, under their own heading: put your own copy of the game
  on the NAS and it can be set up.
  Once a game's port is set up, **Play as a PC port** on the game's page goes
  straight to it, and the port keeps its own saves (`PC Ports` saves, apart
  from the emulator game's). **Set up a port for every game** (in PC Ports)
  and **Set up every port that takes mods** (in PC Ports and Mods) ask once,
  then set up one port for each of your games that has none yet, the best for
  this PC, one at a time in the background while you keep browsing; a game
  file a port can't use is skipped and said.
  When your copy isn't the version a port needs, its page says what yours
  is (the Europe version, revision 1, an encrypted 3DS copy…) and which
  other port takes it. An N64 ROM in another byte order (.v64, .n64) is
  still the right game: the port gets a copy put in order, and the file on
  your NAS stays as it is. Ports that make their game data from your ROM on
  their first start (Mario Kart 64 PC Ultimate, Spaghetti Kart and the other
  Harbour Masters-based ports with a `config.yml`) get your ROM, checked,
  beside their program, and their one question on that first start
  ("Generate one now?") is answered for you, so it never asks you for a
  file. A port set up before this gets your ROM the next time it starts. The
  ROM and the game data made from it are never synced as saves. The same goes for GameCube and Wii discs packed
  as RVZ, WIA, GCZ, WBFS or CISO: when a port wants the whole disc (.iso),
  Dolphin's own tool makes it on this PC, it is checked against what the port
  needs before the port uses it, and the packed file on the NAS stays as it
  is (a GameCube disc takes 1.4 GB). In **Controllers**, the Recompiled
  N64 ports and 2 Ship 2 Harkinian are listed with the emulators: set the
  controls in the game's own menu, save them as a layout there, and switch
  between layouts or use them on your other PCs (through the NAS).
- **Mods for PC ports**: **Mods** in the sidebar works like a store. Pick a
  game, browse its port's mods on Thunderstore and GameBanana (whichever the
  port's catalog entry names, most popular first, grouped: randomizers, new
  modes and co-op first, then fixes and improvements, looks, characters, and
  last the helper mods other mods need; GameBanana files are
  checked against its checksum and virus check, and a mod with several files
  asks which) and add one with Ⓐ: it and every mod it needs go to
  `Mods/<console>/<port>/` on
  the NAS, so every PC has them. A port's page then offers **Play with mods**
  and **Play without mods**, and its Steam tile plays the way you last
  chose. Mods are only put in the port for a game with mods and taken out
  after, so without mods it is always the game as it came. A game with mods
  has its own save on the NAS (`<port> (mods)`), started from a copy of your
  normal save or fresh, so the normal save is never touched. Mods are
  updated once a day (or with **Update all**), keeping which ones are on.
  Your own mods dropped into that NAS folder show up too. Mods come from
  their authors, not checked by Cachy Console.
- **Mods for emulator games** (off unless **Mods for emulator games**,
  `EMULATOR_MODS`, is switched on in Settings: PC ports take mods most
  reliably; mods already added stay on the NAS and a modded save is kept
  either way): the same for Switch games in Eden, 3DS games
  in Azahar, and GameCube/Wii texture packs in Dolphin. **Mods** on a game's
  page (or **Find mods for a game** in the Mods tab) browses GameBanana for
  it, grouped so the mods that change how the game plays come first
  (randomizers, co-op and online, new levels and quests, challenges), then
  looks and performance, characters and skins, and last other controllers'
  button icons and menu swaps; most downloaded first in each group. Save-file
  "mods" are listed but can't be added: modded play keeps its own saves. A
  mod with several files asks which. For a game that isn't on this PC every
  mod is still shown, and adding one asks to download the game first; the
  mod is added once the game is here. Each file
  is checked against GameBanana's checksum and must have passed its virus
  check, and a mod the emulator can't load is refused. Mods are kept in
  `Mods/<console>/<game>/` on the NAS and put where the emulator loads them
  (by the game's title or disc id) only for a game with mods, then taken
  out; Dolphin's custom textures are switched on for that game only and its
  settings put back exactly. A game with mods has its own save
  (`<game> (mods)`), and the save not being played is always on the NAS
  first: a game never starts while it can't be. Updated once a day
  (`GAMES_MODS_UPDATE`), keeping which mods are on.
  - **Wii U (Cemu)**: Cemu's community graphic packs, matched by the game's
    name (a pack with resolutions asks which), and GameBanana's. They go in
    Cemu's `graphicPacks/cachy-console/` and are switched on in Cemu's
    settings for a game with mods; afterwards only those entries come out,
    so anything Cemu or you changed stays. A mod that is a `content/` folder
    of game files is made into a graphic pack when played, with the game's
    title ids from Cemu's own game list (so play it once without mods first).
  - **Wii (Dolphin)**: texture packs, Riivolution patches (most level mods):
    Dolphin starts the game through a mod descriptor, with each option on
    its default, the patch's save redirect left out so the game with mods
    keeps its own save where Cachy Console follows it; and mods that replace
    the game's files (most character and kart mods), from a copy of the
    game's own partition, as for GameCube below. With both on, the patches
    go over that copy.
  - **GameCube (Dolphin)**: texture packs, and mods that replace the game's
    own files. For those (and Wii's), the disc's files are copied once (with Dolphin's
    `dolphin-tool`) into `nas-games/.modded/<game>/clean/`, never changed
    after; each game with mods is a fresh folder of links to that copy with
    the mods' files linked over theirs, which Dolphin starts from its
    `sys/main.dol` and which goes afterwards. Where each file goes is read
    from the disc's own file list, so a mod that fits nowhere says so before
    it downloads. One-disc games only; the copy goes when the game is
    removed from the PC.
  - **PlayStation (DuckStation) and PS2 (PCSX2)**: texture packs, by the
    serial read from the disc, in `textures/<serial>/replacements/`, with
    texture replacement on for that game only (PCSX2's setting is for every
    game, so it is on only while that game runs, then set back).
  - **Cartridge games in RetroArch** (NES, SNES, N64, Game Boy, Genesis…):
    ROM hacks and translations (`.ips`, `.bps`, `.ups`), one at a time. The
    patch is put beside the game's copy on this PC, named after it, and
    RetroArch applies it as the game loads; the game's file never changes.
    A `.bps` or `.ups` made for another version of the ROM is refused, since
    it would only garble the game. Drop your own patches (from
    romhacking.net, say) in the game's `Mods/` folder on the NAS.
  Settings changed for a game with mods are put back key by key, never by
  rewriting the file. Before anything is downloaded, GameBanana's list of
  what is in the mod is checked: one the emulator can't load says so (and
  shows as **Can't use** in Find) instead of downloading. A game is matched
  to GameBanana's page for its console ("Xenoblade Chronicles (Wii)" is not
  the Switch game). A Switch game whose file name has no title id
  (`[0100…]`) learns it from Eden the first time it is played without mods.
  Mods you drop into the emulator's own folder are kept, under **Added by
  hand**, switched off, and copied to the NAS.

The Game Library's sidebar is split into **Games**, **Online** and
**Achievements**. Ⓛ Ⓡ move between them, or ◀ from the page's left edge
puts the cursor on the sidebar (↑ ↓ to pick, ▶ or Ⓐ back into the page).
Holding a direction scrolls. Online lists every open public lobby, grouped by
emulator (Dolphin NetPlay, Eden rooms, PC ports with online play) and then by
game, yours first: join one with Ⓐ, or host your own. **Create a lobby** at the
top lists every game of yours that plays online (GameCube and Wii through
Dolphin NetPlay, Switch through Eden rooms, PC ports with online play); pick
one to host it, and a game only on your NAS downloads first. Not every game
plays well online (a NetPlay game can drift apart; a Switch game needs local
wireless play), so after an online game the Library asks **How did it go?**:
**It worked** or **Had problems** is kept per game in the NAS library
(`.cachy-console-online.json`), so every PC knows. Create a lobby lists the
games that worked first (✓), then the ones not tried yet, and the ones that
had problems last (still there to try). Lobbies for games you
don't have are there to look through but can't be joined; joining a game that
is only on your NAS asks to download it first. Dolphin never lets anyone join
while the host's game is running: a lobby opens again when the host goes back
to Dolphin's NetPlay window. Such a lobby says **Wait**: pick it and the
Library asks who's playing, downloads the game if it isn't here, then looks
at the lobby every few seconds and joins the moment the match ends (Ⓑ stops
waiting; it gives up after 45 minutes or if the host stops). Hosting a Dolphin game
asks who can join: friends with your code (not listed anywhere) or anyone
(listed in Dolphin's public games under the game's name). The code is shown
on the TV; a friend with Cachy Console types it in **Join a friend** with the
controller, and on Windows in Dolphin's own NetPlay window.

```bash
cachy-console-expansions add decomps     # or: list, update, remove
cachy-console-decomps list --owned       # ports of games you have (--online, --kind decomp)
cachy-console-decomps install SLUG       # build to the NAS, set up here with your game file
```

## Using it

Press the Steam, PlayStation, Xbox or Home button twice on a controller. That
is the point, and the only thing most people need. To leave, open the Steam
menu and pick **Power → Switch to Desktop**; your ordinary Steam comes back,
minimised to the tray.

From a terminal:

```bash
cachy-console            # start console mode
cachy-console exit       # back to the desktop
cachy-console settings   # the Cachy Console window: display, audio, controllers, TV
cachy-console status     # check everything, and show what would run
cachy-console report     # save a bug report to a file
cachy-console update     # update to the latest release (--check only looks)
cachy-console cpu-power on  # show CPU watts in the performance overlay
cachy-console realtime on   # smoother frame pacing under load (gamescope --rt)
cachy-console help       # every other command
```

More in [Using cachy-console](docs/using.md): voice chat and Spotify on the
TV, the trackpad, and getting out of a stuck session.

## Getting help

1. `cachy-console status` checks the setup and says what to fix.
2. [Troubleshooting](docs/troubleshooting.md) covers the problems people
   actually hit: a controller that does nothing, the wrong screen, no sound,
   a TV that will not wake.
3. Still stuck? Run `cachy-console report` (or press **Save a bug report** in
   the Cachy Console window) and attach the file to a
   [new issue](https://github.com/loguefx/CachyOS_SteamOS/issues). Passwords
   are left out, but read it before posting.

## Documentation

- [Using cachy-console](docs/using.md) — everyday use, tiles, voice chat
- [Configuration](docs/configuration.md) — every setting in the config file
- [How it works](docs/how-it-works.md) — what happens behind the double press
- [Troubleshooting](docs/troubleshooting.md) — problems and fixes

## Not supported

- **X11 sessions.** Some of this works, but it is built and tested for Wayland.
- **Turning your other monitors off.** Doing that needs compositor-specific
  code, and gamescope can target a display without it.
- **Replacing your session.** This is not a SteamOS-style boot-to-Steam setup.

## License

MIT. See [LICENSE](LICENSE).

# Configuration

[← Back to the README](../README.md)

Every setting in `~/.config/cachy-console/config`. Most of them are also in the **Cachy Console** window (search the app menu), which is the easier way to change them.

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
| `HDR` | `auto` | `on`: HDR in console mode only. The screen is switched to HDR when console mode starts and back to SDR when you leave, so the desktop stays SDR, even if a session crashes (see *How it works*). `auto`: follow Plasma's own HDR setting for that screen (System Settings → Display). The TV or projector's HDR menu does not count: the PC decides whether it sends HDR. `off`: always SDR. Needs the Wayland backend |
| `SDR_BRIGHTNESS` | `auto` | How bright Steam's menus and games without HDR look while console mode is HDR, in nits (100-1000). `auto` keeps Plasma's value for that screen; a number is used for console mode only and the desktop's own value is put back afterwards, even after a crash. Projectors usually look right at 100-200 |
| `TRACKPAD_FIX` | `off` | Preload libextest so the trackpad is also a mouse on the desk. Off (the default) keeps the session cursor and the desktop cursor as two pointers. On only for a gamescope built without libeis |
| `MOUSE_LAYOUT_APPS` | `Discord, Spotify, EmulationStationDE:gamepad` | Non-Steam shortcuts, by name or appid, that get a trackpad mouse layout on the Steam Controller unless you picked one. `Name:gamepad` keeps the gamepad and makes only the right trackpad a pointer that clicks when pressed (ES-DE, and the emulators it starts, for their menus and pop-ups). Empty turns it off |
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
| `PRIMARY_ONLY` | `on` | Hide every other controller while that one is connected, so Big Picture and games only see player one. Off for local multiplayer. Guitars, drums and turntables are never hidden. Needs the USB helper `./install.sh` can grant |
| `INSTRUMENTS` | `on` | Let every game in console mode read PS3, Wii, PS4/PS5 Rock Band 4, Riffmaster and Santroller instruments directly (`PROTON_ENABLE_HIDRAW`), without a launch option per game. A game's own `PROTON_ENABLE_HIDRAW` launch option replaces the list for that game. List them with `cachy-console-pads instruments`; check a room full of players with `cachy-console party-check` |
| `STEAM_PAD_AS_XBOX` | `on` | Show games Steam's controller as an Xbox 360 pad (`045e:028e`) instead of Steam's own virtual pad (`28de:11ff`), which older games that only accept pads they know refuse — Dead Rising 2 among them. Off only for a game that needs to see the real Steam pad |
| `EMUDECK` | `ask` | Use EmuDeck's emulators in console mode. `ask`: not answered yet -- asked when EmuDeck is found, in the Cachy Console window, the Game Library or a **Set up EmuDeck** tile. `on` sets every EmuDeck emulator up (game lists, keys and BIOS from the NAS); `off` leaves EmuDeck alone. Each start: emulators named with their consoles in ES-DE, ES-DE's trackpad layout, new ROMs added. Its Steam ROM Manager puts the emulators and ES-DE in Big Picture's **Emulation** collection and each system's games in their own. Set it up with `cachy-console emudeck install`; check it with `cachy-console emudeck status`. Also in Cachy Console → Emulators |
| `EMUDECK_UPDATE_GAMES` | `on` | Run Steam ROM Manager in the moment Steam is closed as console mode starts, so new ROMs appear in Big Picture. Only when the ROM folders changed since the last run, so a normal start never waits |
| `EMUDECK_ROMS_FROM` | empty | A mounted NAS folder laid out like `~/Emulation/roms`, e.g. `/mnt/nas/roms`. New ROMs are copied to the PC after each session, at the lowest disk priority. One way, and nothing is deleted on either side |
| `EMUDECK_SAVES_TO` | empty | A mounted NAS folder for emulator saves, e.g. `/mnt/nas/saves`: a local cloud save. Saves go there when a session ends and newer ones come back when one starts; the newer copy of each file wins. Anything replaced is kept, dated (`cachy-console emudeck history`, `restore-saves`) |
| `GAMES_LIBRARY` | empty | Your NAS game library: a mounted folder with games sorted into folders by system, e.g. `/mnt/nas/Game_Roms` holding `Nintendo/n64` and `playstation/PlayStation 1` (layout and `library.json`: docs/using.md). Several folders (another drive, another share) separated by `;`. Connect a share, with its login, in the settings window or with `cachy-console games nas-add`. Browse and install from the **Game Library** tile in Big Picture; Play asks who is playing and which save, copies the game to this PC and runs EmuDeck's emulator. `cachy-console games status` |
| `GAMES_AFTER_PLAY` | `keep` | `keep`: the copy stays on this PC until it is deleted. `remove`: it is deleted after playing and copied again next time. Each game can be switched with Y on its Play screen, or `cachy-console games mode ID keep\|remove\|default`. A game whose save has not reached the NAS is never removed |
| `GAMES_REGIONS` | `USA, World, Europe, Japan` | A game on the NAS in more than one region shows once in the Game Library: a copy already on this PC first, else the first region in this list (then a verified dump, then the latest revision). The others are under **Other versions** on its screen, each with its own saves |
| `GAMES_DEVICE_NAME` | (computer name) | How this device is named in save history and in **Carry on** offers on other devices, e.g. `Living room TV`. A Steam Deck's default name reads as "Steam Deck" |
| `GAMES_SAVES` | empty | **Where game saves go on the NAS**: one folder for every emulator, sorted `<console>/<game>/<player>/`. A path, or an address as the file manager shows it (`smb://nas/Share/Games/saves`). Console folders already there (`psx`, `gamecube`, `PlayStation 1`) are used. Empty: `saves` inside the first games folder. A replaced save is kept in that player's `history` folder. Several folders (one per drive) separated by `;`: when a save's drive is full, that player's save folder (history and all) is copied to the next drive with room, checked, and used from then on; the old one is kept, hidden as `.moved-<player>-<time>`. `nas-add` adds a new share's `saves` folder here by itself |
| `GAMES_CACHE` | empty | **Where downloaded games go on this PC**: games are copied here from the NAS to play, so pick a fast local drive. Empty: `~/Emulation/nas-games` |
| `GAMES_FOLDERS` | empty | Folders it does not recognise as a system, e.g. `My Arcade=mame, Old Sega=genesis` (EmuDeck's ROM folder names). Folders named after a system — SNES, Wii, GameCube, PlayStation 2, GameBoy Advance, 3DS… — are found on their own |
| `GAMES_IN_STEAM` | `on` | Keep the Game Library tile, and a tile for each game installed on this PC, in Steam: written in the moment Steam is closed as console mode starts (which also sends saves a session could not), and added live from the Game Library while Steam runs |
| `GAMES_ART_ONLINE` | `on` | Box art, title screens and logos from libretro's thumbnail collection (by the game's file name) when the NAS has no pictures of its own for a game |
| `GAMES_IN_ESDE` | `on` | A "NAS Game Library" system in ES-DE: pick a game to copy it here with your save and play it |
| `GAMES_IN_EMULATORS` | `on` | Games downloaded from the NAS listed in each emulator's own game list (Dolphin, Cemu, Ryujinx, DuckStation, PCSX2, Azahar, PPSSPP, RPCS3, RetroArch playlists), played from this PC, never from the NAS. Folders you added yourself are never touched |
| `EMUDECK_AUTOMAP` | `off` | `off`: EmuDeck's AutoMap is switched off once per emulator (Dolphin, Cemu, Ryujinx), its buttons kept as the "EmuDeck automatic" layout, so they can be changed and its popup goes. `emudeck`: left as the EmuDeck app sets it |
| `POCKET_SYNC` | `on` | An Analogue Pocket's microSD card going in syncs its saves (GB, GBC, GBA, NES, SNES, Master System, Game Gear) with the NAS, the newer winning |
| `POCKET_PLAYER` | empty | Whose saves the Pocket has; empty means the only player, else the last who played |
| `GAME_FIXES` | `on` | Apply known per-game controller fixes when console mode starts, for installed games whose own input code ignores the controller (Assassin's Creed: EaglePatch). See them with `cachy-console compat` |
| `PERF_OVERLAY` | `auto` | Start the performance overlay (mangoapp, from `mangohud`) hidden, so its level slider in Quick Access → Performance works. `off` leaves it out |
| `FPS_LIMIT` | `off` | Frame limit every game starts with, e.g. `40`. Quick Access → Performance changes it per game. Also in Cachy Console |
| `UPSCALE_FILTER` | `auto` | Filter for games rendering below the TV's resolution: `fsr`, `nis`, `pixel`, `nearest`, or `auto` for gamescope's linear. Also in Cachy Console |
| `SCREEN_WAKE` | `auto` | Wake the saved screen when console mode starts: switch its output on, then PJLink or HDMI-CEC if set up. `off` never touches it. See *Turning the TV on* below |
| `SCREEN_PJLINK` | empty | A networked projector's address (`192.168.1.50`, or with `:port`), powered on and off with PJLink. `SCREEN_PJLINK_PASSWORD` if it has one |
| `SCREEN_CEC` | `auto` | Use a USB-CEC adapter when one is plugged in (HDMI Link, Anynet+, SimpLink…). `off` never does |
| `SCREEN_OFF_AFTER` | `on` | Afterwards, put back what console mode turned on. `off` switches the output off but leaves the screen's power alone |
| `SCREEN_WAKE_WAIT` | `60` | Seconds to wait for a screen powered on over PJLink or CEC to appear |
| `SCREEN_WAIT_WARM` | `on` | When console mode turned the screen on, Big Picture waits until the screen is ready, not just until its HDMI connects (which happens while it is still starting, and while a projector's lamp is still dim). It asks the screen over HDMI-CEC or PJLink until it says it is on, and with a Home Assistant plug that measures power, waits until the draw stops climbing or reaches what it drew fully on last time (remembered in `~/.local/state/cachy-console/screen-power.json`). Meanwhile the desktop is left alone: Big Picture, which the Steam button opened on the desk, is closed there straight away |
| `SCREEN_WARM_WAIT` | `150` | The longest that wait lasts, in seconds, before Big Picture starts anyway |
| `SCREEN_HA_ENTITY` | empty | A Home Assistant smart plug or switch the TV or projector is plugged into (`switch.projector`), switched on with console mode and off after it. On the TV power tab, paste the token and pick it from the list; `cachy-console screen devices` prints the same list. Only smart plugs and switches that power a device are listed, read from Home Assistant's device and entity registries: no sensors, helpers, groups, cloud services, a plug's own settings switches (Child lock, LED), dimmable or colour bulbs, or hidden and disabled entities. |
| `SCREEN_HA_URL` | empty | Home Assistant's address. Empty finds it on the network (zeroconf) |
| `SCREEN_HA_TOKEN` | empty | A long-lived access token: in Home Assistant, your profile → Security → Long-lived access tokens. Paste it on the TV power tab and click **Save token** (saved straight away, no display needed). Left out of bug reports; the config file is made private once one is saved. Like every setting here it is kept through updates and reinstalls: installers never write this file, and changes are written to a copy that is swapped in, so a crash cannot leave it half-written |
| `SCREEN_HA_OFF_DELAY` | `120` | Seconds after leaving before the plug is switched off, in the background, so a projector's fan can cool the lamp first. Starting console mode again in that time cancels it. `0` switches it off straight away |
| `SCREEN_HA_SETTLE` | `8` | Seconds to wait, once the plug is on, for a screen that powers up with its mains (Optoma: *Direct Power On*) before trying PJLink or CEC |
| `DECKY` | `auto` | Decky Loader's Quick Access plugins. With Decky installed and its own `plugin_loader` service stopped, console mode runs it for the session only. With the service running it is already everywhere, and is left alone. `off` never starts it. See `cachy-console decky` |
| `TRAY_ICON` | `on` | A tray icon on the desk while console mode runs: which screen and for how long, and a menu to leave console mode (it asks first), open the settings or save a bug report. Needs `libayatana-appindicator` |
| `UPDATE_CHECK` | `on` | The Cachy Console window asks GitHub for the latest release when it opens, at most once a day, and offers **Update now** when there is a newer one. Nothing about you or the PC is sent. `cachy-console update` does the same from a terminal; it only moves a clean copy of `main`, never a checkout on another branch or with changes, and not while console mode is running |
| `EXTRA_GAMESCOPE_ARGS` | empty | Passed straight through, quotes honoured, e.g. `--hdr-itm-enabled` |

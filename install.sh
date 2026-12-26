#!/usr/bin/env bash
# Install cachy-console for the current user.
#
# Everything goes under $HOME: no root, no system files touched, and uninstall
# is a matter of deleting what this created. The one exception is optional and
# asked for explicitly -- granting gamescope CAP_SYS_NICE needs sudo, and
# without it gamescope cannot use realtime scheduling.
#
#   ./install.sh                 install, enable the services, run setup
#   ./install.sh --no-services   install the commands only
#   ./install.sh --no-setup      skip the interactive display picker
#   ./install.sh --update        what `cachy-console update` runs: no questions,
#                                nothing needing sudo, services restarted
#   ./install.sh --games-only    a second device (a Steam Deck): the Game Library
#                                and saves only, nothing needing sudo; the default
#                                on SteamOS (--full for everything there)
set -euo pipefail

USER="${USER:-$(id -un 2>/dev/null || true)}"
SRC="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
UNIT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/systemd/user"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

WITH_SERVICES=1
WITH_SETUP=1
UPDATING=0
GAMES_ONLY=auto

say() { printf '%s\n' "$*"; }
warn() { printf 'install: %s\n' "$*" >&2; }
have() { command -v "$1" >/dev/null 2>&1; }

# Every question goes through here. An update runs from the Cachy Console
# window with no terminal to answer in, and `read` at end of input would end
# the script under set -e; so there each one is answered no, and anything that
# needed sudo is left for a later ./install.sh in a terminal.
ask() {
    if (( UPDATING )) || [[ ! -t 0 ]]; then
        reply=n
        say "$1n (no terminal to ask in; run ./install.sh to change this)"
        return 0
    fi
    read -rp "$1" reply
}

# Asked with EmuDeck: Cachy Console keeps its emulators up to date (the
# cachy-console-emulators timer). With no terminal to ask in, the answer is
# yes: it is the default, and can be switched off in Settings → Emulators.
ask_emulator_updates() {
    say "  Cachy Console can keep EmuDeck's emulators up to date for you: checked once"
    say "  a day, never while one is open, and the version before is kept. Their own"
    say "  \"new version\" popups are switched off, so none interrupts a game."
    if [[ -t 0 ]] && (( ! UPDATING )); then
        ask "  Keep the emulators up to date automatically? [Y/n] "
    else
        reply=y
    fi
    if [[ "${reply,,}" == n* ]]; then
        "$BIN_DIR/cachy-console-display" config-set EMULATOR_UPDATES=off >/dev/null || true
        say "  left to you; switch it on later in Settings → Emulators."
    else
        "$BIN_DIR/cachy-console-display" config-set EMULATOR_UPDATES=on >/dev/null || true
        # Eden is the Switch emulator; EmuDeck no longer installs it itself.
        "$BIN_DIR/cachy-console-emulators" eden || true
        "$BIN_DIR/cachy-console-emulators" quiet || true
        "$BIN_DIR/cachy-console-emulators" switch-content || true
        say "  on: the first check runs in the background a few minutes from now."
    fi
}

# Expansions: optional parts downloaded on top of the app. Asked once; an
# update refreshes the ones that are in so they match the new version, and
# never asks again about one that was turned down (Settings -> Expansions
# adds it later).
ask_expansions() {
    local asked="$LIB_DIR/expansions-asked"
    mkdir -p "$LIB_DIR"
    if "$BIN_DIR/cachy-console-expansions" installed decomps; then
        say
        say "== expansions =="
        "$BIN_DIR/cachy-console-expansions" update || warn "could not update the expansions."
        return
    fi
    [[ -e "$asked" ]] && return
    (( UPDATING )) && return
    say
    say "== expansion: Decomps & PC ports =="
    say "  Play a game from your NAS as a native PC port (decompilations, recompilations"
    say "  and remakes): on your own, co-op on this PC or online. A port is only set up"
    say "  when you pick one, from your own copy of the game. Works with Quiver"
    say "  Launcher's catalog; no game files are ever downloaded."
    if [[ ! -t 0 ]]; then
        say "  (no terminal to ask in; add it later in Cachy Console -> Expansions)"
        return
    fi
    ask "  Download the Decomps expansion? [y/N] "
    : > "$asked"
    if [[ "${reply,,}" == y* ]]; then
        "$BIN_DIR/cachy-console-expansions" add decomps ||
            warn "could not add it; try again in Cachy Console -> Expansions."
    else
        say "  skipped. Add it any time in Cachy Console -> Expansions."
    fi
}

EMUDECK_SETTINGS="${XDG_CONFIG_HOME:-$HOME/.config}/EmuDeck/settings.sh"

# Is there anything here for the Game Library to play with? EmuDeck, or any
# emulator it knows installed another way (a package, a Flatpak, an AppImage).
emulators_found() {
    [[ -f "$EMUDECK_SETTINGS" ]] || "$BIN_DIR/cachy-console-games" emulators-setup --list \
        >/dev/null 2>&1
}

install_games_entry() {
    mkdir -p "$APP_DIR"
    install -m644 "$SRC/share/applications/cachy-console-games.desktop" "$APP_DIR/"
    sed -i -E "s#^(Try)?Exec=cachy-console-games#\1Exec=$BIN_DIR/cachy-console-games#" \
        "$APP_DIR/cachy-console-games.desktop"
    printf '  %s -> %s\n' "Game Library menu entry" "$APP_DIR"
}

# The emulators set up with the Game Library: each lists the folder downloaded
# games go to, and gets its keys, BIOS and firmware. EmuDeck's are asked about,
# not assumed; with no terminal to ask in, the Game Library asks later.
setup_emulators() {
    local firmware=()
    # RPCS3's firmware installer opens a window, so only with someone there.
    [[ -t 0 && -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] && firmware=(--install-firmware)
    if [[ ! -f "$EMUDECK_SETTINGS" ]]; then
        emulators_found || return 0
        say
        say "== emulators =="
        "$BIN_DIR/cachy-console-games" emulators-setup "${firmware[@]}" || true
        return 0
    fi
    say
    say "== EmuDeck =="
    say "  EmuDeck is installed. Cachy Console can use it: each emulator then lists the"
    say "  games you download to this PC (~/Emulation/nas-games/<console>), gets its"
    say "  keys, BIOS and firmware from your NAS, and asks who's playing."
    if [[ ! -t 0 ]]; then
        say "  (no terminal to ask in; you're asked when the Game Library opens)"
        "$BIN_DIR/cachy-console-games" emulators-setup || true
        return 0
    fi
    ask "  Use EmuDeck with Cachy Console? [Y/n] "
    if [[ "${reply,,}" == n* ]]; then
        "$BIN_DIR/cachy-console-display" config-set EMUDECK=off >/dev/null || true
        say "  left alone; switch it on later in Cachy Console → Emulators."
    else
        "$BIN_DIR/cachy-console-games" emudeck-integrate "${firmware[@]}" || true
        ask_emulator_updates
    fi
}

while (( $# )); do
    case "$1" in
        --no-services) WITH_SERVICES=0 ;;
        --no-setup)    WITH_SETUP=0 ;;
        --update)      UPDATING=1; WITH_SETUP=0 ;;
        --games-only)  GAMES_ONLY=1 ;;
        --full)        GAMES_ONLY=0 ;;
        -h|--help)     sed -n '2,16p' "$0" | sed 's/^# \?//'; exit 0 ;;
        *)             warn "unknown option: $1"; exit 1 ;;
    esac
    shift
done

# SteamOS has Game Mode already, and a read-only system: there the Game
# Library and saves are what is wanted, never console mode's own session.
OS_RELEASE="${CACHY_OS_RELEASE:-/etc/os-release}"
os_id=""
if [[ -r "$OS_RELEASE" ]]; then
    while IFS='=' read -r key value; do
        [[ $key == ID ]] && { os_id="${value//\"/}"; break; }
    done < "$OS_RELEASE"
fi
LIB_DIR="$HOME/.local/lib/cachy-console"
if [[ $GAMES_ONLY == auto ]]; then
    GAMES_ONLY=0
    [[ $os_id == steamos ]] && GAMES_ONLY=1
    # An update keeps whichever kind of install this is.
    (( UPDATING )) && [[ -e "$LIB_DIR/games-only" ]] && GAMES_ONLY=1
fi

if (( GAMES_ONLY )); then
    say "== Cachy Console games, for a second device${os_id:+ ($os_id)} =="
    say "  The Game Library and saves on your NAS; Steam's own Game Mode stays as it is."
    say
    say "== checking what you have =="
    gaps=()
    probe() {    # probe <label> <what to install> <test command...>
        local label=$1 pkg=$2
        shift 2
        if "$@" >/dev/null 2>&1; then
            printf '  %-22s yes\n' "$label"
        else
            printf '  %-22s no\n' "$label"
            gaps+=("$pkg")
        fi
    }
    probe python3 python have python3
    probe "GTK (Game Library)" python-gobject \
        python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk'
    probe "pillow (box art)" python-pillow python3 -c 'import PIL'
    probe "cifs-utils (NAS)" cifs-utils have mount.cifs
    probe "libnotify (Pocket)" libnotify have notify-send
    have python3 || { warn "python3 is needed"; exit 1; }
    if (( ${#gaps[@]} )); then
        say "  not found: ${gaps[*]}"
        if [[ $os_id == steamos ]]; then
            say "  SteamOS's system is read-only and an update resets it, so nothing is"
            say "  installed into it here; what works without them still works."
        else
            say "  install them with your package manager for everything to work."
        fi
    fi

    say
    say "== installing =="
    mkdir -p "$BIN_DIR" "$LIB_DIR"
    for tool in cachy-console-games cachy-console-emudeck cachy-console-shortcut \
                cachy-console-controllers cachy-console-art cachy-console-pads \
                cachy-console-achievements cachy-console-gamemenu cachy-console-emulators \
                cachy-console-display cachy-console-expansions; do
        install -m755 "$SRC/bin/$tool" "$BIN_DIR/$tool"
        printf '  %s -> %s\n' "$tool" "$BIN_DIR"
    done
    : > "$LIB_DIR/games-only"
    ver="$(cat "$SRC/VERSION" 2>/dev/null || echo unknown)"
    printf '%s\n' "$ver" > "$LIB_DIR/version"
    printf '%s\n' "$SRC" > "$LIB_DIR/source"
    install_games_entry
    ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
    install -Dm644 "$SRC/share/icons/cachy-console.svg" "$ICON_DIR/cachy-console.svg"
    # The Game Library tile goes into the running Steam through its DevTools
    # port (local only), as console mode does; it opens at Steam's next start.
    STEAM_DIR="$HOME/.local/share/Steam"
    if [[ -d "$STEAM_DIR" && ! -e "$STEAM_DIR/.cef-enable-remote-debugging" ]]; then
        : > "$STEAM_DIR/.cef-enable-remote-debugging"
        say "  Steam's local DevTools port: on at its next start (for the Game Library tile)"
    fi

    if (( WITH_SERVICES )); then
        say
        say "== services =="
        mkdir -p "$UNIT_DIR"
        new_saves=0
        [[ -e "$UNIT_DIR/cachy-console-saves.service" ]] || new_saves=1
        new_emus=0
        [[ -e "$UNIT_DIR/cachy-console-emulators.timer" ]] || new_emus=1
        new_ach=0
        [[ -e "$UNIT_DIR/cachy-console-achievements.service" ]] || new_ach=1
        for unit in cachy-console-pocket.service cachy-console-games-sync.service \
                    cachy-console-games-sync.timer cachy-console-saves.service \
                    cachy-console-emulators.service cachy-console-emulators.timer \
                    cachy-console-achievements.service; do
            install -m644 "$SRC/systemd/$unit" "$UNIT_DIR/$unit"
            printf '  %s -> %s\n' "$unit" "$UNIT_DIR"
        done
        systemctl --user daemon-reload
        if (( UPDATING )); then
            systemctl --user try-restart cachy-console-pocket.service cachy-console-saves.service \
                cachy-console-achievements.service
            (( new_saves )) && systemctl --user enable --now cachy-console-saves.service
            (( new_emus )) && systemctl --user enable --now cachy-console-emulators.timer
            (( new_ach )) && systemctl --user enable --now cachy-console-achievements.service
        else
            systemctl --user enable --now cachy-console-pocket.service \
                cachy-console-games-sync.timer cachy-console-saves.service \
                cachy-console-emulators.timer cachy-console-achievements.service
            say "  enabled: an Analogue Pocket card is synced when it goes in, each save"
            say "           goes to the NAS once the game wrote it, and saves that could"
            say "           not reach the NAS are sent every few minutes."
        fi
    fi

    (( UPDATING )) || setup_emulators
    (( UPDATING )) || "$BIN_DIR/cachy-console-games" background >/dev/null 2>&1 || true
    ask_expansions

    say
    say "Installed. Next:"
    say "  cachy-console-games setup                 connect your NAS and add players"
    say "  cachy-console-games health                is everything OK?"
    say "  Game Library: in Steam (after its next start) and in the app menu."
    exit 0
fi

say "== checking what you have =="

missing=()       # packages console mode cannot run without
features=()      # packages a part of it needs (the Game Library, the NAS…)
check() {        # check <label> <package> <required|feature> <test command…>
    local label=$1 pkg=$2 kind=$3
    shift 3
    if "$@" >/dev/null 2>&1; then
        printf '  %-22s yes\n' "$label"
    elif [[ $kind == required ]]; then
        printf '  %-22s MISSING\n' "$label"
        missing+=("$pkg")
    else
        printf '  %-22s no\n' "$label"
        features+=("$pkg")
    fi
}
check steam steam required have steam
check gamescope gamescope required have gamescope
check python3 python required have python3
check pactl libpulse required have pactl
check xprop xorg-xprop required have xprop
# SDL is loaded through ctypes rather than executed, so `have` cannot see it.
check sdl2 sdl2 required python3 -c 'import ctypes; ctypes.CDLL("libSDL2-2.0.so.0")'
check "GTK (Game Library)" python-gobject feature \
    python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk'
check "gtk3" gtk3 feature python3 -c 'import ctypes; ctypes.CDLL("libgtk-3.so.0")'
check "pillow (box art)" python-pillow feature python3 -c 'import PIL'
check "cifs-utils (NAS)" cifs-utils feature have mount.cifs
check "libnotify (Pocket)" libnotify feature have notify-send
check "rsync (EmuDeck NAS)" rsync feature have rsync

wanted=("${missing[@]}" "${features[@]}")
if (( ${#wanted[@]} )); then
    say
    (( ${#missing[@]} )) && warn "missing: ${missing[*]}"
    (( ${#features[@]} )) && say "  for the Game Library, the NAS, box art and the Pocket: ${features[*]}"
    if have pacman; then
        ask "  Install them now with sudo pacman? [Y/n] "
        if [[ "${reply,,}" != n* ]]; then
            sudo pacman -S --needed "${wanted[@]}" || warn "pacman did not finish"
            missing=()
            for pkg in "${wanted[@]}"; do
                pacman -Q "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
            done
        fi
    else
        say "  install them with your package manager: ${wanted[*]}"
    fi
fi

# Only what console mode needs to start stops the install.
required=()
for pkg in "${missing[@]}"; do
    case $pkg in
        steam|gamescope|python|libpulse|xorg-xprop|sdl2) required+=("$pkg") ;;
    esac
done
if (( ${#required[@]} )); then
    say
    warn "still missing: ${required[*]}"
    ask "Carry on anyway? [y/N] "
    [[ "${reply,,}" == y* ]] || exit 1
fi

say
say "== installing =="
mkdir -p "$BIN_DIR"
for tool in cachy-console cachy-console-display cachy-console-watch \
            cachy-console-audio cachy-console-exit cachy-console-shortcut \
            cachy-console-app cachy-console-art cachy-console-settings \
            cachy-console-session cachy-console-pads \
            cachy-console-prompt cachy-console-compat cachy-console-splash \
            cachy-console-tray cachy-console-guide cachy-console-emudeck \
            cachy-console-games cachy-console-controllers cachy-console-achievements cachy-console-gamemenu \
            cachy-console-emulators cachy-console-expansions; do
    install -m755 "$SRC/bin/$tool" "$BIN_DIR/$tool"
    printf '  %s -> %s\n' "$tool" "$BIN_DIR"
done

# Library tiles from the older projector scripts still call this name.
cat > "$BIN_DIR/projector-exit" <<'EOF'
#!/usr/bin/env bash
exec "$(dirname -- "$(readlink -f -- "$0" || echo "$0")")/cachy-console-exit" "$@"
EOF
chmod 755 "$BIN_DIR/projector-exit"
printf '  %s -> %s (compat)\n' "projector-exit" "$BIN_DIR"

# libextest aborts Steam at the first trackpad movement in console mode unless
# this is loaded ahead of it; console mode leaves extest off when it is missing.
# The Steam client is 32-bit, so the lib32 build is the one that matters.
EXTEST_INIT_DIR="$HOME/.local/lib/cachy-console"
EXTEST_INIT_SRC="$SRC/share/extest-init/cachy-extest-init.c"
extest_built=1
for arch in lib:-m64 lib32:-m32; do
    dir="$EXTEST_INIT_DIR/${arch%%:*}"
    mkdir -p "$dir"
    if ! cc "${arch#*:}" -O2 -shared -fPIC -o "$dir/libcachy-extest-init.so.new" \
            "$EXTEST_INIT_SRC" -ldl 2>/dev/null; then
        extest_built=0
        rm -f "$dir/libcachy-extest-init.so.new"
        continue
    fi
    mv -f "$dir/libcachy-extest-init.so.new" "$dir/libcachy-extest-init.so"
done
# Steam looks up this exact name for Power → Switch to Desktop. Kept off the
# ordinary PATH so it cannot steal a real gamescope-session login.
install -m755 "$SRC/bin/steamos-session-select" \
    "$EXTEST_INIT_DIR/steamos-session-select"
printf '  %s -> %s\n' "steamos-session-select" "$EXTEST_INIT_DIR"
# Programs only console mode's gamescope finds first on its PATH.
install -Dm755 "$SRC/share/session-bin/mangoapp" "$EXTEST_INIT_DIR/session-bin/mangoapp"
# What `cachy-console version` reports once installed, where no .git is near.
ver="$(cat "$SRC/VERSION" 2>/dev/null || echo unknown)"
if git -C "$SRC" rev-parse --git-dir >/dev/null 2>&1; then
    ver+="+r$(git -C "$SRC" rev-list --count HEAD).$(git -C "$SRC" rev-parse --short HEAD)"
fi
printf '%s\n' "$ver" > "$EXTEST_INIT_DIR/version"
# Where this install came from, so `cachy-console update` knows what to update.
printf '%s\n' "$SRC" > "$EXTEST_INIT_DIR/source"

if (( extest_built )); then
    printf '  %s -> %s\n' "extest guard" "$EXTEST_INIT_DIR"
else
    say "  could not build the extest guard (needs gcc and lib32-glibc); console"
    say "  mode will leave the trackpad fix off rather than let it crash Steam"
fi

mkdir -p "$APP_DIR"
install -m644 "$SRC/share/applications/cachy-console.desktop" "$APP_DIR/"
install -m644 "$SRC/share/applications/cachy-console-settings.desktop" "$APP_DIR/"
# Plasma's app menu uses a PATH without ~/.local/bin, so TryExec would hide
# the picker unless these point at the files we just installed. Every Exec,
# the right-click actions' included.
sed -i -E "s#^(Try)?Exec=cachy-console#\1Exec=$BIN_DIR/cachy-console#" \
    "$APP_DIR/cachy-console.desktop" "$APP_DIR/cachy-console-settings.desktop"
# The Game Library, wherever there is an emulator to play its games with.
if emulators_found; then
    install_games_entry
fi
# The old Exit Console Mode entry, from before Power → Switch to Desktop worked.
rm -f "$APP_DIR/cachy-console-exit.desktop"
printf '  %s -> %s\n' "desktop entries" "$APP_DIR"

ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
install -Dm644 "$SRC/share/icons/cachy-console.svg" "$ICON_DIR/cachy-console.svg"
printf '  %s -> %s\n' "icon" "$ICON_DIR"
# Menus notice new entries by themselves; these only make it immediate.
have update-desktop-database && update-desktop-database -q "$APP_DIR" 2>/dev/null || true
have gtk-update-icon-cache && [[ -f "${ICON_DIR%/scalable/apps}/index.theme" ]] \
    && gtk-update-icon-cache -q "${ICON_DIR%/scalable/apps}" 2>/dev/null || true

# Plasma often does not copy DISPLAY/XAUTHORITY into systemd --user. This
# autostart does it on both GNOME and KDE after the session is up.
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
mkdir -p "$AUTOSTART_DIR"
install -m644 "$SRC/share/autostart/cachy-console-session-env.desktop" \
    "$AUTOSTART_DIR/cachy-console-session-env.desktop"
printf '  %s -> %s\n' "session autostart" "$AUTOSTART_DIR"

# A PATH without ~/.local/bin makes every command here look uninstalled, which
# is a confusing first impression.
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *)
        say
        warn "$BIN_DIR is not on your PATH."
        if [[ "${SHELL##*/}" == fish ]]; then
            say "  add it with:  fish_add_path $BIN_DIR"
        else
            say "  add it with:  echo 'export PATH=\"\$PATH:$BIN_DIR\"' >> ~/.bashrc"
        fi
        ;;
esac

if (( WITH_SERVICES )); then
    say
    say "== services =="
    mkdir -p "$UNIT_DIR"
    # A service new in this version is switched on even in an update.
    new_pocket=0
    [[ -e "$UNIT_DIR/cachy-console-pocket.service" ]] || new_pocket=1
    new_saves=0
    [[ -e "$UNIT_DIR/cachy-console-saves.service" ]] || new_saves=1
    new_ach=0
    [[ -e "$UNIT_DIR/cachy-console-achievements.service" ]] || new_ach=1
    for unit in cachy-console-watch cachy-console-audio cachy-console-pocket \
                cachy-console-saves cachy-console-achievements; do
        install -m644 "$SRC/systemd/$unit.service" "$UNIT_DIR/$unit.service"
        printf '  %s -> %s\n' "$unit.service" "$UNIT_DIR"
    done
    new_sync=0
    [[ -e "$UNIT_DIR/cachy-console-games-sync.timer" ]] || new_sync=1
    new_emus=0
    [[ -e "$UNIT_DIR/cachy-console-emulators.timer" ]] || new_emus=1
    for unit in cachy-console-games-sync.service cachy-console-games-sync.timer \
                cachy-console-emulators.service cachy-console-emulators.timer; do
        install -m644 "$SRC/systemd/$unit" "$UNIT_DIR/$unit"
        printf '  %s -> %s\n' "$unit" "$UNIT_DIR"
    done
    systemctl --user daemon-reload
    if (( UPDATING )); then
        # An update keeps whatever was chosen: a service someone switched off
        # stays off. Running ones are restarted onto the new code.
        systemctl --user try-restart cachy-console-watch.service cachy-console-audio.service \
            cachy-console-pocket.service cachy-console-saves.service \
            cachy-console-achievements.service
        (( new_pocket )) && systemctl --user enable --now cachy-console-pocket.service
        (( new_ach )) && systemctl --user enable --now cachy-console-achievements.service
        (( new_saves )) && systemctl --user enable --now cachy-console-saves.service
        (( new_sync )) && systemctl --user enable --now cachy-console-games-sync.timer
        (( new_emus )) && systemctl --user enable --now cachy-console-emulators.timer
        say "  updated; services left as they were, running ones restarted."
    else
        systemctl --user enable --now cachy-console-watch.service
        systemctl --user enable --now cachy-console-audio.service
        systemctl --user enable --now cachy-console-pocket.service
        systemctl --user enable --now cachy-console-saves.service
        systemctl --user enable --now cachy-console-games-sync.timer
        systemctl --user enable --now cachy-console-emulators.timer
        systemctl --user enable --now cachy-console-achievements.service
        say "  enabled: the Steam button opens console mode, and only the game you"
        say "           are looking at is audible."
    fi
fi

# Hiding other controllers during a session writes USB `authorized`, which
# needs root. One grant here, then polkit lets that user do it without a
# password so a session start does not stop for one.
USB_HELPER=/usr/local/libexec/cachy-console-usb
USB_ACTION=/usr/share/polkit-1/actions/org.cachyconsole.usb.policy
USB_RULE=/etc/polkit-1/rules.d/50-cachy-console-usb.rules
if [[ -x /usr/lib/cachy-console/cachy-console-usb ]]; then
    say
    say "== hide other controllers =="
    say "  using the USB helper from the package."
elif [[ ! -x "$USB_HELPER" ]] || ! grep -q "subject.user == \"$USER\"" "$USB_RULE" 2>/dev/null; then
    say
    say "== hide other controllers =="
    say "  Console mode can switch every pad but player one off, so Big Picture"
    say "  and games only see the one you picked. That writes a USB sysfs file"
    say "  and needs root once."
    ask "  Install the USB helper with sudo? [Y/n] "
    if [[ "${reply,,}" != n* ]]; then
        tmp_rule="$(mktemp)"
        sed "s/__USER__/$USER/" "$SRC/share/root/50-cachy-console-usb.rules" >"$tmp_rule"
        if sudo install -D -m755 "$SRC/share/root/cachy-console-usb" "$USB_HELPER" \
                && sudo install -D -m644 "$SRC/share/root/org.cachyconsole.usb.policy" \
                    "$USB_ACTION" \
                && sudo install -D -m644 "$tmp_rule" "$USB_RULE"; then
            say "  installed. Other controllers stay hidden only while console mode runs."
        else
            warn "could not install the USB helper; other controllers will stay visible."
        fi
        rm -f "$tmp_rule"
    else
        say "  skipped. Player one is still reordered; the others stay connected."
        say "  Install later by running ./install.sh again."
    fi
fi

# A USB-CEC adapter is a serial port only root and uucp may open, so without
# this rule console mode can see the adapter but not use it to wake the TV.
CEC_RULE=/etc/udev/rules.d/60-cachy-console-cec.rules
# In place already: from the package, or this exact rule from an earlier run.
cec_rule_current() {
    [[ -e /usr/lib/udev/rules.d/60-cachy-console-cec.rules ]] \
        || cmp -s "$SRC/share/root/60-cachy-console-cec.rules" "$CEC_RULE"
}
if ! cec_rule_current; then
    say
    say "== HDMI-CEC adapters =="
    say "  With a USB-CEC adapter (Pulse-Eight), console mode turns the TV or"
    say "  projector on and off over HDMI-CEC (HDMI Link, Anynet+, SimpLink)."
    say "  Letting you use the adapter without being root needs one rule, once."
    ask "  Install it with sudo? [Y/n] "
    if [[ "${reply,,}" != n* ]]; then
        if sudo install -D -m644 "$SRC/share/root/60-cachy-console-cec.rules" "$CEC_RULE" \
                && sudo udevadm control --reload \
                && sudo udevadm trigger --subsystem-match=tty --action=change; then
            say "  installed. A Pulse-Eight adapter works as soon as it is plugged in."
        else
            warn "could not install the CEC rule; an adapter will need root to use."
        fi
    else
        say "  skipped. Install later by running ./install.sh again."
    fi
fi

# PS3, Wii and PS4/PS5 guitars and drums are read raw (hidraw) by the games
# that support them. Steam has no rule for them, so their nodes stay root-only
# and the game sees nothing even with console mode passing their ids to Proton.
INSTRUMENT_RULE=/etc/udev/rules.d/61-cachy-console-instruments.rules
instrument_rule_current() {
    [[ -e /usr/lib/udev/rules.d/61-cachy-console-instruments.rules ]] \
        || cmp -s "$SRC/share/root/61-cachy-console-instruments.rules" "$INSTRUMENT_RULE"
}
if ! instrument_rule_current; then
    say
    say "== guitars and drums =="
    say "  Rhythm games (YARG, STAGE TOUR) read PlayStation, Wii and Rock Band 4"
    say "  instruments directly. Letting them do that without root needs one rule, once."
    ask "  Install it with sudo? [Y/n] "
    if [[ "${reply,,}" != n* ]]; then
        if sudo install -D -m644 "$SRC/share/root/61-cachy-console-instruments.rules" "$INSTRUMENT_RULE" \
                && sudo udevadm control --reload \
                && sudo udevadm trigger --subsystem-match=hidraw --action=change; then
            say "  installed. Instruments work as soon as they are plugged in."
        else
            warn "could not install the instrument rule; games will not see those instruments."
        fi
    else
        say "  skipped. Install later by running ./install.sh again."
    fi
fi

# A kernel update deletes the running kernel's modules, so until the next
# restart a controller plugged in can get no driver: a DualSense comes up as
# audio only and no game sees it, with nothing saying why. kernel-modules-hook
# keeps the old modules until the restart, so it keeps working.
if have pacman && ! pacman -Q kernel-modules-hook >/dev/null 2>&1; then
    say
    say "== controllers after system updates =="
    say "  When a system update installs a new kernel, controllers you plug in"
    say "  afterwards (a PS5 controller, for one) stop being detected until you"
    say "  restart. kernel-modules-hook, from Arch's own repository, keeps them"
    say "  working until you get round to restarting."
    ask "  Install it with sudo? [Y/n] "
    if [[ "${reply,,}" != n* ]]; then
        if sudo pacman -S --needed --noconfirm kernel-modules-hook \
                && sudo systemctl enable linux-modules-cleanup.service; then
            say "  installed. Controllers keep working after kernel updates."
        else
            warn "could not install kernel-modules-hook; Cachy Console will still"
            warn "tell you when a restart is needed."
        fi
    else
        say "  skipped. Cachy Console will tell you when a restart is needed."
    fi
fi

# gamescope's --rt flag is silently ignored without this capability, and the
# difference shows up as stutter under load rather than as an error.
if have gamescope && ! grep -q cap_sys_nice < <(getcap "$(command -v gamescope)" 2>/dev/null); then
    say
    say "== realtime scheduling =="
    say "  gamescope can hold its frame pacing under load only with CAP_SYS_NICE."
    say "  This needs root once; a pacman hook keeps it across gamescope updates."
    ask "  Grant it now? [Y/n] "
    if [[ "${reply,,}" != n* ]]; then
        "$BIN_DIR/cachy-console" realtime on ||
            warn "could not set the capability; carrying on without it."
    else
        say "  skipped. Grant it later with:  cachy-console realtime on"
        say "  (or Cachy Console → Performance)"
    fi
fi

if (( WITH_SETUP )); then
    say
    "$BIN_DIR/cachy-console" setup
fi

# On an update the save timer does this, a few minutes from now.
(( UPDATING )) || setup_emulators
ask_expansions

# Not on an update: tiles someone removed, or declined in the setup guide,
# must not come back every time a new version is installed.
if (( ! UPDATING )); then
    say
    say "== library tiles =="
    # Steam rewrites shortcuts.vdf from memory on exit, so these are queued when
    # it is running and written the next time it is not.
    "$BIN_DIR/cachy-console-shortcut" --queue-defaults || true
fi

say
say "Have a NAS with your games? Connect it in Cachy Console → Emulators → Connect a"
say "NAS share, then download games from the Game Library tile in Steam."
say
say "Installed. Useful commands:"
    say "  cachy-console settings    open Cachy Console (pick or change the display)"
say "  cachy-console status     check everything"
say "  cachy-console exit       back to the desktop"
say "  cachy-console shortcut --queue-defaults   Discord and Spotify tiles"

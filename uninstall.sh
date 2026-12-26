#!/usr/bin/env bash
# Remove cachy-console.
#
# Your config is left in place unless you ask for it to go, since reinstalling
# and having to choose the display again is a pointless annoyance.
#
#   ./uninstall.sh            remove the commands and services
#   ./uninstall.sh --purge    also remove the config file
set -euo pipefail

BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
UNIT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/systemd/user"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/cachy-console"

PURGE=0
[[ "${1-}" == --purge ]] && PURGE=1

say() { printf '%s\n' "$*"; }

say "== services =="
for unit in cachy-console-watch cachy-console-audio cachy-console-pocket cachy-console-saves; do
    if [[ -e "$UNIT_DIR/$unit.service" ]]; then
        # Stopping the audio daemon properly matters: it unmutes anything it
        # muted on the way out.
        systemctl --user disable --now "$unit.service" 2>/dev/null || true
        rm -f "$UNIT_DIR/$unit.service"
        say "  removed $unit.service"
    fi
done
for unit in cachy-console-games-sync.timer cachy-console-games-sync.service \
            cachy-console-emulators.timer cachy-console-emulators.service; do
    if [[ -e "$UNIT_DIR/$unit" ]]; then
        systemctl --user disable --now "$unit" 2>/dev/null || true
        rm -f "$UNIT_DIR/$unit"
        say "  removed $unit"
    fi
done
systemctl --user daemon-reload 2>/dev/null || true

say "== commands =="
for tool in cachy-console cachy-console-display cachy-console-watch \
            cachy-console-audio cachy-console-exit cachy-console-shortcut \
            cachy-console-app cachy-console-art cachy-console-settings \
            cachy-console-session cachy-console-pads \
            cachy-console-prompt cachy-console-compat cachy-console-splash \
            cachy-console-tray cachy-console-guide cachy-console-emudeck \
            cachy-console-games cachy-console-controllers cachy-console-achievements cachy-console-gamemenu \
            cachy-console-emulators; do
    if [[ -e "$BIN_DIR/$tool" ]]; then
        rm -f "$BIN_DIR/$tool"
        say "  removed $tool"
    fi
done
rm -f "$BIN_DIR/projector-exit"
rm -rf "$HOME/.local/lib/cachy-console"

rm -f "$APP_DIR/cachy-console.desktop" "$APP_DIR/cachy-console-settings.desktop" \
      "$APP_DIR/cachy-console-exit.desktop" "$APP_DIR/cachy-console-games.desktop"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/cachy-console.svg"
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/cachy-console-session-env.desktop"

# The KWin rules that keep console mode from taking the desk's focus. Plasma 6
# keeps the list under Order, older KWin under rules/count; KWin rewrites the
# one into the other, so both are read and both are written.
rules="${XDG_CONFIG_HOME:-$HOME/.config}/kwinrulesrc"
if command -v kreadconfig6 >/dev/null && command -v kwriteconfig6 >/dev/null; then
    listed="$(kreadconfig6 --file "$rules" --group General --key Order 2>/dev/null),$(
              kreadconfig6 --file "$rules" --group General --key rules 2>/dev/null)"
    if [[ ",$listed," == *,cachy-console-gamescope* ]]; then
        for group in cachy-console-gamescope cachy-console-gamescope-wayland; do
            for key in Description wmclass wmclassmatch acceptfocus acceptfocusrule; do
                kwriteconfig6 --file "$rules" --group "$group" --key "$key" --delete
            done
        done
        left="$(tr , '\n' <<<"$listed" | grep -vxE 'cachy-console-gamescope(-wayland)?' \
                | grep -v '^$' | awk '!seen[$0]++' | paste -sd, -)" || true
        kwriteconfig6 --file "$rules" --group General --key Order "$left"
        kwriteconfig6 --file "$rules" --group General --key rules "$left"
        kwriteconfig6 --file "$rules" --group General --key count \
            "$( [[ -z "$left" ]] && echo 0 || tr , '\n' <<<"$left" | wc -l )"
        qdbus6 org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true
        say "  removed the KWin focus rules"
    fi
fi

if (( PURGE )); then
    rm -rf "$CONFIG_DIR"
    say "  removed $CONFIG_DIR"
else
    say
    say "Config kept at $CONFIG_DIR (use --purge to remove it)."
fi

say
if [[ -e /etc/pacman.d/hooks/cachy-console-gamescope-rt.hook ||
      -e /etc/udev/rules.d/61-cachy-console-cpu-power.rules ]]; then
    say
    say "Realtime scheduling for gamescope or CPU power in the overlay is still on."
    say "To take those out too:"
    say "  sudo rm -f /etc/pacman.d/hooks/cachy-console-gamescope-rt.hook"
    say "  sudo rm -f /etc/udev/rules.d/61-cachy-console-cpu-power.rules"
    say "  sudo setcap -r /usr/bin/gamescope"
fi

say "Some things this cannot undo for you:"
say "  - the USB helper that hides other controllers during a session. The"
say "    AUR package removes its copy; a home install leaves:"
say "      sudo rm -f /usr/local/libexec/cachy-console-usb"
say "      sudo rm -f /usr/share/polkit-1/actions/org.cachyconsole.usb.policy"
say "      sudo rm -f /etc/polkit-1/rules.d/50-cachy-console-usb.rules"
say "  - the udev rule from cachy-console hide-controllers, if you ran it. Empty"
say "    IGNORE_CONTROLLERS and run it again before uninstalling, or afterwards:"
say "      sudo rm /etc/udev/rules.d/70-cachy-console-hide-controllers.rules"
say "    and unplug the device once to get its gamepad back."
say "  - the udev rules that let you use a USB-CEC adapter and rhythm-game"
say "    instruments without root. The AUR package removes its copies; a home"
say "    install leaves (harmless to keep):"
say "      sudo rm -f /etc/udev/rules.d/60-cachy-console-cec.rules"
say "      sudo rm -f /etc/udev/rules.d/61-cachy-console-instruments.rules"
say "  - game fixes from cachy-console compat (Assassin's Creed's EaglePatch),"
say "    which keep those games working with a controller. To take them out too,"
say "    before uninstalling: cachy-console compat remove APPID"
say "  - Steam's DevTools port, turned on for the player-one setting. If nothing"
say "    else uses it (Decky Loader does), turn it off and restart Steam:"
say "      rm ~/.local/share/Steam/.cef-enable-remote-debugging"
say "  - leftover Discord or Spotify tiles in your Steam library."
say "    Remove it before uninstalling with: cachy-console shortcut --revert"
say "  - CAP_SYS_NICE on gamescope, if you granted it. To drop it:"
say "      sudo setcap -r \$(command -v gamescope)"

#!/usr/bin/env bash
# Run every test. Nothing here touches your displays, your audio or Steam:
# the tests drive the logic with fakes, so they are safe mid-game.
set -uo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1

# Never the emulators this PC has: each suite brings its own.
export CACHY_EMULATOR_PATH="" CACHY_FLATPAK_APPS="" CACHY_GAME_MENU="off"

failed=0
for suite in test-display.py test-watch.py test-prompt.py test-steam-restart.py test-exit.py test-session-select.py test-audio.py test-hdmi-audio.py test-shortcut.py test-app.py test-controllers.py test-layouts.py test-pad-layouts.py test-pads.py test-party.py test-emudeck.py test-games.py test-achievements.py test-gamemenu.py test-display-choice.py test-gamescope-args.py test-compat.py test-heal.py test-place-script.py test-settings.py test-desktop.py test-screen.py test-version.py test-wayland-heal.py test-update.py test-games-only.py test-packaging.py test-emulators.py test-expansions.py; do
    printf '\n===== %s =====\n' "$suite"
    if ./"$suite" > /tmp/cachy-console-$suite.log 2>&1; then
        tail -1 /tmp/cachy-console-$suite.log
    else
        cat /tmp/cachy-console-$suite.log
        failed=$(( failed + 1 ))
    fi
done

printf '\n'
if (( failed )); then
    printf '%d suite(s) failed.\n' "$failed"
    exit 1
fi
printf 'All suites passed.\n'

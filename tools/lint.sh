#!/usr/bin/env bash
# The checks CI runs, runnable here too.
#
#   tools/lint.sh          both
#   tools/lint.sh shell    shellcheck on every bash script
#   tools/lint.sh python   ruff on every Python one
#
# The scripts have no file extensions, so they are found by their first line
# rather than by name. Python is held to errors that are bugs whatever the
# style -- syntax errors, undefined names, comparisons that are always true --
# so this never argues about formatting.
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

scripts_with() {
    local pattern="$1" f
    for f in bin/* share/root/* tools/* tests/* *.sh packaging/*.sh expansions/*/*; do
        [[ -f "$f" ]] || continue
        grep -qE "$pattern" <<<"$(head -n1 -- "$f")" && printf '%s\n' "$f"
    done
    return 0
}

lint_shell() {
    local -a files
    mapfile -t files < <(scripts_with '^#!.*\b(ba)?sh\b')
    echo "shellcheck: ${#files[@]} scripts"
    shellcheck --severity=warning "${files[@]}"
}

lint_python() {
    local -a files
    mapfile -t files < <(scripts_with '^#!.*python3?')
    echo "ruff: ${#files[@]} scripts"
    ruff check --no-cache --select E9,F63,F7,F82 "${files[@]}"
}

case "${1:-all}" in
    shell)  lint_shell ;;
    python) lint_python ;;
    all)    lint_shell; lint_python ;;
    *)      echo "usage: $0 [shell|python]" >&2; exit 2 ;;
esac

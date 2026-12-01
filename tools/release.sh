#!/usr/bin/env bash
# Publish a release: the version, the tag, and the GitHub release that
# `cachy-console update` and the Cachy Console window offer to everyone.
#
#   tools/release.sh 0.2.0              do it
#   tools/release.sh 0.2.0 --dry-run    say what it would do, change nothing
#   tools/release.sh 0.2.0 --notes F    use F as the release notes
#
# Run it on the development branch, clean and pushed. It bumps VERSION and the
# release PKGBUILD there, merges that branch into main (main is never committed
# to directly), tags main, pushes both, creates the GitHub release, and goes
# back to the branch it started on. The notes default to the commit subjects
# since the last release, for editing on GitHub afterwards if wanted.
#
# The GitHub token comes from git's credential helper -- the same one `git push`
# uses -- and is never printed or written anywhere.
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

REPO_API="https://api.github.com/repos/loguefx/CachyOS_SteamOS"
MAIN=main

die() { printf 'release: %s\n' "$*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }

version="${1-}"
shift || true
dry=0
notes_file=""
while (( $# )); do
    case "$1" in
        --dry-run) dry=1 ;;
        --notes)   notes_file="${2-}"; shift ;;
        *)         die "unknown option: $1" ;;
    esac
    shift
done

[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "usage: tools/release.sh X.Y.Z [--dry-run] [--notes FILE]"
tag="v$version"
branch="$(git rev-parse --abbrev-ref HEAD)"
current="$(cat VERSION)"

[[ "$branch" != "$MAIN" ]] || die "run this on the development branch, not $MAIN"
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || die "commit or stash your changes first"
git fetch -q origin --tags
[[ "$(git rev-parse HEAD)" == "$(git rev-parse "origin/$branch" 2>/dev/null)" ]] ||
    die "push $branch first, so the release is what is on GitHub"
! git rev-parse -q --verify "refs/tags/$tag" >/dev/null || die "$tag already exists"
# Newer than the last one, compared as numbers: 0.10.0 comes after 0.9.0.
newest="$(printf '%s\n%s\n' "$current" "$version" | sort -V | tail -1)"
[[ "$newest" == "$version" && "$version" != "$current" ]] ||
    die "$version is not newer than $current"

previous="$(git describe --tags --abbrev=0 "origin/$MAIN" 2>/dev/null || true)"
if [[ -n "$notes_file" ]]; then
    notes="$(cat -- "$notes_file")"
else
    range="${previous:+$previous..}HEAD"
    notes="$(git log --no-merges --format='- %s' "$range" -- . ':!aur/*/.SRCINFO')"
    [[ -n "$notes" ]] || notes="- Maintenance release"
fi

say "Releasing $tag from $branch (previous: ${previous:-none})"
say
say "$notes"
say
if (( dry )); then
    say "--dry-run: would bump VERSION and packaging/cachyos/PKGBUILD to $version,"
    say "merge $branch into $MAIN, tag $tag, push, and create the GitHub release."
    exit 0
fi

token="$(printf 'protocol=https\nhost=github.com\n\n' | git credential fill 2>/dev/null |
         sed -n 's/^password=//p')"
[[ -n "$token" ]] || die "no GitHub token in git's credential helper (push once with a token)"

# 1. The bump, on the development branch.
printf '%s\n' "$version" > VERSION
sed -i "s/^pkgver=.*/pkgver=$version/; s/^pkgrel=.*/pkgrel=1/" packaging/cachyos/PKGBUILD
git add VERSION packaging/cachyos/PKGBUILD
git commit -q -m "Release $version"
git push -q origin "$branch"

# 2. Into main, tagged. Back to the branch whatever happens from here.
trap 'git checkout -q "$branch"' EXIT
git checkout -q "$MAIN"
git pull -q --ff-only origin "$MAIN"
git merge -q --no-ff "$branch" -m "Merge $branch: release $version"
git tag -a "$tag" -m "cachy-console $version"
git push -q origin "$MAIN" "$tag"

# 3. The GitHub release.
body="$(python3 -c 'import json,sys; print(json.dumps({"tag_name": sys.argv[1],
    "name": "Cachy Console " + sys.argv[2], "body": sys.stdin.read(),
    "draft": False, "prerelease": False}))' "$tag" "$version" <<<"$notes")"
# The token goes to curl in a file only this user can read, never on its
# command line, where any process on the machine could see it in ps.
headers="$(mktemp)"
chmod 600 "$headers"
trap 'rm -f "$headers"; git checkout -q "$branch"' EXIT
printf 'Authorization: Bearer %s\nAccept: application/vnd.github+json\n' "$token" > "$headers"
unset token
url="$(curl -fsS -X POST -H @"$headers" \
        "$REPO_API/releases" --data-binary @- <<<"$body" |
       python3 -c 'import json,sys; print(json.load(sys.stdin)["html_url"])')" ||
    die "the tag is pushed, but GitHub did not create the release; make it by hand from $tag"

say "Released: $url"
say "Everyone's Cachy Console window will offer $version within a day."

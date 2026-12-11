#!/bin/sh

set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
common_git_dir=$(git -C "$repo_dir" rev-parse --path-format=absolute --git-common-dir)
stable_repo_dir=$(dirname -- "$common_git_dir")
test_home=$(mktemp -d "${TMPDIR:-/tmp}/whisperx-install-test.XXXXXX")

cleanup() {
  rm -R "$test_home"
}

trap cleanup EXIT HUP INT TERM

mkdir -p "$test_home/.hammerspoon"
printf 'old hammerspoon config\n' >"$test_home/.hammerspoon/init.lua"

HOME=$test_home WHISPERX_SKIP_SERVICES=1 "$repo_dir/scripts/install-whisperx.sh" >/dev/null

test "$(readlink "$test_home/.hammerspoon/init.lua")" = \
  "$stable_repo_dir/.hammerspoon/init.lua"
test "$(readlink "$test_home/.whisperx_daemon/mlx_daemon.py")" = \
  "$stable_repo_dir/.whisperx_daemon/mlx_daemon.py"
grep -Rqx 'old hammerspoon config' "$test_home/.dotfiles-backups"

plist=$test_home/Library/LaunchAgents/com.daiego.whisperx-daemon.plist
plutil -lint "$plist" >/dev/null
test "$(plutil -extract ProgramArguments.0 raw "$plist")" = \
  "$test_home/.whisperx_daemon/mlx-venv/bin/python"
test "$(plutil -extract ProgramArguments.1 raw "$plist")" = \
  "$test_home/.whisperx_daemon/mlx_daemon.py"

printf 'WhisperX install checks passed.\n'

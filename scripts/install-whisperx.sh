#!/bin/sh
# Install Cmd+D dictation on macOS: Hammerspoon records the microphone, a local
# MLX Whisper daemon transcribes the clip, and Hammerspoon pastes the text.
#
# Set WHISPERX_SKIP_SERVICES=1 to link files and write the LaunchAgent without
# creating the Python environment or starting any service.

set -eu

script_repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
common_git_dir=$(git -C "$script_repo_dir" rev-parse --path-format=absolute --git-common-dir)
repo_dir=$(dirname -- "$common_git_dir")
backup_root="$HOME/.dotfiles-backups/$(date '+%Y%m%dT%H%M%S')"

label=com.daiego.whisperx-daemon
daemon_dir=$HOME/.whisperx_daemon
venv_dir=$daemon_dir/mlx-venv
launch_agents=$HOME/Library/LaunchAgents
plist=$launch_agents/$label.plist

link_target() {
  source_path=$1
  target_path=$2
  relative_path=${target_path#"$HOME"/}

  mkdir -p -- "$(dirname -- "$target_path")"

  if [ -L "$target_path" ] && [ "$(readlink "$target_path")" = "$source_path" ]; then
    return
  fi

  if [ -e "$target_path" ] || [ -L "$target_path" ]; then
    backup_path=$backup_root/$relative_path
    mkdir -p -- "$(dirname -- "$backup_path")"
    mv -- "$target_path" "$backup_path"
  fi

  ln -s -- "$source_path" "$target_path"
}

link_target "$repo_dir/.hammerspoon/init.lua" "$HOME/.hammerspoon/init.lua"
link_target "$repo_dir/.whisperx_daemon/mlx_daemon.py" "$daemon_dir/mlx_daemon.py"

mkdir -p "$launch_agents"
cat >"$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$label</string>
  <key>ProgramArguments</key>
  <array>
    <string>$venv_dir/bin/python</string>
    <string>$daemon_dir/mlx_daemon.py</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>StandardOutPath</key>
  <string>$daemon_dir/daemon.log</string>
  <key>StandardErrorPath</key>
  <string>$daemon_dir/daemon.err.log</string>
</dict>
</plist>
EOF
plutil -lint "$plist" >/dev/null

if [ "${WHISPERX_SKIP_SERVICES:-0}" = 1 ]; then
  exit 0
fi

if [ ! -x /opt/homebrew/bin/ffmpeg ]; then
  printf 'Missing /opt/homebrew/bin/ffmpeg. Run: brew install ffmpeg\n' >&2
fi
if [ ! -d /Applications/Hammerspoon.app ]; then
  printf 'Missing Hammerspoon. Run: brew install --cask hammerspoon\n' >&2
fi

if [ ! -x "$venv_dir/bin/python" ]; then
  /usr/bin/python3 -m venv "$venv_dir"
fi
"$venv_dir/bin/python" -m pip install --quiet -r "$repo_dir/.whisperx_daemon/requirements.txt"

uid=$(id -u)
launchctl bootout "gui/$uid" "$plist" 2>/dev/null || true
launchctl bootstrap "gui/$uid" "$plist"

if pgrep -xq Hammerspoon; then
  osascript -e 'quit app "Hammerspoon"'
  sleep 2
fi
open -g -a Hammerspoon 2>/dev/null || true

printf 'Installed %s. The model loads in about 20 seconds.\n' "$label"
printf 'Press Cmd+D to start and stop dictation. Hammerspoon needs Microphone and Accessibility access.\n'

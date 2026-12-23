# dotfiles

Personal dotfiles that make my life easier! :D

## Repository layout

Configuration follows its natural home-directory path. XDG applications live under `.config/<tool>/`, while tools whose canonical files are in `$HOME` retain names such as `.zshrc`, `.vimrc`, and `.skhdrc`. Machine-specific configuration bundles that intentionally contain several home-directory trees live under `profiles/`, such as `profiles/omarchy/`.

Avoid adding a second top-level directory for an application already represented under `.config/`, and avoid keeping both legacy and XDG variants of the same active configuration.

## Voice dictation on macOS

Wispr Flow handles dictation. Press Cmd+D to start and press it again to stop. Its settings stay outside this repository because the app rewrites them and stores personal data with them. On a new Mac, set these shortcuts in Wispr Flow:

- Hands-free: Cmd+D.
- Push-to-talk: F19. Wispr Flow requires a key here. F19 is not on a MacBook keyboard, so it does not start dictation by accident.

### Local WhisperX fallback

The local WhisperX setup is still here, but its Cmd+D hotkey is off. To use it, remove Cmd+D from Wispr Flow, change `hs.hotkey.new` to `hs.hotkey.bind` in `.hammerspoon/init.lua`, and restart Hammerspoon. Cmd+D then starts and stops the recording. Hammerspoon records the microphone with `ffmpeg`. A local MLX Whisper daemon on `127.0.0.1:8765` transcribes the clip. Hammerspoon then copies the text to the clipboard and pastes it at the cursor. The text stays on the clipboard in case the paste goes to the wrong place.

Install Hammerspoon and `ffmpeg` with Homebrew, then run:

```sh
./scripts/install-whisperx.sh
```

The installer links `.hammerspoon/init.lua` and `.whisperx_daemon/mlx_daemon.py` into the home directory. It backs up existing files under `~/.dotfiles-backups/`. It creates the Python environment in `~/.whisperx_daemon/mlx-venv`, installs `.whisperx_daemon/requirements.txt`, and starts the `com.daiego.whisperx-daemon` LaunchAgent. The first start downloads the `mlx-community/whisper-small-mlx` model. Give Hammerspoon Microphone and Accessibility access in System Settings. Without Accessibility access, Hammerspoon copies the text but does not paste it.

The Omarchy profile uses a separate Linux setup, bound to `SUPER + D` in `.config/hypr/bindings.lua`.

## Agent setup

This repository keeps the portable configuration for the company and personal Codex homes, Claude Code, and both Pi profiles in one place. It includes global instructions, settings, skills, prompts, extensions, MCP server definitions that do not contain credentials, shared agent customizations, launchers, and the Pi extension package lock.

Authentication files, OAuth state, session histories, caches, databases, downloaded plugins, generated system skills, and per-machine trust state stay outside Git.

Clone the repository at `~/Documents/code-stuff/dotfiles`, then run:

```sh
./scripts/install-agent-configs.sh
```

The installer links every tracked file under `.agent-customizations`, `.codex`, `.codex-personal`, `.claude`, `.pi`, and `.local/bin` into the matching path in the home directory. It also shares `AGENTS.md` and skills between the personal Codex home and the managed Pi/default Codex sources. It links the instructions, settings, status line, commands, hooks, and skills of the personal Claude Code home `~/.claude-personal` to the matching entries in `~/.claude`. It preserves an existing file, link, or directory in a timestamped directory under `~/.dotfiles-backups/` before replacing it. Future pulls update the linked files immediately.

When Codex, Claude Code, or Pi starts inside Herdr, the shared integration labels its tab with the harness name. Herdr combines the project workspace and harness on the bold top line, such as `chessan · codex`. The first prompt asks the model to infer a short task name and call `herdr agent rename`, which puts the task description on the lower line.

`codex-company` uses `~/.codex`, while `codex-personal` uses `~/.codex-personal`; their authentication stays separate. `claude` uses the Eve work account in `~/.claude`, while `claude-personal` sets `CLAUDE_CONFIG_DIR` to `~/.claude-personal` for the personal account. Each Claude Code home keeps its own login, sessions, plugins, and project memory. Pi keeps authentication and MCP credentials under each profile. Sign in separately on a new machine after installing the links.

The Pi dependency versions live in `.pi/agent/npm/package-lock.json`. Pi installs the packages listed in its settings when it starts. If a local Pi installation needs the shared dependency tree directly, run `npm install --prefix ~/.pi/agent/npm` after reviewing the lockfile.

See `docs/agent-config-maintenance.md` before changing or refreshing the shared harness setup.

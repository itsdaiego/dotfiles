# Rex instructions

Read this file before diagnosing, changing, or documenting Rex on a Mac.

The shared Rex configuration is the repository `.config/rex/init.lua` and `.config/rex/large-picker.py`, mirroring `tmux`-style bindings from `~/.config/herdr/config.toml`. The active configuration on a configured Mac is `~/.config/rex/init.lua` and `~/.config/rex/large-picker.py`. Keep changes to the two pairs of files in sync when the local configuration is not already linked to this repository.

Reload Rex after an `init.lua` change with `Ctrl+B`, then `R`, or `rex config reload`. Run `rex config check` afterward; it should report zero diagnostics.

## Keybindings

`Ctrl+B` enters a one-key tmux-style prefix mode (`rex.mode("tmux_prefix", ...)`), used instead of Rex key sequences so number keys reliably switch sessions by index.

| Key | Action |
| --- | --- |
| `Ctrl+B`, then `W` | Large picker listing every running program; opens the exact selected pane |
| `Ctrl+B`, then `A` | Large picker listing agents with their Rex session names |
| `Ctrl+B`, then `N` / `P` | Next / previous tab |
| `Ctrl+B`, then `X` | Close the focused pane |
| `Ctrl+B`, then `Z` | Toggle maximize/restore on the focused pane |
| `Ctrl+B`, then `0`–`9` | Go to session by Herdr's zero-based order |
| `Ctrl+B`, then `B` | Toggle the sidebar |
| `Ctrl+B`, then `S` | Split down |
| `Ctrl+B`, then `V` | Split right |
| `Ctrl+B`, then `R` | Reload the Rex config |
| `Ctrl+B`, then `H`/`J`/`K`/`L` | Focus pane in that direction |
| `Alt+H`/`J`/`K`/`L` | Focus pane in that direction, without the prefix |
| `Alt+Arrow` | Resize the focused pane 10% in that direction |
| `Ctrl+B`, then `Alt+H`/`J`/`K`/`L` | Resize the focused pane 1% in that direction |
| `Ctrl+B`, then `Shift+R` | Enter resize mode (arrows or `H`/`J`/`K`/`L`; exit with Enter, Escape, or the same chord again) |
| `Ctrl+B` twice | Send a literal `Ctrl+B` to the terminal |

The two pickers (`large_program_picker`, `large_agent_picker`) open as floating terminal panes at 84% of the window's width and 78% of its height, because Rex's native picker has a fixed size that is too small on the vertical display. `picker_snapshot()` gathers one in-process Rex snapshot before opening a picker; querying each pane's process separately made the picker take 1–2 seconds instead of about 0.5.

## Keeping focus zoomed across panes

Rex's native `pane.focus` ends any zoom in the window when it moves focus (confirmed in `session.focus_direction`'s API notes: "Moving focus ends any zoom in the window"). That means `Ctrl+B Z` to maximize a pane, then moving focus to a neighbor, used to reset the whole window back to its tiled layout instead of staying maximized on the newly focused pane.

`zoom_aware_focus` in `init.lua` wraps `session.focus_direction` and `session.zoom_block`: it reads whether the active window is zoomed before moving focus, moves focus in the requested direction, then re-zooms the window on the pane focus landed on if it was zoomed before. All of the direction bindings above (`Ctrl+B H`/`J`/`K`/`L` and `Alt+H`/`J`/`K`/`L`) use this action instead of the native `pane.focus`. When the window isn't zoomed, it behaves exactly like `pane.focus`.

Opening a floating picker temporarily ends zoom in the source window. The picker receives the source pane ID and re-enables zoom before it closes or switches elsewhere. Each target window's zoom state is also carried in the snapshot, so selecting a pane re-enables zoom there when that window was previously maximized.

## Sidebar size patch

Rex's sidebar text setting caps out at 15pt in its own UI, and the sidebar is pinned to the right and always visible. The current setup patches past that cap directly in `/Users/daiego/Library/Preferences/com.superlogical.rex.plist`, since Rex is a signed, closed-source app and patching its binary would be brittle:

- Sidebar text: 25pt
- Sidebar width: 600
- Backup of the original binary: `~/Library/Application Support/com.superlogical.rex/Patches/Rex-2042-original.app`

A Rex update can overwrite this patch and reset the sidebar to its default size and width. The settings UI's own size control still caps at 15pt; using it can also reset the patched value.

## Status row backgrounds patch

Rex marks a working agent with three small dots and a finished agent with a small blue dot, which are hard to notice. `patches/RexStatusRows.m` is a small dylib that paints the whole sidebar row instead, using the active Rex theme's colors:

- Working: the theme's yellow (ANSI 3), with a slow pulse.
- Finished and not yet checked: the theme's blue (ANSI 4).
- Everything else, including finished sessions you already looked at: no background.

A finished row counts as unchecked only when it went from working to done while it was not the selected row in the active Rex window. Selecting the row clears it. Rows that are already done when Rex starts count as checked, so a Rex restart also clears every blue row. The seen state is keyed by the row's title because Rex recycles row views.

The dylib finds the row views by Objective-C class name (`TabItemView`, `TabStatusIndicatorView`, `TabStatusDotView`) and reads the row's `isSelected` ivar by name through the runtime. It does not hardcode Swift memory offsets. When a Rex update renames those classes, the hooks are skipped and Rex runs unchanged.

Apply or reapply after a Rex update with `python3 .config/rex/patches/patch-status-rows.py --restart`. The script backs up the untouched app to `~/Library/Application Support/com.superlogical.rex/Patches/Rex-<build>-original.app` the first time it sees a build. Then it builds the dylib into `Contents/Frameworks`, adds one weak load command to the Rex executable, and re-signs the app ad hoc with `com.apple.security.cs.disable-library-validation` added to Rex's existing entitlements. The load command is weak, so Rex still starts if the dylib is missing. The sidebar font patch is separate and must also be reapplied after an update.

Tune it with `defaults write com.superlogical.rex <key> <value>`; colors follow theme changes live, other keys apply after a restart: `RexStatusRows.enabled`, `RexStatusRows.workingANSI`, `RexStatusRows.doneANSI`, `RexStatusRows.workingAlpha`, `RexStatusRows.doneAlpha`, `RexStatusRows.pulseWorking`, `RexStatusRows.cornerRadius`, `RexStatusRows.insetX`, `RexStatusRows.insetY`, and `RexStatusRows.includeTabBar`. Set `RexStatusRows.debug` to `YES` to log row state changes to `~/Library/Logs/RexStatusRows.log`; with debug on, `touch ~/Library/Logs/RexStatusRows.dump` logs every row's view tree.

Run `python3 -m unittest tests.test_patch_status_rows` from `.config/rex` after changing the patch.

## Agent recovery after a Rex restart

Pi 1.5 does not implement Rex's Program Resume Protocol. The global `.pi/agent/extensions/rex-program-resume.ts` extension fills that gap. On each interactive session start, it reports an authenticated `pi --session <absolute-session-file>` command through OSC 7577. It keeps the Rex token inside the Pi process so tools and child processes do not inherit it.

Rex trusts those commands only when the session file is below the shared `~/.pi/agent/sessions` directory used by `pi` and `pi-work`. The rule lives near the top of `init.lua`. Pi Personal is intentionally excluded because it needs its separate configuration root restored as well as its session file; a plain `pi --session` command would reopen it with the work profile.

After changing this integration, run the extension test and `rex config check`. In a live Pi pane, `rex block call -b "$REX_BLOCK" program_resume_records` should show one chosen, trusted record whose program is the active Pi profile.

## Session naming and notifications

New interactive Pi sessions receive a semantic Pi session name on their first prompt. That persisted Pi name appears in `/resume` and Pi Pocket, and the integration mirrors it to the Rex sidebar entry for the agent's terminal block. The containing Rex session remains the workspace. The `rename-session` skill supports Pi, Herdr, Rex, and Claude Code Remote as naming targets; see `.agent-customizations/rename-session/SKILL.md`. Rex also shows a macOS notification when an agent finishes while Rex is in the background (no sound or Dock badge, matching the Herdr setup), configured in the same preferences file as the sidebar patch.

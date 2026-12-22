# Code map: spec format and renderer

The `code-story` skill draws an interactive code map: a layered graph of the code on the left, and a read-only code editor on the right. You describe the map in a JSON spec. `scripts/code_map.py` checks every file and line number against the checkout, pulls in the source or the diff, and writes one self-contained HTML page. The page needs no network access.

## Commands

```bash
M=<code-story skill dir>/scripts/code_map.py
python3 "$M" scan <repo> --under <subdir>          # file-level import graph (JSON) when no graphify graph exists
python3 "$M" check <spec.json> --show-notes        # validate and show every note beside its real source line
python3 "$M" render <spec.json> --out <dir>/index.html
python3 "$M" serve <dir>/index.html --feature "Intake setup" --link <MR URL>   # list it on the hub (port 7770); returns at once
python3 "$M" serve                                 # just make sure the hub runs; its home page lists every map
python3 "$M" hub install                           # start the hub at login (launchd); also uninstall, status
python3 "$M" mrs --project group/repo --search "text"        # list matching MRs, every page
python3 "$M" stack --project group/repo --mr 30806           # find the whole stack around one MR
python3 "$M" render-stack <manifest.json> --out-dir <dir> --allow-pending   # one map per MR; unfinished ones show "being written"
python3 "$M" dossier --repo <repo> --base <sha> --head <sha> --out <file>    # one file with an MR's diff and numbered files
python3 "$M" serve <dir>                                     # serve a stack folder; pages fill in as specs land
python3 "$M" serve <dir> --risk                              # ...and start the background risk job once every page is ready
python3 "$M" risk-stack <manifest.json> --detach             # assess each MR in the background and fill its risk chip
python3 "$M" themes                                # list theme slugs
```

Keep each map in its own folder under `/tmp/code-maps/<repository>-<slug>/`, next to its `spec.json`. Never write a spec or a page into the repository being explained.

`check` exits with status 1 and lists every problem. Validation proves that a line exists, but not that the note describes it. Always read the `--show-notes` output and fix any note that sits on the wrong line before you render.

## What the page shows

- **Header:** the title, `source` or `diff` mode, the repository and commit, and a theme picker. The picker lists every Macmarchy palette from `~/Documents/code-stuff/python/macmarchy/themes/*.yaml` (override with `--themes-dir` or `CODE_MAP_THEMES_DIR`). It starts on the theme in `~/.config/theme-switcher/current`, so the page matches the desktop. `--theme <slug>` sets a different default. Without Macmarchy, a small built-in set is used. The last choice is remembered in the browser.
- **Graph:** each layer is a column, and the flow runs from top to bottom. Each box is one node, and it shows its label, `file:start-end`, and its added and removed line counts in diff mode. The critical path uses the accent color, and its steps are numbered. Hover a box to highlight its links. Drag to pan, scroll or pinch to zoom, and press `f` to fit.
- **Explanation panel:** sits under the graph and shows the selected node's `detail`: a kicker like "Step 4 of 8 · Domain", the label, a clickable `file:start-end`, a few paragraphs of context, and "from / to" links to neighboring nodes. Prev and Next buttons walk the path. Drag the divider above it to resize it, or press `e` (or the **Explain** button) to hide it. In the detail text, `` `code` `` renders as inline code, a line starting with `- ` becomes a bullet, and `L123` becomes a link that jumps the editor to line 123 of the node's file. In diff mode, a link to an unchanged line switches the editor to the full file.
- **Layout:** **Swap** (or `s`) puts the code editor on the left and the graph on the right. Both panes resize with the vertical divider. The page remembers the side, the panel height, and whether the panel is shown.
- **Zoom the code:** `Ctrl+B` then `z`, as in tmux, hides the graph side so the code editor fills the window. The same keys bring the graph back at the exact pan and zoom it had. `Ctrl+B` followed by anything else, or by nothing for a second, still reaches the editor, so Vim's page up keeps working. Zoom is not remembered between page loads.
- **Critical path bar:** the numbered steps in order. Use `←`/`→` (or `j`/`k`) to walk them.
- **Navigation:** ⌘-click (Ctrl-click elsewhere) a name to go to its definition, and hold ⌘ to see which names are links. F12 does the same at the cursor. ⌘K (or **Go to…**) opens a fuzzy finder over the map's boxes, the classes, functions, methods, types, and top-level constants defined in the code the map covers (in diff mode, every file the change touches, even files with no box), and the map's files. When the map is served, it also covers every file in the repository. Pick a symbol to jump to its definition line; type `path:123` to land on a line. Symbols come from line patterns for Python, TypeScript and JavaScript, Go, and Rust, collected at render time, so they work in an unserved page too. `⌥←`/`⌥→` and the ← → buttons by the file name go back and forward. Click the code, then press `/` to search the open file (smart case), with `n`/`N` for the next and previous match.
- **Vim mode:** the **Vim** button turns on Vim keys in the editor, with a block cursor and a mode tag. Supported: `hjkl` and arrows with counts, `w b e`, `0 ^ $`, `gg`, `G`, `123G`, `{ }`, `Ctrl-d/u/f/b`, `zz`, `/ n N * #`, `:123`, `:e path`, `:noh`, `gd` (go to definition), `Ctrl-o`/`Ctrl-i` (jump back and forward), `v`/`V` (select), `y` (copy), and `ga` (ask Pi about the line or selection).
- **Ask Pi:** select code, explanation text, or an earlier answer, then click **Ask Pi** next to the selection or press ⌘I. Right-click a box to ask about it. The header's **Ask Pi** asks about the current step. Each question opens its own draggable, resizable chat window that you can minimize, or maximize to 70% of the window's width and height (⤢, or double-click its title bar; again to restore). Several can stay open while you read. Answers stream over server-sent events and type out at a steady pace with a cursor, after a "Thinking…" line with the elapsed time. The window follows new text while you are at the bottom; scroll up to read and it stops following and offers **↓ Latest**. The first message carries the selection with its `path:line` range, and you can paste or drop images. Pi's answers stream in, and `path:line` references in them open in the editor. Where the chat goes depends on how the page was opened:
  - **Served** (`code_map.py serve`): a live chat. Each window is one `pi --mode rpc` process in the map's repository, with read-only tools (`read`, `grep`, `find`, `ls`), no MCP servers, and the map's summary, commit, and path in its system prompt. Sessions are saved, so `/resume` in the repository lists them.
  - **Inside a Pi Pocket artifact:** the message goes into the session's message box for you to send. Pocket only allows one-way messages, so answers appear in the Pocket chat.
  - **Opened as a plain file:** the window shows the `serve` command to start a live chat and copies the prompt.
- **Fonts and zoom:** **Aa** picks the interface font and the code font from the fonts installed on the machine (from `fc-list`, monospaced fonts for code), or any other family by name, plus the code size and the page zoom. The page opens at 170% by default. In Firefox it reads the zoom Firefox already applies to the page's address and scales itself by the difference, so the total is exactly the chosen zoom.
- **Saved choices:** theme, fonts, code size, zoom, Vim mode, and the swapped layout are saved in `~/.config/code-map/prefs.json` (override with `CODE_MAP_PREFS`). The renderer bakes them into every new map, and the server reads and writes them, so a choice made in one map follows every map, whatever the port. The browser keeps a copy too, and the newest choice wins.
- **Stack bar** (stack pages only): the stack's name, ‹ › and `<`/`>` to move between MRs, the MR's GitLab link and title, and chips for its state, CI, open threads, a map that is still being written, and risk. **All N MRs** lists the whole stack with each summary and risk reason. When served, moving between MRs swaps the page in place without reloading the window, and the browser's back and forward buttons do the same. A page whose map lands or is re-rendered swaps itself in the same way and keeps the selected step. Open Ask Pi chat windows move over to the new page and keep streaming.
- **Risk chip:** `risk …` (dashed) while the risk check runs, then `risk low`, `risk medium`, or `risk high`, with the review-attention label, the TypeSafe Jev result, and the reason in its tooltip. It comes from the manifest, so it updates on open pages without a re-render. The background risk job (`serve --risk` or `risk-stack`) sets `"risk": true` and writes each MR's result as it lands; a failed assessment shows `risk unknown` with the reason. A stack without a top-level `"risk": true` shows no risk chip.
- **Editor:** tabs for opened files, the file's one-line summary, and the selected node's summary. The node's line range is highlighted and scrolled into view. A dot in the gutter marks each line that has a note, and the note appears dimmed at the end of that line. Clicking a line shows its note in the bar at the bottom. `[` and `]` jump between notes. In diff mode, changed files open as a diff with old and new line numbers, and a Diff/File switch shows the whole file at head. Unchanged files open as source.

## Serving a map

Every map on a machine is served by one hub on a fixed port: `7770`, or `CODE_MAP_PORT` when it is set. The hub's home page, `http://127.0.0.1:7770/`, lists every map under `/tmp/code-maps` (or `CODE_MAP_ROOT`) and every map registered by `serve`, newest first, with a filter box. Each map keeps one address, `http://127.0.0.1:7770/m/<folder>/`, where `<folder>` is its folder under the maps root without a trailing `out` (for example `/m/butler-stack-adobe/`). A stack's address opens its first MR, and each MR has its own address below it (`/m/<folder>/mr-<iid>/`). Old tabs keep working while the hub runs, and nobody needs to remember a URL.

The home page groups maps by feature. A map's group is the `--feature` given to `serve`, or the stack's title, or the map's repository (for a worktree under `/tmp/worktrees/<repository>/<task>`, that repository). Groups are ordered by their newest map. Each map shows its title, mode, repository, commit, age, its `summary` as the description, and its links. A stack lists each MR with its title, state, summary, a link to the MR's own map, and its GitLab link from `stack.json`. Hover a map to **Move to group…** or **Add link…**, or use **Rename group…** beside a group's name. These edits are saved in the registry, keyed by the map's id, and need the page's token. The filter box matches titles, summaries, MR titles and numbers, repositories, and groups.

Each time the hub lists maps, it copies every live map's pages into the archive, `~/.local/share/code-maps/<id>/` (or `CODE_MAP_ARCHIVE`), when they changed, with a `source.json` that names the original path and Pi profile. macOS clears `/tmp`, so when a map's own folder is gone, the hub serves that copy at the same address and marks it **saved copy**. The map and its explanations stay readable. Ask Pi, ⌘K over the whole repository, and go to definition need the map's repository; when its worktree is gone too, they report that the repository is not on this machine. A saved stack keeps its pages but no longer re-renders. To drop a map for good, delete its folder in the archive and the original.

The hub rebuilds each page from its saved map data with the current template, editor code, and Macmarchy themes every time it serves it, so fixes, new keys, and theme changes reach maps rendered earlier.

`code_map.py serve <index.html or stack folder>` registers the map in `~/.config/code-map/maps.json` (or `CODE_MAP_REGISTRY`) with the chosen profile, model, thinking level, risk option, and the `--feature` group and `--link` URLs (repeatable) for the home page. When a hub already answers on the port, it prints the map's address and returns. When another program holds the port, it names the program and exits with status 1, so the caller can report it. Otherwise it starts the hub as its own background process (logging to `~/.config/code-map/hub.log`), waits until it answers, prints the address, and returns. The hub outlives the session that started it, so `serve` never needs to run as a background job. `--foreground` runs the hub in the current process instead. After a reboot, the hub runs again only when something starts it. `code_map.py hub install` adds the login agent `~/Library/LaunchAgents/com.daiego.code-map-hub.plist`, which starts the hub at login and restarts it when it fails, so the home page answers before any session runs `serve`. Run it from the primary dotfiles checkout, never from a temporary worktree, because the agent runs that copy of the script. `hub status` shows whether the agent is loaded, whether the hub answers, and what holds the port otherwise. `hub uninstall` removes the agent and keeps the saved maps.

The hub listens on `127.0.0.1` only and answers only requests whose `Host` is `127.0.0.1` or `localhost`, so a rebound DNS name cannot read a page. The page carries a random per-launch token, and every API call must send it and come from the page's own origin. A map rendered before the hub existed calls the API at the root; the hub finds its map from the page address in the `Referer` header. Options:

- `--profile pi|pi-personal`: whose Pi answers this map's chats. It is stored with the map, so one hub serves work and personal maps side by side. A map under the maps root that was never registered uses the profile of the process that started the hub. By default it is the harness that runs the command: `pi-personal` when `PI_CODING_AGENT_DIR` is `~/.pi/pi-personal`, otherwise `pi` (work). Work and personal never mix. The chat process gets the chosen profile's agent folder, and every inherited `PI_*` variable (Claude login folder, sessions folder, model) is removed first, so a work chat cannot use the personal Claude login or save into the wrong sessions folder.
- `--model` (default `pi-claude-cli/claude-opus-5-5`) and `--thinking` (default `medium`): every chat runs on Opus 5.5 through the Claude CLI provider, whatever the profile's default model is. `pi-personal` defaults to a local model, and that is not used here. The profile still decides the Claude login.
- `--port` (default `CODE_MAP_PORT`, or 7770), `--no-open`, and `--idle-minutes` (default 120). An Ask Pi chat's Pi process stops after that long with no page watching it. The hub itself keeps running.

The page reads files at the map's commit through the server (`/api/files`, `/api/file`, and `/api/definition`, which runs `git grep` for definitions), so ⌘K and go to definition reach files that are not on the map.

## Spec

```json
{
  "title": "How puzzle generation works",
  "question": "How does Chessan turn analyzed games into puzzles?",
  "mode": "source",
  "repo": "/absolute/path/to/checkout-or-worktree",
  "ref": "optional commit for source mode; omit to read the working tree",
  "base": "diff mode only: merge base or target SHA",
  "head": "diff mode only: MR head SHA",
  "summary": "Two to four plain sentences: what triggers the flow, what it does, where it ends.",
  "layers": ["UI", "API", "Worker", "Domain", "Schema"],
  "nodes": [
    {
      "id": "rebuild",
      "label": "_rebuild_game_puzzles",
      "layer": "Domain",
      "file": "backend/app/api/puzzles.py",
      "lines": [318, 362],
      "summary": "Upserts a game's puzzles in place and deletes stale ones.",
      "detail": "Rebuilds one game's puzzles in place. L321 computes the candidates.\n\nEach candidate is upserted on `(game_id, ply)` (L337), so the puzzle ID and users' solves survive.\n\n- L356 deletes puzzles that no longer qualify\n- L361 stamps the analysis key the backfill compares next time"
    }
  ],
  "edges": [
    {"from": "backfill", "to": "rebuild", "label": "per stale game"},
    {"from": "test_rebuild", "to": "rebuild", "label": "asserts", "style": "dashed"}
  ],
  "path": ["drain", "job", "backfill", "rebuild"],
  "files": {
    "backend/app/api/puzzles.py": {
      "summary": "Puzzle API routes plus the build logic the worker shares.",
      "notes": [
        {"line": 337, "text": "Upsert on (game_id, ply) keeps the puzzle ID, so solves survive."},
        {"line": 287, "side": "old", "text": "Diff mode: a note on a deleted line uses its old line number."}
      ]
    }
  }
}
```

Rules the checker enforces:

- `repo` is an absolute path to the checkout you read. For an MR, it is the read-only worktree at the head commit.
- `mode: "diff"` needs `base` and `head`, and both must resolve to commits. Node ranges and normal notes use head line numbers. Notes with `"side": "old"` use base line numbers.
- Every node has an `id`, `label`, `file`, `lines: [start, end]`, and `summary`. Its `layer` must appear in `layers` when you give `layers`.
- Every node on `path` has a `detail`. Each `L123` in a detail must exist in that node's file (head side in diff mode).
- Every node has at least one note inside its line range. Every file in `files` has a one-line `summary`.
- Edges and `path` only name existing nodes. Node ids are unique.
- Line numbers must exist in the file at the commit being shown.

## Writing a good map

- **Nodes:** use 5–12 nodes. A node is a function, class, route, task, schema, component, or config value that matters to the answer. Leave out incidental helpers. Name the node by its code name, or by its route for an endpoint.
- **Layers:** pick the layers this code actually has, in the order data moves through them. Common sets are `UI, API, Service, Worker, Data`, `Client, Server, Schema`, or `Entry, Domain, Storage, External`. Put tests in a `Tests` layer when they show the intended behavior. For an MR, include every test that locks the change.
- **Edges:** draw one arrow for each real call, enqueue, read, write, render, or import that the answer needs. Label it with what crosses it, such as `user_id`, `JSON`, `upsert`, `enqueue`, or `props`. Use `"style": "dashed"` for tests, async hops, and indirect links such as registries.
- **Path:** list the critical path in execution order. That is the smallest chain from the trigger to the final effect.
- **Detail:** this is where the real explanation lives, so do not compress it to one line. For each node on the path, write 2–4 short paragraphs (roughly 60–150 words), plus bullets when a list is clearer. Cover what the node does in this flow, what it receives and from where, what it hands to the next step, and the guard, fallback, or design choice a reader would miss. In diff mode, say what changed, why, and what could break. Link every line you talk about with `L123`, so the reader can click from the sentence to the code. Use plain sentences. Do not repeat the `summary` or paraphrase the code line by line. Nodes off the path may have a shorter detail or none.
- **Notes:** write one plain sentence for what the line does in this flow. Do not restate the code. Add a note to every line a reviewer must understand: guards, branches, writes, outbound calls, defaults, and changed lines in a diff. Usually 2–6 notes per node are enough.
- **Line numbers:** take every line number from a fresh `grep -n`, `git grep -n`, or read at the exact commit. Never take them from memory or from graph output. Then run `check --show-notes` and fix any note that does not describe its line. The preview also prints each `L123` link in a detail beside its source line, so check those too.

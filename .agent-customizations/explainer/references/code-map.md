# Code map: spec format and renderer

The `explainer` and `code-story` skills both draw an interactive code map: a layered graph of the code on the left, and a read-only code editor on the right. You describe the map in a JSON spec. `scripts/code_map.py` checks every file and line number against the checkout, pulls in the source or the diff, and writes one self-contained HTML page. The page needs no network access.

The renderer lives in the `explainer` skill. From `code-story`, call it through the sibling skill directory: `<code-story skill dir>/../explainer/scripts/code_map.py`.

## Commands

```bash
M=<explainer skill dir>/scripts/code_map.py
python3 "$M" scan <repo> --under <subdir>          # file-level import graph (JSON) when no graphify graph exists
python3 "$M" check <spec.json> --show-notes        # validate and show every note beside its real source line
python3 "$M" render <spec.json> --out <dir>/index.html --open
python3 "$M" themes                                # list theme slugs
```

Keep each map in its own folder under `/tmp/code-maps/<repository>-<slug>/`, next to its `spec.json`. Never write a spec or a page into the repository being explained.

`check` exits with status 1 and lists every problem. Validation proves that a line exists, but not that the note describes it. Always read the `--show-notes` output and fix any note that sits on the wrong line before you render.

## What the page shows

- **Header:** the title, `source` or `diff` mode, the repository and commit, and a theme picker. The picker lists every Macmarchy palette from `~/Documents/code-stuff/python/macmarchy/themes/*.yaml` (override with `--themes-dir` or `CODE_MAP_THEMES_DIR`). It starts on the theme in `~/.config/theme-switcher/current`, so the page matches the desktop. `--theme <slug>` sets a different default. Without Macmarchy, a small built-in set is used. The last choice is remembered in the browser.
- **Graph:** each layer is a column, and the flow runs from top to bottom. Each box is one node, and it shows its label, `file:start-end`, and its added and removed line counts in diff mode. The critical path uses the accent color, and its steps are numbered. Hover a box to highlight its links. Drag to pan, scroll or pinch to zoom, and press `f` to fit.
- **Explanation panel:** sits under the graph and shows the selected node's `detail`: a kicker like "Step 4 of 8 · Domain", the label, a clickable `file:start-end`, a few paragraphs of context, and "from / to" links to neighboring nodes. Prev and Next buttons walk the path. Drag the divider above it to resize it, or press `e` (or the **Explain** button) to hide it. In the detail text, `` `code` `` renders as inline code, a line starting with `- ` becomes a bullet, and `L123` becomes a link that jumps the editor to line 123 of the node's file. In diff mode, a link to an unchanged line switches the editor to the full file.
- **Layout:** **Swap** (or `s`) puts the code editor on the left and the graph on the right. Both panes resize with the vertical divider. The page remembers the side, the panel height, and whether the panel is shown.
- **Critical path bar:** the numbered steps in order. Use `←`/`→` (or `j`/`k`) to walk them.
- **Editor:** tabs for opened files, the file's one-line summary, and the selected node's summary. The node's line range is highlighted and scrolled into view. A dot in the gutter marks each line that has a note, and the note appears dimmed at the end of that line. Clicking a line shows its note in the bar at the bottom. `[` and `]` jump between notes. In diff mode, changed files open as a diff with old and new line numbers, and a Diff/File switch shows the whole file at head. Unchanged files open as source.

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

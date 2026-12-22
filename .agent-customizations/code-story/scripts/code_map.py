#!/usr/bin/env python3
"""Build an interactive, themed code map for the code-story skill.

The agent writes a small JSON spec that names the parts of the code that
matter (nodes), the arrows between them (edges), the critical path, and a
one-line note for each important source line. This script checks every file
and line number against the real checkout, pulls in the source or the diff,
and writes one self-contained HTML page: a layered graph on the left and a
read-only code editor on the right, styled by a theme picker that reuses the
Macmarchy palettes when they are installed.

Commands:
  check  SPEC                 validate a spec and print every problem
  render SPEC --out FILE      validate, then write the HTML page
  scan   REPO [--under DIR]   print a file-level import graph as JSON
  themes                      list the available theme slugs
  serve  [HTML|DIR]          list a map on this machine's code map hub (port 7770) with Ask Pi chat windows
  hub    install|uninstall|status  keep the hub running from login with a launchd agent
  mrs    --project P [filters] list matching MRs, following every page of results
  stack  --project P --mr N    find the stacked MRs around one MR (or --mrs 1,2,3 in a given order)
  render-stack MANIFEST --out-dir DIR  render one map per MR, linked as a stack

Only the standard library is used, so the script runs with any Python 3.10+.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
TEMPLATE = SCRIPT_DIR / "code_map_template.html"
PAYLOAD_MARKER = "__CODE_MAP_PAYLOAD__"
DEFAULT_THEMES_DIR = Path(
    os.environ.get(
        "CODE_MAP_THEMES_DIR",
        Path.home() / "Documents" / "code-stuff" / "python" / "macmarchy" / "themes",
    )
)
CURRENT_THEME_FILE = Path.home() / ".config" / "theme-switcher" / "current"
FONT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,79}$")
THEME_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
# The zoom a map opens at, in percent of normal size. Daiego reads at 170% in Firefox.
DEFAULT_ZOOM = 170
FIREFOX_DIR = Path.home() / "Library" / "Application Support" / "Firefox"
_UNSET: Any = object()

THEME_KEYS = (
    "background", "foreground", "bg1", "bg2", "comment", "fg_dim", "selection_bg",
    "red", "green", "yellow", "blue", "purple", "cyan", "orange", "accent",
)

BUILTIN_THEMES: list[dict[str, Any]] = [
    {"slug": "catppuccin", "name": "Catppuccin Mocha", "colors": {
        "background": "#1e1e2e", "foreground": "#cdd6f4", "bg1": "#313244", "bg2": "#45475a",
        "comment": "#6c7086", "fg_dim": "#bac2de", "selection_bg": "#585b70", "red": "#f38ba8",
        "green": "#a6e3a1", "yellow": "#f9e2af", "blue": "#89b4fa", "purple": "#cba6f7",
        "cyan": "#94e2d5", "orange": "#fab387", "accent": "#cba6f7"}},
    {"slug": "tokyonight-storm", "name": "Tokyo Night Storm", "colors": {
        "background": "#24283b", "foreground": "#c0caf5", "bg1": "#292e42", "bg2": "#3b4261",
        "comment": "#565f89", "fg_dim": "#a9b1d6", "selection_bg": "#364a82", "red": "#f7768e",
        "green": "#9ece6a", "yellow": "#e0af68", "blue": "#7aa2f7", "purple": "#bb9af7",
        "cyan": "#7dcfff", "orange": "#ff9e64", "accent": "#7aa2f7"}},
    {"slug": "gruvbox", "name": "Gruvbox Dark", "colors": {
        "background": "#282828", "foreground": "#ebdbb2", "bg1": "#3c3836", "bg2": "#504945",
        "comment": "#928374", "fg_dim": "#d5c4a1", "selection_bg": "#504945", "red": "#fb4934",
        "green": "#b8bb26", "yellow": "#fabd2f", "blue": "#83a598", "purple": "#d3869b",
        "cyan": "#8ec07c", "orange": "#fe8019", "accent": "#fe8019"}},
    {"slug": "nord", "name": "Nord", "colors": {
        "background": "#2e3440", "foreground": "#d8dee9", "bg1": "#3b4252", "bg2": "#434c5e",
        "comment": "#616e88", "fg_dim": "#e5e9f0", "selection_bg": "#434c5e", "red": "#bf616a",
        "green": "#a3be8c", "yellow": "#ebcb8b", "blue": "#81a1c1", "purple": "#b48ead",
        "cyan": "#88c0d0", "orange": "#d08770", "accent": "#88c0d0"}},
    {"slug": "rose-pine-moon", "name": "Rose Pine Moon", "colors": {
        "background": "#232136", "foreground": "#e0def4", "bg1": "#2a273f", "bg2": "#393552",
        "comment": "#6e6a86", "fg_dim": "#908caa", "selection_bg": "#44415a", "red": "#eb6f92",
        "green": "#3e8fb0", "yellow": "#f6c177", "blue": "#9ccfd8", "purple": "#c4a7e7",
        "cyan": "#9ccfd8", "orange": "#ea9a97", "accent": "#c4a7e7"}},
    {"slug": "solarized-light", "name": "Solarized Light", "colors": {
        "background": "#fdf6e3", "foreground": "#586e75", "bg1": "#eee8d5", "bg2": "#e4ddc8",
        "comment": "#93a1a1", "fg_dim": "#657b83", "selection_bg": "#eee8d5", "red": "#dc322f",
        "green": "#859900", "yellow": "#b58900", "blue": "#268bd2", "purple": "#6c71c4",
        "cyan": "#2aa198", "orange": "#cb4b16", "accent": "#268bd2"}},
]

LANGUAGES = {
    ".py": "python", ".pyi": "python", ".ts": "ts", ".tsx": "ts", ".js": "ts", ".jsx": "ts",
    ".mjs": "ts", ".cjs": "ts", ".go": "go", ".rs": "rust", ".sql": "sql", ".rb": "ruby",
    ".java": "java", ".kt": "java", ".swift": "swift", ".ex": "elixir", ".exs": "elixir",
    ".clj": "clojure", ".lua": "lua", ".sh": "shell", ".zsh": "shell", ".c": "c", ".h": "c",
    ".cc": "c", ".cpp": "c", ".hpp": "c", ".json": "json", ".yaml": "yaml", ".yml": "yaml",
    ".toml": "yaml", ".md": "markdown", ".html": "html", ".css": "css", ".prisma": "ts",
    ".graphql": "ts", ".proto": "c", ".vue": "ts", ".svelte": "ts",
}

SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next",
    "target", ".mypy_cache", ".pytest_cache", "coverage", "graphify-out", ".turbo",
}


class SpecError(ValueError):
    """Raised when a spec does not match the checkout it describes."""

    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


# --------------------------------------------------------------------- git


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )


def read_file(repo: Path, path: str, ref: str | None) -> list[str] | None:
    """Return the file's lines at ``ref`` (or the working tree), or None if absent."""
    if ref:
        proc = _git(repo, "show", f"{ref}:{path}")
        if proc.returncode != 0:
            return None
        text = proc.stdout
    else:
        target = repo / path
        if not target.is_file():
            return None
        text = target.read_text(errors="replace")
    return text.splitlines()


_LINE_REF = re.compile(r"\bL(\d+)\b")


def detail_refs(text: str) -> list[int]:
    """Line numbers a node's detail text links to with ``L123``."""
    return [int(m) for m in _LINE_REF.findall(text or "")]


_HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$")


def diff_rows(repo: Path, base: str, head: str, path: str, context: int = 6) -> list[dict]:
    """Parse ``git diff base head -- path`` into display rows.

    Each row has ``kind`` (hunk, ctx, add, del), the ``old`` and ``new`` line
    numbers (None on the side where the line does not exist), and ``text``.
    """
    proc = _git(repo, "diff", f"-U{context}", "--no-color", base, head, "--", path)
    if proc.returncode != 0:
        raise SpecError([f"git diff failed for {path}: {proc.stderr.strip()}"])
    rows: list[dict] = []
    old = new = 0
    in_hunk = False
    for raw in proc.stdout.splitlines():
        match = _HUNK.match(raw)
        if match:
            old, new = int(match.group(1)), int(match.group(2))
            rows.append({"kind": "hunk", "old": None, "new": None, "text": raw})
            in_hunk = True
            continue
        if not in_hunk or raw.startswith("\\"):
            continue
        tag, text = raw[:1], raw[1:]
        if tag == "+":
            rows.append({"kind": "add", "old": None, "new": new, "text": text})
            new += 1
        elif tag == "-":
            rows.append({"kind": "del", "old": old, "new": None, "text": text})
            old += 1
        else:
            rows.append({"kind": "ctx", "old": old, "new": new, "text": text})
            old += 1
            new += 1
    return rows


# -------------------------------------------------------------- validation


def _range(value: Any) -> tuple[int, int] | None:
    if (
        isinstance(value, list)
        and len(value) == 2
        and all(isinstance(v, int) for v in value)
        and 1 <= value[0] <= value[1]
    ):
        return value[0], value[1]
    return None


def _file_lines(spec: dict, path: str, side: str = "new") -> list[str] | None:
    repo = Path(spec["repo"])
    if spec.get("mode") == "diff":
        ref = spec.get("base") if side == "old" else spec.get("head")
        lines = read_file(repo, path, ref)
        if lines is None and side == "new":
            # A deleted file only exists at base; point at that content.
            lines = read_file(repo, path, spec.get("base"))
        return lines
    return read_file(repo, path, spec.get("ref"))


def validate(spec: dict) -> list[str]:
    """Return a list of human-readable problems; an empty list means valid."""
    errors: list[str] = []
    for key in ("title", "repo", "summary", "nodes"):
        if not spec.get(key):
            errors.append(f"spec is missing '{key}'")
    if errors:
        return errors
    repo = Path(spec["repo"])
    if not repo.is_dir():
        return [f"repo {repo} is not a directory"]
    mode = spec.get("mode", "source")
    if mode not in ("source", "diff"):
        errors.append(f"mode must be 'source' or 'diff', not {mode!r}")
    if mode == "diff":
        for key in ("base", "head"):
            if not spec.get(key):
                errors.append(f"diff mode needs '{key}' (a commit SHA or ref)")
            elif _git(repo, "rev-parse", "--verify", f"{spec[key]}^{{commit}}").returncode:
                errors.append(f"{key} {spec[key]!r} is not a commit in {repo}")
        if errors:
            return errors

    layers = spec.get("layers") or []
    cache: dict[tuple[str, str], list[str] | None] = {}

    def lines_for(path: str, side: str = "new") -> list[str] | None:
        if (path, side) not in cache:
            cache[(path, side)] = _file_lines(spec, path, side)
        return cache[(path, side)]

    ids: set[str] = set()
    for i, node in enumerate(spec["nodes"]):
        nid = node.get("id")
        where = f"node {nid or i}"
        if not nid:
            errors.append(f"node #{i} has no id")
            continue
        if nid in ids:
            errors.append(f"duplicate node id {nid!r}")
        ids.add(nid)
        for key in ("label", "file", "summary"):
            if not node.get(key):
                errors.append(f"{where} is missing '{key}'")
        if layers and node.get("layer") not in layers:
            errors.append(f"{where} uses layer {node.get('layer')!r}, which is not in layers {layers}")
        span = _range(node.get("lines"))
        if span is None:
            errors.append(f"{where} needs 'lines': [start, end] with 1 <= start <= end")
        path = node.get("file")
        if not path:
            continue
        content = lines_for(path)
        if content is None:
            errors.append(f"{where}: file {path} does not exist in {repo}")
            continue
        if span and span[1] > len(content):
            errors.append(
                f"{where}: lines {span[0]}-{span[1]} run past the end of {path} ({len(content)} lines)"
            )
        for ref in detail_refs(node.get("detail", "")):
            if not 1 <= ref <= len(content):
                errors.append(
                    f"{where}: detail links to L{ref}, but {path} has {len(content)} lines"
                )
        notes = (spec.get("files") or {}).get(path, {}).get("notes") or []
        if span and not any(
            isinstance(n.get("line"), int) and span[0] <= n["line"] <= span[1]
            and n.get("side", "new") == "new"
            for n in notes
        ):
            errors.append(f"{where} has no one-line note inside lines {span[0]}-{span[1]} of {path}")

    for i, edge in enumerate(spec.get("edges") or []):
        for end in ("from", "to"):
            if edge.get(end) not in ids:
                errors.append(f"edge #{i} {end} unknown node {edge.get(end)!r}")
    by_id = {n.get("id"): n for n in spec["nodes"]}
    for nid in spec.get("path") or []:
        if nid not in ids:
            errors.append(f"path names unknown node {nid!r}")
        elif not (by_id[nid].get("detail") or "").strip():
            errors.append(
                f"node {nid} is on the path but has no 'detail' (a few sentences of context)"
            )

    for path, info in (spec.get("files") or {}).items():
        if not info.get("summary"):
            errors.append(f"files[{path}] is missing its one-line 'summary'")
        for note in info.get("notes") or []:
            side = note.get("side", "new")
            line = note.get("line")
            if not note.get("text"):
                errors.append(f"{path}: note on line {line} has no text")
            if not isinstance(line, int) or line < 1:
                errors.append(f"{path}: note line {line!r} is not a positive integer")
                continue
            content = lines_for(path, side)
            if content is None:
                errors.append(f"{path}: file does not exist ({side} side) for note on line {line}")
            elif line > len(content):
                errors.append(
                    f"{path}: note on line {line} is past the end of the file ({len(content)} lines)"
                )
    return errors


def note_preview(spec: dict) -> str:
    """Print each node's first line and each note beside the real source line.

    Validation proves a line number exists; this preview lets a reader see
    whether the note actually describes that line.
    """
    out: list[str] = []
    for node in spec.get("nodes") or []:
        lines = _file_lines(spec, node["file"]) or []
        start, end = node["lines"]
        first = lines[start - 1].strip() if start <= len(lines) else "<missing>"
        out.append(f"node {node['id']}  {node['file']}:{start}-{end}  | {first[:70]}")
        for ref in detail_refs(node.get("detail", "")):
            src = lines[ref - 1].strip() if 1 <= ref <= len(lines) else "<missing>"
            out.append(f"detail {node['id']} L{ref}  | {src[:70]}")
    for path, info in (spec.get("files") or {}).items():
        for note in info.get("notes") or []:
            side = note.get("side", "new")
            lines = _file_lines(spec, path, side) or []
            line = note.get("line", 0)
            src = lines[line - 1].strip() if 1 <= line <= len(lines) else "<missing>"
            tag = " (old)" if side == "old" else ""
            out.append(f"{path}:{line}{tag}  | {src[:70]:<70} | {note.get('text', '')}")
    return "\n".join(out)


# ------------------------------------------------------------------ themes


def _parse_theme_yaml(text: str) -> dict[str, str]:
    """Read the flat ``key: "value"  # comment`` format Macmarchy themes use."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            continue
        key, _, rest = line.partition(":")
        rest = rest.strip()
        if rest.startswith('"'):
            value = rest[1:].split('"', 1)[0]
        elif rest.startswith("'"):
            value = rest[1:].split("'", 1)[0]
        else:
            value = rest.split("#", 1)[0].strip()
        values[key.strip()] = value
    return values


def _complete(colors: dict[str, str]) -> dict[str, str]:
    """Fill keys a theme leaves out with the closest color it does define."""
    fallbacks = {
        "bg1": "background", "bg2": "bg1", "fg_dim": "foreground", "comment": "fg_dim",
        "selection_bg": "bg2", "accent": "blue", "blue": "accent", "purple": "accent",
        "cyan": "blue", "green": "accent", "red": "accent", "yellow": "orange",
        "orange": "yellow",
    }
    out = dict(colors)
    for _ in range(4):
        for key, source in fallbacks.items():
            if key not in out and source in out:
                out[key] = out[source]
    for key in THEME_KEYS:
        out.setdefault(key, out.get("foreground", "#cccccc"))
    return {k: out[k] for k in THEME_KEYS}


def load_themes(themes_dir: Path | None = _UNSET) -> list[dict[str, Any]]:
    """Load Macmarchy palettes, falling back to a small built-in set."""
    if themes_dir is _UNSET:
        themes_dir = DEFAULT_THEMES_DIR
    themes: list[dict[str, Any]] = []
    if themes_dir is not None and Path(themes_dir).is_dir():
        for path in sorted(Path(themes_dir).glob("*.yaml")):
            raw = _parse_theme_yaml(path.read_text(errors="replace"))
            if not raw.get("background") or not raw.get("foreground"):
                continue
            colors = {k: raw[k] for k in THEME_KEYS if raw.get(k, "").startswith("#")}
            name = raw.get("display_name") or path.stem
            themes.append({"slug": raw.get("slug") or path.stem, "name": name, "colors": _complete(colors)})
    if not themes:
        themes = [dict(t, colors=_complete(t["colors"])) for t in BUILTIN_THEMES]
    return themes


def pick_default_theme(themes: list[dict], requested: str | None, saved: str | None = None) -> str:
    slugs = [t["slug"] for t in themes]
    candidates = [requested, saved]
    if CURRENT_THEME_FILE.is_file():
        candidates.append(CURRENT_THEME_FILE.read_text().strip())
    candidates += ["catppuccin", slugs[0]]
    return next(c for c in candidates if c in slugs)


# ------------------------------------------------------------ preferences


def prefs_path() -> Path:
    """Where the map's own choices live, shared by every rendered map and every serve run."""
    return Path(os.environ.get("CODE_MAP_PREFS") or Path.home() / ".config" / "code-map" / "prefs.json")


def clean_prefs(raw: Any) -> dict[str, Any]:
    """Keep only known keys with safe values; a font name ends up inside CSS, so it is strict."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    theme = raw.get("theme")
    if isinstance(theme, str) and THEME_SLUG.match(theme):
        out["theme"] = theme
    for key in ("uiFont", "codeFont"):
        value = raw.get(key)
        if isinstance(value, str) and (value == "" or FONT_NAME.match(value)):
            out[key] = value
    size = raw.get("codeSize")
    if isinstance(size, (int, float)) and not isinstance(size, bool) and 10 <= size <= 20:
        out["codeSize"] = round(float(size) * 2) / 2
        if out["codeSize"].is_integer():
            out["codeSize"] = int(out["codeSize"])
    zoom = raw.get("zoom")
    if isinstance(zoom, (int, float)) and not isinstance(zoom, bool) and 50 <= zoom <= 300:
        out["zoom"] = int(round(zoom))
    for key in ("vim", "swapped"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    if isinstance(raw.get("at"), int) and not isinstance(raw.get("at"), bool):
        out["at"] = raw["at"]
    return out


def load_prefs(path: Path | None = None) -> dict[str, Any]:
    path = path or prefs_path()
    try:
        return clean_prefs(json.loads(path.read_text()))
    except (OSError, ValueError):
        return {}


_PREFS_LOCK = threading.Lock()


def save_prefs(update: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Merge an update into the saved prefs, stamp it, and write it atomically.

    The lock makes read-merge-write one step, so two quick saves cannot drop each other's keys,
    and each write goes through its own temporary file.
    """
    path = path or prefs_path()
    with _PREFS_LOCK:
        merged = {**load_prefs(path), **clean_prefs(update)}
        merged["at"] = int(datetime.now(timezone.utc).timestamp() * 1000)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".prefs-", suffix=".json", dir=path.parent)
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(merged, indent=1))
        os.replace(tmp, path)
    return merged


# System fonts that make good interface fonts on macOS. Installed fonts are always offered too.
SYSTEM_UI_FONTS = (
    "Helvetica Neue", "Avenir Next", "Avenir", "Gill Sans", "Optima", "Futura", "Charter", "Georgia",
    "Iowan Old Style", "Palatino", "Baskerville", "Verdana", "Arial", "Inter", "Geist", "IBM Plex Sans",
)


def _firefox_profile(base: Path) -> Path | None:
    ini = base / "profiles.ini"
    if not ini.is_file():
        return None
    install_default = profile_default = None
    section = ""
    for line in ini.read_text(errors="replace").splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
            current_path = None
            continue
        key, _, value = line.partition("=")
        if section.startswith("[Install") and key == "Default":
            install_default = value
        if section.startswith("[Profile"):
            if key == "Path":
                current_path = value
            if key == "Default" and value == "1" and current_path:
                profile_default = current_path
    chosen = install_default or profile_default
    return base / chosen if chosen else None


def firefox_zoom(host: str, base: Path | None = None) -> float:
    """Firefox's saved page zoom for a host (its site zoom, else the default zoom), or 1.0.

    Firefox keeps zoom levels in content-prefs.sqlite and holds the file open, so this reads
    a private copy of the database and its write-ahead log. Firefox's own files are not touched.
    """
    import shutil
    import sqlite3

    profile = _firefox_profile(base or FIREFOX_DIR)
    db = profile / "content-prefs.sqlite" if profile else None
    if not db or not db.is_file():
        return 1.0
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "content-prefs.sqlite"
        try:
            shutil.copy2(db, copy)
            for suffix in ("-wal", "-shm"):
                extra = db.with_name(db.name + suffix)
                if extra.is_file():
                    shutil.copy2(extra, Path(tmp) / (copy.name + suffix))
            conn = sqlite3.connect(copy)
            rows = conn.execute(
                "SELECT g.name, p.value FROM prefs p JOIN settings s ON s.id = p.settingID "
                "LEFT JOIN groups g ON g.id = p.groupID WHERE s.name = 'browser.content.full-zoom' "
                "AND (g.name IS NULL OR g.name = ?)",
                (host,),
            ).fetchall()
            conn.close()
        except (OSError, sqlite3.Error):
            return 1.0
    values = {name: value for name, value in rows}
    value = values.get(host, values.get(None, 1.0))
    try:
        zoom = float(value)
    except (TypeError, ValueError):
        return 1.0
    return zoom if 0.3 <= zoom <= 5 else 1.0


def _fc_list(pattern: str) -> str:
    fields = ["family"] if pattern != ":" else ["file", "family"]
    fmt = "%{family}\n" if pattern != ":" else "%{file}: %{family}\n"
    return subprocess.run(
        ["fc-list", "--format", fmt, pattern, *fields], capture_output=True, text=True, check=True, timeout=5
    ).stdout


def _is_symbol_font(name: str) -> bool:
    return any(word in name.casefold() for word in ("emoji", "symbol", "dingbat", "webding", "wingding"))


def detect_fonts(runner: Any = _fc_list) -> dict[str, list[str]]:
    """Installed font families, split into monospaced ones (for code) and the rest (for the interface)."""

    def families(pattern: str) -> list[str]:
        try:
            listing = runner(pattern)
        except (OSError, subprocess.SubprocessError):
            return []
        names = {line.split(",")[0].strip() for line in listing.splitlines()}
        return sorted(
            (n for n in names if n and not n.startswith(".") and FONT_NAME.match(n) and not _is_symbol_font(n)),
            key=str.casefold,
        )

    code = families(":spacing=100")
    # Proportional fonts rarely declare a spacing, so read every family with its file, and keep
    # fonts the user installed plus the known system interface fonts.
    try:
        listing = runner(":")
    except (OSError, subprocess.SubprocessError):
        listing = ""
    installed_dirs = (str(Path.home() / "Library" / "Fonts"), "/Library/Fonts", str(Path.home() / ".local/share/fonts"))
    ui_names: set[str] = set()
    for line in listing.splitlines():
        file, _, fams = line.partition(": ")
        name = fams.split(",")[0].strip()
        if not name or name.startswith(".") or not FONT_NAME.match(name) or name in code:
            continue
        if "nerd font" in name.casefold():
            continue
        if file.startswith(installed_dirs) or name in SYSTEM_UI_FONTS:
            ui_names.add(name)
    return {"ui": sorted(ui_names, key=str.casefold), "code": code}


# ----------------------------------------------------------------- payload


def language_for(path: str) -> str:
    return LANGUAGES.get(Path(path).suffix.lower(), "text")


_PY_DEF = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+([A-Za-z_]\w*)")
_PY_CONST = re.compile(r"^([A-Z][A-Z0-9_]*)\s*(?::[^=]*)?=(?!=)")
_TS_PATTERNS = [
    (re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\*?\s+([A-Za-z_$][\w$]*)"), "function"),
    (re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)"), "class"),
    (re.compile(r"^\s*(?:export\s+)?(?:declare\s+)?interface\s+([A-Za-z_$][\w$]*)"), "interface"),
    (re.compile(r"^\s*(?:export\s+)?(?:declare\s+)?type\s+([A-Za-z_$][\w$]*)\s*(?:<[^=]*>)?\s*="), "type"),
    (re.compile(r"^\s*(?:export\s+)?(?:const\s+)?enum\s+([A-Za-z_$][\w$]*)"), "enum"),
    (re.compile(r"^(?:export\s+)?(?:const|let)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=>"), "function"),
    (re.compile(r"^(?:export\s+)?(?:const|let)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:React\.)?(?:memo|forwardRef|function)\b"), "function"),
    (re.compile(r"^export\s+const\s+([A-Za-z_$][\w$]*)"), "const"),
]
_GO_PATTERNS = [
    (re.compile(r"^func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)"), "func"),
    (re.compile(r"^type\s+([A-Za-z_]\w*)"), "type"),
]
_RUST_PATTERN = re.compile(r"^\s*(?:pub(?:\([\w:]+\))?\s+)?(?:async\s+)?(fn|struct|enum|trait|type|mod|const)\s+([A-Za-z_]\w*)")


def extract_symbols(lines: list[str], lang: str) -> list[dict]:
    """The definitions a reader may want to jump to: classes, functions, methods, types and top-level constants.

    Line-based patterns, not a parser, so they stay fast on every changed file. Python methods name their class.
    Nested functions are left out.
    """
    found: list[dict] = []
    if lang == "python":
        classes: list[tuple[int, str]] = []  # (indent, name) of the enclosing classes
        in_def_at: int | None = None
        for number, line in enumerate(lines, 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            indent = len(line) - len(line.lstrip())
            while classes and indent <= classes[-1][0]:
                classes.pop()
            if in_def_at is not None and indent <= in_def_at:
                in_def_at = None
            match = _PY_DEF.match(line)
            if match:
                keyword, name = match.group(2), match.group(3)
                if in_def_at is not None:
                    continue
                container = classes[-1][1] if classes and indent > classes[-1][0] else None
                if keyword == "class":
                    found.append({"name": name, "kind": "class", "line": number, "container": container})
                    classes.append((indent, name))
                else:
                    found.append({"name": name, "kind": "method" if container else "def", "line": number,
                                  "container": container})
                    in_def_at = indent
                continue
            if indent == 0:
                const = _PY_CONST.match(line)
                if const:
                    found.append({"name": const.group(1), "kind": "const", "line": number, "container": None})
        return found
    patterns = _TS_PATTERNS if lang == "ts" else _GO_PATTERNS if lang == "go" else None
    for number, line in enumerate(lines, 1):
        if patterns is not None:
            for pattern, kind in patterns:
                match = pattern.match(line)
                if match:
                    found.append({"name": match.group(1), "kind": kind, "line": number, "container": None})
                    break
        elif lang == "rust":
            match = _RUST_PATTERN.match(line)
            if match:
                found.append({"name": match.group(2), "kind": match.group(1), "line": number, "container": None})
    return found


_SYMBOL_LANGS = {"python", "ts", "go", "rust"}
_MAX_SYMBOL_FILES = 400


def change_symbols(spec: dict, map_paths: list[str]) -> list[dict]:
    """Definitions in the code this map is about: the map's files, and in diff mode every file the change touches."""
    repo = Path(spec["repo"])
    paths = list(map_paths)
    if spec.get("mode") == "diff":
        changed = _git(repo, "diff", "--name-only", "--diff-filter=d", spec["base"], spec["head"])
        if changed.returncode == 0:
            paths += [p for p in changed.stdout.split() if p not in paths]
    symbols: list[dict] = []
    for path in paths[:_MAX_SYMBOL_FILES]:
        lang = language_for(path)
        if lang not in _SYMBOL_LANGS:
            continue
        lines = _file_lines(spec, path)
        if lines is None:
            lines = read_file(repo, path, spec.get("head") or spec.get("ref"))
        for symbol in extract_symbols(lines or [], lang):
            symbol["path"] = path
            if symbol["container"] is None:
                del symbol["container"]
            symbols.append(symbol)
    return symbols


def build_payload(spec: dict) -> dict:
    """Turn a valid spec into the data the HTML page renders."""
    repo = Path(spec["repo"])
    mode = spec.get("mode", "source")
    paths: list[str] = []
    for node in spec["nodes"]:
        if node["file"] not in paths:
            paths.append(node["file"])
    for path in spec.get("files") or {}:
        if path not in paths:
            paths.append(path)

    files: dict[str, dict] = {}
    for path in paths:
        info = (spec.get("files") or {}).get(path, {})
        entry: dict[str, Any] = {
            "lang": language_for(path),
            "summary": info.get("summary", ""),
            "lines": _file_lines(spec, path) or [],
            "notes": {},
            "oldNotes": {},
            "view": "source",
            "rows": [],
            "added": 0,
            "removed": 0,
        }
        for note in info.get("notes") or []:
            bucket = "oldNotes" if note.get("side") == "old" else "notes"
            entry[bucket][str(note["line"])] = note["text"]
        if mode == "diff":
            rows = diff_rows(repo, spec["base"], spec["head"], path)
            if rows:
                entry["view"] = "diff"
                entry["rows"] = rows
                entry["added"] = sum(r["kind"] == "add" for r in rows)
                entry["removed"] = sum(r["kind"] == "del" for r in rows)
        files[path] = entry

    nodes = []
    for node in spec["nodes"]:
        start, end = node["lines"]
        item = {k: node.get(k) for k in ("id", "label", "layer", "file", "summary", "detail", "kind")}
        item["lines"] = [start, end]
        rows = files[node["file"]]["rows"]
        item["added"] = sum(1 for r in rows if r["kind"] == "add" and start <= r["new"] <= end)
        item["removed"] = sum(
            1 for i, r in enumerate(rows)
            if r["kind"] == "del" and _del_inside(rows, i, start, end)
        )
        nodes.append(item)

    layers = list(spec.get("layers") or [])
    for node in nodes:
        if node.get("layer") and node["layer"] not in layers:
            layers.append(node["layer"])
    if not layers:
        layers = ["Code"]
    for node in nodes:
        node["layer"] = node.get("layer") or layers[0]

    head = spec.get("head") or spec.get("ref")
    if not head and _git(repo, "rev-parse", "HEAD").returncode == 0:
        head = _git(repo, "rev-parse", "HEAD").stdout.strip()
    return {
        "title": spec["title"],
        "question": spec.get("question", ""),
        "summary": spec["summary"],
        "mode": mode,
        "repo": str(repo),
        "repoName": spec.get("repoName") or repo.name,
        "head": head,
        "base": spec.get("base"),
        "layers": layers,
        "nodes": nodes,
        "edges": spec.get("edges") or [],
        "path": spec.get("path") or [],
        "files": files,
        "symbols": change_symbols(spec, paths),
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def _del_inside(rows: list[dict], index: int, start: int, end: int) -> bool:
    """A deleted line belongs to a node when the next new-side line is inside it."""
    for row in rows[index:]:
        if row["new"] is not None:
            return start <= row["new"] <= end + 1
    return False


def render(
    spec: dict,
    out: Path,
    themes_dir: Path | None = _UNSET,
    default_theme: str | None = None,
    prefs_path: Path | None = None,
    fonts: dict[str, list[str]] | None = None,
    browser_zoom: float | None = None,
    extra: dict | None = None,
) -> Path:
    errors = validate(spec)
    if errors:
        raise SpecError(errors)
    return render_payload(
        build_payload(spec), out, themes_dir=themes_dir, default_theme=default_theme, prefs_path=prefs_path,
        fonts=fonts, browser_zoom=browser_zoom, extra=extra,
    )


def render_payload(
    payload: dict,
    out: Path,
    themes_dir: Path | None = _UNSET,
    default_theme: str | None = None,
    prefs_path: Path | None = None,
    fonts: dict[str, list[str]] | None = None,
    browser_zoom: float | None = None,
    extra: dict | None = None,
) -> Path:
    """Write the page for a payload that is already built, such as a pending page of a stack."""
    themes = load_themes(themes_dir)
    payload["themes"] = themes
    prefs = load_prefs(prefs_path)
    payload["prefs"] = prefs
    payload["fonts"] = fonts if fonts is not None else detect_fonts()
    payload.update(extra or {})
    payload["defaultZoom"] = DEFAULT_ZOOM
    # A page opened from disk gets Firefox's zoom for local files; the server sends its own host's value.
    payload["browserZoom"] = browser_zoom if browser_zoom is not None else firefox_zoom("file")
    payload["defaultTheme"] = pick_default_theme(themes, default_theme, prefs.get("theme"))
    html = page_html(payload)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return out


def page_html(payload: dict) -> str:
    """The page for a payload, built from the current template and editor code."""
    data = json.dumps(payload, ensure_ascii=False)
    # Keep the JSON inert inside <script>: no tag can close early.
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return (
        TEMPLATE.read_text()
        .replace("/*__CODE_MAP_EDITOR_CSS__*/", (SCRIPT_DIR / "code_map_editor.css").read_text())
        .replace("/*__CODE_MAP_EDITOR_JS__*/", (SCRIPT_DIR / "code_map_editor.js").read_text())
        .replace(PAYLOAD_MARKER, data)
    )


def extract_payload(html: str) -> dict:
    match = re.search(
        r'<script type="application/json" id="code-map-data">(.*?)</script>', html, re.S
    )
    if not match:
        raise ValueError("no code map payload in HTML")
    return json.loads(match.group(1))


# -------------------------------------------------------------------- scan


def _list_files(repo: Path, under: str | None) -> list[str]:
    proc = _git(repo, "ls-files", "--cached", "--others", "--exclude-standard")
    if proc.returncode == 0:
        files = proc.stdout.splitlines()
    else:
        files = []
        for root, dirs, names in os.walk(repo):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in names:
                files.append(str(Path(root, name).relative_to(repo)))
    files = [f for f in files if not (set(Path(f).parts) & SKIP_DIRS)]
    if under:
        prefix = under.rstrip("/") + "/"
        files = [f for f in files if f.startswith(prefix)]
    return sorted(f for f in files if (repo / f).is_file())


def _python_modules(files: list[str]) -> dict[str, str]:
    modules: dict[str, str] = {}
    for path in files:
        if not path.endswith(".py"):
            continue
        parts = list(Path(path).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        # Register every suffix so src/ layouts and nested apps still resolve.
        for i in range(len(parts)):
            modules.setdefault(".".join(parts[i:]), path)
    return modules


def _python_imports(path: str, text: str) -> list[str]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    package = list(Path(path).parent.parts)
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                anchor = package[: len(package) - (node.level - 1)] if node.level > 1 else package
                base = ".".join([*anchor, base] if base else anchor)
            for alias in node.names:
                names.append(f"{base}.{alias.name}" if base else alias.name)
            if base:
                names.append(base)
    return names


_JS_IMPORT = re.compile(
    r"""(?:import|export)\s[^'"]*?from\s*['"]([^'"]+)['"]|import\s*\(\s*['"]([^'"]+)['"]|"""
    r"""require\(\s*['"]([^'"]+)['"]\s*\)|^\s*import\s+['"]([^'"]+)['"]""",
    re.M,
)
_JS_EXTS = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", "/index.ts", "/index.tsx", "/index.js")


def scan(repo: Path, under: str | None = None) -> dict:
    """Build a file-level import graph without graphify.

    It resolves Python imports to repository modules and relative JS/TS
    imports to files. Dynamic imports, registries, and string dispatch are not
    visible here, so treat the result as a starting map and confirm by reading.
    """
    repo = Path(repo)
    files = _list_files(repo, None)
    scope = set(_list_files(repo, under)) if under else set(files)
    file_set = set(files)
    modules = _python_modules(files)
    edges: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(src: str, dst: str | None) -> None:
        if dst and dst != src and (src, dst) not in seen:
            seen.add((src, dst))
            edges.append({"from": src, "to": dst})

    summary: dict[str, dict] = {}
    for path in sorted(scope):
        lang = language_for(path)
        if lang not in ("python", "ts"):
            continue
        text = (repo / path).read_text(errors="replace")
        summary[path] = {"lang": lang, "lines": text.count("\n") + 1}
        if lang == "python":
            for name in _python_imports(path, text):
                add(path, modules.get(name))
        else:
            for match in _JS_IMPORT.finditer(text):
                spec = next(g for g in match.groups() if g)
                if not spec.startswith("."):
                    continue
                base = os.path.normpath(os.path.join(os.path.dirname(path), spec))
                add(path, next((base + e for e in _JS_EXTS if base + e in file_set), None))
    return {"repo": str(repo), "files": summary, "edges": edges}


# --------------------------------------------------------------------- cli


def _load_spec(path: str) -> dict:
    return json.loads(Path(path).read_text())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate a spec")
    check.add_argument("spec")
    check.add_argument(
        "--show-notes", action="store_true", help="print every note beside its source line"
    )
    rend = sub.add_parser("render", help="validate and write the HTML page")
    rend.add_argument("spec")
    rend.add_argument("--out", required=True)
    rend.add_argument("--theme", help="default theme slug")
    rend.add_argument("--themes-dir", help="directory of Macmarchy theme YAML files")
    rend.add_argument("--open", action="store_true", help="open the page when done (macOS)")
    sc = sub.add_parser("scan", help="print a file-level import graph")
    sc.add_argument("repo")
    sc.add_argument("--under", help="only scan files under this repo-relative folder")
    th = sub.add_parser("themes", help="list theme slugs")
    th.add_argument("--themes-dir")
    sv = sub.add_parser("serve", help="serve a rendered map or stack folder on localhost with Ask Pi chat windows")
    sv.add_argument("html", nargs="?", default=None,
                    help="a rendered code map (index.html), or a folder from render-stack; omit to just start the hub")
    sv.add_argument(
        "--profile", choices=["pi", "pi-personal"], default=None,
        help="whose Pi answers the chats (default: the harness that runs this command)",
    )
    sv.add_argument("--model", default="pi-claude-cli/claude-opus-5-5", help="provider/model for every chat")
    sv.add_argument("--thinking", default="medium", choices=["off", "minimal", "low", "medium", "high", "xhigh", "max"])
    sv.add_argument("--port", type=int, default=0,
                    help="the hub's port on 127.0.0.1 (default: CODE_MAP_PORT, or 7770)")
    sv.add_argument("--no-open", action="store_true", help="do not open the browser")
    sv.add_argument("--idle-minutes", type=int, default=120,
                    help="close an Ask Pi chat after this long with no page watching it")
    sv.add_argument("--foreground", action="store_true",
                    help="run the hub in this process instead of starting it in the background")
    sv.add_argument("--risk", action="store_true",
                    help="for a stack: start the background risk job once every MR page is ready")
    sv.add_argument("--feature", default=None,
                    help="the group the hub's home page lists this map under (default: the stack or repository)")
    sv.add_argument("--link", action="append", default=[],
                    help="a link the home page shows with this map, such as its MR; repeat for more")
    hb = sub.add_parser("hub", help="install, remove, or check the login agent that keeps the code map hub running")
    hb.add_argument("action", choices=["install", "uninstall", "status"])
    hb.add_argument("--port", type=int, default=0, help="the hub's port (default: CODE_MAP_PORT, or 7770)")
    ls = sub.add_parser("mrs", help="list MRs that match, across every page of GitLab results")
    ls.add_argument("--project", required=True, help="GitLab project path, such as group/repo")
    ls.add_argument("--state", default="opened", choices=["opened", "merged", "closed", "locked", "all"])
    ls.add_argument("--search")
    ls.add_argument("--author")
    ls.add_argument("--labels")
    ls.add_argument("--target-branch")
    st = sub.add_parser("stack", help="find the stacked MRs around one MR and print a stack manifest")
    st.add_argument("--project", required=True)
    group = st.add_mutually_exclusive_group(required=True)
    group.add_argument("--mr", type=int, help="any MR in the stack")
    group.add_argument("--mrs", help="comma-separated MR numbers, bottom first, for a stack whose branches no longer chain")
    st.add_argument("--title", help="a name for the stack")
    rs = sub.add_parser("render-stack", help="render one map per MR from a stack manifest")
    rs.add_argument("manifest")
    rs.add_argument("--out-dir", required=True)
    rs.add_argument("--theme")
    rs.add_argument("--themes-dir")
    rs.add_argument("--allow-pending", action="store_true",
                    help="render a 'being written' page for MRs whose spec is not ready, instead of stopping")
    rk = sub.add_parser("risk-stack", help="assess each MR of a stack manifest and write its risk for the open pages")
    rk.add_argument("manifest")
    rk.add_argument("--jobs", type=int, default=4, help="MRs assessed at once")
    rk.add_argument("--force", action="store_true", help="assess MRs that already have a result too")
    rk.add_argument("--repo", help="checkout to read when an MR's spec names none")
    rk.add_argument("--graph", help="graphify graph.json for the blast radius (default: the Butler intake graph)")
    rk.add_argument("--detach", action="store_true", help="run in the background and return at once")
    ds = sub.add_parser("dossier", help="write one file with an MR's diff stat, diff, and numbered changed files")
    ds.add_argument("--repo", required=True)
    ds.add_argument("--base", required=True)
    ds.add_argument("--head", required=True)
    ds.add_argument("--out", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "check":
        spec = _load_spec(args.spec)
        errors = validate(spec)
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        if not errors:
            if args.show_notes:
                print(note_preview(spec))
            print("ok")
        return 1 if errors else 0
    if args.command == "render":
        themes_dir = Path(args.themes_dir) if args.themes_dir else _UNSET
        try:
            out = render(_load_spec(args.spec), Path(args.out), themes_dir, args.theme)
        except SpecError as exc:
            for error in exc.errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(out.resolve())
        if args.open and sys.platform == "darwin":
            subprocess.run(["open", str(out)], check=False)
        return 0
    if args.command == "serve":
        from code_map_serve import serve

        return serve(
            Path(args.html) if args.html else None, args.profile, args.port, not args.no_open, args.idle_minutes,
            args.model, args.thinking, risk=args.risk, foreground=args.foreground,
            feature=args.feature, links=args.link,
        )
    if args.command == "hub":
        from code_map_serve import hub_command, hub_port

        return hub_command(args.action, args.port or hub_port())
    if args.command == "risk-stack":
        import code_map_risk

        if args.detach:
            argv = ["risk-stack", args.manifest, "--jobs", str(args.jobs)]
            argv += ["--force"] if args.force else []
            argv += ["--repo", args.repo] if args.repo else []
            argv += ["--graph", args.graph] if args.graph else []
            log = Path(args.manifest).resolve().parent / "risk-job.log"
            print(f"Risk job started (pid {code_map_risk.detach(argv, log)}); log: {log}")
            return 0
        runner = code_map_risk.ScriptRunner(Path(args.graph)) if args.graph else None
        done = code_map_risk.run_stack(
            Path(args.manifest), runner=runner, jobs=args.jobs, force=args.force,
            repo=Path(args.repo) if args.repo else None,
        )
        print(f"Assessed {len(done)} MR(s): {', '.join(f'!{iid}' for iid in done) or 'none needed'}")
        return 0
    if args.command == "dossier":
        import code_map_stack

        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(code_map_stack.dossier(Path(args.repo), args.base, args.head))
        print(Path(args.out).resolve())
        return 0
    if args.command in ("mrs", "stack", "render-stack"):
        import code_map_stack

        if args.command == "mrs":
            rows = code_map_stack.list_mrs(
                args.project, state=args.state, search=args.search, author=args.author, labels=args.labels,
                target_branch=args.target_branch,
            )
            print(json.dumps(rows, indent=1))
            return 0
        if args.command == "stack":
            found = (
                code_map_stack.find_stack(args.project, args.mr) if args.mr
                else code_map_stack.stack_from_list(args.project, [int(x) for x in args.mrs.split(",") if x.strip()])
            )
            found["title"] = args.title or (found["items"][0]["title"] if found["items"] else "Stack")
            print(json.dumps(found, indent=1))
            return 0
        try:
            options: dict[str, Any] = {"default_theme": args.theme}
            if args.themes_dir:
                options["themes_dir"] = Path(args.themes_dir)
            out = code_map_stack.render_stack(
                Path(args.manifest), Path(args.out_dir), allow_pending=args.allow_pending, **options
            )
        except SpecError as exc:
            for error in exc.errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(out.resolve())
        return 0
    if args.command == "scan":
        print(json.dumps(scan(Path(args.repo), args.under), indent=1))
        return 0
    themes = load_themes(Path(args.themes_dir) if args.themes_dir else _UNSET)
    for theme in themes:
        print(f"{theme['slug']}\t{theme['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

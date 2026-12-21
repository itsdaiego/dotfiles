"""Find stacked merge requests on GitLab and render one code map per MR, linked as a stack.

A stack is a chain of MRs where each one targets the branch of the one before it, such as
main <- api-client <- oauth <- provider. The finder starts at any MR in the chain and walks the
branches both ways. Every list call asks GitLab for 100 rows a page and follows every page, so a
busy branch or a long stack is never cut off at page one.

GitLab is read through `glab api`, read-only. Tests pass their own `get` function instead.
"""

from __future__ import annotations

import html
import json
import subprocess
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlencode

import code_map

Get = Callable[[str, bool], Any]
OPEN_STATES = ("opened", "merged", "locked")


def quote_project(project: str) -> str:
    return quote(project, safe="")


def parse_pages(text: str) -> Any:
    """`glab api --paginate` prints each page's JSON one after another. Join list pages into one list."""
    decoder = json.JSONDecoder()
    values, i = [], 0
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        value, i = decoder.raw_decode(text, i)
        values.append(value)
    if len(values) == 1 and not isinstance(values[0], list):
        return values[0]
    joined: list = []
    for value in values:
        joined.extend(value if isinstance(value, list) else [value])
    return joined


def glab_get(path: str, paginate: bool = False) -> Any:
    args = ["glab", "api", *(["--paginate"] if paginate else []), path]
    proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(f"glab api {path} failed: {proc.stderr.strip()[:300]}")
    return parse_pages(proc.stdout)


def _list(get: Get, project: str, **params: Any) -> list[dict]:
    query = urlencode({**{k: v for k, v in params.items() if v not in (None, "")}, "per_page": 100})
    rows = get(f"projects/{quote_project(project)}/merge_requests?{query}", True)
    return rows if isinstance(rows, list) else []


def list_mrs(
    project: str, get: Get = glab_get, *, state: str = "opened", search: str | None = None,
    author: str | None = None, labels: str | None = None, target_branch: str | None = None,
    source_branch: str | None = None,
) -> list[dict]:
    """Every MR that matches, across all pages, as short rows."""
    rows = _list(get, project, state=state, search=search, author_username=author, labels=labels,
                 target_branch=target_branch, source_branch=source_branch)
    return [_row(m) for m in rows]


def _row(m: dict) -> dict:
    return {
        "iid": m["iid"], "title": m.get("title", ""), "url": m.get("web_url", ""), "state": m.get("state"),
        "draft": bool(m.get("draft") or m.get("work_in_progress")),
        "source_branch": m.get("source_branch"), "target_branch": m.get("target_branch"),
        "author": (m.get("author") or {}).get("username"),
    }


def _detail(get: Get, project: str, iid: int) -> dict:
    m = get(f"projects/{quote_project(project)}/merge_requests/{iid}", False)
    refs = m.get("diff_refs") or {}
    threads = get(f"projects/{quote_project(project)}/merge_requests/{iid}/discussions?per_page=100", True) or []
    open_threads = sum(
        1 for t in threads
        if any(n.get("resolvable") for n in t.get("notes", []))
        and not all(n.get("resolved") for n in t.get("notes", []) if n.get("resolvable"))
    )
    return {
        **_row(m),
        "base": refs.get("base_sha"), "head": refs.get("head_sha") or m.get("sha"),
        "pipeline": (m.get("head_pipeline") or {}).get("status"),
        "open_threads": open_threads,
    }


def _pick(rows: list[dict]) -> dict | None:
    """Of several MRs from one branch, prefer an open one, then the newest merged one. Closed ones never count."""
    live = [r for r in rows if r.get("state") in OPEN_STATES]
    if not live:
        return None
    return sorted(live, key=lambda r: (r.get("state") != "opened", -int(r["iid"])))[0]


def _details(get: Get, project: str, iids: list[int]) -> dict[int, dict]:
    """Every MR's detail and open-thread count, fetched in parallel (each GitLab call takes a second or two)."""
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(iids, pool.map(lambda iid: _detail(get, project, iid), iids)))


def find_stack(project: str, iid: int, get: Get = glab_get) -> dict:
    """The whole stack that contains one MR, in order from the bottom (closest to main) to the top.

    The walk follows branches using list rows only; details are fetched afterwards, all at once.
    """
    base = f"projects/{quote_project(project)}"
    default = (get(base, False) or {}).get("default_branch", "main")
    start = _row(get(f"{base}/merge_requests/{iid}", False))

    # Walk down: the parent is the MR whose source branch this MR targets.
    chain = [start]
    seen = {start["iid"]}
    while chain[0]["target_branch"] != default:
        parent = _pick(_list(get, project, state="all", source_branch=chain[0]["target_branch"]))
        if parent is None or parent["iid"] in seen:
            break
        seen.add(parent["iid"])
        chain.insert(0, _row(parent))

    # Walk up: children target this MR's branch. Keep every child, so a fork stays visible.
    order: list[tuple[dict, int | None]] = []
    forks: list[int] = []

    def visit(row: dict, parent: int | None) -> None:
        order.append((row, parent))
        children = [
            r for r in _list(get, project, state="all", target_branch=row["source_branch"])
            if r.get("state") in OPEN_STATES and r["iid"] not in seen
        ]
        children.sort(key=lambda r: int(r["iid"]))
        if len(children) > 1:
            forks.append(row["iid"])
        for child in children:
            seen.add(child["iid"])
            visit(_row(child), row["iid"])

    for i, row in enumerate(chain[:-1]):
        order.append((row, chain[i - 1]["iid"] if i else None))
    visit(chain[-1], chain[-2]["iid"] if len(chain) > 1 else None)
    details = _details(get, project, [row["iid"] for row, _ in order])
    items = [{**details[row["iid"]], "parent": parent} for row, parent in order]
    return {"project": project, "default_branch": default, "items": items, "forks": forks}


def stack_from_list(project: str, iids: list[int], get: Get = glab_get) -> dict:
    """A stack in the order given, for MRs whose branches no longer chain (for example after a merge)."""
    details = _details(get, project, iids)
    items = [{**details[iid], "parent": iids[i - 1] if i else None} for i, iid in enumerate(iids)]
    return {"project": project, "items": items, "forks": []}


# ----------------------------------------------------------------- render


def _same_commit(repo: Path, a: str | None, b: str | None) -> bool:
    if not a or not b:
        return True
    resolve = lambda ref: code_map._git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").stdout.strip()  # noqa: E731
    ra, rb = resolve(a), resolve(b)
    return bool(ra) and ra == rb


def _check_item(manifest_dir: Path, item: dict) -> tuple[dict | None, list[str], float | None]:
    """Load and check one MR's spec: (spec, problems, spec file mtime). A missing file is (None, [...], None)."""
    tag = f"!{item.get('iid')}"
    spec_ref = item.get("spec")
    if not spec_ref:
        return None, [f"{tag} has no 'spec'"], None
    spec_path = (manifest_dir / spec_ref).resolve()
    if not spec_path.is_file():
        return None, [f"{tag}: spec {spec_path} does not exist"], None
    mtime = spec_path.stat().st_mtime
    try:
        spec = json.loads(spec_path.read_text())
    except ValueError as exc:
        return None, [f"{tag}: spec {spec_path} is not valid JSON yet ({exc})"], mtime
    errors = [f"{tag}: {e}" for e in code_map.validate(spec)]
    repo = Path(spec.get("repo", "."))
    if not errors and spec.get("mode") == "diff":
        # A stacked MR is diffed against its own base, the MR below it, never against main.
        if not _same_commit(repo, spec.get("base"), item.get("base")):
            errors.append(f"{tag}: spec base {spec.get('base')} is not the MR's base {item.get('base')}")
        if not _same_commit(repo, spec.get("head"), item.get("head")):
            errors.append(f"{tag}: spec head {spec.get('head')} is not the MR's head {item.get('head')}")
    return (None if errors else spec), errors, mtime


def _risk(item: dict, requested: bool) -> dict | None:
    """The MR's risk once mr-risk has run, {"pending": True} while it runs, or None when nobody asked for risk."""
    if item.get("risk"):
        return item["risk"]
    return {"pending": True} if requested else None


def _nav(items: list[dict], ready: list[bool], risk_requested: bool = False) -> list[dict]:
    return [
        {
            "iid": item["iid"], "title": item.get("title", ""), "summary": item.get("summary", ""),
            "state": item.get("state"), "draft": item.get("draft", False), "head": (item.get("head") or "")[:8],
            "pipeline": item.get("pipeline"), "open_threads": item.get("open_threads", 0),
            "url": item.get("url", ""), "parent": item.get("parent"), "dir": f"mr-{item['iid']}", "ready": ok,
            "risk": _risk(item, risk_requested),
        }
        for item, ok in zip(items, ready)
    ]


def _pending_payload(item: dict, repo: str | None) -> dict:
    return {
        "title": item.get("title", f"MR {item.get('iid')}"),
        "question": "",
        "summary": "This MR's map is still being written. The page reloads by itself when it is ready.",
        "pending": True, "mode": "diff", "repo": repo or "", "repoName": Path(repo).name if repo else "",
        "head": item.get("head"), "base": item.get("base"),
        "layers": [], "nodes": [], "edges": [], "path": [], "files": {}, "generatedAt": "",
    }


def _write_page(out_dir: Path, nav: list[dict], index: int, title: str, spec: dict | None, item: dict,
                repo: str | None, render_options: dict) -> None:
    extra = {"stack": {"title": title, "items": nav, "index": index}}
    target = out_dir / nav[index]["dir"] / "index.html"
    if spec is not None:
        code_map.render(spec, target, extra=extra, **render_options)
    else:
        code_map.render_payload(_pending_payload(item, repo), target, extra=extra, **render_options)


def _write_index(out_dir: Path, title: str, nav: list[dict], manifest_path: Path, mtimes: list[float | None]) -> None:
    (out_dir / "stack.json").write_text(json.dumps({
        "title": title, "manifest": str(manifest_path.resolve()),
        "items": [{**n, "spec_mtime": m} for n, m in zip(nav, mtimes)],
    }, indent=1))
    first = nav[0]["dir"] if nav else ""
    (out_dir / "index.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={first}/index.html">'
        f'<title>{html.escape(title)}</title><a href="{first}/index.html">Open the stack</a>'
    )


def render_stack(manifest_path: Path, out_dir: Path, *, allow_pending: bool = False, **render_options: Any) -> Path:
    """Render one page per MR into out_dir/mr-<iid>/, each with the stack bar, plus a stack.json and index.

    With allow_pending, an MR whose spec is missing, unfinished, or failing gets a "being written"
    page instead of stopping the render, so a stack can open before every map is done.
    render_options go to code_map.render unchanged (themes_dir, default_theme, fonts, browser_zoom),
    and only when the caller gives them, so render keeps its own defaults.
    """
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text())
    items = manifest.get("items") or []
    title = manifest.get("title", "Stack")
    checked = [_check_item(manifest_path.parent, item) for item in items]
    errors = [e for _, errs, _ in checked for e in errs]
    if errors and not allow_pending:
        raise code_map.SpecError(errors)
    specs = [spec for spec, _, _ in checked]
    repo = next((spec.get("repo") for spec in specs if spec), None)
    nav = _nav(items, [spec is not None for spec in specs], bool(manifest.get("risk")))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for index, (item, spec) in enumerate(zip(items, specs)):
        _write_page(out_dir, nav, index, title, spec, item, repo, render_options)
    _write_index(out_dir, title, nav, manifest_path, [m if spec else None for spec, _, m in checked])
    return out_dir


def refresh_stack(out_dir: Path, **render_options: Any) -> list[str]:
    """Re-render the MR pages whose spec changed since the last render and now passes. Returns their dirs.

    A spec that is missing, half-written, or failing keeps its pending page. Pages that are already
    rendered keep their baked stack bar; open pages learn the new ready set from /api/stack.
    """
    out_dir = Path(out_dir)
    state = json.loads((out_dir / "stack.json").read_text())
    manifest_path = Path(state["manifest"])
    manifest = json.loads(manifest_path.read_text())
    items = manifest.get("items") or []
    old = {entry["dir"]: entry for entry in state.get("items", [])}
    checked = [_check_item(manifest_path.parent, item) for item in items]
    ready = []
    mtimes = []
    changed_index = []
    for index, (item, (spec, _, mtime)) in enumerate(zip(items, checked)):
        entry = old.get(f"mr-{item['iid']}", {})
        if spec is not None and (not entry.get("ready") or entry.get("spec_mtime") != mtime):
            changed_index.append(index)
        ready.append(spec is not None or bool(entry.get("ready")))
        mtimes.append(mtime if spec is not None else entry.get("spec_mtime"))
    nav = _nav(items, ready, bool(manifest.get("risk")))
    if not changed_index:
        # Summaries, titles, and risk results edited in the manifest still reach open pages through stack.json.
        shown = [(n["summary"], n["title"], n["risk"]) for n in nav]
        if shown != [(e.get("summary", ""), e.get("title", ""), e.get("risk")) for e in state.get("items", [])]:
            _write_index(out_dir, state.get("title", "Stack"), nav, manifest_path, mtimes)
        return []
    repo = next((spec.get("repo") for spec, _, _ in checked if spec), None)
    for index in changed_index:
        _write_page(out_dir, nav, index, state.get("title", "Stack"), checked[index][0], items[index], repo, render_options)
    _write_index(out_dir, state.get("title", "Stack"), nav, manifest_path, mtimes)
    return [nav[i]["dir"] for i in changed_index]


_HUNK_NEW = __import__("re").compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", __import__("re").M)


def dossier(repo: Path, base: str, head: str, *, whole_file_lines: int = 400, window: int = 30,
            max_diff: int = 80_000, budget: int = 160_000) -> str:
    """Everything a spec writer reads first, in one file: the stat, the diff, and the changed files at head.

    Reading this once replaces a dozen separate git calls, each of which costs a model round trip.
    Short files appear whole with line numbers; long ones as numbered windows around their changes,
    and the whole file stays under `budget` characters, so it fits comfortably in a model's context.
    """
    git = lambda *a: code_map._git(Path(repo), *a).stdout  # noqa: E731
    parts = [f"# Dossier {base[:10]}..{head[:10]}", "", "## Stat", "```", git("diff", "--stat", base, head).rstrip(), "```"]
    diff = git("diff", "-U5", base, head)
    note = "" if len(diff) <= max_diff else f"\n... diff cut at {max_diff} characters; read the rest with git diff."
    parts += ["", "## Diff", "```diff", diff[:max_diff].rstrip() + note, "```"]
    used = sum(len(p) + 1 for p in parts)
    changed = [line for line in git("diff", "--name-only", "--diff-filter=AMR", base, head).splitlines() if line]
    skipped = []
    for path in changed:
        text = git("show", f"{head}:{path}")
        if "\0" in text[:2000]:
            continue
        lines = text.splitlines()
        if len(lines) <= whole_file_lines:
            heading = f"## {path} at head (numbered)"
            body = "\n".join(f"{i:6d}\t{line}" for i, line in enumerate(lines, 1))
        else:
            # Numbered windows around each changed range, merged where they touch.
            ranges = []
            for m in _HUNK_NEW.finditer(git("diff", "-U0", base, head, "--", path)):
                start, count = int(m.group(1)), int(m.group(2) or 1)
                ranges.append([max(1, start - window), min(len(lines), start + max(count, 1) - 1 + window)])
            merged: list[list[int]] = []
            for r in sorted(ranges):
                if merged and r[0] <= merged[-1][1] + 1:
                    merged[-1][1] = max(merged[-1][1], r[1])
                else:
                    merged.append(r)
            heading = f"## {path} at head (numbered windows around the changes)"
            body = "\n...\n".join(
                "\n".join(f"{i:6d}\t{lines[i - 1]}" for i in range(a, b + 1)) for a, b in merged
            )
        block = ["", heading, "```", body, "```"]
        size = sum(len(p) + 1 for p in block)
        if used + size > budget:
            skipped.append(path)
            continue
        parts += block
        used += size
    if skipped:
        parts += ["", "## Not included (size budget)", *[f"- {p}: read with git show {head[:10]}:<path>" for p in skipped]]
    return "\n".join(parts) + "\n"

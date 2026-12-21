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


def find_stack(project: str, iid: int, get: Get = glab_get) -> dict:
    """The whole stack that contains one MR, in order from the bottom (closest to main) to the top."""
    default = (get(f"projects/{quote_project(project)}", False) or {}).get("default_branch", "main")
    start = _detail(get, project, iid)

    # Walk down: the parent is the MR whose source branch this MR targets.
    chain = [start]
    seen = {start["iid"]}
    while chain[0]["target_branch"] != default:
        parent = _pick(_list(get, project, state="all", source_branch=chain[0]["target_branch"]))
        if parent is None or parent["iid"] in seen:
            break
        seen.add(parent["iid"])
        chain.insert(0, _detail(get, project, parent["iid"]))

    # Walk up: children target this MR's branch. Keep every child, so a fork stays visible.
    items: list[dict] = []
    forks: list[int] = []

    def visit(item: dict, parent: int | None) -> None:
        items.append({**item, "parent": parent})
        children = [
            r for r in _list(get, project, state="all", target_branch=item["source_branch"])
            if r.get("state") in OPEN_STATES and r["iid"] not in seen
        ]
        children.sort(key=lambda r: int(r["iid"]))
        if len(children) > 1:
            forks.append(item["iid"])
        for child in children:
            seen.add(child["iid"])
            visit(_detail(get, project, child["iid"]), item["iid"])

    for i, item in enumerate(chain[:-1]):
        items.append({**item, "parent": chain[i - 1]["iid"] if i else None})
    visit(chain[-1], chain[-2]["iid"] if len(chain) > 1 else None)
    return {"project": project, "default_branch": default, "items": items, "forks": forks}


def stack_from_list(project: str, iids: list[int], get: Get = glab_get) -> dict:
    """A stack in the order given, for MRs whose branches no longer chain (for example after a merge)."""
    items = []
    for i, iid in enumerate(iids):
        items.append({**_detail(get, project, iid), "parent": iids[i - 1] if i else None})
    return {"project": project, "items": items, "forks": []}


# ----------------------------------------------------------------- render


def _same_commit(repo: Path, a: str | None, b: str | None) -> bool:
    if not a or not b:
        return True
    resolve = lambda ref: code_map._git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").stdout.strip()  # noqa: E731
    ra, rb = resolve(a), resolve(b)
    return bool(ra) and ra == rb


def render_stack(manifest_path: Path, out_dir: Path, **render_options: Any) -> Path:
    """Render one page per MR into out_dir/mr-<iid>/, each with the stack bar, plus a stack.json and index.

    render_options go to code_map.render unchanged (themes_dir, default_theme, fonts, browser_zoom),
    and only when the caller gives them, so render keeps its own defaults.
    """
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text())
    items = manifest.get("items") or []
    errors: list[str] = []
    specs = []
    for item in items:
        tag = f"!{item.get('iid')}"
        spec_ref = item.get("spec")
        if not spec_ref:
            errors.append(f"{tag} has no 'spec'")
            continue
        spec_path = (manifest_path.parent / spec_ref).resolve()
        if not spec_path.is_file():
            errors.append(f"{tag}: spec {spec_path} does not exist")
            continue
        spec = json.loads(spec_path.read_text())
        errors += [f"{tag}: {e}" for e in code_map.validate(spec)]
        repo = Path(spec.get("repo", "."))
        if spec.get("mode") == "diff":
            # A stacked MR is diffed against its own base, the MR below it, never against main.
            if not _same_commit(repo, spec.get("base"), item.get("base")):
                errors.append(f"{tag}: spec base {spec.get('base')} is not the MR's base {item.get('base')}")
            if not _same_commit(repo, spec.get("head"), item.get("head")):
                errors.append(f"{tag}: spec head {spec.get('head')} is not the MR's head {item.get('head')}")
        specs.append(spec)
    if errors:
        raise code_map.SpecError(errors)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    nav = [
        {
            "iid": item["iid"], "title": item.get("title", ""), "summary": item.get("summary", ""),
            "state": item.get("state"), "draft": item.get("draft", False), "head": (item.get("head") or "")[:8],
            "pipeline": item.get("pipeline"), "open_threads": item.get("open_threads", 0),
            "url": item.get("url", ""), "parent": item.get("parent"), "dir": f"mr-{item['iid']}",
        }
        for item in items
    ]
    for index, (item, spec) in enumerate(zip(items, specs)):
        stack_data = {"title": manifest.get("title", "Stack"), "items": nav, "index": index}
        code_map.render(spec, out_dir / nav[index]["dir"] / "index.html", extra={"stack": stack_data}, **render_options)
    (out_dir / "stack.json").write_text(json.dumps({"title": manifest.get("title", "Stack"), "items": nav}, indent=1))
    first = nav[0]["dir"] if nav else ""
    (out_dir / "index.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={first}/index.html">'
        f'<title>{html.escape(manifest.get("title", "Stack"))}</title><a href="{first}/index.html">Open the stack</a>'
    )
    return out_dir

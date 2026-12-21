"""Background risk job for a stack of MR maps.

The maps open first. This job then assesses each MR and writes the result into the stack manifest, one MR at a
time, so the served pages show a ``risk ...`` chip that turns into ``risk low|medium|high`` as results land.

Each assessment follows the mr-risk skill's policy for the parts a script can apply:

- a changed path that always needs a person (CI, infrastructure, migrations, auth, billing) makes the MR high;
- otherwise TypeSafe Jev's independent classification is the starting level (low when Jev is down and a
  rule below still applies, so the result is a floor);
- more than 1,000 semantic changed lines (generated files and lockfiles excluded) raises it one step;
- a blast-radius reach of ``high`` raises it one step, and ``medium`` lifts a low result to medium.

The blast radius needs the Butler code graph and runs only for a Butler checkout. Anything the script cannot
decide is ``unknown``, which always needs review. An agent can replace any result in the manifest later.
"""

from __future__ import annotations

import contextlib
import fcntl
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Protocol

LEVELS = ["low", "medium", "high"]
SIZE_LIMIT = 1000
BUTLER_PREFIX = "src/document_extractor"
DEFAULT_GRAPH = Path("~/Documents/code-stuff/eve/graphify-intake-full/graphify-out/graph.json").expanduser()
RISK_SCRIPT_DIRS = [
    Path("~/.pi/agent/skills/mr-risk/scripts").expanduser(),
    Path("~/.pi/pi-personal/skills/mr-risk/scripts").expanduser(),
]
_GENERATED_MARKERS = ("/generated/", "pnpm-lock.yaml", "package-lock.json", "uv.lock", "poetry.lock", ".snap")
_DIFF_LIMIT = 180_000


# --------------------------------------------------------------------- policy


def combine(always_human: list[str], jev: str | None, semantic_lines: int, reach: str | None) -> str:
    """The risk level from the deterministic rules and Jev's level. ``unknown`` when nothing decides it."""
    if always_human:
        return "high"
    if jev not in LEVELS:
        # Without Jev, the size and reach rules still set a floor; with neither, the result is unknown.
        if semantic_lines <= SIZE_LIMIT and reach not in ("medium", "high"):
            return "unknown"
        jev = "low"
    level = LEVELS.index(jev)
    if semantic_lines > SIZE_LIMIT:
        level += 1
    if reach == "high":
        level += 1
    elif reach == "medium" and level == 0:
        level = 1
    return LEVELS[min(level, len(LEVELS) - 1)]


def attention(level: str, pipeline: str | None) -> str:
    """The review-attention label. A low result skips review only with green CI."""
    if level in ("high", "unknown"):
        return "Needs review"
    if level == "medium":
        return "Should review"
    return "Don't need review" if pipeline == "success" else "Should review"


def reason(always_human: list[str], semantic_lines: int, reach: str | None, reach_reason: str, jev: dict | None) -> str:
    """One plain sentence on what decided the result."""
    if always_human:
        return f"Changes {always_human[0]}, a path that always needs a person."
    parts = []
    if reach in ("high", "medium") and reach_reason:
        parts.append(reach_reason)
    if semantic_lines > SIZE_LIMIT:
        parts.append(f"{semantic_lines} changed lines.")
    if jev and jev.get("available"):
        parts.append(f"TypeSafe Jev says {jev.get('risk')}.")
    elif jev is not None:
        parts.append(f"TypeSafe Jev unavailable: {jev.get('reason') or jev.get('error') or 'no answer'}.")
    return " ".join(parts) or "No rule raised the result."


def stack_ready(state: dict) -> bool:
    """Whether every page of a rendered stack has its map, so the risk job may start."""
    items = state.get("items") or []
    return bool(items) and all(item.get("ready") for item in items)


# --------------------------------------------------------------------- manifest


@contextlib.contextmanager
def _locked(manifest: Path) -> Iterator[dict]:
    """Read the manifest under a lock and write it back on exit, so concurrent edits are not lost."""
    lock_path = manifest.with_name(manifest.name + ".lock")
    with open(lock_path, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(manifest.read_text())
        yield data
        fd, tmp = tempfile.mkstemp(dir=manifest.parent, prefix=".manifest-")
        with os.fdopen(fd, "w") as out:
            json.dump(data, out, indent=1)
        os.replace(tmp, manifest)


def _repo_for(manifest: Path, item: dict, fallback: Path | None) -> Path | None:
    spec_path = manifest.parent / item.get("spec", "")
    if spec_path.is_file():
        try:
            repo = json.loads(spec_path.read_text()).get("repo")
        except ValueError:
            repo = None
        if repo:
            return Path(repo)
    return fallback


class Runner(Protocol):
    def assess(self, item: dict, repo: Path) -> dict: ...


def run_stack(manifest: Path, *, runner: Runner | None = None, jobs: int = 4, force: bool = False,
              repo: Path | None = None) -> list[int]:
    """Assess every MR without a result (all of them with ``force``) and write each result as it lands."""
    manifest = Path(manifest)
    runner = runner or ScriptRunner()
    with _locked(manifest) as data:
        data["risk"] = True
        todo = [dict(item) for item in data.get("items", []) if force or not item.get("risk")]

    def one(item: dict) -> int:
        try:
            item_repo = _repo_for(manifest, item, repo)
            if item_repo is None:
                raise RuntimeError("no repository: the MR's spec has no repo and --repo was not given")
            result = runner.assess(item, item_repo)
        except Exception as error:  # noqa: BLE001 - every failure must reach the page as an unknown result
            result = {"level": "unknown", "attention": "Needs review", "reason": f"Assessment failed: {error}"}
        with _locked(manifest) as data:
            for entry in data.get("items", []):
                if entry.get("iid") == item["iid"]:
                    entry["risk"] = result
        return item["iid"]

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        return list(pool.map(one, todo))


# --------------------------------------------------------------------- real runner


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def _risk_scripts() -> Path | None:
    override = os.environ.get("CODE_MAP_RISK_SCRIPTS")
    for candidate in ([Path(override)] if override else []) + RISK_SCRIPT_DIRS:
        if (candidate / "blast_radius.py").is_file() and (candidate / "typesafe_risk.py").is_file():
            return candidate
    return None


def _load_blast_module(scripts: Path) -> Any:
    spec = importlib.util.spec_from_file_location("mr_risk_blast_radius", scripts / "blast_radius.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ScriptRunner:
    """Runs the mr-risk skill's blast-radius and TypeSafe Jev scripts for one MR."""

    def __init__(self, graph: Path = DEFAULT_GRAPH, scripts: Path | None = None) -> None:
        self.graph = graph
        self.scripts = scripts or _risk_scripts()
        if self.scripts is None:
            raise RuntimeError("the mr-risk skill's scripts are not installed")
        self._blast = _load_blast_module(self.scripts)

    def assess(self, item: dict, repo: Path) -> dict:
        base, head = item["base"], item["head"]
        paths = _git(repo, "diff", "--name-only", base, head).split()
        always_human = [entry["path"] for entry in self._blast.sensitive_paths(paths)]
        semantic = self._semantic_lines(repo, base, head)
        reach, reach_reason, blast_text = self._blast_radius(repo, base, head)
        jev = None if always_human else self._jev(item, repo, paths, semantic, blast_text, always_human)
        level = combine(always_human, jev.get("risk") if jev and jev.get("available") else None, semantic, reach)
        result = {
            "level": level,
            "attention": attention(level, item.get("pipeline")),
            "jev": (
                "skipped (a path that always needs a person)" if always_human
                else f"{jev['risk']} ({jev.get('confidence', 0):.2f})" if jev and jev.get("available")
                else "unavailable"
            ),
            "reason": reason(always_human, semantic, reach, reach_reason, jev),
            "head": head,
            "source": "background job",
        }
        return result

    @staticmethod
    def _semantic_lines(repo: Path, base: str, head: str) -> int:
        total = 0
        for line in _git(repo, "diff", "--numstat", base, head).splitlines():
            added, removed, path = (line.split("\t") + ["", ""])[:3]
            if added == "-" or any(marker in path for marker in _GENERATED_MARKERS):
                continue
            total += int(added) + int(removed)
        return total

    def _blast_radius(self, repo: Path, base: str, head: str) -> tuple[str | None, str, str]:
        if not self.graph.is_file() or not (repo / BUTLER_PREFIX).is_dir():
            return None, "", "Blast radius not measured: no code graph covers this repository."
        proc = subprocess.run(
            [sys.executable, "-I", str(self.scripts / "blast_radius.py"), "--graph", str(self.graph), "--repo",
             str(repo), "--base", base, "--head", head, "--prefix", BUTLER_PREFIX, "--format", "json"],
            capture_output=True, text=True, check=False,
        )
        if proc.returncode != 0:
            return None, "", f"Blast radius failed: {proc.stderr.strip()[-300:]}"
        result = json.loads(proc.stdout)
        reach = result.get("reach")
        return (None if reach == "unknown" else reach), result.get("reason", ""), json.dumps(
            {k: result.get(k) for k in ("reach", "reason", "changed_lines", "sensitive_paths")}
        )

    def _jev(self, item: dict, repo: Path, paths: list[str], semantic: int, blast: str,
             always_human: list[str]) -> dict:
        diff = _git(repo, "diff", item["base"], item["head"], "--", ".", *(f":!*{m.strip('/')}*" for m in _GENERATED_MARKERS))
        evidence = {
            "mr_url": item.get("url"),
            "title": item.get("title"),
            "source_sha": item["head"],
            "target_sha": item["base"],
            "change_summary": item.get("summary", ""),
            "changed_paths": paths,
            "semantic_changed_lines": semantic,
            "always_human_paths": always_human,
            "tests_changed": [p for p in paths if "test" in p.lower()],
            "pipeline": item.get("pipeline"),
            "blast_radius": blast,
            "omitted": "Generated files and lockfiles are left out of the diff.",
        }
        answer: dict = {"available": False, "reason": "not asked"}
        # A network failure gets one retry at the same size; an oversized request (HTTP 400) a shorter diff.
        for limit in (_DIFF_LIMIT, _DIFF_LIMIT, _DIFF_LIMIT // 3):
            answer = self._ask_jev({**evidence, "diff": diff[:limit], "diff_truncated": len(diff) > limit})
            reason_text = str(answer.get("reason", ""))
            if answer.get("available"):
                return answer
            if "HTTP 400" in reason_text and limit == _DIFF_LIMIT and len(diff) > _DIFF_LIMIT // 3:
                return self._ask_jev({**evidence, "diff": diff[: _DIFF_LIMIT // 3], "diff_truncated": True})
            if "request failed" not in reason_text:
                return answer
        return answer

    def _ask_jev(self, evidence: dict) -> dict:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(evidence, handle)
            path = handle.name
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(self.scripts / "typesafe_risk.py"), path],
                capture_output=True, text=True, check=False, timeout=180,
            )
        finally:
            os.unlink(path)
        try:
            return json.loads(proc.stdout)
        except ValueError:
            return {"available": False, "reason": (proc.stderr or "no output").strip()[-200:]}


def detach(argv: list[str], log: Path) -> int:
    """Start this job again in its own session, so it keeps running after the caller returns."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as out:
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve().parent / "code_map.py"), *argv],
            stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
        )
    return proc.pid

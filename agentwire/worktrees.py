"""Every linked git worktree across your projects, and removal of the finished ones."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config as config_module
from . import sessions
from .errors import AgentwireError


def _git(repo: Path | str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def _repos(project: str | None) -> list[Path]:
    if project:
        root = Path(project).expanduser()
        if not root.is_dir():
            root = config_module.load().projects.path / project
        common = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if not root.is_dir() or common.returncode != 0:
            raise AgentwireError(f"'{project}' is not a git repository")
        return [Path(common.stdout.strip()).parent]
    projects = config_module.load().projects.path
    # A linked worktree's .git is a file; only a primary checkout's is a directory.
    return sorted(p.parent for p in projects.glob("*/.git") if p.is_dir())


def _is_locked(reason: str | None) -> bool:
    """Claude locks a worktree while it runs there, and leaves the lock if it is killed."""
    if reason is None:
        return False
    claude = re.match(r"claude .*\(pid (\d+)", reason)
    if not claude:
        return True
    try:
        os.kill(int(claude.group(1)), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def _linked(repo: Path) -> list[dict]:
    """Linked worktrees of *repo* from ``git worktree list``, without the main one."""
    entries = []
    for block in _git(repo, "worktree", "list", "--porcelain").stdout.split("\n\n")[1:]:
        fields = dict((line.split(" ", 1) + [""])[:2] for line in block.strip().splitlines())
        if "worktree" in fields:
            entries.append({
                "path": fields["worktree"],
                "branch": fields.get("branch", "").removeprefix("refs/heads/") or None,
                "head": fields.get("HEAD", ""),
                "locked": _is_locked(fields.get("locked")),
                "missing": "prunable" in fields,
            })
    return entries


def _default_branch(repo: Path) -> str:
    head = _git(repo, "rev-parse", "--abbrev-ref", "origin/HEAD").stdout.strip()
    return head if head and head != "origin/HEAD" else "HEAD"


def _pull_request(repo: Path, branch: str | None) -> dict | None:
    """The branch's open PR, else its newest one. None without ``gh`` or a PR."""
    if not branch or not shutil.which("gh"):
        return None
    result = subprocess.run(
        ["gh", "pr", "list", "--head", branch, "--state", "all", "--limit", "10",
         "--json", "number,state,url,headRefOid"],
        cwd=repo, capture_output=True, text=True, stdin=subprocess.DEVNULL,
    )
    try:
        rows = json.loads(result.stdout)
    except ValueError:
        return None
    return next((r for r in rows if r["state"] == "OPEN"), rows[0] if rows else None)


def _session_inside(path: str, live: list[dict]) -> str | None:
    root = Path(path).resolve()
    for session in live:
        cwd = Path(session["path"]).resolve()
        if cwd == root or root in cwd.parents:
            return session["name"]
    return None


def _describe(repo: Path, default: str, entry: dict, live: list[dict]) -> dict:
    """*entry* plus its state, and ``keep``: why it must stay (None = finished)."""
    if entry["missing"]:
        return {**entry, "repo": str(repo), "changes": 0, "session": None, "pr": None, "keep": None}
    status = _git(entry["path"], "status", "--porcelain")
    changes = len(status.stdout.splitlines())
    merged = _git(repo, "merge-base", "--is-ancestor", entry["head"], default).returncode == 0
    pr = _pull_request(repo, entry["branch"])
    # A squash merge leaves no ancestry: trust the PR only for the exact commit it merged.
    merged = merged or bool(pr and pr["state"] == "MERGED" and pr["headRefOid"] == entry["head"])
    session = _session_inside(entry["path"], live)

    if session:
        keep = f"session '{session}' is in it"
    elif entry["locked"]:
        keep = "locked"
    elif status.returncode != 0:
        keep = "git status failed"
    elif changes:
        keep = f"{changes} uncommitted change{'s' if changes > 1 else ''}"
    elif pr and pr["state"] == "OPEN":
        keep = f"PR #{pr['number']} is open and no session owns it"
    elif not merged:
        keep = "commits not merged"
    else:
        keep = None
    return {**entry, "repo": str(repo), "changes": changes, "session": session, "pr": pr, "keep": keep}


def listing(project: str | None = None) -> list[dict]:
    live = sessions.listing()
    jobs = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for repo in _repos(project):
            linked = _linked(repo)
            default = _default_branch(repo) if linked else ""
            jobs += [pool.submit(_describe, repo, default, entry, live) for entry in linked]
        return [job.result() for job in jobs]


def _remove(entry: dict) -> None:
    """Remove a finished worktree and its local branch. git refuses if it became dirty."""
    repo = entry["repo"]
    if entry["missing"]:
        _git(repo, "worktree", "prune")
        return
    _git(repo, "worktree", "unlock", entry["path"])  # only a dead session's lock gets here
    result = _git(repo, "worktree", "remove", entry["path"])
    if result.returncode != 0:
        raise AgentwireError(f"{entry['path']}: {result.stderr.strip()}")
    if entry["branch"]:
        # Not `git branch -d`, which refuses squash merges. Naming the commit _describe
        # checked makes git refuse if the branch has moved since.
        _git(repo, "update-ref", "-d", f"refs/heads/{entry['branch']}", entry["head"])


def tidy(project: str | None = None, *, apply: bool = False) -> dict:
    """Split worktrees into finished and kept; with *apply*, remove the finished ones."""
    rows = listing(project)
    finished = [row for row in rows if row["keep"] is None]
    removed, failed = [], []
    for row in finished if apply else []:
        try:
            _remove(row)
            removed.append(row["path"])
        except AgentwireError as e:
            failed.append(str(e))
    return {"finished": finished, "kept": [r for r in rows if r["keep"]],
            "removed": removed, "failed": failed}

import os
import subprocess

import pytest

from agentwire import worktrees


def git(where, *args):
    subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True)


@pytest.fixture
def repo(project, tmp_path, monkeypatch):
    for key in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{key}_NAME", "t")
        monkeypatch.setenv(f"GIT_{key}_EMAIL", "t@example.com")
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    git(project, "init", "-q", "-b", "main")
    git(project, "commit", "-q", "--allow-empty", "-m", "first")
    git(project, "remote", "add", "origin", str(origin))
    git(project, "push", "-q", "-u", "origin", "main")
    git(project, "remote", "set-head", "origin", "main")
    monkeypatch.setattr(worktrees, "_pull_request", lambda repo, branch: PRS.get(branch))
    PRS.clear()
    return project


PRS: dict = {}


def add(repo, name, *, commit=False):
    path = repo / ".claude" / "worktrees" / name
    git(repo, "worktree", "add", "-q", "-b", name, str(path), "origin/main")
    if commit:
        git(path, "commit", "-q", "--allow-empty", "-m", name)
    return path


def head(path):
    return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()


def test_only_finished_worktrees_are_removed(repo, monkeypatch):
    kept, done = {}, {}
    done["merged"] = add(repo, "merged")
    done["squashed"] = add(repo, "squashed", commit=True)
    PRS["squashed"] = {"number": 1, "state": "MERGED", "headRefOid": head(done["squashed"])}
    done["stale-lock"] = add(repo, "stale-lock")
    dead = subprocess.Popen(["true"])
    dead.wait()
    git(repo, "worktree", "lock", "--reason", f"claude session x (pid {dead.pid} start now)",
        str(done["stale-lock"]))

    kept["untracked"] = add(repo, "untracked")
    (kept["untracked"] / "notes.txt").write_text("mine")
    kept["unmerged"] = add(repo, "unmerged", commit=True)
    # A commit made after its PR was merged is in no other place.
    kept["later-commit"] = add(repo, "later-commit", commit=True)
    PRS["later-commit"] = {"number": 2, "state": "MERGED", "headRefOid": "0" * 40}
    kept["open-pr"] = add(repo, "open-pr")
    PRS["open-pr"] = {"number": 3, "state": "OPEN", "headRefOid": head(kept["open-pr"])}
    kept["locked"] = add(repo, "locked")
    git(repo, "worktree", "lock", str(kept["locked"]))
    kept["live-lock"] = add(repo, "live-lock")
    git(repo, "worktree", "lock", "--reason", f"claude session x (pid {os.getpid()} start now)",
        str(kept["live-lock"]))
    kept["occupied"] = add(repo, "occupied")
    (kept["occupied"] / "src").mkdir()
    monkeypatch.setattr(worktrees.sessions, "listing",
                        lambda: [{"name": "demo/x", "path": str(kept["occupied"] / "src")}])

    dry = worktrees.tidy()
    assert {r["branch"] for r in dry["finished"]} == set(done)
    assert all(path.exists() for path in done.values())

    result = worktrees.tidy(apply=True)
    assert not result["failed"]
    assert {r["branch"] for r in result["kept"]} == set(kept)
    assert not [p for p in done.values() if p.exists()]
    assert not [p for p in kept.values() if not p.exists()]
    branches = subprocess.run(["git", "-C", str(repo), "branch", "--format=%(refname:short)"],
                              capture_output=True, text=True).stdout.split()
    assert set(branches) == {"main", *kept}


def test_a_project_can_be_named_or_given_by_path(repo):
    path = add(repo, "one")
    for project in ("demo", str(repo), str(path)):
        assert [r["branch"] for r in worktrees.listing(project)] == ["one"]
    with pytest.raises(worktrees.AgentwireError):
        worktrees.listing("nope")

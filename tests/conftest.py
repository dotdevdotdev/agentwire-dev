"""Every test gets its own home, agentwire home and tmux server; none sees yours."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    # Not under tmp_path: a socket path may be at most about 100 characters.
    sockets = tempfile.mkdtemp(prefix="awtest-", dir="/tmp")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setenv("TMUX_TMPDIR", sockets)
    for name in ("TMUX", "TMUX_PANE", "AGENTWIRE_HOME"):
        monkeypatch.delenv(name, raising=False)
    yield home
    subprocess.run(["tmux", "kill-server"], capture_output=True)
    shutil.rmtree(sockets)


@pytest.fixture
def configure(isolated):
    def write(text: str) -> None:
        path = isolated / ".agentwire" / "config.yaml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)

    return write


@pytest.fixture
def fake_claude(tmp_path, monkeypatch) -> Path:
    """A ``claude`` on PATH that draws the input box and reports itself like the real one."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    source = Path(__file__).with_name("fake_claude.py")
    script.write_text(f"#!/bin/sh\nexec {sys.executable} {source} {tmp_path / 'claudes'} \"$@\"\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return tmp_path / "claudes"


@pytest.fixture
def project(isolated) -> Path:
    path = isolated / "projects" / "demo"
    path.mkdir(parents=True)
    return path.resolve()

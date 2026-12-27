"""Where agentwire keeps its files."""

import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def home() -> Path:
    """``$AGENTWIRE_HOME``, else ``~/.agentwire``. Resolved per call, not created."""
    override = os.environ.get("AGENTWIRE_HOME")
    return Path(override).expanduser() if override else Path.home() / ".agentwire"


def config_file() -> Path:
    return home() / "config.yaml"


def token_file() -> Path:
    return home() / "portal.token"


def claude_dir() -> Path:
    return Path.home() / ".claude"


def cli() -> str:
    """This install's ``agentwire`` script.

    Not ``python -m agentwire``: that imports from the current directory first,
    so inside another agentwire checkout it would run that checkout's code.
    """
    return str(Path(sys.executable).with_name("agentwire"))

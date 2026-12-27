"""``agentwire doctor``: is everything here that agentwire needs?"""

from __future__ import annotations

import shutil
from collections.abc import Iterator

from . import client, installer, paths, services, tmux_socket
from . import config as config_module
from .errors import AgentwireError

Check = tuple[bool, str, str]  # ok, what was checked, how to fix it


def checks() -> Iterator[Check]:
    for program in ("tmux", "claude"):
        yield bool(shutil.which(program)), f"{program} is installed", f"install {program}"

    for path in (paths.config_file(), paths.token_file()):
        if path.exists():
            private = not path.stat().st_mode & 0o077
            yield private, f"{path} is readable only by you", f"chmod 600 {path}"

    try:
        config = config_module.load()
    except AgentwireError as e:
        yield False, "the config is valid", str(e)
        return
    yield (not config.unknown, "the config has no unknown keys",
           f"delete from {paths.config_file()}: {', '.join(config.unknown)}")

    try:
        problems = installer.problems()
    except AgentwireError as e:
        problems = [str(e)]
    yield not problems, "hooks and skills are installed", \
        "; ".join(problems) + " (run `agentwire hooks install`)"

    yield (services.healthy(client.portal_url(config)), "the portal is running",
           "agentwire portal start")
    if config.tts.enabled:
        yield (services.healthy(config.tts.base_url), "the voice is running",
               f"start your server at {config.tts.url}" if config.tts.url else "agentwire voice start")

    stranded = tmux_socket.find_orphaned_servers()
    yield not stranded, "no tmux server has lost its socket", "; ".join(
        f"kill -USR1 {s.pid} (reconnects its sessions)" if s.recoverable
        else f"tmux server {s.pid} is cut off: a newer server uses {s.socket}" for s in stranded)

"""``~/.agentwire/config.yaml``, merged over built-in defaults.

Every key is optional. Keys agentwire does not know are never applied;
``agentwire doctor`` lists them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

from . import paths
from .errors import AgentwireError

#: Permission modes a session can start in -> Claude Code's ``--permission-mode``.
#: Bypass is deliberately absent: agentwire never starts an unchecked session.
POSTURES = {"auto": "auto", "prompted": "manual"}

#: A full DNS name: no scheme, port, path, wildcard or IP address.
_HOSTNAME = re.compile(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]([a-z0-9-]*[a-z0-9])?")


@dataclass
class Server:
    port: int = 8765
    session_name: str = "agentwire-portal"
    #: The one other name the portal answers to, for `tailscale serve`.
    allowed_host: str | None = None


@dataclass
class Session:
    default_posture: str = "auto"


@dataclass
class Projects:
    dir: str = "~/projects"

    @property
    def path(self) -> Path:
        return Path(self.dir).expanduser()


@dataclass
class TTS:
    enabled: bool = True
    #: A TTS server of your own (``POST /tts`` returning WAV). Unset = the
    #: bundled Kokoro voice, which agentwire runs on ``port``.
    url: str | None = None
    voice: str = "af_heart"
    port: int = 8102
    session_name: str = "agentwire-kokoro"

    @property
    def base_url(self) -> str:
        return (self.url or f"http://127.0.0.1:{self.port}").rstrip("/")


@dataclass
class Alerts:
    idle: bool = True
    permission: bool = True
    #: Speak on this machine too, not only on devices that turned alerts on.
    speaker: bool = True
    #: Seconds a permission prompt also stays answerable from the portal.
    permission_wait: int = 45


@dataclass
class Config:
    server: Server = field(default_factory=Server)
    session: Session = field(default_factory=Session)
    projects: Projects = field(default_factory=Projects)
    tts: TTS = field(default_factory=TTS)
    alerts: Alerts = field(default_factory=Alerts)
    #: Dotted names present in the file that nothing reads.
    unknown: list[str] = field(default_factory=list)

    @property
    def service_sessions(self) -> set[str]:
        return {self.server.session_name, self.tts.session_name}


def _coerce(name: str, value: Any, default: Any) -> Any:
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise AgentwireError(f"config: {name} must be true or false, got {value!r}")
        return value
    if isinstance(default, int):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise AgentwireError(f"config: {name} must be a whole number, got {value!r}")
        return value
    return None if value is None else str(value)


def load() -> Config:
    path = paths.config_file()
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except FileNotFoundError:
        data = {}
    except (OSError, yaml.YAMLError) as e:
        raise AgentwireError(f"cannot read {path}: {e}") from e
    if not isinstance(data, dict):
        raise AgentwireError(f"{path} must be a mapping of sections")

    config = Config()
    sections = {f.name: getattr(config, f.name) for f in fields(config) if f.name != "unknown"}
    for section, values in data.items():
        target = sections.get(section)
        if target is None:
            config.unknown.append(str(section))
            continue
        if values is None:
            continue
        if not isinstance(values, dict):
            raise AgentwireError(f"config: {section} must be a mapping")
        known = {f.name for f in fields(target)}
        for key, value in values.items():
            if key not in known:
                config.unknown.append(f"{section}.{key}")
                continue
            setattr(target, key, _coerce(f"{section}.{key}", value, getattr(target, key)))

    if config.session.default_posture not in POSTURES:
        raise AgentwireError(
            f"config: session.default_posture must be one of {', '.join(POSTURES)}, "
            f"got {config.session.default_posture!r}"
        )
    if (host := config.server.allowed_host) is not None:
        config.server.allowed_host = host.lower()
        if not _HOSTNAME.fullmatch(config.server.allowed_host):
            raise AgentwireError(
                "config: server.allowed_host must be one full hostname, such as "
                f"mymac.tailnet-xxxx.ts.net, got {host!r}"
            )
    return config

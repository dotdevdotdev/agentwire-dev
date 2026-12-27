"""``agentwire hooks install``: register the alert hook and the shipped skill with Claude Code."""

from __future__ import annotations

from pathlib import Path

from . import claude_settings, paths
from . import config as config_module

#: Found on PATH when it runs, so it is always the installed agentwire and
#: never a checkout this was run from.
COMMAND = "agentwire hook"
_SKILL_MARK = "Shipped with AgentWire"


def _entries() -> dict[str, dict]:
    # Longer than the hook itself ever waits for the portal.
    timeout = config_module.load().alerts.permission_wait + 20
    return {
        "PermissionRequest": {"hooks": [{"type": "command", "command": COMMAND, "timeout": timeout}]},
        "Notification": {"matcher": "idle_prompt",
                         "hooks": [{"type": "command", "command": COMMAND, "timeout": 20}]},
    }


def _without_ours(groups: list) -> list:
    kept = []
    for group in groups:
        hooks = [h for h in group.get("hooks", []) if h.get("command") != COMMAND]
        if hooks or not group.get("hooks"):
            kept.append({**group, "hooks": hooks} if "hooks" in group else group)
    return kept


def _register(settings: dict, entries: dict[str, dict]) -> bool:
    """Put exactly *entries* in *settings*, leaving other hooks as they are. True if changed."""
    before = settings.get("hooks") or {}
    after = {event: _without_ours(groups) for event, groups in before.items()}
    for event, entry in entries.items():
        after.setdefault(event, []).append(entry)
    after = {event: groups for event, groups in after.items() if groups or not before.get(event)}
    if after == before:
        return False
    settings["hooks"] = after
    return True


def _skills() -> list[tuple[Path, Path]]:
    source = paths.PACKAGE_DIR / "skills"
    return [(file, paths.claude_dir() / "skills" / file.relative_to(source))
            for file in sorted(source.glob("*/SKILL.md"))]


def _is_ours(target: Path) -> bool:
    return _SKILL_MARK in target.read_text(errors="replace")


def install() -> list[str]:
    changed = claude_settings.edit_claude_settings(lambda s: _register(s, _entries()))
    report = [f"{'registered' if changed else 'already registered'}: `{COMMAND}` in "
              f"{claude_settings.settings_path()}"]
    for source, target in _skills():
        if target.exists() and not _is_ours(target):
            report.append(f"kept your own skill: {target}")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text())
        report.append(f"installed skill: {target}")
    return report


def uninstall() -> list[str]:
    changed = claude_settings.edit_claude_settings(lambda s: _register(s, {}))
    report = [f"{'removed' if changed else 'not registered'}: `{COMMAND}`"]
    for _, target in _skills():
        if target.exists() and _is_ours(target):
            target.unlink()
            if not any(target.parent.iterdir()):
                target.parent.rmdir()
            report.append(f"removed skill: {target}")
    return report


def problems() -> list[str]:
    """What an install would change, for ``agentwire doctor``. Reads only."""
    found = []
    if _register(claude_settings.read(), _entries()):
        found.append("the alert hook is not registered with Claude Code, or is out of date")
    found += [f"skill missing or out of date: {target}" for source, target in _skills()
              if not target.exists() or (_is_ours(target) and target.read_text() != source.read_text())]
    return found

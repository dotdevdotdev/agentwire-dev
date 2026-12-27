import pytest

from agentwire import tmux
from agentwire.errors import AgentwireError

RULE = "\x1b[38;5;244m" + "─" * 40 + "\x1b[39m"
NAMED = "\x1b[38;5;244m" + "─" * 30 + " my-session ─\x1b[39m"


@pytest.mark.parametrize("screen, expected", [
    (f"{RULE}\n❯ \n{RULE}\n  auto mode on", ""),
    (f"{NAMED}\n❯\xa0fix the bug\n{RULE}\n", "fix the bug"),
    # Claude's own suggestion is dim, and is not a draft.
    (f"{RULE}\n❯ \x1b[7mR\x1b[0;2mun the tests\x1b[0m\n{RULE}", "R"),
    (f"{RULE}\n❯ \x1b[2mRun the tests\x1b[22m\n{RULE}", ""),
    # The 2 in a 256-colour or RGB code is a colour, not "dim".
    (f"{RULE}\n❯ \x1b[38;5;2mtyped\x1b[39m\n{RULE}", "typed"),
    (f"{RULE}\n❯ \x1b[38;2;2;2;2mtyped\x1b[39m\n{RULE}", "typed"),
    (f"{RULE}\n❯ first\n  second\n{RULE}", "first\n  second"),
    (f"{RULE}\n Bash command\n Do you want to proceed?\n ❯ 1. Yes\n{NAMED}", None),
    ("Trust this folder?\n❯ No, exit", None),
    ("$ ls", None),
])
def test_input_box(screen, expected):
    assert tmux.input_box(screen) == expected


def test_a_name_never_matches_a_longer_one():
    tmux.run("new-session", "-d", "-s", "demo-long", "sleep 60")
    assert tmux.exists("demo-long")
    assert not tmux.exists("demo")
    with pytest.raises(AgentwireError):
        tmux.require("demo")


def test_output_survives_without_a_locale(monkeypatch):
    """launchd starts the portal with none, and tmux then prints tabs and ─ as _."""
    for name in ("LANG", "LC_ALL", "LC_CTYPE"):
        monkeypatch.delenv(name, raising=False)
    tmux.run("new-session", "-d", "-s", "u", "sleep 60")
    assert tmux.run("list-sessions", "-F", "#{session_name}\t─") == "u\t─\n"

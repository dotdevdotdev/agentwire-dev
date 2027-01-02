"""Stands in for Claude Code: ``fake_claude.py <state dir> <claude arguments>``.

Draws the real input box, echoes what is submitted, and answers
``claude agents --json``. A first message of ``ask`` shows a permission dialog;
``--model broken`` fails to start.
"""

import json
import os
import re
import sys
from pathlib import Path

state = Path(sys.argv[1])
argv = sys.argv[2:]
state.mkdir(exist_ok=True)

if argv == ["agents", "--json"]:
    print(json.dumps([json.loads(f.read_text()) for f in state.glob("*.json")]))
    sys.exit()

if "broken" in argv:
    print("model not found")
    sys.exit(3)

options = dict(zip(argv, argv[1:]))
record = state / f"{os.getpid()}.json"
report = {"pid": os.getpid(), "cwd": os.getcwd(), "name": options["--name"], "status": "idle",
          "sessionId": options.get("--resume", f"conversation-{os.getpid()}"), "argv": argv,
          "sideways": os.environ.get("CLAUDE_CODE_HORIZONTAL_SCROLL")}


def save(**changes) -> None:
    report.update(changes)
    record.write_text(json.dumps(report))


def ask(question: str) -> str:
    print(f"\x1b[2J\x1b[H{question}\n❯ 1. Yes\n  2. No\nenter to confirm · esc to cancel")
    save(status="waiting", waitingFor="permission prompt")
    answer = input()
    save(status="idle", waitingFor=None)
    return answer


said = argv[argv.index("--") + 1] if "--" in argv else "nothing"
if said == "ask":
    ask("Do you want to proceed?")
rule = "─" * 60
while said != "/exit":
    save()
    print(f"\x1b[2J\x1b[H⏺ heard: {said}\n{rule} name ─\n\n{rule}\n  auto mode on\x1b[2A\r❯ ", end="", flush=True)
    said = re.sub(r"\x1b\[20[01]~", "", input())
record.unlink()

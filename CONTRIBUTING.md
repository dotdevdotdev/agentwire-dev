# Contributing

```bash
git clone https://github.com/dotdevdotdev/agentwire-dev.git
cd agentwire-dev
uv sync --extra dev
uv run pytest
uv run ruff check .
```

You need tmux. The tests start real tmux servers on private sockets with a stand-in for Claude Code, and never touch your sessions, `~/.agentwire` or `~/.claude`.

To try a change beside an AgentWire you already use, give it its own home, ports and session names:

```bash
mkdir -p /tmp/aw && cat > /tmp/aw/config.yaml <<'YAML'
server: {port: 18765, session_name: awtest-portal}
tts: {port: 18102, session_name: awtest-kokoro}
YAML
AGENTWIRE_HOME=/tmp/aw uv run agentwire portal start
```

The code map and conventions are in [CLAUDE.md](CLAUDE.md).

## Pull requests

- Branch from `main`, and say what changes for the user.
- Add a test that fails without your change.
- Sign off each commit with `git commit -s`. AgentWire uses the [Developer Certificate of Origin](https://developercertificate.org/) instead of a CLA.

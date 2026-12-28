# AgentWire

Claude Code sessions in tmux, a localhost portal to watch them, spoken alerts, and worktree tidying. That is the whole product: before adding a feature, check whether Claude Code already does it.

**No backwards compatibility.** Change things completely: no shims, no fallbacks for old formats, no "removed" stubs.

## Commands

```bash
uv sync --extra dev
uv run pytest             # real tmux on private sockets, about 30 seconds
uv run ruff check .
uv tool install --force --reinstall .   # install this checkout; plain --force reuses a stale build
agentwire portal restart                # then load it into the portal
```

To run a change for real, use a separate `AGENTWIRE_HOME`, ports and session names ([CONTRIBUTING.md](CONTRIBUTING.md)). The installed copy is in use all day: don't reinstall it, or restart its portal, without being asked.

## Code map (`agentwire/`)

| File | What it does |
|---|---|
| `__main__.py` | The command line. Parses, calls, prints; no logic |
| `sessions.py` | Start, list, read, send, stop, restart |
| `tmux.py` | Every tmux call, and reading Claude's input box off the screen |
| `worktrees.py` | List and tidy linked worktrees |
| `hooks.py`, `permission_summary.py` | What Claude Code runs on idle and on a permission request |
| `portal.py`, `terminal.py`, `auth.py`, `static/` | The portal, its terminals, who may use it, its page |
| `devices.py`, `push.py`, `static/sw.js` | Alerts on other devices: play in the page, else Web Push |
| `speech.py`, `playback_lane.py`, `tts/` | Voice: ask for WAV, play one at a time, the Kokoro server |
| `installer.py`, `claude_settings.py` | Register the hook and skills in `~/.claude` |
| `services.py`, `client.py`, `config.py`, `paths.py`, `doctor.py`, `tmux_socket.py` | Running the services, calling the portal, configuration, checks |
| `mcp_server.py` | The same session functions as MCP tools |
| `roles/`, `skills/` | Text given to sessions. Keep it short: every session pays for it |

The command line, the portal and the MCP server all call the same functions in `sessions.py`. Put logic there, not in a caller.

## Rules

- **Never weaken permissions.** Bypass is not a posture. `new` passes no allow rules. The permission hook decides only what a person clicked; on a timeout, an error or a closed portal it prints nothing.
- **The portal binds `127.0.0.1`.** No option to change it. Every new route needs the token unless `auth._is_public` says otherwise.
- **Never type blind.** Text goes into a session only when `tmux.input_box` sees an empty box.
- **Target tmux sessions as `=name:`** (`tmux.pane`). A bare name also matches longer ones.
- **Start agentwire with `paths.cli()`**, never `python -m agentwire`, which would run a checkout in the current folder.
- **Role text must agree** with how sessions report: ListAgents, then SendMessage.

## Tests

- A test must fail against the bug it guards: break the code once and watch.
- Test behaviour, not source text. One assertion over many inputs is one test.
- `tests/fake_claude.py` stands in for Claude Code. If its real screens change, update that first.

## Work tracking

GitHub issues; `Closes #N` in the pull request. Releases: [RELEASING.md](RELEASING.md).

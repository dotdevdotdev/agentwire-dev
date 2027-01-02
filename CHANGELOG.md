# Changelog

Earlier versions are described in the [GitHub releases](https://github.com/dotdevdotdev/agentwire-dev/releases).

## Unreleased

### Fixed

- Wide tables are no longer cut off with "…" at the right edge. Claude Code expects you to scroll them sideways, which the portal cannot do, so AgentWire now starts sessions with `CLAUDE_CODE_HORIZONTAL_SCROLL=0` and they wrap. Restart running sessions to get it. For sessions you start yourself, set it under `env` in `~/.claude/settings.json`.

## 2.2.0

### Added

- **Alerts on your phone or tablet.** Turn on "Alerts on this device" in the portal's sidebar, and alerts are spoken there as well. When the page cannot play sound, a notification shows the session and the text instead. See [Alerts on your phone or tablet](docs/reference.md#alerts-on-your-phone-or-tablet). Off by default.
- `alerts.speaker: false` keeps alerts off this machine's speakers.

## 2.1.0

### Added

- **The portal on your phone, over Tailscale.** Set `server.allowed_host` to your machine's `*.ts.net` name and run `tailscale serve`: see [Phone access with Tailscale](docs/reference.md#phone-access-with-tailscale). Off by default, and the portal still listens on `127.0.0.1` only. Never use it with Funnel or another public proxy.

## 2.0.0

### ⚠️ Upgrading from 1.x: action needed

This is a new program with an old name. Nothing is migrated, and installing it alone leaves parts of 1.x running. **Follow the [upgrade guide](docs/upgrading.md)**, about ten minutes. It works even if you have already upgraded, and it says how to go back.

What you need to do:

1. **Stop 1.x and remove its hooks and background job.** Its hooks in `~/.claude/settings.json` fail once the old files are gone, and the job keeps running a command that no longer exists.
2. **Start with a new `config.yaml`,** then run `agentwire hooks install`, `agentwire portal start` and `agentwire doctor`.
3. **Open the portal at `http://localhost:8765`.** It was `https`, and it is no longer reachable from your network.
4. **Restart running sessions** with `agentwire restart -s NAME`. The conversation continues.
5. **Update `CLAUDE.md` files, skills and scripts** that use removed commands such as `msg`, `spawn` or `worktree NAME`. The guide lists each replacement.
6. **Replace scheduled tasks and always-on sessions** with a [scheduled job](docs/reference.md#scheduled-jobs) or a [login job](docs/reference.md#opening-sessions-at-login). `.agentwire.yml`, `scheduler.yaml` and `services:` are not read.

To stay on 1.x: `uv tool install --force agentwire-dev==1.88.0`.

### What it is now

AgentWire is now small. It starts, lists, reads, types into and stops Claude Code sessions, each in its own tmux session; shows them live in a portal on your own machine; tidies git worktrees; and speaks when a session needs you.

Most of the rest duplicated what Claude Code now does itself, or was not used enough to justify what every session paid for it. A normal session used to start with about 4,700 tokens of AgentWire text; now it is about 450.

### Changed

- **Sessions start in auto mode.** Bypass is gone: no option, default, service or role starts a session with permission checks off. The other choice is `prompted`.
- **No pre-approved commands.** Sessions no longer start with `Bash(agentwire *)`, `Bash(git *)` and `Bash(tmux *)` allowed.
- **The portal listens on `127.0.0.1` only**, always asks for its token, and uses plain HTTP. `server.host` and the certificate settings are gone.
- **The permission hook works.** Its replies were in a format Claude Code rejects, and it could hang for 5 minutes. Approving in the portal now works, the terminal shows the same prompt meanwhile, and no answer leaves the decision to the terminal.
- **Worktrees are made by Claude Code** in `<repo>/.claude/worktrees/`. Name a session `project/branch` to get one; `--base` still picks the starting branch. `agentwire worktree` now only lists and tidies.
- `send` refuses to type over a draft or into a dialog.
- One `worker` and one `orchestrator` role replace all the others. They teach reporting with Claude Code's own messages between sessions.
- Alerts always play on the machine itself.
- `agentwire new` keeps its basic options. `--type`, `--roles`, `--created-by` and the rest are gone.

### Added

- `/brainstorm`: five subagents give independent takes on a decision, merged into one recommendation. It replaces the council.
- `agentwire portal open` opens the portal already signed in.
- `AGENTWIRE_HOME` runs a second, separate copy.

### Removed

| Removed | Why |
|---|---|
| `msg`, `notify`, notify-parent, dead letters, the watchdog, prompt routing, cohorts | Claude Code sessions message each other |
| Notifications agent, email, SMS, web push, channels | A spoken alert and the portal cover it |
| Scheduler, `ensure`, tasks, locks, usage-limit recovery | launchd or a systemd timer can run `claude -p`: see [Scheduled jobs](docs/reference.md#scheduled-jobs) |
| `services:` in `config.yaml`: sessions the portal opened and reopened | A login job can open them; nothing reopens one that closes. See [Opening sessions at login](docs/reference.md#opening-sessions-at-login) |
| Council, briefing mode, `fleet` | `/brainstorm`, subagents and `agentwire list` |
| Worker panes (`spawn`, `split`, `--pane`) | Subagents, or a session of its own |
| Machines, tunnels, LAN access, certificates, device pairing | The portal is for this machine |
| Speech-to-text, dictation, `listen`, `transcribe` | Claude Code has dictation |
| Wiki, handoff, history, scratchpad, `fetch`, Chrome tab tracking | Outside the job; Claude Code covers most of it |
| Movable portal windows, collage, topology, command palette, artifacts, mobile layout | A session list and terminals do the job |
| Role library, `soul.md`, per-project `.agentwire.yml`, `aw-*` subagents | Two short roles; Claude Code has project settings |
| In-tree GPU voice server and voice cloning | Run any server and set `tts.url` |
| Everything for `damage-control-dev`: its `agentwire` rules pack is no longer used, and the docs no longer suggest it | Claude Code's auto mode reviews each action |
| `init`, `dev`, `rebuild`, `uninstall`, `portal --dev` | `uv tool` and `agentwire hooks` |
| Every MCP tool except six | They belonged to the features above |

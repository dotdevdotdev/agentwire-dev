# Upgrading from 1.x

2.0 is a new, much smaller program with the same name. It reads none of 1.x's data and no longer has most of its commands. [CHANGELOG.md](../CHANGELOG.md) lists what was removed and why.

Allow about ten minutes. Claude Code sessions keep running throughout; alerts and the portal are off meanwhile.

To put it off, stay on the last 1.x version: `uv tool install --force agentwire-dev==1.88.0`.

## 1. Stop and unhook 1.x

These run the old version from a temporary install, so they work whether or not you have upgraded already:

```bash
old() { uvx --from agentwire-dev==1.88.0 agentwire "$@"; }
old limits uninstall     # the background job that runs every minute
old portal stop          # first, because the portal restarts the others
old scheduler stop
old kokoro stop
old stt stop
old tts stop
old hooks uninstall      # its hooks in ~/.claude/settings.json; your own stay
```

`tmux ls` shows anything left. Stop the old notifications session, and any session you had under `services: custom:` and no longer want, with `tmux kill-session -t =NAME`.

`hooks uninstall` leaves these links behind. Look first, then remove the ones that point into AgentWire:

```bash
ls -l ~/.claude/agents/aw-*.md ~/.claude/commands/handoff.md ~/.claude/skills/wiki
rm ~/.claude/agents/aw-*.md ~/.claude/commands/handoff.md ~/.claude/skills/wiki
```

If you added allow rules such as `Bash(agentwire *)`, `Bash(tmux *)` or `Bash(git *)` to `~/.claude/settings.json` for AgentWire, remove them. 2.0 needs none.

The tmux hooks that 1.x set last until the tmux server restarts. To clear them now:

```bash
for h in session-created session-closed session-renamed client-attached client-detached after-split-window alert-activity; do tmux set-hook -gu $h; done
```

That clears every global hook with those names, so skip it if your `tmux.conf` sets one.

## 2. Install 2.0

```bash
uv tool install --force agentwire-dev
mv ~/.agentwire/config.yaml ~/.agentwire/config.yaml.1x   # start from the defaults
agentwire hooks install
agentwire portal start
agentwire portal open
agentwire doctor
```

- **The portal's address changed** from `https` to `http://localhost:8765`. Update your bookmark.
- **Settings.** Copy what you still need into a new `config.yaml`: see [Configuration](reference.md#configuration).
- **If the portal starts at login,** check your LaunchAgent or service. `--dev` no longer exists and stops the portal from starting. See [Starting at login](reference.md#starting-at-login-macos).

## 3. Restart your sessions

Sessions started by 1.x still have its instructions and tools. Restart each one when it is idle; the conversation continues:

```bash
agentwire restart -s NAME
```

They come back in your default posture with the `worker` role. For an orchestrator, take `conversation` from `agentwire list --json`, then:

```bash
agentwire kill -s NAME
agentwire new -s NAME -p FOLDER --role orchestrator --resume CONVERSATION
```

## 4. Replace what your agents were told

Your `CLAUDE.md` files, skills and scripts may still tell agents to use commands that are gone. Find them:

```bash
grep -rnE --include='*.md' --include='*.sh' --exclude-dir=node_modules --exclude-dir=.git \
  'agentwire (msg|notify|spawn|split|worktree --|orchestrator|fork|recreate|ensure|task|lock|scheduler|services|council|fleet|email|fetch|wiki|handoff|up|dev|rebuild)' \
  ~/.claude/CLAUDE.md ~/.claude/skills ~/projects
```

| 1.x | Now |
|---|---|
| `msg`, `notify-parent` | Agents message each other with Claude Code's `ListAgents` and `SendMessage`. The built-in roles explain it |
| `spawn`, `split`, `--pane` | Claude Code subagents, or `agentwire new` for a session of its own |
| `worktree NAME`, `fork`, `orchestrator` | `agentwire new -s project/branch`, with `--base BRANCH` or `--role orchestrator` |
| `worktree --list`, `--gc-merged`, `--remove` | `agentwire worktree list` and `agentwire worktree tidy --yes` |
| `recreate` | `agentwire new --force` |
| `send-keys` | `agentwire send --keys` |
| `new --posture bypass` | Gone. `auto` (the default) or `prompted` |
| `new --roles A,B`, `--kind`, `soul.md` | `--role worker`, `orchestrator` or `none`; put the rest in `CLAUDE.md` or a skill |
| `.agentwire.yml` in a project | Not read; delete it. Use Claude Code's project settings and `CLAUDE.md` |
| `services: custom:` | [Open sessions at login](reference.md#opening-sessions-at-login) |
| `scheduler`, `ensure`, `task` | [Scheduled jobs](reference.md#scheduled-jobs) |
| `council`, briefing mode | `/brainstorm` |
| `email`, `quo`, `push`, `channels` | Nothing built in. An agent can use a command or MCP server of your own |
| `listen`, `stt` | `/voice` in Claude Code |
| `rebuild`, `up`, `dev` | `uv tool upgrade agentwire-dev`, then `agentwire portal restart` |

Worktrees made by 1.x keep working. `agentwire worktree list` shows them; to open one, give its folder: `agentwire new -s project/branch -p FOLDER`.

## The portal from another machine

It no longer listens on your network. From a computer that can reach yours with SSH, run this, then open `http://localhost:8765` there and paste the token that `agentwire portal token` prints on the first machine:

```bash
ssh -L 8765:127.0.0.1:8765 you@your-machine
```

From a phone, use Claude Code's own [Remote Control](https://code.claude.com/docs/en/remote-control), or open the portal over your tailnet: see [Phone access with Tailscale](reference.md#phone-access-with-tailscale). That is off until you set `server.allowed_host`, and is meant only for `tailscale serve`, never Funnel or another public proxy.

## Old files

2.0 uses only `config.yaml`, `portal.token`, `lane`, `launch` and `logs` in `~/.agentwire`. When you are sure you will not go back, the rest can go. Check for things you wrote or still use first: `wiki`, `artifacts` (handoffs), your task files, `roles`, and `.env`, which may hold API keys that other tools read.

## Going back

```bash
agentwire portal stop && agentwire voice stop && agentwire hooks uninstall
uv tool install --force agentwire-dev==1.88.0
mv ~/.agentwire/config.yaml.1x ~/.agentwire/config.yaml
agentwire hooks install && agentwire limits install && agentwire portal start
```

<p align="center">
  <img src="https://agentwire.dev/images/echo-banner.png" alt="AgentWire" width="600">
</p>

# AgentWire

Run several Claude Code sessions at once, and know which one needs you.

- **Sessions.** Each Claude Code session gets its own tmux session. Start, list, read, type into and stop them from the command line, or let one session do it for others.
- **Portal.** A page on your own machine shows every session live. Watch, type, approve a permission prompt, start and stop.
- **Spoken alerts.** A local voice tells you when a session is waiting for you or wants permission.
- **Worktrees.** See every git worktree across your projects, and remove the finished ones safely.

Everything runs on your machine. No account, no telemetry.

## Install

You need macOS or Linux, Python 3.10+, tmux, [uv](https://docs.astral.sh/uv/) and [Claude Code](https://code.claude.com). For worktree tidying, [`gh`](https://cli.github.com) lets AgentWire recognise squash-merged pull requests.

```bash
uv tool install agentwire-dev
agentwire hooks install     # spoken alerts, portal approvals, the brainstorm skill
agentwire portal start      # also starts the voice; the first start downloads about 200 MB
agentwire portal open
agentwire doctor
```

Coming from 1.x? 2.0 is much smaller and migrates nothing: follow [Upgrading from 1.x](https://github.com/dotdevdotdev/agentwire-dev/blob/main/docs/upgrading.md).

## Use

```bash
agentwire new -s shop -p ~/projects/shop          # a session in a folder
agentwire new -s shop/checkout-fix \
  --first-message "Fix the failing checkout test" # a session in its own git worktree
agentwire list
agentwire output -s shop -n 100
agentwire send -s shop "Now run the full test suite"
agentwire restart -s shop                         # same conversation, fresh process
agentwire kill -s shop

agentwire worktree list                           # every worktree, and why it is kept
agentwire worktree tidy                           # what could go; --yes removes it
```

Sessions run in Claude Code's auto mode, where its safety check reviews each action. `--posture prompted` makes Claude ask you instead. AgentWire has no way to start a session with permission checks off, and adds no pre-approved commands.

`send` types only into an empty input box. It refuses when a dialog is open or someone has a draft there.

Every option is in `agentwire <command> --help`. The reference is [docs/reference.md](https://github.com/dotdevdotdev/agentwire-dev/blob/main/docs/reference.md).

To run Claude Code on a schedule, see [Scheduled jobs](https://github.com/dotdevdotdev/agentwire-dev/blob/main/docs/reference.md#scheduled-jobs).

## Reaching the portal

The portal listens on `127.0.0.1` only, and needs a token even there. `agentwire portal open` passes the token to your browser. To open it on your phone, see [Phone access with Tailscale](https://github.com/dotdevdotdev/agentwire-dev/blob/main/docs/reference.md#phone-access-with-tailscale); it can also [get the spoken alerts](https://github.com/dotdevdotdev/agentwire-dev/blob/main/docs/reference.md#alerts-on-your-phone-or-tablet). See also [SECURITY.md](https://github.com/dotdevdotdev/agentwire-dev/blob/main/SECURITY.md).

## License

[Apache 2.0](https://github.com/dotdevdotdev/agentwire-dev/blob/main/LICENSE). To contribute, see [CONTRIBUTING.md](https://github.com/dotdevdotdev/agentwire-dev/blob/main/CONTRIBUTING.md).

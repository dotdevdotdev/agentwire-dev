# Security

## Reporting a vulnerability

Email security@agentwire.dev; please don't open a public issue. Include what you found, how to reproduce it and what it could lead to. Expect an acknowledgment within 48 hours and an assessment within a week.

In scope: the `agentwire` command, the portal, and the official PyPI packages.

## What AgentWire does and does not protect

**The portal is a shell.** Whoever reaches it can type into your sessions, so:

- It listens on `127.0.0.1` only. There is no setting to change that.
- Every request except the page itself, its static files and `/health` needs the token in `~/.agentwire/portal.token` (mode 0600). Replace it with `agentwire portal token --rotate` and a portal restart.
- Requests with a foreign `Origin` or an unknown `Host` are refused, so a web page you visit cannot use your browser to reach the portal.
- `server.allowed_host` is off by default. It adds one exact hostname, and for it only that name's own `https` origin, so that `tailscale serve` on the same machine can pass the portal to your own tailnet. The listening address and the token stay as they are. Any device your tailnet lets reach this machine can then load the page, and needs the token for the rest. **Never put the portal behind Tailscale Funnel or any other public proxy.** See [Phone access with Tailscale](docs/reference.md#phone-access-with-tailscale).
- Terminal code from the CDN is pinned by hash, and a content security policy blocks other scripts.

A program already running as your user can read the token. It could also use tmux directly.

**Permission checks are Claude Code's.** Sessions start in auto mode, or with `--posture prompted` in manual mode. AgentWire cannot start a session with checks off, passes no pre-approved commands, and its permission hook never answers by itself: only a click in the portal does.

**AgentWire is not a sandbox.** It does not restrict what an approved command can do.

**Alerts on other devices** are off until you turn them on in the portal on each device. Those notifications leave this machine through the browser maker's push service, encrypted for that one browser. The signing key and the devices' addresses are in `~/.agentwire/push.json` (mode 0600), and are never logged. Rotating the portal token deletes them.

**The voice** listens on `127.0.0.1` without a token. All it can do is turn text into sound. Spoken permission alerts say what kind of action is asked for and never read out paths or commands.

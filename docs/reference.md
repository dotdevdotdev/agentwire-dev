# Reference

## Configuration

`~/.agentwire/config.yaml`. Every key is optional; these are the defaults. `agentwire doctor` lists keys it does not know.

```yaml
server:
  port: 8765
  session_name: agentwire-portal   # tmux session the portal runs in
  allowed_host:                    # one more hostname, only for `tailscale serve`: see Phone access
session:
  default_posture: auto            # auto or prompted
projects:
  dir: ~/projects                  # where `new -s <project>` and `worktree` look
tts:
  enabled: true
  url:                             # your own TTS server; empty = the bundled voice
  voice: af_heart
  port: 8102                       # bundled voice only
  session_name: agentwire-kokoro
alerts:
  idle: true                       # speak when a session waits for you
  permission: true                 # speak and show permission prompts
  permission_wait: 45              # seconds a prompt can be answered from the portal
  speaker: true                    # speak on this machine; false = only on devices with alerts on
```

Set `AGENTWIRE_HOME` to keep the config, token and logs somewhere other than `~/.agentwire`, for example to try a second copy beside your own. Use different ports and session names in it.

After changing `alerts.permission_wait`, run `agentwire hooks install` again: Claude Code's own time limit for the hook follows it.

## Sessions

`agentwire new` runs `claude` inside a detached tmux session with Claude Code's own flags: `--name`, `--permission-mode`, and `--worktree` for a `project/branch` name, `--resume`, `--model` or `--effort` when asked. A short role text goes in with `--append-system-prompt`.

- **Names.** `-s shop` starts in `~/projects/shop` unless `-p` says otherwise. `-s shop/fix` starts in the worktree `fix` of `shop`, with the same options from the command line, the portal and MCP. With `-p`, the part before the slash is only a label.
- **Worktrees** are made by Claude Code, in `<repo>/.claude/worktrees/`, on a branch called `worktree-<name>`. With `--base BRANCH`, AgentWire makes it instead, on a branch called `<name>`.
- **Shared folders.** A second session in a folder where Claude is already running is refused unless you pass `--allow-shared-dir`.
- **Roles.** `--role worker` (default), `orchestrator` or `none`. The texts are in `agentwire/roles/`.
- **Status** comes from `claude agents --json`: `idle`, `busy` or `waiting` on an answer.
- **Stopping** sends `/exit` when the input box is empty, then closes the tmux session. The worktree stays.

## Portal

- **Sidebar.** Option+` or the tab on the left edge shows and hides it. Pinned, it sits beside the terminals; otherwise it slides over them and closes when you click elsewhere.
- **Session dot.** Grey is idle, purple working, amber waiting on you, light blue preparing to speak, teal speaking.
- **Open windows.** × closes a terminal and leaves the session running. Drag to reorder; a reload opens them again. Option+[ and Option+] step through them.
- **Terminal font.** A slider under Display. The default is 16px, or 20px in a narrow window.

The pin, the font size and the open windows are remembered in the browser.

### Phone access with Tailscale

By default the portal answers only on this machine. With [Tailscale](https://tailscale.com) on this machine and your phone, `tailscale serve` can pass it on, over HTTPS, to devices on your tailnet. The portal itself still listens on `127.0.0.1` only.

1. Find this machine's full name, such as `mymac.tailnet-xxxx.ts.net`: run `tailscale status --json` and look for `DNSName` under `Self`, without the final dot. MagicDNS and HTTPS certificates must be on in the Tailscale admin console.
2. Put it in `~/.agentwire/config.yaml`:

   ```yaml
   server:
     allowed_host: mymac.tailnet-xxxx.ts.net
   ```

3. Run `agentwire portal restart`, then `tailscale serve --bg 8765`.
4. On the phone, open `https://mymac.tailnet-xxxx.ts.net` and paste the token that `agentwire portal token` prints.

`allowed_host` is one exact name on the standard HTTPS port: no wildcard, port or `https://`. Without it, or under any other name, the portal answers `unknown host`.

**Use this only with `tailscale serve`.** Never use Tailscale Funnel or any other public proxy or tunnel: the portal is a shell, and that would leave only its token between the internet and your machine. See [SECURITY.md](../SECURITY.md).

To turn it off, run `tailscale serve --https=443 off`, remove the line and restart the portal.

## Alerts

`agentwire hooks install` registers `agentwire hook` in `~/.claude/settings.json` for two events:

- **`Notification: idle_prompt`**: Claude Code sends it about a minute after it finishes, if you have not typed since. AgentWire says "<session> is waiting for you."
- **`PermissionRequest`**: AgentWire says what is being asked and shows it in the portal. The terminal shows Claude's own dialog at the same time, and the first answer wins. With no answer in the portal the hook ends without a decision, and the dialog stays. It never answers for you.

Sessions outside tmux are ignored. Errors go to `~/.agentwire/logs/hook.log`.

On this machine, one utterance plays at a time. If the voice server is down, the system voice (`say` or `espeak`) speaks. A server of your own must answer `POST /tts` with `{"text": ..., "voice": ...}` by returning a WAV, and `GET /health` with `{"status": "ok"}`.

### Alerts on your phone or tablet

Open the portal on the device ([over Tailscale](#phone-access-with-tailscale)), turn on **Alerts on this device** in the sidebar, and allow notifications. From then on each alert reaches it in one of two ways:

- **The same voice**, while the portal's page can play sound. The page may be in the background, but Android's Chrome freezes a background page after about five minutes. After a reload, touch the page once, or the browser keeps it silent.
- **A notification** with the session's name and the alert's text, when the page does not answer within two seconds or is closed. It makes the device's own notification sound, because browsers offer no other. Tap it to open the session.

This machine speaks too, unless you set `alerts.speaker: false`. `agentwire say` by itself stays on this machine; `agentwire say --alert` also goes to the devices.

Notifications go out through the push service of the device's browser: Google's for Chrome, Apple's for Safari, Mozilla's for Firefox. The text is encrypted for that one browser. The service sees when an alert is sent, how big it is and this machine's IP address. Nothing new can reach the portal from outside. Until a device has allowed notifications, nothing is sent to any of these services.

To stop, turn the switch off on the device. For a device you no longer have, run `agentwire portal token --rotate` and restart the portal: it forgets every device, and those you still use sign up again when you open the portal with the new token.

## Worktree tidy

A worktree is finished when it has no uncommitted or untracked files, no session inside, no lock, no open pull request, and its last commit is on the default branch. A squash merge counts if the merged pull request's last commit is the branch's last commit. `git fetch` first: AgentWire compares with what your clone knows.

`tidy --yes` removes finished worktrees and their local branches. It never touches remote branches.

## Scheduled jobs

AgentWire 2.0 has no scheduler. To run Claude Code on a schedule, ask your agent to set up a launchd job (macOS) or a systemd timer (Linux) that runs `claude -p`.

For example, this script writes a report on a project's open TODOs:

```bash
#!/bin/bash
set -eu
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"   # scheduled jobs get a very short PATH
mkdir -p "$HOME/.local/state/todo-report"
exec >> "$HOME/.local/state/todo-report/run.log" 2>&1         # the log file
cd "$HOME/projects/shop"                                      # the working directory

date
claude -p "List the TODO comments in this project, grouped by how urgent they look." \
  --permission-mode dontAsk --tools "Read,Bash" --allowedTools "Bash(git log *)" --strict-mcp-config
```

- **Permissions.** Nobody is there to answer a prompt. `dontAsk` denies everything that would need one, so the job can read its working directory, run read-only commands and do what `--allowedTools` names. Allow rules in your own settings still count. `--strict-mcp-config` leaves out your MCP servers.
- **Jobs that change files.** Allow only the paths they need, for example `--tools "Read,Edit"` with `--allowedTools "Edit(./reports/**)"`. If the job needs broader shell access, turn on Claude Code's [sandbox](https://code.claude.com/docs/en/sandboxing) for it.

On macOS, save this as `~/Library/LaunchAgents/com.example.todo-report.plist`. launchd does not expand `~`, so write the full path:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.example.todo-report</string>
  <key>ProgramArguments</key><array><string>/Users/you/bin/todo-report</string></array>
  <key>StartCalendarInterval</key>
  <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>9</integer><key>Minute</key><integer>0</integer></dict>
</dict>
</plist>
```

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.example.todo-report.plist
launchctl kickstart gui/$(id -u)/com.example.todo-report    # run it once now, then read the log
launchctl bootout gui/$(id -u)/com.example.todo-report      # turn it off
```

If the Mac is asleep at that time, the job runs when it wakes. If it is shut down, that run is skipped.

On Linux, use a user service that runs the script and a timer with `OnCalendar=Mon 09:00`. `Persistent=true` in the timer catches up on a missed run, even after a shutdown. `loginctl enable-linger` lets it run while you are logged out.

## Agents

`agentwire mcp` is a stdio MCP server with `session_create`, `sessions_list`, `session_output`, `session_send`, `session_kill` and `say`. It is optional: the commands do the same.

```bash
claude mcp add --scope user agentwire -- agentwire mcp
```

`/brainstorm` asks five subagents for independent takes on a decision and merges them into one recommendation. Asking for a "council" or "second opinions" starts it too; the word "brainstorm" alone does not.

## Starting at login (macOS)

Save as `~/Library/LaunchAgents/com.agentwire.portal.plist`, with your own name in the path, then run `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.agentwire.portal.plist`. `agentwire`, `claude` and `tmux` must all be on that `PATH`. If you set `TMUX_TMPDIR` in your shell, add it beside `PATH`, or the portal will look at another tmux server.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.agentwire.portal</string>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>/Users/you/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
  <key>ProgramArguments</key><array>
    <string>/bin/zsh</string><string>-lc</string><string>agentwire portal start</string>
  </array>
  <key>RunAtLoad</key><true/>
</dict></plist>
```

### Opening sessions at login

To open sessions too, add a command for each to the last string:

```xml
<string>agentwire portal start; agentwire new -s tracker -p ~/projects/tracker</string>
```

- A session that is already open is left alone.
- This runs once, at login. A session that closes later stays closed until you run its `agentwire new` command again.
- Each session starts a new conversation. To continue the last one, type `/resume` in it. `--resume tracker` does that at login, but only when exactly one conversation has that name: otherwise Claude Code waits for you to pick one.

On Linux, run the same commands from a systemd user service with `Type=oneshot`, `RemainAfterExit=yes` and `WantedBy=default.target`.

## When something is wrong

Run `agentwire doctor` first.

- **No sound:** `agentwire say test`, then `agentwire output -s agentwire-kokoro`.
- **The portal will not start:** `agentwire output -s agentwire-portal`, or run `agentwire portal serve` to see the error.
- **All sessions vanished at once:** something deleted tmux's socket file, usually by clearing `/tmp`. The sessions still run; `doctor` prints the command that reconnects them. Setting `TMUX_TMPDIR` to a folder outside `/tmp` prevents it.

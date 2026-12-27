# Reference

## Configuration

`~/.agentwire/config.yaml`. Every key is optional; these are the defaults. `agentwire doctor` lists keys it does not know.

```yaml
server:
  port: 8765
  session_name: agentwire-portal   # tmux session the portal runs in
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

## Alerts

`agentwire hooks install` registers `agentwire hook` in `~/.claude/settings.json` for two events:

- **`Notification: idle_prompt`**: Claude Code sends it about a minute after it finishes, if you have not typed since. AgentWire says "<session> is waiting for you."
- **`PermissionRequest`**: AgentWire says what is being asked and shows it in the portal. The terminal shows Claude's own dialog at the same time, and the first answer wins. With no answer in the portal the hook ends without a decision, and the dialog stays. It never answers for you.

Sessions outside tmux are ignored. Errors go to `~/.agentwire/logs/hook.log`.

Sound plays on this machine, one utterance at a time. If the voice server is down, the system voice (`say` or `espeak`) speaks. A server of your own must answer `POST /tts` with `{"text": ..., "voice": ...}` by returning a WAV, and `GET /health` with `{"status": "ok"}`.

## Worktree tidy

A worktree is finished when it has no uncommitted or untracked files, no session inside, no lock, no open pull request, and its last commit is on the default branch. A squash merge counts if the merged pull request's last commit is the branch's last commit. `git fetch` first: AgentWire compares with what your clone knows.

`tidy --yes` removes finished worktrees and their local branches. It never touches remote branches.

## Agents

`agentwire mcp` is a stdio MCP server with `session_create`, `sessions_list`, `session_output`, `session_send`, `session_kill` and `say`. It is optional: the commands do the same.

```bash
claude mcp add --scope user agentwire -- agentwire mcp
```

`/brainstorm` asks five subagents for independent takes on a decision and merges them into one recommendation. Asking for a "council" or "second opinions" starts it too; the word "brainstorm" alone does not.

## Starting at login (macOS)

Save as `~/Library/LaunchAgents/com.agentwire.portal.plist`, with your own paths, then run `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.agentwire.portal.plist`. If you set `TMUX_TMPDIR` in your shell, set it here too, or the portal will look at another tmux server.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.agentwire.portal</string>
  <key>ProgramArguments</key><array>
    <string>/bin/zsh</string><string>-lc</string><string>agentwire portal start</string>
  </array>
  <key>RunAtLoad</key><true/>
</dict></plist>
```

## When something is wrong

Run `agentwire doctor` first.

- **No sound:** `agentwire say test`, then `agentwire output -s agentwire-kokoro`.
- **The portal will not start:** `agentwire output -s agentwire-portal`, or run `agentwire portal serve` to see the error.
- **All sessions vanished at once:** something deleted tmux's socket file, usually by clearing `/tmp`. The sessions still run; `doctor` prints the command that reconnects them. Setting `TMUX_TMPDIR` to a folder outside `/tmp` prevents it.

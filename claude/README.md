# The Claude Code plugin

The ecosystem's Claude Code machinery, versioned here instead of living only in the workspace's unversioned `.claude/`. Rules are not here: they are each repo's `AGENTS.md` and the packs, which every agent reads and every clone carries. **Setting it up, using it and fixing it: [AGENT_INSTRUCTIONS.md](../docs/AGENT_INSTRUCTIONS.md#set-up)** (install it at project scope, step 4).

| Part | In a session | What |
|:---|:---|:---|
| [`agents/reviewer.md`](agents/reviewer.md) | `m3trik:reviewer` | an independent review of one change |
| [`agents/sweep.md`](agents/sweep.md) | `m3trik:sweep` | read-only inventories across the repos |
| [`skills/backlog/`](skills/backlog/SKILL.md) | `/m3trik:backlog` | works `.claude/BACKLOG.md` as a gated pipeline |
| [`skills/prompts/`](skills/prompts/SKILL.md) | `/m3trik:prompts` | keeps each ask, agreed plan and open question in `.claude/PROMPTS.md` until it is answered or built and verified, and follows it up until then |
| [`skills/report/`](skills/report/SKILL.md) | `/m3trik:report` | the message that ends a turn of work: one screen, the outcome first, how the thing works, each decision as a contrast, and last what is still open, the user's own moves marked first |
| `hooks/` | SessionStart, PreToolUse, PostToolUse, Stop | grades the project's backlog, counts the prompt ledger's open items and states the report's rule; before a shell command or code handed to an exec tool runs, reads it for the session-safety rule (a process ended by name, or by an id that is an application; an attach to a running Maya; real mouse or keyboard input while an application is open) and puts such a call to the person, refusing it where prompts are switched off; after a turn's edits, lints them, runs the static gates they reach ([`affected_gates.py`](../scripts/affected_gates.py)), plans their affected tests and runs a small plain-Python selection itself (never an application), then asks for one critique of what is left; a docs-only turn gets its gates, and a word only when one fails or could not run; a turn that changed any file but a memory note and does not close as a report (`Still open`, or `Nothing open`) is asked for one, and a check's ask says to give that block again, so it is the last thing on screen; a `Needs you` line that names no kind (a look, a step, asked with no answer) is a question parked, and the turn is asked to put it in an option dialog; beside a write made through the shell a pass is partial, and the ask says so; each decision logged (`hooks.py`, stdlib Python run through `uv` with no shell, so on every OS; the edit marker is async, so no tool call waits on it; the guard adds about half a second to a shell call (0.3 to 0.8 s, measured beside a running suite), and reads the call's text only, never a script it runs by name) |
| `.mcp.json` | `plugin:m3trik:ops`, `plugin:m3trik:ops-apply` | the operations' MCP servers: reads and plans, and only the tools that make changes; Maya, Blender and plain-Python calls run in this session's own instances, `api_search` / `api_describe` find any function and `python_exec` / `maya_python_exec` / `blender_python_exec` run code there |

## Editing it

The marketplace is a local directory, so the plugin is read from this folder as it stands and an edit reaches the next session. `claude plugin validate m3trik/claude` checks the plugin (`claude plugin validate m3trik` the marketplace). The hook scripts find the project through `CLAUDE_PROJECT_DIR`, never through their own location: a plugin's scripts live outside the project. A tool here is named `mcp__plugin_m3trik_<server>__<tool>`, 30 characters of prefix for `ops-apply` within Claude's 64, which is why an operation id is at most 34 (`Operation.ID_MAX`).

## What it replaced

The workspace's `.claude/agents/`, `.claude/skills/backlog/`, `.claude/hooks/` and the `hooks` block of `.claude/settings.json`. The workspace keeps what is its own: `BACKLOG.md`, `FUTURE.md`, `PROMPTS.md`, `receipts.json`, and in `settings.json` its `permissions` and the plugin's enablement.

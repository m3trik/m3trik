# The Claude Code plugin

The ecosystem's Claude Code machinery, versioned here instead of living only in the workspace's unversioned `.claude/`. Rules are not here: they are each repo's `AGENTS.md` and the packs, which every agent reads and every clone carries. **Setting it up, using it and fixing it: [AGENT_INSTRUCTIONS.md](../docs/design/AGENT_INSTRUCTIONS.md#set-up)** (install it at project scope, step 4).

| Part | In a session | What |
|:---|:---|:---|
| [`agents/reviewer.md`](agents/reviewer.md) | `m3trik:reviewer` | an independent review of one change |
| [`agents/sweep.md`](agents/sweep.md) | `m3trik:sweep` | read-only inventories across the repos |
| [`skills/backlog/`](skills/backlog/SKILL.md) | `/m3trik:backlog` | works `.claude/BACKLOG.md` as a gated pipeline |
| [`skills/prompts/`](skills/prompts/SKILL.md) | `/m3trik:prompts` | keeps each ask, agreed plan and open question in `.claude/PROMPTS.md` until it is answered or built and verified, and follows it up until then |
| [`skills/report/`](skills/report/SKILL.md) | `/m3trik:report` | the message that ends a turn of work: one screen, the outcome first, how the thing works, each decision made as a contrast, and last what is still open, each line under one of six statuses (needs you, running, not finished, not started, blocked, not verified) |
| `hooks/` | SessionStart, PreToolUse, PermissionRequest, PostToolUse, Stop | the backlog's grade, the session-safety guard, a record of each prompt and each turn's check ([below](#the-hooks)) |
| `.mcp.json` | `plugin:m3trik:ops`, `plugin:m3trik:ops-apply` | the operations' MCP servers: reads and plans, and only the tools that make changes; Maya, Blender and plain-Python calls run in this session's own instances, `api_search` / `api_describe` find any function and `python_exec` / `maya_python_exec` / `blender_python_exec` run code there |

## The hooks

`hooks.py`: stdlib Python run through `uv` with no shell, so on every OS. Each decision is logged.

- **Session start**: grades the project's backlog, counts the prompt ledger's open items and states the report's rule.
- **Before a shell command, or code handed to an exec tool**: reads it for the session-safety rule (a process ended by name, or by an id that is an application; an attach to a running Maya; real mouse or keyboard input while an application is open). The first two are refused, the agent told the way that needs nobody ([`stop_runs.py`](../scripts/stop_runs.py) ends a run's leftovers, never a windowed application); only real input is put to the person, and refused where prompts are switched off. It reads the call's text only, never a script it runs by name, and adds about half a second to a shell call (0.3 to 0.8 s, measured beside a running suite).
- **When a permission prompt is shown**, whatever raised it: notes the tool and the first words of the call in the log (`"event": "prompted"` in `~/.claude/plugins/data/m3trik-m3trik/critique/log.jsonl`), so one that comes often is found and ended where it starts. It answers nothing.
- **After an edit or a shell command**: notes what the turn changed and each check it ran. It is async, so no tool call waits on it.
- **At the end of a turn that changed files**: lints them, runs the static gates they reach ([`affected_gates.py`](../scripts/affected_gates.py)), plans their affected tests and runs a small plain-Python selection itself (never an application), then asks for one critique of what is left. The ask names the docs that describe what the change touched, as the gates' run found them ([`affected_docs.py`](../scripts/affected_docs.py)).
- **No critique** after a turn that ran its own affected tests and saw them pass after its last change (git says whether a shell command changed a file after it): it gets its lint and gates, and a word only when one fails. A docs-only turn gets its gates, and a word only when one fails or could not run.
- **A turn that wrote only through the shell** is asked nothing where git shows no file of a repo changed, and is pointed at the gates alone where only documents did, unless its own run reached them. Beside a write made through the shell a pass is partial, and the ask says so.
- **The report**: a turn that changed any file but a memory note and does not close as a report (`Still open`, or `Nothing open`) is asked for one. After a check, the block is given again only where the check changed it.
- **Lines sent back**: a `Needs you` line that is neither a step only the user can take nor a question a dialog left unanswered (a question goes to an option dialog, a test is the turn's own to run), and a line, under any status, that says work is not committed, merged, pushed or released when nobody asked for that step.

## Editing it

The marketplace is a local directory, so the plugin is read from this folder as it stands and an edit reaches the next session. `claude plugin validate m3trik/claude` checks the plugin (`claude plugin validate m3trik` the marketplace). The hook scripts find the project through `CLAUDE_PROJECT_DIR`, never through their own location: a plugin's scripts live outside the project. A tool here is named `mcp__plugin_m3trik_<server>__<tool>`, 30 characters of prefix for `ops-apply` within Claude's 64, which is why an operation id is at most 34 (`Operation.ID_MAX`).

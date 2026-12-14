# Context Budget — keeping Claude agent queries fast

The instructions and auto-memory make agent queries *better* only while they stay
small and in sync. Past a few silent size cliffs they make queries **worse**:
context the agent pays for on every query, or recall dropped without warning (a
`MEMORY.md` past its load cap is truncated tail-first, so the newest facts vanish
first). This page is the contract that prevents it;
[`check_context_budget.py`](../../scripts/check_context_budget.py) enforces it.

## Tier the context — never load a lower tier whole

| Tier | What | Rule |
|:---|:---|:---|
| **Always-on** | root + the relevant sub `AGENTS.md` (through its `CLAUDE.md` stub), the packs, `MEMORY.md` (index) | Bounded & lean. Paid on *every* query. |
| **On-demand** | memory topic files; the public API through `api.search` / `api.describe` | Pulled only when relevant; keep each one fact / one tool. |

**Any instruction that says "Read `<file>`" where the file is >~40 KB is a bug.**
The API is never a file to read: a search returns the few symbols asked for.

## Hard budgets (enforced — FAIL the build)

- `MEMORY.md` ≤ **24,400 bytes** (the harness load cap). Over → the index is silently truncated.
- Each `MEMORY.md` index entry ≤ **280 chars** (slug + link + one ≤200-char relevance hook).
- Every `memory/*.md` topic file has **exactly one** index link (no orphan, which nothing can recall, and no broken link) **or** one link from an indexed **hub** topic, a family index whose whole family costs `MEMORY.md` one entry. Hub links are checked too, one level deep.
- Each `AGENTS.md` ≤ **10,240 bytes**, measured as git stores it (LF), so a `core.autocrlf` checkout reads what CI reads.
- Root dispatch table matches `m3trik/workspace.json` (`sync_workspace.py`).
- Every relative markdown link in an `AGENTS.md` resolves (no broken nav).
- Every ecosystem-set package's `AGENTS.md` **Nav `Deps:`** line names each ecosystem package its `pyproject.toml` depends on (the hand-maintained line must not lag the declared dependency).
- The ecosystem set's source lines ≤ `line_budget` in `m3trik/workspace.json`: non-blank `.py` lines outside each repo's `tests/`. Enforced at release, not in the build (the guard's full run only warns): `push.ps1` gates each package it releases (`check_context_budget.py --line-budget <pkg>`), counting that package as the release would commit it and every other one as committed, so work in progress elsewhere never stops a release. Growth is a decision: the change that grows past the ceiling raises `line_budget` to the new count, with a CHANGELOG line naming the growth; a change that shrinks the code may lower it.

## Soft budgets (WARN — advisory, flag for cleanup)

- Sub-repo `AGENTS.md` > 6,144 bytes: trim, and move runbook and recipe content into `<subdir>/docs/`. The **root** `AGENTS.md` gets 8,192, since it carries the ecosystem-wide one-line rules and no runbook content (the long form is [`CODE_STANDARD.md`](CODE_STANDARD.md)); every sub file loaded beside it stays under 6,144, so the always-on pair stays lean.
- Topic file > 20,480 bytes: compress to durable lessons or split (one fact per file).

## The rules behind the numbers

1. **The memory index is a relevance router, not a knowledge store.** Each bullet
   is `[slug](file) — one hook answering "when would I need this?"`. Narrative
   chains (PRIMARY/SECONDARY, Phase-N, `→`, `=`) live in the *topic file*, never
   the index line. Truncation is tail-first, so keep broadly applicable
   `feedback` and `user` entries short and near the **top**.
2. **A `reference` memory reads as a timeless rule, not a dated event.** When work
   ships, extract the one gotcha that survives the fix and let `CHANGELOG`/`git`
   own the history. Retire DONE `project_*` files to `reference_*`. Name-prefix ==
   frontmatter `type`. One fact per file.
3. **Don't ship a control the agent can't afford to use.** "Search before
   writing a helper" is only real because `api.search` answers in under a
   second with just the matching symbols, read live so it is never stale.
4. **One SSoT for the package set.** [`m3trik/workspace.json`](../../workspace.json)
   is canonical (`check_api_surface.ECOSYSTEM_PACKAGES` and `push.ps1` read it).
   The root dispatch table and the CI clone/commit loops restate it and are
   CI-asserted equal (`sync_workspace.py --check`), never hand-maintained lists
   that drift.
5. **Protect the prompt cache.** It keys on a stable prefix. Keep `MEMORY.md`
   edits small (the index sits in that prefix).

## How to run it

```powershell
# Full check (repo + local auto-memory) — run before a release / when memory feels off
python m3trik/scripts/check_context_budget.py

# Repo-side only (what CI runs; no local memory dir)
python m3trik/scripts/check_context_budget.py --no-memory --no-runtime
```

## Maintenance cadence

- **Repo-side (automated):** the guard runs in m3trik's
  [`tests.yml`](../../.github/workflows/tests.yml) on every push to `main`, over
  the seven packages cloned as siblings at `dev`. A hard budget breach fails it.
- **Memory-side (local):** the auto-memory dir is local, so the cloud cannot check
  it. The **`ClaudeContextBudget`** Windows Scheduled Task runs the guard weekly
  through [`Invoke-ContextBudgetCheck.ps1`](../../scripts/Invoke-ContextBudgetCheck.ps1),
  logging to `%LOCALAPPDATA%\claude-context-budget.log` and raising a toast on a
  hard FAIL or when `MEMORY.md` is within 2 KB of its cap. The agent also keeps
  the `MEMORY.md` cap whenever it writes a memory (the cap is in the header).
- **Runtime API drift (local):** the same weekly task then runs
  [`Check-RuntimeSurface.ps1`](../../scripts/Check-RuntimeSurface.ps1), the half
  of the drift gate cloud CI cannot run (no Maya, Qt or Blender). It dumps every
  package's live surface (`ApiSurface.members`) from a fresh DCC instance the
  tooling launched, diffs it against a static read of the source
  (`verify_runtime_surface.py`), logs to `%LOCALAPPDATA%\claude-runtime-surface.log`
  and toasts on a `missing`-member FAIL. Cloud CI stays import-free (`--no-runtime`).
- **When a WARN shows up,** act before it becomes a FAIL: the WARN is the early
  warning.

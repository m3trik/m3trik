# Monorepo Instructions

Written in [`m3trik/agents/workspace.md`](workspace.md); the workspace root's `AGENTS.md` is its render (`sync_workspace.py`), never edited.

Before touching a sub-repo, read its `AGENTS.md`. The rules every repo shares are the packs (sources: [`m3trik/agents/packs/`](packs/)); this file adds the workspace's. Rationale and rarer rules: [`m3trik/docs/design/CODE_STANDARD.md`](../docs/design/CODE_STANDARD.md) — read a cited `§N` alone (`instructions.section`), all of it before a refactor, a new module or tool, or a public-API change. A rule change updates its pack or this file's source and CODE_STANDARD together, plus the [`m3trik/README.md`](../README.md) pitch where it describes the rule, then `python m3trik/scripts/sync_workspace.py`. Agent tooling (packs, operations, MCP, the plugin): [`AGENT_INSTRUCTIONS.md`](../docs/design/AGENT_INSTRUCTIONS.md).

## Dispatch

| Unit | Domain |
|:---|:---|
| [`pythontk/`](../../pythontk/AGENTS.md) | Core utils — DCC-agnostic, zero-dep |
| [`uitk/`](../../uitk/AGENTS.md) | Generic Qt UI library; no DCC/app logic |
| [`mayatk/`](../../mayatk/AGENTS.md) | Maya 2025+ host library; each tool's Maya API half |
| [`blendertk/`](../../blendertk/AGENTS.md) | Blender 5.1+ host library, mirrors mayatk; each tool's Blender API half |
| [`tentacle/`](../../tentacle/AGENTS.md) | The product: the launcher, every tool's panel and Slots class |
| [`unitytk/`](../../unitytk/AGENTS.md) | Unity integration |
| [`server/`](../../server/AGENTS.md) | Linux infra, zero-trust secrets |
| [`m3trik/`](../AGENTS.md) | Standards, agent tooling, releases |
| [`m3trik/scripts/`](../scripts/AGENTS.md) | Python maintenance scripts |
| [`comfyui/`](../../comfyui/AGENTS.md) | The desktop's ComfyUI: its install, workflow library and findings |
| [`extapps/`](../../extapps/AGENTS.md) | Standalone apps: each host-free app's engine, panel and Slots class |
| [`www/`](../../www/AGENTS.md) | Web |
| [`androidtk/`](../../androidtk/AGENTS.md) | Android device toolkit (satellite) |

## Ecosystem chain
`pythontk → uitk → {mayatk, blendertk} → tentacle`; also `pythontk → unitytk`, `uitk → extapps`. Reusable logic both hosts share is pythontk (generic Qt: uitk); tentacle holds only the launcher, the UIs and the Slots classes (§14). **Two products, never imported**: a tool with a host half, or that needs a DCC to run, is tentacle's; a host-free app (engine + panel + Slots) is extapps', on pythontk + uitk alone, opened by name from tentacle's menus (host behavior injected). A moved public name's row is `MOVED_NAMES` (alias: `ptk.Deprecation`); breaking changes cascade upward. `blendertk` mirrors `mayatk` by name + behavior (signature too where a shared panel calls it). **Release cascade** `pythontk uitk extapps mayatk blendertk tentacle unitytk` (`push.ps1`), the **ecosystem set** `ECOSYSTEM_PACKAGES`.
**Licenses**: pythontk MIT; mayatk MIT + Commons Clause; blendertk, tentacle GPL-3.0+; uitk, extapps, unitytk LGPL-3.0+. Code that runs in Blender stays GPL-compatible: never import mayatk there; unitytk's Unity package (`com.m3trik.unitytk/`) stays MIT (player builds).

## API surface — read live, never committed
`api.search` finds a public symbol, `api.describe` reads one. Delta since release, semver verdict, collisions: [`check_api_surface.py`](../scripts/check_api_surface.py) (`--check`, retirement windows, is the CI gate).

## Operations — run, don't script
`python -m pythontk ops list|search|describe|run|apply` (`maya.*`, `blender.*` in an instance the tooling owns, kept per MCP session; `--scene` opens a file): `run` plans, `apply` changes; MCP: the plugin's `ops`/`ops-apply`. A library function: `api.search`, then code in `<host>.python.exec`, never wrapped as an operation (Unity's C# too, through `unity.csharp.exec`). Declare only what code cannot reach: a host's exec and view (Unity's kernel adds its doctor, in C#) and the tooling's own, in `operations.py`.

## Release
Cascade packages: `m3trik/push.ps1` only — never plain `git push`; it owns the `Release X.Y.Z` commit, PR-gated merge, tag and GitHub Release, and a re-run finishes an aborted one. Everything else: standard git flow. Flags + receipts gate: [m3trik/AGENTS.md](../AGENTS.md).

## Session safety (DCC apps) — hard rule
The [principles](packs/principles.md) rule for the tooling (bridges: §15), made concrete: an instance the tooling owns is one whose PID and marker it logged, reused only after reloading changed code (Maya: the changed modules); `run_tests.py --reuse` and MCP sessions reuse only those (`ptk.SessionOperationHost`). **Forbidden**: attaching to, driving or sending code to an instance the tooling did not launch, through its command port, a raw socket or any other connection (mock-only tests aside): what answers there is a person's; real OS input (mouse, keys, focus) while any DCC you did not launch is open (list processes first; probe via Qt or the command API); closing a DCC whose PID your run did not log. Enforcement: [mayatk/AGENTS.md](../../mayatk/AGENTS.md).

## Workspace specifics
- **A tool's UI**: tentacle `ui/tools/<tool>.ui` + one Slots class `slots/tools/<tool>.py` (helpers `slots/tools/_<tool>/`) over its API in mayatk/blendertk; a bridge's window comes with its class (uitk's `ParamPanelSlots`), no `.ui`. Grandfathered: uitk widget module names (`.ui` headers).
- **Encapsulation**: gold standard mayatk `_core_utils`. Sole flat form: the wildcard `*_utils` roots' names, which stay (§4). Exempt: `m3trik/scripts`, exec-templates, `plugin_src/`, addon hooks, bootstrap (§4).
- **Host conventions**: Maya selection in, one undo chunk, option box; Blender operator undo/redo.
- **Export**: a lookdev aid composes over the authored value; it never duplicates, reassigns, renames or swaps what the exporter reads. Suspend steps and sidecars are a last resort: first ask whether what they undo should exist (§13).
- **Build sheets**: the format is declared once, in pythontk's templates ([rules](../../pythontk/pythontk/core_utils/engines/shots/manifest/AGENTS.md)); a reader restates it under test.
- **Export data**: what a delivery ships is declared once, in pythontk, and pinned ([rules](../../pythontk/pythontk/core_utils/engines/scene_export/AGENTS.md)); every export and import, a transfer's included, writes and reads a file the same way, and what a tool needs beyond it rides that tool's own document ([the transfer's](../../pythontk/pythontk/core_utils/handoff/AGENTS.md)). A change to either moves its version and names the goal it serves.
- **Scene conversion** (Maya to Blender and back): one pure mapping of the file, with [its rules](../../pythontk/pythontk/file_utils/ma_file/AGENTS.md) and [known issues](../../pythontk/docs/reference/formats/scene_conversion.md#known-issues).
- **Testing**: reproduce a bug in `tests/temp_tests/` (a run's start removes what sat there untouched unless its `.keep` names it, §10), the failing test in `tests/test_<module>.py`; the affected tests are `python m3trik/scripts/affected_tests.py <files> --run` (headless); full suites: full reviews and releases (§9).

## Conventions
- **Findings**: one a named blocker stops is logged `ready`. Before applying a reviewer's prescribed fix, grep the backlog for a `decision` entry on that code (the maintainer's call; reviewers never see it). Deferrals go to [`.claude/BACKLOG.md`](../../.claude/BACKLOG.md) (bar and TTL in its header; reviewed ideas: `.claude/FUTURE.md`); delete entries your work resolves; work it with `/m3trik:backlog`.
- **Checked, so stated once**: English only, test data too (`check_english_only.py`); every doc reachable from a hub ([`DOCS_STANDARD.md`](../docs/design/DOCS_STANDARD.md), `check_docs.py --workspace .`); one home per file lifetime: temp `ptk.TempArtifacts` (`large=True`: big; by hand too, `<its root>/<kind>/<run>`, never a drive's top or `/tmp`; cleared by `clean_temp.py`), cache `UserConfig.cache_dir()`, scene files the scene's `ptk.Workspace` (§10, `check_temp_artifacts.py`); size caps ([`CONTEXT_BUDGET.md`](../docs/design/CONTEXT_BUDGET.md)); layers and roles (`check_layers.py`); written once and host bindings (`check_dcc_twins.py`); idioms a library function owns (`check_idioms.py`); saved names (`check_saved_names.py`); instructions, packs and operation catalogs (`sync_workspace.py --check`); README diagrams (`generate_readme_diagrams.py`); embedded passages and package tables (`sync_doc_blocks.py`); help cards (`sync_tool_help.py`).
- **Subagents**: sweeps and first-pass reviews on Sonnet (`m3trik:sweep`; `m3trik:reviewer` with `model: sonnet`), Opus verifying only the credible findings; judgment and code changes on Opus; each release-sized change gets a fresh `reviewer`, briefed with the diff, not your conclusions; re-verify a subagent's S1 before acting on it; agents sharing a tree keep every module importable between edits (§10).

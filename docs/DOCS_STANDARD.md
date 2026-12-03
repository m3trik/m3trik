# Docs standard — monorepo markdown organization

How markdown is organized, wired, and kept from drifting across every repo in `_scripts/`. Machine-enforced by `m3trik/scripts/check_docs.py`; policy lives here so the sweep's rules have a written rationale.

**Nav**: [← m3trik](../AGENTS.md) · [Code standard](CODE_STANDARD.md) · [Context budget](CONTEXT_BUDGET.md) · [uitk DOCMAP tier](../../uitk/docs/MAINTAINING.md)

## Two tiers

| Tier | Applies to | Contract |
|:--|:--|:--|
| **Hub-wired** | every repo | The reachability contract below — no ledger, no ceremony. |
| **DOCMAP-ledgered** | repos with a rich hand-written doc suite (currently **uitk**) | Hub-wired **plus** a `docs/DOCMAP.md` ledger: per-doc status, module→doc coverage map, task backlog. Contract: [uitk/docs/MAINTAINING.md](../../uitk/docs/MAINTAINING.md). Adopt for a repo when its hand-written docs grow past ~5 files with real completion/verification work outstanding. |

## Per-repo shape

- **`AGENTS.md`** — the agent front door (`CLAUDE.md` beside it is a one-line stub importing it). Small, stable, high-signal; sizes capped by [CONTEXT_BUDGET.md](CONTEXT_BUDGET.md). Its `**Nav**:` line links the repo's other front doors (including `docs/README.md` where one exists). Never log work history here.
- **`README.md` / `docs/README.md`** — the human front door. Ecosystem packages point `pyproject.toml → readme` at `docs/README.md` (GitHub also renders it when no root README exists); uitk keeps both, the same page in each. extapps' front page is its root `README.md`, which its `readme` names, and its `docs/README.md` is the usage guide. Front doors are pitches with pointers — depth belongs in topic docs; what a pitch holds and how it is written is [Writing](#writing--each-doc-has-one-reader-and-one-job).
- **`CHANGELOG.md`** — the *only* home for work history. Entries describe the tree as it was when they landed, so their links rot by design and are **exempt from link checks** — never retro-edit history to fix a link.
- **`docs/*.md`** — topic docs, each reachable from a hub.
- **Co-located docs** (a format spec or tuning guide next to the code that consumes it) are encouraged — but link them from the repo's docs hub so they're discoverable. A directory-level `README.md` is self-describing in place and exempt.
- **`archive/` dirs** (and the workspace `.archive/`) — parked-by-design content: excluded from all sweeps, often deliberately untracked. Annotate any tracked-doc link into an archive with *"(local archive — untracked)"* so GitHub readers know why it 404s.

## The reachability contract (workspace sweep)

`python m3trik/scripts/check_docs.py --workspace .` (from `_scripts/`) must exit 0:

- **links** — every relative link and `#anchor` in a hand-written doc resolves (GitHub slug rules, case-sensitive).
- **orphans** — every hand-written `.md` has ≥1 inbound link from somewhere in the workspace. Exempt: `README.md` / `AGENTS.md` / `CLAUDE.md` / `CHANGELOG.md` / `DOCMAP.md` anywhere, `.github/**`, license files. An unreachable doc is invisible doc-rot: **wire it into a hub, or archive/remove it** — the sweep will not let it linger silently.
- **tracked** (WARN) — a doc that others link to but git doesn't track will 404 on GitHub.
- **empty** (WARN) — near-empty files are either stubs to fill or clutter to remove.
- **docmaps** — any repo shipping `docs/DOCMAP.md` also gets the full ledger suite.

Companions: `check_doc_line_refs.py` (`.py#L<line>` drift — run per repo, on demand or in a repo's CI) and `check_context_budget.py` (instruction-surface size caps). The workspace docs sweep and the context-budget guard both run in the weekly `ClaudeContextBudget` task.

## Generated markdown — fix the generator, never the output

These are emitted by tooling; the sweep never lints them (but links *from* them still count toward reachability):

| File(s) | Generator |
|:--|:--|
| `tentacle/docs/PARITY_SURFACE.md` | `m3trik/scripts/compare_panel_surface.py --all --write` |
| `tentacle/docs/PARITY_AUDIT.md` | `m3trik/scripts/generate_parity_audit.py` |
| `m3trik/docs/workspace_repo_inventory.md` | `m3trik/scripts/generate_workspace_inventory.py` |
| `server/docs/README.md` | `server/tests/run-tests.ps1 -UpdateReadme` (templates: `ReadmeTemplates.ps1`) |
| `<!-- diagram:<name> -->` blocks in any README; `m3trik/docs/diagrams/*.svg` | `m3trik/scripts/generate_readme_diagrams.py` (`--check` in CI) |
| `<!-- help:<tool> -->` blocks in a tool guide; `<!-- help:index -->` in a repo's `docs/tools/README.md` (every tool by category, from the package's `CATEGORIES`: the one tool list, so no README keeps another) | `m3trik/scripts/sync_tool_help.py`, from each panel's `HELP_SPEC` (`--check` in CI) |

**Diagrams.** A README picture of how parts relate is a generated diagram: place a `<!-- diagram:<name> -->` marker pair and run the generator, which draws it from the declared facts (the ecosystem from `workspace.json` and the pyprojects, a flow from its `FLOWS`) as light and dark SVGs. Never Mermaid or a hand-drawn image in a README that ships to PyPI: PyPI shows Mermaid as code, and a drawing drifts. Mermaid stays fine in a doc only GitHub renders.

Vendored trees are never linted: `comfyui/app/**` (upstream ComfyUI + node packs), `www/www/assets/**` (third-party viewer libs + licenses).

## Writing — each doc has one reader and one job

The sections above keep docs wired; this one keeps them worth reading. An entry that states the obvious, or describes a tool its author did not understand, costs the codebase more credibility than a missing entry does: a reader who catches one such line discounts the rest. The rules an agent loads when it touches a doc are the [`docs` pack](../agents/packs/docs.md); this is their long form.

### What each kind is for

| Kind | Its reader | Its job | Not its job |
|:--|:--|:--|:--|
| **Front-page README** (a package's `docs/README.md`, a product's `README.md`; also its PyPI page) | a peer judging the work, a recruiter for a pipeline or technical-art role, and someone adopting it in their own workflow | say what it is in a sentence; sell its design choices and novel solutions, each by the better product it makes; get an adopter installed and on to the right guide | an inventory of modules, anything neither interesting nor important, contributor rules |
| **The profile README** (`m3trik/README.md`) | someone judging the codebase as a whole | the design and architecture as benefits, each with one fact a reader can check; a tool appears only where it tells that story | a tour of tools: each belongs in its own repo's README |
| **Tool guide** (`docs/tools/<tool>.md`, in its panel's repo) | a person using the tool | what it does, a GIF of it at work, its panel's help (generated, never retyped), what sets it apart, links | a control (its tooltip says it), behavior in depth (the docstrings), a format's keys (its spec), the code's layout |
| **Reference or format spec** (co-located, or `docs/`) | someone writing the format by hand, or integrating against it | complete and exact: every key, its type and default, an example that runs | persuasion |
| **Package map** (a subpackage's `README.md`, a README's Packages table) | a developer finding where something lives | one row per part, naming what is in it | a description that repeats the row's name |
| **`CHANGELOG.md`** | a user upgrading | what changed for them | how the work went |
| **`AGENTS.md`, packs** | an agent about to edit | rules it can act on | rationale ([CODE_STANDARD](CODE_STANDARD.md)), history |
| **Design note** | the maintainer deciding | the options weighed, a recommendation, the decision | a place on the front page: it is linked from its tool's guide or the README's Links |

### A tool guide shares its panel's help

The panel is the source. Its help card is `HELP_SPEC` on its Slots class (`TooltipFormat.fmt`'s keywords, a literal), and each control's tooltip says what that control does. The guide restates neither: `sync_tool_help.py` writes the card into it between `<!-- help:<tool> -->` markers, and its `--check` fails where the two differ, where a card passes 150 words (a glance) or is no literal, where a `DOCS_URL` names no file in the workspace, and where a guide leaves the template (its title, its block, 150 lines). The guide adds only what a page can show and a card cannot:

```
# <the card's title>
![<the tool at work>](images/<tool>.gif)      recorded by record_demos.py
<!-- help:<tool> -->  ...  <!-- /help -->     generated: what it is, the steps, its notes
## What sets it apart                         three to five points, ranked
## Reference                                  the engine (api.describe), a format's spec, related tools
```

What a guide used to hold goes where it is read and cannot drift: behavior in depth into the engine's docstrings (`api.describe`, `help()`), a format's or a scene record's keys into a spec beside the code that reads it.

### Understand it first

An entry is written from the tool, never from its name or from the entry it replaces.

1. **State the concept first.** Before any prose, write three to five sentences: who the tool is for, the work it replaces, what it does at each stage of its pipeline, and which part of its design is the centerpiece. Take it from the concept of record: the maintainer's own statement, at the head of the topic's design note (in the workspace, "What it is" in `.claude/<topic>_design.md`). Where there is none, draft it. For a pitch (a front-page README, the profile README, a showcase or demo page), ask the maintainer to confirm or correct the draft before writing. For a guide or a reference, write from the draft and put it at the head of the reply that hands the doc over, where the maintainer can correct it. A confirmed concept is recorded in the design note. A guide says what a tool does and never why it exists, so a page written from guides alone comes out as a feature list. *The showcase page was written that way twice: it said the Shot Manifest "makes a shot per step" where its concept is setup automated on a scene's existing assets and QA of the scene against the sheet, and it gave the behavior system, the pipeline's centerpiece, one closing line.*
2. **Read before describing.** First what holds the design: the topic's design note, its format's spec and the rules beside its code (`AGENTS.md`). Then the tool's guide, its public class's docstring, the names of its tests (they list the hard cases), its CHANGELOG entries (they record what was hard to get right) and, for a panel, its help text. Then one real run, or the output of one.
3. **Name the problem it solves that a stock tool does not, and say it in the entry.** If that does not fit in one sentence, the entry is not ready: keep reading, or leave the tool out. An entry says what the tool is, why it is needed and what makes it novel, and the work as it is without the tool comes before what the tool does.
4. **Put every sentence to the swap test.** Would it be as true of the host's built-in, or of any tool of the kind? Then it is table stakes, and it goes. *An instancer that "matches duplicates by geometry, whatever their rotation or name" is every instancer. This one takes a single combined mesh, sorts its shells back into the repeated assemblies they came from, and instances those: that is the entry.*
5. **Sell the design choice by what it buys.** What sets a tool apart is nearly always a decision: what was chosen, over what, and what the user gets for it. That is the entry. *Smart Bake records what it changed in the scene itself, not beside it, so a bake is undone after the scene was saved, closed and reopened.* The elegant solution is the one worth showing: one mechanism that removes a whole class of problem, where the obvious design would have patched each case. A choice whose consequence no reader would feel is internals, and it stays out.
6. **The outcome, then one checkable specific.** What the user gets, then the detail that makes it believable: a case it handles, a rule a test holds, a number someone measured.
7. **Be picky: the page is short on purpose.** There is far more here than a page can hold, so space goes only to what is interesting or important to those three readers, and each sentence must earn its place against the ones it displaces. A highlights list is a ranking: ordered by what a reader would be most impressed or helped by, ended where the entries stop being unusual, and never holding what a competent user could write in ten lines. What an adopter needs but nobody admires (the package map, optional dependencies, format specs) is kept brief, folded away or linked.
8. **Verify every claim against the code as it is written**: names, defaults, menu paths, counts, what CI runs. A convention in an `AGENTS.md` states a target, not behavior: describe what the code does. An example runs as written (`ptk.DocAudit` holds its attribute chains and keyword arguments to the live API).
9. **Write in the reader's words.** A user's page names what they see and do. An internal class or module is named as something to call or as a link's target, never as the explanation.

### What makes a doc read as unconsidered

Each of these has appeared in a README here, and each has a fix.

| Tell | Example | Fix |
|:--|:--|:--|
| A feature list with no need | "Assess holds the scene to it and says what is off; Build makes a shot per step", with no word on the work it replaces or what the sheet is to the scene | the concept first: who it is for and the work it replaces, then what it does |
| Table stakes sold as a feature | "matched by geometry signature" | the swap test |
| A mechanism with no consequence | "AST enumerates the classes, then each module is imported" | say what the choice buys the user, or cut it |
| A design choice left unsaid | "bakes whatever drives the animation down to keys, reversibly", with no word on what makes a bake reversible after a save | name the choice and what it buys |
| An inventory posing as highlights | ten bullets of equal weight under "More highlights" | rank, cut, point at the map |
| Space spent on the unremarkable | a tour that opens on a logging mixin, ahead of the engines; a sixteen-row package table above the tools | lead with what impresses; fold the rest away or cut it |
| Trivia in a prominent place | `remap(50, ...)  # 0.5` in a tour; an installer `.bat` under Install | cut it, or move it to a reference |
| A row that restates its name | "`cam_utils`: camera utilities" | name what is in it |
| Internal names as the explanation | "built on `HandoffBridge`, with a per-mode `Deliverer` strategy" | describe the behavior; link the class once |
| A count that disagrees with itself | 50 panels in the intro, 49 in the table, 48 of them "shared" | state a count once, where the page lists what it counts; elsewhere round it or drop it |
| A placeholder | `_TBD_` in a Docs column | write it, or leave the cell empty |
| The account's name for the codebase | "every m3trik repo", "the m3trik pipeline" | "the ecosystem" or "the workspace"; `m3trik` names the account's repo, its URLs and the identifiers that carry it |
| One word spelled two ways | "colour" in a guide whose panel says `color` | American spelling in everything a person reads; a published identifier keeps the spelling it shipped with |
| Contributor rules in a user's doc | "consult it before renaming a public symbol" | `AGENTS.md` |
| A plan presented beside features | a design note for an unbuilt mode, linked above the tour | the Links list, labeled as a design note |
| Filler voice | "seamlessly", "powerful", "robust", "just works", "a curated subset", "rounds out"; parentheses inside parentheses; a dash in every sentence | a plain statement of fact, one idea to a sentence |

### Before it ships

Hold the page to its job in the table above, and ask of each paragraph which of its readers it is for, and whether they would miss it. Then run the sweep (`check_docs.py --workspace .`).

## Adding a new doc — decision path

1. **Does an existing doc own the topic?** Extend it — don't fragment.
2. **Where does it live?** Next to the code it describes (co-located) if it's a spec the code consumes; `docs/` if it's narrative.
3. **Wire it**: link it from the repo's docs hub (or AGENTS.md if agent-facing). The sweep fails on unreachable docs.
4. **DOCMAP repos**: also add a ledger row + coverage entry (the sweep fails on unledgered files).
5. Run the workspace sweep before finishing.

## What NOT to do

- Don't log work history anywhere but `CHANGELOG.md` (instruction files are cache-loaded every session — churn kills caching).
- Don't duplicate content across repos or docs — link to the owner. Sanctioned duplication only via sync blocks (uitk tier) or documented vendored copies.
- Don't hand-edit generated files.
- Don't leave one-shot reports (audits, migration plans) in the tree after they're acted on — fold conclusions into the owning docs/CHANGELOG and park the report in an archive.

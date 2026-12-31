# Docs standard

How every doc in the ecosystem is typed, written and kept true. Each rule's one line is in the [docs pack](../../agents/packs/docs.md), which an agent loads when it writes a doc. This page holds what that line points to: the kinds of doc and their homes, each kind's skeleton, the reason and an example for each rule, and the check that holds it. Each section reads alone (`instructions.section`).

## 1. Kinds and homes

Every hand-written doc is one kind, and where it lives names its kind: nothing is tagged and nothing is looked up. A kind is declared once, in this table: its reader, its home and its cap. Its skeleton is in its family's section, the first code block after its name in bold, where the docs check reads its `##` headings (§9). A new doc is one of these kinds and lives in its home, or it is not written; extend the doc that owns the topic first.

| Kind | Family | Home | Reader | Cap |
|:--|:--|:--|:--|:--|
| Profile page | front page (§3) | `m3trik/README.md` | a peer or hiring reader judging the codebase's design | 1,000 words shown |
| Product page | front page (§3) | a product's front page | an artist or TD deciding whether to install it | 1,000 words shown |
| Library page | front page (§3) | a library's front page | a TD building on the package | 1,000 words shown |
| Private repo page | front page (§3) | an unpublished repo's front page | the maintainer running it | 1,000 words shown |
| Shipped folder's page | front page (§3) | `unitytk/com.m3trik.unitytk/README.md`, `**/substance_rpc/README.md`, `m3trik/claude/README.md`, `m3trik/release_runner/README.md`, `server/plugins/*/README.md` | the person installing it into that application, or using the repo it is published to | 1,000 words shown |
| Package manual | guide (§4) | `**/Documentation~/` | the person using a shipped folder inside its application | |
| Showcase | front page (§3) | `m3trik/docs/TOOL_DEMOS.md` | someone judging what the tools do | 1,000 words shown |
| Tool page | guide (§4) | `docs/tools/<tool>.md`, in its panel's repo | a person using the tool | 1,000 words shown |
| User guide | guide (§4) | `docs/USER_GUIDE.md` | a person installing and using the repo | |
| Walkthrough, recipes | guide (§4) | `docs/EXAMPLES.md`, `docs/COOKBOOK.md`, beside the user guide | a person learning by doing | |
| Runbook | guide (§4) | `docs/runbooks/<task>.md`; a tests folder's `tests/**/README.md` | someone carrying out one operation | |
| Feature reference | reference (§5) | `docs/reference/<topic>.md`; a service's, `server/docs/reference/services/<service>.md`; a profile its tools read as data, beside them: `server/server/scripts/audio_tools/taste.md` | someone looking up what a part is for | |
| Format spec | reference (§5) | `docs/reference/formats/<format>.md` | someone writing or reading the format | |
| Tool list | reference (§5) | `docs/tools/README.md`, generated | someone finding a tool | |
| Standard | design (§6) | `m3trik/docs/design/` | a contributor asking why a rule holds | |
| Architecture of record | design (§6) | `docs/design/<name>.md` | a contributor finding where code goes | |
| Design note | design (§6) | private (`.claude/<topic>_design.md`); never in the public tree | the maintainer deciding | |
| Changelog | record (§7) | `CHANGELOG.md` | a user upgrading | |
| Generated report | record (§7) | where its generator writes it (§8) | whoever its generator serves | |
| Findings | record (§7) | `docs/findings/<topic>.md` | whoever is about to try a model, a tool or a setting | |
| Status page | record (§7) | `server/docs/KNOWN_ISSUES.md` | the maintainer: what is open on the machine it runs | |
| Instructions | instructions (§7) | `AGENTS.md` beside the code it governs, with its `CLAUDE.md` stub; packs (`.agents/`, `.claude/`, `m3trik/agents/`, `pythontk/pythontk/core_utils/agent_instructions/starter/`); skills and agents (`SKILL.md`, `SOUL.md`, `m3trik/claude/`, `m3trik/claude-challenge/`) | an agent about to edit | [CONTEXT_BUDGET](CONTEXT_BUDGET.md) |

A repo's front page is the file its `pyproject` names as `readme`, so GitHub and PyPI show one page; a repo with no `pyproject` keeps `README.md` or `docs/README.md`, one of them. Its kind is its repo's role, as `workspace.json` declares the unit: a product (`role: product`), an unpublished repo (`release: none`), else a library. A home's code spans are what the docs check reads (§9): `<name>` stands for one file or folder name (in capitals, a name in capitals), `**` for any depth, a trailing `/` for anything below; a span with no `/` is a file name in any folder, and one that starts with a repo's name is the workspace's path. Words shown are what a reader sees without clicking: prose, tables and code examples count; section headings, badges, diagrams and folded sections do not. A cap is a ceiling, never a target.

Every repo has the same folders, so a location always names its kind:

```
README.md            the front page, or docs/README.md where pyproject names it
CHANGELOG.md  AGENTS.md
docs/
  USER_GUIDE.md      the user guide; a walkthrough or recipes beside it
  tools/             tool pages; README.md is the generated tool list
  reference/         feature references, generated reports
    formats/         format specs
  design/            standards, the architecture of record
  runbooks/          setup, backups, releases
  images/            GIFs, screenshots
```

A file cited by its name (the one-per-repo files, the standards) is in capitals; any other file inside a folder is lowercase_snake. A folder with nothing in it is not made.

**Docs live in `docs/`, apart from the code, as tests live in `tests/`.** A reader finds every doc in one place, and a source folder holds only code. Four kinds stay where they are, each for its reason: instructions beside the code they govern, since an agent loads them by location; the `README.md` of a folder that ships whole into another application (the shipped folder's page: the Unity package, a Painter plugin, the Claude Code plugin), its manual where that application reads one (Unity: `Documentation~`), the README linking each page; a tests folder's `README.md`; and license files, which ship with what they license. Vendored trees (`comfyui/app`, `www/www/assets`) and `archive/` folders hold no docs of the ecosystem's.

## 2. Every doc

**The shared skeleton**, where its kind's sets no other: a title in the reader's words; one sentence saying what the page is; the body its kind sets; links last. Nothing goes above the first sentence but badges and a picture.

- **One reader, one job.** A page that serves two readers serves neither: a user skims past a contributor's rule, and the contributor never finds it there. What serves another reader moves to that reader's kind and is linked.
- **One topic, one source.** A topic told on two pages drifts into two stories, and a reader who catches one stale page trusts neither. A fact is written once, on the page that owns its topic. Another page links to it by name or, where its reader needs the passage in place (the quick start, on the front page and in the user guide), embeds it from the owner (§8). A generated block is never edited: its source is.
- **The concept first.** A page written from guides alone comes out as a feature list, since a guide says what a tool does and never why it exists. Before any prose, state in three to five sentences who it is for, the work it replaces, what it does at each stage and which part of its design is the centerpiece. Take it from the concept of record, the opening of its design note; with none, draft it. A pitch's concept (§3) is confirmed by the maintainer before writing; any other page is written from the draft, which heads the reply that hands the page over, where it can be corrected.
- **Understand before describing.** An entry is written from the tool, never from its name or the entry it replaces. Read what holds the design first (its design note, its format's spec, the rules beside its code), then its guide, its class docstring, its test names (they list the hard cases), its CHANGELOG entries (they record what was hard to get right) and its panel's help; then one real run, or its output. Each sentence passes the swap test: one as true of the host's built-in, or of any tool of its kind, is cut. *An instancer that "matches duplicates by geometry, whatever their rotation or name" is every instancer. This one takes a single combined mesh, sorts its shells back into the repeated assemblies they came from, and instances those: that is the entry.*
- **Verify as you write.** Every name, default, menu path and count against the code; a convention in an `AGENTS.md` is a target, not behavior. A count is stated once, where the page lists what it counts. Examples run as written. A doc covers what its tool expects and what it does with that; a claim about other input is cut, not qualified.
- **The present only.** History is the CHANGELOG's, a plan a design note's, a contributor's rule its `AGENTS.md`'s. History in a page rots the moment the code moves, and a plan beside a feature reads as one.
- **Plain words.** One idea a sentence. No placeholder (`TBD`), no filler ("seamless", "powerful", "robust", "just works"), no parentheses inside parentheses, no dash in every sentence. American spelling in everything a person reads; a published identifier keeps the spelling it shipped with. The codebase is "the ecosystem" or "the workspace": `m3trik` is the account, and names only its repo, its URLs and the identifiers that carry it.
- **Links last, each with its reason.** A link at the top sends the reader away before the page has done its job. Each link says what the reader finds there, so they choose without opening it.

What makes a doc read as unconsidered, and the fix:

| Tell | Example | Fix |
|:--|:--|:--|
| A feature list with no need | "Assess holds the scene to it and says what is off", with no word on the work it replaces | the concept first |
| Table stakes sold as a feature | "matched by geometry signature" | the swap test |
| A mechanism with no consequence | "AST enumerates the classes, then each module is imported" | say what it buys the user, or cut it |
| A design choice left unsaid | "bakes whatever drives the animation down to keys, reversibly", with no word on how | name the choice and what it buys |
| An inventory posing as highlights | ten bullets of equal weight under "More highlights" | rank, cut, link the full list |
| A row that restates its name | "`cam_utils`: camera utilities" | name what is in it |
| Internal names as the explanation | "built on `HandoffBridge`, with a per-mode `Deliverer` strategy" | describe the behavior; link the class once |
| A count that disagrees with itself | 50 panels in the intro, 49 in the table | state it once, where the page lists it |
| Contributor rules in a user's page | "consult it before renaming a public symbol" | `AGENTS.md` |
| A plan beside the features | a design note for an unbuilt mode, linked above the tour | a design note, private until built |

## 3. Front pages

For selling: a reader decides here, in a minute, whether to read on. The profile page sells the codebase's design decisions; a repo page sells the problems it solves and what it can do, led by a strong about, with a design decision named where it is why a capability works.

- **Sell the choice by what it buys.** What sets a thing apart is nearly always a decision: what was chosen, over what, and what the user gets for it. *Smart Bake records what it changed in the scene itself, not beside it, so a bake is undone after the scene was saved, closed and reopened.* Then one fact a reader can check: a case it handles, a rule a test holds, a measured number. Entries are ranked and end where they stop being unusual; a choice whose consequence no reader would feel is internals.
- **The fewest words that carry it.** Attention is short, and a shorter line often says it more clearly: no line is kept for a count or a phrase that only sounds substantial. A skimming reader sees only the bold leads, so each lead reads alone and its body is one line of what it buys, never a first sentence spent on the usual alternative. Nothing is said twice on the page, a graph's cards included, and a badge's number is not restated.
- **Links absolute**, since the page is also the PyPI page; the Tests badge's link alone is relative, as `ptk.StatusBadge` writes it.
- **No tool GIF**: a tool's clip is on its tool page. A product's own gesture is the one exception. A picture of how parts relate is a generated diagram (§8).
- **The maintainer in the loop.** A pitch speaks for the maintainer. A note fixes the line it names; a whole-page pass, a removed section or a new skeleton waits for their word, one page at a time, seen before it reaches main.

**Profile page** (`m3trik/README.md`): what the codebase is, as decisions.

```
**<what the codebase is, in one sentence>.**   its hosts and targets; no license word
<diagram>             the ecosystem map, generated, with its one-line caption
<the shape>           one paragraph: the shape every unit shares, and the frame: each decision
                      chosen over the usual alternative
## <Group>: <claim>   three to five groups, each heading stating its claim
- **<the choice>.**   what it buys, the usual alternative where one exists, then the fact or check
                      that holds it; ranked; ends where entries stop being unusual
## Read on            the showcase, the code standard, the architecture of record: each with its reason
<banner>
```

Not here: a values list (the claim headings carry the values), licenses, a repo tour, a tool tour, the author's contact.

**Product page** (tentacle, extapps): what it puts in reach, and how to start.

```
<badges>
# <Name>
**<what it is>.**     then what it puts in reach: one paragraph, no mechanics a user of the host knows
<the product at work> one GIF of the product's own gesture
## What you get       the product as a whole, in a few lines: its tools are one link to the generated
                      list, never named here one by one
## The apps           where each part is itself a solution: in place of What you get (below)
## Install            the quick start, embedded from the user guide
## Install and run    Install, for a product of apps
## Using it           the product's own map, no lesson in the host's conventions
## Links              the user guide (with what it covers), contributing, the changelog
<diagram>             the ecosystem map, generated
## License
```

Where each part is itself a solution (extapps' apps), `## The apps`, one line each (name, command, what it does) under a heading per kind, takes the place of What you get and Using it, and Install is `## Install and run`. Not here: an architecture section, updating, settings, customizing, troubleshooting (the user guide's), a tool tour.

**Library page** (pythontk, uitk, mayatk, blendertk, unitytk): what the package is, and its breadth.

```
<badges>
# <name>
**<what it is, plainly>.**  one sentence: what it is and what it is for
<about, prose>             every domain it covers named; the highlighted workflows each told whole,
                           their guides linked; the behaviors it adds that the host's API lacks;
                           what it underlies; a closing line: its twin, the host's API, the versions
## For any Python tool      pythontk's alone (below)
## What's in it            a row per subpackage: what it holds, its tools' guides linked
## Install                  the user guide's quick start, embedded
## For scripts and agents   the root names; the API over MCP in one sentence; the setup commands
## Examples                 optional: a line each, linking the page that holds its code
## Links                    the user guide, the feature index where one exists, the twin, contributing
<diagram>                   the ecosystem map, generated
## License
```

Not here: code (each tool's page holds it), a tour, a highlights list. A library names no package built on it; a host is named as what it runs in. pythontk's page adds `## For any Python tool`, one paragraph of general building blocks, after its about.

**Private repo page** (server, comfyui, www, androidtk): what it runs, and where its runbooks are. The server's is also its live status page: the daily run writes its marker blocks, and the working facts around them (its layout, cron, commands, security) stay on it, so the docs check does not read it (§8).

```
# <Name>
**<what it runs, and for whom>.**
<what it is>     one paragraph: its parts and where they run
## Runbooks      one line each: the task, linked
## Links
```

**Showcase** (`m3trik/docs/TOOL_DEMOS.md`): one job followed through the tools. The concept of record first; then for each tool the work without it, what it does, and its clip. A subset is labeled a subset.

## 4. Guides

For someone doing a job: tasks in the order a user meets them, each task whole, steps that run as written. A tutorial is a guide.

**Tool page** (`docs/tools/<tool>.md`): a tool's one page, beside its panel. The panel is the source: its help card is `HELP_SPEC` on its Slots class, and each control's tooltip says what that control does. The page restates neither; it adds what a page can show and a card cannot.

```
# <the card's title>
![<the tool at work>](...)          the GIF (record_demos.py), else its panel's picture (demos/panels.py)
<!-- help:<tool> -->                the card, generated from HELP_SPEC
## What sets it apart               three to five, ranked
## How it behaves                   what a user must trust, a few lines a topic
## Scripting                        one example that runs; api.describe for the rest
## Links                            the format's spec, the tools before and after it
```

Not here: a control (its tooltip), a format's keys (its spec), behavior in depth (the engine's docstrings, read with `api.describe`), a second page about the same tool.

**User guide** (`docs/USER_GUIDE.md`): one per repo that needs one. It owns the quick start the front page embeds.

```
# <Name> user guide
<one sentence>         what this page covers
## Quick start         the embed's source: install, then the first thing to do
## <a task>            each task a user meets, in that order, each whole: updating and removing,
                       settings, customizing, when something goes wrong, where the repo has them
## Links
```

A walkthrough (`EXAMPLES.md`) or recipes (`COOKBOOK.md`) sit beside it, held to the same rules; no other page does.

**Runbook** (`docs/runbooks/<task>.md`, or a tests folder's `README.md`): one operation, start to finish.

```
# <The task>
<one sentence>         when you need it
## Before you start    what it needs: access, tools
## Steps               numbered; each runs as written
## Check it worked     the one thing to look at
## Undo                where it can be undone
## Links
```

## 5. Reference

For someone looking a fact up: complete and exact, no persuasion.

**Feature reference** (`docs/reference/<topic>.md`): what each part of a library is for, its conventions, and how parts combine, written by hand. Never a copied signature, parameter list or docstring: `api.describe` and `help()` give those, and a copy drifts (a hand-copied API reference listed a parameter the code had removed). A feature index (`docs/reference/features.md`) names every feature by what it buys, each linked to the page that explains it.

**Format spec** (`docs/reference/formats/<format>.md`): its key tables come from the format's declaration, generated where a generator reads it (`ptk.SceneRecords`), else restated and held to it by a test (a build sheet's templates). A format of several records gives each record's keys a section of its own, after Keys or in its place.

```
# <The format>
<one sentence>         who writes it, who reads it
## The rule            what holds for every file
## Keys                generated from the declaration: key, type, default, meaning
## <a record>          a format of several records: one record's keys
## Example             one file that validates
## Versions            what each version changed for a reader
## Links               the code that reads it, the tools that write it
```

**Package map**: each subpackage's `__init__.py` docstring is its map, its first paragraph what the subpackage holds and its body the parts. A front page's table of subpackages is generated from those first paragraphs (§8), a page they name by its title linked. A package folder holds no `README.md` of its own.

**Tool list** (`docs/tools/README.md`): generated, every tool under its category (§8). The API is never a file: `api.search` finds a name, `api.describe` reads one.

## 6. Design

For someone asking why, and the maintainer deciding.

- **Standard** (`m3trik/docs/design/`): numbered sections (`## N.`), so a rule's `§N` resolves and one section reads alone. A section holds a rule's reason, its example and what holds it; the rule's one line is its pack's.
- **Architecture of record** (`docs/design/<name>.md`): what is built, its parts and their roles, where code goes, and the decisions behind it. It describes what is, never a plan.
- **Design note** (private, `.claude/<topic>_design.md`): the concept in the maintainer's words, the requirements, the options weighed, the decision, the plan. Once built, its conclusions fold into the docs a reader uses, and it is archived. No plan sits in the public tree.

## 7. Records and instructions

- **Changelog** (`CHANGELOG.md`): what changed for a user upgrading, never how the work went. An entry describes the tree as it was when it landed, so its links rot by design: changelogs are exempt from the link check, and an entry is never edited to fix one.
- **Generated report** (`docs/reference/`): fix its generator, never the output.
- **Status page** (`server/docs/KNOWN_ISSUES.md`): what is open, each item with its next step and whose it is; a closed item keeps one line under Done, its detail in the CHANGELOG.
- **A one-shot report** (an audit, a migration plan) leaves the tree once acted on: its conclusions fold into the docs that own them or the CHANGELOG, and the report goes to an archive.
- **Instructions**: their rules are [CONTEXT_BUDGET](CONTEXT_BUDGET.md)'s (sizes) and [AGENT_INSTRUCTIONS](AGENT_INSTRUCTIONS.md)'s (layout, packs, hooks).

**Findings** (`docs/findings/<topic>.md`): what was tried for each job, what won and what failed, where the tools are others' and keep moving (models, node packs, remeshers). One entry a method, so a dead end is met before it is walked again. The verdict is a dated measurement, never a ban: an `avoid` names what would reopen it.

```
# <Topic>: findings
<one sentence>             the jobs covered, and how the numbers were measured
## <job>: <method> | <use, avoid or open>
                           - Tested: the date, the version, on what ("not run, read <date>" where it was only read)
                           - Result: the numbers, and what the eye said
                           - In use: the workflow or tool that holds it, with each setting it chose
                           - Try again when: the improvement that would change the verdict; every `avoid` has one
                           - Watch: the project's page, where a new version shows
                           - Looked: the date a new version was read and found not worth a test
## Links
```

Three things keep it true. A repo with findings has a check of its own (comfyui's [`check_findings.py`](../../../comfyui/scripts/check_findings.py)) that fails when a setting no longer matches the entry that chose it. The same check names the entries whose watched project put something out since, so only those are read again. And an entry is rewritten in place when its method is tested again: the old numbers go, so no page holds two answers.

## 8. Declared once

A fact two pages show is declared once and copied by a generator, whose `--check` fails a hand edit or a stale copy. The owner is ordinary prose or data; the copy sits between markers and is never edited.

| Fact | Declared in | Shown in | Held by |
|:--|:--|:--|:--|
| A package's about: description, keywords, homepage | its `pyproject` | PyPI, GitHub's About box, its diagram tile | [`sync_github_about.py`](../../scripts/sync_github_about.py), [`generate_readme_diagrams.py`](../../scripts/generate_readme_diagrams.py) |
| A tool's about and help: title, what it is, steps, notes | `HELP_SPEC` on its Slots class | the panel's card, its tool page's `help:` block, its line in the tool list | [`sync_tool_help.py`](../../scripts/sync_tool_help.py) |
| The tool categories | the package's `CATEGORIES` | the tool list (`help:index`) | [`sync_tool_help.py`](../../scripts/sync_tool_help.py) |
| A control | its tooltip | nowhere else | [`check_tooltips.py`](../../scripts/check_tooltips.py) |
| Behavior in depth, a signature | the code and its docstrings | `api.search`, `api.describe`, `help()` | read live |
| How parts relate | `workspace.json`, the pyprojects, `FLOWS` | `diagram:` blocks | [`generate_readme_diagrams.py`](../../scripts/generate_readme_diagrams.py) |
| A test count | the suite's run | the Tests badge | `ptk.StatusBadge` |
| A scene record's keys | `ptk.SceneRecords` | the deliverable format's record tables | [`sync_scene_records.py`](../../scripts/sync_scene_records.py) |
| A build sheet's columns and words | its templates (`ptk.TemplateSet`) | the build-sheet spec's tables | its restating test, `pythontk/tests/test_shots_manifest_actions.py` |
| An example's names | the live API | the example | `ptk.DocAudit`, in each repo's tests |
| What a subpackage holds | its `__init__.py` docstring's first paragraph | a front page's What's in it: a `map:` block | [`sync_doc_blocks.py`](../../scripts/sync_doc_blocks.py) |
| A passage two pages need | the owner's section | an `embed:` block in the other page | [`sync_doc_blocks.py`](../../scripts/sync_doc_blocks.py) |

An embed is `<!-- embed:<path>#<anchor> -->` ... `<!-- /embed -->`, the path relative to the repo: the owner's section below its heading, its links re-pointed for where the copy lands (absolute on a front page). A package table is `<!-- map:<package> -->` ... `<!-- /map -->`, a row per subpackage (or the paths listed after a colon). A `<kind>:<name>` block of any kind is parsed and spliced by the same code (`sync_doc_blocks.markers`).

**Diagrams.** A picture of how parts relate is generated: place a `<!-- diagram:<name> -->` marker pair and run the generator, which draws it as light and dark SVGs from what the workspace declares; a map of packages is one image a card, each opening its own repo. Never Mermaid or a hand-drawn image in a page that ships to PyPI: PyPI shows Mermaid as code, and a drawing drifts. Mermaid is fine in a doc only GitHub renders.

**Generated files**, never linted (their links still count toward reachability):

| File | Generator |
|:--|:--|
| `tentacle/docs/PARITY_SURFACE.md` | `compare_panel_surface.py --all --write` |
| `tentacle/docs/PARITY_AUDIT.md` | `generate_parity_audit.py` |
| `m3trik/docs/workspace_repo_inventory.md` | `generate_workspace_inventory.py` |
| `server/docs/README.md` | `server/tests/run-tests.ps1 -UpdateReadme` |
| `server/docs/reference/services/*.md`, each service the daily run describes | `server/.github/workflows/daily-tests.yml` |
| `m3trik/docs/diagrams/*.svg` | `generate_readme_diagrams.py` |

## 9. Checks

Each runs from the workspace root; the Stop hook runs the docs gates for the files a turn changed (`affected_gates.py`).

No check sees a page whose words still parse and whose code has moved on: a restated value, a behavior, a list kept by hand. So a code change is pointed at its pages while it is fresh: the gates' run names the docs that describe what the change touched ([`affected_docs.py`](../../scripts/affected_docs.py): the docs that name a changed definition or its file, the page the file names, and the page or section named for the tool or its folder), for the turn to read against the change. A release asks it once more, of everything the release changed: `affected_docs.py --repo <pkg> --since origin/main --unedited` names the pages that describe it and were left as they were. What is left is a sweep's to read: `affected_docs.py --unreached` lists the pages no code change can name, the longest first.

| Check | What fails |
|:--|:--|
| [`check_docs.py --workspace .`](../../scripts/check_docs.py) | a link or anchor that does not resolve (changelogs exempt); a hand-written doc no page links (README, AGENTS, CLAUDE, CHANGELOG and license files exempt); a doc in no kind's home, or over its kind's cap (§1, read from the table); a section heading off its kind's skeleton, read from the skeleton: any may be left out, a named one stands only in its place, one in `<...>` stands for any other, as many as there are; a front page by its repo's role. Warned: a linked doc git does not track; a near-empty doc |
| [`sync_doc_blocks.py --check`](../../scripts/sync_doc_blocks.py) | an `embed:` block that differs from its owner's section, a `map:` table that differs from its packages' docstrings, or one that names none |
| [`check_doc_line_refs.py`](../../scripts/check_doc_line_refs.py) | a `.py#L<line>` reference whose line moved |
| [`sync_tool_help.py --check`](../../scripts/sync_tool_help.py) | a `help:` block that differs from its panel; a card over 150 words or not a literal; a `DOCS_URL` naming no file; a tool page titled otherwise than its card or without its block; a category table that disagrees with the panels |
| [`generate_readme_diagrams.py --check`](../../scripts/generate_readme_diagrams.py) | a diagram out of date |
| [`sync_scene_records.py --check`](../../scripts/sync_scene_records.py) | a record table that differs from `ptk.SceneRecords` |
| [`check_english_only.py`](../../scripts/check_english_only.py) | a letter from a non-Latin script; a British spelling in prose a file did not already hold when its count was frozen |
| [`check_context_budget.py`](../../scripts/check_context_budget.py) | an instruction file over its cap |

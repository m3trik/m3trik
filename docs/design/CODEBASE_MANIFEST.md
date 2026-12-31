# Codebase Manifest

**Nav**: [← m3trik](../../AGENTS.md) · [README](../../README.md) · [Code standard](CODE_STANDARD.md) · [Docs standard](DOCS_STANDARD.md)

The architecture of record for the ecosystem: what each package is for, where each kind of code goes, how a tool is put together, which check holds each part of the shape, and the decisions behind it. The rules themselves live in [CODE_STANDARD.md](CODE_STANDARD.md); the public surface of each package is read from its source (`api.search`).

## What we are building

An open source technical art pipeline for real-time 3D production, built to seven principles: simplicity (always the search for the elegant solution), modularity, structure and foundation, general over specific, one source of truth, time-tested standards and best practices, and rails and QA everywhere. This is the concept of record: the [README](../../README.md) and every pitch of the codebase are written from it ([DOCS_STANDARD](DOCS_STANDARD.md) §2, "The concept first").

Two products of tools on four general libraries:

- **tentacle**, for work inside a DCC: one set of tools (export, baking, shots, materials, rigs, bridges) that behaves the same in Maya and Blender, reached from the marking menu, a panel or a script.
- **extapps**, for work outside one: standalone apps (photogrammetry, Substance Painter, Marmoset Toolbag, texture maps, Unity delivery, WebXR preview, look matching) that need no host. tentacle opens them by name when they are installed.

Three properties follow from that and every placement decision serves them:

1. **Harmony.** Maya and Blender expose the same operation under the same name and behavior, so one panel serves both, and one tool can use another's results.
2. **Reuse.** Every operation is callable on its own: by the marking menu, a panel, a script, another tool, or a test that runs without a DCC.
3. **Libraries that stand alone.** pythontk, uitk, mayatk and blendertk are useful to a developer who has never heard of our pipeline. No library imports a product.

## The packages

| Package | Role | Holds | Depends on | License | Release |
|:--|:--|:--|:--|:--|:--|
| pythontk | library | Pure-Python primitives, and the host-free models both DCCs share (shots, scene-export records, lighting, rig graph) behind adapter Protocols | -- | MIT | cascade |
| uitk | library | Generic Qt: the Switchboard, widgets, editors, the parameter-panel engine, the external-app handler. Names no DCC and no product | pythontk | LGPL-3.0+ | cascade |
| mayatk | library | Maya host operations and every tool's Maya API half; no UI | pythontk, uitk | MIT + Commons Clause | cascade |
| blendertk | library | The Blender mirror of mayatk, by name and behavior (signature too where a shared panel calls it); no UI | pythontk, uitk | GPL-3.0+ | cascade |
| tentacle | product | The marking-menu launcher, and every DCC tool's panel (`.ui`) and Slots class | the four libraries (mayatk / blendertk as extras) | GPL-3.0+ | cascade |
| extapps | product | Standalone apps: each app's engine, panel and Slots in one package; the vendored Toolbag engine | pythontk, uitk | LGPL-3.0+ | cascade |
| unitytk | library | Unity integration: the Unity package `com.m3trik.unitytk/` (installed by one manifest line; MIT, it compiles into player builds) and the Python that drives Unity from outside (the agent host, the on-demand project builder, the compile check) | pythontk | LGPL-3.0+ / MIT | cascade |

The dependency chain is `pythontk → uitk → {mayatk, blendertk} → tentacle`, with `pythontk → unitytk` and `{pythontk, uitk} → extapps` beside it. Nothing depends on a product. tentacle reaches extapps only by app name through uitk's external-app handler, which installs a missing app within the version range tentacle declares (`tentacletk[apps]`: the floor and the next-minor cap).

## Where code goes

Ask who needs the code, then put it at the one place every one of them can reach without reaching up.

| Kind of code | Home | Example |
|:--|:--|:--|
| A DCC tool's operations | its library, mirrored in both hosts | `mtk.Bridge.bridge` / `btk.Bridge.bridge` |
| Host-free logic both hosts share | pythontk, behind a small adapter Protocol with a `Pure*` default that each host implements | `ShotStore` over `ShotsHost`; `PreviewController` over `PreviewSession` (uitk, generic Qt) |
| A contract every reader needs | where every reader reaches it | `SceneRecords` (pythontk), read by both hosts, unitytk's generated C# and the WebXR viewer |
| A DCC tool's panel | tentacle: `ui/tools/<tool>.ui` + one Slots class `slots/tools/<tool>.py` (Qt helpers in `slots/tools/_<tool>/`) | `ui/tools/bevel.ui` + `slots/tools/bevel.py` |
| A marking-menu category | tentacle: one composed Slots class `slots/<category>.py`, shared by both hosts | `slots/normals.py` |
| A standalone app | extapps: `extapps/<app>/` with its engine, `<app>.ui`, `slots.py` and `launcher.py` | `extapps/texture_maps/converter/` |
| Generic Qt | uitk | `TableWidget`, `FormPanel`, `ExternalAppHandler` |
| Maintenance tooling | `m3trik/scripts/` | `check_layers.py` |

A `_`-prefixed module is internal; other packages reach a package only through its root (`ptk.X`, `mtk.X`).

## How a tool is built

- **One API, two halves.** Every caller reaches a tool through its library's public API. Only the host halves (mayatk's, blendertk's) touch Maya or Blender, and they expose the same names.
- **Panels call the API, never a host.** A Slots class binds uitk widgets by `objectName` and reaches the host only through `self.tk`, the toolkit the host's entry point puts on the switchboard. It imports no host module.
- **One-host controls are hidden, never stubbed.** `Slots.requires(widget, host)` and `Slots.hide_unless(widget, available)`; uitk's visibility policy hides them and their shortcuts.
- **Large objects are facades over small collaborators**, each with its own state. Public signatures stay on the facade; a collaborator calls its siblings through the facade's public methods. A mixin is only for a capability several classes share.
- **Host behavior is injected, never subclassed.** A library class that keeps a pythontk class's name configures and adds; it never overrides (`check_dcc_twins.py` holds this).
- **Exports are plug-and-play.** A preview overlays the authored value and never changes what the exporter reads. Every export writes data for the objects it ships, and states the unit its writer used.
- **A UI is a `.ui` file or code.** uitk binds either the same way: a Designer `.ui` registered by its file name, or any callable returning a widget tree registered with `sb.register_ui(name, build)`.

## How the shape is held

Each part of the shape has a check, in the table below; every gate, with what fails it, is mapped in [`scripts/AGENTS.md`](../../scripts/AGENTS.md), and what holds each shared rule (a check, review, or both) in [CODE_STANDARD §16](CODE_STANDARD.md#16-how-each-rule-is-held). The checks run in the turn that makes a change, in CI and in `push.ps1` before a release.

| Part of the shape | Check |
|:--|:--|
| Layer order; no library imports a product; a Slots module imports no host | `check_layers.py` (layer and role rules) |
| Written once; bindings never override | `check_dcc_twins.py` (+ `extapps/tests/test_vendor_sync.py` for the vendored app-bridge engines) |
| An idiom a library function owns is not written by hand | `check_idioms.py` |
| Every `self.tk` call a shared panel makes exists in both libraries | `compare_panel_surface.py` |
| A user's saved widget and record names survive every move | `check_saved_names.py` |
| A removed public name names its new home | `check_api_surface.py --semver` and each package's `MOVED_NAMES` |
| Small objects and functions in tentacle's Slots | ruff, configured by path |

## Decisions

The calls that set the shape, with the reason each one was made. A later decision that supersedes an earlier one says so.

| Date | Decision | Why |
|:--|:--|:--|
| 2026-10-26 | **Split by feature** into libraries and a product; panels and Slots move into tentacle, shared by both hosts. | Twin panels drifted (87 twin functions apart, 52 in their logic), and every fix had to be made twice. |
| 2026-10-27 | **Libraries hold the logic, tentacle the UI** (corrects the first reading, which moved tool logic into `tentacle/tools/`). | The point of the split: scripts, other tools and the other host reuse an operation only if it lives in the library. |
| 2026-10-26 | **Facades over collaborators; host behavior injected.** | A 200-method object with single-use mixins cannot be reused or tested in parts; a per-host subclass can override anything, so hosts drift silently. |
| 2026-10-26 | **Guardrails strict on the new layout from its first file, nothing frozen,** on checks that already exist. | Baselines kept for months become exceptions nobody removes; a draining legacy tree needs none. |
| 2026-10-26 | **Instructions keep judgment rules, one line each;** rules a check holds collapse into one line naming the checks. | A rule a check holds needs no prose; a failing check carries the detail. |
| 2026-10-26 | **tentacle is GPL-3.0+,** with its exception for mayatk and Maya. | Every tool, panel and Slots class runs in Blender, whose Python API makes that code GPL-covered; no part could keep a no-sale term. |
| 2026-10-28 | **uitk's generic sequencer stays; its shot layer moves to tentacle** behind uitk extension seams (`SequencerLayer`). | Shots are our pipeline's vocabulary; a generic timeline is not. |
| 2026-10-28 | **Marking-menu categories composed at once,** one Slots class each over `self.tk`. | Composing them when next touched would have kept two layouts alive for months. |
| 2026-10-28 | **One-host controls are hidden on the host that lacks them,** never grayed stubs. | A control that cannot work is clutter; the gap is a backlog entry, not a disabled button. |
| 2026-10-31 | **extapps is the standalone-apps product, off the chain** (supersedes 2026-10-26 "fold extapps into tentacle" and its 2026-10-28 "engines only" phase). A tool with a host half goes to tentacle; a host-free app to extapps. | Folding it in made every standalone app need GPL tentacle and its DCC launcher, and the planned next step would have put extapps under both host libraries for one shared engine. Off the chain, nothing depends on it. |
| 2026-10-31 | **One Unity app,** in extapps; inside a DCC, tentacle opens it and adds a "Current scene" source with the host's export options. unitytk leaves mayatk, blendertk and tentacle. | The Unity side was already the file-based app's; two Unity panels shared a helper only by vendoring it. |
| 2026-10-31 | **Version-aware app installs:** a tentacle release declares an extapps floor and the next-minor cap, and the handler installs or offers an update within it. | An extapps minor can break an older tentacle; the range keeps the pair in step without pinning every release together. |
| 2026-10-31 | **Code-built UIs register like `.ui` files** (`sb.register_ui`); no spec format until a consumer needs one, shaped for users outside our products. | uitk already bound code-built widget trees; what was missing was a way in and docs that admitted it. A new file format is a maintenance cost with no consumer yet. |
| 2026-10-31 | **One launcher, host behavior injected:** tentacle's `Tcl` builds ONE `uitk.MarkingMenu(host=...)` for every host; each host library ships the `uitk.MarkingMenuHost` adapter (`MayaMarkingMenuHost`, `BlenderMarkingMenuHost`), Blender's Qt hosting is blendertk's, and 3ds Max is dropped. | Three `MarkingMenu` subclasses repeated one recipe with different values and overrode its seams; Blender's hosting sat above blendertk, which kept two mirrors of it; the Max fork could run no shared tool. |
| 2026-10-31 | **Exports scope their records to what they ship,** through one context the exporter fills, and **the writer states its unit.** | Hand-offs shipped (and embedded) other objects' bake data; a record labeled with the scene's unit beside geometry its writer wrote in another unit misreads by that factor. |
| 2026-11-03 | **Agent rules travel with each repo:** `AGENTS.md` holds them, `CLAUDE.md` is a one-line stub, the shared packs are vendored under a drift check, and a repo opened alone adds its packs by a session hook. | An agent in a lone clone, a cloud session or CI had no rules. Importing the packs in every repo's stub, or writing them into each `AGENTS.md`, loads the same text again for every repo a workspace session touches. |
| 2026-11-03 | **The public API is read live, and an operation is declared only for what code cannot reach** (a host's exec and view, the tooling's own); the committed API index files are removed. | A curated set of wrapped functions is never the whole API, and a generated index drifts from it. The third-party MCP servers for the hosts attach to a session a person opened, so each agent session keeps an instance of its own. |
| 2026-11-04 | **unitytk knows nothing of the tools that produce its assets.** A delivery is an FBX plus records, declared once in pythontk and published as JSON Schema; Unity's own package manager and command line manage projects. | Producer branches tied each Unity reader to one DCC. Unity's Pipeline package was tried for the agent bridge and left optional: it opens a code endpoint in every editor, a person's included. |
| 2026-11-05 | **One record layout, two containers:** records are written once, by name, on the FBX carrier, and the GLB conversion copies them verbatim. | Index-bound GLB blocks were a second layout to keep in step. GLB as the only delivery was weighed and rejected: FBX is both DCCs' native export and Unity's native import. |
| 2026-11-10 | **One LOD convention in every format:** `<base>_LOD<n>` under a group, each format also writing its native carrier (an FBX LOD group, `MSFT_lod`, a USD variant set). | A delivery has to drop into each engine and survive a trip between formats: an engine reads its native carrier, and the names carry the levels through a tool that ignores it. A convention per format does neither. |
| 2026-11-11 | **Every instruction file is a source or a render.** The workspace root is not a repository, so its `AGENTS.md` is rendered from `agents/workspace.md` and checked from a temporary build. | The root file was unversioned state that no fresh machine or CI run could rebuild. A repository around the root would change what every session takes for "the repo"; importing the pack sources there would load each pack twice. |
| 2026-12-02 | **USD is authored with OpenUSD's own library,** every call to it in pythontk's `file_utils` (the `usd` package and the USD converters) behind the optional `usd` extra. The one layer written by hand is a single textured mesh, so the OBJ converters need no `pxr`. | Weighed against hand-written `.usda` text, a vendor's exchange SDK (it bundles a locked USD that clashes with a host's), a host subprocess, a plan per host, and a package of its own: only the library reads and writes every layer form, and keeping its calls in one place keeps it out of every other import. |
| 2026-12-02 | **Each shared rule names what holds it** ([CODE_STANDARD §16](CODE_STANDARD.md#16-how-each-rule-is-held): a check, review, or both), and the checks a change reaches run in the turn that makes it, again before a release, and in CI. | A rule nothing checks rests on a reader's memory, and a gate that runs only on main reports long after the edit. More rules were weighed and declined: a rule for a problem nobody has seen costs every session its words. |
| 2026-12-10 | **unitytk releases in the cascade, last:** each pythontk release ratchets its floor, and `push.ps1` holds its merge for the `unity` status, which it posts by running the full suite, in Unity too, on the pushed release head. | Its floor was set by hand, so a pythontk release could ship while unitytk declared an older one than the code it reads; now every ratchet is tested in Unity before it merges. It goes last so a machine without Unity still releases the rest. |
| 2026-12-10 | **extapps releases in the cascade, after uitk:** each pythontk or uitk release ratchets its floors and releases it before tentacle, whose `apps` range Prepare writes from the extapps the run released (supersedes the 2026-10-31 release half of "off the chain": nothing still imports it). | Its floors were raised by hand, and a release needing a new upstream had to be landed by hand mid-run, before tentacle's Prepare. |
| 2026-12-29 | **A record points at an object by the id the object carries in the file,** in every format; a name is a label. | Names repeat and every program changes them, so three languages each held a rule that guessed which object one meant. A path, a hash of it, a fact on each object and a format's own index were measured against it: each fails where two files meet, or needs ids beside it. |

## See also

- [CODE_STANDARD.md](CODE_STANDARD.md): every rule with its reasoning.
- [QA.md](QA.md): how a tool's result is proven right, and every check, diagnostic and report.
- [CONTEXT_BUDGET.md](CONTEXT_BUDGET.md): the size caps the instruction files keep.

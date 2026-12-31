# m3trik

<!-- packs (generated: edit the packs, then sync) -->
Shared rules (packs; Claude Code loads them, other agents read them first): [docs](.claude/rules/docs.md) · [principles](.agents/packs/principles.md) · [python](.agents/packs/python.md)
<!-- /packs -->

**Role**: the workspace's standards, agent tooling (packs, plugin, gates) and release automation for the ecosystem packages.

**Nav**: [← root](../AGENTS.md) · [README](README.md) · [docs](docs/) · [scripts](scripts/AGENTS.md) · **Related**: [server](../server/AGENTS.md) · **Publishes**: the release cascade

## Primary tool — `push.ps1`

**The** release path for the cascade packages: never `git push` them by hand. extapps releases before tentacle, whose `apps` range Prepare writes from it (`$RANGE_PINS`). unitytk goes last: its main requires the `unity` status, which push.ps1 posts by running its full suite, Unity included, on the pushed release head (`$LOCAL_STATUSES`; a machine without Unity stops there). A consumer of a new upstream symbol or behavior waits for the upstream to publish, its floor proven in the published source, never by `hasattr` on the editable install ([CODE_STANDARD](docs/design/CODE_STANDARD.md) §12).

```powershell
.\m3trik\push.ps1 -Packages pythontk,uitk -Strict -Merge -UsePR
```

**Phases `Finalize → Prepare → Push → Merge → Finalize`, all idempotent** (full contract: push.ps1's header). An **artifact** delta (anything that ships, or a floor that must ratchet) becomes ONE commit `Release X.Y.Z`: the floors, and the version stepped from what is **published** (PyPI ∪ `v*` tags; a hand-edited `__version__` above it is honored as a deliberate minor/major). `dev == main` after a release. `.github/**`, `tests/**`, `docs/**` (not the wheel's readme) and the agent instructions merge **without** a version; a CHANGELOG-only delta skips the merge. **Re-running push.ps1 completes anything merged-but-unpublished or published-but-untagged.** Release notes = CHANGELOG bullets dated on or after the previous tag.

Release with `-UsePR`: without it the dev→main merge bypasses branch protection. Auto-merge arms only on a gated PR, and **a settled red check fails in one poll, by name**. Recovery: fix → push dev (auto-merge stays armed) → re-run push.ps1.

**No Maya (cloud)? Release via the [runner](docs/runbooks/release_runner.md)**: review `origin/dev`, then dispatch `release.yml` on `m3trik/release-runner` with `reviewed=<pkg@sha,...>`; never bypass a gate.

**Push THIS repo first when `scripts/` changed.** Each package's PR runs `check_api_surface.py <pkg> --check` against **m3trik@main**. Enforced: the Strict+Merge pre-pass fails when `m3trik/scripts` (`demos/` aside) differs from `origin/main` (bypass: `-SkipReview`). This repo's CI (siblings' `dev`) reads red until the sibling lands, then clears on a re-run.

## Release preflight — release gate

`-Strict -Merge` releases a package with an **artifact** delta (dirty tree, unpushed dev, or `origin/main..dev` touching anything that ships) only when it holds **both** a `review` and a `tests` receipt for the **current** tree. Receipts (`.claude/receipts.json`, written only by push.ps1) are keyed to the **source** tree, generated `docs/PARITY_*` excluded: a parity refresh never voids one, any source edit does; they last 7 days. Must-reach-main / rides-along deltas and untouched packages are exempt.

`tests` is a **hard** gate: mayatk's and blendertk's `pull_request` suite is the no-DCC subset, so the local receipt is the only evidence their FULL suite ran against the published tree. unitytk owes none: its `unity` run on the release head is that evidence.

**On gate failure, do the preflight unprompted:**
1. Review the release diff (`git diff origin/main...dev` + working tree): correctness → DRY → simplification → efficiency; fix what it finds. Read against it the pages it left untouched: `python m3trik/scripts/affected_docs.py --repo <pkg> --since origin/main --unedited`.
2. Run the package suite — unless `-ShowReceipts` shows a valid `tests` receipt for the unchanged tree (record once, never re-run green).
3. `.\m3trik\push.ps1 -RecordReceipt review,tests -Packages <pkgs>`, then re-run the original push command.

Two pre-passes run **before any mutation**, so a failure costs nothing:

- **Behind `origin/dev`** (any `-Merge`; `-SkipReview` does not waive it). Releasing behind rewrites every tree and *then* fails at push. Pull first, **then** record receipts: a pull that brings in *source* changes the tree and voids anything recorded before it.
- **Concurrent writer.** A receipt-gate failure also lists changed files whose mtime is under 15 min. Fresh mtimes mean another session is editing that tree: **wait for it to settle**. Re-recording pins a receipt to a moving tree, and `-Merge` does `git add -A` — it would publish their in-progress work to PyPI, unrecallably.

**Unity samples** (a real `-Merge` of pythontk or mayatk, after the pre-passes): `sync_unity_samples.py --check` in a headless mayapy; no Maya fails it.

**Lint** (every run, each package before it is committed): `scripts/check_lint.py <pkg>`, its workflows' own `ruff check`.

**Checkpoint to `dev` as work lands**: never let `push.ps1`'s `git add .` be a change's first commit (between releases the only copy is a cloud-synced drive).

Bypasses: `-SkipTestsReceipt` waives the `tests` half alone (with a banner); `-SkipReview` the whole release gate (emergency; also to DryRun past it).

## Style

- PascalCase verbs (Verb-Noun).
- Config reads: `server/server/scripts/Config.psm1` is the SSoT for server hostname/user — import rather than hardcode.

## Cross-repo standards (this repo owns them)

- [TEST_BADGE_STANDARD.md](docs/design/TEST_BADGE_STANDARD.md) — README **Tests** badges count *individual test cases* (never suites or modules), skips excluded. One writer: `ptk.StatusBadge`. Read it before touching a `tests/run_tests.py` or a CI badge step.
- [CODE_STANDARD.md](docs/design/CODE_STANDARD.md) — the long form of the one-line rules.
- [CODEBASE_MANIFEST.md](docs/design/CODEBASE_MANIFEST.md) — architecture of record: roles, placement, decisions.
- [QA.md](docs/design/QA.md) — every check, diagnostic, report and trial, and where a new one goes.
- [DOCS_STANDARD.md](docs/design/DOCS_STANDARD.md) · [CONTEXT_BUDGET.md](docs/design/CONTEXT_BUDGET.md) — every doc's kind, home and skeleton; instruction size caps.
- [AGENT_INSTRUCTIONS.md](docs/design/AGENT_INSTRUCTIONS.md) — agent instructions (stubs, [packs](agents/packs/)) and operations (CLI, MCP).
- [agents/workspace.md](agents/workspace.md) — the workspace's rules: the root `AGENTS.md` is its render (`scripts/sync_workspace.py`), so edit the source, never the root.

## The front door

- **A workspace from this clone**: `python scripts/setup_workspace.py` plans, `--apply` makes it (the other repos, the `.venv`, the root's instruction files); what exists is left as it is.
- **The `m3trik` distribution** ([pyproject.toml](pyproject.toml)): one install of the cascade and the products, dependencies only, held to `workspace.json` by `sync_workspace.py --check`. It adds no requirement of its own (a Qt binding would shadow a host's). Published by hand, on the maintainer's word, never by `push.ps1`.

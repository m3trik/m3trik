# Release through the runner

When a release must start where there is no Maya (a cloud session, the GitHub app): the runner releases on the machine
that has Maya and Blender, with every gate push.ps1 has.

A release needs Maya: the `tests` receipt asserts mayatk's and tentacle's full suites ran in a fresh Maya, and push.ps1
checks unitytk's samples against a headless mayapy. Skipping those gates would publish untested code to PyPI, where
nothing is recalled. So any session dispatches one workflow, and the machine does the rest.

## Before you start

The runner, set up once on the Maya machine:

```powershell
pwsh -File <workspace>\m3trik\scripts\Install-ReleaseRunner.ps1 -Python <workspace>\.venv\Scripts\python.exe
```

- **Prerequisites**: PowerShell 7, git, a logged-in `gh`, Maya and Blender where the test runners find them. `-Python`
  is the interpreter with the workspace's test dependencies (Qt, numpy...); by default, the `python` on PATH.
- **What it makes**: the private repo `m3trik/release-runner`, holding only the Release workflow
  ([`release.yml`](../../release_runner/release.yml), dispatched by hand); a dedicated workspace (`-Root`, by default
  `~\m3trik-release`), which every run resets to `origin/dev`, so a release publishes what `dev` holds and never an
  edit in progress; and a self-hosted runner with its logon task. The installer is idempotent: re-run it after
  editing `release_runner/` to publish the workflow again.
- **Why it runs as you**: a logon task in your desktop session, not a service, since the GUI Maya suites need a
  desktop; git and gh use your own login, and no token is stored. A Maya or Blender window a run opens is its own.
- **Why the repo is private**: a self-hosted runner on a public repo runs whatever a fork's pull request puts in a
  workflow. Dispatch needs write access to the private one.

What a run does, phase by phase (sync, tooling, preflight, receipts, release), is the driver's header:
[`Invoke-RunnerRelease.ps1`](../../scripts/Invoke-RunnerRelease.ps1).

## Steps

1. **Dry run**, for the plan and what a release of this `dev` needs:

   ```powershell
   gh workflow run release.yml --repo m3trik/release-runner -f dry_run=true
   ```

   Its log ends with each package's state and, where any owes a review, the line
   `A release of this dev needs: reviewed=pythontk@aade873,mayatk@170be25`.
2. **Review** `origin/main...origin/dev` of each package named, and land the fixes on `dev`. A fix moves the commit:
   take the new sha. The `review` receipt asserts that review, which is why it names commits.
3. **Dispatch** with the commits reviewed (`packages=` narrows the set):

   ```powershell
   gh workflow run release.yml --repo m3trik/release-runner -f reviewed=pythontk@aade873,mayatk@170be25
   gh workflow run release.yml --repo m3trik/release-runner -f packages=mayatk,tentacle -f reviewed=mayatk@170be25
   ```

   An agent dispatches the same way (the GitHub MCP's `actions_run_trigger`, workflow `release.yml`, ref `main`)
   with the shas of the `origin/dev` it reviewed.

## Check it worked

The run's job log ends with every package released. A red run's log names its phase: the preflight (a push.ps1
gate), a `dev` that moved since the review, a red suite (fix it on `dev`), or the release itself.

## Undo

A release on PyPI is not recalled. A red run is resumed by dispatching again: receipts already recorded stay valid
for an unchanged tree and push.ps1's phases are idempotent, so it re-runs no green suite and completes anything left
merged but unpublished.

To remove the runner (its logon task and registration; the release repo and the dedicated workspace stay):

```powershell
pwsh -File <workspace>\m3trik\scripts\Install-ReleaseRunner.ps1 -Uninstall
```

## Links

- [push.ps1](../../AGENTS.md): its flags, its gates and the receipts a release owes.
- [`Install-ReleaseRunner.ps1`](../../scripts/Install-ReleaseRunner.ps1): the installer and its options (`-Repo`,
  `-Root`, `-RunnerDir`).

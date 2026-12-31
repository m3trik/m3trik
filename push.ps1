<#
Repository Manager (push.ps1)

Purpose
- Safely push changes on dev and (optionally) promote dev -> main in a controlled release order.
- Designed for the core package chain: pythontk -> uitk -> {extapps, mayatk, blendertk} -> tentacle
  (tentacle publishes as tentacletk on PyPI), then unitytk (on pythontk alone; last, because
  its merge waits on a full local Unity run, $LOCAL_STATUSES). extapps goes before tentacle,
  whose apps extra holds a range on it ($RANGE_PINS) written from the extapps this run released.

Release phases (Strict+Merge) — every phase is idempotent with an entry predicate, so a
re-run after ANY abort resumes at the right place instead of re-doing or skipping work.

    Finalize(entry) -> Prepare -> Push -> Merge -> Finalize(exit)

- Finalize   reconciles origin/main with PyPI and the v* tags: a version that is merged
             but unpublished gets its publish.yml dispatched; one that is published but
             untagged gets its tag + GitHub Release. Runs FIRST so a previous aborted run
             is completed before anything new is prepared, and LAST for this run's own
             release. "No changes" can never hide an unfinished release. When the
             entry publish CONCLUDES red and dev holds a delta that reaches main
             (artifact or must-reach-main), that delta is the likely fix: the run
             merges it (Prepare -> Push -> Merge) and finalizes once more, dispatching
             publish.yml when the paths filter queues none. A wait that only ran out
             never does, nor a re-dispatched run not yet listed: either may still
             publish the merged version. A version PyPI holds is finalized (tagged)
             whatever its run's colour.
- Prepare    classifies the dev delta (Test-ReleaseDelta). An ARTIFACT delta (anything
             that ships, or an upstream floor that must ratchet) becomes ONE commit,
             `Release X.Y.Z`: the version (Resolve-ReleaseVersion — stepped from what is
             PUBLISHED, never from the file), the internal floors, the ranges
             ($RANGE_PINS), and (tentacle) fresh parity artifacts. One release = one version = one commit; every version number
             reaches PyPI. A hand-edited __version__ above the published one is honored
             as a deliberate minor/major bump.
- Push       dev -> origin/dev when ahead.
- Merge      dev -> main via PR (-UsePR) or direct. A MUST-REACH-MAIN delta (.github/**,
             tests/**, docs/** except the wheel's readme, the agent instructions:
             AGENTS.md, CLAUDE.md, .agents/**, .claude/**) merges WITHOUT a version:
             publish.yml is paths-filtered so nothing publishes. A RIDES-ALONG delta
             (CHANGELOG) skips the merge and lands with the next
             release. A dead PR — a settled red check — fails in one poll, naming the
             check, instead of waiting out the timeout.

Core safety rules (Strict+Merge)
- Enforces canonical release order when multiple packages are provided.
- Stops on the first failure (build, merge conflict, workflow timeout, unsafe repo state).
- Refuses to operate if a repo has an in-progress merge/rebase/cherry-pick.
- Refuses to proceed if conflict markers exist in pyproject.toml (local OR remote origin/main|origin/dev).
- Refuses to release a real code delta without recorded "review" AND "tests" receipts
  for the current tree (release gate; receipts in .claude/receipts.json — see
  m3trik/AGENTS.md "Release preflight"). The tests receipt is enforced, not advisory:
  the pull_request suite mayatk and blendertk run is the no-DCC subset, so it is the only
  evidence their FULL suite ever ran against the tree being published. Receipts key on a
  content hash of the SOURCE tree (generated parity docs excluded), so a parity refresh
  never voids one; Prepare re-keys them across its own Release commit.
- Re-checks the tree the release gate judged before each commit that sweeps the working
  tree in. The gate runs once, before any mutation, and pins every strict package's tree
  (exempt ones too); the absorb before sync, push.ps1's own version/floor edit, the
  Release commit and the absorb before push each compare against it first, and the edit
  moves the pin. A tree that moved mid-run -- another session's edit, landing during an
  upstream package's publish wait -- is judged again by the gate's own rule and, if the
  gate would refuse it, is refused with the changed files and their ages, nothing
  committed; so is a tree that cannot be hashed. Not re-checked: the rebase onto
  origin/dev before a push, and a direct merge's conflict resolution. Not under
  -SkipReview, which waives the whole gate.
- Refuses to merge a release of pythontk or mayatk (not -DryRun) while unitytk's samples
  differ from a fresh export of their recipes (Test-UnitySamples: sync_unity_samples.py
  --check in a headless mayapy; a machine without Maya fails it), after the cheap pre-passes
  and before any mutation.
- Refuses to merge a package whose main requires a status no CI runner can post (unitytk's
  `unity`: its full suite, the Edit Mode tests in Unity included) until its pushed head
  carries it, and runs that suite there to post it (Confirm-LocalStatus): every floor the
  cascade ratchets is tested in Unity before it merges. That run is the package's suite
  evidence, so the release gate asks it for no "tests" receipt.
- Refuses to commit, push or release a package whose own CI lint fails here (Test-Lint:
  scripts/check_lint.py runs the `ruff check` commands its workflows run, with the ruff they
  pin), on every run, before the layout's guardrails. A release once merged with that check
  red, which branch protection does not require everywhere, and its publish failed on it.
- Keeps internal pyproject.toml pins in sync with the versions being released, and
  waits for a just-published upstream version to become visible on PyPI before merging
  a downstream package that pins it.

Recommended usage

1) Safe release (PR-based, respects “PR-only” policies)
    .\m3trik\push.ps1 -Packages pythontk,uitk,mayatk,tentacle -Strict -Merge -UsePR

2) Safe release (direct merge, for repos without PR-only enforcement)
    .\m3trik\push.ps1 -Packages pythontk,uitk,mayatk,tentacle -Strict -Merge

3) Push dev only (no merge)
    .\m3trik\push.ps1 -Packages mayatk,tentacle

4) Dry run (no repo changes)
    .\m3trik\push.ps1 -All -DryRun -Strict

Key flags
-All                  Process all git repos under -Root.
-Packages             Target specific repos (comma-separated allowed).
-Strict               Adds build validation + strict safety checks for core packages.
-Merge                Promotes dev -> main after pushing dev.
-UsePR                Uses GitHub PRs (via gh) to merge dev -> main (recommended).
                      Verifies the PR is ACTUALLY gated before waiting on it: a PR with
                      zero check runs, or a mergeStateStatus of BLOCKED, fails loudly
                      instead of silently waiting out -PRMergeTimeoutSeconds.
-PRGateTimeoutSeconds / -PRGatePollSeconds
                      How long to let GitHub attach check runs to a fresh release PR
                      before the -UsePR gate concludes nothing is watching it, and
                      how often to re-probe while waiting.
-PRGateTriggerRetries How many times to re-fire the pull_request event (close+reopen)
                      when a release PR attaches NO check runs, before calling it
                      ungated. GitHub drops pull_request deliveries outright during an
                      Actions incident; that is a lost event, not a missing gate, and
                      waiting longer cannot recover it. 0 disables the recovery.
-SkipBuild            Skip python build/twine validation.
-SkipWorkflowWait     Skip waiting for the publish workflow on main.
-SkipPypiCheck        Skip all PyPI availability gates (downstream pin pre-check +
                      post-publish visibility wait). Meant for offline use only —
                      indexing lag is already handled by bounded retries.
-SkipReview           Bypass the whole Strict+Merge release gate -- review AND tests
                      receipts, its mid-run re-check, and the m3trik-first guard
                      (emergencies only).
-SkipTestsReceipt     Bypass ONLY the "tests" half of the release gate, after printing
                      a loud banner naming what is being given up. The review receipt
                      is still required.
-RecordReceipt        Record named verification receipt(s) (e.g. review,tests) for
                      the current tree of -Packages, then exit. See "Release
                      preflight" in m3trik/AGENTS.md.
-GateReport           Print the release gate's verdicts for this run's packages as one
                      JSON line (which owe a review / tests receipt) and exit; mutates
                      nothing. Read by scripts/Invoke-RunnerRelease.ps1.
-ShowReceipts         Show receipt validity for -Packages (default: strict set),
                      then exit.
-CommitMessage        Message for the auto-commit Sync-DevWithOrigin makes when
                      absorbing local changes. Unpassed, it is taken from the
                      package's newest CHANGELOG bullet (subject + body once the
                      headline outruns a subject line), falling back to "Update"
                      for a package whose CHANGELOG cannot be read.
-WorkflowTimeoutSeconds / -WorkflowPollSeconds
                              Control workflow wait behavior.
-PypiVisibilityTimeoutSeconds How long to wait for a just-published version to become
                              visible on PyPI's simple index (the surface pip
                              resolves against) before continuing (default 300).

Notes
- Install requirements come from pyproject.toml (requirements.txt is deprecated repo-wide).
- PR mode requires GitHub CLI (gh) with authenticated access.
#>

param(
    [switch]$All,
    [string[]]$Packages,
    [switch]$Merge,
    [switch]$Strict,
    [switch]$DryRun,
    [switch]$SkipBuild,
    [switch]$SkipWorkflowWait,
    [switch]$SkipPypiCheck,
    [switch]$SkipReview,
    [switch]$SkipTestsReceipt,
    # Ship a version that REMOVES public API as a patch anyway. The semver gate
    # (Get-RequiredBump) refuses that by default because the principles pack
    # (CODE_STANDARD section 5) makes a break owe a minor: a consumer floored at `>=0.8.0` resolves a breaking
    # 0.8.1 as a bugfix. Measured 2026-09-19 -- blendertk's removal of the public
    # `smart_bake=` keyword would have shipped as 0.8.1. Deliberate exceptions
    # exist (retiring something provably unreachable), so the gate is a refusal
    # with a named override, not a wall. It also waives the move-only check: a
    # removal with no ptk.Deprecation alias and no MOVED_NAMES entry.
    [switch]$AllowBreakingPatch,
    [string[]]$RecordReceipt,
    [switch]$ShowReceipts,
    # The release gate's verdicts as one JSON line, and nothing else (see the block below).
    [switch]$GateReport,
    [int]$ReceiptMaxAgeDays = 7,
    [switch]$UsePR,
    # 3600s (60 min), not 1800s: uitk's own pull_request Tests workflow took 21,
    # 24, 26, 26 and 28 minutes across its last five releases (2026-08-19 ->
    # 08-25) and grows with the suite, so a 30-minute budget sat INSIDE the
    # runtime of a perfectly healthy release once queue delay and GitHub's
    # post-green mergeStateStatus recompute are added. Raising it is safe
    # because the timeout is not what catches a bad release: Wait-ForPRMerged
    # returns "dead" for every state that can never resolve (DIRTY, BLOCKED with
    # something red, BLOCKED with everything green for 60s), so this is a
    # backstop for an unforeseen hang and costs nothing when things are healthy.
    [int]$PRMergeTimeoutSeconds = 3600,
    # How long to let GitHub attach check runs to a freshly opened release PR before
    # the -UsePR gate calls it ungated. Checks normally appear within seconds; 120s
    # absorbs a slow Actions queue without hiding a real "nothing is watching this PR"
    # condition (which is the whole point of the gate).
    [int]$PRGateTimeoutSeconds = 120,
    # A poll interval is the wait loop's ONLY clock (`$elapsed += $PRGatePollSeconds`),
    # so 0 spins forever on `gh pr view` instead of ever reaching the "ZERO check runs"
    # refusal. Reject it at bind time rather than clamping silently.
    [ValidateRange(1, 600)]
    [int]$PRGatePollSeconds = 10,
    # A PR that attaches no checks has two very different causes, and only one of
    # them is the "nothing is gating this release" the gate exists to catch. The
    # other is GitHub never delivering the pull_request event at all - during the
    # 2026-08-26 Actions/Pull Requests incident up to 4% of runs "failed to
    # trigger" - which no amount of extra timeout recovers, because there is
    # nothing queued to wait for. Re-firing the event does. Bounded, because a
    # head that genuinely cannot be gated must still reach the refusal.
    [ValidateRange(0, 5)]
    [int]$PRGateTriggerRetries = 2,
    # 2400s (40 min), not 900s: the publish workflow reliably runs ~17 min for
    # uitk (build + verify-install + twine upload), which OVERRAN the old 900s
    # default and made the script abort a still-in-progress-but-successful
    # publish as "workflow failed", stopping the whole cascade one package in.
    # The manual-dispatch fallback + `twine upload --skip-existing` make an
    # over-generous wait safe; a genuinely hung run just costs a longer wait.
    [int]$WorkflowTimeoutSeconds = 2400,
    # Same clock-of-record rule as -PRGatePollSeconds above: Wait-ForWorkflow advances
    # its elapsed budget by this value alone.
    [ValidateRange(1, 600)]
    [int]$WorkflowPollSeconds = 15,
    [int]$PypiVisibilityTimeoutSeconds = 300,
    [string]$WorkflowFile = "publish.yml",
    # Derived, never hardcoded: this repo is PUBLIC and owns the hygiene rule, and a
    # clone at any other path would otherwise default -Root at a drive that does not
    # exist there. push.ps1 sits at <root>/m3trik/, so the root is ONE level up (the
    # scripts/ helpers that got this same fix are two).
    [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
    [string]$CommitMessage = "Update"
)

$ErrorActionPreference = "Continue"
# Whether -CommitMessage was PASSED, not whether it differs from the default: a
# caller who types "Update" means it, and the absorb-commit must not overrule a
# subject a human chose. Captured here because $PSBoundParameters inside a
# function is that function's, not the script's.
$COMMIT_MESSAGE_EXPLICIT = $PSBoundParameters.ContainsKey('CommitMessage')
$ROOT = $Root
$SCRIPT_DIR = Split-Path -Parent $MyInvocation.MyCommand.Definition
. (Join-Path $SCRIPT_DIR "common.ps1")

# The cascade -- the release order, and the packages that support strict validation --
# is declared once, in workspace.json beside this script (CODE_STANDARD section 0).
# blendertk releases in parallel with mayatk (both consume uitk), so it sits after mayatk
# and before tentacle, as extapps does; unitytk goes last. Nothing here re-lists the set:
# sync_workspace.py checks what cannot read it.
$WORKSPACE_MANIFEST = Get-Content -Raw -Encoding UTF8 (Join-Path $SCRIPT_DIR "workspace.json") | ConvertFrom-Json
$RELEASE_ORDER = @($WORKSPACE_MANIFEST.cascade)
$STRICT_PACKAGES = @($WORKSPACE_MANIFEST.cascade)
# Fail closed: a missing or unreadable manifest yields @($null) -- one null "package" --
# and the run would release in whatever order it met, with no strict validation.
if (-not $RELEASE_ORDER -or $RELEASE_ORDER -contains $null) {
    Write-Err "workspace.json beside push.ps1 declares no cascade; refusing to release."
    exit 1
}

# The maintenance scripts a release shells out to (semver verdict, parity). Derived from -Root rather than from $SCRIPT_DIR deliberately: a
# hermetic run (`-Root <temp>`) then finds nothing here and SKIPS them, instead
# of reaching the real workspace's tooling and regenerating against dummy repos.
$M3TRIK_SCRIPTS = Join-Path (Join-Path $ROOT "m3trik") "scripts"

# Internal (in-chain) pins each package carries — the SAME set is kept in sync in
# its pyproject.toml AND checked for availability on PyPI, so it lives in one place.
# It is the dependency graph too: a -Strict run releases every package that pins one
# in the run ($CASCADE_DEPENDENTS), since that floor ratchets.
$REQUIRED_PINS = @{
    "uitk"      = @("pythontk")
    "extapps"   = @("pythontk", "uitk")
    "mayatk"    = @("pythontk", "uitk")
    "blendertk" = @("pythontk", "uitk")
    "tentacle"  = @("pythontk", "uitk", "mayatk", "blendertk")
    "unitytk"   = @("pythontk")
}

# Upstream -> the packages that pin it directly, read off $REQUIRED_PINS; the auto-cascade
# below follows it transitively.
$CASCADE_DEPENDENTS = @{}
foreach ($dependent in $REQUIRED_PINS.Keys) {
    foreach ($upstream in $REQUIRED_PINS[$dependent]) {
        if (-not $CASCADE_DEPENDENTS.ContainsKey($upstream)) { $CASCADE_DEPENDENTS[$upstream] = @() }
        $CASCADE_DEPENDENTS[$upstream] += $dependent
    }
}

# Floors a package states as a RANGE on another cascade package, which Prepare writes on
# the depending package's release (Update-RangePins): the floor rises to the release this
# run made, else the published one ($Versions), never lower than declared, and a cap follows
# it to the next minor (`extapps>=0.8.3,<0.9`) -- the releases that package was released
# against. Its runtime reads the range back from its own metadata to gate the provider it
# opens (uitk's ExternalAppHandler.add_provider), so the two cannot drift. Unlike a required
# pin, a range starts no release: it rides on one the package makes anyway. Prepare checks
# that PyPI carries a release inside it (Get-RangePinProblems). test_push holds the two
# tables to every floor the cascade's pyprojects set.
$RANGE_PINS = @{
    "tentacle" = @("extapps")
}

# Files attached to a package's GitHub Release, relative to its repo, each uploaded
# as committed at the release tag (Publish-ReleaseAssets). tentacle's one-file
# installer: its README links releases/latest/download/<name>, which resolves only
# to a Release asset (a blob link hands "Save link as" an HTML page).
$RELEASE_ASSETS = @{
    "tentacle" = @("tentacle/tentacle_installer.py")
}

# Files, relative to a package's repo, that state its version beside __init__.py's: a release is
# one version everywhere (Set-PackageVersion). unitytk's Unity package, which the Package Manager
# installs from the release's tag.
$VERSION_FILES = @{
    "unitytk" = @("com.m3trik.unitytk/package.json")
}

# Commit statuses a package's main requires that no CI runner can post, because the suite
# needs an application and a license a runner lacks: unitytk's `unity`, its full suite with
# the Edit Mode tests in Unity (unitytk/AGENTS.md, "The release receipt"). Command runs from
# the repo, on a clean tree, and posts Context on HEAD only when everything passed. Before
# the merge, push.ps1 runs it on the pushed release head unless that head already carries
# the status (Confirm-LocalStatus): on exactly what merges, against the workspace's
# upstreams -- in a cascade, the trees this run has just released -- so a ratcheted floor
# is tested before it ships. That run is the package's suite evidence, so the release gate
# asks it for no "tests" receipt (Get-GateVerdict). It stamps no badge: the head it
# posts on is what merges, so it leaves the tree as it found it.
$LOCAL_STATUSES = @{
    "unitytk" = @{
        Context = "unity"
        Command = @("tests/run_tests.py", "--all", "--strict-env", "--post-status", "--no-badge")
    }
}

# ------------------------------------------------------------------------------------------------
# Verification receipts
# One writer for .claude/receipts.json: a receipt records that a named check ("review",
# "tests", ...) passed for a package at an EXACT tree state. The tree hash covers HEAD plus
# the working-tree delta (tracked diff + untracked names/size/mtime), so any edit
# self-invalidates. The Strict+Merge release gate consumes BOTH "review" and "tests"
# (-SkipTestsReceipt waives only the latter, loudly); sessions consult -ShowReceipts to
# skip re-running a suite already green for an identical tree.
# Protocol: m3trik/AGENTS.md "Release preflight".
# ------------------------------------------------------------------------------------------------
$RECEIPTS_PATH = Join-Path $ROOT ".claude\receipts.json"

# Paths that are DERIVED from source by a generator and gated by CI (tentacle's parity job).
# They are excluded from the receipt hash: if the source is unchanged their content is
# determined, so regenerating them certifies nothing new -- and including them made every
# refresh void a receipt for a tree whose code had not moved. Git pathspec magic: `:!X` is
# anchored at the repo root (it does not match `sub/X`).
$GENERATED_PATHS = @('docs/PARITY_AUDIT.md', 'docs/PARITY_SURFACE.md')
$GENERATED_PATHSPEC = @($GENERATED_PATHS | ForEach-Object { ":!$_" })

function Get-TreeHash {
    # Content-addressed hash of the SOURCE tree: a real git tree object, built in a
    # throwaway index from the working tree with the generated paths excluded.
    # One sha, no text hashing -- so unlike the previous md5-of-`git diff` this is
    # immune to the host's console encoding (git emits the sha as ASCII), hashes
    # untracked files by CONTENT rather than name+size+mtime, and is unchanged by a
    # commit that touches only generated files.
    param([string]$RepoPath)
    Push-Location $RepoPath
    $prevIndex = $env:GIT_INDEX_FILE
    $indexFile = $null
    try {
        $gitDir = (git rev-parse --git-dir 2>$null)
        if (-not $gitDir) { return $null }
        if (-not [System.IO.Path]::IsPathRooted($gitDir)) {
            $gitDir = Join-Path (Get-Location).Path $gitDir
        }
        $indexFile = Join-Path $gitDir "receipt-index"
        # The env var is process-wide: every later git call in this session would
        # silently operate on the throwaway index if it leaked, so it is restored in
        # `finally` no matter how this function exits.
        $env:GIT_INDEX_FILE = $indexFile
        git read-tree --empty 2>$null | Out-Null
        # A file git cannot read (one a sync client or editor holds) fails the add,
        # and write-tree would then hash the EMPTY tree -- a key a receipt could be
        # recorded under while covering nothing. No hash is the only honest answer.
        $addOut = @(git add -A -- . $GENERATED_PATHSPEC 2>&1)
        if ($LASTEXITCODE -ne 0) {
            $why = @($addOut | ForEach-Object { "$_" } | Where-Object { $_ -match 'error|fatal' })
            Write-Err "Cannot hash the source tree of $RepoPath`: git add failed ($($why -join '; '))"
            return $null
        }
        $sha = (git write-tree 2>$null)
        if (-not $sha) { return $null }
        return $sha.Trim().Substring(0, 12)
    }
    finally {
        if ($prevIndex) { $env:GIT_INDEX_FILE = $prevIndex } else { Remove-Item Env:GIT_INDEX_FILE -ErrorAction SilentlyContinue }
        if ($indexFile) { Remove-Item -LiteralPath $indexFile -Force -ErrorAction SilentlyContinue }
        Pop-Location
    }
}

function Invoke-RepoGate {
    # One python gate over $Names (repo folders under $Root), its report echoed. $true when the
    # trees are clean; $false on a finding and on a check that could not run - a pushed or
    # published tree cannot be recalled, so an unanswered check stops the run as surely as a
    # failed one.
    param(
        [string]$Label,
        [string]$Script,
        [string[]]$GateArgs,
        [string[]]$Names
    )
    if (-not $Names) { return $true }
    if (-not (Test-Path -LiteralPath $Script)) {
        Write-Err "$Label gate missing: $Script"
        return $false
    }
    # Checked first: a python that cannot start leaves $LASTEXITCODE as the previous native
    # command left it, and a stale 0 would pass a check that never ran.
    if (-not (Get-Command $PYTHON -CommandType Application -ErrorAction SilentlyContinue)) {
        Write-Err "$Label gate cannot run: no python on PATH"
        return $false
    }
    $report = & $PYTHON $Script @GateArgs @Names 2>&1
    $code = $LASTEXITCODE
    foreach ($line in @($report)) { Write-Host "  $line" }
    if ($code -eq 0) { return $true }
    Write-Err "$Label gate failed (exit $code): nothing was committed, pushed or released"
    return $false
}

function Get-MemberRepos {
    # Every repo checked out under *Root*: a child folder holding .git. A hidden
    # folder is tooling state, never a unit (.claude keeps the ledgers' history in
    # a repo of its own: workspace.json's membership rule, as the scripts read it).
    param([string]$Root)
    return @(Get-ChildItem -Directory $Root | Where-Object {
        -not $_.Name.StartsWith('.') -and (Test-Path (Join-Path $_.FullName ".git"))
    })
}

function Test-PublicHygiene {
    # The public-hygiene gate: scripts/check_public_hygiene.py over $Names. A machine with no
    # private denylist skips the identifier scan (the script reports SKIP) and still fails on a
    # machine path inside a sample binary. -Script and -Denylist exist for tests; the real
    # denylist lives outside every repo.
    param(
        [string]$Root,
        [string[]]$Names,
        [string]$Script = (Join-Path $PSScriptRoot "scripts\check_public_hygiene.py"),
        [string]$Denylist = ""
    )
    # --public-only: a run hands over every repo it touches (-All takes the private ones
    # too), and a private repo may name clients.
    $gateArgs = @("--workspace", $Root, "--public-only")
    if ($Denylist) { $gateArgs += @("--denylist", $Denylist) }
    return Invoke-RepoGate "Public hygiene" $Script $gateArgs $Names
}

function Test-EnglishOnly {
    # The English-only gate: scripts/check_english_only.py over $Names, so non-English text
    # stops the release instead of reddening the next m3trik push. -Script exists for tests.
    param(
        [string]$Root,
        [string[]]$Names,
        [string]$Script = (Join-Path $PSScriptRoot "scripts\check_english_only.py")
    )
    return Invoke-RepoGate "English-only" $Script @("--workspace", $Root) $Names
}

function Test-Lint {
    # Each package's own CI lint (scripts/check_lint.py over $Names): the `ruff check` commands
    # its workflows run, read from them and run here with the pinned linter, before anything is
    # committed. Branch protection does not require every repo's Lint job, so a release merged
    # with it red and its publish, which runs the same job, then failed with the version
    # already on main (pythontk 0.27.0). A linter this machine lacks, or one that is not the
    # pinned version, is no answer and stops the run too. -Script exists for tests.
    param(
        [string]$Root,
        [string[]]$Names,
        [string]$Script = (Join-Path $PSScriptRoot "scripts\check_lint.py")
    )
    return Invoke-RepoGate "Lint" $Script @("--workspace", $Root) $Names
}

function Test-UnitySamples {
    # unitytk's samples against a fresh export of their recipes: scripts/sync_unity_samples.py
    # --check, which drives a headless mayapy it launches. It runs here, on the releasing machine,
    # never in CI (no Maya); a machine without Maya fails it (exit 2) rather than passing it.
    # Its script is the run's own ($M3TRIK_SCRIPTS, from -Root): a hermetic run (-Root <temp>)
    # has none and skips the gate, never reaching the real workspace's export -- which launches
    # mayapy, and stalled this repo's stubbed release tests. -Script exists for tests.
    param([string]$Script = "")
    if (-not $Script) {
        $Script = Join-Path $M3TRIK_SCRIPTS "sync_unity_samples.py"
        if (-not (Test-Path -LiteralPath $Script)) {
            Write-Host "  Unity samples: no $Script in this run's root, nothing to check" -ForegroundColor DarkGray
            return $true
        }
    }
    if (-not (Test-Path -LiteralPath $Script)) {
        Write-Err "Unity samples gate missing: $Script"
        return $false
    }
    if (-not (Get-Command $PYTHON -CommandType Application -ErrorAction SilentlyContinue)) {
        Write-Err "Unity samples gate cannot run: no python on PATH"
        return $false
    }
    $report = & $PYTHON $Script --check 2>&1
    $code = $LASTEXITCODE
    foreach ($line in @($report)) { Write-Host "  $line" }
    if ($code -eq 0) { return $true }
    Write-Err "Unity samples gate failed (exit $code): run python m3trik/scripts/sync_unity_samples.py where Maya is installed and commit unitytk's samples; nothing was committed, pushed or released"
    return $false
}

function Get-UnitySampleProducers {
    # The packages of $Names whose release Test-UnitySamples gates: those that export unitytk's
    # samples (the recipes run pythontk's and mayatk's Scene Exporter), and none unless the run
    # merges for real.
    param([string[]]$Names, [bool]$Merge, [bool]$DryRun)
    if (-not $Merge -or $DryRun) { return @() }
    return @($Names | Where-Object { @("pythontk", "mayatk") -contains $_ })
}

function Test-LineBudget {
    # The line budget (workspace.json line_budget): the ecosystem set's source lines, $Names as
    # this run would commit them and every other package as committed, refused past the
    # ceiling, so growth is a decision with a CHANGELOG line rather than a drift.
    # scripts/check_context_budget.py --line-budget over $Names; -Script exists for tests.
    param(
        [string]$Root,
        [string[]]$Names,
        [string]$Script = (Join-Path $PSScriptRoot "scripts\check_context_budget.py")
    )
    return Invoke-RepoGate "Line budget" $Script @("--line-budget", "--workspace", $Root) $Names
}

function Test-LayoutGuardrails {
    # The layout's guardrails (CODE_STANDARD sections 3 and 5) over $Names: scripts/check_layers.py
    # (layer order, the product and role rules), check_dcc_twins.py's written-once rule,
    # check_idioms.py (section 6: a line whose work a library function owns) and
    # check_saved_names.py (each .ui stem's widget names, the SceneRecords keys) -- the checks
    # each package's pull request runs, here before anything is committed or pushed. The
    # release loop calls it per package. -Layers, -Twins, -Idioms and -Saved exist for tests.
    param(
        [string]$Root,
        [string[]]$Names,
        [string]$Layers = (Join-Path $PSScriptRoot "scripts\check_layers.py"),
        [string]$Twins = (Join-Path $PSScriptRoot "scripts\check_dcc_twins.py"),
        [string]$Idioms = (Join-Path $PSScriptRoot "scripts\check_idioms.py"),
        [string]$Saved = (Join-Path $PSScriptRoot "scripts\check_saved_names.py")
    )
    if (-not (Invoke-RepoGate "Layer rules" $Layers @("--check", "--workspace", $Root) $Names)) {
        return $false
    }
    if (-not (Invoke-RepoGate "Written once" $Twins @("--check", "--written-once", "--workspace", $Root) $Names)) {
        return $false
    }
    if (-not (Invoke-RepoGate "Idioms" $Idioms @("--check", "--workspace", $Root) $Names)) {
        return $false
    }
    return Invoke-RepoGate "Saved names" $Saved @("--check", "--workspace", $Root) $Names
}

function Get-TreeDiffPaths {
    # The repo-relative paths that differ between two Get-TreeHash trees. Both are real
    # tree objects Get-TreeHash wrote into the object store, so the abbreviated shas
    # resolve. Two DIFFERENT trees always differ in at least one path, so an empty
    # answer for two different hashes means the diff itself could not run.
    param([string]$RepoPath, [string]$From, [string]$To)
    return @(git -C $RepoPath -c core.quotepath=off diff --name-only --no-renames $From $To 2>$null |
        Where-Object { $_ })
}

function Get-FileAges {
    # Minutes since each of $Paths (repo-relative) was written, newest first. A path
    # that is no longer a file (deleted) keeps Minutes = $null and sorts last, so a
    # deletion is still named. -WithinMinutes keeps only files written that recently.
    param(
        [string]$RepoPath,
        [string[]]$Paths,
        [int]$WithinMinutes = 0
    )
    $now = (Get-Date).ToUniversalTime()
    $rows = foreach ($p in $Paths) {
        $fi = Get-Item -LiteralPath (Join-Path $RepoPath $p) -ErrorAction SilentlyContinue
        $age = $null
        if ($fi -and -not $fi.PSIsContainer) { $age = ($now - $fi.LastWriteTimeUtc).TotalMinutes }
        if ($WithinMinutes -gt 0 -and ($null -eq $age -or $age -ge $WithinMinutes)) { continue }
        $minutes = $null
        if ($null -ne $age) { $minutes = [math]::Round($age, 1) }
        [pscustomobject]@{ Path = $p; Minutes = $minutes }
    }
    return @($rows | Sort-Object { if ($null -eq $_.Minutes) { [double]::MaxValue } else { $_.Minutes } })
}

function Write-ChangedFiles {
    # $Files (Get-FileAges rows) under $Heading, eight at most: the evidence of who is
    # writing a tree, shown by the receipt gate and by Assert-GatedTree alike.
    param([string]$Heading, [object[]]$Files)
    Write-Host "    $Heading" -ForegroundColor Yellow
    foreach ($f in ($Files | Select-Object -First 8)) {
        $age = "deleted".PadLeft(13)
        if ($null -ne $f.Minutes) { $age = "$($f.Minutes.ToString().PadLeft(5)) min ago" }
        Write-Host "      $age  $($f.Path)" -ForegroundColor DarkGray
    }
    if ($Files.Count -gt 8) {
        Write-Host "      ... and $($Files.Count - 8) more" -ForegroundColor DarkGray
    }
}

function Get-RecentlyModifiedFiles {
    <#
      Changed files whose mtime is within $WithinMinutes. Used ONLY to explain a
      failed receipt gate: a receipt is keyed on the tree hash, so a concurrent
      writer already invalidates it -- but "no tests receipt" reads identically
      to "you never ran the suite", and the fix for those two is opposite (wait
      vs. run). Generated paths are excluded: regenerating the parity docs
      immediately before a release is the NORMAL flow and would otherwise make
      every clean release look like a collision.
    #>
    param(
        [string]$RepoPath,
        [int]$WithinMinutes = 15
    )
    Push-Location $RepoPath
    try {
        $paths = @(git status --porcelain 2>$null | ForEach-Object {
                # Porcelain v1: 2 status chars + space, then the path. A rename
                # reads "R  old -> new"; the post-rename path is what exists.
                $p = $_.Substring(3).Trim('"')
                if ($p -match ' -> ') { $p = ($p -split ' -> ')[-1] }
                $p
            })
    }
    finally { Pop-Location }
    $paths = @($paths | Where-Object { $GENERATED_PATHS -notcontains $_ })
    return (Get-FileAges $RepoPath $paths -WithinMinutes $WithinMinutes)
}

function Read-Receipts {
    $map = @{}
    if (-not (Test-Path $RECEIPTS_PATH)) { return $map }
    try {
        $obj = Get-Content $RECEIPTS_PATH -Raw | ConvertFrom-Json
        foreach ($p in $obj.PSObject.Properties) { $map[$p.Name] = $p.Value }
    } catch {}
    return $map
}

function Save-Receipts {
    param([hashtable]$Map)
    $dir = Split-Path $RECEIPTS_PATH -Parent
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    if ($Map.Count -eq 0) {
        $json = "{}"
    } else {
        $out = New-Object PSObject
        foreach ($k in ($Map.Keys | Sort-Object)) {
            $out | Add-Member -NotePropertyName $k -NotePropertyValue $Map[$k]
        }
        $json = $out | ConvertTo-Json -Depth 4
    }
    [System.IO.File]::WriteAllText($RECEIPTS_PATH, $json, (New-Object System.Text.UTF8Encoding $false))
}

function Write-ReceiptEntry {
    param([string]$PackageName, [string]$RepoPath, [string[]]$Checks)
    $hash = Get-TreeHash $RepoPath
    if (-not $hash) { return $null }
    $key = "$PackageName@$hash"
    $map = Read-Receipts
    $entry = if ($map.ContainsKey($key)) { $map[$key] } else { New-Object PSObject }
    $now = [DateTime]::UtcNow.ToString('o')
    foreach ($c in $Checks) {
        $entry | Add-Member -NotePropertyName $c -NotePropertyValue $now -Force
    }
    $map[$key] = $entry
    # Prune entries whose every check is stale beyond any plausible validity window.
    $cutoff = [DateTime]::UtcNow.AddDays(-30)
    foreach ($k in @($map.Keys)) {
        $live = $false
        foreach ($p in $map[$k].PSObject.Properties) {
            try { if ([DateTime]::Parse($p.Value).ToUniversalTime() -gt $cutoff) { $live = $true; break } } catch {}
        }
        if (-not $live) { $map.Remove($k) }
    }
    Save-Receipts $map
    return $key
}

function Test-Receipt {
    param(
        [string]$PackageName,
        [string]$RepoPath,
        [string]$Check,
        [string]$TreeHash  # optional precomputed hash (avoids recomputation)
    )
    if (-not $TreeHash) { $TreeHash = Get-TreeHash $RepoPath }
    if (-not $TreeHash) { return $false }
    $map = Read-Receipts
    $key = "$PackageName@$TreeHash"
    if (-not $map.ContainsKey($key)) { return $false }
    $prop = $map[$key].PSObject.Properties[$Check]
    if (-not $prop) { return $false }
    try {
        $ts = [DateTime]::Parse($prop.Value).ToUniversalTime()
        return (([DateTime]::UtcNow - $ts).TotalDays -le $ReceiptMaxAgeDays)
    } catch { return $false }
}

function Copy-ReceiptsToTree {
    # Re-key a package's EXISTING receipts from one tree hash to another. Used by
    # Prepare right after its own `Release X.Y.Z` commit: the version line and
    # the floor pins change the source hash, but the delta is push.ps1's own
    # mechanical edit on a tree whose review + tests it just verified. Without
    # this, a re-run after an abort would fail its own gate with "no receipt for
    # the current tree" - for a tree push.ps1 built. Only receipts that exist are
    # carried (timestamps included): NOTHING is manufactured, so a -SkipReview run
    # cannot leave behind a receipt a later strict run would trust. A package the
    # gate exempted (no delta of its own) gets no receipt here either - its
    # re-run is covered by Test-MechanicalDelta instead.
    param([string]$PackageName, [string]$FromHash, [string]$ToHash)
    if (-not $FromHash -or -not $ToHash -or $FromHash -eq $ToHash) { return }
    $map = Read-Receipts
    $fromKey = "$PackageName@$FromHash"
    if (-not $map.ContainsKey($fromKey)) { return }
    $map["$PackageName@$ToHash"] = $map[$fromKey]
    Save-Receipts $map
}

function Test-MechanicalDelta {
    # True when everything that puts dev ahead of origin/main is push.ps1's own
    # work: every commit is a `Release X.Y.Z` and the working tree is clean. That
    # is the state a cascade-extra package (no code change, only a floor ratchet)
    # is left in when a run aborts between Prepare and Merge. Such a delta was
    # exempt from the receipt gate BEFORE Prepare touched it, and nothing a human
    # wrote has been added since, so it stays exempt - honestly, without a
    # receipt being invented for it. An absorbed "Update" commit or any other
    # human commit in the range makes this false, and the gate applies.
    param([string]$RepoPath)
    Push-Location $RepoPath
    try {
        if (git status --porcelain 2>$null) { return $false }
        $subjects = @(git log --pretty=%s origin/main..dev 2>$null)
        if ($subjects.Count -eq 0) { return $false }
        foreach ($s in $subjects) {
            if ($s -notmatch '^Release \d+\.\d+\.\d+$') { return $false }
        }
        return $true
    }
    finally { Pop-Location }
}

function Get-GateVerdict {
    # The release gate's judgement of $PackageName's tree AS IT IS NOW: the one rule the
    # pre-pass applies before any mutation, and Assert-GatedTree applies again when the
    # tree moves mid-run. Returns @{ Hash; HasDelta; Exempt; Missing }:
    #   Hash      the source-tree hash judged (what a receipt keys on)
    #   HasDelta  dirty, unpushed, or ahead of origin/main
    #   Class     Test-ReleaseDelta's class of that delta ('none' without one)
    #   Exempt    why no receipt is needed ($null when one is): only an ARTIFACT delta
    #             needs review + tests, and push.ps1's own Release commit needs neither
    #   Missing   the receipts the gate demands and this tree lacks ("tests" is never
    #             demanded under -SkipTestsReceipt, which waives it)
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    Push-Location $RepoPath
    try {
        git fetch origin main dev --quiet 2>&1 | Out-Null
        $dirty = [bool](git status --porcelain 2>$null)
        $ahead = 0
        $a = git rev-list --count origin/dev..dev 2>$null
        if ($a) { $ahead = [int]$a }
        $mainDelta = 0
        $m = git rev-list --count origin/main..dev 2>$null
        if ($m) { $mainDelta = [int]$m }
    }
    finally { Pop-Location }
    $verdict = @{ Hash = (Get-TreeHash $RepoPath); HasDelta = $true; Class = 'none'; Exempt = $null; Missing = @() }
    if (-not ($dirty -or $ahead -gt 0 -or $mainDelta -gt 0)) {
        $verdict.HasDelta = $false
        $verdict.Exempt = "has nothing to release"
        return $verdict
    }
    # A CI-only or CHANGELOG-only delta merges without a version (or not at all) and
    # never reaches PyPI.
    $verdict.Class = Test-ReleaseDelta $PackageName $RepoPath $Versions
    if ($verdict.Class -ne 'artifact') {
        $verdict.Exempt = "delta is $($verdict.Class)"
        return $verdict
    }
    if (Test-MechanicalDelta $RepoPath) {
        $verdict.Exempt = "is ahead only by push.ps1's own Release commit"
        return $verdict
    }
    $checks = @('review')
    # A package with a local status gets its suite evidence from that run, on the release
    # head itself (Confirm-LocalStatus), never from a receipt.
    $localStatus = $LOCAL_STATUSES -and $LOCAL_STATUSES.ContainsKey($PackageName)
    if (-not $SkipTestsReceipt -and -not $localStatus) { $checks += 'tests' }
    foreach ($c in $checks) {
        if (-not (Test-Receipt -PackageName $PackageName -RepoPath $RepoPath -Check $c -TreeHash $verdict.Hash)) {
            $verdict.Missing += $c
        }
    }
    return $verdict
}

# The source tree the release gate judged, per package: pinned by the pre-pass for EVERY
# strict package in the run (gated or exempt), then moved only by push.ps1's own edit
# (Set-GatedTree) and by a re-judgement that passes. Empty when the gate did not run
# (-SkipReview, or no -Strict -Merge), so those runs commit as they always have.
$GATED_TREES = @{}
# The packages Assert-GatedTree refused this run, so the summary names the cause.
$TREE_REFUSED = @{}

function Set-GatedTree {
    # Re-pin $PackageName to its tree as it is NOW. Called only right after push.ps1's
    # own edit (the version line, the floors), so that edit is never judged as someone
    # else's -- and the pin then holds the tree the Release commit is built from.
    # Returns the new pin; $null when the package is not pinned (or cannot be hashed,
    # which the next Assert-GatedTree refuses).
    param([string]$PackageName, [string]$RepoPath)
    if (-not $GATED_TREES.ContainsKey($PackageName)) { return $null }
    $GATED_TREES[$PackageName] = Get-TreeHash $RepoPath
    return $GATED_TREES[$PackageName]
}

function Assert-GatedTree {
    # $true when $PackageName's source tree is still the one the release gate judged.
    # Called before each step that sweeps the working tree into a commit with
    # `git add -A` (the absorb before sync, the Release commit, the absorb before push)
    # and before push.ps1's own version/floor edit, which Set-GatedTree then pins.
    #
    # The gate runs ONCE, before any mutation, and a release then spends minutes in other
    # packages' publish waits. A session that edits a tree in that window used to be swept
    # into a commit and published with no receipt for what shipped (2026-09-26 uitk 1.5.3;
    # 2026-10-12 mayatk 0.24.0, a bridge fix committed by the absorb and a test edit by the
    # "Update" absorb after the Release commit). So a moved tree is judged AGAIN, by the
    # gate's own rule: a receipted package voids on any source edit, exactly as its receipt
    # key does; an exempt one stays exempt only while its delta does. A tree the gate would
    # refuse is refused here, naming what changed since the gate ran and when -- with
    # nothing committed for it. So is a tree that cannot be hashed: what cannot be compared
    # cannot be passed. What remains is the second between a check and its commit.
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    if (-not $GATED_TREES.ContainsKey($PackageName)) { return $true }
    $pinned = $GATED_TREES[$PackageName]
    $now = Get-TreeHash $RepoPath
    if (-not $now) {
        $TREE_REFUSED[$PackageName] = $true
        Write-Header "Release gate: $PackageName cannot be checked"
        Write-Err "$PackageName's tree could not be hashed (above), so it cannot be compared with the tree the release gate passed; refusing to commit it."
        Write-Host "  Usually a file another process holds open. Re-run this same command once it is free." -ForegroundColor Yellow
        return $false
    }
    if ($now -eq $pinned) { return $true }
    # No pin to diff against (the pre-pass could not hash this tree): judge it as it is.
    $moved = @()
    if ($pinned) { $moved = @(Get-TreeDiffPaths $RepoPath $pinned $now) }
    $verdict = Get-GateVerdict $PackageName $RepoPath $Versions
    if ($verdict.Hash -and ($verdict.Exempt -or $verdict.Missing.Count -eq 0)) {
        $why = "has valid receipts ($PackageName@$($verdict.Hash))"
        if ($verdict.Exempt) { $why = "$($verdict.Exempt) (exempt)" }
        Write-Skip "Review gate: $PackageName changed after the gate ran; its new tree $why"
        $GATED_TREES[$PackageName] = $verdict.Hash
        return $true
    }
    $TREE_REFUSED[$PackageName] = $true
    Write-Header "Release gate: $PackageName changed mid-run"
    Write-Err "$PackageName changed after the release gate passed it ($pinned -> $now); refusing to commit it."
    if (-not $verdict.Hash) {
        Write-Err "Its tree could not be hashed again to judge it (above)."
    }
    foreach ($c in @($verdict.Missing | Where-Object { $verdict.Hash })) {
        Write-Err "No $c receipt for the current tree of: $PackageName@$($verdict.Hash)"
    }
    if ($moved.Count -gt 0) {
        Write-ChangedFiles "$($moved.Count) file(s) changed since the gate ran:" (Get-FileAges $RepoPath $moved)
    } elseif ($pinned) {
        Write-Host "    (the changed files could not be listed: git diff $pinned $now failed)" -ForegroundColor DarkGray
    }
    Write-Host @"
  Another session is editing this tree. Committing it now would release that session's
  in-progress work (every commit here is ``git add -A``), and a release cannot be recalled.
  WAIT for it to settle, then review and test the tree, record:
    .\m3trik\push.ps1 -RecordReceipt review,tests -Packages $PackageName
  and re-run this same push command: every phase resumes where this one stopped.
"@ -ForegroundColor Yellow
    return $false
}

function Get-RepoSlugFromOriginUrl {
    param([string]$OriginUrl)

    if (-not $OriginUrl) {
        return $null
    }
    if ($OriginUrl -match "github\.com[:/](?<slug>[^/]+/[^/]+?)(?:\.git)?$") {
        return $Matches["slug"]
    }
    return $null
}

function Get-PypiProjectName {
    param([string]$PackageName)

    # The tentacle repo publishes as tentacletk
    if ($PackageName -eq "tentacle") { return "tentacletk" }
    return $PackageName
}

function Get-PypiVersions {
    # Every version the SIMPLE index lists for a project, yanked ones included.
    # This is the surface pip actually resolves against: the JSON API
    # (`/pypi/<name>/json`) updates ahead of it after an upload, so gating there
    # let the cascade proceed while a downstream workflow's `pip install
    # <pkg>>=<ver>` still failed with "No matching distribution found" (measured
    # 2026-08-13: the old gate confirmed uitk==1.3.76 while /simple/uitk/ still
    # listed 1.3.73). Yanked releases are deliberately kept: a yanked version's
    # filename is still TAKEN on PyPI, so stepping the next release from a list
    # that hid it would land on a number the upload then rejects.
    # Returns $null (not an empty list) when the index cannot be read, so a
    # caller can tell "offline" from "no releases".
    param([string]$ProjectName)
    try {
        # PEP 503 name normalization: lowercase; runs of ., -, _ collapse to -.
        $normalized = $ProjectName.ToLowerInvariant() -replace '[-_.]+', '-'
        $url = "https://pypi.org/simple/$normalized/"
        $data = Invoke-RestMethod -Uri $url -Method Get -ErrorAction Stop -Headers @{
            Accept = "application/vnd.pypi.simple.v1+json"
        }
        # PS 5.1 only auto-parses recognized JSON content types; the vendored
        # +json type may come back as a raw string.
        if ($data -is [string]) { $data = $data | ConvertFrom-Json }
        if (-not $data) { return $null }
        if ($data.versions) { return @($data.versions | ForEach-Object { [string]$_ }) }
        # Strict PEP 691 v1.0 indexes may omit the PEP 700 `versions` key and
        # only list `files`; recover the versions from the filenames. PEP 427
        # wheels and PEP 625 sdists both use `{name}-{version}` followed by `-`
        # (wheel) or the archive suffix (sdist).
        $found = @{}
        foreach ($f in @($data.files)) {
            if ($f.filename -and ($f.filename -match '^[^-]+-(?<ver>[0-9][^-]*?)(?:-|\.tar\.gz$|\.zip$)')) {
                $found[$Matches['ver']] = $true
            }
        }
        return @($found.Keys)
    }
    catch {
        return $null
    }
}

function Test-PypiHasVersion {
    param(
        [string]$ProjectName,
        [string]$Version
    )
    $versions = Get-PypiVersions $ProjectName
    # Offline or rate-limited: fail safe in strict merge mode unless explicitly skipped.
    if ($null -eq $versions) { return $false }
    return @($versions) -contains $Version
}

function ConvertTo-VersionOrNull {
    # [version] parsing that swallows the non-semver strings PyPI can list
    # (pre-releases, post-releases, 2-part versions) instead of throwing.
    param([string]$Text)
    if ($Text -match '^\d+\.\d+\.\d+$') {
        try { return [version]$Text } catch { return $null }
    }
    return $null
}

function Get-PypiMaxVersion {
    # Highest 3-part version on the simple index, yanked included (see
    # Get-PypiVersions). $null when the index cannot be read or lists nothing.
    param([string]$ProjectName)
    $versions = Get-PypiVersions $ProjectName
    if ($null -eq $versions) { return $null }
    $max = $null
    foreach ($v in $versions) {
        $parsed = ConvertTo-VersionOrNull $v
        if ($parsed -and (-not $max -or $parsed -gt $max)) { $max = $parsed }
    }
    if ($max) { return $max.ToString() }
    return $null
}

function Get-ReleaseTags {
    # Every `vX.Y.Z` tag on ORIGIN, as [version] objects, ascending. Read with
    # `ls-remote` - a remote query, so no fetch is needed and a stale local tag
    # never misleads. Annotated tags list twice (`v1.2.3` and `v1.2.3^{}`);
    # both collapse to one entry.
    param([string]$RepoPath)
    Push-Location $RepoPath
    try {
        $found = @{}
        foreach ($line in @(git ls-remote --tags origin 'v*' 2>$null)) {
            if ($line -match 'refs/tags/v(?<ver>\d+\.\d+\.\d+)(\^\{\})?$') {
                $parsed = ConvertTo-VersionOrNull $Matches['ver']
                if ($parsed) { $found[$parsed.ToString()] = $parsed }
            }
        }
        return @($found.Values | Sort-Object)
    }
    finally { Pop-Location }
}

function Get-HighestReleaseTag {
    # Highest `vX.Y.Z` tag on origin. The second source of truth for "what is
    # published": a tag is pushed only after PyPI shows the version (Finalize),
    # so it is never ahead of PyPI, and it closes the window where the index
    # lags a just-finished publish. Under -SkipPypiCheck it is the ONLY source.
    param([string]$RepoPath)
    $tags = Get-ReleaseTags $RepoPath
    if ($tags.Count -eq 0) { return $null }
    return $tags[-1].ToString()
}

function Wait-PypiHasVersion {
    # PyPI's API can lag a fresh twine upload (CDN propagation), so a single
    # Test-PypiHasVersion probe right after a publish can false-negative.
    # Poll with a bounded window instead of failing immediately — the old
    # workaround was re-running the cascade with -SkipPypiCheck, which drops
    # the installability guard entirely.
    param(
        [string]$ProjectName,
        [string]$Version,
        [int]$TimeoutSeconds = 180,
        [int]$PollSeconds = 10
    )

    if (Test-PypiHasVersion $ProjectName $Version) { return $true }
    $elapsed = 0
    while ($elapsed -lt $TimeoutSeconds) {
        Write-Host "    Waiting for PyPI to show $ProjectName==$Version... ($elapsed/$TimeoutSeconds seconds)" -ForegroundColor Gray
        Start-Sleep -Seconds $PollSeconds
        $elapsed += $PollSeconds
        if (Test-PypiHasVersion $ProjectName $Version) {
            Write-Success "PyPI shows $ProjectName==$Version"
            return $true
        }
    }
    return $false
}

# ------------------------------------------------------------------------------------------------
# Versioning — one release = one version = one commit.
#
# The release version is decided ONCE, up front, from what is PUBLISHED — never from the
# file. Three independent bumpers used to act on each release (the post-publish bump-dev
# bot, an "auto-bump" that incremented whatever the file said, and a second bump inside
# the pin sync), so every release burned 2-3 version numbers: PyPI showed pythontk
# 0.9.26 -> 0.9.28 -> 0.9.30 and uitk 1.3.87 -> 1.3.90 -> 1.3.93 with total regularity,
# and `pythontk>=0.9.29` was a legal floor that resolved to nothing.
# ------------------------------------------------------------------------------------------------

function Get-PublishedVersion {
    # "What is installable" for one package: the max of the simple index and the
    # highest v* tag on origin. $null only when BOTH are unavailable.
    param([string]$PackageName, [string]$RepoPath)
    $candidates = @()
    if (-not $SkipPypiCheck) {
        $fromIndex = Get-PypiMaxVersion (Get-PypiProjectName $PackageName)
        if ($fromIndex) { $candidates += $fromIndex }
    }
    $fromTag = Get-HighestReleaseTag $RepoPath
    if ($fromTag) { $candidates += $fromTag }
    $max = $null
    foreach ($c in $candidates) {
        $parsed = ConvertTo-VersionOrNull $c
        if ($parsed -and (-not $max -or $parsed -gt $max)) { $max = $parsed }
    }
    if ($max) { return $max.ToString() }
    return $null
}

function Get-PublishedVersions {
    # Version map for the strict set: what each package's consumers can install
    # RIGHT NOW. A package's own entry is refreshed to its released version as
    # it finalizes in this run, so a downstream pin targets the version that was
    # actually just published.
    $versions = @{}
    foreach ($pkg in $STRICT_PACKAGES) {
        $repoPath = Join-Path $ROOT $pkg
        if (-not (Test-Path (Join-Path $repoPath ".git"))) { continue }
        $published = Get-PublishedVersion $pkg $repoPath
        if ($published) { $versions[$pkg] = $published }
    }
    return $versions
}

function Step-PatchVersion {
    param([string]$Version)
    $parts = $Version -split '\.'
    $parts[2] = [int]$parts[2] + 1
    return "$($parts[0]).$($parts[1]).$($parts[2])"
}

function Resolve-PublishedVersion {
    # This RUN's view of what is published: the run's version map first (seeded
    # by Get-PublishedVersions, refreshed by Finalize as packages release, so a
    # downstream package sees the upstream version this run just cut), falling
    # back to the index/tag maximum. $null when nothing authoritative is
    # reachable -- every caller refuses rather than guesses.
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    if ($Versions -and $Versions.ContainsKey($PackageName) -and $Versions[$PackageName]) {
        return $Versions[$PackageName]
    }
    return (Get-PublishedVersion $PackageName $RepoPath)
}

function Resolve-ReleaseVersion {
    # The version this release will carry.
    #   published = the run's version map entry (Get-PublishedVersions at start,
    #               refreshed by Finalize as packages release in this run), or
    #               max(simple index incl. yanked, highest v* tag) when absent
    #   local     = __version__ on dev
    #   release   = local > published ? (local on the index ? Step(local) : local)
    #             : Step(published)
    # A hand-edited __version__ ABOVE the published one is a deliberate minor or
    # major bump and is honored as-is; anything else steps the patch from what is
    # published. `local > published` alone is not enough: a stale index can make
    # a just-published version look unpublished, and re-releasing it would merge
    # code to main that PyPI's copy does not have (publish.yml's exact-membership
    # probe then silently skips the upload). And a local version the index DOES
    # list is published -- it reached PyPI after the map was read -- so the
    # release steps past it: stepping from the stale map would land back on it.
    # Returns $null when nothing authoritative is reachable - the caller refuses
    # rather than guesses.
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    $published = Resolve-PublishedVersion $PackageName $RepoPath $Versions
    if (-not $published) { return $null }
    $localText = Get-PackageVersion $RepoPath
    $local = ConvertTo-VersionOrNull $localText
    $pub = [version]$published
    if ($local -and $local -gt $pub) {
        $onIndex = $false
        if (-not $SkipPypiCheck) {
            $onIndex = Test-PypiHasVersion (Get-PypiProjectName $PackageName) $localText
        }
        if (-not $onIndex) { return $localText }
        return (Step-PatchVersion $localText)
    }
    return (Step-PatchVersion $published)
}

function Get-RequiredBump {
    # The smallest release this package's delta may ship as, from the script
    # that already computes it: @{ bump = 'minor'|'patch'; reasons = @(...) }.
    #
    # Asked of `check_api_surface.py --semver` rather than re-derived here: it
    # owns what counts as a removal (it separates a genuine removal from a hoist,
    # and exempts exec-templates), and a second opinion in PowerShell would drift
    # from its `--changes` report, which explains the release. It reads SOURCE
    # against the published version's tree (tag v$Published), so it is safe to
    # ask before anything is mutated.
    #
    # @{ failed = <why>; detail = <its stderr> } when it gives no verdict: it
    # failed, its output does not parse, or it has no baseline (exit 2: the tag
    # names no commit here, as in a checkout that never fetched it). Each is a
    # refusal: read as a clean patch, a missing tag shipped a removal unseen.
    # $null only when the script is absent (a hermetic -Root run): nothing to ask.
    param([string]$PackageName, [string]$Published)
    $gen = Join-Path $M3TRIK_SCRIPTS "check_api_surface.py"
    if (-not (Test-Path $gen)) { return $null }
    $since = @()
    if ($Published) { $since = @('--since', "v$Published") }
    # stdout is the JSON; stderr (advisories, a traceback, why there is no
    # verdict) is kept apart so it can be shown, never parsed.
    $all = @(& $PYTHON $gen $PackageName --semver @since 2>&1)
    $code = $LASTEXITCODE
    $detail = @($all | Where-Object { $_ -is [System.Management.Automation.ErrorRecord] } | ForEach-Object { $_.ToString() })
    $raw = @($all | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] } | ForEach-Object { "$_" })
    $row = $null
    try { $row = @(($raw -join "`n") | ConvertFrom-Json)[0] } catch { $row = $null }
    if ($row -and $row.baseline -and ([string]$row.baseline).StartsWith('none')) {
        return @{ failed = "no baseline: $($row.baseline)"; detail = $detail }
    }
    # Exit 1 with a verdict is the script refusing a removal its notice still
    # holds (`held`): a verdict to act on, never a failure to give one.
    $held = @()
    if ($row -and $row.bump -and $row.held) { $held = @($row.held | Where-Object { $_ }) }
    if ($code -ne 0 -and -not ($code -eq 1 -and $held.Count -gt 0)) {
        return @{ failed = "check_api_surface.py exited $code"; detail = $detail }
    }
    if (-not $row -or -not $row.bump) {
        return @{ failed = 'check_api_surface.py printed no verdict'; detail = $detail + $raw }
    }
    # unaccounted: removals with no ptk.Deprecation alias and no MOVED_NAMES entry. A script
    # predating the field leaves it absent, which reads as none.
    return @{
        bump        = [string]$row.bump
        reasons     = @($row.reasons)
        unaccounted = @($row.unaccounted | Where-Object { $_ })
        held        = $held
    }
}

function Test-SemverGate {
    # $true when $Release is an acceptable version for $PackageName's delta.
    # A delta that removes public API owes at least a minor over $Published;
    # anything else is unconstrained. Prints the refusal itself, naming the
    # removals and the version to hand-set, because the remedy is one edit.
    param(
        [string]$PackageName,
        [string]$Published,
        [string]$Release
    )
    if ($AllowBreakingPatch) { return $true }
    $required = Get-RequiredBump $PackageName $Published
    if (-not $required) { return $true }  # no script here (a hermetic run)
    if ($required.failed) {
        Write-Err "$PackageName has no semver verdict: $($required.failed)"
        foreach ($line in (@($required.detail) | Select-Object -First 12)) { Write-Host "    $line" -ForegroundColor DarkGray }
        Write-Err "Fix it (a missing tag: git -C <repo> fetch --tags origin), or re-run with -AllowBreakingPatch to release without one."
        return $false
    }
    # A removal nothing accounts for is a break whatever the version says: its caller gets a bare
    # AttributeError instead of an alias's warning or the moved-names error naming the new home.
    $unaccounted = @($required.unaccounted | Where-Object { $_ })
    if ($unaccounted.Count -gt 0) {
        Write-Err "$PackageName removes public API nothing accounts for: each name owes a ptk.Deprecation alias, or a MOVED_NAMES entry in $PackageName/$PackageName/__init__.py when it left for another package."
        foreach ($r in ($unaccounted | Select-Object -First 8)) { Write-Host "    - $r" -ForegroundColor DarkGray }
        if ($unaccounted.Count -gt 8) {
            Write-Host "    ... and $($unaccounted.Count - 8) more (check_api_surface.py $PackageName --changes lists them all)" -ForegroundColor DarkGray
        }
        Write-Err "Account for them, or re-run with -AllowBreakingPatch."
        return $false
    }
    # A removal of a name the release's notice (ptk.Deprecation, C# [Obsolete]) still holds: its
    # window (Deprecation.window_expired) is open, so its callers have not had their warning yet.
    $held = @($required.held | Where-Object { $_ })
    if ($held.Count -gt 0) {
        $dates = @($held | ForEach-Object { [string]$_.not_before } | Where-Object { $_ } | Sort-Object)
        $when = if ($dates.Count -gt 0) { "not before $($dates[-1]), and " } else { '' }
        Write-Err "$PackageName removes $($held.Count) name(s) their notices still hold: the removal may ship $($when)only at the version each names."
        foreach ($h in ($held | Select-Object -First 8)) {
            $until = if ($h.not_before) { "until $($h.not_before)" } else { 'by its version' }
            Write-Host "    - $($h.key): $until (remove in $($h.remove_in))" -ForegroundColor DarkGray
        }
        if ($held.Count -gt 8) {
            Write-Host "    ... and $($held.Count - 8) more (check_api_surface.py $PackageName --changes marks them HELD)" -ForegroundColor DarkGray
        }
        Write-Err "Keep each name until then, or re-run with -AllowBreakingPatch."
        return $false
    }
    if ($required.bump -ne 'minor') { return $true }
    $pub = ConvertTo-VersionOrNull $Published
    $rel = ConvertTo-VersionOrNull $Release
    # Unparseable either side: say nothing rather than guess (same rule as the
    # $null verdict above).
    if (-not $pub -or -not $rel) { return $true }
    # "At least the next minor", said once: a major satisfies it too (2.0.0 -ge
    # 1.10.0), and comparing the [version] objects directly avoids a per-field
    # test that would accept a LOWER major carrying a higher minor.
    $wanted = "$($pub.Major).$($pub.Minor + 1).0"
    if ($rel -ge [version]$wanted) { return $true }
    Write-Err "$PackageName $Release REMOVES public API, so it owes a minor bump (>= $wanted)."
    Write-Err "A break owes one (CODE_STANDARD section 5): a consumer floored at >=$Published resolves $Release as a bugfix."
    foreach ($r in ($required.reasons | Select-Object -First 8)) { Write-Host "    - $r" -ForegroundColor DarkGray }
    if ($required.reasons.Count -gt 8) {
        Write-Host "    ... and $($required.reasons.Count - 8) more (check_api_surface.py $PackageName --changes lists them all)" -ForegroundColor DarkGray
    }
    Write-Err "Set __version__ = `"$wanted`" in $PackageName/$PackageName/__init__.py, or re-run with -AllowBreakingPatch."
    return $false
}

function Set-PackageVersion {
    # Write __version__ in <pkg>/<pkg>/__init__.py (or src/__init__.py), and the version
    # each of the package's $VERSION_FILES states. Returns $true when a file changed.
    param([string]$PackagePath, [string]$Version)
    $changed = Set-InitVersion $PackagePath $Version
    $name = Split-Path $PackagePath -Leaf
    if ($VERSION_FILES -and $VERSION_FILES.ContainsKey($name)) {
        foreach ($rel in $VERSION_FILES[$name]) {
            $file = Join-Path $PackagePath $rel
            $content = [System.IO.File]::ReadAllText($file)
            # The first "version" is the package's own; a nested one (a dependency's) stays.
            $newContent = ([regex]'("version"\s*:\s*")[^"]*').Replace($content, "`${1}$Version", 1)
            if ($newContent -ceq $content) { continue }
            [System.IO.File]::WriteAllText($file, $newContent, (New-Object System.Text.UTF8Encoding $false))
            $changed = $true
        }
    }
    return $changed
}

function Set-InitVersion {
    # __version__ alone (Set-PackageVersion). Detection and replacement are both
    # anchored to the real assignment line ($VERSION_LINE, common.ps1).
    param([string]$PackagePath, [string]$Version)
    $rel = Get-VersionFile $PackagePath
    if (-not $rel) { return $false }
    $initFile = Join-Path $PackagePath $rel
    $content = Get-Content $initFile -Raw
    if ($content -notmatch $VERSION_LINE) { return $false }
    if ($Matches['ver'] -eq $Version) { return $false }
    # `[^\r\n]*`, never `.*`: in .NET multiline mode `.` matches `\r`, so `.*`
    # eats the carriage return and the replacement writes the line back with a
    # bare LF. On a CRLF-normalized file that leaves ONE mixed line ending,
    # which `ruff format --check` then fails on -- so every release of a CRLF
    # package (pythontk, mayatk, tentacle) left the tree unformatted, and the
    # lint gate planned in .claude/FUTURE.md would have failed on each one.
    $newContent = $content -replace '(?m)^__version__\s*=\s*[^\r\n]*', "__version__ = `"$Version`""
    Set-Content -Path $initFile -Value $newContent -NoNewline
    return $true
}

function Get-InternalPinUpdates {
    # The floor edits Update-InternalPins would make: @{ dep = @{ From; To } }.
    # Pure computation — used both to classify the delta (a floor that must
    # ratchet is an artifact change even when no code moved) and to apply it.
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    $updates = @{}
    if (-not $REQUIRED_PINS.ContainsKey($PackageName)) { return $updates }
    $tomlFile = Join-Path $RepoPath "pyproject.toml"
    if (-not (Test-Path $tomlFile)) { return $updates }
    $content = Get-Content $tomlFile -Raw
    foreach ($dep in $REQUIRED_PINS[$PackageName]) {
        if (-not $Versions.ContainsKey($dep)) { continue }
        $ver = $Versions[$dep]
        $pattern = '"' + $dep + '>=([0-9.]+)"'
        if ($content -notmatch $pattern) { continue }
        $currentFloor = $Matches[1]
        if ($currentFloor -eq $ver) { continue }
        # NEVER lower a declared floor. The map is what is PUBLISHED, so on a run
        # that does not include the upstream this would rewrite a deliberately-
        # raised floor back down to the old release and silently reintroduce the
        # break the raise existed to prevent (measured 2026-08-19: `-Packages
        # mayatk` alone walked `pythontk>=0.9.25` back to `>=0.9.24`, and mayatk
        # reads a 0.9.25 attribute in a CLASS BODY, i.e. AttributeError at
        # import). A floor states what the CODE needs; the sync may only ratchet
        # it UP to what it is publishing.
        $isLower = $false
        try { $isLower = ([version]$ver -lt [version]$currentFloor) } catch { $isLower = $false }
        if ($isLower) {
            Write-Host "    Keeping $dep>=$currentFloor (declared floor is above the $ver being pinned)" -ForegroundColor DarkGray
            continue
        }
        $updates[$dep] = @{ From = $currentFloor; To = $ver }
    }
    return $updates
}

function Get-RangePinProblems {
    # The range pins in *PackageName*'s pyproject.toml ($RANGE_PINS) that PyPI has no
    # release for: "<dep>>=<floor>,<<cap>" each (a release inside it), or "<dep>>=<floor>"
    # for one not yet written as a range. Check only, never an edit. An unreadable index
    # proves nothing, so a floor it cannot confirm is reported too (as the pin pre-check
    # refuses offline).
    param([string]$PackageName, [string]$RepoPath)
    $problems = @()
    if (-not $RANGE_PINS -or -not $RANGE_PINS.ContainsKey($PackageName)) {
        return $problems
    }
    $tomlFile = Join-Path $RepoPath "pyproject.toml"
    if (-not (Test-Path $tomlFile)) { return $problems }
    $content = Get-Content $tomlFile -Raw
    foreach ($dep in $RANGE_PINS[$PackageName]) {
        $pattern = '"' + $dep + '(\[[^\]]*\])?>=([0-9.]+)(?:\s*,\s*<\s*([0-9.]+))?"'
        if ($content -notmatch $pattern) { continue }
        $floorText = $Matches[2]
        $capText = $Matches[3]
        $floor = ConvertTo-VersionOrNull $floorText
        if ($capText) {
            $cap = ConvertTo-VersionOrBound $capText
            $versions = Get-PypiVersions (Get-PypiProjectName $dep)
            $inside = @($versions | ForEach-Object { ConvertTo-VersionOrNull $_ } |
                Where-Object { $_ -and $floor -and $cap -and $_ -ge $floor -and $_ -lt $cap })
            if ($inside.Count -eq 0) { $problems += "$dep>=$floorText,<$capText" }
            continue
        }
        $published = ConvertTo-VersionOrNull (Get-PypiMaxVersion (Get-PypiProjectName $dep))
        if (-not $floor -or -not $published -or $published -lt $floor) {
            $problems += "$dep>=$floorText"
        }
    }
    return $problems
}

function ConvertTo-VersionOrBound {
    # [version] for a bound a specifier names: MAJOR.MINOR or MAJOR.MINOR.PATCH,
    # padded to three parts ("0.9" -> 0.9.0, so 0.9.0 is not below it). $null
    # for anything else.
    param([string]$Text)
    if ($Text -match '^\d+\.\d+$') { $Text = "$Text.0" }
    return ConvertTo-VersionOrNull $Text
}

function Get-RangePinUpdates {
    # The range edits Update-RangePins would make on *PackageName*'s pyproject.toml:
    # @{ dep = @{ From; To } }, each the specifier after the name (">=0.7.0" ->
    # ">=0.8.3,<0.9"). Pure computation over the file and the version map ($RANGE_PINS;
    # *Versions* holds what this run released, else what is published): the floor rises
    # to it and is NEVER lowered (a declared floor above it stays, and the cap follows
    # it), the cap is the floor's next minor. Nothing for a dep the map does not hold --
    # a ratchet that cannot see what is published keeps what is declared -- or whose
    # specifier is not a floor with an optional cap (a hand-written spec is left alone).
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    $updates = @{}
    if (-not $RANGE_PINS -or -not $RANGE_PINS.ContainsKey($PackageName)) {
        return $updates
    }
    $tomlFile = Join-Path $RepoPath "pyproject.toml"
    if (-not (Test-Path $tomlFile)) { return $updates }
    $content = Get-Content $tomlFile -Raw
    foreach ($dep in $RANGE_PINS[$PackageName]) {
        $pattern = '"' + $dep + '(\[[^\]]*\])?(?<spec>>=\s*(?<floor>[0-9.]+)(?:\s*,\s*<\s*[0-9.]+)?)"'
        if ($content -notmatch $pattern) { continue }
        $current = $Matches['spec']
        $floorText = $Matches['floor']
        $floor = ConvertTo-VersionOrBound $floorText
        $published = $null
        if ($Versions -and $Versions.ContainsKey($dep)) { $published = ConvertTo-VersionOrNull $Versions[$dep] }
        if (-not $floor -or -not $published) { continue }
        $target = $published
        $targetText = $published.ToString()
        if ($floor -gt $published) {
            Write-Host "    Keeping $dep>=$floorText (declared floor is above the released $published)" -ForegroundColor DarkGray
            $target = $floor
            $targetText = $floorText
        }
        $to = ">=$targetText,<$($target.Major).$($target.Minor + 1)"
        if (($current -replace '\s', '') -ne $to) {
            $updates[$dep] = @{ From = $current; To = $to }
        }
    }
    return $updates
}

function Update-RangePins {
    # Apply Get-RangePinUpdates to pyproject.toml, at every place the dep is
    # required (a dependency and an extra alike), keeping its [extras]. Pure
    # edit: no version bump, no commit -- Prepare folds it into the Release commit.
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    $updates = Get-RangePinUpdates $PackageName $RepoPath $Versions
    if ($updates.Count -eq 0) { return $false }
    $tomlFile = Join-Path $RepoPath "pyproject.toml"
    $content = Get-Content $tomlFile -Raw
    foreach ($dep in $updates.Keys) {
        $pattern = '"' + $dep + '(\[[^\]]*\])?>=\s*[0-9.]+(?:\s*,\s*<\s*[0-9.]+)?"'
        $replacement = '"' + $dep + '$1' + $updates[$dep].To + '"'
        $content = $content -replace $pattern, $replacement
        Write-Host "    Pinned $dep$($updates[$dep].To) (was $($updates[$dep].From))" -ForegroundColor Cyan
    }
    Set-Content -Path $tomlFile -Value $content -NoNewline
    return $true
}

function Update-InternalPins {
    # Apply Get-InternalPinUpdates to pyproject.toml. Pure edit: no version
    # bump, no commit — Prepare folds it into the single Release commit.
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    $updates = Get-InternalPinUpdates $PackageName $RepoPath $Versions
    if ($updates.Count -eq 0) { return $false }
    $tomlFile = Join-Path $RepoPath "pyproject.toml"
    $content = Get-Content $tomlFile -Raw
    foreach ($dep in $updates.Keys) {
        $pattern = '"' + $dep + '>=([0-9.]+)"'
        $replacement = '"' + $dep + '>=' + $updates[$dep].To + '"'
        $content = $content -replace $pattern, $replacement
        Write-Host "    Pinned $dep>=$($updates[$dep].To) (was >=$($updates[$dep].From))" -ForegroundColor Cyan
    }
    Set-Content -Path $tomlFile -Value $content -NoNewline
    return $true
}

# ------------------------------------------------------------------------------------------------
# Delta classification — what does `origin/main..dev` (plus the working tree) contain?
#   artifact        anything that ships, or an internal floor that must ratchet -> release
#   must-reach-main CI/doc/agent-instruction files that only take effect on main -> merge, no version
#   rides-along     CHANGELOG                                                  -> skip; next release
#   none            nothing                                                    -> skip
# Paths that NEVER ship in the wheel. `<pkg>/__init__.py` is deliberately NOT here any more:
# with the bump-dev bot retired, a version edit on dev is a deliberate artifact change.
# pyproject.toml is an artifact (a pin change MUST publish so downstream floors propagate).
# `docs/README.md` is an artifact even though it sits under docs/: every cascade pyproject
# names it as the wheel's `readme`, so editing it changes the published metadata.
# ------------------------------------------------------------------------------------------------
# The agent instructions (the repo's AGENTS.md, its CLAUDE.md stub, the vendored packs and
# hook in .agents/, .claude/) ship in no wheel; sync_workspace.py rewrites them in every
# repo at once, and read as artifacts one pack edit cut a release of each package.
$MUST_REACH_MAIN_PATHS = @('.github/', 'tests/', 'docs/', 'AGENTS.md', 'CLAUDE.md', '.agents/', '.claude/')
$ARTIFACT_EXCEPTIONS = @('docs/README.md')
$RIDES_ALONG_PATHS = @('CHANGELOG.md')

function Get-DeltaClass {
    # Classify one repo-relative path.
    param([string]$Path)
    if ($ARTIFACT_EXCEPTIONS -contains $Path) { return 'artifact' }
    foreach ($p in $MUST_REACH_MAIN_PATHS) {
        if ($p.EndsWith('/')) { if ($Path.StartsWith($p)) { return 'must-reach-main' } }
        elseif ($Path -eq $p) { return 'must-reach-main' }
    }
    if ($RIDES_ALONG_PATHS -contains $Path) { return 'rides-along' }
    return 'artifact'
}

function Test-ReleaseDelta {
    # The strongest class present in origin/main..dev + the working tree, plus a
    # pending floor ratchet. Diffs ORIGIN/main: local `main` never advances under
    # PR merges, so diffing it would re-merge an already-released dev forever.
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)
    Push-Location $RepoPath
    try {
        git fetch origin main --quiet 2>&1 | Out-Null
        $files = @(git diff --name-only origin/main..dev 2>$null)
        $files += @(git status --porcelain 2>$null | ForEach-Object {
            $p = $_.Substring(3).Trim('"')
            if ($p -match ' -> ') { $p = ($p -split ' -> ')[-1] }
            $p
        })
    }
    finally { Pop-Location }
    $rank = @{ 'none' = 0; 'rides-along' = 1; 'must-reach-main' = 2; 'artifact' = 3 }
    $best = 'none'
    foreach ($f in ($files | Where-Object { $_ } | Select-Object -Unique)) {
        $c = Get-DeltaClass $f
        if ($rank[$c] -gt $rank[$best]) { $best = $c }
    }
    if ($best -ne 'artifact' -and $Versions) {
        if ((Get-InternalPinUpdates $PackageName $RepoPath $Versions).Count -gt 0) { $best = 'artifact' }
    }
    return $best
}

function Test-Build {
    param([string]$PackageName, [string]$RepoPath)

    Write-Step "Validating build..."
    Push-Location $RepoPath
    try {
        $oldErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "Continue"

        # Cloud-sync clients (OneDrive/Dropbox) on a synced workspace intermittently lock the
        # final wheel write, surfacing as "Permission denied" / Errno 13. Retry on
        # that signature; bail immediately on real build errors.
        $maxAttempts = 3
        $filteredOutput = $null
        $buildOk = $false
        for ($attempt = 1; $attempt -le $maxAttempts; $attempt++) {
            if (Test-Path "dist") { Remove-Item -Recurse -Force "dist" -ErrorAction SilentlyContinue }
            if (Test-Path "build") { Remove-Item -Recurse -Force "build" -ErrorAction SilentlyContinue }
            $eggInfo = "$PackageName.egg-info"
            if (Test-Path $eggInfo) { Remove-Item -Recurse -Force $eggInfo -ErrorAction SilentlyContinue }

            # A job is another process: $PYTHON (common.ps1's script scope) is not
            # there, and `& $null` throws -- it must travel as an argument.
            $buildJob = Start-Job -ScriptBlock {
                param($path, $python)
                Set-Location $path
                & $python -m build --wheel 2>&1
            } -ArgumentList $RepoPath, $PYTHON

            # pythontk's isolated wheel build takes about 40 s on the cloud-synced
            # workspace (measured 2026-11-10, in and out of a job); 60 s failed two
            # release runs in a row. A hung build still ends the run.
            $buildTimeout = 180
            Wait-Job $buildJob -Timeout $buildTimeout | Out-Null
            if ($buildJob.State -eq 'Running') {
                Stop-Job $buildJob
                Remove-Job $buildJob
                $ErrorActionPreference = $oldErrorAction
                Write-Err "Build timed out (${buildTimeout}s)!"
                return $false
            }

            $buildOutput = Receive-Job $buildJob
            Remove-Job $buildJob

            $filteredOutput = $buildOutput | Where-Object {
                $_ -notmatch "^\s*(copying|creating|reading|writing|hard linking|adding|removing)"
            }

            $buildCode = $filteredOutput | Select-String -Pattern "error|ERROR|failed|FAILED" -Quiet
            if (-not $buildCode) {
                $buildOk = $true
                break
            }

            $transient = $filteredOutput | Select-String -Pattern "Permission denied|Errno 13" -Quiet
            if ($transient -and $attempt -lt $maxAttempts) {
                Write-Host "    Build attempt $attempt hit cloud-sync lock; retrying..." -ForegroundColor DarkGray
                Start-Sleep -Seconds 5
                continue
            }
            break
        }

        if (-not $buildOk) {
            $ErrorActionPreference = $oldErrorAction
            Write-Err "Build failed!"
            Write-Host "    $($filteredOutput | Select-String -Pattern 'error|ERROR|failed|FAILED' | Select-Object -First 1)" -ForegroundColor DarkGray
            return $false
        }
        
        # Run twine check with timeout (30 seconds)
        $twineJob = Start-Job -ScriptBlock {
            param($path, $python)
            Set-Location $path
            & $python -m twine check dist/* 2>&1
        } -ArgumentList $RepoPath, $PYTHON
        
        Wait-Job $twineJob -Timeout 30 | Out-Null
        if ($twineJob.State -eq 'Running') {
            Stop-Job $twineJob
            Remove-Job $twineJob
            $ErrorActionPreference = $oldErrorAction
            Write-Err "Twine check timed out (30s)!"
            return $false
        }
        
        $twineOutput = Receive-Job $twineJob
        Remove-Job $twineJob

        # Negative signals: import errors, tracebacks, twine's own error/warning lines.
        $twineErrPattern = "ModuleNotFoundError|ImportError|Traceback|error|ERROR|failed|FAILED|warning|WARNING"
        # Positive signal: every wheel must show "PASSED". If twine never ran (e.g. the
        # module is missing from this venv), we won't see PASSED and treat it as failure.
        $twineCode = $twineOutput | Select-String -Pattern $twineErrPattern -Quiet
        $passedCount = ($twineOutput | Select-String -Pattern ":\s*PASSED").Count

        $ErrorActionPreference = $oldErrorAction

        if ($twineCode -or $passedCount -lt 1) {
            Write-Err "Twine validation failed!"
            $firstHit = $twineOutput | Select-String -Pattern $twineErrPattern | Select-Object -First 1
            if (-not $firstHit) { $firstHit = "no PASSED line in twine output" }
            Write-Host "    $firstHit" -ForegroundColor DarkGray
            return $false
        }

        Write-Success "Build validated"
        return $true
    }
    finally {
        Pop-Location
    }
}

function Wait-ForWorkflow {
    # Wait for publish.yml on origin/main's head. Returns "success"; "failed" when
    # the run push.ps1 re-dispatched after a red one CONCLUDED red too (a verdict on
    # the head itself); "timeout" when no run finished within the budget (one may
    # still be queued or running, and may still publish); "error" when there is
    # nothing to watch (no gh, no GitHub origin, no origin/main).
    param(
        [string]$RepoPath,
        [string]$PackageName
    )
    
    Write-Step "Waiting for GitHub Actions to complete..."

    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
        Write-Err "GitHub CLI (gh) not found; cannot reliably wait for workflows"
        return "error"
    }

    $repoSlug = $null
    $headSha = $null
    try {
        Push-Location $RepoPath
        $originUrl = (git config --get remote.origin.url 2>$null).Trim()
        $repoSlug = Get-RepoSlugFromOriginUrl $originUrl
        git fetch origin main --quiet 2>&1 | Out-Null
        $headSha = (git rev-parse origin/main 2>$null).Trim()
    }
    finally {
        Pop-Location
    }

    if (-not $repoSlug) {
        Write-Err "Cannot determine GitHub repo (remote.origin.url='$originUrl')"
        return "error"
    }
    if (-not $headSha) {
        Write-Err "Cannot determine head SHA for origin/main"
        return "error"
    }

    # Polls `gh run list`, filters to $headSha, and returns @{ Verdict; Runs }.
    # Verdict is 'norun' (no run for this SHA yet), 'pending' (one is still going,
    # or the list could not be read), 'success', or the newest completed run's
    # failure conclusion; Runs counts the SHA's runs, so a re-dispatch shows up
    # as one more.
    function Get-MatchingRunVerdict {
        param([string]$RepoSlug, [string]$Sha)
        $unread = @{ Verdict = "pending"; Runs = -1 }
        try {
            $runsJson = gh run list --repo $RepoSlug --branch main --workflow $WorkflowFile --limit 20 --json status,conclusion,headSha,createdAt,displayTitle 2>$null
            if (-not $runsJson) { return $unread }
            $runs = $runsJson | ConvertFrom-Json
        }
        catch {
            return $unread
        }

        $matching = @($runs | Where-Object { $_.headSha -eq $Sha })
        # "norun" (no run for this SHA yet) is distinct from "pending" (a run
        # exists and is still going): the manual-dispatch fallback below fires
        # only on "norun", so an already auto-triggered run isn't shadowed by a
        # redundant second dispatch.
        if ($matching.Count -eq 0) { return @{ Verdict = "norun"; Runs = 0 } }

        $inProgress = @($matching | Where-Object { $_.status -ne "completed" })
        if ($inProgress.Count -gt 0) { return @{ Verdict = "pending"; Runs = $matching.Count } }

        # The NEWEST completed run for this sha is the verdict. A re-dispatch
        # after a failed run leaves the failure in the list; judging "any run
        # failed" would report the retry as red no matter how it went.
        $newest = @($matching | Sort-Object { [DateTime]$_.createdAt } -Descending)[0]
        if ($newest.conclusion -and $newest.conclusion -ne "success") {
            return @{ Verdict = [string]$newest.conclusion; Runs = $matching.Count }
        }
        return @{ Verdict = "success"; Runs = $matching.Count }
    }

    # publish.yml's push trigger is path-filtered (paths: [<pkg>/**,
    # pyproject.toml]), so a merged head that touches neither queues no run.
    # As of 2026-08-17 NO commit push.ps1 makes carries [skip ci] (both the dev
    # auto-bump and the cascade pin-sync bump dropped it, because either can head
    # the release PR and a [skip ci] head strips the required check off it), and
    # both merge paths interpose a merge commit whose own message is clean
    # (Merge-ToMain forces --no-ff; `gh pr merge --merge` always creates one).
    # So a run should now auto-queue on every release. This fallback stays for the
    # cases it cannot: a hand-made [skip ci] head, a paths-filter miss, or GitHub
    # simply not queueing. It costs nothing when a run already did.
    # Rather than burn the whole $maxWait budget polling for a run that will never
    # appear (the old code did, then left only a 180s window for a late dispatch --
    # far too short for a real publish run, so the cascade aborted after one
    # package), proactively dispatch publish.yml once a short grace passes with no
    # matching run, then keep polling the FULL budget for that run to finish.
    # Safe to retry: the publish job's own version-vs-PyPI check plus
    # `twine upload --skip-existing` make a redundant dispatch a no-op, and the
    # per-ref concurrency group serializes any auto+manual pair.
    $maxWait = $WorkflowTimeoutSeconds
    $elapsed = 0
    $dispatched = $false
    $runsAtDispatch = 0
    $dispatchAfter = 90

    while ($elapsed -lt $maxWait) {
        if ($elapsed -eq 0) {
            Start-Sleep -Seconds 10
            $elapsed += 10
        } else {
            Start-Sleep -Seconds $WorkflowPollSeconds
            $elapsed += $WorkflowPollSeconds
        }

        $probe = Get-MatchingRunVerdict -RepoSlug $repoSlug -Sha $headSha
        $verdict = $probe.Verdict
        if ($verdict -eq "norun" -or $verdict -eq "pending") {
            # Only dispatch when NO run exists for this SHA (norun). If one is
            # already in-progress (pending -- the push auto-triggered it), wait
            # it out rather than queue a redundant second run.
            if ($verdict -eq "norun" -and -not $dispatched -and $elapsed -ge $dispatchAfter) {
                Write-Host "    No auto-triggered run after ${elapsed}s (paths filter missed, or a hand-made [skip ci] head); dispatching publish.yml manually..." -ForegroundColor Yellow
                gh workflow run $WorkflowFile --repo $repoSlug --ref main 2>&1 | Out-Null
                $dispatched = $true
                $runsAtDispatch = 0
            }
            if ($elapsed % 60 -eq 0) {
                $mode = if ($dispatched) { "dispatched" } elseif ($verdict -eq "pending") { "auto" } else { "waiting" }
                Write-Host "    Waiting for workflow ($mode)... ($elapsed/$maxWait seconds)" -ForegroundColor Gray
            }
            continue
        }
        if ($verdict -eq "success") {
            Write-Success "Workflow completed (publish.yml)"
            return "success"
        }
        # A failed run gets ONE re-dispatch. A flaky test job or an index-lag
        # Verify-Install timeout is the common cause, and the publish job is
        # idempotent (exact-membership PyPI probe + `--skip-existing`), so a
        # retry can at worst fail the same way. A second failure stands.
        if (-not $dispatched) {
            Write-Host "    Workflow concluded with '$verdict'; re-dispatching publish.yml once..." -ForegroundColor Yellow
            gh workflow run $WorkflowFile --repo $repoSlug --ref main 2>&1 | Out-Null
            $dispatched = $true
            $runsAtDispatch = $probe.Runs
            continue
        }
        # Until the re-dispatched run is LISTED, the newest completed run is still
        # the old failure -- and the re-dispatch may yet run, and publish. A verdict
        # read from the old run after a fixed grace called a run that was merely
        # queued "failed", and a recovery could then merge on top of a publish still
        # to come. "failed" is the re-dispatched run's own red conclusion; a run
        # never listed within the budget is a timeout.
        if ($probe.Runs -le $runsAtDispatch) {
            if ($elapsed % 60 -eq 0) {
                Write-Host "    Waiting for the re-dispatched run to appear... ($elapsed/$maxWait seconds)" -ForegroundColor Gray
            }
            continue
        }
        Write-Err "Workflow concluded with '$verdict'"
        return "failed"
    }

    Write-Host "    Warning: Timeout waiting for workflow (${maxWait}s)" -ForegroundColor Yellow
    Write-Host "    Stopping process - check GitHub Actions manually" -ForegroundColor Red
    return "timeout"
}

function Get-GitHubRepoSlug {
    param([string]$RepoPath)

    Push-Location $RepoPath
    try {
        $originUrl = (git config --get remote.origin.url 2>$null).Trim()
        return Get-RepoSlugFromOriginUrl $originUrl
    }
    finally {
        Pop-Location
    }
}

function Ensure-GhAuth {
    $out = gh auth status 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Err "gh is not authenticated"
        if ($out) { Write-Host "    $out" -ForegroundColor DarkGray }
        return $false
    }
    return $true
}

function Ensure-ReleasePR {
    param(
        [string]$RepoSlug,
        [string]$PackageName
    )

    # Try to find an existing open PR from dev -> main
    $listJson = gh pr list --repo $RepoSlug --state open --base main --head dev --json number --limit 1 2>$null
    if ($LASTEXITCODE -eq 0 -and $listJson) {
        try {
            $prs = $listJson | ConvertFrom-Json
            if ($prs -and $prs.Count -gt 0) {
                return [int]$prs[0].number
            }
        }
        catch {
        }
    }

    # Create a new PR
    $title = "Release: $PackageName"
    $body = "Automated release PR (dev -> main)."
    $createOut = gh pr create --repo $RepoSlug --base main --head dev --title $title --body $body 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Failed to create PR"
        if ($createOut) { Write-Host "    $createOut" -ForegroundColor DarkGray }
        return $null
    }

    # Parse PR number from URL. gh narrates on stderr, so `2>&1` captured an ARRAY,
    # and -match on an array filters it without ever setting $Matches: match the
    # joined text instead.
    if (($createOut | Out-String) -match "/pull/(?<num>\d+)") {
        return [int]$Matches["num"]
    }

    # Fallback: list again
    $listJson2 = gh pr list --repo $RepoSlug --state open --base main --head dev --json number --limit 1 2>$null
    try {
        $prs2 = $listJson2 | ConvertFrom-Json
        if ($prs2 -and $prs2.Count -gt 0) {
            return [int]$prs2[0].number
        }
    }
    catch {
    }
    return $null
}

function Get-PRGateState {
    # One `gh pr view` probe reduced to the two facts the -UsePR gate needs: how many
    # check runs GitHub has attached to the PR head, and the computed mergeStateStatus.
    # Returns $null when the probe itself fails (so callers can retry rather than treat
    # a transient gh error as "ungated").
    param(
        [string]$RepoSlug,
        [int]$PrNumber
    )

    $json = gh pr view $PrNumber --repo $RepoSlug --json statusCheckRollup,mergeStateStatus 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $json) { return $null }
    try { $v = $json | ConvertFrom-Json } catch { return $null }
    if (-not $v) { return $null }

    # A missing/null rollup is zero checks, not one: @($null).Count is 1.
    $rollup = @()
    if ($null -ne $v.statusCheckRollup) { $rollup = @($v.statusCheckRollup) }

    # statusCheckRollup mixes two node shapes: CheckRun (status/conclusion) and
    # StatusContext (state). A node is SETTLED once it has a conclusion, or a state
    # that is no longer PENDING/EXPECTED. Anything else is still running - which is
    # the one reading of BLOCKED that auto-merge is designed to sit through.
    $pending = 0
    $failed = @()
    foreach ($c in $rollup) {
        $conclusion = ""
        $stateVal = ""
        if ($c.PSObject.Properties['conclusion']) { $conclusion = [string]$c.conclusion }
        if ($c.PSObject.Properties['state']) { $stateVal = [string]$c.state }
        $settled = $conclusion -or ($stateVal -and $stateVal -ne "PENDING" -and $stateVal -ne "EXPECTED")
        if (-not $settled) { $pending++ }
        # A settled check that did not succeed. NEUTRAL and SKIPPED count as
        # success for merge purposes; anything else is red. GitHub blocks the
        # merge itself when such a check is REQUIRED (mergeStateStatus BLOCKED),
        # so what lands here is specifically the red checks that do NOT block -
        # the ones that used to ship unmentioned.
        elseif ($conclusion -and $conclusion -notin @('SUCCESS', 'NEUTRAL', 'SKIPPED')) {
            $failed += [string]$c.name
        }
        elseif (-not $conclusion -and ($stateVal -eq 'FAILURE' -or $stateVal -eq 'ERROR')) {
            $failed += [string]$c.context
        }
    }

    return [PSCustomObject]@{
        CheckCount       = $rollup.Count
        PendingCount     = $pending
        FailedChecks     = @($failed)
        MergeStateStatus = [string]$v.mergeStateStatus
    }
}

function Restart-PRChecks {
    # Re-fire the pull_request event on an open PR by closing and reopening it.
    #
    # Returns 'retriggered' (a new event is on its way), 'unchanged' (the close
    # failed, so the PR is exactly as it was and the caller's ordinary ungated
    # refusal still describes it), or 'closed' (closed and NOT reopened - the one
    # outcome that must abort immediately, because that refusal would then be
    # telling the operator to go fix a gate when what is wrong is a shut PR).
    #
    # close+reopen is the only re-trigger that lands as a CHECK RUN ON THE PR, which
    # is the sole thing the gate can read: a workflow_dispatch run attaches to the
    # ref, not to the PR, so it can never satisfy statusCheckRollup, and an empty
    # commit would rewrite the release head to get there. `reopened` is in the DEFAULT
    # pull_request type set, so every ecosystem repo's tests.yml already accepts it -
    # no workflow edit, and nothing to keep in sync.
    #
    # Auto-merge is armed only AFTER the gate returns (Enable-AutoMergePR: "Gate
    # FIRST, arm second"), so there is normally none to lose. A re-run that inherits
    # an already-armed PR does lose it - closing disarms - and the caller's arm step
    # re-arms it on the way out, because that step probes for an existing arm rather
    # than assuming one.
    param(
        [string]$RepoSlug,
        [int]$PrNumber
    )

    $out = gh pr close $PrNumber --repo $RepoSlug 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "    Could not close PR #$PrNumber to re-trigger its checks: $out" -ForegroundColor DarkGray
        return 'unchanged'
    }

    # Reopen is retried, and its failure is LOUD: this is the one window where the
    # release PR is closed, and a quiet failure here would leave it shut behind a
    # refusal that talks about missing gates.
    for ($i = 1; $i -le 3; $i++) {
        Start-Sleep -Seconds 3
        $out = gh pr reopen $PrNumber --repo $RepoSlug 2>&1
        if ($LASTEXITCODE -eq 0) { return 'retriggered' }
    }
    Write-Err "PR #$PrNumber was closed to re-trigger its checks and could NOT be reopened."
    if ($out) { Write-Host "    $out" -ForegroundColor DarkGray }
    Write-Host "     Reopen it by hand, then re-run this same command:" -ForegroundColor Yellow
    Write-Host "       gh pr reopen $PrNumber --repo $RepoSlug" -ForegroundColor Yellow
    return 'closed'
}

function Test-PRReleaseGate {
    # -UsePR only buys anything if the PR is ACTUALLY gated. Two states made it a
    # no-op that used to pass silently:
    #   * ZERO check runs - nothing is testing the merge, so GitHub lands the PR the
    #     instant auto-merge is armed. -UsePR then differs from a direct merge only in
    #     the reassuring log line. Real cause: the PR head commit carries [skip ci]
    #     (GitHub skips every workflow for such a head). As of 2026-08-17 every
    #     ecosystem repo HAS a pull_request-triggered required check - "test" on
    #     pythontk/uitk/tentacle, "static-analysis" on mayatk/blendertk - so zero
    #     check runs now means the head was skipped, not that the repo lacks a
    #     workflow. (static-analysis is a parse/pyflakes gate, NOT a test suite:
    #     the tests receipt remains mayatk's and blendertk's only suite evidence.)
    #   * mergeStateStatus BLOCKED - branch protection is holding the PR (missing
    #     required approving review, failing required check). Auto-merge never fires,
    #     and the old code just waited out -PRMergeTimeoutSeconds (30 min) before
    #     reporting a generic timeout with no cause and no remedy.
    # Both now fail immediately, naming the cause.
    param(
        [string]$RepoSlug,
        [int]$PrNumber
    )

    $elapsed = 0
    $retries = 0
    $state = Get-PRGateState $RepoSlug $PrNumber
    while ($true) {
        while (($null -eq $state -or $state.CheckCount -eq 0) -and $elapsed -lt $PRGateTimeoutSeconds) {
            Start-Sleep -Seconds $PRGatePollSeconds
            $elapsed += $PRGatePollSeconds
            Write-Host "    Waiting for check runs on PR #$PrNumber... ($elapsed/$PRGateTimeoutSeconds seconds)" -ForegroundColor Gray
            $state = Get-PRGateState $RepoSlug $PrNumber
        }
        if ($null -ne $state -and $state.CheckCount -gt 0) { break }
        # A probe that cannot be READ is not a PR that cannot be gated: closing and
        # reopening on the strength of a failing `gh pr view` would mutate the release
        # PR blind. Leave it to the "cannot read the gate state" refusal below.
        if ($null -eq $state) { break }
        if ($DryRun -or $retries -ge $PRGateTriggerRetries) { break }
        $retries++
        Write-Host "  -- No check runs after ${elapsed}s - re-firing the pull_request event (attempt $retries/$PRGateTriggerRetries)..." -ForegroundColor Yellow
        $retrigger = Restart-PRChecks $RepoSlug $PrNumber
        # Left closed: abort now, having already named the PR and the fix. Falling
        # through would print the ungated refusal over a PR that is merely shut.
        if ($retrigger -eq 'closed') { return $false }
        # Still open and un-retriggered: the refusal below is the right report.
        if ($retrigger -ne 'retriggered') { break }
        $elapsed = 0
        $state = Get-PRGateState $RepoSlug $PrNumber
    }

    if ($null -eq $state) {
        Write-Err "Cannot read the gate state of PR #$PrNumber (gh pr view failed)"
        Write-Err "Refusing to wait on a PR whose checks cannot be verified."
        return $false
    }

    if ($state.CheckCount -eq 0) {
        Write-Err "PR #$PrNumber reports ZERO check runs after ${elapsed}s and $retries re-trigger attempt(s) - -UsePR is not gating this release."
        Write-Host @"
  Auto-merge with no checks lands the PR immediately, so -UsePR would be exactly a
  direct merge while reporting that it honored a test gate. The transient cause is
  already ruled out: a close+reopen re-trigger was attempted $retries time(s) and
  still nothing attached, so this head is one GitHub will not gate. Known causes:
    * The PR head commit is tagged "[skip ci]" - GitHub skips every workflow,
      tests.yml included, for such a head.
    * The repo's required check was renamed, or its workflow no longer triggers on
      pull_request. Compare branch protection's required contexts against the job
      names in the repo's tests.yml / static-analysis.yml.
  Give the repo a real gate, or re-run WITHOUT -UsePR to merge deliberately ungated.
"@ -ForegroundColor Yellow
        return $false
    }

    if ($state.FailedChecks.Count -gt 0) {
        # Emitted BEFORE the BLOCKED branches so every outcome names them: the
        # transient 'BLOCKED, checks still running' path also returns $true, and a
        # red non-required check riding along there would otherwise ship unmentioned
        # - which is exactly how 'Validate Publish Chain' stayed FAILURE across
        # pythontk #48 and #49 without anyone noticing. Reporting, not blocking:
        # whether a red check may hold a merge is branch protection's call, and
        # GitHub already enforces that for REQUIRED checks by way of BLOCKED.
        Write-Host "  !! PR #$PrNumber has $($state.FailedChecks.Count) check(s) reporting FAILURE:" -ForegroundColor Yellow
        foreach ($checkName in $state.FailedChecks) {
            Write-Host "       x $checkName" -ForegroundColor Red
        }
        Write-Host "     GitHub holds the merge only for REQUIRED checks; any others here ship as-is." -ForegroundColor Yellow
        Write-Host "     Inspect: gh pr view $PrNumber --repo $RepoSlug --json statusCheckRollup" -ForegroundColor Yellow
    }

    if ($state.MergeStateStatus -eq "BLOCKED" -and $state.PendingCount -eq 0) {
        # Every check has settled, so nothing left to run can clear the block:
        # a required approving review is missing, or a required check failed.
        # Auto-merge would stay armed forever.
        Write-Err "PR #$PrNumber mergeStateStatus=BLOCKED - auto-merge can never fire."
        Write-Host @"
  Branch protection is holding this PR and every check has already settled:
  typically a missing required approving review, or a required status check that
  failed. Auto-merge would stay armed and the release would sit here until
  -PRMergeTimeoutSeconds expires.
  Approve/unblock the PR (or fix the failing check), then re-run this same command.
"@ -ForegroundColor Yellow
        return $false
    }

    if ($state.MergeStateStatus -eq "BLOCKED") {
        # BLOCKED with checks still running is the normal, transient state that
        # auto-merge exists for - failing here would break every release the moment
        # a required status check is configured. Wait-ForPRMerged owns this case.
        Write-Skip "PR #$PrNumber is BLOCKED with $($state.PendingCount) check(s) still running (auto-merge will land it)"
        return $true
    }

    Write-Success "PR #$PrNumber is gated by $($state.CheckCount) check run(s) (mergeStateStatus=$($state.MergeStateStatus))"
    return $true
}

function Enable-AutoMergePR {
    param(
        [string]$RepoSlug,
        [int]$PrNumber
    )

    # Gate FIRST, arm second. On a PR with no required checks GitHub merges the
    # instant --auto is set, so a post-hoc verification would be refusing a merge
    # that had already happened.
    if (-not (Test-PRReleaseGate $RepoSlug $PrNumber)) { return $false }

    # A re-run after an abort finds the PR already armed (Ensure-ReleasePR reuses
    # the open PR). Re-issuing `--auto` on an armed PR is not documented to be
    # idempotent, so probe and skip rather than find out.
    $armedJson = gh pr view $PrNumber --repo $RepoSlug --json autoMergeRequest 2>$null
    if ($LASTEXITCODE -eq 0 -and $armedJson) {
        try {
            $armed = ($armedJson | ConvertFrom-Json).autoMergeRequest
            if ($armed) {
                Write-Skip "Auto-merge already armed on PR #$PrNumber"
                return $true
            }
        } catch {}
    }

    $out = gh pr merge $PrNumber --repo $RepoSlug --merge --auto 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Failed to enable auto-merge for PR #$PrNumber"
        if ($out) { Write-Host "    $out" -ForegroundColor DarkGray }
        Write-Err "Ensure auto-merge is enabled in repo settings, or run without -UsePR."
        return $false
    }
    return $true
}

function Wait-ForPRMerged {
    # Poll until the PR merges - or until branch protection is provably holding
    # it, which is reported in one poll instead of waited out. The old loop read
    # only `state,mergedAt` and sat on a permanently-blocked PR for the full
    # 1800 s on 2026-08-23 after uitk's required `test` failed at minute 17,
    # then aborted three unprocessed packages.
    #
    # DEAD requires mergeStateStatus BLOCKED. A red check alone is NOT death: a
    # check that is not REQUIRED leaves the PR mergeable and auto-merge lands it
    # anyway (measured - pythontk #48 and #49 both merged carrying settled
    # FAILUREs on `summary` and `validate-tentacle`). Blocking on those would
    # abort releases GitHub was about to complete, and it would contradict the
    # arm-time gate, which reports red non-required checks without blocking
    # because whether a check may hold a merge is branch protection's call.
    # mayatk/blendertk make this concrete: their required check is
    # `static-analysis`, and both now carry additional non-required Qt/mock
    # suites on every PR.
    #
    # Two states LOOK dead and are not, so they keep polling:
    #   * BLOCKED with 0 pending and 0 failed — the window between the last
    #     check going green and GitHub recomputing mergeStateStatus. Crossed on
    #     every successful release; only after 6 consecutive polls (60 s) is it
    #     called (a required check that is not attached, or a missing review).
    #   * ZERO check runs — a fresh head (the operator pushed a fix mid-wait)
    #     whose checks GitHub has not attached yet.
    # Returns "merged", "dead", "closed", or "timeout".
    param(
        [string]$RepoSlug,
        [int]$PrNumber,
        [int]$TimeoutSeconds
    )

    $elapsed = 0
    $quietBlocked = 0
    $reportedFailures = $false
    while ($elapsed -lt $TimeoutSeconds) {
        Start-Sleep -Seconds 10
        $elapsed += 10

        $viewJson = gh pr view $PrNumber --repo $RepoSlug --json state,mergedAt 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $viewJson) {
            continue
        }
        try {
            $v = $viewJson | ConvertFrom-Json
            if ($v.mergedAt) {
                Write-Success "PR #$PrNumber merged"
                return "merged"
            }
            if ($v.state -eq "CLOSED") {
                Write-Err "PR #$PrNumber closed without merge"
                return "closed"
            }
        }
        catch {
            continue
        }

        $state = Get-PRGateState $RepoSlug $PrNumber
        if ($state) {
            if ($state.MergeStateStatus -eq "DIRTY") {
                Write-Err "PR #$PrNumber has merge conflicts (mergeStateStatus=DIRTY)"
                return "dead"
            }
            # Red checks are REPORTED once, whether or not they block: on a
            # non-required check this is the only mention the operator gets
            # before the PR merges over it.
            if ($state.FailedChecks.Count -gt 0 -and -not $reportedFailures) {
                $reportedFailures = $true
                Write-Host "  !! PR #$PrNumber has $($state.FailedChecks.Count) check(s) reporting FAILURE:" -ForegroundColor Yellow
                foreach ($checkName in $state.FailedChecks) {
                    Write-Host "       x $checkName" -ForegroundColor Red
                }
            }
            if ($state.MergeStateStatus -eq "BLOCKED" -and $state.CheckCount -gt 0 -and $state.PendingCount -eq 0) {
                if ($state.FailedChecks.Count -gt 0) {
                    # BLOCKED with everything settled and something red: branch
                    # protection is holding this PR on a REQUIRED check, and
                    # nothing left to run can clear it.
                    Write-Err "PR #$PrNumber cannot merge: branch protection is holding it and every check has settled."
                    Write-Host "     Red: $($state.FailedChecks -join ', ')" -ForegroundColor Red
                    Write-Host "     Fix on dev and push; auto-merge stays armed and a green re-run lands the PR." -ForegroundColor Yellow
                    Write-Host "     Then re-run push.ps1 - Finalize picks the merged release up from origin/main." -ForegroundColor Yellow
                    Write-Host "     Inspect: gh pr view $PrNumber --repo $RepoSlug --json statusCheckRollup" -ForegroundColor Yellow
                    return "dead"
                }
                $quietBlocked++
                if ($quietBlocked -ge 6) {
                    Write-Err "PR #$PrNumber has been BLOCKED with every check green for $($quietBlocked * 10)s."
                    Write-Host "     No failing check - a REQUIRED check is not attached to this PR, or a review is required." -ForegroundColor Yellow
                    Write-Host "     Inspect: gh pr view $PrNumber --repo $RepoSlug --json mergeStateStatus,statusCheckRollup" -ForegroundColor Yellow
                    return "dead"
                }
            } else {
                $quietBlocked = 0
            }
        }

        if ($elapsed % 60 -eq 0) {
            Write-Host "    Waiting for PR merge... ($elapsed/$TimeoutSeconds seconds)" -ForegroundColor Gray
        }
    }

    # A wait that ran out, NOT a release that failed: every state that can never
    # resolve already returned "dead" above, and auto-merge is still armed, so the
    # PR lands by itself once its checks finish. Saying so matters - the caller
    # renders every non-"dead" verdict as the bare "Merge did not complete", which
    # reads as damage to repair.
    Write-Err "PR #$PrNumber did not merge within ${TimeoutSeconds}s."
    if ($reportedFailures) {
        # A red check is REPORTED and then waited through, because whether it may
        # hold a merge is branch protection's call - so a timeout can carry one.
        Write-Host "     Red check(s) were named above; if one of those is REQUIRED, it is what is holding the merge." -ForegroundColor Yellow
    }
    else {
        Write-Host "     Nothing has failed - the checks simply had not finished." -ForegroundColor Yellow
    }
    Write-Host "     Auto-merge stays armed: the PR lands by itself once they do." -ForegroundColor Yellow
    Write-Host "     Re-run this same command - Finalize picks the merged release up from origin/main." -ForegroundColor Yellow
    Write-Host "     Raise -PRMergeTimeoutSeconds if this repo's CI is routinely slower." -ForegroundColor Yellow
    return "timeout"
}

function Merge-ToMainViaPR {
    # Returns "merged", "dead", "closed", "timeout", or $false (setup failure).
    param(
        [string]$RepoPath,
        [string]$PackageName
    )

    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
        Write-Err "GitHub CLI (gh) not found; cannot use PR mode"
        return $false
    }
    if (-not (Ensure-GhAuth)) {
        return $false
    }
    $repoSlug = Get-GitHubRepoSlug $RepoPath
    if (-not $repoSlug) {
        Write-Err "Origin remote is not a GitHub URL; cannot use PR mode"
        return $false
    }

    Write-Step "Creating/updating PR (dev -> main)..."
    $pr = Ensure-ReleasePR $repoSlug $PackageName
    if (-not $pr) {
        return $false
    }
    Write-Success "PR ready (#$pr)"

    Write-Step "Verifying PR #$pr is gated, then enabling auto-merge (merge commit)..."
    $autoOk = Enable-AutoMergePR $repoSlug $pr
    if (-not $autoOk) {
        return $false
    }

    Write-Step "Waiting for PR to merge..."
    return (Wait-ForPRMerged $repoSlug $pr $PRMergeTimeoutSeconds)
}

function Get-CommitStatusState {
    # The latest state of the commit status *Context* on *Sha* ("success", "failure",
    # "error", "pending"); "" when none is posted; $null when GitHub cannot be read.
    param([string]$RepoSlug, [string]$Sha, [string]$Context)
    $json = gh api "repos/$RepoSlug/commits/$Sha/status" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $json) { return $null }
    try { $statuses = @(($json | ConvertFrom-Json).statuses) } catch { return $null }
    $match = @($statuses | Where-Object { $_.context -eq $Context })
    if ($match.Count -eq 0) { return "" }
    return [string]$match[0].state
}

function Confirm-LocalStatus {
    # $true when *PackageName*'s pushed head carries the status its main requires and no
    # CI runner can post ($LOCAL_STATUSES); $true for a package with none. Absent, the
    # package's own command runs on that head, posting the status when everything passed,
    # and the head is read again. After the push, before the merge: GitHub takes a status
    # only on a commit it holds, and the run must be on exactly what merges.
    param([string]$PackageName, [string]$RepoPath)
    if (-not $LOCAL_STATUSES -or -not $LOCAL_STATUSES.ContainsKey($PackageName)) { return $true }
    $context = $LOCAL_STATUSES[$PackageName].Context
    $command = @($LOCAL_STATUSES[$PackageName].Command)
    $slug = Get-GitHubRepoSlug $RepoPath
    if (-not $slug -or -not (Get-Command gh -ErrorAction SilentlyContinue)) {
        Write-Err "$PackageName's main requires the '$context' status, and GitHub cannot be read here (gh, or a GitHub origin)"
        return $false
    }
    Push-Location $RepoPath
    try {
        git fetch origin dev --quiet 2>&1 | Out-Null
        $head = "$(git rev-parse HEAD 2>$null)".Trim()
        $pushed = "$(git rev-parse origin/dev 2>$null)".Trim()
    }
    finally { Pop-Location }
    if (-not $head -or $head -ne $pushed) {
        Write-Err "$PackageName's HEAD ($head) is not origin/dev ($pushed): the '$context' status goes on the pushed head"
        return $false
    }
    $short = $head.Substring(0, 7)
    $state = Get-CommitStatusState $slug $head $context
    if ($null -eq $state) {
        Write-Err "Cannot read the '$context' status of $PackageName $short (gh api failed)"
        return $false
    }
    if ($state -eq "success") {
        Write-Skip "'$context' already passed on $PackageName $short"
        return $true
    }
    Write-Step "Running $PackageName's '$context' suite on $short (its main requires it, and no CI runner can run it)..."
    Write-Host "    $PYTHON $($command -join ' ')" -ForegroundColor DarkGray
    Push-Location $RepoPath
    try {
        & $PYTHON @command | Out-Host
        $code = $LASTEXITCODE
    }
    finally { Pop-Location }
    $state = Get-CommitStatusState $slug $head $context
    if ($code -eq 0 -and $state -eq "success") {
        Write-Success "'$context' passed and posted on $PackageName $short"
        return $true
    }
    Write-Err "$PackageName's '$context' run did not pass on $short (exit $code), so its main cannot take this release."
    Write-Host @"
  The run is the full suite with --strict-env, so a skipped environment fails it too:
  Unity's CLI and an editor with its license, and the fixtures (UNITYTK_TEST_ASSETS).
  Fix on dev (or stage the environment), then re-run this same command: every phase
  resumes, and the suite runs again on the new head.
"@ -ForegroundColor Yellow
    return $false
}

function Invoke-GitStdout {
    # Run git with $Arguments in $RepoPath (absolute), copying its stdout UNTOUCHED
    # into the writable stream $Destination; stderr is discarded. Returns git's exit
    # code. PowerShell's own capture of a native command DECODES stdout with the
    # console encoding - on a stock Windows console the OEM code page 437 - so
    # non-ASCII text and line endings do not survive it: an em dash in a CHANGELOG
    # reached the pythontk v0.9.40 Release body as three mojibake characters.
    param([string]$RepoPath, [string]$Arguments, [System.IO.Stream]$Destination)
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = (Get-Command git -CommandType Application | Select-Object -First 1).Path
    $psi.Arguments = $Arguments
    $psi.WorkingDirectory = $RepoPath
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $proc = [System.Diagnostics.Process]::Start($psi)
    try {
        # Drained alongside stdout: a full stderr pipe would stall git mid-copy.
        $stderr = $proc.StandardError.ReadToEndAsync()
        $proc.StandardOutput.BaseStream.CopyTo($Destination)
        $proc.WaitForExit()
        [void]$stderr.Wait(5000)
        return $proc.ExitCode
    }
    finally { $proc.Dispose() }
}

function Get-ReleaseNotes {
    # The CHANGELOG.md entries added between the previous release tag and
    # origin/main: the curated notes for the tag + GitHub Release. Keyed on TAGS,
    # not on `origin/main..dev` - the old delta was empty the moment the PR merged,
    # so a run that aborted after the merge could never reconstruct the notes and
    # the Release body had to be rebuilt by hand (26 KB of it, 2026-08-23).
    # Select-ReleaseNotes picks the entries out of the diff, bounded by the date of
    # the previous tag's commit. With no previous tag there is no boundary; the
    # Release is tag-only. Caller has fetched origin/main and the tags
    # (Invoke-FinalizePhase does).
    param([string]$RepoPath, [string]$Version)
    $target = [version]$Version
    $prev = $null
    foreach ($t in (Get-ReleaseTags $RepoPath)) {
        if ($t -lt $target) { $prev = $t }
    }
    if (-not $prev) { return "" }
    Push-Location $RepoPath
    try {
        if (-not (Test-Path "CHANGELOG.md")) { return "" }
        # Bytes decoded as UTF-8, never PowerShell's console-decoded capture (see
        # Invoke-GitStdout); a failed diff leaves no lines, so no notes.
        $buffer = New-Object System.IO.MemoryStream
        $null = Invoke-GitStdout (Get-Location).ProviderPath "diff v$prev..origin/main -- CHANGELOG.md" $buffer
        $diff = [System.Text.Encoding]::UTF8.GetString($buffer.ToArray()) -split "\r?\n"
        $since = git log -1 --format=%cs "v$prev" 2>$null
        return (Select-ReleaseNotes $diff $since)
    }
    finally { Pop-Location }
}

function Limit-ReleaseNotes {
    # GitHub refuses a Release body over 125,000 characters (HTTP 422, "body is
    # too long"), and a long release's entries pass it: pythontk 0.21.0's Release
    # was never created. Keeps whole entries ($CHANGELOG_BULLET starts one), in
    # order, while they fit with a closing line that says how many more there
    # are and links $Link (the CHANGELOG at the tag). Notes within $Max pass
    # through unchanged.
    param([string]$Notes, [string]$Link, [int]$Max = 125000)
    if ($Notes.Length -le $Max) { return $Notes }
    $entries = New-Object System.Collections.Generic.List[string]
    $current = New-Object System.Collections.Generic.List[string]
    foreach ($line in ($Notes -split "`n")) {
        if ($line -match $CHANGELOG_BULLET -and $current.Count) {
            $entries.Add(($current -join "`n").TrimEnd())
            $current.Clear()
        }
        $current.Add($line)
    }
    if ($current.Count) { $entries.Add(($current -join "`n").TrimEnd()) }
    $footer = { param($n) "... and $n more entr$(if ($n -eq 1) { 'y' } else { 'ies' }): the full notes are in $Link" }
    $kept = New-Object System.Collections.Generic.List[string]
    $length = 0
    foreach ($entry in $entries) {
        $tail = & $footer ($entries.Count - $kept.Count - 1)
        if ($length + $entry.Length + 2 + $tail.Length -gt $Max) { break }
        $kept.Add($entry)
        $length += $entry.Length + 1
    }
    $kept.Add("")
    $kept.Add((& $footer ($entries.Count - $kept.Count + 1)))
    return ($kept -join "`n")
}

function Select-ReleaseNotes {
    # The notes in a CHANGELOG.md diff: every ADDED top-level bullet dated on or
    # after $Since (YYYY-MM-DD, the previous release tag's commit date), with the
    # added lines that continue it in the same run - body paragraphs, sub-bullets.
    # A diff cannot tell an edit from an addition: a reworded or neutralized OLD
    # entry is `+` lines exactly like a new one, and taking every `+` line
    # republished it in the next Release. So a bullet dated before $Since is an
    # edited entry that already shipped and stays out, as do an undated bullet, a
    # heading (a new year's `## 2027` is structure, not a note) and an added line
    # that continues nothing kept (an edit inside an old entry's body).
    # A bullet dated ON $Since is kept: releases and new entries share days, and
    # dropping a new same-day entry would lose a note, where keeping one only
    # republishes an entry edited on the very day it shipped.
    param([string[]]$DiffLines, [string]$Since)
    $notes = @()
    $inHunk = $false
    $keep = $false
    foreach ($line in $DiffLines) {
        if ($line.StartsWith("@@")) { $inHunk = $true; $keep = $false; continue }
        # The file header, context and removed lines all end a run of added lines.
        if (-not $inHunk -or -not $line.StartsWith("+")) { $keep = $false; continue }
        $text = $line.Substring(1)
        if ($text.StartsWith("#")) { $keep = $false; continue }
        if ($text -match '^[-*+]\s') {
            # $CHANGELOG_BULLET (common.ps1): the same spelling of "an entry" that
            # names the absorb-commit, so the two readers cannot drift apart.
            $keep = ($text -match $CHANGELOG_BULLET) -and
                ([string]::CompareOrdinal($Matches['date'], $Since) -ge 0)
        }
        if ($keep) { $notes += $text }
    }
    return (($notes -join "`n").Trim())
}

function Test-GitHubReleaseExists {
    param([string]$RepoSlug, [string]$Tag)
    if (-not $RepoSlug -or -not (Get-Command gh -ErrorAction SilentlyContinue)) { return $false }
    gh release view $Tag --repo $RepoSlug --json tagName 2>&1 | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Get-ReleaseAssetNames {
    # The asset names on the GitHub Release at $Tag, or $null when there is no such
    # Release (or gh cannot say): ONE `gh release view` answers both. Returned
    # wrapped, so a Release with no assets is an empty array rather than $null.
    param([string]$RepoSlug, [string]$Tag)
    $json = gh release view $Tag --repo $RepoSlug --json assets 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    $names = @()
    if ($json) { $names = @((($json -join "`n") | ConvertFrom-Json).assets | ForEach-Object { $_.name }) }
    return ,$names
}

function Get-MissingReleaseAssets {
    # The $RELEASE_ASSETS paths of $PackageName whose file name is not in $Have, the
    # names a Release carries (gh names an asset after its file).
    param([string]$PackageName, [string[]]$Have)
    return @($RELEASE_ASSETS[$PackageName] | Where-Object { @($Have) -notcontains (Split-Path -Leaf $_) })
}

function Save-GitBlob {
    # Write the blob at $Spec (`<ref>:<path>`) to $Destination byte for byte, as
    # committed: Invoke-GitStdout copies git's raw stdout, where a PowerShell
    # pipeline would decode it and rewrite non-ASCII bytes and every line ending.
    # Returns $false when $Spec names no blob. Throws on an incomplete copy: an
    # asset a Release already carries is never re-uploaded, so a short file must
    # never reach gh.
    param([string]$RepoPath, [string]$Spec, [string]$Destination)
    Push-Location $RepoPath
    try {
        if ((git cat-file -t $Spec 2>$null) -ne "blob") { return $false }
        $size = [long](git cat-file -s $Spec 2>$null)
        $repo = (Get-Location).ProviderPath
    }
    finally { Pop-Location }
    $file = [System.IO.File]::Create($Destination)
    try { $code = Invoke-GitStdout $repo "cat-file blob `"$Spec`"" $file }
    finally { $file.Dispose() }
    $written = (Get-Item -LiteralPath $Destination).Length
    if ($code -ne 0 -or $written -ne $size) {
        throw "Incomplete copy of $Spec (git exit $code, $written of $size bytes)"
    }
    return $true
}

function Publish-ReleaseAssets {
    # Attach $RELEASE_ASSETS[$PackageName] to the Release at $Tag, skipping any the
    # Release already carries: a re-run completes an aborted upload and never
    # re-uploads. Each file goes up AS COMMITTED AT $Tag, never from the working
    # tree - a re-run or late finalize after dev moved on would otherwise attach
    # whatever is on disk now to an older Release, and since a present asset is
    # never re-uploaded, that wrong file would stay. Non-fatal, like the rest of
    # Complete-Release. Returns $true when anything was uploaded.
    param([string]$RepoPath, [string]$RepoSlug, [string]$PackageName, [string]$Tag)
    if (-not $RELEASE_ASSETS.ContainsKey($PackageName)) { return $false }
    $missing = @(Get-MissingReleaseAssets $PackageName (Get-ReleaseAssetNames $RepoSlug $Tag))
    if ($missing.Count -eq 0) { return $false }
    # gh names an asset after its file, so each is staged under its own leaf name.
    $stage = Join-Path ([System.IO.Path]::GetTempPath()) ("push-assets-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    $did = $false
    try {
        foreach ($rel in $missing) {
            $name = Split-Path -Leaf $rel
            $file = Join-Path $stage $name
            if (-not (Save-GitBlob $RepoPath "${Tag}:$rel" $file)) {
                Write-Host "  !! Release asset $rel is not a file at $Tag - not attached" -ForegroundColor Yellow
                continue
            }
            $out = gh release upload $Tag $file --repo $RepoSlug 2>&1
            if ($LASTEXITCODE -eq 0) {
                Write-Success "Release asset $name attached to $Tag"
                $did = $true
            } else {
                Write-Err "Release asset $name failed for $Tag (re-run to retry)"
                if ($out) { Write-Host "    $out" -ForegroundColor DarkGray }
            }
        }
    }
    finally {
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
    return $did
}

function Complete-Release {
    # Tag v<Version> at origin/main and cut the GitHub Release, each only if
    # absent. Both probes run every time: a previous run may have pushed the
    # tag and then failed on the Release, and "tag exists" must not hide
    # "Release missing". Non-fatal: the publish + merge already succeeded, so
    # the worst case is a re-run. Returns $true when anything was done.
    # Caller has fetched origin/main and the tags.
    param(
        [string]$RepoPath,
        [string]$RepoSlug,
        [string]$PackageName,
        [string]$Version
    )
    if (-not $Version) { return $false }
    $tag = "v$Version"
    $did = $false
    Push-Location $RepoPath
    try {
        $existing = git ls-remote --tags origin $tag 2>$null
        if (-not $existing) {
            $sha = (git rev-parse origin/main 2>$null)
            if ($LASTEXITCODE -ne 0 -or -not $sha) {
                Write-Err "Cannot resolve origin/main for tag $tag"
                return $false
            }
            $sha = $sha.Trim()
            # -f so a stale local tag from a prior failed run is re-pointed at the
            # released SHA (the ls-remote guard above already prevents re-tagging an
            # existing *remote* release, so this only ever fixes a local-only tag).
            git tag -f -a $tag $sha -m "$PackageName $tag" 2>&1 | Out-Null
            git push origin $tag 2>&1 | Out-Null
            if ($LASTEXITCODE -ne 0) {
                Write-Err "Failed to push tag $tag (create manually)"
                return $false
            }
            Write-Success "Tagged $tag"
            $did = $true
        }

        if (-not $RepoSlug -or -not (Get-Command gh -ErrorAction SilentlyContinue)) { return $did }
        if (Test-GitHubReleaseExists $RepoSlug $tag) {
            if (Publish-ReleaseAssets $RepoPath $RepoSlug $PackageName $tag) { $did = $true }
            return $did
        }

        $notes = Get-ReleaseNotes $RepoPath $Version
        if (-not $notes) {
            Write-Skip "No new dated CHANGELOG entries for $tag (tag-only, no Release)"
            return $did
        }
        $notes = Limit-ReleaseNotes $notes "https://github.com/$RepoSlug/blob/$tag/CHANGELOG.md"
        $tmp = [System.IO.Path]::GetTempFileName()
        try {
            [System.IO.File]::WriteAllText($tmp, $notes, (New-Object System.Text.UTF8Encoding $false))
            $out = gh release create $tag --repo $RepoSlug --title "$PackageName $tag" --notes-file $tmp --target main 2>&1
            if ($LASTEXITCODE -eq 0) {
                Write-Success "GitHub Release $tag created"
                $did = $true
                Publish-ReleaseAssets $RepoPath $RepoSlug $PackageName $tag | Out-Null
            } else {
                Write-Err "GitHub Release $tag failed (tag pushed; re-run to retry)"
                if ($out) { Write-Host "    $out" -ForegroundColor DarkGray }
            }
        }
        finally {
            Remove-Item $tmp -Force -ErrorAction SilentlyContinue
        }
        return $did
    }
    catch {
        Write-Err "Tag/release step error for $tag : $_"
        return $did
    }
    finally {
        Pop-Location
    }
}

function Get-MainVersion {
    # __version__ as committed on origin/main - never the working tree, which
    # may already hold the NEXT release's version. Caller has fetched origin/main.
    param([string]$PackageName, [string]$RepoPath)
    $rel = Get-VersionFile $RepoPath
    if (-not $rel) { return $null }
    Push-Location $RepoPath
    try {
        $content = git show "origin/main:$rel" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $content) { return $null }
        $joined = ($content -join "`n")
        if ($joined -match $VERSION_LINE) { return $Matches['ver'] }
        return $null
    }
    finally { Pop-Location }
}

function Invoke-FinalizePhase {
    # Reconcile origin/main with PyPI and the v* tags. Idempotent; runs at
    # package ENTRY (so a previous aborted run is completed before anything new
    # is prepared) and at EXIT (for this run's own release). Returns one of:
    #   "noop"            main's version is tagged and released (or nothing to do)
    #   "finalized"       tagged and/or released this call
    #   "publish-failed"  publish.yml CONCLUDED red for main's head: the merged
    #                     head cannot publish as it stands, and a fix merged on
    #                     top of it can (the caller's recovery)
    #   "failed"          the wait ran out (a run may still publish this version),
    #                     there was nothing to watch, or PyPI never showed it
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)

    # The ONE fetch for this phase; every helper below reads origin/main and the
    # tags as fetched here.
    Push-Location $RepoPath
    try { git fetch origin main --tags --quiet 2>&1 | Out-Null } finally { Pop-Location }

    $mainVer = Get-MainVersion $PackageName $RepoPath
    if (-not $mainVer) { return "noop" }
    $tag = "v$mainVer"
    $repoSlug = Get-GitHubRepoSlug $RepoPath
    $pypiName = Get-PypiProjectName $PackageName
    $tagged = @(Get-ReleaseTags $RepoPath | ForEach-Object { $_.ToString() }) -contains $mainVer

    # Fast exit: tagged, and either the Release exists or there is no GitHub to
    # hold one (local origin / no gh) - nothing this phase could add. For a package
    # with Release assets, "exists" means it carries every one: ONE
    # `gh release view --json assets` answers both, and a Release missing one (an
    # aborted upload) goes on to Complete-Release, which attaches it.
    if ($tagged) {
        $canRelease = $repoSlug -and (Get-Command gh -ErrorAction SilentlyContinue)
        if (-not $canRelease) { return "noop" }
        if ($RELEASE_ASSETS.ContainsKey($PackageName)) {
            $have = Get-ReleaseAssetNames $repoSlug $tag
            if ($null -ne $have -and @(Get-MissingReleaseAssets $PackageName $have).Count -eq 0) { return "noop" }
        } elseif (Test-GitHubReleaseExists $repoSlug $tag) { return "noop" }
    }

    $onIndex = $SkipPypiCheck -or (Test-PypiHasVersion $pypiName $mainVer)
    if (-not $onIndex) {
        # main carries a version PyPI does not have. Either publish.yml is still
        # running / failed, or this was a workflow-only merge whose version is the
        # previous (already tagged) release and publish.yml was paths-filtered out.
        if ($tagged) { return "noop" }
        if ($SkipWorkflowWait) {
            Write-Skip "Workflow wait skipped; $pypiName==$mainVer not yet on PyPI - finalize later"
            return "noop"
        }
        Write-Step "origin/main carries $PackageName $mainVer, not yet on PyPI - waiting for publish.yml..."
        $workflow = Wait-ForWorkflow $RepoPath $PackageName
        # The index has the last word: a run can upload and then fail a later step,
        # and a version PyPI holds is published whatever the run's colour -- a fix
        # must never be merged under it.
        if ($workflow -ne "success") {
            if (-not (Test-PypiHasVersion $pypiName $mainVer)) {
                Write-Err "publish.yml did not succeed for $PackageName $mainVer"
                if ($workflow -eq "failed") { return "publish-failed" }
                return "failed"
            }
            Write-Skip "$pypiName==$mainVer is on PyPI despite the publish run ($workflow) - finalizing it"
        }
        if (-not (Wait-PypiHasVersion $pypiName $mainVer -TimeoutSeconds $PypiVisibilityTimeoutSeconds)) {
            # BLOCKING, unlike the old tail: a tag is a promise that the version is
            # installable, and downstream pins in this run target it.
            Write-Err "$pypiName==$mainVer not visible on PyPI after ${PypiVisibilityTimeoutSeconds}s - not tagging"
            return "failed"
        }
    }
    if ($Versions) { $Versions[$PackageName] = $mainVer }

    if (Complete-Release $RepoPath $repoSlug $PackageName $mainVer) { return "finalized" }
    return "noop"
}

function Test-WorkspaceRootHygiene {
    # Non-fatal notice for residue sitting at the WORKSPACE ROOT -- the one
    # place in the tree no repo's .gitignore, `git status` or CI checkout can
    # see. Measured 2026-09-16 it held 132 MB: a full pythontk repo snapshot
    # (every commit of which was already in the live checkout) and a copy of
    # mayatk's mat_updater.py that had drifted 179 lines behind its source.
    #
    # A NOTICE, not a gate, and deliberately so. Root residue cannot change
    # what a release publishes, so failing the release over it would block a
    # correct publish for an unrelated reason -- which is how a gate earns the
    # reputation that gets it disabled. It runs here because Prepare is the
    # moment the maintainer is already looking at the tree.
    #
    # Once per invocation, not once per package: a five-package cascade would
    # otherwise print the same list five times.
    if ($script:WorkspaceRootChecked) { return }
    $script:WorkspaceRootChecked = $true

    $gate = Join-Path $PSScriptRoot "scripts\check_temp_artifacts.py"
    if (-not (Test-Path $gate)) { return }

    $out = & $PYTHON $gate --workspace-root
    if ($LASTEXITCODE -eq 0) { return }
    # The gate also scans every package; only its root lines are this notice's.
    $rootLines = @($out | Where-Object { $_ -match '\(workspace root;' })
    if ($rootLines.Count -eq 0) { return }

    Write-Step "Workspace-root hygiene: residue found outside every repo (not blocking this release)"
    $rootLines | ForEach-Object {
        Write-Host "    $_" -ForegroundColor DarkGray
    }
    Write-Host "    Clear it, or allowlist it in check_temp_artifacts.py with a reason." -ForegroundColor DarkGray
}

function Invoke-PreparePhase {
    # Turn an ARTIFACT delta into exactly one `Release X.Y.Z` commit on dev.
    # Returns a hashtable: @{ Class; Version; Committed } or $null on failure.
    param([string]$PackageName, [string]$RepoPath, [hashtable]$Versions)

    Test-WorkspaceRootHygiene

    if ($Merge -and -not $DryRun) {
        # Sync local dev with origin BEFORE deciding anything. Absorbs uncommitted
        # work as its own commit (same as before) and rebases onto origin/dev.
        # That commit is named from the package's own newest CHANGELOG bullet
        # unless the caller passed a subject: "Update" over a release's whole
        # working tree leaves history with nothing to search on.
        $absorbMessage = $CommitMessage
        if (-not $COMMIT_MESSAGE_EXPLICIT) {
            $fromChangelog = Get-ChangelogCommitMessage $RepoPath
            if ($fromChangelog) { $absorbMessage = $fromChangelog }
        }
        # The absorb is `git add -A`: only the tree the release gate judged may go in.
        if (-not (Assert-GatedTree $PackageName $RepoPath $Versions)) { return $null }
        if (-not (Sync-DevWithOrigin $RepoPath -CommitMessage $absorbMessage)) {
            Write-Err "Pre-release sync failed"
            return $null
        }
    }

    $class = Test-ReleaseDelta $PackageName $RepoPath $Versions
    Write-Host "  Delta: $class" -ForegroundColor White
    $result = @{ Class = $class; Version = $null; Committed = $false }
    if ($class -ne 'artifact') { return $result }

    $version = Resolve-ReleaseVersion $PackageName $RepoPath $Versions
    if (-not $version) {
        Write-Err "Cannot resolve a release version for $PackageName : neither PyPI nor a v* tag is reachable."
        Write-Err "Come online, or push a tag for the last published version, or use -SkipPypiCheck with tags present."
        return $null
    }
    # Semver gate, BEFORE anything is written: the verdict comes from source
    # against the published release's tag, so it can refuse while the tree is
    # still untouched.
    $publishedNow = Resolve-PublishedVersion $PackageName $RepoPath $Versions
    if ($publishedNow -and -not (Test-SemverGate $PackageName $publishedNow $version)) {
        return $null
    }

    $result.Version = $version
    $currentVer = Get-PackageVersion $RepoPath

    if ($DryRun) {
        if ($currentVer -ne $version) { Write-Step "[DryRun] Would release $PackageName $version (from $currentVer)" }
        else { Write-Step "[DryRun] Would release $PackageName $version (version already set on dev)" }
        $pins = Get-InternalPinUpdates $PackageName $RepoPath $Versions
        foreach ($dep in $pins.Keys) {
            Write-Step "[DryRun] Would pin $dep>=$($pins[$dep].To) (was >=$($pins[$dep].From))"
        }
        $ranges = Get-RangePinUpdates $PackageName $RepoPath $Versions
        foreach ($dep in $ranges.Keys) {
            Write-Step "[DryRun] Would pin $dep$($ranges[$dep].To) (was $($ranges[$dep].From))"
        }
        if (Test-Path (Join-Path $RepoPath "docs\PARITY_AUDIT.md")) {
            Write-Step "[DryRun] Would regenerate the parity artifacts and commit 'Release $version'"
        } else {
            Write-Step "[DryRun] Would commit 'Release $version'"
        }
        # Downstream DryRun classification must see this package as published at
        # its would-be version, exactly as a real run refreshes the map in Finalize.
        if ($Versions) { $Versions[$PackageName] = $version }
        return $result
    }

    # The version resolve and the semver verdict above ran on the absorbed tree; it
    # must still be the gated one before push.ps1 edits it (an edit that lands in a
    # file push.ps1 then rewrites would otherwise ride along as push.ps1's own).
    if (-not (Assert-GatedTree $PackageName $RepoPath $Versions)) { return $null }
    $preHash = $GATED_TREES[$PackageName]
    if (-not $preHash) { $preHash = Get-TreeHash $RepoPath }
    Push-Location $RepoPath
    try {
        if (-not (Switch-GitBranch dev)) { Write-Err "Checkout dev failed (prepare)"; return $null }

        $changed = $false
        if (Set-PackageVersion $RepoPath $version) {
            Write-Host "    Version: $currentVer -> $version" -ForegroundColor Cyan
            $changed = $true
        }
        if (Update-InternalPins $PackageName $RepoPath $Versions) { $changed = $true }
        if (Update-RangePins $PackageName $RepoPath $Versions) { $changed = $true }
        # push.ps1's own edit is the new pinned tree: what the Release commit holds.
        $null = Set-GatedTree $PackageName $RepoPath

        # A current parity pair in the release commit. tentacle's
        # `parity` job regenerates docs/PARITY_SURFACE.md and runs
        # generate_parity_audit.py --check, and publish.yml gates on the WHOLE
        # reusable tests.yml (needs: test -> uses: ./.github/workflows/tests.yml).
        # So a stale artifact MERGES -- parity is not a required check -- and then
        # SKIPS the publish, leaving the release merged-but-unpublished with the
        # cascade aborted behind it (measured 2026-08-23, tentacletk 0.13.76:
        # recovery needed a merge WITHOUT -Strict, because Finalize runs at package
        # entry and would otherwise re-dispatch the doomed publish first).
        # Keyed off the artifact rather than the package name: only tentacle has one.
        if (Test-Path (Join-Path $RepoPath "docs\PARITY_AUDIT.md")) {
            # Both artifacts are DERIVED from library source (mayatk + blendertk,
            # and the pythontk / uitk bases their classes inherit from), so a dirty
            # library tree would bake another session's WIP into what this release
            # publishes. In a cascade all four are already released and clean; this
            # guards the standalone -Packages tentacle run.
            $dirtyEngines = @()
            foreach ($eng in @('pythontk', 'uitk', 'mayatk', 'blendertk')) {
                $engPath = Join-Path $ROOT $eng
                if (Test-Path (Join-Path $engPath ".git")) {
                    if (git -C $engPath status --porcelain 2>$null) { $dirtyEngines += $eng }
                }
            }
            if ($dirtyEngines.Count -gt 0) {
                Write-Err "Parity artifacts derive from engine source, and $($dirtyEngines -join ' + ') has uncommitted changes."
                Write-Err "Regenerating now would bake that work into what this release publishes. Settle it first."
                return $null
            }
            # The sweep is a HARD gate: it exits 1 on a gap (a toolkit call a
            # shared Slots class makes that one host cannot resolve, or whose
            # signature does not take it) or a customwidgets lint. Failing here
            # costs seconds; the same failure
            # found in CI costs a merged PR whose publish never runs.
            # --write writes the report BEFORE returning its code, so a failure
            # leaves docs/PARITY_SURFACE.md on disk listing the offending rows --
            # that file IS the work list, which is why the message points at it
            # rather than at stdout (stdout here is the one "Wrote ..." line).
            $sweep = Join-Path $M3TRIK_SCRIPTS "compare_panel_surface.py"
            if (Test-Path $sweep) {
                & $PYTHON $sweep --all --write | Out-Null
                if ($LASTEXITCODE -ne 0) {
                    Write-Err "Parity sweep FAILS for $PackageName (a toolkit call one host cannot resolve, or a customwidgets lint)."
                    Write-Err "The rows are under 'Gaps' in docs/PARITY_SURFACE.md, just rewritten."
                    Write-Err "Add each operation to that host's library, or hide the call there (requires / slots.tools.HOSTS / a getattr guard), then re-run."
                    return $null
                }
            }
            $audit = Join-Path $M3TRIK_SCRIPTS "generate_parity_audit.py"
            if (Test-Path $audit) {
                $auditOut = & $PYTHON $audit 2>&1
                if ($LASTEXITCODE -ne 0) {
                    Write-Err "Parity audit regeneration failed for $PackageName"
                    if ($auditOut) { ($auditOut | Select-Object -Last 5) | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray } }
                    return $null
                }
            }
        }

        if (git status --porcelain) { $changed = $true }

        if ($changed) {
            # The generators above take seconds to minutes; an edit landing meanwhile
            # would ride `git add -A` into the Release commit.
            if (-not (Assert-GatedTree $PackageName $RepoPath $Versions)) { return $null }
            git add -A
            # Deliberately NOT tagged [skip ci]: this commit heads the dev branch the
            # release PR is opened from, and GitHub skips every workflow (tests.yml
            # included) for a [skip ci] head -- which is exactly how -UsePR once came
            # to merge release PRs that had never run a single check.
            git commit -m "Release $version" | Out-Null
            if ($LASTEXITCODE -ne 0) { Write-Err "Release commit failed"; return $null }
            Write-Success "Committed 'Release $version'"
            $result.Committed = $true
        } else {
            Write-Skip "dev already carries Release $version"
        }
    }
    finally { Pop-Location }

    # The version line and floors moved the source hash; the tree is push.ps1's
    # own mechanical edit on a tree whose receipts were just verified (or which
    # was exempt). Carry them across so a re-run after an abort passes its gate --
    # onto the pinned tree the commit was built from, never a fresh hash of the
    # working tree: an edit landing right after `git commit` would be in that one,
    # and would then pass the absorb before push as receipted.
    $postHash = $GATED_TREES[$PackageName]
    if (-not $postHash) { $postHash = Get-TreeHash $RepoPath }
    Copy-ReceiptsToTree $PackageName $preHash $postHash

    # Upstream floors this release pins, ranges included, must already be installable.
    if (-not $SkipPypiCheck) {
        $pinned = @()
        if ($REQUIRED_PINS.ContainsKey($PackageName)) { $pinned += $REQUIRED_PINS[$PackageName] }
        if ($RANGE_PINS -and $RANGE_PINS.ContainsKey($PackageName)) { $pinned += $RANGE_PINS[$PackageName] }
        foreach ($dep in $pinned) {
            if (-not $Versions.ContainsKey($dep)) { continue }
            $depVer = $Versions[$dep]
            $pypiName = Get-PypiProjectName $dep
            # Retry window sized to simple-index propagation: the dep may have
            # published minutes ago in this cascade (60s was measured too short 2026-08-13).
            if (-not (Wait-PypiHasVersion $pypiName $depVer -TimeoutSeconds 180)) {
                Write-Err "PyPI does not show $pypiName==$depVer yet (or cannot be reached)."
                Write-Err "Use -SkipPypiCheck to override, but this can break installs."
                return $null
            }
        }
    }
    # And a range must hold a release: a floor raised by hand above every one fails here.
    if (-not $SkipPypiCheck) {
        $unmet = @(Get-RangePinProblems $PackageName $RepoPath)
        if ($unmet.Count -gt 0) {
            Write-Err "PyPI has no release satisfying $($unmet -join ', ') yet (or cannot be reached)."
            Write-Err "Release that package first (list it in -Packages), then re-run."
            Write-Err "Use -SkipPypiCheck to override, but this can break installs."
            return $null
        }
    }
    return $result
}

Write-Header "Repository Manager"
if ($DryRun) { Write-Host "  [DRY RUN MODE]" -ForegroundColor Magenta }
if ($Merge) { Write-Host "  [MERGE MODE ENABLED]" -ForegroundColor Magenta }
if ($Strict) { Write-Host "  [STRICT MODE ENABLED]" -ForegroundColor Magenta }

# Normalize -Packages: allow comma-separated values and mixed forms.
if ($Packages) {
    $Packages = @(
        $Packages |
            ForEach-Object { $_ -split "," } |
            ForEach-Object { $_.Trim() } |
            Where-Object { $_ }
    )
}

# Receipt utility modes: record/show verification receipts and exit (no repo mutations).
if ($RecordReceipt -or $ShowReceipts) {
    if ($RecordReceipt -and -not $Packages) {
        Write-Err "-RecordReceipt requires -Packages (recording is an explicit per-package assertion)"
        exit 1
    }
    $receiptPkgs = if ($Packages) { $Packages } else { $STRICT_PACKAGES }
    $receiptFail = $false
    foreach ($pkg in $receiptPkgs) {
        $repoPath = Join-Path $ROOT $pkg
        if (-not (Test-Path (Join-Path $repoPath ".git"))) {
            Write-Err "Not a git repo: $repoPath"
            $receiptFail = $true
            continue
        }
        if ($RecordReceipt) {
            $checks = @($RecordReceipt | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            $key = Write-ReceiptEntry -PackageName $pkg -RepoPath $repoPath -Checks $checks
            if (-not $key) {
                Write-Err "Nothing recorded for $pkg"
                $receiptFail = $true
                continue
            }
            Write-Success "Recorded [$($checks -join ', ')] for $key"
        } else {
            $hash = Get-TreeHash $repoPath
            if (-not $hash) {
                $receiptFail = $true
                continue
            }
            $map = Read-Receipts
            $key = "$pkg@$hash"
            if ($map.ContainsKey($key)) {
                $states = foreach ($p in $map[$key].PSObject.Properties) {
                    $valid = Test-Receipt -PackageName $pkg -RepoPath $repoPath -Check $p.Name -TreeHash $hash
                    "$($p.Name)=$(if ($valid) { 'VALID' } else { 'EXPIRED' })"
                }
                Write-Host "  $key : $($states -join ', ')" -ForegroundColor Cyan
            } else {
                Write-Host "  $key : no receipts for current tree" -ForegroundColor DarkGray
            }
        }
    }
    if ($receiptFail) { exit 1 } else { exit 0 }
}

$stopOnFailure = ($Merge -and $Strict)
# "What is installable" per strict package (PyPI simple index ∪ v* tags). Each
# package's entry is refreshed to its released version as it finalizes in this
# run, so a downstream pin targets what was actually just published.
$publishedVersions = $null
if ($Strict) {
    $publishedVersions = Get-PublishedVersions
}

# Determine which repos to process
$reposToProcess = @()

if ($All) {
    $reposToProcess = Get-MemberRepos $ROOT
}
elseif ($Packages) {
    foreach ($pkg in $Packages) {
        $path = Join-Path $ROOT $pkg
        if (Test-Path $path) {
            $reposToProcess += Get-Item $path
        } else {
            Write-Err "Package not found: $pkg"
        }
    }
}

# If no packages selected yet, find defaults
if ($reposToProcess.Count -eq 0) {
    # Default: Process current directory if it's a repo
    $current = Get-Item .
    if (Test-Path (Join-Path $current.FullName ".git")) {
        $reposToProcess += $current
    } else {
        # Fallback to all if not in a repo and no args
        Write-Host "Current directory is not a git repository. Processing ALL repositories..." -ForegroundColor Yellow
        $reposToProcess = Get-MemberRepos $ROOT
    }
}

# ------------------------------------------------------------------------------------------------
# Auto-Cascade Dependencies (Robustness Fix)
# If a core package is selected in Strict mode, automatically include its downstream dependents.
# This ensures that version bumps propagate correctly through the ecosystem.
# ------------------------------------------------------------------------------------------------
if ($Strict) {
    # Every package that pins one in the run, transitively ($CASCADE_DEPENDENTS).
    $initialNames = @($reposToProcess.Name)
    $cascadeExtras = @()
    $queue = [System.Collections.Generic.Queue[string]]::new()
    foreach ($pkgName in $initialNames) { $queue.Enqueue($pkgName) }
    while ($queue.Count -gt 0) {
        $upstreamName = $queue.Dequeue()
        if (-not $CASCADE_DEPENDENTS.ContainsKey($upstreamName)) { continue }
        foreach ($downstream in $CASCADE_DEPENDENTS[$upstreamName]) {
            if ($initialNames -notcontains $downstream -and $cascadeExtras -notcontains $downstream) {
                $cascadeExtras += $downstream
                $queue.Enqueue($downstream)
            }
        }
    }

    if ($cascadeExtras.Count -gt 0) {
        Write-Host "  > Auto-including downstream dependencies: $($cascadeExtras -join ', ')" -ForegroundColor Cyan
        foreach ($extra in $cascadeExtras) {
            $path = Join-Path $ROOT $extra
            if (Test-Path $path) {
                $reposToProcess += Get-Item $path
            }
        }
    }
}

# Always enforce canonical release order if multiple packages are involved.
if ($reposToProcess.Count -gt 1) {
    $ordered = @()
    foreach ($name in $RELEASE_ORDER) {
        $match = $reposToProcess | Where-Object { $_.Name -eq $name }
        if ($match) {
            $ordered += $match
        }
    }
    $remaining = $reposToProcess | Where-Object { $RELEASE_ORDER -notcontains $_.Name }
    $reposToProcess = @($ordered + $remaining)
}

# ------------------------------------------------------------------------------------------------
# Public-hygiene and English-only gates (every run). A client identifier, or non-English text,
# in anything this run could commit, push or cut into Release notes stops it HERE, before any of
# that happens: a pushed leak cannot be recalled. The denylist lives outside every repo, so the
# check itself publishes nothing; a machine without it skips that scan, never the machine-path one
# (Test-PublicHygiene).
# ------------------------------------------------------------------------------------------------
if ($reposToProcess.Count -gt 0) {
    $hygieneNames = @($reposToProcess | ForEach-Object { $_.Name })
    Write-Step "Public hygiene: $($hygieneNames -join ', ')"
    if (-not (Test-PublicHygiene $ROOT $hygieneNames)) { exit 1 }
    Write-Step "English only: $($hygieneNames -join ', ')"
    if (-not (Test-EnglishOnly $ROOT $hygieneNames)) { exit 1 }
}

# ------------------------------------------------------------------------------------------------
# m3trik-first guard (Strict+Merge releases only). Each package's release PR runs
# `check_api_surface.py <pkg> --check` (and tentacle's parity gate) against m3trik@MAIN.
# Releasing while local m3trik/scripts differs from origin/main gates this release with the
# OLD tooling -- the 2026-08-01 incident
# the guard was written for (registries reverted: mayatk -495 / blendertk -234 lines, two
# failed parity-audit gates, a full re-release cycle). Push m3trik first.
# Accepted cost (maintainer, 2026-09-23): when the same release changes a sibling surface
# m3trik's OWN gates render, m3trik's CI (it clones the siblings' dev) reads red until the
# sibling lands, then clears on a re-run -- ~40 min measured 2026-09-20, no repair needed.
# Runs BEFORE the review gate: it is cheaper, and its remedy (push m3trik) precedes preflight.
# scripts/demos/ is left out: its scenarios are record_demos.py's alone, no release gate reads
# one, and a session recording clips holds them uncommitted for hours (a tentacle release held,
# 2026-11-30).
# ------------------------------------------------------------------------------------------------
if ($Merge -and $Strict -and -not $SkipReview) {
    $m3trikPath = Join-Path $ROOT "m3trik"
    if ((Test-Path (Join-Path $m3trikPath "scripts")) -and (Test-Path (Join-Path $m3trikPath ".git"))) {
        $m3trikDrift = $false
        $originMain = $null
        $gateScripts = @('scripts', ':(exclude)scripts/demos')
        Push-Location $m3trikPath
        try {
            git fetch origin main --quiet 2>&1 | Out-Null
            $originMain = git rev-parse --verify -q origin/main 2>$null
            if ($originMain) {
                git diff --quiet origin/main -- @gateScripts 2>$null
                if ($LASTEXITCODE -ne 0) { $m3trikDrift = $true }
                if (-not $m3trikDrift) {
                    $untrackedScripts = git ls-files --others --exclude-standard -- @gateScripts 2>$null
                    if ($untrackedScripts) { $m3trikDrift = $true }
                }
            }
        }
        finally { Pop-Location }
        if (-not $originMain) {
            Write-Header "m3trik-first guard"
            Write-Err "m3trik-first guard: cannot resolve origin/main (fetch failed?) - refusing to release"
            exit 1
        }
        if ($m3trikDrift) {
            Write-Header "m3trik-first guard"
            Write-Err "m3trik/scripts differs from origin/main (uncommitted, unpushed, or untracked changes)."
            Write-Host @"
  Each package's release PR runs its API retirement check (and tentacle its parity
  gate) with m3trik@main's scripts. Releasing now would
  gate this release with the OLD tooling.
  Fix: sync m3trik main first (pull, or commit and push), then re-run this same command.
  Emergency bypass: -SkipReview.
"@ -ForegroundColor Yellow
            exit 1
        }
        Write-Success "m3trik-first guard: m3trik/scripts matches origin/main"
    }
    else {
        Write-Skip "m3trik-first guard: skipped (m3trik/scripts or m3trik/.git not found at $m3trikPath)"
    }
}

# ------------------------------------------------------------------------------------------------
# Release gate (Strict+Merge releases only). A package with a real code delta may not release
# unless its CURRENT tree has BOTH a "review" and a "tests" receipt. Runs as a pre-pass BEFORE
# any repo mutation so (a) a failure has zero side effects and (b) the cascade's own mechanical
# commits (pin-sync, version bump) can't void a receipt mid-run. No-delta and housekeeping-only
# packages are exempt — "push everything" never demands review of untouched repos. Every tree
# it judges, exempt ones included, is pinned: each later commit re-checks it (Assert-GatedTree),
# so a tree that moves during the run is judged again instead of absorbed.
#
# The "tests" half is a HARD gate, not advisory: mayatk's and blendertk's pull_request
# tests workflow runs only the no-DCC subset, so the local receipt is the ONLY evidence
# that this exact tree's full suite ever ran. -SkipTestsReceipt
# waives that half alone and says so loudly; -SkipReview waives the whole pre-pass.
# The failure text carries the full protocol so any session (or human) can complete preflight
# without being re-instructed.
# ------------------------------------------------------------------------------------------------
# ------------------------------------------------------------------------------------------------
# Behind-remote preflight (-Merge). Every other rev-list in this script measures origin/dev..dev
# -- AHEAD. Nothing measured the reverse, so a repo the bump-version / API-registry bots once
# moved on looked pristine right up until the push failed, with every tree already mutated
# (2026-08-19: all five cascade repos sat 2 commits back at once, and only a manual check found
# it). Deliberately NOT under -SkipReview: that flag waives the review RECEIPT, and being behind
# is a fact about the remote no review can settle. Runs before any mutation, so failing is free.
# ------------------------------------------------------------------------------------------------
if ($Merge) {
    $behindRepos = @()
    foreach ($repo in $reposToProcess) {
        if ($STRICT_PACKAGES -notcontains $repo.Name) { continue }
        Push-Location $repo.FullName
        try {
            git fetch origin dev --quiet 2>&1 | Out-Null
            $bh = git rev-list --count dev..origin/dev 2>$null
            if ($bh -and [int]$bh -gt 0) { $behindRepos += "$($repo.Name) ($bh)" }
        }
        finally { Pop-Location }
    }
    if ($behindRepos.Count -gt 0) {
        Write-Header "Behind origin/dev"
        Write-Err "Local dev is behind: $($behindRepos -join ', ')"
        $behindNames = @($behindRepos | ForEach-Object { ($_ -split ' ')[0] })
        Write-Host @"
  Those commits are normally another machine's or session's pushes. Releasing
  now mutates every tree and then fails at push.

  Pull first, then re-run this command:
    '$($behindNames -join "','")' | ForEach-Object { git -C (Join-Path '$Root' `$_) pull --rebase }

  A pull changes the tree, so it also voids any receipt recorded before it --
  record review/tests AFTER pulling, never before.
"@ -ForegroundColor Yellow
        exit 1
    }
}

# ------------------------------------------------------------------------------------------------
# -GateReport: the release gate's verdicts as data. What a caller that RUNS the preflight (the
# release runner, scripts/Invoke-RunnerRelease.ps1) reads to learn which packages of this run owe
# which receipts: the gate's own rule (Get-GateVerdict) over the run's own set (auto-cascade
# included), so nothing restates either. One JSON line on the output stream, then exit 0:
#   [{package, sha, hash, class, exempt, missing}]
# sha is the commit judged, hash the source tree a receipt keys on, missing the receipts the gate
# would demand and this tree lacks. After every read-only pre-pass above; mutates nothing.
# ------------------------------------------------------------------------------------------------
if ($GateReport) {
    $gateRows = @(foreach ($repo in $reposToProcess) {
        if ($STRICT_PACKAGES -notcontains $repo.Name) { continue }
        $gateVerdict = Get-GateVerdict $repo.Name $repo.FullName $publishedVersions
        [ordered]@{
            package = $repo.Name
            sha     = "$(git -C $repo.FullName rev-parse HEAD 2>$null)"
            hash    = $gateVerdict.Hash
            class   = $gateVerdict.Class
            exempt  = $gateVerdict.Exempt
            missing = @($gateVerdict.Missing)
        }
    })
    ConvertTo-Json -InputObject $gateRows -Compress -Depth 3
    exit 0
}

if ($Merge -and $Strict -and -not $SkipReview) {
    $reviewMissing = @()
    $testsMissing = @()
    $testsBypassed = @()
    foreach ($repo in $reposToProcess) {
        $gateName = $repo.Name
        if ($STRICT_PACKAGES -notcontains $gateName) { continue }
        $gateVerdict = Get-GateVerdict $gateName $repo.FullName $publishedVersions
        # Pinned whatever the verdict: a package with nothing to judge NOW is exactly the
        # one a session can start editing during an upstream package's publish wait.
        $GATED_TREES[$gateName] = $gateVerdict.Hash
        if (-not $gateVerdict.HasDelta) { continue }
        if ($gateVerdict.Exempt) {
            Write-Skip "Review gate: $gateName $($gateVerdict.Exempt) (exempt)"
            continue
        }

        $gateHash = $gateVerdict.Hash
        if ($gateVerdict.Missing -contains 'review') {
            $reviewMissing += "$gateName@$gateHash"
        } else {
            Write-Success "Review receipt valid: $gateName@$gateHash"
        }
        if ($LOCAL_STATUSES.ContainsKey($gateName)) {
            Write-Skip "Tests: $gateName's are its '$($LOCAL_STATUSES[$gateName].Context)' run on the release head, before the merge"
        } elseif ($SkipTestsReceipt) {
            $testsBypassed += "$gateName@$gateHash"
        } elseif ($gateVerdict.Missing -contains 'tests') {
            $testsMissing += "$gateName@$gateHash"
        } else {
            Write-Success "Tests receipt valid: $gateName@$gateHash"
        }
    }
    if ($testsBypassed.Count -gt 0) {
        # A silent bypass switch is worse than no gate at all: it removes the one
        # signal that the tree is untested while leaving the reassuring log intact.
        Write-Header "TESTS RECEIPT GATE BYPASSED (-SkipTestsReceipt)"
        Write-Err "Releasing UNTESTED trees: $($testsBypassed -join ', ')"
        Write-Host @"
  Why this is loud: mayatk and blendertk have NO pull_request-triggered tests
  workflow, and their publish.yml gate is static analysis only -- so the local
  "tests" receipt is the ONLY evidence a suite ever ran against this tree.
  Bypassing it means nothing, anywhere, has tested what is about to reach PyPI.
  Prefer recording a real receipt:
    .\m3trik\push.ps1 -RecordReceipt tests -Packages <pkgs>
"@ -ForegroundColor Yellow
    }
    if ($reviewMissing.Count -gt 0 -or $testsMissing.Count -gt 0) {
        $missingNames = (@($reviewMissing + $testsMissing) |
            ForEach-Object { ($_ -split '@')[0] } |
            Select-Object -Unique) -join ','
        Write-Header "Release gate"
        if ($reviewMissing.Count -gt 0) {
            Write-Err "No review receipt for the current tree of: $($reviewMissing -join ', ')"
        }
        if ($testsMissing.Count -gt 0) {
            Write-Err "No tests receipt for the current tree of: $($testsMissing -join ', ')"
        }

        # A missing receipt has two opposite causes and, until now, one message.
        # "Never ran the suite" -> run it. "Another session is editing this tree"
        # -> running it records a receipt for a tree that is still moving, and the
        # next edit voids it again. Fresh mtimes tell the two apart in one line.
        $liveNames = @(@($reviewMissing + $testsMissing) |
            ForEach-Object { ($_ -split '@')[0] } | Select-Object -Unique)
        $liveFound = $false
        foreach ($ln in $liveNames) {
            $lp = Join-Path $Root $ln
            if (-not (Test-Path $lp)) { continue }
            # @(): Windows PowerShell gives a lone PSCustomObject no .Count, so one
            # fresh file read as none and the banner below never showed for it.
            $recent = @(Get-RecentlyModifiedFiles -RepoPath $lp -WithinMinutes 15)
            if ($recent.Count -gt 0) {
                if (-not $liveFound) {
                    Write-Host ""
                    Write-Host "  Another session may be editing these trees RIGHT NOW:" -ForegroundColor Red
                    $liveFound = $true
                }
                Write-ChangedFiles "$ln - $($recent.Count) file(s) changed in the last 15 min:" $recent
            }
        }
        if ($liveFound) {
            Write-Host @"
  If that is not you: WAIT for it to settle, then review/test/record. Recording
  now pins a receipt to a tree that is still changing, and -Merge does `git add
  -A` -- it would publish the other session's in-progress work to PyPI, which
  cannot be recalled.
"@ -ForegroundColor Yellow
        }

        Write-Host @"
  Release preflight (see m3trik/AGENTS.md), for each package listed:
    1. Review its release diff (git diff origin/main...dev + working tree):
       correctness -> DRY -> simplification -> efficiency. Implement fixes;
       out-of-scope findings -> .claude/BACKLOG.md.
    2. Run its test suite. The "tests" receipt is a HARD gate: mayatk and
       blendertk have no CI test workflow, so it is the only gate they get.
       -ShowReceipts tells you whether one is already valid for this tree.
    3. Record, then re-run this same push command:
       .\m3trik\push.ps1 -RecordReceipt review,tests -Packages $missingNames
  Bypasses: -SkipTestsReceipt (tests half only, loud), -SkipReview (whole
  pre-pass; also required to DryRun past it).
"@ -ForegroundColor Yellow
        exit 1
    }
}

# ------------------------------------------------------------------------------------------------
# Unity samples gate (-Merge, not -DryRun). unitytk's samples are exported through pythontk's and
# mayatk's Scene Exporter: a release of either that changes what a sample's export holds stops
# here (Test-UnitySamples). The export takes minutes, so it runs after every pre-pass that fails
# in seconds, and still before any mutation.
# ------------------------------------------------------------------------------------------------
$sampleProducers = @(Get-UnitySampleProducers @($reposToProcess | ForEach-Object { $_.Name }) $Merge $DryRun)
if ($sampleProducers.Count -gt 0) {
    Write-Step "Unity samples: $($sampleProducers -join ', ') export them"
    if (-not (Test-UnitySamples)) { exit 1 }
}

$results = @{}
$anyErrors = $false
$runNames = @($reposToProcess | ForEach-Object { $_.Name })
# Set by a lint, guardrail or budget failure in a cascade: later packages still finish a merged release
# (step 1), but none starts a new one.
$holdNewReleases = $false

foreach ($repo in $reposToProcess) {
    $pkgName = $repo.Name
    Write-Host ""
    Write-Host "Processing $pkgName..." -ForegroundColor Cyan

    $repoPath = $repo.FullName
    $isStrictPackage = $STRICT_PACKAGES -contains $pkgName

    # 0. Repo Safety Preflight
    if (-not (Test-RepoOperationSafe $repoPath)) {
        $results[$pkgName] = "unsafe-repo"
        $anyErrors = $true
        Write-Err "Repository is not in a safe state for automation"
        if ($stopOnFailure) { break }
        continue
    }
    if ($Strict -and $isStrictPackage) {
        $remoteSafe = (Test-RemoteConflictMarkers -RepoPath $repoPath -Ref "origin/main") -and
                      (Test-RemoteConflictMarkers -RepoPath $repoPath -Ref "origin/dev")
        if (-not $remoteSafe) {
            $results[$pkgName] = "unsafe-repo"
            $anyErrors = $true
            Write-Err "Repository is not in a safe state for automation"
            if ($stopOnFailure) { break }
            continue
        }
    }

    # 1. Finalize (entry): complete a previous run's merged-but-unfinished release
    #    BEFORE preparing anything new, so the version map and tags are truthful.
    #    When its publish CONCLUDED red and dev carries a delta that reaches main,
    #    that delta is the likely fix: merge it (Prepare -> Push -> Merge) and
    #    finalize once more at exit, instead of stopping here on every re-run
    #    (uitk 1.7.2, 2026-10-12: a test that failed only on the runner, fixed on
    #    dev, recovered by a hand-made PR). A wait that merely ran out never takes
    #    this path: that run may still publish the merged version, and a release
    #    merged on top would then carry code PyPI's copy of it lacks.
    $finalizedOnEntry = $false
    $finishOnExit = $false
    if ($Strict -and $isStrictPackage -and $Merge -and -not $DryRun) {
        $entry = Invoke-FinalizePhase $pkgName $repoPath $publishedVersions
        if ($entry -eq "publish-failed") {
            $pending = Get-GateVerdict $pkgName $repoPath $publishedVersions
            if ($pending.HasDelta -and $pending.Class -in @('artifact', 'must-reach-main')) {
                Write-Step "dev holds a delta origin/main lacks ($($pending.Class)): merging it, then finalizing $pkgName again"
                $finishOnExit = $true
            }
        }
        if (($entry -eq "failed" -or $entry -eq "publish-failed") -and -not $finishOnExit) {
            $results[$pkgName] = "workflow-failed"
            $anyErrors = $true
            Write-Err "A previously merged release could not be finalized - aborting remaining packages"
            break
        }
        if ($entry -eq "finalized") { $finalizedOnEntry = $true }
    }

    # 1b. The package's lint, the layout's guardrails (CODE_STANDARD sections 1 and 3) and the
    #     line budget, before anything
    #     of this package is committed or pushed. After Finalize, which commits nothing of dev,
    #     so a merged release finishes whatever dev has gained since; after the safety
    #     preflight, since the checks parse pyproject.toml and an unsafe tree is the
    #     preflight's to report. The budget counts every package of the run as the run would
    #     commit it, the rest as committed (docs/design/CONTEXT_BUDGET.md). A failure in a cascade
    #     holds the packages after it rather than breaking, so each still finishes its own
    #     merged release first.
    if ($holdNewReleases) {
        $results[$pkgName] = "held"
        continue
    }
    if (-not (Test-Lint $ROOT @($pkgName))) {
        $results[$pkgName] = "lint-failed"
        $anyErrors = $true
        if ($stopOnFailure) { $holdNewReleases = $true }
        continue
    }
    if (-not (Test-LayoutGuardrails $ROOT @($pkgName))) {
        $results[$pkgName] = "guardrails-failed"
        $anyErrors = $true
        if ($stopOnFailure) { $holdNewReleases = $true }
        continue
    }
    if (-not (Test-LineBudget $ROOT $runNames)) {
        $results[$pkgName] = "line-budget-failed"
        $anyErrors = $true
        if ($stopOnFailure) { $holdNewReleases = $true }
        continue
    }

    # 2. Prepare
    $prepared = @{ Class = 'artifact'; Version = $null; Committed = $false }
    if ($Strict -and $isStrictPackage) {
        if ($Merge) {
            $prepared = Invoke-PreparePhase $pkgName $repoPath $publishedVersions
            if (-not $prepared) {
                $results[$pkgName] = "prepare-failed"
                if ($TREE_REFUSED.ContainsKey($pkgName)) { $results[$pkgName] = "tree-moved" }
                $anyErrors = $true
                if ($stopOnFailure) { break }
                continue
            }
        }
        if ($prepared.Class -eq 'artifact') {
            if (-not $DryRun -and -not $SkipBuild) {
                # Known transient: `[Errno 13] Permission denied` with no path
                # (cloud-sync / AV briefly holding a file in dist/ or build/).
                # Re-running usually succeeds; -SkipBuild is the escape hatch.
                if (-not (Test-Build $pkgName $repoPath)) {
                    $results[$pkgName] = "build-failed"
                    $anyErrors = $true
                    Write-Err "Build failed - skipping push/merge"
                    if ($stopOnFailure) { break }
                    continue
                }
            } elseif ($SkipBuild) {
                Write-Skip "Build validation skipped"
            } else {
                Write-Step "[DryRun] Would validate build"
            }
        }
    } elseif ($Strict) {
        Write-Skip "Strict mode not supported for $pkgName (skipping build check)"
    }

    # 3. Push dev when ahead of its upstream (or dirty, in non-merge mode).
    Push-Location $repoPath
    try {
        $dirty = [bool](git status --porcelain 2>$null)
        $aheadOfOrigin = 0
        $upstream = (git rev-parse --abbrev-ref "@{u}" 2>$null)
        if ($upstream) { $a = git rev-list --count "$upstream..HEAD" 2>$null; if ($a) { $aheadOfOrigin = [int]$a } }
        git fetch origin main --quiet 2>&1 | Out-Null
        $aheadOfMain = 0
        $m = git rev-list --count "origin/main..dev" 2>$null
        if ($m) { $aheadOfMain = [int]$m }
    }
    finally { Pop-Location }
    $hasChanges = $dirty -or ($aheadOfOrigin -gt 0)

    # Merge when dev is ahead of ORIGIN/main by anything that must reach main.
    $needsMerge = $Merge -and ($aheadOfMain -gt 0) -and ($prepared.Class -in @('artifact', 'must-reach-main'))
    if ($Merge -and $aheadOfMain -gt 0 -and $prepared.Class -eq 'rides-along') {
        Write-Skip "Dev is ahead of main by CHANGELOG only (rides along with the next release)"
    }
    if ($finishOnExit -and -not $needsMerge) {
        $results[$pkgName] = "workflow-failed"
        $anyErrors = $true
        Write-Err "A previously merged release could not be finalized, and nothing on dev is left to merge - aborting remaining packages"
        break
    }

    if (-not $hasChanges -and -not $needsMerge) {
        if ($finalizedOnEntry) { $results[$pkgName] = "finalized" }
        else { Write-Skip "No changes to push and fully merged"; $results[$pkgName] = "skipped" }
        continue
    }
    if ($hasChanges) { Write-Host "  Has changes to push" -ForegroundColor White }
    if ($needsMerge) { Write-Host "  Dev is ahead of main (needs merge)" -ForegroundColor White }

    if ($hasChanges) {
        if ($DryRun) {
            Write-Step "[DryRun] Would push dev branch"
        } else {
            # Push-DevBranch absorbs a dirty tree as "Update" -- after Test-Build, the
            # longest wait between the Release commit and the push.
            if (-not (Assert-GatedTree $pkgName $repoPath $publishedVersions)) {
                $results[$pkgName] = "tree-moved"
                $anyErrors = $true
                if ($stopOnFailure) { break }
                continue
            }
            if (-not (Push-DevBranch $repoPath)) {
                $results[$pkgName] = "push-failed"
                $anyErrors = $true
                Write-Err "Push failed - skipping merge"
                if ($stopOnFailure) { break }
                continue
            }
        }
    }

    # 4. Merge to main
    if ($needsMerge) {
        if (-not (Test-MergeConflicts $repoPath)) {
            $results[$pkgName] = "merge-conflict"
            $anyErrors = $true
            Write-Err "Merge conflicts detected - skipping merge"
            if ($stopOnFailure) { break }
            continue
        }
        if ($DryRun) {
            if ($LOCAL_STATUSES.ContainsKey($pkgName)) {
                Write-Step "[DryRun] Would require '$($LOCAL_STATUSES[$pkgName].Context)' on the pushed head, running its suite there when absent"
            }
            if ($prepared.Class -eq 'must-reach-main') { Write-Step "[DryRun] Would merge to main WITHOUT a version (CI/docs-only delta)" }
            else { Write-Step "[DryRun] Would merge to main and push" }
        } else {
            # Branch protection requires it, so a merge without it could only sit BLOCKED.
            if (-not (Confirm-LocalStatus $pkgName $repoPath)) {
                $results[$pkgName] = "status-failed"
                $anyErrors = $true
                if ($stopOnFailure) { break }
                continue
            }
            $mergeOk = $false
            if ($UsePR) {
                $verdict = Merge-ToMainViaPR $repoPath $pkgName
                if ($verdict -eq "merged") { $mergeOk = $true }
                elseif ($verdict -eq "dead") { $results[$pkgName] = "merge-dead" }
                else { $results[$pkgName] = "merge-failed" }
            } else {
                $mergeOk = [bool](Merge-ToMain $repoPath)
                if (-not $mergeOk) { $results[$pkgName] = "merge-failed" }
            }
            if (-not $mergeOk) {
                $anyErrors = $true
                Write-Err "Merge did not complete"
                if ($stopOnFailure) { break }
                continue
            }
        }
    }

    # 5. Finalize (exit): this run's own release — wait for publish, PyPI, tag, Release.
    #    After a recovery merge too, whatever its class: main still carries the
    #    unpublished version, and a must-reach-main merge triggers no publish.yml
    #    (paths-filtered), which Wait-ForWorkflow dispatches when no run appears.
    $releasing = ($prepared.Class -eq 'artifact') -or $finishOnExit
    if ($Strict -and $isStrictPackage -and $Merge -and -not $DryRun -and $releasing -and $needsMerge) {
        $exit = Invoke-FinalizePhase $pkgName $repoPath $publishedVersions
        if ($exit -eq "failed" -or $exit -eq "publish-failed") {
            $results[$pkgName] = "workflow-failed"
            $anyErrors = $true
            Write-Err "Workflow failed or timed out - aborting remaining packages"
            break
        }
        $results[$pkgName] = "released"
    } elseif ($needsMerge -and $prepared.Class -eq 'must-reach-main') {
        $results[$pkgName] = "merged"
    } elseif ($finalizedOnEntry) {
        $results[$pkgName] = "finalized"
    } elseif ($DryRun) {
        $results[$pkgName] = "dry-run"
    } else {
        $results[$pkgName] = "success"
    }
}

# Summary
Write-Header "Summary"

foreach ($repo in $reposToProcess) {
    $pkg = $repo.Name
    $status = $results[$pkg]
    switch ($status) {
        "released" { Write-Success "$pkg - Released" }
        "merged" { Write-Success "$pkg - Merged to main (no version: CI/docs-only delta)" }
        "finalized" { Write-Success "$pkg - Finalized a previously merged release" }
        "success" { Write-Success "$pkg - Completed" }
        "skipped" { Write-Skip "$pkg - No changes" }
        "prepare-failed" { Write-Err "$pkg - Release preparation failed" }
        "build-failed" { Write-Err "$pkg - Build failed" }
        "push-failed" { Write-Err "$pkg - Push failed" }
        "tree-moved" { Write-Err "$pkg - Changed after the release gate passed it; nothing committed (see above)" }
        "merge-dead" { Write-Err "$pkg - PR cannot merge (conflict, a red REQUIRED check, or a missing review; see above)" }
        "status-failed" { Write-Err "$pkg - Its '$($LOCAL_STATUSES[$pkg].Context)' run did not pass on the pushed head; not merged (see above)" }
        "merge-failed" { Write-Err "$pkg - Merge failed" }
        "merge-conflict" { Write-Err "$pkg - Merge conflicts" }
        "workflow-failed" { Write-Err "$pkg - Workflow failed/timed out" }
        "unsafe-repo" { Write-Err "$pkg - Unsafe repo state" }
        "lint-failed" { Write-Err "$pkg - Lint failed; no new release prepared (see above)" }
        "guardrails-failed" { Write-Err "$pkg - Layout guardrails failed; no new release prepared (see above)" }
        "line-budget-failed" { Write-Err "$pkg - Past the line budget; no new release prepared (see above)" }
        "held" { Write-Err "$pkg - Held: an earlier package failed its lint, guardrails or line budget, so no new release started" }
        "dry-run" { Write-Host "  o $pkg - Dry Run OK" -ForegroundColor Cyan }
        default { Write-Host "  ? $pkg - Not processed" -ForegroundColor DarkGray }
    }
}

if ($anyErrors) {
    exit 1
}

"""
Test suite for push.ps1.

Tests push.ps1 functionality and package structure
without actually publishing to PyPI.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]

#: Windows PowerShell where it exists (the release runs under 5.1), else PowerShell 7
#: (`pwsh`) -- how push.ps1 runs off Windows.
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh") or "powershell"
M3TRIK_DIR = ROOT / "m3trik"
PACKAGES = ["pythontk", "uitk", "mayatk", "blendertk", "tentacle"]
DUMMY_VERSIONS = ["0.1.0", "0.2.0", "0.3.0", "0.4.0", "0.5.0"]

#: ``__version__ = "X.Y.Z"`` as written in every package ``__init__.py``. The
#: value is captured loosely on purpose: the semver check has to SEE a
#: malformed version to reject it, so this must not filter one out.
_VERSION_RE = re.compile(r'__version__\s*=\s*["\']([^"\']+)["\']')


def version_in(text):
    """The ``__version__`` declared in *text*.

    Parameters:
        text (str): Contents of a package ``__init__.py``.

    Returns:
        str | None: The declared version, or None when *text* declares none.
    """
    match = _VERSION_RE.search(text)
    return match.group(1) if match else None


def _end_tree(proc):
    """End *proc* (this suite's own child) and every process it started."""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            capture_output=True,
            timeout=60,
        )
    proc.kill()
    try:
        proc.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        pass


class TestSemverGate(unittest.TestCase):
    """A release that REMOVES public API may not ship as a patch.

    `Resolve-ReleaseVersion` steps a patch from what PyPI published unless
    `__version__` was hand-raised, and nothing consulted the change set -- so
    a removal shipped under a floor that resolves it as a bugfix. Measured
    2026-09-19: blendertk removed the public `smart_bake=` keyword (a
    `TypeError` for any caller) and would have cut 0.8.1 from 0.8.0; it was
    caught by hand and bumped to 0.9.0.

    The gate's decision table is exercised directly, with the verdict stubbed:
    `Get-RequiredBump` shells out to `check_api_surface.py --semver`, which is
    tested on its own (`test_check_api_surface.TestSemverVerdict`), and is run
    for real against a stub script in `TestRequiredBumpAsksTheScript`. What
    matters here is that push.ps1 acts on the answer -- and refuses when it
    cannot get one.
    """

    # `Write-Err` is taken from common.ps1, NOT stubbed: it is `Write-Host`, so
    # it writes to the host stream and leaves the function's return value a
    # clean Boolean. Were it ever changed to `Write-Output`, every refusal
    # message would join the pipeline, `Test-SemverGate` would return an ARRAY,
    # `-not <non-empty array>` would be $false, and the gate would silently
    # stop refusing anything -- so the faithful function is part of the test.
    # Results carry a RESULT: prefix because the refusal text itself contains
    # `=` (`Set __version__ = "0.18.0"`).
    HARNESS = r"""
$ErrorActionPreference = 'Stop'
$errs = $null; $toks = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{script}', [ref]$toks, [ref]$errs)
if ($errs) {{ throw "push.ps1 does not parse" }}
$common = [System.Management.Automation.Language.Parser]::ParseFile('{common}', [ref]$toks, [ref]$errs)
foreach ($pair in @(@($ast, 'Test-SemverGate'), @($ast, 'ConvertTo-VersionOrNull'), @($common, 'Write-Err'))) {{
    $tree = $pair[0]; $n = $pair[1]
    $f = $tree.FindAll({{ param($x) $x -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $x.Name -eq $n }}, $true)[0]
    if (-not $f) {{ throw "missing function $n" }}
    Invoke-Expression $f.Extent.Text
}}
function Get-RequiredBump {{ param($p) return $global:verdict }}
$global:verdict = @{{ bump = 'minor'; reasons = @('mod.py::Widget.spin') }}
$AllowBreakingPatch = $false
"RESULT:removal_as_patch=$([bool](Test-SemverGate 'p' '0.17.0' '0.17.1'))"
"RESULT:removal_as_minor=$([bool](Test-SemverGate 'p' '0.17.0' '0.18.0'))"
"RESULT:removal_as_major=$([bool](Test-SemverGate 'p' '0.17.0' '1.0.0'))"
$AllowBreakingPatch = $true
"RESULT:override=$([bool](Test-SemverGate 'p' '0.17.0' '0.17.1'))"
$AllowBreakingPatch = $false
$global:verdict = @{{ bump = 'patch'; reasons = @() }}
"RESULT:clean_as_patch=$([bool](Test-SemverGate 'p' '0.17.0' '0.17.1'))"
$global:verdict = $null
"RESULT:unknown_verdict=$([bool](Test-SemverGate 'p' '0.17.0' '0.17.1'))"
$global:verdict = @{{ failed = 'no baseline: none (v0.17.0 names no commit)'; detail = @('no verdict for p') }}
"RESULT:failed_verdict=$([bool](Test-SemverGate 'p' '0.17.0' '0.17.1'))"
$AllowBreakingPatch = $true
"RESULT:failed_verdict_override=$([bool](Test-SemverGate 'p' '0.17.0' '0.17.1'))"
$AllowBreakingPatch = $false
$global:verdict = @{{ bump = 'minor'; reasons = @('x') }}
"RESULT:unparseable_published=$([bool](Test-SemverGate 'p' 'not-a-version' '0.17.1'))"
$global:verdict = @{{ bump = 'minor'; reasons = @('mod.py::Widget.spin'); unaccounted = @('mod.py::Widget.spin') }}
"RESULT:unaccounted_as_minor=$([bool](Test-SemverGate 'p' '0.17.0' '0.18.0'))"
$AllowBreakingPatch = $true
"RESULT:unaccounted_override=$([bool](Test-SemverGate 'p' '0.17.0' '0.18.0'))"
$AllowBreakingPatch = $false
$global:verdict = @{{ bump = 'minor'; reasons = @('mod.py::Widget.spin'); unaccounted = @() }}
"RESULT:moved_out_as_minor=$([bool](Test-SemverGate 'p' '0.17.0' '0.18.0'))"
$global:verdict = @{{ bump = 'minor'; reasons = @('mod.py::Widget.spin'); unaccounted = @(); held = @(@{{ key = 'mod.py::Widget.spin'; remove_in = '0.18.0'; since = '2026-11-01'; not_before = '2026-12-01' }}) }}
"RESULT:held_as_minor=$([bool](Test-SemverGate 'p' '0.17.0' '0.18.0'))"
$AllowBreakingPatch = $true
"RESULT:held_override=$([bool](Test-SemverGate 'p' '0.17.0' '0.18.0'))"
$AllowBreakingPatch = $false
"""

    @classmethod
    def setUpClass(cls):
        result = subprocess.run(
            [
                POWERSHELL,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                cls.HARNESS.format(
                    script=(M3TRIK_DIR / "push.ps1").as_posix(),
                    common=(M3TRIK_DIR / "common.ps1").as_posix(),
                ),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            raise unittest.SkipTest(f"harness failed: {result.stdout}\n{result.stderr}")
        cls.stdout = result.stdout
        cls.answers = dict(
            line[len("RESULT:") :].split("=", 1)
            for line in result.stdout.splitlines()
            if line.startswith("RESULT:")
        )

    def _assert(self, key, expected):
        self.assertIn(key, self.answers, f"harness printed no {key}: {self.answers}")
        self.assertEqual(
            self.answers[key].strip(),
            str(expected),
            f"{key}: expected {expected}",
        )

    def test_a_removal_may_not_ship_as_a_patch(self):
        self._assert("removal_as_patch", False)

    def test_a_removal_nothing_accounts_for_is_refused_even_as_a_minor(self):
        """A name gone with no ptk.Deprecation alias and no MOVED_NAMES entry
        is a break whatever the version says: a caller gets a bare
        AttributeError instead of where the name went."""
        self._assert("unaccounted_as_minor", False)
        self._assert("unaccounted_override", True)

    def test_a_name_that_moved_out_ships_as_a_minor(self):
        self._assert("moved_out_as_minor", True)

    def test_a_removal_its_notice_still_holds_is_refused_naming_it_and_its_date(self):
        """``--semver`` lists a removal inside its notice's window under
        ``held``; push.ps1 refused it only as "no semver verdict", with a
        fetch-the-tags hint. Added: 2026-11-08"""
        self._assert("held_as_minor", False)
        self._assert("held_override", True)
        refusal = self.stdout.split("RESULT:moved_out_as_minor", 1)[1].split("RESULT:held_as_minor", 1)[0]
        self.assertIn("mod.py::Widget.spin", refusal)
        self.assertIn("2026-12-01", refusal)
        self.assertIn("still hold", refusal)
        self.assertNotIn("no semver verdict", refusal)

    def test_a_removal_ships_as_a_minor_or_major(self):
        self._assert("removal_as_minor", True)
        self._assert("removal_as_major", True)

    def test_the_override_is_honoured(self):
        """A deliberate exception (retiring something provably unreachable)
        must not need the gate edited out."""
        self._assert("override", True)

    def test_a_delta_that_removes_nothing_is_unconstrained(self):
        self._assert("clean_as_patch", True)

    def test_no_script_to_ask_does_not_block_the_release(self):
        """A hermetic -Root run has no m3trik scripts: there is nothing to ask."""
        self._assert("unknown_verdict", True)

    def test_a_verdict_the_script_could_not_give_is_refused(self):
        """A crash, unparseable output or a missing baseline read as a clean
        patch (review: a tag missing from the checkout shipped a removal as
        a patch). Refused, with -AllowBreakingPatch as the deliberate way past."""
        self._assert("failed_verdict", False)
        self._assert("failed_verdict_override", True)

    def test_an_unparseable_published_version_does_not_block(self):
        self._assert("unparseable_published", True)


class TestRequiredBumpAsksTheScript(unittest.TestCase):
    """The real `Get-RequiredBump` against a stub `check_api_surface.py` that
    records its argv: the published version's tag reaches the script, and a
    script that fails, prints no verdict or has no baseline is a FAILED
    verdict carrying its stderr -- measured by review: a crash, or a tag
    missing from the checkout, read as a clean patch."""

    STUB = (
        "import json, pathlib, sys\n"
        "here = pathlib.Path(__file__).parent\n"
        "mode = (here / 'mode.txt').read_text().strip()\n"
        "(here / f'argv_{mode}.json').write_text(json.dumps(sys.argv[1:]))\n"
        "row = {'package': sys.argv[1], 'reasons': [], 'unaccounted': []}\n"
        "if mode == 'ok':\n"
        "    print(json.dumps([dict(row, bump='minor', reasons=['m.py::X'], baseline='the last release (v0.17.0)')]))\n"
        "elif mode == 'held':\n"
        "    held = [{'key': 'm.py::X', 'remove_in': '0.18.0', 'since': '2026-11-01', 'not_before': '2026-12-01'}]\n"
        "    print(json.dumps([dict(row, bump='minor', reasons=['m.py::X'], held=held, baseline='the last release (v0.17.0)')]))\n"
        "    print('pkg removes 1 name(s) their notices still hold', file=sys.stderr)\n"
        "    sys.exit(1)\n"
        "elif mode == 'crash':\n"
        "    print('Traceback: boom', file=sys.stderr)\n"
        "    sys.exit(1)\n"
        "elif mode == 'none':\n"
        "    print(json.dumps([dict(row, bump=None, baseline='none (v0.17.0 names no commit in pkg: fetch its tags)')]))\n"
        "    print('no verdict for pkg', file=sys.stderr)\n"
        "    sys.exit(2)\n"
        "else:\n"
        "    print('not json')\n"
    )

    HARNESS = r"""
$ErrorActionPreference = 'Continue'
$errs = $null; $toks = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{script}', [ref]$toks, [ref]$errs)
$f = $ast.FindAll({{ param($x) $x -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $x.Name -eq 'Get-RequiredBump' }}, $true)[0]
Invoke-Expression $f.Extent.Text
$PYTHON = '{python}'
$M3TRIK_SCRIPTS = '{scripts}'
foreach ($mode in 'ok', 'held', 'crash', 'none', 'garbage') {{
    Set-Content -Path (Join-Path $M3TRIK_SCRIPTS 'mode.txt') -Value $mode
    $r = Get-RequiredBump 'pkg' '0.17.0'
    $held = (@($r.held | Where-Object {{ $_ }} | ForEach-Object {{ "$($_.key)@$($_.not_before)" }})) -join ','
    "RESULT:$mode=bump:$($r.bump)|failed:$($r.failed)|detail:$((@($r.detail)) -join ' / ')|held:$held"
}}
$M3TRIK_SCRIPTS = '{empty}'
$r = Get-RequiredBump 'pkg' '0.17.0'
"RESULT:absent=$($null -eq $r)"
"""

    @classmethod
    def setUpClass(cls):
        td = tempfile.TemporaryDirectory()
        cls.addClassCleanup(td.cleanup)
        cls.scripts = Path(td.name) / "scripts"
        cls.scripts.mkdir()
        (cls.scripts / "check_api_surface.py").write_text(cls.STUB, encoding="utf-8")
        empty = Path(td.name) / "empty"
        empty.mkdir()
        result = subprocess.run(
            [
                POWERSHELL,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                cls.HARNESS.format(
                    script=(M3TRIK_DIR / "push.ps1").as_posix(),
                    python=sys.executable,
                    scripts=cls.scripts.as_posix(),
                    empty=empty.as_posix(),
                ),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            raise unittest.SkipTest(f"harness failed: {result.stdout}\n{result.stderr}")
        cls.answers = dict(
            line[len("RESULT:") :].split("=", 1)
            for line in result.stdout.splitlines()
            if line.startswith("RESULT:")
        )

    def test_the_published_versions_tag_reaches_the_script(self):
        argv = json.loads((self.scripts / "argv_ok.json").read_text(encoding="utf-8"))
        self.assertEqual(argv, ["pkg", "--semver", "--since", "v0.17.0"])
        self.assertTrue(self.answers["ok"].startswith("bump:minor|failed:|"), self.answers)

    def test_a_held_removal_is_a_verdict_not_a_failure(self):
        """The script exits 1 for a held removal, with its JSON: that is the
        verdict (``held``), never "exited 1". Added: 2026-11-08"""
        self.assertTrue(self.answers["held"].startswith("bump:minor|failed:|"), self.answers)
        self.assertTrue(self.answers["held"].strip().endswith("held:m.py::X@2026-12-01"), self.answers)

    def test_a_script_that_fails_is_a_failed_verdict_with_its_stderr(self):
        self.assertIn("failed:check_api_surface.py exited 1", self.answers["crash"])
        self.assertIn("Traceback: boom", self.answers["crash"])

    def test_no_baseline_is_a_failed_verdict_naming_why(self):
        self.assertIn(
            "failed:no baseline: none (v0.17.0 names no commit in pkg: fetch its tags)",
            self.answers["none"],
        )
        self.assertIn("no verdict for pkg", self.answers["none"])

    def test_output_that_does_not_parse_is_a_failed_verdict(self):
        self.assertIn("failed:check_api_surface.py printed no verdict", self.answers["garbage"])
        self.assertIn("not json", self.answers["garbage"])

    def test_no_script_here_asks_nothing(self):
        """A hermetic -Root run has no m3trik scripts: the gate is skipped."""
        self.assertEqual(self.answers["absent"].strip(), "True")


@unittest.skipUnless(os.name == "nt", "the stub interpreter is a .cmd")
class TestBuildJobsReachPython(unittest.TestCase):
    """`Test-Build` runs `python -m build` and `twine check` in `Start-Job`,
    another PowerShell process: common.ps1's script-scope `$PYTHON` is not
    there, so `& $PYTHON` inside the job was `& $null` -- it threw, printed
    nothing, the empty build output passed the error scan, and every -Strict
    release then failed at "Twine validation failed" having built nothing
    (every other test here passes -SkipBuild). The real function runs against
    a stub interpreter that announces itself; its line must come back."""

    HARNESS = r"""
$ErrorActionPreference = 'Continue'
. '{common}'
$PYTHON = '{stub}'
$errs = $null; $toks = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{script}', [ref]$toks, [ref]$errs)
if ($errs) {{ throw "push.ps1 does not parse" }}
$f = $ast.FindAll({{ param($x) $x -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $x.Name -eq 'Test-Build' }}, $true)[0]
Invoke-Expression $f.Extent.Text
"RESULT:returned=$(Test-Build 'stub_pkg' '{repo}')"
"""

    def test_the_build_job_runs_the_resolved_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "stub_python.cmd"
            stub.write_text(
                "@echo off\r\necho stub-python error: ran with %*\r\nexit /b 1\r\n",
                encoding="ascii",
            )
            repo = Path(tmp) / "repo"
            repo.mkdir()
            result = subprocess.run(
                [
                    POWERSHELL,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-Command",
                    self.HARNESS.format(
                        script=(M3TRIK_DIR / "push.ps1").as_posix(),
                        common=(M3TRIK_DIR / "common.ps1").as_posix(),
                        stub=stub.as_posix(),
                        repo=repo.as_posix(),
                    ),
                ],
                capture_output=True,
                text=True,
                timeout=240,
            )
        out = result.stdout + result.stderr
        self.assertIn("stub-python error: ran with -m build --wheel", out, out)
        self.assertIn("Build failed!", out, out)
        self.assertIn("RESULT:returned=False", out, out)


class TestPushScript(unittest.TestCase):
    """Tests for push.ps1"""

    def test_script_exists(self):
        """Verify push.ps1 exists"""
        script = M3TRIK_DIR / "push.ps1"
        self.assertTrue(script.exists(), f"Script not found: {script}")

    def test_dry_run_validates_builds(self):
        """Test dry run validates builds (hermetic).

        Uses temporary repos via -Root so local workspace state (e.g. an
        in-progress rebase) can't break the test.
        """
        script = M3TRIK_DIR / "push.ps1"

        # Create a hermetic root with dummy git repos
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # Minimal strict package set (just enough to exercise the script)
            reg = TestPushScriptRegressions()
            for pkg, ver in zip(PACKAGES, DUMMY_VERSIONS):
                reg._init_dummy_repo(root, pkg, ver, ["qtpy"])

            result = subprocess.run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-DryRun",
                    "-Strict",
                    "-All",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                ],
                capture_output=True,
                text=True,
                cwd=str(root),
                timeout=240,
            )

        output = result.stdout + result.stderr
        # Should complete without errors
        self.assertEqual(result.returncode, 0, f"Dry run failed: {output}")
        self.assertIn("[DRY RUN MODE]", output)
        self.assertIn("[STRICT MODE ENABLED]", output)

        # Verify it skips packages with no changes
        self.assertIn("No changes to push and fully merged", output)


class TestPushScriptRegressions(unittest.TestCase):
    """Regression tests for release safety and ordering.

    These tests run against temporary git repos using -Root to avoid
    mutating the real workspace repos.
    """

    @staticmethod
    def _have_git() -> bool:
        try:
            r = subprocess.run(["git", "--version"], capture_output=True, text=True)
            return r.returncode == 0
        except FileNotFoundError:
            return False

    @staticmethod
    def _have_gh_auth() -> bool:
        """True when `gh` is installed AND logged in.

        A capability probe, not a preference: push.ps1 checks gh auth BEFORE it
        validates the origin URL, so a test that wants the origin-URL error has
        to get past the auth gate first. Unauthenticated, push.ps1 stops at
        "gh is not authenticated" and the assertion reads as a regression when
        it is only a missing credential -- which is every CI runner.
        """
        try:
            r = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
            return r.returncode == 0
        except FileNotFoundError:
            return False

    def _run(self, args, cwd: Path, timeout=120, env=None):
        """*args* run in *cwd*; past *timeout* its whole tree is ended and
        ``subprocess.TimeoutExpired`` raised. ``subprocess.run`` ends only the
        child, then waits for its pipes, which a grandchild still holds: a
        stubbed release that reached a real export (mayapy) stalled the suite
        with no summary instead of failing this test (2026-11-08)."""
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            cwd=str(cwd),
            env=env,
        )
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _end_tree(proc)
            raise
        return subprocess.CompletedProcess(args, proc.returncode, out, err)

    def _git(self, repo: Path, *args):
        r = self._run(["git", *args], cwd=repo)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {r.stdout}{r.stderr}")
        return r

    def _init_dummy_repo(self, root: Path, name: str, version: str, requirements_lines):
        """Create a local repo with origin remote and main/dev branches.

        Mirrors the real packages' shape: dynamic version (`{attr =
        "<pkg>.__version__"}`, read from `__init__.py`) and internal pins
        declared as `"pkg>=X.Y.Z"` entries in pyproject.toml's `dependencies`
        list — the exact format Sync-PyProjectDepsToLocalVersions' regex
        matches. `requirements.txt` is deprecated repo-wide and no longer
        created; any `==`-pinned entry is normalized to `>=` since that's the
        only operator the real sync logic understands.
        """
        repo = root / name
        repo.mkdir(parents=True, exist_ok=True)

        # Init repo
        self._git(repo, "init")
        self._git(repo, "config", "user.email", "ci@example.com")
        self._git(repo, "config", "user.name", "CI")

        # Package structure
        pkg_dir = repo / name
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / "__init__.py").write_text(
            f'__package__ = "{name}"\n__version__ = "{version}"\n', encoding="utf-8"
        )
        deps = [line.replace("==", ">=") for line in requirements_lines]
        deps_toml = ",\n    ".join(f'"{d}"' for d in deps)
        (repo / "pyproject.toml").write_text(
            "[project]\n"
            f'name = "{name}"\n'
            f'version = {{attr = "{name}.__version__"}}\n'
            f"dependencies = [\n    {deps_toml}\n]\n",
            encoding="utf-8",
        )

        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "init")
        self._git(repo, "branch", "-M", "main")
        # The initial version is a PUBLISHED release, as every real package's
        # main is: tagged v<version>. Under -SkipPypiCheck the highest v* tag on
        # origin is the only source of "what is published", so the release
        # version steps from it (0.1.0 -> 0.1.1) exactly as a live run steps
        # from the PyPI index.
        self._git(repo, "tag", "-a", f"v{version}", "-m", f"{name} v{version}")
        self._git(repo, "checkout", "-b", "dev")

        # Create bare origin remote
        remotes = root / "_remotes"
        remotes.mkdir(exist_ok=True)
        origin = remotes / f"{name}.git"
        self._git(remotes, "init", "--bare", str(origin))

        self._git(repo, "remote", "add", "origin", str(origin))
        self._git(repo, "push", "-u", "origin", "main")
        self._git(repo, "push", "-u", "origin", "dev")
        self._git(repo, "push", "origin", f"v{version}")

        return repo, origin

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_enforces_release_order_in_dry_run(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for pkg, ver in zip(PACKAGES, DUMMY_VERSIONS):
                self._init_dummy_repo(root, pkg, ver, ["qtpy"])

            script = M3TRIK_DIR / "push.ps1"
            # Intentionally scrambled input order
            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-DryRun",
                    "-Strict",
                    "-Merge",
                    "-SkipReview",
                    "-Packages",
                    "tentacle,blendertk,mayatk,pythontk,uitk",
                ],
                cwd=root,
                timeout=240,
            )

            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)

            # Verify processing order follows canonical release order
            order = []
            for line in out.splitlines():
                if line.strip().startswith("Processing ") and line.strip().endswith(
                    "..."
                ):
                    order.append(line.strip().split()[1].rstrip("..."))
            self.assertEqual(
                order[:5],
                ["pythontk", "uitk", "mayatk", "blendertk", "tentacle"],
                out,
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pushdev_commits_before_pull_when_behind(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(
                root, "uitk", "0.2.0", ["qtpy", "pythontk==0.1.0"]
            )

            # Advance remote dev by one commit from a separate clone
            other = root / "_other"
            self._git(root, "clone", str(origin), str(other))
            self._git(other, "config", "user.email", "ci@example.com")
            self._git(other, "config", "user.name", "CI")
            self._git(other, "checkout", "dev")
            (other / "bump.txt").write_text("remote bump\n", encoding="utf-8")
            self._git(other, "add", "-A")
            self._git(other, "commit", "-m", "remote bump")
            self._git(other, "push", "origin", "dev")

            # Create local uncommitted change (dirty tree)
            pyproject = repo / "pyproject.toml"
            pyproject.write_text(
                pyproject.read_text(encoding="utf-8") + "# local edit\n",
                encoding="utf-8",
            )

            script = M3TRIK_DIR / "push.ps1"
            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-Packages",
                    "uitk",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Staging uncommitted changes", out)
            self.assertTrue(
                ("Rebasing onto origin/dev" in out) or ("Pushing dev branch" in out),
                out,
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_strict_merge_stops_on_first_failure(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p_repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._init_dummy_repo(root, "uitk", "0.2.0", ["qtpy", "pythontk==0.1.0"])

            # Create a real merge conflict between main and dev (non-auto-resolvable)
            self._git(p_repo, "checkout", "main")
            (p_repo / "docs").mkdir(exist_ok=True)
            (p_repo / "docs" / "README.md").write_text("main\n", encoding="utf-8")
            self._git(p_repo, "add", "-A")
            self._git(p_repo, "commit", "-m", "main change")
            self._git(p_repo, "push", "origin", "main")

            self._git(p_repo, "checkout", "dev")
            (p_repo / "docs").mkdir(exist_ok=True)
            (p_repo / "docs" / "README.md").write_text("dev\n", encoding="utf-8")
            self._git(p_repo, "add", "-A")
            self._git(p_repo, "commit", "-m", "dev change")
            self._git(p_repo, "push", "origin", "dev")

            script = M3TRIK_DIR / "push.ps1"
            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-Packages",
                    "pythontk,uitk",
                    "-Strict",
                    "-Merge",
                    "-SkipReview",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("Processing pythontk", out)
            # Should stop and not continue to uitk
            self.assertNotIn("Processing uitk", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_hand_bumped_version_on_dev_is_honored(self):
        """A __version__ ABOVE the published one is a deliberate minor/major bump.

        With the bump-dev bot retired, nothing but a human edits the version on
        dev — so a version-only delta is an artifact change, and the release
        carries that version instead of stepping the patch from the tag.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])

            self._git(repo, "checkout", "dev")
            (repo / "pythontk" / "__init__.py").write_text(
                '__package__ = "pythontk"\n__version__ = "0.2.0"\n',
                encoding="utf-8",
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "minor bump: new public API")
            self._git(repo, "push", "origin", "dev")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Delta: artifact", out)
            # The operator's own commit already IS the release state (version
            # set, no floors to ratchet), so no extra Release commit is made.
            self.assertIn("dev already carries Release 0.2.0", out)
            main_init = self._git(origin, "show", "main:pythontk/__init__.py").stdout
            self.assertIn('__version__ = "0.2.0"', main_init, out)
            tags = self._git(origin, "tag", "--list").stdout
            self.assertIn("v0.2.0", tags, out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_merges_local_changes_when_origin_dev_is_changelog_only(self):
        """Real local work must release even when origin/dev is ahead by a
        CHANGELOG-only commit.

        A run absorbs uncommitted local work as a LOCAL commit first (the push
        happens later), so the delta classifier must read local dev, not
        origin/dev — or it files the run under "rides along" and silently drops
        the release while still reporting success.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])

            # A CHANGELOG-only commit on origin/dev (rides-along class).
            (repo / "CHANGELOG.md").write_text("# notes\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "docs: changelog")
            self._git(repo, "push", "origin", "dev")

            # Real, not-yet-committed local work.
            (repo / "pythontk" / "feature.py").write_text(
                "VALUE = 1\n", encoding="utf-8"
            )

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Delta: artifact", out)
            self.assertIn("Merged and pushed to main", out)
            tree = self._git(origin, "ls-tree", "-r", "--name-only", "main").stdout
            self.assertIn("pythontk/feature.py", tree, out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_rides_along_delta_skips_merge(self):
        """CHANGELOG ahead of main: nothing to release, nothing to merge.

        It does not ship in the wheel, and a CHANGELOG-only PR would cost a
        full CI cycle to land content the next release carries anyway. No
        version is consumed and main is untouched.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])

            (repo / "CHANGELOG.md").write_text("# notes\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "docs: changelog")
            self._git(repo, "push", "origin", "dev")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Delta: rides-along", out)
            self.assertIn("rides along with the next release", out)
            tree = self._git(origin, "ls-tree", "-r", "--name-only", "main").stdout
            self.assertNotIn("CHANGELOG.md", tree, out)
            self.assertNotIn("v0.1.1", self._git(origin, "tag", "--list").stdout)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_release_is_one_commit_one_version(self):
        """One release = one `Release X.Y.Z` commit = one version, stepped from the tag.

        Three bumpers used to act on every release and PyPI showed it
        (pythontk 0.9.26 -> 0.9.28 -> 0.9.30). Here: local 0.1.0 == tag 0.1.0,
        so the release is 0.1.1, exactly one Release commit carries it, and a
        re-run afterwards consumes nothing.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._git(repo, "checkout", "dev")
            (repo / "pythontk" / "feature.py").write_text("x = 1\n", encoding="utf-8")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Committed 'Release 0.1.1'", out)

            subjects = self._git(
                origin, "log", "--pretty=%s", "main"
            ).stdout.splitlines()
            releases = [s for s in subjects if s.startswith("Release ")]
            self.assertEqual(releases, ["Release 0.1.1"], out)
            # No generated API file rides in it: the surface is read live.
            tree = self._git(origin, "ls-tree", "-r", "--name-only", "main").stdout
            self.assertNotIn("API_", tree, out)
            self.assertFalse(
                [s for s in subjects if "Bump version" in s or "bump version" in s],
                f"a legacy bump commit slipped in:\n{subjects}",
            )
            main_init = self._git(origin, "show", "main:pythontk/__init__.py").stdout
            self.assertIn('__version__ = "0.1.1"', main_init, out)
            self.assertIn("v0.1.1", self._git(origin, "tag", "--list").stdout, out)

            # Re-run: dev == main, nothing to do, no version consumed.
            again = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=180
            )
            out2 = again.stdout + again.stderr
            self.assertEqual(again.returncode, 0, out2)
            self.assertIn("No changes to push and fully merged", out2)
            self.assertNotIn("Release 0.1.2", out2)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_release_version_steps_from_published_not_from_the_file(self):
        """The release version comes from what is PUBLISHED (the tag here).

        local == published -> step the patch; local BELOW published (a stale
        checkout) -> step from published, never re-release the stale number.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            # Published moved on without this checkout: tag v0.1.3 on origin.
            self._git(repo, "tag", "-a", "v0.1.3", "-m", "pythontk v0.1.3")
            self._git(repo, "push", "origin", "v0.1.3")
            self._git(repo, "checkout", "dev")
            (repo / "pythontk" / "feature.py").write_text("x = 1\n", encoding="utf-8")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Committed 'Release 0.1.4'", out)
            self.assertNotIn("Release 0.1.1", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_syncs_internal_pyproject_pins(self):
        """Internal floors ratchet to the PUBLISHED upstream and cascade downstream.

        pythontk is published at 0.7.51 (tag). Releasing uitk pins it there,
        releases uitk as 1.0.52, and the cascade extras (mayatk, blendertk,
        tentacle) pin uitk>=1.0.52 — all from tags, no network.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_dummy_repo(root, "pythontk", "0.7.51", ["qtpy"])
            self._init_dummy_repo(
                root, "uitk", "1.0.51", ["qtpy", "pythontk==0.0.1"]
            )  # wrong pin
            self._init_dummy_repo(
                root, "mayatk", "0.9.54", ["qtpy", "pythontk==0.0.1", "uitk==0.0.1"]
            )
            self._init_dummy_repo(
                root, "blendertk", "0.5.0", ["qtpy", "pythontk==0.0.1", "uitk==0.0.1"]
            )
            self._init_dummy_repo(
                root,
                "tentacle",
                "0.9.60",
                [
                    "qtpy",
                    "pythontk==0.0.1",
                    "uitk==0.0.1",
                    "mayatk==0.0.1",
                    "blendertk==0.0.1",
                ],
            )

            result = self._run(self._release_cmd(root, "uitk"), cwd=root, timeout=300)
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Pinned pythontk>=0.7.51", out)
            self.assertIn("Committed 'Release 1.0.52'", out)

            toml = (root / "uitk" / "pyproject.toml").read_text(encoding="utf-8")
            self.assertIn('"pythontk>=0.7.51"', toml)
            # The cascade synced the parallel blendertk branch to uitk's NEW version.
            btk_toml = (root / "blendertk" / "pyproject.toml").read_text(
                encoding="utf-8"
            )
            self.assertIn('"pythontk>=0.7.51"', btk_toml)
            self.assertIn('"uitk>=1.0.52"', btk_toml)
            # A pin-only delta is an artifact delta: blendertk got its own release.
            self.assertIn("Committed 'Release 0.5.1'", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_release_commit_is_not_marked_skip_ci(self):
        """The Release commit heads the branch the release PR is opened from.

        GitHub skips every workflow for a "[skip ci]" head commit, so tagging it
        would mean tests.yml never runs on any release PR and -UsePR merges code
        no check has ever seen.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_dummy_repo(root, "pythontk", "0.7.51", ["qtpy"])
            _, uitk_origin = self._init_dummy_repo(
                root, "uitk", "1.0.51", ["qtpy", "pythontk==0.0.1"]
            )

            result = self._run(self._release_cmd(root, "uitk"), cwd=root, timeout=180)
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)

            subjects = self._git(uitk_origin, "log", "--pretty=%s", "dev").stdout
            self.assertIn("Release 1.0.52", subjects, out)
            self.assertNotIn(
                "[skip ci]",
                subjects,
                "a [skip ci] head strips the required check off the release PR",
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_refuses_to_release_while_behind_origin_dev(self):
        """Behind origin/dev must fail BEFORE any tree is mutated.

        Every other rev-list in push.ps1 measures origin/dev..dev (ahead);
        nothing measured the reverse, so a repo the bump-version / API-registry
        bots had moved on looked pristine until the push failed -- with the
        trees already rewritten. Measured 2026-08-19: all five cascade repos sat
        2 commits back simultaneously and only a manual check caught it.

        -SkipReview is passed deliberately: that flag waives the review RECEIPT,
        and being behind is a fact about the remote no review can settle, so the
        check has to survive it.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _origin = self._init_dummy_repo(root, "pythontk", "0.7.51", ["qtpy"])

            # Advance origin/dev, then rewind the local branch off it: the exact
            # shape a bot's "Bump version ... [skip ci]" commit leaves behind.
            (repo / "BOTFILE.md").write_text("bot commit", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "Bump version to 0.7.52 [skip ci]")
            self._git(repo, "push", "origin", "dev")
            self._git(repo, "reset", "--hard", "HEAD~1")

            before = (repo / "pyproject.toml").read_text(encoding="utf-8")

            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(M3TRIK_DIR / "push.ps1"),
                    "-Root",
                    str(root),
                    "-Packages",
                    "pythontk",
                    "-Strict",
                    "-Merge",
                    "-SkipReview",
                    "-DryRun",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr

            self.assertEqual(result.returncode, 1, out)
            self.assertIn("behind", out.lower(), out)
            # Failing free is the whole point of a pre-pass: nothing rewritten.
            self.assertEqual(
                before,
                (repo / "pyproject.toml").read_text(encoding="utf-8"),
                "pyproject was mutated even though the preflight failed: " + out,
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pin_sync_never_lowers_a_declared_floor(self):
        """A floor ABOVE the version being pinned must survive the sync.

        The version map is what is PUBLISHED (here: the v* tags), so a run
        that does NOT include the upstream would
        otherwise rewrite a deliberately raised floor back to the old release --
        reintroducing exactly the break the raise existed to prevent. Measured
        2026-08-19 on mayatk's ``pythontk>=0.9.25``, which is needed because
        ``task_manager`` reads a 0.9.25 attribute in a CLASS BODY (an
        AttributeError at import, not at first use).
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_dummy_repo(root, "pythontk", "0.7.51", ["qtpy"])
            # uitk declares a floor ABOVE pythontk's published version, the way a
            # package does when its code needs an unreleased upstream.
            self._init_dummy_repo(root, "uitk", "1.0.51", ["qtpy", "pythontk>=0.7.96"])

            script = M3TRIK_DIR / "push.ps1"
            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-Packages",
                    "uitk",
                    "-Strict",
                    "-Merge",
                    "-SkipReview",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)

            toml = (root / "uitk" / "pyproject.toml").read_text(encoding="utf-8")
            self.assertIn(
                '"pythontk>=0.7.96"',
                toml,
                f"the sync lowered a declared floor\n{out}",
            )
            self.assertNotIn('"pythontk>=0.7.51"', toml, out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_fails_when_conflict_markers_in_pyproject(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(
                root, "uitk", "1.0.52", ["qtpy", "pythontk==0.7.51"]
            )

            # Introduce conflict markers in pyproject.toml
            pyproject = repo / "pyproject.toml"
            pyproject.write_text(
                pyproject.read_text(encoding="utf-8")
                + "<<<<<<< HEAD\nfoo\n=======\nbar\n>>>>>>> dev\n",
                encoding="utf-8",
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "bad conflict markers")

            script = M3TRIK_DIR / "push.ps1"
            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-Packages",
                    "uitk",
                    "-Strict",
                    "-Merge",
                    "-SkipReview",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("Conflict markers found in pyproject.toml", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_release_stops_at_the_layout_guardrails_before_committing(self):
        """The release loop runs ``Test-LayoutGuardrails`` per package after its
        safety preflight: a library that imports tentacle is refused before
        Prepare commits anything."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(
                root, "uitk", "1.0.52", ["qtpy", "pythontk==0.7.51"]
            )
            (repo / "uitk" / "bridge.py").write_text(
                "def f():\n    import tentacle\n", encoding="utf-8"
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "a library reaches up")
            head = self._git(repo, "rev-parse", "HEAD").stdout.strip()

            result = self._run(
                [
                    POWERSHELL, "-ExecutionPolicy", "Bypass", "-File",
                    str(M3TRIK_DIR / "push.ps1"), "-Root", str(root),
                    "-Packages", "uitk", "-Strict", "-Merge", "-SkipReview",
                    "-SkipBuild", "-SkipWorkflowWait", "-SkipPypiCheck",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("bridge.py -> tentacle", out)
            self.assertIn("Layout guardrails failed", out)
            self.assertEqual(
                self._git(repo, "rev-parse", "HEAD").stdout.strip(), head, out
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_fails_when_remote_main_has_conflict_markers(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(
                root, "uitk", "1.0.52", ["qtpy", "pythontk==0.7.51"]
            )

            # Commit conflict markers on main and push to origin/main
            self._git(repo, "checkout", "main")
            pyproject = repo / "pyproject.toml"
            pyproject.write_text(
                pyproject.read_text(encoding="utf-8")
                + "<<<<<<< HEAD\nfoo\n=======\nbar\n>>>>>>> dev\n",
                encoding="utf-8",
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "main has conflict markers")
            self._git(repo, "push", "origin", "main")

            # Ensure local dev file is clean (so only remote check catches it)
            self._git(repo, "checkout", "dev")

            script = M3TRIK_DIR / "push.ps1"
            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-Packages",
                    "uitk",
                    "-Strict",
                    "-Merge",
                    "-SkipReview",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("Conflict markers found in origin/main:pyproject.toml", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_fails_when_remote_dev_has_conflict_markers(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(
                root, "uitk", "1.0.52", ["qtpy", "pythontk==0.7.51"]
            )

            # Commit conflict markers on dev and push to origin/dev
            pyproject = repo / "pyproject.toml"
            pyproject.write_text(
                pyproject.read_text(encoding="utf-8")
                + "<<<<<<< HEAD\nfoo\n=======\nbar\n>>>>>>> dev\n",
                encoding="utf-8",
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "dev has conflict markers")
            self._git(repo, "push", "origin", "dev")

            # Ensure local checkout is clean main (so only remote check catches it)
            self._git(repo, "checkout", "main")

            script = M3TRIK_DIR / "push.ps1"
            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-Packages",
                    "uitk",
                    "-Strict",
                    "-Merge",
                    "-SkipReview",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("Conflict markers found in origin/dev:pyproject.toml", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    @unittest.skipUnless(
        _have_gh_auth.__func__(), "gh must be authenticated to reach the origin check"
    )
    def test_pr_mode_fails_for_non_github_origin(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])

            # Make dev ahead of main so merge is attempted.
            self._git(repo, "checkout", "dev")
            (repo / "note.txt").write_text("dev ahead\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "dev ahead")
            self._git(repo, "push", "origin", "dev")

            script = M3TRIK_DIR / "push.ps1"
            result = self._run(
                [
                    POWERSHELL,
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-Root",
                    str(root),
                    "-Packages",
                    "pythontk",
                    "-Strict",
                    "-Merge",
                    "-SkipReview",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                    "-UsePR",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("Origin remote is not a GitHub URL; cannot use PR mode", out)

    def test_tree_hash_is_stable_across_host_console_encodings(self):
        """Get-TreeHash must not depend on the host's console encoding.

        PowerShell DECODES a native command's stdout with
        ``[Console]::OutputEncoding``, so before the 2026-08-20 pin the same tree
        hashed differently per host: a receipt recorded from an interactive
        console failed the gate under ``Start-Process -WindowStyle Hidden``.
        Measured on the real pythontk tree at the time: the pre-fix code produced
        three DIFFERENT hashes under UTF-8 / Windows-1252 / CP437.

        The non-ASCII has to reach ``git diff HEAD`` to exercise the decode, so
        the file is committed as ASCII and then rewritten with em-dashes. stdout
        is captured (redirected) here, which is the other half of the reported
        repro.
        """
        if not self._have_git():
            self.skipTest("git not available")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])

            notes = repo / "CHANGELOG.md"
            notes.write_text("# Changelog\n\n- plain ascii line\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "changelog")
            # Uncommitted non-ASCII: em-dashes and an arrow, exactly what the real
            # CHANGELOG.md carries and what decoded differently per host.
            notes.write_text(
                "# Changelog — notes\n\n- a — b → c\n- café\n",
                encoding="utf-8",
            )

            script = M3TRIK_DIR / "push.ps1"
            hashes = {}
            enc = "[Console]::OutputEncoding="
            for label, setup in (
                ("utf8", enc + "[Text.UTF8Encoding]::new($false)"),
                ("ansi", enc + "[Text.Encoding]::GetEncoding(1252)"),
                ("cp437", enc + "[Text.Encoding]::GetEncoding(437)"),
            ):
                result = self._run(
                    [
                        POWERSHELL,
                        "-ExecutionPolicy",
                        "Bypass",
                        "-NoProfile",
                        "-Command",
                        f"{setup}; & '{script}' -ShowReceipts "
                        f"-Packages pythontk -Root '{root}'",
                    ],
                    cwd=root,
                    timeout=120,
                )
                out = result.stdout + result.stderr
                found = re.search(r"pythontk@([0-9a-f]{12})", out)
                self.assertIsNotNone(found, f"no tree hash under {label}: {out}")
                hashes[label] = found.group(1)

            self.assertEqual(
                len(set(hashes.values())),
                1,
                f"tree hash varies with console encoding: {hashes}",
            )

    def test_review_gate_blocks_unreviewed_delta_then_receipt_releases_it(self):
        """The Strict+Merge review gate refuses a real code delta with no
        receipt, and a recorded receipt for that exact tree lets it through.

        Every other Strict+Merge test here passes ``-SkipReview`` because the
        gate is a pre-pass that would short-circuit the rail it is exercising —
        so without this test the gate itself ships uncovered. Both halves matter:
        blocking proves the rail exists, and releasing after ``-RecordReceipt``
        proves the tree hash the gate computes matches the one the recorder
        writes (a drift there would deadlock every release).
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])

            # A real (non-housekeeping) delta on dev — what the gate guards.
            self._git(repo, "checkout", "dev")
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature")
            self._git(repo, "push", "origin", "dev")

            script = M3TRIK_DIR / "push.ps1"
            base = [
                POWERSHELL,
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-Root",
                str(root),
                "-Packages",
                "pythontk",
            ]
            release = base + [
                "-Strict",
                "-Merge",
                "-SkipBuild",
                "-SkipWorkflowWait",
                "-SkipPypiCheck",
            ]

            blocked = self._run(release, cwd=root, timeout=120)
            out = blocked.stdout + blocked.stderr
            self.assertNotEqual(blocked.returncode, 0, out)
            self.assertIn("No review receipt for the current tree", out)
            # The failure must carry the protocol, not just a refusal.
            self.assertIn("-RecordReceipt review", out)

            recorded = self._run(
                base + ["-RecordReceipt", "review,tests"], cwd=root, timeout=120
            )
            self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)

            passed = self._run(release, cwd=root, timeout=180)
            out2 = passed.stdout + passed.stderr
            self.assertIn("Review receipt valid", out2)
            self.assertNotIn("No review receipt for the current tree", out2)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def _stub_parity_scripts(self, root, sweep_rc=0):
        """Stub the two parity generators where Prepare looks for them.

        Each records that it ran (so a package WITHOUT docs/PARITY_AUDIT.md can
        be shown not to invoke them) and writes its artifact into the tentacle
        fixture, as the real tentacle-specific generators do.
        """
        scripts = root / "m3trik" / "scripts"
        scripts.mkdir(parents=True, exist_ok=True)
        (scripts / "compare_panel_surface.py").write_text(
            "import sys, pathlib\n"
            "root = pathlib.Path(__file__).resolve().parents[2]\n"
            "(root / '_sweep_ran').write_text(' '.join(sys.argv[1:]))\n"
            "docs = root / 'tentacle' / 'docs'\n"
            "docs.mkdir(parents=True, exist_ok=True)\n"
            "(docs / 'PARITY_SURFACE.md').write_text('swept\\n')\n"
            f"sys.exit({sweep_rc})\n",
            encoding="utf-8",
        )
        (scripts / "generate_parity_audit.py").write_text(
            "import pathlib\n"
            "root = pathlib.Path(__file__).resolve().parents[2]\n"
            "(root / '_audit_ran').write_text('yes')\n"
            "docs = root / 'tentacle' / 'docs'\n"
            "docs.mkdir(parents=True, exist_ok=True)\n"
            "(docs / 'PARITY_AUDIT.md').write_text('audited\\n')\n",
            encoding="utf-8",
        )
        return scripts

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_parity_artifacts_ride_in_the_release_commit(self):
        """A release regenerates the parity pair inside its Release commit.

        tentacle's `parity` job is not a REQUIRED check, so a stale artifact
        merges -- and then skips the publish, because publish.yml gates on the
        whole reusable tests.yml (`needs: test`). Measured 2026-08-23 on
        tentacletk 0.13.76: merged-but-unpublished, cascade aborted behind it.
        Regenerating inside the Release commit makes the check green by
        construction, which is the only way the two gates can agree.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "tentacle", "0.1.0", [])
            self._stub_parity_scripts(root)
            self._git(repo, "checkout", "dev")
            docs = repo / "docs"
            docs.mkdir(exist_ok=True)
            (docs / "PARITY_AUDIT.md").write_text("stale\n", encoding="utf-8")
            (docs / "PARITY_SURFACE.md").write_text("stale\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "parity artifacts")
            (repo / "tentacle" / "feature.py").write_text("x = 1\n", encoding="utf-8")

            result = self._run(
                self._release_cmd(root, "tentacle"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Committed 'Release 0.1.1'", out)
            # Both generators ran, and BOTH refreshed artifacts are on main --
            # not left dirty for the next run to sweep up.
            self.assertTrue((root / "_sweep_ran").is_file(), out)
            self.assertIn("--all --write", (root / "_sweep_ran").read_text())
            self.assertTrue((root / "_audit_ran").is_file(), out)
            self.assertEqual(
                self._git(origin, "show", "main:docs/PARITY_AUDIT.md").stdout.strip(),
                "audited",
                out,
            )
            self.assertEqual(
                self._git(origin, "show", "main:docs/PARITY_SURFACE.md").stdout.strip(),
                "swept",
                out,
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_failing_parity_sweep_fails_before_anything_is_pushed(self):
        """The sweep is a hard gate, and it fails while a failure is still free.

        compare_panel_surface.py exits 1 on a gap (a toolkit call one host cannot
        resolve). Catching that in Prepare costs seconds; the same failure
        reaching CI costs a merged PR whose publish never runs.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "tentacle", "0.1.0", [])
            self._stub_parity_scripts(root, sweep_rc=1)
            self._git(repo, "checkout", "dev")
            docs = repo / "docs"
            docs.mkdir(exist_ok=True)
            (docs / "PARITY_AUDIT.md").write_text("stale\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "parity audit")
            (repo / "tentacle" / "feature.py").write_text("x = 1\n", encoding="utf-8")

            result = self._run(
                self._release_cmd(root, "tentacle"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("Parity sweep FAILS", out)
            # ...and says how to close a gap: the library, or hiding the call.
            self.assertIn("slots.tools.HOSTS", out)
            # --write writes the report BEFORE returning its code, so the rows
            # are on disk while stdout is only "Wrote ...". The message has to
            # send the operator to the file, or it names a problem with no way
            # to see it.
            self.assertIn("PARITY_SURFACE.md", out)
            # Nothing reached the remote: no Release commit, no tag.
            subjects = self._git(origin, "log", "--pretty=%s", "main").stdout
            self.assertNotIn("Release 0.1.1", subjects)
            self.assertNotIn("v0.1.1", self._git(origin, "tag", "--list").stdout)
            # ...and the audit generator never ran behind the failed sweep.
            self.assertFalse((root / "_audit_ran").exists(), out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_dirty_engine_tree_refuses_the_parity_regen(self):
        """The parity pair derives from library SOURCE (mayatk + blendertk, and
        the pythontk / uitk bases their classes inherit from).

        Regenerating over another session's uncommitted engine work would bake
        it into what this release publishes -- the same trap that makes any
        regeneration during a concurrent edit unsafe. Refuse, and name the
        tree, rather than produce a plausible-looking artifact.
        """
        self._assert_a_dirty_tree_refuses_the_parity_regen("mayatk")

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_dirty_base_library_tree_refuses_the_parity_regen_too(self):
        """The gate follows the hosts' classes into pythontk and uitk, so their
        uncommitted work would reach the parity pair the same way."""
        for library in ("pythontk", "uitk"):
            with self.subTest(library=library):
                self._assert_a_dirty_tree_refuses_the_parity_regen(library)

    def _assert_a_dirty_tree_refuses_the_parity_regen(self, library):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "tentacle", "0.1.0", [])
            self._stub_parity_scripts(root)
            engine = root / library
            engine.mkdir(parents=True, exist_ok=True)
            self._git(engine, "init")
            self._git(engine, "config", "user.email", "ci@example.com")
            self._git(engine, "config", "user.name", "CI")
            (engine / "keep.py").write_text("x = 1\n", encoding="utf-8")
            self._git(engine, "add", "-A")
            self._git(engine, "commit", "-m", "init")
            (engine / "wip.py").write_text("half a feature\n", encoding="utf-8")

            self._git(repo, "checkout", "dev")
            docs = repo / "docs"
            docs.mkdir(exist_ok=True)
            (docs / "PARITY_AUDIT.md").write_text("stale\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "parity audit")
            (repo / "tentacle" / "feature.py").write_text("x = 1\n", encoding="utf-8")

            result = self._run(
                self._release_cmd(root, "tentacle"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            # Name the offending tree and say what is wrong with it -- asserting
            # the meaning, not one adjective the message happens to use.
            self.assertIn(library, out)
            self.assertIn("uncommitted", out)
            self.assertFalse((root / "_sweep_ran").exists(), out)
            self.assertNotIn("v0.1.1", self._git(origin, "tag", "--list").stdout)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_package_without_the_parity_artifact_never_runs_the_generators(self):
        """Keyed off the artifact, not a hardcoded package name.

        Only tentacle carries docs/PARITY_AUDIT.md; every other package must
        release without paying for -- or being blocked by -- a sweep that says
        nothing about it.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", [])
            self._stub_parity_scripts(root, sweep_rc=1)  # would fail if invoked
            self._git(repo, "checkout", "dev")
            (repo / "pythontk" / "feature.py").write_text("x = 1\n", encoding="utf-8")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Committed 'Release 0.1.1'", out)
            self.assertFalse((root / "_sweep_ran").exists(), out)
            self.assertFalse((root / "_audit_ran").exists(), out)

    def test_m3trik_first_guard_blocks_release_on_scripts_drift(self):
        """A Strict+Merge release must refuse to run while m3trik/scripts
        differs from origin/main. Each package's release PR runs its checks
        with m3trik@main's scripts (``check_api_surface.py <pkg> --check``),
        so a release judged by newer local tooling is gated by the old one
        until m3trik lands first (2026-08-01: registries reverted, mayatk
        -495 / blendertk -234 lines, a full re-release cycle)."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])

            # A real delta so a PASSING guard proceeds to the review gate.
            self._git(repo, "checkout", "dev")
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature")
            self._git(repo, "push", "origin", "dev")

            # An m3trik repo whose scripts/ is pushed to origin/main...
            m3trik = root / "m3trik"
            (m3trik / "scripts").mkdir(parents=True)
            gen = m3trik / "scripts" / "check_api_surface.py"
            gen.write_text("VERSION = 1\n", encoding="utf-8")
            demo = m3trik / "scripts" / "demos" / "tool.py"
            demo.parent.mkdir()
            demo.write_text("STEPS = 1\n", encoding="utf-8")
            self._git(m3trik, "init")
            self._git(m3trik, "config", "user.email", "ci@example.com")
            self._git(m3trik, "config", "user.name", "CI")
            self._git(m3trik, "add", "-A")
            self._git(m3trik, "commit", "-m", "init")
            self._git(m3trik, "branch", "-M", "main")
            remotes = root / "_remotes"
            remotes.mkdir(exist_ok=True)
            origin = remotes / "m3trik.git"
            self._git(remotes, "init", "--bare", str(origin))
            self._git(m3trik, "remote", "add", "origin", str(origin))
            self._git(m3trik, "push", "-u", "origin", "main")

            # ...then drifts locally (a script edit main does not have).
            gen.write_text("VERSION = 2\n", encoding="utf-8")

            release = [
                POWERSHELL,
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(M3TRIK_DIR / "push.ps1"),
                "-Root",
                str(root),
                "-Packages",
                "pythontk",
                "-Strict",
                "-Merge",
                "-SkipBuild",
                "-SkipWorkflowWait",
                "-SkipPypiCheck",
            ]

            blocked = self._run(release, cwd=root, timeout=120)
            out = blocked.stdout + blocked.stderr
            self.assertNotEqual(blocked.returncode, 0, out)
            self.assertIn("m3trik/scripts differs from origin/main", out)
            # The guard must fire BEFORE the review gate.
            self.assertNotIn("No review receipt", out)

            # Pushing m3trik clears the guard; the run proceeds to the
            # review gate (the next pre-pass in line).
            self._git(m3trik, "add", "-A")
            self._git(m3trik, "commit", "-m", "generator change")
            self._git(m3trik, "push", "origin", "main")

            cleared = self._run(release, cwd=root, timeout=120)
            out2 = cleared.stdout + cleared.stderr
            self.assertIn(
                "m3trik-first guard: m3trik/scripts matches origin/main", out2
            )
            self.assertNotIn("m3trik/scripts differs from origin/main", out2)
            self.assertIn("No review receipt", out2)

            # A demo scenario edited or added (scripts/demos/: record_demos.py's alone, no
            # release gate reads one) is not drift: a session recording clips held a tentacle
            # release (2026-11-30).
            demo.write_text("STEPS = 2\n", encoding="utf-8")
            (demo.parent / "new_tool.py").write_text("STEPS = 1\n", encoding="utf-8")
            recording = self._run(release, cwd=root, timeout=120)
            out3 = recording.stdout + recording.stderr
            self.assertIn(
                "m3trik-first guard: m3trik/scripts matches origin/main", out3
            )
            self.assertNotIn("m3trik/scripts differs from origin/main", out3)

    # ------------------------------------------------------------------
    # Release-gate / PR-gate helpers
    # ------------------------------------------------------------------

    def _push_cmd(self, root: Path, *extra):
        """The `powershell -File push.ps1 -Root <root>` prefix every run shares."""
        return [
            POWERSHELL,
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(M3TRIK_DIR / "push.ps1"),
            "-Root",
            str(root),
            *extra,
        ]

    def _release_cmd(self, root: Path, package: str, *extra):
        """A Strict+Merge direct-merge release with every network gate off.

        Versions resolve from the fixture's v* tags (-SkipPypiCheck), so the
        run is deterministic and offline.
        """
        return self._push_cmd(
            root,
            "-Packages",
            package,
            "-Strict",
            "-Merge",
            "-SkipReview",
            "-SkipBuild",
            "-SkipWorkflowWait",
            "-SkipPypiCheck",
            *extra,
        )

    def _retarget_origin_to_github(self, repo: Path, origin: Path, slug: str):
        """Report a github.com origin URL while transports stay local.

        push.ps1 derives the `gh` repo slug from `remote.origin.url`, so PR mode
        is unreachable from a file-path origin. `url.<local>.insteadOf` rewrites
        the URL at transport time only: the script reads a real slug, while
        fetch/push still hit the temp bare repo and the test stays offline.
        """
        url = f"https://github.com/{slug}.git"
        self._git(repo, "config", f"url.{origin.as_posix()}.insteadOf", url)
        self._git(repo, "remote", "set-url", "origin", url)

    # A `gh` stand-in. Dispatches on the subcommand and, for `pr view`, on which
    # --json fields are asked for: mergedAt (the merge-wait probe),
    # autoMergeRequest (the arm-once probe) or the gate fields. Responses come
    # from sibling files so each test can pick a scenario without rewriting the
    # shim; a NUMBERED file (`pr_gates.2.json`) answers the Nth call of that
    # probe, so a test can script "pending for two polls, then red". Every call
    # is appended to gh_calls.log. `release create` copies the --notes-file, and
    # `release upload` its file (into _bin/uploads), at call time, because
    # push.ps1 deletes both temp files in `finally`. `release view` of an existing
    # Release prints release_assets.json when present: the asset list gh reports.
    # `run list` asks runlist.py when a test installed one (_install_stub_workflow:
    # a publish.yml whose answer depends on origin's head), else prints runs.json.
    # .cmd + CRLF: cmd.exe rejects LF-only batch files, and PATHEXT resolution
    # makes `gh` find it from PowerShell.
    _GH_SHIM_LINES = [
        "@echo off",
        "setlocal",
        # Captured ONCE, in the main body: inside a `call :label` subroutine %0 is the
        # LABEL, so %HERE% there resolves against the CWD -- and push.ps1 changes CWD
        # between gh calls (Push-Location into each repo).
        'set "HERE=%~dp0"',
        'set "ARGS=%*"',
        '>>"%HERE%gh_calls.log" echo %ARGS%',
        'if "%1"=="auth" exit /b 0',
        'if "%1"=="release" goto :release',
        'if "%1"=="run" goto :runlist',
        'if "%1"=="workflow" exit /b 0',
        'if "%2"=="list" goto :prlist',
        'if "%2"=="create" goto :prcreate',
        'if "%2"=="merge" exit /b 0',
        # Both get a branch only so a test can make them FAIL: the two failures
        # need OPPOSITE handling (a failed close leaves the PR untouched, a failed
        # reopen leaves it shut), which is the distinction worth pinning.
        'if "%2"=="close" goto :prclose',
        'if "%2"=="reopen" goto :prreopen',
        'if "%2"=="view" goto :prview',
        "exit /b 0",
        "",
        ":prlist",
        'type "%HERE%pr_list.json"',
        "exit /b 0",
        "",
        ":prclose",
        'if exist "%HERE%pr_close_fails" exit /b 1',
        "exit /b 0",
        "",
        ":prreopen",
        'if exist "%HERE%pr_reopen_fails" exit /b 1',
        "exit /b 0",
        "",
        ":prcreate",
        'if exist "%HERE%pr_create_fails" exit /b 1',
        # The real gh narrates on stderr ("Creating pull request for dev into
        # main...") beside the URL on stdout; a marker file makes the shim do so.
        'if exist "%HERE%pr_create_stderr" echo Creating pull request for dev into main 1>&2',
        'type "%HERE%pr_create.txt"',
        "exit /b 0",
        "",
        ":prview",
        'echo %ARGS% | findstr /C:"mergedAt" >nul',
        "if not errorlevel 1 goto :prmerged",
        'echo %ARGS% | findstr /C:"autoMergeRequest" >nul',
        "if not errorlevel 1 goto :prarmed",
        "goto :prgates",
        "",
        ":prmerged",
        "call :nth merged_calls",
        'if exist "%HERE%pr_merged.%N%.json" (type "%HERE%pr_merged.%N%.json") else (type "%HERE%pr_merged.json")',
        "exit /b 0",
        "",
        ":prgates",
        "call :nth gates_calls",
        'if exist "%HERE%pr_gates.%N%.json" (type "%HERE%pr_gates.%N%.json") else (type "%HERE%pr_gates.json")',
        "exit /b 0",
        "",
        ":prarmed",
        'if exist "%HERE%pr_armed.json" (type "%HERE%pr_armed.json") else (echo {"autoMergeRequest":null})',
        "exit /b 0",
        "",
        ":release",
        'if "%2"=="view" (',
        '  if exist "%HERE%release_exists" goto :releaseview',
        # A plain `exit /b 1`: `if not exist ... exit /b 1` inside this block
        # reached PowerShell as exit code 0 (measured), i.e. "Release exists".
        "  exit /b 1",
        ")",
        'if "%2"=="create" (',
        "  call :copynotes %*",
        '  >"%HERE%release_exists" echo 1',
        "  exit /b 0",
        ")",
        # `release upload <tag> <file> --repo <slug>`: %~4 is the file.
        'if "%2"=="upload" (',
        '  if not exist "%HERE%uploads" mkdir "%HERE%uploads"',
        '  copy /y "%~4" "%HERE%uploads\\%~nx4" >nul',
        "  exit /b 0",
        ")",
        "exit /b 0",
        "",
        ":releaseview",
        'if exist "%HERE%release_assets.json" type "%HERE%release_assets.json"',
        "exit /b 0",
        "",
        ":runlist",
        'if not exist "%HERE%runlist.py" goto :runstatic',
        'set /p PY=<"%HERE%python_exe.txt"',
        '"%PY%" "%HERE%runlist.py"',
        "exit /b 0",
        "",
        ":runstatic",
        'if exist "%HERE%runs.json" (type "%HERE%runs.json") else (echo [])',
        "exit /b 0",
        "",
        ":copynotes",
        'if "%~1"=="" exit /b 0',
        'if "%~1"=="--notes-file" (',
        '  copy /y "%~2" "%HERE%release_notes.txt" >nul',
        "  exit /b 0",
        ")",
        "shift",
        "goto :copynotes",
        "",
        ":nth",
        "set N=0",
        'if exist "%HERE%%1" set /p N=<"%HERE%%1"',
        "set /a N+=1",
        '>"%HERE%%1" echo %N%',
        "exit /b 0",
        "",
    ]

    def _install_fake_gh(self, root: Path, gates: str, slug: str = "m3trik/pythontk"):
        """Put a scripted `gh` first on PATH and return the env to run with."""
        bin_dir = root / "_bin"
        bin_dir.mkdir(exist_ok=True)
        (bin_dir / "gh.cmd").write_bytes(
            ("\r\n".join(self._GH_SHIM_LINES)).encode("ascii")
        )
        (bin_dir / "pr_list.json").write_text("[]", encoding="ascii")
        (bin_dir / "pr_create.txt").write_text(
            f"https://github.com/{slug}/pull/7", encoding="ascii"
        )
        (bin_dir / "pr_gates.json").write_text(gates, encoding="ascii")
        (bin_dir / "pr_merged.json").write_text(
            '{"state":"MERGED","mergedAt":"2026-08-17T00:00:00Z"}', encoding="ascii"
        )
        env = os.environ.copy()
        env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
        return env

    def _gh_calls(self, root: Path) -> str:
        log = root / "_bin" / "gh_calls.log"
        return log.read_text(encoding="ascii", errors="replace") if log.exists() else ""

    def _run_push_functions(self, root: Path, body: str, env=None, timeout=120):
        """Run PowerShell *body* with every push.ps1 function defined.

        push.ps1 is a script -- a param block, then a main body that releases --
        so it cannot be dot-sourced the way common.ps1 is. Its function
        definitions are lifted from the parser's AST instead, which defines them
        without executing a line of the main body, and *body* calls one
        directly: the only way to hand a single function a crafted input (a
        synthetic diff, a Release in a given state). Script-scope settings the
        functions read (``$RELEASE_ASSETS``, the ``-Skip*`` switches) stay unset
        unless *body* sets them.
        """
        script = root / "_push_functions.ps1"
        script.write_text(
            f". '{M3TRIK_DIR / 'common.ps1'}'\n"
            "$pushAst = [System.Management.Automation.Language.Parser]::ParseFile("
            f"'{M3TRIK_DIR / 'push.ps1'}', [ref]$null, [ref]$null)\n"
            "$isFunction = { param($node) $node -is "
            "[System.Management.Automation.Language.FunctionDefinitionAst] }\n"
            "foreach ($fn in $pushAst.FindAll($isFunction, $false)) {\n"
            "    . ([scriptblock]::Create($fn.Extent.Text))\n"
            "}\n" + body,
            # Windows PowerShell reads a BOM-less script as the ANSI code page.
            encoding="utf-8-sig",
        )
        return self._run(
            [
                POWERSHELL,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
            ],
            cwd=root,
            timeout=timeout,
            env=env,
        )

    @unittest.skipUnless(POWERSHELL, "PowerShell is required")
    def test_a_files_version_is_written_with_the_packages(self):
        """A release is one version, stated once more by a file $VERSION_FILES
        names: unitytk's Unity package, left a version behind the wheel by its
        first cascade release. Added: 2026-12-10"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "unitytk"
            (repo / "unitytk").mkdir(parents=True)
            (repo / "unitytk" / "__init__.py").write_text('__version__ = "0.16.1"\n', encoding="utf-8")
            manifest = repo / "package.json"
            stated = '{\r\n  "version": "%s",\r\n  "displayName": "caf\u00e9",\r\n  "other": {"version": "1.0.0"}\r\n}\r\n'
            manifest.write_bytes((stated % "0.16.0").encode("utf-8"))
            result = self._run_push_functions(
                root,
                "$VERSION_FILES = @{ 'unitytk' = @('package.json') }\n"
                f"Write-Output \"CHANGED=$(Set-PackageVersion '{repo}' '0.16.1')|\"\n"
                f"Write-Output \"AGAIN=$(Set-PackageVersion '{repo}' '0.16.1')|\"\n",
            )
            out = result.stdout + result.stderr
            self.assertIn("CHANGED=True|", result.stdout, out)
            self.assertIn("AGAIN=False|", result.stdout, out)
            self.assertEqual(manifest.read_bytes().decode("utf-8"), stated % "0.16.1", out)

    def _commit_date(self, repo: Path, ref: str) -> str:
        """*ref*'s commit date (YYYY-MM-DD): where push.ps1 cuts release notes."""
        return self._git(repo, "log", "-1", "--format=%cs", ref).stdout.strip()

    def _pr_release_repo(self, root: Path):
        """A pythontk repo with a real dev delta and a github.com origin."""
        repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
        self._retarget_origin_to_github(repo, origin, "m3trik/pythontk")
        self._git(repo, "checkout", "dev")
        (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "feature")
        self._git(repo, "push", "origin", "dev")
        return repo, origin

    def _pr_release_cmd(self, root: Path, *extra):
        return self._push_cmd(
            root,
            "-Packages",
            "pythontk",
            "-Strict",
            "-Merge",
            "-SkipReview",
            "-SkipBuild",
            "-SkipWorkflowWait",
            "-SkipPypiCheck",
            "-UsePR",
            "-PRGateTimeoutSeconds",
            "0",
            *extra,
        )

    def _run_push_stubbed(self, root: Path, *args, env=None, timeout=300):
        """Run push.ps1 against a scripted PyPI index, with the clock stubbed.

        Finalize's publish wait is reachable only WITHOUT -SkipPypiCheck, which
        would otherwise read the real index. PowerShell resolves a function
        before a cmdlet, so a global ``Invoke-RestMethod`` answers push.ps1's
        simple-index reads from ``_pypi/<name>.txt`` (one version per line; a
        missing file is an unreachable index), and a global ``Start-Sleep``
        makes every poll loop instant. Before answering, the index runs
        ``_pypi/hook.ps1`` when present: a test's way to act at the moment
        push.ps1 asks the index something (the hook decides whether to act, and
        deletes itself when it does). Exit status is the script's ``$?``:
        ``$LASTEXITCODE`` would be whatever git last returned.
        """
        fake = root / "_pypi"
        fake.mkdir(exist_ok=True)
        harness = root / "_push_stubbed.ps1"
        harness.write_text(
            "function global:Start-Sleep { param([int]$Seconds, [int]$Milliseconds) }\n"
            "function global:Invoke-RestMethod {\n"
            "    param([string]$Uri, $Method, $Headers)\n"
            f"    $hook = '{fake / 'hook.ps1'}'\n"
            "    if (Test-Path -LiteralPath $hook) { & $hook }\n"
            "    if ($Uri -notmatch '/simple/(?<name>[^/]+)/') { throw \"unexpected $Uri\" }\n"
            f"    $file = Join-Path '{fake}' ($Matches['name'] + '.txt')\n"
            '    if (-not (Test-Path -LiteralPath $file)) { throw "unreachable $Uri" }\n'
            "    $listed = @(Get-Content -LiteralPath $file | Where-Object { $_ })\n"
            "    return [pscustomobject]@{ versions = $listed }\n"
            "}\n"
            f"& '{M3TRIK_DIR / 'push.ps1'}' @args\n"
            "if ($?) { exit 0 } else { exit 1 }\n",
            # Windows PowerShell reads a BOM-less script as the ANSI code page.
            encoding="utf-8-sig",
        )
        return self._run(
            [
                POWERSHELL,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(harness),
                "-Root",
                str(root),
                *args,
            ],
            cwd=root,
            timeout=timeout,
            env=env,
        )

    #: `gh run list` for a stub publish.yml whose push trigger is paths-filtered,
    #: as every cascade package's is. Each run of the head in failing_head.txt
    #: fails, one listed per `gh workflow run` made since that head appeared
    #: (mode "fail"); "uploads" fails the same way after its re-dispatched run
    #: uploaded; "lost" never lists the re-dispatched run; "hang" never
    #: finishes. Any other head gets NO run until a `gh workflow run` is logged
    #: after it appears, and that dispatched run succeeds. A run that uploads
    #: adds the head's own __version__ to the stub index.
    _RUNLIST_PY = r"""
import json, pathlib, re, subprocess
here = pathlib.Path(__file__).resolve().parent
remote = (here / "run_remote.txt").read_text(encoding="utf-8").strip()
package = (here / "publishes.txt").read_text().strip()
mode = (here / "run_mode.txt").read_text().strip()


def git(*args):
    return subprocess.run(
        ["git", "-C", remote, *args], capture_output=True, text=True
    ).stdout


sha = git("rev-parse", "main").strip()
log = here / "gh_calls.log"
dispatches = log.read_text(errors="replace").count("workflow run") if log.exists() else 0
seen = here / ("seen_" + sha + ".txt")
if not seen.exists():
    seen.write_text(str(dispatches))
since = dispatches - int(seen.read_text())


def publish():
    init = git("show", sha + ":" + package + "/__init__.py")
    version = re.search(r'__version__ = "([^"]+)"', init).group(1)
    index = here.parent / "_pypi" / (package + ".txt")
    if version not in index.read_text().split():
        index.write_text(index.read_text() + version + "\n")


def runs(*states):
    print(json.dumps([
        {"status": s, "conclusion": c, "headSha": sha, "displayTitle": "Publish",
         "createdAt": "2026-10-12T00:%02d:00Z" % i}
        for i, (s, c) in enumerate(states)
    ]))


if sha == (here / "failing_head.txt").read_text().strip():
    if mode == "hang":
        runs(("in_progress", None))
    elif mode == "lost":
        runs(("completed", "failure"))
    else:
        if mode == "uploads" and since:
            publish()
        runs(*[("completed", "failure")] * (1 + since))
elif since:
    publish()
    runs(("completed", "success"))
else:
    print("[]")
"""

    def _install_stub_workflow(self, root, origin, failing_head, mode="fail"):
        """Make the fake gh's `run list` a stateful publish.yml (_RUNLIST_PY).

        Parameters:
            root (Path): The test root holding ``_bin`` and ``_pypi``.
            origin (Path): The bare pythontk remote whose ``main`` is being run.
            failing_head (str): The sha whose publish fails (or hangs).
            mode (str): ``"fail"``, ``"uploads"``, ``"lost"`` or ``"hang"``.
        """
        bin_dir = root / "_bin"
        (bin_dir / "runlist.py").write_text(self._RUNLIST_PY, encoding="utf-8")
        (bin_dir / "python_exe.txt").write_text(sys.executable, encoding="ascii")
        (bin_dir / "run_remote.txt").write_text(str(origin), encoding="utf-8")
        (bin_dir / "failing_head.txt").write_text(failing_head, encoding="ascii")
        (bin_dir / "run_mode.txt").write_text(mode, encoding="ascii")
        (bin_dir / "publishes.txt").write_text("pythontk", encoding="ascii")

    def _failed_release_on_main(self, root: Path, fix: str):
        """pythontk with Release 0.1.1 merged to main, unpublished, and *fix*.

        *fix* (a repo-relative file) is committed on dev and pushed. Returns
        ``(repo, origin, failing_head, env)`` with the fake gh installed and
        0.1.0 alone on the stub index.
        """
        repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
        self._retarget_origin_to_github(repo, origin, "m3trik/pythontk")
        self._git(repo, "checkout", "dev")
        (repo / "pythontk" / "__init__.py").write_text(
            '__package__ = "pythontk"\n__version__ = "0.1.1"\n', encoding="utf-8"
        )
        entry = f"- **{self._commit_date(repo, 'v0.1.0')} -- the fix.**"
        (repo / "CHANGELOG.md").write_text(f"# log\n\n{entry}\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "Release 0.1.1")
        self._git(repo, "checkout", "main")
        self._git(repo, "merge", "--no-ff", "dev", "-m", "Merge dev")
        self._git(repo, "push", "origin", "main")
        failing_head = self._git(origin, "rev-parse", "main").stdout.strip()
        self._git(repo, "checkout", "dev")
        (repo / fix).parent.mkdir(parents=True, exist_ok=True)
        (repo / fix).write_text("x = 1\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "the fix")
        self._git(repo, "push", "origin", "dev")
        env = self._install_fake_gh(root, "{}")
        (root / "_pypi").mkdir()
        (root / "_pypi" / "pythontk.txt").write_text("0.1.0\n", encoding="ascii")
        return repo, origin, failing_head, env

    #: Lifts push.ps1's script-level constants into a _run_push_functions body,
    #: so a function-level test reads them instead of re-declaring them.
    _PUSH_CONSTANTS = (
        "$constants = 'GENERATED_PATHS', 'GENERATED_PATHSPEC',"
        " 'MUST_REACH_MAIN_PATHS', 'ARTIFACT_EXCEPTIONS', 'RIDES_ALONG_PATHS',"
        " 'GATED_TREES', 'TREE_REFUSED'\n"
        "foreach ($st in $pushAst.EndBlock.Statements) {\n"
        "    if ($st -is [System.Management.Automation.Language.AssignmentStatementAst]"
        " -and $constants -contains $st.Left.VariablePath.UserPath) {\n"
        "        . ([scriptblock]::Create($st.Extent.Text))\n"
        "    }\n"
        "}\n"
        "$ReceiptMaxAgeDays = 7\n"
        "$SkipTestsReceipt = $false\n"
    )

    def _commit_receipted_feature(self, root: Path, repo: Path, name: str):
        """Push a code delta to *repo*'s dev and record review + tests for it."""
        self._git(repo, "checkout", "dev")
        (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
        self._git(repo, "add", "-A")
        self._git(repo, "commit", "-m", "feature")
        self._git(repo, "push", "origin", "dev")
        recorded = self._run(
            self._push_cmd(root, "-Packages", name, "-RecordReceipt", "review,tests"),
            cwd=root,
        )
        self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)

    def _assert_late_edit_refused(self, result, repo: Path, origin: Path, rel: str):
        """The run refused *rel*, named it, and committed and pushed none of it."""
        out = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, out)
        self.assertIn("changed after the release gate passed it", out)
        self.assertIn("min ago  " + rel, out)  # named, with its age
        status = self._git(repo, "status", "--porcelain").stdout
        self.assertIn("?? " + rel, status, "the edit must stay uncommitted\n" + out)
        for branch in ("dev", "main"):
            tree = self._git(origin, "ls-tree", "-r", "--name-only", branch).stdout
            self.assertNotIn(rel, tree, f"origin/{branch} carries the edit\n{out}")
        return out

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_tests_receipt_is_a_hard_release_gate(self):
        """A "review" receipt alone must NOT release: "tests" is enforced too.

        The pull_request suite mayatk and blendertk run is the no-DCC subset, so
        the local "tests" receipt is the only evidence that anything ever ran
        their FULL suite against the tree being published. Recording it must clear
        the gate, or the receipt is decorative.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._git(repo, "checkout", "dev")
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature")
            self._git(repo, "push", "origin", "dev")

            base = self._push_cmd(root, "-Packages", "pythontk")
            release = base + [
                "-Strict",
                "-Merge",
                "-SkipBuild",
                "-SkipWorkflowWait",
                "-SkipPypiCheck",
            ]

            reviewed = self._run(base + ["-RecordReceipt", "review"], cwd=root)
            self.assertEqual(reviewed.returncode, 0, reviewed.stdout + reviewed.stderr)

            blocked = self._run(release, cwd=root, timeout=120)
            out = blocked.stdout + blocked.stderr
            self.assertNotEqual(blocked.returncode, 0, out)
            self.assertIn("No tests receipt for the current tree", out)
            # The review half was satisfied, so only the tests half may complain.
            self.assertNotIn("No review receipt for the current tree", out)

            tested = self._run(base + ["-RecordReceipt", "tests"], cwd=root)
            self.assertEqual(tested.returncode, 0, tested.stdout + tested.stderr)

            passed = self._run(release, cwd=root, timeout=180)
            out2 = passed.stdout + passed.stderr
            self.assertEqual(passed.returncode, 0, out2)
            self.assertIn("Tests receipt valid", out2)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_skip_tests_receipt_bypasses_loudly(self):
        """-SkipTestsReceipt is the escape hatch, and it must be unmissable.

        A silent bypass switch is worse than no gate: the operator loses the one
        signal that the tree is untested. The run proceeds, but only after
        announcing what is being given up.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._git(repo, "checkout", "dev")
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature")
            self._git(repo, "push", "origin", "dev")

            base = self._push_cmd(root, "-Packages", "pythontk")
            recorded = self._run(base + ["-RecordReceipt", "review"], cwd=root)
            self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)

            bypassed = self._run(
                base
                + [
                    "-Strict",
                    "-Merge",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                    "-SkipTestsReceipt",
                ],
                cwd=root,
                timeout=180,
            )
            out = bypassed.stdout + bypassed.stderr
            self.assertEqual(bypassed.returncode, 0, out)
            self.assertIn("TESTS RECEIPT GATE BYPASSED", out)
            self.assertIn("Releasing UNTESTED trees", out)
            self.assertNotIn("No tests receipt for the current tree", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pr_mode_fails_when_pr_has_no_check_runs(self):
        """Auto-merge on a PR with zero checks is a direct merge in disguise.

        GitHub lands it the instant auto-merge is armed, so -UsePR reported that
        it respected a test gate that never existed. It must refuse instead.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root, '{"mergeStateStatus":"CLEAN","statusCheckRollup":[]}'
            )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=180, env=env
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("ZERO check runs", out)
            self.assertIn("skip ci", out)  # names the cause
            self.assertNotIn("PR #7 merged", out)
            # The re-trigger recovery must be BOUNDED: a head GitHub will never
            # gate has to reach this refusal instead of being retried forever.
            self.assertIn("2 re-trigger attempt(s)", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pr_mode_re_fires_a_dropped_pull_request_event(self):
        """A DROPPED pull_request delivery must not read as "nothing gates this PR".

        The two are indistinguishable through statusCheckRollup: both are zero
        check runs. But a lost event has nothing queued behind it, so no amount of
        extra -PRGateTimeoutSeconds recovers it -- only a NEW event does. Measured
        2026-08-26, when GitHub's Actions/Pull Requests incident ("up to 4% of runs
        failed to trigger") left pythontk#53 at zero checks with tests.yml, branch
        protection and Actions permissions all correct, and aborted the cascade at
        package 1 of 5.

        close+reopen is the re-trigger, because it is the only one that lands as a
        check run ON the PR: a workflow_dispatch run attaches to the ref instead.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"CLEAN",'
                '"statusCheckRollup":[{"name":"test","conclusion":"SUCCESS"}]}',
            )
            # Only the FIRST gate probe sees the dropped event; the numbered file
            # falls back to the gated rollup above, which is what the re-fired
            # event produces.
            (root / "_bin" / "pr_gates.1.json").write_text(
                '{"mergeStateStatus":"CLEAN","statusCheckRollup":[]}', encoding="ascii"
            )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=300, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("re-firing the pull_request event", out)
            self.assertIn("attempt 1/2", out)
            calls = self._gh_calls(root)
            self.assertIn("pr close", calls)
            self.assertIn("pr reopen", calls)
            # Recovered, not refused - and the release actually completed.
            self.assertNotIn("ZERO check runs", out)
            self.assertIn("PR #7 merged", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pr_reopen_failure_names_the_pr_it_left_closed(self):
        """The re-trigger's one hazard is a PR closed and not reopened.

        Failing quietly there would print the ordinary ungated refusal while the
        release PR sat shut, so the operator would go looking for a missing gate
        instead of for the PR. It has to name the PR and the command to reopen it.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root, '{"mergeStateStatus":"CLEAN","statusCheckRollup":[]}'
            )
            (root / "_bin" / "pr_reopen_fails").write_text("1", encoding="ascii")

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=300, env=env
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("could NOT be reopened", out)
            self.assertIn("gh pr reopen 7", out)
            self.assertNotIn("PR #7 merged", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_failed_close_still_gets_the_ungated_diagnosis(self):
        """A re-trigger that never happened must not swallow the real refusal.

        The two re-trigger failures need opposite handling: a failed REOPEN leaves
        the PR shut, where "give the repo a real gate" would send the operator
        after the wrong thing, but a failed CLOSE leaves the PR exactly as it was
        -- open, and genuinely showing no checks -- which is precisely what that
        refusal describes. Collapsing both into one failure value cost the second
        case its whole diagnosis.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root, '{"mergeStateStatus":"CLEAN","statusCheckRollup":[]}'
            )
            (root / "_bin" / "pr_close_fails").write_text("1", encoding="ascii")

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=300, env=env
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("ZERO check runs", out)
            self.assertIn("skip ci", out)  # the diagnosis survives
            self.assertNotIn("could NOT be reopened", out)  # nothing was left shut
            self.assertNotIn("PR #7 merged", out)
            # It gave up on the re-trigger instead of spending both attempts on a
            # close that cannot succeed.
            self.assertIn("1 re-trigger attempt(s)", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_merge_timeout_says_the_pr_still_lands_on_its_own(self):
        """A merge wait that runs out is not a release that failed.

        Every state that can never resolve already returned "dead", and auto-merge
        is still armed, so the PR merges by itself once its checks finish and a
        re-run finalizes it from origin/main. The caller renders every non-"dead"
        verdict as the bare "Merge did not complete", so this report is the only
        thing telling the operator that -- and it used to say the opposite ("check
        PR status manually"). The budget matters because uitk's own PR test
        workflow runs 21-28 minutes and merged tonight at 23 of a 30-minute one.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            # BLOCKED with a check still RUNNING is the transient state auto-merge
            # exists for, so the gate passes and the wait loop keeps polling it.
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"BLOCKED",'
                '"statusCheckRollup":[{"name":"test","status":"IN_PROGRESS"}]}',
            )
            (root / "_bin" / "pr_merged.json").write_text(
                '{"state":"OPEN","mergedAt":null}', encoding="ascii"
            )

            result = self._run(
                self._pr_release_cmd(root, "-PRMergeTimeoutSeconds", "10"),
                cwd=root,
                timeout=300,
                env=env,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("did not merge within 10s", out)
            self.assertIn("Auto-merge stays armed", out)
            self.assertIn("Re-run this same command", out)
            # Nothing was red, so it must say so rather than leave the operator
            # hunting for a failure that never happened.
            self.assertIn("Nothing has failed", out)
            # The superseded advice is gone, not merely buried under the new text.
            self.assertNotIn("check PR status manually", out)
            self.assertNotIn("PR #7 merged", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pr_mode_fails_when_merge_state_is_blocked(self):
        """BLOCKED means auto-merge can never fire (missing required review).

        The old code armed auto-merge and then waited out
        -PRMergeTimeoutSeconds (30 minutes) before reporting a generic timeout.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"BLOCKED",'
                '"statusCheckRollup":[{"name":"test","conclusion":"SUCCESS"}]}',
            )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=180, env=env
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("mergeStateStatus=BLOCKED", out)
            self.assertNotIn("PR #7 merged", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pr_mode_proceeds_when_pr_is_actually_gated(self):
        """The counterweight: a genuinely gated PR must still release.

        Without this, the two refusals above could be satisfied by a gate that
        rejects everything.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"CLEAN",'
                '"statusCheckRollup":[{"name":"test","conclusion":"SUCCESS"}]}',
            )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=240, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("gated by 1 check run", out)
            self.assertIn("PR #7 merged", out)
            # Counterweight to test_pr_mode_surfaces_a_failing_non_required_check:
            # an all-green rollup must not trip the failing-check report.
            self.assertNotIn("reporting FAILURE", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pr_mode_surfaces_a_failing_non_required_check(self):
        """A red NON-required check must be named, not silently shipped past.

        The gate counts check runs and reads mergeStateStatus; it never looked
        at a check's conclusion. A workflow that reports FAILURE but is not a
        required check leaves mergeStateStatus CLEAN, so auto-merge fires and
        the release prints green over a red PR. Measured 2026-08-20: "Validate
        Publish Chain" jobs validate-tentacle and summary were FAILURE on
        pythontk PRs #48 and #49; both released.

        The release must still PROCEED - blocking on a non-required check is
        branch protection's call, not push.ps1's - but the operator has to be
        told which checks are red.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"CLEAN",'
                '"statusCheckRollup":['
                '{"name":"test","conclusion":"SUCCESS"},'
                '{"name":"validate-tentacle","conclusion":"FAILURE"},'
                '{"name":"summary","conclusion":"FAILURE"}]}',
            )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=240, env=env
            )
            out = result.stdout + result.stderr
            # Still releases: a non-required red check is not push.ps1's to block.
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("PR #7 merged", out)
            # ...but it is push.ps1's to REPORT, by name.
            self.assertIn("validate-tentacle", out)
            self.assertIn("summary", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pr_mode_names_a_failing_check_while_others_still_run(self):
        """The BLOCKED-but-still-running path returns $true too, so it must report.

        The first cut of this report sat on the plain-success path only. A PR that
        is BLOCKED with a required check still running takes a different branch,
        proceeds all the same, and would have carried a red non-required check past
        unmentioned - which is the exact gap this reporting exists to close.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"BLOCKED",'
                '"statusCheckRollup":['
                '{"name":"test","status":"IN_PROGRESS","conclusion":null},'
                '{"name":"validate-tentacle","conclusion":"FAILURE"}]}',
            )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=240, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("still running", out)
            self.assertIn("reporting FAILURE", out)
            self.assertIn("validate-tentacle", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_pr_mode_waits_out_blocked_while_checks_still_run(self):
        """BLOCKED while a check is still running is what auto-merge is FOR.

        GitHub reports BLOCKED for a PR whose required check has not finished
        yet. Treating that as fatal would break every release the moment a
        required status check is configured, so only a BLOCKED PR whose checks
        have all settled (missing approval / failed check) may refuse.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"BLOCKED",'
                '"statusCheckRollup":[{"name":"test","status":"IN_PROGRESS",'
                '"conclusion":null}]}',
            )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=240, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("still running", out)
            self.assertIn("PR #7 merged", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_dead_pr_fails_in_one_poll_and_names_the_check(self):
        """A settled red check is reported in ONE poll, not waited out.

        Measured 2026-08-23: uitk's required `test` failed at minute 17 and the
        old merge-wait loop (which read only state/mergedAt) sat on the dead PR
        for 13 more minutes to the 1800 s ceiling, then aborted three packages.
        Arm-time gate sees checks still running (passes); the first merge-wait
        poll sees them settled with `test` red -> merge-dead, by name, fast.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"BLOCKED",'
                '"statusCheckRollup":[{"name":"test","status":"IN_PROGRESS","conclusion":null},'
                '{"name":"api-retirements","conclusion":"SUCCESS"}]}',
            )
            b = root / "_bin"
            (b / "pr_merged.json").write_text(
                '{"state":"OPEN","mergedAt":null}', encoding="ascii"
            )
            # Gate probe #1 is the arm-time check (still running); from #2 on the
            # rollup is settled and red.
            (b / "pr_gates.2.json").write_text(
                '{"mergeStateStatus":"BLOCKED",'
                '"statusCheckRollup":[{"name":"test","conclusion":"FAILURE"},'
                '{"name":"api-retirements","conclusion":"SUCCESS"}]}',
                encoding="ascii",
            )
            (b / "pr_gates.3.json").write_bytes((b / "pr_gates.2.json").read_bytes())

            started = time.monotonic()
            result = self._run(
                self._pr_release_cmd(root, "-PRMergeTimeoutSeconds", "1800"),
                cwd=root,
                timeout=300,
                env=env,
            )
            elapsed = time.monotonic() - started
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("cannot merge: branch protection is holding it", out)
            self.assertIn("x test", out)
            self.assertIn("PR cannot merge", out)  # summary line
            self.assertLess(
                elapsed,
                120,
                f"took {elapsed:.0f}s -- the dead PR was waited out\n{out}",
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_red_non_required_check_is_named_but_does_not_abort(self):
        """A red check that branch protection does not require must NOT abort
        the release - GitHub merges over it and so must the wait loop.

        Measured on the live repos: pythontk #48 and #49 both MERGED carrying
        settled FAILUREs on `summary` and `validate-tentacle`, because neither
        is a required context. Treating any red check as fatal would have
        aborted both cascades, and would contradict the arm-time gate, which
        deliberately reports these without blocking. mayatk/blendertk make it
        concrete: their required check is `static-analysis`, and both now carry
        extra non-required Qt/mock suites on every PR.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            # CLEAN (nothing is holding the merge) with one red non-required check.
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"CLEAN",'
                '"statusCheckRollup":[{"name":"static-analysis","conclusion":"SUCCESS"},'
                '{"name":"Qt-only suites (no Blender)","conclusion":"FAILURE"}]}',
            )
            b = root / "_bin"
            # OPEN for the first two merge probes, then merged - the auto-merge
            # GitHub performs over a non-required failure.
            for n in (1, 2):
                (b / f"pr_merged.{n}.json").write_text(
                    '{"state":"OPEN","mergedAt":null}', encoding="ascii"
                )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=300, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("PR #7 merged", out)
            # Named, so it is never silent...
            self.assertIn("Qt-only suites (no Blender)", out)
            # ...but not fatal: no path may report it as unmergeable.
            self.assertNotIn("cannot merge", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_all_green_blocked_window_is_not_dead(self):
        """BLOCKED with every check green is a transient GitHub state, not death.

        The window between the last check going green and mergeStateStatus
        being recomputed is crossed on every successful release. Three polls of
        it, then MERGED, must succeed.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._pr_release_repo(root)
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"BLOCKED",'
                '"statusCheckRollup":[{"name":"test","conclusion":"SUCCESS"}]}',
            )
            b = root / "_bin"
            # Arm-time gate: BLOCKED + 0 pending would be refused, so probe #1
            # shows the check still running; later probes are all-green BLOCKED.
            (b / "pr_gates.1.json").write_text(
                '{"mergeStateStatus":"BLOCKED",'
                '"statusCheckRollup":[{"name":"test","status":"IN_PROGRESS","conclusion":null}]}',
                encoding="ascii",
            )
            for n in (1, 2, 3):
                (b / f"pr_merged.{n}.json").write_text(
                    '{"state":"OPEN","mergedAt":null}', encoding="ascii"
                )

            result = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=300, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("PR #7 merged", out)
            self.assertNotIn("cannot merge", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_finalize_resumes_a_merged_but_untagged_release(self):
        """A release that merged in an aborted run is completed on the next run.

        origin/main already carries `Release 0.1.1` with no v0.1.1 tag (the
        2026-08-23 uitk state). The old script saw "local version unpublished ->
        no changes" and left it; now Finalize tags + cuts the Release at entry.
        Second half: tag present, Release absent -> the Release is created.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._retarget_origin_to_github(repo, origin, "m3trik/pythontk")
            # Simulate the aborted run: Release 0.1.1 merged to main, untagged.
            self._git(repo, "checkout", "dev")
            (repo / "pythontk" / "__init__.py").write_text(
                '__package__ = "pythontk"\n__version__ = "0.1.1"\n', encoding="utf-8"
            )
            entry = f"- **{self._commit_date(repo, 'v0.1.0')} -- the fix.**"
            (repo / "CHANGELOG.md").write_text(f"# log\n\n{entry}\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "Release 0.1.1")
            self._git(repo, "checkout", "main")
            self._git(repo, "merge", "--no-ff", "dev", "-m", "Merge dev")
            self._git(repo, "push", "origin", "main")
            self._git(repo, "checkout", "dev")
            self._git(repo, "push", "origin", "dev")
            env = self._install_fake_gh(root, "{}")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=240, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Tagged v0.1.1", out)
            self.assertIn("GitHub Release v0.1.1 created", out)
            self.assertIn("Finalized a previously merged release", out)
            self.assertIn("v0.1.1", self._git(origin, "tag", "--list").stdout)
            notes = (root / "_bin" / "release_notes.txt").read_text(encoding="utf-8")
            self.assertIn(entry, notes)

            # Idempotent: nothing left to do.
            again = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=240, env=env
            )
            out2 = again.stdout + again.stderr
            self.assertEqual(again.returncode, 0, out2)
            self.assertNotIn("Tagged", out2)
            self.assertIn("No changes to push and fully merged", out2)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_merged_release_finishes_though_dev_broke_a_guardrail_since(self):
        """Finalize commits nothing of dev, so the layout's guardrails run after
        it: a merged-but-untagged release is tagged even when dev has since
        gained a violation, which then stops only the next release."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._retarget_origin_to_github(repo, origin, "m3trik/pythontk")
            self._git(repo, "checkout", "dev")
            (repo / "pythontk" / "__init__.py").write_text(
                '__package__ = "pythontk"\n__version__ = "0.1.1"\n', encoding="utf-8"
            )
            entry = f"- **{self._commit_date(repo, 'v0.1.0')} -- the fix.**"
            (repo / "CHANGELOG.md").write_text(f"# log\n\n{entry}\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "Release 0.1.1")
            self._git(repo, "checkout", "main")
            self._git(repo, "merge", "--no-ff", "dev", "-m", "Merge dev")
            self._git(repo, "push", "origin", "main")
            self._git(repo, "checkout", "dev")
            self._git(repo, "push", "origin", "dev")
            (repo / "pythontk" / "bridge.py").write_text(
                "def f():\n    import tentacle\n", encoding="utf-8"
            )
            env = self._install_fake_gh(root, "{}")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=240, env=env
            )
            out = result.stdout + result.stderr
            self.assertIn("Tagged v0.1.1", out)
            self.assertIn("v0.1.1", self._git(origin, "tag", "--list").stdout)
            self.assertIn("Layout guardrails failed", out)
            self.assertNotEqual(result.returncode, 0, out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_guardrail_failure_holds_later_packages_after_their_finalize(self):
        """A cascade stops starting releases at a guardrail failure, but each
        later package still finishes the merged release an aborted run left:
        pythontk's dev breaks a guardrail, uitk's Release 1.0.53 is merged and
        untagged, and the run tags uitk, then holds it."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ptk, _ = self._init_dummy_repo(root, "pythontk", "0.7.51", ["qtpy"])
            (ptk / "pythontk" / "bridge.py").write_text(
                "def f():\n    import tentacle\n", encoding="utf-8"
            )
            repo, origin = self._init_dummy_repo(
                root, "uitk", "1.0.52", ["qtpy", "pythontk>=0.7.51"]
            )
            self._retarget_origin_to_github(repo, origin, "m3trik/uitk")
            self._git(repo, "checkout", "dev")
            (repo / "uitk" / "__init__.py").write_text(
                '__package__ = "uitk"\n__version__ = "1.0.53"\n', encoding="utf-8"
            )
            entry = f"- **{self._commit_date(repo, 'v1.0.52')} -- the fix.**"
            (repo / "CHANGELOG.md").write_text(f"# log\n\n{entry}\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "Release 1.0.53")
            self._git(repo, "checkout", "main")
            self._git(repo, "merge", "--no-ff", "dev", "-m", "Merge dev")
            self._git(repo, "push", "origin", "main")
            self._git(repo, "checkout", "dev")
            self._git(repo, "push", "origin", "dev")
            env = self._install_fake_gh(root, "{}", slug="m3trik/uitk")

            result = self._run(
                self._release_cmd(root, "pythontk,uitk"), cwd=root, timeout=300, env=env
            )
            out = result.stdout + result.stderr
            self.assertIn("Layout guardrails failed", out)
            self.assertIn("Tagged v1.0.53", out)
            self.assertIn("v1.0.53", self._git(origin, "tag", "--list").stdout)
            self.assertIn("uitk - Held", out)
            self.assertNotEqual(result.returncode, 0, out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_finalize_creates_a_missing_release_when_the_tag_exists(self):
        """`tag exists` must not hide `Release missing` (the tag is pushed first)."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._retarget_origin_to_github(repo, origin, "m3trik/pythontk")
            # main at 0.1.1, tagged (the tag push succeeded) but no Release (the
            # `gh release create` that follows it failed).
            (repo / "pythontk" / "__init__.py").write_text(
                '__package__ = "pythontk"\n__version__ = "0.1.1"\n', encoding="utf-8"
            )
            entry = f"- **{self._commit_date(repo, 'v0.1.0')} -- the fix.**"
            (repo / "CHANGELOG.md").write_text(f"# log\n\n{entry}\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "Release 0.1.1")
            self._git(repo, "checkout", "main")
            self._git(repo, "merge", "--ff-only", "dev")
            self._git(repo, "tag", "-a", "v0.1.1", "-m", "v0.1.1")
            self._git(repo, "push", "origin", "main", "v0.1.1")
            self._git(repo, "checkout", "dev")
            self._git(repo, "push", "origin", "dev")
            env = self._install_fake_gh(root, "{}")  # release view -> absent

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=240, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertNotIn("Tagged", out)  # v0.1.1 already existed
            self.assertIn("GitHub Release v0.1.1 created", out)
            notes = (root / "_bin" / "release_notes.txt").read_text(encoding="utf-8")
            self.assertIn(entry, notes)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_release_notes_are_changelog_lines_since_previous_tag(self):
        """The Release body is exactly the CHANGELOG entries added after the
        previous v* tag -- computed from tags, so it works after the merge too
        (the old origin/main..dev delta was empty the moment the PR landed).
        An old entry REWORDED since that tag is a `+` line too, and stays out."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._retarget_origin_to_github(repo, origin, "m3trik/pythontk")
            self._git(repo, "checkout", "dev")
            (repo / "CHANGELOG.md").write_text(
                "# log\n\n- **2026-01-05 -- old entry naming a client.**\n",
                encoding="utf-8",
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "old notes")
            self._git(repo, "checkout", "main")
            self._git(repo, "merge", "--ff-only", "dev")
            self._git(repo, "push", "origin", "main")
            # Re-point the published tag at the state that HAS the old entry, so
            # "since the previous tag" excludes it.
            self._git(repo, "tag", "-f", "-a", "v0.1.0", "-m", "v0.1.0")
            self._git(repo, "push", "-f", "origin", "v0.1.0")
            self._git(repo, "checkout", "dev")
            new = f"- **{self._commit_date(repo, 'v0.1.0')} -- NEW:"
            (repo / "CHANGELOG.md").write_text(
                f"# log\n\n{new} the fix.**\n{new} the other fix.**\n"
                "- **2026-01-05 -- old entry, neutralized.**\n",
                encoding="utf-8",
            )
            (repo / "pythontk" / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature + notes")
            self._git(repo, "push", "origin", "dev")
            env = self._install_fake_gh(root, "{}")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=240, env=env
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("GitHub Release v0.1.1 created", out)
            notes = (root / "_bin" / "release_notes.txt").read_text(encoding="utf-8")
            self.assertEqual(
                [ln for ln in notes.splitlines() if ln.strip()],
                [f"{new} the fix.**", f"{new} the other fix.**"],
                out,
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_release_notes_leave_out_an_edited_old_entry(self):
        """An old entry reworded since the previous tag is not republished.

        `git diff v<prev>..origin/main -- CHANGELOG.md` shows an edited line as a
        `+` line exactly like a new one, so neutralizing a name inside an entry
        the previous release already shipped put that entry into the next
        Release body. Notes are the added bullets dated on or after the previous
        tag's commit date -- same-day included -- with the added lines that
        continue them.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._git(repo, "checkout", "main")
            (repo / "CHANGELOG.md").write_text(
                "# log\n\n## 2026\n\n"
                "- **2026-01-05 -- an old entry that names a client (`a.py`).** Body.\n"
                "  A continuation that names the client too.\n",
                encoding="utf-8",
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "old notes")
            self._git(repo, "tag", "-f", "-a", "v0.1.0", "-m", "v0.1.0")
            tag_date = self._commit_date(repo, "v0.1.0")
            later = (date.fromisoformat(tag_date) + timedelta(days=1)).isoformat()
            expected = [
                f"- **{later} -- a new entry (`b.py`).** Body.",
                "",
                "  **Detail.** A continuation paragraph.",
                "  - a sub-bullet",
                "",
                f"- **{tag_date} -- an entry from the day of the previous tag (`c.py`).**",
            ]
            (repo / "CHANGELOG.md").write_text(
                "# log\n\n## 2026\n\n"
                + "\n".join(expected)
                + "\n- **2026-01-05 -- an old entry, neutralized (`a.py`).** Body.\n"
                "  A continuation, neutralized.\n",
                encoding="utf-8",
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "new entries + neutralized history")
            self._git(repo, "push", "origin", "main")
            self._git(repo, "push", "-f", "origin", "v0.1.0")

            notes = root / "notes.txt"
            result = self._run_push_functions(
                root,
                f"$notes = Get-ReleaseNotes '{repo}' '0.1.1'\n"
                f"[System.IO.File]::WriteAllText('{notes}', $notes, "
                "(New-Object System.Text.UTF8Encoding $false))\n",
            )
            out = result.stdout + result.stderr
            self.assertTrue(notes.exists(), out)
            self.assertEqual(
                notes.read_text(encoding="utf-8").splitlines(), expected, out
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_agent_instructions_reach_main_without_a_version(self):
        """A shared-pack edit, which ``sync_workspace.py`` writes into every
        cascade repo (``AGENTS.md``, ``CLAUDE.md``, ``.agents/``, ``.claude/``),
        ships nothing in a wheel: read as an artifact it forced a version, a
        Release commit and a byte-identical PyPI upload of each package. A
        delta that also touches the package still releases."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            for rel in (
                "AGENTS.md",
                "CLAUDE.md",
                ".agents/packs/python.md",
                ".agents/session_hook.py",
                ".claude/settings.json",
            ):
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_text("x\n", encoding="utf-8")
            call = self._PUSH_CONSTANTS + (
                f"Write-Output \"RESULT=$(Test-ReleaseDelta 'pythontk' '{repo}' $null)\"\n"
            )
            packs = self._run_push_functions(root, call)
            self.assertIn("RESULT=must-reach-main", packs.stdout, packs.stdout + packs.stderr)

            (repo / "pythontk" / "feature.py").write_text("x = 1\n", encoding="utf-8")
            code = self._run_push_functions(root, call)
            self.assertIn("RESULT=artifact", code.stdout, code.stdout + code.stderr)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_the_public_hygiene_gate_stops_a_leak_and_passes_a_clean_tree(self):
        """``Test-PublicHygiene`` runs ``scripts/check_public_hygiene.py`` over the
        packages a run would publish, and is False on a denylisted identifier.

        The denylist is synthetic on purpose: the real one is private and lives
        outside every repo.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            denylist = root / "denylist.txt"
            denylist.write_text("ZORK_?WIDGET\n", encoding="utf-8")
            script = M3TRIK_DIR / "scripts" / "check_public_hygiene.py"
            call = (
                f"$ok = Test-PublicHygiene '{root}' @('pythontk') "
                f"-Script '{script}' -Denylist '{denylist}'\n"
                'Write-Output "RESULT=$ok"\n'
            )
            clean = self._run_push_functions(root, call)
            self.assertIn("RESULT=True", clean.stdout, clean.stdout + clean.stderr)

            (repo / "notes.md").write_text("see Zork_Widget here\n", encoding="utf-8")
            leak = self._run_push_functions(root, call)
            out = leak.stdout + leak.stderr
            self.assertIn("RESULT=False", leak.stdout, out)
            self.assertIn("notes.md", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_hidden_folder_holding_a_repo_is_none_all_processes(self):
        """``-All`` takes every git repo under the root. ``.claude`` keeps the
        ledgers' history in a repo of its own (tooling state, with no remote):
        never a repo a run commits, pushes or releases."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            (root / ".claude" / ".git").mkdir(parents=True)
            (root / "plain").mkdir()
            result = self._run_push_functions(
                root,
                f"$names = @(Get-MemberRepos '{root}' | ForEach-Object {{ $_.Name }})\n"
                "Write-Output \"RESULT=$($names -join ',')\"\n",
            )
            lines = [line.strip() for line in result.stdout.splitlines() if line.startswith("RESULT=")]
            self.assertEqual(lines, ["RESULT=pythontk"], result.stdout + result.stderr)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_the_public_hygiene_gate_skips_a_private_repo_a_run_touches(self):
        """``-All`` takes every git repo under the root, private ones too.

        A private repo may name clients, so the gate is handed ``--public-only``
        and scans only the repos its script lists as public.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            private, _ = self._init_dummy_repo(root, "server", "0.1.0", [])
            (private / "notes.md").write_text(
                "see Zork_Widget here\n", encoding="utf-8"
            )
            denylist = root / "denylist.txt"
            denylist.write_text("ZORK_?WIDGET\n", encoding="utf-8")
            script = M3TRIK_DIR / "scripts" / "check_public_hygiene.py"
            result = self._run_push_functions(
                root,
                f"$ok = Test-PublicHygiene '{root}' @('pythontk', 'server') "
                f"-Script '{script}' -Denylist '{denylist}'\n"
                'Write-Output "RESULT=$ok"\n',
            )
            out = result.stdout + result.stderr
            self.assertIn("RESULT=True", result.stdout, out)
            self.assertIn("private", out)

    def test_a_range_pin_pypi_cannot_satisfy_is_reported(self):
        """``Get-RangePinProblems`` names each range pin (``extapps>=0.7.0``, not
        yet written as a range) that PyPI has no release for yet, and none once
        one exists: the Prepare pre-check refuses the release on a name. The
        index is stubbed (``Get-PypiMaxVersion``), so no network is used."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "tentacle"
            repo.mkdir()
            (repo / "pyproject.toml").write_text(
                '[project]\ndependencies = ["pythontk>=0.1.0", "extapps>=0.7.0"]\n',
                encoding="utf-8",
            )
            probe = (
                "$RANGE_PINS = @{ 'tentacle' = @('extapps') }\n"
                "function Get-PypiMaxVersion { param([string]$ProjectName) "
                "return $script:INDEX }\n"
                "foreach ($published in @('0.6.0', '0.7.0', '0.10.1')) {\n"
                "    $script:INDEX = $published\n"
                f"    $unmet = @(Get-RangePinProblems 'tentacle' '{repo}')\n"
                '    Write-Output "INDEX=$published UNMET=$($unmet -join \',\')|"\n'
                "}\n"
                "$script:INDEX = $null\n"
                f"$unmet = @(Get-RangePinProblems 'tentacle' '{repo}')\n"
                'Write-Output "OFFLINE UNMET=$($unmet -join \',\')|"\n'
                f"$unmet = @(Get-RangePinProblems 'uitk' '{repo}')\n"
                'Write-Output "UNLISTED UNMET=$($unmet -join \',\')|"\n'
            )
            result = self._run_push_functions(root, probe)
            out = result.stdout + result.stderr
            self.assertIn("INDEX=0.6.0 UNMET=extapps>=0.7.0|", result.stdout, out)
            self.assertIn("INDEX=0.7.0 UNMET=|", result.stdout, out)
            self.assertIn("INDEX=0.10.1 UNMET=|", result.stdout, out)
            # An unreadable index cannot prove the floor: refused, like the in-chain pins.
            self.assertIn("OFFLINE UNMET=extapps>=0.7.0|", result.stdout, out)
            self.assertIn("UNLISTED UNMET=|", result.stdout, out)

    def test_every_floor_a_cascade_package_sets_on_another_is_a_pin(self):
        """$REQUIRED_PINS is the cascade's dependency graph (what a -Strict run
        auto-includes, and the floors Prepare ratchets) and $RANGE_PINS the
        ranges Prepare writes without starting a release: together they are the
        roster of every floor a cascade package's pyproject sets on another,
        extras included, each in one table. A floor missing from both would
        never ratchet, and one on a unit outside the cascade could not: the
        version map holds the cascade alone."""
        import json

        manifest = json.loads((M3TRIK_DIR / "workspace.json").read_text(encoding="utf-8"))
        cascade = manifest["cascade"]
        others = [u["path"] for u in manifest["units"] if u["path"] not in cascade]
        source = (M3TRIK_DIR / "push.ps1").read_text(encoding="utf-8")

        def table(name):
            block = re.search(r"\$%s = @\{(.*?)\n\}" % name, source, re.S)
            self.assertIsNotNone(block, f"push.ps1 declares no ${name} table")
            return {
                pkg: set(re.findall(r'"([\w-]+)"', deps))
                for pkg, deps in re.findall(r'"(\w+)"\s*=\s*@\(([^)]*)\)', block.group(1))
            }

        def floors(pkg, text, units):
            return {
                other
                for other in units
                if other != pkg and re.search(r'"%s(\[[^\]]*\])?>=' % re.escape(other), text)
            }

        required, ranges = table("REQUIRED_PINS"), table("RANGE_PINS")
        for pkg in cascade:
            toml = ROOT / pkg / "pyproject.toml"
            if not toml.is_file():
                continue
            text = toml.read_text(encoding="utf-8")
            with self.subTest(package=pkg):
                pins, spans = required.get(pkg, set()), ranges.get(pkg, set())
                self.assertEqual(floors(pkg, text, cascade), pins | spans)
                self.assertFalse(pins & spans, "a floor is a required pin or a range, never both")
                self.assertEqual(floors(pkg, text, others), set(), "a floor outside the cascade never ratchets")

    def test_a_range_pin_ratchets_to_the_released_minor(self):
        """On a release of the depending package, ``Update-RangePins`` writes each
        ``$RANGE_PINS`` floor as ``>=<released>,<<next minor>``, the release read
        off the run's version map (what this run released, else what is
        published): the range a tentacle release declares and its runtime gates
        extapps with, so the two move together. The floor never lowers (a
        hand-raised one keeps its place and the cap follows it), a map without
        the dep changes nothing, the [extras] survive, and a package the table
        does not list stays as written. ``Get-RangePinProblems`` reads the range
        and wants a release INSIDE it. The index is stubbed, so no network is
        used."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tentacle, mayatk = root / "tentacle", root / "mayatk"
            for repo, body in (
                (
                    tentacle,
                    '[project]\ndependencies = ["pythontk>=0.1.0"]\n\n'
                    "[project.optional-dependencies]\n"
                    'apps = ["extapps[x]>=0.7.0"]\n',
                ),
                (mayatk, '[project]\ndependencies = ["unitytk>=0.1.0"]\n'),
            ):
                repo.mkdir()
                (repo / "pyproject.toml").write_text(body, encoding="utf-8")
            toml = tentacle / "pyproject.toml"
            probe = (
                "$RANGE_PINS = @{ 'tentacle' = @('extapps') }\n"
                "function Get-PypiVersions { param([string]$ProjectName) "
                "return $script:LISTED }\n"
                "function Show-AppsLine([string]$Tag) {\n"
                f"    $line = (Select-String -Path '{toml}' -Pattern '^apps').Line\n"
                '    Write-Output "$Tag=$line|"\n'
                "}\n"
                "$v = @{ 'extapps' = '0.8.3' }; $script:LISTED = @('0.7.0', '0.8.3')\n"
                f"$plan = Get-RangePinUpdates 'tentacle' '{tentacle}' $v\n"
                "Write-Output \"PLAN=$($plan['extapps'].From)->$($plan['extapps'].To)|\"\n"
                f"$null = Update-RangePins 'tentacle' '{tentacle}' $v\n"
                "Show-AppsLine 'FIRST'\n"
                f"$unmet = @(Get-RangePinProblems 'tentacle' '{tentacle}')\n"
                "Write-Output \"UNMET=$($unmet -join ',')|\"\n"
                f"Write-Output \"AGAIN=$((Get-RangePinUpdates 'tentacle' '{tentacle}' $v).Count)|\"\n"
                "$script:LISTED = @('0.7.0', '0.9.0')\n"
                f"$unmet = @(Get-RangePinProblems 'tentacle' '{tentacle}')\n"
                "Write-Output \"OUTSIDE=$($unmet -join ',')|\"\n"
                "$v['extapps'] = '0.9.0'\n"
                f"$null = Update-RangePins 'tentacle' '{tentacle}' $v\n"
                "Show-AppsLine 'MINOR'\n"
                f"Write-Output \"ABSENT=$((Get-RangePinUpdates 'tentacle' '{tentacle}' @{{}}).Count)|\"\n"
                f"(Get-Content '{toml}' -Raw) -replace '>=0\\.9\\.0,<0\\.10', '>=1.2.0' |"
                f" Set-Content '{toml}' -NoNewline\n"
                "$v['extapps'] = '0.9.4'\n"
                f"$null = Update-RangePins 'tentacle' '{tentacle}' $v\n"
                "Show-AppsLine 'KEPT'\n"
                "$v['unitytk'] = '0.9.0'\n"
                f"Write-Output \"UNLISTED=$((Get-RangePinUpdates 'mayatk' '{mayatk}' $v).Count)|\"\n"
            )
            result = self._run_push_functions(root, probe)
            out = result.stdout + result.stderr
            self.assertIn("PLAN=>=0.7.0->>=0.8.3,<0.9|", result.stdout, out)
            self.assertIn('FIRST=apps = ["extapps[x]>=0.8.3,<0.9"]|', result.stdout, out)
            self.assertIn("UNMET=|", result.stdout, out)
            self.assertIn("AGAIN=0|", result.stdout, out)
            # Only a release past the cap is listed: nothing installs inside it.
            self.assertIn("OUTSIDE=extapps>=0.8.3,<0.9|", result.stdout, out)
            self.assertIn('MINOR=apps = ["extapps[x]>=0.9.0,<0.10"]|', result.stdout, out)
            self.assertIn("ABSENT=0|", result.stdout, out)
            self.assertIn('KEPT=apps = ["extapps[x]>=1.2.0,<1.3"]|', result.stdout, out)
            self.assertIn("UNLISTED=0|", result.stdout, out)
            self.assertEqual(
                (mayatk / "pyproject.toml").read_text(encoding="utf-8"),
                '[project]\ndependencies = ["unitytk>=0.1.0"]\n',
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_the_english_gate_stops_a_non_latin_word_and_passes_a_clean_tree(self):
        """``Test-EnglishOnly`` runs ``scripts/check_english_only.py`` over the
        packages a run would publish, so non-English text stops the release
        instead of reddening the next m3trik push. The letters are built with
        ``chr()``: the gate scans this file too."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            script = M3TRIK_DIR / "scripts" / "check_english_only.py"
            call = (
                f"$ok = Test-EnglishOnly '{root}' @('pythontk') -Script '{script}'\n"
                'Write-Output "RESULT=$ok"\n'
            )
            clean = self._run_push_functions(root, call)
            self.assertIn("RESULT=True", clean.stdout, clean.stdout + clean.stderr)

            word = "".join(chr(cp) for cp in (0x65E5, 0x672C))
            (repo / "notes.md").write_text(f"see {word} here\n", encoding="utf-8")
            foreign = self._run_push_functions(root, call)
            out = foreign.stdout + foreign.stderr
            self.assertIn("RESULT=False", foreign.stdout, out)
            self.assertIn("notes.md", out)

    def test_the_lint_gate_reads_the_gates_verdict(self):
        """``Test-Lint`` runs ``scripts/check_lint.py`` over the packages a run
        would release (each package's own CI lint command, read from its
        workflows): a finding stops the release, and so does a check that
        could not answer. A stand-in script gives each verdict here; the
        script's own are tests/test_check_lint.py."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            script = root / "gate.py"
            script.write_text(
                "import sys\n"
                "print('ARGS=' + ' '.join(sys.argv[1:]))\n"
                "sys.exit(int(open(sys.argv[2] + '/code.txt').read()))\n",
                encoding="utf-8",
            )
            call = (
                f"$ok = Test-Lint '{root.as_posix()}' @('pythontk', 'uitk') -Script '{script}'\n"
                'Write-Output "RESULT=$ok"\n'
            )
            for code, want in (("0", "True"), ("1", "False"), ("2", "False")):
                with self.subTest(code=code):
                    (root / "code.txt").write_text(code, encoding="utf-8")
                    result = self._run_push_functions(root, call)
                    out = result.stdout + result.stderr
                    self.assertIn(f"RESULT={want}", result.stdout, out)
                    self.assertIn(f"ARGS=--workspace {root.as_posix()} pythontk uitk", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_release_stops_at_the_lint_gate_before_committing(self):
        """The release loop runs ``Test-Lint`` per package before Prepare: a
        package whose own lint cannot be answered clean is refused with nothing
        committed (pythontk 0.27.0 merged with its Lint check red, then failed
        its publish on it). The workflow pins a linter no machine has, so the
        verdict is the same with and without one installed."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(
                root, "uitk", "1.0.52", ["qtpy", "pythontk==0.7.51"]
            )
            workflow = repo / ".github" / "workflows" / "tests.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text(
                "jobs:\n  lint:\n    steps:\n"
                "      - run: pip install ruff==0.0.1\n"
                "      - run: ruff check .\n",
                encoding="utf-8",
            )
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "a lint job")
            head = self._git(repo, "rev-parse", "HEAD").stdout.strip()

            result = self._run(
                [
                    POWERSHELL, "-ExecutionPolicy", "Bypass", "-File",
                    str(M3TRIK_DIR / "push.ps1"), "-Root", str(root),
                    "-Packages", "uitk", "-Strict", "-Merge", "-SkipReview",
                    "-SkipBuild", "-SkipWorkflowWait", "-SkipPypiCheck",
                ],
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("pip install ruff==0.0.1", out)
            self.assertIn("Lint failed", out)
            self.assertEqual(
                self._git(repo, "rev-parse", "HEAD").stdout.strip(), head, out
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_the_line_budget_gate_counts_the_released_tree(self):
        """``Test-LineBudget`` runs check_context_budget.py --line-budget over
        the run's packages (the past-the-budget exit is unit-tested there)."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", [])
            # Uncommitted: counted only when the run names pythontk.
            (repo / "pythontk" / "new.py").write_text("x = 1\n" * 40, encoding="utf-8")
            sys.path.insert(0, str(M3TRIK_DIR / "scripts"))
            import check_context_budget as guard

            named = sum(guard.source_lines(root, ["pythontk"]).values())
            self.assertEqual(named - sum(guard.source_lines(root, ()).values()), 40)
            script = M3TRIK_DIR / "scripts" / "check_context_budget.py"
            result = self._run_push_functions(
                root,
                f"$ok = Test-LineBudget '{root}' @('pythontk') -Script '{script}'\n"
                'Write-Output "RESULT=$ok"\n',
            )
            out = result.stdout + result.stderr
            self.assertIn("RESULT=True", result.stdout, out)
            self.assertIn(f"LINES: {named:,} of", out)

    def test_the_unity_samples_gate_passes_in_sync_and_fails_on_drift_or_no_maya(self):
        """``Test-UnitySamples`` runs ``sync_unity_samples.py --check`` and is True
        only on its exit 0: a drifted sample (exit 1) and a machine without Maya
        (exit 2) both stop the release, printing the script's report. Stand-in
        scripts: the real one launches mayapy."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            stand_ins = {
                "pass": ("print('[OK] 7 sample(s) in sync')", 0),
                "drift": ("print('DRIFT: Shots Shots.fbx: records.animation: 1 -> 2')", 1),
                "no_maya": ("print('[SKIP] no mayapy: Maya is not installed')", 2),
            }
            results = {}
            for name, (line, code) in stand_ins.items():
                script = root / f"sync_{name}.py"
                script.write_text(
                    "import sys\n"
                    f"open(r'{root / (name + '.argv')}', 'w').write(' '.join(sys.argv[1:]))\n"
                    f"{line}\nsys.exit({code})\n",
                    encoding="utf-8",
                )
                result = self._run_push_functions(
                    root,
                    f"$ok = Test-UnitySamples -Script '{script}'\n"
                    'Write-Output "RESULT=$ok"\n',
                )
                results[name] = result.stdout + result.stderr
                self.assertEqual((root / f"{name}.argv").read_text(), "--check", name)
        self.assertIn("RESULT=True", results["pass"], results["pass"])
        self.assertIn("in sync", results["pass"])
        self.assertIn("RESULT=False", results["drift"], results["drift"])
        self.assertIn("DRIFT: Shots Shots.fbx", results["drift"])
        self.assertIn("(exit 1)", results["drift"])
        self.assertIn("RESULT=False", results["no_maya"], results["no_maya"])
        self.assertIn("(exit 2)", results["no_maya"])

    def test_the_unity_samples_gate_runs_the_scripts_of_the_runs_root(self):
        """Its script is the run's own (``$M3TRIK_SCRIPTS``, from ``-Root``), as
        every maintenance script a release shells out to is: a hermetic run
        (``-Root <temp>``) has none and skips the gate. Bug: it took the real
        workspace's script, so every stubbed ``-Merge`` release of pythontk in
        this suite launched a real mayapy export of unitytk's samples, and the
        suite stalled with no summary (the 300 s timeout kills PowerShell, while
        the export holds the output pipes open). Fixed: 2026-11-08"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            empty = root / "empty"
            empty.mkdir()
            own = root / "own"
            own.mkdir()
            (own / "sync_unity_samples.py").write_text(
                "import sys\n"
                f"open(r'{root / 'own.argv'}', 'w').write(' '.join(sys.argv[1:]))\n"
                "print('[OK] 7 sample(s) in sync')\n",
                encoding="utf-8",
            )
            results = {}
            for name, folder in (("hermetic", empty), ("own", own)):
                results[name] = self._run_push_functions(
                    root,
                    f"$M3TRIK_SCRIPTS = '{folder}'\n"
                    "$ok = Test-UnitySamples\n"
                    'Write-Output "RESULT=$ok"\n',
                )
            ran_own = (root / "own.argv").is_file() and (root / "own.argv").read_text()
        hermetic = results["hermetic"].stdout + results["hermetic"].stderr
        self.assertIn("RESULT=True", results["hermetic"].stdout, hermetic)
        self.assertIn("nothing to check", hermetic)
        own_out = results["own"].stdout + results["own"].stderr
        self.assertIn("RESULT=True", results["own"].stdout, own_out)
        self.assertEqual(ran_own, "--check", own_out)

    def test_the_unity_samples_gate_runs_on_a_merged_release_of_a_producer(self):
        """``Get-UnitySampleProducers``: the sample producers among a run's
        packages (pythontk, mayatk), and none unless the run merges for real
        (``-Merge``, not ``-DryRun``)."""
        cases = {
            "@('pythontk', 'uitk', 'mayatk') $true $false": "pythontk,mayatk",
            "@('mayatk') $true $false": "mayatk",
            "@('uitk', 'blendertk', 'tentacle') $true $false": "",
            "@('pythontk', 'mayatk') $false $false": "",
            "@('pythontk', 'mayatk') $true $true": "",
        }
        with tempfile.TemporaryDirectory() as td:
            body = "".join(
                f'Write-Output "CASE{i}=$((Get-UnitySampleProducers {args}) -join \',\')"\n'
                for i, args in enumerate(cases)
            )
            result = self._run_push_functions(Path(td), body)
        out = result.stdout + result.stderr
        for i, (args, want) in enumerate(cases.items()):
            with self.subTest(args=args):
                self.assertIn(f"CASE{i}={want}\n", result.stdout.replace("\r\n", "\n"), out)

    def test_the_unity_samples_gate_runs_after_the_cheap_pre_passes(self):
        """The sample export takes minutes: it runs after the pre-passes that fail
        in seconds (behind origin/dev, m3trik-first, the receipts) and before the
        first package is processed, so nothing has mutated when it fails."""
        source = (M3TRIK_DIR / "push.ps1").read_text(encoding="utf-8")
        body = source[source.index("# Public-hygiene and English-only gates (every run)"):]
        call = body.index("if (-not (Test-UnitySamples)) { exit 1 }")
        for before in (
            "if (-not (Test-EnglishOnly $ROOT $hygieneNames)) { exit 1 }",
            'Write-Success "m3trik-first guard: m3trik/scripts matches origin/main"',
            'Write-Header "Behind origin/dev"',
            "Release preflight (see m3trik/AGENTS.md), for each package listed:",
        ):
            with self.subTest(before=before):
                self.assertLess(body.index(before), call)
        self.assertLess(call, body.index("\nforeach ($repo in $reposToProcess) {\n"))
        self.assertIn("Get-UnitySampleProducers ", body[:call])

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_the_layout_gate_stops_a_library_that_imports_the_product(self):
        """``Test-LayoutGuardrails`` runs check_layers.py and the written-once
        rule over the packages a run would release, so a library importing
        tentacle stops the release before anything is pushed."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", [])
            scripts = M3TRIK_DIR / "scripts"
            call = (
                f"$ok = Test-LayoutGuardrails '{root}' @('pythontk') "
                f"-Layers '{scripts / 'check_layers.py'}' "
                f"-Twins '{scripts / 'check_dcc_twins.py'}' "
                f"-Idioms '{scripts / 'check_idioms.py'}' "
                f"-Saved '{scripts / 'check_saved_names.py'}'\n"
                'Write-Output "RESULT=$ok"\n'
            )
            clean = self._run_push_functions(root, call)
            self.assertIn("RESULT=True", clean.stdout, clean.stdout + clean.stderr)

            (repo / "pythontk" / "bridge.py").write_text(
                "def f():\n    import tentacle\n", encoding="utf-8"
            )
            wired = self._run_push_functions(root, call)
            out = wired.stdout + wired.stderr
            self.assertIn("RESULT=False", wired.stdout, out)
            self.assertIn("bridge.py -> tentacle", out)

    def test_the_public_hygiene_gate_fails_when_python_cannot_run(self):
        """A stale ``$LASTEXITCODE`` of 0 must not pass a check that never ran.

        ``$PYTHON`` is a full path, resolved once when common.ps1 loads, so a
        narrowed ``PATH`` hides nothing from it: a CI runner's toolcache python
        still ran and the gate SKIPped (no denylist there) as a pass. The
        interpreter itself is pointed at nothing instead."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            script = M3TRIK_DIR / "scripts" / "check_public_hygiene.py"
            missing = root / "no-python" / "python.exe"
            result = self._run_push_functions(
                root,
                "cmd /c exit 0\n"
                f"$PYTHON = '{missing}'\n"
                f"$ok = Test-PublicHygiene '{root}' @('pythontk') -Script '{script}'\n"
                'Write-Output "RESULT=$ok"\n',
            )
            self.assertIn("RESULT=False", result.stdout, result.stdout + result.stderr)

    def test_the_release_pr_number_is_read_from_gh_output_that_also_hit_stderr(self):
        """``gh pr create`` narrates on stderr, so ``2>&1`` captures an ARRAY.

        ``-match`` on an array filters it and never sets ``$Matches``, so reading
        the number threw and only the ``pr list`` fallback found the PR; with no
        open PR listed (a slow API) the release had no PR at all.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            env = self._install_fake_gh(root, "[]")
            (root / "_bin" / "pr_create_stderr").write_text("", encoding="ascii")
            result = self._run_push_functions(
                root,
                "$n = Ensure-ReleasePR 'm3trik/pythontk' 'pythontk'\n"
                'Write-Output "RESULT=$n"\n',
                env=env,
            )
            self.assertIn("RESULT=7", result.stdout, result.stdout + result.stderr)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_release_notes_keep_non_ascii_on_an_oem_console(self):
        """Notes keep their non-ASCII characters whatever the console encoding.

        PowerShell decodes a native command's stdout with the CONSOLE encoding --
        on a stock Windows console the OEM code page 437 -- while git writes
        UTF-8, so an em dash in a CHANGELOG reached the published pythontk
        v0.9.40 Release body as three mojibake characters. The diff is read as
        bytes and decoded as UTF-8 instead.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._git(repo, "checkout", "main")
            entry = (
                f"- **{self._commit_date(repo, 'v0.1.0')} — café → "
                "naïve (`a.py`).** A body — with an em dash."
            )
            (repo / "CHANGELOG.md").write_text(f"# log\n\n{entry}\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "notes")
            self._git(repo, "push", "origin", "main")

            notes = root / "notes.txt"
            result = self._run_push_functions(
                root,
                "[Console]::OutputEncoding = [System.Text.Encoding]::GetEncoding(437)\n"
                f"$notes = Get-ReleaseNotes '{repo}' '0.1.1'\n"
                f"[System.IO.File]::WriteAllText('{notes}', $notes, "
                "(New-Object System.Text.UTF8Encoding $false))\n",
            )
            out = result.stdout + result.stderr
            self.assertTrue(notes.exists(), out)
            self.assertEqual(
                notes.read_text(encoding="utf-8").splitlines(), [entry], out
            )

    def test_release_note_selection_on_a_synthetic_diff(self):
        """`Select-ReleaseNotes` over one crafted diff holding every CHANGELOG shape.

        The previous tag is dated 2026-09-11. Kept: added bullets dated on or
        after it, whatever follows the date (an em dash, `--`, `-`, a `(later)`
        suffix), and the undated lines that continue a kept bullet in the SAME
        run of added lines -- body paragraphs, a sub-bullet, an unindented
        paragraph. A bullet dated ON the tag's day is kept on purpose: releases
        and new entries share days. Left out: a bullet dated before the tag (an
        edited old entry, even directly under a kept one), an undated bullet, a
        heading (a new year's `## 2027` is structure, not a note), and an added
        line that continues nothing kept (an edit inside an old entry whose
        headline is context).
        """
        diff = [
            "diff --git a/CHANGELOG.md b/CHANGELOG.md",
            "index 1111111..2222222 100644",
            "--- a/CHANGELOG.md",
            "+++ b/CHANGELOG.md",
            "@@ -1,8 +1,26 @@",
            " # pkg — Changelog",
            " ",
            "+## 2027",
            "+",
            "+- **2027-01-04 -- a new year's first entry (`a.py`).** Body.",
            "+",
            " ## 2026",
            " ",
            "-- **2026-09-10 — an old entry that names a client (`d.py`).** Old.",
            "+- **2026-09-15 — a new entry (`b.py`).** First paragraph.",
            "+",
            "+  **Detail.** A continuation paragraph.",
            "+  - a sub-bullet",
            "+",
            "+An unindented paragraph that still belongs to it.",
            "+",
            "+- **2026-09-11 - an entry from the day of the previous tag (`c.py`).**",
            "+- **2026-09-12 (later) — a suffixed date (`e.py`).**",
            "+- **2026-09-10 — an old entry, neutralized (`d.py`).** Old.",
            "+  Its continuation, edited in the same run.",
            "+- **An undated bullet (`f.py`).**",
            "+  and its continuation",
            " - **2026-09-09 — untouched (`g.py`).**",
            "@@ -40,3 +58,3 @@",
            " - **2026-08-01 — an old entry (`h.py`).**",
            "-  An old continuation that names a client.",
            "+  An old continuation, neutralized.",
            " - **2026-07-01 — older (`i.py`).**",
        ]
        expected = [
            "- **2027-01-04 -- a new year's first entry (`a.py`).** Body.",
            "",
            "- **2026-09-15 — a new entry (`b.py`).** First paragraph.",
            "",
            "  **Detail.** A continuation paragraph.",
            "  - a sub-bullet",
            "",
            "An unindented paragraph that still belongs to it.",
            "",
            "- **2026-09-11 - an entry from the day of the previous tag (`c.py`).**",
            "- **2026-09-12 (later) — a suffixed date (`e.py`).**",
        ]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            diff_file = root / "changelog.diff"
            diff_file.write_text("\n".join(diff) + "\n", encoding="utf-8")
            notes = root / "notes.txt"
            result = self._run_push_functions(
                root,
                f"$diff = [System.IO.File]::ReadAllLines('{diff_file}', "
                "[System.Text.Encoding]::UTF8)\n"
                "$notes = Select-ReleaseNotes $diff '2026-09-11'\n"
                f"[System.IO.File]::WriteAllText('{notes}', $notes, "
                "(New-Object System.Text.UTF8Encoding $false))\n",
            )
            out = result.stdout + result.stderr
            self.assertTrue(notes.exists(), out)
            self.assertEqual(
                notes.read_text(encoding="utf-8").splitlines(), expected, out
            )

    def test_release_notes_past_githubs_limit_keep_whole_entries_and_link_the_rest(self):
        """GitHub refuses a Release body over 125,000 characters (HTTP 422):
        pythontk 0.21.0's notes passed it, so its Release was never created.
        `Limit-ReleaseNotes` keeps whole entries, in order, while they fit,
        and closes with how many more there are and where they are; notes
        within the limit pass through unchanged."""
        entries = [
            f"- **2026-11-0{i} -- entry {i} (`m{i}.py`).** " + "x" * 80 + f"\n  continuation {i}"
            for i in range(1, 4)
        ]
        notes = "\n".join(entries)
        link = "https://github.com/m3trik/pkg/blob/v1.2.0/CHANGELOG.md"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source, out_short, out_long = root / "notes.txt", root / "short.txt", root / "long.txt"
            source.write_text(notes, encoding="utf-8")
            result = self._run_push_functions(
                root,
                f"$notes = [System.IO.File]::ReadAllText('{source}', [System.Text.Encoding]::UTF8)\n"
                "$enc = New-Object System.Text.UTF8Encoding $false\n"
                f"[System.IO.File]::WriteAllText('{out_long}', (Limit-ReleaseNotes $notes '{link}' 400), $enc)\n"
                f"[System.IO.File]::WriteAllText('{out_short}', (Limit-ReleaseNotes $notes '{link}'), $enc)\n",
            )
            out = result.stdout + result.stderr
            self.assertTrue(out_long.exists(), out)
            self.assertEqual(out_short.read_text(encoding="utf-8"), notes, out)
            capped = out_long.read_text(encoding="utf-8")
            self.assertLessEqual(len(capped), 400, capped)
            self.assertTrue(capped.startswith(entries[0]), capped)
            self.assertNotIn("entry 3", capped)
            self.assertIn(link, capped)
            self.assertRegex(capped, r"\b1 more entr")

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_release_asset_is_uploaded_as_committed_at_the_tag(self):
        """The asset attached to Release vX.Y.Z is the file AT vX.Y.Z.

        Publish-ReleaseAssets uploaded the WORKING-TREE file, so a re-run or a
        late finalize after dev moved on attached whatever was on disk to an
        older Release -- and an asset a Release already carries is never
        re-uploaded, so the wrong file stayed. The blob must arrive byte for
        byte (non-ASCII, LF-only: what a decoded PowerShell pipeline rewrites);
        a declared path absent at the tag is skipped with a warning although it
        exists on disk; an asset the Release already carries is left alone; and
        the staging directory is removed.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pkg", "0.1.0", [])
            # Commit the bytes as written, whatever the host's autocrlf says.
            self._git(repo, "config", "core.autocrlf", "false")
            self._git(repo, "checkout", "main")
            (repo / "pkg" / "installer.py").write_bytes(
                "print('as released — café')\nprint(2)\n".encode("utf-8")
            )
            (repo / "pkg" / "kept.py").write_bytes(b"already attached\n")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "installer")
            self._git(repo, "tag", "-f", "-a", "v0.1.0", "-m", "v0.1.0")
            # dev moved on: the installer changed on disk, and a declared asset
            # that did not exist at the tag has appeared.
            (repo / "pkg" / "installer.py").write_bytes(b"print('unreleased')\n")
            (repo / "pkg" / "later.py").write_bytes(b"added after the release\n")
            blob = subprocess.run(
                ["git", "cat-file", "blob", "v0.1.0:pkg/installer.py"],
                cwd=str(repo),
                capture_output=True,
                check=True,
            ).stdout
            self.assertIn("—".encode("utf-8"), blob)
            self.assertNotIn(b"\r", blob)

            env = self._install_fake_gh(root, "{}", slug="m3trik/pkg")
            bin_dir = root / "_bin"
            (bin_dir / "release_exists").write_text("1", encoding="ascii")
            (bin_dir / "release_assets.json").write_text(
                '{"assets":[{"name":"kept.py"}]}', encoding="ascii"
            )
            stage_root = root / "_tmp"
            stage_root.mkdir()
            env["TMP"] = env["TEMP"] = str(stage_root)

            result = self._run_push_functions(
                root,
                "$RELEASE_ASSETS = @{ 'pkg' = @('pkg/installer.py', 'pkg/kept.py', "
                "'pkg/later.py') }\n"
                f"$did = Publish-ReleaseAssets '{repo}' 'm3trik/pkg' 'pkg' 'v0.1.0'\n"
                '"PUBLISHED=$did"\n',
                env=env,
            )
            out = result.stdout + result.stderr
            uploads = bin_dir / "uploads"
            self.assertIn("PUBLISHED=True", out)
            self.assertEqual((uploads / "installer.py").read_bytes(), blob, out)
            self.assertFalse((uploads / "later.py").exists(), out)
            self.assertIn("pkg/later.py is not a file at v0.1.0", out)
            self.assertFalse((uploads / "kept.py").exists(), out)
            self.assertEqual([p for p in stage_root.iterdir() if p.is_dir()], [], out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_finalize_fast_exit_covers_a_package_with_release_assets(self):
        """Tagged, and a Release carrying every declared asset: noop from ONE gh call.

        A package declaring Release assets never took the tagged-and-released
        fast exit, so every run paid a PyPI index read, a `git ls-remote` and two
        `gh release view` calls to conclude there was nothing to do. One
        `gh release view --json assets` answers both "the Release exists" and "it
        carries every asset". A Release MISSING one must still be completed --
        the fast exit cannot hide an aborted upload.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pkg", "0.1.0", [])
            self._git(repo, "checkout", "main")
            (repo / "pkg" / "installer.py").write_bytes(b"print('v1')\n")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "installer")
            self._git(repo, "tag", "-f", "-a", "v0.1.0", "-m", "v0.1.0")
            self._git(repo, "push", "origin", "main")
            self._git(repo, "push", "-f", "origin", "v0.1.0")
            self._retarget_origin_to_github(repo, origin, "m3trik/pkg")
            env = self._install_fake_gh(root, "{}", slug="m3trik/pkg")
            bin_dir = root / "_bin"
            (bin_dir / "release_exists").write_text("1", encoding="ascii")
            pypi_log = root / "pypi_calls.log"
            body = (
                "$RELEASE_ASSETS = @{ 'pkg' = @('pkg/installer.py') }\n"
                # An offline PyPI that records being asked, and lists the version.
                "function Get-PypiVersions {\n"
                "    param($ProjectName)\n"
                f"    Add-Content -LiteralPath '{pypi_log}' -Value $ProjectName\n"
                "    return @('0.1.0')\n"
                "}\n"
                f"$verdict = Invoke-FinalizePhase 'pkg' '{repo}' @{{}}\n"
                '"FINALIZE=$verdict"\n'
            )

            (bin_dir / "release_assets.json").write_text(
                '{"assets":[{"name":"installer.py"}]}', encoding="ascii"
            )
            complete = self._run_push_functions(root, body, env=env)
            out = complete.stdout + complete.stderr
            self.assertIn("FINALIZE=noop", out)
            self.assertFalse(
                pypi_log.exists(), f"the fast exit still read PyPI:\n{out}"
            )
            views = [
                c for c in self._gh_calls(root).splitlines() if c.startswith("release")
            ]
            self.assertEqual(len(views), 1, f"{views}\n{out}")
            self.assertIn("--json assets", views[0])

            # The same Release without the asset: an aborted upload to complete.
            (bin_dir / "gh_calls.log").unlink()
            (bin_dir / "release_assets.json").write_text(
                '{"assets":[]}', encoding="ascii"
            )
            partial = self._run_push_functions(root, body, env=env)
            out = partial.stdout + partial.stderr
            self.assertIn("FINALIZE=finalized", out)
            self.assertTrue((bin_dir / "uploads" / "installer.py").exists(), out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_receipt_survives_a_generated_doc_only_commit(self):
        """The receipt hash covers the SOURCE tree: generated parity docs are
        excluded, so a refresh (Prepare's) cannot void a receipt for code that
        has not moved -- while a source edit still does."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._git(repo, "checkout", "dev")
            base = self._push_cmd(root, "-Packages", "pythontk")

            recorded = self._run(
                base + ["-RecordReceipt", "review,tests"], cwd=root, timeout=120
            )
            self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)

            def shown():
                r = self._run(base + ["-ShowReceipts"], cwd=root, timeout=120)
                return r.stdout + r.stderr

            self.assertIn("review=VALID", shown())

            (repo / "docs").mkdir(exist_ok=True)
            (repo / "docs" / "PARITY_AUDIT.md").write_text("# regenerated\n", encoding="utf-8")
            (repo / "docs" / "PARITY_SURFACE.md").write_text("# regenerated\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "chore: refresh parity docs")
            self.assertIn(
                "review=VALID", shown(), "a generated-doc-only commit voided the receipt"
            )

            (repo / "pythontk" / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self.assertIn(
                "no receipts for current tree",
                shown(),
                "a source edit did NOT void the receipt",
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_workflow_change_merges_but_does_not_release(self):
        """A `.github/**`-only delta MUST reach main (workflows only take effect
        there) but ships nothing: no version, no tag, summary `merged`."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._git(repo, "checkout", "dev")
            wf = repo / ".github" / "workflows"
            wf.mkdir(parents=True)
            (wf / "tests.yml").write_text(
                "name: Tests\non: [pull_request]\n", encoding="utf-8"
            )
            # tests/ and docs/ (other than the wheel's readme) never ship either.
            (repo / "tests").mkdir()
            (repo / "tests" / "test_x.py").write_text(
                "def test_x():\n    pass\n", encoding="utf-8"
            )
            (repo / "docs").mkdir()
            (repo / "docs" / "GUIDE.md").write_text("# guide\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "ci: add tests workflow, a test, a doc")
            self._git(repo, "push", "origin", "dev")

            result = self._run(
                self._release_cmd(root, "pythontk"), cwd=root, timeout=180
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Delta: must-reach-main", out)
            self.assertIn("Merged to main (no version", out)
            tree = self._git(origin, "ls-tree", "-r", "--name-only", "main").stdout
            self.assertIn(".github/workflows/tests.yml", tree, out)
            main_init = self._git(origin, "show", "main:pythontk/__init__.py").stdout
            self.assertIn('__version__ = "0.1.0"', main_init, out)
            self.assertNotIn("v0.1.1", self._git(origin, "tag", "--list").stdout)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_prepare_rekeys_receipts_after_its_own_commit(self):
        """The Release commit changes the source hash (version line, pins) --
        push.ps1 carries the receipts across its own mechanical edit, so a
        re-run after an abort passes the gate without re-recording."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._retarget_origin_to_github(repo, origin, "m3trik/pythontk")
            self._git(repo, "checkout", "dev")
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature")
            self._git(repo, "push", "origin", "dev")
            base = self._push_cmd(root, "-Packages", "pythontk")
            recorded = self._run(
                base + ["-RecordReceipt", "review,tests"], cwd=root, timeout=120
            )
            self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)

            # Abort AFTER the Release commit: PR creation fails.
            env = self._install_fake_gh(root, "{}")
            (root / "_bin" / "pr_create_fails").write_text("1", encoding="ascii")
            gated = self._push_cmd(
                root,
                "-Packages",
                "pythontk",
                "-Strict",
                "-Merge",
                "-SkipBuild",
                "-SkipWorkflowWait",
                "-SkipPypiCheck",
                "-UsePR",
                "-PRGateTimeoutSeconds",
                "0",
            )
            first = self._run(gated, cwd=root, timeout=240, env=env)
            out = first.stdout + first.stderr
            self.assertNotEqual(first.returncode, 0, out)
            self.assertIn("Committed 'Release 0.1.1'", out)
            self.assertIn("Failed to create PR", out)

            # Re-run: the tree now carries push.ps1's own Release commit. The gate
            # must accept it without a fresh -RecordReceipt.
            (root / "_bin" / "pr_create_fails").unlink()
            second = self._run(gated, cwd=root, timeout=240, env=env)
            out2 = second.stdout + second.stderr
            self.assertNotIn("No review receipt for the current tree", out2)
            self.assertIn("Review receipt valid", out2)
            self.assertIn("dev already carries Release 0.1.1", out2)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_package_with_a_local_status_owes_a_review_and_no_tests_receipt(self):
        """unitytk's suite evidence is the ``unity`` run push.ps1 makes on its pushed
        release head ($LOCAL_STATUSES), so the gate asks it for a review alone."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _origin = self._init_dummy_repo(root, "unitytk", "0.1.0", ["pythontk>=0.1.0"])
            self._git(repo, "checkout", "dev")
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature")
            self._git(repo, "push", "origin", "dev")
            r = self._run(
                self._push_cmd(
                    root, "-Packages", "unitytk", "-Strict", "-Merge", "-SkipPypiCheck", "-GateReport"
                ),
                cwd=root,
                timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            rows = json.loads(r.stdout.strip().splitlines()[-1])
            if isinstance(rows, dict):  # one row: ConvertTo-Json unwraps it
                rows = [rows]
            self.assertEqual(
                [(x["package"], x["class"], x["missing"]) for x in rows],
                [("unitytk", "artifact", ["review"])],
            )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_pythontk_release_carries_extapps_and_unitytk_last(self):
        """extapps pins pythontk and uitk, unitytk pythontk ($REQUIRED_PINS), so a
        -Strict run of pythontk includes both, transitively with the rest, in the
        cascade's order: extapps after uitk, unitytk last."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._init_dummy_repo(root, "uitk", "0.1.0", ["pythontk>=0.1.0"])
            self._init_dummy_repo(root, "extapps", "0.1.0", ["pythontk>=0.1.0", "uitk>=0.1.0"])
            self._init_dummy_repo(root, "unitytk", "0.1.0", ["pythontk>=0.1.0"])
            r = self._run(
                self._push_cmd(root, "-Packages", "pythontk", "-Strict", "-DryRun", "-SkipPypiCheck"),
                cwd=root,
                timeout=300,
            )
            out = r.stdout + r.stderr
            included = [line for line in out.splitlines() if "Auto-including downstream dependencies" in line]
            self.assertEqual(len(included), 1, out)
            self.assertIn("extapps", included[0])
            self.assertIn("unitytk", included[0])
            processed = re.findall(r"^Processing (\w+)\.\.\.", out, re.M)
            self.assertEqual(processed, ["pythontk", "uitk", "extapps", "unitytk"], out)

    def _local_status_repo(self, root: Path, posted: str, command: str):
        """A pushed unitytk dev head with a github.com origin, a `gh` whose
        ``api`` answers *posted* (the commit's combined status) from status.json,
        and a body that runs Confirm-LocalStatus with *command* as the package's
        status run (a Python script in _bin). Returns (repo, env, body)."""
        repo, origin = self._init_dummy_repo(root, "unitytk", "0.1.0", ["pythontk>=0.1.0"])
        self._retarget_origin_to_github(repo, origin, "m3trik/unitytk")
        self._git(repo, "push", "origin", "dev")
        bin_dir = root / "_bin"
        bin_dir.mkdir(exist_ok=True)
        (bin_dir / "gh.cmd").write_bytes(
            "\r\n".join(
                [
                    "@echo off",
                    'set "HERE=%~dp0"',
                    'echo %*>>"%HERE%gh_calls.log"',
                    'if "%1"=="api" (',
                    '  type "%HERE%status.json"',
                    "  exit /b 0",
                    ")",
                    "exit /b 1",
                    "",
                ]
            ).encode("ascii")
        )
        (bin_dir / "status.json").write_text(posted, encoding="ascii")
        (bin_dir / "suite.py").write_text(command, encoding="utf-8")
        env = os.environ.copy()
        env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
        body = (
            f"$PYTHON = '{sys.executable}'\n"
            "$LOCAL_STATUSES = @{ 'unitytk' = @{ Context = 'unity'; "
            f"Command = @('{bin_dir / 'suite.py'}') }} }}\n"
            f"$ok = Confirm-LocalStatus 'unitytk' '{repo}'\n"
            'Write-Output "CONFIRMED=$ok|"\n'
        )
        return repo, env, body

    #: The suite stand-in: records that it ran, then posts (or not) by rewriting
    #: the status the fake gh answers with.
    _SUITE = (
        "import pathlib, sys\n"
        "here = pathlib.Path(sys.argv[0]).parent\n"
        "(here / 'ran').write_text('1')\n"
        "{post}"
        "sys.exit({code})\n"
    )
    _POSTED = '{"statuses":[{"context":"unity","state":"success"}]}'

    @unittest.skipUnless(os.name == "nt", "the gh stand-in is a .cmd")
    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_head_carrying_the_local_status_is_not_run_again(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _repo, env, body = self._local_status_repo(
                root, self._POSTED, self._SUITE.format(post="", code=1)
            )
            result = self._run_push_functions(root, body, env=env)
            out = result.stdout + result.stderr
            self.assertIn("CONFIRMED=True|", result.stdout, out)
            self.assertFalse((root / "_bin" / "ran").exists(), out)

    @unittest.skipUnless(os.name == "nt", "the gh stand-in is a .cmd")
    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_missing_local_status_is_run_on_the_pushed_head(self):
        """Absent, the package's run goes on the head; it passes only when the
        run passed AND the status is then on the head."""
        post = (
            "(here / 'status.json').write_text("
            + repr(self._POSTED)
            + ")\n"
        )
        cases = [
            ("posted", post, 0, "CONFIRMED=True|"),
            ("failed", "", 1, "CONFIRMED=False|"),
            # A run that exits 0 and posts nothing (no gh sign-in) is no pass.
            ("silent", "", 0, "CONFIRMED=False|"),
        ]
        for name, posts, code, want in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                _repo, env, body = self._local_status_repo(
                    root, '{"statuses":[]}', self._SUITE.format(post=posts, code=code)
                )
                result = self._run_push_functions(root, body, env=env)
                out = result.stdout + result.stderr
                self.assertTrue((root / "_bin" / "ran").exists(), out)
                self.assertIn(want, result.stdout, out)
                if want.endswith("False|"):
                    self.assertIn("run did not pass", out)

    @unittest.skipUnless(os.name == "nt", "the gh stand-in is a .cmd")
    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_an_unpushed_head_is_never_run_for_its_status(self):
        """GitHub takes a status only on a commit it holds: a head ahead of
        origin/dev is refused before the run."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, env, body = self._local_status_repo(
                root, '{"statuses":[]}', self._SUITE.format(post="", code=0)
            )
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "unpushed")
            result = self._run_push_functions(root, body, env=env)
            out = result.stdout + result.stderr
            self.assertIn("CONFIRMED=False|", result.stdout, out)
            self.assertIn("is not origin/dev", out)
            self.assertFalse((root / "_bin" / "ran").exists(), out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_gate_report_is_the_gates_verdict_as_data_and_mutates_nothing(self):
        """-GateReport prints Get-GateVerdict per package as one JSON line: what the
        release runner reads instead of restating which deltas owe a receipt."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._git(repo, "checkout", "dev")
            report = self._push_cmd(
                root, "-Packages", "pythontk", "-Strict", "-Merge", "-SkipPypiCheck", "-GateReport"
            )

            def rows():
                r = self._run(report, cwd=root, timeout=120)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                return json.loads(r.stdout.strip().splitlines()[-1])

            def head():
                return self._git(repo, "rev-parse", "HEAD").stdout.strip()

            self.assertEqual(
                [(x["package"], x["exempt"], x["missing"]) for x in rows()],
                [("pythontk", "has nothing to release", [])],
            )

            (repo / "tests").mkdir()
            (repo / "tests" / "test_x.py").write_text("", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "a test")
            self._git(repo, "push", "origin", "dev")
            (row,) = rows()
            self.assertEqual((row["class"], row["exempt"], row["missing"]), ("must-reach-main", "delta is must-reach-main", []))

            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature")
            self._git(repo, "push", "origin", "dev")
            before = head()
            (row,) = rows()
            self.assertEqual((row["class"], row["exempt"], row["missing"]), ("artifact", None, ["review", "tests"]))
            self.assertEqual(row["sha"], before)

            recorded = self._run(
                self._push_cmd(root, "-RecordReceipt", "tests", "-Packages", "pythontk"), cwd=root, timeout=120
            )
            self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
            (row,) = rows()
            self.assertEqual(row["missing"], ["review"])
            self.assertEqual(head(), before)
            self.assertEqual(self._git(repo, "status", "--porcelain").stdout.strip(), "")

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_skip_review_never_manufactures_a_receipt(self):
        """Re-keying carries EXISTING receipts only. A -SkipReview run that
        commits a Release and aborts must leave no receipt behind - otherwise a
        later strict run would trust a review nobody did."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._retarget_origin_to_github(repo, origin, "m3trik/pythontk")
            self._git(repo, "checkout", "dev")
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "feature")
            self._git(repo, "push", "origin", "dev")

            env = self._install_fake_gh(root, "{}")
            (root / "_bin" / "pr_create_fails").write_text("1", encoding="ascii")
            first = self._run(
                self._pr_release_cmd(root), cwd=root, timeout=240, env=env
            )
            out = first.stdout + first.stderr
            self.assertNotEqual(first.returncode, 0, out)
            self.assertIn("Committed 'Release 0.1.1'", out)

            shown = self._run(
                self._push_cmd(root, "-Packages", "pythontk", "-ShowReceipts"),
                cwd=root,
                timeout=120,
            )
            self.assertIn("no receipts for current tree", shown.stdout + shown.stderr)

            # And the strict re-run is gated: a human commit ("feature") is in the
            # range, so this is NOT a mechanical delta.
            (root / "_bin" / "pr_create_fails").unlink()
            strict = self._pr_release_cmd(root)
            strict.remove("-SkipReview")
            second = self._run(strict, cwd=root, timeout=240, env=env)
            out2 = second.stdout + second.stderr
            self.assertNotEqual(second.returncode, 0, out2)
            self.assertIn("No review receipt for the current tree", out2)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_mechanical_release_commit_is_exempt_from_the_gate(self):
        """A cascade-extra package (no code of its own, only a floor ratchet) is
        exempt from the gate before Prepare; after an abort it is ahead of main
        by ONLY push.ps1's `Release X.Y.Z` commit, and must stay exempt - without
        any receipt being invented for it."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_dummy_repo(root, "pythontk", "0.7.51", ["qtpy"])
            uitk, uitk_origin = self._init_dummy_repo(
                root, "uitk", "1.0.51", ["qtpy", "pythontk==0.0.1"]
            )
            self._retarget_origin_to_github(uitk, uitk_origin, "m3trik/uitk")

            # Strict, NO -SkipReview: uitk's delta is a pin ratchet only -> exempt.
            env = self._install_fake_gh(
                root,
                '{"mergeStateStatus":"CLEAN",'
                '"statusCheckRollup":[{"name":"test","conclusion":"SUCCESS"}]}',
                slug="m3trik/uitk",
            )
            (root / "_bin" / "pr_create_fails").write_text("1", encoding="ascii")
            cmd = self._push_cmd(
                root,
                "-Packages",
                "uitk",
                "-Strict",
                "-Merge",
                "-SkipBuild",
                "-SkipWorkflowWait",
                "-SkipPypiCheck",
                "-UsePR",
                "-PRGateTimeoutSeconds",
                "0",
            )
            first = self._run(cmd, cwd=root, timeout=240, env=env)
            out = first.stdout + first.stderr
            # Clean and not ahead of origin: the gate has nothing to judge yet.
            self.assertNotIn("No review receipt", out)
            self.assertIn("Committed 'Release 1.0.52'", out)
            self.assertIn("Failed to create PR", out)

            # Re-run: dev is ahead of main by exactly that one Release commit.
            (root / "_bin" / "pr_create_fails").unlink()
            second = self._run(cmd, cwd=root, timeout=240, env=env)
            out2 = second.stdout + second.stderr
            self.assertIn("ahead only by push.ps1's own Release commit (exempt)", out2)
            self.assertNotIn("No review receipt", out2)
            self.assertIn("PR #7 merged", out2)

    @staticmethod
    def _results(result):
        """The ``RESULT:<key>=<value>`` lines a function-level body printed."""
        return dict(
            line[len("RESULT:") :].split("=", 1)
            for line in result.stdout.splitlines()
            if line.startswith("RESULT:")
        )

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_an_edit_during_an_upstream_publish_wait_is_not_absorbed(self):
        """The gate judges every tree ONCE, before the run's minutes of publish
        waits; an edit landing in one of them must not be absorbed and shipped.

        2026-09-26 (uitk 1.5.3) and 2026-10-12 (mayatk 0.24.0): a session edited
        a package while push.ps1 sat in another package's Finalize, and the
        absorb before sync (`git add -A`) committed the work into a release no
        receipt covered. Here uitk is clean when the gate runs -- nothing to
        judge, so exempt -- and is edited while pythontk's publish is awaited.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pythontk, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            uitk, uitk_origin = self._init_dummy_repo(
                root, "uitk", "0.2.0", ["qtpy", "pythontk==0.1.0"]
            )
            self._commit_receipted_feature(root, pythontk, "pythontk")
            (root / "_pypi").mkdir()
            (root / "_pypi" / "pythontk.txt").write_text("0.1.0\n", encoding="ascii")
            (root / "_pypi" / "uitk.txt").write_text("0.2.0\n", encoding="ascii")
            # Fires on pythontk's post-merge publish probe: the upstream wait.
            (root / "_pypi" / "hook.ps1").write_text(
                f"if ((git -C '{pythontk}' log -1 --format=%s) -match '^Release ') {{\n"
                f"    Set-Content -LiteralPath '{uitk / 'uitk' / 'late.py'}' -Value 'x = 2'\n"
                "    Remove-Item -LiteralPath $PSCommandPath\n"
                "}\n",
                encoding="utf-8",
            )

            result = self._run_push_stubbed(
                root,
                "-Packages",
                "pythontk,uitk",
                "-Strict",
                "-Merge",
                "-SkipBuild",
                "-SkipWorkflowWait",
            )
            out = self._assert_late_edit_refused(
                result, uitk, uitk_origin, "uitk/late.py"
            )
            self.assertIn("Committed 'Release 0.1.1'", out)  # pythontk went through
            self.assertNotIn("Release 0.2.1", out)
            self.assertIn("No review receipt for the current tree of: uitk@", out)
            self.assertIn("uitk - Changed after the release gate passed it", out)

    def _release_with_a_generator_edit(self, root: Path, edit: str):
        """Release a receipted pythontk whose semver script also runs *edit*
        (Python, ``pkg`` = the package source dir) -- another session landing
        a change while Prepare's scripts run."""
        repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
        self._commit_receipted_feature(root, repo, "pythontk")
        scripts = root / "m3trik" / "scripts"
        scripts.mkdir(parents=True)
        (scripts / "check_api_surface.py").write_text(
            "import json, pathlib, sys\n"
            "repo = pathlib.Path(__file__).resolve().parents[2] / sys.argv[1]\n"
            "pkg = repo / sys.argv[1]\n" + edit + "\n"
            "print(json.dumps([{'package': sys.argv[1], 'bump': 'patch', 'reasons': [], "
            "'unaccounted': [], 'baseline': 'the last release (v0.1.0)'}]))\n",
            encoding="utf-8",
        )
        result = self._run(
            self._push_cmd(
                root,
                "-Packages",
                "pythontk",
                "-Strict",
                "-Merge",
                "-SkipBuild",
                "-SkipWorkflowWait",
                "-SkipPypiCheck",
            ),
            cwd=root,
            timeout=180,
        )
        return repo, origin, result

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_an_edit_during_prepare_stays_out_of_the_release(self):
        """Prepare's own scripts run between the absorb and the Release
        commit, and that commit is `git add -A` too: only push.ps1's own edits
        (the version line, the floors, the parity docs) may ride in it."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin, result = self._release_with_a_generator_edit(
                root, "(pkg / 'late.py').write_text('x = 2\\n')"
            )
            out = self._assert_late_edit_refused(
                result, repo, origin, "pythontk/late.py"
            )
            self.assertNotIn("Committed 'Release", out)
            self.assertIn("pythontk - Changed after the release gate passed it", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_an_edit_to_a_file_push_ps1_also_writes_is_still_judged(self):
        """push.ps1's own edits (the version line, the floors) must not bless
        whatever else lands in the same file: an exemption by PATH let a foreign
        line written into __init__.py while its scripts ran ride the Release
        commit to main."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin, result = self._release_with_a_generator_edit(
                root,
                "init = pkg / '__init__.py'\n"
                "init.write_text(init.read_text() + 'FOREIGN = 1\\n')",
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("changed after the release gate passed it", out)
            self.assertIn("min ago  pythontk/__init__.py", out)
            self.assertNotIn("Committed 'Release", out)
            self.assertIn("pythontk - Changed after the release gate passed it", out)
            for branch in ("dev", "main"):
                init = self._git(origin, "show", f"{branch}:pythontk/__init__.py")
                self.assertNotIn("FOREIGN", init.stdout, f"origin/{branch}\n{out}")

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_an_edit_after_the_release_commit_is_not_absorbed_as_update(self):
        """Push-DevBranch absorbs a dirty tree as "Update", and Test-Build sits
        between it and the Release commit -- how mayatk 0.24.0 shipped a test
        edit (0372d571 "Update", 23 s after `Release 0.24.0`). Here the edit
        lands during the upstream-floor PyPI check that follows the commit."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            uitk, uitk_origin = self._init_dummy_repo(
                root, "uitk", "0.2.0", ["qtpy", "pythontk==0.1.0"]
            )
            self._commit_receipted_feature(root, uitk, "uitk")
            (root / "_pypi").mkdir()
            (root / "_pypi" / "pythontk.txt").write_text("0.1.0\n", encoding="ascii")
            (root / "_pypi" / "uitk.txt").write_text("0.2.0\n", encoding="ascii")
            (root / "_pypi" / "hook.ps1").write_text(
                f"if ((git -C '{uitk}' log -1 --format=%s) -match '^Release ') {{\n"
                f"    Set-Content -LiteralPath '{uitk / 'uitk' / 'late.py'}' -Value 'x = 2'\n"
                "    Remove-Item -LiteralPath $PSCommandPath\n"
                "}\n",
                encoding="utf-8",
            )

            result = self._run_push_stubbed(
                root,
                "-Packages",
                "uitk",
                "-Strict",
                "-Merge",
                "-SkipBuild",
                "-SkipWorkflowWait",
            )
            out = self._assert_late_edit_refused(
                result, uitk, uitk_origin, "uitk/late.py"
            )
            self.assertIn("Committed 'Release 0.2.1'", out)
            self.assertNotIn("Staging uncommitted changes", out)
            self.assertIn("uitk - Changed after the release gate passed it", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_an_edit_right_after_the_release_commit_gets_no_receipt(self):
        """The receipts are carried across the Release commit onto the tree
        that commit holds -- never onto a fresh hash of the working tree, which
        an edit landing right after `git commit` would already be in. Carried
        there, the absorb before push re-judged the edit as receipted and
        shipped it as "Update"."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            self._commit_receipted_feature(root, repo, "pythontk")
            # Lands the instant push.ps1's Release commit exists.
            (repo / ".git" / "hooks" / "post-commit").write_bytes(
                b"#!/bin/sh\n"
                b'case "$(git log -1 --format=%s)" in\n'
                b"  Release*) echo 'x = 2' > pythontk/late.py; rm -f \"$0\" ;;\n"
                b"esac\n"
            )

            result = self._run(
                self._push_cmd(
                    root,
                    "-Packages",
                    "pythontk",
                    "-Strict",
                    "-Merge",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                ),
                cwd=root,
                timeout=180,
            )
            out = self._assert_late_edit_refused(
                result, repo, origin, "pythontk/late.py"
            )
            self.assertIn("Committed 'Release 0.1.1'", out)
            self.assertNotIn("Staging uncommitted changes", out)
            self.assertIn("No review receipt for the current tree of: pythontk@", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_checkout_waits_out_a_held_index_and_says_why_it_failed(self):
        """Another git process holding the index (an editor's status refresh
        right after our own commit) fails a checkout with "index.lock ... File
        exists". The lock goes within a moment, so the checkout is tried again;
        a failure is said in git's own words, which were discarded (2026-11-14:
        a release stopped at a bare "Checkout dev failed")."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            body = (
                self._PUSH_CONSTANTS + f"$repo = '{repo}'\n"
                "Push-Location $repo\n"
                "$lock = Join-Path $repo '.git\\index.lock'\n"
                # held, then released while the helper waits
                "Set-Content -LiteralPath $lock -Value ''\n"
                "function Start-Sleep { Remove-Item -LiteralPath $lock -Force }\n"
                '"RESULT:released=$(Switch-GitBranch dev)"\n'
                # held for good: every try fails, and git's words are shown
                "Set-Content -LiteralPath $lock -Value ''\n"
                "function Start-Sleep { }\n"
                '"RESULT:held=$(Switch-GitBranch dev -Tries 2)"\n'
                "Remove-Item -LiteralPath $lock -Force\n"
                # no lock involved: no second try, git's reason shown
                '"RESULT:missing=$(Switch-GitBranch no-such-branch)"\n'
                "Pop-Location\n"
            )
            result = self._run_push_functions(root, body)
            out = result.stdout + result.stderr
            self.assertEqual(
                self._results(result),
                {"released": "True", "held": "False", "missing": "False"},
                out,
            )
            self.assertIn("index.lock", out)
            self.assertIn("no-such-branch", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_moved_tree_is_judged_again_by_the_gate(self):
        """Assert-GatedTree re-applies the gate's own rule, not a stricter one:
        a tree that moved stays committable while the gate would still pass it
        (an exempt delta, or receipts recorded for the NEW tree), and an
        unreceipted artifact refuses."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            body = (
                self._PUSH_CONSTANTS + f"$RECEIPTS_PATH = '{root / 'receipts.json'}'\n"
                f"$repo = '{repo}'\n"
                "$GATED_TREES['pythontk'] = Get-TreeHash $repo\n"
                '"RESULT:unchanged=$(Assert-GatedTree pythontk $repo $null)"\n'
                "New-Item -ItemType Directory -Force (Join-Path $repo 'tests') | Out-Null\n"
                "Set-Content -LiteralPath (Join-Path $repo 'tests\\test_new.py') -Value 'x = 1'\n"
                '"RESULT:exempt=$(Assert-GatedTree pythontk $repo $null)"\n'
                "Set-Content -LiteralPath (Join-Path $repo 'pythontk\\late.py') -Value 'x = 2'\n"
                '"RESULT:unreceipted=$(Assert-GatedTree pythontk $repo $null)"\n'
                "Write-ReceiptEntry pythontk $repo @('review', 'tests') | Out-Null\n"
                '"RESULT:receipted=$(Assert-GatedTree pythontk $repo $null)"\n'
            )
            result = self._run_push_functions(root, body)
            out = result.stdout + result.stderr
            expected = {
                "unchanged": "True",
                "exempt": "True",
                "unreceipted": "False",
                "receipted": "True",
            }
            self.assertEqual(self._results(result), expected, out)
            self.assertIn("delta is must-reach-main (exempt)", out)
            self.assertIn("min ago  pythontk/late.py", out)
            self.assertEqual(out.count("changed after the gate ran"), 2, out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_an_unhashable_tree_fails_closed_and_says_why(self):
        """A `git add` that cannot read a file (one a sync client holds) must
        not hash as the EMPTY tree: a receipt recorded for that hash would
        cover nothing, and the gate's re-check would report every file as
        deleted. No hash, no receipt, no commit -- and the reason, named."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            body = (
                self._PUSH_CONSTANTS + f"$RECEIPTS_PATH = '{root / 'receipts.json'}'\n"
                f"$repo = '{repo}'\n"
                "$GATED_TREES['pythontk'] = Get-TreeHash $repo\n"
                "$held = Join-Path $repo 'pythontk\\__init__.py'\n"
                "$lock = [IO.File]::Open($held, 'Open', 'Read', 'None')\n"
                "try {\n"
                '    "RESULT:hash=[$(Get-TreeHash $repo)]"\n'
                "    $key = Write-ReceiptEntry pythontk $repo @('review', 'tests')\n"
                '    "RESULT:recorded=[$key]"\n'
                '    "RESULT:assert=$(Assert-GatedTree pythontk $repo $null)"\n'
                "} finally { $lock.Close() }\n"
                "\"RESULT:keys=[$(@((Read-Receipts).Keys) -join ',')]\"\n"
            )
            result = self._run_push_functions(root, body)
            out = result.stdout + result.stderr
            expected = {
                "hash": "[]",
                "recorded": "[]",
                "assert": "False",
                "keys": "[]",
            }
            self.assertEqual(self._results(result), expected, out)
            self.assertIn("Cannot hash the source tree", out)
            self.assertIn("Permission denied", out)  # git's own reason
            self.assertNotIn("deleted  ", out)

    def test_a_local_version_already_on_the_index_is_stepped_past(self):
        """`__version__` above the run's published map is a deliberate bump
        only while the index lacks it. Once it is there -- it reached PyPI
        after the map was read -- the release steps past it; stepping from the
        stale map lands back ON it, merging code PyPI's copy lacks."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "pythontk"
            (repo / "pythontk").mkdir(parents=True)
            (repo / "pythontk" / "__init__.py").write_text(
                '__version__ = "0.1.1"\n', encoding="utf-8"
            )
            body = (
                "$SkipPypiCheck = $false\n"
                "function Test-PypiHasVersion { param($Name, $Version) $global:onIndex }\n"
                f"$repo = '{repo}'\n"
                "$global:onIndex = $true\n"
                "\"RESULT:on_index=$(Resolve-ReleaseVersion pythontk $repo @{ pythontk = '0.1.0' })\"\n"
                "$global:onIndex = $false\n"
                "\"RESULT:hand_bump=$(Resolve-ReleaseVersion pythontk $repo @{ pythontk = '0.1.0' })\"\n"
            )
            result = self._run_push_functions(root, body)
            out = result.stdout + result.stderr
            expected = {"on_index": "0.1.2", "hand_bump": "0.1.1"}
            self.assertEqual(self._results(result), expected, out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_one_fresh_file_still_raises_the_concurrent_writer_banner(self):
        """Windows PowerShell 5.1 gives a lone PSCustomObject no `.Count`, so a
        one-file answer from Get-RecentlyModifiedFiles read as zero and the
        "another session may be editing" banner never showed for it."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")
            result = self._run(
                self._push_cmd(
                    root,
                    "-Packages",
                    "pythontk",
                    "-Strict",
                    "-Merge",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                ),
                cwd=root,
                timeout=120,
            )
            out = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, out)
            self.assertIn("No review receipt for the current tree", out)
            self.assertIn("Another session may be editing these trees RIGHT NOW", out)
            self.assertIn("1 file(s) changed in the last 15 min", out)
            self.assertIn("min ago  feature.py", out)

    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_floor_ratchet_releases_through_every_gated_tree_check(self):
        """A clean dependent the gate exempts, whose floor must ratchet, gets
        push.ps1's own version and floor edits past all three checks with the
        gate on: they move the pinned tree, they are not a concurrent edit."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pythontk, _ = self._init_dummy_repo(root, "pythontk", "0.1.0", ["qtpy"])
            _, uitk_origin = self._init_dummy_repo(
                root, "uitk", "0.2.0", ["qtpy", "pythontk==0.1.0"]
            )
            self._commit_receipted_feature(root, pythontk, "pythontk")

            result = self._run(
                self._push_cmd(
                    root,
                    "-Packages",
                    "pythontk",
                    "-Strict",
                    "-Merge",
                    "-SkipBuild",
                    "-SkipWorkflowWait",
                    "-SkipPypiCheck",
                ),
                cwd=root,
                timeout=240,
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertNotIn("changed after", out)
            self.assertIn("Committed 'Release 0.2.1'", out)
            self.assertIn("uitk - Released", out)
            toml = self._git(uitk_origin, "show", "main:pyproject.toml").stdout
            self.assertIn('"pythontk>=0.1.1"', toml, out)
            init = self._git(uitk_origin, "show", "main:uitk/__init__.py").stdout
            self.assertIn('__version__ = "0.2.1"', init, out)

    @unittest.skipUnless(os.name == "nt", "the stub workflow runs from gh.cmd")
    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_failed_publish_is_finished_by_merging_the_fix_on_dev(self):
        """A merged release whose publish CONCLUDES red finishes on a re-run
        once dev carries the fix.

        uitk 1.7.2 (2026-10-12): publish.yml failed on a test that fails only on
        the runner; the fixed test sat on dev, and every re-run stopped in the
        entry Finalize, before Prepare could merge it -- recovered by a
        hand-made PR. The fix here is test-only, so it merges WITHOUT a version
        and, publish.yml being paths-filtered, triggers no run: the exit
        Finalize must dispatch one on the new head.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo, origin, failing_head, env = self._failed_release_on_main(
                root, "tests/test_runner_only.py"
            )
            self._install_stub_workflow(root, origin, failing_head)

            result = self._run_push_stubbed(
                root,
                "-Packages",
                "pythontk",
                "-Strict",
                "-Merge",
                "-SkipBuild",
                env=env,
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("Workflow concluded with 'failure'", out)  # entry failed
            self.assertIn("dev holds a delta origin/main lacks (must-reach-main)", out)
            self.assertIn("Tagged v0.1.1", out)
            self.assertIn("GitHub Release v0.1.1 created", out)
            self.assertIn("pythontk - Released", out)
            tree = self._git(origin, "ls-tree", "-r", "--name-only", "main").stdout
            self.assertIn("tests/test_runner_only.py", tree, out)
            main_init = self._git(origin, "show", "main:pythontk/__init__.py").stdout
            self.assertIn('__version__ = "0.1.1"', main_init, out)  # no version step
            self.assertIn("v0.1.1", self._git(origin, "tag", "--list").stdout)
            # One re-dispatch of the failed head, one dispatch of the fixed head.
            self.assertEqual(self._gh_calls(root).count("workflow run"), 2, out)

    def _assert_not_merged_over(self, result, origin: Path, failing_head: str):
        """The run stopped in the entry Finalize and merged nothing."""
        out = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, out)
        self.assertIn("could not be finalized - aborting", out)
        self.assertNotIn("origin/main lacks", out)
        main = self._git(origin, "rev-parse", "main").stdout.strip()
        self.assertEqual(main, failing_head, out)
        return out

    @unittest.skipUnless(os.name == "nt", "the stub workflow runs from gh.cmd")
    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_publish_that_never_finishes_is_not_merged_over(self):
        """Only a CONCLUDED red run is a verdict on the merged head. A wait that
        ran out is not: that run may still publish 0.1.1, and a fix merged on
        top would ship as 0.1.1 with code PyPI's 0.1.1 lacks. The run stops."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _, origin, failing_head, env = self._failed_release_on_main(
                root, "pythontk/fix.py"
            )
            self._install_stub_workflow(root, origin, failing_head, mode="hang")

            result = self._run_push_stubbed(
                root,
                "-Packages",
                "pythontk",
                "-Strict",
                "-Merge",
                "-SkipReview",
                "-SkipBuild",
                "-WorkflowTimeoutSeconds",
                "60",
                env=env,
            )
            out = self._assert_not_merged_over(result, origin, failing_head)
            self.assertIn("Timeout waiting for workflow", out)

    @unittest.skipUnless(os.name == "nt", "the stub workflow runs from gh.cmd")
    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_re_dispatch_that_never_appears_is_not_a_failed_publish(self):
        """After a red run push.ps1 re-dispatches publish.yml once. Until that
        run is LISTED, the newest completed run is still the old failure; a
        verdict read from it after a fixed grace called a run that may still be
        queued -- and may still publish 0.1.1 -- failed, and a recovery merged
        the fix under 0.1.1. Unlisted to the end is a timeout."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _, origin, failing_head, env = self._failed_release_on_main(
                root, "pythontk/fix.py"
            )
            self._install_stub_workflow(root, origin, failing_head, mode="lost")

            result = self._run_push_stubbed(
                root,
                "-Packages",
                "pythontk",
                "-Strict",
                "-Merge",
                "-SkipReview",
                "-SkipBuild",
                "-WorkflowTimeoutSeconds",
                "300",
                env=env,
            )
            out = self._assert_not_merged_over(result, origin, failing_head)
            self.assertIn("re-dispatching publish.yml once", out)
            self.assertIn("Timeout waiting for workflow", out)

    @unittest.skipUnless(os.name == "nt", "the stub workflow runs from gh.cmd")
    @unittest.skipUnless(_have_git.__func__(), "git is required")
    def test_a_publish_that_failed_after_uploading_is_tagged_not_merged_over(self):
        """A run can upload and then fail a later step: the index, not the
        run's color, says whether 0.1.1 is published. It is, so 0.1.1 is
        tagged where it was built, and dev's code fix ships as 0.1.2 -- not
        merged under a 0.1.1 that PyPI already holds without it."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _, origin, failing_head, env = self._failed_release_on_main(
                root, "pythontk/fix.py"
            )
            self._install_stub_workflow(root, origin, failing_head, mode="uploads")

            result = self._run_push_stubbed(
                root,
                "-Packages",
                "pythontk",
                "-Strict",
                "-Merge",
                "-SkipReview",
                "-SkipBuild",
                env=env,
            )
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertIn("pythontk==0.1.1 is on PyPI despite", out)
            self.assertNotIn("origin/main lacks", out)
            tagged = self._git(origin, "rev-parse", "v0.1.1^{commit}").stdout.strip()
            self.assertEqual(tagged, failing_head, out)
            self.assertIn("Tagged v0.1.2", out)
            main_init = self._git(origin, "show", "main:pythontk/__init__.py").stdout
            self.assertIn('__version__ = "0.1.2"', main_init, out)

    def test_zero_poll_interval_is_refused_at_bind_time(self):
        """A 0 poll interval must be rejected, never accepted into a spin loop.

        `$elapsed += $PRGatePollSeconds` is the ONLY clock in Test-PRReleaseGate's
        check-run wait, so `-PRGatePollSeconds 0` re-probed `gh pr view` forever
        instead of ever reaching the "ZERO check runs" refusal. Wait-ForWorkflow
        advances on -WorkflowPollSeconds the same way. Both must fail at parameter
        binding, before the script touches a single repo.
        """
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for flag in ("-PRGatePollSeconds", "-WorkflowPollSeconds"):
                with self.subTest(flag=flag):
                    r = self._run(
                        self._push_cmd(
                            root, flag, "0", "-Packages", "pythontk", "-DryRun"
                        ),
                        cwd=root,
                        timeout=120,
                    )
                    out = r.stdout + r.stderr
                    self.assertNotEqual(r.returncode, 0, out)
                    self.assertIn(flag.lstrip("-"), out)
                    self.assertNotIn("[DRY RUN MODE]", out)


class TestPushDevBranchWithoutADevBranch(unittest.TestCase):
    """``Push-DevBranch`` must push a package that has no ``dev`` branch.

    Not every ecosystem-set package uses the dev->main flow: extapps ships
    straight off ``main``. ``Sync-DevWithRemote`` already no-ops for those, but
    ``Push-DevBranch`` checked out ``dev`` unconditionally and reported a bare
    "Checkout dev failed" for a branch that does not exist -- leaving the repo
    committed-but-unpushed and the run's summary blaming the network.
    """

    @staticmethod
    def _have_git() -> bool:
        try:
            return (
                subprocess.run(["git", "--version"], capture_output=True).returncode
                == 0
            )
        except FileNotFoundError:
            return False

    def _git(self, cwd: Path, *args):
        r = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {r.stdout}{r.stderr}")
        return r

    def test_main_only_repo_is_pushed_not_refused(self):
        if not self._have_git():
            self.skipTest("git not available")
        pwsh = shutil.which("powershell") or shutil.which("pwsh")
        if not pwsh:
            self.skipTest("no PowerShell host available")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            origin = root / "origin.git"
            origin.mkdir()
            self._git(origin, "init", "--bare", "--initial-branch=main")

            repo = root / "extappsish"
            repo.mkdir()
            self._git(repo, "init", "--initial-branch=main")
            self._git(repo, "config", "user.email", "ci@example.com")
            self._git(repo, "config", "user.name", "CI")
            (repo / "CHANGELOG.md").write_text("base\n", encoding="utf-8")
            self._git(repo, "add", "-A")
            self._git(repo, "commit", "-m", "base")
            self._git(repo, "remote", "add", "origin", str(origin))
            self._git(repo, "push", "-u", "origin", "main")

            # An uncommitted edit left behind.
            (repo / "CHANGELOG.md").write_text("refreshed\n", encoding="utf-8")

            common = M3TRIK_DIR / "common.ps1"
            script = (
                f". '{common}'; "
                f"if (Push-DevBranch '{repo}') {{ 'PUSH-OK' }} else {{ 'PUSH-FAILED' }}"
            )
            r = subprocess.run(
                [pwsh, "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                text=True,
                timeout=180,
            )
            out = r.stdout + r.stderr
            self.assertIn("PUSH-OK", out, out)

            # The edit actually reached the remote, on the branch the repo uses.
            landed = subprocess.run(
                ["git", "show", "main:CHANGELOG.md"],
                cwd=str(origin),
                capture_output=True,
                text=True,
            )
            self.assertEqual(landed.stdout.strip(), "refreshed", out)


class TestPackageStructure(unittest.TestCase):
    """Tests that packages have required structure for publishing"""

    def test_packages_have_init(self):
        """All packages should have __init__.py with __version__"""
        for pkg in PACKAGES:
            init_file = ROOT / pkg / pkg / "__init__.py"
            self.assertTrue(init_file.exists(), f"{pkg}/__init__.py not found")

            content = init_file.read_text(encoding="utf-8")
            self.assertIn("__version__", content, f"{pkg} missing __version__")

    def test_packages_have_pyproject(self):
        """All packages should have pyproject.toml"""
        for pkg in PACKAGES:
            pyproject_file = ROOT / pkg / "pyproject.toml"
            self.assertTrue(pyproject_file.exists(), f"{pkg}/pyproject.toml not found")

    def test_versions_are_valid_semver(self):
        """All package versions should be valid semantic versions"""
        semver_pattern = r"^\d+\.\d+\.\d+$"

        for pkg in PACKAGES:
            init_file = ROOT / pkg / pkg / "__init__.py"
            content = init_file.read_text(encoding="utf-8")
            version = version_in(content)
            self.assertIsNotNone(version, f"{pkg} missing __version__")

            self.assertRegex(
                version,
                semver_pattern,
                f"{pkg} version '{version}' is not valid semver (X.Y.Z)",
            )


class TestPyprojectPins(unittest.TestCase):
    """Validate internal pyproject.toml pins remain installable.

    Internal deps are pinned as `"pkg>=X.Y.Z"` entries in each package's
    `dependencies` list — the same format push.ps1's
    Sync-PyProjectDepsToLocalVersions reads/writes. A regression here can
    break installs.
    """

    def _read_pins(self, pkg: str) -> dict:
        import re

        toml_file = ROOT / pkg / "pyproject.toml"
        content = toml_file.read_text(encoding="utf-8")
        return dict(re.findall(r'"([A-Za-z0-9_.-]+)>=([0-9.]+)"', content))

    def _workspace_versions(self, pkg: str) -> set:
        """Every ``__version__`` the workspace holds for *pkg*.

        The working tree and ``origin/dev`` both count: the release bot bumps
        the branch, so a downstream's freshly synced pin can name a version
        that exists only there until the upload lands.

        Returns:
            set: version strings; empty when the package or ref is unreadable.
        """
        import subprocess as sp

        found = set()
        init = ROOT / pkg / pkg / "__init__.py"
        sources = []
        if init.is_file():
            sources.append(init.read_text(encoding="utf-8", errors="replace"))
        try:
            r = sp.run(
                ["git", "-C", str(ROOT / pkg), "show", f"origin/dev:{pkg}/__init__.py"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if r.returncode == 0:
                sources.append(r.stdout)
        except Exception:  # noqa: BLE001 - absent git/ref is simply no candidate
            pass

        for text in sources:
            version = version_in(text)
            if version:
                found.add(version)
        return found

    def test_internal_pins_present(self):
        expectations = {
            "uitk": ["pythontk"],
            "extapps": ["pythontk", "uitk"],
            "mayatk": ["pythontk", "uitk"],
            "blendertk": ["pythontk", "uitk"],
            "tentacle": ["pythontk", "uitk", "mayatk", "blendertk"],
            "unitytk": ["pythontk"],
        }

        for pkg, deps in expectations.items():
            pins = self._read_pins(pkg)
            for dep in deps:
                self.assertIn(dep, pins, f"{pkg} missing pin for {dep}")

    def test_pinned_versions_exist_on_pypi(self):
        """Ensure pinned internal versions are installable.

        A pin that is not on PyPI *yet* but names a version the workspace holds
        (working tree or ``origin/dev``) is this cascade's own in-flight state:
        push.ps1 writes each pin from the sibling's local version and publishes
        upstream-first, so the gap closes on upload. Failing on it would red the
        suite for the length of every release -- including the run that records
        the ``tests`` receipt. A pin naming a version nobody has is still a
        failure, because that one can never resolve.

        Skips if pip cannot query indexes (offline environments).
        """

        pinned = []
        for pkg in ["uitk", "extapps", "mayatk", "blendertk", "tentacle", "unitytk"]:
            pins = self._read_pins(pkg)
            for dep in ["pythontk", "uitk", "mayatk", "blendertk"]:
                if dep in pins:
                    pinned.append((dep, pins[dep]))

        for dep, ver in pinned:
            try:
                r = subprocess.run(
                    [sys.executable, "-m", "pip", "index", "versions", dep],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except Exception:
                self.skipTest("pip index versions unavailable")

            if r.returncode != 0:
                self.skipTest("pip index versions failed (offline?)")

            out = r.stdout + r.stderr
            if ver in out:
                continue

            pending = self._workspace_versions(dep)
            self.assertIn(
                ver,
                pending,
                f"{dep} pinned version {ver} is not on PyPI and is not a version "
                f"this workspace holds ({sorted(pending) or 'none found'}) -- "
                f"nothing can satisfy that pin",
            )
            print(
                f"  [pending publish] {dep}>={ver} not yet on PyPI; the workspace "
                f"holds it, so the cascade is expected to upload it"
            )


class TestGitHubWorkflows(unittest.TestCase):
    """Tests that GitHub workflow files are properly configured"""

    def test_workflows_exist(self):
        """All packages should have publish workflow"""
        for pkg in PACKAGES:
            workflow = ROOT / pkg / ".github" / "workflows" / "publish.yml"
            self.assertTrue(workflow.exists(), f"{pkg} missing publish.yml workflow")

    def test_workflows_have_push_trigger(self):
        """Workflows should have push trigger"""
        for pkg in PACKAGES:
            workflow = ROOT / pkg / ".github" / "workflows" / "publish.yml"
            content = workflow.read_text(encoding="utf-8")
            self.assertIn("push:", content, f"{pkg} workflow missing push trigger")

    def test_workflows_reference_secrets(self):
        """Workflows should use PYPI_TOKEN and REPO_DISPATCH_TOKEN"""
        for pkg in PACKAGES:
            workflow = ROOT / pkg / ".github" / "workflows" / "publish.yml"
            content = workflow.read_text(encoding="utf-8")

            self.assertIn("PYPI_TOKEN", content, f"{pkg} workflow missing PYPI_TOKEN")
            self.assertIn(
                "REPO_DISPATCH_TOKEN",
                content,
                f"{pkg} workflow missing REPO_DISPATCH_TOKEN",
            )

    def test_workflows_do_not_bump_dev_after_publish(self):
        """No publish.yml dispatches `bump_dev`, and no bump-dev.yml exists.

        The post-publish placeholder bump was retired 2026-08-23: push.ps1 now
        steps the release version from what is PUBLISHED, so a placeholder on
        dev was dead weight -- and the reason every release burned 2-3 version
        numbers. Invariant after a release: dev == main.
        """
        for pkg in PACKAGES:
            workflows = ROOT / pkg / ".github" / "workflows"
            content = (workflows / "publish.yml").read_text(encoding="utf-8")
            self.assertNotIn(
                "bump_dev", content, f"{pkg} publish.yml still dispatches bump_dev"
            )
            self.assertNotIn("Trigger dev bump", content, pkg)
            self.assertFalse(
                (workflows / "bump-dev.yml").exists(), f"{pkg} still ships bump-dev.yml"
            )


class TestAbsorbCommitIsNamed(unittest.TestCase):
    """The pre-sync absorb-commit carries the CHANGELOG headline, not "Update".

    ``Sync-DevWithOrigin`` folds the whole working tree into ONE commit so the
    rebase does not refuse on a dirty tree, and named it from -CommitMessage,
    whose default is "Update". Measured on the 2026-09-20 release: every cascade
    package's multi-day delta reached history as "Update" -- mayatk's was 57
    files -- so ``git log --oneline`` for that release says nothing about it. The
    message now comes from the package's own newest CHANGELOG bullet, which is
    where the convention already puts the human summary.
    """

    SUBJECT_MAX = 72

    @staticmethod
    def _pwsh():
        return shutil.which("powershell") or shutil.which("pwsh")

    def _message(self, repo: Path) -> str:
        """``Get-ChangelogCommitMessage`` against *repo*, as the script calls it."""
        pwsh = self._pwsh()
        if not pwsh:
            self.skipTest("no PowerShell host available")
        common = M3TRIK_DIR / "common.ps1"
        script = f". '{common}'; Write-Output (Get-ChangelogCommitMessage '{repo}')"
        r = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip("\r\n")

    def _repo_with_changelog(self, root: Path, body: str) -> Path:
        repo = root / "pkg"
        repo.mkdir()
        (repo / "CHANGELOG.md").write_text(body, encoding="utf-8")
        return repo

    def test_reads_the_top_bullet_and_drops_the_file_list(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_with_changelog(
                Path(td),
                "# pkg - Changelog\n\n## 2026\n\n"
                "- **2026-09-20 -- the exporter stops renaming what it exports "
                "(`env_utils/exporter.py`, `tests/test_exporter.py`).** Body.\n\n"
                "- **2026-09-19 -- an older entry nobody wants (`x.py`).** Body.\n",
            )
            self.assertEqual(
                self._message(repo),
                "the exporter stops renaming what it exports",
            )

    def test_em_dash_and_single_dash_entries_both_parse(self):
        # Entries written before 2026-09 use an em dash; newer ones use `--`.
        for sep in ("—", "-", "--", "–"):
            with tempfile.TemporaryDirectory() as td:
                repo = self._repo_with_changelog(
                    Path(td),
                    f"# pkg\n\n- **2026-09-20 {sep} a headline (`a.py`).** Body.\n",
                )
                self.assertEqual(self._message(repo), "a headline", sep)

    def test_every_bullet_marker_the_release_notes_accept_is_accepted_here(self):
        # $CHANGELOG_BULLET is shared with Select-ReleaseNotes; a marker one
        # reader takes and the other does not is the drift it exists to prevent.
        for marker in ("-", "*", "+"):
            with tempfile.TemporaryDirectory() as td:
                repo = self._repo_with_changelog(
                    Path(td),
                    f"# pkg\n\n{marker} **2026-09-20 -- a headline (`a.py`).** Body.\n",
                )
                self.assertEqual(self._message(repo), "a headline", marker)

    def test_an_indented_sub_bullet_is_not_read_as_the_entry(self):
        # A nested bullet is part of an entry's body, not an entry. Reading one
        # would name the commit after a detail of the PREVIOUS release.
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_with_changelog(
                Path(td),
                "# pkg\n\n  - **2026-09-20 -- a sub point (`a.py`).** Body.\n",
            )
            self.assertEqual(self._message(repo), "")

    def test_a_long_headline_keeps_every_word_in_the_body(self):
        # Clipped, never truncated: `git log --grep` matches the whole message,
        # so the tail stays searchable instead of being dropped.
        head = (
            "a sectioned record crosses in its section's shape, a merge snaps by "
            "the receiving scene, and the availability question never raises"
        )
        self.assertGreater(len(head), self.SUBJECT_MAX)
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_with_changelog(
                Path(td), f"# pkg\n\n- **2026-09-20 -- {head} (`a.py`).** Body.\n"
            )
            got = self._message(repo)
            subject, _, body = got.partition("\n")
            self.assertLessEqual(len(subject), self.SUBJECT_MAX, subject)
            self.assertTrue(subject.endswith("..."), subject)
            # Clipped on a word boundary, so the subject never ends mid-word.
            stem = subject[:-3]
            self.assertTrue(head.startswith(stem), subject)
            self.assertTrue(head[len(stem)] == " ", f"cut mid-word: {subject!r}")
            self.assertEqual(body.strip(), head, "the full headline must survive")

    def test_a_message_quoting_text_commits_whole(self):
        """Windows PowerShell 5.1 hands a native program an argument's embedded
        double quotes unescaped, so ``git commit -m $msg`` split a headline that
        quoted an error into pathspecs ("error: pathspec 'join' did not match";
        the 2026-11-11 pythontk release stopped there). The message goes
        through a file, whatever it holds."""
        pwsh = self._pwsh()
        if not pwsh:
            self.skipTest("no PowerShell host available")
        message = 'a call says why, not "cannot join thread before it is started"'
        with tempfile.TemporaryDirectory() as td:
            origin, repo = Path(td) / "origin.git", Path(td) / "pkg"
            git = lambda *a, cwd=repo: subprocess.run(  # noqa: E731
                ["git", *a], cwd=cwd, capture_output=True, text=True, check=True
            ).stdout
            git("init", "--bare", "-q", str(origin), cwd=td)
            git("clone", "-q", str(origin), str(repo), cwd=td)
            git("config", "user.email", "test@example.com")
            git("config", "user.name", "test")
            git("checkout", "-q", "-b", "dev")
            (repo / "a.txt").write_text("one\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", "first")
            git("push", "-q", "origin", "dev")
            (repo / "a.txt").write_text("two\n", encoding="utf-8")
            (Path(td) / "message.txt").write_text(message, encoding="utf-8")
            common = M3TRIK_DIR / "common.ps1"
            script = (
                f". '{common}'; $m = Get-Content -Raw -Encoding UTF8 '{Path(td) / 'message.txt'}'; "
                f"if (-not (Sync-DevWithOrigin '{repo}' -CommitMessage $m)) {{ exit 1 }}"
            )
            r = subprocess.run(
                [pwsh, "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(git("log", "-1", "--format=%B").strip(), message)

    def test_a_short_headline_is_the_whole_message(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._repo_with_changelog(
                Path(td), "# pkg\n\n- **2026-09-20 -- a short one (`a.py`).** Body.\n"
            )
            got = self._message(repo)
            self.assertEqual(got, "a short one")
            self.assertNotIn("\n", got)

    def test_an_unreadable_changelog_yields_no_message(self):
        # Each of these must leave the caller on its own default rather than
        # inventing a subject: a package that does not follow the convention is
        # no worse off than it was.
        cases = {
            "missing": None,
            "heading only": "# pkg - Changelog\n\n## 2026\n",
            "undated bullet": "# pkg\n\n- **a headline (`a.py`).** Body.\n",
            "plain bullet": "# pkg\n\n- 2026-09-20 a headline.\n",
        }
        for name, body in cases.items():
            with tempfile.TemporaryDirectory() as td:
                if body is None:
                    repo = Path(td) / "pkg"
                    repo.mkdir()
                else:
                    repo = self._repo_with_changelog(Path(td), body)
                self.assertEqual(self._message(repo), "", name)

    def test_every_ecosystem_package_yields_a_message(self):
        # The fallback is safe, but it firing for a package that DOES follow the
        # convention would mean the parser drifted from how entries are written.
        for pkg in ("pythontk", "uitk", "mayatk", "blendertk", "tentacle"):
            repo = ROOT / pkg
            if not (repo / "CHANGELOG.md").exists():
                continue
            got = self._message(repo)
            self.assertTrue(got, f"{pkg}: no message read from its CHANGELOG")
            self.assertNotEqual(got, "Update", pkg)
            subject = got.partition("\n")[0]
            self.assertLessEqual(len(subject), self.SUBJECT_MAX, f"{pkg}: {subject}")
            # The trailing file list belongs to `git log --stat`, not the subject.
            self.assertNotRegex(subject, r"\(`[^`]+\.(py|ps1|md)`")

    def test_the_absorb_commit_uses_the_message(self):
        """End to end: the commit Sync-DevWithOrigin makes carries subject+body."""
        if not shutil.which("git"):
            self.skipTest("git not available")
        pwsh = self._pwsh()
        if not pwsh:
            self.skipTest("no PowerShell host available")

        def git(cwd, *args):
            r = subprocess.run(
                ["git", *args], cwd=str(cwd), capture_output=True, text=True
            )
            if r.returncode != 0:
                raise RuntimeError(f"git {' '.join(args)}: {r.stdout}{r.stderr}")
            return r

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            origin = root / "origin.git"
            origin.mkdir()
            git(origin, "init", "--bare", "--initial-branch=dev")

            repo = root / "pkg"
            repo.mkdir()
            git(repo, "init", "--initial-branch=dev")
            git(repo, "config", "user.email", "ci@example.com")
            git(repo, "config", "user.name", "CI")
            # Long enough to exercise the subject/body split end to end: a
            # multi-line message has to survive PowerShell's argument passing.
            head = (
                "the exporter stops renaming what it exports, and the manifest "
                "records what it actually wrote"
            )
            (repo / "CHANGELOG.md").write_text(
                f"# pkg\n\n- **2026-09-20 -- {head} (`a.py`).** Body.\n",
                encoding="utf-8",
            )
            git(repo, "add", "-A")
            git(repo, "commit", "-m", "base")
            git(repo, "remote", "add", "origin", str(origin))
            git(repo, "push", "-u", "origin", "dev")

            # The dirty tree a release absorbs.
            (repo / "feature.py").write_text("x = 1\n", encoding="utf-8")

            common = M3TRIK_DIR / "common.ps1"
            script = (
                f". '{common}'; "
                f"$m = Get-ChangelogCommitMessage '{repo}'; "
                f"if (Sync-DevWithOrigin '{repo}' -CommitMessage $m) "
                "{ 'SYNC-OK' } else { 'SYNC-FAILED' }"
            )
            r = subprocess.run(
                [pwsh, "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                text=True,
                timeout=180,
            )
            out = r.stdout + r.stderr
            self.assertIn("SYNC-OK", out, out)

            subject = git(repo, "log", "-1", "--format=%s").stdout.strip()
            body = git(repo, "log", "-1", "--format=%b").stdout.strip()
            self.assertNotEqual(subject, "Update")
            self.assertLessEqual(len(subject), self.SUBJECT_MAX, subject)
            self.assertTrue(subject.endswith("..."), subject)
            self.assertEqual(body, head, "the body must reach the real commit")

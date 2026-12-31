"""Tests for check_docs.py's workspace-mode "no [Unreleased] ritual" check
(root CLAUDE.md: "Keep curating CHANGELOG.md — no [Unreleased] ritual").

Regression coverage for the guard added alongside that policy: a repo
CHANGELOG.md carrying a top-level ``## [Unreleased]`` heading must FAIL the
workspace sweep, a normal (year/version-headed) changelog must stay clean,
and the check must not be fooled by an inline/backticked mention of the
literal text or by the same words under a deeper ``###`` heading.
"""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import check_docs  # noqa: E402


class TestUnreleasedChangelogGuard(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.ws_root = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def _repo(self, name: str, changelog_text: str) -> Path:
        repo = self.ws_root / name
        (repo / ".git").mkdir(parents=True)
        (repo / "CHANGELOG.md").write_text(changelog_text, encoding="utf-8")
        return repo

    def _changelog_fails(self):
        report = check_docs.Report()
        check_docs.run_workspace(self.ws_root, report)
        return [f for f in report.fails if "changelog" in f]

    def test_a_hidden_folder_holding_a_repo_is_not_swept(self):
        """``.claude`` keeps the ledgers' history in a repo of its own: tooling
        state, never a unit whose docs are swept."""
        self._repo(".claude", "# Changelog\n\n## [Unreleased]\n- wip fix\n")
        self.assertEqual(self._changelog_fails(), [])

    def test_unreleased_header_fails(self):
        self._repo(
            "pkgrepo",
            "# Changelog\n\n## [Unreleased]\n- wip fix\n\n## [1.0.0] - 2026-01-01\n- initial release\n",
        )
        fails = self._changelog_fails()
        self.assertTrue(
            any("pkgrepo/CHANGELOG.md" in f and "[Unreleased]" in f for f in fails),
            f"expected a changelog FAIL naming pkgrepo/CHANGELOG.md, got: {fails}",
        )

    def test_normal_changelog_is_clean(self):
        self._repo(
            "pkgrepo",
            "# Changelog\n\n## [1.1.0] - 2026-02-01\n- new feature\n\n## [1.0.0] - 2026-01-01\n- initial release\n",
        )
        self.assertEqual(self._changelog_fails(), [])

    def test_inline_mention_does_not_trigger(self):
        # The literal text appearing mid-line (inline code, prose) must not be
        # mistaken for an actual `## [Unreleased]` heading — the guard is
        # anchored to the start of a line.
        self._repo(
            "pkgrepo",
            "# Changelog\n\n"
            "Notes: this repo does not use a `## [Unreleased]` section by policy.\n\n"
            "## [1.0.0] - 2026-01-01\n- initial release\n",
        )
        self.assertEqual(self._changelog_fails(), [])

    def test_nested_heading_does_not_trigger(self):
        # A deeper heading (### or more #s) is a different section, not the
        # top-level `## [Unreleased]` ritual the policy forbids.
        self._repo(
            "pkgrepo",
            "# Changelog\n\n### [Unreleased]\n- wip, not yet promoted\n\n"
            "## [1.0.0] - 2026-01-01\n- initial release\n",
        )
        self.assertEqual(self._changelog_fails(), [])


class TestSkipUnversioned(unittest.TestCase):
    """``--skip-unversioned``: the CI form, whose workspace holds the repos but
    never the unversioned root.  A missing link target outside every checked-
    out repo is a named SKIP; everything inside a repo is still checked."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.ws_root = Path(self._td.name)
        repo = self.ws_root / "pkg"
        (repo / ".git").mkdir(parents=True)
        (repo / "docs").mkdir()
        (repo / "README.md").write_text("[guide](docs/guide.md)\n", encoding="utf-8")
        (repo / "docs" / "guide.md").write_text(
            "# Guide\n\n"
            "[root](../../CLAUDE.md)\n"  # the unversioned workspace root
            "[sibling](../../other/CLAUDE.md)\n"  # a repo this checkout lacks
            "[broken](missing.md)\n"  # inside the repo: a real break
            "[anchor](../README.md#nope)\n",  # inside the repo: a real break
            encoding="utf-8",
        )

    def tearDown(self):
        self._td.cleanup()

    def _run(self, skip):
        report = check_docs.Report()
        check_docs.run_workspace(self.ws_root, report, skip_unversioned=skip)
        return report

    def test_without_the_flag_every_missing_target_fails(self):
        links = [f for f in self._run(False).fails if f.startswith("[FAIL] links")]
        self.assertEqual(len(links), 4, links)

    def test_the_flag_skips_only_what_no_checkout_can_hold(self):
        report = self._run(True)
        links = [f for f in report.fails if f.startswith("[FAIL] links")]
        self.assertEqual(len(links), 2, links)
        self.assertTrue(any("missing.md" in f for f in links))
        self.assertTrue(any("#nope" in f for f in links))
        # Every skip is named, so a skip cannot hide a break.
        self.assertEqual(len(report.skips), 2, report.skips)
        self.assertTrue(any("../../CLAUDE.md" in s for s in report.skips))
        self.assertTrue(any("../../other/CLAUDE.md" in s for s in report.skips))

    def test_an_existing_root_target_is_still_checked(self):
        """The flag skips what is MISSING outside the repos; a root file that is
        there is checked like any other (its anchors included)."""
        (self.ws_root / "CLAUDE.md").write_text("# Root\n", encoding="utf-8")
        report = self._run(True)
        self.assertFalse(any("../../CLAUDE.md" in s for s in report.skips))

    def test_the_verdict_line_counts_the_skips(self):
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_docs.main(
                ["--workspace", str(self.ws_root), "--skip-unversioned"]
            )
        self.assertEqual(code, 1)  # the two in-repo breaks
        self.assertIn("2 SKIP", out.getvalue())


class TestGitIgnoredTreesAreNotSwept(unittest.TestCase):
    """A git-ignored tree is scratch (a Unity test project under
    ``tests/temp_unity/``, a build dir), not the repo's docs: the sweep skips
    whatever the repo ignores, by its own ``.gitignore``, never by a name list.
    An untracked doc that is not ignored is still swept."""

    def setUp(self):
        import shutil
        import subprocess

        if not shutil.which("git"):
            self.skipTest("git not on PATH")
        self._td = tempfile.TemporaryDirectory()
        self.ws_root = Path(self._td.name)
        repo = self.ws_root / "pkg"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / ".gitignore").write_text("tests/scratch_run/\n", encoding="utf-8")
        (repo / "README.md").write_text("# Pkg\n", encoding="utf-8")
        scratch = repo / "tests" / "scratch_run" / "Library"
        scratch.mkdir(parents=True)
        (scratch / "vendor.md").write_text("[x](missing_ignored.md)\n", encoding="utf-8")
        (repo / "notes.md").write_text("[y](missing_untracked.md)\n", encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def test_only_the_ignored_tree_is_skipped(self):
        report = check_docs.Report()
        check_docs.run_workspace(self.ws_root, report)
        fails = "\n".join(report.fails)
        self.assertNotIn("scratch_run", fails)
        self.assertIn("missing_untracked.md", fails)

    def test_an_ignored_tree_with_a_non_ascii_name_is_skipped(self):
        """git quotes such a path (``"tests/caf\\303\\251/"``) unless asked for NUL-separated output, so the
        sweep entered the tree it ignores. Fixed: 2026-11-26"""
        repo = self.ws_root / "pkg"
        name = "café_run"
        (repo / ".gitignore").write_text("tests/scratch_run/\ntests/%s/\n" % name, encoding="utf-8")
        (repo / "tests" / name).mkdir(parents=True)
        (repo / "tests" / name / "vendor.md").write_text("[z](missing_non_ascii.md)\n", encoding="utf-8")
        self.assertIn("tests/%s/" % name, check_docs._git_ignored(repo))
        report = check_docs.Report()
        check_docs.run_workspace(self.ws_root, report)
        self.assertNotIn("missing_non_ascii.md", "\n".join(report.fails))


class TestAbsoluteRepoLinksAreInbound(unittest.TestCase):
    """A doc linked only by an absolute GitHub URL from another repo (the form every cross-repo link and
    PyPI page uses) has an inbound link: the orphan check counted relative links alone, so a design note
    its tool guide links across repos read as an orphan. Fixed: 2026-12-04"""

    def setUp(self):
        import shutil
        import subprocess

        if not shutil.which("git"):
            self.skipTest("git not on PATH")
        self._td = tempfile.TemporaryDirectory()
        self.ws_root = Path(self._td.name)
        for name in ("guide", "lib"):
            (self.ws_root / name).mkdir()
            subprocess.run(["git", "init", "-q", str(self.ws_root / name)], check=True)
            (self.ws_root / name / "README.md").write_text("# %s\n" % name, encoding="utf-8")
        (self.ws_root / "lib" / "docs").mkdir()
        (self.ws_root / "lib" / "docs" / "note.md").write_text("# Note\n", encoding="utf-8")
        (self.ws_root / "lib" / "docs" / "stray.md").write_text("# Stray\n", encoding="utf-8")
        (self.ws_root / "guide" / "README.md").write_text(
            "[the note](https://github.com/owner/lib/blob/main/docs/note.md#a-section)\n"
            "[a namesake elsewhere](https://github.com/owner/not-here/blob/main/docs/stray.md)\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self._td.cleanup()

    def test_an_absolute_link_to_a_workspace_repo_file_is_inbound(self):
        report = check_docs.Report()
        check_docs.run_workspace(self.ws_root, report)
        orphans = "\n".join(f for f in report.fails if "no inbound links" in f)
        self.assertNotIn("lib/docs/note.md", orphans)
        self.assertIn("lib/docs/stray.md", orphans)


class TestKinds(unittest.TestCase):
    """DOCS_STANDARD section 1: each doc in a home of its kind, under its kind's cap, both read from the table."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.ws = Path(self._td.name)
        self.table = check_docs.kinds()  # the standard's own table: the check reads what people read

    def tearDown(self):
        self._td.cleanup()

    def _repo(self, name: str, files: dict) -> Path:
        repo = self.ws / name
        (repo / ".git").mkdir(parents=True)
        for rel, text in files.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text, encoding="utf-8")
        return repo

    def _run(self):
        report = check_docs.Report()
        check_docs.run_workspace(self.ws, report)
        return report

    def test_the_table_is_read_from_the_standard(self):
        named = {k.name: k for k in self.table}
        self.assertEqual(named["Tool page"].cap, 1000)
        self.assertIn("docs/tools/<tool>.md", named["Tool page"].patterns)
        self.assertTrue(named["Library page"].front)
        self.assertIsNone(named["User guide"].cap)

    def test_a_doc_beside_the_code_is_in_no_home(self):
        self._repo("pkg", {"README.md": "# pkg\n", "pkg/core/NOTES.md": "# Notes\n", "docs/tools/a_tool.md": "# A tool\n"})
        homes = "\n".join(f for f in self._run().fails if "] home:" in f)
        self.assertIn("pkg/pkg/core/NOTES.md is in no kind's home", homes)
        self.assertNotIn("a_tool.md", homes)

    def test_only_the_walkthrough_and_recipes_sit_beside_the_user_guide(self):
        self._repo("pkg", {
            "README.md": "# pkg\n", "docs/engine_notes.md": "# x\n", "docs/ARCHITECTURE.md": "# x\n",
            "docs/COOKBOOK.md": "# x\n", "docs/EXAMPLES.md": "# x\n",
        })
        homes = "\n".join(f for f in self._run().fails if "] home:" in f)
        self.assertIn("docs/engine_notes.md", homes)
        self.assertIn("docs/ARCHITECTURE.md", homes)  # an architecture of record lives in docs/design/
        self.assertNotIn("COOKBOOK", homes)
        self.assertNotIn("EXAMPLES", homes)

    def test_a_rendered_pack_is_instructions_and_never_a_design_note(self):
        repo = self._repo("pkg", {".claude/rules/docs.md": "x"})
        kind = check_docs.kind_of("pkg/.claude/rules/docs.md", ".claude/rules/docs.md", repo / ".claude/rules/docs.md",
                                  self.table, {"pkg"}, set())
        self.assertEqual(kind.name, "Instructions")

    def test_licenses_and_tests_readmes_stay_where_they_are(self):
        self._repo("pkg", {"README.md": "# pkg\n", "THIRD_PARTY_NOTICES.md": "x" * 40, "tests/slots/README.md": "# x\n"})
        self.assertEqual([f for f in self._run().fails if "home" in f], [])

    def test_a_doc_below_a_kinds_folder_is_in_no_home(self):
        self._repo("pkg", {"README.md": "# pkg\n", "docs/reference/more/notes.md": "# Notes\n"})
        self.assertIn("docs/reference/more/notes.md", "\n".join(f for f in self._run().fails if "home" in f))

    def test_the_docs_pack_cites_sections_of_the_standard(self):
        sections = set(re.findall(r"^## (\d+)\.", check_docs.STANDARD.read_text(encoding="utf-8"), re.M))
        pack = check_docs.STANDARD.parents[2] / "agents" / "packs" / "docs.md"
        cited = set(re.findall(r"§(\d+)", pack.read_text(encoding="utf-8")))
        self.assertTrue(cited)
        self.assertEqual(cited - sections, set())

    def test_a_front_page_over_its_cap_fails(self):
        self._repo("pkg", {"pyproject.toml": '[project]\nreadme = "docs/README.md"\n', "docs/README.md": "# pkg\n\n" + "word " * 1001})
        caps = [f for f in self._run().fails if "cap:" in f]
        self.assertEqual(len(caps), 1, caps)
        self.assertIn("a front page shows 1,000 at most", caps[0])

    def test_a_tool_page_over_its_cap_fails_and_the_tool_list_has_none(self):
        self._repo("pkg", {"README.md": "# pkg\n", "docs/tools/big.md": "word " * 1001, "docs/tools/README.md": "word " * 1500})
        caps = "\n".join(f for f in self._run().fails if "cap:" in f)
        self.assertIn("docs/tools/big.md", caps)
        self.assertNotIn("docs/tools/README.md", caps)

    def test_words_shown_leave_out_what_a_reader_does_not_see(self):
        text = (
            "[![Tests](https://img.shields.io/badge/tests-1-green)](tests/)\n"
            "<!-- diagram:ecosystem -->\n<p>one two three</p>\n<!-- /diagram:ecosystem -->\n"
            "<details><summary>More</summary>\n\nhidden words here\n</details>\n"
            "[![A](https://img.shields.io/badge/a)](a/) ![B](https://img.shields.io/badge/b)\n"
            "# The title\n\n## Install\n\n### On Windows\n\nOne [linked](https://x.y) word.\n\n```bash\npip install pkg\n```\n"
        )
        self.assertEqual(check_docs.words_shown(text), 3 + 3)  # the line and the code; a section heading is navigation

    def test_each_kinds_skeleton_is_read_from_the_standard(self):
        named = {k.name: k for k in self.table}
        self.assertEqual(named["Tool page"].headings, ("What sets it apart", "How it behaves", "Scripting", "Links"))
        self.assertEqual(named["User guide"].headings, ("Quick start", "<a task>", "Links"))
        self.assertEqual(named["Showcase"].headings, ())  # a kind with no skeleton holds no headings
        self.assertEqual(
            named["Format spec"].headings, ("The rule", "Keys", "<a record>", "Example", "Versions", "Links")
        )
        self.assertIn("docs/reference/formats/<format>.md", named["Format spec"].patterns)

    def test_findings_are_a_kind_whose_entries_name_themselves(self):
        named = {k.name: k for k in self.table}
        self.assertEqual(named["Findings"].patterns, ("docs/findings/<topic>.md",))
        self._repo("pkg", {
            "README.md": "# pkg\n\n[m](docs/findings/meshes.md)\n",
            "docs/findings/meshes.md": "# Meshes: findings\n\n## Reduce: quadric | use\n\n## Quads: grid | avoid\n\n## Links\n",
        })
        self.assertFalse([f for f in self._run().fails if "meshes.md" in f])

    def test_a_heading_the_skeleton_names_stands_only_in_its_place(self):
        skeleton = ("The rule", "Keys", "<a record>", "Example", "Versions", "Links")
        self.assertIsNone(check_docs.off_skeleton(["The rule", "materials", "audio", "Example", "Links"], skeleton))
        self.assertEqual(check_docs.off_skeleton(["Keys", "The rule"], skeleton), "The rule")
        self.assertEqual(check_docs.off_skeleton(["What a reader owes", "The rule"], skeleton), "The rule")

    def test_a_format_spec_is_its_own_kind_beside_the_feature_references(self):
        self._repo("pkg", {
            "README.md": "# pkg\n",
            "docs/reference/topic.md": "# Topic\n\n## Anything\n",
            "docs/reference/formats/sheet.md": "# The sheet\n\n## Keys\n\n## The rule\n",
        })
        off = "\n".join(f for f in self._run().fails if "] skeleton:" in f)
        self.assertIn("pkg/docs/reference/formats/sheet.md: 'The rule' is off the format spec's skeleton", off)
        self.assertNotIn("topic.md", off)

    def _declare(self, *units: dict) -> None:
        """A workspace declaration (``m3trik/workspace.json``) naming *units*."""
        manifest = self.ws / "m3trik" / "workspace.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        (self.ws / "m3trik" / ".git").mkdir(exist_ok=True)
        manifest.write_text(json.dumps({"units": [{"domain": "x", **u} for u in units]}), encoding="utf-8")

    def test_a_front_page_is_typed_by_the_role_its_unit_declares(self):
        self._declare(
            {"path": "lib", "release": "cascade"},
            {"path": "app", "release": "cascade", "role": "product"},
            {"path": "ops", "release": "none"},
        )
        roles = check_docs.front_roles(self.ws)
        self.assertEqual((roles["lib"], roles["app"], roles["ops"]), ("library", "product", "unpublished"))
        for repo, kind in (("lib", "Library page"), ("app", "Product page"), ("ops", "Private repo page")):
            path = self._repo(repo, {"README.md": "# x\n"}) / "README.md"
            found = check_docs.kind_of(f"{repo}/README.md", "README.md", path, self.table, {repo}, {path.resolve()}, roles[repo])
            self.assertEqual(found.name, kind)

    def test_a_maintainers_page_is_held_to_its_skeleton(self):
        self._declare({"path": "ops", "release": "none"})
        self._repo("ops", {"README.md": "# Ops\n\n**What it runs.**\n\n## Links\n\n## Runbooks\n"})
        off = "\n".join(f for f in self._run().fails if "] skeleton:" in f)
        self.assertIn("ops/README.md: 'Runbooks' is off the private repo page's skeleton", off)

    def test_a_heading_off_its_kinds_skeleton_is_named_with_the_skeleton(self):
        self._repo("pkg", {
            "README.md": "# pkg\n\n## Install\n",
            "docs/tools/old.md": "# Old\n\n## What sets it apart\n\n## Reference\n",
            "docs/tools/new.md": "# New\n\n## What sets it apart\n\n```\n## not a heading\n```\n\n## Links\n",
            "docs/USER_GUIDE.md": "# Pkg user guide\n\n## Quick start\n\n## Updating\n\n## Settings\n\n## Links\n",
            "docs/runbooks/release.md": "# Release\n\n## Steps\n\n## Before you start\n",
        })
        off = "\n".join(f for f in self._run().fails if "] skeleton:" in f)
        self.assertIn("pkg/docs/tools/old.md: 'Reference' is off the tool page's skeleton: What sets it apart, How it behaves", off)
        self.assertIn("pkg/docs/runbooks/release.md: 'Before you start'", off)
        for kept in ("new.md", "USER_GUIDE", "README"):
            self.assertNotIn(kept, off)

    def test_a_tool_page_shows_its_panel(self):
        """Bug: a tool page with no picture of its tool passed every check. Its skeleton holds one, so a page
        without fails; a kind whose skeleton holds none asks for none. Fixed: 2026-12-10."""
        self._repo("pkg", {
            "README.md": "# pkg\n",
            "docs/tools/README.md": "# Tools\n\n[a](bare.md) [b](shown.md) [c](fenced.md)\n",
            "docs/tools/bare.md": "# Bare\n\n## What sets it apart\n",
            "docs/tools/fenced.md": "# Fenced\n\n```\n![not one](images/x.png)\n```\n",
            "docs/tools/shown.md": "# Shown\n\n![Shown, its panel](images/shown.png)\n",
            "docs/tools/images/shown.png": "x",
            "docs/runbooks/release.md": "# Release\n\n## Steps\n",
        })
        bare = [f for f in self._run().fails if "] picture:" in f]
        self.assertEqual(len(bare), 2, bare)
        self.assertIn("pkg/docs/tools/bare.md", bare[0])
        self.assertIn("pkg/docs/tools/fenced.md", bare[1])


if __name__ == "__main__":
    unittest.main()

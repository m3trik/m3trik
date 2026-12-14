#!/usr/bin/python
# coding=utf-8
"""Tests for scripts/affected_docs.py: which docs describe the code a change touched.

Held on a made-up workspace of two git repos. Each case is a way a page went wrong
unseen in the docs sweep of 2026-12-11: the code a page restated had changed, and
nothing pointed at the page.
"""
import io
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import affected_docs as ad  # noqa: E402

TOOL = """
    BAKE_LIMIT = 4


    def bake_scene(scene):
        return scene


    def read_scene(scene):
        return [scene]


    class Rig:
        speed = 1

        def run(self):
            return 1

        def stop(self):
            return 0
"""


class _Workspace(unittest.TestCase):
    """Two repos: ``alpha`` (a package and its docs) and ``beta``, built on it (docs that name alpha's code)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self._tmp.name)
        self.write("alpha/pkg/tool.py", TOOL)
        self.write("alpha/docs/bake.md", "# Bake\n\n`bake_scene` writes the scene. `BAKE_LIMIT` is 4.\n")
        self.write("alpha/docs/other.md", "# Other\n\n`read_scene` reads the scene.\n")
        self.write("alpha/docs/rig.md", "# Rig\n\nA `Rig` moves: `Rig.run()` starts it.\n")
        self.write("alpha/docs/generic.md", "# Generic\n\nCall `run` on anything.\n")
        self.write("beta/docs/contract.md", "# Contract\n\nReads what alpha's `bake_scene` wrote.\n")
        self.write("beta/pyproject.toml", '[project]\nname = "beta"\ndependencies = ["alpha>=1"]\n')  # beta is built on alpha
        self.commit("alpha")
        self.commit("beta")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        path = self.workspace / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
        return path

    def git(self, repo: str, *args: str) -> None:
        command = ["git", "-C", str(self.workspace / repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false"]
        subprocess.run([*command, *args], check=True, capture_output=True)

    def commit(self, repo: str) -> None:
        if not (self.workspace / repo / ".git").exists():
            self.git(repo, "init", "-q")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "-m", "work")

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.workspace / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def docs(self, *files: str, **more) -> list:
        return [found.doc for found in ad.describe(files, workspace=self.workspace, **more)]


class TestWhatAChangeNames(_Workspace):
    def test_a_changed_function_points_at_the_docs_that_name_it(self):
        self.edit("alpha/pkg/tool.py", "def bake_scene(scene):\n    return scene", "def bake_scene(scene):\n    return None")
        found = ad.describe(["alpha/pkg/tool.py"], workspace=self.workspace)
        self.assertEqual([item.doc for item in found], ["alpha/docs/bake.md", "beta/docs/contract.md"])
        self.assertEqual(found[0].names, ("bake_scene",))

    def test_a_changed_constant_points_at_the_doc_that_restates_it(self):
        # "8 px", "8 days": a value a page restated, changed in the code alone.
        self.edit("alpha/pkg/tool.py", "BAKE_LIMIT = 4", "BAKE_LIMIT = 8")
        self.assertEqual(self.docs("alpha/pkg/tool.py"), ["alpha/docs/bake.md"])

    def test_a_changed_method_needs_its_class_named(self):
        self.edit("alpha/pkg/tool.py", "return 1", "return 2")
        found = ad.describe(["alpha/pkg/tool.py"], workspace=self.workspace)
        self.assertEqual([item.doc for item in found], ["alpha/docs/rig.md"], "`run` alone names any run")
        self.assertEqual(found[0].names, ("Rig.run",))

    def test_a_removed_definition_points_at_the_doc_that_still_names_it(self):
        self.edit("alpha/pkg/tool.py", "def read_scene(scene):\n    return [scene]\n", "")
        self.assertEqual(self.docs("alpha/pkg/tool.py"), ["alpha/docs/other.md"])

    def test_an_added_definition_points_at_the_docs_that_describe_its_file(self):
        # A list a page kept by hand (the bridge's kinds: 9 of 12): the new name is in no doc.
        self.write("alpha/docs/list.md", "# List\n\nThe kinds in `pkg/tool.py`: one.\n")
        self.commit("alpha")
        self.edit("alpha/pkg/tool.py", "class Rig:", "class Extra:\n    pass\n\n\nclass Rig:")
        found = ad.describe(["alpha/pkg/tool.py"], workspace=self.workspace)
        self.assertEqual([(item.doc, item.names) for item in found], [("alpha/docs/list.md", ())])

    def test_a_committed_change_is_read_from_the_files_last_commit(self):
        self.edit("alpha/pkg/tool.py", "BAKE_LIMIT = 4", "BAKE_LIMIT = 8")
        self.commit("alpha")
        self.assertEqual(self.docs("alpha/pkg/tool.py"), ["alpha/docs/bake.md"])

    def test_since_reads_the_change_from_a_commit(self):
        self.edit("alpha/pkg/tool.py", "BAKE_LIMIT = 4", "BAKE_LIMIT = 8")
        self.commit("alpha")
        self.edit("alpha/pkg/tool.py", "return 1", "return 2")
        self.commit("alpha")
        self.assertEqual(sorted(self.docs("alpha/pkg/tool.py", since="HEAD~2")), ["alpha/docs/bake.md", "alpha/docs/rig.md"])

    def test_a_csharp_member_is_found_by_the_declarations_above_it(self):
        self.write("alpha/Runtime/Highlight.cs", "public class Highlight\n{\n    public float MinGlow = 4f;\n\n    public void Pulse()\n    {\n        var x = 1;\n    }\n}\n")
        self.write("alpha/docs/effects.md", "# Effects\n\nA `Highlight` glows; `Pulse` beats.\n")
        self.commit("alpha")
        self.edit("alpha/Runtime/Highlight.cs", "var x = 1;", "var x = 2;")
        found = ad.describe(["alpha/Runtime/Highlight.cs"], workspace=self.workspace)
        self.assertEqual([(item.doc, item.names) for item in found], [("alpha/docs/effects.md", ("Highlight.Pulse",))])

    def test_a_comment_declares_nothing(self):
        # "The record names each node" in a doc comment is prose: `record names` is no type.
        text = "/// <summary>The record names each node, a class of its own.</summary>\npublic class Glow // an enum of one\n{\n    public float Min = 4f;\n}\n"
        self.assertEqual({item.owner for item in ad.definitions(text, ".cs")}, {"Glow"})
        self.assertEqual({item.owner for item in ad.definitions("# function Old-Name was here\nfunction New-Name {\n}\n", ".ps1")}, {"New-Name"})

    def test_a_file_of_no_known_language_is_found_by_its_name(self):
        self.write("alpha/release.ps1", "function Push-It {\n  1\n}\n")
        self.write("alpha/docs/release.md", "# Release\n\nRun `release.ps1 -Strict` (never `prerelease.ps1`).\n")
        self.commit("alpha")
        self.edit("alpha/release.ps1", "  1", "  2")
        self.assertEqual(self.docs("alpha/release.ps1"), ["alpha/docs/release.md"])


    def test_a_page_named_for_the_tool_is_found_without_naming_its_code(self):
        # A tool's page restates its panel and never names the Slots class: 4 of the replay's 7 misses.
        self.write("alpha/pkg/slots/hdr_manager.py", "class HdrManagerSlots:\n    HELP = 1\n")
        self.write("beta/docs/tools/hdr_manager.md", "# HDR Manager\n\nThe viewport button is Maya only.\n")
        self.write("alpha/Features/RenderEffects/Runtime/Glow.cs", "public class Glow\n{\n    public float Min = 4f;\n}\n")
        self.write("alpha/docs/render_effects.md", "# Render effects\n\nThe glow's minimum is 4 px.\n")
        self.commit("alpha")
        self.commit("beta")
        self.edit("alpha/pkg/slots/hdr_manager.py", "HELP = 1", "HELP = 2")
        self.edit("alpha/Features/RenderEffects/Runtime/Glow.cs", "4f", "8f")
        self.assertEqual(self.docs("alpha/pkg/slots/hdr_manager.py"), ["beta/docs/tools/hdr_manager.md"])
        self.assertEqual(self.docs("alpha/Features/RenderEffects/Runtime/Glow.cs"), ["alpha/docs/render_effects.md"])

    def test_a_page_the_code_names_is_found(self):
        # A tool's Slots class carries its page's address (DOCS_URL): a declared link, the strongest there is.
        self.write("alpha/pkg/slots/panel.py", "BASE = 'https://example.org/'\n\n\nclass PanelSlots:\n    DOCS_URL = BASE + 'docs/tools/guide_to_panels.md'\n    WIDTH = 4\n")
        self.write("alpha/docs/tools/guide_to_panels.md", "# Panels\n\nA panel is 4 wide.\n")
        self.write("beta/docs/tools/guide_to_panels.md", "# Panels\n\nAnother repo's page at the same address.\n")
        self.commit("alpha")
        self.commit("beta")
        self.edit("alpha/pkg/slots/panel.py", "WIDTH = 4", "WIDTH = 8")
        self.assertEqual(self.docs("alpha/pkg/slots/panel.py"), ["alpha/docs/tools/guide_to_panels.md"])

    def test_a_page_about_one_side_of_a_tool_is_named_for_its_folder(self):
        # A tool's formats page (`scene_exporter_presets.md`) restates what its folder's code reads and names none of it.
        self.write("alpha/pkg/scene_exporter/options.py", "DEPTH = 4\n")
        self.write("alpha/pkg/mat/_duplicates.py", "KEEP = 1\n")
        self.write("beta/docs/formats/scene_exporter_presets.md", "# Presets\n\nThe floor depth is 4.\n")
        self.write("beta/docs/tools/duplicates_grid.md", "# Duplicate Grid\n\nCopies in rows.\n")
        self.commit("alpha")
        self.commit("beta")
        self.edit("alpha/pkg/scene_exporter/options.py", "DEPTH = 4", "DEPTH = 8")
        self.edit("alpha/pkg/mat/_duplicates.py", "KEEP = 1", "KEEP = 2")
        self.assertEqual(self.docs("alpha/pkg/scene_exporter/options.py"), ["beta/docs/formats/scene_exporter_presets.md"])
        self.assertEqual(self.docs("alpha/pkg/mat/_duplicates.py"), [], "a file's name is no tool: only a folder's leads a page's")

    def test_a_section_headed_by_the_files_folder_is_named(self):
        # A feature list by subpackage (`## anim_utils`) restates each one's behavior and names none of its code.
        self.write("alpha/pkg/anim_utils/keys.py", "STEP = 1\n")
        self.write("alpha/docs/features.md", "# Features\n\n## anim_utils\n\nKeys are stepped.\n\n## Usage\n\nRun it.\n")
        self.write("beta/docs/features.md", "# Features\n\n## anim_utils\n\nBeta's own package of that name.\n")
        self.commit("alpha")
        self.commit("beta")
        self.edit("alpha/pkg/anim_utils/keys.py", "STEP = 1", "STEP = 2")
        found = ad.describe(["alpha/pkg/anim_utils/keys.py"], workspace=self.workspace)
        self.assertEqual([(item.doc, item.names) for item in found], [("alpha/docs/features.md", ("anim_utils",))])

    def test_a_page_is_named_for_another_repos_code_only_where_its_repo_is_built_on_it(self):
        # `deploy.md` in one repo and `deploy.py` in an unrelated one share a word and nothing else.
        self.write("alpha/pkg/site_deploy.py", "PORT = 1\n")
        self.write("beta/pkg/site_report.py", "ROWS = 1\n")
        self.write("beta/docs/site_deploy.md", "# Deploy\n\nThe port is 1.\n")
        self.write("gamma/docs/site_deploy.md", "# Deploy\n\nAnother site's own.\n")
        self.write("alpha/docs/site_report.md", "# Report\n\nAlpha's own report.\n")
        for repo in ("alpha", "beta", "gamma"):
            self.commit(repo)
        self.edit("alpha/pkg/site_deploy.py", "PORT = 1", "PORT = 2")
        self.edit("beta/pkg/site_report.py", "ROWS = 1", "ROWS = 2")
        self.assertEqual(self.docs("alpha/pkg/site_deploy.py"), ["beta/docs/site_deploy.md"], "gamma is built on nothing")
        self.assertEqual(self.docs("beta/pkg/site_report.py"), [], "a page describes no code above its repo")

    def test_a_page_names_another_repos_code_only_where_its_repo_is_built_on_it(self):
        # A demo's own `class Kit` was read as unitytk's `Kit`, beside it: a name a page shares with such code is chance.
        self.write("gamma/docs/chance.md", "# Gamma\n\nIts own `bake_scene`, `read_scene`, `BAKE_LIMIT` and `Rig.run`.\n")
        self.write("gamma/docs/cited.md", "# Gamma\n\nAlpha's `alpha/pkg/tool.py`: its `bake_scene` writes.\n")
        self.commit("gamma")
        self.edit("alpha/pkg/tool.py", "def bake_scene(scene):\n    return scene", "def bake_scene(scene):\n    return None")
        found = ad.describe(["alpha/pkg/tool.py"], workspace=self.workspace)
        self.assertEqual(
            [(item.doc, item.names) for item in found],
            [("alpha/docs/bake.md", ("bake_scene",)), ("gamma/docs/cited.md", ("bake_scene",)), ("beta/docs/contract.md", ("bake_scene",))],
            "a page that writes the file's path is about it, wherever it sits",
        )

    def test_a_name_that_only_reexports_anothers_is_no_definition(self):
        # `Qt = QtCore.Qt` in a demo named every page that spells `Qt`: the name is Qt's, not the file's.
        text = "Qt = QtCore.Qt\nPath = pathlib.Path\nLIMIT = OTHER_LIMIT\n\n\nclass Panel:\n    Signal = QtCore.Signal\n    WIDTH = 4\n"
        found = {(item.owner, item.member) for item in ad.definitions(text, ".py")}
        self.assertEqual(found, {("LIMIT", ""), ("Panel", ""), ("Panel", "WIDTH")})

    def test_a_page_that_writes_the_files_folder_is_named(self):
        # A format page cites the folder that reads it (`engines/mapping/`) and names none of its files: the replay's one miss.
        self.write("alpha/pkg/engines/mapping/_reader.py", "WORDS = 1\n")
        self.write("alpha/pkg/engines/depth_first.py", "DEPTH = 1\n")
        self.write("alpha/docs/sheets.md", "# Sheets\n\nThe words are declared in [the templates](../pkg/engines/mapping/).\n")
        self.write("beta/docs/sheets_too.md", "# Sheets\n\nAlpha reads them in `pkg/engines/mapping/`.\n")
        self.commit("alpha")
        self.commit("beta")
        self.edit("alpha/pkg/engines/mapping/_reader.py", "WORDS = 1", "WORDS = 2")
        self.edit("alpha/pkg/engines/depth_first.py", "DEPTH = 1", "DEPTH = 2")
        found = ad.describe(["alpha/pkg/engines/mapping/_reader.py"], workspace=self.workspace)
        self.assertEqual([(item.doc, item.names) for item in found], [("alpha/docs/sheets.md", ("mapping/",))])
        self.assertEqual(self.docs("alpha/pkg/engines/depth_first.py"), [], "the folder a file is in, not one above it")

    def test_a_folder_of_many_files_is_a_place_no_page_describes_by_citing_it(self):
        # Every script sits in `scripts/`: a page that cites the folder describes none of them in particular.
        for at in range(ad.BROAD + 1):
            self.write(f"alpha/pkg/place/part_{at:02}.py", "SIZE = 1\n")
        self.write("alpha/docs/layout.md", "# Layout\n\nThe parts live in `pkg/place/`.\n")
        self.commit("alpha")
        self.edit("alpha/pkg/place/part_03.py", "SIZE = 1", "SIZE = 2")
        self.assertEqual(self.docs("alpha/pkg/place/part_03.py"), [])

    def test_a_file_linked_by_its_web_address_is_named(self):
        # A page of another repo links code the only way it can, and a front page does too (PyPI resolves no relative link).
        address = "https://github.com/someone/alpha/blob/main/pkg/readers/task_list.py"
        self.write("alpha/pkg/readers/task_list.py", "TASKS = 1\n")
        self.write("beta/pkg/readers/task_list.py", "TASKS = 1\n")
        self.write("beta/docs/presets.md", f"# Presets\n\nEach key is a task of [the list]({address}).\n")
        self.write("gamma/docs/elsewhere.md", "# Elsewhere\n\nSee https://github.com/someone/beta/blob/main/pkg/readers/task_list.py.\n")
        for repo in ("alpha", "beta", "gamma"):
            self.commit(repo)
        self.edit("alpha/pkg/readers/task_list.py", "TASKS = 1", "TASKS = 2")
        self.assertEqual(self.docs("alpha/pkg/readers/task_list.py"), ["beta/docs/presets.md"], "gamma's address is beta's file")

    def test_a_section_headed_by_a_word_any_page_uses_names_no_folder(self):
        # `## Configuration` on a service's page and a plugin's `Configuration/` folder share a word.
        self.write("alpha/plugins/movie/Configuration/Options.cs", "public class Options\n{\n    public int Count = 1;\n}\n")
        self.write("alpha/docs/music.md", "# Music\n\n## Configuration\n\nThe library is scanned nightly.\n")
        self.commit("alpha")
        self.edit("alpha/plugins/movie/Configuration/Options.cs", "Count = 1", "Count = 2")
        self.assertEqual(self.docs("alpha/plugins/movie/Configuration/Options.cs"), [])

    def test_a_page_with_a_common_name_is_not_named_for_a_folder(self):
        self.write("alpha/features/tool/part.py", "X = 1\n")
        self.write("alpha/docs/features.md", "# Features\n\nA list.\n")
        self.commit("alpha")
        self.edit("alpha/features/tool/part.py", "X = 1", "X = 2")
        self.assertEqual(self.docs("alpha/features/tool/part.py"), [])

    def test_among_equals_the_nearest_doc_comes_first(self):
        self.write("alpha/scripts/check.py", "X = 1\n")
        self.write("alpha/docs/a.md", "Run `check.py`.\n")
        self.write("alpha/scripts/AGENTS.md", "Run `check.py`.\n")
        self.write("beta/docs/a.md", "Run alpha's `check.py`.\n")
        self.write("beta/docs/own.md", "Run `check.py`.\n")  # its own repo's file of that name, for all it says
        self.commit("alpha")
        self.commit("beta")
        self.edit("alpha/scripts/check.py", "X = 1", "X = 2")
        self.assertEqual(self.docs("alpha/scripts/check.py"), ["alpha/scripts/AGENTS.md", "alpha/docs/a.md", "beta/docs/a.md"])


class TestWhatIsLeftOut(_Workspace):
    def test_records_archives_and_pack_copies_are_not_listed(self):
        for rel in ("alpha/CHANGELOG.md", "alpha/docs/archive/old.md", "alpha/.agents/packs/python.md"):
            self.write(rel, "`bake_scene` was here.\n")
        self.commit("alpha")
        self.edit("alpha/pkg/tool.py", "def bake_scene(scene):\n    return scene", "def bake_scene(scene):\n    return None")
        self.assertEqual(self.docs("alpha/pkg/tool.py"), ["alpha/docs/bake.md", "beta/docs/contract.md"])

    def test_a_change_to_a_doc_or_a_test_lists_nothing(self):
        self.write("alpha/tests/test_tool.py", "def test_bake():\n    pass\n")
        self.write("alpha/Features/RenderEffects/Tests/Editor/GlowTests.cs", "public class GlowTests\n{\n    public float Min = 4f;\n}\n")
        self.write("alpha/docs/render_effects.md", "# Render effects\n\nThe glow's minimum is 4 px.\n")
        self.commit("alpha")
        self.edit("alpha/docs/bake.md", "writes", "saves")
        self.edit("alpha/tests/test_tool.py", "pass", "return")
        self.edit("alpha/Features/RenderEffects/Tests/Editor/GlowTests.cs", "4f", "8f")
        changed = ("alpha/docs/bake.md", "alpha/tests/test_tool.py", "alpha/Features/RenderEffects/Tests/Editor/GlowTests.cs")
        self.assertEqual(self.docs(*changed), [])

    def test_a_test_folders_runner_is_code(self):
        # A runner's flags are restated in its README, and the badge standard says to be read before one is touched.
        self.write("alpha/tests/run_tests.py", "REUSE = False\n\n\ndef main():\n    return 0\n")
        self.write("alpha/tests/README.md", "# Tests\n\n`python tests/run_tests.py --reuse` keeps the instance.\n")
        self.commit("alpha")
        self.edit("alpha/tests/run_tests.py", "REUSE = False", "REUSE = True")
        self.assertEqual(self.docs("alpha/tests/run_tests.py"), ["alpha/tests/README.md"])

    def test_a_test_folders_file_is_described_only_where_a_page_names_it(self):
        # A fixture writer beside a feature's tests shares the feature's folder: its page is about the feature.
        self.write("alpha/Features/RenderEffects/Tests/EffectsFbx.cs", "static class EffectsFbx\n{\n    public static float Min = 4f;\n}\n")
        self.write("alpha/docs/render_effects.md", "# Render effects\n\n## RenderEffects\n\nThe glow's minimum is 4 px. See `Features/RenderEffects/Tests/`.\n")
        self.write("alpha/docs/fixtures.md", "# Fixtures\n\n`EffectsFbx.cs` writes each test's model.\n")
        self.commit("alpha")
        self.edit("alpha/Features/RenderEffects/Tests/EffectsFbx.cs", "4f", "8f")
        self.assertEqual(self.docs("alpha/Features/RenderEffects/Tests/EffectsFbx.cs"), ["alpha/docs/fixtures.md"])

    def test_a_path_another_repo_has_too_means_its_own(self):
        # Every package has a `tests/run_tests.py`: a page of another repo that has one means that one.
        for repo in ("alpha", "beta"):
            self.write(f"{repo}/tests/run_tests.py", "REUSE = False\n")
        self.write("alpha/tests/README.md", "# Tests\n\n`python tests/run_tests.py --reuse` keeps the instance.\n")
        self.write("beta/docs/testing.md", "# Testing\n\nRun `python tests/run_tests.py`, or see [it](../tests/run_tests.py).\n")
        self.write("gamma/docs/badge.md", "# Badges\n\nEach package's `tests/run_tests.py` writes its badge.\n")
        self.write("gamma/docs/beta_notes.md", "# Notes\n\nBeta's is `beta/tests/run_tests.py`.\n")
        for repo in ("alpha", "beta", "gamma"):
            self.commit(repo)
        self.edit("alpha/tests/run_tests.py", "REUSE = False", "REUSE = True")
        self.assertEqual(self.docs("alpha/tests/run_tests.py"), ["alpha/tests/README.md", "gamma/docs/badge.md"])

    def test_a_common_word_names_code_only_beside_its_file(self):
        # A script's `docs()` and `line()`: every page holds `docs/guide.md` and some word like `line`.
        self.write("alpha/pkg/words.py", "CAP = 5\n\n\ndef docs():\n    return 1\n\n\ndef line():\n    return 1\n")
        self.write("alpha/docs/paths.md", "See `docs/guide.md` and `pkg/docs/`, then each `line` up to `CAP`.\n")
        self.write("alpha/docs/words.md", "`words.py`: `docs` lists them, `line` prints one.\n")
        self.commit("alpha")
        self.edit("alpha/pkg/words.py", "def docs():\n    return 1", "def docs():\n    return 2")
        self.edit("alpha/pkg/words.py", "CAP = 5", "CAP = 6")
        found = ad.describe(["alpha/pkg/words.py"], workspace=self.workspace)
        self.assertEqual([(item.doc, item.names) for item in found], [("alpha/docs/words.md", ("docs",))])

    def test_a_file_every_package_has_is_named_only_with_its_folder(self):
        self.write("alpha/pyproject.toml", "[project]\nname = 'alpha'\n")
        self.write("alpha/docs/install.md", "Edit `pyproject.toml`.\n")
        self.write("alpha/docs/layout.md", "The package is declared in `alpha/pyproject.toml`.\n")
        self.commit("alpha")
        self.edit("alpha/pyproject.toml", "'alpha'", "'alpha2'")
        self.assertEqual(self.docs("alpha/pyproject.toml"), ["alpha/docs/layout.md"])

    def test_the_list_is_ranked_and_capped(self):
        for index in range(7):
            self.write(f"alpha/docs/n{index}.md", "`bake_scene` " * (index + 1) + "\n")
        self.commit("alpha")
        self.edit("alpha/pkg/tool.py", "def bake_scene(scene):\n    return scene", "def bake_scene(scene):\n    return None")
        found = ad.describe(["alpha/pkg/tool.py"], workspace=self.workspace, cap=3)
        self.assertEqual([item.doc for item in found], ["alpha/docs/n6.md", "alpha/docs/n5.md", "alpha/docs/n4.md"])

    def test_a_file_git_does_not_know_lists_nothing_and_does_not_fail(self):
        self.write("loose/tool.py", "def bake_scene():\n    pass\n")
        self.assertEqual(self.docs("loose/tool.py", "alpha/pkg/missing.py"), [])


class TestARelease(_Workspace):
    """A release is many changes: the pages to read are those that describe changed code and were left as they were."""

    def release(self) -> None:
        self.git("alpha", "tag", "v1")
        self.edit("alpha/pkg/tool.py", "BAKE_LIMIT = 4", "BAKE_LIMIT = 8")
        self.edit("alpha/pkg/tool.py", "return 1", "return 2")
        self.edit("alpha/docs/rig.md", "starts it", "starts it at speed 2")
        self.commit("alpha")

    def test_a_repo_is_read_whole_from_a_commit(self):
        self.release()
        found = self.docs(since="v1", repo="alpha")
        self.assertEqual(sorted(found), ["alpha/docs/bake.md", "alpha/docs/rig.md"])

    def test_unedited_leaves_out_the_pages_the_release_already_changed(self):
        self.release()
        self.assertEqual(self.docs(since="v1", repo="alpha", unedited=True), ["alpha/docs/bake.md"])

    def test_a_page_with_an_uncommitted_edit_counts_as_edited(self):
        self.release()
        self.edit("alpha/docs/bake.md", "is 4", "is 8")
        self.assertEqual(self.docs(since="v1", repo="alpha", unedited=True), [])

    def test_the_command_reads_a_repo(self):
        self.release()
        out = io.StringIO()
        with redirect_stdout(out):
            code = ad.main(["--repo", "alpha", "--since", "v1", "--unedited"], workspace=self.workspace)
        self.assertEqual(code, 0)
        self.assertIn("alpha/docs/bake.md (BAKE_LIMIT)", out.getvalue())
        self.assertNotIn("rig.md", out.getvalue())


class TestTheLine(_Workspace):
    def test_one_line_names_each_doc_and_what_it_uses(self):
        self.edit("alpha/pkg/tool.py", "BAKE_LIMIT = 4", "BAKE_LIMIT = 8")
        text = ad.line(ad.describe(["alpha/pkg/tool.py"], workspace=self.workspace))
        self.assertEqual(text.count("\n"), 0)
        self.assertIn("alpha/docs/bake.md (BAKE_LIMIT)", text)

    def test_nothing_found_is_no_line(self):
        self.assertEqual(ad.line([]), "")

    def test_the_command_prints_the_line(self):
        self.edit("alpha/pkg/tool.py", "BAKE_LIMIT = 4", "BAKE_LIMIT = 8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = ad.main(["alpha/pkg/tool.py"], workspace=self.workspace)
        self.assertEqual(code, 0)
        self.assertIn("alpha/docs/bake.md (BAKE_LIMIT)", out.getvalue())


class TestWhatNoChangeReaches(_Workspace):
    """A page that restates behavior and names none of its code: no change points at it, so a sweep reads it."""

    PROSE = "# Features\n\n" + "The baker writes each scene once and keeps what it wrote for the next run. " * 6

    def setUp(self):
        super().setUp()
        self.write("alpha/docs/walkthrough.md", self.PROSE)
        self.write("alpha/docs/long.md", self.PROSE * 2)
        self.write("alpha/CLAUDE.md", "@AGENTS.md\n")
        self.write("alpha/LICENSE.md", "Permission is hereby granted to any person. " * 20)
        self.commit("alpha")

    def test_the_pages_no_code_names_are_listed_longest_first(self):
        found = ad.unreached(self.workspace)
        self.assertEqual([doc for doc, _ in found], ["alpha/docs/long.md", "alpha/docs/walkthrough.md"])
        self.assertEqual(found[1][1], len(self.PROSE.split()))

    def test_a_page_some_code_names_is_not_listed(self):
        self.write("alpha/pkg/walkthrough.py", "DEPTH = 4\n")  # the page is named for it
        self.commit("alpha")
        self.assertEqual([doc for doc, _ in ad.unreached(self.workspace)], ["alpha/docs/long.md"])

    def test_the_command_lists_them(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = ad.main(["--unreached"], workspace=self.workspace)
        self.assertEqual(code, 0)
        self.assertIn("alpha/docs/long.md", out.getvalue())
        self.assertNotIn("alpha/docs/bake.md", out.getvalue())
        self.assertNotIn("LICENSE", out.getvalue())

    def test_the_sweep_takes_no_files(self):
        """It reads every code file: a file or a commit beside it would be dropped unsaid."""
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ad.main(["--unreached", "alpha/alpha/walkthrough.py"], workspace=self.workspace)


@unittest.skipUnless((ad.WORKSPACE / "uitk" / ".git").exists(), "needs the workspace's repos")
class TestTheRealWorkspace(unittest.TestCase):
    """Pages the docs sweep of 2026-12-11 corrected, each asked from the code that holds its fact: the
    acceptance this tool was built to (all fourteen), then the page that prompted each rule added since.

    A case holds while its page still says what ties it to the code: a page another repo rewrites, or a
    file moved, leaves the replay (the made-up workspace above holds each rule), so a sibling's prose
    edit never reds this one. A page tied by its own name or path (``""``) holds while it exists."""

    #: (the page, the code file, the definition a change would touch: none where the file alone is known,
    #: the words in the page that tie it to the code: "" where its name or path does)
    CASES = (
        ("uitk/docs/reference/bridge.md", "uitk/uitk/bridge/spec.py", ("KindHandler", ""), "KindHandler"),
        ("uitk/docs/COOKBOOK.md", "uitk/uitk/widgets/optionBox/options/browse.py", ("BrowseOption", ""), "BrowseOption"),
        ("uitk/docs/USER_GUIDE.md", "uitk/uitk/switchboard/_core.py", ("Switchboard", "_add_existing_wrapped_ui"), "Switchboard"),
        (
            "unitytk/com.m3trik.unitytk/Documentation~/render_effects.md",
            "unitytk/com.m3trik.unitytk/Features/RenderEffects/Runtime/Highlight.cs",
            ("Highlight", ""),
            "",
        ),
        (
            "unitytk/com.m3trik.unitytk/Documentation~/articulated_rigs.md",
            "unitytk/com.m3trik.unitytk/Features/ArticulatedRig/XRI/M3trik.Unitytk.ArticulatedRig.XRI.asmdef",
            None,
            "",
        ),
        (
            "mayatk/docs/reference/data_nodes.md",
            "mayatk/mayatk/env_utils/handoff_export.py",
            ("MayaExportMixin", "include_data_export"),
            "include_data_export",
        ),
        (
            "mayatk/docs/reference/data_nodes.md",
            "mayatk/mayatk/audio_utils/migrate.py",
            ("Migrate", "migrate_legacy_triggers"),
            "migrate_legacy_triggers",
        ),
        ("tentacle/docs/tools/lightmap_baker.md", "mayatk/mayatk/light_utils/lightmap_baker/lightmap_baker.py", ("LightmapBakeResult", ""), ""),
        ("tentacle/docs/tools/hdr_manager.md", "tentacle/tentacle/slots/tools/hdr_manager.py", ("HdrManagerSlots", "HELP_SPEC"), ""),
        (
            "pythontk/docs/reference/formats/build_sheets.md",
            "pythontk/pythontk/core_utils/engines/shots/manifest/mapping/_mapping.py",
            ("Mapping", "SETTINGS_FILE"),
            "mapping/",
        ),
        (
            "extapps/docs/tools/metashape_workflow.md",
            "extapps/extapps/photogrammetry/metashape_workflow/_metashape_runner.py",
            None,
            "",
        ),
        ("m3trik/AGENTS.md", "m3trik/push.ps1", None, "push.ps1"),
        ("m3trik/scripts/AGENTS.md", "m3trik/scripts/check_dcc_twins.py", None, "check_dcc_twins.py"),
        ("tentacle/docs/tools/marmoset_bridge.md", "tentacle/tentacle/slots/tools/marmoset_bridge.py", ("MarmosetBridgeSlots", "HELP_SPEC"), ""),
        # A rule each, held to the page that prompted it: a formats page, a feature list's section, a runner's standard,
        # and a page that links its code by its web address.
        ("tentacle/docs/reference/formats/scene_exporter_presets.md", "mayatk/mayatk/env_utils/scene_exporter/_scene_exporter.py", None, ""),
        ("mayatk/docs/reference/features.md", "mayatk/mayatk/anim_utils/smart_bake/_smart_bake.py", None, "anim_utils"),
        ("m3trik/docs/design/TEST_BADGE_STANDARD.md", "mayatk/tests/run_tests.py", None, "run_tests.py"),
        ("pythontk/docs/USER_GUIDE.md", "pythontk/examples/texture_factory_extensibility_example.py", None, "texture_factory_extensibility_example.py"),
    )

    def test_a_change_to_the_code_behind_a_corrected_fact_names_its_page(self):
        asked = 0
        for page, code, touched, anchor in self.CASES:
            path, doc = ad.WORKSPACE / code, ad.WORKSPACE / page
            if not path.is_file() or not doc.is_file() or anchor not in doc.read_text(encoding="utf-8", errors="replace"):
                continue  # moved, or rewritten since: the made-up workspace above holds the rule
            asked += 1
            with self.subTest(page=page):
                text = path.read_text(encoding="utf-8", errors="replace")
                owners = {item.owner for item in ad.definitions(text, path.suffix.lower()) if not item.member}
                change = (code.split("/")[0], code, {touched} if touched else set(), owners, text)
                self.assertIn(page, [item.doc for item in ad.rank([change], ad.WORKSPACE)])
        self.assertGreaterEqual(asked, len(self.CASES) // 2, "most corrected pages moved on: ask today's pages instead")


if __name__ == "__main__":
    unittest.main()

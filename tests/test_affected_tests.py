#!/usr/bin/python
# coding=utf-8
"""Tests for affected_tests.py -- the change -> test-module selector.

Fixture packages (in a throwaway workspace) prove each selection rule: a direct
import, a re-export through the package, a distinctive name, the naming
convention, a private helper reached through its importer, a deleted module,
downstream counting, and what selects nothing (generic names, docs). The real
workspace is held to one known mapping so a regression in the scanner shows up
against the code it exists for.
"""

import contextlib
import datetime
import io
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from functools import lru_cache
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import affected_tests as at  # noqa: E402


def _clear_caches():
    for fn in (at.packages, at.test_files, at.source_files, at.name_spread, at._parse,
               at.gui_required, at.last_seconds, at.operation_targets,
               at.conformance_providers, at.project_inputs,
               at.at_head, at.standing_list, at._names_said, at.check_layers.root_exports):
        fn.cache_clear()
    at._INDEX.clear()


def _write(root: Path, files: dict) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")


def _commit(repo: Path) -> None:
    """Make *repo* a git repo whose HEAD holds its current files."""
    git = ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(git + args, check=True, capture_output=True)


#: tentacle's structural suites, as fixture files (the gate selects them by stem).
_STRUCTURAL = {
    f"tentacle/tests/{stem}.py": "def test_s():\n    pass\n"
    for stem in ("test_slot_method_coverage", "test_ui_integrity", "test_slot_integrity",
                 "test_dcc_invariants", "test_ui_footers")
}


class _Fixture(unittest.TestCase):
    """A two-package workspace: ``pythontk`` (core) and ``mayatk`` (depends on it)."""

    FILES = {
        "pythontk/pythontk/__init__.py": "",
        "pythontk/pythontk/core_utils/__init__.py": "from .badge import StatusBadge\n",
        "pythontk/pythontk/core_utils/badge.py": "class StatusBadge:\n    pass\n\ndef update():\n    pass\n",
        "pythontk/pythontk/core_utils/_helper.py": "def _h():\n    return 1\n",
        "pythontk/pythontk/core_utils/feature.py": (
            "from ._helper import _h\n\nclass FeatureThing:\n    def go(self):\n        return _h()\n"
        ),
        "pythontk/pythontk/core_utils/lonely.py": "class NobodyTestsMe:\n    pass\n",
        "pythontk/tests/run_tests.py": "",
        "pythontk/tests/test_run_tests.py": "def test_x():\n    pass\n",
        "pythontk/tests/test_badge.py": (
            "from pythontk.core_utils.badge import StatusBadge\n\ndef test_a():\n    pass\n"
        ),
        "pythontk/tests/test_reexport.py": (
            "from pythontk.core_utils import StatusBadge\n\ndef test_b():\n    pass\n"
        ),
        "pythontk/tests/test_named.py": (
            "import pythontk as ptk\n\ndef test_c():\n    ptk.StatusBadge()\n"
        ),
        "pythontk/tests/test_generic.py": (
            "def test_d():\n    d = {}\n    d.update({})\n"
        ),
        "pythontk/tests/test_feature_user.py": (
            "import pythontk as ptk\n\ndef test_e():\n    ptk.FeatureThing().go()\n"
        ),
        "mayatk/pyproject.toml": '[project]\nname = "mayatk"\ndependencies = ["pythontk>=1"]\n',
        "mayatk/mayatk/__init__.py": "",
        "mayatk/tests/test_uses_badge.py": (
            "import pythontk as ptk\n\ndef test_f():\n    ptk.StatusBadge()\n"
        ),
    }

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name).resolve()
        _write(self.ws, self.FILES)
        _clear_caches()
        # Never read or write the user's persistent index from a test.
        patcher = mock.patch.object(at, "_index_path", lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(_clear_caches)
        self.addCleanup(self._tmp.cleanup)

    def picks(self, *rels, downstream=False):
        sel = at.select([self.ws / r for r in rels], workspace=self.ws, downstream=downstream)
        return sel, {pkg: set(mods) for pkg, mods in sel.picks.items()}


class TestLastSeconds(_Fixture):
    """mayatk's module timings are read where its runs now keep them: each
    run's own folder under the ecosystem temp root (the runner's
    ``RUN_PREFIX``), never ``tests/temp_tests``. Added: 2026-11-26."""

    def setUp(self):
        super().setUp()
        _write(self.ws, {"mayatk/tests/run_tests.py": 'RUN_PREFIX = "mayatk_runs"\n'})
        self.root = self.ws / "temp_root"
        at._workspace_pythontk()
        from pythontk import TempArtifacts

        patcher = mock.patch.object(TempArtifacts, "root", staticmethod(lambda: str(self.root)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _results(self, run, text, age=0.0):
        path = self.root / "mayatk_runs" / run / "test_results_7903_1.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        when = path.stat().st_mtime - age
        os.utime(path, (when, when))

    def test_the_newest_run_names_a_modules_seconds(self):
        self._results("mayatk_runs_old", "test_core_utils: PASS [30.0s]\ntest_uv_utils: FAIL [5.5s]\n", age=3600)
        self._results("mayatk_runs_new", "test_core_utils: PASS [12.5s]\n")
        self.assertEqual(at.last_seconds(self.ws), {"test_core_utils": 12.5, "test_uv_utils": 5.5})

    def test_a_runner_without_the_prefix_reads_nothing(self):
        _write(self.ws, {"mayatk/tests/run_tests.py": "OTHER = 1\n"})
        self._results("mayatk_runs_new", "test_core_utils: PASS [12.5s]\n")
        self.assertEqual(at.last_seconds(self.ws), {})


class TestOperationCatalogs(_Fixture):
    """A declared operation's catalog entry is built from its function's
    signature and docstring, which no import reaches: a change to the file
    that defines it selects the suite that rebuilds every catalog."""

    FILES = dict(
        _Fixture.FILES,
        **{
            "pythontk/pythontk/operations.py": "OPERATIONS = ()\n",
            "pythontk/pythontk/operations.json": (
                '{"format": 1, "provider": "pythontk", "operations": ['
                '{"id": "badge.update", "target": "pythontk:StatusBadge.update"}, '
                '{"id": "feature.go", "target": "pythontk.core_utils.feature:FeatureThing.go"}]}'
            ),
            "m3trik/scripts/sync_workspace.py": "",
            "m3trik/tests/test_sync_workspace.py": "def test_s():\n    pass\n",
        },
    )

    def test_a_change_to_a_declared_function_selects_the_catalog_suite(self):
        for rel in (
            "pythontk/pythontk/core_utils/badge.py",  # defines the class a root-name target names
            "pythontk/pythontk/core_utils/feature.py",  # the module a module target names
            "pythontk/pythontk/operations.py",  # the declarations themselves
        ):
            _, picks = self.picks(rel)
            self.assertIn("test_sync_workspace", picks.get("m3trik", set()), rel)
        _, picks = self.picks("pythontk/pythontk/core_utils/lonely.py")
        self.assertNotIn("m3trik", picks)  # declares nothing


class TestSelection(_Fixture):
    def test_a_module_selects_its_importers_reexporters_and_namers(self):
        sel, picks = self.picks("pythontk/pythontk/core_utils/badge.py")
        self.assertEqual(picks["pythontk"], {"test_badge", "test_reexport", "test_named"})

    def test_a_plain_lowercase_name_selects_nothing_by_mention_alone(self):
        sel, picks = self.picks("pythontk/pythontk/core_utils/badge.py")
        self.assertNotIn("test_generic", picks["pythontk"])  # d.update() is not badge.update

    def test_a_test_using_its_own_same_named_constant_is_not_selected(self):
        _write(self.ws, {
            "pythontk/pythontk/core_utils/limits.py": "MAX_SPAN_FRAMES = 9\n",
            "pythontk/tests/test_own_constant.py": (
                "MAX_SPAN_FRAMES = 3\n\ndef test_h():\n    assert MAX_SPAN_FRAMES == 3\n"
            ),
        })
        _clear_caches()
        _, picks = self.picks("pythontk/pythontk/core_utils/limits.py")
        self.assertNotIn("test_own_constant", picks.get("pythontk", set()))

    def test_a_class_attribute_constant_of_the_same_name_is_not_ours_either(self):
        _write(self.ws, {
            "pythontk/pythontk/core_utils/limits.py": "MAX_SPAN_FRAMES = 9\n",
            "pythontk/tests/test_class_constant.py": (
                "import unittest\n\nclass T(unittest.TestCase):\n    MAX_SPAN_FRAMES = 3\n\n"
                "    def test_i(self):\n        assert self.MAX_SPAN_FRAMES == 3\n"
            ),
        })
        _clear_caches()
        _, picks = self.picks("pythontk/pythontk/core_utils/limits.py")
        self.assertNotIn("test_class_constant", picks.get("pythontk", set()))

    def test_a_private_helper_is_followed_through_its_importer(self):
        sel, picks = self.picks("pythontk/pythontk/core_utils/_helper.py")
        self.assertEqual(picks["pythontk"], {"test_feature_user"})
        self.assertIn("via pythontk.core_utils.feature", next(iter(sel.picks["pythontk"]["test_feature_user"])))

    def test_a_module_with_few_importers_also_selects_their_tests(self):
        """A base dialog is exercised through its subclass, whose tests never
        name the base (uitk's ColorMappingDialog -> AttributeColorDialog)."""
        _write(self.ws, {
            "pythontk/pythontk/core_utils/base_dialog.py": "class BaseDialogThing:\n    pass\n",
            "pythontk/pythontk/core_utils/sub_dialog.py": (
                "from .base_dialog import BaseDialogThing\n\n"
                "class SubDialogThing(BaseDialogThing):\n    pass\n"
            ),
            "pythontk/tests/test_base_dialog.py": "def test_k():\n    pass\n",
            "pythontk/tests/test_sub_dialog_user.py": (
                "import pythontk as ptk\n\ndef test_l():\n    ptk.SubDialogThing()\n"
            ),
        })
        _clear_caches()
        sel, picks = self.picks("pythontk/pythontk/core_utils/base_dialog.py")
        self.assertEqual(picks["pythontk"], {"test_base_dialog", "test_sub_dialog_user"})
        self.assertIn("via pythontk.core_utils.sub_dialog", next(iter(sel.picks["pythontk"]["test_sub_dialog_user"])))

    def test_an_untested_module_is_named_not_guessed(self):
        sel, picks = self.picks("pythontk/pythontk/core_utils/lonely.py")
        self.assertEqual(picks, {})
        self.assertTrue(any("no test reaches pythontk.core_utils.lonely" in n for n in sel.notes))

    def test_packaging_metadata_selects_the_packaging_suite_not_its_namesakes(self):
        """The packaging suite reads ``MANIFEST.in`` / ``pyproject.toml`` directly, so
        no import reaches it; and ``MANIFEST`` names no feature (blendertk's shot
        manifest suites were picked for a ``MANIFEST.in`` edit)."""
        _write(self.ws, {
            "pythontk/MANIFEST.in": "include LICENSE\n",
            "pythontk/pyproject.toml": '[project]\nname = "pythontk"\n',
            "pythontk/tests/test_packaging_metadata.py": "def test_m():\n    pass\n",
            "pythontk/tests/test_shot_manifest.py": "def test_n():\n    pass\n",
        })
        _clear_caches()
        for rel in ("pythontk/MANIFEST.in", "pythontk/pyproject.toml"):
            _, picks = self.picks(rel)
            self.assertEqual(picks, {"pythontk": {"test_packaging_metadata"}}, rel)

    def test_a_license_text_selects_nothing_and_says_so(self):
        _write(self.ws, {
            "mayatk/COPYING.LESSER": "text\n",
            "mayatk/tests/test_copying_tool.py": "def test_o():\n    pass\n",
        })
        _clear_caches()
        sel, picks = self.picks("mayatk/COPYING.LESSER")
        self.assertEqual(picks, {})
        self.assertIn("license text, no tests: mayatk/COPYING.LESSER", sel.notes)

    def test_a_changed_test_selects_itself(self):
        _, picks = self.picks("pythontk/tests/test_generic.py")
        self.assertEqual(picks, {"pythontk": {"test_generic"}})

    def test_the_harness_selects_the_runners_own_tests(self):
        sel, picks = self.picks("pythontk/tests/run_tests.py")
        self.assertEqual(picks, {"pythontk": {"test_run_tests"}})
        self.assertEqual(sel.harness, {"pythontk": ["run_tests.py"]})

    def test_a_test_helper_selects_the_tests_that_import_it(self):
        _write(self.ws, {
            "pythontk/tests/_probe_helpers.py": "def make():\n    return 1\n",
            "pythontk/tests/test_uses_helper.py": (
                "from _probe_helpers import make\n\ndef test_j():\n    assert make() == 1\n"
            ),
        })
        _clear_caches()
        _, picks = self.picks("pythontk/tests/_probe_helpers.py")
        self.assertEqual(picks, {"pythontk": {"test_uses_helper"}})

    def test_docs_select_nothing_and_report_as_one_note(self):
        _write(self.ws, {"pythontk/docs/README.md": "# x\n", "pythontk/CHANGELOG.md": "x\n"})
        sel, picks = self.picks("pythontk/docs/README.md", "pythontk/CHANGELOG.md")
        self.assertEqual(picks, {})
        self.assertEqual(sel.docs, ["pythontk/docs/README.md", "pythontk/CHANGELOG.md"])
        report = at.report(sel, [], explain=False, workspace=self.ws)
        self.assertEqual(report.count("docs/generated"), 1)

    def test_a_deleted_module_selects_what_still_imports_it(self):
        _commit(self.ws / "pythontk")  # a deletion is a path git knew at HEAD
        (self.ws / "pythontk/pythontk/core_utils/badge.py").unlink()
        sel, picks = self.picks("pythontk/pythontk/core_utils/badge.py")
        self.assertIn("test_badge", picks["pythontk"])  # the import that now breaks
        self.assertIn("deleted: imports pythontk.core_utils.badge", sel.picks["pythontk"]["test_badge"])
        # ...and, through the package __init__ that re-exports it, its users.
        self.assertIn("test_reexport", picks["pythontk"])
        # HEAD supplies the names a deleted module took with it (no index entry here).
        self.assertIn("deleted: names removed StatusBadge", sel.picks["pythontk"]["test_named"])

    def test_a_relative_path_resolves_against_the_current_directory_first(self):
        """Bug: ``cd uitk; affected_tests.py uitk/widgets/table_actions.py``
        resolved the path against the workspace, found nothing there, and mapped
        it as a DELETED module: 1 module selected instead of 11. Fixed: 2026-10-24"""
        old = os.getcwd()
        os.chdir(self.ws / "pythontk")
        self.addCleanup(os.chdir, old)
        sel = at.select([Path("pythontk/core_utils/badge.py")], workspace=self.ws)
        self.assertEqual(set(sel.picks.get("pythontk", {})), {"test_badge", "test_reexport", "test_named"})
        reasons = {r for why in sel.picks["pythontk"].values() for r in why}
        self.assertFalse(any(r.startswith("deleted") for r in reasons), reasons)
        # The workspace stays the fallback for a path the current directory lacks.
        sel = at.select([Path("pythontk/pythontk/core_utils/badge.py")], workspace=self.ws)
        self.assertIn("test_badge", sel.picks.get("pythontk", {}))

    def test_a_path_on_disk_nowhere_and_unknown_to_git_is_named_not_mapped(self):
        """A typo is not a deletion: only a path git knew at HEAD maps as one.
        Fixed: 2026-10-24"""
        _commit(self.ws / "pythontk")
        sel, picks = self.picks("pythontk/pythontk/core_utils/typo.py")
        self.assertEqual(picks, {})
        self.assertIn("no such file: " + str(self.ws / "pythontk/pythontk/core_utils/typo.py"), sel.notes)

    def test_a_removed_name_selects_the_tests_that_still_call_it(self):
        """Moving ``fold_lines`` onto a class breaks every caller of the old name
        at runtime; the module's current names cannot find them, HEAD's can."""
        repo = self.ws / "pythontk"
        module = repo / "pythontk/core_utils/text.py"
        _write(self.ws, {
            "pythontk/pythontk/core_utils/text.py": "def fold_lines(s):\n    return s\n",
            "pythontk/tests/test_old_caller.py": (
                "from pythontk.core_utils import fold_lines\n\ndef test_g():\n    fold_lines('x')\n"
            ),
        })
        _commit(repo)
        module.write_text("class Text:\n    @staticmethod\n    def fold_lines(s):\n        return s\n", encoding="utf-8")
        _clear_caches()
        sel, picks = self.picks("pythontk/pythontk/core_utils/text.py")
        self.assertIn("test_old_caller", picks.get("pythontk", set()))
        self.assertIn("names removed fold_lines", sel.picks["pythontk"]["test_old_caller"])

    def test_downstream_is_counted_and_selected_only_on_request(self):
        sel, picks = self.picks("pythontk/pythontk/core_utils/badge.py")
        self.assertNotIn("mayatk", picks)
        self.assertEqual(sel.downstream, {"mayatk": {"test_uses_badge"}})
        _, picks = self.picks("pythontk/pythontk/core_utils/badge.py", downstream=True)
        self.assertEqual(picks["mayatk"], {"test_uses_badge"})

    def test_a_widely_defined_name_is_not_distinctive(self):
        extra = {f"pythontk/pythontk/core_utils/m{i}.py": "class StatusBadge:\n    pass\n" for i in range(3)}
        _write(self.ws, extra)
        _clear_caches()
        self.assertNotIn("StatusBadge", at.distinctive({"StatusBadge"}, self.ws))

    def test_a_ui_or_slot_change_always_selects_the_structural_suites(self):
        """Bug: a ``ui/materials.ui`` + slots change selected only the tests named
        after ``materials``: the suites that hold every ``.ui`` against its slot
        class read the files themselves, so no import reached them, and the
        Blender-only check of those slots went unmentioned. Fixed: 2026-10-24"""
        _write(self.ws, {
            "tentacle/tentacle/__init__.py": "",
            "tentacle/tentacle/tcl.py": "class Tcl:\n    pass\n",
            "tentacle/tentacle/ui/materials.ui": "<ui/>\n",
            "tentacle/tentacle/slots/blender/materials.py": "class MaterialsSlots:\n    pass\n",
            "tentacle/tests/test_materials_blender.py": "def test_m():\n    pass\n",
            "tentacle/tests/test_tcl.py": "from tentacle.tcl import Tcl\n\ndef test_t():\n    Tcl()\n",
            "tentacle/tests/blender/deepened_slots_check.py": (
                "def run():\n    from tentacle.slots.blender.materials import MaterialsSlots\n"
            ),
            "tentacle/tests/blender/uv_slot_check.py": (
                "def run():\n    from tentacle.slots.blender.uv import UvSlots\n"
            ),
            **_STRUCTURAL,
        })
        _clear_caches()
        structural = {Path(rel).stem for rel in _STRUCTURAL}
        for changed in ("tentacle/tentacle/ui/materials.ui", "tentacle/tentacle/slots/blender/materials.py"):
            sel, picks = self.picks(changed)
            self.assertLessEqual(structural, picks.get("tentacle", set()), changed)
            report = at.report(sel, [], explain=False, workspace=self.ws)
            hosts = [ln for ln in report.splitlines() if "host-only" in ln]
            self.assertEqual(len(hosts), 1, report)
            self.assertIn("tentacle/tests/blender/deepened_slots_check.py", hosts[0])
            self.assertNotIn("uv_slot_check", hosts[0])
        # Outside ui/ and slots/ the gate stays out of it.
        _, picks = self.picks("tentacle/tentacle/tcl.py")
        self.assertEqual(picks, {"tentacle": {"test_tcl"}})

    def test_a_headless_host_check_is_named_with_its_command(self):
        """A check whose usage line runs it in a background Blender has a
        runner (``--in-blender``): the note gives the command instead of
        sending it to be run by hand."""
        _write(self.ws, {
            "tentacle/tentacle/__init__.py": "",
            "tentacle/tentacle/ui/materials.ui": "<ui/>\n",
            "tentacle/tentacle/slots/blender/materials.py": "class MaterialsSlots:\n    pass\n",
            "tentacle/tests/blender/deepened_slots_check.py": (
                '"""Run: blender --background --factory-startup --python deepened_slots_check.py"""\n'
                "def run():\n    from tentacle.slots.blender.materials import MaterialsSlots\n"
            ),
            **_STRUCTURAL,
        })
        _clear_caches()
        sel, _ = self.picks("tentacle/tentacle/slots/blender/materials.py")
        report = at.report(sel, [], explain=False, workspace=self.ws)
        hosts = [ln for ln in report.splitlines() if "host-only" in ln]
        self.assertEqual(len(hosts), 1, report)
        self.assertIn("python tentacle/tests/run_tests.py deepened_slots --in-blender", hosts[0])
        self.assertNotIn("by hand", hosts[0])

    def test_a_blendertk_panel_ui_selects_its_panel_load_suite(self):
        _write(self.ws, {
            "blendertk/blendertk/__init__.py": "",
            "blendertk/blendertk/edit_utils/mirror.ui": "<ui/>\n",
            "blendertk/tests/test_blender_ui_handler.py": "def test_load():\n    pass\n",
        })
        _clear_caches()
        _, picks = self.picks("blendertk/blendertk/edit_utils/mirror.ui")
        self.assertIn("test_blender_ui_handler", picks.get("blendertk", set()))

    def test_an_extapps_form_selects_the_checks_of_every_form(self):
        """2026-12-24 review: a changed ``.ui`` of extapps selected its panel's
        test, not the one that reads each form (log panes, grid order, sizes)."""
        _write(self.ws, {
            "extapps/extapps/__init__.py": "",
            "extapps/extapps/texture_maps/compositor.ui": "<ui/>\n",
            "extapps/tests/test_ui_files.py": "def test_forms():\n    pass\n",
            "extapps/tests/test_other.py": "def test_x():\n    pass\n",
        })
        _clear_caches()
        _, picks = self.picks("extapps/extapps/texture_maps/compositor.ui")
        self.assertIn("test_ui_files", picks.get("extapps", set()))

    def test_a_root_init_change_selects_the_surface_snapshot(self):
        """Bug: a name added to pythontk's DEFAULT_INCLUDE selected 110 modules,
        none of them the snapshot that pins every root name, so the full suite
        went red at release. Fixed: 2026-10-27"""
        _write(self.ws, {
            "pythontk/pythontk/__init__.py": "DEFAULT_INCLUDE = {}\n",
            "pythontk/tests/test_surface_snapshot.py": "def test_names():\n    pass\n",
        })
        _clear_caches()
        _, picks = self.picks("pythontk/pythontk/__init__.py")
        self.assertIn("test_surface_snapshot", picks.get("pythontk", set()))

    def test_any_source_module_selects_the_surface_snapshot(self):
        """Bug: a public method added to ImgUtils is a new flat name the
        snapshot pins (its bare tier), yet the change selected 21 modules and
        not the snapshot, which stayed red for hours. Any module can add,
        remove or move a public name. Fixed: 2026-12-03"""
        _write(self.ws, {
            "pythontk/pythontk/__init__.py": "DEFAULT_INCLUDE = {}\n",
            "pythontk/pythontk/img_utils/__init__.py": "",
            "pythontk/pythontk/img_utils/_img_utils.py": "class ImgUtils:\n    pass\n",
            "pythontk/tests/test_surface_snapshot.py": "def test_names():\n    pass\n",
        })
        _clear_caches()
        _, picks = self.picks("pythontk/pythontk/img_utils/_img_utils.py")
        self.assertIn("test_surface_snapshot", picks.get("pythontk", set()))

    def test_the_m3trik_distributions_pyproject_selects_the_suite_that_holds_it(self):
        """The distribution restates the manifest's package set; only the
        workspace suite reads it, and no import reaches a TOML file."""
        _write(self.ws, {
            "m3trik/pyproject.toml": '[project]\nname = "m3trik"\n',
            "m3trik/tests/test_sync_workspace.py": "def test_meta():\n    pass\n",
        })
        _clear_caches()
        _, picks = self.picks("m3trik/pyproject.toml")
        self.assertIn("test_sync_workspace", picks.get("m3trik", set()))

    def test_a_changed_test_no_runner_collects_is_noted_not_run(self):
        """Bug: a suite parked in a folder no runner collects
        (``m3trik/tests/unity_e2e/``) was selected by its stem and run as
        ``tests/<stem>.py``, which does not exist, so pytest exited 4.
        Fixed: 2026-11-04"""
        _write(self.ws, {
            "pythontk/tests/parked/test_parked.py": "def test_x():\n    pass\n",
        })
        _clear_caches()
        sel, picks = self.picks("pythontk/tests/parked/test_parked.py")
        self.assertNotIn("test_parked", picks.get("pythontk", set()))
        self.assertTrue(any("test_parked.py" in n for n in sel.notes), sel.notes)



class TestWholeSuites(_Fixture):
    """A file no Python test imports can still be what a suite checks: the
    Unity package's C# and samples are the Edit Mode tests' (run in the owned
    project), and a sample's recipe is the samples check's. Such a suite runs
    whole, through the runner its unit declares; a C# change selected nothing
    before."""

    FILES = dict(
        _Fixture.FILES,
        **{
            "unitytk/unitytk/__init__.py": "",
            "unitytk/tests/run_tests.py": "",
            "unitytk/tests/test_unity_host.py": "def test_h():\n    pass\n",
            "unitytk/com.m3trik.unitytk/Core/Json.cs": "class Json {}\n",
            "unitytk/com.m3trik.unitytk/Core/M3trik.Unitytk.Core.asmdef": "{}\n",
            "unitytk/com.m3trik.unitytk/Samples~/Shots/Shots.fbx": "fbx\n",
            "unitytk/com.m3trik.unitytk/Samples~/Shots/Editor/ShotsDemoRecipe.cs": "class R {}\n",
            "unitytk/com.m3trik.unitytk/README.md": "# Package\n",
            "m3trik/scripts/sync_unity_samples.py": "def main():\n    pass\n",
            "m3trik/scripts/unity_samples/shots.py": "RECORDS = ('animation',)\n",
            "m3trik/tests/test_sync_unity_samples.py": (
                "import sync_unity_samples\n\ndef test_s():\n    sync_unity_samples.main()\n"
            ),
            "m3trik/tests/unity_e2e/test_sample_twins.py": "def test_t():\n    pass\n",
            "m3trik/tests/unity_e2e/twins/_assembly.py": "ORDER = []\n",
            "m3trik/tests/unity_e2e/twins/blender_shots.py": "NAME = 'BlenderShots'\n",
        },
    )

    def test_the_end_to_end_suite_and_its_twins_select_it_whole(self):
        """Bug: a change under ``m3trik/tests/unity_e2e/`` selected no test --
        its suite sits in a folder no runner collects, so its own module was
        "a test no runner collects" and a twin "a test-dir file no test
        imports". Fixed: 2026-11-08"""
        for rel in (
            "m3trik/tests/unity_e2e/test_sample_twins.py",
            "m3trik/tests/unity_e2e/twins/_assembly.py",
            "m3trik/tests/unity_e2e/twins/blender_shots.py",
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks), {"unity_e2e"}, picks)
                self.assertEqual(sel.notes, [])
                (name, argv, _), = at.commands(sel, workspace=self.ws)
                self.assertEqual(
                    (name, argv[1:]), ("unity_e2e", ["-m", "pytest", "-q", "m3trik/tests/unity_e2e"])
                )

    def test_the_packages_csharp_and_samples_select_its_edit_mode_run(self):
        for rel in (
            "unitytk/com.m3trik.unitytk/Core/Json.cs",
            "unitytk/com.m3trik.unitytk/Core/M3trik.Unitytk.Core.asmdef",
            "unitytk/com.m3trik.unitytk/Samples~/Shots/Editor/ShotsDemoRecipe.cs",
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks), {"unity_edit_mode"}, picks)
                self.assertEqual(sel.notes, [])
                (name, argv, _), = at.commands(sel, workspace=self.ws)
                self.assertEqual(
                    (name, argv[1:]), ("unity_edit_mode", ["unitytk/tests/run_tests.py", "--edit-mode"])
                )

    def test_a_deleted_csharp_file_still_selects_it(self):
        _commit(self.ws / "unitytk")
        (self.ws / "unitytk/com.m3trik.unitytk/Core/Json.cs").unlink()
        sel, picks = self.picks("unitytk/com.m3trik.unitytk/Core/Json.cs")
        self.assertIn("unity_edit_mode", picks)
        self.assertEqual(sel.notes, [])  # the suite took it: nothing left unmapped

    def test_a_doc_in_the_package_selects_nothing(self):
        sel, picks = self.picks("unitytk/com.m3trik.unitytk/README.md")
        self.assertEqual(picks, {})
        self.assertEqual(sel.docs, ["unitytk/com.m3trik.unitytk/README.md"])

    def test_a_samples_recipe_or_its_exporter_selects_the_samples_check(self):
        for rel, also in (
            ("m3trik/scripts/unity_samples/shots.py", set()),
            ("m3trik/scripts/sync_unity_samples.py", {"m3trik"}),  # and the tests that import it
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks), {"unity_samples"} | also, picks)
                self.assertEqual(sel.notes, [])  # the check reaches it: never "untested?"
                argv = dict((n, a) for n, a, _ in at.commands(sel, workspace=self.ws))["unity_samples"]
                self.assertEqual(argv[1:], ["m3trik/scripts/sync_unity_samples.py", "--check"])

    def test_the_plan_names_the_suite_and_the_run_logs_in_its_unit(self):
        sel, _ = self.picks("unitytk/com.m3trik.unitytk/Core/Json.cs")
        cmds = at.commands(sel, workspace=self.ws)
        text = at.report(sel, cmds, explain=True, workspace=self.ws)
        self.assertIn("unity_edit_mode: the package's Edit Mode tests, in the owned project", text)
        self.assertIn("changed unitytk/com.m3trik.unitytk/Core/Json.cs", text)
        tally = "Total: 3 tests, 3 passed, 0 failed, 0 skipped, 0 inconclusive"
        fake = [("unity_edit_mode", [sys.executable, "-c", f"print({tally!r})"], cmds[0][2])]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = at.run(fake, workspace=self.ws)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("unity_edit_mode: PASS", out.getvalue())
        self.assertTrue(list((self.ws / "unitytk/tests/temp_tests").glob("affected_*_unity_edit_mode.log")))


_CORE_CSPROJ = """\
<Project Sdk="Microsoft.NET.Sdk">
  <ItemGroup>
    <Compile Include="../../com.m3trik.unitytk/Core/*.cs" Link="Core/%(Filename)%(Extension)" />
    <Compile Include="*.cs" />
    <Compile Include="../models_dotnet/Conformance.cs" Link="Conformance.cs" />
    <None Include="../../unitytk/editor_operations.json" Link="editor_operations.json" />
  </ItemGroup>
</Project>
"""
_MODELS_CSPROJ = """\
<Project Sdk="Microsoft.NET.Sdk">
  <ItemGroup>
    <Compile Include="../../com.m3trik.unitytk/Core/*.cs" Link="Core/%(Filename)%(Extension)" />
    <Compile Include="../../com.m3trik.unitytk/Features/*/Model/*.cs" Link="Models/%(Filename)%(Extension)" />
    <Compile Include="*.cs" />
  </ItemGroup>
</Project>
"""


class TestDotnetSuites(_Fixture):
    """The C# ports' conformance suites (``dotnet test``): what each project
    compiles, and the Python references its golden cases come from
    (``ptk.Conformance.PROVIDERS``), select it whole. Bug: a change to a
    ported model or to its Python reference planned the Edit Mode run alone,
    never the suite that catches a Python/C# drift (BACKLOG 2026-11-08)."""

    FILES = dict(
        _Fixture.FILES,
        **{
            "unitytk/unitytk/__init__.py": "",
            "unitytk/unitytk/editor_operations.json": "{}\n",
            "unitytk/tests/run_tests.py": "",
            "unitytk/com.m3trik.unitytk/Core/Json.cs": "class Json {}\n",
            "unitytk/com.m3trik.unitytk/Features/ShadowPlane/Model/ShadowHorizonBaker.cs": "class B {}\n",
            "unitytk/com.m3trik.unitytk/Features/ShadowPlane/Editor/ShadowPlaneImporter.cs": "class I {}\n",
            "unitytk/tests/core_dotnet/Unitytk.Core.Tests.csproj": _CORE_CSPROJ,
            "unitytk/tests/core_dotnet/RecordNamesTests.cs": (
                'class T { void S() { Conformance.Cases("record_names", 5, "{}"); } }\n'
            ),
            "unitytk/tests/models_dotnet/Unitytk.Models.Tests.csproj": _MODELS_CSPROJ,
            "unitytk/tests/models_dotnet/Conformance.cs": "static class Conformance {}\n",
            "unitytk/tests/models_dotnet/ShadowHorizonBakerTests.cs": (
                'class T { void S() { var d = Conformance.Cases("shadow_horizon", Seed, Options); } }\n'
            ),
            "pythontk/pythontk/core_utils/conformance.py": (
                "class Conformance:\n    PROVIDERS = {\n"
                '        "articulation": ("pythontk.geo_utils.articulation.conformance", "A"),\n'
                '        "shadow_horizon": ("pythontk.geo_utils.shadow_horizon", "H"),\n'
                '        "record_names": ("pythontk.file_utils.mesh_convert._media_conformance", "R"),\n'
                "    }\n"
            ),
            "pythontk/pythontk/geo_utils/__init__.py": "",
            "pythontk/pythontk/geo_utils/_raster.py": "def rasterize():\n    return 1\n",
            "pythontk/pythontk/geo_utils/shadow_horizon.py": (
                "from pythontk.geo_utils._raster import rasterize\n\n"
                "class ShadowHorizonThing:\n    def bake(self):\n        return rasterize()\n"
            ),
            "pythontk/pythontk/geo_utils/articulation/__init__.py": "",
            "pythontk/pythontk/geo_utils/articulation/conformance.py": "class ArtThing:\n    pass\n",
            "pythontk/pythontk/file_utils/__init__.py": "",
            "pythontk/pythontk/file_utils/mesh_convert/__init__.py": "",
            "pythontk/pythontk/file_utils/mesh_convert/_media.py": "class _MediaThing:\n    pass\n",
            "pythontk/pythontk/file_utils/mesh_convert/_media_conformance.py": (
                "from pythontk.file_utils.mesh_convert._media import _MediaThing\n\n"
                "class RecordNamesThing:\n    pass\n"
            ),
        },
    )

    CORE, MODELS, EDIT = "unity_core_dotnet", "unity_models_dotnet", "unity_edit_mode"

    def test_what_each_project_compiles_or_reads_selects_it(self):
        both = {self.CORE, self.MODELS}
        for rel, want in (
            ("unitytk/com.m3trik.unitytk/Core/Json.cs", both | {self.EDIT}),
            (
                "unitytk/com.m3trik.unitytk/Features/ShadowPlane/Model/ShadowHorizonBaker.cs",
                {self.MODELS, self.EDIT},
            ),
            ("unitytk/com.m3trik.unitytk/Features/ShadowPlane/Editor/ShadowPlaneImporter.cs", {self.EDIT}),
            ("unitytk/tests/models_dotnet/ShadowHorizonBakerTests.cs", {self.MODELS}),
            ("unitytk/tests/models_dotnet/Conformance.cs", both),
            ("unitytk/tests/core_dotnet/Unitytk.Core.Tests.csproj", {self.CORE}),
            ("unitytk/unitytk/editor_operations.json", {self.CORE}),
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks), want, picks)
                self.assertEqual(sel.notes, [])

    def test_the_python_reference_of_its_golden_cases_selects_it(self):
        for rel, want in (
            ("pythontk/pythontk/geo_utils/shadow_horizon.py", {self.MODELS}),  # the provider
            ("pythontk/pythontk/geo_utils/_raster.py", {self.MODELS}),  # what it imports
            ("pythontk/pythontk/file_utils/mesh_convert/_media.py", {self.CORE}),
            ("pythontk/pythontk/core_utils/conformance.py", {self.CORE, self.MODELS}),  # the registry
            ("pythontk/pythontk/geo_utils/articulation/conformance.py", set()),  # no suite asks for it
        ):
            with self.subTest(rel=rel):
                _sel, picks = self.picks(rel)
                self.assertEqual(set(picks) & {self.CORE, self.MODELS}, want, picks)

    def test_it_runs_as_dotnet_test_of_its_project_with_k_as_its_filter(self):
        sel, _ = self.picks("unitytk/com.m3trik.unitytk/Core/Json.cs")
        argv = {n: a for n, a, _ in at.commands(sel, k="Bake", workspace=self.ws)}
        for name, folder in ((self.CORE, "core_dotnet"), (self.MODELS, "models_dotnet")):
            with self.subTest(name=name):
                self.assertEqual(Path(argv[name][0]).stem.lower(), "dotnet")
                self.assertEqual(
                    argv[name][1:],
                    ["test", f"unitytk/tests/{folder}", "--filter", "Bake", "--nologo"],
                )
        text = at.report(sel, at.commands(sel, workspace=self.ws), explain=False, workspace=self.ws)
        self.assertIn(f"{self.MODELS}: {at.RUNNERS[self.MODELS].label}, run whole", text)
        self.assertIn("$ dotnet test unitytk/tests/models_dotnet --nologo", text)

    def test_a_run_gives_the_suite_this_python_and_reads_its_tally(self):
        """Its golden cases come from ``UNITYTK_PYTHON`` (else ``python`` on the
        PATH, which may lack pythontk): the run hands it this interpreter."""
        line = "Passed!  - Failed:     0, Passed:    31, Skipped:     0, Total:    31, Duration: 2 s - M.dll (net10.0)"
        script = f"import os; print(os.environ['UNITYTK_PYTHON']); print({line!r})"
        out = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("UNITYTK_PYTHON", None)
            with contextlib.redirect_stdout(out):
                code = at.run([(self.MODELS, [sys.executable, "-c", script], ["x"])], workspace=self.ws)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn(f"{self.MODELS}: PASS", out.getvalue())
        log = next((self.ws / "unitytk/tests/temp_tests").glob(f"affected_*_{self.MODELS}.log"))
        self.assertIn(sys.executable, log.read_text(encoding="utf-8"))

    def test_a_dotnet_run_that_executed_nothing_is_not_a_pass(self):
        for text, want in (
            ("Passed!  - Failed:     0, Passed:    31, Skipped:     2, Total:    33, Duration: 1 s", 31),
            ("Failed!  - Failed:     2, Passed:    29, Skipped:     0, Total:    31, Duration: 1 s", 31),
            ("Passed!  - Failed:     0, Passed:     0, Skipped:     4, Total:     4, Duration: 1 s", 0),
            ("No test matches the given testcase filter `Nope` in C:\\x\\M.dll", 0),
            ("Test summary: total: 12, failed: 1, succeeded: 10, skipped: 1, duration: 1.2s", 11),
        ):
            with self.subTest(text=text):
                self.assertEqual(at.executed(text), want)


class TestWholeSuitesReadingProducers(_Fixture):
    """A sample's recipe names the producer API it exports through, and a twin
    builds from the recipe: a change to that API selects the samples check and
    the end-to-end suite, as a test naming it selects that test. Bug: a change
    to mayatk's or pythontk's exporter selected neither. Fixed: 2026-11-08"""

    FILES = dict(
        _Fixture.FILES,
        **{
            "mayatk/mayatk/scene_exporter.py": (
                "from mayatk._export_core import write_fbx\n\n"
                "class SceneExporter:\n    def export(self):\n        return write_fbx()\n"
            ),
            "mayatk/mayatk/_export_core.py": "def write_fbx():\n    return 1\n",
            "mayatk/mayatk/rigging.py": "class TubeRigger:\n    pass\n",
            "m3trik/scripts/sync_unity_samples.py": "def main():\n    pass\n",
            "m3trik/scripts/unity_samples/shots.py": (
                "NAME = 'Shots'\nRECORDS = ('animation',)\n\n"
                "def build(out_dir):\n    import mayatk as mtk\n"
                "    return mtk.SceneExporter().export()\n"
            ),
            "m3trik/tests/unity_e2e/test_sample_twins.py": "def test_t():\n    pass\n",
            "m3trik/tests/unity_e2e/twins/blender_shots.py": (
                "from unity_samples import shots as recipe\n\nNAME = 'BlenderShots'\n"
                "SAMPLE = recipe.NAME\n\ndef build(out_dir):\n"
                "    import pythontk as ptk\n    return ptk.FeatureThing().go()\n"
            ),
            "m3trik/tests/unity_e2e/twins/common.py": "STAGE_DIR = {}\n",
            "m3trik/tests/unity_e2e/twins/blender_lod.py": (
                "import common as fx\n\ndef build(out_dir):\n    return fx.STAGE_DIR\n"
            ),
            "mayatk/mayatk/staging.py": "STAGE_DIR = 'stage'\n",
        },
    )

    def test_the_api_a_recipe_or_twin_exports_through_selects_them_whole(self):
        both = {"unity_samples", "unity_e2e"}
        for rel, want in (
            ("mayatk/mayatk/scene_exporter.py", both),  # the recipe names SceneExporter
            ("mayatk/mayatk/_export_core.py", both),  # through its one importer
            ("pythontk/pythontk/core_utils/feature.py", {"unity_e2e"}),  # a twin names FeatureThing
            ("mayatk/mayatk/rigging.py", set()),  # nothing names TubeRigger
            ("mayatk/mayatk/staging.py", set()),  # a twin's STAGE_DIR is its suite's own (common.py)
            ("pythontk/pythontk/core_utils/lonely.py", set()),
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks) & both, want, picks)
        sel, _ = self.picks("mayatk/mayatk/_export_core.py")
        reasons = sel.picks["unity_samples"][at.RUNNERS["unity_samples"].label]
        self.assertEqual(
            reasons, {"via mayatk.scene_exporter: shots.py names SceneExporter"}
        )
        argv = dict((n, a) for n, a, _ in at.commands(sel, workspace=self.ws))
        self.assertEqual(argv["unity_samples"][1:], ["m3trik/scripts/sync_unity_samples.py", "--check"])


class TestTheMaterialCorpus(_Fixture):
    """The corpus (``m3trik/tests/material_corpus/``) holds every reader and
    builder of a material in each app's own nodes, and a hand-off there and
    back. It sits in a folder no runner collects, and a bridge's script texts
    are files no import reaches: its own files select it whole, and so do a
    module one of its files reads and a file of either bridge."""

    FILES = dict(
        _Fixture.FILES,
        **{
            "mayatk/mayatk/mat_manifest.py": "class MatManifest:\n    pass\n",
            "mayatk/mayatk/rigging.py": "class TubeRigger:\n    pass\n",
            "mayatk/mayatk/env_utils/blender_bridge/templates/_import_scene.py": "import bpy\n",
            "mayatk/tests/test_mat_manifest.py": (
                "from mayatk.mat_manifest import MatManifest\n\ndef test_m():\n    MatManifest()\n"
            ),
            "m3trik/tests/material_corpus/test_readers.py": "def test_r():\n    pass\n",
            "m3trik/tests/material_corpus/readers_today.json": "{}\n",
            "m3trik/tests/material_corpus/maya_driver.py": (
                "from mayatk.mat_manifest import MatManifest\n\nMatManifest()\n"
            ),
        },
    )
    ARGV = ["-m", "pytest", "-q", "m3trik/tests/material_corpus"]

    def test_its_own_files_select_it_whole(self):
        """Bug: the corpus's modules were each "a test no runner collects" and
        its drivers "a test-dir file no test imports", so a change to one
        selected nothing. Fixed: 2026-12-03"""
        for rel in (
            "m3trik/tests/material_corpus/test_readers.py",
            "m3trik/tests/material_corpus/maya_driver.py",
            "m3trik/tests/material_corpus/readers_today.json",
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks), {"material_corpus"}, picks)
                self.assertEqual(sel.notes, [])
                (name, argv, _), = at.commands(sel, workspace=self.ws)
                self.assertEqual((name, argv[1:]), ("material_corpus", self.ARGV))

    def test_a_reader_one_of_its_drivers_imports_selects_it_whole(self):
        sel, picks = self.picks("mayatk/mayatk/mat_manifest.py")
        self.assertEqual(picks.get("mayatk"), {"test_mat_manifest"}, picks)
        self.assertIn("material_corpus", picks)
        _, picks = self.picks("mayatk/mayatk/rigging.py")  # nothing of it names TubeRigger
        self.assertNotIn("material_corpus", picks)

    def test_a_bridges_script_text_selects_it_whole(self):
        """A conversion script runs in the other app: no test imports it, and
        the hand-off there and back is what runs it."""
        sel, picks = self.picks("mayatk/mayatk/env_utils/blender_bridge/templates/_import_scene.py")
        self.assertIn("material_corpus", picks)
        argv = dict((n, a) for n, a, _ in at.commands(sel, workspace=self.ws))
        self.assertEqual(argv["material_corpus"][1:], self.ARGV)


class TestTheRigTransferMatrix(_Fixture):
    """The matrix (``m3trik/tests/rig_transfer/``) sends every skeleton shape
    and rig family from Maya to Blender and back. It sits in a folder no
    runner collects, and the rig builders, the carriers and the arrival ladder
    run in the child apps, which no import reaches: its own files select it
    whole, and so do a file of either bridge and a rig builder of either app."""

    FILES = dict(
        _Fixture.FILES,
        **{
            "mayatk/mayatk/env_utils/blender_bridge/arrival.py": "class Arrival:\n    pass\n",
            "blendertk/blendertk/__init__.py": "",
            "blendertk/tests/run_tests.py": "",
            "blendertk/blendertk/rig_utils/_rig_graph_networks.py": "class RigGraphNetworks:\n    pass\n",
            "pythontk/pythontk/core_utils/handoff/arrival_ladder.py": "class ArrivalLadder:\n    pass\n",
            "m3trik/tests/rig_transfer/test_rig_transfer.py": "def test_t():\n    pass\n",
            "m3trik/tests/rig_transfer/transfer_today.json": "{}\n",
            "m3trik/tests/rig_transfer/fixtures.py": "import os\n",
        },
    )
    ARGV = ["-m", "pytest", "-q", "m3trik/tests/rig_transfer"]

    def test_its_own_files_select_it_whole(self):
        for rel in (
            "m3trik/tests/rig_transfer/test_rig_transfer.py",
            "m3trik/tests/rig_transfer/fixtures.py",
            "m3trik/tests/rig_transfer/transfer_today.json",
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks), {"rig_transfer"}, picks)
                self.assertEqual(sel.notes, [])
                (name, argv, _), = at.commands(sel, workspace=self.ws)
                self.assertEqual((name, argv[1:]), ("rig_transfer", self.ARGV))

    def test_what_runs_in_the_child_apps_selects_it_whole(self):
        """The ladder, a bridge and a rig builder run in the mayapy and
        Blender the matrix starts: no test imports them there."""
        for rel in (
            "mayatk/mayatk/env_utils/blender_bridge/arrival.py",
            "blendertk/blendertk/rig_utils/_rig_graph_networks.py",
            "pythontk/pythontk/core_utils/handoff/arrival_ladder.py",
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertIn("rig_transfer", picks)
                argv = dict((n, a) for n, a, _ in at.commands(sel, workspace=self.ws))
                self.assertEqual(argv["rig_transfer"][1:], self.ARGV)


class TestTheOutsideReader(_Fixture):
    """The outside reader (``m3trik/tests/outside_reader/``) reads every sample
    delivery from the format guide alone. It sits in a folder no runner
    collects, and a sample is a file no import reaches: its own files select
    it whole, and a sample FBX selects it beside the package's Edit Mode run."""

    SAMPLE = "unitytk/com.m3trik.unitytk/Samples~/Shots/Shots.fbx"
    RECIPE = "unitytk/com.m3trik.unitytk/Samples~/Shots/Editor/ShotsDemoRecipe.cs"
    FILES = dict(
        _Fixture.FILES,
        **{
            "unitytk/unitytk/__init__.py": "",
            "unitytk/tests/run_tests.py": "",
            "m3trik/tests/outside_reader/test_outside_reader.py": "def test_r():\n    pass\n",
            "m3trik/tests/outside_reader/read_delivery.py": "import json\n",
            SAMPLE: "fbx\n",
            RECIPE: "class R {}\n",
        },
    )
    ARGV = ["-m", "pytest", "-q", "m3trik/tests/outside_reader"]

    def test_its_own_files_select_it_whole(self):
        """Bug: the reader's files were each "a test no runner collects", so a
        change to one selected nothing. Fixed: 2026-12-08"""
        for rel in (
            "m3trik/tests/outside_reader/test_outside_reader.py",
            "m3trik/tests/outside_reader/read_delivery.py",
        ):
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks), {"outside_reader"}, picks)
                self.assertEqual(sel.notes, [])
                (name, argv, _), = at.commands(sel, workspace=self.ws)
                self.assertEqual((name, argv[1:]), ("outside_reader", self.ARGV))

    def test_a_sample_fbx_selects_it_and_a_samples_other_files_do_not(self):
        sel, picks = self.picks(self.SAMPLE)
        self.assertEqual(set(picks), {"unity_edit_mode", "outside_reader"}, picks)
        argv = dict((n, a) for n, a, _ in at.commands(sel, workspace=self.ws))
        self.assertEqual(argv["outside_reader"][1:], self.ARGV)
        _, picks = self.picks(self.RECIPE)
        self.assertEqual(set(picks), {"unity_edit_mode"}, picks)


class TestTheRealImporters(_Fixture):
    """The real-importer suite (``m3trik/tests/unity_importers/``) sits in a
    folder no runner collects, and its C# checks are files no import reaches:
    its own files select it whole. Added: 2026-12-08"""

    FILES = dict(
        _Fixture.FILES,
        **{
            "m3trik/tests/unity_importers/test_real_importers.py": "def test_r():\n    pass\n",
            "m3trik/tests/unity_importers/ImporterChecks/RealImporterTests.cs": "class R {}\n",
        },
    )

    def test_its_own_files_select_it_whole(self):
        for rel in self.FILES:
            if not rel.startswith("m3trik/tests/unity_importers/"):
                continue
            with self.subTest(rel=rel):
                sel, picks = self.picks(rel)
                self.assertEqual(set(picks), {"unity_importers"}, picks)
                self.assertEqual(sel.notes, [])
                (name, argv, _), = at.commands(sel, workspace=self.ws)
                self.assertEqual((name, argv[1:]), ("unity_importers", ["-m", "pytest", "-q", "m3trik/tests/unity_importers"]))


_TOOLS = """\
from mayatk.core_utils._core_utils import CoreUtils
from mayatk.edit_utils._cuts import _CutInternal


class EditUtils(_CutInternal):
    @staticmethod
    @CoreUtils.undoable
    def mirror(objects, axis="x"):
        return axis

    @classmethod
    @CoreUtils.undoable(name="Cut")
    def cut_along_axis(cls, objects):
        return cls._cut(objects)

    @staticmethod
    @CoreUtils.undoable
    def weld(objects):
        return _halves(objects)

    @staticmethod
    @CoreUtils.undoable
    def set_symmetry(axis=None):
        return axis

    @CoreUtils.undoable
    def explode(self, objects):
        return objects

    @staticmethod
    def get_axis(objects):
        return objects

    @staticmethod
    @CoreUtils.undoable
    def _weld(objects):
        return objects

    @classmethod
    def slice(cls, objects, mirror=False):
        return cls._sliced(objects) if mirror else objects

    @classmethod
    def _sliced(cls, objects):
        return _halves(objects)


def _halves(objects):
    return objects[::2]
"""


class TestTrials(_Fixture):
    """A scene tool a change touches runs its trial (``tests/trials.py``), or
    is said to have none, with the call that tries it."""

    TOOLS = "mayatk/mayatk/edit_utils/_edit_utils.py"
    COPIES = "mayatk/mayatk/edit_utils/copies.py"
    BOUNDS = "mayatk/mayatk/edit_utils/_bounds.py"
    FILES = dict(
        _Fixture.FILES,
        **{
            "mayatk/mayatk/__init__.py": (
                'DEFAULT_INCLUDE = {\n    "edit_utils._edit_utils": "*",\n'
                '    "edit_utils.copies->Copies": ["Copies"],\n}\n'
            ),
            "mayatk/mayatk/edit_utils/__init__.py": "",
            "mayatk/mayatk/testing/trial.py": "class Trial:\n    pass\n",
            "pythontk/pythontk/testing/trial.py": "class Trial:\n    pass\n",
            "pythontk/tests/test_trial.py": "def test_t():\n    pass\n",
            TOOLS: _TOOLS,
            "mayatk/mayatk/edit_utils/_cuts.py": (
                "from mayatk.edit_utils._bounds import _BoundsInternal\n\n\nclass _CutInternal(_BoundsInternal):\n"
                "    @classmethod\n    def _cut(cls, objects):\n        return cls._middle(objects)\n"
            ),
            BOUNDS: "class _BoundsInternal:\n    @staticmethod\n    def _middle(objects):\n        return objects[0]\n",
            COPIES: (
                "from mayatk import EditUtils\n\n\n"
                "class Copies:\n    @staticmethod\n    def copy_in_line(objects):\n        return EditUtils._cut(objects)\n\n\n"
                "class CopyParts:\n    @staticmethod\n    @CoreUtils.undoable\n"
                "    def part(objects):\n        return objects\n"
            ),
            "mayatk/tests/run_tests.py": "",
            "mayatk/tests/trials.py": """\
                import maya.cmds as cmds
                import mayatk as mtk
                from mayatk.edit_utils.copies import Copies

                E, OTHER = mtk.EditUtils, 1
                SLICER = E.slice


                def _cut(objects):
                    E.cut_along_axis(objects)


                TRIALS = [
                    mtk.Trial(E.mirror, {"axis": ["x", "y"]}, like=cmds.weld),
                    mtk.Trial(_cut, name="cut_by_hand"),
                    mtk.Trial(E.cut_along_axis),
                    mtk.Trial(tool=Copies.copy_in_line),
                    mtk.Trial(SLICER),
                ]
            """,
            "mayatk/tests/test_trial.py": (
                "import mayatk as mtk\n\ndef test_scenes():\n    mtk.EditUtils\n\n"
                "def test_each_tool():\n    from trials import TRIALS\n"
            ),
        },
    )

    def setUp(self):
        super().setUp()
        # HEAD holds the files as written here, told without a git process.
        head = {path: path.read_text(encoding="utf-8") for path in self.ws.rglob("*.py")}
        patcher = mock.patch.object(at, "at_head", lru_cache(maxsize=None)(lambda repo, path: head.get(path)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def edit(self, old, new, rel=TOOLS):
        path = self.ws / rel
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")
        _clear_caches()
        return self.picks(rel)

    def plan(self, sel, **kwargs):
        cmds = at.commands(sel, workspace=self.ws)
        return at.report(sel, cmds, explain=False, workspace=self.ws, **kwargs)

    def run_said(self, sel, said, code=0, argv=()):
        """A run of *sel* whose mayatk runner writes *said* as its trials' reports."""
        script = (
            "import os, sys; "
            "print('TRIAL_TOOLS=' + os.environ.get('TRIAL_TOOLS', '')); "
            f"open(os.environ.get('TRIAL_REPORT', os.devnull), 'a', encoding='utf-8').write({said!r}); "
            f"print('Total: 3 tests, 0 failures, 0 errors, 0 skipped'); sys.exit({code})"
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = at.run(
                [("mayatk", [sys.executable, "-c", script, *argv], sorted(sel.picks["mayatk"]))],
                workspace=self.ws, sel=sel,
            )
        return got, out.getvalue()

    # --- what is a touched tool
    def test_a_changed_tool_in_the_list_runs_its_trials_alone(self):
        sel, picks = self.edit("return axis\n\n    @classmethod", "return axis or 'x'\n\n    @classmethod")
        self.assertIn("test_trial", picks["mayatk"])
        self.assertEqual(sel.trials, {"mayatk": ["mirror"]})  # not slice, whose argument is named mirror
        plan = self.plan(sel)
        self.assertRegex(plan, r"\$ TRIAL_TOOLS=mirror python mayatk/tests/run_tests.py .*test_trial --no-badge")
        self.assertIn("trial:  mirror  runs with --run", plan)
        # A decorator with arguments, and a tool the list reaches through a function of its own too.
        sel, _ = self.edit("def cut_along_axis(cls, objects):", "def cut_along_axis(cls, objects, amount=1):")
        self.assertEqual(sel.trials, {"mayatk": ["cut_along_axis", "cut_by_hand", "mirror"]})

    def test_a_listed_function_is_a_tool_with_no_undo_wrapper_of_its_own(self):
        sel, _ = self.edit("return EditUtils._cut(objects)", "return EditUtils._cut(list(objects))", self.COPIES)
        self.assertEqual(sel.trials, {"mayatk": ["copy_in_line"]})

    def test_a_tool_with_no_trial_is_said_with_the_call_that_tries_it(self):
        sel, picks = self.edit("def weld(objects):", "def weld(objects, distance=0):")
        self.assertNotIn("test_trial", picks.get("mayatk", {}))
        self.assertIn(
            "trial:  EditUtils.weld  not in the list; try\n"
            "          import mayatk as mtk; print(mtk.Trial(mtk.EditUtils.weld).run())",
            self.plan(sel),
        )
        # What the tool cannot be called without is named, for the caller to fill in.
        sel, _ = self.edit("def weld(objects, distance=0):", "def weld(objects, distance, *, into, snap=False):")
        self.assertIn('print(mtk.Trial(mtk.EditUtils.weld, {"distance": ..., "into": ...}).run())', self.plan(sel))
        # A class the package's root does not publish is imported by the call.
        sel, _ = self.edit("def part(objects):", "def part(objects, count=2):", self.COPIES)
        self.assertIn(
            "import mayatk as mtk; from mayatk.edit_utils.copies import CopyParts; "
            "print(mtk.Trial(CopyParts.part).run())",
            self.plan(sel),
        )

    def test_a_new_tool_is_touched_and_one_only_moved_is_not(self):
        new = "    @staticmethod\n    @CoreUtils.undoable\n    def spin(objects):\n        return objects\n\n"
        sel, _ = self.edit("class EditUtils(_CutInternal):\n", "class EditUtils(_CutInternal):\n    # A note.\n" + new)
        self.assertEqual([tool.name for tool in sel.tools["mayatk"]], ["EditUtils.spin"])

    def test_words_alone_touch_no_tool(self):
        """Bug: an edited docstring or comment ran the tool's trial, its slow scenes included."""
        head = 'def mirror(objects, axis="x"):\n'
        sel, picks = self.edit(head, head + '        """Mirror them."""\n        # Along an axis.\n')
        self.assertEqual((sel.tools, sel.trials), ({}, {}))
        self.assertNotIn("test_trial", picks.get("mayatk", {}))

    def test_a_listed_tool_renamed_or_removed_runs_the_trial_that_names_it(self):
        """Bug: the list still named the tool, and nothing ran to say so."""
        sel, picks = self.edit("def mirror(objects, ", "def mirrored(objects, ")
        self.assertIn("test_trial", picks["mayatk"])
        self.assertEqual(sel.trials, {"mayatk": ["mirror"]})
        self.assertIn("EditUtils.mirrored  not in the list; try", self.plan(sel))
        (self.ws / self.COPIES).unlink()
        _clear_caches()
        with mock.patch.object(at, "known_at_head", lambda pkg, path: True):
            sel, _ = self.picks(self.COPIES)
        self.assertEqual(sel.trials, {"mayatk": ["copy_in_line"]})

    def test_a_helper_reaches_the_listed_tools_of_its_file_that_use_it(self):
        """Through other functions too; a tool the list does not hold is not said for it."""
        sel, _ = self.edit("return objects[::2]", "return objects[1::2]")
        self.assertEqual(sel.trials, {"mayatk": ["slice"]})
        self.assertEqual([tool.name for tool in sel.tools["mayatk"]], ["EditUtils.slice"])
        sel, _ = self.edit("def _halves(objects)", "def _thirds(objects)")  # its caller now breaks
        self.assertEqual(sel.trials, {"mayatk": ["slice"]})

    def test_a_helper_in_a_base_reaches_the_tools_of_the_class_and_those_that_name_it(self):
        """Bug: a tool's work sat in a base's file (``XformUtils`` in ``_pivots.py``), and an edit
        there ran no trial. A method of that name on another class is not it."""
        sel, _ = self.edit("return objects[0]", "return objects[-1]", self.BOUNDS)
        self.assertEqual(sel.trials, {"mayatk": ["copy_in_line", "cut_along_axis", "cut_by_hand"]})
        (self.ws / self.BOUNDS).unlink()
        _clear_caches()
        with mock.patch.object(at, "known_at_head", lambda pkg, path: True):
            sel, _ = self.picks(self.BOUNDS)
        self.assertEqual(sel.trials, {"mayatk": ["copy_in_line", "cut_along_axis", "cut_by_hand"]})
        other = "mayatk/mayatk/edit_utils/other.py"
        _write(self.ws, {other: "class Other:\n    def _middle(self, objects):\n        return self._cut(objects)\n"})
        _clear_caches()
        sel, _ = self.picks(other)
        self.assertEqual((sel.tools, sel.trials), ({}, {}))

    def test_what_is_no_scene_tool_says_nothing(self):
        for old, new in (
            ("def get_axis(objects):", "def get_axis(objects, world=False):"),  # changes no scene
            ("def _weld(objects):", "def _weld(objects, distance=0):"),  # private
            ("def set_symmetry(axis=None):", "def set_symmetry(axis='x'):"),  # is not given objects
            ("def explode(self, objects):", "def explode(self, objects, by=1):"),  # needs an instance
        ):
            with self.subTest(new=new):
                sel, picks = self.edit(old, new)
                self.assertEqual((sel.tools, sel.trials), ({}, {}))
                self.assertNotIn("trial", self.plan(sel).replace("test_trial", ""))

    def test_a_package_with_no_list_says_nothing(self):
        (self.ws / "mayatk/tests/trials.py").unlink()
        sel, _ = self.edit("def weld(objects):", "def weld(objects, distance=0):")
        self.assertEqual(sel.tools, {})

    def test_the_list_runs_whole_for_itself_and_the_trials_own_code_alone(self):
        """Bug: the suite named a class of the edited module, so any edit there ran it whole."""
        sel, picks = self.edit("def get_axis(objects):", "def get_axis(objects, world=False):")
        self.assertEqual(picks, {})
        self.assertIn("No test module reaches these changes.", self.plan(sel))
        sel, _ = self.edit("def mirror(objects, ", "def mirror(objects, pivot=None, ")
        self.assertEqual(sel.trials, {"mayatk": ["mirror"]})
        for own in ("mayatk/tests/trials.py", "mayatk/tests/test_trial.py", "mayatk/mayatk/testing/trial.py"):
            with self.subTest(own=own):
                sel, picks = self.picks(own, self.TOOLS)
                self.assertIn("test_trial", picks["mayatk"])
                self.assertEqual(sel.trials, {})
                self.assertNotIn("TRIAL_TOOLS", self.plan(sel))

    def test_a_change_to_the_engine_says_how_to_run_the_hosts_lists(self):
        sel, picks = self.picks("pythontk/pythontk/testing/trial.py", "pythontk/pythontk/testing/trial.py")
        self.assertNotIn("mayatk", picks)
        command = "python m3trik/scripts/affected_tests.py mayatk/tests/test_trial.py --run"
        self.assertEqual(self.plan(sel).count(command), 1)
        for rels in (["pythontk/tests/test_trial.py"], ["pythontk/pythontk/testing/trial.py", "mayatk/tests/trials.py"]):
            sel, _ = self.picks(*rels)  # not the engine; run by this very change
            self.assertNotIn(command, self.plan(sel))

    def test_a_list_that_does_not_parse_is_said(self):
        """Bug: no trial was picked, and nothing said why."""
        (self.ws / "mayatk/tests/trials.py").write_text("TRIALS = [\n", encoding="utf-8")
        sel, _ = self.edit("def mirror(objects, ", "def mirror(objects, pivot=None, ")
        self.assertIn("note: mayatk: trials.py does not parse, so no tool was tried", self.plan(sel))

    def test_a_trials_name_with_a_space_is_shown_as_it_runs(self):
        self.assertEqual(at._display(["run", "a b"], {"TRIAL_TOOLS": "x,cut by hand"}), 'TRIAL_TOOLS="x,cut by hand" run "a b"')

    def test_many_tools_without_a_trial_are_counted_past_a_few(self):
        new = "".join(
            f"\n    @staticmethod\n    @CoreUtils.undoable\n    def tool_{i}(objects):\n        return objects\n"
            for i in range(at.TRIAL_LINES + 3)
        )
        sel, _ = self.edit("class EditUtils(", f"class More:{new}\n\nclass EditUtils(")
        plan = self.plan(sel)
        self.assertEqual(plan.count("not in the list; try"), at.TRIAL_LINES)
        self.assertIn("and 3 more not in the list", plan)

    def test_tools_of_one_name_are_told_apart(self):
        self.edit(
            "class CopyParts:\n",
            "class CopyParts:\n    @staticmethod\n    @CoreUtils.undoable\n    def weld(objects):\n        return 1\n\n",
            self.COPIES,
        )
        self.edit("def weld(objects):", "def weld(objects, distance=0):")
        sel, _ = self.picks(self.COPIES, self.TOOLS)
        self.assertRegex(self.plan(sel), r"(?s) CopyParts\.weld  .* EditUtils\.weld  ")

    # --- what a run says
    def test_a_run_says_each_trials_result_in_a_line_and_its_faults_under_it(self):
        self.edit("def mirror(objects, ", "def mirror(objects, pivot=None, ")
        self.edit("def cut_along_axis(cls, objects):", "def cut_along_axis(cls, objects, amount=1):")
        sel, _ = self.edit("def weld(objects):", "def weld(objects, distance=0):")
        said = (
            "mirror: 37 scenes, 40 runs in 3.2 s, ok\n"
            "  info  undo     history=skin: one undo does not bring back box (known: Maya's own)\n"
            "cut_along_axis: 37 scenes, 52 runs in 4.0 s, faults\n"
            "  error raised   shown=hidden, data=two shapes: raised RuntimeError: x: y\n"
            "  error alike    unit=m, at=(1, 2): makes something else, where nothing should: 8 points\n"
            "cut_by_hand: 7 scenes, 9 runs in 1.0 s, ok\n"
        )
        code, out = self.run_said(sel, said, code=1)
        self.assertEqual(code, 1, out)
        self.assertIn(
            "trial:  cut_along_axis  37 scenes   2 issues\n"
            "          raised: hidden + two shapes\n"
            "          alike: unit=m + at=(1, 2)\n"
            "        cut_by_hand      7 scenes   ok\n"
            "        mirror          37 scenes   ok\n"
            "        EditUtils.weld  not in the list; try\n"
            "          import mayatk as mtk; print(mtk.Trial(mtk.EditUtils.weld).run())\n",
            out,
        )
        log = Path(re.search(r"full log: (.+)", out).group(1).strip()).read_text(encoding="utf-8")
        self.assertIn("TRIAL_TOOLS=cut_along_axis,cut_by_hand,mirror", log)
        self.assertTrue(out.rstrip().endswith("=== affected tests: FAILED in mayatk ==="), out)

    def test_a_faulty_trial_fails_the_run_and_one_never_run_is_no_pass(self):
        # One second for all of them: a run never reads the report of the one before it.
        stopped = mock.Mock(**{"now.return_value": datetime.datetime(2026, 1, 1)})
        clock = mock.patch.object(at.datetime, "datetime", stopped)
        clock.start()
        self.addCleanup(clock.stop)
        sel, _ = self.edit("def mirror(objects, ", "def mirror(objects, pivot=None, ")
        code, out = self.run_said(sel, "mirror: 3 scenes, 4 runs in 0.1 s, ok\n")
        self.assertEqual(code, 0, out)
        fault = "mirror: 3 scenes, 4 runs in 0.1 s, faults\n  error undo     a plain scene: one undo\n"
        code, out = self.run_said(sel, fault)
        self.assertEqual(code, 1, out)
        self.assertIn("undo: a plain scene", out)
        code, out = self.run_said(sel, "")
        self.assertEqual(code, 1, out)
        self.assertIn("RAN NOTHING in mayatk trial", out)
        code, out = self.run_said(sel, "", argv=("-k", "other"))  # narrowed by the caller
        self.assertEqual(code, 0, out)
        self.assertIn("mirror  left out by -k", out)
        code, out = self.run_said(sel, "", code=1, argv=("-k", "trial"))  # it crashed
        self.assertIn(f"mirror  {at.NO_REPORT}", out)

    def test_a_tool_with_no_trial_never_fails_the_run(self):
        sel, _ = self.edit("def weld(objects):", "def weld(objects, distance=0):")
        sel.add("mayatk", "test_uses_badge", "x")
        code, out = self.run_said(sel, "")
        self.assertEqual(code, 0, out)
        self.assertIn("EditUtils.weld  not in the list; try", out)

    def test_both_hosts_tools_are_told_apart(self):
        sel = at.Selection()
        for pkg, alias in (("mayatk", "mtk"), ("blendertk", "btk")):
            sel.tools[pkg] = [at.SceneTool("EditUtils.mirror", f"{alias}.Trial(...)", ("mirror",))]
        self.assertEqual(
            at.trial_lines(sel, {"mayatk": {"mirror": (37, [])}, "blendertk": {}}),
            ["trial:  mtk.mirror  37 scenes   ok", "        btk.mirror  no report: its run's log says why"],
        )

    def test_the_reports_words_are_the_trials_own(self):
        """The text read here is ``pythontk.testing.TrialReport``'s, as it prints it."""
        at._workspace_pythontk()
        try:
            from pythontk.core_utils.operation_catalog.outcome import Issue
            from pythontk.testing import TrialReport
        except ImportError:
            self.skipTest("no pythontk checkout beside this repo")
        issues = [
            Issue(code="trial.raised", message="raised X: y", severity="error", location="shown=hidden, up=z"),
            Issue(code="trial.others", message="changed kid", severity="error", location="a plain scene"),
            Issue(code="trial.undo", message="known", severity="info", location="history=skin"),
        ]
        said = str(TrialReport(name="mirror", issues=issues, scenes=37, runs=40, seconds=3.21))
        read = (37, ["raised: hidden + up=z", "others: a plain scene"])
        self.assertEqual(at.trial_results(f"{said}\n"), {"mirror": read})
        # Two trials of one name are one line, and the second one's ok hides no fault.
        self.assertEqual(at.trial_results(f"{said}\nmirror: 7 scenes, 9 runs in 1.0 s, ok\n"), {"mirror": read})


class TestPanels(_Fixture):
    """A change to a tool's own files opens that tool's panel, and no other."""

    SLOTS = "tentacle/tentacle/slots/tools"
    LAYOUT = at.check_saved_names.SHARED_LAYOUT
    FILES = dict(
        _Fixture.FILES,
        **{
            "tentacle/tentacle/__init__.py": "",
            "tentacle/tentacle/tcl.py": "class Tcl:\n    pass\n",
            "tentacle/tentacle/ui/tools/bevel.ui": "<ui/>",
            "tentacle/tentacle/ui/tools/shots.ui": "<ui/>",
            "tentacle/tentacle/ui/polygons.ui": "<ui/>",
            f"{SLOTS}/bevel.py": "class BevelSlots:\n    pass\n",
            f"{SLOTS}/send.py": 'class SendSlots:\n    UI_NAME = "send"\n',  # brings its window
            f"{SLOTS}/_send/rows.py": "class SendRows:\n    pass\n",
            f"{SLOTS}/_shots/rows.py": "class Rows:\n    pass\n",
            f"{SLOTS}/_app/host.py": "class Host:\n    pass\n",  # no one tool's own
            f"{SLOTS}/_app/unused.py": "class Unused:\n    pass\n",
            f"{SLOTS}/_shots/files.py": "from .._app.host import Host\n",
            f"{SLOTS}/link.py": "from ._app import host\n",
            "tentacle/tentacle/ui/tools/link.ui": "<ui/>",
            "tentacle/tentacle/slots/polygons.py": "from .tools._app.host import Host\n",
            "tentacle/tests/run_tests.py": "",
            "tentacle/tests/test_every_panel.py": (
                "from tentacle.tcl import Tcl\n\ndef test_each_opens():\n    pass\n"
            ),
            LAYOUT: "<ui/>",
            "uitk/tests/test_bridge_slots.py": "def test_z():\n    pass\n",
            "uitk/tests/test_log_pane.py": "def test_z():\n    pass\n",
            "extapps/extapps/__init__.py": "",
            "extapps/extapps/clock/clock.ui": "<ui/>",
            "extapps/extapps/clock/slots.py": "class ClockSlots:\n    pass\n",
            "extapps/extapps/render/slots.py": 'class RenderSlots:\n    UI_NAME = "render"\n',
            "extapps/tests/run_tests.py": "",
            "extapps/tests/test_every_panel.py": "def test_each_opens():\n    pass\n",
        },
    )

    def panels(self, *rels):
        sel, picks = self.picks(*rels)
        env = at._trial_env(sel, "tentacle")
        return "test_every_panel" in picks.get("tentacle", ()), env

    def test_a_tools_own_files_open_its_panel_alone(self):
        for rel in (f"{self.SLOTS}/bevel.py", "tentacle/tentacle/ui/tools/bevel.ui"):
            with self.subTest(rel=rel):
                self.assertEqual(self.panels(rel), (True, {"PANELS": "bevel"}))
        for rel in (f"{self.SLOTS}/send.py", f"{self.SLOTS}/_send/rows.py"):
            with self.subTest(rel=rel):
                self.assertEqual(self.panels(rel), (True, {"PANELS": "send"}))
        both = self.panels(f"{self.SLOTS}/_shots/rows.py", f"{self.SLOTS}/bevel.py")
        self.assertEqual(both, (True, {"PANELS": "bevel,shots"}))

    def test_a_part_several_tools_share_opens_theirs(self):
        opened = self.panels(f"{self.SLOTS}/_app/host.py")
        self.assertEqual(opened, (True, {"PANELS": "link,shots"}))
        self.assertEqual(self.panels(f"{self.SLOTS}/_app/unused.py"), (False, {}))

    def test_the_shared_layout_opens_each_panel_that_has_no_file_of_its_own(self):
        """Bug: a change to it named no test, though eleven panels are loaded from it.
        Fixed: 2026-12-24"""
        sel, picks = self.picks(self.LAYOUT)
        self.assertEqual(set(picks["uitk"]), {"test_bridge_slots", "test_log_pane"})
        for package, panel in (("tentacle", "send"), ("extapps", "render")):
            with self.subTest(package=package):
                self.assertEqual(set(picks[package]), {"test_every_panel"})
                self.assertEqual(at._trial_env(sel, package), {"PANELS": panel})
        self.assertEqual(sel.notes, [])

    def test_a_change_to_no_tool_opens_none(self):
        self.assertEqual(self.panels("tentacle/tentacle/slots/polygons.py"), (False, {}))

    def test_what_the_suite_itself_reaches_opens_them_all(self):
        rels = ("tentacle/tentacle/tcl.py", f"{self.SLOTS}/bevel.py")
        self.assertEqual(self.panels(*rels), (True, {}))


class TestCommands(_Fixture):
    def test_each_runner_gets_its_own_subset_form_and_no_badge(self):
        sel = at.Selection()
        for pkg, mod in (("uitk", "test_a"), ("mayatk", "test_b"), ("blendertk", "test_c"), ("pythontk", "test_d")):
            sel.add(pkg, mod, "x")
        out = {name: argv[1:] for name, argv, _ in at.commands(sel, k="foo", workspace=self.ws)}
        self.assertEqual(out["uitk"], ["uitk/tests/run_tests.py", "--modules", "test_a", "-k", "foo", "--no-badge"])
        self.assertEqual(out["mayatk"], ["mayatk/tests/run_tests.py", "test_b", "-k", "foo", "--no-badge"])
        self.assertEqual(out["blendertk"], ["blendertk/tests/run_tests.py", "test_c", "--no-badge"])  # no -k there
        self.assertEqual(out["pythontk"], ["pythontk/tests/run_tests.py", "test_d", "-k", "foo", "--no-badge"])

    def test_a_runner_without_k_says_so_instead_of_dropping_it_silently(self):
        _write(self.ws, {"blendertk/tests/test_c.py": "def test_c():\n    pass\n"})
        _clear_caches()
        sel = at.Selection()
        sel.add("blendertk", "test_c", "x")
        cmds = at.commands(sel, k="foo", workspace=self.ws)
        self.assertIn("no -k in this runner", at.report(sel, cmds, explain=False, workspace=self.ws, k="foo"))

    def test_no_gui_keeps_mayatk_off_its_gui_pass(self):
        sel = at.Selection()
        sel.add("mayatk", "test_b", "x")
        (_, argv, _), = at.commands(sel, gui=False, workspace=self.ws)
        self.assertIn("--no-gui-pass", argv)
        (_, argv, _), = at.commands(sel, gui=True, workspace=self.ws)
        self.assertNotIn("--no-gui-pass", argv)

    def test_a_test_of_the_maya_host_runs_in_maya_whatever_its_local_guard(self):
        """Bug: ``test_marking_menu_gui`` gates on its own
        ``_can_run_marking_menu_tests()``, a name the probe list lacked, so a
        ``tcl_maya.py`` change ran it in plain Python: 12/12 skipped, PASS.
        A test that imports the Maya host builds only inside Maya. A test that
        imports ``maya.cmds`` only to rule batch Maya OUT still runs plain.
        Fixed: 2026-10-24"""
        _write(self.ws, {
            "tentacle/tentacle/__init__.py": "",
            "tentacle/tentacle/tcl_maya.py": "class TclMaya:\n    pass\n",
            "tentacle/tests/test_menu_gui.py": (
                "import unittest\n\n"
                "def _can_run_menu_tests():\n"
                "    try:\n        import maya.cmds\n    except ImportError:\n        return False\n"
                "    return True\n\n"
                "@unittest.skipUnless(_can_run_menu_tests(), 'needs Maya')\n"
                "class T(unittest.TestCase):\n"
                "    def test_menu(self):\n"
                "        from tentacle.tcl_maya import TclMaya\n        TclMaya()\n"
            ),
            "tentacle/tests/test_widgets_anywhere.py": (
                "def _can_create_widgets():\n"
                "    try:\n        import maya.cmds as cmds\n    except ImportError:\n        return True\n"
                "    return not cmds.about(batch=True)\n\n"
                "def test_w():\n    assert _can_create_widgets() in (True, False)\n"
            ),
        })
        _clear_caches()
        sel = at.Selection()
        sel.add("tentacle", "test_menu_gui", "x")
        sel.add("tentacle", "test_widgets_anywhere", "x")
        # The mechanism, on a runner that names a host module (tentacle's no longer
        # does: its one launcher has none).
        import dataclasses
        from unittest import mock

        hosted = dataclasses.replace(
            at.RUNNERS["tentacle"], host_modules=("tentacle.tcl_maya",)
        )
        patcher = mock.patch.dict(at.RUNNERS, {"tentacle": hosted})
        patcher.start()
        self.addCleanup(patcher.stop)
        groups = {tuple(mods): argv for _, argv, mods in at.commands(sel, workspace=self.ws)}
        self.assertEqual(set(groups), {("test_widgets_anywhere",), ("test_menu_gui",)})
        self.assertIn("--in-maya", groups[("test_menu_gui",)])
        self.assertNotIn("--in-maya", groups[("test_widgets_anywhere",)])
        (_, argv, _), = at.commands(sel, gui=False, workspace=self.ws)  # --no-gui: plain, one run
        self.assertNotIn("--in-maya", argv)

    def test_a_run_that_executed_no_test_is_not_a_pass(self):
        """Bug: a selected run whose every test skipped (no host) printed PASS
        and exited 0 -- nothing was verified. Fixed: 2026-10-24"""
        _write(self.ws, {"m3trik/tests/test_tool.py": "def test_z():\n    pass\n"})
        _clear_caches()

        def fake(text):
            return ("m3trik", [sys.executable, "-c", f"print({text!r})"], ["test_tool"])

        all_skipped = "Ran 12 tests in 0.000s\n\nOK (skipped=12)\n"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = at.run([fake(all_skipped)], workspace=self.ws)
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn("RAN NOTHING", out.getvalue())
        self.assertNotIn("m3trik: PASS", out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = at.run([fake("Ran 12 tests in 0.000s\n\nOK (skipped=11)\n")], workspace=self.ws)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("m3trik: PASS", out.getvalue())

    def test_an_opt_in_suite_left_off_is_said_off_not_failed(self):
        """Bug: the opt-in importers suite skips unless UNITYTK_REAL_IMPORTERS is set, so
        every run of its own files read RAN NOTHING and exited 1. Fixed: 2026-12-09"""
        from unittest import mock

        _write(self.ws, {"m3trik/tests/test_tool.py": "def test_z():\n    pass\n"})
        _clear_caches()
        row = at.RUNNERS["unity_importers"]
        self.assertEqual(row.opt_in, "UNITYTK_REAL_IMPORTERS")
        argv = [sys.executable, "-c", "print('3 skipped in 0.40s')"]
        for setting, code, said in (("", 0, "OFF"), ("1", 1, "RAN NOTHING")):
            with self.subTest(setting=setting), mock.patch.dict(os.environ, {row.opt_in: setting}):
                if not setting:
                    del os.environ[row.opt_in]
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    got = at.run([("unity_importers", argv, [])], workspace=self.ws)
                self.assertEqual(got, code, out.getvalue())
                self.assertIn(said, out.getvalue())

    @unittest.skipUnless(sys.platform == "win32", "a private desktop is Windows")
    def test_a_runner_runs_on_the_private_desktop(self):
        """No window a test opens -- a tkinter probe, a console, a GUI Maya -- may
        take the user's focus or input: each runner runs on pythontk's private
        desktop, and everything it starts with it."""
        _write(self.ws, {"m3trik/tests/test_tool.py": "def test_z():\n    pass\n"})
        _clear_caches()
        report = (
            "import ctypes; u = ctypes.windll.user32; "
            "d = u.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId()); "
            "b = ctypes.create_unicode_buffer(256); "
            "u.GetUserObjectInformationW(d, 2, b, 512, None); "
            "print('desktop=' + b.value); print('Ran 1 test in 0.0s'); print(); print('OK')"
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = at.run(
                [("m3trik", [sys.executable, "-c", report], ["test_tool"])],
                workspace=self.ws,
            )
        self.assertEqual(code, 0, out.getvalue())
        log = re.search(r"full log: (.+)", out.getvalue()).group(1).strip()
        self.assertIn("desktop=pythontk-hidden", Path(log).read_text(encoding="utf-8"))

    def test_every_runner_tally_counts_its_executed_tests(self):
        """The tallies the runners print, as logged (unittest, the PASSED/Total
        summaries, pytest, blendertk's checks); None when no tally is known."""
        cases = {
            "Ran 12 tests in 0.000s\n\nOK (skipped=12)\n\n"
            "PASSED: 12 tests, 0 passed, 0 failed, 0 errors, 12 skipped (0.00s)\n": 0,
            "Ran 0 tests in 0.000s\n\nOK\n": 0,  # -k matched nothing
            "Ran 3 tests in 0.1s\n\nFAILED (failures=1, skipped=1)\n": 2,
            "Total: 7031 tests, 0 failures, 0 errors, 66 skipped\n": 6965,
            "Total: 6899 checks, 6899 passed, 0 failed across 92 suites (396.5s)\n": 6899,
            "========== 12 skipped in 0.12s ==========\n": 0,
            "19 passed, 40 subtests passed in 0.38s\n": 19,
            "PASSED: 48 passed, 0 failed, 0 skipped\n": 48,
            "no tally here\n": None,
        }
        for text, executed in cases.items():
            self.assertEqual(at.executed(text), executed, text)

    def test_a_passing_digest_names_the_modules_that_only_skipped(self):
        text = ("[WARNING] 1 module(s) contributed only skips: test_gui\n"
                "Ran 4 tests in 0.1s\n\nOK (skipped=2)\n")
        self.assertIn("[WARNING] 1 module(s) contributed only skips: test_gui", at.digest(text, failed=False))

    def test_a_package_without_a_runner_goes_through_pytest(self):
        _write(self.ws, {"m3trik/tests/test_tool.py": "def test_z():\n    pass\n"})
        _clear_caches()
        sel = at.Selection()
        sel.add("m3trik", "test_tool", "x")
        (name, argv, mods), = at.commands(sel, workspace=self.ws)
        self.assertEqual(argv[1:4], ["-m", "pytest", "-q"])
        self.assertTrue(argv[-1].replace("\\", "/").endswith("m3trik/tests/test_tool.py"))

    def test_a_passing_digest_is_the_tally_not_the_slowest_list(self):
        mayatk_tail = (
            "SUMMARY\n  test_x: PASS (3 tests) [1.0s]\nTotal: 3 tests, 0 failures, 0 errors, 0 skipped\n"
            "SLOWEST MODULES\n   1.0s  test_x\n   0.5s  test_y\n   0.4s  test_z\n   0.3s  test_w\n"
        )
        self.assertEqual(at.digest(mayatk_tail, failed=False),
                         ["Total: 3 tests, 0 failures, 0 errors, 0 skipped"])
        unittest_tail = "...\n------\nRan 4 tests in 0.1s\n\nOK\n===\nPASSED: 4 tests, 4 passed\n"
        self.assertEqual(at.digest(unittest_tail, failed=False),
                         ["Ran 4 tests in 0.1s", "OK", "PASSED: 4 tests, 4 passed"])

    def test_a_failing_digest_keeps_the_tail(self):
        text = "\n".join(f"line {i}" for i in range(100))
        self.assertEqual(at.digest(text, failed=True)[-1], "line 99")
        self.assertEqual(len(at.digest(text, failed=True)), 40)

    def test_durations_parse_with_minutes_as_the_bare_unit(self):
        self.assertEqual(at._duration("90s"), 90)
        self.assertEqual(at._duration("45"), 45 * 60)
        self.assertEqual(at._duration("3h"), 3 * 3600)
        with self.assertRaises(Exception):
            at._duration("soon")


class TestOutput(unittest.TestCase):
    def test_a_childs_tail_never_crashes_a_legacy_code_page(self):
        """Bug: a blendertk run's tail held a banner's box drawing ('\\u2551'),
        and printing it to a cp1252 redirect raised UnicodeEncodeError --
        the runner died and the packages after it never ran. Fixed:
        2026-10-21"""
        import io

        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", stream):
            at._tolerant_output()
            print("    ║ FAIL test_scene_exporter.py")
            stream.flush()
        self.assertIn(b"FAIL test_scene_exporter.py", raw.getvalue())


class TestRealWorkspace(unittest.TestCase):
    def setUp(self):
        _clear_caches()
        self.addCleanup(_clear_caches)

    def test_status_badge_selects_its_own_test_module(self):
        module = at.WORKSPACE / "pythontk/pythontk/core_utils/status_badge.py"
        if not module.is_file():
            self.skipTest("no pythontk checkout beside this repo")
        sel = at.select([module])
        self.assertIn("test_status_badge", sel.picks.get("pythontk", {}))

    def test_mayatks_gui_modules_are_read_from_its_runner(self):
        if not (at.WORKSPACE / "mayatk/tests/run_tests.py").is_file():
            self.skipTest("no mayatk checkout beside this repo")
        self.assertIn("test_shot_manifest", at.gui_required())


if __name__ == "__main__":
    unittest.main()

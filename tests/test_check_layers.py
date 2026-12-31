#!/usr/bin/python
# coding=utf-8
"""Tests for check_layers.py -- declared layer order and declared dependencies.

The real workspace must hold against the frozen baseline (the same check as
``--check``); fixture packages prove each rule fires: an undeclared ecosystem
import, an upward import, a peer import, and a subpackage in no declared part.
"""

import contextlib
import io
import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import check_layers as cl  # noqa: E402


def _package(root: Path, files: dict) -> Path:
    repo = root / "pkg"
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    return repo


class TestRealWorkspace(unittest.TestCase):
    def test_no_new_violation_beyond_the_baseline(self):
        violations, problems, strict = cl.scan()
        self.assertEqual(problems, [])
        self.assertEqual({k: v for k, v in strict.items() if v}, {})
        baseline = cl.load_baseline()
        new = {
            pkg: [v for v in found if v not in set(baseline.get(pkg, []))]
            for pkg, found in violations.items()
        }
        self.assertEqual({k: v for k, v in new.items() if v}, {})


class TestWorkspaceBaseline(unittest.TestCase):
    """A baseline describes the workspace it was frozen from, so ``--workspace``
    reads and rewrites that workspace's own copy, never this one's."""

    def setUp(self):
        real = self.real = cl.BASELINE.read_bytes()
        # A regression would rewrite the real baseline before failing: put it back.
        self.addCleanup(
            lambda: cl.BASELINE.read_bytes() == real or cl.BASELINE.write_bytes(real)
        )

    def test_a_workspace_is_judged_against_its_own_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pythontk" / "pythontk").mkdir(parents=True)
            (root / "pythontk" / "pythontk" / "__init__.py").write_text("")
            (root / "pythontk" / "pyproject.toml").write_text(
                '[project]\nname = "pythontk"\n'
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cl.main(["--workspace", str(root), "pythontk"]), 0)
                self.assertEqual(cl.main(["--update", "--workspace", str(root)]), 0)
            self.assertNotIn("[PAID]", out.getvalue())  # this workspace's entries
            self.assertTrue(cl.baseline_file(root).is_file())
            self.assertEqual(cl.BASELINE.read_bytes(), self.real)

    def test_an_update_keeps_the_packages_it_could_not_scan(self):
        """A partial checkout, or a pyproject that does not parse, is not a
        package paid off: its frozen entries stay."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pythontk").mkdir()
            (root / "pythontk" / "pyproject.toml").write_text("[project\n")
            frozen = cl.baseline_file(root)
            frozen.parent.mkdir(parents=True)
            cl.write_baseline({"mayatk": ["a.py -> b"], "pythontk": ["c.py -> d"]}, frozen)
            with contextlib.redirect_stdout(io.StringIO()):
                cl.main(["--update", "--workspace", str(root)])
            self.assertEqual(
                cl.load_baseline(frozen),
                {"mayatk": ["a.py -> b"], "pythontk": ["c.py -> d"]},
            )
        self.assertEqual(cl.BASELINE.read_bytes(), self.real)


class TestRules(unittest.TestCase):
    FILES = {
        "pkg/__init__.py": "",
        "pkg/core/__init__.py": "",
        "pkg/core/base.py": "from pkg.top import tool\n",  # upward
        "pkg/top/__init__.py": "",
        "pkg/top/tool.py": "import pkg.core.base\nimport uitk\n",
        "pkg/core/typed.py": (  # upward, but type-only: not counted
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n    import pkg.top.tool\n"
        ),
        "pkg/peer/__init__.py": "",
        "pkg/peer/x.py": "def f():\n    from pkg.side import y\n",  # peer, deferred
        "pkg/side/__init__.py": "",
        "pkg/side/y.py": "",
        "pkg/templates/t.py": "import mayatk\n",  # exec-template: exempt
    }
    ORDER = [["top"], ["peer", "side"], ["core"]]

    def test_upward_and_peer_imports_are_violations_type_only_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            found = cl.layer_violations(repo, "pkg", self.ORDER)
        self.assertEqual(
            found, {"core/base.py -> pkg.top.tool", "peer/x.py -> pkg.side.y"}
        )

    def test_an_undeclared_ecosystem_import_is_a_violation(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            (repo / "pyproject.toml").write_text(
                '[project]\ndependencies = ["pythontk>=1"]\n'
                '[project.optional-dependencies]\nx = ["unitytk"]\n'
            )
            found = cl.chain_violations(repo, "pkg", ("pythontk", "uitk", "mayatk"))
        self.assertEqual(found, {"top/tool.py -> uitk"})

    def test_an_uncovered_subpackage_is_a_declaration_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            problems = cl.order_problems(repo, "pkg", [["top"], ["core"], ["gone"]])
        joined = " | ".join(problems)
        self.assertIn("'gone' does not exist", joined)
        self.assertIn("'peer' is in no declared part", joined)

    def test_an_unreadable_pyproject_is_a_declaration_problem_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _package(root, self.FILES)
            (repo / "pyproject.toml").write_text(
                "[project]\n<<<<<<< HEAD\nname = 'a'\n=======\n", encoding="utf-8"
            )
            renamed = root / "pythontk"
            repo.rename(renamed)
            (renamed / "pkg").rename(renamed / "pythontk")
            violations, problems, strict = cl.scan(root, ["pythontk"])
        self.assertEqual(violations, {})
        self.assertEqual(len(problems), 1)
        self.assertIn("pythontk: pyproject.toml does not parse", problems[0])

    def test_an_import_through_the_root_counts_as_the_module_it_names(self):
        """The root's export table (``DEFAULT_INCLUDE``) names each name's
        module, so ``from pkg import Tool`` and ``pkg.Tool`` after ``import
        pkg as p`` reach that module's part: an upward import cannot hide
        behind the root. A wildcard entry exports its module's public classes,
        functions and class methods. Added: 2026-12-18"""
        files = {
            "pkg/__init__.py": (
                "DEFAULT_INCLUDE = {\n"
                "    'top.tool': ['Tool'],\n"
                "    'top.wide': '*',\n"
                "    'core.base': 'Base',\n"
                "    'top.fused->Fused': '*',\n"
                "}\n"
            ),
            "pkg/top/__init__.py": "",
            "pkg/top/tool.py": "class Tool: pass\n",
            "pkg/top/wide.py": "class Wide:\n    def reach(self): pass\n",
            "pkg/top/fused.py": "class Part: pass\n",
            "pkg/core/__init__.py": "",
            "pkg/core/base.py": "from pkg import Tool, Base\n",  # upward + own
            "pkg/core/other.py": (
                "import pkg as p\n"
                "def f():\n    return p.Wide, p.reach, p.Base, p.unknown\n"
            ),
            "pkg/core/third.py": "from pkg import Fused\n",  # a namespace alias
            "pkg/core/fourth.py": "from pkg import Part\n",  # a class it fuses
        }
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), files)
            found = cl.layer_violations(repo, "pkg", [["top"], ["core"]])
        self.assertEqual(
            found,
            {
                "core/base.py -> pkg.top.tool",
                "core/other.py -> pkg.top.wide",
                "core/third.py -> pkg.top.fused",
                "core/fourth.py -> pkg.top.fused",
            },
        )

    def test_the_longest_prefix_wins(self):
        self.assertEqual(
            cl.part_of("core/engines/x", ["core", "core/engines"]), "core/engines"
        )
        self.assertIsNone(cl.part_of("corex/y", ["core"]))

    def test_a_file_removed_after_the_listing_is_skipped(self):
        """A scan crashed with FileNotFoundError on a module another session
        removed between the listing and the read: it imports nothing now."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            listed = list(cl.iter_modules(repo, "pkg"))
            (repo / "pkg/core/base.py").unlink()
            with mock.patch.object(cl, "iter_modules", lambda *_: iter(listed)):
                found = cl.layer_violations(repo, "pkg", self.ORDER)
        self.assertEqual(found, {"peer/x.py -> pkg.side.y"})


class TestProductAndRoles(unittest.TestCase):
    """The rules strict from their first file: no other package imports the
    product, and each part of a tool imports only what its role allows."""

    FILES = {
        "pkg/__init__.py": "",
        "pkg/tools/__init__.py": "",
        "pkg/tools/spin/__init__.py": "",
        "pkg/tools/spin/model/__init__.py": "",
        "pkg/tools/spin/model/plan.py": (
            "import pythontk\n"
            "def f():\n    import maya.cmds\n"  # a host, deferred: still counted
        ),
        "pkg/tools/spin/maya.py": "import maya.cmds\nimport mayatk\nimport bpy\n",
        "pkg/tools/spin/blender.py": "import bpy\nimport blendertk\n",
        "pkg/ui/__init__.py": "",
        "pkg/ui/panels/__init__.py": "",
        "pkg/ui/panels/spin/__init__.py": "",
        "pkg/ui/panels/spin/slots.py": (
            "import uitk\nfrom pkg.tools.spin import model\n"
            "from pkg.tools.spin import maya\n"  # a host half in disguise
        ),
        "pkg/slots/__init__.py": "",
        "pkg/slots/normals.py": "import mayatk\n",  # composed: holds
        "pkg/slots/maya/__init__.py": "",
        "pkg/slots/maya/legacy.py": "import maya.cmds\n",  # exempt until merged
        "lib/__init__.py": "",
        "lib/core.py": "def f():\n    from pkg.tools.spin import model\n",
    }
    ROLES = {
        "groups": {
            "maya": ["maya", "pymel", "mayatk"],
            "blender": ["bpy", "bmesh", "mathutils", "blendertk"],
            "halves": ["pkg.tools.*.maya", "pkg.tools.*.blender"],
            "qt": ["qtpy", "uitk"],
        },
        "forbid": {
            "tools/*/model": ["maya", "blender", "halves", "qt"],
            "tools/*/maya": ["blender", "qt"],
            "tools/*/blender": ["maya", "qt"],
            "ui/panels": ["maya", "blender", "halves"],
            "slots": ["maya", "blender", "halves"],
            "slots/maya": [],
        },
    }

    def test_no_other_package_imports_the_product(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            self.assertEqual(
                cl.product_violations(repo, "lib", {"pkg"}),
                {"core.py -> pkg.tools.spin.model"},
            )
            self.assertEqual(cl.product_violations(repo, "pkg", {"pkg"}), set())

    def test_each_part_imports_only_what_its_role_allows(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            found = cl.role_violations(repo, "pkg", self.ROLES)
        self.assertEqual(
            found,
            {
                "tools/spin/model/plan.py -> maya.cmds (tools/*/model)",
                "tools/spin/maya.py -> bpy (tools/*/maya)",
                "ui/panels/spin/slots.py -> pkg.tools.spin.maya (ui/panels)",
                "slots/normals.py -> mayatk (slots)",
            },
        )

    def test_tentacles_slots_reach_a_host_only_through_the_toolkit(self):
        """tentacle's own table: a Slots module -- a composed category or a
        shared tool -- imports no host package and no launcher; it reaches the
        host through ``self.tk``. (tentacle has no per-host halves since the
        2026-10-29 restructure, so the halves rule this replaced has nothing
        left to hold.)"""
        pyproject = cl.WORKSPACE / "tentacle" / "pyproject.toml"
        if not pyproject.is_file():
            self.skipTest("tentacle is not checked out")
        declared = cl.roles(cl.tomllib.loads(pyproject.read_text(encoding="utf-8")))
        files = {
            "tentacle/__init__.py": "",
            "tentacle/slots/__init__.py": "",
            "tentacle/slots/normals.py": "import mayatk\n",
            "tentacle/slots/tools/__init__.py": "",
            "tentacle/slots/tools/spin.py": "import bpy\nimport tentacle.tcl_blender\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            found = cl.role_violations(_package(Path(tmp), files), "tentacle", declared)
        self.assertEqual(
            found,
            {
                "slots/normals.py -> mayatk (slots)",
                "slots/tools/spin.py -> bpy (slots)",
                "slots/tools/spin.py -> tentacle.tcl_blender (slots)",
            },
        )

    def test_a_role_naming_no_group_is_a_declaration_problem(self):
        roles = {"groups": {"qt": ["qtpy"]}, "forbid": {"core": ["qt", "hots"]}}
        self.assertEqual(
            cl.role_problems(roles), ["role 'core' forbids unknown group 'hots'"]
        )

    def test_the_most_specific_role_wins(self):
        forbid = self.ROLES["forbid"]
        self.assertEqual(cl.role_of("slots/maya/legacy", forbid), "slots/maya")
        self.assertEqual(cl.role_of("slots/normals", forbid), "slots")
        self.assertEqual(cl.role_of("tools/spin/model/plan", forbid), "tools/*/model")
        self.assertIsNone(cl.role_of("tools/spin", forbid))
        self.assertTrue(cl.dotted_match("maya.cmds", "maya"))
        self.assertFalse(cl.dotted_match("mayatk", "maya"))
        self.assertTrue(cl.dotted_match("pkg.tools.spin.maya", "pkg.tools.*.maya"))


class TestWebRuntime(unittest.TestCase):
    """The same declaration over a served ES-module runtime: its relative
    imports point down the order, and a ``<folder>/*`` part makes each feature
    a peer of the others."""

    FILES = {
        "pkg/__init__.py": "",
        "pkg/web/__init__.py": "",
        "pkg/web/kernel/math.js": "export const add = (a, b) => a + b;\n",
        "pkg/web/kernel/main.js": (
            "import * as THREE from 'three';\n"  # bare: names no part
            "import { add } from './math.js';\n"
            "import { spin } from '../features/spin.js';\n"  # upward
        ),
        "pkg/web/features/spin.js": (
            "/* an app can import { add } from '../kernel/nowhere.js' */\n"  # comment
            "import {\n  add,\n} from '../kernel/math.js';\n"  # down, multi-line
            "export const spin = 1;\n"
        ),
        "pkg/web/features/rig/rig.js": (
            "export { spin } from '../spin.js';\n"  # peer feature
            "import './model.js';\n"  # its own folder
        ),
        "pkg/web/features/rig/model.js": "",
    }
    ORDER = [["web/features/*"], ["web/kernel"], ["web"]]

    def test_upward_and_peer_imports_are_violations(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            found = cl.layer_violations(repo, "pkg", self.ORDER)
        self.assertEqual(
            found,
            {
                "web/kernel/main.js -> web/features/spin.js",
                "web/features/rig/rig.js -> web/features/spin.js",
            },
        )

    def test_a_module_removed_after_the_listing_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            listed = list(cl.iter_js_modules(repo, "pkg"))
            (repo / "pkg/web/kernel/main.js").unlink()
            with mock.patch.object(cl, "iter_js_modules", lambda *_: iter(listed)):
                found = cl.layer_violations(repo, "pkg", self.ORDER)
        self.assertEqual(found, {"web/features/rig/rig.js -> web/features/spin.js"})

    def test_a_wildcard_part_is_each_child_a_peer(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _package(Path(tmp), self.FILES)
            order = cl.expand_order(repo / "pkg", self.ORDER)
            problems = cl.order_problems(repo, "pkg", self.ORDER)
        self.assertEqual(order[0], ["web/features/rig", "web/features/spin"])
        self.assertEqual(problems, [])


def _scratch(name: str):
    """A scratch folder in the house temp home (``ptk.TempArtifacts``), gone on a
    clean exit and kept for debugging on a failure."""
    pythontk = str(SCRIPTS.parents[1] / "pythontk")
    if pythontk not in sys.path:
        sys.path.insert(0, pythontk)
    from pythontk import TempArtifacts

    return TempArtifacts.scoped(f"check_layers_{name}")


def _unity(root: Path, asmdefs: dict, files: dict = ()) -> None:
    """Write each ``{folder/Name.asmdef: fields}`` (a ``guid`` field becomes its
    ``.meta``) and each ``{path: text}`` under *root*."""
    for rel, fields in asmdefs.items():
        fields = dict(fields)
        guid = fields.pop("guid", None)
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"name": path.stem, "references": [], "autoReferenced": True}
        data.update(fields)
        path.write_text(json.dumps(data, indent=4), encoding="utf-8")
        if guid:
            path.with_name(path.name + ".meta").write_text(
                f"fileFormatVersion: 2\nguid: {guid}\n", encoding="utf-8"
            )
    for rel, text in dict(files).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


def _door(*refs: str, **fields) -> dict:
    door = {
        "references": list(refs),
        "autoReferenced": False,
        "defineConstraints": ["PKG_XRI"],
        "versionDefines": [
            {
                "name": "com.unity.xr.interaction.toolkit",
                "expression": "3.0.0",
                "define": "PKG_XRI",
            }
        ],
    }
    door.update(fields)
    return door


class TestTheRootPartIsTheRootAlone(unittest.TestCase):
    """2026-11-04 review: "." matched every folder, so an assembly in a folder
    no part declares took the monolith's rank and a reference up the order
    passed. "." is the root folder alone."""

    def test_an_undeclared_folder_is_in_no_part(self):
        from pythontk import TempArtifacts

        with TempArtifacts.scoped("check_layers_root_part") as tmp:
            root = Path(tmp.dir_path())
            for rel, name in (("M.asmdef", "M"), ("Core/C.asmdef", "C"), ("Kits/Foo/K.asmdef", "K")):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(json.dumps({"name": name, "references": []}), encoding="utf-8")
            layout = cl.CSharpLayout(root, {"root": ".", "order": [".", "Core"]})
        self.assertEqual(layout.part_of(""), ".")
        self.assertEqual(layout.part_of("Core"), "Core")
        self.assertIsNone(layout.part_of("Kits/Foo"))
        self.assertTrue(any("Kits/Foo/K.asmdef is in no declared C# part" in p for p in layout.problems), layout.problems)


class TestCSharpAssemblies(unittest.TestCase):
    """Rule 5: each asmdef's references point down the declared C# order, never
    across peers, and outside the package only from a door or a test assembly."""

    DECLARED = {
        "root": "Pkg",
        "order": [
            "Features/*/Tests",
            "Features/*/*",
            "Features/*/Editor",
            "Features/*/Runtime",
            "Kernel",
            "Core",
        ],
        "kernel": "Kernel",
    }

    def layout(self, root: Path, asmdefs: dict, files: dict = (), declared=None):
        _unity(root, asmdefs, files)
        return cl.CSharpLayout(root, dict(declared or self.DECLARED))

    def test_references_point_down_and_never_across_peers(self):
        asmdefs = {
            "Pkg/Core/P.Core.asmdef": {"references": ["P.Kernel"], "guid": "c0" * 16},
            "Pkg/Kernel/P.Kernel.asmdef": {"references": ["GUID:" + "C0" * 16]},
            "Pkg/Features/A/Runtime/P.A.Runtime.asmdef": {
                "references": ["P.Kernel", "P.A.Editor"]  # down; up its feature
            },
            "Pkg/Features/A/Editor/P.A.Editor.asmdef": {
                "references": ["P.A.Runtime", "P.B.Runtime"],
                "guid": "ae" * 16,
            },
            "Pkg/Features/B/Runtime/P.B.Runtime.asmdef": {
                "references": ["GUID:" + "ae" * 16]  # another feature's, by GUID
            },
        }
        with _scratch("refs") as tmp:
            layout = self.layout(Path(tmp.dir_path()), asmdefs)
            found = layout.violations()
            problems = layout.problems
        self.assertEqual(problems, [])
        self.assertEqual(
            found,
            {
                "P.Core.asmdef -> P.Kernel (up the order)",
                "P.A.Runtime.asmdef -> P.A.Editor (up the order)",
                "P.A.Editor.asmdef -> P.B.Runtime (a peer)",
                "P.B.Runtime.asmdef -> P.A.Editor (a peer)",
            },
        )

    def test_the_most_specific_pattern_wins(self):
        """``Features/*/Editor`` beats ``Features/*/*`` (the doors), and a door
        may reference its own feature's editor assembly, never another door."""
        asmdefs = {
            "Pkg/Features/A/Editor/P.A.Editor.asmdef": {},
            "Pkg/Features/A/XRI/P.A.XRI.asmdef": _door("P.A.Editor", "P.A.Timeline"),
            "Pkg/Features/A/Timeline/P.A.Timeline.asmdef": _door(),
        }
        with _scratch("specific") as tmp:
            layout = self.layout(Path(tmp.dir_path()), asmdefs)
            self.assertEqual(layout.part_of("Features/A/Editor"), "Features/*/Editor")
            self.assertEqual(layout.part_of("Features/A/XRI/Sub"), "Features/*/*")
            found = layout.violations()
        self.assertEqual(found, {"P.A.XRI.asmdef -> P.A.Timeline (a peer)"})

    def test_an_outside_reference_is_a_doors_alone(self):
        asmdefs = {
            "Pkg/Core/P.Core.asmdef": {},
            "Pkg/Features/A/Runtime/P.A.Runtime.asmdef": {
                "references": ["P.Core", "Unity.InputSystem"]
            },
            "Pkg/Features/A/XRI/P.A.XRI.asmdef": _door(
                "P.A.Runtime", "Unity.XR.Interaction.Toolkit", "GUID:" + "ab" * 16
            ),
            # An almost-door: auto-referenced, so every assembly sees it.
            "Pkg/Features/B/XRI/P.B.XRI.asmdef": _door(
                "Unity.XR.CoreUtils", autoReferenced=True
            ),
            # Its define is not one of its constraints: it compiles without XRI.
            "Pkg/Features/C/XRI/P.C.XRI.asmdef": _door(
                "Unity.XR.Interaction.Toolkit", defineConstraints=[]
            ),
        }
        with _scratch("outside") as tmp:
            found = self.layout(Path(tmp.dir_path()), asmdefs).violations()
        self.assertEqual(
            found,
            {
                "P.A.Runtime.asmdef -> Unity.InputSystem (outside the package)",
                "P.B.XRI.asmdef -> Unity.XR.CoreUtils (outside the package)",
                "P.C.XRI.asmdef -> Unity.XR.Interaction.Toolkit (outside the package)",
            },
        )

    def test_a_test_assembly_may_reference_the_test_framework(self):
        tests = {
            "references": [
                "P.A.Runtime",
                "UnityEngine.TestRunner",
                "GUID:0acc523941302664db1f4e527237feb3",
                "Unity.InputSystem",
            ],
            "overrideReferences": True,
            "precompiledReferences": ["nunit.framework.dll"],
            "defineConstraints": ["UNITY_INCLUDE_TESTS"],
        }
        asmdefs = {
            "Pkg/Features/A/Runtime/P.A.Runtime.asmdef": {
                "references": ["UnityEngine.TestRunner"],
                "precompiledReferences": ["nunit.framework.dll", "Vendor.dll"],
            },
            "Pkg/Features/A/Tests/P.A.Tests.asmdef": tests,
        }
        with _scratch("tests") as tmp:
            layout = self.layout(Path(tmp.dir_path()), asmdefs)
            found = layout.violations()
            shapes = {a.name: a.is_test for a in layout.asmdefs}
        self.assertEqual(shapes, {"P.A.Runtime": False, "P.A.Tests": True})
        framework = "(the test framework outside a test assembly)"
        self.assertEqual(
            found,
            {
                f"P.A.Runtime.asmdef -> UnityEngine.TestRunner {framework}",
                f"P.A.Runtime.asmdef -> nunit.framework.dll {framework}",
                "P.A.Runtime.asmdef -> Vendor.dll (outside the package)",
                "P.A.Tests.asmdef -> Unity.InputSystem (outside the package)",
            },
        )

    def test_the_repos_own_assembly_is_never_referenced_a_door_included(self):
        """The sandbox sits outside the package and nothing uses it; build
        copies and the folders Unity skips are never read."""
        asmdefs = {
            "DevProject/Assets/Sandbox/Sandbox.asmdef": {"guid": "5a" * 16},
            "build/lib/Pkg/Core/P.Core.asmdef": {"references": ["Nowhere"]},
            "Pkg/Core/P.Core.asmdef": {},
            "Pkg/Samples~/Demo/P.Demo.asmdef": {"references": ["Unity.Timeline"]},
            "Pkg/Features/A/XRI/P.A.XRI.asmdef": _door("GUID:" + "5a" * 16),
            "Pkg/Features/A/Runtime/P.A.Runtime.asmdef": {"references": ["Sandbox"]},
        }
        with _scratch("sandbox") as tmp:
            layout = self.layout(Path(tmp.dir_path()), asmdefs)
            found = layout.violations()
            names = sorted(a.name for a in layout.asmdefs)
        self.assertEqual(names, ["P.A.Runtime", "P.A.XRI", "P.Core"])
        self.assertEqual(
            found,
            {
                "P.A.XRI.asmdef -> Sandbox (the repo's own assembly)",
                "P.A.Runtime.asmdef -> Sandbox (the repo's own assembly)",
            },
        )

    def test_the_root_folder_is_a_part(self):
        """An assembly at the root (unitytk's monolith until 0.7.0), its almost-door above it."""
        declared = {
            "root": "templates",
            "order": ["Rig/XR", ".", "Kernel/Editor", "Kernel/Core"],
            "kernel": "Kernel/Editor",
        }
        asmdefs = {
            "templates/P.asmdef": {"references": ["P.Core", "Unity.InputSystem"]},
            "templates/Rig/XR/P.XR.asmdef": _door("P", autoReferenced=True),
            "templates/Kernel/Editor/P.Kernel.asmdef": {
                "references": ["P.Core"],
                "includePlatforms": ["Editor"],
            },
            "templates/Kernel/Core/P.Core.asmdef": {"references": ["P"]},
        }
        with _scratch("root") as tmp:
            layout = self.layout(Path(tmp.dir_path()), asmdefs, declared=declared)
            found = layout.violations()
            problems = layout.problems
            kernel = {a.name: layout.at_or_below_kernel(a) for a in layout.asmdefs}
        self.assertEqual(problems, [])
        self.assertEqual(
            found,
            {
                "P.asmdef -> Unity.InputSystem (outside the package)",
                "P.Core.asmdef -> P (up the order)",
            },
        )
        self.assertEqual(
            kernel, {"P": False, "P.Core": True, "P.Kernel": True, "P.XR": False}
        )

    def test_a_bad_declaration_or_asmdef_is_a_problem(self):
        declared = {
            "root": "Pkg",
            "order": ["Kernel", "Kernel", "Gone"],
            "kernel": "Core",
        }
        asmdefs = {
            "Pkg/Kernel/P.Kernel.asmdef": {},
            "Pkg/Kernel/Sub/P.Kernel.asmdef": {},
            "Pkg/Loose/P.Loose.asmdef": {},
        }
        with _scratch("problems") as tmp:
            root = Path(tmp.dir_path())
            _unity(root, {}, {"Pkg/Kernel/Bad/P.Bad.asmdef": "{ not json"})
            problems = self.layout(root, asmdefs, declared=declared).problems
            missing = cl.CSharpLayout(root, {"root": "Nowhere", "order": ["."]}).problems
        text = "\n".join(problems)
        for expected in (
            "P.Bad.asmdef does not parse",
            "C# parts declared twice: ['Kernel']",
            "declared C# part 'Gone' does not exist",
            "csharp kernel 'Core' is not a declared part",
            "two assemblies are named 'P.Kernel'",
            "Loose/P.Loose.asmdef is in no declared C# part",
        ):
            self.assertIn(expected, text)
        self.assertEqual(len(missing), 1)
        self.assertIn("csharp root 'Nowhere' is not a folder", missing[0])

    def test_the_package_rule_reads_the_declaration_and_names_each_fix(self):
        """Through ``main``: the pyproject table is read, a C# violation fails
        with its fix printed, and ``--update`` freezes it."""
        with _scratch("main") as tmp:
            root = Path(tmp.dir_path())
            repo = root / "unitytk"
            (repo / "unitytk").mkdir(parents=True)
            (repo / "unitytk" / "__init__.py").write_text("")
            (repo / "pyproject.toml").write_text(
                '[project]\nname = "unitytk"\n\n'
                "[tool.m3trik.layers.csharp]\n"
                'root = "com.m3trik.unitytk"\n'
                'order = [".", "Core"]\n',
                encoding="utf-8",
            )
            _unity(
                repo,
                {
                    "com.m3trik.unitytk/P.asmdef": {
                        "references": ["P.Core", "Unity.InputSystem"]
                    },
                    "com.m3trik.unitytk/Core/P.Core.asmdef": {},
                },
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                failed = cl.main(["--workspace", str(root), "unitytk"])
                updated = cl.main(["--update", "--workspace", str(root)])
                passed = cl.main(["--workspace", str(root), "unitytk"])
            frozen = cl.load_baseline(cl.baseline_file(root))
        self.assertEqual((failed, updated, passed), (1, 0, 0))
        self.assertIn(
            "[FAIL] unitytk: P.asmdef -> Unity.InputSystem (outside the package)"
            " -- only a door references an outside package",
            out.getvalue(),
        )
        self.assertEqual(
            frozen,
            {"unitytk": ["P.asmdef -> Unity.InputSystem (outside the package)"]},
        )

    def test_csharp_without_the_declaration_fails_and_no_csharp_skips(self):
        """A deleted or misspelled ``[tool.m3trik.layers.csharp]`` must not switch
        the C# rules off: a package holding an asmdef Unity would import, or
        declaring ``CSHARP_SOURCES`` in its root ``__init__.py``, fails without
        it; one with no C# (or only a ``~`` folder's, which Unity never imports)
        is skipped."""

        def asmdef(repo):
            _unity(repo, {"com.m3trik.unitytk/P.asmdef": {}})

        def sources(repo):
            (repo / "unitytk" / "__init__.py").write_text(
                'CSHARP_SOURCES = ("../com.m3trik.unitytk",)\n'
            )

        def sample_only(repo):
            _unity(repo, {"com.m3trik.unitytk/Samples~/S/S.asmdef": {}})

        results = {}
        cases = {"asmdef": asmdef, "sources": sources, "sample_only": sample_only, "none": None}
        for name, lay in cases.items():
            with _scratch(f"undeclared_{name}") as tmp:
                root = Path(tmp.dir_path())
                repo = root / "unitytk"
                (repo / "unitytk").mkdir(parents=True)
                (repo / "unitytk" / "__init__.py").write_text("")
                (repo / "pyproject.toml").write_text(
                    '[project]\nname = "unitytk"\n\n[tool.m3trik.layers.charp]\n'
                    'root = "com.m3trik.unitytk"\n',
                    encoding="utf-8",
                )
                if lay:
                    lay(repo)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    results[name] = (cl.main(["--workspace", str(root)]), out.getvalue())
        self.assertEqual(
            {name: code for name, (code, _) in results.items()},
            {"asmdef": 1, "sources": 1, "sample_only": 0, "none": 0},
        )
        self.assertIn(
            "[FAIL] declaration: unitytk: holds C# (com.m3trik.unitytk/P.asmdef) but "
            "declares no [tool.m3trik.layers.csharp]",
            results["asmdef"][1],
        )
        self.assertIn(
            "holds C# (CSHARP_SOURCES in unitytk/__init__.py) but declares no",
            results["sources"][1],
        )



class TestNames(unittest.TestCase):
    """Rule 6: knowledge points down as imports do. A package names no
    ecosystem package above it (save its twin) and no application it declared
    it never uses; history, agent maps and exec-templates are not read."""

    def _workspace(self, root: Path) -> None:
        def package(name: str, pyproject: str, files: dict) -> None:
            repo = root / name
            (repo / name).mkdir(parents=True)
            (repo / name / "__init__.py").write_text("")
            (repo / "pyproject.toml").write_text(textwrap.dedent(pyproject))
            for rel, text in files.items():
                path = repo / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(textwrap.dedent(text), encoding="utf-8")

        package("pythontk", '[project]\nname = "pythontk"\n', {
            "pythontk/handoff.py": "# the bridge uitk's panels call\n",
            "tests/test_handoff.py": "# launches tentacle\n",
            "pythontk/CHANGELOG.md": "uitk and mayatk read this now\n",
            "pythontk/templates/run.py": "import mayatk\n",
        })
        package("uitk", '[project]\nname = "uitk"\ndependencies = ["pythontk"]\n', {
            "uitk/panel.py": "import pythontk  # pythontk sits below\n",
        })
        package("mayatk", '[project]\nname = "mayatk"\ndependencies = ["uitk"]\n', {
            "mayatk/mirror.py": "# blendertk mirrors this; pythontk holds the model\n",
        })
        package("unitytk", textwrap.dedent("""\
            [project]
            name = "unitytk"
            dependencies = ["pythontk"]
            [tool.m3trik.names]
            forbid = ["Maya"]
            """), {
            "unitytk/importer.py": "class MayaSurface: pass  # see mayatk\n",
            "unitytk/reader.py": "# reads the record pythontk declares\n",
        })

    def test_each_upward_name_is_a_violation_and_nothing_else_is(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._workspace(root)
            violations, problems, strict = cl.scan(
                root, ["pythontk", "uitk", "mayatk", "unitytk"]
            )
        names = {
            pkg: sorted(v for v in found if v.endswith("(names)"))
            for pkg, found in violations.items()
        }
        self.assertEqual(problems, [])
        self.assertEqual(names["pythontk"], [
            "pythontk/handoff.py names uitk (names)",
            "tests/test_handoff.py names tentacle (names)",
        ])
        self.assertEqual(names["uitk"], [])
        self.assertEqual(names["mayatk"], [])  # its twin and what sits below
        self.assertEqual(names["unitytk"], [
            "unitytk/importer.py names maya (names)",
            "unitytk/importer.py names mayatk (names)",
        ])

    def test_identifiers_split_at_case_and_underscores(self):
        self.assertTrue({"maya", "surface"} <= cl.words("MayaSurface maya_surface"))
        self.assertIn("mayatk", cl.words("import mayatk"))
        self.assertNotIn("maya", cl.words("import mayatk"))
        self.assertIn("unitytk", cl.words("UNITYTK_URP"))

    def test_a_declared_copy_may_name_its_source_and_nothing_else(self):
        """A vendored copy (CODE_STANDARD section 6) names its source in its
        header; ``copies`` lets that file name that one package. Added: 2026-11-04"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._workspace(root)
            app = root / "extapps"
            (app / "extapps" / "unity").mkdir(parents=True)
            (app / "extapps" / "__init__.py").write_text("")
            (app / "pyproject.toml").write_text(
                '[project]\nname = "extapps"\ndependencies = ["uitk"]\n'
                '[tool.m3trik.names]\ncopies = {"unity/_cli.py" = "unitytk"}\n'
            )
            (app / "extapps" / "unity" / "_cli.py").write_text("# the source is unitytk's; mayatk too\n")
            (app / "extapps" / "unity" / "panel.py").write_text("# unitytk reads it\n")
            violations, _problems, _strict = cl.scan(root, ["pythontk", "uitk", "mayatk", "unitytk", "extapps"])
        names = sorted(v for v in violations["extapps"] if v.endswith("(names)"))
        self.assertEqual(names, [
            "extapps/unity/_cli.py names mayatk (names)",
            "extapps/unity/panel.py names unitytk (names)",
        ])

    def test_a_data_file_and_a_shader_source_are_read_for_names(self):
        """A table keyed by an application's name is knowledge as code is,
        and a shader source is what its generated mirrors say: both are read.
        Added: 2026-12-09"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._workspace(root)
            package = root / "unitytk" / "unitytk"
            (package / "factors.json").write_text('{"maya": {"label": "Maya"}}\n')
            (package / "horizon.glsl").write_text("// Maya's convention\n")
            violations, _problems, _strict = cl.scan(root, ["pythontk", "uitk", "mayatk", "unitytk"])
        self.assertIn("unitytk/factors.json names maya (names)", violations["unitytk"])
        self.assertIn("unitytk/horizon.glsl names maya (names)", violations["unitytk"])

    def test_declared_data_may_name_what_it_declares_and_nothing_else(self):
        """A data file that states named applications' own values (a measured
        table, a reader's key) is a declared, optional extension: ``data``
        lets that file, by its repo-relative path, name those words alone.
        Added: 2026-12-09"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._workspace(root)
            repo = root / "unitytk"
            (repo / "pyproject.toml").write_text(textwrap.dedent("""\
                [project]
                name = "unitytk"
                dependencies = ["pythontk"]
                [tool.m3trik.names]
                forbid = ["Maya", "Blender"]
                data = {"unitytk/factors.json" = ["Maya"], "tests/cases.json" = ["Blender"]}
                """))
            (repo / "unitytk" / "factors.json").write_text('{"maya": 1, "blender": 2}\n')
            (repo / "unitytk" / "other.json").write_text('{"maya": 1}\n')
            (repo / "tests").mkdir()
            (repo / "tests" / "cases.json").write_text('{"blender": 1}\n')
            violations, _problems, _strict = cl.scan(root, ["pythontk", "uitk", "mayatk", "unitytk"])
        names = sorted(v for v in violations["unitytk"] if v.endswith("(names)"))
        self.assertEqual(names, [
            "unitytk/factors.json names blender (names)",
            "unitytk/importer.py names maya (names)",
            "unitytk/importer.py names mayatk (names)",
            "unitytk/other.json names maya (names)",
        ])

    def test_a_declaration_whose_file_no_longer_names_it_is_reported(self):
        """A declared name the file has lost, or a file gone, is a permission nothing
        uses: reported, as a frozen pair that left would shrink the baseline.
        Added: 2026-12-09"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._workspace(root)
            repo = root / "unitytk"
            (repo / "pyproject.toml").write_text(textwrap.dedent("""\
                [project]
                name = "unitytk"
                dependencies = ["pythontk"]
                [tool.m3trik.names]
                forbid = ["Maya", "Blender"]
                data = {"unitytk/factors.json" = ["Maya", "Blender"], "unitytk/gone.json" = ["Maya"]}
                """))
            (repo / "unitytk" / "factors.json").write_text('{"maya": 1}\n')
            violations, _problems, _strict = cl.scan(root, ["pythontk", "uitk", "mayatk", "unitytk"])
        stale = sorted(v for v in violations["unitytk"] if "declares" in v)
        self.assertEqual(len(stale), 2, violations["unitytk"])
        self.assertIn("unitytk/factors.json declares blender", stale[0])
        self.assertIn("unitytk/gone.json declares maya", stale[1])

    def test_one_row_may_declare_a_family_of_files(self):
        """A path with ``*`` declares each file it matches, so a new module of the family needs
        no row; a file's own row adds to it. Stale is a name none of them holds.
        Added: 2026-12-24"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._workspace(root)
            repo = root / "unitytk"
            (repo / "pyproject.toml").write_text(textwrap.dedent("""\
                [project]
                name = "unitytk"
                dependencies = ["pythontk"]
                [tool.m3trik.names]
                forbid = ["Maya", "Blender"]
                data = {"unitytk/ma_*.json" = ["Maya"], "unitytk/ma_b.json" = ["Blender"], "unitytk/bl_*.json" = ["Blender"]}
                """))
            for name, text in (("ma_a", '{"maya": 1, "blender": 2}'), ("ma_b", '{"maya": 1, "blender": 2}'), ("bl_a", "{}")):
                (repo / "unitytk" / f"{name}.json").write_text(text + "\n")
            violations, _problems, _strict = cl.scan(root, ["pythontk", "uitk", "mayatk", "unitytk"])
        names = sorted(v for v in violations["unitytk"] if "json" in v)
        self.assertEqual(names, [
            "unitytk/bl_*.json declares blender, which it no longer names: drop it from data (names)",
            "unitytk/ma_a.json names blender (names)",
        ])

    def test_a_names_violation_names_its_fix(self):
        self.assertIn("CODE_STANDARD section 0", cl.layers_fix("a.py names uitk (names)"))
        self.assertEqual(cl.layers_fix("a -> b"), "")

if __name__ == "__main__":
    unittest.main()

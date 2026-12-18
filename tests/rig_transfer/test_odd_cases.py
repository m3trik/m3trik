#!/usr/bin/python
# coding=utf-8
"""What a scene holds that no rig does, carried between Maya and Blender each way.

One Maya scene and one Blender scene of odd cases (hidden each way a screen
hides, names the other app cannot hold, instances, controls as they draw, a
lost texture, a deformer no carrier states...: ``odd_maya.py``,
``odd_blender.py``), each carried by every route:

* **pull**: the real importer opens the scene in its own app and reads it;
* **sent**: the real bridge saves it as the other app's file;
* **file**: the bridge writes a transfer file, read with the other app nowhere
  to be found.

The pulls, and each pulled scene pulled again into its own app (a conversion
of a conversion: each stands alone, so the second is told nothing of the
first), are held to a table of record, ``odd_today.json`` (the matrix's rules:
``RIG_TRANSFER_WRITE=1`` writes it again on purpose). The other two routes are
held to the pull: every route is one writer and one reader, so a scene lands
one way whichever brings it.
"""
import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_rig_transfer as matrix  # noqa: E402 - as a module: its cases stay its own

ptk, section_watch = matrix.ptk, matrix.section_watch

TABLE = HERE / "odd_today.json"
#: The landings the table records: each scene pulled, and that pulled again.
ROUTES = ("there.pull", "back.pull", "there.round", "back.round")


class TestOddCases(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.apps = {"blender": matrix.find_blender(), "maya": matrix.find_mayapy()}
        absent = sorted(app for app, path in cls.apps.items() if not path)
        if absent:
            raise unittest.SkipTest(f"no {' or '.join(absent)} to carry a scene there and back")
        cls.work = Path(ptk.TempArtifacts("odd_cases").dir_path())
        cls.out = cls.work / "out"
        cls.out.mkdir()
        from PIL import Image

        Image.new("RGB", (8, 8), (200, 30, 30)).save(cls.out / "tex.png")
        cls.documents = {}
        at = lambda name: str(cls.out / name)  # noqa: E731
        cls.together(("maya", "make", {}), ("blender", "make", {}))
        sent = cls.together(
            ("maya", "write", {}),
            ("blender", "write", {}),
            ("blender", "land", {"there.pull": ("pull", at("m.ma"), at("m.pulled.blend"))}),
            ("maya", "land", {"back.pull": ("pull", at("b.blend"), at("b.pulled.ma"))}),
        )
        cls.written = {"maya": sent[0], "blender": sent[1]}
        landed = cls.together(
            (
                "blender",
                "land",
                {
                    "there.sent": ("open", at("m.sent.blend"), None),
                    "there.file": ("read", at("m.file.ma"), None),
                    "there.round": ("pull", at("b.pulled.ma"), None),
                },
            ),
            (
                "maya",
                "land",
                {
                    "back.sent": ("open", at("b.sent.ma"), None),
                    "back.file": ("read", at("b.file.ma"), None),
                    "back.round": ("pull", at("m.pulled.blend"), None),
                },
            ),
        )
        cls.landed = {}
        for rows in sent[2:] + landed:
            cls.landed.update(rows)
        if os.environ.get(matrix.WRITE_ENV):
            # One object a line: what a change moved is what its diff shows.
            lines = [
                f" {json.dumps(route)}: {{\n" + ",\n".join(f"  {json.dumps(n)}: {json.dumps(r, sort_keys=True)}" for n, r in sorted(rows.items())) + "\n }"
                for route, rows in sorted(cls.held().items())
            ]
            TABLE.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")

    @classmethod
    def held(cls):
        """The landings the table records."""
        return {route: rows for route, rows in cls.landed.items() if route in ROUTES}

    @classmethod
    def together(cls, *steps):
        """Run *steps* (``(app, step, what it lands)``) at once; their results."""
        with ThreadPoolExecutor(max_workers=len(steps)) as pool:
            return list(pool.map(lambda numbered: cls.step(*numbered), enumerate(steps)))

    @classmethod
    def step(cls, index, what):
        app, step, land = what
        name = f"{app}.{step}.{index}.{len(land)}"
        roots = [r for r in matrix.ROOTS if not (app == "blender" and r.endswith("mayatk"))]
        job = {"step": step, "roots": roots, "out": str(cls.out), "land": land, "results": str(cls.work / f"{name}.json")}
        path = cls.work / f"{name}.job.json"
        path.write_text(json.dumps(job), encoding="utf-8")
        command = (
            [cls.apps[app], "--background", "--factory-startup", "--python", str(HERE / "odd_blender.py"), "--", str(path)]
            if app == "blender"
            else [cls.apps[app], str(HERE / "odd_maya.py"), str(path)]
        )
        proc = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=matrix.child_env(cls.work, name), timeout=matrix.TIMEOUT
        )
        text = proc.stdout.decode("utf-8", errors="replace")
        (cls.work / f"{name}.log").write_text(text, encoding="utf-8")
        if "===STEP OK===" not in text:
            raise RuntimeError(f"{name} (exit {proc.returncode}) did not finish:\n{text[-3000:]}")
        cls.documents[name] = section_watch.said(text)
        return json.loads(Path(job["results"]).read_text(encoding="utf-8"))

    def test_each_pull_holds_to_the_table(self):
        recorded = json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}
        for route, rows in sorted(self.held().items()):
            with self.subTest(route):
                self.assertNotIn("error", rows)
                self.assertEqual(
                    matrix.differences(rows, recorded.get(route, {})),
                    [],
                    f"differs from {TABLE.name}; where that is the change's aim, write it again ({matrix.WRITE_ENV}=1)",
                )

    def test_every_route_lands_as_the_pull_does(self):
        """Added: 2026-12-16"""
        for app, wrote in self.written.items():
            with self.subTest(app):
                self.assertEqual(wrote, {"sent": True, "written": True})
        for way in ("there", "back"):
            for route in ("sent", "file"):
                with self.subTest(f"{way}.{route}"):
                    self.assertNotIn("error", self.landed[f"{way}.{route}"])
                    self.assertEqual(matrix.differences(self.landed[f"{way}.{route}"], self.landed[f"{way}.pull"]), [])

    def test_each_document_holds_what_its_sections_declare(self):
        for name, (_sections, problems) in sorted(self.documents.items()):
            with self.subTest(name):
                self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()

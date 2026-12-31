#!/usr/bin/python
# coding=utf-8
"""Records read under the real importers: glTFast's GLB and Unity's USD importer's USDZ.

The Unity package reads a delivery's records whatever importer made its model
("one player, any importer"), yet its own Edit Mode tests import a GLB only
through a stand-in of theirs (``GlbStandIn``) and a USDZ through none. This
suite proves the reader under the real ones, in a Unity project of its own:

1. **Emission strength** (``Materials.glb``, the Materials sample converted by
   ``MeshConvert.fbx_to_glb``): glTFast shows ``Glow_MAT``'s stated
   ``KHR_materials_emissive_strength`` with the reader silent, or its bare
   factor with the reader naming it (``RenderEffectsActions
   .UnappliedStrengthCode``);
2. **A node's place** (``ArticulatedRig.glb``): each joint that does not slide
   lands where its ``articulation`` record's rest place puts it through
   ``GltfFrame.Default`` -- the X mirror the stand-in assumes;
3. **Placed parts on a USD's model** (``Lightmaps.usdz``: a layer this suite
   writes with pxr at the Lightmaps sample's places, packaged with that
   sample's ``lightmaps`` record and the files it names by
   ``UsdDelivery.package``): the reflection probe the record places stands
   under the imported model at the record's place, as that importer maps the
   file's frame.

In 2 and 3 the reader finds each object the record points at, by its id in the
file and its place in the model.

The C# checks (``ImporterChecks/``, copied with their ``.meta`` files) run in
one batch editor (``ProjectBuilder.test``) in this suite's project: built by
``ProjectBuilder.build(key=KEY)`` as the end-to-end suite builds its own and
kept between runs as that one is, below ``$UNITYTK_TEMP_PROJECTS`` where it is
set. Only that project's manifest names :data:`PACKAGES`, which the maintainer
approved for it alone: never the package's own manifest, its asmdefs or the
owned project.

Opt-in: every test skips unless ``UNITYTK_REAL_IMPORTERS=1`` (the run
downloads the packages); and where Unity or unitytk is missing, saying why.
"""

import json
import logging
import os
import shutil
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)

#: The switch that runs the suite.
ENV = "UNITYTK_REAL_IMPORTERS"
#: Where a test run's Unity projects live; this suite's project goes there.
TEMP_PROJECTS = "UNITYTK_TEMP_PROJECTS"
#: This suite's project's key (``ProjectBuilder.folder``): never the owned one.
KEY = "importers"
#: The outside packages this suite's project alone names, at versions that
#: resolve on Unity 6000.3.
PACKAGES = {"com.unity.cloud.gltfast": "6.21.0", "com.unity.importer.usd": "1.0.0-pre.2"}
USD_PACKAGE = "com.unity.importer.usd"
#: Why the USD check skips (its importer does not resolve or import on the
#: installed Unity), or ``None``: then the USD importer is installed and held.
USD_BLOCKED = None
#: The C# checks' folder, copied in as ``Assets/<name>`` with its ``.meta``.
CHECKS = HERE / "ImporterChecks"
#: The fixture the editor runs.
FIXTURE = "M3trik.Unitytk.ImporterChecks.RealImporterTests"
#: The deliveries' folder under ``Assets`` (the C# checks' ``Deliveries``).
DELIVERIES = "ImporterDeliveries"
#: The Lightmaps sample's places (its GLB's nodes: meters, +Y up), the USD
#: layer's meshes; ``places.json`` hands them to the USD check.
PLACES = {
    "Floor": (0.0, 0.0, 0.0),
    "Box_A": (-1.0, 0.3, -0.4),
    "Box_B": (0.8, 0.2, -0.7),
    "Box_C": (0.3, 0.4, 1.0),
}
#: A cube 0.4 m wide: its corners and its faces, wound outward.
CUBE = (
    [(x, y, z) for z in (-0.2, 0.2) for y in (-0.2, 0.2) for x in (-0.2, 0.2)],
    [0, 2, 3, 1, 4, 5, 7, 6, 0, 4, 6, 2, 1, 3, 7, 5, 0, 1, 5, 4, 2, 6, 7, 3],
)


def deliveries(out: Path, samples: Path) -> list:
    """The files the checks read, written into *out*: the Materials and
    ArticulatedRig samples' GLBs, ``places.json`` and the Lightmaps USDZ
    (none without pxr: the USD check then finds none and says so)."""
    import pythontk as ptk

    made = [
        Path(ptk.MeshConvert.fbx_to_glb(str(samples / name / f"{name}.fbx"), str(out / f"{name}.glb"), overwrite=True, prompt=False))
        for name in ("Materials", "ArticulatedRig")
    ]
    places = out / "places.json"
    places.write_text(json.dumps(PLACES), encoding="utf-8")
    made.append(places)
    try:
        from pxr import Gf, Usd, UsdGeom
    except ImportError as error:
        logger.warning("no USDZ delivered: pxr does not import (%s)", error)
        return made
    fbx = samples / "Lightmaps" / "Lightmaps.fbx"
    media = out / "media"
    media.mkdir()
    ptk.FbxMedia.extract_dependencies(str(fbx), str(media))
    layer = out / "layer" / "Lightmaps.usdc"
    layer.parent.mkdir()
    stage = Usd.Stage.CreateNew(str(layer))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/Lightmaps").GetPrim())
    for name, at in PLACES.items():
        mesh = UsdGeom.Mesh.Define(stage, f"/Lightmaps/{name}")
        mesh.AddTranslateOp().Set(Gf.Vec3d(*at))
        mesh.CreatePointsAttr([Gf.Vec3f(*p) for p in CUBE[0]])
        mesh.CreateFaceVertexCountsAttr([4] * 6)
        mesh.CreateFaceVertexIndicesAttr(CUBE[1])
    stage.GetRootLayer().Save()
    record = ptk.FbxMedia.record(str(fbx), "lightmaps")
    for entry, field in ptk.SceneRecords.LIGHTMAPS.pointers(record):  # the FBX's ids are its own: where each stands in the layer
        entry[field + ptk.RecordSpec.PATH] = [ptk.RecordSpec.place([f"/Lightmaps/{entry[field]}"])]
    packaged = ptk.UsdDelivery.package(str(layer), str(out / "Lightmaps.usdz"), {"lightmaps": json.dumps(record)}, search_dirs=[str(media)])
    made.append(Path(packaged["path"]))
    return made


def install(builder, project: Path, made: list) -> None:
    """Name :data:`PACKAGES` in *project*'s manifest (the USD importer only
    while it is not :data:`USD_BLOCKED`), and copy the checks and *made* in
    afresh."""
    manifest = builder.manifest(project)
    deps = manifest.setdefault("dependencies", {})
    wanted = {n: v for n, v in PACKAGES.items() if not (n == USD_PACKAGE and USD_BLOCKED)}
    changed = any(deps.get(n) != v for n, v in wanted.items()) or any(n in deps for n in set(PACKAGES) - set(wanted))
    for name in set(PACKAGES) - set(wanted):
        deps.pop(name, None)
    deps.update(wanted)
    if changed:
        builder.write_manifest(project, manifest)
    assets = project / "Assets"
    for name in (CHECKS.name, DELIVERIES):
        shutil.rmtree(assets / name, ignore_errors=True)
        (assets / f"{name}.meta").unlink(missing_ok=True)
    shutil.copytree(CHECKS, assets / CHECKS.name)
    shutil.copy2(HERE / f"{CHECKS.name}.meta", assets / f"{CHECKS.name}.meta")
    (assets / DELIVERIES).mkdir()
    for path in made:
        if USD_BLOCKED and path.suffix == ".usdz":
            continue
        shutil.copy2(path, assets / DELIVERIES / path.name)


def cases(outcome: dict) -> dict:
    """``{case name: (result, message)}`` of the run's results file (beside
    its editor log): a passed case's message too, where its numbers are."""
    found = {}
    for case in ET.parse(Path(outcome["log"]).with_name("results.xml")).getroot().iter("test-case"):
        said = case.find("failure")
        if said is None:
            said = case.find("reason")
        found[case.get("name")] = (case.get("result"), ((said.findtext("message") if said is not None else "") or "").strip())
    return found


class Run:
    """The one Unity run every check reads, made on first use."""

    _done = None

    @classmethod
    def get(cls):
        """``(cases, outcome)``.

        Raises:
            unittest.SkipTest: Unity or unitytk is missing.
        """
        if cls._done is None:
            cls._done = cls._run()
        if isinstance(cls._done, str):
            raise unittest.SkipTest(cls._done)
        return cls._done

    @staticmethod
    def _run():
        e2e = str(HERE.parent / "unity_e2e")
        if e2e not in sys.path:
            sys.path.insert(0, e2e)
        import test_sample_twins as harness  # the end-to-end suite's Unity half: its builder and its package

        builder, why = harness.unity_builder()
        if builder is None:
            return why
        import pythontk as ptk

        scratch = ptk.TempArtifacts("unity_importers", policy="scoped")
        try:
            made = deliveries(Path(scratch.dir_path()), harness.PACKAGE / "Samples~")
            base = os.environ.get(TEMP_PROJECTS)
            with mock.patch.dict(os.environ, {builder.ENV_VAR: base} if base else {}):
                project = Path(builder.build(pipeline=harness.PIPELINE, key=KEY, tests=False))
            install(builder, project, made)
            outcome = builder.test(project=str(project), test_filter=FIXTURE)
            return cases(outcome), outcome
        finally:
            scratch.cleanup()


@unittest.skipUnless(os.environ.get(ENV) == "1", f"opt-in: set {ENV}=1 (downloads glTFast and Unity's USD importer into this suite's own project)")
class TestRealImporters(unittest.TestCase):
    """The reader's records under glTFast and Unity's USD importer, one test
    per C# check, from one Unity run. Added: 2026-12-08"""

    def check(self, name: str) -> None:
        found, outcome = Run.get()
        log = f"log: {outcome['log']}"
        self.assertIn(name, found, f"{name} did not run: {outcome['total']} case(s) ran\n{log}")
        result, said = found[name]
        if result in ("Skipped", "Inconclusive"):
            self.skipTest(said)
        self.assertEqual(result, "Passed", f"{name}: {said}\n{log}")
        logger.info("%s: %s", name, said)

    def test_glb_emission_strength_is_shown_or_said(self):
        self.check("GltfastEmissionStrengthIsShownOrSaid")

    def test_glb_joints_land_where_their_record_places_them(self):
        self.check("GltfastLandsEachJointWhereItsRecordPlacesIt")

    def test_usdz_probe_stands_where_its_record_places_it(self):
        if USD_BLOCKED:
            self.skipTest(USD_BLOCKED)
        self.check("UsdImporterHoldsTheProbeWhereTheRecordPlacesIt")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    unittest.main()

#!/usr/bin/python
# coding=utf-8
"""The same space: each record's lengths land on the geometry they describe, in every unit.

``lightmaps`` and ``shadows`` state their lengths in the scene's unit beside a
``unit_scale`` that every reader multiplies back in (Python, C#, JavaScript);
``articulation`` states meters. Until each record moves to meters at its next
version (``.claude/scene_data_design.md``, section C), this holds that path:
the unitytk samples that carry them are delivered from both hosts, their scene
in centimeters and in meters, Y up and Z up -- Maya's working unit cm and m, Y
up and Z up (``twins/_same_space.py``), Blender's ``scale_length`` 0.01 and 1,
Z up (``twins/blender_shadow_plane.py``) -- each export writing its FBX and the
GLB beside it, and every length of each record, times its unit, is checked
against the delivered geometry in meters:

- **in Python** (:class:`TestRecordsMeetTheGeometry`), on the GLB the export
  built (FBX2glTF's reading of the FBX, in meters, +Y up): a shadow plane's
  ground, height, radius and horizon map against its target's mesh and
  contact; the probe's point and box, and the light's place and irradiance,
  where the recipe put them over the floor; each joint's rest against its
  node. The FBX carries the same record (``FbxMedia.record``);
- **in the headless viewer** (:class:`TestTheViewerReadsTheSameSpace`), the
  same GLB in the WebXR page: each plane the shadow rig places from the record
  lands on the quad the DCC drew, the probe stands where the recipe put it,
  and each rig's model poses its joints where their nodes are;
- **in Unity batchmode**, by the twins (``test_sample_twins.py``): the meter
  deliveries (``MayaLightmapsMeters``, ``MayaShadowPlaneMeters``,
  ``BlenderShadowPlaneMeters``) pass their sample's own tests, which read each
  length in meters.

:class:`TestDeliveryGlbsValidate` runs the Khronos glTF Validator on every
GLB: no error, and no warning but those :data:`ACCEPTED_WARNINGS` names.

A disagreement the backlog holds is a row of :data:`KNOWN_DISAGREEMENTS`: its
check must fail as the row states, and fails the run the day it agrees.

Each producer runs once for the module, in an instance this run launches and
waits on (a headless mayapy, a background Blender), never one a person
opened. A test skips, saying why, where its producer, the validator or the
browser runtime is missing (the Linux CI has none of them).
"""

import importlib.util
import json
import logging
import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import test_sample_twins as harness  # noqa: E402 -- the producers, their discovery and the samples' recipes

samples = harness.samples
WORKSPACE = harness.WORKSPACE
logger = logging.getLogger(__name__)

#: Each delivery: ``{name: (producer, recipe, meters per scene unit, up
#: axis)}``. A Maya one is the recipe exported from a scene in that unit
#: (``_same_space.maya``), or built Z up (``_same_space.maya_z_up``); a
#: Blender one (Z up, always) is the twin of its name.
VARIANTS = {
    "MayaLightmaps": ("maya", "lightmaps", 0.01, "y"),
    "MayaLightmapsMeters": ("maya", "lightmaps", 1.0, "y"),
    "MayaLightmapsZUp": ("maya", "lightmaps", 0.01, "z"),
    "MayaShadowPlane": ("maya", "shadow_plane", 0.01, "y"),
    "MayaShadowPlaneMeters": ("maya", "shadow_plane", 1.0, "y"),
    "MayaShadowPlaneZUp": ("maya", "shadow_plane", 0.01, "z"),
    "MayaArticulatedRig": ("maya", "articulated_rig", 0.01, "y"),
    "MayaArticulatedRigMeters": ("maya", "articulated_rig", 1.0, "y"),
    "BlenderShadowPlane": ("blender", "shadow_plane", 0.01, "z"),
    "BlenderShadowPlaneMeters": ("blender", "shadow_plane", 1.0, "z"),
}

#: Meters a length may be off: float32 geometry, six-place records.
TOLERANCE = 1e-4
#: Meters a plane the viewer places may stand off the quad the DCC drew: the
#: page's float32 placement of a quad meters long.
PLACED = 1e-3

#: Meters a shadow plane's source ramps in over: one unit of the rig, and each
#: recipe's scene is made in centimeters -- the same in meters whatever unit
#: the scene is saved in.
RAMP = 0.01

#: The validator's warnings a delivery GLB may carry, ``{code: why}``. None
#: yet: every delivery validates without one.
ACCEPTED_WARNINGS = {}

#: Why each known disagreement stands: a defect the backlog holds.
_PROBE_Z_UP = (
    "Maya's lightmaps record writes a committed probe's point and box in a Z-up scene's axes while it "
    "states +Y up, and the FBX writer turns the geometry upright. BACKLOG: a Z-up Maya scene's lightmaps "
    "probe is recorded in Z-up axes"
)
_RIG_Z_UP = (
    "Maya's Shadow Rig is Y up only (it sets the plane's translateY to the ground, reads a target's "
    "height along Y) and builds in a Z-up scene without a word. BACKLOG: Maya's Shadow Rig in a Z-up scene"
)
#: The backlog entry both unit-relative shadow constants stand under.
_SHADOW_UNITS = "BACKLOG: a shadow plane's ground lift and source ramp are counts of a unit, not lengths"
_LIFT = (
    "the rig lifts its quad 0.01 of the unit it was made in (a centimeter rig: 0.1 mm), a reader 0.01 "
    f"of the record's (a meter record: 1 cm). {_SHADOW_UNITS}"
)
_RAMP = (
    "Blender's rig ramps its source in over one unit of the record (a scene in meters: 1 m), Maya's over "
    f"one unit of the rig (made in centimeters: 1 cm). {_SHADOW_UNITS}"
)
#: Each record a reader finds off its geometry, ``{(variant, half): (said,
#: why)}`` (*half* :attr:`TestRecordsMeetTheGeometry.HALF` or
#: :attr:`TestTheViewerReadsTheSameSpace.HALF`): the check must fail saying
#: *said*. One that passes now is fixed: drop it.
KNOWN_DISAGREEMENTS = {
    ("MayaLightmapsZUp", "python"): ("the probe's capture point", _PROBE_Z_UP),
    ("MayaLightmapsZUp", "viewer"): ("the page's probe", _PROBE_Z_UP),
    ("MayaShadowPlaneZUp", "python"): ("the ground, at the contact", _RIG_Z_UP),
    ("MayaShadowPlaneZUp", "viewer"): ("off the DCC's quad", _RIG_Z_UP),
    ("MayaShadowPlaneMeters", "viewer"): ("lifts a plane off the ground otherwise", _LIFT),
    ("BlenderShadowPlaneMeters", "python"): ("the source's ramp", _RAMP),
}

MAYA_DRIVER = '''\
import importlib, json, os, sys
for root in reversed({roots!r}):
    if root not in sys.path:
        sys.path.insert(0, root)
for folder in ({scripts!r}, {twins!r}):
    if folder not in sys.path:
        sys.path.append(folder)  # the recipes and the twins' helper: last, they shadow nothing
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
cmds.loadPlugin("fbxmaya", quiet=True)
import traceback
import pythontk as ptk
import _same_space
done = {{}}
for name, recipe, unit, up, out in {jobs!r}:
    cmds.file(new=True, force=True)
    # A new scene keeps the session's up axis: each job starts in the recipes' space.
    cmds.upAxis(axis="y", rotateView=True)
    cmds.currentUnit(linear="cm")
    ptk.ShotStore.clear_active()
    os.makedirs(out, exist_ok=True)
    module = importlib.import_module("unity_samples." + recipe)
    try:  # one variant's failure is its own: the others still build
        made = _same_space.maya_z_up(module, out) if up == "z" else _same_space.maya(module, out, unit, glb=True)
        done[name] = list(made)
    except Exception:
        done[name] = {{"error": traceback.format_exc()}}
with open({artifact!r}, "w", encoding="utf-8") as fh:
    json.dump(done, fh)
sys.stdout.flush()
ptk.ProcessExit.hard_exit(0)  # the artifact is the verdict, as the samples' driver's
'''


# ------------------------------------------------------------- the deliveries
class Deliveries:
    """Every variant's FBX and GLB, produced once for the module."""

    _made = None
    scratch = None

    @classmethod
    def get(cls, name: str) -> dict:
        """``{"fbx", "glb"}`` paths of *name*'s delivery.

        Raises:
            unittest.SkipTest: Its producer is not installed.
            AssertionError: Its build failed (the producer's traceback).
        """
        if cls._made is None:
            cls._made = cls._produce()
        made = cls._made[name]
        if isinstance(made, str):
            raise unittest.SkipTest(made)
        if "error" in made:
            raise AssertionError(f"{name}: its build failed:\n{made['error']}")
        return made

    @classmethod
    def _produce(cls) -> dict:
        import pythontk as ptk

        cls.scratch = ptk.TempArtifacts("same_space", policy="scoped")
        root = Path(cls.scratch.dir_path())
        made = {}
        for producer, run in (("maya", cls._maya), ("blender", cls._blender)):
            names = [n for n, variant in VARIANTS.items() if variant[0] == producer]
            find, _run, install = harness.PRODUCERS[producer]
            exe = find()
            if not exe:
                made.update({n: install for n in names})
                continue
            out = root / producer
            out.mkdir()
            for name, files in run(names, out, exe).items():
                if isinstance(files, dict):  # its build failed: the error is the test's to report
                    made[name] = files
                    continue
                fbx = out / name / files[0]
                made[name] = {"fbx": fbx, "glb": fbx.with_suffix(".glb")}
        return made

    @staticmethod
    def _maya(names, out: Path, mayapy: str) -> dict:
        import pythontk as ptk

        artifact = out / "built.json"
        jobs = [(n, *VARIANTS[n][1:], str(out / n)) for n in names]
        script = MAYA_DRIVER.format(
            roots=[str(WORKSPACE / n) for n in samples.CHECKOUTS],
            scripts=str(samples.SCRIPTS),
            twins=str(harness.TWINS),
            jobs=jobs,
            artifact=str(artifact),
        )
        ptk.ScriptRunner.run_script_to_artifact(
            mayapy,
            script,
            artifact=str(artifact),
            timeout=harness.TIMEOUT,
            script_prefix="same_space",
            env=dict(ptk.AppLauncher.process_environ(), **samples.CHILD_ENV),
        )
        return json.loads(artifact.read_text(encoding="utf-8"))

    @staticmethod
    def _blender(names, out: Path, blender: str) -> dict:
        twins = harness.twins()
        return harness.run_blenders([twins[n] for n in names], out, blender, glb=True)

    @classmethod
    def cleanup(cls) -> None:
        if cls.scratch is not None:
            cls.scratch.cleanup()
        cls._made = cls.scratch = None


def tearDownModule():
    Deliveries.cleanup()


# ------------------------------------------------------------------ geometry
class Glb:
    """A delivered GLB's geometry in meters, +Y up, and its records."""

    def __init__(self, path: Path):
        import pythontk as ptk

        self.reader = ptk.GlbReader.load(str(path))
        self.gltf = self.reader.gltf
        self.nodes = self.gltf.get("nodes") or []

    def record(self, key: str):
        import pythontk as ptk

        return ptk.MeshConvert.glb_record(self.gltf, key)

    def index(self, name: str) -> int:
        """The one node named *name*."""
        found = [i for i, node in enumerate(self.nodes) if node.get("name") == name]
        if len(found) != 1:
            raise AssertionError(f"{len(found)} nodes named {name!r}, not one")
        return found[0]

    def world(self, index: int):
        """Node *index*'s world matrix (row vectors: a point is ``p @ M``)."""
        import numpy as np

        return np.asarray(self.reader.world_matrix(index), float)

    def position(self, index: int):
        return self.world(index)[3, :3]

    def subtree(self, index: int) -> list:
        out, stack = [], [index]
        while stack:
            i = stack.pop()
            out.append(i)
            stack.extend(self.nodes[i].get("children") or [])
        return out

    def points(self, index: int, below: bool = True):
        """World points of the meshes at *index* (and *below* it), meters."""
        import numpy as np

        found = []
        for i in self.subtree(index) if below else [index]:
            mesh = self.nodes[i].get("mesh")
            if mesh is None:
                continue
            world = self.world(i)
            for primitive in self.gltf["meshes"][mesh]["primitives"]:
                local = np.asarray(self.reader.accessor(primitive["attributes"]["POSITION"]), float)
                found.append(np.c_[local, np.ones(len(local))] @ world)
        if not found:
            raise AssertionError(f"no mesh at or below {self.nodes[index].get('name')!r}")
        return np.vstack(found)[:, :3]

    def bounds(self, index: int, below: bool = True):
        p = self.points(index, below)
        return p.min(axis=0), p.max(axis=0)


#: The fields of each record that are lengths in its unit (``unit_scale``),
#: by dotted path below one plane, or the record.
SHADOW_LENGTHS = ("ground", "radius", "height", "fade_height", "source_ramp", "source_size")
#: Record keys whose lengths this module holds.
RECORDS = ("lightmaps", "shadows", "articulation")


def _recipe(name: str):
    """The recipe module *name* (``unity_samples.<name>``)."""
    if str(samples.SCRIPTS) not in sys.path:
        sys.path.append(str(samples.SCRIPTS))
    return importlib.import_module(f"unity_samples.{name}")


class _Checks(unittest.TestCase):
    """Assertions in meters."""

    def near(self, got, want, what: str, tolerance: float = TOLERANCE) -> None:
        got, want = [float(v) for v in _flat(got)], [float(v) for v in _flat(want)]
        self.assertEqual(len(got), len(want), what)
        worst = max((abs(a - b) for a, b in zip(got, want)), default=0.0)
        self.assertLessEqual(worst, tolerance, f"{what}: {[round(v, 6) for v in got]} for {[round(v, 6) for v in want]}")


def _flat(value) -> list:
    """*value* (a number, or nested sequences of them) as one flat list."""
    if isinstance(value, (int, float)) or getattr(value, "ndim", None) == 0:
        return [float(value)]
    return [v for item in value for v in _flat(item)]


def _gap(points, others) -> float:
    """The farthest any of *points* stands from its nearest of *others*."""
    return max(min(max(abs(a - b) for a, b in zip(p, q)) for q in others) for p in points)


# ------------------------------------------------------------------- Python
class TestRecordsMeetTheGeometry(_Checks):
    """Each record's lengths, times its unit, against the delivered GLB's
    geometry; the FBX carries the same record. One test per variant, made
    below. Added: 2026-12-05"""

    HALF = "python"

    def check(self, name: str) -> None:
        import pythontk as ptk

        made = Deliveries.get(name)
        glb = Glb(made["glb"])
        carried = 0
        for key in RECORDS:
            stated = ptk.FbxMedia.record(str(made["fbx"]), key)
            record = glb.record(key)
            self.assertEqual(bool(stated), bool(record), f"{name}: the FBX and the GLB disagree on carrying {key}")
            if not record:
                continue
            self.assertEqual(_lengths(key, stated), _lengths(key, record), f"{name}: the GLB's {key} lengths are the FBX's")
            getattr(self, f"_{key}")(name, glb, record)
            carried += 1
        self.assertTrue(carried, f"{name}: no record with a length")

    def _shadows(self, name: str, glb: Glb, record: dict) -> None:
        unit = float(record["unit_scale"])
        self.assertAlmostEqual(unit, VARIANTS[name][2], places=6, msg=f"{name}: the record states the scene's unit")
        for plane in record["planes"]:
            label = f"{name} {plane['name']}"
            contact = glb.index(plane["contact"])
            lo, hi = glb.bounds(_parent(glb, contact))  # the target: the contact hangs under it
            at = glb.position(contact)
            # The contact stands under the target, at the footprint's center, on the ground.
            self.near(plane["ground"] * unit, at[1], f"{label}: the ground, at the contact")
            self.near(plane["ground"] * unit, lo[1], f"{label}: the ground, under the target")
            self.near(plane["height"] * unit, hi[1] - at[1], f"{label}: the target's height over its contact")
            self.near(plane["radius"] * unit, 0.5 * math.hypot(hi[0] - lo[0], hi[2] - lo[2]), f"{label}: half the footprint's diagonal")
            self.near([(lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2], [at[0], at[2]], f"{label}: the contact, at the footprint's center")
            horizon = plane["horizon"]
            self.assertGreaterEqual(
                horizon["height_scale"] * unit, plane["height"] * unit - TOLERANCE, f"{label}: the horizon map spans the target's height"
            )
            # The map's footprint covers the target's, and is no wider than its padded diagonal.
            half = max(abs(v) for v in horizon["bounds"]) * unit
            self.assertGreaterEqual(half, max(hi[0] - lo[0], hi[2] - lo[2]) / 2 - TOLERANCE, f"{label}: the horizon map covers the footprint")
            self.assertLessEqual(half, 1.5 * plane["radius"] * unit, f"{label}: the horizon map's footprint, in the record's unit")
            self.near(plane["source_ramp"] * unit, RAMP, f"{label}: the source's ramp")

    def _lightmaps(self, name: str, glb: Glb, record: dict) -> None:
        import pythontk as ptk

        recipe = _recipe("lightmaps")
        cm = 0.01
        unit = float(record["unit_scale"])
        self.assertAlmostEqual(unit, VARIANTS[name][2], places=6, msg=f"{name}: the record states the scene's unit")
        lo, hi = glb.bounds(glb.index("Floor"))
        floor = lo[1]
        self.near([lo[0], hi[0], lo[2], hi[2], hi[1]], [-recipe.FLOOR * cm / 2, recipe.FLOOR * cm / 2] * 2 + [floor], f"{name}: the floor")
        for box, size, (x, z), _material in recipe.BOXES:
            b_lo, b_hi = glb.bounds(glb.index(box))
            self.near((b_lo + b_hi) / 2, [x * cm, floor + size * cm / 2, z * cm], f"{name}: {box}, on the floor")
        probe = record["probe"]
        self.near([c * unit for c in probe["position"]], [c * cm for c in recipe.PROBE_AT], f"{name}: the probe's capture point")
        box = ptk.LightmapRecord.box(probe["box"])
        self.near([c * unit for c in box["min"] + box["max"]], [c * cm for c in recipe.PROBE_BOX[0] + recipe.PROBE_BOX[1]], f"{name}: the probe's box")
        self.near(box["min"][1] * unit, floor, f"{name}: the probe's box stands on the floor")
        lights = ptk.MeshConvert.lights_in_metres(record.get("lights"), unit)
        producer, _recipe_name, _unit, up = VARIANTS[name]
        if (producer, up) == ("maya", "z"):
            # By design: a Z-up Maya scene records no light (LightUtils.specular_lights), its readers taking Y up.
            self.assertFalse(lights, f"{name}: a Z-up Maya scene records no light")
            return
        (lamp,) = lights
        self.near(lamp["position"], [c * cm for c in recipe.LAMP_AT], f"{name}: the lamp")
        # The recipe's lamp gives the floor under it an irradiance of 1.0.
        under = lamp["intensity"] / (lamp["position"][1] - floor) ** 2
        self.assertAlmostEqual(under, 1.0, places=4, msg=f"{name}: the lamp's irradiance on the floor under it, {under}")

    def _articulation(self, name: str, glb: Glb, record: dict) -> None:
        for rig in record["rigs"]:
            joints = rig["joints"]
            for joint in joints:
                label = f"{name} {rig['name']} {joint['name']}"
                node = glb.index(joint["name"])
                if joint["parent"] is not None:
                    self.assertEqual(_parent(glb, node), glb.index(joints[joint["parent"]]["name"]), f"{label}: nested in its parent joint")
                local = glb.nodes[node].get("translation", [0.0, 0.0, 0.0])
                # At the file's own pose: a turn keeps a joint's place; a slide moves it along its axis, within its limits.
                slide = [c for c in joint.get("channels", ()) if c["channel"] in ("tx", "ty", "tz")]
                offset = [a - b for a, b in zip(local, joint["t"])]
                for channel in slide:
                    axis = "xyz".index(channel["channel"][1])
                    self.assertTrue(
                        channel["min"] - TOLERANCE <= offset[axis] <= channel["max"] + TOLERANCE,
                        f"{label}: slid {offset[axis]} m, outside [{channel['min']}, {channel['max']}]",
                    )
                    offset[axis] = 0.0
                self.near(offset, [0.0, 0.0, 0.0], f"{label}: its rest place, in its parent's frame, from its node's")


def _parent(glb: Glb, index: int) -> int:
    parent = glb.reader.parent_of(index)
    if parent is None:
        raise AssertionError(f"{glb.nodes[index].get('name')!r} hangs under no node")
    return parent


def _lengths(key: str, record: dict):
    """*record*'s lengths and unit (``key``'s), what both containers must agree on."""
    if key == "shadows":
        return [record.get("unit_scale")] + [
            [p["name"]] + [p.get(f) for f in SHADOW_LENGTHS] + [p["horizon"]["bounds"], p["horizon"]["height_scale"]]
            for p in record["planes"]
        ]
    if key == "lightmaps":
        probe = record.get("probe") or {}
        return [record.get("unit_scale"), probe.get("position"), probe.get("box"), [light.get("position") for light in record.get("lights") or ()]]
    return [[(j["name"], j["t"], j.get("channels")) for j in rig["joints"]] for rig in record["rigs"]]


# ---------------------------------------------------------------- validator
class TestDeliveryGlbsValidate(unittest.TestCase):
    """Both hosts' delivery GLBs pass the Khronos glTF Validator: no error,
    no warning outside :data:`ACCEPTED_WARNINGS`. Added: 2026-12-05"""

    HALF = "validator"

    def check(self, name: str) -> None:
        import pythontk as ptk

        exe = ptk.GltfValidator.resolve(auto_install=False)
        if not exe:
            self.skipTest("the Khronos glTF Validator is not installed: GltfValidator.resolve(auto_install=True) installs it")
        made = Deliveries.get(name)
        report = ptk.GltfValidator.validate(str(made["glb"]), exe)
        issues = report["issues"]
        self.assertEqual(issues["numErrors"], 0, f"{name}: " + "\n".join(ptk.GltfValidator.messages(report, 0)))
        warned = sorted(
            {m["code"] for m in issues.get("messages") or () if m.get("severity") == 1} - set(ACCEPTED_WARNINGS)
        )
        self.assertEqual(warned, [], f"{name}: " + "\n".join(ptk.GltfValidator.messages(report, 1)))


# ------------------------------------------------------------------- viewer
#: Reports what the page made of the delivery, at the file's own pose: every
#: shadow plane's quad in MODEL space (the GLB's world), the probe the page
#: placed, and each articulated rig's joints posed from their own reading.
VIEWER_PROBE_JS = """
export default function probe(viewer) {
  const report = { ready: false, errors: [] };
  window.__probe = report;
  const THREE = viewer.THREE;
  const waiters = [];
  viewer.on('frame', () => { for (const fn of waiters.splice(0)) fn(); });
  const frames = (n) => new Promise((resolve) => {
    let left = n;
    const tick = () => { left -= 1; if (left <= 0) resolve(); else waiters.push(tick); };
    waiters.push(tick);
  });
  viewer.on('load', async (detail) => {
    try {
      const model = detail.model;
      await frames(1);
      viewer.setPlaying(false);
      viewer.poseAt(0);
      const shadows = model.userData.shadowRig;
      if (shadows) await shadows.ready;
      await frames(3);
      model.updateMatrixWorld(true);
      const inverse = new THREE.Matrix4().copy(model.matrixWorld).invert();
      report.planes = shadows ? shadows.planes.map((plane) => {
        const local = new THREE.Matrix4();
        if (plane.batch) plane.batch.mesh.getMatrixAt(plane.instance, local);
        else local.copy(inverse).multiply(plane.node.matrixWorld);
        const position = (plane.batch ? plane.batch.mesh : plane.mesh).geometry.getAttribute('position');
        const corners = [];
        for (let i = 0; i < position.count; i += 1) {
          corners.push(new THREE.Vector3().fromBufferAttribute(position, i).applyMatrix4(local).toArray());
        }
        return { name: plane.name, follow: plane.follow, sourceBound: !!plane.source, corners };
      }) : null;
      const probe = viewer.environment.probe;
      report.probe = probe ? { position: probe.position, box: probe.box } : null;
      const rigs = model.userData.articulatedRig;
      report.rigs = rigs ? rigs.rigs.map((rig) => {
        const locals = rig.nodes.map((node) => [node.position.toArray(), node.quaternion.toArray()]);
        const posed = rig.model.pose(rig.model.read(locals));
        return {
          name: rig.record.name,
          joints: rig.nodes.map((node, i) => ({
            name: rig.model.joints[i].name, nested: rig.nested[i], node: locals[i][0], posed: posed[i][0],
          })),
        };
      }) : null;
      report.ready = true;
    } catch (error) {
      report.errors.push(String(error && error.stack || error));
      report.ready = true;
    }
  });
}
"""


#: The module name pythontk's test helpers load under (:func:`_pythontk_conftest`).
HELPERS = "pythontk_tests_conftest"


def _pythontk_conftest():
    """pythontk's test helpers (its browser runtime probe and CDN cache), by
    path. Their conftest sandboxes the process as it loads (``TestSandbox.activate``):
    loaded inside ``TestSandbox.activated``, the sandbox comes down again with
    the block, so the twins' Unity project and the CDN cache stay in the user
    cache."""
    import pythontk as ptk

    name = HELPERS
    if name not in sys.modules:
        path = WORKSPACE / "pythontk" / "tests" / "conftest.py"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        with ptk.TestSandbox.activated():
            spec.loader.exec_module(module)
        sys.modules[name] = module
    return sys.modules[name]


class TestTheHelpersLeaveTheProcessAlone(unittest.TestCase):
    """Loading pythontk's test helpers leaves the process's sandbox as it
    found it: their conftest sandboxes the process as it loads, and the
    twins' Unity project, in the user cache, then resolved inside the
    sandbox's temp root, too deep for URP. Added: 2026-12-05"""

    def test_loading_the_helpers_leaves_the_sandbox_as_it_was(self):
        import pythontk as ptk

        before = ptk.TestSandbox.is_active()
        sys.modules.pop(HELPERS, None)
        _pythontk_conftest()
        self.assertEqual(ptk.TestSandbox.is_active(), before, "pythontk's conftest left its sandbox standing")


class TestTheViewerReadsTheSameSpace(_Checks):
    """The WebXR page reads each delivery's records onto its geometry: the
    shadow rig places every plane on the quad the DCC drew, the probe stands
    where the recipe put it, and each rig poses its joints where they are.
    Added: 2026-12-05"""

    HALF = "viewer"

    def check(self, name: str) -> None:
        try:
            helpers = _pythontk_conftest()
        except ImportError as error:
            self.skipTest(f"pythontk's test helpers do not import: {error}")
        if not helpers.browser_runtime_available():
            self.skipTest("needs playwright + an installed Edge channel")
        made = Deliveries.get(name)
        found = self._load(made["glb"], helpers)
        glb = Glb(made["glb"])
        sample = VARIANTS[name][1]
        if sample == "shadow_plane":
            planes = {p["name"]: p for p in found["planes"] or ()}
            record = glb.record("shadows")
            self.assertEqual(sorted(planes), sorted(p["name"] for p in record["planes"]), f"{name}: one placed plane per plane of the record")
            lifts = []
            for plane in record["planes"]:
                label = f"{name} {plane['name']}"
                drawn = glb.points(glb.index(plane["name"]), below=False)
                placed = planes[plane["name"]]
                self.assertTrue(placed["follow"] and placed["sourceBound"], f"{label}: placed from its source")
                # The quad as the DCC drew it for the file's pose, placed again from the record: the
                # same footprint on the ground, and the same lift off it.
                flat = [[c[0], c[2]] for c in placed["corners"]], [[c[0], c[2]] for c in drawn.tolist()]
                gap = max(_gap(*flat), _gap(*reversed(flat)))
                self.assertLessEqual(gap, PLACED, f"{label}: placed {gap} m off the DCC's quad")
                lifts.append((label, max(c[1] for c in placed["corners"]), float(drawn[:, 1].max())))
            off = [f"{label}: lifted {got} m for the DCC's {want} m" for label, got, want in lifts if abs(got - want) > PLACED]
            self.assertEqual(off, [], f"{name}: the page lifts a plane off the ground otherwise than the DCC")
        elif sample == "lightmaps":
            recipe = _recipe("lightmaps")
            probe = found["probe"]
            self.assertIsNotNone(probe, f"{name}: the page placed no probe")
            self.near(probe["position"], [c * 0.01 for c in recipe.PROBE_AT], f"{name}: the page's probe")
            self.near(probe["box"]["min"] + probe["box"]["max"], [c * 0.01 for c in recipe.PROBE_BOX[0] + recipe.PROBE_BOX[1]], f"{name}: the page's probe box")
        else:
            self.assertTrue(found["rigs"], f"{name}: the page bound no rig")
            for rig in found["rigs"]:
                for joint in rig["joints"]:
                    self.assertTrue(joint["nested"], f"{name} {joint['name']}: nested in its parent joint")
                    self.near(joint["posed"], joint["node"], f"{name} {joint['name']}: posed where its node stands")

    def _load(self, glb: Path, helpers) -> dict:
        """The page's report on *glb* (:data:`VIEWER_PROBE_JS`)."""
        import pythontk as ptk
        from playwright.sync_api import sync_playwright

        probe = Path(Deliveries.scratch.dir_path()) / f"probe_{glb.stem}.js"
        probe.write_text(VIEWER_PROBE_JS, encoding="utf-8")
        # port=0: the default is the production port, which a person's preview tab polls.
        server = ptk.PreviewServer(viewer=True, title="same-space", port=0)
        server.start()
        # The record's scripts before the probe: their load hooks run first.
        for script in ("shadow_rig", "articulated_rig"):
            server.add_script(script)
        server.add_script("probe", str(probe))
        console = []
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel="msedge", headless=True, args=["--enable-unsafe-swiftshader"])
                page = browser.new_page()
                helpers.serve_cdn_from_cache(page)
                page.on("console", lambda m: console.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
                page.on("pageerror", lambda e: console.append(f"[pageerror] {e}"))
                page.goto(server.url, wait_until="domcontentloaded", timeout=120_000)
                page.wait_for_function("() => !!window.__probe", timeout=120_000)
                server.publish(str(glb))
                page.wait_for_function("() => window.__probe.ready === true", timeout=180_000)
                found = page.evaluate("() => window.__probe")
                browser.close()
        finally:
            server.stop()
        self.assertEqual(found["errors"], [], found)
        self.assertEqual(console, [], f"the page logged errors on {glb.name}")
        return found


def _test_for(check_class, name: str):
    known = KNOWN_DISAGREEMENTS.get((name, check_class.HALF))

    def test(self):
        if not known:
            return self.check(name)
        said, why = known
        with self.assertRaises(AssertionError, msg=f"{name}: agrees now: drop it from KNOWN_DISAGREEMENTS ({why})") as caught:
            self.check(name)
        self.assertIn(said, str(caught.exception), f"{name}: fails otherwise than KNOWN_DISAGREEMENTS states")
        logger.info("%s (%s): the known disagreement stands: %s", name, check_class.HALF, why)

    test.__name__ = f"test_{name}"
    producer, recipe, unit, up = VARIANTS[name]
    test.__doc__ = f"{name}: {recipe}, from {producer}, {unit} m per unit, {up.upper()} up."
    return test


for _class in (TestRecordsMeetTheGeometry, TestDeliveryGlbsValidate, TestTheViewerReadsTheSameSpace):
    for _name in VARIANTS:
        setattr(_class, f"test_{_name}", _test_for(_class, _name))
del _class, _name  # a module-level TestCase name is collected again


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    unittest.main()

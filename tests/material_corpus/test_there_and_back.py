#!/usr/bin/python
# coding=utf-8
"""A material there and back across each bridge, held to its source's reading.

The corpus (``test_readers.py``) holds each reader and each builder alone.
This suite holds a hand-off whole. A Maya scene of five materials (maps named
by their type; a packed image read by component and an inverted gloss map,
both named after a product; a cutout read from one image's alpha; and one
with no map at all, every value a hand-off carries set off its default) is

* pulled into Blender, and that .blend pulled back into Maya;
* pushed into Blender, and that .blend pushed back into Maya;
* exported from Blender as a GLB, written as a Maya scene by
  ``ptk.MeshConvert.gltf_to_ma``, and that read by Maya.

The bridge's one script that comes home by itself is held whole too: a room of
two objects and a light is baked in Blender (``BlenderLightmapBake.bake``),
and what the bake sent back is held to what was wired into the Maya scene.

At each stop the materials are read by that app's own ``MatManifest.reading``
and held to the source's, map by map: the channel, the image file on disk, the
output read, the scale and the bias. So a hop writes no image and renames none
wherever the receiving shader builds a map with nodes (Blender's Principled
BSDF, Maya's surface shaders). Maya's default, StingrayPBS, binds images its
engine prepares: there every map must be built, prepared under its name, or
refused by name in the log.

Its values are held the same way (``props``: one name and one unit a value):
at each stop each number the source's shader holds is compared with the one
that stop's shader holds, within :data:`TOLERANCE`, as the two shaders show
them (:func:`shown`). The material with no map crosses by its values alone;
the others prove a value crosses beside a map and never in its place.

Every app is one this run starts and waits on, never one a person opened. A
test skips, saying why, where an app is missing. It lives at the workspace's
level because no toolkit may reach the other's.
"""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from test_readers import ROOTS, find_blender, find_mayapy

TESTS = str(Path(__file__).resolve().parents[1])
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)
import section_watch  # noqa: E402

import pythontk as ptk

#: Seconds one app's step may take.
TIMEOUT = 900
#: The materials of the fixture.
MATERIALS = ("tb_named", "tb_packed", "tb_gloss", "tb_cutout", "tb_flat")
#: Two numbers within this are one: a shader's attribute is a 32-bit float,
#: and a hop may multiply two of them (a base weight into its color, a
#: specular level into OpenPBR's weight).
TOLERANCE = 1e-6
#: The values a StingrayPBS holds, of those a hand-off carries.
GAME_VALUES = ("base_color", "metallic", "roughness", "emission_color", "emission_weight", "opacity")
#: The fixture's images: each a corpus case's image, under the name it wears here.
IMAGES = {
    "tb_BaseColor.png": ("whole_image", "T_BaseColor.png"),
    "tb_Roughness.png": ("inverted", "T_Gloss.png"),
    "tb_Normal.png": ("normal_map", "T_Normal.png"),
    "acme_face.png": ("whole_image", "T_BaseColor.png"),
    "acme_masks.png": ("packed_by_channel", "T_Packed_ORM.png"),
    "acme_skin.png": ("whole_image", "T_BaseColor.png"),
    "acme_gloss.png": ("inverted", "T_Gloss.png"),
    "acme_leaf.png": ("color_and_alpha", "T_Cutout.png"),
}

PREAMBLE = """
import json, logging, os, sys, traceback
for _p in __ROOTS__:
    if _p not in sys.path:
        sys.path.insert(0, _p)


class _Lines(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.INFO)
        self.lines = []

    def emit(self, record):
        line = record.levelname + ": " + record.getMessage()
        if line not in self.lines:
            self.lines.append(line)


def _listen(cls):
    said = _Lines()
    for logger in (cls.logger, logging.getLogger(cls.__module__)):
        logger.addHandler(said)
    return said


def _maps(reading):
    return {
        "maps": list(reading.get("maps") or ()),
        "unread": list(reading.get("unread") or ()),
        "props": dict(reading.get("props") or {}),
    }
"""

MAYA_HEAD = """
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
import pythontk as ptk
import section_watch
from mayatk.mat_utils.mat_manifest import MatManifest

section_watch.watch()

# A pull writes its media into the open project, and mayapy opens the user's own: a throwaway one,
# beside this step's files.
_project = os.path.join(os.path.dirname(os.path.abspath(sys.argv[-1])), "project")
ptk.Workspace.create(_project)
cmds.workspace(_project, openWorkspace=True)


def _read_scene():
    found = {}
    for mat in cmds.ls(materials=True) or []:
        if mat.split(":")[-1].startswith("tb_"):
            found[mat] = dict(_maps(MatManifest.reading(mat)), type=cmds.nodeType(mat))
    return found
"""

BLENDER_HEAD = """
import bpy
import pythontk as ptk
import section_watch
from blendertk.mat_utils.mat_manifest import MatManifest

section_watch.watch()


def _read_scene():
    return {m.name: _maps(MatManifest.reading(m)) for m in bpy.data.materials if m.name.startswith("tb_")}
"""

FIXTURE = PREAMBLE + MAYA_HEAD + """
OUT, TEX, READ = sys.argv[1:4]
cmds.file(new=True, force=True)


def tex(name, raw=False):
    node = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=name.split(".")[0] + "_file")
    cmds.setAttr(node + ".fileTextureName", TEX + "/" + name, type="string")
    if raw:
        cmds.setAttr(node + ".ignoreColorSpaceFileRules", True)
        cmds.setAttr(node + ".colorSpace", "Raw", type="string")
    return node


def material(name, x):
    shader = cmds.shadingNode("standardSurface", asShader=True, name=name)
    group = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=name + "SG")
    cmds.connectAttr(shader + ".outColor", group + ".surfaceShader")
    cube = cmds.polyCube(name=name + "_obj")[0]
    cmds.setAttr(cube + ".translateX", x)
    cmds.sets(cube, edit=True, forceElement=group)
    return shader


# 1. every map named by its type
m = material("tb_named", 0)
cmds.connectAttr(tex("tb_BaseColor.png") + ".outColor", m + ".baseColor")
cmds.connectAttr(tex("tb_Roughness.png", raw=True) + ".outColorR", m + ".specularRoughness")
bump = cmds.shadingNode("bump2d", asUtility=True)
cmds.setAttr(bump + ".bumpInterp", 1)
cmds.connectAttr(tex("tb_Normal.png", raw=True) + ".outAlpha", bump + ".bumpValue")
cmds.connectAttr(bump + ".outNormal", m + ".normalCamera")

# 2. a packed image named after a product, read by component
m = material("tb_packed", 3)
cmds.connectAttr(tex("acme_face.png") + ".outColor", m + ".baseColor")
masks = tex("acme_masks.png", raw=True)
cmds.connectAttr(masks + ".outColorG", m + ".specularRoughness")
cmds.connectAttr(masks + ".outColorB", m + ".metalness")

# 3. a gloss map, inverted into roughness
m = material("tb_gloss", 6)
cmds.connectAttr(tex("acme_skin.png") + ".outColor", m + ".baseColor")
reverse = cmds.shadingNode("reverse", asUtility=True)
cmds.connectAttr(tex("acme_gloss.png", raw=True) + ".outColorR", reverse + ".inputX")
cmds.connectAttr(reverse + ".outputX", m + ".specularRoughness")

# 4. a cutout: one image's color and its alpha
m = material("tb_cutout", 9)
leaf = tex("acme_leaf.png")
cmds.connectAttr(leaf + ".outColor", m + ".baseColor")
for axis in "RGB":
    cmds.connectAttr(leaf + ".outAlpha", m + ".opacity" + axis)


def values(shader, numbers=(), colors=()):
    for attr, number in numbers:
        cmds.setAttr(shader + "." + attr, number)
    for attr, color in colors:
        cmds.setAttr(shader + "." + attr, *color, type="double3")


# 5. no map at all: every value a hand-off carries, each off its default
values(
    material("tb_flat", 12),
    numbers=(
        ("base", 0.75),
        ("metalness", 0.35),
        ("specularRoughness", 0.45),
        ("emission", 2.0),
        ("transmission", 0.15),
        ("specular", 0.65),
        ("specularIOR", 1.33),
        ("coat", 0.55),
        ("coatRoughness", 0.12),
        ("coatIOR", 1.45),
    ),
    colors=(
        ("baseColor", (0.2, 0.4, 0.6)),
        ("emissionColor", (1.0, 0.5, 0.25)),
        ("opacity", (0.5, 0.5, 0.5)),
        ("specularColor", (0.9, 0.8, 0.7)),
        ("coatColor", (0.6, 0.7, 0.8)),
    ),
)
# ... and values beside maps: the packed one's lobes, which no map drives
values(
    "tb_packed",
    numbers=(("coat", 0.55), ("coatRoughness", 0.12), ("specularIOR", 1.33), ("emission", 2.0)),
    colors=(("emissionColor", (1.0, 0.5, 0.25)),),
)

json.dump({"readings": _read_scene(), "log": []}, open(READ, "w"), indent=1)
cmds.file(rename=OUT)
cmds.file(save=True, type="mayaAscii", force=True)
print("===STEP OK===", flush=True)
ptk.ProcessExit.hard_exit(0)
"""

PULL_TO_BLENDER = PREAMBLE + BLENDER_HEAD + """
SRC, OUT, READ = sys.argv[sys.argv.index("--") + 1:][:3]
from blendertk.env_utils.maya_bridge._scene_import import MayaSceneImport
bpy.ops.wm.read_factory_settings(use_empty=True)
said = _listen(MayaSceneImport)
try:
    MayaSceneImport(log_level="INFO").import_scene(SRC, use_cache=False)
    bpy.ops.wm.save_as_mainfile(filepath=OUT)
    json.dump({"readings": _read_scene(), "log": said.lines}, open(READ, "w"), indent=1)
    print("===STEP OK===", flush=True)
except Exception:
    traceback.print_exc()
"""

PULL_TO_MAYA = PREAMBLE + MAYA_HEAD + """
SRC, SHADER, OUT, READ = sys.argv[1:5]
from mayatk.env_utils.blender_bridge._scene_import import BlenderSceneImport
cmds.file(new=True, force=True)
said = _listen(BlenderSceneImport)
try:
    BlenderSceneImport(log_level="INFO").import_scene(
        SRC, use_cache=False, shader_type=SHADER, scene_settings=False
    )
    json.dump({"readings": _read_scene(), "log": said.lines}, open(READ, "w"), indent=1)
    cmds.file(rename=OUT)
    cmds.file(save=True, type="mayaAscii", force=True)
    print("===STEP OK===", flush=True)
except Exception:
    traceback.print_exc()
ptk.ProcessExit.hard_exit(0)
"""

PUSH_TO_BLENDER = PREAMBLE + MAYA_HEAD + """
SRC, OUT = sys.argv[1:3]
from mayatk.env_utils.blender_bridge._blender_bridge import BlenderBridge
cmds.file(SRC, open=True, force=True, prompt=False)
try:
    result = BlenderBridge().save_as(OUT)
    print("save_as:", result, flush=True)
    if result and os.path.isfile(OUT):
        print("===STEP OK===", flush=True)
except Exception:
    traceback.print_exc()
ptk.ProcessExit.hard_exit(0)
"""

PUSH_TO_MAYA = PREAMBLE + BLENDER_HEAD + """
SRC, SHADER, OUT = sys.argv[sys.argv.index("--") + 1:][:3]
from blendertk.env_utils.maya_bridge._maya_bridge import MayaBridge
bpy.ops.wm.open_mainfile(filepath=SRC)
try:
    result = MayaBridge().save_as(OUT, params={"SHADER_TYPE": SHADER})
    print("save_as:", result, flush=True)
    if result and os.path.isfile(OUT):
        print("===STEP OK===", flush=True)
except Exception:
    traceback.print_exc()
"""

READ_BLEND = PREAMBLE + BLENDER_HEAD + """
SRC, READ = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.open_mainfile(filepath=SRC)
json.dump({"readings": _read_scene(), "log": []}, open(READ, "w"), indent=1)
print("===STEP OK===", flush=True)
"""

READ_MA = PREAMBLE + MAYA_HEAD + """
SRC, READ = sys.argv[1:3]
cmds.file(SRC, open=True, force=True, prompt=False)
json.dump({"readings": _read_scene(), "log": []}, open(READ, "w"), indent=1)
print("===STEP OK===", flush=True)
ptk.ProcessExit.hard_exit(0)
"""

EXPORT_GLB = PREAMBLE + BLENDER_HEAD + """
SRC, OUT = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.open_mainfile(filepath=SRC)
bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB")
print("===STEP OK===", flush=True)
"""

PAYLOAD_TO_MAYA = PREAMBLE + MAYA_HEAD + """
SRC, SHADER, READ = sys.argv[1:4]
from mayatk.env_utils.blender_bridge._scene_import import BlenderSceneImport
cmds.file(new=True, force=True)
said = _listen(BlenderSceneImport)
try:
    BlenderSceneImport(log_level="INFO").import_payload(SRC, shader_type=SHADER)
    json.dump({"readings": _read_scene(), "log": said.lines}, open(READ, "w"), indent=1)
    print("===STEP OK===", flush=True)
except Exception:
    traceback.print_exc()
ptk.ProcessExit.hard_exit(0)
"""

BAKE_THERE_AND_BACK = PREAMBLE + MAYA_HEAD + """
READ = sys.argv[1]
from mayatk.env_utils.blender_bridge._blender_bridge import BlenderBridge
from mayatk.env_utils.blender_bridge.blender_lightmap_bake import BlenderLightmapBake
from mayatk.light_utils.lightmap_baker.lightmap_records import LightmapRecords
cmds.file(new=True, force=True)
floor = cmds.polyPlane(name="bk_floor", width=4, height=4, subdivisionsX=2, subdivisionsY=2)[0]
box = cmds.polyCube(name="bk_box")[0]
cmds.move(0, 0.5, 0, box)
shader = cmds.shadingNode("lambert", asShader=True, name="bk_mat")
cmds.select(floor, box)
cmds.hyperShade(assign=shader)
sun = cmds.listRelatives(cmds.directionalLight(name="bk_sun", intensity=1.0), parent=True)[0]
cmds.rotate(-50, 30, 0, sun)
cmds.select(clear=True)
cmds.file(rename=os.path.join(_project, "scenes", "bk_room.ma"))
cmds.file(save=True, type="mayaAscii", force=True)
said = _listen(BlenderBridge)
try:
    sent = cmds.ls(floor, box, long=True)
    result = BlenderLightmapBake().bake(
        objects=sent, resolution=64, samples=4, bounces=1, LIGHTMAP_DEVICE="CPU", LIGHTMAP_DENOISE=False
    ) or {}
    print("bake_lightmaps:", result, flush=True)
    wired = {}
    for node, path in (result.get("reassembled") or {}).items():
        wired[node] = {
            "map": path,
            "on_disk": os.path.isfile(LightmapRecords.lightmap_info(node).get("path") or ""),
            "uv_sets": cmds.polyUVSet(node, query=True, allUVSets=True) or [],
        }
    probe = LightmapRecords.probe() or {}
    readings = {"sent": sent, "output": result.get("output"), "wired": wired, "probe": bool(probe.get("map"))}
    json.dump({"readings": readings, "log": said.lines}, open(READ, "w"), indent=1)
    if result.get("output"):
        print("===STEP OK===", flush=True)
except Exception:
    traceback.print_exc()
ptk.ProcessExit.hard_exit(0)
"""


def key(stated: dict) -> tuple:
    """A stated map as two of them compare: its channel, its file on disk and its path."""
    return (
        stated["channel"],
        os.path.normcase(os.path.realpath(stated["file"])),
        stated.get("output"),
        stated.get("scale"),
        stated.get("bias"),
    )


def short(stated: dict) -> str:
    """A stated map in a line."""
    read = {k: stated[k] for k in ("output", "scale", "bias") if stated.get(k) is not None}
    return f"{stated['channel']}={os.path.basename(stated['file'])}{read or ''}"


def by_material(readings: dict) -> dict:
    """``{a fixture material's own name: its reading}`` (a namespace or an
    importer's suffix dropped)."""
    found = {}
    for name, reading in readings.items():
        base = name.split(":")[-1]
        for known in MATERIALS:
            if base == known or base.startswith((known + ".", known + "_")):
                found.setdefault(known, reading)
    return found


def differences(source: dict, readings: dict) -> list:
    """Where *readings* (a stop's, by scene name) state other maps than
    *source*: a line a material, empty when each reads as its source's."""
    got, lines = by_material(readings), []
    for name, reading in source.items():
        if name not in got:
            lines.append(f"{name}: no such material ({sorted(readings)})")
            continue
        want = sorted(key(m) for m in reading["maps"])
        have = sorted(key(m) for m in got[name]["maps"])
        if want != have:
            lost = [short(m) for m in reading["maps"] if key(m) not in have]
            other = [short(m) for m in got[name]["maps"] if key(m) not in want]
            lines.append(f"{name}: missing {lost}; instead {other}; unread {got[name].get('unread')}")
    return lines


def shown(props: dict) -> dict:
    """A reading's values as two shaders' compare: the base weight folded into
    the base color (a Principled BSDF and a StingrayPBS hold no weight, and
    show the product), and an opacity as one number (a surface shader holds a
    color, read as its mean)."""
    found = {name: number for name, number in props.items() if name != "base_weight"}
    if "base_color" in found:
        weight = float(props.get("base_weight", 1.0))
        found["base_color"] = [component * weight for component in found["base_color"]]
    if "opacity" in found:
        found["opacity"] = ptk.MaterialFamilies.opacity_scalar(found["opacity"])
    return found


def value_differences(source: dict, readings: dict, names=None, materials=None) -> list:
    """Where *readings* (a stop's, by scene name) hold another number than
    *source* for a value its shader holds: a line each, empty when every
    number is its source's within :data:`TOLERANCE`. *names* limits the values
    compared (a shader that holds fewer), *materials* the materials."""
    got, lines = by_material(readings), []
    for name, reading in source.items():
        if materials is not None and name not in materials:
            continue
        want = shown(reading.get("props") or {})
        have = shown((got.get(name) or {}).get("props") or {})
        for value in sorted(want):
            if names is not None and value not in names:
                continue
            a, b = ptk.make_iterable(want[value]), ptk.make_iterable(have.get(value, ()))
            if len(a) != len(b) or any(abs(x - y) > TOLERANCE for x, y in zip(a, b)):
                lines.append(f"{name}: {value} is {have.get(value)}, its source's {want[value]}")
    return lines


class TestThereAndBack(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.apps = {"blender": find_blender(), "mayapy": find_mayapy()}
        absent = sorted(app for app, path in cls.apps.items() if not path)
        if absent:
            raise unittest.SkipTest(f"no {' or '.join(absent)} to carry a material there and back")
        cls.work = Path(ptk.TempArtifacts("material_corpus").dir_path())
        cls.steps = 0
        #: The sections of the documents each app wrote or read, all held to
        #: what they declare (``step``).
        cls.carried = {"blender": set(), "mayapy": set()}
        cls.made = {}
        tex = cls.work / "tex"
        tex.mkdir()
        for name, (case, image) in IMAGES.items():
            written = ptk.MaterialCorpus.write_images(ptk.MaterialCorpus.case(case), str(cls.work / "corpus" / case))
            shutil.copyfile(written[image], tex / name)
        cls.source_ma = cls.path("source.ma")
        cls.source = by_material(cls.step("mayapy", FIXTURE, [cls.source_ma, cls.path("tex"), cls.path("source.json")]))
        if sorted(cls.source) != sorted(MATERIALS):
            raise RuntimeError(f"the fixture reads as {sorted(cls.source)}")
        flat = cls.source["tb_flat"]
        if flat["maps"] or len(flat["props"]) != len(ptk.MaterialFamilies.VALUE_CHANNELS["pbr"]):
            raise RuntimeError(f"the fixture's material of values alone reads as {flat}")

    @classmethod
    def path(cls, name: str) -> str:
        return str(cls.work / name).replace(os.sep, "/")

    @classmethod
    def step(cls, app: str, text: str, args: list, read: str = "") -> dict:
        """Run a child script in *app*; the readings it wrote (the last of
        *args* unless *read* names another file), ``{}`` where it writes none.

        Raises:
            RuntimeError: It did not reach its end (the message carries its log's tail).
        """
        cls.steps += 1
        script = cls.work / f"{cls.steps:02d}.py"
        script.write_text(text.replace("__ROOTS__", repr([*ROOTS, TESTS])), encoding="utf-8")
        exe = cls.apps[app]
        if app == "blender":
            command = [exe, "--background", "--factory-startup", "--python", str(script), "--", *args]
        else:
            command = [exe, str(script), *args]
        env = dict(ptk.AppLauncher.process_environ())
        env.update(PYTHONIOENCODING="utf-8", MAYA_SKIP_USERSETUP_PY="1", MAYA_DEBUG_NO_SAVE_ON_CRASH="1")
        env[ptk.UserConfig.CONFIG_ROOT_ENV_VAR] = str(cls.work / "config")
        # The apps' own scratch goes beside the run's, and the fixture's images are
        # then no scratch of theirs: an importer moves an image it finds in its temp
        # root into the scene's project, which here is a person's.
        env[ptk.TempArtifacts.ROOT_ENV_VAR] = env[ptk.TestSandbox.ROOT_ENV_VAR] = str(cls.work / "temp")
        proc = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, timeout=TIMEOUT
        )
        out = proc.stdout.decode("utf-8", errors="replace")
        (cls.work / f"{cls.steps:02d}.log").write_text(out, encoding="utf-8")
        if "===STEP OK===" not in out:
            raise RuntimeError(f"step {cls.steps} in {app} (exit {proc.returncode}) did not finish:\n{out[-3000:]}")
        sections, problems = section_watch.said(out)
        cls.carried[app] |= sections
        if problems:
            raise AssertionError(f"step {cls.steps} in {app}: a document breaks what its sections declare: {problems}")
        read = read or (args[-1] if args and args[-1].endswith(".json") else "")
        return json.loads(Path(read).read_text(encoding="utf-8"))["readings"] if read else {}

    @classmethod
    def log_of(cls, read: str) -> list:
        return json.loads(Path(read).read_text(encoding="utf-8")).get("log") or []

    @classmethod
    def pulled(cls) -> str:
        """The fixture pulled into Blender, once: the .blend."""
        blend = cls.path("pull.blend")
        if "pull" not in cls.made:
            cls.made["pull"] = cls.step(
                "blender", PULL_TO_BLENDER, [cls.source_ma, blend, cls.path("pull_blender.json")]
            )
        return blend

    @classmethod
    def images(cls) -> list:
        """Every file under the fixture's image folder, as paths from it."""
        tex = cls.work / "tex"
        return sorted(str(found.relative_to(tex)) for found in tex.rglob("*") if found.is_file())

    def assert_documents_held(self) -> None:
        for app, sections in self.carried.items():
            # A ``.ma`` states each material as its own nodes, and names them alone.
            self.assertTrue(sections & {"materials", "scene_materials"}, f"no document was checked in {app}")

    def test_a_pull_there_and_back(self):
        blend = self.pulled()
        self.assertEqual(differences(self.source, self.made["pull"]), [], "pulled into Blender")
        self.assertEqual(value_differences(self.source, self.made["pull"]), [], "pulled into Blender")
        before = self.images()
        back = self.step(
            "mayapy",
            PULL_TO_MAYA,
            [blend, "standard_surface", self.path("pull_back.ma"), self.path("pull_maya.json")],
        )
        self.assertEqual(differences(self.source, back), [], "pulled back into Maya")
        self.assertEqual(value_differences(self.source, back), [], "pulled back into Maya")
        self.assert_documents_held()
        self.assertEqual(self.images(), before, "a shader that builds its maps with nodes is handed no new image")

    def test_a_push_there_and_back(self):
        before = self.images()
        blend = self.path("push.blend")
        self.step("mayapy", PUSH_TO_BLENDER, [self.source_ma, blend])
        there = self.step("blender", READ_BLEND, [blend, self.path("push_blender.json")])
        self.assertEqual(differences(self.source, there), [], "pushed into Blender")
        self.assertEqual(value_differences(self.source, there), [], "pushed into Blender")
        back = self.path("push_back.ma")
        self.step("blender", PUSH_TO_MAYA, [blend, "standard_surface", back])
        here = self.step("mayapy", READ_MA, [back, self.path("push_maya.json")])
        self.assertEqual(differences(self.source, here), [], "pushed back into Maya")
        self.assertEqual(value_differences(self.source, here), [], "pushed back into Maya")
        self.assert_documents_held()
        self.assertEqual(self.images(), before, "a shader that builds its maps with nodes is handed no new image")

    def test_the_gltf_converters_payload_in_maya(self):
        """Maya has no glTF importer of its own; Blender opens the glTF itself."""
        glb, scene = self.path("tb.glb"), self.path("gltf/tb.ma")
        os.makedirs(os.path.dirname(scene), exist_ok=True)
        self.step("blender", EXPORT_GLB, [self.pulled(), glb])
        ptk.MeshConvert.gltf_to_ma(glb, scene, texture_dir=self.path("gltf/tex"), overwrite=True)
        manifest = ptk.MaReading(scene).manifest()  # the file stands alone: its own nodes say what it holds
        self.assertEqual(manifest.version, ptk.HandoffManifest.VERSION)
        self.assertEqual(ptk.TransferSections.problems(manifest), [])
        stated = by_material(
            {
                entry["name"]: {"maps": entry["maps"], "props": entry.get("props") or {}}
                for entry in manifest["materials"]
            }
        )
        self.assertEqual(sorted(stated), sorted(MATERIALS))
        # The material with no map is an entry of the factors glTF holds for it.
        self.assertEqual(stated["tb_flat"]["maps"], [])
        self.assertLessEqual({"base_color", "metallic", "roughness"}, set(stated["tb_flat"]["props"]))
        here = self.step("mayapy", PAYLOAD_TO_MAYA, [scene, "standard_surface", self.path("gltf_maya.json")])
        self.assertEqual(differences(stated, here), [], "the converter's payload in Maya")
        self.assertEqual(value_differences(stated, here), [], "the converter's payload in Maya")

    def test_a_bake_there_and_back(self):
        """A room baked in Blender comes home wired: each object sent reads its
        map through a second UV set, and the scene says what lit it. What the
        bake sent home is the one declared document (``ptk.LightmapReturn``),
        written by its script as its template says."""
        read = self.path("bake.json")
        back = self.step("mayapy", BAKE_THERE_AND_BACK, [read])
        log = self.log_of(read)
        self.assertEqual(sorted(back["wired"]), sorted(back["sent"]), log)
        for node, landed in back["wired"].items():
            with self.subTest(node=node):
                self.assertTrue(landed["on_disk"], landed)
                self.assertEqual(len(landed["uv_sets"]), 2, landed)
        self.assertTrue(back["probe"], "the room's reflection probe was recorded")
        self.assertIn("INFO: Bake lighting: 1 imported light(s)", log)
        self.assertFalse([line for line in log if line.startswith(("WARNING", "ERROR"))], log)
        returned = ptk.Sidecar.read(back["output"], ptk.LightmapReturn.SPEC)
        self.assertIsNone(returned.refused)
        self.assertEqual(sorted(returned), ["lighting", "meshes", "objects", "probe", "version", "versions"])
        self.assertEqual(ptk.LightmapReturn.problems(returned), [])
        self.assertEqual(sorted(entry["node"] for entry in returned["objects"].values()), sorted(back["sent"]))

    def _stingray(self) -> tuple:
        """The pull back into Maya on its default shader: ``(readings, log)``."""
        if "stingray" not in self.made:
            read = self.path("pull_stingray.json")
            readings = self.step(
                "mayapy",
                PULL_TO_MAYA,
                [self.pulled(), "stingray", self.path("pull_stingray.ma"), read],
            )
            type(self).made["stingray"] = (by_material(readings), self.log_of(read))
        readings, log = self.made["stingray"]
        types = {reading.get("type") for reading in readings.values()}
        if types != {"StingrayPBS"}:
            self.skipTest(f"this Maya built {sorted(types)}, not StingrayPBS")
        return readings, log

    def test_the_default_shader_builds_prepares_or_refuses_every_map(self):
        """StingrayPBS binds one whole image an input, which its engine
        prepares for it: a map is read back as stated, read back on its
        channel from the image the engine prepared under its name, or refused
        by name in the log. None is lost without a word."""
        readings, log = self._stingray()
        unaccounted = []
        for name, reading in self.source.items():
            back = {m["channel"]: m for m in readings[name]["maps"]}
            for stated in reading["maps"]:
                refused = any(
                    line.startswith("WARNING") and f"{name}: {stated['channel']}:" in line for line in log
                )
                if stated["channel"] not in back and not refused:
                    unaccounted.append(f"{name}: {short(stated)}")
        self.assertEqual(unaccounted, [], "\n".join(log))
        # What its engine cannot prepare from a name is said: a product's packed image.
        refused = [line for line in log if line.startswith("WARNING") and "tb_packed:" in line]
        self.assertEqual(len(refused), 2, refused)
        for line in refused:
            self.assertIn("standardSurface", line, "the shader types that take it are named")

    def test_the_default_shader_holds_the_values_its_graph_has(self):
        """A StingrayPBS holds a color, metal, roughness, emission and (on its
        transparent graph, which a value under 1 asks for) an opacity: the
        material with no map arrives with each, and warns of nothing."""
        readings, log = self._stingray()
        self.assertEqual(
            value_differences(self.source, readings, names=GAME_VALUES, materials=("tb_flat",)), []
        )
        self.assertEqual(sorted(shown(readings["tb_flat"]["props"])), sorted(GAME_VALUES))
        self.assertEqual([line for line in log if line.startswith("WARNING") and "tb_flat" in line], [])

    def test_a_stingray_cutout_reads_back_its_opacity(self):
        """The cutout is built by the color map's alpha (``use_opacity_map``
        at 1, no link of its own), and its reading states it as the source's
        does: the alpha of the image that is its color."""
        readings, _ = self._stingray()
        source = {m["channel"]: m for m in self.source["tb_cutout"]["maps"]}
        back = {m["channel"]: m for m in readings["tb_cutout"]["maps"]}
        self.assertIn("opacity", back)
        self.assertEqual(back["opacity"].get("output"), "a")
        self.assertEqual(back["opacity"].get("output"), source["opacity"].get("output"))
        self.assertEqual(back["opacity"]["file"], back["baseColor"]["file"])
        self.assertEqual(readings["tb_cutout"].get("unread") or [], [])


if __name__ == "__main__":
    unittest.main()

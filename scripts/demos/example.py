# coding=utf-8
"""The demos' one example: a filter service in five steps, as a sheet and as the Maya scene built from it.

Every demo records the same small job, so the four read as one pipeline: the sheet here, the shots the
Shot Manifest builds from it, the same shots in the Shot Sequencer, the delivery the Scene Exporter
writes, the task Unity builds. The unit, the filters and the room are modeled in ``example_models.py``; the hand
tools and the cart are real models (:class:`_Tools`), kept outside every repo. The scene names no client.
"""
import math
import os

from demos.example_kit import ExampleKit
from demos.example_models import ROOM_PARTS

#: The sheet, in the Interactive format. ``GASKET`` is named here and left out of the scene by
#: ``build_scene(gasket=False)``: the one finding the Shot Manifest's Assess has to make. The two steps the user only
#: watches (IN_01, B03) are one short line each: such a step lasts as long as its voice (about 0.4 s a word), and a
#: played clip holds still for it. A 22-word introduction held the play clip's first view for nine seconds; nine words
#: left it 2.4 s, too short to read its caption; sixteen give it about five.
SHEET = """\
Step,Step Name,Voice,Placard,Audio,Action,Target,With,Clip,Members,Label,To,Settings,Notes
INTRO,,,,,,,,,,,,,
IN_01,The job,Behind this door is the filter we will replace with the new one on the cart.,,,,,,,,,,,
,,,,,travel,UNIT,,,,,,where=VIEW_FRONT,
,,,,,ghost,DOOR,,,,,,opacity=0.15; edge=0.85; inside=off,"Seen into: its rim stays, its middle clears, its inner skin hidden"
,,,,,highlight,FILTER,,,,,,,
,,,,,set,FAULT_LED,,,,,,state=red,Steady red: the filter is due
SECTION A: Open the unit,,,,,,,,,,,,,
A01,Open the door,Take the key from the cart; unlock the latch and open the door.,,,,,,,,,,,
,,,,,point,KEY,,,,,,,
,,,,,highlight,KEY,,,,,,,
,,,,,grab,KEY,,,,,,,
,,,,,highlight,LATCH,,,,,,,
,,,,,use,LATCH,KEY,A01_1,,,,,
,,,,,play,,,A01_2,DOOR,,,after=A01_1,The door swings open once the latch is turned
,,,,,return,KEY,,,,,,,
SECTION B: Replace the filter,,,,,,,,,,,,,
B01,Remove the filter,"Take the screwdriver from the cart. Back out the four screws that hold the old filter, one at a time, and set each one aside. Then the old filter comes out of the unit.",Remove the four screws; then the old filter.,,,,,,,,,,
,,,,,point,SCREWDRIVER,,,,,,,
,,,,,highlight,SCREWDRIVER,,,,,,,
,,,,,grab,SCREWDRIVER,,,,,,,
,,,,,highlight,SCREW_1,,,,,,mark=ring,
,,,,,highlight,SCREW_2,,,,,,mark=ring,
,,,,,highlight,SCREW_3,,,,,,mark=ring,
,,,,,highlight,SCREW_4,,,,,,mark=ring,
,,,,,use,SCREW_1,SCREWDRIVER,B01_1,,,,,
,,,,,hide,SCREW_1,,B01_1,,,,,
,,,,,use,SCREW_2,SCREWDRIVER,B01_2,,,,,
,,,,,hide,SCREW_2,,B01_2,,,,,
,,,,,use,SCREW_3,SCREWDRIVER,B01_3,,,,,
,,,,,hide,SCREW_3,,B01_3,,,,,
,,,,,use,SCREW_4,SCREWDRIVER,B01_4,,,,,
,,,,,hide,SCREW_4,,B01_4,,,,,
,,,,,play,,,B01_5,FILTER,,,after=B01_4,The old filter slides out once the last screw is out
,,,,,hide,FILTER,,B01_5,,,,,
,,,,,return,SCREWDRIVER,,,,,,,
B02,Fit the new filter,Take the new filter from the cart and fit it in its slot.,,,,,,,,,,,
,,,,,set,FAULT_LED,,,,,,state=red; flash=1,Flashing red: no filter in the slot
,,,,,point,NEW_FILTER,,,,,,,
,,,,,highlight,NEW_FILTER,,,,,,,
,,,,,grab,NEW_FILTER,,,,,,,
,,,,,highlight,FILTER_SLOT,,,,,,mark=border,"Where the filter goes: an outline round its opening, not a fill"
,,,,,use,FILTER_SLOT,NEW_FILTER,B02,"NEW_FILTER
GASKET",,,trigger=near,
B03,Check the status,The fault has cleared: the green light is on.,,,,,,,,,,,
,,,,,set,FAULT_LED,,,,,,state=off,
,,,,,set,OK_LED,,,,,,state=green,
"""

NAME = "filter_service"
ROOT = "FILTER_SERVICE"

# name: (base colour, roughness, metalness)
MATERIALS = {
    "PAINT": ((0.30, 0.30, 0.30), 0.45, 0.0),
    # The door's orange: deep enough to stay orange in a well-lit room under the delivery's ACES look (at 0.86, 0.42,
    # 0.10 it washed to mustard once the room's light was baked).
    "DOOR_PAINT": ((0.80, 0.30, 0.05), 0.40, 0.0),
    "STEEL": ((0.50, 0.50, 0.50), 0.35, 0.8),
    "DARK": ((0.10, 0.10, 0.10), 0.60, 0.0),
    "BRASS": ((0.80, 0.62, 0.22), 0.30, 0.9),
    "CHROME": ((0.78, 0.79, 0.81), 0.25, 0.9),  # the latch's handle and its rosette: chromed zinc
    "FILTER_OLD": ((0.62, 0.58, 0.48), 0.80, 0.0),
    "FILTER_NEW": ((0.90, 0.91, 0.88), 0.70, 0.0),
    "RUBBER": ((0.72, 0.12, 0.10), 0.70, 0.0),
    "PIPE": ((0.06, 0.20, 0.09), 0.50, 0.0),  # the services overhead: a water main's green,
    "PIPE_AIR": ((0.04, 0.12, 0.40), 0.45, 0.0),  # compressed air's blue (a sprinkler line wears HANDLE's red)
    "RECESS": ((0.015, 0.015, 0.015), 0.70, 0.0),  # a screw head's cross recess: near black
    "HOUSING": ((0.24, 0.28, 0.33), 0.45, 0.0),  # the unit's shell: a blue-gray, the parts inside it plain gray
    "RAIL": ((0.62, 0.63, 0.65), 0.30, 0.9),  # the desk lamp's arms, metal
    "HANDLE": ((0.78, 0.14, 0.08), 0.50, 0.0),
    "FAULT_LED": ((0.30, 0.02, 0.02), 0.15, 0.0),  # the controller's status lights: lenses, emissive by state
    "OK_LED": ((0.02, 0.22, 0.04), 0.15, 0.0),
    "DIFFUSER": ((0.95, 0.95, 0.93), 0.50, 0.0),  # a fixture's lens, emissive in its light's colour (_Lights)
    "LAMP": ((0.08, 0.30, 0.28), 0.40, 0.0),  # the desk lamp's teal enamel (``example_models.desk_lamp``)
}

UNIT_Y = 143.0  # the unit's middle: its door swings clear over the cart's handles (91.5) by 6.5, its filter at reach
SEAT = (0.0, UNIT_Y - 2.0, -9.0)  # where the filter sits: the centre of its body
FLANGE = SEAT[2] + 7.8 + 0.8  # the flange's front face, where the screws stand
CART_AT = (22.0, 0.0, 74.0)  # between the user's viewpoint and the unit, clear of the door's swing
#: The user's viewpoint, front right of the unit, a step behind the cart: from its eyes (the rig's 1.6 m) the unit's top and
#: the cart's nearest tool both fit a 60-degree view (about 50 degrees between them; at 145 the new filter on the cart
#: stood 49 degrees down and left the frame).
VIEW_AT = (40.0, 0.0, 170.0)
VIEW_TURN = 180.0 + math.degrees(math.atan2(VIEW_AT[0], VIEW_AT[2]))  # facing the unit
#: The room's interior (x0, y0, z0, x1, y1, z1), cm, its floor on the ground and its back wall the unit's: every
#: camera the demos use stands inside it (the Maya demos' cameras, the user's eyes and their start 2 m behind
#: VIEW_FRONT, the Unity window segments' Scene view).
ROOM = (-394.3, 0.0, -24.0, 394.3, 390.0, 764.6)
SCREW_SIZE = 3.0  # the course's screw, at three times its size: a head that reads from where the user stands
SCREWDRIVER_SIZE = 1.25  # the course's screwdriver a size up, to match: at its own it read small beside the filter
#: The overhead fixtures' centers (x, z), as the office they come from hangs them: a quarter of the room in from each
#: wall, in two rows out from the unit's wall, the unit midway between them.
FIXTURES = ((-197.15, 173.15), (197.15, 173.15), (-197.15, 567.45), (197.15, 567.45))


def write_sheet(folder):
    """The sheet under *folder*; returns its path."""
    os.makedirs(folder, exist_ok=True)
    sheet = os.path.join(folder, NAME + ".csv")
    with open(sheet, "w", encoding="utf-8", newline="") as handle:
        handle.write(SHEET)
    return sheet


def inputs(sheet):
    """What *sheet* is read with (``sheet.sync``'s arguments but the project), as the manifest that builds it keeps
    them: its template, its options and the delivery's file, exported beside its folder."""
    delivery = os.path.normpath(os.path.join(os.path.dirname(sheet), "..", "export", NAME + ".fbx"))
    return {"sheet": sheet, "mapping": "interactive", "deliveries": [delivery], "options": {"audio": "narrate", "pages": "every"}}


def prepare_tools(folder):
    """The tools' images in *folder* (a run's ``sourceimages``), in the demo's colors (``_Tools.prepare``): run by the
    launcher outside the host, which reads them there."""
    ExampleKit.prepare(folder)
    return _Tools.prepare(folder)


#: How the example's surfaces read (``build_scene(look=)``; USER 11-29: "One scene, two looks"): ``real``, every part and
#: the room in the finished set's meshes and images (:class:`~demos.example_kit.ExampleKit`: the played task); ``photo``,
#: the unit in photographed steel, the hand tools in their own textures and the printed labels on (the played task, the tools about
#: textures); ``flat``, the unit, its parts and the hand tools in plain colors from :data:`MATERIALS`, so a tool's
#: procedure reads without their detail. The room (:data:`TEXTURED`) and the cart wear their images in either.
LOOKS = ("real", "photo", "flat")
#: The room's one material, imaged in either look (USER 12-10): its tiled floor, its painted walls, its ceiling, its
#: wooden door and its trim, in one atlas (``example_models.ATLAS``).
TEXTURED = ("ROOM",)


class _Parts:
    """The example's materials, shaded by name, and what the build reads off a part."""

    #: The look the scene is being built in (:data:`LOOKS`).
    look = "photo"

    @classmethod
    def material(cls, name):
        import maya.cmds as cmds

        imaged = name in _Tools.SURFACES if cls.look == "photo" else name in TEXTURED
        if imaged and not cmds.objExists(name + "_MAT"):
            folder = os.path.join(cmds.workspace(query=True, rootDirectory=True), "sourceimages")
            maps = _Tools.SURFACES[name]
            missing = [f for f in maps.values() if not os.path.isfile(os.path.join(folder, f))]
            if missing:
                raise FileNotFoundError("the room's surface maps are not written: record_demos.prepare_example copies "
                                        "them (%s lacks %s)" % (folder, ", ".join(missing)))
            return cls.textured(name, folder, maps)
        shader = name + "_MAT"
        if not cmds.objExists(shader):
            colour, rough, metal = MATERIALS[name]
            cmds.shadingNode("standardSurface", asShader=True, name=shader)
            cmds.setAttr(shader + ".baseColor", *colour, type="double3")
            cmds.setAttr(shader + ".specularRoughness", rough)
            cmds.setAttr(shader + ".metalness", metal)
            group = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=name + "_SG")
            cmds.connectAttr(shader + ".outColor", group + ".surfaceShader")
        return name + "_SG"

    @classmethod
    def shade_faces(cls, node, pick):
        """Give the faces of *node* whose centre ``pick(x, y, z)`` names (a material's name, or None) that material."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        found = om.MSelectionList()
        found.add(node)
        faces = om.MItMeshPolygon(found.getDagPath(0))
        chosen = {}
        while not faces.isDone():
            centre = faces.center(om.MSpace.kObject)
            name = pick(centre.x, centre.y, centre.z)
            if name:
                chosen.setdefault(name, []).append("%s.f[%d]" % (node, faces.index()))
            faces.next()
        # The most of it as a whole, the rest by face: no face is left on the default material.
        ranked = sorted(chosen, key=lambda name: -len(chosen[name]))
        if ranked:
            cmds.sets(node, edit=True, forceElement=cls.material(ranked[0]))
        for name in ranked[1:]:
            cmds.sets(chosen[name], edit=True, forceElement=cls.material(name))

    @staticmethod
    def swap(node, old, new):
        """Give *node*'s faces that wear *old* the material *new* (one part's own shade of a shared material)."""
        import maya.cmds as cmds

        group = _Parts.material(old)
        members = [m for m in (cmds.sets(group, query=True) or []) if m.split(".")[0].split("|")[-1] == node.split("|")[-1]]
        if members:
            cmds.sets(members, edit=True, forceElement=_Parts.material(new))

    @staticmethod
    def printed(name, path, rough, metal):
        """A material *name* wearing the image at *path* as its colour (sRGB): a printed label."""
        import maya.cmds as cmds

        shader = name + "_MAT"
        if cmds.objExists(shader):
            return name + "_SG"
        cmds.shadingNode("standardSurface", asShader=True, name=shader)
        cmds.setAttr(shader + ".specularRoughness", rough)
        cmds.setAttr(shader + ".metalness", metal)
        group = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=name + "_SG")
        cmds.connectAttr(shader + ".outColor", group + ".surfaceShader")
        image = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=name + "_print")
        cmds.setAttr(image + ".fileTextureName", path.replace(os.sep, "/"), type="string")
        cmds.setAttr(image + ".colorSpace", "sRGB", type="string")
        cmds.connectAttr(image + ".outColor", shader + ".baseColor")
        return group

    @staticmethod
    def textured(name, folder, maps):
        """A material *name* wearing the image *maps* (``{"BaseColor": file, "Normal": ..., "Metallic": ...,
        "Roughness": ...}``, under *folder*): its colour in sRGB, the rest raw data, the normal map tangent-space; with
        no Metallic map, it is no metal."""
        import os

        import maya.cmds as cmds

        shader = name + "_MAT"
        if cmds.objExists(shader):
            return name + "_SG"
        cmds.shadingNode("standardSurface", asShader=True, name=shader)
        group = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=name + "_SG")
        cmds.connectAttr(shader + ".outColor", group + ".surfaceShader")

        def image(kind, raw):
            node = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name="%s_%s" % (name, kind))
            cmds.setAttr(node + ".fileTextureName", os.path.join(folder, maps[kind]).replace(os.sep, "/"), type="string")
            cmds.setAttr(node + ".colorSpace", "Raw" if raw else "sRGB", type="string")
            if raw:
                cmds.setAttr(node + ".alphaIsLuminance", True)
            return node

        cmds.connectAttr(image("BaseColor", False) + ".outColor", shader + ".baseColor")
        if "Metallic" in maps:
            cmds.connectAttr(image("Metallic", True) + ".outAlpha", shader + ".metalness")
        else:
            cmds.setAttr(shader + ".metalness", 0.0)
        cmds.connectAttr(image("Roughness", True) + ".outAlpha", shader + ".specularRoughness")
        bump = cmds.shadingNode("bump2d", asUtility=True, name=name + "_normal")
        cmds.setAttr(bump + ".bumpInterp", 1)  # tangent-space normals
        cmds.connectAttr(image("Normal", True) + ".outAlpha", bump + ".bumpValue")
        cmds.connectAttr(bump + ".outNormal", shader + ".normalCamera")
        return group

    @staticmethod
    def top(node, x, z):
        """The height of *node*'s highest surface over the world point (*x*, *z*)."""
        import maya.api.OpenMaya as om

        found = om.MSelectionList()
        found.add(node)
        mesh = om.MFnMesh(found.getDagPath(0))
        hit = mesh.closestIntersection(om.MFloatPoint(x, 1000.0, z), om.MFloatVector(0.0, -1.0, 0.0),
                                       om.MSpace.kWorld, 2000.0, False)
        if not hit:
            raise RuntimeError("nothing of %s stands under (%s, %s)" % (node, x, z))
        return hit[0].y

    @classmethod
    def under(cls, part, ground):
        """The mesh *ground* under *part*: ``[(its height, the height of what of the part is over it there)]``, a tenth of
        a centimeter apart."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        lowest = {}
        for mesh in cmds.listRelatives(part, allDescendents=True, type="mesh", fullPath=True, noIntermediate=True):
            found = om.MSelectionList()
            found.add(mesh)
            for x, y, z, _w in om.MFnMesh(found.getDagPath(0)).getPoints(om.MSpace.kWorld):
                cell = round(x, 1), round(z, 1)
                if y < lowest.get(cell, (float("inf"),))[0]:
                    lowest[cell] = y, x, z
        return [(cls.top(ground, x, z), y) for y, x, z in lowest.values()]

    @classmethod
    def lay(cls, part, ground, over=0.02):
        """*part* put down on the mesh *ground*, turned as it is: *over* it where they first meet."""
        import maya.cmds as cmds

        rise = max(top - y for top, y in cls.under(part, ground)) + over
        cmds.move(0.0, rise, 0.0, part, relative=True, worldSpace=True)
        return rise


class _Tools:
    """The hand tools and the cart: real models, read from where they are kept outside every repo.

    ``demo_tools.ma`` holds five meshes, each at the origin in its own convention (``FIXTURE`` and its light:
    :class:`_Lights`): ``KEY`` (the whole key set: two keys, their ring and its tag, placed by the key that turns) and
    ``SCREWDRIVER`` with the tip at the origin and the body along +Z (the rig's convention: a tool's pivot at its tip),
    ``SCREW`` with its axis on Z, the shank along -Z and the head toward +Z (where its head sits is measured, never
    assumed: :meth:`head_underside`), ``CART`` standing on the ground. Its extraction script, beside it, writes it.
    """

    FOLDER = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "unitytk", "test_assets",
                          "demo_tools")
    FILE = "demo_tools.ma"
    SCRIPT = "extract_demo_tools.py"
    #: The cart's, the key set's and the screwdriver's images, kept beside the meshes (one atlas they all wear; neutral names,
    #: their map type in each for the readers that wire a map by it).
    MAPS = {"BaseColor": "TOOLS_BaseColor.png", "Normal": "TOOLS_Normal.png", "Metallic": "TOOLS_Metallic.png",
            "Roughness": "TOOLS_Roughness.png"}
    #: The colors the demo's tools wear, swapped on the atlas's base map with its texture kept (``ImgUtils.swap_colors``;
    #: USER 11-28): the screwdriver's green handle a red-orange (orange read as the door's own colour; "a redder hue,
    #: to separate it from the filter case door"), the key tag's red a bright green, each band's average landing on the
    #: colour named (the handle's green is dark: value 0.33, saturation 0.44, measured). Worn, nearly gray texels go
    #: with it (the saturation floor 0.08), as worn paint does.
    SWAPS = ({"from": "#2F5430", "to": "#C8321C", "width": 25}, {"from": "#CF1212", "to": "#28D23A", "width": 15})
    SWAP_FLOOR = 0.08
    #: The room's surfaces and the unit's steel (USER 11-28 night: "the environment needs to be truly photo-real"): each
    #: material's images, kept beside the tools (``SURFACE_CREDITS.txt`` there) and copied into each run as they are.
    #: The room is an office's (USER 12-10): white tiles, painted plaster, a ceiling's panels, a wooden door, in one atlas.
    SURFACES = {
        "ROOM": {"BaseColor": "ROOM_BaseColor.png", "Normal": "ROOM_Normal.png", "Metallic": "ROOM_Metallic.png",
                 "Roughness": "ROOM_Roughness.png"},
        "DOOR_PAINT": {"BaseColor": "painted_steel_DOOR_PAINT.jpg", "Normal": "painted_steel_nor.jpg",
                       "Roughness": "painted_steel_rough.jpg"},
        "HOUSING": {"BaseColor": "painted_steel_HOUSING.jpg", "Normal": "painted_steel_nor.jpg",
                    "Roughness": "painted_steel_rough.jpg"},
    }
    #: Painted steel: the unit's shell and its door (the surfaces above written ``painted_steel_*``) wear one
    #: photographed plate, 2.5 m of scuffed painted steel: the share of it between its weld seams
    #: (:data:`PLATE_SHARE` of its width and height, 1.1 m square: ``example_models.PLATE_TILE``), its normal and
    #: roughness as photographed, its tone carried onto each part's own paint colour (:meth:`painted`). In one flat
    #: colour the unit was what read as CG in a photographed room (scripts-6a's review, 11-29).
    PLATE = {"BaseColor": "blue_metal_plate_diff_2k.jpg", "Normal": "blue_metal_plate_nor_gl_2k.jpg",
             "Roughness": "blue_metal_plate_rough_2k.jpg"}
    PLATE_SHARE = (0.322, 0.127, 0.762, 0.566)
    #: How much of the plate's tone a paint keeps (1: as photographed; at 1.4 the door read as brushed copper).
    PLATE_TONE = 0.6

    @classmethod
    def prepare(cls, folder):
        """The tools' images written into *folder* (a run's ``sourceimages``) by the launcher, before the host starts:
        the kept maps copied, the base map with :data:`SWAPS`. A path under the kept copies would name the person in a
        frame (the exporter's log lists what it ships). Returns *folder*."""
        import shutil

        import pythontk as ptk

        os.makedirs(folder, exist_ok=True)
        for kind, name in cls.MAPS.items():
            source = os.path.join(cls.FOLDER, name)
            if not os.path.isfile(source):
                raise FileNotFoundError("the tools' images are not kept: %s (from the course's play scene)" % source)
            target = os.path.join(folder, name)
            if kind == "BaseColor":
                ptk.ImgUtils.swap_colors(source, cls.SWAPS, min_saturation=cls.SWAP_FLOOR)[0].save(target)
            else:
                shutil.copy2(source, target)
        for surface, maps in cls.SURFACES.items():
            for kind, name in maps.items():
                plate = name.startswith("painted_steel_")
                source = os.path.join(cls.FOLDER, cls.PLATE[kind] if plate else name)
                if not os.path.isfile(source):
                    raise FileNotFoundError("a surface's photo is not kept: %s (see SURFACE_CREDITS.txt beside it)" % source)
                if plate:
                    colour = MATERIALS[surface][0] if kind == "BaseColor" else None
                    cls.painted(source, cls.PLATE_SHARE, colour, cls.PLATE_TONE).save(os.path.join(folder, name), quality=95)
                else:
                    shutil.copy2(source, os.path.join(folder, name))
        return folder

    @staticmethod
    def painted(path, share, colour=None, tone=1.0, bare=(0.42, 0.42, 0.40)):
        """The *share* ``(x0, y0, x1, y1)`` of the image at *path*; given a paint's *colour* (linear), that colour
        wearing the photo's tone: each texel's lightness over the share's median, *tone* of its departure kept, and
        where the photo's paint is gone to the steel under it (well over the median) the *bare* steel shows."""
        import numpy as np
        from PIL import Image

        image = Image.open(path)
        width, height = image.size
        image = image.crop((round(share[0] * width), round(share[1] * height), round(share[2] * width),
                            round(share[3] * height)))
        if colour is None:
            return image
        srgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
        linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
        light = linear @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        ratio = light / float(np.median(light))
        gone = np.clip((ratio - 1.6) / 0.8, 0.0, 1.0)[..., None]
        kept = np.clip(1.0 + tone * (np.clip(ratio, 0.6, 1.5) - 1.0), 0.5, 1.6)[..., None]
        out = np.asarray(colour, dtype=np.float32) * kept * (1.0 - gone) + np.asarray(bare, dtype=np.float32) * gone
        out = np.clip(out, 0.0, 1.0)
        out = np.where(out <= 0.0031308, out * 12.92, 1.055 * out ** (1.0 / 2.4) - 0.055)
        return Image.fromarray(np.uint8(np.round(out * 255.0)))

    #: The cross of a Phillips recess on a pan head, as shares of the head's diameter: each arm's length and width (an
    #: M5's recess is about 5.3 mm across a 9.5 mm head, its arms about 1.2 mm wide).
    PHILLIPS = (0.56, 0.12)

    @classmethod
    def phillips(cls, screw, shade):
        """The black cross of a Phillips recess on *screw*'s head: two bars laid over its crown, each point of them on
        the dome under it, children of the screw, so they turn and fade with it (USER 11-28: the heads read as screws).
        The head's centre, size and curve are measured from the mesh, as it stands (its domed top is no flat face)."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        points = cmds.xform(screw + ".vtx[*]", query=True, translation=True, objectSpace=True)
        points = [points[i:i + 3] for i in range(0, len(points), 3)]
        cx = sum(p[0] for p in points) / len(points)
        cy = sum(p[1] for p in points) / len(points)
        across = 2.0 * max(math.hypot(p[0] - cx, p[1] - cy) for p in points)
        top = max(p[2] for p in points)
        found = om.MSelectionList()
        found.add(screw)
        mesh = om.MFnMesh(found.getDagPath(0).extendToShape())
        # Over the crown by more than the depth buffer's step; under it by more than the dome falls across an arm.
        lift, sink = 0.015 * across, 0.06 * across

        def crown(x, y):
            hit = mesh.closestIntersection(om.MFloatPoint(x, y, top + across), om.MFloatVector(0.0, 0.0, -1.0),
                                           om.MSpace.kObject, 4.0 * across, False)
            return hit[0].z if hit[2] >= 0 else top

        length, width = cls.PHILLIPS[0] * across, cls.PHILLIPS[1] * across
        for name, along_x in (("A", True), ("B", False)):
            bar = cmds.polyCube(width=length if along_x else width, height=width if along_x else length, depth=1.0,
                                subdivisionsX=8 if along_x else 1, subdivisionsY=1 if along_x else 8,
                                name="%s_cross%s" % (screw, name), constructionHistory=False)[0]
            cmds.sets(bar, edit=True, forceElement=shade)
            bar = cmds.parent(bar, screw, relative=True)[0]  # its space the screw's: a point of it is one of the head's
            for index in range(cmds.polyEvaluate(bar, vertex=True)):
                vertex = "%s.vtx[%d]" % (bar, index)
                vx, vy, vz = cmds.xform(vertex, query=True, translation=True, objectSpace=True)
                x, y = cx + vx, cy + vy
                cmds.xform(vertex, translation=(x, y, crown(x, y) + (lift if vz > 0 else -sink)), objectSpace=True)

    @classmethod
    def images(cls):
        """The open workspace's ``sourceimages``, the folder the scene's materials read, once it holds the tools'
        images (:meth:`prepare` writes them, as the launcher's ``prepare_example`` runs it)."""
        import maya.cmds as cmds

        folder = os.path.join(cmds.workspace(query=True, rootDirectory=True), "sourceimages")
        missing = [name for name in cls.MAPS.values() if not os.path.isfile(os.path.join(folder, name))]
        if missing:
            raise FileNotFoundError("the tools' images are not written: record_demos.prepare_example writes them "
                                    "(%s lacks %s)" % (folder, ", ".join(missing)))
        return folder

    @classmethod
    def load(cls):
        """The four meshes imported into the open scene: ``{name: node}``."""
        import maya.cmds as cmds

        path = os.path.join(cls.FOLDER, cls.FILE)
        if not os.path.isfile(path):
            raise FileNotFoundError(
                "the demo's tools are not extracted: run %s in mayapy (it writes %s)"
                % (os.path.join(cls.FOLDER, cls.SCRIPT), path))
        made = cmds.file(path, i=True, namespace="demo_tools", returnNewNodes=True, preserveReferences=False)
        found = {}
        for node in sorted(cmds.ls(made, type="transform", long=True), key=lambda n: -n.count("|")):  # leaves first
            name = node.split("|")[-1].split(":")[-1]
            found[name] = cmds.rename(node, name + "_src")
        cmds.namespace(removeNamespace="demo_tools", mergeNamespaceWithRoot=True)
        missing = {"KEY", "SCREWDRIVER", "SCREW", "CART", "FIXTURE", "FIXTURE_LIGHT"} - set(found)
        if missing:
            raise RuntimeError("%s lacks %s: run %s again" % (path, sorted(missing), cls.SCRIPT))
        return found

    @staticmethod
    def head_underside(screw):
        """Where *screw*'s head starts along its axis (Z), in its object space as it stands: the lowest point of
        its head, the points wider than three quarters of its widest. Measured from the mesh, so a re-extraction
        that moves the mesh, or a scale about another pivot, moves this with it."""
        import maya.cmds as cmds

        points = cmds.xform(screw + ".vtx[*]", query=True, translation=True, objectSpace=True)
        points = [points[i:i + 3] for i in range(0, len(points), 3)]
        cx = sum(p[0] for p in points) / len(points)
        cy = sum(p[1] for p in points) / len(points)
        widest = max(math.hypot(p[0] - cx, p[1] - cy) for p in points)
        return min(p[2] for p in points if math.hypot(p[0] - cx, p[1] - cy) > 0.75 * widest)

    @staticmethod
    def place(node, name, at, rotate=(0.0, 0.0, 0.0), scale=1.0):
        """*node* renamed *name*, its geometry scaled, its transform at *at* turned by *rotate* (its pivot there)."""
        import maya.cmds as cmds

        node = cmds.rename(node, name)
        if scale != 1.0:
            cmds.scale(scale, scale, scale, node, absolute=True)
            cmds.makeIdentity(node, apply=True, scale=True)
        cmds.xform(node, translation=at, rotation=rotate, worldSpace=True)
        return node


class _Lights:
    """The room's overhead fixtures: copies of the real one ``demo_tools.ma`` holds (``FIXTURE``, its top's centre at
    its origin, and ``FIXTURE_LIGHT``, its real area light), hung as the office they come from hangs them.

    Each carries its area light (``LIGHT_<n>_lamp``), which a bake renders by, and a spot (``LIGHT_<n>_spot``), which
    lights what moves: Viewport 2.0 draws nothing of an area light (measured: none lights a surface at any intensity,
    decay, size or facing, where a point light lights the room), and an engine's real-time lights have none either.
    """

    #: The lens's light: its intensity (the office's own lamps are at 35), the stops Arnold's exposure takes it down
    #: (no reader of a map exposes it as a camera does: at none, the floor's was past 3), and its color, a warm white.
    INTENSITY, STOPS, COLOR = 30.0, -2.5, (1.0, 0.87, 0.74)
    #: How much of the lens's length shines, about its middle, and how wide it throws (Arnold's spread: 1 is a bare glowing
    #: sheet, a prismatic lens keeps its light off the steep angles). At its whole length and width the lamp ended 18 cm from
    #: the wall, and burned two spots into it under the ceiling, three times the light around them; so it is half again.
    LIT, SPREAD = 0.62, 0.6
    #: A spot's cone and edge (degrees) and its falloff (a lens's cosine).
    CONE, PENUMBRA, DROPOFF = 100.0, 10.0, 1.0
    #: A light of the viewport's and an engine's alone: none of Arnold's, and no shadow.
    VIEWPORT = {"useDepthMapShadows": 0, "aiDiffuse": 0.0, "aiSpecular": 0.0}
    #: What a spot gives what moves below it, straight down at :data:`UNIT_Y`: as bright as the baked room around it.
    WORK_LIGHT = 0.5
    #: How many stops a delivery's lights are raised, the lamps and the spots alike (:meth:`deliver`). An engine shows the
    #: maps as they are, and at the level the viewport's clips are balanced for a white floor read as mid gray.
    DELIVERED = 1.7
    #: The light the room's surfaces bounce, which neither the viewport nor an engine's real-time lights work out,
    #: stood in for by two lights of the viewport's own (beside the delivery, not in it): a flat ambient term
    #: (``BOUNCE``), so no surface the spots miss reads as a void, and a wide soft spot with no decay (``FILL``,
    #: :data:`FILL` times the work light, from :data:`FILL_AT` in the room onto the unit, casting no shadow: its
    #: shadow map, spread over so wide a cone, drew its texels as steps across the cabinet's inside).
    BOUNCE = 0.28
    FILL, FILL_AT, FILL_CONE = 0.6, (60.0, 230.0, 460.0), 110.0

    @staticmethod
    def deliver():
        """The lamps a bake renders by and the spots an engine lights what moves with, raised :data:`DELIVERED` stops."""
        import maya.cmds as cmds

        for lamp in cmds.ls("LIGHT_*_lamp", type="transform"):
            shape = cmds.listRelatives(lamp, shapes=True, fullPath=True)[0]
            cmds.setAttr(shape + ".aiExposure", _Lights.STOPS + _Lights.DELIVERED)
        for spot in cmds.ls("LIGHT_*_spot", type="transform"):
            shape = cmds.listRelatives(spot, shapes=True, fullPath=True)[0]
            cmds.setAttr(shape + ".intensity", cmds.getAttr(shape + ".intensity") * 2.0 ** _Lights.DELIVERED)

    @staticmethod
    def hang(tools, spots=FIXTURES, ceiling=ROOM[4]):
        """``LIGHT_1``..``LIGHT_<n>``: the fixture at each ``(x, z)`` of *spots*, its top on *ceiling*, turned so its
        long side runs along Z; its lens (its lowest faces) the emissive ``DIFFUSER``, its lights under it."""
        import maya.cmds as cmds

        cmds.loadPlugin("mtoa", quiet=True)  # the lamps' settings are Arnold's
        source, kept = tools["FIXTURE"], tools["FIXTURE_LIGHT"]
        _Parts.material("DIFFUSER")
        cmds.setAttr("DIFFUSER_MAT.emission", 1.0)
        cmds.setAttr("DIFFUSER_MAT.emissionColor", *_Lights.COLOR, type="double3")
        at = cmds.getAttr(kept + ".translate")[0]  # under the lens, in the fixture's space
        kept = cmds.parent(kept, world=True)[0]  # the copies are the fixture's alone
        drop = ceiling + at[1] - UNIT_Y
        made = []
        for index, (x, z) in enumerate(spots):
            name = "LIGHT_%d" % (index + 1)
            node = cmds.rename(cmds.duplicate(source)[0], name)
            lamp = cmds.rename(cmds.duplicate(kept)[0], name + "_lamp")
            cmds.setAttr(lamp + ".scaleX", cmds.getAttr(lamp + ".scaleX") * _Lights.LIT)  # its long side
            spot = cmds.spotLight(name=name + "_spotShape", intensity=_Lights.WORK_LIGHT * drop ** 2, decayRate=2,
                                  coneAngle=_Lights.CONE, penumbra=_Lights.PENUMBRA, dropOff=_Lights.DROPOFF)
            spot = cmds.rename(cmds.listRelatives(spot, parent=True, fullPath=True)[0], name + "_spot")
            _Lights.of(lamp, intensity=_Lights.INTENSITY / _Lights.LIT, aiExposure=_Lights.STOPS, aiSpread=_Lights.SPREAD)  # as much light in all
            _Lights.of(spot, **_Lights.VIEWPORT)
            for light in (lamp, spot):
                light = cmds.parent(light, node)[0]
                cmds.setAttr(light + ".translate", *at)
                cmds.setAttr(light + ".rotate", -90.0, 0.0, 0.0)  # a light shines along its -Z: down
            cmds.xform(node, translation=(x, ceiling, z), rotation=(0, 90, 0), worldSpace=True)
            _Lights.shade(node)
            made.append(node)
        cmds.delete(source, kept)
        # The bounce and the fill are the viewport's own, outside the delivery (an engine has its own ambient; FBX would
        # carry the ambient as a point light, measured).
        bounce = cmds.rename(cmds.listRelatives(cmds.ambientLight(intensity=_Lights.BOUNCE, ambientShade=0.0),
                                                parent=True)[0], "BOUNCE")
        fill = cmds.rename(cmds.listRelatives(cmds.spotLight(intensity=_Lights.FILL * _Lights.WORK_LIGHT, decayRate=0,
                                                             coneAngle=_Lights.FILL_CONE, penumbra=20.0, dropOff=0.0),
                                              parent=True)[0], "FILL")
        _Lights.of(bounce)
        _Lights.of(fill, **_Lights.VIEWPORT)
        cmds.xform(fill, translation=_Lights.FILL_AT, worldSpace=True)
        target = cmds.spaceLocator()[0]
        cmds.xform(target, translation=(0.0, UNIT_Y - 20.0, 0.0), worldSpace=True)
        cmds.delete(cmds.aimConstraint(target, fill, aimVector=(0, 0, -1), upVector=(0, 1, 0), worldUpType="scene"))
        cmds.delete(target)
        return made

    @staticmethod
    def of(light, **values):
        """*light* in the lens's color, its other *values* set where its shape has them (Arnold's, where loaded)."""
        import maya.cmds as cmds

        shape = cmds.listRelatives(light, shapes=True, fullPath=True)[0]
        cmds.setAttr(shape + ".color", *_Lights.COLOR, type="double3")
        for name, value in values.items():
            if cmds.attributeQuery(name, node=shape, exists=True):
                cmds.setAttr(shape + "." + name, value)

    @staticmethod
    def shade(node):
        """*node*'s lens ``DIFFUSER`` (its lowest faces, facing down), the rest ``STEEL``."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        found = om.MSelectionList()
        found.add(node)
        faces = om.MItMeshPolygon(found.getDagPath(0))
        down = {}
        while not faces.isDone():
            if faces.getNormal(om.MSpace.kObject).y < -0.9:
                down[faces.index()] = faces.center(om.MSpace.kObject).y
            faces.next()
        if not down:
            raise RuntimeError("%s has no face facing down" % node)
        low = min(down.values())
        cmds.sets(node, edit=True, forceElement=_Parts.material("STEEL"))
        cmds.sets(["%s.f[%d]" % (node, i) for i, y in down.items() if y - low < 0.5], edit=True,
                  forceElement=_Parts.material("DIFFUSER"))


class _Decals:
    """The printed labels: each a plane wearing its image (``decals.py``, drawn by the launcher into the run's
    ``sourceimages``), laid just in front of the plate its model carries (over the bars that stood in for print), a
    child of each part it is printed on, in that part's own space: the door's ride its swing and its ghost, a
    cartridge's its turn on the cart (USER 11-28: realistic, detailed)."""

    #: What a plane's turn is for each face its plate is on (``example_models._Face``): its normal and its right.
    TURNS = {"z": 0.0, "-z": 180.0, "x": 90.0, "-x": -90.0}
    #: How a label's surface reads: roughness, metalness (a plate is etched aluminum).
    FINISH = {"rating_plate": (0.35, 0.6)}
    #: How far a decal stands in front of the print it covers, cm: past the depth buffer's step at a viewport's near
    #: clip of 0.1 cm 2 m out (about 0.024; at 0.02 a decal flickered against its bars).
    AHEAD = 0.08

    @classmethod
    def spots(cls):
        """``{name: (parts, face, centre)}``: each decal's parts (it is printed on each), the face its plate is on, and
        its centre in a part's own space (from where its transform stands), :data:`AHEAD` in front of the print it
        covers (a plate's print stands 0.38 off it on the unit and the door; a cartridge's label print 0.1 off its
        flange)."""
        from demos import example_models as models

        (w, _h, _d), lid = models.UNIT_SIZE, models.CONTROLLER
        door_w, door_d = models.DOOR_SIZE[0], models.DOOR_SIZE[2]
        print_, ahead = 0.38, cls.AHEAD
        spots = {
            "door_label": (("DOOR",), "z", (31.0, 22.0, door_d + 0.8 + print_ + ahead)),
            "hazard": (("DOOR",), "z", (50.0, 22.0, door_d + 0.8 + print_ + ahead)),
            "service_card": (("DOOR",), "-z", (door_w / 2.0, 6.0, -(print_ + ahead))),
            "controller_label": (("UNIT",), "z", (lid[0], lid[1] + 2.0, lid[2] + 4.0 + 0.4 + print_ + ahead)),
            "rating_plate": (("UNIT",), "x", (w / 2.0 + print_ + ahead, 24.0, 1.0)),
            # Above the pull ring (``example_models.cartridge``'s part label), on the old filter and the new.
            "cartridge_label": (("FILTER", "NEW_FILTER"), "z", (0.0, 10.4, models.FLANGE_FRONT + 0.1 + ahead)),
        }
        for name, spot in models.LED_SPOTS.items():  # each light's legend, on the bar under it (front 0.5 out)
            key = "legend_fault" if name == "FAULT_LED" else "legend_ok"
            spots[key] = (("UNIT",), "z", (spot[0], spot[1] - models.LEGEND_DROP, lid[2] + 4.0 + 0.5 + ahead))
        return spots

    @classmethod
    def place(cls, parts):
        """Every decal on each of its parts, in the part's own space, wherever the part now stands; returns the planes
        (``DECAL_<NAME>``, or ``DECAL_<NAME>_<PART>`` where more than one part wears it)."""
        import maya.cmds as cmds

        from demos import decals

        folder = os.path.join(cmds.workspace(query=True, rootDirectory=True), "sourceimages")
        made = []
        for name, (owners, face, centre) in cls.spots().items():
            path = os.path.join(folder, name + ".png")
            if not os.path.isfile(path):
                raise FileNotFoundError("the decal %s is not drawn: record_demos.prepare_example draws them (%s)"
                                        % (name, path))
            w, h = decals.SIZES[name]
            rough, metal = cls.FINISH.get(name, (0.55, 0.0))
            look = parts.printed("DECAL_" + name.upper(), path, rough, metal)
            for owner in owners:
                plane = cmds.polyPlane(width=w, height=h, subdivisionsX=1, subdivisionsY=1, axis=(0, 0, 1),
                                       name="DECAL_" + name.upper() + ("_" + owner if len(owners) > 1 else ""),
                                       constructionHistory=False)[0]
                cmds.sets(plane, edit=True, forceElement=look)
                plane = cmds.parent(plane, owner, relative=True)[0]
                cmds.setAttr(plane + ".translate", *centre)
                cmds.setAttr(plane + ".rotateY", cls.TURNS[face])
                made.append(plane)
        return made


#: The door's hinge, its back left edge (``example_models.door``): where its transform stands.
DOOR_HINGE = (-35.0, UNIT_Y, 17.0)

#: The example scene's colour management (Maya's own OCIO config names): linear sRGB primaries, the sRGB display, no tone
#: map.
COLOR_MANAGEMENT = {"renderingSpaceName": "scene-linear Rec.709-sRGB", "displayName": "sRGB", "viewName": "Un-tone-mapped"}


def build_scene(fps="ntsc", gasket=True, look="photo", combine=True):
    """A new scene holding the unit, the cart and its tools; the parts the sheet names, under ``ROOT``, in *look*
    (:data:`LOOKS`). *combine*: the photo look's textured parts gathered into one set (:func:`combine_textures`); off,
    each keeps its own material (the Texture Combine's demo combines them on camera)."""
    import maya.cmds as cmds

    from demos import example_models as models

    if look not in LOOKS:
        raise ValueError("look must be one of %s, not %r" % (", ".join(LOOKS), look))
    parts = _Parts
    parts.look = look
    photo = look == "photo"
    cmds.file(new=True, force=True)
    cmds.currentUnit(time=fps)
    cmds.currentUnit(linear="cm")
    # The scene's colors read as linear sRGB primaries and shown through the plain sRGB view, as Unity's URP shows the
    # delivery with no post: under Maya's default ACEScg and its ACES view an orange door read red-brown (105,45,4)
    # where Unity drew it (139,87,28). A scene setting of this new scene alone, never a preference.
    for flag, value in COLOR_MANAGEMENT.items():
        cmds.colorManagementPrefs(edit=True, **{flag: value})
    tools = _Tools.load()
    root = cmds.group(empty=True, name=ROOT)
    made = []

    # The room: floor, walls and a suspended ceiling around every camera; nothing reaches below the ground plane. Overhead,
    # the services run its length, the unit's own ducts rising into its air duct (USER 11-28: "piping tying
    # our air box to the upper piping in the room, and lots of piping and wires above running the length of the room").
    made.append(models.room(ROOM, parts.material))
    made.append(models.services(ROOM, parts.material, (0, UNIT_Y, 0), models.UNIT_SIZE))
    made.extend(_Lights.hang(tools))  # the course's overhead fixtures, hung over the work and the room
    # The unit: a shell, so the filter shows once the door is open; its keeper takes the latch's cam. Its shell a
    # blue-gray of its own (the room's door shares the plain gray).
    unit = models.unit((0, UNIT_Y, 0), parts.material, latch_at=(28, UNIT_Y, 21))
    parts.swap(unit, "PAINT", "HOUSING")
    models.plate_uvs(unit, (0, UNIT_Y, 0))  # its painted steel, the plate's photo (_Tools.PLATE) at its own size
    made.append(unit)
    # The controller's status lights, inside the unit: red while it is faulted, green once the filter is in.
    for name, offset in models.LED_SPOTS.items():
        made.append(models.status_led(name, [(0, UNIT_Y, 0)[i] + offset[i] for i in range(3)], parts.material))
    # Hinged on its left edge: the door's transform stands on the hinge.
    door = models.door(DOOR_HINGE, parts.material, latch_at=(28, UNIT_Y, 21))
    models.plate_uvs(door, (0, UNIT_Y, 0))  # closed, as it is built: the same plate as the shell it shuts on
    made.append(door)
    cmds.parent(models.latch((28, UNIT_Y, 21), parts.material), door)
    # The slot the filter seats in: a collar from the unit's back to just behind the flange, the gasket's gap.
    made.append(models.filter_slot(SEAT, parts.material))
    made.append(models.cartridge("FILTER", SEAT, parts.material, "FILTER_OLD"))
    # Four screws hold the old filter's flange, each seated: its head's underside on the flange's face.
    for index in range(4):
        angle = math.radians(45 + 90 * index)
        spot = (SEAT[0] + 11.4 * math.cos(angle), SEAT[1] + 11.4 * math.sin(angle), FLANGE)
        screw = tools["SCREW"] if index == 3 else cmds.duplicate(tools["SCREW"])[0]
        screw = _Tools.place(screw, "SCREW_%d" % (index + 1), spot, scale=SCREW_SIZE)
        cmds.setAttr(screw + ".translateZ", FLANGE - _Tools.head_underside(screw))
        cmds.sets(screw, edit=True, forceElement=parts.material("BRASS"))
        _Tools.phillips(screw, parts.material("RECESS"))
        made.append(screw)
    # The cart, between the user and the unit, and what waits on it: the tools on its far side, in the user's view.
    # The cart, the key set and the screwdriver wear one set of images of their own, in the demo's colors, written beside
    # the scene (a run's folder names no person; the kept copies' does): the cart in either look (USER 12-10).
    cart = _Tools.place(tools["CART"], "CART", CART_AT)
    tools_images = parts.textured("TOOLS", _Tools.images(), _Tools.MAPS)
    tools_look = tools_images if photo else None
    cmds.sets(cart, edit=True, forceElement=tools_images)
    made.append(cart)
    top = parts.top(cart, CART_AT[0], CART_AT[2])
    # The key set lies flat, its lowest point on the cart's top (its ring stands up through the keys' bows).
    key = _Tools.place(tools["KEY"], "KEY", (CART_AT[0] - 26.0, top, CART_AT[2] - 14.0), rotate=(0, 0, 90))
    cmds.move(0.0, top + 0.05 - cmds.exactWorldBoundingBox(key)[1], 0.0, key, relative=True, worldSpace=True)
    cmds.sets(key, edit=True, forceElement=tools_look or parts.material("STEEL"))
    made.append(key)
    # The screwdriver a size up (USER 11-28: "a little small"), lying as one is put down: turned off square, its handle
    # on the tray and its tip resting on it too (the shaft slopes by the handle's height over its length).
    driver = _Tools.place(tools["SCREWDRIVER"], "SCREWDRIVER", (CART_AT[0] - 4.0, top, CART_AT[2] - 18.0),
                          rotate=(-4.0, 27.0, 0.0), scale=SCREWDRIVER_SIZE)
    cmds.move(0.0, top + 0.02 - cmds.exactWorldBoundingBox(driver)[1], 0.0, driver, relative=True, worldSpace=True)
    cmds.sets(driver, edit=True, forceElement=tools_look or parts.material("HANDLE"))
    made.append(driver)
    new = models.cartridge("NEW_FILTER", (0, 0, 0), parts.material, "FILTER_NEW")
    # Flange up, on its back cap (7.3 cm of it below its middle): taken, the user sees the flange and its gasket, the
    # face that goes in first. Flange down, it was carried showing its back cap, the gasket facing away.
    cmds.xform(new, translation=(CART_AT[0] + 28.0, top + 7.2, CART_AT[2]), rotation=(-90, 0, 0), worldSpace=True)
    made.append(new)
    if gasket:
        add_gasket(parent=new)
    if photo:
        _Decals.place(parts)  # the printed labels: on the unit, the door and both filters, as each now stands
    view = cmds.spaceLocator(name="VIEW_FRONT")[0]
    cmds.xform(view, translation=VIEW_AT, worldSpace=True)
    cmds.setAttr(view + ".rotateY", VIEW_TURN)
    made.append(view)
    for node in made:
        cmds.parent(node, root)
    if look == "real":
        ExampleKit.dress(root)
        for part in ("KEY", "SCREWDRIVER"):  # the kit's mat is loose, its top nowhere level
            parts.lay(part, "CART")
    share_meshes()
    cmds.select(clear=True)
    led_states()
    if photo and combine:
        combine_textures()  # every textured part in one set; the flat look has none to combine
    return root


#: The example's one texture set (USER 11-28: "combine the maps to a single new set of textures for this demo"): the
#: name of the Texture Combine that gathers every textured part into one atlas and one material.
TEXTURE_SET = "DEMO"
#: The atlas's size. The tools' 2K atlas and the labels' prints (about 3.5 million texels) keep about 0.73 of their
#: linear resolution here (the service card's step lines about 32 px tall, read from a step away), and the combine
#: runs in a minute a build (measured: 59 s; 4096 took 72 s at no supersampling, 249 s at 2), its four maps a quarter
#: of 4096's in every delivery.
TEXTURE_SET_SIZE = 2048


def combine_textures():
    """Every textured part of the example (the cart, the key set, the screwdriver, each printed label) combined into one atlas
    and one material by the Texture Combine (``mtk.TextureCombine``, the panel's engine, as a person runs it): one
    texture set, its maps under the workspace's ``sourceimages/uv_transfer``. Returns its result."""
    import maya.cmds as cmds
    import mayatk as mtk

    parts = ["CART", "KEY", "SCREWDRIVER"] + sorted(cmds.ls("DECAL_*", type="transform") or [])
    result = mtk.TextureCombine().combine(parts, name=TEXTURE_SET, map_size=TEXTURE_SET_SIZE, lightmaps=False)
    cmds.select(clear=True)
    return result


#: The parts there are several of: each set draws one mesh, so the engine holds it once and one stretch of texture serves
#: them all.
REPEATED = (("LIGHT_1", "LIGHT_2", "LIGHT_3", "LIGHT_4"), ("SCREW_1", "SCREW_2", "SCREW_3", "SCREW_4"))
#: The same, but each in a material of its own: one mesh, two sets of images (a used filter and its replacement).
RESKINNED = (("FILTER", "NEW_FILTER"),)


def share_meshes():
    """:data:`REPEATED`'s parts made instances of one mesh by the Auto Instancer (``mtk.AutoInstancer``); what hangs on
    each (a fixture's lamp) stays its own. :data:`RESKINNED`'s too, each keeping the material it wears. Returns how many
    meshes draw them; parts of one set that are not one shape (their UVs count) are an error, said by name: seen
    2026-12-26, a kit whose four lights had a light-map layout each was delivered as four meshes, with nothing said."""
    import maya.cmds as cmds
    import mayatk as mtk

    def shapes(names):
        return [cmds.listRelatives(name, shapes=True, noIntermediate=True, fullPath=True, type="mesh")[0] for name in names]

    drawn = 0
    for names in REPEATED + RESKINNED:
        worn = [sorted(set(cmds.listConnections(shape, type="shadingEngine") or [])) for shape in shapes(names)]
        own = names in RESKINNED and all(len(groups) == 1 for groups in worn)
        if names in RESKINNED and not own:  # a material to some of its faces: no other's twin
            print("%s stay %d meshes: one of them wears more than one material" % (", ".join(names), len(names)), flush=True)
            drawn += len(names)
            continue
        mtk.AutoInstancer.run_once(list(names), check_uvs=True, is_static=False, require_same_material=not own)
        if own:
            for shape, groups in zip(shapes(names), worn):  # each path of the one mesh in its own part's
                cmds.sets(shape, edit=True, forceElement=groups[0])
        meshes = len(set(cmds.ls(shapes(names), uuid=True)))
        if meshes > 1:
            what = "their shapes or their UVs differ" if own else "their shapes, their UVs or their materials differ"
            raise RuntimeError("%s are %d meshes, not one: %s" % (", ".join(names), meshes, what))
        drawn += meshes
    cmds.select(clear=True)
    return drawn


#: The ``real`` look's texture sets, as an engine wants them: the parts that are seen together, or handled together, wear
#: one material and one set of maps. A part brings what hangs on it (the door its latch and labels). What tiles (the
#: room's surfaces, its services), the status lights, which switch alone, and the filters, one mesh in two sets of images
#: (:data:`RESKINNED`), keep theirs.
TEXTURE_SETS = {
    "CABINET": ("UNIT", "CONTROLS", "FILTER_SLOT", "DUCT"),
    "DOOR_SET": ("DOOR",),
    "HANDLED": ("CART", "KEY", "SCREWDRIVER", "SCREW_1", "SCREW_2", "SCREW_3", "SCREW_4", "GASKET"),
}
#: Each set's size, which keeps every part's own detail but for what no view of the walk reads.
TEXTURE_SETS_SIZE = 4096
#: The room between a set's islands, in texels: every texel past an island is its own color on, so this holds the first
#: halvings apart, and the many small islands of a set keep the room for their own detail.
TEXTURE_SETS_PADDING = 6
#: What gets lower levels of detail: the still parts heavy enough for them. What moves holds other parts, or is keyed
#: itself, and a level is a static copy.
LEVELED = ("UNIT", "CONTROLS", "FILTER_SLOT", "CART", "SERVICES")


def combine_sets():
    """The ``real`` look's materials combined into :data:`TEXTURE_SETS` by the Texture Combine. Returns, per set, each of
    its materials' own resolution in it (the texels its map would need across to hold what it keeps)."""
    import maya.cmds as cmds
    import mayatk as mtk

    kept = {}
    for name, parts in TEXTURE_SETS.items():
        made = mtk.TextureCombine().combine([part for part in parts if cmds.objExists(part)], name=name,
                                            map_size=TEXTURE_SETS_SIZE, padding=TEXTURE_SETS_PADDING, lightmaps=False)
        if len(made["results"]) != 1:
            raise RuntimeError("the set %s took %d materials: %s" % (name, len(made["results"]), sorted(made["results"])))
        kept[name] = {str(group): round(stats.resolution(TEXTURE_SETS_SIZE)) for group, stats in made["groups"].items()}
    cmds.select(clear=True)
    return kept


def make_levels():
    """Lower levels of detail for :data:`LEVELED` (``mtk.LodUtils.generate``), once the light is baked: each level is a
    copy, its lightmap with it. The islands' borders are held: a face across two islands of a combined set would read
    whatever part lies between them. Returns ``{part: [triangles per level]}``."""
    import maya.cmds as cmds
    import mayatk as mtk

    made = {}
    for group in mtk.LodUtils.generate([part for part in LEVELED if cmds.objExists(part)], preserve_uv_borders=True):
        levels = cmds.listRelatives(group, children=True, type="transform", fullPath=True) or []
        made[group.rsplit("|", 1)[-1]] = [cmds.polyEvaluate(level, triangle=True) for level in levels]
    cmds.select(clear=True)
    return made


#: What stands still through the whole job: the room, its services and fixtures, the unit's shell, the filter's slot
#: and the cart. A bake of the room's light gives these their maps; what a step moves (the door, the filters, the
#: screws, the tools) is left out of the render and lit, as it moves, by the room the maps were baked in.
STILL = ROOM_PARTS + ("SERVICES", "LIGHT_1", "LIGHT_2", "LIGHT_3", "LIGHT_4", "UNIT", "FILTER_SLOT", "CART")
#: Of it, the room itself: large plain surfaces in one material, so in one map (each instance of a tile its own place in
#: it), baked at twice the size of the rest.
SHELL = ROOM_PARTS


#: What a step moves or switches: out of a bake and its render, lit as it moves by the room's probe.
MOVES = ("DOOR", "FILTER", "NEW_FILTER", "SCREW_1", "SCREW_2", "SCREW_3", "SCREW_4", "KEY", "SCREWDRIVER", "FAULT_LED",
         "OK_LED")


def parts(out=()):
    """Every mesh of the example but *out* and what is under it (long names)."""
    import maya.cmds as cmds

    # Every path: a mesh that several parts share is listed under its first alone.
    listed = {"dag": True, "type": "mesh", "long": True, "allPaths": True}
    skip = set(cmds.ls(list(out), **listed) or []) if out else set()
    return sorted({s.rsplit("|", 1)[0] for s in cmds.ls(ROOT, noIntermediate=True, **listed) if s not in skip})


def still():
    """:data:`STILL`, and what the ``real`` look adds that stands still too."""
    import maya.cmds as cmds

    return STILL + tuple(name for name in ExampleKit.ADDED if cmds.objExists(name))


def bake_lightmaps(preset="mobile", objects=None, out=MOVES, record=True, **options):
    """The room's light baked into lightmaps by the Lightmap Baker's engine (Arnold), as its panel bakes a selection
    of *objects* (what stands still, :func:`still`) and the fixtures' own lamps: a delivery exported after it arrives lit (USER 11-30: the Unity demo's
    room is "Lit by the delivery", never by a bake a demo runs in Unity). *out* is hidden for the bake, its shadow in
    no map (what is keyed the engine leaves out itself). *record* off, the scene names no map. *options* are the
    engine's. Returns the bake's result."""
    import maya.cmds as cmds
    import mayatk as mtk

    objects = still() if objects is None else objects
    missing = [name for name in tuple(objects) + tuple(out) if not cmds.objExists(name)]
    lamps = sorted(cmds.ls("LIGHT_*_lamp", type="transform") or [])
    if missing or not lamps:
        raise RuntimeError("the scene has no %s to bake" % ", ".join(missing or ["fixture lights"]))
    # Lit by what the bake is handed alone (the Scope's own lights): the fixtures' lamps.
    baker = mtk.LightmapBaker.from_preset(preset, include_scene_lights=False, record=record, **options)
    hidden = [name + ".visibility" for name in out if cmds.getAttr(name + ".visibility", settable=True)]
    for plug in hidden:
        cmds.setAttr(plug, False)
    try:
        result = baker.bake(list(objects) + lamps, output_dir=_Baked.folder())
    finally:
        for plug in hidden:
            cmds.setAttr(plug, True)
    if result.refused:
        raise RuntimeError("the room's light did not bake: %s" % result.refused)
    return result


def bake_delivery(preset, resolution, **options):
    """The still parts' light, in two bakes: the room itself (:data:`SHELL`) at twice *resolution*, then the rest, and the
    reflection probe with it. Returns both results."""
    import mayatk as mtk

    rest = tuple(name for name in still() if name not in SHELL)
    # A mesh with no map yet moves, to the baker, and is out of the render: unless told that these stand still, the room
    # bakes empty, with no shadow of the unit on its wall and the fixtures' lamps bare beside the walls.
    kept = mtk.LightmapExcludeSet.members()
    mtk.LightmapExcludeSet.define(kept + list(rest))
    try:
        room = bake_lightmaps(preset, SHELL, resolution=2 * resolution, reflection_probe=False, **options)
    finally:
        mtk.LightmapExcludeSet.define(kept) if kept else mtk.LightmapExcludeSet.clear()
    return [room, bake_lightmaps(preset, rest, resolution=resolution, **options)]


def light_delivery(preset, **options):
    """The open scene lit for an engine, and saved: its materials combined (:func:`combine_sets`), its lamps raised to a
    lit room's level (:meth:`_Lights.deliver`), its light baked (:func:`bake_delivery`, of *preset* and *options*).
    Returns what each did, in plain values (this may run on another machine)."""
    import maya.cmds as cmds

    _open_project()
    sets = combine_sets()
    _Lights.deliver()
    baked = bake_delivery(preset, **options)
    cmds.file(save=True, type="mayaAscii", force=True)
    made = {"sets": sets, "lit": sorted(name.rsplit("|", 1)[-1] for part in baked for name in part.maps),
            "files": sorted({os.path.basename(path) for part in baked for path in part.maps.values()}),
            "probe": str(baked[-1].probe or ""), "verdict": " ".join(str(part.verdict) for part in baked if part.verdict)}
    for said in ("moving", "hidden", "unbaked", "excluded"):
        made[said] = [name for part in baked for name in getattr(part, said)]
    return made


def level_delivery():
    """The open, lit scene's lower levels made (:func:`make_levels`), and saved. Returns them (this too may run on another
    machine)."""
    import maya.cmds as cmds

    _open_project()
    levels = make_levels()
    cmds.file(save=True, type="mayaAscii", force=True)
    return {"levels": levels}


#: What lies loose on the cart: out of the bake with all that moves, so with no shadow there of its own.
LOOSE = ("KEY", "SCREWDRIVER", "NEW_FILTER")
#: What casts them: a point over the cart at the fixtures' height, in line with the nearest two, as wide as a lamp (cm).
SHADE, SHADE_WIDE = "SHADE", 110.0
#: How dark they lie, and how far a part is lifted (cm) before its own is gone.
SHADE_DARK, SHADE_LIFT = 0.6, 25.0


def shadow_delivery():
    """The open scene's loose parts (:data:`LOOSE`) each given a soft shadow on the cart by the Shadow Rig, and saved: an
    engine keeps it under the part as the part is taken and put back. Returns their planes."""
    import maya.cmds as cmds
    import mayatk as mtk

    _open_project()
    lamp = cmds.xform("LIGHT_1_lamp", query=True, worldSpace=True, translation=True)
    source = cmds.parent(cmds.spaceLocator(name=SHADE)[0], ROOT)[0]
    cmds.xform(source, worldSpace=True, translation=(CART_AT[0], lamp[1], lamp[2]))
    mtk.ShadowRig.set_source_softness(source, SHADE_WIDE)
    planes, cart = [], (cmds.ls("CART_LOD0") or ["CART"])[0]
    for name in LOOSE:
        # On the highest of what lies under it: a plane a hair lower is under the mat, and draws nothing.
        ground = max(top for top, _y in _Parts.under(name, cart)) + 0.05
        rig = mtk.ShadowRig.create(name, source_name=source, ground_height=ground)
        cmds.setAttr(rig.shadow_plane + ".fadeHeight", SHADE_LIFT)
        cmds.parent(rig.group, ROOT)
        planes.append(rig.shadow_plane.rsplit("|", 1)[-1])
    mtk.ShadowRig.set_intensity(planes, SHADE_DARK)
    cmds.file(save=True, type="mayaAscii", force=True)
    return {"shadows": planes}


def _open_project():
    """The open scene's own folder as Maya's project: where its maps are read from and written to."""
    import maya.cmds as cmds

    cmds.workspace(os.path.dirname(os.path.dirname(cmds.file(query=True, sceneName=True))), openWorkspace=True)


class _Baked:
    """The viewport's own showing of a bake (USER 12-11: every clip of the room baked), which Maya draws nothing of:
    each baked surface's color times its map, as an engine composites them; what is not baked is lit by a dome in the
    lamps' color and the scene's ``FILL``."""

    #: The dome's level and the fill's, what is not baked as bright as the maps around it.
    DOME, FILL = 0.2, 0.55
    #: The faces given a copy of their material: ``[(members, their own group, the copy's)]``.
    worn = []

    @staticmethod
    def folder():
        import maya.cmds as cmds

        return os.path.join(cmds.workspace(query=True, rootDirectory=True), "sourceimages", "lightmaps").replace(os.sep, "/")

    @classmethod
    def show(cls, out=(), plain=(), live=False, result=None, **options):
        """The example lit by its baked light, off camera: by *result*'s maps, else by a bake of every part but *out*
        (what moves) and *plain* (a tool's subject: in the render, its material its own), which the scene records
        nothing of (*options* are the engine's). With *live*, the scene's lights still draw over the maps (the Light
        Rigs' subject)."""
        import maya.cmds as cmds

        out = tuple(out) + tuple(cmds.ls(*LED_START))  # a status light switches, whatever else stands still
        if result is None:
            options = dict({"resolution": 512}, **options)
            result = bake_lightmaps("mobile", parts(out + tuple(plain)), out, record=False, reflection_probe=False,
                                    **options)
        cls.worn = []
        for node, path in result.maps.items():
            cls.wear(node, "%s/%s" % (cls.folder(), os.path.basename(path)), result.rects[node], live)
        cmds.hide(cmds.ls("LIGHT_*_spot", "BOUNCE", *(["FILL"] if live else []), type="transform"))
        if not live:
            cmds.setAttr("FILL.intensity", cls.FILL)
            cmds.setAttr("FILL.emitSpecular", False)
            dome = cmds.shadingNode("aiSkyDomeLight", asLight=True)
            cmds.setAttr(dome + ".intensity", cls.DOME)
            cmds.setAttr(dome + ".color", *_Lights.COLOR, type="double3")
        cmds.select(clear=True)
        cmds.flushUndo()  # a demo's undo stops at what it did

    @classmethod
    def wearing(cls, on):
        """The baked parts in their lit copies, or (an export's) in the materials the scene is made of."""
        import maya.cmds as cmds

        for members, own, copy in cls.worn:
            cmds.sets(members, edit=True, forceElement=copy if on else own)

    @classmethod
    def wear(cls, node, path, rect, live):
        """Each material of *node* a copy of its own, its color times the map at *path* glowing in place of its
        shading, read by the mesh's lightmap UVs through *rect* (scale, then offset)."""
        import maya.cmds as cmds

        shape = cmds.listRelatives(node, shapes=True, fullPath=True, type="mesh", noIntermediate=True)[0]
        leaf = node.rsplit("|", 1)[-1]
        light = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=leaf + "_baked")
        cmds.setAttr(light + ".ignoreColorSpaceFileRules", True)
        cmds.setAttr(light + ".colorSpace", "Raw", type="string")  # linear light, as rendered
        cmds.setAttr(light + ".fileTextureName", path, type="string")
        place = cmds.shadingNode("place2dTexture", asUtility=True, name=leaf + "_bakedPlace")
        cmds.setAttr(place + ".repeatUV", *rect[:2])
        cmds.setAttr(place + ".offset", *rect[2:])
        cmds.connectAttr(place + ".outUV", light + ".uvCoord")
        cmds.connectAttr(place + ".outUvFilterSize", light + ".uvFilterSize")
        last = cmds.polyUVSet(shape, query=True, allUVSetsIndices=True)[-1]  # the bake's, after the texture's own
        cmds.uvLink(make=True, uvSet="%s.uvSet[%d].uvSetName" % (shape, last), texture=light)
        for group in sorted(set(cmds.listConnections(shape, type="shadingEngine") or [])):
            shader = cmds.listConnections(group + ".surfaceShader")[0]
            if cmds.getAttr(shader + ".emission"):
                continue  # it glows on its own (a lens, a status light)
            worn = [m for m in cmds.sets(group, query=True) or [] if cmds.ls(m, objectsOnly=True, long=True)[0] in (shape, node)]
            copy = cmds.duplicate(shader, inputConnections=True, name="%s_%s" % (leaf, shader))[0]
            lit = cmds.shadingNode("multiplyDivide", asUtility=True, name=copy + "_lit")
            color = cmds.listConnections(shader + ".baseColor", plugs=True)
            if color:
                cmds.connectAttr(color[0], lit + ".input1")
            else:
                cmds.setAttr(lit + ".input1", *cmds.getAttr(shader + ".baseColor")[0])
            cmds.connectAttr(light + ".outColor", lit + ".input2")
            cmds.connectAttr(lit + ".output", copy + ".emissionColor")
            metal = cmds.getAttr(shader + ".metalness")  # a metal's look is half what it mirrors
            cmds.setAttr(copy + ".emission", 1.0 - 0.5 * metal)
            cmds.setAttr(copy + ".base", 1.0 if live else 0.5 * metal)
            made = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=copy + "SG")
            cmds.connectAttr(copy + ".outColor", made + ".surfaceShader")
            cmds.sets(worn, edit=True, forceElement=made)
            cls.worn.append((worn, group, made))


#: The example lit by its baked light in the viewport (:meth:`_Baked.show`), and its materials put back for an export.
show_baked, wear_baked = _Baked.show, _Baked.wearing


def texture_tools():
    """The key set and the screwdriver in their own maps (base color, normal, metallic, roughness: a file each), in a
    scene built in the flat look: what a demo of a texture conversion converts. Returns the material's shading group."""
    import maya.cmds as cmds

    group = _Parts.textured("TOOLS", _Tools.images(), _Tools.MAPS)
    for node in ("KEY", "SCREWDRIVER"):
        cmds.sets(node, edit=True, forceElement=group)
    return group


def constrain_gasket():
    """The new gasket following the new filter by a parent constraint (it is built as the filter's child): the rigged
    part a demo of an export's bake bakes. It keeps its place, and rides the filter into the slot as before. Returns
    the gasket."""
    import maya.cmds as cmds

    gasket = cmds.parent("GASKET", ROOT)[0]
    cmds.parentConstraint("NEW_FILTER", gasket, maintainOffset=True)
    cmds.select(clear=True)
    return gasket


def add_gasket(parent="NEW_FILTER"):
    """The new gasket, fitted behind the new filter's flange: what ``build_scene(gasket=False)`` leaves for an
    artist to add. It rides the filter into the slot."""
    import maya.cmds as cmds

    from demos import example_models

    node = example_models.gasket((0, 0, 0), _Parts.material)
    if parent:
        node = cmds.parent(node, parent)[0]
        cmds.xform(node, translation=(0, 0, 6.4), rotation=(0, 0, 0), objectSpace=True)
    cmds.select(clear=True)
    return node


#: Each status light's emissive group and the state it shows as the task starts. The lights say three things: steady red,
#: the filter is due; flashing red, no filter in the slot; green, all is well.
LED_START = {"FAULT_LED": "red", "OK_LED": "off"}
#: The state each light shows when it is lit.
LED_LIT = {"FAULT_LED": "red", "OK_LED": "green"}
#: How bright each status light glows, a multiple of its color (linear), as bright as each still reads as its color
#: under the delivery's ACES look (``RenderingPolicy.Renderer.ToneMappingDefault``, the WebXR viewer's): ACES bleeds red into a
#: bright saturated green, so the green lit at 4 or 10 read lime to near white (USER 11-28: "the green LED still reads
#: as yellow"); at 0.8 it reads green, (60, 195, 30). Red holds to about 1.5, which its flash (x1.5) stays near.
#: Measured by scripts-79 with Hill's ACES fit.
LED_STRENGTH = {"FAULT_LED": 1.0, "OK_LED": 0.8}


def led_states():
    """The status lights' indicators: the emission states the sheet's ``set`` rows switch (B02: the red flashes
    while the slot is empty; B03: it goes out, the green comes on). Each light is its own group, starting in its :data:`LED_START` state."""
    import maya.cmds as cmds
    from mayatk.mat_utils.emissive_groups import EmissiveGroups

    for name, state in LED_START.items():
        # A status light's glow (the record's strength, glTF's emissive strength): as bright as it reads true under the
        # delivery's look (:data:`LED_STRENGTH`).
        cmds.setAttr(name + "_MAT.emission", LED_STRENGTH[name])
        states = None  # the tool's own: each color a tint of a white glow
        if cmds.listConnections(name + "_MAT.emissionColor", source=True, destination=False):
            # A glow seen through its lens is an image, its color in it: no tint multiplies one, so its state is its weight.
            white = [1.0, 1.0, 1.0]
            states = {"off": {"tint": white, "weight": 0.0}, LED_LIT[name]: {"tint": white, "weight": 1.0}}
        else:
            cmds.setAttr(name + "_MAT.emissionColor", 1.0, 1.0, 1.0, type="double3")
        EmissiveGroups.add_group(name + "_IND", [name])
        EmissiveGroups.set_states(name + "_IND", states)
        EmissiveGroups.set_state(name + "_IND", state)


def camera(name="demo_cam", eye=(150, 240, 540), aim=(14, 124, 20), focal=30.0):
    """The camera the demos watch the job through: the unit whole and the cart's top under it, where each tool
    starts and the new filter leaves from (in a strip of a view a fifth as tall as wide)."""
    import maya.cmds as cmds

    if cmds.objExists(name):
        cmds.delete(name)
    node = cmds.camera(focalLength=focal, nearClipPlane=5, farClipPlane=5000)[0]
    node = cmds.rename(node, name)
    cmds.xform(node, translation=eye, worldSpace=True)
    target = cmds.spaceLocator(name=name + "_aim")[0]
    cmds.xform(target, translation=aim, worldSpace=True)
    cmds.delete(cmds.aimConstraint(target, node, aimVector=(0, 0, -1), upVector=(0, 1, 0), worldUpType="scene"))
    cmds.delete(target)
    return node


def _key(node, attribute, pairs, tangent="auto"):
    """Key *node*'s *attribute* at each ``(time, value)``, or ``(time, value, tangent)`` where one differs."""
    import maya.cmds as cmds

    for pair in pairs:
        time, value = pair[0], pair[1]
        kind = pair[2] if len(pair) > 2 else tangent
        cmds.setKeyframe(node, attribute=attribute, time=time, value=value,
                         inTangentType="linear" if kind == "step" else kind, outTangentType=kind)


def animate(takes):
    """Key each take's motion inside its span. *takes*: ``{take name: (start, end)}`` in frames.

    Every motion is the part's own: a tool goes to its work in the task's player (its work spot) and is keyed
    nowhere, and a part the hand brings to its place is keyed only from where the hand leaves it (set there on
    the take's first frame, which the player skips: the hand has brought it). A fade the sheet keys into a take
    is the take's last half second, so each motion ends before it.
    """
    import maya.cmds as cmds

    keyed = []

    def span(name, lead=3.0, tail=3.0):
        if name not in takes:
            return None
        keyed.append(name)
        start, end = takes[name]
        return start + lead, end - tail

    got = span("A01_1")
    if got:
        _key("LATCH", "rotateZ", [(got[0], 0.0), (got[1], 90.0)])
    got = span("A01_2")
    if got:
        _key("DOOR", "rotateY", [(got[0], 0.0), (got[1], -112.0)])
    for index, take in enumerate(("B01_1", "B01_2", "B01_3", "B01_4")):
        got = span(take, tail=20.0)  # its fade out follows
        if got:
            screw, (start, end) = "SCREW_%d" % (index + 1), got
            rest = cmds.getAttr(screw + ".translateZ")
            out = start + (end - start) * 0.8
            _key(screw, "rotateZ", [(start, 0.0), (out, 720.0)], "linear")  # backed out in two turns
            _key(screw, "translateZ", [(start, rest), (out, rest + 1.5 * SCREW_SIZE), (end, rest + 2.4 * SCREW_SIZE)])
    got = span("B01_5", tail=20.0)
    if got:
        start, end = got
        rest = cmds.getAttr("FILTER.translateZ")
        _key("FILTER", "translateZ", [(start, rest), (end, rest + 36.0)])
    got = span("B02")
    if got:
        start, end = got
        rest = [cmds.getAttr("NEW_FILTER.translate%s" % axis) for axis in "XYZ"]
        turned = cmds.getAttr("NEW_FILTER.rotateX")
        ready = (SEAT[0], SEAT[1], SEAT[2] + 30.0)  # in front of its slot, facing it: where the hand leaves it
        first = takes["B02"][0]  # set in front of its slot on the take's first frame: the pop the player skips
        settle = start + 4.0
        for index, axis in enumerate("XYZ"):
            _key("NEW_FILTER", "translate" + axis,
                 [(first, rest[index], "step"), (first + 1.0, ready[index], "step"), (settle, ready[index]),
                  (end, SEAT[index])])
        _key("NEW_FILTER", "rotateX", [(first, turned, "step"), (first + 1.0, 0.0, "step"), (end, 0.0)])
        if cmds.objExists("GASKET"):
            seated = end - (end - settle) * 0.12
            _key("GASKET", "scaleZ", [(seated, 1.0), (end, 0.6)])  # pressed as the flange meets the unit
    return keyed

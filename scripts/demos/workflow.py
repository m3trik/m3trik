# coding=utf-8
"""The workflow demo: the front page's story with more tools worked in, a prop kit taken from a delivery to an export
that passes.

A prop kit arrives the way a delivery does, in pieces and half broken: three scene files (the cases, the canisters, the
cabinets), each one combined mesh with a texture set of its own. The kit is brought together by the Reference Manager
and the export is tried: four of its checks fail, each fixed by a tool from the same menu (the references unlinked, the
lost texture paths pointed home, the cases given a material from their maps, the four texture sets combined into one
atlas under the size limit), the kit made cheap to draw on the way, and the export passes.

The kit is the front page's model (:class:`front_page.Project`), split off camera by :class:`Kit`; every beat is the
real tool opened from the marking menu and run by its own panel (:class:`stage.Gesture`). Recording it needs the
tests' assets named, as the front page's does: ``MAYATK_TEST_ASSETS=<the tests' assets> python record_demos.py
workflow``.
"""
import hashlib
import math
import os
import shutil

from qtpy import QtCore

from demos.front_page import (ORIGIN, VIEW, Project, _auto_instance, _close, _outliner_row, _panel, _project, _repath,
                              _same, _set_workspace, _stage)
from demos.maya_host import MayaHost
from demos.stage import Scenario

HOST = "maya"
Qt = QtCore.Qt


class Kit(Project):
    """The demo's delivery: the front page's model split into a prop kit of three files, built off camera.

    The model's repeated props (found as Auto Instance finds them) are grouped by kind, each kind combined into one
    mesh with its own texture set: its islands laid out on their own 0-1 square (the atlas region they read, scaled
    up) and its maps resampled there from the atlas (:meth:`mayatk.TextureTransfer.transfer`), written at
    :attr:`MAP_SIZE` as the delivery's uncompressed targa, each over the export's budget (:attr:`LIMIT_MB`). Then each
    kind is broken as a delivery comes broken (:attr:`LOST`, :attr:`BARE`) and saved to a file of its own; the kit's
    own scene is left empty, its camera on the kit.

    The split takes minutes, so the built project is kept beside the runs (:meth:`build`) and placed for each.
    """

    #: Each kind of prop, by how many copies of it the model holds.
    KINDS = {1: "cabinets", 3: "cases", 5: "canisters"}
    #: The kinds whose texture paths point at a drive that is gone (:attr:`Project.LOST`): their maps are in
    #: ``sourceimages/<FOLDER>``, where the Texture Path Editor points them.
    LOST_KINDS = ("canisters",)
    #: The kinds with no material: their maps sit in ``sourceimages/<kind>``, for Game Shader to build one from.
    BARE = ("cases",)
    MAP_SIZE = 2048
    MAP_FORMAT = ".tga"
    #: The export's budget for one map, in MB (the Scene Exporter's Max Size row): a delivery's map (12 MB at
    #: :attr:`MAP_SIZE`) is over it, the combined atlas under it.
    LIMIT_MB = 8
    #: The atlas Texture Combine writes, a side.
    ATLAS = 2048
    #: Bumped when what :meth:`split` writes changes: a kept build of another version is built again.
    VERSION = 5
    #: A scene's color management, in the order it is set (the config before the spaces it names).
    COLOR_MANAGEMENT = ("configFilePath", "cmConfigFileEnabled", "renderingSpaceName", "displayName", "viewName",
                        "outputTransformName")

    @classmethod
    def files(cls, root):
        """``{kind: its scene file}`` under the project *root*."""
        return {kind: os.path.join(root, "scenes", "%s_%s.ma" % (cls.NAME, kind)) for kind in cls.KINDS.values()}

    @classmethod
    def build(cls, work):
        """The project under *work* (``{"root", "scene", "maps", "files"}``), copied from the build kept beside the
        runs, which is made first where there is none of this version."""
        source = os.path.join(os.environ.get(cls.ASSETS_ENV, ""), *cls.SCENE)
        stamp = os.stat(source) if os.path.isfile(source) else None
        key = hashlib.sha1(("%s %s %s %s" % (cls.VERSION, cls.MAP_SIZE, stamp and stamp.st_size,
                                             stamp and int(stamp.st_mtime))).encode("utf-8")).hexdigest()[:12]
        kept = os.path.join(os.path.dirname(os.path.normpath(work)), "_workflow_kit", key)
        if not os.path.isfile(os.path.join(kept, "built.txt")):
            shutil.rmtree(os.path.dirname(kept), ignore_errors=True)  # one build is kept: another version's goes
            cls.split(os.path.join(kept, "source"), os.path.join(kept, cls.NAME))
            with open(os.path.join(kept, "built.txt"), "w", encoding="utf-8") as handle:
                handle.write(key)
        root = os.path.join(work, cls.NAME)
        shutil.copytree(os.path.join(kept, cls.NAME), root, copy_function=cls._place)
        images = os.path.join(root, "sourceimages")
        maps = sorted(os.path.relpath(os.path.join(folder, name), images)
                      for folder, _dirs, names in os.walk(images) for name in names)
        return {"root": root, "scene": os.path.join(root, "scenes", cls.NAME + ".ma"), "maps": maps,
                "files": cls.files(root)}

    @classmethod
    def _place(cls, source, target):
        """*source* copied to *target*, a map linked: a run's maps are the kept build's own files, read and never
        written (each tool writes its result beside them), so a run costs the disk no second kit."""
        if source.lower().endswith(cls.MAP_FORMAT):
            try:
                os.link(source, target)
                return target
            except OSError:
                pass  # another volume, or a file system without links: a copy
        return shutil.copy2(source, target)

    @classmethod
    def split(cls, scratch, root):
        """Write the kit's project to *root* from the front page's scene, built under *scratch* and opened here."""
        import maya.cmds as cmds

        source = Project.build(scratch)
        for folder in ("scenes", "sourceimages", "export"):
            os.makedirs(os.path.join(root, folder), exist_ok=True)
        cmds.file(source["scene"], open=True, force=True)
        atlas = os.path.join(source["root"], "sourceimages", cls.FOLDER)
        for node in cmds.ls(type="file"):
            name = os.path.basename(cmds.getAttr(node + ".fileTextureName").replace("\\", "/"))
            cmds.setAttr(node + ".fileTextureName", os.path.join(atlas, name).replace("\\", "/"), type="string")
        material = cmds.ls(type="shadingEngine")
        material = next(sg for sg in material if sg.startswith(cls.NAME))
        meshes = cls.kinds(material)
        for kind, mesh in meshes.items():
            cls.texture_set(mesh, kind, root, scratch)
        for kind, mesh in meshes.items():
            cls.material(mesh, kind, root)
        # The kit's own scene: nothing in it yet, its camera on where the kit lands.
        cls.aim(VIEW[2] / float(VIEW[3]), list(meshes.values()))
        camera = (cmds.xform("persp", query=True, matrix=True, worldSpace=True),
                  cmds.getAttr("perspShape.centerOfInterest"))
        for kind, mesh in meshes.items():
            cmds.select(mesh)
            cmds.file(cls.files(root)[kind], exportSelected=True, type="mayaAscii", force=True,
                      constructionHistory=False, channels=False, constraints=False, expressions=False, shader=True,
                      preserveReferences=False)
        # The kit's own scene keeps the source's color management: a new scene takes Maya's default (ACES), whose
        # tone curve darkens and saturates every map the kit is referenced in with (the gray canisters went brown).
        managed = [(flag, cmds.colorManagementPrefs(query=True, **{flag: True})) for flag in cls.COLOR_MANAGEMENT]
        cmds.file(new=True, force=True)
        for flag, value in managed:
            cmds.colorManagementPrefs(edit=True, **{flag: value})
        cmds.xform("persp", matrix=camera[0], worldSpace=True)
        cmds.setAttr("perspShape.centerOfInterest", camera[1])
        cmds.file(rename=os.path.join(root, "scenes", cls.NAME + ".ma"))
        cmds.file(save=True, type="mayaAscii", force=True)
        cmds.file(new=True, force=True)
        for path in list(cls.files(root).values()) + [os.path.join(root, "scenes", cls.NAME + ".ma")]:
            with open(path, encoding="latin-1") as handle:
                found = cls.private(handle.read())
            if found:
                raise RuntimeError("%s names the production in %d place(s): nothing is recorded from it"
                                   % (os.path.basename(path), found))
        shutil.rmtree(scratch, ignore_errors=True)

    @classmethod
    def kinds(cls, material):
        """The open scene's one mesh as a mesh per kind of prop, each on *material* (its shading group): the props
        found as Auto Instance finds them (its shells grouped, identical groups instanced), each kind by its count.
        Returns ``{kind: mesh}``."""
        import maya.cmds as cmds
        import mayatk as mtk

        cmds.select(cmds.ls(type="mesh"))
        mtk.AutoInstancer.run_once(None, separate_combined=True)
        tops = [top for top in cmds.ls(assemblies=True) if cmds.listRelatives(top, allDescendents=True, type="mesh")]
        copies = {}
        for top in tops:
            shape = cmds.listRelatives(top, allDescendents=True, type="mesh", fullPath=True)[0]
            copies.setdefault(cmds.ls(shape, uuid=True)[0], []).append(top)
        meshes = {}
        for group in copies.values():
            kind = cls.KINDS[len(group)]
            parts = []
            for top in group:
                twin = cmds.duplicate(top)[0]
                for shape in cmds.listRelatives(twin, allDescendents=True, type="mesh", fullPath=True) or []:
                    part = cmds.listRelatives(shape, parent=True, fullPath=True)[0]
                    parts.append(cmds.parent(part, world=True)[0] if cmds.listRelatives(part, parent=True) else part)
                if cmds.objExists(twin) and not cmds.listRelatives(twin, shapes=True):
                    cmds.delete(twin)
            if len(parts) > 1:
                mesh = cmds.polyUnite(parts, name=kind, constructionHistory=False, mergeUVSets=1)[0]
            else:
                mesh = cmds.rename(parts[0], kind)
            cmds.makeIdentity(mesh, apply=True, translate=True, rotate=True, scale=True)
            cmds.delete(mesh, constructionHistory=True)
            for uv_set in cmds.polyUVSet(mesh, query=True, allUVSets=True) or []:
                if uv_set != "map1":
                    cmds.polyUVSet(mesh, delete=True, uvSet=uv_set)
            cmds.sets(mesh, edit=True, forceElement=material)
            meshes[kind] = mesh
        cmds.delete(tops)
        return meshes

    @classmethod
    def texture_set(cls, mesh, kind, root, scratch):
        """Lay *mesh*'s islands on a 0-1 square of their own (the atlas region they read, scaled up whole: copies of
        one prop keep one layout) and resample its maps there, written as the delivery's: ``sourceimages/<FOLDER>``
        for a kind with a material, ``sourceimages/<kind>`` for one without."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds
        import mayatk as mtk
        from PIL import Image

        # The layouts are written by name through the API: ``polyEditUV`` moves the current set whatever its
        # ``uvSetName``, and on a mesh whose sets were deleted (a gap in its set list) it moves none.
        cmds.polyUVSet(mesh, copy=True, uvSet="map1", newUVSet="own")
        shape = om.MFnMesh(om.MSelectionList().add(mesh).getDagPath(0))
        us, vs = shape.getUVs("map1")
        scale = 1.0 / (max(max(us) - min(us), max(vs) - min(vs)) * 1.02)
        middle = ((min(us) + max(us)) / 2.0, (min(vs) + max(vs)) / 2.0)
        shape.setUVs([0.5 + (u - middle[0]) * scale for u in us], [0.5 + (v - middle[1]) * scale for v in vs], "own")
        written = mtk.TextureTransfer().transfer(mesh, source_uv_set="map1", target_uv_set="own", size=cls.MAP_SIZE,
                                                 output_dir=os.path.join(scratch, kind),
                                                 output_name="%s_%s" % (cls.NAME, kind))
        folder = os.path.join(root, "sourceimages", kind if kind in cls.BARE else cls.FOLDER)
        os.makedirs(folder, exist_ok=True)
        for channels in written.values():
            for path in channels.values():
                stem = os.path.splitext(os.path.basename(path))[0]
                Image.open(path).convert("RGB").save(os.path.join(folder, stem + cls.MAP_FORMAT))
        shape.setUVs(*shape.getUVs("own"), "map1")  # the sets share their assignment: the copy's positions are all
        cmds.polyUVSet(mesh, currentUVSet=True, uvSet="map1")
        cmds.polyUVSet(mesh, delete=True, uvSet="own")
        cmds.delete(mesh, constructionHistory=True)

    @classmethod
    def material(cls, mesh, kind, root):
        """*mesh*'s material as the delivery has it: a network as Game Shader builds one, reading the delivery's own
        maps (Game Shader's prepared copies dropped) and its lighting maps beside them, as the source keeps them; its
        paths stored as the project spells them (lost for :attr:`LOST_KINDS`). None for :attr:`BARE`."""
        import maya.cmds as cmds
        import mayatk as mtk
        import pythontk as ptk

        if kind in cls.BARE:
            cmds.sets(mesh, edit=True, forceElement="initialShadingGroup")
            return
        folder = os.path.join(root, "sourceimages", cls.FOLDER)
        stem = "%s_%s_" % (cls.NAME, kind)
        maps = sorted(name for name in os.listdir(folder) if name.startswith(stem) and name.endswith(cls.MAP_FORMAT))
        engine = mtk.GameShader()
        made = engine.create_network([os.path.join(folder, name) for name in maps], stem[:-1],
                                     config=ptk.OutputTemplates.profile_choices()[0][0], normal_type="OpenGL")
        engine.assign_network([made], [mesh])
        delivered = {ptk.MapFactory.resolve_map_type(name): name for name in maps}
        where = cls.LOST if kind in cls.LOST_KINDS else "sourceimages/" + cls.FOLDER
        for node in cmds.ls(cmds.listHistory(_engines(mesh), allConnections=True) or [], type="file"):
            path = cmds.getAttr(node + ".fileTextureName").replace("\\", "/")
            name = os.path.basename(path)
            if name.startswith(stem):
                name = delivered[ptk.MapFactory.resolve_map_type(name)]
            elif not os.path.isfile(os.path.join(folder, name)):
                shutil.copy2(path, os.path.join(folder, name))  # a lighting map: kept with the maps, as the source's
            cmds.setAttr(node + ".fileTextureName", where + "/" + name, type="string")
        for name in os.listdir(folder):
            if name.startswith(stem) and not name.endswith(cls.MAP_FORMAT):
                os.remove(os.path.join(folder, name))  # Game Shader's prepared copies: not the delivery's


#: The pointer's pace (:attr:`Stage.travel`): at the first demo's, this clip ran 172 s against the storyboard's
#: 103 (2026-12-13). A glide need not be slow; a hold is set where it is read.
TRAVEL = 0.6


def s_setup(run):
    """The kit's empty scene open in a default workspace, the project beside it; the viewport, the Outliner, the
    menu."""
    project = _project(run, Kit)
    _stage(run, project, opened=project["scene"])
    run.stage.travel = TRAVEL


# ---- the state each beat stands on, made by API where the beats before it did not run (``--steps``) ----------------
def _meshes():
    """The kit's meshes in the scene, by their transforms (full paths), every instance's."""
    import maya.cmds as cmds

    shapes = cmds.ls(type="mesh", long=True, noIntermediate=True, allPaths=True)
    return sorted(set(cmds.listRelatives(shapes, parent=True, fullPath=True) or []))


def _of(kind):
    """The meshes of the kit's *kind* (cases, canisters, cabinets): those on its material, else named for it."""
    found = [mesh for mesh in _meshes() if any(kind in engine for engine in _engines(mesh))]
    return found or [mesh for mesh in _meshes() if kind in mesh]


def _engines(node):
    """The shading groups *node*'s shapes are on."""
    import maya.cmds as cmds

    return sorted(set(cmds.listConnections(cmds.listRelatives(node, shapes=True, fullPath=True) or [],
                                           type="shadingEngine") or []))


def _workspace(project):
    import maya.cmds as cmds

    if _same(cmds.workspace(query=True, rootDirectory=True), project["root"]):
        return False
    cmds.workspace(project["root"].replace(os.sep, "/"), openWorkspace=True)
    return True


def _referenced(project):
    import maya.cmds as cmds
    import mayatk as mtk

    if cmds.file(query=True, reference=True) or _meshes():  # referenced, or in the scene by now (under any name)
        return False
    engine = mtk.ReferenceManager()
    for path in project["files"].values():
        engine.add_reference(os.path.splitext(os.path.basename(path))[0], path)
    return True


def _imported(project):
    import maya.cmds as cmds
    import mayatk as mtk

    if not cmds.file(query=True, reference=True):
        return False
    mtk.ReferenceManager().import_references(namespace_mode="remove")
    return True


def _repathed(project):
    import maya.cmds as cmds

    lost = [node for node in cmds.ls(type="file")
            if cmds.getAttr(node + ".fileTextureName").replace("\\", "/").startswith(Kit.LOST)]
    for node in lost:
        name = os.path.basename(cmds.getAttr(node + ".fileTextureName").replace("\\", "/"))
        cmds.setAttr(node + ".fileTextureName", "sourceimages/%s/%s" % (Kit.FOLDER, name), type="string")
    return bool(lost)


def _shaded(project):
    import mayatk as mtk

    bare = [mesh for mesh in _meshes() if _engines(mesh) == ["initialShadingGroup"]]
    if not bare:
        return False
    folder = os.path.join(project["root"], "sourceimages", Kit.BARE[0])
    engine = mtk.GameShader()
    made = engine.create_network([os.path.join(folder, name) for name in sorted(os.listdir(folder))
                                  if name.endswith(Kit.MAP_FORMAT)], "", normal_type="OpenGL")  # the delivery's
    engine.assign_network([made], bare)
    return True


def _instanced(project):
    import maya.cmds as cmds
    import mayatk as mtk

    if cmds.ls("Assembly_*", type="transform"):
        return False
    cmds.select(_meshes())
    mtk.AutoInstancer.run_once(None, separate_combined=True)  # as the beat runs it: one option switched on
    return True


#: Duplicate Grid's counts on X, Y and Z as beat 10 steps them (its spacing as the panel opens: none).
GRID = (3, 1, 3)


def _gridded(project):
    import maya.cmds as cmds
    import mayatk as mtk

    if _grid():
        return False
    canister = _of("canisters")[0]
    mtk.DuplicateGrid.duplicate_grid([canister], GRID, 0, "instance")  # the beat's canister, its first cell
    cmds.select(clear=True)
    return True


def _combined(project):
    import maya.cmds as cmds
    import mayatk as mtk

    if len({engine for mesh in _meshes() for engine in _engines(mesh)}) == 1:  # one material over all
        return False
    mtk.TextureCombine().combine(_meshes(), name=Kit.NAME, map_size=Kit.ATLAS)
    cmds.select(clear=True)
    return True


#: The hose Curve to Tube sweeps (beat 11): its radius and its rings along the path (Path Res), as the beat steps
#: them; Assign Random's roll is seeded so the clip's hose has a hose's orange each recording.
HOSE_RADIUS, HOSE_RINGS, HOSE_SEED = 1.5, 6, 175


def _hose():
    """The hose in the scene: the mesh Curve to Tube made (``tube<n>``), else None."""
    return next((mesh for mesh in _meshes() if mesh.split("|")[-1].startswith("tube")), None)


def _grid():
    """The copies Duplicate Grid made (beat 10), by their transforms."""
    import maya.cmds as cmds

    return cmds.listRelatives(cmds.ls("*_grid_grp", type="transform"), children=True, fullPath=True) or []


def _hose_ends():
    """The world bounds of the canister and the cabinet the hose joins: the grid's copy nearest the view's camera
    (its lid free, the hose drawn in front of the pile) and the kit's cabinets."""
    import maya.cmds as cmds

    camera = cmds.xform("persp", query=True, translation=True, worldSpace=True)

    def away(node):
        box = cmds.exactWorldBoundingBox(node)
        return math.dist([(box[axis] + box[axis + 3]) / 2.0 for axis in range(3)], camera)

    canister = min(_grid() or _of("canisters"), key=away)
    return cmds.exactWorldBoundingBox(canister), cmds.exactWorldBoundingBox(_of("cabinets")[0])


def _hosed(project):
    import random

    import maya.cmds as cmds
    import mayatk as mtk

    if _hose():
        return False
    curve = cmds.curve(degree=3, editPoint=_hose_path(*_hose_ends()))
    tube = mtk.CurveToTube.create(curve, output_type="polygon", radius=HOSE_RADIUS, path_divisions=HOSE_RINGS,
                                  caps=False)
    random.seed(HOSE_SEED)
    mtk.MatUtils.assign_random_mat(tube)
    return True


def _rigged(project):
    import mayatk as mtk

    hose = _hose()
    if hose is None or mtk.TubeRig.for_mesh(hose) is not None:
        return False
    mode = mtk.TubeRig.MODES[0]  # the panel's first mode, as it opens: Spline (Hose/Cable)
    mtk.TubeRig.for_build(hose).build(
        strategy=mode.strategy, num_joints=mode.num_joints, num_controls=mode.num_controls, radius=-1, reverse=False,
        edges=None, enable_stretch=mode.enable_stretch, enable_squash=mode.enable_squash,
        enable_volume=mode.enable_volume, enable_twist=mode.enable_twist, enable_auto_bend=mode.enable_auto_bend)
    return True


#: How far beat 14's drag moves the hose's middle control, in world units (its log ``bent``, 2026-12-13).
BEND = (20.5, 23.1, 0.8)


def _mid_control():
    """The Tube Rig's middle control (it moves the joints), else None."""
    import maya.cmds as cmds

    return next(iter(cmds.ls("*_mid_CTRL", type="transform", long=True)), None)


def _bent(project):
    import maya.cmds as cmds

    control = _mid_control()
    if control is None or any(abs(value) > 0.01 for value in cmds.getAttr(control + ".translate")[0]):
        return False
    cmds.move(*BEND, control, relative=True, worldSpace=True)
    return True


#: The states the beats stand on, in the story's order: each a function that makes its state where it is not so
#: (by the API the beat's tool runs) and says whether it made it.
STATES = (("workspace", _workspace), ("referenced", _referenced), ("imported", _imported),
          ("repathed", _repathed), ("shaded", _shaded), ("instanced", _instanced), ("gridded", _gridded),
          ("hosed", _hosed),
          ("combined", _combined), ("rigged", _rigged), ("bent", _bent))


def _ready(run, upto=None):
    """The state the beat after *upto* starts from: each of :data:`STATES` through *upto* made where it is not so
    (a part recorded alone, ``--steps``)."""
    import maya.cmds as cmds

    stage, project = run.stage, run.state["project"]
    left = [window for window in stage.windows if window is not run.state["menu"]]
    for window in left:  # what a step that failed left open (a part recorded alone goes on from a clean stage)
        window.hide()
        stage.windows.remove(window)
    made = ["closed %s" % window.objectName() for window in left]
    for name, make in STATES if upto else ():
        if make(project):
            made.append(name)
        if name == upto:
            break
    if made:
        cmds.select(clear=True)
        cmds.file(save=True, force=True)
        MayaHost.idle(2.0, redraw=True)
        run.log("ready", made=made)
    if not stage.segment:
        stage.begin("workflow", "Tentacle")


# ---- the beats ------------------------------------------------------------------------------------------------------
def _tool(run, page, listing, path):
    """The tool at *path* opened from the menu: the ring's page *page*, its list *listing*, each row of *path* in
    turn (``("Tools", "Manage", "Reference Manager")``; None for the list's first row, whose text tells a state, as
    the Assign list's ``Assign: <material>`` does), each flyout reached from the row that opens it
    (:meth:`Gesture.reach`), the button let go on the last."""
    from qtpy import QtWidgets

    stage, gesture = run.stage, run.state["gesture"]
    gesture.open()
    if not hasattr(gesture.page, page):
        run.log("no_page", page=page, up=gesture.page.objectName(), shown=[
            window.objectName() for window in QtWidgets.QApplication.topLevelWidgets() if window.isVisible()])
    gesture.glide(getattr(gesture.page, page), seconds=0.4)
    rows = getattr(gesture.page, listing)
    row = rows.get_items()[0] if path[0] is None else gesture.item(rows, path[0])
    gesture.glide(row, seconds=0.3, settle=0.3)
    for name in path[1:]:
        trigger, row = row, gesture.item(row.sublist, name)
        gesture.reach(trigger, row, seconds=0.4, settle=0.3)
    stage.wait(0.2)
    gesture.let_go(on=row)


def _header_menu(run, ui):
    """*ui*'s header menu, opened by its button and held open (it follows the desktop's pointer, which the recording
    never moves)."""
    stage = run.stage
    stage.click(ui.header.buttons["menu"], seconds=0.4, hold=0)
    menu = ui.header.menu
    menu.hide_on_leave = False
    stage.settle(0.3)
    stage.keep_inside(menu)
    stage.wait(0.3)
    return menu


def _spot(run, node):
    """Where *node* is drawn in the stage's viewport: the middle of its bounds, in the view's pixels."""
    import maya.api.OpenMaya as om
    import maya.api.OpenMayaUI as omui
    import maya.cmds as cmds

    box = cmds.exactWorldBoundingBox(node)
    middle = om.MPoint((box[0] + box[3]) / 2.0, (box[1] + box[4]) / 2.0, (box[2] + box[5]) / 2.0)
    port = omui.M3dView.getM3dViewFromModelPanel(run.state["view"].property("demo_panel"))
    x, y, _clipped = port.worldToView(middle)
    return QtCore.QPoint(int(x), int(port.portHeight() - y))


def _click_on(run, nodes, seconds=0.4):
    """*nodes* picked in the viewport: the pointer clicks the first where it is drawn, and what that click picks is
    selected (the viewport's own pick reads the desktop's pointer)."""
    import maya.cmds as cmds

    stage = run.stage
    stage.click(run.state["view"], _spot(run, nodes[0]), seconds=seconds, hold=0)
    cmds.select(nodes)
    MayaHost.idle(0.2)
    stage.settle(0.2)


def _pick(run, node, seconds=0.4):
    """*node* picked by its row in the Outliner, as a person picks it."""
    import maya.cmds as cmds

    outliner, spot = _outliner_row(run, node)
    run.stage.click(outliner, spot, seconds=seconds, hold=0)
    cmds.select(node)  # what that click picks: the Outliner's own pick reads the desktop's pointer
    MayaHost.idle(0.2)
    run.stage.settle(0.2)


def s_workspace(run):
    """Beat 1: the menu under the pointer; the project set as the workspace from it."""
    stage = run.stage
    _ready(run)
    stage.say("Press a hotkey to show the menu")
    stage.wait(0.4)
    _set_workspace(run, read=0.5)


def _references(run):
    """The Reference Manager from the Scene page, dragged up; its panel."""
    _tool(run, "i003", "list003", ("Tools", "Manage", "Reference Manager"))
    return _panel(run, "reference_manager", drag_to=(30, 24))


def s_references(run):
    """Beat 2: the Reference Manager lists the project's scenes; the kit's three files referenced, a click a row."""
    import maya.cmds as cmds

    stage, view = run.stage, run.state["view"]
    _ready(run, "workspace")
    stage.say("Reference Manager: the kit arrives as three files")
    stage.glide(view, (520, 360), 0.4)
    ui = _references(run)
    table = ui.tbl000
    column = run.state["menu"].sb.get_slots_instance(ui).controller.COL_NAME
    names = {table.item(row, column).text(): row for row in range(table.rowCount()) if table.item(row, column)}
    run.log("reference_rows", rows=sorted(names), root=ui.txt000.text())
    port = table.viewport()
    for kind in ("canisters", "cabinets", "cases"):
        row = next(row for name, row in names.items() if name.endswith(kind) or name.endswith(kind + ".ma"))
        rect = table.visualItemRect(table.item(row, column))
        stage.click(port, (rect.left() + 50, rect.center().y()), seconds=0.4, hold=0.1)
        MayaHost.idle(1.0, redraw=True)  # the file loads into the scene
        stage.settle(0.3)
        stage.wait(0.15)
    stage.wait(0.4)
    references = cmds.file(query=True, reference=True) or []
    run.log("referenced", files=[os.path.basename(path) for path in references])
    if len(references) != 3:
        raise RuntimeError("the Reference Manager referenced %d files, not the kit's three" % len(references))
    _close(run, ui)


def _exporter(run):
    """The Scene Exporter from the Scene page, dragged up; set as the kit's export is (off camera, before it shows):
    its folder, its budget for a map (:attr:`Kit.LIMIT_MB`), and nothing that would mend quietly what a tool mends on
    camera (lost paths hunted down, maps resized). Returns the panel and what the demo reads off it."""
    from demos.scene_exporter import Panel

    _tool(run, "i003", "list002", ("Export", "Scene Exporter"))
    ui = run.state["menu"].sb.loaded_ui.scene_exporter
    if not ui.output_grp.isChecked():
        ui.output_grp.setChecked(True)
    ui.txt000.setText(os.path.join(run.state["project"]["root"], "export"))
    ui.txt003.clear()  # its first run on a machine notes the preset it wrote
    panel = Panel(ui)
    panel.row("Resolve Invalid Texture Paths").setChecked(False)
    optimize = panel.row("Optimize Textures")
    optimize.setCurrentIndex(next(i for i in range(optimize.count()) if optimize.itemText(i).upper() == "OFF"))
    panel.row("Max Size (MB)").setValue(Kit.LIMIT_MB)
    _panel(run, "scene_exporter", drag_to=(225, 24), size=(600, 440))
    return ui, panel


def _export(run, ui, panel, answers, caption, read=1.0):
    """Export clicked, its progress framed; each check dialog answered in turn from *answers* (a dialog past them is
    answered Cancel), *caption* said. Returns the answers given and what it wrote."""
    from demos.scene_exporter import CheckDialog, ExportBeats

    stage = run.stage
    beats, dialog = ExportBeats(run, panel.exporter), CheckDialog(run)
    answers = list(answers) + ["Cancel"]
    dialog.arm(answers[0], caption, caption, read=read,
               then=[(answer, caption, caption, read) for answer in answers[1:]])
    beats.arm(hold=1)
    try:
        stage.click(ui.b000, seconds=0.5, hold=0)
    finally:
        beats.disarm()
        dialog.disarm()
    folder = ui.txt000.text()
    written = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    run.log("exported", answers=dialog.answers, written=written, log=panel.log()[-4000:])
    return dialog.answers, written


#: Each failing check's line in the export's log, in the order it runs, and the tool that mends it.
FAILURES = ("check_referenced_objects", "check_valid_paths", "check_default_materials", "check_texture_file_size")


def s_export_stops(run):
    """Beat 3: the Scene Exporter from the same menu; Export; the four checks fail, each dialog read and overridden
    but the last, which stops it; the log's four lines."""
    import maya.cmds as cmds

    from demos.scene_exporter import _point_at

    stage, view = run.stage, run.state["view"]
    _ready(run, "referenced")
    cmds.file(save=True, force=True)  # a saved scene: the export names its file after it
    caption = "Scene Exporter: the export stops. Four checks fail"
    stage.say(caption)
    stage.glide(view, (600, 470), 0.4)
    ui, panel = _exporter(run)
    stage.wait(0.2)
    answers, written = _export(run, ui, panel, ["Override"] * 3, caption)
    if answers != ["Override"] * 3 + ["Cancel"] or written:
        raise RuntimeError("the kit's export did not stop on four checks: answered %r, wrote %r" % (answers, written))
    stage.say(caption)
    if not _point_at(stage, ui.txt003, "check_referenced_objects (overridden)", seconds=0.4, select=True,
                     through="- check_valid_paths"):
        raise RuntimeError("the export's log has no summary of its failed checks")
    stage.wait(1.2)
    _close(run, ui)


def s_unlink(run):
    """Beat 4: the first failure mended: the Unlink and Import All icon in the Reference Manager's footer, the three
    files the scene's own."""
    import maya.cmds as cmds

    stage = run.stage
    _ready(run, "referenced")
    stage.say("1. References left in: Unlink and Import All")
    ui = _references(run)
    button = ui.btn_unlink_import_all
    stage.glide(button, seconds=0.4)
    run.hold_dialog("Yes", 0.9)  # it asks first: the references become the scene's own
    stage.click(button, seconds=0.1, hold=0)
    MayaHost.idle(1.5, redraw=True)
    stage.settle(0.3)
    stage.wait(0.5)
    left = cmds.file(query=True, reference=True) or []
    run.log("unlinked", references=left, meshes=_meshes())
    if left:
        raise RuntimeError("references left after Unlink and Import All: %s" % left)
    _close(run, ui)


def s_repath(run):
    """Beat 5: the second: the lost paths pointed home by the Texture Path Editor, every path at once."""
    stage, view = run.stage, run.state["view"]
    _ready(run, "imported")
    caption = "2. Lost texture paths: Texture Path Editor, every path at once"
    stage.say(caption)  # before the menu walk: the panel's own caption comes too late for a beat it opens
    stage.glide(view, (440, 470), 0.3)
    _repath(run, caption)


def s_shader(run):
    """Beat 6: the third: the cases, on no material, picked; Game Shader builds theirs from the maps picked in its
    file dialog, assigned to the selection."""
    import maya.cmds as cmds

    stage, project = run.stage, run.state["project"]
    _ready(run, "repathed")
    stage.say("3. No material: Game Shader, pick the maps, get the material")
    cases = _of("cases")[0]
    _click_on(run, [cases])
    _tool(run, "i012", "list001", ("Tools", "Materials (scene)", "Game Shader"))
    ui = _panel(run, "game_shader", drag_to=(225, 24))
    menu = _header_menu(run, ui)
    assign = menu.chk_assign_to_selection
    if not assign.isChecked():
        stage.click(assign, (14, assign.height() // 2), seconds=0.4, hold=0.3)
    menu.hide()
    stage.settle(0.2)
    folder = os.path.join(project["root"], "sourceimages", "cases")
    run.state["folders"].pick("cases", (ORIGIN[0] + 330, ORIGIN[1] + 290), files=sorted(os.listdir(folder)))
    stage.click(ui.b000, seconds=0.4, hold=0)
    MayaHost.idle(2.0, redraw=True)  # the maps load into the viewport
    stage.settle(0.3)
    stage.wait(0.7)
    engines = _engines(cases)
    run.log("shaded", engines=engines, log=ui.txt001.toPlainText()[-1500:])
    if not engines or "initialShadingGroup" in engines:
        raise RuntimeError("Game Shader left the cases on %s" % engines)
    cmds.select(clear=True)
    _close(run, ui)


#: The color the brief asks the cases to be.
BLUE = "#2F6BD8"


def _hose_path(canister, cabinet):
    """The points a hose is drawn through from the top of a *canister* to the face of a *cabinet* toward it (each
    a prop's world bounds): up off the lid, out past the canister, down under it and in to the face, clear of the
    props between. All of them stand in one upright plane, the line between the two seen from above, which the curve
    tool draws on (:func:`_drawing_plane`)."""

    def middle(box):
        return [(box[axis] + box[axis + 3]) / 2.0 for axis in range(3)]

    start, to = middle(canister), middle(cabinet)
    start[1] = canister[4]
    across = (start[0] - to[0], start[2] - to[2])
    axis = 0 if abs(across[0]) >= abs(across[1]) else 2  # the cabinet's face toward the canister
    end = list(to)
    end[axis] = cabinet[axis + 3] if across[axis // 2] > 0 else cabinet[axis]
    end[1] = cabinet[1] + 0.6 * (cabinet[4] - cabinet[1])
    reach = math.hypot(start[0] - end[0], start[2] - end[2])
    way = ((start[0] - end[0]) / reach, (start[2] - end[2]) / reach)  # from the cabinet toward the canister
    drop = start[1] - end[1]
    size = max(reach, 0.5 * drop)

    def at(along, height):  # *along* the plane from the face, at *height*
        return [end[0] + way[0] * along, height, end[2] + way[1] * along]

    return [start, at(reach + 0.3 * size, start[1] + 0.1 * size), at(reach + 0.5 * size, start[1] - 0.3 * drop),
            at(0.45 * reach + 0.2 * size, end[1] + 0.08 * drop), end]


def _opener(widget, kind="MenuOption"):
    """The button of *widget*'s option box that shows its *kind* of option (its menu, by default): the one beside it
    named for both."""
    from qtpy import QtWidgets

    name = "%s_%s" % (widget.objectName(), kind)
    return next(child for child in widget.parent().findChildren(QtWidgets.QAbstractButton)
                if child.objectName() == name and child.isVisible())


def _menu_button(menu, text):
    """The button of *menu* whose text is *text*."""
    from qtpy import QtWidgets

    buttons = [button for button in menu.findChildren(QtWidgets.QAbstractButton) if button.isVisible()]
    found = next((button for button in buttons if button.text().replace("&", "") == text), None)
    if found is None:
        raise KeyError("no %r in the menu: %s" % (text, [button.text() for button in buttons]))
    return found


def _swap_color(run, swatch, color):
    """*swatch* set to *color* as a person sets it: a double-click opens its editor, its hex field is typed into, and
    a click beside it closes it (the editor is live: what it shows as it closes is the answer)."""
    from qtpy import QtWidgets

    stage = run.stage
    popup = []

    def find():  # by what it holds: a popup on the recording's desktop is never the active one
        for window in QtWidgets.QApplication.topLevelWidgets():
            field = window.findChild(QtWidgets.QLineEdit, "hex_field") if window.isVisible() else None
            # The editor itself: the panel its swatch stands in holds the field too (the editor is the swatch's
            # child), and the order Qt lists its windows in is not fixed. Acting on the panel closed it, and Maya
            # with it (2026-12-13).
            if field is not None and stage._id(field.window()) == stage._id(window):
                return window
        return None

    def act(editor):
        popup.append(editor)
        stage.add(editor)
        try:
            stage.settle(0.3)
            field = editor.findChild(QtWidgets.QLineEdit, "hex_field")
            stage.click(field, seconds=0.4, hold=0.1)
            field.selectAll()
            stage.type_text(field, color, per_key=0.03)
            stage.key(field, Qt.Key_Return, hold=0.2)
            stage.wait(0.3)
            stage.click_away(editor, (editor.width() + 40, editor.height() // 2), seconds=0.3)
        finally:
            if editor.isVisible():
                editor.close()  # a beat that failed in it never leaves its modal loop holding the run
            if editor in stage.windows:
                stage.windows.remove(editor)

    stage.when_open(find, act, alive=run._armed())
    stage.double_click(swatch, seconds=0.4)
    run.log("swatch", color=swatch.color.name(), popup=bool(popup))


def s_color_swap(run):
    """Beat 7: Color Swap from the Materials page on the cases' color map, opened from the selection and limited to
    it: a swap added, its From picked on the red, its To set to the brief's blue; saved, and the scene reads it."""
    from PIL import Image
    from qtpy import QtWidgets

    from demos.color_swap import _color_spot

    stage = run.stage
    _ready(run, "shaded")
    stage.say("Color Swap: the brief says blue")
    cases = _of("cases")[0]
    _click_on(run, [cases])
    _tool(run, "i012", "list001", ("Tools", "Texture Maps (files)", "Color Swap"))
    ui = next(window for window in QtWidgets.QApplication.topLevelWidgets()
              if window.objectName() == "color_swap" and window.isVisible())
    _panel(run, ui, drag_to=(60, 24), size=(720, 560))
    slots = ui.slots
    opener = _opener(ui.txt000)
    stage.click(opener, seconds=0.4, hold=0)
    menu = ui.txt000.option_box.menu
    menu.hide_on_leave = False
    stage.settle(0.3)
    stage.keep_inside(menu)
    choice = _menu_button(menu, "Selected Objects\u2026")
    stage.glide(choice, (40, choice.height() // 2), 0.4)
    stage.click(choice, (40, choice.height() // 2), seconds=0.1, hold=0)
    menu.hide()
    MayaHost.idle(0.5)
    stage.settle(0.3)
    run.log("color_swap_open", path=os.path.basename(slots.path or ""), region=ui.chk_region.isVisible())
    if not slots.path:
        raise RuntimeError("Color Swap opened no map from the selection")
    if ui.chk_region.isVisible() and not ui.chk_region.isChecked():
        stage.click(ui.chk_region, (14, ui.chk_region.height() // 2), seconds=0.4, hold=0.1)
        stage.settle(0.2)
    stage.click(ui.b001, seconds=0.4, hold=0.1)  # Add Swap: its row picks next
    view = ui.image_view
    x, y = _color_spot(slots.path, lambda r, g, b: r > 110 and r > g + 50 and r > b + 50, "red")
    scale = view.image_size()[0] / float(Image.open(slots.path).width)
    at = view.mapFromScene(QtCore.QPointF(x * scale, y * scale))
    stage.click(view.viewport(), (at.x(), at.y()), seconds=0.5, hold=0.1)
    stage.settle(0.3)
    row = slots._rows[-1]
    _swap_color(run, row["target"], BLUE)
    stage.settle(0.3)
    stage.wait(0.4)
    run.log("swap", source=row["source"].color.name(), target=row["target"].color.name())
    stage.click(slots.save_button, seconds=0.4, hold=0.1)
    MayaHost.idle(1.5, redraw=True)  # the scene reads the result
    stage.settle(0.3)
    stage.wait(0.8)
    import maya.cmds as cmds

    swapped = [cmds.getAttr(node + ".fileTextureName") for node in cmds.ls(type="file")
               if "_swapped" in cmds.getAttr(node + ".fileTextureName")]
    run.log("swapped", reads=swapped, footer=ui.footer.text() if hasattr(ui.footer, "text") else "")
    if not swapped:
        raise RuntimeError("the scene does not read the swapped map")
    cmds.select(clear=True)
    _close(run, ui)


def s_instance(run):
    """Beat 8: each file is one combined mesh; Auto Instance over the three finds the repeated props."""
    import maya.cmds as cmds

    stage, view = run.stage, run.state["view"]
    _ready(run, "shaded")
    stage.say("Each file is one combined mesh; Auto Instance: instance the repeated props")
    cmds.select(_meshes())  # the three, picked as the beat before leaves them
    MayaHost.idle(0.2)
    stage.glide(view, (200, 330), 0.4)
    made = _auto_instance(run)
    for node in made[:3]:
        _pick(run, node, seconds=0.3)
        stage.wait(0.2)
    cmds.select(clear=True)
    MayaHost.idle(0.2)


def s_explode(run):
    """Beat 9: Exploded View from the Display page: every prop pushed out from the kit's middle, and back."""
    import maya.cmds as cmds

    stage, view, gesture = run.stage, run.state["view"], run.state["gesture"]
    _ready(run, "instanced")
    stage.say("Exploded View: every prop is now its own object")
    stage.glide(view, (520, 300), 0.4)
    cmds.select(_meshes())
    MayaHost.idle(0.2)
    gesture.open()
    gesture.glide(gesture.page.i003, seconds=0.4)  # Scene
    gesture.glide(gesture.page.i032, seconds=0.4)  # Display
    gesture.glide(gesture.page.b013, seconds=0.3, settle=0.2)
    stage.wait(0.2)
    gesture.let_go(on=gesture.page.b013)
    ui = _panel(run, "exploded_view", drag_to=(40, 24))
    moved = []
    for button, rest in ((ui.b000, 1.0), (ui.b001, 0.6)):  # Explode, Un-Explode
        stage.click(button, seconds=0.4, hold=0.1)
        MayaHost.idle(0.6, redraw=True)
        stage.settle(0.3)
        stage.wait(rest)
        moved.append(sorted(round(value, 2) for value in cmds.exactWorldBoundingBox(_meshes())))
    run.log("exploded", bounds=moved)
    cmds.select(clear=True)
    MayaHost.idle(0.2)
    _close(run, ui)


def s_grid(run):
    """Beat 10: Duplicate Grid on a canister, from the Duplicate page: Preview on, the counts stepped and the grid
    grown live, its copies instances; Create. The canister is the grid's first cell: no copy stands on it."""
    import maya.cmds as cmds

    stage, gesture = run.stage, run.state["gesture"]
    _ready(run, "instanced")
    stage.say("Duplicate Grid: a pallet of instances")
    canister = _of("canisters")[0]
    _click_on(run, [canister])
    before = len(_meshes())
    gesture.open()
    gesture.glide(gesture.page.i007, seconds=0.4)  # Edit
    gesture.glide(gesture.page.i025, seconds=0.4)  # Duplicate: its page
    gesture.glide(gesture.page.b008, seconds=0.4, settle=0.2)  # Duplicate Grid
    stage.wait(0.2)
    gesture.let_go(on=gesture.page.b008)
    ui = _panel(run, "duplicate_grid", drag_to=(40, 24))
    run.log("grid_panel", counts=[ui.s000.value(), ui.s001.value(), ui.s002.value()],
            spacing=[ui.s003.value(), ui.s004.value(), ui.s005.value()], output=ui.cmb000.currentText())
    if not ui.chk000.isChecked():
        stage.click(ui.chk000, (14, ui.chk000.height() // 2), seconds=0.4, hold=0.2)  # Preview
    MayaHost.idle(0.4, redraw=True)
    stage.settle(0.3)
    for box in (ui.s000, ui.s002):
        for _ in range(2):
            stage.wheel(box, (box.width() // 2, box.height() // 2), 1)
            MayaHost.idle(0.3, redraw=True)
            stage.settle(0.15)
    stage.wait(0.4)
    stage.click(ui.b000, seconds=0.4, hold=0.1)  # Create
    MayaHost.idle(0.6, redraw=True)
    stage.settle(0.3)
    stage.wait(0.6)
    made = len(_meshes()) - before
    run.log("grid", made=made, counts=[ui.s000.value(), ui.s001.value(), ui.s002.value()],
            instanced=len(cmds.ls(cmds.listRelatives(canister, shapes=True, fullPath=True), allPaths=True)))
    if made <= 0:
        raise RuntimeError("Duplicate Grid made no copies")
    spot = [round(v, 2) for v in cmds.xform(canister, q=True, ws=True, t=True)]
    stacked = [c for c in _grid() if [round(v, 2) for v in cmds.xform(c, q=True, ws=True, t=True)] == spot]
    run.log("grid_first_cell", source=canister.split("|")[-1], stacked=len(stacked))
    if stacked:
        raise RuntimeError("a grid copy stands on its source: %s" % stacked)
    cmds.select(clear=True)
    _close(run, ui)


def _port(run):
    """The stage's viewport's own drawing widget, which takes a tool's clicks and drags as Maya's viewport takes a
    person's (the window around it takes none), and its ``M3dView``."""
    import maya.api.OpenMayaUI as omui
    from qtpy import QtWidgets

    from demos.maya_host import wrapInstance

    port = omui.M3dView.getM3dViewFromModelPanel(run.state["view"].property("demo_panel"))
    return wrapInstance(int(port.widget()), QtWidgets.QWidget), port


def _on_port(port, point):
    """Where the world *point* is drawn in *port* (an ``M3dView``), in its widget's pixels."""
    import maya.api.OpenMaya as om

    x, y, _clipped = port.worldToView(om.MPoint(*point))
    return QtCore.QPoint(int(x), int(port.portHeight() - y))


def _drawing_plane(points):
    """An upright construction plane through *points* (:func:`_hose_path`), made live and kept out of the view: in a
    perspective view the curve tool puts a click on the ground, on a live plane where the click meets it."""
    import maya.cmds as cmds

    (x0, _y0, z0), (x1, _y1, z1) = points[0], points[-1]
    reach = math.hypot(x0 - x1, z0 - z1)
    middle = [(a + b) / 2.0 for a, b in zip(points[0], points[-1])]
    turn = math.degrees(math.atan2(-(z0 - z1) / reach, (x0 - x1) / reach))  # its own X along the line between
    plane = cmds.plane(position=middle, rotation=(0.0, turn, 0.0), size=4.0 * reach)
    cmds.makeLive(plane)
    return plane


def _inset(run, image, seconds, title):
    """*image* shown on the stage for *seconds* in a small frameless window over the view's lower left corner,
    *title* above it: what a tool made that the view does not draw (a mesh's UVs)."""
    from qtpy import QtGui, QtWidgets

    stage = run.stage
    window = QtWidgets.QWidget(None, Qt.FramelessWindowHint | Qt.Tool)
    window.setAttribute(Qt.WA_ShowWithoutActivating)
    window.setStyleSheet("QWidget { background: #2b2b2b; color: #ddd; }")
    layout = QtWidgets.QVBoxLayout(window)
    layout.setContentsMargins(8, 6, 8, 8)
    label = QtWidgets.QLabel(title)
    label.setAlignment(Qt.AlignCenter)
    picture = QtWidgets.QLabel()
    picture.setPixmap(QtGui.QPixmap(image).scaled(240, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    layout.addWidget(label)
    layout.addWidget(picture)
    window.adjustSize()
    view = run.state["view"]
    corner = view.mapToGlobal(QtCore.QPoint(16, view.height() - window.height() - 16))  # the view's empty corner
    window.move(corner)
    window.show()
    stage.add(window)
    try:
        stage.settle(0.3)
        stage.wait(seconds)
    finally:
        stage.windows.remove(window)
        window.hide()
        window.deleteLater()


def s_hose(run):
    """Beat 11: a hose drawn from a canister to a cabinet. Maya's curve tool takes a click a point, on an upright
    plane between the two made live off camera (a click in a perspective view lands on the ground otherwise); Curve to
    Tube from the Nurbs page sweeps the curve into a polygon tube, Preview on, its radius and rings stepped; Create.
    Then the Materials page's Assign > Random gives it a material of its own: a flat color the combine reads."""
    import random

    import maya.cmds as cmds

    stage, gesture = run.stage, run.state["gesture"]
    _ready(run, "gridded")
    stage.say("Curve to Tube: draw a hose")
    panel = run.state["view"].property("demo_panel")
    cmds.modelEditor(panel, edit=True, nurbsCurves=True, planes=False)
    widget, port = _port(run)
    points = _hose_path(*_hose_ends())
    plane = _drawing_plane(points)
    before = set(cmds.ls(type="nurbsCurve", long=True))
    cmds.setToolTo(cmds.curveEPCtx(degree=3))
    MayaHost.idle(0.2)
    try:
        for point in points:
            stage.click(widget, _on_port(port, point), seconds=0.35, hold=0.05)
            MayaHost.idle(0.1, redraw=True)
        stage.key(widget, Qt.Key_Return, hold=0.2)
        MayaHost.idle(0.3, redraw=True)
    finally:
        cmds.setToolTo("selectSuperContext")
        cmds.makeLive(none=True)
        cmds.delete(plane)
    made = sorted(set(cmds.ls(type="nurbsCurve", long=True)) - before)
    if not made:
        raise RuntimeError("the curve tool drew no curve")
    curve = cmds.listRelatives(made[0], parent=True, fullPath=True)[0]
    drawn = [cmds.pointPosition("%s.ep[%d]" % (curve, index)) for index in range(len(points))]
    run.log("drawn", curve=curve, off=[round(math.dist(a, b), 2) for a, b in zip(drawn, points)])
    cmds.select(curve)
    stage.wait(0.2)
    gesture.open()
    gesture.glide(gesture.page.i011, seconds=0.4)  # Nurbs
    gesture.glide(gesture.page.b058, seconds=0.4, settle=0.2)  # Curve to Tube
    stage.wait(0.2)
    gesture.let_go(on=gesture.page.b058)
    ui = _panel(run, "curve_to_tube", drag_to=(225, 24))
    if ui.cmb000.currentText() != "Polygon Tube":
        stage.pick(ui.cmb000, "Polygon Tube")
    if not ui.chk000.isChecked():
        stage.click(ui.chk000, (14, ui.chk000.height() // 2), seconds=0.4, hold=0.2)  # Preview
    MayaHost.idle(0.4, redraw=True)
    stage.settle(0.3)
    for box, value in ((ui.s000, HOSE_RADIUS), (ui.s002, HOSE_RINGS)):
        for _ in range(40):
            if box.value() >= value - 1e-6:
                break
            stage.wheel(box, (box.width() // 2, box.height() // 2), 1)
            MayaHost.idle(0.15, redraw=True)
            stage.settle(0.05)
        stage.wait(0.2)
    stage.click(ui.b000, seconds=0.4, hold=0.1)  # Create
    MayaHost.idle(0.6, redraw=True)
    stage.settle(0.3)
    hose = _hose()
    run.log("tube", hose=hose, radius=ui.s000.value(), rings=ui.s002.value(),
            faces=cmds.polyEvaluate(hose, face=True) if hose else 0)
    if hose is None:
        raise RuntimeError("Curve to Tube made no tube")
    _close(run, ui)
    cmds.select(hose)
    MayaHost.idle(0.2)
    random.seed(HOSE_SEED)
    _tool(run, "i012", "list000", (None, "Random"))
    MayaHost.idle(0.4, redraw=True)
    stage.settle(0.3)
    run.log("hose_material", engines=_engines(hose))
    stage.wait(0.6)
    cmds.select(clear=True)


#: RizomUV's own folder (its settings, its command log, its autosaves): a run of it leaves it as the person left it.
RIZOM_PREFS = os.path.join(os.environ.get("APPDATA", ""), "RizomUV")


def _kept(folder):
    """The files in *folder*, by path: their bytes, to put back (:func:`_put_back`)."""
    paths = [os.path.join(folder, name) for name in os.listdir(folder)] if os.path.isdir(folder) else []
    return {path: open(path, "rb").read() for path in paths if os.path.isfile(path)}


def _put_back(folder, kept):
    """*folder* as *kept* (:func:`_kept`) found it: a file changed written back, a file added removed; returns the
    names put back and removed."""
    back = []
    for path, data in kept.items():
        if not os.path.isfile(path) or open(path, "rb").read() != data:
            with open(path, "wb") as handle:
                handle.write(data)
            back.append(os.path.basename(path))
    for path in set(_kept(folder)) - set(kept):
        os.remove(path)
        back.append("-" + os.path.basename(path))
    return back


def s_unwrap(run):
    """Beat 12: the hose unwrapped in RizomUV, from the UV page's RizomUV Bridge: a preset picked, Process Selected,
    RizomUV run hidden on a copy and the UVs brought back; the hose's new shells shown in an inset."""
    import maya.cmds as cmds

    stage, gesture = run.stage, run.state["gesture"]
    _ready(run, "hosed")
    stage.say("RizomUV Bridge: unwrap the hose in a hidden RizomUV")
    hose = _hose()
    _click_on(run, [hose])
    gesture.open()
    gesture.glide(gesture.page.i012, seconds=0.4)  # Materials
    gesture.glide(gesture.page.i018, seconds=0.4)  # UV
    gesture.glide(gesture.page.b032, seconds=0.4, settle=0.2)  # RizomUV Bridge
    stage.wait(0.2)
    gesture.let_go(on=gesture.page.b032)
    ui = _panel(run, "rizom_bridge", drag_to=(225, 24))
    how = stage.pick(ui.cmb000, "unwrap_hard")
    chosen = run.state["menu"].sb.get_slots_instance(ui)._selected_template_mode()
    run.log("preset", how=how, shown=ui.cmb000.currentText(), chosen=chosen)
    if ui.cmb000.currentText() != "unwrap_hard" or not chosen or chosen[0] != "unwrap_hard":
        raise RuntimeError("the preset shown is %r and the one to run %r, not unwrap_hard"
                           % (ui.cmb000.currentText(), chosen))
    stage.wait(0.3)
    shells = cmds.polyEvaluate(hose, uvShell=True)
    kept = _kept(RIZOM_PREFS)
    try:
        stage.click(ui.b000, seconds=0.5, hold=0.15)  # blocks while RizomUV runs: the clip cuts to its end
        MayaHost.idle(1.0, redraw=True)
    finally:
        back = _put_back(RIZOM_PREFS, kept)
    log = ui.txt000.toPlainText()
    run.log("unwrapped", shells=[shells, cmds.polyEvaluate(hose, uvShell=True)], prefs_put_back=back,
            shown=ui.cmb000.currentText(), log=log[-1500:])
    stage.settle(0.3)
    stage.wait(0.5)
    snapshot = os.path.join(run.work, "hose_uvs.png")
    cmds.uvSnapshot(hose, name=snapshot, xResolution=480, yResolution=480, fileFormat="png", overwrite=True,
                    antiAliased=True, redColor=235, greenColor=235, blueColor=235)
    _close(run, ui)
    _inset(run, snapshot, 1.6, "The hose's UVs")
    cmds.select(clear=True)


def s_combine(run):
    """Beat 13: the fourth: Texture Combine over every prop and the hose, the materials merged into one atlas at
    :attr:`Kit.ATLAS`."""
    import maya.cmds as cmds

    stage, view = run.stage, run.state["view"]
    _ready(run, "hosed")
    count = len({engine for mesh in _meshes() for engine in _engines(mesh)})
    words = {3: "three", 4: "four", 5: "five"}
    stage.say("4. Maps too large: Texture Combine, %s materials into one atlas" % words.get(count, count))
    cmds.select(_meshes())
    MayaHost.idle(0.2)
    stage.glide(view, (520, 300), 0.4)
    _tool(run, "i012", "list001", ("Tools", "Materials (scene)", "Texture Combine"))
    ui = _panel(run, "texture_combine", drag_to=(225, 24))
    slots = run.state["menu"].sb.get_slots_instance(ui)
    if not ui.tbl_sources.rowCount() > 1 and hasattr(slots, "_follow_selection"):
        slots._follow_selection()  # the panel's own follow, its event not delivered while a step runs
    stage.settle(0.3)
    stage.pick(ui.cmb_atlas, "Atlas: %d" % Kit.ATLAS)
    stage.glide(ui.tbl_sources, (ui.tbl_sources.width() // 2, 40), 0.5)
    stage.wait(0.6)
    run.log("sources", rows=ui.tbl_sources.rowCount(), atlas=ui.cmb_atlas.currentText())
    stage.click(ui.b000, seconds=0.5, hold=0.15)  # blocks while it bakes the maps: the clip cuts to its end
    MayaHost.idle(2.0, redraw=True)
    cmds.select(clear=True)
    stage.settle(0.3)
    stage.wait(1.0)
    engines = sorted({engine for mesh in _meshes() for engine in _engines(mesh)})
    run.log("combined", engines=engines)
    if len(engines) != 1:
        raise RuntimeError("the combine left %d materials: %s" % (len(engines), engines))
    _close(run, ui)


def _ring_top(port, control):
    """Where *control*'s curve is drawn highest in *port* (an ``M3dView``), in its widget's pixels: a point on its
    line clear of the hose it rings."""
    import maya.api.OpenMaya as om
    import maya.cmds as cmds

    shape = cmds.listRelatives(control, shapes=True, fullPath=True, type="nurbsCurve")[0]
    curve = om.MFnNurbsCurve(om.MSelectionList().add(shape).getDagPath(0))
    low, high = curve.knotDomain
    ring = [_on_port(port, curve.getPointAtParam(low + (high - low) * step / 24.0, om.MSpace.kWorld))
            for step in range(24)]
    return min(ring, key=lambda point: point.y())


def s_rig(run):
    """Beat 14: Tube Rig on the hose, from Quick Rig on the Rigging page: Full Rig, its report read; then a control
    picked and dragged by the move tool's handle, the hose bending after it."""
    import maya.cmds as cmds
    import mayatk as mtk

    stage, gesture = run.stage, run.state["gesture"]
    _ready(run, "combined")
    stage.say("Tube Rig: joints, controls and skin in one click")
    view_panel = run.state["view"].property("demo_panel")
    cmds.modelEditor(view_panel, edit=True, nurbsCurves=True, joints=False, manipulators=True)  # a click on a
    # control's ring picks the control, not the joint drawn over it
    hose = _hose()
    _click_on(run, [hose])
    gesture.open()
    gesture.glide(gesture.page.i013, seconds=0.4)  # Animation
    gesture.glide(gesture.page.i016, seconds=0.4)  # Rigging: its page
    stage.wait(0.2)
    gesture.let_go(on=gesture.page.i016)
    rigging = _panel(run, "rigging")  # up for a pick: where the menu put it
    stage.pick(rigging.cmb002, "Tube Rig")
    _close(run, rigging)
    ui = _panel(run, "tube_rig", drag_to=(225, 24))
    stage.wait(0.2)
    run.hold_dialog("OK", 1.2)  # its report: the rig it made
    before = set(cmds.ls(type="nurbsCurve", long=True))
    stage.click(ui.b000, seconds=0.5, hold=0.1)  # Full Rig
    MayaHost.idle(1.0, redraw=True)
    stage.settle(0.3)
    made = sorted(set(cmds.ls(type="nurbsCurve", long=True)) - before)
    controls = sorted({cmds.listRelatives(shape, parent=True, fullPath=True)[0] for shape in made})
    run.log("rigged", rig=getattr(mtk.TubeRig.for_mesh(hose), "rig_name", None), controls=controls,
            joints=len(cmds.ls(type="joint")), skin=bool(cmds.ls(cmds.listHistory(hose) or [], type="skinCluster")))
    if not controls:
        raise RuntimeError("Tube Rig made no controls on the hose")
    _close(run, ui)
    cmds.select(clear=True)
    # A control dragged: picked by a click, moved by the move tool's handle, as a person bends a hose. The spline's
    # middle control (it moves the joints; a tweak control moves the skin alone), else the one nearest the arc.
    widget, port = _port(run)
    arc = _hose_path(*_hose_ends())[2]
    control = next((node for node in controls if node.endswith("_mid_CTRL")), None) or min(
        (node for node in controls if node.endswith("_CTRL")),
        key=lambda node: math.dist(cmds.xform(node, query=True, rotatePivot=True, worldSpace=True), arc))
    at = _on_port(port, cmds.xform(control, query=True, rotatePivot=True, worldSpace=True))
    stage.click(widget, _ring_top(port, control), seconds=0.5, hold=0.2)  # a curve is picked on its line
    MayaHost.idle(0.2, redraw=True)
    picked = cmds.ls(selection=True, long=True) or []
    if control not in picked:
        cmds.select(control)  # the click met something else first (logged: the recording must not need this)
    stage.key(widget, Qt.Key_W, hold=0.2)  # the move tool, by its key
    MayaHost.idle(0.3, redraw=True)
    by_key = cmds.currentCtx()
    if by_key != "moveSuperContext":
        cmds.setToolTo("moveSuperContext")
        MayaHost.idle(0.3, redraw=True)
    stage.settle(0.3)
    box = cmds.exactWorldBoundingBox(hose)
    start = cmds.xform(control, query=True, translation=True, worldSpace=True)
    stage.drag(widget, at, (at.x() + 40, at.y() - 90), seconds=1.2, approach=0.3, linger=0.3)
    MayaHost.idle(0.3, redraw=True)
    end = cmds.xform(control, query=True, translation=True, worldSpace=True)
    run.log("bent", picked=picked, control=control, tool_by_key=by_key,
            moved=[round(b - a, 2) for a, b in zip(start, end)],
            hose_was=[round(v, 1) for v in box], hose_is=[round(v, 1) for v in cmds.exactWorldBoundingBox(hose)])
    stage.wait(1.0)
    cmds.setToolTo("selectSuperContext")
    cmds.select(clear=True)
    MayaHost.idle(0.2, redraw=True)


def s_export_passes(run):
    """Beat 15: the Scene Exporter again: every check passes, the kit written."""
    import maya.cmds as cmds

    from demos.scene_exporter import _point_at

    stage, view = run.stage, run.state["view"]
    _ready(run, "bent")
    cmds.file(save=True, force=True)
    caption = "Scene Exporter: every check passes"
    stage.say(caption)
    stage.glide(view, (600, 470), 0.4)
    ui, panel = _exporter(run)
    ui.txt003.clear()
    stage.wait(0.2)
    answers, written = _export(run, ui, panel, [], caption)
    if answers or not written:
        raise RuntimeError("the export did not pass: answered %r, wrote %r" % (answers, written))
    stage.say(caption)
    if not _point_at(stage, ui.txt003, "Checks Passed:", seconds=0.4, select=True):
        raise RuntimeError("the export's log does not say every check passed")
    stage.wait(1.4)


def _in_blender(maya_offset):
    """A world offset in Maya's (centimeters, Y up) as it stands in Blender (meters, Z up)."""
    x, y, z = maya_offset
    return [x / 100.0, -z / 100.0, y / 100.0]


#: What beat 16 plays in the Blender the bridge launches (:class:`blender_host.BlenderBeat`): the kit framed, shaded
#: as the bridge's Frame in View left it (Material Preview), the hose's rig shown by its controls (its armature hidden:
#: the importer draws each bone as long as it guesses, BACKLOG 2026-12-13); the hose's middle control dragged as in
#: Maya, the hose bending under the rig Blender rebuilt: straightened, bent the other way, then back as it was sent;
#: then tentacle's menu there, its Scene page opened and let go on nothing.
IN_BLENDER = (("view", None, True, False, "MESH"), ("wait", 0.8),
              ("say", "In Blender the rig is rebuilt: its control bends the hose there too"),
              ("pose", "*_mid_CTRL", _in_blender([-value for value in BEND]), 1.2), ("wait", 0.3),
              ("pose", "*_mid_CTRL", _in_blender((-2 * BEND[0], 0.0, 0.0)), 1.4), ("wait", 0.3),
              ("pose", "*_mid_CTRL", [0.0, 0.0, 0.0], 1.2), ("wait", 0.6),
              ("say", "Blender Bridge: the same menu there"),
              ("glide", (0.45, 0.5), 0.4), ("menu", ("i003",), 0.8), ("wait", 0.6))


def s_send(run):
    """Beat 16: the kit and its rig handed to Blender by the Blender Bridge, from the Scene page's Tools: Send to
    Blender, its question answered Yes (the hose's rig travels as a rig), and the Blender it launches recorded into the
    clip (:mod:`demos.blender_host`): the kit, the hose's control dragged there and the hose bending under it, and the
    same menu there. The panel is set off camera, before it shows: the import template, the whole scene, Blender's
    start-up scene cleared and the kit framed."""
    import maya.cmds as cmds

    from demos.blender_host import BlenderHost

    stage, view = run.stage, run.state["view"]
    _ready(run, "bent")
    stage.say("Blender Bridge: the kit and its rig, sent to Blender")
    stage.glide(view, (600, 470), 0.4)
    _tool(run, "i003", "list003", ("Tools", "Bridges", "Blender Bridge"))
    ui = run.state["menu"].sb.loaded_ui.dcc_bridge
    slots = run.state["menu"].sb.get_slots_instance(ui)
    template = slots._format_combo_label("import", "send_to")  # the list opens on its first, bake_lightmaps
    ui.cmb000.setCurrentIndex(ui.cmb000.findText(template))
    for key, value in (("SCOPE", "all"), ("CLEAR_SCENE", True), ("FRAME_VIEW", True)):  # after: a template's rows
        slots._write_param(key, value)
    chosen = slots._selected_template_mode()
    run.log("bridge", template=chosen, params=slots.collect_param_values(), shown=ui.cmb000.currentText())
    if not chosen or chosen[0] != "import" or slots._read_param("SCOPE") != "all":
        raise RuntimeError("the Blender Bridge is not set to send the scene by its import template: %r" % (chosen,))
    ui = _panel(run, "dcc_bridge", drag_to=(225, 24))
    stage.wait(0.4)
    hose = _hose()
    run.log("sending", hose=hose, bounds=[round(value, 3) for value in cmds.exactWorldBoundingBox(hose)])
    with BlenderHost.launching(run, ready=hose.split("|")[-1], actions=IN_BLENDER):
        run.hold_dialog("Yes", 1.8)  # the rig moves the hose: transfer it (Yes) or bake it (No)
        stage.click(ui.b000, seconds=0.5, hold=0.15)  # Send to Blender: exports, launches Blender, returns
        MayaHost.idle(0.5, redraw=True)
    stage.settle(0.3)
    run.log("sent", log=ui.txt000.toPlainText()[-1500:])
    BlenderHost.wait(run, idle=MayaHost.idle)


def s_close(run):
    """Maya's lists put back as the run found them."""
    run.state["recents"].restore()


def start(work):
    run = Scenario(work, [s_setup, s_workspace, s_references, s_export_stops, s_unlink, s_repath, s_shader,
                          s_color_swap, s_instance, s_explode, s_grid, s_hose, s_unwrap, s_combine, s_rig,
                          s_export_passes, s_send, s_close])
    start.keep = run
    run.start()

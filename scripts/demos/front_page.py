# coding=utf-8
"""The front page's demo (``tentacle/docs/demo.gif``): one scene taken from opened to held to its export checks,
every tool reached from the marking menu.

The story is the one the page has always told: the menu opens under the pointer and a recent scene is opened from
it; the workspace is set; the model draws black, its texture paths pointing at a drive that is gone, and the Texture
Path Editor points every one at the project's folder at once; the model is one combined mesh, and Auto Instance finds
its repeated parts and instances them; the Scene Exporter runs its tasks and its checks, and a check stops the export.

The menu is driven as a hand drives it (:class:`Gesture`): the key held, a button down, the pointer glided over the
pages it opens, the button let go on a row. The pointer is the stage's own, never the desktop's.

The scene is a production model no page may name, kept with the tests' assets outside the repositories. The run
builds a project of its own from it (:class:`Project`): the scene rewritten by node type, its maps copied under the
project's name, and a scene the private denylist still matches refused. Recording it needs that folder named, as
mayatk's tests name it: ``MAYATK_TEST_ASSETS=<the tests' assets> python record_demos.py front_page``.
"""
import itertools
import os
import posixpath
import re
import shutil

from qtpy import QtCore, QtWidgets

from demos.maya_host import MayaHost
from demos.stage import Gesture, Scenario, Stage

HOST = "maya"
Qt = QtCore.Qt

ORIGIN = (40, 40)
SIZE = (1280, 720)
OUTLINER_WIDTH = 230
VIEW = ORIGIN + (SIZE[0] - OUTLINER_WIDTH, SIZE[1])
OUTLINER = (ORIGIN[0] + VIEW[2], ORIGIN[1], OUTLINER_WIDTH, SIZE[1])
#: The Outliner's first line and each line's height, in the window's pixels.
OUTLINER_TOP, OUTLINER_LINE = 34, 20


class Project:
    """The demo's project, built for the run from a scene the tests keep outside the repositories.

    What Auto Instance and the export's size check are shown on has to be real: a combined production mesh and its
    texture set (``MAYATK_TEST_ASSETS``, as mayatk's tests name the folder). Nothing of its naming reaches a frame.
    """

    NAME = "prop_kit"
    ASSETS_ENV = "MAYATK_TEST_ASSETS"
    SCENE = ("instance_separator", "original_mesh.ma")
    MAPS = ("instance_separator", "sourceimages", "Props")
    #: Where the scene looks for its maps as it opens: a drive that is not there.
    LOST = "X:/library/%s/textures" % NAME
    #: The folder of the project's ``sourceimages`` the maps are in, which the demo points the paths at.
    FOLDER = "Props"
    FILL = 0.85  # how much of the view the model's bounds fill in the scene as saved
    #: The node types whose names are the production's, and what each is called here.
    RENAMED = (("StingrayPBS", "_MAT"), ("shadingEngine", "_SG"), ("materialInfo", "_INFO"))

    @classmethod
    def neutral(cls, text):
        """*text* (a Maya ASCII scene) under the project's names: its shader, its shading group, and every path to a
        map (each file node's, and each the shader's own graph keeps), moved to :attr:`LOST`. Returns
        ``(text, {a file node's map in the source: its name here})``."""
        for kind, suffix in cls.RENAMED:
            for index, old in enumerate(re.findall(r'^createNode %s -n "([^"]+)";' % kind, text, re.M)):
                new = cls.NAME + suffix + (str(index + 1) if index else "")
                text = re.sub(r"(?<![\w])%s(?![\w])" % re.escape(old), new, text)
        maps = {}

        def moved(match, keep=None):
            name = posixpath.basename(match.group(2).replace("\\", "/"))
            stem, extension = os.path.splitext(name)
            kind = re.search(r"_([A-Z]+)$", stem)  # a map-type suffix: the one part of a map's name that is kept
            here = "%s_atlas_%s%s" % (cls.NAME, kind.group(1), extension) if kind else name
            if keep is not None:
                keep[name] = here
            return match.group(1) + cls.LOST + "/" + here + match.group(3)

        text = re.sub(r'(setAttr "\.ftn" -type "string" ")([^"]+)(";)', lambda found: moved(found, maps), text)
        # The shader's graph (ShaderFX, a string of ``key=... v=<type> <value>`` lines) names each map's file too.
        text = re.sub(r'(texturepath=\d+ e=\d+ v=\d+ )([^"\\]+)(\\n)', moved, text)
        return text, maps

    @staticmethod
    def private(text):
        """How many places of *text* the workspace's private denylist matches (``check_public_hygiene``). A count:
        what it matched is never said. With no denylist kept nothing can be checked, so it raises: the recording's
        frames go to a public repo, and a guard that cannot look must not pass."""
        import check_public_hygiene as hygiene

        pattern = hygiene.load_denylist(hygiene.DEFAULT_DENYLIST)
        if pattern is None:
            raise RuntimeError(
                f"No private denylist at {hygiene.DEFAULT_DENYLIST}: the scene cannot be checked for private names, "
                "so it is not recorded."
            )
        return sum(1 for _match in pattern.finditer(text))

    @classmethod
    def build(cls, work):
        """Write the project under *work*: the scene, its maps in ``sourceimages/<FOLDER>``. Returns
        ``{"root", "scene", "maps"}``."""
        assets = os.environ.get(cls.ASSETS_ENV, "")
        source = os.path.join(assets, *cls.SCENE)
        if not os.path.isfile(source):
            raise RuntimeError("the front page's scene is kept outside the repositories: point %s at the tests' "
                               "assets folder (it holds %s)" % (cls.ASSETS_ENV, "/".join(cls.SCENE)))
        if os.path.exists(cls.LOST):
            raise RuntimeError("the folder the scene's maps are lost in (%s) exists here" % cls.LOST)
        root = os.path.join(work, cls.NAME)
        images = os.path.join(root, "sourceimages", cls.FOLDER)
        for folder in (os.path.join(root, "scenes"), images, os.path.join(root, "export")):
            os.makedirs(folder, exist_ok=True)
        with open(source, encoding="latin-1") as handle:  # a byte each way: the mesh's data is left as it is
            text, maps = cls.neutral(handle.read())
        found = cls.private(text + "\n".join(maps.values()))
        if found:
            raise RuntimeError("the scene still names its production in %d place(s) after the rewrite: nothing is "
                               "recorded from it" % found)
        scene = os.path.join(root, "scenes", cls.NAME + ".ma")
        with open(scene, "w", encoding="latin-1", newline="") as handle:
            handle.write(text)
        for name, here in maps.items():
            shutil.copyfile(os.path.join(assets, *cls.MAPS, name), os.path.join(images, here))
        return {"root": root, "scene": scene, "maps": sorted(maps.values())}

    @classmethod
    def frame(cls, scene, aspect):
        """Save *scene* with its camera on the model, as a person leaves a scene they worked in: opened from the menu
        it fills :data:`FILL` of a view of *aspect* (width over height). The camera keeps its direction and comes
        closer. Maya's own fit (``viewFit``) measures the main window's view, which is not the recording's."""
        import maya.cmds as cmds

        cmds.file(scene, open=True, force=True)
        distance = cls.aim(aspect)
        cmds.file(save=True, force=True)
        cmds.file(new=True, force=True)
        return distance

    @classmethod
    def aim(cls, aspect, nodes=None):
        """Bring the ``persp`` camera onto *nodes* (every mesh of the open scene) so their bounds fill :data:`FILL` of
        a view of *aspect*; returns its distance (:meth:`frame`)."""
        import maya.cmds as cmds

        box = cmds.exactWorldBoundingBox(nodes or cmds.ls(type="mesh"))
        center = [(box[axis] + box[axis + 3]) / 2.0 for axis in range(3)]
        matrix = cmds.xform("persp", query=True, matrix=True, worldSpace=True)
        right, up, back = matrix[0:3], matrix[4:7], matrix[8:11]  # the camera looks down its own -Z
        # Half the view's width at a distance of one, the film fitted to the view's width (Maya's default fit).
        across = cmds.getAttr("perspShape.horizontalFilmAperture") * 25.4 / 2.0 / cmds.getAttr("perspShape.focalLength")
        distance = 0.0
        for corner in itertools.product(*zip(box[:3], box[3:])):  # the nearest the camera holds every corner from
            offset = [corner[axis] - center[axis] for axis in range(3)]
            u, v, w = (sum(a * b for a, b in zip(offset, axis)) for axis in (right, up, back))
            distance = max(distance, abs(u) / (cls.FILL * across) + w, abs(v) / (cls.FILL * across / aspect) + w)
        cmds.xform("persp", worldSpace=True, translation=[center[axis] + back[axis] * distance for axis in range(3)])
        cmds.setAttr("perspShape.centerOfInterest", distance)
        return distance


class Recents:
    """Maya's recent files and projects as the demo's lists show them: the run's own, set in memory.

    The lists are Maya's option variables, which hold a person's own scenes. They are set for the run, put back as it
    ends, and never saved: the run's Maya is ended by force, and ``addRecentProject`` (which reads the saved lists
    back and saves them again, from ``setProject``) is made a no-op in this instance.
    """

    VARIABLES = ("RecentFilesList", "RecentFilesTypeList", "RecentProjectsList")

    def __init__(self):
        import maya.cmds as cmds
        import maya.mel as mel

        self.kept = {name: list(cmds.optionVar(query=name) or []) if cmds.optionVar(exists=name) else None
                     for name in self.VARIABLES}
        mel.eval("global proc addRecentProject(string $project) {}")

    @staticmethod
    def _set(name, values):
        import maya.cmds as cmds

        cmds.optionVar(clearArray=name)
        for value in values:
            cmds.optionVar(stringValueAppend=(name, value))

    def show(self, files, projects):
        """The lists a menu reads from here: *files* (scenes) and *projects* (workspace folders)."""
        self._set("RecentFilesList", [path.replace(os.sep, "/") for path in files])
        self._set("RecentFilesTypeList", ["mayaAscii"] * len(files))
        self._set("RecentProjectsList", [path.replace(os.sep, "/") for path in projects])

    def restore(self):
        import maya.cmds as cmds

        for name, values in self.kept.items():
            if values is None:
                cmds.optionVar(remove=name)
            else:
                self._set(name, values)


def _outliner(rect, name="demoOutliner"):
    """A frameless window holding Maya's Outliner at *rect* ``(x, y, w, h)``; returns its widget."""
    import maya.cmds as cmds
    import maya.OpenMayaUI as omui

    from demos.maya_host import wrapInstance

    x, y, width, height = rect
    if cmds.window(name, exists=True):
        cmds.deleteUI(name)
    window = cmds.window(name, titleBar=False, sizeable=False, widthHeight=(width, height))
    cmds.frameLayout(labelVisible=False, borderVisible=False)
    panel = cmds.outlinerPanel(menuBarVisible=False)
    editor = cmds.outlinerPanel(panel, query=True, outlinerEditor=True)
    cmds.outlinerEditor(editor, edit=True, mainListConnection="worldList", selectionConnection="modelList",
                        showShapes=False, showSetMembers=False, showDagOnly=True, ignoreDagHierarchy=False,
                        setFilter="defaultSetFilter")
    cmds.showWindow(window)
    cmds.window(window, edit=True, topLeftCorner=(y, x), widthHeight=(width, height))
    widget = wrapInstance(int(omui.MQtUtil.findWindow(window)), QtWidgets.QWidget)
    widget.setProperty("demo_editor", editor)
    return widget


def s_setup(run):
    """An empty scene in a default workspace, the project beside it; the viewport, the Outliner and the menu."""
    project = _project(run, Project)
    _stage(run, project, files=[project["scene"]], frame=project["scene"])


def _project(run, builder):
    """*builder*'s project (:class:`Project` or one extending it), built under the run's own folders: what the frames
    show stays free of this machine's user, as the Scene Exporter's demo sets it."""
    from uitk.testing import TestSandbox

    os.environ["PYTHONTK_TEMP_ROOT"] = os.path.join(run.work, "tmp")
    os.environ["LOGNAME"] = "artist"
    TestSandbox.activate()
    os.environ["PYTHONTK_CACHE_ROOT"] = os.path.join(run.work, "cache")
    project = builder.build(run.work)
    run.log("project", root=project["root"], scene=project["scene"], maps=project["maps"])
    return project


def _stage(run, project, files=(), frame=None, opened=None):
    """The stage a menu-driven demo records: the recent lists set (*files*, and the project beside a default
    workspace, the one open), *frame* saved framed (:meth:`Project.frame`) or *opened* open; the viewport, the
    Outliner and the menu."""
    import maya.cmds as cmds

    recents = Recents()
    default = os.path.join(run.work, "default")
    os.makedirs(default, exist_ok=True)
    MayaHost.workspace(project["root"])  # each a workspace of its own: its workspace.mel written
    MayaHost.workspace(default)
    if frame:
        run.log("framed", distance=Project.frame(frame, VIEW[2] / float(VIEW[3])))
    if opened:
        cmds.file(opened, open=True, force=True)
    recents.show(list(files), [default, project["root"]])
    view = MayaHost.viewport(VIEW, camera="persp")
    # Lit and selectable as a person's own viewport is: the default light, the selection drawn.
    cmds.modelEditor(view.property("demo_panel"), edit=True, displayLights="default", selectionHiliteDisplay=True)
    outliner = _outliner(OUTLINER)
    menu = MayaHost.menu()
    run.stage = Stage(os.path.join(run.work, "frames"), ORIGIN + SIZE, gpu_windows=[view, outliner])
    run.stage.before_frame = MayaHost.refresh
    run.stage.cursor = view.mapToGlobal(QtCore.QPoint(VIEW[2] // 2, VIEW[3] // 2))
    cmds.file(modified=False)  # the windows made count as changes: an empty scene has nothing to save
    run.state.update(project=project, recents=recents, view=view, outliner=outliner, menu=menu,
                     gesture=Gesture(run, menu), folders=FolderDialog(run))
    run.log("menu", bindings=dict(menu._bindings), key=menu._activation_key_str,
            screen=[menu.x(), menu.y(), menu.width(), menu.height()])


class FolderDialog:
    """A tool's folder or file dialog, drawn by Qt: the system's own is a window of the desktop's, which a recording
    can neither show nor drive. Armed before the click that raises it (:meth:`pick`), it is answered on camera: the
    folder's row clicked (for files, the folder opened and its files marked), then the dialog's own accept button."""

    def __init__(self, run):
        self.run, self.dialog = run, None
        QtWidgets.QFileDialog.getExistingDirectory = staticmethod(self.ask)
        QtWidgets.QFileDialog.getOpenFileNames = staticmethod(self.ask_files)

    def ask(self, parent=None, caption="", directory="", options=None):
        """What ``QFileDialog.getExistingDirectory`` answers: the folder chosen, or "" when dismissed."""
        dialog = QtWidgets.QFileDialog(parent, caption, directory)
        dialog.setFileMode(QtWidgets.QFileDialog.Directory)
        chosen = self._exec(dialog, QtWidgets.QFileDialog.DontUseNativeDialog | QtWidgets.QFileDialog.ShowDirsOnly)
        return chosen[0] if chosen else ""

    def ask_files(self, parent=None, caption="", directory="", filter="", selectedFilter="", options=None):
        """What ``QFileDialog.getOpenFileNames`` answers: ``(the files chosen, the filter)``, none when dismissed."""
        dialog = QtWidgets.QFileDialog(parent, caption, directory, filter)
        dialog.setFileMode(QtWidgets.QFileDialog.ExistingFiles)
        return self._exec(dialog, QtWidgets.QFileDialog.DontUseNativeDialog), filter

    def _exec(self, dialog, options):
        """*dialog* shown as a recording can show it, until answered: what it chose, [] when dismissed."""
        dialog.setOptions(options)
        dialog.setViewMode(QtWidgets.QFileDialog.List)
        dialog.setSidebarUrls([])  # the places it lists are a person's own
        dialog.resize(560, 340)
        self.dialog = dialog
        try:
            return dialog.selectedFiles() if dialog.exec() else []
        finally:
            self.dialog = None
            dialog.deleteLater()

    def pick(self, name, at, files=()):
        """Once the dialog is up, move it to *at* ``(x, y)`` of the desktop, click its folder *name* and accept; with
        *files* (their names), the folder opened and those files marked (the first clicked, the last with Shift held)
        before the accept."""
        import traceback

        run, stage = self.run, self.run.stage

        def find():
            return self.dialog if self.dialog is not None and self.dialog.isVisible() else None

        def listed(dialog, names):
            """The list view of *dialog* and its rows named *names*, waited for: a folder's rows are read off the
            disk as it shows."""
            found, rows = [], []
            for _ in range(40):
                stage.settle(0.1)
                view = dialog.findChild(QtWidgets.QListView, "listView")
                model, root = view.model(), view.rootIndex()
                rows = [model.index(row, 0, root) for row in range(model.rowCount(root))]
                found = [row for row in rows if row.data() in names]
                if len(found) == len(names):
                    break
            run.log("folder_dialog", title=dialog.windowTitle(), folder=dialog.directory().absolutePath(),
                    rows=[row.data() for row in rows])
            if len(found) != len(names):
                raise KeyError("the dialog lists none of %r" % sorted(set(names) - {row.data() for row in found}))
            return view, sorted(found, key=lambda row: row.row())

        def act(dialog):
            stage._grabbed = None  # the press that raised it is spent
            dialog.move(*at)
            stage.add(dialog)
            try:
                view, (index,) = listed(dialog, [name])
                stage.wait(0.4)
                view = dialog.findChild(QtWidgets.QListView, "listView")
                if files:
                    stage.double_click(view.viewport(), view.visualRect(index).center(), seconds=0.4)
                    view, marked = listed(dialog, list(files))
                    stage.click(view.viewport(), view.visualRect(marked[0]).center(), seconds=0.4, hold=0.1)
                    if len(marked) > 1:
                        stage.hold_mods(Qt.ShiftModifier)
                        stage.click(view.viewport(), view.visualRect(marked[-1]).center(), seconds=0.3, hold=0.1)
                        stage.hold_mods(Qt.NoModifier)
                    stage.wait(0.3)
                else:
                    stage.click(view.viewport(), view.visualRect(index).center(), seconds=0.4, hold=0.3)
                accept = dialog.findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.Open)
                stage.click(accept, seconds=0.4, hold=0)
            except Exception:  # noqa: BLE001 - logged, and the dialog closed: an open one would hold the run
                run.log("folder_dialog_error", error=traceback.format_exc()[-1500:])
                dialog.reject()
            finally:
                if dialog in stage.windows:
                    stage.windows.remove(dialog)

        stage.when_open(find, act, alive=run._armed())


def _same(a, b):
    """Whether the paths *a* and *b* name one place."""
    def spelled(path):
        return os.path.normcase(os.path.normpath(path or "x")).rstrip("\\/")

    return spelled(a) == spelled(b)


def _ready(run, workspace=False, textures=False, instanced=False):
    """The state a beat starts from, made by API where the beats before it did not run (a part recorded alone,
    ``--steps``): the scene open, then the *workspace* set, its *textures* found, its mesh *instanced*."""
    import maya.cmds as cmds
    import mayatk as mtk

    stage, project = run.stage, run.state["project"]
    made = []
    if not _same(cmds.file(query=True, sceneName=True), project["scene"]):
        cmds.file(project["scene"], open=True, force=True)
        made.append("scene")
    if workspace and not _same(cmds.workspace(query=True, rootDirectory=True), project["root"]):
        cmds.workspace(project["root"].replace(os.sep, "/"), openWorkspace=True)
        made.append("workspace")
    if textures:
        for node in cmds.ls(type="file"):
            path = cmds.getAttr(node + ".fileTextureName").replace("\\", "/")
            here = "sourceimages/%s/%s" % (Project.FOLDER, posixpath.basename(path))
            if not path.endswith(here):  # Maya answers with the path in full once it has found the file
                cmds.setAttr(node + ".fileTextureName", here, type="string")
                made.append(node)
    if instanced and not cmds.ls("Assembly_*", type="transform"):
        cmds.select(cmds.ls(assemblies=True)[-1])
        mtk.AutoInstancer.run_once(None, separate_combined=True)  # as the beat runs it: one option switched on
        made.append("%d instances" % len(cmds.ls("Assembly_*", type="transform")))
    if made:
        cmds.select(clear=True)
        cmds.file(modified=False)
        MayaHost.idle(2.0, redraw=True)
        run.log("ready", made=made)
    if not stage.segment:
        stage.begin("front_page", "Tentacle")


def _panel(run, name, drag_to=None, size=None):
    """The panel *name* the menu just opened (or the window *name* is), put on the stage at *size* ``(w, h)`` where
    given (the size a person left it at), then dragged by its header to *drag_to* ``(x, y)`` of the stage."""
    stage, menu = run.stage, run.state["menu"]
    ui = getattr(menu.sb.loaded_ui, name) if isinstance(name, str) else name
    name = ui.objectName()
    if size is not None:
        ui.resize(*size)
    stage.keep_inside(ui)
    stage.add(ui)
    stage.settle(0.3)
    run.log("panel", name=name, visible=ui.isVisible(), geometry=[ui.x(), ui.y(), ui.width(), ui.height()])
    if not ui.isVisible():
        raise RuntimeError("the menu did not open the %s panel" % name)
    if drag_to is not None:
        header = ui.header
        grip = QtCore.QPoint(60, header.height() // 2)
        start = header.mapToGlobal(grip)
        end = QtCore.QPoint(ORIGIN[0] + drag_to[0], ORIGIN[1] + drag_to[1]) + (start - ui.pos())
        stage.drag(header, grip, header.mapFromGlobal(end), seconds=0.6, approach=0.3, linger=0.1)
        stage.settle(0.2)
    return ui


def _close(run, ui):
    """Close a panel by its header's own button; off the stage."""
    stage = run.stage
    button = getattr(getattr(ui, "header", None), "buttons", {}).get("hide")
    if button is not None and button.isVisible():
        stage.click(button, seconds=0.4, hold=0)
    if ui.isVisible():
        ui.hide()
    if ui in stage.windows:
        stage.windows.remove(ui)
    stage.settle(0.3)


def _outliner_row(run, node):
    """Where *node*'s row is in the Outliner: the middle of its line, top-level nodes one line each in scene order."""
    import maya.cmds as cmds

    outliner = run.state["outliner"]
    order = cmds.ls(assemblies=True)
    line = order.index(node) if node in order else len(order)
    return outliner, QtCore.QPoint(90, OUTLINER_TOP + line * OUTLINER_LINE + OUTLINER_LINE // 2)


def s_open(run):
    """The menu under the pointer, and a recent scene opened from it."""
    import maya.cmds as cmds

    stage, gesture, project = run.stage, run.state["gesture"], run.state["project"]
    stage.begin("front_page", "Tentacle")
    stage.say("Press a hotkey to show the menu")
    stage.wait(0.6)
    cmds.file(modified=False)  # an empty scene: nothing to save before another opens
    gesture.open(read=0.5)
    stage.wait(0.4)
    gesture.glide(gesture.page.i003, seconds=0.4)  # Scene
    recent = gesture.item(gesture.page.list000, "Recent Files")
    gesture.glide(recent, seconds=0.3, settle=0.4)
    row = next(row for row in recent.sublist.get_items() if _same(str(row.item_data()), project["scene"]))
    gesture.glide(row, (60, row.height() // 2), seconds=0.4, settle=0.2)
    stage.wait(0.4)
    gesture.let_go(on=row)
    MayaHost.idle(2.0, redraw=True)
    stage.settle(0.3)
    stage.wait(0.7)
    run.log("opened", scene=cmds.file(query=True, sceneName=True), meshes=cmds.ls(type="mesh"),
            camera=[round(value, 2) for value in cmds.xform("persp", query=True, translation=True, worldSpace=True)])
    if not _same(cmds.file(query=True, sceneName=True), project["scene"]):
        raise RuntimeError("the recent scene did not open from the menu")


def s_workspace(run):
    """The project set as the workspace, from the menu's Workspace list."""
    _ready(run)
    run.stage.say("Set the workspace")
    _set_workspace(run)


def _set_workspace(run, read=0.0):
    """The project set as the workspace from the ring's Workspace list (Set Workspace > Recent Workspaces), the
    heads-up page held *read* seconds first (:meth:`Gesture.open`); its report read."""
    import maya.cmds as cmds

    stage, gesture, project, view = run.stage, run.state["gesture"], run.state["project"], run.state["view"]
    stage.glide(view, (430, 300), 0.4)
    gesture.open(read=read)
    ring = gesture.page
    region = ring.region_B  # the ring's lower half: its Workspace button shows as the pointer comes over it
    gesture.glide(region, (region.width() // 2, 34), seconds=0.3, settle=0.2)
    gesture.glide(ring.i000, seconds=0.3, settle=0.3)
    listing = gesture.page.list000
    set_workspace = gesture.item(listing, "Set Workspace")
    # The list comes up under the pointer, on the row wanted: a row opens its flyout as the pointer comes onto it, so
    # the pointer leaves it for the row below and comes back.
    gesture.glide(gesture.item(listing, "Edit Workspace"), seconds=0.2, settle=0.1)
    gesture.glide(set_workspace, seconds=0.2, settle=0.3)
    recent = gesture.item(set_workspace.sublist, "Recent Workspaces")
    gesture.reach(set_workspace, recent, seconds=0.4, settle=0.3)
    row = next(row for row in recent.sublist.get_items() if _same(str((row.item_data() or ("", ""))[1]), project["root"]))
    gesture.reach(recent, row, seconds=0.4, settle=0.2)
    stage.wait(0.3)
    run.hold_dialog("OK", 1.0)  # its report: the workspace it set
    gesture.let_go(on=row)
    stage.settle(0.4)
    run.log("workspace", root=cmds.workspace(query=True, rootDirectory=True))
    if not _same(cmds.workspace(query=True, rootDirectory=True), project["root"]):
        raise RuntimeError("the workspace was not set from the menu")


def s_textures(run):
    """The Texture Path Editor from the Materials page: every path pointed at the project's folder at once."""
    stage, view = run.stage, run.state["view"]
    _ready(run, workspace=True)
    stage.say("The model is black: its textures are missing")
    stage.glide(view, (440, 470), 0.4)
    stage.wait(0.7)
    _repath(run, "Texture Path Editor: fix every path at once")


def _repath(run, caption, drag_to=(125, 24)):
    """The Texture Path Editor from the Materials page, captioned *caption* once it opens (dragged to *drag_to*):
    every row marked, every path pointed at the project's folder at once (:attr:`Project.FOLDER`); closed."""
    import maya.cmds as cmds

    stage, gesture = run.stage, run.state["gesture"]
    gesture.open()
    gesture.glide(gesture.page.i012, seconds=0.4)  # Materials
    tools = gesture.item(gesture.page.list001, "Tools")
    gesture.glide(tools, seconds=0.3, settle=0.3)
    setup = gesture.item(tools.sublist, "Setup")
    gesture.glide(setup, seconds=0.3, settle=0.3)
    row = gesture.item(setup.sublist, "Texture Path Editor")
    gesture.reach(setup, row, seconds=0.4, settle=0.2)
    stage.wait(0.3)
    gesture.let_go(on=row)
    stage.say(caption)
    ui = _panel(run, "texture_path_editor", drag_to=drag_to)
    table = ui.tbl000
    run.log("paths", rows=table.rowCount(), selected=sorted({index.row() for index in table.selectedIndexes()}),
            first=[table.item(0, column).text() for column in range(table.columnCount()) if table.item(0, column)])
    stage.wait(0.3)
    # Every row marked, as a person marks them: the first clicked, the last with Shift held (a long list wheeled down
    # to it first).
    port = table.viewport()
    first = table.visualItemRect(table.item(0, 1))
    stage.click(port, (first.left() + 80, first.center().y()), seconds=0.4, hold=0.1)
    for _ in range(40):
        last = table.visualItemRect(table.item(table.rowCount() - 1, 1))
        if port.rect().contains(last.center()):
            break
        stage.wheel(port, (port.width() // 2, port.height() // 2), -1)
    stage.hold_mods(Qt.ShiftModifier)
    stage.click(port, (last.left() + 80, last.center().y()), seconds=0.3, hold=0.1)
    stage.hold_mods(Qt.NoModifier)
    stage.wait(0.3)
    header = ui.header
    stage.click(header.buttons["menu"], seconds=0.4, hold=0)
    menu = header.menu
    menu.hide_on_leave = False  # it follows the desktop's pointer, which the recording never moves
    stage.settle(0.3)
    stage.keep_inside(menu)
    stage.wait(0.4)
    button = menu.tb_set_texture_directory
    stage.glide(button, (60, button.height() // 2), 0.4)
    stage.wait(0.2)
    run.state["folders"].pick(Project.FOLDER, (ORIGIN[0] + 330, ORIGIN[1] + 290))
    run.hold_dialog("OK", 0.9)  # its report: how many paths it set
    stage.click(button, (60, button.height() // 2), seconds=0.1, hold=0)
    menu.hide()  # the pick made, the pointer leaves the menu and it closes
    MayaHost.idle(2.5, redraw=True)  # the maps load into the viewport
    stage.settle(0.3)
    stage.wait(0.8)
    paths = sorted(cmds.getAttr(node + ".fileTextureName") for node in cmds.ls(type="file"))
    run.log("repathed", paths=paths)
    if not all(path.startswith("sourceimages/" + Project.FOLDER) for path in paths):
        raise RuntimeError("the editor left a path outside the project's folder: %s" % paths)
    _close(run, ui)
    stage.wait(0.5)


def s_combined(run):
    """The whole model is one mesh: picked in the view, one row in the Outliner."""
    import maya.cmds as cmds

    stage, view = run.stage, run.state["view"]
    _ready(run, workspace=True, textures=True)
    mesh = cmds.ls(assemblies=True)[-1]
    stage.say("All of this is one combined mesh")
    stage.wait(0.5)
    stage.click(view, (VIEW[2] // 2, VIEW[3] // 2 + 40), seconds=0.5, hold=0)
    cmds.select(mesh)  # what that click picks: the viewport's own pick reads the desktop's pointer
    MayaHost.idle(0.2)
    stage.settle(0.3)
    outliner, spot = _outliner_row(run, mesh)
    stage.glide(outliner, spot, 0.5)
    stage.wait(0.8)


def s_instance(run):
    """Auto Instance, from the Duplicate panel's option box: the mesh's repeated parts found and instanced."""
    import maya.cmds as cmds

    stage, view = run.stage, run.state["view"]
    _ready(run, workspace=True, textures=True)
    if not cmds.ls(selection=True):  # recorded alone: the mesh picked, as the beat before leaves it
        cmds.select(cmds.ls(assemblies=True)[-1])
    stage.say("Auto Instance: find its repeated parts and instance them")
    stage.glide(view, (200, 330), 0.4)
    made = _auto_instance(run)
    # Its parts, one at a time from the Outliner: each an instance of a shared part.
    for node in made[:3]:
        outliner, spot = _outliner_row(run, node)
        stage.click(outliner, spot, seconds=0.3, hold=0)
        cmds.select(node)  # what that click picks
        MayaHost.idle(0.2)
        stage.settle(0.2)
        stage.wait(0.4)
    cmds.select(clear=True)
    MayaHost.idle(0.2)


def _auto_instance(run):
    """Auto Instance from the Duplicate panel's option box, Separate Combined Meshes on: the selection's repeated
    parts found and instanced, its report read, the panel closed. Returns the groups it made, in scene order."""
    import maya.cmds as cmds

    stage, gesture = run.stage, run.state["gesture"]
    gesture.open()
    gesture.glide(gesture.page.i007, seconds=0.4)  # Edit
    gesture.glide(gesture.page.i025, seconds=0.4)  # Duplicate
    stage.wait(0.3)
    gesture.let_go(on=gesture.page.i025)  # on Duplicate itself: its panel
    ui = _panel(run, "duplicate")
    button = ui.tb002  # Auto Instance
    options = button.option_box.menu
    options.hide_on_leave = False  # it follows the desktop's pointer, which the recording never moves
    opener = next(child for child in button.parent().findChildren(QtWidgets.QAbstractButton)
                  if child is not button and child.isVisible() and child.objectName().startswith(button.objectName()))
    stage.click(opener, seconds=0.4, hold=0)
    stage.settle(0.3)
    stage.keep_inside(options)
    stage.wait(0.6)
    separate = options.chk007  # Separate Combined Meshes: this model is one mesh
    if not separate.isChecked():
        stage.click(separate, (14, separate.height() // 2), seconds=0.4, hold=0.4)
    apply = next(child for child in options.findChildren(QtWidgets.QAbstractButton)
                 if child.isVisible() and (child.text() or "").strip() == "Apply")
    run.hold_dialog("OK", 1.4)  # its report: what it instanced
    stage.click(apply, seconds=0.4, hold=0)
    options.hide()
    MayaHost.idle(1.5, redraw=True)
    stage.settle(0.3)
    made = [name for name in cmds.ls(assemblies=True) if name.startswith("Assembly_")]
    run.log("instanced", top=made, shapes=len(cmds.ls(type="mesh")))
    if len(made) < 2:
        raise RuntimeError("Auto Instance made no instances: %s" % cmds.ls(assemblies=True))
    _close(run, ui)
    return made


def s_export(run):
    """The Scene Exporter from the same menu: its tasks, its checks, and the check that stops the export."""
    import maya.cmds as cmds

    from demos.scene_exporter import CheckDialog, ExportBeats, Panel, _point_at, _popup_close

    stage, gesture, project, view = run.stage, run.state["gesture"], run.state["project"], run.state["view"]
    _ready(run, workspace=True, textures=True, instanced=True)
    cmds.file(save=True, force=True)  # a saved scene: the export names its file after it
    stage.say("Scene Exporter, from the same menu")
    stage.glide(view, (600, 470), 0.4)
    gesture.open()
    gesture.glide(gesture.page.i003, seconds=0.4)  # Scene
    export = gesture.item(gesture.page.list002, "Export")
    gesture.glide(export, seconds=0.3, settle=0.4)
    row = gesture.item(export.sublist, "Scene Exporter")
    gesture.glide(row, seconds=0.4, settle=0.2)
    stage.wait(0.3)
    gesture.let_go(on=row)
    ui = run.state["menu"].sb.loaded_ui.scene_exporter
    if not ui.output_grp.isChecked():
        ui.output_grp.setChecked(True)
    ui.txt000.setText(os.path.join(project["root"], "export"))
    ui.txt003.clear()  # its first run on a machine notes the preset it wrote
    _panel(run, "scene_exporter", drag_to=(225, 24), size=(600, 440))
    panel = Panel(ui)
    run.log("exporter", geometry=[ui.x(), ui.y(), ui.width(), ui.height()], rows=len(panel.rows()))
    stage.wait(0.5)
    stage.say("Choose what it fixes and what it checks")
    stage.click(ui.cmb001, seconds=0.4, hold=1.1)
    _popup_close(ui.cmb001)
    stage.click(ui.cmb002, seconds=0.4, hold=1.2)
    _popup_close(ui.cmb002)
    stopped = "Four textures are over the size limit, so the export stops"
    beats, dialog = ExportBeats(run, panel.exporter), CheckDialog(run)
    dialog.arm("Cancel", stopped, stopped, read=2.0)
    beats.arm(hold=1)
    try:
        stage.click(ui.b000, seconds=0.5, hold=0)
    finally:
        beats.disarm()
        dialog.disarm()
    written = sorted(os.listdir(os.path.join(project["root"], "export")))
    run.log("exported", answered=dialog.answered, written=written, log=panel.log()[-1500:])
    stage.say(stopped)
    if not _point_at(stage, ui.txt003, "MB limit", seconds=0.4, select=True):
        raise RuntimeError("the export's log names no texture over the size limit")
    stage.wait(2.0)
    if dialog.answered != "Cancel" or written:
        raise RuntimeError("the size check did not stop the export: answered %r, wrote %r" % (dialog.answered, written))


def s_close(run):
    """Maya's lists put back as the run found them."""
    run.state["recents"].restore()


def start(work):
    run = Scenario(work, [s_setup, s_open, s_workspace, s_textures, s_combined, s_instance, s_export, s_close])
    start.keep = run
    run.start()

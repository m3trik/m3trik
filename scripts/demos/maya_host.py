# coding=utf-8
"""What a recorded demo asks of Maya: a viewport window of its own, tentacle's panels, a clean look.

Runs inside a Maya this tooling launched. Nothing here touches Maya's main window or its workspace
layout: the viewport a demo shows is a window made for it, so the recording frames the scene and the
tool alone, and nothing a person's next Maya reads is changed.
"""
import maya.cmds as cmds
import maya.OpenMayaUI as omui
from qtpy import QtWidgets

try:
    from shiboken6 import wrapInstance
except ImportError:  # pragma: no cover - older hosts
    from shiboken2 import wrapInstance


class MayaHost:
    """Maya's side of a demo's stage."""

    #: Seconds the first redraw of a recording waits for the scene's images.
    STREAMING = 1.0
    _streamed = False
    _mm = None

    @staticmethod
    def viewport(rect, camera="persp", name="demoViewport"):
        """A frameless window holding one shaded viewport at *rect* ``(x, y, w, h)``; returns its widget."""
        x, y, width, height = rect
        if cmds.window(name, exists=True):
            cmds.deleteUI(name)
        window = cmds.window(name, titleBar=False, sizeable=False, widthHeight=(width, height))
        cmds.paneLayout(configuration="single")
        panel = cmds.modelPanel(camera=camera)
        cmds.modelPanel(panel, edit=True, menuBarVisible=False)  # at creation the flag is not taken
        bar = cmds.modelPanel(panel, query=True, barLayout=True)
        if bar:
            cmds.frameLayout(bar, edit=True, collapse=True)
        cmds.modelEditor(panel, edit=True, displayAppearance="smoothShaded", displayTextures=True, grid=False,
                         headsUpDisplay=False, manipulators=False, selectionHiliteDisplay=False, cameras=False,
                         locators=False, handles=False, nurbsCurves=False, joints=False, lights=False,
                         displayLights="all", shadows=False, rendererName="vp2Renderer")
        # The scene's own lights, no shadow maps: a lens spot's is as wide as its cone, and VP2 drew it as blocky
        # steps (the cart on the wall, the filter on the tray; USER 11-29: "make sure all shadow artifacts are
        # resolved"), and no ambient occlusion, which drew black specks along thin edges: the room's baked light
        # (``example.show_baked``) holds the contact; a shadow a tool makes (Shadow Rig's) is a mesh.
        cmds.showWindow(window)
        cmds.window(window, edit=True, topLeftCorner=(y, x), widthHeight=(width, height))
        # The light limit: the room's lights and a demo's own can pass the default eight.
        for attribute, value in (("multiSampleEnable", 1), ("multiSampleCount", 8), ("lineAAEnable", 1),
                                 ("maxHardwareLights", 16)):
            cmds.setAttr("hardwareRenderingGlobals." + attribute, value)
        widget = wrapInstance(int(omui.MQtUtil.findWindow(window)), QtWidgets.QWidget)
        widget.setProperty("demo_panel", panel)
        return widget

    @classmethod
    def menu(cls):
        """Tentacle's marking menu in this Maya, built on the first call: what opens every panel and app."""
        if cls._mm is None:
            from tentacle.tcl import Tcl

            cls._mm = Tcl.build(key_show="Z")
        return cls._mm

    @classmethod
    def panel(cls, name, rect=None):
        """Open tentacle's *name* panel (its menu built first); placed at *rect* when given."""
        menu = cls.menu()
        ui = menu.sb.handlers.marking_menu.show(name) or getattr(menu.sb.loaded_ui, name)
        if rect:
            ui.setGeometry(*rect)
        return ui

    @classmethod
    def app(cls, name, engine=None, rect=None):
        """Open the extapps app *name* as tentacle opens it from a host's menu: through the external-app handler,
        handed the host's bridge class *engine* (``mtk.WebXrPreview``) before it shows; placed at *rect* when given."""
        ui = cls.menu().sb.handlers.external_app.launch(name, show=False)
        if engine is not None:
            ui.slots.engine = engine
        ui.show()
        if rect:
            ui.setGeometry(*rect)
        return ui

    @classmethod
    def refresh(cls):
        """Redraw the viewport; the first redraw waits out the images Maya streams in (the floor stood bare in a
        clip's first frames), then has it draw them anew: a surface first drawn without its images stays flat."""
        if not cls._streamed:
            cls._streamed = True
            cls.idle(cls.STREAMING, redraw=True)
            for on in (False, True):
                for panel in cmds.getPanel(type="modelPanel"):
                    cmds.modelEditor(panel, edit=True, displayTextures=on)
                cmds.refresh(force=True)
        cmds.refresh(force=True)

    @classmethod
    def idle(cls, seconds, redraw=False):
        """Let Maya's idle queue run for *seconds* (its scene events, SelectionChanged, a debounced redraw, the
        textures it streams), no frame taken: a scenario's step holds Maya's own loop. *redraw* refreshes the
        viewport between."""
        import maya.utils
        from qtpy import QtTest

        for _ in range(max(1, round(seconds / 0.1))):
            maya.utils.processIdleEvents()
            if redraw:
                cls.refresh()
            QtTest.QTest.qWait(100)

    @staticmethod
    def workspace(work):
        """Open the run's folder *work* as the workspace, its ``workspace.mel`` written there: a scene saved under it
        finds its project, as one a person keeps does (with none, the exporter warned it used the current workspace)."""
        import os

        cmds.workspace(work.replace(os.sep, "/"), openWorkspace=True)
        cmds.workspace(saveWorkspace=True)

    @classmethod
    def build_example(cls, work, gasket=True, animate=True, look="photo"):
        """The example as a person would make it: the scene, its shots built from the sheet by the
        Shot Manifest panel (narration keyed), then each take animated and the scene built again.

        The sheet and its narration are the launcher's (``<work>/sheets``); *look* is the scene's
        (``example.LOOKS``). Returns what was made: the panel, its controller, the takes' spans and
        the shots.
        """
        import os

        import mayatk as mtk

        from demos import example

        # The run's folder the workspace first: the scene's images are copied into its sourceimages as it is built.
        cls.workspace(work)
        example.build_scene(gasket=gasket, look=look)
        scene = os.path.join(work, "scene", example.NAME + ".ma")
        os.makedirs(os.path.dirname(scene), exist_ok=True)
        cmds.file(rename=scene)
        cmds.file(type="mayaAscii")
        ui = cls.panel("shot_manifest")
        controller = ui.slots.controller
        sheet = os.path.join(work, "sheets", example.NAME + ".csv")
        ui.txt_csv_path.setText(sheet)
        controller._load_csv(sheet)
        controller._on_option_changed("audio", "narrate")
        controller._set_behavior_mode("set_clip", "key")
        made = {"ui": ui, "controller": controller, "sheet": sheet, "scene": scene}
        if not animate:
            return made
        cls.build(ui)
        made["takes"] = cls.takes()
        made["keyed"] = example.animate(made["takes"])
        cls.build(ui)
        made["shots"] = [(shot.name, shot.start, shot.end) for shot in mtk.ShotStore.active().sorted_shots()]
        cmds.currentTime(made["shots"][0][1] if made["shots"] else 1)
        return made

    @staticmethod
    def build(ui):
        """Assess, then Build where it has work: the panel's own two buttons."""
        ui.b002.click()
        QtWidgets.QApplication.processEvents()
        if ui.b003.isEnabled():
            ui.b003.click()
        QtWidgets.QApplication.processEvents()

    @staticmethod
    def takes():
        """Each take's span in the built scene: ``{take name: (start, end)}``."""
        import mayatk as mtk

        found = {}
        for shot in mtk.ShotStore.active().sorted_shots():
            for name, start, end in mtk.ShotStore.takes_of(shot) or []:
                found[name] = (start, end)
        return found

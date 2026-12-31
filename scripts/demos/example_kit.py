# coding=utf-8
"""The example's finished set: the ``real`` look's meshes and images, put on the parts the scene is built of.

The scene is built by ``example.build_scene`` as in any look: its parts, their names, their places in the hierarchy and
what the sheet animates are the build's own. The kit then dresses it: each part it holds a mesh for wears that mesh and
its materials, and stands where the kit stands it (a door on its hinges' pins, a status light in its bezel).

The kit is private and kept outside every repo (:data:`ExampleKit.FOLDER`), as the demo's tools are
(``example._Tools``): one Maya scene of named parts, each its own transform, and the images they wear beside it.
"""
import math
import os


class _ExampleKitInternal:
    """How a part takes the kit's mesh: its shape, its shading, its place."""

    @staticmethod
    def _shape(node):
        import maya.cmds as cmds

        return (cmds.listRelatives(node, shapes=True, fullPath=True, noIntermediate=True, type="mesh") or [None])[0]

    @staticmethod
    def _shading(shape):
        """``[(shading group, [face ids] or None for the whole)]`` *shape* wears."""
        import maya.api.OpenMaya as om

        found = om.MSelectionList()
        found.add(shape)
        groups, ids = om.MFnMesh(found.getDagPath(0)).getConnectedShaders(0)
        names = [om.MFnDependencyNode(group).name() for group in groups]
        faces = {name: [] for name in names}
        for face, index in enumerate(ids):
            if index < 0:
                raise RuntimeError("face %d of %s wears no material" % (face, shape))
            faces[names[index]].append(face)
        return [(name, None if len(names) == 1 else worn) for name, worn in faces.items() if worn]

    @staticmethod
    def _runs(name, ids):
        """*ids* as Maya's face ranges on *name*."""
        runs, first = [], None
        for index, face in enumerate(ids):
            first = face if first is None else first
            if index + 1 == len(ids) or ids[index + 1] != face + 1:
                runs.append("%s.f[%d:%d]" % (name, first, face))
                first = None
        return runs

    @classmethod
    def _wear(cls, part, kept):
        """*part*'s mesh replaced by *kept*'s, in place: the shape is new, its transform and what is under it are not."""
        import maya.cmds as cmds

        old = cmds.listRelatives(part, shapes=True, fullPath=True) or []
        source, shading = cls._shape(kept), cls._shading(cls._shape(kept))
        import maya.api.OpenMaya as om

        new = cmds.createNode("mesh", parent=part, name="kit_shape")
        move = cmds.createNode("transformGeometry")
        cmds.connectAttr(source + ".outMesh", move + ".inputGeometry")
        there = cmds.xform(kept, query=True, worldSpace=True, matrix=True)
        here = cmds.xform(part, query=True, worldSpace=True, matrix=True)
        cmds.setAttr(move + ".transform", *(om.MMatrix(there) * om.MMatrix(here).inverse()), type="matrix")
        cmds.connectAttr(move + ".outputGeometry", new + ".inMesh")
        cmds.polyEvaluate(new, face=True)  # evaluated before its history goes
        cmds.delete(new, constructionHistory=True)
        if old:
            cmds.delete(old)
        new = cmds.rename(new, part.rsplit("|", 1)[-1] + "Shape")
        new = cls._shape(part)
        for group, faces in shading:
            cmds.sets(cls._runs(new, faces) if faces else new, edit=True, forceElement=group)
        return new


class ExampleKit(_ExampleKitInternal):
    """The finished set, read from where it is kept."""

    FOLDER = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "unitytk", "test_assets", "demo_set")
    FILE = "demo_set.ma"
    #: The images beside it, copied into each run's ``sourceimages`` (:meth:`prepare`).
    IMAGES = "textures"
    #: What the kit adds that no other look has: the unit's control assembly, and the air pipe behind the filter's slot,
    #: in the wall.
    ADDED = ("CONTROLS", "DUCT")
    #: What its printed labels' names start with: each a child of the part it is printed on, as the demo's own are.
    LABEL = "DECAL_"

    @classmethod
    def available(cls):
        return os.path.isfile(os.path.join(cls.FOLDER, cls.FILE))

    @classmethod
    def prepare(cls, folder):
        """The kit's images in *folder* (a run's ``sourceimages``), copied by the launcher before the host starts: a path
        under the kept copies would name the person in a frame. Nothing where no kit is kept. Returns *folder*."""
        import shutil

        kept = os.path.join(cls.FOLDER, cls.IMAGES)
        if cls.available():
            os.makedirs(folder, exist_ok=True)
            for name in os.listdir(kept):
                shutil.copy2(os.path.join(kept, name), os.path.join(folder, name))
        return folder

    @classmethod
    def dress(cls, root):
        """The parts under *root* in the kit's meshes and materials, at the kit's places; what only the kit has, added
        under *root*. Returns the names dressed."""
        import maya.cmds as cmds

        path = os.path.join(cls.FOLDER, cls.FILE)
        if not os.path.isfile(path):
            raise FileNotFoundError("the example's finished set is not kept here (%s): build the scene in another look" % path)
        made = cmds.file(path, i=True, namespace="kit", returnNewNodes=True, preserveReferences=False)
        kept = {}
        for node in cmds.ls(made, type="transform", long=True):
            if cls._shape(node):
                kept[node.rsplit("|", 1)[-1].split(":")[-1]] = node
        cls._images(made)
        uuids = {name: cmds.ls(node, uuid=True)[0] for name, node in kept.items()}
        labels = [name for name in kept if name.startswith(cls.LABEL)]
        holders = {name: cmds.listRelatives(kept[name], parent=True, fullPath=True)[0].rsplit("|", 1)[-1].split(":")[-1]
                   for name in labels}
        dressed = []
        for name in sorted(set(kept) - set(labels)):
            node = cmds.ls(uuids[name], long=True)[0]
            if name in cls.ADDED:
                cmds.group(empty=True, name=name, parent=root)
            elif not cmds.objExists(name):
                continue  # a part this build leaves out (the gasket an artist adds)
            # A detail the build models as a piece of its own (a screw's cross) is in the kit's mesh already.
            pieces = [child for child in cmds.listRelatives(name, children=True, type="transform", fullPath=True) or []
                      if cls._shape(child) and child.rsplit("|", 1)[-1] not in kept]
            if pieces:
                cmds.delete(pieces)
            cls._stand(name, node)
            cls._wear(name, node)
            dressed.append(name)
        for name in labels:
            if holders[name] not in dressed:
                continue
            node = cmds.ls(uuids[name], long=True)[0]
            plane = cmds.group(empty=True, name=name, parent=holders[name])
            cmds.xform(plane, worldSpace=True, translation=cmds.xform(node, query=True, worldSpace=True, translation=True))
            cls._wear(name, node)
            dressed.append(name)
        cls._adopt(made)
        return dressed

    @classmethod
    def _stand(cls, part, node):
        """*part* standing where the kit's *node* does, what hangs on it left where it is. A turn the two share stays
        the part's own to the digit: an axis the sheet animates starts where it was built."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        under = cmds.listRelatives(part, children=True, type="transform", fullPath=True) or []
        rested = {child: cmds.xform(child, query=True, worldSpace=True, matrix=True) for child in under}
        for plug in ("rotatePivot", "scalePivot", "rotatePivotTranslate", "scalePivotTranslate"):
            cmds.setAttr("%s.%s" % (part, plug), 0.0, 0.0, 0.0)  # the kit's meshes are made about their pivots
        # The kit was converted from an application whose up is Z: its nodes carry that as a rotate axis, its meshes' own.
        axis = om.MEulerRotation(*(math.radians(v) for v in cmds.getAttr(node + ".rotateAxis")[0])).asMatrix()
        there = axis.inverse() * om.MMatrix(cmds.xform(node, query=True, worldSpace=True, matrix=True))
        here = om.MMatrix(cmds.xform(part, query=True, worldSpace=True, matrix=True))
        if max(abs(there.getElement(r, c) - here.getElement(r, c)) for r in range(3) for c in range(3)) > 1e-3:
            cmds.xform(part, worldSpace=True, matrix=list(there))
        cmds.xform(part, worldSpace=True, translation=[round(there.getElement(3, c), 4) for c in range(3)])
        for child, matrix in rested.items():
            cmds.xform(child, worldSpace=True, matrix=matrix)

    @classmethod
    def _images(cls, made):
        """The kit's image nodes on the run's own copies."""
        import maya.cmds as cmds

        folder = os.path.join(cmds.workspace(query=True, rootDirectory=True), "sourceimages")
        for node in cmds.ls(made, type="file"):
            name = os.path.basename(cmds.getAttr(node + ".fileTextureName"))
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                raise FileNotFoundError("the kit's image %s is not in %s: record_demos.prepare_example copies it" % (name, folder))
            space = cmds.getAttr(node + ".colorSpace")
            cmds.setAttr(node + ".fileTextureName", path.replace(os.sep, "/"), type="string")
            cmds.setAttr(node + ".colorSpace", space, type="string")

    @classmethod
    def _adopt(cls, made):
        """The kit's emptied nodes gone, its materials in the scene under their own names, in place of the ones no part
        wears any longer."""
        import maya.cmds as cmds

        left = [node for node in cmds.ls(made, type="transform", long=True) if cmds.objExists(node)]
        if left:
            cmds.delete(left)
        for shader in cmds.ls("kit:*_MAT"):
            name = shader.split(":")[-1]
            group = cmds.listConnections(shader + ".outColor", type="shadingEngine")[0]
            for stale in (name, name[: -len("_MAT")] + "_SG"):
                if cmds.objExists(stale):
                    cmds.delete(stale)
            cmds.rename(shader, name)
            cmds.rename(group, name[: -len("_MAT")] + "_SG")
        for group in cmds.ls("*_SG", type="shadingEngine"):  # what the build shaded its own meshes with
            if not cmds.sets(group, query=True):
                cmds.delete([group] + (cmds.listConnections(group + ".surfaceShader") or []))
        cmds.namespace(removeNamespace="kit", mergeNamespaceWithRoot=True)

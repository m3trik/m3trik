# coding=utf-8
"""The example's own parts, modeled: the unit, its door and latch, the filters and their seat, the status LEDs, the room.

Each part is built from code, so the recorder rebuilds it from the public repo with nothing to fetch, and
:mod:`example` places it. A part function takes its place from its caller, and the caller's material getter
(``material(name)`` -> a shading group, by the names in ``example.MATERIALS``); it returns its one mesh, named as
the sheet names it, its transform standing at its pivot with no pivot offset left on it (an engine reads a part's
place from its transform). Nothing reaches below the ground plane. This module imports nothing of ``example``.

The parts keep the example's measurements: the unit is 70 x 90 x 34 with 3-thick walls and an open front; the
door 70 x 90 x 2.5, hinged on its left edge; a filter's body is 9 in radius and 14 long about its centre, its
flange 13.5 in radius with its front face :data:`FLANGE_FRONT` ahead of the centre, where the four screws stand
on a circle of radius 11.4 (kept clear, but for the holes they come out of).
"""
import math
from typing import List, NamedTuple, Tuple

#: How far a filter's flange face stands ahead of the filter's centre: ``example.FLANGE`` is its seat plus this.
FLANGE_FRONT = 8.6

UNIT_SIZE = (70.0, 90.0, 34.0)
UNIT_WALL = 3.0
DOOR_SIZE = (70.0, 90.0, 2.5)
HINGE_YS = (-30.0, 30.0)  # the door's two hinges, from its middle
#: The controller inside the unit, its centre from the unit's centre (its size is 11 x 12 x 8, its lid's face
#: 4.4 ahead of its centre).
CONTROLLER = (-UNIT_SIZE[0] / 2 + UNIT_WALL + 6.5, UNIT_SIZE[1] / 2 - UNIT_WALL - 8.0, -UNIT_SIZE[2] / 2 + UNIT_WALL + 4.0)
#: A status light's lens radius: a 30 mm pilot light, the larger of a control panel's two standard sizes (USER 11-28:
#: "enlarge both LEDs a bit rather than zoom in at the end"; an 8 mm LED was a few pixels of the play clip from the
#: user's viewpoint, a 13 mm one still a dot at the step that turns on it, a 22 mm one six pixels of the docs' clip:
#: scripts-6a's review), in a bezel 0.3 wider. The two fill the lid under its label, between its corner screws.
LED_RADIUS = 1.5
#: How far under its light each legend's middle is printed: clear of its bezel.
LEGEND_DROP = 2.35
#: Where each status light stands on the controller's lid, from the unit's centre: :func:`status_led` there.
LED_SPOTS = {"FAULT_LED": (CONTROLLER[0] - 2.6, CONTROLLER[1] - 1.9, CONTROLLER[2] + 4.4),
             "OK_LED": (CONTROLLER[0] + 2.6, CONTROLLER[1] - 1.9, CONTROLLER[2] + 4.4)}
ROOM_WALL = 4.0  # a room wall's thickness
#: The room's one atlas (``example._Tools.SURFACES["ROOM"]``): each surface's region, in texels from the atlas's top left
#: corner, and the centimeters it holds across and down. Every surface is cut into pieces of its region laid over one
#: another, so all of it wears the region's full resolution however far it runs (the office's modules did the same). A
#: region's outer :data:`ATLAS_GUTTER` texels repeat its edge, for the mips.
ATLAS_SIZE, ATLAS_GUTTER = 4096, 8
MODULE = 196.15  # the square a floor, a wall or a ceiling repeats: a quarter of the room's side, three tiles
ATLAS = {
    "FLOOR": ((0, 0, 2048, 2048), (MODULE, MODULE)),
    "CEILING": ((0, 2048, 2048, 4096), (MODULE, MODULE)),
    "WALL": ((2048, 0, 4096, 2048), (MODULE, MODULE)),
    "DOOR": ((2048, 2048, 3072, 4096), (104.0, 200.0)),
    "BASEBOARD": ((3072, 2048, 3232, 4096), (14.2, MODULE)),  # its face from the floor up, then its top
    "FRAME": ((3232, 2048, 3392, 4096), (14.8, 210.0)),  # one side, its face, its other side
    "STEEL": ((3392, 2048, 3552, 4096), (13.9, MODULE)),
}
BASEBOARD = (13.0, 1.2)  # a baseboard's height and thickness
#: The room's door: its leaf's width and height (its map's extent), and its frame's width and how far it stands off
#: the wall, the leaf half as far.
ENTRY, ENTRY_FRAME = (104.0, 200.0), (10.0, 2.4)
ENTRY_LEAF = 1.6  # how far the door's leaf stands off the wall: before the baseboard behind it, behind its frame
WALL_ANGLE = (2.0, 0.4)  # the ceiling's edge trim: its width along the walls, and how far it hangs under the panels
#: The air pipe's way through the wall behind the unit (the finished set's ``DUCT``): its height and its radius.
WALL_HOLE = (141.0, 10.4)
#: How often each tile of the room stands in it (:func:`room_tiles`): one mesh each, instanced, as the office it is laid out
#: like was built. The wall behind the unit has the air pipe's way through it: its lower half is a piece of its own.
TILES = {"FLOOR": 4, "WALL": 14, "BASEBOARD": 4, "CEILING": 4, "TRIM": 4}
#: Every part of the room, all under the one group ``ROOM``.
ROOM_PARTS = tuple("%s_%d" % (name, index + 1) for name, count in TILES.items() for index in range(count)) + ("WALL_DUCT", "ENTRY")
#: The latch's handle, by a locking T-handle as an enclosure wears one (chromed die-cast zinc: 7 to 10 cm across its
#: grip, its lock's barrel under 3, standing 3 to 4 off its door): the radius of its rosette on the door, of its neck,
#: of the barrel its lock sits in and of the lock's plug, and its grip's ``(length, width, depth)``.
ROSETTE, NECK, BARREL, PLUG = 2.45, 1.2, 1.45, 0.72
GRIP = (9.0, 2.0, 1.25)


class _Mesh:
    """Primitives, each beveled and shaded, joined into one mesh per part."""

    @classmethod
    def finish(cls, node, shade, bevel=0.0, soft=45.0, segments=2):
        import maya.cmds as cmds

        sharp = cls.sharp_edges(node) if bevel else []
        if sharp:
            cmds.polyBevel3(sharp, offsetAsFraction=False, offset=bevel, segments=segments, chamfer=True)
        cmds.polySoftEdge(node, angle=soft)
        cmds.delete(node, constructionHistory=True)
        cmds.sets(node, edit=True, forceElement=shade)
        return node

    @classmethod
    def box(cls, size, at, shade, bevel=0.5, rotate=(0.0, 0.0, 0.0), segments=2):
        import maya.cmds as cmds

        node = cmds.polyCube(width=size[0], height=size[1], depth=size[2])[0]
        cmds.xform(node, translation=at, rotation=rotate, worldSpace=True)
        return cls.finish(node, shade, min(bevel, 0.3 * min(size)), segments=segments)

    @classmethod
    def cylinder(cls, radius, length, at, shade, axis=(0, 0, 1), sides=32, bevel=0.2):
        import maya.cmds as cmds

        node = cmds.polyCylinder(radius=radius, height=length, axis=axis, subdivisionsAxis=sides)[0]
        cmds.xform(node, translation=at, worldSpace=True)
        return cls.finish(node, shade, min(bevel, 0.3 * length))

    @classmethod
    def tube(cls, outer, inner, length, at, shade, axis=(0, 0, 1), sides=48, bevel=0.15):
        """A hollow cylinder, *length* long about *at*. (``polyPipe`` makes half the height it is given.)"""
        import maya.cmds as cmds

        node = cmds.polyPipe(radius=outer, thickness=outer - inner, height=length * 2.0, axis=axis,
                             subdivisionsAxis=sides)[0]
        cmds.xform(node, translation=at, worldSpace=True)
        return cls.finish(node, shade, min(bevel, 0.3 * length, 0.3 * (outer - inner)))

    @classmethod
    def ring(cls, radius, section, at, shade, axis=(0, 0, 1), flatten=1.0, sides=48, around=12):
        """A torus of *radius* through its tube's centre, the tube *section* in radius, squashed along *axis*."""
        import maya.cmds as cmds

        node = cmds.polyTorus(radius=radius, sectionRadius=section, axis=axis, subdivisionsAxis=sides,
                              subdivisionsHeight=around)[0]
        if flatten != 1.0:
            cmds.scale(*[flatten if a else 1.0 for a in axis], node)
            cmds.makeIdentity(node, apply=True, scale=True)
        cmds.xform(node, translation=at, worldSpace=True)
        return cls.finish(node, shade, 0.0, soft=60.0)

    @classmethod
    def ball(cls, radius, at, shade):
        import maya.cmds as cmds

        node = cmds.polySphere(radius=radius, subdivisionsAxis=24, subdivisionsHeight=12)[0]
        cmds.xform(node, translation=at, worldSpace=True)
        return cls.finish(node, shade, 0.0, soft=60.0)

    @classmethod
    def dome(cls, radius, at, shade, squash=1.0):
        """The upper half of a sphere standing on *at*, *squash* its height over its radius."""
        import maya.cmds as cmds

        node = cmds.polySphere(radius=radius, subdivisionsAxis=32, subdivisionsHeight=16)[0]
        lower = [f for f in cls.faces(node) if f[1] < -1e-4]
        cmds.delete(["%s.f[%d]" % (node, f[0]) for f in lower])
        cmds.scale(1.0, squash, 1.0, node)
        cmds.makeIdentity(node, apply=True, scale=True)
        cmds.xform(node, translation=at, worldSpace=True)
        return cls.finish(node, shade, 0.0, soft=60.0)

    @classmethod
    def turned(cls, profile, at, shade, sides=64):
        """A part turned on a lathe, about the Z axis through *at*: *profile* its outline, ``(radius, z)`` points from
        its back round its outside to its front, an end at radius 0 closing it. A third value rounds that corner by so
        much (:meth:`rounded`): its flats stay flat, where a beveled cylinder's cap shades as a pillow."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        points, rings, counts, connects = [], [], [], []
        for radius, z in cls.rounded(profile):
            if radius < 1e-6:
                rings.append([len(points)])
                points.append(om.MPoint(0.0, 0.0, z))
                continue
            rings.append(list(range(len(points), len(points) + sides)))
            for k in range(sides):
                angle = 2.0 * math.pi * k / sides
                points.append(om.MPoint(radius * math.cos(angle), radius * math.sin(angle), z))
        for low, high in zip(rings, rings[1:]):
            for k in range(sides):
                j = (k + 1) % sides
                face = [low[k % len(low)], low[j % len(low)], high[j % len(high)], high[k % len(high)]]
                face = [v for i, v in enumerate(face) if v not in face[:i]]  # at a closed end, a triangle
                if len(face) > 2:
                    counts.append(len(face))
                    connects += face
        node = om.MFnDagNode(om.MFnMesh().create(points, counts, connects)).fullPathName()
        cmds.xform(node, translation=at, worldSpace=True)
        return cls.finish(node, shade, 0.0, soft=40.0)

    @staticmethod
    def rounded(profile, chords=3):
        """*profile*'s ``(radius, z)`` points, each corner that names a fillet (a third value) cut to an arc of
        *chords*, with a point on each leg beside the arc: the loop that holds the arc's shading off the flat."""
        out = []
        for index, point in enumerate(profile):
            here, fillet = point[:2], point[2] if len(point) > 2 else 0.0
            if not fillet or index in (0, len(profile) - 1):
                out.append(tuple(here))
                continue
            legs = []
            for other in (profile[index - 1], profile[index + 1]):
                run = (other[0] - here[0], other[1] - here[1])
                length = math.hypot(*run)
                legs.append(((run[0] / length, run[1] / length), length))
            (u, before), (v, after) = legs
            inside = math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1])))  # the corner's own angle
            reach = fillet / math.tan(inside / 2.0)  # from the corner to where the arc leaves each leg
            middle = math.hypot(u[0] + v[0], u[1] + v[1])
            centre = [here[i] + (u[i] + v[i]) / middle * fillet / math.sin(inside / 2.0) for i in range(2)]
            ends = [[here[i] + leg[i] * reach for i in range(2)] for leg in (u, v)]
            first, sweep = [math.atan2(end[1] - centre[1], end[0] - centre[0]) for end in ends]
            sweep = (sweep - first + math.pi) % (2.0 * math.pi) - math.pi  # the short way round
            beside = [reach + min(reach, (length - reach) / 4.0) for length in (before, after)]
            out.append(tuple(here[i] + u[i] * beside[0] for i in range(2)))
            for step in range(chords + 1):
                angle = first + sweep * step / chords
                out.append((centre[0] + fillet * math.cos(angle), centre[1] + fillet * math.sin(angle)))
            out.append(tuple(here[i] + v[i] * beside[1] for i in range(2)))
        return out

    @classmethod
    def grip(cls, length, width, depth, at, shade, taper=0.0, square=3.0):
        """A handle's bar along Y about *at*, its ends round: *width* across (X) and *depth* through (Z) at its middle,
        each less by *taper* of itself at its ends; its section a rounded rectangle (*square*: 2 an ellipse, more
        squarer), as a cast handle's is."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        cap = width / 2.0
        node, made = cmds.polyCylinder(radius=cap, height=length - 2.0 * cap, axis=(0, 1, 0), subdivisionsAxis=32,
                                       subdivisionsHeight=8, roundCap=True, subdivisionsCaps=10)
        box = cmds.exactWorldBoundingBox(node)
        cmds.setAttr(made + ".height", cmds.getAttr(made + ".height") + length - (box[4] - box[1]))  # caps and all
        cmds.delete(node, constructionHistory=True)
        found = om.MSelectionList()
        found.add(node)
        fn = om.MFnMesh(found.getDagPath(0))
        points = fn.getPoints(om.MSpace.kObject)
        for point in points:
            out = math.hypot(point.x, point.z)
            if out < 1e-6:
                continue
            thin = (1.0 - taper * min(1.0, abs(point.y) / (length / 2.0)) ** 2) * out / cap
            across, through = point.x / out, point.z / out
            point.x = math.copysign(abs(across) ** (2.0 / square), across) * thin * width / 2.0
            point.z = math.copysign(abs(through) ** (2.0 / square), through) * thin * depth / 2.0
        fn.setPoints(points, om.MSpace.kObject)
        cmds.xform(node, translation=at, worldSpace=True)
        return cls.finish(node, shade, 0.0, soft=60.0)

    @classmethod
    def prism(cls, profile, thick, at, shade, turn=0.0):
        """A slab *thick* through its local Y, outlined by *profile*: ``(x, z)`` points counter-clockwise (x right,
        z up), its local origin at *at*, turned *turn* degrees about Z."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        n = len(profile)
        points = ([om.MPoint(x, -thick / 2.0, z) for x, z in profile]
                  + [om.MPoint(x, thick / 2.0, z) for x, z in profile])
        connects = list(range(n)) + [n + i for i in reversed(range(n))]
        for i in range(n):
            j = (i + 1) % n
            connects += [j, i, n + i, n + j]
        made = om.MFnMesh().create(points, [n, n] + [4] * n, connects)
        node = om.MFnDagNode(made).fullPathName()
        cmds.xform(node, translation=at, rotation=(0.0, 0.0, turn), worldSpace=True)
        return cls.finish(node, shade, 0.0, soft=30.0)

    @staticmethod
    def sharp_edges(node, angle=50.0):
        """The edges of *node* whose two faces meet at more than *angle* degrees: a box's twelve, a cylinder's
        rims. (``polyBevel3``'s own angle tolerance bevels a cylinder's every side.)"""
        import maya.api.OpenMaya as om

        found = om.MSelectionList()
        found.add(node)
        path = found.getDagPath(0)
        edges, polygons = om.MItMeshEdge(path), om.MItMeshPolygon(path)
        limit = math.cos(math.radians(angle))
        out = []
        while not edges.isDone():
            faces = edges.getConnectedFaces()
            if len(faces) == 2:
                polygons.setIndex(faces[0])
                first = polygons.getNormal()
                polygons.setIndex(faces[1])
                if first * polygons.getNormal() < limit:
                    out.append("%s.e[%d]" % (node, edges.index()))
            edges.next()
        return out

    @staticmethod
    def faces(node):
        """``(index, centre y, normal)`` of each face of *node*, in object space."""
        import maya.api.OpenMaya as om

        found = om.MSelectionList()
        found.add(node)
        it = om.MItMeshPolygon(found.getDagPath(0))
        out = []
        while not it.isDone():
            out.append((it.index(), it.center(om.MSpace.kObject).y, it.getNormal(om.MSpace.kObject)))
            it.next()
        return out

    @staticmethod
    def join(name, pieces, pivot):
        """*pieces* as one mesh named *name*, its transform standing at *pivot* with no pivot offset."""
        import maya.cmds as cmds

        node = cmds.polyUnite(pieces, constructionHistory=False)[0] if len(pieces) > 1 else pieces[0]
        node = cmds.rename(node, name)
        cmds.xform(node, pivots=pivot, worldSpace=True)
        cmds.move(-pivot[0], -pivot[1], -pivot[2], node, relative=True, worldSpace=True)
        cmds.makeIdentity(node, apply=True, translate=True, rotate=True, scale=True)
        cmds.xform(node, translation=pivot, worldSpace=True)
        cmds.polyAutoProjection(node)
        cmds.delete(node, constructionHistory=True)
        return node

    @staticmethod
    def world_uvs(node, tile, origin=(0.0, 0.0, 0.0)):
        """*node*'s UVs from where each face stands in the world, *tile* centimeters to a unit (one number, or one for
        each of X, Y and Z): each face projected along its own facing (a floor's top by X and Z, a wall by its run and
        its height), so a tiling map keeps one size and its rows level across every part that wears it. *origin*: where
        the map's corner stands (a map that does not tile is laid so its part sits inside one copy)."""
        import maya.api.OpenMaya as om

        found = om.MSelectionList()
        found.add(node)
        path = found.getDagPath(0).extendToShape()  # an iterator on the transform's path faults reading world normals
        mesh = om.MFnMesh(path)
        points = mesh.getPoints(om.MSpace.kWorld)
        tiles = tile if isinstance(tile, (tuple, list)) else (tile,) * 3
        us, vs, counts, ids = [], [], [], []
        faces = om.MItMeshPolygon(path)
        while not faces.isDone():
            normal = faces.getNormal(om.MSpace.kObject)  # a joined part is never turned: its axes are the world's
            facing = max(range(3), key=lambda i: abs(normal[i]))
            corners = faces.getVertices()
            for vertex in corners:
                p = [(points[vertex][i] - origin[i]) / tiles[i] for i in range(3)]
                u, v = {0: (p[2], p[1]), 1: (p[0], p[2]), 2: (p[0], p[1])}[facing]
                ids.append(len(us))
                us.append(u)
                vs.append(v)
            counts.append(len(corners))
            faces.next()
        mesh.clearUVs()
        mesh.setUVs(us, vs)
        mesh.assignUVs(counts, ids)
        return node


class _Sheet:
    """A flat-sided surface laid over the room's atlas (:data:`ATLAS`): rectangles of its regions, each cut where its
    region repeats, their corners welded into one mesh whose one side faces the room."""

    def __init__(self):
        self.points, self.found, self.counts, self.connects, self.us, self.vs = [], {}, [], [], [], []

    def _face(self, corners):
        """One polygon: its ``(point, (across, down) in texels)`` corners, counter-clockwise as the room sees it."""
        self.counts.append(len(corners))
        for point, (across, down) in corners:
            key = tuple(round(v, 3) for v in point)
            if key not in self.found:
                self.found[key] = len(self.points)
                self.points.append(point)
            self.connects.append(self.found[key])
            self.us.append(across / ATLAS_SIZE)
            self.vs.append(1.0 - down / ATLAS_SIZE)

    def lay(self, origin, right, up, size, region, start=(0.0, 0.0), along=False, hole=None, spans=None, miter=(0.0, 0.0)):
        """The rectangle *size* ``(width, height)`` from its lower left corner *origin* along *right* and *up* (its viewer
        sees ``right x up``), in *region*, whose pattern begins *start* before it. *along*: a strip, whose length (its
        width) runs down the region and whose height runs across it. *hole*: ``(across, up, radius)`` of a round opening.
        *spans*: the centimeters the region holds here, where not its own. *miter*: how far each end is drawn in at its
        foot and at its head."""
        (x0, y0, x1, y1), own = ATLAS[region]
        spans = spans or own
        repeat = spans[::-1] if along else spans
        texels = [(high - low - 2.0 * ATLAS_GUTTER) / span for low, high, span in ((x0, x1, spans[0]), (y0, y1, spans[1]))]

        def face(spots):
            """The polygon through *spots* ``(across, up)``, in the repeat its middle is in."""
            low, high = ([op(spot[i] for spot in spots) for i in (0, 1)] for op in (min, max))
            cell = [math.floor(((low[i] + high[i]) / 2.0 + start[i]) / repeat[i]) for i in (0, 1)]
            corners = []
            for s, t in spots:
                drawn = miter[0] + (miter[1] - miter[0]) * t / size[1]
                s = min(max(s, drawn), size[0] - drawn)
                a, b = s + start[0] - cell[0] * repeat[0], t + start[1] - cell[1] * repeat[1]
                across, down = (b, a) if along else (a, spans[1] - b)
                corners.append(([origin[i] + right[i] * s + up[i] * t for i in range(3)],
                                (x0 + ATLAS_GUTTER + across * texels[0], y0 + ATLAS_GUTTER + down * texels[1])))
            self._face(corners)

        cuts = [_spans(0.0, size[i], repeat[i], -start[i]) for i in (0, 1)]
        ring = []
        if hole:
            ring = self._opening(hole)
            half = hole[2] * self.SQUARE
            cuts = [_cut(cut, (hole[i] - half, hole[i] + half)) for i, cut in enumerate(cuts)]
            for (inner, outer), (after, beyond) in zip(ring, ring[1:] + ring[:1]):
                face([outer, beyond, after, inner])
        for a, b in cuts[0]:
            for c, d in cuts[1]:
                if hole and abs((a + b) / 2.0 - hole[0]) < half and abs((c + d) / 2.0 - hole[1]) < half:
                    continue
                spots = []
                for (s, t), (u, v) in (((a, c), (b, c)), ((b, c), (b, d)), ((b, d), (a, d)), ((a, d), (a, c))):
                    between = [spot for _inner, spot in ring if abs((spot[0] - s) * (v - t) - (spot[1] - t) * (u - s)) < 1e-6
                               and 1e-6 < (spot[0] - s) * (u - s) + (spot[1] - t) * (v - t) < (u - s) ** 2 + (v - t) ** 2 - 1e-6]
                    spots += [(s, t)] + sorted(between, key=lambda spot, s=s, t=t: abs(spot[0] - s) + abs(spot[1] - t))
                face(spots)
        return self

    #: The square of quads about an opening, by the opening's own size.
    SQUARE = 1.5

    @classmethod
    def _opening(cls, hole, sides=8):
        """``[(on the opening, on the square about it)]`` round a *hole*, from its lower left corner, *sides* to a side."""
        s, t, radius = hole
        ring = []
        for k in range(4 * sides):
            angle = math.radians(225.0 + 90.0 * k / sides)
            x, y = math.cos(angle), math.sin(angle)
            out = radius * cls.SQUARE / max(abs(x), abs(y))
            ring.append(((s + radius * x, t + radius * y), (s + out * x, t + out * y)))
        return ring

    def make(self, name, shade, pivot=(0.0, 0.0, 0.0)):
        """The mesh *name*, its points about *pivot*, where its transform stands."""
        import maya.api.OpenMaya as om
        import maya.cmds as cmds

        points = [om.MPoint(*[point[i] - pivot[i] for i in range(3)]) for point in self.points]
        fn = om.MFnMesh()
        node = om.MFnDagNode(fn.create(points, self.counts, self.connects)).fullPathName()
        fn.setUVs(self.us, self.vs)
        fn.assignUVs(self.counts, list(range(len(self.us))))
        node = cmds.rename(node, name)
        cmds.xform(node, translation=pivot, worldSpace=True)
        return _Mesh.finish(node, shade, 0.0, soft=30.0)


#: How much painted steel its photo spans (``example._Tools.PLATE_SHARE``): 1.1 m of a plate, no copy of it tiling.
PLATE_TILE = 110.0


def plate_uvs(node, centre):
    """*node*'s UVs for the painted-steel photo: laid at its real size with *centre* (the unit's) at its middle, so the
    unit and its door, each under a meter, sit inside one copy of a photo that does not tile."""
    return _Mesh.world_uvs(node, PLATE_TILE, origin=[c - PLATE_TILE / 2.0 for c in centre])


def _at(origin, offset):
    return [origin[i] + offset[i] for i in range(3)]


def _spans(lo, hi, step, offset=0.0):
    """``[(a, b), ...]`` covering *lo* to *hi*, cut where ``offset + k * step`` falls between them."""
    cuts = [lo]
    k = math.floor((lo - offset) / step) + 1
    while offset + k * step < hi - 1e-6:
        cuts.append(offset + k * step)
        k += 1
    cuts.append(hi)
    return list(zip(cuts, cuts[1:]))


def _cut(spans, at):
    """*spans* cut at each of *at* too."""
    edges = sorted({spans[0][0]} | {high for _low, high in spans} | {v for v in at if spans[0][0] < v < spans[-1][1]})
    return [(low, high) for low, high in zip(edges, edges[1:]) if high - low > 1e-6]


class _Face:
    """A flat frame on a surface: *u* to the right of a viewer facing it, *v* up, *n* out toward them."""

    AXES = {"z": ((1, 0, 0), (0, 0, 1)), "-z": ((-1, 0, 0), (0, 0, -1)),
            "x": ((0, 0, -1), (1, 0, 0)), "-x": ((0, 0, 1), (-1, 0, 0))}

    def __init__(self, at, facing="z"):
        self.at = at
        self.right, self.normal = self.AXES[facing]

    def point(self, u, v, n):
        return [self.at[i] + self.right[i] * u + (v if i == 1 else 0.0) + self.normal[i] * n for i in range(3)]

    def box(self, u, v, n, size, shade, bevel=0.0, rotate=0.0):
        """A box at (*u*, *v*, *n*) of *size* ``(along u, along v, along n)``, turned *rotate* degrees
        counter-clockwise as its viewer sees it."""
        import maya.cmds as cmds

        su, sv, sn = size
        dims = [abs(self.right[i]) * su + (sv if i == 1 else 0.0) + abs(self.normal[i]) * sn for i in range(3)]
        node = _Mesh.box(dims, self.point(u, v, n), shade, bevel, segments=1)
        if rotate:
            angle = rotate if sum(self.normal) > 0 else -rotate
            cmds.rotate(*[angle * abs(c) for c in self.normal], node, relative=True, objectSpace=True)
        return node

    def disc(self, u, v, n, radius, thick, shade, sides=24):
        return _Mesh.cylinder(radius, thick, self.point(u, v, n), shade, axis=tuple(abs(c) for c in self.normal),
                              sides=sides, bevel=0)

    def label(self, material, u, v, size, lines, n=0.0):
        """A white label *size* ``(width, height)`` centered at (*u*, *v*), *n* off the surface, its lines of print
        left-aligned: ``(height above the label's centre, length, thickness)`` each."""
        pieces = [self.box(u, v, n + 0.15, (size[0], size[1], 0.3), material("FILTER_NEW"), 0.08)]
        for y, length, thick in lines:
            pieces.append(self.box(u - (size[0] - length) / 2.0 + 1.0, v + y, n + 0.33, (length, thick, 0.1),
                                   material("DARK")))
        return pieces


def unit(at, material, latch_at=None, wall_gap=5.0):
    """``UNIT``: the cabinet, standing at its centre *at*, its front open for the door.

    Louvred vents on both sides, a rating plate on the right, the door's hinge leaves on the left, two rails
    holding it *wall_gap* off the wall behind it, a conduit from its top into that wall, a controller over its
    terminal rail and the status LEDs' bezels (:data:`LED_SPOTS`) in its upper corner, and a keeper on the inner
    right wall level with *latch_at*, which the latch's cam turns onto.
    """
    mesh = _Mesh
    w, h, d = UNIT_SIZE
    t = UNIT_WALL
    paint, dark, steel = material("PAINT"), material("DARK"), material("STEEL")
    pieces = [mesh.box((w, h, t), _at(at, (0, 0, -d / 2 + t / 2)), paint),
              mesh.box((t, h, d), _at(at, (-w / 2 + t / 2, 0, 0)), paint),
              mesh.box((t, h, d), _at(at, (w / 2 - t / 2, 0, 0)), paint),
              mesh.box((w, t, d), _at(at, (0, h / 2 - t / 2, 0)), paint),
              mesh.box((w, t, d), _at(at, (0, -h / 2 + t / 2, 0)), paint)]
    # A vent low on each side: a dark recess behind angled fins.
    for side in (-1, 1):
        x = side * (w / 2)
        pieces.append(mesh.box((0.4, 30.0, 24.0), _at(at, (x + side * 0.1, -18.0, -2.0)), dark, 0.1))
        for row in range(7):
            pieces.append(mesh.box((0.8, 1.6, 22.0), _at(at, (x + side * 0.55, -30.0 + row * 4.0, -2.0)), paint,
                                   0.2, rotate=(0.0, 0.0, side * -30.0)))
        for y in (-33.6, -2.4):
            pieces.append(mesh.box((1.0, 1.2, 25.0), _at(at, (x + side * 0.4, y, -2.0)), paint, 0.2))
    # A drip lip over the door and a sill under it, each casting its line on the door; the shell's fasteners
    # down the front of each side (clear of the hinge leaves) and along the top.
    for end in (-1, 1):
        pieces.append(mesh.box((w + 1.2, 0.8, 6.0), _at(at, (0, end * (h / 2 + 0.4), d / 2 + 0.5)), paint, 0.25))
    for side in (-1, 1):
        for y in (-40.0, -18.0, 0.0, 18.0, 40.0):
            pieces.append(mesh.cylinder(0.55, 0.3, _at(at, (side * (w / 2 + 0.1), y, d / 2 - 4.0)), steel,
                                        axis=(1, 0, 0), sides=10, bevel=0))
    for x in (-30.0, -15.0, 0.0, 15.0, 30.0):
        pieces.append(mesh.cylinder(0.55, 0.3, _at(at, (x, h / 2 + 0.1, d / 2 - 4.0)), steel, axis=(0, 1, 0),
                                    sides=10, bevel=0))
    # Stiffening ribs pressed into each side and the top; braces welded across the front inner corners.
    for side in (-1, 1):
        pieces.append(mesh.box((0.6, 1.8, 26.0), _at(at, (side * (w / 2 + 0.2), 10.0, -1.0)), paint, 0.25))
    pieces.append(mesh.box((60.0, 0.6, 1.8), _at(at, (0, h / 2 + 0.2, -12.0)), paint, 0.25))
    for sx in (-1, 1):
        for sy in (-1, 1):
            corner = _at(at, (sx * (w / 2 - t - 1.4), sy * (h / 2 - t - 1.4), d / 2 - 1.0))
            pieces.append(mesh.box((4.0, 1.2, 2.0), corner, paint, 0.2, rotate=(0.0, 0.0, -45.0 * sx * sy)))
    # A second gland on the top, blanked with a domed plug.
    pieces.append(mesh.cylinder(2.2, 1.2, _at(at, (12.0, h / 2 + 0.6, -6.0)), dark, axis=(0, 1, 0), sides=6,
                                bevel=0.15))
    pieces.append(mesh.dome(1.5, _at(at, (12.0, h / 2 + 1.2, -6.0)), steel, squash=0.6))
    # The rating plate, high on the right side, where the viewer stands, riveted.
    pieces += _Face(_at(at, (w / 2, 24.0, 1.0)), "x").label(
        material, 0, 0, (18.0, 12.0),
        [(3.6, 11.0, 1.1), (1.2, 15.0, 0.55), (-0.6, 12.0, 0.55), (-2.4, 14.0, 0.55), (-4.2, 8.0, 0.55)])
    for dy in (-5.2, 5.2):
        for dz in (-8.0, 8.0):
            pieces.append(mesh.cylinder(0.45, 0.5, _at(at, (w / 2 + 0.4, 24.0 + dy, 1.0 + dz)), steel,
                                        axis=(1, 0, 0), sides=12, bevel=0))
    # The door's hinge leaves, on the left side, each into its barrel.
    for y in HINGE_YS:
        side = _Face(_at(at, (-w / 2, y, d / 2 - 2.6)), "-x")
        pieces.append(side.box(0, 0, 0.2, (5.6, 10.0, 0.4), steel, 0.15))
        for u in (-1.6, 1.6):
            for v in (-3.0, 3.0):
                pieces.append(side.disc(u, v, 0.45, 0.45, 0.3, steel, sides=12))
    # Two rails hold it off the wall.
    for y in (-30.0, 30.0):
        pieces.append(mesh.box((58.0, 5.0, wall_gap + 0.4), _at(at, (0, y, -d / 2 - wall_gap / 2)), steel, 0.4))
    # The conduit: a gland on the top, up, then back into the wall.
    top = h / 2
    run_x, run_z, rise = -22.0, -6.0, 14.0
    pieces.append(mesh.cylinder(2.4, 2.0, _at(at, (run_x, top + 1.0, run_z)), dark, axis=(0, 1, 0), bevel=0.3))
    pieces.append(mesh.cylinder(1.4, rise, _at(at, (run_x, top + rise / 2, run_z)), steel, axis=(0, 1, 0),
                                bevel=0))
    back = -d / 2 - wall_gap
    pieces.append(mesh.cylinder(1.4, run_z - back, _at(at, (run_x, top + rise, (run_z + back) / 2)), steel,
                                bevel=0))
    pieces.append(mesh.ball(1.4, _at(at, (run_x, top + rise, run_z)), steel))
    pieces.append(mesh.cylinder(3.0, 0.8, _at(at, (run_x, top + rise, back + 0.4)), dark, bevel=0.2))
    # The controller in the upper left corner inside, its cable up to the gland: a box under a screwed lid, its
    # label, and the two status LEDs' chrome bezels, each with its legend printed under it.
    inside = CONTROLLER
    pieces.append(mesh.box((11.0, 12.0, 8.0), _at(at, inside), dark, 0.5))
    lid = _Face(_at(at, (inside[0], inside[1], inside[2] + 4.0)))
    pieces.append(lid.box(0, 0, 0.2, (10.0, 11.0, 0.4), dark, 0.15))
    for u in (-4.3, 4.3):
        for v in (-4.8, 4.8):
            pieces.append(lid.disc(u, v, 0.45, 0.35, 0.1, steel, sides=10))
    pieces += lid.label(material, 0, 2.0, (7.0, 3.6), [(0.9, 5.0, 0.5), (-0.4, 4.0, 0.35)], n=0.4)
    for spot in LED_SPOTS.values():
        u, v = spot[0] - inside[0], spot[1] - inside[1]
        pieces.append(mesh.tube(LED_RADIUS + 0.3, LED_RADIUS, 0.3, lid.point(u, v, 0.55), steel, sides=32, bevel=0.04))
        pieces.append(lid.box(u, v - LEGEND_DROP, 0.45, (2.4, 0.5, 0.1), material("FILTER_NEW")))
    pieces.append(mesh.cylinder(0.5, top - t - inside[1] - 6.0,
                                _at(at, (inside[0] + 3.0, (inside[1] + 6.0 + top - t) / 2, inside[2])),
                                dark, axis=(0, 1, 0), sides=12, bevel=0))
    # Its terminal rail below it: blocks on a rail, their screws, wires up into it.
    rail = _Face(_at(at, (inside[0] + 2.5, inside[1] - 11.0, -d / 2 + t)))
    pieces.append(rail.box(0, 0, 0.4, (16.0, 3.5, 0.8), steel, 0.1))
    for k in range(6):
        u = -6.5 + k * 2.6
        pieces.append(rail.box(u, 0, 2.3, (2.2, 5.0, 3.0), dark, 0.2))
        for v in (-1.6, 1.6):
            pieces.append(rail.disc(u, v, 3.85, 0.5, 0.1, steel, sides=12))
    reach = (inside[1] - 6.0) - (inside[1] - 11.0 + 2.5)
    for k, shade in ((0, material("HANDLE")), (2, dark), (4, material("HANDLE"))):
        pieces.append(mesh.cylinder(0.3, reach, rail.point(-6.5 + k * 2.6, 2.5 + reach / 2.0, 2.3), shade,
                                    axis=(0, 1, 0), sides=8, bevel=0))
    # The keeper the latch's cam turns onto, on the inner right wall.
    if latch_at is not None:  # a bracket: its plate screwed to the wall, the block the cam lands on
        wall_face = _Face((at[0] + w / 2 - t, latch_at[1], at[2] + d / 2 - 2.8), "-x")
        pieces.append(wall_face.box(0, 0, 0.25, (4.4, 9.0, 0.5), steel, 0.12))
        for v in (-3.2, 3.2):
            pieces.append(wall_face.disc(-1.0, v, 0.6, 0.5, 0.25, steel, sides=10))
        pieces.append(mesh.box((2.4, 6.0, 1.2), (at[0] + w / 2 - t - 1.2, latch_at[1], at[2] + d / 2 - 1.6), steel,
                               0.25))
    return mesh.join("UNIT", pieces, at)


def door(hinge, material, latch_at=None):
    """``DOOR``: hinged on its left edge, its transform on the hinge, *hinge* the door's back left edge.

    On its front a raised panel with a vent and an instruction label, strap hinges, and at *latch_at* the rosette
    the latch's handle turns in; on its back a seal that meets the unit's walls, a stiffening frame, and a service
    card with its diagram, which faces the viewer once the door is open.
    """
    mesh = _Mesh
    w, h, d = DOOR_SIZE
    paint, dark, steel = material("DOOR_PAINT"), material("DARK"), material("STEEL")
    local = lambda x, y, z: _at(hinge, (x, y, z))  # noqa: E731 - the door's frame: x from the hinge, z out
    pieces = [mesh.box((w, h, d), local(w / 2, 0, d / 2), paint, 0.6),
              mesh.box((50.0, 72.0, 0.8), local(31.0, -2.0, d + 0.4), paint, 0.3)]
    for row in range(6):  # the vent, low on the panel: each slot under its pressed louvre
        pieces.append(mesh.box((34.0, 1.1, 0.2), local(31.0, -32.0 + row * 2.5, d + 0.85), dark, 0))
        pieces.append(mesh.box((34.0, 1.0, 0.5), local(31.0, -32.0 + row * 2.5 + 0.7, d + 1.05), paint, 0.15,
                               rotate=(-30.0, 0.0, 0.0)))
    pieces += _Face(local(31.0, 22.0, d + 0.8)).label(
        material, 0, 0, (24.0, 10.0), [(2.8, 15.0, 1.3), (0.4, 20.0, 0.55), (-1.4, 17.0, 0.55), (-3.2, 12.0, 0.55)])
    # A hazard triangle beside the label: its outline and its exclamation mark.
    hazard = _Face(local(50.0, 22.0, d + 0.8))
    side, height = 8.0, 8.0 * math.sqrt(3.0) / 2.0
    pieces += [hazard.box(0, -height / 3.0, 0.05, (side, 0.7, 0.1), dark),
               hazard.box(-side / 4.0, height / 6.0, 0.05, (side, 0.7, 0.1), dark, rotate=60.0),
               hazard.box(side / 4.0, height / 6.0, 0.05, (side, 0.7, 0.1), dark, rotate=-60.0),
               hazard.box(0, 0.5, 0.05, (0.7, 2.4, 0.1), dark),
               hazard.box(0, -1.3, 0.05, (0.7, 0.7, 0.1), dark)]
    # Strap hinges: a barrel on the hinge's axis with its pin's caps, a leaf on the door's face.
    for y in HINGE_YS:
        pieces.append(mesh.cylinder(1.4, 12.0, local(0, y, d / 2), steel, axis=(0, 1, 0), sides=16, bevel=0.2))
        for end in (-1, 1):
            pieces.append(mesh.cylinder(0.8, 0.5, local(0, y + end * 6.2, d / 2), steel, axis=(0, 1, 0), sides=12,
                                        bevel=0.15))
        pieces.append(mesh.box((9.0, 10.0, 0.4), local(4.8, y, d + 0.2), steel, 0.15))
        for dx in (2.5, 7.0):
            pieces.append(mesh.cylinder(0.45, 0.3, local(dx, y, d + 0.5), steel, sides=12, bevel=0))
    # The seal on its back, over the unit's walls.
    seal = UNIT_WALL / 2
    pieces.append(mesh.box((1.6, h - 3.0, 0.6), local(seal, 0, -0.3), dark, 0))
    pieces.append(mesh.box((1.6, h - 3.0, 0.6), local(w - seal, 0, -0.3), dark, 0))
    pieces.append(mesh.box((w - 3.0, 1.6, 0.6), local(w / 2, h / 2 - seal, -0.3), dark, 0))
    pieces.append(mesh.box((w - 3.0, 1.6, 0.6), local(w / 2, -h / 2 + seal, -0.3), dark, 0))
    # Its inside face: a stiffening frame clear of the latch's cam, and the service card within it.
    inner = _Face(local(w / 2, 0, 0), "-z")
    for u in (-25.0, 25.0):
        pieces.append(inner.box(u, 0, 0.5, (2.0, 72.0, 1.0), paint, 0.3))
    for v in (-35.0, 35.0):
        pieces.append(inner.box(0, v, 0.5, (52.0, 2.0, 1.0), paint, 0.3))
    for u in (-25.0, 25.0):  # the frame riveted to the door
        for v in (-30.0, -15.0, 0.0, 15.0, 30.0):
            pieces.append(inner.disc(u, v, 1.08, 0.45, 0.16, steel, sides=10))
    for v in (-35.0, 35.0):
        for u in (-18.0, -9.0, 9.0, 18.0):
            pieces.append(inner.disc(u, v, 1.08, 0.45, 0.16, steel, sides=10))
    for u in (-12.0, 12.0):  # the clips that hold the card
        pieces.append(inner.box(u, 25.6, 0.55, (3.0, 2.4, 0.5), steel, 0.12))
    pieces += inner.label(material, 0, 6.0, (30.0, 40.0),
                          [(17.0, 18.0, 1.6), (14.4, 24.0, 0.6), (12.8, 21.0, 0.6),
                           (-12.0, 22.0, 0.6), (-13.6, 26.0, 0.6), (-15.2, 15.0, 0.6), (-16.8, 20.0, 0.6)])
    # The card's diagram: the unit, the filter in it, and the way it comes out.
    for u, v, size in ((0, 11.5, (12.0, 0.5, 0.1)), (0, -0.5, (12.0, 0.5, 0.1)), (-6.0, 5.5, (0.5, 12.5, 0.1)),
                       (6.0, 5.5, (0.5, 12.5, 0.1)), (9.0, 5.5, (5.0, 0.5, 0.1))):
        pieces.append(inner.box(u, v, 0.33, size, dark))
    pieces.append(mesh.tube(3.4, 2.8, 0.1, inner.point(0, 5.5, 0.33), dark, sides=32, bevel=0))
    pieces.append(inner.box(11.6, 5.5, 0.33, (1.4, 1.4, 0.1), dark, rotate=45.0))
    if latch_at is not None:  # the handle's rosette on its gasket: a flange, and the collar its neck turns in
        on_face = (latch_at[0], latch_at[1], hinge[2] + d)
        pieces.append(mesh.cylinder(ROSETTE + 0.07, 0.08, _at(on_face, (0, 0, 0.04)), dark, sides=64, bevel=0))
        pieces.append(mesh.turned([(ROSETTE, 0.0), (ROSETTE, 0.32, 0.14), (NECK + 0.4, 0.5, 0.1),
                                   (NECK + 0.4, 0.8, 0.08), (0.0, 0.8)], on_face, material("CHROME")))
    return mesh.join("DOOR", pieces, hinge)


def latch(at, material, through=4.0):
    """``LATCH``: a locking T-handle, its transform on the axis it turns about (Z), just inside its keyway's mouth.

    A chrome grip across the barrel that holds its lock, the lock's plug and keyway in the barrel's face; a neck back
    into the rosette the door wears (:func:`door`), on its face 1.5 behind *at*. A shaft runs on through the door,
    under the lock's nut, to a cam *through* behind *at*, behind the door's inside face, which points at the unit's
    keeper at rest and turns away with the handle. Turned a quarter, the grip stays inside the door.
    """
    mesh = _Mesh
    chrome, steel, dark, brass = material("CHROME"), material("STEEL"), material("DARK"), material("BRASS")
    length, width, depth = GRIP
    face = 1.9  # the barrel's face ahead of *at*: a key's tip at *at* is that far into its lock
    pieces = [mesh.turned([(NECK, -0.78), (NECK, -0.2, 0.08), (BARREL, 0.0, 0.08), (BARREL, face, 0.1), (0.0, face)],
                          at, chrome),
              mesh.grip(length, width, depth, _at(at, (0, 0, face - 0.3 - depth / 2.0)), chrome, taper=0.2, square=3.6)]
    # The lock in the barrel's face: the gap its plug turns in, the plug, its keyway.
    pieces.append(mesh.tube(PLUG + 0.07, PLUG - 0.03, 0.03, _at(at, (0, 0, face + 0.015)), dark, sides=64, bevel=0))
    pieces.append(mesh.turned([(PLUG, -0.1), (PLUG, 0.06, 0.03), (0.0, 0.06)], _at(at, (0, 0, face)), brass))
    pieces.append(mesh.box((0.13, 0.95, 0.03), _at(at, (0, 0, face + 0.075)), dark, 0))
    # Behind the door: the lock's nut on the inside face, the shaft, and the cam on its end.
    cam = -through - 0.7  # the cam's middle
    pieces.append(mesh.cylinder(1.6, 0.35, _at(at, (0, 0, -through - 0.175)), steel, sides=6, bevel=0.06))
    pieces.append(mesh.cylinder(0.8, -1.2 - cam, _at(at, (0, 0, (-1.5 + cam - 0.3) / 2.0)), steel, sides=12,
                                bevel=0))
    pieces.append(mesh.box((3.4, 2.0, 0.6), _at(at, (0.9, 0, cam)), steel, 0.15))
    pieces.append(mesh.cylinder(1.0, 0.6, _at(at, (2.6, 0, cam)), steel, sides=16, bevel=0.15))
    return mesh.join("LATCH", pieces, at)


def cartridge(name, at, material, media):
    """``FILTER`` or ``NEW_FILTER``: a pleated filter cartridge along +Z, its transform at its body's centre.

    The pleated body (*media*, a material's name) under a strap with its buckle, between a back cap with an open,
    braced core and the flange. On the flange's face: a recessed pocket with a pull ring lying flat in it, the
    screws' holes, a part label and an airflow arrow, the decals 0.1 proud of :data:`FLANGE_FRONT` at most.
    """
    import maya.api.OpenMaya as om
    import maya.cmds as cmds

    mesh = _Mesh
    steel, dark = material("STEEL"), material("DARK")
    body = cmds.polyCylinder(radius=9.0, height=13.2, axis=(0, 0, 1), subdivisionsAxis=72,
                             subdivisionsCaps=0)[0]
    found = om.MSelectionList()
    found.add(body)
    fn = om.MFnMesh(found.getDagPath(0))
    points = fn.getPoints(om.MSpace.kObject)
    for i in range(len(points)):  # every other vertex of each ring pulled in: the pleats
        if i % 2:
            points[i] = om.MPoint(points[i].x * 0.9, points[i].y * 0.9, points[i].z)
    fn.setPoints(points, om.MSpace.kObject)
    caps = [f[0] for f in mesh.faces(body) if abs(f[2].z) > 0.9]  # the ends: hidden by the cap and the flange
    cmds.delete(["%s.f[%d]" % (body, f) for f in caps])
    cmds.xform(body, translation=_at(at, (0, 0, 0.4)), worldSpace=True)
    pieces = [mesh.finish(body, material(media), 0.0, soft=30.0),
              mesh.tube(9.4, 3.0, 0.8, _at(at, (0, 0, -6.6)), steel, bevel=0.2),
              mesh.cylinder(3.05, 0.1, _at(at, (0, 0, -6.35)), dark, bevel=0),
              mesh.tube(9.3, 8.7, 2.4, _at(at, (0, 0, 0.4)), dark, bevel=0.1),
              mesh.box((0.5, 2.6, 1.6), _at(at, (9.45, 0, 0.4)), steel, 0.12),
              mesh.tube(13.5, 7.5, 1.6, _at(at, (0, 0, 7.8)), steel, bevel=0.2),
              mesh.cylinder(7.6, 0.8, _at(at, (0, 0, 7.4)), steel, bevel=0),
              mesh.ring(4.0, 0.35, _at(at, (0, 0, 8.15)), steel, sides=24, around=8)]
    for side in (-1, 1):
        pieces.append(mesh.box((1.2, 1.4, 0.7), _at(at, (side * 4.0, 0, 8.1)), steel, 0.1))
    # The back cap's open core, braced: what shows from above when the cartridge stands on its flange.
    back = _Face(_at(at, (0, 0, -7.0)), "-z")
    for angle in (0.0, 90.0):
        pieces.append(back.box(0, 0, -0.35, (6.0, 0.5, 0.3), steel, rotate=angle))
    for k in range(8):  # the cap's radial ribs, pressed out of its face
        angle = 45.0 * k + 22.5
        pieces.append(back.box(6.2 * math.cos(math.radians(angle)), 6.2 * math.sin(math.radians(angle)), 0.15,
                               (4.6, 0.6, 0.3), steel, 0.1, rotate=angle))
    pieces.append(mesh.cylinder(0.35, 0.3, _at(at, (9.85, 0, 0.4)), steel, axis=(1, 0, 0), sides=10, bevel=0))
    # The flange's face: the screws' holes, a part label above the pull ring, the airflow arrow below it.
    face = _Face(_at(at, (0, 0, FLANGE_FRONT)))
    for index in range(4):
        angle = math.radians(45 + 90 * index)
        pieces.append(face.disc(11.4 * math.cos(angle), 11.4 * math.sin(angle), 0.0, 0.8, 0.04, dark, sides=16))
    pieces += face.label(material, 0, 10.4, (5.6, 1.9), [(0.35, 3.6, 0.35), (-0.35, 2.4, 0.25)], n=-0.28)
    pieces.append(face.box(0, -9.6, 0.02, (0.5, 2.0, 0.04), dark))
    for side in (-1, 1):  # the arrow's head, pointing out of the unit
        pieces.append(face.box(side * 0.45, -10.75, 0.02, (0.45, 1.4, 0.04), dark, rotate=-side * 40.0))
    return mesh.join(name, pieces, at)


def filter_slot(seat, material, back=5.0):
    """``FILTER_SLOT``: the housing the filter seats in, its transform where the seated filter's centre is.

    A collar from the unit's back wall (*back* behind *seat*) to just short of a seated flange, its bore's mouth
    rimmed in steel, the four screws' bosses on its rim with their threaded inserts, ribs down to the plate that
    bolts it to the wall, and the outlet grille behind the bore, seen once the filter is out. The gap between its
    rim and the flange is the gasket's: a new filter's gasket is pressed there as it seats.
    """
    mesh = _Mesh
    dark, steel = material("DARK"), material("STEEL")
    front = FLANGE_FRONT - 1.6 - 1.0  # the flange's back face, less the gasket's thickness
    length = front + back
    middle = (front - back) / 2.0
    pieces = [mesh.tube(12.6, 10.0, length, _at(seat, (0, 0, middle)), dark, bevel=0.2),
              mesh.tube(10.8, 10.0, 0.4, _at(seat, (0, 0, front - 0.15)), steel, bevel=0.06)]
    for index in range(4):
        angle = math.radians(45 + 90 * index)
        boss = _at(seat, (11.4 * math.cos(angle), 11.4 * math.sin(angle), 0.0))
        pieces.append(mesh.cylinder(1.8, length, _at(boss, (0, 0, middle)), dark, sides=16, bevel=0.2))
        pieces.append(mesh.tube(1.15, 0.72, 0.3, _at(boss, (0, 0, front - 0.1)), steel, sides=16, bevel=0.04))
        pieces.append(mesh.cylinder(0.74, 0.1, _at(boss, (0, 0, front - 0.2)), dark, sides=16, bevel=0))
    pieces.append(mesh.box((31.0, 31.0, 0.8), _at(seat, (0, 0, -back + 0.4)), steel, 0.3))
    for x in (-13.0, 13.0):
        for y in (-13.0, 13.0):
            pieces.append(mesh.cylinder(0.9, 0.6, _at(seat, (x, y, -back + 1.0)), steel, sides=6, bevel=0.1))
    for index in range(4):  # ribs from the plate up the collar, between the bosses
        angle = math.radians(90 * index)
        pieces.append(mesh.prism([(0.0, 0.0), (2.6, 0.0), (0.0, 5.0)], 0.8,
                                 _at(seat, (12.4 * math.cos(angle), 12.4 * math.sin(angle), -back + 0.8)), dark,
                                 turn=90.0 * index))
    pieces.append(mesh.ring(12.6, 0.35, _at(seat, (0, 0, -back + 0.9)), steel, sides=48, around=6))  # the weld
    pieces += _Face(_at(seat, (0, 0, -back + 0.8))).label(material, -7.0, -14.1, (7.5, 1.8),
                                                          [(0.3, 5.0, 0.35), (-0.4, 3.5, 0.25)])
    pieces.append(mesh.cylinder(10.0, 0.1, _at(seat, (0, 0, -back + 0.85)), dark, sides=48, bevel=0))
    pieces.append(mesh.tube(5.6, 5.0, 0.4, _at(seat, (0, 0, -back + 1.1)), steel, bevel=0.05))
    grille = _Face(_at(seat, (0, 0, -back + 0.9)))
    for angle in (0.0, 90.0):
        pieces.append(grille.box(0, 0, 0.2, (19.6, 0.8, 0.4), steel, 0.05, rotate=angle))
    return mesh.join("FILTER_SLOT", pieces, seat)


def gasket(at, material):
    """``GASKET``: the rubber ring a new filter seats on, round in section, flat in Z, its transform at its centre.
    It fits behind the flange, around the body (9.2 to 11.6 in radius, 1 thick)."""
    rubber = material("RUBBER")
    pieces = [_Mesh.ring(10.4, 1.2, at, rubber, flatten=0.42),
              _Mesh.ring(10.4, 0.3, _at(at, (0, 0, 0.36)), rubber, around=6)]  # its sealing lip
    face = _Face(at)
    for k in range(4):  # the tabs it is located by, on its outer edge, between the screws
        angle = 90.0 * k
        pieces.append(face.box(12.0 * math.cos(math.radians(angle)), 12.0 * math.sin(math.radians(angle)), 0.0,
                               (0.9, 1.4, 0.6), rubber, 0.1, rotate=angle))
    return _Mesh.join("GASKET", pieces, at)


def _rod(start, end, radius, shade, sides=24, bevel=0.1):
    """A cylinder from *start* to *end*."""
    axis = tuple(b - a for a, b in zip(start, end))
    length = math.sqrt(sum(c * c for c in axis))
    return _Mesh.cylinder(radius, length, tuple((a + b) / 2.0 for a, b in zip(start, end)), shade, axis=axis,
                          sides=sides, bevel=bevel)


#: The desk lamp's joints in its own space (its base's middle on the ground, its arm reaching along +X):
#: the base's turn and tilt, the elbow, the head's ball.
LAMP_TILT, LAMP_ELBOW = (0.0, 7.5, 0.0), (0.0, 32.0, 0.0)
LAMP_REACH = (0.8, 0.6, 0.0)  # the upper arm's line from the elbow (a unit vector), 28 long
LAMP_BALL = tuple(e + r * 28.9 for e, r in zip(LAMP_ELBOW, LAMP_REACH))  # the arm's end cap is its edge


def desk_lamp(at, material, turn=0.0):
    """``LAMP``: a desk lamp of four rigid parts, a group standing on *at*, turned *turn* degrees about Y, for the
    Articulated Rig demo. The parts read as its analysis wants them: ``LOWER_ARM``'s housing turns on
    ``LAMP_BASE``'s post with a knob on it (a universal), ``UPPER_ARM`` hinges on a knob off the arm's plane, and
    ``LAMP_HEAD`` sits on a ball, its shade the longest piece. Each part's transform stands at its joint."""
    import maya.cmds as cmds

    mesh = _Mesh
    dark, rail, enamel = material("DARK"), material("RAIL"), material("LAMP")
    reach = LAMP_REACH
    end = tuple(e + r * 28.0 for e, r in zip(LAMP_ELBOW, reach))
    neck = (LAMP_BALL[0] + 2.2, LAMP_BALL[1], LAMP_BALL[2])
    # The shade and its bulb, built along +Z, then hung down and forward from the neck.
    head = [mesh.turned([(0.0, 0.0), (1.5, 0.0, 0.4), (1.7, 2.0), (6.2, 10.5, 0.4), (5.9, 10.5), (1.35, 2.3),
                         (0.0, 2.3)], (0, 0, 0), enamel),
            mesh.ball(2.2, (0, 0, 7.2), material("DIFFUSER"))]
    for piece in head:
        cmds.rotate(90, -20, 0, piece, pivot=(0, 0, 0), relative=True)
        cmds.rotate(0, 0, -20, piece, pivot=(0, 0, 0), relative=True)
        cmds.move(neck[0], neck[1], neck[2], piece, relative=True)
    head += [mesh.ball(0.9, LAMP_BALL, dark), _rod(LAMP_BALL, neck, 0.45, dark)]
    # A knob is a wing nut's round head standing off the arm's plane, against the part it turns on.
    knob = (1.6, 1.0)
    parts = [
        mesh.join("LAMP_BASE", [mesh.cylinder(7.0, 1.0, (0, 0.5, 0), enamel, axis=(0, 1, 0), sides=48, bevel=0.3),
                                _rod((0, 1.0, 0), (0, 7.0, 0), 2.0, rail)], (0, 0, 0)),
        mesh.join("LOWER_ARM", [_rod((0, 4.0, 0), (0, 10.0, 0), 2.5, dark),
                                _rod((0, 10.0, 0), LAMP_ELBOW, 2.0, rail),
                                mesh.cylinder(knob[0], knob[1], (0, LAMP_TILT[1], 3.0), dark, sides=24, bevel=0.2)],
                  LAMP_TILT),
        mesh.join("UPPER_ARM", [_rod(tuple(e - r * 1.0 for e, r in zip(LAMP_ELBOW, reach)), end, 2.0, rail),
                                mesh.cylinder(knob[0], knob[1], (0, LAMP_ELBOW[1], 2.9), dark, sides=24, bevel=0.2)],
                  LAMP_ELBOW),
        mesh.join("LAMP_HEAD", head, LAMP_BALL),
    ]
    group = cmds.group(parts, name="LAMP")
    cmds.xform(group, translation=at, rotation=(0, turn, 0), worldSpace=True)
    return group


def status_led(name, at, material):
    """``FAULT_LED`` or ``OK_LED``: a status LED (:data:`LED_RADIUS`), its lens alone, of its own material (*name*,
    whose emission is its state), standing out of the controller's lid along +Z from *at* (a :data:`LED_SPOTS` spot),
    its transform there. Its chrome bezel is the unit's."""
    import maya.cmds as cmds

    mesh = _Mesh
    shade = material(name)
    pieces = [mesh.cylinder(LED_RADIUS, 0.35, (0, 0.175, 0), shade, axis=(0, 1, 0), sides=32, bevel=0),
              mesh.dome(LED_RADIUS, (0, 0.35, 0), shade, squash=0.8)]
    for piece in pieces:  # built up +Y, turned to stand out along +Z
        cmds.rotate(90, 0, 0, piece, pivot=(0, 0, 0), relative=True)
        cmds.move(at[0], at[1], at[2], piece, relative=True)
    return mesh.join(name, pieces, at)


def _walls(interior):
    """Each wall of the room *interior*: ``{facing: (its inner face at the floor, its length along that face)}``."""
    x0, y0, z0, x1, _y1, z1 = interior
    t = ROOM_WALL
    return {"z": (_Face(((x0 + x1) / 2, y0, z0 + t / 2), "z"), x1 - x0 - t),
            "-z": (_Face(((x0 + x1) / 2, y0, z1 - t / 2), "-z"), x1 - x0 - t),
            "x": (_Face((x0 + t / 2, y0, (z0 + z1) / 2), "x"), z1 - z0 - t),
            "-x": (_Face((x1 - t / 2, y0, (z0 + z1) / 2), "-x"), z1 - z0 - t)}


def _doorway(interior, doorway):
    """The face of the wall *doorway* names, and the door's middle along it (``(face, u)``)."""
    side, along = doorway
    face, length = _walls(interior)[{"-x": "x", "x": "-x", "-z": "z", "z": "-z"}[side]]
    return face, (along - 0.5) * length


#: The services overhead, run the room's length (X) near the back wall, where the user's view of the unit takes them
#: in: ``(kind, radius, height of its middle, out from the back wall's face, material)``. The air duct the unit's own
#: ducts rise into, a water main, compressed air, a sprinkler line, an insulated line, a conduit bundle; a ladder tray
#: of cables under them (:data:`TRAY`). Clear of the room's light fixtures (their nearest edge about 1.5 m out).
SERVICES = (
    ("duct", 12.0, 291.0, 24.0, "STEEL"),
    ("pipe", 5.0, 302.0, 50.0, "PIPE"),
    ("pipe", 3.5, 297.0, 64.0, "PIPE_AIR"),
    ("pipe", 3.0, 309.0, 76.0, "HANDLE"),
    ("lagged", 6.5, 298.0, 94.0, "FILTER_NEW"),
    ("pipe", 1.3, 313.0, 108.0, "STEEL"),
    ("pipe", 1.3, 313.0, 113.0, "STEEL"),
    ("pipe", 1.3, 313.0, 118.0, "STEEL"),
)
#: The ladder tray overhead: its underside's height, its near and far edge out from the back wall's face.
TRAY = (270.0, 126.0, 156.0)
#: How far apart the services' hangers stand along the room.
HANGER_STEP = 150.0


def services(interior, material, unit_at, unit_size):
    """``SERVICES``: the pipes, duct, cables and conduit run overhead the room's length (:data:`SERVICES`, :data:`TRAY`),
    each hung from the ceiling on rods every :data:`HANGER_STEP` (a pipe on a clamp ring, the tray on a strut between
    two rods); and the unit's two ducts rising from its top into the air duct, each with a collar where it leaves the
    unit and where it meets the duct. Its transform at the back wall's face, at the floor."""
    mesh = _Mesh
    x0, y0, z0, x1, y1, _z1 = interior
    t = ROOM_WALL
    back = z0 + t / 2.0
    lo, hi = x0 + t / 2.0 + 2.0, x1 - t / 2.0 - 2.0
    run, middle = hi - lo, (lo + hi) / 2.0
    dark, steel = material("DARK"), material("STEEL")
    hangers = [lo + 40.0 + k * HANGER_STEP for k in range(int((run - 80.0) // HANGER_STEP) + 1)]
    pieces = []
    for kind, radius, height, out, shade in SERVICES:
        z = back + out
        sides = 32 if radius > 4.0 else 16
        pieces.append(mesh.cylinder(radius, run, (middle, height, z), material(shade), axis=(1, 0, 0), sides=sides,
                                    bevel=0))
        if kind == "duct":  # a spiral duct's seams, a hand apart
            for k in range(int(run // 60.0)):
                pieces.append(mesh.ring(radius + 0.15, 0.25, (lo + 30.0 + k * 60.0, height, z), steel, axis=(1, 0, 0),
                                        sides=32, around=6))
        top = height + radius
        for x in hangers:
            pieces.append(mesh.cylinder(0.5, y1 - top, (x, (y1 + top) / 2.0, z), dark, axis=(0, 1, 0), sides=8,
                                        bevel=0))
            pieces.append(mesh.ring(radius + 0.5, 0.45 if radius > 2.0 else 0.3, (x, height, z), dark, axis=(1, 0, 0),
                                    sides=24, around=6))
    # The ladder tray: its two rails, its rungs, cables laid in it; a strut under it on two rods at each hanger.
    under, near, far = TRAY
    width = far - near
    for out in (near, far):
        pieces.append(mesh.box((run, 6.0, 0.4), (middle, under + 3.0, back + out), steel, 0.1, segments=1))
    for k in range(int(run // 30.0)):
        pieces.append(mesh.box((1.6, 0.8, width), (lo + 15.0 + k * 30.0, under + 0.4, back + (near + far) / 2.0),
                               steel, 0.1, segments=1))
    for k, (dz, dy) in enumerate(((4.0, 1.6), (9.0, 1.6), (14.0, 1.8), (19.0, 1.5), (24.0, 1.6), (11.5, 3.9))):
        pieces.append(mesh.cylinder(1.2 if k != 2 else 1.6, run, (middle, under + 0.8 + dy, back + near + 2.0 + dz),
                                    dark, axis=(1, 0, 0), sides=10, bevel=0))
    for x in hangers:
        pieces.append(mesh.box((4.0, 4.0, width + 12.0), (x, under - 2.0, back + (near + far) / 2.0), steel, 0.2,
                               segments=1))
        for out in (near - 4.0, far + 4.0):
            pieces.append(mesh.cylinder(0.5, y1 - under + 4.0, (x, (y1 + under - 4.0) / 2.0, back + out), dark,
                                        axis=(0, 1, 0), sides=8, bevel=0))
    # The unit's own two ducts, up from its top into the air duct: its supply and its return.
    kind, radius, height, out, _shade = SERVICES[0]
    unit_top = unit_at[1] + unit_size[1] / 2.0
    for dx, r in ((14.0, 7.0), (-12.0, 5.5)):
        x, z = unit_at[0] + dx, back + out
        reach = height - radius + 2.0 - unit_top
        pieces.append(mesh.cylinder(r, reach, (x, unit_top + reach / 2.0, z), steel, axis=(0, 1, 0), sides=32,
                                    bevel=0))
        pieces.append(mesh.cylinder(r + 1.6, 2.4, (x, unit_top + 1.2, z), dark, axis=(0, 1, 0), sides=32, bevel=0.3))
        pieces.append(mesh.cylinder(r + 1.2, 3.0, (x, height - radius + 0.5, z), steel, axis=(0, 1, 0), sides=32,
                                    bevel=0.3))
        for v in (unit_top + reach * 0.45,):  # a band clamp halfway
            pieces.append(mesh.ring(r + 0.3, 0.4, (x, v, z), dark, axis=(0, 1, 0), sides=32, around=6))
    return mesh.join("SERVICES", pieces, (middle, y0, back))


class RoomTile(NamedTuple):
    """One mesh of the room and where it stands."""

    names: Tuple[str, ...]
    size: Tuple[float, float]  #: its width and its height (a floor's or a ceiling's: its depth)
    places: List[Tuple[Tuple[float, float, float], float]]  #: each one's ``(place, turn about Y)``


def room_tiles(interior):
    """``{name: RoomTile}``: the room *interior* (:func:`room`) laid out, but for its door.

    A floor's or a ceiling's tile stands about its middle, a quarter of it, every one the same way round: the pattern
    runs on from each to the next. A wall's stands about its foot's middle and faces the room: two to a wall, in two
    rows over the baseboard. A baseboard and the ceiling's edge trim run a wall's length, their corners mitered."""
    x0, y0, z0, x1, y1, z1 = interior
    walls = [(_walls(interior)[facing][0], turn) for facing, turn in (("z", 0.0), ("x", 90.0), ("-z", 180.0), ("-x", 270.0))]
    side, foot, row = 4.0 * MODULE, BASEBOARD[0], (y1 - y0 - BASEBOARD[0]) / 2.0
    middle, quarters = ((x0 + x1) / 2.0, (z0 + z1) / 2.0), [(x, z) for z in (-MODULE, MODULE) for x in (-MODULE, MODULE)]

    def flat(height):
        return [((middle[0] + x, height, middle[1] + z), 0.0) for x, z in quarters]

    def on_walls(spots):
        return [(tuple(face.point(u, v, 0.0)), turn) for face, turn in walls for u, v in spots]

    panels = on_walls([(u, foot + v) for v in (0.0, row) for u in (-MODULE, MODULE)])
    laid = {"FLOOR": ((side / 2.0, side / 2.0), flat(y0)),
            "WALL": ((side / 2.0, row), panels[2:]),  # the first two are the wall behind the unit's lower half
            "BASEBOARD": ((side, foot), on_walls([(0.0, 0.0)])),
            "CEILING": ((side / 2.0, side / 2.0), flat(y1)),
            "TRIM": ((side, WALL_ANGLE[0]), on_walls([(0.0, y1 - y0 - WALL_ANGLE[1])]))}
    tiles = {name: RoomTile(tuple("%s_%d" % (name, index + 1) for index in range(TILES[name])), size, places)
             for name, (size, places) in laid.items()}
    tiles["WALL_DUCT"] = RoomTile(("WALL_DUCT",), (side, row), on_walls([(0.0, foot)])[:1])
    return tiles


def _room_tile(name, size, material):
    """The mesh of the room's tile *name* (:func:`room_tiles`), at the origin, facing +Z (a floor's up, a ceiling's down).

    A wall's rows are a little under the pattern's own height, which is pressed into each: the plaster runs on from one
    to the next."""
    (width, height), half = size, size[0] / 2.0
    right, up, out, sheet = (1, 0, 0), (0, 1, 0), (0, 0, 1), _Sheet()
    if name == "FLOOR":
        sheet.lay((-half, 0.0, height / 2.0), right, (0, 0, -1), size, name)
    elif name == "CEILING":
        start = MODULE * 5.0 / 6.0  # half a panel along each wall
        sheet.lay((-half, 0.0, -height / 2.0), right, out, size, name, start=(start, start))
    elif name == "BASEBOARD":
        thick = BASEBOARD[1]
        sheet.lay((-half, 0.0, thick), right, up, size, name, along=True, miter=(thick, thick))
        sheet.lay((-half, height, thick), right, (0, 0, -1), (width, thick), name, start=(0.0, height), along=True, miter=(thick, 0.0))
    elif name == "TRIM":
        wide, drop = WALL_ANGLE
        sheet.lay((-half, 0.0, 0.0), right, out, size, "STEEL", along=True, miter=(0.0, wide))
        sheet.lay((-half, 0.0, wide), right, up, (width, drop), "STEEL", start=(0.0, wide), along=True, miter=(wide, wide))
    else:
        hole = (half, WALL_HOLE[0] - BASEBOARD[0], WALL_HOLE[1]) if name == "WALL_DUCT" else None
        sheet.lay((-half, 0.0, 0.0), right, up, size, "WALL", hole=hole, spans=(MODULE, height))
    return sheet.make(name, material("ROOM"))


def entry(face, u, material):
    """``ENTRY``: the room's door on the wall *face*, its middle *u* along it: a leaf its photo covers (its lever, its
    window and its hinges the photo's) in a frame that stands before it. Its transform at the leaf's middle, on the wall."""
    (width, tall), (frame, off), leaf = ENTRY, ENTRY_FRAME, ENTRY_LEAF
    right, up, out = face.right, (0, 1, 0), face.normal
    back = [-c for c in out]
    half, sheet = width / 2.0, _Sheet()
    sheet.lay(face.point(u - half, 0.0, leaf), right, up, (width, tall), "DOOR")
    for low, first, last in ((u - half - frame, 0.0, leaf), (u + half, leaf, 0.0)):  # each jamb: a side, its face, a side
        high = low + frame
        sheet.lay(face.point(low, 0.0, first), out, up, (off - first, tall + frame), "FRAME", start=(first, 0.0))
        sheet.lay(face.point(low, 0.0, off), right, up, (frame, tall + frame), "FRAME", start=(off, 0.0))
        sheet.lay(face.point(high, 0.0, off), back, up, (off - last, tall + frame), "FRAME", start=(off + frame, 0.0))
    sheet.lay(face.point(u - half, tall, leaf), right, out, (width, off - leaf), "FRAME", start=(0.0, leaf), along=True)
    sheet.lay(face.point(u - half, tall, off), right, up, (width, frame), "FRAME", start=(0.0, off), along=True)
    sheet.lay(face.point(u - half - frame, tall + frame, off), right, back, (width + 2.0 * frame, off), "FRAME",
              start=(0.0, off + frame), along=True)
    return sheet.make("ENTRY", material("ROOM"), face.point(u, tall / 2.0, 0.0))


def room(interior, material, doorway=("-z", 0.8)):
    """``ROOM``: a plain office's room, a group of :data:`ROOM_PARTS`: six meshes and a door in one material and one atlas
    (:data:`ATLAS`), each mesh instanced wherever it repeats (USER 12-26: "repeated, instanced wall tiles like the office
    env scene").

    *interior*: ``(x0, y0, z0, x1, y1, z1)``. Its four sides are the walls' centre lines (each :data:`ROOM_WALL`
    thick), y0 is the floor's top and y1 the ceiling's underside; it is square, four :data:`MODULE` a side. Every part is
    the one side of it the room sees, so no texel, no triangle and no light is spent where none looks.

    - ``FLOOR_1`` on: white tiles, whole from wall to wall.
    - ``WALL_1`` on, and ``WALL_DUCT`` behind the unit, the air pipe's way through it cut (:data:`WALL_HOLE`). Nothing
      hangs on a wall (USER 11-28: "get rid of the extra wall widgets"); each stands on its ``BASEBOARD``.
    - ``ENTRY``: the room's door in its frame, on the wall *doorway* names (``"-x"``, ``"x"``, ``"-z"`` or ``"z"``), its
      centre that fraction along the wall.
    - ``CEILING_1`` on: a suspended ceiling's panels in their bars, a ``TRIM`` along the walls. A panel is centered over
      each quarter of the room, where its fixtures hang (``example.FIXTURES``).
    """
    import maya.cmds as cmds

    group = cmds.group(empty=True, name="ROOM")
    for name, tile in room_tiles(interior).items():
        first = cmds.rename(cmds.parent(_room_tile(name, tile.size, material), group)[0], tile.names[0])
        for own in tile.names[1:]:
            cmds.rename(cmds.instance(first)[0], own)
        for own, (place, turn) in zip(tile.names, tile.places):
            cmds.xform(own, translation=place, rotation=(0.0, turn, 0.0), worldSpace=True)
    cmds.parent(entry(*_doorway(interior, doorway), material), group)
    return group

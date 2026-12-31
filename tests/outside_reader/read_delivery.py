"""Read a delivered FBX or GLB as an outside program would: from its format guide alone.

Written from pythontk's ``deliverable_format.md``, the public FBX binary and glTF 2.0 / GLB
specifications and the samples' bytes; standard library only, importing nothing of the workspace
(``test_outside_reader`` holds that), so a delivery is held to its guide, not to its writer's code.
Weighed before it: the workspace's own readers (the converter's resolver, the export verifier)
share their writer's code, which is what this must not; the glTF validator and an FBX SDK read the
containers and know none of the records.
Four checks per file, each error led by its name:

    FIND   each record on the root node 'data_export' (an FBX Model's user properties, a GLB
           node's extras; the scene's own carrier wins over a module's, record by record) and the
           note (FBX: the header's SceneInfo 'handoff'; GLB: asset.extras.handoff), whose
           'records' list every record by key and the size of its JSON text.
    PARSE  each record's JSON, its version (the guide's for its container) and required keys.
    JOIN   every object a record points at, found by the id it carries (what stands beside an
           entry's own object the nearest to it), and every material and take by its name.
    HASH   every file a record names, embedded where the guide says (one copy per name), its
           bytes the type stated, a sound's SHA-256 the audio record's 'media' digest.

Usage: ``python read_delivery.py FILE...``: a line per file, then its errors; exit 1 on any.
"""

import hashlib
import json
import math
import os
import re
import struct
import sys

#: The version a reader reads, per container; a key a container carries no copy of is absent.
VERSIONS = {
    "fbx": {"materials": 2, "animation": 3, "audio": 3, "lightmaps": 5, "shadows": 5, "lods": 2,
            "articulation": 3, "render_effects": 4, "rendering": 1, "handoff": 4},
    "glb": {"animation": 3, "audio": 3, "lightmaps": 5, "shadows": 5, "articulation": 3,
            "render_effects": 4, "rendering": 1, "handoff": 4},
}

#: The keys the guide marks required, by path ('' the record; a list reaches each item).
REQUIRED = {
    "materials": {"": "version asset materials", "asset": "version", "textures": "source",
                  "materials": "name pbrMetallicRoughness emissiveFactor alphaMode doubleSided",
                  "materials.pbrMetallicRoughness": "baseColorFactor metallicFactor "
                                                    "roughnessFactor", "images": "uri"},
    "animation": {"": "version shots fps", "shots": "clip"},
    "audio": {"": "version cues", "cues": "clip sound time offset stop"},
    "lightmaps": {"": "version objects", "objects": "name map scaleOffset hierarchy",
                  "probe": "map position box", "probe.box": "min max",
                  "probe.highlights": "map objects", "probe.highlights.objects": "name hierarchy"},
    "shadows": {"": "version planes",
                "planes": "name source contact intensity source_type source_size source_angle "
                          "follow_source ground radius height max_stretch canvas falloff_power "
                          "fade_height source_ramp horizon",
                "planes.horizon": "size spans bounds height_scale frame_a frame_b texture rect",
                "planes.silhouette": "texture draw", "planes.silhouette.atlas": "texture rect"},
    "lods": {"": "version groups", "groups": "name levels heights"},
    "articulation": {"": "version rigs", "rigs": "name joints grab", "rigs.grab": "node joint",
                     "rigs.joints": "parent t q anchor rotate_order channels name",
                     "rigs.joints.anchor": "t q", "rigs.joints.channels": "channel min max weight"},
    "render_effects": {"": "version tracks", "tracks": "node", "materials": "material",
                       "materials.states": "name tint weight",
                       "curves": "clip target channel keys"},
    "rendering": {"": "version"},
    "handoff": {"": "version instructions assembly records left_out", "assembly": "part data spec"},
}

#: The property that holds an object's id.
ID = "data_export_id"

#: What each record points at by id: (the path of its entries, the field naming the entry's own
#: object, the fields naming what stands beside that one). A rig is its first joint's, and the
#: other joints and the grabbed parts stand beside (:func:`pointed`).
OBJECTS = {
    "lightmaps": [("objects", "name", ()), ("probe.highlights.objects", "name", ())],
    "shadows": [("planes", "name", ("source", "contact"))],
    "lods": [("groups", "name", ("levels",))],
    "render_effects": [("tracks", "node", ()), ("curves", "target", ())],
}
#: What each record names and holds no id for: (path, field, kind); a curve's 'target' is a
#: material on every channel but a node's.
NAMES = {
    "materials": [("materials", "name", "material")],
    "animation": [("shots", "clip", "take")],
    "audio": [("cues", "clip", "take")],
    "render_effects": [("materials", "material", "material"), ("curves", "clip", "take"),
                       ("curves", "target", "material")],
}
NODE_CHANNELS = ("visibility", "opacity", "highlight")

#: The files each record names: (path, field). The media transport's lightmaps, shadows and
#: sounds, and the materials record's images ("embedded in an FBX under this name").
MEDIA = {
    "materials": [("images", "uri")],
    "lightmaps": [("objects", "map"), ("probe", "map"), ("probe", "environment"),
                  ("probe.highlights", "map")],
    "shadows": [("planes.horizon", "texture"), ("planes.silhouette", "texture"),
                ("planes.silhouette.atlas", "texture")],
    "audio": [("cues", "sound")],
}

#: A file's own media type by its extension (glTF's images, the guide's HDR and sound types),
#: and the pattern its leading bytes match.
TYPES = {
    ".png": ("image/png", rb"\x89PNG\r\n\x1a\n"), ".jpg": ("image/jpeg", rb"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", rb"\xff\xd8\xff"), ".webp": ("image/webp", rb"RIFF....WEBP"),
    ".ktx2": ("image/ktx2", rb"\xabKTX 20\xbb"), ".exr": ("image/x-exr", rb"\x76\x2f\x31\x01"),
    ".hdr": ("image/vnd.radiance", rb"#\?"), ".wav": ("audio/wav", rb"RIFF....WAVE"),
    ".aif": ("audio/aiff", rb"FORM....AIF[FC]"), ".aiff": ("audio/aiff", rb"FORM....AIF[FC]"),
    ".mp3": ("audio/mpeg", rb"ID3|\xff[\xe0-\xff]"), ".ogg": ("audio/ogg", rb"OggS"),
    ".m4a": ("audio/mp4", rb"....ftyp"), ".flac": ("audio/flac", rb"fLaC"),
}
MAGIC = dict(TYPES.values())
#: The 8-bit encodings an HDR map (an .exr by name) may ride as, with its extras.scale.
HDR_PICTURES = ("image/png", "image/webp", "image/ktx2")
#: A carrier's name, its namespace aside: 'data_export' alone or with the number an import adds
#: ('data_export1', 'data_export.001').
CARRIER = re.compile(r"data_export(\d+|\.\d+)?$")


def node_name(name):
    """A node's name: the last '|' segment of what names it (a '|' separates a path's nodes)."""
    return name.rsplit("|", 1)[-1]


def leaf(name):
    """A name after its last ':' (its namespace aside)."""
    return name.rsplit(":", 1)[-1]


def walk(obj, path):
    """Every value at *path* ('a.b'), each list on the way reaching its items."""
    items = [obj]
    for step in path.split(".") if path else ():
        found = []
        for item in items:
            value = item.get(step) if isinstance(item, dict) else None
            found.extend(value if isinstance(value, list) else [] if value is None else [value])
        items = found
    return items


class Delivery:
    """What a file holds for the checks: its records' raw values, nodes, materials, takes, media."""

    def __init__(self, kind):
        self.kind = kind
        self.records = {}  # key -> JSON text (bytes or str) or an object, the note's included
        self.carried = set()  # every key the scene's own carrier holds, known or not
        self.nodes = []  # (name, the index of the node above or None, the id it carries or None)
        self.materials = []
        self.takes = []
        self.media = {}  # lower-cased file name -> [{"bytes", "where", ...}]

    def take_records(self, own, modules):
        """The scene's own carrier's records, then a module's where it holds none. A carrier's
        'handoff' never describes the file; a key no reader knows is another tool's, ignored."""
        self.carried = set(own)
        for props in [own] + modules:
            for key, value in props.items():
                if key in VERSIONS[self.kind] and key != "handoff":
                    self.records.setdefault(key, value)


# --------------------------------------------------------------------------------------- FBX

SCALARS = {"Y": "<h", "C": "<?", "I": "<i", "F": "<f", "D": "<d", "L": "<q"}


def fbx_tree(data, pos, end, wide):
    """The node records from *pos* to *end*: [(name, props, children)]. Arrays (geometry,
    curves) are skipped, as no check reads them, so no zlib is needed."""
    head = "<QQQ" if wide else "<III"
    step = struct.calcsize(head)
    nodes = []
    while pos + step < end:
        end_at, count, _ = struct.unpack_from(head, data, pos)
        size = data[pos + step]
        pos += step + 1
        if end_at == 0:
            break  # the null record closing a list
        name = data[pos:pos + size].decode("ascii", "replace")
        pos += size
        props = []
        for _ in range(count):
            code = chr(data[pos])
            pos += 1
            if code in SCALARS:
                props.append(struct.unpack_from(SCALARS[code], data, pos)[0])
                pos += struct.calcsize(SCALARS[code])
            elif code in "SR":
                (length,) = struct.unpack_from("<I", data, pos)
                props.append(bytes(data[pos + 4:pos + 4 + length]))
                pos += 4 + length
            elif code in "fdlib":
                props.append(None)
                pos += 12 + struct.unpack_from("<III", data, pos)[2]
            else:
                raise ValueError("unknown FBX property type %r at byte %d" % (code, pos - 1))
        nodes.append((name, props, fbx_tree(data, pos, end_at, wide)))
        pos = end_at
    return nodes


def child_value(node, name):
    """The first property of *node*'s child *name*, or None."""
    return next((c[1][0] for c in node[2] if c[0] == name and c[1]), None)


def p70(node):
    """A node's Properties70: {name: (flags, first value)}."""
    props = next((c[2] for c in node[2] if c[0] == "Properties70"), [])
    return {p[1][0].decode("utf-8", "replace"): (p[1][3].decode("ascii", "replace"),
                                                 p[1][4] if len(p[1]) > 4 else None) for p in props}


def text(value):
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


def read_fbx(data):
    if not data.startswith(b"Kaydara FBX Binary  \x00"):
        raise ValueError("not a binary FBX")
    version = struct.unpack_from("<I", data, 23)[0]
    top = {n[0]: n for n in fbx_tree(data, 27, len(data), version >= 7500)}
    empty = ("", [], [])
    d = Delivery("fbx")
    info = next((c for c in top.get("FBXHeaderExtension", empty)[2] if c[0] == "SceneInfo"), None)
    if info and "handoff" in p70(info):
        d.records["handoff"] = p70(info)["handoff"][1]
    parent = {}
    for c in top.get("Connections", empty)[2]:
        if c[1][0] == b"OO":
            parent.setdefault(c[1][1], c[1][2])
    models = {}  # id -> (name, node), in file order
    for node in top.get("Objects", empty)[2]:
        kind, props = node[0], node[1]
        name = text(props[1].split(b"\x00\x01")[0])  # 'name\x00\x01Class'
        if kind == "Model":
            models[props[0]] = (name, node)
        elif kind == "Material":
            d.materials.append(name)
        elif kind == "AnimationStack":  # FBX's take
            d.takes.append(name)
        elif kind in ("Video", "Audio") and child_value(node, "Content"):
            # The file is the one its reference names (an object without Content references a
            # file another embeds): a Video's RelativeFilename, an Audio object's RelPath,
            # never its Filename or Path; an object whose field is empty names no file.
            if kind == "Video":
                ref = text(child_value(node, "RelativeFilename") or b"")
            else:
                ref = text(p70(node).get("RelPath", ("", None))[1] or b"")
            if ref:
                d.media.setdefault(re.split(r"[\\/]", ref)[-1].lower(), []).append(
                    {"bytes": child_value(node, "Content"), "where": "%s %s" % (kind, name)})

    def user_strings(node):  # a record is a JSON string user property ('U' flagged)
        return {k: v for k, (flags, v) in p70(node).items()
                if "U" in flags and isinstance(v, bytes)}

    order = {mid: i for i, mid in enumerate(models)}
    d.nodes = [(name, order.get(parent.get(mid)), text(p70(node).get(ID, ("", None))[1]))
               for mid, (name, node) in models.items()]
    own = [mid for mid, (name, _) in models.items()
           if node_name(name) == "data_export" and parent.get(mid) == 0]
    modules = [mid for mid, (name, _) in models.items()
               if CARRIER.match(leaf(node_name(name))) and mid not in own[:1]]
    d.take_records(user_strings(models[own[0]][1]) if own else {},
                   [user_strings(models[mid][1]) for mid in modules])
    return d


# --------------------------------------------------------------------------------------- GLB


def read_glb(data):
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2:
        raise ValueError("not a GLB 2.0")
    chunks, pos = {}, 12
    while pos + 8 <= min(length, len(data)):
        size, kind = struct.unpack_from("<II", data, pos)
        chunks.setdefault(kind, data[pos + 8:pos + 8 + size])
        pos += 8 + size
    gltf = json.loads(chunks[0x4E4F534A].decode("utf-8"))
    binary = chunks.get(0x004E4942, b"")
    d = Delivery("glb")
    note = (gltf.get("asset", {}).get("extras") or {}).get("handoff")
    if note is not None:
        d.records["handoff"] = note
    nodes = gltf.get("nodes", [])
    # The root of the hierarchy: the nodes no node parents (glTF: a scene lists root nodes, and
    # a file may state no scene), whatever scene, if any, is the default.
    above = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    roots = [i for i in range(len(nodes)) if i not in above]
    d.nodes = [(n.get("name", ""), above.get(i), (n.get("extras") or {}).get(ID))
               for i, n in enumerate(nodes)]
    # A converter's 'RootNode' stands for its children at the root of the hierarchy.
    tops = roots + [c for r in roots if nodes[r].get("name") == "RootNode"
                    for c in nodes[r].get("children", [])]
    own = sorted(i for i in tops if node_name(nodes[i].get("name", "")) == "data_export")[:1]
    modules = [i for i, n in enumerate(nodes)
               if CARRIER.match(leaf(node_name(n.get("name", "")))) and i not in own]
    d.take_records((nodes[own[0]].get("extras") or {}) if own else {},
                   [nodes[i].get("extras") or {} for i in modules])
    d.materials = [m.get("name", "") for m in gltf.get("materials", [])]
    d.takes = [a.get("name", "") for a in gltf.get("animations", [])]
    for i, view in enumerate(gltf.get("bufferViews", [])):
        if "name" in view:
            start = view.get("byteOffset", 0)
            stop = start + view.get("byteLength", 0)
            inside = view.get("buffer") == 0 and stop <= len(binary)
            d.media.setdefault(view["name"].lower(), []).append(
                {"bytes": binary[start:stop] if inside else None, "where": "bufferView %d" % i,
                 "buffer": view.get("buffer"), "extras": view.get("extras") or {}})
    return d


# ------------------------------------------------------------------------------------ checks


class Report:
    """One file's result: what was found, parsed, joined and confirmed, and every error."""

    def __init__(self, path, kind):
        self.path, self.kind = path, kind
        self.found = []  # every record key found, the note's included
        self.records = {}  # key -> version, each record that parsed
        self.joins = 0
        self.media = set()  # the file names confirmed embedded
        self.errors = []

    def error(self, check, key, message):
        self.errors.append("%s %s: %s" % (check, key, message))

    def summary(self):
        return "%s [%s]: %d records, %d joins, %d media; %d errors" % (
            os.path.basename(self.path), self.kind, len(self.records), self.joins,
            len(self.media), len(self.errors))


def read(path):
    with open(path, "rb") as fh:
        data = fh.read()
    return read_glb(data) if data[:4] == b"glTF" else read_fbx(data)


def check(path):
    d = read(path)
    r = Report(path, d.kind)
    r.found = sorted(d.records)
    parsed = parse(d, r)
    find(d, parsed, r)
    join(d, parsed, r)
    embedded(d, parsed, r)
    return r


def parse(d, r):
    parsed = {}
    for key, raw in d.records.items():
        try:
            rec = raw if isinstance(raw, dict) else json.loads(raw)
        except ValueError as e:
            r.error("PARSE", key, "not JSON (%s)" % e)
            continue
        want = VERSIONS[d.kind][key]
        if not isinstance(rec, dict) or rec.get("version") != want:
            got = rec.get("version") if isinstance(rec, dict) else type(rec).__name__
            r.error("PARSE", key, "version %r, a reader reads %d: refused" % (got, want))
            continue
        missing = sorted({"%s%s" % (p + "." if p else "", k)
                          for p, keys in REQUIRED[key].items() for item in walk(rec, p)
                          for k in keys.split() if not isinstance(item, dict) or k not in item})
        if missing:
            r.error("PARSE", key, "required keys missing: %s" % ", ".join(missing))
            continue
        parsed[key], r.records[key] = rec, want
    return parsed


def find(d, parsed, r):
    """The note lists each record the file holds, by key and the size of its JSON text."""
    if "handoff" not in d.records:
        return  # the guide: a reader takes each record it finds, whether or not a note lists it
    if "handoff" not in parsed:
        return  # PARSE said why
    listed = parsed["handoff"]["records"]
    if not isinstance(listed, dict):
        r.error("FIND", "handoff", "its 'records' is no object of sizes by key")
        return
    known = d.carried & set(VERSIONS[d.kind])  # another tool's key is not the note's to list
    for key in sorted((known | set(d.records)) - {"handoff"} - set(listed)):
        r.error("FIND", key, "rides the file, but the note does not list it")
    for key, size in sorted(listed.items()):
        raw = d.records.get(key)
        if key not in d.carried and raw is None:
            r.error("FIND", key, "the note lists it, but no carrier holds it")
        elif size is not None and isinstance(raw, (bytes, str)):
            raw = raw if isinstance(raw, bytes) else raw.encode("utf-8")
            if len(raw) != size:
                r.error("FIND", key, "its JSON text is %d bytes, the note states %d"
                        % (len(raw), size))


def line(d, node):
    """*node* and each above it, nearest first."""
    found = []
    while node is not None and node not in found:
        found.append(node)
        node = d.nodes[node][1]
    return found


def carriers(d, id, beside=None):
    """The nodes *id* is, by index: each that carries it; *beside* an entry's own node, the one
    nearest it: the one it shares the lowest node of the tree with, none where that leaves
    several."""
    found = [i for i, node in enumerate(d.nodes) if id and node[2] == id]
    if beside is None or len(found) < 2:
        return found
    own = line(d, beside)
    steps = [min((own.index(i) for i in line(d, node) if i in own), default=len(own))
             for node in found]
    near = [node for node, far in zip(found, steps) if far == min(steps)]
    return near if len(near) == 1 else []


def pointed(key, rec, r):
    """What the record *key* points at by id, each (where, the entry, the field, what stands
    beside the node that one is: more such rows)."""
    if key == "articulation":
        for rig in walk(rec, "rigs"):
            joints = [("rigs.joints", joint, "name", []) for joint in walk(rig, "joints")]
            for entry in walk(rig, "grab"):
                at = entry.get("joint")
                if isinstance(at, bool) or not isinstance(at, int) or not 0 <= at < len(joints):
                    r.error("JOIN", key, "rigs.grab.node %r rides no joint of its rig (%r)"
                            % (entry.get("node"), at))
                else:
                    joints[at][3].append(("rigs.grab", entry, "node", []))
            if joints:
                joints[0][3].extend(joints[1:])
                yield joints[0]
    for path, own, beside in OBJECTS.get(key, ()):
        for entry in walk(rec, path):
            if own != "target" or entry.get("channel") in NODE_CHANNELS:
                yield path, entry, own, [(path, entry, field, []) for field in beside]


def join_nodes(d, key, rows, r, beside=None):
    """Find what each of *rows* (:func:`pointed`) points at, then what stands beside that."""
    for path, entry, field, inner in rows:
        names, ids = entry.get(field), entry.get(field + "_id")
        for at, name in enumerate(names if isinstance(names, list) else [names]):
            if not name:
                continue  # an empty name is no node's ("an empty string when it has none")
            held = ids[at] if isinstance(ids, list) and at < len(ids) else ids
            found = carriers(d, held if isinstance(held, str) else None, beside)
            if not found:
                r.error("JOIN", key, "%s.%s %r: %s" % (
                    path, field, name, "no one node carries its id %r" % held if held else "it has no id"))
            for node in found:
                r.joins += 1
                join_nodes(d, key, inner, r, node)


def join(d, parsed, r):
    for key, rec in parsed.items():
        join_nodes(d, key, pointed(key, rec, r), r)
        for path, field, kind in NAMES.get(key, ()):
            for entry in walk(rec, path):
                name = entry.get(field)
                if name is None or (field == "target" and entry.get("channel") in NODE_CHANNELS):
                    continue
                why = "it is no name" if not isinstance(name, str) else bind(d, kind, name)
                if why:
                    r.error("JOIN", key, "%s.%s %r binds no %s (%s)" % (path, field, name, kind, why))
                else:
                    r.joins += 1


def bind(d, kind, name):
    """Why *name* binds none, or '': a take by its name ignoring case ('' the file's one take), a
    material by its exact name, else the one of its leaf; a tie none."""
    if kind == "take":
        hits = [t for t in d.takes if t.lower() == name.lower() or not name]
    elif name in d.materials:
        hits = [name]
    else:
        hits = {m for m in d.materials if leaf(m) == leaf(name)}
    return "" if len(hits) == 1 else "a tie of %d" % len(hits) if hits else "none"


def looks_like(mime, data):
    return mime in MAGIC and re.match(MAGIC[mime], data, re.S) is not None


def own_type(name):
    return TYPES.get(os.path.splitext(name)[1].lower(), (None, None))[0]


def embedded(d, parsed, r):
    for key, rec in parsed.items():
        digests = (rec.get("media") or {}) if key == "audio" else {}
        seen = set()  # a file several entries name is checked once
        for path, field in MEDIA.get(key, ()):
            for entry in walk(rec, path):
                name = entry.get(field) if isinstance(entry, dict) else None
                if name and not isinstance(name, str):
                    r.error("HASH", key, "%s.%s %r is no file name" % (path, field, name))
                    continue
                if not name or name.lower() in seen:
                    continue  # an optional file the record does not name, or one checked
                seen.add(name.lower())
                data = embedded_file(d, key, name, r)
                if data is None:
                    continue
                digest = digests.get(name)
                if digest and hashlib.sha256(data).hexdigest() != digest.lower():
                    r.error("HASH", key, "%r: its bytes' SHA-256 is not the record's 'media'"
                            % name)
                else:
                    r.media.add(name.lower())


#: Per kind, what carries a file and what is said where nothing does.
HOLDERS = {"fbx": ("objects", "not embedded (no Video or Audio Content of that file)"),
           "glb": ("views", "no view of that name")}


def embedded_file(d, key, name, r):
    """The bytes of the file *name* the delivery carries, or None, said: joined by file name,
    lower-cased, to the one object (FBX) or view (GLB) that carries it -- two that join one
    name hold neither, their bytes alike or not -- and held to its kind's checks."""
    entries = d.media.get(name.lower(), [])
    if len(entries) == 1:
        return (fbx_media if d.kind == "fbx" else glb_media)(key, name, entries[0], r)
    holders, none = HOLDERS[d.kind]
    problem = "%d %s join one name: neither holds it" % (len(entries), holders) if entries else none
    r.error("HASH", key, "%r: %s" % (name, problem))
    return None


def fbx_media(key, name, e, r):
    """An FBX embeds each file itself: a Video's or an Audio object's Content."""
    own = own_type(name)
    if own is None or looks_like(own, e["bytes"]):
        return e["bytes"]
    r.error("HASH", key, "%r: its bytes are not %s" % (name, own))
    return None


def glb_media(key, name, e, r):
    """A GLB carries each file as the buffer-0 bufferView of its name, its type stated."""
    data, mime, scale = e["bytes"], e["extras"].get("mimeType"), e["extras"].get("scale")
    own = own_type(name)
    if e["buffer"] != 0 or data is None:
        problem = "not inside buffer 0 (%s)" % e["where"]
    elif not mime or not looks_like(mime, data):
        problem = "its bytes are not its stated mimeType %r" % mime
    elif mime == own:
        problem = "the file itself, yet it states a scale" if scale is not None else None
    elif own == "image/x-exr" and mime in HDR_PICTURES:  # an HDR map as an 8-bit picture
        good = isinstance(scale, (int, float)) and math.isfinite(scale) and scale > 0
        problem = None if good else "a picture of an HDR map without a finite positive scale"
    elif own == "image/x-exr" and mime == "image/vnd.radiance":
        problem = None  # a probe written before OpenEXR, which a reader still decodes
    else:
        problem = "it states %s for a %s file" % (mime, own)
    if problem:
        r.error("HASH", key, "%r: %s" % (name, problem))
        return None
    return data


def main(argv):
    reports = [check(path) for path in argv]
    for report in reports:
        print("\n  ".join([report.summary()] + report.errors))
    return 1 if any(report.errors for report in reports) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

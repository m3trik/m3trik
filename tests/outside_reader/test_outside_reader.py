"""Any reader can use a delivery: the outside reader on every unitytk sample, FBX and GLB.

``read_delivery.py`` beside this file was written from pythontk's ``deliverable_format.md``
alone, with the standard library alone (held below). It reads each sample FBX under unitytk's
``Samples~/`` in place, and the GLB the workspace's own converter makes of it in a temp folder
(``ptk.MeshConvert.fbx_to_glb``; skipped where FBX2glTF is not installed, as nothing is
downloaded). Every record found parses and joins, every file a record names is embedded, and a
GLB carries its FBX's records but those the guide gives it no copy of. A broken copy fails the
matching check, so no check passes by finding nothing.
"""

import ast
import glob
import json
import os
import struct
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import read_delivery as reader  # noqa: E402

WORKSPACE = os.path.normpath(os.path.join(HERE, os.pardir, os.pardir, os.pardir))
SAMPLES = sorted(glob.glob(os.path.join(
    WORKSPACE, "unitytk", "com.m3trik.unitytk", "Samples~", "*", "*.fbx")))
IDS = [os.path.splitext(os.path.basename(s))[0] for s in SAMPLES]

#: The records a GLB carries no copy of. The guide: "A GLB's materials are the record's own, so
#: it carries no copy."; "A GLB carries no copy of this record: it states each group in
#: MSFT_lod on the group's LOD0 node".
GLB_NO_COPY = {"materials", "lods"}
#: The records the reader knows that no sample carries yet: a sample that gains one fails the
#: run until its entry is dropped, so the reader's rows for it are then exercised.
UNMET = {"lods"}



def sample(stem):
    return SAMPLES[IDS.index(stem)]


@pytest.fixture(scope="module")
def glb(tmp_path_factory):
    """``glb(stem)``: the sample's GLB, converted once into a temp folder."""
    ptk = pytest.importorskip("pythontk")
    if not ptk.MeshConvert.resolve_binary(required=False, auto_install=False):
        pytest.skip("FBX2glTF is not installed; this test downloads nothing")
    out, made = tmp_path_factory.mktemp("outside_reader"), {}

    def convert(stem):
        if stem not in made:
            made[stem] = str(out / (stem + ".glb"))
            ptk.MeshConvert.fbx_to_glb(sample(stem), made[stem])
        return made[stem]

    return convert


def test_there_are_samples_to_read():
    assert SAMPLES, "no sample FBX under unitytk's Samples~"


@pytest.mark.parametrize("stem", IDS)
def test_the_fbx_reads_whole(stem):
    report = reader.check(sample(stem))
    assert report.errors == [], report.summary()
    assert report.records, report.summary()


@pytest.mark.parametrize("stem", IDS)
def test_its_glb_reads_whole(stem, glb):
    report = reader.check(glb(stem))
    assert report.errors == [], report.summary()
    assert report.records, report.summary()


@pytest.mark.parametrize("stem", IDS)
def test_the_glb_carries_the_fbx_records_but_those_it_has_no_copy_of(stem, glb):
    held = set(reader.check(sample(stem)).found)
    fbx = held - GLB_NO_COPY
    got = set(reader.check(glb(stem)).found)
    assert fbx - got == set(), "the GLB lost records its FBX carries"
    # Nothing added: the Tasks sample, another producer's file with one record and no
    # note, gained a ``rendering`` record no note named until 2026-12-09.
    assert got - fbx == set(), "the GLB states records its FBX does not"


def test_every_record_the_reader_knows_is_met_by_a_sample():
    met = set().union(*(reader.check(s).found for s in SAMPLES))
    assert set(reader.VERSIONS["fbx"]) - met == UNMET


def test_a_name_binds_by_its_leaf_whatever_namespace_either_side_carries():
    """The guide: "the exact name first, else each node whose name has the record name's leaf
    (in each, the part after its last ':'), so a namespace an import drops or adds still joins."
    (A file re-referenced under another namespace bound nothing.)"""
    node = ("other:Box", ("other:Box",))
    for name in ("other:Box", "Box", "ns:Box"):
        assert reader.assign([node], [(name, None)]) == [(node, "")], name
    tie = reader.assign([node, ("b:Box", ("b:Box",))], [("ns:Box", None)])
    assert tie == [(None, "a tie of 2")], "a tie binds none"


def test_one_list_binds_as_one_assignment_so_two_entries_never_take_one_node():
    """The guide: the entries of one list "bind as one assignment ...: an entry and a node bind
    only where each is the other's unique best match" -- two entries naming one node bind one at
    most, the one whose hierarchy shares more of its path, and a tie binds neither. (The reader
    bound each entry alone, so both took the node.)"""
    a, b = ("BODY", ("A", "BODY")), ("BODY", ("B", "BODY"))
    two_on_one = reader.assign([a], [("BODY", ["OLD", "BODY"]), ("BODY", ["A", "BODY"])])
    assert two_on_one == [(None, "its node binds a better match"), (a, "")]
    assert [node for node, _ in reader.assign([a], [("BODY", []), ("BODY", [])])] == [None, None]
    crossed = reader.assign([a, b], [("BODY", ["B", "BODY"]), ("BODY", ["A", "BODY"])])
    assert crossed == [(b, ""), (a, "")], "overlapping entries each take their own"


def test_join_settles_a_list_together_and_a_name_stated_on_its_own_alone():
    """A record's 'objects' is one assignment, so its second entry on one node binds none; two
    planes' 'source' naming one node each bind it, as a name stated on its own binds alone."""
    d = reader.Delivery("glb")
    d.nodes = [("BODY", ("A", "BODY")), ("plane1", ("plane1",)), ("plane2", ("plane2",)),
               ("sun", ("sun",))]
    parsed = {
        "lightmaps": {"objects": [{"name": "BODY", "hierarchy": ["A", "BODY"]},
                                  {"name": "BODY", "hierarchy": ["OLD", "BODY"]}]},
        "shadows": {"planes": [{"name": p, "source": "sun", "contact": ""}
                               for p in ("plane1", "plane2")]},
    }
    r = reader.Report("made.glb", "glb")
    reader.join(d, parsed, r)
    assert r.errors == ["JOIN lightmaps: objects.name 'BODY' binds no node "
                        "(its node binds a better match)"], r.errors
    assert r.joins == 5


def test_a_grabbed_part_binds_under_its_joints_node():
    """The guide: a grab's `node` is "the part's node name; a runtime resolves it under its
    joint's node" -- a production assembly repeats a part name under two joints, and each grab
    binds its own; a part outside its joint's node binds none, unique in the file or not. (The
    reader bound a part by the name rule over the whole file: the repeated name tied, and a part
    under another joint bound.)"""
    d = reader.Delivery("glb")
    d.nodes = [("rig", ("rig",)), ("lid_a", ("rig", "lid_a")), ("handle", ("rig", "lid_a", "handle")),
               ("lid_b", ("rig", "lid_b")), ("ns:handle", ("rig", "lid_b", "ns:handle"))]
    joint = {"parent": None, "t": [0, 0, 0], "q": [0, 0, 0, 1], "rotate_order": "xyz",
             "anchor": {"t": [0, 0, 0], "q": [0, 0, 0, 1]}, "channels": []}
    parsed = {"articulation": {"rigs": [{
        "name": "rig", "joints": [dict(joint, name="lid_a"), dict(joint, name="lid_b")],
        "grab": [{"node": "handle", "joint": 0}, {"node": "handle", "joint": 1},
                 {"node": "lid_b", "joint": 0}, {"node": "handle", "joint": 2}]}]}}
    r = reader.Report("made.glb", "glb")
    reader.join(d, parsed, r)
    assert r.errors == [
        "JOIN articulation: rigs.grab.node 'lid_b' binds no node under joint 'lid_a' (none)",
        "JOIN articulation: rigs.grab.node 'handle' rides no joint of its rig (2)"], r.errors
    assert r.joins == 4, "two joints, and each 'handle' under its own"


def test_a_take_and_a_file_join_ignoring_case_as_str_lower_folds_a_name():
    """The guide: a name matched ignoring case is matched with "both names lower-cased as
    Python's `str.lower` and JavaScript's `toLowerCase` do" -- a dotted capital I (U+0130) is
    an i and a dot above, never a plain i, and a sharp s is no 'ss' (as `casefold` makes it)."""
    d = reader.Delivery("glb")
    d.takes = ["i̇", "i", "ss"]
    found = reader.bind(d, [], [("audio", "İ", "take", None)])
    assert found == [("i̇", "")], found
    assert reader.bind(d, [], [("audio", "ß", "take", None)]) == [(None, "none")]
    d.media = {"i̇.wav": ["view"]}
    r = reader.Report("made.glb", "glb")
    assert reader.embedded_file(d, "audio", "I.WAV", r) is None and r.errors, "a plain I is no dotted one"


def test_a_lods_records_groups_bind_as_one_assignment():
    """The guide gives each group's node one LOD group, so 'chair' takes the node and
    'props:chair', whose one node a better match took, binds none: never both on one node."""
    d = reader.Delivery("fbx")
    d.nodes = [("chair", ("chair",)), ("chair_LOD0", ("chair", "chair_LOD0"))]
    for first, second in (("chair", "props:chair"), ("props:chair", "chair")):
        parsed = {"lods": {"groups": [{"name": n, "levels": ["chair_LOD0"], "heights": [0.0]}
                                      for n in (first, second)]}}
        r = reader.Report("made.fbx", "fbx")
        reader.join(d, parsed, r)
        assert r.errors == ["JOIN lods: groups.name 'props:chair' binds no node "
                            "(its node binds a better match)"], r.errors


def write_glb(path, gltf, binary=b""):
    """*gltf* written to *path* as a GLB: its JSON chunk, then *binary* (a BIN chunk, whole)."""
    text = json.dumps(gltf).encode("utf-8")
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text + binary
    path.write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body)
    return str(path)


def test_a_glb_stating_no_scene_finds_its_carrier_at_the_root_of_its_hierarchy(tmp_path):
    """glTF: a scene lists root nodes, and a file may state no default scene, or no scene at
    all; the guide: each record rides "the node named exactly 'data_export' at the root of the
    file's hierarchy" -- a node no node parents. (The reader searched the default scene's roots
    alone: a file stating none took the scene's own carrier for a module's, and its nodes'
    paths were lost, so no hierarchy told two namesakes apart.)"""
    own = json.dumps({"version": 4, "objects": []})
    module = json.dumps({"version": 4, "objects": [], "from": "module"})
    nodes = [
        {"name": "NS:data_export", "extras": {"lightmaps": module}},
        {"name": "A", "children": [3]},
        {"name": "B", "children": [4]},
        {"name": "BODY"},
        {"name": "BODY"},
        {"name": "data_export", "extras": {"lightmaps": own}},
    ]
    for scenes in ({}, {"scenes": [{"nodes": [0, 1]}, {"nodes": [2, 5]}]}):
        gltf = dict({"asset": {"version": "2.0"}, "nodes": nodes}, **scenes)
        d = reader.read(write_glb(tmp_path / "made.glb", gltf))
        assert d.records["lightmaps"] == own, scenes
        assert d.carried == {"lightmaps"}, scenes
        assert ("BODY", ("B", "BODY")) in d.nodes, scenes


def test_two_embedded_files_of_one_name_hold_neither_in_either_kind():
    """The guide: in a GLB "two views that join one name hold neither", and in an FBX two
    objects whose files join one name hold neither -- their bytes alike or not. (The reader
    took an FBX's two copies of one file as one where their bytes were alike.)"""
    png = b"\x89PNG\r\n\x1a\n" + bytes(8)
    copies = {
        "fbx": [{"bytes": png, "where": "Video %s" % n} for n in "ab"],
        "glb": [{"bytes": png, "where": "bufferView %d" % n, "buffer": 0,
                 "extras": {"mimeType": "image/png"}} for n in (0, 1)],
    }
    for kind, entries in copies.items():
        d, r = reader.Delivery(kind), reader.Report("made." + kind, kind)
        d.media["map.png"] = entries
        assert reader.embedded_file(d, "lightmaps", "Map.PNG", r) is None, kind
        assert len(r.errors) == 1 and "neither holds it" in r.errors[0], (kind, r.errors)
        d.media["map.png"] = entries[:1]
        assert reader.embedded_file(d, "lightmaps", "Map.PNG", r) == png, kind


def fbx_bytes(nodes):
    """A binary FBX (7400) of *nodes* [(name, props, children)]: ints as 64-bit, the rest
    as strings."""
    out = bytearray(b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", 7400))

    def put(node):
        name, props, children = node
        start = len(out)
        out.extend(bytes(12) + bytes([len(name)]) + name.encode())
        begin = len(out)
        for value in props:
            if isinstance(value, int):
                out.extend(b"L" + struct.pack("<q", value))
            else:
                value = value.encode() if isinstance(value, str) else value
                out.extend(b"S" + struct.pack("<I", len(value)) + value)
        size = len(out) - begin
        for child in children:
            put(child)
        if children:
            out.extend(bytes(13))
        struct.pack_into("<III", out, start, len(out), len(props), size)

    for node in nodes:
        put(node)
    return bytes(out + bytes(13))


def test_an_embedded_file_is_named_by_the_one_field_the_guide_names_for_its_kind():
    """The guide: "The file's name is the last segment of the object's `RelativeFilename` (a
    Video) or of its `RelPath` property (an Audio)". (The reader took the first of four fields
    for either kind, so an empty RelativeFilename or RelPath fell back to Filename or Path.)"""
    def p(key, value):
        return ("P", [key, "KString", "XRefUrl", "", value], [])

    def video(oid, filename, relative):
        return ("Video", [oid, "clip\x00\x01Video", "Clip"], [
            ("Filename", [filename], []), ("RelativeFilename", [relative], []),
            ("Content", [b"bytes of %d" % oid], [])])

    def audio(oid, path, relative):
        return ("Audio", [oid, "clip\x00\x01Audio", "Clip"], [
            ("Properties70", [], [p("Path", path), p("RelPath", relative)]),
            ("Content", [b"bytes of %d" % oid], [])])

    d = reader.read_fbx(fbx_bytes([("Objects", [], [
        video(1, "C:/src/a.png", "maps\\b.png"),
        video(2, "C:/src/c.png", ""),
        audio(3, "C:/src/d.wav", "e.wav"),
        audio(4, "C:/src/f.wav", ""),
    ])]))
    assert sorted(d.media) == ["b.png", "e.wav"], sorted(d.media)
    assert d.media["e.wav"][0]["bytes"] == b"bytes of 3"


def test_a_modules_carrier_is_the_name_alone_or_with_an_imports_number():
    """The guide: "'data_export' alone or with the number an import adds ('data_export1',
    'data_export.001', 'NS:data_export', one under a group)"."""
    for name in ("data_export", "data_export1", "data_export.001"):
        assert reader.CARRIER.match(name), name
    for name in ("data_exporter", "data_export.", "data_export_1", "my_data_export"):
        assert not reader.CARRIER.match(name), name


def test_a_radiance_probe_under_its_exr_name_reads_by_the_type_its_view_states(tmp_path):
    """The guide: "The bufferView's `extras.mimeType` states its bytes", and of a probe, "a file
    written before states Radiance RGBE (`image/vnd.radiance`), which a reader still decodes" --
    under the record's name, an `.exr`; bytes that are not the type stated still fail."""
    radiance = b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 2\n" + bytes([128, 64, 32, 129]) * 2
    record = json.dumps({"version": 4, "objects": [],
                         "probe": {"map": "Room_Probe.exr", "position": [0, 1, 0], "box": None}})
    for stated, fails in (("image/vnd.radiance", False), ("image/x-exr", True)):
        gltf = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}],
                "nodes": [{"name": "data_export", "extras": {"lightmaps": record}}],
                "buffers": [{"byteLength": len(radiance)}],
                "bufferViews": [{"buffer": 0, "byteLength": len(radiance), "name": "Room_Probe.exr",
                                 "extras": {"mimeType": stated}}]}
        r = reader.check(write_glb(tmp_path / "probe.glb", gltf, struct.pack("<II", len(radiance), 0x004E4942) + radiance))
        hashed = [e for e in r.errors if e.startswith("HASH")]
        assert bool(hashed) == fails, (stated, r.errors)


def test_a_carriers_name_is_the_last_segment_of_its_path(tmp_path):
    """The guide: "A node's name is the last '|' segment of what names it", its namespace then
    aside for a module's. (The reader compared a node's whole name, so a carrier named by its
    path, 'Module|data_export', was no carrier at all.)"""
    own = json.dumps({"version": 4, "objects": []})
    module = json.dumps({"version": 4, "objects": [], "from": "module"})
    nodes = [
        {"name": "Grp|NS:data_export1", "extras": {"lightmaps": module, "shadows": module}},
        {"name": "Module|data_export", "extras": {"lightmaps": own}},
    ]
    gltf = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0, 1]}], "nodes": nodes}
    d = reader.read(write_glb(tmp_path / "made.glb", gltf))
    assert d.records["lightmaps"] == own
    assert d.records["shadows"] == module
    assert d.carried == {"lightmaps"}


def test_the_reader_imports_only_the_standard_library():
    stdlib = getattr(sys, "stdlib_module_names", None)
    if stdlib is None:
        pytest.skip("this Python lists no standard library (3.10+ does)")
    with open(reader.__file__, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module.split(".")[0] if node.level == 0 and node.module else ".")
    assert names and names <= set(stdlib), sorted(names - set(stdlib))


# ------------------------------------------------------------------------- broken copies


def record(stem, key):
    return reader.read(sample(stem)).records[key]


def media(stem, name):
    return reader.read(sample(stem)).media[name][0]["bytes"]


def zero_half(data):
    return data[: len(data) // 2] + bytes(len(data) - len(data) // 2)


#: (stem, the bytes edited, their replacement, the check that fails, a word of its error). An
#: FBX's node tree fixes every length, so each edit keeps its bytes' length.
REDS = {
    "carrier_renamed": ("Shots", lambda: b"data_export\x00\x01Model",
                        lambda: b"data_exporX\x00\x01Model", "FIND", "animation"),
    "record_json_corrupted": ("Shots", lambda: record("Shots", "animation"),
                              lambda: b"#" + record("Shots", "animation")[1:], "PARSE",
                              "animation"),
    "node_renamed": ("Lightmaps", lambda: b"Floor\x00\x01Model", lambda: b"Floox\x00\x01Model",
                     "JOIN", "'Floor'"),
    "sound_cut": ("AnimationAudio", lambda: media("AnimationAudio", "chime.wav"),
                  lambda: zero_half(media("AnimationAudio", "chime.wav")), "HASH", "SHA-256"),
    "lightmap_not_exr": ("Lightmaps", lambda: media("Lightmaps", "floor_lightmap.exr"),
                         lambda: b"\0" * 4 + media("Lightmaps", "floor_lightmap.exr")[4:],
                         "HASH", "image/x-exr"),
}


@pytest.mark.parametrize("red", sorted(REDS))
def test_a_broken_fbx_fails_the_matching_check(red, tmp_path):
    stem, old, new, check, word = REDS[red]
    data, old, new = open(sample(stem), "rb").read(), old(), new()
    assert len(old) == len(new) and data.count(old) == 1, "the edit must hit once, in place"
    broken = tmp_path / (stem + ".fbx")
    broken.write_bytes(data.replace(old, new))
    errors = reader.check(str(broken)).errors
    assert errors and all(e.startswith(check + " ") for e in errors), errors
    assert any(word in e for e in errors), errors


def _node(gltf, name):
    return next(n for n in gltf["nodes"] if n.get("name") == name)


def _renamed(name, new):
    return lambda gltf: _node(gltf, name).update(name=new)


def _corrupted(key):
    def edit(gltf):
        extras = _node(gltf, "data_export")["extras"]
        extras[key] = "#" + extras[key][1:]
    return edit


def _cut(name, by):
    def edit(gltf):
        next(v for v in gltf["bufferViews"] if v.get("name") == name)["byteLength"] -= by
    return edit


#: (stem, the edit of the GLB's JSON, the check that fails, a word of its error).
GLB_REDS = {
    "carrier_renamed": ("Shots", _renamed("data_export", "data_exporX"), "FIND", "animation"),
    "record_json_corrupted": ("Shots", _corrupted("animation"), "PARSE", "animation"),
    "node_renamed": ("Lightmaps", _renamed("Floor", "Floox"), "JOIN", "'Floor'"),
    "sound_cut": ("AnimationAudio", _cut("chime.wav", 1000), "HASH", "SHA-256"),
}


@pytest.mark.parametrize("red", sorted(GLB_REDS))
def test_a_broken_glb_fails_the_matching_check(red, glb, tmp_path):
    stem, edit, check, word = GLB_REDS[red]
    with open(glb(stem), "rb") as fh:
        data = fh.read()
    (size,) = struct.unpack_from("<I", data, 12)
    gltf = json.loads(data[20:20 + size])
    edit(gltf)
    broken = write_glb(tmp_path / (stem + ".glb"), gltf, data[20 + size:])
    errors = reader.check(broken).errors
    assert errors and all(e.startswith(check + " ") for e in errors), errors
    assert any(word in e for e in errors), errors

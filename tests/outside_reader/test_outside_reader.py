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


def test_the_reader_finds_what_an_id_is_as_every_reader_does():
    """The guide's pointing rule, on the cases every reader of ours runs: each object that carries
    an id, and beside an entry's own object the one nearest it, none where several are as near."""
    ptk = pytest.importorskip("pythontk")
    d = reader.Delivery("glb")
    for case in ptk.Conformance.cases("record_ids")["cases"]:
        d.nodes = [("", node["parent"], node["id"]) for node in case["input"]["objects"]]
        found = [reader.carriers(d, ask["id"], ask["beside"]) for ask in case["input"]["asks"]]
        assert found == case["expected"], case["name"]


def test_only_a_material_is_found_by_its_name():
    """The guide: "the exact one, else the one of its leaf (after the last ':'), a tie never
    guessed"."""
    d = reader.Delivery("glb")
    d.materials = ["other:Brick", "a:Paint", "b:Paint", "Paint2"]
    for name in ("other:Brick", "Brick", "ns:Brick", "Paint2"):
        assert reader.bind(d, "material", name) == "", name
    assert reader.bind(d, "material", "Paint") == "a tie of 2"
    assert reader.bind(d, "material", "Glass") == "none"


def test_an_entry_with_no_id_or_one_no_node_carries_is_said_and_no_name_is_searched_for():
    """The guide: "No id ...: the file does not hold the object"; "An id no object carries is said,
    with its name"; "no reader searches for it"."""
    d = reader.Delivery("glb")
    d.nodes = [("BODY", None, "aa.1"), ("LID", None, None)]
    parsed = {"lightmaps": {"objects": [{"name": "renamed", "name_id": "aa.1"}, {"name": "LID"},
                                        {"name": "BODY", "name_id": "bb.1"}]}}
    r = reader.Report("made.glb", "glb")
    reader.join(d, parsed, r)
    assert r.errors == ["JOIN lightmaps: objects.name 'LID': it has no id",
                        "JOIN lightmaps: objects.name 'BODY': no one node carries its id 'bb.1'"]
    assert r.joins == 1


def test_a_rigs_joints_and_grabbed_parts_are_those_beside_its_first_joint():
    """The guide: a rig is found "by its first joint", its "other joints, a part under its joint"
    the nearest -- so a rig brought in twice grabs its own parts, and a grab of a joint the rig
    does not have is said."""
    d = reader.Delivery("glb")
    for _ in range(2):
        top = len(d.nodes)
        d.nodes += [("rig", None, None), ("base", top, "aa.1"), ("lid", top + 1, "aa.2"),
                    ("handle", top + 2, "aa.3")]
    parsed = {"articulation": {"rigs": [{
        "name": "rig", "joints": [{"name": "base", "name_id": "aa.1"}, {"name": "lid", "name_id": "aa.2"}],
        "grab": [{"node": "handle", "node_id": "aa.3", "joint": 1}, {"node": "handle", "joint": 2}]}]}}
    r = reader.Report("made.glb", "glb")
    reader.join(d, parsed, r)
    assert r.errors == ["JOIN articulation: rigs.grab.node 'handle' rides no joint of its rig (2)"]
    assert r.joins == 6, "two rigs, each its two joints and its handle"


def test_a_take_and_a_file_join_ignoring_case_as_str_lower_folds_a_name():
    """The guide: a name matched ignoring case is matched with "both names lower-cased as
    Python's `str.lower` and JavaScript's `toLowerCase` do" -- a dotted capital I (U+0130) is
    an i and a dot above, never a plain i, and a sharp s is no 'ss' (as `casefold` makes it)."""
    d = reader.Delivery("glb")
    d.takes = ["i̇", "i", "ss"]
    assert reader.bind(d, "take", "İ") == ""
    assert reader.bind(d, "take", "ß") == "none"
    d.media = {"i̇.wav": ["view"]}
    r = reader.Report("made.glb", "glb")
    assert reader.embedded_file(d, "audio", "I.WAV", r) is None and r.errors, "a plain I is no dotted one"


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
    alone: a file stating none took the scene's own carrier for a module's.)"""
    own = json.dumps({"version": 5, "objects": []})
    module = json.dumps({"version": 5, "objects": [], "from": "module"})
    nodes = [
        {"name": "NS:data_export", "extras": {"lightmaps": module}},
        {"name": "A", "children": [3]},
        {"name": "B", "children": [4]},
        {"name": "BODY"},
        {"name": "BODY", "extras": {"data_export_id": "aa.1"}},
        {"name": "data_export", "extras": {"lightmaps": own}},
    ]
    for scenes in ({}, {"scenes": [{"nodes": [0, 1]}, {"nodes": [2, 5]}]}):
        gltf = dict({"asset": {"version": "2.0"}, "nodes": nodes}, **scenes)
        d = reader.read(write_glb(tmp_path / "made.glb", gltf))
        assert d.records["lightmaps"] == own, scenes
        assert d.carried == {"lightmaps"}, scenes
        assert ("BODY", 2, "aa.1") in d.nodes, scenes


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
    record = json.dumps({"version": 5, "objects": [],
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
    own = json.dumps({"version": 5, "objects": []})
    module = json.dumps({"version": 5, "objects": [], "from": "module"})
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


def _id(stem, name):
    return next(id for node, _, id in reader.read(sample(stem)).nodes if node == name).encode()


def _held(id):
    """The property holding *id*, as an FBX writes a string: its length, then its text."""
    return struct.pack("<I", len(id)) + id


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
    "id_changed": ("Lightmaps", lambda: _held(_id("Lightmaps", "Floor")),
                   lambda: _held(b"x" + _id("Lightmaps", "Floor")[1:]), "JOIN", "'Floor'"),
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
    "id_lost": ("Lightmaps", lambda gltf: _node(gltf, "Floor")["extras"].pop("data_export_id"),
                "JOIN", "'Floor'"),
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

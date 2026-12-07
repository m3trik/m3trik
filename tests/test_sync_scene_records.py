#!/usr/bin/python
# coding=utf-8
"""Tests for sync_scene_records.py -- what derives from ``ptk.SceneRecords``.

The declaration is pythontk's; the owner doc's records table and unitytk's
importer channel list are derived from it. These tests pin that the doc region
exists and is current, that the Unity channels match the records declared for
Unity and each declares the shape its generated reader reads (the same checks
as ``--check``), and that the splice refuses a doc
without its markers instead of guessing where the table goes.
"""

import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import sync_scene_records as s  # noqa: E402


class TestSceneRecordsDerivedSurfaces(unittest.TestCase):
    def test_the_doc_region_is_current(self):
        text = s.DOC.read_text(encoding="utf-8")
        self.assertEqual(
            s.splice(text, s.render_table()),
            text,
            "stale records table -- run m3trik/scripts/sync_scene_records.py",
        )

    def test_every_record_has_a_row(self):
        table = s.render_table()
        for spec in s._records().all():
            self.assertIn(f"`{spec.key}`", table, spec.key)

    def test_unity_reads_exactly_the_records_declared_for_it(self):
        self.assertEqual(
            s.unity_mismatch(), {"undeclared": [], "unread": [], "shapeless": []}
        )

    def test_the_lighting_policy_is_unitys_by_the_same_names(self):
        """The rendering policy's sections, settings and defaults reach C# beside the
        ``rendering`` record's reader, so a Unity reader names a setting the one way
        pythontk does. Added: 2026-11-22"""
        path = s.rendering_cs()
        self.assertIsNotNone(path, "Unity reads the rendering record")
        self.assertEqual(path.name, "RenderingPolicy.g.cs")
        text = s.render_rendering_cs()
        self.assertIn('public const string Section = "renderer";', text)
        self.assertIn('public const string ToneMapping = "toneMapping";', text)
        self.assertIn('public const string ToneMappingDefault = "ACESFilmic";', text)
        self.assertIn("public const float ToneMappingExposureDefault = 1.0f;", text)
        self.assertEqual(path.read_text(encoding="utf-8").replace("\r\n", "\n"), dict(s.cs_targets())[path], "the file is current")

    def test_every_rendering_setting_gets_its_default_or_the_render_fails(self):
        """A setting whose value has no C# form fails the render by name; a
        list of numbers (the key light's color and position) gets its default
        as the rest do, and a string is escaped. (A list was skipped without a
        word: ``keyLight.color`` had its name and no default.) Fixed: 2026-11-23"""
        text = s.render_rendering_cs()
        readonly = "public static readonly System.Collections.Generic.IReadOnlyList<float>"
        self.assertIn(f"{readonly} ColorDefault = new float[] {{ 1.0f, 1.0f, 1.0f }};", text)
        self.assertIn(f"{readonly} PositionDefault = new float[] {{ 3.0f, 6.0f, 4.0f }};", text)

        text = s.render_rendering_cs({"look": {"on": True, "path": 'a "b" \\c\n'}})
        self.assertIn("public const bool OnDefault = true;", text)
        self.assertIn('public const string PathDefault = "a \\"b\\" \\\\c\\n";', text)
        for value in (None, {"nested": 1}, [1, "a"], float("inf")):
            with self.subTest(value=value):
                with self.assertRaisesRegex((TypeError, ValueError), r"look\.odd"):
                    s.render_rendering_cs({"look": {"odd": value}})
        with self.assertRaisesRegex(ValueError, "tone-mapping"):
            s.render_rendering_cs({"look": {"tone-mapping": 1.0}})
        with self.assertRaisesRegex(ValueError, r"look\.section: its C# name 'Section' is taken"):
            s.render_rendering_cs({"look": {"section": 1.0}})

    def test_a_csharp_literal_is_written_exactly(self):
        """``cs_float``: repr's shortest form, never a value C# cannot hold;
        ``cs_string``: quoted, every escape C# needs. Added: 2026-11-23"""
        self.assertEqual(s.cs_float(1), "1.0f")
        self.assertEqual(s.cs_float(2.86), "2.86f", "not 2.8599...")
        self.assertEqual(s.cs_float(1e-05), "1e-05f")
        self.assertEqual(s.cs_float(1e20), "1e+20f")
        for value in (float("inf"), float("-inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                s.cs_float(value)
        self.assertEqual(s.cs_float(-3.4e38), "-3.4e+38f", "float.MinValue's side of the range")
        self.assertEqual(s.cs_string("ACESFilmic"), '"ACESFilmic"')

    def test_a_number_beyond_a_floats_range_has_no_csharp_literal(self):
        """``1e300`` was written ``1e+300f``, which C# refuses to compile
        (CS0594: the constant is outside a float's range). Fixed: 2026-11-26"""
        for value in (1e300, -1e39, 3.5e38):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, r"no C# float literal .*float's range"):
                s.cs_float(value)

    def test_a_scalar_is_one_csharp_constant_of_its_type(self):
        """``cs_scalar``: the one place a string, a bool and a number are spelled
        as a C# constant (a bool is no number). Added: 2026-11-26"""
        self.assertEqual(s.cs_scalar('a"'), ("string", '"a\\""'))
        self.assertEqual(s.cs_scalar(True), ("bool", "true"))
        self.assertEqual(s.cs_scalar(2), ("float", "2.0f"))
        for value in (None, [1.0], (1.0, 2.0), {"a": 1}):
            with self.subTest(value=value):
                self.assertIsNone(s.cs_scalar(value))
        self.assertTrue(s.is_number(1.5) and s.is_number(3))
        self.assertFalse(s.is_number(True) or s.is_number("1"))
        self.assertEqual(s.cs_string('a\\b"c\td\x01 '), '"a\\\\b\\"c\\td\\u0001\\u2028"')

    def test_a_unity_record_without_a_shape_is_reported(self):
        """A record Unity reads declares its shape: its importer reads it
        through the generated type, and the one version it reads is that
        type's (``<Shape>.CurrentVersion``). One declaring none is said under
        ``shapeless`` -- whatever else is out of step, which the test above
        reports. Added: 2026-10-20"""
        shadows = s._records().SHADOWS.key
        stripped = [
            SimpleNamespace(
                key=spec.key,
                consumers=spec.consumers,
                shape=None if spec.key == shadows else spec.shape,
            )
            for spec in s._records().deliverable()
        ]
        before = s.unity_mismatch()["shapeless"]
        after = s.unity_mismatch(SimpleNamespace(deliverable=lambda: stripped))
        self.assertEqual(
            [key for key in after["shapeless"] if key not in before], [shadows]
        )

    def test_a_channel_line_spells_its_key_once(self):
        """A carrier key's one spelling in unitytk is its ``UnitytkRecords``
        constant; the line's comment names only the importer that reads it.
        Added: 2026-10-20"""
        line = 'public const string Shadows = "shadows";  // channel → ShadowPlaneImporter'
        found = s._UNITY_CHANNEL.search(line)
        self.assertEqual(
            (found["key"], found["reader"]), ("shadows", "ShadowPlaneImporter")
        )
        unread = s._UNITY_CHANNEL.search('public const string Handoff = "handoff";')
        self.assertIsNone(unread, "a constant with no channel comment is no channel")

    def test_the_two_dcc_producer_tables_agree_modulo_the_ledger(self):
        self.assertEqual(s.producer_parity(), [])

    def test_every_producer_names_a_declared_record(self):
        from pythontk import RecordSpec

        declared = {
            name
            for name, value in vars(s._records()).items()
            if isinstance(value, RecordSpec)
        }
        for dcc, path in s.FBX_UTILS.items():
            registered = s.registered_producer_specs(s.HOSTS[dcc])
            for spec in s.producer_specs(path) | registered:
                self.assertIn(spec, declared, f"{dcc}: {spec}")

    def test_a_producer_registered_as_an_entry_point_counts_for_its_host(self):
        """A tool outside the libraries registers its producer in its own
        pyproject.toml (SceneRecords.HOOK_GROUP); read as TOML, nothing
        imported, and an undeclared key comes back as itself."""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            project = Path(td) / "pyproject.toml"
            project.write_text(
                '[project.entry-points."m3trik.scene_records"]\n'
                '"maya.producer.lightmaps" = "tentacle.lm.maya:LightmapRecords.export_record"\n'
                '"blender.producer.lightmaps" = "tentacle.lm.blender:LightmapRecords.export_record"\n'
                '"maya.owner.shot_store" = "tentacle.shots.maya:ShotStore"\n'
                '"maya.producer.no_such" = "tentacle.x:X.export_record"\n',
                encoding="utf-8",
            )
            self.assertEqual(
                s.registered_producer_specs("maya", projects=(project,)),
                {"LIGHTMAPS", "no_such"},
            )
            self.assertEqual(
                s.registered_producer_specs("blender", projects=(project,)), {"LIGHTMAPS"}
            )

    def test_splice_refuses_a_doc_without_its_markers(self):
        with self.assertRaises(ValueError):
            s.splice("# no markers here\n", "| table |")

    def test_splice_is_idempotent(self):
        text = f"head\n{s.BEGIN}\nold\n{s.END}\ntail\n"
        once = s.splice(text, "new")
        self.assertEqual(s.splice(once, "new"), once)
        self.assertIn("head", once)
        self.assertIn("tail", once)


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


class TestGeneratedTypes(unittest.TestCase):
    """What the other languages read is generated from the declaration and
    held to it (the same checks as ``--check``)."""

    def test_the_web_records_module_is_current(self):
        self.assertEqual(
            _text(s.WEB_RECORDS),
            s.render_records_js(),
            "stale kernel/records.js -- run m3trik/scripts/sync_scene_records.py",
        )

    def test_every_glb_block_is_in_it(self):
        """Each record a GLB carries as it stands (``RecordSpec.glb_verbatim``)
        under its key, at the record's version, the one the page reads, with
        the release that writes it (``RecordSpec.since``, named to a file of a
        past one), every one in ``RECORDS``; and the note version a GLB written
        before states its lighting in (``RELEASED_LIGHTING``). The note
        describes and the page acts on none of it, so it is no block here.
        Added: 2026-10-20"""
        records, handoff = s._records(), s._handoff()
        names = s._spec_names(records)
        text = s.render_records_js()
        blocks = [
            (names[id(spec)], spec.key, spec.version, spec.since)
            for spec in records.glb_records()
        ]
        for name, key, version, since in blocks:
            with self.subTest(block=key):
                self.assertIn(
                    f"export const {name} = Object.freeze({{ key: '{key}', "
                    f"version: {version}, since: '{since}' }});",
                    text,
                )
        self.assertIn(
            "export const RECORDS = Object.freeze(["
            + ", ".join(name for name, *_ in blocks)
            + "]);",
            text,
        )
        self.assertIn(
            f"export const RELEASED_LIGHTING = Object.freeze({{ key: '{handoff.KEY}', "
            f"version: {handoff.RELEASED_LIGHTING}, since: '' }});",
            text,
        )
        self.assertNotIn("export const HANDOFF", text)
        self.assertNotIn("export const BLOCKS", text)
        self.assertNotIn("webKey", text)

    def test_the_retired_block_keys_are_in_it(self):
        """The root-extras keys a GLB written before the current blocks
        carries (``SceneRecords.RETIRED_BLOCKS``: the ``*_web`` blocks, the
        ``scene_sidecar`` envelope) are exported as ``RETIRED_BLOCK_KEYS``,
        so the viewer names a file holding one stale instead of loading it
        unlit and unrigged without a word. None is a current block's key.
        Added: 2026-10-24"""
        records, handoff = s._records(), s._handoff()
        retired = records.RETIRED_BLOCKS
        self.assertTrue(
            {"lightmap_web", "shadow_web", "animation_web", "articulation_web",
             "scene_sidecar"} <= set(retired)
        )
        current = {spec.key for spec in records.glb_records()} | {handoff.KEY}
        self.assertFalse(current & set(retired), "a retired key is current")
        self.assertIn(
            "export const RETIRED_BLOCK_KEYS = Object.freeze(["
            + ", ".join(f"'{key}'" for key in retired)
            + "]);",
            s.render_records_js(),
        )

    def test_only_what_unity_reads_is_generated_for_it(self):
        """Every C# file the script writes is a record type an importer's channel
        line names, the map absent values beside their reader, or the lighting
        policy beside the ``rendering`` record's reader (a contract two features
        read, Looks and Lightmaps); nothing else gets one, the note's type
        least: no tool in Unity acts on the note.
        Added: 2026-11-07"""
        names = {path.name for path, _ in s.cs_targets()}
        self.assertNotIn("HandoffBlock.g.cs", names)
        self.assertIn("RenderingRecord.g.cs", names)
        self.assertEqual(s.rendering_cs().parent, s.unity_reader("RenderingRecord").parent)
        self.assertIn("MapAbsence.g.cs", names)
        self.assertEqual(s.absence_cs().parent, s.unity_file("GltfSurfaces.cs").parent)
        self.assertIn("UnitytkRecords.g.cs", names)
        self.assertEqual(s.since_cs().parent, s.unity_settings().parent)

    def test_unity_names_the_release_that_writes_each_record_it_reads(self):
        """A past version's refusal names the release whose writer writes the
        version Unity reads (rule 6 of the scene data design): each record
        Unity reads that declares one (``RecordSpec.since``) answers it from
        ``UnitytkRecords.Since``, and no other record does.
        Added: 2026-12-05"""
        text = s.render_since_cs()
        unity = [
            spec
            for spec in s._records().deliverable()
            if s.UNITY_READER in spec.consumers
        ]
        self.assertTrue(any(spec.since for spec in unity), "no record Unity reads names its release")
        for spec in unity:
            with self.subTest(record=spec.key):
                line = f'case "{spec.key}": return "{spec.since}";'
                if spec.since:
                    self.assertIn(line, text)
                else:
                    self.assertNotIn(f'case "{spec.key}":', text)
        self.assertIn("default: return null;", text)

    def test_unity_reads_a_glbs_embedded_files_by_the_keys_the_registry_declares(self):
        """Added: 2026-12-07"""
        text = s.render_since_cs()
        media = s._records().GLB_MEDIA
        self.assertIn(f'GlbMediaType = "{media.mime_type}";', text)
        self.assertIn(f'GlbScale = "{media.scale}";', text)

    def test_the_csharp_record_types_are_current(self):
        targets = s.record_cs_targets()
        self.assertTrue(targets, "no record declares a shape Unity reads")
        for spec, shape, path in targets:
            with self.subTest(record=spec.key):
                self.assertEqual(_text(path), s.render_record_cs(spec, shape, namespace=s.cs_namespace(path)))
                meta = path.with_name(path.name + ".meta")
                self.assertEqual(_text(meta), s.record_cs_meta(spec))

    def test_a_record_type_sits_in_the_namespace_of_its_hand_written_half(self):
        """A partial class's halves share one namespace: the generated half takes
        the one its hand-written reader declares (a new contract's, in its
        assembly's namespace), and stays global where that half is (the record
        types made before namespaces), the lighting policy with its record.
        Added: 2026-11-24"""
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            generated = Path(folder) / "ThingRecord.g.cs"
            self.assertIsNone(s.cs_namespace(generated), "no hand-written half: global")
            half = Path(folder) / "ThingRecord.cs"
            half.write_text("// a header\nusing System;\n\npublic static partial class ThingRecord\n{\n}\n", encoding="utf-8")
            self.assertIsNone(s.cs_namespace(generated), "a half in the global namespace")
            half.write_text("using System;\n\nnamespace M3trik.Unitytk.Contracts\n{\n}\n", encoding="utf-8")
            self.assertEqual(s.cs_namespace(generated), "M3trik.Unitytk.Contracts")
        rendering = s.unity_reader("RenderingRecord").with_name("RenderingRecord.g.cs")
        self.assertEqual(s.cs_namespace(rendering), "M3trik.Unitytk.Contracts")
        texts = dict(s.cs_targets())
        for name in ("RenderingRecord.g.cs", "RenderingPolicy.g.cs"):
            with self.subTest(file=name):
                text = next(t for p, t in texts.items() if p.name == name)
                self.assertIn("\nnamespace M3trik.Unitytk.Contracts\n{\n", text)
        material = next(t for p, t in texts.items() if p.name == "MaterialRecord.g.cs")
        self.assertNotIn("\nnamespace ", material, "an older record type stays global")

    def test_a_record_type_states_its_version_first(self):
        """Each generated record type states the version a reader reads -- its
        record's declared one -- before its shape, so no importer spells it.
        Added: 2026-10-20"""
        records = s._records()
        for spec in records.deliverable():
            shape = records.shape(spec)
            if shape is None:
                continue
            with self.subTest(record=spec.key):
                text = s.render_record_cs(spec, shape)
                body = text.split(f"public static partial class {shape.__name__}", 1)
                members = [
                    line.strip()
                    for line in body[1].splitlines()
                    if line.strip().startswith("public ")
                ]
                self.assertRegex(
                    members[0], rf"^public const int \w*Version = {spec.version};$"
                )

    def test_a_record_types_read_refuses_what_its_shape_refuses(self):
        """A generated ``Read`` throws ``FormatException`` where the declared
        shape refuses: a required key absent (``Wire.Require``), a nested
        value or a list item that is no object (``Wire.Obj`` / ``Wire.Objs``),
        a value outside its choices (``Wire.Choice``). Added: 2026-10-20"""
        for helper in ("Require", "Obj", "Objs", "Choice"):
            with self.subTest(helper=helper):
                body = re.search(
                    rf"public static [^\n]*\b{helper}\b[^\n]*\n(.*?)\n    }}",
                    s.CS_WIRE,
                    re.S,
                )
                self.assertIsNotNone(body, f"no Wire.{helper}")
                self.assertIn("throw new FormatException", body.group(1))
        self.assertNotIn(" Items(", s.CS_WIRE, "a list's items read by their spec")
        records = s._records()
        rendered = {
            spec.key: s.render_record_cs(spec, records.shape(spec))
            for spec in (records.RENDERING, records.MATERIALS, records.SHOTS)
        }
        for key, line in (
            (records.RENDERING.key, 'Wire.Require(o, "Payload", "version");'),
            (
                records.RENDERING.key,
                'Wire.NotNull(o, "Payload", "version", "renderer", "environment", '
                '"keyLight", "lightmappedMaterials");',
            ),
            (records.SHOTS.key, 'shots = Wire.Objs(o, "shots", Shot.Read),'),
            (
                records.MATERIALS.key,
                'Wire.Choice(o, "alphaMode", "OPAQUE", "MASK", "BLEND");',
            ),
            (
                records.MATERIALS.key,
                'Wire.Choice(o, "magFilter", "9728", "9729");',
            ),
        ):
            with self.subTest(record=key, line=line):
                self.assertIn(line, rendered[key])

    def test_a_value_of_another_kind_is_refused_not_read_as_null(self):
        """A present, non-null array or free object of another kind throws
        ``FormatException`` (``Wire.Elements`` under ``Nums`` / ``Strs`` /
        ``Objs``, ``Wire.Dict``) -- it read as null past ``Require`` and
        ``NotNull``, and the importer then crashed on it (``"shots": {}``: a
        NullReferenceException out of ``OnPostprocessModel``). A tuple of
        another length is refused (pythontk's validate: "expected N items"),
        and so is an integer past an int's range, which read wrapped
        (``1e12`` as 0). Added: 2026-10-24"""
        def body(helper):
            found = re.search(
                rf"public static [^\n]*\b{helper}(?:<T>)?\(.*?\n    \{{\n(.*?)\n    \}}\n",
                s.CS_WIRE,
                re.S,
            )
            self.assertIsNotNone(found, f"no Wire.{helper}")
            return found.group(1)

        elements = body("Elements")
        self.assertIn("is not an array", elements)
        self.assertIn("list.Count != length", elements)
        self.assertIn("is not an object", body("Dict"))
        self.assertIn("int.MaxValue", body("Int"))
        for helper in ("Nums", "Strs", "Objs"):
            with self.subTest(helper=helper):
                self.assertIn("Elements(o, key, length)", body(helper))
                self.assertNotIn("is IList<object> list)) return null", body(helper))

        records = s._records()
        for spec, line in (
            (records.SHOTS, 'shots = Wire.Objs(o, "shots", Shot.Read),'),
            (records.LIGHTMAPS, 'scaleOffset = Wire.Nums(o, "scaleOffset", 4),'),
            (records.LIGHTMAPS, 'hierarchy = Wire.Strs(o, "hierarchy"),'),
            (records.SHADOWS, 'bounds = Wire.Nums(o, "bounds", 4),'),
            (records.RENDERING, 'renderer = Wire.Dict(o, "renderer"),'),
        ):
            with self.subTest(record=spec.key, line=line):
                self.assertIn(line, s.render_record_cs(spec, records.shape(spec)))
        for spec, shape, _path in s.record_cs_targets():
            with self.subTest(record=spec.key):
                self.assertNotRegex(
                    s.render_record_cs(spec, shape),
                    r"= Wire\.Get\([^\n]*\) as ",
                    "a member read unchecked through a cast",
                )

    def test_every_array_and_free_object_shape_reads_checked(self):
        """``_cs_member`` over the shapes no current record declares: a mixed
        tuple reads through ``Wire.Elements`` with its length, a string tuple
        through ``Wire.Strs`` with its, a free object with free values through
        ``Wire.Dict`` alone, and one whose values are objects through
        ``Wire.Dict`` holding each value to an object. Added: 2026-10-24"""
        cases = (
            (
                {"type": "array", "prefixItems": [{"type": "string"}, {"type": "number"}]},
                ("IList<object>", 'Wire.Elements(o, "k", 2)'),
            ),
            (
                {"type": "array", "prefixItems": [{"type": "string"}] * 2},
                ("List<string>", 'Wire.Strs(o, "k", 2)'),
            ),
            (
                {"type": "array", "items": {"type": "number"}},
                ("double[]", 'Wire.Nums(o, "k")'),
            ),
            (
                {"type": "object", "additionalProperties": {"type": "number"}},
                ("IDictionary<string, object>", 'Wire.Dict(o, "k")'),
            ),
            (
                {"type": "object", "additionalProperties": {"type": "object"}},
                ("IDictionary<string, object>", 'Wire.Dict(o, "k", objectValues: true)'),
            ),
            (
                {"anyOf": [{"type": "object"}, {"type": "null"}]},
                ("IDictionary<string, object>", 'Wire.Dict(o, "k")'),
            ),
        )
        for node, expected in cases:
            with self.subTest(node=node):
                self.assertEqual(s._cs_member("k", node, "TestRecord"), expected)

    def test_the_deliverable_format_reference_is_current(self):
        """``DELIVERABLE_FORMAT.md`` is generated whole from the declarations
        (the same check as ``--check``): a row and a section per record, each
        at the version every file states it in, where it states it: the note at
        each format's head, every other record on ``data_export``.
        Added: 2026-10-20"""
        text = s.render_format_md()
        note = s._records().HANDOFF
        for spec in s._records().deliverable():
            with self.subTest(record=spec.key):
                self.assertIn(f"\n## {spec.key}\n", text)
                if spec is note:
                    self.assertIn(f"header `SceneInfo.{spec.key}` v{spec.version}", text)
                    self.assertIn(f"### In the GLB: `asset.extras.{spec.key}`, version {spec.version}", text)
                    continue
                self.assertIn(f"`data_export.{spec.key}` v{spec.version}", text)
                if spec.glb_verbatim:
                    self.assertIn(
                        f"### In the GLB: `data_export.{spec.key}`, version {spec.version}", text
                    )
        self.assertEqual(
            _text(s.FORMAT_MD),
            text,
            "stale DELIVERABLE_FORMAT.md -- run m3trik/scripts/sync_scene_records.py",
        )

    def test_a_record_types_guid_is_its_records_alone(self):
        records = s._records()
        a = s.record_cs_meta(records.ARTICULATION)
        self.assertEqual(a, s.record_cs_meta(records.ARTICULATION))
        self.assertNotEqual(a, s.record_cs_meta(records.SHADOWS))

    def test_jsdoc_types_of_the_schema_shapes(self):
        number_or_null = {"anyOf": [{"type": "number"}, {"type": "null"}]}
        self.assertEqual(s.jsdoc_type(number_or_null), "number|null")
        self.assertEqual(
            s.jsdoc_type({"type": "array", "prefixItems": [{"type": "number"}] * 3}),
            "[number, number, number]",
        )
        self.assertEqual(
            s.jsdoc_type({"type": "string", "enum": ["a", "b"]}), "'a'|'b'"
        )
        self.assertEqual(
            s.jsdoc_type({"type": "array", "items": {"$ref": "#/$defs/Joint"}}),
            "Joint[]",
        )

    def test_a_csharp_class_drops_its_family_prefix(self):
        self.assertEqual(
            s._cs_name("ArticulationRecord", "ArticulationRecord"), "Payload"
        )
        self.assertEqual(s._cs_name("ArticulationJoint", "ArticulationRecord"), "Joint")
        self.assertEqual(s._cs_name("Other", "ArticulationRecord"), "Other")


class TestPublishedContract(unittest.TestCase):
    """The contract a reader in any language is handed: one JSON Schema
    document, and each reader's generated types holding its own fields alone.
    Added: 2026-11-04"""

    def test_the_published_schema_is_current(self):
        self.assertEqual(_text(s.SCHEMA_JSON), s.render_schema_json())

    def test_unitys_types_leave_out_an_extension_only_the_glb_reads(self):
        from dataclasses import dataclass
        from typing import Optional

        from pythontk.core_utils.schema_spec import SchemaSpec

        @dataclass
        class Extended(SchemaSpec):
            """A payload with a field only the GLB reads."""

            TYPED = True
            version: int = SchemaSpec.spec_field(help="Its version.", required=True)
            name: str = SchemaSpec.spec_field(help="Its node.", required=True)
            silhouette: Optional[str] = SchemaSpec.spec_field(
                help="The viewer's map.", readers=("glb",)
            )

        text = s.render_record_cs(s._records().SHADOWS, Extended)
        self.assertIn("name", text)
        self.assertNotIn("silhouette", text)

    def test_the_viewers_types_hold_its_own_extensions_and_leave_out_unitys(self):
        from dataclasses import dataclass
        from typing import Optional

        from pythontk.core_utils.schema_spec import SchemaSpec

        @dataclass
        class Viewed(SchemaSpec):
            """A block with one field for each reader."""

            TYPED = True
            version: int = SchemaSpec.spec_field(help="Its version.", required=True)
            silhouette: Optional[str] = SchemaSpec.spec_field(
                help="The viewer's map.", readers=("glb",)
            )
            bindingOnly: Optional[str] = SchemaSpec.spec_field(
                help="Unity's alone.", readers=("unity",)
            )

        from unittest import mock

        records = s._records()
        real = records.shape.__func__

        def shape(cls, item):
            if cls.resolve(item).key == records.SHADOWS.key:
                return Viewed
            return real(cls, item)

        with mock.patch.object(records, "shape", classmethod(shape)):
            text = s.render_records_js(records)
        self.assertIn("silhouette", text)
        self.assertNotIn("bindingOnly", text)

    def test_the_format_reference_states_the_frame_and_the_transport(self):
        text = s.render_format_md()
        self.assertIn("**One frame.**", text)
        self.assertIn("**One transport.**", text)
        self.assertIn("**Extensions name their readers.**", text)

    def test_the_format_reference_states_the_rule_and_each_fact_by_container(self):
        """The scene data design's rule and its end-state table open the
        reference: each fact in its standard's terms, each container in its own
        native form, a USD column from the declarations. Added: 2026-12-05"""
        text = s.render_format_md()
        self.assertIn("\n## The rule\n", text)
        self.assertIn("\n## Each fact, by container\n", text)
        self.assertIn("| Fact | Our statement | FBX | GLB | USD |", text)
        self.assertIn("UsdLightPass", text)
        self.assertIn("metersPerUnit", text)
        self.assertIn("light_readers.json", text)  # the readers measured, by name

    def test_each_records_row_says_what_a_usd_carries_and_whether_it_is_in_the_frame(self):
        """Every deliverable's row has its USD cell -- the record's attribute
        on the prim ``data_export`` (the note: the root layer's
        ``customLayerData``), then what states the fact in USD's own terms
        (``RecordSpec.usd``) -- and its frame cell (``in_frame``; what
        departs, ``outside_frame``, until its next version). Added: 2026-12-05"""
        text = s.render_format_md()
        self.assertIn("| Record | In the FBX | In the GLB | In the USD | Frame | Read by | Holds |", text)
        self.assertNotIn("a USD carries none", text)
        self.assertNotIn("not carried", text)
        for spec in s._records().deliverable():
            with self.subTest(record=spec.key):
                row = next(line for line in text.splitlines() if line.startswith(f"| [`{spec.key}`]"))
                held = (
                    f"root layer `customLayerData.{spec.key}` v{spec.version}"
                    if spec is s._records().HANDOFF
                    else f"`data_export.userProperties:{spec.key}` v{spec.version}"
                )
                self.assertIn(f"| {held}; {spec.usd} |" if spec.usd else f"| {held} |", row)
                if spec.outside_frame:
                    self.assertIn(spec.outside_frame, row)
                    self.assertIn(f"v{spec.version + 1}", row)

    def test_the_format_reference_states_the_glb_media_transport(self):
        """Every file a record a GLB carries itself names rides that GLB as
        the bufferView of its name (``SceneRecords.GLB_MEDIA``): the reference
        states the rule once, as the declaration words it. Added: 2026-11-07"""
        records = s._records()
        self.assertIn(
            f"- **One media transport.** {records.GLB_MEDIA.text}.",
            s.render_format_md(),
        )


if __name__ == "__main__":
    unittest.main()

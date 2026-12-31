#!/usr/bin/python
# coding=utf-8
"""Tests for sync_unity_samples.py -- unitytk's samples, exported from their recipes.

The script's logic runs here with stand-ins (a recipe folder, an export, a
description): the package.json writer, the semantic comparison, the meta
kept once made, and the refusal to report green without Maya. The committed
Shots sample is read for real (no Maya needed to read an FBX); one real run
exports it in an owned mayapy where Maya is installed.
"""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import sync_unity_samples as s  # noqa: E402

#: A .meta holding a GUID and nothing else.
BARE_META = "fileFormatVersion: 2\nguid: abc\n"

PACKAGE = '{\n  "name": "com.example.pkg",\n  "version": "1.0.0",\n  "author": {\n    "name": "x"\n  }\n}\n'


def _recipe(name, description="what it shows"):
    return SimpleNamespace(NAME=name, DESCRIPTION=description, build=lambda out: [])


def _run(argv):
    """``main(argv)``'s exit code and printed lines."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = s.main(argv)
    return code, out.getvalue()


class TestPackageJson(unittest.TestCase):
    """Added: 2026-11-05"""

    def test_the_samples_follow_the_recipes_and_every_other_key_keeps_its_place(self):
        entries = s.sample_entries([_recipe("Shots"), _recipe("Audio", "cues")])
        text = s.render_package_json(PACKAGE, entries)
        data = json.loads(text)
        self.assertEqual(list(data), ["name", "version", "author", "samples"])
        self.assertEqual(
            data["samples"],
            [
                {"displayName": "Shots", "description": "what it shows", "path": "Samples~/Shots"},
                {"displayName": "Audio", "description": "cues", "path": "Samples~/Audio"},
            ],
        )
        self.assertTrue(text.endswith("}\n"))
        again = s.render_package_json(text, entries)
        self.assertEqual(again, text, "idempotent")
        self.assertNotIn("samples", json.loads(s.render_package_json(text, [])), "no recipe, no entry")

    def test_the_committed_package_json_lists_exactly_the_recipes(self):
        manifest = s.records.unity_package() / "package.json"
        text = manifest.read_text(encoding="utf-8")
        self.assertEqual(
            json.loads(text)["samples"], s.sample_entries(s.recipes()), f"stale; run {s.SCRIPT}"
        )


class TestRecipes(unittest.TestCase):
    """Added: 2026-11-05"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)

    def _write(self, stem, body):
        (self.folder / f"{stem}.py").write_text(body, encoding="utf-8")

    def test_each_module_is_a_recipe_by_its_name_and_private_modules_are_not(self):
        self._write("b", 'NAME = "Beta"\nDESCRIPTION = "b"\ndef build(out):\n    return []\n')
        self._write("a", 'NAME = "Zed"\nDESCRIPTION = "z"\ndef build(out):\n    return []\n')
        self._write("_helpers", "X = 1\n")
        found = s.recipes(self.folder)
        self.assertEqual([r.NAME for r in found], ["Beta", "Zed"])
        self.assertEqual(found[0].PATH, self.folder / "b.py")

    def test_a_recipe_missing_a_declaration_or_sharing_a_name_is_refused(self):
        self._write("a", 'NAME = "A"\ndef build(out):\n    return []\n')
        with self.assertRaisesRegex(ValueError, "declares no DESCRIPTION: see"):
            s.recipes(self.folder)
        self._write("a", 'NAME = "A"\nDESCRIPTION = "a"\ndef build(out):\n    return []\n')
        self._write("b", 'NAME = "A"\nDESCRIPTION = "b"\ndef build(out):\n    return []\n')
        with self.assertRaisesRegex(ValueError, "two recipes are named 'A'"):
            s.recipes(self.folder)

    def test_a_recipe_runs_in_maya_unless_it_names_another_producer(self):
        self._write("a", 'NAME = "A"\nDESCRIPTION = "a"\ndef build(out):\n    return []\n')
        self._write("b", 'NAME = "B"\nDESCRIPTION = "b"\nPRODUCER = "python"\ndef build(out):\n    return []\n')
        self.assertEqual([s.producer(r) for r in s.recipes(self.folder)], ["maya", "python"])
        self._write("b", 'NAME = "B"\nDESCRIPTION = "b"\nPRODUCER = "houdini"\ndef build(out):\n    return []\n')
        with self.assertRaisesRegex(ValueError, "b.py names producer 'houdini'"):
            s.recipes(self.folder)

    def test_the_workspace_recipes_import_without_maya(self):
        """Read here for what the Package Manager lists; Maya is imported only
        inside ``build``."""
        names = [r.NAME for r in s.recipes()]
        self.assertIn("Shots", names)


class TestComparison(unittest.TestCase):
    """Added: 2026-11-05"""

    BASE = {
        "records": {"animation": {"version": 3, "shots": [{"clip": "A", "description": "x"}]}},
        "takes": {"A": [0.0417, 1.0]},
        "nodes": ["Box", "data_export"],
        "meshes": {"Box": {"vertices": 8}},
    }

    def test_equal_descriptions_have_no_differences(self):
        self.assertEqual(s.differences(self.BASE, json.loads(json.dumps(self.BASE))), [])

    def test_each_differing_leaf_is_named_with_both_values(self):
        fresh = json.loads(json.dumps(self.BASE))
        fresh["records"]["animation"]["shots"][0]["description"] = "y"
        fresh["takes"]["B"] = [1.0, 2.0]
        self.assertEqual(
            s.differences(self.BASE, fresh),
            [
                'records.animation.shots[0].description: "x" -> "y"',
                "takes.B[0]: absent -> 1.0",
                "takes.B[1]: absent -> 2.0",
            ],
        )

    def test_a_long_drift_line_names_the_first_few_and_counts_the_rest(self):
        line = s.summary([f"p{i}" for i in range(s.SHOWN + 3)])
        self.assertTrue(line.endswith("; and 3 more"), line)



class TestWhatASampleIsFor(unittest.TestCase):
    """A sample is described by what its import reads -- every record a
    Unity import reads -- and the delivery's structure, never by the note's prose: a wording edit to a
    record's description changed the committed sample's note and failed
    ``--check`` (and push.ps1's Test-UnitySamples gate) until a Maya
    re-export was committed. Added: 2026-11-05"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.committed = s.records.unity_package() / s.SAMPLES / "Shots" / "Shots.fbx"
        self.copy = Path(self._tmp.name) / "Shots.fbx"
        shutil.copyfile(self.committed, self.copy)
        (self.shots,) = [r for r in s.recipes() if r.NAME == "Shots"]

    def _edit(self, key, change):
        import pythontk as ptk

        payload = ptk.FbxMedia.record(str(self.copy), key)
        if isinstance(payload, (str, bytes)):
            payload = json.loads(payload)
        change(payload)
        self.assertTrue(ptk.FbxMedia.set_record(str(self.copy), key, payload)["replaced"])

    def _differences(self):
        records = s.described_records()
        return s.differences(s.describe(self.committed, records), s.describe(self.copy, records))

    def test_the_shots_sample_reads_the_animation_record(self):
        self.assertIn("animation", s.describe(self.committed, s.described_records())["records"])

    def test_every_sample_is_described_by_every_record_a_unity_import_reads(self):
        """Each of unitytk's importers reads its record off every delivery
        (the Looks importer the ``rendering`` record onto the model's root,
        the Materials importer the ``materials`` record onto its materials),
        so a sample's description holds each the sample holds, and a changed
        look or material is drift; the note,
        which no Unity tool reads, is none of it. Derived from the
        declarations (``RecordSpec.consumers``). Added: 2026-12-06"""
        read = [
            spec.key
            for spec in s.records._records().deliverable()
            if s.records.UNITY_READER in spec.consumers
        ]
        records = s.described_records()
        self.assertEqual(records, tuple(read))
        # Each sample's own feature is among them (what its recipe once named apart).
        for key in ("animation", "audio", "articulation", "lightmaps", "materials", "render_effects", "shadows"):
            self.assertIn(key, records)
        self.assertNotIn("handoff", records)
        held = s.describe(self.committed, records)["records"]
        self.assertTrue({"animation", "rendering", "materials"} <= set(held), sorted(held))

        def brighten(rendering):
            rendering["renderer"]["toneMappingExposure"] = 2.0

        self._edit("rendering", brighten)
        self.assertEqual(
            self._differences(), ["records.rendering.renderer.toneMappingExposure: 1.0 -> 2.0"]
        )

    def test_the_ids_a_write_draws_are_no_drift(self):
        """Every write points its records at the objects by ids of its own, so a
        fresh build differs from the committed sample in each. Added: 2026-12-27"""
        import pythontk as ptk

        self.committed = s.records.unity_package() / s.SAMPLES / "Lightmaps" / "Lightmaps.fbx"
        shutil.copyfile(self.committed, self.copy)

        def stand(record):  # as the exporter says which object each entry means
            for entry in record["objects"]:
                entry["name" + ptk.RecordSpec.PATH] = [ptk.RecordSpec.place(entry["hierarchy"])]

        self._edit("lightmaps", stand)
        (entry, *_rest) = ptk.FbxMedia.record(str(self.copy), "lightmaps")["objects"]
        self.assertIn("name_id", entry)
        self.assertEqual(self._differences(), [])

    def test_a_record_that_points_at_no_object_is_drift(self):
        """A sample written before its records held ids lights nothing, and one whose
        description left the ids out was never written again: which node carries each
        is part of it. Added: 2026-12-29"""
        import pythontk as ptk

        self.committed = s.records.unity_package() / s.SAMPLES / "Lightmaps" / "Lightmaps.fbx"
        shutil.copyfile(self.committed, self.copy)
        lightmaps = ptk.SceneRecords.LIGHTMAPS
        named = lightmaps.without_ids(ptk.FbxMedia.record(str(self.copy), lightmaps.key))
        ptk.FbxMedia.set_record(str(self.copy), lightmaps.key, named)
        lost = self._differences()
        for at, entry in enumerate(named["objects"]):
            path = "|".join(entry["hierarchy"])
            self.assertIn(f'records.lightmaps.objects[{at}].name_id: "{path}" -> absent', lost)
            self.assertTrue(any(f'"{path}:{ptk.SceneRecords.OBJECT_ID}" -> ' in line for line in lost), lost)

    def test_a_reworded_note_is_no_drift(self):
        import pythontk as ptk

        note = ptk.FbxMedia.note(str(self.copy))
        note["instructions"] = "Reworded."
        for row in note["assembly"]:
            row["spec"] = "Reworded."
        ptk.FbxMedia.set_note(str(self.copy), note)
        self.assertEqual(ptk.FbxMedia.note(str(self.copy))["instructions"], "Reworded.")
        self.assertEqual(self._differences(), [])

    def test_a_renamed_shot_is_drift(self):
        def rename(animation):
            animation["shots"][0]["clip"] = "Arrive"

        self._edit("animation", rename)
        self.assertEqual(
            self._differences(), ['records.animation.shots[0].clip: "Approach" -> "Arrive"']
        )

    def test_a_file_embedded_since_is_drift(self):
        from unity_samples._images import write_png

        png = write_png(str(Path(self._tmp.name) / "Extra.png"), lambda x, y: (x * 16, y * 16, 0, 255))
        import pythontk as ptk

        self.assertEqual(ptk.FbxMedia.embed(str(self.copy), files=[png])["embedded"], ["Extra.png"])
        empty, line = self._differences()  # the Shots sample embeds nothing of its own
        self.assertEqual(empty, "media: {} -> absent")
        self.assertTrue(line.startswith("media.Extra.png: absent -> \"texels:"), line)


class TestTheDescribedMedia(unittest.TestCase):
    """An embedded file is described by what it holds: an image by its texels,
    so a packer's provenance chunk or a re-encode is no drift (the Materials
    sample's packed ORM map gained a source-hash text chunk, its texels the
    same), and a texel edit is; another file by its bytes. Added: 2026-11-07"""

    @staticmethod
    def _png(pixel, **text):
        import io

        from PIL import Image, PngImagePlugin

        image = Image.new("RGB", (4, 4))
        image.putdata([pixel(i % 4, i // 4) for i in range(16)])
        info = PngImagePlugin.PngInfo()
        for key, value in text.items():
            info.add_text(key, value)
        out = io.BytesIO()
        image.save(out, "PNG", pnginfo=info)
        return out.getvalue()

    def test_an_images_texels_not_its_encoding(self):
        plain = self._png(lambda x, y: (x * 60, y * 60, 0))
        stamped = self._png(lambda x, y: (x * 60, y * 60, 0), source="a hash of its sources")
        edited = self._png(lambda x, y: (x * 60, y * 60, 1))
        self.assertNotEqual(plain, stamped, "the bytes differ")
        self.assertEqual(s._digest(plain), s._digest(stamped), "the texels do not")
        self.assertTrue(s._digest(plain).startswith("texels:"))
        self.assertNotEqual(s._digest(plain), s._digest(edited), "one texel's channel moved")

    def test_a_file_of_another_kind_is_described_by_its_bytes_not_its_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp, "a.csv"), Path(tmp, "b.csv")
            a.write_bytes(b"A01,Open")
            b.write_bytes(b"A02,Shut")
            self.assertTrue(s.differences(s.describe(a), s.describe(b)), "the same length, other bytes: drift")

    def test_a_file_that_is_no_image_by_its_bytes(self):
        sound = b"RIFF" + bytes(4) + b"WAVEfmt "
        self.assertEqual(s._digest(sound), "bytes:" + __import__("hashlib").sha256(sound).hexdigest())


def _committed_recipe(name):
    """The committed recipe of the sample *name*."""
    (recipe,) = [r for r in s.recipes() if r.NAME == name]
    return recipe


class TestTheCommittedShotsSample(unittest.TestCase):
    """The committed FBX, read as --check reads it (no Maya). Added: 2026-11-05"""

    def test_it_holds_one_take_per_shot_and_the_record_of_their_descriptions(self):
        fbx = s.records.unity_package() / s.SAMPLES / "Shots" / "Shots.fbx"
        described = s.describe(fbx, ("animation",))
        self.assertEqual(
            described["takes"],
            [
                {"take": "Approach", "start": 0.0417, "end": 1.0},
                {"take": "Turn", "start": 1.0417, "end": 2.0},
                {"take": "Exit", "start": 2.0417, "end": 3.0},
            ],
            "one take per shot, in shot order, spanning its frames at 24 fps",
        )
        shots = described["records"]["animation"]["shots"]
        self.assertEqual([shot["clip"] for shot in shots], ["Approach", "Turn", "Exit"])
        self.assertEqual([shot["metadata"] for shot in shots], [{"section": "intro"}, {"section": "middle"}, {"section": "outro"}])
        self.assertEqual(described["records"]["animation"]["fps"], 24.0)
        self.assertNotIn(
            "handoff",
            s.describe(fbx, s.described_records())["records"],
            "no producer provenance, no prose",
        )
        self.assertEqual(described["nodes"], ["Box", "data_export"])
        self.assertLess(fbx.stat().st_size, 200_000, "a sample stays small")
        self.assertTrue(fbx.with_name("Shots.fbx.meta").is_file(), "every file ships its meta")


class TestTheCommittedMaterialsSample(unittest.TestCase):
    """The committed Materials FBX, read as --check reads it (no Maya), and the
    recipe's image writer. Added: 2026-11-05"""

    def test_it_states_its_four_materials_as_literal_gltf_with_their_images_inside(self):
        import pythontk as ptk

        fbx = s.records.unity_package() / s.SAMPLES / "Materials" / "Materials.fbx"
        record = s.describe(fbx, ("materials",))["records"]["materials"]
        self.assertEqual(record["version"], 2)
        self.assertEqual(record["asset"], {"version": "2.0"})
        by_name = {m["name"]: m for m in record["materials"]}
        self.assertEqual(sorted(by_name), ["Flat_MAT", "Glow_MAT", "Metal_MAT", "Tiled_MAT"])
        images = [i["uri"] for i in record["images"]]

        def image(info):
            return images[record["textures"][info["index"]]["source"]]

        metal = by_name["Metal_MAT"]["pbrMetallicRoughness"]
        self.assertEqual(image(metal["metallicRoughnessTexture"]), "Metal_ORM.png", "metal and roughness packed, glTF's layout")
        self.assertEqual(
            by_name["Glow_MAT"]["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"], 4.0
        )
        self.assertIn("KHR_materials_unlit", by_name["Flat_MAT"]["extensions"])
        transform = by_name["Tiled_MAT"]["pbrMetallicRoughness"]["baseColorTexture"]["extensions"]["KHR_texture_transform"]
        self.assertEqual(transform, {"offset": [0.25, -1.5], "scale": [3.0, 2.0]}, "Maya's repeat and offset, in glTF's UV space")
        embedded = {e["name"] for e in ptk.FbxMedia.embedded(str(fbx))}
        self.assertLessEqual(set(images), embedded, "every image the record names rides inside the FBX")
        self.assertLess(fbx.stat().st_size, 300_000, "a sample stays small")
        self.assertTrue(fbx.with_name("Materials.fbx.meta").is_file(), "every file ships its meta")

    def test_its_recipe_writes_the_same_png_bytes_on_every_run(self):
        from unity_samples._images import write_png

        with tempfile.TemporaryDirectory() as tmp:
            a = write_png(str(Path(tmp, "a.png")), lambda x, y: (x * 16, y * 16, 0, 255))
            b = write_png(str(Path(tmp, "b.png")), lambda x, y: (x * 16, y * 16, 0, 255))
            data = Path(a).read_bytes()
            self.assertEqual(data, Path(b).read_bytes())
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))


class TestTheCommittedRenderEffectsSample(unittest.TestCase):
    """The committed RenderEffects FBX, read as --check reads it (no Maya): every
    effect's curve in both takes, as the render_effects record states it, over
    the mapped emission and the group copy its materials record states.
    Added: 2026-11-07; v3: 2026-12-06"""

    def setUp(self):
        self.fbx = s.records.unity_package() / s.SAMPLES / "RenderEffects" / "RenderEffects.fbx"
        (self.recipe,) = [r for r in s.recipes() if r.NAME == "RenderEffects"]

    def test_its_record_states_every_effects_curve_in_each_take(self):
        import pythontk as ptk

        described = s.describe(self.fbx, s.described_records())
        self.assertEqual(
            [t["take"] for t in described["takes"]], ["FadeOut", "FadeIn"], "one take per shot, in shot order"
        )
        record = described["records"]["render_effects"]
        self.assertEqual(record["tracks"], [{"node": "Sphere", "node_id": "Sphere", "highlight_color": [0.2, 0.6, 1.0], "highlight_color_dim": [0.0, 0.0, 0.0]}])
        self.assertEqual(
            record["materials"], [{"material": "Lamp_MAT_Signal", "emission_color": [1.0, 0.8, 0.3], "emission_strength": 1.0}]
        )
        curves = {(c["clip"], c["target"], c["channel"]): c["keys"] for c in record["curves"]}
        effects = {("Box", "opacity"), ("Sphere", "highlight"), ("Panel", "visibility"), ("Lamp_MAT_Signal", "emission")}
        self.assertEqual(set(curves), {(take, *effect) for take in ("FadeOut", "FadeIn") for effect in effects})
        fps, (_, first, last) = 24.0, self.recipe.SHOTS[0]
        (start, end, _), _ = self.recipe.FADES
        self.assertEqual(
            curves["FadeOut", "Box", "opacity"],
            [[round((frame - first) / fps, 6), value, "linear"] for frame, value in ((first, 1.0), (start, 1.0), (end, 0.0), (last, 0.0))],
            "the recipe's fade out, in seconds from its take's start",
        )
        self.assertEqual(described["nodes"], ["Box", "Panel", "Sphere", "data_export"], "the scene's objects and no helper")
        verdict = ptk.ExportVerifier(fbx=str(self.fbx), sidecar=None).run(["check_fbx_render_effects", "check_fbx_records"])
        self.assertTrue(verdict.ok, verdict.summary())

    def test_its_effects_are_drawn_over_a_mapped_emission_and_the_groups_copy(self):
        import pythontk as ptk

        record = s.describe(self.fbx, s.described_records())["records"]["materials"]
        by_name = {m["name"]: m for m in record["materials"]}
        self.assertEqual(sorted(by_name), ["Box_MAT", "Lamp_MAT_Signal", "Panel_MAT", "Sphere_MAT"])
        glow = by_name["Sphere_MAT"]
        self.assertEqual(glow["emissiveFactor"], [1.0, 1.0, 1.0])
        image = record["images"][record["textures"][glow["emissiveTexture"]["index"]]["source"]]["uri"]
        self.assertEqual(image, "Sphere_Emission.png")
        self.assertIn(image, {e["name"] for e in ptk.FbxMedia.embedded(str(self.fbx))}, "the map rides inside the FBX")
        self.assertEqual(by_name["Lamp_MAT_Signal"]["emissiveFactor"], [0.0, 0.0, 0.0], "the lamp group rests off")
        self.assertLess(self.fbx.stat().st_size, 300_000, "a sample stays small")
        self.assertTrue(self.fbx.with_name("RenderEffects.fbx.meta").is_file(), "every file ships its meta")

    def test_its_description_holds_each_takes_keys_and_its_maps_texels(self):
        """So a recipe edit to a key or to the map's texels is drift: the
        description held records, windows, nodes and mesh counts alone, and a
        stale FBX passed --check. Added: 2026-11-07"""
        described = s.describe(self.fbx, s.described_records())
        self.assertEqual(list(described["animation"]), ["FadeOut", "FadeIn"])
        fps = 24.0
        blink = {t: v for t, v, _ in described["animation"]["FadeOut"]["Panel:Visibility.Visibility"]}
        self.assertEqual(
            {frame: blink[round(frame / fps, 4)] for frame, _ in self.recipe.BLINK}, dict(self.recipe.BLINK), "the recipe's blink, as FBX keys it"
        )
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(self.recipe.write_emission_map(str(Path(tmp, "map.png")))).read_bytes()
        self.assertEqual(described["media"], {"Sphere_Emission.png": s._digest(png)}, "the recipe's map, texel for texel")

    def test_its_emission_map_is_written_by_the_samples_one_png_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(self.recipe.write_emission_map(str(Path(tmp, "a.png")))).read_bytes()
            b = Path(self.recipe.write_emission_map(str(Path(tmp, "b.png")))).read_bytes()
        self.assertEqual(a, b, "the same bytes on every run")
        self.assertTrue(a.startswith(b"\x89PNG\r\n\x1a\n"))


class TestTheCommittedAnimationAudioSample(unittest.TestCase):
    """The committed AnimationAudio FBX, read as --check reads it (no Maya): one
    sound, inside the file in FBX's own audio objects, cued in each of the two
    takes it crosses. Added: 2026-12-06"""

    def test_its_sound_rides_fbx_s_own_audio_objects_and_is_cued_in_both_takes(self):
        import pythontk as ptk

        fbx = s.records.unity_package() / s.SAMPLES / "AnimationAudio" / "AnimationAudio.fbx"
        (recipe,) = [r for r in s.recipes() if r.NAME == "AnimationAudio"]
        described = s.describe(fbx, s.described_records())
        sound, start, seconds = recipe.SOUND
        record = described["records"]["audio"]
        self.assertEqual(described["sounds"], [sound] * 2, "one audio object per take it is heard in: what --check held to no slot")
        self.assertEqual(described["media"], {f"{sound}.wav": "bytes:" + record["media"][f"{sound}.wav"]}, "its bytes, once")
        fps, (_, first, last) = 24.0, recipe.SHOTS[0]
        (before, after) = record["cues"]
        self.assertEqual((before["clip"], after["clip"]), tuple(name for name, _, _ in recipe.SHOTS))
        self.assertAlmostEqual(before["time"], (start - first) / fps, places=5)
        self.assertAlmostEqual(before["stop"], (last - first) / fps, places=5, msg="cut where its take ends")
        self.assertEqual(after["time"], 0.0)
        self.assertAlmostEqual(after["offset"], (recipe.SHOTS[1][1] - start) / fps, places=5, msg="on from where it had reached")
        self.assertAlmostEqual(after["offset"] + after["stop"], seconds, places=5, msg="to its own end")
        verdict = ptk.ExportVerifier(fbx=str(fbx), sidecar=None).run(["check_fbx_records", "check_fbx_dependencies"])
        self.assertTrue(verdict.ok, verdict.summary())


class TestTheCommittedLightmapsSample(unittest.TestCase):
    """The committed Lightmaps FBX, read as --check reads it (no Maya): the
    lightmaps record v4 its recipe committed -- the floor's own map, the boxes'
    atlas and their rects, the probe at its point in its box, in meters, and
    its environment -- with the export's highlight pass run (the lamp drawn
    into the probe, a copy for the boxes; the record states no light), every
    file it names inside, the maps texel for texel the recipe's.
    Added: 2026-11-07; v4: 2026-12-05"""

    def setUp(self):
        self.fbx = s.records.unity_package() / s.SAMPLES / "Lightmaps" / "Lightmaps.fbx"
        (self.recipe,) = [r for r in s.recipes() if r.NAME == "Lightmaps"]

    def test_it_holds_each_objects_map_and_rect_and_the_probe_its_recipe_committed(self):
        import pythontk as ptk

        record = s.describe(self.fbx, s.described_records())["records"]["lightmaps"]
        self.assertEqual(record["version"], ptk.SceneRecords.LIGHTMAPS.version)
        self.assertNotIn("unit_scale", record, "it states meters")
        self.assertNotIn("lights", record, "it states no light: the export hands its lights to the highlight pass")
        expected = {name: (self.recipe.BOX_ATLAS, rect) for name, rect in self.recipe.RECTS.items()}
        expected["Floor"] = (self.recipe.FLOOR_MAP, [1.0, 1.0, 0.0, 0.0])
        self.assertEqual({o["name"]: (o["map"], o["scaleOffset"]) for o in record["objects"]}, expected)
        self.assertEqual({o["name"]: o["hierarchy"] for o in record["objects"]}, {n: [n] for n in expected})
        probe = record["probe"]
        centimeters = {
            "position": self.recipe.PROBE_AT,
            "box min": self.recipe.PROBE_BOX[0],
            "box max": self.recipe.PROBE_BOX[1],
        }
        meters = {"position": probe["position"], "box min": probe["box"]["min"], "box max": probe["box"]["max"]}
        for key, recipe in centimeters.items():
            for got, want in zip(meters[key], recipe):
                self.assertAlmostEqual(got, want * 0.01, places=9, msg=f"the probe's {key}, in meters")
        stem = self.recipe.PROBE.rsplit(".", 1)[0]
        self.assertEqual(probe["map"], ptk.MeshConvert.HIGHLIGHT_PROBE_NAME.format(stem=stem), "the probe with the lamp drawn in")
        (copy,) = probe["highlights"]
        self.assertEqual(sorted(o["name"] for o in copy["objects"]), ["Box_A", "Box_B", "Box_C"], "the floor is the room's shell")
        verdict = ptk.ExportVerifier(fbx=str(self.fbx), sidecar=None).run(["check_fbx_records", "check_fbx_dependencies"])
        self.assertTrue(verdict.ok, verdict.summary())
        embedded = {e["name"] for e in ptk.FbxMedia.embedded(str(self.fbx))}
        self.assertIn(probe["environment"], embedded, "the probe's environment rides the FBX")
        self.assertNotIn(self.recipe.PROBE, embedded, "the bake's own probe stays home: the delivered one replaces it")
        self.assertLess(self.fbx.stat().st_size, 200_000, "a sample stays small")
        self.assertTrue(self.fbx.with_name("Lightmaps.fbx.meta").is_file(), "every file ships its meta")

    def test_its_maps_are_the_recipes_texels(self):
        import numpy as np
        import pythontk as ptk  # first: it enables OpenCV's EXR codec
        import cv2

        with tempfile.TemporaryDirectory() as tmp:
            written = ptk.FbxMedia.extract_dependencies(str(self.fbx), tmp)
            pixels = self.recipe.lightmap_pixels()
            self.assertLessEqual(set(pixels), set(written))
            for name, expected in pixels.items():
                bgr = ptk.ImgUtils.cv2_read(written[name], cv2.IMREAD_UNCHANGED | cv2.IMREAD_ANYDEPTH)
                self.assertEqual(bgr.shape, (self.recipe.MAP_SIZE, self.recipe.MAP_SIZE, 3), name)
                np.testing.assert_array_equal(
                    bgr[:, :, ::-1], expected.astype(np.float16).astype(np.float32), err_msg=f"{name}: half floats, as written"
                )


class TestTheCommittedShadowPlaneSample(unittest.TestCase):
    """The committed ShadowPlane FBX, read as --check reads it (no Maya): the
    shadows record v4 its recipe's three rigs made -- each plane's source,
    contact, rig type (the silhouette's draw choice) and fade terms -- every
    plane's horizon map and silhouette inside it, and one take: the lamp's
    sweep and each plane's placement (the Scene Exporter bakes the rig's
    driven transform channels, ShadowRig's documented FBX export; a reader
    following the source places it itself), and never a fade or visibility
    channel -- every reader fades a plane from the record's fade terms
    (shadows v4, every length in meters), so a keyed fade would fade it
    twice. Added: 2026-11-07; the placement keys and the never-keyed fade:
    2026-11-08; v4: 2026-12-05"""

    def setUp(self):
        self.fbx = s.records.unity_package() / s.SAMPLES / "ShadowPlane" / "ShadowPlane.fbx"
        (self.recipe,) = [r for r in s.recipes() if r.NAME == "ShadowPlane"]
        self.described = s.describe(self.fbx, s.described_records())

    def test_it_holds_one_plane_per_rig_each_with_its_horizon_map(self):
        import pythontk as ptk

        record = self.described["records"]["shadows"]
        self.assertEqual(record["version"], ptk.SceneRecords.SHADOWS.version)
        self.assertNotIn("unit_scale", record, "it states meters")
        planes = {p["name"]: p for p in record["planes"]}
        expected = {
            f"{target}_{source}_shadow": (source, f"{target}_{source}_contact_loc", kind)
            for target, source, kind in self.recipe.RIGS
        }
        self.assertEqual(set(planes), set(expected))
        embedded = {e["name"] for e in ptk.FbxMedia.embedded(str(self.fbx))}
        for name, (source, contact, kind) in expected.items():
            plane = planes[name]
            self.assertEqual((plane["source"], plane["contact"]), (source, contact), name)
            self.assertEqual(plane["source_type"], "directional" if source == "Sun" else "point", name)
            self.assertEqual(plane["silhouette"]["draw"], kind == "projected", f"{name}: the rig type, as the draw choice")
            self.assertEqual((plane["intensity"], plane["falloff_power"], plane["ground"]), (1.0, 1.2, 0.0), name)
            self.assertAlmostEqual(plane["fade_height"], 2.0 * plane["height"], places=9, msg=f"{name}: the rig's default fade height")
            self.assertEqual(plane["source_ramp"], ptk.ShadowRecord.SOURCE_RAMP, f"{name}: the contract's ramp")
            self.assertTrue(plane["follow_source"], name)
            horizon = plane["horizon"]
            self.assertEqual((horizon["size"], horizon["spans"]), (128, 2), name)
            self.assertIn(horizon["texture"], embedded, f"{name}: its horizon map rides the FBX")
            self.assertIn(plane["silhouette"]["texture"], embedded, f"{name}: its silhouette rides it too")
        chair = planes["Chair_Sun_shadow"]
        self.assertAlmostEqual(
            chair["height"], (self.recipe.SEAT[1] + self.recipe.BACK) * 0.01, places=9, msg="the chair's back over its seat, in meters"
        )
        self.assertLess(self.fbx.stat().st_size, 400_000, "a sample stays small")
        self.assertTrue(self.fbx.with_name("ShadowPlane.fbx.meta").is_file(), "every file ships its meta")

    #: What a plane's take may key: its placement, the rig's driven
    #: transform channels (ShadowRig.BAKE_CHANNELS as the FBX writes them).
    PLACEMENT = sorted(
        [f"Lcl Translation.{a}" for a in "XYZ"]
        + [f"Lcl Rotation.{a}" for a in "XYZ"]
        + ["Lcl Scaling.X", "Lcl Scaling.Z"]
    )

    def test_the_lamps_sweep_is_its_one_take_and_its_only_animation(self):
        """The take keys the lamp's sweep and each plane's placement, nothing
        else: no fade (``opacity``) and no visibility on any plane (a
        whole-timeline bake keyed the rig's preview fade until it moved onto
        the material, 2026-11-08)."""
        first, last = self.recipe.FRAMES
        self.assertEqual(self.described["takes"], [{"take": "Take 001", "start": round(first / 24, 4), "end": last / 24}])
        (channels,) = self.described["animation"].values()
        planes = {f"{target}_{source}_shadow" for target, source, _kind in self.recipe.RIGS}
        placed = {plane: [] for plane in planes}
        other = []
        for channel in channels:
            node, _, prop = channel.rpartition(":")
            leaf = node.rsplit("/", 1)[-1]
            if leaf in placed:
                placed[leaf].append(prop)
            else:
                other.append(channel)
        self.assertEqual(sorted(other), [f"Lamp:Lcl Translation.{a}" for a in "XYZ"], "the lamp's sweep")
        for plane, props in placed.items():
            self.assertEqual(sorted(props), self.PLACEMENT, f"{plane}: its placement, no fade, no visibility")
        for (frame, at), key in zip(self.recipe.LAMP_KEYS, channels["Lamp:Lcl Translation.Y"]):
            self.assertEqual(key[:2], [round(frame / 24, 4), at[1]])


class TestTheCommittedArticulatedRigSample(unittest.TestCase):
    """The committed ArticulatedRig FBX, read as --check reads it (no Maya):
    the articulation record v2 its recipe's rig made -- every joint the node
    the rig built, chained by its parent links, on the identity anchor, its
    channels the joint type's and its limits the stops the recipe posed, in
    meters for the slide -- every moving part a grab part, the rig's controls
    gone, and one take, the shot, keying each channel on its joint.
    Added: 2026-11-08"""

    def setUp(self):
        self.fbx = s.records.unity_package() / s.SAMPLES / "ArticulatedRig" / "ArticulatedRig.fbx"
        (self.recipe,) = [r for r in s.recipes() if r.NAME == "ArticulatedRig"]
        self.described = s.describe(self.fbx, s.described_records())

    def test_it_holds_the_rig_its_recipe_built_with_the_limits_taken_from_its_poses(self):
        import pythontk as ptk

        record = self.described["records"]["articulation"]
        self.assertEqual(record["version"], ptk.SceneRecords.ARTICULATION.version)
        (rig,) = record["rigs"]
        self.assertEqual(rig["name"], self.recipe.GROUP.lower())
        parts = [j[0] for j in self.recipe.JOINTS]
        self.assertEqual([j["name"] for j in rig["joints"]], [f"lamp_{p}_jnt" for p in parts])
        self.assertEqual(
            [j["parent"] for j in rig["joints"]],
            [None if parent == self.recipe.PARTS[0][0] else parts.index(parent) for _, parent, *_ in self.recipe.JOINTS],
            "chained by the parent links, the root on the base",
        )
        channels = {"universal": ["rx", "rz"], "hinge": ["rz"], "slide": ["tx"]}
        for joint, (part, _, kind, *_rest) in zip(rig["joints"], self.recipe.JOINTS):
            self.assertEqual(joint["anchor"], {"t": [0, 0, 0], "q": [0, 0, 0, 1]}, f"{part}: a Maya rig's identity anchor")
            self.assertEqual([c["channel"] for c in joint["channels"]], channels[kind], part)
            for c in joint["channels"]:
                unit = 0.01 if c["channel"] == "tx" else 1.0  # centimeters to meters
                lo, hi = self.recipe.STOPS[(part, c["channel"])]
                self.assertAlmostEqual(c["min"], lo * unit, places=9, msg=f"{part} {c['channel']}: from its pose")
                self.assertAlmostEqual(c["max"], hi * unit, places=9, msg=f"{part} {c['channel']}: from its pose")
        self.assertAlmostEqual(rig["joints"][1]["t"][0], 0.31, places=9, msg="the arm's rest in metres: the post's 31 cm")
        grabs = [(g["node"], g["node_id"].rsplit("|", 1)[-1], g["joint"]) for g in rig["grab"]]
        self.assertEqual(grabs, [(p, p, i) for i, p in enumerate(parts)], "every moving part, by the object that carries its id")
        self.assertFalse([n for n in self.described["nodes"] if "_CTRL" in n], "the rig's controls dropped")
        self.assertLess(self.fbx.stat().st_size, 400_000, "a sample stays small")
        self.assertTrue(self.fbx.with_name("ArticulatedRig.fbx.meta").is_file(), "every file ships its meta")

    def test_it_states_the_plan_in_its_record_alone(self):
        """A delivery leaves the rig's plan stamp out: the ``articulation`` record
        states it (``ptk.ArticulationPlan.DATA_ATTR``). Fixed: 2026-12-09"""
        import pythontk as ptk

        stamp = ptk.ArticulationPlan.DATA_ATTR
        self.assertEqual([p for p in self.described["user_properties"] if p.endswith(f":{stamp}")], [])

    def test_its_one_take_is_the_shot_keying_each_channel_on_its_joint(self):
        ((shot, first, last),) = self.recipe.SHOTS
        self.assertEqual(self.described["takes"], [{"take": shot, "start": round(first / 24, 4), "end": last / 24}])
        channels = self.described["animation"][shot]
        lengths = {"rx": "Lcl Rotation.X", "rz": "Lcl Rotation.Z", "tx": "Lcl Translation.X"}
        rests = {"Extension": 14.0}  # the slide's joint stands 14 cm down the arm at rest: tx adds to it
        for frame, values in self.recipe.KEYS:
            for (part, channel), value in values.items():
                (label,) = [k for k in channels if k.endswith(f"lamp_{part}_jnt:{lengths[channel]}")]
                key = next(k for k in channels[label] if k[0] == round(frame / 24, 4))
                self.assertAlmostEqual(key[1], value + rests.get(part, 0.0), places=3, msg=f"{part} {channel} at {frame}")


class TestTheSamplesAreMadeApart(unittest.TestCase):
    """Each recipe runs in a new scene, with nothing of the last one's: a
    sample whose recipe defines no shots holds no other recipe's shot as a take.
    The one mayapy is standalone, where no scene-opened job drops the active
    shot store, so the driver drops it. Added: 2026-11-07"""

    def test_no_sample_holds_another_recipes_shots(self):
        found = s.recipes()
        shots = {r.NAME: {shot[0] for shot in getattr(r, "SHOTS", ())} for r in found}
        for recipe in found:
            for fbx in sorted((s.records.unity_package() / s.SAMPLES / recipe.NAME).glob("*.fbx")):
                takes = {t["take"] for t in s.describe(fbx, ())["takes"]}
                others = set().union(*(names for name, names in shots.items() if name != recipe.NAME)) - shots[recipe.NAME]
                self.assertFalse(takes & others, f"{recipe.NAME}: another recipe's shots as takes: {sorted(takes & others)}")

    def test_the_driver_drops_the_active_shot_store_after_each_new_scene(self):
        body = s.DRIVER.split('cmds.file(new=True, force=True)', 1)[1].split("done[name]", 1)[0]
        self.assertIn("ptk.ShotStore.clear_active()", body)


class TestSync(unittest.TestCase):
    """The sync over stand-in descriptions. Added: 2026-11-05"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.fresh, self.sample = root / "fresh", root / "sample"
        self.fresh.mkdir()
        (self.fresh / "M.fbx").write_bytes(b"new")
        self.described = {}
        patcher = patch.object(
            s, "describe", side_effect=lambda p, records=(): self.described[Path(p).read_bytes()]
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _sync(self, check, **recipe):
        out = io.StringIO()
        made = _recipe("M")
        vars(made).update(recipe)
        with contextlib.redirect_stdout(out):
            failed = s.sync_sample(made, {"M": ["M.fbx"]}, self.fresh, self.sample, check)
        return failed, out.getvalue()

    def test_a_missing_file_drifts_in_check_and_is_written_with_its_meta_otherwise(self):
        failed, said = self._sync(check=True)
        self.assertTrue(failed)
        self.assertIn("DRIFT: M", said)
        self.assertIn("missing", said)
        self.assertFalse(self.sample.exists(), "--check writes nothing")
        failed, _ = self._sync(check=False)
        self.assertFalse(failed)
        self.assertEqual((self.sample / "M.fbx").read_bytes(), b"new")
        meta = (self.sample / "M.fbx.meta").read_text(encoding="utf-8")
        self.assertRegex(meta, r"^fileFormatVersion: 2\nguid: [0-9a-f]{32}\nModelImporter:\n  serializedVersion: \d+\n$")

    def test_a_file_described_alike_is_left_alone_and_its_meta_kept(self):
        self.sample.mkdir()
        (self.sample / "M.fbx").write_bytes(b"old")
        (self.sample / "M.fbx.meta").write_text(BARE_META + s.IMPORTER_META[".fbx"], encoding="utf-8")
        self.described = {b"old": {"takes": {"A": [0, 1]}}, b"new": {"takes": {"A": [0, 1]}}}
        for check in (True, False):
            failed, said = self._sync(check)
            self.assertFalse(failed, said)
            self.assertEqual(said, "")
        self.assertEqual((self.sample / "M.fbx").read_bytes(), b"old", "bytes differ, the sample does not")
        self.assertIn("guid: abc", (self.sample / "M.fbx.meta").read_text(encoding="utf-8"))

    def test_a_file_built_here_is_held_to_its_bytes(self):
        """No host stamps it, so it is reproducible and its test holds its bytes: the
        sync said such a file was in sync while that test said to run it. Fixed: 2026-12-07"""
        self.sample.mkdir()
        (self.sample / "M.fbx").write_bytes(b"old")
        (self.sample / "M.fbx.meta").write_text(BARE_META + s.IMPORTER_META[".fbx"], encoding="utf-8")
        self.described = {b"old": {"takes": {}}, b"new": {"takes": {}}}
        failed, said = self._sync(check=True, PRODUCER="python")
        self.assertTrue(failed)
        self.assertIn("DRIFT: M", said)
        self.assertFalse(self._sync(check=False, PRODUCER="python")[0])
        self.assertEqual((self.sample / "M.fbx").read_bytes(), b"new")
        self.assertEqual(self._sync(check=True, PRODUCER="python"), (False, ""))

    def test_a_file_described_otherwise_drifts_and_is_replaced(self):
        self.sample.mkdir()
        (self.sample / "M.fbx").write_bytes(b"old")
        (self.sample / "M.fbx.meta").write_text(BARE_META + s.IMPORTER_META[".fbx"], encoding="utf-8")
        self.described = {b"old": {"takes": {"A": [0, 1]}}, b"new": {"takes": {"A": [0, 2]}}}
        failed, said = self._sync(check=True)
        self.assertTrue(failed)
        self.assertIn("takes.A[1]: 1 -> 2", said)
        self.assertIn(f"run {s.SCRIPT}", said)
        self.assertFalse(self._sync(check=False)[0])
        self.assertEqual((self.sample / "M.fbx").read_bytes(), b"new")
        self.assertIn("guid: abc", (self.sample / "M.fbx.meta").read_text(encoding="utf-8"), "the GUID holds")


    def test_a_models_meta_states_its_importer_version_or_drifts(self):
        """A model's .meta holding only its GUID imports with the settings of a
        file from before the importer's versions: measured in Unity 6000.3
        (2026-11-05), a Legacy rig (an Animator Controller refuses its clips)
        and External (Legacy) materials (a Materials folder and a .fbm written
        beside the sample); stating the importer's version gives Unity's
        defaults for a new file, as a .meta Unity writes would. The GUID holds.
        Added: 2026-11-05"""
        self.sample.mkdir()
        (self.sample / "M.fbx").write_bytes(b"old")
        (self.sample / "M.fbx.meta").write_text(BARE_META, encoding="utf-8")
        self.described = {b"old": {"takes": {"A": [0, 1]}}, b"new": {"takes": {"A": [0, 1]}}}
        failed, said = self._sync(check=True)
        self.assertTrue(failed)
        self.assertIn("states no importer version", said)
        self.assertEqual((self.sample / "M.fbx.meta").read_text(encoding="utf-8"), BARE_META, "--check writes nothing")
        self.assertFalse(self._sync(check=False)[0])
        self.assertEqual(
            (self.sample / "M.fbx.meta").read_text(encoding="utf-8"), BARE_META + s.IMPORTER_META[".fbx"]
        )
        self.assertFalse(self._sync(check=True)[0], "a second run finds nothing")

    def test_a_delivery_file_the_recipe_stopped_producing_drifts_and_is_removed(self):
        """Bug: only the files the recipe returned were judged, so a generated
        file it stopped producing (and an orphaned ``.meta``) stayed in the
        sample and ``--check`` passed. The sample's own code (its demo, its
        assemblies), its subfolders and every live ``.meta`` are kept.
        Fixed: 2026-11-08"""
        self.sample.mkdir()
        (self.sample / "M.fbx").write_bytes(b"old")
        kept = {
            "M.fbx.meta": BARE_META + s.IMPORTER_META[".fbx"],
            "MDemo.cs": "class MDemo { }\n",
            "MDemo.cs.meta": BARE_META,
            "P.Samples.M.asmdef": "{}\n",
            "P.Samples.M.asmdef.meta": BARE_META,
            "Editor.meta": BARE_META,
            "Editor/MDemoRecipe.cs": "class R { }\n",
            "Editor/Notes.json": "{}\n",
        }
        stale = {"Old.png": "png", "Old.png.meta": BARE_META, "Gone.fbx.meta": BARE_META}
        for rel, text in {**kept, **stale}.items():
            (self.sample / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.sample / rel).write_text(text, encoding="utf-8")
        self.described = {b"old": {"takes": {"A": [0, 1]}}, b"new": {"takes": {"A": [0, 1]}}}
        failed, said = self._sync(check=True)
        self.assertTrue(failed, said)
        self.assertIn("Old.png: the recipe no longer produces it", said)
        self.assertIn("Gone.fbx.meta: the recipe no longer produces it", said)
        self.assertNotIn("Old.png.meta", said)  # its file is reported; the meta goes with it
        self.assertTrue((self.sample / "Old.png").is_file(), "--check writes nothing")
        failed, said = self._sync(check=False)
        self.assertFalse(failed, said)
        for rel in stale:
            self.assertFalse((self.sample / rel).exists(), rel)
        for rel in kept:
            self.assertTrue((self.sample / rel).is_file(), rel)
        self.assertEqual(self._sync(check=True), (False, ""), "a second run finds nothing")

    def test_a_recipe_the_export_holds_no_files_of_judges_none(self):
        """No entry for the recipe (an export that did not run it): nothing is
        judged extra, so nothing is removed."""
        self.sample.mkdir()
        (self.sample / "M.fbx").write_bytes(b"old")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            failed = s.sync_sample(_recipe("M"), {}, self.fresh, self.sample, False)
        self.assertFalse(failed, out.getvalue())
        self.assertTrue((self.sample / "M.fbx").is_file())


class TestExport(unittest.TestCase):
    """The one mayapy the recipes run in. Added: 2026-11-07"""

    def test_its_crashing_teardown_saves_no_recovery_scene(self):
        """mayapy's teardown crashes after the work (the driver's ``os._exit``),
        and Maya's crash handler saved the open scene as
        ``<scene>[Recovered-...].ma`` in the user's temp folder on every run:
        the child is launched with that save off, the rest of its environment
        inherited."""
        import pythontk as ptk

        seen = {}

        def run(app, script, *, artifact, env=None, **kwargs):
            seen["env"] = env
            Path(artifact).write_text("{}", encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            ptk.ScriptRunner, "run_script_to_artifact", side_effect=run
        ):
            self.assertEqual(s.export([], Path(tmp), "mayapy"), {})
        env = seen["env"] or {}
        self.assertEqual(env.get("MAYA_DEBUG_NO_SAVE_ON_CRASH"), "1")
        self.assertEqual(env.get("MAYA_DISABLE_CER"), "1", "no Error Report dialog to close")
        self.assertIn("PATH", {k.upper() for k in env}, "the inherited environment, with it added")

    @staticmethod
    def _launched_env(launch):
        """The environment *launch(tmp)* hands the mayapy it starts, and *tmp*."""
        import pythontk as ptk

        seen = {}

        def run(app, script, *, artifact, env=None, **kwargs):
            seen["env"] = env
            Path(artifact).write_text("{}", encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            ptk.ScriptRunner, "run_script_to_artifact", side_effect=run
        ):
            launch(Path(tmp))
            root = (seen["env"] or {}).get("MAYATK_FBX_PRESET_ROOT")
            return root, root is not None and Path(tmp) in Path(root).parents

    def test_its_fbx_presets_are_the_runs_own(self):
        """An export with no preset chosen loads the Scene Exporter's default,
        written when absent into the preset folder: the run's own, under its
        output. A person's folder is never written, and their edited default
        never shapes a sample. Added: 2026-12-12"""
        root, under_output = self._launched_env(lambda tmp: s.export([], tmp, "mayapy"))
        self.assertTrue(root, "no preset folder named")
        self.assertTrue(under_output, root)

    def test_the_same_space_deliveries_mayapy_gets_them_too(self):
        """Bug: ``unity_e2e/test_same_space.py`` launches a mayapy of its own
        and built its environment from ``CHILD_ENV`` alone, so its exports
        wrote the default FBX preset into the person's preset folder (seen
        2026-12-12). Every owned mayapy is launched with ``child_env``.
        Fixed: 2026-12-12"""
        e2e = str(Path(__file__).resolve().parent / "unity_e2e")
        sys.path.insert(0, e2e)
        try:
            import test_same_space
        finally:
            sys.path.remove(e2e)
        root, under_output = self._launched_env(
            lambda tmp: test_same_space.Deliveries._maya([], tmp, "mayapy")
        )
        self.assertTrue(root, "no preset folder named")
        self.assertTrue(under_output, root)

    def test_each_recipe_starts_in_a_project_of_the_runs_own(self):
        """A recipe that names no project writes into the current one, and a
        mayapy opens the person's default project: the audio sample's build
        rewrote ``cache/audio/untitled_composite.wav`` there on every run
        (seen 2026-12-12). The driver opens a project under the run's output
        before each recipe; where Maya is, the real run holds where the cache
        lands (``test_the_real_export_matches_the_committed_samples``).
        Added: 2026-12-12"""
        import pythontk as ptk

        seen = {}

        def run(app, script, *, artifact, **kwargs):
            seen["script"] = script
            Path(artifact).write_text("{}", encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            ptk.ScriptRunner, "run_script_to_artifact", side_effect=run
        ):
            s.export([], Path(tmp), "mayapy")
            project = str(Path(tmp) / "maya_project")
        script = seen["script"]
        self.assertIn(repr(project), script)
        opens = script.index("cmds.workspace(project, openWorkspace=True)")
        self.assertLess(script.index("cmds.file(new=True, force=True)"), opens)
        self.assertLess(opens, script.index("module.build(out)"), "opened before the recipe builds")

    def test_the_driver_leaves_without_maya_s_teardown(self):
        """``os._exit`` still runs every DLL's detach on Windows, where Maya's
        nCloth class cleanup faults: each release's run filed a crash report and
        opened Maya's crash dialog for the user to close. The driver ends through
        ``ptk.ProcessExit.hard_exit`` (``TerminateProcess``), its last line.
        Added: 2026-11-12"""
        lines = [line for line in s.DRIVER.splitlines() if line.strip()]
        self.assertNotIn("os._exit(", s.DRIVER)
        self.assertTrue(lines[-1].startswith("ptk.ProcessExit.hard_exit(0)"), lines[-1])


class TestTheCommittedTasksSample(unittest.TestCase):
    """The committed Tasks sample, written in this interpreter (no DCC): its
    recipe writes the committed sheet, delivery and plan byte for byte, and the
    delivery holds a life-size task. Added: 2026-11-19"""

    def setUp(self):
        self.folder = s.records.unity_package() / s.SAMPLES / "Tasks"
        (self.recipe,) = [r for r in s.recipes() if r.NAME == "Tasks"]

    def test_a_checkout_keeps_every_delivery_file_held_by_its_bytes_lf(self):
        """A delivery file no FBX is held to its recipe's output by its bytes
        (``describe``), and the recipes write LF; nothing pinned their line
        endings, so a checkout with ``core.autocrlf=true`` (Windows, GitHub's
        runners) gave the sheet and the plan CRLF and the check drift.
        Fixed: 2026-11-26"""
        import subprocess

        unitytk = s.records.UNITYTK
        if not (unitytk / ".git").exists() or not shutil.which("git"):
            self.skipTest("unitytk is no git checkout here")
        samples = s.records.unity_package() / s.SAMPLES
        held = [
            p for p in sorted(samples.glob("*/*"))
            if p.is_file() and p.suffix.lower() not in (".fbx", ".meta") + s.SAMPLE_SOURCES
        ]
        self.assertIn(self.folder / "cabinet.csv", held)
        rels = [p.relative_to(unitytk).as_posix() for p in held]
        said = subprocess.run(
            ["git", "-C", str(unitytk), "check-attr", "eol", "--", *rels], capture_output=True, text=True, check=True
        ).stdout
        eol = dict(line.rsplit(": eol: ", 1) for line in said.splitlines())
        self.assertEqual({rel: eol.get(rel) for rel in rels}, {rel: "lf" for rel in rels})

    def test_its_recipe_builds_in_an_interpreter_with_no_package_installed(self):
        """CI installs no sibling; the recipe put only unitytk's checkout on
        the path, and unitytk imports pythontk. Fixed: 2026-11-26"""
        import os
        import subprocess
        import textwrap

        probe = textwrap.dedent(
            f"""
            import sys
            from pathlib import Path
            root = Path({str(s.REPO_ROOT)!r}).resolve()
            def checkout(entry):
                path = Path(entry or ".").resolve()
                return path == root or (path.parent == root and not path.name.startswith("."))
            sys.path[:] = [p for p in sys.path if not checkout(p)]
            sys.path.insert(0, {str(SCRIPTS)!r})
            import sync_unity_samples as s
            (recipe,) = [r for r in s.recipes() if r.NAME == "Tasks"]
            print(recipe.build(sys.argv[1]))
            """
        )
        env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run(
                [sys.executable, "-c", probe, tmp], cwd=tmp, env=env, capture_output=True, text=True, timeout=300
            )
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            self.assertEqual(Path(tmp, "cabinet.plan.json").read_bytes(), (self.folder / "cabinet.plan.json").read_bytes())

    def test_its_recipe_writes_the_committed_files_byte_for_byte(self):
        self.assertEqual(s.producer(self.recipe), "python")
        with tempfile.TemporaryDirectory() as tmp:
            for name in self.recipe.build(tmp):
                committed = self.folder / name
                self.assertTrue(committed.is_file(), f"{committed} is missing: run {s.SCRIPT}")
                self.assertEqual(Path(tmp, name).read_bytes(), committed.read_bytes(), f"{name} is stale: run {s.SCRIPT}")
                self.assertTrue(committed.with_name(name + ".meta").is_file(), f"{name} has no .meta")

    def test_each_take_starts_where_the_scene_holds_its_part(self):
        """Unity poses an imported model from its first take's start, so a take
        that starts a part elsewhere moves that part's rest (a tool's clip from
        hand to work left the key in front of a latch). Added: 2026-11-19"""
        rests = {path: at for path, _, at in self.recipe.NODES}
        for take, _, curves in self.recipe.TAKES:
            for node, channel, keyed in curves:
                held = rests[node] if channel == "T" else self.recipe.ROTATIONS.get(node, (0, 0, 0))
                for axis, start, _ in keyed:
                    self.assertEqual(start, held["XYZ".index(axis)], f"{take}: {node} {channel}{axis} starts at rest")

    def test_its_animation_record_states_the_scenes_rate(self):
        import pythontk as ptk

        record = s.describe(self.folder / "cabinet.fbx", ("animation",))["records"]["animation"]
        self.assertEqual(record["fps"], self.recipe.FPS)
        verdict = ptk.AnimationRecord.validate(record)
        self.assertFalse(verdict.errors, f"the reader refuses a record its shape refuses: {verdict.errors}")

    def test_its_delivery_is_life_size_with_one_take_per_clip(self):
        described = s.describe(self.folder / "cabinet.fbx", s.described_records())
        self.assertEqual([t["take"] for t in described["takes"]], [t[0] for t in self.recipe.TAKES])
        self.assertEqual(self.recipe.SIZES["CABINET"], (60, 100, 40), "a cabinet a person stands at, in cm")
        self.assertTrue(all(n in self.recipe.SIZES for n, kind, _ in self.recipe.NODES if kind == "Mesh"), "every box sized")


class TestMain(unittest.TestCase):
    """Added: 2026-11-05"""

    def test_without_maya_it_never_reports_green(self):
        with patch.object(s, "find_mayapy", return_value=None), patch.object(s, "export") as export:
            code, said = _run(["--check"])
        self.assertEqual(code, s.CANNOT_RUN)
        self.assertIn("FAIL: no Maya", said)
        self.assertIn("never in the Maya-less CI", said)
        self.assertNotIn("in sync", said)
        export.assert_not_called()

    def test_a_run_whose_export_matches_the_committed_samples_is_in_sync(self):
        """The whole flow over a stand-in producer that hands back the
        committed files."""
        samples = s.records.unity_package() / s.SAMPLES

        def export(found, out_root, mayapy):
            produced = {}
            for recipe in found:
                (out_root / recipe.NAME).mkdir(parents=True)
                names = [p.name for p in (samples / recipe.NAME).glob("*.fbx")]
                for name in names:
                    shutil.copyfile(samples / recipe.NAME / name, out_root / recipe.NAME / name)
                produced[recipe.NAME] = names
            return produced

        with patch.object(s, "find_mayapy", return_value="mayapy"), patch.object(s, "export", side_effect=export) as handed:
            code, said = _run(["--check"])
        self.assertEqual(code, 0, said)
        self.assertIn("in sync: ", said)
        (found, _, _), _ = handed.call_args
        self.assertNotIn("Tasks", [r.NAME for r in found], "a recipe of no DCC is built here, never in mayapy")

    def test_a_recipe_of_no_dcc_is_built_in_this_interpreter(self):
        built = []

        def build(out):
            built.append(out)
            Path(out, "a.json").write_text("{}", encoding="utf-8")
            return ["a.json"]

        recipe = SimpleNamespace(NAME="Here", DESCRIPTION="d", PRODUCER="python", build=build)
        with tempfile.TemporaryDirectory() as tmp:
            produced = s.build_here([recipe], Path(tmp))
            self.assertEqual(produced, {"Here": ["a.json"]})
            self.assertEqual(built, [str(Path(tmp) / "Here")])
            self.assertTrue(Path(tmp, "Here", "a.json").is_file())

    def test_a_sample_folder_no_recipe_makes_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "Shots").mkdir()
            (Path(tmp) / "Gone").mkdir()
            self.assertEqual(s.orphans([_recipe("Shots")], Path(tmp)), ["Gone"])

    @unittest.skipUnless(s.find_mayapy(), "no Maya installed: the real export runs where Maya is")
    def test_the_real_export_matches_the_committed_samples(self):
        """One real run: the recipes in an owned mayapy this run launches. What
        a recipe writes into the current project lands in the run's output: the
        audio sample's composite cache, which the person's default project took
        on every run (seen 2026-12-12)."""
        real, cached = s.export, []

        def export(found, out_root, mayapy):
            produced = real(found, out_root, mayapy)
            cached.extend(Path(out_root).rglob("*_composite.wav"))
            return produced

        with patch.object(s, "export", side_effect=export):
            code, said = _run(["--check"])
        self.assertEqual(code, 0, said)
        self.assertTrue(cached, "the audio sample's composite cache is outside the run's output")


if __name__ == "__main__":
    unittest.main()

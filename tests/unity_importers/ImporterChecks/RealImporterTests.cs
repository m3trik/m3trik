using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using M3trik.Unitytk.Contracts;
using M3trik.Unitytk.Core;
using M3trik.Unitytk.Kernel;
using M3trik.Unitytk.RenderEffects;
using NUnit.Framework;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace M3trik.Unitytk.ImporterChecks
{
    /// <summary>
    /// The package's reading of a delivery's records under the real importers a project may have: glTFast's of a GLB and
    /// Unity's USD importer's of a USDZ, where the package's own tests have a stand-in (<c>GlbStandIn</c>) and none. The
    /// deliveries are the suite's (<c>test_real_importers.py</c>), in <see cref="Deliveries"/>; each test passes with its
    /// numbers, which the suite logs.
    /// </summary>
    public sealed class RealImporterTests
    {
        const string Deliveries = "Assets/ImporterDeliveries/";
        // Meters a place may be off: float32 transforms, six-place records.
        const float Tolerance = 1e-4f;

        [SetUp]
        public void NewScene() => EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

        /// <summary>
        /// A GLB's stated emission strength (<c>KHR_materials_emissive_strength</c>) under glTFast: shown at the factor times
        /// the strength with the reader silent, or at the bare factor with the reader naming the material
        /// (<see cref="RenderEffectsActions.UnappliedStrengthCode"/>), as <c>RenderEffectsActions.UnappliedStrength</c> states.
        /// </summary>
        [Test]
        public void GltfastEmissionStrengthIsShownOrSaid()
        {
            const string path = Deliveries + "Materials.glb", glow = "Glow_MAT";
            GameObject model = Placed(path, "GLTFast", out string importer);
            var stated = DeliveryFile.Read(path).EmissionStrengths.FirstOrDefault(e => e.material == glow);
            Assert.That(stated.material, Is.EqualTo(glow), $"'{path}' states no emission strength for {glow}: nothing to measure");
            Assert.That(Math.Abs(stated.strength - 1.0), Is.GreaterThan(1e-6), $"{glow} states strength 1: nothing to measure");
            var ctx = new OpContext();
            PlacedRecords.Attach(model, ctx);
            Material material = AssetDatabase.LoadAllAssetsAtPath(path).OfType<Material>().FirstOrDefault(m => m.name == glow);
            Assert.That(material, Is.Not.Null, $"{importer} made no material {glow}");
            Color shown = MaterialWriter.EmissionOf(material, RenderPipelineHosts.Current);
            var bare = new Color((float)stated.factor[0], (float)stated.factor[1], (float)stated.factor[2]);
            Color full = bare * (float)stated.strength;
            Issue said = ctx.Issues.Find(i => i.code == RenderEffectsActions.UnappliedStrengthCode);
            string numbers = $"{importer} ({material.shader.name}): {glow} states factor {Rgb(bare)} x strength {N(stated.strength)} = " +
                             $"{Rgb(full)}; it shows {Rgb(shown)} after the reader ran; the reader " +
                             (said == null ? "said nothing" : $"said: {said.message}");
            if (Same(shown, full))
                Assert.That(said, Is.Null, "the importer applied the strength, yet the reader says it did not: " + numbers);
            else if (Same(shown, bare))
                Assert.That(said != null && said.message.Contains($"'{glow}'"), Is.True,
                            "the importer shows the bare factor, and the reader does not name the material: " + numbers);
            else
                Assert.Fail("the importer shows neither the bare factor nor the stated strength: " + numbers);
            Pass(numbers);
        }

        /// <summary>
        /// Each joint of a GLB's <c>articulation</c> record that does not slide lands, under glTFast, where its stated rest
        /// place (<c>t</c>, glTF's frame) puts it through <see cref="GltfFrame.Default"/> in its imported parent's frame:
        /// the X mirror the stand-in assumes, measured on a joint whose X is not 0.
        /// </summary>
        [Test]
        public void GltfastLandsEachJointWhereItsRecordPlacesIt()
        {
            const string path = Deliveries + "ArticulatedRig.glb";
            GameObject model = Placed(path, "GLTFast", out string importer);
            IDictionary<string, object> record = Record(path, "articulation");
            GltfFrame frame = GltfFrame.Default;
            var lines = new List<string>();
            bool mirrored = false;
            foreach (IDictionary<string, object> rig in Dicts(record["rigs"]))
                foreach (IDictionary<string, object> joint in Dicts(rig["joints"]))
                {
                    // A joint that slides rests off its stated place at the file's pose; one that turns keeps it.
                    if (joint.TryGetValue("channels", out object channels)
                        && Dicts(channels).Any(c => ((string)c["channel"]).StartsWith("t", StringComparison.Ordinal)))
                        continue;
                    string name = (string)joint["name"];
                    double[] t = Numbers(joint["t"]);
                    var (x, y, z) = frame.Point(t[0], t[1], t[2]);
                    var local = new Vector3((float)frame.Length(x), (float)frame.Length(y), (float)frame.Length(z));
                    Transform node = Find(model.transform, name);
                    Vector3 want = node.parent.TransformPoint(local);
                    float off = Max(node.position - want);
                    lines.Add($"{name} t {V(t)} -> {V(want)}, landed {V(node.position)}, off {N(off)} m");
                    Assert.That(off, Is.LessThanOrEqualTo(Tolerance), $"{importer} landed {name} off its record's place: " + string.Join("; ", lines));
                    mirrored |= Math.Abs(t[0]) > 1e-3;
                }
            Assert.That(mirrored, Is.True, "no joint held states an X off its parent, so the mirror went unmeasured: " + string.Join("; ", lines));
            var ctx = new OpContext();
            PlacedRecords.Attach(model, ctx);
            Found(ctx);
            Assert.That(model.GetComponentsInChildren<MonoBehaviour>(true).Any(c => c.GetType().Name == "ArticulatedRig"), Is.True, "the rig plays");
            Pass($"{importer}: " + string.Join("; ", lines));
        }

        /// <summary>
        /// The reflection probe a USDZ's <c>lightmaps</c> record places (<see cref="PlacedRecords.Attach"/>) stands under the
        /// model Unity's USD importer made, at the record's place as that importer maps the file's frame, measured on a node
        /// the file places (<c>places.json</c>: the layer's places).
        /// </summary>
        [Test]
        public void UsdImporterHoldsTheProbeWhereTheRecordPlacesIt()
        {
            const string path = Deliveries + "Lightmaps.usdz", node = "Box_A";
            if (!File.Exists(path)) Assert.Ignore($"no '{path}' was delivered");
            GameObject model = Placed(path, "USD", out string importer);
            double[] p = Numbers(((IDictionary<string, object>)Record(path, "lightmaps")["probe"])["position"]);
            var places = (IDictionary<string, object>)Json.Parse(File.ReadAllText(Deliveries + "places.json"), false);
            double[] q = Numbers(places[node]);
            Vector3 landed = model.transform.InverseTransformPoint(Find(model.transform, node).position);
            var want = new Vector3((float)(p[0] * landed.x / q[0]), (float)(p[1] * landed.y / q[1]), (float)(p[2] * landed.z / q[2]));
            var ctx = new OpContext();
            PlacedRecords.Attach(model, ctx);
            string issues = Found(ctx);
            ReflectionProbe[] probes = model.GetComponentsInChildren<ReflectionProbe>(true);
            Assert.That(probes.Length, Is.EqualTo(1), $"the reader placed {probes.Length} probes under {importer}'s model, not one; its issues: {issues}");
            Vector3 at = model.transform.InverseTransformPoint(probes[0].transform.position);
            string numbers = $"{importer}: {node} at {V(q)} in the file landed at {V(landed)}; the record's probe at {V(p)} maps to " +
                             $"{V(want)}; the reader placed it at {V(at)}, off {N(Max(at - want))} m";
            Assert.That(Max(at - want), Is.LessThanOrEqualTo(Tolerance), "the reader placed the probe off the record's place: " + numbers + "; its issues: " + issues);
            Pass(numbers);
        }

        // What the reader said, none of it that an object the record points at is not in the model.
        static string Found(OpContext ctx)
        {
            string issues = string.Join("; ", ctx.Issues.Select(i => $"{i.code}: {i.message}"));
            Assert.That(issues, Does.Not.Contain("carries its id"));
            return issues;
        }

        // The model the importer named by by made of path, placed in the scene; importer: its type's full name.
        static GameObject Placed(string path, string by, out string importer)
        {
            AssetImporter made = AssetImporter.GetAtPath(path);
            Assert.That(made, Is.Not.Null, $"'{path}' was not imported: no importer took it");
            importer = made.GetType().FullName;
            bool real = !(made is ModelImporter) && importer.IndexOf(by, StringComparison.OrdinalIgnoreCase) >= 0;
            Assert.That(real, Is.True, $"'{path}' was imported by {importer}, not the real {by} importer");
            var asset = AssetDatabase.LoadAssetAtPath<GameObject>(path);
            Assert.That(asset, Is.Not.Null, $"{importer} made no model of '{path}'");
            return (GameObject)PrefabUtility.InstantiatePrefab(asset);
        }

        static IDictionary<string, object> Record(string path, string key)
        {
            string text = DeliveryFile.Read(path).Record(key);
            Assert.That(text, Is.Not.Null, $"'{path}' carries no {key} record");
            return (IDictionary<string, object>)Json.Parse(text, false);
        }

        static Transform Find(Transform root, string name)
        {
            Transform[] found = root.GetComponentsInChildren<Transform>(true).Where(t => t.name == name).ToArray();
            Assert.That(found.Length, Is.EqualTo(1), $"{found.Length} nodes named '{name}' under '{root.name}', not one");
            return found[0];
        }

        static IEnumerable<IDictionary<string, object>> Dicts(object list) => ((IList<object>)list).Cast<IDictionary<string, object>>();

        static double[] Numbers(object list) => ((IList<object>)list).Select(v => Convert.ToDouble(v, CultureInfo.InvariantCulture)).ToArray();

        static float Max(Vector3 v) => Mathf.Max(Mathf.Abs(v.x), Mathf.Abs(v.y), Mathf.Abs(v.z));

        // The reader's own measure (UnappliedStrength's): a part in a thousand.
        static bool Same(Color a, Color b)
        {
            for (int i = 0; i < 3; i++)
                if (Mathf.Abs(a[i] - b[i]) > 1e-3f * Mathf.Max(1f, Mathf.Abs(a[i]), Mathf.Abs(b[i]))) return false;
            return true;
        }

        static string N(double v) => v.ToString("0.######", CultureInfo.InvariantCulture);

        static string V(Vector3 v) => $"({N(v.x)}, {N(v.y)}, {N(v.z)})";

        static string V(double[] v) => "(" + string.Join(", ", v.Select(N)) + ")";

        static string Rgb(Color c) => $"({N(c.r)}, {N(c.g)}, {N(c.b)})";

        static void Pass(string numbers)
        {
            Debug.Log("ImporterChecks: " + numbers);
            Assert.Pass(numbers);
        }
    }
}

// The Unity Manifest's demo: the example's sheet and its Maya delivery become a built, playable task.
//
// Segments follow unitytk/docs/manifest.md and tasks.md: Assess, Build, a person's adjustments, a changed sheet,
// then the task played at its own pace. Run by record_demos.py unity_manifest in a windowed editor of its own
// (demos/unity_host.py); the window is driven through UI Toolkit events (pointer down and up on its own buttons,
// chips, menus and rows), its scene changes as a person's would be (Undo-recorded), and read with GrabPixels.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using M3trik.Unitytk.Kernel;
using M3trik.Unitytk.Manifests;
using M3trik.Unitytk.Tools.Manifests;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEditor.UIElements;
using UnityEngine;
using UnityEngine.UIElements;

namespace M3trik.Demos
{
    [InitializeOnLoad]
    public static class UnityManifestDemo
    {
        const string Folder = "Assets/filter_service";
        const string PlanPath = Folder + "/filter_service.plan.json";
        /// <summary>The stage: the Manifest window beside a Scene view, 1280x720, at this spot of the hidden desktop.</summary>
        static readonly RectInt StageRect = new RectInt(40, 80, 1280, 720);
        static readonly Rect WindowRect = new Rect(40, 80, 760, 694);  // its content; its tab above makes 720
        static readonly Rect SceneRect = new Rect(800, 80, 520, 694);

        static DemoStage _stage;

        const string OnlyKey = "m3trik.demo.only";

        static UnityManifestDemo()
        {
            if (string.IsNullOrEmpty(DemoArgs.Work)) return;
            // None stored reads as "" (Unity hands a null default back as an empty string): taken for a stored run, it
            // ran every step on any launch, whatever its scenario or M3TRIK_DEMO_ONLY said.
            string only = SessionState.GetString(OnlyKey, "");
            if (only.Length > 0) Run(only.Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries));  // a run picked up after a domain reload
            else if (DemoArgs.Scenario == "unity_manifest")  // M3TRIK_DEMO_ONLY (record_demos.py --steps): these steps alone (s_setup,s_build,s_play,s_walk)
                Run((Environment.GetEnvironmentVariable("M3TRIK_DEMO_ONLY") ?? "").Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries));
        }

        /// <summary>
        /// Run the steps (<paramref name="only"/> these, by name: a scenario worked on from its console), from where the
        /// last domain left off (SessionState), on the editor's updates.
        /// </summary>
        public static DemoRunner Run(params string[] only)
        {
            var steps = new List<(string, Func<IEnumerator>)>
            {
                ("s_setup", Setup), ("s_assess", Assess), ("s_build", Build), ("s_adjust", Adjust),
                ("s_sheet_changes", SheetChanges), ("s_play", EnterPlay), ("s_walk", Walk),
            };
            if (only.Length > 0) steps = steps.Where(s => only.Contains(s.Item1)).ToList();
            SessionState.SetString(OnlyKey, string.Join(",", steps.Select(s => s.Item1)));
            // A shader variant compiles before the frame that first draws it (the ghost's on the door): compiled while a
            // frame is captured, the part was skipped on it. This editor session's own setting, never saved.
            ShaderUtil.allowAsyncCompilation = false;
            _stage = null;  // a run's stage is its own
            return new DemoRunner(steps);
        }

        /// <summary>A segment starts with nothing selected, in the table or the scene.</summary>
        static void ClearSelection()
        {
            Tree.ClearSelection();
            Selection.activeObject = null;
        }

        // ---- what the steps share -----------------------------------------------------------------------------
        static ManifestWindow Window => Resources.FindObjectsOfTypeAll<ManifestWindow>().FirstOrDefault();
        // The Scene view the setup made: the one floating (the layout's own are docked in the main window).
        static SceneView SceneWindow => Resources.FindObjectsOfTypeAll<SceneView>().FirstOrDefault(s => !s.docked);
        static Manifest TheManifest => AssetDatabase.LoadAssetAtPath<Manifest>(Folder + "/filter_service.manifest.asset");
        static VisualElement Root => Window.rootVisualElement;

        static DemoStage Stage
        {
            get
            {
                if (_stage == null)
                {
                    _stage = new DemoStage(Path.Combine(DemoArgs.Work, "frames"), StageRect);
                    _stage.Windows.Add(Window);
                    _stage.Windows.Add(SceneWindow);
                }
                return _stage;
            }
        }

        static void Log(string evt, params object[] pairs) => DemoLog.Write(evt, pairs);

        static T Q<T>(string name = null, string className = null) where T : VisualElement => Root.Q<T>(name, className);

        static Button FootButton(string name) => Root.Q<Button>(name);

        /// <summary>A toolbar button by its words: its own text, or a view menu's name label (Select, Expand, Collapse...).</summary>
        static ToolbarButton MenuButton(string text)
        {
            List<ToolbarButton> buttons = Root.Query<ToolbarButton>().ToList();
            string Words(ToolbarButton b) => !string.IsNullOrEmpty(b.text) ? b.text : b.Q<Label>(className: "manifest__view-menu-text")?.text ?? "";
            ToolbarButton found = buttons.FirstOrDefault(b => Words(b).StartsWith(text, StringComparison.Ordinal));
            if (found == null)
                throw new InvalidOperationException($"no toolbar button '{text}': {string.Join(", ", buttons.Select(Words).Where(w => w.Length > 0))}");
            return found;
        }

        /// <summary>The table's row of a line, as <see cref="RowOf"/> finds it; where it is not shown, an error naming the step's lines.</summary>
        static VisualElement Row(string step, string object_ = null)
        {
            VisualElement row = RowOf(step, object_);
            if (row != null) return row;
            ManifestLines.Line head = Window.Lines.FirstOrDefault(l => l.step == step);
            string named = head == null ? "no such step" : string.Join(", ", head.rows.Select(r => r.description));
            throw new InvalidOperationException($"no row {step} '{object_ ?? "(its step)"}' shown; its lines: {named}");
        }

        /// <summary>Every line the window shows, its step, its object and its chips: what a walk's lookups find.</summary>
        static void LogLines(string evt)
            => Log(evt, "lines", Window.Lines.SelectMany(l => new[] { l }.Concat(l.rows))
                                       .Select(l => $"{l.step}|{(l.IsStep ? "" : l.description)}|{string.Join(",", l.tokens.Select(t => t.label))}")
                                       .ToList());

        /// <summary>An entry of the window's open menu, by its words.</summary>
        static VisualElement MenuItem(string text)
            => Root.Query<VisualElement>(className: "window-menu__item").ToList()
                   .FirstOrDefault(i => i.Query<Label>().ToList().Any(l => l.text == text));

        static MultiColumnTreeView Tree => Root.Q<MultiColumnTreeView>();

        /// <summary>The table's row of a line (a step's: row -1), as it is drawn now; null where it is not shown.</summary>
        static VisualElement RowOf(string step, string object_ = null)
        {
            MultiColumnTreeView tree = Tree;
            for (int i = 0; i < 200; i++)
            {
                ManifestLines.Line line;
                try
                {
                    line = tree.GetItemDataForIndex<ManifestLines.Line>(i);
                }
                catch (ArgumentOutOfRangeException)
                {
                    break;
                }
                if (line == null) break;
                bool match = line.step == step && (object_ == null ? line.IsStep : !line.IsStep && line.description == object_);
                if (match) return tree.GetRootElementForIndex(i);
            }
            return null;
        }

        static VisualElement CellOf(VisualElement row, string column)
        {
            // A row's cells stand in its columns' order; the column's own header says where.
            Column col = Tree.columns[column];
            int index = Tree.columns.IndexOf(col);
            var cells = row.Query<VisualElement>(className: "unity-multi-column-view__cell").ToList();
            return index >= 0 && index < cells.Count ? cells[index] : row;
        }

        static Label Chip(VisualElement row, string text)
            => row.Query<Label>(className: "manifest-chip").ToList().FirstOrDefault(c => c.text.Replace("<s>", "").Replace("</s>", "").StartsWith(text, StringComparison.Ordinal));

        static ScrollView Detail => Root.Q<ScrollView>(className: "manifest__detail");

        static Button DetailButton(string text, Func<VisualElement, bool> where = null)
            => Detail.Query<Button>().ToList().FirstOrDefault(b => b.text == text && (where == null || where(b)));

        static string Summary => Root.Q<Label>("summary").text;

        static IEnumerator Click(VisualElement element, double seconds = 0.5, double hold = 0.3, Vector2? at = null)
        {
            if (element == null) throw new InvalidOperationException("nothing to click: the element is not shown");
            yield return Stage.Click(Window, element, at, seconds, hold);
        }

        /// <summary>Open a toolbar menu and pick one of its entries, a click each.</summary>
        static IEnumerator Menu(string button, string entry)
        {
            yield return Click(MenuButton(button), 0.5, 0.4);
            yield return Click(MenuItem(entry), 0.4, 0.2);
        }

        static IEnumerator Settle(double seconds) => Stage.Settle(seconds);

        static void TableLook()
        {
            // The table's columns sized for a 760-pixel window, as a person drags their dividers.
            MultiColumnTreeView tree = Tree;
            tree.columns["step"].width = 72;
            tree.columns["status"].width = 92;
            tree.columns["section"].width = 104;
            tree.columns["description"].width = 112;
            tree.columns["objects"].width = 64;
        }

        // ---- s_setup: the project's scene and manifest, the windows on the stage (not recorded) -------------------
        static IEnumerator Setup()
        {
            // This project's own setting: a shader is compiled before it draws, so no view shows its cyan stand-in.
            EditorSettings.asyncShaderCompilation = false;
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var plan = AssetDatabase.LoadAssetAtPath<TextAsset>(PlanPath);
            if (plan == null) throw new FileNotFoundException("the staged plan is not in the project: " + PlanPath);
            // A new manifest every run, as a project the plan was just staged into has: a kept project's (UNITYTK_PRESERVE)
            // would bring its last run's edits.
            if (TheManifest != null) AssetDatabase.DeleteAsset(AssetDatabase.GetAssetPath(TheManifest));
            Manifest manifest = ManifestsActions.Create(plan, new OpContext());
            Lighting(manifest);
            EditorSceneManager.SaveScene(scene, manifest.scene);
            // The task's own choices over the kit's defaults: a page on the placard for every step (its voice line), and
            // no debug tools (their F1 panel would be in frame).
            var settings = (M3trik.Unitytk.Kits.Tasks.TaskSettings)ManifestsActions.AddSettings(manifest, typeof(M3trik.Unitytk.Kits.Tasks.TaskSettings), new OpContext());
            settings.pages = M3trik.Unitytk.Kits.Tasks.PlacardPages.EveryStep;
            settings.debugTools = false;
            // Its highlights are the kit's defaults, the DCC tool's look (USER 11-29: "Drop it, match the DCC"): no neutral
            // base under a full glow, so the blue is added over each part's own colours, as a delivery shows it.
            EditorUtility.SetDirty(settings);
            AssetDatabase.SaveAssets();

            // The stage's own Scene view, floating. No window is closed: a closed window writes its place to the
            // machine-wide editor preferences, which every editor here reads.
            var sceneView = ScriptableObject.CreateInstance<SceneView>();
            sceneView.titleContent = new GUIContent("Scene");
            sceneView.Show();
            ManifestWindow window = ManifestWindow.Open();
            window.position = WindowRect;
            sceneView.position = SceneRect;
            window.Manifest = manifest;
            yield return new DemoPause(1.0);
            window.position = WindowRect;
            sceneView.position = SceneRect;
            yield return new DemoPause(0.5);
            TableLook();
            Tree.CollapseAll();  // as a window opened for the first time shows it
            ClearSelection();
            FrameDelivery(sceneView, manifest);
            yield return new DemoPause(0.5);
            Log("setup", "manifest", AssetDatabase.GetAssetPath(manifest), "scene", manifest.scene, "summary", Summary,
                "build", FootButton("build").text, "window", DemoStage.ViewRect(window), "sceneView", DemoStage.ViewRect(sceneView));
        }

        /// <summary>
        /// The scene's light is the delivery's own: its room's overhead fixtures, a spot light each along its lens,
        /// as the FBX carries them (logged as they arrive). Until the room's light is generated (<see cref="BakeLighting"/>,
        /// once the delivery stands in the scene) a flat ambient stands for its bounce; no sky lights or reflects in a
        /// closed room.
        /// </summary>
        static void Lighting(Manifest manifest)
        {
            RenderSettings.ambientMode = UnityEngine.Rendering.AmbientMode.Flat;
            RenderSettings.ambientLight = (new Color(1f, 0.927f, 0.875f) * 0.16f).gamma;  // linear in Maya; sRGB here
            RenderSettings.skybox = null;
            RenderSettings.reflectionIntensity = 0.5f;
            string model = AssetDatabase.GetAssetPath(manifest.delivery);
            var importer = AssetImporter.GetAtPath(model) as ModelImporter;
            if (importer != null && !importer.generateSecondaryUV)
            {
                // Lightmap UVs for the room (BakeLighting): its own UVs tile its photographed surfaces.
                importer.generateSecondaryUV = true;
                importer.SaveAndReimport();
            }
            Log("lights_import", "model", model, "importLights", importer != null && importer.importLights,
                "lightmapUVs", importer != null && importer.generateSecondaryUV);
            foreach (Light light in manifest.delivery.GetComponentsInChildren<Light>(true))
                Log("light", "name", light.name, "type", light.type.ToString(), "intensity", light.intensity, "range", light.range,
                    "spot", light.spotAngle, "inner", light.innerSpotAngle, "color", light.color, "shadows", light.shadows.ToString(),
                    "bake", light.lightmapBakeType.ToString(), "at", light.transform.position, "forward", light.transform.forward,
                    "enabled", light.enabled);
            Reflections(manifest);
            var pipeline = UnityEngine.Rendering.GraphicsSettings.currentRenderPipeline;
            if (pipeline != null)
            {
                var asset = new SerializedObject(pipeline);
                Log("pipeline", "asset", pipeline.name,
                    "additionalMode", asset.FindProperty("m_AdditionalLightsRenderingMode")?.intValue,
                    "perObject", asset.FindProperty("m_AdditionalLightsPerObjectLimit")?.intValue,
                    "additionalShadows", asset.FindProperty("m_AdditionalLightShadowsSupported")?.boolValue,
                    "shadowAtlas", asset.FindProperty("m_AdditionalLightsShadowmapResolution")?.intValue,
                    "shadowDistance", asset.FindProperty("m_ShadowDistance")?.floatValue);
                foreach (string guid in AssetDatabase.FindAssets("t:ScriptableRendererData"))
                {
                    var data = AssetDatabase.LoadAssetAtPath<ScriptableObject>(AssetDatabase.GUIDToAssetPath(guid));
                    SerializedProperty features = data != null ? new SerializedObject(data).FindProperty("m_RendererFeatures") : null;
                    var names = new List<string>();
                    for (int i = 0; features != null && i < features.arraySize; i++)
                    {
                        UnityEngine.Object feature = features.GetArrayElementAtIndex(i).objectReferenceValue;
                        if (feature != null) names.Add(feature.name + ":" + feature.GetType().Name);
                    }
                    Log("renderer", "asset", data != null ? data.name : guid, "features", names);
                }
            }
        }

        /// <summary>
        /// What the room reflects: with no sky, a metal (the brass key and screws, the steel latch) reflects black and
        /// reads as a dark smudge. A reflection probe over the room's box, baked once from a copy of the delivery placed
        /// for it and taken away after, as a person sets up a scene's reflections; box projected, so a part reflects the
        /// walls where they stand.
        /// </summary>
        static void Reflections(Manifest manifest)
        {
            var copy = (GameObject)UnityEngine.Object.Instantiate(manifest.delivery);
            try
            {
                Bounds Of(params string[] names)
                {
                    var found = new Bounds();
                    bool any = false;
                    foreach (Transform part in copy.GetComponentsInChildren<Transform>())
                        if (names.Contains(part.name))
                            foreach (Renderer r in part.GetComponentsInChildren<Renderer>())
                            {
                                if (!any) found = r.bounds; else found.Encapsulate(r.bounds);
                                any = true;
                            }
                    if (!any) throw new InvalidOperationException("the delivery has none of " + string.Join(", ", names) + " to set the room's reflections by");
                    return found;
                }
                Bounds room = Of("WALL", "FLOOR", "CEILING"), work = Of("UNIT", "CART");
                // A baked probe draws only what is flagged for it: unflagged, it held the clear colour alone, a blue
                // that turned brass green.
                foreach (Transform part in copy.GetComponentsInChildren<Transform>(true))
                    GameObjectUtility.SetStaticEditorFlags(part.gameObject, StaticEditorFlags.ReflectionProbeStatic);
                var probe = new GameObject("Room Reflections").AddComponent<ReflectionProbe>();
                probe.clearFlags = UnityEngine.Rendering.ReflectionProbeClearFlags.SolidColor;  // the room closes every way
                probe.backgroundColor = Color.black;
                probe.transform.position = new Vector3(work.center.x, 1.4f, work.center.z);  // where the work's metals are seen from
                probe.size = room.size;
                probe.center = room.center - probe.transform.position;
                probe.boxProjection = true;
                probe.mode = UnityEngine.Rendering.ReflectionProbeMode.Custom;
                probe.resolution = 256;
                probe.hdr = true;
                string path = Folder + "/RoomReflections.exr";
                bool baked = Lightmapping.BakeReflectionProbe(probe, path);
                AssetDatabase.ImportAsset(path);
                probe.customBakedTexture = AssetDatabase.LoadAssetAtPath<Cubemap>(path);
                Log("reflections", "baked", baked, "at", probe.transform.position, "room", room.center, "size", room.size,
                    "texture", probe.customBakedTexture != null);
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(copy);
            }
        }

        // A fixture lens's brightness over its delivered emission (1, the lamp's colour), and the share of the delivery's
        // spot lights' strength kept real-time.
        const float LensGlow = 17f, SpotShare = 0.25f;

        // What the room's light is baked for: its shell, and what stands still in it.
        static readonly string[] Shell = { "WALL", "FLOOR", "CEILING" };
        static readonly string[] Still = { "UNIT", "CART", "SERVICES", "FILTER_SLOT" };

        /// <summary>
        /// The room's light, generated as a person lights a scene once its model stands in it (Lighting > Generate
        /// Lighting): the room and what stands still in it bounce light onto each other and shade where they meet, kept in
        /// lightmaps; the delivery's lights stay real-time for what moves (Baked Indirect), which reads the room's light
        /// from probes. Real-time light alone leaves a room flat: no bounce, no contact shadow (USER 11-28 night: "the
        /// environment needs to be truly photo-real").
        /// </summary>
        static void BakeLighting()
        {
            DateTime started = DateTime.UtcNow;
            int mapped = 0;
            var room = new Bounds();
            bool any = false;
            var lenses = new HashSet<Material>();
            foreach (MeshRenderer renderer in UnityEngine.Object.FindObjectsByType<MeshRenderer>(FindObjectsInactive.Exclude, FindObjectsSortMode.None))
            {
                string name = renderer.gameObject.name;
                bool shell = Shell.Contains(name);
                if (!shell && !Still.Contains(name) && !name.StartsWith("LIGHT_", StringComparison.Ordinal)) continue;
                GameObjectUtility.SetStaticEditorFlags(renderer.gameObject, StaticEditorFlags.ContributeGI | StaticEditorFlags.ReflectionProbeStatic);
                renderer.receiveGI = ReceiveGI.Lightmaps;
                renderer.scaleInLightmap = shell ? 1f : 2f;
                mapped++;
                if (shell)
                {
                    if (!any) room = renderer.bounds; else room.Encapsulate(renderer.bounds);
                    any = true;
                }
                // A fixture's lit lens lights the room as the area it is, at a lens's brightness (LensGlow: at 60 the room
                // was blown out, the orange door washed yellow; at 11 it was dim; at 1, its delivered value, a cave), in
                // white: a camera balances to its lamps, and the lamp's own warm colour turned the concrete yellow-green.
                foreach (Material material in renderer.sharedMaterials)
                    if (material != null && material.IsKeywordEnabled("_EMISSION") && material.HasProperty("_EmissionColor")
                        && lenses.Add(material))
                    {
                        Color lens = material.GetColor("_EmissionColor");
                        material.SetColor("_EmissionColor", Color.white * LensGlow);
                        material.globalIlluminationFlags = MaterialGlobalIlluminationFlags.BakedEmissive;
                        EditorUtility.SetDirty(material);
                        Log("bake_emissive", "renderer", name, "material", material.name, "was", lens.ToString(), "glow", LensGlow);
                    }
            }
            if (!any) throw new InvalidOperationException("the scene holds no room to light: the delivery is not placed");
            // The delivery's spot lights stay for what moves (its real-time light and shadow), at a share of their strength:
            // the lenses' baked light is the room's, soft-edged as an area's is (at full strength the spots drew the services'
            // shadows across the wall and the door, hard-edged).
            foreach (Light light in UnityEngine.Object.FindObjectsByType<Light>(FindObjectsInactive.Exclude, FindObjectsSortMode.None))
            {
                light.lightmapBakeType = LightmapBakeType.Mixed;
                light.intensity *= SpotShare;
            }

            // Where what moves reads the room's light from: a grid of probes through the room, clear of its shell.
            var probes = new GameObject("Room Probes").AddComponent<LightProbeGroup>();
            var spots = new List<Vector3>();
            Vector3 lo = room.min + Vector3.one * 0.35f, hi = room.max - Vector3.one * 0.35f;
            for (int x = 0; x < 6; x++)
                for (int y = 0; y < 4; y++)
                    for (int z = 0; z < 5; z++)
                        spots.Add(new Vector3(Mathf.Lerp(lo.x, hi.x, x / 5f), Mathf.Lerp(lo.y, hi.y, y / 3f), Mathf.Lerp(lo.z, hi.z, z / 4f)));
            // And where the work is, closer set: inside the cabinet's front, before its opening, and on the way to the eyes
            // (the room's grid stands 1.4 m apart, none of it in the cabinet: a filter seated in it read near black beside
            // the lit panel behind it).
            Bounds unit = PartsBounds("UNIT");
            GameObject viewpoint = GameObject.Find("VIEW_FRONT");
            foreach (float x in new[] { -0.2f, 0f, 0.2f })
                foreach (float y in new[] { unit.min.y + 0.15f, unit.center.y, unit.max.y - 0.3f })
                {
                    spots.Add(new Vector3(unit.center.x + x, y, unit.max.z - 0.08f));
                    spots.Add(new Vector3(unit.center.x + x * 2.5f, y, unit.max.z + 0.25f));
                }
            if (viewpoint != null)
            {
                Vector3 eyes = viewpoint.transform.position + Vector3.up * 1.6f;
                Vector3 opening = new Vector3(unit.center.x, unit.center.y, unit.max.z);
                Vector3 across = Vector3.Cross(Vector3.up, (opening - eyes).normalized);
                foreach (float along in new[] { 0.3f, 0.55f, 0.8f })
                {
                    Vector3 at = Vector3.Lerp(opening, eyes, along);
                    spots.Add(at);
                    spots.Add(at + across * 0.4f);
                    spots.Add(at - across * 0.4f);
                    spots.Add(at + Vector3.down * 0.45f);
                }
            }
            probes.probePositions = spots.ToArray();

            var settings = new LightingSettings
            {
                name = "Room Lighting",
                bakedGI = true,
                realtimeGI = false,
                mixedBakeMode = MixedLightingMode.IndirectOnly,
                lightmapper = LightingSettings.Lightmapper.ProgressiveGPU,
                lightmapResolution = 30f,
                lightmapMaxSize = 2048,
                lightmapPadding = 4,
                lightmapCompression = LightmapCompression.None,
                directionalityMode = LightmapsMode.NonDirectional,
                ao = true,
                aoMaxDistance = 0.6f,
                aoExponentIndirect = 1.4f,
                aoExponentDirect = 0.5f,
                directSampleCount = 32,
                indirectSampleCount = 512,
                environmentSampleCount = 128,
                maxBounces = 4,
                filteringMode = LightingSettings.FilterMode.Auto,
            };
            AssetDatabase.CreateAsset(settings, Folder + "/RoomLighting.lighting");
            Lightmapping.lightingSettings = settings;
            EditorSceneManager.SaveOpenScenes();
            bool baked = Lightmapping.Bake();
            // What the room reflects, captured again now it is lit: the probe set up with the scene saw the room by its
            // spot lights alone, far darker than it now stands, and a metal facing the room (a seated filter's flange,
            // the ducts) reflected that dark room.
            ReflectionProbe mirror = UnityEngine.Object.FindFirstObjectByType<ReflectionProbe>();
            bool mirrored = false;
            if (mirror != null)
            {
                string path = Folder + "/RoomReflections.exr";
                mirrored = Lightmapping.BakeReflectionProbe(mirror, path);
                AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceUpdate);
                mirror.customBakedTexture = AssetDatabase.LoadAssetAtPath<Cubemap>(path);
                RenderSettings.reflectionIntensity = 1f;
            }
            EditorSceneManager.MarkSceneDirty(EditorSceneManager.GetActiveScene());
            EditorSceneManager.SaveOpenScenes();
            Log("reflections_relit", "probe", mirror != null ? mirror.name : "none", "baked", mirrored);
            Log("lighting_baked", "ok", baked, "seconds", (DateTime.UtcNow - started).TotalSeconds, "renderers", mapped,
                "lightmaps", LightmapSettings.lightmaps.Length, "probes", spots.Count, "room", room.size,
                "floor", GameObject.Find("FLOOR")?.GetComponent<MeshRenderer>()?.lightmapIndex,
                "wall", GameObject.Find("WALL")?.GetComponent<MeshRenderer>()?.lightmapIndex);
        }

        /// <summary>
        /// The Scene view on where the delivery will stand: the unit and its cart, from the front. The room and the
        /// services along its ceiling are left out of what is framed: they span the room, and a view that fits them
        /// stands outside its walls.
        /// </summary>
        static void FrameDelivery(SceneView view, Manifest manifest)
        {
            var bounds = new Bounds(Vector3.zero, Vector3.zero);
            bool any = false;
            foreach (MeshFilter mesh in manifest.delivery.GetComponentsInChildren<MeshFilter>())
            {
                string name = mesh.gameObject.name;
                if (mesh.sharedMesh == null || Shell.Contains(name) || name == "SERVICES" || name.StartsWith("LIGHT_", StringComparison.Ordinal)) continue;
                Bounds local = mesh.sharedMesh.bounds;
                Matrix4x4 to = mesh.transform.localToWorldMatrix;
                foreach (Vector3 corner in Corners(local))
                {
                    Vector3 at = to.MultiplyPoint3x4(corner);
                    if (!any) bounds = new Bounds(at, Vector3.zero);
                    else bounds.Encapsulate(at);
                    any = true;
                }
            }
            Vector3 centre = bounds.center + new Vector3(0f, 0.05f, 0f);
            Quaternion facing = Quaternion.Euler(14f, 192f, 0f);
            view.LookAt(centre, facing, bounds.extents.magnitude * 1.05f, false, true);
            view.showGrid = false;
            view.drawGizmos = false;  // the kit's helpers' icons (a voice's speaker at the origin) off; handles still draw
            Log("frame", "bounds", bounds.center, "size", bounds.size);
        }

        static IEnumerable<Vector3> Corners(Bounds b)
        {
            for (int i = 0; i < 8; i++)
                yield return new Vector3((i & 1) == 0 ? b.min.x : b.max.x, (i & 2) == 0 ? b.min.y : b.max.y, (i & 4) == 0 ? b.min.z : b.max.z);
        }

        // ---- assess --------------------------------------------------------------------------------------------
        static IEnumerator Assess()
        {
            DemoStage stage = Stage;
            stage.Begin("assess", "The plan, assessed");
            stage.CursorVisible = false;
            stage.Say("The Manifest window, open on the plan staged from the sheet and the delivery");
            stage.Wait(1.3);
            stage.CursorVisible = true;
            stage.Cursor = new Vector2(StageRect.x + 400, StageRect.y + 420);
            stage.Say("Assess checks every row against the open scene; it changes nothing");
            yield return Click(FootButton("assess"), 0.6, 0.7);
            stage.Say("Expand: each step's objects, each behavior a chip in its state's colour");
            yield return Menu("Expand", "All");
            TableLook();
            LogLines("lines_assessed");
            stage.Wait(1.2);
            VisualElement filter = Row("B01", "FILTER");
            stage.Say("Nothing is built yet; teal is keyed in the delivery, made in Maya");
            yield return stage.Glide(Window, DemoStage.PointOf(Chip(filter, "Hide")), 0.6);
            stage.Wait(1.4);
            stage.Say("Build counts its work: five steps to build");
            yield return stage.Glide(Window, DemoStage.PointOf(FootButton("build")), 0.6);
            stage.Wait(1.4);
            Log("assessed", "summary", Summary, "build", FootButton("build").text, "rows", Window.Lines.Count);
        }

        // ---- build ---------------------------------------------------------------------------------------------
        static IEnumerator Build()
        {
            DemoStage stage = Stage;
            ClearSelection();
            stage.Begin("build", "From a sheet to a built scene");
            stage.Say("Build places the delivery and builds every row it can");
            yield return Click(FootButton("build"), 0.4, 0.2);
            yield return Settle(0.6);
            BakeLighting();  // the scene's own lighting, generated now its model stands in it
            // Said as the light lands: the lit scene and the built table read as one event, the build done.
            stage.Say("Every row built: a check down the table, the delivery in the scene");
            yield return Settle(0.4);
            foreach (Light light in UnityEngine.Object.FindObjectsByType<Light>(FindObjectsInactive.Include, FindObjectsSortMode.None))
                Log("scene_light", "name", light.name, "type", light.type.ToString(), "intensity", light.intensity, "range", light.range,
                    "shadows", light.shadows.ToString(), "at", light.transform.position, "active", light.isActiveAndEnabled);
            if (RowOf("A01", "LATCH") == null) yield return Menu("Expand", "All");
            TableLook();
            stage.Wait(1.8);
            Log("built", "summary", Summary, "build", FootButton("build").text);
            LogLines("lines_built");
            stage.Say("Select a row: a card for each of its behaviors, with what it built");
            yield return Click(CellOf(Row("A01", "LATCH"), "description"), 0.7, 0.3);
            stage.Wait(1.6);
            // The part the row's take is set off by: its target on the latch.
            Button select = DetailButton("Select", b => b.parent.Q<Label>()?.text.StartsWith("Target", StringComparison.Ordinal) == true)
                            ?? DetailButton("Select");
            Detail.ScrollTo(select);
            yield return null;
            stage.Say("Select frames its part in the scene");
            bool hidden = UnityEditor.Tools.hidden;
            UnityEditor.Tools.hidden = true;  // the part framed, not the move tool's handle over it
            try
            {
                yield return Click(select, 0.7, 0.1);
                yield return Settle(0.8);
                stage.Say("Scroll back: the latch's target, on the door it opens");
                yield return SceneScroll(6, 30f);
                stage.Wait(1.2);
            }
            finally
            {
                UnityEditor.Tools.hidden = hidden;
            }
        }

        /// <summary>
        /// Turn the mouse wheel over the Scene view, <paramref name="turns"/> quick turns back (<paramref name="delta"/> each,
        /// as a fast wheel or a touchpad sends): its own zoom.
        /// </summary>
        static IEnumerator SceneScroll(int turns, float delta)
        {
            DemoStage stage = Stage;
            SceneView view = SceneWindow;
            Vector2 middle = new Vector2(view.position.width / 2f, view.position.height / 2f);
            yield return stage.Glide(view, SceneToPanel(view, middle), 0.5);
            for (int i = 0; i < turns; i++)
            {
                view.SendEvent(new Event { type = EventType.ScrollWheel, mousePosition = middle, delta = new Vector2(0f, delta) });
                for (int beat = 0; beat < 3; beat++)
                {
                    yield return new DemoPause(1.0 / stage.Fps);
                    stage.Frame();
                }
            }
        }

        // ---- adjust --------------------------------------------------------------------------------------------
        static IEnumerator Adjust()
        {
            DemoStage stage = Stage;
            ClearSelection();
            Transform view = GameObject.Find("VIEW_FRONT").transform;
            FrameAround(SceneWindow, view);
            stage.Begin("adjust", "Adjusted here, kept by Build");
            stage.Say("IN_01 brings the user to the delivery's viewpoint in front of the unit");
            yield return Click(CellOf(RowOf("IN_01", "VIEW_FRONT"), "description"), 0.6, 0.2);
            Selection.activeTransform = view;
            // The editor's current tool is left as it is (Move, by default): the drag below needs its move handle.
            if (UnityEditor.Tools.current != Tool.Move) Log("tool", "current", UnityEditor.Tools.current.ToString());
            yield return null;
            stage.Wait(1.2);
            Vector3 was = view.position;
            Vector3 facing = Vector3.ProjectOnPlane(view.forward, Vector3.up).normalized;
            Vector3 goal = was - facing * StepBack;
            // The move handle's own arrow along the viewpoint's facing: its local Z, or the world's, as the tool shows it.
            Vector3 axis = UnityEditor.Tools.pivotRotation == PivotRotation.Local ? view.forward : Vector3.forward;
            stage.Say("Drag it a step back, for a wider view: its row reads adjusted here");
            yield return SceneDrag(view, axis, goal, 1.2);
            yield return Settle(0.8);
            Log("adjusted", "from", was, "to", view.position, "label", RowLabel("IN_01", "VIEW_FRONT"), "summary", Summary);
            stage.Say("Turn a behavior off for one object: the sheet is left as it is");
            yield return Click(Chip(RowOf("B01", "SCREW_4"), "Highlight"), 0.6, 0.4);
            yield return Click(MenuItem("Turn Off for 'SCREW_4'"), 0.4, 0.2);
            stage.Wait(0.9);
            stage.Say("Build keeps the viewpoint where it was put, with Revert to put it back");
            yield return Click(FootButton("build"), 0.6, 0.2);
            yield return Settle(0.4);
            Button revert = DetailButton("Revert");  // the row stays selected over the build: its card holds the moved viewpoint
            if (revert != null)
            {
                Detail.ScrollTo(revert);
                yield return null;
                yield return stage.Glide(Window, DemoStage.PointOf(revert), 0.6);
            }
            stage.Wait(1.2);
            Log("kept", "at", view.position, "label", RowLabel("IN_01", "VIEW_FRONT"), "summary", Summary, "revert", revert != null);
            if (revert != null)
            {
                // Put back: the task is played from where the delivery has the viewpoint.
                stage.Say("Revert puts the viewpoint back where the delivery has it");
                yield return Click(revert, 0.3, 0.2);
                yield return Settle(0.4);
                stage.Wait(1.0);
                Log("reverted", "at", view.position, "label", RowLabel("IN_01", "VIEW_FRONT"), "summary", Summary);
            }
        }

        /// <summary>How far back the viewpoint is moved, in metres: a step.</summary>
        const float StepBack = 0.6f;

        /// <summary>The Scene view from above and to the side, on the unit, its cart and <paramref name="helper"/>.</summary>
        static void FrameAround(SceneView view, Transform helper)
        {
            Bounds bounds = PartsBounds("UNIT", "CART");
            bounds.Encapsulate(helper.position);
            bounds.Encapsulate(helper.position - Vector3.ProjectOnPlane(helper.forward, Vector3.up).normalized * StepBack);
            view.LookAt(bounds.center, Quaternion.Euler(32f, 228f, 0f), bounds.extents.magnitude * 1.1f, false, true);
        }

        /// <summary>Each renderer's bounds under the parts <paramref name="names"/> names.</summary>
        static List<Bounds> PartsEach(params string[] names)
        {
            var each = new List<Bounds>();
            foreach (string name in names)
            {
                GameObject part = GameObject.Find(name);
                if (part != null) each.AddRange(part.GetComponentsInChildren<Renderer>().Select(r => r.bounds));
            }
            return each;
        }

        /// <summary>
        /// Where the eyes turn: side to side, toward <paramref name="centre"/>; up and down, to the middle of the angles
        /// the corners of <paramref name="parts"/> stand at, so the unit's top and the cart's nearer top both sit in the
        /// view (the cart's top is nearer than the unit, so it stands lower in the view than its place in a box says).
        /// </summary>
        static Vector3 AimAt(Transform eyes, Vector3 centre, List<Bounds> parts)
        {
            float lo = float.MaxValue, hi = float.MinValue;
            foreach (Bounds part in parts)
                foreach (Vector3 corner in Corners(part))
                {
                    Vector3 to = corner - eyes.position;
                    float pitch = Mathf.Atan2(to.y, new Vector2(to.x, to.z).magnitude) * Mathf.Rad2Deg;
                    lo = Mathf.Min(lo, pitch);
                    hi = Mathf.Max(hi, pitch);
                }
            Vector3 way = centre - eyes.position;
            float yaw = Mathf.Atan2(way.x, way.z) * Mathf.Rad2Deg;
            return eyes.position + Quaternion.Euler(-(lo + hi) / 2f, yaw, 0f) * Vector3.forward;
        }

        static Bounds PartsBounds(params string[] names)
        {
            var bounds = new Bounds();
            bool any = false;
            foreach (string name in names)
            {
                GameObject part = GameObject.Find(name);
                if (part == null) continue;
                foreach (Renderer renderer in part.GetComponentsInChildren<Renderer>())
                {
                    if (!any) bounds = renderer.bounds;
                    else bounds.Encapsulate(renderer.bounds);
                    any = true;
                }
            }
            if (!any) throw new InvalidOperationException("none of " + string.Join(", ", names) + " is in the scene");
            return bounds;
        }

        static string RowLabel(string step, string object_)
        {
            foreach (ManifestLines.Line line in Window.Lines)
                if (line.step == step)
                    foreach (ManifestLines.Line row in line.rows)
                        if (row.description == object_) return row.label;
            return null;
        }

        /// <summary>
        /// Drag the selected object's move handle along <paramref name="axis"/> until it stands at <paramref name="goal"/>, as a
        /// person drags it: the Scene view's own IMGUI mouse events on its handle, the drawn pointer following.
        /// </summary>
        static IEnumerator SceneDrag(Transform part, Vector3 axis, Vector3 goal, double seconds)
        {
            DemoStage stage = Stage;
            SceneView view = SceneWindow;
            DemoStage.Read(view, out _, out _);  // a repaint: the handle laid out where it stands now
            Vector2 at = SceneGui(view, part.position);
            Vector2 projected = (SceneGui(view, part.position + axis * 0.01f) - at).normalized;
            Vector2 along = HandleArrow(view, at, projected, 38f);
            Vector2 grab = at + along * 38f;
            // As far along the arrow as the goal lies along the axis, in the view's pixels.
            float pixels = Vector2.Dot(SceneGui(view, goal) - at, projected) / Mathf.Max(0.2f, Vector2.Dot(along, projected));
            Vector2 end = grab + along * pixels;
            Log("drag", "projected", projected, "arrow", along, "pixels", pixels);
            yield return stage.Glide(view, SceneToPanel(view, grab), 0.6);
            SendScene(view, EventType.MouseMove, grab, Vector2.zero);
            SendScene(view, EventType.MouseDown, grab, Vector2.zero);
            stage.Pressed = true;
            stage.Frame(2);
            int beats = Math.Max(2, (int)Math.Round(seconds * stage.Fps));
            Vector2 last = grab;
            for (int i = 1; i <= beats; i++)
            {
                float t = i / (float)beats;
                Vector2 p = Vector2.Lerp(grab, end, t * t * (3f - 2f * t));
                SendScene(view, EventType.MouseDrag, p, p - last);
                last = p;
                stage.Cursor = DemoStage.ToDesktop(view, SceneToPanel(view, p));
                yield return null;
                stage.Frame();
            }
            SendScene(view, EventType.MouseUp, last, Vector2.zero);
            stage.Pressed = false;
            yield return null;
            stage.Frame();
        }

        /// <summary>
        /// Where the move handle's arrow for an axis is drawn, as a screen direction from its centre: the handle's parts
        /// probed around it (a press and a release, no move: nothing changes), the arrow taken whose direction is nearest
        /// the axis's own. A projection of the axis alone was measured up to 35 degrees off the arrow drawn.
        /// </summary>
        static Vector2 HandleArrow(SceneView view, Vector2 at, Vector2 projected, float radius)
        {
            var hits = new Dictionary<int, List<float>>();
            for (int degrees = 0; degrees < 360; degrees += 5)
            {
                float a = degrees * Mathf.Deg2Rad;
                Vector2 p = at + new Vector2(Mathf.Cos(a), Mathf.Sin(a)) * radius;
                SendScene(view, EventType.MouseMove, p, Vector2.zero);
                DemoStage.Read(view, out _, out _);
                SendScene(view, EventType.MouseDown, p, Vector2.zero);
                int hot = GUIUtility.hotControl;
                SendScene(view, EventType.MouseUp, p, Vector2.zero);
                if (hot == 0) continue;
                if (!hits.TryGetValue(hot, out List<float> angles)) hits[hot] = angles = new List<float>();
                angles.Add(degrees);
            }
            float want = Mathf.Atan2(projected.y, projected.x) * Mathf.Rad2Deg, best = float.MaxValue;
            Vector2 found = projected;
            foreach (List<float> angles in hits.Values)
            {
                // A part's middle angle (its run of hits around the circle), measured against the axis's own.
                Vector2 sum = Vector2.zero;
                foreach (float d in angles) sum += new Vector2(Mathf.Cos(d * Mathf.Deg2Rad), Mathf.Sin(d * Mathf.Deg2Rad));
                float middle = Mathf.Atan2(sum.y, sum.x) * Mathf.Rad2Deg;
                float off = Mathf.Abs(Mathf.DeltaAngle(middle, want));
                if (off < best && off < 50f && angles.Count <= 6)  // an arrow is narrow; a plane square spans more
                {
                    best = off;
                    found = new Vector2(Mathf.Cos(middle * Mathf.Deg2Rad), Mathf.Sin(middle * Mathf.Deg2Rad));
                }
            }
            Log("handle", "parts", hits.Select(h => h.Key + ":" + string.Join("/", h.Value)).ToList(), "chosen", found, "off", best);
            return found;
        }

        // A Scene view's GUI point (its content, below its tab) of a world point.
        static Vector2 SceneGui(SceneView view, Vector3 world)
        {
            Camera camera = view.camera;
            float scale = EditorGUIUtility.pixelsPerPoint;
            float bar = view.position.height - camera.pixelHeight / scale;  // its toolbar, over the camera's view
            Vector3 s = camera.WorldToScreenPoint(world);
            return new Vector2(s.x / scale, bar + (camera.pixelHeight - s.y) / scale);
        }

        // A GUI point of a window's content as a point of its view (the tab above it included).
        static Vector2 SceneToPanel(EditorWindow window, Vector2 gui)
            => gui + new Vector2(0f, DemoStage.ViewRect(window).height - window.position.height);

        static void SendScene(SceneView view, EventType type, Vector2 gui, Vector2 delta)
            => view.SendEvent(new Event { type = type, mousePosition = gui, button = 0, clickCount = 1, delta = delta });

        // ---- sheet_changes -------------------------------------------------------------------------------------
        /// <summary>The sheet the staged plan was read from, by the settings path the plan records.</summary>
        static string SheetFile()
        {
            var plan = (IDictionary<string, object>)M3trik.Unitytk.Core.Json.Parse(File.ReadAllText(PlanPath));
            var source = (IDictionary<string, object>)plan["source"];
            string project = Path.GetDirectoryName(Application.dataPath);
            string settings = Path.GetFullPath(Path.Combine(project, (string)source["settings"]));
            return Path.Combine(Path.GetDirectoryName(settings), (string)source["sheet"]);
        }

        static IEnumerator SheetChanges()
        {
            DemoStage stage = Stage;
            ClearSelection();
            stage.Begin("sheet_changes", "When the sheet changes");
            // The sheet's owner gives B02 placard text of its own (the sheet is a CSV beside its settings file).
            string sheet = SheetFile();
            string text = File.ReadAllText(sheet);
            const string voice = "fit it in its slot.,", placard = "Flange out; push it home until it seats.";
            // As delivered first: a kept delivery (M3TRIK_DEMO_DELIVERY) holds the text an earlier walk added, which a second
            // add doubled on the placard.
            while (text.Contains(voice + placard)) text = text.Replace(voice + placard, voice);
            if (!text.Contains(voice)) throw new InvalidOperationException("the example's sheet has no B02 voice line to follow");
            File.WriteAllText(sheet, text.Replace(voice, voice + placard));
            stage.Say("The sheet's owner gives step B02 placard text of its own");
            stage.Wait(1.1);
            stage.Say("Assess: the window notices the sheet changed since it was read");
            yield return Click(FootButton("assess"), 0.6, 0.3);
            stage.Wait(1.3);
            // The toolbar's own Read Again (named reread): read here, Build builds the sheet as it now reads with no question
            // (a question would wait on a desktop nobody sees).
            ToolbarButton again = Root.Q<ToolbarButton>("reread");
            stage.Say("Read Again stages it from here: Build counts one step");
            yield return Click(again, 0.7, 0.2);
            yield return Settle(0.5);
            stage.Wait(0.6);
            stage.Say("B02 reads to update: its new placard text, what a build would change");
            yield return Click(CellOf(Row("B02"), "description"), 0.6, 0.2);
            stage.Wait(1.6);
            Log("read_again", "summary", Summary, "build", FootButton("build").text, "notices", Window.Reported.Select(i => i.message).ToList());
            stage.Say("Build (1): only the changed step is built again");
            yield return Click(FootButton("build"), 0.6, 0.2);
            yield return Settle(0.4);
            stage.Wait(1.3);
            Log("rebuilt", "summary", Summary, "build", FootButton("build").text, "spot", GameObject.Find("Work KEY").transform.position);
        }

        // ---- play ----------------------------------------------------------------------------------------------
        /// <summary>Enter Play Mode: the domain reloads, and the runner picks up at the walk.</summary>
        static IEnumerator EnterPlay()
        {
            ClearSelection();
            // The adjust segment turned SCREW_4's highlight off to show the switch; the task is played as the sheet says.
            ManifestLines.Line screw = Window.Lines.Where(l => l.step == "B01").SelectMany(l => l.rows).FirstOrDefault(r => r.description == "SCREW_4");
            if (screw != null)
            {
                Window.Assign(screw, "highlight", true);
                // The feature's action, not the window's Build: the window may ask a question first (the sheet changed since
                // it was read), which no one answers on a desktop nobody sees.
                ManifestsActions.Build(TheManifest, new OpContext());
                yield return new DemoPause(0.5);
            }
            Log("screw_4", "highlight", Looks("SCREW_4"));
            // What the person who builds the task sets in the scene, as they would by hand, each kept by every build: how
            // the key set and the new filter are held (each one's Holdable), and the arrow at the new filter.
            Hold("KEY", new Pose(KeyHeldAt, KeyHeldTurn()));
            Hold("NEW_FILTER", FilterHeld);
            Hold("SCREWDRIVER", ScrewdriverHeld);
            PointDown("NEW_FILTER");
            PlacePages();
            Log("lit", "lightmaps", LightmapSettings.lightmaps.Length,
                "floor", GameObject.Find("FLOOR")?.GetComponent<MeshRenderer>()?.lightmapIndex,
                "wall", GameObject.Find("WALL")?.GetComponent<MeshRenderer>()?.lightmapIndex,
                "probes", LightmapSettings.lightProbes != null ? LightmapSettings.lightProbes.count : 0);
            EditorSceneManager.MarkSceneDirty(EditorSceneManager.GetActiveScene());
            EditorSceneManager.SaveScene(EditorSceneManager.GetActiveScene());
            EditorApplication.EnterPlaymode();
            yield break;
        }

        // Where the key set is held, from the hand (USER 11-28: "positioned a bit to the side so that we can see the keys"):
        // right of the unit, over the bare wall (in front of the unit's dark edge the two dark keys were lost behind the
        // bright tag), 28 cm out from the eyes, so the hanging key stays in the view.
        static readonly Vector3 KeyHeldAt = new Vector3(0.03f, 0.095f, -0.04f);

        // How the key set is turned in the hand (USER 11-28: "one key faces forward and the other hangs downward"), seen
        // from the eyes: the turning key pointing in toward the work, level and KeyLean degrees left of straight ahead (its
        // face and the hanging key's turned to the eyes), the other key hanging straight down. Solved from how the hand
        // holds the set with no turn (Holdable.HeldPose: by its middle, which the hanging key and tag pull well off the
        // turning key's line), so it holds whatever frame the set arrives in: a turn worked out by hand from the extracted
        // frame held the set flat, the tag toward the eyes and the turning key up.
        static Quaternion KeyHeldTurn()
        {
            var holdable = GameObject.Find("KEY")?.GetComponent<M3trik.Unitytk.Interaction.Holdable>();
            M3trik.Unitytk.Interaction.Hand hand = M3trik.Unitytk.Interaction.Hand.InScene();
            Camera eyes = Camera.main;
            if (holdable == null || hand == null || eyes == null)
                throw new InvalidOperationException("no KEY Holdable, hand or eyes to hold it before");
            var probe = new GameObject("held pose probe").transform;  // an anchor in the world's axes
            Vector3 heldAt = holdable.heldPosition, heldTurn = holdable.heldRotation;
            holdable.heldPosition = Vector3.zero;
            holdable.heldRotation = Vector3.zero;
            holdable.HeldPose(probe, out _, out Quaternion plain);
            holdable.heldPosition = heldAt;
            holdable.heldRotation = heldTurn;
            UnityEngine.Object.DestroyImmediate(probe.gameObject);
            // The set's own axes (the rig's convention, measured on the extracted mesh): the turning key points from its
            // ring out to its tip along -Z, the hanging key along -Y.
            Vector3 turning = plain * Vector3.back, hanging = plain * Vector3.down;
            // Wanted, in the hand's axes: the eyes' directions, carried into the anchor's.
            Quaternion toAnchor = Quaternion.Inverse(hand.Anchor.rotation) * eyes.transform.rotation;
            Vector3 wantTurning = toAnchor * (Quaternion.Euler(0f, -KeyLean, 0f) * Vector3.forward);
            Vector3 wantHanging = toAnchor * Vector3.down;
            Quaternion turn = Quaternion.LookRotation(wantTurning, -wantHanging) * Quaternion.Inverse(Quaternion.LookRotation(turning, -hanging));
            Log("held_solve", "plain_turning", turning.ToString("F2"), "plain_hanging", hanging.ToString("F2"),
                "anchor_from_eyes", toAnchor.eulerAngles.ToString("F1"), "turn", turn.eulerAngles.ToString("F1"));
            return turn;
        }

        // 45 degrees: the turning key seen side on enough to show its length and teeth (at 35 it pointed away from the
        // eyes, at 60 toward them, foreshortened both ways).
        const float KeyLean = 45f;
        // How the new filter is held (USER 11-28: "provide a view of the bottom ... the part that we don't see when it is
        // fitted in place or on the table"): a part with no end to point is held with its axes the hand's, its flange
        // toward the eyes; turned round and tipped, its back cap and the pleats round it face the eyes three-quarters on
        // from above, 15 cm further out than the hand.
        static readonly Pose FilterHeld = new Pose(new Vector3(-0.02f, 0.03f, 0.15f), Quaternion.Euler(20f, 53f, 0f));
        // How the screwdriver is held: by default its tip points straight away from the eyes, which shows its handle's
        // end and little else; turned toward the work and up a little, its length reads, lifted into the view.
        static readonly Pose ScrewdriverHeld = new Pose(new Vector3(0f, 0.07f, 0.06f), Quaternion.Euler(-12f, -40f, 0f));

        // Set part's held pose on its Holdable, in the hand's axes, as its Inspector does: the Take behavior binds it, so it
        // is kept as that object's own Held Position / Held Rotation (the take's settings in the Manifest window).
        static void Hold(string part, Pose held)
        {
            GameObject node = GameObject.Find(part);
            var holdable = node != null ? node.GetComponent<M3trik.Unitytk.Interaction.Holdable>() : null;
            if (holdable == null) throw new InvalidOperationException("no Holdable on " + part + ": its take built none");
            Undo.RecordObject(holdable, "Hold " + part);
            holdable.heldPosition = held.position;
            holdable.heldRotation = held.rotation.eulerAngles;
            Log("held_pose", "part", part, "position", holdable.heldPosition.ToString("F3"), "rotation", holdable.heldRotation.ToString("F1"));
        }

        // The arrow at part, moved where the person who builds the task wants it, as they would drag it in the scene (USER
        // 11-28: the build's spot came in at 45 degrees; "use our manual positioning"): straight over the part's top,
        // leaning toward the user's eyes by ArrowLean so it is never seen end-on. A build keeps a spot a person moved.
        static void PointDown(string part)
        {
            GameObject node = GameObject.Find(part);
            var arrow = node != null ? node.GetComponentInChildren<M3trik.Unitytk.Indicators.Indicator>(true) : null;
            GameObject view = GameObject.Find("VIEW_FRONT");
            if (arrow == null || view == null) throw new InvalidOperationException("no arrow at " + part + " or no VIEW_FRONT to see it from");
            Bounds seen = PartsBounds(part);
            Vector3 tip = new Vector3(seen.center.x, seen.max.y + ArrowGap, seen.center.z);
            Vector3 eyes = view.transform.position + Vector3.up * 1.6f;
            Vector3 toward = Vector3.ProjectOnPlane(eyes - tip, Vector3.up).normalized;
            Vector3 way = (Vector3.up * Mathf.Cos(ArrowLean * Mathf.Deg2Rad) + toward * Mathf.Sin(ArrowLean * Mathf.Deg2Rad)).normalized;
            Undo.RecordObject(arrow.transform, "Move the arrow at " + part);
            arrow.transform.SetPositionAndRotation(tip, Quaternion.FromToRotation(Vector3.up, way));
            Log("arrow_moved", "part", part, "tip", tip.ToString("F3"), "way", way.ToString("F3"));
        }

        const float ArrowLean = 25f, ArrowGap = 0.02f;

        // Each step's page, moved where the person who builds the task wants it, as they would drag its spot in the scene
        // (Edit in Scene): right of the unit and above the hand, over bare wall, one place for every step. The build's
        // spots stood left of the unit, where the door swings open: from B01 on each page lay over the open door's service
        // card, print over print. At the distance the build chose, so each page keeps its size in the view. Each page is
        // square to the view it is read in: the work's, and for the step read with the eyes lifted to the status lights
        // (StatusStep) the lifted view's, in the same place (square to the work's it stood six degrees askew there).
        static void PlacePages()
        {
            GameObject view = GameObject.Find("VIEW_FRONT");
            if (view == null) throw new InvalidOperationException("no VIEW_FRONT to see the pages from");
            Vector3 eyes = view.transform.position + Vector3.up * 1.6f;
            // The view the walk turns the eyes to there (AimAt), as the walk reads it.
            Transform probe = new GameObject("page probe").transform;
            probe.position = eyes;
            Vector3 aim = AimAt(probe, PartsBounds("UNIT", "KEY", "SCREWDRIVER", "NEW_FILTER").center,
                                PartsEach("UNIT", "FAULT_LED", "KEY", "SCREWDRIVER", "NEW_FILTER"));
            UnityEngine.Object.DestroyImmediate(probe.gameObject);
            Camera camera = Camera.main;
            float tall = Mathf.Tan((camera != null ? camera.fieldOfView : 60f) * 0.5f * Mathf.Deg2Rad), wide = tall * 16f / 9f;
            Vector3 inView = new Vector3(PageInView.x * wide, PageInView.y * tall, 1f).normalized;
            Quaternion work = Quaternion.LookRotation(aim - eyes, Vector3.up);
            Vector3 status = (StatusAim() - eyes).normalized;
            Quaternion lifted = Quaternion.Euler(-Mathf.Asin(Mathf.Clamp(status.y, -1f, 1f)) * Mathf.Rad2Deg, work.eulerAngles.y, 0f);
            foreach (var page in UnityEngine.Object.FindObjectsByType<M3trik.Unitytk.Panels.PlacardPage>(FindObjectsInactive.Include, FindObjectsSortMode.None))
            {
                if (page.at == null) continue;
                float away = (page.at.position - eyes).magnitude;
                Undo.RecordObject(page.at, "Move " + page.name + "'s page");
                // Square to the view, as a page on a screen: turned to face the eyes from the view's corner it stood askew.
                page.at.SetPositionAndRotation(eyes + work * inView * away, page.name == StatusStep ? lifted : work);
                Log("page_moved", "step", page.name, "at", page.at.position.ToString("F3"), "away", away);
            }
        }

        // Where the eyes lift to check the status: between the status lights and the unit's middle (level eyes, a lift of
        // 14 degrees), so the lights sit near the view's middle with the fitted filter under them and the cart out of
        // it. Weighed against two others: lifted to the lights themselves a ceiling corner and a fixture's lens came into
        // the view, the brightest thing in it; lifted only to the unit's middle (8 degrees: the page the eyes leave less
        // askew, the wall's shadowed top out of the view) the cart's far handle stood in the last frame's lower edge,
        // which is the frame the clip rests on. The page the eyes leave stands a few degrees askew for a second.
        static Vector3 StatusAim() => Vector3.Lerp(PartsBounds("FAULT_LED", "OK_LED").center, PartsBounds("UNIT").center, 0.5f);

        // The take that fits the new filter, and how long into it the user looks up at the controller's lights: before the
        // step that reads them starts, so the red light is seen flashing, then seen to go out as the green comes on.
        // (Looked up as that step started, the lights had switched while the eyes were on their way, and the step's one
        // event was never seen.)
        const string StatusAfterTake = "B02", StatusStep = "B03";
        const double StatusLookAfter = 0.6;

        // Where a page's middle stands in the view the walk turns to, from its middle: right and up, 1 at the view's edge.
        static readonly Vector2 PageInView = new Vector2(0.59f, 0.47f);

        // What the frames say as the task plays, each when it shows: a step's start, a tool taken, a take playing, the end.
        static readonly Dictionary<string, string> StepCaptions = new Dictionary<string, string>
        {
            ["IN_01"] = "IN_01 The job: the door seen into, its rim kept, the filter behind it glowing",
            ["A01"] = "A01 Open the door: an arrow at the key on the cart, the key glowing",
            ["B01"] = "B01 Remove the filter: an arrow at the screwdriver, the screwdriver glowing",
            ["B02"] = "B02 Fit the new filter: an arrow at the new filter on the cart",
            ["B03"] = "B03 Check the status: the red fault light out and the green on",
        };
        static readonly Dictionary<string, string> HeldCaptions = new Dictionary<string, string>
        {
            ["KEY"] = "The key in hand: the latch it opens glows",
            ["SCREWDRIVER"] = "The screwdriver in hand: a ring around each screw",
            ["NEW_FILTER"] = "The new filter in hand: an outline marks its slot",
        };
        static readonly Dictionary<string, string> TakeCaptions = new Dictionary<string, string>
        {
            ["A01_1"] = "The key turns the latch",
            ["A01_2"] = "The door's take: it swings open",
            ["B01_1"] = "The screwdriver backs the first screw out; it fades",
            ["B01_2"] = "The second screw, backed out and faded",
            ["B01_3"] = "The third screw",
            ["B01_4"] = "The fourth screw",
            ["B01_5"] = "The old filter slides out and fades",
            ["B02"] = "The new filter seats in its slot, the gasket behind its flange",
        };

        /// <summary>
        /// The task played through by its autopilot (the actor a person's clicks would be), seen through the user's own
        /// camera, a frame each player frame at a fixed 20 a second (Time.captureDeltaTime): its own pace, however long a
        /// frame takes to read. Brought to a viewpoint, the user turns their eyes to the work (the rig's own look, as a
        /// right-button drag turns it), and the clip opens there; the pilot waits a moment at each new step and each tool
        /// taken; as the new filter goes home the eyes lift to the status lights, to see them switch.
        /// </summary>
        static IEnumerator Walk()
        {
            while (!EditorApplication.isPlaying) yield return null;
            for (int i = 0; i < 10; i++) yield return null;  // every Start has run
            DemoStage stage = Stage;
            var sequence = UnityEngine.Object.FindFirstObjectByType<M3trik.Unitytk.Steps.Sequence>();
            if (sequence == null) throw new InvalidOperationException("the built scene holds no task sequence");
            var player = UnityEngine.Object.FindFirstObjectByType<M3trik.Unitytk.Interaction.ClipPlayer>();
            var pilotObject = new GameObject("Demo Autopilot");
            var pilot = pilotObject.AddComponent<M3trik.Unitytk.Steps.SequenceAutopilot>();
            pilot.enabled = false;  // ticked here, between frames
            pilot.fastForward = false;
            pilot.patience = 60f;
            pilotObject.AddComponent<M3trik.Unitytk.Interaction.InteractionActor>();
            M3trik.Unitytk.Interaction.Hand hand = M3trik.Unitytk.Interaction.Hand.InScene();
            Camera eyes = Camera.main;
            var look = eyes.GetComponent<M3trik.Unitytk.Interaction.UGUI.PointerLook>();
            Bounds work = PartsBounds("UNIT", "KEY", "SCREWDRIVER", "NEW_FILTER");  // the unit and what waits on the cart's top
            List<Bounds> parts = PartsEach("UNIT", "FAULT_LED", "KEY", "SCREWDRIVER", "NEW_FILTER");
            Time.captureDeltaTime = 1f / stage.Fps;
            stage.FrameCamera = eyes;
            stage.CursorVisible = false;
            stage.Begin("play", "The task, played");
            stage.Say("Play: the task at its own pace, an autopilot acting as the user");
            int lastFrame = Time.frameCount, turning = 0, still = 0;
            Vector2 turn = Vector2.zero;
            Vector3 stood = eyes.transform.position, was = stood;
            bool arriving = true;  // where the rig starts, and wherever a step brings the user
            double readyAt = Time.timeAsDouble + 2.0, deadline = Time.timeAsDouble + 240.0;
            M3trik.Unitytk.Steps.Step last = null;
            M3trik.Unitytk.Interaction.Holdable heldWas = null;
            string takeWas = null;
            double cuesAt = 0, poseAt = 0, statusAt = 0, openBy = Time.timeAsDouble + 4.0;
            bool opened = false;  // the clip opens once the eyes are on the work: a composed first frame, never mid-turn
            var said = new List<string>();
            while (true)
            {
                yield return null;
                int now = Time.frameCount, passed = Math.Max(1, now - lastFrame);
                lastFrame = now;
                Vector3 here = eyes.transform.position;
                if ((here - stood).magnitude > 0.05f) arriving = true;  // being brought somewhere new
                still = (here - was).sqrMagnitude < 1e-6f ? still + 1 : 0;
                was = here;
                if (arriving && still >= 4)
                {
                    // Arrived: the eyes turn to the work over the next beats, as a drag turns them.
                    arriving = false;
                    stood = here;
                    turn = TurnToward(eyes.transform, AimAt(eyes.transform, work.center, parts), look);
                    turning = 16;
                    readyAt = Math.Max(readyAt, Time.timeAsDouble + 1.2);
                    said.Add("turned " + turn + " at " + Time.timeAsDouble.ToString("F1"));
                }
                if (turning > 0)
                {
                    float share = Smooth(1f - (turning - 1) / 16f) - Smooth(1f - turning / 16f);
                    if (look != null) look.Turn(turn * share);
                    if (--turning == 0)
                    {
                        opened = true;
                        said.Add("the work at " + (Vector2)eyes.WorldToViewportPoint(work.center) + " of the view, the cart's tools at " +
                                 (Vector2)eyes.WorldToViewportPoint(PartsBounds("KEY", "SCREWDRIVER", "NEW_FILTER").center) + ", fov " + eyes.fieldOfView);
                    }
                }
                else if (statusAt > 0 && Time.timeAsDouble >= statusAt)
                {
                    // The eyes lift, their heading kept: every step's page stays in the view, lower on its right.
                    statusAt = 0;
                    turn = new Vector2(0f, TurnToward(eyes.transform, StatusAim(), look).y);
                    turning = 16;
                    said.Add("status look at " + Time.timeAsDouble.ToString("F1"));
                }
                if (sequence.Current != null && sequence.Current != last)
                {
                    last = sequence.Current;
                    stage.Say(StepCaptions.TryGetValue(last.id, out string step) ? step : last.id);
                    readyAt = Math.Max(readyAt, Time.timeAsDouble + 2.2);
                    said.Add("step " + last.id + " at " + Time.timeAsDouble.ToString("F1") + ", its dwell " + last.dwell.ToString("F1") + " s");
                    cuesAt = Time.timeAsDouble + 1.0;
                }
                if (hand != null && hand.Held != heldWas)
                {
                    heldWas = hand.Held;
                    if (heldWas != null)
                    {
                        if (HeldCaptions.TryGetValue(heldWas.name, out string held)) stage.Say(held);
                        readyAt = Math.Max(readyAt, Time.timeAsDouble + 1.4);
                        cuesAt = Time.timeAsDouble + 0.5;
                        poseAt = Time.timeAsDouble + 1.2;
                    }
                }
                if (poseAt > 0 && Time.timeAsDouble >= poseAt && heldWas != null)
                {
                    // How the held part stands before the eyes once it has come to the hand: its own axes, in the eyes'.
                    poseAt = 0;
                    Transform part = heldWas.transform;
                    said.Add("held " + heldWas.name + " x " + eyes.transform.InverseTransformDirection(part.right).ToString("F2")
                             + " y " + eyes.transform.InverseTransformDirection(part.up).ToString("F2")
                             + " z " + eyes.transform.InverseTransformDirection(part.forward).ToString("F2")
                             + " at " + eyes.transform.InverseTransformPoint(part.position).ToString("F2")
                             + " anchor " + (Quaternion.Inverse(eyes.transform.rotation) * hand.Anchor.rotation).eulerAngles.ToString("F1"));
                }
                string take = PlayingTake(player);
                if (take != takeWas)
                {
                    takeWas = take;
                    string key = take == null ? null : TakeCaptions.Keys.FirstOrDefault(k => take == k || take.EndsWith(k, StringComparison.Ordinal));
                    if (key != null) stage.Say(TakeCaptions[key]);
                    if (take != null) said.Add("take " + take + " at " + Time.timeAsDouble.ToString("F1"));
                    // Checking the status, the user looks at the controller's lights (larger LEDs read from where they
                    // stand: USER 11-28, "enlarge both LEDs a bit rather than zoom in at the end").
                    if (key == StatusAfterTake) statusAt = Time.timeAsDouble + StatusLookAfter;
                    // A take ended: a moment to see it before the next; with the tool still in hand, a beat, so it goes
                    // straight on to its next work (screw to screw) as a practised hand does, never back to the hand between.
                    else readyAt = Math.Max(readyAt, Time.timeAsDouble + (hand != null && hand.Held != null ? 0.15 : 0.9));
                    if (take != null) cuesAt = Time.timeAsDouble + 0.3;
                }
                if (cuesAt > 0 && Time.timeAsDouble >= cuesAt)
                {
                    cuesAt = 0;
                    said.Add("cues at " + Time.timeAsDouble.ToString("F1") + ": " + Cues());
                    Log("cue", "at", Time.timeAsDouble, "record", stage.Records, "boxes", CueBoxes(eyes, stage));
                    if (said.Count(x => x.StartsWith("cues", StringComparison.Ordinal)) == 1)
                        Log("intro_look", "filter", Looks("FILTER"), "door", Looks("DOOR"));
                }
                if (Time.timeAsDouble >= readyAt && !pilot.Done) pilot.Tick(Time.deltaTime * passed);
                if (opened || Time.timeAsDouble > openBy) stage.Frame(passed);
                if (sequence.Finished) break;
                if (Time.timeAsDouble > deadline)
                {
                    Log("walk_timeout", "step", last != null ? last.id : "");
                    break;
                }
            }
            // The sequence is done as its last take ends; what that take placed may still be easing home. The end is said
            // once every part the hand can hold stands still.
            var holdables = UnityEngine.Object.FindObjectsByType<M3trik.Unitytk.Interaction.Holdable>(FindObjectsSortMode.None);
            var at = holdables.Select(h => h.transform.position).ToArray();
            for (int i = 0, rest = 0; i < stage.Fps * 6 && rest < 10; i++)
            {
                yield return null;
                bool moved = false;
                for (int h = 0; h < holdables.Length; h++)
                {
                    moved |= (holdables[h].transform.position - at[h]).sqrMagnitude > 1e-8f;
                    at[h] = holdables[h].transform.position;
                }
                rest = moved ? 0 : rest + 1;
                stage.Frame();
            }
            stage.Say("Done: the new filter is in, the status light green");
            for (int i = 0; i < stage.Fps * 1.6; i++)
            {
                yield return null;
                stage.Frame();
            }
            Time.captureDeltaTime = 0f;
            Vector3 seen = eyes.WorldToViewportPoint(work.center);
            Log("walked", "seconds", Time.timeAsDouble, "log", pilot.Log.ToList(), "stuck", pilot.Stuck.ToList(), "said", said,
                "work_in_view", new Vector2(seen.x, seen.y), "look", look != null);
        }

        static float Smooth(float t) => t * t * (3f - 2f * t);

        /// <summary>How <paramref name="name"/> draws now: its effects' values, each renderer's materials as worn.</summary>
        static string Looks(string name)
        {
            GameObject part = GameObject.Find(name);
            if (part == null) return "absent";
            var said = new List<string>();
            foreach (var h in part.GetComponents<M3trik.Unitytk.RenderEffects.Highlight>())
                said.Add("highlight on=" + h.isActiveAndEnabled + " i=" + h.intensity + " now=" + h.Current + " glow=" + h.Glow);
            foreach (var f in part.GetComponents<M3trik.Unitytk.RenderEffects.Fade>())
                said.Add("fade on=" + f.isActiveAndEnabled + " alpha=" + f.alpha);
            foreach (var f in part.GetComponents<M3trik.Unitytk.RenderEffects.FadeTo>())
                said.Add("fadeTo on=" + f.isActiveAndEnabled + " alpha=" + f.alpha);
            foreach (Renderer r in part.GetComponentsInChildren<Renderer>())
                foreach (Material m in r.sharedMaterials)
                    if (m != null)
                        said.Add(r.name + ":" + m.name + " [" + m.shader.name + " q" + m.renderQueue + " emis=" +
                                 (m.HasProperty("_EmissionColor") ? m.GetColor("_EmissionColor").ToString() : "-") +
                                 " kw=" + m.IsKeywordEnabled("_EMISSION") + " zw=" + (m.HasProperty("_ZWrite") ? m.GetFloat("_ZWrite") : -1) +
                                 " surf=" + (m.HasProperty("_Surface") ? m.GetFloat("_Surface") : -1) + "]");
            return string.Join(" | ", said);
        }

        /// <summary>What glows and what is pointed at now: each lit highlight's part, each shown arrow's.</summary>
        static string Cues()
        {
            var lit = UnityEngine.Object.FindObjectsByType<M3trik.Unitytk.RenderEffects.Highlight>(FindObjectsSortMode.None)
                .Where(h => h.isActiveAndEnabled && h.Current > 0.01f).Select(h => h.name).OrderBy(n => n);
            var arrows = UnityEngine.Object.FindObjectsByType<M3trik.Unitytk.Indicators.Indicator>(FindObjectsSortMode.None)
                .Where(i => i.isActiveAndEnabled).Select(i => i.transform.parent != null ? i.transform.parent.name : i.name).OrderBy(n => n);
            return "lit [" + string.Join(", ", lit) + "] arrows [" + string.Join(", ", arrows) + "]";
        }

        /// <summary>Where each lit or pointed-at part stands in the frame now, in its pixels (x0, y0, x1, y1): for an inspection's crops.</summary>
        static Dictionary<string, object> CueBoxes(Camera eyes, DemoStage stage)
        {
            var boxes = new Dictionary<string, object>();
            var parts = UnityEngine.Object.FindObjectsByType<M3trik.Unitytk.RenderEffects.Highlight>(FindObjectsSortMode.None)
                .Where(h => h.isActiveAndEnabled && h.Current > 0.01f).Select(h => h.gameObject)
                .Concat(UnityEngine.Object.FindObjectsByType<M3trik.Unitytk.Indicators.Indicator>(FindObjectsSortMode.None)
                    .Where(i => i.isActiveAndEnabled).Select(i => i.gameObject));
            foreach (GameObject part in parts)
            {
                float x0 = float.MaxValue, y0 = float.MaxValue, x1 = float.MinValue, y1 = float.MinValue;
                foreach (Renderer r in part.GetComponentsInChildren<Renderer>())
                    foreach (Vector3 corner in Corners(r.bounds))
                    {
                        Vector3 v = eyes.WorldToViewportPoint(corner);
                        if (v.z <= 0f) continue;
                        x0 = Mathf.Min(x0, v.x * stage.Rect.width); x1 = Mathf.Max(x1, v.x * stage.Rect.width);
                        y0 = Mathf.Min(y0, (1f - v.y) * stage.Rect.height); y1 = Mathf.Max(y1, (1f - v.y) * stage.Rect.height);
                    }
                if (x0 <= x1) boxes[part.name] = new List<object> { Mathf.Round(x0), Mathf.Round(y0), Mathf.Round(x1), Mathf.Round(y1) };
            }
            return boxes;
        }

        /// <summary>The drag, in pixels, that turns <paramref name="eyes"/> to face <paramref name="target"/> (the rig's own look).</summary>
        static Vector2 TurnToward(Transform eyes, Vector3 target, M3trik.Unitytk.Interaction.UGUI.PointerLook look)
        {
            Vector3 to = target - eyes.position;
            float yaw = Mathf.Atan2(to.x, to.z) * Mathf.Rad2Deg;
            float pitch = -Mathf.Asin(Mathf.Clamp(to.normalized.y, -1f, 1f)) * Mathf.Rad2Deg;  // down is positive
            Vector3 now = eyes.eulerAngles;
            float nowPitch = now.x > 180f ? now.x - 360f : now.x;
            float perPixel = look != null ? look.degreesPerPixel : M3trik.Unitytk.Interaction.UGUI.PointerLook.DefaultDegreesPerPixel;
            return new Vector2(Mathf.DeltaAngle(now.y, yaw) / perPixel, -(pitch - nowPitch) / perPixel);
        }

        /// <summary>The take the clip player plays now (not one waiting for its tool), or null.</summary>
        static string PlayingTake(M3trik.Unitytk.Interaction.ClipPlayer player)
        {
            if (player == null) return null;
            foreach (var entry in player.clips)
                if (entry.clip != null && player.IsPlaying(entry.clip.name) && !player.IsWaiting(entry.clip.name)) return entry.clip.name;
            return null;
        }
    }
}

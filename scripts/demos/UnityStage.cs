// The in-editor half of a recorded Unity demo: drive editor windows with UI Toolkit events, keep a frame per beat.
//
// Copied into a project the recording made for itself (demos/unity_host.py) and run in a windowed editor launched
// on a desktop nobody sees. A scenario is a list of steps (coroutines); each beat writes the stage as a PNG beside
// one line of frames.jsonl, in the format demos/stage.py writes (segment, pointer in frame pixels, pressed, mods,
// caption, hold), so demos/compose.py draws the pointer and captions and encodes it unchanged.
//
// The stage is a rectangle of the desktop. Each editor window put on it is read where it stands with the editor's
// own GUIView.GrabPixels (the view's own pixels, GPU content included, wherever the window is shown); a frame can
// instead be a camera's render (Play Mode). The scenario survives a domain reload (entering Play Mode): its place
// is kept in SessionState and the runner picks it up again.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using UnityEditor;
using UnityEngine;
using UnityEngine.UIElements;

namespace M3trik.Demos
{
    /// <summary>The recording's command line: <c>-m3trikDemo &lt;work folder&gt; -m3trikScenario &lt;name&gt;</c>.</summary>
    public static class DemoArgs
    {
        public static string Value(string flag)
        {
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
                if (string.Equals(args[i], flag, StringComparison.OrdinalIgnoreCase)) return args[i + 1];
            return null;
        }

        /// <summary>The run's work folder, or null in an editor no recording launched.</summary>
        public static string Work => AssetDatabase.IsAssetImportWorkerProcess() ? null : Value("-m3trikDemo");

        public static string Scenario => Value("-m3trikScenario") ?? "";
    }

    /// <summary>One JSON line each to <c>&lt;work&gt;/log.jsonl</c>: what the launcher waits on, and what a step found.</summary>
    public static class DemoLog
    {
        public static void Write(string evt, params object[] pairs)
        {
            var data = new Dictionary<string, object> { ["event"] = evt };
            for (int i = 0; i + 1 < pairs.Length; i += 2) data[(string)pairs[i]] = Plain(pairs[i + 1]);
            Append(Path.Combine(DemoArgs.Work, "log.jsonl"), M3trik.Unitytk.Core.Json.Write(data));
        }

        /// <summary>A value as JSON writes it: a vector or a rect as its numbers, anything else unknown as its text.</summary>
        public static object Plain(object value)
        {
            switch (value)
            {
                case null: case string _: case bool _: case int _: case long _: case double _: return value;
                case float f: return (double)f;
                case Vector2 v: return new List<object> { (double)v.x, (double)v.y };
                case Vector3 v: return new List<object> { (double)v.x, (double)v.y, (double)v.z };
                case Rect r: return new List<object> { (double)r.x, (double)r.y, (double)r.width, (double)r.height };
                case System.Collections.IDictionary d:
                    var o = new Dictionary<string, object>();
                    foreach (System.Collections.DictionaryEntry e in d) o[Convert.ToString(e.Key, CultureInfo.InvariantCulture)] = Plain(e.Value);
                    return o;
                case System.Collections.IEnumerable list:
                    var l = new List<object>();
                    foreach (object each in list) l.Add(Plain(each));
                    return l;
                default: return Convert.ToString(value, CultureInfo.InvariantCulture);
            }
        }

        public static void Append(string path, string line)
        {
            using (var w = new StreamWriter(path, true, new UTF8Encoding(false))) w.Write(line + "\n");
        }
    }

    /// <summary>
    /// A console into the recording editor while it runs: each <c>&lt;work&gt;/exec/NAME.cs</c> is run as a
    /// <c>unity.csharp.exec</c> snippet and answered in <c>NAME.json</c>. How a scenario is worked out before it is written.
    /// </summary>
    [InitializeOnLoad]
    public static class DemoConsole
    {
        static string _dir;
        static double _next;

        static DemoConsole()
        {
            string work = DemoArgs.Work;
            if (string.IsNullOrEmpty(work)) return;
            _dir = Path.Combine(work, "exec");
            Directory.CreateDirectory(_dir);
            EditorApplication.update += Poll;
        }

        static void Poll()
        {
            if (EditorApplication.timeSinceStartup < _next || EditorApplication.isCompiling || EditorApplication.isUpdating) return;
            _next = EditorApplication.timeSinceStartup + 0.2;
            string file = Directory.GetFiles(_dir, "*.cs").OrderBy(f => f, StringComparer.Ordinal).FirstOrDefault();
            if (file == null) return;
            string code;
            try
            {
                code = File.ReadAllText(file);
                File.Delete(file);
            }
            catch (IOException)
            {
                return;  // still being written
            }
            string answer;
            try
            {
                answer = M3trik.Unitytk.Core.Json.Write(M3trik.Unitytk.Kernel.CSharpConsole.Run(code));
            }
            catch (Exception e)
            {
                answer = M3trik.Unitytk.Core.Json.Write(new Dictionary<string, object> { ["error"] = e.ToString() });
            }
            string done = Path.ChangeExtension(file, ".json");
            File.WriteAllText(done + ".part", answer);
            if (File.Exists(done)) File.Delete(done);
            File.Move(done + ".part", done);
        }
    }

    /// <summary>Wait this long, in real time, before the step goes on (no frames are taken meanwhile).</summary>
    public sealed class DemoPause
    {
        public readonly double Seconds;
        public DemoPause(double seconds) => Seconds = seconds;
    }

    /// <summary>
    /// A rectangle of the desktop recorded a frame per beat: the editor windows put on it, each where it stands, or a
    /// camera's render filling it. The pointer is drawn at encode time from where the frame says it is.
    /// </summary>
    public sealed class DemoStage
    {
        public readonly string OutDir;
        public RectInt Rect { get; private set; }  // the stage, in desktop pixels (Reframe changes it)
        public readonly int Fps;
        public readonly List<EditorWindow> Windows = new List<EditorWindow>();  // bottom first
        public Vector2 Cursor;  // desktop pixels
        public bool CursorVisible = true;
        public bool Pressed;
        public string Caption = "", Segment = "";
        /// <summary>When set, the frame is this camera's render, not the windows (Play Mode).</summary>
        public Camera FrameCamera;
        /// <summary>Called before each frame is read (move a camera, settle an animation).</summary>
        public Action BeforeFrame;

        static readonly Color32 Background = new Color32(38, 38, 38, 255);
        int _index;
        string _lastFile;
        Color32[] _last;
        Texture2D _canvas;
        Color32[] _pixels;

        const string IndexKey = "m3trik.demo.frameIndex";

        public DemoStage(string outDir, RectInt rect, int fps = 20)
        {
            OutDir = outDir;
            Fps = fps;
            Directory.CreateDirectory(outDir);
            _index = SessionState.GetInt(IndexKey, 0);
            Reframe(rect);
        }

        /// <summary>
        /// The stage from here: <paramref name="rect"/> and, where given, the <paramref name="windows"/> on it (bottom
        /// first). A segment shows the scene only while something happens in it (USER 11-30): one where nothing does is
        /// reframed on the tool's window alone, and its clip is that rectangle's size. Called right after
        /// <see cref="Begin"/>, before the segment's first frame: a segment is one size (the encoder refuses one that is
        /// not). A pointer left outside the new frame starts at its middle.
        /// </summary>
        public void Reframe(RectInt rect, params EditorWindow[] windows)
        {
            Rect = rect;
            if (_canvas != null) UnityEngine.Object.DestroyImmediate(_canvas);
            // Kept through a build's unloading of unused assets: only this stage holds it.
            _canvas = new Texture2D(rect.width, rect.height, TextureFormat.RGBA32, false) { hideFlags = HideFlags.HideAndDontSave };
            _pixels = new Color32[rect.width * rect.height];
            _last = null;  // a frame of another size is never the same frame
            _lastFile = null;
            if (windows != null && windows.Length > 0)
            {
                Windows.Clear();
                Windows.AddRange(windows);
            }
            if (Cursor.x < rect.x || Cursor.y < rect.y || Cursor.x >= rect.xMax || Cursor.y >= rect.yMax)
                Cursor = new Vector2(rect.x + rect.width / 2f, rect.y + rect.height / 2f);
        }

        // ---- recording ------------------------------------------------------------------------------------------
        /// <summary>How many frame records this segment has written: the next one's place in it.</summary>
        public int Records { get; private set; }

        public void Begin(string segment, string title = "")
        {
            Segment = segment;
            Caption = "";
            Records = 0;
            Write(new Dictionary<string, object> { ["event"] = "segment", ["segment"] = segment, ["title"] = title });
        }

        public void Say(string caption) => Caption = caption;

        /// <summary>Read the stage as it stands now; <paramref name="hold"/> is how many beats the frame stays up.</summary>
        public void Frame(int hold = 1)
        {
            BeforeFrame?.Invoke();
            Compose();
            string name;
            if (_last != null && _lastFile != null && Same(_last, _pixels)) name = _lastFile;  // the stage unchanged: one file, the pointer moved
            else
            {
                name = $"f{_index:00000}.png";
                _canvas.SetPixels32(_pixels);
                _canvas.Apply(false);
                File.WriteAllBytes(Path.Combine(OutDir, name), _canvas.EncodeToPNG());
                _last = (Color32[])_pixels.Clone();
                _lastFile = name;
            }
            var record = new Dictionary<string, object>
            {
                ["event"] = "frame", ["file"] = name, ["hold"] = Math.Max(1, hold), ["segment"] = Segment,
                ["cursor"] = CursorVisible ? new List<object> { (double)(Cursor.x - Rect.x), (double)(Cursor.y - Rect.y) } : null,
                ["pressed"] = Pressed, ["mods"] = new List<object>(), ["caption"] = Caption,
            };
            Write(record);
            Records++;
            _index++;
            SessionState.SetInt(IndexKey, _index);
        }

        /// <summary>Hold the stage as it stands for <paramref name="seconds"/>.</summary>
        public void Wait(double seconds) => Frame(Math.Max(1, (int)Math.Round(seconds * Fps)));

        public void End() => Write(new Dictionary<string, object> { ["event"] = "end" });

        void Write(Dictionary<string, object> record)
            => DemoLog.Append(Path.Combine(OutDir, "frames.jsonl"), M3trik.Unitytk.Core.Json.Write(record));

        static bool Same(Color32[] a, Color32[] b)
        {
            if (a.Length != b.Length) return false;
            for (int i = 0; i < a.Length; i++)
                if (a[i].r != b[i].r || a[i].g != b[i].g || a[i].b != b[i].b) return false;
            return true;
        }

        // ---- reading the windows --------------------------------------------------------------------------------
        static readonly FieldInfo ParentField = typeof(EditorWindow).GetField("m_Parent", BindingFlags.Instance | BindingFlags.NonPublic);
        static readonly Type GuiViewType = typeof(EditorWindow).Assembly.GetType("UnityEditor.GUIView");
        static readonly MethodInfo GrabPixels = GuiViewType.GetMethod("GrabPixels", BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public);
        static readonly MethodInfo RepaintNow = GuiViewType.GetMethod("RepaintImmediately", BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public);
        static readonly PropertyInfo ScreenPosition = typeof(EditorWindow).Assembly.GetType("UnityEditor.View")
            .GetProperty("screenPosition", BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public);

        /// <summary>The view an editor window is drawn in (its dock area, with its tab), or null.</summary>
        public static object HostOf(EditorWindow window) => window == null ? null : ParentField.GetValue(window);

        /// <summary>Where the window's view stands on the desktop, its tab included.</summary>
        public static Rect ViewRect(EditorWindow window)
        {
            object host = HostOf(window);
            return host == null ? window.position : (Rect)ScreenPosition.GetValue(host);
        }

        /// <summary>A point of a window's panel (an element's <c>worldBound</c>, a pointer's position) on the desktop.</summary>
        public static Vector2 ToDesktop(EditorWindow window, Vector2 panelPoint)
        {
            Rect view = ViewRect(window);
            return view.position + panelPoint;
        }

        /// <summary>The window's view as it stands now: its own pixels, read from the GPU (rows top first).</summary>
        public static Color32[] Read(EditorWindow window, out int width, out int height)
        {
            object host = HostOf(window);
            Rect view = ViewRect(window);
            float scale = EditorGUIUtility.pixelsPerPoint;
            width = Mathf.RoundToInt(view.width * scale);
            height = Mathf.RoundToInt(view.height * scale);
            if (host == null || width < 2 || height < 2) return null;
            RepaintNow.Invoke(host, null);
            var rt = RenderTexture.GetTemporary(width, height, 0, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
            var active = RenderTexture.active;
            try
            {
                GrabPixels.Invoke(host, new object[] { rt, new Rect(0, 0, width, height) });
                RenderTexture.active = rt;
                var image = new Texture2D(width, height, TextureFormat.RGBA32, false);
                image.ReadPixels(new Rect(0, 0, width, height), 0, 0);
                image.Apply(false);
                Color32[] raw = image.GetPixels32();
                UnityEngine.Object.DestroyImmediate(image);
                return raw;  // a view's grab lands rows top first (measured), unlike a render
            }
            finally
            {
                RenderTexture.active = active;
                RenderTexture.ReleaseTemporary(rt);
            }
        }

        /// <summary>How many times its size, each way, a camera's frame is rendered at before it is averaged down: a
        /// filter's pleats and a wire mesh are finer than a pixel, and multisampling smooths outlines alone.</summary>
        const int Oversample = 2;

        /// <summary>A camera's render at the stage's size (rows top first), through the project's pipeline.</summary>
        public static Color32[] Render(Camera camera, int width, int height)
        {
            var full = RenderTexture.GetTemporary(width * Oversample, height * Oversample, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB, 4);
            var rt = RenderTexture.GetTemporary(width, height, 0, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB);
            var active = RenderTexture.active;
            try
            {
                (M3trik.Unitytk.Kernel.RenderPipelineHosts.Current ?? M3trik.Unitytk.Kernel.RenderPipelineHosts.BuiltIn).Render(camera, full);
                full.filterMode = FilterMode.Bilinear;
                Graphics.Blit(full, rt);
                RenderTexture.active = rt;
                var image = new Texture2D(width, height, TextureFormat.RGBA32, false);
                image.ReadPixels(new Rect(0, 0, width, height), 0, 0);
                image.Apply(false);
                Color32[] raw = image.GetPixels32();
                UnityEngine.Object.DestroyImmediate(image);
                return FlipRows(raw, width, height);
            }
            finally
            {
                RenderTexture.active = active;
                RenderTexture.ReleaseTemporary(full);
                RenderTexture.ReleaseTemporary(rt);
            }
        }

        /// <summary>Unity's rows run bottom first; a frame's top first.</summary>
        static Color32[] FlipRows(Color32[] raw, int width, int height)
        {
            var rows = new Color32[raw.Length];
            for (int y = 0; y < height; y++) Array.Copy(raw, (height - 1 - y) * width, rows, y * width, width);
            return rows;
        }

        void Compose()
        {
            for (int i = 0; i < _pixels.Length; i++) _pixels[i] = Background;
            if (FrameCamera != null)
            {
                Color32[] shot = Render(FrameCamera, Rect.width, Rect.height);
                Paste(shot, Rect.width, Rect.height, 0, 0);
                return;
            }
            foreach (EditorWindow window in Windows)
            {
                if (window == null) continue;
                Color32[] view = Read(window, out int w, out int h);
                if (view == null) continue;
                Rect at = ViewRect(window);
                Paste(view, w, h, Mathf.RoundToInt(at.x) - Rect.x, Mathf.RoundToInt(at.y) - Rect.y);
            }
        }

        // Rows top first into the canvas, whose rows Texture2D keeps bottom first.
        void Paste(Color32[] rows, int width, int height, int left, int top)
        {
            for (int y = 0; y < height; y++)
            {
                int fy = top + y;
                if (fy < 0 || fy >= Rect.height) continue;
                int dest = (Rect.height - 1 - fy) * Rect.width;
                for (int x = 0; x < width; x++)
                {
                    int fx = left + x;
                    if (fx < 0 || fx >= Rect.width) continue;
                    Color32 c = rows[y * width + x];
                    c.a = 255;
                    _pixels[dest + fx] = c;
                }
            }
        }

        // ---- the pointer: UI Toolkit's own event path -------------------------------------------------------------
        /// <summary>The panel point of an element's center (or of <paramref name="at"/>, 0..1 across it).</summary>
        public static Vector2 PointOf(VisualElement element, Vector2? at = null)
        {
            Rect b = element.worldBound;
            Vector2 f = at ?? new Vector2(0.5f, 0.5f);
            return new Vector2(b.x + b.width * f.x, b.y + b.height * f.y);
        }

        /// <summary>Move the pointer to <paramref name="panelPoint"/> of <paramref name="window"/> over <paramref name="seconds"/>, eased, a frame per beat.</summary>
        public IEnumerator Glide(EditorWindow window, Vector2 panelPoint, double seconds = 0.5)
        {
            Vector2 start = Cursor, end = ToDesktop(window, panelPoint);
            int beats = Math.Max(1, (int)Math.Round(seconds * Fps));
            for (int beat = 1; beat <= beats; beat++)
            {
                float t = beat / (float)beats;
                float eased = t * t * (3f - 2f * t);
                Cursor = Vector2.Lerp(start, end, eased);
                Send(window, EventType.MouseMove, 0);
                yield return null;
                Frame();
            }
        }

        /// <summary>Glide to an element, then press and release on it (a click a person makes).</summary>
        public IEnumerator Click(EditorWindow window, VisualElement element, Vector2? at = null, double seconds = 0.5, double hold = 0.3)
        {
            yield return Glide(window, PointOf(element, at), seconds);
            Pressed = true;
            Send(window, EventType.MouseDown, 0);
            yield return null;
            Frame(2);
            Pressed = false;
            Send(window, EventType.MouseUp, 0);
            yield return null;
            yield return null;
            Frame();
            if (hold > 0) Wait(hold);
        }

        /// <summary>A pointer event at the pointer's place in <paramref name="window"/>'s panel, dispatched as the panel dispatches a person's.</summary>
        public void Send(EditorWindow window, EventType type, int button, int clicks = 1)
        {
            Vector2 local = Cursor - ViewRect(window).position;
            var imgui = new Event { type = type, mousePosition = local, button = button, clickCount = clicks, pointerType = UnityEngine.PointerType.Mouse };
            VisualElement root = window.rootVisualElement;
            EventBase evt;
            switch (type)
            {
                case EventType.MouseDown: evt = PointerDownEvent.GetPooled(imgui); break;
                case EventType.MouseUp: evt = PointerUpEvent.GetPooled(imgui); break;
                default: evt = PointerMoveEvent.GetPooled(imgui); break;
            }
            using (evt) root.SendEvent(evt);
        }

        /// <summary>Let the editor run for <paramref name="seconds"/> of real time, a frame per beat.</summary>
        public IEnumerator Settle(double seconds = 0.3)
        {
            int beats = Math.Max(1, (int)Math.Round(seconds * Fps));
            double step = 1.0 / Fps;
            for (int i = 0; i < beats; i++)
            {
                yield return new DemoPause(step);
                Frame();
            }
        }
    }

    /// <summary>
    /// A demo's steps run one after another on the editor's update, each a coroutine; each logged as it ends
    /// (<c>step_ok</c> / <c>step_error</c>), then <c>done</c>. A step's yield of null waits one editor update, of a
    /// <see cref="DemoPause"/> that long, of an <see cref="IEnumerator"/> runs it first. The step index survives a
    /// domain reload (SessionState): a step that enters Play Mode ends there, and the next one starts after it.
    /// </summary>
    public sealed class DemoRunner
    {
        const string StepKey = "m3trik.demo.step", DoneKey = "m3trik.demo.done";
        readonly List<Func<IEnumerator>> _steps;
        readonly List<string> _names;
        readonly Stack<IEnumerator> _stack = new Stack<IEnumerator>();
        int _index;
        double _until;

        static DemoRunner _running;

        public DemoRunner(IEnumerable<(string name, Func<IEnumerator> step)> steps)
        {
            _steps = steps.Select(s => s.step).ToList();
            _names = steps.Select(s => s.name).ToList();
            _index = SessionState.GetInt(StepKey, 0);
            if (_running != null) EditorApplication.update -= _running.Tick;  // one runner at a time
            _running = this;
            EditorApplication.update += Tick;
        }

        /// <summary>The step about to run, by name.</summary>
        public string Next => _index < _names.Count ? _names[_index] : null;

        void Tick()
        {
            if (EditorApplication.isCompiling || EditorApplication.isUpdating) return;
            if (EditorApplication.isPlayingOrWillChangePlaymode && !EditorApplication.isPlaying) return;  // mid-switch
            if (EditorApplication.timeSinceStartup < _until) return;
            try
            {
                if (_stack.Count == 0)
                {
                    if (_index >= _steps.Count)
                    {
                        EditorApplication.update -= Tick;
                        if (!SessionState.GetBool(DoneKey, false))
                        {
                            SessionState.SetBool(DoneKey, true);
                            DemoLog.Write("done");
                        }
                        return;
                    }
                    _stack.Push(_steps[_index]());
                }
                Advance();
            }
            catch (Exception e)
            {
                DemoLog.Write("step_error", "step", _names[_index], "error", e.ToString());
                _stack.Clear();
                Finish();
            }
        }

        void Advance()
        {
            while (_stack.Count > 0)
            {
                IEnumerator top = _stack.Peek();
                if (!top.MoveNext())
                {
                    _stack.Pop();
                    if (_stack.Count == 0)
                    {
                        DemoLog.Write("step_ok", "step", _names[_index]);
                        Finish();
                    }
                    continue;
                }
                object said = top.Current;
                if (said is IEnumerator nested)
                {
                    _stack.Push(nested);
                    continue;
                }
                if (said is DemoPause pause) _until = EditorApplication.timeSinceStartup + pause.Seconds;
                return;  // null, or a pause: the editor runs an update first
            }
        }

        void Finish()
        {
            _index++;
            SessionState.SetInt(StepKey, _index);
        }
    }
}

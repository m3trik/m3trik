# Quality assurance

**Nav**: [← m3trik](../../AGENTS.md) · [README](../../README.md) · [Code standard](CODE_STANDARD.md) · [Codebase manifest](CODEBASE_MANIFEST.md)

The tools that prove a result right, find what is wrong in a scene and say what a scene holds: what each is for, why they stand apart from the tools they judge, and where a new one goes. The rules for writing a test are [CODE_STANDARD §9](CODE_STANDARD.md#9-tests).

## What it is for

A tool can finish without an error and still leave a mesh torn, an animation shifted or a vertex following the wrong joint. When each tool, test and agent measures that in its own way, they disagree about what is right, and none can say why. So the judging is a set of tools of its own, built to five goals:

1. **One verdict.** Each question about a result is answered in one place, from plain data. The tool that made the result, its tests and an agent get the same answer in Maya, in Blender and from a file.
2. **An answer to act on.** It says what is off, by how much, where, and past which limit. Every limit is the caller's to set.
3. **Scenes nobody thought of.** A tool's own tests hold the cases its author had in mind. The trial supplies the others.
4. **Found while it is cheap.** The command that runs a change's tests also tries the scene tool that changed, so whoever changed it, a person or an agent, need not know the trial exists.
5. **Never in a person's session.** Tests and trials run in applications they launched themselves, the windows out of sight.

## The tools

Five kinds, told apart by the question they answer. `mtk` is mayatk and `ptk` is pythontk; what is listed for `mtk` has the same name in blendertk (`btk`) unless the row says Maya.

### Checks: is the result still right?

A check holds a result to the original it was made from, or, where the table says so, reads it alone. The judging is pythontk's and needs no application; each host library reads its scene into it.

| Check | What it finds | From a scene |
|:--|:--|:--|
| `ptk.ShapeCheck` | a surface that strayed, faces turned over, parts lost, holes opened | `mtk.compare_shape` |
| `ptk.UvCheck` | a layout that overlaps or leaves its tile, and one an edit changed | `mtk.compare_uvs` |
| `ptk.MotionCheck` | an object that no longer moves as it did: how far off, at which frame | `mtk.compare_motion` |
| `ptk.DeformCheck` | a skinned vertex that no longer goes where it did, and the joint to blame | `mtk.compare_deform` |
| `ptk.SurfaceCheck` | normals, hard edges, vertex colors and face materials that changed | `mtk.compare_surface` |
| `ptk.ImageCheck` | where two pictures differ, and what became of one: flipped, darker, a channel inverted | |
| `ptk.LookMatch` | a render lit unlike its reference, area by area | |
| `ptk.MeshCheck` | a mesh a game should not take as it is, read alone: parts pushed through each other, a piece that runs through itself, open edges, edges three faces share, more pieces or triangles than asked for | |
| `ptk.RigVerify` | a rebuilt rig that puts its points elsewhere than the original did | |
| `ptk.SceneCensus` | what a trip between Maya and Blender lost, added or changed | `mtk.SceneCensus` |
| `ptk.ExportVerifier` | a written GLB or FBX that is broken, or disagrees with the scene's records | Check GLB / FBX, in Scene's tools |
| `ptk.GltfValidator` | a glTF or GLB that breaks the format's standard, by the Khronos validator | |

### Reviews: does it look right?

A number can fall while a shape stays wrong. `ptk.IssueReview` keeps what an agent or a person sees beside the source: each fault's place, its kind, and what became of it in the next version. The checks above feed it, and what they say there is a suggestion until someone confirms it. The reviews kept in one folder teach the next one: a kind of suggestion that mostly proved wrong is held back (`ptk.IssueRecord`).

The first draft is looked at for its basic shapes alone: a molded lug built as a bolted block stays wrong at every size. Those faults are `IssueReview.rebuild`, and no size is tuned while it holds one. What a version took to make stands in the same file (`log_work`): `session_cost.py --review` reads the minutes and the tokens from an agent session's own log.

### Diagnostics: what is wrong in this scene?

A diagnostic reads a scene as it stands, with no original to hold it to, and repairs what it finds where asked. They are one namespace, `mtk.Diagnostics`, in `core_utils/diagnostics`.

| Diagnostic | What it finds |
|:--|:--|
| `mtk.MeshDiagnostics` | faces, edges and vertices a game engine or a bake cannot use: n-gons, non-manifold parts, faces of no area |
| `mtk.TransformDiagnostics` | axes that are not perpendicular, which do not survive an export |
| `mtk.UvDiagnostics` | empty and spare UV sets, and whether a lightmap layout is fit to bake |
| `mtk.AnimCurveDiagnostics` (Maya) | corrupt curves, and visibility keys that blend where they should switch |
| `mtk.SceneDiagnostics` | textures read in the wrong color space; in Maya, unknown plug-ins and mangled names too |
| `mtk.SceneAnalyzer` | what makes a scene too heavy for a game, worst first: the panel's Get Scene Info |

Three panels hold a scene to something outside it: [Shot Manifest](https://github.com/m3trik/tentacle/blob/main/docs/tools/shot_manifest.md) to its build sheet, [Hierarchy Sync](https://github.com/m3trik/tentacle/blob/main/docs/tools/hierarchy_sync.md) to a reference file, and the [Scene Exporter](https://github.com/m3trik/tentacle/blob/main/docs/tools/scene_exporter.md) to what the export needs, where a failed check stops the run and asks.

### Reports: what does it hold?

A report states what is there and judges nothing. It lives with its subject, not with the diagnostics: a library reads its own report (the UV budget asks the materials for their textures), and diagnostics ranks above every library it reads.

| Report | What it states | In the panels |
|:--|:--|:--|
| `mtk.SegmentKeys` | the frames each object moves over | Get Animation Info |
| `mtk.MatUtils.get_mat_info`, `mtk.MatUtils.get_texture_info` | each material and its textures: size, format, bit depth | Get Material Info |
| `mtk.UvUtils.analyze_uv_budget` (Maya) | how many maps some surfaces need, and at what texel density | |
| `mtk.EnvUtils.get_env_info` | the application, its version, its folders and the open scene | |

### Trying a tool: does it hold in any scene?

| Part | What it does |
|:--|:--|
| `mtk.Trial` | runs a tool over awkward scenes and names the fewest conditions that break it |
| `uitk.testing.PanelStage` | opens a tool's real panel, or a page of tentacle's menu, out of sight, clicks and types in it, and takes its picture |
| `uitk.testing.PanelSweep` | opens every panel of a package, and reports each warning and each control cut short |

```python
report = mtk.Trial(mtk.mirror, options={"axis": ["x", "-z"]}, keeps=["shape", "surface"]).run()
```

In each scene the trial asks: did the tool raise, did anything it was not given change, does one undo bring the scene back, and is the result the same where it should not matter (the scene's units, a name used twice, auto key). `keeps` names the checks its result must pass as well. The scenes combine what breaks tools, such as instancing, skinning, constraints, locked channels and mirrored scale, so that every two conditions that can meet do.

## What a change goes through

1. **Its tests and its trial**, in the turn that makes it: `python m3trik/scripts/affected_tests.py <files> --run` runs the tests the change reaches, tries the scene tool it touched and opens the panel it changed. It names a tool that has no trial yet.
2. **The rules a check can hold**: `python m3trik/scripts/affected_gates.py <files> --run`. Every gate is listed in [`scripts/AGENTS.md`](../../scripts/AGENTS.md).
3. **A full run before a release**, inside Maya, Blender and Unity, recorded against the exact source that ships.

## Where a new one goes

| What you have | Where it goes |
|:--|:--|
| A question about a result that three places already answer for themselves | a check in pythontk, beside the data it judges; the three move onto it |
| A fault to find in a scene as it stands | its subject's class in `core_utils/diagnostics`, in both hosts |
| Something to state about a scene | its subject's own library, as records a caller can read; `ptk.ReportDoc` draws them |
| A fault that shows only in some scenes | the scene's condition, one value in each host's `testing/trial_host.py`, so every tool meets it |
| A new scene tool | its line in the library's `tests/trials.py`: the call, its options, what it must keep |

## Decisions

| Date | Decision | Why |
|:--|:--|:--|
| 2026-12-23 | **Checks judge plain data, in pythontk,** apart from the tools and from both hosts. | Maya and Blender each had a rule of their own for a lightmap layout fit to bake, and each was wrong about some. One judge, given what a host reads, cannot differ between them. |
| 2026-12-23 | **A tool may call a check, never the trial.** `testing` is the top part of each library, and no product code imports it. | A tool holds its own result to a check while it works: a level of detail to its limit, say. What builds awkward scenes has no place in an artist's session. |
| 2026-12-23 | **The trial pairs its conditions** and shrinks a failure to the fewest that cause it. | Every combination would be millions of scenes; every pair of them takes two hundred at most, a tool's own options included. The shrunk scene then says where to look. |
| 2026-12-23 | **The test command brings the trial up,** not a rule every agent loads. | A rule costs every session, and is forgotten in the one that needs it. |
| 2026-12-24 | **Reports stay with their subject;** this page is what lists them together. | Moved into diagnostics, the libraries that read them would depend on a part that ranks above them. |

## See also

- [CODE_STANDARD §9](CODE_STANDARD.md#9-tests): how a test is written, and what a run must prove.
- [Test badge standard](TEST_BADGE_STANDARD.md): what the number on each front page counts.

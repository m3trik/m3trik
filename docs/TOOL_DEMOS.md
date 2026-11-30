# Tool demos

One small job, a filter service in five steps, taken through four tools: written as a build sheet,
built into shots in Maya, edited on a timeline, exported, and built into a playable task in Unity.
Every clip is the real tool at work, recorded by script. Each tool's own page has a clip beside every
feature it explains; this page shows the one that matters most from each, and links the rest.

## Shot Manifest: a sheet becomes shots

A procedure is usually written first as a spreadsheet, by someone other than the animator: a row for
each step and for what happens in it. The Shot Manifest takes that sheet as the plan. **Assess** holds
the scene to it and says what is off, down to the part the sheet names and the scene lacks. **Build**
makes a shot per step, in sheet order, with each step's narration and the fades its rows ask for
already keyed, and it never changes an animator's keys, a hand-edited shot or a locked one. What is
changed in the panel (a step renamed, an object moved to another step, a behavior switched off) is
kept as edits saved with the scene: the sheet itself is never written.

![Assess, then Build: five shots land on the timeline with their keys and narration, and one row stays red for a part the scene lacks](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_manifest_assess_build.gif)

[The Shot Manifest's page](https://github.com/m3trik/mayatk/blob/main/docs/shot_manifest.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/shot_manifest.mp4)

## Shot Sequencer: edit one shot, the rest follow

On a plain timeline, making one step longer means moving every key and sound after it by hand. Here a
shot is the unit: drag a shot's edge and every later shot moves with its keys and its narration, the
gaps between them kept. Ctrl moves the edge alone and Shift retimes the shot's own keys into its new
length, and either can be pressed or let go mid-drag. The scene stays the source of truth: every edit
is written to it as one undo step, so the Graph Editor and an export never disagree with the timeline.
Under the shots, each animated object is a track whose keys are worked as clips, as rows or as curves.

![A shot's edge dragged: the later shots ripple with their keys and audio; Ctrl moves the edge alone, Shift retimes the shot's keys](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_sequencer_ripple.gif)

[The Shot Sequencer's page](https://github.com/m3trik/mayatk/blob/main/docs/shot_sequencer.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/shot_sequencer.mp4)

## Scene Exporter: checked, converted for its target, the scene left as authored

One press takes a scene to its target. First its **validation checks** hold the scene to what a
delivery must be: no part on a default material, no hidden or overlapping geometry, no texture that
fails to resolve, no file reference left in. A failed check stops the export before anything is
written, and its dialog and the log name the object. It writes FBX and USD, and **GLB, which Maya does
not export itself**, converted from the FBX it has just checked. What a target needs changed is
changed **for the file only**: constraints, IK and driven keys are baked to plain keys on a layer of
their own, and textures are packed into the layout the target reads (Unity, Unreal, glTF) in staged
copies; then what was staged is put back. So one authored scene serves several targets, each a
**saved preset**. In an FBX, each shot ships as takes under their own names, ready to import as clips.

![An export stopped by a check: the dialog and the log name the shape on a default material; with that fixed, every check passes and the FBX and GLB are written](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/scene_exporter_checks.gif)

[The Scene Exporter's page](https://github.com/m3trik/mayatk/blob/main/docs/scene_exporter.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/scene_exporter.mp4)

## Unity Manifest: the same sheet becomes a playable task

In Unity the same sheet and the exported file become a table: a row for each step, each part's
behaviors as chips. **Assess** is the build's own dry run, so what the table says and what **Build**
then does cannot differ. Build places the delivery, which arrives lit by the lightmaps baked in Maya,
and builds every row: what is pointed at, highlighted, taken in hand and played. A behavior is edited
where it shows: its chip turns it off for one part or everywhere and opens its settings for that part
alone, and **+** adds one the sheet lacks. The sheet is never written: each edit is kept in the
project and every later build goes by it, as it does by a helper moved in the scene. When the sheet or
the delivery changes, only what changed is built again.

![Build: the delivery placed, lit by its own lightmaps, every row built; then a behavior's settings changed for one part from its chip, kept as an edit](https://raw.githubusercontent.com/m3trik/unitytk/main/docs/images/unity_manifest_build.gif)

The task it builds, played at its own pace:

![The built task played: the door seen into, the key taken and the latch turned, four screws backed out, the old filter out and the new one in, the fault light out and the green on](https://raw.githubusercontent.com/m3trik/unitytk/main/docs/images/unity_manifest_play.gif)

[The Manifest's page](https://github.com/m3trik/unitytk/blob/main/docs/manifest.md) ·
[the Tasks kit](https://github.com/m3trik/unitytk/blob/main/docs/tasks.md) ·
[the whole demo (MP4)](https://github.com/m3trik/unitytk/blob/main/docs/images/unity_manifest.mp4)

## How the clips are made

`python scripts/record_demos.py <demo>` launches an instance of the host for the run, hidden, drives
the real panel with synthetic input from a scenario under [`scripts/demos/`](../scripts/demos/), and
encodes one clip per feature plus the joined demo, and the stills its pages lead with. A clip shows the
scene only while something happens in it; otherwise it is the tool's panel alone. Nothing is staged by
hand, so the clips and stills are recorded again when a tool changes.

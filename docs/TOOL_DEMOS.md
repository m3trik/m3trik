# Tool demos

A project manager writes a procedure as a spreadsheet, and that sheet is the source of truth for
everything built from it. In Maya or Blender it sets up the scene's existing assets, and it is the
standard the scene is checked against. The export carries that setup to the engine inside the file,
checked and converted for its target while the scene stays as authored. In Unity the same sheet builds
the interactive scene in one click, from behaviors a developer then fine-tunes.

```
the sheet ─► Shot Manifest ─► Shot Sequencer ─► Scene Exporter ─► FBX, GLB ─┐
    │        setup and QA     timing by shot    QA, conversions             ▼
    └─────────────────────── the same sheet ───────────────────────► Unity Manifest ─► the scene, built
```

Below, a five-step filter service goes through each stage. Every clip is the real tool at work,
recorded by script. The DCC tools are each one panel that runs in Maya and Blender.

## The sheet: the source of truth

A sheet is a row for each step, then a row for each thing that happens in it: one word and the objects
it is about. No prose is interpreted, so every tool reads it the same way.

Each stage reads the sheet itself and never writes it. Where one disagrees (a step renamed, a behavior
switched off), the difference is kept there as an edit and exported for the sheet's owner. Names are
checked, never retyped: `B01_1` is a cell in the sheet, a take in the FBX and the clip that row plays
in Unity.

## Shot Manifest: setup and QA in the DCC

The assets and their animation already exist. The sheet adds the structure around them, and a standard
to hold them to.

![Assess, then Build: five shots land on the timeline with their keys and narration, and one row stays red for a part the scene lacks](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_manifest_assess_build.gif)

Then the scene and the sheet both move on:

![The gasket added to the scene and found by Assess; the sheet returns with a step added, and Build inserts its shot as the later shots move with their keys](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_manifest_stays_current.gif)

[At a glance](https://github.com/m3trik/tentacle/blob/main/docs/tools/shot_manifest.md) ·
[the full reference](https://github.com/m3trik/tentacle/blob/main/docs/tools/shot_manifest.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/shot_manifest.mp4)

## Shot Sequencer: the shots, timed by hand

On a plain timeline, making one step longer means moving every key and sound after it by hand. Here
the shot is the unit: drag a shot's edge and every later shot moves with its keys and its narration,
the gaps kept. Only Shift retimes the shot's own keys, and Ctrl moves the edge alone.

Maya's Time Editor and Blender's NLA edit by range only once animation is moved into their clips. Here
the keys stay ordinary keys and a shot is a named range over them, each edit one undo step, so the
Graph Editor, the sequencer and an export read the same curves.

![A shot's edge dragged: the later shots ripple with their keys and audio; Ctrl moves the edge alone, Shift retimes the shot's keys](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_sequencer_ripple.gif)

[At a glance](https://github.com/m3trik/tentacle/blob/main/docs/tools/shot_sequencer.md) ·
[the full reference](https://github.com/m3trik/tentacle/blob/main/docs/tools/shot_sequencer.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/shot_sequencer.mp4)

## Scene Exporter: checked, converted, carrying its data

An export is where a scene's problems get through, and where a scene gets altered to suit one engine.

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

[At a glance](https://github.com/m3trik/tentacle/blob/main/docs/tools/scene_exporter.md) ·
[the full reference](https://github.com/m3trik/tentacle/blob/main/docs/tools/scene_exporter.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/scene_exporter.mp4)

## Unity Manifest: built in one click, then tuned

In an engine, a step-by-step task is wired by hand: for every step, what can be selected, with which
tool in hand, which clip plays, what is highlighted, what the page says. The sheet already says all of
it.

![Build: the delivery placed, lit by its own lightmaps, every row built; then a behavior's settings changed for one part from its chip, kept as an edit](https://raw.githubusercontent.com/m3trik/unitytk/main/docs/images/unity_manifest_build.gif)

The scene it builds, played at its own pace:

![The built task played: the door seen into, the key taken and the latch turned, four screws backed out, the old filter out and the new one in, the fault light out and the green on](https://raw.githubusercontent.com/m3trik/unitytk/main/docs/images/unity_manifest_play.gif)

[The Manifest's page](https://github.com/m3trik/unitytk/blob/main/docs/tools/manifest.md) ·
[the Tasks kit](https://github.com/m3trik/unitytk/blob/main/docs/reference/tasks.md) ·
[the whole demo (MP4)](https://github.com/m3trik/unitytk/blob/main/docs/images/unity_manifest.mp4)

## Behaviors: the building blocks

What Build wires is not a script per step. It is seventeen words, each a building block with one
mechanism, and a specific behavior is a block with settings.

[The sheet's format and its words](https://github.com/m3trik/pythontk/blob/main/docs/reference/formats/build_sheets.md)

## How the clips are made

`python scripts/record_demos.py <demo>` launches a hidden instance of the host and drives the real
panel with synthetic input from a scenario under [`scripts/demos/`](../scripts/demos/). Nothing is
staged by hand, so the clips are recorded again when a tool changes.

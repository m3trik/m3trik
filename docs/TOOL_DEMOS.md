# Tool demos

One small job, a filter service in five steps, taken through four tools: written as a build sheet,
built into shots in Maya, edited on a timeline, exported, and built into a playable task in Unity.
Every clip is the real tool at work. Each tool's own page has a clip beside every feature it explains;
this page shows one from each and links the rest.

## Shot Manifest: a sheet becomes shots

Point it at the sheet a procedure is written in and it builds one shot per step, with the fades,
highlights and narration the sheet asks for already keyed. From then on it keeps the two in line:
Assess shows what the scene is missing, and Build updates it without touching an animator's keys.

![Assess, then Build: five shots appear with their keys](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_manifest_assess_build.gif)

[The Shot Manifest's page](https://github.com/m3trik/mayatk/blob/main/docs/shot_manifest.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/shot_manifest.mp4)

## Shot Sequencer: edit one shot, the rest follow

A timeline where a shot is the unit. Drag a shot's edge and every later shot moves with its keys and
its audio, gaps kept; hold a modifier to move the bound alone or to retime the shot's keys. Under the
shots: clips, a row per animated attribute, audio with its waveform, and a full graph editor.

![A shot's edge dragged: the later shots ripple with their keys and audio](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_sequencer_ripple.gif)

[The Shot Sequencer's page](https://github.com/m3trik/mayatk/blob/main/docs/shot_sequencer.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/shot_sequencer.mp4)

## Scene Exporter: fix, check, write, hand the scene back

One press runs the scene's fixes, holds it to its checks, writes FBX, GLB or USD, and hands the
scene back: what it changed only for the file is put back, and its repairs stay. A failed check stops
the export before anything is written and says which object.
In an FBX, each shot's takes ride out under their own names, ready to import as animation clips.

![An export: the tasks, the checks, the written file](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/scene_exporter_export.gif)

[The Scene Exporter's page](https://github.com/m3trik/mayatk/blob/main/docs/scene_exporter.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/scene_exporter.mp4)

## Unity Manifest: the same sheet becomes a playable task

In Unity, the same sheet and the exported file are assessed and built into a scene a person can play:
each row a behavior, each behavior built by its kit. When the sheet or the export changes, an update
is two clicks, and only what changed is rebuilt.

![Build: every row of the sheet built into the scene](https://raw.githubusercontent.com/m3trik/unitytk/main/docs/images/unity_manifest_build.gif)

[The Manifest's page](https://github.com/m3trik/unitytk/blob/main/docs/manifest.md) ·
[the whole demo (MP4)](https://github.com/m3trik/unitytk/blob/main/docs/images/unity_manifest.mp4)

## How the clips are made

`python scripts/record_demos.py <demo>` launches an instance of the host for the run, hidden, drives
the real panel with synthetic input from a scenario under [`scripts/demos/`](../scripts/demos/), and
encodes one clip per feature plus the joined demo, and the stills its pages lead with. Nothing is
staged by hand, so the clips and stills are recorded again when a tool changes.

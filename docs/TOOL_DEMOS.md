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
it is about. No prose is interpreted, so every tool reads it the same way. Four rows of the demo's step
`B01`, and what each stage makes of them:

| The sheet's row | The Shot Manifest, in Maya | The Unity Manifest |
|:---|:---|:---|
| `B01`, Remove the filter | A shot named `B01`, its narration keyed at its start | A step, with its page and its voice |
| `grab` `SCREWDRIVER` | Nothing: the row is Unity's | The screwdriver made holdable |
| `use` `SCREW_1` with `SCREWDRIVER`, clip `B01_1` | A take named `B01_1` inside that shot | A target that needs the screwdriver in hand and plays `B01_1` |
| `hide` `SCREW_1`, clip `B01_1` | The screw's fade, keyed into that take | Nothing: the fade arrives in the file |

Each stage reads the sheet itself and never writes it. Where one disagrees (a step renamed, a behavior
switched off), the difference is kept there as an edit and exported for the sheet's owner. Names are
checked, never retyped: `B01_1` is a cell in the sheet, a take in the FBX and the clip that row plays
in Unity.

## Shot Manifest: setup and QA in the DCC

The assets and their animation already exist. The sheet adds the structure around them, and a standard
to hold them to.

- **Setup, automated.** **Build** makes a shot for each step, with the takes its rows name, their
  fades and highlights keyed, and the step's narration at its start, rendered to speech until it is
  recorded. It builds on what is there: it never creates or renames an object the sheet names, and
  never changes an animator's keys, a shot edited by hand or a locked one.
- **QA against the sheet.** **Assess** compares the two and writes nothing. Each row says what
  differs: a part the sheet names and the scene lacks, an object in a shot that the sheet does not
  list, keys missing or left by an older setup, a cell the sheet itself has wrong, with its fix.
- **Kept up, not done once.** The sheet changes, and so does the scene. A step added to the sheet is
  inserted in order, the later shots moving with their keys, and a finding that is the sheet's goes
  back to its owner in the export.

![Assess, then Build: five shots land on the timeline with their keys and narration, and one row stays red for a part the scene lacks](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_manifest_assess_build.gif)

Then the scene and the sheet both move on:

![The gasket added to the scene and found by Assess; the sheet returns with a step added, and Build inserts its shot as the later shots move with their keys](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/shot_manifest_stays_current.gif)

[At a glance](https://github.com/m3trik/tentacle/blob/main/docs/tools/shot_manifest.md) ·
[the full reference](https://github.com/m3trik/mayatk/blob/main/docs/shot_manifest.md) ·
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
[the full reference](https://github.com/m3trik/mayatk/blob/main/docs/shot_sequencer.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/shot_sequencer.mp4)

## Scene Exporter: checked, converted, carrying its data

An export is where a scene's problems get through, and where a scene gets altered to suit one engine.
Here one press of **Export** does three things.

- **General QA, before anything is written.** The manifest checks the scene against the sheet. The
  exporter checks it against what goes wrong in any delivery: a part on a default material, hidden or
  overlapping geometry, a texture that fails to resolve, a file reference left in. A failed check
  stops the run and names the object. Each automatic repair arms a check of its own, so a fix that
  did not take fails the export too.
- **Conversions for the file, never the scene.** Constraints, IK and driven keys are baked on a layer
  of their own, and textures are packed for the target (Unity, Unreal, glTF) in staged copies.
  Everything staged is put back however the run ends. One scene serves several targets, each a saved
  **Preset**, GLB among them, which Maya does not export itself.
- **The setup travels in the file.** Each shot ships as takes under their own names. The scene's
  records (each shot's step and description, the narration's cues, the keyed fades and highlights,
  baked lightmaps) are embedded in the FBX as data, in a format declared once and read in Unity
  through generated types.

![An export stopped by a check: the dialog and the log name the shape on a default material; with that fixed, every check passes and the FBX and GLB are written](https://raw.githubusercontent.com/m3trik/mayatk/main/docs/images/scene_exporter_checks.gif)

[At a glance](https://github.com/m3trik/tentacle/blob/main/docs/tools/scene_exporter.md) ·
[the full reference](https://github.com/m3trik/mayatk/blob/main/docs/scene_exporter.md) ·
[the whole demo (MP4)](https://github.com/m3trik/mayatk/blob/main/docs/images/scene_exporter.mp4)

## Unity Manifest: built in one click, then tuned

In an engine, a step-by-step task is wired by hand: for every step, what can be selected, with which
tool in hand, which clip plays, what is highlighted, what the page says. The sheet already says all of
it.

- **One click.** **Build** places the model and builds every row's behavior, with the parts they
  share: a rig for the user where the scene has none, the placard, the voice. The demo's sheet is five
  steps and 36 rows, and the played clip below is what Build makes of it.
- **Then a developer fine-tunes, and the tuning survives.** Each behavior is a chip on its row: off
  for one part or everywhere, or with settings of its own. What a build placed (an arrow, a viewpoint,
  a page) is moved in the scene like any object. Every build records what it gave each part, so
  whatever differs afterward is a person's adjustment, and every later build keeps it.
- **With the DCC's export, or without it.** Given the Scene Exporter's file, what Maya already keyed
  is left to the file, so each behavior is built once. Given any other FBX or GLB, the sheet still
  builds.

![Build: the delivery placed, lit by its own lightmaps, every row built; then a behavior's settings changed for one part from its chip, kept as an edit](https://raw.githubusercontent.com/m3trik/unitytk/main/docs/images/unity_manifest_build.gif)

The scene it builds, played at its own pace:

![The built task played: the door seen into, the key taken and the latch turned, four screws backed out, the old filter out and the new one in, the fault light out and the green on](https://raw.githubusercontent.com/m3trik/unitytk/main/docs/images/unity_manifest_play.gif)

[The Manifest's page](https://github.com/m3trik/unitytk/blob/main/docs/manifest.md) ·
[the Tasks kit](https://github.com/m3trik/unitytk/blob/main/docs/tasks.md) ·
[the whole demo (MP4)](https://github.com/m3trik/unitytk/blob/main/docs/images/unity_manifest.mp4)

## Behaviors: the building blocks

What Build wires is not a script per step. It is seventeen words, each a building block with one
mechanism, and a specific behavior is a block with settings.

| Block | Does | Its children, by settings |
|:---|:---|:---|
| `use` | The user acts on a part and its take plays | A click; press and hold; a part brought to its slot; with a tool in hand |
| `highlight` | Marks a part while it matters | A glow; a ring; an outline; pulsing or steady |
| `button` | A choice on the placard | Next; go to a step; restart; exit; a wrong answer |
| `travel` | Brings the user to a viewpoint | As the step starts, or after Next; with a ring where they will stand |

- **Modular.** Every word is built from the same five parts: what starts it, what it requires, what
  it does, how it looks and where it sits. A setting belongs to its part, so `fade`, `hold` or `until` means one thing
  in every word, and a new form (press and hold in place of a click) is a setting's value, not new
  code.
- **Extendable.** A word is declared once, as data: its cells, its settings, its children. Both
  manifests' menus, chips, checks and search read that declaration, and no code knows a word by its
  name. A project adds its own with a declaration and a builder.
- **Tuned at any level.** A setting is the kit's default unless the task, the row or one object sets
  its own. Each shows where it was set and reverts to the level below, as a prefab override does.
- **Predictable.** **Assess** is the build's own dry run, so the table cannot say one thing and Build
  do another. A second build changes nothing, and a changed sheet rebuilds only the rows that differ.
  A row that cannot be built says so on the row, with its fix, never a silent skip or a guess. Nothing
  is built out of sight: everything a build makes is a chip a person can see, set or turn off.

[The sheet's format and its words](https://github.com/m3trik/pythontk/blob/main/docs/build_sheets.md)

## How the clips are made

`python scripts/record_demos.py <demo>` launches a hidden instance of the host and drives the real
panel with synthetic input from a scenario under [`scripts/demos/`](../scripts/demos/). Nothing is
staged by hand, so the clips are recorded again when a tool changes.

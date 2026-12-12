---
name: report
description: Write the message that ends a turn of work, so its reader knows in one screen what was built, why it was built that way and what still needs them. Use before the last message of any turn that changed files, ran a long task, made a design decision, or leaves anything unfinished, unverified or waiting on the user; when a reply puts a decision to the user; and when the Stop hook asks for the turn's report. A direct answer to a question needs no report.
---

# The turn's report

The reader comes back from other work to a pane scrolled to its last line. They see the bottom of
the last message first, glance at its top, and skim the middle. They hold a few things in mind at
once, not twenty. A report that puts the one thing they must do under everything that went fine
reads as "all done".

So the report is one message that fits one screen, in a fixed order, and it ends with what is open.

## The shape

```
<The ask, in the reader's words>: <what exists now, in a sentence>. <1 thing needs you, below.>
`built ● ─── tested ● ─── seen working ○`

## How it works          only when the turn built or reshaped something
<a small diagram, or three to five lines, that places it on the map the reader already has>

## Decisions made        only those the reader would veto, or needs in order to use the thing
- **<What was chosen>** over <the alternative>: <why>. Cost: <what it gives up>.

## Still open            always, and always last
🔴 **1 · Needs you** (a step: <its size>): <what it is>: <the step>. Reply `1 done`.
🔵 **Running:** <what it is>: <what happens when it ends>
⚪ **Not started:** <what it is>: <when it starts, or where it is logged>
```

With nothing open, the block is the one line `✅ **Nothing open.**` and its evidence in a clause.

## What earns space

- **One screen.** About 25 lines, pictures included. What does not fit stays where it already lives
  (the design file, the ledger, the changelog, the diff) and is linked. A design or a review too
  large for that goes on an artifact page; the report gives the link and the decisions. A chat pane
  folds nothing (it drops HTML), so detail is linked or left out, never tucked below.
- **Scaled to the turn.** A one-file fix is two lines: what changed, and the closing line. A
  section, the track or a picture appears only when it has something to say. A direct answer needs
  no report, a note saved to memory along the way included.
- **A line earns its place** when the reader would do, decide or understand something differently
  for it.
  - Kept: what they will notice or trip on. A changed default, a moved or renamed public name, a new
    command, a file they now edit differently, a step that left the usual procedure.
  - Left out: the steps taken, the files read, a file-by-file list, commit hashes, test counts,
    whatever the diff or the changelog already says.
  - Checks are reported by exception: one clause ("the affected tests pass") unless one failed, was
    skipped or surprised.
  - A surprise (a step done by hand, a plan that changed) is a decision or an open line, or it is
    left out.
- **The reader's words.** Never a label coined during the work, or an identifier without what it
  is. A line's first words say what it is about. No preamble, no closing offer.
- **Short, parallel lines.** A bullet is one idea in two lines at most. The items of a list are
  built alike. No bullet inside a bullet. Numbers are digits with their total ("27 of 62"), never
  "about half", in one unit throughout.

## The parts, in their fixed order

The outcome is the first line and `Still open` the last block, every time: the reader learns two
places to look. A part with nothing to say is left out, never moved, and the three headings shown
are the only ones.

- **The first line** names the ask it answers (the reader may have several sessions open), says
  what exists now, and counts what needs them.
- **The track** sits under the first line when the turn built or changed something. It is the
  work's own three to five stages in order, on one line of code font: a filled dot for each stage
  that has its evidence (a run, a capture), a hollow one for each still ahead, and nothing else on
  the line. Every stage is the turn's own to reach: none stands for a test by the reader, or for
  a commit or a release nobody asked for. It replaces any sentence about how far the work got.
- **How it works** ties the new thing to what the reader already knows: the repo and the layer it
  lives in, what calls it, what it replaces. It links the design file or architecture page that
  holds the whole picture, and a turn that changed that picture updates the page.
- **A picture where it beats a sentence**, two at most besides the track, each under a line that
  states its point in words. All are plain text in a code block, so they draw on any device:
  - structure or flow: boxes and arrows, seven boxes at most, the arrows labeled with verbs;
  - a reshape: before and after, one above the other;
  - two or more amounts compared: a bar each, twenty cells wide (`█████░░░░░`), followed by its
    number and its total;
  - three or more things compared on the same attributes: a table.

  A drawn diagram (a `mermaid` fence) only where the reader's pane is known to draw it: elsewhere it
  shows as code.
- **A decision made is a contrast**: what was chosen, over what, why, and what it costs. Three at
  most; the rest are in the design file. The heading says made: each is weighed, settled and built
  in. One that is still the reader's to make is no line here: it goes to a dialog. An assumption
  made in the reader's place is a decision made, and says it was assumed. A choice with nothing it
  was chosen over is no decision: it belongs to how it works.

## Still open

It holds everything the turn leaves that is not both done and proven, one line each, under the
status that is true of it now:

| Mark | Status | True when | The line ends with |
|:--|:--|:--|:--|
| 🔴 | `Needs you` | only the reader can move it: a step only they can take, a question a dialog left unanswered | the reply that reports it |
| 🔵 | `Running` | it is going by itself now: a build, a test run, an agent | what happens when it ends |
| 🟡 | `Not finished` | it was begun and part of it is left (a test still failing counts) | what is left, and when |
| ⚪ | `Not started` | it is agreed or found and nothing of it is done: queued, deferred, logged | when it starts, or where it is logged |
| 🟠 | `Blocked` | it waits on something that is not the reader: another session's work, a dependency | what unblocks it |
| 🟣 | `Not verified` | it is built and not proven: a check not run, a place the turn could not reach | why, and what would prove it |

A status says what is true now, never the nearest word: a build in flight is `Running`, the work
queued behind it `Not started`, and neither is `Not finished`.

It never holds what the reader did not ask for and needs no telling:

- **A test by the reader.** The turn does the testing its change needs, in a run or an app
  instance of its own, and the reader tests what they will, unasked: no line asks them to look,
  try or confirm. What the turn could not reach (a device, a license) is one `Not verified` line.
- **A commit, merge, push or release nobody asked for.** The state of the working tree is no line
  under any status: "nothing is committed", "not pushed", "it waits for your word". Work that
  waits on a step the reader did not ask for, or on a hold they set (a release on their word), is
  not open. It is a line only where they asked for the step and it did not happen.

How it is written:

- **Each line stands alone** (no "see above"), holds one item, starts with what it is and ends as
  its status says. 🔴 lines come first, the most urgent on top, then the table's order. Five lines
  at most: the rest are counted and linked ("and 4 older: PROMPTS.md"). The block is never left
  out to say nothing is open: the ✅ line says it.
- **A question is never a line.** Whatever the reader can answer is put to them in an option
  dialog during the turn: when it comes up, once the work that does not depend on it is done, and
  before the report at the latest. One question at a time, the recommended option first, each
  able to stand alone, what it shows (a sample, a picture) in the dialog's own preview: a message
  written above a dialog may never be seen. Work that depends on the answer waits for it, or
  builds the recommended option only where that is cheap to change, and the question says so. The
  answer is then a line under Decisions made, as the reader's choice.
- **A 🔴 line is only what a dialog cannot carry**, its kind and size in its brackets:
  `(a step: sign in)` that only the reader can take; `(asked, no answer)` where a dialog was
  shown, or none can be. It is numbered and ends with the reply that reports it, so several are
  answered in one line: `1 done, 2 b`. The Stop hook sends any other 🔴 line back, and a line
  about a commit, merge, push or release with it.
- **Seven marks, used nowhere else**: the six statuses, and ✅ for nothing open. Each is followed
  by its fixed words, so it reads without its color, and none is reworded ("In progress",
  "Pending") or added to. No other emoji (the track's dots and the bars are text), and bold only
  on the lead words shown above: a mark draws the eye only while it is rare.

## Around the report

- **Before it.** Every message written during the turn stays on screen above the report, so they
  are few and one line each: a finding that changes the plan, a question.
- **The check comes first.** The report is the turn's last message, so the change is checked
  before it is written: after the last change, read the diff for bugs and run
  `python m3trik/scripts/affected_gates.py <files> --run` and
  `python m3trik/scripts/affected_tests.py <files> --run` on the changed files. The gates' run
  names the docs that describe what a code change touched: read each against the change, and
  correct what it made untrue. A fix the check makes is checked again. The Stop hook sees those
  runs and asks for no second pass.
- **After a check.** A turn that skipped that, or changed a file after it, gets the Stop hook's
  check after its report, and the message that ends it is a second one on screen. The report stands
  and the check ends on one line: what it found or changed. The `Still open` block is given again
  only where the check changed it, whole and updated. A block that did not change is never
  repeated: the first is still on screen, right above.
- **Beyond the turn.** A line that outlives the turn has a home besides the reply: the prompt ledger
  (`/m3trik:prompts`) for an ask or a question, the backlog for a code finding. The report shows
  it; the ledger keeps it.

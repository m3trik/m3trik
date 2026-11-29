---
name: prompts
description: Keep every ask, plan and open question from the user's prompts in `.claude/PROMPTS.md` until it is answered or built and verified, follow each one up until it is, and write replies that give the big picture, explain each decision (a diagram where structure matters) and list what is still open. Use at the start of a turn whose prompt asks several things, approves or proposes a plan, or leaves a question open; before ending any turn that leaves something open; when the session-start hook reports open prompt items; and for `/m3trik:prompts` (review the ledger) or `/m3trik:prompts audit` (check the design files' plans against the code).
---

# Prompt handling

A plan agreed in a prompt can be half built, then assumed finished because everything still
passes. A question put to the user can stand unanswered while the work it gates waits behind it.
Both happened with the sequence doc's behavior layer. Its design was approved, and its sheet half
was built. Its builders' half sat behind one naming question that was never asked again. A
translation layer kept every suite green, so nothing failed.

This skill keeps each ask alive until it has a definitive answer or is built and verified, and keeps
the user able to see what is being built.

## The ledger: `.claude/PROMPTS.md`

One entry per ask, plan or question that outlives the turn it came in:

```
## 2026-11-27 | answer | Behaviors, revision 4: four decisions
- Asked: "lets get our behaviors organized properly once and for all" (the user's words, quoted)
- Plan: .claude/sequence_doc_design.md, "Revision 4, proposed"; BACKLOG 2026-11-24 "Sequence doc format"
- [ ] 1. The four groups and their names
- [x] 2. arrow and picture (answered 2026-11-28: "yes"; recorded in the design file)
- Next: the user's answers to 1, 3 and 4; then phase 1 (build entry "Behavior layer")
- Followed up: 2026-11-27
```

- **States.**
  - `answer`: waits on the user's definitive answer.
  - `build`: agreed, and not built or built in part.
  - `check`: built, but not yet seen working where it matters (a GUI never looked at, a live pass, a
    step only the user can take).
- **One home per fact.** A plan's content stays in its design file or artifact, and a code finding
  stays in `.claude/BACKLOG.md`. The entry holds the commitment, its items' states and the open
  questions, and points to those homes, never restating them.
- **An item closes only with its evidence.** Name the test run, the measurement or the user's
  words, and the date. "Built in an earlier session" is a lead, not evidence: re-check it.
- **An entry goes only when one of these is true:**
  - its questions are answered and each answer is recorded where it belongs;
  - every item is closed with evidence;
  - the user drops it in words.
  The ledger folder's git history keeps the deleted entry.

## Intake, each prompt

1. Split the prompt into its asks, a line each, asides and questions included. None is dropped
   silently. A rejected one gets an answer saying so.
2. Before the turn's first change, give each ask this turn will not finish, or that needs the user's
   answer, an entry or an item in an existing entry.
3. A plan or design the user approves ("go ahead", "as recommended", "lets do it") becomes a `build`
   entry at once, with one item per phase or part. The list is written when the plan is approved,
   not when the work begins.
4. A topic with a design of record (`.claude/*_design.md`, a published artifact, a backlog
   `decision` entry) is read first. Its plan's items are checked against the code before anything is
   proposed, or called done.

## Done means verified

- Completion is never inferred from these:
  - a summary or a plan;
  - a suite that never exercised the item;
  - a translation or compatibility layer that lets the old path pass.
- Evidence is one of these:
  - a test that exercises the item;
  - a measured run;
  - the user's confirmation.
- Code that compiles but was never seen working in its window is `check`, never done, and the reply
  says so.

## Follow up until answered

- A reply that leaves anything open ends with a short **Still open** section: one line per open entry
  this turn touched or that waits on the user, each with its next step and whose it is.
- A question is put again until it is answered. Ask it briefly in the next reply. When work is
  blocked on it, ask it in an option dialog with the recommended option first. Record each re-ask
  under `Followed up:`.
- A question never gates unbuilt work without saying so: "phase 1 waits on decision 2" is written in
  the reply and in the entry.
- An answer is recorded where it belongs (the design file, the backlog entry), and its entry moves on
  in the same turn.

## Replies the user can follow

- **The big picture first.** In two to four lines: what is being built and why, where it sits in the
  pipeline, and what this turn changed in it.
- **A decision gets its own section.**
  - the problem;
  - the options, in a table;
  - the recommendation and why;
  - what it costs;
  - a diagram where structure matters: data flow, layers, before and after, or which tool owns what.

  In a reply the diagram is plain text in a code block, so it reads in any terminal:

  ```
  sheet (CSV) ─► Shot Manifest (Maya, Blender) ─► FBX ─► Unity Manifest ─► the played task
                 keys each look into its take             builds the triggers and effects
  ```

  A design too large for a reply goes in an artifact page, with its diagrams. The reply gives the
  link and the decisions.
- **Status in one place.**
  - done, each item with its evidence;
  - open, each with its next step and whose it is;
  - decisions owed, numbered, each answerable in a word or two.
- **Name the context.** Point to the design file and section, the backlog entry, the files touched.
- Write in plain words, and spell out any shorthand the user has not seen.

## `/m3trik:prompts`

- *(no argument)*: list the open entries by state, oldest first.
  - `answer`: offer the questions in option dialogs, three or four at a time, recommended option first.
  - `build`: the next item.
  - `check`: what to look at, and where.
- `audit`: for each design file in `.claude/` and each published design artifact, read its plan.
  Measure each item against the code. Every item not built, or not verified, becomes an item in a
  `build` or `check` entry, with what was measured.

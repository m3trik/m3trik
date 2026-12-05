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
<The ask, in the reader's words>: <built and seen working | built, not yet seen working | partly
built | not built>. <What exists now, in a sentence.> <Two things need you, below.>

## How it works          only when the turn built or reshaped something
<a small diagram, or three to five lines, that places it on the map the reader already has>

## Decisions             only those the reader would veto, or needs in order to use the thing
- **<What was chosen>** over <the alternative>: <why>. Cost: <what it gives up>.

## Still open            always, and always last
🔴 **Needs you:** <what it is>: <one step, small enough to take now>
🟡 **Not finished:** <what it is>: <the next step and whose it is> (<where it is logged>)
```

With nothing open, the block is the one line `✅ **Nothing open.**` and its evidence in a clause.

## The rules

- **One screen.** About 25 lines. What does not fit stays where it already lives (the design file,
  the ledger, the changelog, the diff) and is linked. A design or a review too large for that goes
  on an artifact page; the report gives the link and the decisions. A chat pane folds nothing (it
  drops HTML), so detail is linked or left out, never tucked below.
- **A fixed order.** The outcome is the first line and `Still open` the last block, every time: the
  reader learns two places to look. A section with nothing to say is left out, never moved.
- **The first line** names the ask it answers (the reader may have several sessions open), says how
  far it got in one of the four states above, and counts what needs them.
- **A line earns its place** when the reader would do, decide or understand something differently
  for it.
  - Kept: what they will notice or trip on. A changed default, a moved or renamed public name, a new
    command, a file they now edit differently.
  - Left out: the steps taken, the files read, a file-by-file list, commit hashes, test counts,
    whatever the diff or the changelog already says.
  - Checks are reported by exception: one clause ("the affected tests pass") unless one failed, was
    skipped or surprised.
  - A table only for three or more things compared on the same attributes.
- **How it works** ties the new thing to what the reader already knows: where it sits in the chain,
  what calls it, what it replaces. A diagram is plain text in a code block, seven boxes at most. A
  reshape is drawn before and after.
- **A decision is a contrast**: what was chosen, over what, why, and what it costs. Three at most;
  the rest are in the design file.
- **A decision that is the reader's** is not in that section. It is a 🔴 line, and it is put to them
  in an option dialog: one question at a time, the recommended option first, each question able to
  stand alone. Where it needs explaining first: the problem in a sentence, the options in a table,
  the recommendation and what it costs.
- **Still open** holds everything the turn leaves that is not both done and seen working:
  - a question or decision that is the reader's, or a step only they can take;
  - work deferred, or logged to the backlog;
  - a check skipped, a result not verified where it matters, a test still failing;
  - an assumption made in the reader's place.

  Each line stands alone (no "see above"), starts with what it is and ends with one next step. 🔴
  lines come first, the most urgent on top. Five lines at most: the rest are counted and linked
  ("and four older: PROMPTS.md"). The block is never left out to say nothing is open: the ✅ line
  says it.
- **Three marks, used nowhere else.** 🔴 the reader's move. 🟡 not finished, someone else's move.
  ✅ nothing open. No other emoji, and bold only on the lead words shown above: a mark draws the eye
  only while it is rare.
- **The reader's words.** Never a label coined during the work, or an identifier without what it
  is. A line's first words say what it is about. No preamble, no closing offer.
- **Before the report.** Every message written during the turn stays on screen above it, so they are
  few and one line each: a finding that changes the plan, a question.
- **After a check.** When the Stop hook asks for a critique after the report, the note that ends the
  check is the last thing on screen. It is one line for what the check found or changed, then the
  `Still open` block again, updated.

A line that outlives the turn has a home besides the reply: the prompt ledger (`/m3trik:prompts`) for
an ask or a question, the backlog for a code finding. The report shows it; the ledger keeps it.

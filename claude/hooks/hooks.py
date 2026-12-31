#!/usr/bin/env python3
"""The workspace plugin's hooks: one stdlib script for every event it answers.

    hooks.py session-start   SessionStart: the backlog, graded in one line of context, the prompt
                             ledger's open items and the rule for a turn's report (and the
                             ledgers' own history, one local commit)
    hooks.py guard           PreToolUse: a command that would end or attach to an application a
                             person may have open is refused, with the safe way named; one that
                             would type or click over it is put to that person
    hooks.py prompted        PermissionRequest (async): note what is being put to the person, so a
                             prompt that comes often is found and ended where it starts
    hooks.py edit            PostToolUse (async): note a file the turn changed, and a check
                             it ran and saw pass
    hooks.py stop            Stop: after a turn that changed repo files, the gates a machine
                             can run (lint, the static gates, the affected tests), then one
                             critique pass for what is left, unless the turn checked itself
                             after its last change; after a turn that changed only
                             docs, their static gates alone, and a word only when one fails;
                             a turn whose last message does not close as a report (the
                             ``report`` skill) is asked for one

Stop decides in steps, cheapest first. It lints the changed Python files for what is
broken at any age, runs the static gates the change reaches (``affected_gates.py``: the
layer order, saved names, links, the instruction tree, generated copies) and the affected
tests itself, inside ``--budget`` seconds, so a passing run costs the model nothing and a
failing one arrives with its output, in the turn that caused it. Only then does it ask
for the critique, saying what the gates already settled. A turn that checked itself
before its report asks for none: the edit hook notes each run of the affected tests and
gates the turn saw pass (``CHECKED``), and when one reached every changed code file after
its last change, and no file git calls dirty changed after it, the turn gets its lint
and gates, and a word only when one fails (the pass, and the message that ends it,
came after the report, and the user read them as repeats). A turn that changed only
documents gets their gates and no critique, and a word only when one fails or could
not run. A turn that wrote only through the shell is judged by what git says it changed
(:func:`_shell_changed`): no file of a repo here, and it is a turn that ran, asked
nothing (four in five passes after such a turn changed nothing); documents alone, and
it is pointed at their gates unless its own run reached them; a code file, or git unable
to say, and it gets the pass.
A turn that changed any file but a memory note is also held to its report: the
last message closes with what is still open, or says nothing is (``REPORT_CLOSE``), and
one that does not is asked for it once; after a critique the report stands, the check
ends on one line, and the closing block is given again only where the check changed it
(repeated unchanged, it sat on screen twice). A report may put to the user only a step
only they can take, or what a dialog asked and got no answer to (``NEEDS_KIND``): any
other ``Needs you`` line is a question parked or a test handed to them, and the turn is
asked to put the one in a dialog and to do the other itself. Nor is a hold open work: a
line of the block, under any status (``STATUS``), that says work is not committed,
merged, pushed or released, or waits on the user's word (``HOLD``), is sent back unless
the user asked for that step. How a turn closed, in how many lines, with how many lines
under each status (``statuses``), how many of either kind were sent back (``parked``,
``held``), and whether a critique was asked, is logged with each stop. Prior art weighed
for the report: a Claude Code output style is always loaded, but it shapes every reply
(a direct answer too) and nothing checks it; a skill holds the shape, and this hook is
its check.

Gates and tests judge the files the hook can name: beside a write made through
the shell, a pass is partial, and the ask says so. A stop with background work in flight
waits, so the turn that finishes the work gets the check; each task buys one wait,
so one that lasts the session (a watch, a server) cannot silence the check.

The guard holds the session-safety rule where a rule alone cannot: it reads a shell
command (or code handed to an exec tool) for a process ended by name or by an id that
names an application, an attach to a running Maya, and real mouse or keyboard input (or
a window brought to the front) while an application is open. A call is read whole: a
kill that takes its target from a lookup or from a name held in a variable (a
pipeline's input, a method on what was found) asks when the call names an application
anywhere. It refuses the call and tells the agent the way that needs nobody
(``stop_runs.py``, which ends only what has no window; the API that launched the
instance). It used to ask the person, since no record says which instances the tooling
launched: 97 asks in three weeks, 90 about a leftover process, were approved unread, so
the prompt guarded nothing (the owner, 2026-12-23: prompts for the most important
privileges only). Real input is still put to them (``ask``): it takes their mouse and
keys. A run nobody can answer (``claude -p``, the SDK) denies an ask by itself; where
prompts are switched off (bypass mode) the guard refuses instead. It reads the call's
text only: a script run by name is not opened, and text that holds such a command as
data is refused too.

Every decision is one line in ``log.jsonl`` beside the markers (files, lines, verdict,
seconds, a check put off and for which kinds of task, and whether the critique that
followed changed anything): the record the
thresholds of a proportional review are to be set from. A hook that outlasts its
entry's timeout has its output discarded, so the budget ends first; an entry loaded
before ``--budget`` existed gets ``BUDGET``, which fits its old 15 seconds.

``hooks.json`` runs it with no shell (``uv run --no-project python -I hooks.py
<event>``), so one entry works on Windows, macOS and Linux; Claude Code hands
each event's input as JSON on stdin. It imports nothing outside the standard
library, so it runs before, and without, any package of the workspace.

Why a marker at all: no field of the Stop input names the files a turn changed,
and the transcript's format is undocumented (and may lag), so the edit event
notes each change as it happens. It runs ``async``: no tool call waits on it, and
the model's closing message gives it seconds to land before Stop reads it.

The scripts' paths come from ``CLAUDE_PROJECT_DIR`` (the project), never from
this file's location (a plugin lives outside the project), and the marker lives
in ``CLAUDE_PLUGIN_DATA``, the plugin's own data folder (a temp folder without it).
"""

import datetime
import fnmatch
import functools
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

#: A backlog entry's heading: ``## 2026-01-15 | mayatk | S2 | ready | title``.
HEADING = re.compile(r"^## (\d{4}-\d{2}-\d{2}) \|")
#: ``- Verified: 2026-01-20 | reproduces ...``: a measurement stamp.
VERIFIED = re.compile(r"^- Verified: (\d{4}-\d{2}-\d{2}) \| ([a-z]+)")
BLOCKERS = ("ready", "decision", "scope", "blocked")
#: The verdicts that MEASURE an entry; a "by reading" stamp keeps nothing alive.
MEASURED = ("reproduces", "partial", "stale", "refuted")
#: An entry older than this since its last measurement is expired.
TTL_DAYS = 14
#: A shell command that writes files: POSIX and PowerShell writing verbs, stdout
#: redirected to a real path (not 2>, >&, >=, -> or /dev/null), stdin-fed
#: interpreters, in-script writes. It errs toward marking: a false positive
#: costs one "nothing to change" line, a false negative silences the review.
SHELL_WRITE = re.compile(
    r"\bsed\s+(-[a-z]*i|--in-place)|\bperl\s+-[a-z]*i|\btee\b|"
    r"\b(cp|mv|rm|mkdir|touch|patch|truncate|install)\b|"
    r"\bgit\s+(apply|checkout|reset|stash|mv|rm|restore|clean|commit)\b|"
    r"(^|[^2&<>=-])>{1,2}(?![=&>])\s*(?!/dev/null\b|NUL\b)\S|"
    r"\bpython[0-9.]*\s+-\s|write_text\(|write_bytes\(|\.write\(|open\([^)]*[\"'][wax]|"
    r"\b(Set-Content|Add-Content|Clear-Content|Out-File|New-Item|Copy-Item|Move-Item|"
    r"Remove-Item|Rename-Item)\b|\[(System\.)?IO\.File\]::Write",
    re.IGNORECASE | re.DOTALL,
)
#: What a marker line holds for a write made through the shell (its paths are unknown).
SHELL = "(shell)"
#: How the ask opens for a turn whose file tools wrote nothing the gates can check.
OUTSIDE = "This turn changed a ledger or files outside the project. "
#: What a marker line starts with for a check the turn ran itself and saw pass, tab-separated:
#: the tag, ``tests`` or ``gates``, when it ended (``CHECK_MARGIN`` early) and the files it named.
CHECKED = "(checked)"
#: A run of the affected tests or gates in a shell command: which, and its words up to the
#: end of that command (a pipe, a redirect, ``&&``, ``;``).
CHECK_RUN = re.compile(r"affected_(tests|gates)\.py[\"']?((?:[^\S\n]+[^\s|;&<>]+)*)")
#: A selector's verdict, a line of its own: the last of a kind is that run's answer, so a
#: failed run whose traceback or captured output quotes a pass line is still a failure.
CHECK_VERDICT = re.compile(r"^=== affected (tests|gates): (.*) ===[^\S\n]*$", re.M)
#: How the gates' run opens the line naming the docs that describe a change (``affected_docs.line``).
DOCS_LEAD = "docs that describe what changed"
#: The tests selector's whole answer when no test reaches the change: it prints no verdict.
CHECK_NONE_REACH = re.compile(r"^No test module reaches these changes", re.M)
#: Seconds a foreground shell command may last (the tool's own limit): how long before the
#: turn's first write through the shell a file it wrote may say it changed.
SHELL_SPAN = 600
#: Seconds a check's time is set back: the edit hook runs after the tool, and may start late.
CHECK_MARGIN = 2
#: Seconds asking each repo which files are dirty may take; past it, nothing is proven.
DIRTY_WAIT = 10
#: The most files the critique names; the rest are counted.
SHOWN = 15
#: Files a model has no bugs to look for in: the docs check is their gate.
DOCS = (".md", ".rst", ".txt")
#: What the lint gate looks for: a file that no longer parses, a comparison or statement
#: that cannot mean what it says, a name nothing defines. Broken whatever the file's age,
#: so a legacy file's style findings never reach the ask.
LINT_RULES = "E9,F63,F7,F82"
#: The most lint findings the ask carries.
LINT_SHOWN = 10
#: The last lines of a failing test run the ask carries.
TAIL = 30
#: Seconds the gates may take when the entry names no ``--budget``.
BUDGET = 8
#: The runners whose tests are plain Python: the only ones the hook starts. Any
#: other selected runner (a headless Maya, Blender, Unity, dotnet, one nobody listed
#: here) is handed back: the hook never starts an application.
PLAIN_RUNNERS = ("m3trik", "pythontk", "uitk", "extapps", "tentacle")
#: The most tests the hook runs itself: a larger selection is handed back, never
#: started and then stopped at the budget.
TEST_CAP = 300
#: A row of the selector's plan: ``<runner>: N module(s), ~M test(s)`` (M kept), or
#: ``<runner>: <label>, run whole`` (no count: a whole suite, never plain).
PLAN_ROW = re.compile(r"^([A-Za-z0-9_.\-]+): (?:\d+ module\(s\), ~(\d+) test\(s\)|.*\brun whole\b)", re.MULTILINE)
#: Seconds the plan may take, the tree kill may take, and naming the changes may take.
PLAN_WAIT = 20
#: Seconds a run started by the hook may take: what is slower is stopped and handed
#: back, so a turn never waits the whole budget on tests the model then runs anyway.
RUN_WAIT = 20
KILL_WAIT = 5
LABEL_WAIT = 4
#: Seconds the static gates may take together: they run side by side, each a few seconds.
GATE_WAIT = 30
#: The last lines of a failing gate run the ask carries.
GATE_TAIL = 45
#: Days a marker may sit unread before a session start removes it: its session ended mid-turn.
MARKER_DAYS = 30
#: What may stand before a line's words: its marks (``#``, ``*``, ``_``, an emoji) and a
#: number. Never a newline: a search that ran on through the lines after it took seconds
#: on a long ruled block. Nor a ``|``: a table's row is no line of the block (a report that
#: lists the statuses in a table put nothing to the user).
_LEAD = r"^(?:[^\w\n|]|_)*(?:\d+(?:[^\w\n|]|_)+)?"
#: How a report closes (the ``report`` skill): a line that starts with its ``Still open``
#: heading, or with ``Nothing open``, and goes on with nothing but punctuation. The words
#: inside a sentence close nothing, nor does one that begins with them ("Still open source").
REPORT_CLOSE = re.compile(
    _LEAD + r"(?:still open|nothing open)(?=[^\S\n]*(?:[^\w\s-]|_|$)|[^\S\n]+-(?:[^\S\n]|$))",
    re.IGNORECASE | re.MULTILINE,
)
#: How many of the last message's lines its close may sit in: the block is the report's last
#: part, so one above the report, or with a section after it, closes nothing.
CLOSE_LINES = 40
#: A section heading of a report, which no close is followed by.
SECTION = re.compile(r"^#{1,6}[^\S\n]", re.MULTILINE)
#: A fenced block, whose lines are a command's or a file's, never the report's.
FENCE = re.compile(r"^[^\S\n]*(`{3,}|~{3,}).*?^[^\S\n]*\1", re.MULTILINE | re.DOTALL)
#: The kinds a ``Needs you`` line may be: a step only the user can take, or what an option
#: dialog asked and got no answer to. Never a look or a test: the turn does the testing its
#: change needs, and the user tests unasked (listed each time, the line was noise).
NEEDS_KIND = r"(?:a step|asked)\b"
#: A line of the report that puts something to the user: ``Needs you`` after its mark and
#: number, and (group ``kind``) the brackets that follow the words, where they name a kind.
NEEDS = re.compile(
    _LEAD + r"needs you\b(?P<kind>(?:[^\w\n]|_)*(?:\d+(?:[^\w\n]|_)*)?\(" + NEEDS_KIND + r")?",
    re.IGNORECASE | re.MULTILINE,
)
#: The statuses a line of the ``Still open`` block carries besides ``Needs you`` (the
#: ``report`` skill's table): each says what happens next, and who moves.
#: The word alone is no status ("Running the suite took a minute" is a sentence): its
#: marks close, and a colon or a dash follows.
STATUS = r"(?:running|not finished|not started|blocked|not verified)(?=[*_`]*[^\S\n]*[:–—-])"
#: A line of the block, by its status: what the log counts (``statuses``).
OPEN_LINE = re.compile(_LEAD + r"(needs you\b|" + STATUS + r")", re.IGNORECASE | re.MULTILINE)
#: A line of the block that reports a hold: work nobody asked to have committed, merged,
#: pushed or released, said by its state ("not pushed", "nothing is committed") or by the
#: word it waits on ("your word"). A step nobody asked for is not open work. Only these
#: words: any mention of a commit or a release took 19 more lines of 290 past reports, one
#: of them a hold.
HOLD = re.compile(
    _LEAD + STATUS + r"[^\n]*?\b(?:"
    r"un(?:committed|merged|pushed|released)|"
    r"not (?:yet )?(?:been )?(?:committed|merged|pushed|released)|"
    r"nothing\b[^\n.;:]{0,80}?\b(?:is|are|was|were|been) (?:committed|merged|pushed|released)|"
    r"your (?:word|go-ahead|ok(?:ay)?|say-so)"
    r")\b[^\n]*",
    re.IGNORECASE | re.MULTILINE,
)
#: A line about another session's work states that session's tree, never a hold of this turn
#: (both lines the first reader took wrongly were of this kind).
ELSEWHERE = re.compile(r"\b(?:an)?other session\b", re.IGNORECASE)
#: A letter or digit: a line without one says nothing a report's patterns read.
WORD = re.compile(r"[^\W_]")
#: The agent's own memory notes: a turn that saved only these answered, it did no work.
MEMORY = re.compile(r"[\\/]\.claude[\\/]projects[\\/][^\\/]+[\\/]memory[\\/]", re.IGNORECASE)
#: What a turn that changed files is asked when its last message does not close as one. It
#: names the kinds too: the pass it starts is the turn's last, and nothing checks it.
REPORT_ASK = (
    "The turn's last message does not close as a report. Load the m3trik:report skill if this session has not, "
    "and end the turn with its report, scaled to the turn: the outcome first, and last a `Still open` block or the "
    "one line `✅ **Nothing open.**` with its evidence. In the block: a question the user can answer is asked in an "
    "option dialog first, never written as a line; the user is never asked to test or look at the work (the turn "
    "does the testing its change needs, and they test unasked); 🔴 numbered `Needs you` lines only for the kinds "
    "`(a step: ...)` only the user can take and `(asked, no answer)`; then every other line under the status that "
    "is true of it: 🔵 `Running` (going by itself now), 🟡 `Not finished` (begun, part left), ⚪ `Not started`, "
    "🟠 `Blocked` (waits on something that is not the user), 🟣 `Not verified` (built, not proven). No line, under "
    "any status, for a commit, merge, push or release the user did not ask for; each line ends with what happens "
    "next."
)
#: What every session is told at its start: the rule by its trigger, so a turn closes
#: right the first time and the ask below costs it no extra reply.
REPORT_NOTE = (
    "Every turn that changes a file ends with a `Still open` block or the line `✅ **Nothing open.**` (the "
    "m3trik:report skill: load it before closing a turn of real work): the Stop hook asks for a close that is "
    "missing, which costs the turn one more reply. A question for the user goes in an option dialog during the "
    "turn, never in the report. The report never asks the user to test (do the testing the change needs, in a run "
    "or an instance of your own) and lists no commit, merge, push or release they did not ask for. Check the change "
    "before the report: after the last change, run `python m3trik/scripts/affected_gates.py <files> --run` and "
    "`python m3trik/scripts/affected_tests.py <files> --run`, read the diff for bugs, and read the docs the gates' "
    "run names against the change; the Stop hook then asks for no second pass, and the report is the last message."
)
#: What a turn is asked when a ``Needs you`` line of its report is none it may hold: a
#: question parked, or a test handed to the user. ``{count}``, ``{s}``, ``{z}``.
NEEDS_ASK = (
    "{count} `Needs you` line{s} in the last message name{z} no kind such a line may be. A question the user can "
    "answer is never a line of the report: ask it now in an option dialog (AskUserQuestion: the recommended option "
    "first, what it shows in its own preview) and apply the answer. A request that the user test or check the work "
    "is no line either: do that testing now, in a run or an instance of your own; the user tests unasked, and what "
    "this session cannot reach is one 🟣 `Not verified` line that says why. Then give the `Still open` block again, "
    "such lines gone from it. A 🔴 line stays only as `(a step: ...)` that only the user can take, or "
    "`(asked, no answer)` where a dialog was shown or none can be."
)
#: What a turn is asked when its report lists a hold as open work. ``{count}``, ``{s}``, ``{z}``.
#: The words are read, not the meaning, so a line about something else is let stay.
HOLD_ASK = (
    "{count} line{s} of the `Still open` block read{z} as work that waits to be committed, merged, pushed or "
    "released, or on the user's word. A step nobody asked for is not open work: drop such a line unless the "
    "user's prompt asked for that step. If a line went, give the `Still open` block again without it (the one line "
    "`✅ **Nothing open.**` where nothing else is open); a line that is about something else stays, and one line "
    "says so."
)
#: What a second pass's ask adds: how a turn is spared it. The pass and the message that
#: ends it come after the report (the user read them as repeats): of 24 passes after a
#: report with every check green, 16 changed nothing.
CHECK_FIRST = (
    "To be spared this pass next turn, check before the report: after the last change, run the changed files' "
    "affected gates and tests with `--run` and read the diff for bugs."
)
#: What a check adds for a turn that reported: its block is on screen once (a check that
#: changed nothing gave the same block again, right under the first). It states the hold
#: rule too: a session can judge a line whose words ``HOLD`` does not know, as one written
#: two days after the rule showed ("nothing of this round is committed or released").
REPORT_ONCE = (
    "The turn's report stands above this check: end the check with one line for what it found or changed. Give the "
    "`Still open` block again only if the check changed it (a line added, closed or reworded), whole and updated; "
    "never repeat a block that did not change. A line that says work is not committed, merged, pushed or released, "
    "or waits on the user's word, is no line unless their prompt asked for that step: a block that holds one is "
    "changed by dropping it."
)


def _input() -> dict:
    """The event's JSON input, or ``{}`` when it is not JSON."""
    try:
        return json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    except ValueError:
        return {}


def _emit(event: str, context: str) -> None:
    """Hand *context* to the model as this event's additional context."""
    out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}
    sys.stdout.write(json.dumps(out))


def _project() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()


def _data() -> Path:
    """The folder the markers and the decision log live in."""
    folder = Path(os.environ.get("CLAUDE_PLUGIN_DATA") or tempfile.gettempdir()) / "critique"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _marker(session_id: str) -> Path:
    """The file that lists one session's changes until its Stop reads them."""
    session = re.sub(r"[^a-zA-Z0-9_-]", "", session_id or "") or "nosession"
    return _data() / f"{session}.txt"


def _log(entry: dict) -> None:
    """One line per decision: what a later, proportional review sets its thresholds from."""
    entry = dict(entry, at=datetime.datetime.now().isoformat(timespec="seconds"))
    try:
        with open(_data() / "log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


# -- SessionStart ---------------------------------------------------------------
def _date(text: str):
    try:
        return datetime.datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _checkpoint(folder: Path) -> None:
    """Commit what changed in *folder* since the last session, when it is a git
    repository of its own (``git init`` inside ``.claude/``, a person's choice).
    The ledgers sit in no package's repo, so this is their history: an entry a
    session deleted is found again with ``git log -S``. Local only: nothing is
    pushed, what the folder's ``.gitignore`` names stays out, and a commit that
    cannot be made (another session holds the lock, no git, no git identity)
    is skipped."""
    if not (folder / ".git").exists():
        return
    git = ["git", "-C", str(folder)]
    try:  # three calls, together inside the hook's 15 seconds
        dirty = subprocess.run(git + ["status", "--porcelain"], capture_output=True, text=True, timeout=4)
        if dirty.returncode or not dirty.stdout.strip():
            return
        subprocess.run(git + ["add", "-A"], capture_output=True, timeout=4)
        subprocess.run(git + ["commit", "-q", "-m", "Checkpoint"], capture_output=True, timeout=4)
    except (OSError, subprocess.SubprocessError):
        pass


def session_start(data: dict, today: datetime.date = None) -> None:
    """The backlog's line (:func:`_grade`), the prompt ledger's
    (:func:`_prompts`) and the report's rule (``REPORT_NOTE``, said in every
    project: a turn is held to it whether or not a ledger exists) as one
    context, then the ledgers' history where the folder keeps one
    (:func:`_checkpoint`): the line is written out before git is asked
    anything, so a slow or stuck commit never costs the session it."""
    try:
        notes = _grade(today or datetime.date.today()) + _prompts() + [REPORT_NOTE]
        _emit("SessionStart", " ".join(notes))
    finally:
        sys.stdout.flush()
        _sweep()
        _checkpoint(_project() / ".claude")


def _sweep(now: float = None) -> None:
    """Remove the markers (and the waits kept beside them) no Stop will read: a
    session that ended mid-turn leaves its own, and nothing else ever looks at it."""
    limit = (time.time() if now is None else now) - MARKER_DAYS * 86400
    for path in _data().iterdir():
        try:
            if path.suffix in (".txt", ".waited") and path.stat().st_mtime < limit:
                path.unlink()
        except OSError:
            pass


def _grade(today: datetime.date) -> list:
    """The notes on ``.claude/BACKLOG.md``: how many entries are open, how many are
    S1 and actionable, wait on a decision, have expired (no measurement in
    ``TTL_DAYS``) or carry a malformed heading; none when it has none."""
    backlog = _project() / ".claude" / "BACKLOG.md"
    try:
        lines = backlog.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []
    entries = [(n, line) for n, line in enumerate(lines, 1) if HEADING.match(line)]
    if not entries:
        return []
    s1 = s1_ready = decisions = 0
    malformed = []
    for number, line in entries:
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 5 or not re.fullmatch(r"S[123]", parts[2]) or parts[3] not in BLOCKERS:
            malformed.append(number)
            continue
        if parts[2] == "S1":
            s1 += 1
            s1_ready += parts[3] == "ready"
        decisions += parts[3] == "decision"

    # One body pass: verification coverage (an entry is a lead, not a spec) and
    # the TTL (a measured stamp's date resets the clock; a dated note does not).
    verified = total = expired = 0
    entry = None  # [severity, measured, latest measurement]

    def close(item) -> None:
        nonlocal verified, expired
        if item is None:
            return
        if item[1] and item[0] in ("S1", "S2"):
            verified += 1
        if item[2] is not None and (today - item[2]).days > TTL_DAYS:
            expired += 1

    for line in lines:
        head = HEADING.match(line)
        if head:
            close(entry)
            parts = line.split("|")
            severity = parts[2].strip() if len(parts) >= 3 else ""
            total += severity in ("S1", "S2")
            entry = [severity, False, _date(head.group(1))]
        elif entry is not None:
            stamp = VERIFIED.match(line)
            if stamp and stamp.group(2) in MEASURED:
                entry[1] = True
                when = _date(stamp.group(1))
                if when and (entry[2] is None or when > entry[2]):
                    entry[2] = when
    close(entry)

    notes = [f"{len(entries)} deferred issue(s) are open in .claude/BACKLOG.md."]
    if s1:
        notes.append(f"{s1} {'is' if s1 == 1 else 'are'} S1, {s1_ready} of those actionable now (blocker=ready).")
    if decisions:
        notes.append(f"{decisions} wait on a maintainer decision - /m3trik:backlog decide batches them to the user.")
    if expired:
        notes.append(
            f"{expired} entr{'y is' if expired == 1 else 'ies are'} past the {TTL_DAYS}-day TTL "
            "(no measurement in 14 days; notes do not count) - /m3trik:backlog archives them at SELECT."
        )
    notes.append(
        "Slice it with: grep '^## 20' .claude/BACKLOG.md | grep '| S1 |'. "
        "FIX-NOW BAR: mechanical/S3 findings get fixed in the turn that finds them, never logged. "
        "If this session touches an affected package, re-measure a relevant entry before acting on it "
        "(entries are leads, not specs) and delete any entry your work resolves. Reviewed-but-not-committed "
        "items live in .claude/FUTURE.md; purged/expired history in .claude/BACKLOG.archive.md (grep it, "
        "never load it). Work it with the /m3trik:backlog skill."
    )
    if total and verified < total:
        notes.append(
            f"{verified}/{total} S1+S2 entries carry a measured Verified stamp - the rest are unmeasured "
            "leads; /m3trik:backlog verify batch-stamps the top of the queue."
        )
    if malformed:
        notes.append(
            f"WARNING {len(malformed)} heading(s) have a missing or unknown severity/blocker field "
            f"(line(s) {', '.join(map(str, malformed))}) - re-stamp them per the file header "
            "(blockers: ready|decision|scope|blocked)."
        )
    return notes


#: A prompt ledger entry's heading: ``## <date> | <state> | <title>``.
PROMPT_HEADING = re.compile(r"^## (\d{4}-\d{2}-\d{2}) \| (\w+) \| ")
#: A prompt item's states: waits on the user's answer, agreed and not built, built and not seen working.
PROMPT_STATES = ("answer", "build", "check")


def _prompts() -> list:
    """The note on ``.claude/PROMPTS.md`` (the ``/m3trik:prompts`` ledger): how many
    asks, plans and questions are open, by state, so a session follows them up
    until each is answered or built and verified; none when it has none."""
    ledger = _project() / ".claude" / "PROMPTS.md"
    try:
        lines = ledger.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []
    counts = dict.fromkeys(PROMPT_STATES, 0)
    malformed = []
    for number, line in enumerate(lines, 1):
        if not line.startswith("## 20"):
            continue
        head = PROMPT_HEADING.match(line)
        if head and head.group(2) in counts:
            counts[head.group(2)] += 1
        else:
            malformed.append(number)
    total = sum(counts.values())
    notes = []
    if total:
        notes.append(
            f"{total} prompt item(s) are open in .claude/PROMPTS.md: {counts['answer']} wait on the user's answer, "
            f"{counts['build']} to build, {counts['check']} to check. Follow them up per the /m3trik:prompts skill: "
            "an item closes only with its evidence, and a question is asked again until it is answered."
        )
    if malformed:
        notes.append(
            f"WARNING {len(malformed)} PROMPTS.md heading(s) carry no state (line(s) "
            f"{', '.join(map(str, malformed))}) - one of {'|'.join(PROMPT_STATES)}."
        )
    return notes


# -- PostToolUse ----------------------------------------------------------------
def edit(data: dict) -> None:
    """Note what this tool call changed: a file tool's path, or ``(shell)`` for a
    shell command that looks like a write (auto mode edits through the shell); and
    each check it ran and saw pass (:func:`_checks`), which can spare the turn the
    Stop hook's second pass."""
    tool_input = data.get("tool_input") or {}
    if data.get("tool_name") in ("Bash", "PowerShell"):
        command = str(tool_input.get("command") or "")
        wrote = [f"{SHELL}\t{time.time():.1f}"] if SHELL_WRITE.search(command) else []
        entries = wrote + _checks(command, data.get("tool_response"))
    else:
        entries = [str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")]
    entries = [entry for entry in entries if entry]
    if not entries:
        return
    with open(_marker(str(data.get("session_id") or "")), "a", encoding="utf-8") as f:
        f.write("".join(entry + "\n" for entry in entries))


def _checks(command: str, response) -> list:
    """The marker lines (``CHECKED``) for each run of the affected tests or gates in
    *command* that ran (``--run``) and whose output (*response*, the tool's) ends that
    kind's verdict passed (``CHECK_VERDICT``), each with the files it named; none named
    is the selector's own pick, the files dirty in the last hours."""
    if isinstance(response, dict):
        out = "\n".join(value for value in response.values() if isinstance(value, str))
    else:
        out = str(response or "")
    verdicts = dict(CHECK_VERDICT.findall(out))  # the last of each kind
    passed = {kind: verdict.startswith("all passed") for kind, verdict in verdicts.items()}
    passed.setdefault("tests", bool(CHECK_NONE_REACH.search(out)))
    now = time.time() - CHECK_MARGIN
    lines = []
    for found in CHECK_RUN.finditer(command):
        kind, words = found.group(1), found.group(2).split()
        if "--run" not in words or not passed.get(kind):
            continue
        names = [word.strip("\"'") for word in words if not word.startswith("-") and not word.isdigit()]
        lines.append("\t".join([CHECKED, kind, f"{now:.1f}", *names]))
    return lines


# -- Stop -----------------------------------------------------------------------
def _change(workspace: Path, rel: str, deadline: float = None) -> tuple:
    """*rel* with its change against its repo's HEAD, as the critique names it, and
    the number of lines that changed; past *deadline*, *rel* alone and no git call."""
    if deadline is not None and time.monotonic() > deadline:
        return rel, 0
    path = workspace / rel
    git = ["git", "-C", str(path.parent)]
    try:
        stat = subprocess.run(git + ["diff", "--numstat", "HEAD", "--", str(path)], capture_output=True, text=True, timeout=4).stdout
        found = re.match(r"(\d+)\s+(\d+)", stat)
        if found:
            return f"{rel} (+{found.group(1)} -{found.group(2)})", int(found.group(1)) + int(found.group(2))
        tracked = subprocess.run(git + ["ls-files", "--", str(path)], capture_output=True, text=True, timeout=4).stdout
        if tracked.strip():
            return f"{rel} (committed)", 0
        # Untracked, ignored, or in no repo at all: a file the turn made.
        with open(path, encoding="utf-8", errors="replace") as f:
            count = sum(1 for _ in f)
        return f"{rel} (new, {count} lines)", count
    except (OSError, subprocess.SubprocessError):
        return rel, 0


def _stop(proc) -> None:
    """Stop *proc* and everything it started, never waiting long for either.

    Prior art weighed: pythontk's execution monitor stops a process tree this way (a
    bounded ``taskkill /T``, a guarded ``killpg``); a hook imports nothing of the
    workspace, so the few lines are restated here."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=KILL_WAIT)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass  # already gone, or the kill itself hung: the hook moves on either way
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


def _run(command: list, cwd: Path, timeout: float) -> tuple:
    """``(exit code, output)`` of *command*; ``(None, "")`` when it outlasts
    *timeout*, its whole process tree stopped. The output goes to a file and the
    wait is on the process, so a child that outlives the command and still holds
    its output open neither blocks the hook nor turns a finished run into a timeout."""
    own_group = {} if os.name == "nt" else {"start_new_session": True}
    with tempfile.TemporaryFile() as log:
        try:
            proc = subprocess.Popen(
                command, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **own_group
            )
        except OSError as exc:
            return 127, str(exc)
        try:
            code = proc.wait(timeout=max(timeout, 0))
        except subprocess.TimeoutExpired:
            _stop(proc)
            return None, ""
        log.seek(0)
        return code, log.read().decode("utf-8", "replace")


def _tool(project: Path, name: str):
    """The workspace's own *name* (its virtual environment's), or ``None``."""
    for rel in (f".venv/Scripts/{name}.exe", f".venv/bin/{name}"):
        if (project / rel).is_file():
            return str(project / rel)
    return None


def _lint(project: Path, files: list, timeout: float, run=_run) -> list:
    """What the linter calls broken in the Python files of *files*, at most
    ``LINT_SHOWN`` lines; nothing where the workspace has no linter."""
    ruff = _tool(project, "ruff")
    targets = [rel for rel in files if rel.endswith(".py") and (project / rel).is_file()]
    if not ruff or not targets or timeout <= 0:
        return []
    code, out = run([ruff, "check", "--quiet", "--output-format", "concise", "--select", LINT_RULES, *targets], project, timeout)
    if code != 1:  # 0 is clean; anything else is the linter failing, never a finding
        return []
    return [line for line in out.splitlines() if line.strip()][:LINT_SHOWN]


def _tests(project: Path, files: list, timeout: float, run=_run) -> tuple:
    """Run the tests *files* reach, when a machine may: ``(verdict, detail)``.

    It plans first, and starts a run only when every selected runner is plain Python
    (``PLAIN_RUNNERS``) and the selection is small (``TEST_CAP``): the hook never
    starts an application, and never starts a run it would have to stop. ``passed``
    and ``failed`` are judged here. Handed back to the model: ``skipped`` (no
    selector, or only shell writes), ``none`` (no test selected), ``host`` (a runner
    that needs an application, or one not known to be plain), ``large``, ``idle``
    (every selected test skipped), ``timeout``, ``error``, and ``partial`` (a pass
    beside shell writes, set by the caller)."""
    script = project / "m3trik" / "scripts" / "affected_tests.py"
    if not files or not script.is_file():
        return "skipped", ""
    started = time.monotonic()
    left = lambda: timeout - (time.monotonic() - started)  # noqa: E731
    if left() < 3:
        return "timeout", ""
    select = [_tool(project, "python") or sys.executable, str(script), *files]
    code, plan = run(select + ["--no-gui"], project, min(left(), PLAN_WAIT))
    if code is None:
        return "timeout", ""
    if code != 0:
        return "error", ""
    rows = PLAN_ROW.findall(plan)
    if not rows:
        return "none", ""
    if any(name not in PLAIN_RUNNERS or not count for name, count in rows):
        return "host", ""
    if sum(int(count) for _, count in rows) > TEST_CAP:
        return "large", ""
    if left() < 3:
        return "timeout", ""
    code, out = run(select + ["--run", "--no-gui"], project, min(left(), RUN_WAIT))
    if code is None:
        return "timeout", ""
    lines = out.splitlines()
    summary = next((line for line in reversed(lines) if line.startswith("=== affected tests:")), "")
    if code == 0:
        return ("passed" if "all passed" in summary else "none"), ""
    if "FAILED" in summary:
        return "failed", "\n".join(lines[-TAIL:])
    return ("idle" if "RAN NOTHING" in summary else "error"), ""


def _gates(project: Path, files: list, timeout: float, run=_run, shell: bool = False) -> tuple:
    """Run the static gates *files* reach (``affected_gates.py``): ``(verdict, detail)``.

    The selector names only gates that answer in seconds and runs them side by side, so
    there is no plan step: ``passed`` and ``failed`` are judged here. Handed back to the
    model: ``skipped`` (no selector, or no change to name), ``none`` (no gate reached),
    ``timeout``, ``error``, and ``partial``: with *shell*, files changed that nobody can
    name, so a run that did not fail vouches for the named ones only. A run that did not
    fail has no detail of its own: it hands back the line naming the docs that describe
    the change (``DOCS_LEAD``), where its run printed one."""
    script = project / "m3trik" / "scripts" / "affected_gates.py"
    if not script.is_file() or not (files or shell):
        return "skipped", ""
    if not files:
        return "partial", ""
    if timeout < 3:
        return "timeout", ""
    wait = min(timeout, GATE_WAIT)
    command = [_tool(project, "python") or sys.executable, str(script), *files, "--run", "--timeout", str(max(1, int(wait - 2)))]
    code, out = run(command, project, wait)
    if code is None:
        return "timeout", ""
    lines = out.splitlines()
    summary = next((line for line in reversed(lines) if line.startswith("=== affected gates:")), "")
    if code == 0:
        # What passed has no detail of its own: the docs its run named ride there, for the ask.
        docs = next((line for line in lines if line.startswith(DOCS_LEAD)), "")
        return ("partial" if shell else "passed" if "all passed" in summary else "none"), docs
    if "FAILED" in summary:
        return "failed", "\n".join(lines[-GATE_TAIL:])
    return "error", ""


def _ask(
    listed: str, target: str, shell_note: str, tests: str, detail: str, lint: list,
    gates: str = "skipped", gate_detail: str = "", critique: bool = True,
) -> str:
    """The one message a turn's changes earn, by what the gates already settled;
    without *critique* (a turn that changed only documents), the gates' part alone."""
    head = f"This turn changed {listed}."
    if lint:
        head += " The linter calls this broken:\n" + "\n".join("  " + line for line in lint) + "\n"
    regate = f"python m3trik/scripts/affected_gates.py {target}{shell_note} --run"
    if gates == "failed":
        head += (
            f" These static gates FAILED when the hook ran them:\n{gate_detail}\nFix the cause (never a retry, "
            f"never a baseline update to hide it) and verify with {regate}."
        )
    elif gates == "passed":
        head += " The static gates they reach passed; do not rerun them."
    elif gates == "partial":
        head += f" The hook ran the static gates only of the files it could name: for what the shell changed, run {regate}."
    elif gates in ("timeout", "error"):
        head += f" The hook could not finish their static gates: run {regate}."
    if not critique:
        return head
    if gate_detail.startswith(DOCS_LEAD):
        head += f" The {gate_detail}."
    rerun = f"python m3trik/scripts/affected_tests.py {target}{shell_note} --run"
    if tests == "passed":
        return (
            f"{head} The hook ran their affected tests and they passed; do not rerun them. Check the change for "
            "bugs the tests do not cover, then delete what it made unneeded. Fix what you find now (CLAUDE.md, "
            "Findings); one line if nothing needs changing."
        )
    if tests == "failed":
        return (
            f"{head} Their affected tests FAILED when the hook ran them:\n{detail}\nFix the cause (never a "
            f"retry), verify with {rerun} (never a full suite here), then delete what the change made unneeded."
        )
    return (
        f"{head} Check them for bugs, verify with {rerun} (never a full suite here), then delete what they made "
        "unneeded. Fix what you find now (CLAUDE.md, Findings); one line if nothing needs changing."
    )


def _last(data: dict):
    """The turn's last message, or ``None`` where the Stop input names none (an older Claude Code)."""
    last = data.get("last_assistant_message")
    return last.strip() if isinstance(last, str) and last.strip() else None


def _reported(data: dict):
    """Whether the turn's last message closes as a report does (``REPORT_CLOSE``);
    ``None`` where there is none to read, so nothing is asked on a guess."""
    last = _last(data)
    if last is None:
        return None
    tail = "\n".join(last.rstrip().splitlines()[-CLOSE_LINES:])
    close = None
    for close in REPORT_CLOSE.finditer(tail):
        pass
    return close is not None and not SECTION.search(FENCE.sub("", tail[close.end():]))


@functools.lru_cache(maxsize=4)
def _worded(last: str) -> str:
    """*last* without its lines that hold no word: no line a status, a ``Needs you`` or a
    hold is said on, and a ruled or drawn line costs each pattern's lead a scan of its own."""
    return "\n".join(line for line in last.splitlines() if WORD.search(line))


def _parked(data: dict):
    """How many ``Needs you`` lines of the turn's last message name no kind (``NEEDS_KIND``):
    questions parked where a dialog should have asked them, and tests handed to the user;
    ``None`` with no message to read."""
    last = _last(data)
    if last is None:
        return None
    return sum(1 for found in NEEDS.finditer(_worded(last)) if not found.group("kind"))


def _held(data: dict):
    """How many lines of the turn's last message report a hold (``HOLD``), one about
    another session's work apart (``ELSEWHERE``); ``None`` with no message to read."""
    last = _last(data)
    if last is None:
        return None
    return sum(1 for found in HOLD.finditer(_worded(last)) if not ELSEWHERE.search(found.group()))


def _statuses(data: dict):
    """How many lines of the turn's last message stand under each status (``OPEN_LINE``),
    by its words in lower case; ``None`` with no message to read."""
    last = _last(data)
    if last is None:
        return None
    counts = {}
    for found in OPEN_LINE.finditer(_worded(last)):
        status = found.group(1).lower()
        counts[status] = counts.get(status, 0) + 1
    return counts


def _owed(data: dict) -> str:
    """What the turn's last message still owes, as an ask says it, or ``""``: a close
    (``REPORT_ASK``), or its block again without the lines it may not hold: a question
    or a test put to the user (``NEEDS_ASK``), a hold listed as open work (``HOLD_ASK``)."""
    if _reported(data) is False:
        return REPORT_ASK
    asks = ((_parked(data), NEEDS_ASK), (_held(data), HOLD_ASK))
    return " ".join(
        ask.format(count=count, s="" if count == 1 else "s", z="s" if count == 1 else "") for count, ask in asks if count
    )


def _ending(data: dict) -> dict:
    """What the log keeps of how a turn closed: whether as a report, in how many lines
    (a report is held to one screen by its skill; the log is where that is measured),
    how many lines stand under each status (whether the statuses are used is read from
    here), and how many lines it may not hold: questions or tests put to the user
    (``parked``), holds listed as open work (``held``)."""
    last = _last(data)
    lines = None if last is None else len(last.splitlines())
    return {
        "report": _reported(data), "report_lines": lines, "statuses": _statuses(data),
        "parked": _parked(data), "held": _held(data),
    }


def _close(data: dict) -> str:
    """What a check's ask adds about the turn's last message: nothing where it is
    unknown, the close it lacks, the lines its block may not hold (they go, so that
    ask has the block given again), or that a report which owes nothing stands, its
    block repeated only where the check changes it."""
    if _last(data) is None:
        return ""
    return " " + (_owed(data) or REPORT_ONCE)


def _inside(path: str, root: Path):
    """*path* relative to *root* (``/``-separated), or ``None`` outside it: the
    path as the model spelled it (``C:/x``, ``c:\\x``) compared normalized, a
    sibling folder sharing the root's prefix (``<root>_old``) is outside."""
    full, base = os.path.abspath(path), os.path.abspath(str(root))
    try:
        if os.path.commonpath([os.path.normcase(full), os.path.normcase(base)]) != os.path.normcase(base):
            return None
    except ValueError:  # another drive
        return None
    rel = os.path.relpath(full, base).replace("\\", "/")
    return None if rel == "." else rel


def _budget(argv: list) -> int:
    """Seconds the gates may take: the entry's ``--budget N``, else ``BUDGET``."""
    try:
        return max(0, int(argv[argv.index("--budget") + 1]))
    except (ValueError, IndexError):
        return BUDGET


def _tasks(data: dict) -> list:
    """The background tasks the Stop input lists as in flight, each as ``(key, label)``:
    its id (else its type), and ``type:status``. The payload is the harness's, so it is
    read as loosely as it may be shaped, and never for a command or a description."""
    raw = data.get("background_tasks")
    tasks = []
    for entry in raw if isinstance(raw, list) else [raw] if raw else []:
        entry = entry if isinstance(entry, dict) else {"id": entry}
        kind = " ".join(str(entry.get("type") or "task").split())
        key = " ".join(str(entry.get("id") or kind).split())
        tasks.append((key, f"{kind}:{entry.get('status') or 'unknown'}"))
    return tasks


def _waits(session: str, marker: Path, tasks: list) -> bool:
    """Whether this stop puts the check off: *tasks* holds one the session has not
    waited on before. What it waited on is kept beside *marker* while anything is in
    flight, so each task buys one wait; the wait is one line in the log."""
    waited = marker.with_suffix(".waited")
    if not tasks:
        waited.unlink(missing_ok=True)
        return False
    if not marker.is_file():
        return False  # nothing to put off: a task first met with changes still earns its wait
    keys = sorted({key for key, _ in tasks})
    try:
        seen = waited.read_text(encoding="utf-8").splitlines()
    except OSError:
        seen = []
    waited.write_text("\n".join(keys), encoding="utf-8")
    if set(keys) <= set(seen):
        return False
    _log({"event": "waiting", "session": session, "tasks": [label for _, label in tasks]})
    return True


def _covers(names: list, rel: str, root: Path) -> bool:
    """Whether a run that named *names* reached *rel*: none named is the selector's own
    pick (every dirty file); a name is spelled as the command spelled it, relative to
    wherever it ran or absolute, so it matches as either end of the other."""
    if not names:
        return True
    rel = rel.lower()
    for name in names:
        name = re.sub(r"^(?:\./)+", "", (_inside(name, root) or name).replace("\\", "/").lower())
        if rel == name or rel.endswith("/" + name) or name.endswith("/" + rel):
            return True
    return False


def _repos(root: Path) -> list:
    """The repos git can be asked about: *root* and each folder in it that is one, ``.claude`` apart."""
    return [path for path in [root, *sorted(root.iterdir())] if path.name != ".claude" and (path / ".git").exists()]


def _dirty_since(root: Path, since: float, deadline: float):
    """Each file of a repo under *root* (:func:`_repos`), dirty or new, that changed after
    *since*, as ``(its path under root, when)``: what the shell may have written, read
    from git and each file's time, never from the command (most commands that look like
    writes only read). ``None`` when git cannot say in time."""

    def changed(repo: Path):
        wait = deadline - time.monotonic()
        if wait <= 0:
            return None
        done = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain", "-uall", "-z"], capture_output=True, timeout=wait
        )
        if done.returncode:
            return None
        found = []
        entries = done.stdout.decode("utf-8", "replace").split("\0")
        for index, entry in enumerate(entries):
            if len(entry) < 4 or (index and entries[index - 1][:1] == "R"):
                continue  # a rename's second field is the path it had
            path = repo / entry[3:]
            try:
                when = path.stat().st_mtime
            except OSError:
                continue  # removed: nothing left to check
            if when > since:
                found.append((path.relative_to(root).as_posix(), when))
        return found

    # Imported here: 27 ms the guard, which runs before every shell call, never needs.
    from concurrent.futures import ThreadPoolExecutor

    try:
        repos = _repos(root)
        with ThreadPoolExecutor(max_workers=max(1, len(repos))) as pool:
            found = list(pool.map(changed, repos))
    except (OSError, subprocess.SubprocessError):
        return None
    return None if None in found else [item for part in found for item in part]


def _unreached(root: Path, since: float, runs: list, code_only: bool, deadline: float) -> bool:
    """Whether any file the shell may have written since *since* (:func:`_dirty_since`) was
    reached by no run of *runs* (``(ended, names)``) that ended after it changed. Code
    files only with *code_only*; ``True`` when git cannot say in time."""
    found = _dirty_since(root, since, deadline)
    if found is None:
        return True
    return any(
        not any(ended >= when and _covers(names, rel, root) for ended, names in runs)
        for rel, when in found
        if not (code_only and Path(rel).suffix.lower() in DOCS)
    )


def _shell_changed(root: Path, first_write: float, deadline: float):
    """What a turn that wrote only through the shell changed, as git says it
    (:func:`_dirty_since`, from ``SHELL_SPAN`` before its *first_write*): ``"code"``,
    ``"docs"`` (documents alone), ``""`` (no file of a repo here), or ``None`` where
    git cannot say: no repo to ask, or not in time. A file of no repo is not seen."""
    try:
        if not _repos(root):
            return None
    except OSError:
        return None
    found = _dirty_since(root, first_write - SHELL_SPAN, deadline)
    if found is None:
        return None
    if any(Path(rel).suffix.lower() not in DOCS for rel, _ in found):
        return "code"
    return "docs" if found else ""


def _checked(checks: list, kind: str, files: list, shell, root: Path, deadline: float) -> bool:
    """Whether the turn ran its own passing *kind* check (``CHECKED`` lines, *checks*)
    after its last change: each of *files* reached by a run that ended after it last
    changed, and, after a write through the shell (*shell*: when the first was, or
    ``None``), each file git calls dirty that changed since (``SHELL_SPAN`` before it) the
    same (:func:`_unreached`; code files only for tests)."""
    runs = [(float(line[2]), line[3:]) for line in checks if len(line) >= 3 and line[1] == kind]
    if not runs:
        return False
    for rel in files:
        try:
            changed = (root / rel).stat().st_mtime
        except OSError:
            changed = 0.0
        if not any(stamp >= changed and _covers(names, rel, root) for stamp, names in runs):
            return False
    return shell is None or not _unreached(root, shell - SHELL_SPAN, runs, kind == "tests", deadline)


def stop(data: dict) -> None:
    """After a turn that changed repo files: lint them, run their affected tests
    (never a full suite here: CODE_STANDARD section 9), then ask for one critique
    pass that names them and says what the gates settled, and how the turn is to
    close (:func:`_close`). No critique when the turn ran its own passing tests after
    its last change (:func:`_checked`): only a lint or gate failure, or a report owed.
    Nothing when the turn is already that pass, changed nothing, changed only
    documents, ``.claude/`` or files outside the project and closed as a report, wrote
    only through the shell and changed no file git sees (:func:`_shell_changed`), or
    waits on a background task for the first time (its
    marker is kept for the turn that finishes the work: a gate run then would judge
    work in progress). A task still in flight at a later stop is nothing a turn waits
    on, so one that lasts the session (a watch, a server) costs one wait, never the
    check."""
    started = time.monotonic()
    session = str(data.get("session_id") or "")
    marker = _marker(session)
    if data.get("stop_hook_active"):
        # The critique pass ends here; whether it changed a file is what tells a
        # critique that found something from one that cost a turn for nothing.
        said = marker.read_text(encoding="utf-8").splitlines() if marker.is_file() else []
        changed = any(line and not line.startswith(CHECKED) for line in said)  # a check alone changes nothing
        _log({"event": "critique", "session": session, "changed": changed, **_ending(data)})
        marker.unlink(missing_ok=True)
        return
    tasks = _tasks(data)
    if _waits(session, marker, tasks) or not marker.is_file():
        return
    entries = marker.read_text(encoding="utf-8").splitlines()
    marker.unlink(missing_ok=True)
    checks = [line.split("\t") for line in entries if line.startswith(CHECKED)]
    lines = [line for line in entries if line and not line.startswith(CHECKED) and not MEMORY.search(line)]
    if not lines:
        return  # only memory notes or checks: a turn that answered, ran or remembered, not a turn of work

    workspace = _project()
    files = []
    for line in lines:
        rel = None if not line or line.split("\t")[0] == SHELL else _inside(line, workspace)
        if rel and not rel.startswith(".claude/") and rel not in files:
            files.append(rel)
    wrote = [float(line.split("\t")[1]) for line in lines if line.startswith(SHELL + "\t")]
    shell = bool(wrote) or SHELL in lines
    first_write = min(wrote) if wrote else time.time() if shell else None  # a marker begun before stamps
    owed = _owed(data)
    if not files and not shell:
        if owed:  # a ledger, a setting, a file elsewhere: nothing to check, a turn to report
            _emit("Stop", OUTSIDE + owed)
            _log({
                "event": "stop", "session": session, "code": 0, "docs": 0, "shell": False, "lines": 0, **_ending(data),
                "asked": True, "critique": False, "tests": "skipped", "gates": "skipped", "lint": 0,
                "seconds": round(time.monotonic() - started, 1),
            })
        return

    shown, more = files[:SHOWN], len(files) - SHOWN
    changes = [_change(workspace, rel, started + LABEL_WAIT) for rel in shown]
    code = [rel for rel in files if not rel.lower().endswith(DOCS)]
    record = {
        "event": "stop", "session": session, "code": len(code), "docs": len(files) - len(code),
        "shell": shell, "lines": sum(count for _, count in changes), **_ending(data),
        # Whether this stop asks for a critique: what the pass after it ("critique") is read against.
        "critique": bool(code or shell),
    }
    if tasks:
        record["in_flight"] = [label for _, label in tasks]
    budget = _budget(sys.argv)
    left = lambda: budget - (time.monotonic() - started)  # noqa: E731
    target = " ".join(shown) + (f" (+{more} more)" if more > 0 else "") if shown else "<the files you changed>"
    listed = (
        ", ".join(label for label, _ in changes) + (f" and {more} more" if more > 0 else "")
        if shown
        else "files through the shell"
    )
    shell_note = " plus any file you changed through the shell" if shell else ""

    if not files:
        # Only shell writes, their paths unknown: git says what they changed, where it can.
        changed = _shell_changed(workspace, first_write, time.monotonic() + max(0.0, min(left() - 2, DIRTY_WAIT)))
        if changed == "":
            # No file of a repo here: the shell's part is a turn that ran (a probe, a log, a
            # scratch file), with nothing to check and no report owed. What a file tool wrote
            # beside it, a ledger or a file elsewhere, is a turn to report, as without the shell.
            asked = bool(owed) and any(line.split("\t")[0] != SHELL for line in lines)
            if asked:
                _emit("Stop", OUTSIDE + owed)
            _log(dict(
                record, asked=asked, critique=False, tests="skipped", gates="skipped", lint=0,
                seconds=round(time.monotonic() - started, 1),
            ))
            return
        if changed == "docs":
            # Documents alone: their gates are their whole check, and the hook cannot name them.
            gates, gate_detail = _gates(workspace, files, left() - 2, shell=True)
            deadline = time.monotonic() + max(0.0, min(left() - 2, DIRTY_WAIT))
            if gates in ("partial", "timeout", "error") and checks and _checked(checks, "gates", files, first_write, workspace, deadline):
                gates = "turn"  # the turn's own passing run reached each of them after it changed
            failed = gates in ("failed", "partial", "timeout", "error")  # a gate nobody ran is no pass
            asked = failed or bool(owed)
            if failed:
                _emit("Stop", _ask(listed, target, shell_note, "docs", "", [], gates, gate_detail, critique=False) + _close(data))
            elif asked:
                _emit("Stop", f"This turn changed {listed}. {owed}")
            _log(dict(
                record, asked=asked, critique=False, tests="docs", gates=gates, lint=0,
                seconds=round(time.monotonic() - started, 1),
            ))
            return

    if not code and not shell:
        # Documents: their gates are their whole check, and only a failing one earns a word.
        gates, gate_detail = _gates(workspace, files, left() - 2)
        failed = gates in ("failed", "timeout", "error")  # a gate nobody ran is no pass
        asked = failed or bool(owed)
        if failed:
            _emit("Stop", _ask(listed, target, shell_note, "docs", "", [], gates, gate_detail, critique=False) + _close(data))
        elif asked:
            _emit("Stop", f"This turn changed {listed}. {owed}")
        _log(dict(record, asked=asked, tests="docs", gates=gates, lint=0, seconds=round(time.monotonic() - started, 1)))
        return

    lint = _lint(workspace, code, min(left() - 1, 10))
    gates, gate_detail = _gates(workspace, files, left() - 2, shell=shell)
    # From now, never from the start: the lint and gates above may have taken most of the budget.
    deadline = time.monotonic() + max(0.0, min(left() - 2, DIRTY_WAIT))
    if checks and _checked(checks, "tests", code, first_write, workspace, deadline):
        # The turn checked itself after its last change, before its report: no second pass,
        # and only what the hook's own seconds-long run contradicts, or a report owed, is said.
        if gates in ("partial", "timeout", "error") and _checked(checks, "gates", files, first_write, workspace, deadline):
            gates = "turn"
        failed = bool(lint) or gates in ("failed", "partial", "timeout", "error")
        if failed:
            told = _ask(listed, target, shell_note, "turn", "", lint, gates, gate_detail, critique=False)
            _emit("Stop", told + (" Fix it now." if lint else "") + _close(data))
        elif owed:
            _emit("Stop", f"This turn changed {listed}. {owed}")
        _log(dict(
            record, asked=failed or bool(owed), critique=False, tests="turn", gates=gates, lint=len(lint),
            seconds=round(time.monotonic() - started, 1),
        ))
        return
    tests, detail = _tests(workspace, files, left() - 2)
    if shell and tests == "passed":
        tests = "partial"  # the shell changed files nobody can name: a pass vouches for the named ones only

    _emit("Stop", _ask(listed, target, shell_note, tests, detail, lint, gates, gate_detail) + " " + CHECK_FIRST + _close(data))
    _log(dict(record, asked=True, tests=tests, gates=gates, lint=len(lint), seconds=round(time.monotonic() - started, 1)))


# -- PreToolUse -----------------------------------------------------------------
#: The applications a person may have open with unsaved work, as a process's name
#: starts (lower case): the hosts the session-safety rule names, and the two the
#: standalone apps drive.
APPS = ("maya", "blender", "unity", "adobe substance 3d painter", "toolbag", "rizomuv")
#: The same applications (and who makes them) as a word in a command that ends
#: processes: where a name starts, and never this codebase's packages (``mayatk``).
APP_WORD = re.compile(r"(?<![a-z0-9])(maya|blender|unity|painter|toolbag|rizom|autodesk|substance|marmoset)(?!tk)", re.IGNORECASE)
#: A command that ends a process: by name or id (the tools), or by ``kill`` where a
#: command starts or ``xargs`` runs it (the word alone is ordinary English).
KILL = re.compile(
    r"\b(taskkill|tskill|pkill|killall|Stop-Process|spps)\b|\bwmic\s+process\b|\bos\.kill\("
    r"|(?:^|[;&|({`\"'])\s*kill(?=\s|$)|\bxargs\s+(?:-\S+\s+)*kill\b"
    r"|\bInvoke-(?:Cim|Wmi)Method\b.*\bTerminate\b",
    re.IGNORECASE | re.DOTALL,
)
#: A method that ends the process it is called on. It is a kill only in a call that
#: looks processes up (:data:`LOOKUP`): a script's own child (``proc.kill()``) is its own.
KILL_METHOD = re.compile(r"\.(?:Kill|Terminate|CloseMainWindow)\(", re.IGNORECASE)
#: A query of Windows' own tables, unless it names one that is not the processes (``Win32_Processor``).
_WMI = r"Get-(?:CimInstance|WmiObject)(?!\s+(?:-ClassName\s+|-Class\s+)?Win32_(?!Process\b)\w)"
LOOKUP = re.compile(
    rf"\b(?:Get-Process|gps|{_WMI}|GetProcesses|GetProcessesByName|GetProcessById|psutil|process_iter|pgrep|pidof|tasklist|ps)\b",
    re.IGNORECASE,
)
#: A lookup that lists processes rather than taking one by id: a kill it feeds ends
#: whatever it lists, so what it narrows to (or that it narrows to nothing) decides.
ENUMERATES = re.compile(
    rf"\b(?:Get-Process|gps|{_WMI}|GetProcesses|process_iter|pgrep|pidof|tasklist|ps)\b", re.IGNORECASE
)
#: A process name given as a variable (``-Name $n``, ``/IM $_``, ``pkill "$n"``): what it holds is set elsewhere.
NAME_HANDED = re.compile(
    r"(?:/IM|-Name|-ProcessName)[\s=:]+[\"']?[$%]|\b(?:pkill|killall|pgrep)\s+(?:-\S+\s+)*[\"']?[$%]", re.IGNORECASE
)
#: A process id or name handed to a lookup or a kill as a variable (``-Id $p.Id``): the variable.
HANDED_VAR = re.compile(r"(?:/PID|-Id|--pid|/IM|-Name|-ProcessName)[\s=:]+[\"']?[$%](\w+|!)", re.IGNORECASE)
#: The variables a kill's statement reads: ``$p``, ``%p``, ``$!``, ``os.kill``'s first
#: argument and the object a kill method is called on (``proc.kill()``).
KILL_VARS = re.compile(r"[$%](\w+|!)|\bos\.kill\(\s*(\w+)|\b(\w+)\s*\.\s*(?:Kill|Terminate|CloseMainWindow)\(", re.IGNORECASE)
#: A process the call starts, by the variable that holds it (``$p = Start-Process``,
#: ``proc = subprocess.Popen(``): one handed only that variable, or ``$!``, is the call's own.
STARTED = re.compile(
    r"\$(\w+)\s*=\s*(?:Start-Process\b|\[(?:System\.)?Diagnostics\.Process\]::Start\()|\b(\w+)\s*=\s*(?:subprocess\.)?Popen\(",
    re.IGNORECASE,
)
#: The process ids a command names: after a flag, as ``kill``'s arguments, as ``os.kill``'s
#: first, or where ``Stop-Process`` and ``tskill`` take one with no flag.
KILL_IDS = re.compile(
    r"(?:/PID|-Id|--pid)[\s=:]+[\"']?(\d+(?:\s*,\s*\d+)*)|(?:^|[;&|({`\"'\s])kill\s+(?:-\w+\s+)*(\d+(?:\s+\d+)*)"
    r"|\bos\.kill\(\s*(\d+)|\b(?:Stop-Process|spps|tskill)\s+(\d+(?:\s*,\s*\d+)*)",
    re.IGNORECASE,
)
#: The process names a command writes out, ``*`` and ``?`` included: never a variable
#: or a flag, and where a lookup narrows its list by one (``-Filter "Name='x'"``,
#: ``$_.Name -eq 'x'``, ``Get-Process x``).
KILL_NAMES = re.compile(
    r"(?:/IM|-Name|-ProcessName)[\s=:]+[\"']?([\w.*?][\w.*?-]*)|\b(?:killall|pidof)\s+(?:-\S+\s+)*[\"']?([\w.*?][\w.*?-]*)"
    r"|\b(?:Name|ProcessName)\s*(?:=|-[ci]?(?:eq|like|match)\b)\s*[\"']?([\w.*?][\w.*?-]*)"
    r"|\b(?:Get-Process|gps)\s+[\"']?([\w*?][\w.*?-]*)",
    re.IGNORECASE,
)
#: The patterns ``pkill`` and ``pgrep`` take: a regular expression a process's name is
#: searched with, never a glob (``pkill -f ay`` ends Maya).
KILL_PATTERNS = re.compile(r"\b(?:pkill|pgrep)\s+(?:-\S+\s+)*(?:\"([^\"]+)\"|'([^']+)'|([^\s\"'|;&$%-][^\s\"'|;&]*))", re.IGNORECASE)
#: Attaching to whichever Maya holds the port: the two spellings the rule forbids.
ATTACH = re.compile(r"\bforce_new_instance\s*=\s*False\b")
ATTACH_LAUNCH = re.compile(r"\blaunch\s*=\s*False\b")
CONNECTION = re.compile(r"MayaConnection|maya_connection")
#: Real input: it goes to whatever window has focus, whoever opened it.
INPUT = re.compile(
    r"pyautogui|pydirectinput|pynput|pywinauto|SendKeys|keybd_event|mouse_event|\bSendInput\b|SetCursorPos"
    r"|SetForegroundWindow|AppActivate|\bxdotool\b|\bydotool\b|AutoHotkey"
    r"|\bnircmd(?:\.exe)?\s+(?:sendkey|sendkeypress|sendmouse|setcursor)",
    re.IGNORECASE,
)
#: Whether a command holds anything the guard reads at all: the one check most commands pay.
GUARDED = re.compile(
    r"kill|Stop-Process|\bspps\b|wmic\s+process|Terminate|CloseMainWindow|force_new_instance|launch\s*=\s*False|"
    + INPUT.pattern,
    re.IGNORECASE,
)
#: Commands that read or print text: their own words are not run, the commands they
#: substitute are (:func:`_substitutions`). ``find`` and ``awk`` run commands.
READERS = frozenset(
    "grep egrep fgrep rg findstr select-string sls echo printf write-output write-host cat type get-content gc "
    "head tail less more git gh ls dir get-childitem gci sed wc diff rem tasklist".split()
)
#: The permission modes in which no prompt is shown, so an ask would reach nobody.
UNASKED = ("bypassPermissions",)
#: How a reason starts, by what the call would do: the one put to the person, and the
#: one with no process to end.
SENDS_INPUT, ATTACHES = "this sends real mouse or keyboard input", "this attaches to whichever Maya holds the port"
#: What a refused kill is told to do instead.
SAFE_END = (
    " The call was refused and nobody was asked. End a headless run of your own with `python "
    "m3trik/scripts/stop_runs.py <its temp folder> --stop` or `stop_runs.py --pid <id> --stop` (both allowed "
    "without a prompt), and a windowed instance through the API that launched it; never look for another way "
    "to end one a person may have open. Text that only holds such a command goes in through the Write tool."
)
#: The applications' processes that never have a window.
NEVER_WINDOWED = ("mayapy", "mayabatch")
#: A heredoc whose text a reader takes (``cat > file <<EOF``): written, not run. One
#: piped on (``cat <<EOF | python -``) is run, and is read.
WRITTEN_HEREDOC = re.compile(r"(?ms)^[ \t]*(?:cat|tee)\b[^\n|]*<<-?\s*['\"]?(\w+)['\"]?[^\n|]*\n.*?^\s*\1\s*$")


def _closing(text: str, index: int, escapes: bool = False) -> int:
    """Where the quoted string opened at *index* of *text* closes, or -1. With
    *escapes*, a backslash takes the character after it (``\\"`` in a shell's
    double quotes, ``\\'`` in Python's), which a shell's single quotes and
    PowerShell never do: :func:`_commands` reads a call both ways."""
    char, at = text[index], index + 1
    while at < len(text):
        if escapes and text[at] == "\\":
            at += 2
            continue
        if text[at] == char:
            return at
        at += 1
    return -1


def _opens_quote(text: str, index: int, escapes: bool = False) -> bool:
    """Whether the character at *index* of *text* opens a quoted string: a quote mark
    another closes (:func:`_closing`), and never an apostrophe inside a word
    (``it's``), which would otherwise take the next line, and a command on it, into a
    string, nor, with *escapes*, a mark a backslash takes."""
    char = text[index]
    if char not in "\"'" or (char == "'" and index and text[index - 1].isalnum()):
        return False
    if escapes and index and text[index - 1] == "\\":
        return False
    return _closing(text, index, escapes) >= 0


def _substitutions(statement: str, escapes: bool = False) -> str:
    """What a reader's *statement* runs: the commands it substitutes (``$(...)``, a
    backtick span), outside single quotes and inside double quotes alike. Its own
    words are printed or searched for, never run, wherever they stand."""
    found, index = [], 0
    while index < len(statement):
        char = statement[index]
        if char == "'" and _opens_quote(statement, index, escapes):
            index = _closing(statement, index, escapes) + 1
            continue
        if statement.startswith("$(", index):
            depth, end = 0, index + 1
            while end < len(statement):
                depth += {"(": 1, ")": -1}.get(statement[end], 0)
                if not depth:
                    break
                end += 1
            found.append(statement[index + 2 : end])
            index = end + 1
            continue
        end = statement.find("`", index + 1) if char == "`" else -1
        if end > index:
            found.append(statement[index + 1 : end])
            index = end
        index += 1
    return "\n".join(found)


def _statements(text: str, escapes: bool = False) -> list:
    """*text* split where one command ends (a newline, ``;``, ``&``, ``&&``, ``||``, a
    pipe), never inside a quoted string (:func:`_opens_quote`): code handed to
    ``python -c "..."`` stays with its command. A redirection's ``&`` (``2>&1``,
    ``&>``) ends nothing. A comment is left out (``#`` where a word starts, a line of
    ``//``): an apostrophe in one opens no quote."""
    found, start, index = [], 0, 0
    while index < len(text):
        char = text[index]
        if _opens_quote(text, index, escapes):
            index = _closing(text, index, escapes) + 1
            continue
        if (char == "#" and (index == 0 or text[index - 1].isspace())) or (
            text.startswith("//", index) and not text[text.rfind("\n", 0, index) + 1 : index].strip()
        ):
            end = text.find("\n", index)
            end = len(text) if end < 0 else end
            text = text[:index] + text[end:]
            continue
        if char in "\n;|" or (char == "&" and text[index - 1 : index] not in ("<", ">") and not text.startswith("&>", index)):
            found.append(text[start:index])
            index += 1 if text.startswith(("&&", "||"), index) else 0
            start = index + 1
        index += 1
    found.append(text[start:])
    return [part for part in found if part.strip()]


def _commands(text: str, depth: int = 0):
    """The statements of *text* that run, read with escapes and without (a shell's or
    Python's backslash, PowerShell's none: where they disagree, the guard reads
    both): a reader's own words are left out, and the commands it substitutes are
    read in turn."""
    seen = set()
    for escapes in (False, True):
        for statement in _statements(text, escapes):
            if statement in seen:
                continue
            seen.add(statement)
            if not _reads(statement):
                yield statement
            elif depth < 4:
                inner = _substitutions(statement, escapes)
                if inner.strip():
                    yield from _commands(inner, depth + 1)


def _reads(statement: str) -> bool:
    """Whether *statement* only reads or prints (a search, a log, a comment)."""
    words = statement.strip().lstrip("(&{ ").split()
    first = words[0].lower() if words else ""
    return first.startswith("#") or (first[:-4] if first.endswith(".exe") else first) in READERS


def _app(name: str) -> bool:
    return str(name).lower().startswith(APPS)


def _may_have_a_window(name: str) -> bool:
    """Whether the process *name* is an application's that a person could be working in."""
    return _app(name) and os.path.splitext(str(name).lower())[0] not in NEVER_WINDOWED


def _windowed(name: str) -> bool:
    """Whether the process *name* is an application with a window (``maya.exe``, never ``mayapy.exe``)."""
    return os.path.splitext(str(name).lower())[0] in APPS


def _searches_app(pattern: str) -> bool:
    """Whether the ``pkill`` / ``pgrep`` *pattern* finds an application's process name:
    a regular expression searched for, so one that does not compile is taken to."""
    try:
        found = re.compile(pattern, re.IGNORECASE)
    except re.error:
        return True
    return any(found.search(app + end) for app in APPS for end in ("", ".exe"))


def _windows_processes():
    """``{pid: exe name}`` from the system's own process snapshot (Toolhelp32), or
    ``None``. Weighed: ``tasklist`` took 3 to over 8 seconds with 600 processes on a
    busy machine, past the guard's budget, where the snapshot takes milliseconds."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):  # PROCESSENTRY32W
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        return None
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        table = {}
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            table[entry.th32ProcessID] = entry.szExeFile
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        return table or None
    finally:
        kernel.CloseHandle(snapshot)


def _processes():
    """``{pid: name}`` of every running process, or ``None`` when the list cannot be read."""
    try:
        if os.name == "nt":
            return _windows_processes()
        out = subprocess.run(["ps", "-axo", "pid=,comm="], capture_output=True, timeout=8).stdout.decode("utf-8", "replace")
        rows = (line.strip().split(None, 1) for line in out.splitlines())
        return {int(row[0]): os.path.basename(row[1]) for row in rows if len(row) == 2 and row[0].isdigit()}
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _guard(text: str, processes=_processes):
    """Why the command or code *text* needs the person's word (session safety), or
    ``None``. *processes* is asked for the process list only when a verdict needs it."""
    if not GUARDED.search(text):
        return None
    rule = "Session safety (AGENTS.md): "
    table = unread = object()

    def running():
        nonlocal table
        if table is unread:
            table = processes()
        return table

    text = WRITTEN_HEREDOC.sub("", text)
    connects, looks_up, handed, targets = CONNECTION.search(text), LOOKUP.search(text), False, []
    by_name = (
        "this ends processes by name, and the name is {}: every one running, a person's included. "
        "Close only an instance the tooling launched, through the API that launched it."
    )

    def reached(source: str):
        """The ids, names and patterns *source* names, and why one is an application's, or ``None``."""
        ids = [int(n) for group in KILL_IDS.findall(source) for part in group for n in re.findall(r"\d+", part)]
        names = [name.lower() for found in KILL_NAMES.findall(source) for name in found if name]
        patterns = [pattern for found in KILL_PATTERNS.findall(source) for pattern in found if pattern]
        why = None
        if ids and running() is None:
            why = f"this ends process {ids[0]}, and the process list could not be read to see what it is."
        for pid in ids if why is None else ():
            name = running().get(pid)
            if name and _may_have_a_window(name):
                why = f"process {pid} is {name}, which a person may have open."
                break
        for name in names if why is None else ():  # written out, so only a pattern can still reach an application
            if any(fnmatch.fnmatchcase(app + end, name) for app in APPS for end in ("", ".exe")):
                why = by_name.format(f"{name}, which an application's matches")
                break
        for pattern in patterns if why is None else ():
            if _searches_app(pattern):
                why = by_name.format(f"any matching {pattern}, which an application's name does")
                break
        return ids, names, patterns, why

    for statement in _commands(text):
        if ATTACH.search(statement) or (connects and ATTACH_LAUNCH.search(statement)):
            return rule + ATTACHES + ", usually one a person has open. Launch a new instance."
        if KILL.search(statement) or (looks_up and KILL_METHOD.search(statement)):
            named = APP_WORD.search(statement)
            if named:
                return rule + by_name.format(named.group(1))
            ids, names, patterns, why = reached(statement)
            if why:
                return rule + why
            targets += [var for found in KILL_VARS.findall(statement) for var in found if var]
            # No target of its own: it ends what is found or named elsewhere in the call
            # (a lookup, a variable, an application the call names).
            handed = handed or (
                not (ids or names or patterns) and bool(looks_up or NAME_HANDED.search(statement) or APP_WORD.search(text))
            )
        if INPUT.search(statement):
            if running() is None:
                return rule + SENDS_INPUT + ", and the process list could not be read."
            found = [f"{name} (process {pid})" for pid, name in sorted(running().items()) if _windowed(name)]
            if found:
                return rule + SENDS_INPUT + f", which goes to whatever has focus, and {', '.join(found[:3])} is open."
    if not handed:
        return None
    # A process the call started is its own to end: every variable the kill, or the
    # lookup feeding it, is handed holds one (``$p = Start-Process ...``, ``$!``).
    started = {name.lower() for found in STARTED.findall(text) for name in found if name}
    targets += HANDED_VAR.findall(text)
    own = bool(targets) and all(var == "!" or var.lower() in started for var in targets)
    named = APP_WORD.search(text)
    if named and not own:  # a kill handed its target: what it reaches is named elsewhere in the call
        return (
            rule + f"this ends processes it looks up or is handed, and the call names {named.group(1)}: a person's "
            "instance may be among them. Close only an instance the tooling launched, through the API that launched it."
        )
    # What the lookup takes decides what it hands on: its ids, the names or patterns it matches.
    ids, names, patterns, why = reached(text)
    if why:
        return rule + why
    if ENUMERATES.search(text) and not (ids or names or patterns or own):
        return (
            rule + "this ends what a lookup of processes hands it, and the lookup narrows to none: every application "
            "a person has open is among them. Close only an instance the tooling launched, through the API that launched it."
        )
    return None


def _answer(reason: str, mode: str):
    """What the guard says to a call it has a *reason* against, in this permission *mode*:
    ``ask`` for real input, which only the person can weigh, where a prompt is shown;
    ``deny`` for the rest, the reason and the safe way going to the agent."""
    if SENDS_INPUT in reason:
        if mode in UNASKED:
            return "deny", reason + " Nobody is asked in this permission mode, so the call is refused."
        return "ask", reason
    return "deny", reason if ATTACHES in reason else reason + SAFE_END


def guard(data: dict) -> None:
    """Refuse a command the session-safety rule forbids, or put it to the person
    (:func:`_answer`). A run nobody can answer denies an ask by itself."""
    tool_input = data.get("tool_input") or {}
    text = str(tool_input.get("command") or tool_input.get("code") or "")
    reason = _guard(text) if text else None
    if not reason:
        return
    answer, reason = _answer(reason, str(data.get("permission_mode") or ""))
    decision = {"hookEventName": "PreToolUse", "permissionDecision": answer, "permissionDecisionReason": reason}
    sys.stdout.write(json.dumps({"hookSpecificOutput": decision}))
    entry = {"event": "guard", "session": str(data.get("session_id") or ""), "tool": str(data.get("tool_name") or "")}
    _log(dict(entry, answer=answer, reason=reason))


def prompted(data: dict) -> None:
    """Note a permission prompt, whoever raised it (a rule, a hook, auto mode), and answer
    nothing: Claude Code keeps no record of what it asked, and a prompt seen too often
    is approved unread."""
    tool_input = data.get("tool_input") or {}
    what = next((str(tool_input[key]) for key in ("command", "code", "file_path", "url") if tool_input.get(key)), "")
    entry = {"event": "prompted", "session": str(data.get("session_id") or ""), "tool": str(data.get("tool_name") or "")}
    _log(dict(entry, mode=str(data.get("permission_mode") or ""), length=len(what), what=what[:300]))


EVENTS = {"session-start": session_start, "guard": guard, "prompted": prompted, "edit": edit, "stop": stop}

if __name__ == "__main__":
    handler = EVENTS.get(sys.argv[1] if len(sys.argv) > 1 else "")
    if handler is None:
        sys.exit(f"usage: hooks.py {{{'|'.join(EVENTS)}}}")
    try:
        handler(_input())
    except Exception as exc:  # a hook must never break the session it serves
        sys.stderr.write(f"plugin hook {sys.argv[1]}: {type(exc).__name__}: {exc}\n")

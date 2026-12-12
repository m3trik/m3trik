# !/usr/bin/python
# coding=utf-8
"""Fail when a repo's text holds a letter from a non-Latin script.

Why this gate exists
--------------------
The house rule (2026-10-05): nothing but English in the codebase -- code,
comments, docstrings, docs, test names and test DATA. It was prompted by a test
fixture's Japanese window name turning up in a user's settings. Non-ASCII test
data is still welcome, built from English: words with diacritics (café, Zoë),
a symbol outside the ANSI code page (★), fullwidth Latin for East-Asian-width
cases, emoji for 4-byte UTF-8.

What fails
----------
A LETTER (Unicode category L) from any script but Latin, in the text or the
path of every file ``git add -A`` would commit (tracked plus untracked-not-
ignored, the listing ``check_public_hygiene.py`` uses), in every repo of the
workspace. A letter is judged by its own name and by its compatibility
decomposition (NFKD), so accented, fullwidth and modifier Latin letters (é, Ｗ,
ᵀ) pass, and so do the shared notation blocks: spacing modifier letters,
letterlike symbols (ℹ, ℓ, ℵ) and number forms.

Greek is notation, one letter at a time: a lone Greek letter passes (``1/π``,
``Δt``, ``covφ``, ``µs``); two or more in a row read as a word and fail.
Combining marks ride their letter, so an accent never splits a word.

A backslash escape that spells a character -- backslash-u with four hex
digits, backslash-U with eight, backslash-N with a name in braces -- is
decoded first: the string is the same text at run time. To name a code point
range in code, write integers (``chr(0x3040)``).

What it cannot see: a foreign word spelled in Latin letters. That stays a
review question; this gate checks scripts, not languages.

American spelling
-----------------
The rule is American English (the principles pack). ``american_spelling.py``
names each British spelling in a file's prose (a comment, a docstring, Markdown
outside code, a string that holds a space, a panel's text; never a name), and
this gate fails a file that holds more of them than
``american_spelling_baseline.json`` froze for it: none, for a file written
since. ``python m3trik/scripts/american_spelling.py <repo>`` swaps them and
refreezes; a count only falls.

Exempt: generated files (``PARITY_*``; fix their source, never the output), the third-party trees in :data:`VENDORED`, and binaries (a NUL byte in
the first 8 KB; a UTF-16 byte order mark makes it text -- the public-hygiene
gate's ``read_text``).

Usage
-----
    python m3trik/scripts/check_english_only.py               # every repo
    python m3trik/scripts/check_english_only.py uitk mayatk   # named repos
    python m3trik/scripts/check_english_only.py --workspace DIR

Exit code 0 = clean, 1 = a finding, 2 = a repo git cannot list, or no repo at all.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from typing import List, NamedTuple, Optional, Sequence, Tuple

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(os.path.dirname(SCRIPTS))

#: File-name prefixes of generated files: their text is their source's.
GENERATED_PREFIXES = ("PARITY_",)

#: Repo name -> repo-relative prefixes of third-party trees: not ours to translate.
VENDORED = {
    "comfyui": ("app/",),
    "www": ("www/assets/", "www/js/lib/"),
}

#: Blocks of shared notation rather than of one script: spacing modifier
#: letters (ʼ, ː), letterlike symbols and number forms (ℓ, ℵ), modifier tone
#: letters. Their letters name no script, so the name rule cannot judge them.
NOTATION_BLOCKS = ((0x02B0, 0x02FF), (0x2100, 0x218F), (0xA700, 0xA71F))

ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|U([0-9a-fA-F]{8})|N\{([A-Za-z0-9 \-]+)\})")


class Finding(NamedTuple):
    repo: str
    path: str
    line: Optional[int]  # None: the path itself holds the run
    text: str

    def __str__(self) -> str:
        where = f"{self.repo}/{self.path}"
        if self.line is not None:
            where += f":{self.line}"
        script = unicodedata.name(self.text[0], "?").split(" ")[0]
        return f"{where}: {script} {self.text!r}"


def letter_kind(ch: str) -> Optional[str]:
    """``"foreign"`` for a letter of a non-Latin script, ``"greek"`` for a Greek
    letter, None for anything this gate passes (ASCII, Latin, notation, and
    every character that is not a letter).
    """
    if ch.isascii() or not unicodedata.category(ch).startswith("L"):
        return None
    code = ord(ch)
    if any(low <= code <= high for low, high in NOTATION_BLOCKS):
        return None
    parts = [
        part
        for part in unicodedata.normalize("NFKD", ch)
        if not part.isascii() and unicodedata.category(part).startswith("L")
    ]
    if not parts:  # plain ASCII underneath: fullwidth Latin, a superscript letter
        return None
    names = [unicodedata.name(ch, "")] + [unicodedata.name(p, "") for p in parts]
    if any("LATIN" in name.split() for name in names):
        return None
    if any(name.startswith("GREEK ") for name in names):
        return "greek"
    return "foreign"


def decode_escapes(text: str) -> str:
    """*text* with every escape that spells a character replaced by it."""

    def decoded(match):
        short, long, name = match.groups()
        try:
            return (
                chr(int(short or long, 16))
                if name is None
                else unicodedata.lookup(name)
            )
        except (KeyError, ValueError, OverflowError):  # no such character
            return match.group(0)

    return ESCAPE.sub(decoded, text)


def offending_runs(text: str) -> List[str]:
    """The runs of *text* this gate fails: letters of a non-Latin script, and
    Greek words (two or more Greek letters in a row). Escapes are decoded first.
    """
    if "\\" in text:
        text = decode_escapes(text)
    if text.isascii():
        return []
    runs: List[str] = []
    run: List[str] = []
    run_kind, letters = None, 0
    for ch in text + " ":  # the trailing space ends the last run
        if run and unicodedata.category(ch).startswith("M"):
            run.append(ch)  # a combining mark rides its letter
            continue
        kind = letter_kind(ch)
        if kind != run_kind:
            if run_kind == "foreign" or (run_kind == "greek" and letters > 1):
                runs.append("".join(run))
            run, run_kind, letters = [], kind, 0
        if kind is not None:
            run.append(ch)
            letters += 1
    return runs


def _spelling():
    """``american_spelling``: the words, and the reader that finds one in prose."""
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import american_spelling

    return american_spelling


def british(repo_dir: str, label: str, baseline: Optional[str] = None) -> List[str]:
    """One line for each file of *repo_dir* holding more British spellings than were
    frozen for it (in *baseline*, a path; the module's own by default): the file, the
    counts, and the words.

    Raises:
        subprocess.CalledProcessError: git could not list the repo.
    """
    spelling = _spelling()
    held, frozen = spelling.found(repo_dir, label), spelling.load_baseline(baseline).get(label, {})
    grown = spelling.over({rel: len(found) for rel, found in held.items()}, frozen, spelling.gone(repo_dir, frozen))
    lines = []
    for rel, (count, frozen) in grown.items():
        words = ", ".join(f"{old} -> {new} (line {line})" for line, _, old, new in held[rel][:8])
        more = ", ..." if count > 8 else ""
        lines.append(f"{label}/{rel}: {count} British spelling(s), {frozen} frozen: {words}{more}")
    return lines


def _hygiene():
    """``check_public_hygiene``, whose listing and reader this gate shares, so
    the two text gates judge one set of files, read one way."""
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import check_public_hygiene

    return check_public_hygiene


def _publishable_files(repo_dir: str) -> List[str]:
    """What ``git add -A`` would commit.

    Raises:
        subprocess.CalledProcessError: git could not list the repo.
    """
    return _hygiene().publishable_files(repo_dir)


def _exempt(label: str, rel: str) -> bool:
    if os.path.basename(rel).startswith(GENERATED_PREFIXES):
        return True
    return rel.startswith(VENDORED.get(label, ()))


def scan_repo(repo_dir: str, label: str) -> List[Finding]:
    """Every failing run in *repo_dir*'s publishable paths and text.

    Raises:
        subprocess.CalledProcessError: git could not list the repo.
    """
    findings = []
    read_text = _hygiene().read_text
    for rel in _publishable_files(repo_dir):
        if _exempt(label, rel):
            continue
        findings.extend(Finding(label, rel, None, run) for run in offending_runs(rel))
        text = read_text(os.path.join(repo_dir, rel))
        if text is None or (text.isascii() and "\\" not in text):
            continue
        for number, line in enumerate(text.split("\n"), 1):
            if line.isascii() and "\\" not in line:
                continue
            findings.extend(
                Finding(label, rel, number, run) for run in offending_runs(line)
            )
    return findings


def workspace_repos(workspace: str) -> List[str]:
    """The repos of *workspace*, as ``sync_workspace.repos`` reads them."""
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import sync_workspace

    return sync_workspace.repos(workspace)


def _repo_lines(repo_dir: str, label: str, baseline: Optional[str]) -> Tuple[List[str], List[str], str]:
    """One repo's findings and its spelling lines, as text, and why it could not be read
    ("" when it was): what a worker process hands back."""
    try:
        return [str(finding) for finding in scan_repo(repo_dir, label)], british(repo_dir, label, baseline), ""
    except subprocess.CalledProcessError as error:
        reason = (error.stderr or b"").decode("utf-8", "replace").strip()
        return [], [], f"git could not list {repo_dir}: {reason or error}"
    except OSError as error:  # no git on PATH
        return [], [], f"could not run git: {error}"
    except ValueError as error:  # the frozen counts are damaged: say so, never read them as none
        return [], [], str(error)


def _end_with_parent() -> None:
    """A worker's first act: end this process when the one that started it ends.

    A run killed outright (a timeout's kill: the Stop hook's, ``affected_gates``')
    shuts no pool down, and its workers then wait for good on a queue no one will
    fill: every worker holds the queue's writing end too, so none ever reads its
    end. This one watches the parent itself.
    """
    import multiprocessing
    import threading
    from multiprocessing.connection import wait

    parent = multiprocessing.parent_process()
    if parent is None:
        return

    def watch() -> None:
        wait([parent.sentinel])
        os._exit(1)

    threading.Thread(target=watch, name="end-with-parent", daemon=True).start()


def _pool(workers: int) -> ProcessPoolExecutor:
    """The pool the repos are read in, a process each, none outliving this run."""
    return ProcessPoolExecutor(max_workers=workers, initializer=_end_with_parent)


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # before -h: the docstring holds a star
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "repos", nargs="*", help="repo folders under the workspace (default: all)"
    )
    parser.add_argument("--workspace", default=WORKSPACE)
    args = parser.parse_args(argv)

    names = list(args.repos) or workspace_repos(args.workspace)
    if not names:  # nothing checked is not clean
        print(f"[english] no git repo under {args.workspace}")
        return 2
    dirs = [os.path.join(args.workspace, name) for name in names]
    for repo_dir in dirs:
        if not os.path.exists(os.path.join(repo_dir, ".git")):
            print(f"[english] not a git repo: {repo_dir}")
            return 2
    # Several repos are read side by side, a process each: one after another the
    # workspace takes about 29 s, past what the Stop hook gives a gate. The frozen
    # counts' path goes with the work, since a worker starts from this file anew.
    frozen = [_spelling().BASELINE] * len(names)
    if len(names) > 1:
        with _pool(min(len(names), os.cpu_count() or 2)) as pool:
            read = list(pool.map(_repo_lines, dirs, names, frozen))
    else:
        read = [_repo_lines(dirs[0], names[0], frozen[0])]
    findings: List[str] = []
    spellings: List[str] = []
    for found, lines, error in read:
        if error:
            print(f"[english] {error}")
            return 2
        findings.extend(found)
        spellings.extend(lines)

    if not findings and not spellings:
        print(f"[english] OK: no non-Latin letter, Greek word or new British spelling in {', '.join(names)}.")
        return 0
    for finding in findings:
        print(f"  {finding}")
    if findings:
        print(
            f"[english] FAIL: {len(findings)} run(s) of a non-Latin script or a Greek "
            "word. Rewrite them in English (see this script's docstring)."
        )
    for line in spellings:
        print(f"  {line}")
    if spellings:
        fix = "python m3trik/scripts/american_spelling.py " + " ".join(names)
        print(
            f"[english] FAIL: {len(spellings)} file(s) hold a British spelling that was not there when the "
            f"rule was frozen. Write the American one, or run `{fix}` (comments, docstrings, docs)."
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())

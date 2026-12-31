#!/usr/bin/python
# coding=utf-8
"""Name the function that owns an idiom to whoever writes that idiom by hand.

CODE_STANDARD section 6, unify over duplicate. A copy of a function's body is
found by its likeness (``check_dcc_twins.py --written-once``); one line that does
a primitive's work is too small for that, so each is named here: a row of
:data:`IDIOMS` is the code that gives it away, the function that owns it, and what
the owner does that the line does not. ``os.replace(`` fails on a file another
program is reading; ``ptk.FileUtils.replace_file`` waits for it.

Read: the ecosystem packages' own source (each ``<pkg>/<pkg>``), which is what can
call a library. Tests, comments and docstrings are not, nor is what runs where no
library can be imported (:data:`STANDALONE`). A place is ``<file>::<function>``, a
second one in the same function ``... #2``: a name, never a line number, so an edit
above it changes nothing. The owner's own body is no place.

Three answers to a finding:

1. Call the owner. Nearly always.
2. It must differ: say why in :data:`EXCEPTIONS`, under the idiom, keyed by the
   place, a numbered one its own (``<file>::*`` for a whole file). An entry that matches nothing fails, so
   the table cannot outlive the code it excuses.
3. It is older than its row: ``check_idioms_baseline.json`` freezes the places
   there were when the row was added. An idiom's frozen count only falls.
   ``--update`` drops the paid ones and follows one that moved (its function kept its
   name) or was renamed (in its file); it refuses any other new one.

Weighed first: ruff's ``banned-api`` names a call and what to use instead, which would
hold the rows that are one call, a third of them; the rest are shapes over several lines, and
its exceptions are comments in the code, with no frozen list that falls. Semgrep matches
shapes, but is a large install for one table and freezes by commit, not by place.

A row is worth adding when real copies were found, the owner does what they do not,
and the pattern was read against every match in the workspace with next to no false
alarm. Then ``--update`` freezes its places, once. A match that starts in a comment or
a string is no place. A pattern starts with literal
text (``os\\.replace``, never ``\\b`` or a group): the engine then skips to it, which
is what keeps a run of every package to a few seconds.

Usage:
    python check_idioms.py [--check] [pkg ...]   # exit 1 on a new place
    python check_idioms.py --update              # refreeze; a count only falls
"""

import ast
import fnmatch
import io
import json
import re
import sys
import tokenize
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Sequence, Tuple

SCRIPTS = Path(__file__).resolve().parent
WORKSPACE = SCRIPTS.parents[1]
BASELINE = SCRIPTS / "check_idioms_baseline.json"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_layers as layers  # noqa: E402  (its frozen list's reader and report)
import sync_workspace as sync  # noqa: E402  (the ecosystem set is declared once, there)

SKIP_DIRS = {"__pycache__", "test", "tests", "temp_tests"}
#: The function a place is given in a module caught half written.
UNPARSED = "<does not parse>"


#: Between two statements: blanks, and the comments among them.
_GAP = r"(?:\s|#[^\n]*)+"
#: What a ``with`` opens: its arguments, on one line or several.
_ARGS = r"\((?:[^()]|\([^()]*\))*\)"
#: Keywords of a call before the one looked for, whole parentheses passed over.
_KEYWORDS = r"(?:[^()]|" + _ARGS + r")*?"
#: A handler that keeps no error (``as e`` is said to someone) and tells no missing file
#: from a broken one: the owner does neither.
_HANDLED = r"\s*except (?:(?!FileNotFoundError)[\w.]+|\([\w., ]+\)):[^\n]*\n\s+(?:return|pass|continue|[\w.]+ =)"


class Idiom(NamedTuple):
    """One line people write by hand, and what already does it."""

    name: str
    #: Full public names, the usual one first; the test holds each to exist.
    owners: Tuple[str, ...]
    #: What the owner does that the line does not, to follow "which".
    why: str
    #: Any of these gives it away. Read over the whole file, so one may span lines.
    patterns: Tuple[str, ...]


IDIOMS: Tuple[Idiom, ...] = (
    Idiom(
        "replace",
        ("ptk.FileUtils.replace_file",),
        "waits out the moment another program holds the file, where Windows refuses a bare os.replace",
        (r"os\.replace\(", r"from os import [^\n]*\breplace\b"),
    ),
    Idiom(
        "json-write",
        ("ptk.FileUtils.write_json",),
        "encodes before it touches the file and moves the whole one into place, "
        "so neither a bad value nor a reader ever meets half a document",
        (
            r"open\((?:[^()]|\([^()]*\))*?(?<=[(\s=])[\"']wt?[\"'][^()]*\) as (\w+):" + _GAP
            + r"(?:json\.dump\(|\1\.write\(\s*json\.dumps\()",
            r"\.write_text\(\s*json\.dumps\(",
        ),
    ),
    Idiom(
        "json-read",
        ("ptk.FileUtils.read_json",),
        "gives the default for a file that is missing, held or not JSON alike",
        (
            r"try:" + _GAP + r"with [\w.]*open" + _ARGS + r" as (\w+):" + _GAP
            + r"(?:return|[\w.]+ =) json\.load\(\1\)\n(?:\s+return [^\n]*\n)?" + _HANDLED,
            r"try:" + _GAP + r"(?:return|[\w.]+ =) json\.loads\([^\n]*\.read_text\((?:encoding=[^\n]*)?\)\)\n" + _HANDLED,
        ),
    ),
    Idiom(
        "file-digest",
        ("ptk.FileUtils.file_digest",),
        "reads the file in blocks, so a large one is never held whole",
        (
            r"iter\(lambda: ?\w+\.read\([^\n]*\n\s*\w+\.update\(",
            r"hashlib\.\w+\([^\n]*(?:\bread_bytes|\.read)\(\)\)",
        ),
    ),
    Idiom(
        "same-file",
        ("ptk.FileUtils.is_same_file",),
        "asks the disk, so it also sees one file behind a link, a mapped drive and its UNC path",
        (
            r"normcase\(\s*(?:os\.path\.)?(?:abspath|normpath|realpath)\([^\n]*\)\s*\)"
            r"\s*[!=]=\s*(?:os\.path\.)?normcase\(",
        ),
    ),
    Idiom(
        "is-under",
        ("ptk.FileUtils.is_under",),
        "folds case and separators on both sides and answers False across drives, where commonpath raises",
        (
            r"\.startswith\(\s*[\w.]+\s*\+\s*os\.sep\s*\)",
            r"commonpath\(\s*\[[^\n]*\]\s*\)\s*[!=]=",
        ),
    ),
    Idiom(
        "open-folder",
        ("ptk.FileUtils.open_explorer", "ptk.FileUtils.reveal_in_file_manager"),
        "opens it on every platform, on Linux without handing the file manager the host's own libraries",
        (r"openUrl\(\s*(?:\w+\.)?QUrl\.fromLocalFile\(", r"os\.startfile\(", r"\[[\"'](?:xdg-open|explorer)[\"'],"),
    ),
    Idiom(
        "natural-sort",
        ("ptk.StrUtils.natural_sort_key",),
        "never compares a number with a text, and folds case where asked",
        (r"re\.split\(r?[\"']\(\\+d\+\)[\"']", r"re\.compile\(r?[\"']\(\\+d\+\)[\"']\)\.split\b"),
    ),
    Idiom(
        "union-find",
        ("ptk.IterUtils.group_linked", "ptk.IterUtils.group_by_shared", "ptk.MathUtils.connected_components"),
        "groups what is joined (by the joins, by what the items hold, or a dense mesh's vertices by array)",
        (
            r"while \w+\[(\w+)\] (?:!=|is not) \1:",
            r"if \w+\[(\w+)\] (?:!=|is not) \1:\s+\w+\[\1\] = ",
            r"\.setdefault\((\w+), \1\) (?:!=|is not) \1:",
        ),
    ),
    Idiom(
        "cross",
        ("ptk.MathUtils.cross_product",),
        "also takes three points and normalizes",
        # The second component after a comma: a 3x3 determinant holds the first alone.
        (r"\[1\]\s*\*\s*(\w+)\[2\]\s*-\s*(\w+)\[2\]\s*\*\s*\1\[1\]\s*,\s*\2\[2\]\s*\*\s*\1\[0\]",),
    ),
    Idiom(
        "matrix-product",
        ("ptk.MathUtils.matrix_product", "ptk.MathUtils.flat_matrix_product"),
        "multiplies nested rows of any size, and refuses two that do not meet (flat: two 4 x 4 of 16 numbers)",
        (
            # Both loops: a matrix by a vector holds the inner one alone.
            r"sum\(\s*\w+\[\w+\]\[(\w+)\]\s*\*\s*\w+\[\1\]\[(\w+)\]"
            r"\s+for\s+\1\s+in\s+range\(\d\)\s*\)\s+for\s+\2\s+in\b",
            # Two flat ones, from the 4 of the first's row on: "r * 4 + k]" and "4 * r + k]".
            r"4\s*(?:\*\s*\w+\s*)?\+\s*(\w+)\s*\]"
            r"\s*\*\s*\w+\[\s*(?:\1\s*\*\s*4|4\s*\*\s*\1)\b",
            r"4\s*\+\s*1\s*\]\s*\*\s*\w+\[\s*(?:4\s*\+\s*\w+|\w+\s*\+\s*4)\s*\]",
        ),
    ),
    Idiom(
        "srgb",
        ("ptk.Color.linear_from_srgb", "ptk.Color.srgb_from_linear", "ptk.ImgUtils.srgb_to_linear"),
        "holds the curve's constants (ImgUtils for images and arrays)",
        (r"\.04045\b", r"\.0031308\b"),
    ),
    Idiom(
        "undo-chunk",
        ("mtk.CoreUtils.undo_chunk",),
        "closes the chunk when its block raises; one left open takes every later edit into it",
        (r"undoInfo\(\s*openChunk\s*=",),
    ),
    Idiom(
        "world-matrix",
        ("mtk.XformUtils.set_object_matrix",),
        "sets the local matrix that comes to it: Maya redoes a world one as if nothing stood above the node",
        (
            r"cmds\.xform\((?=" + _KEYWORDS + r"\b(?:worldSpace|ws)=True)"
            r"(?=" + _KEYWORDS + r"\b(?:matrix|m)=(?!True))",
        ),
    ),
    Idiom(
        "frame-rate",
        ("btk.CoreUtils.frame_rate", "btk.CoreUtils.set_frame_rate"),
        "keeps the two numbers Blender holds a rate as together: a fractional one is both",
        (r"\.fps\)?\s*/\s*(?:float)?\(?\s*[\w.]+\.fps_base\b", r"\.fps_base\s*/", r"\.fps_base\s*=\s*[\w.]+\s*/"),
    ),
    Idiom(
        "busy-cursor",
        ("uitk.CursorManager.busy",),
        "takes back its own cursor, never one pushed after it, and stands aside for a dialog",
        (r"\.setOverrideCursor\(",),
    ),
)

#: Files that run where no library can be imported, by workspace-relative ``fnmatch`` pattern.
STANDALONE: Dict[str, str] = {
    "*/plugin_src/*": "runs inside another application's own Python",
    "pythontk/pythontk/net_utils/rpc/plugin_core.py": "is copied into those plugins (sync_rpc_core.py)",
    "tentacle/tentacle/tentacle_installer.py": "installs the libraries, so it runs without them",
}

#: ``{idiom: {"<file>::<function>" or "<file>::*": why this place cannot call the owner}}``.
#: Keep it short: a growing list says the owner lacks something, so add that there.
EXCEPTIONS: Dict[str, Dict[str, str]] = {
    "replace": {
        "pythontk/pythontk/core_utils/_held_file.py::*": "is the owner's own body",
        "pythontk/pythontk/core_utils/handoff/child_packages.py::ChildPackages.fetch": (
            "moves a folder nobody reads yet"
        ),
        "pythontk/pythontk/file_utils/temp_artifacts.py::CachedArtifact._promote_dir": (
            "moves folders, and puts the old one back when the new one cannot take its place"
        ),
        "pythontk/pythontk/file_utils/temp_artifacts.py::CachedArtifact._promote_dir #2": "the new folder's turn",
        "pythontk/pythontk/file_utils/temp_artifacts.py::CachedArtifact._promote_dir #3": "the old folder, put back",
        "uitk/uitk/_bootstrap.py::Bootstrap.capture_output": (
            "another instance holds the log for as long as it runs: it appends instead of waiting"
        ),
    },
    "file-digest": {
        "pythontk/pythontk/core_utils/engines/scene_export/material_record.py::MaterialFamilies._content_hash": (
            "is one digest over several files, with marks between them"
        ),
    },
    "cross": {
        "pythontk/pythontk/math_utils/quaternion.py::Quaternion.look_rotation": (
            "is one line of a module that imports nothing, so it can be carried elsewhere"
        ),
    },
    "is-under": {
        "pythontk/pythontk/core_utils/api_surface/api_surface.py::_ApiSurfaceInternal._keeps_on_disk": (
            "ranks below FileUtils in the layer order"
        ),
    },
    "same-file": {
        "pythontk/pythontk/core_utils/engines/lighting/light_rig.py::_LightRigInternal.same": (
            "compares any text of two statements, a path or not: there may be no file to ask"
        ),
        "pythontk/pythontk/core_utils/engines/scene_export/scene_tasks.py::SceneTasksBase.optimize_textures": (
            "asks whether the name the scene holds still names the file, not which file it is"
        ),
        "pythontk/pythontk/file_utils/file_dependencies.py::FileDependencies.written_here": (
            "a True lets a file be deleted, so a doubt must read as another file"
        ),
        "uitk/uitk/managers/_preset_migration.py::_PresetRootMigration._same_dir": (
            "is the fallback of a resolve() that also follows the links of a folder not made yet"
        ),
        "mayatk/mayatk/env_utils/scene_exporter/_task_textures.py::_TextureTasksMixin._point_texture": (
            "reads back whether the plug took the path as written, not which file it names"
        ),
        "mayatk/mayatk/node_utils/data_nodes.py::DataNodes._same_path": (
            "asks whether a record's spelling stands, which an alias of the folder changes"
        ),
        "tentacle/tentacle/slots/tools/texture_path_editor.py::TexturePathEditorSlots._validate_find_and_copy": (
            "runs on every edit of the form: asking the disk about a half-typed network path stalls it"
        ),
    },
    "union-find": {
        "pythontk/pythontk/core_utils/agent_instructions/_agent_instructions.py::AgentInstructions.duplicates.find": (
            "ranks below IterUtils in the layer order"
        ),
    },
    "srgb": {
        "pythontk/pythontk/img_utils/_color_space.py::*": "is the owner's own curve, for arrays",
    },
    "undo-chunk": {
        "mayatk/mayatk/audio_utils/batch.py::_BatchContext.__enter__": (
            "is a context manager itself: __exit__ closes it"
        ),
        "mayatk/mayatk/rig_utils/articulated_rig/grab_tool.py::ArticulatedRigGrab.press": (
            "stays open from the press to the release of one drag"
        ),
        "mayatk/mayatk/ui_utils/cancel_provider.py::MayaCancelProvider.begin": "closes in the provider's end",
    },
    "busy-cursor": {
        "uitk/uitk/managers/cursor_manager.py::*": "is the owner's own module",
    },
}


def exempt(path: str) -> bool:
    """Whether the workspace-relative *path* runs where no library can be imported."""
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in STANDALONE)


def sources(workspace: Path, package: str) -> Iterator[Tuple[str, str]]:
    """``(workspace-relative path, text)`` of each module of *package* that is held."""
    for file in sorted((workspace / package / package).rglob("*.py")):
        path = file.relative_to(workspace).as_posix()
        if SKIP_DIRS & set(path.split("/")[2:-1]) or exempt(path):
            continue
        try:
            yield path, file.read_text(encoding="utf-8-sig", errors="replace")
        except FileNotFoundError:  # removed since it was listed
            continue


class _Outline:
    """Where a module's functions, comments and strings are."""

    def __init__(self, text: str) -> None:
        #: ``(first line, last line, qualified name)``, an inner one after its outer.
        self.functions: List[Tuple[int, int, str]] = []
        #: ``(start, end)`` of each comment and string, each a ``(line, column)``.
        self._said: List[Tuple[Tuple[int, int], Tuple[int, int]]] = []
        self._outside = "<module>"
        try:
            self._walk(ast.parse(text), ())
            self._said = list(self._read(text))
        except (SyntaxError, ValueError, tokenize.TokenError):
            self._outside = UNPARSED

    @staticmethod
    def _read(text: str) -> Iterator[Tuple[Tuple[int, int], Tuple[int, int]]]:
        opened = []  # an f-string is one token up to Python 3.11, and several since
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            kind = tokenize.tok_name[token.type]
            if kind in ("COMMENT", "STRING"):
                yield token.start, token.end
            elif kind.endswith("STRING_START"):
                opened.append(token.start)
            elif kind.endswith("STRING_END"):
                yield opened.pop(), token.end

    def says(self, line: int, column: int) -> bool:
        """Whether what stands there is a comment's or a string's, not code."""
        return any(start <= (line, column) < end for start, end in self._said)

    def _walk(self, node: ast.AST, scope: Tuple[str, ...]) -> None:
        """Statements only: expressions are most of a tree, and hold no function but a lambda."""
        for field in ("body", "orelse", "finalbody", "handlers", "cases"):
            for child in getattr(node, field, ()):
                inner = scope
                if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    inner = (*scope, child.name)
                    if not isinstance(child, ast.ClassDef):
                        self.functions.append((child.lineno, child.end_lineno, ".".join(inner)))
                self._walk(child, inner)

    def function(self, line: int) -> str:
        """The innermost function that holds *line*, by its qualified name."""
        return next((name for first, last, name in reversed(self.functions) if first <= line <= last), self._outside)


def owns(idiom: Idiom, function: str) -> bool:
    """Whether *function* is, or sits in, one of *idiom*'s owners."""
    owners = (owner.split(".", 1)[1] for owner in idiom.owners)
    return any(function == owner or function.startswith(f"{owner}.") for owner in owners)


def places(
    workspace: Path = WORKSPACE,
    packages: Optional[Sequence[str]] = None,
    idioms: Sequence[Idiom] = IDIOMS,
) -> Dict[str, Dict[str, int]]:
    """``{idiom: {place: line}}`` over *packages* (default: the ecosystem set), the
    excepted and the frozen ones included."""
    compiled = [(idiom, [re.compile(pattern) for pattern in idiom.patterns]) for idiom in idioms]
    found: Dict[str, Dict[str, int]] = {idiom.name: {} for idiom in idioms}
    for package in packages or sync.ecosystem_packages():
        for path, text in sources(workspace, package):
            outline = None
            for idiom, patterns in compiled:
                starts = sorted({hit.start() for p in patterns for hit in p.finditer(text)})
                if not starts:
                    continue
                outline = outline or _Outline(text)
                lines = {
                    text.count("\n", 0, at) + 1: None  # one place a line, in order
                    for at in starts
                    if not outline.says(text.count("\n", 0, at) + 1, at - text.rfind("\n", 0, at) - 1)
                }
                for line in lines:
                    function = outline.function(line)
                    if owns(idiom, function):
                        continue
                    place, nth = f"{path}::{function}", 2
                    while place in found[idiom.name]:
                        place, nth = f"{path}::{function} #{nth}", nth + 1
                    found[idiom.name][place] = line
    return found


def exception(name: str, place: str, exceptions: Dict[str, Dict[str, str]]) -> Optional[str]:
    """The key of *exceptions* that excuses *place* from the idiom *name*, or None: its own
    (a second one in the function has its own too, ``... #2``), or its whole file's."""
    keys = (place, f"{place.split('::')[0]}::*")
    return next((key for key in keys if key in exceptions.get(name, ())), None)


def stale(
    found: Dict[str, Dict[str, int]], packages: Sequence[str], exceptions: Dict[str, Dict[str, str]]
) -> List[str]:
    """Each exception of a package in *packages* that excuses nothing in *found*."""
    used = {(name, exception(name, place, exceptions)) for name, held in found.items() for place in held}
    return [
        f'EXCEPTIONS["{name}"] "{key}"'
        for name, held in exceptions.items()
        for key in held
        if key.split("/")[0] in packages and (name, key) not in used
    ]


def advice(idiom: Idiom, line: int) -> str:
    """What to do about a new place of *idiom* on *line*, for whoever just wrote it."""
    owner, *others = idiom.owners
    also = f" (or {', '.join(others)})" if others else ""
    return (
        f"line {line}: call {owner}{also}, which {idiom.why}. A place that cannot says why in "
        f'EXCEPTIONS["{idiom.name}"], scripts/check_idioms.py'
    )


def baseline_file(workspace: Path = WORKSPACE) -> Path:
    """The baseline frozen from *workspace*: its own copy of this one."""
    return workspace / BASELINE.relative_to(WORKSPACE)


def write_baseline(frozen: Dict[str, List[str]], path: Path) -> None:
    """Write *frozen*, an idiom that is paid off included: its first freeze is its only free one."""
    doc = (
        "Places that wrote an idiom by hand before its row was added (check_idioms.py), by idiom. "
        "Shrink it: call the owner. --update drops the paid ones; a count never grows."
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = {name: sorted(held) for name, held in sorted(frozen.items())}
    path.write_text(json.dumps({"_doc": doc, **rows}, indent=1) + "\n", encoding="utf-8")


def refrozen(
    owed: Dict[str, List[str]], frozen: Dict[str, List[str]], packages: Sequence[str]
) -> Tuple[Dict[str, List[str]], List[str]]:
    """``(the new baseline, the places it refuses)``. A row's first freeze takes all; after
    it, a new place is taken only as a frozen one that :func:`moved`. An idiom with a
    refused one stays as it was, and so does a place of a package outside *packages* (not
    checked out)."""
    kept, refused = {}, []
    for name, held in owed.items():
        before = frozen.get(name)
        unseen = [place for place in before or () if place.split("/")[0] not in packages]
        new = [] if before is None else sorted(set(held) - set(before))
        followed = moved(new, sorted(set(before or ()) - set(held) - set(unseen)))
        kept[name] = before if len(followed) < len(new) else [*held, *unseen]
        refused += [f"{name}: {place}" for place in new if place not in followed]
    return kept, refused


def moved(new: Sequence[str], gone: Sequence[str]) -> Dict[str, str]:
    """``{a place of *new*: the one of *gone* it was}``, each used once: the same function in
    another file, else another function of the same file."""

    def parts(place: str) -> Tuple[str, str]:
        file, _, function = place.split(" #")[0].partition("::")
        return file, function.rsplit(".", 1)[-1]

    left, found = list(gone), {}
    for part in (1, 0):
        for place in new:
            was = next((old for old in left if parts(old)[part] == parts(place)[part]), None)
            if place not in found and was is not None:
                found[place] = was
                left.remove(was)
    return found


def main(
    argv: Optional[Sequence[str]] = None,
    idioms: Sequence[Idiom] = IDIOMS,
    exceptions: Dict[str, Dict[str, str]] = EXCEPTIONS,
) -> int:
    args = layers.arguments(__doc__, argv, update="refreeze; an idiom's count only falls")
    packages = [
        package for package in sync.ecosystem_packages()
        if package in (args.packages or [package]) and (args.workspace / package / package).is_dir()
    ]
    if not packages:
        if not args.packages:  # a run that read nothing is not a pass
            print(f"[FAIL] nothing to read: {args.workspace} holds no package of the ecosystem set")
            return 1
        print("Idioms: none of these packages is in the ecosystem set.")
        return 0

    rows = {idiom.name: idiom for idiom in idioms}
    found = places(args.workspace, packages, idioms)
    owed = {name: [place for place in held if not exception(name, place, exceptions)] for name, held in found.items()}
    broken = sorted({place.split("::")[0] for held in owed.values() for place in held if UNPARSED in place})
    for path in broken:
        print(f"[FAIL] {path} does not parse, so its places have no name: mend it, then run this again")
    if broken:
        return 1
    # The table describes this workspace: a fixture of another holds none of its files.
    unused = stale(found, packages, exceptions) if args.workspace.resolve() == WORKSPACE else []
    for key in unused:
        print(f"[FAIL] {key} excuses nothing: delete it")
    file = baseline_file(args.workspace)
    frozen = layers.load_baseline(file)
    if args.update:
        kept, refused = refrozen(owed, frozen, packages)
        write_baseline(kept, file)
        for place in refused:
            print(f"[FAIL] {place} is new, so its idiom is not refrozen: call the owner")
        print(f"[WROTE] {file}: {sum(map(len, kept.values()))} frozen place(s)")
        return 1 if refused or unused else 0

    judged = {
        name: [place for place in frozen.get(name, ()) if place.split("/")[0] in packages] for name in owed
    }
    new = layers.compare(owed, judged, lambda name, place: advice(rows[name], found[name][place]))
    if any(
        moved(sorted(set(owed[name]) - set(held)), sorted(set(held) - set(owed[name]))) for name, held in judged.items()
    ):
        print("A place that only moved, or whose function was renamed, is refrozen by --update.")
    return 1 if new or unused else 0


if __name__ == "__main__":
    sys.exit(main())

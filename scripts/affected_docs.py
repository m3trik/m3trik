#!/usr/bin/python
# coding=utf-8
"""Which docs describe the code a change touched? Name them, while the change is fresh.

A page goes wrong unseen when the code it restates changes and nothing points at the
page: a value, a behavior, a list kept by hand. No static check sees it, since the
text still parses and its links still resolve (the docs sweep of 2026-12-11: of some
35 corrections, one was a name a check could have resolved). So this adds no check.
It reads what a change touched and names the docs that describe it, for the turn that
made the change to read against it; ``affected_gates.py`` prints its line.

    affected_docs.py <files>              the docs that describe what these files' change touched
    affected_docs.py <files> --since REF  the change read from REF to the working tree
    affected_docs.py --repo NAME --since REF --unedited
                                          a release's: every code file of the repo changed since
                                          REF, less the pages that changed since it too
    affected_docs.py --unreached          a sweep's: the docs no code change can name, which
                                          only a read holds to the code

**What a change touched.** Each definition a changed line lies in: in Python the
top-level function, class or assignment, and a class's member (from the syntax tree);
in another language the nearest declaration above the line (:data:`DECLARATIONS`).
The change is the working tree against ``HEAD``; a file with nothing uncommitted is
read from the last commit that changed it, so a turn that committed is still answered.

**Which docs describe it.** A doc is listed when its code spans name a changed
definition (one word in one case, ``docs`` or ``CAP``, only beside its file's name: any
page may hold it); a changed member and its class; a class whose member changed, twice
or more; the file itself; or three of the names the file defines (a new definition is in
no doc yet, and the docs that describe its file are where it belongs). So is a page
the file itself names (a tool's ``DOCS_URL``), a page of its repo with a section headed
by a folder that holds it (``## anim_utils``) or that writes the path of the folder it
is in (``engines/shots/manifest/mapping/``; :data:`BROAD` files at most), and one named for the file or for a
folder that holds it, as a tool's page is for its module: it restates the tool and
names none of its code (a longer name its folder's leads too: a tool's formats page).
A page of another repo counts the code's names it holds, and its own name, only where its
repo is built on the code's (its ``pyproject.toml``, through any depth): beside or above
it, a shared name is chance, unless the page writes the file's path or the file names the
page. A name that only takes another's as its own (``Qt = QtCore.Qt``) is no definition.
Ranked by how much they name, then by how near the code they sit, capped at
:data:`CAP`. Docs, records (changelogs), archives, pack copies and generated files are never
listed, and a test's change lists none (a test runner's does: its README restates it).

**Built from.** Which docs are generated or vendored is ``check_docs``'s, what each repo is
built on ``check_layers``'s. pythontk's readers answer other questions: ``ptk.DocAudit``
resolves a page's fenced examples against the live packages (whether a name exists, not
which pages name a changed one), and ``ptk.ApiSurface.read`` keeps a package's public
names, each with the line it starts at. A change needs every definition of one file, a
private one too (pages restate them), with the lines each spans, in the text git holds
before the change as in the new one, and in C#, PowerShell and JavaScript as well: so this
reads each file's syntax tree, or its declarations, itself.
"""
import argparse
import ast
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

SCRIPTS = Path(__file__).resolve().parent
WORKSPACE = SCRIPTS.parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_docs  # noqa: E402  (which docs are generated or vendored is declared once, there)
import check_layers  # noqa: E402  (what each repo is built on is read once, there)

#: The most docs one answer names: a list longer than a glance is not read.
CAP = 5
#: How many files' changes are read from git at once.
READERS = 16
#: The most names shown beside a doc.
SHOWN = 3
#: File names that say nothing without their folder: every package has one.
GENERIC = frozenset(
    "__init__.py __main__.py conftest.py setup.py main.py utils.py index.js "
    "pyproject.toml requirements.txt package.json setup.cfg manifest.in .gitignore license".split()
)
#: Folders whose docs are never listed: parked pages and copies written by a generator.
PARKED = frozenset({"archive", ".archive", ".agents", ".claude", "node_modules"})
#: A language's declarations, by suffix: what opens a type, and what opens a member of one.
_CS_MEMBER = re.compile(
    r"^\s*(?:\[[^\]]*\]\s*)*(?:public|internal|protected|private|static|override|virtual|abstract|const|readonly)\b"
    r"[^;{=(]*?\b([A-Za-z_]\w*)\s*(?:\(|=>|=|\{|;|$)"
)
DECLARATIONS = {
    ".cs": (re.compile(r"\b(?:class|struct|interface|enum|record)\s+([A-Za-z_]\w*)"), _CS_MEMBER),
    ".ps1": (re.compile(r"^\s*function\s+([\w-]+)", re.I), None),
    ".psm1": (re.compile(r"^\s*function\s+([\w-]+)", re.I), None),
    ".js": (re.compile(r"\b(?:class|function)\s+([A-Za-z_$][\w$]*)"), None),
    ".ts": (re.compile(r"\b(?:class|function|interface)\s+([A-Za-z_$][\w$]*)"), None),
}
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)
_CODE = re.compile(r"```.*?```|`[^`\n]+`", re.S)
#: A name in a code span: never a part of a path or of a hyphenated word (`docs/guide.md`, `--check`).
_IDENT = re.compile(r"(?<![\w/\\-])[A-Za-z_]\w*(?![\w/\\-])")
_HYPHENATED = re.compile(r"[A-Za-z]\w*(?:-[A-Za-z]\w*)+")


@dataclass(frozen=True)
class Definition:
    """One definition of a file: a top-level name (*member* empty) or a member of one, and its lines."""

    owner: str
    member: str
    first: int
    last: int


@dataclass(frozen=True)
class Described:
    """A doc that describes what changed, and the changed names it uses (none: it describes the file)."""

    doc: str
    names: Tuple[str, ...]
    score: int


def _git(repo: Path, *args: str) -> Optional[str]:
    """Git's answer in *repo*, or ``None`` where it has none."""
    try:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def _python(text: str) -> Optional[List[Definition]]:
    """A Python file's definitions from its syntax tree, or ``None`` where it does not parse."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None

    def first(node) -> int:
        return min([node.lineno, *(item.lineno for item in getattr(node, "decorator_list", ()))])

    def assigned(node) -> List[str]:
        """The names *node* assigns: none that only takes another's name as its own (``Qt = QtCore.Qt``)."""
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        value = node.value
        borrowed = value.attr if isinstance(value, ast.Attribute) else getattr(value, "id", None)
        return [target.id for target in targets if isinstance(target, ast.Name) and target.id != borrowed]

    named = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    found = []
    for node in tree.body:
        if isinstance(node, named):
            found.append(Definition(node.name, "", first(node), node.end_lineno))
            for child in node.body if isinstance(node, ast.ClassDef) else ():
                if isinstance(child, named):
                    found.append(Definition(node.name, child.name, first(child), child.end_lineno))
                elif isinstance(child, (ast.Assign, ast.AnnAssign)):
                    found += [Definition(node.name, name, child.lineno, child.end_lineno) for name in assigned(child)]
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            found += [Definition(name, "", node.lineno, node.end_lineno) for name in assigned(node)]
    return found


def _declared(text: str, suffix: str) -> List[Definition]:
    """A file's definitions by its language's declarations: each runs to the next one."""
    owner_at, member_at = DECLARATIONS.get(suffix, (None, None))
    if owner_at is None:
        return []
    lines = text.splitlines()
    opened = []  # (owner, member, line)
    owner = ""
    for number, line in enumerate(lines, 1):
        line = line.split("//", 1)[0]  # prose ("the record names each node") declares nothing
        if line.lstrip().startswith(("*", "/*", "#")):
            continue
        match = owner_at.search(line)
        if match:
            owner = match.group(1)
            opened.append((owner, "", number))
        elif owner and member_at is not None:
            match = member_at.match(line)
            if match:
                opened.append((owner, match.group(1), number))
    found = []
    for index, (name, member, number) in enumerate(opened):
        later = [at for other, part, at in opened[index + 1 :] if not member or not part or other != name or part]
        if member:
            last = (later[0] - 1) if later else len(lines)
        else:
            nexts = [at for _, part, at in opened[index + 1 :] if not part]
            last = (nexts[0] - 1) if nexts else len(lines)
        found.append(Definition(name, member, number, last))
    return found


def definitions(text: str, suffix: str) -> List[Definition]:
    """The definitions of a file of *suffix* holding *text*."""
    if suffix == ".py":
        parsed = _python(text)
        return parsed if parsed is not None else []
    return _declared(text, suffix)


def touched(found: List[Definition], lines: Set[int]) -> Set[Tuple[str, str]]:
    """Each ``(owner, member)`` of *found* a line of *lines* lies in: the member where one holds it."""
    hit = set()
    for line in lines:
        inside = [item for item in found if item.first <= line <= item.last]
        members = [item for item in inside if item.member]
        for item in members or inside:
            hit.add((item.owner, item.member))
    return hit


def change(repo: Path, rel: str, since: Optional[str] = None) -> Optional[Tuple[str, str, Set[int], Set[int]]]:
    """A file's change as ``(old text, new text, old lines changed, new lines changed)``:
    the working tree against *since*, or against ``HEAD``, or, with nothing uncommitted,
    the last commit that changed it. ``None`` where git knows no change of it."""
    path = repo / rel
    head = None
    if since:
        base = since
    else:
        dirty = _git(repo, "status", "--porcelain", "--", rel)
        if dirty is None:
            return None
        if dirty.strip():
            base = "HEAD"
        else:
            head = (_git(repo, "log", "-1", "--format=%H", "--", rel) or "").strip()
            if not head:
                return None
            base = head + "~1"
    if head:
        new = _git(repo, "show", f"{head}:{rel}") or ""
    else:
        try:
            new = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        except OSError:
            return None
    old = _git(repo, "show", f"{base}:{rel}") or ""
    diff = _git(repo, "diff", "-U0", base, *([head] if head else []), "--", rel)
    old_lines, new_lines = set(), set()
    for match in _HUNK.finditer(diff or ""):
        start, count = int(match.group(1)), int(match.group(2) or 1)
        old_lines.update(range(start, start + count))
        start, count = int(match.group(3)), int(match.group(4) or 1)
        new_lines.update(range(start, start + count))
    if not old_lines and not new_lines:
        if old or not new:
            return None
        new_lines = set(range(1, new.count("\n") + 2))  # a file git holds no earlier text of: all of it
    return old, new, old_lines, new_lines


def _relative(raw: str, workspace: Path) -> Optional[str]:
    path = Path(raw)
    if not path.is_absolute():
        path = workspace / path
    try:
        return path.resolve().relative_to(workspace.resolve()).as_posix()
    except (OSError, ValueError):
        return None


def _is_code(rel: str) -> bool:
    """Whether *rel* is a file whose change a doc can describe: no doc, and no test (by
    its name: a tests folder's other files are its runner and helpers, which docs restate)."""
    name = Path(rel).name.lower()
    return not (name.endswith(".md") or name.startswith("test_") or name.endswith("tests.cs"))


def _repos(workspace: Path) -> List[Path]:
    try:
        return [path for path in sorted(workspace.iterdir()) if (path / ".git").exists() and path.name not in PARKED]
    except OSError:
        return []


def docs(workspace: Path = WORKSPACE) -> Dict[str, Tuple[Counter, str]]:
    """Each hand-written doc of the workspace's repos, by its path: the names its code
    spans hold, counted, and its whole text. A license is no doc."""

    def of(repo: Path) -> List[str]:
        listed = _git(repo, "ls-files", "-z", "-co", "--exclude-standard", "--", "*.md") or ""
        vendored = check_docs.WS_VENDORED.get(repo.name, ())
        generated = check_docs.WS_GENERATED_PATHS.get(repo.name, set())
        kept = []
        for rel in filter(None, listed.split("\0")):
            parts = rel.split("/")
            name = parts[-1].lower()
            if name == "changelog.md" or name in check_docs.WS_GENERATED_NAMES or name.startswith(("parity_", "license")):
                continue
            if rel in generated or PARKED.intersection(parts) or any(rel.startswith(prefix) for prefix in vendored):
                continue
            kept.append(rel)
        return kept

    repos = _repos(workspace)
    found = {}
    with ThreadPoolExecutor(max_workers=max(1, len(repos))) as pool:
        for repo, names in zip(repos, pool.map(of, repos)):
            for rel in names:
                try:
                    text = (repo / rel).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                code = " ".join(_CODE.findall(text))
                found[f"{repo.name}/{rel}"] = (Counter(_IDENT.findall(code)) + Counter(_HYPHENATED.findall(code)), text)
    return found


def _names_file(text: str, rel: str, doc: str, workspace: Optional[Path] = None) -> int:
    """How often the page *doc* (its *text*) names the file *rel*: by its folder and name, or
    by its name alone where that says enough: in the file's own repo, or beside that
    repo's name (another repo's page that names ``pyproject.toml`` means its own).

    A path is read with the folders the page wrote before it, a web address's too (how a
    page of another repo links code): one that leads elsewhere (``uitk/tests/conftest.py``)
    is another file, and one every package has (``tests/run_tests.py``), written by a
    page whose own repo has it, is that repo's."""
    path = Path(rel)
    parent, base, repo = path.parent.name, path.name, path.parts[0]
    home, inner = doc.split("/")[0], rel.partition("/")[2]
    if parent:
        full = text.count(f"{parent}.{path.stem}") if path.suffix == ".py" else 0
        tail = f"{parent}/{base}"
        for found in re.finditer(rf"(?<![\w.~-])(?:[\w.~-]+/)*{re.escape(tail)}(?!\w)", text) if tail in text else ():
            written = re.sub(r"(?:blob|tree)/[\w.-]+/", "", re.sub(r"^(?:\.{1,2}/)+", "", found.group(0)))
            if written == rel or written.endswith("/" + rel):
                full += 1
            elif rel.endswith("/" + written):  # no repo written: the page's own, where it has the file
                full += int(home == repo or workspace is None or not (workspace / home / inner).is_file())
        if full:
            return full
    if base.lower() in GENERIC or base not in text:  # the plain search first: this runs per page and file
        return 0
    alone = len(re.findall(rf"(?<![\w/-]){re.escape(base)}(?!\w)", text))  # after a folder it is a path, read above
    if alone and (home == repo or re.search(rf"(?<!\w){re.escape(repo)}(?!\w)", text) is not None):
        return alone
    return 0


def _common(name: str) -> bool:
    """Whether *name* is a word any page may hold without meaning this code: one word in
    one case (``docs``, ``run``, ``CAP``), or a dunder. Such a name counts only in a doc
    that names its file; a member is read with its class, so it is never asked."""
    return name.startswith("__") or ("_" not in name.strip("_") and (name.islower() or name.isupper()))


def _stem(name: str) -> str:
    """A name as a page and a folder share it: lower case, no separators, singular."""
    plain = re.sub(r"[^a-z0-9]", "", name.lower())
    return plain[:-1] if plain.endswith("s") and len(plain) > 5 else plain


#: Page, section and folder names that say nothing of which code a page describes.
COMMON = frozenset(
    _stem(word)
    for word in "readme agents claude index utils core tools docs editor runtime tests scripts features reference "
    "design setup structure architecture examples troubleshooting changelog "
    "configuration overview usage installation requirements notes links steps".split()
)


#: Letters a folder's name needs before a longer page name it leads counts as its own.
LEAD = 8


def _named_for(doc: str, rel: str) -> bool:
    """Whether the page *doc* is named for the file *rel* or for a folder that holds it
    (in another repo: the folder it is in), as a tool's page is for its module. A longer
    name that a folder's leads counts too (``scene_exporter_presets`` for ``scene_exporter/``)."""
    page = _stem(Path(doc).stem)
    if len(page) < 5 or page in COMMON:
        return False
    path = Path(rel)
    folders = {_stem(part) for part in (path.parts[1:-1] if doc.split("/")[0] == path.parts[0] else path.parts[-2:-1])}
    if page == _stem(path.stem) or page in folders:
        return True
    return any(len(folder) >= LEAD and folder not in COMMON and page.startswith(folder) for folder in folders)


#: A heading that is one name or path and nothing else: a section named for the code it describes.
_HEADING = re.compile(r"^#{2,6}[ \t]+`?([\w./-]+?)/?`?[ \t]*$", re.M)


def _sections(text: str) -> Dict[str, str]:
    """A page's sections that are headed by one name, each by its stem (``## anim_utils``)."""
    found = {}
    for heading in _HEADING.findall(text):
        stem = _stem(heading.rsplit("/", 1)[-1])
        if len(stem) >= 5 and stem not in COMMON:
            found.setdefault(stem, heading)
    return found


#: A folder's path as a page writes it: two folders or more, closed by a slash, no file after it.
_FOLDER = re.compile(r"(?<![\w.~/-])((?:[\w.~-]+/){2,})(?![\w.~<{*$-])")


#: Files past which a folder is a place, not a part: a page that cites it describes none of them in particular.
BROAD = 20


def _is_part(folder: Path, sizes: Dict[Path, int]) -> bool:
    """Whether *folder* holds few enough files (``.meta`` aside) for a page citing it to describe each."""
    if folder not in sizes:
        try:
            sizes[folder] = sum(1 for entry in folder.iterdir() if entry.is_file() and entry.suffix != ".meta")
        except OSError:
            sizes[folder] = 0
    return sizes[folder] <= BROAD


def _folders(text: str) -> Set[str]:
    """The folders a page writes by their paths (``../pkg/engines/mapping/``), from the first real folder on."""
    return {re.sub(r"^(?:\.{1,2}/)+", "", written).rstrip("/") for written in _FOLDER.findall(text)}


def _named_by(code: str, doc: str, repo: str, addresses: Counter) -> bool:
    """Whether the file's text *code* names the page *doc* by its path in its repo (a tool's
    ``DOCS_URL``): a page of the file's own repo, the one page at that path, or one written
    with its repo (``<repo>/docs/x.md``, a GitHub address). A page at its repo's root
    (``README.md``) and a docs index (every repo has one) are named by any file."""
    home, _, inner = doc.partition("/")
    if "/" not in inner or inner.lower().endswith("/readme.md") or inner not in code:
        return False
    if home == repo or addresses[inner] == 1:
        return True
    return re.search(rf"(?<!\w){re.escape(home)}/(?:blob/[\w.-]+/)?{re.escape(inner)}", code) is not None


def _shared(doc: str, rel: str) -> int:
    """How many leading folders *doc* and *rel* share: a doc beside the code describes it first."""
    count = 0
    for left, right in zip(doc.split("/")[:-1], rel.split("/")[:-1]):
        if left != right:
            break
        count += 1
    return count


def _edited(workspace: Path, doc: str, home: str, since: str) -> bool:
    """Whether the page *doc* changed since the commit *since* of the repo *home*: git's own
    answer for a page of that repo; for another repo's, an uncommitted edit or a later commit."""
    repo, _, inner = doc.partition("/")
    if repo == home:
        return bool((_git(workspace / repo, "diff", "--name-only", since, "--", inner) or "").strip())
    if (_git(workspace / repo, "status", "--porcelain", "--", inner) or "").strip():
        return True
    stamp = (_git(workspace / home, "log", "-1", "--format=%ct", since) or "").strip()
    last = (_git(workspace / repo, "log", "-1", "--format=%ct", "--", inner) or "").strip()
    return stamp.isdigit() and last.isdigit() and int(last) > int(stamp)


def describe(
    files: Sequence[str] = (),
    workspace: Path = WORKSPACE,
    since: Optional[str] = None,
    cap: int = CAP,
    repo: Optional[str] = None,
    unedited: bool = False,
) -> List[Described]:
    """The docs that describe what the change of *files* touched, the most telling first, *cap* at most.

    With *repo* and *since*, the files are every one of that repo that changed since the
    commit (a release's change); *unedited* leaves out the pages that changed since it too."""
    if repo and since:
        listed = _git(workspace / repo, "diff", "--name-only", since) or ""
        files = [*files, *(f"{repo}/{name}" for name in listed.split("\n") if name)]
    found = _describe(files, workspace, since, cap if not unedited else 10**6)
    if unedited and since and found:
        home = repo or (_relative(files[0], workspace) or "").partition("/")[0]
        found = [item for item in found if not _edited(workspace, item.doc, home, since)]
    return found[: max(0, cap)]


def _describe(files: Sequence[str], workspace: Path, since: Optional[str], cap: int) -> List[Described]:
    asked = []  # (repo name, the file's path, its path in the repo)
    for raw in files:
        rel = _relative(raw, workspace)
        if rel is None or "/" not in rel or not _is_code(rel):
            continue
        repo, _, inner = rel.partition("/")
        if (workspace / repo / ".git").exists() and (repo, rel, inner) not in asked:
            asked.append((repo, rel, inner))
    if not asked:
        return []
    # Git answers one file in a few calls: side by side, so a change of many files costs seconds.
    with ThreadPoolExecutor(max_workers=min(READERS, len(asked))) as pool:
        reads = list(pool.map(lambda item: change(workspace / item[0], item[2], since), asked))
    changes = []  # (repo name, path, changed (owner, member), every owner the file defines, its text)
    for (repo, rel, inner), read in zip(asked, reads):
        if read is None:
            continue
        old, new, old_lines, new_lines = read
        suffix = Path(inner).suffix.lower()
        before, after = definitions(old, suffix), definitions(new, suffix)
        hit = touched(before, old_lines) | touched(after, new_lines)
        changes.append((repo, rel, hit, {item.owner for item in before + after if not item.member}, new))
    return rank(changes, workspace, cap)


@dataclass(frozen=True)
class _Change:
    """One changed file, and what a page is weighed against for it."""

    repo: str
    rel: str
    hit: Sequence[Tuple[str, str]]  # the (owner, member) pairs its change touched
    owners: Sequence[str]  # every top-level name the file defines
    text: str  # the file's text where it is known: a page it names describes it
    folders: Set[str]  # the folders that hold it, below its repo's own: a section of its repo's page may be headed by one
    inside: Set[str]  # the folder it is in, as any page of its repo may write it: by two of its last folders or more
    by_place: bool  # a tests folder's file (a runner, a fixture writer) is described only where a page names it

    @classmethod
    def of(cls, repo: str, rel: str, hit: Sequence, owners: Sequence, text: str = "") -> "_Change":
        parts = rel.split("/")[:-1]
        return cls(
            repo,
            rel,
            hit,
            owners,
            text or "",
            folders={_stem(part) for part in parts[1:]} - {_stem(repo)},
            inside={"/".join(parts[at:]) for at in range(len(parts) - 1)},
            by_place="tests" not in [part.lower() for part in parts],
        )


def rank(changes: Sequence[tuple], workspace: Path = WORKSPACE, cap: int = CAP) -> List[Described]:
    """The docs that describe *changes*, each ``(repo, the file's path, the (owner, member)
    pairs its change touched, every top-level name the file defines)``, then the file's
    text where it is known (a page it names describes it)."""
    if not changes:
        return []
    changed = [_Change.of(*change) for change in changes]
    pages = docs(workspace)
    addresses = Counter(doc.partition("/")[2] for doc in pages)
    scores, shown, sizes = Counter(), {}, {}
    # What each repo is built on, as its pyproject declares: a page shares a name with code above or beside it by chance.
    below = check_layers.ecosystem_closure(workspace, [repo.name for repo in _repos(workspace)])
    for doc, (names, text) in pages.items():
        sections, written, home = _sections(text), _folders(text), doc.split("/")[0]
        for file in changed:
            own = home == file.repo
            built_on = own or file.repo in below.get(home, ())  # else the page's names and title match the file's by chance
            named = _names_file(text, file.rel, doc, workspace)
            titled = file.by_place and built_on and _named_for(doc, file.rel)
            linked = _named_by(file.text, doc, file.repo, addresses)
            beside = bool(named or titled or linked)  # the page is about this file: a common word in it means the file's
            spoken = built_on or beside  # the names its code spans share with the file are the file's
            used = Counter()
            if file.by_place and own:
                used.update({sections[stem]: 2 for stem in file.folders.intersection(sections)})
                if file.inside.intersection(written) and _is_part((workspace / file.rel).parent, sizes):
                    used[Path(file.rel).parent.name + "/"] += 2
            for owner, member in file.hit if spoken else ():
                if not names[owner] or (_common(owner) and not beside):
                    continue
                if not member:
                    used[owner] += 3 * min(names[owner], 10)
                elif len(member) > 2 and names[member]:
                    used[f"{owner}.{member}"] += 3 * min(names[member], 10)
                elif names[owner] > 1:
                    used[owner] += min(names[owner], 5)
            defined = sum(1 for owner in file.owners if names[owner] and not _common(owner)) if spoken else 0
            if not (used or beside or defined >= 3):
                continue
            scores[doc] += sum(used.values()) + defined + 2 * min(named, 4) + 4 * titled + 5 * linked + _shared(doc, file.rel)
            shown.setdefault(doc, Counter()).update(used)
    ranked = sorted(scores, key=lambda doc: (-scores[doc], doc))[: max(0, cap)]
    return [Described(doc, tuple(name for name, _ in sorted(shown[doc].items(), key=lambda item: (-item[1], item[0]))), scores[doc]) for doc in ranked]


#: Words under which a page is a stub (it points at another file) and has nothing to hold to the code.
STUB = 50


def unreached(workspace: Path = WORKSPACE) -> List[Tuple[str, int]]:
    """The docs no code change can name, each with its word count, the longest first: a
    page that restates behavior and names none of its code, which only a read holds to
    it. Every tracked code file is read as changed whole; a stub is no doc."""
    pages = docs(workspace)
    changes = []
    for repo in _repos(workspace):
        for inner in filter(None, (_git(repo, "ls-files", "-z") or "").split("\0")):
            rel = f"{repo.name}/{inner}"
            if not _is_code(rel):
                continue
            suffix, text = Path(inner).suffix.lower(), ""
            if suffix == ".py" or suffix in DECLARATIONS:  # another file names a page by its own name alone
                try:
                    text = (repo / inner).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    pass
            found = definitions(text, suffix) if text else []
            changes.append((repo.name, rel, {(item.owner, item.member) for item in found}, {item.owner for item in found if not item.member}, text))
    named = {item.doc for item in rank(changes, workspace, len(pages))}
    left = ((doc, len(text.split())) for doc, (_, text) in pages.items() if doc not in named)
    return sorted((item for item in left if item[1] >= STUB), key=lambda item: (-item[1], item[0]))


def line(found: Sequence[Described]) -> str:
    """*found* as one line for a check's output, or nothing where there is none."""
    if not found:
        return ""
    parts = [f"{item.doc} ({', '.join(item.names[:SHOWN]) or 'the file'})" for item in found]
    return "docs that describe what changed (read each against the change): " + "; ".join(parts)


def main(argv: Optional[Sequence[str]] = None, workspace: Path = WORKSPACE) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="*", help="the changed files, absolute or relative to the workspace")
    parser.add_argument("--since", help="read the change from this commit to the working tree")
    parser.add_argument("--repo", help="with --since: every file of this repo that changed since the commit")
    parser.add_argument("--unedited", action="store_true", help="with --since: only the pages that did not change since it")
    parser.add_argument("--cap", type=int, default=None, help=f"the most docs to name (default {CAP}; a repo's: {4 * CAP})")
    parser.add_argument("--unreached", action="store_true", help="list the docs no code change can name, longest first")
    args = parser.parse_args(argv)
    if args.unreached:
        if args.files or args.repo or args.since or args.unedited:
            parser.error("--unreached reads every code file: it takes no files and no commit")
        left = unreached(workspace)
        head = "docs no code change names (only a read holds them to the code), by their words:"
        print("\n".join([head, *(f"  {words:>6}  {doc}" for doc, words in left)]) if left else "Some code change names every doc.")
        return 0
    if not args.files and not (args.repo and args.since):
        parser.error("name the changed files, or a repo and the commit to read it from (--repo, --since)")
    cap = args.cap if args.cap is not None else (4 * CAP if args.repo else CAP)
    found = describe(args.files, workspace, args.since, cap, args.repo, args.unedited)
    if args.repo:  # a release's list is read down, not across
        print("\n".join(["docs that describe what changed (read each against the change):", *(f"  {item.doc} ({', '.join(item.names[:SHOWN]) or 'the file'})" for item in found)]) if found else "No doc describes what these changes touched.")
    else:
        print(line(found) or "No doc describes what these changes touched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

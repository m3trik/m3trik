#!/usr/bin/python
# coding=utf-8
"""Keep every embedded passage and package table equal to its source, and splice marker blocks for every generator.

A passage two pages need is written once, in the section that owns it, and copied into the other page between
markers (DOCS_STANDARD section 8, *Declared once*)::

    <!-- embed:docs/USER_GUIDE.md#quick-start -->
    ...the owner's section, written here...
    <!-- /embed -->

The path is the owner's, relative to its repo; the fragment is its heading's GitHub anchor. The copy is the
section's body (below its heading, to the next heading of its level or above), its relative links re-based for
where it lands, and made absolute where it lands on its repo's front page (the file its ``pyproject`` names as
``readme``, which PyPI shows too). A hand edit or a stale copy fails ``--check``.

A front page's table of subpackages is their maps (DOCS_STANDARD section 5, *Package map*)::

    <!-- map:<package> -->                 a row per public subpackage, or the paths after a colon, * any one name:
    <!-- map:<package>:a_utils,a_utils/* -->
    <!-- /map -->

A row is the first paragraph of the subpackage's docstring, and a page it names by title (:func:`titled_pages`) is
linked at its first mention (:func:`link_titles`). A map edited on the page fails ``--check``: its docstring is where
it is edited.

:func:`markers` and :func:`splice` are the one parser and splice of every ``<kind>:<name>`` block: both kinds here,
``diagram:`` (``generate_readme_diagrams.py``) and ``help:`` (``sync_tool_help.py``), each generator keeping the
check of its own source.

    python m3trik/scripts/sync_doc_blocks.py            # write the blocks
    python m3trik/scripts/sync_doc_blocks.py --check    # exit 1 on a block that differs or cannot be drawn
"""
import argparse
import ast
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

WORKSPACE = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parent
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,}).*?^ {0,3}\1", re.M | re.S)
CODE_SPAN = re.compile(r"(`+)(?!`)(?:(?!\n[ \t]*\n).)*?(?<!`)\1(?!`)", re.S)  # a span ends with its paragraph
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.M)
RULE = re.compile(r"\n[ \t]*(?:-{3,}|\*{3,}|_{3,})\Z")
LINK = re.compile(r"(!?\[[^\]\n]*\]\()([^)\s]+)(\))")
GITHUB = "https://github.com/m3trik"
RAW = "https://raw.githubusercontent.com/m3trik"  # where PyPI can load an image from
#: A marker of this module's kinds, however it is spaced: :func:`markers` fails one that is not spaced as it must be.
MARKED = re.compile(r"<!--\s*/?\s*(?:embed|map)\s*:")
EMBED_GENERATED = "<!-- Embedded from {source} by m3trik/scripts/sync_doc_blocks.py: edit it there, never here. -->"
MAP_GENERATED = "<!-- Each package's docstring, written here by m3trik/scripts/sync_doc_blocks.py: edit it there, never here. -->"
TITLED = {  # the pages a map's row may name by title: its own repo's, then these of the repos whose pages every map may name
    "": ("docs/reference/**/*.md", "docs/design/**/*.md", "docs/tools/**/*.md"),
    "pythontk": ("docs/reference/**/*.md",),
    "tentacle": ("docs/tools/*.md",),
}
TITLED_NOT = ("README.md", "features.md")  # a hub, and the feature index: named by no one thing a row holds
ROLE = re.compile(r":\w+:`~?(?:[\w.]*\.)?(\w+)`")  # reST's :mod:`.a.b` -> b


class BlockError(ValueError):
    """A marker that is malformed, unclosed or closes nothing."""


def _code_spans(text: str) -> List[Tuple[int, int]]:
    """Where *text* holds code (fences, then inline spans outside them): no marker there is one."""
    spans = [m.span() for m in FENCE.finditer(text)]
    blanked = text
    for start, end in spans:
        blanked = blanked[:start] + " " * (end - start) + blanked[end:]
    return spans + [m.span() for m in CODE_SPAN.finditer(blanked)]


def markers(
    text: str,
    kind: str,
    where: str,
    closing: Optional[Callable[[str], str]] = None,
    names: Optional["re.Pattern[str]"] = None,
) -> List[Tuple[int, int, str]]:
    """``(start, end, name)`` of each ``<!-- <kind>:<name> -->`` ... close pair in *text*, outside code.

    Parameters:
        text: The page.
        kind: The marker's word (``embed``, ``diagram``, ``help``).
        where: The page's name, for an error.
        closing: The close marker for a name; by default ``<!-- /<kind>:<name> -->``.
        names: The pattern a name must match whole, if the kind restricts its names.

    Raises:
        BlockError: a marker is malformed, has no close after it, or closes nothing.
    """
    closing = closing or (lambda name: f"<!-- /{kind}:{name} -->")
    pattern = re.compile(rf"<!--\s*(/?)\s*{re.escape(kind)}\s*(?::\s*(.*?))?\s*-->", re.S)
    code = _code_spans(text)
    found = [m for m in pattern.finditer(text) if not any(a <= m.start() < b for a, b in code)]
    pairs, index = [], 0
    while index < len(found):
        opening = found[index]
        name = (opening.group(2) or "").strip()
        if opening.group(1):
            raise BlockError(f"{where}: marker {opening.group(0)} closes nothing")
        if not name or opening.group(0) != f"<!-- {kind}:{name} -->" or (names and not names.fullmatch(name)):
            raise BlockError(f"{where}: malformed marker {opening.group(0)!r}: write <!-- {kind}:<name> -->")
        close = closing(name)
        if index + 1 >= len(found) or found[index + 1].group(0) != close:
            raise BlockError(f"{where}: {opening.group(0)} has no {close} after it")
        pairs.append((opening.start(), found[index + 1].end(), name))
        index += 2
    return pairs


def splice(text: str, pairs: Sequence[Tuple[int, int, str]], block_of: Callable[[str], str]) -> str:
    """*text* with each marker pair replaced by ``block_of(name)``: the whole block, its markers included."""
    new, cursor = [], 0
    for start, end, name in pairs:
        new += [text[cursor:start], block_of(name)]
        cursor = end
    new.append(text[cursor:])
    return "".join(new)


def _script(name: str):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return __import__(name)


def section(text: str, fragment: str, where: str) -> str:
    """The body of the section of *text* whose heading's anchor is *fragment*, blank lines trimmed."""
    code = _code_spans(text)
    heads = [m for m in HEADING.finditer(text) if not any(a <= m.start() < b for a, b in code)]
    seen: Counter = Counter()
    for index, head in enumerate(heads):
        if _script("check_docs").github_slug(head.group(2), seen) != fragment:
            continue
        level = len(head.group(1))
        end = next((h.start() for h in heads[index + 1:] if len(h.group(1)) <= level), len(text))
        body = RULE.sub("", text[head.end():end].rstrip()).strip("\n")
        return body + "\n"  # a divider that closes the section belongs to the page, not the passage
    raise BlockError(f"{where}: no heading whose anchor is #{fragment}")


def front_page(repo: Path) -> Optional[Path]:
    """The page *repo*'s ``pyproject`` names as ``readme``, if it names one."""
    pyproject = repo / "pyproject.toml"
    if not pyproject.is_file():
        return None
    match = re.search(r'^\s*readme\s*=\s*(?:"([^"]+)"|\{[^}]*file\s*=\s*"([^"]+)")', pyproject.read_text(encoding="utf-8"), re.M)
    return (repo / (match.group(1) or match.group(2))).resolve() if match else None


def rebase(body: str, owner: Path, page: Path, repo: Path, absolute: bool) -> str:
    """*body*'s relative links, written from *owner*, re-pointed from *page*; absolute GitHub links if *absolute*."""
    code = _code_spans(body)

    def fix(m: re.Match) -> str:
        target = m.group(2)
        if any(a <= m.start() < b for a, b in code) or target.startswith(("#", "http://", "https://", "mailto:")):
            return m.group(0)
        path, _, frag = target.partition("#")
        resolved = (owner.parent / path).resolve()
        if absolute:
            try:
                home, *rest = resolved.relative_to(repo.parent.resolve()).parts
            except ValueError:
                raise BlockError(f"{page.name}: the passage from {owner.name} links {target}, which is in no repo") from None
            if m.group(1).startswith("!"):
                new = "/".join([RAW, home, "main", *rest])
            else:
                kind = "tree" if path.endswith("/") or resolved.is_dir() else "blob"
                new = "/".join([GITHUB, home, kind, "main", *rest])
        else:
            new = Path(os.path.relpath(resolved, page.parent)).as_posix()
        return m.group(1) + new + ("#" + frag if frag else "") + m.group(3)

    return LINK.sub(fix, body)


def package_map(source: Path) -> Optional[str]:
    """The first paragraph of the docstring of *source* (a package folder, or a module's path without ``.py``), as Markdown."""
    for file in (source / "__init__.py", source.parent / f"{source.name}.py"):
        text = _read(file)
        if text is not None:
            first = (ast.get_docstring(ast.parse(text)) or "").split("\n\n")[0]
            first = ROLE.sub(r"`\1`", first).replace("``", "`")
            return " ".join(first.split()).rstrip(".") or None
    return None


def titled_pages(repo: Path, workspace: Path) -> List[Tuple[str, str]]:
    """``(title, GitHub URL)`` of each page a map of *repo* may name, the longest title first."""
    found = {}
    for name, globs in TITLED.items():
        home = workspace / name if name else repo
        for page in (p for pattern in globs for p in sorted(home.glob(pattern)) if p.name not in TITLED_NOT):
            head = HEADING.search(_read(page) or "")
            title = " ".join(re.sub(r"\([^)]*\)|`[^`]*`", " ", head.group(2)).split()) if head else ""
            if title:
                found.setdefault(title, f"{GITHUB}/{home.name}/blob/main/{page.relative_to(home).as_posix()}")
    return sorted(found.items(), key=lambda item: (-len(item[0]), item[0]))


def link_titles(rows: Sequence[str], titles: Sequence[Tuple[str, str]], own: str = "") -> List[str]:
    """*rows* with each title linked at its first mention in them (whole words, any case, a plural s), outside code.

    A one-word title of a page outside *own* (the URL its repo's pages start with) is linked only where it is the
    whole of a row's item: tools are titled with common words, and "the MASH bridge" is not the Bridge tool.
    """
    rows = list(rows)
    for title, url in titles:
        word = re.escape(title[:-1] if title.endswith("s") else title) + "s?"
        if " " in title or url.startswith(own):
            pattern = re.compile(rf"(?<![\w-]){word}(?![\w-])", re.I)
        else:
            pattern = re.compile(rf"(?:^|(?<=[,;:] )|(?<=\()|(?<= and )){word}(?=[,;.)]| \(|$)", re.I)
        for index, row in enumerate(rows):
            taken = [m.span() for m in re.finditer(r"`[^`]*`|\[[^\]]*\]\([^)]*\)", row)]
            hit = next((m for m in pattern.finditer(row) if not any(a < m.end() and m.start() < b for a, b in taken)), None)
            if hit:
                rows[index] = f"{row[:hit.start()]}[{hit.group(0)}]({url}){row[hit.end():]}"
                break
    return rows


def map_table(name: str, repo: Path, workspace: Path, where: str) -> str:
    """The table a ``<!-- map:name -->`` block holds: *name* is a package, then ``:`` and its rows' paths if listed."""
    package, _, listed = name.partition(":")
    root = repo / package
    labels: List[str] = []
    for label in (listed or "*").split(","):
        found = sorted(p.parent for p in root.glob(f"{label}/__init__.py") if not p.parent.name.startswith("_"))
        labels += [p.relative_to(root).as_posix() for p in found] if "*" in label else [label]
    maps = {label: package_map(root / label) for label in labels}
    missing = [label for label, held in maps.items() if not held]
    if missing or not labels:
        raise BlockError(f"{where}: <!-- map:{name} --> names no package with a docstring: {', '.join(missing) or package}")
    rows = [held.replace("|", "\\|") for held in maps.values()]
    cells = link_titles(rows, titled_pages(repo, workspace), own=f"{GITHUB}/{repo.name}/")
    rows = [f"| `{label}` | {cell} |" for label, cell in zip(maps, cells)]
    return "\n".join(["| Package | What it holds |", "|:---|:---|", *rows])


def _read(path: Path) -> Optional[str]:
    try:
        return path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except FileNotFoundError:
        return None


def pages(workspace: Path) -> List[Tuple[Path, Path]]:
    """``(repo, page)`` for each Markdown page under the workspace's repos that holds an embed or a map marker."""
    check_docs = _script("check_docs")
    found = []
    for name in _script("sync_workspace").repos(workspace):
        repo = workspace / name
        for page in sorted(check_docs._iter_repo_md(repo, name)):
            if MARKED.search(_read(page) or ""):
                found.append((repo, page))
    return found


def plan(workspace: Path = WORKSPACE) -> Tuple[Dict[Path, str], List[str]]:
    """``(each page's wanted text, what fails the check)``."""
    wanted: Dict[Path, str] = {}
    failing: List[str] = []
    for repo, page in pages(workspace):
        where = page.relative_to(workspace).as_posix()
        text = _read(page) or ""
        absolute = front_page(repo) == page.resolve()

        def map_of(name: str, repo=repo, where=where) -> str:
            return f"<!-- map:{name} -->\n{MAP_GENERATED}\n{map_table(name, repo, workspace, where)}\n<!-- /map -->"

        def embed_of(name: str, repo=repo, page=page, where=where, absolute=absolute) -> str:
            path, _, fragment = name.partition("#")
            owner = (repo / path).resolve()
            source = _read(owner)
            if source is None or not fragment:
                raise BlockError(f"{where}: <!-- embed:{name} --> names no section of a file in {repo.name}")
            if owner == page.resolve():
                raise BlockError(f"{where}: <!-- embed:{name} --> embeds its own page")
            body = rebase(section(source, fragment, owner.relative_to(workspace).as_posix()), owner, page, repo, absolute)
            note = EMBED_GENERATED.format(source=name)
            return f"<!-- embed:{name} -->\n{note}\n{body}<!-- /embed -->"

        new = text
        try:
            for kind, block_of in (("embed", embed_of), ("map", map_of)):
                new = splice(new, markers(new, kind, where, closing=lambda name, kind=kind: f"<!-- /{kind} -->"), block_of)
        except BlockError as error:
            failing.append(str(error))
            continue
        if new != text:
            wanted[page] = new
    return wanted, failing


def write(path: Path, text: str) -> None:
    """*text* to *path*, keeping the file's line endings."""
    crlf = b"\r\n" in path.read_bytes()
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="report a block that differs; write nothing")
    args = parser.parse_args(argv)
    wanted, failing = plan(WORKSPACE)
    for problem in failing:
        print(f"FAIL    {problem}")
    for path in sorted(wanted):
        rel = path.relative_to(WORKSPACE).as_posix()
        if args.check:
            print(f"DRIFT   {rel}")
        else:
            write(path, wanted[path])
            print(f"wrote   {rel}")
    if args.check and (wanted or failing):
        print("Run: python m3trik/scripts/sync_doc_blocks.py (and fix what fails)")
        return 1
    if failing:
        return 1
    if args.check or not wanted:
        print("Embedded passages and package tables in sync.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/python
# coding=utf-8
"""Keep each tool guide's help block equal to its panel's help.

A panel's help is declared once, on its Slots class (CODE_STANDARD section 15, *Help is a glance, declared once*):
``HELP_SPEC`` (``TooltipFormat.fmt``'s keywords, a literal), ``HELP_TERMS`` (its ``{name}`` words where no host fills
them, a literal) and ``DOCS_URL`` (its package's ``DOCS_BASE_URL`` plus the guide's repo-relative path). This reads
them from source, importing no panel, and writes the spec as markdown (``TooltipFormat.markdown``) into the guide
between ``<!-- help:<tool> -->`` and ``<!-- /help:<tool> -->`` (DOCS_STANDARD, *A tool guide shares its panel's
help*). A tool is its Slots module's name (an app's ``slots.py``: its folder's).

    python m3trik/scripts/sync_tool_help.py            # write the blocks
    python m3trik/scripts/sync_tool_help.py --check    # exit 1 on a block that differs or cannot be drawn

A repo's tool list (``docs/tools/README.md``) holds ``<!-- help:index -->``: every tool under its category (the
package's ``CATEGORIES``, :data:`CATEGORY_TABLES`), each by its card's title and first sentence, its guide linked
where it has one. It is the one tool list: no README keeps one of its own, so no hand-kept list goes stale.

Each also fails the check, as drift does: a card over :data:`CARD_WORDS` words, a spec that is no literal, a guide its
panel links that is missing, has no block, is titled otherwise than its card or runs over :data:`GUIDE_LINES` lines;
and a category table that disagrees with the panels (a tool in no category, named twice, or naming no panel).
Only said: a panel with no guide (most have none; their card is their help).
"""
import argparse
import ast
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

WORKSPACE = Path(__file__).resolve().parents[2]
#: Where panels live: ``(package, its folder in the workspace)``; each package's ``__init__`` declares its
#: ``DOCS_BASE_URL``.
PANEL_ROOTS = (("tentacle", "tentacle/tentacle"), ("extapps", "extapps/extapps"))
#: A Slots module named for its role, not its tool: the tool is its folder's name.
GENERIC_MODULES = {"slots", "_slots", "_panel_slots", "header_menu"}
#: A card is read at a glance (``Header.set_help_text``): about ten lines.
CARD_WORDS = 150
#: A guide holds the card, a GIF, what sets the tool apart and links (DOCS_STANDARD's template).
GUIDE_LINES = 150
#: A repo's tool list, and the block name that fills it.
INDEX_FILE, INDEX = "docs/tools/README.md", "index"
#: Where a package declares its tools' categories: ``CATEGORIES``, a literal ``{heading: (row, ...)}`` in the list's
#: order, beside the tools it names. A row is a tool's name, or ``(tool, title, sentence)`` for a tool whose card is
#: computed at runtime, so no literal says it.
CATEGORY_TABLES = {"tentacle": "tentacle/tentacle/slots/tools/__init__.py"}
MARKER = re.compile(r"<!--\s*(/?)\s*help\s*:\s*(.*?)\s*-->")
GUIDE_URL = re.compile(r"https://github\.com/m3trik/([^/]+)/blob/[^/]+/(.+)")
GENERATED = "<!-- Generated from the panel's HELP_SPEC by m3trik/scripts/sync_tool_help.py: change the panel, never this block. -->"


@dataclass
class Panel:
    """One Slots class that declares its help."""

    tool: str
    where: str  # ``path:line``, for a report
    spec: Optional[dict] = None
    terms: Dict[str, str] = field(default_factory=dict)
    guide: Optional[Path] = None
    docs_url: Optional[str] = None  # as declared (``DOCS_BASE_URL`` put in); ``None``: it declares none
    problem: str = ""


def _declared(module: Path, name: str, default):
    """The literal *module* assigns to *name* at its top level (*default* where it declares none)."""
    if not module.is_file():
        return default
    for node in ast.parse(module.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets):
            return ast.literal_eval(node.value)
    return default


def _base_url(workspace: Path, package: str, folder: str) -> str:
    """*package*'s ``DOCS_BASE_URL``, read from its ``__init__`` ("" where it declares none)."""
    return _declared(workspace / folder / "__init__.py", "DOCS_BASE_URL", "")


def _url(node: ast.AST, base: str) -> str:
    """A ``DOCS_URL`` as written: a string, or ``DOCS_BASE_URL + "<path>"``."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = node.left
        name = getattr(left, "id", "") or getattr(left, "attr", "")
        if name == "DOCS_BASE_URL" and base:
            return base + ast.literal_eval(node.right)
    return ast.literal_eval(node)


def panels(workspace: Path = WORKSPACE) -> List[Panel]:
    """Every Slots class that declares a ``HELP_SPEC`` (a base's ``None`` declares none)."""
    found = []
    for package, folder in PANEL_ROOTS:
        base = _base_url(workspace, package, folder)
        root = workspace / folder
        for path in sorted(root.rglob("*.py")) if root.is_dir() else ():
            if "__pycache__" in path.parts or "tests" in path.parts:
                continue
            for cls in ast.parse(path.read_text(encoding="utf-8")).body:
                if not isinstance(cls, ast.ClassDef):
                    continue
                declared = {
                    target.id: node.value
                    for node in cls.body
                    if isinstance(node, (ast.Assign, ast.AnnAssign))
                    for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                    if isinstance(target, ast.Name) and node.value is not None
                }
                spec_node = declared.get("HELP_SPEC")
                if spec_node is None or (isinstance(spec_node, ast.Constant) and spec_node.value is None):
                    continue
                tool = (path.parent.name if path.stem in GENERIC_MODULES else path.stem).lstrip("_")
                panel = Panel(tool, f"{path.relative_to(workspace).as_posix()}:{spec_node.lineno}")
                try:
                    panel.spec = ast.literal_eval(spec_node)
                    panel.terms = ast.literal_eval(declared["HELP_TERMS"]) if "HELP_TERMS" in declared else {}
                except ValueError:
                    panel.problem = "its HELP_SPEC (or HELP_TERMS) is not a literal: a guide cannot share it"
                if "DOCS_URL" in declared:
                    try:
                        panel.docs_url = _url(declared["DOCS_URL"], base)
                    except ValueError:
                        panel.docs_url = "a value this cannot read"
                    matched = GUIDE_URL.fullmatch(panel.docs_url)
                    panel.guide = workspace / matched.group(1) / matched.group(2) if matched else None
                found.append(panel)
    return found


def markdown(panel: Panel) -> str:
    """*panel*'s help as its guide shares it: the card without its title (the guide's own heading)."""
    from pythontk import TooltipFormat

    spec = {key: value for key, value in TooltipFormat.fill(panel.spec, panel.terms).items() if key != "title"}
    return TooltipFormat.markdown(**spec)


_SENTENCE_END = re.compile(r"(?<=[.!?])\s")
_TAG = re.compile(r"<(/?)([a-zA-Z]+)[^>]*>")


def _first_sentence(body: str) -> str:
    """*body* up to its first sentence end outside a tag (a period inside ``<b>...</b>`` ends nothing)."""
    body = body.strip()
    for end in _SENTENCE_END.finditer(body):
        head = body[: end.start()]
        tags = [tag for tag in _TAG.finditer(head) if tag.group(2).lower() != "br"]
        if sum(-1 if tag.group(1) else 1 for tag in tags) == 0:
            return head
    return body


def _summary(panel: Panel) -> Tuple[str, str]:
    """*panel*'s card as a list says it: ``(its title, its first sentence)``, as markdown."""
    from pythontk import TooltipFormat

    spec = TooltipFormat.fill(panel.spec, panel.terms)
    first = _first_sentence(spec.get("body", ""))
    return (
        TooltipFormat.markdown(body=spec.get("title", panel.tool)).strip(),
        TooltipFormat.markdown(body=first).strip(),
    )


def catalog(
    guide_index: Path, groups: Dict[str, Sequence], declared: Dict[str, Panel], modules: Sequence[str] = ()
) -> str:
    """Every tool under its category: *groups* is the package's ``CATEGORIES``, *declared* its panels by tool,
    *modules* the Slots modules beside the table (a computed card's row must name one).

    A tool with a guide beside *guide_index* is linked to it; one without is named in bold. Raises ``ValueError``
    naming every way the table and the panels disagree, so a tool cannot go unlisted, and every row it cannot draw.
    """
    from pythontk import TooltipFormat

    sections, seen, problems = [], [], []
    for heading, rows in groups.items():
        lines = []
        for row in rows:
            tool = row if isinstance(row, str) else (row[0] if row else "?")
            seen.append(tool)
            panel = declared.get(tool)
            try:
                if isinstance(row, str):
                    if panel is None or panel.spec is None:
                        problems.append(f"{tool}: no panel declares a card of that name")
                        continue
                    title, first = _summary(panel)
                elif panel is not None:
                    problems.append(f"{tool}: its panel declares its card, so its row is its name alone")
                    continue
                elif len(row) != 3:
                    problems.append(f"{tool}: a computed card's row is (tool, title, sentence), not {len(row)} items")
                    continue
                elif tool not in modules:
                    problems.append(f"{tool}: no panel module of that name beside the table")
                    continue
                else:  # written as a card is: the same tags, drawn as markdown
                    title, first = (TooltipFormat.markdown(body=text).strip() for text in row[1:])
            except (TypeError, ValueError) as error:
                problems.append(f"{tool}: {error}")
                continue
            guide = panel.guide if panel and panel.guide and panel.guide.is_file() else None
            name = f"[{title}]({guide.name})" if guide and guide.parent == guide_index.parent else f"**{title}**"
            lines.append(f"- {name}: {first}\n")
        sections.append(f"## {heading}\n\n" + "".join(lines))
    problems += [f"{tool}: named more than once" for tool in sorted({t for t in seen if seen.count(t) > 1})]
    problems += [f"{tool}: in no category" for tool in sorted(set(declared) - set(seen))]
    if problems:
        raise ValueError("its categories and its panels disagree: " + "; ".join(problems))
    return "\n".join(sections)


def blocks(text: str, where: str) -> List[Tuple[int, int, str]]:
    """``(start, end, tool)`` of each ``<!-- help:<tool> -->`` pair in *text*."""
    found, pairs, index = list(MARKER.finditer(text)), [], 0
    while index < len(found):
        opening, tool = found[index], found[index].group(2)
        close = f"<!-- /help:{tool} -->"
        if opening.group(1) or index + 1 >= len(found) or found[index + 1].group(0) != close:
            raise ValueError(f"{where}: {opening.group(0)} needs a {close} after it")
        pairs.append((opening.start(), found[index + 1].end(), tool))
        index += 2
    return pairs


def _read(path: Path) -> Optional[str]:
    try:
        return path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except FileNotFoundError:
        return None


def plan(workspace: Path = WORKSPACE) -> Tuple[Dict[Path, str], List[str], List[str]]:
    """``(each guide's wanted text, what fails the check, what is only reported)``."""
    from pythontk import TooltipFormat

    wanted: Dict[Path, str] = {}
    failing: List[str] = []
    reported: List[str] = []
    by_tool: Dict[str, Panel] = {}
    for panel in panels(workspace):
        if panel.tool in by_tool:
            failing.append(f"{panel.where}: {panel.tool}: a second panel of that name ({by_tool[panel.tool].where})")
            continue
        by_tool[panel.tool] = panel
    guides: Dict[Path, List[Panel]] = {}
    for panel in by_tool.values():
        if panel.problem:
            failing.append(f"{panel.where}: {panel.tool}: {panel.problem}")
            continue
        try:
            markdown(panel)  # every card stays one a guide can share, whether one does yet or not
        except (TypeError, ValueError) as error:  # a key fmt lacks is a TypeError, as Header refuses it
            failing.append(f"{panel.where}: {panel.tool}: {error}")
        try:
            words = len(TooltipFormat._visible_text(TooltipFormat.fmt(**panel.spec)).split())
        except TypeError:  # a key fmt lacks: named just above
            words = 0
        if words > CARD_WORDS:  # every card is a glance (2026-11-29): a card grown past one fails
            failing.append(f"{panel.where}: {panel.tool}: its card is {words} words (a glance: {CARD_WORDS} at most)")
        if panel.guide is None and panel.docs_url is not None:
            failing.append(f"{panel.where}: {panel.tool}: its DOCS_URL ({panel.docs_url}) names no m3trik repo's file")
        elif panel.guide is None:
            reported.append(f"{panel.where}: {panel.tool}: no DOCS_URL")
        elif not panel.guide.is_file():
            failing.append(f"{panel.where}: {panel.tool}: its guide {panel.guide.relative_to(workspace).as_posix()} is missing")
        else:
            guides.setdefault(panel.guide, []).append(panel)

    def fill(path: Path, body_of) -> Tuple[str, List[str]]:
        """*path*'s text with each block filled by ``body_of(tool)`` (its markdown, or a ``ValueError``)."""
        where = path.relative_to(workspace).as_posix()
        text = _read(path) or ""
        try:
            pairs = blocks(text, where)
        except ValueError as error:
            failing.append(str(error))
            return text, []
        new, cursor = [], 0
        for start, end, tool in pairs:
            try:
                body = body_of(tool)
            except (TypeError, ValueError) as error:
                failing.append(f"{where}: <!-- help:{tool} -->: {error}")
                continue
            new += [text[cursor:start], f"<!-- help:{tool} -->\n{GENERATED}\n\n{body}<!-- /help:{tool} -->"]
            cursor = end
        new.append(text[cursor:])
        if "".join(new) != text:
            wanted[path] = "".join(new)
        return text, [tool for _, _, tool in pairs]

    def card(tool: str) -> str:
        panel = by_tool.get(tool)
        if panel is None or panel.spec is None:
            raise ValueError("it names no panel with a HELP_SPEC")
        return markdown(panel)

    for package, folder in PANEL_ROOTS:
        guide_index = workspace / folder.split("/")[0] / INDEX_FILE
        table = CATEGORY_TABLES.get(package)
        groups = _declared(workspace / table, "CATEGORIES", {}) if table else {}
        beside = f"{Path(table).parent.as_posix()}/" if table else ""
        declared = {tool: panel for tool, panel in by_tool.items() if table and panel.where.startswith(beside)}
        modules = sorted(p.stem for p in (workspace / table).parent.glob("*.py") if p.stem != "__init__") if table else []
        if not guide_index.is_file():
            if groups:  # the list is where the categories are checked: without it, nothing would be
                failing.append(f"{package} declares CATEGORIES, and {INDEX_FILE} holding its list is missing")
            continue

        def listed(tool: str, at=guide_index, groups=groups, declared=declared, package=package, modules=modules) -> str:
            if tool != INDEX:
                return card(tool)
            if not groups:
                raise ValueError(f"{package} declares no CATEGORIES to list its tools by")
            return catalog(at, groups, declared, modules)

        _, filled = fill(guide_index, listed)
        if groups and INDEX not in filled:
            failing.append(f"{package} declares CATEGORIES, and {INDEX_FILE} has no <!-- help:{INDEX} --> list")
    for guide, linked in sorted(guides.items()):
        where = guide.relative_to(workspace).as_posix()
        text, named = fill(guide, card)
        new_text = wanted.get(guide, text)
        for panel in linked:
            if panel.tool not in named:
                failing.append(f"{where}: no <!-- help:{panel.tool} --> block for its panel ({panel.where})")
            heading = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), "")
            title = panel.spec.get("title", "")
            if title and heading != title:
                failing.append(f"{where}: its title {heading!r} is not its card's {title!r}")
        lines = len(new_text.splitlines())
        if lines > GUIDE_LINES:
            failing.append(f"{where}: {lines} lines (the template's guide: {GUIDE_LINES} at most)")
    return wanted, failing, reported


def write(path: Path, text: str) -> None:
    """*text* to *path*, keeping its line endings."""
    crlf = b"\r\n" in path.read_bytes()
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="report; write nothing")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(WORKSPACE / "pythontk"))
    wanted, failing, reported = plan(WORKSPACE)
    changed = [path for path, text in wanted.items() if _read(path) != text]
    for path in changed:
        rel = path.relative_to(WORKSPACE).as_posix()
        if args.check:
            print(f"DRIFT   {rel}")
        else:
            write(path, wanted[path])
            print(f"wrote   {rel}")
    for line in failing:
        print(f"FAIL    {line}")
    for line in reported:
        print(f"note    {line}")
    if args.check and (changed or failing):
        if changed:  # what the generator writes; a failure is the panel's or its guide's to fix
            print("Run: python m3trik/scripts/sync_tool_help.py")
        return 1
    print(f"Tool help: {len(panels(WORKSPACE))} panels declare it; {len(reported)} notes.")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())

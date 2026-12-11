"""Docs sweep: every repo's markdown wired, in its kind's home and under its kind's cap.

Deterministic, stdlib-only, CI-friendly: FAIL exits 1, WARN is advisory.
Companion to ``check_doc_line_refs.py`` (which owns ``.py#L<line>`` drift).
Sweeps every child git repo (plus root-level ``*.md``):

links     relative links + ``#anchor`` fragments in hand-written files resolve
          (http(s)/mailto and cross-repo links that escape the workspace are
          skipped; targets may be files or directories).
orphans   every hand-written ``.md`` has >=1 inbound link from somewhere in the
          workspace (relative, or an absolute GitHub link to the file in its
          workspace repo), unless self-describing: any ``README.md`` / ``AGENTS.md`` / ``CLAUDE.md``
          / ``CHANGELOG.md``, anything under ``.github/``, and license files.
          An unreachable doc is invisible doc-rot -> FAIL.
home      each doc sits in a home of its kind: DOCS_STANDARD section 1's
          kinds table, read from the standard (:func:`kinds`) -> FAIL.
cap       a doc of a kind with a cap (the table's Cap column) shows no more
          words than it (:func:`words_shown`) -> FAIL.
skeleton  a doc's ``##`` sections follow its kind's skeleton, in order, any
          left out; a front page by the kind its unit's role names
          (:func:`front_roles`) -> FAIL.
tracked   a file that other docs link to but git doesn't track renders 404 on
          GitHub -> WARN.
empty     near-empty (<20 B) hand-written files -> WARN.

``--skip-unversioned`` (CI only) records a MISSING link target that lies
outside every child git repo -- the unversioned workspace root (its
``AGENTS.md``, ``.claude/``, ``.archive/``) or a repo the checkout does not
have -- as a named SKIP instead of a FAIL. A CI runner clones the repos but
never the root, which is not a repository, so those links can only fail there;
every link INSIDE a repo is still checked, and each skip is printed by name so
a skip cannot hide. A developer workspace runs without it: the root's targets
exist there and are checked.

Exemptions (constants below): vendored trees (``comfyui/app``,
``www/www/assets``), any ``archive``/``.archive`` directory (parked-by-design,
often deliberately untracked), and generated files (``PARITY_*``,
``workspace_repo_inventory.md``, server's generated ``docs/README.md``) --
generated files still *provide* inbound links but are never linted; fix their
generators, not the output.

Usage::

    python check_docs.py --workspace .          # whole-monorepo sweep
    python check_docs.py --workspace . --skip-unversioned   # CI: no root checkout

Exit 0 = clean (WARNs allowed), 1 = at least one FAIL, 2 = cannot run.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

# ---------------------------------------------------------------- constants

# text alternation admits one nested image, so badge links [![alt](img)](target)
# resolve to the OUTER target instead of being skipped entirely.
LINK_RE = re.compile(
    r"\[(?P<text>!\[[^\]]*\]\([^)\s]*\)|[^\]]*)\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)"
)
# Inbound-reachability targets: .md links with or without a #fragment.
MD_TARGET_RE = re.compile(r"\]\((?P<target>[^)#\s]+\.md)(?:#[^)\s]*)?\)")
GITHUB_FILE_RE = re.compile(r"^https://github\.com/[^/]+/(?P<repo>[^/]+)/(?:blob|tree)/[^/]+/(?P<path>.+)$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(?P<text>.+?)\s*$")
FENCE_RE = re.compile(r"^(```|~~~)")

# Workspace-mode config. Directory names pruned during the walk (an `archive`
# dir is parked-by-design; vendored/venv trees are not ours to lint):
WS_PRUNE_DIRS = {
    ".git", ".archive", "archive", "node_modules", "__pycache__", ".venv",
    "venv", ".pytest_cache", "build", "dist", ".idea", ".vscode", "temp_tests",
}
# repo name -> repo-relative posix prefixes holding vendored/third-party trees
WS_VENDORED: Dict[str, Tuple[str, ...]] = {
    "comfyui": ("app/",),
    "www": ("www/assets/",),
}
# Generated markdown: never linted, but still provides inbound links.
WS_GENERATED_NAMES = {
    "PARITY_SURFACE.md", "PARITY_AUDIT.md", "workspace_repo_inventory.md",
}
# History files describe the tree as it was when each entry landed; their links
# rot by design and are never retro-edited, so they are exempt from link checks
# (they still count for orphan exemption via WS_ORPHAN_EXEMPT_NAMES).
WS_LINKCHECK_EXEMPT_NAMES = {"changelog.md"}
# The service pages server's daily run writes (.github/workflows/daily-tests.yml); the rest of that folder is by hand.
SERVER_SERVICE_PAGES = ("caddy", "comfyui", "freshrss", "gluetun", "jellyfin", "nextcloud", "qbittorrent", "vaultwarden")
# repo name -> repo-relative posix paths of generated files with generic names
WS_GENERATED_PATHS: Dict[str, Set[str]] = {
    "server": {"docs/README.md"}  # emitted by run-tests.ps1 -UpdateReadme
    | {f"docs/reference/services/{s}.md" for s in SERVER_SERVICE_PAGES},
}
WS_ORPHAN_EXEMPT_NAMES = {"readme.md", "agents.md", "claude.md", "changelog.md"}
# The kinds table: DOCS_STANDARD section 1, the one declaration of each kind's home and cap.
STANDARD = Path(__file__).resolve().parents[1] / "docs" / "design" / "DOCS_STANDARD.md"
KIND_COLUMNS = ("kind", "family", "home", "reader", "cap")
#: A badge or a picture, linked or not.
BADGE_RE = re.compile(r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)|!\[[^\]]*\]\([^)]*\)")
DIAGRAM_BLOCK_RE = re.compile(r"<!--\s*diagram:([\w/-]+)\s*-->.*?<!--\s*/diagram:\1\s*-->", re.S)


#: A front page's kind by its unit's role (``workspace.json``): a product (``role: product``), a unit that publishes
#: nothing (``release: none``), or a library; the word each role's kind names in its Home cell.
FRONT_ROLES = ("product", "unpublished", "library")


#: A skeleton's line for a section: its heading, then two spaces or more before the note on what belongs there.
SKELETON_HEADING_RE = re.compile(r"^## (.+?)(?:\s{2,}.*)?$")
#: The paragraph that introduces a kind's skeleton: its name in bold, then its home in brackets.
SKELETON_LEAD_RE = re.compile(r"^\*\*([^*]+)\*\* \(")


@dataclass
class Kind:
    """One row of the kinds table: its home's patterns, its cap, and its skeleton's section headings."""

    name: str
    patterns: Tuple[str, ...]  # the Home cell's code spans
    front: bool  # its home is "the repo's front page"
    cap: Optional[int]  # words shown, or None
    family: str = ""  # the Family cell: "guide (§4)"
    headings: Tuple[str, ...] = ()  # its skeleton's ``##`` headings; ``<...>`` stands for any, as many as there are
    picture: bool = False  # its skeleton holds one, so each page must
    role: Optional[str] = None  # a front page's: the unit role it is the page of (FRONT_ROLES)


@dataclass
class Report:
    fails: List[str] = field(default_factory=list)
    warns: List[str] = field(default_factory=list)
    skips: List[str] = field(default_factory=list)

    def fail(self, check: str, msg: str) -> None:
        self.fails.append(f"[FAIL] {check}: {msg}")

    def warn(self, check: str, msg: str) -> None:
        self.warns.append(f"[WARN] {check}: {msg}")

    def skip(self, check: str, msg: str) -> None:
        self.skips.append(f"[SKIP] {check}: {msg}")


# ---------------------------------------------------------------- md parsing

def strip_fenced_blocks(text: str) -> str:
    """Blank out fenced code blocks so their contents are never parsed."""
    return "\n".join(
        "" if fenced else line
        for line, fenced in zip(text.splitlines(), fenced_line_mask(text))
    )


def strip_inline_code(text: str) -> str:
    return re.sub(r"`[^`\n]*`", "", text)


def strip_html_comments(text: str) -> str:
    # Preserve line count so reported line numbers stay accurate.
    return re.sub(
        r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.DOTALL
    )


def fenced_line_mask(text: str) -> List[bool]:
    """Per-line: is this line a fence marker or inside a fenced block?"""
    mask: List[bool] = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            mask.append(True)
        else:
            mask.append(in_fence)
    return mask


def github_slug(heading: str, seen: Counter) -> str:
    """Approximate GitHub's heading→anchor slugification."""
    text = LINK_RE.sub(lambda m: m.group("text"), heading)  # unwrap links
    text = text.replace("`", "").strip().lower()
    text = re.sub(r"[^\w\- ]", "", text, flags=re.UNICODE)
    slug = text.replace(" ", "-")
    n = seen[slug]
    seen[slug] += 1
    return slug if n == 0 else f"{slug}-{n}"


def collect_anchors(md_path: Path, cache: Dict[Path, set]) -> set:
    if md_path not in cache:
        seen: Counter = Counter()
        anchors = set()
        text = strip_fenced_blocks(md_path.read_text(encoding="utf-8", errors="replace"))
        for line in text.splitlines():
            m = HEADING_RE.match(line)
            if m:
                anchors.add(github_slug(m.group("text"), seen))
        cache[md_path] = anchors
    return cache[md_path]


# ------------------------------------------------------------- shared checks

def _inside_any(path: Path, roots: Iterable[Path]) -> bool:
    """Whether *path* lies inside one of *roots* (each an absolute path)."""
    for root in roots:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def check_links(
    entries: Iterable[Tuple[str, Path]],
    boundary: Path,
    report: Report,
    anchor_cache: Optional[Dict[Path, set]] = None,
    versioned: Optional[Iterable[Path]] = None,
) -> None:
    """Verify relative links + anchors in each (label, path) entry.

    ``boundary`` is the root links may not escape (the workspace); links
    resolving outside it are someone else's jurisdiction and skipped.

    ``versioned`` (``--skip-unversioned``) names the repos this checkout has:
    a MISSING target inside the boundary but outside all of them is recorded as
    a named SKIP rather than a FAIL -- it lives in the unversioned workspace
    root (or a repo not checked out), which a CI runner can never have. A
    target that exists is checked as usual, and so is every link into a repo.
    """
    roots = None if versioned is None else [Path(r).resolve() for r in versioned]
    cache: Dict[Path, set] = anchor_cache if anchor_cache is not None else {}
    for label, path in entries:
        if not path.exists():
            continue
        raw = path.read_text(encoding="utf-8", errors="replace")
        text = strip_inline_code(strip_html_comments(strip_fenced_blocks(raw)))
        for line_no, line in enumerate(text.splitlines(), 1):
            for m in LINK_RE.finditer(line):
                target = m.group("target")
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                path_part, _, fragment = target.partition("#")
                if not path_part:  # same-file anchor
                    dest = path
                else:
                    dest = (path.parent / path_part).resolve()
                    try:
                        dest.relative_to(boundary)
                    except ValueError:
                        continue  # escapes the boundary — outside our jurisdiction
                    if not dest.exists():
                        if roots is not None and not _inside_any(dest, roots):
                            report.skip(
                                "links",
                                f"{label}:{line_no} → {target} (outside every checked-out "
                                "repo -- the unversioned workspace root)",
                            )
                            continue
                        report.fail("links", f"{label}:{line_no} → {target} (target not found)")
                        continue
                if fragment and dest.suffix == ".md" and not re.match(r"^L\d+", fragment):
                    # GitHub slugs are lowercase and fragments are case-sensitive,
                    # so '#Backlog' is broken even when '#backlog' exists.
                    if fragment not in collect_anchors(dest, cache):
                        report.fail("links", f"{label}:{line_no} → {target} (anchor '#{fragment}' not found)")


# ----------------------------------------------------------------- the kinds

def skeletons(text: str) -> Dict[str, Tuple[Tuple[str, ...], bool]]:
    """Each kind's skeleton in *text*, as ``(its headings, whether it holds a picture)``: the first fenced block after
    a paragraph led by the kind's bold name."""
    found: Dict[str, List[str]] = {}
    pictured: Set[str] = set()
    lead: Optional[str] = None
    fenced = False
    for line in text.splitlines():
        if line.startswith("```"):
            if fenced:
                lead = None  # one skeleton a kind
            elif lead:
                found[lead] = []
            fenced = not fenced
        elif fenced:
            match = SKELETON_HEADING_RE.match(line)
            if lead and match:
                found[lead].append(match.group(1).strip())
            elif lead and line.startswith("!["):
                pictured.add(lead)
        elif line.startswith("## "):
            lead = None
        elif SKELETON_LEAD_RE.match(line):
            lead = SKELETON_LEAD_RE.match(line).group(1)
    return {name: (tuple(headings), name in pictured) for name, headings in found.items()}


def off_skeleton(headings: Iterable[str], skeleton: Tuple[str, ...]) -> Optional[str]:
    """The first of *headings* out of *skeleton*'s order, or None. A skeleton's heading may be left out, and one in
    ``<...>`` stands for any heading the skeleton does not name, as many as there are: a named heading stands only in
    its own place."""
    named = {s.lower() for s in skeleton if not s.startswith("<")}
    at = 0
    for heading in headings:
        rest = skeleton[at:]
        step = next((i for i, s in enumerate(rest) if s.lower() == heading.lower()), None)
        if step is None and heading.lower() not in named:
            step = next((i for i, s in enumerate(rest) if s.startswith("<")), None)
        if step is None:
            return heading
        at += step
    return None


def unfenced(text: str) -> List[str]:
    """*text*'s lines outside fenced code."""
    found, fenced = [], False
    for line in text.splitlines():
        if line.startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced:
            found.append(line)
    return found


def section_headings(text: str) -> List[str]:
    """*text*'s ``##`` headings, outside fenced code."""
    return [line[3:].strip().rstrip("#").strip() for line in unfenced(text) if line.startswith("## ")]


def kinds(standard: Path = STANDARD) -> List[Kind]:
    """The kinds table of *standard* (the first table whose columns are Kind, Family, Home, Reader and Cap), each
    kind with what its skeleton holds."""
    rows: List[Kind] = []
    columns = None
    text = standard.read_text(encoding="utf-8")
    skeleton = skeletons(text)
    for line in text.splitlines():
        if not line.startswith("|"):
            if columns:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if columns is None:
            if tuple(c.lower() for c in cells) == KIND_COLUMNS:
                columns = cells
            continue
        if set("".join(cells)) <= set(":- "):
            continue
        name, family, home, _, cap = (cells + [""] * 5)[:5]
        digits = re.sub(r"[^\d]", "", cap)
        patterns = tuple(re.findall(r"`([^`]+)`", home))
        front = "front page" in home
        role = next((r for r in FRONT_ROLES if front and r in home.lower()), None)
        headings, picture = skeleton.get(name, ((), False))
        rows.append(Kind(name, patterns, front, int(digits) if digits else None, family, headings, picture, role))
    if not rows:
        columns_named = ", ".join(c.capitalize() for c in KIND_COLUMNS)
        raise ValueError(f"{standard.name} has no table with the columns {columns_named}")
    return rows


def home_pattern(span: str, repos: Set[str]) -> Tuple[str, "re.Pattern[str]", int]:
    """``(scope, regex, literal length)`` for one code span of a Home cell (DOCS_STANDARD section 1).

    ``scope`` says what the regex matches: ``name`` (a file name in any folder), ``repo`` (a repo-relative path)
    or ``workspace`` (a path that starts with a repo's name). ``<NAME>`` is one name in capitals, ``<name>``
    any one name, ``*`` any characters within a name, ``**`` any depth, a trailing ``/`` anything below.
    """
    if "/" not in span:
        scope = "name"
    else:
        scope = "workspace" if span.split("/", 1)[0] in repos else "repo"
    out, i = [], 0
    while i < len(span):
        if span.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif span.startswith("**", i):
            out.append(".*")
            i += 2
        elif span[i] == "*":
            out.append("[^/]*")
            i += 1
        elif span[i] == "<" and ">" in span[i:]:
            j = span.index(">", i)
            out.append("[A-Z0-9_]+" if span[i + 1:j].isupper() else "[^/]+")
            i = j + 1
        else:
            out.append(re.escape(span[i]))
            i += 1
    if span.endswith("/"):
        out.append(".*")
    literal = len(re.sub(r"<[^>]*>|\*", "", span))
    return scope, re.compile("".join(out) + r"\Z"), literal


def front_pages(repo: Path) -> Set[Path]:
    """*repo*'s front page: the file its ``pyproject`` names as ``readme``, else ``README.md`` or ``docs/README.md``."""
    pyproject = repo / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        match = re.search(r'^\s*readme\s*=\s*(?:"([^"]+)"|\{[^}]*file\s*=\s*"([^"]+)")', text, re.M)
        if match:
            return {(repo / (match.group(1) or match.group(2))).resolve()}
    return {p.resolve() for p in (repo / "README.md", repo / "docs" / "README.md") if p.is_file()}


def front_roles(workspace: Path) -> Dict[str, str]:
    """Each repo's role, which names its front page's kind (:data:`FRONT_ROLES`), read from the units the workspace
    declares (``m3trik/workspace.json``); a repo it does not declare is a library."""
    manifest = Path(workspace) / "m3trik" / "workspace.json"
    if not manifest.is_file():
        return {}
    import json

    roles = {}
    for unit in json.loads(manifest.read_text(encoding="utf-8")).get("units", []):
        path = unit.get("path", "")
        if "/" not in path:
            roles[path] = "product" if unit.get("role") == "product" else (
                "unpublished" if unit.get("release") == "none" else "library"
            )
    return roles


def kind_of(
    label: str, rel: str, path: Path, table: List[Kind], repos: Set[str], fronts: Set[Path], role: str = "library"
) -> Optional[Kind]:
    """The kind whose home holds the doc (*label* workspace-relative, *rel* repo-relative): the most specific match.

    A whole workspace path written out (``m3trik/README.md``) beats the repo's front page, which beats a pattern;
    among patterns, the longest literal part wins. A front page is the kind its repo's *role* names.
    """
    best: Tuple[int, Optional[Kind]] = (-1, None)
    for kind in table:
        if kind.front and path.resolve() in fronts and best[0] < 1000 and kind.role in (None, role):
            best = (1000, kind)
        for span in kind.patterns:
            scope, rx, literal = home_pattern(span, repos)
            subject = {"name": path.name, "repo": rel, "workspace": label}[scope]
            if not rx.match(subject):
                continue
            exact = scope == "workspace" and "<" not in span and "*" not in span and not span.endswith("/")
            score = 2000 + literal if exact else literal
            if score > best[0]:
                best = (score, kind)
    return best[1]


def words_shown(text: str) -> int:
    """The words a reader sees without clicking (DOCS_STANDARD section 1): prose, tables and code count; section
    headings, badges, diagrams, images, HTML and folded sections do not."""
    text = re.sub(r"<details>.*?</details>", "", text, flags=re.S)
    text = DIAGRAM_BLOCK_RE.sub("", text)
    count, code = 0, False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("```"):
            code = not code
            continue
        if not code and re.match(r"#{1,6} ", s):
            continue
        s = BADGE_RE.sub("", s).strip()
        if not s or s.startswith("<") or re.match(r"^\|[\s:|-]+\|$", s):
            continue
        s = re.sub(r"^#+ |^- ", "", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        s = s.replace("**", "").replace("`", "").replace("|", " ")
        count += len(re.findall(r"[\w\"'(\[<.$*-]\S*", s))
    return count


# ---------------------------------------------------------- workspace mode

def _git_tracked_md(repo: Path) -> Optional[Set[str]]:
    """Lowercased resolved paths of tracked .md files, or None if not a repo."""
    if not (repo / ".git").exists():
        return None
    try:
        r = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "*.md", "**/*.md"],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except OSError:
        return None
    return {str((repo / line).resolve()).lower() for line in r.stdout.splitlines() if line.strip()}


def _git_ignored(repo: Path) -> Set[str]:
    """Repo-relative posix paths git ignores (a directory ends in ``/``).

    Scratch trees (a suite's ``tests/temp_unity/`` Unity projects, build dirs)
    are declared once, in the repo's ``.gitignore``; the sweep reads that, and
    :data:`WS_PRUNE_DIRS` only covers what git cannot answer (a folder that is
    not a work tree, a repo missing the line). ``--directory`` reports an ignored
    tree as one entry, so the walk never enters it; ``-z`` has git write each
    path as it is, UTF-8 and NUL-separated, where a line per path quotes one
    with a non-ASCII letter in it. Empty when git is unavailable or *repo* is
    not a work tree.
    """
    try:
        r = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "-z", "--others", "--ignored",
             "--exclude-standard", "--directory"],
            capture_output=True, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    if r.returncode != 0:
        return set()
    return {path for path in r.stdout.decode("utf-8", errors="surrogateescape").split("\0") if path}


def _iter_repo_md(repo: Path, repo_name: str) -> Iterable[Path]:
    vendored = WS_VENDORED.get(repo_name, ())
    ignored = _git_ignored(repo)
    stack = [repo]
    while stack:
        d = stack.pop()
        try:
            children = sorted(d.iterdir())
        except OSError:
            continue
        for c in children:
            if c.is_dir():
                if c.name in WS_PRUNE_DIRS:
                    continue
                rel = c.relative_to(repo).as_posix() + "/"
                if rel in ignored or any(rel.startswith(v) for v in vendored):
                    continue
                stack.append(c)
            elif c.suffix.lower() == ".md":
                rel = c.relative_to(repo).as_posix()
                if rel in ignored or any(rel.startswith(v) for v in vendored):
                    continue
                yield c


def _is_generated(repo_name: str, rel_posix: str, name: str) -> bool:
    if name in WS_GENERATED_NAMES:
        return True
    return rel_posix in WS_GENERATED_PATHS.get(repo_name, set())


def _orphan_exempt(rel_parts: Tuple[str, ...]) -> bool:
    name = rel_parts[-1].lower()
    if name in WS_ORPHAN_EXEMPT_NAMES:
        return True
    if "license" in name or "copying" in name:
        return True
    return ".github" in rel_parts


def run_workspace(
    ws_root: Path, report: Report, skip_unversioned: bool = False
) -> List[str]:
    """Workspace-wide sweep. Returns per-repo summary lines.

    ``skip_unversioned`` is the CI form (see the module docstring): a missing
    link target outside every child repo is a named SKIP, not a FAIL.
    """
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import sync_workspace  # which folders are repos is read once, there

    repos: List[Tuple[str, Path]] = [(name, ws_root / name) for name in sync_workspace.repos(ws_root)]

    # file -> (ws_rel_label, repo_name, is_generated)
    catalog: Dict[Path, Tuple[str, str, bool]] = {}
    for md in sorted(ws_root.glob("*.md")):  # workspace-root files (no repo)
        catalog[md.resolve()] = (md.name, "(root)", False)
    for repo_name, repo in repos:
        for md in _iter_repo_md(repo, repo_name):
            rel_posix = md.relative_to(repo).as_posix()
            catalog[md.resolve()] = (
                md.relative_to(ws_root).as_posix(),
                repo_name,
                _is_generated(repo_name, rel_posix, md.name),
            )

    # Inbound-link map: generated files count as sources (they render and
    # navigate), but are never linted themselves. An absolute GitHub link to a
    # workspace repo's file (the form cross-repo links and PyPI pages use) is
    # inbound like a relative one.
    repo_names = {name for name, _ in repos}
    inbound: Dict[Path, Set[str]] = defaultdict(set)
    for path, (label, _, _) in catalog.items():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in MD_TARGET_RE.finditer(text):
            t = m.group("target")
            try:
                if t.startswith(("http://", "https://")):
                    url = GITHUB_FILE_RE.match(t)
                    if not url or url.group("repo") not in repo_names:
                        continue
                    dest = (ws_root / url.group("repo") / url.group("path")).resolve()
                else:
                    dest = (path.parent / t).resolve()
            except OSError:
                continue
            if dest != path:
                inbound[dest].add(label)

    hand_written = [(label, path) for path, (label, repo, gen) in catalog.items() if not gen]
    hand_written.sort()

    check_links(
        [(label, p) for label, p in hand_written if p.name.lower() not in WS_LINKCHECK_EXEMPT_NAMES],
        ws_root.resolve(),
        report,
        versioned=[repo for _, repo in repos] if skip_unversioned else None,
    )

    # Repo-standard changelog headers: entries live under a year (or version)
    # heading; a `## [Unreleased]` section defeats "which release shipped this"
    # (root AGENTS.md: no [Unreleased] ritual). Checked here rather than in the
    # link pass because CHANGELOGs are link-check exempt.
    for repo_name, repo in repos:
        changelog = repo / "CHANGELOG.md"
        if not changelog.exists():
            continue
        try:
            text = changelog.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(r"^##\s*\[Unreleased\]", text, re.MULTILINE | re.IGNORECASE):
            report.fail(
                "changelog",
                f"{repo_name}/CHANGELOG.md carries a '## [Unreleased]' header — "
                "the repo standard files entries under a year/version heading "
                "(root AGENTS.md: no [Unreleased] ritual)",
            )

    tracked_cache: Dict[str, Optional[Set[str]]] = {
        name: _git_tracked_md(repo) for name, repo in repos
    }
    for path, (label, repo_name, gen) in sorted(catalog.items(), key=lambda kv: kv[1][0]):
        if gen:
            continue
        rel_parts = Path(label).parts
        if not inbound.get(path) and not _orphan_exempt(rel_parts):
            report.fail(
                "orphans",
                f"{label} — no inbound links from anywhere in the workspace; "
                "wire it into a hub doc (or archive/remove it)",
            )
        tracked = tracked_cache.get(repo_name)
        if tracked is not None and inbound.get(path) and str(path).lower() not in tracked:
            srcs = ", ".join(sorted(inbound[path])[:3])
            report.warn("tracked", f"{label} is linked (from {srcs}) but not git-tracked — 404 on GitHub")
        try:
            # A CLAUDE.md stub (@ imports only) is short by design.
            stub = path.name == "CLAUDE.md" and all(
                line.startswith("@") for line in path.read_text(encoding="utf-8").split()
            )
            if path.stat().st_size < 20 and not stub:
                report.warn("empty", f"{label} is effectively empty ({path.stat().st_size} B)")
        except (OSError, UnicodeDecodeError):
            pass

    check_kinds(catalog, dict(repos), report)
    return [f"{len(catalog)} md file(s) across {len(repos)} repo(s), {len(hand_written)} hand-written"]


def check_kinds(
    catalog: Dict[Path, Tuple[str, str, bool]], repos: Dict[str, Path], report: Report, standard: Path = STANDARD
) -> None:
    """Each hand-written doc in a home of its kind, under its kind's cap (DOCS_STANDARD section 1), its sections in
    its kind's skeleton's order, and a picture where that holds one: each a FAIL."""
    try:
        table = kinds(standard)
    except (OSError, ValueError) as error:
        report.fail("kinds", f"cannot read the kinds table: {error}")
        return
    names = set(repos)
    fronts = {name: front_pages(repo) for name, repo in repos.items()}
    workspace = next(iter(repos.values())).parent if repos else Path(".")
    roles = front_roles(workspace)
    for path, (label, repo_name, gen) in sorted(catalog.items(), key=lambda kv: kv[1][0]):
        if gen or repo_name not in repos:
            continue
        rel = path.relative_to(repos[repo_name].resolve()).as_posix()
        name = path.name.lower()
        if ".github" in rel.split("/") or any(word in name for word in ("license", "copying", "notice")):
            continue
        kind = kind_of(label, rel, path, table, names, fronts[repo_name], roles.get(repo_name, "library"))
        if kind is None:
            report.fail("home", f"{label} is in no kind's home (DOCS_STANDARD section 1)")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if kind.cap is not None:
            shown = words_shown(text)
            if shown > kind.cap:
                report.fail(
                    "cap",
                    f"{label} shows {shown:,} words; a {'front page' if kind.front else kind.name.lower()} shows "
                    f"{kind.cap:,} at most "
                    "(DOCS_STANDARD section 1)",
                )
        if kind.headings:
            wrong = off_skeleton(section_headings(text), kind.headings)
            if wrong is not None:
                section = re.sub(r"[^\d]", "", kind.family) or "1"
                report.fail(
                    "skeleton",
                    f"{label}: {wrong!r} is off the {kind.name.lower()}'s skeleton: {', '.join(kind.headings)}, in "
                    f"that order, any left out (DOCS_STANDARD section {section})",
                )
        if kind.picture and not any(BADGE_RE.match(line) for line in unfenced(text)):
            report.fail(
                "picture", f"{label} shows no picture: a {kind.name.lower()} shows its panel (DOCS_STANDARD section 4)"
            )


# ----------------------------------------------------------------- entrypoint

def main(argv: Optional[List[str]] = None) -> int:
    # Windows consoles default to cp1252, which can't encode the arrows/dashes
    # that doc content drags into our messages.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Docs sweep (see module docstring).")
    parser.add_argument("--workspace", type=Path, required=True, help="Monorepo root: sweep every child git repo.")
    parser.add_argument(
        "--skip-unversioned",
        action="store_true",
        help=(
            "CI: a missing link target outside every child git repo (the unversioned "
            "workspace root, a repo not checked out) is a named SKIP, not a FAIL. "
            "Never for a developer workspace, where those targets exist."
        ),
    )
    args = parser.parse_args(argv)

    report = Report()
    summaries: List[str] = []

    summaries = run_workspace(args.workspace.resolve(), report, skip_unversioned=args.skip_unversioned)

    for line in report.fails + report.warns + report.skips:
        print(line)
    for s in summaries:
        print(s)
    # Skips are counted in the verdict line so a run that skipped everything
    # can never read as a plain "clean".
    skipped = f", {len(report.skips)} SKIP" if report.skips else ""
    if report.fails:
        print(f"Result: {len(report.fails)} FAIL, {len(report.warns)} WARN{skipped} → exit 1")
        return 1
    print(f"Result: clean ({len(report.warns)} WARN{skipped}) → exit 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())

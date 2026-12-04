#!/usr/bin/python
# coding=utf-8
"""American spelling: the words, the readers that find a British one in prose, and the fix.

The rule is the principles pack's ("English only, American spelling"). The English
gate (``check_english_only.py``) holds it with what is here: :func:`convert` reads one
file and names each British spelling in its prose, and the gate fails a file that
holds more of them than ``american_spelling_baseline.json`` froze for it. So a new
one fails, and the ones written before the rule are paid down a repo at a time:

    american_spelling.py [repo ...]             swap them in comments, docstrings, Markdown
                                                prose and C-family comments, then refreeze
    american_spelling.py --strings [repo ...]   sentence strings and a panel's text too:
                                                run the repo's suite after, they are behavior
    american_spelling.py --dry-run [repo ...]   say what would change; write nothing
    american_spelling.py --freeze [repo ...]    refreeze only (a count may only fall)

A file that moved brings its count with it. When a fix to this reader makes it see more
(a kind of file it could not read), a count rises with no word written: delete that
repo's entry from the baseline, freeze again, and say what was measured in the commit.

Prose is what a person reads: a comment, a docstring, Markdown outside code, a string
that holds a space, a ``.ui`` file's text. A name is never touched: an identifier, a
dictionary key, a string compared or looked up, a word in backticks or alone in quotes,
a name another API spells its own way (``FOREIGN``; Unity's ``Behaviour`` in C#), a
word that is also a name or a one-word string in the same file. Code written in prose
is code: a flag (``--no-colour``), an assignment, an example and its output (``>>>``),
a footnote's label, a page's front matter. So a saved name and a released identifier
keep their spelling (a rename is a moved-names row, CODE_STANDARD section 5).

A file with an uncommitted change is left alone (another session may be in it), as
are changelogs and archives (history) and generated files. A Python file is rewritten
only when its syntax tree is the same but for the strings the run meant to change,
and every file keeps its byte order mark and each line's own ending.

Prior art (CODE_STANDARD section 15): codespell (its ``en-GB_to_en-US`` dictionary),
Vale and typos each hold such a word list and check or rewrite whole files. None tells
a name from prose (each would rename a dictionary key, a compared string, a keyword
argument), and none holds a per-file count that may only fall, which is what lets the
rule start on a codebase written before it. So the reader is written here, on the
standard library alone, and the word list is the part an adopted one could replace.
"""
import argparse
import ast
import fnmatch
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from typing import Dict, List, Optional, Sequence, Tuple

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(os.path.dirname(SCRIPTS))
BASELINE = os.path.join(SCRIPTS, "american_spelling_baseline.json")

# --- The words -------------------------------------------------------------------------
# Stems that take the -our/-or family.
_OUR = ["colour", "recolour", "behaviour", "favour", "flavour", "honour", "humour", "neighbour", "labour",
        "harbour", "rumour", "vapour", "endeavour", "savour", "odour", "rigour", "vigour",
        "armour", "parlour", "splendour", "tumour", "valour", "fervour", "clamour"]
# -re/-er nouns.
_RE = {"centre": "center", "metre": "meter", "fibre": "fiber", "litre": "liter", "theatre": "theater",
       "calibre": "caliber", "spectre": "specter", "sombre": "somber", "lustre": "luster",
       "meagre": "meager", "centimetre": "centimeter", "millimetre": "millimeter",
       "kilometre": "kilometer", "micrometre": "micrometer", "nanometre": "nanometer",
       "sabre": "saber", "manoeuvre": "maneuver"}
# -ise verbs that are -ize in American (an explicit list: advise, revise, precise... stay).
_ISE = ["initialis", "normalis", "serialis", "deserialis", "optimis", "organis", "reorganis", "recognis",
        "synchronis", "visualis", "customis", "minimis", "maximis", "prioritis", "summaris",
        "materialis", "finalis", "realis", "utilis", "standardis", "categoris", "emphasis",
        "specialis", "authoris", "randomis", "sanitis", "stabilis", "parameteris", "parametris", "tokenis",
        "localis", "memoris", "capitalis", "apologis", "characteris", "generalis", "neutralis",
        "rasteris", "vectoris", "virtualis", "linearis", "quantis", "binaris", "discretis",
        "triangulis", "polygonis", "harmonis", "legitimis", "modernis", "personalis",
        "symbolis", "centralis", "decentralis", "internalis", "externalis", "formalis", "hospitalis",
        "jeopardis", "mobilis", "nationalis", "naturalis", "patronis", "penalis", "publicis",
        "rationalis", "scrutinis", "signalis", "socialis", "sterilis", "subsidis", "theoris",
        "trivialis", "vaporis", "verbalis", "equalis", "familiaris", "fertilis", "fossilis",
        "globalis", "idealis", "immunis", "industrialis", "itemis", "maximis", "mesmeris",
        "metabolis", "monetis", "motoris", "neutralis", "notaris", "palletis", "pasteuris",
        "pressuris", "privatis", "prioritis", "proselytis", "rhapsodis", "satiris", "skeletonis",
        "sensitis", "desensitis", "sympathis", "terroris", "urbanis", "westernis", "womanis",
        "canonicalis", "denormalis", "renormalis", "unrecognis", "uncategoris", "unoptimis",
        "unorganis", "unserialis", "uninitialis", "reinitialis", "resynchronis", "desynchronis",
        "componentis", "containeris", "modularis", "regularis", "singularis", "popularis",
        "particularis", "spectacularis", "circularis", "polaris", "solaris", "secularis",
        "templatis", "anonymis", "atomis", "digitis", "economis", "emphasis", "energis", "fantasis",
        "hypothesis_", "idolis", "italicis", "jargonis", "lionis", "magnetis", "methodis",
        "minimis", "moisturis", "organis", "ostracis", "oxidis", "plagiaris", "polymeris",
        "proselytis", "pulveris", "rubberis", "scandalis", "sermonis", "summaris", "synthesis_",
        "systematis", "tantalis", "temporis", "tyrannis", "unionis", "vandalis", "victimis",
        "vocalis", "galvanis", "homogenis", "hydrolis", "ionis", "liquidis", "lobotomis",
        "maximis", "commercialis", "compartmentalis", "contextualis", "conceptualis",
        "criminalis", "crystallis", "dramatis", "emotionalis", "epitomis", "eulogis",
        "evangelis", "fraternis", "fetishis", "hospitalis", "hybridis", "hypnotis",
        "immortalis", "institutionalis", "internationalis", "marginalis", "militaris",
        "miniaturis", "nebulis", "occidentalis", "organis", "paralys", "analys", "catalys",
        "breathalys", "electrolys", "dialys"]
# -ise words left as they are in American (guard against the list above catching them).
KEEP = {"emphasis", "emphasise_", "analysis", "analyses", "catalysis", "paralysis", "dialysis",
        "electrolysis", "synthesis", "hypothesis", "advise", "revise", "precise", "promise",
        "premise", "compromise", "exercise", "expertise", "franchise", "improvise", "supervise",
        "surprise", "televise", "wise", "otherwise", "likewise", "clockwise", "counterclockwise",
        "anticlockwise", "noise", "raise", "praise", "rise", "arise", "concise", "paradise",
        "disguise", "enterprise", "merchandise", "despise", "excise", "poise", "cruise", "bruise",
        "guise", "demise", "reprise", "turquoise", "tortoise", "porpoise", "devise", "comprise",
        "polaris", "solaris"}
# Doubled consonant before -ed/-ing/-er in British; single in American.
_DOUBLE = {"labell": "label", "cancell": "cancel", "modell": "model", "travell": "travel",
           "signall": "signal", "levell": "level", "channell": "channel", "tunnell": "tunnel",
           "marshall": "marshal", "panell": "panel", "fuell": "fuel", "totall": "total",
           "diall": "dial", "equall": "equal", "funnell": "funnel",
           "jewell": "jewel", "kernell": "kernel", "libell": "libel", "marvell": "marvel",
           "pedall": "pedal", "pencill": "pencil", "quarrell": "quarrel", "rivall": "rival",
           "shovell": "shovel", "snorkell": "snorkel", "swivell": "swivel", "tinsell": "tinsel",
           "towell": "towel", "trowell": "trowel", "unravell": "unravel", "yodell": "yodel",
           "barrell": "barrel", "bevell": "bevel", "chisell": "chisel", "counsell": "counsel",
           "dishevell": "dishevel", "duell": "duel", "enamell": "enamel", "gravell": "gravel",
           "grovell": "grovel", "hostell": "hostel", "imperill": "imperil", "initiall": "initial",
           "parcell": "parcel", "refuell": "refuel",
           "relabell": "relabel", "remodell": "remodel", "spirall": "spiral",
           "stencill": "stencil", "teasell": "teasel", "uncancell": "uncancel", "unlabell": "unlabel"}
_DOUBLE_SUFFIXES = ["ed", "ing", "er", "ers"]
# Whole words.
_WORDS = {"grey": "gray", "greys": "grays", "greyed": "grayed", "greying": "graying",
          "greyer": "grayer", "greyish": "grayish", "greyscale": "grayscale",
          "greyscales": "grayscales", "greyness": "grayness", "greyout": "grayout",
          "licence": "license", "licences": "licenses", "defence": "defense",
          "offence": "offense", "pretence": "pretense", "artefact": "artifact",
          "artefacts": "artifacts", "catalogue": "catalog", "catalogues": "catalogs",
          "catalogued": "cataloged", "cataloguing": "cataloging", "analogue": "analog",
          "analogues": "analogs", "judgement": "judgment", "judgements": "judgments",
          "whilst": "while", "amongst": "among", "aluminium": "aluminum", "tyre": "tire",
          "tyres": "tires", "mould": "mold", "moulds": "molds", "moulded": "molded",
          "moulding": "molding", "draught": "draft", "programme": "program",
          "programmes": "programs", "learnt": "learned", "spelt": "spelled", "enrol": "enroll",
          "enrols": "enrolls", "fulfil": "fulfill", "fulfils": "fulfills", "instil": "instill",
          "instils": "instills", "skilful": "skillful", "skilfully": "skillfully",
          "wilful": "willful", "practise": "practice", "practised": "practiced",
          "practising": "practicing", "sceptic": "skeptic", "sceptical": "skeptical",
          "plough": "plow", "cheque": "check", "storey": "story", "storeys": "stories",
          "jewellery": "jewelry", "ageing": "aging", "acknowledgement": "acknowledgment",
          "acknowledgements": "acknowledgments", "focussed": "focused", "focussing": "focusing",
          "manoeuvres": "maneuvers", "manoeuvred": "maneuvered", "manoeuvring": "maneuvering",
          "centred": "centered", "centring": "centering", "centres": "centers",
          "metres": "meters", "fibres": "fibers", "litres": "liters", "theatres": "theaters",
          "centimetres": "centimeters", "millimetres": "millimeters", "kilometres": "kilometers",
          "spectres": "specters", "sabres": "sabers", "recentre": "recenter",
          "recentred": "recentered", "recentring": "recentering", "recentres": "recenters",
          "behavioural": "behavioral", "behaviourally": "behaviorally", "colourful": "colorful",
          "colourless": "colorless", "colourway": "colorway", "colourways": "colorways",
          "favourite": "favorite", "favourites": "favorites",
          "favourable": "favorable", "neighbourhood": "neighborhood",
          "neighbourhoods": "neighborhoods", "neighbouring": "neighboring",
          "honourable": "honorable", "humourous": "humorous", "labourious": "laborious",
          "travellers": "travelers"}
#: The -our family's endings. One that begins -is takes -iz with the stem: colourising, colorizing.
_OUR_SUFFIXES = ["", "s", "ed", "ing", "er", "ers", "ful", "less", "ist", "ists", "able", "ably", "ite",
                 "ites", "al", "ally", "ly", "ings", "ize", "ise", "ised", "ises", "ising", "iser", "isers",
                 "isable", "isation", "isations"]


def _build():
    table = dict(_WORDS)
    for stem in _OUR:
        am = stem[:-2] + "r"
        for suf in _OUR_SUFFIXES:
            ize = suf.startswith("is") and not suf.startswith("ist")
            table.setdefault(stem + suf, am + ("iz" + suf[2:] if ize else suf))
    for gb, am in _RE.items():
        table.setdefault(gb, am)
        table.setdefault(gb + "s", am + "s")
    for stem in _ISE:
        if stem.endswith("_"):
            continue
        if stem.endswith("ys"):  # analys -> analyz
            base_am = stem[:-1] + "z"
            for suf in ["e", "ed", "es", "ing", "er", "ers"]:
                w = stem + suf
                if w not in KEEP:
                    table.setdefault(w, base_am + suf)
            continue
        base_am = stem[:-1] + "z"
        for suf in ["e", "ed", "es", "ing", "er", "ers", "ation", "ations", "able", "ational", "ationally"]:
            w = stem + suf
            if w not in KEEP:
                table.setdefault(w, base_am + suf)
    for gb, am in _DOUBLE.items():
        for suf in _DOUBLE_SUFFIXES:
            table.setdefault(gb + suf, am + suf)
    for k in list(table):
        if k in KEEP:
            table.pop(k)
    return table


TABLE = _build()
WORD_RE = re.compile(r"(?<![\w.$@`'-])[A-Za-z]+(?![\w`(])")
#: Names another API spells its own way, kept as written: Blender's operator result.
FOREIGN = {"CANCELLED"}


def american(word: str):
    """The American spelling of *word*, or None when it is not a British form we know."""
    if word in FOREIGN:
        return None
    low = word.lower()
    am = TABLE.get(low)
    if am is None or am == low:
        return None
    if word.isupper():
        return am.upper()
    if word[0].isupper():
        return am[0].upper() + am[1:]
    if word.islower():
        return am
    return None  # mixed case (an identifier): leave it


# --- Python: comments, docstrings, sentence strings ------------------------------------
WORD = re.compile(r"[A-Za-z]+")
#: Inline code. A double-backtick literal may run over a line end, never over a blank line.
BACKTICKS = re.compile(r"``(?:(?!``|\n[ \t]*\n)[\s\S])*``|`[^`\n]*`")
#: A string that is one word: it names something (a key, a value, a mode).
_LONE_STRING = re.compile(r"[A-Za-z]{0,2}('''|\"\"\"|'|\")([A-Za-z_]\w*)\1$")
FSTRING_FIELD = re.compile(r"\{[^{}]*\}")
#: An example and the output under it, to the next blank line: code, in a docstring.
DOCTEST = re.compile(r"^[ \t]*>>> [^\n]*(?:\n(?![ \t]*(?:\n|\Z))[^\n]*)*", re.M)
#: The hyphenated run a word ends is a flag when a hyphen opens it: --colour, --no-colour.
_FLAG = re.compile(r"(?<![\w-])-[\w-]*$")
KEY_CALLS = {"get", "pop", "setdefault", "getattr", "setattr", "hasattr", "delattr", "findChild",
             "findChildren", "setObjectName", "objectName", "property", "setProperty", "startswith",
             "endswith", "index", "count", "find", "rfind", "split", "rsplit", "strip", "lstrip", "rstrip",
             "removeprefix", "removesuffix", "attributeQuery", "getAttr", "setAttr", "addAttr",
             "listAttr", "connectAttr", "objExists", "ls", "nodeType", "match", "fullmatch", "search",
             "compile", "sub", "subn", "fnmatch", "glob", "rglob", "joinpath", "with_name", "with_suffix",
             "environ", "getenv", "value", "setValue", "contains", "remove", "discard", "add", "append",
             "format", "join"}
KEY_KWARGS = {"name", "key", "object_name", "objectName", "kind", "type", "id", "attr", "attribute",
              "node_type", "mode", "role", "token", "tag", "tags", "channel", "category", "family", "label_key"}
NAME_LIKE = re.compile(r"^[A-Z][A-Za-z0-9]*( [A-Z0-9][A-Za-z0-9]*){0,3}$")


def _docstring_nodes(tree):
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                out.add(id(body[0].value))
    return out


def _string_context(node, parent):
    """'doc' | 'key' | 'prose' | 'name' -- how a string constant is used."""
    p = parent.get(node)
    if isinstance(p, ast.Dict) and node in p.keys:
        return "key"
    if isinstance(p, ast.Compare):
        return "key"
    if isinstance(p, ast.Subscript):
        return "key"
    if isinstance(p, (ast.Set,)):
        return "key"
    if isinstance(p, ast.keyword) and p.arg in KEY_KWARGS:
        return "key"
    if isinstance(p, ast.Call):
        func = p.func
        fname = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if fname in KEY_CALLS:
            return "key"
        if isinstance(func, ast.Attribute) and node is func.value:
            return "key"  # "…".method(...)
    if isinstance(p, (ast.Tuple, ast.List)):
        gp = parent.get(p)
        if isinstance(gp, ast.Compare) or (isinstance(gp, ast.Call) and getattr(gp.func, "attr", getattr(gp.func, "id", "")) in KEY_CALLS):
            return "key"
    return "prose"


def _codey(text, start, end):
    """Is the word text[start:end] used like code in its prose?"""
    before = text[start - 1] if start > 0 else " "
    before2 = text[start - 2] if start > 1 else " "
    after = text[end] if end < len(text) else " "
    after2 = text[end + 1] if end + 1 < len(text) else " "
    if before in "._$@#\\/:{[<^" or after in "_([{=<>/\\":
        return True  # a path, an attribute, a call, a footnote's label
    if before == "-" and _FLAG.search(text, 0, start):
        return True  # --flag, -flag, --no-flag
    if after == "." and after2.isalpha():
        return True  # word.attr
    if before == "=" or (before == " " and before2 == "=") or (after == " " and after2 == "="):
        return True  # an assignment, either side of it
    if before in "\"'" and after in "\"'":
        return True  # alone in quotes: a value, or the word itself
    return False


def fix_prose(text, protected, kind):
    """Return (new_text, [(old, new)]) for a prose run (a comment, a docstring, a sentence)."""
    masked = [(m.start(), m.end()) for m in BACKTICKS.finditer(text)]
    if kind == "fstring":
        masked += [(m.start(), m.end()) for m in FSTRING_FIELD.finditer(text)]
    if kind != "comment":
        masked += [(m.start(), m.end()) for m in DOCTEST.finditer(text)]
    out, changes, last = [], [], 0
    for m in WORD.finditer(text):
        s, e = m.start(), m.end()
        if any(a <= s < b for a, b in masked):
            continue
        w = m.group(0)
        if w in protected:
            continue
        am = american(w)
        if not am or _codey(text, s, e):
            continue
        out.append(text[last:s])
        out.append(am)
        changes.append((w, am))
        last = e
    out.append(text[last:])
    return "".join(out), changes


#: A Python comment or string literal, read without the tokenizer (about thirty
#: times as fast): enough to tell a file that has no British word in prose.
_PY_PROSE = re.compile(
    r"#[^\n]*"
    r"|[A-Za-z]{0,2}(?:'''(?:[^\\]|\\[\s\S])*?'''|\"\"\"(?:[^\\]|\\[\s\S])*?\"\"\")"
    r"|[A-Za-z]{0,2}(?:'(?:[^'\\\n]|\\[\s\S])*'|\"(?:[^\"\\\n]|\\[\s\S])*\")"
)
#: A word of prose that is not part of a longer name.
_PROSE_WORD = re.compile(r"(?<![_.])[A-Za-z]+(?![_(])")
_NAME = re.compile(r"[A-Za-z_]\w*")


def _may_hold(src):
    """Whether a comment or a string of *src* holds a British word that is no name in
    its code. A word that is a name in the file is never a finding, so most files stop
    here: the British word they hold is an identifier."""
    names = set(_NAME.findall(_PY_PROSE.sub(" ", src)))
    return any(
        word.lower() in TABLE and word not in names
        for found in _PY_PROSE.finditer(src)
        for word in _PROSE_WORD.findall(found.group(0))
    )


def _lines(text):
    """*text*'s lines with their ends, split at a line feed only: ``str.splitlines`` also
    splits at a form feed and a line separator, which no tokenizer counts as a line."""
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _whole_strings(tokens, src, offsets):
    """*tokens* with each f-string as the one STRING token Python 3.11 reads it as (3.12
    reads it in parts, and the names in its fields with them), so every Python counts alike."""
    opening, closing = getattr(tokenize, "FSTRING_START", None), getattr(tokenize, "FSTRING_END", None)
    if opening is None:
        return tokens
    out, depth, first = [], 0, None
    for tok in tokens:
        if tok.type == opening:
            first = first if depth else tok
            depth += 1
        elif tok.type == closing:
            depth -= 1
            if not depth:
                a = offsets[first.start[0] - 1] + first.start[1]
                b = offsets[tok.end[0] - 1] + tok.end[1]
                out.append(tokenize.TokenInfo(tokenize.STRING, src[a:b], first.start, tok.end, first.line))
        elif not depth:
            out.append(tok)
    return out


def scan(src, fix=()):
    """Findings [(line, category, old, new)], and the source with the categories in *fix* swapped."""
    if not _may_hold(src):
        return [], src
    offsets = [0]
    for ln in _lines(src):
        offsets.append(offsets[-1] + len(ln))
    try:
        tokens = _whole_strings(list(tokenize.generate_tokens(io.StringIO(src).readline)), src, offsets)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return [], src
    protected = {tok.string for tok in tokens if tok.type == tokenize.NAME}
    lone = (_LONE_STRING.match(tok.string) for tok in tokens if tok.type == tokenize.STRING)
    protected.update(found.group(2) for found in lone if found)
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        return [], src
    # One walk of the tree, a node before its children: each node's parent, the
    # docstrings, and the string that starts at each position (an f-string before its parts).
    parent, docs, by_pos, stack = {}, set(), {}, [tree]
    while stack:
        node = stack.pop()
        for child in ast.iter_child_nodes(node):
            parent[child] = node
            stack.append(child)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first.value))
        elif isinstance(node, ast.JoinedStr) or (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            by_pos.setdefault((node.lineno, node.col_offset), node)
    edits, findings = [], []
    current_node = None
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            new, ch = fix_prose(tok.string, protected, "comment")
            cat = "comment"
        elif tok.type == tokenize.STRING:
            node = by_pos.get(tok.start)
            if node is not None:
                current_node = node
            node = current_node
            if node is None:
                continue
            if id(node) in docs:
                cat = "doc"
            else:
                cat = _string_context(node, parent)
                if cat == "key":
                    continue
                body = tok.string
                inner = re.sub(r"^[rRbBuUfF]*('''|\"\"\"|'|\")", "", body)
                if " " not in inner:
                    continue  # a word or a key, never prose
                plain = FSTRING_FIELD.sub("", inner).strip(" '\"")
                if NAME_LIKE.match(plain):
                    cat = "name"
            kind = "fstring" if re.match(r"^[rRbB]*[fF]", tok.string) else "string"
            prefix = re.match(r"^[rRbBuUfF]*('''|\"\"\"|'|\")", tok.string)
            if prefix and "b" in prefix.group(0).lower().split(prefix.group(1))[0]:
                continue  # bytes
            new, ch = fix_prose(tok.string, protected, kind)
        else:
            continue
        if ch:
            for old, am in ch:
                findings.append((tok.start[0], cat, old, am))
            if cat in fix:
                a = offsets[tok.start[0] - 1] + tok.start[1]
                b = offsets[tok.end[0] - 1] + tok.end[1]
                edits.append((a, b, new))
    if edits:
        out, last = [], 0
        for a, b, new in sorted(edits):
            out.append(src[last:a])
            out.append(new)
            last = b
        out.append(src[last:])
        return findings, "".join(out)
    return findings, src


# --- Markdown ---------------------------------------------------------------------------
FENCE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
LINK_TARGET = re.compile(r"\]\(([^)\s]*)(\s+\"[^\"]*\")?\)")
REF_DEF = re.compile(r"^\s*\[[^\]]+\]:\s*\S+")
URL = re.compile(r"https?://\S+|www\.\S+")
HTML_TAG = re.compile(r"<[^>\n]+>")


def _mask_spans(line):
    spans = []
    for rx in (INLINE_CODE, URL, HTML_TAG):
        spans += [(m.start(), m.end()) for m in rx.finditer(line)]
    for m in LINK_TARGET.finditer(line):
        spans.append((m.start(1), m.end(1)))
    return spans


def _fix_fragment(target):
    """A relative link's #fragment carries a heading's words: convert them with the heading."""
    if "://" in target or "#" not in target:
        return target, []
    path, frag = target.split("#", 1)
    new, ch = fix_prose(frag.replace("-", " "), set(), "comment")
    if not ch:
        return target, []
    return path + "#" + new.replace(" ", "-"), ch


#: A marker a generator writes its block after: ``<!-- help:tool -->``, ``<!-- records:begin -->``.
MARKER = re.compile(r"<!--\s*(/?[\w.:-]+)\s*-->")


def _generated(lines):
    """The indexes of the lines between a marker and its close (``<!-- /name -->``,
    ``name:end`` for ``name:begin``, ``name_end`` for ``name_start``): a generator
    writes them from their source, so they are that source's text."""
    inside, index = set(), 0
    while index < len(lines):
        opened = MARKER.search(lines[index])
        name = opened.group(1) if opened and not opened.group(1).startswith("/") else ""
        closes = ["/" + name] + [name[: -len(a)] + b for a, b in ((":begin", ":end"), ("_start", "_end")) if name.endswith(a)]
        end = next(
            (at for at in range(index + 1, len(lines)) if any(m.group(1) in closes for m in MARKER.finditer(lines[at]))),
            None,
        ) if name else None
        if end is None:
            index += 1
            continue
        inside.update(range(index + 1, end))
        index = end
    return inside


def _front_matter(lines):
    """How many of a page's first lines are its front matter (``---`` to ``---``): data a
    program reads (a name, a path pattern), so kept as written."""
    if not lines or lines[0].strip() != "---":
        return 0
    return next((at + 1 for at in range(1, len(lines)) if lines[at].strip() in ("---", "...")), 0)


def fix_markdown(text):
    out, findings = [], []
    in_fence = False
    lines = _lines(text)
    generated = _generated(lines)
    generated.update(range(_front_matter(lines)))
    for n, line in enumerate(lines, 1):
        if FENCE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence or REF_DEF.match(line) or (n - 1) in generated:
            out.append(line)
            continue
        spans = sorted(_mask_spans(line))
        pieces, last = [], 0
        for a, b in spans:
            if a < last:
                continue
            seg, ch = fix_prose(line[last:a], set(), "comment")
            pieces.append(seg)
            findings += [(n, "md", o, w) for o, w in ch]
            kept = line[a:b]
            if line[a - 2:a] == "](":
                kept, ch2 = _fix_fragment(kept)
                findings += [(n, "md-anchor", o, w) for o, w in ch2]
            pieces.append(kept)
            last = b
        seg, ch = fix_prose(line[last:], set(), "comment")
        pieces.append(seg)
        findings += [(n, "md", o, w) for o, w in ch]
        out.append("".join(pieces))
    return "".join(out), findings


# --- C-family (C#, JS, HLSL, GLSL, shader) -------------------------------------------------
TOKEN = re.compile(
    r"(?P<lc>//[^\n]*)"
    r"|(?P<bc>/\*.*?\*/)"
    r"|(?P<vs>@\"(?:[^\"]|\"\")*\")"
    r"|(?P<is>\$\"(?:[^\"\\\n]|\\.)*\")"
    r"|(?P<s>\"(?:[^\"\\\n]|\\.)*\")"
    r"|(?P<sq>'(?:[^'\\\n]|\\.)*')"
    r"|(?P<tl>`(?:[^`\\]|\\.)*`)",
    re.S,
)
#: Unity's names for its own types, kept as written wherever a C-family file mentions them.
UNITY = {"Behaviour", "Behaviours"}
KEYISH_BEFORE = re.compile(
    r"(==|!=|case|\[|Find\(|FindProperty\(|GetComponent|nameof|AddToClassList\(|RemoveFromClassList\("
    r"|ClassListContains\(|Q<[^>]*>\(|Q\(|Shader\.(Find|PropertyToID)\(|SetFloat\(|SetColor\(|SetTexture\("
    r"|GetFloat\(|EnableKeyword\(|DisableKeyword\(|HasProperty\(|querySelector|getElementById"
    r"|classList\.\w+\(|\.get\(|\.has\(|\.set\(|addEventListener\()\s*$"
)


def fix_clike(text, fix=("comment",)):
    """Findings in comments and sentence strings, and *text* with the categories in *fix* swapped.
    A word that is also a name in the code, or a string of its own there, is left as it is."""
    protected = UNITY | set(_NAME.findall(TOKEN.sub(" ", text)))
    protected.update(
        found.group(0)[1:-1]
        for found in TOKEN.finditer(text)
        if found.lastgroup in ("s", "sq") and _NAME.fullmatch(found.group(0)[1:-1])
    )
    out, findings, last = [], [], 0
    for m in TOKEN.finditer(text):
        kind = m.lastgroup
        tok = m.group(0)
        start = m.start()
        line = text.count("\n", 0, start) + 1
        if kind in ("lc", "bc"):
            new, ch = fix_prose(tok, protected, "comment")
            cat = "comment"
        else:
            inner = tok[2:-1] if kind in ("vs", "is") else tok[1:-1]
            if " " not in inner:
                continue
            before = text[max(0, start - 60):start]
            if KEYISH_BEFORE.search(before):
                continue
            new, ch = fix_prose(tok, protected, "fstring" if kind in ("is", "tl") else "string")
            cat = "prose"
        if ch:
            findings += [(line, cat, o, w) for o, w in ch]
            if cat in fix:
                out.append(text[last:start])
                out.append(new)
                last = m.end()
    out.append(text[last:])
    return "".join(out), findings


# --- A panel's text (.ui) ---------------------------------------------------------------
UI_STRING = re.compile(r"(<string(?:\s[^>]*)?>)(.*?)(</string>)", re.S)


def fix_ui(text, fix=()):
    """Findings in a Designer file's ``<string>`` text (a label, a tooltip), and *text*
    with them swapped when ``"prose"`` is in *fix*. A string of one word is a name."""
    out, findings, last = [], [], 0
    for m in UI_STRING.finditer(text):
        inner = m.group(2)
        if " " not in inner.strip():
            continue
        new, ch = fix_prose(inner, set(), "string")
        if ch:
            line = text.count("\n", 0, m.start(2)) + 1
            findings += [(line, "prose", o, w) for o, w in ch]
            if "prose" in fix:
                out += [text[last:m.start(2)], new]
                last = m.end(2)
    out.append(text[last:])
    return "".join(out), findings


# --- One file ----------------------------------------------------------------------------
#: What is swapped by default: read by a person, run by nothing.
SAFE = ("comment", "doc", "md", "md-anchor")
#: What ``--strings`` adds: text a person reads that code also carries.
STRINGS = ("prose",)
#: History (a changelog, an archive), generated text, and the words themselves (this file
#: and its tests): never read here.
_SKIPPED = re.compile(
    r"(?:^|/)CHANGELOG[^/]*$|(?:^|/)archive/|\.g\.cs$|_ui\.py$|(?:^|/)(?:test_)?american_spelling\.py$",
    re.IGNORECASE,
)
_QUICK = re.compile(r"[A-Za-z]{4,}")
#: What a generated file says of itself in its first lines: its text is its source's. The
#: banner word is in capitals; a file that only speaks of generated things is read.
_GENERATED_FILE = re.compile(r"\bGENERATED\b|(?i:do not edit)")


def covered(rel: str) -> bool:
    """Whether *rel* (a repo-relative path) is a file this reads."""
    return rel.endswith((".py", ".md", ".cs", ".ui")) and not _SKIPPED.search(rel)


def _shape(src: str, strings: bool) -> Optional[str]:
    """*src*'s syntax tree with its docstrings blanked (every string, with *strings*):
    equal before and after a swap, nothing else changed. None when it does not parse."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        return None
    docs = _docstring_nodes(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and (strings or id(node) in docs):
            node.value = ""
    return ast.dump(tree)


def convert(rel: str, text: str, fix: Sequence[str] = ()) -> Tuple[List[tuple], str]:
    """Each British spelling in *text*'s prose as ``(line, category, old, new)``, and
    *text* with the categories in *fix* swapped (unchanged with none, or when a Python
    file's tree would not stay the same)."""
    if not covered(rel) or not ({word.lower() for word in _QUICK.findall(text)} & TABLE.keys()):
        return [], text
    if _GENERATED_FILE.search(text[:600]):
        return [], text
    if rel.endswith(".py"):
        findings, new = scan(text, fix)
        if new != text and _shape(new, "prose" in fix) != _shape(text, "prose" in fix):
            return findings, text
        return findings, new
    if rel.endswith(".md"):
        new, findings = fix_markdown(text)
        return findings, (new if "md" in fix else text)
    if rel.endswith(".cs"):
        new, findings = fix_clike(text, fix)
        return findings, new
    new, findings = fix_ui(text, fix)
    return findings, new


# --- The frozen counts -------------------------------------------------------------------
def load_baseline(path: Optional[str] = None) -> Dict[str, Dict[str, int]]:
    """``{repo: {path: count}}``: the British spellings each file held when frozen; ``{}`` with no
    file. A file that is not UTF-8 JSON of that shape raises ``ValueError`` naming it, never
    reads as empty."""
    path = path or BASELINE
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return {}
    try:
        frozen = json.loads(data.decode("utf-8"))
    except ValueError as error:  # UnicodeDecodeError too
        raise ValueError(f"{path} is not a valid baseline: {error}") from error
    if not isinstance(frozen, dict) or not all(
        isinstance(counts, dict) and all(isinstance(count, int) for count in counts.values()) for counts in frozen.values()
    ):
        raise ValueError(f"{path} is not a valid baseline: not {{repo: {{path: count}}}}")
    return frozen


def write_baseline(frozen: Dict[str, Dict[str, int]], path: Optional[str] = None) -> None:
    with open(path or BASELINE, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(frozen, handle, indent=1, sort_keys=True)
        handle.write("\n")


def gone(repo_dir: str, frozen: Dict[str, int]) -> List[str]:
    """The frozen paths that are no longer files of *repo_dir*: moved, renamed or deleted."""
    return [rel for rel in frozen if not os.path.isfile(os.path.join(repo_dir, rel))]


def over(counts: Dict[str, int], frozen: Dict[str, int], gone: Sequence[str] = ()) -> Dict[str, Tuple[int, int]]:
    """``{path: (count, frozen count)}`` for each file holding more than was frozen.

    A file that moved brings its count with it: the files with nothing frozen may hold,
    between them, what the frozen paths in *gone* held. The repo's count still only falls.
    """
    grown = {rel: (count, frozen.get(rel, 0)) for rel, count in sorted(counts.items()) if count > frozen.get(rel, 0)}
    arrived = sum(count for rel, (count, _) in grown.items() if rel not in frozen)
    if 0 < arrived <= sum(frozen[rel] for rel in gone):
        return {rel: pair for rel, pair in grown.items() if rel in frozen}
    return grown


# --- The run -----------------------------------------------------------------------------
def _gate():
    """``check_english_only``: its listing and exemptions are this run's too."""
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import check_english_only

    return check_english_only


_ENDING = re.compile(r"\r\n|\r|\n")


def _read(path: str) -> Optional[Tuple[str, bytes, List[str]]]:
    """``(text with LF endings, byte order mark, each line's own ending)`` of a UTF-8
    file; None for a file that is not UTF-8."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return None
    mark = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    try:
        text = raw[len(mark):].decode("utf-8")
    except UnicodeDecodeError:
        return None
    return _ENDING.sub("\n", text), mark, _ENDING.findall(text)


def _write(path: str, text: str, mark: bytes, endings: Sequence[str]) -> bool:
    """Write *text* with the byte order mark and the line endings it was read with.
    False, writing nothing, when its lines are no longer the ones read (a swap moves none)."""
    lines = text.split("\n")
    if len(lines) != len(endings) + 1:
        return False
    body = "".join(line + ending for line, ending in zip(lines, endings)) + lines[-1]
    with open(path, "wb") as handle:
        handle.write(mark + body.encode("utf-8"))
    return True


def found(repo_dir: str, label: str) -> Dict[str, List[tuple]]:
    """``{path: findings}`` for each of *repo_dir*'s files holding a British spelling.

    Raises:
        subprocess.CalledProcessError: git could not list the repo.
    """
    gate, held = _gate(), {}
    for rel in gate._publishable_files(repo_dir):
        if not covered(rel) or gate._exempt(label, rel):
            continue
        read = _read(os.path.join(repo_dir, rel))
        if read:
            findings, _ = convert(rel, read[0])
            if findings:
                held[rel] = findings
    return held


def _changed(repo_dir: str) -> set:
    """The paths of *repo_dir* with an uncommitted change."""
    done = subprocess.run(
        ["git", "-C", repo_dir, "status", "--porcelain", "-z", "--untracked-files=all"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
    )
    return {entry[3:] for entry in done.stdout.decode("utf-8", "replace").split("\0") if len(entry) > 3}


def fix_repo(repo_dir: str, label: str, fix: Sequence[str], skip: Sequence[str] = (), write: bool = True) -> Dict[str, int]:
    """Swap the categories in *fix* through *repo_dir*'s committed files: ``{path: swaps}``.
    A file with an uncommitted change, or under a *skip* pattern, is left as it is."""
    gate, busy, done = _gate(), _changed(repo_dir), {}
    for rel in gate._publishable_files(repo_dir):
        if not covered(rel) or gate._exempt(label, rel) or rel in busy or any(fnmatch.fnmatchcase(rel, pattern) for pattern in skip):
            continue
        path = os.path.join(repo_dir, rel)
        read = _read(path)
        if not read:
            continue
        text, mark, endings = read
        findings, new = convert(rel, text, fix)
        if new == text or (write and not _write(path, new, mark, endings)):
            continue
        done[rel] = sum(1 for _, category, _, _ in findings if category in fix)
    return done


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repos", nargs="*", help="repo folders under the workspace (default: all)")
    parser.add_argument("--workspace", default=WORKSPACE)
    parser.add_argument("--strings", action="store_true", help="sentence strings and .ui text too (behavior: run the suite)")
    parser.add_argument("--skip", action="append", default=[], metavar="GLOB", help="a repo-relative path to leave alone (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="say what would change; write nothing")
    parser.add_argument("--freeze", action="store_true", help="refreeze the counts only; swap nothing")
    args = parser.parse_args(argv)

    names = list(args.repos) or _gate().workspace_repos(args.workspace)
    fix = SAFE + (STRINGS if args.strings else ())
    frozen = load_baseline()
    for name in names:
        repo_dir = os.path.join(args.workspace, name)
        if not os.path.exists(os.path.join(repo_dir, ".git")):
            print(f"[spelling] not a git repo: {repo_dir}")
            return 2
        if not args.freeze:
            done = fix_repo(repo_dir, name, fix, args.skip, write=not args.dry_run)
            verb = "would swap" if args.dry_run else "swapped"
            print(f"[spelling] {name}: {verb} {sum(done.values())} in {len(done)} file(s)")
        if args.dry_run:
            continue
        now = {rel: len(findings) for rel, findings in found(repo_dir, name).items()}
        grown = over(now, frozen[name], gone(repo_dir, frozen[name])) if name in frozen else {}
        if grown:
            for rel, (count, was) in grown.items():
                print(f"  {name}/{rel}: {count} (frozen: {was})")
            print(f"[spelling] {name}: NOT refrozen, {len(grown)} file(s) hold more than was frozen. Fix them: a count only falls.")
            return 1
        frozen[name] = now  # kept at zero too: a repo's first freeze is its only free one
        print(f"[spelling] {name}: {sum(now.values())} left in {len(now)} file(s), frozen")
    if not args.dry_run:
        write_baseline(frozen)
    return 0


if __name__ == "__main__":
    sys.exit(main())

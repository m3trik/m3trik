#!/usr/bin/python
# coding=utf-8
"""Holds each hand-off document a suite's child app writes or reads to its declared shape.

A suite that carries a scene between apps runs each step in a child it starts.
The child calls :func:`watch` before its bridges run: each document one of them
writes, reads or works out of a ``.ma`` is held to ``ptk.TransferSections`` and said on a line of the
child's output. The suite gives that output to :func:`said`. So the documents
checked are the ones real scenes made, in the app that made them.
"""

import json

MARK = "===SECTIONS=== "


def watch():
    """From here on, hold every hand-off document this process writes or reads."""
    import pythontk as ptk

    manifest, sidecar = ptk.HandoffManifest, ptk.Sidecar
    write, read, work_out = sidecar.write, sidecar.read.__func__, ptk.MaReading.manifest

    def hold(document):
        if document.spec is manifest.SPEC and document.present:
            row = {
                "sections": [name for name in manifest.SECTIONS if document.carries(name)],
                "problems": ptk.TransferSections.problems(document),
            }
            print(MARK + json.dumps(row), flush=True)

    def writes(self, *args, **kwargs):
        hold(self)
        return write(self, *args, **kwargs)

    def reads(cls, *args, **kwargs):
        document = read(cls, *args, **kwargs)
        hold(document)
        return document

    def works_out(self, *args, **kwargs):
        document = work_out(self, *args, **kwargs)
        hold(document)
        return document

    sidecar.write, sidecar.read, ptk.MaReading.manifest = writes, classmethod(reads), works_out


def said(text):
    """``(sections, problems)`` of every document a child's output *text*
    names: the sections any of them carried, and each break, once."""
    sections, problems = set(), []
    for line in text.splitlines():
        if not line.startswith(MARK):
            continue
        row = json.loads(line[len(MARK):])
        sections.update(row["sections"])
        problems.extend(p for p in row["problems"] if p not in problems)
    return sections, problems

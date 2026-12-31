#!/usr/bin/env python3
# coding=utf-8
"""What a run's findings were worth once somebody tried them: the record the next run reads.

A challenge says what its reviewers could argue and what the files confirm. Whether acting on a finding helped
shows only when it is built or measured, so that is recorded here, a finding at a time, and what building showed
that no finding named. ``challenge.py`` shows the record in every plan and holds each new frame against it.

    python worth.py                                    # what earlier findings came to, and the runs nobody tried
    python worth.py <run>                              # one run's findings and what came of each
    python worth.py <run> F4 worked "<evidence>"       # one tried: worked, changed, wrong or needless
    python worth.py <run> missed "<what>" --seat "<who would have caught it>"

``<run>`` is its result file, or the id a plan names it by (which serves once the file is gone). Everything but
the word and the evidence is taken from the result.

The reviewers never see any of this: told which findings paid, they would raise what paid. Counts are given,
never a percent, and always beside how many nobody tried, since people record what they built.
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from usage_gate import home  # (beside this file)

#: What a finding can come to, and what each word says.
WORTH = {
    "worked": "acted on as it said (built so, or the design dropped for it), and it held",
    "changed": "the problem was real, the fix was another",
    "wrong": "the claim did not hold in reality",
    "needless": "true, and not worth having",
}
#: What a finding rests on (:func:`basis`), as a reader is told it.
BASIS = {"files": "confirmed in the files", "text": "argued from the text", "open": "left open", "frame": "named by the frame check"}
#: This command, as a person or an agent types it from anywhere.
COMMAND = 'python "%s"' % Path(__file__).resolve().as_posix()


def basis(defect):
    """What a *defect* of a result rests on: a line the run opened in the files, the proposal's text alone, or
    nothing yet. The first is what a run learned of the real thing; the second is an argument."""
    return ("files" if (defect.get("settled") or {}).get("verdict") == "CONFIRMED"
            else "text" if defect.get("verified") == "VERIFIED" else "open")


def findings(result):
    """What somebody can try of a *result*, as the record keeps it: its defects, and each rival its frame check
    named (``R1``...), which is worth building where a trial is small."""
    rivals = [str(r) for r in (result.get("frame") or {}).get("missing_rivals") or [] if str(r).strip()]
    return [{"id": d["id"], "severity": d.get("severity"), "basis": basis(d), "seat": d.get("seat"), "claim": d.get("claim")}
            for d in result.get("defects") or []] + [
        {"id": "R%d" % n, "severity": None, "basis": "frame", "seat": "The frame check", "claim": rival} for n, rival in enumerate(rivals, 1)]


class Worth:
    """The record: a file of JSON lines, each a run with its findings, what one finding came to, or what a run
    missed. Lines are only ever added (sessions write at once, and a later line on a finding corrects an earlier).

    Parameters:
        path: The record (default: ``worth.jsonl`` in the user's cache folder, beside the usage calibration).
    """

    def __init__(self, path=None):
        self.path = Path(path) if path else home() / "worth.jsonl"
        self.unread = 0  # lines the last reading could not use

    def runs(self):
        """The runs on record, oldest first: each its line, with ``worth`` and ``evidence`` on every finding
        somebody tried, and what it ``missed``. A later run of the same subject takes the place of one nobody
        tried, and its cost: a run goes on from a limit or a failed agent by the same command again."""
        runs, self.unread = {}, 0
        lines = self.path.read_text(encoding="utf-8").split("\n") if self.path.is_file() else []
        for line in filter(str.strip, lines):
            try:
                entry = json.loads(line)
                if "findings" in entry:
                    before = next((r for r in runs.values() if self.unsaid(r) and r["subject"] and r["subject"] == entry["subject"]), None)
                    if before:
                        del runs[before["run"]]
                        entry["usd"] += before["usd"]
                    runs[entry["run"]] = dict(entry, missed=[])
                elif "missed" in entry:
                    runs[entry["run"]]["missed"].append({"what": entry["missed"], "seat": entry["seat"]})
                else:
                    found = {f["id"]: f for f in runs[entry["run"]]["findings"]}[entry["finding"]]
                    found.update(worth=entry["worth"], evidence=entry["evidence"])
            except (ValueError, KeyError, TypeError):
                self.unread += 1
        return list(runs.values())

    # ---- recording ------------------------------------------------------------------------------------------------

    def add(self, path):
        """The run whose result file is *path*, put on record where it is not there yet. A run is known by its
        result's bytes, so a file moved or copied is the same run."""
        try:
            raw = Path(path).read_bytes()
            result = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError) as error:
            raise SystemExit("no run on record has the id %s, and no result can be read there: %s" % (path, error))
        result = result if isinstance(result, dict) else {}
        checked = result.get("mode") == "frame" or result.get("verdict") == "frame-findings"  # a run that went no further
        named = checked and (result.get("frame") or {}).get("missing_rivals")
        if not named and not (result.get("mode") == "run" and "defects" in result):
            raise SystemExit("%s is no paid run's result: nothing in it was found by anybody" % path)
        key = hashlib.sha256(raw).hexdigest()[:8]
        known = next((run for run in self.runs() if run["run"] == key), None)
        if known:
            return known
        about = result.get("run") or {}  # absent in a result older than this record
        own = next((t.get("design") for t in result.get("totals") or [] if t.get("subject")), None)
        self._write({
            "run": key,
            "at": about.get("at") or time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(path))),
            "title": about.get("title") or own or Path(path).stem,
            "subject": about.get("subject"), "template": about.get("template"), "models": about.get("models"),
            "usd": (result.get("cost") or {}).get("usd") or 0.0, "result": Path(path).resolve().as_posix(),
            "findings": findings(result),
        })
        return self.find(key)

    def find(self, name):
        """The run *name* names: its id on record, or its result file (which joins the record)."""
        return next((run for run in self.runs() if run["run"] == name), None) or self.add(name)

    def tried(self, name, finding, word, evidence):
        """Record what *finding* of the run *name* came to: a *word* of ``WORTH`` and the *evidence*, a test or a
        number. Returns the finding."""
        finding, evidence = finding.strip().upper(), " ".join(evidence.split())
        if word not in WORTH:
            raise SystemExit("a finding comes to one of %s; not %r" % (", ".join(WORTH), word))
        if not evidence:
            raise SystemExit("what is the evidence? One line: the test, or the number measured")
        run = self.find(name)
        found = next((f for f in run["findings"] if f["id"] == finding), None)
        if not found:
            raise SystemExit("%s is no finding of \"%s\", which left %s; one it refuted that proved real is `missed`"
                             % (finding, run["title"], ", ".join(f["id"] for f in run["findings"]) or "none"))
        self._write({"run": run["run"], "at": time.strftime("%Y-%m-%d"), "finding": finding, "worth": word, "evidence": evidence})
        return dict(found, worth=word, evidence=evidence)

    def missed(self, name, what, seat):
        """Record *what* building showed that no finding of the run *name* said, and the *seat* or lens that would
        have caught it: the next frame's lesson."""
        what, seat = " ".join(what.split()), " ".join(seat.split())
        if not what or not seat:
            raise SystemExit("a miss needs what reality showed, and --seat: who would have caught it (\"only building it\" is an answer)")
        self._write({"run": self.find(name)["run"], "at": time.strftime("%Y-%m-%d"), "missed": what, "seat": seat})

    def _write(self, entry):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "ab", buffering=0) as handle:  # one write a line, so two sessions' lines never mix
            handle.write((json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8"))

    # ---- reading --------------------------------------------------------------------------------------------------

    @staticmethod
    def unsaid(run):
        """Whether nobody recorded a word of what came of *run*."""
        return not run["missed"] and not any(f.get("worth") for f in run["findings"])

    def bearing(self, kind=None):
        """The runs that bear on a frame of *kind* (its template): all but those of another named kind."""
        return [run for run in self.runs() if not kind or run["template"] in (None, kind)]

    @staticmethod
    def tally(findings):
        """How many of *findings* came to what, and how many nobody tried ("" where nobody tried any)."""
        words = [f.get("worth") for f in findings]
        if not any(words):
            return ""
        return ", ".join("%s %s" % (words.count(word), said) for word, said in
                         [(word, word) for word in WORTH] + [(None, "not tried")] if words.count(word))

    def fared(self, kind=None, seats=()):
        """What the findings of tried runs came to, a line each: by what they rest on, by severity, by each of
        *seats*. A run nobody tried counts in none."""
        found = [f for run in self.bearing(kind) if self.tally(run["findings"]) for f in run["findings"]]
        rows = [(said, "basis", key) for key, said in BASIS.items()] + [(s, "severity", s) for s in ("S1", "S2", "S3")] \
            + [("the seat %s" % seat, "seat", seat) for seat in seats]
        tallies = [(said, self.tally([f for f in found if f.get(field) == key])) for said, field, key in rows]
        return ["%s: %s" % row for row in tallies if row[1]]

    def misses(self, kind=None):
        """What building showed that no finding said, a line each."""
        return ['a run on "%s" missed: %s (who would have caught it: %s)' % (run["title"], miss["what"], miss["seat"])
                for run in self.bearing(kind) for miss in run["missed"]]

    def costs(self, kind=None):
        """What each tried run cost for every finding whose problem was real, a line each."""
        out = []
        for run in self.bearing(kind):
            if self.tally(run["findings"]):
                usd, real = run["usd"], sum(f.get("worth") in ("worked", "changed") for f in run["findings"])
                out.append('"%s" (%s, %s) cost $%.2f, %s' % (run["title"], run["at"], run["run"], usd, (
                    "$%.2f for each of the %s that worked or changed" % (usd / real, real) if real else
                    "and none of its %s findings worked or changed yet" % len(run["findings"]))))
        return out

    def lessons(self, kind=None, seats=()):
        """The record as a frame check is handed it: what findings came to, and what was missed."""
        fared = self.fared(kind, seats)
        words = "; ".join("%s = %s" % pair for pair in WORTH.items())
        return (["What earlier runs' findings came to once somebody built or measured them (%s): %s." % (words, "; ".join(fared))]
                if fared else []) + self.misses(kind)

    def lines(self, kind=None, seats=()):
        """The record as a person reads it before paying for a run of *kind* with *seats*."""
        return self.fared(kind, seats) + self.costs(kind) + self.misses(kind)

    def unclosed(self):
        """What keeps the loop from closing, a line each: the runs of which nobody recorded a word, and lines of
        the record that cannot be read."""
        runs = list(filter(self.unsaid, self.runs()))
        out = []
        if runs:
            out.append("nobody has said what came of the findings of %s: %s <id> <finding> %s \"<evidence>\"" % ("; ".join(
                '"%s" (%s, %s findings, $%.2f, id %s)' % (run["title"], run["at"], len(run["findings"]), run["usd"], run["run"])
                for run in runs), COMMAND, "|".join(WORTH)))
        if self.unread:
            out.append("%s line%s of %s could not be read" % (self.unread, "" if self.unread == 1 else "s", self.path))
        return out


def printable():
    """Let standard output print any text: a console's code page lacks letters a claim may hold."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")


def main(argv=None):
    printable()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0], usage=(
        'worth.py [<run> [<finding> %s "<evidence>" | missed "<what>" --seat "<who would have caught it>"]]' % "|".join(WORTH)))
    parser.add_argument("run", nargs="?", help="its result file, or its id on record")
    parser.add_argument("say", nargs="*", help="; ".join("%s: %s" % pair for pair in WORTH.items()))
    parser.add_argument("--seat", default="", help="with missed: the seat or lens that would have caught it")
    ns = parser.parse_args(argv)
    record = Worth()
    if ns.run is None:
        seats = sorted({str(f.get("seat")) for run in record.runs() for f in run["findings"]})
        print("\n".join(record.lines(seats=seats) + record.unclosed()) or "nothing on record yet: %s" % record.path)
    elif not ns.say:
        run = record.find(ns.run)
        print('"%s" (%s, id %s): %s' % (run["title"], run["at"], run["run"], run["result"]))
        for f in run["findings"]:
            print("%s %s, %s, %s: %s\n   %s" % (f["id"], f["severity"] or "rival", BASIS[f["basis"]], f["seat"], f["claim"],
                                                "%s: %s" % (f["worth"], f["evidence"]) if f.get("worth") else "not tried"))
        for miss in run["missed"]:
            print("missed: %s (%s)" % (miss["what"], miss["seat"]))
    elif len(ns.say) == 2 and ns.say[0] == "missed":
        record.missed(ns.run, ns.say[1], ns.seat)
        print("missed: %s" % ns.say[1])
    elif len(ns.say) == 3:
        found = record.tried(ns.run, *ns.say)
        print("%s (%s, %s) %s: %s" % (found["id"], found["severity"] or "rival", BASIS[found["basis"]], found["worth"], found["claim"]))
    else:
        parser.error("say what came of one finding, or what was missed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

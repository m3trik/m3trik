#!/usr/bin/env python
"""How long a piece of an agent's work took, and about how many tokens, from the session's own log.

    python m3trik/scripts/session_cost.py --since "2026-05-01 10:00" [--until <time>]
    python m3trik/scripts/session_cost.py --since <time> --review <file>.review.json --version v3 [--note <words>]

With ``--review`` it is kept with that version in the review of what was made
(``ptk.IssueReview.log_work``), so what a result cost stands beside what is wrong
with it. Without ``--log`` it reads the session it is run in.

- **Minutes** are those the session worked: the time it waited for a person (after
  a reply that ended a turn, or on a question) is left out. The agents it sent
  work inside that time, so theirs is not added.
- **Tokens** are what was written and what was read for the first time, by the
  session and by the agents it sent. What a session reads again with each step
  (from the cache, at a tenth of the price) is told apart: it grows with the
  session's length, not with the work.

Both are estimates: other work done in the same time counts too.
Exit 2: the log holds nothing in that time.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator, List, NamedTuple, Optional, Sequence

sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "pythontk"))


class Cost(NamedTuple):
    """What some work took."""

    minutes: float
    #: Tokens written, read for the first time, and read again from the cache.
    written: int
    new: int
    reread: int

    @property
    def tokens(self) -> int:
        """What was written and what was read for the first time."""
        return self.written + self.new


def moment(text: str) -> datetime:
    """A time as the log or a person writes it; one without a zone is this machine's."""
    return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).astimezone()


def _records(path: Path) -> Iterator[dict]:
    """The log's records that have a time, in the order they were written."""
    with open(path, encoding="utf8") as file:
        for line in file:
            try:
                record = json.loads(line)
            except ValueError:  # the line a running session is writing
                continue
            if isinstance(record, dict) and record.get("timestamp"):
                yield record


def _parts(record: dict) -> List[dict]:
    """The pieces of a record's message."""
    content = (record.get("message") or {}).get("content")
    return [part for part in content if isinstance(part, dict)] if isinstance(content, list) else []


def _usage(records: Sequence[dict]) -> List[dict]:
    """What each reply used, once: a reply is logged as several lines, each with all of it."""
    replies = {}
    for record in records:
        message = record.get("message") or {}
        if record.get("type") == "assistant" and message.get("usage"):
            replies[record.get("requestId") or message.get("id")] = message["usage"]
    return list(replies.values())


def _worked(records: Sequence[dict]) -> timedelta:
    """The time between the records, without what was spent waiting for a person."""
    worked, last, ended, asked = timedelta(), None, False, set()
    for record in sorted(records, key=lambda record: moment(record["timestamp"])):
        now, parts = moment(record["timestamp"]), _parts(record)
        kind, message = record.get("type"), record.get("message") or {}
        answers = {part.get("tool_use_id") for part in parts if part.get("type") == "tool_result"}
        waited = (ended and kind == "user" and not answers) or bool(answers & asked)
        if last is not None and not waited:
            worked += now - last
        last = now
        if kind == "assistant":
            ended = message.get("stop_reason") == "end_turn"
            asked |= {p.get("id") for p in parts if p.get("type") == "tool_use" and p.get("name") == "AskUserQuestion"}
        elif kind == "user":
            ended = False
    return worked


def read(log: Path, since: Optional[str] = None, until: Optional[str] = None) -> Cost:
    """What the session in *log* and the agents it sent took from *since* to *until*.

    Raises:
        ValueError: The log holds nothing in that time.
    """
    log = Path(log)
    low, high = (moment(since) if since else None), (moment(until) if until else None)

    def within(path: Path) -> List[dict]:
        found = []
        for record in _records(path):
            now = moment(record["timestamp"])
            if (low is None or now >= low) and (high is None or now <= high):
                found.append(record)
        return found

    own = within(log)
    if not own:
        raise ValueError(f"{log.name} holds nothing in that time.")
    used = _usage(own)
    for agent in sorted((log.with_suffix("") / "subagents").glob("*.jsonl")):
        used += _usage(within(agent))
    total = [sum(int(use.get(key) or 0) for use in used) for key in (
        "output_tokens", "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")]
    return Cost(round(_worked(own).total_seconds() / 60, 1), total[0], total[1] + total[2], total[3])


def this_session() -> Path:
    """The log of the session this runs in, or else the one written last on this machine."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    name = os.environ.get("CLAUDE_CODE_SESSION_ID") or "*"
    found = sorted(base.glob(f"*/{name}.jsonl"), key=lambda path: path.stat().st_mtime)
    if not found:
        raise ValueError(f"No session's log is in {base}: name one with --log.")
    return found[-1]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", type=Path, help="a session's .jsonl log; default: this session's")
    parser.add_argument("--since", help="from when: 2026-05-01 10:00, on this machine's clock")
    parser.add_argument("--until", help="to when; default: now")
    parser.add_argument("--review", help="the .review.json file to keep it in")
    parser.add_argument("--version", default="", help="with --review: the version of the result it made")
    parser.add_argument("--note", default="", help="with --review: what was done")
    args = parser.parse_args(argv)
    try:
        cost = read(args.log or this_session(), args.since, args.until)
        if args.review:
            import pythontk as ptk

            review = ptk.IssueReview.open(args.review)
            review.log_work(args.version, minutes=cost.minutes, tokens=cost.tokens, note=args.note)
            review.save()
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    print(f"{cost.minutes:g} min, about {cost.tokens:,} tokens ({cost.written:,} written, {cost.new:,} read new); "
          f"{cost.reread:,} read again from the cache")
    return 0


if __name__ == "__main__":
    sys.exit(main())

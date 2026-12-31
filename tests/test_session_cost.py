"""``session_cost.py`` reads how long work took and what it cost from a session's own log."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(1, str(Path(__file__).resolve().parents[2] / "pythontk"))

import session_cost  # noqa: E402


def at(minute, second=0):
    return f"2026-05-01T10:{minute:02d}:{second:02d}.000Z"


def said(minute, request, written, new=0, reread=0, stop="tool_use", tool=None):
    content = [{"type": "tool_use", "id": f"t{request}", "name": tool, "input": {}}] if tool else []
    usage = {"output_tokens": written, "input_tokens": 1, "cache_creation_input_tokens": new, "cache_read_input_tokens": reread}
    message = {"id": f"m{request}", "content": content, "usage": usage, "stop_reason": stop}
    return {"type": "assistant", "timestamp": at(minute), "requestId": f"r{request}", "message": message}


def typed(minute, text="go on"):
    return {"type": "user", "timestamp": at(minute), "message": {"content": [{"type": "text", "text": text}]}}


def result(minute, request):
    content = [{"type": "tool_result", "tool_use_id": f"t{request}", "content": "done"}]
    return {"type": "user", "timestamp": at(minute), "message": {"content": content}}


@pytest.fixture
def log(tmp_path):
    def write(*records, agent=()):
        path = tmp_path / "session.jsonl"
        path.write_text("\n".join(map(json.dumps, records)) + "\n", encoding="utf8")
        if agent:
            (tmp_path / "session" / "subagents").mkdir(parents=True)
            lines = "\n".join(map(json.dumps, agent))
            (tmp_path / "session" / "subagents" / "agent-1.jsonl").write_text(lines, encoding="utf8")
        return path

    return write


def test_one_reply_written_as_several_lines_counts_once(log):
    path = log(typed(0), said(1, 1, 100, 900), said(1, 1, 100, 900), result(3, 1), said(4, 2, 50, 200, 5000, "end_turn"))
    cost = session_cost.read(path)
    assert (cost.written, cost.new, cost.reread) == (150, 1102, 5000)
    assert cost.tokens == 1252
    assert cost.minutes == 4


def test_waiting_for_the_person_is_no_work(log):
    path = log(typed(0), said(2, 1, 1, stop="end_turn"), typed(30), said(31, 2, 1, tool="AskUserQuestion"), result(50, 2), said(51, 3, 1))
    assert session_cost.read(path).minutes == 4


def test_only_what_lies_in_the_time_asked_for(log):
    path = log(typed(0), said(5, 1, 100), result(10, 1), said(20, 2, 10), result(25, 2), said(30, 3, 1))
    cost = session_cost.read(path, since=at(10), until=at(25))
    assert (cost.written, cost.minutes) == (10, 15)


def test_the_agents_it_sent_count_and_their_time_does_not_twice(log):
    path = log(typed(0), said(1, 1, 10), result(9, 1), said(10, 2, 10), agent=[said(2, 7, 500), said(8, 8, 500)])
    cost = session_cost.read(path)
    assert (cost.written, cost.minutes) == (1020, 10)


def test_a_time_without_a_zone_is_the_clock_on_the_wall():
    assert session_cost.moment("2026-05-01 10:00") == datetime(2026, 5, 1, 10).astimezone()
    assert session_cost.moment(at(3)) == datetime(2026, 5, 1, 10, 3, tzinfo=timezone.utc)


def test_it_is_written_into_a_review(log, tmp_path, capsys):
    path = log(typed(0), said(6, 1, 40_000))
    review = tmp_path / "part.review.json"
    assert session_cost.main(["--log", str(path), "--review", str(review), "--version", "v2", "--note", "first draft"]) == 0
    work = json.loads(review.read_text(encoding="utf8"))["work"]
    assert work == [{"version": "v2", "minutes": 6.0, "tokens": 40001, "note": "first draft"}]
    assert "6 min" in capsys.readouterr().out


def test_a_time_with_nothing_in_it_says_so(log, capsys):
    path = log(typed(0), said(1, 1, 1))
    assert session_cost.main(["--log", str(path), "--since", "2027-01-01"]) == 2
    assert "nothing" in capsys.readouterr().err

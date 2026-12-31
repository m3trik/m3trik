"""``clean_temp.py`` deletes our own temp entries that nothing uses, and nothing else."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import clean_temp  # noqa: E402


COMMANDS = clean_temp.commands


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(clean_temp, "commands", list)  # reading every program's takes a second
    folder = tmp_path / "ptk"
    folder.mkdir()
    monkeypatch.setenv("PYTHONTK_TEMP_ROOT", str(folder))
    monkeypatch.delenv("PYTHONTK_LARGE_TEMP_ROOT", raising=False)
    return folder


def entry(root, kind, name, days=0.0):
    folder = root / kind / name
    folder.mkdir(parents=True)
    file = folder / "x.txt"
    file.write_text("x")
    then = time.time() - days * 86400
    for path in (file, folder):
        os.utime(path, (then, then))
    return folder


def test_it_only_lists_unless_told_to_delete(root, capsys):
    run = entry(root, "rig", "run_1", 9)
    assert clean_temp.main([str(run)]) == 0
    assert str(run) in capsys.readouterr().out and run.exists()


def test_everything_is_listed_a_line_a_kind(root, capsys):
    for name in ("run_1", "run_2"):
        entry(root, "rig", name, 9)
    entry(root, "bake", "run_3", 1)
    assert clean_temp.main([]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split("  ")[0] for line in lines[:2]] == [str(root / "bake"), str(root / "rig")]
    assert "2 entries" in lines[1] and "3 entries" in lines[2] and len(lines) == 3
    assert clean_temp.main(["--older-than", "3"]) == 0
    assert "bake" not in capsys.readouterr().out


def test_a_listing_reads_no_other_program(root, monkeypatch):
    def read():
        raise AssertionError("a listing asked for every program's command line")

    monkeypatch.setattr(clean_temp, "commands", read)
    entry(root, "rig", "run_1", 9)
    assert clean_temp.main([]) == 0


def test_a_named_entry_that_is_not_there_is_said(root, capsys):
    entry(root, "rig", "run_1")
    assert clean_temp.main([str(root / "rig" / "run_9"), "--delete"]) == 0
    assert "not there" in capsys.readouterr().out


def test_a_named_entry_goes_and_its_neighbor_stays(root):
    gone, stays = entry(root, "rig", "run_1"), entry(root, "rig", "run_2")
    assert clean_temp.main([str(gone), "--delete"]) == 0
    assert not gone.exists() and stays.exists()


def test_by_age_only_the_old_ones_go(root):
    old, new = entry(root, "rig", "run_1", 9), entry(root, "rig", "run_2", 1)
    assert clean_temp.main(["--older-than", "3", "--delete"]) == 0
    assert not old.exists() and new.exists()


def test_a_root_called_anything_but_ptk_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(clean_temp, "commands", list)
    monkeypatch.setenv("PYTHONTK_TEMP_ROOT", str(tmp_path / "projects"))
    mine = entry(tmp_path / "projects", "a", "b", 9)
    assert clean_temp.main([str(mine), "--delete"]) == 2
    assert clean_temp.main(["--older-than", "3", "--delete"]) == 2
    assert mine.exists()


def test_a_named_entry_younger_than_the_age_asked_stays(root):
    old, new = entry(root, "rig", "run_1", 9), entry(root, "rig", "run_2", 1)
    assert clean_temp.main([str(old), str(new), "--older-than", "3", "--delete"]) == 0
    assert not old.exists() and new.exists()


def test_what_its_owner_never_ages_goes_only_by_name(root):
    import pythontk as ptk

    kept = Path(ptk.TempArtifacts("cache", max_age_days=None).dir_path())
    then = time.time() - 90 * 86400
    os.utime(kept, (then, then))
    assert clean_temp.main(["--older-than", "3", "--delete"]) == 0
    assert kept.exists()
    assert clean_temp.main([str(kept), "--delete"]) == 0
    assert not kept.exists()


def test_deleting_everything_is_no_choice(root):
    run = entry(root, "rig", "run_1", 9)
    with pytest.raises(SystemExit):
        clean_temp.main(["--delete"])
    assert run.exists()


@pytest.mark.parametrize("wider", [".", "rig", "../elsewhere/run", "rig/run_1/../..", "rig/run_1/../../../elsewhere/run"])
def test_a_folder_outside_or_wider_than_one_entry_is_refused(root, wider):
    run, other = entry(root, "rig", "run_1"), entry(root.parent, "elsewhere", "run")
    assert clean_temp.main([str(run), str(root / wider), "--delete"]) == 2
    assert run.exists() and other.exists(), "one refused folder deletes nothing"


def test_a_folder_a_running_program_names_stays(root, capsys, monkeypatch):
    """It may have closed the file it was started on and still read it again."""
    run = entry(root, "rig", "run_1", 9)
    code = "import sys; print('up', flush=True); sys.stdin.read()"
    program = subprocess.Popen(
        [sys.executable, "-c", code, str(run / "x.txt")], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    try:
        program.stdout.readline()
        monkeypatch.setattr(clean_temp, "commands", COMMANDS)
        assert clean_temp.main([str(run), "--delete"]) == 1
        assert "in use" in capsys.readouterr().out and (run / "x.txt").exists()
    finally:
        program.stdin.close()
        program.wait(10)
    monkeypatch.setattr(clean_temp, "commands", list)
    assert clean_temp.main([str(run), "--delete"]) == 0


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to move what is open")
def test_a_folder_with_a_file_open_stays_whole(root):
    run = entry(root, "rig", "run_1", 9)
    (run / "y.txt").write_text("y")
    with open(run / "x.txt"):
        assert clean_temp.main([str(run), "--delete"]) == 1
        assert (run / "x.txt").exists() and (run / "y.txt").exists()

"""``stop_runs.py`` ends a run's own headless leftovers and nothing else."""
import os
import subprocess
import sys
import tempfile
import types
import uuid
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import stop_runs  # noqa: E402

TEMP = Path(tempfile.gettempdir()).resolve()


def process(pid, name, *command):
    return types.SimpleNamespace(pid=pid, info={"name": name, "cmdline": [name, *command]})


def test_a_run_in_the_large_temp_folder_is_one_and_its_kind_is_not(tmp_path, monkeypatch):
    large = tmp_path / "ptk"
    monkeypatch.delenv("PYTHONTK_TEMP_ROOT", raising=False)
    monkeypatch.setenv("PYTHONTK_LARGE_TEMP_ROOT", str(large))
    elsewhere = str(tmp_path / "system")  # the test's own folder is under the real temp folder
    run = large / "rig" / "run_1"
    assert stop_runs.run_folder(str(run), elsewhere) == run.resolve()
    for wider in (large, large / "rig", tmp_path):
        with pytest.raises(ValueError):
            stop_runs.run_folder(str(wider), elsewhere)


def test_a_root_called_anything_but_ptk_is_not_ours(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTHONTK_TEMP_ROOT", raising=False)
    monkeypatch.setenv("PYTHONTK_LARGE_TEMP_ROOT", str(tmp_path / "projects"))
    with pytest.raises(ValueError):
        stop_runs.run_folder(str(tmp_path / "projects" / "a" / "b"), str(tmp_path / "system"))


def test_every_program_is_read_with_its_name_and_command_line():
    told = {process.pid: process.info for process in stop_runs.programs()}
    assert Path(sys.executable).stem.lower() in told[os.getpid()]["name"].lower()
    assert told[os.getpid()]["cmdline"] and len(told) > 5


@pytest.mark.parametrize("inside", ["claude/s/42", "claude/s/42/scratchpad", "ptk/rig/run_1"])
def test_a_run_s_folder_is_taken(inside):
    assert stop_runs.run_folder(str(TEMP / inside)) == TEMP / inside


@pytest.mark.parametrize(
    "path",
    [
        TEMP,
        TEMP / "claude",
        TEMP / "claude/s",
        TEMP / "ptk",
        TEMP / "ptk/rig",
        TEMP / "claude/s/42/../..",
        TEMP / "other/run/deep",
        TEMP.parent,
        Path(TEMP.anchor),
    ],
)
def test_a_wider_folder_is_refused(path):
    with pytest.raises(ValueError):
        stop_runs.run_folder(str(path))


def test_only_the_run_s_headless_processes_are_its_leftovers():
    run = TEMP / "claude/s/42"
    script = str(run / "driver.py")
    found = stop_runs.leftovers(
        [run],
        [
            process(1, "mayapy.exe", script),
            process(2, "blender.exe", "-b", "--python", script.replace("\\", "/")),
            process(3, "python.exe", f"--out={script}"),
            process(4, "maya.exe", "-file", script),
            process(5, "blender.exe", script),
            process(6, "python.exe", str(TEMP / "claude/s/421/driver.py")),
            process(7, "mayapy.exe", "C:/work/driver.py"),
            process(8, "python.exe", script),
            process(9, "claude.exe", script),
        ],
        spare=[8],
    )
    assert [each.pid for each in found] == [1, 2, 3]


def test_by_id_only_an_application_without_a_window_is_ended():
    table = [
        process(1, "mayapy.exe", "C:/work/driver.py"),
        process(2, "blender.exe", "--background", "scene.blend"),
        process(3, "Unity.exe", "-batchmode", "-projectPath", "O:/p"),
        process(4, "maya.exe"),
        process(5, "blender.exe", "scene.blend"),
        process(6, "Unity.exe", "-projectPath", "O:/p"),
        process(7, "python.exe", "server.py"),
    ]
    found, refused = stop_runs.by_id([1, 2, 3, 4, 5, 6, 7, 8], table, spare=[])
    assert [each.pid for each in found] == [1, 2, 3]
    assert [each.pid for each in refused] == [4, 5, 6, 7], "one that is gone is neither"
    assert stop_runs.by_id([1], table, spare=[1]) == ([], [table[0]])


def test_an_id_it_refuses_ends_nothing():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        command = [sys.executable, str(SCRIPTS / "stop_runs.py"), "--pid", str(child.pid), "--stop"]
        refused = subprocess.run(command, capture_output=True, text=True)
        assert refused.returncode == 2 and str(child.pid) in refused.stderr and child.poll() is None
    finally:
        child.kill()


def test_it_lists_then_ends_a_real_process():
    run = TEMP / "ptk" / "stop_runs_test" / uuid.uuid4().hex
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", str(run)])
    try:
        command = [sys.executable, str(SCRIPTS / "stop_runs.py"), str(run)]
        listed = subprocess.run(command, capture_output=True, text=True)
        assert str(child.pid) in listed.stdout and child.poll() is None
        ended = subprocess.run(command + ["--stop"], capture_output=True, text=True)
        assert ended.returncode == 0, ended.stderr
        child.wait(timeout=15)
    finally:
        child.kill()


def test_a_refused_folder_ends_nothing():
    command = [sys.executable, str(SCRIPTS / "stop_runs.py"), str(TEMP), "--stop"]
    assert subprocess.run(command, capture_output=True).returncode == 2

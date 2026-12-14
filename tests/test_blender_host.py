#!/usr/bin/python
# coding=utf-8
"""Tests for demos/blender_host.py: the Blender a recorded demo's run launched is ended, and nothing else.

A Blender the run launches logs its process as it starts, and one that does not quit is ended by it. Windows hands a
process ID on once its process ends, so by then the ID alone may name another program. The stand-in for the run's
Blender here is a Python this test launches, never a Blender or a process a person runs.
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))


@unittest.skipUnless(sys.platform == "win32", "the run's Blender is ended through Windows' own calls")
class TestTheRunsBlenderIsEndedAsItselfAlone(unittest.TestCase):
    #: The stand-in logs itself as a Blender's startup script does (its own ID: a venv's python.exe starts the
    #: interpreter as a child of its own), then waits to be ended.
    STAND_IN = (
        "import json, os, sys, time\n"
        f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
        "from demos.blender_host import BlenderHost\n"
        "print(json.dumps(dict(BlenderHost.identity(), pid=os.getpid())), flush=True)\n"
        "time.sleep(120)\n"
    )

    def setUp(self):
        from demos.blender_host import BlenderHost

        self.host = BlenderHost
        self.stand_in = subprocess.Popen([sys.executable, "-c", self.STAND_IN], stdout=subprocess.PIPE, text=True)
        self.addCleanup(self._stop)
        self.logged = dict(json.loads(self.stand_in.stdout.readline()), event="started")

    def _stop(self):
        self.host._end([self.logged], idle=lambda seconds: None, grace=0)  # the stand-in, as itself alone
        if self.stand_in.poll() is None:
            self.stand_in.kill()
        self.stand_in.wait(timeout=30)
        self.stand_in.stdout.close()

    def test_the_process_that_logged_itself_is_ended(self):
        self.assertEqual(set(self.logged), {"event", "pid", "image", "created"})
        self.assertEqual(self.host._end([self.logged], idle=lambda seconds: None, grace=0), "ended")
        self.assertEqual(self.stand_in.wait(timeout=30), 1)

    def test_a_process_its_id_names_now_is_left_alone(self):
        """Blender quit, and Windows gave its ID to another program: that one is no Blender of the run's."""
        for stranger in ({"created": self.logged["created"] + 1}, {"image": r"C:\Program Files\Blender\blender.exe"}):
            with self.subTest(stranger=stranger):
                record = dict(self.logged, **stranger)
                self.assertEqual(self.host._end([record], idle=lambda seconds: None, grace=0), "gone")
                self.assertIsNone(self.stand_in.poll(), "a process the run did not launch was ended")


if __name__ == "__main__":
    unittest.main()

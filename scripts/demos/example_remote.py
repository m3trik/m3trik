# coding=utf-8
"""One step of the delivery on another machine: ``python -m demos.example_remote <machine> <scene> <call> <arguments> <result file>``.

Run by the workspace's own Python (``demos.PYTHON_ENV``), beside the Maya that built the scene: the connection's library
is no part of Maya's. The step is a function of ``demos.example`` that works on the open scene and saves it
(``light_delivery``, ``level_delivery``), in a whole Maya on the machine; the scene and its maps come back in place.
*arguments* are that call's, as JSON. Its output is this process's.
"""
import json
import sys


def run(machine, scene, call, arguments, out):
    from mayatk.env_utils.maya_scene_files import MayaWindowSceneFiles

    done = MayaWindowSceneFiles.run_on(
        machine, "from demos import example\nexample.%s(**%r)" % (call, json.loads(arguments)), scene=scene, packages=("demos",),
        on_output=sys.stdout.write, on_progress=lambda part, said: print("%3d%% %s" % (part * 100, said), flush=True))
    if not done.ok:
        raise SystemExit("%s on %s: %s" % (call, machine, done.error))
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(done.result["value"], handle)


if __name__ == "__main__":
    run(*sys.argv[1:6])

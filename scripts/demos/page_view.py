# coding=utf-8
"""A web page on the stage: rendered by a headless Edge in a process of its own, shown in a Qt window by its screenshots.

A host's own web view cannot be trusted to reach the network (a machine that denies outbound traffic by default lets
only the executables it names through, and a DCC's web engine is rarely one), while the system Edge, which the
person browses with, is. So the page runs where it would for the person: in Edge, headless, driven over Playwright
from the launcher's Python (:data:`demos.PYTHON_ENV`), which a host's own Python lacks. The host's side is
:class:`PageView`, a frameless window the stage paints like any tool's: each :meth:`PageView.refresh` puts the page's
latest screenshot in it, and a pointer pressed on it is relayed to the page.

The two sides talk in JSON lines over the helper's stdin and stdout; this file is the helper too (``__main__``).
"""
import json
import os
import subprocess
import sys

#: The helper's requests, each a JSON object with ``op``: ``open`` (``url``), ``shot`` (``path``: the PNG it writes),
#: ``move`` / ``down`` / ``up`` (``x``, ``y``: page pixels), ``key`` (``key``), ``wait`` (``seconds``), ``quit``.
OPS = ("open", "shot", "move", "down", "up", "key", "wait", "quit")


class PageView:
    """The page's window on the stage, and the helper that renders it.

    Parameters:
        rect: Where the window stands, ``(x, y, width, height)``: the page's viewport is the same size.
        folder: Where its screenshots are written.
        python: The Python that runs the helper (with Playwright): default :data:`demos.PYTHON_ENV`'s.
    """

    def __init__(self, rect, folder, python=None):
        from qtpy import QtCore, QtWidgets

        from demos import PYTHON_ENV

        python = python or os.environ.get(PYTHON_ENV)
        if not python:
            raise RuntimeError("no Python with Playwright to render the page: the launcher sets %s" % PYTHON_ENV)
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.window = QtWidgets.QLabel()
        self.window.setWindowFlags(QtCore.Qt.Window | QtCore.Qt.FramelessWindowHint)
        self.window.setStyleSheet("background:#16181c;")
        self.window.setGeometry(*rect)
        self._process = subprocess.Popen([python, "-u", os.path.abspath(__file__), str(rect[2]), str(rect[3])],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._shots = 0
        self._ask({"op": "wait", "seconds": 0})  # the browser has started

    def _ask(self, request):
        self._process.stdin.write(json.dumps(request) + "\n")
        self._process.stdin.flush()
        answer = json.loads(self._process.stdout.readline() or '{"error": "the page helper ended"}')
        if answer.get("error"):
            raise RuntimeError("page helper: %s" % answer["error"])
        return answer

    def open(self, url):
        """Load *url* and show the window."""
        self._ask({"op": "open", "url": url})
        self.window.show()

    def refresh(self):
        """Put the page as it is now in the window."""
        from qtpy import QtGui

        path = os.path.join(self.folder, "page_%d.png" % (self._shots % 2))  # two files: one written while one shows
        self._shots += 1
        self._ask({"op": "shot", "path": path})
        self.window.setPixmap(QtGui.QPixmap(path))

    def pointer(self, kind, local):
        """Relay a pointer *kind* (``move``, ``down``, ``up``) at *local* (window pixels) to the page."""
        self._ask({"op": kind, "x": int(local[0]), "y": int(local[1])})

    def key(self, key):
        self._ask({"op": "key", "key": key})

    def wait(self, seconds):
        """Let the page run *seconds* (it draws in the helper, not in this loop)."""
        self._ask({"op": "wait", "seconds": seconds})

    def close(self):
        if self._process.poll() is None:
            try:
                self._ask({"op": "quit"})
            except (OSError, RuntimeError, ValueError):
                pass
            self._process.wait(timeout=30)
        self.window.close()


def _serve(width, height):
    """The helper: a headless Edge page, its requests read from stdin, an answer written for each."""
    import time

    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": width, "height": height})
        for line in sys.stdin:
            request = json.loads(line)
            op = request.get("op")
            try:
                if op == "open":
                    page.goto(request["url"], wait_until="load", timeout=120_000)
                elif op == "shot":
                    page.screenshot(path=request["path"])
                elif op in ("move", "down", "up"):
                    page.mouse.move(request["x"], request["y"])
                    if op != "move":
                        getattr(page.mouse, op)()
                elif op == "key":
                    page.keyboard.press(request["key"])
                elif op == "wait":
                    time.sleep(float(request.get("seconds") or 0))
                elif op != "quit":
                    raise ValueError("unknown op %r (%s)" % (op, ", ".join(OPS)))
                answer = {"ok": True}
            except Exception as error:  # noqa: BLE001 -- the host side raises it, with its text
                answer = {"error": "%s: %s" % (type(error).__name__, error)}
            sys.stdout.write(json.dumps(answer) + "\n")
            sys.stdout.flush()
            if op == "quit":
                break
        browser.close()


if __name__ == "__main__":
    _serve(int(sys.argv[1]), int(sys.argv[2]))

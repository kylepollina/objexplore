"""End-to-end smoke tests: run the real TUI in a pseudo-terminal and press keys.

These catch crashes in drawing and key handling that unit tests can't see.
"""

import os
import select
import struct
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX pty")

UP, DOWN, LEFT, RIGHT = "\x1b[A", "\x1b[B", "\x1b[D", "\x1b[C"
PGUP, PGDN, HOME, END = "\x1b[5~", "\x1b[6~", "\x1b[H", "\x1b[F"
ESC, ENTER, BACKSPACE = "\x1b", "\r", "\x7f"


def run_in_pty(snippet: str, keys, rows: int = 40, cols: int = 120, timeout: float = 20):
    """Run `snippet` with stdin/stdout on a pty, type `keys`, return (exit status, output)"""
    import fcntl
    import pty
    import termios

    pid, fd = pty.fork()
    if pid == 0:  # child
        os.environ["TERM"] = "xterm-256color"
        # Newer blessed queries the terminal and waits up to 5s for replies this fake pty never sends
        os.environ["BLESSED_QUERY_TIMEOUT_SECONDS"] = "0.05"
        os.execv(sys.executable, [sys.executable, "-c", snippet])

    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    output = b""

    def read_for(seconds: float) -> bool:
        nonlocal output
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            ready, _, _ = select.select([fd], [], [], 0.05)
            if ready:
                try:
                    data = os.read(fd, 65536)
                except OSError:
                    return False
                if not data:
                    return False
                output += data
        return True

    try:
        # Wait for the first frame. Keys typed before the app switches the terminal to
        # cbreak mode are flushed and lost.
        startup_deadline = time.monotonic() + timeout
        while b":quit" not in output:
            if time.monotonic() > startup_deadline or not read_for(0.1):
                break
        read_for(0.3)
        for key in keys:
            os.write(fd, key.encode())
            # After a lone Esc, blessed waits ~0.35s to see if an escape sequence follows
            if not read_for(0.5 if key == ESC else 0.1):
                break
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                read_for(0.2)
                return os.waitstatus_to_exitcode(status), output.decode(errors="replace")
            read_for(0.1)
        os.kill(pid, 9)
        os.waitpid(pid, 0)
        pytest.fail(f"explorer did not exit; output tail:\n{output[-2000:]!r}")
    finally:
        os.close(fd)


def assert_clean_exit(status, output):
    assert "Traceback" not in output, output[output.find("Traceback") :][:3000]
    assert "Please report the issue" not in output
    assert status == 0


NAVIGATION = [
    "j", "j", DOWN, "k", UP, "l", "h", RIGHT, LEFT, "G", "g", END, HOME, PGDN, PGUP,
    "[", "]", "{", "}", "d", "d", "p", "p", "+", "+", "-", "=",
]  # fmt: skip
PANES = [
    "?", "]", "[", "?",  # help page and its tabs
    "o", "j", "k", "g", "G", " ", "o",  # stack view
    "n", "j", " ", "k", "c", "n",  # type filter
    "/", "s", "t", "r", BACKSPACE, LEFT, RIGHT, ENTER,  # search
    "/", "x", ESC, "c",
]  # fmt: skip


@pytest.mark.parametrize(
    "setup",
    [
        "import rich as obj",
        "obj = [1, 'two', {'three': [3]}, None, (), list(range(50))]",
        "import collections; obj = collections.defaultdict(list, a=[1], b=[])",
        "obj = list(range(100_000))",
        "obj = 5",
        "import pandas as pd; obj = pd.DataFrame({'a': [1, 2], 'b': ['x', 'y']})",
        """
class Hostile:
    @property
    def boom(self): raise ValueError('property')
    def __repr__(self): raise RuntimeError('repr')
    def __getattr__(self, name): raise KeyError(name)
obj = Hostile()
""",
    ],
    ids=["module", "list", "defaultdict", "huge-list", "int", "dataframe", "hostile"],
)
def test_navigate_and_quit(setup):
    snippet = f"{setup}\nimport objexplore\nobjexplore.explore(obj)\n"
    status, output = run_in_pty(snippet, NAVIGATION + PANES + ["q"])
    assert_clean_exit(status, output)


def test_return_selected_object():
    snippet = (
        "import objexplore\n"
        "data = {'first': 'hello', 'second': 'world'}\n"
        "import signal\n"
        "result = objexplore.explore(data)\n"
        "print('RESULT=' + repr(result))\n"
        "print('SIGWINCH_RESTORED=' + str(signal.getsignal(signal.SIGWINCH) == signal.SIG_DFL))\n"
    )
    status, output = run_in_pty(snippet, ["j", "r"])
    assert_clean_exit(status, output)
    assert "RESULT='world'" in output
    # Otherwise resizing the terminal after quitting would redraw the explorer over the REPL
    assert "SIGWINCH_RESTORED=True" in output


def test_root_is_labelled_with_the_variable_name():
    snippet = "import objexplore\nmy_special_list = [1, 2]\nobjexplore.explore(my_special_list)\n"
    status, output = run_in_pty(snippet, ["q"])
    assert_clean_exit(status, output)
    assert "my_special_list" in output

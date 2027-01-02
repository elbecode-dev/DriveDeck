#!/usr/bin/env python3
# DriveDeck : starter used by the menu entry.
# SPDX-License-Identifier: GPL-3.0-or-later
"""python3 start.py /path/to/drivedeck.py [arguments]

Python keeps the compiled form of imported modules, but not of the program itself: drivedeck.py would be compiled again at
every start (50 to 200 ms, depending on the processor). This starter keeps it in ~/.cache/drivedeck; Python checks date and
size of drivedeck.py itself and compiles again after an update. Without a usable cache the program just starts as usual.

If DriveDeck is already running, perhaps hidden ("Keep running in the background"), it is asked to show its window before
anything big is loaded. "start.py --quit" ends a hidden DriveDeck (used by uninstall.sh).
"""
import os
import socket
import sys
from importlib.machinery import SourceFileLoader
from os.path import expanduser



def ask(word):
    """Send a word to the running DriveDeck : its answer, "" from a version that does not answer, None if nothing is running."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(1)
            s.connect("%s/drivedeck-%d" % ((os.environ.get("TMPDIR") or "/tmp").rstrip("/"), os.getuid()))   # as QLocalServer does
            s.sendall(word.encode("utf-8", "replace") + b"\n")
            return s.recv(16).decode("ascii", "replace").strip()
    except TimeoutError:
        return ""
    except OSError:
        return None


if sys.argv[1:] == ["--quit"]:
    ask("quit")
    sys.exit(0)
if len(sys.argv) == 2 and not os.environ.get("DRIVEDECK_MULTI"):
    answer = ask("raise " + os.environ.get("XDG_ACTIVATION_TOKEN", ""))
    if answer not in (None, "old"):
        sys.exit(0)
    # "old" : the hidden DriveDeck was updated meanwhile and has given up its place ; this start takes over

sys.argv = sys.argv[1:]
program = sys.argv[0]
before = sys.pycache_prefix, sys.dont_write_bytecode
sys.pycache_prefix, sys.dont_write_bytecode = expanduser("~/.cache/drivedeck/python"), False
try:
    code = SourceFileLoader("drivedeck", program).get_code("drivedeck")
except (EOFError, ValueError, TypeError):   # damaged cache file (power cut while writing)
    with open(program, "rb") as f:
        code = compile(f.read(), program, "exec")
finally:
    sys.pycache_prefix, sys.dont_write_bytecode = before   # only for drivedeck.py, not for the modules it imports
assert code is not None
main = sys.modules["__main__"].__dict__
main["__file__"], main["__doc__"] = program, None
exec(code, main)

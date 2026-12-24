#!/usr/bin/env python3
# DriveDeck : starter used by the menu entry.
# SPDX-License-Identifier: GPL-3.0-or-later
"""python3 start.py /path/to/drivedeck.py [arguments]

Python keeps the compiled form of imported modules, but not of the program itself: drivedeck.py would be compiled again at
every start (50 to 200 ms, depending on the processor). This starter keeps it in ~/.cache/drivedeck; Python checks date and
size of drivedeck.py itself and compiles again after an update. Without a usable cache the program just starts as usual.
"""
import sys
from importlib.machinery import SourceFileLoader
from os.path import expanduser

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

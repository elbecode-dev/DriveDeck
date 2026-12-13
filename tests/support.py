# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared helper: import drivedeck.py for unit tests without touching the real home folder."""
import atexit
import importlib.util
import os
import shutil
import sys
import tempfile

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)

_module = None


def load_app():
    """The application module, imported once, with a temporary home folder and English texts."""
    global _module
    if _module is None:
        base = tempfile.mkdtemp(prefix="drivedeck-unit-")
        atexit.register(shutil.rmtree, base, ignore_errors=True)
        changed = {"HOME": base, "XDG_CONFIG_HOME": os.path.join(base, ".config"),
                   "XDG_CACHE_HOME": os.path.join(base, ".cache"), "XDG_DATA_HOME": os.path.join(base, ".local/share"),
                   "LANGUAGE": "en", "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8", "QT_QPA_PLATFORM": "offscreen"}
        before = {name: os.environ.get(name) for name in changed}
        os.environ.update(changed)   # the paths are fixed while the module is imported
        try:
            spec = importlib.util.spec_from_file_location("drivedeck", os.path.join(ROOT, "drivedeck.py"))
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            sys.modules["drivedeck"] = module
            spec.loader.exec_module(module)
            _module = module
        finally:
            for name, value in before.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value
    return _module

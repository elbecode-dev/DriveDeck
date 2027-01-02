# SPDX-License-Identifier: GPL-3.0-or-later
"""Icons, shell scripts and the installer."""
import glob
import hashlib
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

from support import ROOT

ICONS = os.path.join(ROOT, "assets", "hicolor")
SIZES = (16, 22, 24, 32, 48, 64, 128, 256, 512)


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


class Icons(unittest.TestCase):
    def test_every_size_has_a_picture_of_that_size(self):
        for size in SIZES:
            with open(os.path.join(ICONS, "%dx%d" % (size, size), "apps", "drivedeck.png"), "rb") as f:
                header = f.read(24)
            self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n", size)
            self.assertEqual(struct.unpack(">II", header[16:24]), (size, size))

    def test_svg_sources_only_use_what_qt_draws(self):
        sources = glob.glob(os.path.join(ROOT, "assets", "icon-sources", "*.svg"))
        sources.append(os.path.join(ICONS, "scalable", "apps", "drivedeck.svg"))
        self.assertEqual(len(sources), 5)
        for path in sources:
            tags = {element.tag.rsplit("}", 1)[-1] for element in ET.parse(path).iter()}
            self.assertFalse(tags & {"text", "filter", "style", "image", "foreignObject"}, path)


class Installer(unittest.TestCase):
    def test_shell_syntax(self):
        for name in ("install.sh", "uninstall.sh"):
            subprocess.run(["bash", "-n", os.path.join(ROOT, name)], check=True)

    def test_every_qml_import_is_checked_by_the_installer(self):
        imports = set(re.findall(r"(?m)^import ((?:QtQuick|org\.kde)[A-Za-z0-9.]*)", read("drivedeck.py")))
        checked = set(re.findall(r'(?m)^"qml:([^|]+)\|', read("install.sh")))
        needed = {name.replace(".", "/") for name in imports}
        needed.discard("QtQuick")   # part of Qt Quick itself, which PyQt6.QtQuick already needs
        self.assertEqual(sorted(needed - checked), [])

    def test_install_and_uninstall_in_an_empty_home(self):
        home = tempfile.mkdtemp(prefix="drivedeck-install-")
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        env = {"HOME": home, "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "XDG_RUNTIME_DIR": home,
               "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent", "QT_QPA_PLATFORM": "offscreen"}

        def run(script, *args):
            return subprocess.run(["bash", os.path.join(ROOT, script), *args], env=env, capture_output=True,
                                  text=True, timeout=120, stdin=subprocess.DEVNULL)

        def installed():
            found = set()
            for folder, _dirs, files in os.walk(home):
                found.update(os.path.relpath(os.path.join(folder, f), home) for f in files
                             if (f.startswith("drivedeck") or f == "start.py") and "/.cache/" not in folder + "/")
            return found

        result = run("install.sh", "--no-deps", "--no-extras", "--no-desktop-icon")
        if "MISSING" in result.stdout:
            self.skipTest("required packages are not installed here:\n" + result.stdout)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        files = installed()
        for expected in (".local/bin/drivedeck.py", ".local/share/drivedeck/drivedeck.svg",
                         ".local/share/drivedeck/start.py",
                         ".local/share/applications/drivedeck.desktop",
                         ".local/share/icons/hicolor/scalable/apps/drivedeck.svg",
                         ".local/share/icons/hicolor/16x16/apps/drivedeck.png"):
            self.assertIn(expected, files)
        # the interface is translated already, where the program looks for it, and nothing else has been touched
        cache = os.path.join(home, ".cache", "drivedeck")
        interface = glob.glob(os.path.join(cache, "ui_*.qml"))
        self.assertEqual(len(interface), 1)
        code = hashlib.sha1(interface[0].encode("utf-8")).hexdigest() + ".qmlc"
        self.assertTrue(os.path.exists(os.path.join(cache, "qmlcache", code)), "the first start would be slow")
        self.assertFalse(os.path.exists(os.path.join(home, ".config", "drivedeck")))
        self.assertEqual(run("uninstall.sh").returncode, 0)
        self.assertEqual({f for f in installed() if not f.endswith(".mo") and not f.endswith(".po")}, set())


if __name__ == "__main__":
    unittest.main()

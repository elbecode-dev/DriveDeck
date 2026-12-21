# SPDX-License-Identifier: GPL-3.0-or-later
"""The whole window, started offscreen against the fake computer: no QML warnings, dialogs open."""
import json
import os
import subprocess
import sys
import unittest

from support import TESTS

DRIVES = ["Local Disk", "USB-Extern", "USB-Movies & Series", "STICK", "System", "Volume"]


def start(*args):
    result = subprocess.run([sys.executable, os.path.join(TESTS, "run_app.py"), *args], capture_output=True, text=True,
                            timeout=150, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    lines = result.stdout.strip().splitlines()
    if not lines or not lines[-1].startswith("{"):
        raise AssertionError("no report from the application:\n" + result.stdout + result.stderr)
    return json.loads(lines[-1])


class Window(unittest.TestCase):
    def check(self, report):
        self.assertEqual(report.get("error"), None, report)
        self.assertEqual(report["messages"], [])
        self.assertEqual(report["privileged"], [], "nothing may ask for administrator rights by itself")
        self.assertFalse(report["serialOnDisk"], "a serial number was written to disk")

    def test_main_window_lists_the_drives(self):
        report = start("--select")
        self.check(report)
        self.assertEqual(report["drives"], DRIVES)

    def test_inspector_shown_after_the_selection_still_reads_smart(self):
        report = start("--inspector-later", "--size", "1600x900")
        self.check(report)
        self.assertEqual(report["smart"], "good", "the inspector would stay on “Reading SMART data…”")

    def test_new_free_space_keeps_the_cards(self):
        """A copy running changes the free space all the time: the cards must be updated, not built again."""
        os.environ["DD_DEBUG"] = """(function() {
            const before = disksModell.kennungen
            const list = JSON.parse(JSON.stringify(disksModell.daten))
            list[0].freeText = "1 GB free"
            disksModell.quelle = list
            const kept = disksModell.kennungen === before && disksModell.daten[0].freeText === "1 GB free"
            disksModell.quelle = list.slice(1)
            return kept && disksModell.kennungen.length === list.length - 1
        })()"""
        try:
            report = start()
        finally:
            del os.environ["DD_DEBUG"]
        self.check(report)
        self.assertIs(report["debug"], True)

    def test_dialogs(self):
        for dialog in ("properties", "settings", "about"):
            with self.subTest(dialog=dialog):
                report = start("--open", dialog, "--select")
                self.check(report)
                self.assertTrue(report["dialogVisible"])
                if dialog == "properties":
                    self.assertEqual(report["model"], "WD_BLACK SN850X 1000GB")

    def test_system_information_window(self):
        report = start("--open", "hardware")
        self.check(report)
        self.assertEqual(len(report["windows"]), 2, report["windows"])

    def test_translated_start(self):
        for language, local_disk in (("de_DE", "Lokaler Datenträger"), ("ja_JP", "ローカル ディスク"),
                                     ("ru_RU", None)):
            with self.subTest(language=language):
                report = start("--lang", language, "--open", "properties")
                self.check(report)
                self.assertNotEqual(report["drives"][0], "Local Disk")
                if local_disk:
                    self.assertEqual(report["drives"][0], local_disk)

    def test_smallest_window_with_properties_open(self):
        report = start("--size", "800x520", "--open", "properties")
        self.check(report)
        self.assertTrue(report["dialogVisible"])


if __name__ == "__main__":
    unittest.main()

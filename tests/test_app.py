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

    def test_live_values_are_there_in_the_first_frame(self):
        report = start()
        self.check(report)
        self.assertGreater(report["firstStats"].get("ramTotal", 0), 0)
        self.assertGreaterEqual(report["firstStats"].get("cpu", -1), 0)
        self.assertIn("session", report["firstSystem"])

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

    def steps(self, steps, *args):
        report = start("--steps", json.dumps(steps), *args)
        self.check(report)
        return report["steps"]

    def test_settings_fit_into_a_small_window(self):
        result = self.steps([["qml", 'win.openSettings()'],
                             ["qml", "settingsDialogLoader.item.height <= win.height && settingsDialogLoader.item.y >= 0"],
                             ["qml", "settingsDialogLoader.item.contentItem.contentHeight > settingsDialogLoader.item.contentItem.height"],
                             ["key", "F2"], ["qml", "renameDialog.visible"]], "--size", "850x584")
        self.assertEqual(result[1:], [True, True, False])

    def test_warning_threshold_has_its_own_small_window(self):
        focus = '(win.activeFocusItem ? win.activeFocusItem.objectName : "")'
        result = self.steps([["qml", "pilleWarn.forceActiveFocus(Qt.TabFocusReason)"], ["key", "Return"],
                             ["qml", "[schwelleLoader.offen, settingsDialogLoader.offen, win.dialogOffen, %s]" % focus],
                             ["qml", "(function() { const p = schwelleLoader.item.contentItem.mapToItem(null, 0, 0), i = schwelleLoader.item.contentItem;"
                                     " return p.x >= 0 && p.y >= 0 && p.x + i.width <= win.width && p.y + i.height <= win.height })()"],
                             ["key", "Right"], ["key", "Right"], ["qml", "backend.warnThreshold"],
                             ["key", "Escape"], ["qml", "[schwelleLoader.offen, %s]" % focus],
                             ["qml", "pilleWarn.clicked()"], ["qml", "win.width = 800"], ["qml", "[pillen.visible, schwelleLoader.offen]"]],
                            "--size", "1100x700")
        self.assertEqual(result[1:5], [[True, False, True, "wsRegler"], True, 22, [False, "pille_warn"]])
        self.assertEqual(result[-1], [False, False])

    def test_compact_toolbar_never_leaves_its_place(self):
        for points, size in ((10, "800x520"), (14, "800x520"), (14, "1500x800"), (10, "1100x700")):
            with self.subTest(points=points, size=size):
                overflow = ("(function() { let right = 0, n = 0; for (const c of compactRow.children) if (c.visible && c.width > 0) {"
                            " right = Math.max(right, c.x + c.width); n += c.usable !== undefined ? 1 : 0 }"
                            " return [right <= compactRow.Layout.maximumWidth + 1, n > 1, mehrKnopf.visible, compactRow.grenze] })()")
                fits, buttons, more, limit = self.steps([["qml", "backend.setCompactToolbar(true)"], ["qml", overflow]],
                                                        "--font-size", str(points), "--size", size)[-1]
                self.assertTrue(fits and buttons)
                self.assertEqual(more, limit < 13)

    def test_a_stick_can_be_removed_without_a_mouse(self):
        name = '(win.activeFocusItem ? win.activeFocusItem.objectName : "")'
        result = self.steps([["qml", 'win.selectedKey = "/media/demo/Stick"'], ["key", "Tab"], ["key", "Tab"], ["key", "Tab"],
                             ["qml", name], ["key", "Escape"], ["qml", "[keyHandler.activeFocus, win.selectedKey]"],
                             ["key", "Menu"], ["qml", 'String(win.activeFocusItem).indexOf("MenuItem") >= 0'], ["key", "Escape"],
                             ["key", "Shift+F10"], ["qml", 'String(win.activeFocusItem).indexOf("MenuItem") >= 0'], ["key", "Escape"],
                             ["qml", "keyHandler.activeFocus"]], "--size", "1600x900")
        self.assertEqual(result[1:], ["inspAction_eject", [True, "/media/demo/Stick"], True, True, True])

    def test_drives_can_be_mounted_from_the_sidebar(self):
        row = 'sideList.itemAtIndex(win.sidebarRows.findIndex(r => r.label === "%s"))'
        menu = "[0,1,2,3,4,5,6,7,8,9,10,11].map(i => rowMenuL.item.itemAt(i)).filter(i => i && i.visible && i.text).map(i => i.text)"
        key = "unmounted:/dev/sdz1"
        entries = lambda *steps: start("--size", "1600x900", "--steps", json.dumps(list(steps)))   # noqa: E731
        report = entries(["click", row % "System"],
                         ["qml", "[win.selectedKey, win.inspActions(win.inspectorItem).map(a => a.a)]"],
                         ["right", row % "System"], ["qml", menu], ["key", "Escape"], ["right", row % "STICK"], ["qml", menu], ["key", "Escape"],
                         ["right", row % "Local Disk"], ["qml", menu], ["key", "Escape"],
                         ["right", row % "System"], ["qml", "rowMenuL.item.itemAt(1).triggered()"])
        self.check(report)
        clicked, unmounted, stick, system, _mounting = report["steps"]
        self.assertEqual(clicked, [key, ["mount", "props"]])
        self.assertEqual(unmounted, ["Open", "Mount"])
        self.assertIn("Unmount", stick)
        self.assertNotIn("Mount", stick)
        self.assertNotIn("Unmount", system)
        mount = ["mount", "-b", "/dev/sdz1"]
        self.assertEqual(report["udisks"], [mount])
        for steps in ([["double", row % "System"]],
                      [["click", row % "STICK"], ["key", "Down"], ["qml", "win.selectedKey"], ["key", "Return"]]):
            report = entries(*steps)
            self.check(report)
            self.assertEqual(report["udisks"], [mount])
            self.assertEqual(report.get("steps", [key]), [key], "the inspector follows the arrow keys")

    def test_color_themes_switch_at_once_and_back(self):
        look = "[String(viewProbe.bg), String(themeProbe.accent), win.darkTheme, String(win.glanzA)]"
        before, _, aurora, _, light, _, _, after = self.steps(
            [["qml", look], ["qml", 'backend.setColorTheme("aurora") || backend.setAppearance("dark") || 0'], ["qml", look],
             ["qml", 'backend.setColorTheme("forest") || backend.setAppearance("light") || 0'], ["qml", look],
             ["qml", 'backend.setColorTheme("nonsense") || backend.setAppearance("nonsense") || 0'],
             ["qml", 'backend.setColorTheme("desktop") || backend.setAppearance("system") || 0'], ["qml", look]])
        self.assertEqual(aurora, ["#101524", "#4c9bf5", True, "#22b8d6"])
        self.assertEqual(light, ["#f8fbff", "#0f7b4a", False, "#0f7b4a"])
        self.assertEqual(after, before, "\"System\" with \"Desktop\" must give the colors of Plasma back")

    def test_closing_only_hides_when_the_user_wants_it(self):
        state = "[win.visible, win.visibility]"
        result = self.steps([["qml", "backend.keepRunning"], ["qml", "backend.setKeepRunning(true) || 0"], ["qml", "win.openHardware() || 0"],
                             ["close", ""], ["qml", state], ["qml", "hwWinLoader.item.visible"], ["qml", "backend.raiseRequested() || 0"],
                             ["qml", state], ["qml", "win.showMaximized() || 0"], ["close", ""], ["qml", state],
                             ["qml", "backend.raiseRequested() || 0"], ["qml", state]])
        self.assertIs(result[0], False, "must be off until the user switches it on")
        self.assertEqual(result[3], [False, 0])
        self.assertIs(result[4], False)
        self.assertEqual(result[6], [True, 2])
        self.assertEqual(result[8], [False, 0])
        self.assertEqual(result[10], [True, 4], "a maximized window comes back maximized")

    def test_ctrl_q_always_quits(self):
        report = start("--steps", json.dumps([["qml", "backend.setKeepRunning(true) || 0"], ["key", "Ctrl+Q"], ["qml", "1"], ["qml", "1"]]))
        self.assertEqual(report["error"], "the application ended on its own")

    def test_about_dialog_shows_links_and_licenses(self):
        dialog = "aboutDialogLoader.item"
        fits, _, text, names = self.steps(
            [["qml", "%s.height <= win.height && %s.y >= 0" % (dialog, dialog)], ["qml", "(%s.lizenz = backend.licenseText()).length" % dialog],
             ["qml", "[%s.lizenz.indexOf('GNU GENERAL PUBLIC LICENSE') > 0, %s.lizenz.indexOf('MIT License') > 0]" % (dialog, dialog)],
             ["qml", "aboutInfo.licenses.map(l => l.name.split(' ')[0])"], ["qml", "0"]], "--open", "about", "--size", "800x520")[:4]
        self.assertTrue(fits)
        self.assertEqual(text, [True, True])
        for name in ("DriveDeck", "Fenestra", "Fluent", "Qt", "PyQt6"):
            self.assertIn(name, names)

    def test_instant_animation_speed_stops_all_motion(self):
        self.assertEqual(self.steps([["qml", "[win.bewegung, win.animMs, win.fliessend, win.dauer(600)]"]], "--no-animations"),
                         [[False, 0, False, 0]])

    def test_graphs_glide_evenly_right_after_a_selection_is_cleared(self):
        speed = "(function() { const g = liveCol.children[0].children[1]; return g.values.length > 1 ? g.tempo : -1 })()"
        steps = [["qml", "1"]] * 12
        for pause in (3, 5, 6):   # the graphs are created anew at different moments between two measurements
            steps += [["qml", 'win.selectedKey = "/"']] + [["qml", "1"]] * pause + [["qml", 'win.selectedKey = ""']]
            steps += [["qml", "1"]] * 5 + [["qml", "[%s]" % speed]] * 4
        speeds = [s[0] for s in self.steps(steps, "--gliding", "--size", "1700x900") if isinstance(s, list)]
        self.assertEqual(len(speeds), 12)
        for value in speeds:   # one measurement per second
            self.assertAlmostEqual(value, 1, delta=0.2)

    def test_a_new_scale_eases_in_and_ends(self):
        graph = "liveCol.children[0].children[1]"
        steps = [["qml", "1"]] * 12 + [["qml", "(function() { const g = %s; g.maxV = g.maxV * 2; return g.hoehe })()" % graph]]
        steps += [["qml", "1"]] * 8 + [["qml", "[%s.hoehe, %s.hubRest]" % (graph, graph)]]
        result = self.steps(steps, "--gliding", "--size", "1700x900")
        self.assertAlmostEqual(result[12], 2, delta=0.1)   # the curve keeps its height at first
        self.assertEqual(result[-1], [1, 0])

    def test_network_dialog_keeps_wrong_input(self):
        ok = "addNetDialogLoader.item.standardButton(QQC2.Dialog.Ok).enabled"
        host = "win.activeFocusItem.text"
        result = self.steps([["qml", 'barRoot.runCmd("add")'], ["qml", ok], ["qml", host + ' = "smb://me@nas/media"'], ["qml", ok],
                             ["qml", host + ' = "na s"'], ["qml", ok]])
        self.assertEqual([result[1], result[3], result[5]], [False, True, False])

    def test_drive_kinds_are_translated(self):
        self.assertEqual(self.steps([["qml", '["usb-stick", "usb-ssd"].map(win.artText)']], "--lang", "de_DE"),
                         [["USB-Stick", "Externe SSD"]])


if __name__ == "__main__":
    unittest.main()

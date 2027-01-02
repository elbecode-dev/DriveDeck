# SPDX-License-Identifier: GPL-3.0-or-later
"""The functions that turn system data into what the window shows."""
import configparser
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from fake_system import FakeComputer
from support import ROOT, load_app

app = load_app()
GIB = 1024 ** 3


class RunningInstance(unittest.TestCase):
    def test_answers(self):
        new, old = (lambda: False), (lambda: True)
        for line, hidden, outdated, expected in (
                ("raise abc", False, new, ("ok", "raise abc")), ("raise", True, new, ("ok", "raise ")), ("", False, new, ("ok", "raise ")),
                ("raise abc", True, old, ("old", "quit")), ("raise abc", False, old, ("ok", "raise abc")),
                ("quit", True, new, ("old", "quit")), ("quit", False, new, ("ok", ""))):
            self.assertEqual(app.instanz_befehl(line + "\n", hidden, outdated), expected, (line, hidden))

    def test_hidden_window_searches_nothing_in_the_network(self):
        for loop, work in (("_updateLoop", (app.subprocess, "run")), ("_scanLoop", (app, "detecter_scanners"))):
            end = mock.Mock()
            end.wait.return_value = False
            end.is_set.side_effect = [False, True]   # the program ends while the loop is paused
            backend = mock.Mock()
            backend._bereit.return_value = True
            with mock.patch.object(app, "_ENDE", end), mock.patch.object(app.shutil, "which", return_value="x"), \
                    mock.patch.object(*work) as called:
                getattr(app.Backend, loop)(backend)
            backend._bereit.assert_called_once_with()
            called.assert_not_called()

    def test_starter_asks_the_running_program_first(self):
        folder = tempfile.mkdtemp(prefix="dd-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        program = os.path.join(folder, "program.py")
        with open(program, "w", encoding="utf-8") as f:
            f.write("print('started')\n")
        env = dict(os.environ, TMPDIR=folder, HOME=folder, XDG_ACTIVATION_TOKEN="token")
        env.pop("DRIVEDECK_MULTI", None)

        def launch():
            return subprocess.Popen([sys.executable, os.path.join(ROOT, "assets", "start.py"), program], env=env,
                                    stdout=subprocess.PIPE, text=True)
        self.assertEqual(launch().communicate(timeout=20)[0], "started\n")   # nothing is running
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(os.path.join(folder, "drivedeck-%d" % os.getuid()))
            server.listen()
            server.settimeout(20)
            for answer, expected in ((b"ok\n", ""), (b"", ""), (b"old\n", "started\n")):
                process = launch()
                with server.accept()[0] as connection:
                    self.assertEqual(connection.recv(100), b"raise token\n")
                    connection.sendall(answer)
                self.assertEqual(process.communicate(timeout=20)[0], expected, answer)


class ColorThemes(unittest.TestCase):
    def test_every_theme_is_readable_in_light_and_dark(self):
        for dark in (True, False):
            i = 0 if dark else 1
            surfaces = {name: pair[i] for name, pair in app.FARBFLAECHEN.items()}
            for ground in ("rand", "ansicht", "fenster", "knopf", "tipp", "wechsel"):
                for text in ("text", "gedimmt"):
                    self.assertGreaterEqual(app.farb_kontrast(surfaces[text], surfaces[ground]), 4.5, (dark, text, ground))
            for theme in app.FARBTHEMEN:
                for accent in ("", "#9b59b6", "#ffff00", "#101010"):
                    tones = app.farbtoene(theme, dark, accent)
                    self.assertEqual(len(tones), 2)
                    self.assertGreaterEqual(app.farb_kontrast(tones[0], surfaces["fenster"]), 4.5, (theme, dark, accent))
                    self.assertGreaterEqual(app.farb_kontrast(tones[0], surfaces["auf_akzent"]), 4.5, (theme, dark, accent))

    def test_scheme_file_is_complete(self):
        scheme = configparser.ConfigParser()
        scheme.read_string(app.farbschema_text(True, "#22b8d6"))
        for group in ("Button", "Complementary", "Header", "Selection", "Tooltip", "View", "Window"):
            self.assertEqual(len(scheme["Colors:" + group]), 12, group)
        self.assertEqual(scheme["Colors:Selection"]["BackgroundNormal"], "34,184,214")

    def test_colors_of_the_desktop(self):
        folder = tempfile.mkdtemp(prefix="drivedeck-colors-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": folder}):
            for text, expected in (("[Colors:Window]\nBackgroundNormal=32,35,38\n[Colors:Selection]\nBackgroundNormal=61,174,233\n",
                                    (True, "#3daee9")),
                                   ("[General]\nAccentColor=155,89,182\n[Colors:Window]\nBackgroundNormal=239,240,241\n", (False, "#9b59b6"))):
                with open(os.path.join(folder, "kdeglobals"), "w", encoding="utf-8") as f:
                    f.write(text)
                self.assertEqual(app.plasma_farben(), expected)


class Sizes(unittest.TestCase):
    def test_gigabytes_and_terabytes(self):
        self.assertEqual(app.taille(0), "0.0 GB")
        self.assertEqual(app.taille(300 * GIB), "300.0 GB")
        self.assertEqual(app.taille(1024 * GIB), "1.00 TB")
        self.assertEqual(app.taille(int(1023.99 * GIB)), "1.00 TB")   # never "1024.0 GB"


class Mounts(unittest.TestCase):
    def test_system_folders_are_ignored_by_whole_name(self):
        self.assertTrue(app.ignore_mount("/boot"))
        self.assertTrue(app.ignore_mount("/boot/efi"))
        self.assertFalse(app.ignore_mount("/bootdisk"))
        self.assertFalse(app.ignore_mount("/mnt/data"))

    def test_partition_to_disk(self):
        for device, disk in (("/dev/sdw1", "/dev/sdw"), ("/dev/nvme9n1p4", "/dev/nvme9n1"),
                             ("/dev/mmcblk9p1", "/dev/mmcblk9")):
            self.assertEqual(app.get_base_disk_device(device), disk)

    def test_mounted_and_unmounted_volumes(self):
        computer = FakeComputer()
        tree = computer.lsblk_tree()
        with mock.patch.object(app.shutil, "disk_usage", lambda path: computer.usage[path]):
            mounted = app.list_real_disks_lsblk(tree)
        self.assertEqual([entry[2] for entry in mounted], ["/dev/nvme9n1p4", "/dev/sdw1", "/dev/sdx1", "/dev/sdy1"])
        self.assertEqual([entry[0] for entry in app.partitions_non_montees(tree)], ["System", "Volume"])

    def test_swap_and_tiny_partitions_are_not_offered(self):
        tree = {"blockdevices": [
            {"name": "sda1", "path": "/dev/sda1", "type": "part", "fstype": "swap", "size": 8 * GIB, "rm": False},
            {"name": "sda2", "path": "/dev/sda2", "type": "part", "fstype": "vfat", "size": GIB // 2, "rm": False},
            {"name": "sdb1", "path": "/dev/sdb1", "type": "part", "fstype": "vfat", "size": GIB // 2, "rm": True}]}
        self.assertEqual([entry[1] for entry in app.partitions_non_montees(tree)], ["/dev/sdb1"])


class DriveDetails(unittest.TestCase):
    def test_useless_serial_numbers_are_dropped(self):
        for useless in ("", None, "0000000000", "unknown", "N/A", "123", "0123456789ABCDEF"):
            self.assertEqual(app.seriennummer_brauchbar(useless), "", useless)
        self.assertEqual(app.seriennummer_brauchbar("  S6XYZ  123 "), "S6XYZ 123")

    def test_kind_of_drive(self):
        for name, transport, rotating, removable, kind in (
                ("nvme0n1", "nvme", False, False, "nvme"), ("sda", "sata", False, False, "ssd"),
                ("sda", "sata", True, False, "hdd"), ("sdb", "usb", True, False, "usb-hdd"),
                ("sdb", "usb", False, True, "usb-stick"), ("sdb", "usb", False, False, "usb-ssd"),
                ("nvme0n1", "usb", False, False, "usb-ssd"), ("vda", "virtio", False, False, "")):
            self.assertEqual(app.laufwerksart(name, transport, rotating, removable), kind, (name, transport))

    def test_vendor_is_only_added_for_usb_devices_that_name_one(self):
        entry = {"model": "BUP BK", "vendor": "Seagate", "rev": "0304", "serial": "NA12345", "tran": "usb",
                 "rota": True, "rm": False}
        self.assertEqual(app.laufwerk_aus_lsblk("sdb", entry)["model"], "Seagate BUP BK")
        self.assertEqual(app.laufwerk_aus_lsblk("sdb", dict(entry, vendor="ATA"))["model"], "BUP BK")
        self.assertEqual(app.laufwerk_aus_lsblk("sda", dict(entry, tran="sata"))["model"], "BUP BK")
        self.assertIsNone(app.laufwerk_aus_lsblk("sda", {}))


NVME_REPORT = """=== START OF SMART DATA SECTION ===
SMART overall-health self-assessment test result: PASSED
SMART/Health Information (NVMe Log 0x02)
Critical Warning:                   0x00
Temperature:                        44 Celsius
Available Spare:                    100%
Available Spare Threshold:          10%
Percentage Used:                    3%
Data Units Read:                    1,000 [512 MB]
Data Units Written:                 2,000 [1.02 GB]
Power Cycles:                       1,224
Power On Hours:                     14,535
Unsafe Shutdowns:                   41
Media and Data Integrity Errors:    0
"""

ATA_REPORT = """=== START OF SMART DATA SECTION ===
SMART overall-health self-assessment test result: PASSED
ID# ATTRIBUTE_NAME          FLAG     VALUE WORST THRESH TYPE      UPDATED  WHEN_FAILED RAW_VALUE
  5 Reallocated_Sector_Ct   0x0033   100   100   010    Pre-fail  Always       -       {reallocated}
  9 Power_On_Hours          0x0032   099   099   000    Old_age   Always       -       812
194 Temperature_Celsius     0x0022   064   052   000    Old_age   Always       -       36
"""


class Smart(unittest.TestCase):
    def test_nvme_report(self):
        values = app.smartctl_werte(NVME_REPORT)
        self.assertEqual((values["kind"], values["state"], values["lifeUsed"], values["hours"], values["temp"]),
                         ("nvme", "good", 3, 14535, 44))
        self.assertEqual(values["written"], 2000 * 512000)

    def test_critical_and_worn_drives(self):
        failing = app.smartctl_werte(NVME_REPORT.replace("0x00\n", "0x04\n"))
        self.assertEqual(failing["state"], "fail")
        worn = app.smartctl_werte(NVME_REPORT.replace("Percentage Used:                    3%",
                                                      "Percentage Used:                    95%"))
        self.assertEqual((worn["state"], worn["reasons"]), ("warn", ["warn:life"]))

    def test_sata_report(self):
        good = app.smartctl_werte(ATA_REPORT.format(reallocated=0))
        self.assertEqual((good["kind"], good["state"], good["hours"], good["temp"]), ("ata", "good", 812, 36))
        self.assertEqual(app.smartctl_werte(ATA_REPORT.format(reallocated=8))["state"], "warn")

    def test_text_without_smart_data(self):
        self.assertIsNone(app.smartctl_werte("smartctl: Unknown USB bridge"))


class LostDriveLink(unittest.TestCase):
    """udisks2 sometimes answers "/" for the drive of an NVMe partition although it knows the drive."""
    def drive(self, serials, disk=("S1", "Model  X ")):
        root = app._UDISKS
        objects = {"/drives/%d" % i: {root + ".Drive": {"Serial": {"data": s}, "Model": {"data": "Model X"}}}
                   for i, s in enumerate(serials)}
        objects["/block_devices/nvme0n1"] = {root + ".Block": {}}

        def run(args, **_kwargs):
            if args[0] == "lsblk":
                text = json.dumps({"blockdevices": [{"serial": disk[0], "model": disk[1]}]})
            elif "GetManagedObjects" in args:
                text = json.dumps({"data": [objects]})
            else:
                text = json.dumps({"data": "/"})
            return app.subprocess.CompletedProcess(args, 0, text, "")
        with mock.patch.object(app.subprocess, "run", run):
            return app._udisks_laufwerk("nvme0n1p4")

    def test_found_by_serial_number_and_model(self):
        self.assertEqual(self.drive(["S0", "S1"]), "/drives/1")

    def test_no_guess(self):
        self.assertEqual(self.drive(["S0"]), "")
        self.assertEqual(self.drive(["S1", "S1"]), "")
        self.assertEqual(self.drive(["S1"], disk=(None, None)), "")


class SafeRemoval(unittest.TestCase):
    """A drive may only be called safe to unplug when nothing on it is in use any more."""
    def eject(self, power_off, busy=(), crypt=False, lsblk_works=True, second="/media/b"):
        """Run _eject on a stick with two mounted partitions; returns (udisksctl calls, messages)."""
        mounted = {"/dev/sdq1": "/media/a", "/dev/sdq2": second}
        calls, messages = [], []

        def run(args, **_kwargs):
            if args[0] == "lsblk":
                if not lsblk_works:
                    return app.subprocess.CompletedProcess(args, 1, "", "error")
                parts = [{"path": p, "type": "part", "mountpoints": [mounted.get(p)]} for p in ("/dev/sdq1", "/dev/sdq2")]
                if crypt:
                    parts.append({"path": "/dev/sdq3", "type": "part", "mountpoints": [None], "children": [
                        {"path": "/dev/mapper/x", "type": "crypt", "mountpoints": [None]}]})
                return app.subprocess.CompletedProcess(args, 0, json.dumps({"blockdevices": [
                    {"path": "/dev/sdq", "type": "disk", "mountpoints": [None], "children": parts}]}), "")
            verb, target = args[1], args[3]
            calls.append((verb, target))
            if verb == "unmount" and target in busy:
                return app.subprocess.CompletedProcess(args, 1, "", "target is busy")
            if verb == "unmount":
                mounted.pop(target, None)
            if verb == "power-off":
                return app.subprocess.CompletedProcess(args, *power_off)
            return app.subprocess.CompletedProcess(args, 0, "", "")

        class Fake:
            messageRequested = mock.Mock(emit=lambda title, text: messages.append((title, text)))
            _diskWake = app.threading.Event()
        with mock.patch.object(app.subprocess, "run", run):
            app.Backend._eject(Fake(), "/dev/sdq1", "STICK")
        return calls, messages

    def test_every_partition_is_unmounted_before_power_off(self):
        calls, messages = self.eject((0, "", ""), crypt=True)
        self.assertEqual(calls, [("unmount", "/dev/sdq1"), ("unmount", "/dev/sdq2"), ("lock", "/dev/sdq3"),
                                 ("power-off", "/dev/sdq")])
        self.assertEqual(messages, [])

    def test_a_busy_partition_stops_everything(self):
        calls, messages = self.eject((0, "", ""), busy=("/dev/sdq2",))
        self.assertNotIn(("power-off", "/dev/sdq"), calls)
        self.assertEqual(len(messages), 1)
        self.assertNotIn("unplug", messages[0][1])

    def test_the_running_system_is_left_alone(self):
        calls, messages = self.eject((1, "", "in use"), crypt=True, second="/")
        self.assertEqual([c for c in calls if c[0] != "power-off"], [("unmount", "/dev/sdq1")])
        self.assertIn("Do not unplug it yet", messages[0][1])

    def test_unplugging_is_only_suggested_when_nothing_is_in_use(self):
        _calls, messages = self.eject((1, "", "not supported"))
        self.assertIn("You can still unplug it", messages[0][1])
        for crypt, lsblk_works in ((True, True), (False, False)):   # still unlocked; state unknown
            _calls, messages = self.eject((1, "", "in use"), crypt=crypt, lsblk_works=lsblk_works)
            self.assertIn("Do not unplug it yet", messages[0][1], (crypt, lsblk_works))


class DolphinPlaces(unittest.TestCase):
    def test_only_own_bookmarks_are_replaced(self):
        def bookmark(href, title, ident):
            return ' <bookmark href="%s">\n  <title>%s</title>\n  <info><metadata><ID>%s</ID></metadata></info>\n </bookmark>\n' % (
                href, title, ident)
        own = bookmark("smb://nas/old", "old", "drivedeck-0123456789")
        users = [bookmark("file:///home/x/drivedeck-backup", "Backup", "1700000000/1"),
                 bookmark("file:///home/x/y", "drivedeck-notes", "1700000000/2")]
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        path = os.path.join(folder, "user-places.xbel")
        with open(path, "w", encoding="utf-8") as f:
            f.write('<xbel xmlns:bookmark="x">\n' + own + "".join(users) + "</xbel>\n")
        with mock.patch.object(app, "PLACES", path):
            app._sync_places([{"name": "", "host": "nas", "share": "new", "user": "me"}])
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for entry in users:
                self.assertIn(entry, text)
            self.assertNotIn("smb://nas/old", text)
            self.assertIn("smb://me@nas/new", text)
            app._sync_places([])   # and its own new entry can be found again
            with open(path, encoding="utf-8") as f:
                self.assertNotIn("smb://", f.read())


class Health(unittest.TestCase):
    """The card and the notification judge a drive like the inspector."""
    def setUp(self):
        app._SANTE.clear()
        app._SMART_BERICHT.clear()
        self.addCleanup(app._SANTE.clear)
        self.addCleanup(app._SMART_BERICHT.clear)

    def health(self, values, seq="1"):
        with mock.patch.object(app, "smart_udisks", lambda _device: values), \
                mock.patch.object(app, "_sante_simple", lambda _name: ""), \
                mock.patch.object(app, "_diskseq", lambda _name: seq):
            return app.disk_health("/dev/sdq1")

    def test_same_verdict_as_the_inspector(self):
        for state, shown in (("warn", "warn"), ("fail", "fail"), ("good", "")):
            app._SANTE.clear()
            self.assertEqual(self.health({"state": state}), shown)

    def test_smartctl_report_of_a_usb_enclosure_counts(self):
        app._SMART_BERICHT["/dev/sdq"] = (0.0, "report", {"state": "warn"}, "1")
        self.assertEqual(self.health(None), "warn")
        app._SANTE.clear()
        self.assertEqual(self.health(None, seq="2"), "", "the report belongs to another drive")

    def test_another_drive_with_the_same_name_starts_clean(self):
        self.assertEqual(self.health({"state": "fail"}, seq="1"), "fail")
        self.assertEqual(self.health({"state": "fail"}, seq="1"), "fail")
        self.assertEqual(self.health({"state": "good"}, seq="2"), "")


class LiveLists(unittest.TestCase):
    """The lists and values the window keeps between two readings."""
    @classmethod
    def setUpClass(cls):
        with mock.patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):   # a test runner has no display
            cls.qt = app.QApplication.instance() or app.QApplication([])
        cls.backend = app.Backend(verzoegert=True)   # no thread is started

    def test_exact_bytes_of_a_share_do_not_rebuild_the_cards(self):
        changes = []
        self.backend.networksChanged.connect(lambda: changes.append(1))
        share = {"mountpoint": "smb://nas/x", "freeText": "10 GB free", "total": 100, "used": 50, "free": 50}
        self.backend._setNetworks([share])
        self.backend._setNetworks([dict(share, used=51, free=49)])
        self.assertEqual(len(changes), 1)
        self.backend._setNetworks([dict(share, freeText="9 GB free")])
        self.assertEqual(len(changes), 2)

    def test_smart_values_leave_with_the_drive(self):
        drive = {"device": "/dev/sdw1", "mountpoint": "/x"}
        other = {"device": "/dev/sdx1", "mountpoint": "/y"}
        self.backend._setDisks([drive, other])
        for device in ("/dev/sdw1", "/dev/sdx1"):
            self.backend._smartSetzen(device, {"state": "good"})
            app._SMART_BERICHT[device[:-1]] = (0.0, "report", {"state": "good"}, "")
        self.backend._setDisks([other])
        self.assertEqual(list(self.backend.smartInfo), ["/dev/sdx1"])
        self.assertEqual(list(app._SMART_BERICHT), ["/dev/sdx"])
        self.assertNotIn("/dev/sdw1", self.backend._smartZeit)   # the next drive with this name is read at once
        app._SMART_BERICHT.clear()

    def test_two_clicks_ask_for_the_password_once(self):
        started, release, runs = app.threading.Event(), app.threading.Event(), []

        def read(_device, _base, run):
            runs.append(run)
            started.set()
            release.wait(5)
        with mock.patch.object(self.backend, "_smartLesen", read):
            first = app.threading.Thread(target=self.backend._smart, args=("/dev/sdq1", False))
            first.start()
            started.wait(5)
            self.backend._smart("/dev/sdq1", True)   # second click while the first still waits: returns at once
            release.set()
            first.join(5)
            self.assertEqual(runs, [{"bericht": True}])   # one run, but the report window is wanted now
            self.backend._smart("/dev/sdq1", True)
        self.assertEqual(len(runs), 2, "a later click works again")

    def test_input_is_checked_before_a_dialog_closes(self):
        check = self.backend.networkError
        self.assertEqual(check("nas", "media", "me", "", False), "")
        for host, share, user, password, remember in (("", "media", "me", "", False), ("na s", "media", "me", "", False),
                                                      ("nas", "", "me", "", False), ("nas", "media", "", "", False),
                                                      ("nas", "media", "a@b", "", False), ("nas", "media", "me", "", True)):
            self.assertNotEqual(check(host, share, user, password, remember), "", (host, share, user))
        self.assertEqual(self.backend.volumeNameError("exfat", "STICK"), "")
        self.assertNotEqual(self.backend.volumeNameError("vfat", "far too long for FAT"), "")
        self.assertNotEqual(self.backend.volumeNameError("iso9660", "x"), "")

    def test_low_space_is_judged_like_the_bar(self):
        """ext4 keeps some space for root: used + free is less than the total."""
        self.backend._einst["notifications"] = True
        self.backend._warn = 20
        sent = []
        drive = {"device": "/dev/sdq1", "label": "x", "total": 1000, "used": 760, "free": 190}
        with mock.patch.object(app, "desktop_benachrichtigung", lambda *a: sent.append(a)):
            self.backend._warnungenPruefen([drive])
            self.assertNotIn(("platz", "/dev/sdq1"), self.backend._gemeldet)
            self.backend._warnungenPruefen([dict(drive, used=800, free=150)])
            self.assertIn(("platz", "/dev/sdq1"), self.backend._gemeldet)
        self.backend._einst["notifications"] = False

    def test_scan_program_is_never_searched_in_the_window_thread(self):
        threads = []
        app.Backend._SCAN_APP[:] = [0.0, False]
        with mock.patch.object(app, "befehl_fuer", lambda name: threads.append(app.threading.current_thread())), \
                mock.patch.object(app.time, "monotonic", lambda: 1000.0):
            self.backend.hasScanApp()
            for thread in app.threading.enumerate():
                if thread is not app.threading.current_thread() and "_scanAppPruefen" in thread.name:
                    thread.join(5)
        self.assertNotIn(app.threading.main_thread(), threads)


class FastStart(unittest.TestCase):
    def test_rates_between_two_measurements(self):
        before, now = (10.0, (100, 200), (1000, 500), (8000, 3000)), (12.0, (150, 300), (5000, 1500), (8000, 2000))
        values = app.stats_werte(before, now, [], {"ip": "x"})
        self.assertEqual((values["cpu"], values["down"], values["up"]), (50, 2000, 500))
        self.assertEqual((values["ramUsed"], values["ramTotal"], values["ip"]), (6000, 8000, "x"))

    def test_system_information_of_the_last_start(self):
        app.sauver_cache_system({"cpuName": "Ryzen", "gpuName": "", "plasma": "6.8", "installed": 5, "host": "secret"})
        self.assertEqual(app.charger_cache_system(), {"cpuName": "Ryzen", "gpuName": "", "plasma": "6.8", "installed": 5})
        for damaged in ("[1]", "{", '{"cpuName": 5, "installed": "x"}'):
            with open(app.SYSTEM_CACHE, "w", encoding="utf-8") as f:
                f.write(damaged)
            self.assertEqual(app.charger_cache_system(), {}, damaged)

    def test_starter_keeps_the_compiled_program(self):
        home = tempfile.mkdtemp(prefix="drivedeck-starter-")
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        program = os.path.join(home, "program.py")

        def run(text):
            with open(program, "w", encoding="utf-8") as f:
                f.write("import sys\nprint(%r, __name__, __file__ == sys.argv[0], sys.argv[1:], sys.pycache_prefix)\n" % text)
            return start()

        def start():
            return subprocess.run([sys.executable, os.path.join(ROOT, "assets", "start.py"), program, "-a"], check=True,
                                  env=dict(os.environ, HOME=home), capture_output=True, text=True, timeout=30).stdout.strip()

        expected = "%s __main__ True ['-a'] None"
        self.assertEqual(run("one"), expected % "one")
        cached = [os.path.join(d, n) for d, _, names in os.walk(os.path.join(home, ".cache")) for n in names]
        self.assertEqual(len(cached), 1, cached)
        self.assertEqual(start(), expected % "one")
        self.assertEqual(run("changed"), expected % "changed", "an update must not start the old version")
        with open(cached[0], "r+b") as f:
            f.truncate(40)
        self.assertEqual(start(), expected % "changed", "a damaged cache must not prevent the start")


class SettingsAndNetwork(unittest.TestCase):
    def test_damaged_settings_fall_back_to_the_defaults(self):
        os.makedirs(app.CONFIG_DIR, exist_ok=True)
        for content in ("{not json", "[1, 2]", json.dumps({"warn_threshold_percent": "much", "click_mode": 7})):
            with open(app.PREFS_CONFIG, "w", encoding="utf-8") as f:
                f.write(content)
            settings = app.lade_einstellungen()
            self.assertEqual(settings["warn_threshold_percent"], app.WARN_STD, content)
            self.assertEqual(settings["click_mode"], "system", content)

    def test_settings_survive_saving(self):
        settings = app.lade_einstellungen()
        settings.update(warn_threshold_percent=15, compact_toolbar=True, custom_name="My PC")
        app.speichere_einstellungen(settings)
        self.assertEqual(app.lade_einstellungen(), settings)

    def test_atomic_write_leaves_no_temporary_file(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        app.schreibe_atomar(os.path.join(folder, "a.json"), "one")
        app.schreibe_atomar(os.path.join(folder, "a.json"), "two")
        self.assertEqual(os.listdir(folder), ["a.json"])

    def test_names_are_cleaned(self):
        self.assertEqual(app.name_begrenzen("  My\nPC\x07  "), "My PC")
        self.assertEqual(app.name_begrenzen(None), "")

    def test_share_paths_and_addresses(self):
        self.assertEqual(app.freigabe_teile("//nas/media/films"), ("nas", "media"))
        self.assertEqual(app.freigabe_teile("/dev/sda1"), ("", ""))
        self.assertEqual(app.net_url({"host": "nas", "share": "my films", "user": "a@b"}), "smb://a%40b@nas/my%20films")
        self.assertTrue(app.gleiche_freigabe({"host": "NAS", "share": "/Media/"}, "//nas/media"))

    def test_desktop_entry_arguments(self):
        self.assertEqual(app.exec_argumente("dolphin --new-window %U", "/mnt/x"), ["dolphin", "--new-window", "/mnt/x"])
        self.assertEqual(app.exec_argumente("thunar %i", "/mnt/x"), ["thunar", "/mnt/x"])
        self.assertEqual(app.exec_argumente('broken "quote', "/mnt/x"), [])

    def test_password_needed_to_unmount(self):
        self.assertTrue(app.umount_braucht_root("umount: /mnt/x: must be superuser to unmount."))
        self.assertFalse(app.umount_braucht_root("umount: /mnt/x: target is busy."))


if __name__ == "__main__":
    unittest.main()

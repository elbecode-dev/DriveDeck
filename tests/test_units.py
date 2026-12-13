# SPDX-License-Identifier: GPL-3.0-or-later
"""The functions that turn system data into what the window shows."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from fake_system import FakeComputer
from support import load_app

app = load_app()
GIB = 1024 ** 3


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

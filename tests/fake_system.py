# SPDX-License-Identifier: GPL-3.0-or-later
"""A made-up computer for the tests and the screenshots.

``FakeComputer.install()`` replaces ``subprocess`` and ``shutil.which`` in this process, so the application only ever
sees invented drives, printers and devices. No command of the real system is started; anything the fake does not know
behaves like a program that is not installed. Serial numbers are invented too.
"""
import collections
import json
import os
import shutil
import subprocess

GIB = 1024 ** 3
TIB = 1024 ** 4
UDISKS = "org.freedesktop.UDisks2"

Usage = collections.namedtuple("Usage", "total used free")
# "installed" programs: the first ones answer, the others only make their buttons appear and are never started
PROGRAMS = ("lsblk", "busctl", "lpstat", "udevadm", "nvidia-smi", "plasmashell", "stat",
            "konsole", "plasma-systemmonitor", "filelight", "dolphin", "systemsettings", "fstrim", "pkexec")


class FakeComputer:
    def __init__(self):
        self.blocked = set()
        self.ticks = 0
        self.commands = []
        # these folders do not exist: only the (faked) disk usage is asked for them
        self.mounts = {name: "/media/demo/" + name for name in ("Extern", "Movies", "Stick")}
        self.usage = {
            "/": Usage(int(300.1 * GIB), int(221.0 * GIB), int(79.1 * GIB)),
            self.mounts["Extern"]: Usage(int(953.8 * GIB), int(843.9 * GIB), int(109.9 * GIB)),
            self.mounts["Movies"]: Usage(int(4.55 * TIB), int(0.23 * TIB), int(4.32 * TIB)),
            self.mounts["Stick"]: Usage(int(28.9 * GIB), int(7.2 * GIB), int(21.7 * GIB)),
        }
        # whole disks: model, firmware, serial, rotating, transport, removable
        self.disks = {
            "nvme9n1": ("WD_BLACK SN850X 1000GB", "620331WD", "DEMO12345634", False, "nvme", False),
            "sdw": ("FIKWOT FN501Pro 1TB", "1.00", "DEMO20260001", False, "usb", False),
            "sdx": ("BUP BK", "0304", "DEMO20260002", True, "usb", False),
            "sdy": ("DataTraveler 3.0", "PMAP", "DEMO20260003", False, "usb", True),
            "sdz": ("Samsung SSD 870 EVO 2TB", "SVT02B6Q", "DEMO20260004", False, "sata", False),
        }

    # ------------------------------------------------------------------------------------------------------------------
    def _partition(self, name, mountpoint, fstype, size, label="", rm=False):
        return {"name": name, "path": "/dev/" + name, "mountpoint": mountpoint, "mountpoints": [mountpoint],
                "fstype": fstype, "size": int(size), "type": "part", "label": label or None, "tran": None, "rm": rm}

    def diskstats(self):
        """Read and written sectors per partition, growing unevenly so that the little graphs have something to show."""
        self.ticks += 1
        result = {}
        for number, name in enumerate(("nvme9n1p4", "sdw1", "sdx1", "sdy1")):
            reading = writing = 0
            for tick in range(1, self.ticks + 1):
                wave = (tick * (3 + number) + number * 5) % 11
                reading += wave * wave * (2 if number == 0 else 1) // 2
                writing += (wave + 4) % 11
            result[name] = (reading, writing)
        return result

    def drive_entry(self, disk):
        """The lsblk entry of one whole disk, or None."""
        entries = json.loads(self._lsblk(["lsblk", "-d", "/dev/" + disk]))["blockdevices"]
        return entries[0] if entries else None

    def lsblk_tree(self):
        parts = {
            "nvme9n1": [self._partition("nvme9n1p4", "/", "btrfs", self.usage["/"].total)],
            "sdw": [self._partition("sdw1", self.mounts["Extern"], "ext4", self.usage[self.mounts["Extern"]].total, "Extern")],
            "sdx": [self._partition("sdx1", self.mounts["Movies"], "btrfs", self.usage[self.mounts["Movies"]].total,
                                    "Movies & Series")],
            "sdy": [self._partition("sdy1", self.mounts["Stick"], "exfat", self.usage[self.mounts["Stick"]].total,
                                    "STICK", rm=True)],
            "sdz": [self._partition("sdz1", None, "ntfs", 625.6 * GIB, "System"),
                    self._partition("sdz2", None, "ext4", 1.82 * TIB, "Volume")],
        }
        devices = []
        for name, disk in self.disks.items():
            tran, rm = disk[4], disk[5]
            devices.append({"name": name, "path": "/dev/" + name, "mountpoint": None, "mountpoints": [None],
                            "fstype": None, "size": 2 * TIB, "type": "disk", "label": None, "tran": tran, "rm": rm,
                            "children": parts[name]})
        return {"blockdevices": devices}

    def _lsblk(self, args):
        if "-dno" in args:   # transport of one disk
            disk = self.disks.get(os.path.basename(args[-1]))
            return disk[4] + "\n" if disk else "\n"
        if "-d" in args:     # model, firmware, serial of one disk
            disk = self.disks.get(os.path.basename(args[-1]))
            if not disk:
                return json.dumps({"blockdevices": []})
            model, rev, serial, rota, tran, rm = disk
            return json.dumps({"blockdevices": [{"name": os.path.basename(args[-1]), "model": model, "vendor": "ATA",
                                                 "rev": rev, "serial": serial, "rota": rota, "tran": tran, "rm": rm}]})
        return json.dumps(self.lsblk_tree())

    # ------------------------------------------------------------------------------------------------------------------
    def _busctl(self, args):
        """The few udisks2 calls the application makes (SMART data and temperatures)."""
        if "--system" not in args or UDISKS not in args:
            return None
        verb = args[3]
        obj = args[args.index(UDISKS) + 1]
        if "/block_devices/" in obj:
            name = obj.rsplit("/", 1)[1].rstrip("0123456789") if "/sd" in obj else obj.rsplit("/", 1)[1].split("p")[0]
            if name not in self.disks:
                return None
            return json.dumps({"type": "o", "data": "/org/freedesktop/UDisks2/drives/" + name})
        name = obj.rsplit("/", 1)[1]
        temperature = {"nvme9n1": 44, "sdw": 38, "sdx": 33, "sdz": 36}.get(name)
        nvme = {"SmartUpdated": 1, "SmartPowerOnHours": 14535, "SmartTemperature": 317.15,
                "SmartSelftestStatus": "success", "SmartCriticalWarning": []}
        attributes = {"percent_used": 3, "avail_spare": 100, "spare_thresh": 10, "power_cycles": 1224,
                      "unsafe_shutdowns": 41, "total_data_written": 58_164_000_000_000,
                      "total_data_read": 97_417_000_000_000, "media_errors": 0}
        if verb == "get-property":
            interface, prop = args[-2], args[-1]
            if interface.endswith("NVMe.Controller"):
                if name == "nvme9n1" and prop in nvme:
                    return json.dumps({"data": nvme[prop]})
            elif interface.endswith("Drive.Ata") and temperature is not None and name != "nvme9n1":
                if prop == "SmartTemperature":
                    return json.dumps({"data": temperature + 273.15})
            return None
        if name != "nvme9n1":
            return None
        interface = args[-1] if "GetAll" in args else args[args.index(obj) + 1]
        if "GetAll" in args:
            if not interface.endswith("NVMe.Controller"):
                return None
            return json.dumps({"data": [{key: {"data": value} for key, value in nvme.items()}]})
        if "SmartGetAttributes" in args:
            return json.dumps({"data": [{key: {"data": value} for key, value in attributes.items()}]})
        return None

    def _lpstat(self, _args):
        return ("system default destination: Epson_WF4830\n"
                "device for Epson_WF4830: usb://EPSON/WF-4830%20Series\n"
                "printer Epson_WF4830 is idle.  enabled since Mon 01 Jan 2026\n")

    def _udevadm(self, args):
        if "--export-db" not in args:
            return ""
        entries = []
        for number, (name, kind) in enumerate((("Demo Gaming Keyboard", "ID_INPUT_KEYBOARD"),
                                              ("Demo Gaming Mouse", "ID_INPUT_MOUSE"),
                                              ("Demo Gamepad", "ID_INPUT_JOYSTICK")), 1):
            entries.append("P: /devices/pci0000:00/usb1/1-%d/1-%d:1.0/input/input%d\nE: NAME=\"%s\"\nE: %s=1"
                           % (number, number, number, name, kind))
        return "\n\n".join(entries)

    def _nvidia_smi(self, args):
        return "47\n" if "--query-gpu=temperature.gpu" in args else "NVIDIA GeForce RTX 4080 SUPER\n"

    def _plasmashell(self, _args):
        return "plasmashell 6.8.3\n"

    def _stat(self, _args):
        return "1780272000\n"   # birth time of the system drive: 2026-06-01

    # ------------------------------------------------------------------------------------------------------------------
    def _answer(self, args):
        """(exit code, output) for a command, or None when the program is "not installed"."""
        name = os.path.basename(str(args[0]))
        handler = {"lsblk": self._lsblk, "busctl": self._busctl, "lpstat": self._lpstat,
                   "udevadm": self._udevadm, "nvidia-smi": self._nvidia_smi, "plasmashell": self._plasmashell,
                   "stat": self._stat}.get(name)
        if handler is None:
            self.blocked.add(name)
            return None
        output = handler([str(a) for a in args])
        return (1, "") if output is None else (0, output)

    def install(self):
        computer = self
        real_disk_usage = shutil.disk_usage

        def run(args, *_positional, **kwargs):
            if isinstance(args, str):
                args = args.split()
            computer.commands.append([str(a) for a in args])
            answer = computer._answer(args)
            if answer is None:
                raise FileNotFoundError(2, "not available in the fake system", str(args[0]))
            code, output = answer
            if not (kwargs.get("text") or kwargs.get("universal_newlines") or kwargs.get("encoding")):
                output = output.encode()
            if kwargs.get("check") and code:
                raise subprocess.CalledProcessError(code, args, output)
            return subprocess.CompletedProcess(args, code, output, "" if isinstance(output, str) else b"")

        class NoProcess:
            def __init__(self, args, *_positional, **_kwargs):
                name = os.path.basename(str(args[0] if isinstance(args, (list, tuple)) else args))
                computer.blocked.add(name)
                raise FileNotFoundError(2, "starting programs is disabled in the fake system", name)

        def disk_usage(path):
            return computer.usage.get(os.fspath(path)) or real_disk_usage(path)

        subprocess.run = run
        subprocess.Popen = NoProcess
        shutil.which = lambda cmd, *_a, **_k: "/fake/" + cmd if cmd in PROGRAMS else None
        shutil.disk_usage = disk_usage

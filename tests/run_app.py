#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Start DriveDeck offscreen against the fake computer, do one thing, report what happened.

    python3 tests/run_app.py [--lang de_DE] [--open properties|settings|about|hardware]
                             [--select] [--size 1100x700] [--shot out.png] [--dialog-shot out.png]
                             [--color-scheme file.colors] [--icon-theme name]

The last line of the output is a JSON report. The home folder is a new temporary one, the session and system bus are
unreachable and no window appears on the screen.
"""
import argparse
import configparser
import importlib.util
import json
import os
import shutil
import sys
import tempfile

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
HARMLESS = ("Could not find any platform plugin",   # KWindowSystem on the offscreen platform
            "This plugin does not support raise()",
            "QFont::fromString: Invalid description")

parser = argparse.ArgumentParser()
parser.add_argument("--lang", default="en_US")
parser.add_argument("--open", choices=("properties", "settings", "about", "hardware"))
parser.add_argument("--select", action="store_true", help="select the system drive (fills the inspector)")
parser.add_argument("--inspector-later", action="store_true",
                    help="select the system drive while the inspector is hidden, then show it")
parser.add_argument("--activity", action="store_true", help="invented read/write activity on the drives (for pictures)")
parser.add_argument("--hide", action="append", default=[], help="hide a section, for example reseau")
parser.add_argument("--size", help="window size, for example 1100x700")
parser.add_argument("--shot", help="save a picture of the main window")
parser.add_argument("--dialog-shot", help="save a picture of the opened dialog only")
parser.add_argument("--color-scheme", help="KDE .colors file (needs the KDE platform theme)")
parser.add_argument("--icon-theme", help="name of an installed icon theme")
parser.add_argument("--opengl", action="store_true", help="draw with OpenGL (shadows and effects, for pictures)")
parser.add_argument("--wait", type=int, default=2500, help="milliseconds to wait after the drives are listed")
parser.add_argument("--steps", help="""JSON list of steps after the drives are listed: ["key", "Shift+F10"] presses a key,
                    ["qml", "expression"] evaluates one (results in "steps"), ["shot", "out.png"] saves a picture, ["close", ""] closes the window,
                    ["click" | "right" | "double", "item"] uses the mouse in the middle of an item""")
parser.add_argument("--font-size", type=int, help="size of the system font in points")
parser.add_argument("--no-animations", action="store_true", help="animation speed \"instant\" as in the system settings")
parser.add_argument("--gliding", action="store_true", help="the graphs glide although no window is active offscreen")
args = parser.parse_args()

# ---- isolate: must happen before the application module is imported --------------------------------------------------
base = tempfile.mkdtemp(prefix="drivedeck-test-")
data_dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
if args.icon_theme:   # the user's own icon themes may be needed, read only
    data_dirs = os.path.expanduser("~/.local/share") + ":" + data_dirs
for name, sub in (("HOME", "home"), ("XDG_CONFIG_HOME", "home/.config"), ("XDG_CACHE_HOME", "home/.cache"),
                  ("XDG_DATA_HOME", "home/.local/share"), ("XDG_STATE_HOME", "home/.local/state"),
                  ("XDG_RUNTIME_DIR", "run")):
    os.environ[name] = os.path.join(base, sub)
    os.makedirs(os.environ[name], mode=0o700, exist_ok=True)
os.makedirs(os.environ["XDG_CONFIG_HOME"], exist_ok=True)
with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "user-dirs.dirs"), "w", encoding="utf-8") as f:
    for key, folder in (("DESKTOP", "Desktop"), ("DOCUMENTS", "Documents"), ("DOWNLOAD", "Downloads"),
                        ("MUSIC", "Music"), ("PICTURES", "Pictures"), ("VIDEOS", "Videos")):
        os.makedirs(os.path.join(os.environ["HOME"], folder), exist_ok=True)
        f.write('XDG_%s_DIR="$HOME/%s"\n' % (key, folder))
for name in ("WAYLAND_DISPLAY", "DISPLAY", "DRIVEDECK_QML", "DRIVEDECK_PROFILE", "DRIVEDECK_SANTE_TEST"):
    os.environ.pop(name, None)
os.environ.update({"XDG_DATA_DIRS": data_dirs, "QT_QPA_PLATFORM": "offscreen",
                   "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent",
                   "DBUS_SYSTEM_BUS_ADDRESS": "unix:path=/nonexistent",
                   "DRIVEDECK_MULTI": "1", "DRIVEDECK_NOBLUR": "1",
                   "LANG": args.lang + ".UTF-8", "LC_ALL": args.lang + ".UTF-8", "LANGUAGE": ""})

kdeglobals = configparser.ConfigParser(interpolation=None, strict=False)
setattr(kdeglobals, "optionxform", str)   # KDE keys are case sensitive
if args.color_scheme:
    kdeglobals.read(args.color_scheme, encoding="utf-8")
    os.environ["QT_QPA_PLATFORMTHEME"] = "kde"
    os.environ["QT_STYLE_OVERRIDE"] = "Breeze"   # buttons and check boxes as on a Plasma desktop
if args.icon_theme:
    if not kdeglobals.has_section("Icons"):
        kdeglobals.add_section("Icons")
    kdeglobals.set("Icons", "Theme", args.icon_theme)
    os.environ["QT_QPA_PLATFORMTHEME"] = "kde"
if args.no_animations:
    kdeglobals["KDE"] = {**(kdeglobals["KDE"] if kdeglobals.has_section("KDE") else {}), "AnimationDurationFactor": "0"}
if kdeglobals.sections():
    with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "kdeglobals"), "w", encoding="utf-8") as f:
        kdeglobals.write(f, space_around_delimiters=False)

if args.opengl:
    os.environ.pop("QT_QUICK_BACKEND", None)
else:
    os.environ["QT_QUICK_BACKEND"] = "software"

if args.hide:
    os.makedirs(os.path.join(os.environ["XDG_CONFIG_HOME"], "drivedeck"), exist_ok=True)
    with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "drivedeck", "rubriques.json"), "w") as f:
        json.dump({name: {"shown": False} for name in args.hide}, f)

sys.path.insert(0, TESTS)
from fake_system import FakeComputer   # noqa: E402

computer = FakeComputer()
computer.install()

from PyQt6.QtCore import QPoint, Qt, QTimer, qInstallMessageHandler   # noqa: E402
from PyQt6.QtGui import QFont, QKeySequence   # noqa: E402
from PyQt6.QtTest import QTest   # noqa: E402
from PyQt6.QtQml import QQmlEngine, QQmlExpression   # noqa: E402
from PyQt6.QtQuick import QQuickWindow   # noqa: E402
from PyQt6.QtWidgets import QApplication   # noqa: E402

spec = importlib.util.spec_from_file_location("drivedeck", os.path.join(ROOT, "drivedeck.py"))
assert spec is not None and spec.loader is not None
drivedeck = importlib.util.module_from_spec(spec)
sys.modules["drivedeck"] = drivedeck
sys.argv = [os.path.join(ROOT, "drivedeck.py")]
spec.loader.exec_module(drivedeck)
if args.gliding:
    condition = "readonly property bool fliessend: win.active && win.fensterAktiv && effekte && bewegung"
    assert condition in drivedeck.QML
    setattr(drivedeck, "QML", drivedeck.QML.replace(condition, "readonly property bool fliessend: bewegung"))
setattr(drivedeck, "list_network_mounts", lambda: [])      # would read the real /proc/mounts
setattr(drivedeck, "lokale_ip", lambda: "192.168.1.10")    # no real address in reports or pictures


def drive_data(device):
    """Like laufwerk_daten, without the check in /sys that the invented drives cannot pass."""
    disk = os.path.basename(drivedeck.get_base_disk_device(device))
    entry = computer.drive_entry(disk)
    return drivedeck.laufwerk_aus_lsblk(disk, entry) if entry else None


setattr(drivedeck, "laufwerk_daten", drive_data)
setattr(drivedeck, "lire_diskstats", computer.diskstats if args.activity else dict)

messages: list[str] = []
report: dict = {"version": drivedeck.APP_VERSION, "messages": messages, "drives": [], "ok": False}
def collect(_kind, _context, text):
    if text and not text.startswith(HARMLESS):
        messages.append(text)


qInstallMessageHandler(collect)


class FirstValues(drivedeck.Backend):
    """Note what the window can show in its very first frame."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        report["firstStats"], report["firstSystem"] = dict(self._stats), dict(self._sysInfo)


setattr(drivedeck, "Backend", FirstValues)


main_window: list = []


def window():
    if not main_window:
        main_window.append(find_window())
    return main_window[0]   # also while it is hidden


def find_window():
    return next(w for w in QApplication.topLevelWindows() if isinstance(w, QQuickWindow) and w.title() and w.isVisible()
                and QQmlEngine.contextForObject(w) is not None)


def qml(expression):
    """Evaluate a JavaScript expression in the context of the main window."""
    w = window()
    e = QQmlExpression(QQmlEngine.contextForObject(w), w, expression)
    value = e.evaluate()[0]
    if e.hasError():
        messages.append("expression %r: %s" % (expression, e.error().toString()))
    return value


def finish():
    try:
        if os.environ.get("DD_DEBUG"):
            report["debug"] = qml(os.environ["DD_DEBUG"])
        w = window()
        report["model"] = json.loads(qml('JSON.stringify((win.driveFuer("/dev/nvme9n1p4") || {}).model || "")'))
        report["smart"] = json.loads(qml('JSON.stringify((backend.smartInfo["/dev/nvme9n1p4"] || {}).state || "")'))
        if args.shot:
            report["shot"] = w.grabWindow().save(args.shot)
        if args.open and args.open != "hardware":
            loader = {"properties": "propsDialogLoader", "settings": "settingsDialogLoader",
                      "about": "aboutDialogLoader"}[args.open]
            report["dialogVisible"] = bool(qml("%s.item !== null && %s.item.visible" % (loader, loader)))
            if args.dialog_shot:
                box = json.loads(qml("JSON.stringify([%s.item.x, %s.item.y, %s.item.width, %s.item.height])"
                                     % ((loader,) * 4)))
                image = w.grabWindow()
                ratio = image.devicePixelRatio()
                report["shot"] = image.copy(*(round(v * ratio) for v in box)).save(args.dialog_shot)
        if args.open == "hardware":
            report["windows"] = sorted(w.title() for w in QApplication.topLevelWindows() if w.isVisible())
        report["ok"] = True
    except Exception as error:   # a broken run must still report, not hang
        report["error"] = repr(error)
    done()


def serial_written():
    """True if a serial number of the fake drives reached a file (it must only live in memory)."""
    serials = [disk[2].encode() for disk in computer.disks.values()]
    for folder, _dirs, files in os.walk(base):
        for name in files:
            try:
                with open(os.path.join(folder, name), "rb") as f:
                    content = f.read()
            except OSError:
                continue
            if any(serial in content for serial in serials):
                return True
    return False


def done():
    report["serialOnDisk"] = serial_written()
    shutil.rmtree(base, ignore_errors=True)
    report["blocked"] = sorted(computer.blocked)
    report["privileged"] = [c for c in computer.commands if os.path.basename(c[0]) in ("pkexec", "sudo")]
    report["udisks"] = [c[1:] for c in computer.commands if os.path.basename(c[0]) == "udisksctl"]
    print(json.dumps(report), flush=True)
    os._exit(0)


def run_steps(steps):
    """One step every 250 ms, so that menus and dialogs have time to open."""
    if not steps:
        finish()
        return
    kind, value = steps[0]
    try:
        if kind == "key":
            combination = QKeySequence(value)[0]
            target = QApplication.focusWindow() or window()
            getattr(QTest, "keyClick")(target, combination.key(), combination.keyboardModifiers())
        elif kind == "qml":
            report.setdefault("steps", []).append(json.loads(qml("JSON.stringify([%s])" % value))[0])
        elif kind in ("click", "right", "double"):
            x, y = json.loads(qml("(function(i) { const p = i.mapToItem(null, i.width / 2, i.height / 2); "
                                  "return JSON.stringify([p.x, p.y]) })(%s)" % value))
            button = Qt.MouseButton.RightButton if kind == "right" else Qt.MouseButton.LeftButton
            for action in ("mouseClick", "mouseDClick") if kind == "double" else ("mouseClick",):
                getattr(QTest, action)(window(), button, Qt.KeyboardModifier.NoModifier, QPoint(round(x), round(y)))
        elif kind == "close":   # like the button in the title bar
            window().close()
        elif kind == "shot":
            window().grabWindow().save(value)
    except Exception as error:
        report["error"] = "%s %r: %r" % (kind, value, error)
        done()
    QTimer.singleShot(250, lambda: run_steps(steps[1:]))


def act():
    try:
        report["drives"] = json.loads(qml("JSON.stringify(backend.disks.map(d => d.label))"))
        if args.size:
            width, height = (int(v) for v in args.size.split("x"))
            qml("win.width = %d; win.height = %d" % (width, height))
            report["size"] = json.loads(qml("JSON.stringify([win.width, win.height])"))
        if args.select:
            qml('win.selectedKey = "/"')
        if args.inspector_later:
            qml('win.inspectorWanted = false')
            qml('win.selectedKey = "/"')
            QTimer.singleShot(300, lambda: qml('win.inspectorWanted = true'))
        if args.open == "properties":
            qml('win.showProps(backend.disks[0])')
        elif args.open == "settings":
            qml('win.openSettings()')
        elif args.open == "about":
            qml('win.lazy(aboutDialogLoader).open()')
        elif args.open == "hardware":
            qml('win.openHardware()')
    except Exception as error:
        report["error"] = repr(error)
        done()
    QTimer.singleShot(args.wait, lambda: run_steps(json.loads(args.steps or "[]")))


waited = [0]


def wait_for_drives():
    waited[0] += 250
    try:
        ready = qml("backend && backend.disks ? backend.disks.length : 0")
    except StopIteration:
        ready = 0
    if ready and waited[0] >= 1500:
        QTimer.singleShot(args.wait, act)
    elif waited[0] > 20000:
        report["error"] = "the drives were never listed"
        done()
    else:
        QTimer.singleShot(250, wait_for_drives)


real_exec = QApplication.exec


def exec_with_script(*_args):
    if args.font_size:
        font = QFont(QApplication.font())
        font.setPointSize(args.font_size)
        QApplication.setFont(font)
    QTimer.singleShot(250, wait_for_drives)
    QTimer.singleShot(60000, done)
    return real_exec()


QApplication.exec = exec_with_script
drivedeck.main()
report.setdefault("error", "the application ended on its own")
done()

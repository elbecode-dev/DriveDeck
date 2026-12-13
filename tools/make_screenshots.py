#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Take the README screenshots of the main window and its dialogs.

The window is drawn offscreen against the invented computer of tests/fake_system.py, so no drive name, serial number
or network address of a real system ends up in a picture. Only the CPU, mainboard, kernel and memory figures are those
of the computer the script runs on.

    python3 tools/make_screenshots.py [--dark-scheme x.colors --dark-icons name] [--light-scheme y.colors ...]

Writes hero.png, main-dark.png, compact.png, properties.png and settings.png to docs/screenshots/. The pictures of the
System information window (specs-*.png) are not taken here.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMES = "/usr/share/color-schemes/"

parser = argparse.ArgumentParser(description="Take the README screenshots of the main window and its dialogs.")
parser.add_argument("--dark-scheme", default=SCHEMES + "BreezeDark.colors")
parser.add_argument("--dark-icons", default="breeze-dark")
parser.add_argument("--light-scheme", default=SCHEMES + "BreezeLight.colors")
parser.add_argument("--light-icons", default="breeze")
parser.add_argument("--out", default=os.path.join(ROOT, "docs", "screenshots"))
args = parser.parse_args()


def take(picture, dark=True, dialog=False, *options):
    scheme, icons = (args.dark_scheme, args.dark_icons) if dark else (args.light_scheme, args.light_icons)
    command = [sys.executable, os.path.join(ROOT, "tests", "run_app.py"), "--color-scheme", scheme, "--icon-theme", icons,
               "--opengl", "--activity", "--hide", "net", "--wait", "9000",
               "--dialog-shot" if dialog else "--shot", picture, *options]
    result = subprocess.run(command, capture_output=True, text=True, timeout=180,
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    report = json.loads(result.stdout.strip().splitlines()[-1])
    if not report["ok"] or not report.get("shot") or report["messages"]:
        sys.exit("screenshot %s failed: %s" % (os.path.basename(picture), report))
    print("  " + os.path.basename(picture))


def split(left, right, target):
    """Dark on the left, light on the right, divided by a slanted line."""
    a, b = QImage(left), QImage(right)
    w, h = a.width(), a.height()
    top, bottom = w * 0.59, w * 0.455
    area = QPainterPath(QPointF(top, 0))
    for point in (QPointF(w, 0), QPointF(w, h), QPointF(bottom, h)):
        area.lineTo(point)
    area.closeSubpath()
    result = a.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(result)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setClipPath(area)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    p.drawImage(0, 0, b)
    p.setClipping(False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    p.setPen(QPen(QColor(128, 128, 128, 200), 2, Qt.PenStyle.SolidLine))
    p.drawLine(QPointF(top, 0), QPointF(bottom, h))
    p.end()
    result.save(target)


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
app = QGuiApplication(sys.argv[:1])
os.makedirs(args.out, exist_ok=True)
with tempfile.TemporaryDirectory() as folder:
    dark, light = os.path.join(folder, "dark.png"), os.path.join(folder, "light.png")
    take(dark, True, False, "--size", "2260x1000", "--select")
    take(light, False, False, "--size", "2260x1000", "--select")
    split(dark, light, os.path.join(args.out, "hero.png"))
    print("  hero.png")
    take(os.path.join(args.out, "main-dark.png"), True, False, "--size", "2260x1000")
    take(os.path.join(args.out, "compact.png"), True, False, "--size", "1180x860")
    take(os.path.join(args.out, "properties.png"), True, True, "--size", "1400x1150", "--select", "--open", "properties")
    take(os.path.join(args.out, "settings.png"), True, True, "--size", "1400x1150", "--open", "settings")

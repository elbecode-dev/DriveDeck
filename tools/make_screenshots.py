#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Take the README screenshots of the main window and its dialogs, in English and German.

The window is drawn offscreen against the invented computer of tests/fake_system.py, so no drive name, serial number
or network address of a real system ends up in a picture. Only the CPU, mainboard, kernel and memory figures are those
of the computer the script runs on.

    python3 tools/make_screenshots.py [--dark-scheme x.colors --dark-icons name] [--light-scheme y.colors ...]

Writes docs/images/en/*.webp and docs/images/de/*.webp. The pictures of the System information window
(docs/images/specs-*.webp) are not taken here.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from PyQt6.QtCore import QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMES = "/usr/share/color-schemes/"

parser = argparse.ArgumentParser(description="Take the README screenshots of the main window and its dialogs.")
parser.add_argument("--dark-scheme", default=SCHEMES + "BreezeDark.colors")
parser.add_argument("--dark-icons", default="breeze-dark")
parser.add_argument("--light-scheme", default=SCHEMES + "BreezeLight.colors")
parser.add_argument("--light-icons", default="breeze")
parser.add_argument("--out", default=os.path.join(ROOT, "docs", "images"))
args = parser.parse_args()


def take(picture, lang, *options, dark=True, how="--shot"):
    scheme, icons = (args.dark_scheme, args.dark_icons) if dark else (args.light_scheme, args.light_icons)
    command = [sys.executable, os.path.join(ROOT, "tests", "run_app.py"), "--color-scheme", scheme, "--icon-theme", icons,
               "--lang", lang, "--opengl", "--activity", "--hide", "net", "--wait", "9000"]
    if how == "--steps":
        command += [how, json.dumps([["qml", options[-1]], ["shot", picture]]), *options[:-1]]
    else:
        command += [how, picture, *options]
    result = subprocess.run(command, capture_output=True, text=True, timeout=180,
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    report = json.loads(result.stdout.strip().splitlines()[-1])
    if not report["ok"] or report["messages"] or not os.path.exists(picture):
        raise RuntimeError("screenshot %s failed: %s" % (os.path.basename(picture), report))


def save(image, target):
    if not image.save(target, quality=90):
        raise RuntimeError("cannot write " + target)
    print("  " + os.path.relpath(target, args.out))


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
    save(result, target)


def grid(pictures, target):
    """Four windows in two rows, at half size."""
    images = [QImage(p) for p in pictures]
    w, h, gap = images[0].width() // 2, images[0].height() // 2, 16
    result = QImage(2 * w + gap, 2 * h + gap, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(0)
    p = QPainter(result)
    for i, image in enumerate(images):
        p.drawImage((i % 2) * (w + gap), (i // 2) * (h + gap),
                    image.scaled(w, h, transformMode=Qt.TransformationMode.SmoothTransformation))
    p.end()
    save(result, target)


THEMES = (("aurora", "dark"), ("forest", "light"), ("amber", "dark"), ("rose", "dark"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
app = QGuiApplication(sys.argv[:1])
WIDE = ("--size", "1780x880")
for lang in ("en_US", "de_DE"):
    target = os.path.join(args.out, lang[:2])
    os.makedirs(target, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        def raw(name):
            return os.path.join(folder, name + ".png")

        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(take, raw("main"), lang, *WIDE),
                    pool.submit(take, raw("dark"), lang, *WIDE, "--select"),
                    pool.submit(take, raw("light"), lang, *WIDE, "--select", dark=False),
                    pool.submit(take, raw("warning"), lang, *WIDE, "pilleWarn.clicked()", how="--steps"),
                    pool.submit(take, raw("compact"), lang, "--size", "1180x860"),
                    pool.submit(take, raw("properties"), lang, "--size", "1400x1150", "--select", "--open", "properties",
                                how="--dialog-shot"),
                    pool.submit(take, raw("settings"), lang, "--size", "1400x1250", "--open", "settings", how="--dialog-shot")]
            jobs += [pool.submit(take, raw(theme), lang, *WIDE,
                                 'backend.setColorTheme("%s") || backend.setAppearance("%s") || 0' % (theme, design), how="--steps")
                     for theme, design in THEMES]
            for job in jobs:
                job.result()
        split(raw("dark"), raw("light"), os.path.join(target, "hero.webp"))
        grid([raw(theme) for theme, _design in THEMES], os.path.join(target, "themes.webp"))
        for name in ("main", "light", "compact", "properties", "settings"):
            save(QImage(raw(name)), os.path.join(target, name + ".webp"))
        # Details for the small pictures: source, x, y, width, height
        for name, source, *area in (("drives", "main", 306, 118, 570, 258), ("folders", "main", 306, 462, 746, 315),
                                    ("smart", "properties", 6, 466, 490, 200), ("warning", "warning", 868, 112, 562, 215)):
            save(QImage(raw(source)).copy(QRect(*area)), os.path.join(target, name + ".webp"))

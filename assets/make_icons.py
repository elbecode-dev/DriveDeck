#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Erzeugt die PNG-Symbole von DriveDeck in allen Größen aus den SVG-Quellen.

assets/hicolor/scalable/apps/drivedeck.svg  ist das Hauptbild (ab 48 px).
assets/icon-sources/drivedeck-<n>.svg       sind eigene Fassungen für 16, 22, 24 und 32 px, auf dem Pixelraster
                                            gezeichnet, damit die Kanten scharf bleiben.

Ergebnis : assets/hicolor/<Größe>x<Größe>/apps/drivedeck.png  (install.sh kopiert assets/hicolor nach
~/.local/share/icons/hicolor). Die SVGs kommen ohne Text und Filter aus, weil Qt diese nicht zeichnet.

    python3 assets/make_icons.py
"""
import os
import sys

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QGuiApplication, QImage, QPainter
from PyQt6.QtSvg import QSvgRenderer

GROESSEN = (16, 22, 24, 32, 48, 64, 128, 256, 512)

hier = os.path.dirname(os.path.abspath(__file__))
app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
haupt = os.path.join(hier, "hicolor", "scalable", "apps", "drivedeck.svg")

for g in GROESSEN:
    klein = os.path.join(hier, "icon-sources", "drivedeck-%d.svg" % g)
    quelle = klein if os.path.isfile(klein) else haupt
    zeichner = QSvgRenderer(quelle)
    if not zeichner.isValid():
        sys.exit("source missing or not a valid SVG: " + quelle)
    bild = QImage(g, g, QImage.Format.Format_ARGB32_Premultiplied)
    bild.fill(0)
    p = QPainter(bild)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    zeichner.render(p, QRectF(0, 0, g, g))
    p.end()
    ordner = os.path.join(hier, "hicolor", "%dx%d" % (g, g), "apps")
    os.makedirs(ordner, exist_ok=True)
    if not bild.save(os.path.join(ordner, "drivedeck.png")):
        sys.exit("could not save the icon: %d px" % g)
    print("  %3d x %3d" % (g, g))

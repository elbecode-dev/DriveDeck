#!/usr/bin/env python3
# DriveDeck — a community fork of Fenestra “This PC” (https://github.com/naykkalak/fenestra-ce-pc)
# Original Copyright (C) 2026 naykkalak
# Modifications, Btrfs/NVMe fixes and the DriveDeck features Copyright (C) 2026 Christian
# SPDX-License-Identifier: GPL-3.0-or-later
"""DriveDeck (Plasma/QML) - folders, drives, network locations, printers and devices; follows the Plasma colours."""

import time
_T_START = time.perf_counter()   # Startzeit-Messung (DRIVEDECK_PROFILE=1) : Bezugspunkt ganz vorn, vor allen weiteren Imports

import configparser
import ctypes
import datetime
import fcntl
import gc
import hashlib
import ipaddress
import functools
import json
import re
import shlex
import shutil
import signal
import socket
import struct
import os
import subprocess
import sys
import tempfile
import threading
from typing import Any, cast
from collections import deque
from functools import lru_cache

# Speicherverwaltung der glibc : höchstens zwei Vorratsbereiche statt eines je Thread, und freie große Blöcke gehen sofort ans System
# zurück. Sonst hält das Programm nach dem Start rund 25 MB fest, die niemand mehr benutzt. Ohne glibc wirkungslos.
try:
    for _schluessel, _wert in ((-8, 2), (-1, 128 * 1024), (-3, 64 * 1024)):   # M_ARENA_MAX, M_TRIM_THRESHOLD, M_MMAP_THRESHOLD
        ctypes.CDLL("libc.so.6").mallopt(_schluessel, _wert)
except (OSError, AttributeError):
    pass

os.environ["QT_QUICK_CONTROLS_STYLE"] = "org.kde.desktop"
# Manche Symbolthemen (z. B. Vivid-Dark-Icons) enthalten SVGs mit fehlenden Farbverläufen : Qt meldet das bei jedem
# Start im Terminal (« qt.svg: Could not resolve property … »), zeichnet das Icon aber trotzdem. Diese eine Meldung
# wird ausgeblendet ; eigene QT_LOGGING_RULES des Benutzers bleiben erhalten und haben Vorrang (stehen weiter hinten).
os.environ["QT_LOGGING_RULES"] = ";".join(r for r in ("qt.svg.warning=false", os.environ.get("QT_LOGGING_RULES", "")) if r)
# Bytecode-Cache der Oberfläche (siehe qml_datei) : Qt prüft beim Laden die Prüfsummen aller benutzten QML-Typen. Die Typen
# des Plasma-Stils (org.kde.desktop) passen nicht zur V4-Version der installierten Qt-Bibliotheken und werden bei jedem
# Start neu übersetzt ; mit zufälliger QHash-Reihenfolge ergibt das jedes Mal andere Prüfsummen, und Qt verwirft dann auch
# den Cache der Oberfläche (etwa jeder zweite Start, ~600 ms). Ein fester Startwert macht die Übersetzung reproduzierbar.
# Nur für den Start von Qt gesetzt (der Wert wird einmal gelesen) und gleich danach wieder entfernt : gestartete Programme
# erben ihn nicht. Ein vom Benutzer gesetzter Wert bleibt unangetastet.
_HASH_SEED_EIGEN = "QT_HASH_SEED" not in os.environ
if _HASH_SEED_EIGEN:
    os.environ["QT_HASH_SEED"] = "0"

from PyQt6.QtCore import QEvent, QFileSystemWatcher, QObject, QSocketNotifier, QTimer, QUrl, pyqtProperty, pyqtSignal, pyqtSlot
# Die Typdateien von PyQt6 6.12.1 verlangen bei pyqtSignal(...) fälschlich das Schlüsselwort « arguments » (zur Laufzeit optional) :
# für pyright als Any behandeln, sonst meldet es jede Signal-Deklaration. Kein Laufzeiteffekt.
pyqtSignal = cast(Any, pyqtSignal)
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPalette, QWindow
from PyQt6.QtQml import QQmlApplicationEngine, QQmlComponent
from PyQt6.QtWidgets import QApplication


# Startzeit-Messung : mit DRIVEDECK_PROFILE=1 erscheint nach dem ersten gezeichneten Bild eine Aufschlüsselung im Terminal
# (je Abschnitt die Dauer und der Zeitpunkt ab Prozessstart). Ohne die Variable kostet sie nur einen Funktionsaufruf je Marke.
_PROFIL = bool(os.environ.get("DRIVEDECK_PROFILE"))
_PROFIL_MARKEN: list[tuple[str, float]] = [("Python imports (standard library)", _T_START)]


def _profil(name: str) -> None:
    """Ende eines Startabschnitts vormerken ; der Name beschreibt den Abschnitt, der hier endet."""
    if _PROFIL:
        _PROFIL_MARKEN.append((name, time.perf_counter()))


def _profil_vorlauf() -> float:
    """Zeit vom Prozessstart (Kernel) bis _T_START : Start des Interpreters und Laden von site ; 10-ms-Auflösung."""
    try:
        with open("/proc/self/stat") as f:
            felder = f.read().rsplit(")", 1)[1].split()
        start = int(felder[19]) / os.sysconf("SC_CLK_TCK")   # Feld 22 : starttime in Ticks seit dem Booten
        jetzt = time.clock_gettime(time.CLOCK_BOOTTIME) - (time.perf_counter() - _T_START)
        return max(0.0, jetzt - start)
    except (OSError, ValueError, IndexError):
        return 0.0


def _profil_ausgeben(titel: str) -> None:
    if not _PROFIL:
        return
    vorlauf = _profil_vorlauf()
    print("[drivedeck] start-up time (%s), ms: section / since process start" % titel)
    print("    %-52s %7.0f %7.0f" % ("interpreter start", vorlauf * 1000, vorlauf * 1000))
    for (name, t), (_, t_vor) in zip(_PROFIL_MARKEN[1:], _PROFIL_MARKEN):
        print("    %-52s %7.0f %7.0f" % (name, (t - t_vor) * 1000, (vorlauf + t - _T_START) * 1000))
    sys.stdout.flush()


_profil("imports (standard library, PyQt6)")
# NumPy (nur für den I/O-Verlauf) wird erst im Hintergrund geladen, siehe numpy_laden : spart ~30 ms beim Start.
# Hier nur nachsehen, ob das Paket da ist (ohne es zu importieren).
np: Any = None
try:
    import importlib.util
    HAS_NUMPY = importlib.util.find_spec("numpy") is not None
except (ImportError, ValueError):   # ValueError : Modul ausdrücklich gesperrt (sys.modules["numpy"] = None)
    HAS_NUMPY = False


def numpy_laden():
    """NumPy beim ersten Bedarf importieren (E/A-Schleife, Hintergrund-Thread) ; None ohne NumPy : kein I/O-Verlauf."""
    global np, HAS_NUMPY
    if np is None and HAS_NUMPY:
        try:
            import numpy
            np = numpy
        except ImportError:
            HAS_NUMPY = False
    return np
try:
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
except ImportError:   # ohne QtNetwork läuft alles, nur ohne Einzelinstanz
    QLocalServer = QLocalSocket = None
try:
    from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkRequest
    from PyQt6.QtQml import QQmlNetworkAccessManagerFactory
except ImportError:
    QNetworkAccessManager = QNetworkRequest = QQmlNetworkAccessManagerFactory = None

# langues : traductions au format gettext (un dossier par langue), l'anglais sert de repli
import gettext
import glob

# Pfade : eigener Namensraum unter ~/.config, ~/.cache und ~/.local/share
APP_ID = "drivedeck"
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
DATA_DIR = os.path.expanduser("~/.local/share/drivedeck")
CONFIG_DIR = os.path.expanduser("~/.config/drivedeck")
CACHE_DIR = os.path.expanduser("~/.cache/drivedeck")


def _erstes_vorhandenes(*pfade):
    return next((p for p in pfade if os.path.isdir(p)), pfade[0])


# Sprachdateien : direkt neben dem Programm (Start aus dem Projektordner, passend zu dessen Texten), sonst installiert
LANG_DIR = _erstes_vorhandenes(os.path.join(SCRIPT_DIR, "locale"), os.path.join(DATA_DIR, "locale"))
LANG_ALIAS = {"pt": "pt_BR", "pt_PT": "pt_BR", "zh": "zh_CN", "zh_SG": "zh_CN",
              "zh_HK": "zh_TW", "zh_MO": "zh_TW"}


def langues_systeme():
    """Langues du système, de la préférée à la suivante, arrêtées à la première variante d'anglais
    (l'anglais est la langue d'origine des textes : rien à traduire)."""
    brut = []
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        valeur = os.environ.get(var, "")
        if valeur:
            brut = [p.split(".")[0].split("@")[0] for p in valeur.split(":")]
            break
    if not brut:
        from PyQt6.QtCore import QLocale
        brut = [l.replace("-", "_") for l in QLocale().uiLanguages()]
    res = []
    for l in brut:
        if not l or l in ("C", "POSIX"):
            continue
        l = LANG_ALIAS.get(l, l)
        if l.split("_")[0] == "en":
            break
        if l not in res:
            res.append(l)
    return res


LANGUES = langues_systeme()
try:
    _TRAD = gettext.translation("drivedeck", LANG_DIR, languages=LANGUES, fallback=True) if LANGUES \
        else gettext.NullTranslations()
except Exception:
    _TRAD = gettext.NullTranslations()


def tr(texte: str) -> str:
    """Texte traduit dans la langue du système ; le texte anglais si la langue n'est pas connue.
    Alle Übersetzungen (auch die neuen Texte des Forks) stehen in locale/<Sprache>/LC_MESSAGES/drivedeck.po."""
    return _TRAD.gettext(texte)


def point_decimal():
    from PyQt6.QtCore import QLocale
    try:
        return QLocale(LANGUES[0]).decimalPoint() if LANGUES else "."
    except Exception:
        return "."


DECIMAL = point_decimal()


def table_traductions(qml):
    """Traductions de tous les textes passés à trad() dans le QML : {texte anglais: texte traduit}."""
    res = {}
    for m in re.finditer(r'trad\("((?:[^"\\]|\\.)*)"', qml):
        res[m.group(1)] = tr(m.group(1))
    return res


# (libellé, type xdg-user-dir, nom de repli, noms d'icônes à essayer)
USER_FOLDERS_SPEC = [
    ("Desktop", "DESKTOP", "Bureau",
     ["user-desktop", "folder-desktop", "folder"]),
    ("Documents", "DOCUMENTS", "Documents",
     ["folder-documents", "folder-text", "folder"]),
    ("Pictures", "PICTURES", "Images",
     ["folder-pictures", "folder-images", "folder"]),
    ("Music", "MUSIC", "Musique",
     ["folder-music", "folder-sound", "folder"]),
    ("Downloads", "DOWNLOAD", "Téléchargements",
     ["folder-downloads", "folder-download", "folder"]),
    ("Videos", "VIDEOS", "Vidéos",
     ["folder-videos", "folder-video", "folder"]),
]

ICON_CACHE_DIR = os.path.expanduser("~/.local/share/icons/drivedeck_cache")


def get_icon_theme_name():
    try:
        config = configparser.ConfigParser(strict=False)
        config.read(os.path.expanduser("~/.config/kdeglobals"))
        if "Icons" in config and "Theme" in config["Icons"]:
            return config["Icons"]["Theme"]
    except Exception:
        pass
    return "breeze"


_XDG_DIRS = {}   # Typ -> Pfad aus xdg-user-dir : ändert sich im Betrieb nicht, also nur einmal fragen


def xdg_user_dirs_lesen():
    """Die Einträge von user-dirs.dirs direkt lesen (dieselbe Datei, die xdg-user-dir auswertet) : sechs Prozesse weniger
    beim Start. Typ (DESKTOP, DOWNLOAD …) -> absoluter Pfad ; leer, wenn die Datei fehlt."""
    basis = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    home = os.path.expanduser("~")
    ergebnis = {}
    try:
        with open(os.path.join(basis, "user-dirs.dirs"), encoding="utf-8") as f:
            for zeile in f:
                m = re.match(r'\s*XDG_(\w+)_DIR\s*=\s*"(.*)"\s*$', zeile)
                if not m:
                    continue
                wert = m.group(2).replace('\\"', '"')
                if wert.startswith("$HOME"):
                    wert = home + wert[5:]
                elif not wert.startswith("/"):   # die Spezifikation erlaubt nur $HOME/… oder absolute Pfade
                    continue
                ergebnis[m.group(1)] = wert.rstrip("/") or "/"
    except (OSError, UnicodeDecodeError):
        pass
    return ergebnis


def get_xdg_user_dir(xdg_type, fallback_name):
    try:
        out = _XDG_DIRS.get(xdg_type)
        if out is None and not _XDG_DIRS.get("_gelesen"):
            _XDG_DIRS.update(xdg_user_dirs_lesen(), _gelesen="1")
            out = _XDG_DIRS.get(xdg_type)
        if out is None:
            out = subprocess.check_output(
                ["xdg-user-dir", xdg_type], stderr=subprocess.DEVNULL,
                text=True, timeout=3,
            ).strip()
            _XDG_DIRS[xdg_type] = out
        if out and os.path.isdir(out):
            return out
    except Exception:
        pass
    candidate = os.path.join(os.path.expanduser("~"), fallback_name)
    return candidate if os.path.isdir(candidate) else None


def list_user_folders():
    folders = []
    for label, xdg_type, fallback_name, icon_names in USER_FOLDERS_SPEC:
        path = get_xdg_user_dir(xdg_type, fallback_name)
        if not path:
            continue
        icon = next((n for n in icon_names if symbol_vorhanden(n)), "folder")
        folders.append({"label": tr(label), "path": path, "icon": icon})
    return folders


IGNORED_FSTYPES = {
    "tmpfs", "devtmpfs", "proc", "sysfs", "cgroup", "cgroup2",
    "efivarfs", "pstore", "securityfs", "debugfs", "tracefs",
    "configfs", "fusectl", "squashfs", "overlay", "autofs",
    "mqueue", "devpts", "binfmt_misc", "hugetlbfs", "bpf",
}
IGNORED_MOUNT_PREFIXES = (
    "/run/user", "/run/lock", "/run/credentials", "/run/systemd",
    "/sys", "/proc", "/dev", "/snap", "/boot", "/tmp",
)
# Pour les disques locaux, /var (sous-volumes Btrfs, conteneurs, Flatpak…) est ignoré en plus
DISK_IGNORED_PREFIXES = IGNORED_MOUNT_PREFIXES + ("/var",)


def ignore_mount(mountpoint, prefixes=IGNORED_MOUNT_PREFIXES):
    """True si le point de montage est (ou se trouve sous) un dossier système à ne pas afficher.
    Comparaison par dossier entier : « /bootdisk » n'est pas ignoré à cause de « /boot »."""
    return any(mountpoint == p or mountpoint.startswith(p + "/") for p in prefixes)


def taille(n_bytes):
    """Capacité lisible : Go avec une décimale sous 1 To, puis To avec trois chiffres significatifs."""
    g = n_bytes / (1024 ** 3)
    if round(g, 1) < 1024:
        return f"{g:.1f} {tr('GB')}".replace(".", DECIMAL)
    t = g / 1024
    dec = 2 if t < 10 else (1 if t < 100 else 0)
    return f"{t:.{dec}f} {tr('TB')}".replace(".", DECIMAL)


def nom_emplacement(loc):
    """Nom affiché d'un emplacement réseau : celui choisi par l'utilisateur, sinon « partage sur serveur »
    dans la langue du système (langueReseau)."""
    nom = (loc.get("name") or "").strip()
    if not nom or nom == "%s sur %s" % (loc["share"], loc["host"]):
        return tr("{share} on {host}").format(share=loc["share"], host=loc["host"])
    return nom


def get_base_disk_device(device):
    """Ganze Platte zu einem Gerät (/dev/sdb1 -> /dev/sdb). Zuerst über sysfs (auch vda, xvda, hda, md, dm/LUKS/LVM),
    nur ohne sysfs-Eintrag über die Namensmuster."""
    base = os.path.basename(device)
    name = os.path.basename(os.path.realpath(device))
    if os.path.isdir("/sys/class/block/" + name):
        return "/dev/" + basis_platte(name)
    m = re.match(r"^(sd[a-z]+|vd[a-z]+|xvd[a-z]+|hd[a-z]+|nvme\d+n\d+|mmcblk\d+)", base)
    return "/dev/" + m.group(1) if m else device


NOM_LIMITES = {"ntfs": 128, "vfat": 11, "exfat": 15, "ext2": 16, "ext3": 16, "ext4": 16, "btrfs": 255, "xfs": 12}   # Bytes


def platte_in_gebrauch(base):
    """Was auf einer ganzen Platte noch benutzt wird : ([(Gerät, Einhängepunkt)…], [offene LUKS-Container…]), auch in
    verschlüsselten Bereichen und LVM. None, wenn lsblk nichts sagt : dann gilt die Platte nicht als frei."""
    for spalte in ("MOUNTPOINTS", "MOUNTPOINT"):   # MOUNTPOINTS : util-linux 2.37 et plus récent
        try:
            r = subprocess.run(["lsblk", "-J", "-o", "PATH,TYPE," + spalte, base], capture_output=True, text=True, timeout=5)
            baum = json.loads(r.stdout)["blockdevices"] if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            baum = None
        if baum:
            break
    else:
        return None
    belegt, container = [], []

    def gehen(knoten, eltern):
        punkte = knoten.get("mountpoints") or [knoten.get("mountpoint")]
        belegt.extend((knoten.get("path") or "", p) for p in punkte if p)
        if knoten.get("type") == "crypt" and eltern:
            container.append(eltern)
        for kind in knoten.get("children") or []:
            gehen(kind, knoten.get("path") or "")
    for knoten in baum:
        gehen(knoten, "")
    return belegt, container


def _vrai(valeur):
    return str(valeur).strip().lower() in ("1", "true")


def _lsblk_json():
    """Sortie JSON de lsblk (un seul appel, TRAN et RM compris), ou None."""
    for colonne in ("MOUNTPOINTS", "MOUNTPOINT"):   # MOUNTPOINTS : util-linux 2.37 et plus récent
        try:
            out = subprocess.check_output(
                ["lsblk", "-J", "-b",
                 "-o", "NAME,PATH," + colonne + ",FSTYPE,SIZE,TYPE,LABEL,TRAN,RM"],
                stderr=subprocess.DEVNULL, text=True, timeout=5,
            )
            return json.loads(out)
        except Exception:
            continue
    return None


# Dateisysteme normaler Datenträger (Swap, LUKS, LVM, RAID usw. gehören nicht dazu)
DATA_FSTYPES = {"ext2", "ext3", "ext4", "btrfs", "xfs", "ntfs", "ntfs3", "exfat", "vfat", "f2fs", "jfs",
                "reiserfs", "udf", "hfsplus"}
PETITE_PARTITION = 1024 ** 3   # kleinere feste Partitionen (EFI, Recovery …) werden nicht angeboten


def partitions_non_montees(data):
    """[(label, périphérique, système de fichiers, taille, amovible, USB)] : volumes de données non montés,
    pour les proposer comme dans l'Explorateur Windows (clic = montage avec udisks)."""
    res = []

    def walk(devices, tran="", rm=False):
        for dev in devices:
            tran_dev = (dev.get("tran") or tran or "").lower()
            rm_dev = _vrai(dev["rm"]) if dev.get("rm") is not None else rm
            children = dev.get("children") or []
            if children:
                walk(children, tran_dev, rm_dev)
            path = dev.get("path") or (f"/dev/{dev['name']}" if dev.get("name") else "")
            fstype = (dev.get("fstype") or "").lower()
            if dev.get("type") not in ("part", "disk") or fstype not in DATA_FSTYPES \
                    or not path.startswith("/dev/"):
                continue
            if [m for m in (dev.get("mountpoints") or [dev.get("mountpoint")]) if m]:
                continue   # déjà monté (même sur un dossier système ignoré)
            try:
                taille_oct = int(dev.get("size") or 0)
            except (TypeError, ValueError):
                taille_oct = 0
            if taille_oct <= 0 or (not rm_dev and taille_oct < PETITE_PARTITION):
                continue
            res.append((dev.get("label") or "", path, fstype, taille_oct, rm_dev, tran_dev == "usb"))

    walk(data.get("blockdevices") or [])
    return res


def list_real_disks_lsblk(data=None):
    """[(label, point de montage, périphérique, usage, système de fichiers, amovible, USB)].
    Un seul appel à lsblk (TRAN et RM compris), sans lecture de /sys ni appel par disque."""
    if data is None:
        data = _lsblk_json()
    if data is None:
        return []

    disks = []
    seen = set()

    def walk(devices, tran="", rm=False):
        for dev in devices:
            tran_dev = (dev.get("tran") or tran or "").lower()
            rm_dev = _vrai(dev["rm"]) if dev.get("rm") is not None else rm
            children = dev.get("children") or []
            if children:
                walk(children, tran_dev, rm_dev)

            path = dev.get("path") or (
                f"/dev/{dev['name']}" if dev.get("name") else None)
            if not path or not path.startswith("/dev/"):
                continue

            # Un périphérique peut avoir plusieurs points de montage (sous-volumes Btrfs…) :
            # « / » s'il y en a un, sinon le premier qui n'est pas un dossier système.
            mps = [m for m in (dev.get("mountpoints") or [dev.get("mountpoint")])
                   if m and m != "[SWAP]"]
            if "/" in mps:
                mountpoint = "/"
            else:
                mountpoint = next((m for m in mps if not ignore_mount(m, DISK_IGNORED_PREFIXES)), None)
            if not mountpoint or mountpoint in seen:
                continue

            fstype = dev.get("fstype") or ""
            if fstype in IGNORED_FSTYPES:
                continue

            try:
                usage = shutil.disk_usage(mountpoint)
            except (PermissionError, FileNotFoundError, OSError):
                continue

            if usage.total == 0:
                continue

            seen.add(mountpoint)
            disks.append((dev.get("label") or "", mountpoint, path, usage, fstype,
                          rm_dev, tran_dev == "usb"))

    walk(data.get("blockdevices") or [])
    return disks


_ICONE_THEME = {}   # nom d'icône -> présent dans le thème ? (le thème ne change pas pendant l'exécution)


_ENDE = threading.Event()   # gesetzt, sobald das Programm endet : alle Hintergrund-Schleifen hören dann auf


def symbol_vorhanden(n):
    """Gibt es das Symbol im Thema ? QIcon gehört dem GUI-Thread : Hintergrund-Threads lesen nur den Cache (Symbolnamen
    werden beim Start vorgewärmt, siehe symbole_vorwaermen). Ein Qt-Aufruf aus einem Thread, während QApplication
    abgebaut wird, bricht das Programm beim Beenden ab."""
    if n not in _ICONE_THEME:
        if threading.current_thread() is not threading.main_thread():
            return False
        _ICONE_THEME[n] = QIcon.hasThemeIcon(n)
    return _ICONE_THEME[n]


def disk_icon(names):
    for n in names:
        manual = os.path.join(ICON_CACHE_DIR, f"{n}.png")
        if os.path.isfile(manual):
            return "file://" + manual
    for n in names:
        if symbol_vorhanden(n):
            return n
    return names[-1]


@functools.lru_cache(maxsize=256)
def _grosses_symbol(thema, name, wurzeln):
    """Datei der großen, farbigen Fassung (64, 96, 48 px) eines Ordnersymbols im Thema oder seinen Vorfahren, sonst "".
    Kleine Fassungen sind oft nur Umrisse ; aus der Datei rechnet Qt das große Bild scharf auf jede Größe."""
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", name) or not re.fullmatch(r"[^/\\0]+", thema or ""):
        return ""
    offen, gesehen = [thema], set()
    while offen:
        t = offen.pop(0)
        if t in gesehen or t in ("hicolor", ""):
            continue
        gesehen.add(t)
        for w in wurzeln:
            basis = os.path.join(w, t)
            if not os.path.isdir(basis):
                continue
            for g in ("64", "96", "48"):
                for unter in ("places/" + g, g + "x" + g + "/places", g + "/places", "scalable/places"):
                    p = os.path.join(basis, unter, name + ".svg")
                    if os.path.isfile(p):
                        # Symbole, die KDE nach dem Farbschema einfärbt, müssen über den Namen laufen
                        return "" if "ColorScheme-" in (_lire_texte(p) or "ColorScheme-") else QUrl.fromLocalFile(p).toString()
            m = re.search(r"^Inherits=(.*)$", _lire_texte(os.path.join(basis, "index.theme")) or "", re.M)
            if m:
                offen += [x.strip() for x in m.group(1).split(",")]
    return ""


def symbole_vorwaermen():
    """Alle Symbolnamen des Programms einmal im GUI-Thread nachschlagen (vor dem Start der Hintergrund-Threads)."""
    namen = ["drive-optical", "media-optical-dvd", "media-optical", "drive-removable-media", "drive-harddisk-root",
             "drive-harddisk", "folder-network", "network-server", "network-workgroup", "folder-remote", "printer",
             "scanner", "document-scan", "cpu", "computer", "video-card", "video-display", "audio-card",
             "audio-speakers", "preferences-system", "memory", "network-wired"]
    namen += [t[3] for t in _PERIPH_TYPES]
    namen += [n for spec in USER_FOLDERS_SPEC for n in spec[3]]
    for n in namen:
        symbol_vorhanden(n)


def disque_present(path):
    """True si un disque est dans le lecteur optique (propriété udev ID_CDROM_MEDIA)."""
    try:
        out = subprocess.check_output(
            ["udevadm", "info", "--query=property", "--name=" + path],
            stderr=subprocess.DEVNULL, text=True, timeout=5)
        return any(l.strip() == "ID_CDROM_MEDIA=1" for l in out.splitlines())
    except Exception:
        return False


def lecteurs_optiques_sans_montage():
    """Lecteurs CD/DVD non montés (vides, ou avec un disque pas encore monté), pour les afficher quand même.
    Les lecteurs montés sont déjà dans la liste des disques."""   # lecteurOptique
    try:
        out = subprocess.check_output(
            ["lsblk", "-J", "-o", "NAME,PATH,TYPE,MOUNTPOINT,FSTYPE,LABEL"],
            stderr=subprocess.DEVNULL, text=True, timeout=5)
        data = json.loads(out)
    except Exception:
        return []
    res = []
    for dev in data.get("blockdevices", []):
        if dev.get("type") != "rom" or dev.get("mountpoint"):
            continue
        path = dev.get("path") or ("/dev/" + (dev.get("name") or ""))
        if not path.startswith("/dev/"):
            continue
        present = disque_present(path) or bool(dev.get("fstype"))
        nom = dev.get("label") if (present and dev.get("label")) else tr("CD/DVD Drive")
        res.append({
            "rawLabel": nom, "label": nom, "mountpoint": "optical:" + path, "device": path,
            "fstype": dev.get("fstype") or "", "total": 0, "used": 0, "free": 0,
            "icon": disk_icon(["drive-optical", "media-optical-dvd", "media-optical"]),
            "isKey": False, "isUsb": False, "isOptical": True,
            "freeText": tr("Available") if present else tr("No disc"),
            "health": "", "healthText": "",
        })
    return res


# santeDisque : état SMART surveillé par udisks2, lisible sans droits administrateur.
# Résultat : "" (bon ou inconnu), "warn" (signes d'usure), "fail" (disque défaillant).
# Pour essayer l'affichage : DRIVEDECK_SANTE_TEST=warn ou fail force l'état du disque système.
_SANTE = {}   # nom du périphérique (sda2, nvme0n1p2…) -> (instant de la lecture, état, _diskseq)
_UDISKS = "org.freedesktop.UDisks2"


def _diskseq(name):
    """Laufende Nummer, die der Kernel (ab 5.15) jeder angeschlossenen Platte gibt ; "" ohne. Zwischenspeicher, die am
    Gerätenamen hängen, erkennen daran ein anderes Laufwerk unter demselben Namen."""
    try:
        with open("/sys/class/block/%s/diskseq" % os.path.basename(get_base_disk_device("/dev/" + name))) as f:
            return f.read().strip()
    except OSError:
        return ""


def _udisks_prop(objet, interface, nom):
    try:
        r = subprocess.run(["busctl", "--system", "--json=short", "get-property", _UDISKS, objet, interface, nom],
                           capture_output=True, text=True, timeout=3)
        return json.loads(r.stdout).get("data") if r.returncode == 0 else None
    except Exception:
        return None


def _udisks_alle(objet, interface):
    """Alle Eigenschaften einer udisks2-Schnittstelle als {Name: Wert} ; {} wenn es sie nicht gibt."""
    try:
        r = subprocess.run(["busctl", "--system", "--json=short", "call", _UDISKS, objet, "org.freedesktop.DBus.Properties",
                            "GetAll", "s", interface], capture_output=True, text=True, timeout=4)
        if r.returncode != 0:
            return {}
        return {k: v.get("data") for k, v in json.loads(r.stdout)["data"][0].items()}
    except Exception:
        return {}


def _udisks_laufwerk(name):
    """Drive-Objekt von udisks2 zu einem Blockgerät (« nvme0n1p4 ») ; "" ohne. udisks2 verliert bei NVMe manchmal die
    Verknüpfung Partition -> Platte (« Drive » ist dann « / »), obwohl es die Platte mit ihren SMART-Werten kennt : dann
    wird sie über Seriennummer und Modell gesucht. Nur ein eindeutiger Treffer zählt."""
    d = _udisks_prop("/org/freedesktop/UDisks2/block_devices/" + name, _UDISKS + ".Block", "Drive")
    if d != "/":
        return d or ""
    try:
        platte = os.path.basename(get_base_disk_device("/dev/" + name))
        r = subprocess.run(["lsblk", "-dnJ", "-o", "SERIAL,MODEL", "/dev/" + platte], capture_output=True, text=True, timeout=3)
        geraet = json.loads(r.stdout)["blockdevices"][0]
        kennung = tuple(" ".join((geraet.get(k) or "").split()) for k in ("serial", "model"))
        if not all(kennung):   # zram, loop, LUKS … : keine echte Platte
            return ""
        r = subprocess.run(["busctl", "--system", "--json=short", "call", _UDISKS, "/org/freedesktop/UDisks2",
                            "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"], capture_output=True, text=True, timeout=4)
        treffer = []
        for pfad, teile in json.loads(r.stdout)["data"][0].items():
            p = teile.get(_UDISKS + ".Drive") or {}
            if p and tuple(" ".join(str((p.get(k) or {}).get("data") or "").split()) for k in ("Serial", "Model")) == kennung:
                treffer.append(pfad)
        return treffer[0] if len(treffer) == 1 else ""
    except Exception:
        return ""


def _udisks_smart_attribute(objet, interface):
    """Rohdaten von SmartGetAttributes (ohne Root : udisks2 liest sie selbst) ; None bei Fehler."""
    try:
        r = subprocess.run(["busctl", "--system", "--json=short", "call", _UDISKS, objet, interface,
                            "SmartGetAttributes", "a{sv}", "0"], capture_output=True, text=True, timeout=6)
        return json.loads(r.stdout)["data"][0] if r.returncode == 0 else None
    except Exception:
        return None


def _kelvin_c(k):
    try:
        return int(round(float(k) - 273.15)) if float(k) > 0 else None
    except (TypeError, ValueError):
        return None


_SMART_CACHE: dict[str, tuple[float, dict | None]] = {}   # Drive-Objekt -> (Zeit, Ergebnis)
# Platte -> (monotonic, smartctl-Bericht, Kennzahlen, _diskseq) : 60 s ohne neues pkexec
_SMART_BERICHT: dict[str, tuple[float, str, dict | None, str]] = {}
_SMART_SPERRE = threading.Lock()


def smart_udisks(device):
    """SMART-Kennzahlen eines internen NVMe- oder SATA-Laufwerks über udisks2 (D-Bus), ohne pkexec/Passwort.
    {kind, state, reasons, lifeUsed, spare, spareThresh, hours, cycles, unsafe, written, read, mediaErrors,
    reallocated, pending, uncorrectable, temp, selftest} (fehlende Werte None) oder None, wenn udisks2 für dieses
    Gerät keine SMART-Daten hat (z. B. Platte im USB-Gehäuse : dann bleibt smartctl der Weg). 60 s zwischengespeichert."""
    drive = ""
    for kandidat in (device, get_base_disk_device(device)):
        name = os.path.basename(os.path.realpath(kandidat or ""))
        if not re.fullmatch(r"[A-Za-z0-9_]+", name):
            continue
        drive = _udisks_laufwerk(name)
        if drive:
            break
    if not drive:
        return None
    with _SMART_SPERRE:
        memo = _SMART_CACHE.get(drive)
    if memo and time.time() - memo[0] < 60:
        return memo[1]
    res = {"kind": "", "state": "", "reasons": [], "lifeUsed": None, "spare": None, "spareThresh": None, "hours": None,
           "cycles": None, "unsafe": None, "written": None, "read": None, "mediaErrors": None, "reallocated": None,
           "pending": None, "uncorrectable": None, "temp": None, "selftest": ""}
    gruende = []
    nv = _udisks_alle(drive, _UDISKS + ".NVMe.Controller")
    ata = {} if nv else _udisks_alle(drive, _UDISKS + ".Drive.Ata")
    if nv and nv.get("SmartUpdated"):
        a = {k: (v or {}).get("data") for k, v in (_udisks_smart_attribute(drive, _UDISKS + ".NVMe.Controller") or {}).items()}
        res.update({"kind": "nvme", "lifeUsed": a.get("percent_used"), "spare": a.get("avail_spare"),
                    "spareThresh": a.get("spare_thresh"), "hours": nv.get("SmartPowerOnHours"),
                    "cycles": a.get("power_cycles"), "unsafe": a.get("unsafe_shutdowns"),
                    "written": a.get("total_data_written"), "read": a.get("total_data_read"),
                    "mediaErrors": a.get("media_errors"), "temp": _kelvin_c(nv.get("SmartTemperature")),
                    "selftest": nv.get("SmartSelftestStatus") or ""})
        warnungen = nv.get("SmartCriticalWarning") or []
        if set(warnungen) - {"temperature"}:
            gruende.append("fail:critical")
        if "temperature" in warnungen:
            gruende.append("warn:temp")
        if isinstance(res["spare"], int) and isinstance(res["spareThresh"], int) and res["spare"] < res["spareThresh"]:
            gruende.append("fail:spare")
        if isinstance(res["mediaErrors"], int) and res["mediaErrors"] > 0:
            gruende.append("warn:media")
    elif ata.get("SmartSupported") and ata.get("SmartEnabled") and ata.get("SmartUpdated"):
        # a(ysqiiixia{sv}) : Nummer, Name, Flags, Wert, Schlechtester, Schwelle, Klartext, Einheit (1 = Anzahl, 3 = Sektoren)
        liste = _udisks_smart_attribute(drive, _UDISKS + ".Drive.Ata") or []
        attr = {x[0]: x for x in liste if isinstance(x, list) and len(x) >= 8}

        def anzahl(num):
            x = attr.get(num)
            return x[6] if x and x[7] in (1, 3) and isinstance(x[6], int) and x[6] >= 0 else None
        sek = ata.get("SmartPowerOnSeconds") or 0
        res.update({"kind": "ata", "hours": sek // 3600 if sek else None, "cycles": anzahl(12),
                    "reallocated": anzahl(5), "pending": anzahl(197), "uncorrectable": anzahl(198),
                    "temp": _kelvin_c(ata.get("SmartTemperature")), "selftest": ata.get("SmartSelftestStatus") or ""})
        for num in (231, 232, 233, 202):   # SSD-Restlebensdauer : das erste vorhandene Attribut
            x = attr.get(num)
            if x and isinstance(x[3], int) and 0 <= x[3] <= 100:
                res["lifeUsed"] = 100 - x[3]
                break
        if ata.get("SmartFailing"):
            gruende.append("fail:critical")
        if any((res[k] or 0) > 0 for k in ("reallocated", "pending", "uncorrectable")) or (ata.get("SmartNumBadSectors") or 0) > 0 \
                or (ata.get("SmartNumAttributesFailing") or 0) > 0:
            gruende.append("warn:sectors")
        if (res["temp"] or 0) >= 60:
            gruende.append("warn:temp")
    else:
        res = None
    if res is not None:
        if isinstance(res["lifeUsed"], int) and res["lifeUsed"] >= 90:
            gruende.append("warn:life")
        if res["selftest"] not in ("", "success", "inprogress", "aborted", "interrupted"):
            gruende.append("warn:test")
        res["reasons"] = gruende
        res["state"] = "fail" if any(g.startswith("fail") for g in gruende) else ("warn" if gruende else "good")
    with _SMART_SPERRE:
        _SMART_CACHE[drive] = (time.time(), res) if res is not None else (time.time() - 50, res)   # kein Ergebnis : nach 10 s erneut
    return res


def disk_health(device, mountpoint=""):
    """Zustand für Karte und Benachrichtigung : dieselbe Bewertung wie im Inspector (smart_udisks, sonst der letzte
    smartctl-Bericht), damit beide nie Verschiedenes sagen."""
    test = os.environ.get("DRIVEDECK_SANTE_TEST", "")
    if mountpoint == "/" and test in ("warn", "fail"):
        return test
    nom = os.path.basename(os.path.realpath(device))
    if not re.match(r"^[A-Za-z0-9_]+$", nom):
        return ""
    lu = _SANTE.get(nom)
    seq = _diskseq(nom)
    if lu and lu[2] == seq and time.time() - lu[0] < 300:   # relu toutes les 5 minutes au plus (udisks2 ne l'actualise pas plus souvent)
        return lu[1]
    werte = smart_udisks(device)
    etat = _smart_etat(werte) if werte is not None else _sante_simple(nom)
    if not etat and werte is None:   # USB-Gehäuse : udisks2 weiß nichts, aber vielleicht ein smartctl-Bericht dieser Sitzung
        with _SMART_SPERRE:
            bericht = _SMART_BERICHT.get(get_base_disk_device(device))
        etat = _smart_etat(bericht[2]) if bericht and bericht[3] == seq else ""
    _SANTE[nom] = (time.time(), etat, seq)
    return etat


def _smart_etat(werte):
    """« good » und unbekannt -> "" (die Karte zeigt nur Warnungen)."""
    etat = (werte or {}).get("state") or ""
    return etat if etat in ("warn", "fail") else ""


def _sante_simple(nom):
    """Einzelne udisks2-Eigenschaften, wenn es keine vollständigen SMART-Kennzahlen gibt."""
    drive = _udisks_laufwerk(nom)
    if not drive:
        return ""
    etat = ""
    ata = _UDISKS + ".Drive.Ata"
    if _udisks_prop(drive, ata, "SmartSupported") and _udisks_prop(drive, ata, "SmartEnabled"):
        if _udisks_prop(drive, ata, "SmartFailing"):
            etat = "fail"
        elif (_udisks_prop(drive, ata, "SmartNumBadSectors") or 0) > 0 \
                or (_udisks_prop(drive, ata, "SmartNumAttributesFailing") or 0) > 0:
            etat = "warn"
    else:
        alertes = _udisks_prop(drive, _UDISKS + ".NVMe.Controller", "SmartCriticalWarning")
        if isinstance(alertes, list) and alertes:
            etat = "warn" if set(alertes) <= {"temperature"} else "fail"
    return etat


HEALTH_TEXT = {"warn": "Signs of wear – see Properties", "fail": "Disk failing – back up your files"}


DISQUES_INTERVALLE = 10   # Sekunden zwischen zwei vollständigen Lesevorgängen (Füllstand)


def etat_montages():
    """Empreinte de /proc/self/mountinfo et /proc/partitions : change dès qu'un volume apparaît, disparaît
    ou est monté/démonté. None si illisible (on retombe alors sur une lecture régulière)."""
    try:
        with open("/proc/self/mountinfo", "rb") as f:
            a = f.read()
        with open("/proc/partitions", "rb") as f:
            b = f.read()
        return hash((a, b))
    except OSError:
        return None


def list_real_disks():
    result = []
    data = _lsblk_json()
    for label, mountpoint, device, usage, fstype, removable, usb in list_real_disks_lsblk(data):
        raw_label = label   # vide si le volume n'a pas de nom (sert de valeur de départ pour « Renommer »)
        optical = device.startswith("/dev/sr")
        if not label:   # disqueAmovible
            label = tr("Removable Disk") if (removable and not optical) else tr("Local Disk")
        if usb and not removable and not optical:
            label = "USB-" + label
        if optical:
            icon = disk_icon(["drive-optical", "media-optical-dvd", "media-optical"])
        elif removable:
            icon = disk_icon(["drive-removable-media"])
        elif mountpoint == "/":
            icon = disk_icon(["drive-harddisk-root", "drive-harddisk"])
        else:
            icon = disk_icon(["drive-harddisk"])
        result.append({
            "rawLabel": raw_label,
            "label": label, "mountpoint": mountpoint, "device": device,
            "fstype": fstype, "total": usage.total, "used": usage.used,
            "free": usage.free, "icon": icon, "isKey": removable,
            "isUsb": (removable or usb) and not optical,
            "isOptical": optical,
            "freeText": tr("{free} free of {total}").format(free=taille(usage.free), total=taille(usage.total)),
            "freeShort": tr("{free} free").format(free=taille(usage.free)),   # neben der Warn-Pille (die Pille zeigt den Füllstand)
            "health": "" if optical else disk_health(device, mountpoint),
        })
        result[-1]["healthText"] = tr(HEALTH_TEXT[result[-1]["health"]]) if result[-1]["health"] else ""

    for label, device, fstype, taille_oct, removable, usb in (partitions_non_montees(data) if data else []):
        raw_label = label
        if not label:
            label = tr("Removable Disk") if removable else tr("Local Disk")
        if usb and not removable:
            label = "USB-" + label
        result.append({
            "rawLabel": raw_label, "label": label, "mountpoint": "unmounted:" + device, "device": device,
            "fstype": fstype, "total": taille_oct, "used": 0, "free": taille_oct,
            "icon": disk_icon(["drive-removable-media"] if removable else ["drive-harddisk"]),
            "isKey": removable, "isUsb": removable or usb, "isOptical": False, "isUnmounted": True,
            "freeText": tr("Not mounted") + " · " + taille(taille_oct),
            "health": "", "healthText": "",
        })

    def sort_key(d):
        if d["mountpoint"] == "/":
            return 0
        if d.get("isUnmounted"):
            return 3
        if d.get("isOptical"):
            return 1.5
        return 2 if d["isUsb"] else 1

    result.extend(lecteurs_optiques_sans_montage())
    result.sort(key=sort_key)
    return result


NETWORK_FSTYPES = {"cifs", "smb3", "smbfs", "nfs", "nfs4", "9p"}
NETWORK_FUSE_TYPES = {"fuse.sshfs", "fuse.davfs", "fuse.davfs2", "fuse.rclone"}


def _unescape_mount_path(path):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), path)


_USAGE_SPERRE = threading.Lock()
_USAGE_LAEUFT = set()   # Mountpunkte, an denen gerade ein statvfs hängt : kein zweiter Thread darauf


def disk_usage_mit_limit(pfad, sek=4):
    """shutil.disk_usage, aber ein toter NFS/SMB-Mount (statvfs blockiert unbegrenzt) hält den Aufrufer höchstens
    sek Sekunden fest. Hängt der Aufruf noch, wird kein weiterer Thread darauf gestartet (sonst +1 Thread je Zyklus)."""
    with _USAGE_SPERRE:   # Prüfen und Eintragen gemeinsam : sonst starten zwei Threads auf demselben toten Mount
        if pfad in _USAGE_LAEUFT:
            return None
        _USAGE_LAEUFT.add(pfad)
    ergebnis = []

    def arbeit():
        try:
            ergebnis.append(shutil.disk_usage(pfad))
        except OSError:
            ergebnis.append(None)
        finally:
            _USAGE_LAEUFT.discard(pfad)

    t = threading.Thread(target=arbeit, daemon=True)
    t.start()
    t.join(sek)
    return ergebnis[0] if ergebnis else None


# smartctl-Zusatzoptionen für USB-Gehäuse, die SMART nicht von allein durchreichen (SATA via SAT, dann NVMe-Bridges)
SMART_USB_VARIANTEN = (["-d", "sat", "-T", "permissive"], ["-d", "nvme", "-T", "permissive"],
                       ["-d", "sntjmicron", "-T", "permissive"], ["-d", "sntasmedia", "-T", "permissive"],
                       ["-d", "sntrealtek", "-T", "permissive"])
_SMART_FEHLER = ("unsupported field", "mandatory smart command failed", "scsi error", "read device identity failed",
                 "unknown usb bridge", "please specify device type",
                 # NVMe-Bridges antworten auf einen falschen Treiber (z. B. -d sat) mit einem ATA-Platzhalter ohne Daten :
                 # das ist kein Ergebnis, sondern Anlass für den nächsten Treiber
                 "smart support is: unavailable", "device lacks smart capability", "smart support is: unknown")
SMART_ROOT_MARKE = "##SMART-ALL-FAILED##"
# Dieselbe Prüfung wie smart_ok(), aber als Shell-Skript : läuft komplett in EINER pkexec-Sitzung (Argumente : Gerät, Varianten …)
SMART_ROOT_SKRIPT = r"""dev="$1"; shift; first=""
for v in "$@"; do
  out=$(LC_ALL=C timeout 25 smartctl -a $v "$dev" 2>&1); rc=$?
  [ -z "$first" ] && first="$out"
  if [ $((rc & 3)) -eq 0 ] && ! printf '%s' "$out" | grep -qiE '@FEHLER@'; then printf '%s\n' "$out"; exit $rc; fi
done
printf '%s\n' "$first"; echo '@MARKE@'; exit 1""".replace("@FEHLER@", "|".join(_SMART_FEHLER)).replace("@MARKE@", SMART_ROOT_MARKE)


# USB-Hersteller-ID der Bridge -> passender smartctl-Treiber für NVMe hinter USB
_SMART_BRIDGES = {"0bda": ["-d", "sntrealtek"], "152d": ["-d", "sntjmicron", "-T", "permissive"],
                  "174c": ["-d", "sntasmedia", "-T", "permissive"]}


def usb_bridge_hersteller(base):
    """USB-Hersteller-ID (« 0bda » Realtek, « 152d » JMicron, « 174c » ASMedia …) der Bridge vor einer Platte, aus sysfs ;
    leer, wenn keine USB-Platte oder unbekannt."""
    name = os.path.basename(os.path.realpath(base or ""))
    if not re.fullmatch(r"[A-Za-z0-9]+", name):
        return ""
    d = os.path.realpath("/sys/class/block/%s/device" % name)
    while d not in ("/", "") and d.startswith("/sys/"):
        wert = (_lire_texte(os.path.join(d, "idVendor")) or "").strip().lower()
        if wert:
            return wert
        d = os.path.dirname(d)
    return ""


def smart_varianten(usb, base=""):
    """Reihenfolge der smartctl-Versuche. Intern : ohne -d, dann die USB-Treiber. USB : zuerst der zur Bridge passende
    NVMe-Treiber (sysfs : Realtek, JMicron, ASMedia), dann ohne -d (smartctl erkennt viele Bridges über seine eigene
    Datenbank), dann SAT (SATA-Gehäuse), dann die übrigen NVMe-Bridge-Treiber und -d nvme. Eine Platzhalter-Antwort
    (« SMART support is: Unavailable ») zählt nie als Ergebnis (_SMART_FEHLER), sondern führt zum nächsten Treiber."""
    if not usb:
        return [[]] + list(SMART_USB_VARIANTEN)
    reihe = []
    passend = _SMART_BRIDGES.get(usb_bridge_hersteller(base))
    if passend:
        reihe.append(passend)
    reihe += [[], SMART_USB_VARIANTEN[0]]
    for v in list(_SMART_BRIDGES.values()) + [list(SMART_USB_VARIANTEN[1])]:
        if v not in reihe:
            reihe.append(v)
    return reihe


def _smart_zahl(text):
    """Erste Zahl eines smartctl-Werts, Tausendertrenner (« , » « . » Leerzeichen) entfernt : « 7,603,589 [3.89 TB] » -> 7603589."""
    m = re.match(r"\s*([0-9][0-9.,\u00a0' ]*)", text or "")
    if not m:
        return None
    ziffern = re.sub(r"[^0-9]", "", m.group(1).split("[")[0])
    return int(ziffern) if ziffern else None


def smartctl_werte(text):
    """SMART-Kennzahlen aus einem « smartctl -a »-Bericht (LC_ALL=C), im selben Schema wie smart_udisks() : so zeigen Inspector
    und Eigenschaften-Dialog auch Platten im USB-Gehäuse (NVMe hinter snt*-Bridges, SATA über -d sat). None ohne Daten."""
    if not text or not re.search(r"=== START OF SMART DATA SECTION ===|SMART/Health Information", text):
        return None
    res = {"kind": "", "state": "", "reasons": [], "lifeUsed": None, "spare": None, "spareThresh": None, "hours": None,
           "cycles": None, "unsafe": None, "written": None, "read": None, "mediaErrors": None, "reallocated": None,
           "pending": None, "uncorrectable": None, "temp": None, "selftest": "", "source": "smartctl"}
    felder = {}
    for zeile in text.splitlines():
        if ":" in zeile:
            k, _, v = zeile.partition(":")
            felder.setdefault(k.strip().lower(), v.strip())
    gruende = []
    gesamt = felder.get("smart overall-health self-assessment test result", "")
    if "smart/health information (nvme log 0x02" in text.lower() or "percentage used" in felder:
        res["kind"] = "nvme"
        einheit = 512000   # NVMe « Data Units » : je 1000 Sektoren zu 512 Bytes
        res.update({"lifeUsed": _smart_zahl(felder.get("percentage used", "")),
                    "spare": _smart_zahl(felder.get("available spare", "")),
                    "spareThresh": _smart_zahl(felder.get("available spare threshold", "")),
                    "hours": _smart_zahl(felder.get("power on hours", "")),
                    "cycles": _smart_zahl(felder.get("power cycles", "")),
                    "unsafe": _smart_zahl(felder.get("unsafe shutdowns", "")),
                    "mediaErrors": _smart_zahl(felder.get("media and data integrity errors", "")),
                    "temp": _smart_zahl(felder.get("temperature", ""))})
        for k, ziel in (("data units written", "written"), ("data units read", "read")):
            n = _smart_zahl(felder.get(k, ""))
            res[ziel] = n * einheit if n is not None else None
        try:
            warnung = int(felder.get("critical warning", "0x00"), 16)
        except ValueError:
            warnung = 0
        if warnung & ~0x02:   # Bit 1 = Temperatur ; alle anderen sind kritisch
            gruende.append("fail:critical")
        if warnung & 0x02:
            gruende.append("warn:temp")
        if isinstance(res["spare"], int) and isinstance(res["spareThresh"], int) and res["spare"] < res["spareThresh"]:
            gruende.append("fail:spare")
        if (res["mediaErrors"] or 0) > 0:
            gruende.append("warn:media")
    else:
        res["kind"] = "ata"
        attr = {}
        for zeile in text.splitlines():
            m = re.match(r"^\s*(\d{1,3})\s+\S+\s+0x[0-9a-fA-F]+\s+(\d+)\s+\d+\s+\S+\s+\S+\s+\S+\s+\S+\s+(.+)$", zeile)
            if m:
                attr[int(m.group(1))] = (int(m.group(2)), _smart_zahl(m.group(3)))
        roh = lambda n: attr[n][1] if n in attr else None
        res.update({"hours": roh(9), "cycles": roh(12), "reallocated": roh(5), "pending": roh(197),
                    "uncorrectable": roh(198), "temp": roh(194) if roh(194) is not None else roh(190)})
        for n in (231, 232, 233, 202):
            if n in attr and 0 <= attr[n][0] <= 100:
                res["lifeUsed"] = 100 - attr[n][0]
                break
        if any((res[k] or 0) > 0 for k in ("reallocated", "pending", "uncorrectable")):
            gruende.append("warn:sectors")
        if (res["temp"] or 0) >= 60:
            gruende.append("warn:temp")
        if not attr and not gesamt:
            return None
    if "FAILED" in gesamt.upper():
        gruende.append("fail:critical")
    if isinstance(res["lifeUsed"], int) and res["lifeUsed"] >= 90:
        gruende.append("warn:life")
    # jüngster Selbsttest : erst « ohne Fehler » prüfen (sonst passt « error » in « Completed without error »)
    if re.search(r"^# ?1\s+.*completed without error", text, re.I | re.M):
        res["selftest"] = "success"
    elif re.search(r"^# ?1\s+.*\b(?:failed|failure)\b|self-test status:.*\bfail", text, re.I | re.M):
        gruende.append("warn:test")
        res["selftest"] = "failed"
    res["reasons"] = list(dict.fromkeys(gruende))
    res["state"] = "fail" if any(g.startswith("fail") for g in gruende) else ("warn" if gruende else "good")
    return res


def laufwerk_ist_usb(base):
    try:
        return subprocess.run(["lsblk", "-dno", "TRAN", base], capture_output=True, text=True, timeout=5).stdout.strip() == "usb"
    except (OSError, subprocess.SubprocessError):
        return False


_HERSTELLER_OHNE_AUSSAGE = {"", "ata", "nvme", "usb", "generic", "unknown", "scsi"}   # Herstellerfeld des Kernels ohne Marke
_SERIEN_UNBRAUCHBAR = {"unknown", "none", "n/a", "0123456789abcdef", "123456789abcdef"}


def _text_rein(wert):
    """Ein Feld aus lsblk als einzeilige Zeichenkette : ohne Steuerzeichen, ohne doppelte Leerzeichen."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(wert or ""))).strip()


def seriennummer_brauchbar(wert):
    """Seriennummer, wenn sie etwas aussagt : viele billige Sticks melden 0000… oder bei jedem Gerät dieselbe Folge."""
    s = _text_rein(wert)
    if len(s) < 4 or len(set(s.replace(" ", ""))) < 2 or s.lower() in _SERIEN_UNBRAUCHBAR:
        return ""
    return s


def laufwerksart(name, tran, rota, rm):
    """Bauart als Kurzcode : nvme, ssd, hdd, usb-ssd, usb-hdd, usb-stick, sd, emmc ; "" wenn unklar (z. B. virtuelle Platten)."""
    tran = (tran or "").lower()
    if name.startswith("mmcblk"):
        return {"SD": "sd", "MMC": "emmc"}.get(_lese("/sys/block/%s/device/type" % name).upper(), "")
    if tran == "nvme" or (not tran and name.startswith("nvme")):
        return "nvme"
    if tran == "usb":
        return "usb-hdd" if _vrai(rota) else ("usb-stick" if _vrai(rm) else "usb-ssd")
    if tran in ("sata", "ata", "sas"):
        return "hdd" if _vrai(rota) else "ssd"
    return ""


def laufwerk_aus_lsblk(name, e):
    """{model, firmware, serial, kind} aus einem lsblk-Eintrag der ganzen Platte ; fehlende Werte "" ; None ohne jede Angabe.
    Das Modell steht so da, wie die Platte es meldet : eine Marke wird nicht geraten. Nur bei USB-Geräten kommt der gemeldete
    Hersteller davor (Stick, Gehäuse), wenn er nicht schon im Modell steht und etwas aussagt (nicht « ATA »)."""
    tran = _text_rein(e.get("tran")).lower()
    modell = _text_rein(e.get("model"))
    hersteller = _text_rein(e.get("vendor"))
    if tran == "usb" and modell and hersteller.lower() not in _HERSTELLER_OHNE_AUSSAGE \
            and not modell.lower().startswith(hersteller.lower()):
        modell = hersteller + " " + modell
    res = {"model": modell, "firmware": _text_rein(e.get("rev")), "serial": seriennummer_brauchbar(e.get("serial")),
           "kind": laufwerksart(name, tran, e.get("rota"), e.get("rm"))}
    return res if (res["model"] or res["firmware"] or res["serial"]) else None


def _hinter_mehreren_platten(name):
    """True, wenn hinter dem Gerät mehrere Platten stehen (RAID, LVM über mehrere Platten) : ein Modell wäre dann irreführend."""
    for _ in range(8):
        slaves = glob.glob("/sys/class/block/%s/slaves/*" % name)
        if len(slaves) > 1:
            return True
        if slaves:
            name = os.path.basename(slaves[0])
            continue
        pfad = os.path.realpath("/sys/class/block/" + name)
        if os.path.exists(os.path.join(pfad, "partition")):
            name = os.path.basename(os.path.dirname(pfad))
            continue
        break
    return False


def laufwerk_daten(device):
    """Modell, Firmware, Seriennummer und Bauart der ganzen Platte hinter einem Gerät (/dev/nvme0n1p2 -> nvme0n1), über lsblk
    ohne Root ; None, wenn es nichts zu zeigen gibt (keine Angaben, mehrere Platten, kein Blockgerät)."""
    name = os.path.basename(os.path.realpath(device or ""))
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or not os.path.isdir("/sys/class/block/" + name) \
            or _hinter_mehreren_platten(name):
        return None
    basis = basis_platte(name)
    try:
        r = subprocess.run(["lsblk", "-d", "-J", "-o", "NAME,MODEL,VENDOR,REV,SERIAL,ROTA,TRAN,RM", "/dev/" + basis],
                           capture_output=True, text=True, timeout=5)
        eintrag = json.loads(r.stdout)["blockdevices"][0]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
        return None
    return laufwerk_aus_lsblk(basis, eintrag)


def smart_ok(r):
    """Hat smartctl brauchbare Daten geliefert? Exit-Bit 0 = Aufruffehler, Bit 1 = Öffnen/Identifizieren fehlgeschlagen ;
    die höheren Bits (einzelner SMART-Befehl, Plattenzustand) liefern trotzdem brauchbare Ausgabe."""
    text = ((r.stdout or "") + (r.stderr or "")).lower()
    return r.returncode & 3 == 0 and not any(f in text for f in _SMART_FEHLER)


def ist_ordner(pfad, sek=2.0):
    """os.path.isdir mit Zeitlimit für Aufrufer im GUI-Thread : auf einem toten NFS/SMB-Mount blockiert stat unbegrenzt.
    Antwortet der Pfad nicht innerhalb von sek Sekunden, gilt er als nicht erreichbar (False)."""
    ergebnis = []
    t = threading.Thread(target=lambda: ergebnis.append(os.path.isdir(pfad)), daemon=True)
    t.start()
    t.join(sek)
    return bool(ergebnis and ergebnis[0])


def list_network_mounts():
    mounts = []
    seen = set()
    try:
        with open("/proc/mounts", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except FileNotFoundError:
        return mounts
    for line in lines:
        parts = line.split()
        if len(parts) < 3:
            continue
        device, mountpoint, fstype = parts[0], parts[1], parts[2]
        device = _unescape_mount_path(device)   # « \\040 » = espace, aussi dans //serveur/Mon partage
        mountpoint = _unescape_mount_path(mountpoint)
        if fstype not in NETWORK_FSTYPES and fstype not in NETWORK_FUSE_TYPES:
            continue
        if mountpoint in seen:
            continue
        if ignore_mount(mountpoint):
            continue
        usage = disk_usage_mit_limit(mountpoint)
        if usage is None:
            continue
        seen.add(mountpoint)
        label = os.path.basename(mountpoint.rstrip("/")) or device
        mounts.append({
            "label": label, "mountpoint": mountpoint, "device": device,
            "fstype": fstype, "total": usage.total, "used": usage.used,
            "free": usage.free,
            "icon": disk_icon(["folder-network", "network-server",
                               "network-workgroup", "folder-remote"]),
            "isKey": False, "isUsb": False, "isNetwork": True,
            "freeText": tr("{free} free of {total}").format(free=taille(usage.free), total=taille(usage.total)),
            "freeShort": tr("{free} free").format(free=taille(usage.free)),   # neben der Warn-Pille (die Pille zeigt den Füllstand)
        })
    return mounts


NET_CONFIG = os.path.join(CONFIG_DIR, "reseau.json")


def load_net_locations():
    try:
        with open(NET_CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        return [d for d in data if isinstance(d, dict) and d.get("host") and d.get("share")]
    except Exception:
        return []


def save_net_locations(locs):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    schreibe_atomar(NET_CONFIG, json.dumps(locs, ensure_ascii=False, indent=2))


def net_url(loc):
    from urllib.parse import quote
    user = (loc.get("user") or "").strip()
    return ("smb://" + (quote(user, safe="") + "@" if user else "")
            + loc["host"] + "/" + quote(loc["share"]))


PLACES = os.path.expanduser("~/.local/share/user-places.xbel")
# Bewusst unverändert : so findet das Programm die schon angelegten Dolphin-Favoriten weiter und kann sie sauber entfernen.
PLACES_TAG = "drivedeck-"
PLACES_ID = re.compile(r"<ID>\s*" + PLACES_TAG + r"[0-9a-f]{10}\s*</ID>")


def _sync_places(locs):
    """Remet les favoris « Distant » de Dolphin en phase avec la liste des emplacements réseau de DriveDeck.
    Ne touche qu'aux favoris créés par DriveDeck (identifiant « drivedeck-… »)."""
    try:
        with open(PLACES, encoding="utf-8") as f:
            texte = f.read()
    except OSError:
        return
    if "</xbel>" not in texte or "xmlns:bookmark=" not in texte:
        return
    from xml.sax.saxutils import escape

    def enlever(m):   # nur die eigene Kennung zählt : « drivedeck-… » in Adresse oder Titel gehört dem Benutzer
        return "" if PLACES_ID.search(m.group(0)) else m.group(0)

    base = re.sub(r'[ \t]*<bookmark href="[^"]*">(?:(?!</bookmark>).)*</bookmark>[ \t]*\n?',
                  enlever, texte, flags=re.S)
    blocs = ""
    for loc in locs:
        url = net_url(loc)
        titre = nom_emplacement(loc)
        ident = PLACES_TAG + hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
        blocs += (' <bookmark href="' + escape(url, {'"': "&quot;"}) + '">\n'
                  '  <title>' + escape(titre) + '</title>\n'
                  '  <info>\n'
                  '   <metadata owner="http://freedesktop.org">\n'
                  '    <bookmark:icon name="folder-network"/>\n'
                  '   </metadata>\n'
                  '   <metadata owner="http://www.kde.org">\n'
                  '    <ID>' + ident + '</ID>\n'
                  '    <isSystemItem>false</isSystemItem>\n'
                  '   </metadata>\n'
                  '  </info>\n'
                  ' </bookmark>\n')
    debut, _, fin = base.rpartition("</xbel>")
    nouveau = debut + blocs + "</xbel>" + fin
    if nouveau == texte:
        return
    try:
        bak = PLACES + ".bak-drivedeck"
        if not os.path.exists(bak):
            shutil.copy2(PLACES, bak)
        schreibe_atomar(PLACES, nouveau)
    except OSError as e:
        print("[drivedeck] Dolphin places:", e)


_PLACES_LOCK = threading.Lock()


def sync_places(locs):
    """Verrouillé : le thread de démarrage et un ajout/retrait ne partagent pas le même fichier temporaire."""
    with _PLACES_LOCK:
        _sync_places(locs)


# KWallet-Ordner der gespeicherten Netzwerk-Passwörter
WALLET_DOSSIER = "DriveDeck"
_ESPACE = {}          # url -> (heure, valeur ou None) : évite d'interroger le NAS toutes les 3 secondes
_PORTEFEUILLE: dict[str, float] = {"ko_jusqu": 0.0}


def wallet_cle(loc):
    return net_url(loc)


def wallet_ecrire(cle, mot_de_passe):
    """Range le secret dans KWallet (lu sur l'entrée standard : rien dans la ligne de commande)."""
    try:
        r = subprocess.run(["kwallet-query", "-f", WALLET_DOSSIER, "-w", cle, "kdewallet"],
                           input=mot_de_passe, text=True, capture_output=True, timeout=60)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _kwallet_aufruf(dienst, pfad, *argumente):
    """Eine Methode von org.kde.KWallet über busctl (Benutzer-Bus) ; Rückgabewert oder None."""
    try:
        r = subprocess.run(["busctl", "--user", "--json=short", "call", dienst, pfad, "org.kde.KWallet", *argumente],
                           capture_output=True, text=True, timeout=60)   # 60 s : KWallet fragt evtl. nach dem Passwort
        if r.returncode != 0:
            return None
        return json.loads(r.stdout).get("data", [None])[0]
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError, IndexError):
        return None


def wallet_entfernen(cle):
    """Löscht den gespeicherten Eintrag wirklich (D-Bus removeEntry) ; kwallet-query kann nur überschreiben.
    True bei Erfolg ; False, wenn KWallet nicht erreichbar ist (dann bleibt nur das Leeren des Passworts)."""
    for dienst, pfad in (("org.kde.kwalletd6", "/modules/kwalletd6"), ("org.kde.kwalletd5", "/modules/kwalletd5")):
        griff = _kwallet_aufruf(dienst, pfad, "open", "sxs", "kdewallet", "0", "DriveDeck")
        if not isinstance(griff, int):
            continue
        if griff < 0:
            return False
        try:
            ergebnis = _kwallet_aufruf(dienst, pfad, "removeEntry", "isss", str(griff), WALLET_DOSSIER, cle, "DriveDeck")
            return ergebnis == 0
        finally:
            _kwallet_aufruf(dienst, pfad, "close", "ibs", str(griff), "false", "DriveDeck")
    return False


def wallet_loeschen(cle):
    """Eintrag entfernen ; ohne D-Bus-Zugriff wenigstens das Passwort leeren (bisheriges Verhalten)."""
    if not wallet_entfernen(cle):
        wallet_ecrire(cle, "")


def _wallet_lire(cle):
    if time.time() < _PORTEFEUILLE["ko_jusqu"]:
        return None
    try:
        r = subprocess.run(["kwallet-query", "-f", WALLET_DOSSIER, "-r", cle, "kdewallet"],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        _PORTEFEUILLE["ko_jusqu"] = time.time() + 300
        return None
    if r.returncode != 0:
        _PORTEFEUILLE["ko_jusqu"] = time.time() + 300
        return None
    secret = r.stdout.rstrip("\n")
    return secret or None


_WALLET_LOCK = threading.Lock()


def wallet_lire(cle):
    """Un seul accès à KWallet à la fois (les partages sont maintenant interrogés en parallèle)."""
    with _WALLET_LOCK:
        return _wallet_lire(cle)


def net_espace(loc):
    """(total, utilisé, libre) en octets d'un partage SMB, ou None. Mis en cache 2 minutes (5 en cas d'échec)."""
    url = net_url(loc)
    maintenant = time.time()
    memo = _ESPACE.get(url)   # ein einziger Zugriff : ein anderer Thread kann den Eintrag gleichzeitig entfernen
    if memo and maintenant < memo[0]:
        return memo[1]
    valeur = None
    mdp = wallet_lire(wallet_cle(loc)) if loc.get("user") else None
    if mdp:
        env = dict(os.environ)
        env["PASSWD"] = mdp
        try:
            r = subprocess.run(["smbclient", "//" + loc["host"] + "/" + loc["share"], "-U", loc["user"],
                                "-c", "ls"], env=env, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=20)
            m = re.search(r"(\d+) blocks of size (\d+)\. (\d+) blocks available", r.stdout or "")
            if m:
                taille_bloc = int(m.group(2))
                total = int(m.group(1)) * taille_bloc
                libre = int(m.group(3)) * taille_bloc
                if total > 0:
                    valeur = (total, max(total - libre, 0), libre)
        except (OSError, subprocess.SubprocessError):
            valeur = None
        finally:
            env.pop("PASSWD", None)
    _ESPACE[url] = (maintenant + (120 if valeur else 300), valeur)
    return valeur


def _lire_texte(chemin):
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:   # DMI-Texte enthalten manchmal ungültige Bytes
            return f.read()
    except OSError:
        return None


def badge_health():
    """Pastilles de santé du disque (santeDisque) : orange = signes d'usure, rouge = défaillant. {état: adresse}."""
    res = {}
    for etat, couleur in (("warn", "#f7630c"), ("fail", "#c42b1c")):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">\n'
               '  <circle cx="10" cy="10" r="10" fill="%s"/>\n'
               '  <path d="M10 4.6 L10 11.4" stroke="#ffffff" stroke-width="2.6" stroke-linecap="round"/>\n'
               '  <circle cx="10" cy="15" r="1.5" fill="#ffffff"/>\n'
               '</svg>\n' % couleur)
        chemin = os.path.join(CACHE_DIR, "sante-%s.svg" % etat)
        try:
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            if not os.path.isfile(chemin) or _lire_texte(chemin) != svg:
                with open(chemin, "w", encoding="utf-8") as f:
                    f.write(svg)
            res[etat] = "file://" + chemin
        except OSError:
            res[etat] = ""
    return res


def badge_offline():
    """Crée (si besoin) l'image SVG de la pastille « non connecté » et renvoie son adresse file://."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">\n'
           '  <circle cx="10" cy="10" r="10" fill="#da4453"/>\n'
           '  <path d="M5.6 5.6 L14.4 14.4 M14.4 5.6 L5.6 14.4" stroke="#ffffff" stroke-width="2.6" '
           'stroke-linecap="round" fill="none"/>\n'
           '</svg>\n')
    chemin = os.path.join(CACHE_DIR, "pastille.svg")
    try:
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        if not os.path.isfile(chemin) or _lire_texte(chemin) != svg:
            with open(chemin, "w", encoding="utf-8") as f:
                f.write(svg)
        return "file://" + chemin
    except OSError:
        return ""


SECT_CONFIG = os.path.join(CONFIG_DIR, "rubriques.json")   # rubriquesMemo
SECTIONS = ("folders", "disks", "net", "printers", "quick")
PREFS_CONFIG = os.path.join(CONFIG_DIR, "settings.json")   # persönliche Einstellungen (Klickmodus, Warnschwelle)
_PREFS_ALT = os.path.join(CONFIG_DIR, "einstellungen.json")   # Name in 2.0.0-beta.8 : wird einmalig übernommen
WARN_MIN, WARN_MAX, WARN_STD = 1, 50, 20   # Warnschwelle : freier Platz in Prozent, ab dem Jauge und Badge warnen


def warn_begrenzen(wert):
    """Warnschwelle als ganze Zahl in WARN_MIN..WARN_MAX ; ungültige Werte ergeben den Standard."""
    try:
        return max(WARN_MIN, min(WARN_MAX, int(wert)))
    except (TypeError, ValueError):
        return WARN_STD


CLICK_MODES = ("system", "double", "single")


_SCHREIB_SPERRE = threading.Lock()   # Schreiben nacheinander : zwei Threads erzeugen so nie Mischinhalt oder verlorene Speicherungen


def schreibe_atomar(pfad, text, modus=None):
    """Datei atomar schreiben : erst eine eigene Temp-Datei im selben Ordner (eindeutiger Name, also kein Zusammenstoß
    zweier Schreiber), auf die Platte zwingen (fsync), dann ersetzen. Ein Absturz oder Stromausfall hinterlässt so entweder
    die alte oder die neue Datei, nie eine halbe oder leere ; bei einem Fehler wird die Temp-Datei entfernt. Wirft OSError."""
    ordner = os.path.dirname(pfad) or "."
    with _SCHREIB_SPERRE:
        fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(pfad) + ".", suffix=".tmp", dir=ordner)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o644 if modus is None else modus)   # mkstemp legt 0600 an
            os.replace(tmp, pfad)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def alte_temp_dateien_entfernen(ordner, alter=60):
    """Nach einem harten Abbruch (kill -9, Stromausfall) mitten im Schreiben bleibt eine « .name.xxxx.tmp » liegen. Beim Start
    räumen wir solche Reste auf, wenn sie älter als « alter » Sekunden sind (ein gerade laufender Schreiber bleibt unberührt)."""
    try:
        jetzt = time.time()
        for n in os.listdir(ordner):
            if n.startswith(".") and n.endswith(".tmp"):
                f = os.path.join(ordner, n)
                if os.path.isfile(f) and jetzt - os.path.getmtime(f) > alter:
                    os.unlink(f)
    except OSError:
        pass


NAME_MAX = 40   # eigener Programmname : höchstens so viele Zeichen


def name_begrenzen(wert):
    """Eigener Programmname : Leerraum außen weg, Zeilenumbrüche und Steuerzeichen raus, höchstens NAME_MAX Zeichen."""
    if not isinstance(wert, str):
        return ""
    sauber = "".join(c if c.isprintable() else " " for c in wert)
    return " ".join(sauber.split())[:NAME_MAX].strip()


def _hw_fenster(w):
    """{w, h, max} des Systemdaten-Fensters ; ungültig = Startgröße 1180 × 780."""
    try:
        b, h = int(w["w"]), int(w["h"])
        if 820 <= b <= 8000 and 580 <= h <= 6000:
            return {"w": b, "h": h, "max": w.get("max") is True}
    except (TypeError, KeyError, ValueError):
        pass
    return {"w": 1180, "h": 780, "max": False}


def _spaltenbreite(w):
    """Gespeicherte Breite von Seitenleiste oder Inspector in Pixeln ; 0 = Standardbreite. Die Oberfläche begrenzt sie
    zusätzlich je nach Schriftgröße und Fensterbreite."""
    return w if isinstance(w, int) and not isinstance(w, bool) and 120 <= w <= 1200 else 0


# ---- Farbthemen : dieselbe Farbwelt wie in Flux, Flusel und TaskDeck. « System » + « Desktop » (Standard) lässt Plasma alles
# bestimmen ; jede andere Wahl ist ein eigenes KDE-Farbschema nur für dieses Programm (KDE_COLOR_SCHEME_PATH, wie KColorSchemeManager) :
# so folgen auch Dialoge, Menüs, Eingabefelder und der Fensterrahmen von KWin.
DESIGNS = ("system", "light", "dark")
# je Thema die zwei Töne : (auf dunklem Grund, auf hellem Grund)
FARBTOENE = {"aurora": (("#22b8d6", "#9a8cff"), ("#0a7489", "#6248d6")),
             "ocean": (("#22c3d6", "#4c8dff"), ("#0a7489", "#1a5fd0")),
             "forest": (("#3ecf8e", "#a8e05f"), ("#0f7b4a", "#4d7c0f")),
             "amber": (("#f5a524", "#ff6b5a"), ("#8f5600", "#b3431f")),
             "rose": (("#ff6fae", "#b37dff"), ("#b8235f", "#7a3fc0"))}
FARBTHEMEN = tuple(FARBTOENE) + ("desktop",)
# Flächen und Texte : (dunkel, hell)
FARBFLAECHEN = {"rand": ("#0b0f1c", "#e7ecf6"), "ansicht": ("#101524", "#f8fbff"), "fenster": ("#161c2e", "#f3f6fc"),
                "knopf": ("#1c243b", "#ffffff"), "tipp": ("#1b2238", "#ffffff"), "wechsel": ("#1d2540", "#e7ecf6"),
                "text": ("#ecf0fa", "#141b2e"), "gedimmt": ("#9aa6c0", "#55617c"), "auf_akzent": ("#061121", "#ffffff"),
                "gut": ("#4fd69a", "#0e7f4d"), "achtung": ("#f2b84b", "#8f5b00"), "fehler": ("#ff7d74", "#c2352d")}


def _rgb(farbe):
    return tuple(int(farbe[i:i + 2], 16) for i in (1, 3, 5))


def farb_kontrast(a, b):
    """Kontrastverhältnis nach WCAG, 1 bis 21."""
    def hell(farbe):
        r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in _rgb(farbe)))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    x, y = hell(a), hell(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def farbe_lesbar(farbe, grund, ziel="#ffffff"):
    """Rückt eine Farbe so weit Richtung ziel, bis sie sich mit 4,7 : 1 vom Grund abhebt."""
    von, nach = _rgb(farbe), _rgb(ziel)
    for schritt in range(21):
        c = "#%02x%02x%02x" % tuple(round(v + (n - v) * schritt / 20) for v, n in zip(von, nach))
        if farb_kontrast(c, grund) >= 4.7:
            return c
    return ziel


def farbtoene(thema, dunkel, akzent=""):
    """Die zwei Töne eines Themas. « desktop » : die Akzentfarbe von Plasma, lesbar gemacht, mit dem Gegenpol von Aurora."""
    i = 0 if dunkel else 1
    if thema in FARBTOENE:
        return list(FARBTOENE[thema][i])
    if not akzent:
        return list(FARBTOENE["aurora"][i])
    farbton = QColor(akzent)
    violett = farbton.hslSaturationF() > 0.15 and abs(farbton.hslHueF() - 0.69) < 0.12
    return [farbe_lesbar(akzent, FARBFLAECHEN["tipp" if dunkel else "fenster"][i], "#ffffff" if dunkel else "#000000"),
            FARBTOENE["aurora"][i][0 if violett else 1]]


def plasma_farben():
    """(dunkel, Akzentfarbe) aus den Systemeinstellungen ; None bzw. "" : dort steht nichts."""
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    werte: dict[str, str] = {}
    for datei in (os.path.join(config, "kdeglobals"), os.path.join(config, "kdedefaults", "kdeglobals"), "/etc/xdg/kdeglobals"):
        abschnitt = ""
        for zeile in (_lire_texte(datei) or "").splitlines():
            zeile = zeile.strip()
            if zeile.startswith("["):
                abschnitt = zeile
            elif "=" in zeile and abschnitt in ("[General]", "[Colors:Selection]", "[Colors:Window]"):
                schluessel, wert = zeile.split("=", 1)
                werte.setdefault(abschnitt + schluessel.strip(), wert.strip())

    def farbe(name):
        try:
            teile = [int(t) for t in werte.get(name, "").split(",")[:3]]
        except ValueError:
            return ""
        return "#%02x%02x%02x" % tuple(teile) if len(teile) == 3 and all(0 <= t <= 255 for t in teile) else ""
    grund = farbe("[Colors:Window]BackgroundNormal")
    return ((max(_rgb(grund)) + min(_rgb(grund)) < 255) if grund else None,
            farbe("[General]AccentColor") or farbe("[Colors:Selection]BackgroundNormal"))


def farbschema_text(dunkel, akzent):
    """Ein vollständiges KDE-Farbschema (.colors) mit den Flächen der App-Familie und dieser Akzentfarbe."""
    i = 0 if dunkel else 1
    f = {name: ",".join(map(str, _rgb(paar[i]))) for name, paar in FARBFLAECHEN.items()}
    a = ",".join(map(str, _rgb(akzent)))
    zeilen = ["[ColorEffects:Disabled]", "ColorAmount=0", "ColorEffect=0", "ContrastAmount=0.65", "ContrastEffect=1", "IntensityAmount=0.1",
              "IntensityEffect=2", "", "[ColorEffects:Inactive]", "Enable=false", ""]
    for satz, grund, wechsel in (("Button", "knopf", "wechsel"), ("Complementary", "rand", "fenster"), ("Header", "rand", "fenster"),
                                 ("Selection", "", ""), ("Tooltip", "tipp", "wechsel"), ("View", "ansicht", "wechsel"),
                                 ("Window", "fenster", "wechsel")):
        wahl = satz == "Selection"
        text, gedimmt = (f["auf_akzent"],) * 2 if wahl else (f["text"], f["gedimmt"])
        zeilen += ["[Colors:%s]" % satz, "BackgroundNormal=" + (a if wahl else f[grund]), "BackgroundAlternate=" + (a if wahl else f[wechsel]),
                   "DecorationFocus=" + a, "DecorationHover=" + a, "ForegroundNormal=" + text, "ForegroundInactive=" + gedimmt,
                   "ForegroundActive=" + (text if wahl else a), "ForegroundLink=" + (text if wahl else a), "ForegroundVisited=" + gedimmt,
                   "ForegroundPositive=" + (text if wahl else f["gut"]), "ForegroundNeutral=" + (text if wahl else f["achtung"]),
                   "ForegroundNegative=" + (text if wahl else f["fehler"]), ""]
    zeilen += ["[General]", "ColorScheme=DriveDeck", "Name=DriveDeck", "", "[KDE]", "contrast=4", "", "[WM]",
               "activeBackground=" + f["rand"], "activeForeground=" + f["text"], "activeBlend=" + f["text"],
               "inactiveBackground=" + f["rand"], "inactiveForeground=" + f["gedimmt"], "inactiveBlend=" + f["gedimmt"], ""]
    return "\n".join(zeilen)


def farb_palette(dunkel, akzent):
    """Dieselben Farben als QPalette : für alles, was Qt selbst zeichnet, und als Anstoß für Kirigami, das Schema neu zu lesen."""
    i = 0 if dunkel else 1
    f = {name: QColor(paar[i]) for name, paar in FARBFLAECHEN.items()}
    R = QPalette.ColorRole
    rollen = {R.Window: f["fenster"], R.WindowText: f["text"], R.Base: f["ansicht"], R.AlternateBase: f["wechsel"], R.Text: f["text"],
              R.Button: f["knopf"], R.ButtonText: f["text"], R.BrightText: QColor("#ffffff"), R.ToolTipBase: f["tipp"], R.ToolTipText: f["text"],
              R.PlaceholderText: f["gedimmt"], R.Highlight: QColor(akzent), R.Accent: QColor(akzent), R.HighlightedText: f["auf_akzent"],
              R.Link: QColor(akzent), R.LinkVisited: f["gedimmt"], R.Light: f["knopf"].lighter(150), R.Midlight: f["knopf"].lighter(120),
              R.Mid: f["knopf"].darker(125), R.Dark: f["knopf"].darker(160), R.Shadow: QColor("#000000")}
    palette = QPalette()
    for rolle, farbe in rollen.items():
        palette.setColor(QPalette.ColorGroup.All, rolle, farbe)
    for rolle in (R.WindowText, R.Text, R.ButtonText, R.HighlightedText):
        palette.setColor(QPalette.ColorGroup.Disabled, rolle, f["gedimmt"])
    return palette


_PLASMA_DUNKEL = [False]   # Rückfall ohne Farben in kdeglobals : die Palette beim Start, bevor ein eigenes Schema gilt
_FARBSTAND = [("", "")]    # (Schemadatei, Inhalt), die gerade gelten


def farben_anwenden(app, design, thema):
    """Setzt Design und Farbthema. Gibt die zwei Töne zurück ; leer : Plasma bestimmt die Farben."""
    plasma_dunkel, akzent = plasma_farben()
    if plasma_dunkel is None:
        plasma_dunkel = _PLASMA_DUNKEL[0]
    pfad, text, toene, palette = "", "", [], QPalette()
    if (design, thema) != ("system", "desktop"):
        dunkel = plasma_dunkel if design == "system" else design == "dark"
        toene = farbtoene(thema, dunkel, akzent)
        aurora = thema == "aurora" or (thema == "desktop" and not akzent)
        betont = ("#4c9bf5" if dunkel else "#1f6fd6") if aurora else toene[0]
        text = farbschema_text(dunkel, betont)
        # Name je Inhalt : KConfig merkt sich Dateien, eine geänderte unter demselben Namen sähe es nicht
        pfad = os.path.join(CACHE_DIR, "colors", "%s-%s.colors" % ("dark" if dunkel else "light", betont[1:]))
        try:
            if _lire_texte(pfad) != text:
                os.makedirs(os.path.dirname(pfad), exist_ok=True)
                schreibe_atomar(pfad, text)
            palette = farb_palette(dunkel, betont)
        except OSError as e:   # ohne Datei gäbe es zwei Farbwelten nebeneinander : lieber ganz bei Plasma bleiben
            print("[drivedeck] color theme:", e)
            pfad, text, toene = "", "", []
    if (pfad, text) != _FARBSTAND[0]:
        _FARBSTAND[0] = (pfad, text)
        app.setProperty("KDE_COLOR_SCHEME_PATH", pfad or None)
        app.setPalette(palette)
    return toene


def lade_einstellungen():
    """Persönliche Einstellungen aus settings.json : {"warn_threshold_percent", "click_mode", "custom_name"} – ungültig = Standard."""
    try:
        if not os.path.exists(PREFS_CONFIG) and os.path.exists(_PREFS_ALT):
            os.replace(_PREFS_ALT, PREFS_CONFIG)
    except OSError:
        pass
    try:
        with open(PREFS_CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    modus = data.get("click_mode")
    return {"warn_threshold_percent": warn_begrenzen(data.get("warn_threshold_percent", WARN_STD)),
            "click_mode": modus if modus in CLICK_MODES else "system",
            "appearance": data.get("appearance") if data.get("appearance") in DESIGNS else "system",   # hell, dunkel oder wie Plasma
            "color_theme": data.get("color_theme") if data.get("color_theme") in FARBTHEMEN else "desktop",   # Farben von Plasma oder ein eigenes Thema
            "custom_name": name_begrenzen(data.get("custom_name", "")),
            "compact_toolbar": data.get("compact_toolbar") is True,   # immer die kompakte Leiste (sonst nur, wenn das Ribbon nicht passt)
            "keep_running": data.get("keep_running") is True,   # Warmstart : Schließen versteckt nur ; bewusst einschalten
            "notifications": data.get("notifications") is True,   # Desktop-Benachrichtigungen (Warnschwelle, SMART) : bewusst einschalten
            # Live-Anzeigen (Issue #4) : standardmäßig an, abschaltbar
            "title_monitor": data.get("title_monitor") is not False,   # CPU, RAM und Netz im Titelbalken
            "drive_temp": data.get("drive_temp") is not False,         # Temperatur-Chip auf den Laufwerkskarten
            "drive_io": data.get("drive_io") is not False,             # Lese-/Schreibverlauf auf den Laufwerkskarten
            "mono_toolbar_icons": data.get("mono_toolbar_icons") is True,   # einfarbige Symbole in Ribbon und kompakter Leiste
            "show_pc_model": data.get("show_pc_model") is not False,   # Issue #6 : Marke und Modell statt « This PC · 12 items »
            # Fensterdekoration (Issue #5) : Stil der eigenen Fensterknöpfe ; Systemrahmen von KWin (gilt ab dem nächsten Start)
            "window_buttons": data.get("window_buttons") if data.get("window_buttons") in ("traffic", "plasma") else "traffic",
            "system_decoration": data.get("system_decoration") is True,
            "desktop_name": name_begrenzen(data.get("desktop_name", "")),   # zuletzt in die Starter geschriebener Name
            "hw_window": _hw_fenster(data.get("hw_window")),   # Größe des Systemdaten-Fensters
            # verstellbare Seitenspalten (an der Trennlinie ziehen ; Doppelklick = Standard)
            "sidebar_width": _spaltenbreite(data.get("sidebar_width")),
            "inspector_width": _spaltenbreite(data.get("inspector_width"))}


def kwin_knopf_reihenfolge():
    """Reihenfolge der Fensterknöpfe wie in KWin eingestellt (kwinrc [org.kde.kdecoration2] ButtonsOnLeft/ButtonsOnRight :
    I = Minimieren, A = Maximieren, X = Schließen) als ["min", "max", "close"] ; fehlt ein Knopf dort, kommt er ans Ende.
    DriveDecks eigene Knöpfe stehen immer rechts, übernommen wird nur die Reihenfolge."""
    folge = ""
    try:
        cfg = configparser.ConfigParser(strict=False, interpolation=None)
        cfg.read(os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kwinrc"), encoding="utf-8")
        abschnitt = cfg["org.kde.kdecoration2"] if cfg.has_section("org.kde.kdecoration2") else {}
        folge = abschnitt.get("ButtonsOnLeft", "M") + abschnitt.get("ButtonsOnRight", "IAX")
    except (configparser.Error, OSError, UnicodeDecodeError):
        folge = "IAX"
    namen = {"I": "min", "A": "max", "X": "close"}
    res = []
    for z in folge:
        if z in namen and namen[z] not in res:
            res.append(namen[z])
    for n in ("min", "max", "close"):
        if n not in res:
            res.append(n)
    return res


_NEUSTART = [False]   # « Jetzt neu starten » (Systemrahmen) : nach dem Aufräumen startet sich DriveDeck selbst neu
_START_ARGV = [os.path.abspath(sys.argv[0])] + sys.argv[1:]


def speichere_einstellungen(einst):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        schreibe_atomar(PREFS_CONFIG, json.dumps(einst, indent=2))
    except OSError as e:
        print("[drivedeck] settings:", e)


DESKTOP_DATEI = os.path.expanduser("~/.local/share/applications/drivedeck.desktop")   # legt install.sh an
DESKTOP_STANDARDNAME = "DriveDeck"
DESKTOP_SYSTEM = ("/usr/local/share/applications/drivedeck.desktop", "/usr/share/applications/drivedeck.desktop")
_DESKTOP_SPERRE = threading.Lock()   # Abgleiche laufen nacheinander : sonst überschreiben sich zwei Threads die Temp-Datei
_NAME_ZEILE = re.compile(r"^Name(\[[^\]]+\])?\s*=")   # « Name= » und alle übersetzten « Name[de]= »
_EXEC_DRIVEDECK = re.compile(r"drivedeck(\.py)?[\"'\s]*$|drivedeck\.py")


def update_desktop_entry_name(neuer_name, datei):
    """Setzt « Name= » und alle übersetzten « Name[xx]= » im Startereintrag (KDE-Anwendungsmenü, KRunner, Desktop) auf den
    eigenen Namen, bei leerem Namen zurück auf « DriveDeck ». Eine übersetzte Zeile würde « Name= » sonst in der Systemsprache
    übertönen. Fasst nur eine vorhandene Datei an, die DriveDeck startet, und nur den Abschnitt [Desktop Entry] ; Rechte bleiben
    erhalten. Gibt True zurück, wenn die Datei geändert wurde. Wirft nie."""
    wert = (name_begrenzen(neuer_name) or DESKTOP_STANDARDNAME).replace("\\", "\\\\")   # Desktop-Spezifikation : « \ » maskieren
    try:
        with open(datei, encoding="utf-8") as f:
            zeilen = f.read().split("\n")
        if not any(z.startswith("Exec=") and _EXEC_DRIVEDECK.search(z) for z in zeilen):
            return False   # nicht unsere Datei
        im_eintrag, geaendert, neu, hat_name = False, False, [], False
        for z in zeilen:
            if z.startswith("["):
                im_eintrag = z.strip() == "[Desktop Entry]"
            m = _NAME_ZEILE.match(z) if im_eintrag else None
            if m:
                hat_name = hat_name or not m.group(1)
                soll = z[:z.index("=")].rstrip() + "=" + wert
                if z != soll:
                    z, geaendert = soll, True
            neu.append(z)
        if not hat_name:
            return False   # kein « Name= » im Eintrag : nichts Sicheres zu ersetzen
        if not geaendert:
            return False
        schreibe_atomar(datei, "\n".join(neu), os.stat(datei).st_mode & 0o7777)
        return True
    except FileNotFoundError:
        return False   # nicht installiert (z. B. Start aus dem Projektordner) : nichts zu tun
    except (OSError, UnicodeError) as e:
        print("[drivedeck] launcher entry:", e)
        return False


def desktop_dateien():
    """Alle Starter von DriveDeck : der im Anwendungsmenü und jede drivedeck*.desktop auf dem Schreibtisch (Kopie von install.sh)."""
    dateien = [DESKTOP_DATEI]
    ordner = [os.path.expanduser("~/Desktop")]
    try:
        r = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5, check=False)
        if r.stdout.strip():
            ordner.insert(0, r.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    for o in dict.fromkeys(ordner):
        try:
            for n in sorted(os.listdir(o)):
                if n.startswith("drivedeck") and n.endswith(".desktop"):
                    dateien.append(os.path.join(o, n))
        except OSError:
            pass
    return list(dict.fromkeys(dateien))


def _system_starter_uebernehmen():
    """Gibt es DriveDeck nur systemweit (Paket), fehlt der Benutzer-Starter : eine Kopie im Benutzerordner übertönt den
    Systemeintrag gleichen Namens, so lässt sich der Name ändern, ohne /usr anzufassen."""
    if os.path.exists(DESKTOP_DATEI):
        return
    for quelle in DESKTOP_SYSTEM:
        if os.path.isfile(quelle):
            try:
                os.makedirs(os.path.dirname(DESKTOP_DATEI), exist_ok=True)
                shutil.copyfile(quelle, DESKTOP_DATEI)
            except OSError as e:
                print("[drivedeck] launcher entry:", e)
            return


def _desktop_cache_auffrischen():
    """Datenbank und KDE-Dienstcache neu bauen, damit Startmenü und KRunner den Namen sofort sehen."""
    for befehl, sek in ((["update-desktop-database", os.path.dirname(DESKTOP_DATEI)], 15), (["kbuildsycoca6"], 40)):
        if shutil.which(befehl[0]):
            try:
                subprocess.run(befehl, capture_output=True, timeout=sek, check=False)
            except (OSError, subprocess.SubprocessError):
                pass   # hängt oder fehlt : der Eintrag selbst ist trotzdem geschrieben


def desktop_name_abgleichen(neuer_name):
    """Name in allen Startern von DriveDeck setzen und danach den Cache auffrischen. True, wenn etwas geändert wurde."""
    _system_starter_uebernehmen()
    geaendert = False
    for datei in desktop_dateien():
        geaendert = update_desktop_entry_name(neuer_name, datei) or geaendert
    if geaendert:
        _desktop_cache_auffrischen()
    return geaendert


def einfachklick_system():
    """Meldet der Desktop ausdrücklich « Öffnen mit einem Klick » ? Nur ein ausdrücklicher Eintrag zählt : unter KDE
    « [KDE] SingleClick=true » in kdeglobals, zuerst die des Benutzers, sonst die systemweite (/etc/xdg/kdeglobals, die
    Voreinstellung der Distribution). Fehlt der Eintrag überall oder ist er unlesbar, gilt der Doppelklick. Auf anderen
    Desktops fragt Qt die Plattform (QStyleHints). Wirft nie ; kostet höchstens zwei kleine Dateien."""
    for datei in (os.path.expanduser("~/.config/kdeglobals"), "/etc/xdg/kdeglobals"):
        try:
            cfg = configparser.ConfigParser(strict=False, interpolation=None)
            cfg.read(datei, encoding="utf-8")
            if cfg.has_option("KDE", "SingleClick"):
                return cfg.get("KDE", "SingleClick").strip().lower() == "true"
        except Exception:
            continue
    if "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        return False
    try:
        hints = QApplication.styleHints()
        return bool(hints and hints.singleClickActivation())
    except Exception:
        return False


def _mtime_oder_0(pfad):
    try:
        return os.stat(pfad).st_mtime_ns
    except OSError:
        return 0


def einfachklick_aktiv(modus="system"):
    """Gilt der Einzelklick ? « single » / « double » sind feste Wahl, « system » folgt dem Desktop (im Zweifel Doppelklick)."""
    if modus == "single":
        return True
    if modus == "double":
        return False
    return einfachklick_system()


def load_sections():
    """Rubriques : repliée ou non, affichée ou non. Par défaut, tout est affiché et déplié."""
    res = {k: {"collapsed": False, "shown": True} for k in SECTIONS}
    try:
        with open(SECT_CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        for k in SECTIONS:
            d = data.get(k, {})
            res[k]["collapsed"] = bool(d.get("collapsed", False))
            res[k]["shown"] = bool(d.get("shown", True))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return res


# schnellzugriff : angeheftete Ordner der linken Leiste (wie « Schnellzugriff » im Windows-Explorer)
PINS_CONFIG = os.path.join(CONFIG_DIR, "epingles.json")
PIN_STANDARD = ("DESKTOP", "DOWNLOAD", "DOCUMENTS", "PICTURES")   # beim ersten Start angeheftet (Reihenfolge wie unter Windows)


def pin_normaliser(path):
    """Einheitlicher Schlüssel eines Ordners : derselbe Ordner wird nicht doppelt angeheftet.
    ~ wird expandiert, Endschrägstrich und « .. » entfallen. Symlinks werden bewusst NICHT aufgelöst : der Pin behält
    den Pfad, den man selbst gewählt hat (~/Schreibtisch bleibt ~/Schreibtisch), und ein Stick, der später unter einem
    anderen Pfad eingebunden wird, bleibt ein eigener Eintrag. Groß-/Kleinschreibung zählt (wie unter Linux)."""
    return os.path.abspath(os.path.expanduser(path))


def _ohne_doppelte(pins):
    """Jeder Ordner höchstens einmal (Anzeige und Tastatursteuerung verlassen sich darauf)."""
    gesehen, res = set(), []
    for p in pins:
        schluessel = pin_normaliser(p["path"])
        if schluessel not in gesehen:
            gesehen.add(schluessel)
            res.append(p)
    return res


def load_pins():
    """Angeheftete Ordner : [{path, label, icon}]. Fehlt die Datei (erster Start), sind Desktop, Dokumente,
    Downloads und Bilder angeheftet ; eine leere Liste bleibt leer."""
    try:
        with open(PINS_CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        return _ohne_doppelte([{"path": str(d["path"]), "label": str(d.get("label") or ""), "icon": str(d.get("icon") or "")}
                               for d in data if isinstance(d, dict) and d.get("path")])
    except (OSError, ValueError, TypeError):
        pass
    name_zu_typ = {t: tr(l) for l, t, _, _ in USER_FOLDERS_SPEC}
    vorhanden = {f["label"]: f for f in list_user_folders()}
    heim = pin_normaliser("~")   # ein auf den Home-Ordner « abgeschalteter » XDG-Ordner wird nicht angeheftet
    return _ohne_doppelte([{"path": vorhanden[name_zu_typ[t]]["path"], "label": name_zu_typ[t], "icon": vorhanden[name_zu_typ[t]]["icon"]}
                           for t in PIN_STANDARD if name_zu_typ.get(t) in vorhanden
                           and pin_normaliser(vorhanden[name_zu_typ[t]]["path"]) != heim])


def save_pins(pins):
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        schreibe_atomar(PINS_CONFIG, json.dumps(pins, ensure_ascii=False))
    except OSError as e:
        print("[drivedeck] quick access:", e)


def hat_unterordner(pfad, max_eintraege=5000):
    """Hat dieser Ordner mindestens einen (nicht versteckten) Unterordner? Bricht beim ersten Treffer ab.
    None = unbekannt (Ordner zu groß oder nicht lesbar zu klären) ; der Aufrufer zeigt dann vorsichtshalber den Pfeil."""
    gesehen = 0
    try:
        with os.scandir(pfad) as it:
            for e in it:
                gesehen += 1
                if gesehen > max_eintraege:
                    return None
                if e.name.startswith("."):
                    continue
                try:
                    if e.is_dir():
                        return True
                except OSError:
                    pass
    except PermissionError:
        return False
    except OSError:
        return None
    return False


def basis_platte(name):
    """Kernelname der ganzen Platte zu einem Blockgeraet : Partition -> Platte, dm/LUKS/LVM -> darunterliegende Platte."""
    for _ in range(8):
        slaves = glob.glob("/sys/class/block/%s/slaves/*" % name)
        if slaves:
            name = os.path.basename(slaves[0])
            continue
        pfad = os.path.realpath("/sys/class/block/" + name)
        if os.path.exists(os.path.join(pfad, "partition")):
            name = os.path.basename(os.path.dirname(pfad))
            continue
        break
    return name


_TEMP_UDISKS = {}   # Platte -> (Zeitpunkt, °C oder None, _diskseq) : udisks-Rückfall, höchstens einmal pro Minute


_TEMP_SMART = {}        # Platte -> (Zeitpunkt, °C oder None, _diskseq) : smartctl-Rückfall (USB-Gehäuse ohne hwmon/udisks-Wert)
_TEMP_SMART_SPERRE = threading.Lock()
_TEMP_SMART_LAEUFT = set()   # Platten, für die gerade ein smartctl-Lauf im Hintergrund unterwegs ist
_SMART_TEMP_MUSTER = (   # NVMe, NVMe-Sensor 1, SCSI, ATA 194 (Temperature_Celsius), ATA 190 (Airflow/Case)
    r"^Temperature:\s+(\d+)\s+Celsius", r"^Temperature Sensor 1:\s+(\d+)\s+Celsius", r"Current Drive Temperature:\s+(\d+)\s*C",
    r"^\s*194\s+Temperature_Celsius\b[^\n]*?-\s+(\d+)", r"^\s*190\s+(?:Airflow_Temperature_Cel|Temperature_Case)\b[^\n]*?-\s+(\d+)")


def smart_temperatur_parsen(text):
    """Temperatur in °C aus der Ausgabe von smartctl (NVMe, SCSI und ATA), sonst None."""
    for muster in _SMART_TEMP_MUSTER:
        m = re.search(muster, text or "", re.IGNORECASE | re.MULTILINE)
        if m:
            return float(m.group(1))
    return None


def _smart_temperatur_lesen(platte):
    """smartctl -A über dieselbe Kaskade wie der SMART-Dialog (SAT, NVMe-Bridges bei USB) ; ohne Root, ohne Rückfrage."""
    if not shutil.which("smartctl"):
        return None
    geraet = "/dev/" + platte
    for extra in smart_varianten(laufwerk_ist_usb(geraet)):
        try:
            r = subprocess.run(["smartctl", "-A", *extra, geraet], capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.SubprocessError):
            continue
        if "permission denied" in (r.stdout + r.stderr).lower():
            return None   # ohne Root keine Chance : die anderen Varianten würden dasselbe melden
        if smart_ok(r):
            wert = smart_temperatur_parsen(r.stdout)
            if wert is not None:
                return wert
    return None


def _smart_temperatur(platte):
    """Zwischengespeicherter Wert ; ein veralteter Eintrag wird im Hintergrund erneuert (nie im Temperatur-Thread warten).
    Erfolg : 2 Minuten gültig, Misserfolg : 10 Minuten (USB-Gehäuse ohne SMART-Durchreichen nicht ständig neu fragen)."""
    lu, seq = _TEMP_SMART.get(platte), _diskseq(platte)
    if lu is not None and lu[2] != seq:   # anderes Laufwerk unter demselben Namen
        lu = None
    frisch = lu is not None and time.time() - lu[0] < (120 if lu[1] is not None else 600)
    with _TEMP_SMART_SPERRE:
        starten = not frisch and platte not in _TEMP_SMART_LAEUFT
        if starten:
            _TEMP_SMART_LAEUFT.add(platte)
    if starten:

        def arbeit():
            try:
                _TEMP_SMART[platte] = (time.time(), _smart_temperatur_lesen(platte), seq)
            except Exception:
                _TEMP_SMART[platte] = (time.time(), None, seq)
            finally:
                _TEMP_SMART_LAEUFT.discard(platte)
        threading.Thread(target=arbeit, daemon=True).start()
    return lu[1] if lu else None


def platten_temperatur(platte):
    """Temperatur der ganzen Platte in °C oder None. Zuerst der Kernel-Sensor (hwmon : NVMe, SATA mit dem Modul
    drivetemp) – nur eine Datei lesen. Sonst udisks (SMART, in Kelvin) mit Zwischenspeicher, zuletzt smartctl (USB-Gehäuse)."""
    for datei in sorted(glob.glob("/sys/block/%s/device/hwmon*/temp1_input" % platte)):
        try:
            with open(datei) as f:
                return int(f.read().strip()) / 1000
        except (OSError, ValueError):
            continue
    lu, seq = _TEMP_UDISKS.get(platte), _diskseq(platte)
    if lu and lu[2] == seq and time.time() - lu[0] < 60:
        return lu[1] if lu[1] is not None else _smart_temperatur(platte)
    wert = None
    drive = _udisks_laufwerk(platte)
    if drive:
        for iface, prop in ((_UDISKS + ".Drive.Ata", "SmartTemperature"), (_UDISKS + ".NVMe.Controller", "SmartTemperature")):
            kelvin = _udisks_prop(drive, iface, prop)
            if isinstance(kelvin, (int, float)) and kelvin > 0:
                wert = round(kelvin - 273.15, 1)
                break
    _TEMP_UDISKS[platte] = (time.time(), wert, seq)
    if wert is None:   # weder Kernel-Sensor noch udisks (typisch : USB-NVMe/-SATA-Gehäuse) : smartctl, im Hintergrund
        return _smart_temperatur(platte)
    return wert


def temperatur_stufe(platte, grad):
    """ok / warn / hot : Festplatten (drehend) vertragen weniger als SSDs und NVMe."""
    try:
        with open("/sys/block/%s/queue/rotational" % platte) as f:
            dreht = f.read().strip() == "1"
    except OSError:
        dreht = False
    warn, heiss = (45, 55) if dreht else (65, 75)
    return "hot" if grad >= heiss else ("warn" if grad >= warn else "ok")


def pin_infos(pins, pruefen=True):
    """Für die Anzeige : Standard-Name und -Symbol ergänzen, 'exists' = Ordner gerade erreichbar (USB-Stick steckt?).
    pruefen=False überspringt os.path.isdir (kann auf einem toten Netzlaufwerk ewig blockieren)."""
    res = []
    for p in pins:
        path = p["path"]
        res.append({"path": path, "label": p.get("label") or os.path.basename(path.rstrip("/")) or "/",
                    "icon": p.get("icon") or "folder", "exists": os.path.isdir(path) if pruefen else True})
    return res


def chemin_affiche(path):
    """« / » (disque système) et /var/tmp (sous-volumes Btrfs) s'ouvrent sur le dossier personnel."""
    if path == "/" or path.startswith("/var/tmp"):
        return os.path.expanduser("~")
    return path


_LANCER_SPERRE = threading.Lock()
_LANCER_ZULETZT = {}


def lancer(cmd, cwd=None):
    """Startet ein Programm vollständig losgelöst von DriveDeck : eigene Sitzung und kein Kindprozess mehr.
    start_new_session allein ändert den Elternprozess nicht ; deshalb startet eine kurzlebige Shell das Programm im
    Hintergrund und endet sofort. Das Programm hängt danach unter dem Sitzungsverwalter (systemd --user) im Prozessbaum,
    und es bleibt auch kein Zombie zurück. Fehlt das Programm, folgt wie bisher FileNotFoundError."""
    if shutil.which(cmd[0]) is None:
        raise FileNotFoundError(cmd[0])
    schluessel = (tuple(cmd), cwd)
    jetzt = time.monotonic()
    with _LANCER_SPERRE:   # Rage-Clicking : derselbe Start innerhalb von 1 s zählt nur einmal (sonst Dutzende Prozesse)
        if jetzt - _LANCER_ZULETZT.get(schluessel, -10.0) < 1.0:
            return None
        _LANCER_ZULETZT[schluessel] = jetzt
    p = subprocess.Popen(["sh", "-c", '"$@" </dev/null >/dev/null 2>&1 &', "sh", *cmd], cwd=cwd, start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=p.wait, daemon=True).start()   # die Shell endet sofort ; wait räumt sie ab
    return p


def _xdg_dirs():
    """(config-Ordner, data-Ordner) in XDG-Reihenfolge (eigene vor systemweiten)."""
    home = os.path.expanduser("~")
    cfg = [os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")]
    cfg += [d for d in (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":") if d]
    data = [os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")]
    data += [d for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]
    data += [os.path.join(home, ".local/share/flatpak/exports/share"), "/var/lib/flatpak/exports/share"]
    return cfg, data


def _desktop_eintrag(datei):
    """Name (in der Sprache der Oberfläche), Exec und Icon aus einer .desktop-Datei ; None, wenn nicht lesbar."""
    text = _lire_texte(datei)
    if text is None:
        return None
    sprache = (os.environ.get("LANGUAGE") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").split(":")[0].split(".")[0]
    werte, im_eintrag = {}, False
    for zeile in text.splitlines():
        zeile = zeile.strip()
        if zeile.startswith("["):
            im_eintrag = zeile == "[Desktop Entry]"
            continue
        if im_eintrag and "=" in zeile:
            k, v = zeile.split("=", 1)
            werte.setdefault(k.strip(), v.strip())
    name = werte.get("Name[%s]" % sprache) or werte.get("Name[%s]" % sprache.split("_")[0]) or werte.get("Name", "")
    return {"name": name, "exec": werte.get("Exec", ""), "icon": werte.get("Icon", "")} if werte.get("Exec") else None


def standard_dateimanager():
    """Standardprogramm für Ordner (inode/directory) aus den mimeapps.list-Dateien nach XDG, ohne Prozessstart :
    {id, name, exec, icon} oder None. So öffnet DriveDeck Ordner mit dem eingestellten Dateimanager, nicht fest mit Dolphin."""
    cfg, data = _xdg_dirs()
    desk = (os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")[0]).lower()
    listen = []
    for d in cfg:
        if desk:
            listen.append(os.path.join(d, desk + "-mimeapps.list"))
        listen.append(os.path.join(d, "mimeapps.list"))
    for d in data:
        if desk:
            listen.append(os.path.join(d, "applications", desk + "-mimeapps.list"))
        listen.append(os.path.join(d, "applications", "mimeapps.list"))
    for liste in listen:
        abschnitt = ""
        for zeile in (_lire_texte(liste) or "").splitlines():
            zeile = zeile.strip()
            if zeile.startswith("["):
                abschnitt = zeile
                continue
            if abschnitt == "[Default Applications]" and zeile.startswith("inode/directory="):
                for kennung in [k.strip() for k in zeile.split("=", 1)[1].split(";") if k.strip()]:
                    if "drivedeck" in kennung.lower():   # nie sich selbst als Dateimanager aufrufen
                        continue
                    for d in data:
                        eintrag = _desktop_eintrag(os.path.join(d, "applications", kennung))
                        if eintrag:
                            return dict(eintrag, id=kennung)
    return None


def exec_argumente(exec_zeile, pfad):
    """Exec-Zeile einer .desktop-Datei in eine Argumentliste mit dem Pfad : %u/%U/%f/%F werden zum Pfad, andere Feldcodes
    entfallen ; ohne Feldcode wird der Pfad angehängt."""
    try:
        teile = shlex.split(exec_zeile)
    except ValueError:
        return []
    argv, eingesetzt = [], False
    for t in teile:
        if t in ("%u", "%U", "%f", "%F"):
            argv.append(pfad)
            eingesetzt = True
        elif re.fullmatch(r"%[a-zA-Z]", t):
            continue
        else:
            argv.append(t.replace("%%", "%"))
    if argv and not eingesetzt:
        argv.append(pfad)
    return argv


def flatpak_installiert(app_id):
    """Ist diese Flatpak-Anwendung installiert? Erst die exportierte .desktop-Datei (kein Prozessstart),
    dann « flatpak info » (kurz befristet)."""
    for d in (os.path.expanduser("~/.local/share/flatpak"), "/var/lib/flatpak"):
        if os.path.isfile(os.path.join(d, "exports/share/applications", app_id + ".desktop")):
            return True
    if shutil.which("flatpak") is None:
        return False
    try:
        return subprocess.run(["flatpak", "info", app_id], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def befehl_fuer(name):
    """Startbefehl für ein Programm oder None. Scanner : Skanpage nativ, Skanpage als Flatpak, simple-scan, kooka, xsane."""
    if name != "skanpage":
        return [name] if shutil.which(name) else None
    if shutil.which("skanpage"):
        return ["skanpage"]
    if shutil.which("flatpak") and flatpak_installiert("org.kde.skanpage"):
        return ["flatpak", "run", "org.kde.skanpage"]
    for alt in ("simple-scan", "kooka", "xsane"):
        if shutil.which(alt):
            return [alt]
    return None


TRASH_DIR = os.path.expanduser("~/.local/share/Trash")


def papierkorb_info(frist=1.5):
    """(Anzahl, Bytes, vollständig) des Papierkorbs im Persönlichen Ordner. Nur lstat, keine Symlinks verfolgen ; nach « frist »
    Sekunden Abbruch (riesiger Papierkorb) : dann ist « vollständig » False und die Größe ein Mindestwert."""
    ende = time.monotonic() + frist
    anzahl = groesse = 0
    stapel = []
    try:
        with os.scandir(os.path.join(TRASH_DIR, "files")) as it:
            for e in it:
                anzahl += 1
                stapel.append(e)
                if anzahl % 500 == 0 and time.monotonic() > ende:   # auch das Auflisten selbst hat eine Zeitgrenze
                    return anzahl, 0, False
    except OSError:
        return 0, 0, True
    while stapel:
        if time.monotonic() > ende:
            return anzahl, groesse, False
        e = stapel.pop()
        try:
            st = e.stat(follow_symlinks=False)
            groesse += st.st_blocks * 512 if hasattr(st, "st_blocks") else st.st_size
            if e.is_dir(follow_symlinks=False):
                with os.scandir(e.path) as it:
                    for k, sub in enumerate(it):
                        stapel.append(sub)
                        if k % 500 == 499 and time.monotonic() > ende:   # auch ein Ordner mit Millionen Dateien hat eine Grenze
                            return anzahl, groesse, False
        except OSError:
            continue
    return anzahl, groesse, True


def _logo_datei(namen):
    """Pfad der Distributions-Grafik : os-release nennt sie als Symbolname (LOGO=cachyos) ; manche Distributionen legen sie
    lose unter /usr/share/icons oder /usr/share/pixmaps ab, die meisten im Symbolthema (dann findet QML sie über den Namen)."""
    ordner = ("/usr/share/icons", "/usr/share/pixmaps", "/usr/share/icons/hicolor/scalable/apps",
              "/usr/share/icons/hicolor/256x256/apps", os.path.expanduser("~/.local/share/icons"))
    for n in namen:
        for d in ordner:
            for ext in (".svg", ".png"):
                f = os.path.join(d, n + ext)
                if os.path.isfile(f):
                    return f
    return ""


# ---- Kopfkachel des Inspectors : CPU/GPU mit Temperatur, Scheduler, IP, Sitzung. Alles nur Dateien bzw. kurze Aufrufe,
# jede Abfrage einzeln abgesichert : ohne NVIDIA, ohne sched_ext oder ohne Sensor fehlt der Wert einfach.
def cpu_kurzname():
    """« AMD Ryzen 9 5900X 12-Core Processor » -> « Ryzen 9 5900X », « 12th Gen Intel(R) Core(TM) i7-12700K » -> « Core i7-12700K »."""
    try:
        for zeile in (_lire_texte("/proc/cpuinfo") or "").splitlines():
            if zeile.startswith("model name"):
                n = zeile.split(":", 1)[1]
                n = re.sub(r"\((R|TM|tm|r)\)", "", n)
                n = re.sub(r"\s+(CPU\s+)?@.*$", "", n)
                n = re.sub(r"\s+\d+-Core Processor\s*$", "", n)
                n = re.sub(r"\s+(Processor|CPU)\s*$", "", n)
                n = re.sub(r"^\s*\d+(st|nd|rd|th) Gen\s+", "", n)
                n = re.sub(r"^\s*(AMD|Intel)\s+", "", n)
                return re.sub(r"\s+", " ", n).strip()
    except (OSError, IndexError):
        pass
    return ""


def _gpu_kuerzen(n):
    n = n.split("[", 1)[1].split("]", 1)[0] if "[" in n and "]" in n else n
    for weg in ("NVIDIA ", "GeForce ", "Advanced Micro Devices, Inc. ", "AMD/ATI ", "AMD ", "Intel Corporation ", "Intel "):
        n = n.replace(weg, "")
    return re.sub(r"\s+", " ", n).strip()


def gpu_kurzname():
    """Name der (dedizierten) Grafikkarte, gekürzt : « RTX 4080 SUPER ». NVIDIA über nvidia-smi, sonst lspci ; leer, wenn unbekannt."""
    try:
        if shutil.which("nvidia-smi"):
            out = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                                 capture_output=True, text=True, timeout=3).stdout.strip().splitlines()
            if out and out[0].strip():
                return _gpu_kuerzen(out[0])
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        if shutil.which("lspci"):
            out = subprocess.run(["lspci", "-mm"], capture_output=True, text=True, timeout=3).stdout
            karten = []
            for zeile in out.splitlines():
                felder = re.findall(r'"([^"]*)"', zeile)
                if len(felder) >= 3 and felder[0] in ("VGA compatible controller", "3D controller", "Display controller"):
                    karten.append((felder[1], felder[2]))
            karten.sort(key=lambda k: "Intel" in k[0])   # dedizierte Karte vor der integrierten
            if karten:
                return _gpu_kuerzen(karten[0][1])
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


_HWMON_PFADE: dict[str, str] = {}


def _hwmon_pfad(art):
    """Pfad der passenden temp*_input-Datei (einmal gesucht) : art « cpu » (k10temp Tctl, zenpower, coretemp Package) oder « gpu »
    (amdgpu edge, nouveau, xe/i915). Leer, wenn es keinen Sensor gibt."""
    if art in _HWMON_PFADE:
        return _HWMON_PFADE[art]
    namen = ("k10temp", "zenpower", "coretemp", "cpu_thermal") if art == "cpu" else ("amdgpu", "nouveau", "xe", "i915", "radeon")
    gefunden = ""
    for h in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        if (_lire_texte(h + "/name") or "").strip() not in namen:
            continue
        eingaben = sorted(glob.glob(h + "/temp*_input"))
        for e in eingaben:
            label = (_lire_texte(e.replace("_input", "_label")) or "").strip()
            if label in ("Tctl", "Tdie", "edge") or label.startswith("Package"):
                gefunden = e
                break
        if not gefunden and eingaben:
            gefunden = eingaben[0]
        if gefunden:
            break
    _HWMON_PFADE[art] = gefunden
    return gefunden


def _hwmon_wert(art):
    pfad = _hwmon_pfad(art)
    if not pfad:
        return None
    try:
        return int((_lire_texte(pfad) or "").strip()) / 1000.0
    except ValueError:
        return None


def nvidia_temperatur():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=2).stdout.split()
        return float(out[0]) if out else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def scheduler_name():
    """Aktiver CPU-Scheduler : sched_ext-Name (« scx_bpfland ») oder der Standard des Kernels (EEVDF ab 6.6, davor CFS)."""
    try:
        if (_lire_texte("/sys/kernel/sched_ext/state") or "").strip() == "enabled":
            ops = (_lire_texte("/sys/kernel/sched_ext/root/ops") or "").strip()
            if ops:
                name = ops.split("_", 1)[0]
                return name if name.startswith("scx_") else "scx_" + name
    except (OSError, IndexError):
        pass
    try:
        haupt, neben = (int(x) for x in os.uname().release.split(".")[:2])
        return "EEVDF" if (haupt, neben) >= (6, 6) else "CFS"
    except ValueError:
        return "EEVDF"


def lokale_ip():
    """Primäre lokale IPv4-Adresse (die Route ins Netz) ; UDP-« connect » sendet nichts. Leer ohne Netz."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))   # TEST-NET-1 : nur zur Wahl der Schnittstelle
            ip = s.getsockname()[0]
        return "" if ip.startswith("127.") else ip
    except OSError:
        return ""


def sitzungstyp():
    t = os.environ.get("XDG_SESSION_TYPE", "").lower()
    return {"wayland": "Wayland", "x11": "X11", "tty": "TTY"}.get(t, t.capitalize())


def system_info():
    """Schneller Teil (nur Dateien) : Rechnername, Distribution, Version, Kernel und Logo der Distribution."""
    felder = {}
    for ligne in (_lire_texte("/etc/os-release") or "").splitlines():
        k, _, v = ligne.partition("=")
        felder[k] = v.strip().strip('"')
    kennung = felder.get("ID", "linux").lower()
    logo = felder.get("LOGO", "")
    namen = [n for n in (logo, "distributor-logo-" + kennung, kennung + "-logo", kennung) if n]
    u = os.uname()
    return {"host": socket.gethostname(), "os": felder.get("NAME", "Linux"), "osId": kennung,
            "osVersion": felder.get("VERSION_ID") or felder.get("BUILD_ID", ""),
            "kernel": u.release.split("-")[0], "arch": u.machine,
            "logoName": logo or ("distributor-logo-" + kennung), "logoFile": _logo_datei(namen),
            "plasma": "", "installed": 0, "model": pc_modell()}


SYSTEM_CACHE = os.path.join(CACHE_DIR, "system-cache.json")   # langsam ermittelte Systemdaten des letzten Starts
_SYSTEM_CACHE_FELDER = {"plasma": str, "installed": int, "cpuName": str, "gpuName": str}


def charger_cache_system():
    """Plasma-Version, Installationsdatum, CPU- und GPU-Name vom letzten Start : die Zeilen stehen damit im ersten Bild, statt
    nacheinander zu erscheinen und alles darunter zu verschieben. Im Hintergrund werden sie bei jedem Start neu gelesen."""
    try:
        with open(SYSTEM_CACHE, encoding="utf-8") as f:
            daten = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(daten, dict):
        return {}
    return {k: daten[k] for k, art in _SYSTEM_CACHE_FELDER.items() if type(daten.get(k)) is art}


def sauver_cache_system(info):
    neu = {k: info[k] for k in _SYSTEM_CACHE_FELDER if k in info}
    if neu == charger_cache_system():
        return
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        schreibe_atomar(SYSTEM_CACHE, json.dumps(neu, ensure_ascii=False))
    except OSError as e:
        print("[drivedeck] system information cache:", e)


def system_info_spaeter():
    """Langsamer Teil (zwei kurze Programmaufrufe, im Hintergrund) : Plasma-Version und Zeitpunkt der Installation (ungefähr :
    das älteste Geburtsdatum von /etc/machine-id und /, soweit das Dateisystem es kennt)."""
    plasma = ""
    if shutil.which("plasmashell"):
        m = re.search(r"(\d+\.\d+[\d.]*)", _ausgabe(["plasmashell", "--version"], timeout=4))
        plasma = m.group(1) if m else ""
    zeiten = []
    if shutil.which("stat"):
        for pfad in ("/etc/machine-id", "/"):
            t = _ausgabe(["stat", "-c", "%W", pfad], timeout=3).strip()
            if t.isdigit() and int(t) > 0:
                zeiten.append(int(t))
    return {"plasma": plasma, "installed": min(zeiten) if zeiten else 0}


def host_reachable(host, port=445, timeout=0.8):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


_ADRESSEN: dict[str, tuple[float, frozenset[str]]] = {}   # Host -> (gültig bis (monotonic), IP-Adressen)
_ADRESSEN_LAEUFT: set[str] = set()
_ADRESSEN_SPERRE = threading.Lock()


def host_adressen(host, timeout=1.0):
    """IP-Adressen eines Hosts (getaddrinfo), höchstens timeout s gewartet und 5 min gemerkt (Fehlschlag 1 min).
    Nur aus Hintergrund-Threads aufrufen. Eine IP-Adresse ergibt sich selbst ; hängt die Auflösung, wird für denselben
    Host kein zweiter Versuch gestartet, solange der erste läuft."""
    h = (host or "").strip().strip("[]").lower()
    if not h:
        return frozenset()
    try:
        return frozenset({str(ipaddress.ip_address(h.split("%")[0]))})
    except ValueError:
        pass
    lu = _ADRESSEN.get(h)
    if lu and time.monotonic() < lu[0]:
        return lu[1]
    with _ADRESSEN_SPERRE:
        if h in _ADRESSEN_LAEUFT:
            return lu[1] if lu else frozenset()
        _ADRESSEN_LAEUFT.add(h)
    gefunden: list[str] = []

    def aufloesen():
        try:
            gefunden.extend(str(ai[4][0]).split("%")[0] for ai in socket.getaddrinfo(h, None))
        except (OSError, UnicodeError):
            pass
        finally:
            _ADRESSEN_LAEUFT.discard(h)
    t = threading.Thread(target=aufloesen, daemon=True)
    t.start()
    t.join(timeout)
    adressen = frozenset(gefunden) if not t.is_alive() else frozenset()
    _ADRESSEN[h] = (time.monotonic() + (300 if adressen else 60), adressen)
    return adressen


def freigabe_teile(device):
    """(Host, Freigabe) eines SMB-Geräts « //host/freigabe[/unterordner] » ; ("", "") für alles andere."""
    d = (device or "").strip()
    if not d.startswith("//"):
        return "", ""
    host, _, rest = d[2:].partition("/")
    return host, rest.strip("/").split("/")[0]


def gleiche_freigabe(loc, device):
    """Gehört der eingehängte SMB-Pfad zu diesem gespeicherten Netzwerkort ? Gleiche Freigabe (ohne Groß-/Kleinschreibung)
    und derselbe Server : als Text oder über gemeinsame IP-Adressen (per IP eingehängt, unter dem Namen gespeichert, oder umgekehrt)."""
    host, freigabe = freigabe_teile(device)
    if not host or freigabe.lower() != str(loc.get("share", "")).strip("/").lower():
        return False
    ziel = str(loc.get("host", "")).strip().lower()
    if host.lower() == ziel:
        return True
    return bool(host_adressen(host) & host_adressen(ziel))


def umount_braucht_root(meldung):
    """Scheitert umount nur an fehlenden Rechten (kein « user »-Eintrag in /etc/fstab) ?"""
    m = (meldung or "").lower()
    return any(t in m for t in ("must be superuser", "only root", "operation not permitted", "permission denied",
                                 "not permitted"))


def desktop_benachrichtigung(titel, text):
    """Desktop-Benachrichtigung : notify-send, sonst direkt über D-Bus (org.freedesktop.Notifications, busctl).
    Blockiert kurz : nur aus Hintergrund-Threads aufrufen. True, wenn einer der Wege angenommen wurde."""
    versuche = (["notify-send", "--app-name=DriveDeck", "--icon=drivedeck", titel, text],
                ["busctl", "--user", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                 "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", "DriveDeck", "0", "drivedeck", titel, text,
                 "0", "0", "-1"])
    for argv in versuche:
        try:
            if subprocess.run(argv, capture_output=True, text=True, timeout=10).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def build_network_list():
    """Partages montés + emplacements ajoutés par l'utilisateur (avec leur disponibilité).
    Appelée dans un thread : un serveur qui ne répond pas ne doit pas figer la fenêtre.
    Les emplacements sont sondés en parallèle : un serveur éteint ne retarde pas les autres."""
    mounts = list_network_mounts()

    def entree(loc):
        key = ("//%s/%s" % (loc["host"], loc["share"])).lower()
        label = nom_emplacement(loc)
        url = net_url(loc)
        m = next((x for x in mounts if x["device"].lower().rstrip("/") == key), None) \
            or next((x for x in mounts if gleiche_freigabe(loc, x["device"])), None)   # IP ↔ Name : erst ohne DNS, dann aufgelöst
        if m:
            entry = dict(m)
            entry.update({"label": label, "available": True, "mounted": True,
                          "configured": True, "url": url})
            return entry
        ok = host_reachable(loc["host"])
        esp = net_espace(loc) if (ok and loc.get("retenir")) else None
        return {
            "label": label, "mountpoint": url, "device": "//%s/%s" % (loc["host"], loc["share"]),
            "fstype": "smb", "total": esp[0] if esp else 0, "used": esp[1] if esp else 0,
            "free": esp[2] if esp else 0,
            "icon": disk_icon(["folder-network", "network-server",
                               "network-workgroup", "folder-remote"]),
            "isKey": False, "isUsb": False, "isNetwork": True,
            "freeText": (tr("{free} free of {total}").format(free=taille(esp[2]), total=taille(esp[0])) if esp
                         else (tr("Available") if ok else tr("Not connected"))),
            "freeShort": tr("{free} free").format(free=taille(esp[2])) if esp else "",
            "available": ok, "mounted": False, "configured": True, "url": url,
        }

    locs = load_net_locations()
    result = []
    if locs:
        from concurrent.futures import ThreadPoolExecutor   # lädt logging/inspect mit (~12 ms) : nicht beim Start
        with ThreadPoolExecutor(max_workers=min(8, len(locs))) as pool:
            result = list(pool.map(entree, locs))
    used = {e["mountpoint"] for e in result if e["mounted"]}
    for m in mounts:
        if m["mountpoint"] not in used:
            entry = dict(m)
            entry.update({"available": True, "mounted": True, "configured": False,
                          "url": ""})
            result.append(entry)
    return result


DISK_CACHE = os.path.join(CACHE_DIR, "disques-cache.json")   # Laufwerke sofort beim Start anzeigen
NET_CACHE = os.path.join(CACHE_DIR, "reseau-cache.json")   # reseauCache


def charger_cache_reseau():
    """Dernier état connu des emplacements réseau, pour les afficher sans attendre (liste vide si absent)."""
    try:
        with open(NET_CACHE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and all(isinstance(x, dict) for x in data):
            return data
    except (OSError, ValueError):
        pass
    return []


def charger_cache_disques():
    try:
        with open(DISK_CACHE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and all(isinstance(x, dict) and "mountpoint" in x for x in data):
            return data
    except (OSError, ValueError):
        pass
    return []


_DISQUES_ECRIT: str | None = None
_DISQUES_STAND = [None, 0.0]   # (Signatur ohne Füllstände, Zeitpunkt) des letzten Schreibens


def enregistrer_cache_disques(liste):
    """Füllstände ändern sich ständig ; sie werden höchstens einmal pro Minute gespeichert, eine geänderte Liste
    (Stick ein-/ausgesteckt) sofort. Spart bei laufendem Programm fast alle Schreibzugriffe auf die SSD."""
    global _DISQUES_ECRIT
    try:
        contenu = json.dumps(liste)
        if contenu == _DISQUES_ECRIT:
            return
        sig = json.dumps([{k: v for k, v in d.items() if k not in ("used", "free", "total")} for d in liste])
        if sig == _DISQUES_STAND[0] and time.monotonic() - _DISQUES_STAND[1] < 60:
            return
        os.makedirs(os.path.dirname(DISK_CACHE), exist_ok=True)
        schreibe_atomar(DISK_CACHE, contenu)
        _DISQUES_ECRIT = contenu
        _DISQUES_STAND[0], _DISQUES_STAND[1] = sig, time.monotonic()
    except (OSError, TypeError, ValueError):
        pass


_RESEAU_ECRIT: str | None = None   # cachesEcriture : dernier contenu écrit, pour ne réécrire que si la liste change


def enregistrer_cache_reseau(liste):
    global _RESEAU_ECRIT
    try:
        contenu = json.dumps(liste)
        if contenu == _RESEAU_ECRIT:
            return
        os.makedirs(os.path.dirname(NET_CACHE), exist_ok=True)
        schreibe_atomar(NET_CACHE, contenu)
        _RESEAU_ECRIT = contenu
    except (OSError, TypeError, ValueError):
        pass


PRN_CACHE = os.path.join(CACHE_DIR, "imprimantes-cache.json")   # imprimantesCache


def charger_cache_imprimantes():
    """Dernier état connu des imprimantes, pour les afficher sans attendre (liste vide si absent ou invalide)."""
    try:
        with open(PRN_CACHE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and all(isinstance(x, dict) and "key" in x and "label" in x for x in data):
            return data
    except (OSError, ValueError):
        pass
    return []


_PRN_ECRIT: str | None = None   # cachesEcriture


def enregistrer_cache_imprimantes(liste):
    global _PRN_ECRIT
    try:
        contenu = json.dumps(liste)
        if contenu == _PRN_ECRIT:
            return
        os.makedirs(os.path.dirname(PRN_CACHE), exist_ok=True)
        schreibe_atomar(PRN_CACHE, contenu)
        _PRN_ECRIT = contenu
    except (OSError, TypeError, ValueError):
        pass


IPPTOOL_TEST = "/usr/share/cups/ipptool/get-printer-attributes.test"   # imprimantesEncre


def libelle_connexion(uri):
    """Connexion lisible : « détectée automatiquement » pour une imprimante trouvée sur le réseau local."""
    if uri.startswith("implicitclass:") or "._ipp" in uri or "._print" in uri:
        return tr("Detected automatically on the network")
    if uri.startswith("usb:"):   # imprimantesUsb : sans le numéro de série
        return tr("Connected via USB")
    return uri


_ENCRE_CACHE = {}


def niveaux_encre(nom, cible=None):
    """Niveaux d'encre : d'abord ceux que l'imprimante donne directement, sinon ceux que CUPS connaît. Gardés 20 s."""   # encreDirecte
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", nom):
        return []
    memo = _ENCRE_CACHE.get(nom)
    if memo and time.time() - memo[0] < 20:
        return memo[1]
    # Erst den Drucker selbst fragen : die Werte, die CUPS zur Warteschlange führt, stammen aus dem letzten Auftrag bzw. einem
    # Treiber und können veraltet oder falsch sein (z. B. 60 / 0 / 0 / ? statt 99 / 26 / 23 / 24). CUPS ist nur der Rückfall.
    res = []
    if cible and cible[1] == 631:
        res = _encre_url("ipp://%s:%d/ipp/print" % (cible[0], cible[1]))
    if not res:
        res = _encre_url("ipp://localhost/printers/" + nom)
    _ENCRE_CACHE[nom] = (time.time(), res)
    return res


_COULEURS_ENCRE = (("cyan", "#00B8E6"), ("magenta", "#E6007E"), ("yellow", "#FFD500"), ("black", "#222222"),
                   ("schwarz", "#222222"), ("gelb", "#FFD500"), ("noir", "#222222"), ("jaune", "#FFD500"),
                   ("gray", "#808080"), ("grey", "#808080"), ("red", "#E53935"), ("green", "#43A047"), ("blue", "#1E88E5"),
                   ("orange", "#FB8C00"))


_ENCRE_REIN = {"#00FFFF": "#00B8E6", "#FF00FF": "#E6007E", "#FFFF00": "#FFD500", "#FF0000": "#E53935",
               "#00FF00": "#43A047", "#0000FF": "#1E88E5"}


def couleur_encre(valeur, nom=""):
    """Farbe einer Patrone : « #RRGGBB » oder (PWG-Standard) ein Farbname wie « cyan » ; Canon, Brother, HP usw. melden
    je nach Modell das eine oder das andere. Sonst Rückgriff auf ein Farbwort im Patronennamen, zuletzt Grau."""
    v = (valeur or "").strip().strip('"')
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
        # reine RGB-Primärfarben (viele Drucker melden #00FFFF usw.) auf gedämpfte Drucktöne legen : grelles Cyan/Magenta/Gelb
        # sticht aus der Oberfläche heraus, reines Gelb ist auf hellem Grund praktisch unsichtbar
        return _ENCRE_REIN.get(v.upper(), v)
    for text in (v, nom or ""):
        t = text.lower()
        for wort, hexa in _COULEURS_ENCRE:
            if wort in t:
                return hexa
    return "#808080"


def _encre_url(url):
    """Niveaux d'encre lus à cette adresse IPP : [{name, color, level, low}]. Liste vide si inconnus ou si ipptool est absent."""
    if not os.path.isfile(IPPTOOL_TEST):
        return []
    env = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")
    try:
        out = subprocess.run(["ipptool", "-tv", url, IPPTOOL_TEST],
                             capture_output=True, text=True, timeout=5, env=env).stdout
    except Exception:
        return []

    def champ(cle):
        m = re.search(r"^\s*" + cle + r" \([^)]*\) = (.*)$", out, re.M)
        return [x.strip() for x in m.group(1).split(",")] if m else []

    noms, niveaux, couleurs = champ("marker-names"), champ("marker-levels"), champ("marker-colors")
    bas, types = champ("marker-low-levels"), champ("marker-types")
    res = []
    for i, n in enumerate(noms):
        try:
            niveau = int(niveaux[i])
        except (IndexError, ValueError):
            continue
        if niveau < 0 or niveau > 100 or (i < len(types) and "waste" in types[i]):
            continue
        try:
            seuil = int(bas[i])
        except (IndexError, ValueError):
            seuil = 0
        if seuil <= 0:   # der Drucker nennt keine eigene « fast leer »-Marke (marker-low-levels) : 10 %
            seuil = TINTE_SCHWELLE
        couleur = couleur_encre(couleurs[i] if i < len(couleurs) else "", n)
        # « low » ist die eine Regel für Karte, Tooltip, Inspector und Dialog (QML liest nur dieses Feld)
        res.append({"name": tinte_name(n), "color": couleur, "level": niveau, "low": niveau <= seuil})
    return res


TINTE_SCHWELLE = 10   # Warnschwelle in %, wenn der Drucker keine eigene meldet
# Reihenfolge zählt : « photo black » vor « black », « light cyan » vor « cyan »
_TINTEN_NAMEN = (("photo black", "Photo black"), ("matte black", "Matte black"), ("light cyan", "Light cyan"),
                 ("light magenta", "Light magenta"), ("light black", "Light gray"), ("light gray", "Light gray"),
                 ("light grey", "Light gray"), ("black", "Black"), ("cyan", "Cyan"), ("magenta", "Magenta"),
                 ("yellow", "Yellow"), ("gray", "Gray"), ("grey", "Gray"))


def tinte_name(roh):
    """Lesbarer, übersetzter Patronenname per Teilstring : « Photo Black ink » -> « Fotoschwarz », « Black Toner
    Cartridge » -> « Schwarz (Toner) » ; unbekannte Namen (z. B. « Chroma Optimizer ») bleiben, wie der Drucker sie meldet."""
    klein = (roh or "").lower()
    for teil, name in _TINTEN_NAMEN:
        if teil in klein:
            text = tr(name)
            return tr("{ink} (toner)").replace("{ink}", text) if "toner" in klein else text
    return roh


PRN_CONNUES = os.path.join(CONFIG_DIR, "imprimantes.json")   # imprimantesConnues
_PRN_CONNUES_ECRIT: list[str | None] = [None]
_PRN_ESSAI = {}
DRUCKER_MAX_FEHLER = 3                    # so viele Fehlversuche in Folge, bis ein Netzwerkdrucker grau wird
_DRUCKER_FEHLER: dict[str, int] = {}      # Druckername -> Fehlversuche in Folge
_DRUCKER_TINTEN: dict[str, list] = {}     # Druckername -> letzte gelesene Tintenstände (für die Zeit eines Aussetzers)
_DRUCKER_FEHLER_SPERRE = threading.Lock()   # sonde() läuft je Drucker in einem eigenen Thread


def charger_imprimantes_connues():
    """Imprimantes déjà vues : {nom de file: {label, device, default, addr, port}} (vide si absent ou invalide)."""
    try:
        with open(PRN_CONNUES, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and all(isinstance(v, dict) for v in data.values()):
            return data
    except (OSError, ValueError):
        pass
    return {}


def enregistrer_imprimantes_connues(donnees):
    contenu = json.dumps(donnees, sort_keys=True)
    if contenu == _PRN_CONNUES_ECRIT[0]:
        return
    try:
        os.makedirs(os.path.dirname(PRN_CONNUES), exist_ok=True)
        schreibe_atomar(PRN_CONNUES, contenu)
        _PRN_CONNUES_ECRIT[0] = contenu
    except OSError:
        pass


def oublier_imprimante(nom):
    donnees = charger_imprimantes_connues()
    if nom in donnees:
        del donnees[nom]
        enregistrer_imprimantes_connues(donnees)


def cible_uri(uri):
    """(hôte, port) lu dans l'adresse d'une file réseau classique, sinon None (USB, file automatique, etc.)."""
    m = re.match(r"^(ipps?|https?|socket|lpd)://([^/:@]+)(?::(\d+))?", uri)
    if not m:
        return None
    defaut = {"ipp": 631, "ipps": 631, "http": 80, "https": 443, "socket": 9100, "lpd": 515}[m.group(1)]
    return m.group(2), int(m.group(3) or defaut)


def cle_service(uri):   # imprimantesDnssd
    """Nom d'annonce lu dans une adresse dnssd://… (sous la forme comparable), sinon None."""
    m = re.match(r"^dnssd://(.+?)\._(?:ipps?|printer)\._tcp\.local\.?/", uri)
    if not m:
        return None
    from urllib.parse import unquote
    return re.sub(r"[^A-Za-z0-9]+", "_", unquote(m.group(1)))


def adresse_avahi(nom, avait_adresse, cle=None):
    """(adresse IPv4, port) de l'imprimante annoncée sur le réseau sous ce nom de file, ou None.
    Au plus un essai toutes les 30 s (120 s si on connaissait déjà une adresse), car la recherche peut durer."""
    maintenant = time.time()
    if maintenant - _PRN_ESSAI.get(nom, 0) < (120 if avait_adresse else 30):
        return None
    _PRN_ESSAI[nom] = maintenant
    try:
        out = subprocess.run(["avahi-browse", "-rpt", "_ipp._tcp"], capture_output=True, text=True,
                             timeout=8).stdout
    except subprocess.TimeoutExpired as e:
        out = e.stdout or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
    except Exception:
        return None
    for ligne in out.splitlines():
        p = ligne.split(";")
        if len(p) < 9 or p[0] != "=" or p[2] != "IPv4":
            continue
        service = re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1))), p[3])
        if re.sub(r"[^A-Za-z0-9]+", "_", service) == (cle or nom):
            try:
                return p[7], int(p[8])
            except ValueError:
                continue
    return None


def imprimante_repond(adresse, port):
    try:
        with socket.create_connection((adresse, port), timeout=1.5):
            return True
    except OSError:
        return False


_LPSTAT_V = {"zeit": -100.0, "text": ""}


def list_printers():
    """Imprimantes CUPS : [{key, label, name, icon, statusText, device}]. Liste vide si aucune ou si CUPS est absent."""   # imprimantesInfo
    env = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")
    try:
        out = subprocess.run(["lpstat", "-p", "-d", "-v"], capture_output=True, text=True,
                             timeout=5, env=env).stdout
        _LPSTAT_V["zeit"], _LPSTAT_V["text"] = time.monotonic(), out   # cartes_scanners braucht dieselben « device for »-Zeilen
    except Exception:
        return []
    defaut = ""
    uris = {}
    etats = {}
    ordre = []
    for ligne in out.splitlines():
        m = re.match(r"^system default destination: (\S+)", ligne)
        if m:
            defaut = m.group(1)
            continue
        m = re.match(r"^device for (\S+): (.*)$", ligne)
        if m:
            uris[m.group(1)] = re.sub(r"//[^/@]*@", "//", m.group(2).strip())
            continue
        m = re.match(r"^printer (\S+) (.*)$", ligne)
        if m:
            nom, reste = m.group(1), m.group(2)
            if "disabled" in reste:
                etat = tr("Offline")
            elif "now printing" in reste:
                etat = tr("Printing")
            else:
                etat = tr("Ready")
            etats[nom] = etat
            ordre.append(nom)
    connues = charger_imprimantes_connues()
    res = []
    vus = set(ordre)

    def sonde(nom):
        """Joignabilité et niveaux d'encre d'une imprimante (lent si elle est éteinte : un thread par file)."""
        uri = uris.get(nom, "")
        fiche = dict(connues.get(nom, {}))
        injoignable = False
        cible = None
        if not uri.startswith("usb:"):
            cible = cible_uri(uri)
            if cible is None and fiche.get("addr"):
                cible = (fiche["addr"], fiche.get("port", 631))
            ok = None
            if cible is not None:
                ok = imprimante_repond(*cible)
            if (ok is not True) and cible_uri(uri) is None:
                trouvee = adresse_avahi(nom, cible is not None, cle_service(uri))
                if trouvee:
                    cible = trouvee
                    ok = imprimante_repond(*cible)
            if cible is not None and cible_uri(uri) is None:
                fiche["addr"], fiche["port"] = cible
            injoignable = (cible is not None and ok is False)
        # WLAN-Entprellung : erst nach DRUCKER_MAX_FEHLER Fehlversuchen in Folge « offline » (ein Drucker, der aufwacht,
        # oder ein kurzer WLAN-Aussetzer lässt die Karte nicht flackern) ; bis dahin bleiben die letzten Tintenstände stehen
        with _DRUCKER_FEHLER_SPERRE:
            fehler = _DRUCKER_FEHLER[nom] = (_DRUCKER_FEHLER.get(nom, 0) + 1) if injoignable else 0
            alte_tinten = _DRUCKER_TINTEN.get(nom)
        nur_aussetzer = injoignable and fehler < DRUCKER_MAX_FEHLER
        injoignable = injoignable and not nur_aussetzer
        etat = tr("Offline") if injoignable else etats[nom]
        texte = etat + ((" · " + tr("Default")) if nom == defaut else "")
        peripherique = libelle_connexion(uri)
        fiche.update({"label": nom.replace("_", " "), "device": peripherique, "default": nom == defaut})
        carte = {"key": "printer:" + nom, "label": nom.replace("_", " "), "name": nom,
                 "uri": re.sub(r"//[^/@]*@", "//", uri or ""),   # Zugangsdaten in der Adresse (smb://user:pass@…) nie anzeigen
                 "icon": disk_icon(["printer"]), "statusText": texte,
                 "device": peripherique,
                 "inks": [] if injoignable else ((alte_tinten or []) if nur_aussetzer else niveaux_encre(nom, cible)),
                 "offline": injoignable, "absent": False}
        if not injoignable and not nur_aussetzer:
            with _DRUCKER_FEHLER_SPERRE:
                _DRUCKER_TINTEN[nom] = carte["inks"]
        return nom, fiche, carte

    if ordre:
        from concurrent.futures import ThreadPoolExecutor   # lädt logging/inspect mit (~12 ms) : nicht beim Start
        with ThreadPoolExecutor(max_workers=min(6, len(ordre))) as pool:
            for nom, fiche, carte in pool.map(sonde, ordre):
                connues[nom] = fiche
                res.append(carte)
    for nom, fiche in list(connues.items()):
        if nom in vus:
            continue
        texte = tr("Offline") + ((" · " + tr("Default")) if fiche.get("default") else "")
        res.append({"key": "printer:" + nom, "label": fiche.get("label") or nom.replace("_", " "), "name": nom,
                    "icon": disk_icon(["printer"]), "statusText": texte,
                    "device": fiche.get("device", ""), "inks": [], "offline": True, "absent": True})
    enregistrer_imprimantes_connues(connues)
    return res


_PERIPH_ETAT = [None, []]   # peripheriquesInfo : dernière liste lue (relue seulement si /proc/bus/input/devices change)
_PERIPH_TYPES = [("ID_INPUT_TOUCHPAD", "touchpad", "Touchpad", "input-touchpad"),
                 ("ID_INPUT_TABLET", "tablet", "Graphics tablet", "input-tablet"),
                 ("ID_INPUT_KEYBOARD", "keyboard", "Keyboard", "input-keyboard"),
                 ("ID_INPUT_MOUSE", "mouse", "Mouse", "input-mouse"),
                 ("ID_INPUT_JOYSTICK", "gamepad", "Game controller", "input-gaming")]
_PERIPH_ORDRE = {"keyboard": 0, "mouse": 1, "touchpad": 2, "tablet": 3, "gamepad": 4}


def list_peripheriques():
    """Claviers, souris, pavés tactiles, tablettes et manettes : mêmes champs que les imprimantes, plus indicator=True."""
    try:
        with open("/proc/bus/input/devices", encoding="utf-8", errors="replace") as f:
            signature = f.read()
    except OSError:
        return []
    if signature == _PERIPH_ETAT[0]:
        return _PERIPH_ETAT[1]
    try:
        out = subprocess.run(["udevadm", "info", "--export-db"], capture_output=True, text=True,
                             timeout=8).stdout
    except Exception:
        return []
    trouves = {}
    for bloc in out.split("\n\n"):
        lignes = bloc.splitlines()
        if not lignes or not re.match(r"^P: .*/input/input\d+$", lignes[0]):
            continue
        chemin = lignes[0][3:]
        if chemin.startswith("/devices/virtual/input/"):
            continue
        props = {}
        for ligne in lignes[1:]:
            if ligne.startswith("E: ") and "=" in ligne:
                cle, valeur = ligne[3:].split("=", 1)
                props[cle] = valeur.strip().strip('"')
        nom = props.get("NAME", "").strip()
        if not nom:
            continue
        if "/usb" in chemin:
            connexion = "USB"
        elif "/uhid/0005:" in chemin or "/bluetooth" in chemin:
            connexion = "Bluetooth"
        elif "/serio" in chemin or "/i8042" in chemin:
            connexion = tr("Built-in")
        else:
            connexion = ""
        m = re.search(r"(usb\d+/[\d.-]+)/", chemin)
        b = re.search(r"/uhid/(0005:[0-9A-Fa-f]{4}:[0-9A-Fa-f]{4})\.", chemin)
        groupe = m.group(1) if m else ("bt:" + b.group(1) if b else chemin)
        for propriete, genre, texte, icone in _PERIPH_TYPES:
            if props.get(propriete) == "1":
                cle = (groupe, genre)
                if cle not in trouves or len(nom) < len(trouves[cle]["name"]):
                    trouves[cle] = {"key": "device:" + chemin, "label": nom, "name": nom,
                                    "icon": disk_icon([icone]),
                                    "statusText": tr(texte) + ((" · " + connexion) if connexion else ""),
                                    "device": "", "inks": [], "indicator": True, "kind": genre, "_genre": genre}
                break
    # peripheriquesSouris : le « clavier » d'une souris (nom = nom de la souris + « Keyboard ») n'est pas un vrai clavier
    for (groupe, genre), d in list(trouves.items()):
        if genre == "keyboard" and any(g == groupe and gen == "mouse" and d["name"].startswith(s["name"])
                                       for (g, gen), s in trouves.items()):
            del trouves[(groupe, genre)]
    liste = sorted(trouves.values(), key=lambda d: (_PERIPH_ORDRE[d["_genre"]], d["label"]))
    for d in liste:
        del d["_genre"]
    _PERIPH_ETAT[0], _PERIPH_ETAT[1] = signature, liste
    return liste


# scannersInfo : scanners trouvés par SANE (scanimage -L). La recherche réseau dure ~10 s :
# elle tourne en arrière-plan (au démarrage puis toutes les 10 minutes) et le dernier résultat est gardé
# en cache. Sécurité : un scanner RÉSEAU n'est affiché que s'il correspond à une imprimante installée
# sur ce PC (même nom de modèle) ; les scanners des autres sur le même Wi-Fi restent cachés.
SCAN_CACHE = os.path.join(CACHE_DIR, "scanners-cache.json")
_SCAN_TYPE = re.compile(r"\s+(?:(?:flatbed|platen|sheetfed|sheet-fed|adf|film|handheld)\s+)?scanner$"
                        r"|\s+multi-function peripheral$|\s+all-in-one$", re.I)


def _norme(s):
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def detecter_scanners():
    """[{device, model, network}] d'après scanimage -L ; None si la recherche a échoué (on garde l'ancien résultat)."""
    if not shutil.which("scanimage"):
        return None   # absent : pas de série d'essais rapides, on garde l'ancien résultat
    try:
        out = subprocess.run(["scanimage", "-L"], capture_output=True, text=True, timeout=45).stdout
    except Exception:
        return None
    res = []
    for ligne in out.splitlines():
        m = re.search(r"device [`'](.+?)' is an? (.+)$", ligne.strip())   # la page HTML de certaines imprimantes peut précéder
        if not m:
            continue
        device, desc = m.group(1), m.group(2).strip()
        ip = scanner_ip(device, desc)   # vor dem Kürzen : « ip=… » steht nur in der Beschreibung des airscan-Treibers
        desc = re.sub(r"\s+ip=\S+$", "", re.sub(r"^(?:eSCL|WSD)\s+", "", desc))   # forme du pilote airscan
        backend = device.split(":", 1)[0].lower()
        if backend in ("v4l", "test", "pixma_test") or desc.lower().endswith("virtual device"):
            continue   # webcams et périphériques de test vus par SANE : pas des scanners
        model = _SCAN_TYPE.sub("", desc).strip() or desc
        # « epson2:net:192.168.1.20 » ist ebenfalls ein Netzwerkscanner (nicht USB)
        res.append({"device": device, "model": model, "ip": ip,
                    "network": backend in ("escl", "airscan", "net") or "://" in device or ":net:" in device})
    return scanner_zusammenfassen(res)


def scanner_ip(device, desc=""):
    """Adresse eines Netzwerkscanners aus « ip=… » (airscan), « http(s)://<Adresse> » (escl) oder « :net:<Adresse> »
    (epson2 und andere SANE-Treiber) ; leer, wenn keine erkennbar ist."""
    for quelle, muster in ((desc, r"\bip=\[?([0-9A-Fa-f:.]+?)\]?(?:\s|$)"),
                           (device, r"://\[?([0-9A-Fa-f:.]+?)\]?(?::\d+)?(?:/|$)"),
                           (device, r":net:([0-9A-Za-z.:-]+)$")):
        m = re.search(muster, quelle or "")
        if m and re.search(r"\d", m.group(1)):
            return m.group(1).lower()
    return ""


def scanner_modellkern(model):
    """Vergleichbarer Kern eines Scannernamens : ohne Quellenliste (« platen,adf »), « Series » und Satzzeichen.
    « Epson WF-4830 Series platen,adf » und « EPSON WF-4830 Series » ergeben beide « epsonwf4830 »."""
    name = model or ""
    teile = name.rsplit(" ", 1)
    if len(teile) == 2 and all(q.strip().lower() in _SCAN_QUELLEN for q in teile[1].split(",") if q.strip()):
        name = teile[0]
    name = re.sub(r"\s+series$", "", name.strip(), flags=re.I)
    return _norme(name)


def _scanner_rang(s, gefunden=None):
    """Welcher Eintrag eines doppelt gesehenen Scanners die Karte stellt : erst einer mit Quellenliste (wird zu
    « Flachbett & ADF »), dann eine eSCL/HTTP-Adresse statt eines Treiber-Namens, dann ein gerade gefundener.
    (Ein Netzwerkscanner übernimmt seinen Zustand ohnehin vom Drucker, nicht von der Suche.)"""
    hat_quellen = scanner_anzeigename(s.get("model", "")) != s.get("model", "")
    escl = s.get("device", "").split(":", 1)[0].lower() == "escl" or "://" in s.get("device", "")
    return (hat_quellen, escl, gefunden is None or s.get("device") in gefunden)


def scanner_zusammenfassen(liste, gefunden=None):
    """Dasselbe Gerät, von mehreren Treibern gemeldet (escl, airscan, epson2 …), wird EINE Karte : gleiche Adresse
    oder gleicher Modellkern. Reihenfolge bleibt die der ersten Meldung ; die Karte stellt der beste Eintrag."""
    gruppen = []   # [[ips], [kerne], bester Eintrag]
    for s in liste:
        ip, kern = s.get("ip") or scanner_ip(s.get("device", "")), scanner_modellkern(s.get("model", ""))
        g = next((g for g in gruppen if (ip and ip in g[0]) or (len(kern) >= 4 and kern in g[1])), None)
        if g is None:
            gruppen.append([{ip} - {""}, {kern} - {""}, s])
            continue
        if ip:
            g[0].add(ip)
        if kern:
            g[1].add(kern)
        if _scanner_rang(s, gefunden) > _scanner_rang(g[2], gefunden):
            g[2] = s
    return [g[2] for g in gruppen]


def charger_cache_scanners():
    try:
        with open(SCAN_CACHE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list) and all(isinstance(x, dict) and "device" in x and "model" in x for x in data):
            return data
    except (OSError, ValueError):
        pass
    return []


def enregistrer_cache_scanners(liste):
    try:
        os.makedirs(os.path.dirname(SCAN_CACHE), exist_ok=True)
        schreibe_atomar(SCAN_CACHE, json.dumps(liste))
    except (OSError, TypeError, ValueError):
        pass


_SCAN_QUELLEN = {"platen": "Flatbed", "flatbed": "Flatbed", "adf": "ADF", "adf-duplex": "ADF duplex", "duplex": "Duplex",
                 "sheetfed": "Sheet feeder", "sheet-fed": "Sheet feeder", "film": "Film"}


def scanner_anzeigename(modell):
    """« Epson WF-4830 Series platen,adf » -> « Epson WF-4830 (Flachbett & ADF) » : rohe eSCL/SANE-Quellenliste lesbar machen.
    Ohne erkennbare Quellen bleibt der Name unverändert."""
    teile = modell.rsplit(" ", 1)
    if len(teile) != 2:
        return modell
    quellen = [q.strip().lower() for q in teile[1].split(",")]
    if not quellen or not all(q in _SCAN_QUELLEN for q in quellen):
        return modell
    name = re.sub(r"\s+Series$", "", teile[0].strip(), flags=re.I)
    namen = []
    for q in quellen:
        t = tr(_SCAN_QUELLEN[q])
        if t not in namen:
            namen.append(t)
    return "%s (%s)" % (name, " & ".join(namen))


def cartes_scanners(scanners, trouves, imprimantes):
    """Cartes des scanners à afficher. scanners : dernière liste connue ; trouves : appareils vus à la
    dernière recherche (les autres sont « hors ligne ») ; imprimantes : cartes des imprimantes installées."""
    noms = {}   # nom comparable -> l'imprimante est-elle hors ligne ?
    for d in imprimantes:
        if d.get("indicator") or d.get("scanner"):
            continue
        for s in (d.get("name"), d.get("label")):
            if _norme(s):
                noms[_norme(s)] = bool(d.get("offline"))
    try:   # nom d'annonce réseau des files dnssd://… (« EPSON XP-540 Series »)
        if time.monotonic() - _LPSTAT_V["zeit"] < 10:   # eben erst im selben Zyklus gelesen : kein zweiter Prozess
            out = _LPSTAT_V["text"]
        else:
            out = subprocess.run(["lpstat", "-v"], capture_output=True, text=True, timeout=5,
                                 env=dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")).stdout
        for m in re.finditer(r"^device for (\S+): dnssd://([^/]+?)\._(?:ipps?|printer)\._tcp", out, re.M):
            from urllib.parse import unquote
            hors = next((v for n, v in noms.items() if n == _norme(m.group(1))), False)
            noms[_norme(unquote(m.group(2)))] = hors
    except Exception:
        pass
    res = []
    for s in scanners:
        cle = _norme(s["model"])
        lies = [hors for n, hors in noms.items() if len(n) >= 6 and (cle in n or n in cle)]
        if s.get("network") and not lies:
            continue
        # scannerVeille : un scanner réseau suit l'état de son imprimante (relu toutes les 3 s), pas la recherche
        # de scanners (lente, toutes les 10 min) : imprimante éteinte = scanner « hors ligne » tout de suite,
        # imprimante en veille mais « Prête » = scanner affiché normalement
        if s.get("network") and lies:
            present = not all(lies)
        else:
            present = s["device"] in trouves
        texte = tr("Scanner") + " · " + (tr("Network") if s.get("network") else "USB")
        if not present:
            texte += " · " + tr("Offline")
        res.append({"key": "scanner:" + s["device"], "label": scanner_anzeigename(s["model"]), "name": s["model"],
                    "icon": disk_icon(["scanner", "document-scan", "printer"]), "statusText": texte,
                    "device": "", "uri": s["device"], "inks": [], "indicator": True, "scanner": True, "offline": not present})
    return res


# werkzeuge : externe Programme der Ribbon-Gruppe « Tools » ; je Aufgabe das erste vorhandene (GUI vor Terminal).
# (Programm, läuft im Terminal?, Argumente vor dem Pfad)
WERKZEUGE = {
    "monitor": (("plasma-systemmonitor", False, []), ("btop", True, []), ("htop", True, [])),
    "analyze": (("filelight", False, []), ("baobab", False, []), ("ncdu", True, ["-x"])),   # -x : nur dieses Laufwerk
}


def werkzeug_waehlen(art):
    """Erstes installiertes Programm für diese Aufgabe : (Name, im Terminal?, Argumente) oder None."""
    return next((w for w in WERKZEUGE.get(art, ()) if shutil.which(w[0])), None)


# Terminals : wie man das Arbeitsverzeichnis setzt und wie ein Befehl darin gestartet wird
_TERMINAL_ARTEN = {
    "konsole": (lambda d: ["--workdir", d], lambda d, a: ["--workdir", d, "-e", *a]),
    "kitty": (lambda d: ["--directory", d], lambda d, a: ["--directory", d, *a]),
    "alacritty": (lambda d: ["--working-directory", d], lambda d, a: ["--working-directory", d, "-e", *a]),
    "foot": (lambda d: ["--working-directory=" + d], lambda d, a: ["--working-directory=" + d, *a]),
    "wezterm": (lambda d: ["start", "--cwd", d], lambda d, a: ["start", "--cwd", d, "--", *a]),
    "gnome-terminal": (lambda d: ["--working-directory=" + d], lambda d, a: ["--working-directory=" + d, "--", *a]),
    "kgx": (lambda d: ["--working-directory=" + d], lambda d, a: ["--working-directory=" + d, "-e", *a]),
    "xfce4-terminal": (lambda d: ["--working-directory=" + d], lambda d, a: ["--working-directory=" + d, "-x", *a]),
    "ghostty": (lambda d: ["--working-directory=" + d], lambda d, a: ["--working-directory=" + d, "-e", *a]),
    "xdg-terminal-exec": (lambda d: [], lambda d, a: list(a)),   # Arbeitsordner über cwd des Prozesses
}


@lru_cache(maxsize=1)
def standard_terminal():
    """Eingestelltes Terminal : xdg-terminal-exec, dann KDE (kdeglobals [General] TerminalApplication / TerminalService),
    dann $TERMINAL, dann konsole, kitty, alacritty, foot, wezterm. {argv, art, name, icon} oder None. Nur Dateien und PATH."""
    def eintrag(argv, service=""):
        if not argv or shutil.which(argv[0]) is None:
            return None
        art = os.path.basename(argv[0])
        name, icon = "", ""
        if art != "xdg-terminal-exec":
            _, data = _xdg_dirs()
            for kennung in [service] if service else [art + ".desktop", "org.kde." + art + ".desktop", "org.gnome." + art + ".desktop"]:
                for d in data:
                    e = _desktop_eintrag(os.path.join(d, "applications", kennung))
                    if e:
                        name, icon = e["name"], e["icon"]
                        break
                if name:
                    break
            name = name or art.capitalize()
        return {"argv": argv, "art": art, "name": name, "icon": icon or "utilities-terminal"}
    gefunden = eintrag(["xdg-terminal-exec"])
    if gefunden:
        return gefunden
    try:
        cfg, _ = _xdg_dirs()
        app, service = "", ""
        for ordner in reversed(cfg):   # KDE-Kaskade : systemweite Vorgabe (/etc/xdg) zuerst, die eigene kdeglobals überschreibt sie
            abschnitt = ""
            for zeile in (_lire_texte(os.path.join(ordner, "kdeglobals")) or "").splitlines():
                zeile = zeile.strip()
                if zeile.startswith("["):
                    abschnitt = zeile
                elif abschnitt == "[General]" and zeile.startswith("TerminalApplication="):
                    app = zeile.split("=", 1)[1].strip()
                elif abschnitt == "[General]" and zeile.startswith("TerminalService="):
                    service = zeile.split("=", 1)[1].strip()
        if app:
            gefunden = eintrag(shlex.split(app), service)
        elif service:
            _, data = _xdg_dirs()
            for d in data:
                e = _desktop_eintrag(os.path.join(d, "applications", service))
                if e:
                    gefunden = eintrag([a for a in shlex.split(e["exec"]) if not re.fullmatch(r"%[a-zA-Z]", a)][:1], service)
                    break
        if gefunden:
            return gefunden
    except ValueError:
        pass
    if os.environ.get("TERMINAL"):
        try:
            gefunden = eintrag(shlex.split(os.environ["TERMINAL"]))
        except ValueError:
            gefunden = None
        if gefunden:
            return gefunden
    for prog in ("konsole", "kitty", "alacritty", "foot", "wezterm"):
        gefunden = eintrag([prog])
        if gefunden:
            return gefunden
    return None


def _terminal_aufruf(t, cwd, argv=None):
    """Aufruf für Terminal t : nur öffnen (argv None) oder argv darin starten ; unbekannte Terminals : -e bzw. nur cwd."""
    ordner, befehl = _TERMINAL_ARTEN.get(t["art"], (lambda d: [], lambda d, a: ["-e", *a]))
    return [*t["argv"], *(ordner(cwd) if argv is None else befehl(cwd, argv))]


def terminal_befehle(argv, cwd):
    """Mögliche Aufrufe, um argv in einem Terminalfenster zu starten : das eingestellte Terminal zuerst, dann die Rückfälle."""
    liste = []
    t = standard_terminal()
    if t:
        liste.append(_terminal_aufruf(t, cwd, argv))
    for rueck in (["konsole", "--workdir", cwd, "-e", *argv], ["xdg-terminal-exec", *argv], ["x-terminal-emulator", "-e", *argv]):
        if rueck not in liste:
            liste.append(rueck)
    return liste


IO_FENSTER = 60   # ioVerlauf : Sekunden an Verlauf pro Laufwerk
SECTEUR = 512     # /proc/diskstats zählt immer in Sektoren zu 512 Bytes


def lire_diskstats():
    """{Kernelname: (gelesene Sektoren, geschriebene Sektoren)} aus /proc/diskstats."""
    stats = {}
    try:
        with open("/proc/diskstats", encoding="utf-8", errors="replace") as f:
            for ligne in f:
                c = ligne.split()
                if len(c) >= 10:
                    stats[c[2]] = (int(c[5]), int(c[9]))
    except OSError:
        pass
    return stats


def nom_noyau(device):
    """/dev/mapper/xxx oder /dev/disk/by-… -> Name in /proc/diskstats (dm-0, nvme0n1p4, sdb1 …)."""
    return os.path.basename(os.path.realpath(device))


@lru_cache(maxsize=4)
def _glaett_kern_nenner(n):
    """(Dreiecksfenster, Gewichtssumme je Position) für eine Reihe der Länge n : ändert sich nur, bis der Verlauf voll ist."""
    assert np is not None   # nur mit NumPy aufgerufen (die E/A-Schleife startet sonst gar nicht)
    kern = np.array([1.0, 2.0, 3.0, 2.0, 1.0])   # Dreiecksfenster : Spitzen bleiben Hügel, Zacken verschwinden
    return kern, np.convolve(np.ones(n), kern, "same")


def glaetten(taux):
    """Glättet die Bytes/s-Reihe eines Laufwerks (1 Wert pro Sekunde, ältester zuerst) für die Sparkline.
    Rohwerte zucken stark, weil Schreibzugriffe stoßweise (Cache-Flush) kommen.
    Bekommt und liefert ein 1-D-NumPy-Array gleicher Länge."""
    kern, nenner = _glaett_kern_nenner(len(taux))
    if len(taux) < len(kern):
        return taux
    # Durch die tatsächliche Gewichtssumme teilen : an den Rändern (neuester Wert!) kein Abfall Richtung 0
    assert np is not None   # siehe _glaett_kern_nenner
    return np.convolve(taux, kern, "same") / nenner


def lire_cpu():
    """(untätige Zeit, Gesamtzeit) aller Kerne aus der ersten Zeile von /proc/stat, in Ticks."""
    with open("/proc/stat") as f:
        werte = [int(x) for x in f.readline().split()[1:9]]   # user nice system idle iowait irq softirq steal
    return werte[3] + werte[4], sum(werte)


def laufzeit():
    """Sekunden seit dem Start des Systems (/proc/uptime), 0 wenn nicht lesbar."""
    try:
        with open("/proc/uptime") as f:
            return int(float(f.read().split()[0]))
    except (OSError, ValueError, IndexError):
        return 0


def lire_ram():
    """(gesamt, verfügbar) in Bytes aus /proc/meminfo ; « verfügbar » zählt Cache mit, den der Kernel jederzeit freigibt."""
    info = {}
    with open("/proc/meminfo") as f:
        for ligne in f:
            cle, _, rest = ligne.partition(":")
            if cle in ("MemTotal", "MemAvailable"):
                info[cle] = int(rest.split()[0]) * 1024
                if len(info) == 2:
                    break
    return info["MemTotal"], info["MemAvailable"]


_NETZ_ECHT = {}   # Schnittstelle -> hat ein echtes Gerät dahinter (kein lo, Bridge, veth, VPN : sonst doppelt gezählt)


def lire_netz():
    """(empfangene, gesendete Bytes) aller echten Netzwerkkarten seit dem Start, aus /proc/net/dev."""
    rx = tx = 0
    with open("/proc/net/dev", encoding="utf-8", errors="replace") as f:
        for ligne in list(f)[2:]:
            nom, _, rest = ligne.partition(":")
            nom = nom.strip()
            if nom not in _NETZ_ECHT:
                _NETZ_ECHT[nom] = os.path.exists("/sys/class/net/%s/device" % nom)
            if _NETZ_ECHT[nom]:
                c = rest.split()
                rx += int(c[0])
                tx += int(c[8])
    return rx, tx


def speicher_summe(disks):
    """(belegt, gesamt) in Bytes über alle eingebundenen lokalen Laufwerke ; jedes Gerät nur einmal (Btrfs-Subvolumes)."""
    gesehen, belegt, gesamt = set(), 0, 0
    for d in disks:
        if d.get("isOptical") or d.get("isUnmounted") or d.get("device") in gesehen:
            continue
        gesehen.add(d.get("device"))
        belegt += d.get("used", 0)
        gesamt += d.get("total", 0)
    return belegt, gesamt


def _dmi(name):
    """Eine Zeile aus /sys/class/dmi/id (ohne Root lesbar : Mainboard und BIOS ; Seriennummern bewusst nicht)."""
    t = _lire_texte("/sys/class/dmi/id/" + name)
    t = (t or "").strip()
    return "" if t.lower() in ("", "default string", "to be filled by o.e.m.", "not specified", "none") else t


def _hersteller(v):
    """« Advanced Micro Devices, Inc. [AMD] » -> AMD ; « NVIDIA Corporation » -> NVIDIA."""
    k = re.search(r"\[([^\]]+)\]\s*$", v)
    if k:
        return k.group(1)
    return re.sub(r"[ ,]+(Inc\.?|Corporation|Corp\.?|Co\.?,? Ltd\.?|Ltd\.?|GmbH)$", "", v.strip(), flags=re.I)


# Issue #6 : Marke und Modell des Rechners für den Kopf der Seitenleiste (statt « This PC »)
_DMI_PLATZHALTER = {"", "system manufacturer", "system product name", "system version", "to be filled by o.e.m.",
                    "to be filled by oem", "default string", "not specified", "not applicable", "none", "n/a", "na",
                    "o.e.m.", "oem", "unknown", "x.x", "0", "1.0", "123456789"}
# Kurzname der Marke ; sonst gilt das erste Wort des Herstellers (« CASPER BILGISAYAR … » -> CASPER)
# (Clevo-Barebones melden als Hersteller nur « Notebook »)
_MARKEN = (("micro-star", "MSI"), ("msi", "MSI"), ("asustek", "ASUS"), ("asus", "ASUS"), ("gigabyte", "Gigabyte"),
           ("hewlett-packard", "HP"), ("hp", "HP"), ("dell", "Dell"), ("lenovo", "Lenovo"), ("acer", "Acer"),
           ("asrock", "ASRock"), ("apple", "Apple"), ("samsung", "Samsung"), ("toshiba", "Toshiba"),
           ("dynabook", "Dynabook"), ("fujitsu", "Fujitsu"), ("medion", "Medion"), ("microsoft", "Microsoft"),
           ("huawei", "Huawei"), ("xiaomi", "Xiaomi"), ("razer", "Razer"), ("framework", "Framework"),
           ("system76", "System76"), ("tuxedo", "TUXEDO"), ("biostar", "Biostar"), ("supermicro", "Supermicro"),
           ("innotek", "VirtualBox"), ("notebook", "Clevo"), ("qemu", "QEMU"), ("vmware", "VMware"))


def _dmi_platzhalter(t):
    return (t or "").strip().lower() in _DMI_PLATZHALTER


def _marke(hersteller):
    """« Micro-Star International Co., Ltd. » -> MSI ; « LENOVO » -> Lenovo ; unbekannt : erstes Wort."""
    h = (hersteller or "").strip()
    if _dmi_platzhalter(h):
        return ""
    k = h.lower()
    for anfang, name in _MARKEN:
        if k == anfang or k.startswith(anfang + " ") or k.startswith(anfang + ","):
            return name
    return _hersteller(h).split()[0] if _hersteller(h).split() else ""


def pc_modell(lesen=None):
    """Marke und Modell aus /sys/class/dmi/id (ohne Root) : « CASPER NevoPRO NB », « Lenovo ThinkPad X1 Carbon Gen 9 ».
    Selbstbau-PCs (Platzhalter oder nur der Code des Mainboards als Produkt) : Mainboard statt Produkt. Nichts Brauchbares
    (Container, manche VMs) : leer, die Oberfläche zeigt dann « This PC »."""
    lesen = lesen or _dmi
    hersteller, produkt = lesen("sys_vendor"), lesen("product_name")
    if _marke(hersteller) == "Lenovo":   # Lenovo : product_name ist eine Typnummer (« 20XW004GGE »), der Name steht in product_version
        v = lesen("product_version")
        if not _dmi_platzhalter(v) and re.search(r"[A-Za-z]{3}", v or "") and v.strip().lower() not in ("lenovo", (hersteller or "").strip().lower()):
            produkt = v
    board_h, board = lesen("board_vendor"), lesen("board_name")
    # Selbstbau : Hersteller oder Produkt ist ein Platzhalter, oder das Produkt ist nur der Code des Mainboards
    # (MSI : product_name « MS-7B93 », board_name « MPG X570 GAMING PRO CARBON WIFI (MS-7B93) »)
    if _dmi_platzhalter(hersteller) or _dmi_platzhalter(produkt) or (produkt and produkt in (board or "") and produkt != board):
        if not _dmi_platzhalter(board):
            hersteller = board_h if not _dmi_platzhalter(board_h) else hersteller
            produkt = board
        elif _dmi_platzhalter(produkt):
            produkt = ""
    produkt = re.sub(r"\s*\([A-Z0-9][A-Z0-9-]*\)\s*$", "", (produkt or "").strip())   # « … (MS-7B93) » : Code des Boards weg
    if _dmi_platzhalter(produkt):
        produkt = ""
    marke = _marke(hersteller)
    if marke and produkt.lower().startswith(marke.lower()):   # « HP » + « HP EliteBook 840 G8 » : Marke nicht doppelt
        marke = ""
    erstes = (hersteller or "").split()[0].lower() if (hersteller or "").split() else ""
    if marke and erstes and produkt.lower().startswith(erstes):   # « LENOVO » + « Lenovo Legion … » : ebenso
        marke = ""
    return " ".join(x for x in (marke, produkt) if x).strip()


_PCI_HERSTELLER = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x1022": "AMD", "0x8086": "Intel", "0x1414": "Microsoft",
                   "0x15ad": "VMware", "0x1234": "QEMU", "0x1af4": "Red Hat (virtio)", "0x80ee": "VirtualBox"}


def gpus_sysfs():
    """Grafikkarten ohne lspci (pciutils fehlt) : [{slot, hersteller, treiber}] aus /sys/class/drm. Gelesen werden nur
    zwischengespeicherte Kennwerte (vendor, class), die ein schlafendes Gerät nicht wecken."""
    res = []
    for d in sorted(glob.glob("/sys/class/drm/card[0-9]*")):
        if "-" in os.path.basename(d):
            continue
        dev = os.path.join(d, "device")
        vendor = (_lire_texte(dev + "/vendor") or "").strip().lower()
        if not vendor:
            continue
        treiber = os.path.basename(os.path.realpath(dev + "/driver")) if os.path.exists(dev + "/driver") else ""
        res.append({"slot": os.path.basename(os.path.realpath(dev)).removeprefix("0000:"),
                    "hersteller": _PCI_HERSTELLER.get(vendor, vendor), "treiber": treiber})
    return res


def pci_geraete(klassen):
    """[(Hersteller, Gerät, Treiber)] der PCI-Geräte dieser Klassen, aus « lspci -vmmk » (Klartextnamen der pci.ids)."""
    if shutil.which("lspci") is None and "VGA compatible controller" in klassen:
        return [(g["hersteller"], tr("Graphics adapter"), g["treiber"]) for g in gpus_sysfs()]
    try:
        out = subprocess.run(["lspci", "-vmmk"], capture_output=True, text=True, timeout=5,
                             env=dict(os.environ, LC_ALL="C")).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    res = []
    for block in out.split("\n\n"):
        f = {}
        for ligne in block.splitlines():
            k, _, v = ligne.partition(":\t")
            f.setdefault(k, v.strip())
        if f.get("Class") in klassen:
            geraet = f.get("Device", "")
            k = re.search(r"\[([^\]]{4,})\]\s*$", geraet)   # « AD103 [GeForce RTX 4080 SUPER] » -> der Handelsname
            res.append((_hersteller(f.get("Vendor", "")), k.group(1) if k else geraet, f.get("Driver", "")))
    return res


def _cpu_info():
    """(Modell, Kerne, Threads, max. GHz) aus /proc/cpuinfo und cpufreq."""
    modell, threads, kerne = "", 0, set()
    phys = kern = None
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
            for ligne in f:
                k, _, v = ligne.partition(":")
                k, v = k.strip(), v.strip()
                if k == "model name" and not modell:
                    modell = re.sub(r"\s+", " ", v)
                elif k == "processor":
                    threads += 1
                elif k == "physical id":
                    phys = v
                elif k == "core id":
                    kern = v
                    kerne.add((phys, kern))
    except OSError:
        pass
    ghz = 0.0
    try:
        ghz = int(_lire_texte("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq") or 0) / 1e6
    except ValueError:
        pass
    if not modell:   # ARM : /proc/cpuinfo kennt kein « model name » ; lscpu oder der Gerätename aus dem Device Tree
        treffer = re.search(r"^Model name:\s*(.+)$", _ausgabe(["lscpu"], timeout=4) if shutil.which("lscpu") else "", re.M)
        modell = (treffer.group(1) if treffer else "").strip() or (_lire_texte("/proc/device-tree/model") or "").strip("\x00 \n")
    return modell or platform_cpu(), len(kerne) or threads or (os.cpu_count() or 0), threads or (os.cpu_count() or 0), ghz


def platform_cpu():
    import platform
    return platform.processor() or platform.machine()


def _os_name():
    for ligne in (_lire_texte("/etc/os-release") or "").splitlines():
        if ligne.startswith("PRETTY_NAME="):
            return ligne.split("=", 1)[1].strip().strip('"')
    return "Linux"


_SPECS_FEST = []   # CPU, Grafik, Mainboard, Sound, System ändern sich im Betrieb nicht : nur einmal lesen


_SPECS_SPERRE = threading.Lock()   # zwei gleichzeitige Aufrufe (Dialog schnell zweimal geöffnet) würden _SPECS_FEST doppelt füllen


def lire_specs():
    with _SPECS_SPERRE:
        return _lire_specs()


def _lire_specs():
    """Hardware-Übersicht als Liste von Zeilen {key, en, title, icon, lines}. Der Arbeitsspeicher wird bei jedem Aufruf
    frisch gelesen, alles andere nur beim ersten Mal. Läuft im Hintergrund : lspci braucht einige Millisekunden."""
    if not _SPECS_FEST:
        modell, kerne, threads, ghz = _cpu_info()
        ghz_t = ("%.2f GHz" % ghz).replace(".", DECIMAL) if ghz else ""
        cpu = [modell, tr("{cores} cores / {threads} threads").format(cores=kerne, threads=threads)
               + ((" · " + ghz_t) if ghz_t else "")]
        gpu_roh = pci_geraete(("VGA compatible controller", "3D controller", "Display controller"))
        gpus = [" ".join(x for x in (h, g) if x) + ((" · " + tr("driver {name}").format(name=d)) if d else "")
                for h, g, d in gpu_roh]
        if not gpus and shutil.which("nvidia-smi"):   # Rückfall ohne lspci
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                                     capture_output=True, text=True, timeout=5).stdout
                gpus = ["NVIDIA " + n.strip().removeprefix("NVIDIA ") for n in out.splitlines() if n.strip()]
            except (OSError, subprocess.SubprocessError):
                pass
        gpu_kpis = []   # Übersicht : Videospeicher und Treiberversion der ersten Grafikkarte (nvidia-smi bzw. sysfs)
        if gpu_roh:
            vram = treiber = ""
            if "nvidia" in (gpu_roh[0][2] or "").lower() and shutil.which("nvidia-smi"):
                z = (_ausgabe(["nvidia-smi", "--query-gpu=memory.total,driver_version", "--format=csv,noheader,nounits"],
                              timeout=5).splitlines() or [""])[0].split(",")
                if len(z) == 2 and z[0].strip().isdigit():
                    vram, treiber = "%d GB" % round(int(z[0]) / 1024), "nvidia " + z[1].strip()
            else:
                vt = next((_lese(p) for p in sorted(glob.glob("/sys/class/drm/card*/device/mem_info_vram_total"))
                           if _lese(p).isdigit()), "")
                vram = ("%d GB" % round(int(vt) / 2 ** 30)) if vt else ""
                v = modul_version(gpu_roh[0][2], tief=False) if gpu_roh[0][2] else ""
                treiber = (gpu_roh[0][2] + " " + v).strip() if gpu_roh[0][2] else ""
            gpu_kpis = [{"k": tr(k), "v": v} for k, v in (("VRAM", vram), ("Driver", treiber)) if v]
        board = " ".join(x for x in (_hersteller(_dmi("board_vendor")), _dmi("board_name")) if x)
        bios = " · ".join(x for x in (("BIOS " + _dmi("bios_version")) if _dmi("bios_version") else "", _dmi("bios_date")) if x)
        audio = [" ".join(x for x in (h, g) if x)
                 for h, g, _d in pci_geraete(("Audio device", "Multimedia audio controller"))]
        if not audio:   # Rückfall : die Karten, die ALSA kennt
            audio = [m.group(1).strip() for m in re.finditer(r"^\s*\d+ \[[^\]]*\]: .+? - (.+)$",
                                                         _lire_texte("/proc/asound/cards") or "", re.M)]
        u = os.uname()
        sitzung = {"wayland": "Wayland", "x11": "X11"}.get(os.environ.get("XDG_SESSION_TYPE", "").lower(),
                                                           os.environ.get("XDG_SESSION_TYPE", ""))
        system = [_os_name(), " · ".join(x for x in ("Kernel " + u.release, u.machine, sitzung,
                                                      os.environ.get("XDG_CURRENT_DESKTOP", "")) if x)]
        kpi = lambda k, v: {"k": tr(k), "v": v} if v else None
        _SPECS_FEST.extend([
            {"key": "cpu", "en": "CPU", "title": tr("Processor"), "icon": disk_icon(["cpu", "computer"]), "lines": cpu,
             "hero": _cpu_kurz(modell), "kpis": [x for x in (kpi("Cores / threads", "%dC / %dT" % (kerne, threads) if kerne else ""),
                                                           kpi("Max. clock", ghz_t)) if x]},
            {"key": "gpu", "en": "GPU", "title": tr("Graphics"), "icon": disk_icon(["video-card", "video-display", "computer"]),
             "lines": gpus or ["–"], "hero": " ".join(x for x in gpu_roh[0][:2] if x) if gpu_roh else "",
             "rest": gpus[1:], "kpis": gpu_kpis},
            {"key": "board", "en": "Mainboard", "title": tr("Mainboard"), "icon": disk_icon(["computer", "cpu"]),
             "lines": [x for x in (board, bios) if x] or ["–"], "hero": _ohne_klammer(_dmi("board_name")),
             "sub": _hersteller(_dmi("board_vendor")), "badges": [_chipsatz(_dmi("board_name"))] if _chipsatz(_dmi("board_name")) else [],
             "kpis": [x for x in (kpi("BIOS", _dmi("bios_version")), kpi("BIOS date", _datum_lokal(_dmi("bios_date")))) if x]},
            None,   # Platz für den Arbeitsspeicher
            {"key": "audio", "en": "Sound", "title": tr("Sound"), "icon": disk_icon(["audio-card", "audio-speakers", "computer"]),
             "lines": audio or ["–"]},
            {"key": "os", "en": "OS", "title": tr("System"), "icon": disk_icon(["computer", "preferences-system"]),
             "lines": system, "hero": _os_name(),
             "badges": [x for x in (sitzung, os.environ.get("XDG_CURRENT_DESKTOP", "")) if x],
             "kpis": [x for x in (kpi("Kernel", u.release), kpi("Architecture", u.machine)) if x]}])
    try:
        gesamt, frei = lire_ram()
        ram = {"key": "ram", "en": "RAM", "title": tr("Memory"), "icon": disk_icon(["memory", "drive-harddisk", "computer"]),
               "lines": [taille(gesamt), tr("{used} in use ({pct} %)").format(used=taille(gesamt - frei),
                                                                              pct=round(100 * (gesamt - frei) / gesamt))],
               "heroCard": True, "kpis": [{"k": tr("Installed"), "v": taille(gesamt)}, {"k": tr("In use"), "v": taille(gesamt - frei)},
                                          {"k": tr("Load"), "v": "%d %%" % round(100 * (gesamt - frei) / gesamt)}]}
    except (OSError, KeyError, ZeroDivisionError):
        ram = {"key": "ram", "en": "RAM", "title": tr("Memory"), "icon": "computer", "lines": ["–"]}
    return [ram if z is None else z for z in _SPECS_FEST]


# ---- hwinfo : ausführliche Hardware-Übersicht (Reiter im Systemdaten-Dialog) -------------------------------------------
# Alles läuft in Hintergrund-Threads. Quellen : /proc, /sys, lspci, lscpu, nvidia-smi, glxinfo, vulkaninfo, pactl …
# Fehlt ein Programm oder ein Wert, entfällt die Zeile. Der Bericht wird einmal pro Sitzung erstellt und zwischengespeichert.
ENV_C = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")


def _ausgabe(cmd, timeout=6, env=ENV_C):
    """Standardausgabe eines Programms oder « » (fehlt, Zeitüberschreitung, Fehler). Wirft nie."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


_KURZWERTE = {"enabled", "disabled", "none", "empty", "connected", "built into the kernel", "not exposed by the driver",
              "not exposed by the kernel", "on", "off"}


def _zw(en, **werte):
    """Wert mit Platzhaltern als (übersetzt, englisch) : die Anzeige folgt der Sprache, der Bericht bleibt englisch."""
    a, b = tr(en), en
    for k, v in werte.items():
        a, b = a.replace("{%s}" % k, str(v)), b.replace("{%s}" % k, str(v))
    return a, b


def _verbinde(*teile, trenner=" · "):
    """Teile (Text oder (übersetzt, englisch)) ohne leere zu einem Wert-Paar verbinden."""
    teile = [t if isinstance(t, tuple) else (t, t) for t in teile if t and (t[0] if isinstance(t, tuple) else t)]
    return trenner.join(t[0] for t in teile), trenner.join(t[1] for t in teile)


def _gruppe(titel, *paare, en=None, breit=False, spalten=None, hero=False, badges=None, icon="", akzent=False):
    """{title, en, wide, items:[{k, en, v, ven}]} ohne leere Werte ; None, wenn nichts übrig bleibt. Titel und Schlüssel werden
    übersetzt (die englischen Originale bleiben für den Bericht zum Weitergeben) ; ein Paar darf als Drittes den englischen
    Schlüssel tragen, ein Wert darf ein Paar (übersetzt, englisch) sein. breit : Karte über die volle Breite ; spalten : Kopf
    einer Tabelle (dann ist jeder Wert eine Liste von Zellen).
    Hauptkarten (hero) : ein Paar darf ein dict mit der Darstellung tragen – role « hero » (Produktname im Kopf), « sub »
    (Unterzeile), « kpi » (Kachel), « mon » (Bildschirm-Kachel, Daten in « mon ») ; d : gekürzte Anzeige (v bleibt vollständig
    für Kopieren, Suche und Bericht), tl : Kachel-Beschriftung (englisch, wird übersetzt), ts : Unterzeile der Kachel.
    badges : kurze Plaketten neben dem Titel ; akzent : Kacheln in der Akzentfarbe (Grafik-APIs)."""
    items = []
    for p in paare:
        k, v = p[0], p[1]
        extra = next((x for x in p[2:] if isinstance(x, dict)), None) or {}
        ken = next((x for x in p[2:] if isinstance(x, str)), k)
        if isinstance(v, list):   # Tabellenzeile
            if not any(str(z).strip() for z in v):
                continue
            items.append({"k": tr(k), "en": ken, "cells": [str(z) for z in v],
                          "v": "  ".join(str(z) for z in v), "ven": "  ".join(str(z) for z in v)})
            continue
        if isinstance(v, tuple):
            anz, ven = str(v[0]).strip(), str(v[1]).strip()
        else:
            if v is None:
                continue
            ven = str(v).strip()
            anz = tr(ven) if ven in _KURZWERTE else ven
        if anz == "":
            continue
        it = {"k": tr(k), "en": ken, "v": anz, "ven": ven}
        for f in ("role", "ts", "mon"):
            if extra.get(f):
                it[f] = extra[f]
        if extra.get("d") and extra["d"] != anz:
            it["d"] = extra["d"]
        if extra.get("tl"):
            it["tl"] = tr(extra["tl"])
        items.append(it)
    if not items:
        return None
    g = {"title": tr(titel), "en": en or titel, "items": items, "wide": breit}
    if spalten:
        g["cols"] = [tr(x) for x in spalten]
    if hero:
        g["hero"] = True
    if badges and any(badges):
        g["badges"] = [b for b in badges if b]
    if icon:
        g["icon"] = icon
    if akzent:
        g["accent"] = True
    return g


def _cpu_kurz(m):
    """Produktname ohne Zusätze : « AMD Ryzen 9 5900X 12-Core Processor » -> « AMD Ryzen 9 5900X »,
    « Intel(R) Core(TM) i7-8700K CPU @ 3.70GHz » -> « Intel Core i7-8700K »."""
    m = re.sub(r"\((R|TM|tm)\)", "", m or "")
    m = re.sub(r"\s+\d+-Core Processor\s*$", "", m)
    m = re.sub(r"\s+(CPU|Processor)\b.*$", "", m)
    m = re.sub(r"\s+with Radeon.*$", "", m)
    return re.sub(r"\s+", " ", m).strip()


def _mal(t):
    """« PCIe 4.0 x16 » -> « PCIe 4.0 ×16 » (nur die Anzeige)."""
    return re.sub(r"\bx(\d+)\b", "×\\1", t or "")


def _ohne_klammer(t):
    """« 64 MiB (2 instances) » -> « 64 MiB » ; « MPG X570 … (MS-7B93) » -> « MPG X570 … »."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", t or "").strip()


def _datum_lokal(t):
    """BIOS-Datum « 09/25/2025 » im Format der Sprache (25.09.2025) ; sonst unverändert."""
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", t or "")
    if not m:
        return t
    from PyQt6.QtCore import QDate, QLocale
    fmt = QLocale().dateFormat(QLocale.FormatType.ShortFormat)
    if "yyyy" not in fmt:
        fmt = fmt.replace("yy", "yyyy")
    d = QDate(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    return QLocale().toString(d, fmt) if d.isValid() else t


def _lese(pfad):
    return (_lire_texte(pfad) or "").strip()


_PCIE_GEN = {"2.5": "1.0", "5.0": "2.0", "8.0": "3.0", "16.0": "4.0", "32.0": "5.0", "64.0": "6.0"}


def pcie_info(slot):
    """(maximal, aktuell) als Text, z. B. ('PCIe 4.0 x16', 'PCIe 1.0 x16') ; ('', '') ohne sysfs-Angaben."""
    basis = "/sys/bus/pci/devices/" + (slot if slot.count(":") == 2 else "0000:" + slot) + "/"

    def gen(speed, breite):
        m = re.match(r"([\d.]+) GT/s", speed)
        return ("PCIe %s x%s" % (_PCIE_GEN.get(m.group(1), "?"), breite)) if m and breite else ""
    return (gen(_lese(basis + "max_link_speed"), _lese(basis + "max_link_width")),
            gen(_lese(basis + "current_link_speed"), _lese(basis + "current_link_width")))


def modul_version(name, tief=True):
    """Version eines Kernelmoduls (sysfs, mit tief=True sonst modinfo) oder « »."""
    v = _lese("/sys/module/%s/version" % name)
    if not v and tief and os.path.isdir("/sys/module/" + name):
        v = _ausgabe(["modinfo", "-F", "version", name], timeout=3).strip()
    return v


def pci_karten(klassen):
    """Ausführliche PCI-Einträge dieser Klassen aus « lspci -vmmk » : Liste von Dictionaries."""
    res = []
    if shutil.which("lspci") is None and "VGA compatible controller" in klassen:
        return [{"slot": g["slot"], "hersteller": g["hersteller"], "modell": tr("Graphics adapter"), "roh": "",
                 "unter": "", "treiber": g["treiber"], "module": []} for g in gpus_sysfs()]
    for block in _ausgabe(["lspci", "-vmmk"], timeout=5).split("\n\n"):
        f, module = {}, []
        for ligne in block.splitlines():
            k, _, v = ligne.partition(":\t")
            if k == "Module":
                module.append(v.strip())
            else:
                f.setdefault(k, v.strip())
        if f.get("Class") in klassen:
            geraet = f.get("Device", "")
            k = re.search(r"\[([^\]]{4,})\]\s*$", geraet)
            res.append({"slot": f.get("Slot", ""), "hersteller": _hersteller(f.get("Vendor", "")),
                        "modell": k.group(1) if k else geraet, "roh": geraet,
                        "unter": " ".join(x for x in (_hersteller(f.get("SVendor", "")), f.get("SDevice", "")) if x),
                        "treiber": f.get("Driver", ""), "module": module})
    return res


# Sockel ohne Root : zuerst aus dem Chipsatz des Mainboards, sonst aus CPU-Familie und -Modell (nur Desktop-Plattformen)
_SOCKEL_CHIPSATZ = (("AM4", ("A320", "B350", "X370", "B450", "X470", "A520", "B550", "X570")),
                    ("AM5", ("A620", "B650", "B650E", "X670", "X670E", "B840", "B850", "X870", "X870E")),
                    ("LGA1851", ("Z890", "B860", "H810")),
                    ("LGA1700", ("H610", "B660", "H670", "Z690", "B760", "H770", "Z790")),
                    ("LGA1200", ("H410", "B460", "H470", "Z490", "H510", "B560", "H570", "Z590")),
                    ("LGA1151", ("H310", "B360", "H370", "Z370", "Z390", "B365", "H110", "B150", "H170", "Z170", "B250",
                                 "H270", "Z270")),
                    ("LGA2066", ("X299",)), ("sTRX4", ("TRX40",)), ("sWRX8", ("WRX80",)))


def sockel_ableiten(hersteller, familie, modell, board):
    """(Sockel, Quelle) ohne SMBIOS : Quelle « chipset » mit dem Chipsatz oder « cpu » ; ("", "") wenn unbekannt."""
    chip = _chipsatz(board)
    for sockel, chips in _SOCKEL_CHIPSATZ:
        for c in (chip, chip[:-1] if chip[-1:] in ("M", "I") else ""):   # « B650M », « B550I » : Formfaktor-Kürzel am Ende
            if c and c in chips:
                return sockel, c
    f, m = familie, modell
    if "AMD" in (hersteller or ""):
        if f == 0x17 and m not in (0x01, 0x31) or f == 0x19 and m < 0x60:
            return "AM4", "cpu"
        if f == 0x19 and 0x60 <= m < 0x80 or f == 0x1A and m in (0x40, 0x44):
            return "AM5", "cpu"
    elif "Intel" in (hersteller or "") and f == 6:
        for sockel, modelle in (("LGA1851", (0xC5, 0xC6)), ("LGA1700", (0x97, 0x9A, 0xB7, 0xBA, 0xBF)),
                                ("LGA1200", (0xA5, 0xA6, 0xA7)), ("LGA1151", (0x9E,)), ("LGA2066", (0x55,))):
            if m in modelle:
                return sockel, "cpu"
    return "", ""


_FAEHIGKEITEN = (("sse4_2", "SSE4.2"), ("avx", "AVX"), ("avx2", "AVX2"), ("avx512f", "AVX-512"), ("aes", "AES-NI"),
                 ("fma", "FMA3"), ("sha_ni", "SHA"), ("svm", "AMD-V"), ("vmx", "Intel VT-x"), ("amx_tile", "AMX"))


def _chipsatz(board):
    """Chipsatz aus dem Boardnamen geraten (« MPG X570 GAMING … » -> X570) ; Linux liest ihn nicht direkt aus."""
    m = re.search(r"\b((?:[ABHQWXZ]\d{2,3}[A-Z]?)|TRX40|WRX80|X\d{3}E?|B\d{3}E?|Z\d{3}|H\d{3}|Q\d{3}|W\d{3})\b", board or "")
    return m.group(1) if m else ""


def _agesa():
    """AGESA-Version aus dem Kernel-Log ; « not exposed by the kernel », wenn dmesg gesperrt ist oder nichts liefert."""
    nein = "not exposed by the kernel"
    if os.geteuid() != 0 and (_lire_texte("/proc/sys/kernel/dmesg_restrict") or "").strip() == "1":
        return nein   # kernel.dmesg_restrict=1 : dmesg scheitert ohne Root, also gar nicht erst starten
    m = re.search(r"AGESA[^\n]{0,60}", _ausgabe(["dmesg"], timeout=4))   # wirft nie ; bei « Permission denied » leer
    return m.group(0).strip() if m else nein


def _secure_boot():
    if not os.path.isdir("/sys/firmware/efi"):
        return "Legacy BIOS"
    try:
        with open("/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c", "rb") as f:
            return _zw("UEFI · Secure Boot on") if f.read()[-1] == 1 else _zw("UEFI · Secure Boot off")
    except (OSError, IndexError):
        return "UEFI"


def parse_dmidecode(text):
    """dmidecode-Ausgabe -> {memory:[Slots], array:{…}, processor:{…}} (nur die Felder, die wir anzeigen)."""
    res = {"memory": [], "array": {}, "processor": {}}
    for block in text.split("\n\n"):
        zeilen = block.strip().splitlines()
        if zeilen and zeilen[0].startswith("Handle "):   # echte Ausgabe : « Handle 0x0041, DMI type 17, 92 bytes » vor dem Titel
            zeilen = zeilen[1:]
        if not zeilen:
            continue
        f = {}
        for ligne in zeilen[1:]:
            k, _, v = ligne.strip().partition(":")
            if v:
                f.setdefault(k.strip(), v.strip())
        if zeilen[0].startswith("Memory Device"):
            res["memory"].append(f)
        elif zeilen[0].startswith("Physical Memory Array"):
            res["array"] = f
        elif zeilen[0].startswith("Processor Information") and not res["processor"]:
            res["processor"] = f
    return res


_DMI: dict[str, Any] = {"daten": None}   # dmidecode-Ergebnis : ohne Root nicht lesbar ; erst nach « mit Administratorrechten lesen »


def _dmi_ohne_root():
    if shutil.which("dmidecode"):
        d = parse_dmidecode(_ausgabe(["dmidecode", "-t", "4", "-t", "16", "-t", "17"], timeout=5))
        if d["memory"]:
            _DMI["daten"] = d


def sammle_cpu():
    lc = {}
    for ligne in _ausgabe(["lscpu"]).splitlines():
        k, _, v = ligne.partition(":")
        lc.setdefault(k.strip(), v.strip())
    ci, flags = {}, set()
    for ligne in (_lire_texte("/proc/cpuinfo") or "").split("\n\n")[0].splitlines():
        k, _, v = ligne.partition(":")
        ci[k.strip()] = v.strip()
    flags = set(ci.get("flags", "").split())
    fam, mod, step = ci.get("cpu family", ""), ci.get("model", ""), ci.get("stepping", "")
    fms = ""
    if fam.isdigit() and mod.isdigit():
        fms = "Family %s (0x%X) · Model %s (0x%X) · Stepping %s" % (fam, int(fam), mod, int(mod), step)
    cpu = "/sys/devices/system/cpu/cpu0/cpufreq/"
    mhz = lambda t: ("%.2f GHz" % (float(t) / 1000)).replace(".", DECIMAL) if re.match(r"^[\d.]+$", t or "") else ""
    dmi = (_DMI["daten"] or {}).get("processor", {})
    socket_ = dmi.get("Upgrade") or dmi.get("Socket Designation") or ""
    if not socket_ and fam.isdigit() and mod.isdigit():   # ohne SMBIOS : aus Chipsatz bzw. CPU-Familie ableiten
        sockel, quelle = sockel_ableiten(lc.get("Vendor ID", ""), int(fam), int(mod), _dmi("board_name"))
        if sockel:
            socket_ = (tr("{socket} (derived from the CPU family)") if quelle == "cpu"
                       else tr("{socket} (derived from the {chipset} chipset)").replace("{chipset}", quelle)).replace("{socket}", sockel)
    if not socket_ and not _DMI["daten"]:
        socket_ = tr("needs administrator rights")
    boost = _lese("/sys/devices/system/cpu/cpufreq/boost")
    khz = lambda p: ("%.2f GHz" % (int(_lese(p)) / 1e6)).replace(".", DECIMAL) if _lese(p).isdigit() else ""
    modell = ci.get("model name") or lc.get("Model name", "")
    try:
        kerne = int(lc.get("Socket(s)", "1")) * int(lc.get("Core(s) per socket", ""))
    except ValueError:
        kerne = 0
    threads = lc.get("CPU(s)", "")
    s_kurz = re.match(r"^(\S+)", re.sub(r"^Socket\s+", "", socket_))
    sockel_badge = s_kurz.group(1) if s_kurz and re.search(r"\d", s_kurz.group(1)) else ""
    l3 = lc.get("L3 cache", "")
    return [
        _gruppe("Processor", ("Model", modell, {"role": "hero", "d": _cpu_kurz(modell)}),
                ("Vendor", lc.get("Vendor ID"), {"role": "sub"}), ("Architecture", lc.get("Architecture"), {"role": "sub"}),
                ("Family / Model / Stepping", fms,
                 {"role": "sub", "d": "Family %s · Model %s · Stepping %s" % (fam, mod, step) if fms else ""}),
                ("Cores / threads", _zw("{cores} cores / {threads} threads", cores=kerne, threads=threads) if kerne and threads else "",
                 {"role": "kpi", "d": "%dC / %sT" % (kerne, threads)}),
                ("Max. clock", mhz(lc.get("CPU max MHz")), {"role": "kpi"}),
                ("L3 cache", l3, {"role": "kpi", "d": _ohne_klammer(l3)}),
                ("Scaling driver", _lese(cpu + "scaling_driver"), {"role": "kpi", "tl": "Driver"}),
                ("Microcode", ci.get("microcode")), ("Socket", socket_),
                ("Sockets · cores per socket · threads per core",
                 " · ".join(x for x in (lc.get("Socket(s)"), lc.get("Core(s) per socket"), lc.get("Thread(s) per core")) if x)
                 if lc.get("Socket(s)", "1") != "1" else ""),
                ("Min. clock", mhz(lc.get("CPU min MHz"))),
                ("Instruction sets", ", ".join(n for k, n in _FAEHIGKEITEN if k in flags)),
                ("Virtualization", lc.get("Virtualization")),
                hero=True, badges=[sockel_badge], icon=disk_icon(["cpu", "computer"])),
        _gruppe("Cache", ("L1 data", lc.get("L1d cache")), ("L1 instruction", lc.get("L1i cache")),
                ("L2", lc.get("L2 cache"))),
        _gruppe("Power management",
                ("Governor", _lese(cpu + "scaling_governor")),
                ("Energy performance preference", _lese(cpu + "energy_performance_preference")),
                ("Available governors", _lese(cpu + "scaling_available_governors").replace(" ", ", ")),
                ("Scaling range", " – ".join(x for x in (khz(cpu + "scaling_min_freq"), khz(cpu + "scaling_max_freq")) if x)),
                ("Boost", {"1": "enabled", "0": "disabled"}.get(boost, ""))),
    ]


_GEHAEUSE = {"3": "Desktop", "4": "Low Profile Desktop", "5": "Pizza Box", "6": "Mini Tower", "7": "Tower", "8": "Portable",
             "9": "Laptop", "10": "Notebook", "13": "All in One", "14": "Sub Notebook", "17": "Main Server Chassis",
             "23": "Rack Mount Chassis", "30": "Tablet", "31": "Convertible", "32": "Detachable", "35": "Mini PC", "36": "Stick PC"}


def sammle_board():
    vendor, name = _dmi("board_vendor"), _dmi("board_name")
    chipsatz = _chipsatz(name)
    boot = _secure_boot()
    teile = (boot[0] if isinstance(boot, tuple) else boot).split(" · ", 1)
    datum = _dmi("bios_date")
    return [
        _gruppe("Mainboard", ("Model", name, {"role": "hero", "d": _ohne_klammer(name)}),
                ("Manufacturer", vendor, {"role": "sub", "d": _hersteller(vendor)}),
                ("BIOS version", _dmi("bios_version"), {"role": "kpi", "tl": "BIOS"}),
                ("BIOS date", datum, {"role": "kpi", "d": _datum_lokal(datum)}),
                ("Boot mode", boot, {"role": "kpi", "d": teile[0], "ts": teile[1] if len(teile) > 1 else ""}),
                ("Board revision", _dmi("board_version")), ("Chipset (from the model name)", chipsatz),
                ("BIOS vendor", _dmi("bios_vendor")), ("BIOS release", _dmi("bios_release")),
                ("AGESA / firmware", _agesa()),
                hero=True, badges=[chipsatz], icon=disk_icon(["computer", "cpu"])),
        _gruppe("System", ("Manufacturer", _dmi("sys_vendor")), ("Product", _dmi("product_name")),
                ("Family", _dmi("product_family")),
                ("Chassis type", _GEHAEUSE.get(_dmi("chassis_type"), _dmi("chassis_type")))),
    ]


_VRAM_GDDR6X = re.compile(r"RTX (3070 Ti|3080|3090|4070|4080|4090)")


def sammle_gpu():
    karten = pci_karten(("VGA compatible controller", "3D controller", "Display controller"))
    smi = []   # NVIDIA : eine Zeile je Karte, in PCI-Reihenfolge
    if shutil.which("nvidia-smi"):
        for z in _ausgabe(["nvidia-smi", "--query-gpu=driver_version,memory.total,vbios_version,power.limit,"
                           "clocks.max.graphics,clocks.max.memory", "--format=csv,noheader,nounits"]).splitlines():
            smi.append([x.strip() for x in z.split(",")])
    nvidia_runde = 0
    res = []
    nv_version = _lese("/proc/driver/nvidia/version").splitlines()[:1]
    for k in karten:
        titel = "GPU " + k["slot"]
        hersteller = k["hersteller"]
        vram = vram_typ = ""
        treiber_v = modul_version(k["treiber"]) if k["treiber"] else ""
        mehr, kpis = [], []
        if "nvidia" in k["treiber"].lower() and nvidia_runde < len(smi) and len(smi[nvidia_runde]) >= 6:
            drv, mem, vbios, watt, mclk, memclk = smi[nvidia_runde]
            nvidia_runde += 1
            treiber_v = drv or treiber_v
            vram = ("%s GB (%s MiB)" % (round(int(mem) / 1024, 1), mem)) if mem.isdigit() else ""
            kpis = [("Max. GPU clock", (mclk + " MHz") if mclk.isdigit() else "", {"role": "kpi"}),
                    ("Power limit", (watt.split(".")[0] + " W") if watt not in ("", "[N/A]") else "", {"role": "kpi"})]
            mehr = [("VBIOS", vbios), ("Max. memory clock", (memclk + " MHz") if memclk.isdigit() else "")]
            if nv_version:
                roh = re.sub(r"\s+", " ", nv_version[0]).replace("NVRM version: ", "")
                m = re.search(r"NVIDIA UNIX (Open )?Kernel Module for \S+\s+(\S+)", roh)
                kurz = (m.group(2) + " · " + ("Open Kernel Module" if m.group(1) else "Kernel Module")) if m else ""
                mehr.append(("Kernel module", roh, {"d": kurz}))
        else:   # amdgpu u. a. : der Treiber meldet den Videospeicher in sysfs
            vt = _lese("/sys/bus/pci/devices/0000:%s/mem_info_vram_total" % k["slot"]) if k["slot"].count(":") == 1 else ""
            vram = ("%s GB" % round(int(vt) / 2 ** 30, 1)) if vt.isdigit() else ""
        typ_kurz = ""
        if _VRAM_GDDR6X.search(k["modell"]):
            vram_typ = _zw("{type} (from the model name)", type="GDDR6X")
            typ_kurz = "GDDR6X"
        pmax, paktuell = pcie_info(k["slot"])
        vram_kachel = (re.sub(r"\.0 GB", " GB", vram.split(" (")[0]) + " " + typ_kurz).strip() if vram else ""
        jetzt = _zw("now {link}", link=_mal(paktuell.replace("PCIe ", "")))[0] if paktuell and paktuell != pmax else ""
        res.append(_gruppe(titel, ("Model", (hersteller + " " + k["modell"]).strip(), {"role": "hero"}),
                           ("Subsystem", k["unter"], {"role": "sub"}),
                           ("Kernel driver", (k["treiber"] + (" " + treiber_v if treiber_v else "")).strip(), {"role": "sub"}),
                           ("VRAM", vram, {"role": "kpi", "d": vram_kachel}), *kpis,
                           ("PCIe link (max.)", pmax, {"role": "kpi", "d": _mal(pmax), "tl": "PCIe link", "ts": jetzt}),
                           ("VRAM type", vram_typ or "not exposed by the driver"),
                           ("Available modules", ", ".join(k["module"])), *mehr,
                           ("PCIe link (now)", _zw("{link} – idle power state may lower it", link=paktuell) if paktuell and paktuell != pmax else ""),
                           hero=True, badges=[k["slot"]], icon=disk_icon(["video-card", "video-display", "computer"])))
    return res


def sammle_display():
    sitzung = {"wayland": "Wayland", "x11": "X11"}.get(os.environ.get("XDG_SESSION_TYPE", "").lower(),
                                                       os.environ.get("XDG_SESSION_TYPE", ""))
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "")
    kwin = plasma = ""
    if "KDE" in desktop:
        for prog in ("kwin_wayland" if sitzung == "Wayland" else "kwin_x11", "kwin_wayland", "kwin_x11"):
            m = re.search(r"(\d+\.\d+[\d.]*)", _ausgabe([prog, "--version"], timeout=4)) if shutil.which(prog) else None
            if m:
                kwin = "KWin " + m.group(1) + " (" + prog + ")"
                break
        m = re.search(r"(\d+\.\d+[\d.]*)", _ausgabe(["plasmashell", "--version"], timeout=4)) if shutil.which("plasmashell") else None
        plasma = "Plasma " + m.group(1) if m else ""
    gl, vk = {}, ""
    if shutil.which("glxinfo"):
        for ligne in _ausgabe(["glxinfo", "-B"], timeout=8, env=dict(os.environ, LC_ALL="C")).splitlines():
            k, _, v = ligne.partition(": ")
            if k.startswith("OpenGL"):
                gl.setdefault(k.strip(), v.strip())
    vulkan = []
    if shutil.which("vulkaninfo"):
        out = _ausgabe(["vulkaninfo", "--summary"], timeout=10)
        m = re.search(r"Vulkan Instance Version:\s*(\S+)", out)
        vk = m.group(1) if m else ""
        for b in re.split(r"\nGPU\d+:", out)[1:]:
            def feld(n, b=b):
                mm = re.search(r"^\s*%s\s*=\s*(.+)$" % n, b, re.M)
                return mm.group(1).strip() if mm else ""
            vulkan.append(("Vulkan device", "%s · API %s · %s %s" % (feld("deviceName"), feld("apiVersion"), feld("driverName"), feld("driverInfo"))))
    def ver_treiber(t):   # « 4.6.0 NVIDIA 620.73.04 » / « OpenGL ES 3.2 Mesa 24.1 » / « 4.6 (Core Profile) Mesa 24.1 »
        m = re.match(r"^(?:OpenGL ES\s+)?(\d+(?:\.\d+)*)\s*(.*)$", t or "")
        return (m.group(1), re.sub(r"^\((?:Core|Compatibility) Profile\)\s*", "", m.group(2)).strip()) if m else ("", "")
    core = gl.get("OpenGL core profile version string") or gl.get("OpenGL version string", "")
    es = gl.get("OpenGL ES profile version string", "")
    gv, gt = ver_treiber(core)
    ev, et = ver_treiber(es)
    vk_treiber = re.sub(r"^.*? · API \S+ · ", "", vulkan[0][1]) if vulkan else ""
    vk_api = re.search(r" · API (\S+) · ", vulkan[0][1]) if vulkan else None
    kopf = ("Plasma", plasma, {"role": "hero", "d": ("KDE " + plasma) if "KDE" in desktop else plasma}) if plasma \
        else ("Desktop", desktop, {"role": "hero"})
    monitore = []
    for b in bildschirme():
        teile = [_zw("{w} × {h}", w=b["w"], h=b["h"]), b["hz"], b["name"], b["inch"],
                 _zw("scale {p}", p=b["scale"]) if b["scale"] else "",
                 _zw("preferred mode") if b["pref"] else (_zw("native {mode}", mode=b["nativ"]) if b["nativ"] else "")]
        monitore.append((b["port"], _verbinde(*teile), {"role": "mon", "mon": {
            "res": "%s × %s" % (b["w"], b["h"]), "name": b["name"], "inch": b["inch"], "port": b["port"], "hz": b["hz"],
            "scale": tr("Scale {p}").replace("{p}", b["scale"]) if b["scale"] else "", "pref": b["pref"]}}))
    return [
        _gruppe("Desktop & graphics APIs", kopf, ("Compositor", kwin, {"role": "sub"}),
                ("OpenGL", core, {"role": "kpi", "d": "OpenGL " + gv if gv else "", "tl": gt,
                                  "ts": tr("Core profile") if gl.get("OpenGL core profile version string") else ""}),
                ("OpenGL ES", es, {"role": "kpi", "d": "OpenGL ES " + ev if ev else "", "tl": et}),
                ("Vulkan", vk, {"role": "kpi", "d": "Vulkan " + vk if vk else "", "tl": vk_treiber,
                                "ts": _zw("device API {v}", v=vk_api.group(1))[0] if vk_api else ""}),
                ("Session type", sitzung), ("Desktop", desktop if plasma else ""),
                ("Renderer", gl.get("OpenGL renderer string")), ("OpenGL vendor", gl.get("OpenGL vendor string")),
                ("Compatibility profile", gl.get("OpenGL version string") if gl.get("OpenGL version string") != core else ""),
                *vulkan,
                hero=True, badges=[sitzung], akzent=True, icon=disk_icon(["preferences-desktop-display", "video-display", "computer"])),
        _gruppe("Displays", *monitore, breit=True, hero=True),
    ]


def _edid(port):
    """(Monitorname, Diagonale in Zoll) aus den EDID-Daten eines DRM-Ausgangs ; ("", 0.0) ohne Daten."""
    for p in glob.glob("/sys/class/drm/card*-%s/edid" % port):
        try:
            with open(p, "rb") as f:
                e = f.read(256)
        except OSError:
            continue
        if len(e) < 128 or e[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
            continue
        name = ""
        for i in range(54, 126, 18):
            b = e[i:i + 18]
            if b[0:3] == b"\x00\x00\x00" and b[3] == 0xFC:
                name = b[5:18].split(b"\n")[0].decode("ascii", "ignore").strip()
        zoll = 0.0
        if e[54] or e[55]:   # erster ausführlicher Zeitablauf : Bildgröße in mm (genauer als die cm-Angabe)
            wmm, hmm = e[66] | ((e[68] & 0xF0) << 4), e[67] | ((e[68] & 0x0F) << 8)
            if wmm and hmm:
                zoll = (wmm ** 2 + hmm ** 2) ** 0.5 / 25.4
        if not zoll and e[21] and e[22]:
            zoll = (e[21] ** 2 + e[22] ** 2) ** 0.5 / 2.54
        return name, zoll
    return "", 0.0


def bildschirme():
    """Aktive Bildschirme [{port, w, h, hz, scale, name, inch, pref, nativ}] : unter Plasma aus « kscreen-doctor -j »
    (Bildwiederholrate, Skalierung, bevorzugter Modus), sonst aus der DRM-Modusliste ; Name und Diagonale aus der EDID."""
    res = []
    daten = None
    if shutil.which("kscreen-doctor"):
        try:
            # ohne QT_QPA_PLATFORM : läuft DriveDeck erzwungen als xcb/offscreen, soll KScreen trotzdem den echten Compositor fragen
            umgebung = {k: v for k, v in ENV_C.items() if k != "QT_QPA_PLATFORM"}
            daten = json.loads(_ausgabe(["kscreen-doctor", "-j"], timeout=4, env=umgebung) or "null")
        except ValueError:
            daten = None
    for o in (daten or {}).get("outputs", []) if isinstance(daten, dict) else []:
        if not (o.get("enabled") and o.get("connected")):
            continue
        modes = {str(m.get("id")): m for m in o.get("modes", [])}
        cm = modes.get(str(o.get("currentModeId")), {})
        pm = modes.get(str((o.get("preferredModes") or [""])[0]), {})
        groesse = cm.get("size") or {}
        pg = pm.get("size") or {}
        if not groesse.get("width"):
            continue
        hz = float(cm.get("refreshRate") or 0)
        skala = float(o.get("scale") or 1)
        res.append({"port": o.get("name", ""), "w": groesse["width"], "h": groesse["height"],
                    "hz": ("%d Hz" % round(hz)) if hz else "", "scale": ("%d %%" % round(skala * 100)),
                    "pref": not pg.get("width") or (pg.get("width"), pg.get("height")) == (groesse["width"], groesse["height"]),
                    "nativ": "%s × %s" % (pg.get("width"), pg.get("height")) if pg.get("width") else ""})
    if not res:   # ohne KScreen : verbundene DRM-Ausgänge, die erste Zeile von « modes » ist der bevorzugte Modus
        for d in sorted(glob.glob("/sys/class/drm/card*-*")):
            if _lese(d + "/status") != "connected":
                continue
            m = re.match(r"^(\d+)x(\d+)", (_lire_texte(d + "/modes") or "").split("\n")[0].strip())
            if m:
                res.append({"port": os.path.basename(d).split("-", 1)[1], "w": int(m.group(1)), "h": int(m.group(2)),
                            "hz": "", "scale": "", "pref": True, "nativ": ""})
    for b in res:
        name, zoll = _edid(b["port"])
        b["name"] = name
        b["inch"] = ("%.1f″" % zoll).replace(".", DECIMAL).replace(DECIMAL + "0″", "″") if zoll >= 5 else ""
    return res


def sammle_ram():
    gesamt, _frei = lire_ram()
    swap = 0
    for ligne in (_lire_texte("/proc/meminfo") or "").splitlines():
        if ligne.startswith("SwapTotal:"):
            swap = int(ligne.split()[1]) * 1024
    zram = "zram" in (_lire_texte("/proc/swaps") or "")
    d = _DMI["daten"]
    kpis, zeilen, badges = [], [], []
    if d:
        belegt = [m for m in d["memory"] if m.get("Size", "").lower() not in ("no module installed", "")]
        erste = belegt[0] if belegt else {}
        a = d["array"]
        lauf = erste.get("Configured Memory Speed", erste.get("Configured Clock Speed", ""))
        badges = [erste.get("Type", "") if erste.get("Type", "") not in ("", "Unknown") else ""]
        kpis = [("Speed", erste.get("Speed"), {"role": "kpi", "ts": _zw("running {clock}", clock=lauf)[0] if lauf and lauf != erste.get("Speed") else ""}),
                ("Slots in use", _zw("{n} of {m}", n=len(belegt), m=a.get("Number Of Devices", len(d["memory"]))),
                 {"role": "kpi", "d": "%d / %s" % (len(belegt), a.get("Number Of Devices", len(d["memory"])))})]
        zeilen = [("Type", erste.get("Type")), ("Max. capacity", a.get("Maximum Capacity")),
                  ("Error correction", a.get("Error Correction Type"))]
    gruppen = [_gruppe("Memory", ("Installed (usable)", taille(gesamt), {"role": "kpi", "tl": "Installed"}),
                       ("Swap", (taille(swap) + (" (zram)" if zram else "")) if swap else "none",
                        {"role": "kpi", "d": taille(swap) if swap else "", "ts": "zram" if zram else ""}),
                       *kpis, *zeilen, hero=True, badges=badges, icon=disk_icon(["memory", "drive-harddisk", "computer"]))]
    if d:
        slots = []
        erste = next((m for m in d["memory"] if m.get("Size", "").lower() not in ("no module installed", "")), {})
        for m in d["memory"]:
            groesse = m.get("Size", "")
            if groesse.lower() in ("no module installed", ""):
                slots.append((m.get("Locator", "?"), "empty"))
                continue
            zahl = re.search(r"(\d+)", m.get("Configured Memory Speed", m.get("Configured Clock Speed", "")))   # « Unknown » -> None
            gk = "%s MT/s" % (zahl.group(1) if zahl else "0")
            tempo = _zw("{speed} (running {clock})", speed=m.get("Speed", ""), clock=gk) if gk != "0 MT/s" else m.get("Speed", "")
            slots.append((m.get("Locator", "?") + (" (%s)" % m["Bank Locator"] if m.get("Bank Locator") else ""),
                          _verbinde(*[x for x in (groesse, m.get("Type"), tempo, m.get("Manufacturer"), m.get("Part Number", "").strip(),
                                                  m.get("Form Factor"), _zw("rank {n}", n=m["Rank"]) if m.get("Rank") else "")
                                      if x and x not in ("Unknown",)])))
        gruppen.append(_gruppe("Memory modules", *slots, breit=True))
    else:
        gruppen.append(_gruppe("Memory modules", ("Slots, type, speed, manufacturer",
                                                  tr("needs administrator rights – use the button below"))))
    return gruppen


_MODUL_GRUPPEN = (
    ("Graphics", ("nvidia", "nvidia_drm", "nvidia_modeset", "nvidia_uvm", "amdgpu", "radeon", "i915", "xe", "nouveau")),
    ("Storage and filesystems", ("nvme", "nvme_core", "ahci", "drivetemp", "btrfs", "ext4", "xfs", "f2fs", "ntfs3", "vfat",
                                 "exfat", "zfs", "dm_crypt", "usb_storage", "uas")),
    ("Audio, input and USB", ("snd_hda_intel", "snd_usb_audio", "snd_sof", "xhci_hcd", "btusb", "hid_generic", "usbhid")),
    ("Virtualization", ("kvm", "kvm_amd", "kvm_intel", "vhost", "vboxdrv", "vfio_pci")),
)


def modul_liste():
    """{Name: (Größe in Bytes, abhängige Module)} aller geladenen Kernelmodule aus /proc/modules."""
    res = {}
    for ligne in (_lire_texte("/proc/modules") or "").splitlines():
        c = ligne.split()
        if len(c) >= 3:
            res[c[0]] = (int(c[1]), c[3].rstrip(",") if len(c) > 3 and c[3] != "-" else "")
    return res


def sammle_system():
    u = os.uname()
    ver = _lese("/proc/version")
    comp = re.search(r"\(((?:gcc|clang)[^)]*)\)", ver)
    bau = re.search(r"#\d+\s+(.*)$", ver)
    module = modul_liste()
    gruppen = [
        _gruppe("Operating system", ("Distribution", _os_name()), ("Init", (_ausgabe(["systemctl", "--version"]).splitlines() or [""])[0])),
        _gruppe("Kernel", ("Release", u.release), ("Architecture", u.machine), ("Compiler", comp.group(1) if comp else ""),
                ("Build", bau.group(1) if bau else ""), ("Loaded modules", len(module))),
    ]
    for titel, namen in _MODUL_GRUPPEN:
        zeilen = []
        for n in namen:
            if n in module:
                v = modul_version(n, tief=False)   # ein modinfo-Prozess pro Modul wäre hier zu teuer
                zeilen.append((n, _verbinde(_zw("version {v}", v=v) if v else "", "%d KB" % (module[n][0] // 1024),
                                            _zw("used by {list}", list=module[n][1].replace(",", ", ")) if module[n][1] else "")))
            elif os.path.isdir("/sys/module/" + n):
                zeilen.append((n, "built into the kernel"))
        gruppen.append(_gruppe(tr("{name} (modules)").replace("{name}", tr(titel)), *zeilen, en=titel + " (modules)", breit=True))
    pw = re.search(r"Linked with libpipewire (\S+)", _ausgabe(["pw-cli", "--version"], timeout=4)) if shutil.which("pw-cli") else None
    pa = re.search(r"Server Name:\s*(.+)", _ausgabe(["pactl", "info"], timeout=4)) if shutil.which("pactl") else None
    wp = re.search(r"(\d+\.\d+[\d.]*)", _ausgabe(["wireplumber", "--version"], timeout=4)) if shutil.which("wireplumber") else None
    alsa = _lese("/proc/asound/version").replace("Advanced Linux Sound Architecture Driver Version", "").strip(" .")
    karten = [(m.group(1), m.group(2).strip()) for m in
              re.finditer(r"^\s*(\d+) \[[^\]]*\]:\s*(.+?)\s*$", _lire_texte("/proc/asound/cards") or "", re.M)]
    gruppen.append(_gruppe("Audio subsystem", ("ALSA kernel driver", alsa), ("PipeWire", pw.group(1) if pw else ""),
                           ("WirePlumber", wp.group(1) if wp else ""), ("Pulse server", pa.group(1) if pa else ""),
                           *[(tr("Sound card {n}").replace("{n}", n), t, "Sound card " + n) for n, t in karten]))
    return gruppen


def sammle_netz():
    gruppen = []
    for k in pci_karten(("Ethernet controller", "Network controller", "Wireless controller")):
        v = modul_version(k["treiber"]) if k["treiber"] else ""
        pmax, pnow = pcie_info(k["slot"])
        gruppen.append(_gruppe(tr("Adapter {slot}").replace("{slot}", k["slot"]),
                               ("Model", (k["hersteller"] + " " + k["modell"]).strip()),
                               ("Subsystem", k["unter"]),
                               ("Kernel driver", (k["treiber"] + (" " + v if v else "")).strip()),
                               ("Available modules", ", ".join(k["module"])), ("PCIe link", pnow or pmax),
                               en="Adapter " + k["slot"]))
    zeilen = []
    try:
        namen = sorted(os.listdir("/sys/class/net"))
    except OSError:
        namen = []
    for n in namen:
        basis = "/sys/class/net/" + n
        if not os.path.exists(basis + "/device"):   # lo, Bridges, VPN und virtuelle Adapter haben kein Gerät dahinter
            continue
        treiber = os.path.basename(os.path.realpath(basis + "/device/driver")) if os.path.exists(basis + "/device/driver") else ""
        sp = _lese(basis + "/speed")
        wlan = os.path.exists(basis + "/wireless")
        zeilen.append(((_zw("{name} (Wi-Fi)", name=n) if wlan else _zw("{name} (Ethernet)", name=n))[0],
                       _verbinde(_zw("driver {name}", name=treiber) if treiber else "",
                                 _zw("connected") if _lese(basis + "/operstate") == "up" else _lese(basis + "/operstate"),
                                 (sp + " Mb/s") if sp.isdigit() and int(sp) > 0 else ""),
                       "%s (%s)" % (n, "Wi-Fi" if wlan else "Ethernet")))
    gruppen.append(_gruppe("Interfaces", *zeilen))
    return gruppen

# ---- Speicher & Busse : Controller mit PCIe-Link, USB-Host-Controller, USB-Geräte mit ausgehandelter Geschwindigkeit
_USB_TEMPO = {"1.5": "1.5 Mb/s (Low Speed)", "12": "12 Mb/s (Full Speed)", "480": "480 Mb/s (High Speed)",
              "5000": "5 Gb/s (SuperSpeed)", "10000": "10 Gb/s (SuperSpeed+)", "20000": "20 Gb/s (SuperSpeed+ 2x2)",
              "40000": "40 Gb/s (USB4)", "80000": "80 Gb/s (USB4 v2)"}


def usb_tempo(roh):
    """« 480 » -> « 480 Mb/s (High Speed) » ; unbekannte Werte mit Einheit."""
    roh = (roh or "").strip()
    return _USB_TEMPO.get(roh, (roh + " Mb/s") if roh else "")


def _pcie_link_text(slot):
    """« PCIe 4.0 x4 (max. PCIe 4.0 x4) » aus sysfs ; « » ohne Angaben."""
    pmax, pnow = pcie_info(slot)
    if pnow and pmax and pnow != pmax:
        return pnow + " (" + tr("max.") + " " + pmax + ")"
    return pnow or pmax


def sammle_busse():
    gruppen = []
    andere = []   # SATA/RAID : eine gemeinsame Karte, eine Zeile je Controller
    for k in pci_karten(("Non-Volatile memory controller", "SATA controller", "RAID bus controller", "Mass storage controller")):
        basis = "/sys/bus/pci/devices/" + (k["slot"] if k["slot"].count(":") == 2 else "0000:" + k["slot"])
        laufwerke = sorted({_lese(m).strip() for m in glob.glob(basis + "/nvme/nvme*/model")} - {""})
        if not os.path.isdir(basis + "/nvme"):
            andere.append((k["slot"], _verbinde((k["hersteller"] + " " + k["modell"]).strip(), k["treiber"], _pcie_link_text(k["slot"]))))
            continue
        kap = 0
        for f in glob.glob(basis + "/nvme/nvme*/nvme*n*/size"):
            kap += int(_lese(f) or 0) * 512 if _lese(f).isdigit() else 0
        fw = sorted({_lese(f) for f in glob.glob(basis + "/nvme/nvme*/firmware_rev")} - {""})
        link = _pcie_link_text(k["slot"])
        gruppen.append(_gruppe(tr("NVMe controller {slot}").replace("{slot}", k["slot"]),
                               ("Drive", ", ".join(laufwerke), {"role": "hero"}),
                               ("Model", (k["hersteller"] + " " + k["modell"]).strip(), {"role": "sub"}),
                               ("Capacity", taille(kap) if kap else "", {"role": "kpi"}),
                               ("PCIe link", link, {"role": "kpi", "d": _mal(link.split(" (")[0]),
                                                    "ts": _mal(link.split(" (", 1)[1].rstrip(")")) if " (" in link else ""}),
                               ("Kernel driver", k["treiber"], {"role": "kpi", "tl": "Driver"}),
                               ("Firmware", ", ".join(fw)),
                               en="NVMe controller " + k["slot"], hero=True, badges=[k["slot"]],
                               icon=disk_icon(["drive-harddisk-solidstate", "drive-harddisk"])))
    gruppen.append(_gruppe("SATA and RAID controllers", *andere))
    sata = []
    for link in sorted(glob.glob("/sys/class/ata_link/link*"), key=lambda x: int(re.sub(r"\D", "", x) or 0)):
        sp = _lese(link + "/sata_spd")
        if sp and sp != "<unknown>":
            sata.append((tr("SATA link {n}").replace("{n}", re.sub(r"\D", "", os.path.basename(link))), sp,
                         "SATA link " + re.sub(r"\D", "", os.path.basename(link))))
    gruppen.append(_gruppe("SATA links", *sata))
    gruppen.append(_gruppe("USB host controllers",
                           *[(k["slot"], _verbinde((k["hersteller"] + " " + k["modell"]).strip(), k["treiber"], _pcie_link_text(k["slot"])))
                             for k in pci_karten(("USB controller",))]))
    geraete = []
    for d in sorted(glob.glob("/sys/bus/usb/devices/*")):
        name = os.path.basename(d)
        if ":" in name or name.startswith("usb"):   # Schnittstellen und Root-Hubs auslassen
            continue
        produkt = _lese(d + "/product") or ("%s:%s" % (_lese(d + "/idVendor"), _lese(d + "/idProduct")))
        hersteller = _lese(d + "/manufacturer")
        titel = " ".join(x for x in (hersteller if hersteller and hersteller.lower() not in produkt.lower() else "", produkt) if x)
        ver = _lese(d + "/version")
        geraete.append((titel, _verbinde(usb_tempo(_lese(d + "/speed")), ("USB " + ver) if ver else "",
                                         _zw("port {port}", port=name),
                                         "%s:%s" % (_lese(d + "/idVendor"), _lese(d + "/idProduct")))))
    gruppen.append(_gruppe("USB devices", *geraete, breit=True))
    return gruppen


# ---- Sensoren & Lüfter : hwmon (ohne Root), alle 2 s, solange das Systemdaten-Fenster offen ist
_HWMON_ARTEN = (("CPU", ("k10temp", "coretemp", "zenpower", "cpu_thermal")),
                ("GPU", ("amdgpu", "radeon", "nouveau", "i915", "xe")),
                ("Memory modules", ("jc42", "spd5118", "ee1004")),
                ("Liquid cooler", ("x53", "x63", "x73", "kraken", "nzxt", "corsair", "aquacomputer", "d5next", "quadro",
                                   "octo", "farbwerk")),
                ("Mainboard", ("nct", "it8", "it87", "asus", "gigabyte", "dell_smm", "thinkpad", "f71", "w83", "acpitz",
                               "pch_", "nouveau")))


def _hwmon_titel(d, name):
    """(angezeigter Titel, englischer Titel) eines hwmon-Chips."""
    modell = _lese(d + "/device/model")
    if name == "nvme":
        return ((tr("NVMe drive") + " · " + modell) if modell else tr("NVMe drive"),
                ("NVMe drive · " + modell) if modell else "NVMe drive")
    if name == "drivetemp":
        return ((tr("SATA drive") + " · " + modell) if modell else tr("SATA drive"),
                ("SATA drive · " + modell) if modell else "SATA drive")
    for art, praefixe in _HWMON_ARTEN:
        if any(name.startswith(x) for x in praefixe):
            return tr(art) + " · " + name, art + " · " + name
    return name, name


def hwmon_lesen():
    """[(Schlüssel, Titel, Titel en, [(Sensor-Schlüssel, Name, Wert, Einheit)])] aus /sys/class/hwmon ; NVIDIA über nvidia-smi."""
    res = []
    for d in sorted(glob.glob("/sys/class/hwmon/hwmon*"), key=lambda x: int(re.sub(r"\D", "", os.path.basename(x)) or 0)):
        name = _lese(d + "/name") or os.path.basename(d)
        werte = []
        for art, einheit, teiler in (("temp", "°C", 1000.0), ("fan", "RPM", 1.0)):
            for f in sorted(glob.glob(d + "/%s*_input" % art), key=lambda x: int(re.sub(r"\D", "", os.path.basename(x)) or 0)):
                roh = _lese(f)
                if not re.match(r"^-?\d+$", roh):
                    continue
                n = re.sub(r"\D", "", os.path.basename(f))
                label = _lese(f.replace("_input", "_label"))
                if not label:
                    label = (tr("Fan {n}") if art == "fan" else tr("Temperature {n}")).replace("{n}", n)
                wert = int(roh) / teiler
                if art == "temp" and not 0 < wert < 127:   # nicht angeschlossene Fühler melden -1, 0, 127,5 oder 255 °C
                    continue
                werte.append((art + n, label, wert, einheit))
        if werte:
            titel, en = _hwmon_titel(d, name)
            res.append((os.path.basename(d) + ":" + name, titel, en, werte))
    # Fühler der Speichermodule (jc42, spd5118 …, je Modul ein Chip) : eine gemeinsame Karte « Arbeitsspeicher »
    module = [r for r in res if r[2].startswith("Memory modules")]
    if len(module) > 1:
        werte = [("temp%d" % i, tr("Module {n}").replace("{n}", str(i + 1)), w[0][2], w[0][3]) for i, (_k, _t, _e, w) in enumerate(module)]
        res = [r for r in res if r not in module]
        res.insert(0, ("memory", tr("Memory"), "Memory", werte))
    if shutil.which("nvidia-smi"):
        for z in _ausgabe(["nvidia-smi", "--query-gpu=index,name,temperature.gpu,fan.speed",
                           "--format=csv,noheader,nounits"], timeout=3).splitlines():
            t = [x.strip() for x in z.split(",")]
            if len(t) >= 4:
                werte = []
                if re.match(r"^\d+(\.\d+)?$", t[2]):
                    werte.append(("temp", tr("GPU core"), float(t[2]), "°C"))
                if re.match(r"^\d+(\.\d+)?$", t[3]):
                    werte.append(("fan", tr("Fan"), float(t[3]), "%"))
                if werte:
                    res.append(("nvidia" + t[0], tr("GPU") + " · " + t[1], "GPU · " + t[1], werte))
    # logische Reihenfolge : CPU, GPU, Arbeitsspeicher, Mainboard, Kühlung, Laufwerke, Rest
    rang = ("CPU", "GPU", "Memory", "Mainboard", "Liquid cooler", "NVMe drive", "SATA drive")
    res.sort(key=lambda r: next((i for i, x in enumerate(rang) if r[2].startswith(x)), len(rang)))
    return res


_SENSOR_NAMEN: dict[str, str] = {}   # Produktnamen für die Sensor-Karten : einmal je Sitzung gelesen


def sensor_titel(titel, en):
    """(Titel, [Plakette]) einer Sensor-Karte : der Produktname, wo er bekannt ist (CPU, Hauptplatine, Laufwerk, GPU), daneben
    der Chip bzw. die Quelle als Plakette – « CPU · k10temp » -> (« AMD Ryzen 9 5900X », [« k10temp »])."""
    art, _, rest = en.partition(" · ")
    if not rest:
        return titel, []
    if art in ("NVMe drive", "SATA drive"):
        return rest, [art.split()[0]]
    if art == "GPU" and " " in rest:   # NVIDIA über nvidia-smi : der Name steht schon im Titel
        return rest, ["nvidia-smi"]
    if art == "CPU":
        if "cpu" not in _SENSOR_NAMEN:
            _SENSOR_NAMEN["cpu"] = _cpu_kurz(_cpu_info()[0])
        return _SENSOR_NAMEN["cpu"] or tr("CPU"), [rest]
    if art == "Mainboard":
        if "board" not in _SENSOR_NAMEN:
            _SENSOR_NAMEN["board"] = _ohne_klammer(_dmi("board_name"))
        return _SENSOR_NAMEN["board"] or tr("Mainboard"), [rest]
    return tr(art), [rest]


def sensor_text(wert, einheit):
    if einheit == "°C":
        return ("%.1f °C" % wert).replace(".", DECIMAL)
    return "%d %s" % (round(wert), einheit)


# ---- Lüfter der Hauptplatine : Regelung nur anzeigen (rein lesend, kein Schreibzugriff auf pwmN) ---------------------
_FANCONTROL = [-1e9, False]   # (monotonic, aktiv) : systemctl höchstens alle 10 s


def fancontrol_aktiv():
    """Läuft der fancontrol-Dienst (lm_sensors) ? Ergebnis 10 s gemerkt."""
    jetzt = time.monotonic()
    if jetzt - _FANCONTROL[0] > 10:
        _FANCONTROL[0] = jetzt
        _FANCONTROL[1] = bool(shutil.which("systemctl")) and \
            _ausgabe(["systemctl", "is-active", "fancontrol"], timeout=2).strip() == "active"
    return _FANCONTROL[1]


def pwm_kanaele(d):
    """{Kanal: (pwmN_enable, pwmN)} der PWM-Ausgänge eines hwmon-Chips."""
    res = {}
    for f in glob.glob(d + "/pwm*_enable"):
        m = re.match(r"^pwm(\d+)_enable$", os.path.basename(f))
        if not m:
            continue
        e, p = _lese(f), _lese(d + "/pwm" + m.group(1))
        if re.match(r"^\d+$", e) and re.match(r"^\d+$", p):
            res[int(m.group(1))] = (int(e), int(p))
    return res


def _pwm_prozent(p):
    return round(p * 100 / 255)


def luefter_regelung(d):
    """Wer regelt die Lüfter eines Hauptplatinen-Chips ? {v, ven} ; None ohne PWM-Ausgänge. Liest nur, schreibt nie."""
    kan = pwm_kanaele(d)
    if not kan:
        return None
    manuell = [p for e, p in kan.values() if e == 1]
    if fancontrol_aktiv():
        v, ven = tr("fancontrol active"), "fancontrol active"
    elif manuell:   # von außen gesetzt (pwmconfig, ein anderes Werkzeug …) : nur anzeigen
        pz = "%d %%" % _pwm_prozent(sum(manuell) / len(manuell))
        v, ven = tr("Manual · {p}").replace("{p}", pz), "Manual · " + pz
    else:
        v, ven = tr("BIOS automatic"), "BIOS automatic"
    return {"v": v, "ven": ven}


# ---- Netzwerk : aktive Verbindung (Standardroute) und Datenverbrauch -------------------------------------------------
def standard_route():
    """(Schnittstelle, IPv4-Gateway) der Standardroute mit der kleinsten Metrik ; ("", "") ohne Route."""
    beste = None
    for z in (_lire_texte("/proc/net/route") or "").splitlines()[1:]:
        f = z.split()
        if len(f) >= 7 and f[1] == "00000000" and int(f[3], 16) & 2:
            metrik = int(f[6])
            if beste is None or metrik < beste[0]:
                beste = (metrik, f[0], socket.inet_ntoa(struct.pack("<L", int(f[2], 16))))
    return (beste[1], beste[2]) if beste else ("", "")


def ipv6_gateway(iface):
    for z in (_lire_texte("/proc/net/ipv6_route") or "").splitlines():
        f = z.split()
        if len(f) >= 10 and f[0] == "0" * 32 and f[1] == "00" and f[9] == iface and f[4] != "0" * 32:
            return str(ipaddress.IPv6Address(bytes.fromhex(f[4])))
    return ""


def ipv4_adresse(iface):
    """« 192.168.1.10/24 » über SIOCGIFADDR / SIOCGIFNETMASK (ohne Root, ohne « ip ») ; « » ohne Adresse."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            name = struct.pack("256s", iface[:15].encode())
            adr = socket.inet_ntoa(fcntl.ioctl(sk.fileno(), 0x8915, name)[20:24])
            maske = socket.inet_ntoa(fcntl.ioctl(sk.fileno(), 0x891B, name)[20:24])
        return "%s/%d" % (adr, ipaddress.IPv4Network("0.0.0.0/" + maske).prefixlen)
    except (OSError, ValueError):
        return ""


def ipv6_adressen(iface):
    """Globale IPv6-Adressen (sonst die link-lokale) einer Schnittstelle aus /proc/net/if_inet6."""
    global6, lokal = [], []
    for z in (_lire_texte("/proc/net/if_inet6") or "").splitlines():
        f = z.split()
        if len(f) >= 6 and f[5] == iface:
            adr = "%s/%d" % (ipaddress.IPv6Address(bytes.fromhex(f[0])), int(f[2], 16))
            (global6 if f[3] == "00" else lokal).append(adr)
    return global6 or lokal


def dns_server():
    """Aktive DNS-Server ; beim Stub von systemd-resolved (127.0.0.53) die Server dahinter."""
    def lesen(pfad):
        return [z.split()[1] for z in (_lire_texte(pfad) or "").splitlines() if z.startswith("nameserver") and len(z.split()) > 1]
    eintraege = lesen("/etc/resolv.conf")
    if eintraege and all(e.startswith("127.0.0.53") for e in eintraege):
        hinter = lesen("/run/systemd/resolve/resolv.conf")
        if hinter:
            return hinter
    return eintraege


def physische_schnittstellen():
    """Schnittstellen mit echtem Gerät dahinter (kein lo, keine Brücken, VPN- oder Container-Netze)."""
    try:
        return sorted(n for n in os.listdir("/sys/class/net") if os.path.exists("/sys/class/net/%s/device" % n))
    except OSError:
        return []


def netz_summen():
    """(empfangen, gesendet) in Bytes seit dem Start, über alle physischen Schnittstellen."""
    rx = tx = 0
    for n in physische_schnittstellen():
        a, b = _lese("/sys/class/net/%s/statistics/rx_bytes" % n), _lese("/sys/class/net/%s/statistics/tx_bytes" % n)
        rx += int(a) if a.isdigit() else 0
        tx += int(b) if b.isdigit() else 0
    return rx, tx


NET_USAGE = os.path.join(DATA_DIR, "net_usage.json")


class NetzZaehler:
    """Eigener Verbrauchszähler ohne Abhängigkeiten : summiert die Zuwächse der Kernel-Zähler je Tag. Die boot_id erkennt
    einen Neustart (die Kernel-Zähler beginnen dann bei 0) ; ein kleinerer Zählerstand ohne Neustart (Schnittstelle neu)
    zählt ab 0. Gespeichert wird höchstens alle 5 Minuten und beim Beenden ; Tage älter als 400 Tage fallen weg."""

    def __init__(self, pfad=NET_USAGE):
        self.pfad = pfad
        self.sperre = threading.Lock()
        self.gespeichert = 0.0
        try:
            with open(pfad, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict) or not isinstance(d.get("days"), dict):
                raise ValueError
        except (OSError, ValueError):
            d = {}
        self.boot = str(d.get("boot_id", ""))
        last = d.get("last") or [0, 0]
        self.last = (int(last[0]), int(last[1])) if isinstance(last, list) and len(last) == 2 else (0, 0)
        self.tage = {k: [int(v[0]), int(v[1])] for k, v in (d.get("days") or {}).items()
                     if isinstance(v, list) and len(v) == 2 and re.match(r"^\d{4}-\d{2}-\d{2}$", k)}
        self.seit = str(d.get("since", "")) or datetime.date.today().isoformat()

    def stichprobe(self, speichern=False):
        boot = _lese("/proc/sys/kernel/random/boot_id")
        rx, tx = netz_summen()
        with self.sperre:
            if boot and boot == self.boot:
                drx = rx - self.last[0] if rx >= self.last[0] else rx
                dtx = tx - self.last[1] if tx >= self.last[1] else tx
            else:   # Neustart (oder erster Lauf) : alles seit dem Start
                drx, dtx = rx, tx
            heute = datetime.date.today().isoformat()
            t = self.tage.setdefault(heute, [0, 0])
            t[0] += drx
            t[1] += dtx
            self.boot, self.last = boot, (rx, tx)
            if speichern or time.monotonic() - self.gespeichert > 300:
                self._speichern()

    def _speichern(self):
        grenze = (datetime.date.today() - datetime.timedelta(days=400)).isoformat()
        self.tage = {k: v for k, v in self.tage.items() if k >= grenze}
        try:
            os.makedirs(os.path.dirname(self.pfad), exist_ok=True)
            schreibe_atomar(self.pfad, json.dumps({"boot_id": self.boot, "last": list(self.last), "since": self.seit,
                                                   "days": self.tage}))
            self.gespeichert = time.monotonic()
        except OSError as e:
            print("[drivedeck] data usage:", e)

    def summen(self):
        """{heute, woche, monat} als [empfangen, gesendet] ; Woche ab Montag, Monat ab dem 1."""
        heute = datetime.date.today()
        grenzen = (("heute", heute), ("woche", heute - datetime.timedelta(days=heute.weekday())), ("monat", heute.replace(day=1)))
        res = {"heute": [0, 0], "woche": [0, 0], "monat": [0, 0]}
        with self.sperre:
            for tag, (r, t) in self.tage.items():
                for name, ab in grenzen:
                    if ab.isoformat() <= tag <= heute.isoformat():
                        res[name][0] += r
                        res[name][1] += t
        return res


_VNSTAT: dict[str, Any] = {"zeit": -1e9, "daten": None}


def vnstat_summen():
    """({heute, woche, monat}, angelegt) aus « vnstat --json » (alle Schnittstellen) ; angelegt ist das Datum, ab dem die
    Datenbank lückenlos zählt (die jüngste Schnittstelle). None ohne vnstat, ohne Tageswerte oder wenn der Dienst steht :
    vnstat schreibt « updated » bei jedem Speichern (alle 5 Minuten, ohne aktive Schnittstelle alle 30) ; ist der jüngste
    Stand älter als 45 Minuten, wären heute, Woche und Monat eingefroren – dann zählt der eigene Zähler. 60 s gemerkt."""
    if not shutil.which("vnstat"):
        return None
    if time.monotonic() - _VNSTAT["zeit"] < 60:
        return _VNSTAT["daten"]
    _VNSTAT["zeit"] = time.monotonic()
    try:
        d = json.loads(_ausgabe(["vnstat", "--json", "d", "40"], timeout=5) or "{}")
    except ValueError:
        d = {}
    heute = datetime.date.today()
    grenzen = (("heute", heute), ("woche", heute - datetime.timedelta(days=heute.weekday())), ("monat", heute.replace(day=1)))
    res = {"heute": [0, 0], "woche": [0, 0], "monat": [0, 0]}
    gefunden = False
    angelegt: list[datetime.date] = []
    aktualisiert: list[float] = []
    for iface in (d.get("interfaces", []) or []) if isinstance(d, dict) else []:
        u = (iface.get("updated") or {}).get("timestamp")
        if isinstance(u, (int, float)):
            aktualisiert.append(float(u))
        c = (iface.get("created") or {}).get("date") or {}
        try:
            angelegt.append(datetime.date(int(c["year"]), int(c["month"]), int(c["day"])))
        except (KeyError, ValueError, TypeError):
            angelegt.append(heute)   # ohne Angabe : als heute angelegt behandeln (deckt keinen vollen Zeitraum ab)
        for tag in ((iface.get("traffic") or {}).get("day") or []):
            dt = tag.get("date") or {}
            try:
                datum = datetime.date(int(dt["year"]), int(dt["month"]), int(dt["day"]))
            except (KeyError, ValueError, TypeError):
                continue
            gefunden = True
            for name, ab in grenzen:
                if ab <= datum <= heute:
                    res[name][0] += int(tag.get("rx", 0))
                    res[name][1] += int(tag.get("tx", 0))
    steht = bool(aktualisiert) and time.time() - max(aktualisiert) > 45 * 60   # Dienst gestoppt : Datenbank veraltet
    _VNSTAT["daten"] = (res, max(angelegt)) if gefunden and angelegt and not steht else None
    return _VNSTAT["daten"]


def _bytes_text(n):
    if n >= 1024 ** 3:
        return taille(n)
    if n >= 1024 ** 2:
        return ("%.1f " % (n / 1024 ** 2)).replace(".", DECIMAL) + tr("MB")
    return "%d %s" % (round(n / 1024), tr("KB"))


def _rate_text(bps):
    if bps >= 1024 ** 2:
        return ("%.1f " % (bps / 1024 ** 2)).replace(".", DECIMAL) + tr("MB/s")
    return "%d %s" % (round(bps / 1024), tr("KB/s"))


def netz_live(zaehler, vorher, bericht_netz):
    """(Gruppen, Messung) des Netzwerk-Reiters : aktive Verbindung, Adapter dieser Verbindung, Datenverbrauch (volle Breite),
    dann die übrigen Adapter und Schnittstellen aus dem Bericht. vorher : (monotonic, rx, tx) der letzten Messung."""
    iface, gw4 = standard_route()
    rx, tx = netz_summen()
    jetzt = time.monotonic()
    rate = ("", "")
    if vorher and jetzt > vorher[0]:
        dt = jetzt - vorher[0]
        rate = (_rate_text(max(0, rx - vorher[1]) / dt), _rate_text(max(0, tx - vorher[2]) / dt))
    gruppen = []
    slot = ""
    if iface:
        basis = "/sys/class/net/" + iface
        wlan = os.path.exists(basis + "/wireless")
        sp = _lese(basis + "/speed")
        zustand = _lese(basis + "/operstate")
        geraet = os.path.realpath(basis + "/device") if os.path.exists(basis + "/device") else ""
        slot = os.path.basename(geraet).removeprefix("0000:") if geraet else ""
        dup = _lese(basis + "/duplex")
        tempo = ""
        if sp.isdigit() and int(sp) > 0:
            tempo = _verbinde(sp + " Mb/s", _zw("full duplex") if dup == "full" else (_zw("half duplex") if dup == "half" else ""))
        gruppen.append(_gruppe("Active connection",
                               ("Interface", _zw("{name} (Wi-Fi)", name=iface) if wlan else _zw("{name} (Ethernet)", name=iface)),
                               ("Status", _zw("connected") if zustand == "up" else zustand),
                               ("Link speed", tempo),
                               ("IPv4 address", ipv4_adresse(iface)),
                               ("IPv6 address", "\n".join(ipv6_adressen(iface)[:3])),
                               ("Default gateway", "\n".join(x for x in (gw4, ipv6_gateway(iface)) if x)),
                               ("DNS servers", "\n".join(dns_server()[:4])),
                               ("MAC address", _lese(basis + "/address"))))
    rest = [g for g in (bericht_netz or []) if g]
    adapter = next((g for g in rest if slot and g.get("en") == "Adapter " + slot), None)
    if adapter:   # Adapter der aktiven Verbindung gleich neben der Verbindung
        rest.remove(adapter)
        gruppen.append(dict(adapter, title=tr("Network adapter"), en="Network adapter"))
    elif iface:   # USB-Netzwerk u. a. ohne PCI-Eintrag : wenigstens der Treiber
        tr_pfad = "/sys/class/net/%s/device/driver" % iface
        gruppen.append(_gruppe("Network adapter", ("Kernel driver", os.path.basename(os.path.realpath(tr_pfad)) if os.path.exists(tr_pfad) else "")))
    # Je Zeitraum : vnstat nur, wenn seine Datenbank den ganzen Zeitraum abdeckt (vor dessen Beginn angelegt) ; sonst der
    # eigene Zähler – ein frisch installiertes vnstat kennt sonst nur die letzten Minuten
    vn = vnstat_summen()
    eigen = zaehler.summen()
    heute = datetime.date.today()
    beginn = {"heute": heute, "woche": heute - datetime.timedelta(days=heute.weekday()), "monat": heute.replace(day=1)}
    zeilen = [("Right now", ["↓ " + rate[0], "↑ " + rate[1], ""] if rate[0] else ["–", "–", ""]),
              ("This session (since boot)", [_bytes_text(rx), _bytes_text(tx), _bytes_text(rx + tx)])]
    quellen = set()
    for en, name in (("Today", "heute"), ("This week", "woche"), ("This month", "monat")):
        mit_vn = vn is not None and vn[1] < beginn[name]
        quellen.add("vnstat" if mit_vn else "eigen")
        r, t = (vn[0] if mit_vn and vn else eigen)[name]
        zeilen.append((en, [_bytes_text(r), _bytes_text(t), _bytes_text(r + t)]))
    eigen_text = _zw("counted by DriveDeck since {date}", date=zaehler.seit)
    if quellen == {"vnstat"}:
        quelle = "vnstat"
    elif "vnstat" in quellen and vn:
        quelle = _verbinde(_zw("vnstat since {date}", date=vn[1].isoformat()), eigen_text)
    else:
        quelle = eigen_text
    zeilen.append(("Source", quelle))
    gruppen.append(_gruppe("Data usage", *zeilen, breit=True, spalten=["Download", "Upload", "Total"]))
    return [g for g in gruppen + rest if g], (jetzt, rx, tx)


_BERICHT: list[Any] = [None]
_TRIM = {"laeuft": False, "zuletzt": 0.0}
_TRIM_SPERRE = threading.Lock()


def trim_memory():
    """Python-Müll einsammeln und freie glibc-Seiten ans System zurückgeben (malloc_trim) ; ohne glibc ein No-op."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass
_BERICHT_SPERRE = threading.Lock()


def _sicher(fn):
    try:
        return [g for g in fn() if g]
    except Exception as e:   # ein ungewohntes Format darf nur seinen Abschnitt kosten, nicht den ganzen Bericht
        print("[drivedeck] system data %s:" % fn.__name__, e)
        return []


def lade_bericht(neu=False):
    """Vollständiger Bericht {categories, modules, needsRoot, generated}. Die Abschnitte werden parallel gelesen ;
    das Ergebnis bleibt für die Sitzung im Speicher (die Hardware ändert sich im Betrieb nicht)."""
    with _BERICHT_SPERRE:
        if _BERICHT[0] is not None and not neu:
            for c in _BERICHT[0]["categories"]:   # USB-Geräte kommen und gehen : diese Kategorie immer frisch
                if c["id"] == "storage":
                    c["groups"] = _sicher(sammle_busse)
            return _BERICHT[0]
        if _DMI["daten"] is None:
            _dmi_ohne_root()
        namen = ("cpu", "board", "gpu", "display", "ram", "system", "net", "busse")
        funktionen = (sammle_cpu, sammle_board, sammle_gpu, sammle_display, sammle_ram, sammle_system, sammle_netz, sammle_busse)
        from concurrent.futures import ThreadPoolExecutor   # lädt logging/inspect mit (~12 ms) : nicht beim Start
        with ThreadPoolExecutor(max_workers=8) as pool:
            ergebnis = dict(zip(namen, pool.map(_sicher, funktionen)))
        kat = lambda i, en, ic, gr: {"id": i, "en": en, "title": tr(en), "icon": disk_icon(ic), "groups": gr}
        _BERICHT[0] = {
            "categories": [
                kat("cpu", "CPU & Board", ["cpu", "computer"],   # Prozessor neben der Hauptplatine, danach die Nebenkarten
                    ergebnis["cpu"][:1] + ergebnis["board"][:1] + ergebnis["cpu"][1:] + ergebnis["board"][1:]),
                kat("gpu", "GPU & Display", ["video-card", "video-display"], ergebnis["gpu"] + ergebnis["display"]),
                kat("ram", "Memory", ["memory", "drive-harddisk"], ergebnis["ram"]),
                kat("storage", "Storage & buses", ["drive-harddisk", "media-flash", "drive-removable-media"], ergebnis["busse"]),
                kat("system", "System & Drivers", ["preferences-system", "computer"], ergebnis["system"]),
                kat("net", "Network", ["network-wired", "network-workgroup"], ergebnis["net"])],
            "modules": sorted(modul_liste()),
            "needsRoot": _DMI["daten"] is None and bool(shutil.which("pkexec")) and bool(shutil.which("dmidecode")),
            "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "version": APP_VERSION}
        return _BERICHT[0]


def bericht_text(b):
    """Vollständiger Bericht als Text : englische Bezeichnungen, damit er sich überall weitergeben lässt."""
    z = ["DriveDeck system report", "Version %s · %s" % (b.get("version", ""), b.get("generated", ""))]
    for c in b["categories"]:
        z += ["", "=== %s ===" % c["en"]]
        for g in c["groups"]:
            z += ["", "[%s]" % g.get("en", g["title"])] + ["  %s: %s" % (i.get("en", i["k"]), i.get("ven", i["v"])) for i in g["items"]]
    z += ["", "=== All loaded kernel modules (%d) ===" % len(b["modules"]), ", ".join(b["modules"]), ""]
    return "\n".join(z)


def specs_text(zeilen):
    """Reiner Text zum Weitergeben (Forum, Discord) : immer englische Bezeichnungen, damit jeder sie versteht."""
    kopf = "System specs (DriveDeck %s)" % APP_VERSION
    return "\n".join([kopf] + ["%s: %s" % (z["en"], " — ".join(z["lines"])) for z in zeilen])


def stats_messen():
    """Zählerstände für die Live-Werte : (Zeit, CPU, Netz, RAM). Drei kleine Dateien in /proc, unter 1 ms."""
    return time.monotonic(), lire_cpu(), lire_netz(), lire_ram()


def stats_werte(vor, jetzt, disks, extra):
    """Live-Werte aus zwei Messungen : CPU und Netz sind Zähler, die Rate ist die Differenz geteilt durch die Zeit dazwischen."""
    dt = max(jetzt[0] - vor[0], 1e-3)
    d_idle, d_ges = jetzt[1][0] - vor[1][0], jetzt[1][1] - vor[1][1]
    ram_gesamt, ram_frei = jetzt[3]
    belegt, gesamt = speicher_summe(disks)
    return {"cpu": max(0, min(100, round(100 * (1 - d_idle / d_ges)))) if d_ges > 0 else 0,   # d_ges <= 0 : Standby/Zählersprung
            "ramUsed": ram_gesamt - ram_frei, "ramTotal": ram_gesamt,
            "down": max(jetzt[2][0] - vor[2][0], 0) / dt, "up": max(jetzt[2][1] - vor[2][1], 0) / dt,
            "diskUsed": belegt, "diskTotal": gesamt, "uptime": laufzeit(), **extra}


class Backend(QObject):
    disksChanged = pyqtSignal()
    networksChanged = pyqtSignal()
    messageRequested = pyqtSignal(str, str)
    trimmed = pyqtSignal()   # nach dem Trim : QML-Komponenten-Cache der Engine im GUI-Thread aufräumen
    sharesFound = pyqtSignal(list)
    sharesError = pyqtSignal(str)
    smartReady = pyqtSignal(str, str)
    smartInfoChanged = pyqtSignal()
    driveInfoChanged = pyqtSignal()
    compactToolbarChanged = pyqtSignal()
    colorsChanged = pyqtSignal()
    notificationsChanged = pyqtSignal()
    displayPrefsChanged = pyqtSignal()   # Live-Anzeigen und Symbolstil
    paneWidthsChanged = pyqtSignal()     # Breite von Seitenleiste und Inspector
    sensorsUpdated = pyqtSignal(list)   # Hintergrund-Thread -> GUI-Thread
    sensorsChanged = pyqtSignal()
    netLiveUpdated = pyqtSignal(list)
    netLiveChanged = pyqtSignal()
    unmountAdminOffered = pyqtSignal(str, str)   # Einhängepunkt, Name : umount ohne Rechte -> einmal pkexec anbieten
    _smartGelesen = pyqtSignal(str, object)   # Thread -> GUI-Thread (verbunden in __init__)
    _laufwerkGelesen = pyqtSignal(str, object)   # dito, Modell und Seriennummer
    netUpdated = pyqtSignal(list)
    disksUpdated = pyqtSignal(list)
    printersUpdated = pyqtSignal(list)
    printersChanged = pyqtSignal()
    ioChanged = pyqtSignal()
    clickModeChanged = pyqtSignal()
    trashChanged = pyqtSignal()
    sysInfoChanged = pyqtSignal()
    trimChanged = pyqtSignal()
    warnThresholdChanged = pyqtSignal()
    customNameChanged = pyqtSignal()
    pinsChanged = pyqtSignal()
    tempChanged = pyqtSignal()
    tempUpdated = pyqtSignal(dict)
    dirsListed = pyqtSignal(str, list)
    ioUpdated = pyqtSignal(dict)
    keepRunningChanged = pyqtSignal()
    raiseRequested = pyqtSignal()   # ein zweiter Start soll das vorhandene Fenster nach vorn holen
    pinsUpdated = pyqtSignal(int, list)
    statsChanged = pyqtSignal()
    updatesChanged = pyqtSignal()
    statsUpdated = pyqtSignal(dict)
    specsReady = pyqtSignal(list)
    reportReady = pyqtSignal("QVariantMap")   # nicht « dict » : das käme in QML als undurchsichtiges Python-Objekt an

    def __init__(self, verzoegert=False, stats_vor=None):
        """verzoegert : die Hintergrund-Threads (Laufwerke, Netz, Drucker, Sensoren …) erst mit hintergrundStarten() loslaufen
        lassen. main() startet sie nach dem ersten gezeichneten Bild ; bis dahin zeigt das Fenster die gespeicherten Caches.
        stats_vor : Messung (stats_messen) vom Programmanfang ; mit ihr stehen die Live-Werte schon im ersten Bild."""
        super().__init__()
        self._wartend: list[threading.Thread] | None = [] if verzoegert else None
        # fensterAktiv : solange das Fenster minimiert/versteckt ist, ruhen alle Abfrage-Threads (CPU, Prozessstarts,
        # Netzwerk-Sonden). Beim Wiedereinblenden wird sofort neu gelesen.
        self._aktiv = True
        self._aktivEvent = threading.Event()
        self._aktivEvent.set()
        self._pinGen = 0
        # Gebündeltes Speichern : Slider, Resize und Abschnitte rufen oft in schneller Folge ; geschrieben wird einmal, 300 ms nach
        # der letzten Änderung (je Schlüssel gewinnt der letzte Stand), und sicher beim Beenden (shutdown)
        self._spaeter = {}
        self._spaeterTimer = QTimer(self)
        self._spaeterTimer.setSingleShot(True)
        self._spaeterTimer.setInterval(300)
        self._spaeterTimer.timeout.connect(self.speichernJetzt)
        self.pinsUpdated.connect(self._setPinInfos)
        self._stats = {}
        try:   # Standard-Dateimanager (inode/directory) : nur Dateien lesen, einmal beim Start
            self._dateimanager = standard_dateimanager()
        except Exception as e:
            print("[drivedeck] file manager:", e)
            self._dateimanager = None
        self._tools = None
        self._privLaeuft = False
        self.statsUpdated.connect(self._setStats)
        # Symbolnamen der Hardware-Übersicht im GUI-Thread auflösen, bevor ein Hintergrund-Thread sie braucht (QIcon gehört
        # nicht in Hintergrund-Threads) ; im verzögerten Start erst in hintergrundStarten : ~20 ms weniger bis zum ersten Bild
        if self._wartend is None:
            symbole_vorwaermen()
        self._specs = []
        self.specsReady.connect(self._keepSpecs)
        self._bericht = None
        self.reportReady.connect(self._keepReport)
        self._disks = charger_cache_disques()   # sofort sichtbar, wird gleich vom Thread aktualisiert
        self._networks = charger_cache_reseau()
        self._printers = charger_cache_imprimantes()
        self.disksUpdated.connect(self._setDisks)
        self.netUpdated.connect(self._setNetworks)
        self.printersUpdated.connect(self._setPrinters)
        self._diskWake = threading.Event()
        self._smartctlLaeuft: dict[str, dict] = {}   # Platte -> {"bericht": Fenster zeigen} ; geschützt durch _SMART_SPERRE
        self._netWake = threading.Event()
        self._prnWake = threading.Event()
        self._los(threading.Thread(target=lambda: sync_places(load_net_locations()), daemon=True))
        self._scanners = scanner_zusammenfassen(charger_cache_scanners())   # scannersInfo : dernière liste connue (alte Dubletten weg)
        self._scanTrouves = {s["device"] for s in self._scanners}
        self._scanWake = threading.Event()
        self._schleifen = []   # die Dauer-Threads : beim Beenden kurz abwarten (shutdown)
        self._starten(self._scanLoop)
        self._einst = lade_einstellungen()
        self._toene = farben_anwenden(QApplication.instance(), self._einst["appearance"], self._einst["color_theme"])
        self._einfachklick = einfachklick_aktiv(self._einst["click_mode"])
        self._kdeglobalsBeobachten()
        self._smartInfo: dict[str, dict] = {}   # Gerät -> SMART-Kennzahlen über udisks2 (siehe smart_udisks)
        self._smartLaeuft: set[str] = set()
        self._smartZeit: dict[str, float] = {}
        self._smartGelesen.connect(self._smartSetzen)
        self._driveInfo: dict[str, dict] = {}   # Gerät -> Modell, Firmware, Seriennummer, Bauart (nur im Speicher, nie auf die Platte)
        self._driveLaeuft: set[str] = set()
        self._driveZeit: dict[str, float] = {}
        self._laufwerkGelesen.connect(self._laufwerkSetzen)
        self._warn = self._einst["warn_threshold_percent"]
        self._gemeldet: set[tuple[str, str]] = set()   # (Anlass, Gerät) : schon gemeldet in dieser Sitzung
        self._sensors: list[Any] = []
        self._sensorSpanne: dict[str, tuple[float, float]] = {}   # Sensor -> (Minimum, Maximum) dieser Sitzung
        self._sensorAktiv = threading.Event()
        self._sensorThread: threading.Thread | None = None
        self.sensorsUpdated.connect(self._setSensors)
        # Datenverbrauch : eigener Zähler, im Hintergrund jede Minute fortgeschrieben (auch bei geschlossenem Fenster)
        self._netZaehler = NetzZaehler()
        self._netLive: list[Any] = []
        self._netMessung: tuple[float, int, int] | None = None
        self.netLiveUpdated.connect(self._setNetLive)

        def zaehlen():
            while True:
                try:
                    self._netZaehler.stichprobe()
                except Exception as e:
                    print("[drivedeck] data usage:", e)
                if _ENDE.wait(60):
                    return
        self._los(threading.Thread(target=zaehlen, daemon=True))
        if self._einst["desktop_name"] != self._einst["custom_name"] or self._einst["custom_name"]:
            self._desktopAbgleichen()   # nachholen, falls das Beenden den letzten Abgleich abgeschnitten hat ; und nach einer Neuinstallation
        self._starten(self._diskLoop)
        self._starten(self._netLoop)
        self._starten(self._printLoop)
        self._io = {}
        self.ioUpdated.connect(self._setIo)
        self._temps = {}
        self.tempUpdated.connect(self._setTemps)
        self._starten(self._tempLoop)
        self._pins = load_pins()
        self._pinInfos = pin_infos(self._pins, pruefen=False)   # sofort anzeigen ; Erreichbarkeit folgt im Hintergrund
        self._refreshPins()
        self._starten(self._ioLoop)
        self._statsVor = stats_vor
        self._ersteStats()
        self._starten(self._statsLoop)
        self._sysInfo = dict(system_info(), session=sitzungstyp(), **charger_cache_system())

        def nachladen():
            try:
                self._sysInfo = dict(self._sysInfo, **system_info_spaeter())
                self.sysInfoChanged.emit()
                hw = {"cpuName": "", "gpuName": ""}
                for schluessel, funktion in (("cpuName", cpu_kurzname), ("gpuName", gpu_kurzname)):
                    try:
                        hw[schluessel] = funktion()
                    except Exception as e:   # ein exotisches System darf nur diesen Wert kosten
                        print("[drivedeck] %s:" % schluessel, e)
                self._sysInfo = dict(self._sysInfo, **hw)
                self.sysInfoChanged.emit()
                sauver_cache_system(self._sysInfo)
            except Exception as e:
                print("[drivedeck] system information:", e)
        self._los(threading.Thread(target=nachladen, daemon=True))
        self._updates = {}
        self._starten(self._updateLoop)
        self._trash = {"count": 0, "bytes": 0, "complete": True}
        self._trashWake = threading.Event()
        self._starten(self._trashLoop)
        self._trimLaeuft = False

    def _starten(self, ziel):
        t = threading.Thread(target=ziel, daemon=True)
        self._schleifen.append(t)
        self._los(t)

    def _los(self, t):
        """Thread starten ; im verzögerten Start nur vormerken (siehe hintergrundStarten)."""
        if self._wartend is not None:
            self._wartend.append(t)
        else:
            t.start()

    @pyqtSlot()
    def hintergrundStarten(self):
        """Die beim Start zurückgehaltenen Threads loslaufen lassen (erstes Bild oder Sicherheits-Timer) ; nur einmal wirksam."""
        if self._wartend is None:
            return
        liste, self._wartend = self._wartend, None
        symbole_vorwaermen()   # vor den Threads : sie lesen nur noch den Cache
        for t in liste:
            t.start()
        _profil("background scans started")

    def _verzoegert(self, schluessel, funktion):
        """Schreibvorgang vormerken : je Schlüssel zählt nur der letzte, ausgeführt wird er 300 ms nach der letzten Änderung."""
        self._spaeter[schluessel] = funktion
        self._spaeterTimer.start()

    @pyqtSlot()
    def speichernJetzt(self):
        """Alle vorgemerkten Schreibvorgänge sofort ausführen (Timer, Programmende)."""
        self._spaeterTimer.stop()
        offen, self._spaeter = self._spaeter, {}
        for funktion in offen.values():
            try:
                funktion()
            except Exception as e:   # ein Schreibfehler darf weder den Timer noch das Beenden stören
                print("[drivedeck] saving:", e)

    def shutdown(self, warte=0.6):
        """Programmende : alle Schleifen wecken und stoppen, höchstens « warte » Sekunden auf sie warten. Danach fasst kein
        Dauer-Thread mehr Qt an, während QApplication abgebaut wird."""
        self.speichernJetzt()
        try:
            self._netZaehler.stichprobe(speichern=True)   # Datenverbrauch bis zum Ende mitzählen
        except Exception as e:
            print("[drivedeck] data usage:", e)
        _ENDE.set()
        self._aktivEvent.set()
        for ev in (self._diskWake, self._netWake, self._prnWake, self._scanWake, self._trashWake):
            ev.set()
        self._wartend = None   # Ende vor dem ersten Bild : zurückgehaltene Threads gar nicht erst starten
        ende = time.monotonic() + warte
        for t in self._schleifen:
            if t.ident is not None:   # nie gestartete Threads lassen sich nicht abwarten
                t.join(max(0.0, ende - time.monotonic()))

    @pyqtProperty(str, constant=True)
    def fileManagerName(self):
        """Name des Dateimanagers für « Öffnen mit … » : der eingestellte Standard, sonst Dolphin (bzw. allgemein)."""
        if self._dateimanager is not None and self._dateimanager["name"]:
            return self._dateimanager["name"]
        return "Dolphin" if shutil.which("dolphin") else tr("file manager")

    @pyqtProperty(str, constant=True)
    def terminalName(self):
        """Name des eingestellten Terminals für « In … öffnen » ; leer bei xdg-terminal-exec oder unbekanntem Terminal."""
        t = standard_terminal()
        return t["name"] if t and t["art"] != "xdg-terminal-exec" else ""

    @pyqtProperty(str, constant=True)
    def terminalIcon(self):
        t = standard_terminal()
        return t["icon"] if t else "utilities-terminal"

    @pyqtProperty(str, constant=True)
    def fileManagerIcon(self):
        return (self._dateimanager or {}).get("icon") or "folder-open"

    @pyqtSlot()
    def loadSpecs(self):
        """Hardware-Übersicht im Hintergrund lesen ; die Antwort kommt als specsReady (der Dialog öffnet sofort)."""
        def arbeit():
            try:
                self.specsReady.emit(lire_specs())
            except Exception as e:   # ein unerwartetes Format darf nur den Dialog betreffen, nicht das Programm
                print("[drivedeck] system data:", e)
                self.specsReady.emit([{"key": "error", "en": "Error", "title": tr("Cannot read hardware details"),
                                       "icon": "dialog-warning", "lines": [str(e)]}])
        threading.Thread(target=arbeit, daemon=True).start()

    @pyqtSlot()
    def trimMemory(self, verzoegerung=0.0):
        """Speicher im Hintergrund zurückgeben ; höchstens ein Lauf gleichzeitig und nie öfter als alle 5 s."""
        def arbeit():
            if verzoegerung and _ENDE.wait(verzoegerung):
                _TRIM["laeuft"] = False
                return
            try:
                trim_memory()
                self.trimmed.emit()
            finally:
                _TRIM["laeuft"] = False
        jetzt = time.monotonic()
        with _TRIM_SPERRE:   # Prüfen und Setzen gemeinsam : sonst starten zwei Threads gleichzeitig
            if _TRIM["laeuft"] or jetzt - _TRIM["zuletzt"] < 5:
                return
            _TRIM["laeuft"] = True
            _TRIM["zuletzt"] = jetzt
        threading.Thread(target=arbeit, daemon=True).start()

    def _keepSpecs(self, zeilen):
        self._specs = zeilen

    @pyqtSlot()
    def loadReport(self):
        """Ausführlichen Bericht holen (Hintergrund ; nach dem ersten Mal sofort aus dem Speicher)."""
        def arbeit():
            try:
                self.reportReady.emit(lade_bericht())
                self.trimMemory(2.0)   # die großen lspci-/dmidecode-Texte sind jetzt geparst
            except Exception as e:
                print("[drivedeck] report:", e)
                self.reportReady.emit({"categories": [{"id": "error", "en": "Error", "title": tr("Cannot read hardware details"),
                                                       "icon": "dialog-warning",
                                                       "groups": [{"title": "Error", "items": [{"k": "Details", "v": str(e)}]}]}],
                                       "modules": [], "needsRoot": False})
        threading.Thread(target=arbeit, daemon=True).start()

    def _keepReport(self, b):
        self._bericht = b

    @pyqtSlot()
    def readPrivileged(self):
        """Speicherbänke, Sockel & Co. brauchen Root (SMBIOS-Tabellen) : dmidecode über pkexec, nach Rückfrage von Plasma."""
        if self._privLaeuft:
            return
        self._privLaeuft = True

        def arbeit():
            try:
                lauf()
            finally:
                self._privLaeuft = False

        def lauf():
            titre = tr("Cannot read hardware details")
            try:
                r = subprocess.run(["pkexec", "dmidecode", "-t", "4", "-t", "16", "-t", "17"], capture_output=True,
                                   text=True, timeout=180, env=ENV_C)
            except (OSError, subprocess.SubprocessError) as e:
                self.messageRequested.emit(titre, str(e))
                return
            if r.returncode == 126:   # Abbruch oder keine Berechtigung : keine Fehlermeldung nötig
                return
            d = parse_dmidecode(r.stdout) if r.returncode == 0 else None
            if not d or not d["memory"]:
                self.messageRequested.emit(titre, (r.stderr or "").strip() or "dmidecode: no memory devices in the output")
                return
            _DMI["daten"] = d
            try:
                self.reportReady.emit(lade_bericht(neu=True))
                self.trimMemory(2.0)
            except Exception as e:
                self.messageRequested.emit(titre, str(e))
        threading.Thread(target=arbeit, daemon=True).start()

    @pyqtProperty(str, constant=True)
    def exportSuggestion(self):
        return "file://" + os.path.join(os.path.expanduser("~"), "drivedeck-specs.txt")

    @pyqtSlot(str)
    def exportReport(self, url):
        """Vollständigen Bericht speichern : Endung .json = JSON, sonst Text."""
        if not self._bericht or not self._bericht.get("categories"):
            return
        from urllib.parse import unquote, urlparse
        pfad = unquote(urlparse(url).path) if url.startswith("file:") else url
        try:
            inhalt = (json.dumps(self._bericht, ensure_ascii=False, indent=2) if pfad.lower().endswith(".json")
                      else bericht_text(self._bericht))
            with open(pfad, "w", encoding="utf-8") as f:
                f.write(inhalt)
        except (OSError, TypeError, ValueError) as e:
            self.messageRequested.emit(tr("Cannot save report"), str(e))
            return
        self.messageRequested.emit(tr("Report saved"), pfad)

    @pyqtSlot()
    def copySpecs(self):
        if self._specs:
            _in_zwischenablage(specs_text(self._specs))

    @pyqtProperty("QVariantMap", notify=statsChanged)
    def sysStats(self):
        """Live-Übersicht : cpu (%), ramUsed/ramTotal, up/down (Bytes/s), diskUsed/diskTotal ; leer bis zur 1. Messung."""
        return self._stats

    def _setStats(self, neu):
        if neu != self._stats:
            self._stats = neu
            self.statsChanged.emit()

    def _ersteStats(self):
        """Live-Werte für das erste Bild : gegen die Messung vom Programmanfang, nur kleine Dateien (zusammen unter 2 ms)."""
        if self._statsVor is None:
            return
        try:
            c = _hwmon_wert("cpu")
            g = _hwmon_wert("gpu")
            self._stats = stats_werte(self._statsVor, stats_messen(), self._disks, {
                "cpuTemp": None if c is None else round(c), "gpuTemp": None if g is None else round(g),
                "sched": scheduler_name(), "ip": lokale_ip()})
        except Exception as e:   # dann kommen die Werte wie sonst mit der ersten Messung der Schleife
            print("[drivedeck] first system values:", e)

    def _statsLoop(self):
        # Einmal pro Sekunde : /proc/stat, /proc/meminfo, /proc/net/dev (drei kleine Dateien, kein Prozessstart).
        vor = self._statsVor   # Messung vom Programmanfang : der erste Durchgang liefert schon Werte
        # Zusatzwerte der Inspector-Kopfkachel : Sensoren jede Sekunde (eine kleine Datei), Scheduler alle 5 s, nvidia-smi alle 15 s, IP alle 30 s
        takt, extra = 0, {"cpuTemp": None, "gpuTemp": None, "sched": "", "ip": ""}
        nvidia = shutil.which("nvidia-smi") is not None
        while not _ENDE.is_set():
            if self._bereit():
                vor = None   # nach der Pause nicht über die Lücke mitteln
                if _ENDE.is_set():
                    break
            try:
                # auf ganze Grad gerundet : der Wert (und damit die Oberfläche) ändert sich nur, wenn man es auch sieht
                c = _hwmon_wert("cpu")
                extra["cpuTemp"] = None if c is None else round(c)
                gpu = _hwmon_wert("gpu")
                if gpu is not None:
                    extra["gpuTemp"] = round(gpu)
                elif nvidia and takt % 15 == 0:   # nvidia-smi ist ein Prozessstart : nur alle 15 s
                    g = nvidia_temperatur()
                    extra["gpuTemp"] = None if g is None else round(g)
                if takt % 5 == 0:
                    extra["sched"] = scheduler_name()
                if takt % 30 == 0:
                    extra["ip"] = lokale_ip()
            except Exception as e:   # Zusatzwerte dürfen die Telemetrie nie anhalten
                if not _ENDE.is_set():
                    print("[drivedeck] system values:", e)
            takt += 1
            try:
                jetzt = stats_messen()
                if vor is not None:
                    self.statsUpdated.emit(stats_werte(vor, jetzt, self._disks, extra))
                vor = jetzt
            except (OSError, ValueError, IndexError, KeyError):
                vor = None
            _ENDE.wait(1)

    def _updateLoop(self):
        # Paket-Updates : 10 s nach dem Start, danach alle 2 Stunden ; nur mit « checkupdates » (pacman-contrib), sonst nichts
        if _ENDE.wait(10) or not shutil.which("checkupdates"):
            return
        while not _ENDE.is_set():
            if self._bereit() and _ENDE.is_set():   # versteckt oder minimiert : nichts im Netz suchen
                break
            try:
                r = subprocess.run(["checkupdates"], capture_output=True, text=True, timeout=180)
                if r.returncode in (0, 2):   # 0 : Liste der Updates, 2 : keine
                    n = len([z for z in r.stdout.splitlines() if z.strip()]) if r.returncode == 0 else 0
                    neu = {"state": "updates" if n else "ok", "count": n}
                    if neu != self._updates:
                        self._updates = neu
                        self.updatesChanged.emit()
            except (OSError, subprocess.SubprocessError) as e:
                if not _ENDE.is_set():
                    print("[drivedeck] checkupdates:", e)
            _ENDE.wait(7200)

    @pyqtProperty("QVariantMap", notify=updatesChanged)
    def pkgUpdates(self):
        """{state: "ok" | "updates", count} nach der ersten Prüfung ; leer, solange keine Antwort da ist."""
        return self._updates

    def _trashLoop(self):
        # papierkorbGroesse : alle 60 s (und nach dem Öffnen) im Hintergrund ; nur lstat, mit Zeitgrenze
        while not _ENDE.is_set():
            if self._bereit() and _ENDE.is_set():
                break
            try:
                n, b, voll = papierkorb_info()
                neu = {"count": n, "bytes": b, "complete": voll}
                if neu != self._trash:
                    self._trash = neu
                    self.trashChanged.emit()
            except Exception as e:
                print("[drivedeck] trash:", e)
            self._trashWake.wait(60)
            self._trashWake.clear()

    @pyqtProperty("QVariantMap", notify=sysInfoChanged)
    def sysInfo(self):
        return self._sysInfo

    @pyqtProperty("QVariantMap", notify=trashChanged)
    def trash(self):
        """{count, bytes, complete} : Dateien im Papierkorb und ihre Größe (bei riesigem Papierkorb ein Mindestwert)."""
        return self._trash

    @pyqtSlot()
    def openTrash(self):
        try:
            lancer(["dolphin", "--new-window", "trash:/"])
        except OSError:
            try:
                lancer(["xdg-open", "trash:/"])
            except Exception:
                self.messageRequested.emit(tr("Cannot open trash"), tr("Program not found"))
        self._trashWake.set()

    @pyqtProperty(bool, notify=trimChanged)
    def trimRunning(self):
        return self._trimLaeuft

    @pyqtProperty(bool, constant=True)
    def trimSupported(self):
        return bool(shutil.which("fstrim") and shutil.which("pkexec"))

    @pyqtSlot()
    def trimSsd(self):
        """TRIM aller eingebundenen Dateisysteme, die es können (« fstrim --all »). Braucht Administratorrechte : pkexec fragt."""
        if self._trimLaeuft:
            return
        titre = tr("SSD optimization")
        if not self.trimSupported:
            self.messageRequested.emit(titre, tr("The fstrim and pkexec programs are required."))
            return
        self._trimLaeuft = True
        self.trimChanged.emit()

        def arbeit():
            try:
                # « timeout » läuft als Root neben fstrim und beendet es wirklich ; bei Python allein stirbt nur pkexec
                warte = ["timeout", "--kill-after=10", "900"] if shutil.which("timeout") else []
                r = subprocess.run(["pkexec", *warte, "fstrim", "--all", "--verbose"], capture_output=True, text=True,
                                   timeout=960, env=ENV_C)
                if r.returncode in (126, 127) and not r.stdout.strip():   # Rückfrage abgebrochen oder nicht berechtigt
                    return
                if r.returncode in (124, 137) and not r.stdout.strip():
                    self.messageRequested.emit(tr("SSD optimization failed"), tr("The operation took too long and was stopped."))
                    return
                text = (r.stdout.strip() or r.stderr.strip() or tr("unknown error"))
                self.messageRequested.emit(titre if r.returncode == 0 else tr("SSD optimization failed"), text)
            except (OSError, subprocess.SubprocessError):
                self.messageRequested.emit(titre, tr("unknown error"))
            finally:
                self._trimLaeuft = False
                self.trimChanged.emit()
        threading.Thread(target=arbeit, daemon=True).start()

    @pyqtSlot(bool)
    def setActive(self, aktiv):
        if aktiv == self._aktiv:
            return
        self._aktiv = aktiv
        if aktiv:
            self._aktivEvent.set()
            for ev in (self._diskWake, self._netWake, self._prnWake, self._trashWake):
                ev.set()   # sofort frische Werte statt Stand von vor der Pause
        else:
            self._aktivEvent.clear()
            self.trimMemory(3.0)   # minimiert : Speicher dezent zurückgeben

    def _bereit(self):
        """Blockiert, solange das Fenster nicht sichtbar ist ; True, wenn dabei pausiert wurde."""
        if self._aktivEvent.is_set():
            return False
        self._aktivEvent.wait()
        return True

    @pyqtProperty("QVariantList", notify=disksChanged)
    def disks(self):
        return self._disks

    @pyqtProperty("QVariantMap", constant=True)
    def tools(self):
        """Welche Werkzeug-Schaltflächen es gibt : nur Programme, die auf diesem Rechner installiert sind."""
        if self._tools is None:
            self._tools = {"terminal": any(shutil.which(c) for c in ("konsole", "xdg-terminal-exec", "x-terminal-emulator")),
                           "monitor": werkzeug_waehlen("monitor") is not None,
                           "analyze": werkzeug_waehlen("analyze") is not None}
        return self._tools

    @pyqtSlot(str, str)
    def launchTool(self, art, path):
        """Startet ein Werkzeug : Terminal, Systemmonitor oder Speicheranalyse (für path, sonst der persönliche Ordner)."""
        titre = tr("Cannot start tool")
        if art == "terminal":
            self.openTerminal(path or os.path.expanduser("~"))
            return
        w = werkzeug_waehlen(art)
        if w is None:
            self.messageRequested.emit(titre, tr("Program not found"))
            return
        prog, im_terminal, optionen = w
        argv = [prog, *optionen]
        cwd = os.path.expanduser("~")
        if art == "analyze":
            ziel = path or cwd   # bewusst ohne chemin_affiche : « / » soll wirklich « / » untersuchen
            if not ist_ordner(ziel):
                self.messageRequested.emit(titre, tr("Folder not found"))
                return
            argv.append(ziel)
            cwd = ziel
        for cmd in (terminal_befehle(argv, cwd) if im_terminal else [argv]):
            try:
                lancer(cmd, cwd=cwd)
                return
            except FileNotFoundError:
                continue
            except OSError as e:
                self.messageRequested.emit(titre, str(e))
                return
        self.messageRequested.emit(titre, tr("No terminal program found"))

    @pyqtProperty("QVariantMap", notify=tempChanged)
    def temps(self):
        return self._temps

    def _setTemps(self, neu):
        if neu != self._temps:
            self._temps = neu
            self.tempChanged.emit()

    def _tempLoop(self):
        # festplattenTemperatur : alle 5 s ; nur ein Signal, wenn sich ein (gerundeter) Wert oder eine Stufe ändert
        zuordnung, stand = {}, None   # Gerät -> Platte : nur neu auflösen, wenn sich die Laufwerksliste ändert
        letzte = None
        while not _ENDE.is_set():
            self._bereit()
            if _ENDE.is_set():
                break
            try:
                liste = self._disks
                if liste is not stand:
                    zuordnung.clear()
                    stand = liste
                res = {}
                for d in list(liste):
                    if d.get("isOptical"):
                        continue
                    try:
                        platte = zuordnung.get(d["device"])
                        if platte is None:
                            platte = zuordnung[d["device"]] = basis_platte(os.path.basename(os.path.realpath(d["device"])))
                        grad = platten_temperatur(platte)
                        if grad is not None:
                            res[d["device"]] = {"c": grad, "level": temperatur_stufe(platte, grad)}
                    except Exception:   # eine Platte ohne lesbare Temperatur betrifft nur sich selbst
                        pass
                if res != letzte:   # unveränderte Temperaturen nicht erneut an die Oberfläche schicken
                    letzte = res
                    self.tempUpdated.emit(res)
            except Exception as e:
                if not _ENDE.is_set():   # beim Beenden kann das Backend schon abgebaut sein : dann still enden
                    print("[drivedeck] temperature (loop):", e)
            _ENDE.wait(5)

    @pyqtProperty("QVariantList", notify=pinsChanged)
    def pins(self):
        return self._pinInfos

    def _refreshPins(self):
        """isdir auf einem toten NFS/SMB-Pin blockiert ewig : deshalb im Hintergrund ; nur die neueste Antwort zählt."""
        self._pinGen += 1
        gen, pins = self._pinGen, list(self._pins)
        self._los(threading.Thread(target=lambda: self.pinsUpdated.emit(gen, pin_infos(pins)), daemon=True))

    def _setPinInfos(self, gen, neu):
        if gen == self._pinGen and neu != self._pinInfos:
            self._pinInfos = neu
            self.pinsChanged.emit()

    def _setPins(self, pins):
        self._pins = pins
        save_pins(pins)
        self._refreshPins()

    @pyqtSlot(str, result=str)   # pyright: ignore[reportArgumentType]  (PyQt6 akzeptiert Typen, die Stubs nicht)
    def displayPath(self, path):
        """Der Ordner, der sich beim Öffnen einer Karte tatsächlich öffnet (« / » -> persönlicher Ordner)."""
        return chemin_affiche(path)

    @pyqtSlot(str)
    def listDirs(self, path):
        """Unterordner von path im Hintergrund auflisten (Baum der Seitenleiste) ; Antwort kommt als dirsListed."""
        threading.Thread(target=self._listDirs, args=(path,), daemon=True).start()

    def _listDirs(self, path):
        namen = []
        try:
            with os.scandir(path) as it:
                for e in it:
                    if e.name.startswith("."):
                        continue
                    try:
                        if e.is_dir():
                            namen.append(e.name)
                    except OSError:
                        pass
        except OSError:
            pass
        namen.sort(key=str.casefold)
        # Für jedes Kind gleich prüfen, ob es selbst Unterordner hat : der Pfeil erscheint nur bei echten Unterordnern.
        # Zeitbudget, damit ein riesiger oder langsamer Ordner (Netzwerk) die Liste nicht aufhält ; Rest = unbekannt.
        ende = time.monotonic() + 2.0
        kinder = []
        for n in namen[:1000]:
            kind = os.path.join(path, n)
            kinder.append({"name": n, "path": kind,
                           "hasKids": hat_unterordner(kind) if time.monotonic() < ende else None})
        self.dirsListed.emit(path, [{**k, "hasKids": k["hasKids"] is not False} for k in kinder])

    @pyqtSlot(str, str, str)
    def pinPath(self, path, label, icon):
        """Ordner an den Schnellzugriff heften (auch file://-Adressen vom Ziehen aus Dolphin)."""
        if path.startswith("file://"):
            from urllib.parse import unquote, urlparse
            path = unquote(urlparse(path).path)
        if not path:
            return
        path = pin_normaliser(path)
        if any(pin_normaliser(p["path"]) == path for p in self._pins) or not ist_ordner(path):
            return
        self._setPins(self._pins + [{"path": path, "label": label, "icon": icon}])

    @pyqtSlot(str)
    def unpinPath(self, path):
        key = pin_normaliser(path)
        self._setPins([p for p in self._pins if pin_normaliser(p["path"]) != key])

    @pyqtSlot(str, int)
    def movePin(self, path, delta):
        key = pin_normaliser(path)
        pins = list(self._pins)
        i = next((n for n, p in enumerate(pins) if pin_normaliser(p["path"]) == key), -1)
        j = i + delta
        if i < 0 or not 0 <= j < len(pins):
            return
        pins[i], pins[j] = pins[j], pins[i]
        self._setPins(pins)

    @pyqtProperty("QVariantMap", notify=ioChanged)
    def ioStats(self):
        return self._io

    def _setIo(self, new):
        if new != self._io:   # ruhende Platte : identische Nullreihen lösen kein QML-Update mehr aus
            self._io = new
            self.ioChanged.emit()

    def _ioLoop(self):
        # ioVerlauf : einmal pro Sekunde /proc/diskstats lesen, Raten per NumPy aus den Zählerdifferenzen bilden.
        if numpy_laden() is None:   # ohne NumPy : kein I/O-Verlauf, der Rest läuft normal
            return
        verlauf = {}   # Kernelname -> deque[(Zeitpunkt, gelesen, geschrieben)]
        zuordnung, stand = {}, None   # Gerät -> Kernelname (realpath nur bei geänderter Laufwerksliste)
        letzte = None   # zuletzt gesendetes Ergebnis : ruhende Laufwerke ergeben jede Sekunde dasselbe, dann kein Signal
        while not _ENDE.is_set():
            if self._bereit():
                verlauf.clear()   # Lücke in der Zeitreihe : lieber neu beginnen als falsche Raten zeigen
                if _ENDE.is_set():
                    break
            try:
                liste = self._disks
                if liste is not stand:
                    zuordnung = {d["device"]: nom_noyau(d["device"]) for d in liste}
                    stand = liste
                    verlauf = {k: v for k, v in verlauf.items() if k in zuordnung.values()}
                t = time.monotonic()
                gebraucht = set(zuordnung.values())
                for nom, (lu, ecrit) in lire_diskstats().items():
                    if nom in gebraucht:   # loop*/ram*/zram* gar nicht erst sammeln
                        verlauf.setdefault(nom, deque(maxlen=IO_FENSTER + 1)).append((t, lu, ecrit))
                resultat = {}
                for d in list(liste):
                    h = verlauf.get(zuordnung.get(d["device"]))
                    if not h or len(h) < 2:
                        continue
                    a = np.array(h, dtype=float)
                    dt = np.diff(a[:, 0])
                    taux = np.clip(np.diff(a[:, 1:], axis=0) * SECTEUR / dt[:, None], 0, None)   # Zähler-Reset -> 0
                    resultat[d["device"]] = {
                        "read": glaetten(taux[:, 0]).tolist(), "write": glaetten(taux[:, 1]).tolist(),
                        "readRate": float(taux[-1, 0]), "writeRate": float(taux[-1, 1])}
                if resultat != letzte:
                    letzte = resultat
                    self.ioUpdated.emit(resultat)
            except Exception as e:   # ein Ausreißer (Gerät verschwunden, seltsamer Zähler) darf den Verlauf nicht dauerhaft beenden
                if not _ENDE.is_set():   # beim Beenden kann das Backend schon abgebaut sein : dann still enden
                    print("[drivedeck] I/O history:", e)
                verlauf.clear()
                stand = None
            _ENDE.wait(1)

    @pyqtProperty("QVariantList", notify=networksChanged)
    def networks(self):
        return self._networks

    @pyqtProperty("QVariantList", notify=printersChanged)
    def printers(self):
        return self._printers

    @staticmethod
    def _signature_disques(liste):
        """Ce qui est affiché : sans les octets exacts (used/free/total), qui bougent toutes les secondes sur le
        disque système sans changer le texte « x Go libres sur y Go ». Évite de reconstruire toutes les cartes
        (menu contextuel fermé, survol qui clignote) pour rien."""
        return [{k: v for k, v in d.items() if k not in ("used", "free", "total")} for d in liste]

    def _setDisks(self, new):
        self._warnungenPruefen(new)
        if self._signature_disques(new) != self._signature_disques(self._disks):
            self._disks = new
            vorhanden = {d.get("device") for d in new}
            self._smartVergessen(vorhanden)
            if any(k not in vorhanden for k in self._driveInfo):   # Stick abgezogen : ein anderer unter demselben Namen zeigt nichts Altes
                self._driveInfo = {k: v for k, v in self._driveInfo.items() if k in vorhanden}
                self._driveZeit = {k: v for k, v in self._driveZeit.items() if k in vorhanden}
                self.driveInfoChanged.emit()
            self.disksChanged.emit()
            self._refreshPins()   # ein Stick wurde ein-/ausgesteckt : Pins ausgrauen bzw. wieder aktivieren

    def _smartVergessen(self, vorhanden):
        """Laufwerk abgezogen : seine SMART-Werte und den 60-s-Bericht verwerfen. Ein anderer Stick unter demselben Gerätenamen
        zeigte sonst Zustand und Bericht seines Vorgängers."""
        weg = [k for k in {*self._smartInfo, *self._smartZeit} if k not in vorhanden]
        with _SMART_SPERRE:
            for basis in list(_SMART_BERICHT):
                if not any(d and d.startswith(basis) for d in vorhanden) and any(k.startswith(basis) for k in weg):
                    del _SMART_BERICHT[basis]
        for k in weg:
            self._smartZeit.pop(k, None)
        if any(k in self._smartInfo for k in weg):
            self._smartInfo = {k: v for k, v in self._smartInfo.items() if k in vorhanden}
            self.smartInfoChanged.emit()

    def _diskLoop(self):
        # lsblk, udevadm et busctl (santé SMART) bloquent : hors du fil de l'interface, comme le réseau.
        # Alle 1 s wird nur eine winzige Empreinte von /proc gelesen ; lsblk & Co. laufen erst bei einer Änderung
        # (Stick eingesteckt, Laufwerk ein-/ausgehängt) oder alle DISQUES_INTERVALLE s für die Füllstände.
        derniere, dernier = None, 0.0
        forcer = True
        while not _ENDE.is_set():
            if self._bereit():
                forcer = True
                if _ENDE.is_set():
                    break
            try:
                etat = etat_montages()
                delai = DISQUES_INTERVALLE if etat is not None else 3
                if forcer or etat != derniere or time.monotonic() - dernier >= delai:
                    try:
                        liste = list_real_disks()
                        enregistrer_cache_disques(liste)
                        self.disksUpdated.emit(liste)
                    except Exception as e:
                        if not _ENDE.is_set():   # beim Beenden kann das Backend schon abgebaut sein : dann still enden
                            print("[drivedeck] drives:", e)
                    derniere, dernier = etat, time.monotonic()
            except Exception as e:   # die Schleife darf nie enden : sonst bleibt die Laufwerksliste für immer stehen
                if not _ENDE.is_set():   # beim Beenden kann das Backend schon abgebaut sein : dann still enden
                    print("[drivedeck] drives (loop):", e)
            forcer = self._diskWake.wait(1)
            self._diskWake.clear()

    def _netLoop(self):
        # emplacements réseau seuls : un NAS éteint ne retarde plus la liste des imprimantes
        while not _ENDE.is_set():
            self._bereit()
            if _ENDE.is_set():
                break
            try:
                liste = build_network_list()
                enregistrer_cache_reseau(liste)
                self.netUpdated.emit(liste)
            except Exception as e:
                if not _ENDE.is_set():   # beim Beenden kann das Backend schon abgebaut sein : dann still enden
                    print("[drivedeck] network locations:", e)
            self._netWake.wait(3)
            self._netWake.clear()

    def _printLoop(self):
        while not _ENDE.is_set():
            self._bereit()
            if _ENDE.is_set():
                break
            try:
                if self._scanners and not Backend._SCAN_APP[0]:
                    self._scanAppPruefen()
                imprimantes = list_printers()
                imprimantes = imprimantes + cartes_scanners(self._scanners, self._scanTrouves, imprimantes) \
                    + list_peripheriques()
                enregistrer_cache_imprimantes(imprimantes)
                self.printersUpdated.emit(imprimantes)
            except Exception as e:
                if not _ENDE.is_set():   # beim Beenden kann das Backend schon abgebaut sein : dann still enden
                    print("[drivedeck] printers:", e)
            self._prnWake.wait(3)
            self._prnWake.clear()

    @pyqtProperty(bool, notify=clickModeChanged)
    def singleClick(self):
        """Öffnen mit einem Klick (Systemeinstellung des Desktops) ; Doppelklick bleibt sonst die Regel."""
        return self._einfachklick

    @pyqtProperty(bool, notify=compactToolbarChanged)
    def compactToolbar(self):
        """Immer die kompakte Symbolleiste (48 px) ; sonst erscheint sie nur, wenn das volle Ribbon nicht in die Breite passt."""
        return self._einst["compact_toolbar"]

    @pyqtSlot(bool)
    def setCompactToolbar(self, ja):
        if bool(ja) != self._einst["compact_toolbar"]:
            self._einst["compact_toolbar"] = bool(ja)
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))
            self.compactToolbarChanged.emit()

    def _anzeige(self, schluessel, ja):
        if bool(ja) != self._einst[schluessel]:
            self._einst[schluessel] = bool(ja)
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))
            self.displayPrefsChanged.emit()

    @pyqtProperty(bool, notify=displayPrefsChanged)
    def titleMonitor(self):
        """CPU, RAM und Netz als Text im Titelbalken, mit Systemrahmen im Streifen unter der Leiste (nur solange weder Inspector noch Ribbon-Panel sie zeigen)."""
        return self._einst["title_monitor"]

    @pyqtSlot(bool)
    def setTitleMonitor(self, ja):
        self._anzeige("title_monitor", ja)

    @pyqtProperty(bool, notify=displayPrefsChanged)
    def driveTemp(self):
        """Temperatur-Chip auf den Laufwerkskarten (Inspector und Eigenschaften zeigen die Temperatur weiterhin)."""
        return self._einst["drive_temp"]

    @pyqtSlot(bool)
    def setDriveTemp(self, ja):
        self._anzeige("drive_temp", ja)

    @pyqtProperty(bool, notify=displayPrefsChanged)
    def driveIo(self):
        """Lese-/Schreibverlauf (60 s) mit Momentanwerten auf den Laufwerkskarten."""
        return self._einst["drive_io"]

    @pyqtSlot(bool)
    def setDriveIo(self, ja):
        self._anzeige("drive_io", ja)

    @pyqtProperty(bool, notify=displayPrefsChanged)
    def monoToolbarIcons(self):
        """Einfarbige (symbolische) Symbole in Ribbon und kompakter Leiste statt der farbigen."""
        return self._einst["mono_toolbar_icons"]

    @pyqtSlot(bool)
    def setMonoToolbarIcons(self, ja):
        self._anzeige("mono_toolbar_icons", ja)

    @pyqtProperty(bool, notify=displayPrefsChanged)
    def showPcModel(self):
        """Marke und Modell des Rechners im Kopf der Seitenleiste (ohne Seitenleiste : Info-Karte, Inspector-Kopf) statt der Anzahl der Elemente."""
        return self._einst["show_pc_model"]

    @pyqtSlot(bool)
    def setShowPcModel(self, ja):
        self._anzeige("show_pc_model", ja)

    @pyqtProperty(int, notify=paneWidthsChanged)
    def sidebarWidth(self):
        """Gespeicherte Breite der Seitenleiste in Pixeln ; 0 = Standard."""
        return self._einst["sidebar_width"]

    @pyqtProperty(int, notify=paneWidthsChanged)
    def inspectorWidth(self):
        """Gespeicherte Breite des Inspectors in Pixeln ; 0 = Standard."""
        return self._einst["inspector_width"]

    def _spalte(self, schluessel, breite):
        b = _spaltenbreite(int(breite)) if isinstance(breite, (int, float)) else 0
        if b != self._einst[schluessel]:
            self._einst[schluessel] = b
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))
            self.paneWidthsChanged.emit()

    @pyqtSlot(int)
    def setSidebarWidth(self, breite):
        self._spalte("sidebar_width", breite)

    @pyqtSlot(int)
    def setInspectorWidth(self, breite):
        self._spalte("inspector_width", breite)

    def _farben(self):
        """Design und Farbthema anwenden ; auch nach einer Änderung in den Systemeinstellungen (Hell/Dunkel, Akzentfarbe)."""
        self._toene = farben_anwenden(QApplication.instance(), self._einst["appearance"], self._einst["color_theme"])
        self.colorsChanged.emit()

    def _farbwahl(self, schluessel, wert, erlaubt):
        if wert in erlaubt and wert != self._einst[schluessel]:
            self._einst[schluessel] = wert
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))
            self._farben()

    @pyqtProperty(str, notify=colorsChanged)
    def appearance(self):
        """Design : « system » (wie Plasma), « light » oder « dark »."""
        return self._einst["appearance"]

    @pyqtSlot(str)
    def setAppearance(self, design):
        self._farbwahl("appearance", design, DESIGNS)

    @pyqtProperty(str, notify=colorsChanged)
    def colorTheme(self):
        """Farbthema ; « desktop » : die Akzentfarbe von Plasma."""
        return self._einst["color_theme"]

    @pyqtSlot(str)
    def setColorTheme(self, thema):
        self._farbwahl("color_theme", thema, FARBTHEMEN)

    @pyqtProperty(list, notify=colorsChanged)
    def themeTones(self):
        """Die zwei Töne des gewählten Themas ; leer : Plasma bestimmt die Farben."""
        return self._toene

    @pyqtSlot(str, bool, result=list)
    def tonesOf(self, thema, dunkel):
        """Die zwei Töne eines Themas für den Punkt neben seinem Namen."""
        return farbtoene(thema, dunkel, plasma_farben()[1])

    @pyqtSlot(result=str)
    def licenseText(self):
        """Vollständige Lizenztexte (MIT der Symbole, GPL-3.0) ; leer, wenn die Dateien fehlen."""
        return lizenztext()

    @pyqtProperty(str, notify=displayPrefsChanged)
    def windowButtons(self):
        """Stil der eigenen Fensterknöpfe : « traffic » (farbige Punkte) oder « plasma » (Breeze-Stil, Symbole in Textfarbe)."""
        return self._einst["window_buttons"]

    @pyqtSlot(str)
    def setWindowButtons(self, stil):
        if stil in ("traffic", "plasma") and stil != self._einst["window_buttons"]:
            self._einst["window_buttons"] = stil
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))
            self.displayPrefsChanged.emit()

    @pyqtProperty(bool, notify=displayPrefsChanged)
    def systemDecoration(self):
        """Gewünscht : Fensterrahmen von KWin. Wirksam ist, was beim Start galt (winDecoInit) ; die Oberfläche zeigt den Unterschied."""
        return self._einst["system_decoration"]

    @pyqtSlot(bool)
    def setSystemDecoration(self, ja):
        self._anzeige("system_decoration", ja)

    @pyqtSlot()
    def requestRestart(self):
        """Neustart nach dem Schließen des Fensters (Einstellungen werden vorher sofort gespeichert)."""
        _NEUSTART[0] = True
        speichere_einstellungen(dict(self._einst))

    @pyqtProperty(bool, notify=notificationsChanged)
    def notifications(self):
        """Desktop-Benachrichtigungen bei Unterschreiten der Warnschwelle oder SMART-Warnung (je Gerät einmal pro Sitzung)."""
        return self._einst["notifications"]

    @pyqtSlot(bool)
    def setNotifications(self, ja):
        if bool(ja) != self._einst["notifications"]:
            self._einst["notifications"] = bool(ja)
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))
            self.notificationsChanged.emit()
            if ja:   # gleich prüfen : die Listen ändern sich evtl. lange nicht
                self._warnungenPruefen(list(self._disks) + list(self._networks))

    @pyqtProperty(bool, notify=keepRunningChanged)
    def keepRunning(self):
        """Nach dem Schließen versteckt weiterlaufen (Warmstart) ; aus : Schließen beendet das Programm."""
        return self._einst["keep_running"]

    @pyqtSlot(bool)
    def setKeepRunning(self, ja):
        if bool(ja) != self._einst["keep_running"]:
            self._einst["keep_running"] = bool(ja)
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))
            self.keepRunningChanged.emit()

    @pyqtSlot(bool)
    def setHidden(self, ja):
        """Ohne sichtbares Fenster darf Qt das Programm nicht von selbst beenden."""
        QApplication.setQuitOnLastWindowClosed(not ja)

    @pyqtSlot()
    def sendTestNotification(self):
        def senden():
            if not desktop_benachrichtigung("DriveDeck", tr("Notifications are working.")):
                self.messageRequested.emit(tr("Cannot send notification"),
                                           tr("Neither “notify-send” nor the desktop notification service could be reached."))
        threading.Thread(target=senden, daemon=True).start()

    def _warnungenPruefen(self, eintraege):
        """Je Gerät höchstens eine Meldung pro Sitzung und Anlass : wenig Platz (Warnschwelle) und SMART-Warnung/-Fehler."""
        if not self._einst["notifications"]:
            return
        meldungen = []
        for d in eintraege:
            if not isinstance(d, dict) or d.get("isOptical") or d.get("isUnmounted") or (d.get("isNetwork") and not d.get("mounted")):
                continue
            schluessel = d.get("device") or d.get("mountpoint") or ""
            name = d.get("label") or schluessel
            total, frei = d.get("total") or 0, (d.get("total") or 0) - (d.get("used") or 0)
            if total > 0 and frei * 100 <= total * self._warn and ("platz", schluessel) not in self._gemeldet:
                self._gemeldet.add(("platz", schluessel))
                meldungen.append((tr("{label} is almost full").replace("{label}", name),
                                  tr("{free} free – below the warning threshold of {n} %").replace("{free}", taille(d.get("free") or 0))
                                  .replace("{n}", str(self._warn))))
            zustand = d.get("health") or ""
            if zustand in ("warn", "fail") and ("smart", schluessel) not in self._gemeldet:
                self._gemeldet.add(("smart", schluessel))
                meldungen.append(((tr("Drive failing: {label}") if zustand == "fail" else tr("SMART warning: {label}"))
                                  .replace("{label}", name), tr(HEALTH_TEXT[zustand])))
        if meldungen:
            def senden():
                for titel, text in meldungen:
                    desktop_benachrichtigung(titel, text)
            threading.Thread(target=senden, daemon=True).start()

    @pyqtProperty(list, notify=sensorsChanged)
    def sensors(self):
        """Gruppen {title, en, items:[{k, en, v, sub}]} der Sensoren : aktueller Wert, darunter Minimum und Maximum der Sitzung."""
        return self._sensors

    def _setSensors(self, gruppen):
        self._sensors = gruppen
        self.sensorsChanged.emit()

    @pyqtSlot(bool)
    def setSensorsActive(self, an):
        """Sensoren nur lesen, solange das Systemdaten-Fenster offen ist (alle 2 s, Hintergrund-Thread)."""
        if not an:
            self._sensorAktiv.clear()
            return
        self._sensorAktiv.set()
        if self._sensorThread is not None and self._sensorThread.is_alive():
            return

        def schleife():
            while self._sensorAktiv.is_set() and not _ENDE.is_set():
                try:
                    self.sensorsUpdated.emit(self._sensorGruppen(hwmon_lesen()))
                except Exception as e:
                    print("[drivedeck] sensors:", e)
                try:   # Netzwerk-Reiter : Verbindung und Verbrauch live
                    self._netZaehler.stichprobe()
                    bericht = _BERICHT[0]
                    netz = next((c["groups"] for c in bericht["categories"] if c["id"] == "net"), []) if bericht else []
                    gruppen, self._netMessung = netz_live(self._netZaehler, self._netMessung, netz)
                    self.netLiveUpdated.emit(gruppen)
                except Exception as e:
                    print("[drivedeck] network:", e)
                _ENDE.wait(2.0)
        self._sensorThread = threading.Thread(target=schleife, daemon=True)
        self._sensorThread.start()

    def _sensorGruppen(self, chips):
        gruppen = []
        for schluessel, titel, en, werte in chips:
            items = []
            for sk, label, wert, einheit in werte:
                k = schluessel + "/" + sk
                lo, hi = self._sensorSpanne.get(k, (wert, wert))
                lo, hi = min(lo, wert), max(hi, wert)
                self._sensorSpanne[k] = (lo, hi)
                if einheit == "RPM" and hi <= 0:   # freier Lüfteranschluss : erst zeigen, wenn er in dieser Sitzung einmal lief
                    continue
                items.append({"k": label, "en": label, "v": sensor_text(wert, einheit), "col": 1 if einheit == "RPM" else 0,
                              "sub": tr("min {min} · max {max}").replace("{min}", sensor_text(lo, einheit))
                                                                 .replace("{max}", sensor_text(hi, einheit))})
            if not items:
                continue
            items.sort(key=lambda it: it["col"])   # Temperaturen, dann Lüfter (stabil)
            breit = len(items) > 6   # z. B. Super-I/O der Hauptplatine : volle Breite, Temperaturen links, Lüfter rechts
            g = {"title": titel, "en": en, "items": items, "wide": breit,
                 "split": breit and items[0]["col"] == 0 and items[-1]["col"] == 1}
            g["title"], g["badges"] = sensor_titel(titel, en)
            if not breit and len(items) <= 4:   # kleine Karten : jede Messung als Kachel (Wert, Name, min/max)
                for it in items:
                    it["role"] = "kpi"
            if en.startswith("Mainboard") and schluessel.startswith("hwmon"):
                regel = luefter_regelung("/sys/class/hwmon/" + schluessel.split(":")[0])
                if regel:
                    items.append({"k": tr("Fan control"), "en": "Fan control", "v": regel["v"], "ven": regel["ven"],
                                  "sub": "", "col": 2})
            gruppen.append(g)
        # ähnlich große Karten paarweise (CPU + GPU, Speicher + Kühlung …), breite Karten nach den ersten zwei Paaren
        schmal = [g for g in gruppen if not g["wide"]]
        pos = min(4, len(schmal) // 2 * 2)
        return schmal[:pos] + [g for g in gruppen if g["wide"]] + schmal[pos:]

    @pyqtProperty(list, notify=netLiveChanged)
    def netLive(self):
        """Gruppen des Netzwerk-Reiters (aktive Verbindung, Adapter, Datenverbrauch, weitere Adapter), alle 2 s neu."""
        return self._netLive

    def _setNetLive(self, gruppen):
        self._netLive = gruppen
        self.netLiveChanged.emit()

    @pyqtProperty("QVariantMap", constant=True)
    def hwWindow(self):
        """Gespeicherte Größe des Systemdaten-Fensters {w, h, max}."""
        return dict(self._einst["hw_window"])

    @pyqtSlot(int, int, bool)
    def saveHwWindow(self, b, h, maximiert):
        neu = _hw_fenster({"w": b, "h": h, "max": maximiert})
        if neu != self._einst["hw_window"]:
            self._einst["hw_window"] = neu
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))

    @pyqtProperty("QVariantMap", notify=smartInfoChanged)
    def smartInfo(self):
        return self._smartInfo

    @pyqtSlot(str)
    def requestSmart(self, device):
        """SMART-Kennzahlen eines Laufwerks im Hintergrund lesen (udisks2, kein Passwort). Ergebnis in smartInfo[device] :
        die Kennzahlen, oder {"none": true}, wenn udisks2 keine hat (USB-Gehäuse : dann hilft der volle smartctl-Bericht)."""
        if not device.startswith("/dev/") or device in self._smartLaeuft \
                or time.monotonic() - self._smartZeit.get(device, -1e9) < 60:   # frisch genug : kein neuer Thread
            return
        self._smartLaeuft.add(device)

        def lesen():
            try:
                res = smart_udisks(device)
            except Exception:
                res = None
            if res is None:   # kein udisks2-SMART (USB-Gehäuse) : die Werte des letzten smartctl-Berichts, falls es einen gab
                with _SMART_SPERRE:
                    alt = _SMART_BERICHT.get(get_base_disk_device(device))
                res = alt[2] if alt else None
            if not _ENDE.is_set():
                try:
                    self._smartGelesen.emit(device, res if res is not None else {"none": True})
                except RuntimeError:   # Backend beim Beenden schon gelöscht
                    pass
        threading.Thread(target=lesen, daemon=True).start()

    @pyqtProperty("QVariantMap", notify=driveInfoChanged)
    def driveInfo(self):
        return self._driveInfo

    @pyqtSlot(str)
    def requestDriveInfo(self, device):
        """Modell, Firmware, Seriennummer und Bauart der Platte im Hintergrund lesen (lsblk, ohne Root). Ergebnis in
        driveInfo[device] oder {"none": true}. Die Seriennummer bleibt im Speicher : nicht in den Zwischenspeichern, nicht im Protokoll."""
        if not device.startswith("/dev/") or device in self._driveLaeuft \
                or time.monotonic() - self._driveZeit.get(device, -1e9) < 600:   # ändert sich nicht : zehn Minuten Ruhe
            return
        self._driveLaeuft.add(device)

        def lesen():
            try:
                res = laufwerk_daten(device)
            except Exception:
                res = None
            if not _ENDE.is_set():
                try:
                    self._laufwerkGelesen.emit(device, res if res is not None else {"none": True})
                except RuntimeError:   # Backend beim Beenden schon gelöscht
                    pass
        threading.Thread(target=lesen, daemon=True).start()

    def _laufwerkSetzen(self, device, res):
        self._driveLaeuft.discard(device)
        self._driveZeit[device] = time.monotonic() - (590 if res.get("none") else 0)   # ohne Daten : nach 10 s erneut
        if self._driveInfo.get(device) != res:
            self._driveInfo = dict(self._driveInfo, **{device: res})
            self.driveInfoChanged.emit()

    def _smartSetzen(self, device, res):
        self._smartLaeuft.discard(device)
        self._smartZeit[device] = time.monotonic() - (50 if res.get("none") else 0)   # ohne Daten : nach 10 s erneut
        if self._smartInfo.get(device) != res:
            self._smartInfo = dict(self._smartInfo, **{device: res})
            self.smartInfoChanged.emit()

    def _kdeglobalsBeobachten(self):
        """Klickmodus live : KConfig ersetzt kdeglobals beim Speichern durch eine neue Datei (Umbenennen), deshalb wird
        auch der Ordner beobachtet. Viele Programme schreiben in ~/.config : 300 ms gebündelt, gelesen wird nur, wenn sich
        kdeglobals selbst geändert hat (mtime)."""
        self._kdgDatei = os.path.expanduser("~/.config/kdeglobals")
        self._kdgStand = _mtime_oder_0(self._kdgDatei)
        self._kdgTimer = QTimer(self)
        self._kdgTimer.setSingleShot(True)
        self._kdgTimer.setInterval(300)
        self._kdgTimer.timeout.connect(self._kdeglobalsGeaendert)
        self._kdgWatch = QFileSystemWatcher(self)
        pfade = [p for p in (os.path.dirname(self._kdgDatei), self._kdgDatei) if os.path.exists(p)]
        if pfade:
            self._kdgWatch.addPaths(pfade)
        self._kdgWatch.directoryChanged.connect(lambda _p: self._kdgTimer.start())
        self._kdgWatch.fileChanged.connect(lambda _p: self._kdgTimer.start())

    def _kdeglobalsGeaendert(self):
        if os.path.isfile(self._kdgDatei) and self._kdgDatei not in self._kdgWatch.files():
            self._kdgWatch.addPath(self._kdgDatei)   # ersetzte Datei : neu anmelden
        stand = _mtime_oder_0(self._kdgDatei)
        if stand == self._kdgStand:
            return
        self._kdgStand = stand
        self.refreshClickMode()
        self._farben()

    @pyqtSlot()
    def refreshClickMode(self):
        """Neu lesen, wenn das Fenster den Fokus bekommt : eine Änderung in den Systemeinstellungen gilt ohne Neustart."""
        neu = einfachklick_aktiv(self._einst["click_mode"])
        if neu != self._einfachklick:
            self._einfachklick = neu
            self.clickModeChanged.emit()

    @pyqtProperty(int, notify=warnThresholdChanged)
    def warnThreshold(self):
        """Warnschwelle in Prozent freien Platzes (1 bis 25, Standard 20)."""
        return self._warn

    @pyqtSlot(int)
    def setWarnThreshold(self, prozent):
        prozent = warn_begrenzen(prozent)
        if prozent != self._warn:
            self._warn = prozent
            self._einst["warn_threshold_percent"] = prozent
            self._verzoegert("einst", lambda: speichere_einstellungen(dict(self._einst)))
            self.warnThresholdChanged.emit()

    def _desktopAbgleichen(self):
        """Starter im Hintergrund nachziehen, ohne Qt-Aufrufe (darf beim Beenden einfach abbrechen). Die Läufe gehen durch ein
        Schloss und lesen den Namen erst dann : bei schnellem Umbenennen gewinnt immer der zuletzt eingestellte. Erst nach dem
        Durchlauf wird « desktop_name » gemerkt ; stimmt es beim nächsten Start nicht, wird der Abgleich wiederholt."""
        def arbeit():
            with _DESKTOP_SPERRE:
                ziel = self._einst["custom_name"]
                desktop_name_abgleichen(ziel)
                if ziel == self._einst["custom_name"] and self._einst["desktop_name"] != ziel:
                    self._einst["desktop_name"] = ziel
                    speichere_einstellungen(dict(self._einst))
        self._los(threading.Thread(target=arbeit, daemon=True))

    @pyqtProperty(str, notify=customNameChanged)
    def customName(self):
        """Eigener Programmname (leer = Standardnamen)."""
        return self._einst["custom_name"]

    @pyqtSlot(str)
    def setCustomName(self, name):
        name = name_begrenzen(name)
        if name != self._einst["custom_name"]:
            self._einst["custom_name"] = name
            speichere_einstellungen(self._einst)
            self.customNameChanged.emit()
            # Startereintrag im Hintergrund nachziehen : ohne Qt-Aufrufe, darf beim Beenden einfach abbrechen
            self._desktopAbgleichen()

    def _scanLoop(self):
        # scannersInfo : recherche lente (~10 s), au démarrage puis toutes les 10 minutes ou sur « Actualiser ».
        # scannerVeille : une imprimante en veille ne répond pas toujours ; tant qu'une imprimante est
        # installée et qu'aucun scanner n'a répondu, on réessaie chaque minute (10 fois au plus).
        essais_rapides = 0
        while not _ENDE.is_set():
            if self._bereit() and _ENDE.is_set():   # versteckt oder minimiert : nichts im Netz suchen
                break
            delai = 600
            try:
                trouves = detecter_scanners()
                imprimante = any(not d.get("indicator") and not d.get("scanner") for d in self._printers)
                if trouves == [] and imprimante and essais_rapides < 10:
                    essais_rapides += 1
                    delai = 60
                elif trouves:
                    essais_rapides = 0
                if trouves is not None:
                    # zusammengefasst nach Adresse oder Modellkern : ein Netzwerkscanner, der seine Adresse wechselt (DHCP)
                    # oder von zwei Treibern gemeldet wird, ergibt keine zweite Karte ; gerade gefundene Einträge gehen vor
                    vus = {s["device"] for s in trouves}
                    connus = scanner_zusammenfassen(trouves + self._scanners, vus)
                    # un scanner disparu reste affiché « hors ligne », comme une imprimante éteinte
                    self._scanners = [s for s in connus if s["device"] in vus or s.get("network")]
                    self._scanTrouves = vus
                    enregistrer_cache_scanners(self._scanners)
                    self._prnWake.set()
            except Exception as e:
                print("[drivedeck] scanners:", e)
            if self._scanWake.wait(delai):
                essais_rapides = 0   # « Actualiser » : on repart pour une série d'essais rapides
            self._scanWake.clear()

    def _setNetworks(self, new_net):
        self._warnungenPruefen(new_net)
        # wie bei den Laufwerken ohne die genauen Bytes : sie ändern sich bei jedem Zugriff, die Anzeige aber nicht
        if self._signature_disques(new_net) != self._signature_disques(self._networks):
            self._networks = new_net
            self.networksChanged.emit()

    def _setPrinters(self, new_list):
        if new_list != self._printers:
            self._printers = new_list
            self.printersChanged.emit()

    @pyqtSlot(str)
    def forgetPrinter(self, name):   # imprimantesConnues
        oublier_imprimante(name)
        self._prnWake.set()

    @pyqtSlot(str)
    def saveSections(self, texte):
        try:
            data = json.loads(texte)
            etat = {k: {"collapsed": bool(data[k]["collapsed"]), "shown": bool(data[k]["shown"])}
                    for k in SECTIONS}
        except (ValueError, TypeError, KeyError) as e:
            print("[drivedeck] sections:", e)
            return

        def schreiben():
            try:
                os.makedirs(CONFIG_DIR, exist_ok=True)
                schreibe_atomar(SECT_CONFIG, json.dumps(etat))
            except OSError as e:
                print("[drivedeck] sections:", e)
        self._verzoegert("sections", schreiben)

    @pyqtSlot(int, int, bool)
    def saveWindow(self, w, h, maximized):
        # Mémorise la taille. Fenêtre agrandie : on garde la dernière taille normale déjà connue.
        def schreiben():
            etat = load_window_state()
            if not maximized and 640 <= w <= 10000 and 460 <= h <= 10000:
                etat["w"], etat["h"] = int(w), int(h)
            etat["max"] = bool(maximized)
            try:
                os.makedirs(CONFIG_DIR, exist_ok=True)
                schreibe_atomar(WIN_CONFIG, json.dumps(etat))
            except OSError as e:
                print("[drivedeck] window size:", e)
        self._verzoegert("window", schreiben)

    @pyqtSlot(str)
    def launchApp(self, name):
        # Seuls ces programmes peuvent être lancés (barre, et Skanpage depuis la carte d'un scanner)
        if name not in ("systemsettings", "kinfocenter", "skanpage"):
            return
        # im Hintergrund : die Suche nach Skanpage kann « flatpak info » aufrufen, und die Oberfläche soll nie darauf warten
        threading.Thread(target=self._appStarten, args=(name,), daemon=True).start()

    def _appStarten(self, name):
        try:
            cmd = befehl_fuer(name)
            if cmd is None:
                raise FileNotFoundError(name)
            lancer(cmd)
        except OSError:
            if name == "skanpage":
                self.messageRequested.emit(tr("Program not found"),
                                           tr("No scanning program was found on this computer. "
                                              "Please install “skanpage” or “simple-scan”."))
            else:
                self.messageRequested.emit(tr("Program not found"),
                                           tr("The program “{name}” is not installed on this computer.").format(name=name))

    # einstellungsSprung : nur diese Module der Systemeinstellungen dürfen geöffnet werden
    SETTINGS_MODULES = {"kcm_gamecontroller", "kcm_keyboard", "kcm_mouse", "kcm_touchpad", "kcm_tablet",
                        "kcm_printer_manager"}
    _kcm_cache = {}

    @pyqtSlot(str, result=bool)   # pyright: ignore[reportArgumentType]  (PyQt6 akzeptiert Typen, die Stubs nicht)
    def hasSettings(self, module):
        """Ist dieses Modul der Systemeinstellungen installiert? (Dateisuche, gemerkt ; kein Prozessstart)"""
        if module not in self.SETTINGS_MODULES:
            return False
        if module not in self._kcm_cache:
            dirs = [os.path.expanduser("~/.local/share")] + (os.environ.get("XDG_DATA_DIRS") or
                                                              "/usr/local/share:/usr/share").split(":")
            treffer = any(os.path.isfile(os.path.join(d, "applications", module + ".desktop")) for d in dirs if d)
            treffer = treffer or bool(glob.glob("/usr/lib*/qt6/plugins/plasma/kcms/*/%s.so" % module)
                                      or glob.glob("/usr/lib/*/qt6/plugins/plasma/kcms/*/%s.so" % module))
            self._kcm_cache[module] = treffer
        return self._kcm_cache[module]

    @pyqtSlot(str)
    def openSettings(self, module):
        """Öffnet die Systemeinstellungen direkt bei diesem Modul (z. B. kcm_gamecontroller)."""
        if module not in self.SETTINGS_MODULES:
            return
        for cmd in (["systemsettings", module], ["kcmshell6", module]):
            try:
                lancer(cmd)
                return
            except OSError:
                continue
        self.messageRequested.emit(tr("Program not found"),
                                   tr("The program “{name}” is not installed on this computer.").format(name="systemsettings"))

    @pyqtSlot()
    def refreshAll(self):
        self._diskWake.set()
        self._netWake.set()
        self._prnWake.set()
        self._scanWake.set()

    @pyqtSlot(str, str, str)
    def listShares(self, host, user, password):
        # Liste les partages d'un serveur avec smbclient (en arrière-plan). Le mot de passe passe par
        # l'environnement du processus, jamais par la ligne de commande, et n'est pas conservé.
        host, user = host.strip(), user.strip()
        if not re.fullmatch(r"[A-Za-z0-9._:-]+", host):
            self.sharesError.emit(tr("The server address is empty or contains a forbidden character."))
            return
        if user and not re.fullmatch(r"[^/\\@:%\s]+", user):
            self.sharesError.emit(tr("The username contains a forbidden character."))
            return
        threading.Thread(target=self._listSharesWork, args=(host, user, password), daemon=True).start()

    def _listSharesWork(self, host, user, password):
        env = dict(os.environ)
        cmd = ["smbclient", "-g", "-L", "//" + host]
        if user:
            cmd += ["-U", user]
            env["PASSWD"] = password
        else:
            cmd += ["-N"]
        try:
            r = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, timeout=20)
        except FileNotFoundError:
            self.sharesError.emit(tr("The smbclient program is not installed (package “samba”). "
                                     "Type the share name by hand, or use the “Open” button after adding it."))
            return
        except (subprocess.SubprocessError, OSError):
            self.sharesError.emit(tr("The server is not responding (timed out)."))
            return
        finally:
            env.pop("PASSWD", None)
        out = (r.stdout or "") + "\n" + (r.stderr or "")
        shares = []
        for ligne in (r.stdout or "").splitlines():
            parts = ligne.split("|")
            if len(parts) >= 2 and parts[0] == "Disk" and parts[1] and not parts[1].endswith("$"):
                shares.append(parts[1])
        if shares:
            self.sharesFound.emit(shares)
            return
        if "LOGON_FAILURE" in out or "ACCESS_DENIED" in out:
            self.sharesError.emit(tr("Incorrect username or password."))
        elif "CONNECTION_REFUSED" in out or "UNREACHABLE" in out or "Connection to" in out:
            self.sharesError.emit(tr("Server unreachable. Check the address and that the server is turned on."))
        elif r.returncode == 0:
            self.sharesError.emit(tr("No share visible with these credentials."))
        else:
            self.sharesError.emit(tr("The search failed."))

    @pyqtSlot(str, str, str, str, bool, result="QString")
    def networkError(self, host, share, user, password, remember):
        """Was an den Angaben zu einer Freigabe nicht stimmt, "" wenn alles passt. Der Dialog fragt vor dem Schließen :
        so gehen bei einem Tippfehler keine Eingaben verloren."""
        host, share, user = host.strip(), share.strip().strip("/"), user.strip()
        if not re.fullmatch(r"[A-Za-z0-9._:-]+", host):
            return tr("The server address is empty or contains a forbidden character.")
        if not user:
            return tr("The username is required.")
        if not re.fullmatch(r"[^/\\@:%\s]+", user):
            return tr("The username contains a forbidden character.")
        if not share or any(c in share for c in "\\/") or len(share) > 80:
            return tr("The share name is empty or contains a forbidden character.")
        if any(l["host"].lower() == host.lower() and l["share"].lower() == share.lower() for l in load_net_locations()):
            return tr("This location already exists in the list.")
        if remember and not password:
            return tr("Type the password to be able to remember it.")
        return ""

    @pyqtSlot(str, str, str, str, str, bool)
    def addNetwork(self, name, host, share, user, password, remember):
        titre = tr("Cannot add")
        fehler = self.networkError(host, share, user, password, remember)
        if fehler:
            self.messageRequested.emit(titre, fehler)
            return
        name, host, share, user = name.strip(), host.strip(), share.strip().strip("/"), user.strip()
        locs = load_net_locations()
        nouveau = {"name": name, "host": host,
                   "share": share, "user": user}
        if remember:
            nouveau["retenir"] = True
        locs.append(nouveau)
        try:
            save_net_locations(locs)
        except OSError as e:
            self.messageRequested.emit(titre, tr("Could not save the list:\n{error}").format(error=e))
            return
        sync_places(locs)
        if remember:
            def _ranger():
                if not wallet_ecrire(wallet_cle(nouveau), password):
                    self.messageRequested.emit(tr("Password not remembered"),
                                               tr("KWallet could not save the password: "
                                                  "the gauge will not be shown."))
                _ESPACE.pop(net_url(nouveau), None)
                _PORTEFEUILLE["ko_jusqu"] = 0
                self._netWake.set()
            threading.Thread(target=_ranger, daemon=True).start()
        self._netWake.set()

    @pyqtSlot(str)
    def removeNetwork(self, url):
        retirees = [l for l in load_net_locations() if net_url(l) == url and l.get("retenir")]
        locs = [l for l in load_net_locations() if net_url(l) != url]
        try:
            save_net_locations(locs)
        except OSError as e:
            self.messageRequested.emit(tr("Cannot remove"), str(e))
            return
        for l in retirees:
            threading.Thread(target=wallet_loeschen, args=(wallet_cle(l),), daemon=True).start()
        sync_places(locs)
        self._netWake.set()

    @pyqtSlot(str)
    def ejectOptical(self, device):
        threading.Thread(target=self._ejectOptical, args=(device,), daemon=True).start()

    def _ejectOptical(self, device):
        try:
            r = subprocess.run(["eject", device], capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            self.messageRequested.emit(tr("Cannot eject"), tr("Program not found"))
            return
        except (subprocess.SubprocessError, OSError):
            self.messageRequested.emit(tr("Cannot eject"), tr("unknown error"))
            return
        if r.returncode != 0:
            self.messageRequested.emit(tr("Cannot eject"), (r.stderr or "").strip() or tr("unknown error"))

    def _openOptical(self, device):
        # Disque présent mais pas monté : on le monte, puis on l'ouvre dans Dolphin
        if not disque_present(device):
            return
        self._mountOpen(device, True)

    @pyqtSlot(str)
    def mountDevice(self, device):
        threading.Thread(target=self._mountOpen, args=(device, False), daemon=True).start()

    def _mountOpen(self, device, ouvrir):
        """Monte un volume avec udisks (ggf. avec la fenêtre d'authentification de Plasma), puis l'ouvre si voulu."""
        titre = tr("Cannot open") if ouvrir else tr("Cannot mount")
        try:
            r = subprocess.run(["udisksctl", "mount", "-b", device],
                               capture_output=True, text=True, timeout=60)
        except FileNotFoundError:
            self.messageRequested.emit(titre, tr("Program not found"))
            return
        except (subprocess.SubprocessError, OSError):
            self.messageRequested.emit(titre, tr("unknown error"))
            return
        if r.returncode == 0:
            m = re.search(r" at (.+?)\.?\s*$", (r.stdout or "").strip())
        else:   # « already mounted at `/run/media/…' » : on ouvre simplement le volume déjà monté
            m = re.search(r"already mounted at [`'\"](.+?)['\"]", r.stderr or "")
        if not m:
            detail = ((r.stderr or "") + (r.stdout or "")).strip() or tr("unknown error")
            self.messageRequested.emit(titre, detail)
            return
        self._diskWake.set()
        if ouvrir:
            self.openFolder(m.group(1))

    @pyqtSlot(str)
    def unmountNetwork(self, mountpoint):
        threading.Thread(target=self._unmountNetwork, args=(mountpoint,), daemon=True).start()

    def _unmountNetwork(self, mountpoint):
        titre = tr("Cannot disconnect")
        if not mountpoint.startswith("/"):
            return
        try:
            r = subprocess.run(["umount", mountpoint], capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            self.messageRequested.emit(titre, tr("Program not found"))
            return
        except (subprocess.SubprocessError, OSError):
            self.messageRequested.emit(titre, tr("unknown error"))
            return
        if r.returncode != 0:
            fehler = (r.stderr or "").strip()
            if umount_braucht_root(fehler) and shutil.which("pkexec"):
                # kein « user »-Eintrag in /etc/fstab : einmal anbieten, mit Administratorrechten zu trennen
                self.unmountAdminOffered.emit(mountpoint, os.path.basename(mountpoint.rstrip("/")) or mountpoint)
            else:
                self.messageRequested.emit(titre, fehler or tr("unknown error"))
        self._netWake.set()
        self._diskWake.set()

    @pyqtSlot(str)
    def unmountNetworkAdmin(self, mountpoint):
        threading.Thread(target=self._unmountNetworkAdmin, args=(mountpoint,), daemon=True).start()

    def _unmountNetworkAdmin(self, mountpoint):
        """pkexec umount, nur für einen Einhängepunkt, der gerade wirklich ein Netzwerk-Dateisystem ist (nie freier Pfad)."""
        titre = tr("Cannot disconnect")
        if mountpoint not in {m["mountpoint"] for m in list_network_mounts()}:
            return
        try:
            r = subprocess.run(["pkexec", "umount", mountpoint], capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            self.messageRequested.emit(titre, tr("Program not found"))
            return
        if r.returncode not in (0, 126, 127):   # 126/127 : Passwortabfrage abgebrochen oder abgelehnt -> still
            self.messageRequested.emit(titre, (r.stderr or "").strip() or tr("unknown error"))
        self._netWake.set()
        self._diskWake.set()

    @pyqtSlot(str)
    def copyText(self, text):
        _in_zwischenablage(text)

    def _druckerName(self, name):
        """Nur Namen echter Druckerwarteschlangen, die DriveDeck selbst anzeigt (nie freier Text an lp / lpoptions)."""
        return name if any(d.get("name") == name and not d.get("indicator") and not d.get("scanner")
                           for d in self._printers) else ""

    @pyqtSlot(str)
    def setDefaultPrinter(self, name):
        """Macht diese Warteschlange zum Standarddrucker des Benutzers (lpoptions -d, ohne Administratorrechte)."""
        name = self._druckerName(name)
        if name:
            threading.Thread(target=self._standardDrucker, args=(name,), daemon=True).start()

    def _standardDrucker(self, name):
        titre = tr("Cannot set default printer")
        try:
            r = subprocess.run(["lpoptions", "-d", name], capture_output=True, text=True, timeout=10)
        except (subprocess.SubprocessError, OSError):
            self.messageRequested.emit(titre, tr("Program not found"))
            return
        if r.returncode != 0:
            self.messageRequested.emit(titre, (r.stderr or "").strip() or tr("unknown error"))
        self._prnWake.set()

    @pyqtSlot(str)
    def printTestPage(self, name):
        name = self._druckerName(name)
        if name:
            threading.Thread(target=self._testseite, args=(name,), daemon=True).start()

    def _testseite(self, name):
        titre = tr("Cannot print test page")
        # « testprint » ist eine Banner-Vorlage : mit diesem Dokumentformat füllt CUPS (bannertopdf) Druckername, Treiber,
        # Auftragsnummer usw. unter der Grafik ein, genau wie die Testseite der CUPS-Weboberfläche
        seite = next((f for f in [os.path.join(os.environ.get("CUPS_DATADIR", ""), "testprint")] +
                      [os.path.join(d, "cups/data/testprint") for d in ("/usr/share", "/usr/local/share", "/usr/lib")]
                      if os.path.isfile(f)), "")
        if not seite:
            self.messageRequested.emit(titre, tr("unknown error"))
            return
        try:
            r = subprocess.run(["lp", "-d", name, "-o", "document-format=application/vnd.cups-pdf-banner", seite], capture_output=True, text=True, timeout=15)
        except (subprocess.SubprocessError, OSError):
            self.messageRequested.emit(titre, tr("Program not found"))
            return
        if r.returncode != 0:
            self.messageRequested.emit(titre, (r.stderr or "").strip() or tr("unknown error"))

    _SCAN_APP = [0.0, False]   # (Zeitpunkt, Ergebnis) : QML fragt bei jedem Neuaufbau einer Scannerkarte

    @pyqtSlot(result=bool)   # pyright: ignore[reportArgumentType]  (PyQt6 akzeptiert Typen, die Stubs nicht)
    def hasScanApp(self):
        """Gibt es ein Scan-Programm ? Antwortet sofort mit dem letzten Stand ; älter als 30 s wird er im Hintergrund erneuert
        (« flatpak info » kann Sekunden dauern). Den ersten Stand holt die Druckerschleife, bevor eine Scannerkarte erscheint."""
        if time.monotonic() - Backend._SCAN_APP[0] > 30:
            threading.Thread(target=self._scanAppPruefen, daemon=True).start()
        return Backend._SCAN_APP[1]

    @staticmethod
    def _scanAppPruefen():
        Backend._SCAN_APP[0] = time.monotonic()   # zuerst : weitere Fragen starten keine zweite Prüfung
        Backend._SCAN_APP[1] = befehl_fuer("skanpage") is not None

    @pyqtSlot(str)
    def copyPath(self, path):
        _in_zwischenablage(chemin_affiche(path))

    @pyqtSlot(str)
    def openTerminal(self, path):
        path = chemin_affiche(path)
        titre = tr("Cannot open terminal")
        if not ist_ordner(path):
            self.messageRequested.emit(titre, tr("Folder not found"))
            return
        befehle = []
        t = standard_terminal()
        if t:
            befehle.append(_terminal_aufruf(t, path))
        for rueck in (["konsole", "--workdir", path], ["xdg-terminal-exec"], ["x-terminal-emulator"]):
            if rueck not in befehle:
                befehle.append(rueck)
        for cmd in befehle:
            try:
                lancer(cmd, cwd=path)   # cwd zusätzlich : Terminals ohne eigene Ordner-Option starten so im Zielordner
                return
            except FileNotFoundError:
                continue
            except OSError as e:
                self.messageRequested.emit(titre, str(e))
                return
        self.messageRequested.emit(titre, tr("No terminal program found"))

    @pyqtSlot(str, str)
    def unmountDevice(self, device, label):
        """Aushängen : nur abmelden, das Laufwerk bleibt eingeschaltet (anders als « Sicher entfernen »)."""
        threading.Thread(target=self._unmount, args=(device, label), daemon=True).start()

    def _unmount(self, device, label):
        titre = tr("Cannot unmount")
        try:
            r = subprocess.run(["udisksctl", "unmount", "-b", device], capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            self.messageRequested.emit(titre, tr("The udisksctl command was not found on this system."))
            return
        except subprocess.TimeoutExpired:
            self.messageRequested.emit(titre, tr("Unmounting {label} timed out.").format(label=label))
            return
        except OSError as e:
            self.messageRequested.emit(titre, str(e))
            return
        if r.returncode != 0:
            detail = r.stderr.strip() or tr("unknown error")
            self.messageRequested.emit(titre, tr("Could not unmount {label}:\n{detail}\n\n"
                                                 "Check that no file is still open on this drive.").format(label=label, detail=detail))
            return
        self._diskWake.set()   # die Karte zeigt sofort « Nicht eingebunden »

    @pyqtSlot(str, str)
    def ejectDevice(self, device, label):
        threading.Thread(target=self._eject, args=(device, label),
                         daemon=True).start()

    def _eject(self, device, label):
        """Sicher entfernen : alle Partitionen der Platte aushängen, verschlüsselte Bereiche schließen, dann abschalten.
        « Du kannst es abziehen » steht nur da, wenn nachweislich nichts mehr in Gebrauch ist."""
        titre = tr("Cannot eject")
        base = get_base_disk_device(device)

        def befehl(verb, ziel, limit):
            return subprocess.run(["udisksctl", verb, "-b", ziel], capture_output=True, text=True, timeout=limit)

        belegt, container = platte_in_gebrauch(base) or ([], [])
        system = any(p == "/" for _, p in belegt)   # das laufende System liegt auf dieser Platte : nur das gewählte Volume aushängen
        ziele = [device] + ([] if system else list(dict.fromkeys(g for g, _ in belegt if g != device)))
        for ziel in ziele:
            # dasselbe Volume kann mehrfach eingehängt sein (btrfs-Subvolumes) : je Einhängepunkt ein Aufruf
            for _ in range(max(1, sum(1 for g, _ in belegt if g == ziel))):
                try:
                    result = befehl("unmount", ziel, 30)
                except FileNotFoundError:
                    self.messageRequested.emit(
                        titre, tr("The udisksctl command was not found on this system."))
                    return
                except (subprocess.SubprocessError, OSError):
                    self.messageRequested.emit(
                        titre, tr("Unmounting {label} timed out.").format(label=label))
                    return
                if result.returncode != 0:
                    detail = result.stderr.strip() or tr("unknown error")
                    self.messageRequested.emit(
                        titre,
                        tr("Could not unmount {label}:\n{detail}\n\n"
                           "Check that no file is still open on this drive.").format(label=label, detail=detail))
                    self._diskWake.set()
                    return
        detail = ""
        try:
            for ziel in [] if system else container:   # LUKS : offene Container schließen, sonst bleibt die Platte in Gebrauch
                result = befehl("lock", ziel, 30)
                detail = detail or (result.stderr.strip() if result.returncode != 0 else "")
            result = befehl("power-off", base, 30)
            if result.returncode == 0:
                return
            detail = result.stderr.strip() or detail or tr("unknown error")
        except subprocess.TimeoutExpired:
            detail = tr("The drive did not answer in time.")
        except (OSError, subprocess.SubprocessError) as e:
            detail = str(e)
        finally:
            self._diskWake.set()
        rest = platte_in_gebrauch(base)
        if rest is not None and not rest[0] and not rest[1]:
            text = tr("{label} was unmounted but could not be powered off:\n{detail}\n\n"
                      "You can still unplug it.")
        else:
            text = tr("{label} was unmounted but could not be powered off:\n{detail}\n\n"
                      "Do not unplug it yet: the drive may still be in use.")
        self.messageRequested.emit(tr("Partial eject"), text.format(label=label, detail=detail))

    @pyqtSlot(str)
    def showSmart(self, device):
        threading.Thread(target=self._smart, args=(device,),
                         daemon=True).start()

    @pyqtSlot(str)
    def readSmartUsb(self, device):
        """SMART einer Platte im USB-Gehäuse für die Inspector-Karte lesen : dieselbe smartctl-Kaskade wie der Bericht
        (einmal pkexec), aber ohne Berichtsfenster. Ein Bericht, der jünger als 60 s ist, wird wiederverwendet."""
        threading.Thread(target=self._smart, args=(device, False), daemon=True).start()

    def _smartWerteMelden(self, device, base, text):
        """Kennzahlen aus einem smartctl-Bericht übernehmen (Inspector, Eigenschaften) und den Bericht 60 s merken."""
        werte = smartctl_werte(text)
        if werte is not None:
            werte["stand"] = time.strftime("%H:%M")
        with _SMART_SPERRE:
            _SMART_BERICHT[base] = (time.monotonic(), text, werte, _diskseq(os.path.basename(base)))
        _SANTE.pop(os.path.basename(os.path.realpath(device)), None)   # Karte und Benachrichtigung bewerten gleich neu
        self._diskWake.set()
        if werte is not None and not _ENDE.is_set():
            try:
                self._smartGelesen.emit(device, werte)
            except RuntimeError:
                pass

    def _smart(self, device, bericht=True):
        """Je Platte nur ein Lauf : ein zweiter Klick wartet nicht mit einer eigenen Passwortabfrage daneben, er sorgt
        höchstens dafür, dass der laufende sein Ergebnis auch als Bericht zeigt."""
        base = get_base_disk_device(device)
        with _SMART_SPERRE:
            laeuft = self._smartctlLaeuft.get(base)
            if laeuft is not None:
                laeuft["bericht"] = laeuft["bericht"] or bericht
                return
            lauf = self._smartctlLaeuft[base] = {"bericht": bericht}
        try:
            self._smartLesen(device, base, lauf)
        finally:
            with _SMART_SPERRE:
                self._smartctlLaeuft.pop(base, None)

    def _smartLesen(self, device, base, lauf):
        titre = tr("SMART unavailable")
        with _SMART_SPERRE:
            frisch = _SMART_BERICHT.get(base)
        if frisch and time.monotonic() - frisch[0] < 60:   # eben erst gelesen : kein zweites pkexec
            if frisch[2] is not None:
                try:
                    self._smartGelesen.emit(device, frisch[2])
                except RuntimeError:
                    pass
            if lauf["bericht"]:
                self.smartReady.emit("SMART - " + base, frisch[1])
            return
        varianten = smart_varianten(laufwerk_ist_usb(base), base)
        hinweis_text = tr("Note: the external USB enclosure or bridge controller does not support SMART pass-through.")

        def run(extra, timeout):   # LC_ALL=C : Zahlen ohne Tausenderpunkte der Systemsprache (smartctl_werte liest sie)
            return subprocess.run(["smartctl", "-a", *extra, base], capture_output=True, text=True, timeout=timeout,
                                  env=dict(os.environ, LC_ALL="C"))

        def melden(text, gut):
            if gut:
                self._smartWerteMelden(device, base, text)
            if lauf["bericht"]:
                self.smartReady.emit("SMART - " + base, text)

        # Ohne Root : alle Varianten nacheinander (kostet nichts). Erst wenn der Zugriff verweigert wird, folgt EIN pkexec.
        erstes, brauchbar, rechte = None, None, False
        for extra in varianten:
            try:
                r = run(extra, 30 if erstes is None else 20)
            except FileNotFoundError:
                self.messageRequested.emit(
                    titre, tr("The smartctl command was not found.\n\n"
                              "Install the smartmontools package to enable this feature."))
                return
            except (subprocess.SubprocessError, OSError):
                if erstes is None:
                    if lauf["bericht"]:
                        self.messageRequested.emit(titre, tr("Reading SMART timed out."))
                    return
                continue
            erstes = erstes or r
            text = (r.stdout + r.stderr).lower()
            if "permission denied" in text or "must be root" in text:
                rechte = True
                break
            if smart_ok(r):
                brauchbar = r
                break

        if rechte:
            # Eine einzige Root-Shell führt die ganze Kaskade aus : Polkit fragt genau einmal nach dem Passwort
            try:
                r = subprocess.run(["pkexec", "sh", "-c", SMART_ROOT_SKRIPT, "sh", base, *(" ".join(v) for v in varianten)],
                                   capture_output=True, text=True, timeout=240)
            except FileNotFoundError:
                self.messageRequested.emit(
                    tr("Insufficient rights"),
                    tr("Reading SMART requires root rights, and pkexec "
                       "(graphical elevation) was not found on this system."))
                return
            except (subprocess.SubprocessError, OSError):
                if lauf["bericht"]:
                    self.messageRequested.emit(titre, tr("Reading SMART timed out."))
                return
            if r.returncode in (126, 127) and not (r.stdout or "").strip():   # Passwortabfrage abgebrochen
                return
            ausgabe = (r.stdout or "").strip()
            gut = SMART_ROOT_MARKE not in ausgabe
            if not gut:   # keine Variante lieferte Daten
                ausgabe = hinweis_text + "\n\n" + ausgabe.replace(SMART_ROOT_MARKE, "").strip()
            melden(ausgabe or (r.stderr or "").strip() or tr("No information available."), gut and bool(ausgabe))
            return

        r = brauchbar or erstes
        if r is None:   # keine Variante hat überhaupt ein Ergebnis geliefert
            if lauf["bericht"]:
                self.smartReady.emit("SMART - " + base, tr("No information available."))
            return
        output = (r.stdout.strip() or r.stderr.strip() or tr("No information available."))
        if brauchbar is None:
            output = hinweis_text + "\n\n" + output
        melden(output, brauchbar is not None)

    @pyqtSlot(str, str, str)
    def renameDevice(self, device, fstype, label):
        threading.Thread(target=self._rename, args=(device, fstype, label),
                         daemon=True).start()

    @pyqtSlot(str, str, result="QString")
    def volumeNameError(self, fstype, label):
        """Warum ein Datenträger nicht so heißen kann, "" wenn der Name passt (der Dialog prüft vor dem Schließen)."""
        label, fs = label.strip(), fstype.lower()
        if fs not in NOM_LIMITES:
            return tr("Renaming is not supported for this format ({fstype}).").format(fstype=fstype)
        if not label or "/" in label or any(ord(c) < 32 for c in label):
            return tr("The name is empty or contains a forbidden character.")
        if len(label.encode("utf-8")) > NOM_LIMITES[fs]:
            return tr("The name is too long for this format (maximum {max} characters).").format(max=NOM_LIMITES[fs])
        return ""

    def _rename(self, device, fstype, label):
        titre = tr("Cannot rename")
        fehler = self.volumeNameError(fstype, label)
        if fehler:
            self.messageRequested.emit(titre, fehler)
            return
        label = label.strip()
        fs = fstype.lower()
        a_chaud = {"ext2", "ext3", "ext4", "btrfs", "xfs"}

        if fs not in a_chaud:
            try:
                r = subprocess.run(["udisksctl", "unmount", "-b", device],
                                   capture_output=True, text=True, timeout=15)
            except (OSError, subprocess.SubprocessError):
                self.messageRequested.emit(titre, tr("Unmounting the disk failed."))
                return
            if r.returncode != 0:
                detail = r.stderr.strip() or tr("unknown error")
                self.messageRequested.emit(
                    titre,
                    tr("Could not unmount the disk:\n{detail}\n\n"
                       "Close the windows and applications that use this drive, then try again.").format(detail=detail))
                return

        obj = "/org/freedesktop/UDisks2/block_devices/" + os.path.basename(device)
        valeur = "'" + label.replace("\\", "\\\\").replace("'", "\\'") + "'"
        ok = False
        detail = ""
        try:
            r = subprocess.run(
                ["gdbus", "call", "--system", "--dest", "org.freedesktop.UDisks2",
                 "--object-path", obj,
                 "--method", "org.freedesktop.UDisks2.Filesystem.SetLabel",
                 valeur, "{}"],
                capture_output=True, text=True, timeout=30)
            ok = r.returncode == 0
            detail = r.stderr.strip() or tr("unknown error")
        except (OSError, subprocess.SubprocessError):
            detail = tr("gdbus not found or timed out.")

        if fs not in a_chaud:
            try:
                r = subprocess.run(["udisksctl", "mount", "-b", device],
                                   capture_output=True, text=True, timeout=15)
                if r.returncode != 0:
                    self.messageRequested.emit(
                        tr("Remount failed"),
                        tr("The disk could not be remounted:\n{detail}\n\n"
                           "Unplug it and plug it back in.").format(
                               detail=r.stderr.strip() or tr("unknown error")))
            except (OSError, subprocess.SubprocessError):
                pass

        if not ok:
            self.messageRequested.emit(titre, detail)

    @pyqtSlot(str, result="QString")
    def grossesSymbol(self, name):
        """Datei der großen Fassung eines Ordnersymbols für die Seitenleiste, "" = den Namen verwenden."""
        return "" if "/" in name else _grosses_symbol(QIcon.themeName(), name, tuple(p for p in QIcon.themeSearchPaths() if not p.startswith(":")))

    @pyqtSlot(str)
    def openFolder(self, path):
        if not path:   # nicht eingebundenes Laufwerk : es gibt nichts zu öffnen
            return
        if path.startswith("optical:"):
            threading.Thread(target=self._openOptical, args=(path[8:],), daemon=True).start()
            return
        if path.startswith("unmounted:"):   # nicht eingebundenes Volume : einbinden, dann öffnen
            threading.Thread(target=self._mountOpen, args=(path[10:], True), daemon=True).start()
            return
        path = chemin_affiche(path)
        fm = self._dateimanager
        # eingestellter Dateimanager (z. B. ein eigener) für lokale Ordner ; Netzwerkadressen (smb://, sftp://) weiter über Dolphin bzw.
        # xdg-open, weil dort KIO die Anmeldung übernimmt und nicht jeder Dateimanager solche Adressen kennt
        if fm is not None and "dolphin" not in fm["id"].lower() and path.startswith("/"):
            argv = exec_argumente(fm["exec"], path)
            try:
                if argv:
                    lancer(argv)
                    return
            except OSError:
                pass
        try:
            lancer(["dolphin", "--new-window", path])
        except OSError:   # fehlt oder nicht startbar (auch PermissionError) : Rückfall auf xdg-open
            try:
                lancer(["xdg-open", path])
            except Exception:
                print(f"[drivedeck] could not open {path}")


QML = """
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import QtQuick.Shapes
import QtQuick.Dialogs
import QtQuick.Effects
import org.kde.kirigami as Kirigami

QQC2.ApplicationWindow {
    id: win
    visible: true
    // Eigener Name (Rechtsklick auf die Titelleiste oder die Laufwerksüberschrift) ; leer = « DriveDeck » bzw. « This PC »
    readonly property string customName: (backend && backend.customName) ? backend.customName : ""
    title: customName !== "" ? customName : "DriveDeck"
    // minRuban : la fenêtre ne descend pas sous la largeur du ruban (elle dépend de la langue)
    // Die Gruppen rechts von « Anzeigen » (Übersicht, Info & Filter, Schnellaktionen) zählen nicht mit : sie erscheinen nur, wenn
    // Platz ist. Sonst würde ihr Erscheinen die Mindestbreite anheben und das Fenster nie wieder schmaler werden lassen.
    minimumWidth: 800
    width: Math.max(minimumWidth, winInit.w > 0 ? winInit.w : 850)   // tailleInitiale
    // minHauteur : avec le ruban, il faut voir la première rangée de disques en entier
    minimumHeight: 520
    height: Math.max(520, winInit.h > 0 ? winInit.h : 584)
    // fenetreMemo : la taille est enregistrée à la fermeture (visibility 4 = fenêtre agrandie)
    // Warmstart (Einstellung, sonst aus) : das Schließen-Kreuz versteckt das Fenster nur ; Strg+Q, Abmelden und SIGTERM beenden immer
    property bool ganzBeenden: false
    property bool warMaximiert: false
    onClosing: (ereignis) => {
        backend.saveWindow(win.width, win.height, win.visibility === 4)
        if (!backend.keepRunning || win.ganzBeenden)
            return
        ereignis.accepted = false
        win.warMaximiert = win.visibility === 4
        backend.setHidden(true)
        if (hwWinLoader.item !== null)
            (hwWinLoader.item as Window).close()
        win.hide()
    }
    function beenden() {
        win.ganzBeenden = true
        backend.setHidden(false)
        win.close()
    }
    // fensterAktiv : 0 = versteckt, 3 = minimiert -> Hintergrundabfragen ruhen, Endlos-Animationen stehen still
    readonly property bool fensterAktiv: win.visibility !== 0 && win.visibility !== 3
    // direkt aus visibility : die Property fensterAktiv ist beim Auslösen dieses Handlers noch nicht nachgezogen (Startfehler rc4)
    onVisibilityChanged: backend.setActive(win.visibility !== 0 && win.visibility !== 3)
    Component.onCompleted: {
        if (winInit.max)
            win.showMaximized()
        keyHandler.forceActiveFocus()
        probeRoots()
    }
    // Eigener Titelbalken : kein KWin-Rahmen. Das Fenster ist transparent, die Flächen darin scheinen nur durch, wenn der
    // Compositor Blur anbietet (glassFx) ; sonst bleiben sie deckend.
    // Systemrahmen (Issue #5, Einstellung, gilt ab dem Start) : KWin zeichnet Titelleiste, Rahmen, Schatten und Knöpfe ;
    // DriveDeck lässt dann eigene Knöpfe, Griffe, Titel und runde Ecken weg
    readonly property bool sysDeko: winDecoInit === true
    flags: sysDeko ? Qt.Window : (Qt.Window | Qt.FramelessWindowHint)
    color: "transparent"
    readonly property real glassBody: glassFx.active ? 0.985 : 1.0   // Inhalt und Fußzeile
    readonly property bool framed: !sysDeko && visibility !== 4 && visibility !== 5   // eigener Rahmen, weder maximiert noch Vollbild : Rand und Griffe
    readonly property real cornerR: framed ? 12 : 0   // Eckenradius (Python liest ihn für die Blur-Region)
    function toggleMax() {
        if (win.visibility === 4)
            win.showNormal()
        else
            win.showMaximized()
    }

    // rubriquesMemo : repli de chaque rubrique et rubriques affichées, retenus d'une ouverture à l'autre
    // Hover/Auswahl der Karten : im Ruhezustand schwebt der Inhalt frei ; beim Überfahren eine neutrale Fläche, ausgewählt im
    // Akzent (wie die Seitenleiste), im Dunkeln mit einer hauchfeinen Lichtkante am oberen Rand
    component GlassHover: Rectangle {
        id: gh
        property bool hovered: false
        property bool selected: false
        property bool pressed: false
        z: -1
        radius: win.rKarte
        opacity: (hovered || selected || pressed) ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
        // Hover : die Karte wird heller ; Auswahl : Verlauf im Akzent mit feinem Rand
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: gh.selected ? Qt.alpha(win.glanzA, gh.pressed ? 0.30 : 0.20) : (gh.pressed ? win.pressFill : win.hoverFill) }
            GradientStop { position: 1; color: gh.selected ? Qt.alpha(win.glanzA, gh.pressed ? 0.18 : 0.08) : (gh.pressed ? win.pressFill : win.hoverFill) }
        }
        border.width: 1
        border.color: gh.selected ? Qt.alpha(win.glanzA, 0.55) : win.kartenRand
    }
    // Sparkline der letzten 60 s : Linie mit weich auslaufender Fläche darunter
    // Label, das beim Kürzen (…) den vollen Text als Tooltip zeigt : Titel, Namen und Statuszeilen mit variabler Länge
    // Namen aus Firmware und Geräten bleiben Text. Labels : textFormat PlainText ; der Tooltip erkennt Markup von selbst,
    // ein unsichtbares Zeichen nach « < » und « & » verhindert das, ohne etwas Sichtbares zu ändern
    function tipPlain(s) { return String(s).replace(/([<&])/g, "$1\\u2060") }
    component ElideLabel: QQC2.Label {
        textFormat: Text.PlainText
        elide: Text.ElideRight
        HoverHandler { id: elideHover }
        QQC2.ToolTip.visible: truncated && elideHover.hovered
        QQC2.ToolTip.delay: 400
        QQC2.ToolTip.text: win.tipPlain(text)
    }
    component Spark: Item {
        id: sp
        property var values: []
        property real maxV: 100
        property color tone: "#1e88e5"
        property color tone2: tone
        property bool wurzel: false   // Raten : Wurzelmaßstab, sonst verschwindet Kleines neben einer Spitze
        property real boden: 1   // Luft unter der Nulllinie : in Karten bleibt die Linie von den runden Ecken weg
        property real fuss: 0.04   // Deckkraft der Fläche am unteren Rand
        readonly property int fenster: 40   // so viele Messwerte sind zu sehen
        readonly property real schritt: width / (fenster - 1)
        // Der neueste Wert entsteht rechts neben dem Rand, dann gleitet das ganze Band bis zum nächsten Messwert nach links.
        // Je Bild ändert sich nur die Verschiebung, die Kurve selbst wird einmal je Messwert gebaut
        property real versatz: 0        // Rest des Wegs in Messwerten
        property real hoehe: 1          // Übergang, wenn sich der Maßstab ändert : 0,5 s im Takt der Kurven, nicht mit der Bildschirmfrequenz
        property real hubVon: 1         // Höhe am Anfang des Übergangs
        property real hubRest: 0        // 1 → 0 : so viel des Übergangs steht noch aus
        property double zuletzt: 0
        property real abstand: 1000     // ms zwischen zwei Messwerten : das Backend misst einmal je Sekunde
        property double messzeit: 0     // Zeitpunkt des neuesten Messwerts, falls bekannt : eine neue Kurve steigt mitten im Takt ein
        property real tempo: 0          // Messwerte je Sekunde
        property real maxAlt: maxV
        readonly property bool gleitet: win.fliessend && visible
        onGleitetChanged: {
            if (!gleitet) {
                versatz = 0
                hubRest = 0
                hoehe = 1
            }
        }
        onValuesChanged: {
            const jetzt = Date.now(), takt = jetzt - zuletzt
            const erster = zuletzt === 0
            zuletzt = jetzt
            if (!gleitet || erster || values.length < 2)
                return
            versatz = Math.min(2, versatz + 1)
            // Tempo aus dem gemittelten Abstand der Messwerte, eine Spur langsamer : das Band steht nie still, bevor der nächste kommt
            // Nur volle Takte zählen : direkt nach dem Anlegen ist der erste zu kurz, nach einer Ruhepause zu lang (sonst ruckelt es sekundenlang)
            if (takt > 700 && takt < 1500)
                abstand = abstand * 0.7 + takt * 0.3
            tempo = versatz / (abstand / 1000 * 1.04)
        }
        Component.onCompleted: {
            if (gleitet && messzeit > 0 && values.length > 1) {
                tempo = 1 / (abstand / 1000 * 1.04)
                versatz = Math.max(0, 1 - tempo * (Date.now() - messzeit) / 1000)
            }
        }
        onMaxVChanged: {
            if (gleitet && maxAlt > 0 && maxV > 0) {
                const v = maxV / maxAlt
                hubVon = Math.max(0.3, Math.min(3, hoehe * (wurzel ? Math.sqrt(v) : v)))
                hoehe = hubVon
                hubRest = 1
            }
            maxAlt = maxV
        }
        Connections {
            target: win
            enabled: sp.gleitet && (sp.versatz > 0 || sp.hubRest > 0)
            function onBild(dt) {
                sp.versatz = Math.max(0, sp.versatz - sp.tempo * dt)
                if (sp.hubRest > 0) {   // schnell los, sanft an (OutCubic)
                    sp.hubRest = Math.max(0, sp.hubRest - dt / 0.5)
                    sp.hoehe = 1 + (sp.hubVon - 1) * Math.pow(sp.hubRest, 3)
                }
            }
        }
        function anteil(v) {
            const a = Math.min(1, Math.max(0, v) / Math.max(1e-9, maxV))
            return wurzel ? Math.sqrt(a) : a
        }
        // Weiche Kurve durch die Messwerte, der letzte am rechten Rand ; vor dem ersten Messwert liegt sie auf der Nulllinie
        function weg(geschlossen) {
            const n = Math.min(values.length, fenster + 3), ab = values.length - n, unten = height - boden
            if (n === 0 || width <= 0)
                return ""
            const y = function(i) { return unten - (unten - 3) * anteil(values[ab + i]) }
            const f = function(v) { return v.toFixed(1) }
            let x = width - (n - 1) * schritt, vor = y(0), p = ""
            const links = -3 * schritt
            if (x > links) {
                const m = x - schritt / 2
                p = "M" + f(links) + "," + f(unten) + " H" + f(x - schritt) + " C" + f(m) + "," + f(unten) + " " + f(m) + "," + f(vor) + " " + f(x) + "," + f(vor)
            } else {
                p = "M" + f(x) + "," + f(vor)
            }
            const start = Math.min(x, links)
            for (let i = 1; i < n; i++) {
                const nx = x + schritt, ny = y(i), m = (x + nx) / 2
                p += " C" + f(m) + "," + f(vor) + " " + f(m) + "," + f(ny) + " " + f(nx) + "," + f(ny)
                x = nx
                vor = ny
            }
            return geschlossen ? p + " V" + f(height) + " H" + f(start) + " Z" : p
        }
        clip: true
        Shape {
            width: sp.width
            height: sp.height
            transform: [ Scale { origin.y: sp.height - sp.boden; yScale: sp.hoehe }, Translate { x: sp.versatz * sp.schritt } ]
            preferredRendererType: Shape.GeometryRenderer   // nur die Fläche, ihre Kante deckt die Linie
            ShapePath {
                strokeColor: "transparent"
                fillGradient: LinearGradient {
                    x1: 0; y1: 0; x2: 0; y2: sp.height
                    GradientStop { position: 0.0; color: Qt.alpha(sp.tone2, 0.50) }
                    GradientStop { position: 1.0; color: Qt.alpha(sp.tone, sp.fuss) }
                }
                PathSvg { path: sp.weg(true) }
            }
        }
        // Die Linie mit ihrem Verlauf ist ein fertiges Bild, das nur bei einem neuen Messwert entsteht ; dazwischen wird es verschoben.
        // Bewegte sich etwas innerhalb der Ebene, zeichnete Qt das ganze Fenster je Takt zweimal (Ebene geändert -> noch ein Bild)
        Item {
            id: band
            readonly property real links: width - sp.width   // so weit reicht die Kurve links über den Rand hinaus
            x: sp.versatz * sp.schritt - links
            width: Math.ceil(sp.width + 3 * sp.schritt)
            height: sp.height
            Item {   // die Linie ; mit Grafik-Backend nur als Maske für den Verlauf darunter
                id: spLinie
                anchors.fill: parent
                visible: !win.effekte
                layer.enabled: win.effekte
                layer.samples: 4
                layer.smooth: true   // das Band steht meist zwischen zwei Pixeln
                Shape {
                    x: band.links
                    width: sp.width
                    height: sp.height
                    transform: Scale { origin.y: sp.height - sp.boden; yScale: sp.hoehe }
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: sp.tone
                        strokeWidth: 1.8
                        fillColor: "transparent"
                        joinStyle: ShapePath.RoundJoin
                        capStyle: ShapePath.RoundCap
                        PathSvg { path: sp.weg(false) }
                    }
                }
            }
            Rectangle {
                id: spVerlauf
                anchors.fill: parent
                visible: false
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: band.width > 0 ? band.links / band.width : 0; color: sp.tone }
                    GradientStop { position: 1; color: sp.tone2 }
                }
            }
            MultiEffect {
                anchors.fill: parent
                visible: win.effekte
                source: spVerlauf
                maskEnabled: true
                maskSource: spLinie
                maskThresholdMin: 0.5
                maskSpreadAtMin: 1.0   // weiche Kanten statt harter Schwelle
            }
        }
    }
    // Füllstandsbalken (Karten, Seitenleiste, Inspector) : anteil 0…1, stufe 0 normal, 1 Warnschwelle, 2 kurz vor voll
    component CapacityBar: Rectangle {
        id: cap
        property real anteil: 0
        property int stufe: 0
        property bool ebene: false   // in scrollenden Dialogen : Qt lässt einen Verlauf, der außerhalb beginnt, sonst als Rest stehen ; dafür ohne Leuchten
        implicitHeight: 4
        radius: height / 2
        layer.enabled: cap.ebene
        color: Qt.alpha(Kirigami.Theme.textColor, 0.10)   // Spur
        Item {
            id: capFill
            z: 1
            property real gezeigt: 0
            property bool gleiten: true   // unter 1 px springt der Balken : sonst 600 ms neu zeichnen für nichts Sichtbares
            readonly property real ziel: Math.max(0, Math.min(1, cap.anteil))
            onZielChanged: {
                gleiten = Math.abs(ziel - gezeigt) * cap.width >= 1
                gezeigt = ziel
            }
            Component.onCompleted: gezeigt = ziel
            Behavior on gezeigt { enabled: capFill.gleiten; NumberAnimation { id: capLauf; duration: win.dauer(600); easing.type: Easing.OutCubic } }
            width: cap.width * gezeigt
            height: cap.height
            visible: width > 0
            Shape {   // als Form gezeichnet : schmale Rechtecke mit Verlauf bekommen sonst eckige Enden
                anchors.fill: parent
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: "transparent"
                    fillGradient: LinearGradient {
                        x1: 0; y1: 0; x2: Math.max(1, capFill.width); y2: 0
                        GradientStop { position: 0; color: win.barTone(win.stufeA(cap.stufe)) }
                        GradientStop { position: 1; color: win.barTone(win.stufeB(cap.stufe)) }
                    }
                    PathSvg {
                        path: {
                            const h = capFill.height, r = Math.min(h, capFill.width) / 2, w = capFill.width, b = h / 2, a = " A" + r + "," + b + " 0 0 1 "
                            return "M" + r + ",0 H" + (w - r) + a + (w - r) + "," + h + " H" + r + a + r + ",0 Z"
                        }
                    }
                }
            }
        }
        MultiEffect {   // Leuchten : weicher Schein um den gefüllten Teil, über der Spur, unter der Füllung
            anchors.fill: capFill
            source: capFill
            visible: !cap.ebene && win.effekte && capFill.width > 2 && opacity > 0
            autoPaddingEnabled: false
            paddingRect: Qt.rect(24, 24, 24, 24)
            blurEnabled: true
            blur: 1.0
            blurMax: cap.height > 5 ? 24 : 14
            opacity: capLauf.running ? 0 : (win.darkTheme ? 0.75 : 0.35)
            Behavior on opacity { NumberAnimation { duration: win.dauer(260); easing.type: Easing.OutCubic } }
        }
    }
    // Balken, darunter « … frei von … » links und der Prozentwert rechts (dieselbe Stufe wie der Balken)
    component SpeicherBlock: ColumnLayout {
        id: spb
        property real anteil: 0
        property int stufe: 0
        property string text: ""
        property string frei: ""   // Teil von text, der hervorgehoben wird
        property bool gefuellt: true   // false : ausgehängt oder ohne Größe, dann nur der Text
        property bool gedaempft: false
        property int balkenHoehe: win.z(8)
        property int px: win.fBody
        property int pxWert: win.fValue
        spacing: win.z(10)
        CapacityBar {
            visible: spb.gefuellt
            Layout.fillWidth: true
            Layout.preferredHeight: spb.balkenHoehe
            anteil: spb.anteil
            stufe: spb.stufe
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: win.f(17)
            Layout.maximumHeight: win.f(17)
            spacing: 8
            QQC2.Label {
                id: spbText
                Layout.fillWidth: true
                readonly property string esc: spb.text.replace(/&/g, "&amp;").replace(/</g, "&lt;")
                textFormat: Text.StyledText
                text: spb.frei !== "" && spb.gefuellt && !spb.gedaempft
                      ? esc.replace(spb.frei, "<font color='" + win.textHell + "'><b>" + spb.frei + "</b></font>") : esc
                HoverHandler { id: spbHover }
                QQC2.ToolTip.visible: spbHover.hovered && spbText.truncated
                QQC2.ToolTip.delay: 400
                QQC2.ToolTip.text: win.tipPlain(spb.text)
                font.family: win.uiFont
                font.pixelSize: spb.px
                font.features: { "tnum": 1 }
                color: spb.gedaempft ? win.textTertiary : win.textSecondary
                elide: Text.ElideRight
            }
            QQC2.Label {
                visible: spb.gefuellt
                text: Math.round(spb.anteil * 100) + " %"
                font.family: win.uiFont
                font.pixelSize: spb.pxWert
                font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
                color: spb.stufe === 0 ? win.balkenText : (win.darkTheme ? Qt.tint(win.stufeB(spb.stufe), Qt.rgba(1, 1, 1, 0.25)) : Qt.darker(win.stufeB(spb.stufe), 1.2))
                Accessible.role: Accessible.StaticText
                Accessible.name: text + (spb.stufe > 0 ? ", " + win.trad("Almost full") : "")
                HoverHandler { id: prozentHover }
                QQC2.ToolTip.visible: prozentHover.hovered && spb.stufe > 0
                QQC2.ToolTip.delay: 300
                QQC2.ToolTip.text: win.trad("Almost full")
            }
        }
    }
    // Pfeil und Rate (Lesen / Empfangen nach unten, Schreiben / Senden nach oben)
    component RateFeld: RowLayout {
        id: rf
        property bool schreiben: false
        property string text: ""
        property bool ruhig: false
        property int px: win.fMeta
        spacing: 4
        QQC2.Label {
            text: rf.schreiben ? "\u2191" : "\u2193"
            font.family: win.uiFont
            font.pixelSize: rf.px
            font.weight: Font.Bold
            color: rf.schreiben ? win.rateWriteColor : win.rateReadColor
        }
        QQC2.Label {
            Layout.fillWidth: true
            text: rf.text
            font.family: win.uiFont
            font.pixelSize: rf.px
            font.features: { "tnum": 1 }
            color: rf.ruhig ? win.textTertiary : win.textSecondary
        }
    }
    // Lesen und Schreiben eines Laufwerks : zwei feste Felder und die Sparkline der letzten 60 s, daneben (Karte) oder
    // darunter (gestapelt, Inspector). Unter 64 KB/s tritt alles zurück. Die Texte sind string-Eigenschaften : ändert sich
    // der Wert nicht, wird nichts neu gesetzt oder gelayoutet.
    component IoLine: Item {
        id: iol
        property var daten   // Eintrag aus backend.ioStats oder undefined
        property bool gestapelt: false   // im Inspector : darunter und in dessen Schriftgröße
        readonly property int px: gestapelt ? win.fs(12) : win.fMeta
        readonly property string lesen: daten ? win.rateShort(daten.readRate) : "-"
        readonly property string schreiben: daten ? win.rateShort(daten.writeRate) : "-"
        readonly property bool liest: daten !== undefined && daten.readRate > 65536
        readonly property bool schreibt: daten !== undefined && daten.writeRate > 65536
        readonly property bool ruhig: !liest && !schreibt
        readonly property real zeilenH: win.f(16)
        readonly property real feldB: win.f(80)
        implicitHeight: gestapelt ? zeilenH + 8 + win.z(40) : zeilenH
        implicitWidth: 2 * feldB + 8 + 34
        Accessible.role: Accessible.StaticText
        Accessible.name: win.trad("Read") + " " + lesen + ", " + win.trad("Write") + " " + schreiben
        RateFeld { px: iol.px; id: feldL; width: iol.feldB; height: iol.zeilenH; text: iol.lesen; ruhig: !iol.liest }
        RateFeld { px: iol.px; x: iol.feldB + 8; width: iol.feldB; height: iol.zeilenH; schreiben: true; text: iol.schreiben; ruhig: !iol.schreibt }
        Item {
            id: kurve
            x: iol.gestapelt ? 0 : Math.max(2 * iol.feldB + 16, iol.width - win.f(150))
            y: iol.gestapelt ? iol.zeilenH + 8 : -2
            width: Math.max(0, iol.width - x)
            height: iol.gestapelt ? win.z(40) : iol.zeilenH + 4
            visible: iol.daten !== undefined && width >= 24
            readonly property real peak: iol.daten ? Math.max(262144, Math.max.apply(null, iol.daten.read.concat(iol.daten.write))) : 262144
            Spark { anchors.fill: parent; values: iol.daten ? iol.daten.write : []; maxV: kurve.peak; wurzel: true; tone: win.rateWriteColor; opacity: iol.schreibt ? 0.9 : 0.25 }
            Spark { anchors.fill: parent; values: iol.daten ? iol.daten.read : []; maxV: kurve.peak; wurzel: true; tone: win.glanzB; tone2: win.glanzA; opacity: iol.ruhig ? 0.85 : 1 }
        }
        HoverHandler { id: iolHover }
        QQC2.ToolTip.visible: iolHover.hovered && iol.daten !== undefined
        QQC2.ToolTip.delay: 300
        QQC2.ToolTip.text: iol.daten ? ("\u2193 " + win.rateText(iol.daten.readRate) + "   \u2191 " + win.rateText(iol.daten.writeRate)) : ""
    }
    // Fläche einer Laufwerks- oder Netzwerkkarte : liegt unter Hover und Auswahl (GlassHover)
    component KartenFlaeche: Item {
        id: kf
        property bool schatten: true
        anchors.fill: parent
        z: -2
        Item {   // weicher, nach unten versetzter Schlagschatten ; unter der Glasfläche ausgespart, sonst trübt er sie
            id: kfSchatten
            readonly property int luft: 40
            anchors.fill: parent
            anchors.margins: -luft
            visible: kf.schatten && win.effekte
            opacity: win.darkTheme ? 0.26 : 0.10
            layer.enabled: visible
            layer.effect: MultiEffect {
                maskEnabled: true
                maskInverted: true
                maskSource: kfLoch
                maskThresholdMin: 0.5
                maskSpreadAtMin: 1.0
            }
            Rectangle {
                id: kfQuelle
                anchors.fill: parent
                anchors.margins: kfSchatten.luft
                radius: win.rKarte
                color: "black"
                visible: false
            }
            MultiEffect {
                anchors.fill: kfQuelle
                anchors.topMargin: 10
                anchors.bottomMargin: -10
                source: kfQuelle
                autoPaddingEnabled: true
                blurEnabled: true
                blur: 1.0
                blurMax: 28
            }
        }
        Item {
            id: kfLoch
            anchors.fill: kfSchatten
            visible: false
            layer.enabled: kfSchatten.visible
            Rectangle { anchors.fill: parent; anchors.margins: kfSchatten.luft; radius: win.rKarte; color: "white" }
        }
        Rectangle {
            anchors.fill: parent
            radius: win.rKarte
            border.width: 1
            border.color: win.kartenRand
            gradient: Gradient {
                GradientStop { position: 0; color: win.kartenOben }
                GradientStop { position: 1; color: win.kartenUnten }
            }
        }
        Shape {   // Lichtkante am oberen Rand (nur dunkel : auf hellem Grund ist Weiß unsichtbar)
            anchors.fill: parent
            visible: win.darkTheme && kf.width > 2 * win.rKarte
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: Qt.rgba(1, 1, 1, 0.13)
                strokeWidth: 1
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                PathSvg {
                    readonly property real r: win.rKarte
                    path: "M" + (r * 0.29) + "," + (r * 0.29 + 0.5) + " A" + (r - 0.5) + "," + (r - 0.5) + " 0 0 1 " + r + ",0.5 H" + (kf.width - r)
                          + " A" + (r - 0.5) + "," + (r - 0.5) + " 0 0 1 " + (kf.width - r * 0.29) + "," + (r * 0.29 + 0.5)
                }
            }
        }
    }
    // ---- Seitenspalten im Finder-Stil : Material, Haarlinien, Abschnitte, Schlüssel/Wert-Raster
    // Fläche einer Seitenspalte : nur eine Luminanzstufe, außen den Fensterecken folgend, innen eine 1-px-Haarlinie zur Mitte
    component SideMaterial: Item {
        id: sm
        property bool linkeSeite: true
        anchors.fill: parent
        clip: true
        Rectangle {
            x: sm.linkeSeite ? 0 : -win.cornerR
            width: parent.width + win.cornerR
            height: parent.height
            radius: win.cornerR
            gradient: Gradient {
                GradientStop { position: 0; color: win.darkTheme ? Qt.rgba(1, 1, 1, 0.055) : Qt.rgba(1, 1, 1, 0.55) }
                GradientStop { position: 1; color: win.darkTheme ? Qt.rgba(1, 1, 1, 0.024) : Qt.rgba(1, 1, 1, 0.30) }
            }
        }
        Rectangle {
            x: sm.linkeSeite ? parent.width - win.dividerW : 0
            width: win.dividerW
            height: parent.height
            color: win.hairline
        }
    }
    component SanfteLinie: Rectangle {   // läuft an beiden Enden aus
        id: sl
        property bool senkrecht: false
        gradient: Gradient {
            orientation: sl.senkrecht ? Gradient.Vertical : Gradient.Horizontal
            GradientStop { position: 0; color: Qt.alpha(win.hairline, 0) }
            GradientStop { position: 0.2; color: Qt.tint(win.hairline, Qt.alpha(win.glanzA, 0.10)) }
            GradientStop { position: 0.8; color: Qt.tint(win.hairline, Qt.alpha(win.glanzA, 0.10)) }
            GradientStop { position: 1; color: Qt.alpha(win.hairline, 0) }
        }
    }
    component Hairline: Rectangle {
        Layout.fillWidth: true
        implicitHeight: win.sectionLineW
        color: win.hairline
    }
    // Abschnittstitel : 11 px DemiBold, zurückgenommen (wie « Favoriten » im Finder) ; Farbstufe statt opacity (≥ 4,5 : 1)
    component SectionLabel: QQC2.Label {
        font.family: win.uiFont
        font.pixelSize: win.px11
        font.weight: Font.DemiBold
        color: win.textTertiary
        elide: Text.ElideRight
    }
    // Warnschwelle : Regler mit Tabellenziffern, Live-Vorschau des Balkens und Erklärung (Einstellungen und Fenster unter der Pille)
    component WarnSchwelle: ColumnLayout {
        id: ws
        readonly property Item regler: wsRegler
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            QQC2.Slider {
                id: wsRegler
                objectName: "wsRegler"
                Layout.fillWidth: true
                from: 1
                to: 50
                stepSize: 1
                snapMode: QQC2.Slider.SnapAlways
                value: (backend && backend.warnThreshold) ? backend.warnThreshold : 20
                onMoved: backend.setWarnThreshold(Math.round(value))
                Accessible.name: win.trad("Warning threshold for free space")
                Accessible.description: Math.round(value) + " %"
            }
            QQC2.Label {
                Layout.preferredWidth: Math.round(40 * win.fontGrow)
                horizontalAlignment: Text.AlignRight
                font: win.infoFontT
                text: Math.round(wsRegler.value) + " %"
            }
        }
        RowLayout {   // Vorschau : so sieht eine Karte genau an der Schwelle aus
            id: wsVorschau
            readonly property int belegt: 100 - Math.round(wsRegler.value)
            Layout.fillWidth: true
            spacing: 8
            Accessible.role: Accessible.StaticText
            Accessible.name: win.trad("Preview") + ": " + belegt + " %"
            CapacityBar {
                ebene: true
                Layout.preferredWidth: Math.round(160 * win.fontGrow)
                Layout.preferredHeight: 6
                Layout.alignment: Qt.AlignVCenter
                anteil: wsVorschau.belegt / 100
                stufe: 1
            }
            QQC2.Label {
                text: wsVorschau.belegt + " %"
                font.family: win.uiFont
                font.features: { "tnum": 1 }
                font.pixelSize: win.px13
                font.weight: Font.DemiBold
                color: win.darkTheme ? Qt.tint(win.stufeB(1), Qt.rgba(1, 1, 1, 0.25)) : Qt.darker(win.stufeB(1), 1.2)
            }
            Item { Layout.fillWidth: true }
        }
        QQC2.Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font: win.kvLabelFont
            color: win.textSecondary
            text: win.trad("Orange bar from this much free space or less, red shortly before the drive is full.")
        }
    }
    component InspTitel: QQC2.Label {
        font.family: win.uiFont
        font.pixelSize: win.fs(14)
        font.weight: Font.DemiBold
        color: Kirigami.Theme.textColor
        elide: Text.ElideRight
    }
    // Zeile im Inspector-Raster : Label rechtsbündig in fester Spalte (gedämpft), Wert linksbündig daneben (Tabellenziffern) ;
    // fester 20-px-Takt (4-px-Raster), die Spalten darüber ohne zusätzlichen Abstand
    // Listenmodell, das seine Delegates behält : ein Array als Modell baut bei jeder neuen Messung alle Zeilen bzw. Karten neu
    // (Hover weg, offenes Menü zu, Ruckler). Hier ist das Modell die Liste der Kennungen und wechselt nur, wenn Einträge dazukommen,
    // wegfallen oder die Reihenfolge ändern ; sonst ändern sich nur die Daten, die die Delegates über daten[index] lesen.
    component StabilesModell: QtObject {
        id: sm
        property var quelle: []
        property string felder: "k"   // Felder, die einen Eintrag eindeutig machen, durch Komma getrennt
        property var daten: []
        property var kennungen: []
        signal vorUmbau()
        onQuelleChanged: {
            const f = sm.felder.split(",")
            const q = sm.quelle || []
            const neu = []
            for (let i = 0; i < q.length; i++) {
                let k = ""
                for (let j = 0; j < f.length; j++)
                    k += "|" + q[i][f[j]]
                neu.push(k)
            }
            let gleich = neu.length === sm.kennungen.length
            for (let i = 0; gleich && i < neu.length; i++)
                gleich = neu[i] === sm.kennungen[i]
            if (gleich) {
                sm.daten = q
                return
            }
            sm.vorUmbau()
            sm.kennungen = []   // erst die alten Delegates weg : keiner zeigt kurz die Daten eines anderen Eintrags
            sm.daten = q
            sm.kennungen = neu
        }
    }
    component KvRow: RowLayout {
        id: kvr
        property string k: ""
        property string v: ""
        property int zeilen: 1   // 2 : der Wert darf umbrechen (Systemübersicht), sonst wird er in der Mitte gekürzt
        property int labelW: win.inspLabelW
        property color tone: win.textHell
        Layout.fillWidth: true
        Layout.minimumHeight: win.zs(28)
        spacing: 8
        Accessible.role: Accessible.StaticText
        Accessible.name: kvr.k + ": " + kvr.v
        QQC2.Label {   // lange Bezeichnungen (andere Sprachen) brechen um, statt gekürzt zu werden
            textFormat: Text.PlainText
            text: kvr.k
            font: win.inspLabelFont
            color: win.textSecondary
            Layout.preferredWidth: kvr.labelW
            Layout.maximumWidth: kvr.labelW
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: win.zs(5)
            Layout.bottomMargin: win.zs(5)
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }
        QQC2.Label {
            id: kvrVal
            textFormat: Text.PlainText
            text: kvr.v
            font: win.inspFont
            color: kvr.tone
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: win.zs(5)
            Layout.bottomMargin: win.zs(5)
            wrapMode: kvr.zeilen > 1 ? Text.Wrap : Text.NoWrap
            maximumLineCount: kvr.zeilen
            elide: kvr.zeilen > 1 ? Text.ElideRight : Text.ElideMiddle
            HoverHandler { id: kvrHover }
            QQC2.ToolTip.visible: kvrHover.hovered && kvrVal.truncated
            QQC2.ToolTip.delay: 400
            QQC2.ToolTip.text: win.tipPlain(kvr.v)
        }
    }
    // kompakte Status-Plakette : Kapsel in entsättigter Systemfarbe, ohne Kontur ; im Hellen dunklere Schrift (≥ 4,5 : 1)
    // Glas-Pille : Plaketten der Hardware-Karten (Sockel, Slot, Sitzung …) ; Akzent wie die Trefferzahl der Kategorien
    component GlassPill: Rectangle {
        id: gp
        property string text: ""
        property bool akzent: false
        visible: text !== ""
        radius: height / 2
        implicitHeight: Math.round(20 * win.fontGrow)
        implicitWidth: gpText.implicitWidth + 16
        color: akzent ? Qt.alpha(Kirigami.Theme.highlightColor, 0.16) : Qt.alpha(Kirigami.Theme.textColor, 0.07)
        border.width: 1
        border.color: akzent ? Qt.alpha(Kirigami.Theme.highlightColor, 0.34) : win.hairline
        Accessible.role: Accessible.StaticText
        Accessible.name: gp.text
        QQC2.Label {
            id: gpText
            anchors.centerIn: parent
            text: gp.text
            font.family: win.uiFont
            font.pixelSize: win.px11
            font.weight: Font.DemiBold
            font.features: { "tnum": 1 }
            color: gp.akzent ? win.accentInk : win.textSecondary
        }
    }
    component StatusBadge: Rectangle {
        id: sbd
        property string text: ""
        property color tone: win.sysGreen
        visible: text !== ""
        radius: height / 2
        implicitHeight: Math.round(20 * win.fontGrow)
        implicitWidth: sbdText.implicitWidth + 16
        color: win.badgeFill(tone)
        Accessible.role: Accessible.StaticText
        Accessible.name: sbd.text
        QQC2.Label {
            id: sbdText
            anchors.centerIn: parent
            text: sbd.text
            font.family: win.uiFont
            font.pixelSize: win.px11
            font.weight: Font.DemiBold
            font.features: { "tnum": 1 }
            color: win.badgeText(sbd.tone)
        }
    }
    // Auslastung im Inspector (Modus A) : Name links, Wert rechts (ohne Symbole), darunter die Sparkline über die volle Breite
    component LiveRow: Item {
        id: lr
        property int idx: 0
        readonly property var paar: idx >= 2 ? win.liveRaten(idx) : ["", ""]
        Layout.fillWidth: true
        implicitHeight: win.zs(80)
        Accessible.role: Accessible.StaticText
        Accessible.name: win.liveTitle(idx) + ": " + win.liveText(idx)
        KartenFlaeche {}
        Spark {
            anchors.fill: parent
            anchors.topMargin: win.zs(34)
            anchors.leftMargin: 2
            anchors.rightMargin: 2
            anchors.bottomMargin: 1
            boden: win.zs(7)
            messzeit: win.histZeit
            values: win.liveHist(lr.idx)
            maxV: win.liveMax(lr.idx)
            tone: win.liveTone(lr.idx)
            tone2: win.liveTone2(lr.idx)
            wurzel: lr.idx >= 2
            // Ohne Eckenmaske (sie kostete je Takt ein zweites Bild) : seitlich 1 px Luft zum Rand, unten läuft die Fläche ganz aus
            fuss: 0
        }
        RowLayout {
            x: win.zs(14)
            y: win.zs(11)
            width: parent.width - 2 * x
            spacing: 8
            ElideLabel { text: win.liveTitle(lr.idx); font: win.inspLabelFont; color: win.textSecondary; elide: Text.ElideRight; Layout.fillWidth: true }
            QQC2.Label {
                visible: lr.idx < 2
                text: win.liveText(lr.idx)
                font.family: win.uiFont; font.pixelSize: win.fs(12); font.weight: Font.DemiBold; font.features: { "tnum": 1 }
            }
            RateFeld { px: win.fs(12); visible: lr.idx >= 2; text: lr.paar[0]; Layout.fillWidth: false }
            RateFeld { px: win.fs(12); visible: lr.idx >= 2; schreiben: true; text: lr.paar[1]; Layout.fillWidth: false }
        }
    }
    // Kleiner Stift neben dem Namen : erscheint, sobald die Maus über dem Kopfbereich steht ; Klick öffnet « Umbenennen »
    component EditPencil: Item {
        id: ep
        property bool shown: false
        property bool withTip: true
        signal clicked()
        implicitWidth: 20
        implicitHeight: 20
        opacity: pencilMouse.containsMouse ? 1.0 : (shown ? 0.6 : 0.0)
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
        Shape {
            anchors.centerIn: parent
            width: 16
            height: 16
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: Kirigami.Theme.textColor
                strokeWidth: 1.2
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathSvg { path: "M2.5,13.5 L3.3,10.2 L11,2.5 L13.5,5 L5.8,12.7 Z M9.5,4 L12,6.5" }
            }
        }
        MouseArea {
            id: pencilMouse
            anchors.fill: parent
            anchors.margins: -4
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: ep.clicked()
        }
        QQC2.ToolTip.visible: ep.withTip && pencilMouse.containsMouse
        QQC2.ToolTip.delay: 400
        QQC2.ToolTip.text: win.trad("Customize the application name (e.g. This PC, CyberDeck)")
    }
    // Ampel-Knopf im Titelbalken (Minimieren gelb, Maximieren grün, Schließen rot) : beim Überfahren erscheint das Symbol
    // Tastaturfokus wie macOS : 3-px-Ring außen in der Akzentfarbe (mindestens 3 : 1 zum Grund), konzentrisch zum Element (Radius innen + 3)
    component FocusRing: Rectangle {
        property bool shown: false
        property real innerRadius: win.rControl
        anchors.fill: parent
        anchors.margins: -3
        radius: innerRadius + 3
        color: "transparent"
        border.width: 3
        border.color: win.fokusFarbe
        opacity: shown ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
    }
    component WinBtn: Rectangle {
        id: wbtn
        property string glyph: "close"   // min | max | restore | close
        property color tone: "#ff5f57"
        // plasma (Issue #5) : wie Breeze – Symbol in Textfarbe, runde Fläche erst beim Überfahren, Schließen rot mit weißem Symbol
        property bool plasma: false
        readonly property bool aktiv: wbMouse.containsMouse || wbtn.activeFocus
        signal clicked()
        implicitWidth: plasma ? Math.round(24 * win.fontGrow) : 16
        implicitHeight: implicitWidth
        radius: width / 2
        color: !plasma ? tone
               : (glyph === "close" && (aktiv || wbMouse.pressed)) ? (wbMouse.pressed ? Qt.darker("#da4453", 1.15) : "#da4453")
               : wbMouse.pressed ? Qt.alpha(Kirigami.Theme.textColor, 0.22)
               : aktiv ? Qt.alpha(Kirigami.Theme.textColor, 0.13) : "transparent"
        Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
        opacity: !plasma && wbMouse.pressed ? 0.75 : 1.0
        border.width: plasma ? 0 : 1
        border.color: Qt.rgba(0, 0, 0, 0.18)
        FocusRing { shown: wbtn.activeFocus; innerRadius: wbtn.radius }
        // Per Tastatur erreichbar (Tab, Enter, Leertaste) und für Screenreader als Knopf benannt
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        // je ein trad-Literal : die Übersetzungstabelle sammelt nur trad("…") mit direktem Text
        Accessible.name: wbtn.glyph === "min" ? win.trad("Minimize") : (wbtn.glyph === "max" ? win.trad("Maximize")
                         : (wbtn.glyph === "restore" ? win.trad("Restore") : win.trad("Close")))
        Accessible.onPressAction: wbtn.clicked()
        // Tab/Umschalt+Tab wandern zwischen den drei Knöpfen ; am Ende (oder mit Esc) zurück zur Tastatursteuerung des Hauptbereichs
        property Item nextBtn: null
        property Item prevBtn: null
        Keys.onTabPressed: wbtn.nextBtn ? wbtn.nextBtn.forceActiveFocus() : win.leaveWinButtons(true)
        Keys.onBacktabPressed: wbtn.prevBtn ? wbtn.prevBtn.forceActiveFocus() : win.leaveWinButtons(false)
        Keys.onEscapePressed: win.leaveWinButtons(true)
        Keys.onReturnPressed: wbtn.clicked()
        Keys.onEnterPressed: wbtn.clicked()
        Keys.onSpacePressed: wbtn.clicked()
        Shape {
            anchors.centerIn: parent
            width: 16
            height: 16
            visible: wbtn.plasma || wbMouse.containsMouse
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: !wbtn.plasma ? Qt.rgba(0, 0, 0, 0.55)
                             : (wbtn.glyph === "close" && (wbtn.aktiv || wbMouse.pressed)) ? "#ffffff" : Kirigami.Theme.textColor
                strokeWidth: wbtn.plasma ? 1.5 : 1.4
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                // Ampel : Strich, Quadrat, Plus, Kreuz ; Plasma wie Breeze : Pfeil nach unten, nach oben, Raute, Kreuz
                PathSvg {
                    path: wbtn.plasma
                          ? (wbtn.glyph === "min" ? "M4.5,6.5 L8,10 L11.5,6.5"
                             : wbtn.glyph === "max" ? "M4.5,10 L8,6.5 L11.5,10"
                             : wbtn.glyph === "restore" ? "M8,4.5 L11.5,8 L8,11.5 L4.5,8 Z"
                             : "M4.75,4.75 L11.25,11.25 M11.25,4.75 L4.75,11.25")
                          : (wbtn.glyph === "min" ? "M5,8 H11"
                             : wbtn.glyph === "max" ? "M5.5,5.5 H10.5 V10.5 H5.5 Z"
                             : wbtn.glyph === "restore" ? "M5,8 H11 M8,5 V11"
                             : "M5.5,5.5 L10.5,10.5 M10.5,5.5 L5.5,10.5")
                }
            }
        }
        MouseArea {
            id: wbMouse
            anchors.fill: parent
            anchors.margins: wbtn.plasma ? 0 : -4   // Trefferfläche 24 × 24 px ; bei der Ampel bleibt der sichtbare Punkt 16 px
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: wbtn.clicked()
        }
    }
    // Kontextmenü erst beim ersten Öffnen aufbauen : spart beim Start und bei jedem Listenumbau Hunderte Elemente
    component LazyMenu: Loader {
        active: false
        visible: false
        function openMenu(props, an) {   // an : Element, an dem das Menü per Tastatur aufgeht (sonst am Mauszeiger)
            active = true
            if (!item)
                return
            if (props)
                for (let k in props)
                    item[k] = props[k]
            // eigene Anweisung mit Variable : eine Zeile, die mit « ( » beginnt, hängt JavaScript an die vorige an (ASI)
            const menu = item as QQC2.Menu
            if (an) {
                menu.popup(an, Math.round(Math.min(an.width / 2, 120)), Math.round(an.height / 2))
                menu.currentIndex = 0
            } else {
                menu.popup()
            }
        }
    }
    // Griff am Fensterrand : startet das Ändern der Größe über den Compositor (geht unter Wayland und X11)
    component EdgeGrip: MouseArea {
        property int edges: 0
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        onPressed: win.startSystemResize(edges)
    }
    // Trennlinie zum Ziehen : Seitenleiste bzw. Inspector breiter oder schmaler ; Doppelklick = Standardbreite.
    // Der Griff liegt auf der Haarlinie und ragt in die Mitte (Seitenleiste) bzw. in den Inspector : dort liegt keine
    // Bildlaufleiste darunter. Gerechnet wird in Fensterkoordinaten, weil der Griff beim Ziehen mitwandert.
    component PaneSplitter: MouseArea {
        id: ps
        property bool links: true      // true : rechte Kante der Seitenleiste ; false : linke Kante des Inspectors
        property real breite: 0        // aktuelle Breite der Spalte
        property real grip: 8
        property real linie: 2
        property color akzent: "transparent"
        property int dauer: 150
        signal ziehen(real neu)        // gewünschte Breite während des Ziehens
        signal fertig()                // losgelassen : speichern
        signal zuruecksetzen()         // Doppelklick : Standardbreite
        property real startX: 0
        property real startW: 0
        width: grip
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        z: 50
        hoverEnabled: true
        preventStealing: true
        acceptedButtons: Qt.LeftButton
        cursorShape: Qt.SplitHCursor
        Accessible.role: Accessible.Splitter
        onPressed: (m) => {
            startX = mapToItem(null, m.x, 0).x
            startW = breite
        }
        onPositionChanged: (m) => {
            if (pressed)
                ziehen(startW + (links ? 1 : -1) * (mapToItem(null, m.x, 0).x - startX))
        }
        onReleased: fertig()
        onCanceled: fertig()
        onDoubleClicked: zuruecksetzen()
        Rectangle {   // Rückmeldung : die Haarlinie im Akzent, solange der Zeiger darauf ist oder gezogen wird
            width: ps.linie
            height: parent.height
            color: ps.akzent
            opacity: ps.pressed ? 0.9 : (ps.containsMouse ? 0.55 : 0)
            Behavior on opacity { NumberAnimation { duration: win.dauer(ps.dauer); easing.type: Easing.OutCubic } }
        }
    }

    LazyMenu {
        id: nameMenuL
        sourceComponent: QQC2.Menu {
            QQC2.MenuItem {
                text: win.trad("Rename…")
                icon.name: "edit-rename"
                onTriggered: renameDialog.open()
            }
            QQC2.MenuItem {
                text: win.trad("Reset name")
                icon.name: "edit-undo"
                enabled: win.customName !== ""
                onTriggered: backend.setCustomName("")
            }
        }
    }
    QQC2.Dialog {
        id: renameDialog
        modal: true
        anchors.centerIn: QQC2.Overlay.overlay
        title: win.trad("Rename DriveDeck")
        width: 440
        standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel | QQC2.Dialog.Reset
        onAboutToShow: {
            nameField.text = win.customName
            nameField.forceActiveFocus()
            nameField.selectAll()
        }
        onAccepted: backend.setCustomName(nameField.text)
        onReset: {
            backend.setCustomName("")
            renameDialog.close()
        }
        contentItem: ColumnLayout {
            spacing: Kirigami.Units.largeSpacing
            QQC2.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                opacity: 0.75
                text: win.trad("Name shown in the title bar and as the heading of the drive list. Leave empty for the default names.")
            }
            QQC2.TextField {
                id: nameField
                Layout.fillWidth: true
                maximumLength: 40
                placeholderText: win.trad("This PC")
                onAccepted: { renameDialog.accept() }
            }
        }
    }

    // Sektionskopf des Hauptbereichs : Überschrift in normaler Schreibweise (fSection) und Anzahl als Nebentext. Der Chevron
    // steht links im Seitenrand und zeigt sich nur beim Überfahren, mit Tastaturfokus oder eingeklappt (sein Platz bleibt frei).
    // Knopf mit Hover-Fläche, Tastaturfokus (Tab-Kette der Sektionsköpfe, Leertaste/Eingabe klappen) und Screenreader-Namen.
    component SectionHeader: Item {
        id: sh
        property string fmt: ""
        property int count: 0
        property bool collapsed: false
        signal toggled()
        readonly property string titel: fmt.replace(" ({n})", "").replace("({n})", "").replace("（{n}）", "")
        readonly property Item knopf: shKnopf
        implicitHeight: win.z(28)
        Item {
            id: shKnopf
            objectName: "sectionHeader"
            x: -20   // 4 px Luft + 12 px Chevron + 4 px : der Titel fluchtet mit dem Inhalt darunter
            width: shRow.implicitWidth + 8
            height: parent.height
            Accessible.role: Accessible.Button
            Accessible.name: sh.titel + ", " + sh.count
            Accessible.onPressAction: sh.toggled()
            Keys.onSpacePressed: sh.toggled()
            Keys.onReturnPressed: sh.toggled()
            Keys.onEnterPressed: sh.toggled()
            Keys.onTabPressed: win.sectionMove(sh, 1)
            Keys.onBacktabPressed: win.sectionMove(sh, -1)
            Keys.onEscapePressed: { keyHandler.forceActiveFocus(); win.enterMain() }
            Rectangle {
                anchors.fill: parent
                radius: win.rControl
                color: win.hoverFill
                opacity: shHover.hovered ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
            }
            FocusRing { shown: shKnopf.activeFocus; innerRadius: win.rControl }
            RowLayout {
                id: shRow
                x: 4
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Kirigami.Icon {   // Chevron : zeigt nach rechts (eingeklappt) und dreht sich beim Aufklappen um 90° nach unten
                    source: "arrow-right"
                    Layout.preferredWidth: 12
                    Layout.preferredHeight: 12
                    Layout.alignment: Qt.AlignVCenter
                    color: win.textSecondary
                    opacity: (shHover.hovered || shKnopf.activeFocus || sh.collapsed) ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                    rotation: sh.collapsed ? 0 : 90
                    Behavior on rotation { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                }
                QQC2.Label {
                    id: shTitel
                    text: sh.titel
                    font.family: win.uiFont
                    font.pixelSize: win.fSection
                    font.weight: Font.DemiBold
                    color: win.textHell
                    Layout.alignment: Qt.AlignVCenter
                }
                Rectangle {
                    implicitWidth: Math.max(height, shZahl.implicitWidth + win.z(18))
                    implicitHeight: win.f(18)
                    radius: height / 2
                    color: Qt.alpha(win.glanzA, 0.18)
                    Layout.leftMargin: 6
                    Layout.alignment: Qt.AlignVCenter
                    QQC2.Label {
                        id: shZahl
                        anchors.centerIn: parent
                        text: sh.count
                        font.family: win.uiFont
                        font.pixelSize: win.f(11)
                        font.weight: Font.DemiBold
                        font.features: { "tnum": 1 }
                        color: win.glanzText
                    }
                }
            }
            HoverHandler { id: shHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: sh.toggled() }
        }
    }

    property bool foldersCollapsed: sectInit.folders.collapsed
    property bool disksCollapsed: sectInit.disks.collapsed
    property bool netCollapsed: sectInit.net.collapsed
    property bool printersCollapsed: sectInit.printers.collapsed
    property bool foldersShown: sectInit.folders.shown
    property bool disksShown: sectInit.disks.shown
    property bool netShown: sectInit.net.shown
    property bool printersShown: sectInit.printers.shown
    property bool quickCollapsed: sectInit.quick.collapsed   // schnellzugriff : linke Leiste mit angehefteten Ordnern
    property bool quickShown: sectInit.quick.shown
    function saveSections() {
        backend.saveSections(JSON.stringify({
            folders: { collapsed: foldersCollapsed, shown: foldersShown },
            disks: { collapsed: disksCollapsed, shown: disksShown },
            net: { collapsed: netCollapsed, shown: netShown },
            printers: { collapsed: printersCollapsed, shown: printersShown },
            quick: { collapsed: quickCollapsed, shown: quickShown } }))
    }
    onFoldersCollapsedChanged: saveSections()
    onDisksCollapsedChanged: saveSections()
    onNetCollapsedChanged: saveSections()
    onPrintersCollapsedChanged: saveSections()
    onFoldersShownChanged: saveSections()
    onDisksShownChanged: saveSections()
    onNetShownChanged: saveSections()
    onPrintersShownChanged: saveSections()
    onQuickCollapsedChanged: saveSections()
    onQuickShownChanged: saveSections()
    // Nom d'une rubrique sans son compteur « ({n}) » (cases à cocher du groupe « Afficher »)
    function sectName(s) {
        return s.replace("({n})", "").replace("（{n}）", "").trim()
    }
    // seuilAlerte : au-delà de cette occupation (fraction du disque), les jauges passent au rouge et la carte affiche « ⚠ »
    // einstellbar (Ribbon « Anzeigen », 1 bis 50 % frei, Standard 20 %) ; alertFrac bleibt der Anteil des BELEGTEN Platzes
    readonly property real alertFrac: 1 - ((backend && backend.warnThreshold) ? backend.warnThreshold : 20) / 100
    // einfachKlick : Öffnen mit einem Klick, wenn der Desktop es so eingestellt hat ; sonst Doppelklick wie bisher
    readonly property bool singleClick: (backend && backend.singleClick) === true
    onActiveChanged: if (active && backend && backend.refreshClickMode) backend.refreshClickMode()
    property double lastActivation: 0
    // Schriftgrösse des Ribbons : die Zeilenhöhe der kleinen Schrift bestimmt Höhe der Schaltflächen und des Ribbons
    TextMetrics { id: lineMetrics; font: win.badgeFont; text: "Ag" }
    readonly property real lineH: lineMetrics.height
    // fontGrow : 1 bei der Standardschrift (Zeilenhöhe 14,4 px), grösser bei grösserer Schrift ; Ribbon und Schaltflächen wachsen mit
    readonly property real fontGrow: Math.max(1.0, lineH / 14.4)
    // Inspector rechts : ab 1280 px Fensterbreite ; dann wandern Systeminfo und Telemetrie aus dem Ribbon dorthin
    readonly property bool wideLayout: width >= 1280
    property bool inspectorWanted: true   // Strg+I bzw. der Knopf rechts im Ribbon blendet den Inspector aus und ein
    readonly property bool inspectorShown: wideLayout && inspectorWanted
    // Listen des Hauptbereichs (eine Stelle für Ordner, Laufwerke, Netzwerkorte und Geräte)
    readonly property var fFolders: foldersModel
    readonly property var fDisks: (backend && backend.disks) ? backend.disks : []
    readonly property var fNets: (backend && backend.networks) ? backend.networks : []
    readonly property var fPrinters: (backend && backend.printers) ? backend.printers : []
    StabilesModell { id: disksModell; quelle: win.fDisks; felder: "mountpoint,device" }
    StabilesModell { id: netsModell; quelle: win.fNets; felder: "mountpoint" }
    StabilesModell { id: printersModell; quelle: win.fPrinters; felder: "key,kind" }
    // Live-Werte : jeder Zugriff auf backend.… wandelt das ganze Python-Dict um (ioStats : 120 Zahlen je Laufwerk). Deshalb
    // einmal je Messung hier, alle Bindungen lesen diese Kopie
    readonly property var ioNow: (backend && backend.ioStats) ? backend.ioStats : ({})
    readonly property bool ioDa: Object.keys(ioNow).length > 0   // ohne NumPy gibt es gar keine Werte : dann keine Ratenzeile
    readonly property var statsNow: (backend && backend.sysStats) ? backend.sysStats : ({})
    readonly property var tempsNow: (backend && backend.temps) ? backend.temps : ({})
    readonly property var pinsNow: (backend && backend.pins) ? backend.pins : []
    // Verstellbare Seitenspalten : an der Trennlinie ziehen, Doppelklick = Standardbreite (gespeichert in settings.json).
    // Standard und Grenzen wachsen mit der Schrift ; die Mitte behält immer middleMin. Ein schmales Fenster verkleinert nur
    // eine gespeicherte Übergröße, nie unter die Standardbreite (so verhält sich ohne eigene Breite alles wie bisher).
    readonly property real sideDefault: fs(268)   // 248 : « Lokaler Datenträger » und die Größe passen auch mit 13-px-Schrift und 18-px-Symbol
    readonly property real sideMin: Math.round(200 * fontGrow)
    readonly property real sideMax: Math.round(440 * fontGrow)
    readonly property real inspDefault: fs(300)
    readonly property real inspMin: Math.round(260 * fontGrow)
    readonly property real inspMax: Math.round(480 * fontGrow)
    readonly property real middleMin: Math.round(560 * fontGrow)
    property real sideDragW: -1   // während des Ziehens die gewünschte Breite ; -1 = gespeicherter Wert
    property real inspDragW: -1
    readonly property var paneSaved: backend ? [backend.sidebarWidth, backend.inspectorWidth] : [0, 0]   // gespeichert, 0 = Standard
    readonly property real sidePref: sideDragW >= 0 ? sideDragW : (paneSaved[0] > 0 ? paneSaved[0] : sideDefault)
    readonly property real inspPref: inspDragW >= 0 ? inspDragW : (paneSaved[1] > 0 ? paneSaved[1] : inspDefault)
    // Ziehen beendet : die wirkliche (begrenzte) Breite speichern ; nah am Standard wieder « Standard » (wächst mit der Schrift)
    function paneSave(links, zuruecksetzen) {
        const w = links ? sideWidth : inspectorW
        const wert = zuruecksetzen || Math.abs(w - (links ? sideDefault : inspDefault)) <= 4 ? 0 : Math.round(w)
        if (links)
            backend.setSidebarWidth(wert)
        else
            backend.setInspectorWidth(wert)
        sideDragW = -1
        inspDragW = -1
    }
    function clampW(v, lo, hi) { return Math.round(Math.max(lo, Math.min(hi, v))) }
    // die Seitenleiste rechnet mit dem gewünschten Inspector, der Inspector mit der wirklichen Seitenleiste : keine Bindungsschleife
    readonly property real sideWidth: clampW(sidePref, sideMin, Math.min(sideMax, Math.max(sideDefault,
                                             width - middleMin - (inspectorShown ? clampW(inspPref, inspMin, inspMax) : 0))))
    readonly property real inspectorW: clampW(inspPref, inspMin, Math.min(inspMax, Math.max(inspDefault,
                                              width - middleMin - (quickShown ? sideWidth : 0))))
    // Seitenspalten (Finder-Stil) : eine Luminanzstufe, 1-px-Haarlinien, feste Schriftgrößen in Pixeln
    readonly property color sideTint: darkTheme ? Qt.rgba(1, 1, 1, 0.045) : Qt.rgba(0, 0, 0, 0.03)
    // Trennlinien : halbtransparente, leicht kühle Glas-Tönung statt eines neutralen Strichs
    readonly property color hairline: darkTheme ? Qt.rgba(0.80, 0.86, 0.96, 0.12) : Qt.rgba(0.10, 0.14, 0.22, 0.11)
    // Akzent als Schrift auf Glas (Plaketten, Versions-Kacheln) : mit Weiß bzw. Schwarz gemischt, damit sie lesbar bleibt
    readonly property color accentInk: Qt.tint(Kirigami.Theme.highlightColor, darkTheme ? Qt.rgba(1, 1, 1, 0.6) : Qt.rgba(0, 0, 0, 0.5))
    readonly property real dividerW: 1      // Spaltentrenner und Kopflinien
    readonly property real sectionLineW: 1   // innere Abschnittslinien (Inspector, Einstellungen, Ribbon-Gruppen)
    // Flächen : Grund (hell eine Spur unter der View-Farbe, damit sich Karten abheben) und Kartenfläche, beides aus dem Schema
    readonly property color groundColor: darkTheme ? viewProbe.bg : Qt.tint(viewProbe.bg, Qt.rgba(0, 0, 0, 0.03))
    readonly property color cardFill: darkTheme ? Qt.rgba(1, 1, 1, 0.05) : viewProbe.bg
    // Zweiter Ton zum Akzent (Violett und Blau laufen nach Cyan) und die Lichter im Hintergrund, alles aus der Akzentfarbe
    // eigenes Farbthema (Einstellungen) : dessen zwei Töne statt der abgeleiteten
    readonly property var themenToene: (backend && backend.themeTones) ? backend.themeTones : []
    readonly property bool eigenesThema: themenToene.length === 2
    readonly property real tonA: eigenesThema ? Qt.color(themenToene[0]).hslHue : themeProbe.accent.hslSaturation < 0.08 ? 0.62 : themeProbe.accent.hslHue
    readonly property real tonB: eigenesThema ? Qt.color(themenToene[1]).hslHue : tonA > 0.58 && tonA < 0.86 ? 0.54 : (tonA - 0.07 + 1) % 1
    readonly property color glanzA: eigenesThema ? Qt.color(themenToene[0]) : darkTheme ? Qt.hsla(tonA, 1.0, 0.70, 1) : Qt.hsla(tonA, 0.62, 0.52, 1)
    readonly property color glanzB: eigenesThema ? Qt.color(themenToene[1]) : darkTheme ? Qt.hsla(tonB, 0.85, 0.62, 1) : Qt.hsla(tonB, 0.80, 0.42, 1)
    // Akzent als Schrift : so weit Richtung Schwarz bzw. Weiß gemischt, bis er auch auf Pille und Auswahl 4,8 : 1 erreicht
    readonly property color glanzText: satt(Qt.tint(glanzA, darkTheme ? Qt.rgba(1, 1, 1, 0.42) : Qt.rgba(0, 0, 0, 0.30)), 4.8)
    function satt(c, ziel) {
        const grund = Qt.tint(Qt.tint(groundColor, kartenOben), Qt.alpha(glanzA, darkTheme ? 0.26 : 0.22)), lg = leuchte(grund.r, grund.g, grund.b), e = darkTheme ? 1 : 0
        for (let i = 0; i <= 20; i++) {
            const t = i / 20, r = c.r + (e - c.r) * t, g = c.g + (e - c.g) * t, b = c.b + (e - c.b) * t
            if (kontrast(leuchte(r, g, b), lg) >= ziel)
                return Qt.rgba(r, g, b, 1)
        }
        return Qt.rgba(e, e, e, 1)
    }
    // Füllstand im Normalbereich : bei rotem, orangem oder gelbem Akzent Blau-Cyan, sonst sähe er wie eine Warnung aus
    readonly property bool warmerAkzent: tonA < 0.19 || tonA > 0.94
    readonly property color balkenA: warmerAkzent ? (darkTheme ? Qt.hsla(0.60, 1.0, 0.70, 1) : Qt.hsla(0.60, 0.62, 0.52, 1)) : glanzA
    readonly property color balkenB: warmerAkzent ? (darkTheme ? Qt.hsla(0.53, 0.85, 0.62, 1) : Qt.hsla(0.53, 0.80, 0.42, 1)) : glanzB
    readonly property color balkenText: warmerAkzent ? satt(Qt.tint(balkenA, darkTheme ? Qt.rgba(1, 1, 1, 0.42) : Qt.rgba(0, 0, 0, 0.30)), 4.8) : glanzText
    function stufeA(st) { return st === 0 ? balkenA : (st === 1 ? (darkTheme ? Qt.color("#ffbf5e") : Qt.color("#d98613")) : (darkTheme ? Qt.color("#ff9a5a") : Qt.color("#e0701f"))) }
    function stufeB(st) { return st === 0 ? balkenB : (st === 1 ? (darkTheme ? Qt.color("#ff8f52") : Qt.color("#c9560c")) : (darkTheme ? Qt.color("#ff5f7a") : Qt.color("#cc2347"))) }
    readonly property color textHell: darkTheme ? Qt.tint(Kirigami.Theme.textColor, Qt.rgba(1, 1, 1, 0.45)) : Kirigami.Theme.textColor   // Namen und Werte
    readonly property color kartenOben: darkTheme ? Qt.rgba(1, 1, 1, 0.080) : Qt.rgba(1, 1, 1, 0.96)
    readonly property color kartenUnten: darkTheme ? Qt.rgba(1, 1, 1, 0.032) : Qt.rgba(1, 1, 1, 0.74)
    readonly property color kartenRand: darkTheme ? Qt.rgba(1, 1, 1, 0.050) : Qt.rgba(0.10, 0.14, 0.22, 0.10)
    // Durchgehend bewegte Anzeigen nur im aktiven Fenster : im Hintergrund springen die Kurven je Messwert und sparen Strom
    readonly property bool fliessend: win.active && win.fensterAktiv && effekte && bewegung
    // Gemeinsamer Takt der Kurven, 30-mal je Sekunde mit der gemessenen Zeit : sie wandern nur wenige Pixel je Sekunde, jeder
    // Schritt bleibt unter einem Pixel. Mit jedem Bild eines 164-Hz-Monitors kostete dasselbe die fünffache GPU-Last
    signal bild(real dt)
    Timer {
        property double vorher: 0
        interval: 33
        repeat: true
        running: win.fliessend && (win.inspectorShown || (backend && backend.driveIo))
        onRunningChanged: vorher = 0
        onTriggered: {
            const jetzt = Date.now()
            if (vorher > 0)
                win.bild(Math.max(0, Math.min(0.1, (jetzt - vorher) / 1000)))
            vorher = jetzt
        }
    }
    readonly property bool effekte: GraphicsInfo.api !== GraphicsInfo.Software   // Shader-Effekte brauchen ein Grafik-Backend
    // Textstufen als Farbe statt opacity : gemessen ≥ 4,5 : 1 auf Breeze Hell/Dunkel und dunklen Schemata (WCAG AA, auch 11 px)
    readonly property color textSecondary: textStufe(0.78)   // Werte, Untertitel, Größen
    readonly property color textTertiary: textStufe(0.70)    // Abschnittsköpfe, Hinweise (≥ 4,5 : 1 auf Breeze Hell und Dunkel)
    // Ungünstigster Grund für Text : eine Karte bzw. Zeile mit Auswahlfläche
    readonly property color grundKarte: Qt.tint(groundColor, kartenOben)
    readonly property color grundWahl: Qt.tint(grundKarte, selFill(true))
    // so zurückhaltend wie gewünscht, aber auch auf der Auswahl lesbar : mitteldunkle Schemata (Nord) bekommen mehr Deckkraft
    function textStufe(deckkraft) {
        const t = Kirigami.Theme.textColor, g = grundWahl, lg = leuchte(g.r, g.g, g.b)
        for (let a = deckkraft; a < 1; a += 0.04)
            if (kontrast(leuchte(a * t.r + (1 - a) * g.r, a * t.g + (1 - a) * g.g, a * t.b + (1 - a) * g.b), lg) >= 4.5)
                return Qt.alpha(t, a)
        return lesbar(t, t, g, 4.5)
    }
    readonly property color fokusFarbe: {   // der Ring liegt auf dem Grund und auf Karten : beide zählen
        const c = lesbar(Kirigami.Theme.highlightColor, Kirigami.Theme.highlightColor, grundKarte, 3)
        return lesbar(c, c, groundColor, 3)
    }
    // Hover neutral, Auswahl im Akzent (aktive Zone 0,18, sonst 0,10) : eine Sprache für Seitenleiste, Karten und Ribbon
    readonly property color hoverFill: Qt.alpha(Kirigami.Theme.textColor, 0.07)
    readonly property color pressFill: Qt.alpha(Kirigami.Theme.textColor, 0.11)
    function selFill(aktiv) { return Qt.alpha(Kirigami.Theme.highlightColor, aktiv ? 0.18 : 0.10) }
    // Radien : 4 Chips/Balken, 6 Bedienelemente, 10 Karten und Kacheln, 12 Fenster/Panel
    readonly property int rSmall: 4
    readonly property int rControl: 6
    readonly property int rCard: 8
    readonly property int rKarte: z(16)   // Karten des Hauptfensters
    readonly property int rPanel: 12
    // Animationsgeschwindigkeit « Sofort » in den Systemeinstellungen : Kirigami meldet dann 0 (bzw. 1) ms ; hier steht dann alles still
    readonly property bool bewegung: Kirigami.Units.longDuration > 1
    function dauer(ms) { return bewegung ? ms : 0 }
    readonly property int animMs: dauer(150)   // alle Zustandswechsel : 150 ms OutCubic
    // Warn-Puls (Auslastungs-Chip im Ribbon ab 90 %) : ein Takt mit 30 Schritten je Sekunde.
    // Eine Endlos-Animation zeichnet dagegen das ganze Fenster mit der Bildschirmfrequenz neu (bei 164 Hz 164-mal je Sekunde).
    property int pulsNutzer: 0   // Zahl der pulsierenden Elemente : ohne sie steht der Takt
    property real puls: 0        // 0 → 1 → 0 in 1,8 s, an beiden Enden weich (InOutQuad)
    Timer {
        interval: 33
        repeat: true
        running: win.fensterAktiv && win.pulsNutzer > 0 && win.bewegung
        onTriggered: {
            const t = (Date.now() % 1800) / 900, x = t < 1 ? t : 2 - t
            win.puls = x < 0.5 ? 2 * x * x : 1 - 2 * (1 - x) * (1 - x)
        }
    }
    component PulsTakt: QtObject {
        property bool an: false
        readonly property real wert: an && win.bewegung ? win.puls : 0
        property bool gezaehlt: false
        function zaehlen(neu) {
            if (neu !== gezaehlt) {
                gezaehlt = neu
                win.pulsNutzer += neu ? 1 : -1
            }
        }
        onAnChanged: zaehlen(an)
        Component.onCompleted: zaehlen(an)
        Component.onDestruction: zaehlen(false)
    }
    readonly property int px11: Math.round(11 * fontGrow)
    readonly property int px12: Math.round(12 * fontGrow)
    readonly property int px13: Math.round(13 * fontGrow)
    readonly property int px14: Math.round(14 * fontGrow)
    readonly property int px15: Math.round(15 * fontGrow)
    // Maßstab des Hauptfensters : folgt nur der Systemschrift, nie der Fenstergröße
    // Eine Stellschraube für die Größe des Hauptfensters ; Flächen, Symbole und Abstände (z) sind kompakter als die Schrift (f)
    readonly property real groesse: 0.90
    readonly property real mass: fontGrow * 0.82 * groesse
    function z(x) { return Math.round(x * mass) }
    function f(x) { return Math.round(x * fontGrow * groesse) }
    // Seitenleiste und Inspector : beide im selben Maß etwas größer als die Mitte
    readonly property real seiten: 1.12
    function zs(x) { return Math.round(x * mass * seiten) }
    function fs(x) { return Math.round(x * fontGrow * groesse * seiten) }
    // Schriftstufen (nur pixelSize, Zahlen mit tnum)
    readonly property int fTitle: f(16)     // Objektname im Inspector
    readonly property int fSection: f(14)   // Abschnitt der Mitte, App-Name
    readonly property int fCard: f(13)      // Karten- und Gerätename
    readonly property int fBody: f(13)      // Seitenleiste, Kacheln
    readonly property int fMeta: f(12)      // Raten, Temperatur, Schlüssel/Wert
    readonly property int fValue: f(12.5)     // Prozentwert
    readonly property int fCaption: f(11)   // Abschnitte in Seitenleiste und Inspector, Plaketten
    readonly property font kvLabelFont: Qt.font({ family: win.uiFont, pixelSize: px12, letterSpacing: win.uiTracking })
    readonly property font kvFont: Qt.font({ family: win.uiFont, pixelSize: px12, letterSpacing: win.uiTracking, features: { "tnum": 1 } })
    readonly property font barFont: Qt.font({ family: win.uiFont, pixelSize: f(12), letterSpacing: win.uiTracking })
    readonly property font inspLabelFont: Qt.font({ family: win.uiFont, pixelSize: fs(12), letterSpacing: win.uiTracking })
    readonly property font inspFont: Qt.font({ family: win.uiFont, pixelSize: fs(12), letterSpacing: win.uiTracking, features: { "tnum": 1 } })
    readonly property int inspLabelW: Math.round((inspectorW - 40) * 0.33)   // Label-Spalte des Inspector-Rasters
    FontMetrics { id: inspLabelFm; font: win.inspLabelFont }
    // Label-Spalte der Laufwerksansicht : mindestens so breit wie das längste Wort (« Einschaltvorgänge »), sonst bricht es mitten
    // im Wort um ; eine Breite für alle Abschnitte, damit die Werte untereinander stehen
    readonly property int inspLabelLaufwerkW: {
        let m = 0
        for (const k of ["Temperature", "File system", "Mount point", "Device", "Wear", "Spare", "Power-on time", "Power cycles", "Unsafe shutdowns",
                         "Data written", "Data read", "Media errors", "Reallocated sectors", "Pending sectors", "Uncorrectable sectors", "Self-test"])
            for (const wort of trad(k).split(/[ -]/))
                m = Math.max(m, inspLabelFm.advanceWidth(wort))
        return Math.min(Math.round((inspectorW - 40) * 0.5), Math.max(inspLabelW, Math.ceil(m) + 2))
    }
    // Statusfarben (Apple-Systemfarben, im Dunkeln die helleren Varianten)
    readonly property color sysGreen: darkTheme ? "#30d158" : "#248a3d"
    readonly property color sysOrange: darkTheme ? "#ff9f0a" : "#c93400"
    readonly property color sysRed: darkTheme ? "#ff6961" : "#d70015"
    readonly property color sysBlue: darkTheme ? "#0a84ff" : "#007aff"
    // Text auf getönter Plakette : im Hellen eine Stufe dunkler, sonst reicht der Kontrast auf der Tönung nicht
    // Im Dunkeln eine Spur heller : Rot kommt sonst auf der Kartenfläche nur auf 4,49 : 1
    function badgeText(ton) {
        const c = darkTheme ? Qt.tint(ton, Qt.rgba(1, 1, 1, 0.15)) : Qt.darker(ton, 1.25)
        return lesbar(c, c, Qt.tint(grundKarte, badgeFill(ton)), 4.5)
    }
    function fuellStufe(anteil, optisch) {   // 0 normal, 1 ab der Warnschwelle, 2 ab der Hälfte zwischen Schwelle und voll
        if (optisch || anteil < alertFrac)
            return 0
        return anteil >= (1 + alertFrac) / 2 ? 2 : 1
    }
    function stufenFarbe(stufe) { return stufe === 0 ? gaugeBlue : (stufe === 1 ? sysOrange : sysRed) }
    function badgeFill(ton) { return Qt.alpha(ton, darkTheme ? 0.16 : 0.12) }
    readonly property real panelMinW: f(400)   // Telemetrie-Panel : wächst mit der Schrift, sonst werden « Storage » und « Network » abgeschnitten
    readonly property real ribbonBtnH: f(69)
    readonly property real ribbonH: f(87)
    readonly property real sepGap: z(8)   // Abstand links und rechts der Ribbon-Trennlinien (16 px)
    // systemZentrale : die letzte Ribbon-Gruppe füllt die ganze restliche Breite ; was hineinpasst, hängt vom Platz ab.
    // Die festen Gruppen davor bestimmen, ab wann das Ribbon waagerecht scrollt ; die Gruppe selbst hebt die Mindestbreite nicht an.
    readonly property real sysAvail: ribbonRow.width - sysGrp.x   // Breite, die die « System-Zentrale » hat
    readonly property real sysButtonsW: sysButtons.width               // die drei Schaltflächen bleiben immer sichtbar
    readonly property real infoW: Math.min(400, infoCard.implicitWidth)   // so breit wie der längste Text
    readonly property real sysGap: Kirigami.Units.largeSpacing * 2
    // Reihenfolge in der Gruppe von links : Schaltflächen, Info-Karte, Telemetrie (füllt den Rest). Zuerst fällt die Info-Karte weg, dann das Panel.
    readonly property bool showPanel: !ribbonCompact && !inspectorShown && sysAvail >= sysButtonsW + sysGap + panelMinW
    readonly property bool showInfo: !ribbonCompact && !inspectorShown && sysAvail >= sysButtonsW + sysGap + panelMinW + infoW + sysGap
    // ---- Kompakte Symbolleiste (48 px) : sobald die festen Ribbon-Gruppen nicht in die Mittelspalte passen, oder immer
    // (backend.compactToolbar). Der Bedarf wird nur im vollen Modus gemessen und im kompakten Modus festgehalten : so hängt
    // die Umschaltung nie von ihrem eigenen Ergebnis ab (kein Binding-Loop, kein Flackern an der Grenze).
    property real ribbonNeedR: 0   // Bedarf bei Maßstab 1
    readonly property real ribbonNeedW: ribbonNeedR * mass   // mit dem kleinsten Innenabstand der 13 Knöpfe
    // Innenabstand der Knöpfe : nimmt, was die Breite hergibt (2 bis 38 px), so bleibt die Leiste auch auf kleineren Fenstern beschriftet
    readonly property real barPad: Math.max(z(2), Math.min(inspectorShown ? z(38) : z(14), Math.floor(z(2) + (ribbonAvailW - ribbonNeedW) / 26)))
    // Messwert live (aussagekräftig nur im vollen Modus) ; übernommen wird er erst nach dem laufenden Auswertungsdurchlauf
    // (Qt.callLater) : so löst die Übernahme nie eine Neuberechnung in derselben Kette aus
    readonly property real ribbonNeedNow: sysGrp.x - (ribLeadItem.visible ? ribLeadItem.width : 0) + sysButtonsW + 10
    onRibbonNeedNowChanged: Qt.callLater(ribbonNeedUebernehmen)
    onMassChanged: Qt.callLater(ribbonNeedUebernehmen)
    onRibbonCompactChanged: Qt.callLater(ribbonNeedUebernehmen)
    function ribbonNeedUebernehmen() {
        // aus den kleinsten Knopfbreiten gerechnet, nicht aus dem Layout : das hinkt beim Umschalten einen Durchlauf hinterher
        let klein = 10 + 2 * (sectionLineW + 2 * sepGap), n = 0
        const stapel = [ribbonRow]
        while (stapel.length > 0) {
            const it = stapel.pop()
            for (let i = 0; i < it.children.length; i++) {
                const c = it.children[i]
                if (c.visible && c.kleinB !== undefined) {
                    klein += c.kleinB
                    n++
                } else if (c.visible) {
                    stapel.push(c)
                }
            }
        }
        klein += 2 * Math.max(0, n - 3)   // 2 px zwischen den Knöpfen der drei Gruppen
        if (!ribbonCompact && ribbonFlick.width > 0 && sysGrp.x > 0 && Math.abs(ribbonNeedW - klein) > 0.5)
            ribbonNeedR = klein / mass
    }
    // Inspector-Schalter am rechten Ende der Leiste (nur mit Systemrahmen) : Schalter und sein Abstand zum Inhalt davor ;
    // so viel Breite fehlt Ribbon und kompakter Leiste
    readonly property real barToggleW: barInspToggle.visible ? barInspToggle.width + Kirigami.Units.largeSpacing : 0
    readonly property real ribbonAvailW: Math.min(barRoot.width - 76, inhaltMax - 16) - barToggleW   // 20 px Reserve für den Rollbalken darunter
    readonly property real rollW: Math.max(0, scroll.width - scroll.availableWidth)
    readonly property real barOben: sysDeko ? 16 : Math.round(4 + 12 * inspAuf)   // Luft über der Leisten-Karte
    readonly property real barKarteH: ribbonCompact ? z(56) : ribbonH
    readonly property bool ribbonCompact: (backend && backend.compactToolbar === true) || (ribbonNeedW > 0 && ribbonNeedW > ribbonAvailW + 0.5)
    readonly property real compactBarH: Math.round(48 * fontGrow)
    // Gemeinsame Kopfhöhe der drei Spalten : oben das Titelband (Fenstertitel, Fensterknöpfe), darunter ein Band so hoch wie die
    // kompakte Leiste (Kopf der Seitenleiste, kompakte Leiste, Kopf des Inspectors). Die Haarlinien liegen alle auf topBarH - 1.
    // Mit dem Systemrahmen (Issue #5) trägt KWin Titel und Knöpfe : das eigene Titelband entfällt ganz, das Ribbon schließt direkt
    // an KWins Titelleiste an ; der Inspector-Schalter steht dann am rechten Ende von Ribbon bzw. kompakter Leiste
    readonly property real titleBarH: sysDeko ? 0 : Math.round(88 * fontGrow) - compactBarH
    readonly property real topBarH: compactBarH + titleBarH
    readonly property real kopfH: zs(80)              // Kopf der Seitenleiste
    readonly property real inspKnopfH: sysDeko ? 8 : 40   // Zeile der Fensterknöpfe im Inspector
    readonly property real inspKopfH: inspKnopfH + zs(66)
    function sizeShort(b) {   // Dezimalzeichen wie überall (trDecimal, Sprache der Oberfläche), nicht Qt.locale() : sonst « 2,9 MB » neben « 173.1 GB »
        if (b < 1048576)
            return Math.max(1, Math.round(b / 1024)) + " " + trad("KB")
        if (b < 1073741824)
            return (b / 1048576).toFixed(1).replace(".", trDecimal) + " " + trad("MB")
        return (b / 1073741824).toFixed(1).replace(".", trDecimal) + " " + trad("GB")
    }
    function uptimeText(sec) {
        if (!sec)
            return "–"
        var d = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60)
        return (d > 0 ? trad("{d} d {h} h {m} min").replace("{d}", d) : trad("{h} h {m} min")).replace("{h}", h).replace("{m}", m)
    }
    // Schaltfläche aller Ribbon-Gruppen : Symbol, Beschriftung (bis zu zwei Zeilen), optionaler Untertext, Hover-Fläche in der Akzentfarbe
    component QuickBtn: Item {
        id: qb
        property string title: ""
        property string voll: ""      // ganzer Name, wenn title eine Kurzform ist
        property string sub: ""
        property string iconName: ""
        property bool usable: true
        property int minW: 72
        property string kuerzel: ""   // Tastenkürzel : erscheint im Tooltip und für den Screenreader
        signal activated()
        Accessible.role: Accessible.Button
        Accessible.name: (qb.voll || qb.title) + (qb.sub !== "" ? ", " + qb.sub : "")
        Accessible.description: qb.kuerzel
        Accessible.onPressAction: if (qb.usable) qb.activated()
        // Tastatur : Halt in der Tab-Kette des Ribbons (win.ribbonStops) ; Eingabe/Leertaste lösen aus
        readonly property bool ribbonStop: true
        Keys.onTabPressed: win.ribbonMove(qb, 1)
        Keys.onBacktabPressed: win.ribbonMove(qb, -1)
        Keys.onReturnPressed: if (qb.usable) qb.activated()
        Keys.onEnterPressed: if (qb.usable) qb.activated()
        Keys.onSpacePressed: if (qb.usable) qb.activated()
        Keys.onEscapePressed: win.leaveWinButtons(true)
        // Breite : so schmal, dass der Titel genau in zwei Zeilen passt (beste Aufteilung der Wörter), mindestens minW.
        // Nur das längste Wort zu messen reicht nicht : « Ajouter un emplacement réseau » bräuchte sonst drei Zeilen.
        width: kleinB + Math.max(0, Math.min(2 * (win.barPad - win.z(2)), Math.ceil(zweiZeilenW) + 4 + 2 * win.barPad - kleinB))
        readonly property real kleinB: Math.max(win.f(54), Math.ceil(zweiZeilenW) + 4 + 2 * win.z(2))   // kleinste Breite (barPad)
        height: win.ribbonBtnH
        FontMetrics {
            id: qbFm
            font: win.barFont
        }
        readonly property real zweiZeilenW: {
            void qbFm.font.pixelSize   // advanceWidth ist eine Funktion : bei neuer Schriftgröße neu messen
            const w = qb.title.split(" ")
            if (qb.sub !== "" || w.length < 2)   // mit Untertext ist der Titel einzeilig
                return qbFm.advanceWidth(qb.title)
            let best = Number.MAX_VALUE
            for (let k = 1; k < w.length; k++)
                best = Math.min(best, Math.max(qbFm.advanceWidth(w.slice(0, k).join(" ")), qbFm.advanceWidth(w.slice(k).join(" "))))
            // kurze Titel (« О программе », « À propos ») bleiben einzeilig, wenn das kaum breiter ist
            const ganz = qbFm.advanceWidth(qb.title)
            return ganz <= Math.max(best * 1.35, win.f(84)) ? ganz : best   // kurze Namen immer in einer Zeile
        }
        readonly property real labelY: win.f(35)
        Rectangle {   // Hover neutral, weich eingeblendet ; Tastaturfokus als Ring außen
            anchors.fill: parent
            radius: win.z(12)
            color: qbMouse.pressed ? win.pressFill : win.hoverFill
            opacity: qb.usable && (qbMouse.containsMouse || qbMouse.pressed) ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
            Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
        }
        FocusRing { shown: qb.activeFocus; innerRadius: win.z(12) }
        Item {
            id: qbIcon
            x: (parent.width - width) / 2
            y: win.f(3)
            width: win.f(28)
            height: win.f(28)
            // Ruhezustand : Symbol zurückgenommen (0,72) ; beim Überfahren leuchtet es auf volle Stärke auf. Bewusst ohne Shader-Effekt :
            // läuft auch mit Software-Rendering
            opacity: !qb.usable ? 0.42 : ((qbMouse.containsMouse || qbMouse.pressed || qb.activeFocus) ? 1.0 : 0.94)
            Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
            // farbiger Ribbon-Satz bzw. Symbol des Themas ; einfarbig : -symbolic-Variante als Maske in der Textfarbe
            readonly property bool mono: backend.monoToolbarIcons
            readonly property string src: mono ? (barIconsMono[qb.iconName] || qb.iconName) : (barIconsRuban[qb.iconName] || qb.iconName)
            readonly property bool isFile: !mono && src.indexOf("file://") === 0   // einfarbig zeichnet Kirigami.Icon die Datei als Maske
            Image {
                anchors.fill: parent
                visible: qbIcon.isFile
                source: qbIcon.isFile ? qbIcon.src : ""
                sourceSize.width: 96
                sourceSize.height: 96
                fillMode: Image.PreserveAspectFit
                smooth: true
                mipmap: true
            }
            Kirigami.Icon {
                anchors.fill: parent
                visible: !qbIcon.isFile
                source: qbIcon.isFile ? "" : qbIcon.src
                roundToIconSize: false
                isMask: qbIcon.mono
                color: Kirigami.Theme.textColor
            }
        }
        QQC2.Label {
            x: 2
            y: qb.labelY
            width: parent.width - 2 * 2
            height: qb.sub !== "" ? qbFm.height + 2 : win.ribbonBtnH - qb.labelY - 2
            textFormat: Text.PlainText
            text: qb.title
            wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignTop
            elide: Text.ElideRight
            maximumLineCount: qb.sub !== "" ? 1 : 2
            font: win.barFont
            color: Kirigami.Theme.textColor
            opacity: qb.usable ? 1.0 : 0.42
        }
        QQC2.Label {
            visible: qb.sub !== ""
            x: 2
            y: qb.labelY + qbFm.height + 2
            width: parent.width - 2 * 2
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            textFormat: Text.PlainText
            text: qb.sub
            font: win.barFont
            color: win.textSecondary
        }
        MouseArea {
            id: qbMouse
            anchors.fill: parent
            enabled: qb.usable
            hoverEnabled: true
            onClicked: qb.activated()
        }
        // Titel steht schon auf dem Knopf : ein Tooltip nur, wenn es ein Tastenkürzel zu nennen gibt
        QQC2.ToolTip.visible: (qb.kuerzel !== "" || qb.voll !== "") && (qbMouse.containsMouse || qb.activeFocus)
        QQC2.ToolTip.delay: 400
        QQC2.ToolTip.text: (qb.voll || qb.title) + (qb.kuerzel !== "" ? " (" + qb.kuerzel + ")" : "")
    }
    // Knopf der kompakten Symbolleiste (48 px) : nur Symbol, Name im Tooltip und für den Screenreader ; Halt der Tab-Kette
    component CompactBtn: Item {
        id: cb
        property string title: ""
        property string sub: ""
        property string iconName: ""
        property bool usable: true
        property string kuerzel: ""   // Tastenkürzel : erscheint im Tooltip und für den Screenreader
        signal activated()
        readonly property bool ribbonStop: true
        Accessible.role: Accessible.Button
        Accessible.name: cb.title + (cb.sub !== "" ? ", " + cb.sub : "")
        Accessible.description: cb.kuerzel
        Accessible.onPressAction: if (cb.usable) cb.activated()
        Keys.onTabPressed: win.ribbonMove(cb, 1)
        Keys.onBacktabPressed: win.ribbonMove(cb, -1)
        Keys.onReturnPressed: if (cb.usable) cb.activated()
        Keys.onEnterPressed: if (cb.usable) cb.activated()
        Keys.onSpacePressed: if (cb.usable) cb.activated()
        Keys.onEscapePressed: win.leaveWinButtons(true)
        implicitWidth: win.f(36)
        implicitHeight: implicitWidth
        // schmales Fenster (Mindestbreite 800 px) : die Knöpfe geben nach, bis 28 px ; das Symbol bleibt 22 px groß
        Layout.fillWidth: true
        Layout.minimumWidth: Math.round(28 * win.fontGrow)
        Layout.maximumWidth: implicitWidth
        Rectangle {
            anchors.fill: parent
            radius: win.rCard
            color: cbMouse.pressed ? win.pressFill : win.hoverFill
            opacity: cb.usable && (cbMouse.containsMouse || cbMouse.pressed) ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
            Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
        }
        FocusRing { shown: cb.activeFocus; innerRadius: win.rCard }
        Item {
            id: cbIcon
            anchors.centerIn: parent
            width: Math.max(22, win.f(22))
            height: width
            opacity: !cb.usable ? 0.42 : ((cbMouse.containsMouse || cb.activeFocus) ? 1.0 : 0.94)
            Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
            // farbiger Ribbon-Satz bzw. Symbol des Themas ; einfarbig : -symbolic-Variante als Maske in der Textfarbe
            readonly property bool mono: backend.monoToolbarIcons
            readonly property string src: mono ? (barIconsMono[cb.iconName] || cb.iconName) : (barIconsRuban[cb.iconName] || cb.iconName)
            readonly property bool isFile: !mono && src.indexOf("file://") === 0   // einfarbig zeichnet Kirigami.Icon die Datei als Maske
            Image {
                anchors.fill: parent
                visible: cbIcon.isFile
                source: cbIcon.isFile ? cbIcon.src : ""
                sourceSize.width: 64
                sourceSize.height: 64
                fillMode: Image.PreserveAspectFit
                smooth: true
                mipmap: true
            }
            Kirigami.Icon {
                anchors.fill: parent
                visible: !cbIcon.isFile
                source: cbIcon.isFile ? "" : cbIcon.src
                isMask: cbIcon.mono
                color: Kirigami.Theme.textColor
            }
        }
        MouseArea {
            id: cbMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: cb.usable ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: if (cb.usable) cb.activated()
        }
        QQC2.ToolTip.visible: cbMouse.containsMouse || cb.activeFocus
        QQC2.ToolTip.delay: 400
        QQC2.ToolTip.text: cb.title + (cb.sub !== "" ? " \u00B7 " + cb.sub : "") + (cb.kuerzel !== "" ? " (" + cb.kuerzel + ")" : "")
    }
    // Hülle eines Bereichs : Höhe und Deckkraft gehen weich auf und zu, geschnitten wird nur während der Bewegung (Schatten)
    component Klappe: Item {
        id: kl
        property bool offen: true
        property Item inhalt: null
        property real auf: offen ? 1 : 0
        Behavior on auf { enabled: win.fensterAktiv && win.effekte; NumberAnimation { duration: win.dauer(240); easing.type: Easing.OutCubic } }
        Layout.fillWidth: true
        Layout.leftMargin: win.rand
        Layout.rightMargin: win.rand
        Layout.preferredHeight: inhalt ? inhalt.implicitHeight * auf : 0
        visible: auf > 0
        opacity: auf
        clip: auf < 1
    }
    // Auswahlknopf wie in Flux, Flusel und TaskDeck : für Farbthemen mit zweifarbigem Punkt
    component WahlChip: QQC2.AbstractButton {
        id: wc
        property bool gewaehlt: false
        property var punkte: []   // zwei Farben oder leer
        readonly property color ton: punkte.length === 2 ? Qt.color(punkte[0]) : win.glanzA
        implicitHeight: Math.round(28 * win.fontGrow)
        implicitWidth: wcZeile.implicitWidth + 24
        focusPolicy: Qt.StrongFocus
        Keys.onReturnPressed: wc.click()
        Keys.onEnterPressed: wc.click()
        Accessible.role: Accessible.RadioButton
        Accessible.name: wc.text
        Accessible.checkable: true
        Accessible.checked: wc.gewaehlt
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        background: Rectangle {
            radius: height / 2
            color: wc.gewaehlt ? Qt.alpha(wc.ton, 0.18) : Qt.alpha(Kirigami.Theme.textColor, wc.pressed ? 0.14 : wc.hovered ? 0.10 : 0.04)
            border.width: wc.gewaehlt ? 2 : 1
            border.color: wc.gewaehlt ? wc.ton : win.hairline
            FocusRing { shown: wc.visualFocus; innerRadius: parent.radius }
        }
        contentItem: Item {
            Row {
                id: wcZeile
                anchors.centerIn: parent
                spacing: 7
                Item {
                    visible: wc.punkte.length === 2
                    width: 14
                    height: 14
                    anchors.verticalCenter: parent.verticalCenter
                    Rectangle { width: 13; height: 13; radius: 6.5; color: wc.punkte.length === 2 ? wc.punkte[0] : "transparent" }
                    Rectangle { x: 6; y: 6; width: 8; height: 8; radius: 4; color: wc.punkte.length === 2 ? wc.punkte[1] : "transparent" }
                }
                QQC2.Label {
                    text: wc.text
                    font.family: win.uiFont
                    font.pixelSize: win.px12
                    font.weight: wc.gewaehlt ? Font.DemiBold : Font.Medium
                    color: wc.gewaehlt ? win.textHell : win.textSecondary
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }
    // Über-Dialog : Karte mit Strichsymbol, Bezeichnung und Ziel (Website, E-Mail, GitHub, Kaffee)
    component LinkKarte: QQC2.AbstractButton {
        id: lk
        property string titel: ""
        property string ziel: ""
        property string strich: ""   // SVG-Pfad in 24 × 24
        property color ton: win.glanzText
        property color fuellung: Qt.alpha(Kirigami.Theme.textColor, lk.pressed ? 0.12 : lk.hovered ? 0.09 : 0.045)
        property color rand: lk.hovered ? Qt.alpha(win.glanzA, 0.45) : win.hairline
        property color tinte: win.textHell
        property color tinteLeise: win.textSecondary
        Layout.fillWidth: true
        Layout.preferredWidth: 1   // beide Spalten gleich breit
        implicitHeight: Math.round(52 * win.fontGrow)
        focusPolicy: Qt.StrongFocus
        onClicked: Qt.openUrlExternally(lk.ziel)
        Keys.onReturnPressed: lk.click()
        Keys.onEnterPressed: lk.click()
        Accessible.role: Accessible.Link
        Accessible.name: lk.titel + ", " + lk.text
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        QQC2.ToolTip.visible: hovered
        QQC2.ToolTip.delay: 700
        QQC2.ToolTip.text: lk.ziel.replace("mailto:", "")
        background: Rectangle {
            radius: 10
            color: lk.fuellung
            border.width: 1
            border.color: lk.rand
            Behavior on color { ColorAnimation { duration: win.animMs } }
            FocusRing { shown: lk.visualFocus; innerRadius: parent.radius }
        }
        contentItem: Item {
            Shape {
                id: lkSymbol
                x: 13
                anchors.verticalCenter: parent.verticalCenter
                width: 24
                height: 24
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: lk.ton
                    strokeWidth: 1.7
                    fillColor: "transparent"
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    PathSvg { path: lk.strich }
                }
            }
            ColumnLayout {
                anchors.left: lkSymbol.right
                anchors.leftMargin: 12
                anchors.right: parent.right
                anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                spacing: 0
                QQC2.Label {
                    Layout.fillWidth: true
                    text: lk.titel
                    elide: Text.ElideRight
                    font.family: win.uiFont
                    font.pixelSize: win.px13
                    font.weight: Font.DemiBold
                    color: lk.tinte
                }
                QQC2.Label {
                    Layout.fillWidth: true
                    text: lk.text
                    elide: Text.ElideRight
                    font.family: win.uiFont
                    font.pixelSize: win.px12
                    color: lk.tinteLeise
                }
            }
        }
    }
    component AnzeigePille: QQC2.AbstractButton {
        id: ap
        property bool warnung: false
        readonly property bool pille: true
        readonly property bool ribbonStop: true
        implicitHeight: win.f(23)
        implicitWidth: apZeile.implicitWidth + win.f(20)
        focusPolicy: Qt.TabFocus
        Keys.onTabPressed: win.ribbonMove(ap, 1)
        Keys.onBacktabPressed: win.ribbonMove(ap, -1)
        Keys.onEscapePressed: win.leaveWinButtons(true)
        Keys.onReturnPressed: ap.click()
        Keys.onEnterPressed: ap.click()
        Accessible.role: ap.checkable ? Accessible.CheckBox : Accessible.Button
        Accessible.name: ap.text
        Accessible.checkable: ap.checkable
        Accessible.checked: ap.checked
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        background: Rectangle {
            radius: height / 2
            color: ap.checked ? Qt.alpha(win.glanzA, (ap.hovered ? 0.32 : 0.23) * (win.darkTheme ? 1 : 0.55)) : Qt.alpha(Kirigami.Theme.textColor, ap.hovered ? 0.10 : 0.05)
            Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
            border.width: 1
            border.color: ap.checked ? Qt.alpha(win.glanzA, 0.34) : win.kartenRand
            FocusRing { shown: ap.activeFocus; innerRadius: parent.radius }
        }
        contentItem: Item {
            Row {
                id: apZeile
                anchors.centerIn: parent
                spacing: win.z(5)
                Kirigami.Icon {
                    visible: ap.warnung
                    source: "data-warning"
                    isMask: true
                    color: win.warnColor
                    width: win.z(14)
                    height: width
                    anchors.verticalCenter: parent.verticalCenter
                }
                QQC2.Label {
                    text: ap.text
                    font.family: win.uiFont
                    font.pixelSize: win.f(12)
                    font.weight: ap.checked ? Font.DemiBold : Font.Medium
                    color: ap.checked ? win.glanzText : win.textSecondary
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }
    component MehrEintrag: QQC2.MenuItem {   // Befehl, der in der kompakten Leiste keinen Platz mehr hat
        property int platz: 0
        readonly property bool da: compactRow.da[platz] && platz >= compactRow.grenze
        visible: da
        enabled: da
        height: da ? implicitHeight : 0
    }
    component CompactSep: Rectangle {
        implicitWidth: win.sectionLineW
        implicitHeight: Math.round(24 * win.fontGrow)
        Layout.leftMargin: Kirigami.Units.largeSpacing
        Layout.rightMargin: Kirigami.Units.largeSpacing
        Layout.alignment: Qt.AlignVCenter
        color: win.hairline
    }
    // Logo der Distribution : das Bild, das os-release nennt (LOGO=…), unverändert und in Originalfarben
    component DistroLogo: Item {
        id: dl
        property string logo: ""
        property int groesse: 56
        width: groesse
        height: groesse
        Kirigami.Icon {
            anchors.centerIn: parent
            width: dl.groesse - 4
            height: dl.groesse - 4
            source: dl.logo
            isMask: false
            fallback: "distributor-logo"
        }
    }
    // Bei Einfachklick löst jeder Klick aus ; ein Doppelklick darf aber kein zweites Fenster öffnen
    function activationAllowed() {
        var n = Date.now()
        if (n - lastActivation < 500)
            return false
        lastActivation = n
        return true
    }
    // couleursJauge : bleu des jauges normales et rouge des jauges en alerte (fixes)
    // Farben aus dem Plasma-Schema : Blau = Akzentfarbe (bei rötlichem Akzent bleibt das feste Blau, sonst wäre « normal » nicht von
    // « Alarm » zu unterscheiden), Rot = Warnfarbe. Texte und dünne Linien werden je nach hellem/dunklem Schema abgedunkelt/aufgehellt,
    // damit der Kontrast reicht (Text 4,5 : 1, Grafik 3 : 1).
    Item {
        id: themeProbe
        // sichtbar (Größe 0) : ein unsichtbares Item bekommt von Kirigami keine Schemafarben, alles wäre « dunkel »
        width: 0
        height: 0
        readonly property bool dark: Kirigami.Theme.backgroundColor.hslLightness < 0.5
        readonly property color accent: Kirigami.Theme.highlightColor
    }
    readonly property bool darkTheme: themeProbe.dark
    // Eine Statuspalette (Apple-Systemtöne) : Füllstand im Akzent (bei rötlichem Akzent Systemblau), Warnung Orange, Alarm Rot
    readonly property color gaugeBlue: (themeProbe.accent.hslHue < 0.06 || themeProbe.accent.hslHue > 0.94) ? sysBlue : themeProbe.accent
    readonly property color gaugeRed: sysRed
    readonly property color warnColor: sysOrange
    readonly property color healthFailColor: sysRed
    readonly property color healthWarnColor: sysOrange
    readonly property color rateReadColor: textTon(darkTheme ? "#64d2ff" : "#0071a4")    // lesen : Systemcyan
    readonly property color rateWriteColor: textTon(darkTheme ? "#ff6482" : "#d30f45")   // schreiben : Systempink
    function textTon(c) {   // feste Farbe, auf fremden Schemata bis 4,5 : 1 zur Karte aufgehellt bzw. abgedunkelt
        const f = Qt.color(c)
        return lesbar(f, f, grundKarte, 4.5)
    }
    // Grundfarbe der Ansicht (eigener Farbsatz, aus demselben Grund sichtbar mit Größe 0 wie themeProbe)
    Item {
        id: viewProbe
        width: 0
        height: 0
        Kirigami.Theme.colorSet: Kirigami.Theme.View
        Kirigami.Theme.inherit: false
        readonly property color bg: Kirigami.Theme.backgroundColor
    }
    // ---- Kontrast nach WCAG
    function leuchte(r, g, b) {
        const f = function(v) { return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4) }
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
    }
    function kontrast(a, b) { return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) }
    // wunsch, solange es auf grund das Ziel erreicht (4,5 Text, 3 Grafik) ; sonst voll, notfalls Richtung Weiß bzw. Schwarz
    // gemischt (manche Fremdschemata kommen sonst nur auf 2,5 : 1)
    function lesbar(wunsch, voll, grund, ziel) {
        const lg = leuchte(grund.r, grund.g, grund.b)
        const a = wunsch.a
        if (kontrast(leuchte(a * wunsch.r + (1 - a) * grund.r, a * wunsch.g + (1 - a) * grund.g, a * wunsch.b + (1 - a) * grund.b), lg) >= ziel)
            return wunsch
        const ende = kontrast(1, lg) >= kontrast(0, lg) ? 1 : 0
        for (let i = 0; i < 10; i++) {
            const t = i / 10
            const r = voll.r + (ende - voll.r) * t, g = voll.g + (ende - voll.g) * t, b = voll.b + (ende - voll.b) * t
            if (kontrast(leuchte(r, g, b), lg) >= ziel)
                return Qt.rgba(r, g, b, 1)
        }
        return Qt.rgba(ende, ende, ende, 1)
    }
    // Balkenfarbe : c in 5-%-Schritten mit der Textfarbe mischen, bis 3 : 1 zur Balkenspur auf der Kartenfläche erreicht ist
    function barTone(c) {
        const spur = Qt.tint(Qt.tint(groundColor, cardFill), Qt.alpha(Kirigami.Theme.textColor, 0.10))
        const ls = leuchte(spur.r, spur.g, spur.b)
        const voll = Kirigami.Theme.textColor
        for (let i = 0; i < 20; i++) {
            const t = i / 20
            const r = c.r + (voll.r - c.r) * t, g = c.g + (voll.g - c.g) * t, b = c.b + (voll.b - c.b) * t
            if (kontrast(leuchte(r, g, b), ls) >= 3)
                return Qt.rgba(r, g, b, 1)
        }
        return voll
    }
    // Disque ou emplacement réseau sélectionné par un clic (point de montage), vide si aucun
    property string selectedKey: ""

    property var propsDisk: ({})

    // Fließende Karten : so viele Spalten, wie mit cardMin passen ; die Breite füllt den Platz bis cardMax.
    // (avail = Breite des Scrollbereichs ohne die 20 px Seitenrand links und rechts)
    // Bis sechs Laufwerke stehen in höchstens zwei Spalten, mehr in bis zu vier.
    readonly property real cardGap: z(14)
    readonly property real inhaltMax: f(2400)
    readonly property int rand: Math.max(20, Math.min(f(48), Math.floor(scroll.availableWidth * 0.025)), Math.floor((scroll.availableWidth - inhaltMax) / 2))   // Seitenrand der Mitte
    readonly property real cardAvail: scroll.availableWidth - 2 * rand
    readonly property real cardWidth: Math.floor((cardAvail - (cardCols - 1) * cardGap) / cardCols)
    readonly property bool cardEng: cardWidth < f(380)   // schmale Karte : kleineres Symbol, weniger Rand
    readonly property int kPad: cardEng ? z(14) : z(20)
    readonly property int kIcon: cardEng ? z(42) : z(64)
    readonly property int kText: kPad + kIcon + (cardEng ? z(12) : z(18))
    readonly property int devCols: Math.max(1, Math.min(3, Math.floor((cardAvail + cardGap) / (f(270) + cardGap))))
    readonly property real devWidth: Math.floor((cardAvail - (devCols - 1) * cardGap) / devCols)
    // Erster sichtbarer Abschnittskopf : in seiner Zeile stehen rechts die Anzeige-Pillen, wenn der Platz reicht
    readonly property Item ersterKopf: disksShown ? hdrDisks : (netShown && fNets.length > 0 ? hdrNet
                                       : (foldersShown ? hdrFolders : (printersShown && fPrinters.length > 0 ? hdrPrinters : null)))
    // Schriftstufen : Plasma-Systemschrift als Maßstab. Die « kleine » Systemschrift (oft nur 7 pt) ist für Beschriftungen zu
    // klein ; infoFont (Kartenuntertitel) = normale Schrift, badgeFont (Chips, Plaketten, Beschriftungen) ebenfalls die normale Schrift : nichts ist kleiner als der Systemtext.
    // Schriften : « Inter » (UI) und « JetBrains Mono » (Messwerte), wenn installiert ; sonst Systemschrift bzw. monospace
    readonly property string uiFont: uiFontFamily !== "" ? uiFontFamily : Kirigami.Theme.defaultFont.family
    readonly property string monoFont: monoFontFamily !== "" ? monoFontFamily : "monospace"
    font.family: win.uiFont
    font.letterSpacing: win.uiTracking
    font.hintingPreference: Font.PreferNoHinting
    // Inter ist bei kleinen Größen von Haus aus weit gesetzt : eine Spur engere Laufweite (Apple-typisch), in Pixeln
    readonly property real uiTracking: win.uiFont === "Inter" ? -0.12 : 0
    // infoFont : Untertitel und Metadaten, normales Gewicht, Systemgröße (Titel DemiBold)
    readonly property font infoFont: Qt.font({ family: win.uiFont, pointSize: Kirigami.Theme.defaultFont.pointSize, letterSpacing: win.uiTracking })
    readonly property font badgeFont: Qt.font({ family: win.uiFont,
                                               pointSize: Kirigami.Theme.defaultFont.pointSize, letterSpacing: win.uiTracking })
    // Messwerte in JetBrains Mono mit Tabellenziffern
    readonly property font monoBadgeFont: Qt.font({ family: win.monoFont, pointSize: Kirigami.Theme.defaultFont.pointSize * 0.95,
                                                    features: { "tnum": 1 } })
    // Tabellenziffern (tnum) : Zahlen gleicher Breite, damit sich beim Aktualisieren nichts horizontal verschiebt
    readonly property font infoFontT: Qt.font({ family: win.uiFont,
                                               pointSize: Kirigami.Theme.defaultFont.pointSize, letterSpacing: win.uiTracking, features: { "tnum": 1 } })
    readonly property int cardCols: Math.max(1, Math.min(Math.max(fDisks.length, fNets.length) > 6 ? 4 : 2, Math.floor((cardAvail + cardGap) / (f(286) + cardGap))))


    // langues : texte traduit (table envoyée par le programme), texte anglais si absent
    function trad(s) {
        var v = trTable[s]
        return v !== undefined ? v : s
    }

    // Disque ou emplacement réseau actuellement sélectionné (null si rien)
    readonly property var selEntry: {
        var k = selectedKey
        if (k === "")
            return null
        for (let i = 0; i < fDisks.length; i++)
            if (fDisks[i].mountpoint === k)
                return fDisks[i]
        for (let j = 0; j < fNets.length; j++)
            if (fNets[j].mountpoint === k)
                return fNets[j]
        return null
    }

    // taille : Go avec une décimale sous 1 To, puis To avec trois chiffres significatifs
    // einstellungsSprung : Gerätetyp -> Modul der Systemeinstellungen (Doppelklick / Rechtsklick auf der Karte)
    readonly property var kindModule: ({ keyboard: "kcm_keyboard", mouse: "kcm_mouse", touchpad: "kcm_touchpad",
                                         tablet: "kcm_tablet", gamepad: "kcm_gamecontroller" })
    function settingsModuleFor(d) {
        if (d.scanner === true)
            return ""
        if (d.indicator === true)
            return kindModule[d.kind] || ""
        return "kcm_printer_manager"
    }
    // seitenleiste : Baum « Dieser PC » (Laufwerke -> Ordner, Unterordner erst beim Aufklappen im Hintergrund geladen)
    property bool pcCollapsed: false
    // Breite der Seitenleiste : ihre rechte Kante (1 px Rahmen) liegt exakt auf der ersten Ribbon-Trennlinie,
    // auch bei anderer Sprache oder Schriftgröße (die Gruppe « Standort » wird dann breiter oder schmaler)
    property var firstGrp: null
    property var firstSep: null
    // Breite der Seitenleiste : sideWidth (oben, verstellbar) ; die Spalte läuft über die ganze Fensterhöhe, das Ribbon beginnt rechts davon
    // Seitenspalten schieben sich weich herein und hinaus ; die Mitte und das Titelband folgen
    property real sideAuf: quickShown ? 1 : 0
    property real inspAuf: inspectorShown ? 1 : 0
    readonly property bool spaltenWeich: fensterAktiv && effekte && gestartet && bewegung
    property bool gestartet: false
    Timer { interval: 700; running: true; onTriggered: win.gestartet = true }   // beim Start stehen die Spalten sofort
    Behavior on sideAuf { enabled: win.spaltenWeich; NumberAnimation { duration: win.dauer(260); easing.type: Easing.OutCubic } }
    Behavior on inspAuf { enabled: win.spaltenWeich; NumberAnimation { duration: win.dauer(260); easing.type: Easing.OutCubic } }
    readonly property real leftColW: Math.round(sideWidth * sideAuf)
    readonly property real rightColW: Math.round(inspectorW * inspAuf)
    property string sideSelKey: ""   // zuletzt angeklickte Zeile der Seitenleiste (bleibt, bis eine andere angeklickt wird)
    property var treeOpen: ({})
    property var treeKids: ({})
    // Ein neues Zeilenmodell setzt die ListView nach oben : Scrollposition merken und danach wiederherstellen
    // Das neue Modell setzt contentY erst NACH der Änderung (im nächsten Bild) zurück : die gemerkte Position wird deshalb
    // von einem kurzen Timer ein paarmal wieder eingesetzt. Läuft die Wiederherstellung schon (z. B. kommt die
    // Unterordner-Liste kurz nach dem Klick), bleibt die zuerst gemerkte Position erhalten.
    property real pendingY: -1
    Timer {
        id: scrollRestore
        interval: 70
        repeat: true
        property int runs: 0
        onTriggered: {
            if (win.pendingY >= 0)
                sideList.contentY = Math.min(win.pendingY, Math.max(0, sideList.contentHeight - sideList.height))
            if (++runs >= 4) {
                stop()
                win.pendingY = -1
            }
        }
    }
    function keepSideScroll(aendern) {
        if (pendingY < 0)
            pendingY = sideList.contentY
        scrollRestore.runs = 0
        scrollRestore.restart()
        aendern()
    }
    function toggleNode(path) {
        keepSideScroll(function() { toggleNodeNow(path) })
    }
    function toggleNodeNow(path) {
        if (!path)
            return   // ausgehängtes Laufwerk : nichts aufzuklappen
        var o = Object.assign({}, treeOpen)
        if (o[path]) {
            delete o[path]
        } else {
            o[path] = true
            backend.listDirs(path)   // immer neu lesen ; bis die Antwort kommt, bleibt der alte Stand sichtbar
        }
        treeOpen = o
    }
    Connections {
        target: backend
        function onDirsListed(path, list) {
            win.keepSideScroll(function() {
                var k = Object.assign({}, win.treeKids)
                k[path] = list
                win.treeKids = k
            })
        }
        function onDisksChanged() { win.probeRoots() }
    }
    // ---- Inspector : Verlauf der letzten 60 s für die Sparklines (nur gesammelt, solange der Inspector sichtbar ist)
    property double histZeit: 0   // Zeitpunkt des neuesten Eintrags der vier Verläufe
    property var histCpu: []
    property var histRam: []
    property var histIo: []
    property var histNet: []
    function pushHist(a, v) {
        var b = a.length >= 60 ? a.slice(a.length - 59) : a.slice()
        b.push(v)
        return b
    }
    function ioRates() {
        var s = win.ioNow, r = 0, w = 0
        for (let k in s) {
            r += s[k].readRate || 0
            w += s[k].writeRate || 0
        }
        return { r: r, w: w }
    }
    Connections {
        target: backend
        function onStatsChanged() {
            if (!win.inspectorShown || !win.fensterAktiv)
                return
            var st = backend.sysStats
            if (!st || st.cpu === undefined)
                return
            var io = win.ioRates()
            win.histZeit = Date.now()
            win.histCpu = win.pushHist(win.histCpu, st.cpu)
            win.histRam = win.pushHist(win.histRam, st.ramTotal > 0 ? 100 * st.ramUsed / st.ramTotal : 0)
            win.histIo = win.pushHist(win.histIo, io.r + io.w)
            win.histNet = win.pushHist(win.histNet, (st.up || 0) + (st.down || 0))
        }
    }
    function liveTitle(i) { return i === 0 ? "CPU" : (i === 1 ? "RAM" : (i === 2 ? trad("Storage I/O") : trad("Network"))) }
    function liveRaten(i) {   // [lesen bzw. empfangen, schreiben bzw. senden]
        var st = win.statsNow
        if (st.cpu === undefined)
            return ["\u2013", "\u2013"]
        if (i === 2) {
            let io = ioRates()
            return [rateText(io.r), rateText(io.w)]
        }
        return [rateText(st.down), rateText(st.up)]
    }
    function liveText(i) {
        var st = win.statsNow
        if (st.cpu === undefined)
            return "\u2013"
        if (i === 0)
            return st.cpu + " %"
        if (i === 1)
            return taille(st.ramUsed) + " / " + taille(st.ramTotal)
        const p = liveRaten(i)
        return "\u2193 " + p[0] + "  \u2191 " + p[1]
    }
    function liveHist(i) { return i === 0 ? histCpu : (i === 1 ? histRam : (i === 2 ? histIo : histNet)) }
    function liveMax(i) {
        if (i === 1)
            return 100
        var h = liveHist(i), m = i === 0 ? 15 : 16384   // CPU und Raten : Maßstab folgt der Spitze der letzten Minute
        for (let k = 0; k < h.length; k++)
            m = Math.max(m, h[k])
        return i === 0 ? Math.min(100, m * 1.4) : m * 1.6
    }
    function liveTone(i) {
        return i === 0 ? glanzA : (i === 1 ? (darkTheme ? "#e07be0" : "#a83fa8") : (i === 2 ? glanzB : (darkTheme ? "#3fe0b0" : "#0f8a68")))
    }
    function liveTone2(i) { return i === 0 ? glanzB : (i === 1 ? glanzA : (i === 2 ? glanzA : glanzB)) }
    readonly property var sysInfoNow: (backend && backend.sysInfo) ? backend.sysInfo : ({})   // Systemdaten (system_info)
    // Systemzeilen der Kopfkarte im Inspector
    readonly property var sysRows: {
        var si = sysInfoNow
        var st = win.statsNow
        var r = []
        if (si.cpuName || st.cpuTemp != null)
            r.push({ k: "CPU", v: (si.cpuName || "") + (st.cpuTemp != null ? (si.cpuName ? " \u00B7 " : "") + Math.round(st.cpuTemp) + " \u00B0C" : "") })
        if (si.gpuName || st.gpuTemp != null)
            r.push({ k: "GPU", v: (si.gpuName || "") + (st.gpuTemp != null ? (si.gpuName ? " \u00B7 " : "") + Math.round(st.gpuTemp) + " \u00B0C" : "") })
        if (si.kernel) r.push({ k: "Kernel", v: si.kernel })
        if (si.plasma) r.push({ k: "Plasma", v: si.plasma })
        if (st.sched) r.push({ k: "Scheduler", v: st.sched })
        if (st.ip || si.session)
            r.push({ k: trad("Network"), v: (st.ip || "") + (st.ip && si.session ? " \u00B7 " : "") + (si.session || "") })
        r.push({ k: trad("Uptime"), v: uptimeText(st.uptime || 0) })
        if (si.installed > 0) {
            let tage = Math.floor((Date.now() / 1000 - si.installed) / 86400)
            r.push({ k: trad("Installed"), v: new Date(si.installed * 1000).toLocaleDateString(Qt.locale(), Locale.ShortFormat)
                     + " \u00B7 " + tage + " " + (tage === 1 ? trad("day") : trad("days")) })
        }
        return r
    }
    StabilesModell { id: sysModell; quelle: win.sysRows }
    StabilesModell { id: detModell; quelle: win.inspRows(win.inspectorItem) }
    // Gewähltes Element für den Inspector : { kind, d } oder null (dann Systemübersicht)
    readonly property var inspectorItem: {
        var k = selectedKey
        if (k === "")
            return null
        var i
        if (k.indexOf("folder:") === 0) {
            for (i = 0; i < foldersModel.length; i++)
                if ("folder:" + foldersModel[i].path === k)
                    return { kind: "folder", d: foldersModel[i] }
            return null
        }
        var ds = fDisks
        for (i = 0; i < ds.length; i++)
            if (ds[i].mountpoint === k)
                return { kind: "disk", d: ds[i] }
        var ns = fNets
        for (i = 0; i < ns.length; i++)
            if (ns[i].mountpoint === k)
                return { kind: "net", d: ns[i] }
        var ps = fPrinters
        for (i = 0; i < ps.length; i++)
            if (ps[i].key === k)
                return { kind: "printer", d: ps[i] }
        return null
    }
    function inspStatus(it) {
        if (!it)
            return ""
        var d = it.d
        if (it.kind === "folder")
            return trad("Folder")
        if (it.kind === "disk")
            return d.isUnmounted === true ? trad("Not mounted") : (d.isOptical === true ? (d.freeText || "") : trad("Mounted"))
        if (it.kind === "net")
            return d.available === false ? trad("Offline") : trad("Connected")
        return (d.statusText || "").split(" \u00B7 ")[0]
    }
    function inspRows(it) {
        if (!it)
            return []
        var d = it.d, r = []
        if (it.kind === "folder") {
            r.push({ k: trad("Path"), v: d.path || "", m: true })
        } else if (it.kind === "disk") {
            if (d.fstype) r.push({ k: trad("File system"), v: d.fstype, m: true })
            if (d.mountpoint && d.mountpoint.charAt(0) === "/") r.push({ k: trad("Mount point"), v: d.mountpoint, m: true })
            if (d.device) r.push({ k: trad("Device"), v: d.device, m: true })
            if (d.total > 0 && d.isUnmounted === true)   // eingehängt : Größe und Freiraum stehen im Speicherblock
                r.push({ k: trad("Size"), v: taille(d.total), m: true })
            if (d.healthText) r.push({ k: trad("Health"), v: d.healthText, m: false })
        } else if (it.kind === "net") {
            r.push({ k: trad("Address"), v: d.mountpoint || "", m: true })
        } else {
            r.push({ k: trad("Status"), v: d.statusText || "", m: false })
            if (d.device) r.push({ k: trad("Connection"), v: d.device, m: false })
            if (d.uri && d.uri !== d.device) r.push({ k: trad("Address"), v: d.uri, m: true })
        }
        return r
    }
    function inspTemp(it) {   // Temperatur eines Laufwerks : Live-Sensor, sonst der Wert aus SMART ; "" ohne beides
        if (!it || it.kind !== "disk")
            return ""
        let t = win.tempsNow[it.d.device]
        if (t !== undefined)
            return Math.round(t.c) + " \u00B0C"
        const sm = smartFuer(it.d.device)
        return (sm && sm.temp !== null && sm.temp !== undefined) ? sm.temp + " \u00B0C" : ""
    }
    // ---- SMART über udisks2 (backend.smartInfo, ohne Passwort) : Inspector Modus B und Eigenschaften-Dialog
    property bool smartOffen: false   // Inspector : restliche SMART-Werte hinter « Details » auf-/zugeklappt
    function smartFuer(dev) {
        return dev ? ((backend && backend.smartInfo) ? backend.smartInfo : ({}))[dev] : undefined
    }
    function driveFuer(dev) {   // Modell, Firmware, Seriennummer, Bauart (backend.driveInfo) oder undefined, solange sie nicht gelesen sind
        return dev ? ((backend && backend.driveInfo) ? backend.driveInfo : ({}))[dev] : undefined
    }
    function artText(kind) {   // Bauart-Kürzel aus dem Backend -> Text für das Abzeichen hinter dem Typ
        // jede Bauart als eigenes trad("…") : nur so findet table_traductions() den Text
        switch (kind) {
        case "nvme": return trad("NVMe SSD")
        case "ssd": return trad("SATA SSD")
        case "hdd": return trad("HDD")
        case "usb-ssd": return trad("External SSD")
        case "usb-hdd": return trad("External HDD")
        case "usb-stick": return trad("USB stick")
        case "sd": return trad("SD card")
        case "emmc": return trad("eMMC")
        }
        return ""
    }
    function seriennummerMaske(s) {   // Anfang und Ende genügen zum Erkennen, der Rest bleibt verdeckt
        const n = s.length
        return n <= 6 ? "\u2022".repeat(n) : s.slice(0, 4) + "\u2022".repeat(Math.min(8, n - 6)) + s.slice(n - 2)
    }
    function smartGeeignet(d) {   // nur echte Laufwerke : kein Netzwerkort, kein optisches Laufwerk
        return d !== undefined && d !== null && d.isNetwork !== true && d.isOptical !== true && (d.device || "").indexOf("/dev/") === 0
    }
    function ganzzahl(n) {   // 14482 -> « 14.482 » (de) bzw. « 14,482 » (en), passend zu trDecimal
        return String(Math.round(n)).replace(/\\B(?=(\\d{3})+(?!\\d))/g, trDecimal === "," ? "." : ",")
    }
    function smartZustand(info) {
        if (!info || info.none)
            return ""
        return info.state === "fail" ? trad("Critical") : (info.state === "warn" ? trad("Warning") : trad("Good"))
    }
    function smartFarbe(info) {   // entsättigte Systemfarben statt der Schemafarben (Vivid Violet : « neutral » wäre violett)
        return (info && info.state === "fail") ? sysRed : ((info && info.state === "warn") ? sysOrange : sysGreen)
    }
    function smartGrund(g) {
        if (g === "fail:critical") return trad("The drive reports a critical error")
        if (g === "fail:spare") return trad("Spare capacity below the limit")
        if (g === "warn:temp") return trad("Temperature warning")
        if (g === "warn:sectors") return trad("Bad sectors")
        if (g === "warn:media") return trad("Media errors reported")
        if (g === "warn:life") return trad("Nearly worn out")
        if (g === "warn:test") return trad("Self-test failed")
        return g
    }
    function smartRows(info) {
        const r = []
        if (!info || info.none)
            return r
        if ((info.reasons || []).length > 0)
            r.push({ haupt: true, k: trad("Note"), v: info.reasons.map(smartGrund).join(", "), m: false })
        if (info.lifeUsed !== null && info.lifeUsed !== undefined)
            r.push({ haupt: true, k: trad("Wear"), v: info.lifeUsed + " %", m: true })
        if (info.spare !== null && info.spare !== undefined)
            r.push({ haupt: true, k: trad("Spare"), v: info.spare + " %" + (info.spareThresh !== null && info.spareThresh !== undefined
                                                                ? " (" + trad("limit {n} %").replace("{n}", info.spareThresh) + ")" : ""), m: true })
        if (info.hours !== null && info.hours !== undefined)
            r.push({ haupt: true, k: trad("Power-on time"), v: ganzzahl(info.hours) + " h", m: true })
        if (info.cycles !== null && info.cycles !== undefined)
            r.push({ k: trad("Power cycles"), v: ganzzahl(info.cycles), m: true })
        if (info.unsafe !== null && info.unsafe !== undefined)
            r.push({ k: trad("Unsafe shutdowns"), v: ganzzahl(info.unsafe), m: true })
        if (info.written !== null && info.written !== undefined)
            r.push({ k: trad("Data written"), v: taille(info.written), m: true })
        if (info.read !== null && info.read !== undefined)
            r.push({ k: trad("Data read"), v: taille(info.read), m: true })
        if (info.mediaErrors !== null && info.mediaErrors !== undefined)
            r.push({ haupt: info.mediaErrors > 0, k: trad("Media errors"), v: ganzzahl(info.mediaErrors), m: true })
        if (info.reallocated !== null && info.reallocated !== undefined)
            r.push({ haupt: info.reallocated > 0, k: trad("Reallocated sectors"), v: ganzzahl(info.reallocated), m: true })
        if (info.pending !== null && info.pending !== undefined)
            r.push({ haupt: info.pending > 0, k: trad("Pending sectors"), v: ganzzahl(info.pending), m: true })
        if (info.uncorrectable !== null && info.uncorrectable !== undefined)
            r.push({ haupt: info.uncorrectable > 0, k: trad("Uncorrectable sectors"), v: ganzzahl(info.uncorrectable), m: true })
        if (info.selftest)
            r.push({ k: trad("Self-test"), v: info.selftest === "success" ? trad("Passed")
                                             : (info.selftest === "inprogress" ? trad("Running") : trad("Failed")), m: false })
        return r
    }
    // Laufwerk im Inspector gewählt : SMART im Hintergrund anfordern (Backend drosselt auf einmal pro Minute)
    // SMART- und Laufwerksdaten holen, sobald der Inspector ein Laufwerk zeigt : bei neuer Auswahl und ebenso, wenn er erst
    // danach erscheint (Strg+I, breiter gezogenes Fenster) ; sonst bliebe « Reading SMART data… » stehen
    function inspectorLesen() {
        if (inspectorShown && inspectorItem !== null && inspectorItem.kind === "disk" && smartGeeignet(inspectorItem.d)) {
            backend.requestSmart(inspectorItem.d.device)
            backend.requestDriveInfo(inspectorItem.d.device)
        }
    }
    onInspectorItemChanged: inspectorLesen()
    onInspectorShownChanged: inspectorLesen()
    // Aushängen : nicht für das System selbst (« / », /boot, /home, /var …) und nicht für optische Laufwerke
    function aushaengbar(d) {
        return d.isUnmounted !== true && d.isOptical !== true && d.mountpoint.charAt(0) === "/"
            && !/^[/](boot|home|var|usr|opt|etc|nix)?([/]|$)/.test(d.mountpoint)
    }
    function inspActions(it) {
        if (!it)
            return []
        var d = it.d, a = []
        if (it.kind === "folder") {
            a.push({ a: "open", t: trad("Open"), i: "folder-open" })
            a.push({ a: "terminal", t: terminalLabel, i: backend.terminalIcon })
        } else if (it.kind === "disk") {
            if (d.isUnmounted === true)
                a.push({ a: "mount", t: trad("Mount"), i: "media-mount" })
            else if (d.mountpoint.charAt(0) === "/")
                a.push({ a: "open", t: trad("Open"), i: "folder-open" })
            if (aushaengbar(d))
                a.push({ a: "unmount", t: trad("Unmount"), i: "media-mount" })
            if (d.isUsb === true && d.isUnmounted !== true && d.mountpoint.charAt(0) === "/")
                a.push({ a: "eject", t: trad("Safely remove"), i: "media-eject" })
            if (d.isUnmounted !== true && d.mountpoint.charAt(0) === "/" && ((backend && backend.tools) ? backend.tools : ({})).analyze)
                a.push({ a: "analyze", t: trad("Analyze storage"), i: "filelight" })
            if (d.isOptical !== true)
                a.push({ a: "props", t: trad("Properties"), i: "document-properties" })
        } else if (it.kind === "net") {
            if (d.available !== false)
                a.push({ a: "open", t: trad("Open"), i: "folder-open" })
            a.push({ a: "props", t: trad("Properties"), i: "document-properties" })
        } else {
            if (d.scanner === true && backend.hasScanApp())
                a.push({ a: "scan", t: trad("Scan…"), i: "document-scan" })
            if (d.indicator !== true)
                a.push({ a: "props", t: trad("Properties"), i: "document-properties" })
            let mod = settingsModuleFor(d)
            if (mod !== "" && backend.hasSettings(mod))
                a.push({ a: "settings", t: trad("Settings"), i: "configure" })
        }
        return a
    }
    function inspRun(a, it) {
        if (!it)
            return
        var d = it.d
        if (a === "open")
            backend.openFolder(it.kind === "folder" ? d.path : d.mountpoint)
        else if (a === "terminal")
            backend.openTerminal(d.path)
        else if (a === "mount")
            backend.mountDevice(d.device)
        else if (a === "unmount")
            backend.unmountDevice(d.device, d.label)
        else if (a === "eject")
            backend.ejectDevice(d.device, d.label)
        else if (a === "analyze")
            backend.launchTool("analyze", d.mountpoint)
        else if (a === "props")
            it.kind === "printer" ? showPrinter(d) : showProps(d)
        else if (a === "scan")
            backend.launchApp("skanpage")
        else if (a === "settings")
            backend.openSettings(settingsModuleFor(d))
    }
    // « Mit File Explorer öffnen » für lokale Pfade (eingestellter Dateimanager, siehe standard_dateimanager()) ;
    // Netzwerkadressen (smb://, sftp://) öffnet openFolder über Dolphin bzw. xdg-open : dort nur « Öffnen »
    function openLabel(pfad) {
        return (pfad || "").charAt(0) === "/" ? trad("Open with {app}").replace("{app}", backend.fileManagerName) : trad("Open")
    }
    function openIcon(pfad) {
        return (pfad || "").charAt(0) === "/" ? backend.fileManagerIcon : "folder-open"
    }
    // « In Kitty öffnen » bzw. « Im Terminal öffnen » (eingestelltes Terminal, siehe standard_terminal())
    readonly property string terminalLabel: (backend && backend.terminalName) ? trad("Open in {app} terminal").replace("{app}", backend.terminalName.charAt(0).toUpperCase() + backend.terminalName.slice(1))
                                                                              : trad("Open in terminal")
    // Anzahl der sichtbaren Elemente im Hauptbereich (steht in der Kopfkarte der Seitenleiste)
    readonly property int itemCount: (win.foldersCollapsed || !win.foldersShown ? 0 : fFolders.length) + (win.disksCollapsed || !win.disksShown ? 0 : fDisks.length) + (win.netCollapsed || !win.netShown ? 0 : fNets.length) + (win.printersCollapsed || !win.printersShown ? 0 : fPrinters.length)
    readonly property string itemCountText: itemCount === 1 ? trad("1 item") : trad("{n} items").replace("{n}", itemCount)
    // Issue #6 : Marke und Modell des Rechners (DMI, pc_modell) ; leer, wenn nichts Brauchbares gemeldet wird
    readonly property bool showPcModel: backend ? backend.showPcModel : true   // Einstellung (Issue #6)
    readonly property string pcModel: showPcModel ? (sysInfoNow.model || "") : ""
    // Eine flache Liste aller sichtbaren Zeilen (Kopf, Pin, Hinweis, Baumknoten) ; hängt an allem, was sie liest
    readonly property var sidebarRows: {
        var rows = []
        rows.push({ type: "head", key: "quick", selKey: "head:quick", label: trad("Quick access"), icon: "starred-symbolic",
                    collapsed: quickCollapsed, canAdd: true })
        var ps = win.pinsNow
        if (!quickCollapsed) {
            for (let i = 0; i < ps.length; i++)
                rows.push({ type: "pin", selKey: "pin:" + ps[i].path, path: ps[i].path, label: ps[i].label, icon: ps[i].icon,
                            exists: ps[i].exists, pinIndex: i, pinCount: ps.length })
            if (ps.length === 0)
                rows.push({ type: "hint" })
        }
        rows.push({ type: "head", key: "pc", selKey: "head:pc", label: customName !== "" ? customName : trad("This PC"), icon: "computer", collapsed: pcCollapsed })
        if (!pcCollapsed) {
            let ds = fDisks
            for (let j = 0; j < ds.length; j++) {
                let d = ds[j]
                if (d.mountpoint.charAt(0) !== "/" || d.isUnmounted === true || d.isOptical === true) {
                    // Nicht eingehängte Laufwerke : gedimmte Zeile ohne Pfad (nicht anheften) ; driveKey = ihre Karte
                    if (d.isUnmounted === true && d.isOptical !== true)
                        rows.push({ type: "node", selKey: "node:" + d.mountpoint, parentKey: "head:pc", path: "", label: d.label, icon: d.icon,
                                    depth: 0, open: false, expandable: false, loading: false, drive: true, unmounted: true, device: d.device, driveKey: d.mountpoint })
                    continue
                }
                let idx = rows.length
                addNode(rows, backend.displayPath(d.mountpoint), d.label, d.icon, 0, true, "head:pc")
                // Kapazitätsbalken und Größe unter dem Namen ; Auswerfen nur bei Wechselmedien
                Object.assign(rows[idx], { drive: true, frac: d.total > 0 ? d.used / d.total : 0, size: taille(d.total),
                                           removable: d.isUsb === true, device: d.device, driveKey: d.mountpoint,
                                           canUnmount: aushaengbar(d) })
            }
        }
        return rows
    }
    StabilesModell {
        id: seitenModell
        quelle: win.sidebarRows
        felder: "type,selKey"
        onVorUmbau: if (sideList.contentY > 0) win.keepSideScroll(function() {})   // Laufwerk ein-/ausgesteckt : nicht nach oben springen
    }
    // hasKids : Antwort der Vorabprüfung des Elternordners (true = hat Unterordner oder unbekannt). Ist der Ordner selbst
    // schon gelesen, gilt dessen Liste ; so zeigt nur ein Ordner mit echten Unterordnern den Pfeil.
    function addNode(rows, path, label, icon, depth, hasKids, parentKey) {
        var open = treeOpen[path] === true
        var kids = treeKids[path]
        rows.push({ type: "node", selKey: "node:" + path, parentKey: parentKey, path: path, label: label, icon: icon, depth: depth, open: open,
                    expandable: kids !== undefined ? kids.length > 0 : hasKids !== false,
                    loading: open && kids === undefined })
        if (open && kids !== undefined)
            for (let i = 0; i < kids.length; i++)
                addNode(rows, kids[i].path, kids[i].name, "folder", depth + 1, kids[i].hasKids, "node:" + path)
    }
    // Laufwerks-Wurzeln gleich lesen, damit auch ein leerer Stick keinen unnötigen Pfeil zeigt
    function probeRoots() {
        var ds = ((backend && backend.disks) ? backend.disks : [])
        for (let j = 0; j < ds.length; j++) {
            let d = ds[j]
            if (d.mountpoint.charAt(0) !== "/" || d.isUnmounted === true || d.isOptical === true)
                continue
            let pth = backend.displayPath(d.mountpoint)
            if (treeKids[pth] === undefined)
                backend.listDirs(pth)
        }
    }
    // schnellzugriff : ist dieser Pfad angeheftet? (liest pinsNow, daher reagieren Menütexte sofort)
    function isPinned(path) {
        var k = path.length > 1 ? path.replace(/[/]+$/, "") : path
        var ps = win.pinsNow
        for (let i = 0; i < ps.length; i++) {
            let q = ps[i].path
            if ((q.length > 1 ? q.replace(/[/]+$/, "") : q) === k)
                return true
        }
        return false
    }
    // rateMini : Durchsatz so knapp wie möglich (« 812B », « 2,4K », « 1,1G »), z. B. für den Netz-Chip in der Systemübersicht
    function rateMini(n) {
        var u = ["B", "K", "M", "G"], i = 0
        if (!(n > 0))
            n = 0
        while (n >= 1024 && i < 3) { n /= 1024; i++ }
        return (i === 0 ? Math.round(n) : n.toFixed(1)).toString().replace(".", trDecimal) + u[i]
    }
    // rateShort : Durchsatz für die Laufwerkskarten : unter 1 MB/s ganze KB/s (auch « 0 KB/s »), darüber MB/s bzw. GB/s mit einer Nachkommastelle
    function rateShort(n) {
        if (!(n > 0))
            return "0 " + trad("KB/s")
        var kb = n / 1024
        if (kb < 1023.5)
            return Math.round(kb).toString() + " " + trad("KB/s")
        var mb = kb / 1024
        if (mb < 1023.95)
            return mb.toFixed(1).replace(".", trDecimal) + " " + trad("MB/s")
        return (mb / 1024).toFixed(1).replace(".", trDecimal) + " " + trad("GB/s")
    }
    // rateText : Durchsatz lesbar (B/s … GB/s)
    function rateText(n) {
        var u = [trad("B/s"), trad("KB/s"), trad("MB/s"), trad("GB/s")], i = 0
        while (n >= 1024 && i < 3) { n /= 1024; i++ }
        return (i === 0 ? Math.round(n) : n.toFixed(1)).toString().replace(".", trDecimal) + " " + u[i]
    }
    function taille(n) {
        var g = n / 1073741824
        if (Math.round(g * 10) / 10 < 1024)
            return g.toFixed(1).replace(".", trDecimal) + " " + trad("GB")
        var t = g / 1024
        return t.toFixed(t < 10 ? 2 : (t < 100 ? 1 : 0)).replace(".", trDecimal) + " " + trad("TB")
    }
    // Tastatur : Die Pfeiltasten bewegen die Auswahl durch ALLE Bereiche : Ordner, Laufwerke, Netzwerkorte, Drucker und Geräte
    // im Hauptfenster sowie durch die Seitenleiste. « Links » in der ersten Spalte wechselt in die Seitenleiste, « Rechts »
    // auf einem Eintrag ohne Unterordner (oder Tab) zurück. In der Seitenleiste klappt « Rechts » einen Ordner auf, « Links »
    // klappt zu bzw. springt zum übergeordneten Ordner. Enter öffnet, Leertaste klappt auf/zu, Pos1/Ende springen an den
    // Anfang/das Ende, F5 aktualisiert, Esc hebt die Auswahl auf, Strg+C kopiert den Pfad. Das Element unten hat nur Fokus,
    // solange kein Dialog/Menü offen ist.
    property string navZone: "main"      // wohin die Pfeiltasten wirken : "main", "sidebar" oder "ribbon" (Tab-Kette)
    property string lastMainKey: ""      // zuletzt gewählter Eintrag im Hauptfenster (Rückkehr aus der Seitenleiste)
    readonly property bool sidebarUsable: quickShown && sidebarRows.length > 0

    // Sichtbare Bereiche des Hauptfensters in Anzeigereihenfolge, je mit Spaltenzahl und Einträgen
    function navUnique(items) {   // doppelte Schlüssel überspringen (z. B. zwei Ordnerkarten mit gleichem Pfad)
        var seen = {}, out = []
        for (let i = 0; i < items.length; i++)
            if (!seen[items[i].key]) {
                seen[items[i].key] = true
                out.push(items[i])
            }
        return out
    }
    function navSections() {
        var res = []
        if (disksShown && !disksCollapsed && fDisks.length > 0)
            res.push({ cols: cardCols, items: navUnique(fDisks.map(function(d) { return { key: d.mountpoint, kind: "disk", e: d } })) })
        if (netShown && !netCollapsed && fNets.length > 0)
            res.push({ cols: cardCols, items: navUnique(fNets.map(function(d) { return { key: d.mountpoint, kind: "net", e: d } })) })
        if (foldersShown && !foldersCollapsed && fFolders.length > 0)
            res.push({ cols: ordnerKlappeGrid.columns, items: navUnique(fFolders.map(function(f) { return { key: "folder:" + f.path, kind: "folder", e: f } })) })
        if (printersShown && !printersCollapsed && fPrinters.length > 0)
            res.push({ cols: devCols, items: navUnique(fPrinters.map(function(p) { return { key: p.key, kind: "printer", e: p } })) })
        return res
    }
    function navFind(secs, key) {
        for (let s = 0; s < secs.length; s++)
            for (let i = 0; i < secs[s].items.length; i++)
                if (secs[s].items[i].key === key)
                    return { s: s, i: i }
        return null
    }
    function navEntry(key) {
        var secs = navSections()
        var pos = navFind(secs, key)
        return pos === null ? null : secs[pos.s].items[pos.i]
    }
    function moveMain(dx, dy) {
        var secs = navSections()
        var pos = navFind(secs, selectedKey)
        if (pos === null) {   // noch nichts gewählt : « Links » geht in die Seitenleiste, alles andere wählt den ersten Eintrag
            if (dx < 0 && sidebarUsable)
                enterSidebar()
            else if (secs.length > 0)
                selectedKey = secs[0].items[0].key
            return
        }
        var items = secs[pos.s].items
        var cols = Math.max(1, secs[pos.s].cols)
        var i = pos.i
        var col = i % cols
        var ts = pos.s
        var target = -1
        if (dx !== 0) {
            if (dx < 0 && col === 0 && sidebarUsable) {
                enterSidebar()
                return
            }
            let j = i + dx
            if (j >= 0 && j < items.length) {
                target = j
            } else if (j < 0 && pos.s > 0) {
                ts = pos.s - 1
                target = secs[ts].items.length - 1
            } else if (j >= items.length && pos.s < secs.length - 1) {
                ts = pos.s + 1
                target = 0
            }
        } else if (dy > 0) {
            if (i + cols < items.length) {
                target = i + cols
            } else if (pos.s < secs.length - 1) {   // erste Zeile des nächsten Bereichs, nach Möglichkeit gleiche Spalte
                ts = pos.s + 1
                target = Math.min(col, Math.max(1, secs[ts].cols) - 1, secs[ts].items.length - 1)
            }
        } else if (dy < 0) {
            if (i - cols >= 0) {
                target = i - cols
            } else if (pos.s > 0) {   // letzte Zeile des vorigen Bereichs
                ts = pos.s - 1
                let pn = secs[ts].items.length
                let pc = Math.max(1, secs[ts].cols)
                target = Math.min(Math.floor((pn - 1) / pc) * pc + Math.min(col, pc - 1), pn - 1)
            }
        }
        if (target >= 0)
            selectedKey = secs[ts].items[target].key
    }
    // Sektionsköpfe des Hauptbereichs : eigener Abschnitt der Tab-Kette (Hauptbereich -> Köpfe -> Seitenleiste -> Ribbon …)
    function sectionStops() {
        return [hdrDisks, hdrNet, hdrFolders, hdrPrinters].filter(function(h) { return h.parent.visible })
    }
    function enterSections(vorwaerts) {
        const s = sectionStops()
        if (s.length === 0) {
            keyHandler.forceActiveFocus()
            if (!vorwaerts)
                enterMain()
            else if (sidebarUsable)
                enterSidebar()
            else
                enterRibbon(true)
            return
        }
        navZone = "sections"
        s[vorwaerts ? 0 : s.length - 1].knopf.forceActiveFocus(Qt.TabFocusReason)
    }
    function sectionMove(von, richtung) {
        const s = sectionStops()
        const i = s.indexOf(von) + richtung
        if (i >= 0 && i < s.length) {
            s[i].knopf.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        if (i < 0) {   // rückwärts : erst durch den Inspector der gewählten Karte
            navZone = "main"
            if (enterInspector(false))
                return
        }
        keyHandler.forceActiveFocus()
        if (i < 0)
            enterMain()
        else if (sidebarUsable)
            enterSidebar()
        else
            enterRibbon(true)
    }
    function enterSidebar() {
        if (!sidebarUsable)
            return
        if (selectedKey !== "")
            lastMainKey = selectedKey
        selectedKey = ""
        navZone = "sidebar"
        sideSetSel(sideIndexOfKey(sideSelKey) >= 0 ? sideSelKey : sideNavRows()[0].selKey)
    }
    // Fokus von den Fensterknöpfen zurück : vorwärts in den Hauptbereich, rückwärts in die Seitenleiste (wenn vorhanden)
    // in die Fensterknöpfe : vorwärts der erste, rückwärts der letzte ; ohne eigene Knöpfe (Systemrahmen) weiter zum nächsten Ziel
    function focusWinButtons(vorwaerts) {
        const n = winBtnRep.count
        const b = (!sysDeko && n > 0) ? winBtnRep.itemAt(vorwaerts ? 0 : n - 1) : null
        if (b) {
            b.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        if (vorwaerts) {
            keyHandler.forceActiveFocus()
            enterMain()
        } else {
            enterRibbon(false)
        }
    }
    function leaveWinButtons(vorwaerts) {
        if (!vorwaerts && ribbonStops().length > 0) {   // Rücktab vom ersten Fensterknopf : zurück ins Ribbon
            enterRibbon(false)
            return
        }
        keyHandler.forceActiveFocus()
        if (!vorwaerts && sidebarUsable)
            enterSidebar()
        else
            enterMain()
    }
    // Tab-Kette des Ribbons : sichtbare, bedienbare Knöpfe und Kästchen in Anzeigereihenfolge (mit « Configure DriveDeck »),
    // dann der Inspector-Schalter
    // (ohne verschachtelte Funktion : eine innere function schaltet bei qmllint die Prüfung « unqualified » für die ganze Datei ab)
    function ribbonStops() {
        const out = []
        const stapel = [ribbonCompact ? compactRow : ribbonRow, pillen]
        while (stapel.length > 0) {   // Tiefensuche in Anzeigereihenfolge
            const it = stapel.shift()
            const kinder = []
            for (let i = 0; i < it.children.length; i++) {
                const c = it.children[i]
                if (!c.visible)
                    continue
                if (c.ribbonStop === true) {
                    if (c.enabled && c.usable !== false)
                        kinder.push({ stop: c })
                } else {
                    kinder.push(c)
                }
            }
            // Halte direkt übernehmen, Container davor in Reihenfolge weiter durchsuchen
            for (let k = kinder.length - 1; k >= 0; k--)
                stapel.unshift(kinder[k])
            while (stapel.length > 0 && stapel[0].stop !== undefined)
                out.push(stapel.shift().stop)
        }
        const t = sysDeko ? barInspToggle : inspToggle   // Inspector-Schalter : im Titelband bzw. am Ende der Leiste
        if (t.visible)
            out.push(t)
        return out
    }
    function focusRibbonStop(c) {
        navZone = "ribbon"
        c.forceActiveFocus(Qt.TabFocusReason)
        if (c.pille === true) {   // Anzeige-Pillen stehen oben im Hauptbereich
            (scroll.contentItem as Flickable).contentY = 0
            return
        }
        if (c === inspToggle || c === barInspToggle || ribbonCompact)
            return
        const x = c.mapToItem(ribbonRow, 0, 0).x   // verdeckten Knopf ins Bild schieben (schmales Fenster : Ribbon scrollt)
        if (x < ribbonFlick.contentX)
            ribbonFlick.contentX = Math.max(0, x - 8)
        else if (x + c.width > ribbonFlick.contentX + ribbonFlick.width)
            ribbonFlick.contentX = Math.min(ribbonFlick.contentWidth - ribbonFlick.width, x + c.width + 8 - ribbonFlick.width)
    }
    function enterRibbon(vorwaerts) {
        const s = ribbonStops()
        if (s.length === 0)
            focusWinButtons(true)
        else
            focusRibbonStop(vorwaerts ? s[0] : s[s.length - 1])
    }
    function ribbonMove(von, richtung) {
        const s = ribbonStops()
        const i = s.indexOf(von) + richtung
        if (i >= s.length) {
            focusWinButtons(true)
        } else if (i < 0) {
            keyHandler.forceActiveFocus()
            if (sidebarUsable)
                enterSidebar()
            else
                enterSections(false)
        } else {
            focusRibbonStop(s[i])
        }
    }
    function enterMain() {
        navZone = "main"
        var secs = navSections()
        if (selectedKey !== "" && navFind(secs, selectedKey) !== null)
            return   // die Auswahl steht noch (zurück aus Inspector oder Köpfen)
        if (secs.length > 0)
            selectedKey = (lastMainKey !== "" && navFind(secs, lastMainKey) !== null) ? lastMainKey : secs[0].items[0].key
    }
    function netzWeg(d) {   // Freigabe antwortet nicht : derselbe Hinweis für Maus und Tastatur
        msgDialog.title = trad("Location unavailable")
        msgLabel.text = trad("“{name}” is not responding. Check that it is turned on and connected to the network.").replace("{name}", d.label)
        msgDialog.open()
    }
    function activateMain() {
        var it = navEntry(selectedKey)
        if (it === null)
            return
        if (it.kind === "folder") {
            backend.openFolder(it.e.path)
        } else if (it.kind === "net" && it.e.available === false) {
            netzWeg(it.e)
        } else if (it.kind === "disk" || it.kind === "net") {
            barRoot.runCmd("open")
        } else if (it.e.scanner === true) {   // wie der Doppelklick auf die Karte
            backend.launchApp("skanpage")
        } else if (!it.e.indicator) {
            showPrinter(it.e)
        } else {
            let m = settingsModuleFor(it.e)
            if (m !== "" && ((backend && backend.hasSettings) ? backend.hasSettings(m) : false))
                backend.openSettings(m)
        }
    }
    // ---- Seitenleiste
    function sideNavRows() { return sidebarRows.filter(function(r) { return r.type !== "hint" }) }
    function sideIndexOfKey(key) {
        var rs = sideNavRows()
        for (let i = 0; i < rs.length; i++)
            if (rs[i].selKey === key)
                return i
        return -1
    }
    function keyHandlerName() {
        if (navZone === "sidebar" && sidebarUsable) {
            let r = sideCurrent()
            return (r !== null && r.label) ? r.label : trad("Quick access")
        }
        var it = navEntry(selectedKey)
        return (it !== null && it.e && it.e.label) ? it.e.label : win.title
    }
    function sideCurrent() {
        var i = sideIndexOfKey(sideSelKey)
        return i < 0 ? null : sideNavRows()[i]
    }
    function sideSetSel(key) {
        sideSelKey = key
        selectedKey = ""
        var rs = sidebarRows
        for (let i = 0; i < rs.length; i++)
            if (rs[i].selKey === key) {
                selectedKey = rs[i].driveKey || ""   // Laufwerk : der Inspector zeigt es wie nach einem Klick auf die Karte
                sideList.positionViewAtIndex(i, ListView.Contain)
                break
            }
    }
    function sideMove(d) {
        var rs = sideNavRows()
        if (rs.length === 0)
            return
        var i = sideIndexOfKey(sideSelKey)
        var n = i < 0 ? (d > 0 ? 0 : rs.length - 1) : Math.max(0, Math.min(rs.length - 1, i + d))
        sideSetSel(rs[n].selKey)
    }
    function toggleHead(key) {
        keepSideScroll(function() {
            if (key === "quick")
                quickCollapsed = !quickCollapsed
            else
                pcCollapsed = !pcCollapsed
        })
    }
    function sideRight() {
        var r = sideCurrent()
        if (r === null) {
            sideMove(1)
        } else if (r.type === "head") {
            if (r.collapsed)
                toggleHead(r.key)
            else
                sideMove(1)
        } else if (r.type === "node") {
            if (r.open)
                sideMove(1)
            else if (r.expandable)
                toggleNode(r.path)
            else
                enterMain()
        } else {
            enterMain()
        }
    }
    function sideLeft() {
        var r = sideCurrent()
        if (r === null)
            return
        if (r.type === "head") {
            if (!r.collapsed)
                toggleHead(r.key)
        } else if (r.type === "node") {
            if (r.open)
                toggleNode(r.path)
            else
                sideSetSel(r.parentKey)
        } else if (r.type === "pin") {
            sideSetSel("head:quick")
        }
    }
    function sideActivate(nurAufklappen) {
        var r = sideCurrent()
        if (r === null)
            return
        if (r.type === "head")
            toggleHead(r.key)
        else if (r.type === "node" && nurAufklappen)
            toggleNode(r.path)
        else if (r.path || r.driveKey)
            backend.openFolder(r.path || r.driveKey)   // nicht eingehängt : einhängen und öffnen, wie auf der Karte
    }
    property var lastRevealed: null   // zuletzt gewählte Karte (Streifen, Issue #7) ; neu aufgebaut : navSel fehlt dann
    // Der Streifen nimmt der Liste Höhe : nur nachrücken, wenn er die gewählte Karte unten angeschnitten hat ; wer
    // weggescrollt hat, bleibt, wo er ist
    function revealAfterStrip() {
        const fl = scroll.contentItem as Flickable
        const it = win.lastRevealed
        if (!fl || !it || it.navSel !== true || infoStrip.height <= 0)
            return
        var y = it.mapToItem(fl.contentItem, 0, 0).y
        var drueber = y + it.height + 10 - (fl.contentY + fl.height)
        if (y >= fl.contentY && drueber > 0 && drueber <= infoStrip.height + 10)
            revealItem(it)
    }
    // Hält den gewählten Eintrag im sichtbaren Bereich des Hauptfensters (Aufruf aus den Karten, wenn sie gewählt werden)
    function revealItem(it) {
        const fl = scroll.contentItem as Flickable
        if (!fl || fl.contentY === undefined || !fl.contentItem)
            return
        win.lastRevealed = it
        var y = it.mapToItem(fl.contentItem, 0, 0).y
        var oben = y - 60   // Platz für die Überschrift des Bereichs über der ersten Zeile ; ganz oben bleibt es bei 0
        var unten = y + it.height + 10
        if (oben < fl.contentY)
            fl.contentY = Math.max(0, oben)
        else if (unten > fl.contentY + fl.height)
            fl.contentY = Math.min(Math.max(0, fl.contentHeight - fl.height), unten - fl.height)
    }
    function copyTargetPath() {
        if (navZone === "sidebar" && sidebarUsable) {
            let r = sideCurrent()
            return (r !== null && r.path) ? r.path : ""
        }
        var it = navEntry(selectedKey)
        if (it === null)
            return ""
        if (it.kind === "folder")
            return it.e.path
        return (it.kind === "disk" || it.kind === "net") && it.e.mountpoint.charAt(0) === "/" ? it.e.mountpoint : ""
    }
    signal menueFuer(string key)   // die gewählte Karte öffnet ihr Kontextmenü
    function kontextMenue() {
        if (navZone !== "sidebar" || !sidebarUsable) {
            if (navEntry(selectedKey) !== null)
                menueFuer(selectedKey)
            return
        }
        const r = sideCurrent()
        if (r === null)
            return
        const an = sideList.itemAtIndex(sidebarRows.findIndex(function(x) { return x.selKey === r.selKey })) || sideList
        if (r.type === "head") {
            if (r.key === "pc")
                nameMenuL.openMenu(null, an)
        } else if (r.path || r.driveKey) {
            rowMenuL.openMenu({ "t": r }, an)
        }
    }
    // Tab-Kette des Inspectors : Aktionen, « SMART lesen… », « Details » ; nur mit einem gewählten Element
    property string inspFokusName: ""
    function inspStops() {
        if (!inspectorShown || inspectorItem === null)
            return []
        const out = [], stapel = [detCol]
        while (stapel.length > 0) {   // Tiefensuche in Anzeigereihenfolge
            const it = stapel.shift()
            if (!it.visible)
                continue
            if (it.inspStop === true) {
                if (it.enabled)
                    out.push(it)
                continue
            }
            for (let i = it.children.length - 1; i >= 0; i--)
                stapel.unshift(it.children[i])
        }
        return out
    }
    function inspFokus(b) {
        navZone = "inspector"
        inspFokusName = b.objectName
        b.forceActiveFocus(Qt.TabFocusReason)
        const fl = inspScroll.contentItem as Flickable   // verdeckten Knopf ins Bild rollen
        if (!fl)
            return
        const y = b.mapToItem(fl.contentItem, 0, 0).y
        if (y < fl.contentY)
            fl.contentY = Math.max(0, y - 12)
        else if (y + b.height + 12 > fl.contentY + fl.height)
            fl.contentY = Math.max(0, y + b.height + 12 - fl.height)
    }
    function enterInspector(vorwaerts) {   // false : es gibt dort nichts zu bedienen
        const s = inspStops()
        if (s.length === 0)
            return false
        inspFokus(vorwaerts ? s[0] : s[s.length - 1])
        return true
    }
    function inspMove(von, richtung) {
        const s = inspStops(), i = s.indexOf(von) + richtung
        if (i >= 0 && i < s.length) {
            inspFokus(s[i])
        } else if (i < 0) {
            inspVerlassen()
        } else {
            keyHandler.forceActiveFocus()
            enterSections(true)
        }
    }
    function inspVerlassen() {   // zurück zur gewählten Karte
        keyHandler.forceActiveFocus()
        enterMain()
    }
    // Die Knöpfe entstehen bei jeder Änderung des Laufwerks neu (ausgehängt, eingehängt) : der Fokus bleibt in der Kette
    function inspFokusPruefen() {
        if (navZone !== "inspector" || dialogOffen)
            return
        const s = inspStops()
        for (const b of s)
            if (b.activeFocus)
                return
        for (const b of s)
            if (b.objectName === inspFokusName) {
                inspFokus(b)
                return
            }
        if (s.length > 0)
            inspFokus(s[0])
        else
            inspVerlassen()
    }
    function handleKey(ev) {
        var seite = navZone === "sidebar" && sidebarUsable
        var strg = (ev.modifiers & Qt.ControlModifier) !== 0
        if (ev.key === Qt.Key_F5) {
            backend.refreshAll()
        } else if (ev.key === Qt.Key_Tab) {
            // Tab-Reihenfolge : Hauptbereich -> Inspector (mit gewähltem Element) -> Sektionsköpfe -> Seitenleiste -> Ribbon (mit Einstellungen und Inspector-Knopf)
            // -> Fensterknöpfe -> Hauptbereich
            if (seite)
                enterRibbon(true)
            else if (!enterInspector(true))
                enterSections(true)   // Hauptbereich -> (Inspector) -> Sektionsköpfe -> Seitenleiste
        } else if (ev.key === Qt.Key_Backtab) {
            if (seite)
                enterSections(false)
            else
                focusWinButtons(false)
        } else if (ev.key === Qt.Key_Return || ev.key === Qt.Key_Enter) {
            if (seite)
                sideActivate(false)
            else
                activateMain()
        } else if (ev.key === Qt.Key_Space) {
            if (seite)
                sideActivate(true)
            else
                return
        } else if (ev.key === Qt.Key_Escape) {
            selectedKey = ""
            if (seite) {
                sideSelKey = ""
                navZone = "main"
            }
        } else if (ev.key === Qt.Key_Left) {
            seite ? sideLeft() : moveMain(-1, 0)
        } else if (ev.key === Qt.Key_Right) {
            seite ? sideRight() : moveMain(1, 0)
        } else if (ev.key === Qt.Key_Up) {
            seite ? sideMove(-1) : moveMain(0, -1)
        } else if (ev.key === Qt.Key_Down) {
            seite ? sideMove(1) : moveMain(0, 1)
        } else if (ev.key === Qt.Key_Home || ev.key === Qt.Key_End) {
            let ende = ev.key === Qt.Key_End
            if (seite) {
                let rs = sideNavRows()
                if (rs.length > 0)
                    sideSetSel(rs[ende ? rs.length - 1 : 0].selKey)
            } else {
                let secs = navSections()
                if (secs.length > 0) {
                    let sec = secs[ende ? secs.length - 1 : 0]
                    selectedKey = sec.items[ende ? sec.items.length - 1 : 0].key
                }
            }
        } else if (ev.key === Qt.Key_Menu || (ev.key === Qt.Key_F10 && (ev.modifiers & Qt.ShiftModifier) !== 0)) {
            kontextMenue()
        } else if (ev.key === Qt.Key_C && strg) {
            let pfad = copyTargetPath()
            if (pfad !== "")
                backend.copyPath(pfad)
        } else {
            ev.accepted = false
            return
        }
        ev.accepted = true
    }
    // irgendein Dialog steht über dem Fenster : die Kürzel öffnen dann keinen zweiten darüber
    readonly property bool dialogOffen: renameDialog.visible || smartDialog.visible || msgDialog.visible || trimDialog.visible || adminUnmountDialog.visible
                                        || propsDialogLoader.offen || addNetDialogLoader.offen || printerDialogLoader.offen
                                        || aboutDialogLoader.offen || settingsDialogLoader.offen || schwelleLoader.offen
    // Globale Kürzel : Strg+Q beendet (über close, damit onClosing Größe und Zustand speichert), F2 benennt das Programm um
    Shortcut {
        sequence: "Ctrl+Q"
        context: Qt.ApplicationShortcut
        onActivated: win.beenden()
    }
    Shortcut {
        sequence: "Ctrl+I"
        context: Qt.ApplicationShortcut
        enabled: win.wideLayout
        onActivated: win.inspectorWanted = !win.inspectorWanted
    }
    Shortcut {   // Einstellungen (wie in KDE- und macOS-Programmen)
        sequence: "Ctrl+,"
        context: Qt.ApplicationShortcut
        enabled: !win.dialogOffen
        onActivated: win.openSettings()
    }
    Shortcut {
        sequence: "F2"
        context: Qt.ApplicationShortcut
        enabled: !win.dialogOffen
        onActivated: renameDialog.open()
    }
    Item {
        id: keyHandler
        width: 0
        height: 0
        focus: true
        Keys.onPressed: function(event) { win.handleKey(event) }
        // Screenreader : der gewählte Eintrag (Hauptbereich oder Seitenleiste), sonst der Bereich selbst
        Accessible.role: Accessible.List
        Accessible.name: win.keyHandlerName()
    }
    // Selten gebrauchte Dialoge und das Systemdaten-Fenster liegen in Loadern : erst beim ersten Öffnen erzeugen (synchron,
    // das Objekt steht danach sofort bereit) ; so kostet der Programmstart nur den Hauptbereich.
    function lazy(l) {
        l.active = true
        return l.item
    }
    function showPrinter(d) {
        const dlg = lazy(printerDialogLoader)
        dlg.info = d
        dlg.open()
    }
    function showProps(d) {
        propsDisk = d
        const echt = smartGeeignet(d)
        if (echt) {
            backend.requestSmart(d.device)
            backend.requestDriveInfo(d.device)
        }
        const dlg = lazy(propsDialogLoader)
        if (d.isUsb === true)
            dlg.umbenennenVorbereiten(d.rawLabel || "")
        // Modell und Seriennummer sind meist schon da (Auswahl im Inspector) ; sonst höchstens 250 ms warten : der Dialog
        // erscheint so fertig und wächst nicht nachträglich um den Kasten « Drive »
        if (echt && driveFuer(d.device) === undefined)
            propsWarten.restart()
        else
            dlg.open()
    }
    Timer {
        id: propsWarten
        interval: 250
        onTriggered: lazy(propsDialogLoader).open()
    }
    Connections {
        target: backend
        function onDriveInfoChanged() {
            if (propsWarten.running && win.driveFuer(win.propsDisk.device || "") !== undefined) {
                propsWarten.stop()
                lazy(propsDialogLoader).open()
            }
        }
    }

    Loader {   // Eigenschaften eines Laufwerks : entsteht erst beim ersten Öffnen (schnellerer Start), bleibt danach erhalten
        id: propsDialogLoader
        active: false
        // « as QQC2.Dialog », nicht Popup : der Plasma-Stil liefert Dialog und Popup als getrennte Typen (nur die Vorlage ist gemeinsam)
        readonly property bool offen: item !== null && (item as QQC2.Dialog) !== null && (item as QQC2.Dialog).visible
        sourceComponent: QQC2.Dialog {
            id: propsDialog
            function umbenennenVorbereiten(name) {   // USB-Datenträger : Feld für den neuen Namen vorbelegen
                renameField.initial = name
                renameField.text = name
            }
            modal: true
            anchors.centerIn: QQC2.Overlay.overlay
            title: win.trad("Properties of {name}").replace("{name}", win.tipPlain(win.propsDisk.label || ""))
            width: Math.min(Math.round(460 * win.fontGrow), win.width - 2 * Kirigami.Units.gridUnit)   // wächst mit der Schrift wie die Einstellungen
            // höher als das Fenster wird der Dialog nie : der Inhalt scrollt (kleinstes Fenster 800 × 520)
            height: Math.min(implicitHeight, win.height - 2 * Kirigami.Units.gridUnit)
            padding: Kirigami.Units.gridUnit   // mit einem ScrollView als Inhalt lässt der Stil den Rand weg : so breit wie vorher
            standardButtons: QQC2.Dialog.Close
            property bool serieZeigen: false   // Seriennummer sichtbar : bei jedem Öffnen wieder verdeckt
            onAboutToShow: serieZeigen = false
            // Laufwerksdaten (Modell, Firmware, Seriennummer, Bauart) ; undefined, solange sie nicht gelesen sind
            readonly property var drive: win.driveFuer(win.propsDisk.device || "")
            readonly property bool driveDa: win.smartGeeignet(win.propsDisk) && drive !== undefined && drive.none !== true
            // Temperatur einmal : der Live-Wert wie auf der Karte, sonst der aus SMART
            readonly property var tempC: {
                const t = win.tempsNow[win.propsDisk.device || ""]
                if (t !== undefined)
                    return t.c
                const sm = win.smartFuer(win.propsDisk.device || "")
                return (sm && sm.temp !== null && sm.temp !== undefined) ? sm.temp : undefined
            }

            contentItem: QQC2.ScrollView {
                id: propsScroll
                // deckender Grund : sonst zeichnen die Karten dahinter ihre Symbole durch den scrollenden Inhalt
                background: Rectangle { color: Kirigami.Theme.backgroundColor }
                contentWidth: availableWidth
                QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
                ColumnLayout {
                    width: propsScroll.availableWidth
                    spacing: Kirigami.Units.largeSpacing * 2

                    GridLayout {
                        columns: 2
                        columnSpacing: Kirigami.Units.largeSpacing * 2
                        rowSpacing: Kirigami.Units.largeSpacing
                        Layout.fillWidth: true

                        QQC2.Label { text: win.trad("Type:"); opacity: 0.75 }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing * 2
                            QQC2.Label {
                                text: win.propsDisk.isNetwork ? win.trad("Network location") : (win.propsDisk.isOptical === true ? win.trad("CD/DVD Drive") : (win.propsDisk.isUsb ? win.trad("Removable disk") : win.trad("Local Disk")))
                                elide: Text.ElideRight   // bei großer Schrift gibt der Text nach, das Abzeichen behält seine Breite
                                Layout.fillWidth: true
                                Layout.maximumWidth: Math.ceil(implicitWidth) + 1   // aufgerundet : sonst kürzt ein halber Pixel den Text ; sonst sitzt das Abzeichen am rechten Rand statt hinter dem Text
                            }
                            Rectangle {   // Bauart : NVMe SSD, SATA SSD, HDD, USB-Stick … (Kapsel wie der Temperatur-Chip der Karten)
                                objectName: "propsKind"
                                readonly property string art: propsDialog.driveDa ? win.artText(propsDialog.drive.kind) : ""
                                visible: art !== ""
                                radius: height / 2
                                implicitHeight: artText.implicitHeight + 4
                                implicitWidth: artText.implicitWidth + 16
                                color: Qt.alpha(Kirigami.Theme.textColor, 0.07)
                                Accessible.role: Accessible.StaticText
                                Accessible.name: art
                                QQC2.Label {
                                    id: artText
                                    anchors.centerIn: parent
                                    text: parent.art
                                    font: win.badgeFont
                                    color: win.textSecondary
                                }
                            }
                            Item { Layout.fillWidth: true }
                        }
                        QQC2.Label { text: win.trad("File system:"); opacity: 0.75 }
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: win.propsDisk.fstype || ""
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            HoverHandler { id: fsHover }
                            QQC2.ToolTip.visible: fsHover.hovered && truncated
                            QQC2.ToolTip.text: text
                        }
                        QQC2.Label { text: win.trad("Mount point:"); opacity: 0.75 }
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: win.propsDisk.mountpoint || ""
                            Layout.fillWidth: true
                            elide: Text.ElideMiddle
                            HoverHandler { id: mpHover }
                            QQC2.ToolTip.visible: mpHover.hovered && truncated
                            QQC2.ToolTip.text: text
                        }
                        QQC2.Label { text: win.trad("Device:"); opacity: 0.75 }
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: win.propsDisk.device || ""
                            Layout.fillWidth: true
                            elide: Text.ElideMiddle
                            HoverHandler { id: devHover }
                            QQC2.ToolTip.visible: devHover.hovered && truncated
                            QQC2.ToolTip.text: text
                        }
                        QQC2.Label {
                            visible: propsDialog.tempC !== undefined
                            text: win.trad("Temperature:")
                            opacity: 0.75
                        }
                        QQC2.Label {
                            visible: propsDialog.tempC !== undefined
                            text: visible ? propsDialog.tempC.toFixed(1).replace(".", trDecimal) + " \u00B0C" : ""
                            font.features: { "tnum": 1 }
                            Layout.fillWidth: true
                        }
                    }

                    Kirigami.Separator { Layout.fillWidth: true; visible: propsDialog.driveDa }
                    ColumnLayout {   // Das Laufwerk selbst : Modell so, wie die Platte es meldet, Firmware, Seriennummer (verdeckt)
                        id: propsDrive
                        objectName: "propsDrive"
                        visible: propsDialog.driveDa
                        Layout.fillWidth: true
                        spacing: 4
                        QQC2.Label { text: win.trad("Drive"); font.bold: true; Layout.fillWidth: true }
                        GridLayout {
                            columns: 2
                            columnSpacing: Kirigami.Units.largeSpacing * 2
                            rowSpacing: Kirigami.Units.largeSpacing
                            Layout.fillWidth: true
                            QQC2.Label { visible: propsDialog.driveDa && propsDialog.drive.model !== ""; text: win.trad("Model:"); opacity: 0.75 }
                            ElideLabel {
                                objectName: "propsModel"
                                visible: propsDialog.driveDa && propsDialog.drive.model !== ""
                                textFormat: Text.PlainText
                                text: propsDialog.driveDa ? propsDialog.drive.model : ""
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                            }
                            QQC2.Label { visible: propsDialog.driveDa && propsDialog.drive.firmware !== ""; text: win.trad("Firmware:"); opacity: 0.75 }
                            ElideLabel {
                                objectName: "propsFirmware"
                                visible: propsDialog.driveDa && propsDialog.drive.firmware !== ""
                                textFormat: Text.PlainText
                                text: propsDialog.driveDa ? propsDialog.drive.firmware : ""
                                font.family: win.monoFont
                                Layout.fillWidth: true
                            }
                            QQC2.Label { visible: propsDialog.driveDa && propsDialog.drive.serial !== ""; text: win.trad("Serial number:"); opacity: 0.75 }
                            RowLayout {
                                id: serieZeile
                                objectName: "propsSerial"
                                visible: propsDialog.driveDa && propsDialog.drive.serial !== ""
                                Layout.fillWidth: true
                                spacing: 2
                                property bool kopiert: false
                                readonly property int knopf: Math.round(propsSerialText.implicitHeight + 6)   // Knöpfe so hoch wie die Zeile
                                Timer { id: serieKopiert; interval: 1800; onTriggered: serieZeile.kopiert = false }
                                ElideLabel {
                                    id: propsSerialText
                                    objectName: "propsSerialText"
                                    text: !serieZeile.visible ? "" : (propsDialog.serieZeigen ? propsDialog.drive.serial : win.seriennummerMaske(propsDialog.drive.serial))
                                    font.family: win.monoFont
                                    Layout.fillWidth: true
                                    // verdeckt : auch ein Screenreader liest die Nummer nicht vor
                                    Accessible.role: Accessible.StaticText
                                    Accessible.name: win.trad("Serial number:") + " " + (propsDialog.serieZeigen ? text : win.trad("hidden"))
                                }
                                QQC2.ToolButton {
                                    objectName: "propsSerialEye"
                                    padding: 0
                                    icon.width: serieZeile.knopf - 8   // 16 px bei normaler Schrift, wächst mit ihr
                                    icon.height: serieZeile.knopf - 8
                                    Layout.preferredWidth: serieZeile.knopf
                                    Layout.preferredHeight: serieZeile.knopf
                                    icon.name: propsDialog.serieZeigen ? "view-hidden" : "view-visible"
                                    flat: true
                                    text: propsDialog.serieZeigen ? win.trad("Hide serial number") : win.trad("Show serial number")
                                    display: QQC2.AbstractButton.IconOnly
                                    onClicked: propsDialog.serieZeigen = !propsDialog.serieZeigen
                                    QQC2.ToolTip.visible: hovered || visualFocus
                                    QQC2.ToolTip.delay: 400
                                    QQC2.ToolTip.text: text
                                }
                                QQC2.ToolButton {
                                    objectName: "propsSerialCopy"
                                    padding: 0
                                    icon.width: serieZeile.knopf - 8   // 16 px bei normaler Schrift, wächst mit ihr
                                    icon.height: serieZeile.knopf - 8
                                    Layout.preferredWidth: serieZeile.knopf
                                    Layout.preferredHeight: serieZeile.knopf
                                    icon.name: "edit-copy"
                                    flat: true
                                    text: win.trad("Copy serial number")
                                    display: QQC2.AbstractButton.IconOnly
                                    onClicked: { backend.copyText(propsDialog.drive.serial); serieZeile.kopiert = true; serieKopiert.restart() }
                                    QQC2.ToolTip.visible: hovered || visualFocus
                                    QQC2.ToolTip.delay: serieZeile.kopiert ? 0 : 400
                                    QQC2.ToolTip.text: serieZeile.kopiert ? "\u2713 " + win.trad("Copied to clipboard") : text
                                }
                            }
                        }
                    }

                    Kirigami.Separator { Layout.fillWidth: true }

                    RowLayout {
                        spacing: 20
                        Layout.alignment: Qt.AlignHCenter

                        Item {
                            id: pie
                            Layout.preferredWidth: 100
                            Layout.preferredHeight: 100
                            property real frac: win.propsDisk.total > 0
                                                ? win.propsDisk.used / win.propsDisk.total : 0
                            readonly property int stufe: win.fuellStufe(frac, win.propsDisk.isOptical === true)
                            property color usedColor: stufe === 0 ? win.balkenA : win.stufeB(stufe)   // dieselbe Stufe wie auf der Karte
                            property color freeColor: Kirigami.Theme.alternateBackgroundColor
                            property color lineColor: Qt.rgba(Kirigami.Theme.textColor.r,
                                                              Kirigami.Theme.textColor.g,
                                                              Kirigami.Theme.textColor.b, 0.35)
                            // donutAnim : der Ring läuft beim Öffnen und bei Änderungen sanft auf den Wert
                            property real shownFrac: 0
                            onFracChanged: shownFrac = frac
                            Component.onCompleted: shownFrac = frac
                            Behavior on shownFrac { NumberAnimation { duration: win.dauer(700); easing.type: Easing.OutCubic } }
                            Behavior on usedColor { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }

                            Shape {
                                anchors.fill: parent
                                preferredRendererType: Shape.CurveRenderer
                                ShapePath {   // Spur (freier Platz)
                                    strokeColor: pie.freeColor
                                    strokeWidth: 12
                                    fillColor: "transparent"
                                    capStyle: ShapePath.FlatCap
                                    PathAngleArc {
                                        centerX: pie.width / 2; centerY: pie.height / 2
                                        radiusX: 44; radiusY: 44
                                        startAngle: -90; sweepAngle: 359.99
                                    }
                                }
                                ShapePath {   // belegter Anteil
                                    strokeColor: pie.usedColor
                                    strokeWidth: 12
                                    fillColor: "transparent"
                                    capStyle: ShapePath.RoundCap
                                    PathAngleArc {
                                        centerX: pie.width / 2; centerY: pie.height / 2
                                        radiusX: 44; radiusY: 44
                                        startAngle: -90; sweepAngle: 359.99 * pie.shownFrac
                                    }
                                }
                            }
                            QQC2.Label {   // Prozentwert in der Mitte
                                anchors.centerIn: parent
                                text: Math.round(pie.shownFrac * 100) + " %"
                                font.features: { "tnum": 1 }
                                font.pointSize: Kirigami.Theme.defaultFont.pointSize + 2
                                font.weight: Font.DemiBold
                            }
                        }

                        ColumnLayout {
                            spacing: Kirigami.Units.largeSpacing
                            RowLayout {
                                spacing: 8
                                Rectangle { Layout.preferredWidth: 10; Layout.preferredHeight: 10; color: pie.usedColor }
                                QQC2.Label { text: win.trad("Used: {size}").replace("{size}", win.taille(win.propsDisk.used || 0)) }
                            }
                            RowLayout {
                                spacing: 8
                                Rectangle {
                                    Layout.preferredWidth: 10; Layout.preferredHeight: 10
                                    color: Kirigami.Theme.alternateBackgroundColor
                                    border.width: 1
                                    border.color: pie.lineColor
                                }
                                QQC2.Label { text: win.trad("Free: {size}").replace("{size}", win.taille(win.propsDisk.free || 0)) }
                            }
                            RowLayout {
                                spacing: 8
                                Rectangle {
                                    Layout.preferredWidth: 10; Layout.preferredHeight: 10
                                    color: Kirigami.Theme.backgroundColor
                                    border.width: 1
                                    border.color: pie.lineColor
                                }
                                QQC2.Label { text: win.trad("Capacity: {size}").replace("{size}", win.taille(win.propsDisk.total || 0)) }
                            }
                        }
                    }

                    Kirigami.Separator {
                        Layout.fillWidth: true
                        visible: propsSmart.visible
                    }
                    ColumnLayout {   // SMART-Zustand über udisks2 (ohne Passwort) ; der Knopf darunter zeigt den vollen smartctl-Bericht
                        id: propsSmart
                        readonly property var info: win.smartFuer(win.propsDisk.device || "")
                        // flache Liste für das zweispaltige Raster : Name, Wert, Name, Wert …
                        readonly property var zellen: {
                            const z = []
                            const rs = win.smartRows(info)
                            for (let i = 0; i < rs.length; i++) {
                                z.push({ t: rs[i].k, schluessel: true })
                                z.push({ t: rs[i].v, schluessel: false })
                            }
                            return z
                        }
                        visible: win.smartGeeignet(win.propsDisk)
                        Layout.fillWidth: true
                        spacing: 4
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Accessible.role: Accessible.StaticText
                            Accessible.name: win.trad("SMART health") + ": " + (propsSmart.info === undefined ? win.trad("Reading SMART data\u2026") : win.smartZustand(propsSmart.info))
                            QQC2.Label { text: win.trad("SMART health"); font.bold: true; Layout.fillWidth: true }
                            QQC2.Label {
                                text: propsSmart.info === undefined ? win.trad("Reading SMART data\u2026") : win.smartZustand(propsSmart.info)
                                // Statusfarbe als Text : im Hellen eine Stufe dunkler (Grün auf Weiß sonst 4,3 : 1)
                                color: propsSmart.info === undefined ? win.textSecondary : win.badgeText(win.smartFarbe(propsSmart.info))
                                font.weight: Font.DemiBold
                            }
                        }
                        QQC2.Label {
                            visible: propsSmart.info !== undefined && propsSmart.info.none === true
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            opacity: 0.75
                            text: win.trad("No SMART data without an administrator password (e.g. a disk in a USB enclosure). The button below shows the full report.")
                        }
                        GridLayout {
                            columns: 2
                            columnSpacing: 12
                            rowSpacing: 2
                            Layout.fillWidth: true
                            Repeater {
                                model: propsSmart.zellen
                                delegate: QQC2.Label {
                                    text: modelData.t
                                    opacity: modelData.schluessel ? 0.75 : 1
                                    font.features: { "tnum": 1 }
                                    Layout.fillWidth: !modelData.schluessel
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }

                    QQC2.Button {
                        text: win.trad("SMART status…")
                        visible: !win.propsDisk.isNetwork && win.propsDisk.isOptical !== true
                        Layout.alignment: Qt.AlignHCenter
                        onClicked: backend.showSmart(win.propsDisk.device)
                    }

                    QQC2.Label {   // warum der neue Name nicht geht : vor dem Schließen, damit er nicht verloren ist
                        objectName: "renameMeldung"
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                        color: win.badgeText(win.sysRed)
                        text: renameField.fehler
                        visible: text !== "" && renameField.visible && renameField.text.trim() !== "" && renameField.text !== renameField.initial
                    }

                    RowLayout {
                        visible: win.propsDisk.isUsb === true && win.propsDisk.mountpoint !== "/"
                                 && !win.propsDisk.isNetwork
                        Layout.fillWidth: true
                        spacing: 8

                        QQC2.TextField {
                            id: renameField
                            Layout.fillWidth: true
                            placeholderText: win.trad("Volume name")
                            property string initial: ""
                            readonly property string fehler: visible ? backend.volumeNameError(win.propsDisk.fstype || "", text) : ""
                        }
                        QQC2.Button {
                            text: win.trad("Rename")
                            enabled: renameField.fehler === "" && renameField.text !== renameField.initial
                            onClicked: {
                                backend.renameDevice(win.propsDisk.device, win.propsDisk.fstype,
                                                     renameField.text)
                                propsDialog.close()
                            }
                        }
                    }
                }
            }
        }
    }

    QQC2.Dialog {
        id: smartDialog
        modal: true
        anchors.centerIn: QQC2.Overlay.overlay
        width: 640
        height: 460
        standardButtons: QQC2.Dialog.Close

        contentItem: QQC2.ScrollView {
            QQC2.TextArea {
                id: smartText
                readOnly: true
                wrapMode: TextEdit.NoWrap
                font.family: "monospace"
                font.pointSize: win.badgeFont.pointSize
            }
        }
    }

    Connections {
        target: backend
        function onRaiseRequested() {   // zweiter Start : vorhandenes Fenster zeigen (3 = minimiert)
            if (!win.visible && win.warMaximiert)
                win.showMaximized()
            else if (win.visibility === 3 || !win.visible)
                win.showNormal()
            backend.setHidden(false)
            win.raise()
            win.requestActivate()
        }
        function onSmartReady(titre, texte) {
            smartDialog.title = titre
            smartText.text = texte
            smartDialog.open()
        }
        function onNetworksChanged() {
            if (!propsDialogLoader.offen)
                return
            for (let k = 0; k < ((backend && backend.networks) ? backend.networks : []).length; k++) {
                if (((backend && backend.networks) ? backend.networks : [])[k].mountpoint === win.propsDisk.mountpoint) {
                    win.propsDisk = ((backend && backend.networks) ? backend.networks : [])[k]
                    break
                }
            }
        }
        function onDisksChanged() {
            if (!propsDialogLoader.offen)
                return
            for (let i = 0; i < ((backend && backend.disks) ? backend.disks : []).length; i++) {
                if (((backend && backend.disks) ? backend.disks : [])[i].mountpoint === win.propsDisk.mountpoint) {
                    win.propsDisk = ((backend && backend.disks) ? backend.disks : [])[i]
                    break
                }
            }
        }
    }

    QQC2.Dialog {
        id: msgDialog
        modal: true
        anchors.centerIn: QQC2.Overlay.overlay
        standardButtons: QQC2.Dialog.Ok
        width: 440
        // contentItem statt Kind-Element : der Dialog kennt so die Höhe des umbrochenen Textes (der Knopf überlappte ihn)
        contentItem: QQC2.Label {
            id: msgLabel
            textFormat: Text.PlainText   // enthält Namen von Laufwerken und Meldungen fremder Programme
            wrapMode: Text.Wrap
            topPadding: 6
            bottomPadding: 6
        }
    }
    Connections {
        target: backend
        function onMessageRequested(titre, texte) {
            msgDialog.title = titre
            msgLabel.text = texte
            msgDialog.open()
        }
    }

    Loader {   // Netzwerkfreigabe hinzufügen : entsteht erst beim ersten Öffnen (schnellerer Start), bleibt danach erhalten
        id: addNetDialogLoader
        active: false
        readonly property bool offen: item !== null && (item as QQC2.Dialog) !== null && (item as QQC2.Dialog).visible
        sourceComponent: QQC2.Dialog {
            id: addNetDialog
            Connections {   // Antwort der Freigabesuche (sie startet nur aus diesem Dialog)
                target: backend
                function onSharesFound(liste) {
                    addNetDialog.busy = false
                    addNetDialog.msg = ""
                    addNetDialog.found = liste
                    netFound.currentIndex = -1
                }
                function onSharesError(texte) {
                    addNetDialog.busy = false
                    addNetDialog.found = []
                    addNetDialog.msg = texte
                }
            }
            property var found: []
            property string msg: ""
            property bool busy: false
            modal: true
            anchors.centerIn: QQC2.Overlay.overlay
            title: win.trad("Add a network location")
            width: 480
            standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel
            onAboutToShow: {
                netName.text = ""
                netHost.text = ""
                netShare.text = ""
                netUser.text = ""
                netPass.text = ""
                netRemember.checked = false
                addNetDialog.found = []
                addNetDialog.msg = ""
                addNetDialog.busy = false
            }
            onOpened: netHost.forceActiveFocus(Qt.TabFocusReason)
            onClosed: netPass.text = ""
            // « OK » erst, wenn das Backend die Angaben annimmt : der Dialog schließt sonst und alle Eingaben sind weg
            readonly property string fehler: backend.networkError(netHost.text, netShare.text, netUser.text, netPass.text, netRemember.checked)
            readonly property bool ausgefuellt: netHost.text.trim() !== "" && netShare.text.trim() !== "" && netUser.text.trim() !== ""
            function okSchalten() {
                const b = standardButton(QQC2.Dialog.Ok)
                if (b)
                    b.enabled = fehler === ""
            }
            onFehlerChanged: okSchalten()
            Component.onCompleted: okSchalten()
            onAccepted: backend.addNetwork(netName.text, netHost.text, netShare.text, netUser.text,
                                           netPass.text, netRemember.checked)

            contentItem: GridLayout {
                columns: 2
                columnSpacing: Kirigami.Units.largeSpacing * 2
                rowSpacing: 8

                QQC2.Label { text: win.trad("Server address:"); opacity: 0.75 }
                QQC2.TextField {
                    id: netHost
                    Layout.fillWidth: true
                    placeholderText: win.trad("192.168.1.10, nas-name or smb://...")
                    onTextChanged: {
                        // Adresse collée : smb://utilisateur@serveur/partage
                        var m = /^ *smb:[/][/](?:([^@/]+)@)?([^/ ]+)(?:[/]([^/ ]+))?/i.exec(text)
                        if (m) {
                            let u = m[1] ? m[1] : ""
                            try { u = decodeURIComponent(u) } catch (e) {}
                            let s = m[3] ? m[3] : ""
                            try { s = decodeURIComponent(s) } catch (e) {}
                            netUser.text = u !== "" ? u : netUser.text
                            if (s !== "")
                                netShare.text = s
                            text = m[2]
                        }
                    }
                }
                QQC2.Label { text: win.trad("Username (required):"); opacity: 0.75 }
                QQC2.TextField { id: netUser; Layout.fillWidth: true }
                QQC2.Label { text: win.trad("Password:"); opacity: 0.75 }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.largeSpacing
                    QQC2.TextField {
                        id: netPass
                        Layout.fillWidth: true
                        echoMode: TextInput.Password
                        placeholderText: win.trad("only for “List”, never saved")
                    }
                    QQC2.Button {
                        text: addNetDialog.busy ? win.trad("Searching…") : win.trad("List")
                        enabled: !addNetDialog.busy && netHost.text.trim() !== "" && netUser.text.trim() !== ""
                        onClicked: {
                            addNetDialog.msg = ""
                            addNetDialog.found = []
                            addNetDialog.busy = true
                            backend.listShares(netHost.text, netUser.text, netPass.text)
                        }
                    }
                }
                QQC2.Label { text: win.trad("Shares found:"); opacity: 0.75; visible: addNetDialog.found.length > 0 }
                QQC2.ComboBox {
                    id: netFound
                    Layout.fillWidth: true
                    visible: addNetDialog.found.length > 0
                    model: addNetDialog.found
                    currentIndex: -1
                    displayText: currentIndex < 0 ? win.trad("Choose a share…") : currentText
                    onActivated: netShare.text = currentText
                }
                QQC2.Label { text: win.trad("Share name (required):"); opacity: 0.75 }
                QQC2.TextField { id: netShare; Layout.fillWidth: true; placeholderText: win.trad("filled in from the list, or type it") }
                QQC2.Label { text: win.trad("Display name (optional):"); opacity: 0.75 }
                QQC2.TextField { id: netName; Layout.fillWidth: true; placeholderText: win.trad("My NAS") }
                QQC2.CheckBox {
                    id: netRemember
                    Layout.columnSpan: 2
                    Layout.fillWidth: true
                    enabled: netPass.text !== ""
                    text: win.trad("Remember the password (KWallet) to show the free space")
                }
                QQC2.Label {
                    Layout.columnSpan: 2
                    Layout.fillWidth: true
                    // leere Pflichtfelder sind kein Fehler : erst wenn alles ausgefüllt ist, steht hier, was nicht passt
                    readonly property string meldung: addNetDialog.msg !== "" ? addNetDialog.msg : (addNetDialog.ausgefuellt ? addNetDialog.fehler : "")
                    objectName: "netMeldung"
                    visible: meldung !== ""
                    wrapMode: Text.Wrap
                    color: win.badgeText(win.sysRed)
                    textFormat: Text.PlainText
                    text: meldung
                }
                QQC2.Label {
                    Layout.columnSpan: 2
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    opacity: 0.75
                    text: win.trad("The final password is requested by Dolphin the first time you open it; you can ask it to remember it.")
                }
            }
        }
    }

    // imprimantesInfo : fenêtre d'information sur une imprimante (lecture seule)
    Loader {   // Druckerdetails : entsteht erst beim ersten Öffnen (schnellerer Start), bleibt danach erhalten
        id: printerDialogLoader
        active: false
        readonly property bool offen: item !== null && (item as QQC2.Dialog) !== null && (item as QQC2.Dialog).visible
        sourceComponent: QQC2.Dialog {
            id: printerDialog
            property var info: ({})
            modal: true
            anchors.centerIn: QQC2.Overlay.overlay
            title: win.tipPlain(info.label || "")
            width: 460
            standardButtons: QQC2.Dialog.Close

            contentItem: GridLayout {
                columns: 2
                columnSpacing: Kirigami.Units.largeSpacing * 2
                rowSpacing: 8

                QQC2.Label { text: win.trad("Type:"); opacity: 0.75 }
                QQC2.Label { text: win.trad("Printer"); Layout.fillWidth: true }
                QQC2.Label { text: win.trad("Status:"); opacity: 0.75 }
                QQC2.Label { text: printerDialog.info.statusText || ""; Layout.fillWidth: true }
                QQC2.Label { text: win.trad("Device:"); opacity: 0.75 }
                QQC2.Label {
                    textFormat: Text.PlainText
                    text: printerDialog.info.device || ""
                    Layout.fillWidth: true
                    wrapMode: Text.WrapAnywhere
                }
                QQC2.Button {
                    visible: printerDialog.info.absent === true
                    Layout.columnSpan: 2
                    text: win.trad("Remove from list")
                    onClicked: {
                        backend.forgetPrinter(printerDialog.info.name)
                        printerDialog.close()
                    }
                }
                ColumnLayout {
                    visible: (printerDialog.info.inks || []).length > 0
                    Layout.columnSpan: 2
                    Layout.fillWidth: true
                    Layout.topMargin: 6
                    spacing: Kirigami.Units.largeSpacing

                    QQC2.Label { text: win.trad("Ink levels"); opacity: 0.75 }
                    Repeater {
                        model: printerDialog.info.inks || []
                        delegate: RowLayout {
                            Layout.fillWidth: true
                            spacing: 8

                            QQC2.Label {
                                textFormat: Text.PlainText
                                text: modelData.name
                                font: win.badgeFont
                                elide: Text.ElideRight
                                Layout.preferredWidth: 150
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 10
                                color: Qt.tint(Kirigami.Theme.backgroundColor,
                                               Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g,
                                                       Kirigami.Theme.textColor.b, 0.16))
                                border.width: 1
                                border.color: Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g,
                                                      Kirigami.Theme.textColor.b, 0.38)
                                Rectangle {
                                    x: 1; y: 1
                                    width: (parent.width - 2) * modelData.level / 100
                                    height: parent.height - 2
                                    color: modelData.color
                                }
                            }
                            QQC2.Label {
                                text: modelData.level + " %"
                                font: win.infoFontT
                                color: modelData.low ? win.gaugeRed : Kirigami.Theme.textColor
                                horizontalAlignment: Text.AlignRight
                                Layout.preferredWidth: 40
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- Systemdaten : eigenes, frei skalierbares Fenster (Hardware-Inspector). Links die Kategorien, rechts Karten mit
    // Schlüssel/Wert-Zeilen (ab 960 px Inhaltsbreite zweispaltig), oben Suche (Strg+F), unten Kopieren und Export.
    // Tastatur : Tab Suche -> Kategorien -> Inhalt -> Knöpfe ; Pfeiltasten wählen Kategorie bzw. Zeile ; Eingabe kopiert ; Esc leert
    // die Suche, sonst schließt sie das Fenster.
    function openHardware() {
        const hw = lazy(hwWinLoader)
        if (!hw.visible) {
            const g = backend.hwWindow
            hw.width = Math.max(hw.minimumWidth, g.w)
            hw.height = Math.max(hw.minimumHeight, g.h)
            hw.tab = 0
            hw.suche = ""
            hw.cur = -1
            if (g.max)
                hw.showMaximized()
            else
                hw.showNormal()
        }
        hw.requestActivate()   // kein raise() : unter Wayland nicht unterstützt (nur eine Warnung)
    }
    Loader {   // Systemdaten-Fenster : entsteht erst beim ersten Öffnen (schnellerer Start), bleibt danach erhalten
        id: hwWinLoader
        active: false
        sourceComponent: QQC2.ApplicationWindow {
            id: hwWin
            objectName: "hwWin"
            title: win.trad("System specs") + " – " + win.title
            visible: false
            flags: Qt.Window
            minimumWidth: 820
            minimumHeight: 580
            width: 1180
            height: 780
            color: win.groundColor
            font.family: win.uiFont
            font.letterSpacing: win.uiTracking
            Kirigami.Theme.colorSet: Kirigami.Theme.Window
            Kirigami.Theme.inherit: false
            property var overview: []
            property var report: ({ categories: [] })
            property int tab: 0
            property string suche: ""
            property int cur: -1                 // gewählte Zeile im Inhalt (Tastatur), Index in « flach »
            property bool copied: false
            property int normalW: 1180           // letzte Größe im Fenstermodus (wird beim Schließen gespeichert)
            property int normalH: 780
            property bool sensorenWarten: true   // die ersten 3 s : « Sensoren werden gelesen … », danach der Hinweis ohne Sensoren
            readonly property bool reportReady: report.categories !== undefined && report.categories.length > 0
            // Kategorien : Übersicht, die Kategorien des Berichts, « Sensoren & Lüfter » gleich nach « Speicher & Busse »
            readonly property var tabs: {
                const t = [{ id: "overview", title: win.trad("Overview"), icon: "computer" }]
                const cats = reportReady ? report.categories : []
                for (let i = 0; i < cats.length; i++) {
                    t.push({ id: cats[i].id, title: cats[i].title, icon: cats[i].icon })
                    if (cats[i].id === "storage")
                        t.push({ id: "sensors", title: win.trad("Sensors & fans"), icon: "temperature-normal" })
                }
                if (cats.length === 0)
                    t.push({ id: "sensors", title: win.trad("Sensors & fans"), icon: "temperature-normal" })
                return t
            }
            readonly property var aktTab: tabs[Math.min(tab, tabs.length - 1)]
            // Hinweis : bewusst Schleifen statt map/filter/reduce mit Rückruffunktionen – eine verschachtelte JS-Funktion schaltet
            // die unqualified-Prüfung von qmllint für den Rest der Datei ab
            function gruppenVon(id) {
                const res = []
                if (id === "overview") {   // Hauptkarten : Produktname, Unterzeile und Kacheln, sonst Zeilen
                    for (let i = 0; i < overview.length; i++) {
                        const z = overview[i]
                        const items = []
                        const held = (z.hero || "") !== "" || z.heroCard === true
                        if ((z.hero || "") !== "")
                            items.push({ k: z.title, v: z.lines[0], d: z.hero, sub: "", role: "hero" })
                        if ((z.sub || "") !== "")
                            items.push({ k: "", v: z.sub, sub: "", role: "sub" })
                        const kp = z.kpis || []
                        for (let j = 0; j < kp.length; j++)
                            items.push({ k: kp[j].k, v: kp[j].v, sub: "", role: "kpi" })
                        const rest = held ? (z.rest || []) : z.lines
                        for (let j = 0; j < rest.length; j++)
                            items.push({ k: "", v: rest[j], sub: "" })
                        res.push({ title: z.title, icon: z.icon, items: items, hero: held, badges: z.badges || [] })
                    }
                    return res
                }
                if (id === "sensors")
                    return backend.sensors
                if (id === "net" && backend.netLive.length > 0)
                    return backend.netLive   // Verbindung und Verbrauch live, dazu die Adapter aus dem Bericht
                const cats = reportReady ? report.categories : []
                for (let i = 0; i < cats.length; i++) {
                    if (cats[i].id === id)
                        return cats[i].groups
                }
                return res
            }
            function passt(t, q) { return (t || "").toLowerCase().indexOf(q) >= 0 }
            function filtern(gruppen, q) {
                if (q === "")
                    return gruppen
                const res = []
                for (let i = 0; i < gruppen.length; i++) {
                    const g = gruppen[i]
                    let items = g.items
                    if (!passt(g.title, q)) {
                        items = []
                        for (let j = 0; j < g.items.length; j++) {
                            const it = g.items[j]
                            if (passt(it.k, q) || passt(it.v, q) || passt(it.sub, q))
                                items.push(it)
                        }
                    }
                    if (items.length > 0)
                        res.push({ title: g.title, icon: g.icon, items: items, wide: g.wide === true, split: g.split === true, cols: g.cols || [],
                                   hero: g.hero === true, badges: g.badges || [], accent: g.accent === true })
                }
                return res
            }
            function treffer(id) {
                const q = suche.trim().toLowerCase()
                if (q === "")
                    return 0
                const gs = filtern(gruppenVon(id), q)
                let n = 0
                for (let i = 0; i < gs.length; i++)
                    n += gs[i].items.length
                return n
            }
            // gezeigte Gruppen mit fortlaufender Zeilennummer (« base ») für die Tastaturwahl
            readonly property var gezeigt: {
                const gs = filtern(gruppenVon(aktTab.id), suche.trim().toLowerCase())
                const res = []
                let n = 0
                for (let i = 0; i < gs.length; i++) {
                    res.push({ title: gs[i].title, icon: gs[i].icon, items: gs[i].items, base: n, wide: gs[i].wide === true,
                              split: gs[i].split === true, cols: gs[i].cols || [], hero: gs[i].hero === true,
                              badges: gs[i].badges || [], accent: gs[i].accent === true })
                    n += gs[i].items.length
                }
                return res
            }
            onFlachChanged: if (cur >= flach.length) cur = flach.length - 1   // Suche/Kategorie : Auswahl nie hinter dem Ende
            readonly property var flach: {
                const res = []
                for (let i = 0; i < gezeigt.length; i++)
                    for (let j = 0; j < gezeigt[i].items.length; j++)
                        res.push(gezeigt[i].items[j])
                return res
            }
            // Zeilen zu je zwei Karten in der Reihenfolge des Berichts (beide Karten einer Zeile gleich hoch) ; breite Karten
            // (Listen, Tabellen) und eine übrig bleibende Karte stehen allein über die volle Breite. Einspaltig : eine Karte je Zeile.
            function zeilen(gs, zwei) {
                const res = []
                let offen = null
                for (let i = 0; i < gs.length; i++) {
                    const g = gs[i]
                    if (!zwei || g.wide) {
                        if (offen !== null) { res.push([offen]); offen = null }
                        res.push([g])
                    } else if (offen === null) {
                        offen = g
                    } else {
                        res.push([offen, g])
                        offen = null
                    }
                }
                if (offen !== null)
                    res.push([offen])
                return res
            }
            // Detailzeilen der Hauptkarten im 2-Spalten-Raster : kurze Werte paarweise, lange über beide Spalten (eine frei
            // gebliebene rechte Zelle nimmt der nächste kurze Wert) ; [Zeile, Spalte, Spanne] je Eintrag, Kopf/Kacheln : [0, 0, 1]
            function raster(items, zeichen) {
                const res = []
                let zeile = 0
                let loch = -1
                for (let i = 0; i < items.length; i++) {
                    const it = items[i]
                    if ((it.role || "") !== "") {
                        res.push([0, 0, 1])
                    } else if ((it.d || it.v || "").length > zeichen) {
                        res.push([zeile, 0, 2])
                        zeile++
                    } else if (loch >= 0) {
                        res.push([loch, 1, 1])
                        loch = -1
                    } else {
                        res.push([zeile, 0, 1])
                        loch = zeile
                        zeile++
                    }
                }
                return res
            }
            function kopieren(it) {
                if (!it)
                    return
                backend.copyText(it.k !== "" ? it.k + ": " + it.v + (it.sub ? " (" + it.sub + ")" : "") : it.v)
                copied = true
                hwCopiedTimer.restart()
            }
            function startExport(suffix) {
                hwFileDialog.suffix = suffix
                hwFileDialog.currentFile = backend.exportSuggestion.replace(/txt$/, suffix)
                hwFileDialog.open()
            }
            onSucheChanged: {
                cur = -1
                // aktuelle Kategorie ohne Treffer : zur ersten mit Treffern wechseln
                if (suche.trim() !== "" && treffer(aktTab.id) === 0) {
                    for (let i = 0; i < tabs.length; i++) {
                        if (treffer(tabs[i].id) > 0) { tab = i; break }
                    }
                }
            }
            onTabChanged: {
                cur = -1
                const f = hwScroll.contentItem as Flickable
                if (f)
                    f.contentY = 0
            }
            onVisibleChanged: {
                backend.setSensorsActive(visible)
                if (visible) {
                    copied = false
                    overview = []
                    sensorenWarten = true
                    hwSensorTimer.restart()
                    backend.loadSpecs()
                    backend.loadReport()   // beim ersten Mal ~1 s im Hintergrund, danach sofort aus dem Speicher
                    hwSuche.text = ""
                    hwList.forceActiveFocus()
                } else {
                    backend.trimMemory()
                }
            }
            onWidthChanged: if (visibility === Window.Windowed) normalW = width
            onHeightChanged: if (visibility === Window.Windowed) normalH = height
            onClosing: backend.saveHwWindow(normalW, normalH, visibility === Window.Maximized)
            Connections {
                target: backend
                function onSpecsReady(zeilen) { hwWin.overview = zeilen }
                function onReportReady(b) { hwWin.report = b }
            }
            Timer { id: hwCopiedTimer; interval: 1600; onTriggered: hwWin.copied = false }
            Timer { id: hwSensorTimer; interval: 3000; onTriggered: hwWin.sensorenWarten = false }
            Shortcut {
                sequences: [StandardKey.Find]
                context: Qt.WindowShortcut
                onActivated: { hwSuche.forceActiveFocus(); hwSuche.selectAll() }
            }
            Shortcut {   // Esc : erst die Suche leeren, dann schließen
                sequence: "Escape"
                context: Qt.WindowShortcut
                onActivated: {
                    if (hwWin.suche !== "")
                        hwSuche.text = ""
                    else
                        hwWin.close()
                }
            }
            FileDialog {
                id: hwFileDialog
                property string suffix: "txt"
                fileMode: FileDialog.SaveFile
                title: win.trad("Export full report…")
                defaultSuffix: suffix
                nameFilters: [(suffix === "json" ? win.trad("JSON report") : win.trad("Text report")) + " (*." + suffix + ")"]
                onAccepted: backend.exportReport(selectedFile.toString())
            }

            // dieselben Lichter wie im Hauptfenster (gerade Ecken : das Fenster hat den Rahmen des Systems)
            Licht { ecke: 0; mx: 0.24; my: -0.08; rx: 0.36; ry: 0.38; ton: Qt.hsla(win.tonA, 0.47, 0.46, 0.40 * win.lichtKraft) }
            Licht { ecke: 0; mx: 0.78; my: 1.08; rx: 0.32; ry: 0.41; ton: Qt.hsla(win.tonB, 0.71, 0.35, 0.33 * win.lichtKraft) }
            Licht { ecke: 0; mx: 0.96; my: 0; rx: 0.24; ry: 0.31; ton: Qt.hsla((win.tonA + 0.11) % 1, 0.42, 0.43, 0.24 * win.lichtKraft) }
            ColumnLayout {
                anchors.fill: parent
                spacing: 0
                Kirigami.Theme.colorSet: Kirigami.Theme.View
                Kirigami.Theme.inherit: false

                // Kopfzeile : Titel der Kategorie, rechts die Suche
                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 60
                    Layout.leftMargin: 20
                    Layout.rightMargin: 24
                    spacing: 12
                    Kirigami.Icon {
                        source: hwWin.aktTab.icon
                        Layout.preferredWidth: 24
                        Layout.preferredHeight: 24
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        text: hwWin.suche.trim() !== "" ? win.trad("Search results") + " · " + hwWin.aktTab.title : hwWin.aktTab.title
                        font.family: win.uiFont
                        font.pixelSize: Math.round(17 * win.fontGrow)
                        font.weight: Font.DemiBold
                        color: win.textHell
                        elide: Text.ElideRight
                        Accessible.role: Accessible.Heading
                    }
                    QQC2.TextField {
                        id: hwSuche
                        objectName: "hwSearch"
                        Layout.preferredWidth: Math.round(280 * win.fontGrow)
                        placeholderText: win.trad("Search (Ctrl+F)")
                        leftPadding: 34
                        rightPadding: 14
                        topPadding: 7
                        bottomPadding: 7
                        background: Rectangle {   // Glas-Kapsel wie die Pillen im Hauptfenster
                            radius: height / 2
                            color: win.darkTheme ? Qt.rgba(1, 1, 1, 0.06) : Qt.rgba(1, 1, 1, 0.90)
                            border.width: hwSuche.activeFocus ? 2 : 1
                            border.color: hwSuche.activeFocus ? Kirigami.Theme.highlightColor : (hwSuche.hovered ? Qt.alpha(Kirigami.Theme.textColor, 0.30) : Qt.alpha(Kirigami.Theme.textColor, 0.16))
                        }
                        onTextChanged: hwWin.suche = text
                        Accessible.name: win.trad("Search (Ctrl+F)")
                        Keys.onDownPressed: hwInhalt.forceActiveFocus()
                        Kirigami.Icon {
                            source: "search"
                            width: 16
                            height: 16
                            x: 11
                            anchors.verticalCenter: parent.verticalCenter
                            color: win.textTertiary
                        }
                    }
                }
                SanfteLinie { Layout.fillWidth: true; Layout.preferredHeight: 1 }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 0

                    // Kategorien : ruhige Pillen wie in der Seitenleiste des Hauptfensters ; bei einer Suche die Trefferzahl.
                    // Breite folgt dem längsten Kategorienamen der Sprache (pt_BR, nl, ja …), höchstens 280 px : bei der Startgröße
                    // 1180 px bleiben so mindestens 900 px Inhalt und damit die Kartenpaare ; Rest gekürzt mit Tooltip
                    Rectangle {
                        readonly property real titelMax: {
                            var m = 0
                            for (let i = 0; i < hwWin.tabs.length; i++)
                                m = Math.max(m, hwKatFm.advanceWidth(hwWin.tabs[i].title))
                            return m
                        }
                        Layout.preferredWidth: Math.min(Math.round(280 * win.fontGrow),
                                                        Math.max(Math.round(208 * win.fontGrow), Math.ceil(titelMax) + 46 + Math.round(18 * win.fontGrow)))
                        Layout.fillHeight: true
                        gradient: Gradient {   // Material der Seitenspalten
                            GradientStop { position: 0; color: win.darkTheme ? Qt.rgba(1, 1, 1, 0.055) : Qt.rgba(1, 1, 1, 0.55) }
                            GradientStop { position: 1; color: win.darkTheme ? Qt.rgba(1, 1, 1, 0.024) : Qt.rgba(1, 1, 1, 0.30) }
                        }
                        FontMetrics { id: hwKatFm; font.family: win.uiFont; font.pixelSize: win.px13 }
                        ListView {
                            id: hwList
                            objectName: "hwCategories"
                            anchors.fill: parent
                            anchors.topMargin: 8
                            anchors.bottomMargin: 8
                            model: hwWin.tabs
                            currentIndex: hwWin.tab
                            onCurrentIndexChanged: if (currentIndex >= 0 && currentIndex !== hwWin.tab) hwWin.tab = currentIndex
                            keyNavigationEnabled: true
                            activeFocusOnTab: true
                            boundsBehavior: Flickable.StopAtBounds
                            clip: true
                            Accessible.role: Accessible.List
                            Accessible.name: win.trad("Categories")
                            delegate: Item {
                                id: hwTab
                                required property var modelData
                                required property int index
                                readonly property bool sel: hwWin.tab === index
                                readonly property int n: hwWin.treffer(modelData.id)
                                width: ListView.view.width
                                height: Math.round(36 * win.fontGrow)
                                Accessible.role: Accessible.ListItem
                                Accessible.name: modelData.title + (n > 0 ? ", " + n : "")
                                Accessible.selected: sel
                                HoverHandler { id: hwTabHover }
                                Rectangle {
                                    anchors.fill: parent
                                    anchors.leftMargin: 8
                                    anchors.rightMargin: 8
                                    anchors.topMargin: 1
                                    anchors.bottomMargin: 1
                                    radius: win.rCard
                                    border.width: hwTab.sel ? 1 : 0
                                    border.color: Qt.alpha(Kirigami.Theme.highlightColor, 0.34)
                                    color: hwTab.sel ? win.selFill(true) : Qt.alpha(Kirigami.Theme.textColor, hwTabHover.hovered ? 0.07 : 0)
                                    Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                                }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 20
                                    anchors.rightMargin: 16
                                    spacing: 8
                                    Kirigami.Icon {
                                        source: hwTab.modelData.icon
                                        Layout.preferredWidth: Math.round(18 * win.fontGrow)
                                        Layout.preferredHeight: Math.round(18 * win.fontGrow)
                                    }
                                    ElideLabel {
                                        Layout.fillWidth: true
                                        text: hwTab.modelData.title
                                        font.family: win.uiFont
                                        font.pixelSize: win.px13
                                        font.weight: hwTab.sel ? Font.DemiBold : Font.Normal
                                        color: win.textHell
                                    }
                                    Rectangle {   // Trefferzahl der Suche : kleine Glas-Pille
                                        visible: hwTab.n > 0
                                        implicitHeight: hwTabN.implicitHeight + 4
                                        implicitWidth: Math.max(implicitHeight, hwTabN.implicitWidth + 12)
                                        radius: height / 2
                                        color: Qt.alpha(Kirigami.Theme.highlightColor, 0.16)
                                        border.width: 1
                                        border.color: Qt.alpha(Kirigami.Theme.highlightColor, 0.34)
                                        QQC2.Label {
                                            id: hwTabN
                                            anchors.centerIn: parent
                                            text: hwTab.n
                                            font.family: win.uiFont
                                            font.pixelSize: win.px11
                                            font.weight: Font.DemiBold
                                            font.features: { "tnum": 1 }
                                            color: Qt.tint(Kirigami.Theme.highlightColor, win.darkTheme ? Qt.rgba(1, 1, 1, 0.6) : Qt.rgba(0, 0, 0, 0.5))
                                        }
                                    }
                                }
                                TapHandler { onTapped: { hwWin.tab = hwTab.index; hwList.forceActiveFocus() } }
                            }
                        }
                    }
                    SanfteLinie {   // Trenner Kategorien | Inhalt
                        senkrecht: true
                        Layout.preferredWidth: 1
                        Layout.fillHeight: true
                    }

                    // Inhalt : Karten, ab 960 px zweispaltig ; Pfeiltasten wählen eine Zeile, Eingabe kopiert sie
                    Item {
                        id: hwInhalt
                        objectName: "hwContent"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        activeFocusOnTab: true
                        readonly property bool zweiSpaltig: width >= 900   // ab der Startgröße 1180 px : Karten paarweise (Inhalt ~950 px)
                        readonly property bool laedt: hwWin.aktTab.id === "overview" ? hwWin.overview.length === 0
                                                     : (hwWin.aktTab.id === "sensors" ? backend.sensors.length === 0 && hwWin.sensorenWarten
                                                                                      : !hwWin.reportReady)
                        Accessible.role: Accessible.Pane
                        Accessible.name: hwWin.aktTab.title
                        function zeigen(item) {   // Zeile ins Bild scrollen
                            const f = hwScroll.contentItem as Flickable
                            if (!f)
                                return
                            const y = item.mapToItem(f.contentItem, 0, 0).y
                            if (y < f.contentY)
                                f.contentY = Math.max(0, y - 20)
                            else if (y + item.height > f.contentY + f.height)
                                f.contentY = Math.min(f.contentHeight - f.height, y + item.height + 20 - f.height)
                        }
                        Keys.onDownPressed: hwWin.cur = Math.min(hwWin.flach.length - 1, hwWin.cur + 1)   // -1 bei leerer Liste
                        Keys.onUpPressed: hwWin.cur = Math.max(0, hwWin.cur - 1)
                        Keys.onReturnPressed: hwWin.kopieren(hwWin.flach[hwWin.cur])
                        Keys.onEnterPressed: hwWin.kopieren(hwWin.flach[hwWin.cur])
                        Keys.onPressed: function(ev) {
                            const f = hwScroll.contentItem as Flickable
                            if (!f)
                                return
                            if (ev.key === Qt.Key_PageDown) { f.contentY = Math.min(Math.max(0, f.contentHeight - f.height), f.contentY + f.height * 0.9); ev.accepted = true }
                            else if (ev.key === Qt.Key_PageUp) { f.contentY = Math.max(0, f.contentY - f.height * 0.9); ev.accepted = true }
                            else if (ev.key === Qt.Key_C && (ev.modifiers & Qt.ControlModifier)) { hwWin.kopieren(hwWin.flach[hwWin.cur]); ev.accepted = true }
                        }
                        onActiveFocusChanged: if (activeFocus && hwWin.cur < 0 && hwWin.flach.length > 0) hwWin.cur = 0

                        ColumnLayout {   // lädt noch
                            anchors.centerIn: parent
                            visible: hwInhalt.laedt
                            spacing: 8
                            QQC2.BusyIndicator { Layout.alignment: Qt.AlignHCenter; running: parent.visible }
                            QQC2.Label {
                                Layout.alignment: Qt.AlignHCenter
                                text: hwWin.aktTab.id === "sensors" ? win.trad("Reading sensors…") : win.trad("Reading hardware…")
                                color: win.textSecondary
                            }
                        }
                        QQC2.Label {   // leer : keine Treffer oder keine Sensoren
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 80, 520)
                            visible: !hwInhalt.laedt && hwWin.gezeigt.length === 0
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.Wrap
                            color: win.textSecondary
                            text: hwWin.suche.trim() !== "" ? win.trad("No matches")
                                  : (hwWin.aktTab.id === "sensors" ? win.trad("No temperature or fan sensors were found. The sensor drivers of the mainboard may need to be loaded (for example with “sensors-detect”).")
                                                                   : win.trad("No information available."))
                        }
                        QQC2.ScrollView {
                            id: hwScroll
                            anchors.fill: parent
                            visible: !hwInhalt.laedt && hwWin.gezeigt.length > 0
                            contentWidth: availableWidth
                            contentHeight: hwKartenSpalte.implicitHeight + 48
                            clip: true
                            ColumnLayout {   // Ränder innerhalb der Rollfläche : sonst schneidet sie die Schatten der Karten ab
                                id: hwKartenSpalte
                                x: 20
                                y: 20
                                width: hwScroll.availableWidth - 40
                                spacing: 16
                                readonly property var reihen: hwWin.zeilen(hwWin.gezeigt, hwInhalt.zweiSpaltig)
                                // Modelle sind Anzahlen, die Daten kommen über den Index : neue Messwerte (alle 2 s) ändern nur die
                                // Bindungen, die Karten bleiben stehen (Hover, Tooltips, gedrückte Knöpfe überleben die Aktualisierung)
                                Repeater {
                                    model: hwKartenSpalte.reihen.length
                                    delegate: RowLayout {   // eine Zeile : ein oder zwei Karten, gleich hoch (bündige Ober- und Unterkanten)
                                        id: hwKartenZeile
                                        required property int index
                                        readonly property var modelData: hwKartenSpalte.reihen[index] || []
                                        Layout.fillWidth: true
                                        spacing: 16
                                        Repeater {
                                            model: hwKartenZeile.modelData.length
                                            delegate: Rectangle {   // Karte
                                                id: hwKarte
                                                required property int index
                                                readonly property var modelData: hwKartenZeile.modelData[index]
                                                                                 || ({ title: "", items: [], cols: [], base: 0, badges: [] })
                                                readonly property bool tabelle: hwKarte.modelData.cols.length > 0
                                                readonly property bool held: hwKarte.modelData.hero === true   // Hauptkarte : Hero-Kopf
                                                // Einträge nach Darstellung : Kopf, Unterzeile, Kacheln, Bildschirme, Zeilen (Indizes in items)
                                                readonly property var rollen: {
                                                    const r = { hero: -1, sub: [], kpi: [], mon: [], zeilen: 0 }
                                                    const its = hwKarte.modelData.items
                                                    for (let i = 0; i < its.length; i++) {
                                                        const ro = its[i].role || ""
                                                        if (ro === "hero") {
                                                            if (r.hero < 0)
                                                                r.hero = i
                                                        } else if (ro === "sub") {
                                                            r.sub.push(i)
                                                        } else if (ro === "kpi") {
                                                            r.kpi.push(i)
                                                        } else if (ro === "mon") {
                                                            r.mon.push(i)
                                                        } else {
                                                            r.zeilen++
                                                        }
                                                    }
                                                    return r
                                                }
                                                Layout.fillWidth: true
                                                Layout.fillHeight: true
                                                Layout.preferredWidth: 1   // gleich breite Karten
                                                Layout.alignment: Qt.AlignTop
                                                implicitHeight: hwKarteCol.implicitHeight + 28
                                                color: "transparent"
                                                KartenFlaeche {}
                                                ColumnLayout {
                                                    id: hwKarteCol
                                                    anchors.left: parent.left
                                                    anchors.right: parent.right
                                                    anchors.top: parent.top
                                                    anchors.margins: 12
                                                    anchors.topMargin: 14
                                                    spacing: 2
                                                    RowLayout {   // Kartentitel : 13 px DemiBold, normale Schreibweise ; Hauptkarten haben den Hero-Kopf
                                                        visible: !hwKarte.held
                                                        Layout.fillWidth: true
                                                        Layout.leftMargin: 8
                                                        Layout.bottomMargin: 6
                                                        spacing: 8
                                                        Kirigami.Icon {
                                                            visible: (hwKarte.modelData.icon || "") !== ""
                                                            source: hwKarte.modelData.icon || ""
                                                            Layout.preferredWidth: 18
                                                            Layout.preferredHeight: 18
                                                        }
                                                        ElideLabel {
                                                            Layout.fillWidth: hwKarte.tabelle
                                                            Layout.maximumWidth: hwKarte.tabelle ? 100000 : Math.max(60, hwKarte.width - 150)   // Plakette direkt dahinter
                                                            text: hwKarte.modelData.title
                                                            font.family: win.uiFont
                                                            font.pixelSize: win.px14
                                                            font.weight: Font.DemiBold
                                                            color: win.textHell
                                                            elide: Text.ElideRight
                                                            Accessible.role: Accessible.Heading
                                                        }
                                                        Repeater {   // Chip bzw. Quelle (Sensoren) : neutrale Glas-Pille
                                                            model: hwKarte.modelData.badges || []
                                                            delegate: GlassPill {
                                                                required property var modelData
                                                                text: modelData
                                                            }
                                                        }
                                                        Item { visible: !hwKarte.tabelle; Layout.fillWidth: true }
                                                        Repeater {   // Tabellenkopf (z. B. Download, Upload, Gesamt)
                                                            model: hwKarte.modelData.cols
                                                            delegate: QQC2.Label {
                                                                required property var modelData
                                                                Layout.preferredWidth: Math.round(110 * win.fontGrow)
                                                                horizontalAlignment: Text.AlignRight
                                                                text: modelData
                                                                font: win.kvLabelFont
                                                                color: win.textSecondary
                                                            }
                                                        }
                                                        Item { visible: hwKarte.tabelle; Layout.preferredWidth: 8 }
                                                    }
                                                    Rectangle {   // Hero-Kopf der Hauptkarten : Gerätesymbol, Produktname 16 px fett, Plaketten, Unterzeile
                                                        id: hwHero
                                                        visible: hwKarte.held
                                                        Layout.fillWidth: true
                                                        Layout.leftMargin: 2
                                                        Layout.rightMargin: 2
                                                        Layout.bottomMargin: 4
                                                        implicitHeight: hwHeroRow.implicitHeight + 10
                                                        radius: win.rCard
                                                        readonly property var heldItem: hwKarte.rollen.hero >= 0 ? hwKarte.modelData.items[hwKarte.rollen.hero] : null
                                                        readonly property string unterzeile: {
                                                            const t = []
                                                            for (let i = 0; i < hwKarte.rollen.sub.length; i++) {
                                                                const it = hwKarte.modelData.items[hwKarte.rollen.sub[i]]
                                                                if (it)
                                                                    t.push(it.d || it.v)
                                                            }
                                                            return t.join(" · ")
                                                        }
                                                        readonly property int rel: hwWin.cur - hwKarte.modelData.base
                                                        readonly property bool gewaehlt: hwInhalt.activeFocus && hwWin.cur >= 0
                                                                                         && ((hwKarte.rollen.hero >= 0 && rel === hwKarte.rollen.hero)
                                                                                             || hwKarte.rollen.sub.indexOf(rel) >= 0)
                                                        color: gewaehlt ? win.selFill(true) : (hwHeroHover.hovered && heldItem !== null ? win.hoverFill : "transparent")
                                                        Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                                                        onGewaehltChanged: if (gewaehlt) hwInhalt.zeigen(hwHero)
                                                        Accessible.role: Accessible.Heading
                                                        Accessible.name: hwHeroTitel.text + (unterzeile !== "" ? ", " + unterzeile : "")
                                                        RowLayout {
                                                            id: hwHeroRow
                                                            anchors.left: parent.left
                                                            anchors.right: parent.right
                                                            anchors.leftMargin: 6
                                                            anchors.rightMargin: 6
                                                            anchors.verticalCenter: parent.verticalCenter
                                                            spacing: 12
                                                            Rectangle {   // Gerätesymbol auf einer Glasfläche im Verlauf des Akzents
                                                                visible: (hwKarte.modelData.icon || "") !== ""
                                                                Layout.preferredWidth: Math.round(42 * win.fontGrow)
                                                                Layout.preferredHeight: Math.round(42 * win.fontGrow)
                                                                Layout.alignment: Qt.AlignTop
                                                                radius: win.rPanel
                                                                gradient: Gradient {
                                                                    GradientStop { position: 0; color: Qt.alpha(win.glanzA, win.darkTheme ? 0.20 : 0.14) }
                                                                    GradientStop { position: 1; color: Qt.alpha(win.glanzB, win.darkTheme ? 0.10 : 0.10) }
                                                                }
                                                                border.width: 1
                                                                border.color: Qt.alpha(win.glanzA, 0.24)
                                                                Kirigami.Icon {
                                                                    anchors.centerIn: parent
                                                                    width: Math.round(26 * win.fontGrow)
                                                                    height: Math.round(26 * win.fontGrow)
                                                                    source: hwKarte.modelData.icon || ""
                                                                }
                                                            }
                                                            ColumnLayout {
                                                                Layout.fillWidth: true
                                                                spacing: 1
                                                                RowLayout {
                                                                    Layout.fillWidth: true
                                                                    spacing: 8
                                                                    QQC2.Label {
                                                                        id: hwHeroTitel
                                                                        // Plaketten direkt neben dem Namen ; gekürzt wird erst, wenn Name und Plaketten nicht mehr passen
                                                                        // aus der Kartenbreite gerechnet (nicht aus der eigenen Zeile : sonst ordnet das Layout endlos neu an) :
                                                                        // Ränder 12 + 2 + 6 je Seite, Symbolfläche mit Abstand, Plaketten mit Abstand
                                                                        Layout.maximumWidth: Math.max(60, hwKarte.width - 40
                                                                                                      - ((hwKarte.modelData.icon || "") !== "" ? Math.round(42 * win.fontGrow) + 12 : 0)
                                                                                                      - hwHeroPillen.implicitWidth - (hwHeroPillen.implicitWidth > 0 ? 8 : 0))
                                                                        textFormat: Text.PlainText
                                                                        text: hwHero.heldItem !== null ? (hwHero.heldItem.d || hwHero.heldItem.v) : hwKarte.modelData.title
                                                                        font.family: win.uiFont
                                                                        font.pixelSize: Math.round(16 * win.fontGrow)
                                                                        font.weight: Font.Bold
                                                                        color: win.textHell
                                                                        elide: Text.ElideRight
                                                                        QQC2.ToolTip.visible: truncated && hwHeroHover.hovered
                                                                        QQC2.ToolTip.text: text
                                                                    }
                                                                    Row {
                                                                        id: hwHeroPillen
                                                                        spacing: 6
                                                                        Repeater {
                                                                            model: hwKarte.modelData.badges || []
                                                                            delegate: GlassPill {
                                                                                required property var modelData
                                                                                text: modelData
                                                                                akzent: true
                                                                            }
                                                                        }
                                                                    }
                                                                    Item { Layout.fillWidth: true }
                                                                }
                                                                ElideLabel {
                                                                    visible: text !== ""
                                                                    Layout.fillWidth: true
                                                                    text: hwHero.unterzeile
                                                                    font.family: win.uiFont
                                                                    font.pixelSize: win.px12
                                                                    color: win.textSecondary
                                                                    elide: Text.ElideRight
                                                                }
                                                            }
                                                        }
                                                        HoverHandler { id: hwHeroHover; cursorShape: hwHero.heldItem !== null ? Qt.PointingHandCursor : Qt.ArrowCursor }
                                                        TapHandler {
                                                            enabled: hwHero.heldItem !== null
                                                            onTapped: {
                                                                hwWin.cur = hwKarte.modelData.base + hwKarte.rollen.hero
                                                                hwWin.kopieren(hwHero.heldItem)
                                                            }
                                                        }
                                                        QQC2.ToolTip.visible: hwHeroHover.hovered && hwHero.heldItem !== null
                                                        QQC2.ToolTip.delay: 900
                                                        QQC2.ToolTip.text: hwHero.heldItem !== null ? hwHero.heldItem.k + ": " + hwHero.heldItem.v + "\\n" + win.trad("Click to copy") : ""
                                                    }
                                                    GridLayout {   // KPI-Kacheln : großer Wert (Tabellenziffern), darunter Name und ggf. eine Unterzeile
                                                        visible: hwKarte.rollen.kpi.length > 0
                                                        Layout.fillWidth: true
                                                        Layout.leftMargin: 8
                                                        Layout.rightMargin: 8
                                                        Layout.topMargin: hwKarte.held ? 2 : 0
                                                        Layout.bottomMargin: 8
                                                        readonly property int kachelMin: Math.round(106 * win.fontGrow)
                                                        // so viele Spalten, wie passen ; reicht eine Zeile nicht, gleichmäßig umbrechen (4 Kacheln : 2 + 2 statt 3 + 1)
                                                        readonly property int passen: Math.max(1, Math.floor((hwKarte.width - 40 + 8) / (kachelMin + 8)))
                                                        readonly property int anzahl: Math.max(1, hwKarte.rollen.kpi.length)
                                                        columns: passen >= anzahl ? anzahl : Math.ceil(anzahl / Math.ceil(anzahl / passen))
                                                        columnSpacing: 8
                                                        rowSpacing: 8
                                                        Repeater {
                                                            model: hwKarte.rollen.kpi.length
                                                            delegate: Rectangle {
                                                                id: hwKachel
                                                                required property int index
                                                                readonly property int idx: hwKarte.rollen.kpi[index] ?? 0
                                                                readonly property var it: hwKarte.modelData.items[idx] || ({ k: "", v: "" })
                                                                readonly property int flat: hwKarte.modelData.base + idx
                                                                readonly property bool gewaehlt: hwInhalt.activeFocus && hwWin.cur === flat
                                                                readonly property bool akzent: hwKarte.modelData.accent === true
                                                                readonly property string unten: (it.ts || it.sub || "").replace(/ (?=\u00b0C|RPM)/g, "\u00a0")   // Zahl und Einheit bleiben zusammen
                                                                // Auslastung in Prozent : zusätzlich ein Balken (-1 : kein Prozentwert)
                                                                readonly property real anteil: {
                                                                    const w = /^(\\d+(?:[.,]\\d+)?)\\s*%$/.exec(String(it.d || it.v || "").trim())
                                                                    return w ? Math.min(1, parseFloat(w[1].replace(",", ".")) / 100) : -1
                                                                }
                                                                Layout.fillWidth: true
                                                                Layout.fillHeight: true
                                                                Layout.preferredWidth: 1
                                                                implicitHeight: hwKachelCol.implicitHeight + 18
                                                                radius: win.rCard
                                                                color: gewaehlt ? win.selFill(true)
                                                                       : hwKachelHover.hovered ? Qt.alpha(Kirigami.Theme.textColor, win.darkTheme ? 0.09 : 0.075)
                                                                       : akzent ? Qt.alpha(Kirigami.Theme.highlightColor, 0.10)
                                                                       : Qt.alpha(Kirigami.Theme.textColor, win.darkTheme ? 0.055 : 0.045)
                                                                border.width: 1
                                                                border.color: gewaehlt ? Qt.alpha(Kirigami.Theme.highlightColor, 0.55)
                                                                              : akzent ? Qt.alpha(Kirigami.Theme.highlightColor, 0.28) : win.kartenRand
                                                                Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                                                                onGewaehltChanged: if (gewaehlt) hwInhalt.zeigen(hwKachel)
                                                                Accessible.role: Accessible.StaticText
                                                                Accessible.name: (it.tl || it.k) + ": " + (it.d || it.v) + (unten !== "" ? ", " + unten : "")
                                                                ColumnLayout {
                                                                    id: hwKachelCol
                                                                    anchors.left: parent.left
                                                                    anchors.right: parent.right
                                                                    anchors.top: parent.top
                                                                    anchors.leftMargin: 10
                                                                    anchors.rightMargin: 6
                                                                    anchors.topMargin: 9
                                                                    spacing: 1
                                                                    QQC2.Label {
                                                                        Layout.fillWidth: true
                                                                        textFormat: Text.PlainText
                                                                        text: hwKachel.it.d || hwKachel.it.v
                                                                        font.family: win.uiFont
                                                                        font.pixelSize: win.px14
                                                                        font.weight: Font.DemiBold
                                                                        font.features: { "tnum": 1 }
                                                                        color: hwKachel.akzent ? win.accentInk : win.textHell
                                                                        // knapp zu lang (« amd-pstate-epp » in einer Viertel-Karte) : erst bis 12 px verkleinern, dann kürzen
                                                                        fontSizeMode: Text.HorizontalFit
                                                                        minimumPixelSize: win.px12
                                                                        elide: Text.ElideRight
                                                                    }
                                                                    QQC2.Label {
                                                                        Layout.fillWidth: true
                                                                        textFormat: Text.PlainText
                                                                        text: hwKachel.it.tl || hwKachel.it.k
                                                                        font.family: win.uiFont
                                                                        font.pixelSize: win.px11
                                                                        color: win.textSecondary
                                                                        elide: Text.ElideRight
                                                                    }
                                                                    QQC2.Label {
                                                                        visible: hwKachel.unten !== ""
                                                                        Layout.fillWidth: true
                                                                        textFormat: Text.PlainText
                                                                        text: hwKachel.unten
                                                                        font.family: win.uiFont
                                                                        font.pixelSize: win.px11
                                                                        font.features: { "tnum": 1 }
                                                                        color: win.textTertiary
                                                                        wrapMode: Text.Wrap
                                                                        maximumLineCount: 2
                                                                        elide: Text.ElideRight
                                                                    }
                                                                    CapacityBar {
                                                                        visible: hwKachel.anteil >= 0
                                                                        anteil: Math.max(0, hwKachel.anteil)
                                                                        Layout.fillWidth: true
                                                                        Layout.rightMargin: 4
                                                                        Layout.topMargin: 6
                                                                        Layout.bottomMargin: 2
                                                                    }
                                                                }
                                                                HoverHandler { id: hwKachelHover; cursorShape: Qt.PointingHandCursor }
                                                                TapHandler {
                                                                    onTapped: {
                                                                        hwWin.cur = hwKachel.flat
                                                                        hwWin.kopieren(hwKachel.it)
                                                                    }
                                                                }
                                                                QQC2.ToolTip.visible: hwKachelHover.hovered
                                                                QQC2.ToolTip.delay: 900
                                                                QQC2.ToolTip.text: hwKachel.it.k + ": " + hwKachel.it.v + "\\n" + win.trad("Click to copy")
                                                            }
                                                        }
                                                    }
                                                    GridLayout {   // Bildschirme : Symbol, Auflösung groß, « Bevorzugt », Name und Diagonale, Anschluss/Hz/Skalierung als Pillen
                                                        visible: hwKarte.rollen.mon.length > 0
                                                        Layout.fillWidth: true
                                                        Layout.leftMargin: 8
                                                        Layout.rightMargin: 8
                                                        Layout.bottomMargin: 4
                                                        columns: Math.max(1, Math.min(hwKarte.rollen.mon.length, Math.floor((hwKarte.width - 40 + 8) / Math.round(348 * win.fontGrow))))
                                                        columnSpacing: 8
                                                        rowSpacing: 8
                                                        Repeater {
                                                            model: hwKarte.rollen.mon.length
                                                            delegate: Rectangle {
                                                                id: hwMon
                                                                required property int index
                                                                readonly property int idx: hwKarte.rollen.mon[index] ?? 0
                                                                readonly property var it: hwKarte.modelData.items[idx] || ({ k: "", v: "" })
                                                                readonly property var m: it.mon || ({})
                                                                readonly property int flat: hwKarte.modelData.base + idx
                                                                readonly property bool gewaehlt: hwInhalt.activeFocus && hwWin.cur === flat
                                                                readonly property var pillen: {
                                                                    const r = []
                                                                    const alle = [m.port, m.hz, m.scale]
                                                                    for (let i = 0; i < alle.length; i++)
                                                                        if (alle[i])
                                                                            r.push(alle[i])
                                                                    return r
                                                                }
                                                                Layout.fillWidth: true
                                                                Layout.preferredWidth: 1
                                                                implicitHeight: hwMonRow.implicitHeight + 22
                                                                radius: win.rCard
                                                                color: gewaehlt ? win.selFill(true)
                                                                       : hwMonHover.hovered ? Qt.alpha(Kirigami.Theme.textColor, win.darkTheme ? 0.09 : 0.075)
                                                                       : Qt.alpha(Kirigami.Theme.textColor, win.darkTheme ? 0.055 : 0.045)
                                                                border.width: 1
                                                                border.color: gewaehlt ? Qt.alpha(Kirigami.Theme.highlightColor, 0.55) : win.hairline
                                                                Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                                                                onGewaehltChanged: if (gewaehlt) hwInhalt.zeigen(hwMon)
                                                                Accessible.role: Accessible.StaticText
                                                                Accessible.name: it.k + ": " + it.v
                                                                RowLayout {
                                                                    id: hwMonRow
                                                                    anchors.left: parent.left
                                                                    anchors.right: parent.right
                                                                    anchors.leftMargin: 12
                                                                    anchors.rightMargin: 12
                                                                    anchors.verticalCenter: parent.verticalCenter
                                                                    spacing: 14
                                                                    Kirigami.Icon {
                                                                        source: "video-display"
                                                                        Layout.preferredWidth: Math.round(40 * win.fontGrow)
                                                                        Layout.preferredHeight: Math.round(40 * win.fontGrow)
                                                                        Layout.alignment: Qt.AlignTop
                                                                    }
                                                                    ColumnLayout {
                                                                        Layout.fillWidth: true
                                                                        spacing: 3
                                                                        RowLayout {
                                                                            Layout.fillWidth: true
                                                                            spacing: 8
                                                                            QQC2.Label {
                                                                                textFormat: Text.PlainText
                                                                                text: hwMon.m.res || hwMon.it.v
                                                                                font.family: win.uiFont
                                                                                font.pixelSize: Math.round(16 * win.fontGrow)
                                                                                font.weight: Font.Bold
                                                                                font.features: { "tnum": 1 }
                                                                            }
                                                                            GlassPill {
                                                                                text: hwMon.m.pref === true ? win.trad("Preferred") : ""
                                                                                akzent: true
                                                                            }
                                                                            Item { Layout.fillWidth: true }
                                                                        }
                                                                        QQC2.Label {
                                                                            visible: text !== ""
                                                                            Layout.fillWidth: true
                                                                            textFormat: Text.PlainText
                                                                            text: hwMon.m.name && hwMon.m.inch ? hwMon.m.name + " · " + hwMon.m.inch : (hwMon.m.name || hwMon.m.inch || "")
                                                                            font.family: win.uiFont
                                                                            font.pixelSize: win.px12
                                                                            color: win.textSecondary
                                                                            elide: Text.ElideRight
                                                                        }
                                                                        Flow {
                                                                            Layout.fillWidth: true
                                                                            Layout.topMargin: 3
                                                                            spacing: 6
                                                                            Repeater {
                                                                                model: hwMon.pillen
                                                                                delegate: GlassPill {
                                                                                    required property var modelData
                                                                                    text: modelData
                                                                                }
                                                                            }
                                                                        }
                                                                    }
                                                                }
                                                                HoverHandler { id: hwMonHover; cursorShape: Qt.PointingHandCursor }
                                                                TapHandler {
                                                                    onTapped: {
                                                                        hwWin.cur = hwMon.flat
                                                                        hwWin.kopieren(hwMon.it)
                                                                    }
                                                                }
                                                                QQC2.ToolTip.visible: hwMonHover.hovered
                                                                QQC2.ToolTip.delay: 900
                                                                QQC2.ToolTip.text: hwMon.it.v + "\\n" + win.trad("Click to copy")
                                                            }
                                                        }
                                                    }
                                                    GridLayout {   // Zeilen ; geteilte Karten (Hauptplatine) : Temperaturen links, Lüfter rechts
                                                        id: hwKarteGrid
                                                        readonly property bool geteilt: hwKarte.modelData.split === true && hwInhalt.zweiSpaltig
                                                        // Hauptkarten : Details im 2-Spalten-Raster, sobald die Karte breit genug ist
                                                        readonly property bool raster: hwKarte.held && !geteilt && hwKarte.width >= Math.round(440 * win.fontGrow)
                                                        // Spaltenbreite aus der Kartenbreite (nicht aus dem Raster selbst : keine Bindungsschleife) ; Schlüssel
                                                        // höchstens 42 %, und ein Wert, der in der halben Spalte nicht Platz hat, bekommt beide Spalten
                                                        readonly property real spalteW: (hwKarte.width - 24 - columnSpacing) / 2
                                                        readonly property int rasterKey: Math.min(Math.round(spalteW * 0.42), Math.round(200 * win.fontGrow))
                                                        readonly property int zeichen: Math.max(12, Math.floor((spalteW - rasterKey - 28) / (7.2 * win.fontGrow)))
                                                        readonly property var pos: raster ? hwWin.raster(hwKarte.modelData.items, zeichen) : []
                                                        readonly property int links: zaehlen(0)
                                                        readonly property int rechts: zaehlen(1)
                                                        function zaehlen(c) {
                                                            let n = 0
                                                            const its = hwKarte.modelData.items
                                                            for (let i = 0; i < its.length; i++)
                                                                if ((its[i].col || 0) === c) n++
                                                            return n
                                                        }
                                                        visible: hwKarte.rollen.zeilen > 0
                                                        Layout.fillWidth: true
                                                        columns: geteilt || raster ? 2 : 1
                                                        columnSpacing: 16
                                                        rowSpacing: 2
                                                        Repeater {   // Spaltenköpfe der geteilten Karte
                                                            model: hwKarteGrid.geteilt ? [win.trad("Temperatures"), win.trad("Fans")] : []
                                                            delegate: QQC2.Label {
                                                                required property var modelData
                                                                required property int index
                                                                Layout.row: 0
                                                                Layout.column: index
                                                                Layout.fillWidth: true
                                                                Layout.preferredWidth: 1
                                                                Layout.leftMargin: 8
                                                                Layout.bottomMargin: 2
                                                                text: modelData
                                                                font: win.kvLabelFont
                                                                color: win.textTertiary
                                                                elide: Text.ElideRight
                                                                Accessible.role: Accessible.Heading
                                                            }
                                                        }
                                                    Repeater {
                                                        model: hwKarte.modelData.items.length
                                                        delegate: Rectangle {   // Zeile : Klick (oder Eingabe) kopiert den Wert
                                                            id: hwZeile
                                                            required property int index
                                                            readonly property var modelData: hwKarte.modelData.items[index] || ({ k: "", v: "" })
                                                            readonly property int flat: hwKarte.modelData.base + index
                                                            readonly property bool gewaehlt: hwInhalt.activeFocus && hwWin.cur === flat
                                                            readonly property var zellen: modelData.cells || []
                                                            readonly property int spalte: modelData.col || 0
                                                            // geteilt : halbe Spalte (auch die Zeile darunter, damit ihr Wert mit der linken Spalte fluchtet)
                                                            readonly property int schluesselW: hwKarteGrid.raster ? hwKarteGrid.rasterKey
                                                                                               : hwKarteGrid.geteilt ? Math.min(Math.round((hwKarteGrid.width - hwKarteGrid.columnSpacing) / 4), Math.round(220 * win.fontGrow))
                                                                                               : Math.min(Math.round(hwKarte.width * 0.38), Math.round(280 * win.fontGrow))
                                                            // geteilt : Zeile 0 sind die Köpfe ; die Zeile über beide Spalten (Lüfterregelung) folgt unten
                                                            readonly property var zelle: hwKarteGrid.pos[index] || [0, 0, 1]
                                                            visible: (modelData.role || "") === ""   // Kopf, Kacheln und Bildschirme stehen oben
                                                            Layout.row: hwKarteGrid.raster ? zelle[0] : !hwKarteGrid.geteilt ? index
                                                                        : spalte === 0 ? 1 + index
                                                                        : spalte === 1 ? 1 + index - hwKarteGrid.links
                                                                        : 1 + Math.max(hwKarteGrid.links, hwKarteGrid.rechts) + index - hwKarteGrid.links - hwKarteGrid.rechts
                                                            Layout.column: hwKarteGrid.raster ? zelle[1] : hwKarteGrid.geteilt && spalte === 1 ? 1 : 0
                                                            Layout.columnSpan: hwKarteGrid.raster ? zelle[2] : hwKarteGrid.geteilt && spalte === 2 ? 2 : 1
                                                            Layout.topMargin: hwKarteGrid.geteilt && spalte === 2 ? 8 : 0
                                                            Layout.preferredWidth: 1   // beide Spalten gleich breit
                                                            Layout.alignment: Qt.AlignTop
                                                            Layout.fillWidth: true
                                                            implicitHeight: Math.max(Math.round(26 * win.fontGrow), hwZeileRow.implicitHeight + 8)
                                                            radius: win.rCard
                                                            color: gewaehlt ? win.selFill(true) : (hwZeileHover.hovered ? win.hoverFill : "transparent")
                                                            Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                                                            onGewaehltChanged: if (gewaehlt) hwInhalt.zeigen(hwZeile)
                                                            Accessible.role: Accessible.StaticText
                                                            Accessible.name: (modelData.k !== "" ? modelData.k + ": " : "") + modelData.v + (modelData.sub ? ", " + modelData.sub : "")
                                                            RowLayout {
                                                                id: hwZeileRow
                                                                anchors.left: parent.left
                                                                anchors.right: parent.right
                                                                anchors.leftMargin: 8
                                                                anchors.rightMargin: 8
                                                                anchors.verticalCenter: parent.verticalCenter
                                                                spacing: 12
                                                                QQC2.Label {
                                                                    visible: hwZeile.modelData.k !== ""
                                                                    // Schlüsselspalte : 38 % der Karte, in breiten Karten höchstens 280 px (sonst rücken Schlüssel und Wert auseinander)
                                                                    Layout.preferredWidth: hwKarte.tabelle ? -1 : hwZeile.schluesselW
                                                                    Layout.maximumWidth: hwKarte.tabelle ? 100000 : hwZeile.schluesselW
                                                                    Layout.fillWidth: hwKarte.tabelle
                                                                    Layout.alignment: Qt.AlignTop
                                                                    textFormat: Text.PlainText
                                                                    text: hwZeile.modelData.k
                                                                    font: win.kvLabelFont
                                                                    color: win.textSecondary
                                                                    wrapMode: Text.Wrap
                                                                }
                                                                ColumnLayout {   // Wert (oder bei Tabellen : nichts, die Zellen folgen)
                                                                    visible: hwZeile.zellen.length === 0
                                                                    Layout.fillWidth: true
                                                                    spacing: 0
                                                                    QQC2.Label {
                                                                        Layout.fillWidth: true
                                                                        textFormat: Text.PlainText
                                                                        text: hwZeile.modelData.d || hwZeile.modelData.v   // gekürzt ; vollständig im Tooltip und beim Kopieren
                                                                        font.family: win.uiFont
                                                                        font.pixelSize: win.px13
                                                                        font.weight: hwZeile.modelData.k === "" && hwZeile.index === 0 ? Font.DemiBold : Font.Normal
                                                                        font.features: { "tnum": 1 }
                                                                        color: win.textHell
                                                                        wrapMode: Text.Wrap
                                                                    }
                                                                    QQC2.Label {
                                                                        Layout.fillWidth: true
                                                                        visible: (hwZeile.modelData.sub || "") !== ""
                                                                        textFormat: Text.PlainText
                                                                        text: hwZeile.modelData.sub || ""
                                                                        font.family: win.uiFont
                                                                        font.pixelSize: win.px11
                                                                        font.features: { "tnum": 1 }
                                                                        color: win.textSecondary
                                                                    }
                                                                }
                                                                Repeater {   // Tabellenzellen : rechtsbündig, Tabellenziffern, gleich breit wie der Kopf
                                                                    model: hwZeile.zellen
                                                                    delegate: QQC2.Label {
                                                                        required property var modelData
                                                                        required property int index
                                                                        Layout.preferredWidth: Math.round(110 * win.fontGrow)
                                                                        horizontalAlignment: Text.AlignRight
                                                                        text: modelData
                                                                        font.family: win.uiFont
                                                                        font.pixelSize: win.px13
                                                                        font.weight: index === 2 ? Font.DemiBold : Font.Normal
                                                                        font.features: { "tnum": 1 }
                                                                    }
                                                                }
                                                            }
                                                            HoverHandler { id: hwZeileHover; cursorShape: Qt.PointingHandCursor }
                                                            TapHandler {
                                                                onTapped: {
                                                                    hwWin.cur = hwZeile.flat
                                                                    hwWin.kopieren(hwZeile.modelData)
                                                                }
                                                            }
                                                            QQC2.ToolTip.visible: hwZeileHover.hovered
                                                            QQC2.ToolTip.delay: 900
                                                            QQC2.ToolTip.text: (hwZeile.modelData.d ? hwZeile.modelData.v + "\\n" : "") + win.trad("Click to copy")
                                                        }
                                                    }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        FocusRing { shown: hwInhalt.activeFocus && hwWin.cur < 0; innerRadius: 0; anchors.margins: 2 }
                    }
                }

                SanfteLinie { Layout.fillWidth: true; Layout.preferredHeight: 1 }
                // Fußzeile
                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 56
                    Layout.leftMargin: 16
                    Layout.rightMargin: 16
                    spacing: 8
                    QQC2.Button {   // Speicherbänke brauchen Root : nur auf Wunsch, mit Rückfrage von Plasma
                        visible: (hwWin.aktTab.id === "cpu" || hwWin.aktTab.id === "ram") && hwWin.report.needsRoot === true
                        icon.name: "dialog-password"
                        text: win.trad("Read slot details (administrator)")
                        // schmales Fenster (ab 820 px) : nur das Symbol, sonst ist die Fußzeile breiter als das Fenster (Deutsch, Polnisch …)
                        display: hwWin.width < Math.round(1100 * win.fontGrow) ? QQC2.AbstractButton.IconOnly : QQC2.AbstractButton.TextBesideIcon
                        Accessible.name: text
                        onClicked: backend.readPrivileged()
                        QQC2.ToolTip.visible: hovered && display === QQC2.AbstractButton.IconOnly
                        QQC2.ToolTip.delay: 600
                        QQC2.ToolTip.text: text
                    }
                    QQC2.Label {   // Rückmeldung nach dem Kopieren ; darf schrumpfen (unsichtbar nimmt sie sonst Platz weg)
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: "✓ " + win.trad("Copied to clipboard")
                        color: win.badgeText(win.sysGreen)
                        elide: Text.ElideRight
                        opacity: hwWin.copied ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                        Accessible.role: Accessible.StaticText
                        Accessible.name: hwWin.copied ? text : ""
                    }
                    QQC2.Button {
                        text: win.trad("Copy specs")
                        icon.name: "edit-copy"
                        enabled: hwWin.overview.length > 0
                        onClicked: {
                            backend.copySpecs()
                            hwWin.copied = true
                            hwCopiedTimer.restart()
                        }
                    }
                    QQC2.Button {
                        text: win.trad("Export full report…")
                        icon.name: "document-export"
                        enabled: hwWin.reportReady
                        onClicked: hwExportMenuL.openMenu()
                        LazyMenu {
                            id: hwExportMenuL
                            sourceComponent: QQC2.Menu {
                                QQC2.MenuItem {
                                    text: win.trad("Text report") + " (.txt)"
                                    icon.name: "text-plain"
                                    onTriggered: hwWin.startExport("txt")
                                }
                                QQC2.MenuItem {
                                    text: win.trad("JSON report") + " (.json)"
                                    icon.name: "application-json"
                                    onTriggered: hwWin.startExport("json")
                                }
                            }
                        }
                    }
                    QQC2.Button {
                        text: win.trad("Close")
                        icon.name: "window-close"
                        onClicked: hwWin.close()
                    }
                }
            }
        }
    }

    // trimDialog : TRIM braucht Administratorrechte und kann dauern, deshalb erst nach Rückfrage
    QQC2.Dialog {
        id: trimDialog
        modal: true
        anchors.centerIn: QQC2.Overlay.overlay
        title: win.trad("SSD optimization")
        width: 440
        standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel
        contentItem: ColumnLayout {
            spacing: 8
            QQC2.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: win.trad("DriveDeck runs “fstrim” on all mounted drives that support it. This needs administrator rights and can take a while.")
            }
            QQC2.Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                opacity: 0.75
                text: win.trad("Continue?")
            }
        }
        onAccepted: backend.trimSsd()
    }

    // aProposDialog : fenêtre « À propos de DriveDeck »
    Loader {   // Über DriveDeck : entsteht erst beim ersten Öffnen (schnellerer Start), bleibt danach erhalten
        id: aboutDialogLoader
        active: false
        readonly property bool offen: item !== null && (item as QQC2.Dialog) !== null && (item as QQC2.Dialog).visible
        sourceComponent: QQC2.Dialog {
            id: aboutDialog
            objectName: "aboutDialog"
            property bool lizenzOffen: false
            property string lizenz: ""
            modal: true
            anchors.centerIn: QQC2.Overlay.overlay
            width: Math.min(Math.round(540 * win.fontGrow), win.width - 2 * Kirigami.Units.gridUnit)
            height: Math.min(implicitHeight, win.height - 2 * Kirigami.Units.gridUnit)   // höher als das Fenster nie : der Inhalt scrollt
            padding: 20
            rightPadding: 4
            topPadding: 4
            title: win.trad("About DriveDeck")
            closePolicy: QQC2.Popup.CloseOnEscape | QQC2.Popup.CloseOnPressOutside
            Kirigami.Theme.colorSet: Kirigami.Theme.Window
            Kirigami.Theme.inherit: false
            background: Rectangle {   // Fläche wie die Einstellungen
                radius: win.rPanel
                color: Kirigami.Theme.backgroundColor
                border.width: 1
                border.color: win.hairline
            }
            header: Item {
                implicitHeight: Math.round(48 * win.fontGrow)
                QQC2.Label {
                    x: 20
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: aboutDialog.title
                    font.family: win.uiFont
                    font.weight: Font.DemiBold
                    font.pixelSize: win.px15
                    Accessible.role: Accessible.Heading
                }
                QQC2.ToolButton {
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    icon.name: "window-close"
                    display: QQC2.AbstractButton.IconOnly
                    text: win.trad("Close")
                    Accessible.name: win.trad("Close")
                    onClicked: aboutDialog.close()
                }
            }
            footer: Item {
                implicitHeight: ueberFuss.implicitHeight + 24
                Hairline { width: parent.width }
                RowLayout {
                    id: ueberFuss
                    anchors.fill: parent
                    anchors.leftMargin: 20
                    anchors.rightMargin: 20
                    spacing: 8
                    QQC2.Button {
                        objectName: "aboutLicense"
                        text: aboutDialog.lizenzOffen ? win.trad("Hide license text") : win.trad("Show license text")
                        icon.name: "view-list-text"
                        onClicked: {
                            if (aboutDialog.lizenz === "")
                                aboutDialog.lizenz = backend.licenseText()
                            if (aboutDialog.lizenz === "")   // nicht mitinstalliert : die Fassung auf GitHub
                                Qt.openUrlExternally(aboutInfo.repository + "/blob/main/COPYING")
                            else
                                aboutDialog.lizenzOffen = !aboutDialog.lizenzOffen
                        }
                    }
                    Item { Layout.fillWidth: true }
                    QQC2.Button {
                        id: ueberZu
                        text: win.trad("Close")
                        icon.name: "dialog-close"
                        onClicked: aboutDialog.close()
                    }
                }
            }
            onAboutToShow: {
                lizenzOffen = false
                const fl = ueberScroll.contentItem as Flickable
                if (fl)
                    fl.contentY = 0
            }
            onOpened: ueberZu.forceActiveFocus(Qt.PopupFocusReason)

            contentItem: QQC2.ScrollView {
                id: ueberScroll
                contentWidth: availableWidth
                contentHeight: ueberInhalt.implicitHeight
                background: Rectangle { color: (aboutDialog.background as Rectangle).color }   // deckend, siehe Einstellungen
                QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
                ColumnLayout {
                    id: ueberInhalt
                    width: ueberScroll.width - Math.max(16, Math.ceil(ueberScroll.QQC2.ScrollBar.vertical.implicitWidth) + 6)
                    spacing: 10

                    Item {   // Kopfkarte im Umgebungslicht des Themas, wie in Flusel
                        Layout.fillWidth: true
                        implicitHeight: kopfZeile.implicitHeight + 40
                        Rectangle {
                            anchors.fill: parent
                            radius: 14
                            color: win.groundColor
                        }
                        layer.enabled: true   // Verläufe in scrollendem Inhalt, siehe CapacityBar
                        Licht { ecke: 14; mx: 0.12; my: 0; rx: 0.55; ry: 1.1; ton: Qt.alpha(win.glanzA, win.darkTheme ? 0.34 : 0.24) }
                        Licht { ecke: 14; mx: 0.95; my: 1; rx: 0.50; ry: 1.0; ton: Qt.alpha(win.glanzB, win.darkTheme ? 0.28 : 0.20) }
                        Rectangle {
                            anchors.fill: parent
                            radius: 14
                            color: "transparent"
                            border.width: 1
                            border.color: win.hairline
                        }
                        RowLayout {
                            id: kopfZeile
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.leftMargin: 20
                            anchors.rightMargin: 20
                            spacing: 20
                            Image {
                                visible: aboutInfo.icon !== ""
                                source: aboutInfo.icon
                                readonly property bool vektor: aboutInfo.icon.endsWith(".svg")
                                Layout.preferredWidth: 88
                                Layout.preferredHeight: 88
                                sourceSize.width: vektor ? 88 : 176
                                sourceSize.height: vektor ? 88 : 176
                                fillMode: Image.PreserveAspectFit
                                smooth: true
                                mipmap: !vektor
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                RowLayout {
                                    spacing: 10
                                    QQC2.Label {
                                        text: "DriveDeck"
                                        font.family: win.uiFont
                                        font.pixelSize: Math.round(24 * win.fontGrow)
                                        font.weight: Font.Bold
                                        color: win.textHell
                                    }
                                    Rectangle {
                                        radius: height / 2
                                        implicitHeight: Math.round(22 * win.fontGrow)
                                        implicitWidth: ueberVersion.implicitWidth + 18
                                        color: Qt.alpha(win.glanzA, 0.16)
                                        border.width: 1
                                        border.color: Qt.alpha(win.glanzA, 0.40)
                                        QQC2.Label {
                                            id: ueberVersion
                                            anchors.centerIn: parent
                                            text: "Version " + aboutInfo.version
                                            font.family: win.uiFont
                                            font.pixelSize: win.px11
                                            font.weight: Font.DemiBold
                                            color: win.glanzText
                                        }
                                    }
                                }
                                QQC2.Label {
                                    Layout.fillWidth: true
                                    wrapMode: Text.Wrap
                                    font.family: win.uiFont
                                    font.pixelSize: win.px13
                                    color: win.textHell
                                    text: win.trad("Your folders, drives, network locations, printers and devices in one window for KDE Plasma.")
                                }
                                QQC2.Label {
                                    Layout.fillWidth: true
                                    wrapMode: Text.Wrap
                                    font.family: win.uiFont
                                    font.pixelSize: win.px12
                                    color: win.textSecondary
                                    text: win.trad("Made by Christian (elbecode-dev) with help from his son Leon, based on Fenestra “This PC” by naykkalak.")
                                }
                            }
                        }
                    }

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: 10
                        rowSpacing: 10
                        LinkKarte {
                            objectName: "aboutWebsite"
                            titel: win.trad("Website")
                            text: "www.elbecode.dev"
                            ziel: aboutInfo.website
                            strich: "M21,12 A9,9 0 1 1 3,12 A9,9 0 1 1 21,12 Z M3,12 H21 M12,3 C17,8 17,16 12,21 C7,16 7,8 12,3 Z"
                        }
                        LinkKarte {
                            objectName: "aboutMail"
                            titel: win.trad("E-mail")
                            text: aboutInfo.mail
                            ziel: "mailto:" + aboutInfo.mail
                            strich: "M5,5 H19 A2,2 0 0 1 21,7 V17 A2,2 0 0 1 19,19 H5 A2,2 0 0 1 3,17 V7 A2,2 0 0 1 5,5 Z M3.5,7 L12,13 L20.5,7"
                        }
                        LinkKarte {
                            objectName: "aboutGithub"
                            titel: "GitHub"
                            text: "elbecode-dev/DriveDeck"
                            ziel: aboutInfo.repository
                            strich: "M8,7 L3,12 L8,17 M16,7 L21,12 L16,17 M13.5,4.5 L10.5,19.5"
                        }
                        LinkKarte {   // das Gelb von Buy Me a Coffee, wie das Schild auf der GitHub-Seite
                            objectName: "aboutCoffee"
                            titel: win.trad("Buy me a coffee")
                            text: "buymeacoffee.com/elbecode"
                            ziel: aboutInfo.coffee
                            strich: "M4,9 H17 V15 A5,5 0 0 1 12,20 H9 A5,5 0 0 1 4,15 Z M17,10 H18.5 A2.75,2.75 0 0 1 18.5,15.5 H17 M8,3 V5.5 M12.5,3 V5.5"
                            ton: "#1a1400"
                            tinte: "#1a1400"
                            tinteLeise: "#4a3d00"
                            fuellung: pressed ? "#f0cf00" : hovered ? "#ffe433" : "#ffdd00"
                            rand: "#e0c200"
                        }
                    }

                    SectionLabel { text: win.trad("Licenses"); Layout.topMargin: 6 }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Repeater {
                            model: aboutInfo.licenses
                            delegate: ColumnLayout {
                                id: lizenzZeile
                                required property var modelData
                                required property int index
                                Layout.fillWidth: true
                                spacing: 0
                                Hairline { visible: lizenzZeile.index > 0 }
                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.topMargin: 5
                                    Layout.bottomMargin: 5
                                    spacing: 12
                                    QQC2.Label {
                                        text: lizenzZeile.modelData.name
                                        textFormat: Text.PlainText
                                        font.family: win.uiFont
                                        font.pixelSize: win.px12
                                        font.weight: Font.Medium
                                        color: win.textHell
                                    }
                                    QQC2.Label {
                                        Layout.fillWidth: true
                                        text: lizenzZeile.modelData.by
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        font.family: win.uiFont
                                        font.pixelSize: win.px12
                                        color: win.textSecondary
                                    }
                                    QQC2.Label {
                                        text: lizenzZeile.modelData.license
                                        textFormat: Text.PlainText
                                        font.family: win.uiFont
                                        font.pixelSize: win.px12
                                        color: win.textSecondary
                                    }
                                }
                            }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        visible: aboutDialog.lizenzOffen
                        implicitHeight: Math.round(220 * win.fontGrow)
                        radius: 10
                        color: win.groundColor
                        border.width: 1
                        border.color: win.hairline
                        onVisibleChanged: if (visible) Qt.callLater(ueberZeigen)
                        function ueberZeigen() {   // der Text steht unter der Liste : ins Bild rollen
                            const fl = ueberScroll.contentItem as Flickable
                            if (fl)
                                fl.contentY = Math.max(0, Math.min(fl.contentHeight - fl.height, y - 30))
                        }
                        QQC2.ScrollView {
                            anchors.fill: parent
                            anchors.margins: 10
                            contentWidth: availableWidth
                            QQC2.Label {
                                objectName: "aboutLicenseText"
                                width: parent ? parent.width - 14 : 0
                                text: aboutDialog.lizenzOffen ? aboutDialog.lizenz : ""
                                textFormat: Text.PlainText
                                wrapMode: Text.Wrap
                                font.family: win.uiFont
                                font.pixelSize: win.px12
                                color: win.textSecondary
                            }
                        }
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        Layout.topMargin: 2
                        wrapMode: Text.Wrap
                        font.family: win.uiFont
                        font.pixelSize: win.px11
                        color: win.textTertiary
                        text: win.trad("This software is neither affiliated with nor endorsed by Microsoft Corporation. Windows is a trademark of Microsoft Corporation.")
                    }
                }
            }
        }
    }

    // ---- Einstellungen (Strg+, · « Configure DriveDeck » in Ribbon und kompakter Leiste · Rechtsklick auf die Leiste) : alle App-Einstellungen an einem Ort
    function openSettings() {
        lazy(settingsDialogLoader).open()
    }
    Loader {   // Einstellungen : entsteht erst beim ersten Öffnen (schnellerer Start), bleibt danach erhalten
        id: settingsDialogLoader
        active: false
        // « as QQC2.Dialog », nicht Popup : der Plasma-Stil liefert Dialog und Popup als getrennte Typen (nur die Vorlage ist gemeinsam)
        readonly property bool offen: item !== null && (item as QQC2.Dialog) !== null && (item as QQC2.Dialog).visible
        sourceComponent: QQC2.Dialog {
            id: settingsDialog
            objectName: "settingsDialog"
            modal: true
            anchors.centerIn: QQC2.Overlay.overlay
            width: Math.min(Math.round(440 * win.fontGrow), win.width - 2 * Kirigami.Units.gridUnit)
            // höher als das Fenster wird der Dialog nie : der Inhalt scrollt (kleinstes Fenster 800 × 520)
            height: Math.min(implicitHeight, win.height - 2 * Kirigami.Units.gridUnit)
            padding: 20
            rightPadding: 4   // die Bildlaufleiste steht im Rand, der Inhalt hält trotzdem 20 px Abstand
            topPadding: 12
            title: win.trad("Settings")
            standardButtons: QQC2.Dialog.Close
            closePolicy: QQC2.Popup.CloseOnEscape | QQC2.Popup.CloseOnPressOutside
            Kirigami.Theme.colorSet: Kirigami.Theme.Window
            Kirigami.Theme.inherit: false
            // Fläche wie die Seitenspalten : deckend (hinter einem Dialog gibt es keinen Blur, Durchscheinen störte das Lesen),
            // Panel-Radius, eine Haarlinie statt Rahmen
            background: Rectangle {
                radius: win.rPanel
                color: Kirigami.Theme.backgroundColor
                border.width: 1
                border.color: win.hairline
            }
            // eigene Kopfzeile : Titel bündig mit dem Inhalt (20 px), Schließen-Symbol rechts (Esc und « Close » gehen ebenso)
            header: Item {
                implicitHeight: Math.round(48 * win.fontGrow)
                QQC2.Label {
                    x: 20
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: settingsDialog.title
                    font.family: win.uiFont
                    font.weight: Font.DemiBold
                    font.pixelSize: win.px15
                    Accessible.role: Accessible.Heading
                }
                QQC2.ToolButton {
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    icon.name: "window-close"
                    display: QQC2.AbstractButton.IconOnly
                    text: win.trad("Close")
                    Accessible.name: win.trad("Close")
                    onClicked: settingsDialog.close()
                }
            }
            onAboutToShow: {
                setName.text = win.customName
                const fl = setScroll.contentItem as Flickable
                if (fl)
                    fl.contentY = 0
            }
            onOpened: setName.forceActiveFocus(Qt.TabFocusReason)
            Connections {   // mit Tab auf ein verdecktes Element : ins Bild rollen
                target: win
                enabled: settingsDialog.visible
                function onActiveFocusItemChanged() { settingsDialog.insBild(win.activeFocusItem) }
            }
            function insBild(it) {
                const fl = setScroll.contentItem as Flickable
                if (!fl || !it)
                    return
                let p = it
                while (p && p !== setInhalt)
                    p = p.parent
                if (!p)
                    return
                const y = it.mapToItem(setInhalt, 0, 0).y, rand = 28
                if (y - rand < fl.contentY)
                    fl.contentY = Math.max(0, y - rand)
                else if (y + it.height + rand > fl.contentY + fl.height)
                    fl.contentY = Math.max(0, Math.min(fl.contentHeight - fl.height, y + it.height + rand - fl.height))
            }
            onClosed: if (setName.text !== win.customName) backend.setCustomName(setName.text)   // Name auch ohne Eingabetaste übernehmen

            contentItem: QQC2.ScrollView {
                id: setScroll
                objectName: "setScroll"
                contentWidth: availableWidth
                contentHeight: setInhalt.implicitHeight
                // deckender Grund : sonst zeichnen die Karten dahinter ihre Symbole durch den scrollenden Inhalt
                // (Farbe vom Dialog : die ScrollView selbst hat den Farbsatz der Ansicht, das gäbe einen sichtbaren Kasten)
                background: Rectangle { color: (settingsDialog.background as Rectangle).color }
                QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff
                ColumnLayout {
                    id: setInhalt
                    width: setScroll.width - Math.max(16, Math.ceil(setScroll.QQC2.ScrollBar.vertical.implicitWidth) + 6)   // immer frei : kein Umbruch, wenn die Leiste erscheint
                    spacing: 8

                    // 1 · Farben (wie in Flux, Flusel und TaskDeck)
                    SectionLabel { text: win.trad("Design") }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 6
                        Repeater {
                            model: [{ code: "system", name: win.trad("System") }, { code: "light", name: win.trad("Light") },
                                    { code: "dark", name: win.trad("Dark") }]
                            delegate: WahlChip {
                                required property var modelData
                                objectName: "setDesign_" + modelData.code
                                text: modelData.name
                                gewaehlt: backend.appearance === modelData.code
                                onClicked: backend.setAppearance(modelData.code)
                            }
                        }
                    }
                    SectionLabel { text: win.trad("Color theme"); Layout.topMargin: 4 }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 6
                        Repeater {
                            model: [{ code: "aurora", name: win.trad("Aurora") }, { code: "ocean", name: win.trad("Ocean") },
                                    { code: "forest", name: win.trad("Forest") }, { code: "amber", name: win.trad("Amber") },
                                    { code: "rose", name: win.trad("Rose") }, { code: "desktop", name: win.trad("Desktop") }]
                            delegate: WahlChip {
                                required property var modelData
                                objectName: "setTheme_" + modelData.code
                                text: modelData.name
                                gewaehlt: backend.colorTheme === modelData.code
                                punkte: {
                                    const stand = backend.themeTones   // neu lesen, wenn sich die Farben von Plasma ändern
                                    return backend.tonesOf(modelData.code, win.darkTheme)
                                }
                                onClicked: backend.setColorTheme(modelData.code)
                            }
                        }
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        font: win.kvLabelFont
                        color: win.textSecondary
                        text: win.trad("“System” with “Desktop” uses the colors of your Plasma desktop.")
                    }

                    Hairline { Layout.topMargin: 8; Layout.bottomMargin: 8 }

                    // 2 · Darstellung
                    SectionLabel { text: win.trad("Appearance") }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        QQC2.Label {
                            text: win.trad("Application name:")
                            color: win.textSecondary
                        }
                        QQC2.TextField {
                            id: setName
                            objectName: "setName"
                            Layout.fillWidth: true
                            maximumLength: 40
                            placeholderText: win.trad("This PC")
                            Accessible.name: win.trad("Application name:")
                            onEditingFinished: if (text !== win.customName) backend.setCustomName(text)
                        }
                        QQC2.Button {
                            text: win.trad("Reset")
                            enabled: win.customName !== "" || setName.text !== ""
                            onClicked: { setName.text = ""; backend.setCustomName("") }
                        }
                    }
                    QQC2.Switch {
                        Layout.fillWidth: true
                        text: win.trad("Always use the compact toolbar")
                        checked: backend.compactToolbar
                        onToggled: { backend.setCompactToolbar(checked); checked = Qt.binding(function() { return backend.compactToolbar }) }
                    }
                    QQC2.Switch {   // Issue #4 : farbige oder einfarbige (symbolische) Symbole in Ribbon und kompakter Leiste
                        objectName: "setMonoIcons"
                        Layout.fillWidth: true
                        text: win.trad("Monochrome toolbar icons")
                        checked: backend.monoToolbarIcons
                        onToggled: { backend.setMonoToolbarIcons(checked); checked = Qt.binding(function() { return backend.monoToolbarIcons }) }
                    }
                    QQC2.Switch {   // Issue #6 : Modell des Rechners oder wie früher « This PC · 12 items » im Kopf der Seitenleiste
                        objectName: "setPcModel"
                        Layout.fillWidth: true
                        text: win.trad("Show the PC model instead of the item count")
                        checked: win.showPcModel
                        onToggled: { backend.setShowPcModel(checked); checked = Qt.binding(function() { return win.showPcModel }) }
                    }
                    QQC2.Label {   // Issue #5 : Fensterknöpfe und Fensterrahmen
                        Layout.topMargin: 4
                        text: win.trad("Window")
                        color: win.textSecondary
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        QQC2.Label {
                            text: win.trad("Window buttons:")
                            opacity: setWinButtons.enabled ? 1 : 0.5
                        }
                        QQC2.ComboBox {
                            id: setWinButtons
                            objectName: "setWinButtons"
                            Layout.fillWidth: true
                            enabled: !win.sysDeko   // mit dem Systemrahmen zeichnet KWin die Knöpfe
                            model: [win.trad("Traffic lights"), win.trad("Plasma style")]
                            currentIndex: backend.windowButtons === "plasma" ? 1 : 0
                            onActivated: {
                                backend.setWindowButtons(currentIndex === 1 ? "plasma" : "traffic")
                                currentIndex = Qt.binding(function() { return backend.windowButtons === "plasma" ? 1 : 0 })
                            }
                            Accessible.name: win.trad("Window buttons:")
                        }
                    }
                    QQC2.Switch {
                        id: setSystemFrame
                        objectName: "setSystemFrame"
                        Layout.fillWidth: true
                        text: win.trad("Use the system window frame (KWin)")
                        checked: backend.systemDecoration
                        onToggled: { backend.setSystemDecoration(checked); checked = Qt.binding(function() { return backend.systemDecoration }) }
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        font: win.kvLabelFont
                        color: win.textSecondary
                        text: win.trad("Title bar, border, shadow and window buttons then come from your window decoration theme.")
                    }
                    RowLayout {   // Rahmen gewechselt, aber noch nicht wirksam : Hinweis und Neustart
                        Layout.fillWidth: true
                        visible: backend.systemDecoration !== win.sysDeko
                        spacing: 8
                        QQC2.Label {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: win.trad("Takes effect after a restart.")
                            color: win.textSecondary
                        }
                        QQC2.Button {
                            objectName: "setRestart"
                            text: win.trad("Restart now")
                            icon.name: "view-refresh"
                            onClicked: {
                                backend.requestRestart()
                                settingsDialog.close()
                                win.beenden()
                            }
                        }
                    }
                    QQC2.Label {
                        Layout.topMargin: 4
                        text: win.trad("Live displays")
                        color: win.textSecondary
                    }
                    ColumnLayout {   // Issue #4 : Live-Anzeigen einzeln abschaltbar
                        Layout.fillWidth: true
                        spacing: 0
                        QQC2.CheckBox {
                            objectName: "setTitleMonitor"
                            // mit dem Systemrahmen gibt es kein eigenes Titelband : die Werte stehen dann im Streifen unter der Leiste (Issue #7)
                            text: win.sysDeko ? win.trad("CPU, RAM and network below the toolbar") : win.trad("CPU, RAM and network in the title bar")
                            checked: backend.titleMonitor
                            onToggled: { backend.setTitleMonitor(checked); checked = Qt.binding(function() { return backend.titleMonitor }) }
                            QQC2.ToolTip.visible: hovered
                            QQC2.ToolTip.delay: 600
                            QQC2.ToolTip.text: win.trad("Shown while neither the inspector nor the toolbar panel shows the live values.")
                        }
                        QQC2.CheckBox {
                            objectName: "setDriveTemp"
                            text: win.trad("Drive temperature on the cards")
                            checked: backend.driveTemp
                            onToggled: { backend.setDriveTemp(checked); checked = Qt.binding(function() { return backend.driveTemp }) }
                        }
                        QQC2.CheckBox {
                            objectName: "setDriveIo"
                            text: win.trad("Drive activity (read/write) on the cards")
                            checked: backend.driveIo
                            onToggled: { backend.setDriveIo(checked); checked = Qt.binding(function() { return backend.driveIo }) }
                        }
                    }
                    QQC2.Label {
                        Layout.topMargin: 4
                        text: win.trad("Show")
                        color: win.textSecondary
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: 16
                        rowSpacing: 0
                        QQC2.CheckBox {
                            text: win.sectName(win.trad("Folders ({n})"))
                            checked: win.foldersShown
                            onToggled: { win.foldersShown = checked; checked = Qt.binding(function() { return win.foldersShown }) }
                        }
                        QQC2.CheckBox {
                            text: win.sectName(win.trad("Devices and drives ({n})"))
                            checked: win.disksShown
                            onToggled: { win.disksShown = checked; checked = Qt.binding(function() { return win.disksShown }) }
                        }
                        QQC2.CheckBox {
                            text: win.sectName(win.trad("Printers and devices ({n})"))
                            checked: win.printersShown
                            onToggled: { win.printersShown = checked; checked = Qt.binding(function() { return win.printersShown }) }
                        }
                        QQC2.CheckBox {
                            text: win.sectName(win.trad("Network locations ({n})"))
                            checked: win.netShown
                            onToggled: { win.netShown = checked; checked = Qt.binding(function() { return win.netShown }) }
                        }
                        QQC2.CheckBox {
                            text: win.sectName(win.trad("Quick access ({n})"))
                            checked: win.quickShown
                            onToggled: { win.quickShown = checked; checked = Qt.binding(function() { return win.quickShown }) }
                        }
                    }

                    Hairline { Layout.topMargin: 8; Layout.bottomMargin: 8 }

                    // 3 · Warnschwelle (derselbe Baustein steht im kleinen Fenster unter der Pille)
                    SectionLabel { text: win.trad("Warning threshold for free space") }
                    WarnSchwelle { Layout.fillWidth: true }

                    Hairline { Layout.topMargin: 8; Layout.bottomMargin: 8 }

                    // 4 · Warmstart
                    SectionLabel { text: win.trad("Quick start") }
                    QQC2.Switch {
                        id: setKeepRunning
                        objectName: "setKeepRunning"
                        Layout.fillWidth: true
                        text: win.trad("Keep running in the background")
                        checked: backend.keepRunning
                        onToggled: { backend.setKeepRunning(checked); checked = Qt.binding(function() { return backend.keepRunning }) }
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        font: win.kvLabelFont
                        color: win.textSecondary
                        text: win.trad("Closing then only hides the window, and DriveDeck opens again at once. This keeps about 100 MB of memory in use. Ctrl+Q quits completely.")
                    }

                    Hairline { Layout.topMargin: 8; Layout.bottomMargin: 8 }

                    // 5 · Benachrichtigungen
                    SectionLabel { text: win.trad("Notifications") }
                    QQC2.Switch {
                        id: setNotify
                        objectName: "setNotify"
                        Layout.fillWidth: true
                        text: win.trad("Desktop notifications")
                        checked: backend.notifications
                        onToggled: { backend.setNotifications(checked); checked = Qt.binding(function() { return backend.notifications }) }
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        font: win.kvLabelFont
                        color: win.textSecondary
                        text: win.trad("When a drive falls below the warning threshold or reports a SMART warning – at most once per drive and session.")
                    }
                    QQC2.Button {
                        id: setTestNotify
                        objectName: "setTestNotify"
                        text: win.trad("Send test notification")
                        icon.name: "preferences-desktop-notification"
                        onClicked: backend.sendTestNotification()
                    }
                }
            }
        }
    }

    // Trennen ohne Rechte (kein « user » in /etc/fstab) : einmal anbieten, mit Administratorrechten zu trennen
    QQC2.Dialog {
        id: adminUnmountDialog
        property string mp: ""
        property string name: ""
        modal: true
        anchors.centerIn: QQC2.Overlay.overlay
        title: win.trad("Disconnect as administrator?")
        width: 440
        standardButtons: QQC2.Dialog.Ok | QQC2.Dialog.Cancel
        onAboutToShow: {
            const ok = standardButton(QQC2.Dialog.Ok)
            if (ok)
                ok.text = win.trad("Disconnect")
        }
        contentItem: QQC2.Label {
            wrapMode: Text.Wrap
            topPadding: 6
            bottomPadding: 6
            text: win.trad("“{name}” can only be disconnected by an administrator, because it is not set up for normal users (no “user” option in /etc/fstab).").replace("{name}", adminUnmountDialog.name)
        }
        onAccepted: backend.unmountNetworkAdmin(mp)
    }
    Connections {
        target: backend
        function onUnmountAdminOffered(mp, name) {
            const e = win.fNets.find(function(n) { return n.mountpoint === mp })
            adminUnmountDialog.mp = mp
            adminUnmountDialog.name = (e && e.label) ? e.label : name
            adminUnmountDialog.open()
        }
    }

    // Fensterfläche : eine durchgehende Glasfläche für alle drei Spalten (die Seitenpanels laufen über die ganze Höhe)
    Rectangle {
        anchors.fill: parent
        radius: win.cornerR
        color: Qt.alpha(win.groundColor, win.glassBody)
    }
    component Licht: Shape {   // elliptischer Lichtkegel : in gestauchten Koordinaten gezeichnet, Ecken wie das Fenster
        id: li
        property real mx: 0.5
        property real my: 0
        property real rx: 0.4
        property real ry: 0.4
        property color ton: "transparent"
        property real ecke: win.cornerR
        readonly property real k: Math.max(0.05, (ry * height) / Math.max(1, rx * width))
        anchors.fill: parent
        transform: Scale { yScale: li.k }
        ShapePath {
            strokeColor: "transparent"
            fillGradient: RadialGradient {
                centerX: li.width * li.mx; centerY: li.height * li.my / li.k; centerRadius: li.width * li.rx
                focalX: centerX; focalY: centerY
                GradientStop { position: 0; color: li.ton }
                GradientStop { position: 1; color: Qt.alpha(li.ton, 0) }
            }
            PathSvg {
                path: {
                    const r = li.ecke, w = li.width, h = li.height / li.k, q = r / li.k, a = " A" + r + "," + q + " 0 0 1 "
                    return "M" + r + ",0 H" + (w - r) + a + w + "," + q + " V" + (h - q) + a + (w - r) + "," + h + " H" + r + a + "0," + (h - q) + " V" + q + a + r + ",0 Z"
                }
            }
        }
    }
    readonly property real lichtKraft: darkTheme ? 1 : 0.5
    Licht { mx: 0.24; my: -0.08; rx: 0.36; ry: 0.38; ton: Qt.hsla(win.tonA, 0.47, 0.46, 0.40 * win.lichtKraft) }
    Licht { mx: 0.78; my: 1.08; rx: 0.32; ry: 0.41; ton: Qt.hsla(win.tonB, 0.71, 0.35, 0.33 * win.lichtKraft) }
    Licht { mx: 0.96; my: 0; rx: 0.24; ry: 0.31; ton: Qt.hsla((win.tonA + 0.11) % 1, 0.42, 0.43, 0.24 * win.lichtKraft) }
    // Mittelspalte : Titel, Ribbon und Hauptbereich zwischen Seitenleiste und Inspector
    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: win.leftColW
        anchors.rightMargin: win.rightColW
        spacing: 0

        // titelBalken : liegt in denselben Farben und derselben Durchsicht wie das Ribbon darunter, ohne Trennlinie :
        // der Blur läuft von der obersten Pixelzeile durch
        Item {
            Kirigami.Theme.colorSet: Kirigami.Theme.Header
            Kirigami.Theme.inherit: false
            visible: !win.sysDeko && win.inspAuf < 1   // mit dem Systemrahmen trägt KWins Titelleiste Titel und Knöpfe : kein eigenes Band
            Layout.fillWidth: true
            opacity: 1 - win.inspAuf
            Layout.preferredHeight: Math.round(win.titleBarH * (1 - win.inspAuf))   // + kompakte Leiste = topBarH : Linie bündig mit den Seitenspalten
            DragHandler {   // Ziehen verschiebt das Fenster (Compositor-Bewegung)
                target: null
                acceptedButtons: Qt.LeftButton
                onActiveChanged: if (active) win.startSystemMove()
            }
            TapHandler {
                acceptedButtons: Qt.LeftButton
                onDoubleTapped: win.toggleMax()
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                onTapped: nameMenuL.openMenu()
            }
            HoverHandler { id: titleHover }
            QQC2.Label {   // Name mittig im Fenster, unabhängig von Symbol und Knöpfen (mit Systemrahmen steht er in KWins Titelleiste)
                id: titleLabel
                visible: !win.sysDeko
                anchors.centerIn: parent
                textFormat: Text.PlainText
                text: win.title
                font.family: win.uiFont
                font.weight: Font.DemiBold
                font.letterSpacing: -0.25
                opacity: 0.85
                HoverHandler { id: titleLabelHover }
                QQC2.ToolTip.visible: titleLabelHover.hovered
                QQC2.ToolTip.delay: 600
                QQC2.ToolTip.text: win.trad("Customize the application name (e.g. This PC, CyberDeck)")
            }
            EditPencil {
                anchors.left: titleLabel.right
                anchors.leftMargin: Kirigami.Units.largeSpacing
                anchors.verticalCenter: titleLabel.verticalCenter
                shown: titleHover.hovered && !win.sysDeko   // visible folgt im Baustein der Deckkraft : keine unsichtbare Klickfläche
                withTip: false
                onClicked: renameDialog.open()
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 24
                spacing: 16
                Kirigami.Icon {   // App-Symbol ganz links (nur ohne Seitenleiste ; sonst steht es in deren Kopfkarte)
                    visible: appIconUrl !== "" && !win.quickShown
                    source: appIconUrl
                    Layout.preferredWidth: 32
                    Layout.preferredHeight: 32
                }
                // Kompakte Telemetrie, solange weder Inspector noch Ribbon sie zeigen : sie verschwindet nie ganz
                QQC2.Label {
                    id: miniTele
                    readonly property var st: win.statsNow
                    readonly property var si: (backend && backend.sysInfo) ? backend.sysInfo : ({})
                    visible: backend.titleMonitor && !win.sysDeko && !win.inspectorShown && !win.showPanel && st.cpu !== undefined
                    Layout.maximumWidth: Math.max(0, parent.width / 2 - (win.sysDeko ? 0 : titleLabel.implicitWidth / 2) - 60)
                    elide: Text.ElideRight
                    font: win.monoBadgeFont
                    opacity: 0.75
                    // passt der volle Text nicht, entfällt der Netzwerkteil (statt « … » mitten in einer Zahl)
                    readonly property string kurz: st.cpu === undefined ? "" : "CPU " + st.cpu + " %   RAM " + win.taille(st.ramUsed)
                    readonly property string voll: kurz === "" ? "" : kurz + "   \u25BC " + win.rateMini(st.down) + " \u25B2 " + win.rateMini(st.up)
                    TextMetrics { id: miniVoll; font: win.monoBadgeFont; text: miniTele.voll }
                    text: miniVoll.advanceWidth <= Layout.maximumWidth ? voll : kurz
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                    HoverHandler { id: miniHover }
                    QQC2.ToolTip.visible: miniHover.hovered
                    QQC2.ToolTip.delay: 400
                    QQC2.ToolTip.text: (si.host || "") + (si.os ? " \u00B7 " + si.os : "") + (si.kernel ? " \u00B7 Kernel " + si.kernel : "")
                                       + (st.cpuTemp != null ? "\\nCPU " + st.cpuTemp + " \u00B0C" : "") + (st.gpuTemp != null ? "   GPU " + st.gpuTemp + " \u00B0C" : "")
                }
                Item { Layout.fillWidth: true }
                Item {   // Platz des Inspector-Schalters
                    id: titleTogSlot
                    visible: win.wideLayout && !win.sysDeko   // nicht an inspToggle.visible binden : der Schalter liegt selbst hier drin
                    Layout.preferredWidth: inspToggle.implicitWidth
                    Layout.preferredHeight: inspToggle.implicitHeight
                }
                Item {   // Platz der Fensterknöpfe, solange der Inspector sie nicht in seiner Kopfleiste trägt
                    id: titleWinSlot
                    Layout.preferredWidth: win.inspectorShown ? 0 : winBtnRow.implicitWidth
                    Layout.preferredHeight: winBtnRow.implicitHeight
                }
            }
        }

        // barreRuban : barre de commandes en ruban
        Item {
            id: barRoot
            // couleursBarre : couleurs « En-tête » du thème (comme la bande des menus de Dolphin)
            Kirigami.Theme.colorSet: Kirigami.Theme.Header
            Kirigami.Theme.inherit: false
            Layout.fillWidth: true
            Layout.preferredHeight: win.barOben + win.barKarteH + (ribbonHBarBox.noetig ? Kirigami.Units.largeSpacing + Kirigami.Units.smallSpacing / 2 : 0)
            readonly property var sel: win.selEntry
            readonly property bool canOpen: sel !== null && sel.available !== false
            readonly property bool canProps: sel !== null && sel.isUnmounted !== true
                && (sel.isNetwork !== true || sel.mounted === true || sel.total > 0)

            function runCmd(a) {
                if (a === "add")
                    win.lazy(addNetDialogLoader).open()
                else if (a === "open") {
                    if (canOpen)
                        backend.openFolder(sel.mountpoint)
                } else if (a === "props") {
                    if (canProps)
                        win.showProps(sel)
                } else if (a === "refresh")
                    backend.refreshAll()
                else if (a === "settings")
                    backend.launchApp("systemsettings")
                else if (a === "about")
                    win.lazy(aboutDialogLoader).open()
                else if (a === "specs")
                    win.openHardware()
                else if (a === "terminal" || a === "monitor")
                    backend.launchTool(a, "")
                else if (a === "analyze")   // gewähltes lokales Laufwerk, sonst der persönliche Ordner
                    backend.launchTool("analyze", (sel !== null && sel.isUnmounted !== true
                                                   && sel.mountpoint.charAt(0) === "/") ? sel.mountpoint : "")
            }
            DragHandler {   // freie Fläche der Leiste : Fenster verschieben, Doppelklick maximiert
                enabled: !win.sysDeko
                target: null
                acceptedButtons: Qt.LeftButton
                onActiveChanged: if (active) win.startSystemMove()
            }
            TapHandler {
                enabled: !win.sysDeko
                acceptedButtons: Qt.LeftButton
                onDoubleTapped: win.toggleMax()
            }
            Item {   // Glasfläche der Leiste
                anchors.fill: parent
                anchors.leftMargin: win.rand
                anchors.rightMargin: win.rand + win.rollW   // bündig mit den Karten
                anchors.topMargin: win.barOben
                KartenFlaeche {}
            }

            // ===== RUBAN ===== (seul mode de la barre)
            ColumnLayout {
                anchors.fill: parent
                anchors.leftMargin: win.rand + 8
                anchors.rightMargin: win.rand + 8 + win.rollW
                anchors.topMargin: win.barOben
                spacing: 0

                // Groupes du ruban
                // Schmaler als die festen Gruppen (Standort bis Anzeigen) : das Ribbon lässt sich waagerecht schieben (Mausrad,
                // Ziehen), statt das Fenster breiter zu zwingen. Die Gruppen rechts davon erscheinen nur, wenn Platz ist.
                Flickable {
                    id: ribbonFlick
                    objectName: "ribbonFlick"
                    visible: !win.ribbonCompact
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.topMargin: win.z(11)
                    Layout.rightMargin: win.barToggleW
                    Layout.bottomMargin: win.z(9)
                    clip: true
                    contentWidth: ribbonRow.width
                    contentHeight: height
                    flickableDirection: Flickable.HorizontalFlick
                    boundsBehavior: Flickable.StopAtBounds
                    interactive: contentWidth > width
                    QQC2.ScrollBar.horizontal: ribbonHBar
                    WheelHandler {
                        enabled: ribbonFlick.contentWidth > ribbonFlick.width
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: function(ev) {
                            ribbonFlick.contentX = Math.max(0, Math.min(ribbonFlick.contentWidth - ribbonFlick.width,
                                                                        ribbonFlick.contentX - (ev.angleDelta.y !== 0 ? ev.angleDelta.y : ev.angleDelta.x)))
                        }
                    }
                RowLayout {
                    id: ribbonRow
                    objectName: "ribbonRow"
                    height: ribbonFlick.height
                    width: Math.max(ribbonFlick.width, implicitWidth + 10)
                    spacing: 0

                    // Zentrierung (nur mit Inspector) : je ein dehnbarer Platzhalter links und rechts der vier Gruppen
                    Item {
                        id: ribLeadItem
                        objectName: "ribLeadItem"
                        visible: win.inspectorShown
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                        Layout.fillHeight: true
                    }

                    // navigation : Eigenschaften, Öffnen, Aktualisieren, Netzwerkadresse hinzufügen
                    RowLayout {
                        id: navGrp
                        Accessible.role: Accessible.Grouping
                        Accessible.name: win.trad("Navigation")
                        Layout.fillHeight: true
                        spacing: 0
                        ColumnLayout {
                            Layout.fillHeight: true
                            spacing: Kirigami.Units.smallSpacing
                            Row {
                                Layout.alignment: Qt.AlignHCenter
                                spacing: 2
                                Repeater {
                                    model: [
                                        { t: win.trad("Properties"), i: "props", a: "props", w: 84 },
                                        { t: win.trad("Open"), i: "open", a: "open", w: 72 },
                                        { t: win.trad("Refresh"), i: "refresh", a: "refresh", w: 84 },
                                        { t: win.trad("Network") + " +", v: win.trad("Add a network location"), i: "add", a: "add", w: 112 }
                                    ]
                                    delegate: QuickBtn {
                                        title: modelData.t
                                        voll: modelData.v || ""
                                        iconName: modelData.i
                                        minW: modelData.w
                                        usable: modelData.a === "open" ? barRoot.canOpen : (modelData.a === "props" ? barRoot.canProps : true)
                                        onActivated: barRoot.runCmd(modelData.a)
                                    }
                                }
                            }
                            Item { Layout.fillHeight: true }   // titresAlignes (1.1) : titre du groupe en bas du ruban
                        }
                        SanfteLinie {
                            id: navSep
                            Layout.preferredWidth: win.sectionLineW
                            Layout.fillHeight: true
                            Layout.topMargin: Kirigami.Units.largeSpacing
                            Layout.bottomMargin: Kirigami.Units.largeSpacing
                            Layout.leftMargin: win.sepGap
                            Layout.rightMargin: win.sepGap
                            senkrecht: true
                            // Die Seitenleiste endet genau auf dieser ersten Trennlinie
                            Component.onCompleted: { win.firstGrp = navGrp; win.firstSep = navSep }
                        }
                    }

                    // aktionenUndWerkzeuge : Werkzeuge und Schnellaktionen in einer Gruppe
                    ColumnLayout {
                        Accessible.role: Accessible.Grouping
                        Accessible.name: win.trad("Actions & tools")
                        Layout.fillHeight: true
                        spacing: Kirigami.Units.smallSpacing
                        Row {
                            Layout.alignment: Qt.AlignHCenter
                            spacing: 2
                            QuickBtn {
                                title: win.trad("Monitor")
                                voll: win.trad("System monitor")
                                iconName: "utilities-system-monitor"
                                minW: 104
                                visible: ((backend && backend.tools) ? backend.tools : ({})).monitor !== false
                                onActivated: barRoot.runCmd("monitor")
                            }
                            QuickBtn {
                                title: win.trad("Storage")
                                voll: win.trad("Analyze storage")
                                iconName: "filelight"
                                minW: 90
                                visible: ((backend && backend.tools) ? backend.tools : ({})).analyze !== false
                                onActivated: barRoot.runCmd("analyze")
                            }
                            QuickBtn {
                                title: win.trad("SSD trim")
                                voll: win.trad("SSD optimization")
                                sub: (backend && backend.trimRunning) ? win.trad("running…") : ""
                                iconName: "drive-harddisk"
                                minW: 100
                                usable: backend && backend.trimSupported && !backend.trimRunning
                                onActivated: trimDialog.open()
                            }
                            QuickBtn {
                                title: win.trad("Trash")
                                sub: (backend && backend.trash && backend.trash.count > 0)
                                     ? ((backend.trash.complete ? "" : "≥ ") + win.sizeShort(backend.trash.bytes)) : win.trad("Empty")
                                iconName: (backend && backend.trash && backend.trash.count > 0) ? "user-trash-full" : "user-trash"
                                minW: 84
                                onActivated: backend.openTrash()
                            }
                            QuickBtn {
                                title: win.trad("Terminal")
                                iconName: "utilities-terminal"
                                visible: ((backend && backend.tools) ? backend.tools : ({})).terminal !== false
                                onActivated: backend.launchTool("terminal", "")
                            }
                        }
                        Item { Layout.fillHeight: true }
                    }
                    SanfteLinie {
                        senkrecht: true
                        Layout.preferredWidth: win.sectionLineW
                        Layout.fillHeight: true
                        Layout.topMargin: Kirigami.Units.largeSpacing
                        Layout.bottomMargin: Kirigami.Units.largeSpacing
                        Layout.leftMargin: win.sepGap
                        Layout.rightMargin: win.sepGap
                    }

                    // systemZentrale : Distribution und Rechner, die drei System-Schaltflächen und die Telemetrie (füllt den Rest)
                    ColumnLayout {
                        id: sysGrp
                        Accessible.role: Accessible.Grouping
                        Accessible.name: win.trad("System center")
                        Layout.fillWidth: !win.inspectorShown   // mit Inspector nur so breit wie die drei Knöpfe : der Titel steht mittig darunter
                        Layout.fillHeight: true
                        Layout.preferredWidth: win.sysButtonsW
                        Layout.minimumWidth: win.sysButtonsW
                        Layout.maximumWidth: win.inspectorShown ? win.sysButtonsW : 100000
                        spacing: Kirigami.Units.smallSpacing
                        Item {
                            Layout.fillWidth: true
                            Layout.preferredHeight: win.ribbonBtnH
                            RowLayout {
                                anchors.fill: parent
                                spacing: win.sysGap
                                Row {
                                    id: sysButtons
                                    Layout.alignment: Qt.AlignVCenter
                                    spacing: 2
                                    QuickBtn { title: win.trad("System info"); voll: win.trad("System information"); iconName: "info"; minW: 100; onActivated: barRoot.runCmd("specs") }
                                    QuickBtn { title: win.trad("Settings"); voll: win.trad("System Settings"); iconName: "settings"; minW: 100; onActivated: barRoot.runCmd("settings") }
                                    QuickBtn {   // Einstellungen von DriveDeck (Issue #5 : statt des Zahnrads in der Titelleiste)
                                        objectName: "configureBtn"
                                        title: "DriveDeck"
                                        voll: win.trad("Configure DriveDeck")
                                        iconName: "configure"
                                        kuerzel: win.trad("Ctrl+,")
                                        minW: 100
                                        onActivated: win.openSettings()
                                    }
                                    QuickBtn { title: win.trad("About"); iconName: "about"; minW: 84; onActivated: barRoot.runCmd("about") }
                                }
                                // Luft vor der Info-Karte : schiebt sie bei freiem Platz etwas nach rechts (wirkt mittiger), schrumpft auf 0
                                Item {
                                    visible: win.showInfo
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 0
                                    Layout.maximumWidth: Kirigami.Units.largeSpacing * 6
                                }
                                // Info-Karte (nach den Schaltflächen, vor der Telemetrie) : Logo der Distribution, Laufzeit, Installation, Rechner, Kernel und Plasma
                                RowLayout {
                                    id: infoCard
                                    visible: win.showInfo
                                    Layout.maximumWidth: 400   // sonst so breit wie der längste Text : « Rechner · Distribution Version » ist vollständig lesbar
                                    Layout.fillHeight: true
                                spacing: win.z(16)
                                DistroLogo {
                                    logo: (backend && backend.sysInfo && backend.sysInfo.logoFile) ? ("file://" + backend.sysInfo.logoFile)
                                          : ((backend && backend.sysInfo) ? backend.sysInfo.logoName : "")
                                    Layout.alignment: Qt.AlignVCenter
                                }
                                ColumnLayout {
                                    id: infoSpalte
                                    Layout.fillWidth: true
                                    Layout.alignment: Qt.AlignVCenter
                                    spacing: 0
                                    readonly property var si: (backend && backend.sysInfo) ? backend.sysInfo : ({})
                                    StabilesModell {
                                        id: infoModell
                                        felder: "i"
                                        quelle: [
                                            { i: "chronometer", m: true, t: win.trad("Uptime") + ": " + win.uptimeText(win.statsNow.uptime || 0) },
                                            { i: "view-calendar", m: true, t: (infoSpalte.si.installed > 0)
                                                ? (win.trad("Installed") + ": " + new Date(infoSpalte.si.installed * 1000).toLocaleDateString(Qt.locale(), Locale.ShortFormat)
                                                   + " · " + Math.floor((Date.now() / 1000 - infoSpalte.si.installed) / 86400) + " "
                                                   + (Math.floor((Date.now() / 1000 - infoSpalte.si.installed) / 86400) === 1 ? win.trad("day") : win.trad("days"))) : "" },
                                            // ohne Seitenleiste vorn Marke und Modell (Issue #6) ; gekürzt : alles im Tooltip
                                            { i: "computer", t: infoSpalte.si.host ? ((!win.quickShown && win.pcModel !== "" ? win.pcModel + " · " : "") + infoSpalte.si.host + " · " + infoSpalte.si.os + (infoSpalte.si.osVersion ? " " + infoSpalte.si.osVersion : "")) : "" },
                                            { i: "applications-system", m: true, t: infoSpalte.si.kernel ? ("Kernel " + infoSpalte.si.kernel + (infoSpalte.si.plasma ? " · Plasma " + infoSpalte.si.plasma : "")) : "" }
                                        ]
                                    }
                                    Repeater {
                                        model: infoModell.kennungen
                                        delegate: RowLayout {
                                            readonly property var modelData: infoModell.daten[index] || ({ i: "", t: "" })
                                            visible: modelData.t !== ""
                                            spacing: Kirigami.Units.smallSpacing
                                            Kirigami.Icon { source: modelData.i; Layout.preferredWidth: win.f(12); Layout.preferredHeight: win.f(12); roundToIconSize: false }
                                            QQC2.Label {
                                                id: infoLabel
                                                Layout.fillWidth: true
                                                elide: Text.ElideRight
                                                font.family: win.uiFont
                                                font.pixelSize: win.f(11)
                                                font.features: { "tnum": 1 }
                                                color: win.textSecondary
                                                textFormat: Text.PlainText
                                                text: modelData.t
                                                HoverHandler { id: infoHover }
                                                QQC2.ToolTip.visible: infoHover.hovered && infoLabel.truncated
                                                QQC2.ToolTip.delay: 400
                                                QQC2.ToolTip.text: win.tipPlain(modelData.t)
                                            }
                                        }
                                    }
                                }
                            }
                                // telemetrie : die vier Chips (CPU, RAM, Storage, Network) als ein 2 × 2-Panel ganz rechts ; es dehnt sich über den freien Platz
                                ColumnLayout {
                                    id: liveGrp
                                    visible: win.showPanel
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    Layout.preferredWidth: win.panelMinW
                                    Layout.minimumWidth: win.panelMinW
                                    Layout.maximumWidth: 100000   // dehnbar : füllt den Platz rechts neben den Schaltflächen
                                    spacing: 0
                                    readonly property var st: win.statsNow
                                    readonly property bool ready: st !== null && st !== undefined && st.cpu !== undefined
                                    readonly property bool roomy: width >= win.panelMinW
                                    // « 4,2 / 32,0 GB » : die Einheit des ersten Werts entfällt, wenn sie gleich ist
                                    function pair(a, b) {
                                        var ta = win.taille(a), tb = win.taille(b)
                                        var ue = tb.substring(tb.lastIndexOf(" "))
                                        return (ta.substring(ta.lastIndexOf(" ")) === ue ? ta.slice(0, ta.length - ue.length) : ta) + " / " + tb
                                    }
                                    // Die Werte stehen als einzelne Eigenschaften hier und nicht als neues Array pro Sekunde : die vier Chips bleiben bestehen,
                                    // nur ihre Texte und Balken ändern sich (und nur, wenn sich der Wert wirklich ändert).
                                    readonly property real fCpu: ready ? st.cpu / 100 : 0
                                    readonly property real fRam: ready && st.ramTotal > 0 ? st.ramUsed / st.ramTotal : 0
                                    readonly property real fDisk: ready && st.diskTotal > 0 ? st.diskUsed / st.diskTotal : 0
                                    readonly property string tCpu: ready ? st.cpu + " %" : ""
                                    readonly property string tRam: ready ? pair(st.ramUsed, st.ramTotal) : ""
                                    readonly property string sRam: ready ? win.taille(st.ramUsed) : ""     // kurz : nur der belegte Teil
                                    readonly property string tDisk: ready ? pair(st.diskUsed, st.diskTotal) : ""
                                    readonly property string sDisk: ready ? win.taille(st.diskUsed) : ""
                                    readonly property string tUp: ready ? win.rateText(st.up) : ""
                                    readonly property string tDown: ready ? win.rateText(st.down) : ""
                                    // Netz : « ▲ 2,4K/s  ▼ 3,3K/s » in zwei Farben ; bei schmalen Chips ohne « /s » (der Tooltip zeigt die vollen Werte)
                                    function netText(kurz) {
                                        if (!ready)
                                            return ""
                                        var e = kurz ? "" : "/s"
                                        return "<font color='" + win.rateWriteColor + "'>\u25B2</font> " + win.rateMini(st.up) + e + "&nbsp;&nbsp;"
                                             + "<font color='" + win.rateReadColor + "'>\u25BC</font> " + win.rateMini(st.down) + e
                                    }
                                    function fracAt(i) { return i === 0 ? fCpu : (i === 1 ? fRam : (i === 2 ? fDisk : -1)) }
                                    function textAt(i, kurz) { return i === 0 ? tCpu : (i === 1 ? (kurz ? sRam : tRam) : (kurz ? sDisk : tDisk)) }

                                    // Telemetrie-Chips in einem leicht getönten Sub-Panel (2 × 2) : CPU, RAM, Speicher und Netz
                                    Item {
                                        id: livePanel
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: win.ribbonBtnH
                                        visible: liveGrp.roomy && liveGrp.ready
                                        // Chipbreite : reicht sie nicht für « 822 GB / 1,2 TB », zeigen die Chips nur den belegten Teil
                                        readonly property real chipW: (width - 16 - 4) / 2
                                        readonly property bool kurz: chipW < win.f(240)   // ohne « /s » bzw. nur der belegte Teil
                                        Rectangle {   // ruhiges Sub-Panel : eine Luminanzstufe, Haarlinie, Radius 12 (Kacheln innen 8 + 4 Abstand)
                                            anchors.fill: parent
                                            radius: win.z(14)
                                            color: Qt.alpha(Kirigami.Theme.textColor, 0.04)
                                            border.width: 1
                                            border.color: win.hairline
                                        }
                                        GridLayout {
                                            anchors.fill: parent
                                            anchors.margins: 4
                                            columns: 2
                                            rowSpacing: Kirigami.Units.smallSpacing
                                            columnSpacing: Kirigami.Units.smallSpacing
                                            Repeater {
                                                model: 4
                                                delegate: Rectangle {
                                                    id: chip
                                                    readonly property bool isNet: index === 3
                                                    readonly property string title: index === 0 ? "CPU" : (index === 1 ? "RAM" : (index === 2 ? win.trad("Storage") : win.trad("Network")))
                                                    Accessible.role: Accessible.StaticText
                                                    Accessible.name: chip.title + ": " + (chip.isNet ? liveGrp.netText(false) : liveGrp.textAt(index, false))
                                                    readonly property real f: Math.max(0, Math.min(1, liveGrp.fracAt(index)))
                                                    readonly property bool hot: f >= 0.9
                                                    readonly property bool warm: f >= 0.8
                                                    Layout.fillWidth: true
                                                    Layout.fillHeight: true
                                                    Layout.preferredWidth: 1
                                                    Layout.preferredHeight: 1
                                                    radius: win.z(10)
                                                    color: chipHover.hovered ? Qt.alpha(Kirigami.Theme.textColor, 0.09) : Qt.alpha(Kirigami.Theme.textColor, 0.05)
                                                    Behavior on color { ColorAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                                                    border.width: 1
                                                    // Kritisch (≥ 90 %, bei Storage also < 10 % frei) : der Rand pulsiert rot, dazu ein weicher Halo.
                                                    // Die Animation läuft nur im kritischen Zustand.
                                                    readonly property real pulse: chipTakt.wert
                                                    PulsTakt { id: chipTakt; an: chip.hot && !chip.isNet && liveGrp.ready }
                                                    border.color: (chip.hot && !chip.isNet)
                                                        ? Qt.rgba(win.gaugeRed.r, win.gaugeRed.g, win.gaugeRed.b, 0.45 + 0.5 * chip.pulse)
                                                        : win.hairline
                                                    Rectangle {   // Halo
                                                        anchors.fill: parent
                                                        anchors.margins: -2
                                                        z: -1
                                                        radius: parent.radius + 2
                                                        color: "transparent"
                                                        border.width: 2
                                                        border.color: Qt.rgba(win.gaugeRed.r, win.gaugeRed.g, win.gaugeRed.b, 0.35 * chip.pulse)
                                                        visible: chip.hot && !chip.isNet
                                                    }
                                                    Kirigami.Icon {
                                                        id: chipIcon
                                                        source: index === 0 ? liveIcons.cpu : (index === 1 ? liveIcons.ram : (index === 2 ? liveIcons.disk : liveIcons.net))
                                                        x: 7
                                                        y: chip.isNet ? Math.round((chip.height - height) / 2) : 2
                                                        width: 16
                                                        height: 16
                                                    }
                                                    QQC2.Label {   // CPU / RAM / Storage / Network : alle vier mit Bezeichnung
                                                        id: chipTitel
                                                        x: 12 + chipIcon.width
                                                        y: chipIcon.y + Math.round((chipIcon.height - height) / 2)
                                                        textFormat: Text.PlainText
                                                        text: chip.title
                                                        font.family: win.uiFont
                                                        font.pixelSize: win.f(11)
                                                        color: win.textSecondary
                                                    }
                                                    QQC2.Label {   // Wert : Festbreitschrift, rechtsbündig, damit nichts springt ; schrumpft nur im Extremfall
                                                        y: chipIcon.y + Math.round((chipIcon.height - height) / 2)
                                                        width: implicitWidth
                                                        x: parent.width - 8 - width
                                                        transformOrigin: Item.Right
                                                        scale: Math.min(1, Math.max(20, parent.width - 16 - chipIcon.width - 4 - chipTitel.implicitWidth - 8) / implicitWidth)   // zu breit (z. B. 999,9M/s beidseitig) : verkleinern statt überlaufen
                                                        textFormat: chip.isNet ? Text.RichText : Text.PlainText   // Netz : ▲ und ▼ in zwei Farben
                                                        text: chip.isNet ? liveGrp.netText(livePanel.kurz) : liveGrp.textAt(index, livePanel.kurz)
                                                        font.family: win.uiFont
                                                        font.weight: Font.DemiBold
                                                        font.features: { "tnum": 1 }
                                                        font.pixelSize: win.f(11.5)
                                                        color: win.textHell
                                                    }
                                                    HoverHandler { id: chipHover }
                                                    QQC2.ToolTip.visible: chip.isNet && chipHover.hovered && liveGrp.ready
                                                    QQC2.ToolTip.delay: 300
                                                    QQC2.ToolTip.text: "\u25B2 " + liveGrp.tUp + "   \u25BC " + liveGrp.tDown
                                                    CapacityBar {   // Auslastung : ab 80 % Orange, ab 90 % Rot
                                                        visible: !chip.isNet
                                                        x: 8
                                                        y: parent.height - 6
                                                        width: parent.width - 16
                                                        height: 3
                                                        anteil: chip.f
                                                        stufe: chip.hot ? 2 : (chip.warm ? 1 : 0)
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        Item { Layout.fillHeight: true }
                    }
                    Item {
                        visible: win.inspectorShown
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                        Layout.fillHeight: true
                    }
                }
                }
                // eigene Leiste unter dem Ribbon : sie liegt nicht über den Gruppentiteln
                // in einer Hülle : die Anbindung an das Flickable (ScrollBar.horizontal) setzt « visible » der Leiste selbst
                // und überschreibt dabei jede Bindung ; die Hülle bestimmt allein, ob sie zu sehen ist
                Item {
                    id: ribbonHBarBox
                    readonly property bool noetig: !win.ribbonCompact && ribbonFlick.contentWidth > ribbonFlick.width + 1
                    visible: noetig
                    Layout.fillWidth: true
                    Layout.leftMargin: Kirigami.Units.largeSpacing
                    Layout.rightMargin: Kirigami.Units.largeSpacing
                    Layout.preferredHeight: noetig ? Kirigami.Units.largeSpacing + Kirigami.Units.smallSpacing / 2 : 0
                    QQC2.ScrollBar {
                        id: ribbonHBar
                        anchors.fill: parent
                        orientation: Qt.Horizontal
                        policy: QQC2.ScrollBar.AlwaysOn
                    }
                }
                // ===== Kompakte Symbolleiste ===== dieselben Befehle als Symbole, mittig
                RowLayout {
                    id: compactRow
                    objectName: "compactRow"
                    visible: win.ribbonCompact
                    Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
                    Layout.rightMargin: win.barToggleW   // mittig im Platz links des Inspector-Schalters
                    // nie breiter als die Leiste (8 px Rand) : reicht der Platz nicht, werden die Knöpfe schmaler (CompactBtn) ;
                    // sonst so breit wie nötig und mittig (die dehnbaren Knöpfe sollen die Reihe nicht strecken)
                    Layout.fillWidth: false
                    Layout.maximumWidth: barRoot.width - win.barToggleW - 2 * win.rand - 16 - win.rollW
                    Layout.fillHeight: true
                    spacing: Kirigami.Units.smallSpacing
                    // Was auch mit den schmalsten Knöpfen nicht passt (große Schrift, kleines Fenster), wandert von hinten in das Menü « … »
                    readonly property var werkzeuge: (backend && backend.tools) ? backend.tools : ({})
                    readonly property var da: [true, true, true, true, werkzeuge.monitor !== false, werkzeuge.analyze !== false, true, true,
                                               werkzeuge.terminal !== false, true, true, true, true]
                    readonly property int grenze: {   // ab diesem Platz im Menü ; da.length : alles passt
                        const knopf = Math.round(28 * win.fontGrow) + spacing
                        const trenner = 2 * (win.sectionLineW + 2 * Kirigami.Units.largeSpacing + spacing)
                        const frei = Math.floor((Layout.maximumWidth - trenner + spacing) / knopf)
                        if (da.filter(Boolean).length <= frei)
                            return da.length
                        let n = 0
                        for (let i = 0; i < da.length; i++)
                            if (da[i] && ++n >= Math.max(2, frei))   // ein Platz bleibt für « … »
                                return i
                        return da.length
                    }
                    function zeigt(platz) { return da[platz] && platz < grenze }
                    Repeater {
                        model: [
                            { t: win.trad("Properties"), i: "props", a: "props" },
                            { t: win.trad("Open"), i: "open", a: "open" },
                            { t: win.trad("Refresh"), i: "refresh", a: "refresh" },
                            { t: win.trad("Add a network location"), i: "add", a: "add" }
                        ]
                        delegate: CompactBtn {
                            visible: compactRow.zeigt(index)
                            title: modelData.t
                            iconName: modelData.i
                            usable: modelData.a === "open" ? barRoot.canOpen : (modelData.a === "props" ? barRoot.canProps : true)
                            onActivated: barRoot.runCmd(modelData.a)
                        }
                    }
                    CompactSep { visible: compactRow.grenze > 4 }
                    CompactBtn {
                        title: win.trad("System monitor")
                        iconName: "utilities-system-monitor"
                        visible: compactRow.zeigt(4)
                        onActivated: barRoot.runCmd("monitor")
                    }
                    CompactBtn {
                        title: win.trad("Analyze storage")
                        iconName: "filelight"
                        visible: compactRow.zeigt(5)
                        onActivated: barRoot.runCmd("analyze")
                    }
                    CompactBtn {
                        visible: compactRow.zeigt(6)
                        title: win.trad("SSD optimization")
                        sub: (backend && backend.trimRunning) ? win.trad("running…") : ""
                        iconName: "drive-harddisk"
                        usable: backend && backend.trimSupported && !backend.trimRunning
                        onActivated: trimDialog.open()
                    }
                    CompactBtn {
                        visible: compactRow.zeigt(7)
                        title: win.trad("Trash")
                        sub: (backend && backend.trash && backend.trash.count > 0)
                             ? ((backend.trash.complete ? "" : "\u2265 ") + win.sizeShort(backend.trash.bytes)) : win.trad("Empty")
                        iconName: (backend && backend.trash && backend.trash.count > 0) ? "user-trash-full" : "user-trash"
                        onActivated: backend.openTrash()
                    }
                    CompactBtn {
                        title: win.trad("Terminal")
                        iconName: "utilities-terminal"
                        visible: compactRow.zeigt(8)
                        onActivated: backend.launchTool("terminal", "")
                    }
                    CompactSep { visible: compactRow.grenze > 9 }
                    CompactBtn { visible: compactRow.zeigt(9); title: win.trad("System information"); iconName: "info"; onActivated: barRoot.runCmd("specs") }
                    CompactBtn { visible: compactRow.zeigt(10); title: win.trad("System Settings"); iconName: "settings"; onActivated: barRoot.runCmd("settings") }
                    CompactBtn {   // Einstellungen von DriveDeck (Issue #5) ; außerdem Strg+, und der Rechtsklick auf die Leiste
                        objectName: "configureBtnCompact"
                        visible: compactRow.zeigt(11)
                        title: win.trad("Configure DriveDeck")
                        iconName: "configure"
                        kuerzel: win.trad("Ctrl+,")
                        onActivated: win.openSettings()
                    }
                    CompactBtn { visible: compactRow.zeigt(12); title: win.trad("About"); iconName: "about"; onActivated: barRoot.runCmd("about") }
                    CompactBtn {
                        id: mehrKnopf
                        objectName: "compactMore"
                        visible: compactRow.grenze < compactRow.da.length
                        title: win.trad("More")
                        iconName: "view-more-symbolic"
                        onActivated: mehrMenuL.openMenu(null, mehrKnopf)
                    }
                    LazyMenu {
                        id: mehrMenuL
                        objectName: "compactMoreMenu"
                        sourceComponent: QQC2.Menu {
                            MehrEintrag { platz: 1; text: win.trad("Open"); icon.name: "folder-open"; enabled: da && barRoot.canOpen; onTriggered: barRoot.runCmd("open") }
                            MehrEintrag { platz: 2; text: win.trad("Refresh"); icon.name: "view-refresh"; onTriggered: barRoot.runCmd("refresh") }
                            MehrEintrag { platz: 3; text: win.trad("Add a network location"); icon.name: "folder-network"; onTriggered: barRoot.runCmd("add") }
                            MehrEintrag { platz: 4; text: win.trad("System monitor"); icon.name: "utilities-system-monitor"; onTriggered: barRoot.runCmd("monitor") }
                            MehrEintrag { platz: 5; text: win.trad("Analyze storage"); icon.name: "filelight"; onTriggered: barRoot.runCmd("analyze") }
                            MehrEintrag {
                                platz: 6
                                text: win.trad("SSD optimization")
                                icon.name: "drive-harddisk"
                                enabled: da && backend.trimSupported && !backend.trimRunning
                                onTriggered: trimDialog.open()
                            }
                            MehrEintrag { platz: 7; text: win.trad("Trash"); icon.name: "user-trash"; onTriggered: backend.openTrash() }
                            MehrEintrag { platz: 8; text: win.trad("Terminal"); icon.name: "utilities-terminal"; onTriggered: backend.launchTool("terminal", "") }
                            MehrEintrag { platz: 9; text: win.trad("System information"); icon.name: "documentinfo"; onTriggered: barRoot.runCmd("specs") }
                            MehrEintrag { platz: 10; text: win.trad("System Settings"); icon.name: "preferences-system"; onTriggered: barRoot.runCmd("settings") }
                            MehrEintrag { platz: 11; text: win.trad("Configure DriveDeck"); icon.name: "configure"; onTriggered: win.openSettings() }
                            MehrEintrag { platz: 12; text: win.trad("About"); icon.name: "help-about"; onTriggered: barRoot.runCmd("about") }
                        }
                    }
                }
            }
            // Inspector-Schalter mit Systemrahmen (kein eigenes Titelband) : rechtes Ende der Leiste, nicht mitgescrollt ;
            // im Ribbon auf Höhe der Symbole, in der kompakten Leiste mittig
            QQC2.ToolButton {
                id: barInspToggle
                objectName: "barInspToggle"
                visible: win.wideLayout && win.sysDeko
                anchors.right: parent.right
                anchors.rightMargin: win.rand + 8 + win.rollW
                y: win.barOben + Math.round((win.barKarteH - height) / 2)
                icon.name: win.inspectorWanted ? "sidebar-collapse-right" : "sidebar-expand-right"
                flat: true
                focusPolicy: Qt.NoFocus   // Mausklick nimmt den Fokus nicht ; per Tab erreichbar über win.ribbonStops
                onClicked: win.inspectorWanted = !win.inspectorWanted
                Keys.onTabPressed: win.ribbonMove(barInspToggle, 1)
                Keys.onBacktabPressed: win.ribbonMove(barInspToggle, -1)
                Keys.onReturnPressed: clicked()
                Keys.onEnterPressed: clicked()
                Keys.onEscapePressed: win.leaveWinButtons(true)
                Accessible.name: win.trad("Toggle inspector")
                QQC2.ToolTip.visible: hovered || visualFocus
                QQC2.ToolTip.delay: 400
                QQC2.ToolTip.text: win.trad("Toggle inspector") + " (" + win.trad("Ctrl+I") + ")"
            }
            // Rechtsklick auf die Leiste (beide Modi) : kompakte Leiste immer oder nur bei Platzmangel
            LazyMenu {
                id: barMenuL
                sourceComponent: QQC2.Menu {
                    QQC2.MenuItem {
                        text: win.trad("Always use the compact toolbar")
                        checkable: true
                        checked: backend.compactToolbar
                        onToggled: { backend.setCompactToolbar(checked); checked = Qt.binding(function() { return backend.compactToolbar }) }
                    }
                    QQC2.MenuSeparator {}
                    QQC2.MenuItem {
                        text: win.trad("Settings…")
                        icon.name: "configure"
                        onTriggered: win.openSettings()
                    }
                }
            }
            TapHandler {
                acceptedButtons: Qt.RightButton
                onTapped: barMenuL.openMenu()
            }
        }
        // Keine harte Trennlinie unter dem Ribbon : der Übergang entsteht allein durch den Farbton (Header-Farbsatz)

        // Zone de contenu (couleurs "contenu" de Plasma) ; reicht bis zum Fensterrand, die unteren Ecken sind gerundet
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Kirigami.Theme.colorSet: Kirigami.Theme.View
            Kirigami.Theme.inherit: false
            color: "transparent"

            FolderDialog {
                id: pinDialog
                title: win.trad("Pin a folder…")
                onAccepted: backend.pinPath(selectedFolder.toString(), "", "")
            }


            // PROTOTYP (Issue #7) : schmaler Streifen direkt unter der Leiste, links Live-Werte, rechts Marke und Modell.
            // Nur das, was sonst nirgends steht ; er liegt unter der Haarlinie der Leiste (Kopfhöhen bleiben) und nimmt
            // der Leiste keine Breite. Höhe hängt nicht an den Messwerten : beim Start springt nichts.
            Item {
                id: infoStrip
                objectName: "infoStrip"
                readonly property bool needTele: backend.titleMonitor && win.sysDeko && !win.inspectorShown && !win.showPanel
                readonly property bool needModel: win.pcModel !== "" && !win.quickShown && !win.inspectorShown && !win.showInfo
                visible: needTele || needModel
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: visible ? Math.round(28 * win.fontGrow) : 0
                onHeightChanged: if (height > 0) Qt.callLater(win.revealAfterStrip)

                // Nebentextfarbe, solange sie auf diesem Grund 4,5 : 1 erreicht (WCAG AA)
                readonly property color schrift: win.lesbar(win.textSecondary, Kirigami.Theme.textColor, win.groundColor, 4.5)

                // Mausrad und Touchpad über dem Streifen scrollen die Liste darunter
                WheelHandler {
                    target: null
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                    onWheel: function(event) {
                        const fl = scroll.contentItem as Flickable
                        if (!fl)
                            return
                        const weg = event.pixelDelta.y !== 0 ? event.pixelDelta.y
                                    : event.angleDelta.y / 120 * Application.styleHints.wheelScrollLines * 20
                        fl.contentY = Math.max(0, Math.min(Math.max(0, fl.contentHeight - fl.height), fl.contentY - weg))
                    }
                }

                readonly property var st: win.statsNow
                readonly property real innen: width - 2 * win.rand   // wie der Inhalt darunter
                // Breiten aus dem längsten möglichen Text : Wahl der Fassung und Platz fürs Modell ändern sich nicht im Sekundentakt
                TextMetrics { id: stripVollMax; font: win.monoBadgeFont; text: stripKurzMax.text + "   \u25BC 1023.9K \u25B2 1023.9K" }
                TextMetrics { id: stripKurzMax; font: win.monoBadgeFont; text: "CPU 100 %   RAM 1023.9 " + win.trad("GB") }
                readonly property bool mitNetz: stripVollMax.advanceWidth + (needModel ? 160 : 0) <= innen
                readonly property real teleW: needTele ? Math.ceil(mitNetz ? stripVollMax.advanceWidth : stripKurzMax.advanceWidth) : 0

                QQC2.Label {
                    id: stripTele
                    objectName: "stripTele"
                    visible: infoStrip.needTele
                    anchors.left: parent.left
                    anchors.leftMargin: win.rand
                    anchors.verticalCenter: parent.verticalCenter
                    font: win.monoBadgeFont
                    color: infoStrip.schrift
                    textFormat: Text.PlainText
                    text: infoStrip.st.cpu === undefined ? ""
                          : "CPU " + infoStrip.st.cpu + " %   RAM " + win.taille(infoStrip.st.ramUsed)
                            + (infoStrip.mitNetz ? "   \u25BC " + win.rateMini(infoStrip.st.down) + " \u25B2 " + win.rateMini(infoStrip.st.up) : "")
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
                QQC2.Label {
                    id: stripModel
                    objectName: "stripModel"
                    visible: infoStrip.needModel
                    anchors.right: parent.right
                    anchors.rightMargin: win.rand
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, Math.max(0, infoStrip.innen - infoStrip.teleW - (infoStrip.needTele ? 24 : 0)))
                    elide: Text.ElideRight
                    font: win.badgeFont
                    color: infoStrip.schrift
                    textFormat: Text.PlainText
                    text: win.pcModel
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                    HoverHandler { id: stripModelHover }
                    QQC2.ToolTip.visible: stripModelHover.hovered && truncated
                    QQC2.ToolTip.delay: 400
                    QQC2.ToolTip.text: win.tipPlain(text)
                }
                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: win.dividerW
                    color: win.hairline
                }
            }

            QQC2.ScrollView {
                id: scroll
                objectName: "mainScroll"
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: infoStrip.bottom
                anchors.bottom: parent.bottom
                contentWidth: availableWidth

                ColumnLayout {
                    width: scroll.availableWidth
                    spacing: 0

                    // Anzeige-Pillen (Bereiche ein- und ausblenden, Warnschwelle) : rechts in der Zeile des ersten Abschnittskopfs.
                    // Reicht der Platz dort nicht, stehen dieselben Schalter in den Einstellungen
                    Item {
                        id: pillen
                        objectName: "pillen"
                        readonly property bool allein: win.ersterKopf === null
                        visible: allein || win.cardAvail - win.ersterKopf.knopf.width - 16 >= pillRow.implicitWidth
                        Layout.fillWidth: true
                        Layout.preferredHeight: allein ? win.z(58) : 0
                        z: 5
                        Accessible.role: Accessible.Grouping
                        Accessible.name: win.trad("Show")
                        onVisibleChanged: if (!visible && schwelleLoader.offen) schwelleLoader.item.close()   // Fenster wurde schmal
                        Loader {   // nur die Warnschwelle, direkt unter ihrer Pille : die Karten bleiben sichtbar und färben sich mit
                            id: schwelleLoader
                            active: false
                            readonly property bool offen: item !== null && (item as QQC2.Popup) !== null && (item as QQC2.Popup).visible
                            sourceComponent: QQC2.Popup {
                                id: schwellePopup
                                objectName: "schwellePopup"
                                parent: pilleWarn
                                x: pilleWarn.width - width
                                y: pilleWarn.height + 6
                                width: Math.min(Math.round(340 * win.fontGrow), win.width - 2 * Kirigami.Units.gridUnit)
                                margins: 8
                                padding: 20
                                topPadding: 0
                                // ein Klick daneben schließt nur, er wählt keine Karte aus ; ohne Abdunkeln, sonst sähe man die Farben nicht
                                modal: true
                                dim: false
                                focus: true
                                closePolicy: QQC2.Popup.CloseOnEscape | QQC2.Popup.CloseOnPressOutside
                                Kirigami.Theme.colorSet: Kirigami.Theme.Window
                                Kirigami.Theme.inherit: false
                                background: Kirigami.ShadowedRectangle {   // Schatten statt Abdunkeln : hebt das Fenster von den Karten ab
                                    shadow.size: 24
                                    shadow.yOffset: 6
                                    shadow.color: Qt.rgba(0, 0, 0, win.darkTheme ? 0.5 : 0.22)
                                    radius: win.rPanel
                                    color: Kirigami.Theme.backgroundColor
                                    border.width: 1
                                    border.color: win.hairline
                                }
                                onOpened: schwelleInhalt.regler.forceActiveFocus(Qt.TabFocusReason)
                                contentItem: ColumnLayout {
                                    spacing: 4
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Layout.topMargin: 8
                                        Layout.rightMargin: -8
                                        spacing: 8
                                        QQC2.Label {
                                            Layout.fillWidth: true
                                            wrapMode: Text.Wrap
                                            text: win.trad("Warning threshold for free space")
                                            font.family: win.uiFont
                                            font.weight: Font.DemiBold
                                            font.pixelSize: win.px13
                                            Accessible.role: Accessible.Heading
                                        }
                                        QQC2.ToolButton {
                                            icon.name: "window-close"
                                            display: QQC2.AbstractButton.IconOnly
                                            text: win.trad("Close")
                                            Accessible.name: win.trad("Close")
                                            onClicked: schwellePopup.close()
                                        }
                                    }
                                    WarnSchwelle {
                                        id: schwelleInhalt
                                        Layout.fillWidth: true
                                    }
                                }
                            }
                        }
                        Row {
                            id: pillRow
                            anchors.right: parent.right
                            anchors.rightMargin: win.rand
                            y: win.z(22) + Math.round((win.z(28) - height) / 2)
                            spacing: win.z(8)
                            Repeater {
                                model: [
                                    { t: win.trad("Folders ({n})"), k: "folders" },
                                    { t: win.trad("Drives"), v: win.trad("Devices and drives ({n})"), k: "disks" },
                                    { t: win.trad("Network"), v: win.trad("Network locations ({n})"), k: "net" },
                                    { t: win.trad("Printers"), v: win.trad("Printers and devices ({n})"), k: "printers" },
                                    { t: win.trad("Quick access ({n})"), k: "quick" }
                                ]
                                delegate: AnzeigePille {
                                    objectName: "pille_" + modelData.k
                                    text: win.sectName(modelData.t)
                                    Accessible.name: win.sectName(modelData.v || modelData.t)
                                    checkable: true
                                    checked: win[modelData.k + "Shown"]
                                    onToggled: {
                                        win[modelData.k + "Shown"] = checked
                                        checked = Qt.binding(function() { return win[modelData.k + "Shown"] })
                                    }
                                }
                            }
                            AnzeigePille {
                                id: pilleWarn
                                objectName: "pille_warn"
                                text: win.trad("Warning threshold…")
                                warnung: true
                                onClicked: win.lazy(schwelleLoader).open()
                            }
                        }
                    }

                    // En-tête de rubrique "Périphériques et lecteurs"
                    Item {
                        visible: win.disksShown
                        Layout.fillWidth: true
                        Layout.leftMargin: win.rand
                        Layout.rightMargin: win.rand
                        Layout.topMargin: win.z(22)
                        Layout.bottomMargin: win.z(10)
                        implicitHeight: hdrDisks.implicitHeight

                        SectionHeader {
                            id: hdrDisks
                            anchors.left: parent.left
                            anchors.right: parent.right
                            fmt: win.trad("Devices and drives ({n})")
                            count: win.fDisks.length
                            collapsed: win.disksCollapsed
                            onToggled: win.disksCollapsed = !win.disksCollapsed
                        }
                    }

                    // Cartes des disques
                    Klappe {
                        id: laufwerkKlappe
                        offen: win.disksShown && !win.disksCollapsed
                        inhalt: laufwerkKlappeGrid
                    GridLayout {
                        id: laufwerkKlappeGrid
                        width: parent.width
                        columns: win.cardCols
                        columnSpacing: win.cardGap
                        rowSpacing: win.cardGap
                        uniformCellWidths: true

                        Repeater {
                            model: disksModell.kennungen
                            delegate: Item {
                                Layout.fillWidth: false
                                Layout.fillHeight: true   // ausgehängte Karten strecken sich in gemischten Reihen
                                Layout.preferredWidth: win.cardWidth
                                Layout.preferredHeight: Math.max(diskSpalte.implicitHeight, win.kIcon * (ausgehaengt ? 0.7 : 1)) + 2 * win.z(16)
                                property real frac: modelData.total > 0 ? modelData.used / modelData.total : 0
                                id: diskRoot
                                readonly property var modelData: disksModell.daten[index] || ({})
                                readonly property bool ausgehaengt: modelData.isUnmounted === true
                                readonly property bool gefuellt: !ausgehaengt && modelData.total > 0
                                readonly property int stufe: win.fuellStufe(frac, modelData.isOptical === true)
                                // Raten : hängt nicht am einzelnen Messwert, damit sich die Höhe im Sekundentakt nie ändert
                                readonly property bool zeigtIo: backend.driveIo && win.ioDa && !ausgehaengt && modelData.isOptical !== true
                                readonly property bool navSel: win.selectedKey === modelData.mountpoint
                                onNavSelChanged: if (navSel) win.revealItem(diskRoot)
                                Accessible.role: Accessible.Button
                                Accessible.name: modelData.label + ", " + modelData.freeText
                                                 + (gefuellt ? ", " + Math.round(frac * 100) + " %" + (stufe > 0 ? ", " + win.trad("Almost full") : "") : "")
                                                 + (tempFeld.visible ? ", " + win.trad("Temperature") + " " + Math.round(tempFeld.t.c) + " °C" : "")
                                                 + (modelData.healthText ? ", " + modelData.healthText : "")

                                KartenFlaeche {}
                                Item {
                                    width: Math.round(win.kIcon * (diskRoot.ausgehaengt ? 0.7 : 1))
                                    height: width
                                    x: win.kPad + Math.round((win.kIcon - width) / 2)
                                    y: Math.round((diskRoot.height - height) / 2)
                                    Kirigami.Icon {
                                        anchors.fill: parent
                                        source: modelData.icon
                                        roundToIconSize: false
                                        opacity: diskRoot.ausgehaengt ? 0.55 : 1.0
                                    }
                                    // santeDisque (1.1) : pastille orange (usure) ou rouge (défaillant)
                                    Image {
                                        readonly property string src: modelData.health ? (badgeHealth[modelData.health] || "") : ""
                                        visible: src !== ""
                                        source: src
                                        width: 18; height: 18
                                        sourceSize.width: 72
                                        sourceSize.height: 72
                                        smooth: true
                                        mipmap: true
                                        anchors.right: parent.right
                                        anchors.bottom: parent.bottom
                                        anchors.rightMargin: -3
                                        anchors.bottomMargin: -3
                                    }
                                }
                                ColumnLayout {
                                    id: diskSpalte
                                    x: win.kText
                                    y: Math.round((diskRoot.height - height) / 2)
                                    width: diskRoot.width - win.kText - win.kPad
                                    spacing: diskRoot.ausgehaengt ? win.z(4) : win.z(9)
                                    RowLayout {   // Name und Temperatur
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: win.f(17)
                                        Layout.maximumHeight: win.f(17)
                                        spacing: 8
                                        ElideLabel {   // gekürzt : voller Name im Tooltip
                                            text: modelData.label
                                            font.family: win.uiFont
                                            font.pixelSize: win.fCard
                                            font.weight: Font.DemiBold
                                            color: diskRoot.ausgehaengt ? win.textSecondary : win.textHell
                                            Layout.fillWidth: true
                                        }
                                        // festplattenTemperatur : reiner Text, erst bei « warm » / « heiß » eine Plakette ; nur mit Sensorwert
                                        Item {
                                            id: tempFeld
                                            readonly property var t: win.tempsNow[modelData.device]
                                            readonly property bool auffaellig: t !== undefined && t.level !== "ok"
                                            readonly property color tone: t !== undefined && t.level === "hot" ? win.sysRed : win.sysOrange
                                            visible: t !== undefined && backend.driveTemp
                                            implicitWidth: tempText.implicitWidth + (auffaellig ? 16 : 0)
                                            implicitHeight: win.f(17)
                                            Accessible.role: Accessible.StaticText
                                            Accessible.name: t !== undefined ? win.trad("Temperature") + ": " + Math.round(t.c) + " °C" : ""
                                            Rectangle {   // 20 px hoch, ragt über die 16-px-Zeile hinaus, ohne sie zu erhöhen
                                                visible: tempFeld.auffaellig
                                                anchors.centerIn: parent
                                                width: parent.width
                                                height: win.z(21)
                                                radius: height / 2
                                                color: win.badgeFill(tempFeld.tone)
                                            }
                                            QQC2.Label {
                                                id: tempText
                                                anchors.centerIn: parent
                                                text: tempFeld.t !== undefined ? Math.round(tempFeld.t.c) + " °C" : ""
                                                font.family: win.uiFont
                                                font.pixelSize: win.fMeta
                                                font.weight: tempFeld.auffaellig ? Font.DemiBold : Font.Normal
                                                font.features: { "tnum": 1 }
                                                color: tempFeld.auffaellig ? win.badgeText(tempFeld.tone) : win.textSecondary
                                            }
                                            HoverHandler { id: tempHover }
                                            QQC2.ToolTip.visible: tempHover.hovered
                                            QQC2.ToolTip.delay: 300
                                            QQC2.ToolTip.text: tempFeld.t !== undefined ? win.trad("Temperature") + ": " + tempFeld.t.c.toFixed(1).replace(".", trDecimal) + " °C" : ""
                                        }
                                    }
                                    SpeicherBlock {
                                        Layout.fillWidth: true
                                        anteil: diskRoot.frac
                                        stufe: diskRoot.stufe
                                        gefuellt: diskRoot.gefuellt
                                        text: modelData.freeText || ""
                                        frei: modelData.total > 0 ? win.taille(modelData.free) : ""
                                    }
                                    ElideLabel {   // santeDisque (1.1) : ersetzt die Ratenzeile
                                        visible: !!modelData.healthText
                                        text: modelData.healthText || ""
                                        font.family: win.uiFont
                                        font.pixelSize: win.fMeta
                                        font.weight: Font.DemiBold
                                        color: win.badgeText(modelData.health === "fail" ? win.healthFailColor : win.healthWarnColor)
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: win.f(17)
                                        Layout.maximumHeight: win.f(17)
                                    }
                                    IoLine {
                                        visible: diskRoot.zeigtIo && !modelData.healthText
                                        Layout.fillWidth: true
                                        daten: win.ioNow[modelData.device]
                                    }
                                }
                                GlassHover {
                                    anchors.fill: parent
                                    hovered: cardMouse.containsMouse
                                    pressed: cardMouse.pressed
                                    selected: win.selectedKey === modelData.mountpoint
                                }
                                MouseArea {
                                    id: cardMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onPressed: {
                                        win.selectedKey = modelData.mountpoint
                                        keyHandler.forceActiveFocus()
                                    }
                                    onDoubleClicked: function(mouse) {
                                        if (!win.singleClick && mouse.button === Qt.LeftButton)
                                            backend.openFolder(modelData.mountpoint)
                                    }
                                    onClicked: function(mouse) {
                                        if (mouse.button === Qt.RightButton)
                                            diskMenuL.openMenu()
                                        else if (win.singleClick && mouse.button === Qt.LeftButton && win.activationAllowed())
                                            backend.openFolder(modelData.mountpoint)
                                    }
                                }
                                Connections {   // Menü-Taste bzw. Umschalt+F10
                                    target: win
                                    function onMenueFuer(key) {
                                        if (key === modelData.mountpoint)
                                            diskMenuL.openMenu(null, diskMenuL.parent)
                                    }
                                }
                                LazyMenu {
                                    id: diskMenuL
                                    sourceComponent: QQC2.Menu {
                                        QQC2.MenuItem {
                                            text: win.openLabel(modelData.mountpoint)
                                            icon.name: win.openIcon(modelData.mountpoint)
                                            onTriggered: backend.openFolder(modelData.mountpoint)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Mount")
                                            icon.name: "media-mount"
                                            visible: modelData.isUnmounted === true
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.mountDevice(modelData.device)
                                        }
                                        QQC2.MenuItem {
                                            text: win.terminalLabel
                                            icon.name: backend.terminalIcon
                                            visible: modelData.mountpoint.charAt(0) === "/"
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.openTerminal(modelData.mountpoint)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Analyze storage")
                                            icon.name: "filelight"
                                            visible: ((backend && backend.tools) ? backend.tools : ({})).analyze && modelData.mountpoint.charAt(0) === "/"
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.launchTool("analyze", modelData.mountpoint)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Copy path")
                                            icon.name: "edit-copy"
                                            visible: modelData.mountpoint.charAt(0) === "/"
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.copyPath(modelData.mountpoint)
                                        }
                                        QQC2.MenuItem {
                                            visible: modelData.mountpoint.charAt(0) === "/"
                                            height: visible ? implicitHeight : 0
                                            text: win.isPinned(modelData.mountpoint) ? win.trad("Unpin from Quick access")
                                                                                     : win.trad("Pin to Quick access")
                                            icon.name: win.isPinned(modelData.mountpoint) ? "window-unpin" : "window-pin"
                                            onTriggered: win.isPinned(modelData.mountpoint) ? backend.unpinPath(modelData.mountpoint)
                                                                                            : backend.pinPath(modelData.mountpoint, modelData.label, "drive-harddisk")
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Unmount")
                                            icon.name: "media-mount"
                                            visible: win.aushaengbar(modelData)
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.unmountDevice(modelData.device, modelData.label)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Safely remove")
                                            icon.name: "media-eject"
                                            visible: modelData.isUsb && modelData.isUnmounted !== true
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.ejectDevice(modelData.device, modelData.label)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Eject")
                                            icon.name: "media-eject"
                                            visible: modelData.isOptical === true
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.ejectOptical(modelData.device)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Properties")
                                            icon.name: "document-properties"
                                            visible: modelData.isUnmounted !== true
                                            height: visible ? implicitHeight : 0
                                            onTriggered: win.showProps(modelData)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    }

                    // En-tête de rubrique "Emplacements réseau"
                    Item {
                        visible: win.netShown && win.fNets.length > 0
                        Layout.fillWidth: true
                        Layout.leftMargin: win.rand
                        Layout.rightMargin: win.rand
                        Layout.topMargin: win.z(22)
                        Layout.bottomMargin: win.z(10)
                        implicitHeight: hdrNet.implicitHeight

                        SectionHeader {
                            id: hdrNet
                            anchors.left: parent.left
                            anchors.right: parent.right
                            fmt: win.trad("Network locations ({n})")
                            count: win.fNets.length
                            collapsed: win.netCollapsed
                            onToggled: win.netCollapsed = !win.netCollapsed
                        }
                    }

                    // Cartes des emplacements réseau : partages montés et emplacements ajoutés par l'utilisateur
                    Klappe {
                        id: netzKlappe
                        offen: win.netShown && !win.netCollapsed && win.fNets.length > 0
                        inhalt: netzKlappeGrid
                    GridLayout {
                        id: netzKlappeGrid
                        width: parent.width
                        columns: win.cardCols
                        columnSpacing: win.cardGap
                        rowSpacing: win.cardGap
                        uniformCellWidths: true

                        Repeater {
                            model: netsModell.kennungen
                            delegate: Item {
                                Layout.fillWidth: false
                                Layout.fillHeight: true
                                Layout.preferredWidth: win.cardWidth
                                Layout.preferredHeight: Math.max(netSpalte.implicitHeight, win.kIcon * 1) + 2 * win.z(16)
                                property real frac: modelData.total > 0 ? modelData.used / modelData.total : 0
                                id: netRoot
                                readonly property var modelData: netsModell.daten[index] || ({})
                                readonly property bool navSel: win.selectedKey === modelData.mountpoint
                                onNavSelChanged: if (navSel) win.revealItem(netRoot)
                                readonly property bool offline: modelData.available === false
                                readonly property int stufe: offline ? 0 : win.fuellStufe(frac, false)
                                Accessible.role: Accessible.Button
                                Accessible.name: modelData.label + ", " + (modelData.freeText || "")
                                                 + (modelData.total > 0 ? ", " + Math.round(frac * 100) + " %" + (stufe > 0 ? ", " + win.trad("Almost full") : "") : "")

                                KartenFlaeche {}
                                Item {
                                    width: win.kIcon
                                    height: width
                                    x: win.kPad + Math.round((win.kIcon - width) / 2)
                                    y: Math.round((netRoot.height - height) / 2)
                                    Kirigami.Icon {
                                        anchors.fill: parent
                                        source: modelData.icon
                                        roundToIconSize: false
                                        opacity: netRoot.offline ? 0.55 : 1.0
                                    }
                                    // Pastille rouge : serveur non joignable
                                    // pastilleSvg : image vectorielle nette
                                    Image {
                                        visible: netRoot.offline && badgeOffline !== ""
                                        source: badgeOffline
                                        width: 18; height: 18
                                        sourceSize.width: 72
                                        sourceSize.height: 72
                                        smooth: true
                                        mipmap: true
                                        anchors.right: parent.right
                                        anchors.bottom: parent.bottom
                                        anchors.rightMargin: -3
                                        anchors.bottomMargin: -3
                                    }
                                }
                                ColumnLayout {
                                    id: netSpalte
                                    x: win.kText
                                    y: Math.round((netRoot.height - height) / 2)
                                    width: netRoot.width - win.kText - win.kPad
                                    spacing: win.z(9)
                                    ElideLabel {
                                        text: modelData.label
                                        font.family: win.uiFont
                                        font.pixelSize: win.fCard
                                        font.weight: Font.DemiBold
                                        color: netRoot.offline ? win.textSecondary : win.textHell
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: win.f(17)
                                        Layout.maximumHeight: win.f(17)
                                        elide: Text.ElideRight
                                    }
                                    SpeicherBlock {
                                        Layout.fillWidth: true
                                        anteil: netRoot.frac
                                        stufe: netRoot.stufe
                                        gefuellt: modelData.total > 0
                                        gedaempft: netRoot.offline
                                        text: modelData.freeText || ""
                                        frei: modelData.total > 0 ? win.taille(modelData.free) : ""
                                    }
                                }

                                GlassHover {
                                    anchors.fill: parent
                                    hovered: netCardMouse.containsMouse
                                    pressed: netCardMouse.pressed
                                    selected: win.selectedKey === modelData.mountpoint
                                }
                                MouseArea {
                                    id: netCardMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onPressed: {
                                        win.selectedKey = modelData.mountpoint
                                        keyHandler.forceActiveFocus()
                                    }
                                    function activate() {
                                        if (offline) {
                                            win.netzWeg(modelData)
                                        } else {
                                            backend.openFolder(modelData.mountpoint)
                                        }
                                    }
                                    onDoubleClicked: function(mouse) {
                                        if (!win.singleClick && mouse.button === Qt.LeftButton)
                                            activate()
                                    }
                                    onClicked: function(mouse) {
                                        if (mouse.button === Qt.RightButton)
                                            netMenuL.openMenu()
                                        else if (win.singleClick && mouse.button === Qt.LeftButton && win.activationAllowed())
                                            activate()
                                    }
                                }
                                Connections {   // Menü-Taste bzw. Umschalt+F10
                                    target: win
                                    function onMenueFuer(key) {
                                        if (key === modelData.mountpoint)
                                            netMenuL.openMenu(null, netMenuL.parent)
                                    }
                                }
                                LazyMenu {
                                    id: netMenuL
                                    sourceComponent: QQC2.Menu {
                                        QQC2.MenuItem {
                                            text: win.openLabel(modelData.mountpoint)
                                            icon.name: win.openIcon(modelData.mountpoint)
                                            enabled: !offline
                                            onTriggered: backend.openFolder(modelData.mountpoint)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Properties")
                                            icon.name: "document-properties"
                                            visible: modelData.mounted === true || modelData.total > 0
                                            height: visible ? implicitHeight : 0
                                            onTriggered: win.showProps(modelData)
                                        }
                                        QQC2.MenuItem {
                                            text: win.terminalLabel
                                            icon.name: backend.terminalIcon
                                            visible: modelData.mounted === true && modelData.mountpoint.charAt(0) === "/"
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.openTerminal(modelData.mountpoint)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Copy path")
                                            icon.name: "edit-copy"
                                            onTriggered: backend.copyPath(modelData.mountpoint)
                                        }
                                        QQC2.MenuItem {
                                            visible: modelData.mountpoint.charAt(0) === "/"
                                            height: visible ? implicitHeight : 0
                                            text: win.isPinned(modelData.mountpoint) ? win.trad("Unpin from Quick access")
                                                                                     : win.trad("Pin to Quick access")
                                            icon.name: win.isPinned(modelData.mountpoint) ? "window-unpin" : "window-pin"
                                            onTriggered: win.isPinned(modelData.mountpoint) ? backend.unpinPath(modelData.mountpoint)
                                                                                            : backend.pinPath(modelData.mountpoint, modelData.label, "drive-harddisk")
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Disconnect")
                                            icon.name: "network-disconnect"
                                            visible: modelData.mounted === true && modelData.mountpoint.charAt(0) === "/"
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.unmountNetwork(modelData.mountpoint)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Remove this location")
                                            icon.name: "list-remove"
                                            visible: modelData.configured === true
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.removeNetwork(modelData.url)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    }

                    // En-tête de rubrique "Dossiers"
                    Item {
                        visible: win.foldersShown
                        Layout.fillWidth: true
                        Layout.leftMargin: win.rand
                        Layout.rightMargin: win.rand
                        Layout.topMargin: win.z(22)
                        Layout.bottomMargin: win.z(10)
                        implicitHeight: hdrFolders.implicitHeight

                        SectionHeader {
                            id: hdrFolders
                            anchors.left: parent.left
                            anchors.right: parent.right
                            fmt: win.trad("Folders ({n})")
                            count: win.fFolders.length
                            collapsed: win.foldersCollapsed
                            onToggled: win.foldersCollapsed = !win.foldersCollapsed
                        }
                    }

                    // Grille des dossiers
                    Klappe {
                        id: ordnerKlappe
                        offen: win.foldersShown && !win.foldersCollapsed
                        inhalt: ordnerKlappeGrid
                    GridLayout {
                        id: ordnerKlappeGrid
                        width: parent.width
                        // so viele Kacheln je Reihe, wie Platz ist ; die Breite füllt die Zeile
                        readonly property real kachelMin: Math.max(win.z(128), Math.ceil(folderLongest.advanceWidth) + win.z(24))
                        columns: Math.max(1, Math.min(win.fFolders.length, Math.floor((win.cardAvail + win.cardGap) / (kachelMin + win.cardGap))))
                        readonly property real cellWidth: Math.min(win.f(420), Math.floor((win.cardAvail - (columns - 1) * win.cardGap) / columns))
                        columnSpacing: win.cardGap
                        rowSpacing: win.cardGap
                        uniformCellWidths: true
                        TextMetrics {
                            id: folderLongest
                            font: Qt.font({ family: win.uiFont, pixelSize: win.fBody, weight: Font.Medium, letterSpacing: win.uiTracking })
                            text: {
                                var m = ""
                                for (let i = 0; i < foldersModel.length; i++)
                                    if (foldersModel[i].label.length > m.length)
                                        m = foldersModel[i].label
                                return m
                            }
                        }

                        Repeater {
                            model: win.fFolders
                            delegate: Item {
                                Layout.fillWidth: false
                                Layout.preferredWidth: ordnerKlappeGrid.cellWidth
                                Layout.preferredHeight: win.z(120)
                                id: navRoot
                                readonly property bool navSel: win.selectedKey === "folder:" + modelData.path
                                onNavSelChanged: if (navSel) win.revealItem(navRoot)
                                Accessible.role: Accessible.Button
                                Accessible.name: modelData.label

                                KartenFlaeche {}
                                Column {
                                    anchors.centerIn: parent
                                    spacing: win.z(8)
                                    Kirigami.Icon {
                                        anchors.horizontalCenter: parent.horizontalCenter
                                        source: modelData.icon
                                        width: win.z(64); height: width
                                        roundToIconSize: false
                                    }
                                    QQC2.Label {
                                        width: navRoot.width - win.z(16)
                                        horizontalAlignment: Text.AlignHCenter
                                        text: modelData.label
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        font.pixelSize: win.fBody
                                        font.weight: Font.Medium
                                        color: win.textHell
                                    }
                                }
                                GlassHover {
                                    anchors.left: parent.left
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    width: parent.width
                                    hovered: folderMouse.containsMouse
                                    pressed: folderMouse.pressed
                                    selected: navRoot.navSel
                                }
                                MouseArea {
                                    id: folderMouse
                                    anchors.left: parent.left
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    width: parent.width
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onPressed: { win.selectedKey = "folder:" + modelData.path; keyHandler.forceActiveFocus() }
                                    onDoubleClicked: function(mouse) {
                                        if (!win.singleClick && mouse.button === Qt.LeftButton)
                                            backend.openFolder(modelData.path)
                                    }
                                    onClicked: function(mouse) {
                                        if (mouse.button === Qt.RightButton)
                                            folderMenuL.openMenu()
                                        else if (win.singleClick && mouse.button === Qt.LeftButton && win.activationAllowed())
                                            backend.openFolder(modelData.path)
                                    }
                                }
                                Connections {   // Menü-Taste bzw. Umschalt+F10
                                    target: win
                                    function onMenueFuer(key) {
                                        if (key === "folder:" + modelData.path)
                                            folderMenuL.openMenu(null, folderMenuL.parent)
                                    }
                                }
                                LazyMenu {
                                    id: folderMenuL
                                    sourceComponent: QQC2.Menu {
                                        QQC2.MenuItem {
                                            text: win.openLabel(modelData.path)
                                            icon.name: win.openIcon(modelData.path)
                                            onTriggered: backend.openFolder(modelData.path)
                                        }
                                        QQC2.MenuItem {
                                            text: win.terminalLabel
                                            icon.name: backend.terminalIcon
                                            onTriggered: backend.openTerminal(modelData.path)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Analyze storage")
                                            icon.name: "filelight"
                                            visible: ((backend && backend.tools) ? backend.tools : ({})).analyze
                                            height: visible ? implicitHeight : 0
                                            onTriggered: backend.launchTool("analyze", modelData.path)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Copy path")
                                            icon.name: "edit-copy"
                                            onTriggered: backend.copyPath(modelData.path)
                                        }
                                        QQC2.MenuSeparator {}
                                        QQC2.MenuItem {
                                            text: win.isPinned(modelData.path) ? win.trad("Unpin from Quick access")
                                                                               : win.trad("Pin to Quick access")
                                            icon.name: win.isPinned(modelData.path) ? "window-unpin" : "window-pin"
                                            onTriggered: win.isPinned(modelData.path) ? backend.unpinPath(modelData.path)
                                                                                      : backend.pinPath(modelData.path, modelData.label, modelData.icon)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    }

                    // Imprimantes et périphériques : information seulement, sous les emplacements réseau
                    Item {
                        visible: win.printersShown && ((backend && backend.printers) ? backend.printers : []).length > 0
                        Layout.fillWidth: true
                        Layout.leftMargin: win.rand
                        Layout.rightMargin: win.rand
                        Layout.topMargin: win.z(22)
                        Layout.bottomMargin: win.z(10)
                        implicitHeight: hdrPrinters.implicitHeight

                        SectionHeader {
                            id: hdrPrinters
                            anchors.left: parent.left
                            anchors.right: parent.right
                            fmt: win.trad("Printers and devices ({n})")
                            count: win.fPrinters.length
                            collapsed: win.printersCollapsed
                            onToggled: win.printersCollapsed = !win.printersCollapsed
                        }
                    }

                    Klappe {
                        id: geraeteKlappe
                        offen: win.printersShown && ((backend && backend.printers) ? backend.printers : []).length > 0 && !win.printersCollapsed
                        inhalt: geraeteKlappeGrid
                    GridLayout {
                        id: geraeteKlappeGrid
                        width: parent.width
                        columns: win.devCols
                        columnSpacing: win.cardGap
                        rowSpacing: win.cardGap
                        uniformCellWidths: true

                        Repeater {
                            model: printersModell.kennungen
                            delegate: Item {
                                Layout.fillWidth: false
                                Layout.preferredWidth: win.devWidth
                                Layout.preferredHeight: win.z(72)
                                id: printerRoot
                                readonly property var modelData: printersModell.daten[index] || ({})
                                readonly property bool navSel: win.selectedKey === modelData.key
                                onNavSelChanged: if (navSel) win.revealItem(printerRoot)
                                Accessible.role: Accessible.Button
                                Accessible.name: modelData.label + ", " + (modelData.statusText || "")
                                readonly property string settingsMod: win.settingsModuleFor(modelData)

                                KartenFlaeche {}
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: win.z(16)
                                    anchors.rightMargin: win.z(16)
                                    spacing: win.z(14)

                                    Kirigami.Icon {
                                        source: modelData.icon
                                        Layout.preferredWidth: win.z(44)
                                        Layout.preferredHeight: win.z(44)
                                        Layout.alignment: Qt.AlignVCenter
                                        roundToIconSize: false
                                        opacity: modelData.offline ? 0.55 : 1.0
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        Layout.alignment: Qt.AlignVCenter
                                        spacing: 4

                                        ElideLabel {
                                            text: modelData.label
                                            font.family: win.uiFont
                                            font.pixelSize: win.fBody
                                            font.weight: Font.DemiBold
                                            color: modelData.offline ? win.textSecondary : win.textHell
                                            Layout.fillWidth: true
                                            elide: Text.ElideRight
                                        }
                                        ElideLabel {
                                            text: modelData.statusText
                                            font.family: win.uiFont
                                            font.pixelSize: win.fMeta
                                            color: modelData.offline ? win.textTertiary : win.textSecondary
                                            Layout.fillWidth: true
                                            elide: Text.ElideRight
                                        }
                                    }

                                    // tintenBalken : Füllstand je Patrone als kleines Balkendiagramm direkt auf der Druckerkarte
                                    Item {
                                        id: inkBox
                                        readonly property var inks: modelData.inks || []
                                        visible: inks.length > 0 && modelData.offline !== true
                                        Layout.preferredWidth: inks.length * 8 + Math.max(0, inks.length - 1) * 4
                                        Layout.preferredHeight: 40
                                        Layout.alignment: Qt.AlignVCenter
                                        Row {
                                            spacing: 4
                                            Repeater {
                                                model: inkBox.inks
                                                delegate: Item {
                                                    width: 8
                                                    height: 40
                                                    // Schwarz und sehr dunkle Töne (#000000 vom Drucker, #222222 aus dem Farbnamen) : auf dunklem Grund unsichtbar
                                                    readonly property color farbe: modelData.color
                                                    readonly property bool dark: farbe.hslLightness < 0.2
                                                    // Niedrigstand (Schwelle des Druckers, sonst 10 % : modelData.low) : rote Kontur
                                                    readonly property bool low: modelData.low === true
                                                    Rectangle {   // Slot : 100-%-Skala, die Füllung zeigt den Stand relativ zur vollen Höhe
                                                        anchors.fill: parent
                                                        radius: win.rSmall
                                                        color: win.darkTheme ? Qt.rgba(1, 1, 1, 0.13) : Qt.rgba(0, 0, 0, 0.12)   // Glas-Track, kein Kasten
                                                        border.width: parent.low ? 1 : 0
                                                        border.color: win.gaugeRed
                                                    }
                                                    Rectangle {   // Füllung, wächst von unten
                                                        property real shown: 0
                                                        Component.onCompleted: shown = modelData.level
                                                        Behavior on shown { NumberAnimation { duration: win.dauer(600); easing.type: Easing.OutCubic } }
                                                        anchors.bottom: parent.bottom
                                                        width: parent.width
                                                        height: Math.max(parent.width, parent.height * shown / 100)
                                                        radius: win.rSmall
                                                        visible: modelData.level > 0
                                                        // schwarze Tinte würde auf dunklem Thema verschwinden : dann Textfarbe des Themas
                                                        color: parent.dark ? Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g, Kirigami.Theme.textColor.b, 0.85)
                                                                           : parent.farbe
                                                        // im Hellen eine Haarlinie innen : Gelb hebt sich sonst nicht vom Grund ab
                                                        border.width: win.darkTheme ? 0 : 1
                                                        border.color: Qt.rgba(0, 0, 0, 0.14)
                                                    }
                                                }
                                            }
                                        }
                                        HoverHandler { id: inkHover }
                                        QQC2.ToolTip.visible: inkHover.hovered
                                        QQC2.ToolTip.delay: 300
                                        QQC2.ToolTip.text: win.trad("Ink levels") + "\\n" + inks.map(function(i) {
                                            return i.name + ": " + i.level + " %" + (i.low === true ? "  \u26A0" : "") }).join("\\n")
                                        Accessible.role: Accessible.StaticText
                                        Accessible.name: win.trad("Ink levels") + ": " + inks.map(function(i) { return i.name + " " + i.level + " %" }).join(", ")
                                    }
                                    // Meldet ein Drucker keine Einzelwerte (marker-names / marker-levels), bleibt ein Strich mit Hinweis
                                    Item {
                                        visible: inkBox.inks.length === 0 && modelData.indicator !== true && modelData.offline !== true
                                        Layout.preferredWidth: Kirigami.Units.iconSizes.small
                                        Layout.preferredHeight: 40
                                        Layout.alignment: Qt.AlignVCenter
                                        QQC2.Label {
                                            anchors.centerIn: parent
                                            text: "\u2013"
                                            opacity: 0.4
                                        }
                                        HoverHandler { id: inkNoneHover }
                                        QQC2.ToolTip.visible: inkNoneHover.hovered
                                        QQC2.ToolTip.delay: 300
                                        QQC2.ToolTip.text: win.trad("This printer does not report ink levels")
                                        Accessible.role: Accessible.StaticText
                                        Accessible.name: win.trad("This printer does not report ink levels")
                                    }
                                }
                                GlassHover {
                                    anchors.fill: parent
                                    hovered: printerMouse.containsMouse
                                    pressed: printerMouse.pressed
                                    selected: win.selectedKey === modelData.key
                                }
                                MouseArea {
                                    id: printerMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    onPressed: win.selectedKey = modelData.key
                                    function activate() {
                                        if (modelData.scanner === true)   // scannersInfo (1.1) : numériser avec Skanpage
                                            backend.launchApp("skanpage")
                                        else if (!modelData.indicator)
                                            win.showPrinter(modelData)
                                        else if (settingsMod !== "" && ((backend && backend.hasSettings) ? backend.hasSettings(settingsMod) : false))
                                            backend.openSettings(settingsMod)   // Controller, Maus, Tastatur … -> Systemeinstellungen
                                    }
                                    onDoubleClicked: function(mouse) {
                                        if (!win.singleClick && mouse.button === Qt.LeftButton)
                                            activate()
                                    }
                                    onClicked: function(mouse) {
                                        if (mouse.button === Qt.RightButton)
                                            printerMenuL.openMenu()
                                        else if (win.singleClick && mouse.button === Qt.LeftButton && win.activationAllowed())
                                            activate()
                                    }
                                }
                                Connections {   // Menü-Taste bzw. Umschalt+F10
                                    target: win
                                    function onMenueFuer(key) {
                                        if (key === modelData.key)
                                            printerMenuL.openMenu(null, printerMenuL.parent)
                                    }
                                }
                                LazyMenu {
                                    id: printerMenuL
                                    sourceComponent: QQC2.Menu {
                                        id: printerMenu
                                        readonly property bool isPrinter: !modelData.indicator
                                        QQC2.MenuItem {
                                            visible: modelData.scanner === true && backend.hasScanApp()
                                            text: win.trad("Scan…")
                                            icon.name: "document-scan"
                                            onTriggered: backend.launchApp("skanpage")
                                        }
                                        QQC2.MenuItem {
                                            visible: printerMenu.isPrinter
                                            text: win.trad("Properties")
                                            icon.name: "document-properties"
                                            onTriggered: win.showPrinter(modelData)
                                        }
                                        QQC2.MenuItem {
                                            visible: printerMenu.isPrinter && modelData.statusText.indexOf(win.trad("Default")) < 0
                                            text: win.trad("Set as default printer")
                                            icon.name: "emblem-default"
                                            onTriggered: backend.setDefaultPrinter(modelData.name)
                                        }
                                        QQC2.MenuItem {
                                            visible: printerMenu.isPrinter && modelData.offline !== true
                                            text: win.trad("Print test page")
                                            icon.name: "document-print"
                                            onTriggered: backend.printTestPage(modelData.name)
                                        }
                                        QQC2.MenuSeparator { visible: settingsMod !== "" && ((backend && backend.hasSettings) ? backend.hasSettings(settingsMod) : false) }
                                        QQC2.MenuItem {
                                            visible: settingsMod !== "" && ((backend && backend.hasSettings) ? backend.hasSettings(settingsMod) : false)
                                            text: win.trad("Open settings")
                                            icon.name: "configure"
                                            onTriggered: backend.openSettings(settingsMod)
                                        }
                                        QQC2.MenuItem {
                                            text: win.trad("Copy name")
                                            icon.name: "edit-copy"
                                            onTriggered: backend.copyText(modelData.name)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    }

                    Item { Layout.preferredHeight: 16 }   // Luft unter dem letzten Bereich
                }
            }

            // clicVideSelection : un clic à côté d'un disque retire sa sélection.
            // Zone transparente au-dessus du contenu ; elle n'accepte pas le clic, qui continue donc
            // vers l'élément dessous (qui se resélectionne s'il est visé).
            MouseArea {
                z: 10
                anchors.fill: parent
                onPressed: function(mouse) {
                    win.selectedKey = ""
                    win.navZone = "main"
                    keyHandler.forceActiveFocus()
                    mouse.accepted = false
                }
            }
        }
    }

    // seitenleiste : Schnellzugriff (angeheftete Ordner) und Baum « Dieser PC » wie im Windows-Explorer
    Item {
        id: sidebar
        objectName: "sidebar"
        visible: win.sideAuf > 0
        anchors.left: parent.left
        anchors.leftMargin: win.leftColW - win.sideWidth
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: win.sideWidth
        Kirigami.Theme.colorSet: Kirigami.Theme.View
        Kirigami.Theme.inherit: false

        // Material : eine Luminanzstufe über der Mitte, außen den Fensterecken folgend, rechts eine 1-px-Haarlinie
        SideMaterial { linkeSeite: true }
        // Kopf : App-Symbol, Name mit Versions-Plakette, Status mit Elementanzahl ; ersetzt oben links die Titelleiste
        // (ziehen verschiebt das Fenster, Doppelklick maximiert)
        Item {   // Titelband der Seitenleiste : frei (wie die Ampel-Zone im Finder), ziehen verschiebt das Fenster
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: win.titleBarH
            DragHandler {
                target: null
                acceptedButtons: Qt.LeftButton
                onActiveChanged: if (active) win.startSystemMove()
            }
            TapHandler {
                acceptedButtons: Qt.LeftButton
                onDoubleTapped: win.toggleMax()
            }
        }
        Item {   // im unteren Kopfband, mittig : dieselbe Zeile wie die kompakte Leiste und der Kopf des Inspectors
            id: heroCard
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 20
            anchors.rightMargin: 20
            height: win.kopfH - win.dividerW
            Accessible.role: Accessible.StaticText
            Accessible.name: win.title + " " + aboutInfo.version + ", " + (win.pcModel !== "" ? win.pcModel + ", " : "") + win.itemCountText
            DragHandler {
                target: null
                acceptedButtons: Qt.LeftButton
                onActiveChanged: if (active) win.startSystemMove()
            }
            TapHandler {
                acceptedButtons: Qt.LeftButton
                onDoubleTapped: win.toggleMax()
            }
            RowLayout {
                anchors.fill: parent
                spacing: win.zs(12)
                Image {
                    Layout.preferredWidth: win.zs(38)
                    Layout.preferredHeight: win.zs(38)
                    Layout.alignment: Qt.AlignVCenter
                    source: appIconUrl
                    readonly property bool vektor: appIconUrl.endsWith(".svg")   // Qt rechnet bei SVG die Bildschirmskalierung selbst ein
                    sourceSize.width: win.zs(38) * (vektor ? 1 : 2)
                    sourceSize.height: win.zs(38) * (vektor ? 1 : 2)
                    smooth: true
                    mipmap: !vektor
                    layer.enabled: win.effekte
                    layer.effect: MultiEffect { shadowEnabled: true; shadowColor: "#3d8bff"; shadowOpacity: 0.40; shadowBlur: 0.7; shadowVerticalOffset: 4 }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                    spacing: 2
                    RowLayout {
                        spacing: 8
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: win.title
                            font.family: win.uiFont
                            font.weight: Font.DemiBold
                            font.pixelSize: win.fs(14)
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }
                        QQC2.Label {
                            text: aboutInfo.version
                            font.family: win.uiFont
                            font.pixelSize: win.fs(11)
                            font.features: { "tnum": 1 }
                            color: win.textTertiary
                        }
                    }
                    RowLayout {
                        spacing: 4
                        QQC2.Label {
                            objectName: "heroModel"
                            // Issue #6 : Marke und Modell des Rechners statt « This PC · 12 items » ; abgeschaltet oder ohne
                            // DMI-Daten wie früher. Voller Name und Anzahl im Tooltip
                            textFormat: Text.PlainText
                            text: win.pcModel !== "" ? win.pcModel : (win.title === win.trad("This PC") ? "" : win.trad("This PC") + " · ") + win.itemCountText
                            font: win.inspFont
                            color: win.textSecondary
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            HoverHandler { id: heroSubHover }
                            QQC2.ToolTip.visible: heroSubHover.hovered && (win.pcModel !== "" || truncated)
                            QQC2.ToolTip.delay: 600
                            QQC2.ToolTip.text: win.tipPlain(win.pcModel !== "" ? win.pcModel + "\\n" + win.itemCountText : text)
                        }
                    }
                }
            }
        }
        SanfteLinie {   // endet auf topBarH wie die Linien der Mitte (kompakt) und des Inspectors ; volle Breite bis zur Spaltenlinie
            id: heroLine
            objectName: "sideHeadLine"
            anchors.top: parent.top
            anchors.topMargin: win.kopfH - win.dividerW
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.rightMargin: win.dividerW   // die senkrechte Spaltenlinie nicht doppelt decken
            height: win.dividerW
        }

        DropArea {   // Ordner aus Dolphin hineinziehen heftet sie an
            anchors.fill: parent
            keys: ["text/uri-list"]
            onDropped: function(drop) {
                for (let i = 0; i < drop.urls.length; i++)
                    backend.pinPath(drop.urls[i].toString(), "", "")
            }
        }
        // Ein gemeinsames Rechtsklick-Menü für alle Zeilen (wirkt auf rowMenu.t)
        LazyMenu {
            id: rowMenuL
            sourceComponent: QQC2.Menu {
                id: rowMenu
                property var t: ({})
                readonly property bool isPin: t.type === "pin"
                readonly property bool hatPfad: !!t.path   // false : nicht eingehängtes Laufwerk
                QQC2.MenuItem {
                    text: win.openLabel(rowMenu.t.path)
                    icon.name: win.openIcon(rowMenu.t.path)
                    onTriggered: backend.openFolder(rowMenu.t.path || rowMenu.t.driveKey)
                }
                QQC2.MenuItem {
                    text: win.trad("Mount")
                    icon.name: "media-mount"
                    visible: rowMenu.t.unmounted === true
                    height: visible ? implicitHeight : 0
                    onTriggered: backend.mountDevice(rowMenu.t.device)
                }
                QQC2.MenuItem {
                    text: win.terminalLabel
                    icon.name: backend.terminalIcon
                    visible: rowMenu.hatPfad
                    height: visible ? implicitHeight : 0
                    onTriggered: backend.openTerminal(rowMenu.t.path)
                }
                QQC2.MenuItem {
                    text: win.trad("Analyze storage")
                    icon.name: "filelight"
                    visible: ((backend && backend.tools) ? backend.tools : ({})).analyze === true && rowMenu.hatPfad
                    height: visible ? implicitHeight : 0
                    onTriggered: backend.launchTool("analyze", rowMenu.t.path)
                }
                QQC2.MenuItem {
                    text: win.trad("Copy path")
                    icon.name: "edit-copy"
                    visible: rowMenu.hatPfad
                    height: visible ? implicitHeight : 0
                    onTriggered: backend.copyPath(rowMenu.t.path)
                }
                QQC2.MenuItem {
                    text: win.trad("Unmount")
                    icon.name: "media-mount"
                    visible: rowMenu.t.canUnmount === true
                    height: visible ? implicitHeight : 0
                    onTriggered: backend.unmountDevice(rowMenu.t.device, rowMenu.t.label)
                }
                QQC2.MenuItem {
                    text: win.trad("Safely remove")
                    icon.name: "media-eject"
                    visible: rowMenu.t.removable === true
                    height: visible ? implicitHeight : 0
                    onTriggered: backend.ejectDevice(rowMenu.t.device, rowMenu.t.label)
                }
                QQC2.MenuSeparator {
                    visible: rowMenu.hatPfad
                    height: visible ? implicitHeight : 0
                }
                QQC2.MenuItem {
                    text: win.trad("Move up")
                    icon.name: "go-up"
                    visible: rowMenu.isPin
                    height: visible ? implicitHeight : 0
                    enabled: rowMenu.t.pinIndex > 0
                    onTriggered: backend.movePin(rowMenu.t.path, -1)
                }
                QQC2.MenuItem {
                    text: win.trad("Move down")
                    icon.name: "go-down"
                    visible: rowMenu.isPin
                    height: visible ? implicitHeight : 0
                    enabled: rowMenu.t.pinIndex < rowMenu.t.pinCount - 1
                    onTriggered: backend.movePin(rowMenu.t.path, 1)
                }
                QQC2.MenuItem {
                    text: win.isPinned(rowMenu.t.path || "") ? win.trad("Unpin from Quick access")
                                                             : win.trad("Pin to Quick access")
                    icon.name: win.isPinned(rowMenu.t.path || "") ? "window-unpin" : "window-pin"
                    visible: rowMenu.hatPfad
                    height: visible ? implicitHeight : 0
                    onTriggered: win.isPinned(rowMenu.t.path) ? backend.unpinPath(rowMenu.t.path)
                                                              : backend.pinPath(rowMenu.t.path, rowMenu.t.label, rowMenu.t.icon)
                }
            }
        }

        ListView {
            id: sideList
            objectName: "sideList"
            anchors.top: heroLine.bottom
            anchors.topMargin: 8
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 8
            anchors.rightMargin: win.dividerW   // Spaltenlinie frei lassen
            clip: true
            model: seitenModell.kennungen
            cacheBuffer: 0   // keine Vorab-Erzeugung außerhalb des Sichtbereichs : beim Beenden bleiben so keine halb erzeugten Zeilen zurück
            spacing: 0   // 32-px-Takt ; die Pillen sind oben und unten 1 px eingerückt (2 px Luft zwischen zwei Pillen)
            QQC2.ScrollBar.vertical: QQC2.ScrollBar {}
            displaced: Transition { NumberAnimation { properties: "y"; duration: win.dauer(160); easing.type: Easing.OutCubic } }
            delegate: Item {
                id: row
                readonly property var r: seitenModell.daten[index] || ({ type: "hint" })
                readonly property bool isHead: r.type === "head"
                readonly property bool isNode: r.type === "node"
                readonly property bool isPinRow: r.type === "pin"
                readonly property bool pinned: (isNode || isPinRow) && win.isPinned(r.path)
                readonly property string selKey: r.selKey || ""
                readonly property bool selected: selKey !== "" && win.sideSelKey === selKey
                readonly property bool zoneActive: win.navZone === "sidebar"   // die Pfeiltasten wirken gerade hier
                width: ListView.view.width
                Accessible.role: isHead ? Accessible.Heading : (r.type === "hint" ? Accessible.StaticText : Accessible.ListItem)
                Accessible.name: r.type === "hint" ? win.trad("Drag folders here to pin them")
                                 : (r.label || "") + (r.size ? ", " + r.size : "") + (r.unmounted === true ? ", " + win.trad("Not mounted") : "")
                Accessible.selected: selected
                // Symbol-Spalte : 28 px vom Rand (8 px Pille + 20 px Innenabstand, Platz für den Aufklapp-Pfeil), je Baumebene 16 px weiter
                readonly property real einzug: 28 + 16 * (isNode ? (r.depth || 0) : 0)
                readonly property bool istLaufwerk: r.drive === true && r.unmounted !== true
                // nicht eingehängt (Doppelklick hängt ein) : Sekundärtext, Symbol blasser ; fehlender Ordner : Tertiärtext
                readonly property bool fehlt: isPinRow && r.exists === false
                readonly property bool gedimmt: fehlt || r.unmounted === true
                height: r.type === "hint" ? 56 : (isHead ? win.zs(38) : (istLaufwerk ? win.zs(48) : win.zs(37)))   // 34 px : Pille 32 px, 2 px Luft dazwischen

                // Hover über die GANZE Zeile : ein HoverHandler hängt nicht davon ab, welches Kind (Beschriftung, Symbol …) unter der
                // Maus liegt ; die Beschriftung fängt Hover-Ereignisse selbst ab, eine MouseArea darunter bekäme sie nicht.
                HoverHandler { id: rowHover }
                Rectangle {   // Auswahl und Hover : Pille 8 px vom Rand, 1 px oben/unten, Radius 6, ohne Rahmen ; weiche Farbanimation
                    id: selPille
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 8
                    anchors.topMargin: 1
                    anchors.bottomMargin: 1
                    radius: win.zs(10)
                    visible: r.type !== "hint"
                    // Ist die Seitenleiste nicht die aktive Zone, bleibt die Auswahl nur als blasse Spur sichtbar
                    readonly property bool stark: row.selected || rowMouse.pressed
                    readonly property real kraft: rowMouse.pressed ? 0.34 : (row.zoneActive ? 0.28 : 0.20)
                    opacity: stark || (rowHover.hovered && !row.isHead) ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: selPille.stark ? Qt.alpha(win.glanzA, selPille.kraft) : win.hoverFill }
                        GradientStop { position: 1; color: selPille.stark ? Qt.alpha(win.glanzA, selPille.kraft * 0.32) : win.hoverFill }
                    }
                    border.width: selPille.stark ? 1 : 0
                    border.color: Qt.alpha(win.glanzA, 0.30)
                }
                Item {   // Auf-/Zuklapper der Baumknoten : links neben dem Symbol
                    visible: row.isNode && (r.expandable === true || r.loading === true)
                    x: row.einzug - 16
                    width: 12
                    height: 12
                    anchors.verticalCenter: parent.verticalCenter
                    Kirigami.Icon {
                        anchors.fill: parent
                        visible: r.expandable === true && r.loading !== true
                        source: r.open ? "arrow-down" : "arrow-right"
                        color: rowHover.hovered ? win.textSecondary : win.textTertiary
                    }
                    QQC2.BusyIndicator {
                        anchors.fill: parent
                        running: row.isNode && r.loading
                        visible: running
                    }
                }
                // Abschnittskopf : « Schnellzugriff », « Dieser PC » klein und zurückgenommen ; Pfeil beim Überfahren (zugeklappt immer)
                RowLayout {
                    visible: row.isHead
                    anchors.fill: parent
                    anchors.leftMargin: 16   // dieselbe Kante wie Kopfbereich und Haarlinie
                    anchors.rightMargin: 16
                    spacing: 4
                    QQC2.Label {   // Abschnitt : 11,5 px DemiBold (als Punktgröße : pixelSize kennt keine halben Pixel)
                        textFormat: Text.PlainText
                        text: r.label || ""
                        font.family: win.uiFont
                        font.pixelSize: win.fs(11)
                        font.weight: Font.DemiBold
                        color: win.textTertiary
                        elide: Text.ElideRight
                        Layout.maximumWidth: parent.width - 60
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Kirigami.Icon {
                        source: r.collapsed ? "arrow-right" : "arrow-down"
                        Layout.preferredWidth: 12
                        Layout.preferredHeight: 12
                        Layout.alignment: Qt.AlignVCenter
                        color: win.textTertiary
                        opacity: (rowHover.hovered || r.collapsed) ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                    }
                    EditPencil {   // nur an der Überschrift der Laufwerksliste ; der Zeilen-Tooltip erklärt ihn
                        visible: r.key === "pc" && opacity > 0
                        shown: rowHover.hovered
                        withTip: false
                        onClicked: renameDialog.open()
                    }
                    Item { Layout.fillWidth: true }
                    QQC2.ToolButton {   // « + » : Ordner per Dialog anheften
                        visible: r.canAdd === true
                        icon.name: "list-add"
                        icon.width: Kirigami.Units.iconSizes.small; icon.height: Kirigami.Units.iconSizes.small
                        implicitWidth: Math.round(24 * win.fontGrow); implicitHeight: implicitWidth
                        opacity: hovered || rowHover.hovered ? 1.0 : 0.0
                        Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                        Rectangle {   // Hover-Pille (der Stil zeichnet das Symbol im eigenen Hintergrund : diesen nicht ersetzen)
                            anchors.fill: parent
                            z: -2
                            radius: win.rControl
                            color: win.pressFill
                            opacity: parent.hovered ? 1 : 0
                            Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                        }
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: 400
                        QQC2.ToolTip.text: win.trad("Pin a folder…")
                        Accessible.name: win.trad("Pin a folder…")
                        onClicked: pinDialog.open()
                    }
                }
                // Eintrag : Symbol 18 px, 8 px bis zum Text (13 px) ; Laufwerke mit 2-px-Balken und Größe rechts
                RowLayout {
                    visible: !row.isHead && r.type !== "hint"
                    anchors.fill: parent
                    anchors.leftMargin: row.einzug
                    anchors.rightMargin: 16   // 8 px Innenabstand zum Pillenrand
                    spacing: 8
                    Item {
                        id: symbol
                        // Ordner : das farbige große Symbol verkleinert ; Laufwerke : das feine kleine
                        readonly property string datei: farbig ? backend.grossesSymbol(r.icon || "folder") : ""
                        readonly property bool farbig: row.isPinRow || (r.depth || 0) > 0
                        Layout.preferredWidth: win.f(24)
                        Layout.preferredHeight: win.f(24)
                        Layout.alignment: Qt.AlignVCenter
                        opacity: row.gedimmt ? 0.5 : 1.0
                        Kirigami.Icon {
                            anchors.centerIn: parent
                            roundToIconSize: false
                            width: symbol.farbig ? (symbol.datei === "" ? 48 : symbol.width) : (symbol.width < 32 ? 22 : symbol.width)   // 22 : die feine Fassung
                            height: width
                            scale: symbol.farbig ? symbol.width / width : 1
                            source: symbol.datei || r.icon || "folder"
                            layer.enabled: symbol.farbig && symbol.datei === "" && win.effekte
                            layer.mipmap: true
                            layer.smooth: true
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                        spacing: win.zs(6)
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            QQC2.Label {
                                id: rowName
                                Layout.fillWidth: true
                                textFormat: Text.PlainText
                                text: r.label || ""
                                font.family: win.uiFont
                                font.pixelSize: win.fs(13)
                                elide: Text.ElideRight
                                color: row.fehlt ? win.textTertiary : (r.unmounted === true ? win.textSecondary : win.textHell)
                            }
                            QQC2.Label {   // Größe : im Ruhezustand ; beim Überfahren machen Auswerfen und Pin ihr Platz
                                visible: r.drive === true && !rowHover.hovered
                                text: r.size || ""
                                font.family: win.uiFont
                                font.pixelSize: win.fs(11)
                                font.features: { "tnum": 1 }
                                color: win.textTertiary
                            }
                        }
                        CapacityBar {
                            visible: row.istLaufwerk
                            Layout.fillWidth: true
                            Layout.preferredHeight: 3
                            anteil: r.frac || 0
                            stufe: win.fuellStufe(r.frac || 0, false)
                        }
                    }
                    Kirigami.Icon {
                        visible: r.removable === true && row.istLaufwerk && rowHover.hovered
                        source: "media-eject"
                        Layout.preferredWidth: 16
                        Layout.preferredHeight: 16
                        Layout.alignment: Qt.AlignVCenter
                        opacity: ejectMouse.containsMouse ? 1.0 : 0.65
                        Accessible.role: Accessible.Button
                        Accessible.name: win.trad("Safely remove")
                        Accessible.onPressAction: backend.ejectDevice(r.device, r.label)
                        MouseArea {
                            id: ejectMouse
                            anchors.fill: parent
                            anchors.margins: -4
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: backend.ejectDevice(r.device, r.label)
                        }
                        QQC2.ToolTip.visible: ejectMouse.containsMouse
                        QQC2.ToolTip.delay: 400
                        QQC2.ToolTip.text: win.trad("Safely remove")
                    }
                    Kirigami.Icon {   // Pin-Symbol : nur beim Überfahren sichtbar (angeheftet behält es seinen Platz) ; Klick schaltet um
                        visible: ((row.isNode && r.unmounted !== true) || row.isPinRow) && (row.pinned || rowHover.hovered)
                        source: (row.pinned !== pinGlyphMouse.containsMouse) ? "window-pin" : "window-unpin"   // zeigt beim Überfahren das Ergebnis des Klicks
                        Layout.preferredWidth: 16
                        Layout.preferredHeight: 16
                        Layout.alignment: Qt.AlignVCenter
                        opacity: pinGlyphMouse.containsMouse ? 1.0 : (rowHover.hovered ? 0.7 : 0)
                        Behavior on opacity { NumberAnimation { duration: win.animMs; easing.type: Easing.OutCubic } }
                        Accessible.role: Accessible.Button
                        Accessible.name: row.pinned ? win.trad("Unpin from Quick access") : win.trad("Pin to Quick access")
                        Accessible.onPressAction: row.pinned ? backend.unpinPath(r.path) : backend.pinPath(r.path, r.label, r.icon)
                        MouseArea {
                            id: pinGlyphMouse
                            anchors.fill: parent
                            anchors.margins: -8   // Klickfläche 32 × 32
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: row.pinned ? backend.unpinPath(r.path) : backend.pinPath(r.path, r.label, r.icon)
                        }
                    }
                }
                QQC2.Label {   // leere Schnellzugriff-Liste : Hinweis
                    anchors.centerIn: parent
                    width: parent.width - 40
                    visible: r.type === "hint"
                    text: win.trad("Drag folders here to pin them")
                    color: win.textTertiary
                    wrapMode: Text.Wrap
                    horizontalAlignment: Text.AlignHCenter
                }
                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    z: -1
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onPressed: {
                        if (row.selKey !== "")
                            win.sideSelKey = row.selKey
                        if (r.driveKey)
                            win.selectedKey = r.driveKey   // der Inspector zeigt das Laufwerk (mit « Einhängen »)
                        win.navZone = "sidebar"
                        keyHandler.forceActiveFocus()
                    }
                    onClicked: function(mouse) {
                        if (row.isHead && mouse.button === Qt.RightButton && r.key === "pc") {
                            nameMenuL.openMenu()
                        } else if (row.isHead) {
                            if (r.key === "quick") win.quickCollapsed = !win.quickCollapsed
                            else win.pcCollapsed = !win.pcCollapsed
                        } else if (mouse.button === Qt.RightButton && (r.path || r.driveKey)) {
                            rowMenuL.openMenu({"t": r})
                        } else if (row.isNode) {
                            win.toggleNode(r.path)   // Klick klappt auf/zu
                        } else if (row.isPinRow) {
                            backend.openFolder(r.path)
                        }
                    }
                    onDoubleClicked: function(mouse) {
                        if (row.isNode && mouse.button === Qt.LeftButton)   // ohne Pfad : erst einhängen, dann öffnen
                            backend.openFolder(r.path || r.driveKey || "")   // Doppelklick öffnet in Dolphin
                    }
                }
                // gekürzter Name (schmale Seitenleiste) : der volle Name vor dem Pfad
                QQC2.ToolTip.visible: rowHover.hovered && (!!r.path || rowName.truncated || (isHead && r.key === "pc"))
                QQC2.ToolTip.delay: 700
                QQC2.ToolTip.text: (isHead && r.key === "pc") ? win.trad("Customize the application name (e.g. This PC, CyberDeck)")
                                 : win.tipPlain((rowName.truncated ? (r.label || "") + (r.path ? "\\n" : "") : "")
                                   + ((isPinRow && r.exists === false) ? win.trad("Folder not found") : (r.path || "")))
            }
        }
    }

    // Inspector : schwebendes Glas-Panel rechts. Ohne Auswahl Systemübersicht mit Live-Telemetrie, sonst Details zum gewählten Element
    Item {
        id: inspector
        objectName: "inspector"
        visible: win.inspAuf > 0
        anchors.right: parent.right
        anchors.rightMargin: win.rightColW - win.inspectorW
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: win.inspectorW
        Kirigami.Theme.colorSet: Kirigami.Theme.View
        Kirigami.Theme.inherit: false
        // Material : eine Luminanzstufe, außen den Fensterecken folgend, links eine 1-px-Haarlinie zur Mitte
        SideMaterial { linkeSeite: false }
        // Kopfleiste : Fensterknöpfe oben rechts ; ziehen verschiebt das Fenster, Doppelklick maximiert
        Item {
            id: inspHead
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: win.inspKopfH
            DragHandler {
                target: null
                acceptedButtons: Qt.LeftButton
                onActiveChanged: if (active) win.startSystemMove()
            }
            TapHandler {
                acceptedButtons: Qt.LeftButton
                onDoubleTapped: win.toggleMax()
            }
            Item {   // Fensterknöpfe mittig im Titelband : auf einer Höhe mit dem Fenstertitel der Mitte
                id: inspWinSlot
                anchors.right: parent.right
                anchors.rightMargin: 16
                y: Math.round((win.inspKnopfH - height) / 2) + 2
                width: winBtnRow.implicitWidth
                height: winBtnRow.implicitHeight
            }
            Item {   // Platz des Inspector-Schalters, links neben den Fensterknöpfen
                id: inspTogSlot
                anchors.right: inspWinSlot.left
                anchors.rightMargin: 12
                anchors.verticalCenter: inspWinSlot.verticalCenter
                width: inspToggle.implicitWidth
                height: inspToggle.implicitHeight
            }
            Item {   // unteres Kopfband : Kopf des Inspectors, mittig (Zeile der kompakten Leiste und des Seitenleisten-Kopfs)
                id: inspKopf
                x: 20 + win.dividerW
                y: win.inspKnopfH
                width: parent.width - 40 - win.dividerW
                height: win.zs(56)
                    RowLayout {   // Logo, Rechnername, Distribution, Update-Status
                        id: inspSys
                        readonly property var si: (backend && backend.sysInfo) ? backend.sysInfo : ({})
                        anchors.fill: parent
                        visible: win.inspectorItem === null
                        spacing: win.zs(14)
                        DistroLogo {
                            groesse: win.zs(48)
                            logo: inspSys.si.logoFile ? ("file://" + inspSys.si.logoFile) : (inspSys.si.logoName || "")
                            Layout.alignment: Qt.AlignVCenter
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            ElideLabel {
                                Layout.fillWidth: true
                                text: inspSys.si.host || ""
                                font.family: win.uiFont
                                font.weight: Font.DemiBold
                                font.pixelSize: win.fs(16)
                                elide: Text.ElideRight
                            }
                            ElideLabel {
                                Layout.fillWidth: true
                                // ohne Seitenleiste vorn Marke und Modell (Issue #6) ; gekürzt : alles im Tooltip (ElideLabel)
                                text: (!win.quickShown && win.pcModel !== "" ? win.pcModel + " · " : "") + (inspSys.si.os || "") + (inspSys.si.osVersion ? " " + inspSys.si.osVersion : "")
                                font: win.inspLabelFont
                                color: win.textSecondary
                                elide: Text.ElideRight
                            }
                        }
                        // Update-Status (checkupdates) : grün « Aktuell » oder bernstein « 3 Updates »
                        StatusBadge {
                            Layout.alignment: Qt.AlignVCenter
                            readonly property var u: (backend && backend.pkgUpdates) ? backend.pkgUpdates : ({})
                            readonly property bool neu: u.state === "updates"
                            text: u.state === "ok" ? win.trad("Up to date")
                                  : (neu ? (u.count === 1 ? win.trad("1 update") : win.trad("{n} updates").replace("{n}", u.count)) : "")
                            tone: neu ? win.sysOrange : win.sysGreen
                        }
                    }
                    // Objektkopf : Symbol, Name , Status
                    RowLayout {
                        anchors.fill: parent
                        visible: win.inspectorItem !== null
                        spacing: win.zs(14)
                        Kirigami.Icon {
                            source: detCol.it !== null ? (detCol.d.icon || "folder") : ""
                            Layout.preferredWidth: win.zs(48)
                            Layout.preferredHeight: win.zs(48)
                            roundToIconSize: false
                            Layout.alignment: Qt.AlignVCenter
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            spacing: 2
                            QQC2.Label {
                                objectName: "inspName"
                                Layout.fillWidth: true
                                text: detCol.d.label || ""
                                textFormat: Text.PlainText
                                font.family: win.uiFont
                                font.weight: Font.DemiBold
                                font.pixelSize: win.fs(16)
                                                                                                elide: Text.ElideRight
                                HoverHandler { id: detTitleHover }
                                QQC2.ToolTip.visible: detTitleHover.hovered && truncated
                                QQC2.ToolTip.delay: 400
                                QQC2.ToolTip.text: win.tipPlain(text)
                            }
                            ElideLabel {
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: win.inspStatus(detCol.it)
                                font: win.inspLabelFont
                                color: win.textSecondary
                                elide: Text.ElideRight
                            }
                        }
                    }
            }
            SanfteLinie {   // unter dem Kopf : bündig mit der Seitenleiste und (kompakt) der Linie unter der Symbolleiste
                objectName: "inspHeadLine"
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.leftMargin: win.dividerW   // die senkrechte Spaltenlinie nicht doppelt decken
                y: win.inspKopfH - win.dividerW
                height: win.dividerW
            }
        }
        // Inhalt : eine ruhige Spalte mit 16 px Rand, Abschnitte durch 1-px-Haarlinien getrennt (keine Kacheln)
        QQC2.ScrollView {
            id: inspScroll
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: inspHead.bottom
            anchors.bottom: parent.bottom
            anchors.leftMargin: win.dividerW
            anchors.topMargin: win.zs(10)
            anchors.bottomMargin: 12
            contentWidth: availableWidth
            clip: true
            ColumnLayout {
                x: 20   // der Rand liegt im Inhalt : die Schatten der Karten werden nicht abgeschnitten
                width: inspScroll.availableWidth - 40
                spacing: 0
                readonly property var it: win.inspectorItem

                // ---- Modus A : Systemübersicht (nichts gewählt)
                ColumnLayout {
                    visible: parent.it === null
                    Layout.fillWidth: true
                    spacing: 0
                    Accessible.role: Accessible.StaticText
                    Accessible.name: win.trad("System overview")
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Repeater {
                            model: sysModell.kennungen
                            delegate: KvRow {
                                readonly property var zeile: sysModell.daten[index] || ({ k: "", v: "" })
                                k: zeile.k
                                v: zeile.v
                                zeilen: 2
                            }
                        }
                    }
                    InspTitel { text: win.trad("Activity"); Layout.topMargin: win.zs(18); Layout.bottomMargin: win.zs(10) }
                    ColumnLayout {
                        id: liveCol
                        Layout.fillWidth: true
                        spacing: win.zs(10)
                        Layout.bottomMargin: win.zs(16)
                        Repeater {
                            model: liveCol.visible ? 4 : 0
                            delegate: LiveRow { idx: index }
                        }
                    }
                }

                // ---- Modus B : Details zum gewählten Element
                ColumnLayout {
                    id: detCol
                    visible: parent.it !== null
                    Layout.fillWidth: true
                    spacing: 0
                    readonly property var it: parent.it
                    readonly property var d: it !== null ? it.d : ({})
                    readonly property bool speicher: it !== null && (it.kind === "disk" || it.kind === "net")
                                                     && d.isUnmounted !== true && d.total > 0
                    readonly property var aktionen: win.inspActions(it)
                    // Aktionen : die erste mit Text, die weiteren als Symbolknöpfe
                    Flow {
                        visible: detCol.aktionen.length > 0
                        Layout.fillWidth: true
                        Layout.topMargin: 12
                        spacing: 8
                        Repeater {
                            model: detCol.aktionen
                            onItemAdded: Qt.callLater(win.inspFokusPruefen)
                            onItemRemoved: Qt.callLater(win.inspFokusPruefen)
                            delegate: QQC2.Button {
                                id: aktKnopf
                                required property var modelData
                                required property int index
                                readonly property bool nurSymbol: index > 0
                                readonly property bool inspStop: true
                                Keys.onTabPressed: win.inspMove(aktKnopf, 1)
                                Keys.onBacktabPressed: win.inspMove(aktKnopf, -1)
                                Keys.onEscapePressed: win.inspVerlassen()
                                Keys.onReturnPressed: clicked()
                                Keys.onEnterPressed: clicked()
                                objectName: "inspAction_" + modelData.a
                                text: modelData.t
                                icon.name: modelData.i
                                display: nurSymbol ? QQC2.AbstractButton.IconOnly : QQC2.AbstractButton.TextBesideIcon
                                height: win.zs(34)
                                font.family: win.uiFont
                                font.pixelSize: win.fs(12)
                                icon.width: win.zs(17)
                                icon.height: win.zs(17)
                                width: nurSymbol ? height : implicitWidth
                                focusPolicy: Qt.NoFocus   // Mausklick nimmt den Fokus nicht ; per Tab erreichbar über win.inspStops
                                FocusRing { shown: aktKnopf.visualFocus; innerRadius: win.rControl }
                                onClicked: win.inspRun(modelData.a, win.inspectorItem)
                                Accessible.name: modelData.t
                                QQC2.ToolTip.visible: nurSymbol && (hovered || visualFocus)
                                QQC2.ToolTip.delay: 400
                                QQC2.ToolTip.text: modelData.t
                            }
                        }
                    }
                    // Speicher
                    SpeicherBlock {
                        objectName: "inspSpeicher"
                        px: win.fs(13)
                        pxWert: win.fs(12.5)
                        visible: detCol.speicher
                        Layout.fillWidth: true
                        Layout.topMargin: 20
                        anteil: detCol.speicher ? detCol.d.used / detCol.d.total : 0
                        stufe: detCol.speicher && detCol.d.available !== false ? win.fuellStufe(anteil, detCol.d.isOptical === true) : 0
                        text: detCol.d.freeText || ""
                        frei: detCol.speicher ? win.taille(detCol.d.free) : ""
                    }
                    // Aktivität : Temperatur, Lesen und Schreiben
                    ColumnLayout {
                        id: aktivitaet
                        readonly property string temp: win.inspTemp(detCol.it)
                        readonly property var io: (detCol.it !== null && detCol.it.kind === "disk") ? win.ioNow[detCol.d.device] : undefined
                        readonly property bool hatIo: io !== undefined
                        visible: temp !== "" || hatIo
                        Layout.fillWidth: true
                        Layout.topMargin: 20
                        spacing: 0
                        InspTitel { text: win.trad("Activity"); Layout.bottomMargin: 8 }
                        KvRow { visible: aktivitaet.temp !== ""; labelW: win.inspLabelLaufwerkW; k: win.trad("Temperature"); v: aktivitaet.temp }
                        IoLine {
                            visible: aktivitaet.hatIo
                            Layout.fillWidth: true
                            Layout.topMargin: 4
                            gestapelt: true
                            daten: aktivitaet.io
                        }
                    }
                    // Tintenstände (Drucker)
                    ColumnLayout {
                        id: inkCard
                        readonly property var inks: (detCol.it !== null && detCol.it.kind === "printer") ? (detCol.it.d.inks || []) : []
                        visible: inks.length > 0
                        Layout.fillWidth: true
                        Layout.topMargin: 20
                        spacing: 8
                        InspTitel { text: win.trad("Ink levels") }
                        Repeater {
                            model: inkCard.inks
                            delegate: RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Accessible.role: Accessible.StaticText
                                Accessible.name: modelData.name + " " + modelData.level + " %"
                                QQC2.Label {
                                    textFormat: Text.PlainText
                                    text: modelData.name
                                    font: win.inspLabelFont
                                    color: win.textSecondary
                                    Layout.preferredWidth: win.inspLabelW
                                    Layout.maximumWidth: win.inspLabelW
                                    elide: Text.ElideRight
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 4
                                    Layout.alignment: Qt.AlignVCenter
                                    radius: 2
                                    color: Qt.alpha(Kirigami.Theme.textColor, 0.10)
                                    Rectangle {
                                        width: Math.max(height, parent.width * modelData.level / 100)
                                        height: parent.height
                                        radius: 2
                                        visible: modelData.level > 0
                                        color: Qt.colorEqual(modelData.color, "#000000")
                                               ? Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g, Kirigami.Theme.textColor.b, 0.85)
                                               : modelData.color
                                    }
                                }
                                QQC2.Label {
                                    text: modelData.level + " %"
                                    font: win.inspFont
                                    color: modelData.low === true ? win.sysRed : Kirigami.Theme.textColor
                                    horizontalAlignment: Text.AlignRight
                                    Layout.preferredWidth: Math.round(40 * win.fontGrow)
                                }
                            }
                        }
                    }
                    // Details (ohne eigenen Titel : die Kopfzeile heißt schon so)
                    Hairline { visible: kvRep.count > 0; Layout.topMargin: 20 }
                    ColumnLayout {
                        visible: kvRep.count > 0
                        Layout.fillWidth: true
                        Layout.topMargin: 12
                        spacing: 0
                        Repeater {
                            id: kvRep
                            model: detModell.kennungen
                            delegate: KvRow {
                                readonly property var zeile: detModell.daten[index] || ({ k: "", v: "" })
                                labelW: win.inspLabelLaufwerkW
                                k: zeile.k
                                v: zeile.v
                                zeilen: zeile.m === false ? 2 : 1   // Sätze (Zustand, Status) brechen um
                            }
                        }
                    }
                    // SMART-Zustand (udisks2, ohne Passwort ; USB-Gehäuse : smartctl) : das Wichtige sofort, der Rest aufklappbar
                    ColumnLayout {
                        id: smartCard
                        readonly property var it: detCol.it
                        readonly property string dev: (it !== null && it.kind === "disk" && win.smartGeeignet(it.d)) ? it.d.device : ""
                        readonly property var info: win.smartFuer(dev)
                        readonly property var rows: win.smartRows(info)
                        readonly property var oben: rows.filter(function(r) { return r.haupt === true })
                        readonly property var rest: rows.filter(function(r) { return r.haupt !== true })
                        visible: dev !== ""
                        Layout.fillWidth: true
                        Layout.topMargin: 20
                        spacing: 8
                        Hairline {}
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.topMargin: 4
                            spacing: 8
                            Accessible.role: Accessible.StaticText
                            Accessible.name: win.trad("SMART health") + (win.smartZustand(smartCard.info) !== "" ? ": " + win.smartZustand(smartCard.info) : "")
                            InspTitel {
                                text: win.trad("SMART health")
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignVCenter
                            }
                            StatusBadge {
                                text: win.smartZustand(smartCard.info)
                                tone: win.smartFarbe(smartCard.info)
                                Layout.alignment: Qt.AlignVCenter
                            }
                        }
                        QQC2.Label {   // noch keine Antwort
                            visible: smartCard.info === undefined
                            text: win.trad("Reading SMART data\u2026")
                            font: win.inspLabelFont
                            color: win.textSecondary
                        }
                        QQC2.Label {   // udisks2 hat keine Daten (USB-Gehäuse u. a.)
                            visible: smartCard.info !== undefined && smartCard.info.none === true
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: win.trad("This drive needs smartctl with the administrator password (e.g. a disk in a USB enclosure).")
                            font: win.inspLabelFont
                            color: win.textSecondary
                        }
                        QQC2.Button {   // einmal pkexec ; derselbe Lauf füllt auch den Bericht unter « Eigenschaften » (60 s gemerkt)
                            visible: smartCard.info !== undefined && smartCard.info.none === true
                            id: smartLesen
                            objectName: "smartLesen"
                            readonly property bool inspStop: true
                            focusPolicy: Qt.NoFocus
                            text: win.trad("Read SMART\u2026")
                            icon.name: "security-high"
                            Keys.onTabPressed: win.inspMove(smartLesen, 1)
                            Keys.onBacktabPressed: win.inspMove(smartLesen, -1)
                            Keys.onEscapePressed: win.inspVerlassen()
                            Keys.onReturnPressed: clicked()
                            Keys.onEnterPressed: clicked()
                            onVisibleChanged: if (!visible) Qt.callLater(win.inspFokusPruefen)
                            FocusRing { shown: smartLesen.visualFocus; innerRadius: win.rControl }
                            onClicked: backend.readSmartUsb(smartCard.dev)
                        }
                        QQC2.Label {   // Quelle der Werte, wenn sie aus einem smartctl-Bericht stammen (USB-Bridge)
                            visible: smartCard.info !== undefined && smartCard.info.source === "smartctl"
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: win.trad("Read with smartctl at {time}").replace("{time}", (smartCard.info && smartCard.info.stand) || "")
                            font: win.inspLabelFont
                            color: win.textTertiary
                        }
                        ColumnLayout {
                            visible: smartCard.oben.length > 0
                            Layout.fillWidth: true
                            spacing: 0
                            Repeater {
                                model: smartCard.oben
                                delegate: KvRow { labelW: win.inspLabelLaufwerkW; k: modelData.k; v: modelData.v; zeilen: modelData.m === false ? 2 : 1 }
                            }
                        }
                        RowLayout {   // Aufklapper « Details »
                            id: smartMore
                            objectName: "smartMore"
                            readonly property bool inspStop: true
                            Keys.onTabPressed: win.inspMove(smartMore, 1)
                            Keys.onBacktabPressed: win.inspMove(smartMore, -1)
                            Keys.onEscapePressed: win.inspVerlassen()
                            Keys.onReturnPressed: win.smartOffen = !win.smartOffen
                            Keys.onEnterPressed: win.smartOffen = !win.smartOffen
                            Keys.onSpacePressed: win.smartOffen = !win.smartOffen
                            visible: smartCard.rest.length > 0
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.round(24 * win.fontGrow)
                            spacing: 8
                            Accessible.role: Accessible.Button
                            Accessible.name: win.trad("Details")
                            Accessible.onPressAction: win.smartOffen = !win.smartOffen
                            Kirigami.Icon {
                                source: win.smartOffen ? "arrow-down" : "arrow-right"
                                Layout.preferredWidth: 12
                                Layout.preferredHeight: 12
                                Layout.alignment: Qt.AlignVCenter
                                color: smartMoreHover.hovered ? Kirigami.Theme.textColor : win.textSecondary
                            }
                            QQC2.Label {
                                text: win.trad("Details")
                                Layout.fillWidth: true
                                font: win.inspLabelFont
                                FocusRing { shown: smartMore.activeFocus; innerRadius: win.rSmall }
                                color: smartMoreHover.hovered || smartMore.activeFocus ? Kirigami.Theme.textColor : win.textSecondary
                            }
                            HoverHandler { id: smartMoreHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: win.smartOffen = !win.smartOffen }
                        }
                        ColumnLayout {
                            visible: win.smartOffen && smartCard.rest.length > 0
                            Layout.fillWidth: true
                            spacing: 0
                            Repeater {
                                model: smartCard.rest
                                delegate: KvRow { labelW: win.inspLabelLaufwerkW; k: modelData.k; v: modelData.v; zeilen: modelData.m === false ? 2 : 1 }
                            }
                        }
                    }
                }
            }
        }
    }
    PaneSplitter {   // rechte Kante der Seitenleiste
        objectName: "sideSplitter"
        links: true
        visible: win.sideAuf === 1
        x: sidebar.width - win.dividerW
        breite: win.sideWidth
        grip: Math.round(8 * win.fontGrow)
        linie: win.dividerW
        akzent: Kirigami.Theme.highlightColor
        dauer: win.animMs
        Accessible.name: win.trad("Resize the sidebar")
        onZiehen: (neu) => { win.sideDragW = Math.max(0, neu) }   // nie negativ : -1 heißt « ziehe nicht »
        onFertig: win.paneSave(true, false)
        onZuruecksetzen: win.paneSave(true, true)
    }
    PaneSplitter {   // linke Kante des Inspectors
        objectName: "inspSplitter"
        links: false
        visible: win.inspAuf === 1
        x: inspector.x
        breite: win.inspectorW
        grip: Math.round(8 * win.fontGrow)
        linie: win.dividerW
        akzent: Kirigami.Theme.highlightColor
        dauer: win.animMs
        Accessible.name: win.trad("Resize the inspector")
        onZiehen: (neu) => { win.inspDragW = Math.max(0, neu) }
        onFertig: win.paneSave(false, false)
        onZuruecksetzen: win.paneSave(false, true)
    }

    // Fensterknöpfe : sitzen oben rechts im Inspector, ohne Inspector rechts in der Titelleiste der Mittelspalte
    // Reihenfolge wie in KWin eingestellt (winButtonOrder) ; mit dem Systemrahmen zeichnet KWin die Knöpfe, dann gibt es diese nicht
    QQC2.ToolButton {   // Inspector ein-/ausblenden (Strg+I), nur bei breiten Fenstern ; mit Systemrahmen : barInspToggle
        id: inspToggle
        objectName: "inspToggle"
        parent: win.inspectorShown ? inspTogSlot : titleTogSlot
        anchors.centerIn: parent
        visible: win.wideLayout && !win.sysDeko
        icon.name: win.inspectorWanted ? "sidebar-collapse-right" : "sidebar-expand-right"
        flat: true
        focusPolicy: Qt.NoFocus   // Mausklick nimmt den Fokus nicht ; per Tab erreichbar über win.ribbonStops
        onClicked: win.inspectorWanted = !win.inspectorWanted
        Keys.onTabPressed: win.ribbonMove(inspToggle, 1)
        Keys.onBacktabPressed: win.ribbonMove(inspToggle, -1)
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        Keys.onEscapePressed: win.leaveWinButtons(true)
        Accessible.name: win.trad("Toggle inspector")
        QQC2.ToolTip.visible: hovered || visualFocus
        QQC2.ToolTip.delay: 400
        QQC2.ToolTip.text: win.trad("Toggle inspector") + " (" + win.trad("Ctrl+I") + ")"
    }
    RowLayout {
        id: winBtnRow
        objectName: "winBtnRow"
        visible: !win.sysDeko
        parent: win.inspectorShown ? inspWinSlot : titleWinSlot
        anchors.right: parent ? parent.right : undefined
        anchors.verticalCenter: parent ? parent.verticalCenter : undefined
        spacing: backend.windowButtons === "plasma" ? Kirigami.Units.smallSpacing : Kirigami.Units.largeSpacing
        Repeater {
            id: winBtnRep
            model: winButtonOrder
            delegate: WinBtn {
                required property string modelData
                required property int index
                objectName: "winBtn_" + modelData
                plasma: backend.windowButtons === "plasma"
                tone: modelData === "min" ? "#febc2e" : (modelData === "max" ? "#28c840" : "#ff5f57")
                glyph: modelData === "max" ? (win.visibility === 4 ? "restore" : "max") : modelData
                nextBtn: winBtnRep.count > index + 1 ? winBtnRep.itemAt(index + 1) : null
                prevBtn: index > 0 && winBtnRep.count > index - 1 ? winBtnRep.itemAt(index - 1) : null
                onClicked: {
                    if (modelData === "min")
                        win.showMinimized()
                    else if (modelData === "max")
                        win.toggleMax()
                    else
                        win.close()
                }
            }
        }
    }

    // Rand und Größen-Griffe : ohne KWin-Rahmen zieht der Compositor die Größe über diese Streifen
    Item {
        anchors.fill: parent
        z: 100000
        Rectangle {   // feine Kante, damit das durchscheinende Fenster auf hellem Grund nicht ausfranst
            anchors.fill: parent
            visible: win.framed
            radius: win.cornerR
            color: "transparent"
            border.width: 1
            border.color: Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g, Kirigami.Theme.textColor.b, 0.22)
        }
        Item {
            anchors.fill: parent
            visible: win.framed
            EdgeGrip { edges: Qt.TopEdge; cursorShape: Qt.SizeVerCursor; anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; anchors.leftMargin: 12; anchors.rightMargin: 12; height: 5 }
            EdgeGrip { edges: Qt.BottomEdge; cursorShape: Qt.SizeVerCursor; anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right; anchors.leftMargin: 12; anchors.rightMargin: 12; height: 5 }
            EdgeGrip { edges: Qt.LeftEdge; cursorShape: Qt.SizeHorCursor; anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.topMargin: 12; anchors.bottomMargin: 12; width: 5 }
            EdgeGrip { edges: Qt.RightEdge; cursorShape: Qt.SizeHorCursor; anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.topMargin: 12; anchors.bottomMargin: 12; width: 5 }
            EdgeGrip { edges: Qt.TopEdge | Qt.LeftEdge; cursorShape: Qt.SizeFDiagCursor; anchors.top: parent.top; anchors.left: parent.left; width: 12; height: 12 }
            EdgeGrip { edges: Qt.TopEdge | Qt.RightEdge; cursorShape: Qt.SizeBDiagCursor; anchors.top: parent.top; anchors.right: parent.right; width: 12; height: 12 }
            EdgeGrip { edges: Qt.BottomEdge | Qt.LeftEdge; cursorShape: Qt.SizeBDiagCursor; anchors.bottom: parent.bottom; anchors.left: parent.left; width: 12; height: 12 }
            EdgeGrip { edges: Qt.BottomEdge | Qt.RightEdge; cursorShape: Qt.SizeFDiagCursor; anchors.bottom: parent.bottom; anchors.right: parent.right; width: 12; height: 12 }
        }
    }
}
"""


APP_VERSION = '3.3.0'
APP_WEBSITE = "https://www.elbecode.dev"
APP_MAIL = "hallo@elbecode.dev"
APP_REPOSITORY = "https://github.com/elbecode-dev/DriveDeck"
APP_KAFFEE = "https://buymeacoffee.com/elbecode"


def app_icon_pfad():
    """Das DriveDeck-Symbol : installiert, sonst aus dem Projektordner, zuletzt ein eigenes app-icon.png des Benutzers.
    Das SVG kommt zuerst : im Fensterkopf wird es in der angezeigten Größe gezeichnet und bleibt scharf."""
    for p in (os.path.join(DATA_DIR, "drivedeck.svg"),
              os.path.join(DATA_DIR, "drivedeck.png"),
              os.path.join(SCRIPT_DIR, "assets", "hicolor", "scalable", "apps", "drivedeck.svg"),
              os.path.join(SCRIPT_DIR, "assets", "hicolor", "256x256", "apps", "drivedeck.png"),
              os.path.join(ICON_CACHE_DIR, "app-icon.png")):
        if os.path.isfile(p):
            return p
    return ""


def blur_setup():
    """KWin-Blur hinter dem Fenster : KWindowEffects (KF6WindowSystem) hat keine PyQt-Anbindung, die zwei exportierten C++-Funktionen
    werden daher über ctypes aufgerufen. Gibt eine Funktion enable(fenster) zurück, oder None, wenn Blur hier nicht möglich ist
    (Bibliothek fehlt) : dann bleibt das Fenster einfach deckend. Ob der Compositor Blur anbietet, prüft verfuegbar() erst später :
    unter Wayland meldet KWin seine Fähigkeiten erst, wenn die Ereignisschleife läuft."""
    if os.environ.get("DRIVEDECK_NOBLUR"):
        return None
    try:
        import ctypes
        from PyQt6 import sip
        from PyQt6.QtGui import QPainterPath, QRegion
        from PyQt6.QtCore import QRectF
        lib = ctypes.CDLL("libKF6WindowSystem.so.6")
        verfuegbar = lib["_ZN14KWindowEffects17isEffectAvailableENS_6EffectE"]
        verfuegbar.argtypes = [ctypes.c_int]
        verfuegbar.restype = ctypes.c_bool
        blur = lib["_ZN14KWindowEffects16enableBlurBehindEP7QWindowbRK7QRegion"]
        blur.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_void_p]
        blur.restype = None
    except (OSError, AttributeError, ImportError):
        return None

    def enable(fenster):
        try:
            r = float(fenster.property("cornerR") or 0)   # derselbe Eckenradius wie in der Oberfläche (0 = maximiert)
            if r > 0:   # gerundetes Rechteck als Region, ab der obersten Pixelzeile
                pfad = QPainterPath()
                pfad.addRoundedRect(QRectF(0, 0, fenster.width(), fenster.height()), r, r)
                region = QRegion(pfad.toFillPolygon().toPolygon())
            else:
                region = QRegion()   # leer = das ganze Fenster
            blur(sip.unwrapinstance(fenster), True, sip.unwrapinstance(region))
        except Exception as e:   # nie wegen eines Effekts abstürzen
            print("[drivedeck] blur not available:", e)
    return (lambda: bool(verfuegbar(7))), enable   # 7 = KWindowEffects::BlurBehind


class GlassFx(QObject):
    """Meldet der Oberfläche, ob der Blur steht : erst dann werden Titelbalken, Ribbon und Inhalt durchscheinend."""
    activeChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._aktiv = False

    @pyqtProperty(bool, notify=activeChanged)
    def active(self):
        return self._aktiv

    def setActive(self, wert):
        if wert != self._aktiv:
            self._aktiv = wert
            self.activeChanged.emit()


def _in_zwischenablage(text):
    """Text in die Zwischenablage ; ohne Zwischenablage (kein Display) geschieht nichts."""
    ablage = QApplication.clipboard()
    if ablage is not None:
        ablage.setText(text)


def lizenztext():
    """Die mitgelieferten Lizenztexte zum Lesen : harte Zeilenumbrüche innerhalb eines Absatzes entfallen."""
    texte = []
    for name in (os.path.join("icons", "LICENSE-Fluent-UI-System-Icons.txt"), "COPYING"):
        for ordner in (SCRIPT_DIR, DATA_DIR):
            text = _lire_texte(os.path.join(ordner, name))
            if text:
                titel = "Fluent UI System Icons\n\n" if name != "COPYING" else ""
                texte.append(titel + "\n\n".join(" ".join(z.strip() for z in absatz.splitlines()) for absatz in re.split(r"\n\s*\n", text.strip())))
                break
    return "\n\n\n".join(texte)


def about_info():
    """Informations affichées par « À propos de DriveDeck »."""
    from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
    icone = app_icon_pfad()
    gpl = tr("GPL-3.0 or later")
    lizenzen = [("DriveDeck " + APP_VERSION, "© 2026 Christian (elbecode-dev)", gpl),
                ("Fenestra “This PC” 1.1", "© 2026 naykkalak", gpl),
                ("Fluent UI System Icons", "© 2020 Microsoft Corporation", "MIT"),
                ("Qt " + QT_VERSION_STR, "The Qt Company", "LGPL-3.0"),
                ("PyQt6 " + PYQT_VERSION_STR, "Riverbank Computing", "GPL-3.0"),
                ("Kirigami, qqc2-desktop-style", "KDE", "LGPL"),
                ("Python %d.%d.%d" % sys.version_info[:3], "Python Software Foundation", "PSF-2.0")]
    if HAS_NUMPY:
        lizenzen.append(("NumPy", "NumPy Developers", "BSD-3-Clause"))
    return {"version": APP_VERSION, "website": APP_WEBSITE, "mail": APP_MAIL, "repository": APP_REPOSITORY, "coffee": APP_KAFFEE,
            "licenses": [{"name": n, "by": von, "license": lizenz} for n, von, lizenz in lizenzen],
            "icon": ("file://" + icone) if icone else ""}


def live_icons():
    """Symbole der vier Telemetrie-Chips im Ribbon (im GUI-Thread aufgelöst : QIcon-Abfragen gehören nicht in Threads)."""
    return {"cpu": disk_icon(["cpu", "computer"]),
            "ram": disk_icon(["memory", "drive-harddisk", "computer"]),
            "disk": disk_icon(["drive-harddisk-root", "drive-harddisk"]),
            "net": disk_icon(["network-wired", "network-workgroup"])}


def bar_icons_ruban():
    """Icônes de la barre de commandes : jeu coloré windows-modern, sinon icône du thème."""
    svg = '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">\n<path d="M12 4.5C16.1421 4.5 19.5 7.85786 19.5 12C19.5 16.1421 16.1421 19.5 12 19.5C7.85786 19.5 4.5 16.1421 4.5 12C4.5 11.6236 4.52772 11.2538 4.58123 10.8923C4.64845 10.4382 4.31609 10 3.85708 10C3.48623 10 3.161 10.2562 3.10471 10.6228C3.03576 11.0718 3 11.5317 3 12C3 16.9706 7.02944 21 12 21C16.9706 21 21 16.9706 21 12C21 7.02944 16.9706 3 12 3C9.69494 3 7.59227 3.86656 6 5.29168V4.25C6 3.83579 5.66421 3.5 5.25 3.5C4.83579 3.5 4.5 3.83579 4.5 4.25V7.25C4.5 7.66421 4.83579 8 5.25 8H8.25C8.66421 8 9 7.66421 9 7.25C9 6.83579 8.66421 6.5 8.25 6.5H6.90093C8.23907 5.25883 10.0309 4.5 12 4.5Z" fill="#1e88e5"/>\n</svg>\n'
    actualiser = ""
    chemin = os.path.join(CACHE_DIR, "actualiser.svg")
    try:
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        if not os.path.isfile(chemin) or _lire_texte(chemin) != svg:
            with open(chemin, "w", encoding="utf-8") as f:
                f.write(svg)
        actualiser = "file://" + chemin
    except OSError:
        pass
    voulus = (("props", "mimetypes/text-x-generic", "text-x-generic"),
              ("open", "places/folder-open", "folder-open"),
              ("add", "places/folder-network-open", "folder-network"),
              ("settings", "apps/preferences-system", "preferences-system"),
              ("info", "devices/computer", "computer"),
              ("about", "apps/help-about", "help-about"))
    res = {"refresh": actualiser or "view-refresh"}
    for cle, sous, repli in voulus:
        res[cle] = repli
        for base in (os.path.expanduser("~/.local/share/icons/windows-modern"),
                     "/usr/share/icons/windows-modern"):
            p = os.path.join(base, sous + ".svg")
            if os.path.isfile(p):
                res[cle] = "file://" + p
                break
    # Einstellungen von DriveDeck (Issue #5) : eigene Schieberegler im Verlauf Violett-Cyan, passend zu den farbigen Nachbarn
    regler = ('<svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">\n'
              '<defs><linearGradient id="v" x1="4" y1="28" x2="28" y2="4" gradientUnits="userSpaceOnUse">'
              '<stop stop-color="#9955ff"/><stop offset="1" stop-color="#00ccff"/></linearGradient></defs>\n'
              '<g stroke="url(#v)" stroke-width="2.6" stroke-linecap="round">'
              '<path d="M4 8H15.2M22.8 8H28M4 16H7.2M14.8 16H28M4 24H17.2M24.8 24H28"/>'
              '<circle cx="19" cy="8" r="3.6"/><circle cx="11" cy="16" r="3.6"/><circle cx="21" cy="24" r="3.6"/></g>\n</svg>\n')
    res["configure"] = "run-build-configure" if symbol_vorhanden("run-build-configure") else "configure"
    chemin = os.path.join(CACHE_DIR, "einstellungen.svg")
    try:
        if not os.path.isfile(chemin) or _lire_texte(chemin) != regler:
            with open(chemin, "w", encoding="utf-8") as f:
                f.write(regler)
        res["configure"] = "file://" + chemin
    except OSError:
        pass
    return res


def bar_icons_mono():
    """Einfarbige Symbole der Befehlsleiste (Einstellung « Einfarbige Symbole ») : die -symbolic-Variante des Themas, in QML
    als Maske in der Textfarbe gezeichnet ; fehlt sie, wird das normale Symbol zur Maske. Im GUI-Thread aufzurufen."""
    wahl = {"props": ("document-properties-symbolic", "document-properties"),
            "open": ("folder-open-symbolic", "document-open-symbolic", "document-open"),
            "refresh": ("view-refresh-symbolic", "view-refresh"),
            "add": ("folder-network-symbolic", "network-connect-symbolic", "folder-network"),
            "drive-harddisk": ("drive-harddisk-symbolic", "drive-harddisk"),
            "filelight": ("office-chart-pie-symbolic", "disk-quota-symbolic", "filelight"),
            "utilities-system-monitor": ("office-chart-line-symbolic", "speedometer-symbolic", "utilities-system-monitor"),
            "utilities-terminal": ("utilities-terminal-symbolic", "utilities-terminal"),
            "info": ("computer-symbolic", "computer"),
            "settings": ("preferences-system-symbolic", "configure-symbolic", "preferences-system"),
            "configure": ("run-build-configure-symbolic", "run-build-configure", "configure"),
            "about": ("help-about-symbolic", "help-about"),
            "user-trash": ("user-trash-symbolic", "user-trash"),
            "user-trash-full": ("user-trash-full-symbolic", "user-trash-symbolic", "user-trash-full")}
    res = {k: next((n for n in namen if symbol_vorhanden(n)), namen[-1]) for k, namen in wahl.items()}
    # « Info » : manche Themen liefern hier ein farbiges Symbol mit gefülltem Grund, als Maske bliebe nur eine Scheibe. Deshalb eigen
    svg = ('<svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">\n'
           '<circle cx="16" cy="16" r="11.5" stroke="#fff" stroke-width="2.2"/>'
           '<path d="M16 15V22" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/><circle cx="16" cy="10.4" r="1.7" fill="#fff"/>\n</svg>\n')
    chemin = os.path.join(CACHE_DIR, "info-mono.svg")
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        if not os.path.isfile(chemin) or _lire_texte(chemin) != svg:
            with open(chemin, "w", encoding="utf-8") as f:
                f.write(svg)
        res["about"] = "file://" + chemin
    except OSError:
        pass
    return res


WIN_CONFIG = os.path.join(CONFIG_DIR, "fenetre.json")   # fenetreMemo


def load_window_state():
    """Dernière taille de la fenêtre : {"w", "h", "max"}. Valeurs à 0 si inconnues ou invalides."""
    etat = {"w": 0, "h": 0, "max": False}
    try:
        with open(WIN_CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        w, h = int(data.get("w", 0)), int(data.get("h", 0))
        schirm = QApplication.primaryScreen()
        if schirm is None:   # kein Bildschirm erreichbar : gespeicherte Größe nicht beurteilen
            return etat
        geo = schirm.availableGeometry()
        if 640 <= w <= max(640, geo.width()) and 460 <= h <= max(460, geo.height()):
            etat["w"], etat["h"] = w, h
        etat["max"] = bool(data.get("max", False))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return etat


def instance_existante(nom):
    """True si DriveDeck läuft schon (der Aufruf holt dessen Fenster nach vorn)."""
    if QLocalSocket is None:
        return False
    sock = QLocalSocket()
    sock.connectToServer(nom)
    if sock.waitForConnected(300):
        sock.write(("raise %s\n" % os.environ.get("XDG_ACTIVATION_TOKEN", "")).encode("utf-8", "replace"))
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.waitForReadyRead(500)
        antwort = bytes(sock.readAll()).strip()
        sock.disconnectFromServer()
        return antwort != b"old"   # « old » : ein verstecktes, inzwischen aktualisiertes DriveDeck macht Platz
    return False


def schriften_aufloesen():
    """(UI-Schrift, Mono-Schrift) : « Inter » und « JetBrains Mono » (beide OFL), wenn installiert ; sonst leer, dann gilt die
    Systemschrift (QML : Kirigami.Theme.defaultFont bzw. « monospace »). Es wird nichts gebündelt."""
    familien = set(QFontDatabase.families())
    return ("Inter" if "Inter" in familien else ""), ("JetBrains Mono" if "JetBrains Mono" in familien else "")


def programm_stand():
    """Datum und Größe von DriveDeck, PyQt6 und Qt : ändert sich etwas davon, ist ein versteckt laufendes DriveDeck veraltet."""
    from PyQt6 import QtCore
    stand = []
    for pfad in (os.path.abspath(__file__), QtCore.__file__,
                 os.path.join(QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.LibrariesPath), "libQt6Core.so.6")):
        try:
            st = os.stat(pfad)
            stand.append((st.st_mtime_ns, st.st_size))
        except OSError:
            stand.append(None)
    return stand


def instanz_befehl(zeile, versteckt, veraltet):
    """Antwort auf eine Zeile am lokalen Socket : (Antwort, Aktion). « raise <Token> » holt das Fenster ; ist es versteckt und das
    Programm inzwischen aktualisiert, macht es der neuen Fassung Platz (« old »). « quit » beendet nur ein verstecktes DriveDeck."""
    wort, _, rest = zeile.strip().partition(" ")
    if wort == "quit":
        return ("old", "quit") if versteckt else ("ok", "")
    if versteckt and veraltet():
        return "old", "quit"
    return "ok", "raise " + rest.strip()


def serveur_instance(nom, backend, versteckt=lambda: False, beenden=lambda: None):
    """Lokaler Server : jeder weitere Start (auch assets/start.py, noch ohne Qt) meldet sich hier und beendet sich dann."""
    stand = programm_stand()
    if QLocalServer is None:
        return None
    QLocalServer.removeServer(nom)   # alte Socket-Datei nach einem Absturz
    srv = QLocalServer()
    srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not srv.listen(nom):
        return None

    def nouveau():
        while srv.hasPendingConnections():
            c = srv.nextPendingConnection()
            if c is None:
                break
            zeile = ""
            if c.canReadLine() or c.waitForReadyRead(200):
                zeile = bytes(c.readLine(512)).decode("utf-8", "replace")
            antwort, aktion = instanz_befehl(zeile, versteckt(), lambda: programm_stand() != stand)
            if aktion == "quit":   # zuerst den Platz freigeben : der neue Start wartet, bis der Socket weg ist
                srv.close()
            c.write(antwort.encode("ascii") + b"\n")
            c.waitForBytesWritten(200)
            c.close()
            c.deleteLater()
            if aktion == "quit":
                beenden()
                return
            token = aktion.partition(" ")[2]
            if token:   # Erlaubnis des Starters, das Fenster nach vorn zu holen ; Qt liest sie bei requestActivate()
                os.putenv("XDG_ACTIVATION_TOKEN", token)   # nicht os.environ : gestartete Programme sollen es nicht erben
            backend.raiseRequested.emit()

    srv.newConnection.connect(nouveau)
    return srv


def qml_datei(qml):
    """Die Oberfläche als Datei im Cache-Ordner ablegen und den Pfad liefern. Aus einer Datei geladen, legt Qt den übersetzten
    Bytecode in ~/.cache/drivedeck/qmlcache/ ab und nimmt ihn beim nächsten Start, statt die rund 7000 Zeilen neu zu übersetzen
    (~600 ms) ; loadData() kann keinen Cache nutzen. Der Dateiname enthält den Hash des Textes, eine neue Fassung bekommt also
    eine neue Datei ; ältere Fassungen werden samt Bytecode entfernt. None, wenn der Ordner nicht beschreibbar ist."""
    daten = qml.encode("utf-8")
    pfad = os.path.join(CACHE_DIR, "ui_%s.qml" % hashlib.sha256(daten).hexdigest()[:16])

    def stimmt():   # Inhalt vergleichen, nicht nur die Größe : eine beschädigte Datei gleicher Größe verhinderte sonst jeden Start
        try:
            with open(pfad, "rb") as f:
                return f.read(len(daten) + 1) == daten
        except OSError:
            return False
    try:
        if not stimmt():
            os.makedirs(CACHE_DIR, exist_ok=True)
            schreibe_atomar(pfad, qml)
        for alt in glob.glob(os.path.join(CACHE_DIR, "ui_*.qml")):
            if alt == pfad:
                continue
            os.remove(alt)
            # Name des Bytecodes wie in Qt (localCacheFilePath in qv4executablecompilationunit.cpp) : SHA-1 des Dateipfads
            try:
                os.remove(os.path.join(CACHE_DIR, "qmlcache", hashlib.sha1(alt.encode("utf-8")).hexdigest() + ".qmlc"))
            except FileNotFoundError:
                pass
    except OSError as e:
        print("[drivedeck] QML cache:", e)
        return pfad if stimmt() else None
    return pfad


_NUR_LOKAL = ("file", "qrc", "data")
_NETZ_FABRIK = []   # Fabrik und erzeugte Manager leben bis zum Prozessende (Qt hält nur Zeiger)


def qml_netz_sperren(engine):
    """Die Oberfläche lädt nichts aus dem Netz. Ein Label im Standardformat (AutoText) liest Text mit Tags als Rich Text und
    holt <img src="http://…"> selbst ab : ein Laufwerks-, Drucker- (mDNS aus dem LAN) oder Freigabename mit so einem Tag
    löste sonst eine ausgehende Verbindung aus. Jede Anfrage der QML-Engine an ein anderes Schema als file/qrc/data wird
    hier durch eine leere data:-Antwort ersetzt. Liefert die Fabrik oder None ohne QtNetwork."""
    if QQmlNetworkAccessManagerFactory is None or QNetworkAccessManager is None or QNetworkRequest is None:
        return None
    nam_basis, anfrage = QNetworkAccessManager, QNetworkRequest

    class NurLokal(nam_basis):
        def createRequest(self, op, req, device=None):
            if req.url().scheme().lower() not in _NUR_LOKAL:
                req = anfrage(QUrl("data:,"))
            return super().createRequest(op, req, device)

    class Fabrik(QQmlNetworkAccessManagerFactory):
        def create(self, parent):   # je Thread der Engine (Bildlader) eine eigene Instanz
            nam = NurLokal(parent)
            # Python-Objekt festhalten : sonst räumt Python es weg, Qt ruft dann nur noch das createRequest der Basisklasse
            _NETZ_FABRIK.append(nam)
            return nam

    fabrik = Fabrik()
    _NETZ_FABRIK.append(fabrik)
    engine.setNetworkAccessManagerFactory(fabrik)
    return fabrik


def cache_vorbereiten():
    """--warm-cache (install.sh) : die Oberfläche nur übersetzen und den Bytecode ablegen, ohne Fenster, Backend oder Einstellungen.
    Sonst übersetzt sie der erste Start nach der Installation (rund eine Sekunde). Liefert 0, wenn der Cache steht."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_ID)   # bestimmt den Ordner des Bytecodes
    datei = qml_datei(QML)
    if datei is None:
        return 1
    engine = QQmlApplicationEngine()
    qml_netz_sperren(engine)
    teil = QQmlComponent(engine, QUrl.fromLocalFile(datei), QQmlComponent.CompilationMode.PreferSynchronous)
    fertig = teil.isReady()
    if not fertig:
        print("[drivedeck] preparing the QML cache failed:", teil.errorString().strip())
    del teil, engine, app   # in dieser Reihenfolge : die Komponente gehört zur Engine
    return 0 if fertig else 1


def main():
    if "--warm-cache" in sys.argv:
        return cache_vorbereiten()
    if "--dump-qml" in sys.argv:   # Oberfläche als .qml-Datei ausgeben (Bearbeitung mit Syntaxfarben)
        sys.stdout.write(QML)
        return 0
    def thread_fehler(args):   # ein Hintergrund-Thread endet : eine Zeile statt eines Tracebacks, das Programm läuft weiter
        print("[drivedeck] thread %s ended: %s: %s" % (args.thread.name if args.thread else "?", args.exc_type.__name__, args.exc_value))
    threading.excepthook = thread_fehler
    try:
        stats_vor = stats_messen()   # so früh wie möglich : je länger der Abstand, desto ruhiger der erste Wert
    except (OSError, ValueError, IndexError, KeyError):
        stats_vor = None
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    if _HASH_SEED_EIGEN:   # Qt hat den Startwert gelesen : gestartete Programme sollen ihn nicht erben
        os.environ.pop("QT_HASH_SEED", None)
    _profil("QApplication")
    _PLASMA_DUNKEL[0] = app.palette().window().color().lightnessF() < 0.5
    ui_schrift, mono_schrift = schriften_aufloesen()
    if ui_schrift:   # globale Standardschrift ; die Größe bleibt die des Systems
        grundschrift = app.font()
        grundschrift.setFamily(ui_schrift)
        grundschrift.setHintingPreference(QFont.HintingPreference.PreferNoHinting)   # weiche Konturen wie auf macOS statt gerasterter Stämme
        app.setFont(grundschrift)
    app.setDesktopFileName(APP_ID)   # Plasma ordnet das Fenster über drivedeck.desktop dem Symbol und dem Namen zu
    nom_instance = "%s-%d" % (APP_ID, os.getuid())
    _profil("fonts")
    if not os.environ.get("DRIVEDECK_MULTI") and instance_existante(nom_instance):
        return 0
    _profil("single-instance check")
    # Die Oberfläche lädt ab hier in einem eigenen Thread von Qt (Bytecode, Qt-Quick-Module), während das Backend entsteht ;
    # engine.load() weiter unten nimmt das Ergebnis und wartet nur noch auf den Rest.
    qml = QML
    chemin_qml = os.environ.get("DRIVEDECK_QML")   # Entwicklung: QML aus Datei laden (siehe --dump-qml)
    if chemin_qml:
        try:
            with open(chemin_qml, encoding="utf-8") as f:
                qml = f.read()
        except OSError as e:
            print("[drivedeck] cannot read DRIVEDECK_QML:", e)
    engine = QQmlApplicationEngine()
    qml_netz_sperren(engine)
    datei = chemin_qml or qml_datei(qml)   # aus einer Datei geladen, nutzt Qt seinen Bytecode-Cache
    vorab = QQmlComponent(engine, QUrl.fromLocalFile(datei), QQmlComponent.CompilationMode.Asynchronous) if datei else None
    _profil("QML engine, loading in the background")
    alte_temp_dateien_entfernen(CONFIG_DIR)   # Reste eines harten Abbruchs mitten im Schreiben
    theme = get_icon_theme_name()
    QIcon.setThemeName(theme)

    app_icon = app_icon_pfad()
    if app_icon:
        app.setWindowIcon(QIcon(app_icon))

    folders = list_user_folders()
    print(f"[drivedeck] icon theme: {theme}")
    print("[drivedeck] folder icons:",
          {f["label"]: f["icon"] for f in folders})

    _profil("icon theme, folders")
    backend = Backend(verzoegert=True, stats_vor=stats_vor)   # zeigt die Caches ; die Abfragen starten erst nach dem ersten Bild (siehe unten)
    _profil("backend (caches)")
    def versteckt():
        return bool(engine.rootObjects()) and not app.quitOnLastWindowClosed()
    serveur = None if os.environ.get("DRIVEDECK_MULTI") else serveur_instance(nom_instance, backend, versteckt, app.quit)   # Referenz halten
    ctx = engine.rootContext()
    if ctx is None:
        print("[drivedeck] loading the QML interface failed")
        return 1
    ctx.setContextProperty("foldersModel", folders)
    ctx.setContextProperty("backend", backend)
    ctx.setContextProperty("uiFontFamily", ui_schrift)
    ctx.setContextProperty("monoFontFamily", mono_schrift)
    # Als fertiges JavaScript-Objekt : ein dict würde Qt bei jedem trad() neu umwandeln (zusammen ~25 ms beim Start)
    ctx.setContextProperty("trTable", engine.toScriptValue(table_traductions(qml)))
    ctx.setContextProperty("trDecimal", DECIMAL)
    ctx.setContextProperty("barIconsRuban", bar_icons_ruban())
    ctx.setContextProperty("barIconsMono", bar_icons_mono())
    ctx.setContextProperty("aboutInfo", about_info())
    ctx.setContextProperty("sectInit", load_sections())
    ctx.setContextProperty("winInit", load_window_state())
    ctx.setContextProperty("winDecoInit", lade_einstellungen()["system_decoration"])   # Fensterrahmen : gilt für diese Sitzung
    ctx.setContextProperty("winButtonOrder", kwin_knopf_reihenfolge())
    ctx.setContextProperty("badgeOffline", badge_offline())
    ctx.setContextProperty("badgeHealth", badge_health())
    ctx.setContextProperty("liveIcons", live_icons())
    backend.trimmed.connect(engine.trimComponentCache)   # queued : läuft im GUI-Thread
    _profil("context properties")
    blur = blur_setup()
    glass = GlassFx()
    ctx.setContextProperty("glassFx", glass)   # QML macht die Flächen nur dann durchscheinend
    ctx.setContextProperty("appIconUrl", QUrl.fromLocalFile(app_icon).toString() if app_icon else "")
    _profil("blur, glass")
    if datei:
        engine.load(QUrl.fromLocalFile(datei))
    del vorab
    if not engine.rootObjects() and not chemin_qml:
        # ohne Datei, oder die Datei im Cache ließ sich nicht laden (etwa ein kaputter Bytecode, den Qt nicht verwirft) :
        # die Oberfläche direkt aus dem Speicher übersetzen ; der Start dauert dann nur länger
        if datei:
            print("[drivedeck] QML cache unusable, loading without it")
            for f in (datei, os.path.join(CACHE_DIR, "qmlcache", hashlib.sha1(datei.encode("utf-8")).hexdigest() + ".qmlc")):
                try:
                    os.remove(f)
                except OSError:
                    pass
        engine.loadData(qml.encode("utf-8"))
    if not engine.rootObjects():
        print("[drivedeck] loading the QML interface failed")
        return 1
    _profil("load QML (bytecode cache) and create")
    # Erst nach dem ersten gezeichneten Bild starten die Abfragen (lsblk, lpstat, nvidia-smi, Sensoren …) : bis dahin gehören
    # Prozessor und Python-Interpreter dem Fensteraufbau. Ein Sicherheits-Timer startet sie auch, falls kein Bild kommt
    # (Fenster minimiert gestartet, kein Compositor) ; hintergrundStarten wirkt nur einmal.
    erstes_bild = cast(Any, engine.rootObjects()[0])
    nach_erstem_bild = []   # weitere Schritte direkt nach dem ersten Bild (Blur, siehe unten)

    def bild_fertig():
        erstes_bild.frameSwapped.disconnect(bild_fertig)
        _profil("first frame (frameSwapped)")
        QTimer.singleShot(0, backend.hintergrundStarten)
        for schritt in nach_erstem_bild:
            QTimer.singleShot(0, schritt)
        if _PROFIL:   # Aufschlüsselung ausgeben ; DRIVEDECK_PROFILE=exit beendet danach (Messreihen)
            _profil_ausgeben(os.environ.get("QT_QPA_PLATFORM") or os.environ.get("XDG_SESSION_TYPE") or "?")
            if os.environ.get("DRIVEDECK_PROFILE") == "exit":
                QTimer.singleShot(0, erstes_bild.close)
    erstes_bild.frameSwapped.connect(bild_fertig)
    QTimer.singleShot(1500, backend.hintergrundStarten)
    if blur is not None:
        verfuegbar, blur_an = blur
        referenzen = []
        fenster = cast(QWindow, engine.rootObjects()[0])   # die Wurzel ist ein Fenster (QQuickWindow)
        versuche = [0]

        def blur_versuchen():
            if glass.active:
                return
            if fenster.isVisible() and verfuegbar():
                blur_an(fenster)
                glass.setActive(True)
                print("[drivedeck] blur behind the window is active")
            elif versuche[0] < 20:   # Compositor-Fähigkeiten und Plattformfenster kommen erst kurz nach dem Start
                versuche[0] += 1
                QTimer.singleShot(250, blur_versuchen)
        # Wird das Fenster erneut sichtbar (Tray, Minimieren), entsteht die Fläche neu : Blur wieder anmelden
        fenster.visibleChanged.connect(lambda: blur_an(fenster) if (glass.active and fenster.isVisible()) else None)
        nachziehen = QTimer()   # die runde Region folgt der Fenstergröße ; gebündelt, nicht bei jedem Pixel
        nachziehen.setSingleShot(True)
        nachziehen.setInterval(60)
        nachziehen.timeout.connect(lambda: blur_an(fenster) if (glass.active and fenster.isVisible()) else None)
        for sig in (fenster.widthChanged, fenster.heightChanged, fenster.visibilityChanged):
            sig.connect(lambda *_: nachziehen.start())
        referenzen.append(nachziehen)   # Referenz halten : ein Timer ohne Besitzer würde eingesammelt
        QTimer.singleShot(250, blur_versuchen)
        nach_erstem_bild.append(blur_versuchen)   # das Fenster steht : sofort versuchen, nicht erst nach 250 ms
    # SIGTERM (kill, Abmelden) und SIGINT (Strg+C) beenden wie Strg+Q, auch aus dem Hintergrund : das Fenster schließt, onClosing speichert
    # Größe und Zustand, danach läuft der geordnete Abbau unten. Python führt seine Handler erst im nächsten Python-Aufruf aus :
    # ein Socket, in den es jedes Signal schreibt, weckt dafür die Ereignisschleife (kein Timer, im Leerlauf kein Aufwachen).
    hauptfenster = cast(QWindow, engine.rootObjects()[0])

    def ende():
        if versteckt():   # Größe und Zustand sind schon seit dem Verstecken gespeichert
            app.quit()
        else:
            hauptfenster.setProperty("ganzBeenden", True)
            hauptfenster.close()

    def beenden(*_):
        QTimer.singleShot(0, ende)
    app.commitDataRequest.connect(lambda _sitzung: hauptfenster.setProperty("ganzBeenden", True))   # Abmelden (X11) schließt wirklich
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, beenden)
    sig_lesen, sig_schreiben = socket.socketpair()
    sig_lesen.setblocking(False)
    sig_schreiben.setblocking(False)

    def signal_da(*_):
        try:
            sig_lesen.recv(64)
        except OSError:
            pass
    wecker = QSocketNotifier(cast(Any, sig_lesen.fileno()), QSocketNotifier.Type.Read)
    wecker.activated.connect(signal_da)
    signal.set_wakeup_fd(sig_schreiben.fileno(), warn_on_full_buffer=False)
    code = app.exec()
    signal.set_wakeup_fd(-1)
    wecker.setEnabled(False)
    for sig in (signal.SIGTERM, signal.SIGINT):   # ab hier gibt es kein Fenster mehr : Standardverhalten zurück
        signal.signal(sig, signal.SIG_DFL)
    # Abbau in der richtigen Reihenfolge : erst die Engine (und mit ihr alle Bindings), dann das Backend, auf das sie zugreifen.
    # Sonst stirbt backend beim Verlassen von main() zuerst, und QML meldet « Cannot read property … of null ».
    engine.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    del engine
    del serveur
    # Danach die Hintergrund-Threads stoppen, bevor QApplication verschwindet (sonst Abbruch durch Qt-Aufrufe im Thread),
    # und zuletzt die Anwendung selbst : von Hand statt in der zufälligen Reihenfolge beim Verlassen der Funktion.
    backend.shutdown()
    del backend
    gc.collect()
    del app
    return code


if __name__ == "__main__":
    _profil("module (functions, QML text, translations)")
    code = main()
    # Fertig aufgeräumt : sofort beenden. Sonst wartet Python beim Verlassen auf die Arbeiter der ThreadPoolExecutor (Drucker-
    # und Hardware-Abfragen mit eigenen Zeitgrenzen) und das Fenster ist zwar weg, der Prozess läuft aber noch Sekunden weiter.
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    if _NEUSTART[0]:   # « Jetzt neu starten » : derselbe Aufruf, ersetzt diesen Prozess (der Einzelinstanz-Server ist schon weg)
        try:
            os.execv(sys.executable, [sys.executable] + _START_ARGV)
        except OSError as e:
            print("[drivedeck] restart:", e)
    os._exit(code or 0)

<div align="center">

[English](README.md) · **Deutsch**

<img src="docs/art/banner-de.svg" width="100%" alt="DriveDeck: eine Festplatte mit Lesebrille, eine flinke NVMe und ein hüpfender USB-Stick. Wo ist nur der ganze Platz hin? Fragen wir die Laufwerke.">

<br><br>

[![Neueste Version](https://img.shields.io/github/v/release/elbecode-dev/DriveDeck?style=flat-square&label=Version&color=28a745)](https://github.com/elbecode-dev/DriveDeck/releases/latest)
![Lizenz: GPL-3.0-or-later](https://img.shields.io/badge/Lizenz-GPL--3.0--or--later-2a56d8?style=flat-square)
![Plattform: KDE Plasma 6](https://img.shields.io/badge/Gemacht_f%C3%BCr-KDE_Plasma_6-1d99f3?style=flat-square&logo=kde&logoColor=white)
![Gebaut mit Python, PyQt6 und Kirigami](https://img.shields.io/badge/Gebaut_mit-Python_%2B_PyQt6_%2B_Kirigami-cf5a22?style=flat-square)
[![Ein Fork von Fenestra](https://img.shields.io/badge/Fork_von-naykkalak%2Ffenestra--ce--pc-555555?style=flat-square)](https://github.com/naykkalak/fenestra-ce-pc)
[![Spendier mir einen Kaffee](https://img.shields.io/badge/Spendier_mir_einen_Kaffee-ffdd00?style=flat-square&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/elbecode)
[![Website](https://img.shields.io/badge/Web-www.elbecode.dev-22b8cf?style=flat-square)](https://www.elbecode.dev)

[**Installieren**](#-installieren) · [**Umschauen**](#-kleiner-hausrundgang) · [**Neu**](#-frisch-gestrichen) · [**Ist das sicher?**](#-ein-laufwerksfenster-mit-manieren) · [**Fragen**](#-häufig-gefragt) · [**Kaffee?**](#-kaffee-für-die-nachtschicht)

</div>

## 👋 Hallo!

Du hast die große Platte gekauft. „Die reicht *ewig*“, hast du gesagt. Das war im Frühjahr.

**DriveDeck zeigt dir, was angeschlossen ist, wie voll es ist und wie es ihm geht.** Laufwerke, Ordner, Netzwerkfreigaben, Drucker und alles, was in deinem Rechner so vor sich hin summt: in einem Fenster, in den Farben deines Plasma-Designs. Wie „Dieser PC“ aus diesem *anderen* Betriebssystem, nur dass es auf KDE Plasma wohnt und bessere Manieren hat.

<div align="center">
<img src="docs/images/de/hero.webp" width="900" alt="Das Hauptfenster, halb im dunklen und halb im hellen Design, rechts die Details und der SMART-Zustand des gewählten Laufwerks"><br>
<sub>Nachteule oder Frühaufsteher? DriveDeck trägt, was dein Desktop trägt.</sub>
</div>

> [!NOTE]
> **DriveDeck ist ein Fork von [Fenestra „This PC“](https://github.com/naykkalak/fenestra-ce-pc) von [naykkalak](https://github.com/naykkalak).** Idee, Design und Code des Originals stammen von dort, und ohne sie gäbe es hier nichts zu sehen. Wir sind mit Version 1.1 eingezogen, haben die Leitungen repariert, neu gestrichen und seitdem immer weiter angebaut.

## 💾 Die Bewohner

<div align="center">
<img src="docs/art/drives.svg" width="460" alt="Platti, die Festplatte mit Brille, Flitzi, die NVMe mit Stirnband, und Stecki, der orange USB-Stick">
</div>

| **Platti**, Festplatte | **Flitzi**, NVMe | **Stecki**, USB-Stick |
|:---:|:---:|:---:|
| Hat alles schon gesehen und hat es auch noch irgendwo. Braucht einen Moment zum Anlaufen. Bitte nicht schütteln. | War fertig, bevor du geklickt hast. Wird leicht warm und nennt das „Leidenschaft“. | Immer unterwegs. Kennt jede Jackentasche und mindestens zwei Waschmaschinen. |

Und weil wir hier unter uns sind, das erste Gesetz des USB:

<div align="center">
<img src="docs/art/usb-de.svg" width="760" alt="Stecki will in die Buchse: Versuch 1, nö. Versuch 2, auch nö. Versuch 3 passt, so herum wie bei Versuch 1.">
</div>

Beim Einstecken kann DriveDeck nicht helfen. Bei allem danach schon.

## 🏠 Kleiner Hausrundgang

| | |
|:---:|:---:|
| <img src="docs/images/de/drives.webp" alt="Laufwerkskarten mit Belegung, Temperatur, Lese- und Schreibrate und Live-Diagramm"> | <img src="docs/images/de/smart.webp" alt="SMART-Zustand mit Verschleiß, Betriebszeit, geschriebenen Daten und Selbsttest"> |
| **Das Regal: Laufwerke**<br>Wie voll, wie warm, wie fleißig. Auch nicht eingebundene Laufwerke sind da: Ein Doppelklick weckt sie. | **Die Arztpraxis: SMART-Zustand**<br>Verschleiß, Stunden, Fehler und ein klares Urteil. Interne Laufwerke kommen ohne Passwort dran. |
| <img src="docs/images/de/folders.webp" alt="Ordner, ein Drucker, eine Tastatur und ein Gamecontroller als Karten"> | <a href="docs/images/specs-overview.webp"><img src="docs/images/tour-overview.webp" alt="Systeminfos: Übersicht mit Prozessor, Grafikkarte, Mainboard und Arbeitsspeicher"></a> |
| **Der Flur: Ordner, Drucker und Freunde**<br>Deine Ordner, dein Gamepad und der Drucker. Er sagt, er sei bereit. Wir geben das nur weiter. | **Der Maschinenraum: Systeminfos**<br>Was steckt eigentlich in dieser Kiste? Ein Klick kopiert die Eckdaten fürs Forum, bevor jemand fragt. |
| <a href="docs/images/specs-sensors.webp"><img src="docs/images/tour-sensors.webp" alt="Temperaturen und Lüfterdrehzahlen mit Minimum und Maximum"></a> | <a href="docs/images/specs-storage.webp"><img src="docs/images/tour-storage.webp" alt="NVMe-Laufwerke mit PCIe-Anbindung, Controller und USB-Geräte mit ihrer Geschwindigkeit"></a> |
| **Die Wetterstation: Sensoren & Lüfter**<br>Heute überwiegend 46 °C, dazu eine leichte Brise aus Lüfter 3. | **Die Kabelschublade: Speicher & Busse**<br>Jedes USB-Gerät mit seinem echten Tempo. *Darum* dauert das Kopieren also den ganzen Abend. |
| <a href="docs/images/specs-gpu.webp"><img src="docs/images/tour-gpu.webp" alt="Grafikkarte mit Speicher, Takt, Treiber, OpenGL und Vulkan, dazu der Bildschirm"></a> | <a href="docs/images/specs-net.webp"><img src="docs/images/tour-net.webp" alt="Aktive Verbindung, Netzwerkadapter und Datenverbrauch"></a> |
| **Das Atelier: GPU & Anzeige**<br>Speicher, Takt, Treiber, Vulkan. Alle Zahlen, die man zum Angeben braucht. | **Der Briefkasten: Netzwerk**<br>Verbindung, Adapter und wie viel heute, diese Woche und diesen Monat durch den Schlitz kam. |

**Und noch ein paar nette Kleinigkeiten:**

- 🌐 **Die Nachbarn:** Freigaben vom NAS oder von einem anderen Rechner fügst du ganz ohne Terminal hinzu. Das Passwort kommt in KWallet und nicht auf einen Klebezettel.
- 📌 **Schnellzugriff:** Hefte deine Lieblingsordner an die Seitenleiste oder zieh sie einfach aus Dolphin herüber.
- 🖋️ **Tintenstand auf der Karte:** Du erfährst *vor* dem Ausdruck der Bewerbung, dass Cyan leer ist.
- 📈 **Live-Diagramme:** Sie gleiten, statt zu hüpfen, und brauchen seit 3.1.3 rund ein Drittel weniger Prozessorzeit.
- 🌍 **13 Sprachen:** die meisten mit KI-Hilfe übersetzt. Klingt deine unfreiwillig komisch? [Sag uns Bescheid](https://github.com/elbecode-dev/DriveDeck/issues).

Jede einzelne Funktion, ganz nüchtern erklärt, steht in [DriveDeck in detail](docs/features.md) (auf Englisch).

### 🌶️ Wie voll ist zu voll?

<div align="center">
<img src="docs/images/de/warning.webp" width="562" alt="Kleines Fenster mit einem Regler für die Warnschwelle und einer Vorschau des Balkens">
</div>

Manche werden bei 50 % nervös. Andere nennen 3 GB frei „reichlich“. Stell den Regler auf deine persönliche Schmerzgrenze: Darunter werden die Balken orange und kurz vor Schluss rot. *(Idee von Sadi58.)*

### 🎛️ Möbel rücken

<div align="center">
<img src="docs/images/de/compact.webp" width="640" alt="Schmales Fenster mit kompakter Symbolleiste"><br>
<sub>Zieht den Bauch ein: Im kleinen Fenster wird aus der Symbolleiste eine Reihe kleiner Symbole.</sub>

| Einstellungen | Eigenschaften |
|:---:|:---:|
| <img src="docs/images/de/settings.webp" width="300" alt="Der Einstellungsdialog"> | <img src="docs/images/de/properties.webp" width="340" alt="Eigenschaften eines Laufwerks mit Belegungsring und SMART-Werten"> |
| Ampel- oder Plasma-Knöpfe, Glas- oder KWin-Rahmen und ein Name nach Wahl. | Die ganze Akte zum Laufwerk. Die Seriennummer bleibt verdeckt, bis du auf das Auge klickst. |

</div>

### 🎨 Frische Farbe an die Wände

<div align="center">
<img src="docs/images/de/themes.webp" width="820" alt="Das Hauptfenster in vier Farbthemen: Aurora, Wald, Bernstein und Rose"><br>
<sub>Aurora, Wald, Bernstein und Rose. Gestrichen wird mit einem Klick, nichts tropft, und die Nachbarn (deine anderen Programme) behalten ihre Farben.</sub>
</div>

### ☀️ Für Leute, die die Vorhänge aufmachen

<div align="center">
<img src="docs/images/de/light.webp" width="820" alt="Das Hauptfenster im hellen Breeze-Design"><br>
<sub>Die Laufwerke und Geräte auf diesen Bildern vom Hauptfenster sind erfunden. Kein echter USB-Stick wurde ohne seine Einwilligung fotografiert.</sub>
</div>

## 🆕 Frisch gestrichen

**3.3.0** ist die aktuelle Version:

- ⚡ **DriveDeck kann jetzt dösen:** Schalte in den Einstellungen „Im Hintergrund weiterlaufen“ ein, und das Fenster ist wieder da, bevor dein Finger die Maustaste loslässt. Ab Werk aus, denn 100 MB Arbeitsspeicher sind ein großes Kopfkissen.
- 🚀 **Kein Morgenmuffel mehr:** Der erste Start nach einem Update ist so schnell wie jeder andere.

<details>
<summary><b>Was davor geschah</b></summary>

<br>

- **3.2.0** brachte den Farbkasten mit den Farbthemen und einen neuen Über-Dialog.
- **3.1.4** hat der Seitenleiste das Zuhören beigebracht: Laufwerke lassen sich auch dort ein- und aushängen.
- **3.1.3** startete schneller, brauchte rund ein Drittel weniger Prozessorzeit und kurierte den Schluckauf der Live-Diagramme.
- **3.1.2** hat der Warnschwelle ein eigenes kleines Fenster spendiert.
- **3.1.1** hat 20 Fehler aus einer großen Prüfung behoben, darunter beim sicheren Entfernen von Laufwerken mit mehreren Partitionen, und alles per Tastatur erreichbar gemacht.
- **3.1.0** brachte den Glas-Look in die Systeminfos.
- **3.0.0** war die große Renovierung: Glaskarten, leuchtende Balken, gleitende Diagramme.

</details>

Mehr zum Lesen (auf Englisch): die [Versionsgeschichte](docs/history.md) in Kurzform und der [Changelog](CHANGELOG.md) für alle, die auch die AGB lesen.

## 📦 Installieren

Du brauchst KDE Plasma 6. Um den Rest kümmert sich der Installer, und er fragt, bevor er Pakete installiert:

```bash
git clone https://github.com/elbecode-dev/DriveDeck.git
cd DriveDeck
bash install.sh
```

Danach findest du **DriveDeck** im Anwendungsmenü. Installiert wird nur für deinen Benutzer.

| Du nutzt | Wie gut wir es kennen |
|---|---|
| CachyOS, Arch | Hier sind wir zu Hause. DriveDeck wird hier gebaut und täglich benutzt. |
| Fedora, Debian | Installer und Tests laufen dort automatisch, aber ohne echten Desktop. |
| Ubuntu | Der Installer kennt die Paketnamen, ausprobiert haben wir es nicht. Nur Mut, und erzähl uns davon! |

| Ich möchte … | Dann … |
|---|---|
| **aktualisieren** | `git pull`, danach noch einmal `bash install.sh`, und DriveDeck neu starten |
| **kein Symbol auf dem Desktop** | `--no-desktop-icon` anhängen |
| **Tschüss sagen** | `bash uninstall.sh`. Deine Einstellungen bleiben, falls du uns vermisst. |
| **Tschüss sagen, und zwar endgültig** | `bash uninstall.sh --purge`. Wir sind nicht böse! |

<details>
<summary>🧰 Freiwillige Helfer und was sie können</summary>

<br>

DriveDeck läuft auch ohne sie. Fehlt ein Werkzeug, fehlt nur seine Funktion.

| Werkzeug | Wofür |
|---|---|
| `smartctl`, udisks2 | Zustand der Laufwerke |
| `udisksctl` | Laufwerke einbinden, aushängen und sicher entfernen |
| `smbclient` | Netzwerkfreigaben finden und hinzufügen |
| `lpstat`, `ipptool`, `avahi-browse` | Druckerstatus und Tintenstand |
| NumPy | Das Live-Diagramm auf den Laufwerkskarten |
| `filelight`, `baobab` oder `ncdu` | Speicherplatz analysieren |
| `vnstat` | Datenverbrauch, der einen Neustart übersteht |
| `lm_sensors` | Mehr Sensoren auf vielen Mainboards |

Die vollständige Liste, alle Optionen des Installers und Hilfe bei einem bockigen PyQt6 stehen in [DriveDeck in detail](docs/features.md#requirements) (auf Englisch).

</details>

## 🤝 Ein Laufwerksfenster mit Manieren

Auf deinen Laufwerken liegt dein halbes Leben, von der Steuererklärung bis zum Katzenbild. Deshalb gelten hier Hausregeln:

- **Ordentlich verabschieden.** „Sicher entfernen“ hängt zuerst jede Partition des Laufwerks aus. Der Hinweis, dass du es trotzdem abziehen kannst, erscheint nur, wenn nichts mehr darauf benutzt wird.
- **Erst fragen.** Ein SSD-Trim startet nur nach deinem Ja, und Aufgaben mit Administratorrechten laufen über die Passwortabfrage deines Desktops.
- **Kein Passwort-Überfall.** DriveDeck fragt nie im Hintergrund nach einem Passwort, sondern nur, wenn du etwas startest, das eines braucht.
- **Nur gucken, nicht anfassen.** Lüfterdrehzahlen werden nur gelesen. Deine Lüfterkurve bleibt deine Sache.
- **Hier petzt niemand.** Kein Konto, keine Werbung, kein Tracking.

<details>
<summary>🔍 Für Neugierige: Wann benutzt DriveDeck das Netzwerk?</summary>

<br>

- Für die Freigaben und Drucker, die du eingerichtet hast, und um Drucker im lokalen Netz zu finden (Avahi).
- Auf Arch-Systemen mit `pacman-contrib` ruft es beim Start und, solange das Fenster sichtbar ist, alle zwei Stunden `checkupdates` auf, um Paket-Updates zu zählen. Dabei werden die Paketdatenbanken von deinen eingestellten Spiegelservern geladen.
- Das war's. DriveDeck sucht nicht einmal nach eigenen Updates, und die Oberfläche weigert sich, irgendetwas aus dem Netz zu laden.

</details>

Ein ehrliches Wort: Ein grünes „Gut“ von SMART ist kein Backup. Manche Laufwerke gehen, ohne sich zu verabschieden.

## 💬 Häufig gefragt

**Habe ich danach mehr Platz?**<br>
Nein, aber du weißt genau, wo du keinen hast. Der Knopf „Speicher“ öffnet Filelight, und das zeigt dir die Übeltäter.

**Ist das ein Dateimanager?**<br>
Nein. Ein Doppelklick öffnet deine Ordner in dem Dateimanager, den du sowieso benutzt. DriveDeck ist die Eingangshalle, nicht das ganze Haus.

**Warum zeigt mein USB-Laufwerk keine Temperatur?**<br>
Die meisten USB-Gehäuse verraten sie nur dem Administrator. Wähl das Laufwerk aus und lies rechts die SMART-Werte ein: Ein Passwort später weißt du mehr.

**Läuft es unter GNOME?**<br>
Es ist für KDE Plasma 6 gemacht, und nur dort testen wir es.

**Läuft es weiter, wenn ich es schließe?**<br>
Nur, wenn du das willst. Normalerweise ist zu auch zu. Mit „Im Hintergrund weiterlaufen“ in den Einstellungen macht DriveDeck nur ein Nickerchen hinter dem Vorhang: Es ist sofort wieder da, behält aber etwa 100 MB Arbeitsspeicher als Kopfkissen. <kbd>Strg</kbd>+<kbd>Q</kbd> schickt es ganz nach Hause.

**Hilft es mir, USB-Sticks richtig herum einzustecken?**<br>
Wir sind Bastler, keine Zauberer.

## ⌨️ Für Tastaturmenschen

| Tasten | Aktion |
|---|---|
| Pfeiltasten | Durch alles spazieren, auch durch die Seitenleiste |
| <kbd>Enter</kbd> · <kbd>Leertaste</kbd> | Öffnen · aufklappen |
| <kbd>Menü</kbd> oder <kbd>Umschalt</kbd>+<kbd>F10</kbd> | Kontextmenü |
| <kbd>F5</kbd> | Aktualisieren |
| <kbd>Strg</kbd>+<kbd>C</kbd> | Pfad des gewählten Elements kopieren |
| <kbd>Strg</kbd>+<kbd>I</kbd> | Detailspalte rechts ein- oder ausblenden |
| <kbd>Strg</kbd>+<kbd>F</kbd> | In den Systeminfos suchen |
| <kbd>Strg</kbd>+<kbd>,</kbd> | Einstellungen |
| <kbd>Strg</kbd>+<kbd>Q</kbd> | Beenden, und zwar richtig |
| <kbd>Esc</kbd> | Auswahl aufheben, Dialog schließen, tief durchatmen |

## 🛠️ Mitmachen

Fehler gefunden oder eine Idee? [Schreib ein Issue](https://github.com/elbecode-dev/DriveDeck/issues), auf Deutsch oder Englisch. Einige Funktionen sind genau so entstanden. Bei Fehlern hilft die Terminal-Ausgabe von `python3 drivedeck.py` sehr.

<details>
<summary>Für Entwickler</summary>

<br>

Das ganze Programm ist eine einzige Datei, `drivedeck.py`. Ja, wirklich.

```bash
python3 drivedeck.py                                  # direkt aus dem Quellordner starten
DRIVEDECK_MULTI=1 python3 drivedeck.py                # mehrere Fenster gleichzeitig erlauben
DRIVEDECK_PROFILE=1 python3 drivedeck.py              # Dauer der einzelnen Startschritte ausgeben
python3 -m unittest discover -s tests                 # alle Tests, unsichtbar und mit erfundenen Laufwerken
python3 tools/make_screenshots.py                     # Bilder vom Hauptfenster neu aufnehmen

python3 drivedeck.py --dump-qml > drivedeck.qml       # Oberfläche exportieren …
DRIVEDECK_QML=drivedeck.qml python3 drivedeck.py      # … und mit der geänderten Kopie starten
```

| Pfad | Was es ist |
|---|---|
| `drivedeck.py` | Programm und Oberfläche (QML) |
| `locale/` | Übersetzungen. Korrekturen von Muttersprachlern sind sehr willkommen! |
| `tests/` | Tests und der erfundene Rechner, auf dem sie laufen, siehe [tests/README.md](tests/README.md) |
| `docs/` | Bilder, [alle Funktionen](docs/features.md) und die [Versionsgeschichte](docs/history.md) |
| [`audits.md`](audits.md) | Was wir gefunden haben, als wir ganz genau hingesehen haben |

</details>

## ☕ Kaffee für die Nachtschicht

<a href="https://buymeacoffee.com/elbecode"><img src="docs/art/coffee-qr.webp" align="right" width="170" alt="QR-Code zu buymeacoffee.com/elbecode mit einer lächelnden Kaffeetasse in der Mitte"></a>

DriveDeck ist kostenlos und bleibt es: keine Premium-Version, keine abgeschlossenen Zimmer im Haus. Gebaut wird es von einer einzelnen Person nach Feierabend, und Flitzi ist hier der Einzige, der ohne Koffein läuft.

Wenn DriveDeck dich zum Schmunzeln bringt oder dir den Abend gerettet hat, kannst du mir [**einen Kaffee spendieren**](https://buymeacoffee.com/elbecode). Dein Handy kennt den Weg auch: einfach den Code scannen.

Gerade kein Kaffee übrig? Ein ⭐ oder ein nettes Wort in einem [Issue](https://github.com/elbecode-dev/DriveDeck/issues) wärmt das Herz genauso.

<br clear="right">

## 💙 Danke

- **[naykkalak](https://github.com/naykkalak)** hat [Fenestra „This PC“](https://github.com/naykkalak/fenestra-ce-pc) geschrieben, das Fundament dieses Hauses. Symbole und Designideen sind dort aufgeführt: Fluent UI System Icons (Microsoft, MIT), Windows Modern for KDE Plasma 6 (Jeysef) und Win11OS-kde (yeyushengfan258).
- **Sadi58** ist unsere inoffizielle Ideenabteilung: Klickmodus, Warnschwelle, Fensterknöpfe, System-Fensterrahmen, PC-Modell, Infoleiste, Laufwerksdetails und mehr ([#4](https://github.com/elbecode-dev/DriveDeck/issues/4), [#5](https://github.com/elbecode-dev/DriveDeck/issues/5), [#6](https://github.com/elbecode-dev/DriveDeck/issues/6), [#7](https://github.com/elbecode-dev/DriveDeck/issues/7), [#8](https://github.com/elbecode-dev/DriveDeck/issues/8), [#9](https://github.com/elbecode-dev/DriveDeck/issues/9)).
- **3Shadow3S** hat herausgefunden, warum sich PyQt6 manchmal vor dem Installer versteckt ([#3](https://github.com/elbecode-dev/DriveDeck/issues/3)).
- **DriveDeck** baut **Christian** ([elbecode-dev](https://github.com/elbecode-dev)) mit Hilfe von KI-Assistenten (Claude von Anthropic und Gemini von Google), von Hand ausprobiert auf KDE Plasma 6.

<div align="center">

<br>

**Danke fürs Vorbeischauen! Bitte entferne dich sicher.**

<sub>© naykkalak (Fenestra „This PC“) · © 2026 Christian (elbecode-dev) · <a href="COPYING">GPL-3.0-or-later</a><br>Nicht mit Microsoft oder dem ursprünglichen Autor verbunden.</sub>

</div>

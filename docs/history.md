# 📜 DriveDeck through the ages

Newest first. Every change in detail is in the [CHANGELOG](../CHANGELOG.md), the short and cheerful version of DriveDeck in the
[README](../README.md).

[Highlights since 2.6](#highlights-since-26) · [Release history](#release-history)

## Highlights since 2.6

**3.3.0**

- ⚡ **Quick start (optional):** with *Keep running in the background* in the settings, closing only hides the window, and it is back
  at once. It is off by default and keeps about 100 MB of memory in use.
- 🚀 **Faster first start after an update:** the installation already prepares the interface.

**3.2.0**

- 🎨 **Color themes:** light, dark or like the system, with Aurora, Ocean, Forest, Amber, Rose or the accent color of Plasma.
  Everything changes at once, and your system settings stay untouched.
- 💌 **New "About" dialog:** website, e-mail, GitHub, a coffee corner and all licenses with their full texts.

**3.1.4**

- 🔌 **Mount from the sidebar:** a click on an unmounted drive shows it in the inspector with its *Mount* button, and right-click
  and double-click work there too. Mounted drives can be unmounted from the same menu.

**3.1.3**

- 🚀 **Faster start:** the window is complete in its first frame instead of filling up over the first second, and it appears a
  little earlier.
- 🍃 **Lighter while it is open:** about a third less processor time, and memory that is no longer needed goes back to the system
  earlier.
- 📈 **Smoother live graphs:** they no longer stutter after a selection is cleared.

**3.1.2**

- 🎚️ **Warning threshold in its own small window:** the pill opens just the slider with its preview, right below the button and
  with the drive cards still in view. *(Idea by Sadi58.)*

**3.1.1**

- 🛟 **Safer:** "Safely remove" unmounts every partition of a drive and only says that you can unplug it when nothing on it is in
  use any more. Your own Dolphin bookmarks with `drivedeck-` in their name or address are never touched.
- ⌨️ **Everything without a mouse:** the Menu key opens the context menus, and Tab reaches the buttons of the inspector.
- 🔧 **Fixes:** the settings scroll in small windows, the compact toolbar gets a "More" menu when space runs out, SMART warnings
  also show on the card, dialogs keep your input, better contrast on medium-dark themes and more.

**3.1.0**

- 🖥️ **System information in the new look:** glass cards, soft lights, larger device symbols and usage bars, just like the
  main window.
- 🔧 **Fixes:** SMART values of internal NVMe drives no longer ask for the administrator password when the system service
  udisks2 has lost track of the drive – the warning for failing drives works again in that case too. Long labels in the
  inspector no longer break inside a word.

**3.0.0 – the big redesign**

- 🎨 **A completely new look:** drives, folders, network locations and printers sit on glass cards with soft shadows and
  light, in the colours of your Plasma theme – dark and light.
- 📊 **More at a glance:** drive cards grow with the window and show free space, percentage, temperature and read/write
  rates without cutting anything off. Usage bars glow in a colour gradient and turn orange, then red, as a drive fills up.
- 🌊 **Fluid motion:** live graphs glide, sections fold and the sidebar and inspector slide in and out – made to stay
  light on the graphics card.
- 🧭 **Tidier:** a calm toolbar with short names, show/hide pills next to the drives, and the drives now come first.
- ✅ **Everything still works:** all functions, shortcuts and your settings stay as they were.

**2.8.3**

- ⚡ **Calmer when idle:** an almost full drive no longer makes the window repaint at your screen's full refresh rate,
  and DriveDeck needs much less CPU. The warning still pulses as before.
- 🚀 **Smoother bars and a slightly faster start:** the load bars react quicker and follow a resize at once.

**2.8.2**

- ⚡ **Smoother live display:** cards and inspector rows are updated instead of rebuilt, so hover and open menus stay
  while a copy changes the free space, and DriveDeck needs less CPU.
- 🔧 **Fixes:** the sidebar no longer jumps to the top when a drive is unplugged, a new USB drive never shows the SMART
  values of the previous one, and looking for a scan program can no longer freeze the window.

**2.8.1**

- 🎨 **New application icon:** an open folder with three drives and their usage bars, drawn separately for the small
  sizes so it stays sharp in the panel. If you still see the old cube after the update, log out and in once.
- 🔧 **Fixes:** the installer now brings everything DriveDeck needs on Debian (on a lean system it did not start), and
  *Reading SMART data…* no longer gets stuck when the inspector is shown later.
- 🧪 **Automated tests** on Arch Linux, Fedora and Debian, English terminal messages and new screenshots.

**2.8.0**

- 🔍 **Drive details in Properties:** a badge for the kind of drive (*NVMe SSD*, *HDD*, *USB stick* …) and a new block
  with the drive's **model, firmware and serial number** – the serial number hidden until you click the eye. The
  duplicate temperature is gone, and the window now fits small screens.
  *(Idea by Sadi58, [#8](https://github.com/elbecode-dev/DriveDeck/issues/8))*

**2.7.2**

- 📊 **Info strip below the toolbar:** live CPU, RAM and network on the left, your PC's brand and model on the right –
  only what is not visible elsewhere, for example with the system window frame, or with the sidebar and inspector
  hidden. *(Idea by Sadi58, [#7](https://github.com/elbecode-dev/DriveDeck/issues/7))*

**2.7.1**

- 🔒 **Security and robustness fixes:** the interface no longer loads anything from the network (a drive, share or
  printer name with a web link inside could make it connect), a damaged interface cache no longer stops the start, and
  hint and status text in light colour schemes meet WCAG AA contrast.

**2.7.0**

- ↔️ **Resizable sidebar and inspector:** drag the line next to a side column to make it wider or narrower – a long
  drive name or PC model fits in full. Double-click the line for the standard width; DriveDeck remembers yours.

**2.6.0**

- 🏷️ **Your PC's brand and model** in the sidebar header – e.g. *Lenovo ThinkPad X1 Carbon Gen 9*, or the mainboard on
  self-built PCs. Prefer the item count? One switch in the settings. *(Idea by Sadi58, [#6](https://github.com/elbecode-dev/DriveDeck/issues/6))*
- ⚙️ **Configure DriveDeck** right in the toolbar, next to *System Settings* and *About* (`Ctrl+,`).
- 🪟 **Clean system-frame mode:** with your KWin decoration the toolbar sits directly under the title bar, the inspector
  toggle at its right end. *(Suggested by Sadi58, [#5](https://github.com/elbecode-dev/DriveDeck/issues/5))*
- 🚀 **About twice as fast to start:** cached interface, scans after the first frame, dialogs created on demand.

## Release history

### 3.3.0 – 2027-01-02

Optional quick start from the background (off by default), a faster first start after an update, and the searches for package updates
and scanners pause while the window is minimized or hidden.

### 3.2.0 – 2027-01-02

Color themes in the settings (design and color theme, as in Flux, Flusel and TaskDeck) and a new "About" dialog with links and all
licenses.

### 3.1.4 – 2027-01-01

Drives can be mounted and unmounted from the sidebar: by click (through the inspector), right-click, double-click or Enter.

### 3.1.3 – 2026-12-26

Faster start with a complete first frame, about a third less processor time while the window is open, and live graphs that no longer
stutter after a selection is cleared.

### 3.1.2 – 2026-12-24

The pill "Warning threshold…" opens a small window of its own instead of the whole settings. *(Idea by Sadi58.)*

### 3.1.1 – 2026-12-23

Bug-fix release after a full audit: safe removal of drives with several partitions, own Dolphin bookmarks are kept, settings and
compact toolbar fit into small windows, full keyboard operation, SMART warnings on the card, better contrast.

### 3.1.0 – 2026-12-23

The System information window in the new look; SMART of internal NVMe drives without a password again when udisks2 has lost the link to the drive; no more labels broken inside a word.

### 3.0.0 – 2026-12-23

The big redesign: glass cards, glowing usage bars, gliding graphs, a calmer toolbar with show/hide pills and coloured sidebar icons. All functions and settings stay.

### 2.8.5 – 2026-12-23

Bug fixes for the look of 2.8: safe removal of drives with several partitions, and own Dolphin bookmarks are kept.

### 2.8.4 – 2026-12-23

Bug fix for the look of 2.8: SMART of internal NVMe drives without a password again when udisks2 has lost the link to the drive, and the warning for failing drives works in that case too.

### 2.8.3 – 2026-12-22

Far fewer frames and much less CPU while idle (warning pulses and bar animations), quicker load bars and a slightly faster start.

### 2.8.2 – 2026-12-21

Cards and rows are updated instead of rebuilt (smoother, less CPU); fixes for the sidebar jumping on unplug, inherited SMART values and a possible freeze while looking for a scan program.

### 2.8.1 – 2026-12-13

A new application icon (an open folder with three drives and their usage bars), an installer
fixed for Debian, a fix for SMART data that could stay on *Reading…*, automated tests and English terminal messages.

### 2.8.0 – 2026-12-10

**Properties** shows what kind of drive it is (*NVMe SSD*, *HDD*, *USB stick* …) and its model,
firmware and serial number (hidden until you click the eye). The duplicate temperature is gone and the window fits small
screens (thanks to Sadi58, [#8](https://github.com/elbecode-dev/DriveDeck/issues/8)).

### 2.7.2 – 2026-12-06

A slim info strip below the toolbar for live CPU, RAM and network and the PC's brand and model when
they are not visible elsewhere (thanks to Sadi58, [#7](https://github.com/elbecode-dev/DriveDeck/issues/7)); model names
are shown literally everywhere.

### 2.7.1 – 2026-11-30

Fixes from an overnight audit of 2.7.0 – the interface refuses to load anything from the network,
DriveDeck starts even with a damaged interface cache, and hint and status text in light colour schemes reach WCAG AA
contrast. The README now says exactly when DriveDeck uses the network.

### 2.7.0 – 2026-11-29

The sidebar and the inspector can be made wider or narrower by dragging the line next to them
(double click for the standard width; the widths are remembered, the middle always keeps enough room), and sidebar rows
with a shortened name show the full name in their tooltip.

### 2.6.0 – 2026-11-29

Your PC's brand and model in the sidebar header (with a setting to show the item count instead),
**Configure DriveDeck** in the toolbar, and with the system window frame no extra band below KWin's title bar – the
inspector toggle moves to the end of the toolbar (thanks to Sadi58, [#5](https://github.com/elbecode-dev/DriveDeck/issues/5),
[#6](https://github.com/elbecode-dev/DriveDeck/issues/6)). DriveDeck also starts noticeably faster: the interface is
cached as bytecode, the drive and device scans start after the first frame and rarely used dialogs are created on first
use.

### 2.5.1 – 2026-11-28

Window buttons as traffic lights or in Plasma style (in KWin's order) and an optional system window
frame (thanks to Sadi58, [#5](https://github.com/elbecode-dev/DriveDeck/issues/5)), plus the fixes of an end-to-end
audit with a 105-minute stress run – full names in tooltips wherever a name is shortened, a category list that fits long
translations, black ink visible on dark themes, and `uninstall.sh --purge` also removes the data-usage counter. The
inactive update check from Fenestra was removed.

### 2.5.0 – 2026-11-28

The feature release: the glanceable system information, more settings
(thanks to Sadi58, [#4](https://github.com/elbecode-dev/DriveDeck/issues/4)) and a full pre-release audit. It also
contains two versions that were not published on their own:

- **2.4.0** (2026-11-28): the resizable hardware inspector with the new categories *Storage & buses*, *Sensors & fans*
  (read-only) and *Network* (data usage from vnstat or DriveDeck's own counter), and optional vnstat/lm_sensors extras in
  the installer.
- **2.3.1** (2026-11-27): the header hairlines of all three columns on one line, glass-tinted dividers, a larger sidebar
  and category-style section headers.

### 2.3.0 – 2026-11-27

- **Settings in one place.** A gear next to the inspector toggle, "…" in the compact toolbar or `Ctrl+,` open one
  small dialog with the application name, the toolbar choice, the visible sections, the warning threshold (with a live
  preview) and notifications.
- **Desktop notifications (optional).** Once per drive and session when a drive falls below the warning threshold or
  reports a SMART warning.
- **Network fixes.** Shares mounted by IP address are recognised under their saved host name, shares that normal users
  may not unmount can be disconnected as administrator after one question, and removing a location really deletes its
  password from KWallet.

### 2.2.1 – 2026-11-27

- **Every language is complete again.** The texts added by this fork are now translated into all 13 languages, not
  only German; long toolbar labels in French, Dutch or Russian are no longer cut off.
- **Clearer installer.** When PyQt6 is installed but cannot be loaded, `install.sh` explains why and how to fix it
  (thanks to 3Shadow3S, [#3](https://github.com/elbecode-dev/DriveDeck/issues/3)).

### 2.2.0 – 2026-11-27

- **Finder-style side columns.** Sidebar and inspector are full-height columns set apart by one hairline instead of
  floating glass panels with cards; the inspector shows details in the Finder "Get Info" grid.
- **Apple HIG design pass.** Every text meets WCAG AA (4.5 : 1) in light and dark themes, all statuses use one palette of
  Apple system colours, hover and selection look the same everywhere, keyboard focus is a ring outside the element, and
  spacing, radii and animations follow one system. The neon glow, outlines and accent stripes are gone.
- **Calmer ink bars.** Printers that report pure RGB colours are shown in muted print tones.

### 2.1.0 – 2026-11-26

- **Compact toolbar.** When the four ribbon groups do not fit between the side panels (about 2175 px window width with
  both panels in German), the ribbon becomes a centred 48 px toolbar with the same commands as icons,
  tooltips and screen-reader names. "…" opens the settings (sections, warning threshold, "Always use the compact
  toolbar"); right-clicking the toolbar also offers that switch. Wide windows keep the full ribbon.
- **SMART health without a password.** For internal NVMe and SATA drives DriveDeck reads the key SMART values through
  udisks2: wear, spare capacity, power-on time, power cycles, unsafe shutdowns, data written and read, media errors or
  reallocated/pending sectors, temperature and the last self-test, with an overall "Good / Warning / Critical". They appear
  in a collapsible *SMART health* section of the inspector and in the Properties window. Drives in a USB enclosure still
  use the full `smartctl` report with the existing bridge fallbacks (administrator password).
- **Which drive is it?** *Properties* shows a badge for the kind of drive (NVMe SSD, SATA SSD, HDD, external SSD or HDD,
  USB stick, SD card, eMMC) and the block *Drive* with model, firmware and serial number, read with `lsblk` without root.
  The model is shown as the drive reports it; DriveDeck does not guess a brand. The serial number is hidden until you click
  the eye (a second button copies it) and is never stored. The window scrolls in small windows and shows the temperature only
  once. *(Idea by Sadi58, [#8](https://github.com/elbecode-dev/DriveDeck/issues/8).)*
- **One card per scanner.** A network scanner seen by several drivers (eSCL, airscan, epson2 …) is merged by IP address
  or model name; the more descriptive entry ("Epson WF-4830 (Flatbed & ADF)") wins.
- **Wi-Fi printers no longer flicker.** A printer turns grey only after three failed checks in a row; during a short
  drop-out its last ink levels stay on the card.
- **Live click setting.** Changing "single click / double click" in System Settings applies to DriveDeck at once.
- **Ink names and warning.** Cartridge names are recognised by part of the name ("Photo Black ink" → "Photo black",
  "Black Toner Cartridge" → "Black (toner)") and translated. A cartridge is low at the printer's own threshold, or at 10 %
  if the printer declares none.

### 2.0.1 – 2026-11-26

- Folders open in your **default file manager** and "Open in terminal" uses **your terminal**; an **inspector toggle**
  (`Ctrl+I`), full-height side panels and more system details in the inspector header (CPU and GPU temperature, CPU
  scheduler, package updates), plus the fixes of a full end-to-end audit.

### 2.0.0 – 2026-11-26 – the first stable DriveDeck, a calmer look

- **Finder-style sidebar** with quiet section headings, a slim capacity line and the size of each drive, eject on hover.
- **Cards float freely** and only show a surface on hover and an accent-tinted one when selected; slim 4 px usage bars,
  a mount dot and ink level bars on printer cards.
- **Apple HIG polish:** one palette of system colours for every status, secondary text that meets WCAG AA (4.5 : 1),
  a 4 px spacing grid, four corner radii, 150 ms fades and a focus ring outside buttons.
- **Typography:** Inter for the interface and JetBrains Mono with tabular figures for live values, when installed
  (see *Optional tools* below). On Arch/CachyOS: `sudo pacman -S inter-font ttf-jetbrains-mono`; on Debian/Ubuntu:
  `sudo apt install fonts-inter fonts-jetbrains-mono`. Without them DriveDeck uses your system font.
- **Inspector** on the right (from 1280 px window width): a system overview with live CPU, RAM, storage I/O and network
  graphs, or details, SMART health and quick actions for the selected item.
- **Keyboard and screen readers:** Tab runs through main area, sidebar, ribbon, settings, inspector toggle and window
  buttons; `Ctrl+,` opens the settings, `Ctrl+I` toggles the inspector; every element has a name that Orca can read.

### 2.0.0 betas and release candidates – 2026-10-28 to 2026-11-18

- **beta.1** renamed the fork to **DriveDeck** with its own icon, a modern look and live monitoring; **beta.2** to
  **beta.8.6** added a clean shutdown, the read/write graph on the drive cards, ink levels, the system summary, more
  context menus, the ribbon with click mode and warning threshold, and the glass window; **rc1** to **rc5** only fixed bugs.
- The beta look – a donut ring in *Properties*, animated usage bars and a purple-to-cyan hover glow – was replaced by the
  calmer design of 2.0.0 and 2.2.0.

### 1.2.0 – 2026-10-25 – the first fork release

Based on Fenestra "This PC" 1.1 by naykkalak. **Problems that are fixed** compared with the original program:

| What went wrong before | What happens now |
|---|---|
| On computers with a **Btrfs** disk, double-clicking your main drive ("Local Disk") opened a strange system folder (`/var/tmp`). | It opens **your home folder**, for every user. The main drive is also recognised correctly again (sort order, icon, health check). |
| The list of drives **flickered** and an open right-click menu **closed by itself** every few seconds, because the free space changes all the time. | The list only redraws when something you can actually see has changed. |
| Network folders with a **space in their name** (for example `My Share`) showed up twice. | They show up once. |
| Version comparison fixed: 1.1.0 was wrongly treated as newer than 1.1, which could trigger a false update notice. | Fixed. |
| A USB stick could be **mistaken for the previous stick** after you swapped them. | Every refresh now checks the real device. |
| A drive that simply had no name could end up with the wrong name, or a drive really named "Local Disk" got renamed. | Unnamed drives get a clear fallback name ("Local Disk" or "Removable Disk"), and real names are left alone. |
| Two parts of the program could **write to the same settings file at the same moment** and corrupt it. | They now take turns. |
| User names containing a `%` sign could break the network login. | They are now rejected with a clear message. |
| Opening folders left **invisible leftover processes** running in the background until the program was closed. | They are cleaned up automatically. |
| If the scanner tool was not installed, the program kept **searching for scanners** for nothing. | It stops when the tool is missing. |

**Faster and smoother:**

- **The window opens instantly.** Slow checks (disks, disk health, network, printers) now run **in the background**
  instead of making the window wait for them.
- **Your drives show up immediately** when you start the program, because the last known list is remembered.
- **One slow device no longer slows down everything.** A switched-off NAS used to delay the printer list. Disks,
  network locations and printers are now handled separately, and many devices are checked **at the same time**
  instead of one after another.
- **Much less work in the background.** The program used to run several system tools every 3 seconds. Now it only
  takes a tiny look at the system every second and does the full check **when something really changes** (you plug in
  a stick, mount a drive, …). Free-space bars are refreshed every 10 seconds.
- **Fewer system calls.** Information that used to need one request per disk is now collected in a single request.

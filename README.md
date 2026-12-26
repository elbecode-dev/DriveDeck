<div align="center">

<img src="assets/hicolor/256x256/apps/drivedeck.png" alt="DriveDeck" width="112">

# DriveDeck

**A modern "This PC" window and system dashboard for KDE Plasma 6.**<br>
Folders, drives, network shares, printers and a full hardware inspector – in one fast window that follows your Plasma theme.

[![Latest release](https://img.shields.io/github/v/release/elbecode-dev/DriveDeck?style=flat-square&label=release&color=7c3aed)](https://github.com/elbecode-dev/DriveDeck/releases/latest)
[![KDE Plasma 6](https://img.shields.io/badge/KDE%20Plasma-6-1d99f3?style=flat-square&logo=kde&logoColor=white)](https://kde.org/plasma-desktop/)
[![Python 3 · PyQt6](https://img.shields.io/badge/Python%203-PyQt6%20%2B%20Kirigami-3776ab?style=flat-square&logo=python&logoColor=white)](#-requirements)
[![13 languages](https://img.shields.io/badge/languages-13-10b981?style=flat-square)](#-good-to-know)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue?style=flat-square)](COPYING)

[**Install**](#-install) · [Features](#-highlights) · [Screenshots](#-a-quick-tour) · [What's new](#-whats-new) · [Changelog](CHANGELOG.md) · [Report a bug](https://github.com/elbecode-dev/DriveDeck/issues)

<br>

<img src="docs/screenshots/hero.png" alt="DriveDeck main window, half in a dark and half in a light Plasma theme, with a drive selected and its details and SMART health in the inspector" width="100%">

<sub>Dark or light, Breeze or your own theme – DriveDeck uses your Plasma colours and icons.</sub>

</div>

<br>

> [!NOTE]
> **DriveDeck is a community fork** of **Fenestra "This PC"** by [naykkalak](https://github.com/naykkalak/fenestra-ce-pc).
> All credit for the original idea, design and code goes to **naykkalak**. This fork fixes bugs, makes the program
> faster and adds many new features under its own name.

---

## ✨ Highlights

<table>
  <tr>
    <td width="33%" valign="top">
      <h3>💾 Every drive at a glance</h3>
      Internal disks, USB sticks, memory cards and unmounted partitions, with usage bars, temperature and a live read/write graph.
    </td>
    <td width="33%" valign="top">
      <h3>🩺 Disk health built in</h3>
      SMART values for NVMe and SATA without a password, USB enclosures through <code>smartctl</code> – wear, hours, errors and an overall verdict.
    </td>
    <td width="33%" valign="top">
      <h3>🖥️ HWiNFO-style system info</h3>
      CPU, GPU, displays, storage buses, sensors &amp; fans and network in one searchable window, with copy and export.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>🌐 Network shares made easy</h3>
      Add SMB shares and NAS folders without a terminal. Passwords live in KWallet.
    </td>
    <td valign="top">
      <h3>🖨️ Printers and devices</h3>
      Printer status and ink levels on the card; keyboards, mice and game controllers open their System Settings page.
    </td>
    <td valign="top">
      <h3>🎨 Feels at home in Plasma</h3>
      Glass window with blur, your colour scheme and icons, traffic-light or Breeze buttons – or your own KWin frame.
    </td>
  </tr>
</table>

---

## 🆕 What's new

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

Every version in short: [release history](#-release-history) · every change in detail: [CHANGELOG](CHANGELOG.md)

---

## 📸 A quick tour

### 💾 Drives, folders and devices

Your personal folders, every drive with its fill level, temperature and a live read/write graph, network locations,
printers with their ink levels and input devices. Select a drive and the **inspector** on the right shows its details
and **SMART health**; **Properties** shows the same in a dialog, together with the drive's model, firmware and serial number. Unmounted partitions appear too – a double click
mounts and opens them.

<p align="center">
  <img src="docs/screenshots/main-dark.png" alt="Main window in a dark theme: Quick access sidebar, toolbar, drives with live graphs, folders, printers and devices, system overview in the inspector" width="100%">
</p>

<table>
  <tr>
    <td width="50%" valign="top"><img src="docs/screenshots/properties.png" alt="Properties of a drive with usage ring and SMART health" width="100%"></td>
    <td width="50%" valign="top"><img src="docs/screenshots/settings.png" alt="Settings dialog: appearance, window buttons and frame, live displays, sections, warning threshold and notifications" width="100%"></td>
  </tr>
  <tr>
    <td align="center"><sub>Properties with usage and SMART health</sub></td>
    <td align="center"><sub>All settings in one dialog (<code>Ctrl+,</code>): toolbar, window buttons and frame,<br>live displays, sections, warning threshold, notifications</sub></td>
  </tr>
</table>

### 🖥️ System information

A separate, resizable hardware inspector. Every card leads with the key figures, the details follow below.
`Ctrl+F` searches all categories at once, a click copies a row, *Copy specs* gives you a summary for a forum post and
*Export full report…* saves everything as text or JSON.

<table>
  <tr>
    <td width="50%" valign="top"><img src="docs/screenshots/specs-overview.png" alt="System information: overview with CPU, GPU, board, memory and OS cards" width="100%"></td>
    <td width="50%" valign="top"><img src="docs/screenshots/specs-cpu.png" alt="System information: CPU and board with socket, caches and power management" width="100%"></td>
  </tr>
  <tr>
    <td align="center"><sub>Overview</sub></td>
    <td align="center"><sub>CPU &amp; Board – socket derived without root</sub></td>
  </tr>
  <tr>
    <td valign="top"><img src="docs/screenshots/specs-gpu.png" alt="System information: GPU with VRAM, clocks, OpenGL and Vulkan tiles and the connected display" width="100%"></td>
    <td valign="top"><img src="docs/screenshots/specs-sensors.png" alt="System information: sensors and fans with session minimum and maximum" width="100%"></td>
  </tr>
  <tr>
    <td align="center"><sub>GPU &amp; Display – OpenGL, Vulkan and every screen</sub></td>
    <td align="center"><sub>Sensors &amp; fans with session min/max</sub></td>
  </tr>
  <tr>
    <td valign="top"><img src="docs/screenshots/specs-storage.png" alt="System information: NVMe drives with PCIe link, SATA and USB controllers and USB devices with their speed" width="100%"></td>
    <td valign="top"><img src="docs/screenshots/specs-net.png" alt="System information: active connection, network adapter and data usage" width="100%"></td>
  </tr>
  <tr>
    <td align="center"><sub>Storage &amp; buses – PCIe links and USB speeds</sub></td>
    <td align="center"><sub>Network – connection and data usage</sub></td>
  </tr>
</table>

### 📐 Fits any window size

On narrow windows the toolbar turns into a **compact toolbar** with the same commands, and the live CPU, RAM and network
values move into the title bar – with the system window frame into a slim strip below the toolbar. Prefer it always?
One switch in the settings. On wide windows the **inspector** column
appears on the right (`Ctrl+I`). **Drag the line** next to the sidebar or the inspector to make it wider or narrower;
a double click restores the standard width.

<p align="center">
  <img src="docs/screenshots/compact.png" alt="Narrow window with the compact 48 px toolbar and the live CPU, RAM and network values in the title bar" width="72%">
</p>

---

## 🧭 What the program does

Open it and you see everything about your computer in one place:

- 📁 **Folders** – Desktop, Documents, Pictures, Music, Downloads, Videos. A double click opens them in your file
  manager (one click if your desktop is set to single-click).
- 💾 **Drives** – internal disks, USB sticks, memory cards and CD/DVD drives, each with a bar that shows how full they
  are. Eject USB sticks safely, rename them and check the disk health.
- 🌐 **Network locations** – add a shared folder from another computer or NAS (SMB) without a terminal. Passwords are
  stored safely in KWallet.
- 🖨️ **Printers and devices** – printers with their status and ink levels, scanners, keyboards, mice, game controllers
  and similar devices.
- 📌 **Quick access** – pin your favourite folders, and browse your drives as a folder tree.
- 🖥️ **System information** – a HWiNFO-style hardware inspector, plus a live system overview in the inspector column.

The window remembers its size, supports 13 languages and uses your own system colours and icons.

### ⌨️ Keyboard shortcuts

| Keys | Action |
|---|---|
| Arrow keys | Move through folders, drives, network locations, devices and the sidebar tree |
| `Enter` · `Space` | Open · unfold |
| `Home` · `End` | First · last entry |
| `F5` | Refresh |
| `Ctrl+C` | Copy the path of the selected item |
| `Ctrl+,` | Settings |
| `Ctrl+I` | Show or hide the inspector |
| `Ctrl+F` | Search in *System information* |
| `Esc` | Clear the selection, close a dialog |

<details>
<summary><b>📖 All features in detail</b> (click to expand)</summary>

<br>

- **Unmounted drives are now visible.** A second hard disk, a Windows partition or a USB stick that was not opened
  automatically shows up as a card marked "Not mounted". **Double-click it** (or right-click → *Mount*) and it is
  connected and opened. Tiny system partitions (boot, recovery, swap, encrypted) are hidden on purpose.
- **More right-click options**
  - On drives: *Mount*, *Unmount*, *Open in terminal*, *Analyze storage*, *Copy path* (folder cards and the Quick access pane
    also offer *Analyze storage*)
  - On network locations: *Disconnect*, *Open in terminal*, *Copy path*
  - On printers: *Properties*, *Set as default printer*, *Print test page* (the real CUPS test page), *Open settings*, *Copy name*.
    On scanners: *Scan…* (Skanpage, also as a Flatpak, otherwise simple-scan, kooka or xsane) and *Copy name*. On keyboards,
    mice and game controllers: *Open settings* and *Copy name*
- **A toolbar in three groups, read from left to right.** The buttons carry short names; the tooltip and screen readers
  give the full one.
  - Properties, Open, Refresh and **Network +** (add a network location).
  - **Monitor** (Plasma System Monitor, otherwise btop or htop), **Storage** (Filelight, otherwise Baobab or ncdu),
    **SSD trim** (runs `fstrim` on all mounted drives after asking, and Plasma asks for your password), **Trash** (opens
    it and shows its size) and **Terminal**.
  - **System info**, **Settings** (of the desktop), **DriveDeck** (its own settings) and **About**. With the inspector hidden
    and enough room follow a card with the **logo of your distribution**, uptime, installation date, computer name, kernel
    and Plasma version, and four live tiles (CPU, RAM, storage, network) whose bars turn orange at 80 % and red at 90 %.
  - If the window is narrower than the buttons need, the toolbar shows icons only (see below).
- **Show and hide sections with one click.** The pills to the right of the first section heading switch drives, folders,
  network locations, printers and Quick access on and off; **Warning threshold…** sits next to them. In narrow windows
  the pills make room; the same switches are in the settings.
- **Single or double click – as your desktop says.** Folders, drives, network locations and devices open with a
  **double click** by default, and with one click if your desktop explicitly uses single-click (KDE: *System Settings →
  Workspace Behavior → General Behavior*). You can also force it in `~/.config/drivedeck/settings.json` with
  `"click_mode": "double"` or `"single"`. *(Idea by Sadi58.)*
- **Adjustable "almost full" warning.** The pill **Warning threshold…** opens a small window with a slider (1 to 50 % free
  space, default 20 %) and a live preview. Bars turn orange at the threshold and red halfway from there to full; the
  change shows at once and the value is remembered. *(Idea by Sadi58.)*
- **Your PC's brand and model** under the name in the sidebar header, for example "CASPER NevoPRO NB" or
  "Lenovo ThinkPad X1 Carbon Gen 9", read from `/sys/class/dmi/id` without root. Self-built PCs that only report
  placeholders such as "To Be Filled By O.E.M." show the mainboard instead; without any usable value the header shows the
  item count as before. The item count moved to the tooltip. With the sidebar hidden, the model appears in the system
  card of the toolbar and in the inspector header. Prefer the item count? Turn off *Show the PC model instead of the
  item count* in the settings. *(Idea by Sadi58, [#6](https://github.com/elbecode-dev/DriveDeck/issues/6).)*
- **Info strip below the toolbar** for what would otherwise be hidden: live CPU, RAM and network on the left (with the
  system window frame, when neither the inspector nor the toolbar panel shows them) and the PC's brand and model on the
  right (when the sidebar, the inspector and the toolbar's system card are all not shown). Otherwise it takes no space.
  *(Idea by Sadi58, [#7](https://github.com/elbecode-dev/DriveDeck/issues/7).)*
- **Resizable side columns.** Drag the line between the sidebar or the inspector and the middle to make the column
  wider or narrower – handy for long drive names or a long PC model. A double click restores the standard width, and
  DriveDeck remembers your widths. The middle column always keeps enough room.
- **Settings in one place.** **Configure DriveDeck** in the toolbar (between *System Settings* and *About*), `Ctrl+,` or
  a right-click on the toolbar open one small dialog with everything that used to be spread over the ribbon, the "…" menu and the *About* window: the
  application name, "Always use the compact toolbar", monochrome (symbolic) toolbar icons, the **window buttons**
  (traffic lights or Plasma style, in the order set in KWin) and the **system window frame** (title bar, border and
  buttons from your KWin window decoration; takes effect after *Restart now*; the toolbar then sits directly under the
  KWin title bar, with the inspector toggle at its right end), which sections are shown, the live displays
  (CPU, RAM and network in the title bar or, with the system window frame, below the toolbar; drive temperature and drive activity on the cards – each can be switched off),
  the warning threshold and desktop notifications. `Esc` closes it; every control is reachable with Tab and has a
  screen-reader name.
- **Desktop notifications (optional).** When switched on in the settings, DriveDeck notifies you once per drive and
  session when a drive or mounted share falls below the warning threshold, or when a drive reports a SMART warning or
  failure (`notify-send`, or the desktop notification service over D-Bus). *Send test notification* checks that they
  arrive. They are off by default.
- **Unmount.** *Unmount* in a drive's right-click menu only logs the drive out and leaves it powered on, unlike
  *Safely remove*. It is not offered for system folders (`/`, `/boot`, `/home` …) or optical drives.
- **System information (HWiNFO-style).** The *System information* button opens a separate, freely resizable window
  (at least 820 × 580, remembers its size and whether it was maximized) with these categories: *Overview*, *CPU &
  Board* (model, family/model/stepping, microcode, caches, governor, socket, board, chipset, BIOS), *GPU & Display* (VRAM,
  driver and version, PCIe link, Wayland/X11, KWin, OpenGL, Vulkan), *Memory*, *Storage & buses* (NVMe/SATA controllers
  with their PCIe link, SATA links, USB host controllers and every USB device with its negotiated speed – 12 Mb/s,
  480 Mb/s, 5/10/20 Gb/s), *Sensors & fans* (all temperatures and fan speeds from `/sys/class/hwmon` plus NVIDIA via
  `nvidia-smi`, updated every 2 seconds with the minimum and maximum of the session; the mainboard card shows temperatures
  and fans side by side and whether the BIOS or `fancontrol` controls the fans – read-only, DriveDeck never changes fan
  speeds), *System & Drivers* and *Network*
  (the active connection with link speed, IPv4/IPv6 addresses, gateway, DNS servers and MAC address next to its adapter,
  and the **data usage** right now, this session, today, this week and this month – from `vnstat` once its database covers the
  period, otherwise from DriveDeck's own counter in `~/.local/share/drivedeck/net_usage.json`, which notices reboots through the
  kernel's boot ID). From 900 px of content width (the default window size) the cards sit side by side in pairs of equal height; lists and tables
  span the full width. `Ctrl+F` searches all categories at once and shows the
  number of hits next to each category; a click on any row (or Enter on the row chosen with the arrow keys) copies it.
  `Esc` clears the search, then closes the window. The CPU socket is derived from the chipset or the CPU family without
  root (for example "AM4 (derived from the X570 chipset)"); exact RAM slot details still need *Read slot details
  (administrator)*, which runs `dmidecode` through `pkexec`. *Copy specs* copies a short summary for a forum post;
  *Export full report…* saves everything as text or JSON, always with English labels.


- **Disk health that works with USB drives.** Many USB enclosures need a special mode before they report SMART data.
  DriveDeck tries the usual ones for you (SAT, then several NVMe bridge types), asks for your password **only once**
  when root rights are needed, and explains clearly when an enclosure simply does not pass SMART through.
- **Use it with the keyboard.** The arrow keys move through **everything**: folders, drives, network locations,
  printers and devices, and the sidebar. **Left** in the first column jumps into the sidebar, **Right** on a pinned folder (or
  **Tab**) comes back. In the sidebar **Right** unfolds a folder and then goes to its first sub-folder, **Left** folds it
  again or jumps to the parent folder. **Enter** opens, **Space** unfolds, **Home**/**End** jump to the first/last entry,
  **F5** refreshes, **Esc** clears the selection and **Ctrl+C** copies the path.
- **Only one window at a time.** Starting the program a second time simply brings the existing window to the front.
- **Correct name and icon in the task bar.** On Wayland the window now shows its real icon and name instead of
  "python3".
- **Live read/write graph per drive.** Every drive card shows a small graph of the last minute: green is reading,
  yellow is writing. Next to it the current read (▼) and write (▲) speed is shown as numbers, e.g. `450 KB/s` or
  `12.4 MB/s`. (Needs NumPy; without it graph and numbers are simply not shown.)
- **"Almost full" warning.** When less than 20 % is free (adjustable, see above), the bar and the ring turn red and the card
  gets a badge such as "⚠ 90 %".
- **Disk temperature.** Each drive card shows its current temperature in a small chip (it turns amber and red when
  the disk gets too warm). It is read from the system's sensors, so it works for NVMe drives out of the box. For SATA
  drives load the kernel module once with `sudo modprobe drivetemp`. USB enclosures usually pass the temperature on only
  through `smartctl`, and that needs **administrator rights** (the SMART dialog asks for them once). DriveDeck never asks
  for a password in the background, so such cards show no chip unless `smartctl` may run without root on your system
  (an advanced setup, see the smartmontools documentation). If it can, the chip appears automatically.
- **Straight to the right settings.** On the cards under *Printers and devices*, **double-click** (or one click, see *Single or double click*; or right-click →
  *Open settings*) a game controller, keyboard, mouse, touchpad or drawing tablet and the matching System Settings page
  opens right away. Printers still open their properties on double-click.
- **Ink levels at a glance.** A printer card now shows a small bar for each ink cartridge in its own colour, so you no
  longer need *Properties* to see how much is left. Hover it for the exact percentages.
- **Quick access – pin your favourite folders.** A pane on the left (inspired by the Windows Explorer) keeps the
  folders you use most. Right-click any folder or drive card and choose *Pin to Quick access*, press **+**, or just
  drag a folder from Dolphin onto the pane. Click opens it, the little pin removes it again, right-click lets you
  reorder. Below it, **This PC** shows your drives as a tree: click a drive or folder to unfold it, double-click to open it
  in Dolphin, and pin any folder you find. You can hide the pane with the *Quick access* pill above the drives.
- **For tinkerers:** the user interface can be exported to a file and loaded from there, which makes it easy to edit
  with syntax colours (see [Developer notes](#-developer-notes)).

</details>

### 💡 Good to know

- DriveDeck **does not contact the internet on its own.** The update check inherited from Fenestra was never active
  in this fork and was removed in 2.5.1; new versions are announced on the
  [releases page](https://github.com/elbecode-dev/DriveDeck/releases). Network traffic only happens for things you
  set up or use: the network shares and printers you added (reachability checks in your local network) and printer
  discovery (Avahi). One exception: on Arch-based systems with `pacman-contrib` installed, DriveDeck runs
  `checkupdates` at start and every two hours for the package update count in the toolbar, and `checkupdates`
  downloads the package databases from your configured mirrors. The interface itself refuses to load
  anything from the network, so a drive, share or printer name containing web links cannot make it connect anywhere.
- **All 13 languages are complete again:** the texts added by this fork are translated into German, Spanish, French,
  Italian, Japanese, Dutch, Polish, Brazilian Portuguese, Russian, Turkish and Simplified and Traditional Chinese.
  Apart from German they were translated with AI help and not yet reviewed by native speakers – corrections to the
  files in `locale/` are very welcome.
- Programs started from DriveDeck (Terminal, System monitor, Dolphin, …) run completely on their own and no longer
  hang under DriveDeck in the process tree.
- The program gives unused memory back to the system after heavy work (opening the System information window, minimising).
- Unused leftover code was removed.

---

## 📜 Release history

<details>
<summary>Newest first, each version in one or two lines (click to expand). Every change in detail is in the <a href="CHANGELOG.md">CHANGELOG</a>.</summary>

<br>

Newest first. Each version in one or two lines; every change in detail is in the [CHANGELOG](CHANGELOG.md).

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

The current release: a new application icon (an open folder with three drives and their usage bars), an installer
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

</details>

---

## 📦 Requirements

- **KDE Plasma 6** (Wayland, same as the original)
- **Python 3** with **PyQt6** (QtQml, QtQuick) and **Kirigami** and `qqc2-desktop-style`
- the Qt Quick modules Controls, Layouts, Shapes, Effects and Dialogs (on Debian and Ubuntu these are separate
  `qml6-module-…` packages; the installer checks them)
- `lsblk` and `udevadm` (almost every Linux system has them)

Optional tools switch on extra features:

| Tool | Feature |
|---|---|
| `smartctl` / udisks2 | Disk health |
| `smbclient` | Finding and adding network shares |
| `udisksctl` | Mounting, unmounting and safely removing drives |
| `lpstat`, `ipptool`, `avahi-browse` | Printer status and ink levels |
| `konsole` | "Open in terminal", Terminal button |
| `plasma-systemmonitor` / `btop` / `htop` | System monitor button |
| `filelight` / `baobab` / `ncdu` | "Analyze storage" |
| `lspci`, `lscpu`, `nvidia-smi`, `glxinfo`, `vulkaninfo`, `pactl` | Details in *System information* |
| `dmidecode` + `pkexec` | RAM slots and CPU socket in *System information* |
| NumPy (`python-numpy`) | Live read/write graph on the drive cards |
| `inter-font` + `ttf-jetbrains-mono` (Arch/CachyOS), `fonts-inter` + `fonts-jetbrains-mono` (Debian/Ubuntu) | Optimal typography: Inter for the interface, JetBrains Mono for live values (both under the SIL Open Font License; nothing is bundled, without them the system font is used) |

---

## 🚀 Install

The program installs for your user only. The installer checks every requirement above and, on Arch/CachyOS, Fedora and
Debian/Ubuntu, offers to install the missing packages for you (it asks for your `sudo` password once, and only if you
agree). It can also switch on the CUPS and Avahi services so that printers show up.

```bash
git clone https://github.com/elbecode-dev/DriveDeck.git
cd DriveDeck
bash install.sh
```

Options: `--yes` installs missing packages without asking, `--no-deps` skips package installation (and the extras below),
`--no-desktop-icon` skips the desktop shortcut, `--no-extras` skips the optional extras. Package names were checked on
Arch/CachyOS; on Fedora and Debian/Ubuntu a wrong name only means that one package is skipped.

**Optional extras.** At the end, and only when you run the installer in a terminal, it offers two extras. Both default
to *no*: pressing Enter skips them, and DriveDeck works fully without them.

- **vnstat** keeps network statistics across reboots; DriveDeck then takes today, this week and this month from it.
  On *y* the installer installs it (pacman, dnf, apt or zypper), runs `sudo systemctl enable --now vnstat` and
  registers the interface of the default route (`sudo vnstat --add -i <interface>`).
- **lm_sensors** finds the sensor chips of many mainboards and memory modules. On *y* the installer installs it and
  runs `sudo sensors-detect --auto`; new drivers are loaded at the next restart at the latest.
- **fancontrol** is never set up automatically. For your own fan curve, run `sudo pwmconfig` once and then
  `sudo systemctl enable --now fancontrol`; DriveDeck then shows "fancontrol active" (it only reads the fan state).

The program then appears as **DriveDeck** in your application menu (and on the desktop unless you use
`bash install.sh --no-desktop-icon`).

To remove it again: `bash uninstall.sh` (keeps your settings) or `bash uninstall.sh --purge` (removes everything).

**Updating:** pull the latest version and run `bash install.sh` again.

**If the installer says PyQt6 is missing although it is installed,** it now explains the cause: usually a `python3`
that is not the system Python (conda, pyenv, venv) or PyQt6 files from another source that Python cannot load. Reinstall
PyQt6 from your distribution (for example `sudo apt install --reinstall python3-pyqt6 python3-pyqt6.qtquick`).

---

## 🚧 Known limitations

- Drive temperature of USB enclosures needs administrator rights (see *Disk temperature* under *All features in detail*), so those cards show no
  temperature chip. *Read SMART…* in the inspector (one password prompt) shows their temperature and SMART values.
- Tested on KDE Plasma 6 (CachyOS) with a Btrfs system disk and an NVIDIA GPU. Other setups should work, but have not been
  tested by the fork maintainer. This includes AMD/Intel graphics and Wi-Fi details in the *System information* window
  and the administrator prompt for the RAM slot details.
- Installation and start on Fedora and Debian were checked in containers, offscreen and with invented drives, not on a
  real desktop there. Ubuntu was not checked.
- The automated tests cover the functions, the translations, the installer and an offscreen start of the window. Layout,
  contrast and behaviour on a real KDE Plasma desktop are still checked by hand; see [audits.md](audits.md).

---

## 🔧 Developer notes

```bash
# Run directly from the source folder
python3 drivedeck.py

# Export the user interface (QML) to a file, edit it, and run from the file
python3 drivedeck.py --dump-qml > drivedeck.qml
DRIVEDECK_QML=drivedeck.qml python3 drivedeck.py

# Allow several windows at once (for testing)
DRIVEDECK_MULTI=1 python3 drivedeck.py

# Print how long each startup step took (after the first frame)
DRIVEDECK_PROFILE=1 python3 drivedeck.py

# Run the tests (offscreen, nothing real is read or started; see tests/README.md)
python3 -m unittest discover -s tests

# Take the README screenshots again (invented drives, offscreen)
python3 tools/make_screenshots.py
```

Bug reports and pull requests are welcome. If you find a problem, please include the terminal output of
`python3 drivedeck.py`.

Quality audits (stress, performance, code and UI) and what they found are summarised in [audits.md](audits.md).

---

## 🙏 Credits and licence

- Original project: **naykkalak** – [fenestra-ce-pc](https://github.com/naykkalak/fenestra-ce-pc)
- Icon sets and design ideas as credited in the original project (Fluent UI System Icons by Microsoft, MIT licence;
  Windows Modern for KDE Plasma 6 by Jeysef; Win11OS-kde by yeyushengfan258). These are **not** bundled with the
  program unless the original project bundles them.
- DriveDeck (fork changes, new features, name and icon): Christian, 2026
- Thanks to **3Shadow3S** for the PyQt6 file-name diagnosis behind the installer hint ([#3](https://github.com/elbecode-dev/DriveDeck/issues/3)).
- Thanks to **Sadi58** for the settings ideas in 2.5.0 – monochrome toolbar icons and switchable live displays ([#4](https://github.com/elbecode-dev/DriveDeck/issues/4)) –, the window button styles, system window frame and *Configure DriveDeck* in the toolbar ([#5](https://github.com/elbecode-dev/DriveDeck/issues/5)), the PC brand and model in the sidebar ([#6](https://github.com/elbecode-dev/DriveDeck/issues/6)), the info strip below the toolbar ([#7](https://github.com/elbecode-dev/DriveDeck/issues/7)), the drive details in Properties ([#8](https://github.com/elbecode-dev/DriveDeck/issues/8)), and earlier for the click mode and the warning threshold.

## 🤖 AI assistance

The changes in this fork were developed by Christian with the help of AI assistants
(Claude by Anthropic and Gemini by Google). The code was reviewed and tested by hand on
KDE Plasma 6, but as with any software, bugs are possible. Bug reports are welcome.

Licensed under the **GNU General Public Licence v3.0 or later** (see `COPYING`), the same as the original.
This project is **not affiliated with Microsoft** or with the original author.

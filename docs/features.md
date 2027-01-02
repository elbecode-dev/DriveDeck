# 📖 DriveDeck in detail

Everything DriveDeck can do, plainly and completely. For the short and cheerful version, see the [README](../README.md).

[Features](#features) · [Good to know](#good-to-know) · [Requirements](#requirements) · [Installer options](#installer-options) · [Known limitations](#known-limitations)

## Features

- **Unmounted drives are now visible.** A second hard disk, a Windows partition or a USB stick that was not opened
  automatically shows up as a card marked "Not mounted". **Double-click it** (or right-click → *Mount*) and it is
  connected and opened. The same works in the sidebar. Tiny system partitions (boot, recovery, swap, encrypted) are hidden on purpose.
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
- **Quick start (optional).** With *Keep running in the background* in the settings, closing only hides the window and the next start
  shows it again at once. It is off by default and keeps about 100 MB of memory in use; regular queries and notifications pause
  while the window is hidden. `Ctrl+Q` quits completely.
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
- **Color themes.** In the settings, choose *System*, *Light* or *Dark* and one of the themes *Aurora*, *Ocean*, *Forest*,
  *Amber*, *Rose* or *Desktop* (the accent color of Plasma). "System" with "Desktop" is the default and follows Plasma completely.
  The choice only affects DriveDeck, never your system settings.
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
  with syntax colours (see *For developers* in the [README](../README.md#-lend-a-hand)).

## Good to know

- DriveDeck **does not contact the internet on its own.** The update check inherited from Fenestra was never active
  in this fork and was removed in 2.5.1; new versions are announced on the
  [releases page](https://github.com/elbecode-dev/DriveDeck/releases). Network traffic only happens for things you
  set up or use: the network shares and printers you added (reachability checks in your local network) and printer
  discovery (Avahi). One exception: on Arch-based systems with `pacman-contrib` installed, DriveDeck runs
  `checkupdates` at start and, while its window is visible, every two hours for the package update count in the toolbar, and `checkupdates`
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

## Requirements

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

## Installer options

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

## Known limitations

- Drive temperature of USB enclosures needs administrator rights (see *Disk temperature* above), so those cards show no
  temperature chip. *Read SMART…* in the inspector (one password prompt) shows their temperature and SMART values.
- Tested on KDE Plasma 6 (CachyOS) with a Btrfs system disk and an NVIDIA GPU. Other setups should work, but have not been
  tested by the fork maintainer. This includes AMD/Intel graphics and Wi-Fi details in the *System information* window
  and the administrator prompt for the RAM slot details.
- Installation and start on Fedora and Debian were checked in containers, offscreen and with invented drives, not on a
  real desktop there. Ubuntu was not checked.
- The automated tests cover the functions, the translations, the installer and an offscreen start of the window. Layout,
  contrast and behaviour on a real KDE Plasma desktop are still checked by hand; see [audits.md](../audits.md).

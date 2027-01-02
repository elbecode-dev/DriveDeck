<div align="center">

**English** · [Deutsch](README.de.md)

<img src="docs/art/banner-en.svg" width="100%" alt="DriveDeck: a hard disk with reading glasses, a speedy NVMe drive and a hopping USB stick. Where did all the space go? Let's ask the drives.">

<br><br>

[![Latest release](https://img.shields.io/github/v/release/elbecode-dev/DriveDeck?style=flat-square&label=Release&color=28a745)](https://github.com/elbecode-dev/DriveDeck/releases/latest)
![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-2a56d8?style=flat-square)
![Platform: KDE Plasma 6](https://img.shields.io/badge/Made_for-KDE_Plasma_6-1d99f3?style=flat-square&logo=kde&logoColor=white)
![Made with Python, PyQt6 and Kirigami](https://img.shields.io/badge/Made_with-Python_%2B_PyQt6_%2B_Kirigami-cf5a22?style=flat-square)
[![A fork of Fenestra](https://img.shields.io/badge/Fork_of-naykkalak%2Ffenestra--ce--pc-555555?style=flat-square)](https://github.com/naykkalak/fenestra-ce-pc)
[![Buy me a coffee](https://img.shields.io/badge/Buy_me_a_coffee-ffdd00?style=flat-square&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/elbecode)
[![Website](https://img.shields.io/badge/Web-www.elbecode.dev-22b8cf?style=flat-square)](https://www.elbecode.dev)

[**Install**](#-install) · [**Look around**](#-a-little-house-tour) · [**What's new**](#-freshly-painted) · [**Is it safe?**](#-a-drive-manager-with-manners) · [**Questions**](#-frequently-asked) · [**Coffee?**](#-coffee-for-the-night-shift)

</div>

## 👋 Hi there!

You bought the big drive. "That will last *forever*," you said. That was in spring.

**DriveDeck shows you what is plugged in, how full it is and how it is feeling.** Drives, folders, network shares, printers and everything humming inside your computer: all in one window, in the colors of your own Plasma theme. Like "This PC" from that *other* operating system, except that it lives on KDE Plasma and has better manners.

<div align="center">
<img src="docs/images/en/hero.webp" width="900" alt="The main window, half in a dark and half in a light theme, with a drive selected and its details and SMART health on the right"><br>
<sub>Night owl or early bird? DriveDeck wears whatever your desktop is wearing.</sub>
</div>

> [!NOTE]
> **DriveDeck is a fork of [Fenestra "This PC"](https://github.com/naykkalak/fenestra-ce-pc) by [naykkalak](https://github.com/naykkalak).** The original idea, design and code are their work, and without it there would be nothing here to look at. We moved in with version 1.1, fixed the plumbing, repainted the walls and kept adding rooms.

## 💾 Meet the residents

<div align="center">
<img src="docs/art/drives.svg" width="460" alt="Platti the hard disk with glasses, Flitzi the NVMe drive with a headband and Stecki the orange USB stick">
</div>

| **Platti**, hard disk | **Flitzi**, NVMe drive | **Stecki**, USB stick |
|:---:|:---:|:---:|
| Has seen it all and still has it somewhere. Needs a moment to spin up. Please don't shake. | Finished before you clicked. Runs a little warm, but calls it "being passionate". | Always on the road. Knows every coat pocket and at least two washing machines. |

And because we are among friends here, the first law of USB:

<div align="center">
<img src="docs/art/usb-en.svg" width="760" alt="Stecki tries to plug in: attempt 1, nope. Attempt 2, also nope. Attempt 3 fits, the same way round as attempt 1.">
</div>

DriveDeck can't help with the plugging in. With everything after that, it can.

## 🏠 A little house tour

| | |
|:---:|:---:|
| <img src="docs/images/en/drives.webp" alt="Drive cards with usage bar, temperature, read and write speed and a live graph"> | <img src="docs/images/en/smart.webp" alt="SMART health with wear, power-on time, data written and self-test"> |
| **The shelf: Drives**<br>How full, how warm, how busy. Drives that aren't mounted show up too: a double click wakes them. | **The doctor's office: SMART health**<br>Wear, hours, errors and a clear verdict. Internal drives get their check-up without a password. |
| <img src="docs/images/en/folders.webp" alt="Folders, a printer, a keyboard and a game controller as cards"> | <a href="docs/images/specs-overview.webp"><img src="docs/images/tour-overview.webp" alt="System information: overview with processor, graphics card, mainboard and memory"></a> |
| **The hallway: Folders, printers & friends**<br>Your folders, your gamepad, and the printer. It says it is ready. We are only passing that on. | **The engine room: System information**<br>What is in this box, anyway? One click copies your specs for the forum, before somebody asks. |
| <a href="docs/images/specs-sensors.webp"><img src="docs/images/tour-sensors.webp" alt="Temperatures and fan speeds with minimum and maximum"></a> | <a href="docs/images/specs-storage.webp"><img src="docs/images/tour-storage.webp" alt="NVMe drives with PCIe link, controllers and USB devices with their speed"></a> |
| **The weather station: Sensors & fans**<br>Today mostly 46 °C, with a light breeze from fan 3. | **The cable drawer: Storage & buses**<br>Every USB device with its real speed. So *that* is why the copy takes all evening. |
| <a href="docs/images/specs-gpu.webp"><img src="docs/images/tour-gpu.webp" alt="Graphics card with memory, clock, driver, OpenGL and Vulkan, plus the connected display"></a> | <a href="docs/images/specs-net.webp"><img src="docs/images/tour-net.webp" alt="Active connection, network adapter and data usage"></a> |
| **The art studio: GPU & display**<br>Memory, clocks, driver, Vulkan. All the numbers you need for showing off. | **The mailbox: Network**<br>Connection, adapter and how much has come through the slot today, this week and this month. |

**And a few more nice touches:**

- 🌐 **The neighbors:** add a shared folder from your NAS or another computer without touching a terminal. The password goes into KWallet, not onto a sticky note.
- 📌 **Quick access:** pin your favorite folders to the sidebar, or simply drag them over from Dolphin.
- 🖋️ **Ink levels on the card:** find out *before* the job application that cyan is empty.
- 📈 **Live graphs:** they glide instead of hop, and need about a third less processor time since 3.1.3.
- 🌍 **13 languages:** most of them translated with AI help. If yours sounds funny in the wrong way, [tell us](https://github.com/elbecode-dev/DriveDeck/issues).

Every single feature, soberly explained, is in [DriveDeck in detail](docs/features.md).

### 🌶️ How full is too full?

<div align="center">
<img src="docs/images/en/warning.webp" width="562" alt="Small window with a slider for the warning threshold and a preview of the usage bar">
</div>

Some people get nervous at 50 %. Others call 3 GB free "plenty". Set the slider to your personal pain threshold: below it, the bars turn orange, and shortly before the end they turn red. *(Idea by Sadi58.)*

### 🎛️ Arrange the furniture

<div align="center">
<img src="docs/images/en/compact.webp" width="640" alt="Narrow window with a compact toolbar"><br>
<sub>Pulls in its tummy: in a small window the toolbar turns into icons.</sub>

| Settings | Properties |
|:---:|:---:|
| <img src="docs/images/en/settings.webp" width="300" alt="The settings dialog"> | <img src="docs/images/en/properties.webp" width="340" alt="Properties of a drive with usage ring and SMART values"> |
| Traffic lights or Plasma buttons, glass or KWin frame, and a name of your choice. | The full file on a drive. The serial number stays hidden until you click the eye. |

</div>

### 🎨 A fresh coat of paint

<div align="center">
<img src="docs/images/en/themes.webp" width="820" alt="The main window in four color themes: Aurora, Forest, Amber and Rose"><br>
<sub>Aurora, Forest, Amber and Rose. Painting takes one click, nothing drips, and the neighbors (your other programs) keep their colors.</sub>
</div>

### ☀️ For people who open the curtains

<div align="center">
<img src="docs/images/en/light.webp" width="820" alt="The main window in the light Breeze theme"><br>
<sub>The drives and devices in these pictures of the main window are invented. No real USB stick was photographed without its consent.</sub>
</div>

## 🆕 Freshly painted

**3.3.0** is the current version:

- ⚡ **DriveDeck can nap now:** switch on "Keep running in the background" in the settings, and the window is back before your finger leaves the mouse button. Off by default, because 100 MB of memory is a big pillow.
- 🚀 **No more morning grogginess:** the first start after an update is as fast as any other.

<details>
<summary><b>What happened before that</b></summary>

<br>

- **3.2.0** brought the paint box with its color themes and a new "About" dialog.
- **3.1.4** taught the sidebar to listen: drives can be mounted and unmounted there too.
- **3.1.3** started faster, needed about a third less processor time and cured the live graphs of their hiccups.
- **3.1.2** gave the warning threshold its own small window.
- **3.1.1** fixed 20 bugs from a big audit, including safer removal of drives with several partitions, and made everything reachable by keyboard.
- **3.1.0** gave the system information its glass look.
- **3.0.0** was the big redesign: glass cards, glowing usage bars, gliding graphs.

</details>

More to read: [release history](docs/history.md) for the short version, [changelog](CHANGELOG.md) for people who also read the terms and conditions.

## 📦 Install

You need KDE Plasma 6. The installer takes care of the rest, and asks before it installs any packages:

```bash
git clone https://github.com/elbecode-dev/DriveDeck.git
cd DriveDeck
bash install.sh
```

You will then find **DriveDeck** in your application menu. It is installed for your user only.

| You run | How well we know it |
|---|---|
| CachyOS, Arch | This is home. DriveDeck is built and used here every day. |
| Fedora, Debian | The installer and the tests run there automatically, but without a real desktop. |
| Ubuntu | The installer knows the package names, but we haven't tried it. Be brave and report back! |

| I want to … | Then … |
|---|---|
| **update** | run `git pull`, then `bash install.sh` again, and restart DriveDeck |
| **have no desktop icon** | add `--no-desktop-icon` |
| **say goodbye** | run `bash uninstall.sh`. Your settings stay, in case you miss us. |
| **say goodbye, and mean it** | run `bash uninstall.sh --purge`. No hard feelings! |

<details>
<summary>🧰 Optional helpers, and what they add</summary>

<br>

DriveDeck runs without them. If a tool is missing, only its feature is missing.

| Tool | What for |
|---|---|
| `smartctl`, udisks2 | Drive health |
| `udisksctl` | Mounting, unmounting and safely removing drives |
| `smbclient` | Finding and adding network shares |
| `lpstat`, `ipptool`, `avahi-browse` | Printer status and ink levels |
| NumPy | The live read/write graph on the drive cards |
| `filelight`, `baobab` or `ncdu` | "Analyze storage" |
| `vnstat` | Data usage that survives a reboot |
| `lm_sensors` | More sensors on many mainboards |

The complete list, all installer options and help when PyQt6 is acting up are in [DriveDeck in detail](docs/features.md#requirements).

</details>

## 🤝 A drive manager with manners

Your drives hold your whole life, from tax returns to cat pictures. So these are the house rules:

- **Waving goodbye properly.** "Safely remove" unmounts every partition of the drive first. "You can still unplug it" only appears when nothing on it is in use.
- **Ask first.** An SSD trim only starts after your yes, and jobs that need administrator rights go through your desktop's password prompt.
- **No password ambush.** DriveDeck never asks for a password in the background, only when you start something that needs one.
- **Look, don't touch.** Fan speeds are only read. We leave your fan curve to you.
- **Nobody phones home.** No account, no ads, no tracking.

<details>
<summary>🔍 For the curious: when does DriveDeck use the network?</summary>

<br>

- For the network shares and printers you added, and to look for printers in your local network (Avahi).
- On Arch-based systems with `pacman-contrib`, it runs `checkupdates` at start and, while its window is visible, every two hours to count package updates. That downloads the package databases from the mirrors you configured.
- That's it. DriveDeck does not even look for its own updates, and the interface refuses to load anything from the network.

</details>

One honest word: a green "Good" from SMART is not a backup. Drives sometimes leave without saying goodbye.

## 💬 Frequently asked

**Will this give me more space?**<br>
No, but you will know exactly where you don't have any. The "Storage" button opens Filelight, which shows you the culprits.

**Is this a file manager?**<br>
No. A double click opens your folders in the file manager you already use. DriveDeck is the entrance hall, not the whole house.

**Why does my USB drive show no temperature?**<br>
Most USB enclosures only reveal it to an administrator. Select the drive and click *Read SMART…*; one password later you know more.

**Does it run on GNOME?**<br>
It is made for KDE Plasma 6, and that is the only place where we test it.

**Does it keep running when I close it?**<br>
Only if you want it to. Normally, closed is closed. With "Keep running in the background" in the settings, DriveDeck just takes a nap behind the curtain: it opens again at once, but keeps about 100 MB of memory as a pillow. <kbd>Ctrl</kbd>+<kbd>Q</kbd> sends it home for good.

**Does it help me plug in USB sticks the right way round?**<br>
We are engineers, not magicians.

## ⌨️ For keyboard people

| Keys | Action |
|---|---|
| Arrow keys | Stroll through everything, including the sidebar |
| <kbd>Enter</kbd> · <kbd>Space</kbd> | Open · unfold |
| <kbd>Menu</kbd> or <kbd>Shift</kbd>+<kbd>F10</kbd> | Context menu |
| <kbd>F5</kbd> | Refresh |
| <kbd>Ctrl</kbd>+<kbd>C</kbd> | Copy the path of the selected item |
| <kbd>Ctrl</kbd>+<kbd>I</kbd> | Show or hide the inspector on the right |
| <kbd>Ctrl</kbd>+<kbd>F</kbd> | Search in the system information |
| <kbd>Ctrl</kbd>+<kbd>,</kbd> | Settings |
| <kbd>Ctrl</kbd>+<kbd>Q</kbd> | Quit, really |
| <kbd>Esc</kbd> | Clear the selection, close the dialog, take a deep breath |

## 🛠️ Lend a hand

Found a bug or have an idea? [Open an issue](https://github.com/elbecode-dev/DriveDeck/issues), in English or German. Quite a few features here started exactly that way. For bugs, the terminal output of `python3 drivedeck.py` helps a lot.

<details>
<summary>For developers</summary>

<br>

The whole program is one file, `drivedeck.py`. Yes, really.

```bash
python3 drivedeck.py                                  # run from the source folder
DRIVEDECK_MULTI=1 python3 drivedeck.py                # allow several windows at once
DRIVEDECK_PROFILE=1 python3 drivedeck.py              # print how long each start-up step took
python3 -m unittest discover -s tests                 # all tests, offscreen and with invented drives
python3 tools/make_screenshots.py                     # take the pictures of the main window again

python3 drivedeck.py --dump-qml > drivedeck.qml       # export the interface …
DRIVEDECK_QML=drivedeck.qml python3 drivedeck.py      # … and run with your edited copy
```

| Path | What it is |
|---|---|
| `drivedeck.py` | Program and interface (QML) |
| `locale/` | Translations. Corrections by native speakers are very welcome! |
| `tests/` | Tests and the invented computer they run on, see [tests/README.md](tests/README.md) |
| `docs/` | Pictures, [all features](docs/features.md) and the [release history](docs/history.md) |
| [`audits.md`](audits.md) | What we found when we looked very closely |

</details>

## ☕ Coffee for the night shift

<a href="https://buymeacoffee.com/elbecode"><img src="docs/art/coffee-qr.webp" align="right" width="170" alt="QR code to buymeacoffee.com/elbecode with a smiling coffee cup in the middle"></a>

DriveDeck is free and stays free: no premium version, no locked rooms in the house. It is built by one person after work, and Flitzi is the only one here who runs without caffeine.

If DriveDeck makes you smile or has saved your evening, you can [**buy me a coffee**](https://buymeacoffee.com/elbecode). Your phone knows the way too: just scan the code.

No coffee to spare? A ⭐ or a kind word in an [issue](https://github.com/elbecode-dev/DriveDeck/issues) warms the heart just as well.

<br clear="right">

## 💙 Credits

- **[naykkalak](https://github.com/naykkalak)** wrote [Fenestra "This PC"](https://github.com/naykkalak/fenestra-ce-pc), the foundation of this house. Icon sets and design ideas are credited there: Fluent UI System Icons (Microsoft, MIT), Windows Modern for KDE Plasma 6 (Jeysef) and Win11OS-kde (yeyushengfan258).
- **Sadi58** is our unofficial idea department: click mode, warning threshold, window buttons, system window frame, PC model, info strip, drive details and more ([#4](https://github.com/elbecode-dev/DriveDeck/issues/4), [#5](https://github.com/elbecode-dev/DriveDeck/issues/5), [#6](https://github.com/elbecode-dev/DriveDeck/issues/6), [#7](https://github.com/elbecode-dev/DriveDeck/issues/7), [#8](https://github.com/elbecode-dev/DriveDeck/issues/8), [#9](https://github.com/elbecode-dev/DriveDeck/issues/9)).
- **3Shadow3S** tracked down why PyQt6 sometimes hides from the installer ([#3](https://github.com/elbecode-dev/DriveDeck/issues/3)).
- **DriveDeck** is built by **Christian** ([elbecode-dev](https://github.com/elbecode-dev)) with the help of AI assistants (Claude by Anthropic and Gemini by Google), and tried out by hand on KDE Plasma 6.

<div align="center">

<br>

**Thanks for stopping by! Please remove yourself safely.**

<sub>© naykkalak (Fenestra "This PC") · © 2026 Christian (elbecode-dev) · <a href="COPYING">GPL-3.0-or-later</a><br>Not affiliated with Microsoft or with the original author.</sub>

</div>

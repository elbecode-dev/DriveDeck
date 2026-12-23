# Audits – DriveDeck

Summary of the quality audits run on DriveDeck during the 2.0.0 release-candidate phase (rc1 to rc4) and after the
2.0.0 release (5e–5o): what was tested,
what was found, what was changed, and what could **not** be verified. Line numbers refer to `drivedeck.py` at the time of
the audit and move with every edit.

Status legend: ✅ fixed · ⏳ open · ➖ intentionally left as is

---

## 0. Static Type, Null-Safety & Launcher Audit (rc1–rc2)

**Goal:** eliminate static type errors, protect background telemetry against unexpected `None`/sensor failures, and harden desktop launcher integration.

| # | Finding | Status | Change |
|---|---------|--------|--------|
| 1 | **87 Pyright errors** across the Python backend (untyped module states, missing return annotations, dynamic attributes on Qt roots, optional `NumPy` imports). | ✅ | Reduced `pyright` issues from **87 to 0** (Standard Mode) via explicit typing, `HAS_NUMPY` guards, and `cast(QWindow, ...)`. |
| 2 | **SMART worker thread crash** when `smartctl` variants returned `None` on `stdout`. | ✅ | Added explicit `r.stdout` null-guards; failed queries return a localized fallback message instead of aborting the thread. |
| 3 | **Single-sensor failure aborting temperature loop:** an unreadable sensor on one disk stopped evaluation for subsequent drives. | ✅ | Isolated per-drive assignments inside local `try` blocks during sensor polling. |
| 4 | **Qt singleton null-safety:** `rootContext()`, `clipboard()`, `primaryScreen()`, `styleHints()`, and `nextPendingConnection()` could return `None` during display transitions. | ✅ | Guarded all singleton calls with safe helpers (e.g., `_in_zwischenablage()`). |
| 5 | **Launcher sync & rapid renames:** custom names missed desktop `.desktop` copies, were overridden by `Name[xx]=`, raced on rapid edits, or tried writing to `/usr` on system-wide installs. | ✅ | Queue-serialised launcher updates (with resume on interrupted exit), stripped `Name[xx]=`, synced all `drivedeck*.desktop` shortcuts, created local overrides under `~/.local/share/applications/` for `/usr` installs, and refreshed `kbuildsycoca6`. |
| 6 | **Version precedence & dialog overflow:** release candidates did not rank strictly above beta builds; long mount/device strings clipped at higher font scales. | ✅ | Fixed release ordering (`alpha < beta < rc < final`) and enforced `Text.ElideRight` with full hover tooltips in properties dialogs. |

---

## 1. Chaos / stress audit (rc3)

**Goal:** break the program with rage-clicking, hung or vanishing devices, extreme scaling, corrupted state and abrupt exits.

| # | Finding | Status | Change |
|---|---------|--------|--------|
| 1 | **Lost saves.** `schreibe_atomar()` used one shared `.tmp` file; simultaneous writers made saves fail (908 of 2400 in the stress test). | ✅ | Unique temp file per write (`tempfile.mkstemp`) plus a lock, `fsync`, `os.replace`, cleanup on error. |
| 2 | **Leftover temp files** after a hard abort (`kill -9`). | ✅ | `alte_temp_dateien_entfernen()` removes stale `.tmp` files at the next start. |
| 3 | **Rage-clicking** a launcher spawned dozens of processes (file manager, terminal, …). | ✅ | `lancer()` ignores an identical launch within 1 s. |
| 4 | **Check-then-act races** on "already running" sets (usage probe, SMART temperature, TRIM): two threads could pile up on the same dead mount or disk. | ✅ | Locks `_USAGE_SPERRE`, `_TEMP_SMART_SPERRE`, `_TRIM_SPERRE`. |
| 5 | **Trash scan** time limit did not apply while reading very large sub-folders. | ✅ | The limit is checked every 500 entries inside sub-folders too. |

**Results after the fixes**
- 2400 concurrent writes: 0 errors.
- 15 × `kill -9` during writes: 0 corrupt files; orphaned temp files cleaned at the next start.
- 4000 clicks per run on the UI: no QML warnings.

**Incident.** An early version of the test harness launched real Dolphin, Filelight and Konsole through `lancer()` and
brought the desktop session down (dbus-broker died). Since then every harness stubs `lancer` and blocks all launching
subprocesses (`pkexec`, `udisksctl`, `umount`, `eject`, `lp`, `lpoptions`, `fstrim`, `kwallet-query`, `smbclient`,
`update-desktop-database`, `kbuildsycoca6`). The log line
`dbus-broker-launch: Ignoring duplicate name 'org.freedesktop.FileManager1'` that showed up in the crash log is unrelated:
several file managers (nemo, dolphin, generic) ship a service file for the same name.

---

## 2. Performance and memory audit (rc3)

**Method:** `QT_QPA_PLATFORM=offscreen` harness, process and CPU sampling, and `qmlprofiler` (enabled for PyQt through
`QQmlDebuggingEnabler::enableDebugging` via `ctypes` and a wrapper script, trace parsed with the profiler plugin script).
The standalone report is in `profiler/reports/` (not part of the repository).

**Measured**
- Idle CPU: about **1.2 %**.
- Memory: **no leak** over the test runs; no rendering jank in the profile.
- At start the QML engine created roughly 330 `MenuItem` and 490 `Label` objects, mostly from context menus that were built eagerly.

| # | Finding | Status | Change |
|---|---------|--------|--------|
| 1 | `lpstat -v` ran a second time in every printer cycle (about 11 extra processes per minute). | ✅ | Output cached for 10 s (`_LPSTAT_V`) and shared by `list_printers()` and `cartes_scanners()`. |
| 2 | `xdg-user-dir` queried twice per folder type at start. | ✅ | Memoised once per type (`_XDG_DIRS`). |
| 3 | 7 context menus built eagerly (see counts above). | ✅ (rc4) | `LazyMenu` (a `Loader` with `active: false`) builds each menu on first use. |
| 4 | Settings, section state and window size written with `fsync` in the GUI thread, at every slider step. | ✅ (rc4) | One write 300 ms after the last change, plus a flush at exit. Test: 25 slider steps and 50 resize/section changes gave 0 immediate writes and one write per file afterwards. |
| 5 | Endless pulse animations kept running while the window was minimized. | ✅ (rc4) | `running:` now also requires `win.fensterAktiv`. |

---

## 3. Stability and UI/UX review (rc3)

- Temperature chips were not aligned between mounted and unmounted drive cards → ✅ placeholder item in the name row of unmounted cards (a full-width placeholder had truncated the status text and was replaced).
- Static checks with `pyright`: 0 errors, 0 warnings.

---

## 4. UI engineering review (theming and UX)

Review with the *qt-ui-engineering* skill (UI review checklist, colour system, accessibility, desktop UX). Two major
findings came out of it and were handled in the full audit below: missing accessible names and fixed, non-theme-aware colours.

---

## 5. Full code, UI and function audit (rc4)

Read-only audit first, then a selected set of fixes. Scope: function and interaction integrity, dead code, QML
performance, architecture and thread safety, static analysis and runtime warnings.

### What was checked and found clean
- **Static:** `pyright` 0 errors; `qmllint` on the exported QML (`python drivedeck.py --dump-qml`) reports nothing.
- **Handlers and slots:** all 61 `backend.*` calls in the QML point to existing Python members with matching argument counts. No unused slot, no unused import, no function that is defined but never called (AST scan).
- **Runtime:** 1500 random state changes (drive list with 0–14 entries, long names and mount points, health `warn`/`fail`, threshold changes, renames, minimise/maximise, empty network/printer/temperature/I/O signals) produced **0** `ReferenceError`, `Binding loop` or `Unable to assign` messages. The message handler was proven working with a test message.
- **Races:** usage probe, SMART temperature, TRIM and `schreibe_atomar()` run under locks; SIGTERM/SIGINT are handled in `main()` and shut down in order.
- **Title-bar hit boxes:** `WinBtn` and the rename pencil have their own `MouseArea`; the drag and tap handlers sit on the bar.

### Findings and status

**Critical**

| # | Finding | Status | Change |
|---|---------|--------|--------|
| 1 | No `Accessible.*` anywhere in the QML (cards, `QuickBtn`, `WinBtn`, temperature chips). | ✅ (2.0.0) | `WinBtn` (rc4); in 2.0.0 also `QuickBtn`, folder/drive/network/printer cards, temperature chips, live chips and the ink bars (role plus localized name with free space, temperature, status). Not yet tried with a real screen reader. |
| 2 | Window buttons not reachable by keyboard; 16 px target. | ✅ | Tab focus with a focus ring, Enter/Space, accessible names; the hit area is 24 × 24 px (`margins: -4`), the visible dot stays 16 px. |
| 3 | Almost no global shortcuts (only `handleKey`: F5, Tab, arrows, Enter, Space, Escape, Home/End, Ctrl+C). | ✅ | `Ctrl+Q` (quit through `close()`, so the window size is saved) and `F2` (rename). Both use `Qt.ApplicationShortcut`: with the default window context they did not fire in the offscreen test. |
| 4 | Fixed colours with too little contrast: cyan sparkline 2.4 : 1 on light backgrounds, warning triangle about 2 : 1, health text `#c42b1c`/`#d35400` 2.7 : 1 and 3.7 : 1 on dark. | ✅ (not measured) | Colours derive from `Kirigami.Theme` and are darkened or lightened by scheme; `gaugeBlue` follows the accent colour (falls back to the fixed blue for reddish accents), `gaugeRed` the negative colour; fixed fallbacks when Kirigami returns black. **Contrast on a real Plasma light/dark scheme has not been measured.** |
| 5 | "Storage" and "Network" in the live chips were not translated. | ✅ | `win.trad(...)`; "Storage" added to `EXTRA_DE`. |

**Optimisation**

| # | Finding | Status |
|---|---------|--------|
| 1 | GUI-thread `fsync` saves at every slider step | ✅ debounced |
| 2 | Eager context menus | ✅ lazy |
| 3 | Endless animations while minimised | ✅ gated by `fensterAktiv` |
| 4 | 16 layout literals off the Kirigami grid (radii 4449/5886/6884/7325/7644, spacings 4451/5779/5879/6007/…) | ➖ most are deliberate 1–2 px details; real candidates (5779, 5879, 6007, 7325, 5886) still open |
| 5 | Fixed hex colours for gauges and traffic-light buttons | ✅ gauges themed · ➖ traffic lights are branding |
| 6 | Ribbon scrolls horizontally with no hint (the documented 1990/1710/1220 px breakpoints do not exist in the code; minimum window 800 × 520) | ⏳ idea: edge fade or arrows |
| 7 | Hard-coded button widths (`minW` 84–104) do not scale with font size or longer translations | ⏳ no clipping seen at 150 % |

**Clean-up**

| # | Finding | Status |
|---|---------|--------|
| 1 | Unused QML `id: titleBar` | ✅ removed |
| 2 | Mixed French/German comments | ➖ cosmetic |
| 3 | Duplicated card code (drive delegate vs. network/printer delegate, identical "almost full" blocks, three identical ribbon separators) → shared `DeviceCard` | ⏳ deliberately postponed (large refactor) |
| 4 | `profiler/` untracked in the repository folder | ✅ in `.gitignore` |

### Exit race
Once, a test run ended with `imprimantes : wrapped C/C++ object of type Backend has been deleted`: a background loop emitted a
signal while the backend was already being torn down. In the loops that emit to the backend (temperature, I/O, drives ×2,
network, printers) the error message is now suppressed once `_ENDE` is set. This silences the message; it does not stop
the thread from emitting. 3 further runs before and after the change showed no recurrence, so the race itself is rare enough
that it could not be triggered on purpose.

---

## 5a. Regressions found after release (rc4 → rc5)

| Finding | Status | Change |
|---------|--------|--------|
| **Live chips and I/O graph hidden after start (rc4).** The new `fensterAktiv` property was not yet updated when `onVisibilityChanged` read it, so the backend was told "not visible" at start and its loops stayed paused until the window was maximized. Reproduced offscreen (window `Windowed`, backend inactive, no stats). | ✅ rc5 | The handler computes the state directly from `win.visibility`; the property remains for the animations. |
| **31 `pyright` errors** after a system update: the PyQt6 6.12.1 stubs wrongly require the keyword `arguments` in `pyqtSignal(...)`. | ✅ rc5 | `pyqtSignal = cast(Any, pyqtSignal)` with a comment; no runtime effect. |

Lesson: a derived property must not be read in a change handler of the property it derives from. The offscreen harness now checks that the backend is active after start.

---

## 5b. v2.0.0 polish pass

Two passes, the second one (design review with the *qt-ui-engineering* skill and the Apple HIG notes) replaced parts of the first.

| Item | Status | Change |
|------|--------|--------|
| Card containers | ✅ replaced | A first pass put a permanent box with a 1 px outline behind every card. It cost text width ("… free of …" got cut in the German UI) and looked heavy, so it was removed again. Cards float freely; a new `GlassHover` (faint fill, 150 ms `OutCubic`, hairline light edge on the top only, `radius: 10`) appears on hover or keyboard selection. `CardGlow` (violet-blue-cyan) stays for the live panel. |
| Mount status | ✅ | 6 px dot before the status text (green = mounted, grey = unmounted); metadata of unmounted drives at 0.72 opacity. |
| Usage bars | ✅ | 4 px pills with a fine track (8 % white/black) and a gradient: blue/cyan, amber from the warning threshold, coral from halfway between threshold and full. |
| Tabular figures | ✅ | `infoFontT` (via `Qt.font({ features: { "tnum": 1 } })`, because `font: x` cannot be combined with `font.features`) and `font.features` on temperatures, rates, percentages and live values. |
| I/O graph spacing | ✅ | Card padding back to 8 px: the graph keeps 8 px to the card edge. |
| Ink pills | ✅ | 8 × 40 px, `radius: 4`, glass track, no box (a first 4 × 22 px version was too small to read); red pulsing outline below 15 % (gated by `fensterAktiv`); tooltip and "no values" hint kept. |
| Ribbon | ✅ | Icons rest at 0.72 opacity and go to 1.0 on hover; disabled at 0.42; title bar and ribbon alpha 0.74 → 0.90 with blur. The first idea, desaturating the icons with `MultiEffect`, was dropped: shader effects do not render with the software scene graph (icons vanished in the offscreen test) and could hide the toolbar on VMs. |
| Blur readability | ✅ | `glassBody` 0.86 → 0.93. |
| Sidebar | ✅ | Pinned entries 0.22 at rest, 1.0 on row hover (120 ms); selection pill `radius: 6`, outline and stronger tint kept also when the main area has the focus. |
| Accessibility gap 5.1 | ✅ | See the status above. |

**Checks:** `pyright` 0 errors, `qmllint` clean, 1500 random state changes (drive lists, printers with 0–6 cartridges at 0–100 %, minimise, resize, mouse movement, temperatures) with 0 runtime warnings, startup check (backend active and stats arriving after 3 s). Visual check by offscreen screenshot only; there the scheme reports as dark while the window paints light, so the hover glass could not be judged. Real Plasma light and dark schemes, real KWin blur and a real screen reader remain unverified. A "hole" in the ribbon under *Aktionen & Werkzeuge* and *System-Zentrale* could not be reproduced offscreen (no blur there); the ribbon fill is one rectangle over the full width, and its opacity was raised to make the surface calmer.

---

## 5c. Typography pass (v2.0.0)

| Item | Status | Change |
|------|--------|--------|
| Font stack | ✅ | `schriften_aufloesen()` checks `QFontDatabase.families()` for "Inter" and "JetBrains Mono" (both OFL; nothing bundled, no proprietary fonts referenced). Inter becomes the application font; QML exposes `win.uiFont` and `win.monoFont` (fallback: `Kirigami.Theme.defaultFont`, then `monospace`). |
| Hierarchy | ✅ | Window title and section headers DemiBold with tracking −0.25 / +0.6; card titles DemiBold; details regular at the system size. First version used 92 % for details; it read too small and too wide, so sizes are back at 100 %, tracking is −0.12 px and hinting is off (`PreferNoHinting`) for smoother outlines. JetBrains Mono values at 95 %; temperature chips without the space (`44°C`) because a mono space is a full cell. |
| Telemetry | ✅ | JetBrains Mono plus `tnum` for temperature chips, I/O rates, live chip values and the uptime/installed/kernel lines. |
| Clipping check | ✅/➖ | Screenshots at 1300 and 2000 px: titles, ribbon, live panel and normal free-space texts fit. A card that also shows the "almost full" pill can still cut the free-space text (as before); it now shows the full text as a tooltip. |

**Checks:** `pyright` 0 errors, `qmllint` clean, 1500 random state changes with 0 runtime warnings, startup check passed. Not tested: a system without Inter or JetBrains Mono (the fallback path is only code-reviewed), and other languages with longer texts.

---

## 5d. Floating glass sidebar (v2.0.0)

| Item | Status | Change |
|------|--------|--------|
| Glass panel, spotlight, no footer | ✅ | `sidePanel` (`radius: 14`, 8 px margin left/top/bottom, faint fill, hairline outline) replaces the hard divider; a `RadialGradient` spotlight (max 4 %) follows the mouse and is off when `!win.fensterAktiv`. The footer status bar is removed; the content area now reaches the window edge with rounded bottom corners (`RoundedBar`). |
| Header card | ✅ | App icon (36 px), window name, version pill (`aboutInfo.version`), status dot with "This PC · N items" (new `itemCount` property, same count as the old footer; translations "1 item" / "{n} items"). |
| Section headers and rows | ✅ | Capitals at 85 % size with tracking +0.6, no heading icons, hover pill on "+", row pills `radius: 8` with the new `SpecEdge` (top light edge), pin icons 0.18 → 1.0. |
| Drive rows | ✅ | Mounted drives: 3 px bar (accent, amber from the warning threshold), size in JetBrains Mono with `tnum`, eject button on hover for removable media (`backend.ejectDevice`, accessible name set). Unmounted drives: extra dimmed rows (0.48) without a path, so opening, pinning and tree expansion do nothing for them (`toggleNodeNow` ignores an empty path). |
| Header duplicate | ✅ | With a custom name equal to the default heading ("This PC") the card showed it twice (title and status). The status line drops "This PC" when the title already says it. |
| Not done | ➖ | A third "Drives" heading (drives stay under "This PC"); a coloured media icon for the "OnAir" pin (pin icons come from the backend, a name-based mapping would be a hack). |

**Finding during testing:** with the new rows the stress test sometimes ended with Qt's "There are still N items in the process of being created at engine destruction". Cause: the sidebar `ListView` pre-creates delegates outside the visible area (`cacheBuffer`) and some were unfinished at exit. `cacheBuffer: 0` fixed it (0 of 6 runs affected, before about 2 of 4); the gliding `displaced` animation was not the cause and stays. A custom `background` on the "+" `ToolButton` hid its icon (the desktop style draws the icon in the background), so the hover pill is a separate rectangle.

**Checks:** `pyright` 0 errors, `qmllint` clean, 1500 random state changes including arrow keys, Return, Space and mouse movement over the sidebar with 0 runtime warnings (3 runs), startup check passed. Visual check by offscreen screenshot only (light window, dark-scheme flag), so the glass fill and the version pill could not be judged; real Plasma schemes, KWin blur and the eject action with a real device are unverified.

---

## 5e. Post-release check (after 2.0.0, limited to 30 minutes)

| Check | Result |
|-------|--------|
| Soak test, 12 min, 80 000 random actions (drive and printer lists, minimise, resize, mouse, arrow/Tab/Home/End/Esc keys, temperatures, threshold) | No crash (`faulthandler` empty), 0 Qt/QML messages, memory 171–190 MB without upward trend (179 MB at the end). |
| Idle CPU, real data, offscreen | 1.05 % over 60 s (rc3: 1.2 %). No GPU in this measurement. |
| `qt-qml-review` lint rules | 348 notes, almost all style (property order, `var`, group notation); no binding or crash findings. |
| Code review of the changes since rc5 | Two real bugs, both fixed: (1) the window buttons were focusable but the program's own Tab handling never let focus reach them, so the rc4 claim "reachable with Tab" was wrong; Tab now cycles main → sidebar → buttons → main, Shift+Tab backwards, Esc returns (checked with a key sequence test). (2) An empty optical drive showed the green "mounted" dot; it is grey now. |
| Not done | `qmlprofiler` run (setup did not fit the time limit). |

---

## 5f. Inspector panel and toolbar pass (after 2.0.0)

| Item | Status | Change |
|------|--------|--------|
| Inspector, system overview | ✅ | Right glass panel (`radius: 14`, 8 px margin right/top/bottom, hairline edge), shown from 1280 px. Hero tile with logo, host, OS, kernel, Plasma, uptime, install date; four `LiveCard`s with `Spark` sparklines (60 s history kept in QML, only collected while the inspector is visible and the window is not minimized). |
| Inspector, details | ✅ | `inspectorItem` follows `selectedKey` (folder, drive, network location, printer/device). Key/value rows, ink levels with bars, action buttons (`focusPolicy: Qt.NoFocus`, so the arrow keys stay with the main area). Clicks inside the inspector no longer clear the selection. |
| Not available | ➖ | No UUID and no printer driver: the backend does not read them. Instead the device path and, new in the printer data, the CUPS/eSCL address (credentials in the URI are stripped). |
| Toolbar | ✅ | `showInfo`/`showPanel` are off while the inspector is visible; below 1280 px the ribbon keeps its info block and telemetry (with their accessible names). |
| Sidebar header, section hairlines, drive-row overlap, scanner names | ✅ | Turquoise-blue gradient and cyan badge with dark text; solid 1 px hairline; drive rows use the full width and the size label keeps its minimum width; `scanner_anzeigename()` turns eSCL source lists into "(Flatbed & ADF)". |

**Finding during testing:** the first `Spark` was a `Shape` inside a layout; its implicit width followed the path, which produced a "Binding loop detected for property path" warning 1296 times in the stress test. Wrapping the `Shape` in an `Item` fixed it (0 messages afterwards).

**Checks:** `pyright` 0 errors, `qmllint` clean, 100 s stress test (10 000 actions incl. window sizes with and without inspector, keyboard selection changes) with 0 messages and no crash, click test (a click in the inspector keeps the selection). Visual check on the real desktop (dark scheme, blur) via the new preview; light scheme not checked.

---

## 5g. Final 2.0.0 polish: toolbar opacity and Breeze Light check

| Item | Status | Change |
|------|--------|--------|
| Ribbon opacity | ✅ | The title bar and ribbon fill is one rectangle over the full width; a screenshot showed identical pixels from left to right. The brighter look on the right came from the wallpaper behind it at 90 % alpha. Raised to 95 % with blur so it no longer shows. |
| Breeze Light check | ✅ | Switched the Plasma scheme to Breeze Light with `plasma-apply-colorscheme`, took real screenshots, switched back to the user's scheme (`VividVioletDarkColorscheme`, verified with `kreadconfig6`). |
| Bug found: light schemes treated as dark | ✅ | `themeProbe` (the item behind `win.darkTheme`) was `visible: false`. Kirigami gives invisible items no scheme colours (background `#000000`), so `darkTheme` was always true: in light schemes glass panels and cards used white edges (invisible), count badges used light text, and the cyan sparkline used the light-on-dark variant. Fixed with a visible zero-size probe (verified: background now `#182030` in the dark scheme, light variants in Breeze Light). This also explains why earlier offscreen checks reported "dark" for a light window. |
| Light contrast | ✅ | Glass outlines in light schemes 0.08 → 0.13 (panels) and 0.07 → 0.12 (cards), card fill 0.03 → 0.045, section count text darker accent. The cyan `2.0.0` badge with dark text reads well in both schemes. |

**Checks:** `pyright` 0 errors, `qmllint` clean, 90 s stress test (8000 actions) with 0 messages and no crash, Tab cycle test passed.

---

## 5h. System details in the inspector header (after 2.0.0)

| Item | Status | Notes |
|------|--------|-------|
| CPU/GPU names | ✅ | Read once in the background thread that also reads the Plasma version: `/proc/cpuinfo` (shortened to e.g. "Ryzen 9 5900X"), GPU via `nvidia-smi` or `lspci -mm` (dedicated card first, shortened to e.g. "RTX 4080 SUPER"). |
| Temperatures | ✅ | CPU sensor path found once in `/sys/class/hwmon` (Tctl/Tdie/Package label preferred) and read every second in the existing stats loop; GPU from an `amdgpu`/`nouveau`/Intel hwmon sensor, otherwise `nvidia-smi` every 15 s. Rounded to whole degrees so the UI only updates when the shown value changes. |
| Scheduler, IP, session | ✅ | `/sys/kernel/sched_ext/state` + `root/ops` every 5 s ("bpfland_1.1.4_…" → `scx_bpfland`), otherwise EEVDF (kernel ≥ 6.6) or CFS; IPv4 via a UDP socket "connect" to TEST-NET (sends nothing) every 30 s; `XDG_SESSION_TYPE` once. |
| Updates | ✅ | Own background thread: 10 s after start, then every 2 h; `checkupdates` exit code 0 = list, 2 = none, anything else ignored; skipped silently if the tool is missing. |
| Robustness | ✅ | Each read is wrapped; an error only drops that value and never stops the telemetry loop. |
| Idle CPU | ✅ | Offscreen, 60 s after the first update check, compared with the previous commit: DriveDeck itself 1.33 % → 1.60 %, helper processes 0.31 % → 0.37 %. A first version (unrounded temperatures, `nvidia-smi` every 5 s) cost 1.78 % + 0.62 % and was tuned down. |

**Checks:** `pyright` 0 errors, `qmllint` clean, 60 s and 45 s stress tests with 0 messages and no crash, real-data screenshot of the header card (Ryzen 9 5900X · 43 °C, RTX 4080 SUPER · 42 °C, scx_bpfland, IP · Wayland, "3 Updates").

---

## 5i. Ribbon balance, live filter, inspector toggle (after 2.0.0)

| Item | Status | Notes |
|------|--------|-------|
| Centred groups | ✅ | Stretchable spacers left of the groups and right of "System center" (only while the inspector is visible); `sysGrp` is limited to its buttons then. The ribbon width now uses the row's `implicitWidth` instead of `sysGrp.x` (no dependency on its own layout). `sideWidth` subtracts the left spacer, so the sidebar does not grow. Measured on a 2000 px offscreen screenshot: about 68 px space on the left, about 110 px between "Info" and the filter. |
| Live filter | ✅ | `filterText` drives `fFolders`/`fDisks`/`fNets`/`fPrinters`; the four `Repeater`s, section counts, `itemCount` and `navSections()` use the filtered lists, so the arrow keys never land on hidden cards. Matches the name plus type text (file system, status, "usb", "cd dvd", path). |
| Inspector toggle | ✅ | `inspectorWanted` (not saved between starts); button with accessible name and `Ctrl+I`. |
| Limitation | ➖ | With the inspector hidden on a wide window, the filter area takes room from "System center": at 2000 px the info block and telemetry chips no longer fit into the ribbon (they need about 2200 px). Below 1280 px nothing changed: no filter, no toggle, the ribbon scrolls and shows info/telemetry as before. |

**Checks:** `pyright` 0 errors, `qmllint` clean, scripted test (Ctrl+F, typing "usb" → 4 items, Esc → filter empty and 13 items, Ctrl+I → inspector hidden, resize to 1100 px → narrow layout), 60 s stress test with 0 messages and no crash, Tab cycle test unchanged. One scripted run aborted, but that was a bug in the test script (an exception inside a PyQt timer callback), not in DriveDeck.

---

## 5j. Full-height side panels (after 2.0.0)

| Item | Status | Notes |
|------|--------|-------|
| Layout | ✅ | The root `ColumnLayout` (title, ribbon, content) now has left/right margins `leftColW`/`rightColW`; sidebar and inspector moved out of the content area to window level and run top to bottom. One window background (`radius: win.cornerR`, View colours) replaces the separate title, ribbon and content fills, so there is no double alpha in the middle. |
| Window buttons | ✅ | One `winBtnRow` whose `parent` switches between the inspector header and the title bar; ids and the Tab cycle (main → sidebar → buttons → main) unchanged and re-tested. |
| Window move | ✅ | Drag/double-click on the title bar as before, plus on the sidebar header card and the inspector header. |
| Filter removed | ✅ | Filter field, `Ctrl+F` and the filter logic are gone; the main area lists (`fFolders` … `fPrinters`) are plain lists again. |
| Telemetry never disappears | ✅ | Without the inspector and without room for the ribbon telemetry, a compact mono line (CPU, RAM, network) with a system tooltip sits at the left of the title bar. |
| Trade-off | ➖ | The middle column is narrower than the old full-width ribbon: at 1600 px with both panels the ribbon scrolls (it fits from roughly 2300 px). The sidebar width is fixed (330 px × font growth) instead of following the first ribbon separator. |

**Checks:** `pyright` 0 errors, `qmllint` clean, scripted layout test at 1600 px (inspector on and off via Ctrl+I) and 1024 px, Tab cycle test, 60 s stress test with 0 messages and no crash.

---

## 5k. Default file manager (after 2.0.0)

| Item | Status | Notes |
|------|--------|-------|
| Hard-coded Dolphin | ✅ | Reported by the user: "Open with Dolphin" ignored the default file manager (here a custom "File Explorer"). `standard_dateimanager()` reads `inode/directory` from the XDG `mimeapps.list` chain (desktop-specific and general files, config before data dirs, Flatpak exports included) without starting a process; `exec_argumente()` turns the `Exec` line into arguments (`%u/%U/%f/%F` → path, other field codes dropped). Local folders open with that program; network URLs keep the Dolphin/`xdg-open` path. Menu label and icon come from the `.desktop` file. Checked: user's config → "File Explorer" with `/home/…/file-explorer %U`; without user config → system default Dolphin. |
| Default terminal | ✅ | `standard_terminal()` (cached, only files and `PATH`): `xdg-terminal-exec` → `kdeglobals` `[General]` `TerminalApplication`/`TerminalService` → `$TERMINAL` → konsole, kitty, alacritty, foot, wezterm. `_TERMINAL_ARTEN` maps each known terminal to its working-directory option and its way to run a command; unknown terminals get `-e` and the process `cwd`. Used by "Open in terminal" and by `terminal_befehle()` (terminal tools such as btop). Checked on this system: KDE default kitty → `kitty --directory <dir>`, label "Open in Kitty terminal", icon `kitty`; with `$TERMINAL=alacritty` and no KDE config → alacritty; without both → konsole. Actually launching a terminal was not tested (the harness blocks launches). |

---

## 5l. Full end-to-end audit (after 2.0.0)

Scope: typography, contrast and spacing on the real desktop; every 2.0.0 feature (default file manager and terminal,
inspector modes A and B, optical drives, pins, keyboard and screen reader); static analysis and a stress run.
Severity: **Major** = wrong behaviour or a defect users meet; **Minor** = cosmetic or edge case.

**Method.** (1) A layout harness loads the real QML with real fonts (Inter, JetBrains Mono), real drives and printers,
sets the window to 2560, 2005, 1600, 1279 and 1024 px, inspector on/off (`Ctrl+I`) and modes A/B (drive and printer
selected), and walks the whole item tree: every visible text item with `truncated == true` or an unplanned line break is
reported, the ribbon spacers and group centre are measured against the middle column, and the Tab chain is recorded
(40 × Tab, 12 × Shift+Tab). (2) Screenshots on the real Plasma desktop with `spectacle` (Vivid Violet Dark, Breeze Dark
and Breeze Light, each with and without KWin blur), the colour scheme restored afterwards. (3) A function test with fake
XDG trees and dummy programs on `PATH` (39 cases, nothing is launched). (4) `pyright`, `qmllint` 6.12.1, and a 60 s
stress run.

### Findings

| # | Area | Severity | Status | Finding and fix |
|---|------|----------|--------|-----------------|
| 1 | qmllint | Major | ✅ | Qt 6.12.1 was installed on the audit day, and its `qmllint` rejects the 2.0.0 file: 11 duplicate ids (`navRoot`, `gaugeFill`, `warnPill`, `pillText`, `pillHover`, `cardMouse` in the drive, network and printer delegates), 44 block-scoped `var`, 3 string literals with real line breaks (`"\n"` in the Python source became a newline in the QML). Ids renamed per delegate, `var` → `let`/`const` (each checked: none is used after its block), the newlines escaped. |
| 2 | qmllint | Major | ✅ | Three untyped lookups: `parent.truncated` on the file-system label of the Properties dialog asked the **GridLayout**, so that tooltip never appeared (real bug); `parent.parent.sel` / `parent.parent.inks` now use ids; `LazyMenu` and `revealItem` cast with `as QQC2.Menu` / `as Flickable`. |
| 3 | Correction | – | ✅ | Earlier entries say "qmllint clean". On the 2.0.0 file, qmllint never ran its *unqualified access* check (blocked by the duplicate ids). Once the errors were gone it reported ~1000 such notes. A nested JavaScript function (first draft of `ribbonStops()`) switches the check off again for the whole file, so that function is written without one. |
| 4 | qmllint | Minor | ⏳ | 1014 *unqualified access* notes remain. They come from the architecture, not from wrong names (all 42 names were checked to be declared): `backend` is a context property (≈320), `win` is used inside inline components (≈260), delegates use the implicit `modelData`/`index` (≈220). The fix is `pragma ComponentBehavior: Bound`, `required property` in every delegate and a typed backend singleton, a larger refactor that was left for later. qmllint exits with 0. |
| 5 | Layout | Major | ✅ | Drive card next to the "⚠ 88 %" pill: "109.9 GB free of …" was cut off in the German UI (113 px of 155 px needed, at every width). Shows "109.9 GB free" (new `freeShort` field) while the pill is visible; full text in the tooltip. |
| 6 | Layout | Minor | ✅ | Compact telemetry at 1024 px was cut inside a number ("▲ 40,…", 237 px of 253 px). The network part is dropped when the full line does not fit (`TextMetrics`, no binding loop). |
| 7 | Layout | Minor | ➖ | Ribbon width: at 2560 px (maximized on the test machine) the four groups are exactly centred (spacers 137/137 px, group centre 1280 = column centre 1280). With both panels the ribbon needs ~2200 px in English and ~2300 px in German; at 2005 and 1600 px it scrolls (291 / 696 px). A compact icon-only ribbon would be the fix (done in 2.1.0: the compact toolbar). |
| 8 | Typography | Minor | ✅ | Tabular figures were missing on five changing numbers: section counters, warning slider %, Properties pie %, ink % in the printer dialog, temperature in the Properties dialog. Everything else (temperatures, I/O, sizes, CPU/RAM, uptime, item count, inspector values) already used JetBrains Mono or `tnum`. Two-line ribbon labels ("Add a network location", "Analyze storage", and their longer German counterparts) wrap by design; no other text is cut off or wrapped at any tested width or mode. |
| 9 | Locale | Minor | ✅ | `sizeShort()` (trash size) used `Qt.locale()`, all other sizes the interface language: "2,9 MB" next to "173.1 GB" when language and number format differ. Unified. Dates still follow the regional format on purpose. |
| 10 | Screen reader | Major | ✅ | Window buttons were named in English on German systems ("Minimize"): `trad()` got a conditional expression, and the translation table only collects literals. Now one `trad("…")` per name; a scan of all `trad(` calls found no other case. |
| 11 | Screen reader | Major | ✅ | No role/name on sidebar rows, the pin button, the "+" button, the sidebar header card and the inspector key/value rows (modes A and B). Added (`Heading`/`ListItem` with size, "not mounted" and `selected`; `Button` with press action; `StaticText` "key: value"). |
| 12 | Keyboard | Major | ✅ | Tab never reached the ribbon or the inspector toggle (`NoFocus`). New chain: main → sidebar → 16 ribbon stops (enabled buttons and *Show* boxes, in visual order) → inspector toggle → minimize, maximize, close → main; Shift+Tab the reverse. Visible focus outline, Enter/Space trigger, hidden buttons scroll into view. Recorded with the harness. |
| 13 | Inspector B | Minor | ✅ | Mounted internal drives had no *Unmount* action (only USB had *Safely remove*). Added with the same rule as the card menu (not for `/`, `/boot`, `/home`, `/var` …). |
| 14 | Printers | Minor | ✅ | Ink warning differed between card/inspector (< 15 %) and dialog (printer threshold). Both rules now apply everywhere; CUPS ink names are translated. |
| 15 | Terminal | Minor | ✅ | Only the user's `kdeglobals` was read; a distribution default in `/etc/xdg/kdeglobals` was ignored. Now a cascade (system first, user overrides). The file manager lookup skips DriveDeck itself. |
| 16 | Tooltip | Minor | ✅ | The inspector toggle tooltip said "(Ctrl+I)" on German systems; now "(Strg+I)", and it also appears on keyboard focus. |
| 17 | Context menus | Blocking | ✅ | **Regression from item 2, reported by the user before any commit:** right-click did nothing anywhere. The cast was written as a statement starting with `(`: `(item as QQC2.Menu).popup()`. JavaScript's automatic semicolon insertion joined it to the line above, giving `item[k] = props[k](item as QQC2.Menu).popup()`, so `popup()` was never called on its own. Now `const menu = item as QQC2.Menu` and `menu.popup()`; a scan found no other line in the QML that starts with `(`, `[` or a backtick. Checked by right-clicking folder, drive, USB drive, printer, sidebar row, sidebar drive and sidebar heading (all menus open, 0 messages); the stress harness now also right-clicks at random positions. The earlier stress run had no right-click, which is why it missed this. |

### Feature checks (no defect found)

- **Default file manager:** `mimeapps.list` chain incl. `kde-mimeapps.list`, uninstalled first choice skipped, localized name, `Exec` field codes (`%U %F %u %f`, `%i` dropped, quoting, `%%`); routing: local folder → default program, `smb://` → Dolphin, missing program → Dolphin → `xdg-open`. Menus show "Open with File Explorer" with its icon.
- **Default terminal:** `xdg-terminal-exec` first, user and system `kdeglobals`, `TerminalService` alone, `$TERMINAL`, configured but missing → fallback, unknown terminal (`-e`), none at all; "Open in Kitty terminal" starts `kitty --directory <dir>` with the folder as `cwd`; a missing folder shows a message and starts nothing.
- **Inspector A:** on this machine "Ryzen 9 5900X · 54 °C", "RTX 4080 SUPER · 52 °C" (nvidia-smi), Kernel, Plasma, `scx_bpfland`, IP · Wayland, uptime, install date, all updating. Missing sensor file → value hidden, no exception; session types Wayland/X11/empty/other.
- **Inspector B:** drive (file system, mount point, device, size, free, used %, temperature, read/write), printer (status, credential-free URI, four ink bars with %), actions as listed; a click in the inspector keeps the selection (unchanged since 5f).
- **Optical drive:** empty drive → grey dot (code path `isOptical && total === 0`); **pins:** pin/unpin from sidebar and cards, saving debounced (unchanged since 5b).
- **Themes:** Breeze Dark and Breeze Light, with and without blur, plus Vivid Violet Dark: cyan version badge, specular hover, hairlines and sub-labels readable in all of them; only disabled items (*Properties*/*Open* without selection, unmounted drives) are intentionally faint.

**Checks:** `pyright` 0 errors; `qmllint` 6.12.1 exit 0 with 0 errors and 0 warnings outside the *unqualified* category (item 4);
function test 39/39; layout harness without unexpected truncation at 2560/2005/1600/1279/1024 px; 60 s stress run
(about 5400 random actions on the final code: drive/printer list changes, minimise, resize between 1024 and 2560 px, `Ctrl+I`, mode A/B switches,
Tab/Shift+Tab/Space, arrow keys, temperatures) with **0 QML messages** (no binding loop, no `ReferenceError`), 0 exceptions,
RSS between 185 and 199 MB without a trend (an earlier run of the same harness: 5566 actions, 0 messages). One stress run ended early because a random Tab reached *Close* and Space
pressed it. That is correct behaviour; the harness now skips Space on window buttons.

---

**Release 2.0.1 check:** the "Open" entry of folder cards and sidebar rows now uses the same file-manager label as drive and
network cards (`openLabel()`/`openIcon()`: local paths → "Open with File Explorer", `smb://` and other addresses → "Open",
because they open through Dolphin/KIO). `pyright` 0 errors, `qmllint` 0 errors and 0 warnings outside *unqualified*
(1022 notes: the new helper reads `backend`, same category as item 4), right-click test on folder, drive, USB drive, printer
and sidebar rows (all menus open, 0 messages). The user confirmed on the real desktop that right-click opens at the pointer
and that File Explorer and Kitty start.

---

## 5m. Upstream cherry-picks (2.1.0)

Five non-destructive ideas from the comparison with Fenestra This PC 2.1.1 (code was not copied; each is written for
DriveDeck's architecture). Formatting, the surface scan and the 3-second disk refresh in the GUI thread were deliberately
not taken over.

| # | Area | Status | What was done and how it was checked |
|---|------|--------|---------------------------------------|
| 1 | Scanners | ✅ | `scanner_ip()` reads the address from `ip=`, `http(s)://` (IPv4 and IPv6) and `:net:`; `scanner_modellkern()` drops the source list and "Series"; `scanner_zusammenfassen()` groups by address **or** model and keeps the entry with a source list / eSCL address. Applied after each search, to the merged known list and to the cache on start. Real case on the test machine: `escl:https://<IP>` + `airscan:e0:…` → one card "Epson WF-4830 (Flachbett & ADF)". Unit test with three drivers for one Epson, an HP via `hpaio …?ip=`, and a USB scanner → three cards. |
| 2 | SMART | ✅ | `smart_udisks()` (busctl, no root): NVMe `SmartGetAttributes` + controller properties, ATA attributes 5/12/197/198/231–233/202 + `SmartFailing`, `SmartPowerOnSeconds`; Kelvin → °C; Good/Warning/Critical with reasons; 60 s cache per drive, plus a 60 s throttle per device in `requestSmart()`; read in a thread, result handed to the GUI thread by a queued signal. Real data: both NVMe drives (3 % / 0 % wear, 14 482 h / 14 880 h, 52.7 / 29.5 TB written, 46 / 39 °C, "Good"); USB SSD → `None` (no `Drive.Ata`), so the card says so and the `smartctl` report stays the way. ATA path checked with mocked udisks2 data (8 reallocated sectors → "Warning"). Shown in inspector mode B (collapsible, keyboard/screen-reader button) and the Properties window. |
| 3 | Toolbar | ✅ | Automatic 48 px compact toolbar. Measured offscreen with both panels: full ribbon at 2560/2400/2300 px (need 1610 px, available 1874/1714/1614 px), compact at 2005/1600/1279/1024 px, compact row centred in the middle column (≤ 0.5 px off), back to full when widened. First draft used a `Binding` whose `when` depended on the result → "Binding loop" (caught by the test); replaced by `Qt.callLater` hand-over, 0 messages since. Tab chain in compact mode: sidebar → 10 enabled buttons + "…" → inspector toggle → window buttons → main. Found on the way: the ribbon scroll bar stayed visible above the compact toolbar because attaching it to the Flickable overrides its `visible`; it now lives in a wrapper item. |
| 4a | Printers | ✅ | Debounce with `DRUCKER_MAX_FEHLER = 3` under a lock (one probe thread per printer). Unit test with the sequence reachable/–/–/reachable/–/–/–/–: offline only on the 3rd failure in a row, counter reset by a success, ink levels kept during the drop-out. |
| 4b | Click mode | ✅ | `QFileSystemWatcher` on `~/.config` and `kdeglobals`, 300 ms single-shot timer, read only on a changed mtime, file re-added after replacement. Test: replace (as KConfig does) true/false/true and an in-place edit → singleClick follows each within 800 ms. In the stress run the mode switched both ways. Limitation: a `~/.config` that does not exist at start is not watched (never the case in a real session). |
| 4c | Inks | ✅ | `tinte_name()` by partial match (photo/matte black, light cyan/magenta/gray, black, cyan, magenta, yellow, gray; "toner" kept as suffix); `TINTE_SCHWELLE = 10` when `marker-low-levels` is missing or ≤ 0. QML (pills, pulse, tooltip, inspector, dialog) now reads only `low`, so there is one rule instead of the former fixed 15 % in the card. |

**Checks:** `pyright` 0 errors; `qmllint` exit 0, 0 errors, 0 warnings outside *unqualified* (1117 notes, the same
architectural category as 5l item 4; the new toolbar and SMART code read `backend` and `win` like the rest); function test
39/39; right-click test (cards and sidebar) 0 messages; offscreen layout test above 0 messages; 60 s stress run on the final
code (about 5300 random actions incl. resizes between 1024 and 2560 px through the compact/full switch, Ctrl+I, mode A/B
switches that request SMART, right-clicks on cards and the toolbar, replacing `kdeglobals`) with **0 QML messages**,
0 exceptions, RSS 179–203 MB without a trend, click mode seen as both single and double. Translations: all new texts
have German entries (a scan of all `trad("…")` literals leaves only words that are the same in German).

**Not verified:** a real SATA disk through udisks2 (none in the test machine), the compact toolbar on the real desktop
(only offscreen screenshots), and Orca reading the new sections.

---

## 5n. SMART for NVMe drives in USB enclosures (2.1.0)

**Report (user):** Properties → SMART status of a FIKWOT FN501Pro 1 TB in a USB enclosure showed only "SMART support is:
Unavailable - device lacks SMART capability."

**Cause:** for USB disks the cascade started with `-d sat`. A USB-to-NVMe bridge answers ATA pass-through with an identity
placeholder and no SMART data. `smart_ok()` only rejected a fixed list of error texts, and "Unavailable" / "lacks SMART
capability" / "Unknown" were not in it, so the placeholder ended the cascade as if it were a result.

**Measured on the device** (root via pkexec, read-only `smartctl -a`; the password was entered by the user):

| Call | Result |
|------|--------|
| `smartctl -a` (no `-d`) | full NVMe health log, rc 0 (smartmontools 7.5 knows `0bda:9210` in its USB database) |
| `-d sat -T permissive` | "SMART support is: Unknown … A mandatory SMART command failed", rc 4 |
| `-d sntrealtek` | full NVMe health log, rc 0 |

Bridge from sysfs: USB `0bda:9210` "RTL9210 M.2 NVME Adapter". The device reports 25 media and data integrity errors,
which the new SMART section shows as a warning.

**Fix:** `usb_bridge_hersteller()` reads the USB vendor ID from sysfs; `smart_varianten(usb, base)` tries the matching
`snt*` driver first, then no `-d`, `-d sat`, the other `snt*` drivers and `-d nvme`; `_SMART_FEHLER` rejects the
placeholder texts; smartctl runs with `LC_ALL=C`. `smartctl_werte()` turns a report (NVMe health log or ATA attribute
table) into the same values as `smart_udisks()`; `_smartWerteMelden()` caches report and values for 60 s and hands the
values to the inspector and the Properties window. New slot `readSmartUsb()` and an inspector button for drives without
udisks2 SMART data. A cancelled password prompt (pkexec 126/127) no longer opens a message.

**Checks:**
- Real device through DriveDeck's own root path (same `pkexec sh -c SMART_ROOT_SKRIPT` call, new order): first driver
  `-d sntrealtek` answered, no placeholder in the report, parsed: 0 % wear, spare 100 % (limit 1 %), 1781 h, 5621 power
  cycles, 88 unsafe shutdowns, 3.89 TB written (shown as 3.54 TB because DriveDeck uses binary units everywhere),
  25 media errors → "Warning". The parser also reads the locale-formatted numbers of the first probe ("1.781").
- Unit tests: placeholder and "Unknown" answers rejected, a good report accepted; ATA attribute table parsed (hours
  21 345, cycles 1204, 2 pending sectors → warning); the last self-test "Completed without error" is a success. A first
  draft matched "error" inside "without error" and called it a failed test; caught by this test and fixed. Second
  `_smart()` call within 60 s: 0 further pkexec calls, values delivered from the cache.
- Offscreen screenshot of the inspector card for the USB disk: before reading (hint + **Read SMART…**) and after (values,
  "Read with smartctl at 22:31", warning pill), 0 QML messages.
- `pyright` 0 errors; `qmllint` exit 0, 0 errors, 0 warnings outside *unqualified* (1118); function test 39/39;
  60 s stress run on this code (about 5400 random actions incl. selecting the USB disk, which requests udisks2 SMART and
  falls back to the cached smartctl values, never to pkexec) with 0 QML messages, 0 exceptions, RSS 188–204 MB.

**Not verified:** JMicron and ASMedia bridges (only the Realtek path exists on the test machine); SATA disks in a USB
enclosure on real hardware.

---

## 5o. Finder-style side columns (2.2.0)

**Request:** sidebar and inspector should look like macOS Finder / System Settings: no box-in-box, one luminance step and
one 1 px hairline per column, calm rows and icons, a Finder "Get Info" grid in the inspector. Icons keep their theme
colours (the user chose against tinting them).

**Findings on the user's screenshot** (it showed a 2.0.0 window that was still running; the installed copy was 2.1.0, the
side columns look the same in both): three frame levels (window → floating panel with outline and light edge → cards with
outline and light edge); panels starting 8 px below the window edge while title and ribbon touch it; a 330 px sidebar with
22 px coloured icons next to 16 px headings and row heights of 32 and 46 px; labels and values at opposite edges of the
inspector; bordered selection pills and upper-case headings.

| Area | Change |
|------|--------|
| Material | `SideMaterial`: full height, fill `rgba(255,255,255,0.03)` / `rgba(0,0,0,0.025)`, outer corners follow the window radius (clipped rectangle), one 1 px hairline (8 %) towards the middle. Floating panels, outlines, `SpecEdge` light edges and the cursor spotlight removed. |
| Sidebar | 230 px; rows 32 px; pills 10 px margin, radius 7, selection 18 % / 10 %, hover 7 %, 150 ms `ColorAnimation`; icons 16 × 16, 10 px to text; headings 11 px DemiBold 50 % in sentence case, chevron on hover; drives: 2 px capacity line + size (11 px, tabular), eject/pin replace it on hover; tree indent 14 px per level, guide lines removed; plain header row above a hairline. |
| Inspector | 300 px (280 px cut off "192.168.178.49 · Wayland" and German labels); 16 px margins, hairlines between sections, no cards; header icon 44 px, title 15 px DemiBold, subtitle 12 px 60 %; `KvRow`: label right-aligned in a fixed 40 % column (12 px, 60 %, wraps to two lines), value left-aligned (12 px, tabular figures, middle elision with tooltip); `LiveRow` with 24 px sparklines under "Activity"; SMART chevron before the title; `StatusBadge` (radius 5, 18 px, 16 % fill, no outline) with Apple system colours, also for the update status. |

**Found and fixed during the work:** "Unable to assign [undefined] to bool" for tree rows without an `expandable` field
(now compared with `=== true`); the German label for "Local Disk" 6 px short in the sidebar (right margin 12 px, 6 px gap to the size).

**Checks:** `pyright` 0 errors; `qmllint` exit 0, 0 errors, 0 warnings outside *unqualified* (1107, fewer than before);
truncation scan of both columns in modes A and B (root disk, USB disk, printer) at 2560 px: only the long printer URI is
elided in the middle on purpose; real-desktop screenshots in Vivid Violet Dark and Breeze Light with blur (scheme restored
afterwards); right-click test 0 messages; layout test: compact toolbar now below about 2175 px with both columns; function
test 39/39; 60 s stress run (about 5500 actions) 0 QML messages, 0 exceptions, RSS 185–203 MB, click mode seen both ways.

**Not verified:** Orca reading the regrouped inspector; very large system fonts (sizes use `fontGrow`, only the default
size was looked at).

## 5p. Visual design audit against the Apple HIG (2.2.0)

**Request:** a strict visual audit along the Apple Human Interface Guidelines (macOS, Liquid Glass): 4/8 px grid, optical
alignment, concentric radii, layer depth and alpha values in dark and light, typography and WCAG AA, tabular figures,
icon weight, status colours, whitespace, and interaction/focus states; findings first, changes after approval.

**Method:** the QML was scanned for every margin, padding, spacing and radius off the 4 px grid; the window was rendered
offscreen at 2400 × 1300 in Breeze Light, Breeze Dark and Vivid Violet Dark, with nothing selected and with a drive
selected. For every visible text the background was taken from the rendered pixels under it, the text colour was blended with
its effective opacity, and the WCAG contrast ratio was computed (`vis.py`).

| Finding (before) | Measured | Fix |
|---|---|---|
| Secondary text dimmed by `opacity` 0.5–0.6 | Breeze Light 3.05–4.08, Vivid 3.86–4.36 | `textSecondary` 70 / 72 %, `textTertiary` 62 / 66 % as colours |
| Unmounted drives: whole row at 48 % | 2.89 (Light), 3.65 (Vivid) | label `textSecondary`, only the icon at 50 % |
| Two status palettes (theme negative/neutral, Material blue, Tailwind cyan/magenta next to Apple colours) | "⚠ 88 %" 3.46–3.67, ▲ 2.59, "Good" 3.57 (Light) | one Apple palette; badge text `Qt.darker(tone, 1.25)` in light themes |
| Neon gradient (`CardGlow`) and cyan version badge | – | neutral surface + hairline; neutral capsule |
| Three selection languages, a 3 px accent stripe | – | hover 7 % neutral, selection accent 18 / 10 %, no stripe |
| Toolbar hovers toggled via `visible`; 120/140/150/250/300 ms, linear/InOutQuad | – | 150 ms OutCubic everywhere; 3 px focus ring outside (`FocusRing`) |
| Radii 1.5, 2, 3, 4, 5, 6, 7, 8, 10, 12 | – | 4 / 6 / 8 / 12; panel 12 = tile 8 + 4 |
| Sidebar rhythm 33 px, headings at x 18 vs. 16, margins 14 / 16, width 230 | – | 32 px rhythm, one 16 px edge, 240 px |
| Section titles: capitals, accent pill with border, rule | count 3.24 (Light) | sentence case 13 px DemiBold, plain count, 24 px above |
| Pure RGB ink colours from the printer | yellow ≈ 1.1 : 1 on white | snapped to print tones, inner hairline in light themes |
| Off-grid values 1, 3, 5, 6, 7, 9, 10, 14, 17, 18, 26, 67 | – | moved to the 4 px grid (the 17 px inspector margin stays: 16 px + hairline) |

Tabular figures were already set on every live value (sizes, rates, temperatures, SMART values, counts); nothing was missing.

**Checks:** `pyright` 0 errors; `qmllint` (Qt 6.12) exit 0, 0 errors, 0 warnings outside *unqualified* (1147); contrast
scan after the change: 0 failing labels in all three schemes with a drive selected, and only the disabled toolbar buttons
(WCAG exempt) with nothing selected; compact-toolbar threshold unchanged at about 2175 px; Tab chain unchanged; right-click
test 0 messages; function test 39/39; 60 s stress run (about 4800 actions) 0 QML messages, 0 exceptions, RSS 171–201 MB,
click mode seen both ways; real-desktop screenshots with blur in Vivid Violet Dark and Breeze Light (scheme restored
afterwards).

**Not verified:** contrast over very bright wallpapers behind the 93 % glass in dark themes (measured without blur);
Orca; very large system fonts.

## 5q. Network limitations, settings dialog, notifications (2.3.0)

**Request:** fix the three known limitations (IP vs. host name, disconnect without an `fstab` entry, KWallet removal),
bring all app settings into one dialog (`Ctrl+,`, gear button, "…" of the compact toolbar) and add optional desktop
notifications; keep the single file, keyboard navigation, screen-reader names and 0 findings in `pyright` / `qmllint`.

| Area | Implementation | Check |
|---|---|---|
| IP ↔ host name | `gleiche_freigabe()`: same share (case-insensitive) and same host as text, otherwise intersecting `host_adressen()` sets; `getaddrinfo` in a helper thread, at most 1 s, cached 5 min (1 min after a failure), no second lookup while one is still running, IPv6 zone ids stripped; only called from the network thread, and only when the share matches but the host text does not | 12 unit checks with a fake resolver, including a resolver that hangs (returns after 0.3 s) |
| Disconnect without rights | `umount_braucht_root()` recognises "must be superuser", "only root", "operation not permitted", "permission denied"; the backend emits `unmountAdminOffered`, QML asks once, `unmountNetworkAdmin()` runs `pkexec umount` only for a mount point that is currently a network file system; 126/127 (cancelled) stay silent | unit checks; offscreen: prompt appears and no `pkexec` runs before the confirmation |
| KWallet | `wallet_entfernen()`: `open` / `removeEntry` / `close` on `org.kde.KWallet` through `busctl --user` (kwalletd6, then kwalletd5); `wallet_loeschen()` falls back to blanking | unit checks of the call sequence and fallbacks; on the real desktop a probe entry in DriveDeck's own folder was written, removed and confirmed gone with `hasEntry` |
| Notifications | `notifications` in `settings.json` (default off); `_warnungenPruefen()` runs on every disk and network update and once when switched on; one message per (reason, device) and session; `desktop_benachrichtigung()` tries `notify-send`, then `Notify` over D-Bus | unit checks of the fallback; a real test notification arrived on the desktop |
| Settings dialog | gear `ToolButton` (28 px × `fontGrow`, tooltip, `Accessible.name`, focus ring) in the window's Tab chain right before the inspector toggle; `Ctrl+,`; "…" menu and toolbar context menu; dialog with its own header (title aligned with the 20 px content edge), opaque surface (it was 97 % first – card text showed through, and there is no blur behind a popup), hairlines between the groups | offscreen (Breeze Dark and Light): `Ctrl+,` and the gear open it, the name field has focus, Tab cycles through all eleven controls with names, test notification, switch and slider (keyboard) are saved, the name is applied, `Esc` closes, **Warning threshold…** focuses the slider; real-desktop screenshot in Vivid Violet Dark |

**Checks:** `pyright` 0 errors; `qmllint` exit 0, 0 warnings outside *unqualified* (1131, 16 fewer than before because
the threshold popup is gone); translation check: 334 strings used, none missing or unused in any of the 12 `.po` files,
placeholders consistent, `msgfmt --check-format` clean; 23 unit checks and 20 offscreen checks passed, 0 QML messages
from DriveDeck; 60 s stress run (about 5000 actions: `Ctrl+,`, Tab and arrow keys, `Esc`, window widths 1024–2560,
inspector on/off, notifications on/off) with 0 QML messages, RSS 216–220 MB and exactly one notification for the one
drive above the threshold.

**Not verified:** a real `pkexec umount` of a share mounted through `/etc/fstab` without `user` (no such share on the test
machine); a host name that resolves to several addresses on different networks; notifications on desktops other than
Plasma.

## 5r. Header hairline alignment (2.3.1)

**Report (two screenshots):** the hairline under the sidebar header and the one under the inspector header were at
different heights; with the compact toolbar a third height appeared under the toolbar.

**Measured before (offscreen, font scale 1.09):** sidebar line y = 68, inspector line y = 100, line under the toolbar
y = 99 (compact) or 180 (ribbon); the side lines were inset by 16 px.

**Fix:** one header height `topBarH` = round(88 × fontGrow) for both side columns, split into `titleBarH` =
`topBarH` − `compactBarH` (title bar of the middle column) and a band of `compactBarH`. The middle title bar uses
`titleBarH`, so title bar + compact toolbar end exactly at `topBarH`. Side headers centre their content in the lower band,
the inspector's window buttons in the upper band; all three lines are at `topBarH` − 1 and run the full column width
(1 px short of the vertical column lines so the junction is not drawn twice). A requested height of 68–72 px was not
possible: the compact toolbar alone is 48 px and the title band needs room for the 28 px settings button.

**Check after:** y of the three lines at 2560 px (ribbon), 1900 and 1500 px (compact automatically) and 2560 px
(compact forced), nothing selected and a drive selected: **0 px difference** in every case; in compact mode the middle line
spans exactly from the sidebar's column line to the inspector's. `pyright` 0 errors, `qmllint` 0 warnings outside
*unqualified* (1134); settings-dialog test 20/20; 60 s stress run 0 QML messages, RSS 223 MB; real-desktop screenshots of
both modes in Vivid Violet Dark.

## 5s. Glass dividers and a larger sidebar (2.3.1)

**Request:** dividers 1.5–2 px with a translucent glass tint (dark `rgba(0.80, 0.86, 0.96, 0.12)`, light
`rgba(0.10, 0.14, 0.22, 0.11)`) without losing the header alignment; sidebar entries 13 px with 18 px icons and 32–34 px
rows, headings 11.5 px semi-bold, about 240 px wide, no truncation.

**Implementation:** tokens `hairline` (the new tint, used by every divider), `dividerW` = 2 (column dividers in
`SideMaterial`, the three header lines, the line under the ribbon/compact toolbar) and `sectionLineW` = 1.5 (`Hairline`,
ribbon group separators, `CompactSep`). Header lines now cover `topBarH − dividerW … topBarH`; horizontal lines stop
`dividerW` short of the vertical dividers, and the inspector content starts `16 + dividerW` from its divider. Sidebar rows
34 px × font scale, icons 18 px, labels `px13`, headings 11.5 px via point size (pixel sizes are whole numbers only). The
first measurement cut "Lokaler Datenträger" by 3 px in German, so the sidebar went from 240 to 248 px.

**Checks:** line positions at 2560 px (ribbon), 1900 px and 2560 px (compact): top and bottom of all three header lines
identical (0 px), 2 px thick, ending at `topBarH`; in compact mode the middle line spans exactly between the two
vertical dividers. No sidebar text cut off in German, English, Russian, French, Dutch and Polish. The ribbon needs 3 px
more for the wider group separators (1681 → 1684 px in German at font scale 1.09), so the compact toolbar still takes over
well above 2000 px. `pyright` 0 errors, `qmllint` 0 warnings outside *unqualified* (1145); settings-dialog test 20/20;
60 s stress run 0 QML messages, RSS 224 MB; screenshots in Breeze Dark and Light.

**Noticed, not changed:** at font scale 1.09 (offscreen) the German drive card cuts "Lokaler Datenträger" and its
free-space text by a few pixels, exactly as before this change: the cards are a fixed 340 px wide and do not grow with
the font.

## 5t. Section headers of the main area (2.3.1)

**Request:** category-style headers (12 px semi-bold capitals, 0.8 tracking, muted white/black), a rotating 12 px chevron,
the count in an accent glass capsule with a soft glow, a fading 1.5 px glass rule, a hover surface and full keyboard
support.

**Implementation:** component `SectionHeader` (replaces `SectionTitle` and the arrow-only `MouseArea`); the button part
(chevron, title, capsule) has `Accessible.role: Button`, `Accessible.name` "title, count", a `FocusRing`, `HoverHandler`
and `TapHandler`; the glow is a hidden accent rectangle blurred by `MultiEffect` (opacity 0.20, 0.34 on hover/focus),
hidden when `GraphicsInfo.api` is software. Tab chain: `enterSections()` / `sectionMove()` between the main area and the
sidebar; Backtab from the sidebar (or from the first ribbon stop without a sidebar) returns to the last header.

**Found during the check:** with `Qt.lighter(accent, 1.45)` / `Qt.darker(accent, 1.45)` the count reached only 4.06 : 1
in a dark violet scheme and 3.95 : 1 in Breeze Light (`Qt.lighter` barely lifts a dark, saturated violet). It is now
`Qt.tint(accent, white 60 % / black 50 %)`: titles and counts measured 6.0–9.9 : 1 in Breeze Dark, Breeze Light and
Vivid Violet Dark, including the hovered header.

**Checks:** header test 14/14 in all three schemes (four headers with names, Tab main → four headers → sidebar, Space
and Enter fold, a click on the title folds, Esc returns to the main area); `pyright` 0 errors, `qmllint` 0 warnings outside
*unqualified* (1157); settings-dialog test 20/20; header lines still 0 px apart; 60 s stress run 0 QML messages, RSS
225 MB. The glow and the chevron rotation were looked at on the real desktop by the user.

## 5u. System information as a hardware inspector (2.4.0)

**Request:** a freely resizable window with a remembered size and a two-column layout from 960 px, the main window's
style, a *Sensors & fans* and a *Storage & buses* category, the socket without root, `Ctrl+F` search with hit counts,
click to copy, and every label translated.

**Implementation:** `QQC2.ApplicationWindow` `hwWin` (min. 820 × 580, start 1180 × 780) replaces the modal dialog;
`openHardware()` restores size and maximized state from `backend.hwWindow`, `saveHwWindow()` stores the last windowed size
on close. Cards are distributed greedily into the shorter column. `hwmon_lesen()` / `_sensorGruppen()` (min/max per sensor
and session) run in a thread that `setSensorsActive()` starts when the window becomes visible and stops when it hides.
`sammle_busse()` (PCI classes via `lspci -vmmk`, `/sys/bus/pci/devices/*/nvme`, `/sys/class/ata_link`,
`/sys/bus/usb/devices`) and `sockel_ableiten()`. `_gruppe()` now translates titles and keys and keeps `en` / `ven` for
the English export.

**Found during the work:**
- **qmllint analysed only part of the file.** With the new window the *unqualified* count dropped from 1157 to 325 while
  the exit code stayed 0: the warnings ended at line 2435, just before the window. Removing pieces showed that JavaScript
  callbacks (`map`, `filter`, `reduce`, `find` with a function) stop the analysis for the rest of the file. The window
  now uses plain loops; the whole file is analysed again (1184 *unqualified*, last at line 6256 of 6319), which also
  surfaced 12 real `missing-property` findings (`contentY` on `ScrollView.contentItem`) that are fixed with `as Flickable`.
- **Row index past the end:** the window stress run showed "Cannot read property 'k' of undefined" when a search
  shortened the list while a row was chosen; the choice is now clamped and copying checks its argument.
- `raise()` is not supported on Wayland and only printed a warning; `requestActivate()` is enough.
- Unconnected mainboard probes reported −1 °C; temperatures outside 0–127 °C and fan headers that never turned are hidden.
- The chipset "B650M" (form factor suffix) was not recognised for the socket.

**Checks:** window test 21/21 in Breeze Dark, Breeze Light and Vivid Violet Dark (opens at 1180 × 780 with min. 820 × 580,
one column at 900 px, two at 1500 px, arrow keys in the categories, Tab into the content, Enter copies, `Ctrl+F` focuses
the search, "nvme" finds the two NVMe controllers and shows hit counts, `Esc` clears and then closes, a click copies,
sensors with min/max, the size is saved); without sensors 20/20 with the explanation; window stress run 40 s (2236
actions, 113 re-openings, resizing, searching, switching) 0 QML messages, RSS 211 MB, sensor thread stopped after close;
real data: two NVMe drives at PCIe 4.0 x4, eleven USB devices from 12 Mb/s to 10 Gb/s, "AM4 (derived from the X570
chipset)", k10temp, NVMe, DIMM, nct6797, NZXT X53 and the RTX 4080; translation check: all 12 `.po` files complete
(445 entries); `pyright` 0 errors; settings, header and line tests unchanged; 60 s main-window stress run 0 QML messages.

**Not verified:** the window on the real desktop (the user looks at it before committing); AMD/Intel GPUs in the sensor
list; USB4/Thunderbolt speeds; at 1180 px with a larger font scale the content is below 960 px and stays one column.

## 5v. Card rows, merged cards and the Network tab (2.4.0)

**Request:** logical pairs of equal height instead of shortest-column masonry, full-width cards for lists and tables,
merged memory sensors and controllers, calm card titles, the remaining English values translated, and a Network tab with
the active connection, its adapter and data usage (session, today, week, month; `vnstat` plus an own counter that
survives reboots).

**Implementation:** `zeilen()` builds rows of two cards in report order (a `wide` card or one left over gets a row of its
own); every row is a `RowLayout` whose cards use `Layout.fillHeight`, so both cards take the taller height. `_gruppe()`
learned `breit` (full width), `spalten` (table header, rows as cell lists) and value pairs (translated, English) through
`_zw()` / `_verbinde()`. `netz_live()` builds the Network tab every 2 s while the window is open; `NetzZaehler` keeps the
daily totals in `net_usage.json` (background sample every 60 s, saved at most every 5 minutes and in `shutdown()`).

**Checks:** card rows measured in every tab in Breeze Dark and Light: top and height of the two cards of a row differ by
**0 px** (overview 3 pairs; CPU 2 pairs + 1; GPU 1 + 1; memory 1; storage 2 + 1; sensors 3 + 1; system 1 + 4; network 1 + 2);
counter unit tests 10/10 (first run, growth, reset without reboot, reboot via `boot_id`, reload without double counting,
today/week/month boundaries, broken file); window test 21/21 (20/20 without sensors); window stress run 40 s (2203
actions, 111 re-openings) and main-window stress run 60 s with 0 QML messages; settings, header and line tests unchanged;
`pyright` 0 errors, `qmllint` 0 warnings outside *unqualified* (1196, analysed to line 6298 of 6363); all 12 `.po` files
complete (480 entries). Real data: enp38s0 at 1000 Mb/s full duplex, IPv4/IPv6, gateway and DNS behind systemd-resolved,
Intel I211 at PCIe 1.0 x1, data usage table with live rate.

**vnstat (installed afterwards, 2.14):** the service runs, but a fresh database has no day entries yet – the parser then
returns nothing and the own counter stays in use. Using vnstat as soon as it had a few minutes of data would have shown
only those minutes for today, the week and the month, so the source is now chosen **per period**: vnstat only when its
database was created before the period began. Tested with the real (empty) output and simulated output: created today →
own counter; created 60 days ago → vnstat for all periods; created yesterday → vnstat for today, own counter for week and
month, and the source line names both ("vnstat since … · counted by DriveDeck since …"); 7/7.

**Not verified:** vnstat with real day entries (the database was minutes old); the first day after installing DriveDeck
counts all traffic since the last boot as "today"; Wi-Fi without a link speed in sysfs.

## 5w. Sensor card grouping and fan control (2.4.0 draft; the write part was removed again in 5x)

**Request:** sensor cards of similar size side by side (CPU + GPU, memory + liquid cooler, drives in pairs), the mainboard
card over the full width with temperatures and fans in two columns, the fan control state (BIOS vs. `fancontrol`) and
optional PWM presets through `pkexec` with a 30 % floor in manual mode.

**Implementation:** `_sensorGruppen()` sorts temperatures before fans (`col` 0/1), marks a card with more than six
readings `wide` and, when it has both kinds, `split`; narrow cards keep the CPU → GPU → memory → cooler → drives order and
wide cards are placed after the first two pairs. In QML the rows of a card sit in a `GridLayout` (one column, or two with
explicit `Layout.row`/`Layout.column` when split and the window shows two columns); the fan control row (`col` 2) spans
both columns, and its key column matches the left column so the values line up. `luefter_regelung()` reads
`pwmN_enable`/`pwmN` and the fancontrol state; `pwm_auftraege()` builds `N:enable:pwm` jobs (and saves the automatic
state before the first manual preset), `pwm_schreiben()` writes directly when the files are writable, otherwise runs
`PWM_ROOT_SKRIPT` once through `pkexec` in a thread (`fanBusy` disables the buttons meanwhile; 126/127 = cancelled,
silent; other exit codes are reported). The hardware window's repeaters now take counts as models and read their data by
index: before, every 2 s sensor update replaced the whole JavaScript array and rebuilt every card – a preset button
would have been destroyed between press and release, and hover and tooltips flickered.

**Safety:** the root helper validates everything itself (path `/sys/class/hwmon/hwmon` + digits only, so no `..`;
exactly three numeric fields; mode ≤ 5; duty ≤ 255; channel must exist) and raises manual duty below 77 to 77. Only
chips classified as *Mainboard* get the row; liquid coolers (e.g. the X53 here) and GPUs are never written. Presets
are disabled while `fancontrol` runs. *BIOS auto* without a saved state does not guess a mode but explains that the
BIOS restores it at the next restart. A pump on a mainboard header slows down with the other headers – the tooltip
says so.

**Checks:** unit tests on a fake hwmon tree 26/26 (channel detection, BIOS/manual/mixed/daemon states, preset
recognition, snapshot written once and kept, restore jobs, missing snapshot, direct write with floor, and the real root
script: quiet preset, 30 % clamp, rejected `..` path, foreign directory, duty > 255, mode > 5, injected characters, two
or four fields, missing channel). Window test of the sensors tab 14/14 in Breeze Dark, Breeze Light and German: rows
*CPU + GPU*, *Memory + Liquid cooler*, *Mainboard* (6 temperatures | 4 fans, columns 589/590 px), *NVMe + NVMe*;
pairs 0 px apart; fan control row last and full width; four presets with *BIOS auto* checked; a click on *Quiet* calls
the writer with `1:1:115` for hwmon5 and saves the snapshot but does not copy the row; a click on the row still copies;
buttons and rows survive a sensor update. Narrow window (one column) 8/8. All tabs still 0 px; window test 21/21
(20/20 without sensors); window stress run without leaks, sensor thread stops after closing. `pyright` 0 errors,
`qmllint` 0 warnings outside *unqualified* (1222, analysed to line 6383 of 6448); 14 new texts in all 12 `.po` files
(495 entries).

**Not verified:** a real `pkexec` write to the nct6797 (it needs the user's password; the helper was run against a fake
tree, and the real PWM state – all seven channels in mode 5 – was only read); how the presets look in the real Breeze
style (offscreen draws no button icons, so the check mark of the active preset was confirmed as a property only).

## 5x. Fan control back to read-only (2.4.0)

**Request:** keep the hardware inspector a clean, read-only monitor without root changes: remove the four presets, the
`pkexec` root helper, the PWM write functions and the `fan_bios.json` logic; keep the two-column mainboard card and the
plain *Fan control* info row; remove the texts that are no longer needed.

**Removed:** `FAN_BIOS`, `PWM_MIN`, `FAN_PRESETS`, `PWM_ROOT_SKRIPT`, `_fan_kennung()`, `fan_bios_lesen()`,
`fan_bios_speichern()`, `pwm_auftraege()`, `pwm_schreiben()`; in the backend `fanBusy`/`fanBusyChanged`, `_fanFertig`,
`setFanPreset()` and `_fanErgebnis()`; in QML `hwWin.fanPresets`, the `hwFanWahl` flow with its buttons and `hwFanHover`
(the row tooltip shows on hover again without the exception). The sensor items no longer carry a `fanctl` object.
8 texts left all 12 `.po` files ("BIOS auto", "Quiet {p}", "Performance {p}", "Max {p}", the two button tooltips and the
two error messages), now 487 entries each; `.mo` recompiled.

**Kept:** `pwm_kanaele()` and `fancontrol_aktiv()` (only read `pwmN_enable`, `pwmN` and `systemctl is-active`), and
`luefter_regelung()`, which now returns only `{v, ven}`: "fancontrol active", "BIOS automatic", or "Manual · N %" when
another tool (pwmconfig, a vendor tool) has set the outputs to manual – showing "BIOS automatic" there would be wrong.
The split card (temperatures | fans) and the full-width info row are unchanged; the count-model repeaters from 5w stay.

**Not removed:** an existing `~/.local/share/drivedeck/fan_bios.json` from testing the draft is no longer read or
written; it is left in place (DriveDeck deletes no user files on its own) and can simply be deleted. Note: `uninstall.sh --purge` does not remove it either – it only clears `~/.config/drivedeck` and the caches; `net_usage.json` in the same folder stays as well.
The real PWM state here is again all seven channels in mode 5 (SmartFan IV).

**Checks:** unit tests on a fake hwmon tree 9/9 (channel detection; BIOS, manual-set-elsewhere and fancontrol states;
five calls leave every file byte- and mtime-identical; no `fan_bios.json` is created; a chip without PWM gives no row;
none of the removed module or backend symbols exist). Window test of the sensors tab 12/12 in Breeze Dark, Breeze
Light and German: rows *CPU + GPU*, *Memory + Liquid cooler*, *Mainboard* (6 temperatures | 4 fans), *NVMe + NVMe*,
pairs 0 px apart, two equal columns, the info row last and full width with "BIOS automatic" / "BIOS-Automatik", no
preset buttons, no write slot, rows survive a sensor update, a click on the row copies it; narrow window (one column)
4/4. Window test 21/21 in Breeze Dark and Light; window stress run without leaks, sensor thread stops after closing.
`pyright` 0 errors, `qmllint` 0 warnings outside *unqualified* (1215, analysed to line 6356 of 6421).

**Not verified:** the card on the real desktop with the real Breeze style.

## 5y. Glanceable hardware window (after 2.4.0)

**Request:** a "glanceable and data-driven" refresh of the system data window across all hardware tabs: a hero header
(product name 16 px bold, glass badge), 3–4 KPI tiles (14 px semi-bold value, 11 px label), secondary details in two
columns, shortened technical strings with the full value in the tooltip and when copying, display tiles, and version
pills for the graphics APIs; click-to-copy, keyboard navigation, `Ctrl+F` and the 1.5 px glass lines kept. Three previews
were rendered with the real hardware data (A data sheet, B tiles, C instrument); the user chose **B**.

**Data model:** `_gruppe()` takes `hero`, `badges`, `icon` and `akzent`, and every value may carry its presentation:
`role` (`hero`, `sub`, `kpi`, `mon`, or none for a row), `d` (short display text), `tl` (tile label), `ts` (tile subline),
`mon` (display data). `v`/`ven` always keep the full value, so search, click-to-copy and the exported report are complete.
The order of the items is header → subline → tiles → rows, which is also the keyboard order (`flach`). New helpers:
`_cpu_kurz()`, `_mal()` (× in PCIe links), `_ohne_klammer()`, `_datum_lokal()`, `_edid()` (name and diagonal from the
detailed timing descriptor), `bildschirme()` (`kscreen-doctor -j`, fallback DRM modes), `sensor_titel()`.
`lire_specs()` gained `hero`, `sub`, `badges`, `kpis`, `rest` (the `lines` used by "Copy specs" and the inspector are
unchanged).

**QML:** `GlassPill` component and `win.accentInk`; per card `held` and `rollen` (indices per role, plain loops only –
see 5u); the hero header (selected while the header or one of its subline items is chosen; a click copies the full product
name), a KPI `GridLayout` (columns from the card width, even wrapping), a display-tile `GridLayout`, and in the row grid a
`raster` mode whose positions come from `hwWin.raster(items, zeichen)` (short values in pairs, a value longer than the
half column allows spans both; a hole on the right is filled by the next short value). The column width is derived from
the card width, not from the grid, so there is no binding loop. Rows show `d || v` and the full `v` in the tooltip.

**Found during the work:**
- At 820–1040 px in German the footer ("Speicherbänke lesen (Administrator)" plus the invisible copied label) made the
  root `ColumnLayout` lay out at 1037 px, so header, content and footer ran past the right edge. Reproduced with the
  committed 2.4.0 as well, so not caused by the refresh; fixed with an icon-only button below 1100 px and a shrinkable label
  (minimum now 787 px).
- Here `kscreen-doctor` names a different preferred mode id than the current one (the monitor runs at 2560 × 1440 and
  164 Hz), so the tile said "not preferred"; "Preferred" now compares the resolution, not the mode id.
- The PCIe "now" row was shown even when it equalled the maximum; it now appears only when the link is lower.

**Checks:** new window test 37/37 in Breeze Dark and Light (German, 1500 px) and 36/36 at 900 px: card pairs 0 px apart in
the overview, CPU, GPU, memory, storage and sensors tabs; tiles inside their cards; two hero headers in the CPU tab with
"AMD Ryzen 9 5900X" in 16 px bold and the subline; tiles "12C / 24T", "5,04 GHz", "64 MiB", "amd-pstate-epp" in one row;
the detail raster has two columns; ↓ selects the header, Enter copies "Model: AMD Ryzen 9 5900X 12-Core Processor", four
more ↓ reach the first tile and Ctrl+C copies "12 cores / 24 threads"; a click on a tile copies it; the kernel-module row
shows "620.73.04 · Open Kernel Module" and copies the full NVIDIA string; the API tiles read "OpenGL 4.6.0", "OpenGL ES
3.2", "Vulkan 1.4.363"; one display tile "2560 × 1440" copies "DP-3: …"; searching "5900X" keeps the hero header,
"vulkan" switches to the GPU tab. English at 820 and 1500 px: all checks except the test's own expectation of a decimal
comma. Window test 21/21 (Dark, Light), sensors 12/12 (Dark, Light) and 4/4 narrow, fan unit tests 9/9, window stress run
and main-window stress run (60 s, 5010 actions, 221 MB) without QML messages. `pyright` 0 errors, `qmllint` 0 warnings
outside *unqualified* (1304, analysed to line 6782 of 6847). All 12 `.po` files complete (515 entries).

**Not verified:** the real desktop with the user's colour scheme and icon theme (offscreen renders Breeze icons only);
refresh rate and scaling inside the window (offscreen `kscreen-doctor` cannot reach the compositor; verified from the
shell: DP-3, 164 Hz, 100 %); AMD and Intel GPUs (VRAM from sysfs, no power-limit or clock tiles); several displays side by
side; machines where `dmidecode` was run (memory speed and slot tiles).

## 5z. Optional live displays and monochrome toolbar icons (issue #4, after 2.4.0)

**Request (GitHub issue #4 by Sadi58):** make the title-bar monitor, the drive temperature and the drive I/O display
optional, offer monochrome toolbar icons, offer the system window decoration, and avoid the duplicate settings entry.
Agreed with the user: everything except the system window decoration, which needs its own work (frameless window, own
buttons, resize grips, blur region and corner radius are tied together; on Wayland the flags cannot be switched
reliably at run time).

**Implementation:** four new keys in `settings.json` – `title_monitor`, `drive_temp`, `drive_io` (default on: only
`false` turns them off) and `mono_toolbar_icons` (default off) – with the backend properties `titleMonitor`, `driveTemp`,
`driveIo`, `monoToolbarIcons` (one `displayPrefsChanged` signal, one `_anzeige()` setter, saved delayed like the other
settings). QML: `miniTele`, `tempChip` (and its part of the card's screen-reader name) and `ioArea` add the setting to
their `visible`; `QuickBtn` and `CompactBtn` take `barIconsMono[...]` (from `bar_icons_mono()`, resolved once in the GUI
thread: the first existing `-symbolic` name, else the normal icon) and draw it with `isMask` in the text colour. The
settings dialog has a "Monochrome toolbar icons" switch and a "Live displays" group with three check boxes; the title-bar
entry explains in a tooltip that it only appears while neither the inspector nor the ribbon panel shows the values.
The compact toolbar's "…" button and its one-item menu are removed; "Show and options" left the `.po` files.

**Not changed on purpose:** the sampling threads keep running when a display is off – the inspector (activity and
storage I/O), the ribbon telemetry and the drive properties use the same data.

**Checks:** new test 16/16 in Breeze Dark and Light: defaults on/off as above; no overflow button in the compact toolbar;
`Ctrl+,` opens the dialog with all four new controls, reachable with Tab; monochrome mode masks all 12 toolbar icons with
symbolic names (`document-properties-symbolic` … `user-trash-symbolic`) and switches back; temperature chips (5) and
I/O areas (3) disappear when switched off; the title-bar monitor appears in a 1000 px window and disappears when switched
off; the four keys are written to `settings.json` and read back. Settings test 20/20 (its Tab walk now takes 30 steps
because the dialog has four more controls), window test 21/21, hardware window test 37/37, main-window stress run 60 s
(4928 actions, 228 MB) without QML messages; screenshots of the ribbon and the compact toolbar in monochrome (Breeze Dark
and Light). `pyright` 0 errors, `qmllint` 0 warnings outside *unqualified* (1321, analysed to line 6810 of 6875); all 12
`.po` files complete (520 entries).

**Not verified:** monochrome icons with the user's own icon theme on the real desktop.

## 5aa. Pre-release audit for 2.5.0 (2026-11-28)

A structured audit before tagging: static analysis, the new features and their edge cases, design consistency in three
colour schemes, and a combined stress run. All harnesses run offscreen (section 7). Findings were fixed at once and the
affected checks run again; the numbers below are from the final run on the release state.

### 1. Static analysis

| Check | Result |
|---|---|
| `pyright` 1.1.414 | 0 errors, 0 warnings |
| `qmllint` on `--dump-qml` (6886 lines) | 0 warnings outside *unqualified* (1322, the known context-property pattern); a probe line with an unqualified access inserted at line 6885 of 6888 is reported, so the analysis reaches the end of the file |
| Translations (12 `.po` + English) | 508 entries each, 0 empty, 0 placeholder mismatches, every `.mo` identical to its `.po` (checked with `gettext`), 0 texts used by the code without a translation |

**Fixed:** 12 keys that the redesign of the hardware window left behind ("BIOS / UEFI", "Compatibility", "Date",
"Display server", "Instance version", "Logical CPUs", "Memory controller", "Outputs", "Running at", "Slots", "Version",
"{mode} (preferred mode)") were removed from all languages; "Show and options" (the old "…" menu) was already gone.

### 2. Features and regressions

**System information window** – all 8 categories at 1500, 1180, 900 and 820 px (VividViolet, English; German at 1500
and 1180): card pairs 0 px apart (top and height), one column at 900 and 820 px, nothing past the right window edge
(header, content, footer), no visible text with empty brackets or dangling separators – 25/25 (two columns) and 33/33
(one column) per width. Hero headers, tiles, keyboard (↓/Enter/Ctrl+C), search and copying: 37/37.
- **Finding, fixed:** at its own start size (1180 × 780) the window showed one column, because two columns began at
  960 px of content width and the content is 951 px wide there. The threshold is now 900 px.
- **Finding, fixed:** the hero title reserved a flat 190 px for the badges, so "NVIDIA GeForce RTX 4080 SUPER" and the
  mainboard name were cut at 1180 px. The title now subtracts the real badge width (computed from the card width, not
  from its own row – the first attempt caused a "recursive rearrange" loop, caught by the warning check) and shows the
  full name in a tooltip when it is still too long.

**Displays** – unit test 17/17 (together with the sensor and icon checks below): without `kscreen-doctor`, and with
garbage, empty, `null`, list-shaped or disabled-output answers, the DRM mode list is used; the screen text has no empty
parts and the resolution and connector pills are never empty.
- **Finding, fixed:** `kscreen-doctor` inherited DriveDeck's `QT_QPA_PLATFORM`. Started with a forced platform (xcb,
  offscreen) KScreen could not reach the compositor, so refresh rate and scaling were missing. The variable is now
  removed for that call; even the offscreen process now gets "DP-3 · 164 Hz · 100 %".

**Sensors & fans, read-only** – none of the old write paths exist (`PWM_ROOT_SKRIPT`, `pwm_schreiben`, `pwm_auftraege`,
`fan_bios`, `setFanPreset`); while reading all chips and the fan-control state only `nvidia-smi` and `systemctl` are
started and nothing under `/sys` is opened for writing; the sensor thread stops when the window closes.

**vnstat and the own traffic counter** – 20/20: fresh vnstat database without day values → own counter; created today →
own counter; created yesterday → today from vnstat, week and month from the own counter, mixed source line; 60 days old →
vnstat only; no vnstat or a broken answer → own counter; first run, growth, reload in the same boot (no double count),
reboot through `boot_id`, counter reset without a reboot; no temporary files left; a half-written `net_usage.json` is
replaced by a fresh start; four threads writing at once always leave valid JSON (`schreibe_atomar`: temp file, `fsync`,
`os.replace`).
- **Finding, fixed:** with the vnstat service stopped, `vnstat --json` keeps returning the old database and today, this
  week and this month froze. vnstat stamps every save (`updated.timestamp`, every 5 minutes, every 30 when all
  interfaces are offline); when the newest stamp is older than 45 minutes DriveDeck uses its own counter. Tested with
  1 h (own counter), 20 min (vnstat) and an old vnstat without the stamp (vnstat).

**Issue #4 options** – 20/20 in Breeze Dark, Breeze Light and VividViolet: defaults, no "…" button, all four controls in
the dialog and in its Tab order, live switching without restart, saved and read back from `settings.json`; while
temperature and activity are hidden on the cards both sampling threads keep running (checked after more than one 5 s
temperature cycle) and the inspector still has the values; switched on again, the chips appear at once. Monochrome
icons: with a theme that has no `-symbolic` icons the normal names are used (drawn as a mask), and with no icon at all
the last fallback name, never an empty source.

### 3. Design consistency and stress

**Contrast** (WCAG, computed from the scheme files with the same mixes as the QML):

| | Breeze Dark | Breeze Light | VividViolet |
|---|---|---|---|
| tile value | 13.99 | 13.10 | 9.74 |
| tile label (secondary) | 7.64 | 5.61 | 5.61 |
| row key on card | 8.55 | 5.86 | 6.17 |
| tile subline (tertiary) | 6.34 | 4.68 | 4.75 |
| accent value on API tile | 9.97 | 6.78 | 7.73 |
| accent badge text | 8.92 | 6.45 | 7.39 |

All ≥ 4.5 : 1. Radii stay on the token scale (cards 12, tiles and rows 8, pills half their height), dividers in the
window are the 1.5 px glass lines. **Fixed:** the device-symbol tile of the hero header used a radius of 10 px, off the
4/6/8/12 scale; it now uses the card radius (8 px).

**Window and keyboard tests in all three schemes** – window test 21/21, hardware window 37/37, sensors 12/12, settings
20/20 each (Tab chain, `Ctrl+,`, `Ctrl+F`, arrows, Enter/`Ctrl+C`, `Esc`); no `TypeError`, `ReferenceError`, binding loop
or "recursive rearrange" in any run (the only message is the harness's own "icon theme not found").

**Combined stress run** (VividViolet, 90 s): 421 random compound actions – opening the hardware window, switching
categories, searching, arrow keys and Enter, resizing it to 820–1500 px, closing it; opening the settings with `Ctrl+,`,
tabbing and `Esc`; toggling the five display settings; resizing the main window to 1000–2400 px. RSS 203–229 MB without
growth, no QML errors; after closing no worker thread is alive and the stop flag is set.

### 4. Previews

`preview.png` (main window, 2200 px), `preview-settings.png` (settings with the new options), `preview-specs.png`
(GPU & Display) and `preview-specs-cpu.png` (CPU & Board) were rendered offscreen with a copy of the desktop's colour
scheme, icon theme, fonts and Kvantum style, in English, with the placeholder IP 192.168.1.10; nothing was written to the
real configuration.

### Not verified

The real desktop with blur (the previews are opaque offscreen renders); X11 sessions; AMD and Intel GPUs; several
monitors; memory tiles after `dmidecode`; vnstat with a database that is weeks old on this machine (simulated only).

## 5ab. Window button styles and the system window frame (issue #5, after 2.5.0)

**Request (GitHub issue #5 by Sadi58):** a choice between DriveDeck's own window decoration and the system decoration of
KWin, or as a first step at least Breeze-style window buttons next to the traffic lights. Done in two steps.

**Step 1 – button style and order.** `settings.json` gets `window_buttons` (`traffic` | `plasma`), the backend
`windowButtons`/`setWindowButtons`. `WinBtn` learned `plasma`: 24 px, transparent at rest, the Breeze symbols (chevron
down, chevron up, diamond, cross) stroked in the text colour, a round 13 % surface on hover or keyboard focus (22 %
pressed), *Close* `#da4453` with a white cross. `kwin_knopf_reihenfolge()` reads `ButtonsOnLeft` + `ButtonsOnRight` from
`kwinrc` (I, A, X) and returns the order; missing buttons go last, an unreadable file gives min/max/close. The three
buttons are now a `Repeater` over that order; their Tab neighbours come from the repeater, and the window's Tab chain
uses `focusWinButtons()` instead of fixed ids.

**Step 2 – system frame.** `system_decoration` in `settings.json`; the value at start is `winDecoInit` and decides
`win.sysDeko` for the session: `flags` without `FramelessWindowHint`, `framed` false (no resize grips, no outline,
`cornerR` 0, so the blur region is the whole window), no own window buttons, no own window title or rename pencil, and a
32 px title band instead of 40 (`titleBarH`, with `topBarH` = compact band + title band, so every header line still ends
on `topBarH`). The setting is applied at the next start; *Restart now* sets `_NEUSTART`, saves the settings at once and
closes the window, and after the normal clean-up `__main__` replaces the process with the same command line
(`os.execv`; the single-instance server is already gone). Without own buttons the Tab chain goes from the inspector
toggle straight back to the main area, and Shift+Tab from the main area to the end of the ribbon.

**Problems found while testing:**
- `EditPencil` hides itself through `visible: opacity > 0`; a first version set `visible` on the instance and would have
  left an invisible, clickable pencil in the title band. It now only sets `shown`.
- A test screenshot showed a folder icon floating over the settings dialog. The item at that spot was the *Videos* card
  icon under the dialog (z 0, below the overlay at 1 000 001; the overlay held only the dim layer and the dialog). The
  same sequence (70 × Tab, then `Ctrl+,`) with a real icon theme shows nothing: it is the placeholder icon of the
  theme-less test environment, not a fault of DriveDeck.

**Checks:** new test 16/16 with the own frame (frameless window, title band unchanged, buttons in KWin order, traffic
lights 16 px by default, the combo box switches to Plasma style, 24 px and transparent at rest, *Close* turns `#da4453` on
hover, Tab reaches the three buttons in order, the frame switch shows the restart hint and the button, the window keeps
its frame until the restart, `settings.json` is written, *Restart now* sets the restart flag) and 12/12 with the system
frame (window not frameless, no own buttons, no own title, 32 px title band, `topBarH` = 48 + 32, `cornerR` 0, no grips,
button style disabled, no restart hint, the Tab chain cycles without getting stuck, Shift+Tab from the main area), both
in Breeze Dark, Breeze Light and VividViolet; a reversed KWin order (`ButtonsOnLeft=XM`, `ButtonsOnRight=AI`) gives
close/max/min and is followed by Tab; missing, broken and partial `kwinrc` files give a full order. Header lines on one
line with both frames (9/9 each). Unchanged: settings 20/20, issue #4 options 20/20, window test 21/21, hardware window
37/37, sensors 12/12, combined stress run (421 actions, RSS 208–232 MB, no QML errors, no thread left). `pyright` 0
errors, `qmllint` 0 warnings outside *unqualified* (1344; a probe at line 6984 of 6987 is reported, so the whole file is
analysed); 516 translations per language (8 new texts).

**Not verified:** the system frame on the real desktop with KWin (Breeze, Aurorae/*Sweet*), on Wayland and on X11 –
offscreen has no window manager; the restart itself (`os.execv`) on the desktop.

---

## 5ac. End-to-end master audit for 2.5.1 (2026-11-28)

**Scope:** `drivedeck.py`, `install.sh`, `uninstall.sh` and `locale/`, from the Fenestra fork up to commit `ca184d1`, in six
phases: dead code, visual audit, functions, dependencies/installer/translations, a long run, wrap-up. Every finding was
fixed at once and checked again. The version is now **2.5.1**; the *Unreleased* entry of the CHANGELOG became 2.5.1.

**Dead code removed:**
- The update check inherited from Fenestra, which was never active in this fork: `MAJ_CONFIG`, `MAJ_API`, `MAJ_PAGE`,
  `MAJ_INTERVALLE`, `_version_tuple`, `charger_maj`, `enregistrer_maj`, `lire_derniere_version`, the signal
  `updateAvailable`, `_verifierMaj`/`_verifierMajWork`, the properties `updateCheck`/`updateSupported`/`setUpdateCheck`,
  the settings checkbox *Check for a new version once a week* and the `majBandeau` banner. DriveDeck now makes no network
  request of its own (README says so).
- QML: the unused `glassHead`, `themeProbe.negative`/`neutral` and 11 ids nobody referenced.
- Three translations that no longer had a source text (the two update texts and *View*); 513 per language now.
- Kept on purpose: `--dump-qml`, `DRIVEDECK_QML`, `DRIVEDECK_MULTI` and all fallbacks.
- `pyright` with `reportUnusedImport/Variable/Function/Class` switched on: 0 errors, 0 warnings (three module globals
  got explicit `str | None` types, an unused return value is now `_frei`).

**Fixed:**
- *Black ink invisible:* only the exact colour `#000000` was replaced by the theme's text colour; a black cartridge that
  reports `#222222` (colour derived from its name) stayed almost invisible on a dark card. The delegate now reads
  `farbe.hslLightness`, and every ink below 0.2 is drawn in the text colour.
- *Truncated text without tooltip:* new inline component `ElideLabel` (elide right, tooltip with the full text after
  400 ms, only when truncated). Used for the hardware card titles, the hero subline, network and printer names and
  status lines, inspector host/OS/status, the drive card name and the hardware categories. Found at window 1180 with
  *MPG X570 GAMING PRO CARBON WIFI*.
- *Category list in long languages:* the hardware window's category column had a fixed width and cut longer translated
  labels; it is now measured with `FontMetrics.advanceWidth` (208–280 px × text scale).
- *Screen readers:* the main key handler had no role or name; now `Accessible.List` with a name that says which view
  and how many items are shown (`keyHandlerName()`).
- *`uninstall.sh --purge`* left `~/.local/share/drivedeck` (data-usage counter `net_usage.json`, old `fan_bios.json`);
  it is now removed too.
- *Tooltips:* four tooltips showed a literal `\n`; the Python string now carries `\\n`.
- *Radii:* two hard-coded radii now use the tokens `win.rCard` and `win.rSmall` (0 with the system frame).
- `.po` headers completed (project, version, language, plural forms); all `.mo` rebuilt with `msgfmt --check`.

**Checks (all offscreen, in Breeze Dark, Breeze Light and VividViolet unless noted):**
- `qmllint` over the whole `--dump-qml` output: 6961 lines, only *unqualified* (1339); a probe at line 6961 of 6962 is
  reported, so the file is analysed to the end.
- Main window at 2560/1920/1440/1180/900/820 px, with the own and the system frame: 258/258 (header lines 0 px apart,
  ribbon, 48 px compact bar × text scale, inspector wrap).
- Hardware window, 8 tabs at 1500/1180/900/820 px: 444/444. Card pairs flush, one column below a content width of 900 px
  (about 1130 px window, as designed in 5aa), no footer overflow, no truncated title without tooltip.
- Contrast computed per WCAG 2.1 from the `.colors` files, including badges, KPI tiles and ink bars: no pair below 4.5:1.
- Tabular figures: 191 of 239 labels with digits use `tnum`; the other 48 are names and model strings.
- Functions 29/29: Btrfs home, mount/unmount/safe remove (stubbed), no flicker on updates, USB change, pinning by drag
  and drop, single/double click, SMART via udisks2, USB bridge fallbacks with a single `pkexec`, hwmon and `nvidia-smi`
  min/max, fans read-only, kscreen fallback, vnstat logic, atomic `net_usage.json` with `boot_id`, settings persistence,
  issue #4/#5 including `kwinrc` order and restart, SMB/KWallet, CUPS test page, inks, scanner de-duplication, input
  device → KCM.
- Restart (`os.execv`) verified end to end offscreen: the new process starts with the same arguments and the new frame
  setting.
- Keyboard 16/16 with both frames: no Tab trap, Ctrl+F, Ctrl+C, F5, Esc; `Accessible.name` on every focusable item.
- Without `numpy`, `vnstat`, `sensors`, `smartctl`, `glxinfo`, `vulkaninfo`, `kscreen-doctor`, `notify-send` (each alone
  and all together): 39/39, no exception, the affected cards show a hint instead of values.
- Installer 25/25: `bash -n` and `shellcheck` clean, file modes, PyQt6 hint, extras, `--purge`.
- Translations, 13 languages: every source text translated, placeholders identical, no orphans, no truncated label
  without tooltip. The three ja/zh hits (*空き 109.9 GB*, *可用 109.9 GB*) are false alarms of the script: the short free
  label has a tooltip with the full sentence.
- Unchanged suites: unit 23, audit_unit 17, audit_netz 20, fan unit 9; per scheme issue #5, header lines, window, issue
  #4, hardware, glance (German 37/37), sensors.

**Long run:** two runs of 105 minutes each, about 9 000 random actions per run (tabs, hardware window, search, settings,
properties, toggles, view switch, minimise, resize, button style, idle). Run A on the code before the last fixes, run B on
the final code. RSS in MB every 5 minutes:

| min | 0 | 5 | 10 | 15 | 20 | 25 | 30 | 35 | 40 | 45 | 50 | 55 | 60 | 65 | 70 | 75 | 80 | 85 | 90 | 95 | 100 | 105 |
|-----|---|---|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|-----|-----|
| A | 196 | 216 | 226 | 218 | 217 | 215 | 219 | 211 | 220 | 208 | 217 | 232 | 220 | 221 | 214 | 220 | 215 | 212 | 220 | 218 | 220 | 222 |
| B | 196 | 216 | 224 | 221 | 211 | 216 | 216 | 221 | 218 | 208 | 217 | 212 | 219 | 213 | 216 | 219 | 212 | 219 | 215 | 213 | 214 | 218 |

After the warm-up both stay flat (B: 216 → 218 MB, maximum 224). Threads 11–13, at most two short-lived child processes.
Both runs: 0 QML runtime warnings (the only message is the missing *Colorful-Dark-Icons* theme of the test HOME), no
thread and no child process left after exit, no blocked command.

**Problems in the test setup:**
- A first version of the long run wrapped the harness in `dbus-run-session` to switch colour schemes at runtime. The
  private bus auto-started portals, KWallet and the activity manager against the real Wayland session and closed other
  applications on the desktop twice. Abandoned; the three schemes are covered by separate runs. Switching the scheme
  while DriveDeck runs is therefore not tested.
- `QTest.keyClicks` on a `QQuickWindow` ended the first long run with a fatal error; keys are now sent one by one.

---

## 5ad. Startup time (after 2.5.1, 2026-11-29)

**Goal:** the main window should appear almost at once instead of after a noticeable pause.

### How it is measured

The program measures itself now: `DRIVEDECK_PROFILE=1 drivedeck` prints, after the first frame has been drawn
(`frameSwapped`), how long each step took and the time since the process started. The process start comes from
`/proc/self/stat`, so it includes the Python interpreter. `DRIVEDECK_PROFILE=exit` also closes the window after
that frame, which is useful for a series of runs.

For this audit each version was started 11 times with a copy of the user's settings and caches, in a hidden X server
(Xvfb, software OpenGL) and on the offscreen platform. A background process allowlist was active (no launched programs,
no notifications). The first run only fills the caches; the table shows the median of the other ten runs.

| | before (2.5.1) | after |
|---|---|---|
| Xvfb (X11, llvmpipe), first frame | **1238 ms** (1225–1252) | **566 ms** (557–607) |
| offscreen, first frame | **1134 ms** (1117–1161) | **458 ms** (454–463) |

Breakdown on Xvfb (median, ms):

| step | before | after |
|---|---|---|
| interpreter start | 69 | 70 |
| imports (standard library, PyQt6) | 41 | 41 |
| NumPy import | 23 | – (in the background) |
| module, QApplication, fonts, folders, backend, context | 101 | 79 |
| QML: compile and create | 815 | 194 |
| first frame (layout, icons, rendering) | 184 | 179 |

### What took the time, and what changed

1. **The QML was compiled on every start (~620 ms of the 815 ms).** `engine.loadData()` cannot use Qt's bytecode cache.
   The interface (420 kB) is now written once to `~/.cache/drivedeck/ui_<hash>.qml` (atomic, mode 0644) and loaded with
   `engine.load()`. Qt then keeps the compiled form in `~/.cache/drivedeck/qmlcache/` and loads it in ~45 ms. A new
   version has a new hash; the old file and its `.qmlc` (SHA-1 of the file path, as Qt names it) are removed. If the
   cache folder is not writable, DriveDeck falls back to `loadData()`. `DRIVEDECK_QML` now also loads from the file
   and so uses the cache as well.
2. **The cache was thrown away in about every second start.** `QT_LOGGING_RULES=qt.qml.diskcache.debug=true` showed
   the reason. The Plasma style (`org.kde.desktop`) was compiled for an older V4 bytecode version ("Found 4f expected
   50"), so Qt compiles its files again at every start. With a random `QHash` seed the result differs from run to run,
   so the checksums change and Qt discards the cache of every file that uses them, including DriveDeck's. A fixed
   seed (`QT_HASH_SEED=0`) makes this compilation reproducible: 7 of 7 runs used the cache, against 3 of 7 before. The
   variable is set only while Qt starts and is removed again right after `QApplication`, so launched programs do not
   inherit it; a value the user has set is left alone.
3. **Rarely used dialogs were created at start.** The properties, add-network, printer, about and settings dialogs and
   the system data window (about 2 000 QML lines) are now in `Loader`s. They are created on first use and kept
   afterwards (−50 ms when the UI is created; on a cache miss also about −280 ms of compiling). The context menus
   already were lazy (`LazyMenu`). Calls from outside go through `win.lazy(loader)`; `offen` on the loader replaces
   `settingsDialog.visible`. The share search answers (`sharesFound`/`sharesError`) are now handled inside the
   add-network dialog, and the USB rename field is filled through `umbenennenVorbereiten()`.
4. **Background work before the first frame.** `Backend(verzoegert=True)` keeps all scan threads waiting (drives,
   network, printers, scanners, sensors, temperatures, I/O, statistics, updates, trash, pins, places, desktop entry).
   The window shows the saved caches; `hintergrundStarten()` starts the threads right after the first frame. A safety
   timer (1.5 s) starts them if no frame comes (window started minimized). Before the threads start it warms the icon
   cache in the GUI thread (`symbole_vorwaermen`, −18 ms before the first frame). `shutdown()` ignores threads that
   never started. Tests that create a `Backend()` directly keep the old behaviour.
5. **NumPy** (only for the live I/O graph) is imported in the background by the I/O thread (`numpy_laden`, −23 ms).
   At start only `importlib.util.find_spec` checks that it is installed.
6. **User folders** are read from `user-dirs.dirs` directly instead of running `xdg-user-dir` six times; the program is
   still used if the file is missing. Result checked against `xdg-user-dir` for all eight folder types.
7. **Blur** is requested right after the first frame, not 250 ms later, so the glass appears sooner.

### Where the rest goes

An almost empty window with the same imports (Kirigami, Plasma style, Dialogs, Effects, Shapes) needs **~285 ms** on Xvfb:
about 120 ms for Python and PyQt6, 45 ms for `QApplication` and 65 ms for the QML modules. No single import stands out
(removing any one of them saves at most 5 ms). Taking parts of the full interface out one at a time showed that the
remaining ~280 ms are spread out: ribbon ~50 ms, sidebar ~20 ms, drive, network and printer sections ~5–15 ms each.
On Xvfb about 50 ms of the first frame is software rendering (`swap=38 ms`) and 90 ms is layout and icon loading
(`polish=92 ms`); with a real GPU the rendering part is much smaller. **The target of under 350 ms was not reached in
these test environments.** It would only be possible with a two-stage window, where parts appear a frame later, and
that was not done on purpose.

The first start after an update compiles the interface once (~0.6 s more); all later starts use the cache.

### Checks

- **Visual:** the main window is pixel-identical before and after (offscreen, same caches). The only differing area,
  the app icon, came from the comparison copy lying outside the project folder.
- **Lazy dialogs:** new test 19/19 in Breeze Dark and Breeze Light with both frames. It covers:
  - nothing is loaded at start, and `hwWin` is not yet a window;
  - settings open with the right section, close, and reopen as the same object;
  - about, properties (the USB rename field is filled in, and `disksChanged` works with the dialog open and closed),
    printer, and the share search (found list and error message);
  - the system data window is transient for the main window and opens again;
  - the background threads are running.
  No Qt messages.
- **Early quit:** quitting before the first frame returns cleanly with no thread left, and `QT_HASH_SEED` is no longer
  in the environment.
- **Unit tests:** unit 23, audit_unit 17, audit_netz 20, fan unit 9.
- **Window tests:** per scheme issue #5 (16/12), header lines 9/9, keys 16/16 with both frames, ui 20, issue #4 20,
  hardware 21, sensors 12, functions 29. Also glance (German) 37/37, hardware audit 33/41, and without optional tools
  39/39. The only message is the missing icon theme of the test HOME.
- **Static checks:** `pyright` 0 errors, 0 warnings. `qmllint` has no warning outside *unqualified*, and a probe at
  line 7004 of 7005 is reported.
- **Problem found while testing:** a first version used `item as QQC2.Popup` and always got `null`, because the Plasma
  style provides Dialog and Popup as separate QML types. It now uses `as QQC2.Dialog`.
- **qmllint count:** *unqualified* grew from 1339 to 1565, all of them `win` inside the new loader components (qmllint
  counts references from a component to ids of the enclosing file as unqualified). `pragma ComponentBehavior: Bound`
  would remove them, but it requires `required property` in every delegate of the file. Behaviour at runtime is
  unchanged.

### Not verified

The real desktop (Wayland, KWin blur, GPU driver) was not measured, to avoid opening windows on the user's screen.
Run `DRIVEDECK_PROFILE=1 drivedeck` in a terminal to see the breakdown there.

---

## 5ae. Configure DriveDeck in the toolbar, no extra band with the system frame (issue #5 follow-up, 2026-11-29)

Sadi58 tested 2.5.1 with Breeze, Darkly and Klassy: everything fine except that the system window frame left a 32 px band
under the KWin title bar holding only the settings gear. Of his two options, the second was implemented: the settings
button moves into the toolbar in both frame modes.

### Changes

| Area | Before | After |
|---|---|---|
| Title band, system frame | 32 px (gear, inspector toggle) | 0 px; toolbar directly under KWin's title bar |
| Title band, own frame | title, telemetry, gear, inspector toggle, buttons | the same without the gear |
| Settings button | gear in the title band | **Configure DriveDeck** between *System Settings* and *About*, ribbon and compact toolbar |
| Icon | `configure` | `run-build-configure` (colour), `run-build-configure-symbolic` → `run-build-configure` → `configure` (monochrome) |
| Inspector toggle, system frame | title band | right end of ribbon / compact toolbar, from 1280 px; not scrolled with the ribbon |
| Title telemetry, system frame | in the band | hidden (no own title band) |
| Compact toolbar at 820 px | 7 px past the edge (2.5.1), 50 px with the extra button | buttons narrow to at most 28 px; 8 px margin |

The tooltip and screen-reader description of the new button name `Ctrl+,`. The tab chain runs …, *Configure DriveDeck*,
*About*, inspector toggle, window buttons. The new string is translated in all 12 catalogues.

### Measurements (offscreen, font factor 1.1)

- Header lines of sidebar, toolbar and inspector: same top and bottom (0 px difference) at 2560, 1900, 1280 and 900 px,
  in both frame modes. With the system frame `titleBarH` is 0 and `topBarH` equals the compact bar.
- Full ribbon: the inspector toggle is centred on the ribbon icons (±1 px), 8 px from the bar edge, and the ribbon ends
  8 px before it.
- Compact toolbar: centred at normal widths; at 820 px (window minimum 800) 533 px wide in a 549 px bar. With the system
  frame and the inspector at 1280 px the row ends 8 px before the toggle.
- Width cost: one more ribbon button means the full ribbon needs about 100 px more before it switches to the compact
  toolbar (1519 → 1623 px of middle column at this font factor).

### Checks

- pyright: 0 errors. qmllint: 1565 → 1565 warnings, all `unqualified`, probe at the end of the file detected. (A first
  version with an inline `InspToggle` component added 10 `unqualified` warnings, because ids outside a component are not
  visible to qmllint; the two toggles are now written out in the tree.)
- Updated tests: `issue5` (27 checks own frame / 33 system frame), `lines4` (15 / 20, now also at 1280 and 900 px),
  `ui` (21); `keys` unchanged (16 / 16).
- Full suite in Breeze Dark, Breeze Light and a third-party scheme, both frame modes: all green except the known
  `glance` decimal-separator check in English (German: 37 / 37). Unit tests 23 / 17 / 20 / 9, without optional tools
  39 / 39, `audit_hw` 33 (1500 px) and 41 (900 px).
- Behaviour kept: Backtab from the window content lands where it did in 2.5.1 (Qt's own focus chain).
- Layout check in all 12 languages, both frame modes: no new findings (the three known `CUT-NO-TIP` free-space
  labels in ja, zh_CN and zh_TW are unchanged from 2.5.1).

### Not verified

Darkly, Klassy and Aurorae decorations on a real desktop (offscreen has no KWin title bar). How the colour
`run-build-configure` icon looks in other icon themes.

## 5af. PC brand and model in the sidebar header (issue #6, 2026-11-29)

Sadi58 suggested showing the PC's brand and model instead of "This PC · 12 items" (his shell line: first word of
`sys_vendor` plus `product_name`). The plan he and the maintainer agreed on was implemented, with three additions:
Lenovo's `product_version`, the brand table, and keeping the item count in tooltip and screen-reader name.

### Detection (`pc_modell`, Python, read once at start with the other system information)

| DMI values (examples) | Shown |
|---|---|
| CASPER BILGISAYAR SISTEMLERI / NevoPRO NB | CASPER NevoPRO NB |
| LENOVO / 20XW004GGE / version "ThinkPad X1 Carbon Gen 9" | Lenovo ThinkPad X1 Carbon Gen 9 |
| LENOVO / 82JQ / version "Lenovo Legion 5 Pro 16ACH6H" | Lenovo Legion 5 Pro 16ACH6H (brand not doubled) |
| HP / HP EliteBook 840 G8 Notebook PC | HP EliteBook 840 G8 Notebook PC (brand not doubled) |
| Dell Inc. / XPS 13 9310 | Dell XPS 13 9310 |
| Micro-Star International Co., Ltd. / MS-7B93, board "MPG X570 GAMING PRO CARBON WIFI (MS-7B93)" | MSI MPG X570 GAMING PRO CARBON WIFI |
| System manufacturer / System Product Name, board ASUSTeK / ROG STRIX B550-F GAMING | ASUS ROG STRIX B550-F GAMING |
| To Be Filled By O.E.M. (both), board ASRock / B450M Pro4 | ASRock B450M Pro4 |
| N/A, Not Specified, None, Default string | "This PC" |
| no `/sys/class/dmi/id` (container) | "This PC" |

A first-word rule alone would show "Micro-Star" for MSI; the existing `_hersteller()` only strips "Co., Ltd." and the
like, so a small brand table maps the common vendors (unknown vendors still use the first word, as in Sadi58's line).
The MSI row is the maintainer's own machine: MSI desktop boards report the board code as product name.

### Display

- Sidebar header, second line: the model, elided, with a tooltip holding the full name and the item count; the header's
  screen-reader name keeps the item count. Without a model: "This PC" (or the item count when the window title is
  already "This PC").
- Sidebar hidden: the model leads the computer line of the system card in the ribbon ("model · host · OS") and the
  subtitle of the inspector header ("model · OS"); both elide and show the full text in a tooltip.
- Remaining gap, accepted: compact toolbar, no inspector and no sidebar shows the model nowhere (everything was reduced
  on purpose in that setup).

### Checks

- New test `issue6`: 10 detection cases plus 10 UI checks (sidebar line, no item count in it, screen-reader name, long
  name elided with tooltip, "This PC" fallback, info card and inspector header with and without sidebar).
- pyright: 0 errors. qmllint: 1566 → 1566, all `unqualified`, probe at the end detected (the model is read through a
  shared `sysInfoNow` property that the inspector rows now also use, so no new access to the `backend` context
  property was added).
- No new translatable strings.
- Full suite in three colour schemes and both frame modes: green except the known English `glance` decimal check.
  `lines4` flagged the model line as cut off: on the maintainer's machine "MSI MPG X570 GAMING PRO CARBON WIFI" needs
  266 px and the sidebar line has 193 px. That is the agreed behaviour (elided, full name in the tooltip), so `lines4`
  now skips this one tooltip-backed line; `issue6` checks it instead. Layout check in de, ja, tr and ru: no new findings.

### Follow-up: setting (maintainer's request)

- Settings → Appearance: switch "Show the PC model instead of the item count" (`show_pc_model`, on by default; only an
  explicit `false` in `settings.json` turns it off). Off means `pcModel` is empty everywhere: sidebar header, system card
  and inspector header all behave as without DMI data.
- The fallback without a model is now exactly the old line, "This PC · 12 items" (or only the item count when the window
  title already is "This PC"), instead of a bare "This PC". The tooltip on that line only appears when it adds
  something (model shown or text elided).
- Translated in all 12 catalogues.
- `issue6` now 31 checks: loading the setting (missing, `false`, invalid), the switch in the dialog (present, on, a click
  turns it off and saves it), old line and screen-reader name without model, system card and inspector header without
  model, switching back.
- qmllint 1566 → 1572, all `unqualified`: the switch reads and writes the `backend` context property like its neighbours
  (4) and the root property `showPcModel` reads it once (2). No other kinds of warnings.

## 5ag. Regression audit before 2.6.0 (2026-11-29)

Scope: everything since v2.5.1 (startup work f967bdb, issue 5 cb14c82, issue 6 536b6a6, the model setting). Code review
of the whole diff (whitespace-insensitive, ~1070 lines: line by line, removed behaviour, callers of changed functions),
then the full suite, all 13 languages in both frame modes and the hardware window at 1500 and 900 px.

Checked without findings: deferred background threads (queued before the first frame, started once, never joined when
never started, dropped on an early quit), lazy dialogs and the specs window (no id is used outside its Loader; the specs
window loads its data when shown), the moved `onMessageRequested` handler, NumPy loaded on first use (only the I/O loop
and its smoothing helpers use it), `user-dirs.dirs` parsing, the QML file cache (old UI files and their bytecode are
removed), `QT_HASH_SEED` removed again after Qt start, the system-frame toolbar and its tab chain.

Fixed:

- **Title-bar live values with the system frame** (regression from issue 5): the switch stayed active although the title
  band is gone in that mode. It is now disabled with a hint "Not available with the system window frame." (a disabled
  check box gets no hover, so a label instead of a tooltip). Translated in all 12 catalogues.
- Sidebar header without model: when "This PC · 12 items" is elided, the tooltip now shows the whole line (before: only
  the item count).
- Model detection: Lenovo machines whose `product_version` is only "LENOVO" keep the type number ("Lenovo 20XW004GGE");
  Clevo barebones (vendor "Notebook") show "Clevo …". Both added to `issue6` (now 35 checks).
- Stale comment on how the settings open (gear and "…" are gone).

qmllint 1572 → 1577, all `unqualified` (disabled state and hint of the title-monitor switch). pyright 0.

### Not verified

Real DMI strings of other vendors beyond the cases above, and how long Chinese or Japanese model names look in the
sidebar.

## 5ah. Resizable sidebar and inspector (2026-11-29)

Request by the maintainer (a long PC model was cut off in the sidebar header); regression audit of the new feature right
after building it, including the maintainer's two extra points (hit target, writes only on release).

### Design

- `sideWidth` and `inspectorW` were already the only places that set the column widths; middle column, ribbon/compact
  switch, card columns and the inspector grid all derive from them. They now come from a saved width (0 = standard) or
  the width while dragging, clamped to sidebar 200–440 and inspector 260–480 (× fontGrow).
- The middle keeps `middleMin` (560 × fontGrow): the sidebar is limited by the *wanted* inspector width, the inspector by
  the *real* sidebar width (no binding loop). A narrow window only shrinks a saved oversize and never goes below the
  standard width, so without own widths the layout is unchanged at every window size.
- `PaneSplitter`: an 8 × fontGrow px MouseArea with `z: 50`, over the hairline and reaching into the middle (sidebar) or
  into the inspector – the sides without a scroll bar. It computes in window coordinates (it moves while dragging),
  shows the accent colour on hover, saves on release (within 4 px of the standard: saved as "standard"), double click
  resets. The component gets its values as properties and reports through signals, so qmllint can resolve everything
  (+5 `unqualified`, all `backend` accesses).
- Saving: while dragging only a QML property changes; `settings.json` is written once after release (300 ms delayed
  like every setting).

### Found and fixed during the audit

- Dragging past the left window edge made the drag value negative, which the code read as "not dragging": the column
  jumped back to the saved width. The drag value is now never below 0.
- With a narrow sidebar, drive names were cut without a way to read them (the row tooltip only showed the path). The
  tooltip now starts with the full name when the name is shortened.

### Test `split` (80 checks, three colour schemes × both frames, plus German)

Defaults unchanged (248/300 × fontGrow); splitters on the hairlines; cursor; hit target ≥ 8 px and above the columns;
in a 300 px high window all three scroll bars present and none under a hit target; 8 px inside the sidebar and 4 px left
of the inspector reach the lists, not the splitter; hover accent; dragging the sidebar +110 px (the MSI model then fits
completely), saved value, middle and splitter follow, header lines unchanged; clamping at both ends (also far outside
the window); double click; snapping to the standard; inspector drag, right edge, clamping; `settings.json`; window
widths 2560 to 800 px with oversized saved widths (middle keeps its minimum, never below the standard, the inspector
splitter only with the inspector, 800 px exactly as before); 300 fast moves with large swings (about 3 ms per move,
no QML warnings, no write while dragging, exactly one after release, drag state cleared); texts cut without tooltip or
outside the window at 2560, 1500 and 1280 px with minimum and maximum widths compared with the standard widths (none
new); hidden columns have no splitter; loading valid and invalid widths.

## 5ai. Overnight release audit of 2.7.0 (2026-11-30)

Unattended end-to-end audit of the released 2.7.0 (d0c2996). Requested as section "5ag"; that letter already holds the
regression audit before 2.6.0, so this audit gets the next free letter. All GUI, window, colour-scheme and stress tests
ran offscreen or under Xvfb with a temporary `HOME`, `XDG_CONFIG_HOME` and `XDG_CACHE_HOME`; nothing touched the real
desktop or the real settings. Fixes are local commits only (4239b80, 8522feb, 7083dbb, bc30cf9); nothing pushed or tagged.

### Found and fixed

- **The interface could load web content (security, 4239b80).** A QML `Label` in the default `Text.AutoText` mode treats
  a string with tags as rich text, and the engine then fetches `<img src="http://…">` through its network manager.
  Drive labels, share names, printer names and similar strings are shown this way, so a crafted name could make
  DriveDeck contact any host when it was displayed. The QML engine now gets a `QQmlNetworkAccessManagerFactory` whose
  managers rewrite every request that is not `file:`, `qrc:` or `data:` to an empty `data:` URL. The Python wrappers
  of the created managers are kept alive (`_NETZ_FABRIK`); otherwise Python collects them and Qt silently falls back to
  the unfiltered base class. Test `richtext_full`: before the fix a local HTTP server received the image request, after
  the fix it receives nothing, local images still load.
- **A damaged QML cache file could stop the start (8522feb).** `qml_datei` only compared the file size, so a cached UI
  file of the right size with wrong content (disk error, partial copy) was loaded as is and the window never appeared.
  The cache is now compared by content; if loading the cached file gives no window, DriveDeck deletes the file and its
  bytecode and loads the QML from memory. A cache directory that cannot be written is used read-only when its content
  is correct.
- **Light colour schemes: secondary text below WCAG AA (7083dbb).** Measured on rendered pixels, the hint text (`textTertiary`,
  opacity 0.66) reached 4.43:1 on the grey tiles of the hardware window in Breeze Light, the green SMART "Good" in the
  Properties dialog 4.28:1 on white. Hint text now uses opacity 0.70 in light schemes (4.9:1), the SMART status and
  "✓ Copied to clipboard" use the darker badge text colour (`badgeText`, 6.2:1). Dark schemes are unchanged.
- Stale comment on the `inspector_width` setting (bc30cf9).
- README: "no network access" was too broad. `checkupdates` (Arch with pacman-contrib) downloads the package databases
  from the mirrors at start and every two hours; reachability checks only go to shares and printers the user added.

### Code (phase 1)

pyright 0 (also with strict unused-code rules), qmllint 1582 warnings, all `unqualified`, unchanged since the release;
`shellcheck` clean, `bash -n` OK. Every `subprocess.run` has a timeout and handles `SubprocessError` and `OSError`;
`Popen` only in the detached launcher; no `shell=True`, no `eval`. Network: LAN reachability checks, a UDP connect to
a TEST-NET address for the own address (sends nothing), name lookup for hosts the user entered, and `checkupdates` (see
above). Worker threads: no in-place change of shared state, no timer calls from threads.

### Splitter, issues 5 and 6, startup, dialogs (phase 2)

- `split2` (561 checks × 3 schemes × 2 frames): window widths 800–2560 px, panes at minimum, middle and maximum,
  double click, saving, broken start values (-50, "abc"), `settings.json` with 0, -50, 99999, "abc", "300", null, [],
  {}, true, false, 300.0 and broken files ("", "{", "[1,2]", "null", 1e999, binary data) → standard widths; pressing
  next to the grip does not resize. 560/561: at 2560 px with both panes at maximum the middle has 1556 px, less than
  the 1623 px the full ribbon needs, so the compact bar is shown (by design; all hairlines flush). `split` 80/80 in
  all six combinations and in German.
- Issue 5/6: `issue5`, `lines4`, `keys`, `issue6` green in both frames and all schemes (hairlines flush at 0 px,
  Configure button, `ribbonStops`, fallback icons). Model line with 26 DMI profiles (empty DMI, placeholder strings,
  HTML and special characters, 80-character board name, Unicode, whitespace, VMs, Clevo, Lenovo variants): no wrong
  or broken line. Samsung shows the full SKU "NP950XED-KA1DE" (accepted).
- Startup (`startup_audit`, offscreen, machine idle, median of 10 runs): cold 1044 ms to the first frame (QML step
  759 ms), warm 447 ms (QML step 151 ms). Under Xvfb: cold 1163 ms (QML step 802 ms), warm 546 ms (QML step 188 ms); 5ad measured 458 ms offscreen and 566 ms under Xvfb warm, so 2.7.0 starts as fast as before. Read-only empty cache 3/3 started (1050 ms),
  read-only valid cache 3/3 (447 ms); random, truncated and empty `.qmlc` files and truncated, same-size garbage and
  zeroed UI files all start (before 8522feb a same-size damaged UI file failed every start); quit before the first frame returns 0 with
  no threads left.
- Lazy dialogs (`dialogs`, 35 checks × 2 frames): repeated open and close of settings, about, Properties, add share,
  printer and the hardware window; Ctrl+, / Ctrl+I / F5 / Esc; focus returns to the main window.

### Contrast, languages, long run (phase 3)

- Contrast measured on rendered pixels in Breeze Light, Breeze Dark and Vivid Violet Dark, both frames, main window
  and all dialogs: after 7083dbb no text below 4.5:1. Remaining reports are the placeholder text of input fields (its
  colour comes from the system style; offscreen it renders on a dark field, so the value is an artefact) and a label
  of a disabled control (exempt in WCAG).
- 13 languages: 518 strings each, none missing or fuzzy, placeholders consistent, the `.mo` files match the `.po`
  files. Overflow scan in all languages with minimum pane widths and the Properties dialog: no real finding (ja/zh
  "空き/可用 109.9 GB" is reported but shows its full text, the tooltip uses a different word order).
- Long run `soak3` (90 minutes each, glass frame and system frame in parallel, mixed actions: tabs, hardware window
  with all tabs, search, settings, Properties, view switches, minimise, window resize, splitter drags and double
  clicks, Ctrl+I, F5, dialogs, button styles, model line):

  | Run | Actions | RSS start / 25 % / end / max | QML errors | settings writes | writes while dragging | threads / children after exit |
  |---|---|---|---|---|---|---|
  | Glass frame | 11,423 | 191 / 227 / 226 / 231 MB | 0 | 2,541 | 0 | none / none |
  | System frame | 11,420 | 191 / 224 / 220 / 231 MB | 0 | 2,541 | 0 | none / none |
  | After the fixes (40 min) | 5,123 | 192 / 218 / 221 / 227 MB | 0 | 1,112 | 0 | none / none |

  RSS was logged every 5 minutes; after the first 20 minutes (QML components and image caches loaded) it stays within
  ±5 MB. No clamp violation of the pane widths. The only messages: "Icon theme Colorful-Dark-Icons not found" (test
  environment) and Qt's note about synthetic mouse events just outside the window during edge drags (test harness).
- The colour-scheme switch in the long run did **not** take effect: it set the application palette, but the KDE
  platform theme takes Kirigami's colours from `kdeglobals`, which it only rereads on a D-Bus signal. All three schemes
  were tested in separate runs instead (all suites, contrast); switching while running stays in section 6.

### Not verified

The real desktop (KWin, real pointer, real screen contrast), placeholder colours of the real Breeze style, switching
the colour scheme while DriveDeck runs, and `checkupdates` traffic beyond reading the code.

## 5aj. Info strip below the toolbar, before 2.7.2 (issue #7, 2026-12-06)

New in 2.7.2: a strip below the toolbar for the live values and the PC model, only for what is not visible elsewhere.
All tests ran offscreen with a temporary `HOME`; the released 2.7.1 served as the reference.

### Found and fixed

- With the system window frame the live-values setting stayed greyed out although the strip shows those values; it is
  now enabled there with its own label (12 translations).
- The mouse wheel did nothing over the strip; a selected card at the bottom could be cut off when the strip appeared;
  secondary text reached only 2.5 : 1 in some third-party colour schemes.
- A model string containing tags was read as rich text in the strip tooltip and, already in 2.7.1, in the info card,
  the sidebar header and the inspector header. Labels are plain text now, tooltips are kept literal.
- A start from the project folder loaded the translations of the installed older version.

### Checked on the release state

- 171 test runs, 28,494 checks passed, 2 failed: an artificial model name containing a newline makes the strip label
  1 px taller than the strip, in both frame modes. The firmware value is a single line, so this is left as is. The same
  scripted test also injects an empty system-information record, which gives one QML warning in the toolbar's logo
  line (unchanged since 2.7.1, not seen in any normal start).
- Visibility and geometry at window widths from 800 to 3840 px in both frame modes; never both strip and another place
  for the same values.
- Layout and settings dialog in all 13 languages, with large fonts (14, 18, 24 pt) in English, German and Russian.
- Startup in 20 configurations without jumping.
- Strip text contrast in 74 colour schemes: lowest 4.52 : 1.
- Screenshots compared with 2.7.1: apart from the version number, differences only where the inspector shows live
  values (same as 2.7.1 against itself) and where the scroll bar appears because the strip takes 31 px.
- 2,000 random actions: idle CPU 0.93 % (2.7.1: 0.95 %), memory 205 MiB (2.7.1: 204 MiB), no QML messages.
- pyright 0; qmllint three more `unqualified` than 2.7.1, nothing else; 518 strings per language.

### Not verified

The real desktop beyond a short look by Christian (glass, KWin, Wayland), screen readers, runs of several hours.

## 5ak. Drive details in Properties, before 2.8.0 (issue #8, 2026-12-10)

New in 2.8.0: kind badge, model, firmware and serial number in the Properties window, temperature shown once, scrolling
dialog. All tests ran offscreen with a temporary `HOME`; drive data was injected with test values, the real drives were
only read.

### Decisions

- **No brand row.** No system source reports a brand (udev and `lsblk` give the model string, and for ATA drives the
  vendor field is just "ATA"; behind a USB adapter it is the adapter's truncated vendor, "FIKWOT F"). Deriving it from the
  start of the model name would need a table that is wrong for some drives, so only the model is shown. For USB devices
  the reported vendor is put in front when it says something and the model does not start with it ("Seagate BUP BK").
- **Source:** `lsblk -d` on the whole drive behind the partition (2 ms, no root), in a worker thread, cached in memory for
  ten minutes and dropped when the drive leaves the disk list (a different stick under the same device name must not
  show the old data). Never written to `disques-cache.json` (the disk list is cached there in plain text), settings or logs;
  a scan of the whole temporary `HOME` after the test found no serial number.
- **Opening waits for the data** for at most 250 ms, so the window appears complete and does not grow afterwards.

### Found and fixed

- The temperature appeared twice (Properties: drive data and SMART list; inspector too), with different values (32.9 and
  33 °C). It now comes from one source.
- In 2.7.2 the Properties window was higher than the smallest main window (800 × 520) for a USB drive: the *Rename* button
  lay under *Close*. The content scrolls now and the window stays inside the main window.
- With a ScrollView as content the Plasma style drops the dialog padding (18 px) and the cards behind the dialog drew their
  icons through the scrolling content; both fixed (explicit padding, opaque background of the scroll area).
- Two bugs found by the tests before the first release: the type text of a drive made the layout wider than the window
  with large fonts, and a width rounded down by half a pixel cut "Removable disk".

### Checked

- 42 checks of the data logic: NVMe, SATA SSD and HDD, USB stick, USB SSD and HDD, adapter without serial, virtio, empty
  records, control characters, markup (`<b>`, `<img src="http://…">`), CJK, 500-character values, useless serial numbers
  (`0000…`, one repeated character, `0123456789ABCDEF`), hostile device names (`../../etc/passwd`, `/dev/sda; rm -rf /`).
- 37 checks of the dialog in all 13 languages and, in five of them, at 14, 18 and 24 pt: values and labels, mask and
  reveal, copy to the clipboard, keyboard focus and names of both buttons, no value wider than the window, long model
  names shortened and shown as plain text, window sizes 800 × 520, 1000 × 640 and 1400 × 1000, late data.
- 1,500 random actions (dialog, inspector, window sizes, SMART and temperature updates): no QML message; memory 197 MB
  (2.7.2: 189 MB), idle CPU 1.1 % (2.7.2: 1.3 %).
- pyright 0; qmllint only more `unqualified` warnings of the known kind; 533 strings in each of the 12 translations.
- On this machine's drives (two NVMe, a USB SSD and a USB HDD) the data was read correctly; Christian confirmed the
  window on his real desktop.

### Not verified

Drives of other makes (SATA behind a RAID controller, SD cards, eMMC, drives behind USB bridges that hide the real model),
a screen reader, and the translations of the 15 new texts by native speakers.

## 5al. New application icon, before 2.8.1 (2026-12-13)

The neon cube was replaced by an open folder with three drives. Changed: the icon files, `assets/make_icons.py` (now
renders from SVG), `install.sh` and `uninstall.sh` (the SVG), `app_icon_pfad()` and the two images that show the icon.

- Small sizes (16, 22, 24, 32 px) looked at enlarged; all sizes on a light and a dark background.
- Offscreen start with `QT_SCALE_FACTOR` 1 and 2, main window and *About*: no QML warnings (only the offscreen message
  "Could not find any platform plugin").
- `uninstall.sh` in a throwaway home removes all ten installed icon files.
- README screenshots: only the 28 px logo was replaced; no pixel outside it changed.
- `pyright` 0 errors.
- Not verified: the icon in a real Plasma panel, application menu and task switcher.

**Tests and other distributions (same release).** `tests/` now holds the checks: 35 tests, run offscreen against an
invented computer (`tests/fake_system.py`).

- Fedora 45 and Debian 13 containers: `install.sh --yes` and the tests pass on both; with only the packages the
  installer marks as required, the window starts and the dialogs open without QML warnings.
- Found there and fixed: `QtQuick.Effects` was not checked (lean Debian: the program did not start) and three Debian
  package names were wrong.
- Found while writing the tests and fixed: the inspector stayed on *Reading SMART data…* when it appeared after the
  selection. The test for it fails without the fix.
- README screenshots retaken with `tools/make_screenshots.py` (offscreen, OpenGL, invented drives; CPU, board, kernel
  and memory figures are those of the maintainer's computer).
- GitHub Actions, first run (commit `7b6133b`): all 35 tests pass on Arch Linux, Fedora and Debian, none skipped.
- Not verified: Fedora and Debian on a real desktop; Ubuntu.

---

## 5am. Performance and bug audit, before 2.8.2 (2026-12-21)

Scope: UI-thread blockers, QML rendering, polling and signals, races and leaks in `drivedeck.py`.

- Fixed: array models rebuilt all delegates (cards, inspector rows, ribbon lines, sidebar) → `StabilesModell`;
  live dicts converted once per card → shared properties; network list compared with exact bytes; SMART cache kept
  after unplugging; `hasScanApp` could run `flatpak info` in the window thread; 200 ms signal timer.
- Measured offscreen before → after: change of free space 26 ms / 243 new items → 4.9 ms / 0; window thread with a
  selected drive 17.6 → 11.5 ms per second; overview 13.9 → 10.0; time to first frame unchanged (about 350 ms).
- Checked: 39 tests, `pyright` 0 errors, 150 random list changes without a QML warning, `SIGTERM` / `SIGINT` save the
  window size, screenshots old and new differ only in the pulsing warning bar.
- Tried by the maintainer on a real Plasma desktop before the release: works.

## 5an. Smoothness audit, before 2.8.3 (2026-12-22)

Scope: frame pacing, animations, splitter drag and resize, click latency, per-second work in Python and QML, start-up,
memory after dialogs and view changes. No redesign and no new features.

### Found

- **Endless warning pulses repainted the whole window at the refresh rate of the screen.** With one drive above the
  warning threshold, an idle window drew 164 frames per second on a 164 Hz screen.
- **The 400 ms animation of the load tile bars** ran after nearly every reading: 68 frames per second without any pulse,
  2 without the pulse and this animation.
- **The 600 ms animation of the card fill bars** ran for changes far below one pixel, for example during a copy.
- `concurrent.futures` (with `logging` and `inspect`) was imported at start, although only used after the first frame.

### Fixed

- One shared clock for all pulses (`PulsTakt`, a 33 ms timer): same curve and duration, 30 steps per second. It stops
  when nothing is critical or the window is minimised. Several warnings now pulse in step.
- Load tile bars: 150 ms, no animation below 3 px; only the fraction glides, so the bar follows a resize at once.
- Card fill bars: no animation below 1 px.
- `concurrent.futures` is imported in the three functions that use it.

### Measured (before → after)

| Real Plasma desktop, 164 Hz, overview idle, one drive above the threshold | 2.8.2 | 2.8.3 |
|---|---|---|
| Frames per second | 164 | 32 |
| CPU time of the process per second | 105–113 ms | 30–31 ms |
| … of that the window thread | 13–14 ms | 8 ms |

| Offscreen, invented computer | 2.8.2 | 2.8.3 |
|---|---|---|
| Window thread per second, overview / drive selected | 10.3 / 11.0 ms | 8.0 / 8.4 ms |
| Free space changing every second: frames / window thread | 40 /s, 9.4 ms | 3 /s, 5.9 ms |
| One update of the free space | 2.5 ms | 2.4 ms |
| Memory after 15 rounds of dialogs | 198.3 MB | 198.6 MB |

Start-up, median of 11 alternating runs with a separate cache per version: interface loaded 358 → 339 ms, first frame
507 → 478 ms.

### Left as it is

- Splitter drag, resize, selecting a drive and reopening a dialog take 2–6 ms, the first opening of a dialog about 30 ms.
- Hover and state changes already use 150 ms `OutCubic`; the longer fill animations stay for visible changes.
- Python's own work per second is hardly measurable, and the signals are only sent on changes.
- The first frame is mostly spent in Qt's layout and the first buffer swap.
- Python compiles `drivedeck.py` at every start (about 44 ms). Avoiding it needs an extra launcher and changes to the
  installer and the restart.

### Checked

- 39 tests (locally, and in CI on Arch Linux, Fedora and Debian), `pyright` 0 errors.
- Pulse: brightness swings 0.55–1.0 as before; the clock stops without a critical drive and when minimised; the count of
  pulsing elements does not drift when the cards are removed and built again.
- Screenshots before and after differ only in the pulsing warning bar. Dialog rounds leave the object counts unchanged.
- Looked at by the maintainer on the real Plasma desktop: the pulse looks smooth.

### Not verified

The pulses of the load tiles and of low ink by eye on the real desktop, screens with other refresh rates, and the power
draw of the graphics card.

---

## 5ao. New main window look, released as 3.0.0 (2026-12-23)

Scope: the look described in the changelog under *3.0.0*, chosen by the maintainer from four drafts and adjusted on the real
desktop (size, margins, noise, smoothness).

### How it was checked

- **`run_app.py --opengl` does not draw with OpenGL on the offscreen platform:** `GraphicsInfo.api` is *Software*, so
  `MultiEffect` (shadows, glow, masks) never showed up in earlier pictures. Effects were checked with
  `QT_QPA_PLATFORM=xcb` on a separate `Xvfb` with Mesa's software OpenGL. The session bus stays unreachable as before.
- Software rendering has no shader effects: cards, bars and graphs fall back to plain shapes (`win.effekte`).

### Found and fixed

- The inspector toggle disappeared with the inspector (its slot was bound to its own visibility).
- The fit of the full toolbar was measured from a layout one pass behind; toggling the sidebar could leave the compact toolbar on.
  It is now computed from the smallest button widths.
- `advanceWidth()` in `QuickBtn` was not measured again after a change of the font size: labels broke inside words.
- Warning colours returned as strings reached `barTone()` without `r/g/b`: white bars. Now `Qt.color(…)`.
- Mask threshold 0 filled the graphs completely; 0.5 with a spread of 1.0 gives smooth lines.
- Noise against colour banding was far too strong and is removed.
- Qt's animation clock ran fast without vsync, so graphs stopped before the next reading. They follow one clock with the
  measured time.
- Pills with a yellow or green accent in the light theme reached 3.3 : 1; `satt()` darkens the accent until it reaches 4.8 : 1.
- The telemetry tiles and the system card were cut off without the inspector.

### Measured (Mesa software OpenGL, 1400 × 860, active window)

| | Before gliding | After |
|---|---|---|
| Frames per second | 4 | 95 |
| Longest gap between two frames | 969 ms | 38 ms |
| Window thread per second | 9 ms | 25 ms |

- Contrast of the pill text, measured in screenshots: 4.7 : 1 or better with Breeze Light and Dark and accents in blue, yellow, green and red.
- Memory with software OpenGL settles at 480 MB after repeated folding and sliding (2.8.3: 360 MB). The effect textures are in main memory there.

### GPU load on real hardware

RTX 4080, 2560 × 1440 at 164 Hz, Plasma on Wayland, graphs moving. `nvidia-smi pmon`, mean of 7 to 8 readings of the DriveDeck process.
The card runs at a low clock here, so the percentages compare the variants and are no absolute load.

| Clock of the graphs | GPU | CPU (one core) |
|---|---|---|
| every frame (164 Hz) | 22 % | 21 % |
| 16 ms | 9 % | 16 % |
| 33 ms (used now) | 3 to 4 % | 10 % |
| graphs standing still | 0 % | 2 % |

The graphs move 3 to 7 px per second, so a step of 33 ms is at most 0.23 px. The table above was measured with one step per frame.

### Checked

- 39 tests, `pyright` 0 errors; more than 1000 random state changes without a QML message.
- Mouse on pills, headers and toggles; arrow keys in one to three columns; the Tab chain with the pills.
- 13 languages for cut-off texts, a 14 pt system font, the system window frame, Plasma window buttons, monochrome icons.
- Failing SMART, full share, offline server and printer, low ink, long names with markup.

### Not verified

Power draw, GPU load on other graphics cards, gliding on screens with other refresh rates, Orca, and Qt versions older than 6.12.

---

## 5ap. Closed GitHub issues against the new look (2026-12-23)

Each issue was run with the same scripted steps in 2.8.3 and on the branch (real mouse events, invented computer, OpenGL on Xvfb).

| Issue | Steps | Result |
|---|---|---|
| #1 single/double click | click and double click on a folder and a drive card with `click_mode` double and single | same as 2.8.3 |
| #2 warning threshold | 5 %, 50 %, 80 % (capped at 50 %), slider reachable from the pill | same; bars turn orange, then red, the ⚠ badge is gone |
| #3 PyQt6 file names | installation only, `install.sh` unchanged | not affected |
| #4 optional displays | temperature, drive activity, title bar values, monochrome icons switched live | same |
| #5 window buttons and frame | order from `kwinrc` (`X` left, `IA` right), traffic lights and Plasma style, system frame without extra band, inspector toggle at the right end | same; the button is now labelled *DriveDeck* with its own symbol, full name in the tooltip |
| #6 PC brand and model | header, dragging both dividers by 90 and 70 px, double click to reset, item count when switched off, model without the sidebar | same |
| #7 info strip | live values left, model right with the system frame; model only with the own frame; no space when the inspector is open | same |
| #8 drive details | badge, model, firmware, masked serial number, eye, masked again on reopening, temperature once | same |

Also fixed: with *monochrome icons* the *About* symbol was a filled disc in themes whose symbolic version has a filled background (also in
2.8.3). The network tile in the toolbar shrank to a few pixels when both side columns were hidden.

---

## 5aq. After 3.0.0: System information window and SMART without password (2026-12-23)

- **SMART:** `udisksd` 2.12.1 answered `/` as `Drive` for all partitions of both NVMe drives, although their drive objects with SMART
  values existed; a USB drive was linked correctly. 2.8.3 fails in the same state, so this is no regression of the new look. Why
  udisks2 lost the link is not known. `_udisks_laufwerk()` now falls back to serial number and model (`lsblk`, `GetManagedObjects`) and
  accepts only a single match. On the real system: all values within 11 ms, no password. Three unit cases cover match, no
  match, two matches and devices without a serial number.
- **System information:** dark, light, Breeze Dark without shader effects, German at 820 × 580, Portuguese at 1180 × 780, search, and
  keyboard selection of the first and last row. No QML messages. 2 % GPU with the sensors page open (RTX 4080, 164 Hz).
- 41 tests, `pyright` 0 errors. The network addresses in the screenshots are invented.

## 5ar. Full audit of 3.1.0 and its fixes (2026-12-23)

Code, interface, animations, colours and keyboard: 5 major and 15 minor errors, all fixed in 3.1.1 (list in `CHANGELOG.md`), and 10 ideas for
later.

- **Safe removal** is tested against a simulated `udisksctl` (two partitions, a busy one, LUKS, `lsblk` failing, the running system on the
  same drive), not with a real drive.
- **Contrast** computed from the running window in eight colour schemes: text, status and rate colours at least 4.5 : 1, the focus
  ring at least 3 : 1 (Dracula, Vivid Violet Dark and Breeze Light measured again after the last change).
- **Toolbar** measured at 10 and 14 pt between 800 and 1500 px, **settings** at 850 × 584.
- `tests/run_app.py` can press keys and evaluate expressions (`--steps`), change the font size and switch animations off.
- 58 tests, 17 of them new; `pyright` 0 errors, `qmllint` without messages.

## 6. Not verified

These need a real desktop session and were **not** covered by the offscreen tests:
- Contrast was computed from the colour schemes (5ac), not measured on the real screen with a contrast tool.
- Real pointer behaviour: drag, resize at the window edge, hover and hit-testing, double click on the title bar buttons.
- Screen readers (Orca). Roles and names are checked in code and the Tab order with a scripted harness, but no screen
  reader read them aloud.
- Actually starting a terminal or file manager (the function test checks the command lines only).
- GPU overdraw and GPU load.
- Memory behaviour beyond 105 minutes (two long runs, see 5ac).
- Switching the colour scheme while DriveDeck runs (offscreen needs a private D-Bus for that, see 5ac).
- The system window frame with real KWin (Breeze, Aurorae), on Wayland and X11, and the restart on the desktop
  (the restart itself is verified offscreen).
- The context menus of the drive, network and printer cards were only exercised by right-click scans (no warnings), not inspected visually. The export menu could not be opened because its dialog was closed.

---

## 7. How the tests were run

All harnesses set `QT_QPA_PLATFORM=offscreen`, `DRIVEDECK_NOBLUR=1`, `DRIVEDECK_MULTI=1`, patch `QApplication.exec`, capture QML
warnings with `qInstallMessageHandler`, stub `lancer`, and wrap `subprocess.Popen` to block privileged and launching
commands (since 5l an allowlist: only read-only tools such as `lsblk`, `lpstat`, `nvidia-smi` may run). Screenshots use
`grabWindow().save()`; real-desktop screenshots run DriveDeck with a stubbed launcher, capture the active window with
`spectacle -b -n -a` and end it with SIGKILL so that the saved window size is not touched. The exported QML
(`python drivedeck.py --dump-qml`) maps to `drivedeck.py` as: file line = dumped line + 4878 (at the time of 5l).
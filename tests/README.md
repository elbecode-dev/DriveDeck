# Tests

```bash
python3 -m unittest discover -s tests
```

Run it from the project folder. It needs the same packages as DriveDeck itself, nothing else, and takes about a minute.

- The tests never touch the real system: every run gets a new temporary home folder, the window is drawn offscreen,
  the session and system bus are unreachable, and drives, printers and devices come from `fake_system.py`
  (all serial numbers there are invented). No `pkexec`, no `sudo`, no network.
- `test_units.py`: the functions that turn system data into what the window shows (sizes, drives, SMART, settings).
- `test_locale.py`: the 12 translation catalogs are complete, keep their placeholders and are compiled.
- `test_assets.py`: icons, shell scripts, install and uninstall in an empty home folder.
- `test_app.py`: the whole window has no QML warnings, the dialogs open, the translated start works.

`run_app.py` can also be used by hand, for example to look at the German properties window:

```bash
python3 tests/run_app.py --lang de_DE --open properties --shot /tmp/drivedeck.png
```

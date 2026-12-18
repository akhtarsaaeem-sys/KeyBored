# KeyBored

KeyBored turns the nine right-side numeric keypad keys into global website shortcuts on Windows. Every key has its own website, browser, and on/off switch.

A fresh installation opens with **all nine keys empty**. Nothing launches until you set a website and click **Save shortcut**.

## Run

1. Install Python 3.10 or newer for Windows (64-bit).
2. Double-click `setup.bat` once. It creates `.venv` and installs PySide6, pytest, PyInstaller, and Pillow.
3. Double-click `run.bat`. KeyBored opens its dashboard and adds a tray icon.
4. Keep NumLock on. Press a numpad key from any application to open its site.

`run.bat --console` runs from a terminal for troubleshooting.

## Use

- Click a keypad card to edit its website name, URL, browser, and enabled state. Click **Save shortcut**.
- An empty card shows **Not assigned**. Its **Enable shortcut** switch starts on, so filling in a name and URL and saving makes the key work right away.
- Clearing both the name and URL unassigns the key. An empty or disabled key does nothing when pressed.
- Browser choice is stored separately for each key. The list includes the default browser, detected Chrome, Edge, Firefox, Brave, Opera, and Vivaldi, plus **Choose executable…** for any other browser.
- **Test link** opens the current URL once without saving.
- If a selected browser is missing, KeyBored shows an error and does not use another browser.
- URLs must use `http` or `https`. Addresses without a scheme get `https://`. Paths, ports, queries, and fragments are kept.
- Closing the dashboard hides it in the tray. Shortcuts keep working. Use the tray menu to open the dashboard, pause/resume shortcuts, toggle **Start with Windows**, or exit.

With NumLock on and shortcuts active, all nine numpad keys belong to KeyBored. An enabled, assigned key opens its site. A disabled or empty key is swallowed and does nothing. Top-row numbers are never touched. While paused, or when NumLock is off, all numpad keys work normally.

Settings are stored in `%APPDATA%\KeyBored\config.json`. Settings files from older versions that contain the original sample shortcuts (Reddit, ChatGPT, GitHub, YouTube, MrBeast, Netflix, Instagram, Spotify, Gmail) are cleaned on load. Only entries that exactly match those old samples are removed; user-created shortcuts are kept. A copy of the old file is saved as `config.backup-*.json`.

The log is in `%LOCALAPPDATA%\KeyBored\logs\keybored.log`. It records startup, hook installation and stop, numpad key presses, NumLock state, shortcut lookup, browser choice, launch results, and errors.

## Build

Run `build.bat`. It runs the tests, then creates the standalone one-file executable at `dist\KeyBored.exe`. The build does not need Python on the target PC.

## Tests

```bat
.venv\Scripts\python.exe -m pytest -q
```

These unit and UI tests use simulated hooks and launchers.

The real-input integration tests install the real Windows keyboard hook, inject real scan-code key events, and launch a real process through the browser launcher (a stand-in browser script). They cover NumLock on/off, all nine numpad keys, top-row isolation, disabled and empty keys, pause/resume, hiding to the tray, and shutdown. They toggle NumLock temporarily and restore it.

```bat
.venv\Scripts\python.exe scripts\run_integration.py
```

These tests use injected scan-code input, not a person pressing physical keys.

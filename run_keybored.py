"""Launcher used by run.bat, the Windows startup entry, and PyInstaller."""

from keybored.app import main

if __name__ == "__main__":
    raise SystemExit(main())

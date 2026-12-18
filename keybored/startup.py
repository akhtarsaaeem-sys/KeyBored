"""Start with Windows using the current-user Run registry key."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

try:
    import winreg
except ImportError:  # pragma: no cover - only used on non-Windows systems
    winreg = None  # type: ignore[assignment]

RUN_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "KeyBored"


class StartupError(RuntimeError):
    """The Windows startup entry could not be read or changed."""


def build_startup_command(
    executable: str | None = None,
    script: str | None = None,
    *,
    frozen: bool | None = None,
    background: bool = True,
) -> str:
    """Build the command stored in HKCU\\...\\Run."""
    exe = Path(executable or sys.executable).resolve()
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))

    if frozen:
        args = [str(exe)]
    else:
        if script is None:
            script = str(Path(__file__).resolve().parent.parent / "run_keybored.py")
        launcher = exe
        pythonw = exe.with_name("pythonw.exe")
        if exe.name.lower() == "python.exe" and pythonw.is_file():
            launcher = pythonw
        args = [str(launcher), str(Path(script).resolve())]

    if background:
        args.append("--background")
    return subprocess.list2cmdline(args)


class StartupManager:
    def __init__(self, registry: Any = None, command: str | None = None) -> None:
        self._registry = winreg if registry is None else registry
        self._command = command

    @property
    def command(self) -> str:
        if self._command is None:
            self._command = build_startup_command()
        return self._command

    def _reg(self) -> Any:
        if self._registry is None:
            raise StartupError("Start with Windows is available on Windows only.")
        return self._registry

    def is_enabled(self) -> bool:
        reg = self._reg()
        try:
            with reg.OpenKey(
                reg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, reg.KEY_READ
            ) as key:
                value, _kind = reg.QueryValueEx(key, RUN_VALUE_NAME)
        except FileNotFoundError:
            return False
        except OSError as exc:
            if getattr(exc, "winerror", None) == 2:
                return False
            raise self._error("read", exc) from exc
        return isinstance(value, str) and value == self.command

    def enable(self) -> None:
        reg = self._reg()
        try:
            with reg.CreateKeyEx(
                reg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, reg.KEY_SET_VALUE
            ) as key:
                reg.SetValueEx(key, RUN_VALUE_NAME, 0, reg.REG_SZ, self.command)
        except OSError as exc:
            raise self._error("enable", exc) from exc

    def disable(self) -> None:
        reg = self._reg()
        try:
            with reg.OpenKey(
                reg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, reg.KEY_SET_VALUE
            ) as key:
                reg.DeleteValue(key, RUN_VALUE_NAME)
        except FileNotFoundError:
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) == 2:
                return
            raise self._error("disable", exc) from exc

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.enable()
        else:
            self.disable()

    @staticmethod
    def _error(action: str, exc: OSError) -> StartupError:
        detail = exc.strerror or str(exc)
        return StartupError(
            f"KeyBored could not {action} the Start with Windows setting. Details: {detail}"
        )

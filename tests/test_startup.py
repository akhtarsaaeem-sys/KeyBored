from __future__ import annotations

from pathlib import Path

import pytest

import keybored.startup as startup_module
from keybored.startup import (
    RUN_SUBKEY,
    RUN_VALUE_NAME,
    StartupError,
    StartupManager,
    build_startup_command,
)


class FakeKey:
    def __init__(self, registry: "FakeRegistry", path: str) -> None:
        self.registry = registry
        self.path = path

    def __enter__(self) -> "FakeKey":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


class FakeRegistry:
    HKEY_CURRENT_USER = "HKCU"
    KEY_READ = 1
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}
        self.fail_read: OSError | None = None
        self.fail_write: OSError | None = None

    def OpenKey(self, root: object, subkey: str, reserved: int, access: int) -> FakeKey:
        if access == self.KEY_READ and self.fail_read is not None:
            raise self.fail_read
        if access & self.KEY_SET_VALUE and self.fail_write is not None:
            raise self.fail_write
        return FakeKey(self, subkey)

    def CreateKeyEx(self, root: object, subkey: str, reserved: int, access: int) -> FakeKey:
        if self.fail_write is not None:
            raise self.fail_write
        return FakeKey(self, subkey)

    def QueryValueEx(self, key: FakeKey, name: str) -> tuple[str, int]:
        try:
            return self.values[(key.path, name)], self.REG_SZ
        except KeyError:
            raise FileNotFoundError(2, "The system cannot find the file specified") from None

    def SetValueEx(self, key: FakeKey, name: str, reserved: int, kind: int, value: str) -> None:
        self.values[(key.path, name)] = value

    def DeleteValue(self, key: FakeKey, name: str) -> None:
        try:
            del self.values[(key.path, name)]
        except KeyError:
            raise FileNotFoundError(2, "The system cannot find the file specified") from None


def make_manager(reg: FakeRegistry, command: str = '"C:\\Apps\\KeyBored.exe" --background') -> StartupManager:
    return StartupManager(registry=reg, command=command)


def test_build_startup_command_for_frozen_exe() -> None:
    exe = Path(r"C:\Program Files\KeyBored\KeyBored.exe")
    command = build_startup_command(str(exe), frozen=True)
    assert command == '"C:\\Program Files\\KeyBored\\KeyBored.exe" --background'


def test_build_startup_command_for_source_uses_pythonw_when_available(tmp_path: Path) -> None:
    python_dir = tmp_path / "Program Files" / "Python"
    python_dir.mkdir(parents=True)
    python = python_dir / "python.exe"
    pythonw = python_dir / "pythonw.exe"
    script = tmp_path / "KeyBored App" / "run_keybored.py"
    pythonw.write_text("", encoding="utf-8")
    command = build_startup_command(str(python), str(script), frozen=False)
    assert command == f'"{pythonw}" "{script}" --background'

    pythonw.unlink()
    command = build_startup_command(str(python), str(script), frozen=False, background=False)
    assert command == f'"{python}" "{script}"'


def test_enable_disable_and_read_startup_entry() -> None:
    reg = FakeRegistry()
    manager = make_manager(reg)
    assert manager.is_enabled() is False

    manager.enable()
    assert reg.values[(RUN_SUBKEY, RUN_VALUE_NAME)] == manager.command
    assert manager.is_enabled() is True

    manager.disable()
    assert manager.is_enabled() is False
    manager.disable()  # Missing value is treated as already disabled.
    assert (RUN_SUBKEY, RUN_VALUE_NAME) not in reg.values

    manager.set_enabled(True)
    assert manager.is_enabled() is True
    manager.set_enabled(False)
    assert manager.is_enabled() is False


def test_stale_command_is_not_reported_as_enabled() -> None:
    reg = FakeRegistry()
    reg.values[(RUN_SUBKEY, RUN_VALUE_NAME)] = r'"C:\Old Location\KeyBored.exe" --background'
    manager = make_manager(reg)
    assert manager.is_enabled() is False
    manager.enable()
    assert manager.is_enabled() is True
    assert reg.values[(RUN_SUBKEY, RUN_VALUE_NAME)] == manager.command


def test_startup_errors_are_clear_about_which_action_failed() -> None:
    reg = FakeRegistry()
    manager = make_manager(reg)

    reg.fail_read = PermissionError(13, "Access is denied")
    with pytest.raises(StartupError, match="read the Start with Windows"):
        manager.is_enabled()
    reg.fail_read = None

    reg.fail_write = PermissionError(13, "Access is denied")
    with pytest.raises(StartupError, match="enable the Start with Windows") as excinfo:
        manager.enable()
    assert "Access is denied" in str(excinfo.value)

    reg.fail_write = None
    manager.enable()
    reg.fail_write = PermissionError(13, "Access is denied")
    with pytest.raises(StartupError, match="disable the Start with Windows"):
        manager.disable()


def test_missing_registry_module_reports_startup_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(startup_module, "winreg", None)
    manager = StartupManager(command="x")
    with pytest.raises(StartupError, match="Windows only"):
        manager.is_enabled()

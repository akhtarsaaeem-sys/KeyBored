"""Browser detection and URL launching. No browser fallback is attempted."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping

try:
    import winreg
except ImportError:  # pragma: no cover - only used on non-Windows systems
    winreg = None  # type: ignore[assignment]

log = logging.getLogger(__name__)


class BrowserError(RuntimeError):
    """Base error for browser problems."""


class BrowserNotFoundError(BrowserError):
    """The selected browser executable could not be found."""


class LaunchError(BrowserError):
    """The browser was found, but the URL could not be launched."""


@dataclass(frozen=True)
class BrowserInfo:
    id: str
    name: str
    path: str | None = None

    @property
    def installed(self) -> bool:
        return self.id == "default" or bool(self.path)


@dataclass(frozen=True)
class BrowserSpec:
    id: str
    name: str
    exe_name: str
    registry_names: tuple[str, ...]
    relative_paths: tuple[str, ...]


# Order is also the order shown in the browser dropdown.
BROWSER_SPECS: tuple[BrowserSpec, ...] = (
    BrowserSpec(
        id="chrome",
        name="Google Chrome",
        exe_name="chrome.exe",
        registry_names=("chrome.exe",),
        relative_paths=(
            r"Google\Chrome\Application\chrome.exe",
            r"Chromium\Application\chrome.exe",
        ),
    ),
    BrowserSpec(
        id="edge",
        name="Microsoft Edge",
        exe_name="msedge.exe",
        registry_names=("msedge.exe",),
        relative_paths=(
            r"Microsoft\Edge\Application\msedge.exe",
        ),
    ),
    BrowserSpec(
        id="firefox",
        name="Mozilla Firefox",
        exe_name="firefox.exe",
        registry_names=("firefox.exe",),
        relative_paths=(
            r"Mozilla Firefox\firefox.exe",
        ),
    ),
    BrowserSpec(
        id="brave",
        name="Brave",
        exe_name="brave.exe",
        registry_names=("brave.exe",),
        relative_paths=(
            r"BraveSoftware\Brave-Browser\Application\brave.exe",
        ),
    ),
    BrowserSpec(
        id="opera",
        name="Opera",
        exe_name="opera.exe",
        registry_names=("opera.exe",),
        relative_paths=(
            r"Programs\Opera\opera.exe",
            r"Opera\opera.exe",
            r"Opera Launcher\launcher.exe",
        ),
    ),
    BrowserSpec(
        id="vivaldi",
        name="Vivaldi",
        exe_name="vivaldi.exe",
        registry_names=("vivaldi.exe",),
        relative_paths=(
            r"Vivaldi\Application\vivaldi.exe",
        ),
    ),
)

SPEC_BY_ID: dict[str, BrowserSpec] = {spec.id: spec for spec in BROWSER_SPECS}

DEFAULT_BROWSER = BrowserInfo(id="default", name="Default browser", path=None)


def browser_label(browser_id: str, browser_path: str = "") -> str:
    """Short label for cards and status messages."""
    if browser_id == "default":
        return "Default browser"
    spec = SPEC_BY_ID.get(browser_id)
    if spec is not None:
        return spec.name
    if browser_id == "custom" and browser_path:
        return Path(browser_path).stem or "Custom browser"
    return "Custom browser"


def _registry_app_path(exe_name: str) -> str | None:
    if winreg is None:
        return None
    access = winreg.KEY_READ
    roots = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    subkeys = (
        rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
        rf"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
    )
    for root in roots:
        for subkey in subkeys:
            try:
                with winreg.OpenKey(root, subkey, 0, access) as key:
                    value, _kind = winreg.QueryValueEx(key, None)
            except OSError:
                continue
            if isinstance(value, str):
                candidate = os.path.expandvars(value.strip().strip('"'))
                if candidate and os.path.isfile(candidate):
                    return os.path.normpath(candidate)
    return None


def detect_browsers(
    env: Mapping[str, str] | None = None,
    app_paths: Callable[[str], str | None] | None = None,
) -> list[BrowserInfo]:
    """Return the default browser option plus every installed supported browser."""
    env = os.environ if env is None else env
    app_paths = _registry_app_path if app_paths is None else app_paths
    found: list[BrowserInfo] = [DEFAULT_BROWSER]

    for spec in BROWSER_SPECS:
        path: str | None = None

        for registry_name in spec.registry_names:
            try:
                candidate = app_paths(registry_name)
            except Exception:
                candidate = None
            if candidate and os.path.isfile(candidate):
                path = os.path.normpath(candidate)
                break

        if path is None:
            roots: list[str] = []
            for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
                root = env.get(variable)
                if root:
                    roots.append(root)
            for root in roots:
                for relative in spec.relative_paths:
                    candidate = os.path.join(root, relative)
                    if os.path.isfile(candidate):
                        path = os.path.normpath(candidate)
                        break
                if path is not None:
                    break

        if path is not None:
            found.append(BrowserInfo(id=spec.id, name=spec.name, path=path))

    return found


def custom_browser_info(browser_path: str) -> BrowserInfo | None:
    path = browser_path.strip().strip('"')
    if not path:
        return None
    label = Path(path).stem or "Custom browser"
    return BrowserInfo(id="custom", name=f"{label} (custom)", path=path)


def resolve_browser(
    browser_id: str,
    browser_path: str = "",
    browsers: Iterable[BrowserInfo] | None = None,
) -> BrowserInfo:
    """Resolve the selected browser. Raises BrowserNotFoundError when unavailable."""
    if browser_id == "default":
        return DEFAULT_BROWSER

    if browser_id == "custom":
        info = custom_browser_info(browser_path)
        if info is None:
            raise BrowserNotFoundError(
                "No browser executable is selected for this shortcut. "
                "Open KeyBored and choose a browser for this key."
            )
        expanded = os.path.expandvars(os.path.expanduser(info.path))
        if not os.path.isfile(expanded):
            name = Path(expanded).name or expanded
            raise BrowserNotFoundError(
                f"The selected browser executable could not be found: {name}. "
                "Open KeyBored and choose another browser for this key."
            )
        return BrowserInfo(id="custom", name=info.name, path=os.path.normpath(expanded))

    spec = SPEC_BY_ID.get(browser_id)
    if spec is None:
        raise BrowserNotFoundError(
            "The selected browser is not supported. Open KeyBored and choose another browser."
        )

    available = detect_browsers() if browsers is None else browsers
    for info in available:
        if info.id == browser_id and info.path:
            return info

    raise BrowserNotFoundError(
        f"{spec.name} was not found on this PC. "
        "Open KeyBored and choose another browser for this key."
    )


def launch_url(
    url: str,
    browser: str = "default",
    browser_path: str = "",
    *,
    browsers: Iterable[BrowserInfo] | None = None,
    default_open: Callable[[str], object] | None = None,
    popen: Callable[..., object] | None = None,
) -> None:
    """Open URL in exactly the selected browser. Never falls back silently."""
    if browser == "default":
        opener = default_open or _open_with_default_app
        log.info("Opening URL in the default browser: %s", url)
        try:
            opener(url)
        except OSError as exc:
            detail = exc.strerror or str(exc)
            raise LaunchError(
                f"Windows could not open the link in the default browser. Details: {detail}"
            ) from exc
        return

    info = resolve_browser(browser, browser_path, browsers=browsers)
    assert info.path is not None
    log.info("Opening URL in %s (%s): %s", info.name, info.path, url)
    start_process = popen or subprocess.Popen
    try:
        start_process([info.path, url], close_fds=True)
    except OSError as exc:
        detail = exc.strerror or str(exc)
        raise LaunchError(
            f"{info.name} could not be started. Details: {detail}"
        ) from exc


def _open_with_default_app(url: str) -> None:
    if sys.platform == "win32":
        os.startfile(url)  # type: ignore[attr-defined]
    else:  # pragma: no cover - KeyBored targets Windows
        import webbrowser

        if not webbrowser.open(url):
            raise OSError("No default browser is available.")

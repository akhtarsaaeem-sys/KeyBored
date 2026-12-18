from __future__ import annotations

from pathlib import Path

import pytest

from keybored.browsers import (
    BrowserInfo,
    BrowserNotFoundError,
    DEFAULT_BROWSER,
    LaunchError,
    browser_label,
    custom_browser_info,
    detect_browsers,
    launch_url,
    resolve_browser,
)
from keybored.config import Shortcut


def touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZ")
    return path


def test_detects_installed_browsers_in_catalog_order(tmp_path: Path) -> None:
    pf = tmp_path / "Program Files"
    local = tmp_path / "Local"
    chrome = touch(pf / "Google" / "Chrome" / "Application" / "chrome.exe")
    firefox = touch(pf / "Mozilla Firefox" / "firefox.exe")
    brave = touch(local / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe")
    edge = touch(pf / "Microsoft" / "Edge" / "Application" / "msedge.exe")

    def app_paths(exe_name: str) -> str | None:
        if exe_name == "msedge.exe":
            return str(edge)
        if exe_name == "opera.exe":
            return str(tmp_path / "missing" / "opera.exe")
        return None

    browsers = detect_browsers(
        env={"PROGRAMFILES": str(pf), "LOCALAPPDATA": str(local)},
        app_paths=app_paths,
    )
    assert [b.id for b in browsers] == ["default", "chrome", "edge", "firefox", "brave"]
    assert browsers[0] == DEFAULT_BROWSER
    assert browsers[1] == BrowserInfo("chrome", "Google Chrome", str(chrome))
    assert browsers[2].path == str(edge)
    assert browsers[3].path == str(firefox)
    assert browsers[4].path == str(brave)
    assert all(info.installed for info in browsers)


def test_detection_uses_x86_install_root_and_vivaldi(tmp_path: Path) -> None:
    pf86 = tmp_path / "Program Files (x86)"
    vivaldi = touch(pf86 / "Vivaldi" / "Application" / "vivaldi.exe")
    browsers = detect_browsers(
        env={"PROGRAMFILES(X86)": str(pf86)},
        app_paths=lambda exe: None,
    )
    assert [(b.id, b.path) for b in browsers[1:]] == [("vivaldi", str(vivaldi))]


def test_detection_never_returns_nonexistent_paths_or_raises(tmp_path: Path) -> None:
    def broken_app_paths(exe_name: str) -> str | None:
        raise RuntimeError("registry is busy")

    browsers = detect_browsers(env={"PROGRAMFILES": str(tmp_path / "empty")}, app_paths=broken_app_paths)
    assert browsers == [DEFAULT_BROWSER]


def test_resolve_known_browser_requires_its_own_entry() -> None:
    chrome = BrowserInfo("chrome", "Google Chrome", r"C:\Browsers\chrome.exe")
    edge = BrowserInfo("edge", "Microsoft Edge", r"C:\Browsers\msedge.exe")
    assert resolve_browser("chrome", browsers=[chrome, edge]) == chrome
    assert resolve_browser("edge", browsers=[chrome, edge]) == edge
    assert resolve_browser("default", browsers=[]) == DEFAULT_BROWSER

    with pytest.raises(BrowserNotFoundError, match="Mozilla Firefox was not found"):
        resolve_browser("firefox", browsers=[chrome, edge])
    with pytest.raises(BrowserNotFoundError, match="not supported"):
        resolve_browser("netscape", browsers=[chrome, edge])


def test_custom_executable_must_exist_and_can_be_any_file(tmp_path: Path) -> None:
    custom = touch(tmp_path / "My Browser" / "mybrowser.exe")
    info = resolve_browser("custom", str(custom), browsers=[])
    assert info.id == "custom"
    assert info.path == str(custom)
    assert "mybrowser" in info.name

    info = custom_browser_info(str(custom))
    assert info is not None and info.name == "mybrowser (custom)"
    assert custom_browser_info("  ") is None

    with pytest.raises(BrowserNotFoundError, match="No browser executable is selected"):
        resolve_browser("custom", "", browsers=[])
    with pytest.raises(BrowserNotFoundError, match="could not be found"):
        resolve_browser("custom", str(tmp_path / "gone.exe"), browsers=[])


def test_each_shortcut_launches_its_own_selected_browser(tmp_path: Path) -> None:
    chrome = BrowserInfo("chrome", "Google Chrome", str(tmp_path / "chrome.exe"))
    edge = BrowserInfo("edge", "Microsoft Edge", str(tmp_path / "msedge.exe"))
    firefox = BrowserInfo("firefox", "Mozilla Firefox", str(tmp_path / "firefox.exe"))
    browsers = [DEFAULT_BROWSER, chrome, edge, firefox]

    shortcuts = {
        4: Shortcut(4, "YouTube", "https://www.youtube.com/feed/subscriptions", "chrome"),
        5: Shortcut(5, "MrBeast", "https://www.youtube.com/@MrBeast/videos?x=1#top", "edge"),
        6: Shortcut(6, "Netflix", "https://www.netflix.com/browse", "firefox"),
    }
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_popen(args: list[str], **kwargs: object) -> object:
        calls.append((args, kwargs))
        return object()

    for shortcut in shortcuts.values():
        launch_url(
            shortcut.url,
            shortcut.browser,
            shortcut.browser_path,
            browsers=browsers,
            popen=fake_popen,
        )

    assert [args for args, _kw in calls] == [
        [chrome.path, shortcuts[4].url],
        [edge.path, shortcuts[5].url],
        [firefox.path, shortcuts[6].url],
    ]
    assert all(kw["close_fds"] is True for _args, kw in calls)
    assert all("shell" not in kw for _args, kw in calls)


def test_default_browser_option_uses_windows_default_opener(tmp_path: Path) -> None:
    opened: list[str] = []
    popen_calls: list[object] = []

    launch_url(
        "https://example.com/deep/link?x=1#frag",
        "default",
        "",
        browsers=[],
        default_open=opened.append,
        popen=lambda *a, **k: popen_calls.append((a, k)),
    )
    assert opened == ["https://example.com/deep/link?x=1#frag"]
    assert popen_calls == []


def test_missing_selected_browser_errors_without_fallback() -> None:
    chrome = BrowserInfo("chrome", "Google Chrome", r"C:\Browsers\chrome.exe")
    opened: list[str] = []
    popen_calls: list[object] = []

    # Firefox was configured earlier, but it is no longer installed.
    with pytest.raises(BrowserNotFoundError, match="Mozilla Firefox was not found"):
        launch_url(
            "https://example.com",
            "firefox",
            "",
            browsers=[DEFAULT_BROWSER, chrome],
            default_open=opened.append,
            popen=lambda *a, **k: popen_calls.append((a, k)),
        )
    assert opened == []
    assert popen_calls == []


def test_custom_browser_launches_even_when_no_known_browsers_exist(tmp_path: Path) -> None:
    custom = touch(tmp_path / "Portable" / "browser.exe")
    calls: list[list[str]] = []
    launch_url(
        "http://localhost:8080/a?b=c#d",
        "custom",
        str(custom),
        browsers=[],
        default_open=lambda url: (_ for _ in ()).throw(AssertionError("default opener called")),
        popen=lambda args, **kwargs: calls.append(args),
    )
    assert calls == [[str(custom), "http://localhost:8080/a?b=c#d"]]


def test_process_launch_errors_become_launch_error(tmp_path: Path) -> None:
    chrome = BrowserInfo("chrome", "Google Chrome", str(tmp_path / "chrome.exe"))
    with pytest.raises(LaunchError, match="Google Chrome could not be started"):
        launch_url(
            "https://example.com",
            "chrome",
            "",
            browsers=[chrome],
            popen=lambda *a, **k: (_ for _ in ()).throw(OSError(193, "Not a valid Win32 application")),
        )
    with pytest.raises(LaunchError, match="default browser"):
        launch_url(
            "https://example.com",
            "default",
            default_open=lambda url: (_ for _ in ()).throw(OSError(2, "The system cannot find the file specified")),
        )


def test_labels_for_cards_and_messages(tmp_path: Path) -> None:
    assert browser_label("default") == "Default browser"
    assert browser_label("chrome") == "Google Chrome"
    assert browser_label("edge") == "Microsoft Edge"
    assert browser_label("firefox") == "Mozilla Firefox"
    assert browser_label("custom", str(tmp_path / "My Browser.exe")) == "My Browser"
    assert browser_label("custom", "") == "Custom browser"
    assert browser_label("something-else") == "Custom browser"

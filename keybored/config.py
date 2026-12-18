"""Persistent shortcut configuration and URL validation."""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

log = logging.getLogger(__name__)

SHORTCUT_KEYS: tuple[int, ...] = (7, 8, 9, 4, 5, 6, 1, 2, 3)
CONFIG_VERSION = 2
MAX_NAME_LENGTH = 60

BROWSER_IDS: tuple[str, ...] = (
    "default",
    "chrome",
    "edge",
    "firefox",
    "brave",
    "opera",
    "vivaldi",
    "custom",
)

# The sample shortcuts that KeyBored 1.0.0 seeded into new installations.
# They are kept only so old settings files can be migrated safely.
LEGACY_SAMPLE_ASSIGNMENTS: dict[int, tuple[str, str]] = {
    7: ("Reddit", "https://www.reddit.com"),
    8: ("ChatGPT", "https://chatgpt.com"),
    9: ("GitHub", "https://github.com"),
    4: ("YouTube", "https://www.youtube.com"),
    5: ("MrBeast", "https://www.youtube.com/@MrBeast"),
    6: ("Netflix", "https://www.netflix.com"),
    1: ("Instagram", "https://www.instagram.com"),
    2: ("Spotify", "https://open.spotify.com"),
    3: ("Gmail", "https://mail.google.com"),
}

_SCHEME_WITH_SLASHES = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_SCHEME_WITHOUT_SLASHES = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:(?!\d)")
_LABEL_RE = re.compile(
    r"^[A-Za-z0-9\u00a1-\uffff](?:[A-Za-z0-9\u00a1-\uffff-]{0,61}[A-Za-z0-9\u00a1-\uffff])?$"
)


class ConfigError(RuntimeError):
    """The configuration file could not be read or written."""


class ValidationError(ValueError):
    """A shortcut field has an invalid value."""


@dataclass(frozen=True)
class Shortcut:
    key: int
    name: str
    url: str
    browser: str = "default"
    browser_path: str = ""
    enabled: bool = True

    @property
    def assigned(self) -> bool:
        return bool(self.name and self.url)

    @property
    def display_name(self) -> str:
        return self.name if self.assigned else "Not assigned"

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "url": self.url,
            "browser": self.browser,
            "browser_path": self.browser_path,
            "enabled": self.enabled,
        }


@dataclass
class AppConfig:
    shortcuts: dict[int, Shortcut] = field(default_factory=dict)
    version: int = CONFIG_VERSION

    @classmethod
    def defaults(cls) -> "AppConfig":
        items = {
            key: Shortcut(key=key, name="", url="", enabled=False)
            for key in SHORTCUT_KEYS
        }
        return cls(shortcuts=items, version=CONFIG_VERSION)

    def copy(self) -> "AppConfig":
        return AppConfig(
            shortcuts={key: replace(value) for key, value in self.shortcuts.items()},
            version=self.version,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": CONFIG_VERSION,
            "shortcuts": [
                self.shortcuts[key].to_dict()
                for key in SHORTCUT_KEYS
                if key in self.shortcuts
            ],
        }

    @classmethod
    def from_dict(cls, data: Any) -> "AppConfig":
        if not isinstance(data, dict) or not isinstance(data.get("shortcuts"), list):
            raise ConfigError("The configuration file has an unsupported format.")

        config = cls.defaults()
        seen: set[int] = set()
        for item in data["shortcuts"]:
            if not isinstance(item, dict):
                continue
            key = item.get("key")
            if type(key) is not int or key not in SHORTCUT_KEYS:
                continue

            base = config.shortcuts[key]
            raw_name = item.get("name", base.name)
            raw_url = item.get("url", base.url)
            raw_browser = item.get("browser", base.browser)
            raw_path = item.get("browser_path", base.browser_path)
            raw_enabled = item.get("enabled", base.enabled)

            name = raw_name.strip() if isinstance(raw_name, str) else ""
            url = raw_url.strip() if isinstance(raw_url, str) else ""
            browser = raw_browser if raw_browser in BROWSER_IDS else "default"
            browser_path = raw_path.strip() if isinstance(raw_path, str) else ""
            if browser != "custom":
                browser_path = ""
            enabled = raw_enabled if isinstance(raw_enabled, bool) else False

            if not url:
                config.shortcuts[key] = Shortcut(
                    key=key,
                    name="",
                    url="",
                    browser=browser,
                    browser_path=browser_path,
                    enabled=False,
                )
            elif name:
                try:
                    config.shortcuts[key] = validate_shortcut(
                        key=key,
                        name=name,
                        url=url,
                        enabled=enabled,
                        browser=browser,
                        browser_path=browser_path,
                    )
                except ValidationError:
                    # Keep the user's text for repair, but never launch an invalid URL.
                    config.shortcuts[key] = Shortcut(
                        key=key,
                        name=name,
                        url=url,
                        browser=browser,
                        browser_path=browser_path,
                        enabled=False,
                    )
            else:
                # A URL without a name is kept for repair and cannot launch yet.
                config.shortcuts[key] = Shortcut(
                    key=key,
                    name="",
                    url=url,
                    browser=browser,
                    browser_path=browser_path,
                    enabled=False,
                )
            seen.add(key)

        return config


def _same_legacy_url(raw: str, sample: str) -> bool:
    try:
        return url_identity(normalize_url(raw)) == url_identity(sample)
    except ValidationError:
        return raw.strip().rstrip("/").lower() == sample.rstrip("/").lower()


def migrate_config_data(data: Any) -> tuple[Any, int]:
    """Remove the sample shortcuts seeded by KeyBored 1.0.0 settings files.

    Only entries whose key, name, and URL exactly match the old sample list are
    cleared. User-created shortcuts with other names or URLs are preserved.
    Returns the possibly updated data and the number of sample entries cleared.
    """
    if not isinstance(data, dict) or not isinstance(data.get("shortcuts"), list):
        return data, 0
    version = data.get("version")
    if isinstance(version, int) and version >= CONFIG_VERSION:
        return data, 0

    removed = 0
    shortcuts: list[Any] = []
    for item in data["shortcuts"]:
        if isinstance(item, dict):
            key = item.get("key")
            name = item.get("name")
            url = item.get("url")
            if type(key) is int and key in LEGACY_SAMPLE_ASSIGNMENTS:
                sample_name, sample_url = LEGACY_SAMPLE_ASSIGNMENTS[key]
                if (
                    isinstance(name, str)
                    and isinstance(url, str)
                    and name.strip().casefold() == sample_name.casefold()
                    and _same_legacy_url(url, sample_url)
                ):
                    shortcuts.append(
                        {
                            "key": key,
                            "name": "",
                            "url": "",
                            "browser": "default",
                            "browser_path": "",
                            "enabled": False,
                        }
                    )
                    removed += 1
                    continue
        shortcuts.append(item)

    migrated = dict(data)
    migrated["shortcuts"] = shortcuts
    migrated["version"] = CONFIG_VERSION
    return migrated, removed


def normalize_url(raw: str) -> str:
    """Return a clean http(s) URL, or raise ValidationError."""
    if not isinstance(raw, str):
        raise ValidationError("Enter a website URL.")
    value = raw.strip()
    if not value:
        raise ValidationError("Enter a website URL, or turn off Enable for this key.")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValidationError("The URL cannot contain spaces or control characters.")

    if value.startswith("//"):
        value = "https:" + value
    elif not _SCHEME_WITH_SLASHES.match(value):
        if _SCHEME_WITHOUT_SLASHES.match(value):
            raise ValidationError("Use an http:// or https:// web address.")
        value = "https://" + value

    if "\\" in value:
        raise ValidationError("The URL contains an invalid character: \\")

    try:
        parts = urlsplit(value)
    except ValueError:
        raise ValidationError("Enter a valid website URL.") from None

    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValidationError("Use an http:// or https:// web address.")
    if not parts.netloc:
        raise ValidationError("The URL needs a website address, such as example.com.")

    try:
        host = parts.hostname
    except ValueError:
        raise ValidationError("The URL has an invalid website address.") from None
    if not host:
        raise ValidationError("The URL needs a website address, such as example.com.")

    try:
        parts.port
    except ValueError:
        raise ValidationError("The URL has an invalid port number.") from None

    if ":" in host:
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            raise ValidationError("The URL has an invalid website address.") from None
    else:
        cleaned_host = host[:-1] if host.endswith(".") else host
        labels = cleaned_host.split(".")
        if not cleaned_host or len(cleaned_host) > 253 or any(
            not _LABEL_RE.fullmatch(label) for label in labels
        ):
            raise ValidationError("The URL has an invalid website address.")

    return urlunsplit((scheme, parts.netloc, parts.path, parts.query, parts.fragment))


def url_identity(url: str) -> str:
    """A normalized key used only to detect duplicate shortcuts."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    default_port = 443 if scheme == "https" else 80
    host_part = f"[{host}]" if ":" in host else host
    netloc = host_part if port in (None, default_port) else f"{host_part}:{port}"
    path = parts.path or "/"
    return urlunsplit((scheme, netloc, path, parts.query, parts.fragment))


def validate_shortcut(
    key: int,
    name: str,
    url: str,
    enabled: bool = True,
    browser: str = "default",
    browser_path: str = "",
) -> Shortcut:
    """Validate and clean one shortcut."""
    if key not in SHORTCUT_KEYS:
        raise ValidationError("Only numpad keys 1 to 9 can be assigned.")
    if browser not in BROWSER_IDS:
        browser = "default"
    browser_path = browser_path.strip() if browser == "custom" else ""

    clean_name = " ".join(name.split()) if isinstance(name, str) else ""
    clean_url = url.strip() if isinstance(url, str) else ""

    if not clean_url:
        if not clean_name:
            # Clearing both fields unassigns the key, even when Enable is on.
            return Shortcut(
                key=key,
                name="",
                url="",
                browser=browser,
                browser_path=browser_path,
                enabled=False,
            )
        if enabled:
            raise ValidationError(
                "Enter a website URL, or turn off Enable for this key."
            )
        return Shortcut(
            key=key,
            name="",
            url="",
            browser=browser,
            browser_path=browser_path,
            enabled=False,
        )

    if not clean_name:
        raise ValidationError("Enter a website name.")
    if len(clean_name) > MAX_NAME_LENGTH:
        raise ValidationError(
            f"Use {MAX_NAME_LENGTH} characters or fewer for the website name."
        )

    return Shortcut(
        key=key,
        name=clean_name,
        url=normalize_url(clean_url),
        browser=browser,
        browser_path=browser_path,
        enabled=bool(enabled),
    )


def build_shortcut(
    config: AppConfig,
    key: int,
    name: str,
    url: str,
    browser: str = "default",
    browser_path: str = "",
    enabled: bool = True,
) -> Shortcut:
    """Validate a shortcut against the other enabled shortcuts."""
    candidate = validate_shortcut(
        key=key,
        name=name,
        url=url,
        enabled=enabled,
        browser=browser,
        browser_path=browser_path,
    )
    if candidate.enabled and candidate.url:
        wanted = url_identity(candidate.url)
        for other in config.shortcuts.values():
            if other.key == candidate.key or not other.enabled or not other.url:
                continue
            if url_identity(other.url) == wanted:
                raise ValidationError(
                    f"This URL is already assigned to Numpad {other.key} ({other.name})."
                )
    return candidate


def default_config_path() -> Path:
    override = os.environ.get("KEYBORED_CONFIG")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    return root / "KeyBored" / "config.json"


def _replace_with_retry(source: str, destination: Path, attempts: int = 5) -> None:
    """Replace a file, retrying briefly if Windows reports a transient lock.

    Antivirus scanners and the search indexer can hold a newly written file for
    a few milliseconds. A failed replace would otherwise lose the save.
    """
    delay = 0.03
    for attempt in range(attempts):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)
            delay *= 2


class ConfigStore:
    """Thread-safe JSON configuration store with atomic writes."""

    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        self.path = Path(path) if path is not None else default_config_path()
        self._lock = threading.RLock()
        self._config = AppConfig.defaults()
        self.last_error: str | None = None

    def load(self) -> AppConfig:
        with self._lock:
            self.last_error = None
            if not self.path.exists():
                self._config = AppConfig.defaults()
                return self.snapshot()

            try:
                raw = self.path.read_text(encoding="utf-8")
                data = json.loads(raw)
                migrated_data, removed = migrate_config_data(data)
                config = AppConfig.from_dict(migrated_data)
            except (OSError, UnicodeError) as exc:
                self._config = AppConfig.defaults()
                self.last_error = (
                    "The settings file could not be read. Built-in defaults are loaded. "
                    f"Details: {exc}"
                )
                return self.snapshot()
            except (json.JSONDecodeError, ConfigError) as exc:
                backup_name = self._backup_broken_file()
                self._config = AppConfig.defaults()
                note = f" A backup was saved as {backup_name}." if backup_name else ""
                self.last_error = (
                    f"The settings file was damaged, so built-in defaults are loaded.{note}"
                )
                return self.snapshot()

            if migrated_data is not data:
                if removed:
                    backup = self._backup_file("backup")
                    log.info(
                        "Removed %d sample shortcut(s) from settings; backup: %s",
                        removed,
                        backup or "not saved",
                    )
                try:
                    self._write(config)
                except ConfigError as exc:
                    # The cleaned settings still work in memory; try again next start.
                    log.warning("Could not save migrated settings: %s", exc)

            self._config = config
            return self.snapshot()

    def snapshot(self) -> AppConfig:
        with self._lock:
            return self._config.copy()

    def get(self, key: int) -> Shortcut | None:
        with self._lock:
            shortcut = self._config.shortcuts.get(key)
            return replace(shortcut) if shortcut is not None else None

    def active_keys(self) -> set[int]:
        with self._lock:
            return {
                key
                for key, shortcut in self._config.shortcuts.items()
                if shortcut.enabled and shortcut.url
            }

    def update_shortcut(
        self,
        key: int,
        name: str,
        url: str,
        browser: str = "default",
        browser_path: str = "",
        enabled: bool = True,
    ) -> Shortcut:
        with self._lock:
            candidate = build_shortcut(
                self._config,
                key=key,
                name=name,
                url=url,
                browser=browser,
                browser_path=browser_path,
                enabled=enabled,
            )
            config = self._config.copy()
            config.shortcuts[key] = candidate
            self._write(config)
            self._config = config
            return replace(candidate)

    def save(self, config: AppConfig) -> None:
        with self._lock:
            self._write(config)
            self._config = config.copy()

    def _write(self, config: AppConfig) -> None:
        temp_path: str | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_path = tempfile.mkstemp(
                prefix=self.path.name + ".", suffix=".tmp", dir=str(self.path.parent)
            )
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(config.to_dict(), handle, indent=2, ensure_ascii=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            _replace_with_retry(temp_path, self.path)
            temp_path = None
        except OSError as exc:
            detail = exc.strerror or str(exc)
            raise ConfigError(
                f"KeyBored could not save settings to {self.path}. Details: {detail}"
            ) from exc
        finally:
            if temp_path:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass

    def _backup_broken_file(self) -> str | None:
        return self._backup_file("broken")

    def _backup_file(self, tag: str) -> str | None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.stem}.{tag}-{stamp}{self.path.suffix}")
        try:
            shutil.copy2(self.path, backup)
            return backup.name
        except OSError:
            return None

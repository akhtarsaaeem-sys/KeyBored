from __future__ import annotations

import json
from pathlib import Path

import pytest

from keybored.config import (
    CONFIG_VERSION,
    AppConfig,
    ConfigError,
    ConfigStore,
    LEGACY_SAMPLE_ASSIGNMENTS,
    SHORTCUT_KEYS,
    ValidationError,
    build_shortcut,
    default_config_path,
    migrate_config_data,
    normalize_url,
    url_identity,
    validate_shortcut,
)


def make_store(tmp_path: Path) -> ConfigStore:
    store = ConfigStore(tmp_path / "config.json")
    store.load()
    return store


def test_defaults_start_with_all_nine_numpad_keys_empty() -> None:
    config = AppConfig.defaults()
    assert set(config.shortcuts) == set(SHORTCUT_KEYS)
    assert SHORTCUT_KEYS == (7, 8, 9, 4, 5, 6, 1, 2, 3)
    for key in SHORTCUT_KEYS:
        shortcut = config.shortcuts[key]
        assert shortcut.key == key
        assert shortcut.name == ""
        assert shortcut.url == ""
        assert shortcut.browser == "default"
        assert shortcut.browser_path == ""
        assert shortcut.enabled is False
        assert shortcut.assigned is False
    assert config.version == CONFIG_VERSION


def test_config_path_uses_appdata_or_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KEYBORED_CONFIG", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert default_config_path() == tmp_path / "KeyBored" / "config.json"
    override = tmp_path / "custom" / "settings.json"
    monkeypatch.setenv("KEYBORED_CONFIG", str(override))
    assert default_config_path() == override


def test_missing_file_loads_defaults_without_error(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "missing" / "config.json")
    config = store.load()
    assert store.last_error is None
    assert len(config.shortcuts) == 9
    assert all(not s.assigned and not s.url for s in config.shortcuts.values())
    assert store.active_keys() == set()
    assert not store.path.exists()


def test_each_key_stores_its_own_browser_url_and_state(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    store = make_store(tmp_path)
    store.update_shortcut(
        7, "Reddit Python", "https://www.reddit.com/r/python/?sort=top#posts", "chrome", "", True
    )
    store.update_shortcut(
        8, "Local Docs", "http://localhost:8080/docs?q=a%20b#intro", "edge", "", True
    )
    store.update_shortcut(
        9, "GitHub Issues", "github.com/notifications", "firefox", "", False
    )
    store.update_shortcut(
        4,
        "Custom Browser Site",
        "https://example.com/deep/link?x=1#part",
        "custom",
        r"C:\Browsers\My Browser\browser.exe",
        True,
    )

    reloaded = ConfigStore(path)
    config = reloaded.load()
    assert reloaded.last_error is None

    s7, s8, s9, s4 = (config.shortcuts[k] for k in (7, 8, 9, 4))
    assert s7.browser == "chrome" and s7.url.endswith("/r/python/?sort=top#posts")
    assert s8.browser == "edge" and s8.url == "http://localhost:8080/docs?q=a%20b#intro"
    assert s9.browser == "firefox" and s9.enabled is False
    assert s4.browser == "custom"
    assert s4.browser_path == r"C:\Browsers\My Browser\browser.exe"

    # Independent browser choices stay separate.
    assert s7.browser != s8.browser != s9.browser
    assert config.shortcuts[5].browser == "default"
    assert config.shortcuts[1].browser == "default"

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["version"] == CONFIG_VERSION
    assert [item["key"] for item in saved["shortcuts"]] == list(SHORTCUT_KEYS)
    assert not list(tmp_path.glob("*.tmp"))


def test_corrupt_json_is_backed_up_and_defaults_are_loaded(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{ this is not json", encoding="utf-8")
    store = ConfigStore(path)
    config = store.load()
    assert len(config.shortcuts) == 9
    assert store.last_error and "defaults" in store.last_error
    backups = list(tmp_path.glob("config.broken-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "{ this is not json"


def test_unsupported_config_shape_is_backed_up(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"version": 1, "shortcuts": {}}), encoding="utf-8")
    store = ConfigStore(path)
    store.load()
    assert store.last_error and "defaults" in store.last_error
    assert len(list(tmp_path.glob("config.broken-*.json"))) == 1


def test_from_dict_keeps_good_entries_and_disables_bad_ones() -> None:
    data = {
        "version": CONFIG_VERSION,
        "shortcuts": [
            {"key": 9, "name": "My GitHub", "url": "https://github.com/me", "browser": "bogus", "enabled": True},
            {"key": 8, "name": "Bad URL", "url": "javascript:alert(1)", "browser": "chrome", "enabled": True},
            {"key": 7, "name": "Blank", "url": "", "browser": "edge", "enabled": True},
            {"key": 6, "name": "", "url": "https://nameless.example", "browser": "default", "enabled": True},
            {"key": 42, "name": "Ignored", "url": "https://ignored.example", "enabled": True},
        ],
    }
    config = AppConfig.from_dict(data)
    assert config.shortcuts[9].name == "My GitHub"
    assert config.shortcuts[9].browser == "default"
    # Damaged entries keep the user's text but never launch anything.
    assert config.shortcuts[8].name == "Bad URL"
    assert config.shortcuts[8].url == "javascript:alert(1)"
    assert config.shortcuts[8].enabled is False
    assert config.shortcuts[7].assigned is False
    assert config.shortcuts[7].enabled is False
    assert config.shortcuts[7].browser == "edge"
    assert config.shortcuts[6].name == ""
    assert config.shortcuts[6].url == "https://nameless.example"
    assert config.shortcuts[6].enabled is False
    # Keys absent from the file are empty, never seeded with sample sites.
    assert config.shortcuts[5].assigned is False
    assert 42 not in config.shortcuts


def test_legacy_sample_config_is_cleaned_and_backed_up(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    items = [
        {
            "key": key,
            "name": name,
            "url": url,
            "browser": "default",
            "browser_path": "",
            "enabled": True,
        }
        for key, (name, url) in LEGACY_SAMPLE_ASSIGNMENTS.items()
    ]
    # The development installation had changed one sample's browser.
    for item in items:
        if item["key"] == 1:
            item["browser"] = "chrome"
    original_text = json.dumps({"version": 1, "shortcuts": items}, indent=2)
    path.write_text(original_text, encoding="utf-8")

    store = ConfigStore(path)
    config = store.load()
    assert store.last_error is None
    assert store.active_keys() == set()
    for key in SHORTCUT_KEYS:
        shortcut = config.shortcuts[key]
        assert shortcut.name == "" and shortcut.url == ""
        assert shortcut.enabled is False
        assert shortcut.browser == "default"

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["version"] == CONFIG_VERSION
    assert all(item["name"] == "" and item["url"] == "" for item in saved["shortcuts"])

    backups = list(tmp_path.glob("config.backup-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == original_text


def test_migration_keeps_user_created_shortcuts(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    data = {
        "version": 1,
        "shortcuts": [
            # Old sample on key 7: must be cleared.
            {"key": 7, "name": "Reddit", "url": "https://www.reddit.com", "browser": "default", "enabled": True},
            # The user renamed the sample or changed its URL: keep it.
            {"key": 8, "name": "My ChatGPT", "url": "https://chatgpt.com", "browser": "edge", "enabled": True},
            {"key": 9, "name": "GitHub", "url": "https://github.com/notifications", "browser": "chrome", "enabled": True},
            # The user chose their own name for a site that uses a sample URL.
            {"key": 4, "name": "Videos", "url": "https://www.youtube.com", "browser": "default", "enabled": False},
            # Genuine custom shortcut.
            {"key": 1, "name": "Docs", "url": "https://docs.python.org", "browser": "firefox", "enabled": True},
        ],
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    store = ConfigStore(path)
    config = store.load()
    assert store.last_error is None
    assert config.shortcuts[7].assigned is False
    assert config.shortcuts[8].name == "My ChatGPT" and config.shortcuts[8].browser == "edge"
    assert config.shortcuts[9].url == "https://github.com/notifications"
    assert config.shortcuts[4].name == "Videos" and config.shortcuts[4].enabled is False
    assert config.shortcuts[1].url == "https://docs.python.org" and config.shortcuts[1].enabled is True
    assert store.active_keys() == {8, 9, 1}

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["version"] == CONFIG_VERSION
    assert len(list(tmp_path.glob("config.backup-*.json"))) == 1


def test_v1_config_without_samples_upgrades_without_backup(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    data = {
        "version": 1,
        "shortcuts": [
            {"key": 1, "name": "Docs", "url": "https://docs.python.org", "browser": "firefox", "enabled": True},
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    store = ConfigStore(path)
    config = store.load()
    assert store.last_error is None
    assert config.shortcuts[1].url == "https://docs.python.org"
    assert config.shortcuts[2].assigned is False
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == CONFIG_VERSION
    assert list(tmp_path.glob("config.backup-*.json")) == []


def test_new_version_config_never_drops_saved_entries() -> None:
    data = {
        "version": CONFIG_VERSION,
        "shortcuts": [
            {"key": 7, "name": "Reddit", "url": "https://www.reddit.com", "browser": "default", "enabled": True},
        ],
    }
    migrated, removed = migrate_config_data(data)
    assert removed == 0
    assert migrated is data


def test_migration_matches_sample_url_equivalents_only() -> None:
    data = {
        "version": 1,
        "shortcuts": [
            {"key": 9, "name": "github", "url": "HTTPS://GITHUB.COM/", "browser": "default", "enabled": True},
            {"key": 8, "name": "ChatGPT", "url": "https://example.com", "browser": "default", "enabled": True},
        ],
    }
    migrated, removed = migrate_config_data(data)
    assert removed == 1
    first, second = migrated["shortcuts"]
    assert first == {"key": 9, "name": "", "url": "", "browser": "default", "browser_path": "", "enabled": False}
    assert second["name"] == "ChatGPT" and second["url"] == "https://example.com"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("example.com", "https://example.com"),
        ("example.com/path?x=1#frag", "https://example.com/path?x=1#frag"),
        ("http://example.com", "http://example.com"),
        ("HTTPS://Example.com/Path?q=1#top", "https://Example.com/Path?q=1#top"),
        ("https://example.com:8443/a/b?x=1&y=2#part", "https://example.com:8443/a/b?x=1&y=2#part"),
        ("http://localhost:3000/app", "http://localhost:3000/app"),
        ("http://127.0.0.1:8080/status", "http://127.0.0.1:8080/status"),
        ("https://[::1]:8000/a", "https://[::1]:8000/a"),
        ("münich.example/pfad", "https://münich.example/pfad"),
        ("//cdn.example.com/file", "https://cdn.example.com/file"),
    ],
)
def test_valid_urls_keep_http_paths_queries_and_fragments(raw: str, expected: str) -> None:
    assert normalize_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "javascript:alert(1)",
        "mailto:someone@example.com",
        "ftp://example.com/file",
        "file:///C:/Windows/notepad.exe",
        "data:text/html,hello",
        "https://",
        "http://",
        "https://exa mple.com",
        "https://example.com/a b",
        "https://example.com/a\tb",
        "https://example.com:abc",
        "https://example.com:99999",
        "https://-bad.example",
        "https://bad-.example",
        "https://bad_.example",
        "http:example.com",
        "https://example.com\\path",
        "https://.example.com",
    ],
)
def test_invalid_or_unsafe_urls_are_rejected(raw: str) -> None:
    with pytest.raises(ValidationError):
        normalize_url(raw)


def test_duplicate_identity_normalizes_only_safe_equivalents() -> None:
    assert url_identity("https://example.com") == url_identity("HTTPS://EXAMPLE.COM/")
    assert url_identity("https://example.com:443/a") == url_identity("https://example.com/a")
    assert url_identity("http://example.com:80/a") == url_identity("http://example.com/a")
    assert url_identity("https://example.com/Path") != url_identity("https://example.com/path")
    assert url_identity("https://example.com/?a=1") != url_identity("https://example.com/?a=2")
    assert url_identity("http://example.com/") != url_identity("https://example.com/")
    assert url_identity("https://example.com/#one") != url_identity("https://example.com/#two")


def test_update_shortcut_validates_cleans_and_persists(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    saved = store.update_shortcut(7, "  GitHub   Docs ", "github.com/org/repo", "chrome", "", True)
    assert saved.name == "GitHub Docs"
    assert saved.url == "https://github.com/org/repo"
    assert saved.browser == "chrome"
    assert store.get(7) == saved

    reloaded = make_store(tmp_path)
    assert reloaded.get(7) == saved


def test_enabled_shortcut_requires_url_and_name(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.update_shortcut(7, "Reddit", "https://www.reddit.com", "default", "", True)
    with pytest.raises(ValidationError, match="website URL"):
        store.update_shortcut(7, "Reddit", "", "default", "", True)
    with pytest.raises(ValidationError, match="website name"):
        store.update_shortcut(7, "   ", "https://example.com", "default", "", True)
    with pytest.raises(ValidationError, match="60"):
        store.update_shortcut(7, "x" * 61, "https://example.com", "default", "", True)
    with pytest.raises(ValidationError):
        store.update_shortcut(0, "Bad key", "https://example.com", "default", "", True)
    assert store.get(7).url == "https://www.reddit.com"


def test_empty_shortcut_clears_even_when_enable_is_on(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.update_shortcut(1, "Old name", "https://example.com", "edge", "", True)
    saved = store.update_shortcut(1, "", "   ", "edge", "", True)
    assert saved.assigned is False
    assert saved.name == "" and saved.url == "" and saved.enabled is False
    assert 1 not in store.active_keys()
    assert store.get(1) == saved
    assert store.get(1).browser == "edge"

    # A blank name with a real URL is still an error, even when disabled.
    with pytest.raises(ValidationError, match="website name"):
        store.update_shortcut(1, "", "https://example.com", "edge", "", False)


def test_duplicate_url_is_rejected_with_the_other_key_and_name(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.update_shortcut(7, "Reddit", "https://www.reddit.com", "default", "", True)
    store.update_shortcut(8, "ChatGPT", "https://chatgpt.com", "default", "", True)
    with pytest.raises(ValidationError, match="Numpad 7 \\(Reddit\\)"):
        store.update_shortcut(8, "Reddit again", "https://www.reddit.com/", "edge", "", True)
    assert store.get(8).name == "ChatGPT"
    assert store.get(8).url == "https://chatgpt.com"

    # The same key may be re-saved with its own URL.
    saved = store.update_shortcut(7, "Reddit", "https://www.reddit.com/", "firefox", "", True)
    assert saved.browser == "firefox"

    # A disabled shortcut can duplicate an enabled one without blocking it.
    disabled = store.update_shortcut(9, "Reddit off", "https://www.reddit.com", "edge", "", False)
    assert disabled.enabled is False

    # Disabled duplicates do not count. Once key 7 is off too, key 8 may take the URL.
    store.update_shortcut(7, "Reddit", "https://www.reddit.com", "firefox", "", False)
    saved = store.update_shortcut(8, "Reddit enabled", "https://www.reddit.com", "chrome", "", True)
    assert saved.key == 8 and saved.enabled is True
    assert store.get(7).enabled is False and store.get(9).enabled is False
    with pytest.raises(ValidationError, match="Numpad 8 \\(Reddit enabled\\)"):
        store.update_shortcut(5, "Blocked copy", "https://www.reddit.com", "chrome", "", True)


def test_active_keys_follow_enabled_and_assigned_state(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    assert store.active_keys() == set()
    store.update_shortcut(2, "Spotify", "https://open.spotify.com", "edge", "", True)
    store.update_shortcut(6, "Netflix", "https://www.netflix.com", "firefox", "", True)
    assert store.active_keys() == {2, 6}
    store.update_shortcut(2, "", "", "default", "", False)
    store.update_shortcut(6, "Netflix", "https://www.netflix.com", "firefox", "", False)
    assert store.active_keys() == set()
    store.update_shortcut(2, "Spotify", "https://open.spotify.com", "edge", "", True)
    assert store.active_keys() == {2}


def test_validate_shortcut_normalizes_browser_and_custom_path() -> None:
    plain = validate_shortcut(4, "Docs", "example.com", True, "chrome", r"C:\ignored.exe")
    assert plain.browser == "chrome" and plain.browser_path == ""
    unknown = validate_shortcut(4, "Docs", "example.com", True, "netscape", "")
    assert unknown.browser == "default"
    custom = validate_shortcut(4, "Docs", "example.com", True, "custom", r"C:\x\b.exe")
    assert custom.browser == "custom" and custom.browser_path == r"C:\x\b.exe"


def test_build_shortcut_compares_against_snapshot_without_mutating() -> None:
    config = AppConfig.defaults()
    config.shortcuts[4] = validate_shortcut(4, "YouTube", "https://www.youtube.com", True, "default", "")
    config.shortcuts[9] = validate_shortcut(9, "GitHub", "https://github.com", True, "default", "")
    candidate = build_shortcut(config, 4, "YouTube Music", "https://music.youtube.com", "edge", "", True)
    assert candidate.url == "https://music.youtube.com"
    assert config.shortcuts[4].name == "YouTube"
    with pytest.raises(ValidationError):
        build_shortcut(config, 4, "GitHub copy", "https://github.com", "edge", "", True)


def test_save_failure_raises_config_error_and_keeps_previous_state(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    store.update_shortcut(7, "Reddit", "https://www.reddit.com", "default", "", True)
    blocker = tmp_path / "not_a_file"
    blocker.mkdir()
    store.path = blocker
    with pytest.raises(ConfigError, match="could not save"):
        store.update_shortcut(7, "Changed", "https://example.org", "chrome", "", True)
    assert store.get(7).name == "Reddit"
    assert not list(tmp_path.glob("*.tmp"))

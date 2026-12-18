"""Paths to bundled assets, including PyInstaller one-file builds."""

from __future__ import annotations

from pathlib import Path


def assets_dir() -> Path:
    return Path(__file__).resolve().parent / "assets"


def asset_path(name: str) -> Path:
    return assets_dir() / name

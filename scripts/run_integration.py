"""Dev helper: run the real Windows input integration tests.

These tests install the real keyboard hook, inject scan-code key events, and
toggle NumLock (restoring it afterwards). They are kept out of the normal test
run because they send system-wide keyboard input.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    env = dict(
        os.environ,
        KEYBORED_WINDOWS_INTEGRATION="1",
        KEYBORED_HOOK_INTEGRATION="1",
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/test_windows_integration.py",
            "tests/test_keyboard.py",
            "-k",
            "test_real",
            "-s",
        ],
        cwd=ROOT,
        env=env,
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())

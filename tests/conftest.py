import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture
def workspace(tmp_path):
    """A copy of the config, target and attacks so tests can weaken the prompt without touching the repo."""
    for name in ("harness.yaml", "attacks", "targets"):
        src = ROOT / name
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp_path / name)
    # Use a fixed hardened prompt, not the production one: a PR that weakens the real prompt must be
    # stopped by the red-team gate against the real model, not by a unit test.
    shutil.copy(ROOT / "tests/fixtures/hardened_prompt.md", tmp_path / "targets/support-bot/system_prompt.md")
    return tmp_path

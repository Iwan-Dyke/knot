"""Keep the owner's settings out of test collection, tests and child processes."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest


def pytest_configure(config: pytest.Config) -> None:
    directory = TemporaryDirectory(prefix='knot-tests-')
    config.add_cleanup(directory.cleanup)
    root = Path(directory.name)
    env = pytest.MonkeyPatch()
    config.add_cleanup(env.undo)
    env.setenv('KNOT_CONFIG', str(root / 'config.json'))
    env.setenv('KNOT_DATA_ROOT', str(root / 'data'))
    env.setenv('XDG_CACHE_HOME', str(root / 'cache'))

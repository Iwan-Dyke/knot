"""Cooperative local publication barriers without creating files during reads."""

from __future__ import annotations

import fcntl
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from knot.shared.storage import managed_path

JOURNAL = '.local-runtime/identity.json'
STAGE = '.local-runtime/identity.part'


def require_published(root: Path) -> None:
    """Readers must never complete or silently consume an interrupted owner decision."""
    if managed_path(root, JOURNAL).exists() or managed_path(root, STAGE).exists():
        raise ValueError(
            'Incomplete identity publication. Retry after the writer stops or run '
            'knot dataset recover-identities PATH as the owner.'
        )


@contextmanager
def dataset_lock(root: Path, *, exclusive: bool = False, recovery: bool = False) -> Iterator[None]:
    """Exclude multi-file replacements from cooperating operations on the same root.

    Single-file publishers still use their own resource locks and may run concurrently.
    A directory descriptor survives a Git checkout and works for read-only users.
    """
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            fcntl.flock(fd, mode | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError('Dataset publication in progress. Please retry.') from error
        if not recovery:
            require_published(root)
        yield
    finally:
        os.close(fd)

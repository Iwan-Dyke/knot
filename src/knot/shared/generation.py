"""Optimistic read boundary for a local graph, its overlays and permitted evidence."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from pathlib import Path
from typing import Concatenate

from knot.shared.publication import dataset_lock
from knot.shared.storage import checked_child, managed_path


class DatasetChanged(ValueError):
    """The caller must discard the whole result, including any collected evidence."""


def _changed() -> DatasetChanged:
    return DatasetChanged('Dataset changed during the read. Please retry with stable inputs.')


type Version = tuple[int, int, int, int, int] | None


def file_version(path: Path) -> Version:
    """Detect replacement or an intervening edit, without following the final link."""
    try:
        info = path.stat(follow_symlinks=False)
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _controls(root: Path) -> dict[Path, tuple[Version, bytes]]:
    """Only mutable projection inputs. Never enumerate source bodies or note manifests."""
    paths = [
        managed_path(root, relative)
        for relative in (
            'migration/conversion.json',
            'curation/entity-labels.json',
            'curation/evidence-accounts.json',
        )
    ]
    for directory in ('graph', 'reviews/events'):
        paths.extend(managed_path(root, directory).glob('*.trig'))
    paths.extend(managed_path(root, 'reviews/joins').glob('*.json'))
    result = {}
    for path in paths:
        version = file_version(path)
        if version is None:
            continue
        if path.is_symlink():
            raise ValueError('Unsafe dataset path: managed files cannot use symlinks')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError('Unsafe dataset path: expected a regular file')
            os.set_blocking(fd, True)
            result[path] = version, hashlib.file_digest(stream, 'sha256').digest()
    return result


@dataclass
class _Read:
    root: Path
    observed: dict[Path, Version] = field(default_factory=dict)


_active: ContextVar[_Read | None] = ContextVar('knot_read', default=None)


def selected_path(root: str | Path, relative: str) -> Path:
    """Track only files selected by the caller. Their existing hash checks are mandatory."""
    current = _active.get()
    if current is None or current.root != root:
        return managed_path(root, relative)
    path = checked_child(current.root, relative)
    if path not in current.observed:
        current.observed[path] = file_version(path)
    return path


@contextmanager
def read_generation(root: str | Path) -> Iterator[Path]:
    """Join a surrounding read or validate all selected inputs on exit."""
    base = Path(root).resolve()
    active = _active.get()
    if active is not None and active.root == base:
        yield base
        return
    with dataset_lock(base):
        read = _Read(base)
        # The registry is a single atomic commit point. A grant for archive
        # evidence alone must not cause any native revision input to be read.
        registry = managed_path(base, 'notes/registry.json')
        read.observed[registry] = file_version(registry)
        # A file could have appeared just for the replay, leaving identical
        # before/after listings. Include parents even when the first registry
        # or an entire top-level directory only exists during the read.
        read.observed[base] = file_version(base)
        for directory in (
            'graph',
            'notes',
            'reviews',
            'reviews/events',
            'reviews/joins',
            'reviews/identities',
            'curation',
            'migration',
        ):
            path = checked_child(base, directory)
            read.observed[path] = file_version(path)
        try:
            before = _controls(base)
        except FileNotFoundError as error:
            raise _changed() from error
        token = _active.set(read)
        try:
            yield base
        finally:
            _active.reset(token)
            try:
                if before != _controls(base) or any(
                    file_version(path) != version for path, version in read.observed.items()
                ):
                    raise _changed()
            except OSError as error:
                raise _changed() from error


def consistent_read[**P, T](
    operation: Callable[Concatenate[str | Path, P], T],
) -> Callable[Concatenate[str | Path, P], T]:
    """Share a generation across nested calls and verify it after lazy evidence reads."""

    @wraps(operation)
    def checked(root: str | Path, *args: P.args, **kwargs: P.kwargs) -> T:
        with read_generation(root) as base:
            return operation(base, *args, **kwargs)

    return checked

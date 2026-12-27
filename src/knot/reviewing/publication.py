"""Publish an imported identity with a durable undo record and one event commit point."""

from __future__ import annotations

import base64
import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal
from uuid import UUID

from knot.shared.publication import JOURNAL, STAGE, dataset_lock
from knot.shared.storage import digest, managed_path, unique_fields

_OUTPUTS = {'graph/knowledge.trig', 'migration/conversion.json', 'migration/REPORT.md'}
_CATALOGUES = {'curation/entities.json', 'migration/entities.json'}
type Outcome = Literal['clean', 'committed', 'rolled-back']


def _sync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write(root: Path, path: Path, content: bytes, *, create: bool = False) -> None:
    """Stage outside the authoritative tree. Never overwrite a published event."""
    # The exclusive dataset lock gives this transaction one reserved slot.
    # A crash can leave it empty, partial, or linked to the journal/event.
    temporary = managed_path(root, STAGE)
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        if create:
            os.link(temporary, path)
        else:
            os.replace(temporary, path)
        _sync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)
    _sync_directory(temporary.parent)


def _clear(path: Path) -> None:
    path.unlink()
    _sync_directory(path.parent)


def _event(root: Path, key: str) -> Path:
    if not isinstance(key, str) or str(UUID(key)) != key:
        raise ValueError('Invalid identity event key')
    return managed_path(root, f'reviews/identities/viewer-{key}.json')


def _valid_names(names: set[str]) -> bool:
    return len(names) == 4 and _OUTPUTS <= names and len(names & _CATALOGUES) == 1


def _decode(root: Path, raw: bytes) -> tuple[Path, str, dict[Path, tuple[bytes, str]]]:
    """The journal may only restore the four known files, never arbitrary paths."""
    try:
        checksum, data = raw.split(b'\n', 1)
        if digest(data).encode() != checksum:
            raise ValueError
        journal = json.loads(data, object_pairs_hook=unique_fields)
        files = journal['files']
        event_hash = journal['event_hash']
        if (
            journal['version'] != 1
            or not isinstance(files, dict)
            or not _valid_names(set(files))
            or not re.fullmatch('[0-9a-f]{64}', event_hash)
        ):
            raise ValueError
        changes = {}
        for name, item in files.items():
            if not re.fullmatch('[0-9a-f]{64}', item['after']):
                raise ValueError
            changes[managed_path(root, name)] = (
                base64.b64decode(item['before'], validate=True),
                item['after'],
            )
        return _event(root, journal['key']), event_hash, changes
    except (KeyError, ValueError, TypeError, AttributeError) as error:
        raise ValueError(
            'Invalid identity recovery journal. Preserve it and inspect the backup.'
        ) from error


def _recover(root: Path) -> Outcome:
    journal = managed_path(root, JOURNAL)
    stage = managed_path(root, STAGE)
    if not journal.exists():
        if stage.exists():
            if not all(managed_path(root, name).is_file() for name in _OUTPUTS) or not any(
                managed_path(root, name).is_file() for name in _CATALOGUES
            ):
                raise ValueError(
                    'Missing identity import. Preserve staging and inspect the dataset.'
                )
            _clear(stage)
        return 'clean'
    event, event_hash, changes = _decode(root, journal.read_bytes())
    committed = event.exists()
    if committed and digest(event.read_bytes()) != event_hash:
        raise ValueError('The identity event changed. Manual reconciliation is required.')
    # Preflight the complete set before undoing anything. Rechecking each
    # destination also makes a second crash during rollback safe to retry.
    undo = []
    for path, (before, after) in changes.items():
        current = path.read_bytes()
        if not committed and current == before:
            continue
        if digest(current) != after:
            raise ValueError('An identity output changed. Manual reconciliation is required.')
        if not committed:
            undo.append((path, before, after))
    if stage.exists():
        _clear(stage)
    for path, before, after in reversed(undo):
        if event.exists() or digest(path.read_bytes()) != after:
            raise ValueError(
                'The import changed during recovery. Inspect the interrupted decision.'
            )
        _write(root, path, before)
    if committed:
        _sync_directory(event.parent)
    _clear(journal)
    return 'committed' if committed else 'rolled-back'


def recover_identity(root: Path) -> Outcome:
    """Owner-only recovery. A missing event can only result in rollback."""
    root = root.resolve(strict=True)
    with dataset_lock(root, exclusive=True, recovery=True):
        return _recover(root)


def publish_identity(
    root: Path,
    changes: dict[Path, bytes],
    key: str,
    event: bytes,
    check_current: Callable[[], None],
) -> None:
    """Called with the exclusive dataset and review locks held."""
    journal = managed_path(root, JOURNAL)
    record = _event(root, key)
    if (
        record.exists()
        or journal.exists()
        or not _valid_names({p.relative_to(root).as_posix() for p in changes})
    ):
        raise ValueError('Unexpected identity publication state')
    before = {path: path.read_bytes() for path in changes}
    data = json.dumps(
        {
            'version': 1,
            'key': key,
            'event_hash': digest(event),
            'files': {
                path.relative_to(root).as_posix(): {
                    'before': base64.b64encode(before[path]).decode('ascii'),
                    'after': digest(content),
                }
                for path, content in changes.items()
            },
        },
        separators=(',', ':'),
    ).encode()
    journal.parent.mkdir(mode=0o700, exist_ok=True)
    record.parent.mkdir(parents=True, exist_ok=True)
    _sync_directory(record.parent.parent)
    _sync_directory(root)
    check_current()
    _write(root, journal, digest(data).encode() + b'\n' + data, create=True)
    try:
        for path, content in changes.items():
            if path.read_bytes() != before[path]:
                raise ValueError('The import changed during publication. Refresh and review again.')
            if content != before[path]:
                _write(root, path, content)
        if any(path.read_bytes() != content for path, content in changes.items()):
            raise ValueError('The import changed during publication. Refresh and review again.')
        _write(root, record, event, create=True)
    except (OSError, ValueError):
        _recover(root)
        raise
    _clear(journal)

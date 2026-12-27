"""Dataset-owned map label choices, separate from notes, claims and review decisions."""

from __future__ import annotations

import fcntl
import json
from collections.abc import Collection
from pathlib import Path
from typing import TypedDict

from knot.shared.publication import dataset_lock
from knot.shared.storage import atomic_json, managed_path

PATH = 'organisation/graph-priorities.json'
LEVELS = ('normal', 'important', 'landmark')


class GraphPriorities(TypedDict):
    automatic: bool
    records: dict[str, str]


class PriorityConflict(ValueError):
    """Two owner sessions changed the same choice."""


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(f'Duplicate key in {PATH}')
    return result


def _read(root: Path) -> GraphPriorities:
    path = managed_path(root, PATH)
    if not path.exists():
        return {'automatic': False, 'records': {}}
    try:
        data = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f'Invalid JSON in {PATH}') from error
    if (
        not isinstance(data, dict)
        or set(data) != {'schema_version', 'automatic', 'records'}
        or type(data['schema_version']) is not int
        or data['schema_version'] != 1
        or not isinstance(data['automatic'], bool)
        or not isinstance(data['records'], dict)
        or any(not key.strip() or value not in LEVELS for key, value in data['records'].items())
    ):
        raise ValueError(f'Invalid graph priorities in {PATH}')
    return {'automatic': data['automatic'], 'records': data['records']}


def graph_priorities(
    root: Path, notes: Collection[str], entities: Collection[str]
) -> GraphPriorities:
    """Keep stale choices on disk without disclosing absent records in an export."""
    settings = _read(root)
    settings['records'] = {
        key: level for key, level in settings['records'].items() if key in notes or key in entities
    }
    return settings


def save_priority(
    root: Path,
    *,
    record: str | None,
    value: str | bool,
    expected: str | bool,
) -> None:
    """Compare one choice under the writer lock, allowing retries and unrelated edits."""
    if record is None:
        if not isinstance(value, bool) or not isinstance(expected, bool):
            raise ValueError('Choose whether to show cluster guides')
    elif (
        not isinstance(record, str)
        or not record.strip()
        or value not in (*LEVELS, 'default')
        or expected not in (*LEVELS, 'default')
    ):
        raise ValueError('Choose a valid map priority')
    path = managed_path(root, '.local-runtime/graph-priorities.lock')
    path.parent.mkdir(parents=True, exist_ok=True)
    with dataset_lock(root), path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        settings = _read(root)
        records = settings['records']
        previous = settings['automatic'] if record is None else records.get(record, 'default')
        if previous == value:
            return
        if previous != expected:
            raise PriorityConflict('This map setting changed. Refresh before saving again.')
        if isinstance(value, bool):
            settings['automatic'] = value
        elif value == 'default':
            records.pop(record)
        else:
            records[record] = value
        atomic_json(managed_path(root, PATH), {'schema_version': 1, **settings})

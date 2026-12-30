"""Shared dataset path checks, byte hashing and atomic JSON publication."""

from __future__ import annotations

import hashlib
import json
import tempfile
from functools import partial
from pathlib import Path


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """JSON object hook for decisions and immutable state. Never pick a last writer."""
    return _unique_fields(pairs, duplicate='Duplicate JSON field')


def _unique_fields(pairs: list[tuple[str, object]], *, duplicate: str) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError(duplicate)
    return fields


def read_settings(root: Path, relative: str, *, default: object) -> object:
    """Load optional UTF-8 settings with duplicate-key checks at every depth."""
    path = managed_path(root, relative)
    if not path.exists():
        return default
    unique = partial(_unique_fields, duplicate=f'Duplicate key in {relative}')
    try:
        return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f'Invalid JSON in {relative}') from error


def managed_path(root: str | Path, relative: str | Path) -> Path:
    """Resolve the chosen root, but never follow redirects inside a dataset."""
    return checked_child(Path(root).resolve(), relative)


def checked_child(root: Path, relative: str | Path) -> Path:
    """The root is already canonical. Always recheck the complete descendant path."""
    relative = Path(relative)
    path = root / relative
    try:
        if relative.is_absolute() or '..' in relative.parts or path.resolve() != path:
            raise ValueError('Unsafe dataset path: managed files cannot use symlinks or traversal')
    except (OSError, RuntimeError) as error:
        raise ValueError('Unsafe dataset path') from error
    return path


DATASET_DIRECTORIES = (
    'graph',
    'notes',
    'sources',
    'reviews',
    'organisation',
    'curation',
    'migration',
)


def validate_dataset_paths(root: str | Path) -> Path:
    """Check admission/refresh metadata without reading file contents or Git internals."""
    root = Path(root).resolve()
    for name in ('drafts', 'views'):
        managed_path(root, name)
    for name in ('knot.json', '.gitignore', '.gitattributes', *DATASET_DIRECTORIES):
        path = managed_path(root, name)
        if path.is_dir():
            for child in path.rglob('*'):
                managed_path(root, child.relative_to(root))
    return root


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        json.dump(value, file, indent=2, ensure_ascii=False)
        file.write('\n')
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)

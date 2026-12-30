"""Verify immutable note manifests, bodies and their membership in a committed history."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict, cast, overload

from knot.evidence.note_schema import (
    decode_manifest,
    encode_manifest,
    revision_hash,
    validate_navigation,
    validate_note_id,
)
from knot.shared.generation import selected_path
from knot.shared.storage import digest, managed_path, unique_fields


class Registry(TypedDict):
    schema_version: int
    notes: dict[str, str]
    # Version one records only the head of each committed chain.
    history: NotRequired[dict[str, list[str]]]


class NoteRevision[Body](TypedDict):
    """Verified fields common to all manifest versions after loading."""

    schema_version: int
    note: str
    parent: str | None
    revision: str
    created_at: str
    modified_at: str
    title: str | None
    author: str | None
    agent: str | None
    reason: str | None
    format: str
    kind: str | None
    entities: list[str]
    body_sha256: str
    body_path: str
    body: Body
    derivation: NotRequired[dict[str, Any] | None]
    navigation: NotRequired[dict[str, Any]]


type Note = NoteRevision[str]


def matches_manifest(saved: NoteRevision[None]) -> bool:
    """Revalidate an in-memory projection against the immutable on-disk encoding."""
    manifest = {key: value for key, value in saved.items() if key not in ('revision', 'body')}
    if saved['schema_version'] == 1:
        # These defaults appear only in the verified view of version one.
        if manifest.pop('kind') is not None or manifest.pop('entities') != []:
            return False
    return saved['body'] is None and digest(encode_manifest(manifest)) == revision_hash(
        saved['revision']
    )


def read_registry(root: str | Path) -> Registry:
    path = managed_path(root, 'notes/registry.json')
    if not path.exists():
        if any(managed_path(root, 'notes/revisions').glob('*.json')):
            raise ValueError('Note registry missing; restore it before writing')
        return {'schema_version': 2, 'notes': {}, 'history': {}}
    value = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
    if (
        not isinstance(value, dict)
        or set(value)
        != (
            {'schema_version', 'notes', 'history'}
            if value.get('schema_version') == 2
            else {'schema_version', 'notes'}
        )
        or type(value['schema_version']) is not int
        or value['schema_version'] not in (1, 2)
        or not isinstance(value['notes'], dict)
    ):
        raise ValueError('Invalid note registry')
    for note, head in value['notes'].items():
        validate_note_id(note)
        revision_hash(head)
    if value['schema_version'] == 2:
        history = value['history']
        if not isinstance(history, dict) or set(history) != set(value['notes']):
            raise ValueError('Invalid note registry history')
        seen = set()
        for note, revisions in history.items():
            if (
                not isinstance(revisions, list)
                or not revisions
                or revisions[-1] != value['notes'][note]
            ):
                raise ValueError('Invalid note registry history')
            for revision in revisions:
                revision_hash(revision)
                if revision in seen:
                    raise ValueError('Duplicate committed note revision')
                seen.add(revision)
    return cast(Registry, value)


def verified_bytes(root: str | Path, relative: str, sha256: str) -> bytes:
    try:
        content = selected_path(root, relative).read_bytes()
    except FileNotFoundError as error:
        raise ValueError(f'Note evidence missing: {relative}') from error
    if digest(content) != sha256:
        raise ValueError(f'Note evidence hash mismatch: {relative}')
    return content


@overload
def read_revision(
    root: str | Path, note: str, revision: str, *, verify_body: Literal[True] = True
) -> Note: ...


@overload
def read_revision(
    root: str | Path, note: str, revision: str, *, verify_body: Literal[False]
) -> NoteRevision[None]: ...


def read_revision(
    root: str | Path, note: str, revision: str, *, verify_body: bool = True
) -> NoteRevision[Any]:
    """Verify a named manifest. Callers must establish registry membership separately."""
    key = revision_hash(revision)
    raw = verified_bytes(root, f'notes/revisions/{key}.json', key)
    value = decode_manifest(raw, note)
    body = (
        verified_bytes(root, value['body_path'], value['body_sha256']).decode('utf-8')
        if verify_body
        else None
    )
    if value['schema_version'] == 4:
        validate_navigation(value['navigation'], body)
    saved = {
        **value,
        'entities': value.get('entities', []),
        'kind': value.get('kind'),
        'revision': revision,
        'body': body,
    }
    return cast(NoteRevision[Any], saved)


@overload
def read_history(
    root: str | Path, note: str, registry: Registry, *, verify_body: Literal[True] = True
) -> list[Note]: ...


@overload
def read_history(
    root: str | Path, note: str, registry: Registry, *, verify_body: Literal[False]
) -> list[NoteRevision[None]]: ...


def read_history(
    root: str | Path, note: str, registry: Registry, *, verify_body: bool = True
) -> list[NoteRevision[Any]]:
    """Verify a complete chain against one caller-selected registry generation."""
    validate_note_id(note)
    head = registry['notes'].get(note)
    if head is None:
        raise ValueError(f'Unknown note: {note}')
    revisions: list[NoteRevision[Any]] = []
    seen: set[str] = set()
    while head is not None:
        if head in seen:
            raise ValueError('Cyclic note revision history')
        seen.add(head)
        revision = read_revision(root, note, head, verify_body=verify_body)
        if revisions and revision['created_at'] != revisions[0]['created_at']:
            raise ValueError('Note creation time changed across revisions')
        revisions.append(revision)
        head = revision['parent']
    result = list(reversed(revisions))
    if (
        registry['schema_version'] == 2
        and [r['revision'] for r in result] != registry['history'][note]
    ):
        raise ValueError('Committed note history does not match its ancestry')
    return result


def verify_note_lineage(base: Path, candidate: Path) -> list[NoteRevision[None]]:
    """Check ancestry and return every newly reachable revision for body verification."""
    appended: list[NoteRevision[None]] = []
    old, new = read_registry(base), read_registry(candidate)
    if old['notes'].keys() - new['notes'].keys():
        raise ValueError('Cannot delete a committed note history')
    old_index, new_index = old.get('history', {}), new.get('history', {})
    for note, head in new['notes'].items():
        previous = old['notes'].get(note)
        if previous == head and old_index.get(note) == new_index.get(note):
            continue
        chain = read_history(candidate, note, new, verify_body=False)
        for revision in reversed(chain):
            if revision['revision'] == previous:
                break
            appended.append(revision)
        else:
            if previous is not None:
                raise ValueError('Cannot rewind a note history')
    return appended


def list_notes(root: str | Path) -> list[Note]:
    """Read current notes in ID order, verifying their complete committed histories."""
    root = Path(root).resolve()
    registry = read_registry(root)
    return [read_history(root, note, registry)[-1] for note in sorted(registry['notes'])]


def note_history(root: str | Path, note: str) -> list[Note]:
    """Read committed versions oldest first, verifying manifests and source bytes."""
    root = Path(root).resolve()
    return read_history(root, note, read_registry(root))


def read_note(root: str | Path, note: str, *, revision: str | None = None) -> Note:
    """Read the current version or an explicit version in its committed ancestry."""
    history = note_history(root, note)
    if revision is None:
        return history[-1]
    revision_hash(revision)
    for saved in history:
        if saved['revision'] == revision:
            return saved
    raise ValueError("Revision is not in this note's committed history")

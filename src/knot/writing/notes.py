"""Publish native notes with immutable revisions and one atomic registry update."""

from __future__ import annotations

import fcntl
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NewType, cast
from uuid import uuid4

from pyoxigraph import Store

from knot.evidence.note_schema import FIELDS as FIELDS
from knot.evidence.note_schema import HASH as HASH
from knot.evidence.note_schema import NOTE as NOTE
from knot.evidence.note_schema import REVISION as REVISION
from knot.evidence.note_schema import (
    encode_manifest,
    revision_hash,
    validate_curated_metadata,
    validate_kind,
    validate_metadata,
    validate_note_id,
)
from knot.evidence.revisions import Note as Note
from knot.evidence.revisions import NoteRevision as NoteRevision
from knot.evidence.revisions import (
    Registry,
    read_history,
    read_registry,
    read_revision,
    verified_bytes,
)
from knot.evidence.revisions import list_notes as list_notes
from knot.evidence.revisions import matches_manifest as matches_manifest
from knot.evidence.revisions import note_history as note_history
from knot.evidence.revisions import read_note as read_note
from knot.evidence.revisions import verify_note_lineage as verify_note_lineage
from knot.graph.note_entities import canonical_entities
from knot.graph.note_projection import CURRENT as CURRENT
from knot.graph.note_projection import HISTORY as HISTORY
from knot.graph.note_projection import project_notes
from knot.graph.rdf import write_bytes
from knot.shared.generation import file_version
from knot.shared.publication import dataset_lock
from knot.shared.storage import atomic_json, digest, managed_path
from knot.writing.navigation import validate_selection

type _Entities = list[str] | tuple[str, ...] | set[str] | frozenset[str]
_Keep = NewType('_Keep', object)

KEEP = _Keep(object())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def _body(value: str | bytes) -> bytes:
    if isinstance(value, str):
        value = value.encode('utf-8')
    if not isinstance(value, bytes):
        raise ValueError('A note body must be UTF-8 text or bytes')
    value.decode('utf-8')
    return value


@contextmanager
def _writer(root: Path, *, review_safe: bool = False) -> Iterator[None]:
    if not review_safe:
        managed_path(root, 'notes').mkdir(parents=True, exist_ok=True)
    with dataset_lock(root), ExitStack() as stack:
        if review_safe:
            from knot.graph.assertions import GraphInputs

            # Hold the review lock across replay and note publication. This
            # excludes cooperating review writers while the shared dataset lock
            # excludes refresh and identity transactions. Concurrent readers
            # still detect note changes through their own generation checks.
            managed_path(root, 'reviews').mkdir(parents=True, exist_ok=True)
            review_lock = stack.enter_context(managed_path(root, 'reviews/.lock').open('a'))
            fcntl.flock(review_lock, fcntl.LOCK_SH)
            GraphInputs.resolve(root / 'graph').load(history=True)
        managed_path(root, 'notes').mkdir(parents=True, exist_ok=True)
        with managed_path(root, 'notes/.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield


def _preserve(root: Path, relative: str, content: bytes) -> None:
    path = managed_path(root, relative)
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f'Existing note evidence hash mismatch: {relative}')
    else:
        write_bytes(path, content)
    verified_bytes(root, relative, digest(content))


def _commit(
    root: Path,
    registry: Registry,
    note: str,
    content: bytes,
    metadata: dict[str, Any],
    previous: Note | None,
    *,
    agent: str | None,
    reason: str | None,
) -> Note:
    registry = _indexed_registry(root, registry)
    now = _now()
    sha256 = digest(content)
    manifest: dict[str, Any] = {
        'schema_version': 4 if 'navigation' in metadata else 3 if metadata.get('derivation') else 2,
        'note': note,
        'parent': previous['revision'] if previous else None,
        'created_at': previous['created_at'] if previous else now,
        'modified_at': now,
        'body_sha256': sha256,
        'body_path': f'sources/revisions/{sha256}/note.txt',
        **metadata,
        'agent': agent,
        'reason': reason,
    }
    raw = encode_manifest(manifest)
    revision = REVISION + digest(raw)
    _preserve(root, manifest['body_path'], content)
    _preserve(root, f'notes/revisions/{digest(raw)}.json', raw)
    saved = read_revision(root, note, revision)
    registry['notes'][note] = revision
    registry['history'].setdefault(note, []).append(revision)
    # The single atomic head update is the publication point. Unreferenced blobs
    # from interrupted saves are not committed history and may be reused on retry.
    atomic_json(managed_path(root, 'notes/registry.json'), registry)
    return saved


def _indexed_registry(root: Path, registry: Registry) -> Registry:
    if registry['schema_version'] == 2:
        return registry
    return {
        'schema_version': 2,
        'notes': dict(registry['notes']),
        'history': {
            note: [r['revision'] for r in read_history(root, note, registry)]
            for note in registry['notes']
        },
    }


def index_note_revisions(root: str | Path) -> dict[str, int]:
    """Owner-only upgrade of the publication index; never changes source evidence.

    Scoped readers need committed membership without visiting denied descendants.
    Legacy registries are verified and upgraded explicitly, or on the next commit.
    """
    root = Path(root).resolve()
    with _writer(root):
        registry = read_registry(root)
        indexed = _indexed_registry(root, registry)
        if registry['schema_version'] != 2:
            atomic_json(managed_path(root, 'notes/registry.json'), indexed)
        return {
            'notes': len(indexed['notes']),
            'revisions': sum(map(len, indexed['history'].values())),
        }


class NoteExists(ValueError):
    """A caller-supplied note identifier has already been committed."""


class StaleRevision(ValueError):
    """The current head no longer matches the writer's expected revision."""


def registry_token(root: str | Path) -> str:
    """An optimistic token for a decision based on several native note heads."""
    return digest(encode_manifest(read_registry(root)))


def _check_registry(registry: Registry, expected: str | None) -> None:
    if expected is not None and digest(encode_manifest(registry)) != expected:
        raise StaleRevision('Note registry changed; reload before saving')


def create_note(
    root: str | Path,
    body: str | bytes = '',
    *,
    format: str = 'markdown',
    title: str | None = None,
    author: str | None = None,
    agent: str | None = None,
    reason: str | None = None,
    entities: _Entities = (),
    kind: str | None = None,
    derivation: dict[str, Any] | None = None,
    navigation: dict[str, Any] | None = None,
    note_id: str | None = None,
    review_safe: bool = False,
    expected_registry: str | None = None,
) -> Note:
    """Create an independent note and its first immutable revision."""
    content = _body(body)
    if navigation is not None:
        # Keep invalid input out of the writer. A concurrent note may still
        # publish a declaration before we acquire the lock.
        registry_version = file_version(managed_path(root, 'notes/registry.json'))
        validate_selection(root, navigation, content.decode('utf-8'))
    if note_id is not None:
        validate_note_id(note_id)
    validate_metadata(format, title, author, agent, reason)
    validate_kind(kind)
    entities = canonical_entities(root, entities)
    validate_curated_metadata(derivation, title, author, agent)
    if derivation is not None:
        from knot.curating.provenance import validate_sources

        validate_sources(root, derivation['sources'])
    root = Path(root).resolve()
    with _writer(root, review_safe=review_safe):
        registry = read_registry(root)
        _check_registry(registry, expected_registry)
        if navigation is not None and registry_version != file_version(
            managed_path(root, 'notes/registry.json')
        ):
            validate_selection(root, navigation, content.decode('utf-8'))
        note = note_id or NOTE + str(uuid4())
        if note in registry['notes']:
            raise NoteExists('Note identifier already exists')
        if not managed_path(root, 'notes/registry.json').exists():
            atomic_json(managed_path(root, 'notes/registry.json'), registry)
        return _commit(
            root,
            registry,
            note,
            content,
            {
                'format': format,
                'title': title,
                'author': author,
                'entities': entities,
                'kind': kind,
                **({'derivation': derivation} if derivation is not None else {}),
                **(
                    {'navigation': navigation, 'derivation': derivation}
                    if navigation is not None
                    else {}
                ),
            },
            None,
            agent=agent,
            reason=reason,
        )


def _edit[T](value: T | _Keep, previous: T) -> T:
    """Only omission retains the old value. None explicitly clears it."""
    return previous if value is KEEP else cast(T, value)


def save_note(
    root: str | Path,
    note: str,
    body: str | bytes,
    *,
    expected: str,
    format: str | _Keep = KEEP,
    title: str | None | _Keep = KEEP,
    author: str | None | _Keep = KEEP,
    agent: str | None = None,
    reason: str | None = None,
    entities: _Entities | _Keep = KEEP,
    kind: str | None | _Keep = KEEP,
    derivation: dict[str, Any] | None | _Keep = KEEP,
    navigation: dict[str, Any] | None | _Keep = KEEP,
    review_safe: bool = False,
    expected_registry: str | None = None,
) -> Note:
    """Save against an expected head; omitted state is preserved, None clears it.

    Agent/reason describe an actual commit. They do not create an audit-only
    revision when the body, format, title and author are unchanged.
    """
    content = _body(body)
    validate_note_id(note)
    revision_hash(expected)
    root = Path(root).resolve()
    with _writer(root, review_safe=review_safe):
        registry = read_registry(root)
        _check_registry(registry, expected_registry)
        previous = read_history(root, note, registry)[-1]
        if previous['revision'] != expected:
            raise StaleRevision('Note head changed; reload before saving')
        metadata: dict[str, Any] = {
            'format': _edit(format, previous['format']),
            'title': _edit(title, previous['title']),
            'author': _edit(author, previous['author']),
        }
        validate_metadata(**metadata, agent=agent, reason=reason)
        selected_kind = _edit(kind, previous['kind'])
        validate_kind(selected_kind)
        metadata.update(
            entities=previous['entities']
            if entities is KEEP
            else canonical_entities(root, entities),
            kind=selected_kind,
        )
        selected_navigation = _edit(navigation, previous.get('navigation'))
        if selected_navigation is not None:
            validate_selection(
                root,
                selected_navigation,
                content.decode('utf-8'),
                previous=previous.get('navigation'),
            )
            metadata['navigation'] = selected_navigation
            metadata['derivation'] = previous.get('derivation')
        selected_derivation = _edit(derivation, previous.get('derivation'))
        if selected_derivation is not None and previous.get('derivation') is None:
            raise ValueError('Create a separate curated note; preserve the original source')
        if selected_derivation is None and previous.get('derivation') is not None:
            raise ValueError('A curated note must retain its derivation')
        if selected_derivation is not None:
            from knot.curating.provenance import validate_sources

            # An omitted saving agent retains the prior attribution for a no-op;
            # a real curated edit must name the agent responsible for that edit.
            validate_curated_metadata(
                selected_derivation,
                metadata['title'],
                metadata['author'],
                agent or previous['agent'],
            )
            validate_sources(root, selected_derivation['sources'])
            metadata['derivation'] = selected_derivation
        if previous['body_sha256'] == digest(content) and all(
            previous.get(k) == v for k, v in metadata.items()
        ):
            return previous
        if selected_derivation is not None and not agent:
            raise ValueError('A curated edit requires the actual saving agent')
        return _commit(
            root, registry, note, content, metadata, previous, agent=agent, reason=reason
        )


def build_note_projection(root: str | Path, store: Store) -> bytes:
    """Rebuild verified current navigation and declared history in one dataset.

    The registry is read once. Immutable ancestors stay consistent even if a save
    publishes a new head while this snapshot is being projected. No index is kept.
    """
    return project_notes(root, store)

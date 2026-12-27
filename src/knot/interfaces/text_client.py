"""Versioned owner-local Library access for trusted text editors. No server or MCP grant."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from knot.presentation import library_snapshot
from knot.presentation.library_snapshot import Snapshot, build_snapshot, input_signature
from knot.shared.datasets import resolve_data_root
from knot.shared.storage import DATASET_DIRECTORIES
from knot.shared.vocabulary import local_name as local_name
from knot.writing.datasets import is_dataset
from knot.writing.notes import Note, NoteExists, create_note, read_note, save_note

CONTRACT = 'knot.text/1'
ENGINE_DIRECTORY = Path(library_snapshot.__file__).resolve().parent
WATCH = (*DATASET_DIRECTORIES, 'notes/revisions', 'sources/revisions', 'reviews/events')


class Changed(ValueError):
    """Discard this read and verify again against the new inputs."""


class Incompatible(ValueError):
    """This Library schema cannot implement the requested contract."""


class IdentityTaken(ValueError):
    """The requested identifier belongs to a different write."""


class DerivedNote(ValueError):
    """Use source-backed curation for this note."""


class Conflict(ValueError):
    """An editor must compare its draft with the actual saved head."""

    def __init__(self, latest: Note) -> None:
        super().__init__('Note head changed')
        self.current = {key: latest[key] for key in ('body', 'revision', 'format', 'title')}


def _check(root: Path) -> None:
    if not root.is_absolute() or root != resolve_data_root(root) or not is_dataset(root):
        raise ValueError('Missing or redirected dataset')


def snapshot(root: Path, since: str | None = None) -> tuple[str | None, Snapshot] | None:
    """Return a stable text Library, or None for an unchanged covered signature."""
    _check(root)
    before = input_signature(root)
    if before == since:
        return None
    model = build_snapshot(root, render_html=False)
    if input_signature(root) != before:
        raise Changed
    manifest = model['manifest']
    if manifest['schema_version'] != 1:
        raise Incompatible
    return (before if manifest['fingerprint_covers_sources'] else None, model)


def passage(pin: dict[str, Any]) -> tuple[str, int, str] | None:
    """Use the same located passage identity as Questions, never an inferred match."""
    offset = (pin.get('locator') or {}).get('characterOffset')
    if offset is None:
        offset = pin.get('character_offset')
    if offset is None:
        return None
    if not str(offset).isascii() or not str(offset).isdecimal():
        raise ValueError('Invalid passage offset')
    return pin['revision'], int(offset), pin['quote']


def question_input(model: Snapshot) -> dict[str, Any]:
    """Only cited heads and the terms needed by Questions, in the original evidence order."""
    claims, sources, notes, terms = {}, {}, {}, {}
    for key, claim in model['claims'].items():
        row = claims[key] = {
            name: claim[name]
            for name in ('id', 'lifecycle', 'subject', 'predicate', 'object', 'status', 'origin')
        }
        row['evidence'] = []
        for pin in claim['evidence']:
            revision = pin['revision']
            evidence = {'revision': revision, 'quote': pin['quote']}
            if location := passage(pin):
                evidence['character_offset'] = location[1]
            row['evidence'].append(evidence)
            note = model['sources'][revision].get('note')
            sources[revision] = {'note': note}
            if note in model['notes']:
                notes[note] = {'revision': model['notes'][note]['revision']}
        for term in (claim['subject'], claim['object']):
            if not term.get('literal') and term['id'] in model['entities']:
                item = model['entities'][term['id']]
                terms[term['id']] = {
                    'title': item['title'],
                    'aliases': item.get('aliases', []),
                    'types': item.get('types', []),
                }
    return dict(
        claims=claims,
        sources=sources,
        notes=notes,
        terms=terms,
        query_types=model.get('query_types', {}),
    )


def create(
    root: Path,
    body: str,
    *,
    note: str,
    title: str | None,
    format: str,
    agent: str,
    reason: str | None = None,
) -> str:
    """Return the revision. Only an identical original write may be retried."""
    _check(root)
    if not isinstance(body, str) or not note or not agent:
        raise ValueError('Missing editor input')
    try:
        saved = create_note(
            root, body, note_id=note, title=title, format=format, agent=agent, reason=reason
        )
    except NoteExists:
        saved = read_note(root, note)
        if (
            saved['parent'] is not None
            or saved.get('derivation')
            or saved['body'] != body
            or saved['format'] != format
            or saved['title'] != title
            or saved['agent'] != agent
            or saved['reason'] != reason
            or saved['kind'] is not None
            or saved.get('navigation')
            or saved['entities']
            or saved['author'] is not None
        ):
            raise IdentityTaken from None
    return saved['revision']


def save(
    root: Path, note: str, body: str, *, expected: str, agent: str, reason: str | None = None
) -> str:
    """Edit only ordinary notes. Native locking and head validation remain authoritative."""
    _check(root)
    if not isinstance(body, str) or not expected or not agent:
        raise ValueError('Missing editor input')
    if read_note(root, note).get('derivation') is not None:
        raise DerivedNote
    try:
        return save_note(root, note, body, expected=expected, agent=agent, reason=reason)[
            'revision'
        ]
    except ValueError:
        latest = read_note(root, note)
        if latest['revision'] != expected:
            raise Conflict(latest) from None
        raise

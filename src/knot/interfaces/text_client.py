"""Versioned owner-local Library access for trusted text editors. No server or MCP grant."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypedDict

from knot.curating.provenance import source_pin as verified_pin
from knot.evidence.pins import SourcePin
from knot.presentation import library_snapshot
from knot.presentation.library_query import Table, preview
from knot.presentation.library_snapshot import Snapshot, build_snapshot, input_signature
from knot.shared.datasets import resolve_data_root
from knot.shared.generation import DatasetChanged, read_generation
from knot.shared.storage import DATASET_DIRECTORIES, digest
from knot.shared.vocabulary import local_name as local_name
from knot.writing.datasets import is_dataset
from knot.writing.notes import Note, NoteExists, StaleRevision, create_note, read_note, save_note

CONTRACT = 'knot.text/1'
REVIEW_SAFE_WRITES = True
ENGINE_DIRECTORY = Path(library_snapshot.__file__).resolve().parent
WATCH = (
    *DATASET_DIRECTORIES,
    'notes/revisions',
    'sources/revisions',
    'reviews/events',
    'reviews/joins',
    'reviews/identities',
)


class Questions(TypedDict):
    claims: dict[str, dict[str, Any]]
    sources: dict[str, dict[str, str | None]]
    notes: dict[str, dict[str, str]]
    terms: dict[str, dict[str, Any]]
    query_types: dict[str, list[str]]


class Passage(TypedDict):
    id: str
    revision: str
    sha256: str
    text_sha256: str
    quote: str
    text: str
    character_offset: int | None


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
    if (
        not isinstance(root, Path)
        or not root.is_absolute()
        or root != resolve_data_root(root)
        or not is_dataset(root)
    ):
        raise ValueError('Missing or redirected dataset')


@contextmanager
def _reading(root: Path) -> Iterator[None]:
    _check(root)
    try:
        with read_generation(root):
            yield
    except DatasetChanged as error:
        raise Changed(str(error)) from error


def snapshot(root: Path, since: str | None = None) -> tuple[str | None, Snapshot] | None:
    """Return a stable text Library, or None for an unchanged covered signature."""
    with _reading(root):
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


def select(root: Path, query: str, *, expected: str | None = None) -> Table:
    """Run a bounded local SELECT, optionally pinned to a displayed signature."""
    if not isinstance(query, str):
        raise ValueError('Expected SELECT text')
    with _reading(root):
        before = input_signature(root)
        if expected is not None and before != expected:
            raise Changed
        result = preview(root, query)
        if input_signature(root) != before:
            raise Changed
        return result


def source_pin(root: Path, revision: str, quote: str, character_offset: int) -> SourcePin:
    """Resolve a fresh citation with the same original and derivation checks as curation."""
    with _reading(root):
        return verified_pin(root, revision, quote, character_offset)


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


def evidence(model: Snapshot, claim: str, index: int) -> Passage:
    """Resolve a displayed pin only from this snapshot, including historical bodies."""
    if type(index) is not int or index < 0:
        raise ValueError('Invalid evidence index')
    try:
        row = model['claims'].get(claim)
        if row is None:
            row = model['historical_claims'][claim]
        pin = row['evidence'][index]
        source = model['sources'][pin['revision']]
        text = model['bodies'][source['body']]['text']
        quote = pin['quote']
        location = passage(pin)
        offset = location[1] if location else None
        # Imported text can be decoded without its original UTF-8 byte order mark.
        valid_hash = digest(text.encode()) == pin['text_sha256']
        if not valid_hash and source['verification'] != 'NativeNote':
            valid_hash = digest(text.encode('utf-8-sig')) == pin['text_sha256']
        if (
            not quote
            or quote not in text
            or (offset is not None and text[offset : offset + len(quote)] != quote)
            or not valid_hash
            or source['sha256'] != pin['sha256']
            or source['text_sha256'] != pin['text_sha256']
        ):
            raise ValueError('Changed passage')
        return {
            'id': pin['id'],
            'revision': pin['revision'],
            'sha256': pin['sha256'],
            'text_sha256': pin['text_sha256'],
            'quote': quote,
            'text': text,
            'character_offset': offset,
        }
    except (ValueError, IndexError, KeyError, TypeError, AttributeError) as error:
        raise ValueError('Invalid evidence in this snapshot') from error


def question_input(model: Snapshot) -> Questions:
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
    return Questions(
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
            root,
            body,
            note_id=note,
            title=title,
            format=format,
            agent=agent,
            reason=reason,
            review_safe=True,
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
        return save_note(
            root, note, body, expected=expected, agent=agent, reason=reason, review_safe=True
        )['revision']
    except StaleRevision:
        raise Conflict(read_note(root, note)) from None

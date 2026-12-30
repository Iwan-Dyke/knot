"""Export a verified, read-only Knowledge Library and focused Graph snapshot."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import batched
from pathlib import Path
from typing import NotRequired, TypedDict, cast

from pyoxigraph import Literal, NamedNode, RdfFormat, Store

from knot.curating.entity_labels import apply_entity_labels
from knot.curating.evidence_accounts import annotate_accounts
from knot.evidence.reader import EvidenceReader
from knot.evidence.revisions import Note, NoteRevision
from knot.graph.assertions import GraphInputs, current_projection, identity_bindings
from knot.graph.knowledge import Labels, Record, entries, record_labels
from knot.graph.note_projection import CURRENT, project_notes
from knot.graph.note_sources import add_note_sources
from knot.graph.rdf import DERIVED, LABEL, META, RDF_TYPE, VOCAB, one, term_value, values
from knot.graph.review_state import ReviewEvent, read_events
from knot.presentation.library_folders import ThemeFolder, theme_folders
from knot.presentation.library_review import pending_identities, resolved_names
from knot.presentation.markup import render_markup
from knot.presentation.note_records import _verified_notes
from knot.presentation.relationship_labels import (
    association_labels,
    note_link_label,
    relationship_label,
)
from knot.reviewing.identities import history as identity_history
from knot.shared.generation import consistent_read
from knot.shared.publication import require_published
from knot.shared.storage import DATASET_DIRECTORIES, digest, managed_path
from knot.shared.theme_definitions import read_catalogue
from knot.shared.vocabulary import TYPES, local_name
from knot.writing.graph_priorities import GraphPriorities, graph_priorities


def _fingerprints(
    folder: int, parts: tuple[str, ...], buffer: memoryview
) -> Iterable[tuple[tuple[str, ...], str]]:
    """Walk relative to open directories. Reject redirects, including dangling links."""
    with os.scandir(folder) as entries:
        for entry in entries:
            path = (*parts, entry.name)
            if entry.is_symlink():
                raise ValueError('Unsafe dataset path: managed files cannot use symlinks')
            if entry.is_dir(follow_symlinks=False):
                child = os.open(
                    entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder
                )
                try:
                    yield from _fingerprints(child, path, buffer)
                finally:
                    os.close(child)
            elif entry.is_file(follow_symlinks=False) and not entry.name.endswith('.lock'):
                # A racing replacement with a FIFO must never hang a refresh.
                fd = os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
                with os.fdopen(fd, 'rb', buffering=0) as stream:
                    if not stat.S_ISREG(os.fstat(fd).st_mode):
                        raise ValueError('Dataset changed during fingerprinting')
                    os.set_blocking(fd, True)
                    sha = hashlib.sha256()
                    while size := stream.readinto(buffer):
                        sha.update(buffer[:size])
                    yield path, sha.hexdigest()


def _input_files(root: str | Path) -> list[tuple[str, str]]:
    root = Path(root).resolve()
    require_published(root)
    files = []
    # Reuse one bounded buffer for the whole walk. Each file is still hashed in full.
    buffer = memoryview(bytearray(256 * 1024))
    for directory in DATASET_DIRECTORIES:
        path = managed_path(root, directory)
        try:
            folder = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except FileNotFoundError:
            continue
        try:
            files.extend(_fingerprints(folder, (directory,), buffer))
        finally:
            os.close(folder)
    # Path ordering is by component, which differs from sorting joined strings.
    return [(os.sep.join(parts), sha) for parts, sha in sorted(files)]


def _signature(files: list[tuple[str, str]]) -> str:
    return digest(json.dumps(files).encode())


def input_signature(root: str | Path) -> str:
    """Hash the sorted relative paths and bytes without resolving each ancestor per file."""
    return _signature(_input_files(root))


def signature_after_append(root: Path, previous: str, path: Path, sha: str) -> str | None:
    """Advance a snapshot only if the exact file written was the sole change."""
    files = _input_files(root)
    current = _signature(files)
    try:
        files.remove((str(path), sha))
    except ValueError:
        return None
    return current if _signature(files) == previous else None


def _fingerprint_covers_sources(store: Store) -> bool:
    # Imported RDF may register evidence elsewhere under the dataset root.
    for predicate in ('snapshotPath', 'textPath', 'transcriptionPath', 'manifestPath'):
        for quad in store.quads_for_pattern(None, NamedNode(VOCAB + predicate), None, META):
            path = Path(term_value(quad.object))
            if (
                not path.parts
                or path.parts[0] not in DATASET_DIRECTORIES
                or '..' in path.parts
                or path.name.endswith('.lock')
            ):
                return False
    return True


class Snapshot(TypedDict):
    """Public fields shared by the offline export and the local editor."""

    manifest: Record
    notes: dict[str, Record]
    entities: dict[str, Record]
    bodies: dict[str, Record]
    sources: dict[str, Record]
    claims: dict[str, Record]
    relations: list[Record]
    themes: list[Record]
    reviews: list[Record]
    historical_claims: dict[str, Record]
    identity_proposals: NotRequired[dict[str, Record]]
    identity_reviews: NotRequired[list[Record]]
    query_types: NotRequired[dict[str, list[str]]]
    graph_priorities: NotRequired[GraphPriorities]
    theme_folders: NotRequired[dict[str, list[ThemeFolder]]]
    initial_search: NotRequired[str]
    initial_record: NotRequired[str]


@dataclass
class _SourceIndex:
    """Deduplicate verified text and defer conversion until evidence is collected."""

    previous_bodies: dict[str, Record] | None
    render_html: bool
    bodies: dict[str, Record] = field(default_factory=dict)
    sources: dict[str, Record] = field(default_factory=dict)
    pending: list[tuple[Record, str]] = field(default_factory=list)

    def body_record(self, text: str, format: str | None = None) -> str:
        # A UTF-8 signature is stripped on import but is literal native note
        # content. Deduplicate decoded text, keeping both byte hashes on the source.
        key = digest(text.encode())
        if text.startswith('\ufeff'):
            # A client upgrading from byte-based keys can already have the
            # stripped import cached under this digest.
            key = 'literal:' + key
        record = self.bodies.setdefault(key, {'text': text, 'html': {}})
        if self.render_html and format and format not in record['html']:
            previous = (self.previous_bodies or {}).get(key, {})
            record['html'][format] = (
                previous.get('html', {}).get(format) if previous.get('text') == text else None
            )
            if record['html'][format] is None:
                self.pending.append((record, format))
        return key

    def source_record(self, revision: str, evidence_reader: EvidenceReader) -> Record:
        if revision in self.sources:
            return self.sources[revision]
        text, verified = evidence_reader.revision(revision)
        native = verified.get('native_note') or {}
        record = {key: value for key, value in verified.items() if key != 'native_note'}
        record.update(
            title=native.get('title') or Path(verified['snapshot']).name,
            author=native.get('author'),
            note=native.get('id'),
            format=native.get('format'),
            body=self.body_record(text, native.get('format')),
            derivation=native.get('derivation'),
        )
        self.sources[revision] = record
        for pin in (native.get('derivation') or {}).get('sources', []):
            self.source_record(pin['revision'], evidence_reader)
        return record

    def evidence(self, aid: str, evidence_reader: EvidenceReader) -> list[Record]:
        pins = []
        for item in values(evidence_reader.store, aid, DERIVED):
            quote, source = evidence_reader.citation(item.value)
            self.source_record(source['revision'], evidence_reader)
            pins.append(
                {
                    'id': item.value,
                    'revision': source['revision'],
                    'quote': quote,
                    'sha256': source['sha256'],
                    'text_sha256': source['text_sha256'],
                    'locator': source['locator'],
                }
            )
        return pins

    def render(self) -> None:
        # Bound both live Pandoc processes and queued work if a conversion fails.
        with ThreadPoolExecutor(max_workers=4) as pool:
            for batch in batched(self.pending, 4):
                jobs = [pool.submit(render_markup, body['text'], fmt) for body, fmt in batch]
                for (body, fmt), job in zip(batch, jobs):
                    body['html'][fmt] = job.result()


def _review_history(
    root: Path,
    chain: list[ReviewEvent],
    bindings: dict[str, str],
    index: _SourceIndex,
    history_store: Store,
    claims: dict[str, Record],
) -> tuple[list[Record], dict[str, Record]]:
    events: list[Record] = [{k: v for k, v in event.items() if k != 'store'} for event in chain]
    historical: dict[str, Record] = {}
    if events or bindings:
        # Corrections must preserve source-scoped endpoints when the reviewer
        # only changes the predicate, rationale or the other endpoint.
        if bindings:
            targets = set(bindings.values())
            for key, claim in claims.items():
                if not any(claim[end]['id'] in targets for end in ('subject', 'object')):
                    continue
                triple = next(history_store.quads_for_pattern(None, None, None, NamedNode(key)))
                for end in ('subject', 'object'):
                    value = term_value(getattr(triple, end))
                    if value != claim[end]['id']:
                        claim[end]['original_id'] = value
        if not events:
            return events, historical
        history_reader = EvidenceReader(root, history_store)
        for aid in {e['target'] for e in events} | {
            e['replacement_id'] for e in events if 'replacement_id' in e
        }:
            triple = next(history_store.quads_for_pattern(None, None, None, NamedNode(aid)))
            historical[aid] = {
                'id': aid,
                'subject': term_value(triple.subject),
                'predicate': triple.predicate.value,
                'object': term_value(triple.object),
                # Historical evidence retains original endpoints. These additional
                # display keys let current canonical entities navigate that history.
                'display_subject': bindings.get(
                    term_value(triple.subject), term_value(triple.subject)
                ),
                'display_object': bindings.get(term_value(triple.object), term_value(triple.object))
                if isinstance(triple.object, NamedNode)
                else None,
                **{
                    key: one(history_store, aid, VOCAB + pred).value
                    for key, pred in [
                        ('subject_label', 'subjectLabel'),
                        ('object_label', 'objectLabel'),
                        ('status', 'reviewStatus'),
                        ('lifecycle', 'lifecycle'),
                        ('origin', 'origin'),
                        ('rationale', 'rationale'),
                    ]
                },
                'evidence': index.evidence(aid, history_reader),
            }

    return events, historical


def _query_types(store: Store, claims: list[Record]) -> dict[str, list[str]]:
    """Keep type filters aligned with the named graphs in downloaded SELECTs."""
    endpoints = {
        term['id']
        for claim in claims
        for term in (claim['subject'], claim['object'])
        if not term.get('literal')
    }
    types: dict[str, set[str]] = {}
    allowed = {VOCAB + kind for kind in TYPES | {'Note'}}
    for graph in (META, NamedNode(CURRENT)):
        for quad in store.quads_for_pattern(None, NamedNode(RDF_TYPE), None, graph):
            if (
                isinstance(quad.subject, NamedNode)
                and quad.subject.value in endpoints
                and isinstance(quad.object, NamedNode)
                and quad.object.value in allowed
            ):
                types.setdefault(quad.subject.value, set()).add(local_name(quad.object.value))
    return {key: sorted(names) for key, names in types.items()}


def _display_names(
    root: Path, store: Store, records: list[Record], labels: Labels
) -> tuple[list[Record], Labels, dict[str, str]]:
    # Label overlays also apply to associated entities without active claims. Use
    # the existing verifier rather than reading presentation profiles independently.
    name_records = []
    for entity_id, names in labels.items():
        if names:
            endpoint = {'id': entity_id, 'label': min(names)}
            name_records.append({'subject': endpoint, 'object': dict(endpoint)})
    displayed, labels = apply_entity_labels(root, store, records + name_records, labels)
    preferred = {
        r['subject']['id']: r['subject']['label']
        for r in displayed[len(records) :]
        if 'original_label' in r['subject']
    }
    return displayed[: len(records)], labels, preferred


@dataclass
class _RecordIndex:
    """Build navigation and claims against the same verified sources and identity view."""

    bindings: dict[str, str]
    labels: Labels
    preferred: dict[str, str]
    notes: dict[str, Record] = field(default_factory=dict)
    entities: dict[str, Record] = field(default_factory=dict)
    claims: dict[str, Record] = field(default_factory=dict)
    relations: list[Record] = field(default_factory=list)

    def entity(
        self,
        entity_id: str,
        label: str | None = None,
        types: Iterable[str] = (),
        qualification: Record | None = None,
    ) -> Record:
        entity_id = self.bindings.get(entity_id, entity_id)
        if entity_id not in self.entities:
            aliases = sorted(self.labels.get(entity_id, ()))
            self.entities[entity_id] = {
                'id': entity_id,
                'title': self.preferred.get(entity_id)
                or label
                or (aliases[0] if aliases else entity_id),
                'types': [],
                'aliases': aliases,
                'typing': [],
                'themes': [],
            }
        record = self.entities[entity_id]
        record['types'] = sorted(set(record['types']) | set(types))
        if qualification and qualification not in record['typing']:
            record['typing'].append(qualification)
        return record

    def add_notes(
        self,
        reader: EvidenceReader,
        index: _SourceIndex,
        histories: dict[str, list[Record]],
    ) -> None:
        store = reader.store
        current_notes = _verified_notes(reader, [], include_all=True)['notes']
        association_captions = association_labels(store)
        for note_id, current in current_notes.items():
            header = json.loads(one(store, current['revision'], VOCAB + 'noteMetadata').value)
            source = index.source_record(current['revision'], reader)
            self.notes[note_id] = {k: v for k, v in current.items() if k != 'body'}
            self.notes[note_id].update(
                body=source['body'],
                format=header['format'],
                created_at=header['created_at'],
                modified_at=header['modified_at'],
                agent=header['agent'],
                reason=header['reason'],
                history=histories[note_id],
            )
            for position, link in enumerate(current['navigation']['links']):
                self.relations.append(
                    {
                        'id': 'link:' + note_id + ':' + link['note'],
                        'from': note_id,
                        'to': link['note'],
                        'kind': 'link',
                        'label': note_link_label(store, current['revision'], position),
                        'reason': link['reason'],
                        'revision': current['revision'],
                    }
                )
            for target in current['entities']:
                if target not in current_notes:
                    self.entity(target)
                if target != note_id:
                    self.relations.append(
                        {
                            'id': 'association:' + note_id + ':' + target,
                            'from': note_id,
                            'to': target,
                            'kind': 'association',
                            'label': association_captions.get(
                                (current['revision'], target), 'about'
                            ),
                            'revision': current['revision'],
                            'reason': 'Author-declared note association; not claim acceptance.',
                        }
                    )
            for declaration in current['navigation']['declarations']:
                item = self.entity(
                    declaration['id'],
                    declaration['label'],
                    [declaration['type']],
                    {'origin': 'AuthorDeclared', 'status': 'Unreviewed', 'note': note_id},
                )
                item['declaration'] = {
                    **declaration,
                    'note': note_id,
                    'revision': current['revision'],
                }

    def add_claims(
        self, reader: EvidenceReader, index: _SourceIndex, records: list[Record]
    ) -> None:
        store = reader.store
        for record in records:
            aid = record['id']
            record['evidence'] = index.evidence(aid, reader)
            record['lifecycle'] = 'Active'
            term = next(store.quads_for_pattern(None, None, None, NamedNode(aid))).object
            if record['object']['literal']:
                literal = cast(Literal, term)
                record['object'].update(
                    datatype=literal.datatype.value, language=literal.language, value=literal.value
                )
            for endpoint in ('subject', 'object'):
                item = record[endpoint]
                if not item.get('literal') and item['id'] not in self.notes:
                    e = self.entity(
                        item['id'], item['label'], item['types'], record['classification']
                    )
                    for theme in record['themes']:
                        membership = {**theme, 'claim': aid}
                        if membership not in e['themes']:
                            e['themes'].append(membership)
            self.claims[aid] = record
            if not record['object']['literal']:
                if label := relationship_label(store, aid):
                    record['relationship_label'] = label
                self.relations.append(
                    {
                        'id': aid,
                        'from': record['subject']['id'],
                        'to': record['object']['id'],
                        'kind': 'claim',
                        'label': label or local_name(record['predicate']),
                        'status': record['status'],
                        'origin': record['origin'],
                        'themes': record['themes'],
                        'knowledge_kind': record['kind'],
                    }
                )

    def add_typed_entities(self, store: Store) -> None:
        # Include declared RDF entities even without active edges; never turn literals or
        # provenance resources into identities merely to populate the navigation tree.
        for quad in store.quads_for_pattern(None, NamedNode(RDF_TYPE), None, META):
            kind = local_name(term_value(quad.object))
            if kind in TYPES and kind != 'Document' and term_value(quad.subject) not in self.notes:
                names = values(store, term_value(quad.subject), LABEL)
                if names:
                    self.entity(
                        term_value(quad.subject),
                        names[0].value,
                        [kind],
                        {'origin': 'RecordedType', 'status': 'Unreviewed'},
                    )

    def themes(self, root: Path) -> dict[str, Record]:
        themes = {t['id']: t for t in read_catalogue(root)['themes']}
        for note in self.notes.values():
            for theme in note['navigation']['themes']:
                themes.setdefault(theme['id'], {'id': theme['id'], 'label': theme['label']})
        for claim in self.claims.values():
            for theme in claim['themes']:
                themes.setdefault(theme['id'], {'id': theme['id'], 'label': theme['label']})
        return themes


@consistent_read
def build_snapshot(
    root: str | Path, *, previous_bodies: dict[str, Record] | None = None, render_html: bool = True
) -> Snapshot:
    """Build the verified Library model, optionally omitting markup conversion."""
    root = Path(root).resolve()
    histories: dict[str, list[Record]] = {}
    heads: dict[str, NoteRevision[None]] = {}

    def collect_history(note: str, revisions: list[Note]) -> None:
        latest = revisions[-1]
        heads[latest['revision']] = {**latest, 'body': None}
        # Never retain uncited historical bodies in the Library.
        histories[note] = [
            {
                'revision': r['revision'],
                'parent': r['parent'],
                'body_sha256': r['body_sha256'],
                'modified_at': r['modified_at'],
                'author': r['author'],
                'agent': r['agent'],
                'reason': r['reason'],
                'title': r['title'],
                'format': r['format'],
            }
            for r in revisions
        ]

    chain = read_events(root)
    history_store = GraphInputs.resolve(root / 'graph').load(history=True, review_events=chain)
    bindings = {
        source.value: target.value for source, target in identity_bindings(history_store).items()
    }
    store = current_projection(history_store, preserve_history=bool(chain or bindings))
    projection = project_notes(root, store, collect_history)
    if projection:
        store.load(input=projection, format=RdfFormat.TRIG)
        if chain:
            history_store.load(input=projection, format=RdfFormat.TRIG)
    records = entries(store)
    query_types = _query_types(store, records)
    labels = record_labels(store, records)
    add_note_sources(root, store, history_store if chain else store, labels, verified_heads=heads)
    records, labels, preferred = _display_names(root, store, records, labels)
    records = annotate_accounts(root, store, records)
    reader = EvidenceReader(root, store)
    index = _SourceIndex(previous_bodies, render_html)
    library = _RecordIndex(bindings, labels, preferred)
    library.add_notes(reader, index, histories)
    library.add_claims(reader, index, records)
    library.add_typed_entities(store)

    notes, entities, claims = library.notes, library.entities, library.claims
    events, historical = _review_history(root, chain, bindings, index, history_store, claims)
    resolved_names(claims, entities, preferred, bindings)

    for item in entities.values():
        item['types'] = [t for t in item['types'] if t != 'Entity'] or ['Entity']
    themes = library.themes(root)
    if render_html:
        index.render()
    return {
        'manifest': {
            'schema_version': 1,
            'fingerprint_covers_sources': _fingerprint_covers_sources(store),
            'generated_at': datetime.now(timezone.utc).isoformat(),
            'boundary': 'owner-local; all included content is disclosed',
            'history': 'Current and cited bodies; other historical bodies are not included.',
            'counts': {'notes': len(notes), 'entities': len(entities), 'claims': len(claims)},
        },
        'notes': notes,
        'entities': entities,
        'bodies': index.bodies,
        'sources': index.sources,
        'claims': claims,
        'query_types': query_types,
        'relations': library.relations,
        'themes': list(themes.values()),
        'reviews': events,
        'historical_claims': historical,
        'identity_proposals': pending_identities(store, claims, historical),
        'identity_reviews': identity_history(root, reader),
        'theme_folders': theme_folders(root, notes, entities, themes),
        'graph_priorities': graph_priorities(root, notes, entities),
    }

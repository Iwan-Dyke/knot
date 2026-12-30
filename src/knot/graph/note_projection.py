"""Project current navigation and historical RDF from one committed note registry."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from pyoxigraph import NamedNode, Store

from knot.evidence.note_schema import revision_hash
from knot.evidence.revisions import Note, read_history, read_registry
from knot.graph.assertions import identity_bindings
from knot.graph.rdf import DERIVED, LABEL, RDF_TYPE, VOCAB, Dataset
from knot.shared.task_identity import declares_task

CURRENT = 'urn:knot:notes'
HISTORY = 'urn:knot:note-history'


def project_navigation(
    dataset: Dataset,
    saved: Mapping[str, Any],
    subject: str,
    graph: str,
    *,
    bindings: dict[NamedNode, NamedNode] | None = None,
) -> None:
    navigation = saved.get('navigation', {})
    for theme in navigation.get('themes', []):
        tid = 'urn:knot:theme:' + theme['id']
        dataset.add(subject, VOCAB + 'theme', tid, graph=graph)
        dataset.add(tid, LABEL, theme['label'], literal=True, graph=graph)
        dataset.add(tid, RDF_TYPE, VOCAB + 'Theme', graph=graph)
    for index, link in enumerate(navigation.get('links', [])):
        lid = saved['revision'] + ':link:' + str(index)
        dataset.add(subject, VOCAB + 'linkedNote', link['note'], graph=graph)
        dataset.add(subject, VOCAB + 'noteLink', lid, graph=graph)
        dataset.add(lid, VOCAB + 'linkedNote', link['note'], graph=graph)
        dataset.add(lid, VOCAB + 'rationale', link['reason'], literal=True, graph=graph)
    for entity in navigation.get('declarations', []):
        original = NamedNode(entity['id'])
        eid = (bindings or {}).get(original, original).value
        dataset.add(eid, LABEL, entity['label'], literal=True, graph=graph)
        dataset.add(eid, RDF_TYPE, VOCAB + entity['type'], graph=graph)
        if declares_task(saved, entity):
            dataset.add(eid, RDF_TYPE, VOCAB + 'Task', graph=graph)
        dataset.add(eid, DERIVED, saved['revision'], graph=graph)
        dataset.add(eid, VOCAB + 'reviewStatus', VOCAB + 'Unreviewed', graph=graph)
        dataset.add(eid, VOCAB + 'quote', entity['quote'], literal=True, graph=graph)
        dataset.add(eid, VOCAB + 'characterOffset', entity['offset'], literal=True, graph=graph)
        dataset.add(subject, VOCAB + 'associatedEntity', eid, graph=graph)


def _metadata(dataset: Dataset, saved: Note, subject: str, graph: str) -> None:
    for predicate, value in (
        (LABEL, saved['title']),
        (VOCAB + 'author', saved['author']),
        (VOCAB + 'createdAt', saved['created_at']),
        (VOCAB + 'modifiedAt', saved['modified_at']),
    ):
        if value is not None:
            dataset.add(subject, predicate, value, literal=True, graph=graph)
    if saved['kind'] is not None:
        dataset.add(subject, VOCAB + 'noteKind', VOCAB + saved['kind'], graph=graph)


def _revision(dataset: Dataset, note: str, saved: Note) -> None:
    revision = saved['revision']
    project_navigation(dataset, saved, revision, HISTORY)
    dataset.add(note, VOCAB + 'revision', revision, graph=HISTORY)
    dataset.add(revision, RDF_TYPE, VOCAB + 'NoteRevision', graph=HISTORY)
    dataset.add(revision, VOCAB + 'note', note, graph=HISTORY)
    if derivation := saved.get('derivation'):
        for pin in derivation['sources']:
            dataset.add(revision, DERIVED, pin['revision'], graph=HISTORY)
    if saved['parent'] is not None:
        dataset.add(revision, VOCAB + 'previousRevision', saved['parent'], graph=HISTORY)
    for entity in saved['entities']:
        dataset.add(revision, VOCAB + 'associatedEntity', entity, graph=HISTORY)
    key_hash = revision_hash(revision)
    for key, value in (
        ('snapshotPath', saved['body_path']),
        ('sha256', saved['body_sha256']),
        ('manifestSha256', key_hash),
        ('manifestPath', f'notes/revisions/{key_hash}.json'),
        ('format', saved['format']),
        ('savingAgent', saved['agent']),
        ('revisionReason', saved['reason']),
    ):
        if value is not None:
            dataset.add(revision, VOCAB + key, value, literal=True, graph=HISTORY)
    _metadata(dataset, saved, revision, HISTORY)


def project_notes(
    root: str | Path, store: Store, visit: Callable[[str, list[Note]], None] | None = None
) -> bytes:
    """Read the registry once, letting the Library retain the same verified histories.

    A concurrent save may publish a new head. Immutable ancestors in this snapshot
    still belong to the same committed chains.
    """
    root = Path(root).resolve()
    registry = read_registry(root)
    bindings = identity_bindings(store)
    dataset = Dataset()
    for note in sorted(registry['notes']):
        history = read_history(root, note, registry)
        if visit is not None:
            visit(note, history)
        latest = history[-1]
        project_navigation(dataset, latest, note, CURRENT, bindings=bindings)
        dataset.add(note, RDF_TYPE, VOCAB + 'Note', graph=CURRENT)
        dataset.add(note, VOCAB + 'currentRevision', latest['revision'], graph=CURRENT)
        for entity in latest['entities']:
            target = bindings.get(NamedNode(entity), NamedNode(entity)).value
            dataset.add(note, VOCAB + 'associatedEntity', target, graph=CURRENT)
        _metadata(dataset, latest, note, CURRENT)
        for saved in history:
            _revision(dataset, note, saved)
    return dataset.text().encode('utf-8')

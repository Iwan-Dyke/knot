"""Verified current-note records shared by offline presentation surfaces."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any, TypedDict

from pyoxigraph import NamedNode, Store

from knot.evidence.reader import EvidenceReader
from knot.graph.rdf import META, VOCAB, term_value, values


class NoteRecords(TypedDict):
    notes: dict[str, dict[str, Any]]
    entities: dict[str, list[str]]


def curated_notes(
    root: str | Path, store: Store, entity_ids: Iterable[str], *, include_all: bool = False
) -> NoteRecords:
    """Export verified current notes once, indexed by declared canonical associations."""
    return _verified_notes(EvidenceReader(root, store), entity_ids, include_all=include_all)


def _verified_notes(
    reader: EvidenceReader, entity_ids: Iterable[str], *, include_all: bool
) -> NoteRecords:
    """Share verified bytes only with other projections of this same store."""
    store = reader.store
    entity_ids = set(entity_ids)
    notes: dict[str, dict[str, Any]] = {}
    associations: defaultdict[str, list[str]] = defaultdict(list)
    candidates = []
    for quad in store.quads_for_pattern(None, NamedNode(VOCAB + 'noteMetadata'), None, META):
        revision = term_value(quad.subject)
        header = json.loads(term_value(quad.object))
        if (not include_all and not header.get('derivation')) or not any(
            value.value == 'true' for value in values(store, revision, VOCAB + 'nativeTextEligible')
        ):
            continue
        linked = set(header['navigation_entities'])
        if not include_all:
            linked &= entity_ids
        if linked or include_all:
            candidates.append(
                ((header['title'] or '').casefold(), header['id'], revision, header, linked)
            )
    for _, note_id, revision, header, linked in sorted(candidates):
        body, _ = reader.revision(revision)
        derivation = header.get('derivation') or {}
        sources = []
        for pin in derivation.get('sources', []):
            _, original = reader.revision(pin['revision'])
            source_note = original.get('native_note', {})
            sources.append(
                {
                    **pin,
                    'snapshot': original['snapshot'],
                    'text_path': original['text_path'],
                    'title': source_note.get('title') or Path(original['snapshot']).name,
                    'author': source_note.get('author'),
                }
            )
        notes[note_id] = {
            'id': note_id,
            'revision': revision,
            'title': header['title'] or 'Untitled note',
            'body': body,
            'author': header['author'],
            'kind': header['kind'],
            'method': derivation.get('method'),
            'qualification': derivation.get('qualification'),
            'sources': sources,
            'entities': sorted(linked),
            'navigation': header.get('navigation')
            or {'links': [], 'themes': [], 'declarations': []},
        }
        for entity in sorted(linked):
            associations[entity].append(note_id)
    return {'notes': notes, 'entities': dict(associations)}

"""Versioned, author-declared note navigation and source-backed referents."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pyoxigraph import NamedNode

from knot.evidence.note_schema import validate_navigation as validate_navigation
from knot.evidence.revisions import list_notes, read_note
from knot.graph.rdf import DERIVED, LABEL, RDF_TYPE, VOCAB, Dataset
from knot.shared.task_identity import declares_task


def theme_choices(root: str | Path) -> list[dict[str, Any]]:
    from knot.writing.themes import read_catalogue

    return read_catalogue(root)['themes']


def validate_selection(
    root: str | Path, value: dict[str, Any], body: str, *, previous: dict[str, Any] | None = None
) -> None:
    from knot.graph.assertions import GraphInputs

    validate_navigation(value, body)
    catalogue = {t['id']: t['label'] for t in theme_choices(root)}
    for theme in value['themes']:
        if (
            theme not in (previous or {}).get('themes', [])
            and catalogue.get(theme['id']) != theme['label']
        ):
            raise ValueError('Select an existing theme from the catalogue')
    for link in value['links']:
        read_note(root, link['note'])
    existing = {
        e['id'] for n in list_notes(root) for e in n.get('navigation', {}).get('declarations', [])
    }
    retained = {e['id']: e for e in (previous or {}).get('declarations', [])}
    store = GraphInputs.resolve(Path(root) / 'graph').load()
    for entity in value['declarations']:
        if entity['id'] in existing and retained.get(entity['id']) != entity:
            raise ValueError('Entity identifier already declared; reuse its association')
        if entity['id'] not in retained and any(
            store.quads_for_pattern(NamedNode(entity['id']), None, None, None)
        ):
            raise ValueError('Entity identifier already exists in the graph; select it instead')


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

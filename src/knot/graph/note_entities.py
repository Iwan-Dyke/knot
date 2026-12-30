"""Resolve explicit note associations against the current assertion and declaration view."""

from __future__ import annotations

from pathlib import Path
from typing import cast

from pyoxigraph import BlankNode, NamedNode, Triple

from knot.evidence.note_schema import entity_ids
from knot.evidence.revisions import Note, list_notes
from knot.graph.assertions import GraphInputs, identity_bindings
from knot.graph.rdf import LABEL, META, RDF_TYPE, VOCAB
from knot.shared.vocabulary import TYPES

type EntityView = tuple[dict[NamedNode, NamedNode], set[NamedNode | BlankNode | Triple]]


def load_entity_view(root: str | Path, *, current: list[Note] | None = None) -> EntityView:
    store = GraphInputs.resolve(Path(root) / 'graph').load()
    bindings = identity_bindings(store)
    sources = {
        q.object
        for q in store.quads_for_pattern(None, NamedNode(VOCAB + 'sourceEntity'), None, META)
    }
    known = {
        q.subject for q in store.quads_for_pattern(None, NamedNode(LABEL), None, META)
    } - sources
    known.update(bindings.values())
    entity_types = {NamedNode(VOCAB + kind) for kind in TYPES}
    for graph in (META, NamedNode('urn:knot:organisation')):
        known.update(
            q.subject
            for q in store.quads_for_pattern(None, NamedNode(RDF_TYPE), None, graph)
            if q.object in entity_types
        )
    for assertion in store.quads_for_pattern(
        None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META
    ):
        for quad in store.quads_for_pattern(None, None, None, cast(NamedNode, assertion.subject)):
            known.add(quad.subject)
            if isinstance(quad.object, NamedNode):
                known.add(quad.object)
    known.update(
        NamedNode(e['id'])
        for n in (list_notes(root) if current is None else current)
        for e in n.get('navigation', {}).get('declarations', [])
    )
    return bindings, known


def canonical_entities(
    root: str | Path, entities: object, *, view: EntityView | None = None
) -> list[str]:
    entities = entity_ids(entities)
    if not entities:
        return []
    bindings, known = load_entity_view(root) if view is None else view
    resolved = {bindings.get(NamedNode(entity), NamedNode(entity)) for entity in entities}
    if not resolved <= known:
        raise ValueError('Note associations require existing entity IRIs in the identity view')
    return sorted(entity.value for entity in resolved)

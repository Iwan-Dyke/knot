"""Enforce the scope of each immutable decision before it can modify a projection."""

from __future__ import annotations

from datetime import datetime

from pyoxigraph import Literal, NamedNode, Store

from knot.graph.rdf import ATTRIBUTED, DERIVED, META, RDF_TYPE, VOCAB, one, values
from knot.graph.relationships import validate_relationship
from knot.graph.review_order import ReviewEvent

EVENTS = NamedNode('urn:knot:review-events')

_HEADER = {RDF_TYPE} | {
    VOCAB + key
    for key in ('action', 'fingerprint', 'previous', 'reason', 'reviewer', 'target', 'time')
}
_SCOPE = {VOCAB + 'recordKind', VOCAB + 'framework'}
_CLAIM = (
    {RDF_TYPE, ATTRIBUTED, DERIVED}
    | _SCOPE
    | {
        VOCAB + key
        for key in (
            'supersedes',
            'reviewStatus',
            'lifecycle',
            'origin',
            'subjectLabel',
            'objectLabel',
            'rationale',
            'generatedAt',
        )
    }
)
_CONTEXT = {
    VOCAB + key for key in ('revision', 'quote', 'characterOffset', 'startLine', 'locatorKind')
}


def _correction(history: Store, event: ReviewEvent, replacement: str) -> set[NamedNode]:
    """Only a new citation owned by this event can extend the original support."""
    record, target, key = event['store'], event['target'], event['id']
    name = NamedNode(replacement)
    triples = list(record.quads_for_pattern(None, None, None, name))
    if (
        replacement != key + ':replacement'
        or len(triples) != 1
        or any(history.quads_for_pattern(None, None, None, name))
        or any(history.quads_for_pattern(name, None, None, META))
        or one(record, key, VOCAB + 'replacement', EVENTS) != NamedNode(replacement)
        or one(record, replacement, RDF_TYPE) != NamedNode(VOCAB + 'Assertion')
        or one(record, replacement, VOCAB + 'supersedes') != NamedNode(target)
        or one(record, replacement, VOCAB + 'lifecycle') != NamedNode(VOCAB + 'Active')
        or one(record, replacement, VOCAB + 'origin') != NamedNode(VOCAB + 'Inferred')
        or one(record, replacement, VOCAB + 'reviewStatus')
        not in (NamedNode(VOCAB + 'Unreviewed'), NamedNode(VOCAB + 'Accepted'))
        or one(record, replacement, ATTRIBUTED) != NamedNode(key)
        or one(record, replacement, VOCAB + 'generatedAt') != Literal(event['time'])
        or any(
            set(values(history, target, p)) != set(values(record, replacement, p)) for p in _SCOPE
        )
    ):
        raise ValueError('Invalid correction target, attribution or scope')
    triple = triples[0]
    validate_relationship(triple.subject, triple.predicate, triple.object)
    for field in ('subjectLabel', 'objectLabel', 'rationale'):
        label = one(record, replacement, VOCAB + field)
        if not isinstance(label, Literal) or not label.value.strip():
            raise ValueError('Missing correction description')
    original = set(values(history, target, DERIVED))
    cited = set(values(record, replacement, DERIVED))
    added = {NamedNode(f'{key}:evidence:{i}') for i in range(len(cited - original))}
    if (
        not original
        or cited != original | added
        or any(
            any(history.quads_for_pattern(pin, None, None, META))
            or {q.predicate.value for q in record.quads_for_pattern(pin, None, None, META)}
            != _CONTEXT
            or any(len(values(record, pin.value, field)) != 1 for field in _CONTEXT)
            for pin in added
        )
    ):
        raise ValueError('A correction must keep the original citations')
    return added


def validate_incoming(history: Store, event: ReviewEvent) -> None:
    """Recognise an assertion decision, never an identity binding or unrelated overlay."""
    record, key = event['store'], event['id']
    if (
        one(record, key, RDF_TYPE, EVENTS) != NamedNode(VOCAB + 'ReviewEvent')
        or one(record, key, VOCAB + 'target', EVENTS) != NamedNode(event['target'])
        or one(record, key, VOCAB + 'previous', EVENTS) != NamedNode(event['previous'])
        or NamedNode(VOCAB + 'Assertion') not in values(history, event['target'], RDF_TYPE)
        or not event['reviewer'].strip()
        or not event['reason'].strip()
    ):
        raise ValueError('Invalid review target or attribution')
    for field in ('reviewer', 'reason', 'time', 'action', 'fingerprint'):
        if one(record, key, VOCAB + field, EVENTS) != Literal(event[field]):
            raise ValueError('Invalid review field')
    try:
        stamp = datetime.fromisoformat(event['time'])
    except ValueError as error:
        raise ValueError('Invalid review time') from error
    if stamp.tzinfo is None:
        raise ValueError('Missing timezone in review time')
    replacement = event.get('replacement_id')
    if (event['action'] == 'correct') != (replacement is not None):
        raise ValueError('Invalid correction in review history')
    header = _HEADER
    metadata: dict[NamedNode, set[str]] = {}
    if replacement is not None:
        header = _HEADER | {VOCAB + 'replacement'}
        metadata[NamedNode(replacement)] = _CLAIM
        for pin in _correction(history, event, replacement):
            metadata[pin] = _CONTEXT

    for quad in event['store']:
        if quad.graph_name == EVENTS and quad.subject == NamedNode(event['id']):
            if quad.predicate.value in header:
                continue
        if replacement is not None:
            if quad.graph_name == NamedNode(replacement):
                continue
            if (
                quad.graph_name == META
                and isinstance(quad.subject, NamedNode)
                and quad.predicate.value in metadata.get(quad.subject, ())
            ):
                continue
            raise ValueError('Unexpected graph data in a correction')
        raise ValueError('Unexpected graph data in a review event')

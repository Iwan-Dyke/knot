"""Check the authority of newly received review events before a Git checkout."""

from __future__ import annotations

from pyoxigraph import Literal, NamedNode, Store

from knot.graph.rdf import ATTRIBUTED, DERIVED, META, RDF_TYPE, VOCAB, one, values
from knot.reviewing.state import EVENTS, ReviewEvent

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
    if (
        replacement != key + ':replacement'
        or one(record, key, VOCAB + 'replacement', EVENTS) != NamedNode(replacement)
        or one(record, replacement, RDF_TYPE) != NamedNode(VOCAB + 'Assertion')
        or one(record, replacement, VOCAB + 'supersedes') != NamedNode(target)
        or one(record, replacement, ATTRIBUTED) != NamedNode(key)
        or one(record, replacement, VOCAB + 'generatedAt') != Literal(event['time'])
        or any(
            set(values(history, target, p)) != set(values(record, replacement, p)) for p in _SCOPE
        )
    ):
        raise ValueError('Invalid correction target, attribution or scope')
    original = set(values(history, target, DERIVED))
    cited = set(values(record, replacement, DERIVED))
    added = {NamedNode(f'{key}:evidence:{i}') for i in range(len(cited - original))}
    if (
        not original
        or cited != original | added
        or any(
            {q.predicate.value for q in record.quads_for_pattern(pin, None, None, META)} != _CONTEXT
            for pin in added
        )
    ):
        raise ValueError('A correction must keep the original citations')
    return added


def validate_incoming(history: Store, event: ReviewEvent) -> None:
    """Recognise an assertion decision, never an identity binding or unrelated overlay."""
    if not all(v.strip() for v in (event['reviewer'], event['time'], event['reason'])):
        raise ValueError('Missing review attribution')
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

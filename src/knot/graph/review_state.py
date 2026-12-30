"""Read and replay immutable review events before identity projection."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from pyoxigraph import NamedNode, Quad, RdfFormat, Store

from knot.graph.rdf import DERIVED, META, RDF_TYPE, VOCAB, one, term_value, values
from knot.graph.review_event import EVENTS as EVENTS
from knot.graph.review_event import validate_incoming
from knot.graph.review_order import START, ordered_events, receipt, review_token
from knot.graph.review_order import ReviewEvent as ReviewEvent
from knot.shared.storage import digest, managed_path


def fingerprint(store: Store, target: str) -> str:
    triples = list(store.quads_for_pattern(None, None, None, NamedNode(target)))
    if len(triples) != 1:
        raise ValueError(f'Unknown assertion or invalid domain triple count: {target}')
    ignored = {VOCAB + 'reviewStatus', VOCAB + 'lifecycle'}
    metadata = [
        q
        for q in store.quads_for_pattern(NamedNode(target), None, None, META)
        if q.predicate.value not in ignored
    ]
    for evidence in values(store, target, DERIVED):
        metadata.extend(store.quads_for_pattern(cast(NamedNode, evidence), None, None, META))
        for revision in values(store, evidence.value, VOCAB + 'revision'):
            metadata.extend(store.quads_for_pattern(cast(NamedNode, revision), None, None, META))
    return digest('\n'.join(sorted(map(str, triples + metadata))).encode())


def set_value(store: Store, target: str, predicate: str, value: str) -> None:
    for quad in list(store.quads_for_pattern(NamedNode(target), NamedNode(predicate), None, META)):
        store.remove(quad)
    store.add(Quad(NamedNode(target), NamedNode(predicate), NamedNode(value), META))


def _event_files(root: Path) -> tuple[dict[str, ReviewEvent], dict[str, str]]:
    events: dict[str, ReviewEvent] = {}
    hashes: dict[str, str] = {}
    for path in sorted(managed_path(root, 'reviews/events').glob('*.trig')):
        path = managed_path(root, path.relative_to(root))
        store = Store()
        raw = path.read_bytes()
        store.load(input=raw, format=RdfFormat.TRIG)
        subjects = [
            term_value(q.subject)
            for q in store.quads_for_pattern(
                None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'ReviewEvent'), EVENTS
            )
        ]
        if len(subjects) != 1:
            raise ValueError(f'Invalid review event: {path}')
        event_id = subjects[0]
        event: ReviewEvent = {
            'id': event_id,
            'store': store,
            'target': one(store, event_id, VOCAB + 'target', EVENTS).value,
            'fingerprint': one(store, event_id, VOCAB + 'fingerprint', EVENTS).value,
            'action': one(store, event_id, VOCAB + 'action', EVENTS).value,
            'reviewer': one(store, event_id, VOCAB + 'reviewer', EVENTS).value,
            'time': one(store, event_id, VOCAB + 'time', EVENTS).value,
            'reason': one(store, event_id, VOCAB + 'reason', EVENTS).value,
            'previous': one(store, event_id, VOCAB + 'previous', EVENTS).value,
        }
        replacement = values(store, event['id'], VOCAB + 'replacement', EVENTS)
        if replacement:
            event['replacement_id'] = replacement[0].value
        if event_id in events or event_id == START:
            raise ValueError('Duplicate or reserved review history identifier')
        events[event_id] = event
        hashes[event_id] = digest(raw)
    return events, hashes


def join_receipt(root: Path, left: list[str], right: list[str]) -> tuple[Path, bytes]:
    root = root.resolve()
    return receipt(root, *_event_files(root), [left, right])


def read_events(root: str | Path) -> list[ReviewEvent]:
    root = Path(root).resolve()
    return ordered_events(root, *_event_files(root))


def apply_reviews(store: Store, root: str | Path, history: bool = False) -> Store:
    return replay_reviews(store, read_events(root), history=history)


def replay_reviews(store: Store, events: list[ReviewEvent], *, history: bool) -> Store:
    """Replay the same ordered chain used for diagnostics, checking each target in turn."""
    for event in events:
        target = event['target']
        if fingerprint(store, target) != event['fingerprint']:
            raise ValueError(f'Reviewed assertion changed; reconcile before querying: {target}')
        if one(store, target, VOCAB + 'lifecycle').value != VOCAB + 'Active':
            raise ValueError(f'Review targets a superseded assertion: {target}')
        validate_incoming(store, event)
        for quad in event['store']:
            store.add(quad)
        if event['action'] == 'correct':
            set_value(store, target, VOCAB + 'lifecycle', VOCAB + 'Superseded')
        elif event['action'] in ('accept', 'reject'):
            set_value(
                store,
                target,
                VOCAB + 'reviewStatus',
                VOCAB + ('Accepted' if event['action'] == 'accept' else 'Rejected'),
            )
        else:
            raise ValueError(f'Unknown review action: {event["action"]}')
    if not history:
        remove_inactive(store)
    return store


def remove_inactive(store: Store) -> None:
    """Keep historical metadata, but hide rejected and superseded domain triples."""
    targets = [
        term_value(q.subject)
        for q in store.quads_for_pattern(
            None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META
        )
    ]
    for target in targets:
        if (
            one(store, target, VOCAB + 'reviewStatus').value == VOCAB + 'Rejected'
            or one(store, target, VOCAB + 'lifecycle').value != VOCAB + 'Active'
        ):
            for quad in list(store.quads_for_pattern(None, None, None, NamedNode(target))):
                store.remove(quad)


def review_frontier(store: Store) -> str:
    """Identify every outstanding branch tip without changing any predecessor."""
    event_ids = {
        term_value(q.subject)
        for q in store.quads_for_pattern(
            None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'ReviewEvent'), EVENTS
        )
    }
    predecessors = {
        term_value(q.object)
        for q in store.quads_for_pattern(None, NamedNode(VOCAB + 'previous'), None, EVENTS)
    }
    return review_token(event_ids, predecessors)


def inspect_assertion(store: Store, target: str) -> dict[str, Any]:
    if NamedNode(VOCAB + 'Assertion') not in values(store, target, RDF_TYPE):
        raise ValueError(f'Unknown assertion: {target}')
    result: dict[str, Any] = {
        'id': target,
        'status': one(store, target, VOCAB + 'reviewStatus').value.removeprefix(VOCAB),
        'lifecycle': one(store, target, VOCAB + 'lifecycle').value.removeprefix(VOCAB),
        'rationale': one(store, target, VOCAB + 'rationale').value,
        'origin': one(store, target, VOCAB + 'origin').value.removeprefix(VOCAB),
        'subject_label': one(store, target, VOCAB + 'subjectLabel').value,
        'object_label': one(store, target, VOCAB + 'objectLabel').value,
        'triples': [str(q) for q in store.quads_for_pattern(None, None, None, NamedNode(target))],
        'evidence': [],
        'history': [],
    }
    for evidence in values(store, target, DERIVED):
        revision = one(store, evidence.value, VOCAB + 'revision')
        result['evidence'].append(
            {
                'id': evidence.value,
                'quote': one(store, evidence.value, VOCAB + 'quote').value,
                'snapshot': one(store, revision.value, VOCAB + 'snapshotPath').value,
                'sha256': one(store, revision.value, VOCAB + 'sha256').value,
            }
        )
    for quad in store.quads_for_pattern(
        None, NamedNode(VOCAB + 'target'), NamedNode(target), EVENTS
    ):
        event_id = term_value(quad.subject)
        result['history'].append(
            {
                'id': event_id,
                **{
                    key: one(store, event_id, VOCAB + key, EVENTS).value
                    for key in ('action', 'reviewer', 'time', 'reason', 'previous')
                },
            }
        )
    result['history'].sort(key=lambda e: (e['time'], e['id']))
    # A view without the original triple cannot authorise a decision. The
    # fingerprint covers the target, its original endpoints and every locator.
    result['latest_event'] = None
    if len(result['triples']) == 1:
        observed = '\n'.join((review_frontier(store), result['status'], fingerprint(store, target)))
        result['latest_event'] = 'urn:knot:review-state:' + digest(observed.encode())
    return result

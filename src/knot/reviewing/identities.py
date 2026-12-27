"""Review one proposed imported identity without accepting any connected assertion."""

from __future__ import annotations

import fcntl
import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from pyoxigraph import NamedNode

from knot.evidence.reader import EvidenceReader
from knot.graph.query import identity_bindings, load_store
from knot.graph.rdf import BASE, DERIVED, RDF_TYPE, VOCAB, one, values, write_bytes
from knot.ingestion.identity import binding_outputs, catalogue, json_bytes
from knot.ingestion.migrate import proposal_id, source_entity
from knot.shared.storage import managed_path

type Record = dict[str, Any]


def _pin(reader: EvidenceReader, key: str, sha: str) -> Record:
    quote, evidence = reader.citation(key)
    if evidence['sha256'] != sha or evidence['revision'] != BASE + 'revision:' + sha:
        raise ValueError('Identity source hash or revision mismatch')
    return {
        'id': key,
        'quote': quote,
        **{field: evidence[field] for field in ('revision', 'sha256', 'text_sha256', 'locator')},
    }


def _evidence(root: Path, binding: Record, entity: str | None) -> list[Record]:
    """Retain exact citations of this source-scoped mention in its own revision."""
    store = load_store(root / 'graph', history=True, include_notes=False)
    source = NamedNode(source_entity(binding))
    revision = BASE + 'revision:' + binding['source_sha256']
    bindings = identity_bindings(store)
    if entity is not None and (
        source in bindings
        or source in bindings.values()
        or NamedNode(entity) in bindings
        or source.value == entity
    ):
        raise ValueError('An existing identity conflicts with this match. Check the catalogue.')
    reader = EvidenceReader(root, store)
    links = {quad.graph_name for quad in store.quads_for_pattern(source, None, None, None)}
    links.update(quad.graph_name for quad in store.quads_for_pattern(None, None, source, None))
    pins = {}
    for graph in links:
        if not isinstance(graph, NamedNode) or NamedNode(VOCAB + 'Assertion') not in values(
            store, graph.value, RDF_TYPE
        ):
            continue
        for pin in values(store, graph.value, DERIVED):
            if one(store, pin.value, VOCAB + 'revision').value != revision:
                continue
            pins[pin.value] = _pin(reader, pin.value, binding['source_sha256'])
    if not pins:
        raise ValueError('Review requires a claim citing the proposed source entity')
    return [pins[key] for key in sorted(pins)]


def _publish(
    changes: dict[Path, bytes], record: Path, event: Record, check_current: Callable[[], None]
) -> None:
    # Each file is replaced atomically. On I/O failure, restore our own writes,
    # never a file another process changed. A crash still needs reconciliation.
    before = {path: path.read_bytes() for path in changes}
    check_current()
    written = []
    try:
        for path, content in changes.items():
            if before[path] != content:
                if path.read_bytes() != before[path]:
                    raise ValueError(
                        'The import changed during publication. Refresh and review again.'
                    )
                write_bytes(path, content)
                written.append(path)
        write_bytes(record, json_bytes(event))
    except (ValueError, OSError):
        for path in reversed(written):
            if path.read_bytes() == changes[path]:
                write_bytes(path, before[path])
        raise


def decide_identity(
    root: Path,
    target: str,
    action: str,
    *,
    reviewer: str,
    reason: str,
    entity: str | None,
    check_current: Callable[[], None],
) -> dict[str, str]:
    """Only a pending binding can be decided. Changing its target requires fresh review."""
    if action not in ('accept', 'reject', 'correct') or not reviewer.strip() or not reason.strip():
        raise ValueError('A valid identity action, reviewer and reason are required')
    if (action == 'correct') != (entity is not None):
        raise ValueError('Only a correction requires a different entity')
    root = root.resolve()
    managed_path(root, 'reviews').mkdir(exist_ok=True)
    with managed_path(root, 'reviews/.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        check_current()
        path, data = catalogue(root)
        bindings = list(data['bindings'])
        matches = [i for i, b in enumerate(bindings) if proposal_id(b) == target]
        if len(matches) != 1:
            raise ValueError(
                'The identity proposal is missing or duplicated. Reconcile the catalogue.'
            )
        index = matches[0]
        before = bindings[index]
        if before.get('status', 'unreviewed').lower() != 'unreviewed':
            raise ValueError('Only pending identity proposals can be reviewed here')
        if entity == before['entity_id']:
            raise ValueError('Choose a different entity')
        destination = entity or before['entity_id']
        pins = _evidence(root, before, None if action == 'reject' else destination)
        timestamp = datetime.now(timezone.utc).isoformat()
        after = {
            **before,
            'entity_id': destination,
            'reviewer': reviewer,
            'time': timestamp,
            'status': {'accept': 'accepted', 'reject': 'rejected', 'correct': 'unreviewed'}[action],
            'rationale': reason,
        }
        bindings[index] = after
        changes = binding_outputs(root, path, data, bindings)
        key = str(uuid4())
        event = {
            'id': 'urn:knot:identity-review:' + key,
            'target': target,
            'source': source_entity(before),
            'action': action,
            'reviewer': reviewer,
            'reason': reason,
            'time': timestamp,
            'before': before,
            'after': after,
            'proposal': proposal_id(after),
            'evidence': pins,
        }
        record = managed_path(root, 'reviews/identities/viewer-' + key + '.json')
        _publish(changes, record, event, check_current)
        return {'id': event['id'], 'action': action, 'proposal': event['proposal']}


def history(root: Path, reader: EvidenceReader) -> list[Record]:
    """Read viewer decisions only. The catalogue remains authoritative for bindings."""
    events = []
    for path in managed_path(root, 'reviews/identities').glob('viewer-*.json'):
        item = json.loads(managed_path(root, path.relative_to(root)).read_bytes())
        expected = 'urn:knot:identity-review:' + path.stem.removeprefix('viewer-')
        try:
            before, after = item['before'], item['after']
            status = {'accept': 'accepted', 'reject': 'rejected', 'correct': 'unreviewed'}[
                item['action']
            ]
            if (
                item['id'] != expected
                or item['source'] != source_entity(before)
                or proposal_id(before) != item['target']
                or proposal_id(after) != item['proposal']
                or before['source_sha256'] != after['source_sha256']
                or before['label'] != after['label']
                or after['status'] != status
                or after['rationale'] != item['reason']
                or after['time'] != item['time']
                or after['reviewer'] != item['reviewer']
            ):
                raise ValueError('Identity review no longer matches its recorded bindings')
            if not item['evidence'] or any(
                pin != _pin(reader, pin['id'], before['source_sha256']) for pin in item['evidence']
            ):
                raise ValueError('Identity review no longer matches its source evidence')
        except (KeyError, TypeError) as error:
            raise ValueError('Invalid identity review record') from error
        events.append(
            {
                **{
                    key: item[key]
                    for key in ('id', 'action', 'target', 'proposal', 'reviewer', 'reason', 'time')
                },
                'label': item['before']['label'],
                'source': item['source'],
                'entity': item['after']['entity_id'],
                'previous_entity': item['before']['entity_id'],
                'citations': [pin['id'] for pin in item['evidence']],
            }
        )
    return sorted(events, key=lambda item: item['time'])

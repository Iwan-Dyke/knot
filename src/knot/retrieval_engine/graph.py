"""Bounded graph traversal and evidence-package assembly."""

from __future__ import annotations

import copy
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from pyoxigraph import Literal, NamedNode, Quad, Store

from knot.evidence.reader import EvidenceReader
from knot.graph.knowledge import Labels, Record
from knot.graph.rdf import DERIVED, META, RDF_TYPE, VOCAB, one, term_value, values
from knot.retrieval_engine.policy import FRAMEWORK, GENERIC, Policy
from knot.retrieval_engine.response import (
    Envelope,
    _envelope,
    _invalid_citation,
    _measure,
    _omit,
    _prune,
)
from knot.shared.vocabulary import local_name


def _iri(predicate: str) -> str:
    return predicate if ':' in predicate else VOCAB + predicate


type _Path = list[dict[str, str]]


class Edge(NamedTuple):
    assertion: str
    record: Record
    direction: str
    endpoint: Record


@dataclass(frozen=True)
class GraphIndex:
    """One eligible graph shared by question scoring and unranked traversal."""

    outgoing: list[str]
    incoming: list[str]
    records: list[Record]
    types: dict[str, set[str]]
    adjacency: dict[str, list[Edge]]

    def order_by_predicate(self) -> None:
        order = {_iri(p): i for i, p in enumerate(dict.fromkeys(self.outgoing + self.incoming))}
        for edges in self.adjacency.values():
            edges.sort(key=lambda e: (order[e.record['predicate']], e.direction, e.assertion))


def index_graph(store: Store, records: list[Record], policy: Policy) -> GraphIndex:
    """Collect endpoint types before filtering routes. Ranking owns its own edge order."""
    adjacency: defaultdict[str, list[Edge]] = defaultdict(list)
    eligible = []
    types: defaultdict[str, set[str]] = defaultdict(set)
    outgoing = list(policy.outgoing) + (list(FRAMEWORK) if policy.include_frameworks else [])
    incoming = list(policy.incoming)
    directions = (
        ('outgoing', set(map(_iri, outgoing)), 'subject', 'object'),
        ('incoming', set(map(_iri, incoming)), 'object', 'subject'),
    )
    for record in records:
        for end in ('subject', 'object'):
            entity = record[end]
            if not entity.get('literal'):
                types[entity['id']].update(entity['types'])
                types[entity['id']].update(
                    local_name(v.value) for v in values(store, entity['id'], RDF_TYPE)
                )
        if policy.accepted_only and record['status'] != 'Accepted':
            continue
        if record['framework'] and not policy.include_frameworks:
            continue
        eligible.append(record)
        for direction, predicates, start, end in directions:
            if record['predicate'] in predicates and not record[start].get('literal'):
                adjacency[record[start]['id']].append(
                    Edge(record['id'], record, direction, record[end])
                )
    return GraphIndex(outgoing, incoming, eligible, types, adjacency)


def _identity_receipts(trial: Envelope, store: Store, triple: Quad) -> list[str]:
    ids = set()
    for source in (triple.subject, triple.object):
        if isinstance(source, Literal):
            continue
        for quad in store.quads_for_pattern(None, NamedNode(VOCAB + 'sourceEntity'), source, META):
            mid = term_value(quad.subject)
            if one(store, mid, VOCAB + 'reviewStatus').value != VOCAB + 'Accepted':
                continue
            receipt: dict[str, str | None] = {
                'source': term_value(source),
                'target': one(store, mid, VOCAB + 'entity').value,
                'status': 'Accepted',
            }
            for key in ('reviewer', 'time', 'rationale'):
                found = values(store, mid, VOCAB + key)
                receipt[key] = found[0].value if found else None
            trial['identities'][mid] = receipt
            ids.add(mid)
    return sorted(ids)


def _citations(trial: Envelope, store: Store, aid: str, evidence: EvidenceReader) -> list[str]:
    eids = sorted(v.value for v in values(store, aid, DERIVED))
    if not eids:
        raise ValueError('MissingEvidence')
    for eid in eids:
        quote, citation = evidence.citation(eid)
        pid = next((p for p, q in trial['passages'].items() if q == quote), None)
        if pid is None:
            pid = 'p' + str(len(trial['passages']) + 1)
            trial['passages'][pid] = quote
        trial['sources'][eid] = {**citation, 'passage': pid}
    return eids


def _include_assertion(
    trial: Envelope,
    record: Record,
    store: Store,
    original: Store,
    labels: Labels,
    types: dict[str, set[str]],
    evidence: EvidenceReader,
) -> None:
    aid = record['id']
    if aid in trial['assertions']:
        return
    triples = list(original.quads_for_pattern(None, None, None, NamedNode(aid)))
    if len(triples) != 1:
        raise ValueError(f'Invalid original assertion: {aid}')
    triple = triples[0]
    item = {
        'subject': record['subject']['id'],
        'predicate': record['predicate'],
        'object': record['object']['id'],
        'object_literal': record['object']['literal'],
        'source_subject': term_value(triple.subject),
        'source_object': term_value(triple.object),
        'status': record['status'],
        'origin': record['origin'],
        'lifecycle': 'Active',
        'kind': record['kind'],
        'rationale': record['rationale'],
        'role': 'association'
        if record['predicate'] == VOCAB + 'relatedTo'
        else 'framework'
        if record['framework']
        else 'substantive',
        'classification': record['classification']['status'],
        'sources': [],
        'identities': [],
    }
    if record.get('evidence_accounts'):
        item['evidence_accounts'] = copy.deepcopy(record['evidence_accounts'])
    if isinstance(triple.object, Literal):
        item['object_datatype'] = triple.object.datatype.value
        item['object_language'] = triple.object.language
    for end in ('subject', 'object'):
        entity = record[end]
        if not entity.get('literal'):
            trial['entities'][entity['id']] = {
                'labels': sorted(labels[entity['id']]),
                'types': sorted(types[entity['id']]),
            }
            if 'original_label' in entity:
                trial['entities'][entity['id']]['preferred_label'] = entity['label']
    item['identities'] = _identity_receipts(trial, store, triple)
    item['sources'] = _citations(trial, store, aid, evidence)
    trial['assertions'][aid] = item


class _Frontier:
    """Breadth-first graph routing. Admit a step only after its full evidence fits."""

    def __init__(self, seed: str, policy: Policy, index: GraphIndex, result: Envelope) -> None:
        self.seed = seed
        self.policy = policy
        self.index = index
        self.result = result
        self.queue: deque[tuple[str, _Path]] = deque([(seed, [])])
        self.scheduled = {seed}

    def edges(self, entity: str, path: _Path) -> list[Edge]:
        policy, result = self.policy, self.result
        neighbours = self.index.adjacency[entity]
        hub = bool(self.index.types[entity] & GENERIC) or len(neighbours) > policy.hub_degree
        if hub and entity != self.seed:
            result['omissions']['hubs'] += 1
            result['omissions']['further_unknown'] = True
            return []
        result['usage']['expanded'] += 1
        used = {step['assertion'] for step in path}
        edges = [edge for edge in neighbours if edge.assertion not in used]
        cap = min(policy.max_degree, policy.seed_hub_degree) if hub else policy.max_degree
        if len(edges) > cap:
            _omit(result, 'degree', len(edges) - cap)
        return edges[:cap]

    def schedule(self, endpoint: Record, path: _Path) -> None:
        if endpoint.get('literal'):
            return
        target = endpoint['id']
        neighbours = self.index.adjacency[target]
        if not neighbours:
            return
        if len(path) >= self.policy.max_depth:
            # The reverse association already on the path is not further work.
            used = {step['assertion'] for step in path}
            if any(edge.assertion not in used for edge in neighbours):
                _omit(self.result, 'depth')
        elif target in self.scheduled:
            self.result['omissions']['alternate_routes'] += 1
        elif len(self.queue) >= self.policy.max_frontier:
            _omit(self.result, 'frontier')
        else:
            self.queue.append((target, path))
            self.scheduled.add(target)
            usage = self.result['usage']
            usage['frontier_peak'] = max(usage['frontier_peak'], len(self.queue))


def _retrieve(
    root: str | Path,
    seed: str | None,
    policy: Policy,
    store: Store,
    original: Store,
    records: list[Record],
    labels: Labels,
) -> Envelope:
    if seed is None or seed not in labels:
        raise ValueError('Select an active canonical IRI using lookup first')
    # Count derived inputs within the graph traversal's existing work envelope.
    evidence = EvidenceReader(root, store, max_revisions=policy.max_expanded * policy.max_degree)
    index = index_graph(store, records, policy)
    index.order_by_predicate()
    result = _envelope(seed, policy, index.outgoing, index.incoming)
    if _measure(result) > policy.max_chars:
        raise ValueError('Budget too small for a valid response envelope')
    frontier = _Frontier(seed, policy, index, result)

    def add(record: Record, path: _Path) -> str | None:
        trial = copy.deepcopy(result)
        _include_assertion(trial, record, store, original, labels, index.types, evidence)
        if path not in trial['paths']:
            trial['paths'].append(path)
        trial['usage']['assertions'] = len(trial['assertions'])
        trial['usage']['passages'] = len(trial['passages'])
        if len(trial['assertions']) > policy.max_assertions:
            return 'assertions'
        if len(trial['passages']) > policy.max_passages:
            return 'passages'
        if _measure(trial) > policy.max_chars:
            return 'characters'
        result.clear()
        result.update(trial)
        return None

    while frontier.queue:
        if result['usage']['expanded'] >= policy.max_expanded:
            _omit(result, 'expanded', len(frontier.queue))
            break
        entity, path = frontier.queue.popleft()
        for edge in frontier.edges(entity, path):
            new_path = path + [{'assertion': edge.assertion, 'direction': edge.direction}]
            try:
                reason = add(edge.record, new_path)
            except ValueError as error:
                _invalid_citation(result, error)
                continue
            if reason:
                _omit(result, reason)
            else:
                frontier.schedule(edge.endpoint, new_path)
    # Omission metadata and final traversal counters also consume the size budget.
    # Remove complete suffix packages until the final envelope fits.
    while _measure(result) > policy.max_chars and result['paths']:
        result['paths'].pop()
        _prune(result)
        _omit(result, 'characters')
    if _measure(result) > policy.max_chars:
        raise ValueError('Budget too small for the final omission envelope')
    return result

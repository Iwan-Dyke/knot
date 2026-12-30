"""Check graph structure and replay authoritative reviews before adapting note sources."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from pyoxigraph import Literal, NamedNode, Quad, RdfFormat, Store

from knot.curating.rules import validate_relationship
from knot.diagnostics.names import NUMERIC_NAME
from knot.diagnostics.reports import READ_ERRORS, Counts, Reporter
from knot.evidence.note_schema import REVISION
from knot.graph.rdf import (
    ATTRIBUTED,
    DERIVED,
    LABEL,
    META,
    RDF_TYPE,
    VOCAB,
    one,
    term_value,
    values,
)
from knot.graph.review_state import read_events, replay_reviews
from knot.shared.publication import require_published
from knot.shared.storage import managed_path

type SetsById = dict[str, set[str]]


@dataclass(frozen=True)
class GraphAudit:
    store: Store
    evidence_claims: SetsById
    revision_claims: SetsById
    labels: SetsById
    types: SetsById
    endpoints: set[str]
    active_triples: list[tuple[str, Quad]]
    active_assertions: set[str]
    endpoint_labels: list[tuple[str, str]]
    literal_counts: Counter[str]
    assertion_endpoints: SetsById


def audit_graph(root: Path, counts: Counts, report: Reporter) -> GraphAudit:
    require_published(root)
    store = Store()
    for path in sorted(managed_path(root, 'graph').glob('*.trig')):
        try:
            store.load(path=managed_path(root, path.relative_to(root)), format=RdfFormat.TRIG)
        except READ_ERRORS as error:
            report('errors', 'invalid_graph', str(path.relative_to(root)), error)
    # Fingerprints describe authoritative RDF. Replay before adding native view metadata.
    try:
        events = read_events(root)
        replay_reviews(store, events, history=True)
        counts['review_events'] = len(events)
    except READ_ERRORS as error:
        events = []
        report('errors', 'invalid_reviews', 'reviews/events', error)

    assertions = sorted(
        term_value(q.subject)
        for q in store.quads_for_pattern(
            None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META
        )
    )
    counts['assertions'] = len(assertions)
    evidence_claims: SetsById = defaultdict(set)
    revision_claims: SetsById = defaultdict(set)
    labels: SetsById = defaultdict(set)
    types: SetsById = defaultdict(set)
    for quad in store:
        if quad.predicate.value == LABEL:
            labels[term_value(quad.subject)].add(term_value(quad.object))
        elif quad.predicate.value == RDF_TYPE:
            types[term_value(quad.subject)].add(term_value(quad.object))
    endpoints: set[str] = set()
    statuses: Counter[str] = Counter()
    active_triples: list[tuple[str, Quad]] = []
    active_assertions = set()
    endpoint_labels = []
    literal_counts: Counter[str] = Counter()
    assertion_endpoints: SetsById = defaultdict(set)
    enums = {
        'reviewStatus': {'Accepted', 'Unreviewed', 'Rejected'},
        'origin': {'Explicit', 'Inferred'},
        'lifecycle': {'Active', 'Superseded'},
    }
    for assertion in assertions:
        triples = list(store.quads_for_pattern(None, None, None, NamedNode(assertion)))
        if len(triples) != 1:
            report(
                'errors', 'invalid_domain_triple', assertion, 'Expected exactly one domain triple'
            )
        for key in ('subjectLabel', 'objectLabel', 'rationale', *enums, ATTRIBUTED):
            try:
                term = one(store, assertion, key if ':' in key else VOCAB + key)
                if key in enums and (
                    not isinstance(term, NamedNode)
                    or term.value not in {VOCAB + v for v in enums[key]}
                ):
                    raise ValueError(f'Unknown {key}: {term.value}')
                if key == 'reviewStatus':
                    statuses[term.value.removeprefix(VOCAB)] += 1
            except READ_ERRORS as error:
                report('errors', 'invalid_assertion_metadata', assertion, error, field=key)
        if not values(store, assertion, VOCAB + 'generatedAt'):
            report(
                'warnings', 'missing_generation_date', assertion, 'Generating time is unspecified'
            )
        active = NamedNode(VOCAB + 'Active') in values(
            store, assertion, VOCAB + 'lifecycle'
        ) and any(
            NamedNode(VOCAB + status) in values(store, assertion, VOCAB + 'reviewStatus')
            for status in ('Accepted', 'Unreviewed')
        )
        if active:
            active_assertions.add(assertion)
        for triple in triples:
            try:
                validate_relationship(triple.subject, triple.predicate, triple.object)
            except ValueError as error:
                report(
                    'errors',
                    'invalid_relationship_structure',
                    assertion,
                    error,
                    predicate=triple.predicate.value,
                )
            if active:
                active_triples.append((assertion, triple))
            for end, node in (('subject', triple.subject), ('object', triple.object)):
                if isinstance(node, NamedNode):
                    endpoints.add(node.value)
                    assertion_endpoints[assertion].add(node.value)
                    labels[node.value].update(
                        v.value for v in values(store, assertion, VOCAB + end + 'Label')
                    )
                    if active:
                        names = sorted(
                            v.value for v in values(store, assertion, VOCAB + end + 'Label')
                        )
                        if names:
                            endpoint_labels.append((node.value, names[0]))
            if isinstance(triple.object, Literal):
                literal_counts['literal_occurrences'] += 1
                numeric = bool(NUMERIC_NAME.fullmatch(term_value(triple.object).strip()))
                literal_counts['numeric_literal_occurrences'] += numeric
                if active:
                    literal_counts['active_literal_occurrences'] += 1
                    literal_counts['active_numeric_literal_occurrences'] += numeric
        evidence = values(store, assertion, DERIVED)
        if not evidence:
            report('errors', 'missing_evidence', assertion, 'Assertion has no source evidence')
        for item in evidence:
            evidence_claims[item.value].add(assertion)
            for revision_term in values(store, item.value, VOCAB + 'revision'):
                revision_claims[revision_term.value].add(assertion)
    counts['statuses'] = dict(sorted(statuses.items()))
    corrections = [event for event in events if event['action'] == 'correct']
    counts['correction_events'] = len(corrections)
    counts['active_correction_replacements'] = sum(
        event.get('replacement_id') in active_assertions for event in corrections
    )
    counts['evidence_resources'] = len(evidence_claims)
    counts['citation_references'] = sum(map(len, evidence_claims.values()))

    for revision, targets in sorted(revision_claims.items()):
        if revision.startswith(REVISION) and any(
            len(values(store, revision, VOCAB + field)) != 1 for field in ('snapshotPath', 'sha256')
        ):
            report(
                'errors',
                'missing_native_registration',
                revision,
                'Cited native revision lacks authoritative snapshot/hash registration',
                assertions=sorted(targets),
            )

    return GraphAudit(
        store=store,
        evidence_claims=evidence_claims,
        revision_claims=revision_claims,
        labels=labels,
        types=types,
        endpoints=endpoints,
        active_triples=active_triples,
        active_assertions=active_assertions,
        endpoint_labels=endpoint_labels,
        literal_counts=literal_counts,
        assertion_endpoints=assertion_endpoints,
    )

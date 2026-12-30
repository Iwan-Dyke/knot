"""Evaluate direct support mappings without ranked retrieval or generated queries."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

from pyoxigraph import Literal, NamedNode, Quad, Store

from knot.curating.evidence_accounts import annotate_accounts
from knot.evaluation.request import CoverageRequest
from knot.evaluation.snapshot import Evidence, Snapshot, canonical_hash
from knot.evidence.note_schema import REVISION
from knot.graph.assertions import identity_bindings
from knot.graph.note_sources import add_note_sources
from knot.graph.query import load_store
from knot.graph.rdf import ATTRIBUTED, DERIVED, META, RDF_TYPE, VOCAB, one, term_value, values
from knot.graph.review_state import fingerprint, read_events

if TYPE_CHECKING:
    from knot.graph.access import AccessScope


class _Candidate(TypedDict):
    id: str
    triple: Quad
    definition: bool


DEFINITION = 'http://www.w3.org/2004/02/skos/core#definition'


def _candidate_assertions(store: Store, request: CoverageRequest) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    for registered in store.quads_for_pattern(
        None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META
    ):
        aid = term_value(registered.subject)
        status = one(store, aid, VOCAB + 'reviewStatus').value
        lifecycle = one(store, aid, VOCAB + 'lifecycle').value
        if status != VOCAB + 'Accepted' or lifecycle != VOCAB + 'Active':
            continue
        triples = list(store.quads_for_pattern(None, None, None, NamedNode(aid)))
        if len(triples) != 1:
            raise ValueError(f'Invalid accepted assertion: {aid}')
        triple = triples[0]
        definition = (
            triple.predicate.value == DEFINITION
            and term_value(triple.subject) in request.criteria
            and isinstance(triple.object, Literal)
            and NamedNode(VOCAB + 'FrameworkDefinition') in values(store, aid, VOCAB + 'recordKind')
            and values(store, aid, VOCAB + 'framework') == [NamedNode(request.framework)]
        )
        support = (
            triple.subject == NamedNode(request.subject)
            and triple.predicate == NamedNode(VOCAB + 'supports')
            and isinstance(triple.object, NamedNode)
            and term_value(triple.object) in request.criteria
        )
        if definition or support:
            candidates.append({'id': aid, 'triple': triple, 'definition': definition})
    return sorted(candidates, key=lambda item: item['id'])


def _premise(
    store: Store,
    candidate: _Candidate,
    reader: Evidence,
    reviews: Sequence[Mapping[str, Any]],
    meaning: str,
) -> dict[str, Any]:
    aid, triple = candidate['id'], candidate['triple']
    origin = one(store, aid, VOCAB + 'origin').value.removeprefix(VOCAB)
    if origin not in ('Explicit', 'Inferred'):
        raise ValueError('Invalid assertion origin')
    sources = []
    evidence = sorted(v.value for v in values(store, aid, DERIVED))
    if not evidence:
        raise ValueError('MissingEvidence')
    for eid in evidence:
        # The pilot requires exact locators, even for older records whose quotes
        # the exploratory reader can locate by searching the source.
        one(store, eid, VOCAB + 'characterOffset')
        one(store, eid, VOCAB + 'startLine')
        quote, citation = reader.citation(eid)
        sources.append({'id': eid, 'quote': quote, **citation})
    return {
        'subject': term_value(triple.subject),
        'predicate': triple.predicate.value,
        'object': term_value(triple.object),
        'object_literal': isinstance(triple.object, Literal),
        'meaning': meaning,
        'origin': origin,
        'status': 'Accepted',
        'lifecycle': 'Active',
        'rationale': one(store, aid, VOCAB + 'rationale').value,
        'attributed_to': sorted(v.value for v in values(store, aid, ATTRIBUTED)),
        'reviews': [
            {key: value for key, value in event.items() if key != 'store'} for event in reviews
        ],
        'sources': sources,
    }


@dataclass
class _Criterion:
    """Keep direct support separate from definitions and incomplete checks."""

    definitions: list[str] = field(default_factory=list)
    support: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)

    def row(self, criterion: str, reasons: list[str], restricted: bool) -> dict[str, Any]:
        # Skipped or interrupted enumeration cannot establish a missing definition.
        missing = [] if self.definitions or reasons else ['missing_reviewed_definition']
        row_reasons = sorted(set(reasons + self.unknown + missing))
        if restricted and not self.support:
            row_reasons.append('scope_limited')
        outcome = (
            'unknown'
            if row_reasons
            else 'support_found'
            if self.support
            else 'no_qualifying_support'
        )
        return {
            'criterion': criterion,
            'outcome': outcome,
            'reasons': row_reasons,
            'definitions': self.definitions,
            'support': self.support,
            'steps': [
                {
                    'check': 'reviewed_definition_at_requested_revision',
                    'assertions': self.definitions,
                },
                {
                    'check': 'direct_reviewed_supports_assessment',
                    'assertions': self.support,
                },
            ],
        }


def _eligible_candidates(
    store: Store, request: CoverageRequest
) -> tuple[list[_Candidate], list[str]]:
    reasons = []
    if request.as_of is not None:
        reasons.append('unsupported_temporal_scope')
    relevant = {request.subject, request.framework, *request.criteria}
    if any(
        source.value in relevant or target.value in relevant
        for source, target in identity_bindings(store).items()
    ):
        reasons.append('identity_resolution_not_supported')
    candidates = _candidate_assertions(store, request) if not reasons else []
    if len(candidates) > request.max_assertions:
        reasons.append('assertion_budget')
        candidates = []
    return candidates, reasons


def evaluate(
    root: str | Path, request: CoverageRequest, *, scope: AccessScope | None = None
) -> dict[str, Any]:
    """Fresh evaluation within an explicit grant, or owner-local access when omitted."""
    from knot.evaluation.access import ScopedSnapshot, _records_for_evaluation
    from knot.graph.access import AccessScope

    if scope is not None and not isinstance(scope, AccessScope):
        raise ValueError('Select an AccessScope or use owner-local evaluation')
    if not isinstance(request, CoverageRequest):
        raise TypeError('Supply a CoverageRequest')
    root = Path(root).resolve()
    snapshot: Snapshot
    if scope is None:
        snapshot = Snapshot(root)
        view = None
        store = load_store(root / 'graph', history=True, include_notes=False, allow_empty=True)
    else:
        snapshot = ScopedSnapshot(root, scope)
        view = snapshot.view
        store, scope = view.store, view.scope
    restricted = scope is not None and not scope.whole_dataset
    candidates, reasons = _eligible_candidates(store, request)
    fingerprints = {
        candidate['id']: fingerprint(store, candidate['id']) for candidate in candidates
    }
    events = view.events if view is not None else read_events(root)
    records = (
        {
            record['id']: record
            for record in (view.records if view is not None else _records_for_evaluation(store))
        }
        if candidates
        else {}
    )
    reader = Evidence(snapshot, store, request.max_sources)
    assertions, exclusions = {}, {}
    criteria = {criterion: _Criterion() for criterion in request.criteria}
    try:
        for candidate in candidates:
            aid, triple = candidate['id'], candidate['triple']
            criterion = (
                term_value(triple.subject) if candidate['definition'] else term_value(triple.object)
            )
            revisions = {
                one(store, eid.value, VOCAB + 'revision').value
                for eid in values(store, aid, DERIVED)
            }
            if candidate['definition'] and revisions != {request.framework_revision}:
                continue
            reviews = [event for event in events if event['target'] == aid]
            if not reviews or reviews[-1]['action'] != 'accept':
                criteria[criterion].unknown.append('missing_acceptance_event')
                continue
            record = records.get(aid)
            if record is None:
                raise ValueError(f'Incomplete accepted assertion metadata: {aid}')
            authored = record.get('author_classification', {})
            kind = authored.get('kind', record['kind'])
            if not candidate['definition'] and kind not in ('Assessment', 'Unspecified'):
                exclusions[aid] = {'reason': 'kind_not_assessment', 'kind': kind}
                continue
            for revision in sorted(revisions):
                if view is None and revision.startswith(REVISION):
                    add_note_sources(root, store, store, {}, note_revision=revision)
            meaning = 'Definition' if candidate['definition'] else 'Assessment'
            premise = _premise(store, candidate, reader, reviews, meaning)
            premise['classification'] = record['classification']
            premise['author_classification'] = authored
            qualified = annotate_accounts(root, store, [record], scope=scope, reader=reader)[0]
            premise['evidence_accounts'] = qualified.get('evidence_accounts', [])
            premise['evidence_account_sources'] = [
                {
                    **span,
                    'quote': reader.revision(span['revision'])[0][span['start'] : span['end']],
                }
                for span in qualified.get('_evidence_account_spans', [])
            ]
            assertions[aid] = premise
            row = criteria[criterion]
            (row.definitions if candidate['definition'] else row.support).append(aid)
    except ValueError as error:
        if str(error) != 'SourceRevisionBudget':
            raise
        reasons.append('source_budget')
    rows = [criteria[key].row(key, reasons, restricted) for key in request.criteria]
    manifest = {
        'implementation': snapshot.implementation,
        **snapshot.manifest(),
        'assertion_fingerprints': fingerprints,
        'request': request.to_dict(),
        'access': 'granted-source-view'
        if restricted
        else 'whole-dataset'
        if view is not None
        else 'owner-local-whole-dataset',
    }
    result = {
        'schema_version': 1,
        'request': request.to_dict(),
        'scope': 'Selected criteria only; direct supports assessments; current Active Accepted assertions; no temporal or identity inference.'
        + (
            ' Granted-source view only; missing support is unknown, not global absence.'
            if restricted
            else ''
        ),
        'complete': all(row['outcome'] != 'unknown' for row in rows),
        'enumeration_complete': not reasons,
        'reasons': sorted(set(reasons)),
        'criteria': rows,
        'assertions': assertions,
        'excluded_assertions': exclusions,
        'manifest': manifest,
    }
    snapshot.verify()
    result['receipt_sha256'] = canonical_hash(result)
    return result

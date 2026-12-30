"""Check current referents, historical aliases and the meaning of active relationships."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pyoxigraph import Literal, NamedNode

from knot.curating.entity_labels import apply_entity_labels
from knot.curating.rules import relationship_warnings
from knot.diagnostics.reports import READ_ERRORS, Counts, Reporter
from knot.evidence.revisions import Note
from knot.graph.assertions import identity_bindings
from knot.graph.rdf import META, VOCAB, term_value, values
from knot.shared.storage import managed_path
from knot.shared.task_identity import declares_task
from knot.shared.vocabulary import TYPES

if TYPE_CHECKING:
    from knot.diagnostics.graph_audit import GraphAudit, SetsById

GENERIC_NAMES = {'result', 'update', 'meeting', 'question', 'action', 'notes', 'untitled'}
NUMERIC_NAME = re.compile(r'[+-]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?')
CONTEXT_NAME = re.compile(
    r'^(?:built|reviewed|completed|delivered|implemented|selected|improved|resolved|'
    r'achieved|updated|suitable candidate selected|successfully|the team|this|that|it)(?:\W|$)',
    re.IGNORECASE,
)


def _normalise(label: str) -> str:
    return ' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', label).casefold()))


def _name_issues(label: str) -> dict[str, str]:
    """Conservative review prompts, not rules for rejecting natural language or identity."""
    issues = {}
    normalised = _normalise(label)
    if NUMERIC_NAME.fullmatch(label.strip()):
        issues['numeric_entity_name'] = (
            'Numeric-only referent: confirm whether this is a title/identifier or an attribute value'
        )
    if normalised in GENERIC_NAMES | {'team', 'project', 'work', 'outcome', 'event', 'activity'}:
        issues['generic_entity_name'] = 'Name lacks a distinguishing subject or scope'
    if CONTEXT_NAME.search(label.strip()):
        issues['context_dependent_entity_name'] = (
            'Claim-like or deictic phrase: identify its subject, activity or reported outcome'
        )
    words = normalised.split()
    if len(words) >= 20 or (
        len(words) >= 10
        and (
            label.rstrip().endswith(('.', '!', '?'))
            or re.search(r'\b(is|are|was|were|has|have|will|should|can|could)\b', normalised)
        )
    ):
        issues['sentence_like_entity'] = (
            'Sentence-like name: consider a note/assertion or a concise referent name'
        )
    if len(re.split(r'\s*[;|]\s*|\s+/\s+', label)) >= 3:
        issues['compound_entity_candidate'] = (
            'Several listed subjects may be independent referents; inspect granularity without splitting automatically'
        )
    return issues


def name_warnings(label: str) -> list[dict[str, str]]:
    """Shared editorial prompts; a name cannot establish a referent's identity."""
    return [
        {'code': code, 'detail': detail, 'label': label}
        for code, detail in _name_issues(label).items()
    ]


@dataclass(frozen=True)
class NameAudit:
    bindings: dict[str, str]
    labels: SetsById
    types: SetsById
    current: dict[str, str]


def audit_semantics(
    root: Path, graph: GraphAudit, quotes_by_assertion: SetsById, counts: Counts, report: Reporter
) -> NameAudit:
    store, labels, types = graph.store, graph.labels, graph.types
    active_triples, endpoint_labels = graph.active_triples, graph.endpoint_labels
    bindings = {}
    try:
        bindings = {a.value: b.value for a, b in identity_bindings(store).items()}
    except READ_ERRORS as error:
        report('errors', 'invalid_identity_bindings', 'identity', error)
    accepted: dict[str, list[str]] = defaultdict(list)
    for quad in store.quads_for_pattern(None, NamedNode(VOCAB + 'sourceEntity'), None, META):
        if NamedNode(VOCAB + 'Accepted') in values(
            store, term_value(quad.subject), VOCAB + 'reviewStatus'
        ):
            accepted[term_value(quad.object)].append(term_value(quad.subject))
    for source, records in sorted(accepted.items()):
        if len(records) > 1:
            report(
                'warnings',
                'duplicate_identity_bindings',
                source,
                'Multiple accepted identity records target this source; inspect without merging',
                bindings=sorted(records),
            )
    canonical_labels: SetsById = defaultdict(set)
    canonical_types: SetsById = defaultdict(set)
    for entity, names in labels.items():
        canonical_labels[bindings.get(entity, entity)].update(names)
    for entity, kinds in types.items():
        canonical_types[bindings.get(entity, entity)].update(kinds)
    semantic_counts: Counter[str] = Counter()
    semantic_metrics = {
        'decision_subject_needs_review': 'active_nonactor_claims',
        'actor_subject_needs_review': 'active_nonactor_claims',
        'decision_about_subject_needs_review': 'active_decision_about_type_warnings',
        'self_relationship_needs_review': 'active_projected_self_links',
        'claim_qualification_needs_review': 'active_qualification_warnings',
        'relationship_object_type_needs_review': 'active_relationship_object_type_warnings',
        'literal_entity_relation': 'active_literal_relation_warnings',
    }
    for assertion, triple in active_triples:
        subject = bindings.get(term_value(triple.subject), term_value(triple.subject))
        obj = (
            bindings.get(term_value(triple.object), term_value(triple.object))
            if isinstance(triple.object, NamedNode)
            else None
        )
        object_labels = [v.value for v in values(store, assertion, VOCAB + 'objectLabel')]
        for warning in relationship_warnings(
            triple.predicate.value,
            canonical_types[subject],
            object_types=canonical_types[obj] if obj else (),
            quotes=quotes_by_assertion[assertion],
            object_label=' '.join(object_labels),
            subject=subject,
            object=triple.object if isinstance(triple.object, Literal) else obj,
        ):
            code = warning.pop('code')
            detail = warning.pop('detail')
            if code == 'self_relationship_needs_review':
                warning['entity'] = subject
            if code == 'decision_about_subject_needs_review':
                warning.pop('predicate', None)  # Preserve finding identity in older audit reports.
            semantic_counts[semantic_metrics[code]] += 1
            report('warnings', code, assertion, detail, **warning)
    for key in sorted(set(semantic_metrics.values())):
        counts[key] = semantic_counts[key]
    profile_path = managed_path(root, 'curation/entity-labels.json')
    current_labels = {
        entity: sorted(names)[0] for entity, names in canonical_labels.items() if names
    }
    # The first current assertion label is the default display; an accepted identity
    # projection and verified preferred name take precedence over historical aliases.
    for entity, label in reversed(endpoint_labels):
        current_labels[bindings.get(entity, entity)] = label
    display_records = [
        {'subject': {'id': entity, 'label': label}, 'object': {'id': entity, 'label': label}}
        for entity, label in sorted(current_labels.items())
    ]
    try:
        display_records, canonical_labels = apply_entity_labels(
            root, store, display_records, canonical_labels
        )
        current_labels = {r['subject']['id']: r['subject']['label'] for r in display_records}
        if profile_path.exists():
            for profile in json.loads(profile_path.read_text())['profiles']:
                if bindings.get(profile['entity'], profile['entity']) not in canonical_labels:
                    report(
                        'warnings',
                        'unknown_label_profile_entity',
                        profile['entity'],
                        'Display profile has no visible existing entity; it cannot create an identity',
                    )
    except READ_ERRORS as error:
        report('errors', 'invalid_entity_labels', 'curation/entity-labels.json', error)
    return NameAudit(bindings, canonical_labels, canonical_types, current_labels)


def audit_names(
    graph: GraphAudit, notes: list[Note], names: NameAudit, counts: Counts, report: Reporter
) -> None:
    bindings, canonical_labels = names.bindings, names.labels
    canonical_types, current_labels = names.types, names.current
    # The raw TriG audit deliberately excludes the disposable native-note
    # projection. Current, verified note declarations are nevertheless valid
    # entity types for diagnostics. Do not use historical/withdrawn declarations
    # or invent an RDF assertion or identity binding to fill the gap.
    for saved in notes:
        for declared in (saved.get('navigation') or {}).get('declarations', []):
            entity = bindings.get(declared['id'], declared['id'])
            canonical_types[entity].add(VOCAB + declared['type'])
            if declares_task(saved, declared):
                canonical_types[entity].add(VOCAB + 'Task')
            canonical_labels.setdefault(entity, set()).add(declared['label'])
            current_labels.setdefault(entity, declared['label'])
    endpoints, literal_counts = graph.endpoints, graph.literal_counts
    collisions: SetsById = defaultdict(set)
    for entity, aliases in sorted(canonical_labels.items()):
        for label in sorted(aliases):
            normalised = _normalise(label)
            if not normalised or normalised in GENERIC_NAMES or label.startswith('urn:'):
                report(
                    'warnings',
                    'low_quality_entity_name',
                    entity,
                    label or 'Empty entity name',
                    label=label or 'Empty entity name',
                )
            if normalised:
                collisions[normalised].add(entity)
    for name, entities in sorted(collisions.items()):
        if len(entities) > 1:
            report(
                'warnings',
                'label_collision',
                name,
                'Shared current or historical names are search collisions, not identity equivalence',
                entities=sorted(entities),
            )
    entity_types = {VOCAB + kind for kind in TYPES - {'Entity'}} | {
        VOCAB + 'Competency',
        VOCAB + 'MasteryCriterion',
        VOCAB + 'Note',
    }
    canonical_endpoints = {bindings.get(e, e) for e in endpoints}
    # Source documents and independent notes need not become named knowledge entities.
    entity_referents = canonical_endpoints | {
        entity
        for entity, kinds in canonical_types.items()
        if kinds & ((entity_types - {VOCAB + 'Document', VOCAB + 'Note'}) | {VOCAB + 'Entity'})
    }
    current_collisions: SetsById = defaultdict(set)
    name_issues: SetsById = defaultdict(set)
    for entity in sorted(entity_referents):
        if not canonical_labels.get(entity):
            report('warnings', 'missing_entity_name', entity, 'No human-readable label found')
        if entity in canonical_endpoints and not canonical_types[entity] & entity_types:
            report('warnings', 'untyped_endpoint', entity, 'No specific entity type found')
        current_label = current_labels.get(entity)
        if current_label is None:
            continue
        normalised = _normalise(current_label)
        if normalised:
            current_collisions[normalised].add(entity)
        for code, detail in _name_issues(current_label).items():
            name_issues[code].add(entity)
            report('warnings', code, entity, detail, label=current_label)
    duplicate_groups = [ids for ids in current_collisions.values() if len(ids) > 1]
    for name, entities in sorted(current_collisions.items()):
        if len(entities) > 1:
            report(
                'warnings',
                'current_name_collision',
                name,
                'Distinct canonical identities share a current display name; confirm scope before any merge',
                entities=sorted(entities),
            )
    # Node counts use one current preferred name per canonical referent. Literal
    # counts are assertion occurrences (including history), not distinct values/entities.
    counts['current_name_nodes_audited'] = len(entity_referents & current_labels.keys())
    for key, code in (
        ('current_numeric_name_nodes', 'numeric_entity_name'),
        ('current_generic_name_nodes', 'generic_entity_name'),
        ('current_context_dependent_name_nodes', 'context_dependent_entity_name'),
    ):
        counts[key] = len(name_issues[code])
    counts['current_granularity_candidate_nodes'] = len(
        name_issues['sentence_like_entity'] | name_issues['compound_entity_candidate']
    )
    counts['current_name_duplicate_groups'] = len(duplicate_groups)
    counts['current_name_duplicate_nodes'] = sum(map(len, duplicate_groups))
    for key in (
        'literal_occurrences',
        'numeric_literal_occurrences',
        'active_literal_occurrences',
        'active_numeric_literal_occurrences',
    ):
        counts[key] = literal_counts[key]
    # Labels include documents, frameworks and other RDF resources; these are not
    # equivalent to an inventory of personal entities or substantive graph endpoints.
    counts['labelled_resources'] = len(canonical_labels)
    counts['domain_endpoints'] = len(canonical_endpoints)
    counts['labelled_or_typed_resources'] = len(set(canonical_labels) | entity_referents)

"""Read the pending imported entity matches and their existing assertion citations."""

from __future__ import annotations

from collections import defaultdict

from pyoxigraph import NamedNode, Store

from knot.graph.knowledge import Record
from knot.graph.rdf import BASE, META, VOCAB, one, term_value


def approved_history(claim: Record) -> Record:
    """Keep historical labels and source identities separate from the displayed endpoints."""
    subject, obj = claim['subject'], claim['object']
    return {
        'id': claim['id'],
        'subject': subject.get('original_id', subject['id']),
        'object': obj.get('original_id', obj['id']),
        'predicate': claim['predicate'],
        'display_subject': subject['id'],
        'display_object': None if obj['literal'] else obj['id'],
        'subject_label': subject.get('original_label', subject['label']),
        'object_label': obj.get('original_label', obj['label']),
        'status': VOCAB + 'Accepted',
        'lifecycle': VOCAB + claim['lifecycle'],
        'origin': VOCAB + claim['origin'],
        'rationale': claim['rationale'],
        'evidence': claim['evidence'],
    }


def resolved_names(
    claims: dict[str, Record],
    entities: dict[str, Record],
    preferred: dict[str, str],
    bindings: dict[str, str],
) -> None:
    """An accepted alias must not displace the name on the chosen record."""
    if not bindings:
        return
    targets = set(bindings.values()) & entities.keys()
    original_names = {}
    occurrences = []
    for claim in claims.values():
        for end in ('subject', 'object'):
            term = claim[end]
            if term.get('literal') or term['id'] not in targets:
                continue
            if 'original_id' in term:
                occurrences.append(term)
            else:
                original_names.setdefault(term['id'], term['label'])
    for key in targets:
        record = entities[key]
        declared = record.get('declaration', {})
        # A declaration for the source occurrence may itself have been projected.
        name = declared.get('label') if declared.get('id') == key else None
        record['title'] = preferred.get(key) or name or original_names.get(key) or record['title']
    for term in occurrences:
        term.setdefault('original_label', term['label'])
        term['label'] = entities[term['id']]['title']


def pending_identities(
    store: Store, claims: dict[str, Record], history: dict[str, Record]
) -> dict[str, Record]:
    """An unreviewed classification or a shared name is never an identity proposal."""
    candidates = {}
    for quad in store.quads_for_pattern(None, NamedNode(VOCAB + 'sourceEntity'), None, META):
        key = term_value(quad.subject)
        if not key.startswith(BASE + 'identity-proposal:'):
            continue
        if one(store, key, VOCAB + 'reviewStatus').value != VOCAB + 'Unreviewed':
            continue
        candidates[key] = {
            'id': key,
            'source': term_value(quad.object),
            **{
                field: one(store, key, VOCAB + predicate).value
                for field, predicate in (
                    ('label', 'sourceLabel'),
                    ('entity', 'entity'),
                    ('revision', 'revision'),
                    ('rationale', 'rationale'),
                )
            },
        }
    if not candidates:
        return {}
    mentions: dict[tuple[str, str], list[str]] = defaultdict(list)
    for claim in claims.values():
        for end in ('subject', 'object'):
            term = claim[end]
            if term.get('literal'):
                continue
            source = term.get('original_id', term['id'])
            for revision in {p['revision'] for p in claim['evidence']}:
                mentions[source, revision].append(claim['id'])
    # Rejecting or superseding a claim does not decide the identity of its mentions.
    for key, claim in history.items():
        if key in claims:
            continue
        for end in ('subject', 'object'):
            if claim['display_' + end] is not None:
                for revision in {p['revision'] for p in claim['evidence']}:
                    mentions[claim[end], revision].append(key)
    for item in candidates.values():
        item['claims'] = list(dict.fromkeys(mentions[item['source'], item['revision']]))
    return dict(sorted(candidates.items()))

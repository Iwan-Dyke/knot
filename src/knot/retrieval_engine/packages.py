"""Assemble graph paths, source matches and their required qualifications."""

from __future__ import annotations

import copy
from collections import defaultdict
from typing import Any

from pyoxigraph import Store

from knot.graph.knowledge import Record
from knot.graph.rdf import DERIVED, VOCAB, values
from knot.retrieval_engine.context import Labels
from knot.retrieval_engine.evidence import _Evidence
from knot.retrieval_engine.graph import _include_assertion
from knot.retrieval_engine.response import Envelope, _citation_failure
from knot.retrieval_engine.selection import QUALIFICATION, Package

type Candidate = dict[str, Any]
type _AccountSpans = dict[tuple[str, ...], dict[tuple[int, int, str], Record]]
type _Definition = tuple[str, str, str]


def _add_qualifications(
    envelope: Envelope,
    candidate: Candidate,
    candidates: list[Candidate],
    envelopes: list[Envelope | None],
    definitions: set[_Definition],
) -> None:
    """Keep the smallest qualifying unit for each supported citation."""
    terminal = envelope['assertions'][candidate['path'][-1]['assertion']]
    contexts: dict[str, tuple[Candidate, Envelope]] = {}
    for other, context in zip(candidates, envelopes):
        if other['channel'] != 'text' or context is None:
            continue
        source = other['citation']
        start = int(source['locator']['characterOffset'])
        quote = other['quote']
        supported = [
            eid
            for eid in terminal['sources']
            if (
                envelope['sources'][eid]['revision'] == source['revision']
                and envelope['sources'][eid]['locator'].get('characterOffset') is not None
                and start <= int(envelope['sources'][eid]['locator']['characterOffset'])
                and int(envelope['sources'][eid]['locator']['characterOffset'])
                + len(envelope['passages'][envelope['sources'][eid]['passage']])
                <= start + len(quote)
                # A matching reviewed criterion pin defines the target; a cue
                # elsewhere in its whole framework is not project context.
                # Keep the pin and any smaller qualifying source unit intact.
                and not (
                    terminal['predicate'] in {VOCAB + 'supports', VOCAB + 'demonstrates'}
                    and source['locator'].get('document_complete')
                    and (
                        terminal['object'],
                        source['revision'],
                        envelope['passages'][envelope['sources'][eid]['passage']],
                    )
                    in definitions
                )
            )
        ]
        covered = [
            (
                int(s['locator']['characterOffset']),
                int(s['locator']['characterOffset']) + len(envelope['passages'][s['passage']]),
            )
            for s in envelope['sources'].values()
            if s['revision'] == source['revision']
            and s['locator'].get('characterOffset') is not None
        ]
        if (
            supported
            and QUALIFICATION.search(quote)
            and not any(a <= start and start + len(quote) <= b for a, b in covered)
        ):
            for eid in supported:
                previous = contexts.get(eid)
                if previous is None or (len(quote), other['id']) < (
                    len(previous[0]['quote']),
                    previous[0]['id'],
                ):
                    contexts[eid] = (other, context)
    chosen = {other['id']: (other, context) for other, context in contexts.values()}
    for other, context in chosen.values():
        eid = other['id']
        pid = 'p' + str(len(envelope['passages']) + 1)
        envelope['passages'][pid] = other['quote']
        envelope['sources'][eid] = {**context['sources'][eid], 'passage': pid}
        envelope['source_context'].update(context['source_context'])
        envelope['matches'][0].setdefault('context_sources', {}).update(
            copy.deepcopy(context['source_context'])
        )
        envelope['matches'][0]['context_reason'] = 'SameSourceUnitQualificationCue'


def _add_text_match(trial: Envelope, candidate: Candidate, account_spans: _AccountSpans) -> None:
    eid = candidate['id']
    trial['passages']['p1'] = candidate['quote']
    trial['sources'][eid] = {**candidate['citation'], 'passage': 'p1'}
    trial['source_context'][eid] = {
        'claim_review': None,
        'entity_link': 'AuthorDeclaredNavigation'
        if candidate['seed_context'] == 'NoteEntityAssociation'
        else 'LexicalOnly',
        'seed_context': candidate['seed_context'],
    }
    citation = candidate['citation']
    source = tuple(citation[key] for key in ('revision', 'sha256', 'text_sha256'))
    start = int(citation['locator']['characterOffset'])
    end = start + len(candidate['quote'])
    accounts = {
        span['context']['id']: span['context']
        for span in account_spans[source].values()
        if (start <= span['start'] and span['end'] <= end)
        or (span['start'] <= start and end <= span['end'])
    }
    if accounts:
        trial['source_context'][eid]['evidence_accounts'] = copy.deepcopy(list(accounts.values()))
    trial['matches'].append({'channel': 'text', 'source': eid, 'ranking': candidate['ranking']})


def _packages(
    base: Envelope,
    candidates: list[Candidate],
    records: list[Record],
    store: Store,
    original: Store,
    labels: Labels,
    types: dict[str, set[str]],
    evidence: _Evidence,
) -> list[Package]:
    """Prepare each complete path once; selection never re-reads graph evidence."""
    by_id = {record['id']: record for record in records}
    definitions = {
        (record['subject']['id'], revision.value, quote.value)
        for record in records
        if record['framework']
        and record['status'] == 'Accepted'
        and record['predicate'] == 'http://www.w3.org/2004/02/skos/core#definition'
        for eid in values(store, record['id'], DERIVED)
        for revision in values(store, eid.value, VOCAB + 'revision')
        for quote in values(store, eid.value, VOCAB + 'quote')
    }
    account_spans: _AccountSpans = defaultdict(dict)
    for record in records:
        for span in record.get('_evidence_account_spans', []):
            source = tuple(span[key] for key in ('revision', 'sha256', 'text_sha256'))
            account_spans[source][(span['start'], span['end'], span['context']['id'])] = span
    envelopes: list[Envelope | None] = []
    for candidate in candidates:
        trial = copy.deepcopy(base)
        if candidate['channel'] == 'graph':
            try:
                for step in candidate['path']:
                    _include_assertion(
                        trial, by_id[step['assertion']], store, original, labels, types, evidence
                    )
            except (ValueError, UnicodeError) as error:
                _citation_failure(base, error)
                envelopes.append(None)
                continue
            trial['paths'].append(candidate['path'])
            trial['matches'].append(
                {'channel': 'graph', 'path': 0, 'ranking': candidate['ranking']}
            )
        else:
            _add_text_match(trial, candidate, account_spans)
        if 'fusion_score' in candidate:
            trial['matches'][0]['fusion_score'] = candidate['fusion_score']
        # Older assertions sometimes lack numeric locators. Only a unique verified
        # occurrence may supply one for storage sharing; ambiguity remains intact.
        for source in trial['sources'].values():
            if 'characterOffset' not in source['locator']:
                quote = trial['passages'][source['passage']]
                text, _ = evidence.revision(source['revision'])
                if text.count(quote) == 1:
                    source['locator'] = {
                        **source['locator'],
                        'characterOffset': str(text.index(quote)),
                    }
        envelopes.append(trial)
    maximum = (
        max((c.get('fusion_score', c['ranking']['score']) for c in candidates), default=1) or 1
    )
    packages: list[Package] = []
    for index, (candidate, envelope) in enumerate(zip(candidates, envelopes)):
        if envelope is None:
            continue
        if candidate['channel'] == 'graph':
            _add_qualifications(envelope, candidate, candidates, envelopes, definitions)
        packages.append(
            {
                'envelope': envelope,
                'relevance': candidate.get('fusion_score', candidate['ranking']['score']) / maximum,
                'terms': candidate['ranking']['matched'],
                'key': str(index),
                'handle': candidate.get('id') or candidate['path'][-1]['assertion'],
            }
        )
    return packages

"""Question-aware selection of existing graph paths and verified source sections."""

from __future__ import annotations

import heapq
import re
from collections import defaultdict
from collections.abc import Collection
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, overload

from pyoxigraph import NamedNode, Store

from knot.evidence.pins import Citation
from knot.evidence.reader import EvidenceReader
from knot.graph.knowledge import Record
from knot.graph.rdf import DERIVED, META, RDF_TYPE, VOCAB, term_value, values
from knot.retrieval_engine.context import Prepared, _prepare
from knot.retrieval_engine.graph import _iri
from knot.retrieval_engine.packages import Candidate
from knot.retrieval_engine.packages import _packages as _packages
from knot.retrieval_engine.policy import FRAMEWORK, GENERIC, Policy
from knot.retrieval_engine.ranking import CONCEPTS as CONCEPTS
from knot.retrieval_engine.ranking import INTENTS as INTENTS
from knot.retrieval_engine.ranking import NORMAL as NORMAL
from knot.retrieval_engine.ranking import STOP as STOP
from knot.retrieval_engine.ranking import Score
from knot.retrieval_engine.ranking import _Question as _Question
from knot.retrieval_engine.ranking import tokens as tokens
from knot.retrieval_engine.response import Envelope, _envelope, _measure
from knot.retrieval_engine.response import _citation_failure as _failure
from knot.retrieval_engine.response import _omit as _omit
from knot.retrieval_engine.sections import (
    Section,
    SeedSpans,
    _text_revisions,
    _text_sections,
    _TextSearch,
    _verified_text,
)
from knot.retrieval_engine.sections import _sections as _sections
from knot.retrieval_engine.selection import QUALIFICATION, Package, _select
from knot.retrieval_engine.source_selection import SourceUnit
from knot.shared.generation import consistent_read
from knot.shared.storage import digest
from knot.shared.vocabulary import local_name

if TYPE_CHECKING:
    from knot.interfaces.access import AccessScope


type _Collection = tuple[Envelope, list[Package], dict[str, float]]
type _Edge = tuple[str, Record, str, Record]


@dataclass(frozen=True)
class Limits:
    max_source_revisions: int = 64
    max_source_sections: int = 1024
    max_candidates: int = 128
    max_revision_previews: int = 256
    max_preview_bytes: int = 8192

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            if type(value) is not int or value < 1:
                raise ValueError(f'{key} must be a positive integer')


def _candidate_order(candidate: Candidate) -> tuple[bool, bool, float, int, str]:
    path = candidate.get('path', [])
    return (
        not candidate['ranking'].get('subject_match', True),
        not candidate['ranking'].get('direct_relation_match', False),
        -candidate['ranking']['score'],
        len(path),
        str(path) if path else candidate['id'],
    )


def _keep(candidates: list[Candidate], candidate: Candidate, cap: int, result: Envelope) -> None:
    candidates.append(candidate)
    candidates.sort(key=_candidate_order)
    if len(candidates) > cap:
        candidates.pop()
        _omit(result, 'candidates')


def _requested_support(record: Record, terms: set[str]) -> bool:
    return bool(
        terms & {'support', 'supports', 'demonstrate', 'demonstrates'}
        and record['predicate'] in {VOCAB + 'supports', VOCAB + 'demonstrates'}
    )


def _direct_candidates(
    records: list[Record],
    scores: dict[str, Score],
    scorer: _Question,
    evidence: EvidenceReader,
    store: Store,
    policy: Policy,
    cap: int,
    result: Envelope,
) -> list[Candidate]:
    """Search existing one-hop claims without guessing an entity or traversing a hub."""
    predicates = {_iri(p) for p in policy.outgoing} - {VOCAB + 'relatedTo'}
    ranked = sorted(
        (
            record
            for record in records
            if not record['framework']
            and record['predicate'] in predicates
            and scores[record['id']]['label_terms']
            and scores[record['id']].get('subject_match', True)
        ),
        key=lambda record: (
            not _requested_support(record, scorer.terms),
            -scores[record['id']]['score'],
            record['id'],
        ),
    )
    if len(ranked) > cap:
        _omit(result, 'candidates', len(ranked) - cap)
    candidates: list[Candidate] = []
    for record in ranked[:cap]:
        aid = record['id']
        try:
            eids = values(store, aid, DERIVED)
            if not eids:
                raise ValueError('MissingEvidence')
            for eid in sorted(eids, key=lambda value: value.value):
                evidence.citation(eid.value)
        except (ValueError, UnicodeError) as error:
            _failure(result, error)
            continue
        candidates.append(
            {
                'channel': 'graph',
                'path': [{'assertion': aid, 'direction': 'outgoing'}],
                'ranking': scores[aid],
            }
        )
    return candidates


def _graph_candidates(
    seed: str,
    adjacency: dict[str, list[_Edge]],
    scores: dict[str, Score],
    types: dict[str, set[str]],
    evidence: EvidenceReader,
    store: Store,
    policy: Policy,
    cap: int,
    result: Envelope,
) -> list[Candidate]:
    def hub(entity: str) -> bool:
        return bool(types[entity] & GENERIC)

    # Bounded dynamic lookahead over the already eligible index. Generic nodes
    # never propagate routing scores; actual expansion still verifies every hop.
    lookahead: list[dict[str, float]] = [{entity: 0 for entity in adjacency}]
    for _ in range(min(policy.max_depth, policy.max_expanded)):
        previous = lookahead[-1]
        lookahead.append(
            {
                entity: max(
                    (
                        previous.get(edge[3]['id'], 0)
                        if edge[1]['predicate'] == VOCAB + 'relatedTo'
                        else scores[edge[0]]['score']
                        for edge in edges
                    ),
                    default=0,
                )
                for entity, edges in adjacency.items()
                if not hub(entity)
            }
        )

    def priority(edge: _Edge, remaining: int) -> tuple[float, float, str, str]:
        aid, record, direction, endpoint = edge
        ahead = lookahead[min(remaining, len(lookahead) - 1)].get(endpoint['id'], 0)
        score = ahead if record['predicate'] == VOCAB + 'relatedTo' else scores[aid]['score']
        return (-score, -scores[aid]['score'], aid, direction)

    queue: list[tuple[int, float, str, list[dict[str, str]]]] = [(0, 0, seed, [])]
    scheduled = {seed}
    candidates: list[Candidate] = []
    while queue:
        if result['usage']['expanded'] >= policy.max_expanded:
            _omit(result, 'expanded', len(queue))
            break
        depth, _, entity, path = heapq.heappop(queue)
        if hub(entity) and entity != seed:
            result['omissions']['hubs'] += 1
            result['omissions']['further_unknown'] = True
            continue
        result['usage']['expanded'] += 1
        used = {s['assertion'] for s in path}
        remaining = max(0, policy.max_depth - depth - 1)
        edges = sorted(
            (e for e in adjacency[entity] if e[0] not in used),
            key=lambda edge: priority(edge, remaining),
        )
        if len(edges) > policy.hub_degree and not hub(entity):
            relevant = [edge for edge in edges if priority(edge, remaining)[0] < 0]
            if len(relevant) < len(edges):
                _omit(result, 'unranked_hub_edges', len(edges) - len(relevant))
            edges = relevant
        degree = (
            min(policy.max_degree, policy.seed_hub_degree) if hub(entity) else policy.max_degree
        )
        if len(edges) > degree:
            _omit(result, 'degree', len(edges) - degree)
        for edge in edges[:degree]:
            aid, record, direction, endpoint = edge
            try:
                eids = values(store, aid, DERIVED)
                if not eids:
                    raise ValueError('MissingEvidence')
                for eid in sorted(eids, key=lambda value: value.value):
                    evidence.citation(eid.value)
            except (ValueError, UnicodeError) as error:
                _failure(result, error)
                continue
            new_path = path + [{'assertion': aid, 'direction': direction}]
            if scores[aid]['score'] > 0 and record['predicate'] != VOCAB + 'relatedTo':
                _keep(
                    candidates,
                    {'channel': 'graph', 'path': new_path, 'ranking': scores[aid]},
                    cap,
                    result,
                )
            if endpoint.get('literal'):
                continue
            further = [e for e in adjacency[endpoint['id']] if e[0] not in used | {aid}]
            if not further:
                continue
            if len(new_path) >= policy.max_depth:
                _omit(result, 'depth')
            elif endpoint['id'] in scheduled:
                result['omissions']['alternate_routes'] += 1
            elif len(queue) >= policy.max_frontier:
                _omit(result, 'frontier')
            else:
                heapq.heappush(
                    queue, (depth + 1, priority(edge, remaining)[0], endpoint['id'], new_path)
                )
                scheduled.add(endpoint['id'])
                result['usage']['frontier_peak'] = max(result['usage']['frontier_peak'], len(queue))
    return candidates


def _score_text_sections(
    search: _TextSearch,
    sections: list[Section],
    alias_terms: list[set[str]],
    seed_spans: SeedSpans,
    requested_unit: SourceUnit | None,
) -> list[Candidate]:
    scorer, cap, result = search.scorer, search.cap, search.result
    candidates: list[Candidate] = []
    for quote, locator, citation, matched in sections:
        body = re.sub(r'^\s*(?:[#:*]|:PROPERTIES:|:END:).*$', '', quote, flags=re.M).strip()
        if not body:
            continue
        heading_labels = ' '.join(locator['heading_path'])
        if scorer.subjects or getattr(scorer, 'include_source_titles', False):
            heading_labels += ' ' + (citation.get('native_note', {}).get('title') or '')
        ranking = scorer.score(quote, labels=heading_labels)
        if requested_unit or (
            not scorer.terms and matched in ('DirectNote', 'NoteEntityAssociation')
        ):
            # An exact discovery selection requests this complete verified unit,
            # even if its wording differs from the follow-up question.
            ranking['score'] = max(1, ranking['score'])
        start = int(locator['characterOffset'])
        local = (
            any(
                terms
                <= tokens(
                    ' '.join(locator['heading_path']) if 'measurement' in scorer.intents else quote
                )
                for terms in alias_terms
            )
            or any(
                a < start + len(quote) and start < b for a, b in seed_spans[citation['revision']]
            )
            or citation['verification'] == 'StoredTranscription'
            or matched
            in ('DirectNote', 'NoteEntityAssociation', 'QuestionOnly', 'SelectedSourceRevision')
        )
        ranking['seed_locality'] = 'Section' if local else 'Document'
        if not local:
            ranking['score'] = round(ranking['score'] * 0.65, 6)
        if locator['evidence_role'] == 'interpretation':
            ranking['score'] = round(ranking['score'] * 0.5, 6)
        if re.search(
            r'evidence scores|self.assess|\*\*Claimed:|Target:.*Score:', quote, re.I
        ) and not (scorer.terms & {'score', 'scores', 'assessment', 'self'}):
            ranking['score'] = round(ranking['score'] * 0.5, 6)
            ranking['self_assessment_penalty'] = True
        if ranking['score'] <= 0:
            continue
        eid = 'urn:knot:source-context:' + digest(
            (citation['revision'] + '\0' + locator['characterOffset'] + '\0' + quote).encode()
        )
        locator['locatorKind'] = {
            'SourceText': 'source_line',
            'ExtractedText': 'extracted_line',
            'StoredTranscription': 'transcription_line',
            'NativeNote': 'source_line',
        }[citation['verification']]
        _keep(
            candidates,
            {
                'channel': 'text',
                'id': eid,
                'quote': quote,
                'citation': {**citation, 'locator': locator},
                'seed_context': matched or 'LabelTermsInSameDocument',
                'ranking': ranking,
            },
            cap,
            result,
        )
    return candidates


def _text_candidates(
    store: Store,
    records: list[Record],
    aliases: Collection[str],
    scorer: _Question,
    evidence: EvidenceReader,
    policy: Policy,
    limits: Limits,
    cap: int,
    result: Envelope,
    *,
    seed: str | None = None,
) -> list[Candidate]:
    if policy.accepted_only:
        result['omissions']['source_only_excluded'] = True
        return []
    search = _TextSearch(
        store, records, aliases, scorer, evidence, policy, limits, cap, result, seed
    )
    revisions, requested_unit, direct_source = _text_revisions(search)
    descriptors = {'account', 'framework', 'project'}
    alias_terms = [
        tokens(alias) - descriptors or tokens(alias) for alias in sorted(aliases) if tokens(alias)
    ]
    verified, matched_documents, seed_spans = _verified_text(
        search, revisions, alias_terms, direct_source
    )
    sections = _text_sections(search, verified, matched_documents, requested_unit)
    scorer.fit(quote for quote, _, _, _ in sections)
    if requested_unit and verified and not sections:
        raise ValueError('UnknownSourceUnit')
    return _score_text_sections(search, sections, alias_terms, seed_spans, requested_unit)


@consistent_read
def retrieve_ranked(
    root: str | Path,
    seed: str | None,
    question: str,
    policy: Policy,
    *,
    mode: str = 'graph',
    limits: Limits | None = None,
    scope: AccessScope | None = None,
    note_revision: str | None = None,
    definition_order: bool = False,
) -> Envelope:
    if (
        not isinstance(question, str)
        or not question.strip()
        or mode not in ('graph', 'text', 'hybrid')
    ):
        raise ValueError('Supply a nonempty question and graph, text or hybrid mode')
    limits = limits or Limits()
    prepared = _prepare(root, scope=scope, note_revision=note_revision)
    if seed is None and note_revision is not None:
        from knot.graph.rdf import one

        seed = one(prepared[0], note_revision, VOCAB + 'nativeNote').value
    if (
        mode == 'graph'
        and seed is not None
        and any(
            term_value(q.object) == seed
            for q in prepared[0].quads_for_pattern(
                None, NamedNode(VOCAB + 'nativeNote'), None, META
            )
        )
    ):
        mode = 'text'
    return _retrieve_ranked(
        root, seed, question, policy, mode, limits, prepared, definition_order=definition_order
    )


def _fuse(
    graph: list[Candidate],
    text: list[Candidate],
    store: Store,
    evidence: EvidenceReader,
    scorer: _Question,
) -> list[Candidate]:
    """Fuse ranks using existing relevance and exact same-revision support."""
    supports = []
    for candidate in graph:
        aid = candidate['path'][-1]['assertion']
        supports.append([evidence.citation(e.value) for e in values(store, aid, DERIVED)])

    def contains(candidate: Candidate, support: tuple[str, Citation]) -> bool:
        quote, source = support
        citation = candidate['citation']
        if citation['revision'] != source['revision']:
            return False
        offset = source['locator'].get('characterOffset')
        if offset is None:
            full_text, _ = evidence.revision(source['revision'])
            if full_text.count(quote) != 1:
                return False
            offset = full_text.index(quote)
        start = int(citation['locator']['characterOffset'])
        return start <= int(offset) and int(offset) + len(quote) <= start + len(candidate['quote'])

    def relevance(candidate: Candidate) -> float:
        ranking = candidate['ranking']
        # General replacement regressed small-budget reading/engineering cases.
        # Keep the established fusion outside the new, explicit question intent.
        if 'measurement' in scorer.intents:
            return ranking['score']
        return sum(scorer.weights.get(term, 1) for term in ranking['matched']) + 0.25 * len(
            ranking.get('concepts', [])
        )

    graph_relevance = [relevance(c) for c in graph]
    text_relevance = [relevance(c) for c in text]
    overlaps = []
    for g, support in enumerate(supports):
        for t, candidate in enumerate(text):
            if any(contains(candidate, source) for source in support):
                overlaps.append((g, t))
                # The package builder requires this qualifying unit with the
                # claim. Score that complete account, not just its short quote.
                if 'measurement' in scorer.intents and QUALIFICATION.search(candidate['quote']):
                    graph_relevance[g] = max(graph_relevance[g], text_relevance[t])
    strongest = max(graph_relevance + text_relevance, default=1) or 1
    graph_scores = [value / strongest / (60 + i) for i, value in enumerate(graph_relevance, 1)]
    text_scores = [value / strongest / (60 + i) for i, value in enumerate(text_relevance, 1)]
    graph_bonus, text_bonus = [0.0] * len(graph), [0.0] * len(text)
    for g, t in overlaps:
        graph_bonus[g] = max(graph_bonus[g], text_scores[t])
        text_bonus[t] = max(text_bonus[t], graph_scores[g])
    candidates = [
        {**candidate, 'fusion_score': round(score + bonus, 9)}
        for channel, scores, bonuses in (
            (graph, graph_scores, graph_bonus),
            (text, text_scores, text_bonus),
        )
        for candidate, score, bonus in zip(channel, scores, bonuses)
    ]
    # On equal supporting ranks, prefer the complete source context over the
    # isolated assertion quote. It may contain qualifications absent from RDF.
    return sorted(
        candidates, key=lambda c: (-c['fusion_score'], c['channel'] == 'graph', _candidate_order(c))
    )


@overload
def _retrieve_ranked(
    root: str | Path,
    seed: str | None,
    question: str,
    policy: Policy,
    mode: str,
    limits: Limits,
    prepared: Prepared,
    *,
    collect: Literal[False] = False,
    reader: EvidenceReader | None = None,
    definition_order: bool = False,
) -> Envelope: ...


@overload
def _retrieve_ranked(
    root: str | Path,
    seed: str | None,
    question: str,
    policy: Policy,
    mode: str,
    limits: Limits,
    prepared: Prepared,
    *,
    collect: Literal[True],
    reader: EvidenceReader | None = None,
    definition_order: bool = False,
) -> _Collection: ...


def _retrieve_ranked(
    root: str | Path,
    seed: str | None,
    question: str,
    policy: Policy,
    mode: str,
    limits: Limits,
    prepared: Prepared,
    *,
    collect: bool = False,
    reader: EvidenceReader | None = None,
    definition_order: bool = False,
) -> Envelope | _Collection:
    if type(definition_order) is not bool or (
        definition_order and (seed is not None or not question or mode == 'graph')
    ):
        raise ValueError('Definition ordering requires question-only text or hybrid retrieval')
    store, original, records, labels = prepared
    from knot.retrieval_engine.source_selection import source_unit

    unit = source_unit(seed)
    source_seed = unit[0] if unit else seed
    if seed is not None and seed not in labels:
        if (
            ':' in seed
            and not seed.startswith('urn:knot:note-revision:')
            and source_seed is not None
            and values(store, source_seed, VOCAB + 'snapshotPath')
        ):
            mode = 'text'
        else:
            raise ValueError('Select an active canonical IRI using lookup first')
    scorer = _Question(
        question,
        labels.get(seed, []) if seed is not None else [],
        constrain_subject=seed is None and not definition_order,
    )
    evidence = reader or EvidenceReader(root, store, max_revisions=limits.max_source_revisions)
    types: defaultdict[str, set[str]] = defaultdict(set)
    adjacency: defaultdict[str, list[_Edge]] = defaultdict(list)
    outgoing = list(policy.outgoing) + (list(FRAMEWORK) if policy.include_frameworks else [])
    incoming = list(policy.incoming)
    scores = {}

    def record_labels(record: Record) -> str:
        names = [record[end]['label'] for end in ('subject', 'object')]
        if scorer.subjects:
            names.extend(
                name
                for end in ('subject', 'object')
                for name in sorted(labels.get(record[end]['id'], []))
            )
        return ' '.join(names)

    eligible = [
        record
        for record in records
        if not (
            (record['framework'] and not policy.include_frameworks)
            or (policy.accepted_only and record['status'] != 'Accepted')
        )
    ]
    scorer.fit(' '.join(e['quote'] for e in record['evidence']) for record in eligible)
    for record in records:
        for end in ('subject', 'object'):
            entity = record[end]
            if not entity.get('literal'):
                types[entity['id']].update(entity['types'])
                types[entity['id']].update(
                    local_name(t.value) for t in values(store, entity['id'], RDF_TYPE)
                )
        if (record['framework'] and not policy.include_frameworks) or (
            policy.accepted_only and record['status'] != 'Accepted'
        ):
            continue
        aid = record['id']
        scores[aid] = scorer.score(
            ' '.join(e['quote'] for e in record['evidence']),
            labels=record_labels(record),
            predicate=record['predicate'],
        )
        for direction, predicates, start, end in [
            ('outgoing', outgoing, 'subject', 'object'),
            ('incoming', incoming, 'object', 'subject'),
        ]:
            if not record[start].get('literal') and record['predicate'] in map(_iri, predicates):
                adjacency[record[start]['id']].append((aid, record, direction, record[end]))
    result = _envelope(seed, policy, outgoing, incoming)
    result.update(
        {
            'question': question,
            'mode': mode,
            'matches': [],
            'source_context': {},
            'ranking': {
                'method': 'lexical-intent-v2',
                'terms': sorted(scorer.terms),
                'intents': scorer.intents,
                'fusion': 'not applied: shared lexical scores'
                if seed is None
                else 'reciprocal-rank with source overlap; text first on ties',
                'source_limits': {
                    k: v
                    for k, v in asdict(limits).items()
                    if k not in ('max_revision_previews', 'max_preview_bytes')
                },
            },
        }
    )
    result['omissions']['source_only_excluded'] = policy.accepted_only and mode != 'graph'
    if scorer.subjects:
        result['subject_constraint'] = {
            'mentions': scorer.subjects,
            'match': 'any_case_insensitive_literal',
            'absence_not_established': True,
        }
    result['usage'].update({'source_revisions': 0, 'source_sections': 0, 'candidates': 0})
    if mode == 'text' or seed is None:
        result['usage']['frontier_peak'] = 0
    if _measure(result) > policy.max_chars:
        raise ValueError('Budget too small for a valid question response envelope')
    graph_cap = limits.max_candidates if mode == 'graph' else max(1, limits.max_candidates // 2)
    graph = (
        _graph_candidates(
            seed, adjacency, scores, types, evidence, store, policy, graph_cap, result
        )
        if mode != 'text' and seed is not None
        else []
    )
    if seed is None and mode == 'hybrid' and not definition_order:
        graph = _direct_candidates(
            eligible, scores, scorer, evidence, store, policy, graph_cap, result
        )
    text = (
        _text_candidates(
            store,
            records,
            labels.get(seed, []) if seed is not None else [],
            scorer,
            evidence,
            policy,
            limits,
            limits.max_candidates - len(graph),
            result,
            seed=seed,
        )
        if mode != 'graph'
        else []
    )
    result['usage']['candidates'] = len(graph) + len(text)
    if seed is None and graph:
        # Text scoring fits its verified section corpus. Rescore direct claims with
        # those same weights; preserve focused text relevance instead of rank fusion.
        by_id = {record['id']: record for record in eligible}
        for candidate in graph:
            record = by_id[candidate['path'][0]['assertion']]
            candidate['ranking'] = scorer.score(
                ' '.join(e['quote'] for e in record['evidence']),
                labels=record_labels(record),
                predicate=record['predicate'],
            )
            # A question explicitly seeking support should see matching recorded
            # support before general topic passages. This is relevance, not acceptance.
            candidate['ranking']['direct_relation_match'] = _requested_support(record, scorer.terms)
    candidates = (
        _fuse(graph, text, store, evidence, scorer)
        if mode == 'hybrid' and seed is not None
        else sorted(graph + text, key=_candidate_order)
    )
    packages = _packages(result, candidates, records, store, original, labels, types, evidence)
    if scorer.subjects:
        # Assemble required qualifications first, including context without the name.
        packages = [
            p for p in packages if p['envelope']['matches'][0]['ranking'].get('subject_match')
        ]
    result['usage']['source_revisions'] = len(evidence.attempted)
    for package in packages:
        package['envelope']['usage']['source_revisions'] = len(evidence.attempted)
    if collect:
        return result, packages, scorer.weights
    if definition_order:
        from knot.retrieval_engine.definition_order import reorder

        packages, _ = reorder(packages, question)
    strategy = 'relevance_first' if seed is None else 'density'
    if seed is None and any(c['ranking'].get('direct_relation_match') for c in candidates):
        strategy = 'rank'
    return _select(result, packages, policy, scorer.weights, strategy=strategy)

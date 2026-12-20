"""Observe candidate retention and packing with synthetic source judgements."""

from __future__ import annotations

import hashlib
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING
from unittest.mock import patch

from pyoxigraph import Store

from knot.diagnostics import benchmark
from knot.graph.rdf import DERIVED, values
from knot.retrieval_engine import search
from knot.retrieval_engine.evidence import _Evidence
from knot.retrieval_engine.policy import Policy

if TYPE_CHECKING:
    from knot.graph.knowledge import Record
    from knot.retrieval_engine.context import Prepared
    from knot.retrieval_engine.evidence import Citation
    from knot.retrieval_engine.packages import Candidate
    from knot.retrieval_engine.response import Envelope

    type _CitationCache = dict[str, list[tuple[str, Citation]]]


def covered(
    store: Store,
    candidate: Candidate,
    reader: _Evidence,
    cache: _CitationCache,
    labels: list[Record],
) -> set[int]:
    if candidate['channel'] == 'text':
        sources = [(candidate['quote'], candidate['citation'])]
    else:
        sources = []
        for step in candidate['path']:
            aid = step['assertion']
            if aid not in cache:
                cache[aid] = [reader.citation(e.value) for e in values(store, aid, DERIVED)]
            sources.extend(cache[aid])
    hits = set()
    for quote, source in sources:
        offset = source.get('locator', {}).get('characterOffset')
        if offset is None:
            text, _ = reader.revision(source['revision'])
            offset = text.index(quote) if text.count(quote) == 1 else None
        if offset is None:
            continue
        offset = int(offset)
        for i, label in enumerate(labels):
            if (
                source['text_path'] == label['path']
                and source['text_sha256'] == label['sha256']
                and offset <= label['character_offset']
                and label['character_offset'] + len(label['quote']) <= offset + len(quote)
            ):
                hits.add(i)
    return hits


def evaluate(
    root: str | Path, manifest: Record, *, runs: int = 3, max_chars: int = 12000
) -> Record:
    root = Path(root)
    original_keep, original_retrieve = search._keep, benchmark._retrieve_ranked
    diagnostics: dict[tuple[str, str], Record] = {}
    timings: dict[tuple[str, str], list[float]] = {}
    observed: list[tuple[Candidate, list[Candidate]]] = []

    def observe(
        candidates: list[Candidate], candidate: Candidate, cap: int, result: Envelope
    ) -> None:
        observed.append((candidate, candidates))
        return original_keep(candidates, candidate, cap, result)

    def retrieve(
        root: Path,
        seed: str | None,
        question: str,
        policy: Policy,
        mode: str,
        limits: search.Limits,
        prepared: Prepared,
    ) -> Envelope:
        observed.clear()
        started = perf_counter()
        result = original_retrieve(root, seed, question, policy, mode, limits, prepared)
        timings.setdefault((question, mode), []).append((perf_counter() - started) * 1000)
        store = prepared[0]
        reader = _Evidence(root, store)
        cache: _CitationCache = {}
        labels = next(q['judgements'] for q in manifest['questions'] if q['question'] == question)
        channels = {}
        for channel in ('graph', 'text'):
            candidates = [(c, retained) for c, retained in observed if c['channel'] == channel]
            ranked = sorted((c for c, _ in candidates), key=search._candidate_order)
            rank = {id(c): i + 1 for i, c in enumerate(ranked)}
            positions: list[dict[str, list[int]]] = [
                {'generated': [], 'ranked': [], 'retained': []} for _ in labels
            ]
            for index, (candidate, retained) in enumerate(candidates, 1):
                hits = covered(store, candidate, reader, cache, labels)
                retained_ids = {id(c): i + 1 for i, c in enumerate(retained)}
                for label in hits:
                    positions[label]['generated'].append(index)
                    positions[label]['ranked'].append(rank[id(candidate)])
                    if id(candidate) in retained_ids:
                        positions[label]['retained'].append(retained_ids[id(candidate)])
            channels[channel] = {'generated_candidates': len(candidates), 'labels': positions}
        diagnostics[(question, mode)] = channels
        return result

    with (
        patch.object(search, '_keep', observe),
        patch.object(benchmark, '_retrieve_ranked', retrieve),
    ):
        report = benchmark.evaluate(root, manifest, runs=runs, policy=Policy(max_chars=max_chars))
    for case in report['cases']:
        for mode, method in case['methods'].items():
            method['context_utilisation'] = method['characters'] / max_chars
            method['qualifications_missed'] = [
                i
                for i in method['relevant_missed']
                if next(q for q in manifest['questions'] if q['id'] == case['id'])['judgements'][
                    i
                ].get('qualification')
            ]
            if mode != 'legacy_graph':
                method['candidate_positions'] = diagnostics[(case['question'], mode)]
                method['latency_with_diagnostics'] = method['latency']
                method['latency'] = benchmark._distribution(timings[(case['question'], mode)])
                retained = {
                    i
                    for channel in method['candidate_positions'].values()
                    for i, positions in enumerate(channel['labels'])
                    if positions['retained']
                }
                method['retained_relevant_omitted'] = sorted(
                    retained.intersection(method['relevant_missed'])
                )
    report['diagnostic_policy'] = (
        'One-based generation order, score rank before retention, and retained rank per channel. '
        'Empty means absent within the bounded scan. Positions include routing quotations; '
        'they are diagnostics, not independent relevance judgements. Legacy has no ranked candidates. '
        'Latency excludes diagnostic source-span assessment; cheap candidate capture is included. '
        'retained_relevant_omitted identifies retained labels lost during bounded packing, '
        'not the number of all relevant passages in the corpus.'
    )
    report['source_files_sha256'] = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted((root / 'sources').rglob('*'))
        if path.is_file()
    }
    report['runner_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return report

"""Bounded selection of already verified, complete evidence packages."""

from __future__ import annotations

import copy
import hashlib
import heapq
import math
import re
from dataclasses import dataclass
from typing import TypedDict

from knot.retrieval_engine.policy import Policy
from knot.retrieval_engine.response import (
    Envelope,
    _coalesce,
    _measure,
    _quotation,
    _resize,
    serialise,
)


class Package(TypedDict):
    """An indivisible candidate with its qualifications and ranking metadata."""

    envelope: Envelope
    relevance: float
    terms: list[str]
    key: str
    handle: str


type _Features = dict[tuple[str | int, ...], float]


QUALIFICATION = re.compile(
    r'\b(?:caveat|however|not yet|not independently|does not|uncertain|unverified|'
    r'outstanding|pending|planned|proposed|rejected|superseded|correlation)\b',
    re.I,
)


def merge(base: Envelope, packages: list[Package]) -> Envelope:
    # Records are read-only during selection. Copy the containers and the source
    # records that coalescing rewrites; detach the public result once at the end.
    result = dict(base)
    for key in ('entities', 'assertions', 'identities', 'source_context', 'passages', 'usage'):
        result[key] = dict(base[key])
    result['sources'] = {eid: dict(source) for eid, source in base['sources'].items()}
    result['paths'] = list(base['paths'])
    result['matches'] = list(base['matches'])
    result['omissions'] = {**base['omissions'], 'limits': dict(base['omissions']['limits'])}
    if 'selection' in base:
        result['selection'] = dict(base['selection'])
    for package in packages:
        envelope = package['envelope']
        for key in ('entities', 'assertions', 'identities', 'source_context'):
            result[key].update(envelope[key])
        for eid, source in envelope['sources'].items():
            if eid in result['sources']:
                continue
            quote = _quotation(envelope, source)
            pid = next((pid for pid, value in result['passages'].items() if value == quote), None)
            if pid is None:
                pid = 'p' + str(len(result['passages']) + 1)
                result['passages'][pid] = quote
            result['sources'][eid] = {**source, 'passage': pid}
            result['sources'][eid].pop('passage_span', None)
        for match in envelope['matches']:
            match = dict(match)
            if match['channel'] == 'graph':
                path = envelope['paths'][match['path']]
                if path not in result['paths']:
                    result['paths'].append(path)
                match['path'] = result['paths'].index(path)
            if match not in result['matches']:
                result['matches'].append(match)
    _coalesce(result)
    result['usage']['assertions'] = len(result['assertions'])
    result['usage']['passages'] = len(result['passages'])
    return result


def _features(package: Package, weights: dict[str, float]) -> _Features:
    envelope, relevance = package['envelope'], package['relevance']
    shingles: set[int] = set()
    heap: list[int] = []
    qualifications: set[str] = set()
    for text in envelope['passages'].values():
        words = re.findall(r'\w+', text.casefold())
        if not words:
            continue
        for i in range(max(1, len(words) - 4)):
            fingerprint = int.from_bytes(
                hashlib.blake2b(' '.join(words[i : i + 5]).encode(), digest_size=8).digest(), 'big'
            )
            if fingerprint in shingles:
                continue
            if len(shingles) < 512:
                shingles.add(fingerprint)
                heapq.heappush(heap, -fingerprint)
            elif fingerprint < -heap[0]:
                shingles.remove(-heapq.heapreplace(heap, -fingerprint))
                shingles.add(fingerprint)
        for match in QUALIFICATION.finditer(text):
            qualifications.add(text[max(0, match.start() - 40) : match.end() + 80].casefold())
            if len(qualifications) >= 64:
                break
    ordered_shingles = sorted(shingles)
    # Bottom-k fingerprints are stable under small edits, with bounded retained
    # memory. They score duplication only; quotations are never sampled or clipped.
    features: _Features = {
        ('text', value): relevance / max(1, len(shingles)) for value in ordered_shingles
    }
    total = math.fsum(weights[term] for term in sorted(weights)) or 1
    features.update(
        {
            ('term', term): 1.5 * relevance * weights.get(term, 1) / total
            for term in package['terms']
        }
    )
    features.update(
        {
            ('qualification', value): 0.3 * relevance / len(qualifications)
            for value in sorted(qualifications)
        }
    )
    for assertion in envelope['assertions'].values():
        if assertion.get('role') == 'substantive':
            features[
                (
                    'claim',
                    assertion['subject'],
                    assertion['predicate'],
                    assertion['object'],
                    bool(assertion.get('object_literal')),
                    assertion.get('object_datatype') or '',
                    assertion.get('object_language') or '',
                )
            ] = 0.15 * relevance
    return dict(sorted(features.items()))


def _failure(result: Envelope, policy: Policy, *, characters: int | None = None) -> str | None:
    if len(result['assertions']) > policy.max_assertions:
        return 'assertions'
    if len(result['passages']) > policy.max_passages:
        return 'passages'
    if (characters if characters is not None else _measure(result)) > policy.max_chars:
        return 'characters'
    return None


def _cost(current: Envelope, candidate: Envelope, policy: Policy, rule: str) -> float:
    costs = (
        (candidate['usage']['characters'] - current['usage']['characters']) / policy.max_chars,
        (len(candidate['passages']) - len(current['passages'])) / policy.max_passages,
        (len(candidate['assertions']) - len(current['assertions'])) / policy.max_assertions,
    )
    # Charge the limiting resource; a passage need not pay twice when its text fits.
    return max(1 / policy.max_chars, sum(costs) if rule == 'sum_density' else max(costs))


def _cover(covered: _Features, features: _Features) -> None:
    for feature, weight in features.items():
        covered[feature] = max(covered.get(feature, 0), weight)


def _gain(features: _Features, covered: _Features) -> float:
    return round(
        math.fsum(max(0, weight - covered.get(feature, 0)) for feature, weight in features.items()),
        12,
    )


def _account_omissions(
    result: Envelope,
    candidates: list[Envelope],
    policy: Policy,
    package_count: int,
) -> None:
    """Settle the wire size after adding the reasons for omitted packages."""
    initial_limits = result['omissions']['limits']
    for candidate in candidates:
        _measure(candidate)
    omission_size = len(serialise(result['omissions']))
    # Counts only grow as omission metadata makes the envelope larger.
    for _ in range(package_count + 2):
        updated_size = len(serialise(result['omissions']))
        delta = updated_size - omission_size
        limits = dict(initial_limits)
        for candidate in candidates:
            candidate['omissions'] = result['omissions']
            usage = candidate['usage']
            # Only counts/booleans changed: their JSON is entirely ASCII.
            characters = _resize(
                candidate, (usage['characters'] + delta, usage['utf8_bytes'] + delta)
            )
            reason = _failure(candidate, policy, characters=characters)
            if reason:
                limits[reason] = limits.get(reason, 0) + 1
        if limits == result['omissions']['limits']:
            break
        result['omissions']['limits'] = limits
        result['omissions']['further_unknown'] = True
        omission_size = updated_size
    else:
        raise ValueError('Could not account for final omission metadata')
    _measure(result)


@dataclass
class _Selection:
    """One selection run. All alternatives and any final repair share the trial budget."""

    base: Envelope
    packages: list[Package]
    policy: Policy
    features: list[_Features]
    initial_limits: dict[str, int]
    steps: int
    trials: int = 0

    def coverage(self, indices: list[int]) -> _Features:
        covered: _Features = {}
        for index in indices:
            _cover(covered, self.features[index])
        return covered

    def trial(self, result: Envelope, index: int) -> Envelope | None:
        if self.trials >= self.base['selection']['trial_limit']:
            return None
        self.trials += 1
        result = merge(result, [self.packages[index]])
        return result if _failure(result, self.policy) is None else None

    def greedy(self, rule: str, singletons: list[Envelope | None]) -> tuple[list[int], Envelope]:
        indices: list[int] = []
        result = merge(self.base, [])
        covered: _Features = {}
        # Shared containing context can make an initially unfit package feasible.
        pending = list(range(len(self.packages)))
        for _ in range(self.steps):
            best = None
            if not indices:
                _measure(result)
            for index in pending:
                additional = _gain(self.features[index], covered)
                if additional <= 0:
                    continue
                candidate = singletons[index] if not indices else self.trial(result, index)
                if candidate is None:
                    continue
                if rule == 'rank' or (rule == 'relevance_first' and not indices):
                    score = -index
                elif rule in ('density', 'sum_density', 'relevance_first'):
                    score = additional / _cost(result, candidate, self.policy, rule)
                else:
                    score = additional
                key = (score, additional, -index)
                if best is None or key > best[0]:
                    best = (key, index, candidate)
            if best is None:
                break
            _, index, result = best
            indices.append(index)
            pending.remove(index)
            _cover(covered, self.features[index])
        return indices, result

    def choose(self, strategy: str) -> list[int]:
        singletons = [self.trial(self.base, i) for i in range(len(self.packages))]
        rules = ('value', 'density') if strategy == 'best' else (strategy,)
        alternatives = [self.greedy(rule, singletons) for rule in rules]
        # Relevance-first keeps its strongest fitting package. Comparing it against
        # unrelated singleton alternatives could silently discard that primary context.
        if strategy in ('best', 'density', 'sum_density'):
            alternatives.extend(
                ([index], result) for index, result in enumerate(singletons) if result is not None
            )
        indices, _ = max(
            alternatives,
            key=lambda choice: (
                round(math.fsum(self.coverage(choice[0]).values()), 12),
                -_measure(choice[1]),
                tuple(-i for i in choice[0]),
            ),
        )
        return indices

    def finish(self, indices: list[int]) -> tuple[Envelope, dict[int, Envelope]]:
        result = merge(self.base, [self.packages[i] for i in indices])
        result['omissions']['limits'] = dict(self.initial_limits)
        covered = self.coverage(indices)
        remaining = [i for i in range(len(self.packages)) if i not in indices]
        self.trials += len(remaining)
        result['selection'].update(
            selected_packages=len(indices),
            trials=self.trials,
            redundant_packages=sum(_gain(self.features[i], covered) <= 0 for i in remaining),
        )
        candidates = [merge(result, [self.packages[i]]) for i in remaining]
        _account_omissions(result, candidates, self.policy, len(self.packages))
        return result, dict(zip(remaining, candidates, strict=True))

    def complete(self, indices: list[int], strategy: str) -> Envelope:
        # Try at most one more complete package with the space released by actual
        # omission counts. Keep the original combination if it still does not fit.
        result, candidates = self.finish(indices)
        if len(indices) >= self.steps:
            return result
        covered = self.coverage(indices)
        repairs = []
        for index, candidate in candidates.items():
            additional = _gain(self.features[index], covered)
            if additional <= 0 or _failure(
                candidate, self.policy, characters=candidate['usage']['characters']
            ):
                continue
            score = additional / _cost(result, candidate, self.policy, strategy)
            repairs.append((score, additional, -index, index))
        if not repairs:
            return result
        repaired, _ = self.finish([*indices, max(repairs)[-1]])
        if _failure(repaired, self.policy) is None:
            return repaired
        result, _ = self.finish(indices)
        return result


def _select(
    base: Envelope,
    packages: list[Package],
    policy: Policy,
    weights: dict[str, float],
    *,
    strategy: str = 'density',
) -> Envelope:
    if strategy not in ('rank', 'value', 'sum_density', 'density', 'best', 'relevance_first'):
        raise ValueError('Unknown evidence selection strategy')
    base = copy.deepcopy(base)
    steps = min(len(packages), policy.max_assertions + policy.max_passages)
    trial_limit = max(1, len(packages) * (2 * steps + 4))
    base['selection'] = {
        'method': 'marginal-packages-v1',
        'strategy': strategy,
        'packages': len(packages),
        'trial_limit': trial_limit,
        'trials': trial_limit,
        'selected_packages': len(packages),
        'redundant_packages': len(packages),
    }
    if not packages:
        base['selection'].update(trials=0, selected_packages=0, redundant_packages=0)
        if _measure(base) > policy.max_chars:
            raise ValueError('Budget too small for a valid selection envelope')
        return base
    initial_limits = dict(base['omissions']['limits'])
    for name in ('characters', 'assertions', 'passages'):
        base['omissions']['limits'][name] = initial_limits.get(name, 0) + len(packages)
    if _measure(base) > policy.max_chars:
        raise ValueError('Budget too small for a valid selection envelope')
    features = [_features(package, weights) for package in packages]
    selection = _Selection(base, packages, policy, features, initial_limits, steps)
    indices = selection.choose(strategy)
    result = selection.complete(indices, strategy)
    if _failure(result, policy):
        raise ValueError('Budget too small for final selection envelope')
    return copy.deepcopy(result)

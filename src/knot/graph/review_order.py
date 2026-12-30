"""Order immutable predecessor chains without modifying or creating decisions."""

from __future__ import annotations

import json
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from typing import NotRequired, TypedDict

from pyoxigraph import Store

from knot.shared.storage import digest, managed_path

START = 'urn:knot:review:start'


class ReviewEvent(TypedDict):
    id: str
    store: Store
    target: str
    fingerprint: str
    action: str
    reviewer: str
    time: str
    reason: str
    previous: str
    replacement_id: NotRequired[str]


def review_token(ids: set[str], predecessors: set[str]) -> str:
    """Optimistic concurrency compares the entire frontier, including both joined tips."""
    heads = sorted(ids - predecessors)
    if len(heads) <= 1:
        return heads[0] if heads else START
    return 'urn:knot:review-state:' + digest(json.dumps(heads).encode())


def receipt(
    root: Path, events: dict[str, ReviewEvent], hashes: dict[str, str], branches: list[list[str]]
) -> tuple[Path, bytes]:
    """A join can order exactly two disjoint suffixes with the same fork point."""
    if (
        not isinstance(branches, list)
        or len(branches) != 2
        or not all(
            isinstance(branch, list)
            and branch
            and all(isinstance(i, str) and i in events for i in branch)
            for branch in branches
        )
    ):
        raise ValueError('Invalid review join branches')
    left, right = sorted(branches)
    ids = left + right
    if len(set(ids)) != len(ids) or events[left[0]]['previous'] != events[right[0]]['previous']:
        raise ValueError('Review join must describe one fork')
    targets = []
    for branch in (left, right):
        if any(events[b]['previous'] != a for a, b in pairwise(branch)):
            raise ValueError('Broken review join predecessor chain')
        targets.append(
            {t for i in branch for t in (events[i]['target'], events[i].get('replacement_id')) if t}
        )
    if targets[0] & targets[1]:
        raise ValueError('Concurrent decisions about the same assertion require owner review')
    raw = (
        json.dumps(
            {
                'schema_version': 1,
                'branches': [left, right],
                'hashes': {i: hashes[i] for i in ids},
            },
            sort_keys=True,
            indent=2,
        )
        + '\n'
    ).encode()
    return managed_path(root, f'reviews/joins/{digest(raw)}.json'), raw


def ordered_events(
    root: Path, events: dict[str, ReviewEvent], hashes: dict[str, str]
) -> list[ReviewEvent]:
    # A receipt contributes one ordering constraint. Original RDF predecessors,
    # reviewer identities, timestamps and evidence never change.
    parents = {i: e['previous'] for i, e in events.items()}
    covered: set[str] = set()
    for path in sorted(managed_path(root, 'reviews/joins').glob('*.json')):
        raw = managed_path(root, path.relative_to(root)).read_bytes()
        try:
            branches = json.loads(raw)['branches']
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError('Invalid review join') from error
        if (path, raw) != receipt(root, events, hashes, branches):
            raise ValueError('Review join or referenced event changed')
        left, right = branches
        if covered.intersection(left + right):
            raise ValueError('Overlapping review joins')
        covered.update(left + right)
        parents[right[0]] = left[-1]
    successors: dict[str, list[ReviewEvent]] = defaultdict(list)
    for event_id, parent in parents.items():
        successors[parent].append(events[event_id])
    ordered, previous = [], START
    while successors:
        next_events = successors.pop(previous, [])
        if len(next_events) != 1:
            raise ValueError('Conflicting or disconnected review history; reconcile events')
        event = next_events[0]
        ordered.append(event)
        previous = event['id']
    return ordered


def verify_join_branches(path: Path, left: set[str], right: set[str]) -> None:
    """Compare a validated receipt with the event digests exclusive to each Git parent."""
    receipt = json.loads(path.read_bytes())
    recorded = {
        frozenset(receipt['hashes'][key] for key in branch) for branch in receipt['branches']
    }
    if recorded != {frozenset(left), frozenset(right)}:
        raise ValueError('Review join must cover both complete parent histories')

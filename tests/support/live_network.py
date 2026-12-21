"""Synthetic read projection with six tightly linked groups and eight isolates."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from knot.graph.knowledge import Record
    from knot.presentation.library_snapshot import Snapshot


def clustered_notes() -> Snapshot:
    """Connect the group hubs in a chain so the entire chain is one component."""
    randomizer = random.Random(431)
    notes: dict[str, Record] = {}
    bodies: dict[str, Record] = {}
    links: list[Record] = []

    def add(title: str) -> str:
        key = f'urn:example:node:{len(notes)}'
        notes[key] = {
            'id': key,
            'body': key,
            'title': title,
            'format': 'markdown',
            'kind': 'Idea',
            'revision': f'r{len(notes)}',
            'sources': [],
            'entities': [],
            'history': [],
            'navigation': {'links': [], 'themes': [], 'declarations': []},
        }
        bodies[key] = {
            'text': 'Synthetic layout example.',
            'html': {'markdown': '<p>Synthetic layout example.</p>'},
        }
        return key

    def connect(source: str, target: str) -> None:
        reason = 'Synthetic example link.'
        notes[source]['navigation']['links'].append({'note': target, 'reason': reason})
        links.append(
            {
                'id': f'urn:example:link:{len(links)}',
                'from': source,
                'to': target,
                'kind': 'link',
                'label': 'links to',
                'reason': reason,
            }
        )

    previous = None
    sizes = {'Garden': 24, 'Water': 18, 'Canopy': 32, 'Sand': 12, 'Moss': 25, 'Field': 8}
    for name, size in sizes.items():
        hub = add(f'{name} study')
        if previous:
            connect(previous, hub)
        previous = hub
        group = [hub]
        for i in range(1, size):
            note = add(f'{name} {i}')
            connect(hub, note)
            if i > 1:
                connect(note, group[-1])
            if i > 3 and randomizer.random() < 0.5:
                connect(note, group[randomizer.randrange(1, i - 1)])
            group.append(note)
    for i in range(8):
        add(f'Stray {i + 1}')

    return {
        'manifest': {
            'schema_version': 1,
            'generated_at': '2026-01-01T00:00:00Z',
            'fingerprint': 'synthetic-clusters',
            'history': 'Synthetic layout fixture',
            'boundary': 'Synthetic browser test projection',
            'counts': {'notes': len(notes), 'entities': 0, 'claims': 0},
        },
        'notes': notes,
        'entities': {},
        'claims': {},
        'bodies': bodies,
        'sources': {},
        'relations': links,
        'themes': [],
        'reviews': [],
        'historical_claims': {},
    }

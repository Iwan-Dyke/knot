"""Synthetic explanations data shared by related tests."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from knot.curating.provenance import source_pin
from knot.evaluation.explanations import approve, prepare
from knot.graph.rdf import LABEL, RDF_TYPE, VOCAB, Dataset
from knot.interfaces.access import AccessScope
from knot.writing.notes import create_note

if TYPE_CHECKING:
    from knot.evaluation.explanations import Receipt
    from knot.writing.notes import Note


DECISION = 'urn:example:decision:batching'


class Explanation:
    def __init__(self, root: Path) -> None:
        self.root = root
        (self.root / 'graph').mkdir()
        graph = Dataset()
        graph.add(DECISION, LABEL, 'Batching choice', literal=True)
        graph.add(DECISION, RDF_TYPE, VOCAB + 'Decision')
        (self.root / 'graph/example.trig').write_text(graph.text())
        self.source = create_note(
            self.root,
            'We chose batching to reduce calls. Delivery is unconfirmed.\n',
            author='Source author',
        )
        self.pin = source_pin(self.root, self.source['revision'], self.source['body'], 0)
        self.note = create_note(
            self.root,
            'Batching was chosen to reduce calls.\r\nDelivery remains unconfirmed.\r\n',
            title='Batching rationale',
            author='Synthetic curator',
            agent='Synthetic curator',
            entities=[DECISION],
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'An attributed decision, not a delivery claim.',
                'sources': [self.pin],
            },
        )
        self.request = {
            'decision': DECISION,
            'revision': self.note['revision'],
            'question': f'Why was decision "{DECISION}" chosen?',
        }

    def approve(self) -> Receipt:
        return approve(
            self.root,
            prepare(self.root, self.request),
            reviewer='Synthetic reviewer',
            reason='Checked applicability, meaning and qualifications.',
        )

    def scope(self, *notes: Note) -> AccessScope:
        return AccessScope(revisions=tuple((n['revision'], n['body_sha256']) for n in notes))

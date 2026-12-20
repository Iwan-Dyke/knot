"""Synthetic answering data shared by related tests."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from knot.evaluation import explanations
from knot.graph.rdf import LABEL, Dataset
from knot.writing.notes import create_note
from support import explanations as fixture

if TYPE_CHECKING:
    from knot.writing.notes import Note


class Answers:
    def __init__(self, root: Path) -> None:
        self.explanation = fixture.Explanation(root)
        self.root = self.explanation.root
        self.question = 'Why was decision "Batching choice" chosen?'

    def another(self) -> tuple[Note, explanations.Request, explanations.Receipt]:
        note = create_note(
            self.root,
            'A second qualified explanation of batching.\n',
            title='Alternative explanation',
            author='Synthetic curator',
            agent='Synthetic curator',
            entities=[fixture.DECISION],
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'Another account, not independent corroboration.',
                'sources': [self.explanation.pin],
            },
        )
        request = {**self.explanation.request, 'revision': note['revision']}
        event = explanations.approve(
            self.root,
            explanations.prepare(self.root, request),
            reviewer='Synthetic reviewer',
            reason='Checked the second account.',
        )
        return note, request, event

    def approve_wordings(
        self, request: explanations.Request | None = None, wordings: list[str] | None = None
    ) -> explanations.Receipt:
        return explanations.approve(
            self.root,
            explanations.prepare(
                self.root,
                request or self.explanation.request,
                wordings=wordings
                or ['Why did we choose batching?', 'What made batching the preferred option?'],
            ),
            reviewer='Synthetic reviewer',
            reason='Checked question applicability.',
        )

    def add_label(self, label: str, decision: str = fixture.DECISION) -> None:
        graph = Dataset()
        graph.add(decision, LABEL, label, literal=True)
        path = self.root / 'graph/example.trig'
        path.write_text(path.read_text() + graph.text())

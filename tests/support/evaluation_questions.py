"""Synthetic evaluation questions data shared by related tests."""

from __future__ import annotations

from pathlib import Path

from knot.graph.rdf import LABEL
from support import evaluation as fixture


class CoverageQuestion:
    def __init__(self, root: Path) -> None:
        self.coverage = fixture.Coverage(root)
        self.root = self.coverage.root
        self.coverage.data.add(fixture.PROJECT, LABEL, 'Falcon', literal=True)
        self.coverage.data.add(fixture.CRITERIA[0], LABEL, 'Safe changes', literal=True)
        self.coverage.save()
        self.question = 'Does project "Falcon" have reviewed support for criterion "Safe changes"?'

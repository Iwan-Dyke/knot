"""Synthetic evaluation data shared by related tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from knot.evaluation import CoverageRequest
from knot.graph.rdf import ATTRIBUTED, DERIVED, RDF_TYPE, VOCAB, Dataset
from knot.reviewing.writer import decide
from knot.shared.storage import digest

PROJECT = 'urn:example:project'
FRAMEWORK = 'urn:example:framework'
REVISION = 'urn:example:framework-revision'
CRITERIA = ('urn:example:criterion:a', 'urn:example:criterion:b')
SUPPORT = 'urn:example:support'
DEFINITION = 'http://www.w3.org/2004/02/skos/core#definition'


class Coverage:
    def __init__(self, root: Path) -> None:
        self.root = root
        (self.root / 'graph').mkdir()
        (self.root / 'sources').mkdir()
        self.data = Dataset()
        self.request = CoverageRequest(PROJECT, FRAMEWORK, REVISION, CRITERIA)
        text = 'Review changes carefully.\nExplain tradeoffs.\n'
        (self.root / 'sources/framework.txt').write_text(text)
        self.data.add(REVISION, VOCAB + 'snapshotPath', 'sources/framework.txt', literal=True)
        self.data.add(REVISION, VOCAB + 'sha256', digest(text.encode()), literal=True)
        for index, (criterion, quote) in enumerate(zip(CRITERIA, text.splitlines(), strict=True)):
            aid = f'urn:example:definition:{index}'
            self.claim(aid, criterion, DEFINITION, quote, quote, revision=REVISION, literal=True)
            self.data.add(aid, VOCAB + 'recordKind', VOCAB + 'FrameworkDefinition')
            self.data.add(aid, VOCAB + 'framework', FRAMEWORK)
        self.claim(
            SUPPORT,
            PROJECT,
            VOCAB + 'supports',
            CRITERIA[0],
            'The reviewer considers this project supporting evidence, with limited scope.',
        )
        self.save()
        for aid in ('urn:example:definition:0', 'urn:example:definition:1', SUPPORT):
            self.accept(aid)

    def claim(
        self,
        aid: str,
        subject: str,
        predicate: str,
        obj: str,
        quote: str,
        *,
        revision: str | None = None,
        literal: bool = False,
        origin: str = 'Explicit',
        kind: str | None = None,
    ) -> str:
        if revision is None:
            revision = aid + ':revision'
            path = 'sources/' + digest(aid.encode()) + '.txt'
            (self.root / path).write_text(quote + '\n')
            self.data.add(revision, VOCAB + 'snapshotPath', path, literal=True)
            self.data.add(revision, VOCAB + 'sha256', digest((quote + '\n').encode()), literal=True)
        eid = aid + ':evidence'
        self.data.add(subject, predicate, obj, literal=literal, graph=aid)
        self.data.add(aid, RDF_TYPE, VOCAB + 'Assertion')
        self.data.add(aid, ATTRIBUTED, 'Synthetic curator', literal=True)
        for key, value in [
            ('reviewStatus', 'Unreviewed'),
            ('lifecycle', 'Active'),
            ('origin', origin),
        ]:
            self.data.add(aid, VOCAB + key, VOCAB + value)
        for key, value in [
            ('subjectLabel', subject),
            ('objectLabel', obj),
            ('rationale', 'Attributed assessment'),
        ]:
            self.data.add(aid, VOCAB + key, value, literal=True)
        self.data.add(aid, DERIVED, eid)
        if kind is not None:
            self.data.add(
                aid, VOCAB + 'authorClassification', json.dumps({'kind': kind}), literal=True
            )
        self.data.add(eid, VOCAB + 'revision', revision)
        self.data.add(eid, VOCAB + 'quote', quote, literal=True)
        text = (self.root / 'sources/framework.txt').read_text() if revision == REVISION else quote
        self.data.add(eid, VOCAB + 'characterOffset', text.index(quote), literal=True)
        self.data.add(
            eid, VOCAB + 'startLine', text[: text.index(quote)].count('\n') + 1, literal=True
        )
        return aid

    def save(self) -> None:
        (self.root / 'graph/claims.trig').write_text(self.data.text())

    def accept(self, aid: str) -> None:
        decide(
            self.root, aid, 'accept', reviewer='Synthetic reviewer', reason='Checked representation'
        )

    def states(self, result: dict[str, Any]) -> list[str]:
        return [row['outcome'] for row in result['criteria']]

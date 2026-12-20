"""Synthetic quality data shared by related tests."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from knot.curating.provenance import source_pin
from knot.graph.rdf import ATTRIBUTED, DERIVED, LABEL, RDF_TYPE, VOCAB, Dataset
from knot.shared.storage import digest
from knot.writing.notes import create_note

if TYPE_CHECKING:
    from knot.diagnostics.reports import Report
    from knot.writing.notes import Note


class QualityGraph:
    def __init__(self, root: Path) -> None:
        self.root = root

    def files(self) -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def claim(
        self,
        *,
        native: Note | None = None,
        register: bool = True,
        quote: str = 'A chose B.',
        subject: str = 'urn:a',
        subject_label: str = 'A',
        object_label: str = 'B',
        literal: str | int | None = None,
        predicate: str | None = None,
        subject_type: str = 'Person',
        object_type: str = 'Decision',
    ) -> str:
        data = Dataset()
        if native:
            revision, path, sha = (native['revision'], native['body_path'], native['body_sha256'])
        else:
            self.root.joinpath('sources').mkdir(exist_ok=True)
            self.root.joinpath('sources/account.md').write_text('A chose B.\n')
            sha = digest(b'A chose B.\n')
            revision, path = 'urn:revision:' + sha, 'sources/account.md'
        data.add(
            subject,
            VOCAB + (predicate or ('madeDecision' if literal is None else 'eventCount')),
            'urn:b' if literal is None else literal,
            literal=literal is not None,
            graph='urn:claim',
        )
        data.add('urn:claim', RDF_TYPE, VOCAB + 'Assertion')
        for key, value in (
            ('reviewStatus', 'Unreviewed'),
            ('origin', 'Explicit'),
            ('lifecycle', 'Active'),
        ):
            data.add('urn:claim', VOCAB + key, VOCAB + value)
        for key, value in (
            ('subjectLabel', subject_label),
            ('objectLabel', object_label),
            ('rationale', 'Reported choice.'),
            ('generatedAt', '2026-11-05T12:00:00Z'),
        ):
            data.add('urn:claim', VOCAB + key, value, literal=True)
        data.add('urn:claim', ATTRIBUTED, 'urn:agent:test')
        data.add('urn:claim', DERIVED, 'urn:evidence')
        data.add('urn:evidence', VOCAB + 'revision', revision)
        data.add('urn:evidence', VOCAB + 'quote', quote, literal=True)
        data.add('urn:evidence', VOCAB + 'characterOffset', 0, literal=True)
        data.add('urn:evidence', VOCAB + 'startLine', 1, literal=True)
        data.add('urn:evidence', VOCAB + 'locatorKind', 'source_line', literal=True)
        if register:
            data.add(revision, VOCAB + 'snapshotPath', path, literal=True)
            data.add(revision, VOCAB + 'sha256', sha, literal=True)
        data.add(subject, RDF_TYPE, VOCAB + subject_type)
        data.add(subject, LABEL, subject_label, literal=True)
        if literal is None:
            data.add('urn:b', RDF_TYPE, VOCAB + object_type)
            data.add('urn:b', LABEL, object_label, literal=True)
        self.write_graph(data)
        return revision

    def write_graph(self, data: Dataset, name: str = 'claims.trig') -> None:
        self.root.joinpath('graph').mkdir(exist_ok=True)
        self.root.joinpath('graph', name).write_text(data.text())

    def codes(self, result: Report, severity: str = 'errors') -> set[str]:
        return {finding['code'] for finding in result[severity]}

    def curate(self, *sources: Note) -> Note:
        return create_note(
            self.root,
            'A self-contained account.',
            title='Curated account',
            author='Codex',
            agent='Codex',
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'Reported by the source.',
                'sources': [source_pin(self.root, s['revision'], s['body'], 0) for s in sources],
            },
        )

"""Synthetic review provenance data shared by related tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from knot.graph.rdf import DERIVED, RDF_TYPE, VOCAB, Dataset
from knot.reviewing.state import read_events
from knot.reviewing.writer import decide
from knot.shared.storage import digest
from knot.writing.notes import create_note, save_note

ASSERTION = 'urn:assertion:source-validation'
EVIDENCE = 'urn:evidence:source-validation'


class ReviewSource:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write_source(
        self,
        *,
        offset: int = 8,
        line: int = 2,
        transcription: bool = False,
        native: bool = False,
        evidence: bool = True,
    ) -> str:
        text = '# Note\r\nλ🙂 Work remains planned.\r\n'
        quote = 'λ🙂 Work remains planned.'
        if native:
            note = create_note(self.root, text, author='Original author')
            revision, sha, snapshot = note['revision'], note['body_sha256'], note['body_path']
            save_note(self.root, note['note'], 'New head.', expected=revision)
        else:
            raw = b'Preserved notebook archive' if transcription else text.encode()
            snapshot = 'sources/original.rmdoc' if transcription else 'sources/original.md'
            (self.root / 'sources').mkdir(exist_ok=True)
            (self.root / snapshot).write_bytes(raw)
            sha = digest(raw)
            revision = 'urn:revision:' + sha
        data = Dataset()
        data.add('urn:person:author', VOCAB + 'workedOn', 'urn:project:example', graph=ASSERTION)
        data.add(ASSERTION, RDF_TYPE, VOCAB + 'Assertion')
        for key, value in (
            ('reviewStatus', 'Unreviewed'),
            ('lifecycle', 'Active'),
            ('origin', 'Explicit'),
        ):
            data.add(ASSERTION, VOCAB + key, VOCAB + value)
        for key, value in (
            ('subjectLabel', 'Author'),
            ('objectLabel', 'Example'),
            ('rationale', 'Reported plan.'),
        ):
            data.add(ASSERTION, VOCAB + key, value, literal=True)
        if evidence:
            data.add(ASSERTION, DERIVED, EVIDENCE)
            data.add(EVIDENCE, VOCAB + 'revision', revision)
            data.add(EVIDENCE, VOCAB + 'quote', quote, literal=True)
            data.add(EVIDENCE, VOCAB + 'characterOffset', offset, literal=True)
            data.add(EVIDENCE, VOCAB + 'startLine', line, literal=True)
        data.add(revision, VOCAB + 'snapshotPath', snapshot, literal=True)
        data.add(revision, VOCAB + 'sha256', sha, literal=True)
        if transcription:
            path = 'sources/transcription.md'
            (self.root / path).write_bytes(text.encode())
            data.add(revision, VOCAB + 'transcriptionPath', path, literal=True)
            data.add(revision, VOCAB + 'transcriptionSha256', digest(text.encode()), literal=True)
        (self.root / 'graph').mkdir(exist_ok=True)
        (self.root / 'graph/additions.trig').write_text(data.text())
        return revision

    def decide(self, action: str = 'accept', **kwargs: Any) -> dict[str, str]:
        return decide(
            self.root, ASSERTION, action, reviewer='Reviewer', reason='Checked source.', **kwargs
        )

    def rejected_accept(self, reason: str) -> None:
        with pytest.raises(ValueError, match=reason):
            self.decide()
        assert not read_events(self.root)

    def replacement(self, **changes: Any) -> dict[str, Any]:
        return {
            'subject': 'urn:person:author',
            'predicate': VOCAB + 'proposed',
            'object': 'urn:project:example',
            'subject_label': 'Author',
            'object_label': 'Example',
            'rationale': 'The work is still a proposal.',
            **changes,
        }

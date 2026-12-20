"""Synthetic question retrieval data shared by related tests."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from retrieval_fixture import SEED, make_fixture

from knot.graph.rdf import DERIVED, RDF_TYPE, VOCAB
from knot.retrieval_engine.policy import Policy
from knot.retrieval_engine.service import retrieve
from knot.shared.storage import digest

if TYPE_CHECKING:
    from knot.retrieval_engine.response import Envelope


class QuestionRetrieval:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.dataset = make_fixture(self.root)
        self.policy = Policy(max_chars=30000)

    def get(
        self,
        question: str = 'What unresolved dependencies threaten Orion?',
        mode: str = 'hybrid',
        **changes: Any,
    ) -> Envelope:
        return retrieve(
            self.root, SEED, replace(self.policy, **changes), question=question, mode=mode
        )

    def source(self, name: str, text: str) -> str:
        (self.root / 'sources' / name).write_text(text)
        revision = 'urn:revision:' + digest(text.encode())
        self.dataset.add(revision, VOCAB + 'snapshotPath', 'sources/' + name, literal=True)
        self.dataset.add(revision, VOCAB + 'sha256', digest(text.encode()), literal=True)
        self.dataset.add('urn:document:' + name, RDF_TYPE, VOCAB + 'Document')
        self.dataset.add('urn:document:' + name, VOCAB + 'revision', revision)
        return revision

    def claim(
        self,
        aid: str,
        subject: str,
        predicate: str,
        obj: str,
        quote: str,
        *,
        status: str = 'Accepted',
    ) -> None:
        revision = self.source(aid.rsplit(':', 1)[-1] + '.md', quote + '\n')
        self.dataset.add(subject, VOCAB + predicate, obj, graph=aid)
        self.dataset.add(aid, RDF_TYPE, VOCAB + 'Assertion')
        for key, value in [
            ('reviewStatus', status),
            ('origin', 'Explicit'),
            ('lifecycle', 'Active'),
        ]:
            self.dataset.add(aid, VOCAB + key, VOCAB + value)
        for key, value in [
            ('subjectLabel', subject),
            ('objectLabel', obj),
            ('rationale', 'Source account'),
        ]:
            self.dataset.add(aid, VOCAB + key, value, literal=True)
        self.dataset.add(aid, DERIVED, aid + ':evidence')
        self.dataset.add(aid + ':evidence', VOCAB + 'revision', revision)
        self.dataset.add(aid + ':evidence', VOCAB + 'quote', quote, literal=True)

    def save(self) -> None:
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())

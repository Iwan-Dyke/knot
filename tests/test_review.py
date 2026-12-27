from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from pyoxigraph import NamedNode, Quad, RdfFormat

from knot.inventory import build_inventory, digest
from knot.migrate import VOCAB, migrate
from knot.query import load_store
from knot.review import META, decide, inspect_assertion, values


@pytest.mark.integration
class TestReview:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path
        (self.root / 'sources').mkdir()
        text = '* Decision\nI selected Atlas.\n'
        with ZipFile(self.root / 'sources/test.zip', 'w') as archive:
            archive.writestr('note.org', text)
        build_inventory(self.root)
        claim = {
            'source_sha256': digest(text.encode()),
            'quote': 'I selected Atlas.',
            'subject': 'Person',
            'predicate': 'selected',
            'object': 'Atlas',
            'origin': 'explicit',
            'rationale': 'Recorded choice.',
        }
        (self.root / 'migration/curated-test.json').write_text(json.dumps([claim]))
        migrate(self.root)
        store = load_store(self.root / 'graph')
        self.target = list(
            store.query(
                'SELECT ?a WHERE { GRAPH <urn:knot:metadata> { ?a a <urn:knot:vocab:Assertion> }}'
            )
        )[0]['a'].value

    def decide(self, action, **kwargs):
        return decide(
            self.root,
            self.target,
            action,
            reviewer='Test reviewer',
            reason='Checked source',
            **kwargs,
        )

    def test_event_identifier_collision_cannot_overwrite_an_original_decision(self, monkeypatch):
        from uuid import UUID

        first = self.decide('reject')
        key = first['id'].rsplit(':', 1)[-1]
        path = self.root / 'reviews/events' / (key + '.trig')
        before = path.read_bytes()
        monkeypatch.setattr('knot.reviewing.writer.uuid4', lambda: UUID(key))
        with pytest.raises(FileExistsError):
            self.decide('accept')
        assert path.read_bytes() == before
        assert list(path.parent.glob('*.trig')) == [path]
        assert (
            inspect_assertion(load_store(self.root / 'graph', history=True), self.target)['status']
            == 'Rejected'
        )

    def test_accept_survives_rebuild_with_single_effective_status(self):
        original = (self.root / 'graph/knowledge.trig').read_bytes()
        self.decide('accept')
        migrate(self.root)
        assert original == (self.root / 'graph/knowledge.trig').read_bytes()
        result = inspect_assertion(load_store(self.root / 'graph'), self.target)
        assert result['status'] == 'Accepted'
        assert result['evidence'][0]['quote'] == 'I selected Atlas.'
        assert len(result['history']) == 1

    def test_rejection_excludes_domain_triple_but_retains_history(self):
        self.decide('reject')
        store = load_store(self.root / 'graph')
        assert len(list(store.quads_for_pattern(None, None, None, NamedNode(self.target)))) == 0
        historical = load_store(self.root / 'graph', history=True)
        assert inspect_assertion(historical, self.target)['status'] == 'Rejected'
        assert len(inspect_assertion(historical, self.target)['triples']) == 1

    def test_correction_keeps_original_and_does_not_inherit_acceptance(self):
        self.decide('accept')
        event = self.decide(
            'correct',
            replacement={
                'subject': 'urn:person:correct',
                'predicate': VOCAB + 'selected',
                'object': 'urn:project:atlas',
                'subject_label': 'Corrected person',
                'object_label': 'Atlas',
                'rationale': 'Corrected attribution based on source review.',
            },
        )
        store = load_store(self.root / 'graph', history=True)
        assert inspect_assertion(store, self.target)['lifecycle'] == 'Superseded'
        replacement = inspect_assertion(store, event['replacement_id'])
        assert replacement['status'] == 'Unreviewed'
        assert replacement['evidence'][0]['quote'] == 'I selected Atlas.'
        migrate(self.root)
        decide(
            self.root,
            event['replacement_id'],
            'accept',
            reviewer='Test',
            reason='Reviewed replacement',
        )
        assert (
            inspect_assertion(load_store(self.root / 'graph'), event['replacement_id'])['status']
            == 'Accepted'
        )

    def test_invalid_decision_and_stale_state_write_nothing(self):
        with pytest.raises(ValueError, match='Review state changed'):
            self.decide('accept', expected='urn:nonexistent-event')
        with pytest.raises(ValueError, match='Replacement requires'):
            self.decide('correct', replacement={'subject': 'not an IRI'})
        assert list((self.root / 'reviews/events').glob('*.trig')) == []

    def test_an_event_frontier_alone_never_substitutes_for_an_inspection(self):
        start = 'urn:knot:review:start'
        with pytest.raises(ValueError, match='Review state changed'):
            self.decide('accept', expected=start, check_current=lambda: None)
        with pytest.raises(ValueError, match='guarded snapshot'):
            self.decide('accept', expected_frontier=start)
        assert not list((self.root / 'reviews/events').glob('*.trig'))

    def test_changed_assertion_invalidates_review(self):
        self.decide('accept')
        path = self.root / 'graph/knowledge.trig'
        path.write_text(path.read_text().replace('Recorded choice.', 'Changed explanation.'))
        with pytest.raises(ValueError, match='changed'):
            load_store(self.root / 'graph')

    def test_expected_decision_cannot_follow_an_edit_to_unreviewed_content(self):
        store = load_store(self.root / 'graph', history=True)
        token = inspect_assertion(store, self.target)['latest_event']
        path = self.root / 'graph/knowledge.trig'
        path.write_text(path.read_text().replace('Recorded choice.', 'Changed explanation.'))
        with pytest.raises(ValueError, match='Review state changed'):
            self.decide('accept', expected=token)
        assert not list((self.root / 'reviews/events').glob('*.trig'))

    def test_changed_evidence_invalidates_review(self):
        self.decide('accept')
        path = self.root / 'graph/knowledge.trig'
        path.write_text(path.read_text().replace('I selected Atlas.', 'I did not select Atlas.'))
        with pytest.raises(ValueError, match='changed'):
            load_store(self.root / 'graph')

    @pytest.mark.parametrize('previous', ['urn:knot:review:start', 'urn:knot:review:missing'])
    def test_forked_or_disconnected_history_is_rejected(self, previous):
        first = self.decide('accept')
        second = self.decide('reject')
        path = self.root / 'reviews/events' / (second['id'].rsplit(':', 1)[-1] + '.trig')
        path.write_text(path.read_text().replace(first['id'], previous))
        with pytest.raises(ValueError, match='history'):
            load_store(self.root / 'graph')

    def test_unknown_target_cannot_be_reviewed(self):
        with pytest.raises(ValueError, match='Unknown'):
            decide(self.root, 'urn:missing', 'accept', reviewer='Test', reason='No source')
        assert list((self.root / 'reviews/events').glob('*.trig')) == []

    def test_replacement_can_be_explicitly_accepted(self):
        event = self.decide(
            'correct',
            accept_replacement=True,
            replacement={
                'subject': 'urn:person:correct',
                'predicate': VOCAB + 'selected',
                'object': 'urn:project:atlas',
                'subject_label': 'Corrected person',
                'object_label': 'Atlas',
                'rationale': 'Human correction',
            },
        )
        result = inspect_assertion(load_store(self.root / 'graph'), event['replacement_id'])
        assert result['status'] == 'Accepted'

    def test_framework_correction_retains_its_classification(self):
        store = load_store(self.root / 'graph', history=True)
        framework = NamedNode('urn:example:framework')
        for predicate, obj in (
            ('recordKind', NamedNode(VOCAB + 'FrameworkDefinition')),
            ('framework', framework),
        ):
            store.add(Quad(NamedNode(self.target), NamedNode(VOCAB + predicate), obj, META))
        store.dump(output=self.root / 'graph/knowledge.trig', format=RdfFormat.TRIG)
        event = self.decide(
            'correct',
            replacement={
                'subject': 'urn:example:skill',
                'predicate': VOCAB + 'relatedTo',
                'object': 'urn:example:criterion',
                'subject_label': 'Skill',
                'object_label': 'Criterion',
                'rationale': 'Corrected framework definition',
            },
        )
        store = load_store(self.root / 'graph', history=True)
        target = event['replacement_id']
        assert values(store, target, VOCAB + 'recordKind') == [
            NamedNode(VOCAB + 'FrameworkDefinition')
        ]
        assert values(store, target, VOCAB + 'framework') == [framework]
        assert (
            len(
                list(load_store(self.root / 'graph').query(Path('queries/evidence.rq').read_text()))
            )
            == 0
        )

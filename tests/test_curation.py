from __future__ import annotations

import copy
import json
from unittest.mock import patch

import pytest
from pyoxigraph import Literal, NamedNode

from knot.curation import prepare_candidate, publish_candidate, validate_classification
from knot.curation_rules import relationship_warnings, validate_relationship
from knot.notes import create_note, read_note
from knot.provenance import source_pin
from knot.query import load_store
from knot.rdf import VOCAB, identifier, one
from knot.retrieval import Policy, retrieve, serialise
from knot.review import decide, inspect_assertion


@pytest.mark.integration
class TestCuration:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path
        self.source = create_note(
            self.root, 'λ🙂 We planned to migrate the pipeline.\r\n', author='Owner'
        )
        self.pin = source_pin(self.root, self.source['revision'], self.source['body'], 0)
        self.candidate = {
            'id': 'urn:knot:assertion:test-plan',
            'subject': {'id': 'urn:test:team', 'label': 'Data engineering team'},
            'predicate': VOCAB + 'proposed',
            'object': {'id': 'urn:test:migration', 'label': 'Pipeline migration proposal'},
            'origin': 'Explicit',
            'rationale': 'The team describes a plan; delivery is not established.',
            'agent': 'urn:test:agent:curator',
            'generated_at': '2026-11-05T12:00:00Z',
            'sources': [self.pin],
        }

    def files(self):
        return {
            p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()
        }

    def test_preview_then_publish_then_explicit_review_and_retrieval(self):
        before = self.files()
        preview = prepare_candidate(self.root, self.candidate)
        assert self.files() == before
        assert preview['source_accounts'] == [self.source['body_sha256']]
        published = publish_candidate(self.root, self.candidate)
        assert published['created']
        store = load_store(self.root / 'graph', history=True)
        detail = inspect_assertion(store, self.candidate['id'])
        assert detail['status'] == 'Unreviewed'
        assert detail['origin'] == 'Explicit'
        response = retrieve(self.root, 'urn:test:team', Policy(max_chars=24000))
        assert self.candidate['id'] in serialise(response)
        assert 'Unreviewed' in serialise(response)
        decide(self.root, self.candidate['id'], 'accept', reviewer='Owner', reason='Checked plan.')
        after_review = self.files()
        retried = publish_candidate(self.root, self.candidate)
        assert not retried['created']
        assert self.files() == after_review
        assert read_note(self.root, self.source['note']) == self.source

    def test_classification_checks_all_themes_against_one_catalogue(self):
        themes = [{'id': 'habitats'}, {'id': 'seasons'}]
        with patch('knot.curating.candidates.theme_choices', return_value=themes) as choices:
            validate_classification(self.root, {'kind': 'Observation', 'themes': []})
            choices.assert_not_called()
            validate_classification(
                self.root, {'kind': 'Observation', 'themes': ['seasons', 'habitats']}
            )
            choices.assert_called_once_with(self.root)
            with pytest.raises(ValueError, match='Invalid candidate classification'):
                validate_classification(
                    self.root, {'kind': 'Observation', 'themes': ['seasons', 'missing']}
                )

    def test_invalid_candidates_leave_all_files_unchanged(self, subtests):
        before = self.files()
        changes = [
            ('predicate', VOCAB + 'inventedRelationship', 'Unsupported assertion predicate'),
            ('predicate', VOCAB + 'reviewStatus', 'Unsupported assertion predicate'),
            ('id', 'not an IRI', 'IRI'),
            ('origin', 'Accepted', 'Candidate origin'),
            ('generated_at', 'yesterday', 'isoformat'),
            ('sources', [{**self.pin, 'quote': 'Delivery succeeded.'}], 'exact source offset'),
            ('sources', [{**self.pin, 'character_offset': 1}], 'exact source offset'),
            ('sources', [{**self.pin, 'sha256': '0' * 64}], 'source hash'),
            ('subject', {'id': 'urn:a', 'label': ''}, 'endpoint label'),
            ('status', 'Accepted', 'Candidate requires exactly'),
        ]
        for key, value, reason in changes:
            candidate = {**self.candidate, key: value}
            with subtests.test(key=key, value=value), pytest.raises(ValueError, match=reason):
                publish_candidate(self.root, candidate)
            assert self.files() == before

    def test_reuse_identifier_cannot_change_an_existing_claim(self):
        publish_candidate(self.root, self.candidate)
        before = self.files()
        with pytest.raises(ValueError, match='collision'):
            publish_candidate(self.root, {**self.candidate, 'predicate': VOCAB + 'implemented'})
        assert self.files() == before

    def test_append_preserves_existing_bytes_and_typed_literal(self):
        publish_candidate(self.root, self.candidate)
        path = self.root / 'graph/additions.trig'
        before = path.read_bytes()
        candidate = copy.deepcopy(self.candidate)
        candidate.update(id='urn:knot:assertion:test-count', predicate=VOCAB + 'eventCount')
        candidate['object'] = {
            'value': '18',
            'datatype': 'http://www.w3.org/2001/XMLSchema#integer',
            'label': '18 events',
        }
        # Exact pins prove provenance, not semantic support; this remains Unreviewed.
        publish_candidate(self.root, candidate)
        assert path.read_bytes().startswith(before)
        store = load_store(self.root / 'graph', history=True)
        triple = next(store.quads_for_pattern(None, None, None, NamedNode(candidate['id'])))
        assert triple.object == Literal('18', datatype=NamedNode(candidate['object']['datatype']))
        assert one(store, candidate['id'], VOCAB + 'reviewStatus').value == VOCAB + 'Unreviewed'

    def test_missing_types_do_not_invent_an_actor_or_reject_a_plan(self):
        warnings = relationship_warnings(VOCAB + 'madeDecision', set())
        assert warnings == []
        warnings = relationship_warnings(VOCAB + 'madeDecision', {VOCAB + 'Project'})
        assert 'decision_subject_needs_review' in {w['code'] for w in warnings}
        warnings = relationship_warnings(
            VOCAB + 'implemented', set(), quotes=['We planned to migrate the pipeline.']
        )
        assert 'claim_qualification_needs_review' in {w['code'] for w in warnings}
        validate_relationship(NamedNode('urn:a'), NamedNode(VOCAB + 'relatedTo'), Literal('1984'))

    def test_native_and_generated_evidence_identities_cannot_be_assertion_entities(self):
        other = create_note(self.root, 'Independent reflection.')
        before = self.files()
        for identity in (other['note'], other['revision']):
            with pytest.raises(ValueError, match='candidate IDs'):
                publish_candidate(self.root, {**self.candidate, 'id': identity})
        eid = identifier(
            'evidence', self.candidate['id'] + '\0' + json.dumps(self.pin, sort_keys=True)
        )
        for field in ('subject', 'object'):
            candidate = copy.deepcopy(self.candidate)
            candidate[field]['id'] = eid
            with pytest.raises(ValueError, match='collision'):
                publish_candidate(self.root, candidate)
        assert self.files() == before

    def test_bad_known_literal_lexical_forms_fail_without_changing_data(self):
        before = self.files()
        for datatype, value in (('integer', 'eighteen'), ('decimal', 'NaN'), ('boolean', 'maybe')):
            candidate = copy.deepcopy(self.candidate)
            candidate['object'] = {
                'value': value,
                'label': value,
                'datatype': 'http://www.w3.org/2001/XMLSchema#' + datatype,
            }
            with pytest.raises(ValueError, match='lexical'):
                publish_candidate(self.root, candidate)
        assert self.files() == before

    def test_retry_accepts_the_same_pins_in_any_order_but_cannot_drop_evidence(self):
        second = create_note(self.root, 'The migration remains a proposal.')
        extra = source_pin(self.root, second['revision'], second['body'], 0)
        original = {**self.candidate, 'sources': [self.pin, extra]}
        publish_candidate(self.root, original)
        before = self.files()

        retry = publish_candidate(self.root, {**original, 'sources': [extra, self.pin]})
        assert retry['created'] is False
        with pytest.raises(ValueError, match='identifier collision'):
            publish_candidate(self.root, self.candidate)
        assert self.files() == before

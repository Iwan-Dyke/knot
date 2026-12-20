from __future__ import annotations

import json

import pytest

from knot.migrate import migrate
from knot.rdf import VOCAB
from knot.review import read_events


@pytest.mark.integration
class TestCurationBoundary:
    def files(self, root):
        return {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}

    def test_invalid_correction_predicate_never_writes_a_review_event(self, review_data, subtests):
        review_data.write_source()
        before = self.files(review_data.root)
        for predicate in (VOCAB + 'notDefined', VOCAB + 'currentRevision'):
            with (
                subtests.test(predicate=predicate),
                pytest.raises(ValueError, match='Unsupported assertion predicate'),
            ):
                review_data.decide(
                    'correct', replacement=review_data.replacement(predicate=predicate)
                )
            assert self.files(review_data.root) == before
        assert read_events(review_data.root) == []

    def test_correction_literal_flag_must_be_boolean(self, review_data, subtests):
        review_data.write_source()
        before = self.files(review_data.root)
        for invalid in ('false', 1, None):
            with subtests.test(flag=invalid), pytest.raises(ValueError, match='object_is_literal'):
                review_data.decide(
                    'correct', replacement=review_data.replacement(object_is_literal=invalid)
                )
            assert self.files(review_data.root) == before

    def test_source_backed_framework_definition_correction_remains_available(self, review_data):
        review_data.write_source()
        event = review_data.decide(
            'correct',
            replacement=review_data.replacement(
                predicate='http://www.w3.org/2004/02/skos/core#definition',
                object='The source describes planned work.',
                object_label='The source describes planned work.',
                object_is_literal=True,
            ),
        )
        assert len(read_events(review_data.root)) == 1
        assert 'replacement_id' in event

    def test_invalid_imported_candidate_does_not_write_extracted_text(self, migration_data):
        migration_data.claim['quote'] = 'An invented quotation.'
        migration_data.claim_path.write_text(json.dumps([migration_data.claim]))
        before = self.files(migration_data.root)
        with pytest.raises(ValueError, match='quote'):
            migrate(migration_data.root)
        assert self.files(migration_data.root) == before

    def test_invalid_framework_does_not_publish_any_migration_output(self, migration_data):
        (migration_data.root / 'migration/frameworks.json').write_text(
            json.dumps({'frameworks': [], 'active_framework': 'unknown'})
        )
        before = self.files(migration_data.root)
        with pytest.raises(ValueError, match='framework'):
            migrate(migration_data.root)
        assert self.files(migration_data.root) == before

    def test_imported_and_corrected_assertions_share_the_domain_vocabulary(self, migration_data):
        migration_data.claim['predicate'] = 'used'
        migration_data.claim_path.write_text(json.dumps([migration_data.claim]))
        assert migrate(migration_data.root)['summary']['candidate_assertions'] == 1

    def test_navigation_property_is_not_an_imported_domain_relation(self, migration_data):
        migration_data.claim['predicate'] = 'currentRevision'
        migration_data.claim_path.write_text(json.dumps([migration_data.claim]))
        before = self.files(migration_data.root)
        with pytest.raises(ValueError, match='Unsupported assertion predicate'):
            migrate(migration_data.root)
        assert self.files(migration_data.root) == before

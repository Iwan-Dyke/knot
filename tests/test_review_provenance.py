from __future__ import annotations

import pytest
from support.review_provenance import ASSERTION, EVIDENCE

from knot.provenance import source_pin
from knot.query import load_store
from knot.rdf import VOCAB, one
from knot.review import fingerprint, inspect_assertion, read_events


@pytest.mark.integration
class TestReviewProvenance:
    def test_acceptance_rejects_wrong_unicode_offset_even_when_quote_occurs(self, review_data):
        review_data.write_source(offset=9)
        review_data.rejected_accept('ChangedLocator')

    def test_acceptance_rejects_wrong_line_even_when_quote_occurs(self, review_data):
        review_data.write_source(line=1)
        review_data.rejected_accept('ChangedLocator')

    def test_acceptance_rejects_changed_transcription_with_unchanged_notebook(self, review_data):
        review_data.write_source(transcription=True)
        (review_data.root / 'sources/transcription.md').write_text('Changed transcription.')
        review_data.rejected_accept('ChangedFile')

    def test_ambiguous_transcription_cannot_be_reviewed(self, review_data):
        root = review_data.root
        revision = review_data.write_source(transcription=True)
        (root / 'sources/copy.md').write_bytes((root / 'sources/transcription.md').read_bytes())
        with (root / 'graph/additions.trig').open('a') as stream:
            stream.write(
                f'<urn:knot:metadata> {{ <{revision}> <{VOCAB}transcriptionPath> "sources/copy.md" . }}'
            )
        review_data.rejected_accept('Ambiguous')

    def test_a_different_valid_locator_needs_a_fresh_review(self, review_data):
        from knot.shared.storage import digest

        root = review_data.root
        review_data.write_source()
        source = root / 'sources/original.md'
        first = source.read_bytes()
        source.write_bytes(first + first)
        graph = root / 'graph/additions.trig'
        content = graph.read_text().replace(digest(first), digest(first + first))
        graph.write_text(content)
        token = inspect_assertion(load_store(root / 'graph', history=True), ASSERTION)[
            'latest_event'
        ]
        for key, before, after in (
            ('characterOffset', 8, 8 + len(first.decode())),
            ('startLine', 2, 4),
        ):
            content = content.replace(f'<{VOCAB}{key}> "{before}"', f'<{VOCAB}{key}> "{after}"')
        assert content != graph.read_text()
        graph.write_text(content)
        with pytest.raises(ValueError, match='Review state changed'):
            review_data.decide(expected=token)
        assert not read_events(root)
        current = inspect_assertion(load_store(root / 'graph', history=True), ASSERTION)
        assert review_data.decide(expected=current['latest_event'])['action'] == 'accept'

    def test_native_historical_acceptance_keeps_original_fingerprint_replayable(self, review_data):
        revision = review_data.write_source(native=True)
        before = (review_data.root / 'graph/additions.trig').read_bytes()
        store = load_store(review_data.root / 'graph', history=True, include_notes=False)
        expected = fingerprint(store, ASSERTION)
        event = review_data.decide()
        assert event['fingerprint'] == expected
        assert (review_data.root / 'graph/additions.trig').read_bytes() == before
        replayed = load_store(review_data.root / 'graph', history=True, include_notes=False)
        assert fingerprint(replayed, ASSERTION) == expected
        assert inspect_assertion(replayed, ASSERTION)['status'] == 'Accepted'
        assert one(replayed, EVIDENCE, VOCAB + 'revision').value == revision

    def test_rejection_still_allows_a_wrong_locator_with_valid_original_text(self, review_data):
        review_data.write_source(offset=9)
        review_data.decide('reject')
        replayed = load_store(review_data.root / 'graph', history=True, include_notes=False)
        assert inspect_assertion(replayed, ASSERTION)['status'] == 'Rejected'

    def test_assertion_without_evidence_cannot_be_accepted(self, review_data):
        review_data.write_source(evidence=False)
        review_data.rejected_accept('require source evidence')

    def test_accepted_replacement_requires_the_same_exact_citation_checks(self, review_data):
        review_data.write_source(line=1)
        with pytest.raises(ValueError, match='ChangedLocator'):
            review_data.decide(
                'correct',
                accept_replacement=True,
                replacement={
                    'subject': 'urn:person:author',
                    'predicate': VOCAB + 'relatedTo',
                    'object': 'urn:project:example',
                    'subject_label': 'Author',
                    'object_label': 'Example',
                    'rationale': 'Corrected relation.',
                },
            )
        assert not read_events(review_data.root)

    def test_unreviewed_correction_also_rejects_an_invalid_original_locator(self, review_data):
        review_data.write_source(line=1)
        with pytest.raises(ValueError, match='ChangedLocator'):
            review_data.decide('correct', replacement=review_data.replacement())
        assert not read_events(review_data.root)

    def test_correction_can_add_exact_context_from_an_existing_revision(self, review_data):
        revision = review_data.write_source(native=True)
        old = load_store(review_data.root / 'graph', history=True, include_notes=False)
        before = fingerprint(old, ASSERTION)
        quote = '# Note\r\nλ🙂 Work remains planned.\r\n'
        pin = source_pin(review_data.root, revision, quote, 0)
        event = review_data.decide(
            'correct', replacement=review_data.replacement(additional_sources=[pin])
        )
        store = load_store(review_data.root / 'graph', history=True, include_notes=False)
        assert fingerprint(store, ASSERTION) == before
        result = inspect_assertion(store, event['replacement_id'])
        assert result['status'] == 'Unreviewed'
        assert {e['quote'] for e in result['evidence']} == {'λ🙂 Work remains planned.', quote}
        assert inspect_assertion(store, ASSERTION)['lifecycle'] == 'Superseded'

    def test_additional_context_cannot_invent_or_ingest_a_revision(self, review_data):
        revision = review_data.write_source()
        pin = source_pin(review_data.root, revision, 'λ🙂 Work remains planned.', 8)
        pin['revision'] = 'urn:revision:unregistered'
        with pytest.raises(ValueError, match='Expected one .*found 0'):
            review_data.decide(
                'correct', replacement=review_data.replacement(additional_sources=[pin])
            )
        assert not read_events(review_data.root)

    def test_additional_context_requires_a_list_even_when_empty(self, review_data, subtests):
        review_data.write_source()
        for invalid in (None, {}, '', False):
            with (
                subtests.test(value=invalid),
                pytest.raises(ValueError, match='list of source pins'),
            ):
                review_data.decide(
                    'correct', replacement=review_data.replacement(additional_sources=invalid)
                )
        assert not read_events(review_data.root)

    def test_correction_cannot_change_a_registered_source_hash(self, review_data):
        revision = review_data.write_source()
        pin = source_pin(review_data.root, revision, 'λ🙂 Work remains planned.', 8)
        pin['sha256'] = '0' * 64
        before = (review_data.root / 'graph/additions.trig').read_bytes()

        with pytest.raises(ValueError, match='Additional correction source hash mismatch'):
            review_data.decide(
                'correct', replacement=review_data.replacement(additional_sources=[pin])
            )
        assert not read_events(review_data.root)
        assert (review_data.root / 'graph/additions.trig').read_bytes() == before

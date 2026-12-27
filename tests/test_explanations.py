"""Reviewed prose is revision-specific and cannot inherit permission or approval."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from support.explanations import DECISION

from knot.curating.provenance import source_pin
from knot.evaluation.explanations import answer, approve, history, prepare, revalidate, withdraw
from knot.evaluation.snapshot import canonical_hash
from knot.interfaces.access import AccessScope
from knot.shared.publication import dataset_lock
from knot.writing.notes import create_note, save_note


@pytest.mark.integration
class TestExplanations:
    def test_checkout_excludes_explanation_publication(self, explanation_data):
        root, request = explanation_data.root, explanation_data.request
        preview = prepare(root, request)
        with dataset_lock(root, exclusive=True):
            with pytest.raises(ValueError, match='publication'):
                approve(root, preview, reviewer='Reviewer', reason='Synthetic review')
        assert history(root, request) == []
        event = explanation_data.approve()
        with dataset_lock(root, exclusive=True):
            with pytest.raises(ValueError, match='publication'):
                withdraw(
                    root,
                    request,
                    expected=event['event_sha256'],
                    reviewer='Reviewer',
                    reason='Recheck',
                )
        assert history(root, request) == [event]

    def test_preview_is_readonly_and_approval_returns_exact_wording_and_authorship(
        self, explanation_data
    ):
        before = {p: p.read_bytes() for p in explanation_data.root.rglob('*') if p.is_file()}
        preview = prepare(explanation_data.root, explanation_data.request)
        assert preview['answer'] == explanation_data.note['body']
        assert before == {
            p: p.read_bytes() for p in explanation_data.root.rglob('*') if p.is_file()
        }
        assert answer(explanation_data.root, explanation_data.request)['status'] == 'unknown'
        review = explanation_data.approve()
        result = answer(explanation_data.root, explanation_data.request)
        assert result['status'] == 'approved'
        assert result['answer'] == explanation_data.note['body']
        assert result['author'] == 'Synthetic curator'
        assert result['review']['reviewer'] == 'Synthetic reviewer'
        assert result['review']['event_sha256'] == review['event_sha256']
        assert result == answer(explanation_data.root, explanation_data.request)
        assert result['sources'][0]['quote'] == explanation_data.source['body']
        assert 'not a delivery claim' in result['qualification']

    def test_withdrawal_revalidation_does_not_restore_old_text(self, explanation_data):
        event = explanation_data.approve()
        saved = answer(explanation_data.root, explanation_data.request)
        assert revalidate(explanation_data.root, saved)['status'] == 'unchanged'
        withdrawn = withdraw(
            explanation_data.root,
            explanation_data.request,
            expected=event['event_sha256'],
            reviewer='Synthetic reviewer',
            reason='Needs another review.',
        )
        assert withdrawn['action'] == 'withdraw'
        result = revalidate(explanation_data.root, saved)
        assert result['status'] == 'changed'
        assert result['current']['status'] == 'unknown'
        assert explanation_data.note['body'] not in json.dumps(result)
        assert len(list((explanation_data.root / 'reviews/explanations').rglob('*.json'))) == 2

    def test_note_edit_and_native_input_edit_require_fresh_review(self, explanation_data):
        explanation_data.approve()
        updated = save_note(
            explanation_data.root,
            explanation_data.note['note'],
            'A revised explanation.\n',
            expected=explanation_data.note['revision'],
            agent='Synthetic curator',
        )
        assert answer(explanation_data.root, explanation_data.request)['status'] == 'unknown'
        newer = {**explanation_data.request, 'revision': updated['revision']}
        assert answer(explanation_data.root, newer)['status'] == 'unknown'
        approve(
            explanation_data.root,
            prepare(explanation_data.root, newer),
            reviewer='Synthetic reviewer',
            reason='Rechecked.',
        )
        save_note(
            explanation_data.root,
            explanation_data.source['note'],
            'A correction to the account.\n',
            expected=explanation_data.source['revision'],
        )
        assert answer(explanation_data.root, newer)['status'] == 'unknown'
        with pytest.raises(ValueError, match='newer visible revision'):
            prepare(explanation_data.root, newer)

    def test_approval_requires_unaltered_current_preview_and_expected_review_state(
        self, explanation_data
    ):
        preview = prepare(explanation_data.root, explanation_data.request)
        altered = copy.deepcopy(preview)
        altered['answer'] = 'Unreviewed replacement'
        with pytest.raises(ValueError, match='content hash'):
            approve(explanation_data.root, altered, reviewer='Synthetic reviewer', reason='Test')
        explanation_data.approve()
        with pytest.raises(ValueError, match='review state changed'):
            approve(
                explanation_data.root,
                preview,
                reviewer='Synthetic reviewer',
                reason='Stale preview',
            )
        with pytest.raises(ValueError, match='No matching current approval'):
            withdraw(
                explanation_data.root,
                explanation_data.request,
                expected=None,
                reviewer='Synthetic reviewer',
                reason='Stale state',
            )

    def test_source_note_wrong_decision_and_extra_question_conditions_cannot_be_approved(
        self, explanation_data
    ):
        for request in (
            {**explanation_data.request, 'revision': explanation_data.source['revision']},
            {**explanation_data.request, 'decision': 'urn:example:another'},
            {
                **explanation_data.request,
                'question': explanation_data.request['question'] + ' Was it successful?',
            },
        ):
            with pytest.raises(
                ValueError, match='curated revision|Unsupported decision-explanation question'
            ):
                prepare(explanation_data.root, request)
        assert (
            answer(
                explanation_data.root,
                {**explanation_data.request, 'question': 'Why? Also prove delivery.'},
            )['status']
            == 'unsupported_question'
        )

    def test_grants_require_transitive_inputs_before_any_denied_body_read(self, explanation_data):
        explanation_data.approve()
        original = Path.read_bytes

        def guard(path):
            if path in (
                explanation_data.root / explanation_data.source['body_path'],
                explanation_data.root / explanation_data.note['body_path'],
            ):
                pytest.fail('Denied body read')
            return original(path)

        for scope in (AccessScope(), explanation_data.scope(explanation_data.note)):
            with patch.object(Path, 'read_bytes', guard):
                result = answer(explanation_data.root, explanation_data.request, scope=scope)
            assert result['status'] == 'unknown'
            assert 'Synthetic reviewer' not in json.dumps(result)
            assert explanation_data.source['revision'] not in json.dumps(result)
        allowed = answer(
            explanation_data.root,
            explanation_data.request,
            scope=explanation_data.scope(explanation_data.note, explanation_data.source),
        )
        assert allowed['status'] == 'approved'
        assert allowed['freshness'] == 'latest_granted_revisions; global_currentness_unknown'

    def test_hidden_successor_does_not_leak_but_a_granted_successor_invalidates(
        self, explanation_data
    ):
        explanation_data.approve()
        scope = explanation_data.scope(explanation_data.note, explanation_data.source)
        before = answer(explanation_data.root, explanation_data.request, scope=scope)
        updated = save_note(
            explanation_data.root,
            explanation_data.source['note'],
            'Later correction.\n',
            expected=explanation_data.source['revision'],
        )
        assert before == answer(explanation_data.root, explanation_data.request, scope=scope)
        after = answer(
            explanation_data.root,
            explanation_data.request,
            scope=explanation_data.scope(explanation_data.note, explanation_data.source, updated),
        )
        assert after['status'] == 'unknown'

    def test_corrupt_body_or_review_fails_without_saved_answer_fallback(self, explanation_data):
        event = explanation_data.approve()
        saved = answer(explanation_data.root, explanation_data.request)
        path = next((explanation_data.root / 'reviews/explanations').rglob('*.json'))
        value = json.loads(path.read_text())
        value['reason'] = 'Changed'
        path.write_text(json.dumps(value))
        with pytest.raises(ValueError, match='content hash'):
            revalidate(explanation_data.root, saved)
        path.write_text(json.dumps(event))
        (explanation_data.root / explanation_data.source['body_path']).write_text(
            'Changed source bytes'
        )
        with pytest.raises(ValueError, match='ChangedFile'):
            answer(explanation_data.root, explanation_data.request)

    def test_nested_derivation_needs_every_grant_and_current_native_input(self, explanation_data):
        pin = source_pin(
            explanation_data.root,
            explanation_data.note['revision'],
            explanation_data.note['body'],
            0,
        )
        nested = create_note(
            explanation_data.root,
            'The recorded choice was intended to reduce calls; delivery is unconfirmed.\n',
            title='Nested explanation',
            author='Synthetic curator',
            agent='Synthetic curator',
            entities=[DECISION],
            derivation={
                'method': 'synthesis',
                'qualification': 'Restates an attributed choice only.',
                'sources': [pin],
            },
        )
        request = {**explanation_data.request, 'revision': nested['revision']}
        approve(
            explanation_data.root,
            prepare(explanation_data.root, request),
            reviewer='Synthetic reviewer',
            reason='Verified full chain.',
        )
        assert (
            answer(
                explanation_data.root,
                request,
                scope=explanation_data.scope(nested, explanation_data.note),
            )['status']
            == 'unknown'
        )
        assert (
            answer(
                explanation_data.root,
                request,
                scope=explanation_data.scope(
                    nested, explanation_data.note, explanation_data.source
                ),
            )['status']
            == 'approved'
        )
        save_note(
            explanation_data.root,
            explanation_data.source['note'],
            'Corrected original.',
            expected=explanation_data.source['revision'],
        )
        assert answer(explanation_data.root, request)['status'] == 'unknown'

    def test_rehashed_preview_cannot_change_wording_and_malformed_chains_fail(
        self, explanation_data
    ):
        preview = prepare(explanation_data.root, explanation_data.request)
        preview['answer'] = 'Fabricated replacement'
        preview['preview_sha256'] = canonical_hash(
            {k: v for k, v in preview.items() if k != 'preview_sha256'}
        )
        with pytest.raises(ValueError, match='review state changed'):
            approve(explanation_data.root, preview, reviewer='Synthetic reviewer', reason='Test')
        event = explanation_data.approve()
        path = next((explanation_data.root / 'reviews/explanations').rglob('*.json'))
        fork = {**event, 'reason': 'A competing event'}
        fork['event_sha256'] = canonical_hash(
            {k: v for k, v in fork.items() if k != 'event_sha256'}
        )
        duplicate = path.parent / (fork['event_sha256'] + '.json')
        duplicate.write_text(json.dumps(fork))
        with pytest.raises(ValueError, match='branched'):
            history(explanation_data.root, explanation_data.request)
        duplicate.unlink()
        withdraw(
            explanation_data.root,
            explanation_data.request,
            expected=event['event_sha256'],
            reviewer='Synthetic reviewer',
            reason='Stop reuse',
        )
        path.unlink()
        with pytest.raises(ValueError, match='Incomplete'):
            history(explanation_data.root, explanation_data.request)

    def test_withdrawal_during_read_prevents_returning_a_stale_answer(self, explanation_data):
        from knot.evaluation.access import ScopedSnapshot

        event = explanation_data.approve()
        original = ScopedSnapshot.verify

        def changed(snapshot):
            original(snapshot)
            withdraw(
                explanation_data.root,
                explanation_data.request,
                expected=event['event_sha256'],
                reviewer='Synthetic reviewer',
                reason='Concurrent withdrawal',
            )

        with patch.object(ScopedSnapshot, 'verify', changed):
            with pytest.raises(ValueError, match='reviews changed'):
                answer(explanation_data.root, explanation_data.request)

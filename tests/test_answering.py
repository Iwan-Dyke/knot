"""The checked dispatcher selects artifacts, not an unconstrained client plan."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from support import explanations as fixture

from knot.evaluation import explanations
from knot.evaluation.answering import answer, revalidate
from knot.interfaces.access import AccessScope
from knot.writing.notes import create_note


@pytest.mark.integration
class TestAnswering:
    def test_unsupported_question_offers_navigation_without_an_answer_or_interpretation(
        self, answer_data
    ):
        answer_data.approve_wordings()
        question = 'Why was batching chosen?'
        result = answer(answer_data.root, question)
        assert result['status'] == 'unsupported_question'
        assert result['question'] == question
        assert result['request'] is None
        assert result['route'] is None
        assert 'answer' not in result
        assert 'result' not in result
        assert len(result['alternatives']) == 2
        assert 'not verified paraphrases' in result['alternatives_guidance']
        assert result == answer(answer_data.root, question)
        option = result['alternatives'][0]
        selected = answer(
            answer_data.root,
            option['question'],
            explanation_revision=option['explanation_revision'],
        )
        assert selected['answer'] == answer_data.explanation.note['body']

    def test_conditions_are_not_silently_dropped_when_showing_alternatives(self, answer_data):
        answer_data.approve_wordings()
        result = answer(answer_data.root, 'Why did we choose batching? Did it succeed?')
        assert result['status'] == 'unsupported_question'
        assert result['request'] is None
        assert 'answer' not in result
        assert result['alternatives']
        assert all('succeed' not in a['question'] for a in result['alternatives'])
        assert 'explicitly' in result['alternatives_guidance']

    def test_generic_question_words_do_not_suggest_an_unrelated_decision(self, answer_data):
        answer_data.approve_wordings()
        for question in ('Why did we choose streaming?', 'What should I cook for dinner?'):
            assert answer(answer_data.root, question)['alternatives'] == []

    def test_long_question_uses_decision_name_without_interpreting_extra_conditions(
        self, answer_data
    ):
        answer_data.approve_wordings()
        question = 'What trade-off led to batching while the temporary staff were available?'
        result = answer(answer_data.root, question)
        assert result['status'] == 'unsupported_question'
        assert result['question'] == question
        assert result['route'] is None
        assert result['request'] is None
        assert 'answer' not in result
        assert len(result['alternatives']) == 2
        selected = result['alternatives'][0]
        assert (
            answer(
                answer_data.root,
                selected['question'],
                explanation_revision=selected['explanation_revision'],
            )['answer']
            == answer_data.explanation.note['body']
        )

    def test_visible_alternate_label_finds_wordings_without_that_label(self, answer_data):
        answer_data.approve_wordings()
        answer_data.add_label('Bulk dispatch')
        result = answer(
            answer_data.root, 'What motivated bulk dispatch when resources were limited?'
        )
        assert result['status'] == 'unsupported_question'
        assert {a['decision'] for a in result['alternatives']} == {fixture.DECISION}
        assert all('bulk' not in a['question'] for a in result['alternatives'])

    def test_shared_label_keeps_distinct_decisions_as_choices(self, answer_data):
        answer_data.approve_wordings()
        answer_data.add_label('Bulk dispatch')
        decision = 'urn:example:decision:retry-batching'
        answer_data.add_label('Bulk dispatch', decision)
        note = create_note(
            answer_data.root,
            'The same account also describes batching retries to reduce calls.\n',
            title='Retry rationale',
            author='Synthetic curator',
            agent='Synthetic curator',
            entities=[decision],
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'A synthetic shared-label example.',
                'sources': [answer_data.explanation.pin],
            },
        )
        answer_data.approve_wordings(
            {
                'decision': decision,
                'revision': note['revision'],
                'question': f'Why was decision "{decision}" chosen?',
            },
            ['Why did we batch retries?'],
        )
        question = 'What motivated bulk dispatch when resources were limited?'
        result = answer(answer_data.root, question)
        assert result['status'] == 'unsupported_question'
        assert result['request'] is None
        assert {a['decision'] for a in result['alternatives']} == {fixture.DECISION, decision}
        assert result == answer(answer_data.root, question)

    def test_curated_title_supplies_context_without_searching_unapproved_bodies(self, answer_data):
        from knot.writing.notes import save_note

        revised = save_note(
            answer_data.root,
            answer_data.explanation.note['note'],
            answer_data.explanation.note['body'],
            expected=answer_data.explanation.note['revision'],
            title='Weekend release scheduling',
            agent='Synthetic curator',
        )
        request = {**answer_data.explanation.request, 'revision': revised['revision']}
        question = 'What about weekend release scheduling?'
        assert answer(answer_data.root, question)['alternatives'] == []
        answer_data.approve_wordings(request)
        result = answer(answer_data.root, question)
        assert {a['explanation_revision'] for a in result['alternatives']} == {revised['revision']}
        assert 'answer' not in result

    def test_generic_metadata_descriptors_do_not_offer_unrelated_wordings(self, answer_data):
        answer_data.approve_wordings()
        answer_data.add_label('Batching project source account')
        for question in (
            'Can a source note approve an answer automatically?',
            'What explanation is next for this project?',
        ):
            assert answer(answer_data.root, question)['alternatives'] == []

    def test_hidden_alternate_label_cannot_change_scoped_navigation(self, answer_data):
        answer_data.approve_wordings()
        scope = answer_data.explanation.scope(
            answer_data.explanation.note, answer_data.explanation.source
        )
        question = 'What motivated bulk dispatch when resources were limited?'
        before = answer(answer_data.root, question, scope=scope)
        answer_data.add_label('Bulk dispatch')
        assert before == answer(answer_data.root, question, scope=scope)
        assert answer(answer_data.root, question)['alternatives']

    def test_metadata_match_still_requires_current_approval_and_evidence(self, answer_data):
        answer_data.add_label('Bulk dispatch')
        question = 'What motivated bulk dispatch when resources were limited?'
        assert answer(answer_data.root, question)['alternatives'] == []
        event = answer_data.approve_wordings()
        saved = answer(answer_data.root, question)
        assert saved['alternatives']
        explanations.withdraw(
            answer_data.root,
            answer_data.explanation.request,
            expected=event['event_sha256'],
            reviewer='Synthetic reviewer',
            reason='Needs another review.',
        )
        current = revalidate(answer_data.root, saved)
        assert current['status'] == 'changed'
        assert current['current']['alternatives'] == []
        answer_data.approve_wordings()
        (answer_data.root / answer_data.explanation.source['body_path']).write_text(
            'Corrupted source'
        )
        with pytest.raises(ValueError, match='ChangedFile'):
            answer(answer_data.root, question)

    def test_stale_explanation_is_not_offered_as_an_available_alternative(self, answer_data):
        from knot.writing.notes import save_note

        answer_data.approve_wordings()
        save_note(
            answer_data.root,
            answer_data.explanation.source['note'],
            'Corrected source.',
            expected=answer_data.explanation.source['revision'],
        )
        result = answer(answer_data.root, 'Explain the batching choice')
        assert result['status'] == 'unsupported_question'
        assert result['alternatives'] == []

    def test_revalidation_removes_withdrawn_alternatives_without_returning_an_answer(
        self, answer_data
    ):
        event = answer_data.approve_wordings()
        saved = answer(answer_data.root, 'Explain the batching choice')
        assert saved['alternatives']
        explanations.withdraw(
            answer_data.root,
            answer_data.explanation.request,
            expected=event['event_sha256'],
            reviewer='Synthetic reviewer',
            reason='Withdraw this answer.',
        )
        current = revalidate(answer_data.root, saved)
        assert current['status'] == 'changed'
        assert current['current']['status'] == 'unsupported_question'
        assert current['current']['alternatives'] == []
        assert 'answer' not in current['current']

    def test_hidden_alternatives_and_missing_grants_cannot_leak_through_navigation(
        self, answer_data
    ):
        answer_data.approve_wordings()
        scope = answer_data.explanation.scope(
            answer_data.explanation.note, answer_data.explanation.source
        )
        question = 'Explain the batching choice'
        saved = answer(answer_data.root, question, scope=scope)
        _, hidden, _ = answer_data.another()
        answer_data.approve_wordings(hidden)
        original = explanations.history

        def guarded(root, request):
            assert request != hidden
            return original(root, request)

        with patch('knot.evaluation.answering.explanations.history', side_effect=guarded):
            assert saved == answer(answer_data.root, question, scope=scope)
        denied = answer(
            answer_data.root,
            question,
            scope=answer_data.explanation.scope(answer_data.explanation.note),
        )
        assert denied['alternatives'] == []
        assert answer_data.explanation.note['revision'] not in json.dumps(denied)

    def test_alternatives_are_bounded_and_report_possible_omissions(self, answer_data):
        answer_data.approve_wordings(
            wordings=[
                'Why choose batching?',
                'Why was batching chosen?',
                'What makes batching preferable?',
                'Why prefer batching?',
                'Why use batching?',
                'What is the reason for batching?',
            ]
        )
        result = answer(answer_data.root, 'Explain the batching choice')
        assert len(result['alternatives']) == 5
        assert result['alternatives_truncated']
        assert 'answer' not in result

    def test_changed_sources_during_alternative_checks_fail_instead_of_returning_stale_choices(
        self,
        answer_data,
    ):
        answer_data.approve_wordings()
        original = explanations.answer

        def changing(*args, **kwargs):
            result = original(*args, **kwargs)
            (answer_data.root / answer_data.explanation.source['body_path']).write_text(
                'Changed during navigation'
            )
            return result

        with patch('knot.evaluation.answering.explanations.answer', side_effect=changing):
            with pytest.raises(ValueError, match='Inputs changed'):
                answer(answer_data.root, 'Explain the batching choice')

    def test_alternative_validation_work_is_bounded_separately_from_results(self, answer_data):
        answer_data.approve_wordings()
        _, request, _ = answer_data.another()
        answer_data.approve_wordings(request)
        with (
            patch('knot.evaluation.answering.MAX_ALTERNATIVE_CHECKS', 1),
            patch(
                'knot.evaluation.answering.explanations.answer', wraps=explanations.answer
            ) as execute,
        ):
            result = answer(answer_data.root, 'Explain the batching choice')
            assert execute.call_count == 1
            assert result['alternatives_truncated']
            assert result['alternatives']
            assert result['request'] is None

    def test_corrupt_candidate_evidence_is_not_silently_offered_or_skipped(self, answer_data):
        answer_data.approve_wordings()
        (answer_data.root / answer_data.explanation.source['body_path']).write_text(
            'Corrupted source'
        )
        with pytest.raises(ValueError, match='ChangedFile'):
            answer(answer_data.root, 'Explain the batching choice')

    def test_routes_visible_name_to_one_approved_revision_without_rephrasing(self, answer_data):
        answer_data.explanation.approve()
        result = answer(answer_data.root, answer_data.question)
        assert result['status'] == 'answered'
        assert result['route'] == 'decision_explanation'
        assert result['request'] == answer_data.explanation.request
        assert result['answer'] == answer_data.explanation.note['body']
        assert result['result']['answer'] == result['answer']
        assert result == answer(answer_data.root, answer_data.question)
        assert [s['check'] for s in result['steps']] == [
            'question_contract',
            'decision_selection',
            'approved_artifact_selection',
            'artifact_execution',
        ]

    def test_unapproved_and_denied_content_is_not_read_or_offered_as_an_answer(self, answer_data):
        original = Path.read_bytes

        def guarded(path):
            if path in (
                answer_data.root / answer_data.explanation.note['body_path'],
                answer_data.root / answer_data.explanation.source['body_path'],
            ):
                pytest.fail('Unapproved or denied body read')
            return original(path)

        with patch.object(Path, 'read_bytes', guarded):
            result = answer(answer_data.root, answer_data.question)
        assert result['status'] == 'unknown'
        assert 'answer' not in result
        answer_data.explanation.approve()
        with patch.object(Path, 'read_bytes', guarded):
            result = answer(
                answer_data.root,
                f'Why was decision "{fixture.DECISION}" chosen?',
                scope=AccessScope(),
            )
        assert result['status'] == 'unknown'
        assert answer_data.explanation.note['revision'] not in json.dumps(result)

    def test_multiple_approvals_require_selection_and_revalidation_resolves_again(
        self, answer_data
    ):
        answer_data.explanation.approve()
        saved = answer(answer_data.root, answer_data.question)
        other, _, _ = answer_data.another()
        current = answer(answer_data.root, answer_data.question)
        assert current['status'] == 'needs_selection'
        assert len(current['choices']) == 2
        assert 'answer' not in current
        selected = answer(
            answer_data.root, answer_data.question, explanation_revision=other['revision']
        )
        assert selected['answer'] == other['body']
        checked = revalidate(answer_data.root, saved)
        assert checked['status'] == 'changed'
        assert checked['outcomes_unchanged'] is None
        assert 'answer' not in checked['current']

    def test_hidden_artifact_does_not_change_scoped_result_or_reveal_its_reviews(self, answer_data):
        answer_data.explanation.approve()
        scope = answer_data.explanation.scope(
            answer_data.explanation.note, answer_data.explanation.source
        )
        question = answer_data.explanation.request['question']
        before = answer(answer_data.root, question, scope=scope)
        assert before['status'] == 'answered'
        hidden, request, _ = answer_data.another()
        original = explanations.history

        def guarded(root, value):
            assert value != request
            return original(root, value)

        with patch('knot.evaluation.answering.explanations.history', side_effect=guarded):
            assert before == answer(answer_data.root, question, scope=scope)
        assert hidden['revision'] not in json.dumps(before)

    def test_extra_conditions_cannot_execute_a_narrower_question(self, answer_data):
        with patch('knot.evaluation.answering.explanations.answer') as run:
            for text in (
                answer_data.question + ' Was delivery successful?',
                answer_data.question[:-1] + ' before 2024?',
                'Which decision was best?',
            ):
                assert answer(answer_data.root, text)['status'] == 'unsupported_question'
            run.assert_not_called()

    def test_candidate_limit_cannot_choose_from_incomplete_enumeration(self, answer_data):
        answer_data.explanation.approve()
        answer_data.another()
        with patch('knot.evaluation.answering.MAX_CANDIDATES', 1):
            result = answer(answer_data.root, answer_data.question)
        assert result['status'] == 'unknown'
        assert result['reasons'] == ['candidate_budget']
        assert 'answer' not in result

    def test_review_changes_during_selection_prevent_stale_answers(self, answer_data):
        answer_data.explanation.approve()
        _, request, event = answer_data.another()
        original = explanations.answer
        changed = False

        def changing(*args, **kwargs):
            nonlocal changed
            result = original(*args, **kwargs)
            if not changed:
                explanations.withdraw(
                    answer_data.root,
                    request,
                    expected=event['event_sha256'],
                    reviewer='Synthetic reviewer',
                    reason='Concurrent withdrawal',
                )
                changed = True
            return result

        with patch('knot.evaluation.answering.explanations.answer', side_effect=changing):
            with pytest.raises(ValueError, match='reviews changed'):
                answer(answer_data.root, answer_data.question)

    def test_corrupt_approved_artifact_is_not_silently_skipped(self, answer_data):
        answer_data.explanation.approve()
        (answer_data.root / answer_data.explanation.source['body_path']).write_text('Corrupt bytes')
        with pytest.raises(ValueError, match='ChangedFile'):
            answer(answer_data.root, answer_data.question)

    def test_source_change_after_artifact_execution_prevents_returning_answer(self, answer_data):
        answer_data.explanation.approve()
        original = explanations.answer

        def changing(*args, **kwargs):
            result = original(*args, **kwargs)
            (answer_data.root / answer_data.explanation.source['body_path']).write_text(
                'Changed during selection'
            )
            return result

        with patch('knot.evaluation.answering.explanations.answer', side_effect=changing):
            with pytest.raises(ValueError, match='Inputs changed'):
                answer(answer_data.root, answer_data.question)

    def test_coverage_routes_to_existing_interpretation_and_receipt(
        self, answer_data, question_data
    ):
        f = question_data
        result = answer(f.root, f.question)
        assert result['route'] == 'framework_coverage'
        assert result['status'] == 'answered'
        assert result['answer'] == result['result']['answer']
        assert result['request'] == result['result']['request']
        with pytest.raises(ValueError, match='cannot qualify a coverage question'):
            answer(
                f.root, f.question, explanation_revision=answer_data.explanation.note['revision']
            )

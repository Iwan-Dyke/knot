"""Checked question interpretation and fixed answers over the coverage rule."""

from __future__ import annotations

import contextlib
import io
import json
from unittest.mock import patch

import pytest
from support import evaluation as fixture

from knot.evaluation.questions import answer_question
from knot.graph.rdf import LABEL, VOCAB
from knot.interfaces.access import AccessScope
from knot.interfaces.note_cli import main


@pytest.mark.integration
class TestAnswerQuestion:
    def test_question_resolves_exact_request_and_renders_attributed_support(self, question_data):
        before = {p: p.read_bytes() for p in question_data.root.rglob('*') if p.is_file()}
        result = answer_question(question_data.root, question_data.question)
        assert result['status'] == 'evaluated'
        assert result['question'] == question_data.question
        assert result['request']['subject'] == fixture.PROJECT
        assert result['request']['criteria'] == [fixture.CRITERIA[0]]
        assert result['request']['framework_revision'] == fixture.REVISION
        assert result['request'] == result['evaluation']['request']
        assert result['evaluation']['criteria'][0]['outcome'] == 'support_found'
        assert 'attributed assessment' in result['answer']
        assert 'not proof of capability' in result['answer']
        assert 'limited scope' in json.dumps(result['evaluation']['assertions'])
        from knot.evaluation.snapshot import canonical_hash

        assert result['answer_sha256'] == canonical_hash(
            {key: value for key, value in result.items() if key != 'answer_sha256'}
        )
        assert result == answer_question(question_data.root, question_data.question)
        assert before == {p: p.read_bytes() for p in question_data.root.rglob('*') if p.is_file()}

    def test_unsupported_wording_or_extra_conditions_never_run_the_evaluator(
        self, question_data, subtests
    ):
        for question in (
            'What evidence supports my skills?',
            question_data.question[:-1] + ' before 2024?',
            question_data.question + ' Also prove that I am an expert.',
            question_data.question.replace('reviewed support', 'independently verified competence'),
        ):
            with (
                subtests.test(question=question),
                patch('knot.evaluation.questions.evaluate') as run,
            ):
                result = answer_question(question_data.root / 'does-not-exist', question)
                assert result['status'] == 'unsupported_question'
                assert result['request'] is None
                assert 'evaluation' not in result
                run.assert_not_called()

    def test_ambiguous_and_missing_labels_do_not_guess_or_execute(self, question_data):
        question_data.coverage.data.add(fixture.CRITERIA[1], LABEL, 'Safe changes', literal=True)
        question_data.coverage.save()
        with patch('knot.evaluation.questions.evaluate') as run:
            ambiguous = answer_question(question_data.root, question_data.question)
            missing = answer_question(
                question_data.root, question_data.question.replace('Falcon', 'Unknown')
            )
            run.assert_not_called()
        assert ambiguous['status'] == 'needs_selection'
        assert ambiguous['choices']['criterion'] == list(fixture.CRITERIA)
        assert missing['status'] == 'needs_selection'
        assert missing['choices']['subject'] == []
        assert missing['request'] is None

    def test_multiple_framework_revisions_require_explicit_selection(self, question_data):
        aid = question_data.coverage.claim(
            'urn:example:definition:new',
            fixture.CRITERIA[0],
            fixture.DEFINITION,
            'A changed definition.',
            'A changed definition.',
            literal=True,
        )
        question_data.coverage.data.add(aid, VOCAB + 'recordKind', VOCAB + 'FrameworkDefinition')
        question_data.coverage.data.add(aid, VOCAB + 'framework', fixture.FRAMEWORK)
        question_data.coverage.save()
        question_data.coverage.accept(aid)
        ambiguous = answer_question(question_data.root, question_data.question)
        assert ambiguous['status'] == 'needs_selection'
        assert len(ambiguous['choices']['framework_revision']) == 2
        selected = question_data.question[:-1] + (
            f' in framework "{fixture.FRAMEWORK}" at revision "{fixture.REVISION}"?'
        )
        result = answer_question(question_data.root, selected)
        assert result['status'] == 'evaluated'
        assert result['request']['framework_revision'] == fixture.REVISION

    def test_empty_scope_discloses_no_resolution_choices_or_hidden_changes(self, question_data):
        before = answer_question(question_data.root, question_data.question, scope=AccessScope())
        assert before['choices'] == {'subject': [], 'criterion': []}
        assert fixture.PROJECT not in json.dumps(before)
        question_data.coverage.data.add('urn:example:hidden', LABEL, 'Falcon', literal=True)
        question_data.coverage.save()
        assert before == answer_question(
            question_data.root, question_data.question, scope=AccessScope()
        )

    def test_explicit_iris_can_return_scoped_unknown_without_resolution_leaks(self, question_data):
        question = (
            f'Does project "{fixture.PROJECT}" have reviewed support for criterion '
            f'"{fixture.CRITERIA[0]}" in framework "{fixture.FRAMEWORK}" '
            f'at revision "{fixture.REVISION}"?'
        )
        result = answer_question(question_data.root, question, scope=AccessScope())
        assert result['status'] == 'evaluated'
        assert result['evaluation']['criteria'][0]['outcome'] == 'unknown'
        assert 'unknown' in result['answer']
        assert not result['evaluation']['assertions']

    def test_cli_question_path_prints_interpretation_and_complete_receipt(self, question_data):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(
                [
                    '--data-root',
                    str(question_data.root),
                    'evaluate',
                    '--question',
                    question_data.question,
                ]
            )
        result = json.loads(output.getvalue())
        assert result['status'] == 'evaluated'
        assert result['request']['subject'] == fixture.PROJECT
        assert fixture.SUPPORT in result['evaluation']['assertions']

    def test_no_mapping_answer_retains_scope_and_does_not_claim_incapability(self, question_data):
        question = (
            f'What reviewed support does project "{fixture.PROJECT}" have for criterion '
            f'"{fixture.CRITERIA[1]}"?'
        )
        result = answer_question(question_data.root, question)
        assert result['evaluation']['criteria'][0]['outcome'] == 'no_qualifying_support'
        assert 'evaluated scope' in result['answer']
        assert 'does not establish lack of capability' in result['answer']

    def test_resolution_change_during_execution_fails_instead_of_returning_stale_interpretation(
        self,
        question_data,
    ):
        from knot.evaluation.engine import evaluate

        def mutate(root, request, *, scope):
            result = evaluate(root, request, scope=scope)
            question_data.coverage.data.add(
                fixture.CRITERIA[1], LABEL, 'Safe changes', literal=True
            )
            question_data.coverage.save()
            return result

        with patch('knot.evaluation.questions.evaluate', side_effect=mutate):
            with pytest.raises(ValueError, match='Inputs changed'):
                answer_question(question_data.root, question_data.question)

    def test_corrupt_evidence_fails_without_a_fixed_positive_answer(self, question_data):
        (question_data.root / 'sources/framework.txt').write_text('Changed source')
        with pytest.raises(ValueError, match='ChangedFile'):
            answer_question(question_data.root, question_data.question)

    def test_text_output_preserves_interpretation_and_the_complete_receipt(self, question_data):
        from knot.evaluation.render import render

        result = answer_question(question_data.root, question_data.question)
        text = render(result)
        assert text.startswith(result['answer'])
        assert json.loads(text.split('\n\n', 1)[1]) == result

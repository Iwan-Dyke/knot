"""Ranking details returned to Python callers."""

from __future__ import annotations

import pytest

from knot.retrieval_engine.ranking import _Question


class TestSubjectScoring:
    @pytest.mark.parametrize(('label', 'expected'), [('North station', True), ('South', False)])
    def test_explicit_subject_match_precedes_the_ordinary_score_fields(self, label, expected):
        question = 'What supports project "North station"?'
        scorer = _Question(question, [], constrain_subject=True)
        score = scorer.score('The trial remains open.', labels=label)
        ordinary = _Question(question, []).score('The trial remains open.', labels=label)

        assert list(score) == ['subject_match', *ordinary]
        assert 'subject_match' not in ordinary
        assert score == {'subject_match': expected, **ordinary}

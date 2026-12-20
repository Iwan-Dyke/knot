from __future__ import annotations

import pytest
from support import retrieval_evaluation as evaluation


@pytest.mark.integration
class TestRetrievalEvaluation:
    def test_frozen_questions_expose_unlinked_evidence_and_distractors(self):
        report = evaluation.evaluate(runs=1, include_context=True)
        linked, unlinked, distractor = report['cases']
        assert linked['methods']['graph']['recall'] == 1
        assert unlinked['methods']['graph']['recall'] == 0
        assert unlinked['methods']['full_text']['recall'] == 1
        assert unlinked['methods']['hybrid']['recall'] == 1
        assert distractor['methods']['full_text']['irrelevant_evidence']
        assert not report['review_effort']['independently_labelled']
        for case in report['cases']:
            for method in case['methods'].values():
                assert method['characters'] <= report['max_chars']
                assert method['context']['usage']['passages'] <= report['max_passages']
                assert (
                    method['citation_integrity']['valid'] == method['citation_integrity']['checked']
                )
                assert method['unsupported_conclusions'] is None

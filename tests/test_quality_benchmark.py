from __future__ import annotations

import pytest
from retrieval_fixture import SEED, make_fixture
from support import quality_evaluation as QUALITY

from knot.inventory import digest


@pytest.mark.integration
class TestQualityBenchmark:
    def test_candidate_positions_distinguish_generation_retention_and_budget_loss(self, tmp_path):
        root = tmp_path
        make_fixture(root)
        path = root / 'sources/unlinked.md'
        text = path.read_text()
        quote = 'Retries remain untested.'
        start = text.index(quote)
        manifest = {
            'label_author': 'Synthetic test',
            'independently_reviewed': False,
            'questions': [
                {
                    'id': 'retry',
                    'question': 'What Orion retries remain untested?',
                    'seed': SEED,
                    'judgements': [
                        {
                            'path': 'sources/unlinked.md',
                            'sha256': digest(path.read_bytes()),
                            'quote': quote,
                            'character_offset': start,
                            'start_line': text[:start].count('\n') + 1,
                            'judgement': 'Relevant',
                            'qualification': True,
                        }
                    ],
                }
            ],
        }
        report = QUALITY.evaluate(root, manifest, runs=2, max_chars=2000)
        method = report['cases'][0]['methods']['text']
        position = method['candidate_positions']['text']['labels'][0]
        assert position['generated']
        assert position['ranked'] == [1]
        assert position['retained'] == [1]
        assert method['retained_relevant_omitted'] == [0]
        assert method['qualifications_missed'] == [0]
        assert method['latency_with_diagnostics']['median_ms'] >= method['latency']['median_ms']

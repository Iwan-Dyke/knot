from __future__ import annotations

import copy

import pytest
from retrieval_fixture import make_fixture

from knot.curating.provenance import source_pin
from knot.diagnostics.curation import diagnose
from knot.notes import create_note
from knot.retrieval_engine.policy import Policy
from knot.retrieval_engine.service import retrieve
from knot.shared.storage import digest


@pytest.mark.integration
class TestCurationDiagnostic:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path
        make_fixture(self.root)
        self.quote = 'The trial succeeded, but only on the sampled inputs.'
        self.source = create_note(self.root, self.quote, title='Notes')
        pin = source_pin(self.root, self.source['revision'], self.quote, 0)
        self.label = {
            'path': self.source['body_path'],
            'sha256': pin['text_sha256'],
            'quote': self.quote,
            'character_offset': 0,
            'start_line': 1,
            'judgement': 'Relevant',
            'qualification': True,
        }
        self.manifest = {
            'questions': [
                {'id': key, 'question': text, 'judgements': [self.label]}
                for key, text in [('a', 'Trial succeeded?'), ('b', 'Scope?'), ('c', 'Limitations?')]
            ]
        }
        self.empty = {'passages': {}, 'sources': {}}
        self.results = [
            {'id': 'a', 'result': retrieve(self.root, self.source['note'], Policy())},
            {'id': 'b', 'result': self.empty},
            {'id': 'c', 'result': self.empty},
        ]

    def curate(self, quote):
        return create_note(
            self.root,
            'A trial account with a limited scope.',
            title='Trial context',
            author='Synthetic curator',
            agent='Test',
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'An account, not independent validation.',
                'sources': [source_pin(self.root, self.source['revision'], quote, 0)],
            },
        )

    def inventory(self):
        return {
            p.relative_to(self.root).as_posix(): digest(p.read_bytes())
            for p in self.root.rglob('*')
            if p.is_file()
        }

    def test_change_after_preparation_invalidates_diagnostics(self, monkeypatch):
        from knot.diagnostics import curation
        from knot.shared.generation import DatasetChanged

        prepare = curation._prepare

        def change(*args, **kwargs):
            result = prepare(*args, **kwargs)
            create_note(self.root, 'Intervening capture')
            return result

        monkeypatch.setattr(curation, '_prepare', change)
        with pytest.raises(DatasetChanged, match='retry'):
            diagnose(self.root, self.manifest, self.results)

    def test_verified_repeated_failures_produce_reviewable_read_only_recommendations(self):
        before = self.inventory()
        report = diagnose(self.root, self.manifest, self.results)
        assert before == self.inventory()
        assert report == diagnose(self.root, self.manifest, self.results)
        assert len(report['recommendations']) == 1
        item = report['recommendations'][0]
        assert item['evidence'] == self.label
        assert item['missed_questions'] == ['b', 'c']
        assert set(item['signals']) == {
            'generic_title',
            'no_covering_curated_span',
            'repeated_failure',
            'wording_sensitivity',
        }
        assert item['human_review_required']
        assert item['why_retrieval_may_improve']
        assert item['smallest_proposed_correction']

    def test_partial_qualification_pin_is_review_prompt_not_semantic_verdict(self):
        self.curate('The trial succeeded')
        item = diagnose(self.root, self.manifest, self.results)['recommendations'][0]
        assert 'partial_qualified_context' in item['signals']
        assert 'not establish' in item['limitations']

    def test_existing_covering_description_prevents_redundant_summary_recommendation(self):
        self.curate(self.quote)
        item = diagnose(self.root, self.manifest, self.results)['recommendations'][0]
        assert 'no_covering_curated_span' not in item['signals']
        assert 'partial_qualified_context' not in item['signals']
        assert 'existing' in item['smallest_proposed_correction']

    def test_a_labelled_curated_note_does_not_need_another_description_of_itself(self):
        curated = self.curate(self.quote)
        label = {
            **self.label,
            'path': curated['body_path'],
            'sha256': curated['body_sha256'],
            'quote': curated['body'],
        }
        manifest = copy.deepcopy(self.manifest)
        for question in manifest['questions']:
            question['judgements'] = [label]
        results = [{'id': q['id'], 'result': self.empty} for q in manifest['questions']]
        item = diagnose(self.root, manifest, results)['recommendations'][0]
        assert 'no_covering_curated_span' not in item['signals']
        assert 'existing curated note' in item['smallest_proposed_correction']

    def test_unmeasured_and_successful_sources_do_not_trigger_curation_work(self):
        create_note(self.root, 'Unrelated personal note.', title='Notes')
        results = [
            {'id': q['id'], 'result': self.results[0]['result']} for q in self.manifest['questions']
        ]
        assert diagnose(self.root, self.manifest, results)['recommendations'] == []

    def test_partial_or_duplicated_runs_and_invalid_evidence_fail(self):
        for results in [self.results[:1], [*self.results, self.results[0]]]:
            with pytest.raises(ValueError, match='one captured response'):
                diagnose(self.root, self.manifest, results)
        bad = copy.deepcopy(self.results)
        next(iter(bad[0]['result']['sources'].values()))['sha256'] = '0' * 64
        with pytest.raises(ValueError, match='integrity check'):
            diagnose(self.root, self.manifest, bad)

"""Synthetic acceptance tests for the read-only coverage pilot."""

from __future__ import annotations

import contextlib
import io
import json
from dataclasses import replace
from unittest.mock import patch

import pytest
from support.evaluation import CRITERIA, PROJECT, SUPPORT

from knot.curating.provenance import source_pin
from knot.evaluation import CoverageRequest, evaluate, render
from knot.graph.rdf import VOCAB
from knot.interfaces.note_cli import main
from knot.retrieval_engine.policy import Policy
from knot.retrieval_engine.service import retrieve
from knot.reviewing.writer import decide
from knot.shared.storage import digest
from knot.writing.notes import create_note


@pytest.mark.integration
class TestCoverage:
    def test_support_and_bounded_absence_preserve_assessment_and_review(self, coverage_data):
        result = evaluate(coverage_data.root, coverage_data.request)
        assert coverage_data.states(result) == ['support_found', 'no_qualifying_support']
        assert result['complete']
        premise = result['assertions'][SUPPORT]
        assert premise['meaning'] == 'Assessment'
        assert premise['origin'] == 'Explicit'
        assert premise['attributed_to'] == ['Synthetic curator']
        assert premise['reviews'][-1]['reviewer'] == 'Synthetic reviewer'
        assert 'limited scope' in premise['sources'][0]['quote']
        assert 'recorded mapping coverage' in render(result)
        assert SUPPORT in render(result)

    def test_repeatability_and_no_dataset_writes(self, coverage_data):
        before = {
            p.relative_to(coverage_data.root): p.read_bytes()
            for p in coverage_data.root.rglob('*')
            if p.is_file()
        }
        first = evaluate(coverage_data.root, coverage_data.request)
        assert first == evaluate(coverage_data.root, coverage_data.request)
        after = {
            p.relative_to(coverage_data.root): p.read_bytes()
            for p in coverage_data.root.rglob('*')
            if p.is_file()
        }
        assert before == after

    def test_unreviewed_mapping_is_not_support_and_new_acceptance_changes_receipt(
        self, coverage_data
    ):
        aid = coverage_data.claim(
            'urn:example:new', PROJECT, VOCAB + 'supports', CRITERIA[1], 'Another assessment.'
        )
        coverage_data.save()
        first = evaluate(coverage_data.root, coverage_data.request)
        assert coverage_data.states(first)[1] == 'no_qualifying_support'
        coverage_data.accept(aid)
        second = evaluate(coverage_data.root, coverage_data.request)
        assert coverage_data.states(second)[1] == 'support_found'
        assert first['receipt_sha256'] != second['receipt_sha256']

    def test_rejected_mapping_is_not_support(self, coverage_data):
        decide(
            coverage_data.root, SUPPORT, 'reject', reviewer='Synthetic reviewer', reason='Withdrawn'
        )
        assert (
            coverage_data.states(evaluate(coverage_data.root, coverage_data.request))[0]
            == 'no_qualifying_support'
        )

    def test_unreviewed_definition_and_wrong_revision_are_unknown(self, coverage_data):
        decide(
            coverage_data.root,
            'urn:example:definition:1',
            'reject',
            reviewer='Synthetic reviewer',
            reason='Needs review',
        )
        assert (
            coverage_data.states(evaluate(coverage_data.root, coverage_data.request))[1]
            == 'unknown'
        )
        assert (
            'missing_reviewed_definition'
            in evaluate(coverage_data.root, coverage_data.request)['criteria'][1]['reasons']
        )
        result = evaluate(
            coverage_data.root,
            replace(coverage_data.request, framework_revision='urn:example:wrong'),
        )
        assert coverage_data.states(result) == ['unknown', 'unknown']

    def test_assertion_and_source_budgets_never_produce_absence(self, coverage_data, subtests):
        for request in (
            replace(coverage_data.request, max_assertions=1),
            replace(coverage_data.request, max_sources=1),
        ):
            with subtests.test(request=request):
                result = evaluate(coverage_data.root, request)
                assert not result['complete']
                assert 'no_qualifying_support' not in coverage_data.states(result)
                for row in result['criteria']:
                    assert 'missing_reviewed_definition' not in row['reasons']

    def test_source_budget_before_definition_check_does_not_claim_missing_definition(
        self, coverage_data
    ):
        aid = coverage_data.claim(
            'urn:example:aaa-support',
            PROJECT,
            VOCAB + 'supports',
            CRITERIA[0],
            'Another assessment, ordered before the definitions.',
        )
        coverage_data.save()
        coverage_data.accept(aid)
        result = evaluate(coverage_data.root, replace(coverage_data.request, max_sources=1))
        assert coverage_data.states(result) == ['unknown', 'unknown']
        for row in result['criteria']:
            assert row['reasons'] == ['source_budget']

    def test_temporal_request_abstains(self, coverage_data):
        result = evaluate(coverage_data.root, replace(coverage_data.request, as_of='2025-01-01'))
        assert coverage_data.states(result) == ['unknown', 'unknown']
        assert 'unsupported_temporal_scope' in result['reasons']
        for row in result['criteria']:
            assert row['reasons'] == ['unsupported_temporal_scope']

    def test_scoped_access_is_rejected_before_reading(self, coverage_data):
        with patch('knot.evaluation.engine.load_store', side_effect=AssertionError('read')):
            with pytest.raises(ValueError, match='owner-local'):
                evaluate(coverage_data.root, coverage_data.request, scope=object())

    def test_corrupt_source_and_review_fail_loudly(self, coverage_data):
        path = coverage_data.root / ('sources/' + digest(SUPPORT.encode()) + '.txt')
        path.write_text('Changed')
        with pytest.raises(ValueError, match='ChangedFile'):
            evaluate(coverage_data.root, coverage_data.request)
        coverage_data.data.add(SUPPORT, VOCAB + 'extraMetadata', 'changed', literal=True)
        coverage_data.save()
        with pytest.raises(ValueError, match='Reviewed assertion changed'):
            evaluate(coverage_data.root, coverage_data.request)

    def test_change_during_evaluation_fails(self, coverage_data):
        from knot.evaluation.engine import load_store

        def changing(*args, **kwargs):
            store = load_store(*args, **kwargs)
            (coverage_data.root / 'graph/new.trig').write_text('')
            return store

        with patch('knot.evaluation.engine.load_store', side_effect=changing):
            with pytest.raises(ValueError, match='Inputs changed'):
                evaluate(coverage_data.root, coverage_data.request)

    def test_identity_projection_is_unknown(self, coverage_data):
        mapping = 'urn:example:identity'
        coverage_data.data.add(mapping, VOCAB + 'sourceEntity', 'urn:example:mention')
        coverage_data.data.add(mapping, VOCAB + 'entity', PROJECT)
        coverage_data.data.add(mapping, VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        coverage_data.save()
        result = evaluate(coverage_data.root, coverage_data.request)
        assert coverage_data.states(result) == ['unknown', 'unknown']
        assert 'identity_resolution_not_supported' in result['reasons']
        for row in result['criteria']:
            assert row['reasons'] == ['identity_resolution_not_supported']

    def test_request_validation_does_not_drop_unknown_fields(self, coverage_data, subtests):
        with pytest.raises(ValueError, match='Unknown request fields'):
            CoverageRequest.from_dict({**coverage_data.request.to_dict(), 'conflict': True})
        for changes in (
            {'criteria': ()},
            {'criteria': (CRITERIA[0], CRITERIA[0])},
            {'max_sources': True},
            {'version': '2'},
            {'subject': 'a label'},
        ):
            with subtests.test(changes=changes), pytest.raises((ValueError, TypeError)):
                replace(coverage_data.request, **changes)

    def test_cli_routes_and_prints_receipt(self, coverage_data):
        request_file = coverage_data.root / 'request.json'
        request_file.write_text(json.dumps(coverage_data.request.to_dict()))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(['--data-root', str(coverage_data.root), 'evaluate', str(request_file)])
        assert coverage_data.states(json.loads(output.getvalue())) == [
            'support_found',
            'no_qualifying_support',
        ]

    def test_native_evidence_keeps_author_and_verified_manifest(self, coverage_data):
        quote = 'This may support the second criterion, subject to review.'
        note = create_note(
            coverage_data.root, quote, author='Synthetic author', agent='Synthetic curator'
        )
        coverage_data.data.add(
            note['revision'], VOCAB + 'snapshotPath', note['body_path'], literal=True
        )
        coverage_data.data.add(
            note['revision'], VOCAB + 'sha256', note['body_sha256'], literal=True
        )
        aid = coverage_data.claim(
            'urn:example:native',
            PROJECT,
            VOCAB + 'supports',
            CRITERIA[1],
            quote,
            revision=note['revision'],
            origin='Inferred',
        )
        coverage_data.save()
        coverage_data.accept(aid)
        result = evaluate(coverage_data.root, coverage_data.request)
        premise = result['assertions'][aid]
        assert premise['origin'] == 'Inferred'
        assert premise['sources'][0]['native_note']['author'] == 'Synthetic author'
        assert premise['sources'][0]['manifest_path'] in result['manifest']['verified_files']

    def test_free_text_does_not_become_a_mapping(self, coverage_data):
        create_note(
            coverage_data.root, 'This project supports every criterion.', author='Synthetic author'
        )
        assert (
            coverage_data.states(evaluate(coverage_data.root, coverage_data.request))[1]
            == 'no_qualifying_support'
        )

    def test_thought_classification_is_not_promoted_to_assessment(self, coverage_data):
        aid = coverage_data.claim(
            'urn:example:thought',
            PROJECT,
            VOCAB + 'supports',
            CRITERIA[1],
            'Perhaps this would support the criterion.',
            kind='Thought',
        )
        coverage_data.save()
        coverage_data.accept(aid)
        result = evaluate(coverage_data.root, coverage_data.request)
        assert coverage_data.states(result)[1] == 'no_qualifying_support'
        assert result['excluded_assertions'][aid]['kind'] == 'Thought'

    def test_evidence_account_qualification_is_preserved_and_verified(self, coverage_data):
        quote = 'The reviewer considers this project supporting evidence, with limited scope.'
        pin = source_pin(coverage_data.root, SUPPORT + ':revision', quote, 0)
        path = coverage_data.root / 'curation/evidence-accounts.json'
        path.parent.mkdir()
        path.write_text(
            json.dumps(
                {
                    'schema_version': 1,
                    'groups': [
                        {
                            'id': 'synthetic-overlap',
                            'relationship': 'OverlapUnresolved',
                            'qualification': 'These reports may describe the same work.',
                            'reviewer': 'Synthetic reviewer',
                            'assertions': [SUPPORT],
                            'sources': [pin],
                        }
                    ],
                }
            )
        )
        result = evaluate(coverage_data.root, coverage_data.request)
        assert 'same work' in result['assertions'][SUPPORT]['evidence_accounts'][0]['qualification']
        assert pin['sha256'] in result['manifest']['verified_files'].values()
        data = json.loads(path.read_text())
        data['groups'][0]['sources'][0]['quote'] = 'Invented evidence'
        path.write_text(json.dumps(data))
        with pytest.raises(ValueError, match='exact source offset'):
            evaluate(coverage_data.root, coverage_data.request)

    def test_corrected_assertion_is_excluded_until_replacement_is_accepted(self, coverage_data):
        decide(
            coverage_data.root,
            SUPPORT,
            'correct',
            reviewer='Synthetic reviewer',
            reason='Correct the endpoint',
            replacement={
                'subject': PROJECT,
                'predicate': VOCAB + 'supports',
                'object': CRITERIA[1],
                'subject_label': 'Example project',
                'object_label': 'Second criterion',
                'rationale': 'Corrected assessment',
            },
        )
        result = evaluate(coverage_data.root, coverage_data.request)
        assert coverage_data.states(result) == ['no_qualifying_support', 'no_qualifying_support']
        assert SUPPORT not in result['assertions']

    def test_indirect_support_is_not_joined_to_project(self, coverage_data):
        aid = coverage_data.claim(
            'urn:example:indirect',
            'urn:example:activity',
            VOCAB + 'supports',
            CRITERIA[1],
            'The activity supports this criterion.',
        )
        coverage_data.claim(
            'urn:example:association',
            'urn:example:activity',
            VOCAB + 'relatedTo',
            PROJECT,
            'The activity belongs to this project.',
        )
        coverage_data.save()
        coverage_data.accept(aid)
        coverage_data.accept('urn:example:association')
        assert (
            coverage_data.states(evaluate(coverage_data.root, coverage_data.request))[1]
            == 'no_qualifying_support'
        )

    def test_legacy_accepted_flag_without_review_event_is_unknown(self, coverage_data):
        aid = coverage_data.claim(
            'urn:example:legacy', PROJECT, VOCAB + 'supports', CRITERIA[1], 'Legacy assessment.'
        )
        coverage_data.save()
        path = coverage_data.root / 'graph/claims.trig'
        path.write_text(
            path.read_text().replace(
                f'<{aid}> <{VOCAB}reviewStatus> <{VOCAB}Unreviewed>',
                f'<{aid}> <{VOCAB}reviewStatus> <{VOCAB}Accepted>',
            )
        )
        result = evaluate(coverage_data.root, coverage_data.request)
        assert coverage_data.states(result)[1] == 'unknown'
        assert 'missing_acceptance_event' in result['criteria'][1]['reasons']

    def test_evaluation_enumerates_evidence_that_bounded_retrieval_omits(self, coverage_data):
        aid = coverage_data.claim(
            'urn:example:second-support',
            PROJECT,
            VOCAB + 'supports',
            CRITERIA[1],
            'A second reviewed assessment.',
        )
        coverage_data.save()
        coverage_data.accept(aid)
        retrieved = retrieve(
            coverage_data.root,
            PROJECT,
            Policy(accepted_only=True, max_assertions=1, max_chars=24000),
        )
        assert len(retrieved['assertions']) == 1
        assert retrieved['omissions']['further_unknown']
        result = evaluate(coverage_data.root, coverage_data.request)
        assert coverage_data.states(result) == ['support_found', 'support_found']
        assert result['complete']

    def test_source_change_after_verification_fails_before_publication(self, coverage_data):
        from knot.evaluation.engine import Evidence

        citation = Evidence.citation

        def changing(reader, eid):
            quote, source = citation(reader, eid)
            if eid == SUPPORT + ':evidence':
                (coverage_data.root / source['snapshot']).write_text('Changed after the first read')
            return quote, source

        with patch.object(Evidence, 'citation', changing):
            with pytest.raises(ValueError, match='Inputs changed'):
                evaluate(coverage_data.root, coverage_data.request)

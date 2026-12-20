from __future__ import annotations

import contextlib
import io
import json
from unittest.mock import patch

import pytest

from knot.notes import create_note, save_note
from knot.quality import audit, compare_reports, main
from knot.review import decide


@pytest.mark.integration
class TestQualityDiagnostics:
    def test_stable_ids_and_groups_do_not_change_authoritative_data(self, quality_data):
        quality_data.claim(subject_type='Project', subject_label='Meeting')
        before = quality_data.files()
        report = audit(quality_data.root)
        assert report['schema_version'] == 1
        assert report == audit(quality_data.root)
        assert quality_data.files() == before
        warnings = {item['code']: item for item in report['warnings']}
        semantic = warnings['decision_subject_needs_review']
        assert semantic['category'] == 'relationship_semantics'
        assert semantic['priority'] == 'review'
        assert warnings['low_quality_entity_name']['priority'] == 'informational'
        assert report['counts']['findings_by_priority']['review'] > 0
        assert all(item['id'] for item in report['warnings'])

    def test_legacy_baseline_ids_and_prose_do_not_create_false_new_findings(self, quality_data):
        quality_data.claim(subject_type='Project')
        report = audit(quality_data.root)
        legacy = json.loads(json.dumps(report))
        legacy.pop('schema_version')
        for finding in legacy['warnings']:
            for field in ('id', 'category', 'priority'):
                finding.pop(field)
            finding['detail'] = 'Older explanation of the same finding.'
        comparison = compare_reports(report, legacy)
        assert comparison['counts']['new'] == {'errors': 0, 'warnings': 0}
        assert comparison['counts']['resolved'] == {'errors': 0, 'warnings': 0}
        assert comparison['counts']['persisting']['warnings'] == len(report['warnings'])

    def test_delta_reports_new_and_resolved_without_suppressing_existing_errors(self, quality_data):
        quality_data.claim(quote='Invalid quotation', subject_type='Project')
        baseline = audit(quality_data.root)
        quality_data.claim(
            quote='Invalid quotation', subject_type='Person', subject_label='Meeting'
        )
        current = audit(quality_data.root)
        delta = compare_reports(current, baseline)
        assert delta['counts']['new']['warnings'] > 0
        assert delta['counts']['resolved']['warnings'] > 0
        assert delta['counts']['persisting']['errors'] > 0
        assert current['errors']

    def test_invalid_or_unsupported_baseline_fails_explicitly(self, quality_data, subtests):
        report = audit(quality_data.root)
        for baseline in (
            {},
            {'errors': [], 'warnings': 'invalid'},
            {**report, 'schema_version': 99},
        ):
            with (
                subtests.test(baseline=baseline),
                pytest.raises(ValueError, match='(?i)quality (baseline|report)'),
            ):
                compare_reports(report, baseline)

    def test_relationship_structure_rejects_unknown_vocabulary_but_type_mismatch_warns(
        self, quality_data
    ):
        quality_data.claim(predicate='inventedRelationship')
        before = quality_data.files()
        assert 'invalid_relationship_structure' in {
            w['code'] for w in audit(quality_data.root)['errors']
        }
        assert quality_data.files() == before
        quality_data.claim(object_type='Tool')
        result = audit(quality_data.root)
        assert not result['errors']
        assert 'relationship_object_type_needs_review' in {w['code'] for w in result['warnings']}

    def test_separate_metadata_errors_on_same_record_have_distinct_ids(self, quality_data):
        quality_data.claim()
        path = quality_data.root / 'graph/claims.trig'
        path.write_text(
            '\n'.join(
                line
                for line in path.read_text().splitlines()
                if 'subjectLabel' not in line and 'objectLabel' not in line
            )
        )
        errors = [
            w
            for w in audit(quality_data.root)['errors']
            if w['code'] == 'invalid_assertion_metadata'
        ]
        assert len(errors) == 2
        assert len({w['id'] for w in errors}) == 2

    def test_current_note_coverage_respects_logical_note_and_body(self, quality_data):
        source = create_note(quality_data.root, 'I may try a different approach.')
        create_note(quality_data.root, source['body'])
        quality_data.curate(source)
        counts = audit(quality_data.root)['counts']
        assert counts['current_source_notes'] == 2
        assert counts['current_curated_notes'] == 1
        assert counts['current_valid_curated_notes'] == 1
        assert counts['current_source_notes_with_curation'] == 1
        metadata = save_note(
            quality_data.root,
            source['note'],
            source['body'],
            expected=source['revision'],
            title='Thought',
        )
        assert audit(quality_data.root)['counts']['current_source_notes_with_curation'] == 1
        save_note(
            quality_data.root, source['note'], 'I changed my mind.', expected=metadata['revision']
        )
        assert audit(quality_data.root)['counts']['current_source_notes_with_curation'] == 0

    def test_corrections_are_event_counts_not_a_quality_failure_score(self, quality_data):
        quality_data.claim()
        decide(
            quality_data.root,
            'urn:claim',
            'correct',
            reviewer='Owner',
            reason='Clarify meaning.',
            replacement={
                'subject': 'urn:b',
                'predicate': 'urn:knot:vocab:decisionAbout',
                'object': 'urn:a',
                'subject_label': 'B',
                'object_label': 'A',
                'rationale': 'Recorded decision concerns A.',
            },
        )
        counts = audit(quality_data.root)['counts']
        assert counts['correction_events'] == 1
        assert counts['active_correction_replacements'] == 1

    def test_cli_output_cannot_overwrite_dataset_even_through_symlink(
        self, quality_data, subtests, tmp_path
    ):
        quality_data.claim()
        before = quality_data.files()
        alias = tmp_path / 'alias'
        alias.symlink_to(quality_data.root, target_is_directory=True)
        for output in (quality_data.root / 'graph/claims.trig', alias / 'report.json'):
            with (
                subtests.test(output=output),
                contextlib.redirect_stderr(io.StringIO()),
                patch(
                    'sys.argv',
                    ['quality', '--data-root', str(quality_data.root), '--output', str(output)],
                ),
            ):
                with pytest.raises(SystemExit) as failure:
                    main()
                assert failure.value.code == 2
        assert quality_data.files() == before

    def test_cli_baseline_is_read_only_and_errors_still_set_exit_status(
        self, quality_data, tmp_path
    ):
        quality_data.claim(quote='Invalid quotation')
        report = audit(quality_data.root)
        baseline = tmp_path / 'baseline.json'
        baseline.write_text(json.dumps(report))
        output = tmp_path / 'current.json'
        with patch(
            'sys.argv',
            [
                'quality',
                '--data-root',
                str(quality_data.root),
                '--baseline',
                str(baseline),
                '--output',
                str(output),
            ],
        ):
            assert main() == 1
        current = json.loads(output.read_text())
        assert current['comparison']['counts']['new']['errors'] == 0
        assert current['comparison']['counts']['persisting']['errors'] > 0
        assert json.loads(baseline.read_text()) == report

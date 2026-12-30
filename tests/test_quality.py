from __future__ import annotations

import contextlib
import io
import json
import os
from unittest.mock import patch
from uuid import uuid4

import pytest

from knot.notes import create_note, save_note
from knot.provenance import source_pin
from knot.quality import audit, main
from knot.rdf import LABEL, RDF_TYPE, VOCAB, Dataset
from knot.review import decide


@pytest.mark.integration
class TestQuality:
    def test_audit_keeps_independent_errors_and_later_warnings(self, quality_data):
        quality_data.claim(quote='Wrong quotation', subject_type='Project', subject_label='Meeting')
        quality_data.root.joinpath('graph/broken.trig').write_text('not valid RDF {')
        create_note(quality_data.root, 'A separate observation.', author='Codex')
        before = quality_data.files()
        report = audit(quality_data.root)
        assert {'invalid_graph', 'invalid_citation'} <= quality_data.codes(report)
        assert {
            'missing_derivation',
            'decision_subject_needs_review',
            'generic_entity_name',
        } <= quality_data.codes(report, 'warnings')
        assert report['counts']['native_notes'] == 1
        assert report['counts']['assertions'] == 1
        assert quality_data.files() == before

    def test_audit_preserves_accepted_reviews_and_all_files(self, quality_data):
        from knot.graph import review_state

        quality_data.claim()
        decide(
            quality_data.root, 'urn:claim', 'accept', reviewer='Owner', reason='Checked original.'
        )
        before = quality_data.files()
        with patch.object(review_state, 'managed_path', wraps=review_state.managed_path) as paths:
            result = audit(quality_data.root)
        assert sum(str(call.args[1]).endswith('.trig') for call in paths.call_args_list) == 1
        assert result['counts']['review_events'] == 1
        assert result['errors'] == []
        assert result['counts']['assertions'] == 1
        assert result['counts']['statuses'] == {'Accepted': 1}
        assert quality_data.files() == before

    def test_same_label_distinct_entities_are_warned_never_merged(self, quality_data):
        quality_data.claim()
        data = Dataset()
        for entity, label in [('urn:other:1', 'Shared name'), ('urn:other:2', 'Shared-name')]:
            data.add(entity, LABEL, label, literal=True)
        quality_data.write_graph(data, 'other.trig')
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        collision = next(w for w in result['warnings'] if w['code'] == 'label_collision')
        assert collision['entities'] == ['urn:other:1', 'urn:other:2']
        assert quality_data.files() == before

    def test_free_writing_and_missing_curated_provenance_are_warnings_only(self, quality_data):
        create_note(quality_data.root, 'can you add this idea; maybe it is wrong?', kind='Thought')
        create_note(
            quality_data.root, 'A compiled interpretation.', title='Summary', author='Codex'
        )
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert 'conversational_note' in quality_data.codes(result, 'warnings')
        assert 'missing_derivation' in quality_data.codes(result, 'warnings')
        assert quality_data.files() == before

    def test_curated_note_that_mentions_an_instruction_is_not_a_source_capture(self, quality_data):
        original = create_note(quality_data.root, 'Original reference note.')
        curated = create_note(
            quality_data.root,
            'The decision considered whether to add a separate notes database.',
            title='Architecture interpretation',
            author='ChatGPT',
            agent='Codex',
            derivation={
                'method': 'synthesis',
                'qualification': 'Architecture discussion, not a user instruction to act.',
                'sources': [
                    source_pin(quality_data.root, original['revision'], original['body'], 0)
                ],
            },
        )
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert curated['note'] not in {
            w['record'] for w in result['warnings'] if w['code'] == 'conversational_note'
        }
        assert result['counts']['conversational_source_captures'] == 0
        assert quality_data.files() == before

    def test_explicit_navigation_index_is_not_unsourced_ai_synthesis(self, quality_data):
        source = create_note(quality_data.root, '# Grounded topic\n\nSource evidence.')
        navigation = {
            'themes': [],
            'links': [{'note': source['note'], 'reason': 'Topic source'}],
            'declarations': [],
        }
        index = create_note(
            quality_data.root,
            '# Browse topics\n\n- Grounded topic',
            title='Source navigation',
            author='ChatGPT',
            reason='Navigation for reviewed sources',
            navigation=navigation,
        )
        unrelated = create_note(
            quality_data.root,
            'An unsupported interpretation.',
            title='Interpretation',
            author='ChatGPT',
            reason='Navigation for reviewed sources',
        )
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        warnings = {w['record'] for w in result['warnings'] if w['code'] == 'missing_derivation'}
        assert index['note'] not in warnings
        assert unrelated['note'] in warnings
        assert quality_data.files() == before

    def test_current_native_declaration_types_a_raw_assertion_endpoint(self, quality_data):
        entity = 'urn:knot:entity:' + str(uuid4())
        note_body = 'Engineering thinking is a proposed team capability.'
        navigation = {
            'themes': [],
            'links': [],
            'declarations': [
                {
                    'id': entity,
                    'label': 'Engineering thinking',
                    'type': 'Concept',
                    'quote': 'Engineering thinking',
                    'offset': 0,
                }
            ],
        }
        note = create_note(quality_data.root, note_body, author='Owner', navigation=navigation)
        quality_data.claim(
            subject=entity, subject_type='Entity', subject_label='Engineering thinking'
        )
        baseline = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert entity not in {
            w['record'] for w in result['warnings'] if w['code'] == 'untyped_endpoint'
        }
        assert quality_data.files() == baseline
        save_note(
            quality_data.root,
            note['note'],
            note_body,
            expected=note['revision'],
            navigation={'themes': [], 'links': [], 'declarations': []},
        )
        after = audit(quality_data.root)
        assert after['errors'] == []
        assert entity in {w['record'] for w in after['warnings'] if w['code'] == 'untyped_endpoint'}

    def test_broken_hash_quote_and_missing_source_are_errors(self, quality_data):
        quality_data.claim(quote='A chose C.')
        assert 'invalid_citation' in quality_data.codes(audit(quality_data.root))
        quality_data.claim()
        quality_data.root.joinpath('sources/account.md').write_text('Changed bytes.')
        assert 'invalid_citation' in quality_data.codes(audit(quality_data.root))
        quality_data.claim(register=False)
        assert 'invalid_citation' in quality_data.codes(audit(quality_data.root))

    def test_historical_native_registration_gap_is_visible_before_adapter(self, quality_data):
        first = create_note(quality_data.root, 'A chose B.')
        save_note(quality_data.root, first['note'], 'A chose C.', expected=first['revision'])
        quality_data.claim(native=first, register=False)
        result = audit(quality_data.root)
        assert 'missing_native_registration' in quality_data.codes(result)
        assert 'invalid_citation' not in quality_data.codes(result)
        assert result['counts']['verified_citations'] == 1
        assert result['counts']['native_revisions'] == 2

    @pytest.mark.parametrize('field', ['body_sha256', 'body_path'])
    def test_conflicting_historical_registration_is_not_repaired_by_projection(
        self, quality_data, field
    ):
        first = create_note(quality_data.root, 'A chose B.')
        current = save_note(
            quality_data.root, first['note'], 'A chose C.', expected=first['revision']
        )
        quality_data.claim(native={**first, field: current[field]})
        before = quality_data.files()
        report = audit(quality_data.root)
        assert {'invalid_native_source', 'invalid_source_snapshot', 'invalid_citation'} <= (
            quality_data.codes(report)
        )
        assert report['counts']['verified_citations'] == 0
        assert quality_data.files() == before

    def test_partial_registration_conflict_preserves_already_checked_sources(self, quality_data):
        # Choose the first historical selection in the audit's stable revision order.
        history = [create_note(quality_data.root, 'A chose B.')]
        for i in range(4):
            previous = history[-1]
            history.append(
                save_note(
                    quality_data.root, previous['note'], f'Edit {i}.', expected=previous['revision']
                )
            )
        old = sorted(saved['revision'] for saved in history[:-1])
        data = Dataset()
        data.add(old[0], VOCAB + 'sha256', '0' * 64, literal=True)
        quality_data.write_graph(data)
        result = audit(quality_data.root)
        assert [(e['code'], e['record']) for e in result['errors']] == [
            *(('invalid_native_source', revision) for revision in old[1:]),
            ('invalid_source_snapshot', old[0]),
        ]

    def test_each_audit_checks_historical_bytes_even_with_unchanged_size_and_time(
        self, quality_data
    ):
        first = create_note(quality_data.root, 'A chose B.')
        save_note(quality_data.root, first['note'], 'A chose C.', expected=first['revision'])
        quality_data.curate(first)
        quality_data.claim(native=first)
        path = quality_data.root / first['body_path']
        initial = audit(quality_data.root)
        assert initial['errors'] == []
        assert initial['counts']['verified_citations'] == 1
        stat = path.stat()
        path.write_bytes(b'A chose X.')
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        changed = audit(quality_data.root)
        assert {'invalid_note_history', 'invalid_derivation', 'invalid_citation'} <= (
            quality_data.codes(changed)
        )
        path.write_bytes(first['body'].encode())
        assert audit(quality_data.root) == initial

    def test_corrupt_native_ancestry_and_derivation_are_errors(self, quality_data):
        original = create_note(quality_data.root, 'Original account.')
        pin = source_pin(quality_data.root, original['revision'], original['body'], 0)
        create_note(
            quality_data.root,
            'Faithful account.',
            title='Curated account',
            author='Codex',
            agent='Codex',
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'Reported.',
                'sources': [pin],
            },
        )
        quality_data.root.joinpath(original['body_path']).write_text('Corrupt.')
        result = audit(quality_data.root)
        assert 'invalid_note_history' in quality_data.codes(result)
        assert 'invalid_derivation' in quality_data.codes(result)

    def test_broken_historical_input_does_not_block_other_revisions(self, quality_data):
        from knot.writing import sources

        root = quality_data.root
        lost = create_note(root, 'An earlier account.')
        good = create_note(root, 'A chose B.')
        old = quality_data.curate(lost)
        save_note(
            root,
            old['note'],
            'A later account.',
            expected=old['revision'],
            agent='Test',
            derivation={
                **old['derivation'],
                'sources': [source_pin(root, good['revision'], good['body'], 0)],
            },
        )
        quality_data.claim(native=good)
        for i in range(4):
            good = save_note(root, good['note'], f'Edit {i}.', expected=good['revision'])
        path = root / 'notes/registry.json'
        registry = json.loads(path.read_bytes())
        del registry['notes'][lost['note']]
        del registry['history'][lost['note']]
        path.write_text(json.dumps(registry))
        with patch.object(sources, '_load_projection', wraps=sources._load_projection) as loads:
            result = audit(root)
        assert [(e['code'], e['record']) for e in result['errors']] == [
            ('invalid_native_source', old['revision']),
            ('invalid_derivation', old['revision']),
        ]
        assert result['counts']['current_valid_curated_notes'] == 1
        assert result['counts']['verified_citations'] == 1
        assert loads.call_count == 1

    def test_profiles_and_unknown_associations_are_checked(self, quality_data):
        quality_data.claim()
        note = create_note(quality_data.root, 'A chose B.', entities=['urn:a'])
        quality_data.root.joinpath('graph/claims.trig').unlink()
        result = audit(quality_data.root)
        assert 'invalid_note_association' in quality_data.codes(result)
        quality_data.claim()
        path = quality_data.root / 'curation/entity-labels.json'
        path.parent.mkdir()
        path.write_text(
            json.dumps(
                {
                    'schema_version': 1,
                    'profiles': [
                        {
                            'entity': 'urn:a',
                            'preferred_label': 'A clearer name',
                            'aliases': [],
                            'agent': 'Codex',
                            'reason': 'Source-backed',
                            'sources': [
                                {
                                    **source_pin(
                                        quality_data.root, note['revision'], note['body'], 0
                                    ),
                                    'quote': 'Unfaithful paraphrase',
                                }
                            ],
                        }
                    ],
                }
            )
        )
        assert 'invalid_entity_labels' in quality_data.codes(audit(quality_data.root))

    def test_cli_exit_status_uses_errors_not_warnings(self, quality_data):
        create_note(quality_data.root, 'can you add a reminder?')
        with patch('sys.argv', ['quality', '--data-root', str(quality_data.root)]):
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                assert main() == 0
        assert json.loads(stdout.getvalue())['warnings']
        quality_data.claim(quote='Wrong quote')
        with patch('sys.argv', ['quality', '--data-root', str(quality_data.root)]):
            with contextlib.redirect_stdout(io.StringIO()):
                assert main() == 1

    def test_invalid_metadata_domain_shape_and_review_fingerprint_are_errors(self, quality_data):
        quality_data.claim()
        data = Dataset()
        data.add('urn:a', VOCAB + 'relatedTo', 'urn:c', graph='urn:claim')
        data.add('urn:claim', VOCAB + 'origin', VOCAB + 'Certain')
        quality_data.write_graph(data, 'bad.trig')
        result = audit(quality_data.root)
        assert 'invalid_assertion_metadata' in quality_data.codes(result)
        assert 'invalid_domain_triple' in quality_data.codes(result)
        quality_data.root.joinpath('graph/bad.trig').unlink()
        decide(quality_data.root, 'urn:claim', 'accept', reviewer='Owner', reason='Checked.')
        path = quality_data.root / 'graph/claims.trig'
        path.write_text(path.read_text().replace('Reported choice.', 'Changed rationale.'))
        assert 'invalid_reviews' in quality_data.codes(audit(quality_data.root))

    def test_duplicate_binding_and_shared_body_warnings_preserve_distinct_notes(self, quality_data):
        quality_data.claim()
        data = Dataset()
        for mapping in ('urn:mapping:one', 'urn:mapping:two'):
            data.add(mapping, VOCAB + 'sourceEntity', 'urn:source:person')
            data.add(mapping, VOCAB + 'entity', 'urn:a')
            data.add(mapping, VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        quality_data.write_graph(data, 'mappings.trig')
        first = create_note(quality_data.root, 'Identical writing.')
        second = create_note(quality_data.root, 'Identical writing.')
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert 'duplicate_identity_bindings' in quality_data.codes(result, 'warnings')
        assert 'shared_source_bytes' in quality_data.codes(result, 'warnings')
        assert first['note'] != second['note']
        assert result['counts']['native_notes'] == 2

    def test_curated_associations_warn_when_known_identity_has_no_source_trace(self, quality_data):
        revision = quality_data.claim()
        original = create_note(quality_data.root, 'Original account.', entities=['urn:a'])

        def curated(pin, entities):
            return create_note(
                quality_data.root,
                'Faithful account.',
                title='Curated account',
                author='Codex',
                agent='Codex',
                entities=entities,
                derivation={
                    'method': 'faithful_restatement',
                    'qualification': 'Source account, not independent confirmation.',
                    'sources': [pin],
                },
            )

        native_pin = source_pin(quality_data.root, original['revision'], original['body'], 0)
        unsupported = curated(native_pin, ['urn:a', 'urn:b'])
        # Navigation through a source association and through an assertion are both traces.
        curated(source_pin(quality_data.root, revision, 'chose', 2), ['urn:a', 'urn:b'])
        curated(native_pin, [])
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        warnings = [w for w in result['warnings'] if w['code'] == 'unsupported_curated_association']
        assert len(warnings) == 1
        assert warnings[0]['record'] == unsupported['revision']
        assert warnings[0]['entity'] == 'urn:b'
        assert quality_data.files() == before

    def test_resource_counts_distinguish_labels_from_domain_endpoints(self, quality_data):
        quality_data.claim()
        data = Dataset()
        data.add('urn:source:document', LABEL, 'A source document', literal=True)
        data.add('urn:source:document', RDF_TYPE, VOCAB + 'Document')
        quality_data.write_graph(data, 'documents.trig')
        counts = audit(quality_data.root)['counts']
        assert counts['labelled_resources'] == 3
        assert counts['domain_endpoints'] == 2
        assert 'entities' not in counts

    def test_numeric_referents_and_numeric_literals_have_separate_warning_semantics(
        self, quality_data
    ):
        quality_data.claim(subject_label='1984', object_label='18', literal=18)
        # A numeric title may be legitimate. It needs review, never rejection.
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        numeric = [w for w in result['warnings'] if w['code'] == 'numeric_entity_name']
        assert [w['record'] for w in numeric] == ['urn:a']
        assert result['counts']['literal_occurrences'] == 1
        assert result['counts']['numeric_literal_occurrences'] == 1
        assert result['counts']['current_numeric_name_nodes'] == 1
        assert all(not w['record'].startswith('literal:') for w in numeric)
        assert quality_data.files() == before

    def test_literal_under_entity_relationship_is_a_warning_not_a_numeric_name_error(
        self, quality_data
    ):
        quality_data.claim(object_label='18', literal=18)
        path = quality_data.root / 'graph/claims.trig'
        path.write_text(path.read_text().replace(VOCAB + 'eventCount', VOCAB + 'hasCompetency'))
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert 'numeric_entity_name' not in quality_data.codes(result, 'warnings')
        warning = next(w for w in result['warnings'] if w['code'] == 'literal_entity_relation')
        assert warning['record'] == 'urn:claim'
        assert warning['value'] == '18'

    def test_preferred_names_clear_current_warnings_without_erasing_historical_aliases(
        self, quality_data
    ):
        revision = quality_data.claim(subject_label='Meeting', object_label='Meeting')
        before = audit(quality_data.root)
        assert before['counts']['current_generic_name_nodes'] == 2
        assert before['counts']['current_name_duplicate_groups'] == 1
        path = quality_data.root / 'curation/entity-labels.json'
        path.parent.mkdir()
        path.write_text(
            json.dumps(
                {
                    'schema_version': 1,
                    'profiles': [
                        {
                            'entity': 'urn:a',
                            'preferred_label': "A's recorded choice",
                            'aliases': ['Meeting'],
                            'agent': 'Codex',
                            'reason': 'Make the subject context explicit.',
                            'sources': [source_pin(quality_data.root, revision, 'A chose B.', 0)],
                        }
                    ],
                }
            )
        )
        saved = quality_data.files()
        after = audit(quality_data.root)
        generic = [w for w in after['warnings'] if w['code'] == 'generic_entity_name']
        assert [w['record'] for w in generic] == ['urn:b']
        assert after['counts']['current_generic_name_nodes'] == 1
        assert after['counts']['current_name_duplicate_groups'] == 0
        historical = [w for w in after['warnings'] if w['code'] == 'label_collision']
        assert any(w['record'] == 'meeting' for w in historical)
        assert quality_data.files() == saved

    def test_context_and_granularity_candidates_warn_without_rejecting_concepts(self, quality_data):
        quality_data.claim()
        data = Dataset()
        names = {
            'urn:outcome': 'Built and reviewed by the team',
            'urn:sentence': 'The team has delivered all reports and fixed every issue.',
            'urn:compound': 'Data platform; recruitment; mentoring',
            'urn:concept': 'Data Analysis & Synthesis',
        }
        for entity, label in names.items():
            data.add(entity, LABEL, label, literal=True)
            data.add(entity, RDF_TYPE, VOCAB + 'Concept')
        quality_data.write_graph(data, 'names.trig')
        result = audit(quality_data.root)
        assert result['errors'] == []
        by_code = {}
        for warning in result['warnings']:
            by_code.setdefault(warning['code'], set()).add(warning['record'])
        assert 'urn:outcome' in by_code['context_dependent_entity_name']
        assert 'urn:sentence' in by_code['sentence_like_entity']
        assert 'urn:compound' in by_code['compound_entity_candidate']
        assert 'urn:concept' not in set().union(*by_code.values())

    def test_accepted_identity_removes_current_duplicate_candidate_without_merging_by_name(
        self, quality_data
    ):
        quality_data.claim(subject_label='Shared name', object_label='Shared name')
        assert audit(quality_data.root)['counts']['current_name_duplicate_groups'] == 1
        data = Dataset()
        data.add('urn:identity', VOCAB + 'sourceEntity', 'urn:a')
        data.add('urn:identity', VOCAB + 'entity', 'urn:b')
        data.add('urn:identity', VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        quality_data.write_graph(data, 'identity.trig')
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert result['counts']['current_name_duplicate_groups'] == 0

    def test_actor_predicates_warn_for_known_nonactors_without_guessing_unknown_types(
        self, quality_data, subtests
    ):
        for predicate in ('madeDecision', 'selected', 'proposed'):
            with subtests.test(predicate=predicate):
                quality_data.claim(predicate=predicate, subject_type='Tool')
                result = audit(quality_data.root)
                assert result['errors'] == []
                assert result['counts']['active_nonactor_claims'] == 1
                quality_data.claim(predicate=predicate, subject_type='Entity')
                assert audit(quality_data.root)['counts']['active_nonactor_claims'] == 0
                quality_data.claim(predicate=predicate, subject_type='Group')
                assert audit(quality_data.root)['counts']['active_nonactor_claims'] == 0

    def test_superseded_nonactor_claim_does_not_warn_about_current_decision_attribution(
        self, quality_data
    ):
        quality_data.claim(subject_type='Project')
        decide(quality_data.root, 'urn:claim', 'accept', reviewer='Owner', reason='Earlier review.')
        assert audit(quality_data.root)['counts']['active_nonactor_claims'] == 1
        decide(
            quality_data.root,
            'urn:claim',
            'correct',
            reviewer='Codex',
            reason='The project is the subject of the decision, not its actor.',
            replacement={
                'subject': 'urn:b',
                'predicate': VOCAB + 'decisionAbout',
                'object': 'urn:a',
                'subject_label': 'B',
                'object_label': 'A',
                'rationale': 'Recorded decision concerning the project; actor unknown.',
            },
        )
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert result['counts']['active_nonactor_claims'] == 0
        assert 'decision_subject_needs_review' not in quality_data.codes(result, 'warnings')
        assert quality_data.files() == before

    def test_decision_about_checks_known_subject_type_without_inventing_a_decision(
        self, quality_data
    ):
        quality_data.claim(predicate='decisionAbout', subject_type='Person', object_type='Project')
        result = audit(quality_data.root)
        assert 'decision_about_subject_needs_review' in quality_data.codes(result, 'warnings')
        quality_data.claim(
            predicate='decisionAbout', subject_type='Decision', object_type='Project'
        )
        assert 'decision_about_subject_needs_review' not in quality_data.codes(
            audit(quality_data.root), 'warnings'
        )

    def test_proposals_warn_only_when_relationship_can_overstate_choice_or_completion(
        self, quality_data, subtests
    ):
        cases = [
            ('madeDecision', 'I proposed moving the apprentice.', 'Transfer proposal', True),
            ('proposed', 'I proposed moving the apprentice.', 'Transfer proposal', False),
            ('implemented', 'We planned to migrate the pipeline.', 'Pipeline migration', True),
            ('implemented', 'I proposed it, then implemented it.', 'Pipeline migration', False),
            ('produced', 'I produced an implementation plan.', 'Implementation plan', False),
            ('reportedOutcome', 'The stages are still undecided.', 'Undecided stages', True),
            (
                'reportedOutcome',
                'No Jira writes made; review remains pending.',
                'No Jira writes made',
                False,
            ),
        ]
        for predicate, body, label, expected in cases:
            with subtests.test(predicate=predicate, body=body):
                note = create_note(quality_data.root, body)
                quality_data.claim(native=note, quote=body, predicate=predicate, object_label=label)
                result = audit(quality_data.root)
                assert result['errors'] == []
                assert bool(result['counts']['active_qualification_warnings']) == expected

    def test_projected_self_link_warns_without_changing_identity_or_source(self, quality_data):
        quality_data.claim(predicate='relatedTo')
        data = Dataset()
        data.add('urn:identity', VOCAB + 'sourceEntity', 'urn:a')
        data.add('urn:identity', VOCAB + 'entity', 'urn:b')
        data.add('urn:identity', VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        quality_data.write_graph(data, 'identity.trig')
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['counts']['active_projected_self_links'] == 1
        assert 'self_relationship_needs_review' in quality_data.codes(result, 'warnings')
        assert quality_data.files() == before

    def test_identical_spans_across_revisions_warn_without_confirming_same_account(
        self, quality_data
    ):
        quote = 'The team reported that all eighteen migration events were completed using the documented tooling and the existing onboarding guide.'
        first = create_note(quality_data.root, quote + '\nFirst surrounding account.')
        second = create_note(quality_data.root, quote + '\nDifferent surrounding account.')
        quality_data.claim(native=first, quote=quote)
        path = quality_data.root / 'graph/claims.trig'
        previous = (
            path.read_text()
            .replace('urn:claim', 'urn:first')
            .replace('urn:evidence', 'urn:first-evidence')
        )
        quality_data.claim(native=second, quote=quote)
        quality_data.root.joinpath('graph/first.trig').write_text(previous)
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert result['counts']['repeated_source_span_groups'] == 1
        warning = next(w for w in result['warnings'] if w['code'] == 'repeated_source_span')
        assert warning['assertions'] == ['urn:claim', 'urn:first']
        assert 'do not establish' in warning['detail']
        assert quality_data.files() == before
        decide(
            quality_data.root,
            'urn:first',
            'reject',
            reviewer='Codex',
            reason='Retain only in history.',
        )
        assert audit(quality_data.root)['counts']['repeated_source_span_groups'] == 0

    def test_account_catalogue_provenance_is_validated_without_changing_claims(self, quality_data):
        revision = quality_data.claim()
        catalogue = {
            'schema_version': 1,
            'groups': [
                {
                    'id': 'urn:account',
                    'relationship': 'OverlapUnresolved',
                    'qualification': 'Overlap is not established by this account alone.',
                    'reviewer': 'Codex',
                    'assertions': ['urn:claim'],
                    'sources': [source_pin(quality_data.root, revision, 'A chose B.', 0)],
                }
            ],
        }
        path = quality_data.root / 'curation/evidence-accounts.json'
        path.parent.mkdir()
        path.write_text(json.dumps(catalogue))
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert result['counts']['active_evidence_account_groups'] == 1
        assert result['counts']['active_evidence_account_members'] == 1
        assert quality_data.files() == before
        catalogue['groups'][0]['sources'][0]['quote'] = 'A different quotation.'
        path.write_text(json.dumps(catalogue))
        assert 'invalid_evidence_accounts' in quality_data.codes(audit(quality_data.root))

    @pytest.mark.parametrize('indexed', [True, False], ids=['indexed', 'legacy'])
    def test_audit_reuses_views_across_distinct_notes_and_associations(self, quality_data, indexed):
        from knot.evidence import revisions
        from knot.graph.query import load_store
        from knot.writing import sources

        data = Dataset()
        for index in range(6):
            data.add(f'urn:example:entity:{index}', LABEL, f'Component {index}', literal=True)
        quality_data.write_graph(data)
        for index in range(6):
            source = create_note(
                quality_data.root,
                f'Component {index} has a reported observation.',
                entities=[f'urn:example:entity:{index}'],
            )
            quality_data.curate(source)
            # Each note has a pinned original, an uncited edit and a current head.
            for edit in range(2):
                source = save_note(
                    quality_data.root,
                    source['note'],
                    f'Component {index}, edit {edit}.',
                    expected=source['revision'],
                )
        if not indexed:
            path = quality_data.root / 'notes/registry.json'
            heads = json.loads(path.read_bytes())['notes']
            path.write_text(json.dumps({'schema_version': 1, 'notes': heads}))
        before = quality_data.files()
        with (
            patch('knot.graph.query.load_store', wraps=load_store) as loads,
            patch.object(revisions, 'verified_bytes', wraps=revisions.verified_bytes) as reads,
            patch.object(
                sources, '_load_projection', wraps=sources._load_projection
            ) as projections,
        ):
            result = audit(quality_data.root)
        assert result['errors'] == []
        assert result['counts']['current_valid_curated_notes'] == 6
        assert result['counts']['native_revisions'] == 24
        assert quality_data.files() == before
        # Whole-dataset setup must not repeat for every distinct note or association.
        assert loads.call_count <= 2
        assert projections.call_count == 1
        projected = set(projections.call_args.args[2])
        assert len(projected) == 24
        manifests = [c.args[1] for c in reads.call_args_list if c.args[1].endswith('.json')]
        assert len(manifests) == len(set(manifests)) == 24

    def test_audit_reports_each_invalid_association_after_reusing_valid_view(self, quality_data):
        data = Dataset()
        for index in range(3):
            data.add(f'urn:example:entity:{index}', LABEL, f'Component {index}', literal=True)
        quality_data.write_graph(data)
        notes = [
            create_note(quality_data.root, f'Observation {i}', entities=[f'urn:example:entity:{i}'])
            for i in range(3)
        ]
        retained = Dataset()
        retained.add('urn:example:entity:0', LABEL, 'Component 0', literal=True)
        quality_data.write_graph(retained)
        before = quality_data.files()
        result = audit(quality_data.root)
        invalid = {f['record'] for f in result['errors'] if f['code'] == 'invalid_note_association'}
        assert invalid == {n['revision'] for n in notes[1:]}
        assert quality_data.files() == before

    def test_curated_capture_is_counted_without_warning_until_source_body_changes(
        self, quality_data
    ):
        original = create_note(quality_data.root, 'Can you add this observation?')
        quality_data.curate(original)
        metadata_only = save_note(
            quality_data.root,
            original['note'],
            original['body'],
            expected=original['revision'],
            title='Original observation',
        )
        before = quality_data.files()
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert 'conversational_note' not in quality_data.codes(result, 'warnings')
        assert result['counts']['conversational_source_captures'] == 1
        assert result['counts']['conversational_captures_with_curation'] == 1
        assert result['counts']['uncurated_conversational_captures'] == 0
        assert quality_data.files() == before
        save_note(
            quality_data.root,
            original['note'],
            'Can you add this revised observation?',
            expected=metadata_only['revision'],
        )
        result = audit(quality_data.root)
        assert result['errors'] == []
        assert 'conversational_note' in quality_data.codes(result, 'warnings')
        assert result['counts']['conversational_captures_with_curation'] == 0
        assert result['counts']['uncurated_conversational_captures'] == 1
        assert quality_data.root.joinpath(original['body_path']).read_text() == original['body']

    def test_only_current_curation_of_same_note_covers_a_capture(self, quality_data):
        first = create_note(quality_data.root, 'Can you add this account?')
        duplicate = create_note(quality_data.root, first['body'])
        curated = quality_data.curate(first)
        before = audit(quality_data.root)
        warning = next(w for w in before['warnings'] if w['code'] == 'conversational_note')
        assert warning['record'] == duplicate['note']
        save_note(
            quality_data.root,
            curated['note'],
            'An account of the other source.',
            expected=curated['revision'],
            agent='Codex',
            derivation={
                **curated['derivation'],
                'sources': [
                    source_pin(quality_data.root, duplicate['revision'], duplicate['body'], 0)
                ],
            },
        )
        after = audit(quality_data.root)
        warning = next(w for w in after['warnings'] if w['code'] == 'conversational_note')
        assert warning['record'] == first['note']
        assert after['counts']['conversational_source_captures'] == 2
        assert after['counts']['conversational_captures_with_curation'] == 1

    def test_invalid_current_derivation_does_not_suppress_source_warning(self, quality_data):
        original = create_note(quality_data.root, 'Can you add this observation?')
        other = create_note(quality_data.root, 'Additional source context.')
        quality_data.curate(original, other)
        quality_data.root.joinpath(other['body_path']).write_text('Changed evidence.')
        result = audit(quality_data.root)
        assert 'invalid_derivation' in quality_data.codes(result)
        assert 'conversational_note' in quality_data.codes(result, 'warnings')
        assert result['counts']['conversational_captures_with_curation'] == 0

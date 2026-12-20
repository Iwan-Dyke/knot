from __future__ import annotations

import copy
import json
import subprocess
from dataclasses import replace

import pytest
from retrieval_fixture import CLAIM, ROUTE, SEED

from knot.inventory import digest
from knot.rdf import DERIVED, META, RDF_TYPE, VOCAB
from knot.retrieval import Policy, retrieve, serialise
from knot.review import decide
from knot.search import Limits


@pytest.mark.integration
class TestQuestionRetrieval:
    def test_same_seed_selects_different_paths_before_degree_limit(self, search_data):
        search_data.claim(
            'urn:assertion:team-route',
            'urn:team:delivery',
            'relatedTo',
            SEED,
            'The team belongs to Orion.',
            status='Unreviewed',
        )
        search_data.claim(
            'urn:assertion:team-outcome',
            'urn:team:delivery',
            'reportedOutcome',
            'urn:outcome:autonomy',
            'Leadership outcomes: the team delivered independently while the lead was away.',
        )
        search_data.save()
        dependencies = search_data.get(mode='graph', max_degree=1, max_assertions=2)
        leadership = search_data.get(
            'What were my strongest Orion leadership outcomes?',
            mode='graph',
            max_degree=1,
            max_assertions=2,
        )
        assert CLAIM in dependencies['assertions']
        assert 'urn:assertion:team-outcome' not in dependencies['assertions']
        assert 'urn:assertion:team-outcome' in leadership['assertions']
        assert CLAIM not in leadership['assertions']
        match = leadership['matches'][0]
        assert match['ranking']['score'] > 0
        assert 'leadership' in match['ranking']['intents']
        assert len(leadership['paths'][match['path']]) == 2

    def test_question_only_hybrid_preserves_focused_text_relevance(self, search_data, subtests):
        focused = search_data.source(
            'capacity.md',
            '# Nova capacity\nThe limit is three jobs. However, adoption is unmeasured.\n',
        )
        search_data.source(
            'background.md',
            '# General research\nNova capacity limit unknown is an example search query.\n'
            + 'Unrelated background about search systems and response formats. ' * 50,
        )
        search_data.save()
        for mode in ('text', 'hybrid'):
            with subtests.test(mode=mode):
                result = retrieve(
                    search_data.root,
                    question='Is the Nova capacity limit unknown?',
                    mode=mode,
                    policy=Policy(max_chars=12000, max_passages=1),
                )
                assert {s['revision'] for s in result['sources'].values()} == {focused}
                assert 'adoption is unmeasured' in ' '.join(result['passages'].values())

    def test_question_only_hybrid_finds_existing_mappings_without_selecting_a_seed(
        self, search_data
    ):
        aids = ['urn:assertion:release-checks', 'urn:assertion:release-approvals']
        for aid, subject, quote in (
            (aids[0], 'urn:project:falcon', 'Falcon release engineering uses automated checks.'),
            (aids[1], 'urn:project:harbor', 'Harbor release engineering retains team approvals.'),
        ):
            search_data.claim(aid, subject, 'supports', 'urn:criterion:release-engineering', quote)
        search_data.source(
            'guide.md',
            '# Release engineering skills\nGeneral skills support release engineering skills.',
        )
        search_data.save()
        before = {p: p.read_bytes() for p in search_data.root.rglob('*') if p.is_file()}
        for accepted_only in (False, True):
            result = retrieve(
                search_data.root,
                question='What evidence supports my release engineering skills?',
                mode='hybrid',
                policy=Policy(max_chars=24000, accepted_only=accepted_only),
            )
            assert set(aids) <= result['assertions'].keys()
            assert result['seed'] is None
            assert all(len(path) == 1 for path in result['paths'])
            assert result['matches'][0]['channel'] == 'graph'
        text = retrieve(
            search_data.root, question='release engineering', mode='text', policy=search_data.policy
        )
        assert not text['assertions']
        assert before == {p: p.read_bytes() for p in search_data.root.rglob('*') if p.is_file()}

    def test_question_only_comparison_retains_evidence_against_the_premise(
        self, search_data, subtests
    ):
        quote = (
            '# Quartz pipeline jobs\nRuntime and cost increased. '
            'This was reported for one workload only, not every service.\n'
        )
        expected = search_data.source('runtime.md', quote)
        search_data.source('cleanup.md', '# Quartz pipeline jobs\nNow include a cleanup command.\n')
        search_data.save()
        for mode in ('text', 'hybrid'):
            with subtests.test(mode=mode):
                result = retrieve(
                    search_data.root,
                    question='Did Quartz pipeline jobs become faster and cheaper?',
                    mode=mode,
                    policy=Policy(max_chars=12000, max_passages=1),
                )
                assert {s['revision'] for s in result['sources'].values()} == {expected}
                assert quote in result['passages'].values()
                assert not result['assertions']

    def test_question_only_conflicting_measurements_retain_both_qualified_accounts(
        self, search_data
    ):
        quotes = (
            '# Lumen rollout — first measurement\n'
            'On 3 April, the Lumen rollout report measured a 20% latency reduction. '
            'This is a team report, not independently verified.\n',
            '# Lumen rollout — later measurement\n'
            'On 8 April, the Lumen rollout report measured a 15% latency increase. '
            'The workloads differed, so these measurements cannot establish a trend '
            'or explain the discrepancy.\n',
        )
        expected = {
            search_data.source(f'measurement-{i}.md', quote) for i, quote in enumerate(quotes)
        }
        search_data.save()
        result = retrieve(
            search_data.root,
            question='What conflicting latency measurements were reported for the Lumen rollout?',
            mode='hybrid',
            policy=Policy(max_chars=24000),
        )
        assert {s['revision'] for s in result['sources'].values()} == expected
        assert set(result['passages'].values()) == set(quotes)
        assert all(c['claim_review'] is None for c in result['source_context'].values())
        assert not result['assertions']

    def test_question_only_named_claim_keeps_review_kind_and_qualification(self, search_data):
        aid = 'urn:assertion:falcon-plan'
        quote = 'Falcon release engineering was proposed; it is not yet implemented.'
        search_data.claim(
            aid,
            'urn:project:falcon',
            'supports',
            'urn:criterion:release-engineering',
            quote,
            status='Unreviewed',
        )
        search_data.source(
            'research.md', '# Release metrics\nFalcon is mentioned in general metrics research.'
        )
        search_data.save()
        question = 'What does Falcon demonstrate about release engineering?'
        result = retrieve(
            search_data.root, question=question, mode='hybrid', policy=search_data.policy
        )
        assert aid in result['assertions']
        assert result['assertions'][aid]['status'] == 'Unreviewed'
        assert 'not yet implemented' in ' '.join(result['passages'].values())
        accepted = retrieve(
            search_data.root,
            question=question,
            mode='hybrid',
            policy=replace(search_data.policy, accepted_only=True),
        )
        assert aid not in accepted['assertions']

    def test_explicit_unknown_subject_does_not_return_generic_delivery_evidence(
        self, search_data, subtests
    ):
        search_data.claim(
            'urn:assertion:other-delivery',
            'urn:project:delivery',
            'reportedOutcome',
            'urn:outcome:successful-delivery',
            'The delivery team reported successful delivery, not independently verified.',
        )
        search_data.source('delivery.md', '# Delivery evidence\nThe team delivered the release.\n')
        search_data.save()
        for subject in ('MISSING-731', 'project Nimbus', 'project "Blue Ember"'):
            for mode in ('text', 'hybrid'):
                with subtests.test(subject=subject, mode=mode):
                    result = retrieve(
                        search_data.root,
                        question=f'What evidence supports successful delivery of {subject}?',
                        mode=mode,
                        policy=search_data.policy,
                    )
                    assert not result['matches']
                    assert not result['sources']
                    assert not result['assertions']
                    assert 'subject_constraint' in result
                    assert result['subject_constraint']['absence_not_established']
        broad = retrieve(
            search_data.root,
            question='What evidence supports successful delivery?',
            mode='hybrid',
            policy=search_data.policy,
        )
        assert broad['matches']
        assert 'subject_constraint' not in broad

    def test_explicit_subject_matches_complete_source_only_units_before_candidate_cap(
        self, search_data, subtests
    ):
        expected = search_data.source(
            'target.md',
            '# MISSING-731\nA delivery was proposed; it is not yet implemented.\n',
        )
        search_data.source(
            'other.md',
            '# MISSING-7310 successful delivery evidence\nSuccessful delivery was reported.\n',
        )
        search_data.save()
        for mode in ('text', 'hybrid'):
            with subtests.test(mode=mode):
                result = retrieve(
                    search_data.root,
                    question='What evidence supports successful delivery of MISSING-731?',
                    mode=mode,
                    policy=search_data.policy,
                    limits=Limits(max_candidates=1),
                )
                assert {s['revision'] for s in result['sources'].values()} == {expected}
                assert 'not yet implemented' in ' '.join(result['passages'].values())
                assert not result['assertions']

    def test_explicit_project_name_uses_visible_alias_and_keeps_required_context(self, search_data):
        from knot.rdf import LABEL

        aid, subject = 'urn:assertion:falcon-delivery', 'urn:project:falcon'
        quote = 'The team reported successful delivery.'
        search_data.claim(aid, subject, 'reportedOutcome', 'urn:outcome:delivery', quote)
        search_data.dataset.add(subject, LABEL, 'Silverwing', literal=True)
        # The subject is in metadata only: its contextual caveat must still travel
        # with the matching claim even though that context lacks the query's name.
        full = '# Delivery account\n' + quote + '\nHowever, independent verification is pending.\n'
        revision = search_data.source('qualified.md', full)
        search_data.dataset.add(aid + ':evidence', VOCAB + 'revision', revision)
        # Replace the original citation revision rather than creating two targets.
        old = 'urn:revision:' + digest((quote + '\n').encode())
        search_data.dataset.graphs[META.value] = {
            line
            for line in search_data.dataset.graphs[META.value]
            if old not in line or aid + ':evidence' not in line
        }
        search_data.save()
        result = retrieve(
            search_data.root,
            question='What evidence supports successful delivery of project Silverwing?',
            mode='hybrid',
            policy=search_data.policy,
        )
        assert aid in result['assertions']
        assert 'independent verification is pending' in ' '.join(result['passages'].values())

    def test_explicit_subject_cannot_reveal_denied_sources_or_bypass_verification(
        self, search_data
    ):
        from knot.access import AccessScope

        visible = search_data.source('visible.md', '# Delivery\nA different project delivered.\n')
        search_data.save()
        raw = (search_data.root / 'sources/visible.md').read_bytes()
        scope = AccessScope(revisions=((visible, digest(raw)),))
        question = 'What supports delivery of HIDDEN-42?'

        def request(scope):
            return retrieve(
                search_data.root,
                question=question,
                mode='hybrid',
                policy=search_data.policy,
                scope=scope,
            )

        before = request(scope)
        search_data.source(
            'hidden.md', '# HIDDEN-42\nThe project delivered, but verification is pending.\n'
        )
        search_data.save()
        assert serialise(before) == serialise(request(scope))
        assert not before['sources']
        allowed = request(AccessScope.all())
        assert allowed['sources']
        (search_data.root / 'sources/hidden.md').write_text('Changed bytes')
        corrupt = request(AccessScope.all())
        assert not corrupt['sources']
        assert corrupt['omissions']['invalid_citations'] > 0

    def test_explicit_multiple_projects_can_return_evidence_for_either_without_guessing_identity(
        self,
        search_data,
    ):
        expected = {
            search_data.source('north.md', '# North Star\nDelivery was reported, not verified.\n'),
            search_data.source('south.md', '# South Star\nDelivery was proposed, not completed.\n'),
        }
        search_data.source('other.md', '# Delivery\nThe unrelated team delivered successfully.\n')
        search_data.save()
        result = retrieve(
            search_data.root,
            question='Compare delivery of project "North Star" and project "South Star".',
            mode='hybrid',
            policy=search_data.policy,
        )
        assert {s['revision'] for s in result['sources'].values()} == expected
        assert not result['identities']
        assert not result['assertions']

    def test_reviewed_definition_pin_does_not_require_the_entire_framework_as_claim_context(
        self, search_data
    ):
        aid, criterion = 'urn:assertion:release-assessment', 'urn:criterion:release-engineering'
        search_data.claim(
            aid,
            'urn:project:falcon',
            'supports',
            criterion,
            'Release engineering: a reported exercise, not proof of a grade.',
        )
        definition = 'Release engineering includes designing a component delivery process.'
        revision = search_data.source(
            'framework.txt',
            'General framework introduction. ' * 1000
            + '\n'
            + definition
            + '\nHowever, the unrelated mentoring section has further guidance.\n',
        )
        search_data.dataset.add(aid, DERIVED, aid + ':definition')
        search_data.dataset.add(aid + ':definition', VOCAB + 'revision', revision)
        search_data.dataset.add(aid + ':definition', VOCAB + 'quote', definition, literal=True)
        did = 'urn:assertion:release-definition'
        search_data.dataset.add(
            criterion,
            'http://www.w3.org/2004/02/skos/core#definition',
            definition,
            literal=True,
            graph=did,
        )
        search_data.dataset.add(did, RDF_TYPE, VOCAB + 'Assertion')
        for key, value in [
            ('reviewStatus', 'Accepted'),
            ('lifecycle', 'Active'),
            ('origin', 'Explicit'),
            ('recordKind', 'FrameworkDefinition'),
        ]:
            search_data.dataset.add(did, VOCAB + key, VOCAB + value)
        for key, value in [
            ('subjectLabel', 'Release engineering'),
            ('objectLabel', definition),
            ('rationale', 'The framework definition, not performance evidence.'),
        ]:
            search_data.dataset.add(did, VOCAB + key, value, literal=True)
        search_data.dataset.add(did, DERIVED, aid + ':definition')
        search_data.save()
        result = retrieve(
            search_data.root,
            question='What supports release engineering?',
            mode='hybrid',
            policy=Policy(max_chars=12000),
        )
        assert aid in result['assertions']
        assert len(result['assertions'][aid]['sources']) == 2
        assert definition in ' '.join(result['passages'].values())
        assert 'not proof of a grade' in ' '.join(result['passages'].values())
        # Without a reviewed definition, do not infer that the extra context is irrelevant.
        search_data.dataset.graphs[META.value] = {
            line
            for line in search_data.dataset.graphs[META.value]
            if not line.startswith(f'<{did}> <{VOCAB}reviewStatus>')
        }
        search_data.dataset.add(did, VOCAB + 'reviewStatus', VOCAB + 'Unreviewed')
        search_data.save()
        unreviewed = retrieve(
            search_data.root,
            question='What supports release engineering?',
            mode='hybrid',
            policy=Policy(max_chars=12000),
        )
        assert aid not in unreviewed['assertions']

    def test_question_only_claim_search_is_unchanged_by_denied_matching_claims(self, search_data):
        from knot.access import AccessScope

        aid = 'urn:assertion:visible-release'
        quote = 'Falcon release engineering retains approvals.'
        search_data.claim(
            aid, 'urn:project:falcon', 'supports', 'urn:criterion:release-engineering', quote
        )
        search_data.save()
        sha = digest((quote + '\n').encode())
        scope = AccessScope(revisions=(('urn:revision:' + sha, sha),))

        def request():
            return retrieve(
                search_data.root,
                question='What supports release engineering?',
                mode='hybrid',
                policy=search_data.policy,
                scope=scope,
            )

        before = request()
        assert aid in before['assertions']
        search_data.claim(
            'urn:assertion:hidden-release',
            'urn:project:private-falcon',
            'supports',
            'urn:criterion:release-engineering',
            'Secret release engineering skills demonstrate private facts.',
        )
        search_data.save()
        assert serialise(before) == serialise(request())
        assert not retrieve(
            search_data.root,
            question='What supports release engineering?',
            mode='hybrid',
            policy=search_data.policy,
            scope=AccessScope(),
        )['assertions']

    def test_question_only_support_priority_precedes_candidate_cap(self, search_data):
        aid = 'urn:assertion:requested-support'
        search_data.claim(
            aid,
            'urn:project:falcon',
            'supports',
            'urn:criterion:release-engineering',
            'A release engineering exercise was reported.',
        )
        search_data.claim(
            'urn:assertion:incidental-use',
            'urn:project:falcon',
            'used',
            'urn:tool:release-engineering',
            'Falcon support skills demonstrate release engineering research tools.',
        )
        search_data.save()
        result = retrieve(
            search_data.root,
            question='What supports Falcon release engineering skills?',
            mode='hybrid',
            policy=search_data.policy,
            limits=Limits(max_candidates=1),
        )
        assert set(result['assertions']) == {aid}
        assert result['usage']['candidates'] <= 1

    def test_question_only_requires_every_citation_and_keeps_complete_packages(self, search_data):
        from knot.access import AccessScope

        aid, quote = 'urn:assertion:qualified-release', 'Falcon release engineering was reported.'
        search_data.claim(
            aid, 'urn:project:falcon', 'supports', 'urn:criterion:release-engineering', quote
        )
        qualification = 'However, this report is not independently verified.'
        revision = search_data.source('qualification.md', qualification)
        search_data.dataset.add(aid, DERIVED, aid + ':qualification')
        search_data.dataset.add(aid + ':qualification', VOCAB + 'revision', revision)
        search_data.dataset.add(
            aid + ':qualification', VOCAB + 'quote', qualification, literal=True
        )
        search_data.save()
        sha = digest((quote + '\n').encode())
        partial = AccessScope(revisions=(('urn:revision:' + sha, sha),))
        question = 'What supports release engineering?'
        denied = retrieve(
            search_data.root,
            question=question,
            mode='hybrid',
            policy=search_data.policy,
            scope=partial,
        )
        assert aid not in denied['assertions']
        assert qualification not in serialise(denied)
        for budget in (2000, 6000, 12000):
            result = retrieve(
                search_data.root, question=question, mode='hybrid', policy=Policy(max_chars=budget)
            )
            assert len(serialise(result)) <= budget
            if aid in result['assertions']:
                assert len(result['assertions'][aid]['sources']) == 2
                assert qualification in ' '.join(result['passages'].values())
        (search_data.root / 'sources/qualification.md').write_text('Changed bytes.')
        corrupt = retrieve(
            search_data.root, question=question, mode='hybrid', policy=search_data.policy
        )
        assert aid not in corrupt['assertions']
        assert corrupt['omissions']['invalid_citations'] > 0

    def test_hybrid_recovers_source_with_no_assertion_and_keeps_qualification(self, search_data):
        text = '# Orion\n\n## Retry plan\nRetries are planned.\nThey have not been tested; no delivery outcome is established.\n'
        search_data.source('unlinked-plan.md', text)
        search_data.save()
        result = search_data.get('What is the Orion retry plan?')
        found = [
            result['sources'][eid]
            for eid in result['source_context']
            if result['sources'][eid]['snapshot'].endswith('unlinked-plan.md')
        ]
        assert len(found) == 1
        assert 'They have not been tested' in result['passages'][found[0]['passage']]
        assert result['assertions'].get('unlinked-plan') is None
        assert all(r['claim_review'] is None for r in result['source_context'].values())
        assert all(r['entity_link'] == 'LexicalOnly' for r in result['source_context'].values())
        assert found[0]['locator']['heading_path']
        graph = search_data.get('What is the Orion retry plan?', mode='graph')
        assert not graph['source_context']

    def test_accepted_only_cannot_promote_source_text_or_unreviewed_path(self, search_data):
        result = search_data.get(accepted_only=True)
        assert not result['source_context']
        assert not result['assertions']
        assert result['omissions']['source_only_excluded']
        decide(search_data.root, ROUTE, 'accept', reviewer='Test', reason='Checked')
        result = search_data.get(accepted_only=True)
        assert CLAIM in result['assertions']
        assert result['assertions'][CLAIM]['kind'] == 'Thought'
        assert not result['source_context']
        assert all(a['status'] == 'Accepted' for a in result['assertions'].values())
        assert not search_data.get(mode='text', accepted_only=True)['passages']

    def test_text_does_not_restore_rejected_assertions_or_confirm_same_name(self, search_data):
        decide(search_data.root, ROUTE, 'reject', reviewer='Test', reason='Wrong association')
        result = search_data.get('What Orion budget constraints were recorded?', mode='text')
        assert not result['assertions']
        assert not result['paths']
        assert not result['identities']
        assert result['source_context']
        assert all(v['entity_link'] == 'LexicalOnly' for v in result['source_context'].values())

    def test_changed_source_is_excluded_and_unknown_seed_is_not_guessed(self, search_data):
        (search_data.root / 'sources/dependency.md').write_text('changed bytes')
        result = search_data.get(mode='text')
        assert result['omissions']['invalid_citations'] > 0
        assert not any(s['snapshot'].endswith('dependency.md') for s in result['sources'].values())
        with pytest.raises(ValueError, match='canonical IRI'):
            retrieve(
                search_data.root,
                'Orion',
                search_data.policy,
                question='Orion dependencies',
                mode='hybrid',
            )

    def test_shared_budget_envelope_determinism_and_no_orphaned_records(
        self, search_data, subtests
    ):
        for mode in ('graph', 'text', 'hybrid'):
            for budget in (2000, 4000, 12000):
                with subtests.test(mode=mode, budget=budget):
                    result = search_data.get(
                        mode=mode, max_chars=budget, max_passages=2, max_assertions=2
                    )
                    wire = serialise(result)
                    assert len(wire) <= budget
                    assert len(wire) == result['usage']['characters']
                    assert len(wire.encode()) == result['usage']['utf8_bytes']
                    assert len(result['passages']) <= 2
                    assert len(result['assertions']) <= 2
                    assert wire == serialise(
                        search_data.get(
                            mode=mode, max_chars=budget, max_passages=2, max_assertions=2
                        )
                    )
                    for path in result['paths']:
                        assert all(step['assertion'] in result['assertions'] for step in path)
                    used = {s for a in result['assertions'].values() for s in a['sources']} | set(
                        result['source_context']
                    )
                    assert set(result['sources']) == used
        with pytest.raises(ValueError, match='envelope'):
            search_data.get(max_chars=10)

    def test_source_scan_and_candidate_limits_are_finite_and_visible(self, search_data):
        result = retrieve(
            search_data.root,
            SEED,
            search_data.policy,
            question='What Orion retries remain untested?',
            mode='hybrid',
            limits=Limits(max_source_revisions=1, max_source_sections=1, max_candidates=1),
        )
        assert result['usage']['source_revisions'] <= 1
        assert result['usage']['source_sections'] <= 1
        assert result['usage']['candidates'] <= 1
        assert result['omissions']['further_unknown']
        with pytest.raises(ValueError, match='max_candidates'):
            Limits(max_candidates=0)

    def test_rejects_empty_question_and_text_without_question(self, search_data):
        for question in ('', '   '):
            with pytest.raises(ValueError, match='nonempty question'):
                search_data.get(question)
        with pytest.raises(ValueError, match='require a question'):
            retrieve(search_data.root, SEED, search_data.policy, mode='text')

    def test_document_context_connects_revisions_without_merging_entities(self, search_data):
        first = search_data.source('named.md', '# Orion\nThe main workstream.\n')
        second = search_data.source(
            'unnamed.md', '# Dependencies\nA missing survey feed is a risk.\n'
        )
        search_data.dataset.add('urn:document:shared', RDF_TYPE, VOCAB + 'Document')
        for revision in (first, second):
            search_data.dataset.add('urn:document:shared', VOCAB + 'revision', revision)
        search_data.save()
        result = search_data.get(mode='text')
        contexts = [
            eid
            for eid in result['source_context']
            if result['sources'][eid]['snapshot'].endswith('unnamed.md')
        ]
        assert len(contexts) == 1
        assert result['source_context'][contexts[0]]['seed_context'] == 'LabelTermsInSameDocument'
        assert result['sources'][contexts[0]]['independence'] == 'Unknown'
        assert not result['identities']

    def test_incidental_body_mention_keeps_weaker_locality_than_entity_heading(self, search_data):
        search_data.source(
            'incidental.md', '# Measurement research\nOrion is one possible application.\n'
        )
        search_data.source('direct.md', '# Orion measurement\nThe experiment was completed.\n')
        search_data.save()
        result = search_data.get('What Orion measurement research was completed?', mode='text')
        localities = {
            result['sources'][match['source']]['snapshot'].rsplit('/', 1)[-1]: match['ranking'][
                'seed_locality'
            ]
            for match in result['matches']
        }
        assert localities['incidental.md'] == 'Document'
        assert localities['direct.md'] == 'Section'

    def test_oversized_section_is_omitted_intact_and_unicode_counts_are_exact(self, search_data):
        text = '# Orion\n## Retry plan\nRetry ' + 'λ' * 6000 + '\nThis is not delivered.\n'
        search_data.source('large.md', text)
        search_data.save()
        small = search_data.get('What is the Orion retry plan λ?', mode='text', max_chars=4000)
        assert not any(s['snapshot'].endswith('large.md') for s in small['sources'].values())
        large = search_data.get('What is the Orion retry plan λ?', mode='text')
        found = [s for s in large['sources'].values() if s['snapshot'].endswith('large.md')]
        assert len(found) == 1
        assert large['passages'][found[0]['passage']].endswith('This is not delivered.\n')
        assert large['usage']['utf8_bytes'] > large['usage']['characters']

    def test_stored_transcriptions_use_their_text_format_with_exact_provenance(
        self, search_data, subtests
    ):
        from knot.retrieval_engine.response import _quotation

        original = b'synthetic scanned notebook'
        (search_data.root / 'sources/notebook.pdf').write_bytes(original)
        revision = 'urn:revision:scanned-notebook'
        for key, value in (
            ('snapshotPath', 'sources/notebook.pdf'),
            ('sha256', digest(original)),
            ('warning', 'Unreviewed transcription; the original scan remains authoritative.'),
        ):
            search_data.dataset.add(revision, VOCAB + key, value, literal=True)
        search_data.dataset.add('urn:document:notebook', RDF_TYPE, VOCAB + 'Document')
        search_data.dataset.add('urn:document:notebook', VOCAB + 'revision', revision)
        base = copy.deepcopy(search_data.dataset)
        for suffix, heading in (('md', '#'), ('org', '*')):
            with subtests.test(format=suffix):
                search_data.dataset = copy.deepcopy(base)
                preamble = f'{heading} Background\n' + 'Unrelated background. ' * 400 + '\n'
                selected = f'{heading} Zephyr retries λ\nRetries are planned, not delivered.\n'
                text = preamble + selected
                path = 'sources/transcription.' + suffix
                (search_data.root / path).write_text(text)
                search_data.dataset.add(revision, VOCAB + 'transcriptionPath', path, literal=True)
                search_data.dataset.add(
                    revision, VOCAB + 'transcriptionSha256', digest(text.encode()), literal=True
                )
                search_data.save()
                result = retrieve(
                    search_data.root,
                    question='What retries are planned for Zephyr?',
                    mode='text',
                    policy=Policy(max_chars=5000, max_passages=1),
                )
                found = [s for s in result['sources'].values() if s['revision'] == revision]
                assert len(found) == 1
                source = found[0]
                assert _quotation(result, source) == selected
                assert source['snapshot'] == 'sources/notebook.pdf'
                assert source['sha256'] == digest(original)
                assert source['text_path'] == path
                assert source['text_sha256'] == digest(text.encode())
                assert source['verification'] == 'StoredTranscription'
                assert 'Unreviewed transcription' in source['warnings'][0]
                locator = source['locator']
                assert int(locator['characterOffset']) == len(preamble)
                assert int(locator['startLine']) == preamble.count('\n') + 1
                assert locator['heading_path'] == ['Zephyr retries λ']
                assert locator['section_complete']
                assert not locator['document_complete']

    def test_ranked_traversal_limits_and_invalid_routing_evidence(self, search_data, subtests):
        for change in ({'max_depth': 1}, {'max_expanded': 1}):
            with subtests.test(change=change):
                result = search_data.get(mode='graph', **change)
                assert CLAIM not in result['assertions']
                assert result['omissions']['further_unknown']
        (search_data.root / 'sources/association.md').unlink()
        result = search_data.get(mode='graph')
        assert CLAIM not in result['assertions']
        assert result['omissions']['citation_errors'] == {'MissingFile': 1}

    def test_source_framework_eligibility_is_explicit(self, search_data):
        aid = 'urn:assertion:extra-framework'
        search_data.claim(
            aid,
            'urn:competency:extra',
            'hasCriterion',
            'urn:criterion:extra',
            'Orion risk review definition.',
        )
        search_data.dataset.add(aid, VOCAB + 'recordKind', VOCAB + 'FrameworkDefinition')
        search_data.save()
        ordinary = search_data.get('What Orion risk review definition is recorded?', mode='text')
        included = search_data.get(
            'What Orion risk review definition is recorded?', mode='text', include_frameworks=True
        )
        assert not any(
            s['snapshot'].endswith('extra-framework.md') for s in ordinary['sources'].values()
        )
        assert any(
            s['snapshot'].endswith('extra-framework.md') for s in included['sources'].values()
        )

    def test_empty_question_result_has_exact_envelope_boundary(self, search_data):
        result = search_data.get(accepted_only=True)
        budget = len(serialise(result))
        budget = len(serialise(search_data.get(accepted_only=True, max_chars=budget)))
        assert len(serialise(search_data.get(accepted_only=True, max_chars=budget))) == budget
        with pytest.raises(ValueError, match='envelope'):
            search_data.get(accepted_only=True, max_chars=budget - 1)

    def test_word_forms_supply_lexical_context_without_identity_claims(self, search_data):
        search_data.dataset.add(
            SEED,
            'http://www.w3.org/2000/01/rdf-schema#label',
            'Deployment approval redesign',
            literal=True,
        )
        search_data.source(
            'approvals.md',
            '# Approvals\nRedesigned the pipeline: deployed with team approvers and ownership.\n',
        )
        search_data.save()
        result = search_data.get(
            'What ownership followed the deployment approval redesign?', mode='text'
        )
        assert any(s['snapshot'].endswith('approvals.md') for s in result['sources'].values())
        assert not result['identities']

    def test_keyword_heavy_long_section_does_not_crowd_out_concise_evidence(self, search_data):
        search_data.source('ownership.md', '# Orion\n## Result\nTeam ownership is established.\n')
        search_data.source(
            'long-distractor.md',
            '# Orion\n## Other\nOther team ownership is mentioned.\n'
            + 'Unrelated background. ' * 500,
        )
        search_data.save()
        result = search_data.get(
            'What ownership did other Orion teams gain?', mode='text', max_passages=1
        )
        assert len(result['sources']) == 1
        assert next(iter(result['sources'].values()))['snapshot'].endswith('ownership.md')

    def test_leadership_intent_recovers_demonstrated_independence_before_retention(
        self, search_data
    ):
        search_data.source(
            'outcome.md',
            '# Orion\n## Delivery\nThe team delivered independently while I was on leave.\n'
            'Correlation does not prove my process caused this outcome.\n',
        )
        search_data.source(
            'reading.md', '# Orion\n## Leadership outcomes\nI read a leadership book.\n'
        )
        search_data.save()
        result = retrieve(
            search_data.root,
            SEED,
            search_data.policy,
            question='What were my strongest Orion leadership outcomes?',
            mode='text',
            limits=Limits(max_candidates=1),
        )
        assert any(s['snapshot'].endswith('outcome.md') for s in result['sources'].values())
        assert 'Correlation does not prove' in ' '.join(result['passages'].values())

    def test_hybrid_prefers_qualifying_context_over_duplicate_graph_quotation(self, search_data):
        quote = 'All Orion reports are reconciled.'
        aid = 'urn:assertion:reports'
        search_data.claim(aid, SEED, 'reportedOutcome', 'urn:outcome:reports', quote)
        text = '# Orion reports\n' + quote + '\nCaveat: two reports still have missing data.\n'
        revision = search_data.source('qualified.md', text)
        # Both channels cite the same original revision and exact statement.
        from knot.rdf import META

        search_data.dataset.graphs[META.value] = {
            line
            for line in search_data.dataset.graphs[META.value]
            if not line.startswith(f'<{aid}:evidence> <{VOCAB}revision>')
        }
        search_data.dataset.add(aid + ':evidence', VOCAB + 'revision', revision)
        search_data.save()
        result = search_data.get('Were all Orion reports reconciled?', max_passages=1)
        assert 'Caveat: two reports' in ' '.join(result['passages'].values())
        assert aid in result['assertions']
        parent = next(match for match in result['matches'] if match['channel'] == 'graph')
        assert parent['context_sources']
        assert parent['context_reason'] == 'SameSourceUnitQualificationCue'

    def test_long_evidence_body_retains_qualification_without_interview_repetition(self):
        from knot.search import _sections

        text = (
            '* Orion delivery\n:PROPERTIES:\n:ID: delivery\n:END:\n'
            '- The team delivered independently.\n'
            '- Caveat: this does not prove the process caused delivery.\n'
            '- Why this matters: ' + 'Leadership interpretation. ' * 90 + '\n'
            '- Interview lens (Leadership): ' + 'Repeated interpretation. ' * 90 + '\n'
        )
        units = list(_sections(text, 'source.org'))
        body = next((quote, loc) for quote, loc in units if 'The team delivered' in quote)
        assert 'Caveat: this does not prove' in body[0]
        assert 'Interview lens' not in body[0]
        start = int(body[1]['characterOffset'])
        assert text[start : start + len(body[0])] == body[0]
        assert not body[1]['section_complete']

    def test_multiple_citations_keep_each_identified_qualification_with_the_claim(
        self, search_data
    ):
        from knot.rdf import META

        aid = 'urn:assertion:paired-reports'
        quote = 'Orion reports were completed.'
        search_data.claim(aid, SEED, 'reportedOutcome', 'urn:outcome:reports', quote)
        first = search_data.source(
            'first-qualified.md',
            '# Orion reports\n' + quote + '\nHowever, acceptance is pending.\n',
        )
        second = search_data.source(
            'second-qualified.md',
            '# Orion reports\n' + quote + '\nCaveat: reconciliation remains unverified.\n',
        )
        search_data.dataset.graphs[META.value] = {
            line
            for line in search_data.dataset.graphs[META.value]
            if not line.startswith(f'<{aid}:evidence> <{VOCAB}revision>')
        }
        search_data.dataset.add(aid + ':evidence', VOCAB + 'revision', first)
        search_data.dataset.add(aid, DERIVED, aid + ':second')
        search_data.dataset.add(aid + ':second', VOCAB + 'revision', second)
        search_data.dataset.add(aid + ':second', VOCAB + 'quote', quote, literal=True)
        search_data.save()
        result = search_data.get('What Orion report outcomes are recorded?', max_passages=2)
        assert aid in result['assertions']
        parent = next(
            m
            for m in result['matches']
            if m['channel'] == 'graph'
            and aid in {s['assertion'] for s in result['paths'][m['path']]}
        )
        assert len(parent['context_sources']) == 2

    def test_high_degree_project_seed_can_expand_more_than_four_relevant_routes(self, search_data):
        for i in range(7):
            work = f'urn:work:team:{i}'
            search_data.claim(
                f'urn:assertion:route-{i}', work, 'relatedTo', SEED, f'Team {i} belongs to Orion.'
            )
            search_data.claim(
                f'urn:assertion:outcome-{i}',
                work,
                'reportedOutcome',
                f'urn:outcome:{i}',
                f'Team {i} delivered independently with leadership support.',
            )
        search_data.save()
        result = search_data.get(
            'What Orion leadership outcomes demonstrate independence?',
            mode='graph',
            hub_degree=5,
            max_chars=100000,
            max_passages=30,
            max_assertions=30,
        )
        assert len(result['paths']) > 4
        assert result['usage']['expanded'] <= search_data.policy.max_expanded

    def test_multihop_lookahead_prioritises_deep_evidence_without_generic_shortcuts(
        self, search_data
    ):
        search_data.claim(
            'urn:assertion:deep-route',
            'urn:work:outer',
            'relatedTo',
            SEED,
            'Outer work belongs to Orion.',
        )
        search_data.claim(
            'urn:assertion:deep-link',
            'urn:work:outer',
            'relatedTo',
            'urn:work:inner',
            'Inner work is related to outer work.',
        )
        search_data.claim(
            'urn:assertion:deep-dependency',
            'urn:work:inner',
            'dependsOn',
            'urn:dependency:retry',
            'The retry dependency remains outstanding.',
        )
        search_data.save()
        result = search_data.get(
            'What Orion retry dependency remains outstanding?',
            mode='graph',
            max_depth=3,
            max_degree=1,
        )
        assert 'urn:assertion:deep-dependency' in result['assertions']
        assert len(result['paths'][0]) == 3
        search_data.dataset.add('urn:work:inner', RDF_TYPE, VOCAB + 'Person')
        search_data.save()
        result = search_data.get(
            'What Orion retry dependency remains outstanding?',
            mode='graph',
            max_depth=3,
            max_degree=1,
        )
        assert 'urn:assertion:deep-dependency' not in result['assertions']

    def test_qualification_in_interpretation_tail_keeps_whole_section(self):
        from knot.search import _sections

        text = (
            '* Orion outcome\n- Delivered.\n- Why this matters: '
            + 'Background. ' * 180
            + '\n- Caveat: this is not yet verified.\n'
        )
        units = list(_sections(text, 'source.org'))
        assert len(units) == 1
        assert units[0][0] == text
        assert units[0][1]['section_complete']

    def test_invalid_assertion_citation_cannot_supply_seed_context_to_unnamed_source(
        self, search_data
    ):
        from knot.rdf import META

        aid = 'urn:assertion:bad-anchor'
        search_data.claim(
            aid, SEED, 'dependsOn', 'urn:feed:secret', 'The secret feed remains missing.'
        )
        search_data.dataset.graphs[META.value] = {
            line
            for line in search_data.dataset.graphs[META.value]
            if not line.startswith(f'<{aid}:evidence> <{VOCAB}quote>')
        }
        search_data.dataset.add(
            aid + ':evidence', VOCAB + 'quote', 'Absent quotation', literal=True
        )
        search_data.save()
        result = search_data.get('What Orion secret feed remains missing?', mode='text')
        assert not any(s['snapshot'].endswith('bad-anchor.md') for s in result['sources'].values())
        assert result['omissions']['invalid_citations'] > 0

    def test_question_cli_preserves_arguments_and_wire_budget(self, search_data):
        question = 'What unresolved dependencies threaten Orion?'
        run = subprocess.run(
            [
                'just',
                'retrieval',
                'get',
                SEED,
                '--data-root',
                str(search_data.root),
                '--question',
                question,
                '--mode',
                'hybrid',
                '--max-chars',
                '12000',
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert run.stdout == serialise(search_data.get(question, max_chars=12000))
        assert json.loads(run.stdout)['question'] == question

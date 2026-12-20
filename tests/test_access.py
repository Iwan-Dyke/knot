from __future__ import annotations

import json

import pytest
from retrieval_fixture import CLAIM, ROUTE, SEED, make_fixture

from knot.access import AccessScope
from knot.inventory import digest
from knot.query import load_store
from knot.rdf import DERIVED, LABEL, RDF_TYPE, VOCAB, one, values
from knot.retrieval import Policy, lookup, retrieve, serialise
from knot.review import decide


@pytest.mark.integration
class TestAccess:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path
        self.dataset = make_fixture(self.root)
        store = load_store(self.root / 'graph')
        self.pins = {}
        for aid in (ROUTE, CLAIM):
            for eid in values(store, aid, DERIVED):
                revision = one(store, eid.value, VOCAB + 'revision').value
                self.pins[revision] = one(store, revision, VOCAB + 'sha256').value
        self.scope = AccessScope(revisions=tuple(sorted(self.pins.items())))
        self.policy = Policy(max_chars=30000)

    def test_default_denies_and_whole_dataset_requires_explicit_grant(self):
        assert not lookup(self.root, 'Orion', scope=AccessScope())['candidates']
        assert lookup(self.root, 'Orion', scope=AccessScope.all()) == lookup(self.root, 'Orion')
        with pytest.raises(ValueError, match='canonical IRI'):
            retrieve(self.root, SEED, self.policy, scope=AccessScope())

    def test_scope_filters_before_traversal_ranking_and_source_scanning(self):
        result = retrieve(self.root, SEED, self.policy, scope=self.scope)
        assert set(result['assertions']) == {ROUTE, CLAIM}
        assert result['omissions']['hubs'] == 0
        assert not result['omissions']['further_unknown']
        ranked = retrieve(
            self.root,
            SEED,
            self.policy,
            question='What Orion retries and dependencies are recorded?',
            mode='hybrid',
            scope=self.scope,
        )
        assert all(s['revision'] in self.pins for s in ranked['sources'].values())
        assert ranked['usage']['source_revisions'] == 2
        assert 'unlinked.md' not in serialise(ranked)
        assert ranked['assertions'][CLAIM]['kind'] == 'Thought'

    def test_hidden_alias_and_entity_ids_do_not_leak_through_shared_canonical_node(self):
        self.dataset.add('urn:mention:hidden', LABEL, 'Secret project nickname', literal=True)
        self.dataset.add('urn:mapping:hidden', VOCAB + 'sourceEntity', 'urn:mention:hidden')
        self.dataset.add('urn:mapping:hidden', VOCAB + 'entity', SEED)
        self.dataset.add('urn:mapping:hidden', VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())
        assert lookup(self.root, 'Secret project nickname')['candidates']
        assert not lookup(self.root, 'Secret project nickname', scope=self.scope)['candidates']
        response = serialise(retrieve(self.root, SEED, self.policy, scope=self.scope))
        assert 'Secret' not in response
        assert 'urn:mapping:hidden' not in response
        assert 'urn:project:other' not in response

    def test_mixed_evidence_assertion_is_excluded_instead_of_partially_redacted(self):
        self.dataset.add(CLAIM, DERIVED, 'urn:assertion:unlinked:evidence')
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())
        result = retrieve(self.root, SEED, self.policy, scope=self.scope)
        assert CLAIM not in result['assertions']
        assert 'unlinked.md' not in serialise(result)

    def test_review_replay_still_controls_accepted_only_paths(self):
        assert (
            not retrieve(self.root, SEED, self.policy, scope=self.scope)['assertions'][ROUTE][
                'status'
            ]
            == 'Accepted'
        )
        decide(self.root, ROUTE, 'accept', reviewer='Test', reason='Checked')
        result = retrieve(
            self.root, SEED, Policy(max_chars=30000, accepted_only=True), scope=self.scope
        )
        assert CLAIM in result['assertions']
        decide(self.root, ROUTE, 'reject', reviewer='Test', reason='Withdrawn')
        assert not lookup(self.root, SEED, scope=self.scope)['candidates']

    def test_scope_schema_and_hash_pins_fail_closed(self):
        path = self.root / 'scope.json'
        path.write_text(json.dumps({'revisions': self.pins}))
        assert AccessScope.from_file(path) == self.scope
        with pytest.raises(ValueError, match='Source grant'):
            AccessScope(revisions=((next(iter(self.pins)), '0' * 64),)).apply(*self.prepared())
        path.write_text('{"themes": ["shared"]}')
        with pytest.raises(ValueError, match='revisions object'):
            AccessScope.from_file(path)

    def test_granted_source_only_record_does_not_include_a_denied_document_revision(self):
        text = '# urn:project:orion\nMissing feed dependency remains unresolved.\n'
        (self.root / 'sources/granted.md').write_text(text)
        revision = 'urn:revision:granted'
        self.dataset.add(revision, VOCAB + 'snapshotPath', 'sources/granted.md', literal=True)
        self.dataset.add(revision, VOCAB + 'sha256', digest(text.encode()), literal=True)
        self.dataset.add('urn:document:shared', RDF_TYPE, VOCAB + 'Document')
        self.dataset.add('urn:document:shared', VOCAB + 'revision', revision)
        store = load_store(self.root / 'graph')
        other = one(store, 'urn:assertion:unlinked:evidence', VOCAB + 'revision').value
        self.dataset.add('urn:document:shared', VOCAB + 'revision', other)
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())
        scope = AccessScope(
            revisions=tuple(sorted({**self.pins, revision: digest(text.encode())}.items()))
        )
        result = retrieve(
            self.root,
            SEED,
            self.policy,
            question='What unresolved feed dependencies threaten Orion?',
            mode='hybrid',
            scope=scope,
        )
        assert any(s['snapshot'] == 'sources/granted.md' for s in result['sources'].values())
        assert 'unlinked.md' not in serialise(result)
        assert other not in serialise(result)

    def test_hidden_neighbours_do_not_change_visible_degree_counts(self):
        ranked = retrieve(
            self.root,
            SEED,
            self.policy,
            scope=self.scope,
            question='What unresolved Orion feed dependencies are recorded?',
            mode='hybrid',
        )
        for index in range(30):
            aid = 'urn:hidden:' + str(index)
            self.dataset.add(
                'urn:hidden:entity:' + str(index), VOCAB + 'relatedTo', SEED, graph=aid
            )
            self.dataset.add(aid, RDF_TYPE, VOCAB + 'Assertion')
            self.dataset.add(aid, DERIVED, 'urn:assertion:unlinked:evidence')
            for key, value in [
                ('reviewStatus', 'Unreviewed'),
                ('origin', 'Explicit'),
                ('lifecycle', 'Active'),
            ]:
                self.dataset.add(aid, VOCAB + key, VOCAB + value)
            for key in ('subjectLabel', 'objectLabel', 'rationale'):
                self.dataset.add(aid, VOCAB + key, 'Hidden', literal=True)
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())
        result = retrieve(self.root, SEED, self.policy, scope=self.scope)
        assert not result['omissions']['limits']
        assert set(result['assertions']) == {ROUTE, CLAIM}
        after = retrieve(
            self.root,
            SEED,
            self.policy,
            scope=self.scope,
            question='What unresolved Orion feed dependencies are recorded?',
            mode='hybrid',
        )
        # Editing the dataset invalidates the global classification fingerprint;
        # compare the scoped ranking and evidence, independent of that status.
        for key in ('ranking', 'matches', 'passages', 'paths', 'source_context', 'omissions'):
            assert ranked[key] == after[key]

    def prepared(self):
        from knot.retrieval import _prepare

        return _prepare(self.root)


class TestRevisionPins:
    def test_the_same_revision_cannot_be_granted_twice_with_different_hashes(self):
        revision = 'urn:revision:example'
        with pytest.raises(ValueError, match='unique immutable pairs'):
            AccessScope(revisions=((revision, 'a' * 64), (revision, 'b' * 64)))

    def test_whole_dataset_access_cannot_be_combined_with_a_pin(self):
        with pytest.raises(ValueError, match='Choose revision pins'):
            AccessScope(revisions=(('urn:revision:example', 'a' * 64),), whole_dataset=True)

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest
from pyoxigraph import NamedNode, RdfFormat, Store
from retrieval_fixture import CLAIM, CLAIM_SOURCE, ROUTE, SEED, SOURCE_WORK, WORK, make_fixture

from knot.access import AccessScope
from knot.inventory import digest
from knot.notes import build_note_projection, create_note, note_history, read_note, save_note
from knot.query import load_store
from knot.rdf import DERIVED, LABEL, RDF_TYPE, VOCAB, one, values
from knot.retrieval import Policy, lookup, retrieve, serialise
from knot.review import decide, fingerprint

CURRENT = NamedNode('urn:knot:notes')
HISTORY = NamedNode('urn:knot:note-history')
CONCEPT = 'urn:concept:constraints'


@pytest.mark.integration
class TestNoteGraph:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path
        self.dataset = make_fixture(self.root)
        self.dataset.add(CONCEPT, RDF_TYPE, VOCAB + 'Concept')
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())

    def files(self):
        return {
            p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()
        }

    def entities(self, store, subject, graph=CURRENT):
        return {v.value for v in values(store, subject, VOCAB + 'associatedEntity', graph)}

    def test_multiple_canonical_entities_share_one_body_and_no_assertion_status(self):
        original = self.files()
        initial = load_store(self.root / 'graph')
        assertions = set(
            initial.quads_for_pattern(
                None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), None
            )
        )
        body = 'A reflection on engineering and constraints.\r\nλ🙂\n'
        note = create_note(self.root, body, entities=[CONCEPT, SEED], kind='Thought')
        store = load_store(self.root / 'graph')
        assert self.entities(store, note['note']) == {SEED, CONCEPT}
        assert note['entities'] == sorted([SEED, CONCEPT])
        assert one(store, note['note'], VOCAB + 'noteKind', CURRENT).value == VOCAB + 'Thought'
        assert (
            one(store, note['note'], VOCAB + 'currentRevision', CURRENT).value == note['revision']
        )
        found = list(
            store.query(f"""SELECT ?note WHERE {{
            GRAPH <urn:knot:notes> {{ ?note <{VOCAB}associatedEntity> <{CONCEPT}> , <{SEED}> }}
        }}""")
        )
        assert [row['note'].value for row in found] == [note['note']]
        assert (self.root / note['body_path']).read_bytes() == body.encode()
        assert list((self.root / 'sources/revisions').glob('*/note.txt')) == [
            self.root / note['body_path']
        ]
        assert all((self.root / path).read_bytes() == content for path, content in original.items())
        for graph in (CURRENT, HISTORY):
            assert not values(store, note['note'], VOCAB + 'reviewStatus', graph)
            assert not values(store, note['revision'], VOCAB + 'reviewStatus', graph)
        assert body not in build_note_projection(self.root, store).decode()
        assert (
            set(
                store.quads_for_pattern(
                    None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), None
                )
            )
            == assertions
        )

    def test_note_only_dataset_supports_independent_unclassified_resources(self, tmp_path_factory):
        root = tmp_path_factory.mktemp('separate')
        note = create_note(root, 'No entity or classification required.')
        store = load_store(root / 'graph')
        assert note['entities'] == []
        assert note['kind'] is None
        assert NamedNode(VOCAB + 'Note') in values(store, note['note'], RDF_TYPE, CURRENT)
        assert not self.entities(store, note['note'])
        assert not values(store, note['note'], VOCAB + 'noteKind', CURRENT)
        assert not (root / 'graph').exists()

    def test_associations_and_classification_change_only_through_revisions(self):
        first = create_note(self.root, 'Same source.', entities=[SEED], kind='Hypothesis')
        first_path = self.root / 'notes/revisions' / (first['revision'].rsplit(':', 1)[1] + '.json')
        original = first_path.read_bytes()
        second = save_note(
            self.root,
            first['note'],
            first['body'],
            expected=first['revision'],
            entities=[SEED, CONCEPT],
        )
        third = save_note(
            self.root,
            first['note'],
            first['body'],
            expected=second['revision'],
            entities=[CONCEPT],
            kind=None,
        )
        assert first_path.read_bytes() == original
        assert len({r['body_path'] for r in note_history(self.root, first['note'])}) == 1
        store = load_store(self.root / 'graph')
        assert self.entities(store, first['note']) == {CONCEPT}
        assert self.entities(store, first['revision'], HISTORY) == {SEED}
        assert self.entities(store, second['revision'], HISTORY) == {SEED, CONCEPT}
        assert self.entities(store, third['revision'], HISTORY) == {CONCEPT}
        assert not values(store, first['note'], VOCAB + 'noteKind', CURRENT)
        assert (
            one(store, first['revision'], VOCAB + 'noteKind', HISTORY).value == VOCAB + 'Hypothesis'
        )
        cleared = save_note(
            self.root, first['note'], first['body'], expected=third['revision'], entities=[]
        )
        assert not self.entities(load_store(self.root / 'graph'), cleared['note'])

    def test_accepted_identity_mappings_are_reused_and_normalized_idempotently(self):
        note = create_note(
            self.root, 'Explicit identity.', entities=[SOURCE_WORK, CLAIM_SOURCE, WORK]
        )
        assert note['entities'] == [WORK]
        before = self.files()
        same = save_note(
            self.root,
            note['note'],
            note['body'],
            expected=note['revision'],
            entities=[CLAIM_SOURCE, SOURCE_WORK],
        )
        assert same['revision'] == note['revision']
        assert self.files() == before

    def test_labels_unknown_ids_and_unreviewed_identity_proposals_do_not_establish_identity(
        self, subtests
    ):
        self.dataset.add('urn:mention:pending', LABEL, 'Orion', literal=True)
        self.dataset.add('urn:mapping:pending', VOCAB + 'sourceEntity', 'urn:mention:pending')
        self.dataset.add('urn:mapping:pending', VOCAB + 'entity', SEED)
        self.dataset.add('urn:mapping:pending', VOCAB + 'reviewStatus', VOCAB + 'Unreviewed')
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())
        before = self.files()
        for entities in (
            ['Orion'],
            ['urn:entity:unknown'],
            ['urn:mention:pending'],
            'urn:project:orion',
        ):
            with subtests.test(entities=entities), pytest.raises(ValueError, match='IRI'):
                create_note(self.root, 'Not silently merged.', entities=entities)
            assert self.files() == before
        for kind in ('Truth', [], False):
            with subtests.test(kind=kind), pytest.raises(ValueError, match='knowledge kind'):
                create_note(
                    self.root, 'Unclassified is allowed, invented kinds are not.', kind=kind
                )

    def test_same_label_entities_remain_distinct(self):
        note = create_note(
            self.root, 'Two different projects.', entities=[SEED, 'urn:project:other']
        )
        assert self.entities(load_store(self.root / 'graph'), note['note']) == {
            SEED,
            'urn:project:other',
        }

    def test_invalid_updates_and_conflicting_accepted_identities_leave_notes_unchanged(
        self, subtests
    ):
        note = create_note(self.root, 'Explicit association.', entities=[SEED], kind='Thought')
        before = self.files()
        for extra in ({'entities': ['urn:unknown']}, {'kind': 'ObjectiveTruth'}):
            with (
                subtests.test(extra=extra),
                pytest.raises(ValueError, match='existing entity|knowledge kind'),
            ):
                save_note(self.root, note['note'], note['body'], expected=note['revision'], **extra)
            assert self.files() == before
        self.dataset.add('urn:mapping:conflict', VOCAB + 'sourceEntity', SOURCE_WORK)
        self.dataset.add('urn:mapping:conflict', VOCAB + 'entity', CONCEPT)
        self.dataset.add('urn:mapping:conflict', VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())
        before = self.files()
        with pytest.raises(ValueError, match='Conflicting accepted identity'):
            create_note(self.root, 'Cannot choose a mapping.', entities=[SOURCE_WORK])
        assert self.files() == before

    def test_later_accepted_identity_is_projected_without_rewriting_declared_history(self):
        note = create_note(self.root, 'A declared association.', entities=[WORK])
        before = (self.root / 'notes/registry.json').read_bytes()
        self.dataset.add('urn:mapping:later', VOCAB + 'sourceEntity', WORK)
        self.dataset.add('urn:mapping:later', VOCAB + 'entity', CONCEPT)
        self.dataset.add('urn:mapping:later', VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())
        store = load_store(self.root / 'graph')
        assert self.entities(store, note['note']) == {CONCEPT}
        assert self.entities(store, note['revision'], HISTORY) == {WORK}
        assert read_note(self.root, note['note'])['entities'] == [WORK]
        assert (self.root / 'notes/registry.json').read_bytes() == before

    def test_later_identity_also_projects_declared_entities_but_retains_their_history(self):
        source = 'urn:knot:entity:00000000-0000-4000-8000-000000000105'
        note = create_note(
            self.root,
            'A declared concept.',
            navigation={
                'themes': [],
                'links': [],
                'declarations': [
                    {
                        'id': source,
                        'label': 'Declared concept',
                        'type': 'Concept',
                        'quote': 'declared concept',
                        'offset': 2,
                    }
                ],
            },
        )
        self.dataset.add('urn:mapping:declaration', VOCAB + 'sourceEntity', source)
        self.dataset.add('urn:mapping:declaration', VOCAB + 'entity', CONCEPT)
        self.dataset.add('urn:mapping:declaration', VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        (self.root / 'graph/claims.trig').write_text(self.dataset.text())
        before = self.files()
        store = load_store(self.root / 'graph')
        assert self.entities(store, note['note']) == {CONCEPT}
        assert self.entities(store, note['revision'], HISTORY) == {source}
        assert self.files() == before

    def test_projection_is_deterministic_verified_and_does_not_mutate_inputs(self):
        note = create_note(self.root, 'One unchanged source.', entities=[SEED, CONCEPT])
        create_note(self.root, 'Independent.', kind='Question')
        store = load_store(self.root / 'graph', include_notes=False)
        original = set(store)
        before = self.files()
        projection = build_note_projection(self.root, store)
        assert build_note_projection(self.root, store) == projection
        assert set(store) == original
        assert self.files() == before
        parsed = Store()
        parsed.load(input=projection, format=RdfFormat.TRIG)
        assert one(parsed, note['revision'], VOCAB + 'sha256', HISTORY).value == note['body_sha256']
        assert set(load_store(self.root / 'graph')) == set(load_store(self.root / 'graph'))
        (self.root / note['body_path']).write_text('Corruption')
        with pytest.raises(ValueError, match='hash'):
            build_note_projection(self.root, store)
        assert set(store) == original
        with pytest.raises(ValueError, match='evidence hash'):
            load_store(self.root / 'graph')

    def test_corrupt_revision_manifest_cannot_be_projected(self):
        note = create_note(self.root, 'A source.', entities=[SEED])
        manifest = self.root / 'notes/revisions' / (note['revision'].rsplit(':', 1)[1] + '.json')
        manifest.write_bytes(manifest.read_bytes() + b' ')
        before = self.files()
        with pytest.raises(ValueError, match='hash'):
            load_store(self.root / 'graph')
        assert self.files() == before

    def test_projection_reads_one_committed_registry_snapshot_during_a_save(self):
        from knot.graph import note_projection

        note = create_note(self.root, 'A source.', entities=[SEED])
        original = note_projection.read_history
        changed = False

        def interleaved(root, note_id, registry):
            nonlocal changed
            if not changed:
                changed = True
                save_note(
                    root, note_id, note['body'], expected=note['revision'], entities=[CONCEPT]
                )
            return original(root, note_id, registry)

        with patch('knot.graph.note_projection.read_history', side_effect=interleaved):
            store = load_store(self.root / 'graph')
        assert self.entities(store, note['note']) == {SEED}
        assert (
            one(store, note['note'], VOCAB + 'currentRevision', CURRENT).value == note['revision']
        )
        assert self.entities(load_store(self.root / 'graph'), note['note']) == {CONCEPT}

    @pytest.mark.parametrize('review_safe', [False, True])
    @pytest.mark.parametrize('check_registry', [False, True])
    def test_concurrent_creates_cannot_declare_one_entity_twice(self, review_safe, check_registry):
        from knot.writing import notes

        entity = 'urn:knot:entity:00000000-0000-4000-8000-000000000018'
        gate = Barrier(2, timeout=10)
        writer = notes._writer
        expected = notes.registry_token(self.root) if check_registry else None

        def enter_writer(*args, **kwargs):
            # Both owners finish preflight first. Use the real locks and store.
            gate.wait()
            return writer(*args, **kwargs)

        def publish(label):
            declaration = {
                'id': entity,
                'label': label,
                'type': 'Concept',
                'quote': label,
                'offset': 0,
            }
            try:
                return create_note(
                    self.root,
                    label,
                    navigation={'themes': [], 'links': [], 'declarations': [declaration]},
                    review_safe=review_safe,
                    expected_registry=expected,
                )
            except ValueError as exc:
                if check_registry:
                    # Task clients rely on this conflict to reload their snapshot.
                    assert isinstance(exc, notes.StaleRevision)
                    assert 'Note registry changed' in str(exc)
                else:
                    assert 'Entity identifier already declared' in str(exc)
                return None

        with (
            patch.object(notes, '_writer', enter_writer),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            results = list(pool.map(publish, ['Garden mint', 'Storm clouds']))
        assert results.count(None) == 1
        saved = next(note for note in results if note is not None)
        assert notes.list_notes(self.root) == [saved]
        store = load_store(self.root / 'graph')
        assert {
            q.object.value
            for q in store.quads_for_pattern(NamedNode(entity), NamedNode(LABEL), None, CURRENT)
        } == {saved['body']}

    def test_concurrent_association_edits_preserve_expected_head_protection(self):
        note = create_note(self.root, 'A source.', entities=[SEED])
        barrier = Barrier(2)

        def update(entities):
            barrier.wait(timeout=5)
            try:
                return save_note(
                    self.root,
                    note['note'],
                    note['body'],
                    expected=note['revision'],
                    entities=entities,
                )
            except ValueError as error:
                return str(error)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(update, [[CONCEPT], []]))
        assert sum(isinstance(r, dict) for r in results) == 1
        assert any(isinstance(r, str) and 'head changed' in r for r in results)
        history = note_history(self.root, note['note'])
        assert len(history) == 2
        assert history[0]['entities'] == [SEED]
        assert self.entities(load_store(self.root / 'graph'), note['note']) == set(
            history[-1]['entities']
        )

    def test_v1_manifests_remain_immutable_and_upgrade_only_after_a_real_change(self):
        body = b'Legacy source.\r\n'
        sha = digest(body)
        note_id = 'urn:knot:note:12345678-1234-4234-8234-123456789abc'
        manifest = {
            'schema_version': 1,
            'note': note_id,
            'parent': None,
            'body_sha256': sha,
            'body_path': f'sources/revisions/{sha}/note.txt',
            'format': 'markdown',
            'created_at': '2026-11-04T12:00:00.000000Z',
            'modified_at': '2026-11-04T12:00:00.000000Z',
            'title': None,
            'author': None,
            'agent': None,
            'reason': None,
        }
        raw = (
            json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n'
        ).encode()
        key = digest(raw)
        revision = 'urn:knot:note-revision:' + key
        snapshot = self.root / manifest['body_path']
        snapshot.parent.mkdir(parents=True)
        snapshot.write_bytes(body)
        path = self.root / 'notes/revisions' / (key + '.json')
        path.parent.mkdir(parents=True)
        path.write_bytes(raw)
        (self.root / 'notes/registry.json').write_text(
            json.dumps({'schema_version': 1, 'notes': {note_id: revision}})
        )
        legacy = read_note(self.root, note_id)
        assert legacy['entities'] == []
        assert legacy['kind'] is None
        assert save_note(self.root, note_id, body, expected=revision)['revision'] == revision
        updated = save_note(
            self.root, note_id, body, expected=revision, entities=[SEED], kind='Observation'
        )
        assert updated['schema_version'] == 2
        assert updated['parent'] == revision
        assert path.read_bytes() == raw
        assert snapshot.read_bytes() == body
        assert len(note_history(self.root, note_id)) == 2
        assert self.entities(load_store(self.root / 'graph'), note_id) == {SEED}

    def test_factual_retrieval_scopes_and_review_history_remain_unchanged(self):
        policy = Policy(max_chars=30000)
        question = 'What Orion dependencies remain unresolved?'
        before = {}
        base = load_store(self.root / 'graph')
        pins = {}
        for aid in (CLAIM, ROUTE):
            for evidence in values(base, aid, DERIVED):
                revision = one(base, evidence.value, VOCAB + 'revision').value
                pins[revision] = one(base, revision, VOCAB + 'sha256').value
        restricted = AccessScope(revisions=tuple(sorted(pins.items())))
        for scope in (None, AccessScope.all(), restricted):
            for mode in ('graph', 'text', 'hybrid'):
                before[scope, mode] = serialise(
                    retrieve(self.root, SEED, policy, question=question, mode=mode, scope=scope)
                )
        aliases = lookup(self.root, 'Orion')
        store = load_store(self.root / 'graph')
        signature = fingerprint(store, CLAIM)
        note = create_note(
            self.root,
            'Secret Orion dependencies. No factual assertion.',
            entities=[SEED],
            kind='Thought',
        )
        assert fingerprint(load_store(self.root / 'graph'), CLAIM) == signature
        for scope, mode in before:
            after = retrieve(self.root, SEED, policy, question=question, mode=mode, scope=scope)
            if scope == restricted or mode == 'graph':
                assert before[scope, mode] == serialise(after)
            else:
                assert any('native_note' in s for s in after['sources'].values())
        assert lookup(self.root, 'Orion') == aliases
        assert not lookup(self.root, 'Secret', scope=AccessScope())['candidates']
        # A note outside a source-pinned grant cannot affect its retrieval/review.
        (self.root / note['body_path']).write_text('Corrupt note')
        assert before[restricted, 'hybrid'] == serialise(
            retrieve(self.root, SEED, policy, question=question, mode='hybrid', scope=restricted)
        )
        decide(
            self.root,
            ROUTE,
            'reject',
            reviewer='Test',
            reason='Explicit review remains independent',
        )
        historical = load_store(self.root / 'graph', history=True, include_notes=False)
        assert one(historical, ROUTE, VOCAB + 'reviewStatus').value == VOCAB + 'Rejected'
        assert not list(
            load_store(self.root / 'graph', include_notes=False).quads_for_pattern(
                None, None, None, NamedNode(ROUTE)
            )
        )
        (self.root / note['body_path']).write_bytes(note['body'].encode())
        projected = load_store(self.root / 'graph')
        assert self.entities(projected, note['note']) == {SEED}
        assert not list(projected.quads_for_pattern(None, None, None, NamedNode(ROUTE)))

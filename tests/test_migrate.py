from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from pyoxigraph import RdfFormat, Store

from knot.inventory import build_inventory, digest
from knot.migrate import migrate


@pytest.mark.integration
class TestMigration:
    @pytest.mark.parametrize('missing_digest', [False, True])
    def test_extractor_drift_cannot_change_text_under_the_same_source_revision(
        self, tmp_path, monkeypatch, missing_digest
    ):
        (tmp_path / 'sources').mkdir()
        with ZipFile(tmp_path / 'sources/pages.zip', 'w') as archive:
            archive.writestr('example.pdf', b'Synthetic bytes for a stub PDF extractor')
        build_inventory(tmp_path)
        text = 'A synthetic finding.\n'
        monkeypatch.setattr('knot.shared.text._extract_pdf', lambda path, warnings: text)
        before = migrate(tmp_path)
        extraction = next(name for name in before['outputs'] if name.startswith('migration/text/'))
        ledger = tmp_path / 'migration/conversion.json'
        if missing_digest:
            partial = json.loads(ledger.read_bytes())
            del partial['outputs'][extraction]
            ledger.write_text(json.dumps(partial))
        original = ledger.read_bytes()
        text += 'Additional context from a different extractor.\n'
        with pytest.raises(ValueError, match='extracted text'):
            migrate(tmp_path)
        assert ledger.read_bytes() == original
        for path, expected in before['outputs'].items():
            assert digest((tmp_path / path).read_bytes()) == expected

    def test_roundtrip_provenance_coverage_and_rerun(self, migration_data):
        first = migrate(migration_data.root)
        assert first['summary']['candidate_assertions'] == 1
        assert first['summary']['human_accepted_assertions'] == 0
        passages = first['revisions'][migration_data.claim['source_sha256']]['passages']
        assert len(passages[1]['assertions']) == 1
        assert passages[0]['semantic_status'] == 'pending'
        graph = migration_data.root / 'graph/knowledge.trig'
        original = graph.read_bytes()
        assert first == migrate(migration_data.root)
        assert original == graph.read_bytes()
        store = Store()
        store.load(path=graph, format=RdfFormat.TRIG)
        result = list(
            store.query(
                'SELECT ?a WHERE { GRAPH <urn:knot:metadata> { ?a <urn:knot:vocab:reviewStatus> <urn:knot:vocab:Unreviewed> }}'
            )
        )
        assert len(result) == 1
        # Aliases on a shared identity must not multiply evidence query rows.
        store.update(
            'INSERT { GRAPH <urn:knot:metadata> { ?s <http://www.w3.org/2000/01/rdf-schema#label> "Alias" }} WHERE { GRAPH <urn:knot:metadata> { ?s <http://www.w3.org/2000/01/rdf-schema#label> "Atlas" }}'
        )
        evidence_query = Path('queries/evidence.rq').read_text()
        assert len(list(store.query(evidence_query))) == 1
        loaded = Store()
        loaded.load(input=store.dump(format=RdfFormat.TRIG), format=RdfFormat.TRIG)
        assert set(store) == set(loaded)

    def test_invalid_quote_rejected_before_graph_write(self, migration_data):
        migration_data.claim['quote'] = 'Invented quote'
        migration_data.claim_path.write_text(json.dumps([migration_data.claim]))
        with pytest.raises(ValueError, match='quote'):
            migrate(migration_data.root)
        assert not (migration_data.root / 'graph/knowledge.trig').exists()

    def test_curation_directory_preserves_legacy_graph_and_ledger(self, migration_data):
        first = migrate(migration_data.root)
        graph = migration_data.root / 'graph/knowledge.trig'
        original = graph.read_bytes()
        (migration_data.root / 'curation').mkdir()
        migration_data.claim_path.rename(
            migration_data.root / 'curation' / migration_data.claim_path.name
        )
        assert first == migrate(migration_data.root)
        assert graph.read_bytes() == original

    def test_new_dataset_records_current_curation_location(self, migration_data):
        (migration_data.root / 'curation').mkdir()
        migration_data.claim_path.rename(
            migration_data.root / 'curation' / migration_data.claim_path.name
        )
        result = migrate(migration_data.root)
        assert result['summary']['candidate_assertions'] == 1
        store = Store()
        store.load(path=migration_data.root / 'graph/knowledge.trig', format=RdfFormat.TRIG)
        rows = list(
            store.query(
                'SELECT ?path WHERE { GRAPH <urn:knot:metadata> { '
                '?assertion <urn:knot:vocab:curationFile> ?path }}'
            )
        )
        assert [r['path'].value for r in rows] == ['curation/curated-test.json']

    def test_split_curation_inputs_fail_before_writing_outputs(self, migration_data):
        (migration_data.root / 'curation').mkdir()
        (migration_data.root / 'curation/entities.json').write_text('{"bindings": []}')
        with pytest.raises(ValueError, match='split'):
            migrate(migration_data.root)
        assert not (migration_data.root / 'graph/knowledge.trig').exists()
        assert not (migration_data.root / 'migration/text').exists()

    def test_framework_import_preserves_existing_reviews_and_reruns(self, migration_data):
        from knot.query import load_store
        from knot.review import decide, inspect_assertion

        migrate(migration_data.root)
        store = load_store(migration_data.root / 'graph')
        target = list(
            store.query(
                'SELECT ?a WHERE { GRAPH <urn:knot:metadata> { ?a a <urn:knot:vocab:Assertion> }}'
            )
        )[0]['a'].value
        decide(migration_data.root, target, 'accept', reviewer='Test', reason='Checked')
        inventory = json.loads((migration_data.root / 'migration/inventory.json').read_text())
        entry = next(e for e in inventory['entries'] if e['status'] == 'verified')
        catalog = {
            'active_framework': 'product',
            'frameworks': [
                {
                    'key': 'product',
                    'title': 'Example framework',
                    'sha256': entry['sha256'],
                    'snapshot': entry['snapshot'],
                    'skills': [
                        {
                            'name': 'Decision-making',
                            'quote': 'I selected Atlas.',
                            'levels': {'Expert': 'I selected Atlas.'},
                            'requirements': {'G7': 'Expert'},
                            'requirements_quote': 'I selected Atlas.',
                        }
                    ],
                }
            ],
        }
        (migration_data.root / 'curation').mkdir()
        migration_data.claim_path.rename(
            migration_data.root / 'curation' / migration_data.claim_path.name
        )
        framework_path = migration_data.root / 'curation/frameworks.json'
        framework_path.write_text(json.dumps(catalog))
        first = migrate(migration_data.root)
        original = (migration_data.root / 'graph/frameworks.trig').read_bytes()
        assert (
            inspect_assertion(load_store(migration_data.root / 'graph', history=True), target)[
                'status'
            ]
            == 'Accepted'
        )
        assert (
            len(
                list(
                    load_store(migration_data.root / 'graph').query(
                        Path('queries/evidence.rq').read_text()
                    )
                )
            )
            == 1
        )
        assert first == migrate(migration_data.root)
        assert original == (migration_data.root / 'graph/frameworks.trig').read_bytes()
        framework_path.unlink()
        with pytest.raises(ValueError, match='catalogue missing'):
            migrate(migration_data.root)
        catalog['frameworks'][0]['skills'][0]['quote'] = 'Invented'
        framework_path.write_text(json.dumps(catalog))
        with pytest.raises(ValueError, match='quotation'):
            migrate(migration_data.root)
        assert original == (migration_data.root / 'graph/frameworks.trig').read_bytes()

    def test_reviewed_graph_changes_not_overwritten(self, migration_data):
        migrate(migration_data.root)
        graph = migration_data.root / 'graph/knowledge.trig'
        graph.write_text(graph.read_text() + '\n# user edit\n')
        with pytest.raises(ValueError, match='reconcile'):
            migrate(migration_data.root)

    def test_changed_snapshot_rejected(self, migration_data):
        ledger = json.loads((migration_data.root / 'migration/inventory.json').read_text())
        (migration_data.root / ledger['entries'][0]['snapshot']).write_text('tampered')
        with pytest.raises(ValueError, match='Snapshot hash'):
            migrate(migration_data.root)

    def test_changed_archive_requires_new_inventory(self, migration_data):
        (migration_data.root / 'sources/test.zip').write_bytes(b'changed')
        with pytest.raises(ValueError, match='Archive changed'):
            migrate(migration_data.root)

    def test_retired_archive_rebuild_preserves_graph_and_reviews(self, migration_data):
        from knot.query import load_store
        from knot.review import decide, inspect_assertion

        first = migrate(migration_data.root)
        graph = migration_data.root / 'graph/knowledge.trig'
        original = graph.read_bytes()
        target = next(
            assertion
            for passage in first['revisions'][migration_data.claim['source_sha256']]['passages']
            for assertion in passage['assertions']
        )
        decide(migration_data.root, target, 'accept', reviewer='Test', reason='Checked')
        ledger = migration_data.root / 'migration/inventory.json'
        inventory = json.loads(ledger.read_text())
        inventory['archives'][0]['retired'] = True
        ledger.write_text(json.dumps(inventory))
        (migration_data.root / 'sources/test.zip').unlink()
        build_inventory(migration_data.root)
        assert first == migrate(migration_data.root)
        assert graph.read_bytes() == original
        assert (
            inspect_assertion(load_store(migration_data.root / 'graph'), target)['status']
            == 'Accepted'
        )
        (migration_data.root / inventory['entries'][0]['snapshot']).unlink()
        with pytest.raises(ValueError, match='Snapshot'):
            migrate(migration_data.root)
        assert graph.read_bytes() == original

    def test_missing_unretired_archive_blocks_rebuild(self, migration_data):
        (migration_data.root / 'sources/test.zip').unlink()
        with pytest.raises(ValueError, match='Archive missing'):
            migrate(migration_data.root)
        assert not (migration_data.root / 'graph/knowledge.trig').exists()

    def test_same_name_does_not_merge_across_sources_without_binding(self, migration_data):
        other = '* Elsewhere\nI selected Atlas.\n'
        with ZipFile(migration_data.root / 'sources/other.zip', 'w') as archive:
            archive.writestr('other.org', other)
        build_inventory(migration_data.root)
        second = {**migration_data.claim, 'source_sha256': digest(other.encode())}
        migration_data.claim_path.write_text(json.dumps([migration_data.claim, second]))
        migrate(migration_data.root)
        store = Store()
        store.load(path=migration_data.root / 'graph/knowledge.trig', format=RdfFormat.TRIG)
        query = 'SELECT ?s WHERE { GRAPH <urn:knot:metadata> { ?s <http://www.w3.org/2000/01/rdf-schema#label> "Atlas" }}'
        assert len(list(store.query(query))) == 2

    def test_unreviewed_identity_proposal_cannot_create_shared_endpoint(self, migration_data):
        other = '* Elsewhere\nI selected Atlas.\n'
        with ZipFile(migration_data.root / 'sources/other.zip', 'w') as archive:
            archive.writestr('other.org', other)
        build_inventory(migration_data.root)
        second = {**migration_data.claim, 'source_sha256': digest(other.encode())}
        migration_data.claim_path.write_text(json.dumps([migration_data.claim, second]))
        bindings = [
            {
                'source_sha256': c['source_sha256'],
                'label': 'Atlas',
                'entity_id': 'urn:proposed:atlas',
                'rationale': 'Possible identity',
                'status': 'unreviewed',
            }
            for c in (migration_data.claim, second)
        ]
        path = migration_data.root / 'migration/entities.json'
        path.write_text(json.dumps({'bindings': bindings}))
        migrate(migration_data.root)
        from knot.query import load_store
        from knot.review import decide

        store = load_store(migration_data.root / 'graph')
        targets = [
            row['a'].value
            for row in store.query(
                'SELECT ?a WHERE { GRAPH <urn:knot:metadata> { ?a a <urn:knot:vocab:Assertion> }}'
            )
        ]
        for target in targets:
            decide(
                migration_data.root,
                target,
                'accept',
                reviewer='Test',
                reason='Correct claim, identity unreviewed',
            )
        store = load_store(migration_data.root / 'graph')
        endpoints = list(
            store.query(
                'SELECT DISTINCT ?o WHERE { GRAPH ?a { ?s <urn:knot:vocab:selected> ?o } GRAPH <urn:knot:metadata> { ?a <urn:knot:vocab:reviewStatus> <urn:knot:vocab:Accepted> }}'
            )
        )
        assert len(endpoints) == 2

        # Identity confirmation changes traversal, not the reviewed source assertions.
        original_events = {
            p.name: p.read_bytes() for p in (migration_data.root / 'reviews/events').glob('*.trig')
        }
        for binding in bindings:
            binding['status'] = 'accepted'
        path.write_text(json.dumps({'bindings': bindings}))
        migrate(migration_data.root)
        store = load_store(migration_data.root / 'graph')
        endpoints = list(
            store.query('SELECT DISTINCT ?o WHERE { GRAPH ?a { ?s <urn:knot:vocab:selected> ?o }}')
        )
        assert [row['o'].value for row in endpoints] == ['urn:proposed:atlas']
        historical = load_store(migration_data.root / 'graph', history=True)
        assert (
            len(
                list(
                    historical.query(
                        'SELECT DISTINCT ?o WHERE { GRAPH ?a { ?s <urn:knot:vocab:selected> ?o }}'
                    )
                )
            )
            == 2
        )
        assert original_events == {
            p.name: p.read_bytes() for p in (migration_data.root / 'reviews/events').glob('*.trig')
        }
        for binding in bindings:
            binding['status'] = 'unreviewed'
        path.write_text(json.dumps({'bindings': bindings}))
        migrate(migration_data.root)
        assert (
            len(
                list(
                    load_store(migration_data.root / 'graph').query(
                        'SELECT DISTINCT ?o WHERE { GRAPH ?a { ?s <urn:knot:vocab:selected> ?o }}'
                    )
                )
            )
            == 2
        )
        decide(
            migration_data.root,
            targets[0],
            'reject',
            reviewer='Test',
            reason='Later review still works',
        )
        assert (
            len(
                list(
                    load_store(migration_data.root / 'graph').query(
                        'SELECT ?s WHERE { GRAPH ?a { ?s <urn:knot:vocab:selected> ?o }}'
                    )
                )
            )
            == 1
        )

    def test_conflicting_bindings_leave_the_last_successful_conversion_intact(self, migration_data):
        root = migration_data.root
        migrate(root)
        graph, ledger = root / 'graph/knowledge.trig', root / 'migration/conversion.json'
        previous = graph.read_bytes(), ledger.read_bytes()
        binding = {
            'source_sha256': migration_data.claim['source_sha256'],
            'label': 'Atlas',
            'status': 'accepted',
            'rationale': 'Synthetic identity check.',
        }
        bindings = [{**binding, 'entity_id': f'urn:project:{name}'} for name in ('north', 'south')]
        (root / 'migration/entities.json').write_text(json.dumps({'bindings': bindings}))

        with pytest.raises(ValueError, match='Conflicting entity binding'):
            migrate(root)
        assert (graph.read_bytes(), ledger.read_bytes()) == previous

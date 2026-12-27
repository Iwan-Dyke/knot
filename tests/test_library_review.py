"""Owner review should preserve the claims, identities and exact sources behind a decision."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from pyoxigraph import NamedNode
from support.migrate import Migration
from support.review_provenance import ASSERTION

from knot.graph.knowledge import rebuild
from knot.graph.query import identity_bindings, load_store
from knot.graph.rdf import VOCAB, write_bytes
from knot.ingestion.migrate import migrate
from knot.interfaces.library_review import ReviewConflict, review
from knot.presentation.library_snapshot import Snapshot, build_snapshot, input_signature
from knot.reviewing.publication import recover_identity
from knot.reviewing.state import fingerprint
from knot.writing.notes import create_note, read_note

pytestmark = pytest.mark.integration


def snapshot(root: Path) -> Snapshot:
    model = build_snapshot(root, render_html=False)
    model['manifest']['fingerprint'] = input_signature(root)
    return model


def request(
    model: Snapshot, kind: str = 'claim', action: str = 'accept', **fields: Any
) -> dict[str, Any]:
    return {
        'kind': kind,
        'action': action,
        'target': next(iter(model['claims'] if kind == 'claim' else model['identity_proposals'])),
        'reviewer': 'Example reviewer',
        'reason': 'Checked against the source.',
        'expected': model['manifest']['fingerprint'],
        **fields,
    }


@pytest.fixture
def imported(migration_data: Migration) -> Path:
    root = migration_data.root
    folder = root / 'curation'
    folder.mkdir()
    migration_data.claim_path.rename(folder / 'curated-test.json')
    binding = {
        'source_sha256': migration_data.claim['source_sha256'],
        'label': 'Atlas',
        'entity_id': 'urn:example:atlas',
        'rationale': 'Possible match in the same project.',
    }
    (folder / 'entities.json').write_text(json.dumps({'bindings': [binding], 'version': 1}))
    migrate(root)
    return root


class TestRelationshipReview:
    def test_evidence_outside_the_fingerprint_requires_a_full_refresh(self, review_data):
        root = review_data.root
        review_data.write_source()
        (root / 'sources/original.md').rename(root / 'original.md')
        graph = root / 'graph/additions.trig'
        graph.write_text(graph.read_text().replace('sources/original.md', 'original.md'))
        before = snapshot(root)
        assert not before['manifest']['fingerprint_covers_sources']
        saved = review(root, before, request(before))
        assert 'approval' not in saved
        assert snapshot(root)['claims'][ASSERTION]['status'] == 'Accepted'

    @pytest.mark.parametrize('change', ['edit', 'rewrite', 'unreadable'])
    def test_concurrent_changes_after_commit_keep_receipt_and_require_refresh(
        self, review_data, monkeypatch, change
    ):
        root = review_data.root
        review_data.write_source()
        before = snapshot(root)

        def write_and_change(path: Path, content: bytes) -> None:
            write_bytes(path, content)
            if change == 'edit':
                create_note(root, 'Saved outside this viewer.')
            elif change == 'rewrite':
                path.write_bytes(content + b'\n')
            else:
                (root / 'sources/unsafe').symlink_to(root)

        monkeypatch.setattr('knot.reviewing.writer.write_bytes', write_and_change)
        receipt = review(root, before, request(before))
        assert receipt['action'] == 'accept'
        assert 'approval' not in receipt
        assert len(list((root / 'reviews/events').glob('*.trig'))) == 1

    def test_approval_history_keeps_the_source_mention_after_identity_resolution(self, imported):
        before = snapshot(imported)
        match = review(imported, before, request(before, 'identity'))
        assert 'approval' not in match
        projected = snapshot(imported)
        decision = request(projected)
        target = decision['target']
        assert 'original_id' in projected['claims'][target]['object']
        approval = review(imported, projected, decision)['approval']
        fresh = snapshot(imported)
        assert approval['historical'] == fresh['historical_claims'][target]
        assert approval['event'] == fresh['reviews'][-1]
        assert approval['manifest']['fingerprint'] == fresh['manifest']['fingerprint']

    def test_claim_can_change_both_ends_then_be_reviewed_separately(self, review_data):
        root = review_data.root
        review_data.write_source(native=True)
        note = create_note(root, 'A separate reading note.', title='Reading')
        before = snapshot(root)
        claim = before['claims'][ASSERTION]
        change = {
            'subject': note['note'],
            'predicate': VOCAB + 'relatedTo',
            'object': claim['subject']['id'],
            'rationale': 'Reading lists the author.',
        }
        receipt = review(root, before, request(before, action='correct', change=change))
        after = snapshot(root)
        revised = after['claims'][receipt['replacement_id']]
        assert revised['subject']['label'] == 'Reading'
        assert revised['object']['id'] == claim['subject']['id']
        assert revised['predicate'] == change['predicate']
        assert revised['rationale'] == change['rationale']
        assert revised['evidence'] == claim['evidence']
        assert (revised['status'], revised['origin']) == ('Unreviewed', 'Inferred')
        assert after['historical_claims'][ASSERTION]['object'] == 'urn:project:example'
        assert ASSERTION not in after['claims']
        with pytest.raises(ReviewConflict):
            review(root, before, request(before))
        approval = review(root, after, request(after))['approval']
        accepted = snapshot(root)
        assert accepted['claims'][revised['id']]['status'] == 'Accepted'
        assert approval['historical'] == accepted['historical_claims'][revised['id']]
        assert approval['event'] == accepted['reviews'][-1]
        assert accepted['reviews'][-1]['previous'] == receipt['id']
        with pytest.raises(ValueError, match='pending'):
            review(root, accepted, request(accepted, action='reject'))

    @pytest.mark.parametrize(
        ('fields', 'message'),
        [
            ({'action': 'merge'}, 'Unknown review'),
            ({'kind': 'record'}, 'Unknown review'),
            ({'target': 'urn:example:missing'}, 'pending relationship'),
            ({'action': 'correct'}, 'missing review fields'),
            ({'reason': '  '}, 'reviewer and reason'),
            ({'reviewer': False}, 'reviewer and reason'),
            ({'expected': 42}, 'reviewer and reason'),
            ({'accept_replacement': True}, 'Unexpected'),
            ({'change': {'object': 'urn:project:example'}}, 'Unexpected'),
            (
                {'action': 'correct', 'change': {'object': 'urn:project:example'}},
                'at least one field',
            ),
            (
                {'action': 'correct', 'change': {'object': 'urn:example:injected'}},
                'existing record',
            ),
            ({'action': 'correct', 'change': {'value': 'plain text'}}, 'Only the records'),
            ({'action': 'correct', 'change': {'object_label': 'Changed'}}, 'Only the records'),
            (
                {'action': 'correct', 'change': {'predicate': VOCAB + 'reviewStatus'}},
                'Unsupported assertion predicate',
            ),
            ({'action': 'correct', 'change': {'additional_sources': []}}, 'nonempty text'),
        ],
    )
    def test_untrusted_fields_never_write_a_decision(self, review_data, fields, message):
        review_data.write_source()
        model = snapshot(review_data.root)
        with pytest.raises(ValueError, match=message):
            review(review_data.root, model, {**request(model), **fields})
        assert input_signature(review_data.root) == model['manifest']['fingerprint']

    def test_rechecks_inputs_inside_the_decision_lock(self, review_data, monkeypatch):
        root = review_data.root
        review_data.write_source()
        model = snapshot(root)
        versions = iter([model['manifest']['fingerprint'], 'changed'])
        monkeypatch.setattr(
            'knot.interfaces.library_review.input_signature', lambda _: next(versions)
        )
        with pytest.raises(ReviewConflict):
            review(root, model, request(model))
        assert not snapshot(root)['reviews']

    @pytest.mark.parametrize(
        ('suffix', 'value'),
        [('@fr', 'prévu'), ('^^<http://www.w3.org/2001/XMLSchema#integer>', '13')],
    )
    def test_literal_correction_preserves_language_or_datatype(self, review_data, suffix, value):
        root = review_data.root
        review_data.write_source()
        path = root / 'graph/additions.trig'
        path.write_text(path.read_text().replace('<urn:project:example>', '"12"' + suffix))
        model = snapshot(root)
        original = model['claims'][ASSERTION]['object']
        if original['datatype'].endswith('#integer'):
            with pytest.raises(ValueError, match='lexical'):
                review(root, model, request(model, action='correct', change={'value': 'invalid'}))
        receipt = review(root, model, request(model, action='correct', change={'value': value}))
        after = snapshot(root)
        key = receipt['replacement_id']
        obj = after['claims'][key]['object']
        assert obj['value'] == value
        assert (obj['language'], obj['datatype']) == (original['language'], original['datatype'])
        approval = review(root, after, request(after))['approval']
        assert approval['historical'] == snapshot(root)['historical_claims'][key]


class TestIdentityReview:
    def test_identity_approval_projects_without_changing_claims_or_native_associations(
        self, imported
    ):
        model = snapshot(imported)
        proposal = next(iter(model['identity_proposals'].values()))
        note = create_note(imported, 'Trial notes.', entities=[proposal['source']])
        before = snapshot(imported)
        target = proposal['claims'][0]
        original = fingerprint(load_store(imported / 'graph', history=True), target)
        receipt = review(imported, before, request(before, 'identity'))
        after = snapshot(imported)
        assert not after['identity_proposals']
        assert not after['reviews']
        assert after['identity_reviews'][0]['id'] == receipt['id']
        assert after['claims'][target]['status'] == 'Unreviewed'
        assert after['claims'][target]['object']['id'] == proposal['entity']
        assert after['claims'][target]['object']['original_id'] == proposal['source']
        assert fingerprint(load_store(imported / 'graph', history=True), target) == original
        assert read_note(imported, note['note'])['entities'] == [proposal['source']]
        event = json.loads(next((imported / 'reviews/identities').glob('*.json')).read_bytes())
        assert event['evidence'] == before['claims'][target]['evidence']
        assert event['source'] == proposal['source']
        assert event['before']['rationale'] == proposal['rationale']
        assert event['after']['reviewer'] == event['reviewer'] == 'Example reviewer'
        assert json.loads((imported / 'curation/entities.json').read_bytes())['version'] == 1
        migrate(imported)
        assert input_signature(imported) == after['manifest']['fingerprint']
        # Correcting another field must not silently make the canonical IRI permanent.
        change = {'predicate': VOCAB + 'relatedTo'}
        result = review(imported, after, request(after, action='correct', change=change))
        new_id = result['replacement_id']
        raw = load_store(imported / 'graph', history=True)
        assert (
            next(raw.quads_for_pattern(None, None, None, NamedNode(new_id))).object.value
            == proposal['source']
        )
        assert snapshot(imported)['claims'][new_id]['object']['id'] == proposal['entity']

    def test_identity_retarget_requires_another_review_and_does_not_imply_approval(self, imported):
        before = snapshot(imported)
        current = next(iter(before['identity_proposals'].values()))
        claim = next(iter(before['claims'].values()))
        for key in ('urn:example:unknown', current['source'], current['entity']):
            with pytest.raises(ValueError, match='entity|identity'):
                review(
                    imported, before, request(before, 'identity', 'correct', change={'entity': key})
                )
        destination = claim['subject']['id']
        receipt = review(
            imported, before, request(before, 'identity', 'correct', change={'entity': destination})
        )
        revised = snapshot(imported)
        assert revised['identity_proposals'][receipt['proposal']]['entity'] == destination
        assert revised['claims'] == before['claims']
        assert not identity_bindings(load_store(imported / 'graph'))
        review(imported, revised, request(revised, 'identity', 'reject'))
        after = snapshot(imported)
        assert not after['identity_proposals']
        assert not identity_bindings(load_store(imported / 'graph'))
        assert after['claims'] == before['claims']
        assert [r['action'] for r in after['identity_reviews']] == ['correct', 'reject']

    def test_organised_dataset_reclassifies_projected_endpoints_and_respects_local_edits(
        self, imported
    ):
        folder = imported / 'organisation'
        folder.mkdir()
        catalogue = folder / 'catalogue.json'
        catalogue.write_text(json.dumps({'themes': []}))
        rebuild(imported)
        previous = catalogue.read_bytes()
        initial = snapshot(imported)
        review(imported, initial, request(initial, 'identity'))
        matched = snapshot(imported)
        assert next(iter(matched['claims'].values()))['classification']['status'] == 'Unreviewed'
        protected = imported / 'graph/organisation.trig'
        changed = protected.read_bytes() + b'# Operator edit\n'
        protected.write_bytes(changed)
        current = snapshot(imported)
        receipt = review(imported, current, request(current, action='reject'))
        assert receipt['organisation'] == 'stale'
        assert not snapshot(imported)['claims']
        assert protected.read_bytes() == changed
        assert catalogue.read_bytes() == previous

    def test_relationship_rejection_leaves_identity_and_citation_reviewable(self, imported):
        before = snapshot(imported)
        review(imported, before, request(before, action='reject'))
        after = snapshot(imported)
        assert not after['claims']
        assert after['identity_proposals'] == before['identity_proposals']
        review(imported, after, request(after, 'identity', 'reject'))
        assert not snapshot(imported)['identity_proposals']


class TestIdentityIntegrity:
    @pytest.fixture
    def identity_fork(self, imported, tmp_path_factory):
        from knot.writing.datasets import clone

        def git(*args):
            subprocess.run(
                [
                    'git',
                    '-C',
                    str(imported),
                    '-c',
                    'user.name=Synthetic',
                    '-c',
                    'user.email=test@example.invalid',
                    *args,
                ],
                check=True,
                capture_output=True,
                timeout=15,
            )

        git('init', '-b', 'main')
        git('add', '.')
        git('commit', '-m', 'Pending identity')
        peer = clone(str(imported), tmp_path_factory.mktemp('reader') / 'dataset')
        return peer, git

    @pytest.mark.parametrize('tamper', [False, True])
    def test_identity_fast_forward_matches_the_reviewed_catalogue(
        self, imported, identity_fork, tamper
    ):
        from knot.writing.sync import refresh

        peer, git = identity_fork
        model = snapshot(imported)
        receipt = review(imported, model, request(model, 'identity'))
        if tamper:
            graph = imported / 'graph/knowledge.trig'
            graph.write_bytes(
                graph.read_bytes().replace(b'urn:example:atlas', b'urn:example:other')
            )
        git('add', '.')
        git('commit', '-m', 'Identity decision')
        if tamper:
            with pytest.raises(ValueError, match='identity catalogue'):
                refresh(peer)
            assert not snapshot(peer)['identity_reviews']
        else:
            refresh(peer)
            assert snapshot(peer)['identity_reviews'][0]['id'] == receipt['id']
            assert input_signature(peer) == input_signature(imported)

    @pytest.mark.parametrize('missing', ['reviewer', 'time', None])
    def test_new_identity_decision_needs_attribution(self, imported, identity_fork, missing):
        from knot.writing.sync import refresh

        peer, git = identity_fork
        model = snapshot(imported)
        review(imported, model, request(model))
        git('add', '.')
        git('commit', '-m', 'Review the original claim')
        refresh(peer)
        original = input_signature(peer)
        path = imported / 'curation/entities.json'
        catalogue = json.loads(path.read_bytes())
        binding = catalogue['bindings'][0]
        binding.update(status='accepted', reviewer='Synthetic', time='2026-01-01T10:00:00Z')
        if missing:
            del binding[missing]
        path.write_text(json.dumps(catalogue))
        migrate(imported)
        git('add', '.')
        git('commit', '-m', 'Reproduce the manual binding in the graph')
        if missing:
            with pytest.raises(ValueError, match='identity decision'):
                refresh(peer)
            assert input_signature(peer) == original
            assert not identity_bindings(load_store(peer / 'graph', history=True))
        else:
            refresh(peer)
            assert identity_bindings(load_store(peer / 'graph', history=True))
        assert next(iter(snapshot(peer)['claims'].values()))['status'] == 'Accepted'

    @pytest.mark.parametrize('retain_rejected', [False, True])
    def test_rejected_identity_decision_cannot_authorise_new_acceptance(
        self, imported, retain_rejected
    ):
        from knot.ingestion.identity import verify_identity_changes

        path = imported / 'curation/entities.json'
        data = json.loads(path.read_bytes())
        binding = data['bindings'][0]
        binding.update(status='rejected', reviewer='Synthetic', time='2026-01-01T10:00:00Z')
        path.write_text(json.dumps(data))
        migrate(imported)
        original = load_store(imported / 'graph', history=True)
        accepted = {**binding, 'status': 'accepted'}
        if retain_rejected:
            data['bindings'].append(accepted)
        else:
            data['bindings'][0] = accepted
        path.write_text(json.dumps(data))
        migrate(imported)
        incoming = load_store(imported / 'graph', history=True)
        with pytest.raises(ValueError, match='reviewed binding|rejected identity'):
            verify_identity_changes(imported, original, incoming)

    def test_historical_binding_without_attribution_survives_new_proposals(self, imported):
        from knot.ingestion.identity import verify_identity_changes

        path = imported / 'curation/entities.json'
        catalogue = json.loads(path.read_bytes())
        binding = catalogue['bindings'][0]
        binding['status'] = 'accepted'
        path.write_text(json.dumps(catalogue))
        migrate(imported)
        original = load_store(imported / 'graph', history=True)
        catalogue['bindings'].append({**binding, 'label': 'Another', 'status': 'unreviewed'})
        path.write_text(json.dumps(catalogue))
        migrate(imported)
        verify_identity_changes(imported, original, load_store(imported / 'graph', history=True))

    def test_duplicate_conversion_ledger_cannot_supply_evidence_or_identity(self, imported):
        from knot.ingestion.identity import binding_outputs, catalogue

        ledger = imported / 'migration/conversion.json'
        raw = b'{"outputs":{},' + ledger.read_bytes()[1:]
        ledger.write_bytes(raw)
        with pytest.raises(ValueError, match='Duplicate'):
            snapshot(imported)
        path, data = catalogue(imported)
        with pytest.raises(ValueError, match='Duplicate'):
            binding_outputs(imported, path, data, data['bindings'])
        assert ledger.read_bytes() == raw

    def test_remote_catalogue_edit_or_unreproducible_migration_stops_review(self, imported):
        before = snapshot(imported)
        path = imported / 'curation/entities.json'
        data = json.loads(path.read_bytes())
        data['bindings'].append({**data['bindings'][0], 'label': 'Another'})
        path.write_text(json.dumps(data))
        with pytest.raises(ReviewConflict):
            review(imported, before, request(before, 'identity'))
        refreshed = snapshot(imported)
        with pytest.raises(ValueError, match='disagree'):
            review(imported, refreshed, request(refreshed, 'identity'))
        assert input_signature(imported) == refreshed['manifest']['fingerprint']

    def test_identity_write_failure_rolls_back_each_owned_file(self, imported, monkeypatch):
        before = snapshot(imported)

        from knot.reviewing import publication

        write = publication._write

        def fail_event(root: Path, path: Path, data: bytes, *, create: bool = False) -> None:
            if path.parent.name == 'identities':
                raise OSError('Test disk error')
            write(root, path, data, create=create)

        monkeypatch.setattr(publication, '_write', fail_event)
        with pytest.raises(OSError, match='disk error'):
            review(imported, before, request(before, 'identity'))
        assert input_signature(imported) == before['manifest']['fingerprint']

    @pytest.mark.parametrize(
        ('file', 'content', 'error'),
        [
            ('migration/conversion.json', '{}', 'conversion ledger'),
            ('migration/REPORT.md', 'Other changes', 'generated import'),
            ('curation/entities.json', '{"bindings": [null]}', 'Invalid binding'),
        ],
    )
    def test_incomplete_import_never_overwrites_the_catalogue(self, imported, file, content, error):
        (imported / file).write_text(content)
        model = snapshot(imported)
        with pytest.raises(ValueError, match=error):
            review(imported, model, request(model, 'identity'))
        assert input_signature(imported) == model['manifest']['fingerprint']

    def test_reviewer_cannot_accept_conflicting_matches_but_can_decline_the_other(self, imported):
        path = imported / 'curation/entities.json'
        data = json.loads(path.read_bytes())
        data['bindings'].append({**data['bindings'][0], 'entity_id': 'urn:example:alternate'})
        path.write_text(json.dumps(data))
        migrate(imported)
        before = snapshot(imported)
        first = next(
            item
            for item in before['identity_proposals'].values()
            if item['entity'] == 'urn:example:atlas'
        )
        review(imported, before, request(before, 'identity', target=first['id']))
        after = snapshot(imported)
        with pytest.raises(ValueError, match='conflicts'):
            review(imported, after, request(after, 'identity'))
        review(imported, after, request(after, 'identity', 'reject'))
        migrate(imported)
        assert not snapshot(imported)['identity_proposals']
        assert identity_bindings(load_store(imported / 'graph')) == {
            NamedNode(first['source']): NamedNode(first['entity'])
        }

    @pytest.mark.parametrize('changed', ['reason', 'quote'])
    def test_changed_identity_review_does_not_display_false_evidence(self, imported, changed):
        before = snapshot(imported)
        review(imported, before, request(before, 'identity', 'reject'))
        path = next((imported / 'reviews/identities').glob('viewer-*.json'))
        record = json.loads(path.read_bytes())
        if changed == 'reason':
            record['reason'] = 'A different justification.'
        else:
            record['evidence'][0]['quote'] = 'A different quotation.'
        path.write_text(json.dumps(record))
        with pytest.raises(ValueError, match='Identity review no longer matches'):
            snapshot(imported)


def interrupt(root: Path, boundary: str, *, rollback: bool = False) -> None:
    result = subprocess.run(
        [
            sys.executable,
            '-m',
            'support.identity_crash',
            str(root),
            boundary,
            *(['rollback'] if rollback else []),
        ],
        capture_output=True,
        text=True,
        timeout=15,
        env={
            **os.environ,
            'PYTHONPATH': os.pathsep.join(
                [str(Path(__file__).parent), str(Path(__file__).parents[1] / 'src')]
            ),
        },
    )
    assert result.returncode == 73, result.stderr


class TestRecoverIdentity:
    def test_transient_identity_history_cannot_escape_the_snapshot(self, imported, monkeypatch):
        from knot.ingestion.migrate import proposal_id
        from knot.interfaces import text_client
        from knot.presentation import library_snapshot

        model = snapshot(imported)
        review(imported, model, request(model, 'identity'))
        path = next((imported / 'reviews/identities').glob('viewer-*.json'))
        original = path.read_bytes()
        read_history = library_snapshot.identity_history

        def temporary(root, reader):
            record = json.loads(original)
            record['reviewer'] = record['after']['reviewer'] = 'Temporary reviewer'
            record['proposal'] = proposal_id(record['after'])
            path.write_text(json.dumps(record))
            try:
                return read_history(root, reader)
            finally:
                path.write_bytes(original)

        monkeypatch.setattr(library_snapshot, 'identity_history', temporary)
        with pytest.raises(text_client.Changed):
            text_client.snapshot(imported)
        assert path.read_bytes() == original

    def test_recovery_does_not_discard_staging_in_an_unrecognised_folder(self, tmp_path):
        stage = tmp_path / '.local-runtime/identity.part'
        stage.parent.mkdir()
        stage.write_bytes(b'Other data')
        with pytest.raises(ValueError, match='Missing identity import'):
            recover_identity(tmp_path)
        assert stage.read_bytes() == b'Other data'

    @pytest.mark.parametrize(
        'boundary',
        [
            'identity.json',
            'entities.json',
            'knowledge.trig',
            'conversion.json',
            'REPORT.md',
            'event',
            'cleanup',
        ],
    )
    def test_process_death_on_each_publication_boundary(self, imported, boundary):
        baseline = input_signature(imported)
        interrupt(imported, boundary)
        if boundary != 'cleanup':
            with pytest.raises(ValueError, match='recover-identities'):
                load_store(imported / 'graph')
            with pytest.raises(ValueError, match='recover-identities'):
                snapshot(imported)
            assert (imported / '.local-runtime/identity.json').is_file()
        state = recover_identity(imported)
        assert recover_identity(imported) == 'clean'
        assert not list((imported / '.local-runtime').iterdir())
        after = snapshot(imported)
        if boundary in {'event', 'cleanup'}:
            assert state == ('committed' if boundary == 'event' else 'clean')
            assert identity_bindings(load_store(imported / 'graph'))
            assert len(after['identity_reviews']) == 1
            assert after['identity_reviews'][0]['reason'] == 'Confirmed exact source.'
        else:
            assert state == 'rolled-back'
            assert not after.get('identity_reviews')
            assert input_signature(imported) == baseline
            assert not identity_bindings(load_store(imported / 'graph'))
            assert review(imported, after, request(after, 'identity'))['action'] == 'accept'

    @pytest.mark.parametrize(
        'next_write',
        [
            'identity.json',
            'entities.json',
            'knowledge.trig',
            'conversion.json',
            'REPORT.md',
            'event',
        ],
    )
    def test_owner_can_remove_interrupted_private_staging(self, imported, next_write):
        baseline = input_signature(imported)
        interrupt(imported, 'staged:' + next_write)
        with pytest.raises(ValueError, match='recover-identities'):
            load_store(imported / 'graph')
        assert recover_identity(imported) == (
            'clean' if next_write == 'identity.json' else 'rolled-back'
        )
        assert input_signature(imported) == baseline
        assert not list((imported / '.local-runtime').iterdir())
        assert snapshot(imported)['identity_reviews'] == []

    @pytest.mark.parametrize(
        'file', ['REPORT.md', 'conversion.json', 'knowledge.trig', 'entities.json']
    )
    def test_interrupted_rollback_is_itself_recoverable(self, imported, file):
        baseline = input_signature(imported)
        interrupt(imported, 'REPORT.md')
        interrupt(imported, file, rollback=True)
        assert recover_identity(imported) == 'rolled-back'
        assert input_signature(imported) == baseline

    def test_unexpected_contents_stop_recovery_before_any_rollback(self, imported):
        interrupt(imported, 'REPORT.md')
        graph = imported / 'graph/knowledge.trig'
        graph.write_bytes(graph.read_bytes() + b'# External edit\n')
        paths = list(imported.rglob('*'))
        before = {p: p.read_bytes() for p in paths if p.is_file()}
        with pytest.raises(ValueError, match='changed'):
            recover_identity(imported)
        assert all(p.read_bytes() == data for p, data in before.items())

    def test_duplicate_journal_fields_cannot_determine_recovery(self, imported):
        from knot.shared.storage import digest

        interrupt(imported, 'event')
        journal = imported / '.local-runtime/identity.json'
        data = journal.read_bytes().split(b'\n', 1)[1]
        ambiguous = b'{"version":0,' + data[1:]
        raw = digest(ambiguous).encode() + b'\n' + ambiguous
        journal.write_bytes(raw)
        with pytest.raises(ValueError, match='Invalid identity recovery journal'):
            recover_identity(imported)
        assert journal.read_bytes() == raw

    def test_damaged_journal_or_event_is_never_replayed(self, imported):
        interrupt(imported, 'event')
        journal = imported / '.local-runtime/identity.json'
        original = journal.read_bytes()
        journal.write_bytes(original[:-1])
        with pytest.raises(ValueError, match='Invalid identity recovery journal'):
            recover_identity(imported)
        journal.write_bytes(original)
        record = next((imported / 'reviews/identities').glob('viewer-*.json'))
        record.write_bytes(record.read_bytes() + b' ')
        with pytest.raises(ValueError, match='event changed'):
            recover_identity(imported)
        assert journal.is_file()

    def test_owner_recovers_an_explicit_path_without_selecting_it(self, imported, capsys):
        from knot.interfaces.dataset_cli import main
        from knot.shared.datasets import read_config

        before = read_config()
        interrupt(imported, 'entities.json')
        main(['recover-identities', str(imported)])
        assert json.loads(capsys.readouterr().out) == {'identity_publication': 'rolled-back'}
        assert read_config() == before
        assert not identity_bindings(load_store(imported / 'graph'))

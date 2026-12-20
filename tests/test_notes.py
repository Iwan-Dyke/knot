from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest

from knot.inventory import digest
from knot.notes import create_note, note_history, read_note, save_note


class TestNote:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path

    def files(self):
        return {
            p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()
        }

    def test_independent_note_preserves_exact_utf8_without_required_metadata(self):
        body = '# Unfinished thought\r\nλ🙂\r\n\r\nMaybe this is wrong.\n'
        note = create_note(self.root, body)
        assert note['body'] == body
        assert note['title'] is None
        assert note['author'] is None
        assert note['format'] == 'markdown'
        assert (self.root / note['body_path']).read_bytes() == body.encode()
        assert note['body_sha256'] == digest(body.encode())
        assert note == read_note(self.root, note['note'])
        assert len(note_history(self.root, note['note'])) == 1
        assert not (self.root / 'graph').exists()
        assert not (self.root / 'reviews').exists()

    def test_empty_org_note_and_invalid_inputs(self, subtests):
        note = create_note(self.root, b'', format='org')
        assert note['body'] == ''
        assert note['format'] == 'org'
        before = self.files()
        for arguments, reason in (
            ({'body': b'\xff'}, 'utf-8'),
            ({'body': 42}, 'note body'),
            ({'format': 'html'}, 'Markdown/Org'),
            ({'title': []}, 'text metadata'),
        ):
            with subtests.test(arguments=arguments), pytest.raises(ValueError, match=reason):
                create_note(self.root, **arguments)
            assert self.files() == before

    def test_distinct_notes_share_body_storage_without_sharing_identity(self):
        first = create_note(self.root, 'Same writing.', author='Author A')
        second = create_note(self.root, 'Same writing.', author='Author B')
        assert first['note'] != second['note']
        assert first['revision'] != second['revision']
        assert first['body_path'] == second['body_path']
        assert read_note(self.root, first['note'])['author'] == 'Author A'

    def test_body_metadata_and_revert_revisions_preserve_history(self):
        with patch('knot.notes._now', return_value='2026-11-04T12:00:00.000000Z'):
            first = create_note(self.root, 'A hypothesis.', title='First', author='Alex')
            second = save_note(
                self.root, first['note'], 'A conclusion.', expected=first['revision']
            )
            third = save_note(
                self.root,
                first['note'],
                'A conclusion.',
                expected=second['revision'],
                title='Renamed',
            )
            fourth = save_note(
                self.root, first['note'], 'A hypothesis.', expected=third['revision'], title=None
            )
        history = note_history(self.root, first['note'])
        assert [r['revision'] for r in history] == [
            r['revision'] for r in (first, second, third, fourth)
        ]
        assert len({r['revision'] for r in history}) == 4
        assert all(r['created_at'] == first['created_at'] for r in history)
        assert second['title'] == 'First'
        assert third['body_path'] == second['body_path']
        assert fourth['body_path'] == first['body_path']
        assert fourth['title'] is None
        assert history[1]['parent'] == first['revision']
        assert read_note(self.root, first['note'], revision=first['revision']) == first

    def test_unchanged_save_is_idempotent_without_changing_time_or_files(self):
        note = create_note(self.root, 'Notes.', title='Title', agent='Editor')
        before = self.files()
        with patch(
            'knot.notes._now', side_effect=AssertionError('Unchanged save needs no timestamp')
        ):
            again = save_note(
                self.root, note['note'], 'Notes.', expected=note['revision'], agent='Editor'
            )
        assert note == again
        assert self.files() == before

    def test_revision_time_and_agent_are_separate_from_note_creation_and_author(self):
        with patch('knot.notes._now', return_value='2026-11-04T12:00:00.000000Z'):
            first = create_note(self.root, 'A hypothesis.', author='Alex', agent='Editor A')
        with patch('knot.notes._now', return_value='2026-11-05T09:00:00.000000Z'):
            second = save_note(
                self.root,
                first['note'],
                'A revised hypothesis.',
                expected=first['revision'],
                agent='Editor B',
                reason='New evidence changes my interpretation.',
            )
        assert second['created_at'] == first['created_at']
        assert second['modified_at'] == '2026-11-05T09:00:00.000000Z'
        assert second['author'] == 'Alex'
        assert second['agent'] == 'Editor B'
        assert first['agent'] == 'Editor A'
        assert first['reason'] is None

    def test_missing_registry_and_existing_corrupt_blob_are_not_reinitialized(self):
        note = create_note(self.root, 'A source.')
        blob = self.root / note['body_path']
        blob.write_bytes(b'Corrupt')
        before = self.files()
        with pytest.raises(ValueError, match='hash'):
            create_note(self.root, 'A source.')
        assert self.files() == before
        (self.root / 'notes/registry.json').unlink()
        before = self.files()
        with pytest.raises(ValueError, match='registry missing'):
            create_note(self.root, 'Another source.')
        assert self.files() == before

    def test_stale_save_fails_before_writing_any_evidence(self):
        first = create_note(self.root, 'First.')
        save_note(self.root, first['note'], 'Second.', expected=first['revision'])
        before = self.files()
        with pytest.raises(ValueError, match='head changed'):
            save_note(self.root, first['note'], 'Stale draft.', expected=first['revision'])
        assert self.files() == before

    def test_concurrent_saves_require_the_current_head(self):
        note = create_note(self.root, 'First.')
        barrier = Barrier(2)

        def update(body):
            barrier.wait(timeout=5)
            try:
                return save_note(self.root, note['note'], body, expected=note['revision'])
            except ValueError as error:
                return str(error)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(update, ['Draft A.', 'Draft B.']))
        assert sum(isinstance(r, dict) for r in results) == 1
        assert any(isinstance(r, str) and 'head changed' in r for r in results)
        assert len(note_history(self.root, note['note'])) == 2

    def test_failed_head_publication_keeps_previous_history_and_retry_is_safe(self):
        note = create_note(self.root, 'Committed.')
        registry = self.root / 'notes/registry.json'
        before = registry.read_bytes()
        with patch('knot.notes.atomic_json', side_effect=OSError('Interrupted publication')):
            with pytest.raises(OSError, match='Interrupted publication'):
                save_note(self.root, note['note'], 'New body.', expected=note['revision'])
        assert registry.read_bytes() == before
        assert read_note(self.root, note['note']) == note
        assert len(note_history(self.root, note['note'])) == 1
        uncommitted = next(
            p
            for p in (self.root / 'notes/revisions').glob('*.json')
            if p.stem != note['revision'].rsplit(':', 1)[1]
        )
        with pytest.raises(ValueError, match='committed history'):
            read_note(
                self.root, note['note'], revision='urn:knot:note-revision:' + uncommitted.stem
            )
        updated = save_note(self.root, note['note'], 'New body.', expected=note['revision'])
        assert updated['parent'] == note['revision']
        assert len(note_history(self.root, note['note'])) == 2

    def test_corrupt_body_and_manifest_fail_without_advancing_the_head(self, subtests, tmp_path):
        for target in ('body', 'manifest'):
            with subtests.test(target=target):
                root = tmp_path / target
                note = create_note(root, 'Verified.')
                registry = (root / 'notes/registry.json').read_bytes()
                path = (
                    root / note['body_path']
                    if target == 'body'
                    else root / 'notes/revisions' / (note['revision'].rsplit(':', 1)[1] + '.json')
                )
                path.write_bytes(b'changed')
                with pytest.raises(ValueError, match='hash'):
                    read_note(root, note['note'])
                with pytest.raises(ValueError, match='evidence hash'):
                    save_note(root, note['note'], 'Next.', expected=note['revision'])
                assert (root / 'notes/registry.json').read_bytes() == registry

    def test_missing_ancestor_and_damaged_registry_fail_explicitly(self):
        note = create_note(self.root, 'First.')
        save_note(self.root, note['note'], 'Second.', expected=note['revision'])
        (self.root / 'notes/revisions' / (note['revision'].rsplit(':', 1)[1] + '.json')).unlink()
        with pytest.raises(ValueError, match='missing'):
            note_history(self.root, note['note'])
        registry = self.root / 'notes/registry.json'
        registry.write_text('{')
        before = self.files()
        with pytest.raises(json.JSONDecodeError):
            create_note(self.root, 'Cannot erase a broken registry.')
        assert self.files() == before

    def test_unsafe_ids_symlinks_and_other_notes_revisions_are_rejected(self, tmp_path_factory):
        first = create_note(self.root, 'First.')
        other = create_note(self.root, 'Other.')
        with pytest.raises(ValueError, match='committed history'):
            read_note(self.root, first['note'], revision=other['revision'])
        for note_id in ('../../outside', 'urn:knot:note:../outside'):
            with pytest.raises(ValueError, match='Invalid note identifier'):
                read_note(self.root, note_id)
        snapshot = self.root / first['body_path']
        external = tmp_path_factory.mktemp('external') / 'body.txt'
        external.write_bytes(snapshot.read_bytes())
        snapshot.unlink()
        snapshot.symlink_to(external)
        with pytest.raises(ValueError, match='Unsafe'):
            read_note(self.root, first['note'])

    def test_existing_graph_reviews_and_source_files_are_untouched(self):
        for path in ('graph/existing.trig', 'reviews/events/existing.trig', 'sources/original.txt'):
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b'Existing knowledge')
        before = self.files()
        note = create_note(self.root, 'Native note.')
        save_note(self.root, note['note'], 'Edited native note.', expected=note['revision'])
        assert all((self.root / p).read_bytes() == content for p, content in before.items())
        assert sorted(p.name for p in (self.root / 'graph').iterdir()) == ['existing.trig']

    def test_unsupported_registry_version_is_not_silently_replaced(self):
        registry = self.root / 'notes/registry.json'
        registry.parent.mkdir()
        registry.write_text(json.dumps({'schema_version': 2, 'notes': {}}))
        before = registry.read_bytes()
        with pytest.raises(ValueError, match='registry'):
            create_note(self.root, 'New.')
        assert registry.read_bytes() == before

    @pytest.mark.parametrize('field', ['title', 'author', 'kind'])
    def test_an_explicit_clear_preserves_other_omitted_metadata(self, field):
        metadata = {'title': 'Options', 'author': 'Recorder', 'kind': 'Thought', 'format': 'org'}
        first = create_note(self.root, '* Plan\r\n', **metadata)
        saved = save_note(
            self.root, first['note'], first['body'], expected=first['revision'], **{field: None}
        )

        assert {key: saved[key] for key in metadata} == {**metadata, field: None}
        assert saved['body_path'] == first['body_path']
        assert saved['parent'] == first['revision']
        assert read_note(self.root, first['note'], revision=first['revision']) == first

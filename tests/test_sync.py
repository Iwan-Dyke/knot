from __future__ import annotations

import subprocess
from unittest.mock import patch

import pytest

from knot.sync import push, refresh


@pytest.mark.integration
class TestSync:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path / 'checkout'
        self.remote = tmp_path / 'remote.git'
        self.root.mkdir()
        self.git('init', '-b', 'main')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.invalid')
        (self.root / 'data').mkdir()
        (self.root / 'data/note.txt').write_text('Original')
        self.git('add', '.')
        self.git('commit', '-m', 'Initial')
        self.git('init', '--bare', str(self.remote))
        self.git('remote', 'add', 'origin', str(self.remote))
        self.git('push', '-u', 'origin', 'main')

    def git(self, *args):
        return subprocess.run(
            ['git', '-C', str(self.root), *args],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def standalone(self):
        (self.root / 'knot.json').write_text('{"schema_version":1}')
        self.git('add', 'knot.json')
        self.git('commit', '-m', 'Dataset marker')
        self.git('push')

    def test_owner_sync_requires_a_standalone_tracked_dataset(self):
        from knot.interfaces import sync_client

        assert sync_client.CONTRACT == 'knot.sync/1'
        self.standalone()
        assert sync_client.preview(self.root) == {'state': 'sync_clean'}
        nested = self.root / 'data'
        (nested / 'knot.json').write_text('{"schema_version":1}')
        assert sync_client.preview(nested) == {'state': 'sync_setup'}
        self.git('branch', '--unset-upstream')
        assert sync_client.pull(self.root) == {'state': 'sync_setup'}
        assert sync_client.preview(self.root) == {'state': 'sync_setup'}

    def test_review_covers_other_changes_pending_commits_and_destination(self, capsys):
        from knot.interfaces import sync_client

        self.standalone()
        before = self.git('rev-parse', 'HEAD')
        self.git('commit', '--allow-empty', '-m', 'Other local commit')
        other = self.root / 'other note.txt'
        other.write_text('Private content')
        review = sync_client.preview(self.root)
        assert review['state'] == 'sync_review'
        assert review['remote'] == 'origin' and review['branch'] == 'main'
        assert 'Other local commit' in review['pending'] and 'other note.txt' in review['changes']
        assert 'Private content' not in str(review) and str(self.root) not in str(review)
        assert self.git('diff', '--cached', '--name-only') == ''
        assert sync_client.pull(self.root) == {'state': 'sync_dirty'}
        other.write_text('Different bytes')
        assert sync_client.push(self.root, review['token']) == {'state': 'sync_changed'}
        review = sync_client.preview(self.root)
        self.git('remote', 'set-url', '--push', 'origin', str(self.remote / 'missing'))
        assert sync_client.push(self.root, review['token']) == {'state': 'sync_changed'}
        assert self.git('diff', '--cached', '--name-only') == ''
        assert self.git('rev-parse', '@{upstream}') == before
        # A failed transfer retains the local commit. Even a pending-only retry
        # requires a new review, and must not duplicate the commit.
        review = sync_client.preview(self.root)
        assert sync_client.push(self.root, review['token']) == {'state': 'sync_failed'}
        tip = self.git('rev-parse', 'HEAD')
        self.git('remote', 'set-url', '--push', 'origin', str(self.remote))
        retry = sync_client.preview(self.root)
        assert retry['pending'] and not retry['changes']
        assert sync_client.push(self.root, '') == {'state': 'sync_changed'}
        assert self.git('rev-parse', '@{upstream}') == before
        assert sync_client.push(self.root, retry['token']) == {'state': 'sync_pushed'}
        assert self.git('rev-parse', '@{upstream}') == self.git('rev-parse', 'HEAD') == tip
        assert sync_client.preview(self.root) == {'state': 'sync_clean'}
        assert capsys.readouterr() == ('', '')

    def test_owner_pull_uses_existing_guarded_refresh(self, capsys):
        from knot.interfaces import sync_client

        self.standalone()
        self.advance_remote()
        assert sync_client.pull(self.root) == {'state': 'sync_pulled'}
        assert (self.root / 'data/remote-note.txt').is_file()
        assert capsys.readouterr() == ('', '')

    def test_owner_preview_names_each_changed_head_once_without_body_text(self):
        from knot.interfaces import sync_client
        from knot.writing.notes import create_note, save_note

        self.standalone()
        item = create_note(self.root, 'Private passage', title='First note')
        save_note(self.root, item['note'], 'Private revision', expected=item['revision'])
        create_note(self.root, 'Private task', title='Another note')
        preview = sync_client.preview(self.root)
        assert preview['notes'] == ['Another note', 'First note']
        assert 'Private' not in str(preview)
        assert sync_client.push(self.root, preview['token']) == {'state': 'sync_pushed'}
        assert sync_client.preview(self.root) == {'state': 'sync_clean'}

    def test_owner_push_cannot_publish_unlisted_tags_or_multiple_targets(self):
        from knot.interfaces import sync_client

        self.standalone()
        self.git('config', 'push.followTags', 'true')
        self.git('commit', '--allow-empty', '-m', 'Ordinary local commit')
        self.git('tag', '-a', 'unreviewed', '-m', 'Private annotation')
        self.git('remote', 'set-url', '--add', '--push', 'origin', str(self.remote))
        self.git('remote', 'set-url', '--add', '--push', 'origin', str(self.remote / 'another'))
        assert sync_client.preview(self.root) == {'state': 'sync_setup'}
        self.git('config', '--unset-all', 'remote.origin.pushurl')
        review = sync_client.preview(self.root)
        assert sync_client.push(self.root, review['token']) == {'state': 'sync_pushed'}
        assert self.git('ls-remote', '--tags', 'origin') == ''

    def test_commit_and_push_with_literal_message(self):
        (self.root / 'data/note.txt').write_text('Updated')
        message = 'Notes with $(touch unwanted) and `literal` text'
        with patch('knot.writing.console.ask', return_value=message):
            push(self.root / 'data')
        assert self.git('log', '-1', '--format=%s') == message
        assert self.git('rev-parse', 'HEAD') == self.git('rev-parse', '@{upstream}')
        assert self.git('status', '--porcelain') == ''
        assert not (self.root / 'unwanted').exists()

    def test_blank_message_cancels_before_staging(self):
        (self.root / 'data/note.txt').write_text('Updated')
        before = self.git('status', '--porcelain')
        with patch('knot.writing.console.ask', return_value=''):
            push(self.root / 'data')
        assert self.git('status', '--porcelain') == before

    def test_only_knowledge_is_committed_including_already_staged_notes(self):
        (self.root / 'app.py').write_text('Unrelated work')
        (self.root / 'data/note.txt').write_text('Updated')
        (self.root / 'data/drafts').mkdir()
        (self.root / 'data/drafts/local.json').write_text('{}')
        (self.root / 'data/.extra').write_text('Knowledge metadata')
        self.git('add', 'data/note.txt')
        with patch('knot.writing.console.ask', return_value='Save knowledge'):
            push(self.root / 'data')
        committed = self.git('show', '--format=', '--name-only', 'HEAD').splitlines()
        assert committed == ['data/.extra', 'data/note.txt']
        assert '?? app.py' in self.git('status', '--porcelain')

    def test_unrelated_staged_files_are_preserved(self):
        (self.root / 'app.py').write_text('Unrelated work')
        self.git('add', 'app.py')
        before = self.git('status', '--porcelain')
        with pytest.raises(ValueError, match='staged'):
            push(self.root / 'data')
        assert self.git('status', '--porcelain') == before

    def test_push_handles_deletions_and_unusual_filenames(self):
        (self.root / 'data/note.txt').unlink()
        unusual = 'data/:a note\nwith a newline.txt'
        (self.root / unusual).write_text('New content')
        with patch('knot.writing.console.ask', return_value='Update knowledge files'):
            push(self.root / 'data')
        assert self.git('status', '--porcelain') == ''
        assert self.git('show', f'HEAD:{unusual}') == 'New content'

    def test_missing_upstream_fails_before_staging(self):
        self.git('branch', '--unset-upstream')
        (self.root / 'data/note.txt').write_text('Updated')
        before = self.git('status', '--porcelain')
        with pytest.raises(ValueError, match='upstream'):
            push(self.root / 'data')
        assert self.git('status', '--porcelain') == before

    def test_failed_push_keeps_commit_and_retry_does_not_duplicate(self):
        (self.root / 'data/note.txt').write_text('Updated')
        self.git('remote', 'set-url', '--push', 'origin', str(self.remote / 'missing'))
        with patch('knot.writing.console.ask', return_value='Save note'):
            with pytest.raises(ValueError, match='retry'):
                push(self.root / 'data')
        committed = self.git('rev-parse', 'HEAD')
        self.git('remote', 'set-url', '--push', 'origin', str(self.remote))
        with patch('knot.writing.console.ask', side_effect=AssertionError('No new commit needed')):
            push(self.root / 'data')
        assert self.git('rev-parse', 'HEAD') == committed
        assert self.git('rev-parse', '@{upstream}') == committed

    def advance_remote(self):
        other = self.root.parent / 'other'
        self.git('clone', '--branch', 'main', str(self.remote), str(other))
        self.git('-C', str(other), 'config', 'user.name', 'Test')
        self.git('-C', str(other), 'config', 'user.email', 'test@example.invalid')
        (other / 'data/remote-note.txt').write_text('A note from another machine')
        self.git('-C', str(other), 'add', '.')
        self.git('-C', str(other), 'commit', '-m', 'Remote note')
        self.git('-C', str(other), 'push')
        return self.git('-C', str(other), 'rev-parse', 'HEAD')

    def test_refresh_fast_forwards_and_is_safe_to_repeat(self):
        remote_head = self.advance_remote()
        refresh(self.root / 'data')
        refresh(self.root / 'data')
        assert self.git('rev-parse', 'HEAD') == remote_head
        assert (self.root / 'data/remote-note.txt').read_text() == 'A note from another machine'
        assert self.git('status', '--porcelain') == ''

    def test_fetch_on_another_branch_cannot_redirect_refresh(self, monkeypatch):
        from knot.writing.git import Git

        before = self.git('rev-parse', 'HEAD')
        main = self.advance_remote()
        other = self.root.parent / 'other'
        self.git('-C', str(other), 'switch', '-c', 'draft')
        (other / 'data/draft.txt').write_text('Only on draft')
        self.git('-C', str(other), 'add', '.')
        self.git('-C', str(other), 'commit', '-m', 'Draft')
        self.git('-C', str(other), 'push', 'origin', 'draft')
        run = Git.__call__

        def concurrent_fetch(repo, *args, **kwargs):
            result = run(repo, *args, **kwargs)
            if args[0] == 'fetch':
                self.git('fetch', 'origin', 'draft')
            return result

        with monkeypatch.context() as change:
            change.setattr(Git, '__call__', concurrent_fetch)
            with pytest.raises(ValueError, match='upstream'):
                refresh(self.root / 'data')
        assert self.git('rev-parse', 'HEAD') == before
        assert not (self.root / 'data/draft.txt').exists()
        refresh(self.root / 'data')
        assert self.git('rev-parse', 'HEAD') == main

    def test_refresh_preserves_uncommitted_and_untracked_work(self, subtests):
        for filename in ('data/note.txt', 'app.py'):
            with subtests.test(filename=filename):
                path = self.root / filename
                path.write_text('Unsaved work')
                before = self.git('rev-parse', 'HEAD')
                with pytest.raises(ValueError, match='uncommitted'):
                    refresh(self.root / 'data')
                assert path.read_text() == 'Unsaved work'
                assert self.git('rev-parse', 'HEAD') == before
                if filename == 'data/note.txt':
                    path.write_text('Original')

    def test_refresh_refuses_divergence_even_when_autostash_or_rebase_is_configured(self):
        self.advance_remote()
        (self.root / 'data/local-note.txt').write_text('Local note')
        self.git('add', '.')
        self.git('commit', '-m', 'Local note')
        self.git('config', 'pull.rebase', 'true')
        self.git('config', 'rebase.autoStash', 'true')
        before = self.git('rev-parse', 'HEAD')
        with pytest.raises(ValueError, match='Refresh failed'):
            refresh(self.root / 'data')
        assert self.git('rev-parse', 'HEAD') == before
        assert self.git('status', '--porcelain') == ''
        assert not (self.root / 'data/remote-note.txt').exists()

    def test_refresh_requires_an_upstream(self):
        self.git('branch', '--unset-upstream')
        with pytest.raises(ValueError, match='upstream'):
            refresh(self.root / 'data')

    @pytest.mark.parametrize(
        'directory',
        [
            'reviews/events',
            'reviews/joins',
            'reviews/identities',
            'reviews/explanations',
            'migration/text',
            'notes/revisions',
            'sources',
        ],
    )
    def test_fast_forward_cannot_replace_immutable_history(self, directory):
        path = 'data/' + directory + '/original'
        target = self.root / path
        target.parent.mkdir(parents=True)
        target.write_text('Original bytes')
        self.git('add', path)
        self.git('commit', '-m', 'Preserve history')
        self.git('push')
        old = self.git('rev-parse', 'HEAD')
        other = self.root.parent / 'other'
        self.git('clone', '--branch', 'main', str(self.remote), str(other))
        (other / path).write_text('Replacement bytes')
        self.git(
            '-C',
            str(other),
            '-c',
            'user.name=Test',
            '-c',
            'user.email=test@example.invalid',
            'commit',
            '-am',
            'Change history',
        )
        self.git('-C', str(other), 'push')
        with pytest.raises(ValueError, match='immutable'):
            refresh(self.root / 'data')
        assert target.read_text() == 'Original bytes'
        assert self.git('rev-parse', 'HEAD') == old

    @pytest.mark.parametrize('direction', ['incoming', 'outgoing'])
    def test_intermediate_rewrite_cannot_be_hidden_by_restoring_bytes(self, direction):
        name = 'data/reviews/events/original'
        event = self.root / name
        event.parent.mkdir(parents=True)
        event.write_text('Original bytes')
        self.git('add', name)
        self.git('commit', '-m', 'Original decision')
        self.git('push')
        original = self.git('rev-parse', 'HEAD')
        if direction == 'incoming':
            other = self.root.parent / 'other'
            self.git('clone', '--branch', 'main', str(self.remote), str(other))
        else:
            other = self.root
        (other / name).write_text('Rewritten decision')
        self.git(
            '-C',
            str(other),
            '-c',
            'user.name=Test',
            '-c',
            'user.email=test@example.invalid',
            'commit',
            '-am',
            'Rewrite',
        )
        (other / name).write_text('Original bytes')
        self.git(
            '-C',
            str(other),
            '-c',
            'user.name=Test',
            '-c',
            'user.email=test@example.invalid',
            'commit',
            '-am',
            'Restore bytes',
        )
        if direction == 'incoming':
            self.git('-C', str(other), 'push')
            with pytest.raises(ValueError, match='immutable'):
                refresh(self.root / 'data')
            assert self.git('rev-parse', 'HEAD') == original
        else:
            with pytest.raises(ValueError, match='immutable'):
                push(self.root / 'data')
            assert self.git('rev-parse', '@{upstream}') == original
        assert event.read_text() == 'Original bytes'

    def test_new_staging_during_prompt_is_never_committed(self):
        (self.root / 'data/note.txt').write_text('Updated')

        def change_staging(prompt):
            (self.root / 'app.py').write_text('Other work')
            self.git('add', 'app.py')
            return 'Owner message'

        with patch('knot.writing.console.ask', side_effect=change_staging):
            with pytest.raises(ValueError, match='awaiting confirmation'):
                push(self.root / 'data')
        assert self.git('diff', '--cached', '--name-only') == 'app.py'

    @pytest.mark.parametrize('change', ['body', 'index', 'tip'])
    def test_same_paths_while_confirming_do_not_authorise_other_writes(self, change):
        path = self.root / 'data/note.txt'
        before = self.git('rev-parse', '@{upstream}')
        path.write_text('Changed.')
        if change == 'index':
            self.git('add', 'data/note.txt')

        def publish_during_prompt(prompt):
            if change == 'tip':
                self.git('commit', '--allow-empty', '-m', 'Another writer')
            else:
                path.write_text('Revised.')
                if change == 'index':
                    self.git('add', 'data/note.txt')
            return 'Owner confirmation'

        with patch('knot.writing.console.ask', side_effect=publish_during_prompt):
            with pytest.raises(ValueError, match='awaiting confirmation'):
                push(self.root / 'data')
        assert self.git('rev-parse', '@{upstream}') == before
        assert self.git('status', '--porcelain')
        assert path.read_text() == ('Changed.' if change == 'tip' else 'Revised.')

    def test_multi_file_publication_excludes_refresh_and_staging(self):
        from knot.shared.publication import dataset_lock

        self.advance_remote()
        with dataset_lock(self.root / 'data', exclusive=True):
            with pytest.raises(ValueError, match='publication'):
                refresh(self.root / 'data')
            (self.root / 'data/note.txt').write_text('Updated')
            with patch('knot.writing.console.ask', return_value='Test'):
                with pytest.raises(ValueError, match='publication'):
                    push(self.root / 'data')
        assert not self.git('diff', '--cached', '--name-only')

    def test_commit_after_confirmation_stays_local(self, monkeypatch):
        from knot.writing.git import Git

        (self.root / 'data/note.txt').write_text('Owner edit')
        run = Git.__call__

        def another_writer(repo, *args, **opts):
            if args[0] == 'push':
                self.git('commit', '--allow-empty', '-m', 'Another writer')
            return run(repo, *args, **opts)

        monkeypatch.setattr(Git, '__call__', another_writer)
        with patch('knot.writing.console.ask', return_value='Owner message'):
            push(self.root / 'data')
        assert self.git('log', '-1', '--format=%s', '@{upstream}') == 'Owner message'
        assert self.git('log', '-1', '--format=%s', 'HEAD') == 'Another writer'

    def test_refresh_cannot_import_private_recovery_journals(self):
        from knot.writing.datasets import clone

        self.advance_remote()
        other = self.root.parent / 'other'
        path = other / 'data/.local-runtime/identity.json'
        path.parent.mkdir()
        path.write_text('Unexpected upstream transaction')
        self.git('-C', str(other), 'add', '-f', '.')
        self.git('-C', str(other), 'commit', '-m', 'Attempt to import runtime data')
        self.git('-C', str(other), 'push')
        old = self.git('rev-parse', 'HEAD')
        with pytest.raises(ValueError, match='local runtime'):
            refresh(self.root / 'data')
        assert self.git('rev-parse', 'HEAD') == old
        assert not (self.root / 'data/.local-runtime').exists()
        # Also prevent a journal in the root of a standalone dataset clone.
        self.git('-C', str(other), 'mv', 'data/.local-runtime', '.local-runtime')
        self.git('-C', str(other), 'commit', '-m', 'A standalone runtime folder')
        dest = self.root.parent / 'proposed'
        with pytest.raises(ValueError, match='local runtime'):
            clone(str(other), dest)
        assert not dest.exists()

    def test_refresh_preflights_incoming_managed_symlinks(self):
        self.advance_remote()
        other = self.root.parent / 'other'
        (other / 'data/graph').symlink_to(self.root.parent)
        self.git('-C', str(other), 'add', '.')
        self.git('-C', str(other), 'commit', '-m', 'A managed link')
        self.git('-C', str(other), 'push')
        old = self.git('rev-parse', 'HEAD')
        with pytest.raises(ValueError, match='Unsafe'):
            refresh(self.root / 'data')
        assert self.git('rev-parse', 'HEAD') == old
        assert not (self.root / 'data/graph').is_symlink()

    def test_checkout_excludes_all_dataset_publishers(self):
        from knot.ingestion.inventory import build_inventory
        from knot.shared.publication import dataset_lock
        from knot.writing.graph_priorities import save_priority
        from knot.writing.themes import add_themes

        root = self.root / 'data'
        with dataset_lock(root, exclusive=True):
            with pytest.raises(ValueError, match='publication'):
                save_priority(root, record=None, value=False, expected=True)
            with pytest.raises(ValueError, match='publication'):
                add_themes(root, [{'id': 'trial', 'label': 'Trial'}])
            with pytest.raises(ValueError, match='publication'):
                build_inventory(root)
        assert not (root / 'organisation').exists()
        assert not (root / 'migration').exists()

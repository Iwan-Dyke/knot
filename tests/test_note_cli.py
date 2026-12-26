from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from knot.notes import note_history, read_note


@pytest.mark.integration
class TestNoteCli:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.directory = tmp_path
        self.root = self.directory / 'data'

    def test_no_arguments_shows_command_help(self):
        command = [sys.executable, '-m', 'knot.interfaces.note_cli']
        result = subprocess.run(command, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert result.stderr == ''
        help_result = subprocess.run([*command, '--help'], capture_output=True, text=True)
        assert result.stdout == help_result.stdout
        assert 'usage: knot ' in result.stdout
        assert not re.search(r'(?m)^  +(view|browse) +', result.stdout)
        for name in ('add', 'save', 'show', 'history', 'dataset', 'serve', 'export'):
            assert re.search(rf'(?m)^  +{name} +\S', result.stdout)

    def test_delegated_commands_preserve_arguments_and_dataset_prefix(self, subtests):
        from knot.interfaces.note_cli import main

        for command, module, rooted in (
            ('evaluate', 'knot.evaluation.cli', True),
            ('serve', 'knot.interfaces.library_server', True),
            ('export', 'knot.interfaces.export_cli', True),
            ('themes', 'knot.interfaces.theme_cli', True),
            ('theme', 'knot.interfaces.visual_theme_cli', False),
            ('dataset', 'knot.interfaces.dataset_cli', False),
            ('mcp', 'knot.interfaces.mcp_server', False),
        ):
            prefixes = [[], ['--data-root', str(self.root)], [f'--data-root={self.root}']]
            for prefix in prefixes if rooted else [[]]:
                arguments = ['--help']
                with subtests.test(command=command, prefix=prefix), patch(module + '.main') as run:
                    main([*prefix, command, *arguments])
                    run.assert_called_once_with([*prefix, *arguments])

    def cli(self, *arguments, body=None, success=True, just=False):
        if (
            arguments
            and arguments[0] == 'add'
            and (len(arguments) == 1 or arguments[1].startswith('--'))
        ):
            arguments = (*arguments, '--writing-only')
        command = ['just', 'notes'] if just else [sys.executable, '-m', 'knot.note_cli']
        result = subprocess.run(
            [*command, '--data-root', str(self.root), *arguments],
            input=body,
            capture_output=True,
            cwd=Path(__file__).resolve().parents[1],
        )
        if success:
            assert result.returncode == 0, result.stderr.decode()
        else:
            assert result.returncode != 0
            assert b'Traceback' not in result.stderr
            assert b'No module named' not in result.stderr
        return result

    def add(self, body=b'A thought.\n', *arguments):
        return json.loads(self.cli('add', '-', *arguments, body=body).stdout)

    def test_saved_note_hint_starts_same_dataset_without_changing_exports(self):
        self.root = self.directory / "writer's notes"
        self.add(b'Earlier practice.', '--title', 'Earlier note')
        self.cli('export', '--legacy', '--visual-theme', 'matrix')
        graph = self.root / 'views/graph.html'
        before = graph.read_bytes()
        result = self.cli('add', '-', '--title', 'Learning scales', body=b'Practice helps.')
        saved = json.loads(result.stdout)
        assert read_note(self.root, saved['note'])['body'] == 'Practice helps.'
        assert graph.read_bytes() == before
        assert saved['note'].encode() not in before
        assert b'Choose Refresh' in result.stderr
        assert b'knot view' not in result.stderr
        command = shlex.split(result.stderr.decode().splitlines()[-1])
        assert command == ['knot', 'serve', '--data-root', str(self.root)]
        refreshed = subprocess.run(
            [
                sys.executable,
                '-m',
                'knot.note_cli',
                'export',
                *command[2:],
                '--legacy',
                '--visual-theme',
                'matrix',
            ],
            capture_output=True,
        )
        assert refreshed.returncode == 0, refreshed.stderr.decode()
        assert b'2 nodes, 0 claims' in refreshed.stdout
        assert saved['note'] in graph.read_text()
        assert self.cli('list').stderr == b''

    def test_add_file_preserves_bytes_and_optional_metadata(self):
        body = b'\xef\xbb\xbf# A thought\r\nMaybe \xce\xbb?\r\n\n'
        path = self.directory / 'my note.org'
        path.write_bytes(body)
        saved = json.loads(
            self.cli(
                'add',
                str(path),
                '--title',
                'Reflection',
                '--author',
                'Writer',
                '--agent',
                'Codex',
                '--reason',
                'Requested capture',
                '--kind',
                'Thought',
            ).stdout
        )
        current = read_note(self.root, saved['note'])
        assert current['body'].encode() == body
        assert current['format'] == 'org'
        for key, expected in (
            ('title', 'Reflection'),
            ('author', 'Writer'),
            ('agent', 'Codex'),
            ('reason', 'Requested capture'),
            ('kind', 'Thought'),
        ):
            assert current[key] == expected
        assert current['revision'] == saved['revision']
        assert 'body' not in saved

    def test_curated_capture_validates_provenance_and_retains_original(self):
        original = self.add(b'Delivery remains planned.', '--author', 'Owner')
        metadata = {
            'method': 'faithful_restatement',
            'qualification': 'No completion established.',
            'sources': [
                {
                    'revision': original['revision'],
                    'sha256': original['body_sha256'],
                    'text_sha256': original['body_sha256'],
                    'quote': 'Delivery remains planned.',
                    'character_offset': 0,
                    'start_line': 1,
                }
            ],
        }
        path = self.directory / 'provenance.json'
        path.write_text(json.dumps(metadata))
        saved = self.add(
            b'The source reports planned delivery.',
            '--title',
            'Planned delivery',
            '--author',
            'Codex',
            '--agent',
            'Codex',
            '--derivation',
            str(path),
        )
        assert saved['derivation'] == metadata
        assert read_note(self.root, original['note'])['revision'] == original['revision']
        metadata['sources'][0]['quote'] = 'Delivery completed.'
        path.write_text(json.dumps(metadata))
        self.cli(
            'add',
            '-',
            '--title',
            'Unsupported',
            '--author',
            'Codex',
            '--agent',
            'Codex',
            '--derivation',
            str(path),
            body=b'Unsupported.',
            success=False,
        )
        assert len(json.loads(self.cli('list').stdout)) == 2

    def test_stdin_show_and_empty_note_preserve_exact_bytes(self, subtests):
        for body in (b'', 'Unicode \u03bb\U0001f642\r\nNo final newline'.encode()):
            with subtests.test(body=body):
                saved = self.add(body)
                shown = json.loads(self.cli('show', saved['note']).stdout)
                assert shown['body'].encode() == body
                raw = self.cli('show', saved['note'], '--body-only').stdout
                assert raw == body
                assert shown['author'] is None
                assert shown['agent'] is None
                assert shown['entities'] == []
        assert not (self.root / 'graph').exists()

    def test_save_requires_expected_revision_and_retains_metadata(self):
        first = self.add(b'Original\r\n', '--title', 'Keep me', '--format', 'org')
        before = (self.root / 'notes/registry.json').read_bytes()
        missing = self.cli('save', first['note'], '-', body=b'Next', success=False)
        assert b'--expected' in missing.stderr
        assert (self.root / 'notes/registry.json').read_bytes() == before
        result = self.cli('save', first['note'], '-', '--expected', first['revision'], body=b'Next')
        second = json.loads(result.stdout)
        assert b'knot serve' in result.stderr
        assert second['title'] == 'Keep me'
        assert second['format'] == 'org'
        before = (self.root / 'notes/registry.json').read_bytes()
        stale = self.cli(
            'save',
            first['note'],
            '-',
            '--expected',
            first['revision'],
            body=b'Stale draft',
            success=False,
        )
        assert b'head changed' in stale.stderr
        assert b'knot serve' not in stale.stderr
        assert (self.root / 'notes/registry.json').read_bytes() == before
        raw = self.cli(
            'show',
            first['note'],
            '--revision',
            first['revision'],
            '--body-only',
        ).stdout
        assert raw == b'Original\r\n'
        again = json.loads(
            self.cli(
                'save', first['note'], '-', '--expected', second['revision'], body=b'Next'
            ).stdout
        )
        assert again['revision'] == second['revision']
        assert len(note_history(self.root, first['note'])) == 2

    def test_entities_and_explicit_metadata_clearing(self):
        graph = self.root / 'graph/entities.trig'
        graph.parent.mkdir(parents=True)
        graph.write_text(
            '<urn:knot:metadata> { <urn:project:test> '
            '<http://www.w3.org/2000/01/rdf-schema#label> "Test project" . }'
        )
        first = self.add(
            b'Linked',
            '--entity',
            'urn:project:test',
            '--title',
            'Title',
            '--author',
            'Writer',
            '--kind',
            'Hypothesis',
        )
        assert first['entities'] == ['urn:project:test']
        second = json.loads(
            self.cli(
                'save',
                first['note'],
                '-',
                '--expected',
                first['revision'],
                '--clear-entities',
                '--clear-title',
                '--clear-author',
                '--clear-kind',
                body=b'Linked',
            ).stdout
        )
        assert second['entities'] == []
        for key in ('title', 'author', 'kind'):
            assert second[key] is None
        assert first['body_path'] == second['body_path']

    def test_list_and_history_include_verified_metadata_without_bodies(self):
        assert json.loads(self.cli('list').stdout) == []
        assert not self.root.exists()
        first = self.add(b'First')
        second = json.loads(
            self.cli(
                'save',
                first['note'],
                '-',
                '--expected',
                first['revision'],
                body=b'Second',
            ).stdout
        )
        listing = json.loads(self.cli('list').stdout)
        assert [note['revision'] for note in listing] == [second['revision']]
        history = json.loads(self.cli('history', first['note']).stdout)
        assert [note['revision'] for note in history] == [first['revision'], second['revision']]
        assert all('body' not in note for note in listing + history)
        (self.root / first['body_path']).write_bytes(b'Corrupt old source')
        failure = self.cli('list', success=False)
        assert b'hash mismatch' in failure.stderr

    def test_invalid_input_creates_no_note_and_reports_errors_without_tracebacks(self, subtests):
        for arguments, body in (
            (('add', str(self.directory / 'missing.md')), None),
            (('add', '-'), b'\xff'),
            (('add', '-', '--kind', 'Unsupported'), b'Text'),
            (('add', '-', '--entity', 'urn:unknown:entity'), b'Text'),
            (('show', 'invalid-note-id'), None),
        ):
            with subtests.test(arguments=arguments):
                self.cli(*arguments, body=body, success=False)
                assert not (self.root / 'notes/registry.json').exists()

    def test_just_forwards_spaces_and_shell_characters_literally(self):
        title = 'A title $(printf expanded) `printf expanded` "with quotes"'
        saved = json.loads(self.cli('add', '-', '--title', title, body=b'Body', just=True).stdout)
        assert read_note(self.root, saved['note'])['title'] == title

    def test_wizard_saves_personal_thinking_with_preview(self):
        answers = (
            'Working locally\nWriter\n\n'
            'An offline afternoon.\n\nI value control.\nMaybe λ matters too.\n/done\nyes\n'
        )
        result = self.cli('add', body=answers.encode())
        saved = json.loads(result.stdout)
        current = read_note(self.root, saved['note'])
        assert current['title'] == 'Working locally'
        assert current['author'] == 'Writer'
        assert current['kind'] is None
        assert current['agent'] is None
        assert current['entities'] == []
        assert (
            current['body'] == 'An offline afternoon.\n\nI value control.\nMaybe λ matters too.\n'
        )
        assert current['body'].encode() in result.stderr
        assert b'knot serve' in result.stderr
        assert len(note_history(self.root, saved['note'])) == 1

    def test_wizard_cancel_eof_and_empty_capture_do_not_write(self, subtests):
        for answers, message in (
            (b'Title\n', b'input ended'),
            (b'\n\n\nDraft text\n/cancel\n', b'nothing saved'),
            (b'\n\n\nThought\n/done\nno\n', b'nothing saved'),
            (b'\n\n\n/done\nyes\n', b'no note text'),
        ):
            with subtests.test(answers=answers):
                result = self.cli('add', body=answers, success=False)
                assert not (self.root / 'notes/registry.json').exists()
                assert result.stdout == b''
                assert message in result.stderr
                assert b'knot serve' not in result.stderr

    def test_wizard_metadata_flags_skip_prompts_and_validate_kind(self):
        result = self.cli(
            'add',
            '--title',
            'Question',
            '--author',
            'Writer',
            body=b'Invalid\nQuestion\nWhat happened?\n/done\ny\n',
        )
        saved = json.loads(result.stdout)
        assert saved['kind'] == 'Question'
        assert saved['author'] == 'Writer'
        assert saved['title'] == 'Question'
        assert b'Choose a listed kind' in result.stderr
        assert b'Your name / author' not in result.stderr

    def test_wizard_rejects_org_before_prompting(self):
        result = self.cli('add', '--format', 'org', body=b'', success=False)
        assert b'use a file' in result.stderr
        assert not self.root.exists()

    def test_repository_launcher_uses_existing_cli(self):
        launcher = Path(__file__).resolve().parents[1] / 'knot'
        result = subprocess.run(
            [str(launcher), '--data-root', str(self.root), 'list'],
            cwd=self.directory,
            capture_output=True,
        )
        assert result.returncode == 0, result.stderr.decode()
        assert json.loads(result.stdout) == []

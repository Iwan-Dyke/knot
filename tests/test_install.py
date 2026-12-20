from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pytest

from knot.notes import create_note, read_note


@pytest.mark.integration
class TestContributorCommands:
    @pytest.mark.parametrize('command', [('just', 'test'), (sys.executable, '-m', 'pytest')])
    def test_test_runner_isolates_owner_settings_and_cleans_up(self, tmp_path, command):
        project = Path(__file__).resolve().parents[1]
        checkout = tmp_path / 'clean checkout'
        tests = checkout / 'tests'
        tests.mkdir(parents=True)
        shutil.copy2(project / 'justfile', checkout)
        shutil.copy2(project / 'tests/conftest.py', tests)
        (checkout / '.venv').symlink_to(project / '.venv', target_is_directory=True)
        (tests / 'test_probe.py').write_text(
            'import json, os\n'
            'from pathlib import Path\n'
            'def test_settings():\n'
            '    keys = ("KNOT_CONFIG", "KNOT_DATA_ROOT", "XDG_CACHE_HOME")\n'
            '    settings = {key: os.environ[key] for key in keys}\n'
            '    Path(settings["KNOT_CONFIG"]).write_text("Synthetic test write")\n'
            '    Path("receipt.json").write_text(json.dumps(settings))\n'
            'def test_unselected():\n'
            '    assert False, "the runner dropped its arguments"\n'
        )
        config = tmp_path / 'owner-config.json'
        config.write_text('Owner settings')
        owner = {
            'KNOT_CONFIG': str(config),
            'KNOT_DATA_ROOT': str(tmp_path / 'owner-data'),
            'XDG_CACHE_HOME': str(tmp_path / 'owner-cache'),
        }
        result = subprocess.run(
            [*command, 'tests/test_probe.py::test_settings', '-q'],
            cwd=checkout,
            env={**os.environ, **owner},
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert config.read_text() == 'Owner settings'
        settings = json.loads((checkout / 'receipt.json').read_text())
        for key in owner:
            assert settings[key] != owner[key]
            assert not Path(settings[key]).parent.exists()

    def test_run_passes_paths_with_spaces_to_the_checkout_launcher(self, tmp_path):
        root = tmp_path / 'example notes'
        saved = create_note(root, 'A synthetic note.')
        result = subprocess.run(
            ['just', 'run', '--data-root', str(root), 'list'],
            capture_output=True,
            text=True,
            check=True,
        )
        assert [note['note'] for note in json.loads(result.stdout)] == [saved['note']]


@pytest.mark.integration
class InstallTests(unittest.TestCase):
    def test_knowledge_recipe_preserves_literal_arguments_and_paths_with_spaces(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'dataset with spaces'
            create_note(root, 'Synthetic note for task-runner argument handling.')
            marker = Path(directory) / 'unexpected-command'
            result = subprocess.run(
                [
                    'just',
                    'knowledge',
                    'show',
                    '--data-root',
                    str(root),
                    '--theme',
                    f'$(touch {marker})',
                ],
                cwd=project,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertFalse(marker.exists(), 'A literal argument executed as shell code')
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(f"Unknown theme: ['urn:knot:theme:$(touch {marker})']", result.stderr)
            self.assertEqual(result.stdout, '')

    def test_installed_capture_resume_link_push_refresh_from_another_directory(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            outside = Path(directory)
            checkout = outside / 'checkout with spaces'
            checkout.mkdir()
            shutil.copytree(
                project / 'src', checkout / 'src', ignore=shutil.ignore_patterns('__pycache__')
            )
            for name in ('knot', 'install.sh', '.gitignore'):
                shutil.copy2(project / name, checkout / name)
            # This fixture exercises the legacy private repository with tracked data.
            ignore = checkout / '.gitignore'
            ignore.write_text(ignore.read_text().replace('/data/\n', ''))
            (checkout / '.venv').symlink_to(project / '.venv', target_is_directory=True)
            root = checkout / 'data'
            target = create_note(root, 'Earlier thinking.', title='Earlier note')

            def run(*args, body=None):
                result = subprocess.run(
                    args,
                    cwd=outside,
                    input=body,
                    text=True,
                    capture_output=True,
                    timeout=30,
                    env={**os.environ, 'KNOT_DATA_ROOT': str(root)},
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            def git(*args):
                return run('git', '-C', str(checkout), *args).strip()

            git('init', '-b', 'main')
            git('config', 'user.name', 'Test')
            git('config', 'user.email', 'test@example.invalid')
            git('add', '.')
            git('commit', '-m', 'Synthetic baseline')
            remote = outside / 'remote.git'
            git('init', '--bare', str(remote))
            git('remote', 'add', 'origin', str(remote))
            git('push', '-u', 'origin', 'main')
            run('bash', str(checkout / 'install.sh'), '--bin-dir', str(outside / 'bin'))
            command = str(outside / 'bin/knot')
            run(command, 'refresh')
            draft = json.loads(
                run(
                    command,
                    'add',
                    body='My reflection\nWriter\nThought\nA personal thought.\n\nAn open question.\n/done\n'
                    '3\n2\nEarlier\n1\nExtends my earlier thinking.\n10\n',
                )
            )
            self.assertFalse(draft['published'])
            saved = json.loads(run(command, 'resume', body='1\n9\ny\n'))
            note = read_note(root, saved['note'])
            self.assertEqual(note['body'], 'A personal thought.\n\nAn open question.\n')
            self.assertEqual(
                note['navigation']['links'],
                [{'note': target['note'], 'reason': 'Extends my earlier thinking.'}],
            )
            backlinks = json.loads(run(command, 'list', '--linked-to', target['note']))
            self.assertEqual([n['note'] for n in backlinks], [saved['note']])
            run(command, 'push', body='Capture a connected reflection\n')
            run(command, 'refresh')
            self.assertEqual(git('status', '--porcelain'), '')
            self.assertEqual(git('rev-parse', 'HEAD'), git('rev-parse', '@{upstream}'))
            self.assertNotIn('data/drafts/', git('ls-files', 'data'))
            self.assertEqual(
                run('git', '--git-dir', str(remote), 'show', f'main:data/{note["body_path"]}'),
                note['body'],
            )

    def test_install_rerun_and_launch_from_another_directory(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / 'bin with spaces'
            for _ in range(2):
                result = subprocess.run(
                    ['bash', str(root / 'install.sh'), '--bin-dir', str(destination)],
                    cwd=directory,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run(
                [str(destination / 'knot'), '--help'], cwd=directory, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('agent-task', result.stdout)

    def test_existing_unrelated_command_is_preserved(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'knot'
            target.write_text('Unrelated command\n')
            result = subprocess.run(
                ['bash', str(root / 'install.sh'), '--bin-dir', directory],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(target.read_text(), 'Unrelated command\n')

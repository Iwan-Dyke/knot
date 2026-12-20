from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    'export_code', Path(__file__).resolve().parents[1] / 'scripts/export_code.py'
)
EXPORT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXPORT)


class TestExportCode:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path / 'source'
        self.root.mkdir()
        self.destination = self.root.parent / 'clean code'

    def write(self, name, body='example'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        return path

    @pytest.mark.integration
    def test_new_repository_does_not_stage_private_data_or_runtime_link(self):
        project = Path(__file__).resolve().parents[1]
        self.write('.gitignore', (project / '.gitignore').read_text())
        self.write('.env')
        self.write('.env.local')
        self.write('node_modules/example/index.js')
        self.write('knot-data/notes/registry.json')
        self.write('views/library.html')
        self.write('src/knot/__init__.py')
        self.write('data/notes/registry.json')
        self.write('data/.local-runtime/venv/pyvenv.cfg')
        (self.root / '.venv').symlink_to('data/.local-runtime/venv', target_is_directory=True)
        for args in (('init', '-q'), ('add', '.')):
            subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True)
        staged = subprocess.run(
            ['git', '-C', str(self.root), 'ls-files'],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.splitlines()
        assert staged == ['.gitignore', 'src/knot/__init__.py']

    def test_contributor_files_are_selected_individually(self):
        public = {
            '.github/ISSUE_TEMPLATE/bug_report.yml',
            '.github/ISSUE_TEMPLATE/feature_request.yml',
            '.github/pull_request_template.md',
            '.github/workflows/checks.yml',
            '.pre-commit-config.yaml',
            '.prettierignore',
            'CODE_OF_CONDUCT.md',
            'MANIFEST.in',
            'SECURITY.md',
            'package-lock.json',
            'package.json',
            'scripts/browser/fixtures.cjs',
            'scripts/types/snapshot.d.ts',
            'tsconfig.json',
            'uv.lock',
        }
        for name in public | {'.github/workflows/local.yml', '.env', '.github/notes.md'}:
            self.write(name)
        self.write('node_modules/example/index.js')
        EXPORT.export_code(self.root, self.destination)
        exported = {
            path.relative_to(self.destination).as_posix()
            for path in self.destination.rglob('*')
            if path.is_file()
        }
        assert exported == public

    def test_explicit_workflow_cannot_traverse_a_linked_directory(self):
        private = self.write('private/checks.yml')
        github = self.root / '.github'
        github.mkdir()
        (github / 'workflows').symlink_to(private.parent, target_is_directory=True)
        with pytest.raises(ValueError, match='symlink'):
            EXPORT.export_code(self.root, self.destination)
        assert not self.destination.exists()

    def test_exports_tool_files_without_private_data_history_or_generated_files(self):
        self.write('README.md')
        launcher = self.write('knot')
        launcher.chmod(0o755)
        self.write('src/knot/__init__.py')
        self.write('src/knot/presentation/viewer.js')
        self.write('tests/support/evaluation.py')
        self.write('tests/retrieval_wire_hashes.json')
        self.write('data-examples/question.md', 'An invented public example.')
        for name in (
            'data/notes/registry.json',
            'experiments/run.py',
            '.git/config',
            '.venv/bin/python',
            'src/knot/__pycache__/module.pyc',
            'src/knot_knowledge.egg-info/PKG-INFO',
            'dist/package.whl',
            'private.md',
        ):
            self.write(name)
        EXPORT.export_code(self.root, self.destination)
        assert sorted(
            p.relative_to(self.destination).as_posix()
            for p in self.destination.rglob('*')
            if p.is_file()
        ) == [
            'README.md',
            'data-examples/question.md',
            'knot',
            'src/knot/__init__.py',
            'src/knot/presentation/viewer.js',
            'tests/retrieval_wire_hashes.json',
            'tests/support/evaluation.py',
        ]
        assert (self.destination / 'knot').stat().st_mode & 511 == 493

    def test_existing_destination_and_nested_destination_are_rejected(self):
        self.destination.mkdir()
        marker = self.destination / 'keep.txt'
        marker.write_text('keep')
        with pytest.raises(FileExistsError):
            EXPORT.export_code(self.root, self.destination)
        assert marker.read_text() == 'keep'
        with pytest.raises(ValueError, match='outside the source checkout'):
            EXPORT.export_code(self.root, self.root / 'export')
        assert not (self.root / 'export').exists()

    def test_symlinks_cannot_copy_private_files_or_directories(self, subtests):
        private = self.write('data/private.md', 'private')
        for target in (private, private.parent):
            with subtests.test(target=target):
                link = self.root / 'docs'
                link.symlink_to(target)
                with pytest.raises(ValueError, match='symlink'):
                    EXPORT.export_code(self.root, self.destination)
                assert not self.destination.exists()
                link.unlink()
        self.write('src/knot/__init__.py')
        (self.root / 'src/knot/leak.py').symlink_to(private)
        with pytest.raises(ValueError, match='symlink'):
            EXPORT.export_code(self.root, self.destination)
        assert not self.destination.exists()

    def test_symlink_in_an_allowed_directory_parent_is_rejected(self):
        self.write('data/knot/__init__.py', 'private')
        (self.root / 'src').symlink_to(self.root / 'data', target_is_directory=True)
        with pytest.raises(ValueError, match='symlink'):
            EXPORT.export_code(self.root, self.destination)
        assert not self.destination.exists()

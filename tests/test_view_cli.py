from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
from html import escape
from pathlib import Path
from unittest.mock import patch

import pytest

from knot.interfaces.note_cli import main
from knot.writing.notes import create_note, save_note


@pytest.mark.integration
class TestViewCli:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path, request):
        self.directory = tmp_path
        self.root = self.directory / 'selected'
        self.note = create_note(self.root, 'A saved thought.', title='Saved thought')
        renderer = patch(
            'knot.presentation.library_snapshot.render_markup',
            side_effect=lambda body, format: '<pre>' + escape(body) + '</pre>',
        )
        self.renderer = renderer.start()
        cache = patch.dict(os.environ, {'XDG_CACHE_HOME': str(self.directory / 'cache')})
        cache.start()
        request.addfinalizer(cache.stop)
        request.addfinalizer(renderer.stop)
        theme = patch('knot.presentation.library.selected_theme', return_value='matrix')
        theme.start()
        request.addfinalizer(theme.stop)

    def call(self, *arguments):
        with contextlib.redirect_stdout(io.StringIO()):
            main(list(arguments))

    def test_view_opens_one_file_containing_both_graph_and_library(self):
        with patch('knot.presentation.library.open_view') as opened:
            self.call('--data-root', str(self.root), 'view')
        output = self.root / 'views/library.html'
        opened.assert_called_once_with(output)
        html = output.read_text()
        for marker in ('id="view-graph"', 'id="view-library"', 'Saved thought'):
            assert marker in html

    def test_repeat_view_reuses_export_and_only_converts_new_bodies_after_an_edit(self):
        args = ('view', '--data-root', str(self.root), '--no-open')
        create_note(self.root, 'Another thought.')
        self.call(*args)
        output = self.root / 'views/library.html'
        first = output.read_bytes()
        with patch('knot.presentation.library.build_snapshot', side_effect=AssertionError):
            self.call(*args)
        assert output.read_bytes() == first
        self.renderer.reset_mock()
        save_note(
            self.root, self.note['note'], 'A revised thought.', expected=self.note['revision']
        )
        self.call(*args)
        self.renderer.assert_called_once_with('A revised thought.', 'markdown')
        html = output.read_text()
        assert 'A revised thought.' in html
        assert 'A saved thought.' not in html

    def test_custom_theme_and_converter_changes_invalidate_their_cached_output(self):
        theme = self.directory / 'custom.css'
        theme.write_text(':root { --accent: #123456; }')
        args = ('view', '--data-root', str(self.root), '--no-open', '--visual-theme', str(theme))
        self.call(*args)
        self.renderer.reset_mock()
        theme.write_text(':root { --accent: #654321; }')
        self.call(*args)
        assert '"accent":"#654321"' in (self.root / 'views/library.html').read_text()
        self.renderer.assert_not_called()
        with patch('knot.presentation.library_cache.markup_signature', return_value='new renderer'):
            self.call(*args)
        self.renderer.assert_called_once()

    def test_corrupt_source_blocks_reopen_and_preserves_the_previous_export(self):
        args = ('view', '--data-root', str(self.root), '--no-open')
        self.call(*args)
        output = self.root / 'views/library.html'
        original = output.read_bytes()
        (self.root / self.note['body_path']).write_text('Changed source.')
        with contextlib.redirect_stderr(io.StringIO()), pytest.raises(SystemExit):
            self.call(*args)
        assert output.read_bytes() == original

    def test_untracked_rdf_source_requires_new_verification_on_reopen(self):
        graph = self.root / 'graph'
        graph.mkdir(exist_ok=True)
        (graph / 'extra.trig').write_text(
            '<urn:knot:metadata> { <urn:example:revision> <urn:knot:vocab:snapshotPath> '
            '"archives/original.txt" . }'
        )
        args = ('view', '--data-root', str(self.root), '--no-open')
        self.call(*args)
        self.renderer.reset_mock()
        from knot.presentation.library import build_snapshot

        with patch('knot.presentation.library.build_snapshot', wraps=build_snapshot) as build:
            self.call(*args)
        build.assert_called_once()
        self.renderer.assert_not_called()

    def test_conversion_failure_keeps_previous_export(self):
        args = ('view', '--data-root', str(self.root), '--no-open')
        self.call(*args)
        output = self.root / 'views/library.html'
        original = output.read_bytes()
        create_note(self.root, 'Updated collection.')
        self.renderer.side_effect = ValueError('Conversion failed')
        with contextlib.redirect_stderr(io.StringIO()), pytest.raises(SystemExit):
            self.call(*args)
        assert output.read_bytes() == original

    def test_changed_options_and_damaged_html_invalidate_cached_view(self):
        args = ('view', '--data-root', str(self.root), '--no-open')
        self.call(*args)
        self.call(*args, '--focus', 'Different focus', '--visual-theme', 'paper')
        output = self.root / 'views/library.html'
        assert '"initial_search":"Different focus"' in output.read_text()
        output.write_text('damaged')
        self.renderer.reset_mock()
        self.call(*args)
        self.renderer.assert_called_once()
        assert 'Saved thought' in output.read_text()

    def test_export_only_and_explicit_open_are_supported(self):
        output = self.directory / 'export.html'
        with patch('knot.presentation.library.open_view') as opened:
            self.call('view', '--data-root', str(self.root), '--output', str(output), '--no-open')
            opened.assert_not_called()
            assert output.exists()
            self.call('view', '--data-root', str(self.root), '--open')
            opened.assert_called_once()

    def test_example_ignores_selected_dataset_and_preserves_its_files_and_config(self):
        config = self.directory / 'config.json'
        config.write_text(json.dumps({'schema_version': 1, 'data_root': str(self.root)}))
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        config_before = config.read_bytes()
        demo = self.directory / 'demo'
        demo.mkdir()
        output = self.directory / 'example.html'
        with (
            patch.dict(os.environ, {'KNOT_DATA_ROOT': str(self.root), 'KNOT_CONFIG': str(config)}),
            patch('knot.presentation.library.tempfile.mkdtemp', return_value=str(demo)),
            patch('knot.presentation.library.open_view') as opened,
        ):
            self.call('view', 'example', '--output', str(output))
        opened.assert_called_once_with(output)
        html = output.read_text()
        assert 'Community garden plan' in html
        payload = html.split('<script id="library-data" type="application/json">')[1].split(
            '</script>'
        )[0]
        model = json.loads(payload)
        assert model['entities'][model['initial_record']]['title'] == 'Community garden project'
        assert sum(model['initial_record'] in (r['from'], r['to']) for r in model['relations']) >= 5
        assert 'Saved thought' not in html
        assert before == {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        assert config.read_bytes() == config_before

    def test_example_rejects_an_explicit_dataset_before_creating_files(self):
        with (
            patch('knot.presentation.library.tempfile.mkdtemp') as temporary,
            contextlib.redirect_stderr(io.StringIO()),
            pytest.raises(SystemExit) as error,
        ):
            self.call('view', 'example', '--data-root', str(self.root))
        assert error.value.code == 2
        temporary.assert_not_called()

    def test_example_search_override_starts_with_search_instead_of_a_selected_record(self):
        demo = self.directory / 'demo'
        demo.mkdir()
        output = self.directory / 'search.html'
        with patch('knot.presentation.library.tempfile.mkdtemp', return_value=str(demo)):
            self.call(
                'view', 'example', '--focus', 'readiness', '--output', str(output), '--no-open'
            )
        model = json.loads(
            output.read_text()
            .split('<script id="library-data" type="application/json">')[1]
            .split('</script>')[0]
        )
        assert model['initial_search'] == 'readiness'
        assert 'initial_record' not in model

    def test_legacy_view_remains_an_explicit_option(self):
        with patch('knot.presentation.visualise.open_view') as opened:
            self.call('view', '--legacy', '--data-root', str(self.root), '--visual-theme', 'matrix')
        opened.assert_called_once_with(self.root / 'views/graph.html')

    def test_initial_focus_is_search_metadata_without_removing_knowledge(self):
        with patch('knot.presentation.library.open_view'):
            self.call('view', 'different search', '--data-root', str(self.root))
        html = (self.root / 'views/library.html').read_text()
        payload = html.split('<script id="library-data" type="application/json">')[1].split(
            '</script>'
        )[0]
        model = json.loads(payload)
        assert model['initial_search'] == 'different search'
        assert len(model['notes']) == 1

    def test_just_visualise_routes_to_the_same_command(self):
        result = subprocess.run(
            ['just', '--dry-run', 'visualise', 'example', '--no-open'],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=True,
        )
        assert 'knot.interfaces.view_cli' in result.stderr

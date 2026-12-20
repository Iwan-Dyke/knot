from __future__ import annotations

import copy
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from pyvis.network import Network
from viewer_fixture import Resources, write_account_fixture

from knot.presentation.visualise import add_claim, add_note_navigation, add_themes, write_view
from knot.writing.notes import create_note, read_note

PROJECT = Path(__file__).resolve().parents[1]


class TestVisualTheme:
    @pytest.mark.integration
    def test_custom_theme_styles_page_and_graph_without_changing_knowledge(self, tmp_path):
        network = Network(directed=True, cdn_resources='in_line')
        for status in ('Accepted', 'Unreviewed'):
            add_claim(
                network,
                {
                    'id': status,
                    'source': 'urn:a',
                    'target': 'urn:b',
                    'subject': 'Example',
                    'object': 'Another example',
                    'relation': 'relatedTo',
                    'status': status,
                    'origin': 'Inferred',
                    'quote': 'Exact evidence.',
                },
            )
        add_themes(
            network,
            [
                {
                    'id': 'Accepted',
                    'subject': {'id': 'urn:a'},
                    'object': {'id': 'urn:b'},
                    'themes': [{'id': 'concepts', 'label': 'Concepts', 'status': 'Accepted'}],
                }
            ],
        )
        add_note_navigation(
            network,
            {
                'notes': {
                    'urn:note': {
                        'title': 'A concept',
                        'body': 'Thinking.',
                        'kind': None,
                        'entities': ['urn:a'],
                        'revision': 'urn:revision',
                        'navigation': {'themes': [], 'links': []},
                    }
                }
            },
            {},
        )
        before = copy.deepcopy(network.edges)
        colors = {
            'background': '#fefefe',
            'accent': '#123456',
            'entity': '#234567',
            'accepted': '#345678',
            'unreviewed': '#456789',
            'navigation': '#56789a',
            'theme': '#6789ab',
            'theme-accepted': '#789abc',
            'note': '#89abcd',
        }
        root = tmp_path
        theme = root / 'custom.json'
        theme.write_text(
            json.dumps(
                {
                    'schema_version': 1,
                    'name': 'Custom',
                    'color_scheme': 'light',
                    'colors': colors,
                    'fonts': {'graph': 'serif', 'ui': 'system-ui'},
                }
            )
        )
        output = root / 'view.html'
        write_view(network, output, visual_theme=theme)
        html = output.read_text()
        assert '--background: #fefefe;' in html
        assert '--font-ui: system-ui;' in html
        assert 'color-scheme: light;' in html
        assert network.bgcolor == colors['background']
        assert network.get_node('urn:a')['color']['background'] == colors['entity']
        assert network.get_node('urn:a')['font']['face'] == 'serif'
        assert network.get_node('urn:note')['color'] == colors['note']
        assert network.get_node('urn:knot:theme:concepts')['color'] == colors['theme']
        for old, new in zip(before, network.edges, strict=True):
            for key in old.keys() - {'color', 'font'}:
                assert new[key] == old[key], key
            if new.get('navigation'):
                assert new['color'] == colors['navigation']
            elif new.get('organisation'):
                assert new['color']['color'] == colors['theme-accepted']
            else:
                assert new['color'] == colors[new['status'].lower()]
        resources = Resources()
        resources.feed(html)
        assert resources.external == []

    @pytest.mark.integration
    def test_invalid_theme_does_not_overwrite_an_existing_export(self, subtests, tmp_path):
        invalid = [
            {'schema_version': 2},
            {'colors': {'unknown': '#123456'}},
            {'colors': {'accent': '</style><script>alert(1)</script>'}},
            {'colors': {'accent': 'url(https://example.invalid/image)'}},
            {'fonts': {'ui': 'serif; background:red'}},
            {'fonts': {'ui': "'unterminated font"}},
            {'color_scheme': 'auto'},
            {'colors': []},
            {'fonts': None},
            {'unexpected': True},
        ]
        root = tmp_path
        output, theme = root / 'view.html', root / 'theme.json'
        for changes in invalid:
            with subtests.test(changes=changes):
                output.write_text('Existing export')
                theme.write_text(json.dumps({'schema_version': 1, 'name': 'Custom', **changes}))
                with pytest.raises(ValueError, match='(?i)visual theme'):
                    write_view(Network(), output, visual_theme=theme)
                assert output.read_text() == 'Existing export'

    def test_builtin_and_custom_themes_are_independent(self):
        from knot.presentation.styles import load_theme

        matrix, paper = load_theme('matrix'), load_theme('paper')
        assert matrix['colors']['background'] == '#020a02'
        assert paper['color_scheme'] == 'light'
        assert matrix['colors']['background'] != paper['colors']['background']
        paper['colors']['background'] = '#000000'
        assert load_theme('matrix') == matrix
        with pytest.raises(ValueError, match='Cannot read visual theme'):
            load_theme('missing-style')

    @pytest.mark.integration
    def test_bundled_theme_discovery_needs_no_code_registration(self, tmp_path):
        from knot.presentation.styles import load_theme

        root = tmp_path
        (root / 'example.json').write_text(
            json.dumps(
                {
                    'schema_version': 1,
                    'name': 'Example',
                    'colors': {'accent': '#123456'},
                }
            )
        )
        with patch('knot.presentation.styles.THEMES', root):
            assert load_theme('example')['colors']['accent'] == '#123456'

    @pytest.mark.integration
    def test_view_command_uses_external_theme_and_preserves_dataset(self, tmp_path):
        from knot.interfaces.note_cli import main

        root = tmp_path / 'data'
        create_note(root, 'A synthetic concept.', title='Concept')
        before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
        theme = tmp_path / 'theme.json'
        theme.write_text(
            json.dumps(
                {
                    'schema_version': 1,
                    'name': 'Example',
                    'colors': {'background': '#abcdef'},
                }
            )
        )
        output = tmp_path / 'view.html'
        with patch('sys.stdout', new=io.StringIO()):
            main(
                [
                    'view',
                    '--no-open',
                    '--data-root',
                    str(root),
                    '--visual-theme',
                    str(theme),
                    '--output',
                    str(output),
                ]
            )
        assert '--background: #abcdef;' in output.read_text()
        assert before == {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}


class TestKnowledgeTheme:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.base = tmp_path
        self.root = self.base / 'data'
        self.saved = create_note(self.root, 'An existing note.')
        self.env = {
            **os.environ,
            'KNOT_CONFIG': str(self.base / 'config.json'),
            'PYTHONPATH': str(PROJECT / 'src'),
            'PYTHONDONTWRITEBYTECODE': '1',
        }
        self.env.pop('KNOT_DATA_ROOT', None)
        self.cli('dataset', 'use', str(self.root))

    def cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, '-m', 'knot.interfaces.note_cli', *args],
            cwd=self.base,
            env=self.env,
            capture_output=True,
            text=True,
        )
        assert (result.returncode == 0) == ok, result.stderr
        assert 'Traceback' not in result.stderr
        return result

    @pytest.mark.integration
    def test_add_is_repeatable_and_available_to_note_navigation(self):
        arguments = (
            'themes',
            'add',
            'concepts',
            '--label',
            'Concepts',
            '--description',
            'Ideas and mental models.',
            '--keyword',
            'concept',
        )
        self.cli(*arguments)
        catalogue = self.root / 'organisation/catalogue.json'
        before = catalogue.read_bytes()
        self.cli(*arguments)
        assert catalogue.read_bytes() == before
        definitions = json.loads(self.cli('themes', 'list').stdout)
        assert definitions[0]['id'] == 'concepts'
        navigation = self.base / 'navigation.json'
        navigation.write_text(
            json.dumps(
                {
                    'themes': [{'id': 'concepts', 'label': 'Concepts'}],
                    'links': [],
                    'declarations': [],
                }
            )
        )
        body = self.base / 'note.md'
        body.write_text('A useful concept.')
        saved = json.loads(self.cli('add', str(body), '--navigation', str(navigation)).stdout)
        assert read_note(self.root, saved['note'])['navigation']['themes'][0]['id'] == 'concepts'
        assert read_note(self.root, self.saved['note'])['revision'] == self.saved['revision']

    @pytest.mark.integration
    def test_import_is_atomic_and_preserves_existing_catalogue_fields(self):
        path = self.root / 'organisation/catalogue.json'
        path.parent.mkdir()
        existing = {
            'themes': [{'id': 'existing', 'label': 'Existing', 'keywords': []}],
            'entity_types': {'Person': ['Example']},
            'overrides': {},
            'entity_type_overrides': {'urn:example:one': ['Person']},
        }
        path.write_text(json.dumps(existing))
        reviews = path.with_name('theme-reviews.json')
        reviews.write_text('Preserve existing review bytes')
        pack = self.base / 'themes.json'
        pack.write_text(
            json.dumps(
                [
                    {'id': 'concepts', 'label': 'Concepts', 'keywords': []},
                    {'id': 'existing', 'label': 'Different meaning', 'keywords': []},
                ]
            )
        )
        before = path.read_bytes()
        self.cli('themes', 'import', str(pack), ok=False)
        assert path.read_bytes() == before
        pack.write_text(json.dumps([{'id': 'concepts', 'label': 'Concepts', 'keywords': []}]))
        self.cli('themes', 'import', str(pack))
        actual = json.loads(path.read_bytes())
        assert {k: v for k, v in actual.items() if k != 'themes'} == {
            k: v for k, v in existing.items() if k != 'themes'
        }
        assert [t['id'] for t in actual['themes']] == ['existing', 'concepts']
        assert reviews.read_text() == 'Preserve existing review bytes'

    @pytest.mark.integration
    def test_invalid_definitions_do_not_create_a_catalogue(self, subtests):
        for definition in (
            {'id': '../escape', 'label': 'Invalid'},
            {'id': 'valid', 'label': ' '},
            {'id': 'valid', 'label': 'Valid', 'keywords': 'not a list'},
            {'id': 'valid', 'label': 'Valid', 'include_frameworks': 'yes'},
            {'id': 'valid', 'label': 'Valid', 'description': []},
        ):
            with subtests.test(definition=definition):
                pack = self.base / 'themes.json'
                pack.write_text(json.dumps([definition]))
                self.cli('themes', 'import', str(pack), ok=False)
                assert not (self.root / 'organisation/catalogue.json').exists()

    @pytest.mark.integration
    def test_keyword_theme_rebuild_preserves_assertions_and_review_status(self):

        from knot.graph.knowledge import entries, rebuild
        from knot.graph.query import load_store
        from knot.reviewing.state import fingerprint

        root = self.base / 'other-dataset'
        write_account_fixture(root)
        store = load_store(root / 'graph')
        before = {r['id']: (r['status'], fingerprint(store, r['id'])) for r in entries(store)}
        sources = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
        self.cli(
            '--data-root',
            str(root),
            'themes',
            'add',
            'concepts',
            '--label',
            'Concepts',
            '--keyword',
            'rollout',
        )
        rebuild(root)
        store = load_store(root / 'graph')
        themed = entries(store, themes=['concepts'])
        assert themed
        assert before == {
            r['id']: (r['status'], fingerprint(store, r['id'])) for r in entries(store)
        }
        assert all(r['themes'][0]['status'] == 'Unreviewed' for r in themed)
        assert all(p.read_bytes() == body for p, body in sources.items())
        assert not (self.root / 'organisation/catalogue.json').exists()

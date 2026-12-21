from __future__ import annotations

import json
import shutil
import subprocess
from html import escape
from pathlib import Path
from unittest.mock import patch

import pytest

from knot.curating.provenance import source_pin
from knot.writing.notes import create_note, save_note
from knot.writing.themes import add_themes


@pytest.mark.integration
class TestLibrary:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path, request):
        self.root = tmp_path / 'data'
        # Storage/projection tests do not require the optional converter. Its real
        # sandbox and output are exercised separately below and in browser tests.
        renderer = patch(
            'knot.presentation.library_snapshot.render_markup',
            side_effect=lambda body, format: '<pre>' + escape(body) + '</pre>',
        )
        renderer.start()
        request.addfinalizer(renderer.stop)

    def snapshot(self):
        from knot.presentation.library import build_snapshot

        return build_snapshot(self.root)

    def example_builder(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            'example_data', Path(__file__).resolve().parents[1] / 'scripts/example_data.py'
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.build_examples

    def test_isolated_notes_overlapping_themes_and_backlinks_share_identity(self):
        add_themes(
            self.root,
            [
                {'id': name, 'label': name.title(), 'keywords': []}
                for name in ('learning', 'projects')
            ],
        )
        isolated = create_note(self.root, 'An isolated question.')
        linked = create_note(
            self.root,
            '# A thought\n\nRead both ways.',
            title='A thought',
            navigation={
                'themes': [{'id': n, 'label': n.title()} for n in ('learning', 'projects')],
                'links': [{'note': isolated['note'], 'reason': 'An open question.'}],
                'declarations': [],
            },
        )
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        snapshot = self.snapshot()
        assert set(snapshot['notes']) == {isolated['note'], linked['note']}
        assert snapshot['notes'][isolated['note']]['title'] == 'Untitled note'
        assert len(snapshot['notes'][linked['note']]['navigation']['themes']) == 2
        assert len(snapshot['relations']) == 1
        assert snapshot['relations'][0]['to'] == isolated['note']
        assert snapshot['relations'][0]['kind'] == 'link'
        assert snapshot['bodies'][linked['body_sha256']]['text'] == linked['body']
        assert before == {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_history_embeds_current_and_cited_bodies_and_preserves_authors(self):
        old = create_note(self.root, 'Original evidence.', title='Account', author='Source author')
        middle = save_note(
            self.root, old['note'], 'Intermediate wording.', expected=old['revision']
        )
        current = save_note(self.root, old['note'], 'Current wording.', expected=middle['revision'])
        curated = create_note(
            self.root,
            'The account reports evidence.',
            title='Restatement',
            author='Curator',
            agent='Test',
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'One account only.',
                'sources': [source_pin(self.root, old['revision'], old['body'], 0)],
            },
        )
        snapshot = self.snapshot()
        assert snapshot['notes'][old['note']]['revision'] == current['revision']
        assert snapshot['notes'][curated['note']]['author'] == 'Curator'
        assert snapshot['sources'][old['revision']]['author'] == 'Source author'
        assert old['body_sha256'] in snapshot['bodies']
        assert middle['body_sha256'] not in snapshot['bodies']
        assert len(snapshot['notes'][old['note']]['history']) == 3

    def test_failed_or_concurrent_export_preserves_previous_artifact(self, tmp_path):
        from knot.presentation.library import export_library

        create_note(self.root, 'Saved text.')
        output = tmp_path / 'library.html'
        output.write_text('Previous valid export')
        with patch('knot.presentation.library.input_signature', side_effect=['before', 'after']):
            with pytest.raises(ValueError, match='changed'):
                export_library(self.root, output)
        assert output.read_text() == 'Previous valid export'

    def test_corrupt_evidence_blocks_export(self):
        note = create_note(self.root, 'Evidence.')
        (self.root / note['body_path']).write_text('Tampered')
        with pytest.raises(ValueError, match='evidence hash'):
            self.snapshot()

    def test_associated_entity_uses_verified_preferred_name_without_claims(self):
        entity = 'urn:knot:entity:00000000-0000-4000-8000-000000000121'
        note = create_note(
            self.root,
            'Specific project name.',
            navigation={
                'themes': [],
                'links': [],
                'declarations': [
                    {
                        'id': entity,
                        'label': 'Old heading',
                        'type': 'Project',
                        'quote': 'Specific project name',
                        'offset': 0,
                    }
                ],
            },
        )
        path = self.root / 'curation/entity-labels.json'
        path.parent.mkdir()
        path.write_text(
            json.dumps(
                {
                    'schema_version': 1,
                    'profiles': [
                        {
                            'entity': entity,
                            'preferred_label': 'Specific project name',
                            'aliases': ['Old heading'],
                            'agent': 'Test',
                            'reason': 'Source-supported display name.',
                            'sources': [
                                source_pin(self.root, note['revision'], 'Specific project name', 0)
                            ],
                        }
                    ],
                }
            )
        )
        snapshot = self.snapshot()
        assert snapshot['entities'][entity]['title'] == 'Specific project name'
        assert 'Old heading' in snapshot['entities'][entity]['aliases']

    def test_examples_supply_verified_claims_history_and_no_source_mutations(self):
        build_examples = self.example_builder()
        ids = build_examples(self.root)
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        snapshot = self.snapshot()
        assert len(snapshot['claims']) >= 8
        assert len(snapshot['notes']) >= 8
        assert len(snapshot['entities']) >= 6
        predicates = {c['predicate'].rsplit(':', 1)[-1] for c in snapshot['claims'].values()}
        assert {'dependsOn', 'decisionAbout', 'workedOn', 'madeDecision'} <= predicates
        isolated = ids['isolated']
        assert not any(isolated in (r['from'], r['to']) for r in snapshot['relations'])
        reached = {ids['project']}
        while True:
            expanded = reached | {
                endpoint
                for r in snapshot['relations']
                if r['from'] in reached or r['to'] in reached
                for endpoint in (r['from'], r['to'])
            }
            if expanded == reached:
                break
            reached = expanded
        assert reached == (set(snapshot['notes']) | set(snapshot['entities'])) - {isolated}
        assert {c['status'] for c in snapshot['claims'].values()} == {'Accepted', 'Unreviewed'}
        assert 'urn:knot:assertion:example-suggestion' in snapshot['historical_claims']
        assert 'urn:knot:assertion:example-suggestion' not in snapshot['claims']
        assert ids['cited_revision'] in snapshot['sources']
        assert before == {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with pytest.raises(ValueError, match='empty'):
            build_examples(self.root)

    def test_reviewed_identity_has_one_entity_and_retains_historical_endpoints(self):
        from knot.graph.rdf import VOCAB, Dataset

        ids = self.example_builder()(self.root)
        canonical = 'urn:knot:entity:00000000-0000-4000-8000-000000000103'
        mapping = Dataset()
        mapping.add('urn:identity:example', VOCAB + 'sourceEntity', ids['project'])
        mapping.add('urn:identity:example', VOCAB + 'entity', canonical)
        mapping.add('urn:identity:example', VOCAB + 'reviewStatus', VOCAB + 'Accepted')
        (self.root / 'graph/identity.trig').write_text(mapping.text())
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        snapshot = self.snapshot()
        assert canonical in snapshot['entities']
        assert ids['concept'] in snapshot['entities']
        assert ids['project'] not in snapshot['entities']
        assert snapshot['notes'][ids['garden']]['entities'] == [canonical]
        historical = snapshot['historical_claims']['urn:knot:assertion:example-suggestion']
        assert historical['subject'] == ids['project']
        assert historical['display_subject'] == canonical
        assert before == {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_export_is_self_contained_and_does_not_bootstrap_a_network(self, tmp_path):
        from knot.presentation.library import export_library

        note = create_note(
            self.root,
            '</script><script>window.injected=true</script> KNOT_NOTICES KNOT_DATA /* GRAPH_FILTERS */',
        )
        output = tmp_path / 'library.html'
        snapshot = export_library(self.root, output)
        html = output.read_text()
        payload = html.split('<script id="library-data" type="application/json">')[1].split(
            '</script>'
        )[0]
        assert json.loads(payload)['notes'][note['note']]['revision'] == note['revision']
        assert '</script>' not in payload
        assert json.loads(payload)['bodies'][note['body_sha256']]['text'] == note['body']
        assert 'Content-Security-Policy' in html
        assert '<script src=' not in html
        assert snapshot['manifest']['boundary'] == 'owner-local; all included content is disclosed'

    def test_export_reuses_bodies_but_refreshes_map_priorities_by_stable_id(self, tmp_path):
        from knot.presentation.library import export_library
        from knot.writing.graph_priorities import save_priority

        ids = self.example_builder()(self.root)
        output = tmp_path / 'map.html'
        before = export_library(self.root, output, reuse=True)
        choices = {ids['isolated']: 'landmark', ids['project']: 'important'}
        for record, value in {**choices, 'urn:example:absent': 'normal'}.items():
            save_priority(self.root, record=record, value=value, expected='default')
        save_priority(self.root, record=None, value=True, expected=False)
        with patch('knot.presentation.library_snapshot.render_markup') as render:
            after = export_library(self.root, output, reuse=True)
            render.assert_not_called()
        assert after['manifest']['fingerprint'] != before['manifest']['fingerprint']
        assert after['graph_priorities'] == {'automatic': True, 'records': choices}
        for key in before.keys() - {'manifest', 'graph_priorities'}:
            assert before[key] == after[key]
        html = output.read_text()
        assert 'urn:example:absent' not in html
        assert 'graph-priority' not in html
        assert 'Save priority' not in html
        note = after['notes'][ids['isolated']]
        save_note(
            self.root, ids['isolated'], 'Revised text.', title='New name', expected=note['revision']
        )
        assert self.snapshot()['graph_priorities'] == after['graph_priorities']

    def test_initial_record_is_verified_export_metadata(self, tmp_path):
        from knot.presentation.library import export_library

        note = create_note(self.root, 'A synthetic starting record.')
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        output = tmp_path / 'library.html'
        model = export_library(self.root, output, initial_record=note['note'])
        assert model['initial_record'] == note['note']
        html = output.read_bytes()
        with pytest.raises(ValueError, match='Initial record'):
            export_library(self.root, output, initial_record='urn:example:missing')
        assert output.read_bytes() == html
        assert before == {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}


class TestLibraryRuntime:
    @pytest.mark.integration
    @pytest.mark.skipif(not shutil.which('node'), reason='Library model checks require Node.js')
    def test_library_navigation_and_focused_graph_model(self):
        subprocess.run(
            ['node', str(Path(__file__).resolve().parents[1] / 'scripts/test_library.cjs')],
            check=True,
            capture_output=True,
            text=True,
        )

    def test_missing_converter_has_an_actionable_error(self):
        from knot.presentation.markup import render_markup

        with patch('knot.presentation.markup.shutil.which', return_value=None):
            with pytest.raises(ValueError, match='Install Pandoc separately'):
                render_markup('Example note', 'markdown')


@pytest.mark.integration
@pytest.mark.skipif(
    not shutil.which('pandoc'), reason='Pandoc is needed for rich rendering integration'
)
class TestMarkup:
    def test_markdown_and_org_render_readably(self, subtests):
        from knot.presentation.markup import render_markup

        for fmt, body in [
            ('markdown', '# Heading\n\n**Strong**\n\n- One\n- Two'),
            ('org', '* Heading\n\n*Strong*\n\n- One\n- Two'),
        ]:
            with subtests.test(format=fmt):
                html = render_markup(body, fmt)
                assert '<h1' in html
                assert '<strong>Strong</strong>' in html
                assert '<li>' in html

    def test_hostile_markup_cannot_embed_resources_or_executable_html(self):
        from knot.presentation.markup import render_markup

        body = '<script>alert(1)</script>\n\n![image](https://example.invalid/pixel)\n\n[bad](javascript:alert%281%29)\n\n[good](https://example.org)'
        html = render_markup(body, 'markdown')
        assert '<script' not in html
        assert '<img' not in html
        assert 'href="javascript:' not in html
        assert 'href="https://example.org"' in html

    def test_org_includes_cannot_read_files(self, tmp_path):
        from knot.presentation.markup import render_markup

        secret = tmp_path / 'secret.txt'
        secret.write_text('UNIQUE_FILE_CONTENT_NOT_AUTHORISED')
        html = render_markup(f'* Heading\n#+INCLUDE: "{secret}"\n', 'org')
        assert 'UNIQUE_FILE_CONTENT_NOT_AUTHORISED' not in html

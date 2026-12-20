from __future__ import annotations

import io
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from pyvis.network import Network
from viewer_fixture import Resources, write_account_fixture

from knot.visualise import add_claim, add_note_navigation, add_themes, main, open_view, write_view


class TestVisualise:
    def test_note_entities_and_associated_notes_have_distinct_shapes(self):
        network = Network(directed=True)
        network.add_node('entity-note', role='entity')
        network.add_node('subject', role='entity')
        network.add_edge('subject', 'entity-note', id='claim')
        notes = {
            id: {
                'title': id,
                'body': 'Saved writing',
                'kind': None,
                'entities': [],
                'revision': 'revision:' + id,
                'navigation': {'themes': [], 'links': []},
            }
            for id in ('entity-note', 'associated-note')
        }
        add_note_navigation(network, {'notes': notes, 'entities': {}}, {})
        assert network.get_node('entity-note')['shape'] == 'ellipse'
        assert network.get_node('associated-note')['shape'] == 'box'
        assert (
            network.get_node('entity-note')['color'] != network.get_node('associated-note')['color']
        )
        assert len(network.edges) == 1

    @pytest.mark.skipif(not shutil.which('node'), reason='Viewer logic tests require Node.js')
    @pytest.mark.integration
    def test_live_filter_semantics(self):
        subprocess.run(
            ['node', str(Path(__file__).resolve().parents[1] / 'scripts/test_viewer.cjs')],
            check=True,
            capture_output=True,
            text=True,
        )

    def test_wsl_opens_windows_path_with_default_application(self):
        with (
            patch(
                'knot.presentation.browser.platform.release', return_value='microsoft-standard-WSL2'
            ),
            patch('knot.presentation.browser.shutil.which', return_value='/bin/powershell.exe'),
            patch(
                'knot.presentation.browser.subprocess.check_output',
                return_value='\\\\wsl.localhost\\Ubuntu\\graph.html\n',
            ),
            patch('knot.presentation.browser.subprocess.run') as run,
        ):
            open_view(Path('/tmp/graph.html'))
            assert '-EncodedCommand' in run.call_args.args[0]
            assert run.call_args.kwargs['check']

    def test_native_browser_failure_is_reported(self):
        with (
            patch('knot.presentation.browser.platform.release', return_value='Linux'),
            patch('knot.presentation.browser.webbrowser.open', return_value=False),
        ):
            with pytest.raises(RuntimeError, match='browser'):
                open_view(Path('/tmp/graph.html'))

    def claim(self, **changes):
        return {
            'id': 'claim:1',
            'source': 'person:1',
            'target': 'project:1',
            'subject': 'Person',
            'object': 'Atlas',
            'relation': 'workedOn',
            'status': 'Unreviewed',
            'origin': 'Inferred',
            'quote': '<img src=x onerror=alert(1)>',
            'snapshot': 'sources/note.org',
            'rationale': 'Possible connection',
            **changes,
        }

    def test_status_evidence_and_distinct_occurrences(self):
        network = Network(directed=True)
        add_claim(network, self.claim())
        add_claim(network, self.claim(id='claim:2', status='Accepted', origin='Explicit'))
        assert len(network.nodes) == 2
        assert len(network.edges) == 2
        assert network.edges[0]['dashes']
        assert not network.edges[1]['dashes']
        assert network.edges[0]['color'] != network.edges[1]['color']
        assert '&lt;img' in network.edges[0]['title']

    def test_filter_and_inspector_metadata_preserves_evidence(self):
        network = Network(directed=True)
        add_claim(
            network,
            self.claim(
                source_types=['Person'],
                target_types=['Project'],
                theme_ids=['learning'],
                kind='Question',
                evidence=[{'quote': 'Unanswered?', 'snapshot': 'sources/note.org'}],
            ),
        )
        assert network.nodes[0]['entityTypes'] == ['Person']
        edge = network.edges[0]
        assert edge['themeIds'] == ['learning']
        assert edge['status'] == 'Unreviewed'
        assert edge['detail']['kind'] == 'Question'
        assert edge['detail']['evidence'][0]['quote'] == 'Unanswered?'

    def test_literal_is_an_evidence_bearing_attribute_not_a_graph_entity(self):
        network = Network(directed=True)
        claim = self.claim(
            object='18',
            target='literal:claim:1',
            literal=True,
            literal_value='18',
            relation='eventCount',
            object_datatype='http://www.w3.org/2001/XMLSchema#integer',
            source_aliases=['Original project name'],
        )
        add_claim(network, claim)
        assert [n['id'] for n in network.nodes] == ['person:1']
        assert network.edges == []
        attribute = network.nodes[0]['attributes'][0]
        assert attribute['id'] == 'claim:1'
        assert attribute['detail']['literal_value'] == '18'
        assert attribute['detail']['object_datatype'] == claim['object_datatype']
        assert attribute['detail']['evidence'][0]['quote'] == claim['quote']
        assert attribute['status'] == 'Unreviewed'
        assert network.nodes[0]['aliases'] == ['Original project name']

    def test_numeric_named_referent_remains_an_entity(self):
        network = Network(directed=True)
        add_claim(network, self.claim(object='1984', target='urn:book:1984'))
        assert len(network.nodes) == 2
        assert network.nodes[1]['label'] == '1984'
        assert len(network.edges) == 1

    @pytest.mark.integration
    def test_export_has_no_external_resources(self, tmp_path):
        network = Network(directed=True, cdn_resources='in_line', select_menu=True)
        add_claim(network, self.claim())
        path = tmp_path / 'graph.html'
        write_view(network, path)
        html = path.read_text()
        parser = Resources()
        parser.feed(html)
        assert parser.external == []
        assert 'vis.Network' in html

    @pytest.mark.integration
    def test_account_catalogue_export_preserves_claims_values_and_qualifications(self, tmp_path):
        root = tmp_path
        groups = write_account_fixture(root)
        original = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
        output = root / 'accounts.html'
        with (
            patch(
                'sys.argv',
                [
                    'visualise',
                    '--graph',
                    str(root / 'graph'),
                    '--output',
                    str(output),
                    '--visual-theme',
                    'matrix',
                ],
            ),
            patch('knot.visualise.write_view', wraps=write_view) as export,
            patch('sys.stdout', new=io.StringIO()),
        ):
            main()
        network = export.call_args.args[0]
        assert len(network.nodes) == 2
        assert len(network.edges) == 2
        claims = {edge['id']: edge for edge in network.edges}
        first = claims['urn:assertion:first']
        expected = [
            {k: group[k] for k in ('id', 'relationship', 'qualification', 'reviewer')}
            for group in groups
        ]
        assert first['detail']['evidence_accounts'] == expected
        assert claims['urn:assertion:retelling']['detail']['evidence_accounts'] == expected[:1]
        assert first['status'] == 'Accepted'
        assert first['origin'] == 'Explicit'
        assert (
            first['detail']['evidence'][0]['quote']
            == 'Alex reported 18 events in the Orion rollout.'
        )
        attribute = network.get_node('urn:outcome:orion')['attributes'][0]
        assert attribute['detail']['evidence_accounts'] == expected[1:]
        assert attribute['detail']['literal_value'] == '18'
        assert attribute['status'] == 'Unreviewed'
        assert '_evidence_account_spans' not in json.dumps(network.edges + network.nodes)
        assert '<script>window.accountInjected=true</script>' not in output.read_text()
        for path, body in original.items():
            assert path.read_bytes() == body

    @pytest.mark.integration
    def test_invalid_account_pin_prevents_viewer_export(self, tmp_path):
        root = tmp_path
        groups = write_account_fixture(root)
        groups[0]['sources'][0]['quote'] = 'Invented source wording'
        (root / 'curation/evidence-accounts.json').write_text(
            json.dumps(dict(schema_version=1, groups=groups))
        )
        output = root / 'accounts.html'
        with (
            patch(
                'sys.argv',
                [
                    'visualise',
                    '--graph',
                    str(root / 'graph'),
                    '--output',
                    str(output),
                    '--visual-theme',
                    'matrix',
                ],
            ),
            patch('sys.stderr', new=io.StringIO()) as error,
            pytest.raises(SystemExit) as failed,
        ):
            main()
        assert failed.value.code == 2
        assert 'quotation' in error.getvalue()
        assert not output.exists()

    @pytest.mark.integration
    def test_theme_links_are_separate_from_semantic_claims(self, tmp_path):
        network = Network(directed=True, cdn_resources='in_line')
        add_claim(network, self.claim())
        records = [
            {
                'subject': {'id': 'person:1'},
                'object': {'id': 'project:1'},
                'themes': [{'id': 'learning', 'label': 'Learning'}],
            }
        ]
        add_themes(network, records + records)
        assert len(network.edges) == 3
        links = [e for e in network.edges if e.get('organisation')]
        assert len(links) == 2
        assert all('not a factual relationship' in e['title'] for e in links)
        output = tmp_path / 'graph.html'
        write_view(network, output)
        assert '002 ENTITIES / 001 CLAIMS / 1 THEMES' in output.read_text()

    def test_theme_link_keeps_mixed_membership_statuses_visible(self):
        network = Network(directed=True)
        add_claim(network, self.claim())
        records = [
            {
                'id': aid,
                'subject': {'id': 'person:1'},
                'object': {'id': 'project:1'},
                'themes': [{'id': 'learning', 'label': 'Learning', 'status': status}],
            }
            for aid, status in [('one', 'Accepted'), ('two', 'Unreviewed')]
        ]
        add_themes(network, records)
        for edge in network.edges[1:]:
            assert 'Accepted (1)' in edge['title']
            assert 'Unreviewed (1)' in edge['title']

"""Shared source text can have several independently rendered representations."""

from __future__ import annotations

import json
import os
from unittest.mock import patch

import pytest

from knot.evidence.revisions import read_revision
from knot.graph import note_projection
from knot.presentation.library_snapshot import build_snapshot, input_signature
from knot.shared.storage import digest
from knot.writing.notes import create_note, save_note


@pytest.mark.integration
class TestRenderedBodies:
    def test_same_text_reuses_only_the_matching_format(self, tmp_path):
        body = '* Trial\r\n'
        original = create_note(tmp_path, body, format='markdown')
        create_note(tmp_path, body, format='org')
        create_note(tmp_path, body, format='org')
        key = original['body_sha256']
        cached = {key: {'text': body, 'html': {'markdown': '<p>* Trial</p>'}}}

        with patch(
            'knot.presentation.library_snapshot.render_markup', return_value='<h1>Trial</h1>'
        ) as render:
            snapshot = build_snapshot(tmp_path, previous_bodies=cached)

        render.assert_called_once_with(body, 'org')
        assert len(snapshot['notes']) == 3
        assert snapshot['bodies'] == {
            key: {
                'text': body,
                'html': {'markdown': '<p>* Trial</p>', 'org': '<h1>Trial</h1>'},
            },
        }
        assert cached[key]['html'] == {'markdown': '<p>* Trial</p>'}

    def test_text_client_gets_verified_text_without_conversion(self, tmp_path):
        note = create_note(tmp_path, 'Café\r\n', format='org')
        with patch('knot.presentation.library_snapshot.render_markup') as render:
            model = build_snapshot(tmp_path, render_html=False)
        render.assert_not_called()
        assert model['notes'][note['note']]['revision'] == note['revision']
        assert model['bodies'][note['body_sha256']] == {'text': 'Café\r\n', 'html': {}}
        (tmp_path / note['body_path']).write_bytes(b'changed')
        with pytest.raises(ValueError, match='hash mismatch'):
            build_snapshot(tmp_path, render_html=False)


@pytest.mark.integration
class TestSnapshotInputs:
    def test_signature_uses_original_path_order_and_exact_bytes(self, tmp_path):
        paths = ['notes/a/z', 'notes/a.json', 'sources/ø/file', 'reviews/events/b']
        for name in paths + ['notes/.lock', 'views/ignored']:
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'first\r\n')
        expected = digest(
            json.dumps(
                [
                    (name, digest(b'first\r\n'))
                    for name in sorted(paths, key=lambda path: path.split('/'))
                ]
            ).encode()
        )
        assert input_signature(tmp_path) == expected
        (tmp_path / 'sources/ø/file').write_bytes(b'other\r\n')
        changed = input_signature(tmp_path)
        assert changed != expected
        (tmp_path / 'notes/a/z').rename(tmp_path / 'notes/a/b')
        assert input_signature(tmp_path) != changed

    @pytest.mark.parametrize('name', ['link', 'bad.lock'])
    def test_disallow_directory_redirects_and_dangling_links(self, tmp_path, name):
        path = tmp_path / 'notes/nested'
        path.mkdir(parents=True)
        (path / name).symlink_to(tmp_path if name == 'link' else tmp_path / 'missing')
        with pytest.raises(ValueError, match='Unsafe dataset path'):
            input_signature(tmp_path)

    def test_regular_file_replaced_by_fifo_during_walk(self, tmp_path):
        path = tmp_path / 'notes' / 'example.md'
        path.parent.mkdir()
        path.write_text('test')
        open_file = os.open

        def replace(name, flags, **kwargs):
            if name == path.name:
                path.unlink()
                os.mkfifo(path)
                assert flags & os.O_NONBLOCK
            return open_file(name, flags, **kwargs)

        with (
            patch('os.open', replace),
            pytest.raises(ValueError, match='changed during fingerprinting'),
        ):
            input_signature(tmp_path)

    def test_history_validated_once_per_snapshot_and_never_across_snapshots(self, tmp_path):
        first = create_note(tmp_path, 'Old text')
        key = first['note']
        latest = save_note(tmp_path, key, 'Today', expected=first['revision'])
        with (
            patch.object(
                note_projection, 'read_history', wraps=note_projection.read_history
            ) as history,
            patch('knot.writing.sources.read_revision', wraps=read_revision) as reopen,
        ):
            result = build_snapshot(tmp_path, render_html=False)
        assert history.call_count == 1
        reopen.assert_not_called()
        assert [row['revision'] for row in result['notes'][key]['history']] == [
            first['revision'],
            latest['revision'],
        ]
        assert first['body_sha256'] not in result['bodies']
        (tmp_path / first['body_path']).write_bytes(b'Tampered')
        with pytest.raises(ValueError, match='hash mismatch'):
            build_snapshot(tmp_path, render_html=False)


@pytest.mark.integration
class TestSharedProjection:
    def test_rebuild_shares_the_single_replay_and_native_projection(self, tmp_path):
        from retrieval_fixture import ROUTE, SOURCE_WORK, WORK, make_fixture

        from knot.graph.assertions import GraphInputs
        from knot.reviewing.writer import decide
        from knot.writing.sources import add_note_sources

        make_fixture(tmp_path)
        note = create_note(tmp_path, 'A field report')
        decide(tmp_path, ROUTE, 'accept', reviewer='Owner', reason='Read the report')
        with (
            patch.object(
                GraphInputs, 'load', autospec=True, side_effect=GraphInputs.load
            ) as replay,
            patch(
                'knot.presentation.library_snapshot.add_note_sources', wraps=add_note_sources
            ) as project,
        ):
            model = build_snapshot(tmp_path, render_html=False)
        assert model['claims'][ROUTE]['subject']['id'] == WORK
        assert model['historical_claims'][ROUTE]['subject'] == SOURCE_WORK
        assert model['historical_claims'][ROUTE]['evidence'] == model['claims'][ROUTE]['evidence']
        assert model['notes'][note['note']]['revision'] == note['revision']
        assert replay.call_count == project.call_count == 1

    def test_standalone_snapshot_rejects_a_change_during_source_resolution(
        self, tmp_path, monkeypatch
    ):
        from retrieval_fixture import ROUTE, make_fixture

        from knot.evidence.reader import EvidenceReader
        from knot.reviewing.writer import decide
        from knot.shared.generation import DatasetChanged

        make_fixture(tmp_path)
        original = EvidenceReader.citation

        def change(reader, eid):
            monkeypatch.setattr(EvidenceReader, 'citation', original)
            decision = original(reader, eid)
            decide(tmp_path, ROUTE, 'accept', reviewer='Example owner', reason='Read the report')
            return decision

        monkeypatch.setattr(EvidenceReader, 'citation', change)
        with pytest.raises(DatasetChanged, match='retry'):
            build_snapshot(tmp_path, render_html=False)
        assert build_snapshot(tmp_path, render_html=False)['claims'][ROUTE]['status'] == 'Accepted'

    def test_full_hash_survives_empty_and_multibuffer_inputs_with_equal_metadata(self, tmp_path):
        folder = tmp_path / 'sources'
        folder.mkdir()
        path = folder / 'report'
        old = b'word' * 250000
        path.write_bytes(old)
        (folder / 'empty').touch()
        expected = digest(
            json.dumps([('sources/empty', digest(b'')), ('sources/report', digest(old))]).encode()
        )
        assert input_signature(tmp_path) == expected
        stamp = path.stat().st_mtime_ns
        path.write_bytes(old[:-1] + b'!')
        os.utime(path, ns=(stamp, stamp))
        assert input_signature(tmp_path) != expected

    def test_head_reuse_cannot_bypass_selection_or_launder_a_stale_registry(self, tmp_path):
        from pyoxigraph import Store

        from knot.interfaces.access import AccessScope
        from knot.writing.sources import add_note_sources

        saved = create_note(tmp_path, 'Owner input')
        heads = {saved['revision']: {**saved, 'body': None}}
        store = Store()
        for options in ({'scope': AccessScope(revisions=())}, {'note_revision': saved['revision']}):
            with pytest.raises(ValueError, match='full owner'):
                add_note_sources(tmp_path, store, store, {}, verified_heads=heads, **options)
        forged = {saved['revision']: {**heads[saved['revision']], 'title': 'Other title'}}
        with pytest.raises(ValueError, match='heads changed'):
            add_note_sources(tmp_path, store, store, {}, verified_heads=forged)
        save_note(tmp_path, saved['note'], 'New revision', expected=saved['revision'])
        with pytest.raises(ValueError, match='heads changed'):
            add_note_sources(tmp_path, store, store, {}, verified_heads=heads)
        assert len(store) == 0

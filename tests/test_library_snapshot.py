"""Shared source text can have several independently rendered representations."""

from __future__ import annotations

import json
import os
from unittest.mock import patch

import pytest

from knot.presentation.library_snapshot import build_snapshot, input_signature
from knot.shared.storage import digest
from knot.writing import notes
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
        with patch.object(notes, '_history', wraps=notes._history) as history:
            result = build_snapshot(tmp_path, render_html=False)
        assert history.call_count == 1
        assert [row['revision'] for row in result['notes'][key]['history']] == [
            first['revision'],
            latest['revision'],
        ]
        assert first['body_sha256'] not in result['bodies']
        (tmp_path / first['body_path']).write_bytes(b'Tampered')
        with pytest.raises(ValueError, match='hash mismatch'):
            build_snapshot(tmp_path, render_html=False)

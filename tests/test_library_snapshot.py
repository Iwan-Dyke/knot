"""Shared source text can have several independently rendered representations."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from knot.presentation.library_snapshot import build_snapshot
from knot.writing.notes import create_note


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

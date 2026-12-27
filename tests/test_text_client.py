"""Exercise the public owner-local contract without an editor or an HTTP service."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest

from knot.interfaces import text_client as client
from knot.writing.examples import build_examples
from knot.writing.notes import create_note, read_note

pytestmark = pytest.mark.integration


class TestTextClient:
    def test_snapshot_and_minimal_question_input(self, tmp_path):
        build_examples(tmp_path)
        create_note(tmp_path, 'Uncited test text')
        assert client.CONTRACT == 'knot.text/1'
        assert (client.ENGINE_DIRECTORY / 'text_client.js').is_file()
        signature, model = client.snapshot(tmp_path)
        assert signature and client.snapshot(tmp_path, signature) is None
        assert all(not body['html'] for body in model['bodies'].values())
        questions = client.question_input(model)
        assert questions['claims']
        assert 'Uncited test text' not in json.dumps(questions)
        assert '"locator"' not in json.dumps(questions)
        assert str(tmp_path) not in json.dumps(questions)
        assert set(questions['sources']) == {
            pin['revision'] for claim in questions['claims'].values() for pin in claim['evidence']
        }

    def test_incomplete_or_moving_dataset_cannot_be_published(self, tmp_path, monkeypatch):
        with pytest.raises(ValueError, match='dataset'):
            client.snapshot(tmp_path)
        build_examples(tmp_path)
        with monkeypatch.context() as m:
            signatures = iter(('a', 'b'))
            m.setattr(client, 'input_signature', lambda _: next(signatures))
            with pytest.raises(client.Changed):
                client.snapshot(tmp_path)
        monkeypatch.setattr(
            client, 'build_snapshot', lambda *a, **kw: {'manifest': {'schema_version': 2}}
        )
        with pytest.raises(client.Incompatible):
            client.snapshot(tmp_path)

    def test_ordinary_notes_require_the_same_identity_and_observed_head(self, tmp_path):
        build_examples(tmp_path)
        key = f'urn:knot:note:{uuid4()}'
        args = dict(note=key, title='Example', format='markdown', agent='Fixture')
        head = client.create(tmp_path, 'Once', **args)
        assert client.create(tmp_path, 'Once', **args) == head
        with pytest.raises(client.IdentityTaken):
            client.create(tmp_path, 'Twice', **args)
        next_head = client.save(tmp_path, key, 'New', expected=head, agent='Fixture')
        with pytest.raises(client.Conflict) as error:
            client.save(tmp_path, key, 'Lost draft', expected=head, agent='Fixture')
        assert error.value.current['revision'] == next_head
        assert read_note(tmp_path, key)['body'] == 'New'
        with pytest.raises(ValueError, match='dataset'):
            client.create(tmp_path / 'absent', 'Write', **args)
        assert not (tmp_path / 'absent').exists()

    def test_editor_writes_refuse_unreadable_review_history(self, tmp_path):
        saved = create_note(tmp_path, 'Original')
        path = tmp_path / 'reviews/events/bad.trig'
        path.parent.mkdir(parents=True)
        path.write_text('<urn:bad> { }')
        before = (tmp_path / 'notes/registry.json').read_bytes()
        with pytest.raises(ValueError, match='Invalid review event'):
            client.save(
                tmp_path, saved['note'], 'Edit', expected=saved['revision'], agent='Fixture'
            )
        with pytest.raises(ValueError, match='Invalid review event'):
            client.create(
                tmp_path,
                'New',
                note=f'urn:knot:note:{uuid4()}',
                title=None,
                format='markdown',
                agent='Fixture',
            )
        assert (tmp_path / 'notes/registry.json').read_bytes() == before

    def test_an_invalid_head_is_not_a_concurrent_write(self, tmp_path):
        saved = create_note(tmp_path, 'Original')
        with pytest.raises(ValueError, match='Invalid note revision') as error:
            client.save(tmp_path, saved['note'], 'Revision', expected='typo', agent='Fixture')
        assert not isinstance(error.value, client.Conflict)
        assert read_note(tmp_path, saved['note'])['revision'] == saved['revision']

    def test_unlocated_quotes_do_not_imply_shared_evidence(self):
        pin = {'revision': 'first', 'quote': 'Text', 'locator': {}}
        assert client.passage(pin) is None
        pin['locator']['characterOffset'] = 0
        assert client.passage(pin) == ('first', 0, 'Text')
        assert client.passage(pin | {'revision': 'second'}) != client.passage(pin)
        for value in (-1, 1.5, True):
            pin['locator']['characterOffset'] = value
            with pytest.raises(ValueError, match='offset'):
                client.passage(pin)

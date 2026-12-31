"""Explicit owner task lifecycle over verified native notes."""

from uuid import uuid4

import pytest

from knot.interfaces import task_client
from knot.writing.examples import build_examples
from knot.writing.notes import create_note, note_history, read_note, save_note


@pytest.fixture
def setup(tmp_path):
    build_examples(tmp_path)
    source = create_note(
        tmp_path,
        'I will prepare the demonstration.\nMaybe ask about timing.',
        title='Planning message',
    )
    task = dict(
        entity='urn:knot:entity:' + str(uuid4()),
        title='Prepare the demonstration',
        why='Explicit personal commitment',
        kind='commitment',
        source_revision=source['revision'],
        quote='I will prepare the demonstration.',
        character_offset=0,
        agent='Fixture',
    )
    return tmp_path, source, task


def test_create_complete_reopen_and_preserve_source(setup):
    root, source, task = setup
    item = task_client.create_task(root, **task)
    assert item['entity'] == task['entity']
    assert item['page'] is None
    assert item['status'] == 'open'
    assert task_client.create_task(root, **task) == item
    before = task_client.project(root)
    reply = task_client.project(
        root,
        {
            'id': item['id'],
            'revision': item['revision'],
            'expected': before['expected'],
            'command': 'complete',
        },
    )
    assert reply['items'][0]['status'] == 'done'
    assert task_client.project(root) == reply
    assert (
        task_client.project(
            root,
            {
                'id': item['id'],
                'revision': item['revision'],
                'expected': before['expected'],
                'command': 'reopen',
            },
        )['state']
        == 'conflict'
    )
    assert task_client.create_task(root, **task)['status'] == 'done'
    reopened = task_client.project(
        root,
        {
            'id': item['id'],
            'revision': item['revision'],
            'expected': reply['expected'],
            'command': 'reopen',
        },
    )
    assert reopened['items'][0]['status'] == 'open'
    assert read_note(root, source['note']) == source
    assert len(note_history(root, item['note'])) == 1
    assert read_note(root, item['note'])['navigation']['declarations'][0]['type'] == 'Action'
    assert task_client.snapshot(root)['entities'][item['entity']]['types'] == ['Action', 'Task']
    from knot.diagnostics.quality import audit

    quality = audit(root)
    assert not quality['errors']
    assert not any(
        w['code'] == 'missing_entity_name' and w['record'] == item['entity']
        for w in quality['warnings']
    )


def test_optional_completion_explanation_shares_the_decision_revision(setup):
    root, source, task = setup
    item = task_client.create_task(root, **task)
    update = dict(id=item['id'], revision=item['revision'], expected=None, command='complete')
    note = r'Sent the [demo](https://invalid.example) & ticket #42, café ✓ <draft> C:\demo'
    done = task_client.project(root, dict(update, completion_note=note))
    assert done['items'][0]['completion_note'] == note
    assert task_client.project(root) == done
    history = note_history(root, task_client.CHECKLIST)
    assert len(history) == 1
    body = read_note(root, task_client.CHECKLIST)['body']
    assert '- [x] Done' in body and 'Completion' in body
    assert '<draft>' not in body and '[demo](' not in body
    assert task_client.project(root, dict(update, completion_note='Changed'))['state'] == 'conflict'
    reopened = task_client.project(root, dict(update, command='reopen', expected=done['expected']))
    assert 'completion_note' not in reopened['items'][0]
    assert task_client.project(root) == reopened
    assert read_note(root, task_client.CHECKLIST, revision=done['expected'])['body'] == body
    again = task_client.project(root, dict(update, expected=reopened['expected']))
    assert 'completion_note' not in again['items'][0]
    assert read_note(root, source['note']) == source
    assert len(note_history(root, item['note'])) == 1


@pytest.mark.parametrize(
    ('command', 'note'),
    [
        ('focus', 'Wrong place'),
        ('complete', 'x\n- [x] Done'),
        ('complete', 'x\u2028y'),
        ('complete', 'a' * 501),
        ('complete', 42),
        ('complete', 'x\x00y'),
    ],
)
def test_invalid_completion_never_ticks_the_task(setup, command, note):
    root, _, task = setup
    item = task_client.create_task(root, **task)
    before = task_client.project(root)
    with pytest.raises(ValueError, match='completion'):
        task_client.project(
            root,
            dict(
                id=item['id'],
                revision=item['revision'],
                expected=None,
                command=command,
                completion_note=note,
            ),
        )
    assert task_client.project(root) == before


@pytest.mark.parametrize('edit', ['duplicate', 'orphan', 'not-done'])
def test_unrecognised_completion_rows_cannot_be_overwritten(setup, edit):
    root, _, task = setup
    item = task_client.create_task(root, **task)
    update = dict(id=item['id'], revision=item['revision'], expected=None, command='complete')
    done = task_client.project(root, dict(update, completion_note='Checked with the team'))
    note = task_client.CHECKLIST
    body = read_note(root, note)['body']
    line = body.splitlines(keepends=True)[-1]
    malformed = {
        'duplicate': body + line,
        'orphan': body[: body.index('- [x] Done')] + line,
        'not-done': body.replace('- [x] Done', '- [ ] Open'),
    }[edit]
    changed = save_note(root, note, malformed, expected=done['expected'])
    assert task_client.project(root)['state'] == 'invalid_checklist'
    assert task_client.project(root, update)['state'] == 'invalid_checklist'
    assert read_note(root, note)['revision'] == changed['revision']


def test_ordinary_todo_is_not_silently_imported(setup):
    root, _, _ = setup
    create_note(root, '* TODO historical possibility', format='org')
    assert task_client.project(root)['items'] == []


def test_review_and_replay_validation(setup):
    root, _, task = setup
    item = task_client.create_task(root, **(task | {'kind': 'review'}))
    assert item['status'] == 'review'
    before = task_client.project(root)
    with pytest.raises(ValueError, match='Decision not allowed'):
        task_client.project(
            root,
            {
                'id': item['id'],
                'revision': item['revision'],
                'expected': before['expected'],
                'command': 'complete',
            },
        )
    with pytest.raises(ValueError, match='different record'):
        task_client.create_task(root, **task)
    with pytest.raises(ValueError, match='already has a task'):
        task_client.create_task(root, **(task | {'entity': 'urn:knot:entity:' + str(uuid4())}))


def test_task_decision_refuses_intervening_registry_write(setup, monkeypatch):
    root, _, task = setup
    item = task_client.create_task(root, **task)
    before = task_client.project(root)
    real = task_client.create_note

    def race(root, body, **kwargs):
        create_note(root, 'Another note saved during the decision')
        return real(root, body, **kwargs)

    monkeypatch.setattr(task_client, 'create_note', race)
    reply = task_client.project(
        root,
        {
            'id': item['id'],
            'revision': item['revision'],
            'expected': before['expected'],
            'command': 'complete',
        },
    )
    assert reply['state'] == 'conflict'
    assert task_client.project(root)['items'][0]['status'] == 'open'


@pytest.mark.usefixtures('mcp_runtime')
@pytest.mark.integration
@pytest.mark.asyncio
async def test_mcp_task_lifecycle_and_scope(setup):
    import json

    from mcp import Client

    from knot.interfaces.access import AccessScope
    from knot.interfaces.mcp_server import create_server

    root, _, task = setup
    async with Client(
        create_server(root, AccessScope.all(), allow_write=True), cache=None
    ) as client:
        created = await client.call_tool('knot_task_create', task)
        assert not created.is_error
        item = json.loads(created.content[0].text)
        listed = await client.call_tool('knot_tasks', {'entity': item['entity']})
        state = json.loads(listed.content[0].text)
        assert state['items'][0]['status'] == 'open'
        completed = await client.call_tool(
            'knot_task_decide',
            dict(
                id=item['id'],
                revision=item['revision'],
                expected=state['expected'],
                command='complete',
            ),
        )
        assert not completed.is_error
        assert json.loads(completed.content[0].text)['item']['status'] == 'done'
    async with Client(create_server(root, AccessScope.all()), cache=None) as client:
        assert 'knot_task_decide' not in {t.name for t in (await client.list_tools()).tools}
        result = await client.call_tool('knot_tasks', {'entity': task['entity']})
        assert json.loads(result.content[0].text)['items'][0]['status'] == 'done'
    async with Client(create_server(root, AccessScope()), cache=None) as client:
        assert 'knot_tasks' not in {t.name for t in (await client.list_tools()).tools}

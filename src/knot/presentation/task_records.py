"""Verified task projection and the owner decision checklist. Legacy notebook IDs are stable."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from knot.shared.storage import unique_fields
from knot.shared.task_identity import QUALIFICATIONS, task_key, task_note

TASK_MARKER = '<!-- knot-task/1 '

MARKER = '<!-- workbench-action/1 '
KINDS = {
    'commitment': 'Personal commitment',
    'checkbox': 'Unchecked box',
    'follow_up': 'Inferred follow-up',
    'review': 'Needs your judgement',
}
CHECKLIST = 'urn:knot:note:' + str(uuid5(NAMESPACE_URL, 'emacs-workbench/work-agenda/1'))
TITLE = 'Work Agenda decisions'
COMPLETION_NOTE_LIMIT = 500
COMPLETION_PREFIX = '  - Completion · '
HEADER = '# Work Agenda\n\nPriorities and decisions saved in Workbench.\n\n'
PRIORITIES = ('focus', 'next', 'later')
ROW = re.compile(
    r'- \[([ x])\] (Open|Review|Done|Dismissed) · (Focus|Next|Later) · (.+?)'
    r' <!-- ([a-f0-9]{64}) ([0-9T:+.-]+) -->'
)


def identity(document: str, page: str, quote: str) -> str:
    """Stay stable across reordering, ink edits and rephrased action titles."""
    anchor = ' '.join(unicodedata.normalize('NFC', quote).casefold().split())
    return hashlib.sha256(f'{document}:{page}:{anchor}'.encode()).hexdigest()


def text(model: dict[str, Any], record: dict[str, Any]) -> str:
    return model['bodies'][record['body']]['text']


def action(model: dict[str, Any], note: dict[str, Any], body: str) -> dict[str, Any]:
    """Bind the marker to its one verified, publisher-created transcription."""
    description, classification, footer = body.split('\n\n')
    if not footer.startswith(MARKER) or not footer.endswith(' -->'):
        raise ValueError('Unrecognised Work Agenda version')
    meta = json.loads(footer[len(MARKER) : -4], object_pairs_hook=unique_fields)
    doc, page, ink = meta['document'], meta['page'], meta['sha256']
    start, length, number = meta['start'], meta['length'], meta['number']
    kind = meta['kind']
    if not (
        str(UUID(doc)) == doc
        and str(UUID(page)) == page
        and re.fullmatch('[a-f0-9]{64}', ink)
        and all(type(x) is int for x in (start, length, number))
        and start >= 0
        and 0 < length <= 800
        and number > 0
        and classification == f'{KINDS[kind]} · notebook page {number}'
        and 0 < len(description) <= 360
        and description.isprintable()
        and 0 < len(note['title']) <= 160
        and note['title'].isprintable()
        and note['method'] in ('synthesis', 'faithful_restatement')
    ):
        raise ValueError('Invalid Work Agenda action')
    (pin,) = note['sources']
    source = model['sources'][pin['revision']]
    expected = uuid5(NAMESPACE_URL, f'remarkable-knot-intake-v1:{doc}:{page}:{ink}:source')
    transcription = text(model, source)
    if (
        source['note'] != f'urn:knot:note:{expected}'
        or source.get('derivation')
        or source['verification'] != 'NativeNote'
        or pin['sha256'] != source['sha256']
        or pin['text_sha256'] != source['text_sha256']
        or pin['character_offset'] != 0
        or pin['quote'] != transcription
        or start + length > len(transcription)
    ):
        raise ValueError('Mismatched notebook source')
    quote = transcription[start : start + length]
    if not quote.strip():
        raise ValueError('Missing evidence')
    return dict(
        id=identity(doc, page, quote),
        revision=note['revision'],
        title=note['title'],
        created=note['created_at'],
        why=description,
        kind=kind,
        page=number,
        quote=quote,
        source=source['title'],
        source_revision=pin['revision'],
        character_offset=start,
        line=1 + transcription.count('\n', 0, start),
        status='review' if kind == 'review' else 'open',
        priority='next',
        changed=None,
    )


def task_body(title: str, why: str, kind: str, due: str | None) -> str:
    if (
        not 0 < len(title) <= 160
        or not title.isprintable()
        or not title.strip()
        or not 0 < len(why) <= 360
        or not why.isprintable()
        or not why.strip()
        or kind not in ('commitment', 'review')
    ):
        raise ValueError('Invalid task metadata')
    if due is not None:
        from datetime import date

        if not isinstance(due, str) or date.fromisoformat(due).isoformat() != due:
            raise ValueError('Expected ISO due date')
    return (
        title
        + '\n\n'
        + why
        + '\n\n'
        + TASK_MARKER
        + json.dumps({'kind': kind, 'due': due}, separators=(',', ':'), sort_keys=True)
        + ' -->'
    )


def native_task(model: dict[str, Any], note: dict[str, Any], body: str) -> dict[str, Any]:
    """Only explicitly published, source-pinned Task declarations qualify."""
    title, why, footer = body.split('\n\n')
    if not footer.startswith(TASK_MARKER) or not footer.endswith(' -->'):
        raise ValueError('Unsupported task record')
    meta = json.loads(footer[len(TASK_MARKER) : -4], object_pairs_hook=unique_fields)
    if set(meta) != {'kind', 'due'} or task_body(title, why, meta['kind'], meta['due']) != body:
        raise ValueError('Invalid task record')
    (declaration,) = note['navigation']['declarations']
    entity = declaration['id']
    if (
        declaration != {'id': entity, 'label': title, 'type': 'Action', 'quote': title, 'offset': 0}
        or note['id'] != task_note(entity)
        or note['title'] != title
        or note['method'] not in ('synthesis', 'faithful_restatement')
        or note['qualification'] != QUALIFICATIONS[meta['kind']]
    ):
        raise ValueError('Invalid task declaration')
    (pin,) = note['sources']
    source = model['sources'][pin['revision']]
    original = text(model, source)
    quote, start = pin['quote'], pin['character_offset']
    if (
        not quote.strip()
        or len(quote) > 800
        or type(start) is not int
        or start < 0
        or original[start : start + len(quote)] != quote
        or pin['sha256'] != source['sha256']
        or pin['text_sha256'] != source['text_sha256']
        or pin['start_line'] != original.count('\n', 0, start) + 1
    ):
        raise ValueError('Invalid task source pin')
    return dict(
        id=task_key(entity),
        entity=entity,
        note=note['id'],
        revision=note['revision'],
        title=title,
        why=why,
        created=note['created_at'],
        kind=meta['kind'],
        due=meta['due'],
        related_entities=sorted(set(note['entities']) - {entity}),
        source=source['title'],
        page=None,
        quote=quote,
        line=pin['start_line'],
        source_revision=pin['revision'],
        character_offset=start,
        status='review' if meta['kind'] == 'review' else 'open',
        priority='next',
        changed=None,
    )


def actions(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Take explicit native tasks and the latest reading of each legacy span."""
    items = {}
    for note in model['notes'].values():
        if not note.get('method'):
            continue
        body = text(model, note)
        if '\n\n<!-- knot-task/' in body:
            row = native_task(model, note, body)
        elif '\n\n<!-- workbench-action/' in body:
            row = action(model, note, body)
        else:
            continue
        previous = items.get(row['id'])
        if not previous or (row['created'], row['revision']) > (
            previous['created'],
            previous['revision'],
        ):
            items[row['id']] = row
    return items


def _completion(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > COMPLETION_NOTE_LIMIT
        or any(unicodedata.category(c) in ('Cc', 'Cs', 'Zl', 'Zp') for c in value)
    ):
        raise ValueError('Invalid completion note')
    return value


def _literal(value: str) -> str:
    """Keep the owner's words literal in the secondary Markdown checklist."""
    return re.sub(r'([\\`*_\[\]<>!&])', r'\\\1', value)


def restore(model: dict[str, Any], items: dict[str, dict[str, Any]]) -> str | None:
    """Refuse unrecognised checklist edits. Never regenerate over user content."""
    note = model['notes'].get(CHECKLIST)
    if not note:
        return None
    body = text(model, note)
    if (
        note['title'] != TITLE
        or note['format'] != 'markdown'
        or note.get('method')
        or not body.startswith(HEADER)
    ):
        raise ValueError('Unexpected checklist')
    item = None
    for line in body[len(HEADER) :].splitlines():
        if line.startswith(COMPLETION_PREFIX):
            if not item or item['status'] != 'done' or 'completion_note' in item:
                raise ValueError('Unexpected completion note')
            raw = line.removeprefix(COMPLETION_PREFIX)
            item['completion_note'] = _completion(re.sub(r'\\(.)', r'\1', raw))
            continue
        match = ROW.fullmatch(line)
        if not match:
            raise ValueError('Unknown decision')
        tick, status, priority, title, key, changed = match.groups()
        item = items[key]
        if tick != ('x' if status == 'Done' else ' ') or item['changed']:
            raise ValueError('Inconsistent decision')
        if datetime.fromisoformat(changed).tzinfo != timezone.utc:
            raise ValueError('Expected UTC decision time')
        item.update(
            status=status.lower(), priority=priority.lower(), changed=changed, saved_title=title
        )
    if not body[len(HEADER) :] or checklist(items) != body:
        raise ValueError('Unexpected checklist changes')
    return note['revision']


def checklist(items: dict[str, dict[str, Any]]) -> str:
    """Store only decisions, leaving untreated suggestions in their source notes."""
    lines = [HEADER]
    for key in sorted(items):
        row = items[key]
        if row['changed']:
            title = row['saved_title']
            tick = 'x' if row['status'] == 'done' else ' '
            lines.append(
                f'- [{tick}] {row["status"].title()} · {row["priority"].title()} · '
                f'{title} <!-- {key} {row["changed"]} -->\n'
            )
            if 'completion_note' in row:
                lines.append(f'{COMPLETION_PREFIX}{_literal(row["completion_note"])}\n')
    return ''.join(lines)


def decide(row: dict[str, Any], command: str, completion_note: str | None = None) -> bool:
    """The owner alone changes priority or resolves a suggestion."""
    status = row['status']
    if completion_note is not None and command != 'complete':
        raise ValueError('Only complete accepts a completion note')
    if status == 'open' and command in PRIORITIES:
        if row['priority'] == command:
            return False
        row['priority'] = command
    elif command == 'complete' and status == 'open':
        if completion_note is not None:
            row['completion_note'] = _completion(completion_note)
        row['status'] = 'done'
    elif command == 'accept' and status == 'review':
        row['status'] = 'open'
    elif command == 'dismiss' and status in ('review', 'open'):
        row['status'] = 'dismissed'
    elif command == 'reopen' and status in ('done', 'dismissed'):
        row.pop('completion_note', None)
        row['status'] = 'open' if status == 'done' or row['kind'] != 'review' else 'review'
    else:
        raise ValueError('Decision not allowed')
    row['changed'] = datetime.now(timezone.utc).isoformat(timespec='microseconds')
    row['saved_title'] = _literal(row['title'])
    return True

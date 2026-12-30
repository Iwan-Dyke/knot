"""Owner-local, versioned task API. No scoped grants are widened by this adapter."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from knot.curating.provenance import source_pin
from knot.presentation.library_snapshot import build_snapshot
from knot.presentation.task_records import (
    CHECKLIST,
    TITLE,
    actions,
    checklist,
    decide,
    restore,
    task_body,
)
from knot.shared.datasets import resolve_data_root
from knot.shared.generation import read_generation
from knot.shared.task_identity import QUALIFICATIONS, task_key, task_note
from knot.writing.datasets import is_dataset
from knot.writing.notes import (
    NoteExists,
    StaleRevision,
    create_note,
    read_note,
    registry_token,
    save_note,
)

CONTRACT = 'knot.tasks/1'


def _check(root: Path) -> None:
    if (
        not isinstance(root, Path)
        or not root.is_absolute()
        or root != resolve_data_root(root)
        or not is_dataset(root)
    ):
        raise ValueError('Missing or redirected dataset')


def snapshot(root: Path) -> dict[str, Any]:
    _check(root)
    with read_generation(root):
        model = build_snapshot(root, render_html=False)
        return {**model, 'task_registry_token': registry_token(root)}


def project(root: Path, update: dict[str, Any] | None = None) -> dict[str, Any]:
    """Load every task and preserve the existing single decision head.

    The caller must have owner-local access. Updates require both displayed
    revisions; source records never change when a task is ticked.
    """
    return _project(root, snapshot(root), update)


def _project(
    root: Path, model: dict[str, Any], update: dict[str, Any] | None = None
) -> dict[str, Any]:
    try:
        items = actions(model)
    except (AttributeError, KeyError, TypeError, ValueError):
        return {'state': 'invalid_evidence', 'error': 'Check source-backed tasks'}
    try:
        revision = restore(model, items)
    except (KeyError, TypeError, ValueError):
        return {'state': 'invalid_checklist', 'error': 'Check task decisions in KNOT'}
    if update is not None:
        row = items.get(update['id'])
        if not row or update['revision'] != row['revision'] or update['expected'] != revision:
            return {'state': 'conflict'}
        if decide(row, update['command']):
            body = checklist(items)
            origin = dict(
                agent='KNOT Task client',
                reason='Owner task decision',
                review_safe=True,
                expected_registry=model['task_registry_token'],
            )
            try:
                if revision:
                    revision = save_note(root, CHECKLIST, body, expected=revision, **origin)[
                        'revision'
                    ]
                else:
                    revision = create_note(
                        root, body, note_id=CHECKLIST, format='markdown', title=TITLE, **origin
                    )['revision']
            except (NoteExists, StaleRevision):
                return {'state': 'conflict'}
    for row in items.values():
        row.pop('saved_title', None)
    return {'state': 'agenda', 'expected': revision, 'items': list(items.values())}


def create_task(
    root: Path,
    *,
    entity: str,
    title: str,
    why: str,
    kind: str,
    source_revision: str,
    quote: str,
    character_offset: int,
    agent: str,
    related_entities: list[str] | None = None,
    due: str | None = None,
) -> dict[str, Any]:
    """Publish a specific task from an exact evidence span.

    The caller chooses a stable entity ID once and retains it on retry.
    'commitment' is explicitly owned; 'review' requires an owner's choice.
    This creates a curated record, not an accepted substantive assertion.
    """
    _check(root)
    note = task_note(entity)
    body = task_body(title, why, kind, due)
    if not agent or not isinstance(agent, str) or len(quote) > 800:
        raise ValueError('Task requires attributable, bounded evidence')
    pin = source_pin(root, source_revision, quote, character_offset)
    navigation = {
        'themes': [],
        'links': [],
        'declarations': [
            {'id': entity, 'type': 'Action', 'label': title, 'quote': title, 'offset': 0}
        ],
    }
    derivation = {
        'method': 'synthesis',
        'qualification': QUALIFICATIONS[kind],
        'sources': [pin],
    }
    related = sorted(set(related_entities or []))
    model = snapshot(root)
    current = _project(root, model)
    if current['state'] != 'agenda':
        raise ValueError('Resolve the invalid task projection before creating tasks')
    existing = next((row for row in current['items'] if row['id'] == task_key(entity)), None)
    if existing:
        saved = read_note(root, note)
        if (
            saved['body'] != body
            or saved.get('derivation') != derivation
            or saved.get('navigation') != navigation
            or saved['agent'] != agent
            or sorted(saved['entities']) != related
        ):
            raise ValueError('Task identifier belongs to a different record')
        return existing
    # Refuse a duplicate of the same exact source span. Different spans or
    # similar titles require judgement, not a label-based identity merge.
    if any(
        row.get('source_revision') == source_revision
        and row['quote'] == quote
        and row.get('character_offset') == character_offset
        for row in current['items']
    ):
        raise ValueError('Source span already has a task; inspect and reuse its identity')
    create_note(
        root,
        body,
        note_id=note,
        title=title,
        author=agent,
        agent=agent,
        reason='Create source-backed task',
        navigation=navigation,
        derivation=derivation,
        entities=related,
        review_safe=True,
        expected_registry=model['task_registry_token'],
    )
    result = project(root)
    if result['state'] != 'agenda':
        raise ValueError('Task was saved but projection failed; inspect before retrying')
    return next(row for row in result['items'] if row['id'] == task_key(entity))

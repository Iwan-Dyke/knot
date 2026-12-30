"""Stable native identities and explicit task typing without a new file schema."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

QUALIFICATIONS = {
    'commitment': 'Task: explicit commitment',
    'review': 'Task: proposed follow-up',
}


def task_note(entity: str) -> str:
    """Recognise the dedicated task-note identity, distinct from the entity."""
    if not entity.startswith('urn:knot:entity:'):
        raise ValueError('Invalid task entity ID')
    suffix = entity.removeprefix('urn:knot:entity:')
    if str(UUID(suffix)) != suffix:
        raise ValueError('Invalid task entity ID')
    return 'urn:knot:note:' + str(uuid5(NAMESPACE_URL, 'knot-task/1:' + entity))


def task_key(entity: str) -> str:
    return hashlib.sha256(task_note(entity).encode()).hexdigest()


def declares_task(saved: Mapping[str, Any], entity: Mapping[str, Any]) -> bool:
    """New readers project an explicit task as a subtype of its stored Action.

    The identity and qualification are explicit publication metadata; arbitrary
    Action notes, plain TODO headings and uncurated prose cannot qualify.
    """
    return (
        entity['type'] == 'Action'
        and saved['note'] == task_note(entity['id'])
        and saved['title'] == entity['label']
        and (saved.get('derivation') or {}).get('qualification') in QUALIFICATIONS.values()
    )

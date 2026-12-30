"""Owner-only decisions on the pending items and evidence in a served Library snapshot."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from knot.graph.knowledge import Record, rebuild
from knot.graph.review_order import review_token
from knot.presentation.library_review import approved_history
from knot.presentation.library_snapshot import Snapshot, input_signature, signature_after_append
from knot.reviewing.identities import decide_identity
from knot.reviewing.writer import ApprovalSession, decide
from knot.shared.storage import managed_path


class ReviewConflict(ValueError):
    """The displayed evidence is no longer current."""


def _changes(data: Record) -> dict[str, str]:
    required = {'kind', 'target', 'action', 'reviewer', 'reason', 'expected'}
    if (
        not isinstance(data, dict)
        or not required <= data.keys()
        or any(not isinstance(data[key], str) or not data[key].strip() for key in required)
    ):
        raise ValueError('Select a pending item and provide a reviewer and reason')
    if data['kind'] not in ('claim', 'identity') or data['action'] not in (
        'accept',
        'reject',
        'correct',
    ):
        raise ValueError('Unknown review kind or action')
    if len(data['reviewer']) > 200 or len(data['reason']) > 4000:
        raise ValueError('Use up to 200 characters for the reviewer and 4000 for the reason')
    correcting = data['action'] == 'correct'
    if set(data) != (required | {'change'} if correcting else required):
        raise ValueError('Unexpected or missing review fields')
    change = data.get('change', {})
    if (
        not isinstance(change, dict)
        or (correcting and not change)
        or any(not isinstance(value, str) or not value.strip() for value in change.values())
    ):
        raise ValueError('Supply the changed fields as nonempty text')
    return change


def _replacement(model: Snapshot, claim: Record, change: dict[str, str]) -> Record:
    """Construct the replacement from verified inputs. Never take labels or pins from HTTP."""
    obj = claim['object']
    original = {
        'subject': claim['subject']['id'],
        'predicate': claim['predicate'],
        'rationale': claim['rationale'],
        **({'value': obj['value']} if obj['literal'] else {'object': obj['id']}),
    }
    if change.keys() - original.keys():
        raise ValueError('Only the records, relationship, value and rationale can be changed')
    changed = {k: v for k, v in change.items() if original[k] != v}
    if not changed:
        raise ValueError('Change at least one field before saving a correction')
    result: Record = {key: changed.get(key, original[key]) for key in ('predicate', 'rationale')}
    for end in ('subject', 'object'):
        item = claim[end]
        if end in changed:
            key = changed[end]
            record = model['entities'].get(key) or model['notes'].get(key)
            if not record:
                raise ValueError('Choose an existing record in this Library')
            result[end] = key
            result[end + '_label'] = record['title']
        else:
            # Display aliases and accepted identities must not rewrite an unchanged endpoint.
            result[end] = item.get('original_id', item['id'])
            result[end + '_label'] = item.get('original_label', item['label'])
    if obj['literal']:
        result['object_is_literal'] = True
        result['object'] = changed.get('value', obj['value'])
        if 'value' in changed:
            result['object_label'] = changed['value']
        if obj['language']:
            result['object_language'] = obj['language']
        else:
            result['object_datatype'] = obj['datatype']
    return result


def review(
    root: Path, model: Snapshot, data: dict[str, Any], *, session: ApprovalSession | None = None
) -> Record:
    """Commit one explicit decision. Return a receipt separately from the next snapshot."""
    receipt = _decide(root, model, data, session)
    # Organisation fingerprints depend on the active triples, not claim acceptance.
    # Never start a new catalogue or undo/retry a committed review on rebuild failure.
    if (data['kind'], data['action']) in {
        ('claim', 'reject'),
        ('claim', 'correct'),
        ('identity', 'accept'),
    }:
        try:
            if managed_path(root, 'organisation/generated.json').is_file():
                rebuild(root)
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, SyntaxError):
            receipt['organisation'] = 'stale'
    return receipt


def _decide(
    root: Path, model: Snapshot, data: dict[str, Any], session: ApprovalSession | None
) -> Record:
    changes = _changes(data)
    target, action = data['target'], data['action']
    reviewer, reason = data['reviewer'].strip(), data['reason'].strip()
    expected = data['expected']
    conflict = 'The dataset changed. Refresh and inspect the evidence again.'
    if expected != model['manifest']['fingerprint']:
        raise ReviewConflict(conflict)

    def check_current() -> None:
        if expected != input_signature(root):
            raise ReviewConflict(conflict)

    if data['kind'] == 'identity':
        proposal = model.get('identity_proposals', {}).get(target)
        if not proposal or not proposal['claims']:
            raise ValueError('Choose a pending identity match with source evidence')
        entity = changes.get('entity')
        if changes and (set(changes) != {'entity'} or entity not in model['entities']):
            raise ValueError('Select an existing entity as the new match')
        return decide_identity(
            root,
            target,
            action,
            reviewer=reviewer,
            reason=reason,
            entity=entity,
            check_current=check_current,
        )

    check_current()
    claim = model['claims'].get(target)
    if (
        not claim
        or claim['status'] != 'Unreviewed'
        or claim['lifecycle'] != 'Active'
        or not claim['evidence']
    ):
        raise ValueError('Choose a pending relationship with source evidence')
    previous = review_token(
        {e['id'] for e in model['reviews']}, {e['previous'] for e in model['reviews']}
    )
    if action != 'accept' or not model['manifest'].get('fingerprint_covers_sources'):
        session = None
    elif session is None:
        session = ApprovalSession(root, expected)
    elif session.version != expected:
        raise ReviewConflict(conflict)
    try:
        event = decide(
            root,
            target,
            action,
            reviewer=reviewer,
            reason=reason,
            replacement=_replacement(model, claim, changes) if changes else None,
            expected_frontier=previous,
            check_current=check_current,
            session=session,
        )
    except ValueError as error:
        if str(error).startswith('Review state changed'):
            raise ReviewConflict(str(error)) from error
        raise
    receipt: Record = {
        key: event[key] for key in ('id', 'action', 'replacement_id') if key in event
    }
    if session is not None and session.appended:
        # The event is already committed. If the view can no longer be advanced
        # from this single append, return the receipt and let the client refresh.
        try:
            current = signature_after_append(root, expected, *session.appended)
        except (OSError, ValueError):
            current = None
        if current:
            session.version = current
            receipt['approval'] = {
                'event': event,
                'historical': approved_history(claim),
                'manifest': {
                    **model['manifest'],
                    'fingerprint': current,
                    'generated_at': datetime.now(timezone.utc).isoformat(),
                },
            }
    return receipt

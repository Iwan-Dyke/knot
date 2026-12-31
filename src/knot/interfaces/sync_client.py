"""Explicit owner-local synchronisation. Never select a dataset, branch or remote."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from knot.evidence.note_schema import revision_hash
from knot.evidence.revisions import read_registry, read_revision
from knot.writing import sync
from knot.writing.datasets import require_existing_dataset

CONTRACT = 'knot.sync/1'
MESSAGE = 'Update KNOT dataset'


def _note_titles(plan: sync.PushPlan) -> list[str]:
    """Name changed heads from verified manifests. Never load a note body here."""
    files = set(plan.staged).union(plan.proposal[1])
    if not any(name.startswith('notes/revisions/') for name in files):
        return []
    root = plan.git.root
    titles = []
    for note, revision in read_registry(root)['notes'].items():
        if f'notes/revisions/{revision_hash(revision)}.json' in files:
            head = read_revision(root, note, revision, verify_body=False)
            titles.append(head['title'] or 'Untitled note')
    return sorted(titles)


def _review(plan: sync.PushPlan) -> dict[str, str | list[str]]:
    git = plan.git
    # Keep paths and remotes out of diagnostics. A fresh process re-derives the
    # whole proposal, including dirty file versions, before staging anything.
    titles = _note_titles(plan)
    scope = [
        str(git.root),
        plan.remote,
        plan.push_url,
        plan.destination,
        plan.branch,
        plan.tip,
        git('rev-parse', '@{upstream}'),
        plan.staged,
        plan.proposal,
        plan.changes,
        plan.pending,
        titles,
        MESSAGE,
    ]
    token = hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    return {
        'state': 'sync_review',
        'remote': plan.remote,
        'branch': plan.destination.removeprefix('refs/heads/'),
        'notes': titles,
        'pending': plan.pending,
        'changes': plan.changes,
        'message': MESSAGE,
        'token': token,
    }


def preview(root: Path) -> dict[str, str | list[str]]:
    """Read only local Git state, including pending commits outside Agenda."""
    try:
        require_existing_dataset(root)
        plan = sync.prepare_push(root, standalone_only=True)
        if not plan.changes and not plan.pending:
            return {'state': 'sync_clean'}
        return _review(plan)
    except sync.MissingUpstream:
        return {'state': 'sync_setup'}
    except (ValueError, OSError):
        return {'state': 'sync_failed'}


def push(root: Path, expected: str) -> dict[str, str]:
    """Publish exactly the reviewed changes and pending commits, or refuse."""
    try:
        require_existing_dataset(root)
        plan = sync.prepare_push(root, standalone_only=True)
        if not (plan.changes or plan.pending) or _review(plan)['token'] != expected:
            return {'state': 'sync_changed'}
        sync.publish(plan, MESSAGE, quiet=True)
        return {'state': 'sync_pushed'}
    except sync.MissingUpstream:
        return {'state': 'sync_setup'}
    except (ValueError, OSError):
        return {'state': 'sync_failed'}


def pull(root: Path) -> dict[str, str]:
    """Clean fast-forward only. Never stash or reconcile on the owner's behalf."""
    try:
        require_existing_dataset(root)
        sync.refresh(root, standalone_only=True, quiet=True)
        return {'state': 'sync_pulled'}
    except sync.MissingUpstream:
        return {'state': 'sync_setup'}
    except sync.LocalChanges:
        return {'state': 'sync_dirty'}
    except (ValueError, OSError):
        return {'state': 'sync_failed'}

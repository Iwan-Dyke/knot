"""Refresh and publish through the owner's existing Git setup."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from knot.shared.generation import Version, file_version
from knot.shared.publication import dataset_lock, require_published
from knot.shared.storage import DATASET_DIRECTORIES, validate_dataset_paths
from knot.writing.datasets import TRANSIENTS, is_dataset
from knot.writing.git import Git


def _repository(data_root: str | Path) -> tuple[Git, str, str, str, bool]:
    data_root = validate_dataset_paths(data_root)
    require_published(data_root)

    git = Git(data_root)
    root = Path(git('rev-parse', '--show-toplevel')).resolve()
    standalone = data_root == root and is_dataset(root)
    if not standalone and data_root != root / 'data':
        raise ValueError(
            'Git synchronisation requires a dataset repository root or its data/ directory'
        )
    prefix = '' if standalone else 'data/'
    branch = git('symbolic-ref', '--quiet', '--short', 'HEAD')
    try:
        git('rev-parse', '--verify', '@{upstream}')
        tracking = True
    except ValueError:
        tracking = False
    try:
        remote = git('config', '--get', f'branch.{branch}.remote')
        destination = git('config', '--get', f'branch.{branch}.merge')
    except ValueError as exc:
        if standalone and git('remote').splitlines() == ['origin'] and not tracking:
            remote, destination = 'origin', f'refs/heads/{branch}'
        else:
            raise ValueError(
                'Configure a Git upstream for this branch before synchronising'
            ) from exc
    if remote == '.' or not destination.startswith('refs/heads/'):
        raise ValueError('Git synchronisation requires an upstream branch on a remote')
    return git, remote, destination, prefix, tracking


def _clean(git: Git) -> None:
    changes = git('status', '--porcelain', '--untracked-files=all')
    if changes:
        raise ValueError(
            'Refresh stopped: uncommitted changes exist. Commit your work first '
            '(knot push handles knowledge data; application edits need a separate commit).'
            f'\n{changes}'
        )


_IMMUTABLE = (
    'reviews/events/',
    'reviews/joins/',
    'reviews/identities/',
    'reviews/explanations/',
    'migration/text/',
    'notes/revisions/',
    'sources/',
)


def protect_commits(git: Git, prefix: str, base: str, tip: str) -> None:
    """Reject rewriting immutable paths on every new commit-parent edge.

    A final tree comparison alone misses temporary deletions and rewrites.
    Inspect all parents, including the second parent of a merge.
    """
    paths = [':(top,literal)' + prefix + name.rstrip('/') for name in _IMMUTABLE]
    for line in git('rev-list', '--parents', f'{base}..{tip}').splitlines():
        commit, *parents = line.split()
        for parent in parents:
            changed = git(
                'diff', '--no-renames', '--name-status', '-z', parent, commit, '--', *paths
            )
            fields = iter(changed.split('\0')[:-1])
            for status, path in zip(fields, fields, strict=True):
                if status != 'A':
                    raise ValueError(f'Commit {commit} would replace immutable history at {path!r}')


def _protect_history(git: Git, prefix: str, local: str, upstream: str) -> None:
    """Only a fast-forward can update this checkout without explicit reconciliation."""
    if git('rev-list', '--max-count=1', f'{upstream}..{local}'):
        return
    immutable = _IMMUTABLE
    protect_commits(git, prefix, local, upstream)
    changed = git(
        'diff',
        '--no-relative',
        '--no-renames',
        '--raw',
        '-z',
        local,
        upstream,
        '--',
    )
    # Without rename detection every raw header is followed by exactly one
    # pathname. NUL delimiters also cover paths with whitespace or newlines.
    fields = iter(changed.split('\0')[:-1])
    check_graph = check_registry = False
    for header, path in zip(fields, fields, strict=True):
        if not path.startswith(prefix):
            continue
        name = path.removeprefix(prefix)
        top = name.partition('/')[0]
        if top == '.local-runtime':
            raise ValueError('Upstream cannot publish local runtime files')
        _, mode, _, _, status = header.split()
        if mode in ('120000', '160000') and top in DATASET_DIRECTORIES:
            raise ValueError(f'Unsafe dataset path in upstream at {path!r}')
        if status != 'A' and name.startswith(immutable):
            raise ValueError(f'Upstream would replace immutable history at {path!r}')
        if name == 'notes/registry.json':
            if status == 'D':
                raise ValueError('Upstream would delete the note registry')
            check_registry = True
        if name.startswith(('graph/', 'reviews/events/', 'reviews/joins/')):
            check_graph = True
    if check_graph or check_registry:
        from knot.writing.reconciliation import check_forward

        check_forward(git, prefix, upstream, graph=check_graph, registry=check_registry)


def refresh(
    data_root: str | Path, *, plan: bool = False, reconcile: tuple[str, str] | None = None
) -> None:
    git, remote, destination, prefix, tracking = _repository(data_root)
    if not tracking:
        raise ValueError(
            'No upstream commits available; use knot push for the initial dataset commit'
        )
    if plan and reconcile is not None:
        raise ValueError('Choose a plan or an explicit pair of commits')
    _clean(git)
    branch = git('symbolic-ref', 'HEAD')
    local = git('rev-parse', 'HEAD')
    print(f'Refreshing from: {remote} {destination}', file=sys.stderr)
    try:
        git('fetch', '--no-tags', '--', remote, destination)
        upstream = git('rev-parse', '--verify', 'FETCH_HEAD^{commit}')
        # Another fetch in this checkout can replace FETCH_HEAD with a different branch.
        if upstream != git('rev-parse', '--verify', '@{upstream}^{commit}'):
            raise ValueError('Fetched commit differs from the configured upstream. Retry refresh.')
        target = upstream
        if plan or reconcile is not None:
            from knot.writing.reconciliation import reconcile as prepare_merge

            if reconcile is not None and reconcile != (local, upstream):
                raise ValueError('Reconciliation plan is stale. Inspect both tips again.')
            details, merge = prepare_merge(git, prefix, (local, upstream), apply=not plan)
            if plan:
                print(json.dumps(details, indent=2))
                return
            assert merge is not None
            target = merge
            if git('ls-remote', '--exit-code', '--', remote, destination).split() != [
                upstream,
                destination,
            ]:
                raise ValueError('Upstream changed. Reconciliation plan is stale.')
        else:
            _protect_history(git, prefix, local, upstream)
        with dataset_lock(git.root, exclusive=True):
            _clean(git)
            if git('symbolic-ref', 'HEAD') != branch or git('rev-parse', 'HEAD') != local:
                raise ValueError('Local branch changed. Refresh plan is stale.')
            result = git('merge', '--ff-only', '--no-autostash', '--no-overwrite-ignore', target)
            validate_dataset_paths(data_root)
    except (ValueError, OSError, SyntaxError, KeyError) as exc:
        raise ValueError(
            f'Refresh failed. Resolve the Git issue before retrying knot refresh.\n{exc}'
        ) from exc
    print(result or 'Refresh complete.')


def _proposal(git: Git, prefix: str, paths: list[str]) -> tuple[str, dict[str, Version]]:
    """Bind the prompt to the branch, exact index entries and dirty file versions."""
    state = git('status', '--porcelain=v2', '--branch', '--untracked-files=all', '-z', '--', *paths)
    # Git can reject ignored paths even when they appear as exclusions in
    # an add pathspec. Enumerate only actual changes, preserving unusual names.
    changed = git(
        'ls-files',
        '--full-name',
        '-z',
        '--modified',
        '--deleted',
        '--others',
        '--exclude-standard',
        '--',
        *paths,
    )
    files = {
        name: file_version(git.root / name.removeprefix(prefix))
        for name in changed.split('\0')
        if name
    }
    return state, files


def push(data_root: str | Path) -> None:
    from knot.interfaces.note_cli import _ask

    git, remote, destination, prefix, tracking = _repository(data_root)
    excluded = tuple(prefix + name for name in TRANSIENTS)
    staged = git('diff', '--cached', '--no-relative', '--name-only', '-z').split('\0')
    if any(
        name
        and (
            not name.startswith(prefix)
            or any(name.startswith(p) if p.endswith('/') else name == p for p in excluded)
        )
        for name in staged
    ):
        raise ValueError('Files outside knowledge data are staged; commit or unstage them first')
    paths = [
        ':(top)' + (prefix.rstrip('/') or '*'),
        *[f':(top,exclude){p.rstrip("/")}' for p in excluded],
    ]
    branch = git('symbolic-ref', '--quiet', '--short', 'HEAD')
    proposal = _proposal(git, prefix, paths)
    changes = git('status', '--short', '--untracked-files=all', '--', *paths)
    if tracking:
        tip = git('rev-parse', 'HEAD')
        pending = git('log', '--oneline', f'@{{upstream}}..{tip}')
    else:
        try:
            tip = git('rev-parse', 'HEAD')
            pending = git('log', '--oneline', tip)
        except ValueError:
            tip = pending = ''
    print(f'Push destination: {remote} {destination}', file=sys.stderr)
    if pending:
        print(f'Pending commits (all will be pushed):\n{pending}', file=sys.stderr)
    if changes:
        print(f'Knowledge changes to commit:\n{changes}', file=sys.stderr)
        message = _ask('Commit message (Enter to cancel):').strip()
        if not message:
            print('Cancelled; nothing staged or committed.', file=sys.stderr)
            return
        with dataset_lock(git.root, exclusive=True):
            index = git('diff', '--cached', '--no-relative', '--name-only', '-z')
            if index.split('\0') != staged or proposal != _proposal(git, prefix, paths):
                raise ValueError('Changes while awaiting confirmation. Inspect and retry.')
            changed_files = proposal[1]
            if changed_files:
                git(
                    'add',
                    '-A',
                    '--pathspec-from-file=-',
                    '--pathspec-file-nul',
                    input=''.join(f':(top,literal){name}\0' for name in changed_files),
                )
            print(git('commit', '-m', message), file=sys.stderr)
            tip = git('rev-parse', 'HEAD')
    elif not pending:
        print('No knowledge changes or pending commits to push.', file=sys.stderr)
        return
    try:
        # A writer advancing the local branch after confirmation stays local.
        if tracking:
            protect_commits(git, prefix, git('rev-parse', '@{upstream}'), tip)
        git('push', '--', remote, f'{tip}:{destination}')
    except ValueError as exc:
        raise ValueError(
            f'Push failed; local commits are retained. Resolve the Git error and retry '
            f'knot push.\n{exc}'
        ) from exc
    if not tracking:
        # Pushing an object ID cannot set branch tracking via --set-upstream.
        upstream = remote + '/' + destination.removeprefix('refs/heads/')
        try:
            git('branch', f'--set-upstream-to={upstream}', '--', branch)
        except ValueError as error:
            raise ValueError(
                'Pushed the commit. Configure branch tracking before refreshing.'
            ) from error
    print('Knowledge committed and pushed.' if changes else 'Pending commits pushed.')

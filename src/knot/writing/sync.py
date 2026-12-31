"""Refresh and publish through the owner's existing Git setup."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from knot.shared.generation import Version, file_version
from knot.shared.publication import dataset_lock, require_published
from knot.shared.storage import DATASET_DIRECTORIES, validate_dataset_paths
from knot.writing import console
from knot.writing.datasets import TRANSIENTS, is_dataset
from knot.writing.git import IMMUTABLE_PATHS, Git, protect_commits


class LocalChanges(ValueError):
    """Refresh would disturb a dirty checkout."""


class MissingUpstream(ValueError):
    """The owner interface only acts on a configured standalone dataset."""


def _repository(
    data_root: str | Path, *, standalone_only: bool = False
) -> tuple[Git, str, str, str, bool]:
    data_root = validate_dataset_paths(data_root)
    require_published(data_root)

    git = Git(data_root)
    if standalone_only and not (data_root / '.git').exists():
        raise MissingUpstream
    root = Path(git('rev-parse', '--show-toplevel')).resolve()
    standalone = data_root == root and is_dataset(root)
    if standalone_only and not standalone:
        raise MissingUpstream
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
    if standalone_only and not tracking:
        raise MissingUpstream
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
    if standalone_only and (
        remote not in git('remote').splitlines()
        or not remote.isprintable()
        or not destination.isprintable()
        or remote.startswith('-')
    ):
        raise MissingUpstream
    if remote == '.' or not destination.startswith('refs/heads/'):
        raise ValueError('Git synchronisation requires an upstream branch on a remote')
    return git, remote, destination, prefix, tracking


def _clean(git: Git) -> None:
    changes = git('status', '--porcelain', '--untracked-files=all')
    if changes:
        raise LocalChanges(
            'Refresh stopped: uncommitted changes exist. Commit your work first '
            '(knot push handles knowledge data; application edits need a separate commit).'
            f'\n{changes}'
        )


def _protect_history(git: Git, prefix: str, local: str, upstream: str) -> None:
    """Only a fast-forward can update this checkout without explicit reconciliation."""
    if git('rev-list', '--max-count=1', f'{upstream}..{local}'):
        return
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
        if status != 'A' and name.startswith(IMMUTABLE_PATHS):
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
    data_root: str | Path,
    *,
    plan: bool = False,
    reconcile: tuple[str, str] | None = None,
    standalone_only: bool = False,
    quiet: bool = False,
) -> None:
    git, remote, destination, prefix, tracking = _repository(
        data_root, standalone_only=standalone_only
    )
    if not tracking:
        raise ValueError(
            'No upstream commits available; use knot push for the initial dataset commit'
        )
    if plan and reconcile is not None:
        raise ValueError('Choose a plan or an explicit pair of commits')
    _clean(git)
    branch = git('symbolic-ref', 'HEAD')
    local = git('rev-parse', 'HEAD')
    if not quiet:
        print(f'Refreshing from: {remote} {destination}', file=sys.stderr)
    try:
        scope = ('--no-recurse-submodules',) if standalone_only else ()
        git('fetch', '--no-tags', *scope, '--', remote, destination)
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
    if not quiet:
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


@dataclass(frozen=True, repr=False)
class PushPlan:
    git: Git
    remote: str
    destination: str
    prefix: str
    tracking: bool
    branch: str
    tip: str
    staged: list[str]
    paths: list[str]
    proposal: tuple[str, dict[str, Version]]
    changes: str
    pending: str
    push_url: str | None


def _single_target(git: Git, remote: str) -> str:
    targets = git('remote', 'get-url', '--push', '--all', remote).splitlines()
    if len(targets) != 1:
        raise MissingUpstream
    return targets[0]


def prepare_push(data_root: str | Path, *, standalone_only: bool = False) -> PushPlan:
    """Collect the identical publication scope for terminal and owner clients."""
    git, remote, destination, prefix, tracking = _repository(
        data_root, standalone_only=standalone_only
    )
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
    changes = git(
        'status',
        '--porcelain' if standalone_only else '--short',
        '--untracked-files=all',
        '--',
        *paths,
    )
    if tracking:
        tip = git('rev-parse', 'HEAD')
        output = (
            ('--no-color', '--no-decorate', '--no-notes', '--no-show-signature')
            if standalone_only
            else ()
        )
        pending = git('log', '--oneline', *output, f'@{{upstream}}..{tip}')
    else:
        try:
            tip = git('rev-parse', 'HEAD')
            pending = git('log', '--oneline', tip)
        except ValueError:
            tip = pending = ''
    return PushPlan(
        git,
        remote,
        destination,
        prefix,
        tracking,
        branch,
        tip,
        staged,
        paths,
        proposal,
        changes,
        pending,
        _single_target(git, remote) if standalone_only else None,
    )


def publish(plan: PushPlan, message: str, *, quiet: bool = False) -> None:
    """Apply only the reviewed plan. A later local commit is never pushed by accident."""
    git, prefix, tip = plan.git, plan.prefix, plan.tip
    remote, destination = plan.remote, plan.destination
    if plan.changes:
        if not message.strip():
            raise ValueError('Expected a commit message')
        with dataset_lock(git.root, exclusive=True):
            index = git('diff', '--cached', '--no-relative', '--name-only', '-z')
            if index.split('\0') != plan.staged or plan.proposal != _proposal(
                git, prefix, plan.paths
            ):
                raise ValueError('Changes while awaiting confirmation. Inspect and retry.')
            changed_files = plan.proposal[1]
            if changed_files:
                git(
                    'add',
                    '-A',
                    '--pathspec-from-file=-',
                    '--pathspec-file-nul',
                    input=''.join(f':(top,literal){name}\0' for name in changed_files),
                )
            result = git('commit', '-m', message)
            if not quiet:
                print(result, file=sys.stderr)
            tip = git('rev-parse', 'HEAD')
    elif not plan.pending:
        return
    try:
        # A writer advancing the local branch after confirmation stays local.
        if plan.tracking:
            protect_commits(git, prefix, git('rev-parse', '@{upstream}'), tip)
        scope = ()
        if plan.push_url is not None:
            if _single_target(git, remote) != plan.push_url:
                raise ValueError('Push destination changed. Review the publication again.')
            scope = ('--no-follow-tags', '--recurse-submodules=no')
        git('push', *scope, '--', remote, f'{tip}:{destination}')
    except ValueError as exc:
        raise ValueError(
            f'Push failed; local commits are retained. Resolve the Git error and retry '
            f'knot push.\n{exc}'
        ) from exc
    if not plan.tracking:
        # Pushing an object ID cannot set branch tracking via --set-upstream.
        upstream = remote + '/' + destination.removeprefix('refs/heads/')
        try:
            git('branch', f'--set-upstream-to={upstream}', '--', plan.branch)
        except ValueError as error:
            raise ValueError(
                'Pushed the commit. Configure branch tracking before refreshing.'
            ) from error
    if not quiet:
        print('Knowledge committed and pushed.' if plan.changes else 'Pending commits pushed.')


def push(data_root: str | Path) -> None:
    plan = prepare_push(data_root)
    print(f'Push destination: {plan.remote} {plan.destination}', file=sys.stderr)
    if plan.pending:
        print(f'Pending commits (all will be pushed):\n{plan.pending}', file=sys.stderr)
    message = ''
    if plan.changes:
        print(f'Knowledge changes to commit:\n{plan.changes}', file=sys.stderr)
        message = console.ask('Commit message (Enter to cancel):').strip()
        if not message:
            print('Cancelled; nothing staged or committed.', file=sys.stderr)
            return
    elif not plan.pending:
        print('No knowledge changes or pending commits to push.', file=sys.stderr)
        return
    publish(plan, message)

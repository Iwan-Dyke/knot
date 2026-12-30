"""Git plumbing for the owner's configured repository and isolated validation trees."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from knot.shared.storage import managed_path


@dataclass(frozen=True)
class Git:
    root: Path

    def __call__(self, *args: str, input: str | None = None, index: Path | None = None) -> str:
        result = subprocess.run(
            ['git', '-C', str(self.root), '-c', 'status.relativePaths=false', *args],
            capture_output=True,
            text=True,
            input=input,
            env={**os.environ, 'GIT_INDEX_FILE': str(index)} if index else None,
        )
        if result.returncode:
            raise ValueError(result.stderr.strip() or result.stdout.strip() or 'Git failed')
        return result.stdout if '-z' in args else result.stdout.strip()

    def tree(self, commit: str, *paths: str) -> dict[str, tuple[str, str]]:
        files = {}
        for entry in self('ls-tree', '--full-tree', '-r', '-z', commit, '--', *paths).split('\0'):
            if entry:
                info, name = entry.split('\t', 1)
                mode, _, oid = info.split()
                files[name] = (mode, oid)
        return files

    def materialise(self, files: dict[str, str], folder: Path) -> None:
        """Use raw blobs. No worktree checkout, hooks, filters or archive substitutions."""
        with subprocess.Popen(
            ['git', '-C', str(self.root), 'cat-file', '--batch'],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as process:
            assert process.stdin is not None and process.stdout is not None
            for name, oid in files.items():
                path = managed_path(folder, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                process.stdin.write(oid.encode() + b'\n')
                process.stdin.flush()
                header = process.stdout.readline().split()
                if len(header) != 3 or header[:2] != [oid.encode(), b'blob']:
                    raise ValueError('Missing Git blob for reconciliation')
                # Replaced files may share an inode with the disposable base tree.
                path.unlink(missing_ok=True)
                with path.open('xb') as stream:
                    remaining = int(header[2])
                    while remaining:
                        chunk = process.stdout.read(min(remaining, 1024 * 1024))
                        if not chunk:
                            raise ValueError('Incomplete Git blob')
                        stream.write(chunk)
                        remaining -= len(chunk)
                if process.stdout.read(1) != b'\n':
                    raise ValueError('Incomplete Git object stream')
            process.stdin.close()
            if process.wait():
                raise ValueError('Git could not read the reconciliation inputs')

    def merge_commit(
        self, index: Path, parents: tuple[str, str], primary: str, overlay: dict[str, str]
    ) -> str:
        """Construct only the validated tree. Never stage, rebase or amend the user's work."""
        self('read-tree', primary, index=index)
        entries = ''.join(f'100644 {oid}\t{name}\0' for name, oid in overlay.items())
        self('update-index', '-z', '--index-info', input=entries, index=index)
        tree = self('write-tree', index=index)
        return self(
            'commit-tree',
            tree,
            '-p',
            parents[0],
            '-p',
            parents[1],
            '-m',
            'Preserve independent KNOT review histories',
        )


IMMUTABLE_PATHS = (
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
    paths = [':(top,literal)' + prefix + name.rstrip('/') for name in IMMUTABLE_PATHS]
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

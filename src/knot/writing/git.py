"""Git plumbing for the owner's configured repository and isolated validation trees."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Git:
    root: Path

    def __call__(self, *args: str, input: str | None = None) -> str:
        result = subprocess.run(
            ['git', '-C', str(self.root), '-c', 'status.relativePaths=false', *args],
            capture_output=True,
            text=True,
            input=input,
        )
        if result.returncode:
            raise ValueError(result.stderr.strip() or result.stdout.strip() or 'Git failed')
        return result.stdout if '-z' in args else result.stdout.strip()

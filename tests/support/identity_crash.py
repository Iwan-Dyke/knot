"""Terminate a disposable identity publication at an actual filesystem boundary."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

from knot.interfaces.library_review import review
from knot.presentation.library_snapshot import build_snapshot, input_signature


def main() -> None:
    root = Path(sys.argv[1])
    boundary = sys.argv[2]
    replace, unlink = os.replace, os.unlink

    def interrupt_replace(source: Path, target: Path) -> None:
        if boundary == 'staged:' + Path(target).name:
            os._exit(73)
        replace(source, target)
        path = Path(target)
        if boundary == path.name or (boundary == 'event' and path.parent.name == 'identities'):
            os._exit(73)

    link = os.link

    def interrupt_link(source: Path, target: Path) -> None:
        if boundary == 'staged:' + ('event' if target.parent.name == 'identities' else target.name):
            os._exit(73)
        link(source, target)
        if boundary == target.name or (boundary == 'event' and target.parent.name == 'identities'):
            os._exit(73)

    def interrupt_unlink(path: Path) -> None:
        unlink(path)
        if boundary == 'cleanup' and Path(path).name == 'identity.json':
            os._exit(73)

    with (
        patch('os.replace', interrupt_replace),
        patch('os.link', interrupt_link),
        patch('os.unlink', interrupt_unlink),
    ):
        if len(sys.argv) > 3:
            from knot.reviewing.publication import recover_identity

            recover_identity(root)
            return
        model = build_snapshot(root, render_html=False)
        model['manifest']['fingerprint'] = input_signature(root)
        review(
            root,
            model,
            {
                'kind': 'identity',
                'action': 'accept',
                'target': next(iter(model['identity_proposals'])),
                'reviewer': 'Example reviewer',
                'reason': 'Confirmed exact source.',
                'expected': model['manifest']['fingerprint'],
            },
        )


if __name__ == '__main__':
    main()

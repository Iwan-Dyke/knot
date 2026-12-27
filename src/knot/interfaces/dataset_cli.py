"""Create, select, clone or recover a local dataset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from knot.shared.datasets import config_path, read_config, resolve_data_root
from knot.writing.datasets import clone, initialise, select


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog='knot dataset', description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('init', 'use'):
        commands.add_parser(name).add_argument('path', type=Path)
    cloning = commands.add_parser('clone')
    cloning.add_argument('url')
    cloning.add_argument('path', type=Path, nargs='?')
    commands.add_parser('show')
    recovery = commands.add_parser(
        'recover-identities',
        help='Finish or undo an interrupted identity publication',
        description='Check the journal and original event before retaining or undoing a decision.',
    )
    recovery.add_argument(
        'path',
        type=Path,
        metavar='PATH',
        help='Explicit dataset directory. Keeps the current selection.',
    )
    args = parser.parse_args(argv)
    try:
        if args.command == 'recover-identities':
            from knot.reviewing.publication import recover_identity

            print(json.dumps({'identity_publication': recover_identity(args.path.expanduser())}))
            return
        if args.command == 'show':
            root = resolve_data_root()
        else:
            read_config()  # Do not modify a dataset if its selection cannot be saved.
            if args.command == 'init':
                root = initialise(args.path)
            elif args.command == 'clone':
                root = clone(args.url, args.path)
            else:
                root = args.path
            root = select(root)
        print(json.dumps({'data_root': str(root), 'config': str(config_path())}))
    except (ValueError, OSError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()

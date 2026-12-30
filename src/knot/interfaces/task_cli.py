"""Create, inspect and resolve explicit KNOT tasks using the selected owner dataset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from knot.interfaces import task_client
from knot.shared.datasets import cli_data_root


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('list', help='List current task states and their evidence')
    create = commands.add_parser('create', help='Create a separately identified task from evidence')
    create.add_argument('--entity', required=True, help='Stable urn:knot:entity: UUID')
    create.add_argument('--title', required=True)
    create.add_argument('--why', required=True)
    create.add_argument('--kind', required=True, choices=('commitment', 'review'))
    create.add_argument('--source-revision', required=True)
    create.add_argument('--quote', required=True)
    create.add_argument('--character-offset', type=int, required=True)
    create.add_argument('--agent', required=True)
    create.add_argument('--related-entity', action='append', default=[])
    create.add_argument('--due')
    decide = commands.add_parser(
        'decide', help='Apply a decision to an observed task and checklist'
    )
    decide.add_argument('id')
    decide.add_argument(
        'decision', choices=('focus', 'next', 'later', 'complete', 'dismiss', 'accept', 'reopen')
    )
    decide.add_argument('--revision', required=True)
    decide.add_argument('--expected', required=True, help='Observed checklist revision or none')
    args = parser.parse_args(argv)
    root = cli_data_root(parser, args.data_root)
    try:
        if args.command == 'list':
            result = task_client.project(root)
        elif args.command == 'create':
            result = task_client.create_task(
                root,
                entity=args.entity,
                title=args.title,
                why=args.why,
                kind=args.kind,
                source_revision=args.source_revision,
                quote=args.quote,
                character_offset=args.character_offset,
                agent=args.agent,
                related_entities=args.related_entity,
                due=args.due,
            )
        else:
            result = task_client.project(
                root,
                {
                    'id': args.id,
                    'command': args.decision,
                    'revision': args.revision,
                    'expected': None if args.expected == 'none' else args.expected,
                },
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, TypeError, OSError, KeyError):
        parser.exit(
            1, 'Task operation failed; inspect the current task and evidence before retrying.\n'
        )
    if result.get('state') not in (None, 'agenda'):
        parser.exit(1)


if __name__ == '__main__':
    main()

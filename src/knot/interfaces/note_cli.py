"""Manage local datasets, capture notes and explore your knowledge."""

from __future__ import annotations

import argparse
import importlib
import json
import shlex
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from knot.interfaces.console import _ask as _ask
from knot.interfaces.console import _wizard
from knot.shared.datasets import cli_data_root
from knot.shared.vocabulary import KINDS
from knot.writing.notes import Note, create_note, list_notes, note_history, read_note, save_note


def _app_hint(result: Mapping[str, Any], data_root: str | Path) -> None:
    if result.get('note') and result.get('revision'):
        command = shlex.join(['knot', 'serve', '--data-root', str(data_root)])
        print(
            f'Choose Refresh in KNOT or start the app for this dataset:\n  {command}',
            file=sys.stderr,
        )


DELEGATES = {
    'task': ('knot.interfaces.task_cli', True, 'Create, list and update source-backed tasks'),
    'answer': (
        'knot.interfaces.answer_cli',
        True,
        'Answer supported questions with checked routing',
    ),
    'explain': (
        'knot.interfaces.explanation_cli',
        True,
        'Prepare, review and reuse decision explanations',
    ),
    'evaluate': ('knot.evaluation.cli', True, 'Evaluate reviewed framework coverage'),
    'serve': (
        'knot.interfaces.library_server',
        True,
        'Start the local web app. Try knot serve example for a demo',
    ),
    'export': (
        'knot.interfaces.export_cli',
        True,
        'Save a read-only HTML snapshot without opening a browser',
    ),
    'theme': ('knot.interfaces.visual_theme_cli', False, 'Choose or create a visual theme'),
    'themes': (
        'knot.interfaces.theme_cli',
        True,
        'List, add or import knowledge theme definitions',
    ),
    'mcp': (
        'knot.interfaces.mcp_server',
        False,
        'Serve MCP; use knot mcp --help for startup options',
    ),
    'dataset': (
        'knot.interfaces.dataset_cli',
        False,
        'Initialise, select, clone or recover a dataset',
    ),
}


def _delegated_command(arguments: list[str]) -> tuple[str, list[str]] | None:
    prefix, routed = [], arguments
    if arguments and arguments[0] == '--data-root' and len(arguments) > 2:
        prefix, routed = arguments[:2], arguments[2:]
    elif arguments and arguments[0].startswith('--data-root='):
        prefix, routed = arguments[:1], arguments[1:]
    if not routed or routed[0] not in DELEGATES:
        return None
    module, accepts_prefix, _ = DELEGATES[routed[0]]
    if prefix and not accepts_prefix:
        return None
    return module, [*prefix, *routed[1:]]


def _refresh(args: argparse.Namespace) -> None:
    from knot.writing.sync import refresh

    refresh(
        args.data_root, plan=args.plan, reconcile=tuple(args.reconcile) if args.reconcile else None
    )


def _push(args: argparse.Namespace) -> None:
    from knot.writing.sync import push

    push(args.data_root)


def _serve_mcp(args: argparse.Namespace) -> None:
    from knot.interfaces.mcp_server import main

    main(['--data-root', str(args.data_root)])


def _agent_task(args: argparse.Namespace) -> None:
    from knot.writing.authoring import agent_task

    print(agent_task(args.data_root, args.note, revision=args.revision), end='')


def _metadata(args: argparse.Namespace, fields: Iterable[str]) -> dict[str, Any]:
    return {key: getattr(args, key) for key in fields if hasattr(args, key)}


def _curate(args: argparse.Namespace) -> dict[str, Any]:
    from knot.interfaces.authoring_cli import run_workflow

    return run_workflow(
        args.data_root, _metadata(args, ('title', 'author', 'kind', 'agent')), curate=True
    )


def _resume(args: argparse.Namespace) -> dict[str, Any] | None:
    from knot.interfaces.authoring_cli import choose_draft, run_workflow

    path = args.draft if args.draft is not None else choose_draft(args.data_root)
    if path is not None:
        return run_workflow(args.data_root, {}, draft_path=path)
    return None


def _write(args: argparse.Namespace) -> Note | dict[str, Any]:
    metadata = _metadata(args, ('format', 'title', 'author', 'kind', 'entities', 'agent', 'reason'))
    for field in ('navigation', 'derivation'):
        path = getattr(args, field)
        if path is not None:
            metadata[field] = json.loads(path.read_bytes())
    if args.file is None and not args.writing_only:
        from knot.interfaces.authoring_cli import run_workflow

        return run_workflow(args.data_root, metadata)
    body: str | bytes
    if args.file is None:
        body = _wizard(metadata)
    elif args.file == '-':
        body = sys.stdin.buffer.read()
    else:
        body = Path(args.file).read_bytes()
    if args.action == 'save':
        return save_note(args.data_root, args.note, body, expected=args.expected, **metadata)
    metadata.setdefault(
        'format', 'org' if args.file and Path(args.file).suffix.lower() == '.org' else 'markdown'
    )
    return create_note(args.data_root, body, **metadata)


def _show(args: argparse.Namespace) -> Note | None:
    result = read_note(args.data_root, args.note, revision=args.revision)
    if args.body_only:
        sys.stdout.buffer.write(result['body'].encode('utf-8'))
        return None
    return result


def _history(args: argparse.Namespace) -> list[Note]:
    return note_history(args.data_root, args.note)


def _list(args: argparse.Namespace) -> list[Note]:
    result = list_notes(args.data_root)
    if args.theme:
        result = [
            n
            for n in result
            if args.theme in {t['id'] for t in n.get('navigation', {}).get('themes', [])}
        ]
    if args.linked_to:
        result = [
            n
            for n in result
            if args.linked_to in {link['note'] for link in n.get('navigation', {}).get('links', [])}
        ]
    return result


HANDLERS = {
    'refresh': _refresh,
    'push': _push,
    'mcp': _serve_mcp,
    'agent-task': _agent_task,
    'curate': _curate,
    'resume': _resume,
    'add': _write,
    'save': _write,
    'show': _show,
    'history': _history,
    'list': _list,
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='knot', description=__doc__, epilog='Run knot COMMAND --help for command options.'
    )
    parser.add_argument('--data-root', type=Path, help='Use this dataset for the command')
    commands = parser.add_subparsers(
        dest='action', required=True, title='commands', metavar='COMMAND'
    )
    for name, (_, _, help_text) in DELEGATES.items():
        commands.add_parser(name, help=help_text)
    commands.add_parser('push', help='Commit knowledge data and push to the configured upstream')
    refresh = commands.add_parser(
        'refresh', help='Fast-forward or explicitly reconcile independent reviews'
    )
    options = refresh.add_mutually_exclusive_group()
    options.add_argument(
        '--plan', action='store_true', help='Validate divergent tips without changing the checkout'
    )
    options.add_argument(
        '--reconcile',
        nargs=2,
        metavar=('LOCAL', 'UPSTREAM'),
        help='Create a local merge for the exact planned commits',
    )
    listing = commands.add_parser('list', help='List verified current note metadata')
    listing.add_argument('--theme')
    listing.add_argument('--linked-to')
    resume = commands.add_parser('resume', help='Review and resume a saved authoring draft')
    resume.add_argument('draft', type=Path, nargs='?', help='Omit to choose from saved drafts')
    curate = commands.add_parser('curate', help='Write a separate curated note from saved sources')
    for field in ('title', 'author'):
        curate.add_argument('--' + field, default=argparse.SUPPRESS)
    curate.add_argument('--kind', choices=sorted(KINDS), default=argparse.SUPPRESS)
    curate.add_argument(
        '--agent', default='knot-cli', help='Actual saving agent (default: knot-cli)'
    )
    task = commands.add_parser('agent-task', help='Print a task for a separately invoked CLI agent')
    task.add_argument('note')
    task.add_argument('--revision')
    for action, help_text in (
        ('show', 'Read a note or a specific revision'),
        ('history', 'List revisions of a note'),
    ):
        command = commands.add_parser(action, help=help_text)
        command.add_argument('note', help='Logical note IRI')
        if action == 'show':
            command.add_argument('--revision', help='Read an exact committed revision IRI')
            command.add_argument('--body-only', action='store_true', help='Write exact body bytes')
    for action, help_text in (
        ('add', 'Create a note interactively, from a file or from stdin'),
        ('save', 'Save a new revision of an existing note'),
    ):
        command = commands.add_parser(action, help=help_text)
        if action == 'add':
            command.add_argument(
                '--writing-only',
                action='store_true',
                help='Capture prose without organisation steps',
            )
        if action == 'save':
            command.add_argument('note', help='Logical note IRI')
            command.add_argument('--expected', required=True, help='Last observed revision IRI')
        command.add_argument(
            'file',
            nargs='?' if action == 'add' else None,
            help='UTF-8 body file, or - for stdin; omit for guided capture',
        )
        command.add_argument('--format', choices=('markdown', 'org'), default=argparse.SUPPRESS)
        for field in ('title', 'author', 'kind'):
            group = command.add_mutually_exclusive_group()
            group.add_argument('--' + field, default=argparse.SUPPRESS)
            if action == 'save':
                group.add_argument(
                    '--clear-' + field,
                    dest=field,
                    action='store_const',
                    const=None,
                    default=argparse.SUPPRESS,
                )
        group = command.add_mutually_exclusive_group()
        group.add_argument('--entity', dest='entities', action='append', default=argparse.SUPPRESS)
        if action == 'save':
            group.add_argument(
                '--clear-entities',
                dest='entities',
                action='store_const',
                const=[],
                default=argparse.SUPPRESS,
            )
        command.add_argument(
            '--navigation', type=Path, help='JSON note themes, links and declarations'
        )
        command.add_argument('--agent', help='Actual saving agent, if known')
        command.add_argument('--reason', help='Reason for this capture or revision')
        command.add_argument(
            '--derivation', type=Path, help='JSON provenance for a separate curated note'
        )
    for action, handler in HANDLERS.items():
        commands.choices[action].set_defaults(handler=handler)
    return parser


def main(argv: list[str] | None = None) -> None:
    arguments = sys.argv[1:] if argv is None else argv
    delegated = _delegated_command(arguments)
    if delegated:
        module, forwarded = delegated
        # Keep optional MCP and viewer dependencies lazy for ordinary note commands.
        return importlib.import_module(module).main(forwarded)
    parser = _parser()
    args = parser.parse_args(arguments or ['--help'])
    if not hasattr(args, 'handler'):
        parser.error(f"Use knot {args.action} --help for this command's options")
    args.data_root = cli_data_root(parser, args.data_root)
    try:
        result = args.handler(args)
        if result is None:
            return
        if args.action != 'show':
            # Capture receipts and history retain provenance without repeating long bodies.
            result = (
                [{key: value for key, value in note.items() if key != 'body'} for note in result]
                if isinstance(result, list)
                else {key: value for key, value in result.items() if key != 'body'}
            )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if args.action in ('add', 'save', 'resume', 'curate'):
            _app_hint(result, args.data_root)
    except (ValueError, OSError, TypeError, KeyError) as error:
        parser.exit(1, f'Notes failed: {error}\n')
    except KeyboardInterrupt:
        parser.exit(
            130,
            '\nInterrupted. A full-workflow draft is retained at the displayed path; resume it before retrying.\n',
        )


if __name__ == '__main__':
    main()

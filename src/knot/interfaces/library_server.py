"""Open the local KNOT app to read and edit notes, explore the graph and save review decisions."""

from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import sys
import threading
from collections.abc import Mapping
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from knot.graph.relationships import RELATIONSHIP_IRIS
from knot.interfaces.library_review import ReviewConflict, review
from knot.presentation.browser import open_url
from knot.presentation.library import render_snapshot
from knot.presentation.library_query import preview
from knot.presentation.library_snapshot import Snapshot, build_snapshot, input_signature
from knot.presentation.markup import render_markup
from knot.presentation.styles import load_theme, selected_theme
from knot.reviewing.writer import ApprovalSession
from knot.shared.datasets import cli_data_root
from knot.shared.generation import DatasetChanged, read_generation
from knot.shared.storage import unique_fields
from knot.writing.graph_priorities import PriorityConflict, save_priority
from knot.writing.navigation import theme_choices, validate_navigation
from knot.writing.notes import NoteExists, StaleRevision, create_note, read_note, save_note

MAX_REQUEST = 1024 * 1024
AGENT = 'knot-library'


class RequestError(ValueError):
    def __init__(self, status: int, message: str, *, current: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.current = current


def _fields(
    data: dict[str, Any], required: set[str], optional: set[str] | frozenset[str] = frozenset()
) -> None:
    if (
        not isinstance(data, dict)
        or not required <= data.keys()
        or data.keys() - required - optional
    ):
        raise RequestError(400, 'Unexpected or missing request fields')
    for key, value in data.items():
        expected = dict if key == 'navigation' else str
        if not isinstance(value, expected) and not (key in {'title', 'author'} and value is None):
            raise RequestError(400, f'{key} must be {"an object" if expected is dict else "text"}')


def _note_id(value: str) -> str:
    prefix = 'urn:knot:note:'
    try:
        if not value.startswith(prefix) or str(UUID(value[len(prefix) :])) != value[len(prefix) :]:
            raise ValueError
    except (ValueError, AttributeError) as error:
        raise RequestError(400, 'Select a logical native note') from error
    return value


def _editable(note: Mapping[str, Any]) -> dict[str, Any]:
    if note.get('derivation') is not None:
        raise RequestError(422, 'Curated notes use the source-backed curation workflow')
    return {
        **{key: note[key] for key in ('note', 'revision', 'title', 'body', 'format', 'author')},
        'navigation': {
            key: (note.get('navigation') or {}).get(key, []) for key in ('links', 'themes')
        },
    }


def _navigation_changes(
    data: dict[str, Any], previous: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    if 'navigation' not in data:
        return {}
    supplied = data['navigation']
    if set(supplied) != {'links', 'themes'}:
        raise RequestError(400, 'Edit note links and theme memberships only')
    old = (previous or {}).get('navigation')
    navigation = {**(old or {'links': [], 'themes': [], 'declarations': []}), **supplied}
    validate_navigation(navigation)
    if any(link['note'] == data['note'] for link in navigation['links']) and not any(
        link['note'] == data['note'] for link in (old or {}).get('links', [])
    ):
        raise ValueError('Choose another note to link')
    # Opening an older unorganised note must not itself upgrade its manifest.
    return {'navigation': navigation} if old is not None or any(navigation.values()) else {}


def _receipt(note: Mapping[str, Any]) -> dict[str, Any]:
    return {key: note[key] for key in ('note', 'revision')}


def _conflict(note: Mapping[str, Any]) -> RequestError:
    return RequestError(
        409, 'This note changed. Your draft has not been saved.', current=_editable(note)
    )


class LibraryServer(ThreadingHTTPServer):
    """One short-lived owner session; never a general filesystem or remote server."""

    daemon_threads = True

    def __init__(
        self,
        root: Path,
        *,
        port: int = 0,
        visual_theme: str = 'matrix',
        demo_project: str | None = None,
        initial_search: str = '',
    ) -> None:
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError('Select a dataset directory')
        self.visual_theme = visual_theme
        self.demo_project = demo_project
        self.initial_search = initial_search
        self.token = secrets.token_urlsafe(32)
        self.base = '/' + self.token + '/'
        # Bound expensive reads independently. A write may itself need a fresh
        # snapshot, so publishing that snapshot can re-enter the writer lock.
        self.lock = threading.RLock()
        self.readers = threading.Lock()
        self.cached: Snapshot | None = None
        self.approvals: ApprovalSession | None = None
        super().__init__(('127.0.0.1', port), LibraryHandler)
        self.origin = f'http://127.0.0.1:{self.server_port}'

    def snapshot(self) -> Snapshot:
        cached = self.cached
        before = input_signature(self.root)
        if (
            cached is not None
            and cached['manifest']['fingerprint_covers_sources']
            and cached['manifest']['fingerprint'] == before
        ):
            return cached
        model = build_snapshot(self.root, previous_bodies=cached['bodies'] if cached else None)
        with self.lock:
            if self.cached is not cached or input_signature(self.root) != before:
                raise RequestError(409, 'Knowledge changed while refreshing. Refresh again.')
            model['manifest']['fingerprint'] = before
            self.approvals = None
            self.cached = model
        return model

    def page(self) -> str:
        """Attach session capabilities only to the page, never to the cached snapshot."""
        authoring: dict[str, Any] = {
            'base': self.base + 'api/',
            'token': self.token,
            'review': {'predicates': sorted(RELATIONSHIP_IRIS)},
        }
        if self.demo_project:
            authoring['demo'] = True
        model: dict[str, Any] = {**self.snapshot(), 'authoring': authoring}
        if self.initial_search:
            model['initial_search'] = self.initial_search
        elif self.demo_project:
            model['initial_record'] = self.demo_project
        return render_snapshot(model, visual_theme=self.visual_theme)

    def priority(self, data: dict[str, Any]) -> dict[str, Any]:
        """Only a record in the served snapshot can receive a saved label preference."""
        if not isinstance(data, dict):
            raise RequestError(400, 'Expected a map setting')
        record = None
        if set(data) == {'automatic', 'expected'}:
            value = data['automatic']
        else:
            _fields(data, {'record', 'priority', 'expected'})
            record = data['record']
            model = self.cached or self.snapshot()
            if record not in model['notes'] and record not in model['entities']:
                raise RequestError(422, 'Select a record in this Library')
            value = data['priority']
        try:
            save_priority(self.root, record=record, value=value, expected=data['expected'])
        except PriorityConflict as error:
            raise RequestError(409, str(error)) from error
        return {'saved': value}

    def review(self, data: dict[str, Any]) -> dict[str, Any]:
        try:
            model = self.cached or self.snapshot()
            session = self.approvals or ApprovalSession(self.root, model['manifest']['fingerprint'])
            self.approvals = None
            receipt = review(self.root, model, data, session=session)
        except ReviewConflict as error:
            raise RequestError(409, str(error)) from error
        if approval := receipt.get('approval'):
            target = approval['event']['target']
            # In-flight responses retain the complete earlier version, including
            # the original claim and history. Do not duplicate source bodies.
            self.cached = {
                **model,
                'claims': {
                    **model['claims'],
                    target: {**model['claims'][target], 'status': 'Accepted'},
                },
                'relations': [
                    {**edge, 'status': 'Accepted'}
                    if edge['kind'] == 'claim' and edge['id'] == target
                    else edge
                    for edge in model['relations']
                ],
                'reviews': [*model['reviews'], approval['event']],
                'historical_claims': {**model['historical_claims'], target: approval['historical']},
                'manifest': approval['manifest'],
            }
            self.approvals = session
        return receipt

    def query(self, data: dict[str, Any]) -> dict[str, Any]:
        """Read the same local RDF projection as just query, against the displayed version."""
        _fields(data, {'query', 'expected'})
        # Matching content hashes alone miss a temporary overlay read by the worker.
        with read_generation(self.root):
            if data['expected'] != input_signature(self.root):
                raise RequestError(409, 'The dataset changed. Refresh before running this query.')
            result = preview(self.root, data['query'])
            if data['expected'] != input_signature(self.root):
                raise RequestError(409, 'The dataset changed during the query. Refresh and retry.')
            return result

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        _fields(data, {'note', 'body', 'format'}, {'title', 'author', 'navigation'})
        note_id = _note_id(data['note'])
        fields = {
            **{key: data.get(key) for key in ('title', 'author', 'format')},
            **_navigation_changes(data),
        }
        try:
            saved = read_note(self.root, note_id)
        except ValueError as error:
            if str(error) != f'Unknown note: {note_id}':
                raise
            try:
                return _receipt(
                    create_note(
                        self.root,
                        data['body'],
                        note_id=note_id,
                        agent=AGENT,
                        reason='Created in Library',
                        **fields,
                    )
                )
            except NoteExists:
                saved = read_note(self.root, note_id)
        existing: Mapping[str, Any] = saved
        # Recognise a lost response even when the catalogue changed after the write.
        if (
            saved['parent'] is not None
            or saved['agent'] != AGENT
            or saved.get('navigation') != fields.get('navigation')
            or any(
                existing[key] != value for key, value in {**fields, 'body': data['body']}.items()
            )
        ):
            raise _conflict(saved)
        return _receipt(saved)

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        _fields(data, {'note', 'expected', 'body', 'title'}, {'navigation'})
        current = read_note(self.root, _note_id(data['note']))
        _editable(current)
        previous = current
        if current['revision'] != data['expected']:
            if current['parent'] != data['expected'] or current['agent'] != AGENT:
                raise _conflict(current)
            previous = read_note(self.root, data['note'], revision=data['expected'])
        changes = _navigation_changes(data, previous)
        if current['revision'] != data['expected']:
            intended = {
                **{
                    key: previous.get(key)
                    for key in ('format', 'author', 'kind', 'entities', 'navigation')
                },
                **{key: data[key] for key in ('title', 'body')},
                **changes,
            }
            if any(current.get(key) != value for key, value in intended.items()):
                raise _conflict(current)
            return _receipt(current)
        try:
            saved = save_note(
                self.root,
                data['note'],
                data['body'],
                title=data['title'],
                expected=data['expected'],
                agent=AGENT,
                reason='Edited in Library',
                **changes,
            )
        except StaleRevision as error:
            raise _conflict(read_note(self.root, data['note'])) from error
        return _receipt(saved)


class LibraryHandler(BaseHTTPRequestHandler):
    server: LibraryServer
    timeout = 10

    def log_message(self, format: str, *args: object) -> None:
        # Paths contain a session capability; request bodies can contain private notes.
        pass

    def respond(self, status: int, data: Mapping[str, Any] | str, *, html: bool = False) -> None:
        body = (
            cast(str, data) if html else json.dumps(data, ensure_ascii=False, separators=(',', ':'))
        ).encode('utf-8')
        self.send_response(status)
        self.send_header(
            'Content-Type',
            'text/html; charset=utf-8' if html else 'application/json; charset=utf-8',
        )
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self.respond(code, {'error': 'Unsupported or malformed request'})

    def _route(self) -> tuple[str, dict[str, list[str]]]:
        if self.headers.get_all('Host') != [self.server.origin.removeprefix('http://')]:
            raise RequestError(403, 'Invalid local host')
        if self.headers.get('Sec-Fetch-Site') not in (None, 'none', 'same-origin'):
            raise RequestError(403, 'Cross-site requests are not allowed')
        origin = self.headers.get('Origin')
        if origin is not None and self.headers.get_all('Origin') != [self.server.origin]:
            raise RequestError(403, 'Invalid request origin')
        if not self.path.startswith(self.server.base):
            raise RequestError(404, 'Unknown session or route')
        parts = urlsplit(self.path)
        route = parts.path[len(self.server.base) :]
        tokens = self.headers.get_all('X-Knot-Session', [])
        if route and (
            len(tokens) != 1
            or not secrets.compare_digest(
                tokens[0].encode('utf-8'), self.server.token.encode('ascii')
            )
        ):
            raise RequestError(403, 'Session access required')
        if self.command == 'POST' and origin != self.server.origin:
            raise RequestError(403, 'Same-origin requests are required')
        return route, parse_qs(parts.query, strict_parsing=True)

    def _json(self) -> dict[str, Any]:
        if self.headers.get('Content-Type') != 'application/json':
            raise RequestError(415, 'Send application/json')
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) != 1 or not lengths[0].isdigit() or self.headers.get('Transfer-Encoding'):
            raise RequestError(400, 'A single content length is required')
        size = int(lengths[0])
        if size > MAX_REQUEST:
            raise RequestError(413, 'This editor accepts requests up to 1 MiB')
        body = self.rfile.read(size)
        if len(body) != size:
            raise RequestError(400, 'Incomplete request body')
        return json.loads(body.decode('utf-8'), object_pairs_hook=unique_fields)

    def _handle(self) -> None:
        try:
            route, query = self._route()
            data = self._json() if self.command == 'POST' else {}
            result: Mapping[str, Any] | str
            reading = self.command == 'GET' or route in {'api/query', 'api/preview'}
            with self.server.readers if reading else self.server.lock:
                if self.command == 'GET' and route == '' and not query:
                    result = self.server.page()
                elif self.command == 'GET' and route == 'api/snapshot' and not query:
                    result = self.server.snapshot()
                elif self.command == 'GET' and route == 'api/themes' and not query:
                    result = {'themes': theme_choices(self.server.root)}
                elif (
                    self.command == 'GET'
                    and route == 'api/note'
                    and set(query) == {'note'}
                    and len(query['note']) == 1
                ):
                    result = _editable(read_note(self.server.root, _note_id(query['note'][0])))
                elif self.command == 'POST' and not query and route in {'api/create', 'api/save'}:
                    result = (self.server.create if route == 'api/create' else self.server.save)(
                        data
                    )
                elif self.command == 'POST' and route == 'api/graph-priority' and not query:
                    result = self.server.priority(data)
                elif self.command == 'POST' and route == 'api/query' and not query:
                    result = self.server.query(data)
                elif self.command == 'POST' and route == 'api/review' and not query:
                    result = self.server.review(data)
                elif self.command == 'POST' and route == 'api/preview' and not query:
                    _fields(data, {'body', 'format'})
                    result = {'html': render_markup(data['body'], data['format'])}
                else:
                    raise RequestError(404, 'Unknown route')
            self.respond(200, result, html=isinstance(result, str))
        except DatasetChanged as error:
            self.respond(409, {'error': str(error)})
        except RequestError as error:
            self.respond(
                error.status,
                {'error': str(error), **({'current': error.current} if error.current else {})},
            )
        except (UnicodeError, json.JSONDecodeError):
            self.respond(400, {'error': 'Send valid UTF-8 JSON'})
        except ValueError as error:
            self.respond(422, {'error': str(error)})
        except (BrokenPipeError, ConnectionResetError):
            # The client may have lost a successful response; note retries are idempotent.
            return
        except OSError:
            self.respond(
                503, {'error': 'The local operation could not finish. Keep your draft and retry.'}
            )

    do_GET = _handle
    do_POST = _handle

    def do_OPTIONS(self) -> None:
        self.respond(405, {'error': 'Cross-origin access is not supported'})


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog='knot serve',
        description=__doc__,
        epilog='Stop with Ctrl+C. Use knot export for a read-only HTML file.',
    )
    parser.add_argument(
        'target', nargs='?', choices=['example'], help='Try disposable example notes'
    )
    parser.add_argument(
        '--data-root', type=Path, help='Use this dataset instead of the selected one'
    )
    parser.add_argument('--focus', default='', help='Start with this search text')
    parser.add_argument(
        '--port', type=int, default=0, help='Loopback port; default selects a free port'
    )
    parser.add_argument('--visual-theme')
    parser.add_argument(
        '--no-open', action='store_true', help='Print the private URL without opening a browser'
    )
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('Port must be between 0 and 65535')
    if args.target == 'example' and args.data_root is not None:
        parser.error('example uses its own disposable dataset; omit --data-root')
    try:
        with ExitStack() as stack:
            demo_project = None
            if args.target == 'example':
                from knot.writing.examples import build_examples

                root = Path(stack.enter_context(TemporaryDirectory(prefix='knot-demo-')))
                demo_project = build_examples(root)['project']
            else:
                root = cli_data_root(parser, args.data_root)
            theme = args.visual_theme or selected_theme()
            load_theme(theme)
            server = stack.enter_context(
                LibraryServer(
                    root,
                    port=args.port,
                    visual_theme=theme,
                    initial_search=args.focus,
                    demo_project=demo_project,
                )
            )
            server.snapshot()
            # With no fragment, the shared graph route selects the demo project.
            url = server.origin + server.base + ('' if demo_project else '#view=library')
            if demo_project:
                print('KNOT demo. Changes are temporary and disappear when you stop.', flush=True)
            else:
                print(f'KNOT local session for {root}.', flush=True)
            print(
                'Keep this URL private. It allows note edits and review decisions. Stop with Ctrl+C.',
                flush=True,
            )
            print(url, flush=True)
            if not args.no_open:
                try:
                    open_url(url)
                except (OSError, RuntimeError, subprocess.SubprocessError):
                    print(
                        'Browser launch failed; open the private URL above manually.',
                        file=sys.stderr,
                    )
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print('\nKNOT session stopped.')
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()

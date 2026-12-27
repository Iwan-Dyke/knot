from __future__ import annotations

import contextlib
import http.client
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from html import escape
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import pytest

from knot.curating.candidates import publish_candidate
from knot.curating.provenance import source_pin
from knot.graph.rdf import VOCAB
from knot.interfaces.library_server import MAX_REQUEST, LibraryHandler, LibraryServer
from knot.presentation.library_folders import PATH as LIBRARY_FOLDERS
from knot.reviewing.writer import decide
from knot.writing.graph_priorities import PATH as PRIORITIES
from knot.writing.notes import create_note, list_notes, note_history, read_note, save_note
from knot.writing.themes import add_themes


@pytest.mark.integration
class TestLibraryServer:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path, request):
        self.root = tmp_path
        self.original = create_note(
            self.root, 'First paragraph.\r\n\r\nSecond café.', author='Writer'
        )
        for module in ('knot.presentation.library_snapshot', 'knot.interfaces.library_server'):
            renderer = patch(
                module + '.render_markup',
                side_effect=lambda body, _: '<pre>' + escape(body) + '</pre>',
            )
            renderer.start()
            request.addfinalizer(renderer.stop)
        self.server = LibraryServer(self.root)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        request.addfinalizer(self.stop)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, route='', *, payload=None, headers=None, method=None, absolute=False):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        with contextlib.closing(connection):
            selected = {'X-Knot-Session': self.server.token}
            body = None
            if payload is not None:
                selected.update({'Origin': self.server.origin, 'Content-Type': 'application/json'})
                body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            selected.update(headers or {})
            connection.request(
                method or ('POST' if payload is not None else 'GET'),
                route if absolute else self.server.base + route,
                body,
                selected,
            )
            response = connection.getresponse()
            data = response.read()
            result = (
                json.loads(data)
                if response.getheader('Content-Type', '').startswith('application/json')
                else data.decode()
            )
            return response.status, result, dict(response.getheaders())

    def files(self):
        return {
            str(p.relative_to(self.root)): p.read_bytes()
            for p in self.root.rglob('*')
            if p.is_file() and not p.name.endswith('.lock')
        }

    def test_loopback_page_requires_session_and_never_serves_files(self):
        assert self.server.server_address[0] == '127.0.0.1'
        before = self.files()
        for path in (
            '/',
            '/wrong/',
            self.server.base + '../notes/registry.json',
            self.server.base + 'notes/registry.json',
        ):
            assert self.request(path, absolute=True)[0] != 200
        status, html, headers = self.request()
        assert status == 200
        assert 'const LibraryAuthoring' in html
        assert 'const LibraryReviewEditor' in html
        assert "connect-src 'self'" in html
        assert headers['Cache-Control'] == 'no-store'
        assert headers['Referrer-Policy'] == 'no-referrer'
        assert headers['X-Frame-Options'] == 'DENY'
        assert 'Access-Control-Allow-Origin' not in headers
        assert self.files() == before

    def test_query_is_owner_only_read_only_and_requires_current_inputs(self):
        before = self.files()
        fingerprint = self.server.snapshot()['manifest']['fingerprint']
        query = (
            'SELECT ?s WHERE { GRAPH <urn:knot:notes> { ?s <urn:knot:vocab:currentRevision> ?r } }'
        )
        body = {'query': query, 'expected': fingerprint}
        assert self.request('api/query')[0] == 404
        for headers in ({'Origin': 'null'}, {'X-Knot-Session': 'wrong'}):
            assert self.request('api/query', payload=body, headers=headers)[0] == 403
        status, result, headers = self.request('api/query', payload=body)
        assert status == 200
        assert headers['Cache-Control'] == 'no-store'
        assert result['rows'] == [[{'type': 'iri', 'value': self.original['note']}]]
        for invalid in ('INSERT DATA {}', 'SELECT * WHERE { SERVICE ?url {} }'):
            assert self.request('api/query', payload={**body, 'query': invalid})[0] == 422
        assert self.request('api/query', payload={**body, 'root': 'elsewhere'})[0] == 400
        assert self.files() == before
        create_note(self.root, 'External edit.')
        assert self.request('api/query', payload=body)[0] == 409

    def test_changes_during_a_query_discard_the_returned_rows(self):
        with patch(
            'knot.interfaces.library_server.input_signature', side_effect=['first', 'second']
        ):
            body = {'query': 'SELECT (42 AS ?value) WHERE {}', 'expected': 'first'}
            status, result, _ = self.request('api/query', payload=body)
        assert status == 409
        assert 'rows' not in result

    def test_query_rejects_transient_graph_even_when_both_signatures_match(self):
        from knot.presentation.library_query import preview
        from knot.presentation.library_snapshot import input_signature

        path = self.root / 'graph/transient.trig'
        path.parent.mkdir()
        body = {
            'query': 'SELECT ?value WHERE {GRAPH <urn:trial> {<urn:test> <urn:reports> ?value}}',
            'expected': input_signature(self.root),
        }

        def during_query(root, query):
            path.write_text('<urn:trial> { <urn:test> <urn:reports> "Temporary" . }')
            try:
                result = preview(root, query)
                assert result['rows'][0][0]['value'] == 'Temporary'
                return result
            finally:
                path.unlink()

        with patch('knot.interfaces.library_server.preview', side_effect=during_query):
            status, result, _ = self.request('api/query', payload=body)
        assert input_signature(self.root) == body['expected']
        assert status == 409
        assert 'rows' not in result

    def test_host_origin_session_and_fetch_metadata_are_checked_before_writes(self, subtests):
        data = {
            'note': 'urn:knot:note:' + str(uuid4()),
            'body': 'No writes',
            'title': None,
            'author': None,
            'format': 'markdown',
        }
        before = self.files()
        for headers in (
            {'Host': 'untrusted.example'},
            {'Host': 'localhost'},
            {'Origin': 'https://untrusted.example'},
            {'Origin': 'null'},
            {'Origin': ''},
            {'X-Knot-Session': ''},
            {'X-Knot-Session': 'wrong'},
            {'X-Knot-Session': 'é'},
            {'Sec-Fetch-Site': 'cross-site'},
            {'Content-Type': 'text/plain'},
            {'Transfer-Encoding': 'chunked'},
        ):
            with subtests.test(headers=headers):
                assert self.request('api/create', payload=data, headers=headers)[0] in (
                    400,
                    403,
                    415,
                )
        assert self.files() == before
        assert self.request('api/snapshot', headers={'X-Knot-Session': ''})[0] == 403
        assert self.request(headers={'Sec-Fetch-Site': 'cross-site'})[0] == 403

    def test_payload_limits_unknown_fields_and_read_methods_cannot_write(self):
        before = self.files()
        for payload in ([], {'body': 'x', 'root': '/another-dataset'}):
            assert self.request('api/create', payload=payload)[0] in (400, 413)
        assert (
            self.request(
                'api/create',
                method='POST',
                headers={
                    'Origin': self.server.origin,
                    'Content-Type': 'application/json',
                    'Content-Length': str(MAX_REQUEST + 1),
                },
            )[0]
            == 413
        )
        assert self.request('api/create')[0] == 404
        assert self.request('api/create', method='OPTIONS')[0] == 405
        assert self.files() == before

    def test_priority_is_an_owner_setting_for_an_existing_record(self, subtests):
        route = 'api/graph-priority'
        record = self.original['note']
        request = {'record': record, 'priority': 'important', 'expected': 'default'}
        files = self.files()
        snapshot = self.request('api/snapshot')[1]
        for headers in ({'X-Knot-Session': ''}, {'Origin': 'null'}, {'Host': 'untrusted.example'}):
            assert self.request(route, payload=request, headers=headers)[0] == 403
        for payload, status in [
            ({**request, 'record': self.original['revision']}, 422),
            ({**request, 'record': 'urn:example:absent'}, 422),
            ({**request, 'priority': 'accepted'}, 422),
            ({**request, 'priority': 2}, 400),
            ({**request, 'automatic': True}, 400),
            ({'record': record, 'priority': 'normal'}, 400),
            ({'automatic': 1, 'expected': False}, 422),
            ({'automatic': True, 'expected': 'false'}, 422),
        ]:
            with subtests.test(payload=payload):
                assert self.request(route, payload=payload)[0] == status
        assert self.files() == files
        assert self.request(route, payload=request)[:2] == (200, {'saved': 'important'})
        assert self.request(route, payload=request)[0] == 200
        assert self.request(route, payload={**request, 'priority': 'landmark'})[0] == 409
        assert self.request(route, payload={'automatic': True, 'expected': False})[0] == 200
        after = self.request('api/snapshot')[1]
        assert after['graph_priorities'] == {'automatic': True, 'records': {record: 'important'}}
        assert after['manifest']['fingerprint'] != snapshot['manifest']['fingerprint']
        assert after['notes'] == snapshot['notes']
        changed = self.files()
        assert json.loads(changed.pop(PRIORITIES)) == {
            'schema_version': 1,
            **after['graph_priorities'],
        }
        assert changed == files

    def test_create_retry_and_edit_preserve_identity_and_immutable_history(self):
        payload = {
            'note': 'urn:knot:note:' + str(uuid4()),
            'title': 'A thought',
            'body': 'Two lines.\n\nCafé 🌿',
            'format': 'markdown',
            'author': 'Writer',
        }
        status, created, _ = self.request('api/create', payload=payload)
        assert status == 200, created
        assert self.request('api/create', payload=payload)[1] == created
        assert len(list_notes(self.root)) == 2
        assert self.request('api/create', payload={**payload, 'body': 'Different'})[0] == 409
        saved_files = self.files()
        changed = {
            'note': created['note'],
            'expected': created['revision'],
            'title': 'Clearer thought',
            'body': 'Revised 🌿\n\nStill qualified.',
        }
        status, edited, _ = self.request('api/save', payload=changed)
        assert status == 200, edited
        assert self.request('api/save', payload=changed)[1] == edited
        history = note_history(self.root, created['note'])
        assert len(history) == 2
        assert history[0]['body'] == payload['body']
        assert history[1]['author'] == 'Writer'
        assert history[1]['agent'] == 'knot-library'
        for path, content in saved_files.items():
            if path != 'notes/registry.json':
                assert self.files()[path] == content
        status, snapshot, _ = self.request('api/snapshot')
        assert status == 200
        assert snapshot['notes'][created['note']]['title'] == 'Clearer thought'
        assert snapshot['bodies'][history[-1]['body_sha256']]['text'] == changed['body']

    def test_conflict_keeps_the_other_writers_revision(self):
        other = save_note(
            self.root, self.original['note'], 'Other writer.', expected=self.original['revision']
        )
        before = self.files()
        status, error, _ = self.request(
            'api/save',
            payload={
                'note': self.original['note'],
                'expected': self.original['revision'],
                'title': None,
                'body': 'My draft.',
            },
        )
        assert status == 409
        assert error['current']['revision'] == other['revision']
        assert error['current']['body'] == 'Other writer.'
        assert self.files() == before

    def test_note_read_preserves_bytes_and_edits_retain_metadata(self):
        target = create_note(self.root, 'A related note.')
        note = create_note(
            self.root,
            '* Heading\nBody',
            format='org',
            title='Org',
            author='Writer',
            kind='Thought',
            navigation={
                'themes': [],
                'links': [{'note': target['note'], 'reason': 'Context'}],
                'declarations': [],
            },
        )
        status, current, _ = self.request('api/note?' + urlencode({'note': self.original['note']}))
        assert status == 200
        assert current['body'] == self.original['body']
        assert (
            self.request(
                'api/save',
                payload={
                    'note': note['note'],
                    'expected': note['revision'],
                    'title': 'Renamed',
                    'body': '* Heading\nMore body',
                },
            )[0]
            == 200
        )
        saved = read_note(self.root, note['note'])
        for field in ('format', 'author', 'kind', 'navigation', 'entities'):
            assert saved[field] == note[field]
        assert (
            self.request(
                'api/save',
                payload={
                    'note': note['note'],
                    'expected': saved['revision'],
                    'title': 'Renamed',
                    'body': saved['body'],
                    'author': 'Impersonation',
                },
            )[0]
            == 400
        )

    def test_curated_and_historical_records_are_not_editor_targets(self):
        curated = create_note(
            self.root,
            'Restatement.',
            title='Curated',
            author='Curator',
            agent='Test',
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'One source.',
                'sources': [
                    source_pin(self.root, self.original['revision'], 'First paragraph.', 0)
                ],
            },
        )
        before = self.files()
        assert self.request('api/note?' + urlencode({'note': curated['note']}))[0] == 422
        assert self.request('api/note?' + urlencode({'note': self.original['revision']}))[0] == 400
        assert (
            self.request(
                'api/save',
                payload={
                    'note': curated['note'],
                    'expected': curated['revision'],
                    'title': 'Changed',
                    'body': 'Changed',
                },
            )[0]
            == 422
        )
        assert self.files() == before

    def test_preview_is_read_only_and_snapshot_detects_external_changes(self):
        before = self.files()
        status, preview, _ = self.request(
            'api/preview', payload={'body': '<script>bad()</script>\n\nText', 'format': 'markdown'}
        )
        assert status == 200
        assert '<script>' not in preview['html']
        assert self.files() == before
        first = self.request('api/snapshot')[1]
        changed = save_note(
            self.root, self.original['note'], 'Fresh text.', expected=self.original['revision']
        )
        second = self.request('api/snapshot')[1]
        assert first['manifest']['fingerprint'] != second['manifest']['fingerprint']
        assert second['notes'][self.original['note']]['revision'] == changed['revision']

    def test_folder_rules_refresh_on_disk_and_follow_edited_theme_membership(self):
        theme = {'id': 'gardens', 'label': 'Gardens'}
        add_themes(self.root, [theme])
        note = create_note(
            self.root,
            'Garden plan',
            navigation={'themes': [theme], 'links': [], 'declarations': []},
        )
        original = self.request('api/snapshot')[1]
        assert original['theme_folders'] == {}
        folder = {'id': 'spring', 'label': 'Spring', 'notes': [note['note']]}
        path = self.root / LIBRARY_FOLDERS
        settings = {'schema_version': 1, 'themes': {'gardens': {'folders': [folder]}}}
        path.write_text(json.dumps(settings), encoding='utf-8')
        updated = self.request('api/snapshot')[1]
        assert updated['theme_folders']['gardens'][0]['notes'] == [note['note']]
        assert updated['notes'] == original['notes']
        status, saved, _ = self.request(
            'api/save',
            payload={
                'note': note['note'],
                'expected': note['revision'],
                'body': 'Garden plan',
                'title': None,
                'navigation': {'themes': [], 'links': []},
            },
        )
        assert status == 200, saved
        assert self.request('api/snapshot')[1]['theme_folders'] == {}
        assert json.loads(path.read_bytes()) == settings

    def test_save_receipt_does_not_depend_on_snapshot_refresh(self):
        self.request('api/snapshot')
        with patch(
            'knot.interfaces.library_server.build_snapshot',
            side_effect=ValueError('Cannot verify snapshot'),
        ):
            status, saved, _ = self.request(
                'api/save',
                payload={
                    'note': self.original['note'],
                    'expected': self.original['revision'],
                    'body': 'Saved even if projection fails.',
                    'title': None,
                },
            )
            assert status == 200
            assert read_note(self.root, saved['note'])['revision'] == saved['revision']
            assert self.request('api/snapshot')[0] != 200

    def test_external_writer_between_read_and_commit_still_causes_conflict(self):
        def competing_save(root, note, body, **metadata):
            save_note(root, note, 'A concurrent update.', expected=metadata['expected'])
            return save_note(root, note, body, **metadata)

        with patch('knot.interfaces.library_server.save_note', side_effect=competing_save):
            status, result, _ = self.request(
                'api/save',
                payload={
                    'note': self.original['note'],
                    'expected': self.original['revision'],
                    'body': 'A stale update.',
                    'title': None,
                },
            )
        assert status == 409
        assert result['current']['body'] == 'A concurrent update.'
        assert len(note_history(self.root, self.original['note'])) == 2

    def pending_claim(self, name='example-proposal'):
        source = create_note(self.root, 'A team proposed a garden trial.', author='Writer')
        claim = 'urn:knot:assertion:' + name
        publish_candidate(
            self.root,
            {
                'id': claim,
                'subject': {'id': 'urn:example:team', 'label': 'A team'},
                'predicate': VOCAB + 'proposed',
                'object': {'id': 'urn:example:trial', 'label': 'A garden trial'},
                'origin': 'Explicit',
                'rationale': 'A plan, not a completed trial.',
                'agent': 'urn:example:agent',
                'generated_at': '2026-01-01T12:00:00Z',
                'sources': [source_pin(self.root, source['revision'], source['body'], 0)],
            },
        )
        return source, claim

    def approve(self, target, version):
        return self.request(
            'api/review',
            payload={
                'target': target,
                'kind': 'claim',
                'action': 'accept',
                'reviewer': 'Example reviewer',
                'reason': 'Source checked.',
                'expected': version,
            },
        )

    def test_consecutive_approvals_reuse_history_but_recheck_exact_sources(self):
        _, first = self.pending_claim('first')
        source, second = self.pending_claim('second')
        initial = self.request('api/snapshot')[1]['manifest']['fingerprint']
        saved = self.approve(first, initial)[1]
        version = saved['approval']['manifest']['fingerprint']
        with (
            patch('knot.graph.query.load_store', side_effect=AssertionError('Reloaded RDF')),
            patch(
                'knot.retrieval_engine.evidence._Evidence.citation',
                side_effect=ValueError('ChangedLocator'),
            ),
        ):
            status, result, _ = self.approve(second, version)
        assert status == 422
        assert 'ChangedLocator' in result['error']
        assert len(self.request('api/snapshot')[1]['reviews']) == 1
        # A stale request must also fail if the body changed without a registry edit.
        (self.root / source['body_path']).write_bytes(b'Different text.')
        assert self.approve(second, version)[0] == 409

    def test_stalled_snapshot_response_does_not_block_or_mix_an_approval(self, monkeypatch):
        _, target = self.pending_claim('slow')
        version = self.request('api/snapshot')[1]['manifest']['fingerprint']
        waiting, release = threading.Event(), threading.Event()
        respond = LibraryHandler.respond

        def stall(handler, status, data, **options):
            if handler.command == 'GET' and status == 200:
                waiting.set()
                assert release.wait(8)
            respond(handler, status, data, **options)

        monkeypatch.setattr(LibraryHandler, 'respond', stall)
        with ThreadPoolExecutor(max_workers=2) as workers:
            reader = workers.submit(self.request, 'api/snapshot')
            try:
                assert waiting.wait(5)
                assert self.server.lock.acquire(blocking=False), 'Response holds the writer lock'
                self.server.lock.release()
                writer = workers.submit(self.approve, target, version)
                assert writer.result(timeout=5)[0] == 200
            finally:
                release.set()
            status, before, _ = reader.result()
        assert status == 200 and before['manifest']['fingerprint'] == version
        assert before['claims'][target]['status'] == 'Unreviewed' and not before['reviews']
        assert target not in before['historical_claims']
        assert (
            next(edge for edge in before['relations'] if edge['id'] == target)['status']
            == 'Unreviewed'
        )
        after = self.request('api/snapshot')[1]
        assert after['claims'][target]['status'] == 'Accepted' and len(after['reviews']) == 1
        assert after['manifest']['fingerprint'] != version

    @pytest.mark.parametrize('task', ['snapshot', 'query'])
    def test_slow_reader_discards_stale_result_after_parallel_note_create(self, task):
        from knot.interfaces import library_server

        waiting, release = threading.Event(), threading.Event()
        payload = None
        target = 'build_snapshot'
        if task == 'query':
            target = 'preview'
            payload = {
                'query': 'SELECT ?s WHERE {?s ?p ?o}',
                'expected': self.server.snapshot()['manifest']['fingerprint'],
            }
        run = getattr(library_server, target)

        def stalled(*args, **kwargs):
            result = run(*args, **kwargs)
            waiting.set()
            assert release.wait(8)
            return result

        saved = {
            'note': 'urn:knot:note:' + str(uuid4()),
            'format': 'markdown',
            'body': 'New content',
        }
        with (
            patch.object(library_server, target, stalled),
            ThreadPoolExecutor(max_workers=2) as workers,
        ):
            reader = workers.submit(self.request, 'api/' + task, payload=payload)
            try:
                assert waiting.wait(5)
                assert self.server.lock.acquire(blocking=False), 'Read holds the writer lock'
                self.server.lock.release()
                writer = workers.submit(self.request, 'api/create', payload=saved)
                assert writer.result(timeout=5)[0] == 200
            finally:
                release.set()
            status, result, _ = reader.result()
        assert status == 409 and 'error' in result
        assert saved['note'] in self.request('api/snapshot')[1]['notes']

    def test_cache_cannot_hide_changed_evidence_outside_managed_directories(self):
        from retrieval_fixture import make_fixture

        root = self.root / 'other'
        make_fixture(root)
        path = root / 'graph/claims.trig'
        path.write_text(path.read_text().replace('sources/association.md', 'outside.md'))
        external = root / 'outside.md'
        (root / 'sources/association.md').rename(external)
        with LibraryServer(root) as server:
            assert not server.snapshot()['manifest']['fingerprint_covers_sources']
            external.write_bytes(b'Changed')
            with pytest.raises(ValueError, match='ChangedFile'):
                server.snapshot()

    def test_failed_approval_cannot_leave_an_unwritten_predecessor(self):
        _, first = self.pending_claim('first')
        _, second = self.pending_claim('second')
        initial = self.request('api/snapshot')[1]['manifest']['fingerprint']
        saved = self.approve(first, initial)[1]
        version = saved['approval']['manifest']['fingerprint']
        with patch('knot.reviewing.writer.write_bytes', side_effect=OSError('No space')):
            assert self.approve(second, version)[0] == 503
        current = self.request('api/snapshot')[1]
        assert current['manifest']['fingerprint'] == version
        assert current['claims'][second]['status'] == 'Unreviewed'
        completed = self.approve(second, version)[1]
        assert completed['approval']['event']['previous'] == saved['id']
        self.server.cached = None
        fresh = self.request('api/snapshot')[1]
        assert [item['target'] for item in fresh['reviews']] == [first, second]

    def test_a_refreshed_graph_replaces_approval_inputs_even_with_the_same_review_head(self):
        _, first = self.pending_claim('first')
        version = self.request('api/snapshot')[1]['manifest']['fingerprint']
        saved = self.approve(first, version)[1]
        _, second = self.pending_claim('added-elsewhere')
        current = self.request('api/snapshot')[1]
        assert current['reviews'][-1]['id'] == saved['id']
        status, receipt, _ = self.approve(second, current['manifest']['fingerprint'])
        assert status == 200, receipt
        assert receipt['approval']['event']['target'] == second

    def test_a_review_cannot_choose_between_duplicate_actions(self):
        _, claim = self.pending_claim()
        model = self.request('api/snapshot')[1]
        body = json.dumps(
            dict(
                target=claim,
                kind='claim',
                action='accept',
                reviewer='Example reviewer',
                reason='Source checked.',
                expected=model['manifest']['fingerprint'],
            )
        )
        raw = body.replace('"action":', '"action": "reject", "action":')
        before = self.files()
        assert self.request('api/review', payload=raw.encode())[0] == 422
        assert self.files() == before

    def test_review_requires_the_owner_session_and_a_lost_response_cannot_duplicate_a_write(self):
        _, claim = self.pending_claim()
        before = self.files()
        model = self.request('api/snapshot')[1]
        body = {
            'target': claim,
            'kind': 'claim',
            'action': 'accept',
            'reviewer': 'Example reviewer',
            'reason': 'Source checked.',
            'expected': model['manifest']['fingerprint'],
        }
        assert self.request('api/review')[0] == 404
        assert self.request('api/review?all=true', payload=body)[0] == 404
        for headers in (
            {'Origin': 'null'},
            {'X-Knot-Session': 'wrong'},
            {'Sec-Fetch-Site': 'cross-site'},
        ):
            assert self.request('api/review', headers=headers, payload=body)[0] == 403
        for bad in (
            [],
            {'action': 'accept'},
            {**body, 'reason': ''},
            {**body, 'agent': 'automatic'},
        ):
            assert self.request('api/review', payload=bad)[0] == 422
        assert self.files() == before
        with patch(
            'knot.interfaces.library_server.build_snapshot',
            side_effect=ValueError('Refresh failed'),
        ):
            status, receipt, headers = self.request('api/review', payload=body)
            assert status == 200, receipt
            assert headers['Cache-Control'] == 'no-store'
            # A confirmed approval advances the cached snapshot, including for
            # a reader recovering a lost response. No full rebuild is needed.
            assert self.request('api/snapshot')[0] == 200
        assert self.request('api/review', payload=body)[0] == 409
        after = self.request('api/snapshot')[1]
        assert self.request('api/review', payload=body)[0] == 409
        assert [event['id'] for event in after['reviews']] == [receipt['id']]
        assert after['claims'][claim]['status'] == 'Accepted'
        assert after['claims'][claim]['evidence'] == model['claims'][claim]['evidence']
        approval = receipt['approval']
        assert approval['manifest'] == after['manifest']
        assert approval['event'] == after['reviews'][-1]
        assert approval['historical'] == after['historical_claims'][claim]
        assert set(approval) == {'manifest', 'event', 'historical'}
        self.server.cached = None
        fresh = self.request('api/snapshot')[1]
        after['manifest']['generated_at'] = fresh['manifest']['generated_at']
        assert after == fresh

    def test_existing_claims_reviews_and_pinned_evidence_survive_source_edit(self):
        source, claim = self.pending_claim()
        decide(self.root, claim, 'accept', reviewer='Example reviewer', reason='Checked source.')
        before = self.files()
        status, _, _ = self.request(
            'api/save',
            payload={
                'note': source['note'],
                'expected': source['revision'],
                'title': 'Current reflection',
                'body': 'A later reflection without rewriting the old account.',
            },
        )
        assert status == 200
        for path, body in before.items():
            if path != 'notes/registry.json':
                assert self.files()[path] == body
        status, snapshot, _ = self.request('api/snapshot')
        assert status == 200
        assert snapshot['claims'][claim]['status'] == 'Accepted'
        assert (
            snapshot['bodies'][snapshot['sources'][source['revision']]['body']]['text']
            == source['body']
        )

    def test_invalidating_an_entity_declaration_requires_its_existing_workflow(self):
        source = create_note(
            self.root,
            'Garden project is a proposal.',
            navigation={
                'themes': [],
                'links': [],
                'declarations': [
                    {
                        'id': 'urn:knot:entity:00000000-0000-4000-8000-000000000301',
                        'label': 'Garden project',
                        'type': 'Project',
                        'quote': 'Garden project',
                        'offset': 0,
                    }
                ],
            },
        )
        before = self.files()
        status, _, _ = self.request(
            'api/save',
            payload={
                'note': source['note'],
                'expected': source['revision'],
                'title': None,
                'body': 'Removed the declaration evidence.',
            },
        )
        assert status == 422
        assert self.files() == before

    def test_create_with_links_and_overlapping_themes_preserves_targets_and_retries(self):
        themes = [{'id': 'gardens', 'label': 'Gardens'}, {'id': 'ideas', 'label': 'Ideas'}]
        add_themes(self.root, themes)
        before = self.files()
        navigation = {
            'links': [{'note': self.original['note'], 'reason': 'An earlier observation.'}],
            'themes': themes,
        }
        payload = {
            'note': 'urn:knot:note:' + str(uuid4()),
            'body': 'An optional connection.',
            'format': 'markdown',
            'navigation': navigation,
        }
        status, receipt, _ = self.request('api/create', payload=payload)
        assert status == 200, receipt
        assert self.request('api/create', payload=payload)[1] == receipt
        saved = read_note(self.root, receipt['note'])
        assert saved['navigation'] == {**navigation, 'declarations': []}
        assert read_note(self.root, self.original['note']) == self.original
        for path, content in before.items():
            if path != 'notes/registry.json':
                assert self.files()[path] == content
        _, snapshot, _ = self.request('api/snapshot')
        assert any(
            r['from'] == saved['note'] and r['to'] == self.original['note'] and r['kind'] == 'link'
            for r in snapshot['relations']
        )
        assert snapshot['notes'][saved['note']]['navigation']['themes'] == themes
        assert (
            self.request(
                'api/create', payload={k: v for k, v in payload.items() if k != 'navigation'}
            )[0]
            == 409
        )

    def test_navigation_only_edit_clear_and_noop_keep_declarations_and_prior_bytes(self):
        note = create_note(
            self.root,
            'Garden project.',
            author='Writer',
            kind='Thought',
            navigation={
                'themes': [],
                'links': [],
                'declarations': [
                    {
                        'id': 'urn:knot:entity:00000000-0000-4000-8000-000000000303',
                        'label': 'Garden project',
                        'type': 'Project',
                        'quote': 'Garden project',
                        'offset': 0,
                    }
                ],
            },
        )
        before = self.files()
        payload = {
            'note': note['note'],
            'expected': note['revision'],
            'title': note['title'],
            'body': note['body'],
            'navigation': {
                'themes': [],
                'links': [{'note': self.original['note'], 'reason': 'Earlier context.'}],
            },
        }
        status, receipt, _ = self.request('api/save', payload=payload)
        assert status == 200, receipt
        assert self.request('api/save', payload=payload)[1] == receipt
        saved = read_note(self.root, note['note'])
        assert saved['navigation']['declarations'] == note['navigation']['declarations']
        for field in ('body', 'author', 'kind', 'format', 'entities'):
            assert saved[field] == note[field]
        assert len(note_history(self.root, note['note'])) == 2
        assert (
            self.request('api/save', payload={**payload, 'expected': receipt['revision']})[1]
            == receipt
        )
        status, cleared, _ = self.request(
            'api/save',
            payload={
                **payload,
                'expected': receipt['revision'],
                'navigation': {'links': [], 'themes': []},
            },
        )
        assert status == 200, cleared
        assert read_note(self.root, note['note'])['navigation'] == note['navigation']
        assert len(note_history(self.root, note['note'])) == 3
        for path, content in before.items():
            if path != 'notes/registry.json':
                assert self.files()[path] == content

    def test_empty_organisation_does_not_revise_legacy_notes(self):
        payload = {
            'note': self.original['note'],
            'expected': self.original['revision'],
            'title': self.original['title'],
            'body': self.original['body'],
            'navigation': {'links': [], 'themes': []},
        }
        before = self.files()
        status, saved, _ = self.request('api/save', payload=payload)
        assert status == 200, saved
        assert saved['revision'] == self.original['revision']
        assert self.files() == before

    def test_stale_navigation_is_not_an_identical_retry_when_text_matches(self):
        payload = {
            'note': self.original['note'],
            'expected': self.original['revision'],
            'body': self.original['body'],
            'title': self.original['title'],
        }
        target = create_note(self.root, 'A separate context.')
        nav = {'themes': [], 'links': [{'note': target['note'], 'reason': 'First explanation.'}]}
        status, first, _ = self.request('api/save', payload={**payload, 'navigation': nav})
        assert status == 200, first
        before = self.files()
        for other in (
            payload,
            {**payload, 'navigation': {'themes': [], 'links': []}},
            {
                **payload,
                'navigation': {
                    'themes': [],
                    'links': [{'note': target['note'], 'reason': 'Different explanation.'}],
                },
            },
        ):
            status, conflict, _ = self.request('api/save', payload=other)
            assert status == 409, conflict
            assert conflict['current']['navigation'] == nav
        assert self.files() == before

    def test_invalid_navigation_never_writes_or_accepts_declaration_changes(self, subtests):
        target = create_note(self.root, 'A separate context.')
        link = {'note': target['note'], 'reason': 'Context'}
        before = self.files()
        for navigation in (
            None,
            [],
            {'links': []},
            {'themes': [], 'links': [], 'declarations': []},
            {'themes': [], 'links': [link, link]},
            {'themes': [], 'links': [{'note': target['note'], 'reason': '  '}]},
            {
                'themes': [],
                'links': [{'note': 'urn:knot:note:' + str(uuid4()), 'reason': 'Missing'}],
            },
            {'themes': [], 'links': [{'note': self.original['note'], 'reason': 'Self'}]},
            {'themes': [{'id': 'unknown', 'label': 'Unknown'}], 'links': []},
            {
                'themes': [],
                'links': [{'note': target['note'], 'reason': 'x', 'status': 'Accepted'}],
            },
        ):
            with subtests.test(navigation=navigation):
                status, error, _ = self.request(
                    'api/save',
                    payload={
                        'note': self.original['note'],
                        'expected': self.original['revision'],
                        'title': self.original['title'],
                        'body': self.original['body'],
                        'navigation': navigation,
                    },
                )
                assert status in (400, 422), error
        assert self.files() == before

    def test_theme_choices_are_fresh_read_only_and_saved_memberships_can_be_retained(self):
        old = {'id': 'gardens', 'label': 'Gardens'}
        add_themes(self.root, [old])
        note = create_note(
            self.root, 'Context.', navigation={'themes': [old], 'links': [], 'declarations': []}
        )
        assert self.request('api/themes')[1]['themes'] == [old]
        assert self.request('api/themes', headers={'X-Knot-Session': ''})[0] == 403
        current = {'id': 'gardens', 'label': 'Garden observations'}
        catalogue = self.root / 'organisation/catalogue.json'
        catalogue.write_text(json.dumps({'themes': [current]}))
        before = self.files()
        assert self.request('api/themes')[1]['themes'] == [current]
        assert self.files() == before
        payload = {
            'note': note['note'],
            'expected': note['revision'],
            'title': note['title'],
            'body': 'More context.',
            'navigation': {'themes': [old], 'links': []},
        }
        assert self.request('api/save', payload=payload)[0] == 200
        forged = {
            'note': 'urn:knot:note:' + str(uuid4()),
            'body': 'New.',
            'format': 'markdown',
            'navigation': {'themes': [old], 'links': []},
        }
        assert self.request('api/create', payload=forged)[0] == 422

    def test_create_retry_remains_identical_after_catalogue_changes(self):
        theme = {'id': 'gardens', 'label': 'Gardens'}
        add_themes(self.root, [theme])
        payload = {
            'note': 'urn:knot:note:' + str(uuid4()),
            'body': 'New.',
            'format': 'markdown',
            'navigation': {'themes': [theme], 'links': []},
        }
        status, saved, _ = self.request('api/create', payload=payload)
        assert status == 200, saved
        (self.root / 'organisation/catalogue.json').write_text(json.dumps({'themes': []}))
        before = self.files()
        assert self.request('api/create', payload=payload)[1] == saved
        assert self.files() == before

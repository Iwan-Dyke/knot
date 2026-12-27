"""A read must not cross an authoritative file publication."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pytest
from pyoxigraph import NamedNode, Store
from retrieval_fixture import ROUTE, SEED, make_fixture

from knot.evidence.reader import EvidenceReader
from knot.graph import assertions
from knot.graph.rdf import VOCAB, one
from knot.interfaces.access import AccessScope
from knot.retrieval_engine import context
from knot.retrieval_engine.discovery import discover, gather
from knot.retrieval_engine.service import retrieve
from knot.reviewing.writer import decide
from knot.shared.generation import DatasetChanged
from knot.writing.notes import create_note


@pytest.mark.integration
class TestReadGeneration:
    def test_replay_once_and_keep_original_endpoints(self, tmp_path):
        make_fixture(tmp_path)
        decide(tmp_path, ROUTE, 'accept', reviewer='Test owner', reason='Verified')
        with patch.object(assertions, 'read_events', wraps=assertions.read_events) as reads:
            current, history, _, _ = context._prepare(tmp_path)
        assert reads.call_count == 1
        for store in (current, history):
            assert one(store, ROUTE, VOCAB + 'reviewStatus').value == VOCAB + 'Accepted'

        def subject(store: Store):
            return next(store.quads_for_pattern(None, None, None, NamedNode(ROUTE))).subject

        assert subject(history) != subject(current)

    def test_review_between_projections_cannot_escape(self, tmp_path, monkeypatch):
        make_fixture(tmp_path)
        entries = context.entries

        def advance(store):
            records = entries(store)
            # Publish on a different thread while this request is still assembling its result.
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(
                    decide, tmp_path, ROUTE, 'reject', reviewer='Test owner', reason='New decision'
                ).result(timeout=5)
            return records

        monkeypatch.setattr(context, 'entries', advance)
        with pytest.raises(DatasetChanged, match='changed.*retry'):
            context._prepare(tmp_path)
        monkeypatch.undo()
        current, history, records, _ = context._prepare(tmp_path)
        assert all(row['id'] != ROUTE for row in records)
        assert one(history, ROUTE, VOCAB + 'reviewStatus').value == VOCAB + 'Rejected'

    @pytest.mark.parametrize('operation', ['graph', 'ranked', 'discovery', 'gather'])
    @pytest.mark.parametrize('change', ['source', 'ledger', 'registry', 'same-size-graph'])
    def test_generation_covers_evidence_resolution(self, tmp_path, monkeypatch, operation, change):
        make_fixture(tmp_path)
        original = EvidenceReader.read
        changed = False

        def race(reader, path, expected):
            nonlocal changed
            data = original(reader, path, expected)
            if not changed:
                changed = True
                if change == 'source':
                    (tmp_path / path).write_bytes(b'changed')
                elif change == 'ledger':
                    (tmp_path / 'migration').mkdir()
                    (tmp_path / 'migration/conversion.json').write_text('{"outputs":{}}')
                elif change == 'registry':
                    create_note(tmp_path, 'New note head')
                else:
                    graph = tmp_path / 'graph/claims.trig'
                    before = graph.stat()
                    graph.write_bytes(graph.read_bytes().replace(b'Orion', b'Other'))
                    os.utime(graph, ns=(before.st_atime_ns, before.st_mtime_ns))
            return data

        monkeypatch.setattr(EvidenceReader, 'read', race)
        with pytest.raises(DatasetChanged, match='changed.*retry'):
            if operation == 'graph':
                retrieve(tmp_path, SEED)
            elif operation == 'ranked':
                retrieve(tmp_path, SEED, question='Orion retries', mode='hybrid')
            elif operation == 'discovery':
                discover(tmp_path, 'Orion retries')
            else:
                gather(tmp_path, [SEED], 'Orion retries')
        assert changed

    def test_no_new_grant_from_changed_or_denied_file(self, tmp_path, monkeypatch):
        saved = create_note(tmp_path, 'Permitted reading', title='Permitted')
        hidden = create_note(tmp_path, 'Do not read this body')
        denied = {
            tmp_path / hidden['body_path'],
            tmp_path / 'notes/revisions' / (hidden['revision'].split(':')[-1] + '.json'),
        }
        old = Path.open

        def guarded(path, *args, **kwargs):
            assert path not in denied
            return old(path, *args, **kwargs)

        monkeypatch.setattr(Path, 'open', guarded)
        scope = AccessScope(revisions=((saved['revision'], saved['body_sha256']),))
        assert retrieve(tmp_path, saved['note'], scope=scope)['sources']

    def test_short_lived_overlay_cannot_escape_directory_checks(self, tmp_path, monkeypatch):
        make_fixture(tmp_path)
        ephemeral = tmp_path / 'graph/temporary.trig'
        resolve = assertions.GraphInputs.resolve
        entries = context.entries

        def publish(path):
            ephemeral.write_bytes(
                b'<urn:knot:metadata> { <urn:test> <urn:property> "temporary" . }'
            )
            return resolve(path)

        def withdraw(store):
            ephemeral.unlink()
            return entries(store)

        monkeypatch.setattr(assertions.GraphInputs, 'resolve', publish)
        monkeypatch.setattr(context, 'entries', withdraw)
        with pytest.raises(DatasetChanged, match='retry'):
            retrieve(tmp_path, SEED)

    def test_native_replacement_even_with_identical_bytes_requires_retry(
        self, tmp_path, monkeypatch
    ):
        saved = create_note(tmp_path, 'Reference text')
        from knot.writing import sources

        original = sources.add_note_sources

        def swap(*args, **kwargs):
            original(*args, **kwargs)
            path = tmp_path / 'notes/revisions' / (saved['revision'].split(':')[-1] + '.json')
            temporary = path.with_suffix('.new')
            temporary.write_bytes(path.read_bytes())
            temporary.replace(path)

        monkeypatch.setattr(sources, 'add_note_sources', swap)
        with pytest.raises(DatasetChanged, match='retry'):
            retrieve(tmp_path, saved['note'])

    def test_first_graph_directory_cannot_appear_only_during_replay(self, tmp_path, monkeypatch):
        create_note(tmp_path, 'No graph yet')
        overlay = tmp_path / 'graph/transient.trig'
        resolve, entries = assertions.GraphInputs.resolve, context.entries

        def publish(path):
            overlay.parent.mkdir()
            overlay.write_bytes(b'<urn:knot:metadata> { <urn:a> <urn:b> "temporary" . }')
            return resolve(path)

        def withdraw(store):
            assert len(store) == 1
            overlay.unlink()
            overlay.parent.rmdir()
            return entries(store)

        monkeypatch.setattr(assertions.GraphInputs, 'resolve', publish)
        monkeypatch.setattr(context, 'entries', withdraw)
        with pytest.raises(DatasetChanged, match='retry'):
            context._prepare(tmp_path)

    def test_first_registry_cannot_appear_only_during_projection(self, tmp_path, monkeypatch):
        from knot.writing import sources

        saved = create_note(tmp_path, 'Staged body')
        registry = tmp_path / 'notes/registry.json'
        contents = registry.read_bytes()
        registry.unlink()
        add = sources.add_note_sources

        def transient(*args, **kwargs):
            registry.write_bytes(contents)
            add(*args, **kwargs)
            registry.unlink()

        monkeypatch.setattr(sources, 'add_note_sources', transient)
        with pytest.raises(DatasetChanged, match='retry'):
            retrieve(tmp_path, saved['note'])

    def test_checked_native_input_cannot_be_redirected(self, tmp_path):
        saved = create_note(tmp_path, 'Verified')
        path = tmp_path / 'notes/revisions' / (saved['revision'].split(':')[-1] + '.json')
        actual = tmp_path / 'copy'
        path.rename(actual)
        path.symlink_to(actual)
        with pytest.raises(ValueError, match='Unsafe dataset path'):
            retrieve(tmp_path, saved['note'])

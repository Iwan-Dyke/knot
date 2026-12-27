"""Reproduce the local read costs using only fresh, source-backed synthetic datasets."""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from knot.graph.rdf import ATTRIBUTED, DERIVED, RDF_TYPE, VOCAB, Dataset
from knot.interfaces.library_server import LibraryHandler, LibraryServer
from knot.presentation.library import render_snapshot
from knot.presentation.library_snapshot import build_snapshot, input_signature
from knot.retrieval_engine.context import _prepare
from knot.retrieval_engine.service import retrieve
from knot.reviewing.writer import decide
from knot.shared.storage import digest
from knot.writing.notes import create_note, save_note


def populate(root: Path, count: int) -> None:
    graph = Dataset()
    (root / 'sources').mkdir()
    (root / 'graph').mkdir()
    for index in range(count):
        claim = f'urn:example:claim:{index}'
        pin = f'{claim}:evidence'
        source = f'sources/report-{index}.md'
        quote = f'Garden {index} depends on tank {index // 3}.'
        raw = (quote + '\n' + 'Observation in the garden. ' * 80).encode()
        (root / source).write_bytes(raw)
        revision = 'urn:example:revision:' + digest(raw)
        graph.add(
            f'urn:example:garden:{index}',
            VOCAB + 'dependsOn',
            f'urn:example:tank:{index // 3}',
            graph=claim,
        )
        graph.add(claim, RDF_TYPE, VOCAB + 'Assertion')
        graph.add(claim, DERIVED, pin)
        graph.add(claim, ATTRIBUTED, 'urn:example:author')
        graph.add(claim, VOCAB + 'generatedAt', '2026-01-01T00:00:00Z', literal=True)
        graph.add(pin, VOCAB + 'revision', revision)
        for field, value in [
            ('reviewStatus', 'Unreviewed'),
            ('lifecycle', 'Active'),
            ('origin', 'Explicit'),
        ]:
            graph.add(claim, VOCAB + field, VOCAB + value)
        for subject, field, value in [
            (claim, 'subjectLabel', f'Garden {index}'),
            (claim, 'objectLabel', f'Tank {index // 3}'),
            (claim, 'rationale', 'Recorded dependency'),
            (pin, 'quote', quote),
            (pin, 'locatorKind', 'source_line'),
            (pin, 'characterOffset', '0'),
            (pin, 'startLine', '1'),
            (revision, 'sha256', digest(raw)),
            (revision, 'snapshotPath', source),
        ]:
            graph.add(subject, VOCAB + field, value, literal=True)
    (root / 'graph/claims.trig').write_text(graph.text())
    for index in range(min(count, 10)):
        decide(
            root,
            f'urn:example:claim:{index}',
            'reject' if index % 3 == 1 else 'accept',
            reviewer='Test owner',
            reason='Synthetic decision',
        )
    for index in range(count // 2):
        body = f'Plot {index}.\n' + 'Measurements were taken before the trial. ' * 48
        saved = create_note(root, body, title=f'Plot {index}')
        if index % 4 == 0:
            save_note(root, saved['note'], body + '\nSecond reading.', expected=saved['revision'])


def elapsed_ms(run: Callable[[], object], repetitions: int) -> float:
    results = []
    for _ in range(repetitions):
        start = time.perf_counter()
        run()
        results.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(results), 2)


def writer_delay(server: LibraryServer) -> tuple[float, int]:
    """Block only the response transport for 150 ms. Measure writer lock availability."""
    started = threading.Event()
    wire = 0

    class Transport:
        def write(self, body: bytes) -> int:
            nonlocal wire
            wire = len(body)
            started.set()
            time.sleep(0.15)
            return wire

    handler = object.__new__(LibraryHandler)
    handler.server = server
    handler.command = 'GET'
    handler._route = lambda: ('api/snapshot', {})
    handler.send_response = lambda status: None
    handler.send_header = lambda name, value: None
    handler.end_headers = lambda: None
    handler.wfile = Transport()
    worker = threading.Thread(target=handler.do_GET)
    worker.start()
    if not started.wait(30):
        raise TimeoutError('Viewer measurement did not start')
    start = time.perf_counter()
    with server.lock:
        delay = time.perf_counter() - start
    worker.join()
    if wire < 1024:
        raise ValueError('Expected a complete snapshot response')
    return delay * 1000, wire


def measure(count: int, repetitions: int) -> dict[str, int | float]:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        populate(root, count)
        with LibraryServer(root) as server:
            model = server.snapshot()
            assert len(model['claims']) == count - len(range(1, min(10, count), 3))
            assert len(model['notes']) == count // 2
            assert len(model['reviews']) == min(count, 10)
            assert len(model['historical_claims']) == min(count, 10)
            assert len(model['sources']) == count + count // 2
            stalls = [writer_delay(server) for _ in range(repetitions)]
            result = {
                'claims': count,
                'notes': count // 2,
                'files': sum(p.is_file() for p in root.rglob('*')),
                'snapshot_bytes': stalls[0][1],
                'reviews': len(model['reviews']),
                'sources': len(model['sources']),
                'offline_html_bytes': len(render_snapshot(model).encode()),
                'prepare_ms': elapsed_ms(lambda: _prepare(root), repetitions),
                'retrieve_ms': elapsed_ms(
                    lambda: retrieve(root, 'urn:example:garden:0'), repetitions
                ),
                'signature_ms': elapsed_ms(lambda: input_signature(root), repetitions),
                'snapshot_ms': elapsed_ms(
                    lambda: build_snapshot(root, render_html=False), repetitions
                ),
                'warm_viewer_ms': elapsed_ms(server.snapshot, repetitions),
                'writer_wait_ms': round(statistics.median(d for d, _ in stalls), 3),
            }
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sizes', type=int, nargs='+', default=[100, 500])
    parser.add_argument('--repetitions', type=int, default=5)
    args = parser.parse_args()
    if min(args.sizes) < 2 or args.repetitions < 1:
        parser.error('Choose at least two claims and one repetition')
    for size in args.sizes:
        print(json.dumps(measure(size, args.repetitions)), flush=True)


if __name__ == '__main__':
    main()

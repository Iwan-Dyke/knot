"""Persist human review decisions as immutable RDF events."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import tempfile
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from pyoxigraph import Literal, NamedNode, RdfFormat, Store

from knot.evidence.pins import SourcePin, validate_pins
from knot.graph.rdf import (
    ATTRIBUTED,
    DERIVED,
    META,
    RDF_TYPE,
    VOCAB,
    Dataset,
    one,
    term_value,
    values,
)
from knot.graph.relationships import validate_relationship
from knot.graph.review_order import START
from knot.graph.review_state import EVENTS as EVENTS
from knot.graph.review_state import ReviewEvent, replay_reviews, review_frontier
from knot.graph.review_state import apply_reviews as apply_reviews
from knot.graph.review_state import fingerprint as fingerprint
from knot.graph.review_state import inspect_assertion as inspect_assertion
from knot.graph.review_state import read_events as read_events
from knot.graph.review_state import set_value as set_value
from knot.shared.datasets import cli_data_root
from knot.shared.publication import dataset_lock
from knot.shared.storage import digest, managed_path, unique_fields


def _sync_directory(path: Path) -> None:
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def write_bytes(path: Path, content: bytes) -> None:
    """Durably publish one immutable event without replacing an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _sync_directory(path.parent.parent)
    # Stage in the excluded runtime directory. A crash leaves no incomplete
    # authoritative event and a Git push cannot carry a stray staging file.
    root = path.parents[2]
    staging = managed_path(root, '.local-runtime')
    staging.mkdir(mode=0o700, exist_ok=True)
    _sync_directory(root)
    with tempfile.NamedTemporaryFile(dir=staging, prefix='review-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.link(temporary, path)
            _sync_directory(path.parent)
        finally:
            temporary.unlink(missing_ok=True)
            _sync_directory(staging)


class ApprovalSession:
    """History and source metadata for successive approvals of one verified snapshot."""

    def __init__(self, root: Path, version: str) -> None:
        self.root = root.resolve()
        self.version = version
        self.store: Store | None = None
        self.previous = START
        self.native: Store | None = None
        self.appended: tuple[Path, str] | None = None

    def native_sources(self, store: Store) -> Store:
        """Keep adapter metadata out of the original assertion fingerprints."""
        from knot.graph.note_sources import add_note_sources

        if self.native is None:
            verification = Store()
            verification.extend(store.quads_for_pattern(None, None, None, META))
            # All cited revisions have a snapshot registration, including old
            # heads. Project them once, then reread each citation on every save.
            add_note_sources(self.root, verification, verification, {})
            self.native = verification
        return self.native


def _verify_evidence(
    root: Path,
    store: Store,
    action: str,
    evidence_items: list[dict[str, str]],
    additional_sources: list[SourcePin],
    session: ApprovalSession | None,
) -> None:
    """Recheck acceptance evidence strictly and keep rejection available for bad locators."""
    if action in ('accept', 'correct'):
        from knot.evidence.note_schema import REVISION
        from knot.evidence.reader import EvidenceReader
        from knot.graph.note_sources import add_note_sources

        if not evidence_items:
            raise ValueError('Acceptance and correction require source evidence')
        revisions = {
            one(store, evidence['id'], VOCAB + 'revision').value for evidence in evidence_items
        }
        for pin in additional_sources:
            # Corrections may extend context within registered immutable sources;
            # they cannot ingest a new revision or silently change its source hash.
            if one(store, pin['revision'], VOCAB + 'sha256').value != pin['sha256']:
                raise ValueError('Additional correction source hash mismatch')
            revisions.add(pin['revision'])
        native = sorted(r for r in revisions if r.startswith(REVISION))
        if native and session is not None:
            store = session.native_sources(store)
        else:
            for revision in native:
                add_note_sources(root, store, store, {}, note_revision=revision)
        reader = EvidenceReader(root, store)
        for evidence in evidence_items:
            reader.citation(evidence['id'])
        if additional_sources:
            from knot.curating.provenance import validate_sources

            validate_sources(root, additional_sources, reader=reader)
    else:
        for evidence in evidence_items:
            snapshot = managed_path(root, evidence['snapshot'])
            if (
                not snapshot.is_relative_to(root.resolve())
                or digest(snapshot.read_bytes()) != evidence['sha256']
            ):
                raise ValueError('Evidence snapshot missing, unsafe or changed')
            if snapshot.suffix.lower() in ('.org', '.md', '.txt') and evidence[
                'quote'
            ] not in snapshot.read_bytes().decode('utf-8-sig'):
                raise ValueError('Evidence quotation does not match its source')


def _replacement_object(replacement: dict[str, Any]) -> NamedNode | Literal:
    literal = replacement.get('object_is_literal', False)
    if type(literal) is not bool:
        raise ValueError('Replacement object_is_literal must be a boolean')
    value = replacement['object']
    datatype = replacement.get('object_datatype')
    language = replacement.get('object_language')
    if datatype is not None or language is not None:
        if not literal or (datatype is not None and language is not None):
            raise ValueError('Choose one datatype or language for a literal replacement')
        if not isinstance(datatype or language, str) or not (datatype or language):
            raise ValueError('A literal datatype or language must be nonempty text')
        return (
            Literal(value, datatype=NamedNode(datatype))
            if datatype
            else Literal(value, language=language)
        )
    return Literal(value) if literal else NamedNode(value)


def _add_correction(
    dataset: Dataset,
    store: Store,
    target: str,
    event_id: str,
    generated_at: str,
    replacement: dict[str, Any],
    additional_sources: list[SourcePin],
    accept_replacement: bool,
) -> str:
    new_id = event_id + ':replacement'
    dataset.add(event_id, VOCAB + 'replacement', new_id, graph=EVENTS.value)
    dataset.add(new_id, VOCAB + 'supersedes', target)
    obj = _replacement_object(replacement)
    dataset.add(
        replacement['subject'],
        replacement['predicate'],
        obj if isinstance(obj, Literal) else obj.value,
        graph=new_id,
    )
    for key, value in [
        ('reviewStatus', 'Accepted' if accept_replacement else 'Unreviewed'),
        ('origin', 'Inferred'),
        ('lifecycle', 'Active'),
    ]:
        dataset.add(new_id, VOCAB + key, VOCAB + value)
    dataset.add(new_id, RDF_TYPE, VOCAB + 'Assertion')
    # Corrections must stay in the original view and framework scope.
    for key in ('recordKind', 'framework'):
        for term in values(store, target, VOCAB + key):
            dataset.add(new_id, VOCAB + key, term.value)
    for key, value in [
        ('subjectLabel', replacement['subject_label']),
        ('objectLabel', replacement['object_label']),
        ('rationale', replacement['rationale']),
        ('generatedAt', generated_at),
    ]:
        dataset.add(new_id, VOCAB + key, value, literal=True)
    dataset.add(new_id, ATTRIBUTED, event_id)
    for evidence in values(store, target, DERIVED):
        dataset.add(new_id, DERIVED, evidence.value)
    for index, pin in enumerate(additional_sources):
        eid = event_id + f':evidence:{index}'
        dataset.add(new_id, DERIVED, eid)
        dataset.add(eid, VOCAB + 'revision', pin['revision'])
        for key, field in (
            ('quote', pin['quote']),
            ('characterOffset', pin['character_offset']),
            ('startLine', pin['start_line']),
            ('locatorKind', 'correction_context'),
        ):
            dataset.add(eid, VOCAB + key, field, literal=True)
    return new_id


def _validate_decision(
    action: str,
    reviewer: str,
    reason: str,
    replacement: dict[str, Any] | None,
    accept_replacement: bool,
) -> None:
    if not all(
        isinstance(value, str) and value.strip() for value in (reviewer, reason)
    ) or action not in ('accept', 'reject', 'correct'):
        raise ValueError('A valid action, reviewer and reason are required')
    if type(accept_replacement) is not bool or (accept_replacement and action != 'correct'):
        raise ValueError('accept_replacement must be a boolean for a correction')
    if action == 'correct':
        required = ('subject', 'predicate', 'object', 'subject_label', 'object_label', 'rationale')
        if not isinstance(replacement, dict) or any(
            not isinstance(replacement.get(key), str) or not replacement[key].strip()
            for key in required
        ):
            raise ValueError(f'Replacement requires: {", ".join(required)}')
        validate_relationship(
            NamedNode(replacement['subject']),
            NamedNode(replacement['predicate']),
            _replacement_object(replacement),
        )


def _correction_sources(replacement: dict[str, Any]) -> list[SourcePin]:
    sources = replacement.get('additional_sources', [])
    if not isinstance(sources, list):
        raise ValueError('Additional correction sources must be a list of source pins')
    if sources:
        validate_pins(sources)
    return sources


def decide(
    root: str | Path,
    target: str,
    action: str,
    *,
    reviewer: str,
    reason: str,
    replacement: dict[str, Any] | None = None,
    accept_replacement: bool = False,
    expected: str | None = None,
    check_current: Callable[[], None] | None = None,
    session: ApprovalSession | None = None,
    expected_frontier: str | None = None,
) -> dict[str, str]:
    from knot.graph.query import load_store

    root = Path(root).resolve()
    # A viewer can compare the frontier separately only when it also checks
    # the fingerprint of the entire displayed dataset under this lock.
    if expected_frontier is not None and check_current is None:
        raise ValueError('A review frontier requires a guarded snapshot')
    if session is not None and (
        action != 'accept'
        or check_current is None
        or (expected is None and expected_frontier is None)
        or root != session.root
    ):
        raise ValueError('An approval session requires a guarded claim approval')
    _validate_decision(action, reviewer, reason, replacement, accept_replacement)
    directory = managed_path(root, 'reviews/events')
    directory.mkdir(parents=True, exist_ok=True)
    with dataset_lock(root), managed_path(root, 'reviews/.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if session is not None and session.store is not None:
            store, previous = session.store, session.previous
        else:
            events = read_events(root)
            store = load_store(
                root / 'graph', history=True, include_notes=False, review_events=events
            )
            previous = events[-1]['id'] if events else START
        detail = inspect_assertion(store, target)
        if detail['lifecycle'] != 'Active':
            raise ValueError('Cannot review a superseded assertion')
        if (expected is not None and expected != detail['latest_event']) or (
            expected_frontier is not None and expected_frontier != review_frontier(store)
        ):
            raise ValueError('Review state changed; inspect the assertion again')
        additional_sources = (
            _correction_sources(replacement)
            if action == 'correct' and replacement is not None
            else []
        )
        # Outside a session the adapter can reuse this private store after pinning the RDF.
        original = fingerprint(store, target)
        _verify_evidence(root, store, action, detail['evidence'], additional_sources, session)
        event_id = 'urn:knot:review:' + str(uuid4())
        dataset = Dataset()
        data = {
            'target': target,
            'fingerprint': original,
            'action': action,
            'reviewer': reviewer,
            'reason': reason,
            'time': datetime.now(timezone.utc).isoformat(),
            'previous': previous,
        }
        dataset.add(event_id, RDF_TYPE, VOCAB + 'ReviewEvent', graph=EVENTS.value)
        for key, value in data.items():
            dataset.add(
                event_id,
                VOCAB + key,
                value,
                literal=key not in ('target', 'previous'),
                graph=EVENTS.value,
            )
        if action == 'correct' and replacement is not None:
            data['replacement_id'] = _add_correction(
                dataset,
                store,
                target,
                event_id,
                data['time'],
                replacement,
                additional_sources,
                accept_replacement,
            )
        serialised = dataset.text().encode()
        validation = Store()
        validation.load(input=serialised, format=RdfFormat.TRIG)
        path = managed_path(root, 'reviews/events/' + event_id.rsplit(':', 1)[-1] + '.trig')
        result = {'id': event_id, **data}
        if session is not None:
            # Do not reuse the staged state on a conflict or a failed write.
            session.store = None
            event = cast(ReviewEvent, {**result, 'store': validation})
            replay_reviews(store, [event], history=True)
        if check_current is not None:
            # A viewer also guards changes to the dataset outside the event chain.
            check_current()
        write_bytes(path, serialised)
        if session is not None:
            session.store, session.previous = store, event_id
            session.appended = path.relative_to(root), digest(serialised)
        return result


def main() -> None:
    from knot.graph.query import load_store

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    listing = sub.add_parser('list')
    listing.add_argument('--status', choices=['Accepted', 'Rejected', 'Unreviewed'])
    listing.add_argument('--history', action='store_true', help='Include superseded assertions')
    sub.add_parser('summary')
    show = sub.add_parser('show')
    show.add_argument('assertion')
    for action in ('accept', 'reject', 'correct'):
        command = sub.add_parser(action)
        command.add_argument('assertion')
        command.add_argument('--reviewer', required=True)
        command.add_argument('--reason', required=True)
        command.add_argument(
            '--expected', help='Expected review state from inspection, for concurrent edits'
        )
        if action == 'correct':
            command.add_argument('--replacement', required=True, type=Path)
            command.add_argument('--accept-replacement', action='store_true')
    args = parser.parse_args()
    args.data_root = cli_data_root(parser, args.data_root)
    try:
        if args.action in ('list', 'show', 'summary'):
            store = load_store(args.data_root / 'graph', history=True, include_notes=False)
            if args.action == 'summary':
                counts: Counter[str] = Counter()
                for quad in store.quads_for_pattern(
                    None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META
                ):
                    detail = inspect_assertion(store, term_value(quad.subject))
                    counts[
                        detail['status'] if detail['lifecycle'] == 'Active' else 'Superseded'
                    ] += 1
                print(json.dumps(dict(sorted(counts.items())), indent=2))
            elif args.action == 'show':
                print(
                    json.dumps(
                        inspect_assertion(store, args.assertion), indent=2, ensure_ascii=False
                    )
                )
            else:
                for quad in store.quads_for_pattern(
                    None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META
                ):
                    detail = inspect_assertion(store, term_value(quad.subject))
                    if not args.history and detail['lifecycle'] != 'Active':
                        continue
                    if args.status is None or detail['status'] == args.status:
                        print(
                            json.dumps(
                                {
                                    key: detail[key]
                                    for key in (
                                        'id',
                                        'status',
                                        'lifecycle',
                                        'subject_label',
                                        'object_label',
                                    )
                                },
                                ensure_ascii=False,
                            )
                        )
        else:
            replacement = (
                json.loads(args.replacement.read_text(), object_pairs_hook=unique_fields)
                if args.action == 'correct'
                else None
            )
            print(
                json.dumps(
                    decide(
                        args.data_root,
                        args.assertion,
                        args.action,
                        reviewer=args.reviewer,
                        reason=args.reason,
                        replacement=replacement,
                        accept_replacement=getattr(args, 'accept_replacement', False),
                        expected=args.expected,
                    ),
                    indent=2,
                )
            )
    except (ValueError, OSError) as error:
        parser.exit(1, f'Review failed: {error}\n')


if __name__ == '__main__':
    main()

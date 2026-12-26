"""Persist human review decisions as immutable RDF events."""

from __future__ import annotations

import argparse
import fcntl
import json
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from pyoxigraph import Literal, NamedNode, RdfFormat, Store

from knot.curating.provenance import SourcePin
from knot.curating.rules import validate_relationship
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
    write_bytes,
)
from knot.reviewing.state import EVENTS as EVENTS
from knot.reviewing.state import apply_reviews as apply_reviews
from knot.reviewing.state import fingerprint as fingerprint
from knot.reviewing.state import inspect_assertion as inspect_assertion
from knot.reviewing.state import read_events as read_events
from knot.reviewing.state import set_value as set_value
from knot.shared.datasets import cli_data_root
from knot.shared.storage import digest, managed_path


def _verify_evidence(
    root: Path,
    store: Store,
    action: str,
    evidence_items: list[dict[str, str]],
    additional_sources: list[SourcePin],
) -> None:
    """Recheck acceptance evidence strictly and keep rejection available for bad locators."""
    if action in ('accept', 'correct'):
        from knot.retrieval_engine.evidence import _Evidence
        from knot.writing.notes import REVISION
        from knot.writing.sources import add_note_sources

        if not evidence_items:
            raise ValueError('Acceptance and correction require source evidence')
        # Native adapter metadata belongs only in this verification view;
        # fingerprints must retain the original, replayable assertion inputs.
        verification = Store()
        for quad in store:
            verification.add(quad)
        revisions = {
            one(store, evidence['id'], VOCAB + 'revision').value for evidence in evidence_items
        }
        for pin in additional_sources:
            # Corrections may extend context within registered immutable sources;
            # they cannot ingest a new revision or silently change its source hash.
            if one(store, pin['revision'], VOCAB + 'sha256').value != pin['sha256']:
                raise ValueError('Additional correction source hash mismatch')
            revisions.add(pin['revision'])
        for revision in sorted(revisions):
            if revision.startswith(REVISION):
                add_note_sources(root, verification, verification, {}, note_revision=revision)
        reader = _Evidence(root, verification)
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
) -> dict[str, str]:
    from knot.graph.query import load_store

    root = Path(root).resolve()
    if not reviewer.strip() or not reason.strip() or action not in ('accept', 'reject', 'correct'):
        raise ValueError('A valid action, reviewer and reason are required')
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
    directory = managed_path(root, 'reviews/events')
    directory.mkdir(parents=True, exist_ok=True)
    with managed_path(root, 'reviews/.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        store = load_store(root / 'graph', history=True, include_notes=False)
        detail = inspect_assertion(store, target)
        if detail['lifecycle'] != 'Active':
            raise ValueError('Cannot review a superseded assertion')
        events = read_events(root)
        previous = events[-1]['id'] if events else 'urn:knot:review:start'
        if expected is not None and expected != previous:
            raise ValueError('Review state changed; inspect the assertion again')
        additional_sources: list[SourcePin] = []
        if action == 'correct' and replacement is not None:
            additional_sources = replacement.get('additional_sources', [])
            if not isinstance(additional_sources, list):
                raise ValueError('Additional correction sources must be a list of source pins')
            if additional_sources:
                from knot.curating.provenance import _validate_pins

                _validate_pins(additional_sources)
        _verify_evidence(root, store, action, detail['evidence'], additional_sources)
        event_id = 'urn:knot:review:' + str(uuid4())
        dataset = Dataset()
        data = {
            'target': target,
            'fingerprint': fingerprint(store, target),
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
        if check_current is not None:
            # A viewer also guards changes to the dataset outside the event chain.
            check_current()
        write_bytes(path, serialised)
        return {'id': event_id, **data}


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
            '--expected', help='Expected latest review event, for concurrent edits'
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
                json.loads(args.replacement.read_text()) if args.action == 'correct' else None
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

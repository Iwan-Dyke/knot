"""Regenerate a reviewed import binding without re-extracting unrelated source documents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pyoxigraph import Literal, NamedNode, Quad, RdfFormat, Store

from knot.graph.rdf import META, VOCAB, Dataset, one, term_value, values
from knot.ingestion.migrate import _add_bindings, _report, curation_directory, proposal_id
from knot.shared.storage import digest, managed_path, unique_fields


def catalogue(root: Path) -> tuple[Path, dict[str, Any]]:
    path = managed_path(root, curation_directory(root).relative_to(root) / 'entities.json')
    if not path.is_file():
        raise ValueError('This proposal has no imported identity catalogue')
    data = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
    if not isinstance(data, dict) or not isinstance(data.get('bindings'), list):
        raise ValueError('Invalid identity catalogue')
    for entry in data['bindings']:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get('status', 'unreviewed'), str)
            or any(
                not isinstance(entry.get(key), str) or not entry[key].strip()
                for key in ('source_sha256', 'label', 'entity_id', 'rationale')
            )
        ):
            raise ValueError('Invalid binding in the identity catalogue')
    return path, data


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def verify_identity_changes(root: Path, original: Store, incoming: Store) -> None:
    """A changed binding must reproduce the catalogue, even in supplementary RDF."""

    def proposals(store: Store) -> set[Quad]:
        return {
            field
            for row in store.quads_for_pattern(None, NamedNode(VOCAB + 'sourceEntity'), None, META)
            for field in store.quads_for_pattern(row.subject, None, None, META)
        }

    before, after = proposals(original), proposals(incoming)
    if before == after:
        return
    # A decision is immutable even though the catalogue itself is regenerated.
    # Pending proposals may become decided, but an accepted/rejected binding
    # cannot disappear or have its recorded decision rewritten on refresh.
    decided = {
        field.subject
        for field in before
        if field.predicate == NamedNode(VOCAB + 'reviewStatus')
        and field.object in (NamedNode(VOCAB + 'Accepted'), NamedNode(VOCAB + 'Rejected'))
    }
    if not {field for field in before if field.subject in decided} <= after:
        raise ValueError('Incoming identity catalogue would rewrite a reviewed binding')

    # Re-publishing the same reviewer and timestamp cannot convert a rejection
    # into acceptance for the same source-scoped mention and destination.
    def decision_key(store: Store, subject: str) -> tuple[str, ...] | None:
        fields = ('sourceEntity', 'entity', 'reviewer', 'time')
        if any(len(values(store, subject, VOCAB + key)) != 1 for key in fields):
            return None
        return tuple(one(store, subject, VOCAB + key).value for key in fields)

    rejected = {
        key
        for item in decided
        if one(original, item.value, VOCAB + 'reviewStatus').value == VOCAB + 'Rejected'
        and (key := decision_key(original, item.value)) is not None
    }
    for field in after:
        if (
            field.predicate == NamedNode(VOCAB + 'reviewStatus')
            and field.object == NamedNode(VOCAB + 'Accepted')
            and field.subject not in decided
            and decision_key(incoming, field.subject.value) in rejected
        ):
            raise ValueError('A rejected identity decision cannot authorise acceptance')
    _, data = catalogue(root)
    dataset = Dataset()
    _add_bindings(dataset, data['bindings'])
    expected = Store()
    expected.load(input=dataset.text(), format=RdfFormat.TRIG)
    if after != set(expected):
        raise ValueError('Incoming bindings disagree with the identity catalogue')
    # The proposal ID covers the entire binding. Leave historical imports
    # intact, but never infer attribution for a new decision on refresh.
    existing = {field.subject for field in before}
    for item in data['bindings']:
        if (
            item.get('status', 'unreviewed').lower() in ('accepted', 'rejected')
            and NamedNode(proposal_id(item)) not in existing
            and not {'reviewer', 'time'} <= item.keys()
        ):
            raise ValueError('An incoming identity decision needs a reviewer and time')


def _projection(
    graph: bytes, before: list[dict[str, Any]], after: list[dict[str, Any]]
) -> tuple[bytes, int]:
    """Use the migrator's own serializer and refuse any non-reproducible input."""
    store = Store()
    store.load(input=graph, format=RdfFormat.TRIG)
    proposals = {
        q.subject
        for q in store.quads_for_pattern(None, NamedNode(VOCAB + 'sourceEntity'), None, META)
    }
    dataset = Dataset()
    for quad in store:
        if not isinstance(quad.graph_name, NamedNode):
            raise ValueError('The import contains an unexpected graph. Reconcile the import first.')
        if quad.graph_name == META and quad.subject in proposals:
            continue
        dataset.add(
            term_value(quad.subject),
            quad.predicate.value,
            quad.object if isinstance(quad.object, Literal) else term_value(quad.object),
            graph=quad.graph_name.value,
        )
    # The entire original import must round-trip, including the original proposals.
    metadata = dataset.graphs[META.value].copy()
    _add_bindings(dataset, before)
    if dataset.text().encode() != graph:
        raise ValueError('The import and catalogue disagree. Reconcile with just migrate first.')
    dataset.graphs[META.value] = metadata
    _add_bindings(dataset, after)
    result = dataset.text().encode()
    check = Store()
    check.load(input=result, format=RdfFormat.TRIG)
    return result, len(check)


def binding_outputs(
    root: Path, path: Path, data: dict[str, Any], bindings: list[dict[str, Any]]
) -> dict[Path, bytes]:
    """Prepare only the catalogue and its affected migration outputs before publication."""
    ledger_path = managed_path(root, 'migration/conversion.json')
    graph_path = managed_path(root, 'graph/knowledge.trig')
    report_path = managed_path(root, 'migration/REPORT.md')
    if not all(p.is_file() for p in (ledger_path, graph_path, report_path)):
        raise ValueError(
            'The required import outputs are missing. Reconcile with just migrate first.'
        )
    ledger = json.loads(ledger_path.read_bytes(), object_pairs_hook=unique_fields)
    graph = graph_path.read_bytes()
    try:
        original = ledger['outputs']['graph/knowledge.trig']
        report = _report(ledger['summary'], ledger['revisions'])
    except (KeyError, AttributeError, TypeError) as error:
        raise ValueError(
            'The conversion ledger is incomplete. Reconcile the import first.'
        ) from error
    if original != digest(graph) or report_path.read_bytes() != report:
        raise ValueError('The generated import has changed. Reconcile with just migrate first.')
    updated, count = _projection(graph, data['bindings'], bindings)
    ledger['outputs']['graph/knowledge.trig'] = digest(updated)
    ledger['summary']['rdf_quads'] = count
    return {
        path: json_bytes({**data, 'bindings': bindings}),
        graph_path: updated,
        ledger_path: json_bytes(ledger),
        report_path: _report(ledger['summary'], ledger['revisions']),
    }

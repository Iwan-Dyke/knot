"""Read-only integrity checks and heuristic curation warnings for the whole dataset."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pyoxigraph import NamedNode, Store

from knot.curating.evidence_accounts import annotate_accounts
from knot.curating.provenance import validate_sources
from knot.curating.rules import ACTOR_TYPES as ACTOR_TYPES
from knot.curating.rules import SPECIFIC_TYPES as SPECIFIC_TYPES
from knot.diagnostics.captions import audit_captions
from knot.diagnostics.graph_audit import GraphAudit, SetsById, audit_graph
from knot.diagnostics.names import NameAudit, audit_names, audit_semantics
from knot.diagnostics.names import name_warnings as name_warnings
from knot.diagnostics.reports import READ_ERRORS, Counts, Report, Reporter, _diagnostics
from knot.diagnostics.reports import REPORT_VERSION as REPORT_VERSION
from knot.diagnostics.reports import RULESET_VERSION as RULESET_VERSION
from knot.diagnostics.reports import compare_reports as compare_reports
from knot.evidence.reader import EvidenceReader
from knot.evidence.revisions import Note, Registry, read_history, read_registry
from knot.graph.note_entities import canonical_entities, load_entity_view
from knot.graph.note_sources import add_audit_sources
from knot.graph.rdf import (
    META,
    VOCAB,
    one,
    term_value,
    values,
)
from knot.shared.datasets import cli_data_root
from knot.shared.storage import digest, managed_path

AI_AUTHORS = {'codex', 'kiro', 'sage', 'chatgpt'}
CONVERSATIONAL = re.compile(
    r'\b(can you add|please add|add (?:an? |the )?(?:edge|link)|'
    r'add (?:this|that|some more)|needs? to be made|add to the graph|'
    r'separate (?:notes|entities)|separte (?:notes|entities))\b',
    re.IGNORECASE,
)


def _navigation_index_source(saved: Note) -> bool:
    """Only explicitly identified link indexes are exempt from curation warnings.

    Their content is a browsing aid, not an independently accepted claim.
    This does not add provenance or make a source note into a curated note.
    An AI-written summary without these structural signals is still warned.
    """
    navigation = saved.get('navigation') or {}
    return (
        (saved.get('reason') or '').casefold().startswith('navigation for ')
        and saved.get('kind') in (None, 'Unspecified')
        and not saved.get('entities')
        and bool(navigation.get('links'))
        and not navigation.get('declarations')
    )


@dataclass(frozen=True)
class _NoteAudit:
    revisions: dict[str, Note]
    bodies: SetsById
    current: list[Note]


def _load_notes(
    root: Path, counts: Counts, report: Reporter
) -> tuple[Registry, dict[str, list[Note]], _NoteAudit]:
    revisions: dict[str, Note] = {}
    bodies: SetsById = defaultdict(set)
    try:
        registry = read_registry(root)
    except READ_ERRORS as error:
        report('errors', 'invalid_note_registry', 'notes/registry.json', error)
        registry = {'schema_version': 2, 'notes': {}, 'history': {}}
    counts['native_notes'] = len(registry['notes'])
    histories = {}
    for note in sorted(registry['notes']):
        try:
            history = read_history(root, note, registry)
        except READ_ERRORS as error:
            report('errors', 'invalid_note_history', note, error)
            continue
        histories[note] = history
        for saved in history:
            revision = saved['revision']
            revisions[revision] = saved
            bodies[saved['body_sha256']].add(revision)

    current_notes = [revisions[head] for head in registry['notes'].values() if head in revisions]
    return registry, histories, _NoteAudit(revisions, bodies, current_notes)


def _report_coverage(
    audit: _NoteAudit,
    valid_derivations: dict[str, dict[str, Any]],
    conversational: list[Note],
    counts: Counts,
    report: Reporter,
) -> None:
    revisions, current_notes = audit.revisions, audit.current
    heads = {saved['revision'] for saved in current_notes}
    counts['native_revisions'] = len(revisions)
    covered_captures = set()
    for revision in sorted(heads & valid_derivations.keys()):
        for pin in valid_derivations[revision]['sources']:
            source = revisions.get(pin['revision'])
            if source is not None:
                # Equal bytes in another logical note do not curate this source.
                covered_captures.add((source['note'], pin['sha256']))
    source_notes = [saved for saved in current_notes if not saved.get('derivation')]
    curated = [saved for saved in current_notes if saved.get('derivation')]
    counts['current_note_heads_read'] = len(current_notes)
    counts['current_source_notes'] = len(source_notes)
    counts['current_curated_notes'] = len(curated)
    counts['current_valid_curated_notes'] = sum(
        saved['revision'] in valid_derivations for saved in curated
    )
    counts['current_source_notes_with_curation'] = sum(
        (saved['note'], saved['body_sha256']) in covered_captures for saved in source_notes
    )
    uncovered = [
        saved
        for saved in conversational
        if (saved['note'], saved['body_sha256']) not in covered_captures
    ]
    counts['conversational_source_captures'] = len(conversational)
    counts['conversational_captures_with_curation'] = len(conversational) - len(uncovered)
    counts['uncurated_conversational_captures'] = len(uncovered)
    for saved in uncovered:
        report(
            'warnings',
            'conversational_note',
            saved['note'],
            'Possible conversational instruction without a current verified curation of this '
            'source body; preserve the source and consider a curated note',
        )


def _audit_notes(root: Path, graph: GraphAudit, counts: Counts, report: Reporter) -> _NoteAudit:
    registry, histories, audit = _load_notes(root, counts, report)
    valid_derivations: dict[str, dict[str, Any]] = {}
    conversational = []
    _audit_native_sources(root, graph.store, registry, audit.revisions, report)
    entity_view, entity_error = None, None
    if any(saved['entities'] for saved in audit.revisions.values()):
        # A partial set of declarations cannot establish a valid entity view.
        complete = len(histories) == len(registry['notes'])
        try:
            entity_view = load_entity_view(root, current=audit.current if complete else None)
        except READ_ERRORS as error:
            entity_error = str(error)
    association_checks = set()
    reader = None
    for note, history in histories.items():
        for saved in history:
            revision = saved['revision']
            entities = tuple(saved['entities'])
            if entities and entities not in association_checks:
                association_checks.add(entities)
                if entity_error is not None:
                    report('errors', 'invalid_note_association', revision, entity_error)
                else:
                    try:
                        canonical_entities(root, entities, view=entity_view)
                    except READ_ERRORS as error:
                        report('errors', 'invalid_note_association', revision, error)
            derivation = saved.get('derivation')
            if derivation:
                try:
                    if reader is None:
                        reader = EvidenceReader(root, graph.store, verify_derivation=False)
                    validate_sources(root, derivation['sources'], reader=reader)
                    valid_derivations[revision] = derivation
                except READ_ERRORS as error:
                    report('errors', 'invalid_derivation', revision, error)
        current = history[-1]
        # A source capture may contain an instruction; a curated note quoting
        # that instruction is not itself an uncurated conversational capture.
        if not current.get('derivation') and CONVERSATIONAL.search(current['body']):
            conversational.append(current)
        if (
            not current.get('derivation')
            and (current['author'] or '').casefold() in AI_AUTHORS
            and not _navigation_index_source(current)
        ):
            report(
                'warnings',
                'missing_derivation',
                note,
                'AI-authored writing has no machine-readable derivation; inspect prose provenance',
            )
    _report_coverage(audit, valid_derivations, conversational, counts, report)
    return audit


def _audit_native_sources(
    root: Path, store: Store, registry: Registry, revisions: dict[str, Note], report: Reporter
) -> None:
    if not revisions:
        return
    try:
        errors = add_audit_sources(root, store, registry, revisions)
    except READ_ERRORS as error:
        # A failed registration or current head invalidates every selection.
        errors = dict.fromkeys(sorted(revisions), error)
    for revision, problem in errors.items():
        report('errors', 'invalid_native_source', revision, problem)


def _audit_evidence(
    root: Path, graph: GraphAudit, notes: _NoteAudit, counts: Counts, report: Reporter
) -> SetsById:
    store, bodies = graph.store, notes.bodies
    evidence_claims, active_assertions = graph.evidence_claims, graph.active_assertions
    try:
        annotated = annotate_accounts(
            root, store, [{'id': assertion} for assertion in sorted(active_assertions)]
        )
        counts['active_evidence_account_members'] = sum(
            bool(record.get('evidence_accounts')) for record in annotated
        )
        counts['active_evidence_account_groups'] = len(
            {group['id'] for record in annotated for group in record.get('evidence_accounts', [])}
        )
    except READ_ERRORS as error:
        report('errors', 'invalid_evidence_accounts', 'curation/evidence-accounts.json', error)
    try:
        reader = EvidenceReader(root, store, verify_derivation=False)
    except READ_ERRORS as error:
        report('errors', 'invalid_evidence_index', 'migration/conversion.json', error)
        reader = None
    counts['verified_citations'] = 0
    quotes_by_assertion: SetsById = defaultdict(set)
    repeated_spans: dict[str, SetsById] = defaultdict(lambda: defaultdict(set))
    if reader is not None:
        for evidence in sorted(evidence_claims):
            try:
                quote, source = reader.citation(evidence)
                counts['verified_citations'] += 1
                active_targets = evidence_claims[evidence] & active_assertions
                for target in active_targets:
                    quotes_by_assertion[target].add(quote)
                # Short repeated phrases can be incidental; this remains a review
                # prompt even for longer spans, never an automatic account merge.
                if len(quote) >= 100 and active_targets:
                    repeated_spans[quote][source['revision']].update(active_targets)
            except READ_ERRORS as error:
                report('errors', 'invalid_citation', evidence, error)
        for quad in store.quads_for_pattern(None, NamedNode(VOCAB + 'snapshotPath'), None, META):
            revision = term_value(quad.subject)
            path = term_value(quad.object)
            try:
                sha = one(store, revision, VOCAB + 'sha256').value
                # read_history already verified these bytes and recorded this exact
                # revision. A matching hash alone cannot vouch for another path.
                saved = notes.revisions.get(revision)
                if saved and saved['body_path'] == path and saved['body_sha256'] == sha:
                    continue
                reader.read(path, sha)
                bodies[sha].add(revision)
            except READ_ERRORS as error:
                report(
                    'errors',
                    'invalid_source_snapshot',
                    revision,
                    error,
                    path=path,
                )
    repeated = {quote: spans for quote, spans in repeated_spans.items() if len(spans) > 1}
    counts['repeated_source_span_groups'] = len(repeated)
    for quote, spans in sorted(repeated.items()):
        report(
            'warnings',
            'repeated_source_span',
            digest(quote.encode()),
            'Identical quotations across revisions do not establish independent corroboration '
            'or prove the same account; inspect source dependence in context',
            revisions=sorted(spans),
            assertions=sorted(set().union(*spans.values())),
        )
    for sha, accounts in sorted(bodies.items()):
        if len(accounts) > 1:
            report(
                'warnings',
                'shared_source_bytes',
                sha,
                'Shared bytes or metadata revisions do not establish independent corroboration',
                revisions=sorted(accounts),
            )

    return quotes_by_assertion


def _audit_associations(
    graph: GraphAudit, notes: _NoteAudit, names: NameAudit, report: Reporter
) -> None:
    store, revisions = graph.store, notes.revisions
    revision_claims, assertion_endpoints = graph.revision_claims, graph.assertion_endpoints
    bindings, canonical_labels = names.bindings, names.labels
    source_entities: SetsById = defaultdict(set)
    for revision, targets in revision_claims.items():
        for target in targets:
            if NamedNode(VOCAB + 'Rejected') not in values(
                store, target, VOCAB + 'reviewStatus'
            ) and NamedNode(VOCAB + 'Active') in values(store, target, VOCAB + 'lifecycle'):
                source_entities[revision].update(
                    bindings.get(entity, entity) for entity in assertion_endpoints[target]
                )
    for revision, saved in sorted(revisions.items()):
        derivation = saved.get('derivation')
        if not derivation:
            continue
        pins = derivation['sources']
        supported = set()
        for pin in pins:
            source = pin['revision']
            supported.update(source_entities[source])
            if source in revisions:
                supported.update(
                    bindings.get(entity, entity) for entity in revisions[source]['entities']
                )
        for declared in saved['entities']:
            entity = bindings.get(declared, declared)
            if entity in supported:
                continue
            # A mention is only a navigation trace for the already-declared IRI.
            # It neither resolves another identity nor validates a substantive claim.
            mentioned = any(
                label.strip()
                and re.search(r'(?<!\w)' + re.escape(label) + r'(?!\w)', pin['quote'], re.I)
                for label in canonical_labels.get(entity, ())
                for pin in pins
            )
            if not mentioned:
                report(
                    'warnings',
                    'unsupported_curated_association',
                    revision,
                    'No navigation trace in pinned source associations, assertion endpoints or '
                    'exact quotations; review this association',
                    entity=entity,
                    source_revisions=sorted({pin['revision'] for pin in pins}),
                )


def _audit_explanation_reviews(root: Path, counts: Counts, report: Reporter) -> None:
    from knot.evaluation.explanations import _directory, history

    counts['explanation_review_events'] = 0
    try:
        base = managed_path(root, 'reviews/explanations')
        directories = sorted(base.iterdir()) if base.exists() else []
    except READ_ERRORS as error:
        report('errors', 'invalid_explanation_reviews', 'reviews/explanations', error)
        return
    for directory in directories:
        relative = directory.relative_to(root).as_posix()
        try:
            directory = managed_path(root, relative)
            if not directory.is_dir():
                raise ValueError('Expected an explanation review directory')
            paths = sorted(directory.glob('*.json'))
            if not paths:
                continue
            value = json.loads(managed_path(root, paths[0].relative_to(root)).read_bytes())
            if not isinstance(value, dict) or 'request' not in value:
                raise ValueError('Invalid explanation review event')
            events = history(root, value['request'])
            if _directory(root, value['request']) != directory:
                raise ValueError('Explanation review stored under the wrong request')
            counts['explanation_review_events'] += len(events)
        except READ_ERRORS as error:
            report('errors', 'invalid_explanation_reviews', relative, error)


def audit(root: str | Path) -> Report:
    """Run ordered audit passes without writing data or accepting claims."""
    root = Path(root).resolve()
    result: Report = {'counts': {}, 'errors': [], 'warnings': []}
    counts = result['counts']

    def report(severity: str, code: str, record: str, detail: object, **extra: object) -> None:
        result[severity].append({'code': code, 'record': record, 'detail': str(detail), **extra})

    # Evidence populates the verification view before identity and semantic checks.
    graph = audit_graph(root, counts, report)
    _audit_explanation_reviews(root, counts, report)
    notes = _audit_notes(root, graph, counts, report)
    quotes = _audit_evidence(root, graph, notes, counts, report)
    names = audit_semantics(root, graph, quotes, counts, report)
    _audit_associations(graph, notes, names, report)
    audit_captions(graph.store, notes.revisions, notes.current, names.bindings, counts, report)
    audit_names(graph, notes.current, names, counts, report)
    counts['errors'] = len(result['errors'])
    counts['warnings'] = len(result['warnings'])
    counts['warning_codes'] = dict(sorted(Counter(w['code'] for w in result['warnings']).items()))
    return _diagnostics(result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument(
        '--baseline', type=Path, help='Compare with a previous read-only quality report'
    )
    args = parser.parse_args()
    args.data_root = cli_data_root(parser, args.data_root)
    if args.output and args.output.resolve().is_relative_to(args.data_root.resolve()):
        parser.error(
            'Quality output must be outside the data root; the audit cannot overwrite data'
        )
    if args.output and args.baseline and args.output.resolve() == args.baseline.resolve():
        parser.error('Quality output must not overwrite its baseline')
    baseline = None
    if args.baseline:
        try:
            baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
            compare_reports({'errors': [], 'warnings': []}, baseline)
        except (ValueError, OSError, TypeError) as error:
            parser.error(str(error))
    result = audit(args.data_root)
    if baseline is not None:
        result['comparison'] = compare_reports(result, baseline)
    text = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.output:
        args.output.write_text(text, encoding='utf-8')
    else:
        print(text, end='')
    return int(bool(result['errors']))


if __name__ == '__main__':
    raise SystemExit(main())

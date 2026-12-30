"""Adapt permitted native revisions to the existing source-text retrieval view."""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, overload

from pyoxigraph import NamedNode, RdfFormat, Store

from knot.evidence.note_schema import REVISION, revision_hash
from knot.evidence.pins import MAX_DERIVATION_DEPTH
from knot.evidence.revisions import (
    Note,
    NoteRevision,
    Registry,
    matches_manifest,
    read_history,
    read_registry,
    read_revision,
)
from knot.graph.access import AccessScope
from knot.graph.assertions import identity_bindings
from knot.graph.note_projection import project_navigation
from knot.graph.rdf import LABEL, META, RDF_TYPE, VOCAB, Dataset, term_value, values

# A verified full revision or a manifest whose body is read by the evidence reader.
type _Source = Note | NoteRevision[None]


@overload
def curated_scope(root: str | Path, scope: None) -> None: ...


@overload
def curated_scope(root: str | Path, scope: AccessScope) -> AccessScope: ...


def curated_scope(root: str | Path, scope: AccessScope | None) -> AccessScope | None:
    """Remove derived grants lacking their input closure before graph projection.

    Only explicitly granted manifests are inspected. Denied input IDs found in an
    allowed manifest are checked against pins before their manifests can be read.
    """
    if scope is None or scope.whole_dataset:
        return scope
    pins = dict(scope.revisions)
    native = {revision for revision in pins if revision.startswith(REVISION)}
    if not native:
        return scope
    root = Path(root).resolve()
    registry = read_registry(root)
    if registry['schema_version'] != 2:
        raise ValueError('Run index_note_revisions locally before granting native revisions')
    members = {
        revision: note
        for note, revisions in registry['history'].items()
        for revision in revisions
        if revision in native
    }
    if native - members.keys():
        raise ValueError('Unavailable note revision')
    saved = {r: read_revision(root, note, r, verify_body=False) for r, note in members.items()}
    for revision, value in saved.items():
        if value['body_sha256'] != pins[revision]:
            raise ValueError('Source grant no longer matches the dataset')
    denied = _denied_inputs(native, saved, pins)
    return AccessScope(revisions=tuple(pair for pair in scope.revisions if pair[0] not in denied))


def _denied_inputs(
    native: set[str], saved: dict[str, NoteRevision[None]], pins: dict[str, str]
) -> set[str]:
    """Walk only already-granted manifests. Count input edges, including cached suffixes."""
    admitted: dict[str, bool] = {}
    depths: dict[str, int] = {}

    def eligible(revision: str, visiting: set[str]) -> bool:
        if revision in visiting:
            raise ValueError('Cyclic derivation provenance')
        if len(visiting) > MAX_DERIVATION_DEPTH:
            raise ValueError('Derivation depth exceeds 32 input edges')
        if revision in admitted:
            if admitted[revision] and len(visiting) + depths[revision] > MAX_DERIVATION_DEPTH:
                raise ValueError('Derivation depth exceeds 32 input edges')
            return admitted[revision]
        derivation = saved[revision].get('derivation')
        sources = derivation['sources'] if derivation else []
        result, depth = True, 0
        for pin in sources:
            parent = pin['revision']
            if pins.get(parent) != pin['sha256'] or (
                parent in native and not eligible(parent, visiting | {revision})
            ):
                result = False
                break
            depth = max(depth, 1 + (depths[parent] if parent in native else 0))
        if result and len(visiting) + depth > MAX_DERIVATION_DEPTH:
            raise ValueError('Derivation depth exceeds 32 input edges')
        admitted[revision] = result
        depths[revision] = depth
        return result

    return {revision for revision in native if not eligible(revision, set())}


def _registered_sources(store: Store) -> set[str]:
    return {
        term_value(q.subject)
        for q in store.quads_for_pattern(None, NamedNode(VOCAB + 'snapshotPath'), None, META)
        if term_value(q.subject).startswith(REVISION)
    }


def _check_registration(store: Store, saved: _Source) -> None:
    # Factual RDF may also register a native source. It must agree with
    # the immutable manifest even when it is not the selected text head.
    for key, expected in (
        ('sha256', saved['body_sha256']),
        ('snapshotPath', saved['body_path']),
    ):
        registered = values(store, saved['revision'], VOCAB + key)
        if registered and (len(registered) != 1 or registered[0].value != expected):
            raise ValueError('Native source registration does not match its manifest')


def _members(histories: dict[str, list[str]]) -> dict[str, str]:
    return {revision: note for note, history in histories.items() for revision in history}


@dataclass(frozen=True)
class _Manifests:
    """Committed membership for one view. Owner projections can share verified metadata."""

    root: Path
    members: dict[str, str]
    verified: Mapping[str, _Source] = field(default_factory=dict)

    def read(self, revision: str) -> _Source:
        if revision in self.verified:
            return self.verified[revision]
        return read_revision(self.root, self.members[revision], revision, verify_body=False)


def _verify_manifests(
    manifests: _Manifests, store: Store, required: set[str], pins: dict[str, str] | None
) -> dict[str, _Source]:
    """Verify membership and registrations before making any body eligible."""
    verified: dict[str, _Source] = {}
    if not required:
        return verified
    if required - manifests.members.keys():
        raise ValueError('Unavailable note revision')
    for revision in manifests.members:
        if revision not in required:
            continue
        saved = manifests.read(revision)
        if pins is not None and pins[revision] != saved['body_sha256']:
            raise ValueError('Source grant no longer matches the dataset')
        _check_registration(store, saved)
        verified[revision] = saved
    return verified


def _latest_granted(histories: dict[str, list[str]], allowed: set[str]) -> dict[str, str]:
    selected = {}
    for note, revisions in histories.items():
        visible = [revision for revision in revisions if revision in allowed]
        if visible:
            selected[note] = visible[-1]

    return selected


def _include_derivation_inputs(
    manifests: _Manifests,
    sources: dict[str, _Source],
    pins: dict[str, str] | None,
    *,
    admitted: Collection[str] = (),
) -> None:
    # Include historical native inputs as evidence only. The audit can supply
    # already verified histories and skip whole input chains admitted earlier.
    pending = list(sources)
    while pending:
        saved = sources[pending.pop()]
        derivation = saved.get('derivation')
        for pin in derivation['sources'] if derivation else []:
            revision = pin['revision']
            if pins is not None and pins.get(revision) != pin['sha256']:
                raise ValueError('Unavailable derivation source')
            if not revision.startswith(REVISION) or revision in sources or revision in admitted:
                continue
            if revision not in manifests.members:
                raise ValueError('Unavailable derivation source')
            sources[revision] = manifests.read(revision)
            pending.append(revision)


def _project_source(
    dataset: Dataset,
    saved: _Source,
    revision: str,
    bindings: dict[NamedNode, NamedNode],
    labels: dict[str, set[str]],
    *,
    text_head: bool,
    currentness: str,
) -> None:
    note = saved['note']
    entities = sorted({bindings.get(NamedNode(e), NamedNode(e)).value for e in saved['entities']})
    header: dict[str, Any] = {
        'title': saved['title'],
        'author': saved['author'],
        'kind': saved['kind'],
        'format': saved['format'],
        'created_at': saved['created_at'],
        'modified_at': saved['modified_at'],
        'agent': saved['agent'],
        'reason': saved['reason'],
        'entities': saved['entities'],
    }
    if 'navigation' in saved:
        header['navigation'] = saved['navigation']
        project_navigation(dataset, saved, note, META.value, bindings=bindings)
        for entity in saved['navigation']['declarations']:
            declared = NamedNode(entity['id'])
            canonical = bindings.get(declared, declared).value
            labels.setdefault(canonical, set()).add(entity['label'])
            entities.append(canonical)
    header.update(id=note, currentness=currentness, navigation_entities=sorted(set(entities)))
    if saved.get('derivation') is not None:
        header['derivation'] = saved['derivation']
    dataset.add(note, RDF_TYPE, VOCAB + 'Document')
    dataset.add(note, VOCAB + 'revision', revision)
    dataset.add(revision, VOCAB + 'nativeNote', note)
    dataset.add(revision, VOCAB + 'nativeTextEligible', text_head, literal=True)
    for predicate, value in (
        ('snapshotPath', saved['body_path']),
        ('sha256', saved['body_sha256']),
        ('manifestPath', f'notes/revisions/{revision_hash(revision)}.json'),
        ('manifestSha256', revision_hash(revision)),
        ('noteMetadata', json.dumps(header, sort_keys=True, ensure_ascii=False)),
    ):
        dataset.add(revision, VOCAB + predicate, value, literal=True)
    if text_head:
        labels.setdefault(note, set()).add(saved['title'] or note)
        dataset.add(note, LABEL, saved['title'] or note, literal=True)
        for entity in entities:
            if entity not in labels:
                labels[entity] = {entity}


def _load_projection(
    store: Store,
    original: Store,
    revisions: Collection[str],
    raw: bytes,
) -> None:
    if not raw:
        return
    # These fields describe this eligible view, not authoritative assertion
    # metadata. Replace any prior adapter values in memory only.
    for target in (store,) if original is store else (store, original):
        for key in (
            'nativeNote',
            'noteMetadata',
            'nativeTextEligible',
            'manifestPath',
            'manifestSha256',
        ):
            # Fresh RDF stores usually contain no prior adapter metadata. Probe
            # the predicate index once rather than five times per revision.
            quads = target.quads_for_pattern(None, NamedNode(VOCAB + key), None, META)
            for quad in [q for q in quads if q.subject.value in revisions]:
                target.remove(quad)
    store.load(input=raw, format=RdfFormat.TRIG)
    if original is not store:
        original.load(input=raw, format=RdfFormat.TRIG)


def _audit_manifests(root: Path, registry: Registry, revisions: Mapping[str, Note]) -> _Manifests:
    if 'history' in registry:
        return _Manifests(root, _members(registry['history']), revisions)
    # An unindexed registry requires complete ancestry to prove membership.
    members = {revision: saved['note'] for revision, saved in revisions.items()}
    for note, head in registry['notes'].items():
        if members.get(head) != note:
            members.update(
                (saved['revision'], note) for saved in read_history(root, note, registry)
            )
    return _Manifests(root, members, revisions)


def add_audit_sources(
    root: Path, store: Store, registry: Registry, revisions: Mapping[str, Note]
) -> dict[str, Exception]:
    """Project owner histories once, isolating unavailable historical inputs.

    Only the audit has already verified complete histories. Scoped reads must
    still select permitted revisions before opening any files.
    """
    manifests = _audit_manifests(root, registry, revisions)
    # A history with damaged bytes can still have a valid manifest. Preserve
    # the independent diagnostics for its citations and snapshot.
    required = _verify_manifests(manifests, store, _registered_sources(store), None)
    for head in registry['notes'].values():
        if head not in required:
            required[head] = manifests.read(head)
    _include_derivation_inputs(manifests, required, None)
    sources: dict[str, _Source] = {}
    errors: dict[str, Exception] = {}
    conflict = None
    for revision, saved in sorted(revisions.items()):
        if revision in sources:
            continue
        if conflict is not None:
            errors[revision] = conflict
            continue
        # Stage each historical closure separately so a missing ancestor cannot
        # admit partial inputs or discard unrelated verified sources.
        pending: dict[str, _Source] = {revision: saved}
        try:
            _include_derivation_inputs(manifests, pending, None, admitted=sources or required)
        except (ValueError, OSError, KeyError, TypeError) as error:
            errors[revision] = error
            continue
        if not sources:
            pending.update(required)
        sources.update(pending)
        # A stray hash with no snapshot becomes a registration only when the
        # source is added. Keep its snapshot error and fail subsequent selections
        # just as the individual source adapter would, without reloading the graph.
        try:
            for source in pending.values():
                _check_registration(store, source)
        except ValueError as error:
            conflict = error
    bindings = identity_bindings(store)
    dataset = Dataset()
    labels: dict[str, set[str]] = {}
    for revision, saved in sources.items():
        _project_source(
            dataset,
            saved,
            revision,
            bindings,
            labels,
            text_head=False,
            currentness='EvidenceRevision',
        )
    _load_projection(store, store, sources.keys(), dataset.text().encode())
    return errors


def _check_heads(
    registry: Registry, verified_heads: Mapping[str, NoteRevision[None]] | None
) -> None:
    if verified_heads is not None and (
        set(verified_heads) != set(registry['notes'].values())
        or any(
            saved['revision'] != key
            or registry['notes'].get(saved['note']) != key
            or not matches_manifest(saved)
            for key, saved in verified_heads.items()
        )
    ):
        raise ValueError('Verified note heads changed during projection. Please retry.')


@dataclass(frozen=True)
class _SourceView:
    heads: dict[str, str]
    sources: dict[str, _Source]
    bindings: dict[NamedNode, NamedNode]


def _select_sources(
    root: Path,
    store: Store,
    pins: dict[str, str] | None,
    allowed: set[str],
    note_revision: str | None,
    verified_heads: Mapping[str, NoteRevision[None]] | None,
) -> _SourceView:
    """Keep searchable heads distinct from additional evidence-only revisions."""
    registry = read_registry(root)
    restricted = pins is not None
    if restricted and registry['schema_version'] != 2:
        raise ValueError('Run index_note_revisions locally before granting native revisions')
    registered_sources = _registered_sources(store)
    if 'history' not in registry and (note_revision is not None or registered_sources):
        histories = {
            note: [r['revision'] for r in read_history(root, note, registry)]
            for note in registry['notes']
        }
    else:
        histories = registry.get('history', {})
    _check_heads(registry, verified_heads)
    manifests = _Manifests(root, _members(histories), verified_heads or {})
    verified = _verify_manifests(
        manifests,
        store,
        allowed if restricted else registered_sources,
        pins,
    )
    heads = _latest_granted(histories, allowed) if restricted else registry['notes']
    selected = heads
    if note_revision is not None:
        if note_revision not in manifests.members:
            raise ValueError('Unavailable note revision')
        selected = {manifests.members[note_revision]: note_revision}
    bindings = identity_bindings(store)
    sources: dict[str, _Source] = {revision: verified[revision] for revision in registered_sources}
    if note_revision is not None:
        # Selecting an exact text head must not remove permitted provenance needed
        # by display overlays or evidence-account qualifications. Keep the normal
        # view's heads as evidence only; text eligibility still follows selected.
        if restricted:
            for revision in heads.values():
                sources[revision] = verified[revision]
        else:
            for note, revision in heads.items():
                sources[revision] = read_revision(root, note, revision, verify_body=False)
    for note, revision in selected.items():
        if revision in verified:
            sources[revision] = verified[revision]
        elif verified_heads is not None:
            sources[revision] = verified_heads[revision]
        else:
            sources[revision] = read_revision(root, note, revision, verify_body=False)
    _include_derivation_inputs(manifests, sources, pins)
    return _SourceView(selected, sources, bindings)


def add_note_sources(
    root: str | Path,
    store: Store,
    original: Store,
    labels: dict[str, set[str]],
    *,
    scope: AccessScope | None = None,
    note_revision: str | None = None,
    verified_heads: Mapping[str, NoteRevision[None]] | None = None,
) -> None:
    """Select before reading manifests; never inspect denied bodies or descendants."""
    if verified_heads is not None and (scope is not None or note_revision is not None):
        raise ValueError('Verified current heads are restricted to full owner projections')
    pins = dict(scope.revisions) if scope is not None and not scope.whole_dataset else None
    restricted = pins is not None
    allowed = {r for r in pins or {} if r.startswith(REVISION)}
    if restricted and not allowed:
        if note_revision is not None:
            raise ValueError('Unavailable note revision')
        return
    if note_revision is not None:
        revision_hash(note_revision)
        if restricted and note_revision not in allowed:
            raise ValueError('Unavailable note revision')
    view = _select_sources(
        Path(root).resolve(), store, pins, allowed, note_revision, verified_heads
    )
    dataset = Dataset()
    for revision, saved in sorted(view.sources.items()):
        text_head = view.heads.get(saved['note']) == revision
        currentness = (
            'EvidenceRevision'
            if not text_head
            else 'ExplicitHistoricalRevision'
            if note_revision is not None
            else 'LatestGrantedRevision'
            if restricted
            else 'CurrentCommittedRevision'
        )
        _project_source(
            dataset,
            saved,
            revision,
            view.bindings,
            labels,
            text_head=text_head,
            currentness=currentness,
        )
    _load_projection(store, original, view.sources.keys(), dataset.text().encode())

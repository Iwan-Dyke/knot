"""Reconcile one append-only review branch with independent curation, by explicit request."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict

from pyoxigraph import NamedNode, RdfFormat, Store

from knot.diagnostics.quality import audit
from knot.evidence.note_schema import REVISION
from knot.evidence.reader import EvidenceReader
from knot.evidence.revisions import read_registry, verify_note_lineage
from knot.graph.assertions import GraphInputs
from knot.graph.knowledge import rebuild
from knot.graph.note_sources import add_note_sources
from knot.graph.rdf import DERIVED, META, RDF_TYPE, VOCAB, one, values
from knot.graph.review_order import verify_join_branches
from knot.graph.review_state import (
    EVENTS,
    ReviewEvent,
    fingerprint,
    join_receipt,
    read_events,
    replay_reviews,
)
from knot.ingestion.identity import verify_identity_changes
from knot.shared.storage import DATASET_DIRECTORIES, digest, managed_path
from knot.writing.git import Git

_GENERATED = {'graph/organisation.trig', 'graph/ontology.trig', 'organisation/generated.json'}
_REGISTRY = 'notes/registry.json'
_ADDITIONS = 'graph/additions.trig'


class Plan(TypedDict):
    base: str
    local: str
    upstream: str
    targets: list[str]
    changes: list[str]


def _event(name: str) -> bool:
    path = Path(name)
    return path.parent == Path('reviews/events') and path.suffix == '.trig'


def _changes(
    base: dict[str, tuple[str, str]], tip: dict[str, tuple[str, str]], prefix: str
) -> dict[str, str]:
    changed = {}
    for path in sorted(base.keys() | tip.keys()):
        if base.get(path) == tip.get(path):
            continue
        if not path.startswith(prefix) or path not in tip or tip[path][0] != '100644':
            raise ValueError('Unsupported deletion, link, mode or change outside the dataset')
        name = path.removeprefix(prefix)
        new = path not in base
        if name not in _GENERATED | {_REGISTRY, _ADDITIONS} and not (
            new
            and (_event(name) or name.startswith(('notes/revisions/', 'sources/')))
            and not any(part.startswith('.git') for part in Path(name).parts)
        ):
            raise ValueError(f'Cannot reconcile a change to {name!r} automatically')
        changed[name] = tip[path][1]
    return changed


def checked_history(
    git: Git, prefix: str, upstream: str, candidate: Path, *, since: str | None = None
) -> list[ReviewEvent]:
    """Validate receipts against the two actual branches on both clone and refresh."""
    chain = read_events(candidate)
    revisions = f'{since}..{upstream}' if since else upstream

    def events(commit: str) -> set[tuple[str, str]]:
        return {
            (name.removeprefix(prefix), oid)
            for name, (_, oid) in git.tree(commit, prefix + 'reviews/events/').items()
            if _event(name.removeprefix(prefix))
        }

    for path in (candidate / 'reviews/joins').glob('*.json'):
        name = path.relative_to(candidate)
        if since and managed_path(git.root, name).exists():
            continue
        # A decision omitted from the second suffix can masquerade as a
        # post-join edit. Later genuine decisions are outside this merge.
        history = git(
            'rev-list',
            '--reverse',
            '--topo-order',
            '--full-history',
            revisions,
            '--',
            ':(top,literal)' + prefix + name.as_posix(),
        ).splitlines()
        parents = git('show', '-s', '--format=%P', history[0]).split() if history else []
        if len(parents) != 2:
            raise ValueError('A review join requires the original two-parent merge')
        left, right = map(events, parents)
        if events(history[0]) != left | right or not (left | right) <= events(upstream):
            raise ValueError('Review join must preserve every original event')
        verify_join_branches(
            path,
            {digest((candidate / p).read_bytes()) for p, _ in left - right},
            {digest((candidate / p).read_bytes()) for p, _ in right - left},
        )
    return chain


def _reviewed(store: Store) -> dict[str, tuple[str, str, str]]:
    """Only replay can add a decision. Keep any legacy pre-reviewed assertions unchanged."""
    if any(store.quads_for_pattern(None, None, None, EVENTS)):
        raise ValueError('Review events must be published separately from assertion data')
    decisions = {}
    for row in store.quads_for_pattern(
        None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META
    ):
        target = row.subject.value
        status = one(store, target, VOCAB + 'reviewStatus')
        if status != NamedNode(VOCAB + 'Unreviewed'):
            lifecycle = one(store, target, VOCAB + 'lifecycle')
            decisions[target] = (str(status), str(lifecycle), fingerprint(store, target))
    return decisions


def _verify_forward_reviews(
    git: Git, candidate: Path, blobs: dict[str, str], history: Store, events: list[ReviewEvent]
) -> None:
    """Check exact accepted and corrected passages, including any new context."""
    known = {e['id'] for e in read_events(git.root)}
    targets = {
        event.get('replacement_id', event['target'])
        for event in events
        if event['id'] not in known and event['action'] in ('correct', 'accept')
    }
    if not targets:
        return

    class IncomingEvidence(EvidenceReader):
        def read(self, path: str, expected: str | None) -> bytes:
            # Avoid copying the archive. Only fetch referenced, tracked blobs.
            if path in blobs and not managed_path(candidate, path).exists():
                git.materialise({path: blobs[path]}, candidate)
            return super().read(path, expected)

    # A legacy registry has no membership index. The native adapter must
    # verify its complete chains, including old bodies, to establish membership.
    if 'history' not in read_registry(candidate):
        git.materialise(
            {
                name: oid
                for name, oid in blobs.items()
                if name.startswith('sources/revisions/') and name.endswith('/note.txt')
            },
            candidate,
        )
    add_note_sources(candidate, history, history, {})
    reader = IncomingEvidence(candidate, history)
    for target in targets:
        citations = values(history, target, DERIVED)
        if not citations:
            raise ValueError('Acceptance and correction require source evidence')
        for citation in citations:
            reader.citation(citation.value)


def check_forward(git: Git, prefix: str, upstream: str, *, graph: bool, registry: bool) -> None:
    """Verify the proposed history and affected evidence before updating the checkout."""
    blobs = {
        path.removeprefix(prefix): oid
        for path, (mode, oid) in git.tree(upstream).items()
        if path.startswith(prefix) and mode in ('100644', '100755')
    }
    files = {
        name: oid
        for name, oid in blobs.items()
        if name == _REGISTRY
        or name.startswith('notes/revisions/')
        or (
            graph
            and (
                name
                in {
                    'migration/conversion.json',
                    'curation/entities.json',
                    'migration/entities.json',
                }
                or name.startswith(('graph/', 'reviews/events/', 'reviews/joins/'))
            )
        )
    }
    with TemporaryDirectory(prefix='knot-refresh-') as directory:
        candidate = Path(directory)
        git.materialise(files, candidate)
        if registry:
            revisions = verify_note_lineage(git.root, candidate)
            if any(r['body_path'] not in blobs for r in revisions):
                raise ValueError('Missing incoming note body')
            bodies = {r['body_path']: blobs[r['body_path']] for r in revisions}
            if bodies:
                git.materialise(bodies, candidate)
            for revision in revisions:
                raw = (candidate / revision['body_path']).read_bytes()
                if digest(raw) != revision['body_sha256']:
                    raise ValueError('Incoming note body does not match the revision')
                raw.decode('utf-8')
        if graph:
            _check_additions(git.root, candidate)
            original = GraphInputs.resolve(git.root / 'graph').load(history=True, review_events=[])
            incoming = GraphInputs.resolve(candidate / 'graph').load(history=True, review_events=[])
            if _reviewed(original) != _reviewed(incoming):
                raise ValueError('A graph edit cannot add or change a review decision')
            verify_identity_changes(candidate, original, incoming)
            events = checked_history(git, prefix, upstream, candidate, since='HEAD')
            replay_reviews(incoming, events, history=True)
            _verify_forward_reviews(git, candidate, blobs, incoming, events)


def _check_additions(base: Path, updated: Path) -> None:
    before = (base / _ADDITIONS).read_bytes() if (base / _ADDITIONS).exists() else b''
    after = (updated / _ADDITIONS).read_bytes() if (updated / _ADDITIONS).exists() else b''
    if before == after:
        return
    if not after.startswith(before):
        raise ValueError('Curation must preserve the original assertion bytes')
    delta = Store()
    delta.load(input=after[len(before) :], format=RdfFormat.TRIG)
    assertions = {
        q.subject
        for q in delta.quads_for_pattern(
            None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META
        )
    }
    if (
        not assertions
        or any(
            one(delta, aid.value, VOCAB + 'reviewStatus') != NamedNode(VOCAB + 'Unreviewed')
            for aid in assertions
        )
        or any(q.graph_name != META and q.graph_name not in assertions for q in delta)
    ):
        raise ValueError('Only new Unreviewed assertions can be reconciled')
    _new_metadata(base, delta, assertions)


def _new_metadata(base: Path, delta: Store, assertions: set[NamedNode]) -> None:
    """An append owns only its new claims, their evidence and native source registrations."""
    original = GraphInputs.resolve(base / 'graph').load(history=True)
    evidence = {
        q.object
        for q in delta.quads_for_pattern(None, NamedNode(DERIVED), None, META)
        if q.subject in assertions
    }
    owned = assertions | evidence
    for item in owned:
        if not isinstance(item, NamedNode) or any(
            original.quads_for_pattern(item, None, None, None)
        ):
            raise ValueError('Appended metadata collides with an existing resource')
    revisions = {
        q.object
        for q in delta.quads_for_pattern(None, NamedNode(VOCAB + 'revision'), None, META)
        if q.subject in evidence
        and isinstance(q.object, NamedNode)
        and q.object.value.startswith(REVISION)
    }
    for quad in delta.quads_for_pattern(None, None, None, META):
        if quad.subject in revisions and quad.predicate.value in (
            VOCAB + 'snapshotPath',
            VOCAB + 'sha256',
        ):
            continue
        if (
            quad.subject not in owned
            or quad.predicate.value in (VOCAB + 'sourceEntity', VOCAB + 'entity')
            or (quad.predicate.value == VOCAB + 'reviewStatus' and quad.subject not in assertions)
        ):
            raise ValueError('Unexpected metadata outside new assertions')


def _suffix(root: Path, common: list[str]) -> list[ReviewEvent]:
    events = read_events(root)
    GraphInputs.resolve(root / 'graph').load(history=True, review_events=events)
    if [e['id'] for e in events[: len(common)]] != common:
        raise ValueError('Review history no longer extends the common ancestor')
    return events[len(common) :]


def _validate(root: Path) -> None:
    errors = audit(root)['errors']
    if errors:
        raise ValueError(f'Dataset integrity check failed ({errors[0]["code"]})')


def _generated(root: Path) -> None:
    """Never discard hand edits when both branches regenerated the same derived files."""
    path = root / 'organisation/generated.json'
    if not path.exists():
        raise ValueError('Unmanaged organisation output requires owner review')
    original = {name: digest((root / name).read_bytes()) for name in _GENERATED}
    rebuild(root)
    if any(digest((root / name).read_bytes()) != sha for name, sha in original.items()):
        raise ValueError('Generated output changed outside the builder')


def reconcile(
    git: Git, prefix: str, parents: tuple[str, str], *, apply: bool
) -> tuple[Plan, str | None]:
    """Validate both parents and the candidate in disposable directories before publication."""
    bases = git('merge-base', '--all', *parents).splitlines()
    if len(bases) != 1 or bases[0] in parents:
        raise ValueError('Reconciliation requires divergent commits with one common ancestor')
    from knot.writing.sync import protect_commits

    for parent in parents:
        protect_commits(git, prefix, bases[0], parent)
    base = git.tree(bases[0])
    left, right = (_changes(base, git.tree(tip), prefix) for tip in parents)
    primary = parents[1]
    if not _reviews_only(left):
        left, right = right, left
        primary = parents[0]
    if not _reviews_only(left) or (left.keys() & right.keys()) - _GENERATED:
        raise ValueError('Require a review-only branch and independent, non-overlapping changes')
    inputs = {}
    for name, (mode, oid) in base.items():
        relative = name.removeprefix(prefix)
        if name.startswith(prefix) and relative.split('/')[0] in DATASET_DIRECTORIES:
            if mode != '100644':
                raise ValueError('Unsafe Git dataset entry')
            inputs[relative] = oid
    with TemporaryDirectory(prefix='knot-reconcile-') as name:
        work = Path(name)
        original, reviews, candidate = (work / f for f in ('base', 'reviews', 'candidate'))
        git.materialise(inputs, original)
        common = [e['id'] for e in read_events(original)]
        for folder, changes in ((reviews, left), (candidate, right)):
            shutil.copytree(original, folder, copy_function=os.link)
            git.materialise(changes, folder)
            if _GENERATED.intersection(changes):
                _generated(folder)
        if _REGISTRY in right:
            verify_note_lineage(original, candidate)
        if _ADDITIONS in right:
            _check_additions(original, candidate)
        a, b = _suffix(reviews, common), _suffix(candidate, common)
        _validate(reviews)
        _validate(candidate)
        events = {p: oid for p, oid in left.items() if _event(p)}
        git.materialise(events, candidate)
        generated = set()
        if a and b:
            path, raw = join_receipt(candidate, [e['id'] for e in a], [e['id'] for e in b])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            generated.add(path.relative_to(candidate).as_posix())
        if (candidate / 'organisation/generated.json').exists():
            rebuild(candidate)
            generated.update(_GENERATED)
        _validate(candidate)
        plan: Plan = {
            'base': bases[0],
            'local': parents[0],
            'upstream': parents[1],
            'targets': sorted({e['target'] for e in a + b}),
            'changes': sorted(left.keys() | right.keys() | generated),
        }
        if not apply:
            return plan, None
        overlay = {prefix + p: oid for p, oid in events.items()}
        for p in generated:
            overlay[prefix + p] = git(
                'hash-object', '-w', '--stdin', input=(candidate / p).read_bytes().decode()
            )
        repo = Git(git.root.parent) if prefix else git
        return plan, repo.merge_commit(work / 'index', parents, primary, overlay)


def _reviews_only(changes: dict[str, str]) -> bool:
    paths = changes.keys() - _GENERATED
    return bool(paths) and all(_event(p) for p in paths)

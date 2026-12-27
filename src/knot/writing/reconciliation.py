"""Reconcile one append-only review branch with independent curation, by explicit request."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict

from pyoxigraph import NamedNode, RdfFormat, Store

from knot.diagnostics.quality import audit
from knot.graph.assertions import GraphInputs
from knot.graph.knowledge import rebuild
from knot.graph.rdf import DERIVED, META, RDF_TYPE, VOCAB, one
from knot.reviewing.state import EVENTS, ReviewEvent, join_receipt, read_events
from knot.shared.storage import DATASET_DIRECTORIES, digest
from knot.writing.git import Git
from knot.writing.notes import REVISION, verify_note_lineage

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


def check_forward(git: Git, prefix: str, upstream: str, *, graph: bool, registry: bool) -> None:
    """Preflight the affected histories without checking out or copying source bodies."""
    files = {}
    for path, (mode, oid) in git.tree(upstream).items():
        if not path.startswith(prefix):
            continue
        name = path.removeprefix(prefix)
        if (graph and name.startswith(('graph/', 'reviews/events/', 'reviews/joins/'))) or (
            registry and (name == _REGISTRY or name.startswith('notes/revisions/'))
        ):
            if mode not in ('100644', '100755'):
                raise ValueError('Unsafe Git dataset entry')
            files[name] = oid
    with TemporaryDirectory(prefix='knot-refresh-') as directory:
        candidate = Path(directory)
        git.materialise(files, candidate)
        if graph:
            GraphInputs.resolve(candidate / 'graph').load(history=True)
        if registry:
            verify_note_lineage(git.root, candidate)


def _append_only(base: Path, updated: Path, changes: dict[str, str]) -> None:
    if _REGISTRY in changes:
        verify_note_lineage(base, updated)
    if _ADDITIONS in changes:
        before = (base / _ADDITIONS).read_bytes() if (base / _ADDITIONS).exists() else b''
        after = (updated / _ADDITIONS).read_bytes()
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
    if [e['id'] for e in events[: len(common)]] != common:
        raise ValueError('Review history no longer extends the common ancestor')
    for e in events[len(common) :]:
        # An event cannot be used as an overlay on unrelated claims or sources.
        replacement = e.get('replacement_id')
        if (e['action'] == 'correct') != (replacement is not None) or (
            replacement and replacement != e['id'] + ':replacement'
        ):
            raise ValueError('Invalid correction in review history')
        if not all(e[key].strip() for key in ('reviewer', 'time', 'reason')):
            raise ValueError('Missing review attribution')
        for q in e['store']:
            if q.graph_name == EVENTS and q.subject == NamedNode(e['id']):
                continue
            if replacement and (
                q.graph_name == NamedNode(replacement)
                or (
                    q.graph_name == META
                    and (
                        q.subject == NamedNode(replacement)
                        or q.subject.value.startswith(e['id'] + ':evidence:')
                    )
                )
            ):
                continue
            raise ValueError('Unexpected graph data in a review event')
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
        _append_only(original, candidate, right)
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

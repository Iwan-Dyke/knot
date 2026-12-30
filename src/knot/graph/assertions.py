"""Read assertion RDF and replay reviews independently of native note projection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pyoxigraph import NamedNode, Quad, RdfFormat, Store

from knot.graph.rdf import LABEL, META, RDF_TYPE, VOCAB, one, term_value
from knot.graph.review_state import ReviewEvent, read_events, remove_inactive, replay_reviews
from knot.shared.publication import require_published
from knot.shared.storage import managed_path


def identity_bindings(store: Store) -> dict[NamedNode, NamedNode]:
    """Return only accepted bindings, with the same conflict policy for all views."""
    bindings: dict[NamedNode, NamedNode] = {}
    for quad in store.quads_for_pattern(None, NamedNode(VOCAB + 'sourceEntity'), None, META):
        proposal = term_value(quad.subject)
        if one(store, proposal, VOCAB + 'reviewStatus').value != VOCAB + 'Accepted':
            continue
        source = cast(NamedNode, quad.object)
        target = cast(NamedNode, one(store, proposal, VOCAB + 'entity'))
        if source in bindings and bindings[source] != target:
            raise ValueError(f'Conflicting accepted identity: {quad.object}')
        bindings[source] = target
    return bindings


def apply_identities(store: Store) -> Store:
    bindings = identity_bindings(store)
    if not bindings:
        return store
    for source, target in bindings.items():
        for quad in list(store.quads_for_pattern(source, NamedNode(LABEL), None, META)):
            store.add(Quad(target, quad.predicate, quad.object, META))
    assertions = list(
        store.quads_for_pattern(None, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Assertion'), META)
    )
    for assertion in assertions:
        for quad in list(
            store.quads_for_pattern(None, None, None, cast(NamedNode, assertion.subject))
        ):
            subject = bindings.get(cast(NamedNode, quad.subject), quad.subject)
            obj = bindings.get(cast(NamedNode, quad.object), quad.object)
            if subject != quad.subject or obj != quad.object:
                store.remove(quad)
                store.add(Quad(subject, quad.predicate, obj, quad.graph_name))
    return store


@dataclass(frozen=True)
class GraphInputs:
    """Managed files for a graph directory or an explicitly selected RDF file."""

    root: Path
    files: tuple[Path, ...]

    @classmethod
    def resolve(cls, path: str | Path) -> GraphInputs:
        path = Path(path).absolute()
        directory = path.is_dir() or (not path.exists() and path.name == 'graph')
        root = path.parent if directory else path.parent.parent
        path = managed_path(root, path.relative_to(root))
        files = tuple(sorted(path.glob('*.trig'))) if directory else (path,)
        return cls(root.resolve(), files)

    def load(
        self, *, history: bool = False, review_events: list[ReviewEvent] | None = None
    ) -> Store:
        require_published(self.root)
        store = Store()
        for file in self.files:
            path = managed_path(self.root, file.relative_to(self.root))
            store.load(path=path, format=RdfFormat.TRIG)
        events = read_events(self.root) if review_events is None else review_events
        replay_reviews(store, events, history=history)
        require_published(self.root)
        # Fingerprints and corrections must see the original endpoints.
        return store if history else apply_identities(store)

    def projections(self) -> tuple[Store, Store]:
        """Derive the active view from a single replay with the original endpoints."""
        history = self.load(history=True)
        return current_projection(history), history


def current_projection(history: Store, *, preserve_history: bool = True) -> Store:
    """Only keep two RDF stores when the caller needs original endpoints or history."""
    current = history
    if preserve_history:
        current = Store()
        current.extend(history)
    remove_inactive(current)
    return apply_identities(current)

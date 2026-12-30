"""Viewer fallback for missing edge captions."""

from __future__ import annotations

from pyoxigraph import Store

from knot.graph.relationship_labels import DESCRIPTIONS as DESCRIPTIONS
from knot.graph.relationship_labels import RDF as RDF
from knot.graph.relationship_labels import TITLE as TITLE
from knot.graph.relationship_labels import association_labels as association_labels
from knot.graph.relationship_labels import relationship_label as relationship_label


def note_link_label(store: Store, revision: str, index: int) -> str:
    """Read the same link resource that project_navigation creates for this revision."""
    return relationship_label(store, f'{revision}:link:{index}') or 'links to'

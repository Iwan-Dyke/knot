"""Shared RDF terms and scalar lookups used by evidence and graph readers."""

from __future__ import annotations

from typing import cast

from pyoxigraph import BlankNode, Literal, NamedNode, Store, Triple

# KNOT stores scalar objects and identifiers. Embedded RDF-star triples
# are outside the metadata format.
type Term = NamedNode | BlankNode | Literal


BASE = 'urn:knot:'
VOCAB = 'urn:knot:vocab:'
RDF_TYPE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type'
LABEL = 'http://www.w3.org/2000/01/rdf-schema#label'
DERIVED = 'http://www.w3.org/ns/prov#wasDerivedFrom'
ATTRIBUTED = 'http://www.w3.org/ns/prov#wasAttributedTo'


META = NamedNode(BASE + 'metadata')


def term_value(term: Term | Triple) -> str:
    """Read a scalar identifier or literal from a KNOT quad.

    Oxigraph also supports quoted triples. The KNOT metadata format only
    admits terms with a scalar value, including blank node identifiers.
    """
    return cast(Term, term).value


def values(
    store: Store, subject: str, predicate: str, graph: NamedNode | None = META
) -> list[Term]:
    return [
        cast(Term, q.object)
        for q in store.quads_for_pattern(NamedNode(subject), NamedNode(predicate), None, graph)
    ]


def one(store: Store, subject: str, predicate: str, graph: NamedNode | None = META) -> Term:
    found = values(store, subject, predicate, graph)
    if len(found) != 1:
        raise ValueError(f'Expected one {predicate} for {subject}, found {len(found)}')
    return found[0]

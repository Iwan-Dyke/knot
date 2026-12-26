"""Shared RDF vocabulary, deterministic serialisation and metadata access."""

from __future__ import annotations

import tempfile
from collections import defaultdict
from pathlib import Path
from typing import cast

from pyoxigraph import BlankNode, Literal, NamedNode, Store, Triple

from knot.shared.storage import digest

# KNOT stores scalar objects and identifiers. Embedded RDF-star triples
# are outside the metadata format.
type Term = NamedNode | BlankNode | Literal


BASE = 'urn:knot:'
VOCAB = 'urn:knot:vocab:'
RDF_TYPE = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type'
LABEL = 'http://www.w3.org/2000/01/rdf-schema#label'
DERIVED = 'http://www.w3.org/ns/prov#wasDerivedFrom'
ATTRIBUTED = 'http://www.w3.org/ns/prov#wasAttributedTo'


def identifier(kind: str, value: str) -> str:
    return BASE + kind + ':' + digest(value.encode('utf-8'))


def write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(content)
        name = Path(temporary.name)
    try:
        name.replace(path)
    finally:
        name.unlink(missing_ok=True)


class Dataset:
    def __init__(self) -> None:
        self.graphs: defaultdict[str, set[str]] = defaultdict(set)

    def add(
        self,
        subject: str,
        predicate: str,
        obj: str | int | float | bool | Literal,
        *,
        literal: bool = False,
        graph: str = BASE + 'metadata',
    ) -> None:
        # A pre-built literal carries its language or datatype through serialisation.
        term = (
            obj
            if isinstance(obj, Literal)
            else Literal(obj)
            if literal
            else NamedNode(cast(str, obj))
        )
        self.graphs[graph].add(f'{NamedNode(subject)} {NamedNode(predicate)} {term} .')

    def text(self) -> str:
        return ''.join(
            f'{NamedNode(graph)} {{\n' + '\n'.join('  ' + line for line in sorted(lines)) + '\n}\n'
            for graph, lines in sorted(self.graphs.items())
        )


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

"""Deterministic RDF serialisation and the public vocabulary and lookup API."""

from __future__ import annotations

import tempfile
from collections import defaultdict
from pathlib import Path
from typing import cast

from pyoxigraph import Literal, NamedNode

from knot.shared.rdf import ATTRIBUTED as ATTRIBUTED
from knot.shared.rdf import BASE as BASE
from knot.shared.rdf import DERIVED as DERIVED
from knot.shared.rdf import LABEL as LABEL
from knot.shared.rdf import META as META
from knot.shared.rdf import RDF_TYPE as RDF_TYPE
from knot.shared.rdf import VOCAB as VOCAB
from knot.shared.rdf import Term as Term
from knot.shared.rdf import one as one
from knot.shared.rdf import term_value as term_value
from knot.shared.rdf import values as values
from knot.shared.storage import digest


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

"""Run a local SELECT query against the authoritative RDF files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import cast

from pyoxigraph import QuerySolutions, RdfFormat, Store

from knot.graph.assertions import GraphInputs
from knot.graph.assertions import apply_identities as apply_identities
from knot.graph.assertions import identity_bindings as identity_bindings
from knot.reviewing.state import ReviewEvent
from knot.shared.datasets import cli_data_root


def assertion_query(*, frameworks: bool = False, all_knowledge: bool = False) -> str:
    """Select source-backed assertions for the requested record view."""
    existence = 'EXISTS' if frameworks else 'NOT EXISTS'
    record_filter = (
        ''
        if all_knowledge
        else f'FILTER {existence} {{ ?assertion k:recordKind k:FrameworkDefinition }}'
    )
    return f"""
PREFIX k: <urn:knot:vocab:>
PREFIX prov: <http://www.w3.org/ns/prov#>
SELECT ?assertion ?s ?p ?o ?subject ?object ?status ?origin ?quote ?snapshot ?rationale
WHERE {{
 GRAPH <urn:knot:metadata> {{
  ?assertion a k:Assertion ; k:subjectLabel ?subject ; k:objectLabel ?object ;
   k:reviewStatus ?status ; k:origin ?origin ; k:lifecycle k:Active ;
   prov:wasDerivedFrom ?evidence ; k:rationale ?rationale .
  {record_filter}
  VALUES ?status {{ k:Accepted k:Unreviewed }}
  ?evidence k:quote ?quote ; k:revision ?revision .
  ?revision k:snapshotPath ?snapshot .
 }}
 GRAPH ?assertion {{ ?s ?p ?o }}
}} ORDER BY ?assertion
"""


def load_store(
    path: str | Path,
    *,
    history: bool = False,
    include_notes: bool = True,
    allow_empty: bool = False,
    review_events: list[ReviewEvent] | None = None,
) -> Store:
    """Replay the on-disk chain, or the same chain already read for this operation."""
    inputs = GraphInputs.resolve(path)
    root = inputs.root
    if not inputs.files and not (
        allow_empty or (include_notes and (root / 'notes/registry.json').exists())
    ):
        raise ValueError(f'No RDF files found in {path}')
    store = inputs.load(history=history, review_events=review_events)
    if include_notes:
        from knot.writing.notes import build_note_projection

        projection = build_note_projection(root, store)
        if projection:
            store.load(input=projection, format=RdfFormat.TRIG)
        elif not inputs.files and not allow_empty:
            raise ValueError(f'No RDF files found in {path}')
    return store


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('query', type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--graph', type=Path)
    group.add_argument('--data-root', type=Path)
    args = parser.parse_args()
    if args.graph is None:
        args.graph = cli_data_root(parser, args.data_root) / 'graph'
    store = load_store(args.graph)
    results = cast(QuerySolutions, store.query(args.query.read_text()))
    names = [variable.value for variable in results.variables]
    for row in results:
        print(
            json.dumps(
                {key: row[key].value if row[key] is not None else None for key in names},
                ensure_ascii=False,
            )
        )


if __name__ == '__main__':
    main()

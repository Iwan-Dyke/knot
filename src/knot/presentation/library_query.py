"""Bounded, owner-initiated SELECT previews for a running local Library session."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TypedDict

from pyoxigraph import BlankNode, Literal, NamedNode, QuerySolutions, Store, Triple

from knot.graph.query import load_store

MAX_QUERY = 64 * 1024
MAX_ROWS = 250
MAX_RESULT = 2 * 1024 * 1024
TIMEOUT = 15


class Table(TypedDict):
    columns: list[str]
    rows: list[list[dict[str, str] | None]]
    partial: bool


def _term(value: NamedNode | BlankNode | Literal | Triple | None) -> dict[str, str] | None:
    if value is None:
        return None
    if isinstance(value, Literal):
        term = {'type': 'literal', 'value': value.value, 'datatype': value.datatype.value}
        if value.language:
            term['language'] = value.language
        return term
    if isinstance(value, Triple):
        return {'type': 'triple', 'value': str(value)}
    return {'type': 'iri' if isinstance(value, NamedNode) else 'blank', 'value': value.value}


def _validate(query: str) -> None:
    if not query.strip() or len(query.encode()) > MAX_QUERY:
        raise ValueError('Enter a SELECT query of at most 64 KiB.')
    # PyOxigraph has no Python switch for disabling federation. Reject its keyword
    # conservatively, including inside comments, and disallow escaped spellings.
    if re.search(r'service|\\u', query, re.IGNORECASE):
        raise ValueError('Local queries disallow SERVICE and Unicode escapes. Use UTF-8 text.')


def select(store: Store, query: str) -> Table:
    """Use the read-only API. Preserve unbound variables and RDF term identities."""
    _validate(query)
    try:
        results = store.query(query)
    except SyntaxError as error:
        location = re.search(r'at (\d+):(\d+)', str(error))
        hint = f' near line {location[1]}, column {location[2]}' if location else ''
        raise ValueError(f'Check the SELECT syntax{hint}.') from error
    if not isinstance(results, QuerySolutions):
        raise ValueError('Only SELECT queries return a table. Use SELECT here.')
    columns = [v.value for v in results.variables]
    if len(columns) > 64:
        raise ValueError('Choose up to 64 result columns.')
    rows = []
    remaining = MAX_RESULT
    for solution in results:
        if len(rows) >= MAX_ROWS:
            break
        row = [_term(value) for value in solution]
        remaining -= len(json.dumps(row, ensure_ascii=False).encode()) + 2
        if remaining < 0:
            if not rows:
                raise ValueError('The first row exceeds 2 MiB. Select fewer values.')
            break
        rows.append(row)
    else:
        return {'columns': columns, 'rows': rows, 'partial': False}
    return {'columns': columns, 'rows': rows, 'partial': True}


def preview(root: Path, query: str) -> Table:
    """A slow join or large intermediate result must not exhaust the editing process."""
    _validate(query)
    try:
        job = subprocess.run(
            [sys.executable, '-P', '-m', 'knot.presentation.library_query'],
            input=json.dumps({'root': str(root), 'query': query}).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=TIMEOUT,
            check=True,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError('Query exceeded 15 seconds. Narrow the query and try again.') from error
    except subprocess.CalledProcessError as error:
        raise ValueError('The local query could not finish. Try a smaller query.') from error
    result = json.loads(job.stdout)
    if 'error' in result:
        raise ValueError(result['error'])
    return result


def _main() -> None:
    import resource

    # This worker runs only in KNOT's Linux/WSL owner session.
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = 2 * 1024**3
    if soft == resource.RLIM_INFINITY or soft > limit:
        resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    data = json.load(sys.stdin.buffer)
    store = load_store(Path(data['root']) / 'graph', allow_empty=True)
    try:
        result = select(store, data['query'])
    except ValueError as error:
        result = {'error': str(error)}
    print(json.dumps(result))


if __name__ == '__main__':
    _main()

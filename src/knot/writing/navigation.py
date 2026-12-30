"""Versioned, author-declared note navigation and source-backed referents."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pyoxigraph import NamedNode

from knot.evidence.note_schema import validate_navigation as validate_navigation
from knot.evidence.revisions import list_notes, read_note
from knot.graph.note_projection import project_navigation as project_navigation


def theme_choices(root: str | Path) -> list[dict[str, Any]]:
    from knot.writing.themes import read_catalogue

    return read_catalogue(root)['themes']


def validate_selection(
    root: str | Path, value: dict[str, Any], body: str, *, previous: dict[str, Any] | None = None
) -> None:
    from knot.graph.assertions import GraphInputs

    validate_navigation(value, body)
    catalogue = {t['id']: t['label'] for t in theme_choices(root)}
    for theme in value['themes']:
        if (
            theme not in (previous or {}).get('themes', [])
            and catalogue.get(theme['id']) != theme['label']
        ):
            raise ValueError('Select an existing theme from the catalogue')
    for link in value['links']:
        read_note(root, link['note'])
    existing = {
        e['id'] for n in list_notes(root) for e in n.get('navigation', {}).get('declarations', [])
    }
    retained = {e['id']: e for e in (previous or {}).get('declarations', [])}
    store = GraphInputs.resolve(Path(root) / 'graph').load()
    for entity in value['declarations']:
        if entity['id'] in existing and retained.get(entity['id']) != entity:
            raise ValueError('Entity identifier already declared; reuse its association')
        if entity['id'] not in retained and any(
            store.quads_for_pattern(NamedNode(entity['id']), None, None, None)
        ):
            raise ValueError('Entity identifier already exists in the graph; select it instead')

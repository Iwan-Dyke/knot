"""Owner-local source selection for the shared, resumable note authoring workflow."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pyoxigraph import NamedNode

from knot.curating.provenance import owner_sources
from knot.evidence.note_schema import REVISION
from knot.evidence.revisions import list_notes
from knot.graph.rdf import LABEL, META, VOCAB, term_value, values


def source_choices(root: str | Path) -> list[dict[str, str]]:
    choices = [
        {
            'title': note['title'] or 'Untitled',
            'revision': note['revision'],
            'search': ' '.join([note['title'] or '', note['note'], note['revision']]),
        }
        for note in list_notes(root)
    ]
    store = owner_sources(root).store
    for quad in store.quads_for_pattern(None, NamedNode(VOCAB + 'snapshotPath'), None, META):
        revision = term_value(quad.subject)
        if revision.startswith(REVISION):
            continue
        labels = {
            label.value
            for ref in store.quads_for_pattern(
                None, NamedNode(VOCAB + 'revision'), quad.subject, META
            )
            for label in values(store, term_value(ref.subject), LABEL)
        }
        title = ' / '.join(sorted(labels)) or term_value(quad.object)
        choices.append(
            {
                'title': title,
                'revision': revision,
                'search': ' '.join([title, revision, term_value(quad.object)]),
            }
        )
    return sorted(choices, key=lambda source: (source['title'].casefold(), source['revision']))


def review_sources(root: str | Path, derivation: dict[str, Any]) -> list[str]:
    lines = [f'Derivation: {derivation["method"]}', f'Qualification: {derivation["qualification"]}']
    reader = owner_sources(root)
    for pin in derivation['sources']:
        _, source = reader.read(pin['revision'])
        note = source.get('native_note', {})
        lines += [
            f'Source: {note.get("title") or source["snapshot"]} '
            f'(author: {note.get("author") or "Unknown"})',
            f'  Revision: {pin["revision"]}',
            f'  Line {pin["start_line"]}, character {pin["character_offset"]}: {pin["quote"]!r}',
        ]
    return lines

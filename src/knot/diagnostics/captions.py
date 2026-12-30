"""Read-only coverage checks for optional captions on saved note relationships."""

from collections.abc import Iterator

from pyoxigraph import Store

from knot.diagnostics.reports import Counts, Reporter
from knot.evidence.revisions import Note
from knot.presentation.relationship_labels import association_labels, relationship_label


def audit_captions(
    store: Store,
    revisions: dict[str, Note],
    current: list[Note],
    bindings: dict[str, str],
    counts: Counts,
    report: Reporter,
) -> None:
    associations = association_labels(store)

    def edges(saved: Note) -> Iterator[tuple[str, str, bool]]:
        revision = saved['revision']
        nav = saved.get('navigation') or {}
        for index, link in enumerate(nav.get('links', [])):
            label = relationship_label(store, f'{revision}:link:{index}')
            yield 'link', link['note'], label is not None
        entities = set(saved['entities'])
        entities.update(item['id'] for item in nav.get('declarations', []))
        for target in sorted({bindings.get(item, item) for item in entities} - {saved['note']}):
            yield 'association', target, (revision, target) in associations

    # The link index belongs to a single revision. Match by destination, including
    # the type of edge, when checking earlier revisions. Never transfer wording.
    heads = {note['revision'] for note in current}
    previous = {
        (saved['note'], kind, target)
        for revision, saved in revisions.items()
        if revision not in heads
        for kind, target, captioned in edges(saved)
        if captioned
    }
    for kind in ('link', 'association'):
        counts[f'current_note_{kind}s'] = counts[f'captioned_note_{kind}s'] = 0
    for saved in current:
        for kind, target, captioned in edges(saved):
            counts[f'current_note_{kind}s'] += 1
            if captioned:
                counts[f'captioned_note_{kind}s'] += 1
            elif (saved['note'], kind, target) in previous:
                report(
                    'warnings',
                    'note_caption_lapsed',
                    saved['revision'],
                    'An earlier revision captioned this target. Review the current wording.',
                    kind=kind,
                    target=target,
                )

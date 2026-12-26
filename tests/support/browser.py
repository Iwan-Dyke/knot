"""Build disposable viewer snapshots and inspect the local editor's saved data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from knot.curating.provenance import source_pin
from knot.graph.knowledge import rebuild
from knot.ingestion.inventory import build_inventory
from knot.ingestion.migrate import migrate
from knot.presentation.library import export_library
from knot.shared.storage import atomic_json, digest
from knot.writing.examples import build_examples
from knot.writing.notes import create_note, list_notes, note_history
from knot.writing.themes import add_themes


def library(folder: Path) -> dict[str, str]:
    root = folder / 'data'
    ids = build_examples(root)
    export_library(root, folder / 'library.html', visual_theme='paper')
    export_library(root, folder / 'demo.html', visual_theme='paper', initial_record=ids['project'])
    return ids


def review(root: Path) -> None:
    """One disposable source with two proposed matches and an independent claim."""
    ids = build_examples(root)
    quote = 'The garden group worked on the rainwater experiment.'
    body = '# Field visit\n\n' + quote + '\n'
    sha = digest(body.encode())
    with ZipFile(root / 'sources/field.zip', 'w') as archive:
        archive.writestr('field/visit.md', body)
    build_inventory(root)
    claim = {
        'quote': quote,
        'source_sha256': sha,
        'subject': 'Garden group',
        'predicate': 'workedOn',
        'object': 'Rainwater experiment',
        'origin': 'explicit',
        'rationale': 'A visit report describes the work.',
    }
    bindings = [
        {
            'source_sha256': sha,
            'label': label,
            'entity_id': ids[target],
            'status': 'unreviewed',
            'rationale': 'Compare the description in the visit report with the project records.',
        }
        for label, target in [('Garden group', 'volunteers'), ('Rainwater experiment', 'project')]
    ]
    atomic_json(root / 'curation/curated-visit.json', [claim])
    atomic_json(root / 'curation/entities.json', {'bindings': bindings})
    migrate(root)
    rebuild(root)


def legacy(folder: Path) -> None:
    from viewer_fixture import write_account_fixture, write_fixture, write_note_fixture

    from knot.presentation.visualise import main as visualise

    write_fixture(folder / 'synthetic.html')
    write_note_fixture(folder / 'notes.html')
    root = folder / 'accounts'
    write_account_fixture(root)
    visualise(['--graph', str(root / 'graph'), '--output', str(folder / 'accounts.html')])


def editor(root: Path) -> dict[str, str]:
    add_themes(root, [{'id': 'gardens', 'label': 'Gardens'}, {'id': 'ideas', 'label': 'Ideas'}])
    plain = create_note(root, 'First paragraph.\r\n\r\nCafé 🌿', author='Example writer')
    org = create_note(root, '* Heading\n\nAn Org observation.', title='Org account', format='org')
    curated = create_note(
        root,
        'A qualified restatement.',
        title='Curated account',
        author='Example curator',
        agent='Test',
        derivation={
            'method': 'faithful_restatement',
            'qualification': 'One account.',
            'sources': [source_pin(root, plain['revision'], 'First paragraph.', 0)],
        },
    )
    return {
        'plain': plain['note'],
        'revision': plain['revision'],
        'org': org['note'],
        'curated': curated['note'],
    }


def remove_theme(root: Path) -> None:
    """Simulate catalogue drift after the save succeeds but its response is lost."""
    path = root / 'organisation/catalogue.json'
    catalogue = json.loads(path.read_text())
    catalogue['themes'] = [theme for theme in catalogue['themes'] if theme['id'] != 'ideas']
    path.write_text(json.dumps(catalogue))


def external_note(root: Path) -> None:
    create_note(
        root,
        'Garden project is a proposal.',
        title='External project',
        navigation={
            'themes': [],
            'links': [],
            'declarations': [
                {
                    'id': 'urn:knot:entity:00000000-0000-4000-8000-000000000302',
                    'label': 'Garden project',
                    'type': 'Project',
                    'quote': 'Garden project',
                    'offset': 0,
                }
            ],
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    actions = parser.add_subparsers(dest='action', required=True)
    for name in (
        'library',
        'folders',
        'legacy',
        'editor',
        'review',
        'notes',
        'remove-theme',
        'external-note',
        'offline',
        'clusters',
    ):
        actions.add_parser(name)
    actions.add_parser('scale')
    theme = actions.add_parser('theme')
    theme.add_argument('name')
    theme.add_argument('style')
    actions.add_parser('history').add_argument('note')
    args = parser.parse_args()
    folder = args.folder
    root = folder / 'dataset'
    match args.action:
        case 'library':
            print(json.dumps(library(folder)))
        case 'review':
            review(root)
        case 'folders':
            from support.library_folders import folder_views

            print(json.dumps(folder_views(folder)))
        case 'legacy':
            legacy(folder)
        case 'clusters':
            from knot.presentation.library import render_snapshot
            from support.live_network import clustered_notes

            (folder / 'clusters.html').write_text(
                render_snapshot(clustered_notes(), visual_theme='paper')
            )
        case 'scale':
            from library_scale_fixture import model_for

            from knot.presentation.library import render_snapshot

            (folder / 'scale.html').write_text(
                render_snapshot(model_for('M'), visual_theme='paper')
            )
        case 'theme':
            from viewer_fixture import write_fixture

            write_fixture(folder / f'{args.name}.html', visual_theme=args.style)
        case 'editor':
            print(json.dumps(editor(root)))
        case 'notes':
            print(json.dumps(list_notes(root)))
        case 'history':
            print(json.dumps(note_history(root, args.note)))
        case 'remove-theme':
            remove_theme(root)
        case 'external-note':
            external_note(root)
        case 'offline':
            export_library(root, folder / 'offline.html')


if __name__ == '__main__':
    main()

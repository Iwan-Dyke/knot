"""Two views of the same project using the public garden and extra synthetic notes."""

from __future__ import annotations

import json
from pathlib import Path

from knot.presentation.library import export_library
from knot.presentation.library_folders import PATH
from knot.writing.examples import build_examples
from knot.writing.notes import create_note


def folder_views(folder: Path) -> dict[str, str]:
    root = folder / 'garden'
    ids = build_examples(root)
    for title, text, subject in (
        ('Watering rota', 'Share the weekend watering between volunteers.', 'volunteers'),
        ('Welcome morning', 'Introduce new volunteers to the garden beds.', 'volunteers'),
        ('Tank location', 'Which level spot could support the rainwater tank?', 'tank'),
        ('Capacity estimate', 'Compare tank capacity with demand during a dry week.', 'tank'),
        ('Mulch experiment', 'Compare moisture loss with and without mulch.', 'concept'),
        ('Drip irrigation', 'Could a drip line reduce water use?', 'concept'),
        ('Open day', 'Pick a date to invite neighbours to the garden.', 'project'),
    ):
        create_note(
            root,
            text,
            title=title,
            entities=sorted({ids['project'], ids[subject]}),
            kind='Idea',
            navigation={
                'themes': [{'id': 'projects', 'label': 'Projects'}],
                'links': [],
                'declarations': [],
            },
        )
    export_library(root, folder / 'automatic.html', visual_theme='paper')
    season = {
        'id': 'season',
        'label': 'This season',
        'subjects': [ids['tank']],
        'folders': [{'id': 'checks', 'label': 'Site checks', 'notes': [ids['observation']]}],
    }
    projects = {'notes': [ids['garden']], 'folders': [season]}
    (root / PATH).write_text(
        json.dumps({'schema_version': 1, 'themes': {'projects': projects}}, indent=2),
        encoding='utf-8',
    )
    export_library(root, folder / 'custom.html', visual_theme='paper')
    return ids

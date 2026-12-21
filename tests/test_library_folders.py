"""Folder placement is local to one theme and cannot change a record's membership."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from knot.graph.knowledge import Record
from knot.presentation.library import export_library
from knot.presentation.library_folders import PATH, theme_folders
from knot.writing.examples import build_examples

THEMES = {name: {'label': name.title()} for name in ('garden', 'summer')}


def _note(*subjects: str, themes: tuple[str, ...] = ('garden',)) -> Record:
    return {
        'navigation': {'themes': [{'id': name, 'label': name.title()} for name in themes]},
        'entities': list(subjects),
        'kind': 'Idea',
    }


def _settings(root: Path, **themes: object) -> Path:
    path = root / PATH
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({'schema_version': 1, 'themes': themes}), encoding='utf-8')
    return path


@pytest.fixture
def notes() -> dict[str, Record]:
    return {
        'a': _note('plot', 'soil', themes=('garden', 'summer')),
        'b': _note('plot', 'soil', 'water', themes=('garden', 'summer')),
        'c': _note('plot', 'water'),
        'd': _note('plot', 'water'),
        'e': _note('plot', 'seeds'),
        'f': _note('plot'),
        'outside': _note('water', themes=('summer',)),
    }


@pytest.fixture
def entities() -> dict[str, Record]:
    return {name: {'title': name.title()} for name in ('plot', 'soil', 'water', 'seeds')}


class TestAutomaticFolders:
    def test_prefers_a_useful_split_and_leaves_singles_in_sight(self, tmp_path, notes, entities):
        result = theme_folders(tmp_path, notes, entities, THEMES)
        assert result == {
            'garden': [
                {'id': 'subject:water', 'title': 'Water', 'notes': ['b', 'c', 'd'], 'folders': []}
            ]
        }
        assert theme_folders(tmp_path, dict(reversed(notes.items())), entities, THEMES) == result
        assert not list(tmp_path.iterdir())

    def test_other_direct_themes_can_narrow_an_unassociated_collection(self, tmp_path):
        notes = {str(i): _note() for i in range(6)}
        for key in ('1', '3'):
            notes[key] = _note(themes=('garden', 'summer'))
        themes = {**THEMES, 'summer': {'label': 'Summer research'}}
        assert theme_folders(tmp_path, notes, {}, themes) == {
            'garden': [
                {
                    'id': 'theme:summer',
                    'title': 'Also in Summer research',
                    'notes': ['1', '3'],
                    'folders': [],
                }
            ]
        }

    def test_same_labels_never_merge_subjects_or_turn_text_into_membership(self, tmp_path):
        notes = {str(i): _note('a' if i < 2 else 'b') for i in range(4)}
        notes['4'] = {**_note(), 'title': 'Soil'}
        notes['5'] = _note('missing')
        entities = {'a': {'title': 'Soil'}, 'b': {'title': 'Soil'}}
        groups = theme_folders(tmp_path, notes, entities, THEMES)['garden']
        assert [(g['id'], g['notes']) for g in groups] == [
            ('subject:a', ['0', '1']),
            ('subject:b', ['2', '3']),
        ]

    def test_small_themes_and_nearly_universal_subjects_stay_flat(self, tmp_path):
        notes = {str(i): _note('plot') for i in range(5)}
        notes['5'] = _note()
        assert theme_folders(tmp_path, notes, {'plot': {'title': 'Plot'}}, THEMES) == {}
        assert theme_folders(tmp_path, dict(list(notes.items())[:2]), {}, THEMES) == {}


class TestOwnerFolders:
    def test_pins_win_over_subjects_and_unmatched_notes_still_group(
        self, tmp_path, notes, entities
    ):
        _settings(
            tmp_path,
            garden={
                'notes': ['e'],
                'folders': [
                    {
                        'id': 'land',
                        'label': 'Land',
                        'subjects': ['soil', 'seeds'],
                        'folders': [
                            {'id': 'bed', 'label': 'Raised bed', 'notes': ['b', 'outside']}
                        ],
                    },
                    {'id': 'gone', 'label': 'Old label', 'notes': ['absent']},
                ],
            },
            summer={
                'automatic': False,
                'folders': [{'id': 'land', 'label': 'Plan', 'notes': ['b']}],
            },
        )
        result = theme_folders(tmp_path, notes, entities, THEMES)
        assert result['garden'] == [
            {
                'id': 'folder:land',
                'title': 'Land',
                'notes': ['a'],
                'folders': [
                    {'id': 'folder:bed', 'title': 'Raised bed', 'notes': ['b'], 'folders': []}
                ],
            },
            {'id': 'subject:water', 'title': 'Water', 'notes': ['c', 'd'], 'folders': []},
        ]
        assert result['summer'] == [
            {'id': 'folder:land', 'title': 'Plan', 'notes': ['b'], 'folders': []}
        ]

    def test_subject_priority_is_children_then_parent_in_file_order(
        self, tmp_path, notes, entities
    ):
        _settings(
            tmp_path,
            garden={
                'automatic': False,
                'folders': [
                    {
                        'id': 'soil',
                        'label': 'Soil',
                        'subjects': ['soil'],
                        'folders': [{'id': 'rain', 'label': 'Rain', 'subjects': ['water']}],
                    },
                    {'id': 'other', 'label': 'Other', 'subjects': ['plot']},
                ],
            },
        )
        first, second = theme_folders(tmp_path, notes, entities, THEMES)['garden']
        assert first['notes'] == ['a']
        assert first['folders'][0]['notes'] == ['b', 'c', 'd']
        assert second['notes'] == ['e', 'f']

    def test_turning_off_automatic_placement_is_scoped(self, tmp_path, notes, entities):
        _settings(tmp_path, garden={'automatic': False})
        assert theme_folders(tmp_path, notes, entities, THEMES) == {}

    @pytest.mark.parametrize(
        'bad',
        [
            b'\xff',
            b'{',
            b'[]',
            b'{"schema_version":true,"themes":{}}',
            b'{"schema_version":2,"themes":{}}',
            b'{"schema_version":1,"themes":{"garden":{},"garden":{}}}',
            b'{"schema_version":1,"themes":[]}',
            b'{"schema_version":1,"themes":{"../":{}}}',
        ],
    )
    def test_malformed_settings_are_never_replaced(self, tmp_path, bad):
        path = _settings(tmp_path)
        path.write_bytes(bad)
        with pytest.raises(ValueError, match='library-folders.json'):
            theme_folders(tmp_path, {}, {}, {})
        assert path.read_bytes() == bad

    @pytest.mark.parametrize(
        'bad',
        [
            None,
            {'automatic': 1},
            {'unknown': []},
            {'folders': {}},
            {'notes': 'a'},
            {'folders': [{'id': 'one', 'label': '   '}]},
            {'folders': [{'id': 'Bad slug', 'label': 'One'}]},
            {'folders': [{'id': 'one', 'label': 'One', 'subjects': [None]}]},
            {'folders': [{'id': 'one', 'label': 'One', 'note': 'typo'}]},
            {
                'folders': [
                    {'id': 'one', 'label': 'One', 'folders': [{'id': 'one', 'label': 'Two'}]}
                ]
            },
            {'notes': ['a'], 'folders': [{'id': 'one', 'label': 'One', 'notes': ['a']}]},
        ],
    )
    def test_ambiguous_rules_fail_even_in_an_unused_theme(self, tmp_path, bad):
        _settings(tmp_path, unused=bad)
        with pytest.raises(ValueError, match='library-folders.json'):
            theme_folders(tmp_path, {}, {}, {})

    def test_dataset_redirects_are_rejected(self, tmp_path):
        target = tmp_path / 'other'
        target.mkdir()
        (tmp_path / 'organisation').symlink_to(target)
        with pytest.raises(ValueError, match='Unsafe dataset path'):
            theme_folders(tmp_path, {}, {}, {})


@pytest.mark.integration
class TestFolderExport:
    def test_reuse_tracks_overrides_without_changing_the_underlying_notes(self, tmp_path):
        root = tmp_path / 'example'
        ids = build_examples(root)
        output = tmp_path / 'view.html'
        original = export_library(root, output, reuse=True)
        assert original['theme_folders'] == {}
        path = _settings(
            root,
            projects={
                'folders': [
                    {'id': 'work', 'label': 'Trial </script>', 'subjects': [ids['tank']]},
                    {'id': 'unused', 'label': 'Absent label', 'notes': ['absent-reference']},
                ]
            },
        )
        configured = export_library(root, output, reuse=True)
        assert configured['notes'] == original['notes']
        assert configured['relations'] == original['relations']
        assert configured['theme_folders']['projects'][0]['notes'] == sorted(
            [ids['trial_note'], ids['decision_note'], ids['observation']]
        )
        html = output.read_text(encoding='utf-8')
        assert 'Trial </script>' not in html
        assert 'Absent label' not in html
        assert 'absent-reference' not in html
        path.unlink()
        assert export_library(root, output, reuse=True)['theme_folders'] == {}

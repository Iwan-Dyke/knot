"""Resolve dataset-owned and automatic Library paths from the verified read projection."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

from knot.graph.knowledge import Record
from knot.shared.storage import managed_path

PATH = 'organisation/library-folders.json'


class ThemeFolder(TypedDict):
    """Only occupied folders and existing note IDs travel in the snapshot."""

    id: str
    title: str
    notes: list[str]
    folders: list[ThemeFolder]


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(f'Duplicate key in {PATH}')
    return result


def _slug(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r'[a-z][a-z0-9-]*', value))


def _ids(value: object, field_name: str) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(key, str) or not key.strip() or key.strip() != key for key in value
    ):
        raise ValueError(f'{PATH} needs a list of IDs for {field_name}')
    return value


@dataclass
class _Plan:
    automatic: bool = True
    folders: list[ThemeFolder] = field(default_factory=list)
    # A pin to None keeps the note directly under its theme.
    pins: dict[str, ThemeFolder | None] = field(default_factory=dict)
    subjects: dict[str, tuple[int, ThemeFolder]] = field(default_factory=dict)

    def pin(self, ids: object, folder: ThemeFolder | None) -> None:
        for key in _ids(ids, 'notes'):
            if key in self.pins:
                raise ValueError(f'Place a note only once per theme in {PATH}')
            self.pins[key] = folder

    def branches(self, value: object, seen: set[str]) -> list[ThemeFolder]:
        if not isinstance(value, list):
            raise ValueError(f'Expected a folders list in {PATH}')
        result: list[ThemeFolder] = []
        for item in value:
            if not isinstance(item, dict) or set(item) - {
                'id',
                'label',
                'notes',
                'subjects',
                'folders',
            }:
                raise ValueError(f'Invalid folder fields in {PATH}')
            key, label = item.get('id'), item.get('label')
            if not _slug(key) or key in seen:
                raise ValueError(f'Folder IDs must be unique lowercase slugs per theme in {PATH}')
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f'Expected a nonempty folder label in {PATH}')
            seen.add(key)
            folder: ThemeFolder = {
                'id': f'folder:{key}',
                'title': label.strip(),
                'notes': [],
                'folders': self.branches(item.get('folders', []), seen),
            }
            self.pin(item.get('notes', []), folder)
            # Children precede the parent, then siblings follow the owner's order.
            for subject in _ids(item.get('subjects', []), 'subjects'):
                if subject in self.subjects:
                    raise ValueError(f'Place a subject only once per theme in {PATH}')
                self.subjects[subject] = len(self.subjects), folder
            result.append(folder)
        return result

    def assign(self, items: dict[str, Record], entities: dict[str, Record]) -> set[str]:
        """Reserve explicit notes before matching subjects, including pins to the theme."""
        remaining = set(items)
        if not self.pins and not self.subjects:
            return remaining
        for key in sorted(items):
            if key in self.pins:
                folder = self.pins[key]
            else:
                matches = [
                    self.subjects[subject]
                    for subject in items[key]['entities']
                    if subject in entities and subject in self.subjects
                ]
                if not matches:
                    continue
                _, folder = min(matches)
            remaining.remove(key)
            if folder is not None:
                folder['notes'].append(key)
        return remaining


def _read(root: Path) -> dict[str, _Plan]:
    path = managed_path(root, PATH)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError(f'Invalid JSON in {PATH}') from error
    if (
        not isinstance(data, dict)
        or set(data) != {'schema_version', 'themes'}
        or type(data['schema_version']) is not int
        or data['schema_version'] != 1
        or not isinstance(data['themes'], dict)
    ):
        raise ValueError(f'Expected schema_version 1 and themes in {PATH}')
    plans = {}
    for key, item in data['themes'].items():
        if (
            not _slug(key)
            or not isinstance(item, dict)
            or set(item) - {'automatic', 'notes', 'folders'}
            or not isinstance(item.get('automatic', True), bool)
        ):
            raise ValueError(f'Invalid theme ID or settings in {PATH}')
        plan = _Plan(automatic=item.get('automatic', True))
        plan.pin(item.get('notes', []), None)
        plan.folders = plan.branches(item.get('folders', []), set())
        plans[key] = plan
    return plans


def _occupied(folders: list[ThemeFolder]) -> list[ThemeFolder]:
    result = []
    for folder in folders:
        folder['folders'] = _occupied(folder['folders'])
        if folder['notes'] or folder['folders']:
            result.append(folder)
    return result


def _automatic(
    theme: str,
    members: dict[str, Record],
    entities: dict[str, Record],
    themes: dict[str, Record],
    remaining: set[str],
    reserved: set[str],
) -> list[ThemeFolder]:
    """Prefer subjects that divide this theme, then intersections with other themes."""
    if len(members) < 5 or len(remaining) < 2:
        return []
    titles: dict[str, str] = {}
    candidates: dict[str, set[str]] = defaultdict(set)
    for key, note in members.items():
        for subject in note['entities']:
            if subject in entities and entities[subject]['title'] != subject:
                group = f'subject:{subject}'
                candidates[group].add(key)
                titles[group] = entities[subject]['title']
        for other in note['navigation']['themes']:
            if other['id'] != theme:
                group = f'theme:{other["id"]}'
                candidates[group].add(key)
                titles[group] = f'Also in {themes[other["id"]]["label"]}'

    def priority(group: str) -> tuple[bool, int, str]:
        size = len(candidates[group])
        # A ubiquitous label adds a click without narrowing the list. Stable IDs
        # break ties independently of the order of notes or their display labels.
        return group.startswith('theme:'), -min(size, len(members) - size), group

    folders: list[ThemeFolder] = []
    for group in sorted(candidates, key=priority):
        if len(remaining) < 2:
            break
        if len(members) - len(candidates[group]) < 2 or titles[group].casefold() in reserved:
            continue
        selected = candidates[group] & remaining
        if len(selected) < 2:
            continue
        folders.append(
            {'id': group, 'title': titles[group], 'notes': sorted(selected), 'folders': []}
        )
        remaining.difference_update(selected)
    return sorted(folders, key=lambda folder: folder['title'].casefold())


def theme_folders(
    root: Path,
    notes: dict[str, Record],
    entities: dict[str, Record],
    themes: dict[str, Record],
) -> dict[str, list[ThemeFolder]]:
    """File each note at most once per explicit theme. Unplaced notes stay at its root."""
    plans = _read(root)
    members: dict[str, dict[str, Record]] = defaultdict(dict)
    for key, note in notes.items():
        for theme in note['navigation']['themes']:
            members[theme['id']][key] = note
    result = {}
    for theme, items in members.items():
        plan = plans.get(theme, _Plan())
        remaining = plan.assign(items, entities)
        folders = _occupied(plan.folders)
        if plan.automatic:
            reserved = {item['title'].casefold() for item in folders}
            reserved.add(themes[theme]['label'].casefold())
            folders.extend(_automatic(theme, items, entities, themes, remaining, reserved))
        if folders:
            result[theme] = folders
    return result

"""On-disk note identifiers, manifest encoding and validation independent of any dataset."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from pyoxigraph import NamedNode

from knot.evidence.pins import NATIVE_REVISION, validate_derivation
from knot.shared.storage import unique_fields
from knot.shared.vocabulary import DECLARABLE_TYPES, KINDS

NOTE = 'urn:knot:note:'
REVISION = NATIVE_REVISION
HASH = re.compile(r'[0-9a-f]{64}')
FIELDS = {
    'schema_version',
    'note',
    'parent',
    'body_sha256',
    'body_path',
    'format',
    'created_at',
    'modified_at',
    'title',
    'author',
    'agent',
    'reason',
}


def validate_kind(value: object) -> None:
    if value is not None and (not isinstance(value, str) or value not in KINDS):
        raise ValueError('Unknown note knowledge kind')


def entity_ids(entities: object) -> list[str]:
    if not isinstance(entities, (list, tuple, set, frozenset)):
        raise ValueError('Note entities must be a collection of explicit IRIs')
    for entity in entities:
        if not isinstance(entity, str):
            raise ValueError('Note entities must be explicit IRIs')
        NamedNode(entity)
    return sorted(set(entities))


def encode_manifest(value: object) -> bytes:
    return (
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n'
    ).encode('utf-8')


def validate_note_id(value: object) -> None:
    if not isinstance(value, str) or not value.startswith(NOTE):
        raise ValueError('Invalid note identifier')
    try:
        key = str(UUID(value.removeprefix(NOTE)))
    except ValueError as error:
        raise ValueError('Invalid note identifier') from error
    if value != NOTE + key:
        raise ValueError('Invalid note identifier')


def revision_hash(value: object) -> str:
    if not isinstance(value, str) or not value.startswith(REVISION):
        raise ValueError('Invalid note revision identifier')
    key = value.removeprefix(REVISION)
    if not HASH.fullmatch(key):
        raise ValueError('Invalid note revision identifier')
    return key


def validate_metadata(
    format: object, title: object, author: object, agent: object, reason: object
) -> None:
    if format not in ('markdown', 'org') or any(
        value is not None and not isinstance(value, str) for value in (title, author, agent, reason)
    ):
        raise ValueError('Notes require Markdown/Org and optional text metadata')


def validate_curated_metadata(
    derivation: object, title: object, author: object, agent: object
) -> None:
    if derivation is None:
        return

    validate_derivation(derivation)
    if not all(isinstance(value, str) and value.strip() for value in (title, author, agent)):
        raise ValueError('Curated notes require a title, actual author and saving agent')


def validate_navigation(value: object, body: str | None = None) -> None:
    if not isinstance(value, dict) or set(value) != {'themes', 'links', 'declarations'}:
        raise ValueError('Navigation requires themes, links and declarations')
    if any(not isinstance(items, list) for items in value.values()):
        raise ValueError('Navigation fields must be lists')
    for theme in value['themes']:
        if (
            not isinstance(theme, dict)
            or set(theme) != {'id', 'label'}
            or not isinstance(theme['id'], str)
            or not re.fullmatch('[a-z][a-z0-9-]*', theme['id'])
            or not isinstance(theme['label'], str)
            or not theme['label'].strip()
        ):
            raise ValueError('Invalid theme selection')
    for link in value['links']:
        if (
            not isinstance(link, dict)
            or set(link) != {'note', 'reason'}
            or not isinstance(link['reason'], str)
            or not link['reason'].strip()
        ):
            raise ValueError('Note links need a target and explanation')
        validate_note_id(link['note'])
    for entity in value['declarations']:
        _validate_declaration(entity, body)
    for field, key in (('themes', 'id'), ('links', 'note'), ('declarations', 'id')):
        ids = [item[key] for item in value[field]]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate navigation selection')


def _validate_declaration(entity: object, body: str | None) -> None:
    if not isinstance(entity, dict) or set(entity) != {
        'id',
        'label',
        'type',
        'quote',
        'offset',
    }:
        raise ValueError('Invalid entity declaration')
    if not isinstance(entity['id'], str) or not entity['id'].startswith('urn:knot:entity:'):
        raise ValueError('Invalid declared entity identifier')
    if str(UUID(entity['id'].removeprefix('urn:knot:entity:'))) != entity['id'][16:]:
        raise ValueError('Invalid declared entity UUID')
    if (
        entity['type'] not in DECLARABLE_TYPES
        or not isinstance(entity['label'], str)
        or not entity['label'].strip()
    ):
        raise ValueError('Entity needs a name and supported type')
    if (
        not isinstance(entity['quote'], str)
        or not entity['quote']
        or type(entity['offset']) is not int
        or entity['offset'] < 0
    ):
        raise ValueError('Entity declaration needs exact source text and offset')
    if (
        body is not None
        and body[entity['offset'] : entity['offset'] + len(entity['quote'])] != entity['quote']
    ):
        raise ValueError('Entity quotation does not match note text')


def decode_manifest(raw: bytes, note: str) -> dict[str, Any]:
    """Check the exact encoding before supplying defaults for older revisions."""
    value = json.loads(raw, object_pairs_hook=unique_fields)
    version = value.get('schema_version') if isinstance(value, dict) else None
    fields = FIELDS | {'entities', 'kind'} if version in (2, 3, 4) else FIELDS
    if version in (3, 4):
        fields |= {'derivation'}
    if version == 4:
        fields |= {'navigation'}
    if (
        not isinstance(value, dict)
        or set(value) != fields
        or type(version) is not int
        or version not in (1, 2, 3, 4)
        or value['note'] != note
        or not isinstance(value['body_sha256'], str)
        or not HASH.fullmatch(value['body_sha256'])
        or encode_manifest(value) != raw
    ):
        raise ValueError('Invalid note revision manifest')
    _validate_fields(value)
    return value


def _validate_fields(value: dict[str, Any]) -> None:
    version = value['schema_version']
    entities, kind = value.get('entities', []), value.get('kind')
    if not isinstance(entities, list) or entities != entity_ids(entities):
        raise ValueError('Invalid note association metadata')
    validate_kind(kind)
    validate_metadata(
        value['format'], value['title'], value['author'], value['agent'], value['reason']
    )
    if version in (3, 4):
        validate_curated_metadata(
            value.get('derivation'), value['title'], value['author'], value['agent']
        )
        if version == 3 and value['derivation'] is None:
            raise ValueError('Curated revision requires derivation metadata')
    if value['parent'] is not None:
        revision_hash(value['parent'])
    for field in ('created_at', 'modified_at'):
        timestamp = value[field]
        if not isinstance(timestamp, str):
            raise ValueError('Invalid note timestamp')
        parsed = datetime.fromisoformat(timestamp)
        if (
            parsed.tzinfo != timezone.utc
            or parsed.isoformat(timespec='microseconds').replace('+00:00', 'Z') != timestamp
        ):
            raise ValueError('Invalid note timestamp')
    if value['body_path'] != f'sources/revisions/{value["body_sha256"]}/note.txt':
        raise ValueError('Invalid note body path')

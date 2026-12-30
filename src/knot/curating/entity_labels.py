"""Source-backed display names, independent of identity and assertion history."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pyoxigraph import NamedNode, Store

from knot.curating.provenance import validate_sources
from knot.shared.storage import managed_path

if TYPE_CHECKING:
    from knot.graph.access import AccessScope


def _profile(value: dict[str, Any]) -> None:
    fields = {'entity', 'preferred_label', 'aliases', 'agent', 'reason', 'sources'}
    if set(value) != fields:
        raise ValueError('Entity label profiles require identity, names, attribution and sources')
    NamedNode(value['entity'])
    for key in ('preferred_label', 'agent', 'reason'):
        if not isinstance(value[key], str) or not value[key].strip():
            raise ValueError(f'Entity label profile requires a nonempty {key}')
    aliases = value['aliases']
    if (
        not isinstance(aliases, list)
        or any(not isinstance(alias, str) or not alias.strip() for alias in aliases)
        or len(set(aliases)) != len(aliases)
    ):
        raise ValueError('Entity label aliases must be unique nonempty names')
    if not isinstance(value['sources'], list) or not value['sources']:
        raise ValueError('Entity label profiles require source provenance')


@dataclass(frozen=True)
class EntityLabels:
    """Searchable names by canonical ID and direct preferences by original profile ID."""

    aliases: dict[str, set[str]]
    preferred: dict[str, str]

    def display(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not self.preferred:
            return records
        displayed = []
        for record in records:
            changed = dict(record)
            for end in ('subject', 'object'):
                entity = record[end]
                preferred = self.preferred.get(entity['id'])
                if preferred is not None and not entity.get('literal'):
                    changed[end] = {
                        **entity,
                        'original_label': entity.get('original_label', entity['label']),
                        'label': preferred,
                    }
            displayed.append(changed)
        return displayed


def resolve_labels(
    root: str | Path,
    store: Store,
    labels: dict[str, set[str]],
    *,
    scope: AccessScope | None = None,
) -> EntityLabels:
    """Verify profiles once for the visible records, including entities without claims."""
    from knot.evidence.reader import EvidenceReader
    from knot.graph.assertions import identity_bindings

    path = managed_path(root, 'curation/entity-labels.json')
    if not path.exists():
        return EntityLabels(labels, {})
    data = json.loads(path.read_text(encoding='utf-8'))
    if (
        not isinstance(data, dict)
        or set(data) != {'schema_version', 'profiles'}
        or type(data['schema_version']) is not int
        or data['schema_version'] != 1
        or not isinstance(data['profiles'], list)
    ):
        raise ValueError('Invalid entity label catalogue')
    grants = dict(scope.revisions) if scope is not None and not scope.whole_dataset else None
    bindings = {source.value: target.value for source, target in identity_bindings(store).items()}
    profiles = {}
    reader = None
    for profile in data['profiles']:
        if not isinstance(profile, dict):
            raise ValueError('Invalid entity label profile')
        entity = profile.get('entity')
        if not isinstance(entity, str) or bindings.get(entity, entity) not in labels:
            # A display overlay cannot create an entity or expose an unseen identity.
            continue
        sources = profile.get('sources')
        if grants is not None and (
            not isinstance(sources, list)
            or not sources
            or any(
                not isinstance(source, dict)
                or not isinstance(source.get('revision'), str)
                or source['revision'] not in grants
                or grants[source['revision']] != source.get('sha256')
                for source in sources
            )
        ):
            # Denied source pins must be checked before any source read or validation.
            continue
        _profile(profile)
        if entity in profiles:
            raise ValueError('Duplicate entity label profile')
        # Profiles share a ledger and verified text only within this eligible view.
        # Each profile still has its own hashes, quotation and offsets to check.
        if reader is None:
            reader = EvidenceReader(root, store, verify_derivation=False)
        validate_sources(root, profile['sources'], reader=reader)
        profiles[entity] = profile
    if not profiles:
        return EntityLabels(labels, {})
    names = {entity: set(values) for entity, values in labels.items()}
    for entity, profile in profiles.items():
        # A confirmed source identity contributes searchable history, not a competing
        # preferred name for the canonical referent. Its own source grants still apply.
        names[bindings.get(entity, entity)].update(
            [profile['preferred_label'], *profile['aliases']]
        )
    return EntityLabels(
        names, {key: profile['preferred_label'] for key, profile in profiles.items()}
    )


def apply_entity_labels(
    root: str | Path,
    store: Store,
    records: list[dict[str, Any]],
    labels: dict[str, set[str]],
    *,
    scope: AccessScope | None = None,
) -> tuple[list[dict[str, Any]], dict[str, set[str]]]:
    """Copy display fields after access filtering; never infer or mutate identities."""
    resolved = resolve_labels(root, store, labels, scope=scope)
    return resolved.display(records), resolved.aliases

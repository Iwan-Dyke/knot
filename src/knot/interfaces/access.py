"""Explicit source-revision grants for local assistant access."""

from __future__ import annotations

import copy
import json
import re
from collections import defaultdict
from collections.abc import Set
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from pyoxigraph import Literal, NamedNode, Quad, Store

from knot.graph.rdf import DERIVED, LABEL, META, RDF_TYPE, VOCAB, one, term_value, values

if TYPE_CHECKING:
    from knot.graph.knowledge import Record
    from knot.retrieval_engine.context import Labels, Prepared


def _fields(*names: str) -> frozenset[str]:
    return frozenset(VOCAB + name for name in names)


# These allowlists govern which metadata may accompany an eligible record.
_ASSERTION_FIELDS = _fields(
    'authorClassification',
    'subjectLabel',
    'objectLabel',
    'reviewStatus',
    'origin',
    'lifecycle',
    'rationale',
    'recordKind',
) | {RDF_TYPE, DERIVED}
_EVIDENCE_FIELDS = _fields(
    'quote', 'revision', 'locatorKind', 'locator', 'characterOffset', 'startLine'
)
_REVISION_FIELDS = _fields(
    'snapshotPath',
    'sha256',
    'textPath',
    'transcriptionPath',
    'transcriptionSha256',
    'warning',
    'sourceWeek',
    'mediaType',
) | {RDF_TYPE}
_OCCURRENCE_FIELDS = _fields('archive', 'archive_sha256', 'member', 'member_index')
_MAPPING_FIELDS = _fields('sourceEntity', 'entity', 'reviewStatus', 'reviewer', 'time', 'rationale')


@dataclass(frozen=True)
class AccessScope:
    revisions: tuple[tuple[str, str], ...] = ()
    whole_dataset: bool = False

    def __post_init__(self) -> None:
        if type(self.whole_dataset) is not bool or (self.whole_dataset and self.revisions):
            raise ValueError('Choose revision pins or an explicit whole-dataset grant')
        if (
            not isinstance(self.revisions, tuple)
            or any(not isinstance(pair, tuple) or len(pair) != 2 for pair in self.revisions)
            or len(dict(self.revisions)) != len(self.revisions)
        ):
            raise ValueError('Revision pins must be unique immutable pairs')
        for revision, sha in self.revisions:
            NamedNode(revision)
            if not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{64}', sha):
                raise ValueError('Source pins require SHA-256 hashes')

    @classmethod
    def all(cls) -> Self:
        return cls(whole_dataset=True)

    @classmethod
    def from_file(cls, path: str | Path) -> Self:
        data = json.loads(Path(path).read_text())
        if (
            not isinstance(data, dict)
            or set(data) != {'revisions'}
            or not isinstance(data['revisions'], dict)
        ):
            raise ValueError('Scope file must contain only a revisions object')
        return cls(revisions=tuple(sorted(data['revisions'].items())))

    def _validate_grants(self, store: Store) -> dict[str, str]:
        allowed = dict(self.revisions)
        for revision, expected in allowed.items():
            if revision.startswith('urn:knot:note-revision:'):
                # Native pins are verified against their immutable manifest after
                # this ordinary-source projection, before any native text scan.
                registered = values(store, revision, VOCAB + 'sha256')
                if registered and (len(registered) != 1 or registered[0].value != expected):
                    raise ValueError('Source grant no longer matches the dataset')
                continue
            if one(store, revision, VOCAB + 'sha256').value != expected:
                raise ValueError('Source grant no longer matches the dataset')
        return allowed

    def apply(
        self,
        store: Store,
        original: Store,
        records: list[Record],
        labels: Labels,
        *,
        include_framework_stubs: bool = True,
    ) -> Prepared:
        if self.whole_dataset:
            return store, original, records, labels
        allowed = self._validate_grants(store)
        projected, historical = Store(), Store()

        def add(quad: Quad) -> None:
            projected.add(quad)
            historical.add(quad)

        def metadata(subject: str, predicates: Set[str]) -> None:
            for quad in store.quads_for_pattern(NamedNode(subject), None, None, META):
                if quad.predicate.value in predicates:
                    add(quad)

        def evidence_ids(aid: str) -> list[str]:
            return sorted(e.value for e in values(store, aid, DERIVED))

        def eligible(aid: str) -> bool:
            eids = evidence_ids(aid)
            return bool(eids) and all(
                one(store, eid, VOCAB + 'revision').value in allowed for eid in eids
            )

        visible: list[Record] = []
        scoped_labels: defaultdict[str, set[str]] = defaultdict(set)
        source_entities = set()
        for record in records:
            aid = record['id']
            if not eligible(aid):
                continue
            # Kind/review belong to this record; theme labels are never access grants.
            clean = {
                key: copy.deepcopy(record[key])
                for key in (
                    'id',
                    'subject',
                    'predicate',
                    'object',
                    'status',
                    'origin',
                    'rationale',
                    'framework',
                    'evidence',
                    'kind',
                    'classification',
                )
            }
            clean['classification'] = {'status': record['classification']['status']}
            visible.append(clean)
            metadata(aid, _ASSERTION_FIELDS)
            for eid in evidence_ids(aid):
                metadata(eid, _EVIDENCE_FIELDS)
            for quad in store.quads_for_pattern(None, None, None, NamedNode(aid)):
                projected.add(quad)
            for quad in original.quads_for_pattern(None, None, None, NamedNode(aid)):
                historical.add(quad)
                source_entities.add(quad.subject)
                if not isinstance(quad.object, Literal):
                    source_entities.add(quad.object)
            for end in ('subject', 'object'):
                entity = record[end]
                if not entity.get('literal'):
                    scoped_labels[entity['id']].add(entity['label'])
                    add(
                        Quad(
                            NamedNode(entity['id']),
                            NamedNode(LABEL),
                            Literal(entity['label']),
                            META,
                        )
                    )

        # Sources with no assertions remain searchable if explicitly granted. Only
        # permitted revision links participate in document/revision context grouping.
        for revision in allowed:
            metadata(revision, _REVISION_FIELDS)
            for quad in store.quads_for_pattern(
                None, NamedNode(VOCAB + 'revision'), NamedNode(revision), META
            ):
                if NamedNode(VOCAB + 'Document') in values(
                    store, term_value(quad.subject), RDF_TYPE
                ):
                    add(quad)
                    add(
                        Quad(quad.subject, NamedNode(RDF_TYPE), NamedNode(VOCAB + 'Document'), META)
                    )
                if any(values(store, term_value(quad.subject), key) for key in _OCCURRENCE_FIELDS):
                    add(quad)
                    metadata(term_value(quad.subject), _OCCURRENCE_FIELDS)

        # Keep the framework exclusion policy even for rejected definitions; these
        # metadata stubs do not restore their domain triples or review history.
        for quad in store.quads_for_pattern(
            None, NamedNode(VOCAB + 'recordKind'), NamedNode(VOCAB + 'FrameworkDefinition'), META
        ):
            if not include_framework_stubs:
                break
            aid = term_value(quad.subject)
            if eligible(aid):
                metadata(aid, {VOCAB + 'recordKind', DERIVED})
                for eid in evidence_ids(aid):
                    metadata(eid, {VOCAB + 'revision'})

        for source in source_entities:
            for quad in store.quads_for_pattern(
                None, NamedNode(VOCAB + 'sourceEntity'), source, META
            ):
                if (
                    one(store, term_value(quad.subject), VOCAB + 'reviewStatus').value
                    == VOCAB + 'Accepted'
                ):
                    metadata(term_value(quad.subject), _MAPPING_FIELDS)
        return projected, historical, visible, dict(scoped_labels)

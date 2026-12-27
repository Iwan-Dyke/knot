"""Select permitted revisions and recover complete, verified source sections."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pyoxigraph import NamedNode, Store

from knot.evidence.pins import Citation
from knot.evidence.reader import EvidenceReader
from knot.graph.knowledge import Record
from knot.graph.rdf import DERIVED, META, VOCAB, term_value, values
from knot.retrieval_engine.policy import Policy
from knot.retrieval_engine.ranking import _Question, tokens
from knot.retrieval_engine.response import Envelope, _citation_failure, _omit
from knot.retrieval_engine.source_selection import SourceUnit, select_revisions, source_unit
from knot.shared.storage import digest
from knot.shared.text import segment_text

if TYPE_CHECKING:
    from knot.retrieval_engine.search import Limits

type Locator = dict[str, Any]
type _Verified = tuple[str, Citation, str | None]
type SeedSpans = dict[str, list[tuple[int, int]]]
type Section = tuple[str, Locator, Citation, str | None]


def _sections(text: str, snapshot: str) -> Iterator[tuple[str, Locator]]:
    format_name = Path(snapshot).suffix.lower().lstrip('.')
    offset = 0
    headings: list[tuple[int, str]] = []
    for section in segment_text(text, format_name):
        first = section['text'].splitlines()[0] if section['text'] else ''
        heading = re.match(r'^(\*+|#{1,6})\s+', first)
        if heading:
            level = len(heading[1])
            headings = [(n, title) for n, title in headings if n < level]
            headings.append((level, section['title']))
        # These source notes explicitly separate observations from repeated
        # interview interpretation. Keep the entire observation body, including
        # all its caveats and attribution, rather than clipping at a size limit.
        boundary = re.search(r'^- (?:Why this matters:|Interview lens\b)', section['text'], re.M)
        cuts = [0]
        tail_qualification = boundary and re.search(
            r'\b(?:caveat|correlation|does not prove|not independent|not yet|still outstanding|unverified|not re-verified)\b',
            section['text'][boundary.start() :],
            re.I,
        )
        if (
            boundary
            and not tail_qualification
            and boundary.start() > 0
            and len(section['text']) > 1800
        ):
            cuts.append(boundary.start())
        cuts.append(len(section['text']))
        for index, (start, end) in enumerate(zip(cuts, cuts[1:])):
            yield (
                section['text'][start:end],
                {
                    'characterOffset': str(offset + start),
                    'startLine': str(section['start_line'] + section['text'][:start].count('\n')),
                    'endLine': str(
                        section['start_line']
                        + section['text'][:end].count('\n')
                        - (1 if section['text'][:end].endswith('\n') else 0)
                    ),
                    'heading_path': [title for _, title in headings],
                    'section_complete': len(cuts) == 2,
                    'document_complete': len(cuts) == 2 and len(section['text']) == len(text),
                    'evidence_role': 'interpretation' if index else 'source_record',
                },
            )
        offset += len(section['text'])


@dataclass(frozen=True)
class _TextSearch:
    store: Store
    records: list[Record]
    aliases: Collection[str]
    scorer: _Question
    evidence: EvidenceReader
    policy: Policy
    limits: Limits
    cap: int
    result: Envelope
    seed: str | None


def _text_revisions(search: _TextSearch) -> tuple[list[str], SourceUnit | None, bool]:
    store, records, aliases = search.store, search.records, search.aliases
    scorer, evidence, policy = search.scorer, search.evidence, search.policy
    limits, result, seed = search.limits, search.result, search.seed
    available = {
        term_value(q.subject)
        for q in store.quads_for_pattern(None, NamedNode(VOCAB + 'snapshotPath'), None, META)
    }
    framework: set[str] = set()
    personal: set[str] = set()
    # Historical native citations can exist in factual RDF. Their provenance
    # remains available to graph paths, but they are not default note text heads.
    available = {
        r
        for r in available
        if not r.startswith('urn:knot:note-revision:')
        or any(v.value == 'true' for v in values(store, r, VOCAB + 'nativeTextEligible'))
    }
    for quad in store.quads_for_pattern(
        None, NamedNode(VOCAB + 'recordKind'), NamedNode(VOCAB + 'FrameworkDefinition'), META
    ):
        for eid in values(store, term_value(quad.subject), DERIVED):
            framework.update(r.value for r in values(store, eid.value, VOCAB + 'revision'))
    for record in records:
        target = framework if record['framework'] else personal
        for eid in values(store, record['id'], DERIVED):
            target.update(r.value for r in values(store, eid.value, VOCAB + 'revision'))
    if not policy.include_frameworks:
        available -= framework - personal
    revisions = sorted(available)
    requested_unit = source_unit(seed)
    selected_revision = requested_unit[0] if requested_unit else seed
    direct_source = selected_revision in revisions
    if direct_source and selected_revision is not None:
        revisions = [selected_revision]
    direct_note = seed is not None and any(
        NamedNode(seed) in values(store, revision, VOCAB + 'nativeNote') for revision in revisions
    )
    if direct_note and seed is not None:
        revisions = [
            revision
            for revision in revisions
            if NamedNode(seed) in values(store, revision, VOCAB + 'nativeNote')
        ]
    if len(revisions) > limits.max_source_revisions:
        _omit(result, 'source_revisions', len(revisions) - limits.max_source_revisions)
    revisions = select_revisions(
        revisions, store, records, scorer, evidence, limits, result, aliases
    )
    return revisions, requested_unit, direct_source


def _verified_text(
    search: _TextSearch, revisions: list[str], alias_terms: list[set[str]], direct_source: bool
) -> tuple[list[_Verified], set[str], SeedSpans]:
    store, records, evidence = search.store, search.records, search.evidence
    limits, result, seed = search.limits, search.result, search.seed
    seed_evidence = [
        eid.value
        for record in records
        if not record['framework'] and seed in (record['subject']['id'], record['object']['id'])
        for eid in values(store, record['id'], DERIVED)
    ]
    verified: list[_Verified] = []
    matched_documents: set[str] = set()
    for revision in revisions[: limits.max_source_revisions]:
        result['usage']['source_revisions'] += 1
        try:
            text, citation = evidence.revision(revision)
        except (ValueError, UnicodeError) as error:
            _citation_failure(result, error)
            continue
        document_terms = tokens(text)
        matched = (
            'LabelTermsInRevision'
            if any(terms <= document_terms for terms in alias_terms)
            else None
        )
        native = citation.get('native_note')
        if native:
            if seed == native['id']:
                matched = 'DirectNote'
            elif seed in native['navigation_entities']:
                matched = 'NoteEntityAssociation'
        if seed is None:
            matched = 'QuestionOnly'
        elif direct_source:
            matched = 'SelectedSourceRevision'
        if matched:
            matched_documents.update(citation['documents'])
        verified.append((text, citation, matched))
    verified_ids = {citation['revision'] for _, citation, _ in verified}
    seed_spans: defaultdict[str, list[tuple[int, int]]] = defaultdict(list)
    valid_anchors = set()
    for eid in seed_evidence:
        if not verified_ids.intersection(r.value for r in values(store, eid, VOCAB + 'revision')):
            continue
        try:
            quote, citation = evidence.citation(eid)
        except (ValueError, UnicodeError) as error:
            _citation_failure(result, error)
            continue
        valid_anchors.add(citation['revision'])
        text, _ = evidence.revision(citation['revision'])
        offset = citation['locator'].get('characterOffset')
        if offset is None and text.count(quote) == 1:
            offset = text.index(quote)
        if offset is not None:
            seed_spans[citation['revision']].append((int(offset), int(offset) + len(quote)))
    verified = [
        (
            text,
            citation,
            matched
            or ('EntityAssertionInRevision' if citation['revision'] in valid_anchors else None),
        )
        for text, citation, matched in verified
    ]
    matched_documents.update(
        document
        for _, citation, matched in verified
        if matched
        for document in citation['documents']
    )
    return verified, matched_documents, seed_spans


def _text_sections(
    search: _TextSearch,
    verified: list[_Verified],
    matched_documents: set[str],
    requested_unit: SourceUnit | None,
) -> list[Section]:
    scorer, limits, result = search.scorer, search.limits, search.result
    sections = []
    section_limit = False
    for text, citation, matched in verified:
        if not matched and not matched_documents.intersection(citation['documents']):
            continue
        native = citation.get('native_note')
        snapshot = (
            ('note.md' if native['format'] == 'markdown' else 'note.org')
            if native
            # The original scan's extension does not describe its verified transcription.
            else citation['text_path']
            if citation['verification'] == 'StoredTranscription'
            else citation['snapshot']
        )
        units: Iterable[tuple[str, Locator]] = _sections(text, snapshot)
        if not scorer.terms and matched in ('DirectNote', 'NoteEntityAssociation'):
            units = [
                (
                    text,
                    {
                        'characterOffset': '0',
                        'startLine': '1',
                        'endLine': str(len(text.splitlines())),
                        'heading_path': [],
                        'section_complete': True,
                        'document_complete': True,
                        'evidence_role': 'source_record',
                    },
                )
            ]
        for quote, locator in units:
            if (
                requested_unit
                and (int(locator['characterOffset']), len(quote), digest(quote.encode()))
                != requested_unit[1:]
            ):
                continue
            if result['usage']['source_sections'] >= limits.max_source_sections:
                _omit(result, 'source_sections')
                section_limit = True
                break
            result['usage']['source_sections'] += 1
            sections.append((quote, locator, citation, matched))
        if section_limit:
            break
    return sections

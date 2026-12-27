"""Validate exact Unicode locators and derive leaf accounts from permitted inputs only."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, NotRequired, TypedDict

from pyoxigraph import NamedNode

NATIVE_REVISION = 'urn:knot:note-revision:'


class Citation(TypedDict):
    """Common verified fields with optional native and archive-specific details."""

    revision: str
    sha256: str
    snapshot: str
    text_path: str
    text_sha256: str
    verification: str
    documents: list[str]
    occurrences: list[dict[str, str]]
    warnings: list[str]
    overlap_group: list[str]
    independence: str
    citation_status: str
    locator: NotRequired[dict[str, str]]
    native_note: NotRequired[dict[str, Any]]
    manifest_path: NotRequired[str]
    manifest_sha256: NotRequired[str]
    representation: NotRequired[str]
    source_accounts: NotRequired[list[str]]


class SourcePin(TypedDict):
    """A Unicode offset and one-based line within a verified revision."""

    revision: str
    sha256: str
    text_sha256: str
    quote: str
    character_offset: int
    start_line: int


PIN_FIELDS = {'revision', 'sha256', 'text_sha256', 'quote', 'character_offset', 'start_line'}
MAX_DERIVATION_DEPTH = 32


def validate_pins(sources: object) -> None:
    if not isinstance(sources, list) or not sources:
        raise ValueError('Provenance requires a nonempty list of source pins')
    for pin in sources:
        if not isinstance(pin, dict) or set(pin) != PIN_FIELDS:
            raise ValueError('Invalid provenance source fields')
        if not isinstance(pin['revision'], str):
            raise ValueError('Provenance requires a source revision IRI')
        NamedNode(pin['revision'])
        for field in ('sha256', 'text_sha256'):
            if not isinstance(pin[field], str) or not re.fullmatch('[0-9a-f]{64}', pin[field]):
                raise ValueError('Provenance requires snapshot and evidence-text SHA-256 hashes')
        if not isinstance(pin['quote'], str) or not pin['quote']:
            raise ValueError('Provenance requires an exact nonempty quotation')
        for field, minimum in (('character_offset', 0), ('start_line', 1)):
            if type(pin[field]) is not int or pin[field] < minimum:
                raise ValueError('Provenance requires Unicode offsets and one-based lines')


def validate_derivation(value: object) -> None:
    """Validate metadata shape without reading sources or changing free-form writing."""
    if value is None:
        return
    if not isinstance(value, dict) or set(value) != {'method', 'qualification', 'sources'}:
        raise ValueError('Invalid derivation metadata')
    if value['method'] not in ('faithful_restatement', 'synthesis'):
        raise ValueError('Unknown derivation method')
    if not isinstance(value['qualification'], str) or not value['qualification'].strip():
        raise ValueError('Derivation requires an explicit qualification')
    validate_pins(value['sources'])


class PinVerifier:
    """One traversal, including shared ancestry and the original reader's budget."""

    def __init__(self, read: Callable[[str], tuple[str, Citation]]) -> None:
        self._read = read
        self.accounts: dict[str, set[str]] = {}
        self.depths: dict[str, int] = {}

    def accounts_for(self, sources: list[SourcePin]) -> list[str]:
        validate_pins(sources)
        accounts: set[str] = set()
        for pin in sources:
            accounts.update(self.verify(pin, set()))
        return sorted(accounts)

    def verify(self, pin: SourcePin, visiting: set[str]) -> set[str]:
        revision = pin['revision']
        if revision in visiting:
            raise ValueError('Cyclic derivation provenance')
        if len(visiting) >= MAX_DERIVATION_DEPTH:
            raise ValueError('Derivation provenance exceeds the maximum depth of 32')
        text, source = self._read(revision)
        if pin['sha256'] != source['sha256'] or pin['text_sha256'] != source['text_sha256']:
            raise ValueError('Provenance source hash mismatch')
        offset, quote = pin['character_offset'], pin['quote']
        if text[offset : offset + len(quote)] != quote:
            raise ValueError('Provenance quotation does not match its exact source offset')
        if text[:offset].count('\n') + 1 != pin['start_line']:
            raise ValueError('Provenance quotation line does not match its source')
        if revision not in self.accounts:
            derivation = source.get('native_note', {}).get('derivation')
            validate_derivation(derivation)
            if derivation is not None:
                accounts: set[str] = set()
                depth = 1
                for parent in derivation['sources']:
                    accounts.update(self.verify(parent, visiting | {revision}))
                    depth = max(depth, 1 + self.depths[parent['revision']])
            else:
                accounts = {source['sha256']}
                depth = 1
            self.accounts[revision] = accounts
            self.depths[revision] = depth
        # Cached ancestors must pay their complete subtree depth too. Otherwise
        # validating leaves first could admit arbitrarily deep provenance chains.
        if len(visiting) + self.depths[revision] > MAX_DERIVATION_DEPTH:
            raise ValueError('Derivation provenance exceeds the maximum depth of 32')
        return self.accounts[revision]

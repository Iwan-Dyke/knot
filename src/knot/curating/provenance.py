"""Exact, revision-pinned inputs for curated notes and entity presentation."""

from __future__ import annotations

from pathlib import Path

from pyoxigraph import Store

from knot.evidence.pins import MAX_DERIVATION_DEPTH as MAX_DERIVATION_DEPTH
from knot.evidence.pins import NATIVE_REVISION, Citation, PinVerifier, SourcePin
from knot.evidence.pins import PIN_FIELDS as PIN_FIELDS
from knot.evidence.pins import validate_derivation as validate_derivation
from knot.evidence.pins import validate_pins as _validate_pins
from knot.evidence.reader import EvidenceReader
from knot.graph.assertions import GraphInputs


class _Sources(PinVerifier):
    def __init__(
        self, root: str | Path, store: Store | None, reader: EvidenceReader | None = None
    ) -> None:
        self.root = Path(root).resolve()
        self.owner = store is None and reader is None
        if reader is not None:
            if store is not None and store is not reader.store:
                raise ValueError('Provenance reader must use the supplied eligible store')
            store = reader.store
        elif store is None:
            store = GraphInputs.resolve(self.root / 'graph').load(history=True)
        self.store = store
        # This validator owns transitive checks; the evidence reader must not call
        # back into it for every native revision and lose cycle detection.
        self.evidence = reader or EvidenceReader(self.root, self.store, verify_derivation=False)
        super().__init__(self.read)

    def read(self, revision: str) -> tuple[str, Citation]:
        if self.owner and revision.startswith(NATIVE_REVISION):
            from knot.graph.note_sources import add_note_sources

            add_note_sources(self.root, self.store, self.store, {}, note_revision=revision)
        return self.evidence.read_input(revision)


def owner_sources(root: str | Path) -> _Sources:
    """Resolve authoring inputs against owner history. Scoped reads supply their own store."""
    return _Sources(root, None)


def validate_sources(
    root: str | Path,
    sources: list[SourcePin],
    *,
    store: Store | None = None,
    reader: EvidenceReader | None = None,
) -> list[str]:
    """Verify exact sources, including nested derivations, without writing files.

    Omit store for owner-local authoring. A supplied store must already contain
    every permitted source, including native adapter metadata; it is never widened.
    Retrieval supplies its reader to share its source budget and verified cache.
    Returns leaf snapshot hashes as overlap groups, not identity or corroboration.
    """
    _validate_pins(sources)
    return _Sources(root, store, reader).accounts_for(sources)


def source_pin(
    root: str | Path,
    revision: str,
    quote: str,
    character_offset: int,
    *,
    store: Store | None = None,
) -> SourcePin:
    """Construct a pin from verified original text, never from a rewritten paraphrase."""
    # Validate caller input before paths or metadata are inspected.
    pin: SourcePin = {
        'revision': revision,
        'sha256': '0' * 64,
        'text_sha256': '0' * 64,
        'quote': quote,
        'character_offset': character_offset,
        'start_line': 1,
    }
    _validate_pins([pin])
    reader = _Sources(root, store)
    text, source = reader.read(revision)
    pin['sha256'] = source['sha256']
    pin['text_sha256'] = source['text_sha256']
    pin['start_line'] = text[:character_offset].count('\n') + 1
    reader.verify(pin, set())
    return pin

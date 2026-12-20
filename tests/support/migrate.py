"""Synthetic migrate data shared by related tests."""

from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZipFile

from knot.ingestion.inventory import build_inventory
from knot.shared.storage import digest


class Migration:
    def __init__(self, root: Path) -> None:
        self.root = root
        (self.root / 'sources').mkdir()
        self.text = (
            '#+title: Example\n\n* Decision\n:PROPERTIES:\n:ID: example\n:END:\nI selected Atlas.\n'
        )
        with ZipFile(self.root / 'sources/test.zip', 'w') as archive:
            archive.writestr('test/note.org', self.text)
        build_inventory(self.root)
        self.claim = {
            'source_sha256': digest(self.text.encode()),
            'quote': 'I selected Atlas.',
            'subject': 'Example author',
            'predicate': 'selected',
            'object': 'Atlas',
            'origin': 'explicit',
            'rationale': 'Explicit selection in source.',
        }
        self.claim_path = self.root / 'migration/curated-test.json'
        self.claim_path.write_text(json.dumps([self.claim]))

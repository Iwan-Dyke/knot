"""Atomic publication of a single authoritative JSON file."""

from __future__ import annotations

from pathlib import Path

import pytest

from knot.shared.storage import atomic_json


class TestAtomicPublication:
    def test_failed_replacement_leaves_only_the_original(self, tmp_path, monkeypatch):
        destination = tmp_path / 'state.json'
        original = b'{"version": 1}\n'
        destination.write_bytes(original)

        def interrupted(temporary: Path, target: Path) -> None:
            assert temporary.parent == target.parent == tmp_path
            assert temporary != target == destination
            assert temporary.read_text() == '{\n  "title": "Ω"\n}\n'
            raise OSError('Publication interrupted')

        monkeypatch.setattr(Path, 'replace', interrupted)
        with pytest.raises(OSError, match='Publication interrupted'):
            atomic_json(destination, {'title': 'Ω'})

        assert destination.read_bytes() == original
        assert list(tmp_path.iterdir()) == [destination]

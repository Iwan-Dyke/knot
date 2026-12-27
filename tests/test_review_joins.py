"""Reconciliation only orders immutable original events on independent targets."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from retrieval_fixture import CLAIM, MISSING, ROUTE, make_fixture

from knot.graph.query import load_store
from knot.reviewing.state import inspect_assertion, join_receipt, read_events
from knot.reviewing.writer import decide

pytestmark = pytest.mark.integration


def decision(root: Path, target: str, reviewer: str, **options: str) -> str:
    return decide(
        root, target, 'accept', reviewer=reviewer, reason='Checked the source', **options
    )['id']


def branches(folder: Path, *, conflict: bool = False) -> tuple[Path, list[str], list[str]]:
    left, right = folder / 'left', folder / 'right'
    make_fixture(left)
    shutil.copytree(left, right)
    first = decision(left, ROUTE, 'Local reviewer')
    second = decision(right, ROUTE if conflict else CLAIM, 'Other reviewer')
    shutil.copytree(right / 'reviews/events', left / 'reviews/events', dirs_exist_ok=True)
    return left, [first], [second]


class TestReviewJoins:
    def test_unexplained_fork_stops_before_replay(self, tmp_path):
        root, _, _ = branches(tmp_path)
        with pytest.raises(ValueError, match='review history'):
            read_events(root)

    def test_join_keeps_original_bytes_and_stales_both_writers(self, tmp_path):
        root, left, right = branches(tmp_path)
        files = {p: p.read_bytes() for p in (root / 'reviews/events').glob('*.trig')}
        path, raw = join_receipt(root, left, right)
        assert (path, raw) == join_receipt(root, right, left)
        path.parent.mkdir()
        path.write_bytes(raw)
        assert all(p.read_bytes() == data for p, data in files.items())
        chain = read_events(root)
        assert {e['previous'] for e in chain} == {'urn:knot:review:start'}
        assert {e['reviewer'] for e in chain} == {'Local reviewer', 'Other reviewer'}
        for old in (*left, *right):
            with pytest.raises(ValueError, match='Review state changed'):
                decision(root, MISSING, 'Test owner', expected=old)
        state = inspect_assertion(load_store(root / 'graph'), MISSING)['latest_event']
        receipt = decision(root, MISSING, 'Test owner', expected=state)
        assert read_events(root)[-1]['id'] == receipt
        assert inspect_assertion(load_store(root / 'graph'), MISSING)['latest_event'] != state
        original = next(iter(files))
        original.write_bytes(files[original] + b'\n')
        with pytest.raises(ValueError, match='join'):
            read_events(root)

    def test_even_matching_actions_on_the_same_target_require_review(self, tmp_path):
        root, left, right = branches(tmp_path, conflict=True)
        with pytest.raises(ValueError, match='same assertion'):
            join_receipt(root, left, right)

    def test_join_cannot_skip_or_invent_an_event(self, tmp_path):
        root, left, right = branches(tmp_path)
        with pytest.raises(ValueError, match='join'):
            join_receipt(root, left, right + ['urn:example:invented'])
        path, raw = join_receipt(root, left, right)
        path.parent.mkdir()
        path.write_bytes(raw + b' ')
        with pytest.raises(ValueError, match='join'):
            read_events(root)

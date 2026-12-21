from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from knot.writing.graph_priorities import PATH, PriorityConflict, graph_priorities, save_priority


class TestGraphPriorities:
    def test_reading_without_settings_never_writes(self, tmp_path):
        assert graph_priorities(tmp_path, (), ()) == {'automatic': False, 'records': {}}
        assert not list(tmp_path.iterdir())

    @pytest.mark.parametrize(
        'invalid',
        [
            b'\xff',
            b'{',
            b'[]',
            b'{"automatic":true, "records":{}}',
            b'{"schema_version":true,"automatic":true,"records":{}}',
            b'{"schema_version":2,"automatic":false,"records":{}}',
            b'{"schema_version":1,"automatic":1,"records":{}}',
            b'{"schema_version":1,"automatic":true,"records":[]}',
            b'{"schema_version":1,"automatic":true,"records":{"":"normal"}}',
            b'{"schema_version":1,"automatic":true,"records":{"n":"default"}}',
            b'{"schema_version":1,"automatic":false,"records":{"n":"normal","n":"landmark"}}',
            b'{"schema_version":1,"automatic":false,"records":{},"other":0}',
        ],
    )
    def test_rejects_ambiguous_settings_without_overwriting_them(self, tmp_path, invalid):
        file = tmp_path / PATH
        file.parent.mkdir()
        file.write_bytes(invalid)
        with pytest.raises(ValueError, match='graph-priorities.json'):
            save_priority(tmp_path, record=None, value=True, expected=False)
        assert file.read_bytes() == invalid

    @pytest.mark.parametrize('directory', ['organisation', '.local-runtime'])
    def test_writes_cannot_follow_redirects(self, tmp_path, directory):
        target = tmp_path / 'other'
        target.mkdir()
        (tmp_path / directory).symlink_to(target)
        with pytest.raises(ValueError, match='Unsafe dataset path'):
            save_priority(tmp_path, record=None, value=True, expected=False)
        assert not list(target.iterdir())

    def test_retries_conflicts_and_reset_affect_one_choice(self, tmp_path):
        save_priority(tmp_path, record='a', value='landmark', expected='default')
        save_priority(tmp_path, record=None, value=True, expected=False)
        save_priority(tmp_path, record='b', value='normal', expected='default')
        before = (tmp_path / PATH).read_bytes()
        save_priority(tmp_path, record='a', value='landmark', expected='default')
        with pytest.raises(PriorityConflict, match='changed'):
            save_priority(tmp_path, record='a', value='important', expected='default')
        assert (tmp_path / PATH).read_bytes() == before
        assert graph_priorities(tmp_path, ['a'], []) == {
            'automatic': True,
            'records': {'a': 'landmark'},
        }
        save_priority(tmp_path, record='a', value='default', expected='landmark')
        assert json.loads((tmp_path / PATH).read_text()) == {
            'schema_version': 1,
            'automatic': True,
            'records': {'b': 'normal'},
        }

    def test_independent_owner_sessions_keep_each_others_choices(self, tmp_path):
        records = {f'urn:example:note:{i}': 'important' for i in range(12)}

        def save(root: Path, record: str) -> None:
            save_priority(root, record=record, value=records[record], expected='default')

        with ThreadPoolExecutor(max_workers=4) as writers:
            futures = [writers.submit(save, tmp_path, key) for key in records]
            for future in futures:
                future.result()
        assert graph_priorities(tmp_path, records, ())['records'] == records

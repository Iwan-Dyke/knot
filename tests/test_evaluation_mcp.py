"""Exercise evaluation through the actual MCP SDK and transport envelopes."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from support import evaluation as fixture

from knot.evaluation import evaluate
from knot.evaluation.revalidation import validate_receipt
from knot.evaluation.snapshot import canonical_hash
from knot.graph.query import load_store
from knot.graph.rdf import VOCAB, one
from knot.interfaces.access import AccessScope

HAS_MCP = importlib.util.find_spec('mcp') is not None
if HAS_MCP:
    from mcp import Client, StdioServerParameters

    from knot.interfaces.mcp_server import create_server, result_size


@pytest.mark.usefixtures('mcp_runtime')
@pytest.mark.skipif(not HAS_MCP, reason='Install the mcp extra for protocol tests')
@pytest.mark.integration
class TestEvaluationMCP:
    @pytest.fixture(autouse=True)
    def prepare(self, coverage_data):
        self.fixture = coverage_data
        self.root, self.request = self.fixture.root, self.fixture.request.to_dict()
        store = load_store(self.root / 'graph', history=True, include_notes=False)
        self.scope = AccessScope(
            revisions=tuple(
                (r, one(store, r, VOCAB + 'sha256').value)
                for r in (fixture.REVISION, fixture.SUPPORT + ':revision')
            )
        )

    def question(self):
        return (
            f'Does project "{fixture.PROJECT}" have reviewed support for criterion '
            f'"{fixture.CRITERIA[0]}" in framework "{fixture.FRAMEWORK}" '
            f'at revision "{fixture.REVISION}"?'
        )

    @pytest.mark.asyncio
    async def test_receipt_mode_recomputes_both_envelopes_and_budget_abstains(self):
        async with Client(
            create_server(self.root, self.scope, max_chars=24000), cache=None
        ) as client:
            for args in ({'request': self.request}, {'question': self.question()}):
                response = await client.call_tool('knot_evaluate', args)
                assert not response.is_error
                saved = json.loads(response.content[0].text)
                response = await client.call_tool('knot_evaluate', {'receipt': saved})
                assert not response.is_error
                result = json.loads(response.content[0].text)
                assert result['status'] == 'unchanged'
                assert result['outcomes_unchanged']
                assert result['current'] == saved
                repeated = await client.call_tool('knot_evaluate', {'receipt': saved})
                assert repeated.content == response.content
                bounded = await client.call_tool(
                    'knot_evaluate', {'receipt': saved, 'max_chars': 3000}
                )
                assert not bounded.is_error
                assert result_size(bounded) <= 3000
                report = json.loads(bounded.content[0].text)
                assert report['status'] == 'not_comparable'
                assert report['outcomes_unchanged'] is None
                assert report['reasons'] == ['output_budget']
                current = report['current'].get('evaluation', report['current'])
                assert all(row['outcome'] == 'unknown' for row in current['criteria'])
                assert not current['assertions']
                # An output-budget receipt can be recomputed but cannot certify freshness.
                response = await client.call_tool('knot_evaluate', {'receipt': report['current']})
                assert not response.is_error
                result = json.loads(response.content[0].text)
                assert result['status'] == 'not_comparable'
                assert result['reasons'] == ['saved_abstention']

    @pytest.mark.asyncio
    async def test_receipt_mode_does_not_restore_saved_access(self):
        saved = evaluate(self.root, self.fixture.request)
        async with Client(
            create_server(self.root, AccessScope(), max_chars=24000), cache=None
        ) as client:
            response = await client.call_tool('knot_evaluate', {'receipt': saved})
            assert not response.is_error
            result = json.loads(response.content[0].text)
            assert result['status'] == 'changed'
            assert not result['current']['assertions']
            assert all(row['outcome'] == 'unknown' for row in result['current']['criteria'])
            assert 'limited scope' not in response.content[0].text
            assert 'claims.trig' not in response.content[0].text

    @pytest.mark.asyncio
    async def test_receipt_mode_rejects_tampering_mixed_modes_and_execution_limit_bypass(self):
        saved = evaluate(self.root, self.fixture.request)
        async with Client(create_server(self.root, self.scope), cache=None) as client:
            for args in (
                {'receipt': saved, 'request': self.request},
                {'receipt': saved, 'question': self.question()},
                {'receipt': {**saved, 'receipt_sha256': 'private-invalid-hash'}},
            ):
                response = await client.call_tool('knot_evaluate', args)
                assert response.is_error
                assert 'private-invalid-hash' not in str(response.content)
            saved['request']['max_sources'] = 101
            saved['manifest']['request']['max_sources'] = 101
            saved['receipt_sha256'] = canonical_hash(
                {k: v for k, v in saved.items() if k != 'receipt_sha256'}
            )
            assert validate_receipt(saved).max_sources == 101
            with patch('knot.interfaces.mcp_evaluation.revalidate') as run:
                response = await client.call_tool('knot_evaluate', {'receipt': saved})
                assert response.is_error
                run.assert_not_called()

    @pytest.mark.asyncio
    async def test_question_mode_executes_and_renders_only_the_returned_receipt(self):
        async with Client(
            create_server(self.root, self.scope, max_chars=24000), cache=None
        ) as client:
            for budget in (2048, 24000):
                response = await client.call_tool(
                    'knot_evaluate', {'question': self.question(), 'max_chars': budget}
                )
                assert not response.is_error
                assert result_size(response) <= budget
                result = json.loads(response.content[0].text)
                receipt = result['evaluation']
                assert result['request'] == receipt['request']
                assert result['question'] == self.question()
                if budget == 2048:
                    assert receipt['criteria'][0]['outcome'] == 'unknown'
                    assert 'unknown' in result['answer']
                    assert 'mapping was found' not in result['answer']
                    assert not receipt['assertions']
                else:
                    assert receipt['criteria'][0]['outcome'] == 'support_found'
                    assert 'attributed assessment' in result['answer']
                    assert 'limited scope' in json.dumps(receipt['assertions'])

    @pytest.mark.asyncio
    async def test_question_mode_rejects_mixed_inputs_and_does_not_evaluate_unsupported_text(self):
        async with Client(create_server(self.root, self.scope), cache=None) as client:
            for args in ({}, {'request': self.request, 'question': self.question()}):
                response = await client.call_tool('knot_evaluate', args)
                assert response.is_error
            response = await client.call_tool(
                'knot_evaluate', {'question': self.question() + ' Prove expertise.'}
            )
            assert not response.is_error
            result = json.loads(response.content[0].text)
            assert result['status'] == 'unsupported_question'
            assert 'evaluation' not in result

    @pytest.mark.asyncio
    async def test_question_mode_empty_scope_and_integrity_failure_are_safe(self):
        async with Client(create_server(self.root, AccessScope()), cache=None) as client:
            response = await client.call_tool('knot_evaluate', {'question': self.question()})
            assert not response.is_error
            result = json.loads(response.content[0].text)
            assert 'unknown' in result['answer']
            assert not result['evaluation']['assertions']
        async with Client(create_server(self.root, self.scope), cache=None) as client:
            with patch(
                'knot.interfaces.mcp_evaluation.answer_question',
                side_effect=ValueError('secret path'),
            ):
                response = await client.call_tool('knot_evaluate', {'question': self.question()})
                assert response.is_error
                assert 'secret path' not in str(response.content)

    @pytest.mark.asyncio
    async def test_readonly_registration_schema_and_scoped_result(self):
        server = create_server(self.root, self.scope, max_chars=24000)
        before = {
            p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()
        }
        async with Client(server, cache=None, read_timeout_seconds=15) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert tools['knot_evaluate'].annotations.read_only_hint
            assert 'knot_candidate_publish' not in tools
            assert 'knot_evaluate' in client.instructions
            response = await client.call_tool('knot_evaluate', {'request': self.request})
            assert not response.is_error
            payload = json.loads(response.content[0].text)
            assert [r['outcome'] for r in payload['criteria']] == ['support_found', 'unknown']
            assert 'limited scope' in json.dumps(payload['assertions'][fixture.SUPPORT])
            assert result_size(response) <= 24000
            second = await client.call_tool('knot_evaluate', {'request': self.request})
            assert response.content == second.content
        after = {
            p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()
        }
        assert before == after

    @pytest.mark.asyncio
    async def test_empty_grant_returns_unknown_without_source_metadata(self):
        async with Client(
            create_server(self.root, AccessScope()), cache=None, read_timeout_seconds=15
        ) as client:
            response = await client.call_tool('knot_evaluate', {'request': self.request})
            assert not response.is_error
            payload = json.loads(response.content[0].text)
            assert payload['assertions'] == {}
            assert all(r['outcome'] == 'unknown' for r in payload['criteria'])
            assert 'claims.trig' not in response.content[0].text
            assert 'Synthetic reviewer' not in response.content[0].text

    @pytest.mark.asyncio
    async def test_temporal_abstention_does_not_claim_an_unchecked_definition_is_missing(self):
        async with Client(
            create_server(self.root, AccessScope.all()), cache=None, read_timeout_seconds=15
        ) as client:
            response = await client.call_tool(
                'knot_evaluate', {'request': {**self.request, 'as_of': '2025-01-01'}}
            )
            assert not response.is_error
            payload = json.loads(response.content[0].text)
            assert not payload['complete']
            for row in payload['criteria']:
                assert row['outcome'] == 'unknown'
                assert row['reasons'] == ['unsupported_temporal_scope']

    @pytest.mark.asyncio
    async def test_output_budget_abstains_without_truncating_witnesses(self, subtests):
        async with Client(
            create_server(self.root, self.scope, max_chars=24000),
            cache=None,
            read_timeout_seconds=15,
        ) as client:
            for budget in (2048, 4000, 8000, 24000):
                with subtests.test(budget=budget):
                    response = await client.call_tool(
                        'knot_evaluate', {'request': self.request, 'max_chars': budget}
                    )
                    assert not response.is_error
                    assert result_size(response) <= budget
                    payload = json.loads(response.content[0].text)
                    if 'output_budget' in payload['reasons']:
                        assert not payload['complete']
                        assert payload['assertions'] == {}
                        assert all(row['outcome'] == 'unknown' for row in payload['criteria'])
                    else:
                        assert (
                            'limited scope'
                            in payload['assertions'][fixture.SUPPORT]['sources'][0]['quote']
                        )
                    if budget == 2048:
                        assert 'output_budget' in payload['reasons']

    @pytest.mark.asyncio
    async def test_invalid_requests_and_budget_cannot_widen_scope(self):
        async with Client(
            create_server(self.root, self.scope, max_chars=24000),
            cache=None,
            read_timeout_seconds=15,
        ) as client:
            for changes in (
                {'scope': {'whole_dataset': True}},
                {'question': 'Assess everything'},
                {'version': '2'},
                {'max_sources': True},
                {'max_sources': 101},
                {'criteria': []},
                {'criteria': [fixture.CRITERIA[0]] * 2},
                {'criteria': ['urn:example:' + str(i) for i in range(21)]},
            ):
                response = await client.call_tool(
                    'knot_evaluate', {'request': {**self.request, **changes}}
                )
                assert response.is_error, changes
            response = await client.call_tool(
                'knot_evaluate', {'request': self.request, 'max_chars': 24001}
            )
            assert response.is_error

    @pytest.mark.asyncio
    async def test_integrity_failures_are_generic(self):
        server = create_server(self.root, self.scope, max_chars=24000)
        async with Client(server, cache=None, read_timeout_seconds=15) as client:
            with patch(
                'knot.interfaces.mcp_evaluation.evaluate',
                side_effect=ValueError('private-path / secret revision'),
            ):
                response = await client.call_tool('knot_evaluate', {'request': self.request})
            assert response.is_error
            text = str(response.content)
            assert 'private-path' not in text
            assert 'secret revision' not in text

    @pytest.mark.asyncio
    async def test_whole_dataset_mode_preserves_rule_semantics(self):
        async with Client(
            create_server(self.root, AccessScope.all(), max_chars=24000),
            cache=None,
            read_timeout_seconds=15,
        ) as client:
            response = await client.call_tool('knot_evaluate', {'request': self.request})
            assert not response.is_error
            payload = json.loads(response.content[0].text)
            assert payload['complete']
            assert [r['outcome'] for r in payload['criteria']] == [
                'support_found',
                'no_qualifying_support',
            ]

    @pytest.mark.asyncio
    async def test_twenty_criteria_at_exact_execution_limits(self):
        f = self.fixture
        criteria = list(fixture.CRITERIA)
        added = []
        for index in range(2, 20):
            criterion = 'urn:example:criterion:boundary:' + str(index)
            aid = 'urn:example:definition:boundary:' + str(index)
            criteria.append(criterion)
            added.append(aid)
            f.claim(
                aid,
                criterion,
                fixture.DEFINITION,
                'Explain tradeoffs.',
                'Explain tradeoffs.',
                revision=fixture.REVISION,
                literal=True,
            )
            f.data.add(aid, VOCAB + 'recordKind', VOCAB + 'FrameworkDefinition')
            f.data.add(aid, VOCAB + 'framework', fixture.FRAMEWORK)
        f.save()
        for aid in added:
            f.accept(aid)
        request = {**self.request, 'criteria': criteria, 'max_assertions': 21, 'max_sources': 2}
        async with Client(
            create_server(self.root, AccessScope.all(), max_chars=131072),
            cache=None,
            read_timeout_seconds=15,
        ) as client:
            response = await client.call_tool('knot_evaluate', {'request': request})
            assert not response.is_error
            result = json.loads(response.content[0].text)
            assert result['complete']
            assert len(result['criteria']) == 20
            assert result['criteria'][0]['outcome'] == 'support_found'
            assert all(r['outcome'] == 'no_qualifying_support' for r in result['criteria'][1:])
            assert result_size(response) <= 131072
            limited = await client.call_tool(
                'knot_evaluate', {'request': {**request, 'max_assertions': 20}}
            )
            assert not limited.is_error
            for row in json.loads(limited.content[0].text)['criteria']:
                assert row['outcome'] == 'unknown'
                assert row['reasons'] == ['assertion_budget']

    @pytest.mark.asyncio
    async def test_evaluation_over_stdio_uses_operator_grants(self):
        grant = self.root / 'scope.json'
        grant.write_text(json.dumps({'revisions': dict(self.scope.revisions)}))
        project = Path.cwd()
        target = StdioServerParameters(
            command=str(project / '.venv/bin/python'),
            args=[
                '-m',
                'knot.interfaces.mcp_server',
                '--data-root',
                str(self.root),
                '--scope',
                str(grant),
                '--max-chars',
                '24000',
            ],
            env={**os.environ, 'PYTHONPATH': str(project / 'src')},
        )
        async with Client(target, cache=None, read_timeout_seconds=15) as client:
            result = await client.call_tool('knot_evaluate', {'request': self.request})
            assert not result.is_error
            payload = json.loads(result.content[0].text)
            assert [r['outcome'] for r in payload['criteria']] == ['support_found', 'unknown']
            assert payload['manifest']['access'] == 'granted-source-view'

    @pytest.mark.asyncio
    async def test_oversized_request_cannot_return_partial_conclusions(self):
        request = {
            **self.request,
            'criteria': ['urn:example:' + 'x' * 500 + str(i) for i in range(20)],
        }
        async with Client(create_server(self.root, self.scope), cache=None) as client:
            result = await client.call_tool(
                'knot_evaluate', {'request': request, 'max_chars': 2048}
            )
            assert result.is_error
            assert 'fewer criteria' in result.content[0].text
            assert result_size(result) <= 2048

    @pytest.mark.asyncio
    async def test_real_source_and_review_corruption_are_generic_errors(self):
        from knot.shared.storage import digest

        server = create_server(self.root, self.scope)
        path = self.root / ('sources/' + digest(fixture.SUPPORT.encode()) + '.txt')
        path.write_text('Tampered source')
        async with Client(server, cache=None) as client:
            result = await client.call_tool('knot_evaluate', {'request': self.request})
            assert result.is_error
            assert path.name not in result.content[0].text
            assert fixture.SUPPORT not in result.content[0].text
            self.fixture.data.add(
                fixture.SUPPORT, VOCAB + 'extraMetadata', 'Tampered', literal=True
            )
            self.fixture.save()
            review_error = await client.call_tool('knot_evaluate', {'request': self.request})
            assert review_error.is_error
            assert result.content == review_error.content

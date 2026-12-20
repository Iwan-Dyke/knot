"""The transport cannot approve prose or retain conclusions after withholding evidence."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from knot.interfaces.access import AccessScope

HAS_MCP = importlib.util.find_spec('mcp') is not None
if HAS_MCP:
    from mcp import Client, StdioServerParameters

    from knot.interfaces.mcp_server import create_server, result_size


@pytest.mark.usefixtures('mcp_runtime')
@pytest.mark.skipif(not HAS_MCP, reason='MCP SDK is optional')
@pytest.mark.integration
class TestMCPExplanations:
    @pytest.fixture(autouse=True)
    def prepare(self, explanation_data):
        self.f = explanation_data
        self.f.approve()

    @pytest.mark.asyncio
    async def test_readonly_registration_exact_answer_and_revalidation(self):
        f = self.f
        before = {p: p.read_bytes() for p in f.root.rglob('*') if p.is_file()}
        async with Client(
            create_server(f.root, f.scope(f.note, f.source), max_chars=24000), cache=None
        ) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert tools['knot_explain'].annotations.read_only_hint
            assert not any('approve' in name or 'withdraw' in name for name in tools)
            response = await client.call_tool('knot_explain', {'request': f.request})
            assert not response.is_error
            saved = json.loads(response.content[0].text)
            assert saved['answer'] == f.note['body']
            response = await client.call_tool('knot_explain', {'receipt': saved})
            assert not response.is_error
            report = json.loads(response.content[0].text)
            assert report['status'] == 'unchanged'
            assert report['current'] == saved
        assert before == {p: p.read_bytes() for p in f.root.rglob('*') if p.is_file()}

    @pytest.mark.asyncio
    async def test_budget_abstains_and_cannot_claim_revalidation_unchanged(self):
        async with Client(
            create_server(self.f.root, AccessScope.all(), max_chars=24000), cache=None
        ) as client:
            response = await client.call_tool('knot_explain', {'request': self.f.request})
            saved = json.loads(response.content[0].text)
            for args in ({'request': self.f.request}, {'receipt': saved}):
                response = await client.call_tool('knot_explain', {**args, 'max_chars': 2048})
                assert not response.is_error
                assert result_size(response) <= 2048
                p = json.loads(response.content[0].text)
                if 'receipt' in args:
                    assert p['status'] == 'not_comparable'
                    assert p['outcomes_unchanged'] is None
                    p = p['current']
                assert p['status'] == 'unknown'
                assert p['reasons'] == ['output_budget']
                assert 'answer' not in p

    @pytest.mark.asyncio
    async def test_revocation_cannot_echo_saved_answer_or_private_review(self):
        from knot.evaluation.explanations import answer

        saved = answer(self.f.root, self.f.request)
        async with Client(
            create_server(self.f.root, AccessScope(), max_chars=24000), cache=None
        ) as client:
            response = await client.call_tool('knot_explain', {'receipt': saved})
            assert not response.is_error
            assert 'Synthetic reviewer' not in str(response.content)
            assert self.f.source['revision'] not in str(response.content)
            assert 'Batching was chosen' not in str(response.content)
            assert json.loads(response.content[0].text)['current']['status'] == 'unknown'

    @pytest.mark.asyncio
    async def test_invalid_modes_unsupported_conditions_and_integrity_error_redaction(self):
        async with Client(create_server(self.f.root, AccessScope.all()), cache=None) as client:
            for args in (
                {},
                {'request': self.f.request, 'receipt': {}},
                {'request': {**self.f.request, 'approve': True}},
                {'receipt': {'private-path': 'secret'}},
            ):
                response = await client.call_tool('knot_explain', args)
                assert response.is_error
                assert 'private-path' not in str(response.content)
            response = await client.call_tool(
                'knot_explain',
                {
                    'request': {
                        **self.f.request,
                        'question': self.f.request['question'] + ' Prove success.',
                    }
                },
            )
            assert json.loads(response.content[0].text)['status'] == 'unsupported_question'
            with patch(
                'knot.interfaces.mcp_explanations.answer', side_effect=ValueError('secret path')
            ):
                response = await client.call_tool('knot_explain', {'request': self.f.request})
                assert response.is_error
                assert 'secret path' not in str(response.content)

    @pytest.mark.asyncio
    async def test_actual_stdio_transport_uses_the_selected_synthetic_dataset(self):
        project = Path(__file__).resolve().parents[1]
        params = StdioServerParameters(
            command=str(project / '.venv/bin/python'),
            args=[
                '-m',
                'knot.interfaces.mcp_server',
                '--data-root',
                str(self.f.root),
                '--allow-all',
                '--max-chars',
                '24000',
            ],
            env={**os.environ, 'PYTHONPATH': str(project / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'},
        )
        async with Client(params, cache=None) as client:
            response = await client.call_tool('knot_explain', {'request': self.f.request})
            assert not response.is_error
            assert json.loads(response.content[0].text)['answer'] == self.f.note['body']

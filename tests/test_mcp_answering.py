"""Checked routing retains its boundaries across the actual MCP transport."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from knot.evaluation import explanations
from knot.evaluation.answering import answer
from knot.interfaces.access import AccessScope

HAS_MCP = importlib.util.find_spec('mcp') is not None
if HAS_MCP:
    from mcp import Client, StdioServerParameters

    from knot.interfaces.mcp_server import create_server, result_size


@pytest.mark.usefixtures('mcp_runtime')
@pytest.mark.skipif(not HAS_MCP, reason='MCP SDK is optional')
@pytest.mark.integration
class TestMCPAnswering:
    @pytest.fixture(autouse=True)
    def prepare(self, answer_data):
        self.f = answer_data
        self.f.explanation.approve()

    @pytest.mark.asyncio
    async def test_navigation_requires_explicit_question_selection_and_respects_wire_budget(self):
        f = self.f.explanation
        suffix = ' Please retain the source qualifications and explain only the recorded decision, without assuming successful delivery.'
        wordings = [
            q + suffix
            for q in [
                'Why choose batching?',
                'Why was batching chosen?',
                'What makes batching preferable?',
                'Why prefer batching?',
                'Why use batching?',
                'What is the reason for batching?',
            ]
        ]
        self.f.approve_wordings(wordings=wordings)
        async with Client(
            create_server(f.root, AccessScope.all(), max_chars=32768), cache=None
        ) as client:
            response = await client.call_tool(
                'knot_answer', {'question': 'Explain the batching choice'}
            )
            assert not response.is_error
            result = json.loads(response.content[0].text)
            assert result['status'] == 'unsupported_question'
            assert result['request'] is None
            assert 'answer' not in result
            assert len(result['alternatives']) == 5
            selected = result['alternatives'][0]
            response = await client.call_tool(
                'knot_answer',
                {
                    'question': selected['question'],
                    'explanation_revision': selected['explanation_revision'],
                },
            )
            assert json.loads(response.content[0].text)['answer'] == f.note['body']
            response = await client.call_tool(
                'knot_answer', {'question': 'Explain the batching choice', 'max_chars': 2048}
            )
            assert not response.is_error
            assert result_size(response) <= 2048
            small = json.loads(response.content[0].text)
            assert small['status'] == 'unknown'
            assert small['reasons'] == ['output_budget']
            assert 'alternatives' not in small
            response = await client.call_tool('knot_answer', {'receipt': result, 'max_chars': 2048})
            checked = json.loads(response.content[0].text)
            assert checked['status'] == 'not_comparable'
            assert 'alternatives' not in checked['current']

    @pytest.mark.asyncio
    async def test_revocation_does_not_echo_old_alternatives(self):
        self.f.approve_wordings()
        saved = answer(self.f.root, 'Explain the batching choice')
        assert saved['alternatives']
        async with Client(
            create_server(self.f.root, AccessScope(), max_chars=32768), cache=None
        ) as client:
            response = await client.call_tool('knot_answer', {'receipt': saved})
            assert not response.is_error
            checked = json.loads(response.content[0].text)
            assert checked['current']['status'] == 'unsupported_question'
            assert checked['current']['alternatives'] == []
            assert self.f.explanation.note['revision'] not in response.content[0].text

    @pytest.mark.asyncio
    async def test_reviewed_wording_budget_withdrawal_and_revalidation(self):
        f = self.f.explanation
        wording = 'Why did we choose batching?'
        event = explanations.approve(
            f.root,
            explanations.prepare(f.root, f.request, wordings=[wording]),
            reviewer='Synthetic reviewer',
            reason='Checked the full alternative question.',
        )
        async with Client(
            create_server(f.root, AccessScope.all(), max_chars=32768), cache=None
        ) as client:
            response = await client.call_tool('knot_answer', {'question': wording})
            assert not response.is_error
            saved = json.loads(response.content[0].text)
            assert saved['answer'] == f.note['body']
            assert saved['wording_review']['event_sha256'] == event['event_sha256']
            response = await client.call_tool(
                'knot_answer', {'question': wording, 'max_chars': 2048}
            )
            small = json.loads(response.content[0].text)
            assert small['status'] == 'unknown'
            assert 'answer' not in small
            assert result_size(response) <= 2048
            explanations.withdraw(
                f.root,
                f.request,
                expected=event['event_sha256'],
                reviewer='Synthetic reviewer',
                reason='Retire this mapping.',
            )
            response = await client.call_tool('knot_answer', {'receipt': saved})
            checked = json.loads(response.content[0].text)
            assert checked['status'] == 'changed'
            assert checked['current']['status'] == 'unknown'
            assert 'answer' not in checked['current']

    @pytest.mark.asyncio
    async def test_selection_revalidation_and_readonly_registration(self):
        f = self.f
        async with Client(
            create_server(f.root, AccessScope.all(), max_chars=32768), cache=None
        ) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert tools['knot_answer'].annotations.read_only_hint
            response = await client.call_tool('knot_answer', {'question': f.question})
            assert not response.is_error
            saved = json.loads(response.content[0].text)
            assert saved['answer'] == f.explanation.note['body']
            other, _, _ = f.another()
            response = await client.call_tool('knot_answer', {'receipt': saved})
            checked = json.loads(response.content[0].text)
            assert checked['status'] == 'changed'
            assert checked['current']['status'] == 'needs_selection'
            assert 'answer' not in checked['current']
            response = await client.call_tool(
                'knot_answer', {'question': f.question, 'explanation_revision': other['revision']}
            )
            assert json.loads(response.content[0].text)['answer'] == other['body']

    @pytest.mark.asyncio
    async def test_budget_never_returns_partial_proof_or_comparable_abstention(self):
        f = self.f
        async with Client(
            create_server(f.root, AccessScope.all(), max_chars=32768), cache=None
        ) as client:
            response = await client.call_tool(
                'knot_answer', {'question': f.question, 'max_chars': 2048}
            )
            assert not response.is_error
            assert result_size(response) <= 2048
            saved = json.loads(response.content[0].text)
            assert saved['status'] == 'unknown'
            assert saved['reasons'] == ['output_budget']
            assert 'answer' not in saved
            response = await client.call_tool('knot_answer', {'receipt': saved})
            assert json.loads(response.content[0].text)['status'] == 'not_comparable'
            full = answer(f.root, f.question)
            response = await client.call_tool('knot_answer', {'receipt': full, 'max_chars': 2048})
            checked = json.loads(response.content[0].text)
            assert checked['status'] == 'not_comparable'
            assert 'answer' not in checked['current']

    @pytest.mark.asyncio
    async def test_revoked_scope_does_not_echo_saved_prose_or_reviews(self):
        f = self.f
        saved = answer(f.root, f.explanation.request['question'])
        async with Client(
            create_server(f.root, AccessScope(), max_chars=32768), cache=None
        ) as client:
            response = await client.call_tool('knot_answer', {'receipt': saved})
            assert not response.is_error
            text = response.content[0].text
            assert 'Synthetic reviewer' not in text
            assert f.explanation.note['body'] not in text
            assert f.explanation.source['revision'] not in text
            assert json.loads(text)['current']['status'] == 'unknown'

    @pytest.mark.asyncio
    async def test_invalid_modes_and_unsupported_conditions(self):
        f = self.f
        async with Client(create_server(f.root, AccessScope.all()), cache=None) as client:
            for args in (
                {},
                {'question': f.question, 'receipt': {}},
                {'receipt': {}, 'explanation_revision': f.explanation.note['revision']},
                {'receipt': {'private-path': 'secret'}},
            ):
                response = await client.call_tool('knot_answer', args)
                assert response.is_error
                assert 'private-path' not in str(response.content)
            response = await client.call_tool(
                'knot_answer', {'question': f.question + ' Before 2024?'}
            )
            assert json.loads(response.content[0].text)['status'] == 'unsupported_question'

    @pytest.mark.asyncio
    async def test_actual_stdio_selects_approved_artifact(self):
        wording = 'Why did we choose batching?'
        f = self.f.explanation
        explanations.approve(
            f.root,
            explanations.prepare(f.root, f.request, wordings=[wording]),
            reviewer='Synthetic reviewer',
            reason='Checked meaning.',
        )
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
                '32768',
            ],
            env={**os.environ, 'PYTHONPATH': str(project / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'},
        )
        async with Client(params, cache=None) as client:
            for question in (self.f.question, wording):
                response = await client.call_tool('knot_answer', {'question': question})
                assert not response.is_error
                assert json.loads(response.content[0].text)['answer'] == f.note['body']
            response = await client.call_tool(
                'knot_answer', {'question': 'Explain the batching choice'}
            )
            assert not response.is_error
            result = json.loads(response.content[0].text)
            assert result['status'] == 'unsupported_question'
            assert result['alternatives'][0]['question'] == wording
            assert 'answer' not in result

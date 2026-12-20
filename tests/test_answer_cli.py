"""The main launcher exposes the same checked route and receipt revalidation."""

from __future__ import annotations

import contextlib
import io
import json

import pytest

from knot.evaluation import explanations
from knot.interfaces.note_cli import main


@pytest.mark.integration
class TestAnswerCLI:
    def test_unsupported_question_navigation_is_readonly(self, explanation_data):
        f = explanation_data
        wording = 'Why did we choose batching?'
        explanations.approve(
            f.root,
            explanations.prepare(f.root, f.request, wordings=[wording]),
            reviewer='Synthetic reviewer',
            reason='Checked meaning.',
        )
        before = {p: p.read_bytes() for p in f.root.rglob('*') if p.is_file()}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(
                ['--data-root', str(f.root), 'answer', '--question', 'Explain the batching choice']
            )
        result = json.loads(output.getvalue())
        assert result['status'] == 'unsupported_question'
        assert result['alternatives'][0]['question'] == wording
        assert 'answer' not in result
        assert before == {p: p.read_bytes() for p in f.root.rglob('*') if p.is_file()}

    def test_answer_and_revalidate_through_launcher(self, explanation_data):
        f = explanation_data
        f.approve()

        def call(*args):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                main(['--data-root', str(f.root), 'answer', *map(str, args)])
            return json.loads(output.getvalue())

        result = call('--question', 'Why was decision "Batching choice" chosen?')
        assert result['answer'] == f.note['body']
        path = f.root / 'receipt.json'
        path.write_text(json.dumps(result))
        assert call('--revalidate', path)['status'] == 'unchanged'
        with contextlib.redirect_stderr(io.StringIO()), pytest.raises(SystemExit):
            call('--revalidate', path, '--explanation-revision', f.note['revision'])

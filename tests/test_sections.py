"""Source locators must remain usable when the same text appears twice."""

from __future__ import annotations

import pytest

from knot.retrieval_engine.sections import _sections


class TestSectionLocators:
    @pytest.mark.parametrize(('extension', 'marker'), [('md', '#'), ('org', '*')])
    def test_repeated_headings_use_unicode_offsets_and_original_lines(self, extension, marker):
        prefix = f'{marker} Options λ\r\n🙂\r\n'
        child = f'{marker * 2} Trial\r\nA repeated observation.\r\n'
        text = prefix + child + child
        sections = list(_sections(text, f'source.{extension}'))

        assert [body for body, _ in sections] == [prefix, child, child]
        assert [info['heading_path'] for _, info in sections] == [
            ['Options λ'],
            ['Options λ', 'Trial'],
            ['Options λ', 'Trial'],
        ]
        for (body, info), line in zip(sections, (1, 3, 5), strict=True):
            offset = int(info['characterOffset'])
            assert text[offset : offset + len(body)] == body
            assert info['startLine'] == str(line)
            assert info['endLine'] == str(line + 1)
            assert info['section_complete'] is True
            assert info['document_complete'] is False
        assert int(sections[-1][1]['characterOffset']) == len(prefix + child)

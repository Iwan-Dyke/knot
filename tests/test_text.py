from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from knot.text import extract_text, segment_text


class TestText:
    def test_org_coverage_and_block_headings(self):
        text = '#+title: Note\r\n\r\n* Real\r\n:PROPERTIES:\r\n:ID: stable\r\n:END:\r\n#+begin_src text\r\n* Fake\r\n#+end_src\r\n** Next\r\nTail'
        segments = segment_text(text, 'org')
        assert [s['title'] for s in segments] == ['Preamble', 'Real', 'Next']
        assert segments[1]['org_id'] == 'stable'
        assert ''.join(s['text'] for s in segments) == text
        assert [(s['start_line'], s['end_line']) for s in segments] == [(1, 2), (3, 9), (10, 11)]
        assert segments == segment_text(text, 'org')

    def test_markdown_fences_repeated_headings_and_empty(self):
        text = '# Same\n````python\n# Fake\n```\n# Still fake\n````\n# Same\nlast\n'
        segments = segment_text(text, 'md')
        assert len(segments) == 2
        assert segments[0]['key'] != segments[1]['key']
        assert ''.join(s['text'] for s in segments) == text
        assert segment_text('', 'org') == []

    def test_quoted_org_property_drawer_does_not_assign_identity(self):
        text = '* Real\n#+begin_src org\n:PROPERTIES:\n:ID: fake\n:END:\n#+end_src\n'
        assert segment_text(text, 'org')[0]['org_id'] is None

    def test_utf8_preserves_newlines_and_reports_bom(self, tmp_path):
        path = tmp_path / 'note.org'
        path.write_bytes(b'\xef\xbb\xbf* Caf\xc3\xa9\r\nbody\r\n')
        result = extract_text(path)
        assert result['text'] == '* Café\r\nbody\r\n'
        assert result['locator_kind'] == 'source_line'
        assert result['warnings']

    @pytest.mark.integration
    def test_docx_reports_visual_and_auxiliary_parts(self, tmp_path):
        path = tmp_path / 'note.docx'
        with ZipFile(path, 'w') as archive:
            archive.writestr(
                'word/document.xml', '<w:document xmlns:w="urn:word"><w:tbl/></w:document>'
            )
            archive.writestr('word/media/image1.png', b'image')
            archive.writestr('word/header1.xml', '<header/>')
        output = subprocess.CompletedProcess([], 0, stdout='# Converted\n', stderr='')
        with patch('knot.text.subprocess.run', return_value=output) as run:
            result = extract_text(path)
        assert result['text'] == '# Converted\n'
        assert result['locator_kind'] == 'extracted_line'
        assert any('1 embedded' in w for w in result['warnings'])
        assert any('1 table' in w for w in result['warnings'])
        assert any('header' in w for w in result['warnings'])
        assert 'shell' not in run.call_args.kwargs

    def test_pdf_retains_page_breaks_and_blank_page_warning(self):
        pages = [
            SimpleNamespace(extract_text=lambda: 'Page one'),
            SimpleNamespace(extract_text=lambda: ''),
        ]
        module = SimpleNamespace(
            PdfReader=lambda path: SimpleNamespace(pages=pages, is_encrypted=False)
        )
        with patch.dict(sys.modules, {'pypdf': module}):
            result = extract_text(Path('example.pdf'))
        assert result['text'] == 'Page one\n\x0c\n'
        assert any('page 2' in w for w in result['warnings'])
        assert any('visual' in w for w in result['warnings'])

    def test_unsupported_and_invalid_utf8_fail_explicitly(self, tmp_path):
        with pytest.raises(ValueError, match='Unsupported source format'):
            extract_text(Path('unknown.bin'))
        path = tmp_path / 'note.md'
        path.write_bytes(b'\xff')
        with pytest.raises(UnicodeDecodeError):
            extract_text(path)

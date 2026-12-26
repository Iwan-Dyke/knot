from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from knot.curating.provenance import validate_sources
from knot.curating.rules import DOMAIN_PREDICATES
from knot.graph.query import load_store
from knot.graph.rdf import VOCAB, Dataset
from knot.reviewing.state import inspect_assertion
from knot.shared.storage import digest
from knot.shared.vocabulary import TYPES
from knot.writing.notes import create_note, list_notes, note_history, read_note, save_note


@pytest.mark.integration
class TestGuidedCuration:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path / 'dataset'

    def cli(self, *arguments, answers='', success=True):
        result = subprocess.run(
            [
                sys.executable,
                '-m',
                'knot.interfaces.note_cli',
                '--data-root',
                str(self.root),
                *arguments,
            ],
            input=answers,
            text=True,
            capture_output=True,
            env={**os.environ, 'KNOT_CONFIG': str(self.root.parent / 'config.json')},
        )
        assert (result.returncode == 0) == success, result.stderr
        assert 'Traceback' not in result.stderr
        return result

    def source(self):
        return create_note(
            self.root,
            'Introduction.\r\nλ🙂 Practice remains a proposal.\r\nPractice remains a proposal.\r\n',
            title='Learning proposal',
            author='Source writer',
        )

    def writing(self, method=1):
        return (
            f'{method}\nA proposal, without an established outcome.\nPractice proposal\nCurator\n\n'
            'Practice is proposed; no outcome is established.\n/done\n'
        )

    def selected_source(self):
        return 'Learning proposal\n1\n1\n2\nn\n\n'

    def test_curate_creates_entity_and_exact_pins_without_changing_original(self):
        source = self.source()
        concept = sorted(TYPES).index('Concept') + 1
        result = self.cli(
            'curate',
            answers=(
                'Learning proposal\n1\n2\nPractice remains a proposal.\n2\nn\n\n'
                + self.writing()
                + f'3\n3\nPlanned practice\n1\nPlanned practice\n{concept}\n'
                'Practice is proposed\n\n9\ny\n'
            ),
        )
        saved = json.loads(result.stdout)
        current = read_note(self.root, saved['note'])
        assert saved['note'] != source['note']
        assert read_note(self.root, source['note']) == source
        assert len(note_history(self.root, source['note'])) == 1
        assert current['author'] == 'Curator'
        assert current['agent'] == 'knot-cli'
        assert current['navigation']['declarations'][0]['label'] == 'Planned practice'
        pin = current['derivation']['sources'][0]
        assert pin['revision'] == source['revision']
        assert pin['character_offset'] == source['body'].rindex('Practice')
        assert pin['start_line'] == 3
        assert validate_sources(self.root, [pin]) == [source['body_sha256']]
        assert 'Source writer' in result.stderr
        assert 'A proposal, without an established outcome.' in result.stderr
        assert 'knot serve' in result.stderr
        assert saved['assertions'] == []

    def test_interrupted_source_selection_resumes_with_pinned_old_revision(self):
        source = self.source()
        self.cli('curate', answers='Learning proposal\n1\n1\n2-3\nn\n', success=False)
        (draft_path,) = (self.root / 'drafts').glob('*.json')
        draft = json.loads(draft_path.read_text())
        assert len(list_notes(self.root)) == 1
        saved_source = save_note(
            self.root, source['note'], 'A later account.', expected=source['revision']
        )
        result = self.cli('resume', str(draft_path), answers='\n' + self.writing() + '9\ny\n')
        saved = json.loads(result.stdout)
        assert saved['note'] == draft['note']
        pin = saved['derivation']['sources'][0]
        assert pin['revision'] == source['revision']
        assert pin['quote'] == ''.join(source['body'].splitlines(keepends=True)[1:])
        assert pin['start_line'] == 2
        assert read_note(self.root, source['note']) == saved_source
        again = self.cli('resume', str(draft_path), answers='9\ny\n')
        assert json.loads(again.stdout)['revision'] == saved['revision']
        assert len(list_notes(self.root)) == 2

    def test_registered_transcription_keeps_original_and_text_hashes_distinct(self):
        (self.root / 'sources').mkdir(parents=True)
        (self.root / 'graph').mkdir()
        original, text = b'Preserved synthetic document', 'A practice proposal.\nNo outcome yet.\n'
        (self.root / 'sources/report.bin').write_bytes(original)
        (self.root / 'sources/transcription.txt').write_bytes(text.encode())
        revision = 'urn:revision:' + digest(original)
        data = Dataset()
        for key, value in (
            ('snapshotPath', 'sources/report.bin'),
            ('sha256', digest(original)),
            ('transcriptionPath', 'sources/transcription.txt'),
            ('transcriptionSha256', digest(text.encode())),
        ):
            data.add(revision, VOCAB + key, value, literal=True)
        (self.root / 'graph/source.trig').write_text(data.text())
        result = self.cli(
            'curate', answers='report.bin\n1\n1\n1-2\nn\n\n' + self.writing() + '3\n9\ny\n'
        )
        saved = json.loads(result.stdout)
        pin = saved['derivation']['sources'][0]
        assert pin['quote'] == text
        assert pin['sha256'] == digest(original)
        assert pin['text_sha256'] == digest(text.encode())
        assert 'StoredTranscription' in result.stderr
        assert (self.root / 'sources/report.bin').read_bytes() == original

    def test_empty_dataset_explains_how_to_capture_a_source(self):
        result = self.cli('curate', success=False)
        assert 'No saved sources' in result.stderr
        assert 'knot add' in result.stderr
        assert list_notes(self.root) == []

    def test_unreadable_imported_source_can_be_skipped_without_losing_the_draft(self):
        source = self.source()
        body = b'Synthetic image with no registered transcription'
        (self.root / 'sources/image.bin').write_bytes(body)
        (self.root / 'graph').mkdir()
        data = Dataset()
        revision = 'urn:revision:' + digest(body)
        data.add(revision, VOCAB + 'snapshotPath', 'sources/image.bin', literal=True)
        data.add(revision, VOCAB + 'sha256', digest(body), literal=True)
        (self.root / 'graph/source.trig').write_text(data.text())
        result = self.cli(
            'curate',
            answers='image.bin\n1\n' + self.selected_source() + self.writing() + '3\n9\ny\n',
        )
        assert 'Cannot use this source' in result.stderr
        saved = json.loads(result.stdout)
        assert [p['revision'] for p in saved['derivation']['sources']] == [source['revision']]

    def test_multiple_sources_deduplicate_passages_and_reuse_entities(self):
        source = self.source()
        other = create_note(self.root, 'Practice may help.', title='Another proposal')
        entity = 'urn:knot:entity:' + str(uuid4())
        create_note(
            self.root,
            'Practice concept',
            navigation={
                'themes': [],
                'links': [],
                'declarations': [
                    {
                        'id': entity,
                        'label': 'Practice concept',
                        'type': 'Concept',
                        'quote': 'Practice concept',
                        'offset': 0,
                    },
                ],
            },
        )
        (self.root / 'organisation').mkdir()
        (self.root / 'organisation/catalogue.json').write_text(
            json.dumps(
                {
                    'themes': [{'id': 'learning', 'label': 'Learning', 'keywords': []}],
                }
            )
        )
        result = self.cli(
            'curate',
            answers=(
                'Learning proposal\n1\n1\n2\ny\n1\n2\nn\n'
                'Another proposal\n1\n1\n1\nn\n\n'
                + self.writing(method=2)
                + '1\n1\nLearning proposal\n1\nProvides the original account\n'
                'Practice concept\n1\n\nn\n9\ny\n'
            ),
        )
        saved = json.loads(result.stdout)
        assert saved['derivation']['method'] == 'synthesis'
        assert len(saved['derivation']['sources']) == 2
        assert {p['revision'] for p in saved['derivation']['sources']} == {
            source['revision'],
            other['revision'],
        }
        assert saved['entities'] == [entity]
        assert saved['navigation']['links'][0]['note'] == source['note']
        assert saved['navigation']['themes'][0]['id'] == 'learning'
        assert read_note(self.root, source['note']) == source

    def test_invalid_passages_and_declined_save_leave_only_a_draft(self):
        source = self.source()
        result = self.cli(
            'curate',
            answers=(
                'Learning proposal\n1\n1\n0\n3-2\n999\n2\ny\n2\nInvented outcome\n'
                'Practice remains a proposal.\n1\nn\n\n' + self.writing() + '3\n9\nn\n10\n'
            ),
        )
        assert not json.loads(result.stdout)['published']
        assert 'Choose an existing line' in result.stderr
        assert 'That passage is not in the source' in result.stderr
        assert 'knot serve' not in result.stderr
        assert list_notes(self.root) == [source]

    def test_sources_and_qualification_can_be_changed_before_save(self):
        source = self.source()
        result = self.cli(
            'curate',
            answers=(
                self.selected_source()
                + self.writing()
                + '3\n11\n/remove\n1\nLearning proposal\n1\n1\n3\nn\n\n\n'
                'The proposal is still untested.\n9\ny\n'
            ),
        )
        saved = json.loads(result.stdout)
        assert saved['derivation']['qualification'] == 'The proposal is still untested.'
        assert len(saved['derivation']['sources']) == 1
        assert saved['derivation']['sources'][0]['start_line'] == 3
        assert read_note(self.root, source['note']) == source

    def test_tampered_pin_cannot_publish_a_resumed_draft(self):
        source = self.source()
        result = self.cli('curate', answers=self.selected_source() + self.writing() + '3\n10\n')
        path = Path(json.loads(result.stdout)['draft'])
        draft = json.loads(path.read_text())
        draft['metadata']['derivation']['sources'][0]['sha256'] = '0' * 64
        path.write_text(json.dumps(draft))
        result = self.cli('resume', str(path), answers='9\n10\n')
        assert 'Provenance source hash mismatch' in result.stderr
        assert not json.loads(result.stdout)['published']
        assert list_notes(self.root) == [source]

    def test_curated_relationship_keeps_transitive_sources_and_unreviewed_status(self):
        source = self.source()
        concept = sorted(TYPES).index('Concept') + 1
        predicate = sorted(DOMAIN_PREDICATES - {'eventCount', 'occurredOn'}).index('relatedTo') + 1
        result = self.cli(
            'curate',
            answers=(
                self.selected_source()
                + self.writing()
                + f'3\n3\nPlanned practice\n1\nPlanned practice\n{concept}\n'
                'Practice is proposed\n\n4\ny\n1\n'
                + f'{predicate}\n2\nPractice is proposed\n1\nThis note discusses the proposal.\n\ny\nn\n9\ny\n'
            ),
        )
        saved = json.loads(result.stdout)
        (assertion,) = saved['assertions']
        detail = inspect_assertion(load_store(self.root / 'graph'), assertion['assertion'])
        assert detail['status'] == 'Unreviewed'
        assert assertion['source_accounts'] == [source['body_sha256']]
        assert read_note(self.root, source['note']) == source
        before = (self.root / 'graph/additions.trig').read_bytes()
        again = self.cli('resume', saved['draft'], answers='9\ny\n')
        assert json.loads(again.stdout)['revision'] == saved['revision']
        assert (self.root / 'graph/additions.trig').read_bytes() == before

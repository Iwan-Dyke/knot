"""Exercise the same owner interface from a caller outside the viewer."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from retrieval_fixture import ROUTE, make_fixture

from knot.interfaces import task_client
from knot.interfaces import text_client as client
from knot.writing.notes import create_note, read_note

pytestmark = pytest.mark.integration


@pytest.fixture
def root(tmp_path):
    make_fixture(tmp_path)
    return tmp_path


def capture(root):
    note = f'urn:knot:note:{uuid4()}'
    revision = client.create(
        root, '* Café\r\n', note=note, title='Example', format='org', agent='Fixture'
    )
    return note, revision


class TestEditorEvidence:
    def test_duplicate_heads_cannot_make_an_old_editor_revision_current(self, root):
        note, original = capture(root)
        latest = client.save(root, note, 'Updated', expected=original, agent='Fixture')
        registry = root / 'notes/registry.json'
        raw = (
            f'{{"schema_version":1,"notes":{{"{note}":"{latest}","{note}":"{original}"}}}}'
        ).encode()
        registry.write_bytes(raw)
        with pytest.raises(ValueError, match='Duplicate'):
            client.save(root, note, 'Stale edit', expected=original, agent='Fixture')
        assert registry.read_bytes() == raw

    @pytest.mark.parametrize(
        'snapshot', [client.snapshot, task_client.snapshot], ids=['text', 'tasks']
    )
    def test_requires_an_explicit_canonical_dataset(self, tmp_path, snapshot):
        real = tmp_path / 'real'
        make_fixture(real)
        link = tmp_path / 'alias'
        link.symlink_to(real, target_is_directory=True)
        absent = tmp_path / 'absent'
        for invalid in (None, Path('.'), link, absent):
            with pytest.raises(ValueError, match='Missing or redirected dataset'):
                snapshot(invalid)
        assert not absent.exists()

    def test_snapshot_and_exact_passage_remain_tied_to_one_generation(self, root):
        signature, model = client.snapshot(root)
        assert signature and 'reviews/joins' in client.WATCH
        assert client.snapshot(root, signature) is None
        evidence = client.evidence(model, ROUTE, 0)
        assert evidence['text'] == 'Recovery belongs to Orion.\n'
        pin = client.source_pin(
            root, evidence['revision'], evidence['quote'], evidence['character_offset']
        )
        assert pin['text_sha256'] == evidence['text_sha256']
        question = client.question_input(model)['claims'][ROUTE]['evidence'][0]
        assert client.passage(question) == client.passage(pin)
        (root / 'sources/association.md').write_text('Changed')
        assert client.evidence(model, ROUTE, 0) == evidence
        with pytest.raises(ValueError, match='ChangedFile'):
            client.snapshot(root, signature)
        with pytest.raises(ValueError, match='ChangedFile'):
            client.source_pin(root, evidence['revision'], evidence['quote'], 0)

    def test_uncovered_sources_never_issue_reusable_signatures(self, root):
        path = root / 'graph/claims.trig'
        path.write_text(path.read_text().replace('sources/association.md', 'external.md'))
        (root / 'sources/association.md').rename(root / 'external.md')
        signature, model = client.snapshot(root)
        assert signature is None
        assert client.evidence(model, ROUTE, 0)['character_offset'] == 0

    def test_historical_evidence_stays_inspectable_outside_active_questions(self, root):
        from knot.reviewing.writer import decide

        signature, before = client.snapshot(root)
        decide(root, ROUTE, 'reject', reviewer='Example owner', reason='Unsupported scope')
        _, after = client.snapshot(root, signature)
        assert ROUTE not in after['claims']
        assert ROUTE in after['historical_claims']
        assert client.evidence(after, ROUTE, 0) == client.evidence(before, ROUTE, 0)
        assert ROUTE not in client.question_input(after)['claims']

    def test_utf8_signature_is_part_of_the_imported_hash_only(self, root):
        source = root / 'sources/association.md'
        old = source.read_bytes()
        raw = b'\xef\xbb\xbf' + old
        source.write_bytes(raw)
        graph = root / 'graph/claims.trig'
        sha = hashlib.sha256(raw).hexdigest()
        graph.write_text(graph.read_text().replace(hashlib.sha256(old).hexdigest(), sha))
        _, model = client.snapshot(root)
        evidence = client.evidence(model, ROUTE, 0)
        assert evidence['text'].encode() == old and evidence['text_sha256'] == sha

    def test_equal_bytes_can_have_different_imported_and_native_text(self, root):
        source = root / 'sources/association.md'
        old = source.read_bytes()
        raw = b'\xef\xbb\xbf' + old
        source.write_bytes(raw)
        graph = root / 'graph/claims.trig'
        sha = hashlib.sha256(raw).hexdigest()
        graph.write_text(graph.read_text().replace(hashlib.sha256(old).hexdigest(), sha))
        native = create_note(root, raw.decode(), title='Literal leading character')
        _, model = client.snapshot(root)
        body = model['sources'][native['revision']]['body']
        # Older clients cached the stripped import under its original byte
        # hash. An unchanged key would reuse that text for the literal note.
        assert body != sha
        assert model['notes'][native['note']]['body'] == body
        assert model['bodies'][body]['text'].encode() == raw
        assert client.evidence(model, ROUTE, 0)['text'].encode() == old
        assert native['body_sha256'] == sha

    @pytest.mark.parametrize('field', ['characterOffset', 'startLine', 'locatorKind'])
    def test_multiple_locators_never_select_an_arbitrary_pin(self, root, field):
        from knot.graph.rdf import VOCAB
        from knot.reviewing.state import read_events
        from knot.reviewing.writer import decide

        path = root / 'graph/claims.trig'
        with path.open('a') as stream:
            stream.write(
                f'<urn:knot:metadata> {{ <{ROUTE}:evidence> <{VOCAB}{field}> "71", "72" . }}'
            )
        with pytest.raises(ValueError, match='Locator'):
            client.snapshot(root)
        with pytest.raises(ValueError, match='Locator'):
            decide(root, ROUTE, 'accept', reviewer='Owner', reason='Test')
        assert not read_events(root)

    @pytest.mark.parametrize('text', ['abc', 'abcabc'])
    def test_missing_offset_is_never_inferred(self, root, text):
        _, model = client.snapshot(root)
        evidence = model['claims'][ROUTE]['evidence'][0]
        source = model['sources'][evidence['revision']]
        model['bodies'][source['body']]['text'] = text
        evidence['text_sha256'] = source['text_sha256'] = hashlib.sha256(text.encode()).hexdigest()
        evidence.update(quote='abc', locator={})
        assert client.evidence(model, ROUTE, 0)['character_offset'] is None

    def test_bad_index_and_caller_modified_body_do_not_manufacture_evidence(self, root):
        _, model = client.snapshot(root)
        for index in (-1, True, 1):
            with pytest.raises(ValueError, match='evidence'):
                client.evidence(model, ROUTE, index)
        revision = client.evidence(model, ROUTE, 0)['revision']
        body = model['sources'][revision]['body']
        model['bodies'][body]['text'] += 'changed'
        with pytest.raises(ValueError, match='evidence'):
            client.evidence(model, ROUTE, 0)

    def test_unicode_pin_survives_an_edit_and_cannot_be_retargeted(self, root):
        note, revision = capture(root)
        client.save(root, note, '* Different', expected=revision, agent='Fixture')
        pin = client.source_pin(root, revision, 'Café', 2)
        assert pin['start_line'] == 1
        assert pin['sha256'] == hashlib.sha256('* Café\r\n'.encode()).hexdigest()
        with pytest.raises(ValueError, match='offset|locator|match'):
            client.source_pin(root, revision, 'Café', 1)

    def test_ordinary_edits_cannot_overwrite_curated_notes(self, root):
        _, model = client.snapshot(root)
        pin = client.evidence(model, ROUTE, 0)
        source = client.source_pin(root, pin['revision'], pin['quote'], pin['character_offset'])
        curated = create_note(
            root,
            'Derived',
            title='Example',
            author='Editor',
            agent='Editor',
            derivation={
                'method': 'faithful_restatement',
                'qualification': 'Limited',
                'sources': [source],
            },
        )
        with pytest.raises(client.DerivedNote):
            client.save(
                root, curated['note'], 'Other', expected=curated['revision'], agent='Fixture'
            )
        assert read_note(root, curated['note'])['revision'] == curated['revision']


class TestEditorQueries:
    def test_select_is_local_bounded_and_rejects_stale_results(self, root):
        signature, _ = client.snapshot(root)
        query = 'SELECT ?s WHERE { GRAPH <' + ROUTE + '> { ?s ?p ?o } }'
        answer = client.select(root, query, expected=signature)
        assert answer['columns'] == ['s'] and answer['rows'][0][0]['type'] == 'iri'
        assert answer['partial'] is False
        for invalid in ('ASK {}', 'SELECT * WHERE {SERVICE <urn:example> {?s ?p ?o}}'):
            with pytest.raises(ValueError, match='SELECT|SERVICE'):
                client.select(root, invalid)
        capture(root)
        with pytest.raises(client.Changed):
            client.select(root, query, expected=signature)

    @pytest.mark.parametrize('attribute', ['preview', 'build_snapshot'])
    def test_editor_receives_the_public_retry_error(self, root, monkeypatch, attribute):
        original = getattr(client, attribute)

        def change(*args, **kwargs):
            result = original(*args, **kwargs)
            capture(root)
            return result

        monkeypatch.setattr(client, attribute, change)
        with pytest.raises(client.Changed):
            if attribute == 'preview':
                client.select(root, 'SELECT * WHERE {?s ?p ?o}')
            else:
                client.snapshot(root)

    @pytest.mark.skipif(not shutil.which('node'), reason='Requires the optional Node runtime')
    def test_portable_questions_and_sparql_use_the_same_claim_and_pin(self, root):
        signature, model = client.snapshot(root)
        script = """
        const api=require(process.argv[1]);
        const model=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
        const spec={ask:'dependencies'};
        const {rows}=api.questions.create(model).run(spec);
        console.log(JSON.stringify({
           contract:api.contract, select:api.select(spec),
           rows:rows.map(({claim,pins})=>[claim.id,claim.evidence.indexOf(pins[0]),api.questions.passage(pins[0])]),
           valid:api.pattern.valid([{from:0,predicate:'urn:example'}])
        }));
        """
        result = subprocess.run(
            ['node', '-e', script, str(client.ENGINE_DIRECTORY / 'text_client.js')],
            text=True,
            input=json.dumps(client.question_input(model)),
            capture_output=True,
            check=True,
        )
        answers = json.loads(result.stdout)
        assert answers['contract'] == client.CONTRACT
        assert answers['valid'] and answers['rows']
        table = client.select(root, answers['select'], expected=signature)
        claim = table['columns'].index('claim')
        assert {r[claim]['value'] for r in table['rows']} == {r[0] for r in answers['rows']}
        for key, index, passage in answers['rows']:
            evidence = client.evidence(model, key, index)
            assert json.loads(passage) == [
                evidence['revision'],
                str(evidence['character_offset']),
                evidence['quote'],
            ]

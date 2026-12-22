from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from pyoxigraph import Store

from knot.graph.query import load_store
from knot.presentation.library_query import MAX_QUERY, MAX_ROWS, TIMEOUT, preview, select
from knot.presentation.library_snapshot import build_snapshot
from knot.writing.examples import build_examples


class TestSelectTable:
    def test_preserves_rdf_terms_languages_and_unbound_columns(self):
        table = select(
            Store(),
            'SELECT ?x ?n ?missing WHERE { VALUES (?x ?n) { ("été"@fr 4) } }',
        )
        assert table['columns'] == ['x', 'n', 'missing']
        text, number, missing = table['rows'][0]
        assert text['value'] == 'été'
        assert text['language'] == 'fr'
        assert number['datatype'].endswith('#integer')
        assert missing is None
        assert table['partial'] is False

    @pytest.mark.parametrize(
        ('query', 'message'),
        [
            ('', 'at most 64 KiB'),
            ('x' * (MAX_QUERY + 1), 'at most 64 KiB'),
            ('ASK {}', 'Only SELECT'),
            ('CONSTRUCT WHERE { ?s ?p ?o }', 'Only SELECT'),
            ('DELETE WHERE { ?s ?p ?o }', 'SELECT syntax'),
            ('SELECT ?x WHERE {', 'SELECT syntax near line'),
            ('SELECT * WHERE { SeRvIcE SILENT ?host {} }', 'disallow SERVICE'),
            (r'SELECT * WHERE { SER\u0056ICE ?host {} }', 'disallow SERVICE'),
        ],
    )
    def test_invalid_input_never_mutates_the_store(self, query, message):
        store = Store()
        with pytest.raises(ValueError, match=message):
            select(store, query)
        assert not len(store)

    @pytest.mark.parametrize('extra', [0, 1])
    def test_counts_full_pages_separately_from_partial_results(self, extra):
        numbers = ' '.join(str(i) for i in range(MAX_ROWS + extra))
        query = f'SELECT ?n WHERE {{ VALUES ?n {{ {numbers} }} }}'
        result = select(Store(), query)
        assert result['partial'] == bool(extra)
        assert len(result['rows']) == MAX_ROWS

    def test_oversized_literal_is_never_silently_shortened(self):
        with (
            patch('knot.presentation.library_query.MAX_RESULT', 25),
            pytest.raises(ValueError, match='first row exceeds'),
        ):
            select(Store(), 'SELECT ("example" AS ?text) WHERE {}')

    def test_previews_end_without_repeating_a_timed_out_query(self, tmp_path):
        with (
            patch(
                'subprocess.run', side_effect=subprocess.TimeoutExpired('worker', TIMEOUT)
            ) as run,
            pytest.raises(ValueError, match='exceeded'),
        ):
            preview(tmp_path, 'SELECT ?x WHERE {}')
        assert run.call_count == 1
        assert run.call_args.kwargs['timeout'] == TIMEOUT


@pytest.mark.integration
@pytest.mark.skipif(not shutil.which('node'), reason='Question model checks require Node.js')
class TestGuidedQueries:
    def test_downloaded_sparql_matches_the_browser_for_every_starter(self, tmp_path):
        ids = build_examples(tmp_path)
        with patch('knot.presentation.library_snapshot.render_markup', return_value='<p></p>'):
            model = build_snapshot(tmp_path)
        questions = [
            {'ask': 'claims'},
            {'ask': 'claims', 'subject': '@Project', 'object': '@Concept'},
            {
                'ask': 'claims',
                'subject': '@Group',
                'predicate': 'urn:knot:vocab:madeDecision',
                'steps': [
                    {'from': 1, 'predicate': 'urn:knot:vocab:decisionAbout', 'target': '@Action'},
                    {'from': 2, 'predicate': 'urn:knot:vocab:dependsOn', 'target': ids['tank']},
                ],
            },
            {
                'ask': 'claims',
                'predicate': 'urn:knot:vocab:dependsOn',
                'object': '@Tool',
                'steps': [
                    {'from': 0, 'predicate': 'urn:knot:vocab:relatedTo', 'target': '@Concept'},
                    {'from': 0, 'predicate': 'urn:knot:vocab:workedOn', 'reverse': True},
                ],
            },
            {
                'ask': 'claims',
                'subject': ids['trial'],
                'predicate': 'urn:knot:vocab:dependsOn',
                'steps': [
                    {
                        'from': 1,
                        'predicate': 'urn:knot:vocab:dependsOn',
                        'reverse': True,
                        'target': '@Project',
                    }
                ],
            },
            {
                'ask': 'claims',
                'object': '@Tool',
                'steps': [{'from': 0, 'predicate': 'urn:knot:vocab:relatedTo'}],
                'review': 'Unreviewed',
            },
            {'ask': 'about', 'record': ids['project']},
            {'ask': 'citing', 'record': ids['garden']},
            {'ask': 'citing', 'record': ids['garden'], 'revision': ids['cited_revision']},
            {'ask': 'citing', 'record': ids['isolated']},
            {'ask': 'dependencies'},
            {'ask': 'decisions'},
            {'ask': 'decisions', 'subject': ids['volunteers'], 'object': ids['tank']},
            {'ask': 'decisions', 'review': 'Accepted'},
            {'ask': 'shared'},
            {'ask': 'shared', 'review': 'Accepted', 'origin': 'Explicit'},
            {'ask': 'earlier', 'origin': 'Inferred'},
            {
                'ask': 'claims',
                'predicate': 'urn:knot:vocab:dependsOn',
                'subject': ids['trial'],
                'object': ids['tank'],
                'review': 'Unreviewed',
            },
        ]
        # An assertion can be reused in several matches. Compare the whole
        # ordered combination, the selected step and each of its citations.
        probe = """
        const {create} = require('./library_question_model.js');
        const {select,guided} = require('./library_sparql.js');
        const [model,questions] = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
        const data = create(model);
        const results = questions.map(spec => {
          const query = select(spec);
          const route = guided(query);
          const {rows,width} = data.run(data.request(route));
          const bindings = rows.flatMap(row => {
            const start = (row.path - 1) * width;
            const edges = width ? rows.slice(start,start+width).map(part=>part.claim.id) : [];
            const match = width ? [...edges,String(row.step)] : [];
            return row.pins.map(pin=>[...match,row.claim.id,pin.id]);
          });
          return {query,bindings};
        });
        console.log(JSON.stringify(results));
        """
        run = subprocess.run(
            ['node', '-e', probe],
            cwd=Path(__file__).resolve().parents[1] / 'src/knot/presentation',
            input=json.dumps([model, questions]),
            capture_output=True,
            text=True,
            check=True,
        )
        store = load_store(tmp_path / 'graph')
        results = json.loads(run.stdout)
        for question, result in zip(questions, results, strict=True):
            keys = []
            if question.get('steps'):
                keys = [f'edge{i + 1}' for i in range(len(question['steps']) + 1)] + ['step']
                assert result['bindings'], question
            elif question['ask'] == 'decisions':
                keys = ['made', 'about', 'needs', 'step']
            keys.extend(['claim', 'citation'])
            rows = store.query(result['query'])
            bindings = [[row[key].value for key in keys] for row in rows]
            assert sorted(bindings) == sorted(result['bindings']), question

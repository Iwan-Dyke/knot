from __future__ import annotations

import pytest
from pyoxigraph import RdfFormat, Store

from knot.frameworks import build_frameworks
from knot.inventory import digest
from knot.query import assertion_query


@pytest.mark.integration
class TestFramework:
    def test_separate_frameworks_exact_evidence_and_requirements(self, tmp_path):
        root = tmp_path
        text = 'Mentoring means supporting learning.\nExpert: develops mentors.\nMentoring n/a Expert\n'
        (root / 'source.md').write_text(text)
        frameworks = []
        for name in ('product', 'platform'):
            frameworks.append(
                {
                    'key': name,
                    'title': name,
                    'sha256': digest(text.encode()),
                    'snapshot': 'source.md',
                    'skills': [
                        {
                            'name': 'Mentoring',
                            'quote': text.splitlines()[0],
                            'levels': {'Expert': text.splitlines()[1]},
                            'requirements': {'EO': 'n/a', 'G7': 'Expert'},
                            'requirements_quote': text.splitlines()[2],
                        }
                    ],
                }
            )
        catalog = {'active_framework': 'product', 'frameworks': frameworks}
        content = build_frameworks(root, catalog)
        assert content == build_frameworks(root, catalog)
        store = Store()
        store.load(input=content, format=RdfFormat.TRIG)
        assert len(list(store.query(assertion_query()))) == 0
        assert len(list(store.query(assertion_query(frameworks=True)))) == 10
        skills = list(
            store.query(
                'SELECT ?s WHERE { GRAPH <urn:knot:metadata> { ?s a <urn:knot:vocab:Competency> }}'
            )
        )
        assert len(skills) == 2
        assert skills[0]['s'] != skills[1]['s']
        requirements = list(
            store.query('SELECT ?s ?o WHERE { GRAPH ?a { ?s <urn:knot:vocab:requires> ?o }}')
        )
        assert len(requirements) == 2  # n/a is not a required skill level.
        assert (
            len(
                list(
                    store.query(
                        'SELECT ?f WHERE { GRAPH <urn:knot:metadata> { <urn:knot:assessment-policy> <urn:knot:vocab:currentFramework> ?f }}'
                    )
                )
            )
            == 1
        )
        frameworks[0]['skills'][0]['levels']['Expert'] = 'Invented criterion'
        with pytest.raises(ValueError, match='quotation'):
            build_frameworks(root, catalog)
        frameworks[0]['skills'][0]['levels']['Expert'] = text.splitlines()[1]
        (root / 'source.md').write_text('changed')
        with pytest.raises(ValueError, match='hash'):
            build_frameworks(root, catalog)

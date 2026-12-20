"""Checks on the scalar terms and graph boundaries used in KNOT metadata."""

from __future__ import annotations

import pytest
from pyoxigraph import BlankNode, Literal, NamedNode, Quad, Store

from knot.graph.rdf import LABEL, META, one, term_value, values


class TestMetadataTerms:
    @pytest.mark.parametrize(
        ('term', 'expected'),
        [(NamedNode('urn:item'), 'urn:item'), (BlankNode('anchor'), 'anchor'), (Literal('λ'), 'λ')],
    )
    def test_scalar_values_preserve_identifiers_and_unicode(self, term, expected):
        assert term_value(term) == expected

    def test_single_value_lookup_respects_the_selected_graph(self):
        store = Store()
        subject, label = NamedNode('urn:item'), NamedNode(LABEL)
        other = NamedNode('urn:example:alternate')
        store.add(Quad(subject, label, Literal('Current', language='en'), META))
        store.add(Quad(subject, label, Literal('Alternate'), other))

        assert one(store, subject.value, LABEL) == Literal('Current', language='en')
        assert values(store, subject.value, LABEL, other) == [Literal('Alternate')]
        with pytest.raises(ValueError, match='found 2'):
            one(store, subject.value, LABEL, None)
        with pytest.raises(ValueError, match='found 0'):
            one(store, 'urn:missing', LABEL)

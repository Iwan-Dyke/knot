from __future__ import annotations

import pytest
from pyoxigraph import RdfFormat, Store

from knot.query import load_store


class TestQuery:
    def test_conflicting_accepted_identities_are_rejected(self):
        from knot.query import apply_identities

        store = Store()
        store.load(
            input="""PREFIX k: <urn:knot:vocab:>
            GRAPH <urn:knot:metadata> {
                <urn:proposal:one> k:sourceEntity <urn:source>;
                    k:entity <urn:person:one>; k:reviewStatus k:Accepted.
                <urn:proposal:two> k:sourceEntity <urn:source>;
                    k:entity <urn:person:two>; k:reviewStatus k:Accepted.
            }""",
            format=RdfFormat.TRIG,
        )
        with pytest.raises(ValueError, match='Conflicting accepted identity'):
            apply_identities(store)

    @pytest.mark.integration
    def test_directory_loads_imported_and_review_graphs(self, tmp_path):
        root = tmp_path
        (root / 'knowledge.trig').write_text('<urn:import> { <urn:a> <urn:p> <urn:b> }')
        (root / 'review.trig').write_text('<urn:review> { <urn:a> <urn:p> <urn:c> }')
        assert len(load_store(root)) == 2
        assert len(load_store(root / 'review.trig')) == 1

    def test_empty_directory_is_an_error(self, tmp_path):
        with pytest.raises(ValueError, match='No RDF files'):
            load_store(tmp_path)

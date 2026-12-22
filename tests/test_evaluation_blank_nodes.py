"""Checked answers must compare graph content, including anonymous RDF resources."""

import pytest

from knot.evaluation.access import ScopedSnapshot, load_view
from knot.evaluation.answering import answer, revalidate
from knot.interfaces.access import AccessScope


@pytest.mark.integration
def test_anonymous_caption_survives_reload_and_answer_revalidation(answer_data):
    answer_data.approve_wordings()
    root = answer_data.root
    path = root / 'graph/captions.trig'
    path.write_text(
        """
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        <urn:knot:relationship-descriptions> {
            [ a rdf:Statement ; rdf:predicate <urn:knot:vocab:associatedEntity> ;
              rdf:subject <urn:example:revision> ; rdf:object <urn:example:subject> ;
              <http://purl.org/dc/terms/title> "proposes an approach for" ] .
        }
        """
    )
    before = path.read_bytes()
    saved = answer(root, 'Why did we choose batching?')
    assert saved['status'] == 'answered'
    assert saved['answer'] == answer_data.explanation.note['body']
    assert answer(root, saved['question']) == saved
    assert revalidate(root, saved)['status'] == 'unchanged'
    assert path.read_bytes() == before


def test_snapshot_preserves_blank_node_sharing_and_detects_changes(tmp_path):
    graph = tmp_path / 'graph'
    graph.mkdir()
    path = graph / 'metadata.trig'
    path.write_text('<urn:g> { _:item <urn:name> "Blue" . <urn:owner> <urn:owns> _:item . }')
    snapshot = ScopedSnapshot(tmp_path, AccessScope.all())
    path.write_text('<urn:g> { <urn:owner> <urn:owns> [ <urn:name> "Blue" ] . }')
    snapshot.verify()
    path.write_text('<urn:g> { _:a <urn:name> "Blue" . <urn:owner> <urn:owns> _:b . }')
    with pytest.raises(ValueError, match='Inputs changed during evaluation'):
        snapshot.verify()
    path.write_text('<urn:g> { <urn:owner> <urn:owns> [ <urn:name> "Green" ] . }')
    with pytest.raises(ValueError, match='Inputs changed during evaluation'):
        snapshot.verify()


def test_canonicalization_is_limited_to_the_granted_view(answer_data):
    root = answer_data.root
    scope = answer_data.explanation.scope(
        answer_data.explanation.note, answer_data.explanation.source
    )
    before = load_view(root, scope).signature
    (root / 'graph/unrelated.trig').write_text('<urn:hidden> { [] <urn:name> "Unrelated" . }')
    assert load_view(root, scope).signature == before


def test_snapshot_preserves_links_across_graphs(tmp_path):
    graph = tmp_path / 'graph'
    graph.mkdir()
    path = graph / 'shared.trig'
    path.write_text(
        '<urn:first> { _:a <urn:role> "Reviewer" . } <urn:second> { _:a <urn:name> "Lee" . }'
    )
    snapshot = ScopedSnapshot(tmp_path, AccessScope.all())
    path.write_text(
        '<urn:second> { _:b <urn:name> "Lee" . } <urn:first> { _:b <urn:role> "Reviewer" . }'
    )
    snapshot.verify()
    path.write_text(
        '<urn:second> { _:b <urn:name> "Lee" . } <urn:first> { _:c <urn:role> "Reviewer" . }'
    )
    with pytest.raises(ValueError, match='Inputs changed during evaluation'):
        snapshot.verify()

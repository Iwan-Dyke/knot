"""Relationship captions belong to individual claims, including parallel edges."""

import pytest
from pyoxigraph import Literal, NamedNode, Quad, Store
from viewer_fixture import write_account_fixture

from knot.presentation.library_snapshot import build_snapshot
from knot.presentation.relationship_labels import DESCRIPTIONS, TITLE, relationship_label


def test_caption_requires_a_unique_short_literal_in_the_designated_graph():
    store = Store()
    subject = NamedNode('urn:example:one')
    for value in [Literal(' '), Literal('two\nlines'), Literal('x' * 121), subject]:
        store.clear()
        store.add(Quad(subject, NamedNode(TITLE), value, DESCRIPTIONS))
        assert relationship_label(store, subject.value) is None
    store.clear()
    store.add(Quad(subject, NamedNode(TITLE), Literal('wrong graph')))
    assert relationship_label(store, subject.value) is None
    store.add(Quad(subject, NamedNode(TITLE), Literal('records'), DESCRIPTIONS))
    assert relationship_label(store, subject.value) == 'records'
    store.add(Quad(subject, NamedNode(TITLE), Literal('reports'), DESCRIPTIONS))
    assert relationship_label(store, subject.value) is None


@pytest.mark.integration
def test_parallel_claim_keeps_predicate_and_status(tmp_path):
    write_account_fixture(tmp_path)
    (tmp_path / 'graph/descriptions.trig').write_text(
        '<urn:knot:relationship-descriptions> { <urn:assertion:first> '
        '<http://purl.org/dc/terms/title> "reports the rollout of" . }'
    )
    snapshot = build_snapshot(tmp_path)
    edges = {edge['id']: edge for edge in snapshot['relations']}
    claim = snapshot['claims']['urn:assertion:first']
    assert claim['predicate'] == 'urn:knot:vocab:reportedOutcome'
    assert claim['relationship_label'] == 'reports the rollout of'
    assert edges[claim['id']]['label'] == claim['relationship_label']
    assert edges[claim['id']]['status'] == claim['status']
    assert edges['urn:assertion:retelling']['label'] == 'reportedOutcome'


@pytest.mark.integration
def test_navigation_caption_is_revision_specific_and_keeps_reason(tmp_path):
    from knot.writing.notes import create_note, save_note

    target = create_note(tmp_path, 'A meeting')
    nav = {
        'themes': [],
        'links': [{'note': target['note'], 'reason': 'Follow the postponed agenda item.'}],
        'declarations': [],
    }
    source = create_note(tmp_path, 'Agenda', navigation=nav)
    graph = tmp_path / 'graph'
    graph.mkdir(exist_ok=True)
    (graph / 'captions.trig').write_text(
        f'{DESCRIPTIONS} {{ <{source["revision"]}:link:0> <{TITLE}> "sets the agenda for" . }}'
    )
    (edge,) = build_snapshot(tmp_path)['relations']
    assert edge['label'] == 'sets the agenda for'
    assert edge['kind'] == 'link'
    assert edge['reason'] == nav['links'][0]['reason']
    save_note(tmp_path, source['note'], 'Revised agenda', expected=source['revision'])
    (current,) = build_snapshot(tmp_path)['relations']
    assert current['label'] == 'links to'


def test_legacy_view_shows_caption_without_changing_relationship_id():
    from pyvis.network import Network

    from knot.presentation.visualise import add_note_navigation

    store = Store()
    store.add(Quad(NamedNode('urn:rev:a:link:0'), NamedNode(TITLE), Literal('cites'), DESCRIPTIONS))
    notes = {
        name: {
            'title': name,
            'body': 'Sample body.',
            'revision': 'urn:rev:' + name,
            'kind': None,
            'entities': [],
            'navigation': {
                'themes': [],
                'links': [{'note': 'b', 'reason': 'Check the record.'}] if name == 'a' else [],
            },
        }
        for name in ['a', 'b']
    }
    network, plain = Network(directed=True), Network(directed=True)
    payload = {'notes': notes, 'entities': {}}
    add_note_navigation(network, payload, {}, store=store)
    add_note_navigation(plain, payload, {})
    assert network.edges[0]['id'] == plain.edges[0]['id']
    assert network.edges[0]['label'] == 'cites'
    assert plain.edges[0]['label'] == 'links to'


@pytest.mark.integration
def test_association_caption_needs_current_revision_and_existing_target(tmp_path):
    from retrieval_fixture import SEED, WORK, make_fixture

    from knot.writing.notes import create_note, save_note

    make_fixture(tmp_path)
    saved = create_note(tmp_path, 'Observed an exercise.', entities=[SEED])
    (tmp_path / 'graph/descriptions.trig').write_text(
        f"""
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        {DESCRIPTIONS} {{
           [ a rdf:Statement ; rdf:predicate <urn:knot:vocab:associatedEntity> ;
              rdf:subject <{saved['revision']}> ; rdf:object <{SEED}> ;
              <{TITLE}> "records an exercise for" ] .
           [ a rdf:Statement ; rdf:predicate <urn:knot:vocab:associatedEntity> ;
              rdf:subject <{saved['revision']}> ; rdf:object <{WORK}> ;
              <{TITLE}> "should never appear" ] .
        }}
        """
    )

    def associations():
        return [
            (edge['to'], edge['label'])
            for edge in build_snapshot(tmp_path)['relations']
            if edge['kind'] == 'association'
        ]

    assert associations() == [(SEED, 'records an exercise for')]
    save_note(tmp_path, saved['note'], 'A different note.', expected=saved['revision'])
    assert associations() == [(SEED, 'about')]


def test_conflicting_and_malformed_association_labels_are_ignored():
    from pyoxigraph import RdfFormat

    from knot.presentation.relationship_labels import association_labels

    store = Store()
    store.load(
        input=f"""
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        {DESCRIPTIONS} {{
            [ a rdf:Statement ; rdf:predicate <urn:knot:vocab:associatedEntity> ;
              rdf:subject <urn:rev:a> ; rdf:object <urn:item:one> ;
              <{TITLE}> "discusses", "describes" ] .
            [ a rdf:Statement ; rdf:predicate <urn:knot:vocab:associatedEntity> ;
              rdf:subject <urn:rev:b>, <urn:rev:c> ; rdf:object <urn:item:one> ;
              <{TITLE}> "discusses" ] .
        }}
        """,
        format=RdfFormat.TRIG,
    )
    assert association_labels(store) == {}

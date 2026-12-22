"""Caption checks are read-only and match an edge by destination across revisions."""

import pytest

from knot.diagnostics.quality import audit
from knot.presentation.relationship_labels import DESCRIPTIONS, TITLE
from knot.writing.notes import create_note, save_note


def _gaps(report):
    return [w for w in report['warnings'] if w['code'] == 'note_caption_lapsed']


@pytest.mark.integration
def test_missing_caption_requires_a_previously_captioned_destination(tmp_path):
    first, second, third = [create_note(tmp_path, name) for name in ('Red', 'Blue', 'Green')]

    def navigation(*notes):
        return {
            'themes': [],
            'links': [{'note': n['note'], 'reason': 'Compare samples.'} for n in notes],
            'declarations': [],
        }

    original = create_note(tmp_path, 'List', navigation=navigation(first, second))
    report = audit(tmp_path)
    assert report['errors'] == [] and not _gaps(report)
    assert report['counts']['current_note_links'] == 2
    assert report['counts']['captioned_note_links'] == 0
    graph = tmp_path / 'graph'
    graph.mkdir(exist_ok=True)
    captions = graph / 'captions.trig'
    captions.write_text(
        f'{DESCRIPTIONS} {{ <{original["revision"]}:link:0> <{TITLE}> "compares with" . }}'
    )
    changed = save_note(
        tmp_path,
        original['note'],
        'Reordered list',
        navigation=navigation(third, first),
        expected=original['revision'],
    )
    # Another edit should not hide the outstanding review.
    head = save_note(tmp_path, original['note'], 'Current list', expected=changed['revision'])
    report = audit(tmp_path)
    assert report['errors'] == []
    (gap,) = _gaps(report)
    assert (gap['record'], gap['kind'], gap['target']) == (head['revision'], 'link', first['note'])
    assert gap['priority'] == 'editorial'
    assert report['counts']['captioned_note_links'] == 0
    captions.write_text(
        captions.read_text()
        + f'\n{DESCRIPTIONS} {{ <{head["revision"]}:link:1> <{TITLE}> "contrasts with" . }}'
    )
    report = audit(tmp_path)
    assert not _gaps(report)
    assert report['counts']['captioned_note_links'] == 1


@pytest.mark.integration
def test_lapsed_association_caption_counts_declarations_and_ignores_unrelated_statements(tmp_path):
    entity = 'urn:knot:entity:201385c0-889f-49b1-bb30-ae4f5d32d5c4'
    declaration = {'id': entity, 'type': 'Tool', 'label': 'Mixer', 'quote': 'Mixer', 'offset': 0}
    nav = {'themes': [], 'links': [], 'declarations': [declaration]}
    old = create_note(tmp_path, 'Mixer test', navigation=nav)
    graph = tmp_path / 'graph'
    graph.mkdir(exist_ok=True)
    captions = graph / 'captions.trig'
    captions.write_text(
        f"""
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        {DESCRIPTIONS} {{
           [ a rdf:Statement ; rdf:predicate <urn:knot:vocab:associatedEntity> ;
              rdf:subject <{old['revision']}> ; rdf:object <{entity}> ;
              <{TITLE}> "describes" ] .
        }}
        """
    )
    report = audit(tmp_path)
    assert report['errors'] == [] and not _gaps(report)
    assert report['counts']['current_note_associations'] == 1
    assert report['counts']['captioned_note_associations'] == 1
    head = save_note(tmp_path, old['note'], 'Mixer test results', expected=old['revision'])
    captions.write_text(
        captions.read_text()
        + captions.read_text()
        .replace(old['revision'], head['revision'])
        .replace(entity, 'urn:other')
    )
    before = captions.read_bytes()
    report = audit(tmp_path)
    assert report['errors'] == []
    (gap,) = _gaps(report)
    assert (gap['record'], gap['kind'], gap['target']) == (head['revision'], 'association', entity)
    assert report['counts']['captioned_note_associations'] == 0
    assert captions.read_bytes() == before

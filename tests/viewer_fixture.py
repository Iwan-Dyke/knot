"""Synthetic offline page for the optional Playwright interaction checks."""

from __future__ import annotations

import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from pyvis.network import Network

from knot.graph.rdf import DERIVED, RDF_TYPE, VOCAB, Dataset
from knot.presentation.visualise import add_claim, add_themes, write_view
from knot.shared.storage import digest


def write_account_fixture(root: str | Path) -> list[dict[str, Any]]:
    """Use the real catalogue/export path in unit and optional browser checks."""
    root = Path(root)
    for directory in ('graph', 'sources', 'curation'):
        (root / directory).mkdir(parents=True)
    data, pins = Dataset(), []
    for name, quote in (
        ('first', 'Alex reported 18 events in the Orion rollout.'),
        ('retelling', 'Alex reported 18 events in the Orion rollout.'),
        ('count', '18 pipelines were reported; overlap with Orion events is unresolved.'),
    ):
        aid = 'urn:assertion:' + name
        body = f'# {name}\n{quote}\n'
        sha = digest(body.encode())
        revision, evidence = 'urn:revision:' + sha, aid + ':evidence'
        snapshot = f'sources/{name}.txt'
        (root / snapshot).write_text(body)
        literal = name == 'count'
        data.add(
            'urn:outcome:orion' if literal else 'urn:person:alex',
            VOCAB + ('pipelineCount' if literal else 'reportedOutcome'),
            18 if literal else 'urn:outcome:orion',
            literal=literal,
            graph=aid,
        )
        data.add(aid, RDF_TYPE, VOCAB + 'Assertion')
        for key, value in (
            ('reviewStatus', 'Unreviewed' if literal else 'Accepted'),
            ('lifecycle', 'Active'),
            ('origin', 'Explicit'),
        ):
            data.add(aid, VOCAB + key, VOCAB + value)
        for key, value in (
            ('subjectLabel', 'Orion rollout outcome' if literal else 'Alex'),
            ('objectLabel', '18' if literal else 'Orion rollout outcome'),
            ('rationale', 'Reported measurements retain their units and attribution.'),
        ):
            data.add(aid, VOCAB + key, value, literal=True)
        data.add(aid, DERIVED, evidence)
        data.add(evidence, VOCAB + 'revision', revision)
        data.add(evidence, VOCAB + 'quote', quote, literal=True)
        data.add(evidence, VOCAB + 'characterOffset', body.index(quote), literal=True)
        data.add(revision, VOCAB + 'snapshotPath', snapshot, literal=True)
        data.add(revision, VOCAB + 'sha256', sha, literal=True)
        pins.append(
            dict(
                revision=revision,
                sha256=sha,
                text_sha256=sha,
                quote=body,
                character_offset=0,
                start_line=1,
            )
        )
    (root / 'graph/claims.trig').write_text(data.text())
    groups = [
        dict(
            id='orion-retelling',
            relationship='RepeatedAccount',
            qualification='A retelling is not independent corroboration. '
            '<img src=x onerror="window.accountInjected=true">',
            reviewer='Reviewer </script><script>window.accountInjected=true</script>',
            assertions=['urn:assertion:first', 'urn:assertion:retelling'],
            sources=pins[:2],
        ),
        dict(
            id='orion-counts',
            relationship='OverlapUnresolved',
            qualification='Events and pipelines may overlap; do not add their counts.',
            reviewer='Test reviewer',
            assertions=['urn:assertion:first', 'urn:assertion:count'],
            sources=[pins[0], pins[2]],
        ),
    ]
    (root / 'curation/evidence-accounts.json').write_text(
        json.dumps(dict(schema_version=1, groups=groups))
    )
    return groups


class Resources(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.external: list[str | None] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for key, value in attrs:
            if tag in ('script', 'link') and key in ('src', 'href'):
                self.external.append(value)


def write_note_fixture(path: Path) -> None:
    from knot.presentation.visualise import main
    from knot.writing.notes import create_note

    root = path.parent / 'note-data'
    entity = 'urn:knot:entity:00000000-0000-4000-8000-000000000001'
    target = create_note(
        root,
        'Citizen developer foundations remain an open question.',
        title='Citizen developer foundations',
        author='Owner',
        kind='Question',
        navigation={
            'themes': [],
            'links': [],
            'declarations': [
                {
                    'id': entity,
                    'label': 'Citizen developer foundations',
                    'type': 'Concept',
                    'quote': 'Citizen developer foundations',
                    'offset': 0,
                }
            ],
        },
    )
    create_note(
        root,
        'Small modules help me review AI coding.\n</script><script>window.injected=true</script>',
        title='AI coding reflection',
        author='Owner',
        kind='Thought',
        navigation={
            'themes': [],
            'declarations': [],
            'links': [
                {'note': target['note'], 'reason': 'Suggests practical foundations, not proof.'}
            ],
        },
    )
    create_note(root, 'An idea without links.', title='Unlinked thought', author='Owner')
    main(
        [
            '--graph',
            str(root / 'graph'),
            '--output',
            str(path),
            '--visual-theme',
            'matrix',
        ]
    )


def write_fixture(path: Path, *, visual_theme: str = 'matrix') -> None:
    network = Network(directed=True, cdn_resources='in_line')
    entities = {
        'a': ('Alex', ['Person']),
        'b': ('Shared name', ['Project']),
        'c': ('Shared name', ['Project', 'Concept']),
        'd': ('Untyped', ['Entity']),
    }
    records = []
    for aid, source, target, themes, status, origin, kind in [
        ('ab', 'a', 'b', ['learning'], 'Accepted', 'Explicit', 'Observation'),
        ('bc', 'b', 'c', ['delivery'], 'Unreviewed', 'Inferred', 'Question'),
        ('ac', 'a', 'c', [], 'Accepted', 'Explicit', 'Observation'),
        ('cd', 'c', 'd', ['learning', 'delivery'], 'Accepted', 'Explicit', 'Question'),
    ]:
        theme_details = [
            {'id': t, 'label': t.title(), 'status': 'Accepted' if aid == 'ab' else 'Unreviewed'}
            for t in themes
        ]
        add_claim(
            network,
            {
                'id': aid,
                'source': source,
                'target': target,
                'subject': entities[source][0],
                'object': entities[target][0],
                'source_types': entities[source][1],
                'target_types': entities[target][1],
                'relation': 'relatedTo',
                'status': status,
                'origin': origin,
                'kind': kind,
                'theme_ids': themes,
                'theme_details': theme_details,
                'themes': '; '.join(t['label'] + ' [' + t['status'] + ']' for t in theme_details),
                'quote': '<img src=x onerror="window.injected=true">\n'
                '</script><script>window.injected=true</script>',
                'snapshot': 'sources/synthetic.txt',
                'rationale': 'A qualified synthetic account, not a personal claim.',
            },
        )
        records.append(
            {
                'id': aid,
                'subject': {'id': source},
                'object': {'id': target},
                'themes': theme_details,
            }
        )
    add_claim(
        network,
        {
            'id': 'count',
            'source': 'b',
            'subject': 'Shared name',
            'target': 'literal:count',
            'object': '18',
            'literal': True,
            'literal_value': '18',
            'object_datatype': 'http://www.w3.org/2001/XMLSchema#integer',
            'relation': 'eventCount',
            'status': 'Unreviewed',
            'origin': 'Explicit',
            'kind': 'Observation',
            'theme_ids': ['delivery'],
            'quote': 'Eighteen events were reported.',
            'snapshot': 'sources/count.txt',
        },
    )
    network.get_node('b')['aliases'] = ['Historical project heading']
    add_themes(network, records)
    note: dict[str, Any] = {
        'id': 'note:plan',
        'revision': 'revision:plan',
        'title': 'Recovery remains a plan',
        'author': 'Codex',
        'kind': 'Observation',
        'body': 'Recovery is planned. Completion is not established.\n\n'
        '<img src=x onerror="window.injected=true">\n'
        '</script><script>window.injected=true</script>',
        'method': 'faithful_restatement',
        'qualification': 'No completed recovery established.',
        'sources': [
            {
                'title': 'Original capture',
                'author': 'Owner',
                'revision': 'revision:original',
                'quote': 'Please record that recovery remains planned.',
                'text_path': 'sources/original.txt',
                'start_line': 1,
            }
        ],
    }
    other = {
        **note,
        'id': 'note:review',
        'title': 'Review the plan',
        'body': 'A review is proposed.',
    }
    write_view(
        network,
        path,
        visual_theme=visual_theme,
        notes={
            'notes': {note['id']: note, other['id']: other},
            'entities': {'a': [note['id']], 'b': [note['id'], other['id']]},
        },
    )


if __name__ == '__main__':
    write_fixture(Path(sys.argv[1]))

"""Exercise the actual Git protocol in disposable checkouts and a local bare remote."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from knot.curating.candidates import publish_candidate
from knot.curating.provenance import source_pin
from knot.graph.knowledge import rebuild
from knot.graph.query import load_store
from knot.graph.rdf import DERIVED, VOCAB, one
from knot.reviewing.state import inspect_assertion, read_events
from knot.reviewing.writer import decide
from knot.writing.datasets import clone, initialise
from knot.writing.notes import create_note, read_note, save_note
from knot.writing.sync import refresh

pytestmark = pytest.mark.integration

A = 'urn:knot:assertion:alpha'
B = 'urn:knot:assertion:beta'


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ['git', '-C', str(root), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def configure(root: Path) -> None:
    git(root, 'config', 'user.name', 'Synthetic')
    git(root, 'config', 'user.email', 'test@example.invalid')


def commit(root: Path) -> str:
    git(root, 'add', '.')
    git(root, 'commit', '-m', 'Synthetic update')
    return git(root, 'rev-parse', 'HEAD')


def publish(root: Path, assertion: str) -> None:
    key = assertion.rsplit(':', 1)[-1]
    source = create_note(root, f'The {key} station depends on the survey feed.')
    publish_candidate(
        root,
        {
            'id': assertion,
            'subject': {'id': 'urn:station:' + key, 'label': key + ' station'},
            'predicate': VOCAB + 'dependsOn',
            'object': {'id': 'urn:service:feed', 'label': 'Survey feed'},
            'origin': 'Explicit',
            'rationale': 'The report identifies this dependency.',
            'agent': 'urn:synthetic:curator',
            'generated_at': '2026-10-01T12:00:00Z',
            'sources': [source_pin(root, source['revision'], source['body'], 0)],
        },
    )


def review(root: Path, target: str, action: str = 'accept') -> str:
    return decide(root, target, action, reviewer=root.name, reason='Read the report')['id']


class TestReconciliation:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.local = initialise(tmp_path / 'local')
        self.cloud = tmp_path / 'cloud'
        self.remote = tmp_path / 'remote.git'
        git(self.local, 'init', '-b', 'main')
        configure(self.local)
        publish(self.local, A)
        publish(self.local, B)
        self.note = create_note(self.local, 'Draft')
        rebuild(self.local)
        self.base = commit(self.local)
        git(tmp_path, 'init', '--bare', '-b', 'main', str(self.remote))
        git(self.local, 'remote', 'add', 'origin', str(self.remote))
        git(self.local, 'push', '-u', 'origin', 'main')
        git(tmp_path, 'clone', str(self.remote), str(self.cloud))
        configure(self.cloud)
        self.first = review(self.local, A)
        self.left = commit(self.local)

    def send(self):
        self.right = commit(self.cloud)
        git(self.cloud, 'push')

    def unchanged(self):
        assert git(self.local, 'rev-parse', 'HEAD') == self.left
        assert not git(self.local, 'status', '--porcelain')
        assert not (self.local / '.git/MERGE_HEAD').exists()
        assert git(self.remote, 'rev-parse', 'HEAD') == self.right

    def test_two_decisions_new_curation_and_revision_retain_exact_history(self, capsys):
        other = review(self.cloud, B, 'reject')
        new = 'urn:knot:assertion:gamma'
        publish(self.cloud, new)
        saved = save_note(self.cloud, self.note['note'], 'Updated', expected=self.note['revision'])
        rebuild(self.cloud)
        self.send()
        originals = {
            p.name: p.read_bytes()
            for root in (self.local, self.cloud)
            for p in (root / 'reviews/events').glob('*.trig')
        }
        with pytest.raises(ValueError, match='Refresh failed'):
            refresh(self.local)
        self.unchanged()
        capsys.readouterr()
        refresh(self.local, plan=True)
        plan = json.loads(capsys.readouterr().out)
        assert plan['local'] == self.left and plan['upstream'] == self.right
        assert plan['base'] == self.base and plan['targets'] == sorted([A, B])
        self.unchanged()
        refresh(self.local, reconcile=(self.left, self.right))
        assert git(self.local, 'log', '-1', '--format=%P') == f'{self.left} {self.right}'
        assert not git(self.local, 'status', '--porcelain')
        assert git(self.remote, 'rev-parse', 'HEAD') == self.right
        assert {
            p.name: p.read_bytes() for p in (self.local / 'reviews/events').glob('*.trig')
        } == originals
        chain = read_events(self.local)
        assert {event['id'] for event in chain} == {self.first, other}
        store = load_store(self.local / 'graph', history=True)
        assert inspect_assertion(store, A)['status'] == 'Accepted'
        assert inspect_assertion(store, B)['status'] == 'Rejected'
        assert inspect_assertion(store, new)['status'] == 'Unreviewed'
        assert read_note(self.local, self.note['note'])['revision'] == saved['revision']
        assert (
            read_note(self.local, self.note['note'], revision=self.note['revision'])['body']
            == 'Draft'
        )
        for token in (self.first, other):
            with pytest.raises(ValueError, match='Review state changed'):
                decide(self.local, new, 'accept', reviewer='Owner', reason='Test', expected=token)
        review(self.local, new)
        assert len(read_events(self.local)) == 3

    def test_remote_curation_alone_needs_no_ordering_receipt(self):
        publish(self.cloud, 'urn:knot:assertion:gamma')
        self.send()
        refresh(self.local, reconcile=(self.left, self.right))
        assert [e['id'] for e in read_events(self.local)] == [self.first]
        assert not (self.local / 'reviews/joins').exists()

    def test_review_token_for_one_target_cannot_authorise_another(self):
        token = inspect_assertion(load_store(self.cloud / 'graph', history=True), A)['latest_event']
        with pytest.raises(ValueError, match='Review state changed'):
            decide(self.cloud, B, 'accept', reviewer='Owner', reason='Inspected A', expected=token)
        assert not read_events(self.cloud)

    @pytest.mark.parametrize('action', ['accept', 'reject'])
    def test_same_target_requires_explicit_resolution(self, action):
        review(self.cloud, A, action)
        self.send()
        for options in ({'plan': True}, {'reconcile': (self.left, self.right)}):
            with pytest.raises(ValueError, match='same assertion'):
                refresh(self.local, **options)
            self.unchanged()

    @pytest.mark.parametrize(
        'change', ['file', 'assertion', 'rewrite', 'outside', 'link', 'accept', 'registry']
    )
    def test_cannot_replace_evidence_or_publish_unreviewed_consent(self, change):
        path = self.cloud / 'graph/additions.trig'
        if change == 'file':
            next((self.cloud / 'sources').rglob('note.txt')).write_text('Edited')
        if change == 'assertion':
            path.write_text(path.read_text().replace('station', 'replacement'))
        if change == 'rewrite':
            event = review(self.cloud, B)
            self.send()
            (self.cloud / 'reviews/events' / (event.rsplit(':', 1)[-1] + '.trig')).write_text(
                'modified'
            )
        if change == 'outside':
            (self.cloud / 'app.py').write_text('unrelated')
        if change == 'link':
            (self.cloud / 'sources/redirect').symlink_to('../graph')
        if change == 'accept':
            before = path.read_text()
            publish(self.cloud, 'urn:knot:assertion:gamma')
            path.write_text(
                before + path.read_text()[len(before) :].replace('Unreviewed', 'Accepted')
            )
        if change == 'registry':
            registry = self.cloud / 'notes/registry.json'
            data = json.loads(registry.read_text())
            for key in ('history', 'notes'):
                del data[key][self.note['note']]
            registry.write_text(json.dumps(data))
        self.send()
        with pytest.raises(ValueError, match='Refresh failed'):
            refresh(self.local, reconcile=(self.left, self.right))
        self.unchanged()

    @pytest.mark.parametrize('changed', ['local', 'upstream', 'worktree'])
    def test_stale_plan_never_moves_either_tip(self, changed):
        review(self.cloud, B)
        self.send()
        refresh(self.local, plan=True)
        tips = self.left, self.right
        if changed == 'worktree':
            (self.local / 'scratch').write_text('Unsaved')
            with pytest.raises(ValueError, match='uncommitted'):
                refresh(self.local, reconcile=tips)
            assert (self.local / 'scratch').read_text() == 'Unsaved'
            assert git(self.local, 'rev-parse', 'HEAD') == self.left
            return
        if changed == 'local':
            review(self.local, B)
            self.left = commit(self.local)
        else:
            create_note(self.cloud, 'Subsequent changes')
            self.send()
        with pytest.raises(ValueError, match='stale'):
            refresh(self.local, reconcile=tips)
        self.unchanged()

    def correction(self, *, accepted=False, pins=None):
        return decide(
            self.cloud,
            B,
            'correct',
            reviewer='Other reviewer',
            reason='Narrow the claim',
            accept_replacement=accepted,
            replacement={
                'additional_sources': pins or [],
                'subject': 'urn:station:beta',
                'predicate': VOCAB + 'dependsOn',
                'object': 'urn:service:daily',
                'subject_label': 'beta station',
                'object_label': 'Daily feed',
                'rationale': 'Specify the daily feed.',
            },
        )

    def test_correction_retains_old_evidence_and_needs_its_own_review(self):
        corrected = self.correction()
        self.send()
        refresh(self.local, reconcile=(self.left, self.right))
        store = load_store(self.local / 'graph', history=True)
        old = inspect_assertion(store, B)
        new = inspect_assertion(store, corrected['replacement_id'])
        assert old['lifecycle'] == 'Superseded'
        assert new['status'] == 'Unreviewed'
        assert old['evidence'] == new['evidence']
        assert {e['id'] for e in read_events(self.local)} == {self.first, corrected['id']}

    @pytest.mark.parametrize('value', ['false', 1, None])
    def test_only_a_boolean_can_authorise_a_replacement(self, value):
        with pytest.raises(ValueError, match='boolean'):
            self.correction(accepted=value)
        assert not read_events(self.cloud)

    @pytest.mark.parametrize('change', ['metadata', 'typed-action', 'time'])
    def test_direct_load_cannot_apply_a_malformed_review(self, change):
        event = next((self.local / 'reviews/events').glob('*.trig'))
        raw = event.read_text()
        if change == 'metadata':
            raw += f'<urn:knot:metadata> {{ <{B}> <{VOCAB}unrelated> "injected" . }}'
        elif change == 'typed-action':
            raw = raw.replace('"accept"', '"accept"@en')
        else:
            raw = raw.replace(read_events(self.local)[0]['time'], 'invalid timestamp')
        assert raw != event.read_text()
        event.write_text(raw)
        with pytest.raises(ValueError, match='review'):
            load_store(self.local / 'graph', history=True)

    def test_forward_cannot_accept_a_correction_using_a_changed_locator(self):
        git(self.local, 'push')
        refresh(self.cloud)
        store = load_store(self.cloud / 'graph', history=True)
        source = inspect_assertion(store, A)['evidence'][0]
        revision = one(store, source['id'], VOCAB + 'revision').value
        change = self.correction(
            accepted=True, pins=[source_pin(self.cloud, revision, source['quote'], 0)]
        )
        event = self.cloud / 'reviews/events' / (change['id'].rsplit(':', 1)[1] + '.trig')
        raw = event.read_text()
        marker = f'<{VOCAB}characterOffset> "0"'
        assert marker in raw
        event.write_text(raw.replace(marker, f'<{VOCAB}characterOffset> "7"'))
        self.send()
        with pytest.raises(ValueError, match='Locator'):
            refresh(self.local)
        self.unchanged()

    def test_explicit_replacement_decision_with_added_context_survives_both_paths(self):
        store = load_store(self.cloud / 'graph', history=True)
        source = inspect_assertion(store, A)['evidence'][0]
        revision = one(store, source['id'], VOCAB + 'revision').value
        pin = source_pin(self.cloud, revision, source['quote'], 0)
        change = self.correction(accepted=True, pins=[pin])
        event = next((self.cloud / 'reviews/events').glob('*.trig'))
        original = event.read_bytes()
        self.send()
        refresh(self.local, reconcile=(self.left, self.right))
        git(self.local, 'push')
        refresh(self.cloud)
        for root in (self.local, self.cloud):
            assert (root / 'reviews/events' / event.name).read_bytes() == original
            store = load_store(root / 'graph', history=True)
            revised = inspect_assertion(store, change['replacement_id'])
            assert revised['status'] == 'Accepted'
            assert {pin['id'] for pin in revised['evidence']} == {
                one(store, B, DERIVED).value,
                change['id'] + ':evidence:0',
            }

    @pytest.mark.parametrize('forward', [False, True])
    @pytest.mark.parametrize(
        'altered', ['identity', 'scope', 'evidence', 'supersedes', 'extra-triple', 'lifecycle']
    )
    def test_correction_cannot_change_identity_scope_or_replace_evidence(self, altered, forward):
        if forward:
            git(self.local, 'push')
            refresh(self.cloud)
        change = self.correction(accepted=True)
        event = self.cloud / 'reviews/events' / (change['id'].rsplit(':', 1)[1] + '.trig')
        replacement = change['replacement_id']
        record = event.read_text()
        if altered == 'evidence':
            store = load_store(self.cloud / 'graph', history=True)
            record = record.replace(one(store, B, DERIVED).value, one(store, A, DERIVED).value)
        elif altered == 'supersedes':
            record = record.replace(f'<{VOCAB}supersedes> <{B}>', f'<{VOCAB}supersedes> <{A}>')
        elif altered == 'extra-triple':
            record += f'<{replacement}> {{ <urn:a> <{VOCAB}supports> <urn:b> . }}\n'
        elif altered == 'lifecycle':
            record = record.replace(f'<{VOCAB}Active>', f'<{VOCAB}Superseded>')
        else:
            extra = (
                f'<{VOCAB}sourceEntity> <urn:station:alpha> ; <{VOCAB}entity> <urn:station:beta>'
                if altered == 'identity'
                else f'<{VOCAB}recordKind> <{VOCAB}FrameworkDefinition>'
            )
            record += f'<urn:knot:metadata> {{ <{replacement}> {extra} . }}\n'
        assert record != event.read_text()
        event.write_text(record)
        self.send()
        options = [{}] if forward else [{'plan': True}, {'reconcile': (self.left, self.right)}]
        for request in options:
            with pytest.raises(ValueError, match='correction|invalid_domain_triple'):
                refresh(self.local, **request)
            self.unchanged()

    @pytest.mark.parametrize('side', ['local', 'cloud'])
    def test_tip_changes_during_expensive_validation(self, side, monkeypatch):
        from knot.writing.git import Git

        review(self.cloud, B)
        self.send()
        prepare = Git.merge_commit

        def advance(repo, *args):
            result = prepare(repo, *args)
            create_note(getattr(self, side), 'Intervening change')
            if side == 'local':
                self.left = commit(self.local)
            else:
                self.send()
            return result

        monkeypatch.setattr(Git, 'merge_commit', advance)
        with pytest.raises(ValueError, match='stale'):
            refresh(self.local, reconcile=(self.left, self.right))
        self.unchanged()

    def test_new_approval_does_not_hide_an_unrelated_metadata_edit(self):
        publish(self.cloud, 'urn:knot:assertion:gamma')
        path = self.cloud / 'graph/additions.trig'
        with path.open('a') as stream:
            stream.write(f'<urn:knot:metadata> {{ <{B}> <{VOCAB}extra> "edited" . }}\n')
        self.send()
        with pytest.raises(ValueError, match='existing|metadata'):
            refresh(self.local, reconcile=(self.left, self.right))
        self.unchanged()

    @pytest.mark.parametrize(
        'change', ['accepted', 'other-graph', 'rewrite', 'missing-body', 'wrong-body']
    )
    def test_fast_forward_must_preserve_candidate_and_note_evidence(self, change):
        git(self.local, 'push')
        refresh(self.cloud)
        path = self.cloud / 'graph/additions.trig'
        before = path.read_bytes()
        if change in {'accepted', 'other-graph'}:
            publish(self.cloud, 'urn:knot:assertion:gamma')
            delta = path.read_bytes()[len(before) :]
            assert b'Unreviewed' in delta
            if change == 'other-graph':
                path.write_bytes(before)
                path = self.cloud / 'graph/supplement.trig'
                before = b''
            path.write_bytes(before + delta.replace(b'Unreviewed', b'Accepted'))
        elif change == 'rewrite':
            assert b'beta station' in before
            path.write_bytes(before.replace(b'beta station', b'other station'))
        else:
            revision = save_note(
                self.cloud, self.note['note'], 'Missing middle', expected=self.note['revision']
            )
            save_note(self.cloud, self.note['note'], 'Latest', expected=revision['revision'])
            body = self.cloud / revision['body_path']
            if change == 'missing-body':
                body.unlink()
            else:
                body.write_bytes(b'wrong content')
        self.send()
        with pytest.raises(ValueError, match='Refresh failed'):
            refresh(self.local)
        self.unchanged()
        assert read_note(self.local, self.note['note'])['body'] == 'Draft'

    def test_a_fast_forward_cannot_reassign_an_accepted_endpoint_without_a_catalogue(self):
        git(self.local, 'push')
        refresh(self.cloud)
        (self.cloud / 'graph/supplement.trig').write_text(
            f'<urn:knot:metadata> {{ <urn:proposal> <{VOCAB}sourceEntity> <urn:station:alpha>; '
            f'<{VOCAB}entity> <urn:station:beta>; <{VOCAB}reviewStatus> <{VOCAB}Accepted> . }}'
        )
        self.send()
        with pytest.raises(ValueError, match='identity catalogue'):
            refresh(self.local)
        self.unchanged()
        assert (
            'urn:station:alpha'
            in inspect_assertion(load_store(self.local / 'graph'), A)['triples'][0]
        )

    def test_a_fast_forward_cannot_hide_a_legacy_accepted_assertion(self, tmp_path):
        path = self.local / 'graph/additions.trig'
        before = path.read_bytes()
        publish(self.local, 'urn:knot:assertion:legacy')
        legacy = self.local / 'graph/import.trig'
        legacy.write_bytes(path.read_bytes()[len(before) :].replace(b'Unreviewed', b'Accepted'))
        path.write_bytes(before)
        old = commit(self.local)
        peer = clone(str(self.local), tmp_path / 'reader')
        legacy.write_bytes(legacy.read_bytes().replace(b'Active', b'Superseded'))
        commit(self.local)
        with pytest.raises(ValueError, match='review decision'):
            refresh(peer)
        assert git(peer, 'rev-parse', 'HEAD') == old

    def test_fast_forward_preserves_unindexed_native_history(self):
        registry = self.local / 'notes/registry.json'
        data = json.loads(registry.read_bytes())
        registry.write_text(json.dumps({'schema_version': 1, 'notes': data['notes']}))
        commit(self.local)
        git(self.local, 'push')
        refresh(self.cloud)
        decision = review(self.cloud, B)
        self.send()
        refresh(self.local)
        assert read_events(self.local)[-1]['id'] == decision
        assert read_note(self.local, self.note['note'])['body'] == 'Draft'

    @pytest.mark.parametrize('joined', [False, True])
    def test_legacy_data_root_does_not_merge_application_files(self, tmp_path, joined):
        root = tmp_path / 'legacy'
        data = initialise(root / 'data')
        git(root, 'init', '-b', 'main')
        configure(root)
        publish(data, A)
        publish(data, B)
        (root / 'app').write_bytes(b'original')
        commit(root)
        remote = tmp_path / 'legacy.git'
        git(root, 'init', '-b', 'main', '--bare', str(remote))
        git(root, 'remote', 'add', 'origin', str(remote))
        git(root, 'push', '-u', 'origin', 'main')
        clone = tmp_path / 'peer'
        git(root, 'clone', str(remote), str(clone))
        configure(clone)
        review(clone / 'data', A)
        right = commit(clone)
        git(clone, 'push')
        if joined:
            review(data, B, 'reject')
        else:
            saved = create_note(data, 'Unrelated note')
        left = commit(root)
        refresh(data, reconcile=(left, right))
        assert git(root, 'status', '--porcelain') == ''
        if joined:
            git(root, 'push')
            refresh(clone / 'data')
            assert len(read_events(clone / 'data')) == 2
        else:
            assert read_note(data, saved['note'])['body'] == 'Unrelated note'
            assert read_events(data)[0]['target'] == A
        assert (root / 'app').read_bytes() == b'original'

    def test_cli_and_repeated_joins_preserve_common_history(self, capsys):
        from knot.interfaces.note_cli import main

        command = ['--data-root', str(self.local), 'refresh']
        second = review(self.cloud, B)
        self.send()
        main([*command, '--plan'])
        plan = json.loads(capsys.readouterr().out)
        main([*command, '--reconcile', plan['local'], plan['upstream']])
        git(self.local, 'push')
        refresh(self.cloud)
        common = read_events(self.cloud)
        assert {e['id'] for e in common} == {self.first, second}
        old = review(self.local, A, 'reject')
        latest = review(self.local, A)
        self.left = commit(self.local)
        other = review(self.cloud, B, 'reject')
        self.send()
        refresh(self.local, reconcile=(self.left, self.right))
        events = read_events(self.local)
        ids = [e['id'] for e in events]
        assert ids[:2] == [e['id'] for e in common]
        assert ids.index(latest) == ids.index(old) + 1
        assert other in ids and len(ids) == 5
        assert len(list((self.local / 'reviews/joins').glob('*.json'))) == 2
        assert (
            inspect_assertion(load_store(self.local / 'graph', history=True), B)['status']
            == 'Rejected'
        )

    def test_join_cannot_hide_a_concurrent_conflict_in_an_apparent_later_event(self, monkeypatch):
        from uuid import UUID

        from knot.reviewing import writer
        from knot.reviewing.state import join_receipt

        # Ensure B sorts after the local review. Cloud also rejected A before
        # seeing our acceptance, but the proposed receipt omits that last event.
        with monkeypatch.context() as guard:
            guard.setattr(writer, 'uuid4', lambda: UUID(int=2**128 - 1))
            other = review(self.cloud, B)
        review(self.cloud, A, 'reject')
        commit(self.cloud)
        git(self.cloud, 'fetch', str(self.local), 'main')
        git(self.cloud, 'merge', '--no-ff', '--no-commit', 'FETCH_HEAD')
        receipt, raw = join_receipt(self.cloud, [self.first], [other])
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_bytes(raw)
        self.send()
        destination = self.local.parent / 'new-checkout'
        with pytest.raises(ValueError, match='join'):
            clone(str(self.remote), destination)
        assert not destination.exists()
        with pytest.raises(ValueError, match='join'):
            refresh(self.local)
        self.unchanged()

    def test_valid_join_followed_by_a_later_decision_is_fast_forwardable(self):
        review(self.cloud, B)
        self.send()
        refresh(self.local, reconcile=(self.left, self.right))
        review(self.local, A, 'reject')
        commit(self.local)
        git(self.local, 'push')
        refresh(self.cloud)
        new = clone(str(self.remote), self.local.parent / 'new-checkout')
        assert len(read_events(new)) == 3
        assert [e['id'] for e in read_events(self.local)] == [
            e['id'] for e in read_events(self.cloud)
        ]
        assert (
            inspect_assertion(load_store(self.cloud / 'graph', history=True), A)['status']
            == 'Rejected'
        )

    def test_verified_common_event_is_never_rewritten_in_a_divergent_merge(self):
        git(self.local, 'push')
        refresh(self.cloud)
        review(self.local, B)
        self.left = commit(self.local)
        path = next((self.cloud / 'reviews/events').glob('*.trig'))
        path.write_bytes(path.read_bytes().replace(b'local', b'other'))
        self.send()
        with pytest.raises(ValueError, match='reviews/events'):
            refresh(self.local, reconcile=(self.left, self.right))
        self.unchanged()

    @pytest.mark.parametrize(
        'change', ['fork', 'evidence', 'rewind', 'drop', 'missing-manifest', 'false-history']
    )
    def test_fast_forward_rejects_invalid_history_before_checkout(self, change):
        # An ordinary Git merge can leave a perfectly fast-forwardable tree
        # with two predecessors competing for the same review position.
        review(self.cloud, B)
        fork = next((self.cloud / 'reviews/events').glob('*.trig'))
        event = fork.read_bytes()
        fork.unlink()
        registry = self.local / 'notes/registry.json'
        previous = registry.read_bytes()
        save_note(self.local, self.note['note'], 'New head', expected=self.note['revision'])
        self.left = commit(self.local)
        git(self.local, 'push')
        refresh(self.cloud)
        incoming = self.cloud / 'notes/registry.json'
        if change == 'fork':
            fork.write_bytes(event)
        elif change == 'evidence':
            path = self.cloud / 'graph/additions.trig'
            text = path.read_text()
            path.write_text(text.replace('alpha station', 'another station'))
        elif change == 'rewind':
            incoming.write_bytes(previous)
        elif change in ('missing-manifest', 'false-history'):
            note = self.note['note']
            data = json.loads(incoming.read_bytes())
            if change == 'false-history':
                # Keep the real head and insert an invented middle revision.
                data['history'][note].append('urn:knot:note-revision:' + '1' * 64)
            updated = save_note(self.cloud, note, 'Later', expected=data['notes'][note])
            data['history'][note].append(updated['revision'])
            data['notes'][note] = updated['revision']
            incoming.write_text(json.dumps(data))
            if change == 'missing-manifest':
                path = (
                    self.cloud
                    / 'notes/revisions'
                    / (updated['revision'].rsplit(':', 1)[-1] + '.json')
                )
                path.unlink()
        else:
            incoming.unlink()
        self.send()
        with pytest.raises(ValueError, match='Refresh failed'):
            refresh(self.local)
        self.unchanged()
        assert read_note(self.local, self.note['note'])['body'] == 'New head'
        assert [e['id'] for e in read_events(self.local)] == [self.first]

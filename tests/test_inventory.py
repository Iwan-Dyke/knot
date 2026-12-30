from __future__ import annotations

import json
from zipfile import ZipFile, ZipInfo

import pytest

from knot.inventory import build_inventory


class TestInventory:
    @pytest.fixture(autouse=True)
    def prepare(self, tmp_path):
        self.root = tmp_path
        (self.root / 'sources').mkdir()

    def archive(self, name, entries):
        path = self.root / 'sources' / name
        with ZipFile(path, 'w') as archive:
            for member, content in entries:
                archive.writestr(member, content)
        return path

    def test_duplicates_revisions_and_idempotency(self):
        self.archive('weeknotes.zip', [('weeknotes/a.org', 'same'), ('weeknotes/b.org', 'old')])
        self.archive('g7.zip', [('g7/weeknotes/a.org', 'same'), ('g7/weeknotes/b.org', 'new')])
        first = build_inventory(self.root)
        assert first['summary']['files'] == 4
        assert first['summary']['unique_contents'] == 3
        assert first['summary']['duplicate_occurrences'] == 1
        assert first['summary']['documents_with_multiple_revisions'] == 1
        assert first == build_inventory(self.root)
        for entry in first['entries']:
            assert entry['migration_status'] == 'pending'
            assert (self.root / entry['snapshot']).is_file()

    def test_unsafe_members_are_recorded_without_extraction(self):
        link = ZipInfo('links.org')
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        self.archive(
            'bad.zip', [('../escape.org', 'bad'), (link, '/etc/passwd'), ('safe.org', 'safe')]
        )
        result = build_inventory(self.root)
        assert result['summary']['errors'] == 2
        assert not (self.root / 'escape.org').exists()
        assert len(result['entries']) == 3
        assert json.loads((self.root / 'migration/inventory.json').read_text()) == result

    def test_collection_budget_stays_spent_across_archives_after_an_error(self):
        self.archive('a.zip', [('fits.org', '12345')])
        self.archive('b.zip', [('too-much.org', 'ab'), ('last.org', 'c')])
        result = build_inventory(self.root, max_total_bytes=6)
        first, overflow, last = result['entries']
        assert (self.root / first['snapshot']).read_bytes() == b'12345'
        for entry in (overflow, last):
            assert entry['error'] == 'archive collection exceeds total size limit'
            assert 'snapshot' not in entry

    def test_size_limit_and_corrupted_existing_snapshot(self):
        self.archive('one.zip', [('one.org', 'hello')])
        rejected = build_inventory(self.root, max_member_bytes=4)
        assert rejected['summary']['errors'] == 1
        good = build_inventory(self.root)
        (self.root / good['entries'][0]['snapshot']).write_text('tampered')
        result = build_inventory(self.root)
        assert result['summary']['errors'] == 1
        assert 'hash' in result['entries'][0]['error']

    def test_directory_and_unsupported_extension_are_accounted_for(self):
        self.archive('other.zip', [('folder/', ''), ('folder/file.pdf', b'%PDF-data')])
        result = build_inventory(self.root)
        assert result['summary']['members'] == 2
        assert result['summary']['files'] == 1
        assert result['entries'][0]['status'] == 'directory'
        assert result['entries'][1]['extension'] == '.pdf'

    def test_retired_archive_preserves_occurrences_and_accepts_new_sources(self):
        archive = self.archive('old.zip', [('folder/', ''), ('folder/note.org', 'same')])
        retired = build_inventory(self.root)
        retired['archives'][0]['retired'] = True
        ledger = self.root / 'migration/inventory.json'
        ledger.write_text(json.dumps(retired))
        archive.unlink()
        assert build_inventory(self.root) == retired
        self.archive('new.zip', [('new.org', 'same')])
        result = build_inventory(self.root)
        assert result['summary']['archives'] == 2
        assert result['summary']['verified_files'] == 2
        assert result['summary']['duplicate_occurrences'] == 1
        assert result == build_inventory(self.root)

    def test_missing_archive_does_not_erase_inventory(self):
        archive = self.archive('one.zip', [('one.org', 'hello')])
        build_inventory(self.root)
        ledger = self.root / 'migration/inventory.json'
        original = ledger.read_bytes()
        archive.unlink()
        with pytest.raises(ValueError, match='Archive missing'):
            build_inventory(self.root)
        assert ledger.read_bytes() == original

    def test_retired_archive_requires_intact_snapshots(self, subtests):
        archive = self.archive('one.zip', [('one.org', 'hello')])
        retired = build_inventory(self.root)
        retired['archives'][0]['retired'] = True
        ledger = self.root / 'migration/inventory.json'
        ledger.write_text(json.dumps(retired))
        original = ledger.read_bytes()
        archive.unlink()
        snapshot = self.root / retired['entries'][0]['snapshot']
        for content in ('tampered', None):
            with subtests.test(content=content):
                if content is None:
                    snapshot.unlink()
                else:
                    snapshot.write_text(content)
                with pytest.raises(ValueError, match='Snapshot'):
                    build_inventory(self.root)
                assert ledger.read_bytes() == original

    def test_retirement_does_not_skip_verification_of_a_present_archive(self):
        archive = self.archive('one.zip', [('one.org', 'hello')])
        retired = build_inventory(self.root)
        retired['archives'][0]['retired'] = True
        ledger = self.root / 'migration/inventory.json'
        ledger.write_text(json.dumps(retired))
        assert build_inventory(self.root) == retired
        original = ledger.read_bytes()
        archive.write_bytes(b'changed')
        with pytest.raises(ValueError, match='Retired archive changed'):
            build_inventory(self.root)
        assert ledger.read_bytes() == original

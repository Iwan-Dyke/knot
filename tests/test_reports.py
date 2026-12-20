"""Compare report identities independently of file access and graph loading."""

from __future__ import annotations

from copy import deepcopy

from knot.diagnostics.reports import compare_reports


class TestFindingIdentity:
    def test_severity_change_resolves_the_warning_and_reports_the_error(self):
        finding = {'code': 'example', 'record': 'urn:record:example', 'detail': 'Check the record.'}
        baseline = {'errors': [], 'warnings': [finding], 'ruleset_version': '1'}
        current = {'errors': [finding], 'warnings': [], 'ruleset_version': '2'}
        before = deepcopy((baseline, current))

        delta = compare_reports(current, baseline)

        assert delta['same_ruleset'] is False
        assert delta['counts'] == {
            'new': {'errors': 1, 'warnings': 0},
            'resolved': {'errors': 0, 'warnings': 1},
            'persisting': {'errors': 0, 'warnings': 0},
        }
        assert delta['new']['errors'] != delta['resolved']['warnings']
        assert (baseline, current) == before

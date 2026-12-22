"""Assign stable finding identities and compare the results of two audits."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Protocol

from knot.shared.storage import digest

type Finding = dict[str, Any]
type Counts = dict[str, Any]
type Report = dict[str, Any]


class Reporter(Protocol):
    """A pass can report a finding without owning the report or its counters."""

    def __call__(
        self, severity: str, code: str, record: str, detail: object, **extra: object
    ) -> None: ...


READ_ERRORS = (ValueError, OSError, SyntaxError, TypeError, KeyError)
REPORT_VERSION = 1
RULESET_VERSION = 'continuous-curation-v2'


def _classification(severity: str, code: str) -> tuple[str, str]:
    if severity == 'errors':
        return 'integrity', 'repair'
    if code in {'label_collision', 'low_quality_entity_name'}:
        return 'historical_labels', 'informational'
    if code == 'missing_generation_date':
        return 'metadata_completeness', 'informational'
    if code in {'shared_source_bytes', 'repeated_source_span'}:
        return 'source_dependence', 'review'
    if code in {
        'conversational_note',
        'missing_derivation',
        'unsupported_curated_association',
        'note_caption_lapsed',
    }:
        return 'note_curation', 'editorial'
    if code in {
        'decision_subject_needs_review',
        'actor_subject_needs_review',
        'decision_about_subject_needs_review',
        'relationship_object_type_needs_review',
        'self_relationship_needs_review',
        'claim_qualification_needs_review',
        'literal_entity_relation',
    }:
        return 'relationship_semantics', 'review'
    if code in {'duplicate_identity_bindings', 'current_name_collision'}:
        return 'identity_candidates', 'review'
    return 'entity_description', 'editorial'


def _finding_id(finding: Finding, severity: str) -> str:
    identity = {
        key: value
        for key, value in finding.items()
        if key not in {'id', 'detail', 'priority', 'category'}
    }
    # Older reports used detail as the actual alias value for this one rule.
    if finding['code'] == 'low_quality_entity_name':
        identity.setdefault('label', finding['detail'])
    identity['severity'] = severity
    return 'urn:knot:quality:' + digest(
        json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()
    )


def _diagnostics(result: Report) -> Report:
    priorities: Counter[str] = Counter()
    categories: Counter[str] = Counter()
    for severity in ('errors', 'warnings'):
        for finding in result[severity]:
            finding['category'], finding['priority'] = _classification(severity, finding['code'])
            finding['id'] = _finding_id(finding, severity)
            priorities[finding['priority']] += 1
            categories[finding['category']] += 1
    result['schema_version'] = REPORT_VERSION
    result['ruleset_version'] = RULESET_VERSION
    result['counts']['findings_by_priority'] = dict(sorted(priorities.items()))
    result['counts']['findings_by_category'] = dict(sorted(categories.items()))
    return result


def compare_reports(current: Report, baseline: Report) -> Report:
    """Compare diagnostics, without suppressing findings or deciding their meaning."""

    def index(report: Report) -> dict[str, set[str]]:
        if (
            not isinstance(report, dict)
            or report.get('schema_version', REPORT_VERSION) != REPORT_VERSION
        ):
            raise ValueError('Unsupported quality report schema version')
        indexed = {}
        for severity in ('errors', 'warnings'):
            findings = report.get(severity)
            if not isinstance(findings, list):
                raise ValueError('Quality baseline requires errors and warnings lists')
            if any(
                not isinstance(finding, dict)
                or any(
                    not isinstance(finding.get(key), str) for key in ('code', 'record', 'detail')
                )
                for finding in findings
            ):
                raise ValueError('Invalid quality baseline finding')
            indexed[severity] = {_finding_id(finding, severity) for finding in findings}
        return indexed

    now, before = index(current), index(baseline)
    result: Report = {
        'baseline_schema_version': baseline.get('schema_version'),
        'baseline_ruleset_version': baseline.get('ruleset_version'),
        'same_ruleset': current.get('ruleset_version') == baseline.get('ruleset_version')
        and current.get('ruleset_version') is not None,
        'interpretation': 'Finding changes are diagnostics, not proof of data improvement or '
        'degradation; compare rule versions and original records.',
        'counts': {},
    }
    for state in ('new', 'resolved', 'persisting'):
        result[state] = {}
        for severity in ('errors', 'warnings'):
            ids = {
                'new': now[severity] - before[severity],
                'resolved': before[severity] - now[severity],
                'persisting': now[severity] & before[severity],
            }[state]
            result[state][severity] = sorted(ids)
        result['counts'][state] = {key: len(ids) for key, ids in result[state].items()}
    return result

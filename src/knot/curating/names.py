"""Editorial checks shared by candidate previews and graph diagnostics."""

from __future__ import annotations

import re
import unicodedata

GENERIC_NAMES = {'result', 'update', 'meeting', 'question', 'action', 'notes', 'untitled'}
NUMERIC_NAME = re.compile(r'[+-]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?')
CONTEXT_NAME = re.compile(
    r'^(?:built|reviewed|completed|delivered|implemented|selected|improved|resolved|'
    r'achieved|updated|suitable candidate selected|successfully|the team|this|that|it)(?:\W|$)',
    re.IGNORECASE,
)


def normalise_name(label: str) -> str:
    return ' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', label).casefold()))


def name_issues(label: str) -> dict[str, str]:
    """Conservative review prompts, not rules for rejecting natural language or identity."""
    issues = {}
    normalised = normalise_name(label)
    if NUMERIC_NAME.fullmatch(label.strip()):
        issues['numeric_entity_name'] = (
            'Numeric-only referent: confirm whether this is a title/identifier or an attribute value'
        )
    if normalised in GENERIC_NAMES | {'team', 'project', 'work', 'outcome', 'event', 'activity'}:
        issues['generic_entity_name'] = 'Name lacks a distinguishing subject or scope'
    if CONTEXT_NAME.search(label.strip()):
        issues['context_dependent_entity_name'] = (
            'Claim-like or deictic phrase: identify its subject, activity or reported outcome'
        )
    words = normalised.split()
    if len(words) >= 20 or (
        len(words) >= 10
        and (
            label.rstrip().endswith(('.', '!', '?'))
            or re.search(r'\b(is|are|was|were|has|have|will|should|can|could)\b', normalised)
        )
    ):
        issues['sentence_like_entity'] = (
            'Sentence-like name: consider a note/assertion or a concise referent name'
        )
    if len(re.split(r'\s*[;|]\s*|\s+/\s+', label)) >= 3:
        issues['compound_entity_candidate'] = (
            'Several listed subjects may be independent referents; inspect granularity without splitting automatically'
        )
    return issues


def name_warnings(label: str) -> list[dict[str, str]]:
    """Shared editorial prompts; a name cannot establish a referent's identity."""
    return [
        {'code': code, 'detail': detail, 'label': label}
        for code, detail in name_issues(label).items()
    ]

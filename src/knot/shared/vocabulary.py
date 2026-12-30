"""Shared knowledge kinds, entity types and IRI names."""

from __future__ import annotations

KINDS = {
    'Unspecified',
    'Statement',
    'Observation',
    'Thought',
    'Idea',
    'Hypothesis',
    'Question',
    'Assessment',
    'Definition',
}

TYPES = {
    'Entity',
    'Person',
    'Project',
    'Document',
    'Event',
    'Decision',
    'Action',
    'Task',
    'Outcome',
    'Concept',
    'Capability',
    'Book',
    'Framework',
    'RoleGrade',
    'Group',
    'Tool',
}


# Task typing is projected from a verified Action-backed task record. Writing
# the new type directly would break earlier native manifest readers.
DECLARABLE_TYPES = TYPES - {'Task'}


def local_name(iri: str) -> str:
    return iri.rsplit('#', 1)[-1].rsplit('/', 1)[-1].rsplit(':', 1)[-1]

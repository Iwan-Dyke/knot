"""Structural and lexical checks shared by candidate creation and immutable review replay."""

from __future__ import annotations

import re

from pyoxigraph import Literal, NamedNode

from knot.graph.rdf import VOCAB

# A domain triple is not arbitrary ontology metadata or a navigation annotation.
# New relations require an ontology decision and an explicit addition here.
DOMAIN_PREDICATES = frozenset(
    'workedOn contributedTo resultedIn supports demonstrates dependsOn relatedTo '
    'documentedIn occurredOn reportedOutcome produced selected madeDecision decisionAbout '
    'proposed implemented enabled developed mentored hasMember eventCount used '
    'attributedByAuthorTo hasCompetency hasCriterion requires'.split()
)
RELATIONSHIP_IRIS = frozenset(VOCAB + name for name in DOMAIN_PREDICATES) | {
    'http://www.w3.org/2004/02/skos/core#definition'
}


def validate_relationship(subject: object, predicate: object, obj: object) -> None:
    """Reject unsupported structure/vocabulary, never missing or uncertain domain types."""
    if not isinstance(subject, NamedNode) or not isinstance(predicate, NamedNode):
        raise ValueError('Assertion subject and predicate must be named IRIs')
    if predicate.value not in RELATIONSHIP_IRIS:
        raise ValueError(f'Unsupported assertion predicate: {predicate.value}')
    if not isinstance(obj, (NamedNode, Literal)):
        raise ValueError('Assertion object must be a named IRI or an RDF literal')
    if isinstance(obj, Literal):
        patterns = {
            'http://www.w3.org/2001/XMLSchema#integer': r'[+-]?[0-9]+',
            'http://www.w3.org/2001/XMLSchema#decimal': r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)',
            'http://www.w3.org/2001/XMLSchema#boolean': r'(?:true|false|0|1)',
        }
        pattern = patterns.get(obj.datatype.value)
        if pattern and not re.fullmatch(pattern, obj.value.strip(' \t\r\n')):
            raise ValueError(f'Invalid lexical value for {obj.datatype.value}')

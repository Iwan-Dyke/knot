"""Optional, edge-specific wording for offline views only."""

from pyoxigraph import Literal, NamedNode, Store

from knot.graph.rdf import RDF_TYPE, VOCAB, values

DESCRIPTIONS = NamedNode('urn:knot:relationship-descriptions')
TITLE = 'http://purl.org/dc/terms/title'
RDF = RDF_TYPE.removesuffix('type')


def _caption(value: object) -> str | None:
    if not isinstance(value, Literal):
        return None
    text = value.value.strip()
    if not text or len(text) > 120 or not text.isprintable():
        return None
    return text


def relationship_label(store: Store, resource: str) -> str | None:
    """Ignore ambiguous or malformed captions. Never modify the assertion."""
    labels = values(store, resource, TITLE, DESCRIPTIONS)
    return _caption(labels[0]) if len(labels) == 1 else None


def note_link_label(store: Store, revision: str, index: int) -> str:
    """Read the same link resource that project_navigation creates for this revision."""
    return relationship_label(store, f'{revision}:link:{index}') or 'links to'


def association_labels(store: Store) -> dict[tuple[str, str], str]:
    """A saved association has no link ID. Match its exact revision and target.

    The reified statement is presentation metadata. Callers iterate the actual
    saved associations, so a caption cannot add an edge or follow a stale save.
    """
    captions: dict[tuple[str, str], str | None] = {}
    for row in store.query(
        f"""
        PREFIX rdf: <{RDF}>
        SELECT ?revision ?target ?label WHERE {{
          GRAPH {DESCRIPTIONS} {{
            ?description a rdf:Statement ; rdf:predicate <{VOCAB}associatedEntity> ;
              rdf:subject ?revision ; rdf:object ?target ; <{TITLE}> ?label .
            FILTER NOT EXISTS {{
              ?description ?p ?one, ?other .
              VALUES ?p {{ rdf:predicate rdf:subject rdf:object }}
              FILTER (!sameTerm(?one, ?other))
            }}
          }}
        }}
        """
    ):
        revision, target, label = row
        if isinstance(revision, NamedNode) and isinstance(target, NamedNode):
            key = (revision.value, target.value)
            captions[key] = None if key in captions else _caption(label)
    return {key: value for key, value in captions.items() if value}

"""Read-only, bounded retrieval of existing source-backed assertion paths."""

from __future__ import annotations

from knot.retrieval_engine.context import _labels as _labels
from knot.retrieval_engine.context import _prepare as _prepare
from knot.retrieval_engine.context import lookup as lookup
from knot.retrieval_engine.evidence import _Evidence as _Evidence
from knot.retrieval_engine.graph import _include_assertion as _include_assertion
from knot.retrieval_engine.graph import _iri as _iri
from knot.retrieval_engine.graph import _retrieve as _retrieve
from knot.retrieval_engine.policy import DOMAIN as DOMAIN
from knot.retrieval_engine.policy import FRAMEWORK as FRAMEWORK
from knot.retrieval_engine.policy import GENERIC as GENERIC
from knot.retrieval_engine.policy import Policy as Policy
from knot.retrieval_engine.response import Envelope as Envelope
from knot.retrieval_engine.response import _coalesce as _coalesce
from knot.retrieval_engine.response import _envelope as _envelope
from knot.retrieval_engine.response import _measure as _measure
from knot.retrieval_engine.response import _prune as _prune
from knot.retrieval_engine.response import _quotation as _quotation
from knot.retrieval_engine.response import _resize as _resize
from knot.retrieval_engine.response import serialise as serialise
from knot.retrieval_engine.routing import retrieve as retrieve


def main() -> None:
    from knot.retrieval_engine.cli import main as run

    return run()


if __name__ == '__main__':
    main()

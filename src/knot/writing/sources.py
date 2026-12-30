"""Preserve the native source module and its legacy alias for existing callers."""

import sys

from knot.graph import note_sources as _implementation

sys.modules[__name__] = _implementation

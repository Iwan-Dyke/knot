"""Historical imports for terminal prompts now shared by the owner workflows."""

from knot.writing.console import ask as _ask
from knot.writing.console import choose as _choose
from knot.writing.console import evidence as _evidence
from knot.writing.console import required as _required
from knot.writing.console import wizard as _wizard

__all__ = ['_ask', '_wizard', '_choose', '_required', '_evidence']

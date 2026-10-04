"""Purelane: keep a document's own instructions, remove the ones an attacker planted."""

from importlib.metadata import version

__version__: str = version("purelane")

from purelane.sanitize import RuleScorer, Sanitizer, SanitizeResult, SegmentScore

__all__ = ["RuleScorer", "SanitizeResult", "Sanitizer", "SegmentScore", "__version__"]

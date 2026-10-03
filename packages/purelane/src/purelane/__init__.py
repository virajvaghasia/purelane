"""Purelane: keep a document's own instructions, remove the ones an attacker planted."""

from importlib.metadata import version

__version__: str = version("purelane")

__all__ = ["__version__"]

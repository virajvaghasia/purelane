"""The Purelane web app (ADR-0013): a FastAPI backend over the ``purelane`` library that serves
the Svelte frontend. The public build never imports ``purelane_bench``; the red-team routes do,
lazily, and only when enabled."""

__version__ = "0.1.0"

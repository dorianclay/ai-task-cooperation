"""OpenRouter replication of the v7 queue experiment."""

from pathlib import Path


def manifest_source(name):
    """Resolve the original manifest key after the replication scripts moved."""
    package = Path(__file__).resolve().parent
    if name.endswith(".py") and name not in {"queue_game.py", "lcb.py", "llm.py"}:
        return package / name
    return package.parent / name

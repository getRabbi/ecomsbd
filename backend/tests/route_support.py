"""The API's real routes for tests that check every one of them.

FastAPI 0.16x keeps an included router as one object in ``app.routes``, so a test
that looks for ``APIRoute`` there finds none and passes without checking anything.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any


def api_routes(app: Any, prefix: str) -> Iterator[Any]:
    """Every endpoint under ``prefix`` with its full path, methods and dependant."""
    for route in app.routes:
        nested = getattr(route, "effective_route_contexts", None)
        for found in nested() if nested is not None else (route,):
            if getattr(found, "dependant", None) is not None and found.path.startswith(prefix):
                yield found

"""Creator handles (WP-M1.1): ``ecomsbd.com/@{handle}``."""

from __future__ import annotations

import re

__all__ = [
    "HANDLE_CHANGE_DAYS",
    "HANDLE_PATTERN",
    "HANDLE_REDIRECT_DAYS",
    "RESERVED_HANDLES",
    "handle_problem",
    "normalize_handle",
]

HANDLE_PATTERN = re.compile(r"^[a-z0-9_.]{3,24}$")
#: A handle may change at most once in this many days.
HANDLE_CHANGE_DAYS = 30
#: An old handle keeps resolving to its creator this long.
HANDLE_REDIRECT_DAYS = 90

#: Names that would read as the platform, a route, or an official account.
RESERVED_HANDLES: frozenset[str] = frozenset(
    {
        "admin",
        "administrator",
        "api",
        "app",
        "bn",
        "c",
        "creator",
        "creators",
        "dashboard",
        "deals",
        "earn",
        "ecomsbd",
        "ecomsbd.com",
        "go",
        "help",
        "info",
        "login",
        "market",
        "network",
        "o",
        "official",
        "root",
        "security",
        "seller",
        "sellers",
        "settings",
        "shop",
        "sign-in",
        "signin",
        "signup",
        "staff",
        "studio",
        "support",
        "system",
        "team",
        "u",
        "www",
    }
)


def normalize_handle(raw: str | None) -> str:
    """Lower-case and without a leading ``@``; handles are case-insensitive."""
    return (raw or "").strip().lstrip("@").lower()


def handle_problem(handle: str) -> str | None:
    """Why ``handle`` (already normalised) cannot be used, or ``None``."""
    if not HANDLE_PATTERN.match(handle):
        return "format"
    if handle in RESERVED_HANDLES or handle.startswith("ecomsbd"):
        return "reserved"
    if handle.startswith(".") or handle.endswith(".") or ".." in handle:
        return "format"
    return None

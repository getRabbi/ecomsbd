"""V6 names never collide with what already runs (operator rule, 2026-12-08).

V3.3's SMS campaigns own ``/v1/campaigns``, ``messaging_campaigns`` and web
``/campaigns``; V6's paid creator work is ``hire_campaigns`` everywhere.
"""

from __future__ import annotations

import re
from collections import Counter
from importlib.util import find_spec
from pathlib import Path

import app.models  # noqa: F401  (registers every table)
from app.core.config import Settings
from app.db.base import Base
from app.main import create_app
from tests.route_support import api_routes

VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
WEB_APP = Path(__file__).resolve().parents[2] / "apps" / "web" / "app" / "(app)"


def _created(*, v6: bool) -> set[str]:
    """Tables created by the V6 migrations (``a6xxxx``) or by all the older ones."""
    names: set[str] = set()
    for path in VERSIONS.glob("*.py"):
        if bool(re.search(r"_a6\d{4}_", path.name)) is v6:
            names |= set(
                re.findall(r"create_table\(\s*[\"'](\w+)[\"']", path.read_text(encoding="utf-8"))
            )
    return names


def test_no_v6_table_takes_an_existing_name() -> None:
    old, new = _created(v6=False), _created(v6=True)
    assert "messaging_campaigns" in old and "hire_campaigns" in new
    assert old & new == set()
    # The two lists are complete, so a table the pattern cannot read fails here.
    assert old | new == set(Base.metadata.tables)


def test_v6_tables_do_not_use_the_sms_campaign_words() -> None:
    assert [t for t in _created(v6=True) if t.startswith(("campaign", "messaging"))] == []


def test_every_mapped_class_name_is_used_once() -> None:
    names = Counter(m.class_.__name__ for m in Base.registry.mappers)
    assert [name for name, count in names.items() if count > 1] == []


def test_every_route_is_served_by_one_module(settings: Settings) -> None:
    owners: dict[tuple[str, str], set[str]] = {}
    for route in api_routes(create_app(settings), settings.api_v1_prefix):
        # ``{id}`` and ``{campaign_id}`` are the same path to a client.
        path = re.sub(r"\{[^}]*\}", "{}", route.path.removeprefix(settings.api_v1_prefix))
        for method in route.methods:
            owners.setdefault((method, path), set()).add(route.endpoint.__module__)
    assert {key: value for key, value in owners.items() if len(value) > 1} == {}
    sms = {m for (_, path), ms in owners.items() if path.startswith("/campaigns") for m in ms}
    hire = {m for (_, path), ms in owners.items() if path.startswith("/hire/") for m in ms}
    assert sms == {"app.api.v1.campaigns"}
    assert hire and all(m.startswith("app.api.v1.hire") for m in hire)


def test_packages_and_web_folders_keep_the_two_apart() -> None:
    assert find_spec("app.campaigns") is None
    assert find_spec("app.hire_campaigns") is not None
    # The Workstation's ``campaigns`` is the SMS screen; V6's are the seller's
    # ``creators/campaigns`` (network-first P1 put each app in a route group).
    page = (WEB_APP / "(workstation)" / "campaigns" / "page.tsx").read_text(encoding="utf-8")
    assert "/hire/" not in page
    # Seller final (D1): their list is a part of Work; one job post keeps its own page.
    assert (WEB_APP / "(seller)" / "creators" / "campaigns" / "[id]" / "page.tsx").is_file()

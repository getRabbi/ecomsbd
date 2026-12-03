"""Migration helpers for row level security and party tables (V5, ADR 0007).

Every migration since ``a39001`` repeated the same block for a new table:
revoke all privileges from the client roles Supabase exposes (``anon``,
``authenticated``, plus ``PUBLIC``) and enable row level security. The
application connects as the owner, which RLS without a policy does not restrict,
so the block shuts the database's own REST surface out and nothing else.
:func:`protect_tables` is that block (the ``a48001`` pattern), once.

:func:`party_columns` gives a party table (``PartyOwned``) its two columns with
the same types, foreign keys and indexes the model mixin declares, so the
migration and the model cannot drift.

Use from a migration::

    from app.db.rls import party_columns, protect_tables

    op.create_table("market_contracts", sa.Column("id", GUID, primary_key=True),
                    *party_columns(), ...)
    protect_tables(["market_contracts"])
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any

import sqlalchemy as sa

from app.db.types import GUID

__all__ = ["CLIENT_ROLES", "party_columns", "protect_tables", "rls_statements"]

#: Roles Supabase grants on new tables, when they exist in the database.
CLIENT_ROLES = ("anon", "authenticated")

_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def rls_statements(tables: Iterable[str], roles: Sequence[str]) -> list[str]:
    """The SQL :func:`protect_tables` runs, for these tables and existing roles.

    Table and role names are interpolated into DDL, so each must be a plain
    lower-case identifier; anything else is refused rather than quoted.
    """
    names = list(tables)
    for name in (*names, *roles):
        if not _IDENTIFIER.match(name):
            raise ValueError(f"not a plain identifier: {name!r}")
    grantees = ", ".join(["PUBLIC", *[f'"{role}"' for role in roles]])
    statements: list[str] = []
    for table in names:
        statements.append(f"REVOKE ALL ON TABLE public.{table} FROM {grantees}")
        statements.append(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
    return statements


def protect_tables(tables: Iterable[str]) -> None:
    """Revoke client-role grants and enable RLS. PostgreSQL only; no-op on SQLite."""
    from alembic import op

    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    roles = (
        bind.execute(
            sa.text("SELECT rolname FROM pg_roles WHERE rolname IN :roles").bindparams(
                sa.bindparam("roles", expanding=True)
            ),
            {"roles": list(CLIENT_ROLES)},
        )
        .scalars()
        .all()
    )
    for statement in rls_statements(tables, sorted(roles)):
        op.execute(statement)


def party_columns() -> list[sa.Column[Any]]:
    """``seller_tenant_id`` and ``creator_tenant_id`` as ``PartyOwned`` declares them."""
    return [
        sa.Column(
            name,
            GUID,
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
        for name in ("seller_tenant_id", "creator_tenant_id")
    ]

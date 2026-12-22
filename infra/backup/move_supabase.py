"""Move the database and the sign-in accounts from one Supabase project to another.

    python infra/backup/move_supabase.py dump|restore|revoke|auth|verify|reset

Runbook: docs/runbooks/SUPABASE_MOVE.md. Read from the environment, never printed:

    OLD_DATABASE_URL, NEW_DATABASE_URL   session pooler, port 5432
    OLD_SUPABASE_URL, NEW_SUPABASE_URL   the project origins, to cross-check the refs
    PG_BIN                               folder of pg_dump / pg_restore (same major or newer)
    MOVE_DIR                             git-ignored folder for the dumps and the manifest
    SECOND_BACKUP_FOLDER                 optional: the dumps are copied there too

OLD is only ever read, in one READ ONLY transaction whose snapshot the dump shares, so
the checksums describe exactly the rows that were dumped. Every step that writes calls
``target()`` first: it refuses unless the target is NEW and is not OLD.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import asyncpg

ROOT = Path(__file__).resolve().parents[2]
AUTH_TABLES = ("users", "identities")  # in this order: identities point at users
CLOSED_ROLES = ("anon", "authenticated")
LOOPBACK = {"127.0.0.1", "localhost"}


class Refused(SystemExit):
    """Stop. The message never carries a value from the environment."""


@dataclass(frozen=True)
class Project:
    name: str
    host: str
    port: int
    user: str
    password: str
    database: str
    ref: str

    @property
    def local(self) -> bool:
        return self.host in LOOPBACK

    def libpq(self) -> tuple[str, dict[str, str]]:
        """A connection string without the password, and the environment that has it."""
        ssl = "disable" if self.local else "require"
        dsn = f"host={self.host} port={self.port} user={self.user} dbname={self.database}"
        return f"{dsn} sslmode={ssl}", {**os.environ, "PGPASSWORD": self.password}

    async def connect(self) -> asyncpg.Connection:
        return await asyncpg.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=self.database,
            ssl=False if self.local else "require",
            statement_cache_size=0,
            timeout=30,
            command_timeout=300,
        )


def project(name: str) -> Project:
    raw = os.environ.get(f"{name}_DATABASE_URL", "")
    parts = urlsplit(raw)
    if not parts.hostname or not parts.username:
        raise Refused(f"{name}_DATABASE_URL is missing or not a URL")
    user = unquote(parts.username)
    ref = user.partition(".")[2]
    if parts.port != 5432 and parts.hostname not in LOOPBACK:
        raise Refused(f"{name}_DATABASE_URL must be the session pooler, port 5432")
    if parts.hostname not in LOOPBACK:
        if not re.fullmatch(r"[a-z]{20}", ref):
            raise Refused(f"{name}_DATABASE_URL has no project ref in its user name")
        origin = urlsplit(os.environ.get(f"{name}_SUPABASE_URL", "")).hostname or ""
        if origin != f"{ref}.supabase.co":
            raise Refused(f"{name}_DATABASE_URL and {name}_SUPABASE_URL name different projects")
    return Project(
        name=name,
        host=parts.hostname,
        port=parts.port or 5432,
        user=user,
        password=unquote(parts.password or ""),
        database=parts.path.lstrip("/") or "postgres",
        ref=ref,
    )


def target() -> Project:
    """The only way to get something to write to."""
    old, new = project("OLD"), project("NEW")
    same_place = (new.host, new.port, new.user, new.database) == (
        old.host,
        old.port,
        old.user,
        old.database,
    )
    if same_place or (new.ref and new.ref == old.ref):
        raise Refused("the target is the OLD project: nothing was written")
    return new


def folder() -> Path:
    where = Path(os.environ.get("MOVE_DIR", ""))
    if not os.environ.get("MOVE_DIR") or not where.is_dir():
        raise Refused("MOVE_DIR is not a folder")
    if where.resolve().is_relative_to(ROOT):
        ignored = subprocess.run(  # noqa: S603
            ["git", "check-ignore", "-q", str(where / "x")],  # noqa: S607
            cwd=ROOT,
            check=False,
        )
        if ignored.returncode != 0:
            raise Refused("MOVE_DIR is inside the repository and not git-ignored")
    return where


def manifest() -> dict[str, Any]:
    path = folder() / "manifest.json"
    if not path.is_file():
        raise Refused("no manifest: run the dump step first")
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def run(program: str, *args: str, env: dict[str, str]) -> str:
    binary = str(Path(os.environ.get("PG_BIN", "")) / program)
    done = subprocess.run(  # noqa: S603
        [binary, *args], env=env, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if done.returncode != 0:
        # The first error line names the object. DETAIL and CONTEXT lines can carry a row.
        lines = [line for line in done.stderr.splitlines() if "error" in line.lower()]
        raise Refused(f"{program} failed ({done.returncode}): {(lines or ['no message'])[0][:300]}")
    return done.stdout


# ------------------------------------------------------------------ reading ---


async def fixed_format(conn: asyncpg.Connection) -> None:
    """Row texts must come out the same on both servers."""
    for setting in (
        "TimeZone = 'UTC'",
        "DateStyle = 'ISO, MDY'",
        "IntervalStyle = 'postgres'",
        "extra_float_digits = 1",
        "bytea_output = 'hex'",
    ):
        await conn.execute(f"SET LOCAL {setting}")


async def tables(conn: asyncpg.Connection) -> list[str]:
    rows = await conn.fetch(
        "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace "
        "AND relkind IN ('r', 'p') ORDER BY relname"
    )
    return [row[0] for row in rows]


async def contents(conn: asyncpg.Connection, names: list[str]) -> dict[str, list[Any]]:
    """``{table: [rows, md5]}``: the md5 of the sorted md5s of the row texts."""
    found: dict[str, list[Any]] = {}
    for start in range(0, len(names), 40):
        parts = [
            f"SELECT '{name}' AS name, count(*) AS n, "  # noqa: S608 - names from pg_class
            f"md5(coalesce(string_agg(h, '' ORDER BY h COLLATE \"C\"), '')) AS sum "
            f'FROM (SELECT md5(t::text) AS h FROM public."{name}" t) s'
            for name in names[start : start + 40]
        ]
        for row in await conn.fetch(" UNION ALL ".join(parts)):
            found[row["name"]] = [row["n"], row["sum"]]
    return found


SHAPE = {
    "columns": """
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
               a.attidentity::text, a.attgenerated::text, pg_get_expr(d.adbin, d.adrelid)
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
          AND a.attnum > 0 AND NOT a.attisdropped""",
    "indexes": """
        SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'""",
    "constraints": """
        SELECT c.relname, k.conname, k.contype::text, k.convalidated, pg_get_constraintdef(k.oid)
        FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid
        WHERE c.relnamespace = 'public'::regnamespace""",
    "row security": """
        SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class
        WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p')""",
    "other objects": """
        SELECT 'policy', count(*) FROM pg_policies WHERE schemaname = 'public'
        UNION ALL SELECT 'trigger', count(*) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
          WHERE c.relnamespace = 'public'::regnamespace AND NOT t.tgisinternal
        UNION ALL SELECT 'function', count(*) FROM pg_proc
          WHERE pronamespace = 'public'::regnamespace
        UNION ALL SELECT 'relation ' || relkind::text, count(*) FROM pg_class
          WHERE relnamespace = 'public'::regnamespace GROUP BY relkind""",
}


#: PostgreSQL prints the same rule differently once it was dumped and restored:
#: ``(ARRAY['A', 'B'])::text[]`` comes back as ``ARRAY['A'::text, 'B'::text]``, and
#: ``(a AND b) AND c`` as ``a AND b AND c``. Text casts and brackets are not compared;
#: names, columns, operators and values are.
REPRINTED = re.compile(r"::character varying(\(\d+\))?|::text(\[\])?|[()\s]")


def one_spelling(kind: str, row: list[Any]) -> list[Any]:
    if kind in ("indexes", "constraints"):
        return [*row[:-1], REPRINTED.sub("", row[-1])]
    return row


async def shape(conn: asyncpg.Connection) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for kind, query in SHAPE.items():
        rows = sorted(
            json.dumps(one_spelling(kind, list(row)), default=str)
            for row in await conn.fetch(query)
        )
        found[kind] = {"count": len(rows), "sum": digest("\n".join(rows).encode())}
    return found


async def accounts(conn: asyncpg.Connection, columns: dict[str, list[str]]) -> dict[str, Any]:
    """Counts, ids and checksums of the sign-in accounts. Only hashes leave the server."""
    found: dict[str, Any] = {}
    for table in AUTH_TABLES:
        listed = ", ".join(f'"{name}"' for name in columns[table])
        row = await conn.fetchrow(
            f"SELECT count(*) AS n, "  # noqa: S608 - names from the catalog
            f"md5(coalesce(string_agg(h, '' ORDER BY h COLLATE \"C\"), '')) "
            f"AS sum FROM (SELECT md5(ROW({listed})::text) AS h FROM auth.{table}) s"
        )
        found[table] = [row["n"], row["sum"]]
    found["passwords"] = await conn.fetchval(
        "SELECT md5(coalesce(string_agg(id::text || coalesce(encrypted_password, '-'), '' "
        "ORDER BY id), '')) FROM auth.users"
    )
    return found


async def user_ids(conn: asyncpg.Connection) -> list[str]:
    return [str(row[0]) for row in await conn.fetch("SELECT id FROM auth.users ORDER BY id")]


async def lost_owners(conn: asyncpg.Connection) -> int:
    """SUPABASE identities whose sign-in account does not exist."""
    count: int = await conn.fetchval(
        "SELECT count(*) FROM public.auth_identities i WHERE i.provider = 'SUPABASE' "
        "AND NOT EXISTS (SELECT 1 FROM auth.users u WHERE u.id::text = i.provider_subject)"
    )
    return count


async def open_grants(conn: asyncpg.Connection) -> int:
    """Rights of PUBLIC, anon and authenticated on anything in ``public``."""
    count: int = await conn.fetchval(
        """
        SELECT count(*) FROM (
            SELECT a.grantee FROM pg_class c, aclexplode(c.relacl) a
             WHERE c.relnamespace = 'public'::regnamespace
            UNION ALL
            SELECT a.grantee FROM pg_attribute t JOIN pg_class c ON c.oid = t.attrelid,
                   aclexplode(t.attacl) a WHERE c.relnamespace = 'public'::regnamespace
            UNION ALL
            SELECT a.grantee FROM pg_proc p,
                   aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
             WHERE p.pronamespace = 'public'::regnamespace
        ) g LEFT JOIN pg_roles r ON r.oid = g.grantee
        WHERE g.grantee = 0 OR r.rolname = ANY($1::text[])
        """,
        list(CLOSED_ROLES),
    )
    return count


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# -------------------------------------------------------------------- steps ---


async def dump() -> None:
    old, where = project("OLD"), folder()
    dsn, env = old.libpq()
    conn = await old.connect()
    try:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            snapshot = await conn.fetchval("SELECT pg_export_snapshot()")
            await fixed_format(conn)
            common = ("-Fc", "--no-owner", "--no-acl", f"--snapshot={snapshot}")
            run("pg_dump", *common, "-n", "public", "-f", str(where / "public.dump"), dsn, env=env)
            picked = [arg for name in AUTH_TABLES for arg in ("-t", f"auth.{name}")]
            auth_file = str(where / "auth.dump")
            run("pg_dump", *common, "--data-only", *picked, "-f", auth_file, dsn, env=env)
            columns = {
                table: [
                    row[0]
                    for row in await conn.fetch(
                        "SELECT column_name FROM information_schema.columns WHERE table_schema = "
                        "'auth' AND table_name = $1 AND is_generated = 'NEVER' ORDER BY 1",
                        table,
                    )
                ]
                for table in AUTH_TABLES
            }
            names = await tables(conn)
            state = {
                "source": digest(old.ref.encode())[:12],
                "taken": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "alembic": await conn.fetchval("SELECT version_num FROM public.alembic_version"),
                "tables": await contents(conn, names),
                "shape": await shape(conn),
                "auth_columns": columns,
                "auth": await accounts(conn, columns),
                "user_ids": await user_ids(conn),
                "lost_owners": await lost_owners(conn),
            }
    finally:
        await conn.close()
    (where / "manifest.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
    names = ["public.dump", "auth.dump", "manifest.json"]
    sums = "".join(f"{digest((where / name).read_bytes())}  {name}\n" for name in names)
    (where / "SHA256SUMS").write_text(sums, encoding="utf-8", newline="\n")
    second = os.environ.get("SECOND_BACKUP_FOLDER", "")
    if second:
        copy = Path(second) / f"supabase-move-{state['taken'].replace(':', '')}"
        copy.mkdir(parents=True)
        for name in [*names, "SHA256SUMS"]:
            shutil.copy2(where / name, copy / name)
            if digest((copy / name).read_bytes()) != digest((where / name).read_bytes()):
                raise Refused("the second copy differs from the first")
    rows = sum(count for count, _ in state["tables"].values())
    print(
        f"dump: {len(state['tables'])} tables, {rows} rows, {state['auth']['users'][0]} accounts, "
        f"{state['auth']['identities'][0]} identities, second copy {'yes' if second else 'NO'}"
    )


def checked_files() -> Path:
    where = folder()
    for line in (where / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        expected, name = line.split("  ")
        if digest((where / name).read_bytes()) != expected:
            raise Refused(f"{name} does not match its checksum")
    return where


async def restore() -> None:
    new, where = target(), checked_files()
    conn = await new.connect()
    try:
        if await tables(conn):
            raise Refused("NEW already has tables in public: nothing was written")
    finally:
        await conn.close()
    dsn, env = new.libpq()
    archive = str(where / "public.dump")
    # The schema exists already, and CREATE SCHEMA public would stop the restore.
    skip = re.compile(r"^\d+; \d+ \d+ (SCHEMA - public|COMMENT - SCHEMA public)( |$)")
    entries = run("pg_restore", "--list", archive, env=env).splitlines()
    kept = [line for line in entries if not skip.match(line)]
    (where / "public.list").write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")
    run(
        "pg_restore",
        "--no-owner",
        "--no-acl",
        "--single-transaction",
        "--exit-on-error",
        f"--use-list={where / 'public.list'}",
        f"--dbname={dsn}",
        archive,
        env=env,
    )
    print(f"restore: done, {len(entries) - len(kept)} schema entries left out")


async def revoke() -> None:
    conn = await target().connect()
    closed = ", ".join(("PUBLIC", *CLOSED_ROLES))
    try:
        before = await open_grants(conn)
        async with conn.transaction():
            for kind in ("TABLES", "SEQUENCES", "FUNCTIONS"):
                await conn.execute(f"REVOKE ALL ON ALL {kind} IN SCHEMA public FROM {closed}")
                # As in OLD: the tables of the next migration must not be open either.
                await conn.execute(
                    f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON {kind} "
                    f"FROM {', '.join(CLOSED_ROLES)}"
                )
        after = await open_grants(conn)
        for name in await tables(conn):
            await conn.execute(f'ANALYZE public."{name}"')
    finally:
        await conn.close()
    print(f"revoke: {before} open grants before, {after} after")
    if after:
        raise Refused("some grants are still open")


async def auth() -> None:
    new, where = target(), checked_files()
    conn = await new.connect()
    try:
        if await conn.fetchval("SELECT count(*) FROM auth.users"):
            raise Refused("NEW already has accounts: nothing was written")
    finally:
        await conn.close()
    dsn, env = new.libpq()
    archive = str(where / "auth.dump")
    entries = run("pg_restore", "--list", archive, env=env).splitlines()
    ordered = [
        line for name in AUTH_TABLES for line in entries if f" TABLE DATA auth {name} " in line
    ]
    if len(ordered) != len(AUTH_TABLES):
        raise Refused("the accounts dump does not hold exactly the two tables")
    (where / "auth.list").write_text("\n".join(ordered) + "\n", encoding="utf-8", newline="\n")
    run(
        "pg_restore",
        "--data-only",
        "--no-owner",
        "--no-acl",
        "--single-transaction",
        "--exit-on-error",
        f"--use-list={where / 'auth.list'}",
        f"--dbname={dsn}",
        archive,
        env=env,
    )
    print("auth: done")


async def verify() -> None:
    state, new = manifest(), target()
    failed: list[str] = []

    def check(name: str, passed: bool, detail: str = "") -> None:
        print(f"  {'ok  ' if passed else 'FAIL'} {name}{f': {detail}' if detail else ''}")
        if not passed:
            failed.append(name)

    conn = await new.connect()
    try:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            await fixed_format(conn)
            version = await conn.fetchval("SELECT version_num FROM public.alembic_version")
            check("migration", version == state["alembic"], version)
            found_shape = await shape(conn)
            for kind, expected in state["shape"].items():
                same = found_shape[kind] == expected
                check(kind, same, f"{found_shape[kind]['count']} of {expected['count']}")
            found = await contents(conn, await tables(conn))
            differs = sorted(
                name
                for name in set(found) | set(state["tables"])
                if found.get(name) != state["tables"].get(name)
            )
            rows = sum(count for count, _ in found.values())
            check("rows and checksums", not differs, f"{len(found)} tables, {rows} rows")
            for name in differs[:20]:
                print(
                    f"       {name}: rows {(state['tables'].get(name) or ['none'])[0]} -> "
                    f"{(found.get(name) or ['none'])[0]}"
                )
            columns = state["auth_columns"]
            present = await accounts(conn, columns)
            for name in AUTH_TABLES:
                check(f"auth.{name}", present[name] == state["auth"][name], f"{present[name][0]}")
            check("password hashes", present["passwords"] == state["auth"]["passwords"])
            check("account ids", await user_ids(conn) == state["user_ids"])
            lost = await lost_owners(conn)
            check("identities find their account", lost == state["lost_owners"], f"{lost} without")
            grants = await open_grants(conn)
            check("open grants", grants == 0, str(grants))
    finally:
        await conn.close()
    if failed:
        raise Refused(f"verify: FAILED ({', '.join(failed)})")
    print("verify: everything matches")


async def reset() -> None:
    """Empty NEW again after the rehearsal: only what the restore put there."""
    state, new = manifest(), target()
    conn = await new.connect()
    try:
        present = await tables(conn)
        strangers = sorted(set(present) - set(state["tables"]))
        if strangers:
            raise Refused(f"NEW has {len(strangers)} tables this run did not create")
        copied = state["user_ids"]
        others = await conn.fetchval(
            "SELECT count(*) FROM auth.users WHERE NOT id::text = ANY($1::text[])", copied
        )
        if others:
            raise Refused(f"NEW has {others} accounts this run did not copy")
        async with conn.transaction():
            if present:
                listed = ", ".join(f'public."{name}"' for name in present)
                await conn.execute(f"DROP TABLE {listed}")  # no CASCADE: nothing else may go
            for query in (
                "DELETE FROM auth.identities WHERE user_id::text = ANY($1::text[])",
                "DELETE FROM auth.users WHERE id::text = ANY($1::text[])",
            ):
                await conn.execute(query, copied)
        left = len(await tables(conn)), await conn.fetchval("SELECT count(*) FROM auth.users")
    finally:
        await conn.close()
    print(f"reset: {left[0]} tables and {left[1]} accounts left")
    if any(left):
        raise Refused("NEW is not empty")


STEPS = {
    "dump": dump,
    "restore": restore,
    "revoke": revoke,
    "auth": auth,
    "verify": verify,
    "reset": reset,
}


def main() -> None:
    asked = sys.argv[1:]
    if not asked or any(name not in STEPS for name in asked):
        raise SystemExit(f"usage: move_supabase.py {'|'.join(STEPS)} ...")
    for name in asked:
        started = time.monotonic()
        asyncio.run(STEPS[name]())
        print(f"{name}: {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()

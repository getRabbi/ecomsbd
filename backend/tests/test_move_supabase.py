"""The guard of infra/backup/move_supabase.py: it may write to NEW and to nothing else."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "infra" / "backup" / "move_supabase.py"
OLD, NEW = "a" * 20, "b" * 20
PASSWORD = "do-not-print-me"


@pytest.fixture
def move(monkeypatch):
    if not SCRIPT.is_file():
        pytest.skip("infra/ is not part of this checkout")
    spec = importlib.util.spec_from_file_location("move_supabase", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "move_supabase", module)
    spec.loader.exec_module(module)

    async def no_connection(**_kwargs):
        raise AssertionError("a refused step must not connect")

    monkeypatch.setattr(module.asyncpg, "connect", no_connection)
    return module


def url(ref: str, *, port: int = 5432, host: str = "aws-0-region.pooler.supabase.com") -> str:
    return f"postgresql+asyncpg://postgres.{ref}:{PASSWORD}@{host}:{port}/postgres?ssl=require"


def point(monkeypatch, *, old: str, new: str, old_ref: str = OLD, new_ref: str = NEW) -> None:
    monkeypatch.setenv("OLD_DATABASE_URL", old)
    monkeypatch.setenv("NEW_DATABASE_URL", new)
    monkeypatch.setenv("OLD_SUPABASE_URL", f"https://{old_ref}.supabase.co")
    monkeypatch.setenv("NEW_SUPABASE_URL", f"https://{new_ref}.supabase.co")


def test_the_new_project_is_accepted(move, monkeypatch):
    point(monkeypatch, old=url(OLD), new=url(NEW))
    found = move.target()
    assert (found.ref, found.password) == (NEW, PASSWORD)
    dsn, env = found.libpq()
    assert PASSWORD not in dsn
    assert env["PGPASSWORD"] == PASSWORD


@pytest.mark.parametrize("step", ["restore", "revoke", "auth", "verify", "reset"])
@pytest.mark.parametrize(
    "wrong",
    [
        {"old": url(OLD), "new": url(OLD), "new_ref": OLD},  # both are OLD
        {"old": url(OLD), "new": url(OLD)},  # the database is OLD, the address is NEW
        {"old": url(OLD), "new": url(NEW), "new_ref": OLD},  # and the other way round
        {"old": url(OLD), "new": url(NEW, port=6543)},  # transaction pooler
        {"old": url(OLD), "new": ""},
        {"old": "", "new": url(NEW)},
        {"old": url("x", host="127.0.0.1"), "new": url("x", host="127.0.0.1")},
    ],
)
async def test_every_writing_step_refuses_anything_else(move, monkeypatch, tmp_path, wrong, step):
    point(monkeypatch, **wrong)
    monkeypatch.setenv("MOVE_DIR", str(tmp_path))
    (tmp_path / "manifest.json").write_text("{}")
    (tmp_path / "SHA256SUMS").write_text("")
    with pytest.raises(move.Refused) as refused:
        await move.STEPS[step]()
    assert PASSWORD not in str(refused.value)
    assert OLD not in str(refused.value)

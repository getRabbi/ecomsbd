"""CI shards (``TEST_SHARD=k/n`` in conftest): every file in exactly one shard, whole."""

from __future__ import annotations

import pytest

from tests.conftest import shard_files


def test_shards_cover_every_file_once() -> None:
    files = [f"tests/test_{name}.py" for name in "abcdefghij"]
    shards = [shard_files(files, f"{k}/4") for k in range(1, 5)]
    assert set().union(*shards) == set(files)
    assert sum(len(shard) for shard in shards) == len(files)
    assert [len(shard) for shard in shards] == [3, 3, 2, 2]


def test_a_file_named_twice_is_one_file() -> None:
    files = ["tests/test_a.py", "tests/test_a.py", "tests/test_b.py"]
    assert shard_files(files, "1/2") == {"tests/test_a.py"}
    assert shard_files(files, "2/2") == {"tests/test_b.py"}


@pytest.mark.parametrize("spec", ["0/4", "5/4", "1/0"])
def test_a_bad_spec_is_refused(spec: str) -> None:
    with pytest.raises(ValueError):
        shard_files(["tests/test_a.py"], spec)

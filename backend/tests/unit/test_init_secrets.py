"""Secret files: created once, owner, group and mode enforced on every run."""

import importlib.util
import os
import stat
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "ops" / "secretgen" / "init_secrets.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("init_secrets", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["init_secrets"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_modes_owners_and_idempotence(tmp_path: Path) -> None:
    module = _load()
    assert module.main(tmp_path) == 0
    first = {name: (tmp_path / name).read_text(encoding="utf-8") for name in module.SECRETS}
    assert module.main(tmp_path) == 0
    for name, (_, owner, group) in module.SECRETS.items():
        info = (tmp_path / name).stat()
        assert (info.st_uid, info.st_gid) == (owner, group), name
        expected = 0o400 if owner == group else 0o440
        assert stat.S_IMODE(info.st_mode) == expected, name
        assert (tmp_path / name).read_text(encoding="utf-8") == first[name], name


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_the_owner_password_lies_only_in_its_own_folder(tmp_path: Path) -> None:
    """api mounts only the first folder: it never sees the owner role's password."""
    module = _load()
    shared, owner = tmp_path / "secrets", tmp_path / "owner-secrets"
    assert module.main(shared, owner) == 0
    assert sorted(path.name for path in owner.iterdir()) == ["app_owner_db_password"]
    assert not (shared / "app_owner_db_password").exists()
    info = (owner / "app_owner_db_password").stat()
    assert (info.st_uid, stat.S_IMODE(info.st_mode)) == (10001, 0o400)
    # Without the second folder, nothing changes for the shared one.
    assert module.main(shared) == 0
    assert not (shared / "app_owner_db_password").exists()


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_the_mock_systems_get_copies_of_their_two_secrets(tmp_path: Path) -> None:
    """mocks mounts only the third folder; an existing installation keeps its values."""
    module = _load()
    shared, owner, mocks = (tmp_path / name for name in ("secrets", "owner-secrets", "mocks"))
    # An installation from before: the first two folders exist, the third does not.
    assert module.main(shared, owner) == 0
    before = {path.name: path.read_bytes() for path in shared.iterdir()}
    for _ in range(2):
        assert module.main(shared, owner, mocks) == 0
        assert {path.name: path.read_bytes() for path in shared.iterdir()} == before
        copies = sorted(path.name for path in mocks.iterdir())
        assert copies == ["mocks_api_token", "mocks_db_password"]
        for name in copies:
            info = (mocks / name).stat()
            assert (mocks / name).read_bytes() == before[name], name
            assert (info.st_uid, info.st_gid) == (10002, 10002), name
            assert stat.S_IMODE(info.st_mode) == 0o400, name


@pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root (dev container)")
def test_the_copies_follow_restored_secrets(tmp_path: Path) -> None:
    """After a restore, the first folder may hold other values than the copies."""
    module = _load()
    shared, owner, mocks = (tmp_path / name for name in ("secrets", "owner-secrets", "mocks"))
    assert module.main(shared, owner, mocks) == 0
    (shared / "mocks_api_token").write_text("restored\n", encoding="utf-8")
    assert module.main(shared, owner, mocks) == 0
    for folder in (shared, mocks):
        assert (folder / "mocks_api_token").read_text(encoding="utf-8") == "restored\n"

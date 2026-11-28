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

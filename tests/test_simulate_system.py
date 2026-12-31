import asyncio
import subprocess

import pytest

from pysyslink_toolkit.simulate_system import SimulationError, simulate_system


def test_the_error_without_the_engine_says_what_to_install(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(SimulationError, match="PySysLinkBaseBundle"):
        asyncio.run(simulate_system(tmp_path / "system.yaml", tmp_path / "options.yaml"))


def test_a_folder_that_does_not_exist_is_not_reported_as_a_missing_engine(tmp_path, monkeypatch):
    engine = tmp_path / "PySysLinkBase"
    engine.write_text("#!/bin/sh\n")
    engine.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(FileNotFoundError):
        asyncio.run(simulate_system(tmp_path / "missing" / "system.yaml", tmp_path / "options.yaml"))

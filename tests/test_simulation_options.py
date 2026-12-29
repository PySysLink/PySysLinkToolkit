import json
import os
import subprocess
import sys

import pytest
import yaml

import pysyslink_toolkit
from pysyslink_toolkit.simulation_options.SimulationOptions import get_output_path, load_simulation_options
from systems import create_system, write_system

SIMULATOR = f"""#!{sys.executable}
import shutil, sys
shutil.copy(sys.argv[-1], "used_options.yaml")
"""


@pytest.fixture
def installation(tmp_path, monkeypatch):
    """An installation of the engine, whose simulator only keeps its options"""
    prefix = tmp_path / "installation"
    (prefix / "bin").mkdir(parents=True)
    (prefix / "lib" / "pysyslink_plugins").mkdir(parents=True)
    simulator = prefix / "bin" / "PySysLinkBase"
    simulator.write_text(SIMULATOR)
    simulator.chmod(0o755)
    monkeypatch.setenv("PATH", str(prefix / "bin") + os.pathsep + os.environ["PATH"])
    return prefix


def load(tmp_path, text=None):
    path = tmp_path / "options.yaml"
    if text is not None:
        path.write_text(text)
    return load_simulation_options(str(path) if text is not None else None, str(tmp_path / "motor.pslk"))


def test_default_options(tmp_path, installation):
    options = load(tmp_path)
    plugins = str(installation / "lib" / "pysyslink_plugins")
    assert (options["StartTime"], options["StopTime"], options["SaveToJson"]) == ("0", "10", "true")
    assert options["PluginDirs"] == [os.path.join(plugins, "block_type_supports")]
    # The ones without a value are not given to the plugins
    assert options["PluginConfiguration"] == {"BasicCppSupport/libraryPluginPath[string]": plugins}
    assert "HDF5FileName" not in options
    assert options["SolversConfiguration"]["default"]["Type[string]"] == "odeint"
    assert get_output_path(options, str(tmp_path / "motor.pslk")) == str(tmp_path / "motor_simulation_output.json")


@pytest.mark.parametrize("text", ["", "# StopTime: 20\n", "StopTime:\nPluginDirs: null\nOutputJsonFile: ~\nSolversConfiguration:\n  default:\n"])
def test_options_without_a_value_are_the_default_ones(tmp_path, installation, text):
    assert load(tmp_path, text) == load(tmp_path)


def test_a_file_only_changes_its_options(tmp_path, installation):
    options = load(tmp_path, """
StopTime: 20
SolversConfiguration:
  default: {"RelativeTolerance[double]": 1e-4}
  2: {"Type[string]": EulerForward}
PluginConfiguration:
  BasicPythonSupport/pythonVersion[string]: 3.10
""")
    default = load(tmp_path)
    solver = default["SolversConfiguration"]["default"]
    assert options == {
        **default,
        "StopTime": "20",
        "SolversConfiguration": {
            "default": {**solver, "RelativeTolerance[double]": "1e-4"}, "2": {**solver, "Type[string]": "EulerForward"},
        },
        # It is not read as the number 3.1
        "PluginConfiguration": {**default["PluginConfiguration"], "BasicPythonSupport/pythonVersion[string]": "3.10"},
    }


def test_unknown_options_are_shown(tmp_path, installation, caplog):
    assert load(tmp_path, "Stoptime: 20")["StopTime"] == "10"
    assert "'Stoptime'" in caplog.text


@pytest.mark.parametrize("text, message", [
    ("- StopTime", "name: value"), ("SolversConfiguration: odeint", "SolversConfiguration"), ("StopTime: [", "not valid YAML"),
])
def test_wrong_options(tmp_path, text, message):
    with pytest.raises(RuntimeError, match=message):
        load(tmp_path, text)


def run(path):
    return subprocess.run([sys.executable, "-m", "pysyslink_toolkit.cli", "run", str(path)], capture_output=True, text=True)


def test_a_model_is_simulated_without_configuration_files(tmp_path, installation):
    path = tmp_path / "model.pslk"
    path.write_text(json.dumps({"blocks": [], "links": [], "subsystems": []}))
    result = run(path)
    assert result.returncode == 0, result.stderr
    assert yaml.safe_load((tmp_path / "used_options.yaml").read_text()) == load_simulation_options(None, str(path))


def test_the_engine_receives_the_options_of_the_model(tmp_path, installation):
    path = write_system(tmp_path, create_system([], []))
    assert run(path).returncode == 0
    options = yaml.safe_load((tmp_path / "used_options.yaml").read_text())
    assert (options["StopTime"], options["RunInNaturalTime"]) == ("1.0", "false")


def test_a_missing_file_is_an_error(tmp_path, installation):
    path = write_system(tmp_path, create_system([], []))
    (tmp_path / "options.yaml").unlink()
    result = run(path)
    assert result.returncode == 1
    assert "options.yaml' could not be read" in result.stderr


def test_scope_without_simulation_options(tmp_path):
    path = tmp_path / "model.pslk"
    path.write_text(json.dumps({"blocks": [], "links": [], "subsystems": []}))
    (tmp_path / "model_simulation_output.json").write_text(
        json.dumps({"Displays": {"BasicCppBlock/scope": {"times": [0, 1], "values": [0, 1]}}}))
    port = {"port_category": "FullySupportedSignalValue", "signal_value_type": "double", "inheritance_group": 0}
    scope = {
        "id": "scope", "label": "scope", "blockLibrary": "scope_library", "blockType": "scope", "inputPorts": 1, "outputPorts": 0,
        "inputPortTypes": [port], "outputPortTypes": [],
        "properties": {"InputPortNumber": {"type": "int", "value": 1}, "PlotFormat": {"type": "enum", "value": "static"}},
    }
    assert "<svg" in pysyslink_toolkit.get_block_html(None, scope, str(path))

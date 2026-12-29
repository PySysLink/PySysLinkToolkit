import json
import os

import pytest

from pysyslink_toolkit import api, cli
from pysyslink_toolkit.ConfigurationFiles import RESERVED_NAMES, get_configuration_file
from pysyslink_toolkit.submodels.SubmodelContext import load_model_variables


@pytest.mark.parametrize("key, name", RESERVED_NAMES.items())
def test_order_of_the_files(tmp_path, key, name):
    path = str(tmp_path / "model.pslk")
    assert get_configuration_file({key: ""}, key, path) is None
    (tmp_path / name).touch()
    assert get_configuration_file({key: ""}, key, path) == get_configuration_file({}, key, path) == str(tmp_path / name)
    # The selected one is used also if it does not exist, so that the error is shown
    assert get_configuration_file({key: "other/file"}, key, path) == str(tmp_path / "other" / "file")
    assert get_configuration_file({key: "/other/file"}, key, path) == "/other/file"


def test_the_files_with_reserved_names_are_used(tmp_path, monkeypatch):
    model = tmp_path / "models" / "model.pslk"
    model.parent.mkdir()
    model.write_text(json.dumps({"blocks": [], "links": [], "subsystems": []}))
    (model.parent / "init_script.py").write_text("gain = 3")
    (model.parent / "toolkit_config.yaml").write_text("plugin_paths: []")
    (model.parent / "simulation_options.yaml").write_text("OutputJsonFile: results.json")
    monkeypatch.chdir(tmp_path)
    assert cli.get_configuration_paths(os.path.join("models", "model.pslk")) == (
        str(model.parent / "toolkit_config.yaml"), str(model.parent / "simulation_options.yaml"))
    assert load_model_variables(str(model))["gain"] == 3
    scope = {
        "id": "scope", "label": "scope", "blockLibrary": "scope_library", "blockType": "scope",
        "inputPorts": 0, "outputPorts": 0, "inputPortTypes": [], "outputPortTypes": [], "properties": {},
    }
    assert "results.json" in api.get_block_html(None, scope, str(model))

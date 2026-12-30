"""Configuration values, port types and compositions of the blocks of the libraries."""
import ast
import json

import numpy as np
import pytest
import yaml

from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.block_libraries.BlockComposition import BlockComposition
from pysyslink_toolkit.block_libraries.ParseBlockLibraries import load_block_library_plugins_from_paths
from pysyslink_toolkit.block_libraries.PropertyConversion import convert_property
from pysyslink_toolkit.block_libraries.SafeEvaluator import SafeEvaluator
from pysyslink_toolkit.compile_system import compile_pslk_to_yaml

LIBRARY = """
pluginName: test_plugin
pluginType: coreBlockLibrary
blockType: BasicCpp
blockLibraries:
  - name: Test
    blockTypes:
      - name: Source
        configurationValues:
          - {name: Value, type: double, defaultValue: 1}
        inputPortNumber: 0
        outputPortNumber: 1
        outputPortTypes: {all: {signal_value_type: double}}
      - name: Typed
        configurationValues:
          - {name: DataTypeCategory, type: enum, defaultValue: Inherited, options: [Inherited, FullySupportedSignalValue]}
          - {name: DataType, type: enum, defaultValue: double, options: [int, double]}
          - {name: Limited, type: bool, defaultValue: false, description: With limits}
          - {name: Limit, type: double, defaultValue: 2, min: 0, visibleWhen: {Limited: true}}
        inputPortNumber: 1
        inputPortTypes: {all: {signal_value_type: DataType}}
        outputPortNumber: 1
        outputPortTypes:
          all: {inheritance_group: 1, signal_value_type_expression: '"matrix<bool>" if DataType == "int" else "bool"'}
"""

COMPOSED_LIBRARY = """
pluginName: test_composed
pluginType: highLevelBlockLibrary
blockType: high_level
metadata: {pythonFilename: test_composed.py}
blockLibraries:
  - name: composed
    blockTypes:
      - name: Double
        configurationValues: []
        inputPortNumber: 1
        inputPortTypes: {all: {signal_value_type: double}}
        outputPortNumber: 1
        outputPortTypes: {all: {signal_value_type: double}}
"""

COMPOSED_PLUGIN = """
from pysyslink_toolkit.block_libraries.BlockComposition import BlockComposition
from pysyslink_toolkit.block_libraries.BlockLibraryPlugin import BlockLibraryPlugin

class DoublePlugin(BlockLibraryPlugin):
    def _compile_block(self, high_level_block, pslk_path):
        composition = BlockComposition(high_level_block)
        u = composition.inputs[0]
        composition.set_output(0, composition.add("sum", "Test/Adder", [u, u], {"Gains": ("double[]", [1, 1])}))
        return composition.build()
"""


@pytest.fixture
def libraries(tmp_path):
    (tmp_path / "test.pslkblp.yaml").write_text(LIBRARY)
    composed = tmp_path / "test_composed"
    composed.mkdir()
    (composed / "test_composed.pslkblp.yaml").write_text(COMPOSED_LIBRARY)
    (composed / "test_composed.py").write_text(COMPOSED_PLUGIN)
    return tmp_path


@pytest.fixture
def plugin(libraries):
    return next(plugin for plugin in load_block_library_plugins_from_paths([str(libraries)])
                if plugin.block_library_plugin_config.pluginName == "test_plugin")


def port(data_type, group=0):
    return {"port_category": "FullySupportedSignalValue", "inheritance_group": group, "signal_value_type": data_type}


def block(block_type, inputs=(), outputs=(), library="core_Test", name="block", **properties):
    return {
        "id": name, "label": name, "blockLibrary": library, "blockType": block_type,
        "inputPorts": len(inputs), "inputPortTypes": [port(data_type) for data_type in inputs],
        "outputPorts": len(outputs), "outputPortTypes": [port(data_type, 1) for data_type in outputs],
        "properties": {key: {"type": data_type, "value": value} for key, (data_type, value) in properties.items()},
    }


def high_level_block(*args, **kwargs):
    return HighLevelBlock.from_dict(block(*args, **kwargs), {})


def low_level_properties(plugin, high_level):
    return plugin.compile_block(high_level, "").to_dict()["Blocks"][0]


@pytest.mark.parametrize("expression, expected", [
    ('1 if Mode == "a" else 2', 1),
    ("not Flag and Number >= 3", True),
    ("Flag or Number in [1, 2]", False),
    ("1 < Number < 3", False),
    ("len([Number, 4]) + 1", 3),
    ("str(Third)", "0.333333"),
    ("str(Number)", "3"),
])
def test_expressions(expression, expected):
    variables = {"Mode": "a", "Flag": False, "Number": 3, "Third": 1 / 3}
    assert SafeEvaluator(variables).visit(ast.parse(expression, mode="eval")) == expected


def test_boolean_expressions_do_not_evaluate_more_than_needed():
    assert SafeEvaluator({"Flag": True}).visit(ast.parse("Flag or Unknown", mode="eval"))


def test_options_of_the_editor_are_kept(plugin):
    values = plugin.get_block_type_config("core_Test", "Typed").configurationValues
    assert values["DataType"].metadata["options"] == ["int", "double"]
    assert values["Limited"].metadata["description"] == "With limits"
    assert values["Limit"].metadata["min"] == 0
    assert values["Limit"].metadata["visibleWhen"] == {"Limited": True}


def test_missing_properties_get_their_default_value(plugin):
    high_level = high_level_block("Typed", ["double"], ["bool"], Limited=("bool", True))
    compiled = low_level_properties(plugin, high_level)
    assert compiled["Limit[double]"] == 2
    assert compiled["Limited[bool]"] is True
    assert set(high_level.properties) == {"Limited"}

    additional = plugin.get_block_render_information(high_level, "").additional_properties
    assert "Limit" in additional and "Limited" not in additional


def test_data_type_is_the_inherited_one(plugin):
    assert low_level_properties(plugin, high_level_block("Typed", ["int"], ["matrix<bool>"]))["DataType[string]"] == "int"
    fixed = high_level_block("Typed", ["int"], ["bool"], DataTypeCategory=("enum", "FullySupportedSignalValue"))
    assert low_level_properties(plugin, fixed)["DataType[string]"] == "double"


@pytest.mark.parametrize("data_type, output_type", [("int", "matrix<bool>"), ("double", "bool")])
def test_port_type_from_an_expression(plugin, data_type, output_type):
    high_level = high_level_block("Typed", DataTypeCategory=("enum", "FullySupportedSignalValue"), DataType=("enum", data_type))
    render_information = plugin.get_block_render_information(high_level, "").to_dict()
    assert render_information["output_port_types"][0]["signal_value_type"] == output_type


def test_unknown_block_type(plugin):
    with pytest.raises(NotImplementedError, match="Block type Unknown not found"):
        plugin.compile_block(high_level_block("Unknown"), "")


@pytest.mark.parametrize("data_type, value, expected", [
    ("double", "2", ("Name[double]", 2.0)),
    ("bool", "false", ("Name[bool]", False)),
    ("enum", "a", ("Name[string]", "a")),
    ("complex_double", 1, ("Name[complex_double]", "(1+0j)")),
    ("matrix<double>", 3, ("Name[matrix<double>]", "[[3]]")),
    ("matrix<double>", [1, 2], ("Name[matrix<double>]", "[[1, 2]]")),
    ("matrix<double>", np.array([[1.0, 2.0], [3.0, 4.0]]), ("Name[matrix<double>]", "[[1.0, 2.0], [3.0, 4.0]]")),
    ("double[]", np.array([1, 2]), ("Name[vector<double>]", [1.0, 2.0])),
    ("double[]", [], ("Name[vector<double>]", [])),
    ("vector<int>", ["1"], ("Name[vector<int>]", [1])),
    ("string[]", ["a", 1], ("Name[vector<string>]", ["a", "1"])),
    ("matrix<int>[]", [1, [[2]]], ("Name[vector<matrix<int>>]", ["[[1]]", "[[2]]"])),
])
def test_property_conversion(data_type, value, expected):
    assert convert_property("Name", data_type, value) == expected


@pytest.mark.parametrize("data_type, value", [("double", "a"), ("bool", 2), ("double[]", 1)])
def test_property_conversion_errors_name_the_property(data_type, value):
    with pytest.raises(ValueError, match="property Name"):
        convert_property("Name", data_type, value)


def test_composition_with_a_loop():
    composition = BlockComposition(high_level_block("Filter", ["double"], ["double"], library="composed"))
    error = composition.add("error", "BasicBlocks/Adder", [composition.inputs[0], "double"], {"Gains": ("double[]", [1, -1])})
    state = composition.add("state", "BasicBlocks/Integrator", [error])
    composition.connect(state, error, 1)
    composition.set_output(0, state)
    result = composition.build().to_dict()

    assert [b["Id[string]"] for b in result["Blocks"]] == ["block/error", "block/state"]
    assert result["Blocks"][0]["Gains[vector<double>]"] == [1.0, -1.0]
    assert result["PortMap"] == {
        "input_0": [{"block_id": "block/error", "port_idx": 0}],
        "output_0": {"block_id": "block/state", "port_idx": 0},
    }
    ends = {(link["SourceBlockId[string]"], link["DestinationBlockId[string]"], link["DestinationPortIdx[int]"]) for link in result["Links"]}
    assert ends == {("block/error", "block/state", 0), ("block/state", "block/error", 1)}


def test_composition_errors():
    composition = BlockComposition(high_level_block("Filter", ["double"], ["double"], library="composed"))
    composition.add("gain", "BasicBlocks/Gain", composition.inputs)
    with pytest.raises(ValueError, match="two blocks named gain"):
        composition.add("gain", "BasicBlocks/Gain", composition.inputs)
    with pytest.raises(ValueError, match="can not be directly an output"):
        composition.set_output(0, composition.inputs[0])


def test_link_to_an_input_with_several_destinations(libraries):
    (libraries / "toolkit_config.yaml").write_text(yaml.dump({"plugin_paths": [str(libraries)]}))
    (libraries / "model.pslk").write_text(json.dumps({
        "simulation_configuration": "", "initialization_python_script_path": "", "toolkit_configuration_path": "",
        "subsystems": [],
        "blocks": [
            block("Source", outputs=["double"], name="source"),
            block("Double", ["double"], ["double"], library="composed", name="double"),
        ],
        "links": [{
            "id": "link", "sourceId": "source", "sourcePort": 0, "sourceX": 0, "sourceY": 0,
            "segmentNode": {"id": "segment", "orientation": "Horizontal", "xOrY": 0, "children": []},
            "targetNodes": {"segment": {"targetId": "double", "port": 0, "x": 0, "y": 0}},
        }],
    }))
    output = libraries / "system.yaml"
    compile_pslk_to_yaml(str(libraries / "model.pslk"), str(libraries / "toolkit_config.yaml"), str(output))

    links = yaml.safe_load(output.read_text())["Links"]
    assert [(link["SourceBlockId[string]"], link["DestinationBlockId[string]"], link["DestinationPortIdx[int]"]) for link in links] == [
        ("source", "double/sum", 0), ("source", "double/sum", 1),
    ]
    assert len({link["Id[string]"] for link in links}) == 2

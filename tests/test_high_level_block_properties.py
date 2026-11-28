from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import (
    BlockLibraryConfig,
    BlockLibraryPluginConfig,
    BlockLibraryPluginType,
    BlockTypeConfig,
    ConfigurationValue,
)
from pysyslink_toolkit.block_libraries.CoreBlockLibraryPlugin import CoreBlockLibraryPlugin


def make_block(properties):
    return {
        "id": "block-id",
        "label": "Block",
        "inputPorts": 0,
        "inputPortTypes": [],
        "outputPorts": 0,
        "outputPortTypes": [],
        "blockLibrary": "core_Test",
        "blockType": "Example",
        "properties": properties,
    }


def test_code_and_metadata_are_preserved_without_evaluation():
    code = "namespace { std::tuple<double, int> computeOutputs() {} }"
    properties = {
        "Code": {
            "type": "code",
            "value": code,
            "language": "cpp",
            "metadata": {
                "label": "Native implementation",
                "description": "C++ source",
                "readonly": False,
            },
        },
        "Mode": {
            "type": "enum",
            "value": "rk4",
            "options": ["euler", "rk4"],
        },
        "Model": {
            "type": "file",
            "value": "models/plant.fmu",
            "filters": {"FMU": ["fmu"]},
        },
        "Script": {
            "type": "multiline",
            "value": "first line\nsecond line",
        },
    }

    block = HighLevelBlock.from_dict(make_block(properties), {})

    assert block.properties == properties
    assert block.to_dict()["properties"] == properties


def test_legacy_numeric_expressions_are_still_evaluated():
    block = HighLevelBlock.from_dict(
        make_block({"Value": {"type": "float", "value": "max(4, 5) - 4/3"}}),
        {},
    )

    assert block.properties["Value"]["value"] == max(4, 5) - 4 / 3


def test_core_plugin_converts_code_and_boolean_arrays_by_configured_type():
    block_type = BlockTypeConfig(
        name="Example",
        configurationValues={
            "Code": ConfigurationValue("Code", "", "string"),
            "Flags": ConfigurationValue("Flags", [], "bool[]"),
        },
    )
    plugin_config = BlockLibraryPluginConfig(
        pluginName="test",
        pluginType=BlockLibraryPluginType.CoreBlockLibrary,
        blockType="low_level",
        yaml_filename=None,
        blockLibraries=[
            BlockLibraryConfig(
                name="Test",
                pluginType="coreBlockLibrary",
                blockTypes=[block_type],
            )
        ],
    )
    plugin = CoreBlockLibraryPlugin(plugin_config)

    converted = plugin._convert_property_types(
        "core_Test",
        "Example",
        {
            "Code": {"type": "code", "value": "int main() { return 0; }", "language": "cpp"},
            "Flags": {"type": "bool[]", "value": [True, False]},
        },
    )

    assert converted["Code[string]"] == "int main() { return 0; }"
    assert converted["Flags[vector<bool>]"] == [True, False]

import yaml
import pytest

from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.block_libraries.BlockLibraryPlugin import BlockLibraryPlugin
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import (
    BlockLibraryConfig,
    BlockLibraryPluginConfig,
    BlockLibraryPluginType,
    BlockTypeConfig,
)
from pysyslink_toolkit.block_libraries.ParseBlockLibraries import (
    _parse_block_library_configs_from_paths,
)


class _BlockTextPlugin(BlockLibraryPlugin):
    def _compile_block(self, high_level_block, pslk_path):
        raise NotImplementedError


def make_plugin(block_type):
    config = BlockLibraryPluginConfig(
        pluginName="test",
        pluginType=BlockLibraryPluginType.HighLevelBlockLibrary,
        blockType="high_level",
        yaml_filename=None,
        blockLibraries=[
            BlockLibraryConfig(
                name="Test",
                pluginType="highLevelBlockLibrary",
                blockTypes=[block_type],
            )
        ],
    )
    return _BlockTextPlugin(config)


def make_block(properties):
    return HighLevelBlock.from_dict(
        {
            "id": "block-id",
            "label": "Block",
            "inputPorts": 0,
            "inputPortTypes": [],
            "outputPorts": 0,
            "outputPortTypes": [],
            "blockLibrary": "Test",
            "blockType": "Example",
            "properties": properties,
        },
        {},
    )


def test_block_text_expression_uses_properties_and_overrides_static_text():
    plugin = make_plugin(
        BlockTypeConfig(
            name="Example",
            inputPortNumber=0,
            outputPortNumber=0,
            blockText="Static text",
            blockTextExpression='f"$n={len(parameter)}$"',
        )
    )
    block = make_block(
        {"parameter": {"type": "json", "value": [1, 2, 3]}}
    )

    render_info = plugin.get_block_render_information(block, "")

    assert render_info.text == "$n=3$"


def test_static_block_text_remains_supported():
    plugin = make_plugin(
        BlockTypeConfig(
            name="Example",
            inputPortNumber=0,
            outputPortNumber=0,
            blockText="Static text",
        )
    )

    render_info = plugin.get_block_render_information(make_block({}), "")

    assert render_info.text == "Static text"


def test_block_text_expression_is_loaded_and_inherited_from_common_block(tmp_path):
    config_path = tmp_path / "test.pslkblp.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "pluginName": "test",
                "pluginType": "highLevelBlockLibrary",
                "blockType": "high_level",
                "yaml_filename": None,
                "commonBlocks": [
                    {
                        "name": "Shared",
                        "blockTextExpression": 'f"Size: {len(parameter)}"',
                        "blockShape": "circle",
                        "blockWidth": 180,
                        "blockHeight": 90,
                    }
                ],
                "blockLibraries": [
                    {
                        "name": "Test",
                        "blockTypes": [
                            {
                                "name": "Example",
                                "commonBlock": "Shared",
                                "inputPortNumber": 0,
                                "outputPortNumber": 0,
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    plugin_configs = _parse_block_library_configs_from_paths([str(tmp_path)])

    block_type = plugin_configs[0].blockLibraries[0].blockTypes[0]
    assert block_type.blockTextExpression == 'f"Size: {len(parameter)}"'
    assert block_type.blockShape.value == "circle"
    assert block_type.blockWidth == 180
    assert block_type.blockHeight == 90

    block = make_block(
        {"parameter": {"type": "json", "value": [1, 2, 3]}}
    )
    render_info = _BlockTextPlugin(plugin_configs[0]).get_block_render_information(block, "")
    assert render_info.default_width == 180
    assert render_info.default_height == 90


def test_block_text_expression_must_resolve_to_a_string():
    plugin = make_plugin(
        BlockTypeConfig(
            name="Example",
            inputPortNumber=0,
            outputPortNumber=0,
            blockTextExpression="len(parameter)",
        )
    )

    with pytest.raises(ValueError, match="must resolve to a string"):
        plugin.get_block_render_information(
            make_block({"parameter": {"type": "json", "value": [1, 2]}}),
            "",
        )

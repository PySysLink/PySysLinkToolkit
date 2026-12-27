from pysyslink_toolkit.block_libraries.BlockLibraryPlugin import BlockLibraryPlugin
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlock, LowLevelBlockStructure


class DummyPlugin(BlockLibraryPlugin):
    """Its block is compiled to only one low level block"""

    def _compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        block = LowLevelBlock(
            id=high_level_block.id,
            name=high_level_block.label,
            block_type="DummyType",
            block_class="DummyClass",
            input_port_number=high_level_block.input_ports,
            input_port_types=[port_type.to_string() for port_type in high_level_block.input_port_types],
            output_port_number=high_level_block.output_ports,
            output_port_types=[port_type.to_string() for port_type in high_level_block.output_port_types],
            **{"Value[double]": high_level_block.properties["Value"]["value"]},
        )
        port_map = {
            **{("input", index): (block.id, index) for index in range(high_level_block.input_ports)},
            **{("output", index): (block.id, index) for index in range(high_level_block.output_ports)},
        }
        return LowLevelBlockStructure([block], [], port_map)

    def _get_block_html(self, high_level_block: HighLevelBlock, pslk_path: str) -> str:
        return f"<p>{high_level_block.properties['Value']['value']}</p>"

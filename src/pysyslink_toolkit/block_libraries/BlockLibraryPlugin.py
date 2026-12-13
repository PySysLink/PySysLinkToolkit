

import abc
from typing import Optional

from pysyslink_toolkit.BlockRenderInformation import BlockRenderInformation, BlockShape
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlockStructure
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import BlockLibraryPluginConfig, BlockTypeConfig


class BlockLibraryPlugin(abc.ABC):
    def __init__(self, block_library_plugin_config: BlockLibraryPluginConfig):
        self.block_library_plugin_config = block_library_plugin_config
        

    def get_block_type_config(self, block_library_name: str, block_type_name: str) -> Optional[BlockTypeConfig]:
        block_library = next(filter(lambda lib: lib.name == block_library_name, self.block_library_plugin_config.blockLibraries), None)
        if block_library == None:
            print(f"Block libraries available: {self.block_library_plugin_config.blockLibraries}")
            raise NotImplementedError(f"Block library {block_library_name} not in plugin {self.block_library_plugin_config.pluginName}")
        block_type = next(filter(lambda block_type: block_type.name == block_type_name, block_library.blockTypes))
        if block_type == None:
            raise NotImplementedError(f"Block type {block_type_name} not found on library {block_library.name} in plugin {self.block_library_plugin_config.pluginName}")
        return block_type

    def compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        self.get_block_type_config(high_level_block.block_library, high_level_block.block_type)
        return self._compile_block(high_level_block, pslk_path)

    @abc.abstractmethod
    def _compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        pass

    def get_block_render_information(self, high_level_block: HighLevelBlock, pslk_path: str) -> BlockRenderInformation:
        self.get_block_type_config(high_level_block.block_library, high_level_block.block_type)
        return self._get_block_render_information(high_level_block, pslk_path)

    def _get_block_render_information(self, high_level_block: HighLevelBlock, pslk_path: str) -> BlockRenderInformation:
        render_information = BlockRenderInformation()

        block_type_config = self.get_block_type_config(high_level_block.block_library, high_level_block.block_type)
        render_information.shape = block_type_config.blockShape or BlockShape.square
        if block_type_config.blockWidth is not None:
            render_information.default_width = block_type_config.blockWidth
        if block_type_config.blockHeight is not None:
            render_information.default_height = block_type_config.blockHeight


        # high_level_block.input_ports and .output_ports are originated from calls to this function, don't feedback
        configuration_values = {
            param_name: high_level_block.properties[param_name]["value"]
            for param_name in high_level_block.properties.keys()
        }
        render_information.text = block_type_config.get_block_text(
            configuration_values,
            high_level_block.block_type
        )
        print(f"Render info for block: {high_level_block.id}, text: {render_information.text}")

        # Determine port numbers from the YAML definition
        render_information.input_ports, render_information.output_ports = block_type_config.get_port_number(configuration_values)

        # If the YAML config specifies port types, resolve them; otherwise leave empty lists.
        if block_type_config.inputPortTypes:
            render_information.input_port_types = block_type_config.get_port_types(configuration_values)[0]
        else:
            render_information.input_port_types = []

        if block_type_config.outputPortTypes:
            render_information.output_port_types = block_type_config.get_port_types(configuration_values)[1]
        else:
            render_information.output_port_types = []

        render_information.input_port_labels, render_information.output_port_labels = block_type_config.get_port_labels(configuration_values)


        print(f"Render info for block: {high_level_block.id}, input_port_labels: {render_information.input_port_labels}, output_port_labels: {render_information.output_port_labels}")
        print(f"Block type config: {block_type_config}")
        return render_information

    def get_block_html(self, high_level_block: HighLevelBlock, pslk_path: str) -> str:
        self.get_block_type_config(high_level_block.block_library, high_level_block.block_type)
        html_or_none = self._get_block_html(high_level_block, pslk_path)
        if html_or_none == None:
            return f"No HTML for block {high_level_block.label} of type {high_level_block.block_library} {high_level_block.block_type}"
        else:
            return html_or_none

    def _get_block_html(self, high_level_block: HighLevelBlock, pslk_path: str) -> str | None:
        return None

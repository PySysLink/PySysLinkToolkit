

import abc
import copy
from typing import Any, Dict, Optional

from pysyslink_toolkit.BlockRenderInformation import BlockRenderInformation, BlockShape
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlockStructure
from pysyslink_toolkit.PropertyExpressions import has_unevaluated_expressions
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import BlockLibraryPluginConfig, BlockTypeConfig
from pysyslink_toolkit.logs import get_logger

libraries_log = get_logger("libraries")
render_log = get_logger("render")


class BlockLibraryPlugin(abc.ABC):
    def __init__(self, block_library_plugin_config: BlockLibraryPluginConfig):
        self.block_library_plugin_config = block_library_plugin_config
        

    def get_block_type_config(self, block_library_name: str, block_type_name: str) -> Optional[BlockTypeConfig]:
        block_library = next(filter(lambda lib: lib.name == block_library_name, self.block_library_plugin_config.blockLibraries), None)
        if block_library == None:
            libraries_log.debug("Block libraries available: %s", self.block_library_plugin_config.blockLibraries)
            raise NotImplementedError(f"Block library {block_library_name} not in plugin {self.block_library_plugin_config.pluginName}")
        block_type = next(filter(lambda block_type: block_type.name == block_type_name, block_library.blockTypes), None)
        if block_type == None:
            raise NotImplementedError(f"Block type {block_type_name} not found on library {block_library.name} in plugin {self.block_library_plugin_config.pluginName}")
        return block_type

    def _add_missing_properties(self, high_level_block: HighLevelBlock) -> HighLevelBlock:
        """
        The block with the default values of the properties that it does not have, because it was created before they
        existed. With inherited port types, DataType is the type that the ports got.
        """
        block_type_config = self.get_block_type_config(high_level_block.block_library, high_level_block.block_type)
        complete_block = copy.copy(high_level_block)
        complete_block.properties = {
            name: {"type": value.type, "value": copy.deepcopy(value.defaultValue)}
            for name, value in block_type_config.configurationValues.items()
        }
        complete_block.properties.update(high_level_block.properties)

        if complete_block.properties.get("DataTypeCategory", {}).get("value") == "Inherited":
            inherited_type = block_type_config.get_inherited_data_type(
                high_level_block.input_port_types, high_level_block.output_port_types
            )
            if inherited_type is not None:
                complete_block.properties["DataType"] = {
                    **complete_block.properties["DataType"], "value": inherited_type
                }
        return complete_block

    def compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        return self._compile_block(self._add_missing_properties(high_level_block), pslk_path)

    @abc.abstractmethod
    def _compile_block(self, high_level_block: HighLevelBlock, pslk_path: str) -> LowLevelBlockStructure:
        pass

    def get_block_render_information(self, high_level_block: HighLevelBlock, pslk_path: str) -> BlockRenderInformation:
        block_type_config = self.get_block_type_config(high_level_block.block_library, high_level_block.block_type)
        render_information = self._get_block_render_information(self._add_missing_properties(high_level_block), pslk_path)
        # The editor adds these to the block
        render_information.additional_properties = {
            **{
                name: value
                for name, value in block_type_config.configurationValues.items()
                if name not in high_level_block.properties
            },
            **render_information.additional_properties,
        }
        return render_information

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
        render_log.debug("Render info for block: %s, text: %s", high_level_block.id, render_information.text)

        try:
            self._set_ports(render_information, block_type_config, configuration_values)
        except Exception as e:
            if not has_unevaluated_expressions(configuration_values):
                raise
            # The ports can not be known, so the block keeps the ones that it has, with their links
            render_log.debug("Keeping the ports of block %s: %s", high_level_block.id, e)
            render_information.input_ports = high_level_block.input_ports
            render_information.output_ports = high_level_block.output_ports
            render_information.input_port_types = high_level_block.input_port_types
            render_information.output_port_types = high_level_block.output_port_types
            render_information.input_port_labels = [None] * high_level_block.input_ports
            render_information.output_port_labels = [None] * high_level_block.output_ports

        render_log.debug("Render info for block: %s, input_port_labels: %s, output_port_labels: %s", high_level_block.id, render_information.input_port_labels, render_information.output_port_labels)
        render_log.debug("Block type config: %s", block_type_config)
        return render_information

    @staticmethod
    def _set_ports(
        render_information: BlockRenderInformation, block_type_config: BlockTypeConfig, configuration_values: Dict[str, Any]
    ) -> None:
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

    def get_block_html(self, high_level_block: HighLevelBlock, pslk_path: str) -> str:
        html_or_none = self._get_block_html(self._add_missing_properties(high_level_block), pslk_path)
        if html_or_none == None:
            return f"No HTML for block {high_level_block.label} of type {high_level_block.block_library} {high_level_block.block_type}"
        else:
            return html_or_none

    def _get_block_html(self, high_level_block: HighLevelBlock, pslk_path: str) -> str | None:
        return None

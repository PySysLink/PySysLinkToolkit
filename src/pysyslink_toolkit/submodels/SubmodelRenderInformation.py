import os
from typing import Any, Dict, List

from pysyslink_toolkit.BlockRenderInformation import BlockRenderInformation, BlockShape
from pysyslink_toolkit.PortType import PortCategory, PortType
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import ConfigurationValue
from pysyslink_toolkit.submodels.Submodel import SUBMODEL_PATH_PROPERTY, get_submodel_path_of_block, load_submodel


def _get_port_types(number: int) -> List[PortType]:
    return [
        PortType(port_category=PortCategory.inherited, supported_port_types_for_inheritance=["FullySupportedSignalValueType.Any"])
        for _ in range(number)
    ]


def _get_information_without_file(block_data: Dict[str, Any]) -> BlockRenderInformation:
    """The expression of the path can not be evaluated, so the block keeps the ports and the parameters that it has"""
    information = BlockRenderInformation()
    properties = block_data["properties"]
    information.text = properties[SUBMODEL_PATH_PROPERTY]["value"]
    information.input_ports = block_data.get("inputPorts", 0)
    information.output_ports = block_data.get("outputPorts", 0)
    information.input_port_types = _get_port_types(information.input_ports)
    information.output_port_types = _get_port_types(information.output_ports)
    information.input_port_labels = [None] * information.input_ports
    information.output_port_labels = [None] * information.output_ports
    information.additional_properties = {
        name: ConfigurationValue(name, entry["value"], entry["type"], entry.get("metadata") or {})
        for name, entry in properties.items() if name != SUBMODEL_PATH_PROPERTY
    }
    return information


def get_submodel_render_information(
    block_data: Dict[str, Any], variables: Dict[str, Any], pslk_path: str
) -> BlockRenderInformation:
    """
    Return render information for a block that is a submodel. Its additional properties are all the parameters of the mask.
    """
    information = BlockRenderInformation()
    information.input_ports = information.output_ports = 0
    directory = os.path.dirname(os.path.abspath(pslk_path))
    try:
        path = get_submodel_path_of_block(block_data, variables, directory)
    except ValueError:
        return _get_information_without_file(block_data)
    if path is None:
        information.text = "Submodel"
        return information

    submodel = load_submodel(path)
    mask = submodel.mask
    parameters = submodel.get_parameters(block_data.get("properties", {}), variables, directory, only_to_draw=True)
    information.text = mask.get_block_text(parameters, mask.name)
    information.shape = mask.blockShape or BlockShape.square
    if mask.blockWidth is not None:
        information.default_width = mask.blockWidth
    if mask.blockHeight is not None:
        information.default_height = mask.blockHeight
    information.input_ports = len(submodel.input_labels)
    information.output_ports = len(submodel.output_labels)
    information.input_port_types = _get_port_types(information.input_ports)
    information.output_port_types = _get_port_types(information.output_ports)
    information.input_port_labels = submodel.input_labels
    information.output_port_labels = submodel.output_labels
    information.additional_properties = submodel.get_mask_parameters(directory)
    return information

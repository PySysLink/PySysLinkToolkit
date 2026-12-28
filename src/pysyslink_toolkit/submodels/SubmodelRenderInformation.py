import os
from typing import Any, Dict, List

from pysyslink_toolkit.BlockRenderInformation import BlockRenderInformation, BlockShape
from pysyslink_toolkit.PortType import PortCategory, PortType
from pysyslink_toolkit.submodels.Submodel import load_submodel_of_block


def _get_port_types(number: int) -> List[PortType]:
    return [
        PortType(port_category=PortCategory.inherited, supported_port_types_for_inheritance=["FullySupportedSignalValueType.Any"])
        for _ in range(number)
    ]


def get_submodel_render_information(
    block_data: Dict[str, Any], variables: Dict[str, Any], pslk_path: str
) -> BlockRenderInformation:
    """
    Return render information for a block that is a submodel. Its additional properties are all the parameters of the mask.
    """
    information = BlockRenderInformation()
    information.input_ports = information.output_ports = 0
    directory = os.path.dirname(os.path.abspath(pslk_path))
    submodel = load_submodel_of_block(block_data, variables, directory)
    if submodel is None:
        information.text = "Submodel"
        return information

    mask = submodel.mask
    parameters = submodel.get_parameters(block_data.get("properties", {}), variables, directory)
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

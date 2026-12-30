import dataclasses
from typing import Any, Dict, List

from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import BlockLibraryConfig, BlockTypeConfig


def _without_empty_values(value: Any) -> Any:
    if isinstance(value, dict):
        items = ((key, _without_empty_values(item)) for key, item in value.items() if item is not None)
        return {key: item for key, item in items if item != {}}
    if isinstance(value, list):
        return [_without_empty_values(item) for item in value]
    return value


def _get_ports(number: int | str, types: Dict, labels: Any) -> Dict[str, Any]:
    """The expressions with the properties are not evaluated, since they are part of the description of the block"""
    return _without_empty_values({
        "number": number,
        "types": {str(port): dataclasses.asdict(port_type) for port, port_type in types.items()},
        "labels": dataclasses.asdict(labels),
    })


def _get_block(block: BlockTypeConfig) -> Dict[str, Any]:
    return {
        "description": block.metadata.get("description", ""),
        "properties": [
            {"name": value.name, "type": value.type, "defaultValue": value.defaultValue, **value.metadata}
            for value in block.configurationValues.values()
        ],
        "inputs": _get_ports(block.inputPortNumber, block.inputPortTypes, block.inputPortLabels),
        "outputs": _get_ports(block.outputPortNumber, block.outputPortTypes, block.outputPortLabels),
    }


def get_block_catalog(libraries: List[BlockLibraryConfig], palette: Dict[str, Any]) -> Dict[str, Any]:
    """
    Description of all the blocks, in the categories of the palette, to document them without the plugins.

    If there are several blocks with the same name in the same library, only the first one is used.
    """
    blocks: Dict[str, Dict[str, Any]] = {}
    for library in libraries:
        for block in library.blockTypes:
            blocks.setdefault(f"{library.name}/{block.name}", _get_block(block))

    def get_category(category: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "name": category["name"],
            "blocks": [f"{block['library']}/{block['blockType']}" for block in category["blocks"]],
            "subcategories": [get_category(subcategory) for subcategory in category["subcategories"]],
        }

    return {
        "categories": [get_category(category) for category in palette["categories"]],
        "hidden": [
            f"{block['library']}/{block['blockType']}"
            for category in palette["categories"]
            for blocks_of_category in (category, *category["subcategories"])
            for block in blocks_of_category["blocks"] if block["hidden"]
        ],
        "blocks": dict(sorted(blocks.items())),
    }

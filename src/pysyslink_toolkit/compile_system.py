import json
import os
import runpy
import yaml
import pathlib
from typing import Dict, Any, List
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import BlockLibraryPluginConfig
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock, describe_block
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlock, LowLevelLink, LowLevelBlockStructure
from pysyslink_toolkit.block_libraries.ParseBlockLibraries import load_block_library_plugins_from_paths
from pysyslink_toolkit.TextFileManager import _load_toolkit_config, load_yaml_file
from pysyslink_toolkit.HighLevelSystem import HighLevelSystem
from pysyslink_toolkit.PortType import PortType
from pysyslink_toolkit.submodels.Submodel import is_submodel_file
from pysyslink_toolkit.toolkit_config.ParseToolkitConfig import parse_toolkit_config
from pysyslink_toolkit.logs import get_logger

log = get_logger("compile")


def compile_high_level_block(block: HighLevelBlock, plugins: list[BlockLibraryPluginConfig], pslk_path: str) -> LowLevelBlockStructure:
    for plugin in plugins:
        try:
            return plugin.compile_block(block, pslk_path)
        except NotImplementedError:
            continue
        except Exception as e:
            raise RuntimeError(f"Error compiling block {block.description}: {e}") from e
    raise RuntimeError(f"No plugin could compile block {block.description}")

def update_ports(block: HighLevelBlock, plugins: list[BlockLibraryPluginConfig], pslk_path: str) -> None:
    """
    Get the ports of a block again. The ones in the file of a submodel are for the default values of its parameters.
    """
    for plugin in plugins:
        try:
            information = plugin.get_block_render_information(block, pslk_path)
        except NotImplementedError:
            continue
        except Exception as e:
            raise ValueError(f"Error getting the ports of block {block.description}: {e}") from e
        # Copies, as the propagation of the types changes them
        block.input_ports = information.input_ports
        block.input_port_types = [PortType.from_dict(port.to_dict()) for port in information.input_port_types]
        block.output_ports = information.output_ports
        block.output_port_types = [PortType.from_dict(port.to_dict()) for port in information.output_port_types]
        return
    raise RuntimeError(f"No plugin could get the ports of block {block.description}")

def format_property_value(prop_type, value):
    try:
        if prop_type == "int":
            return str(int(value))
        elif prop_type == "float":
            return f"{float(value):.1f}"
        elif prop_type == "double":
            return f"{float(value):.1f}"
        elif prop_type == "float[]":
            return [f"{float(v):.1f}" for v in value]
        elif prop_type == "double[]":
            return [f"{float(v):.1f}" for v in value]
        elif prop_type == "int[]":
            return [str(int(v)) for v in value]
        else:
            return value
    except Exception as e:
        raise ValueError(f"Error while formatting property type {prop_type} value {value}: {e}")

def serialize_block(block: LowLevelBlock) -> dict:
    d = block.to_dict()
    if "properties" in d:
        for k, v in d["properties"].items():
            if isinstance(v, dict) and "type" in v and "value" in v:
                try:
                    d["properties"][k]["value"] = format_property_value(v["type"], v["value"])
                except ValueError as e:
                    raise ValueError(f"Error in block {describe_block(block.name, block.block_class, block.id)}: {e}") from e
    return d

def compile_pslk_to_yaml(pslk_path: str, toolkit_config_path: str | None, output_yaml_path: str):
    if is_submodel_file(pslk_path):
        raise ValueError(f"'{pslk_path}' is a submodel, that can only be simulated as part of a model")

    # Load the .pslk file (JSON)
    system_json = load_yaml_file(pslk_path)

    # Load plugins
    toolkit_config = parse_toolkit_config(toolkit_config_path)
    block_library_plugins = load_block_library_plugins_from_paths(toolkit_config.plugin_paths)

    high_level_system, parameter_environment_namespace = HighLevelSystem.from_dict_file(pslk_path, system_json)
    high_level_system.flatten_subsystems()
    for block in high_level_system.blocks:
        if block.is_in_submodel:
            update_ports(block, block_library_plugins, pslk_path)
    high_level_system.propagate_and_validate_port_types()

    # Compile each high-level block
    block_structs: Dict[str, LowLevelBlockStructure] = {}
    for block in high_level_system.blocks:
        ll_struct = compile_high_level_block(block, block_library_plugins, pslk_path)
        block_structs[block.id] = ll_struct

    log.debug("High level blocks compiled")

    # Collect all low-level blocks and links
    all_blocks: List[LowLevelBlock] = []
    all_links: List[LowLevelLink] = []
    port_maps: Dict[str, Dict[str, Any]] = {}

    for block_id, struct in block_structs.items():
        all_blocks.extend(struct.blocks)
        all_links.extend(struct.links)
        port_maps[block_id] = struct.port_map

    descriptions = {block.id: block.description for block in high_level_system.blocks}

    # Now resolve high-level links to low-level links using port maps
    for link in high_level_system.links:
        src_id = link.source_id
        src_port = link.source_port

        src_map = port_maps.get(src_id, {})
        src_ll = src_map.get(("output", src_port))
        if not src_ll:
            raise RuntimeError(
                f"Cannot resolve link '{link.id}': block {descriptions.get(src_id, src_id)} has no output port {src_port}"
            )

        src_block_id, src_port_idx = src_ll

        # Each target in the multi-target structure becomes a low-level link
        for segment_id, tgt_info in link.target_nodes.items():
            tgt_id = tgt_info.target_id
            tgt_port = tgt_info.port

            tgt_map = port_maps.get(tgt_id, {})
            tgt_ll = tgt_map.get(("input", tgt_port))
            if tgt_ll is None:
                raise RuntimeError(
                    f"Cannot resolve link '{link.id}' (segment {segment_id}): "
                    f"block {descriptions.get(tgt_id, tgt_id)} has no input port {tgt_port}"
                )

            for i, (tgt_block_id, tgt_port_idx) in enumerate(tgt_ll if isinstance(tgt_ll, list) else [tgt_ll]):
                link_id = f"{link.id}_{segment_id}" + (f"_{i}" if i > 0 else "")  # ensure uniqueness
                all_links.append(LowLevelLink(
                    id=link_id,
                    name=link_id,
                    source_block_id=src_block_id,
                    source_port_idx=src_port_idx,
                    destination_block_id=tgt_block_id,
                    destination_port_idx=tgt_port_idx,
                ))

    # Prepare YAML output with formatted properties
    output = {
        "Blocks": [serialize_block(block) for block in all_blocks],
        "Links": [link.to_dict() for link in all_links],
    }

    with open(output_yaml_path, "w") as f:
        yaml.dump(output, f, sort_keys=False)

# Example usage:
# compile_pslk_to_yaml("test_json.pslk", "toolkit_config.yaml", "output_system.yaml")
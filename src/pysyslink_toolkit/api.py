import asyncio
import dataclasses
import json
import os
import pathlib
import runpy
import tempfile
import traceback
import yaml
from typing import Any, Callable, Dict, List, Sequence

from pysyslink_toolkit.ConfigurationFiles import get_configuration_file
from pysyslink_toolkit.SubsystemRenderInformation import SubsystemRenderInformation
from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.HighLevelSystem import HighLevelSystem, get_flattened_id
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlockStructure
from pysyslink_toolkit.BlockHtmlError import BlockHtmlError
from pysyslink_toolkit.BlockRenderInformation import BlockRenderInformation, BlockShape
from pysyslink_toolkit.block_palette.BlockPalette import BlockReference, organize_block_palette, parse_block_palette_config
from pysyslink_toolkit.block_libraries.BlockCatalog import get_block_catalog
from pysyslink_toolkit.block_libraries.BlockLibraryPlugin import BlockLibraryPlugin
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import BlockLibraryConfig
from pysyslink_toolkit.block_libraries.ParseBlockLibraries import load_block_library_plugins_from_paths, resolve_block_libraries
from pysyslink_toolkit.compile_system import compile_pslk_to_yaml
from pysyslink_toolkit.SignalNames import get_input_signal_names
from pysyslink_toolkit.simulate_system import simulate_system
from pysyslink_toolkit.simulation_options.SimulationOptions import get_output_path, load_simulation_options
from pysyslink_toolkit.TextFileManager import load_yaml_file
from pysyslink_toolkit.subsystems.SubsystemRenderInfoManager import _get_subsystem_render_information
from pysyslink_toolkit.submodels.Submodel import (
    get_submodel_path_of_block, is_submodel_block, is_submodel_file, load_submodel_of_block, make_block_paths_absolute
)
from pysyslink_toolkit.submodels import SubmodelContext as submodel_context
from pysyslink_toolkit.submodels.SubmodelContext import SubmodelContext
from pysyslink_toolkit.submodels.SubmodelRenderInformation import get_submodel_render_information
from pysyslink_toolkit.toolkit_config.ParseToolkitConfig import parse_toolkit_config
from pysyslink_toolkit.logs import get_logger

compile_log = get_logger("compile")
render_log = get_logger("render")
run_log = get_logger("run")

class CompilationError(RuntimeError):
    """The model could not be compiled. The reason is already in the log."""

def compile_system(toolkit_config_path: str | None, pslk_path: str, output_yaml_path: str) -> str:
    """
    Compile a high-level system (dict) to a low-level system (dict).
    """

    try:
        compile_pslk_to_yaml(pslk_path, toolkit_config_path, output_yaml_path)
        return 'success'
    except Exception as e:
        compile_log.error("Compilation failed: %s", e)
        compile_log.debug("Details of the error:", exc_info=True)
        return 'failure: {}'.format(traceback.format_exc())

async def run_simulation(toolkit_config_path: str | None, low_level_system: str, sim_options: str, 
                   display_callback: Callable = None) -> dict:
    """
    Run a simulation asynchronously (dummy implementation).
    """
    # This is a placeholder. You would implement your simulation logic here.
    # For now, just return a dummy result.


    run_log.debug("Calling simulation")
    result = await simulate_system(
        system_yaml_path=low_level_system,
        sim_options_yaml_path=sim_options,
        display_callback=display_callback
    )
    run_log.debug("Simulation done")

    return result

async def compile_and_run_simulation(
    toolkit_config_path: str | None, pslk_path: str, low_level_system_yaml_path: str, sim_config_path: str | None = None
) -> dict:
    """
    Compile and simulate a model. The options that are not in the file of the simulation options have their default values.
    """
    run_log.debug("Model to simulate: %s", pslk_path)
    pslk_base, pslk_ext = os.path.splitext(pslk_path)
    if pslk_ext.lower() == ".pslk":
        default_low_level = pslk_base + "_low_level_system.yaml"
    else:
        default_low_level = pslk_path + "_low_level_system.yaml"

    run_log.debug("Low-level system YAML path: %s", low_level_system_yaml_path)

    options = load_simulation_options(sim_config_path, pslk_path)
    run_log.debug("Simulation options: %s", options)

    # Compile high-level to low-level YAML
    result = compile_system(
        toolkit_config_path,
        pslk_path,
        low_level_system_yaml_path
    )

    if result != 'success':
        raise CompilationError(f"Compilation failed with message: {result}")


    # The engine needs a file with all the options
    with tempfile.TemporaryDirectory() as directory:
        options_path = os.path.join(directory, "simulation_options.yaml")
        with open(options_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(options, f, sort_keys=False, allow_unicode=True)
        return await run_simulation(toolkit_config_path, low_level_system_yaml_path, options_path)

def get_available_block_libraries(toolkit_config_path: str | None) -> List[BlockLibraryConfig]:
    """
    Return all available libraries and blocks from loaded plugins.
    """
    toolkit_config = parse_toolkit_config(toolkit_config_path)
    block_library_plugins = load_block_library_plugins_from_paths(toolkit_config.plugin_paths)
    libraries: list[BlockLibraryConfig] = []
    for plugin in block_library_plugins:
        libraries.extend(plugin.block_library_plugin_config.blockLibraries)
    return resolve_block_libraries(libraries)

def get_available_block_libraries_with_previews(
    toolkit_config_path: str | None
) -> List[Dict[str, Any]]:
    toolkit_config = parse_toolkit_config(toolkit_config_path)
    plugins = load_block_library_plugins_from_paths(toolkit_config.plugin_paths)

    libraries = [
        library
        for plugin in plugins
        for library in plugin.block_library_plugin_config.blockLibraries
    ]
    resolved_libraries = resolve_block_libraries(libraries)
    library_data = [dataclasses.asdict(library) for library in resolved_libraries]

    for library, resolved_library, serialized_library in zip(
        libraries, resolved_libraries, library_data
    ):
        for block_type, resolved_block_type, serialized_block_type in zip(
            library.blockTypes,
            resolved_library.blockTypes,
            serialized_library["blockTypes"],
        ):
            configuration_values = {}
            for config_value in block_type.configurationValues.values():
                value = config_value.defaultValue
                if value is None:
                    value = (
                        [1]
                        if config_value.type.endswith("[]")
                        else 1
                    )
                configuration_values[config_value.name] = value

            input_ports, output_ports = block_type.get_port_number(configuration_values)
            if block_type.inputPortTypes:
                input_port_types = block_type.get_port_types(configuration_values)[0]
            else:
                input_port_types = []
            if block_type.outputPortTypes:
                output_port_types = block_type.get_port_types(configuration_values)[1]
            else:
                output_port_types = []
            input_port_labels, output_port_labels = block_type.get_port_labels(configuration_values)

            render_information = BlockRenderInformation()
            render_information.shape = block_type.blockShape or BlockShape.square
            if block_type.blockWidth is not None:
                render_information.default_width = block_type.blockWidth
            if block_type.blockHeight is not None:
                render_information.default_height = block_type.blockHeight
            render_information.text = block_type.get_block_text(
                configuration_values,
                block_type.name,
            )
            render_information.input_ports = input_ports
            render_information.output_ports = output_ports
            render_information.input_port_types = input_port_types
            render_information.output_port_types = output_port_types
            render_information.input_port_labels = input_port_labels
            render_information.output_port_labels = output_port_labels
            serialized_block_type["previewRenderInformation"] = render_information.to_dict()

    return library_data

def get_block_palette(
    toolkit_config_path: str | None, libraries: List[Dict[str, Any]] | None = None
) -> Dict[str, Any]:
    """
    Return the available blocks organized in the categories of the block palette.

    The result of get_available_block_libraries_with_previews can be given as libraries, to avoid loading
    the plugins again.
    """
    toolkit_config = parse_toolkit_config(toolkit_config_path)
    palette_config = parse_block_palette_config(toolkit_config.block_palette_path)
    if libraries is None:
        libraries = [dataclasses.asdict(library) for library in get_available_block_libraries(toolkit_config_path)]
    return organize_block_palette(palette_config, [
        BlockReference(library["name"], block_type["name"])
        for library in libraries
        for block_type in library["blockTypes"]
    ])

def export_block_catalog(toolkit_config_path: str | None, output_path: str) -> int:
    """
    Write a JSON file with the description of all the available blocks: their properties, their ports and their category in
    the palette. The documentation is generated from it. Return the number of blocks.
    """
    toolkit_config = parse_toolkit_config(toolkit_config_path)
    libraries = [
        library
        for plugin in load_block_library_plugins_from_paths(toolkit_config.plugin_paths)
        for library in plugin.block_library_plugin_config.blockLibraries
    ]
    catalog = get_block_catalog(libraries, get_block_palette(toolkit_config_path))
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return len(catalog["blocks"])

def _load_variables(pslk_path: str, context: SubmodelContext | None, use_block_values: bool = False) -> Dict[str, Any]:
    if is_submodel_file(pslk_path):
        return submodel_context.get_submodel_variables(pslk_path, context or SubmodelContext(), use_block_values)
    return submodel_context.load_model_variables(pslk_path)

def _load_system(path: str) -> Dict[str, Any]:
    """The content of a model or a submodel, that is empty in a new file"""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return json.loads(text) if text.strip() else {}

def _create_block(
    block_data: Dict[str, Any], variables: Dict[str, Any], pslk_path: str, context: SubmodelContext | None,
    only_to_draw: bool = False
) -> HighLevelBlock:
    block = HighLevelBlock.from_dict(block_data, variables, only_to_draw)
    if is_submodel_file(pslk_path):
        make_block_paths_absolute(block.properties, os.path.dirname(os.path.abspath(pslk_path)))
        block.edited_submodel = (os.path.abspath(pslk_path), context or SubmodelContext())
    return block

def get_submodel_path(block_data: Dict[str, Any], pslk_path: str, context: SubmodelContext | None = None) -> str | None:
    """
    Return the absolute path of the file of a submodel block, that may not exist, or None if it is not selected.
    """
    return get_submodel_path_of_block(block_data, _load_variables(pslk_path, context), os.path.dirname(os.path.abspath(pslk_path)))

def get_mask_html(pslk_path: str, context: SubmodelContext | None = None) -> str:
    """
    Return the html with the variables of the mask and the initialization script of a submodel.
    """
    try:
        return submodel_context.get_mask_html(pslk_path, context or SubmodelContext())
    except Exception as e:
        raise BlockHtmlError(str(e)) from e

def get_block_render_information(
    toolkit_config_path: str | None, block_data: Dict[str, Any], pslk_path: str, context: SubmodelContext | None = None
) -> BlockRenderInformation:
    """
    Return render information for a block. The expressions that can not be evaluated are shown as they are written, and
    get_block_html gives their errors.

    If pslk_path is a submodel, the context is where it is used, and its parameters have the default values.
    """
    toolkit_config = parse_toolkit_config(toolkit_config_path)
    parameter_environment_dict = _load_variables(pslk_path, context)

    if is_submodel_block(block_data):
        return get_submodel_render_information(block_data, parameter_environment_dict, pslk_path)

    block_library_plugins = load_block_library_plugins_from_paths(toolkit_config.plugin_paths)
    block = _create_block(block_data, parameter_environment_dict, pslk_path, context, only_to_draw=True)
    render_log.debug("Block data for render: %s", block_data)
    render_log.debug("Looking for render info on block: %s, %s, %s", block.block_library, block.block_type, block.label)
    model_path = context.pslk_path if context and context.pslk_path else pslk_path
    return _get_render_information_for_block(block, model_path, block_library_plugins)

def _get_render_information_for_block(
    block: HighLevelBlock,
    pslk_path: str,
    block_library_plugins: List[BlockLibraryPlugin],
) -> BlockRenderInformation:
    for plugin in block_library_plugins:
        try:
            render_log.debug("Testing plugin %s", plugin.block_library_plugin_config.pluginName)
            render_info = plugin.get_block_render_information(block, pslk_path)
            if len(render_info.additional_properties) > 0:
                render_log.debug("Plugin %s returned additional properties: %s", plugin.block_library_plugin_config.pluginName, render_info.additional_properties)
            return render_info
        except NotImplementedError as e:
            render_log.debug("Not implemented error happened: %s", e)
            continue
        except Exception as e:
            raise RuntimeError(f"Error drawing block {block.description}: {e}") from e
    raise RuntimeError(f"No plugin could draw block {block.description}")

def get_subsystem_render_information(
    toolkit_config_path: str | None, subsystem_data: Dict[str, Any], pslk_path: str, context: SubmodelContext | None = None
) -> SubsystemRenderInformation:
    """
    Return render information for a subsystem.
    """
    toolkit_config = parse_toolkit_config(toolkit_config_path)
    parameter_environment_dict = _load_variables(pslk_path, context)
    
    subsystem_render_info = _get_subsystem_render_information(toolkit_config, parameter_environment_dict, subsystem_data, pslk_path)
    return subsystem_render_info
    

def _check_submodel_block(block_data: Dict[str, Any], variables: Dict[str, Any], directory: str) -> None:
    """Shows the errors of the parameters of a submodel"""
    try:
        submodel = load_submodel_of_block(block_data, variables, directory)
        if submodel is not None:
            submodel.get_variables(submodel.get_parameters(block_data.get("properties", {}), variables, directory), variables)
    except Exception as e:
        raise BlockHtmlError(str(e)) from e

def get_results_path(pslk_path: str, context: SubmodelContext | None = None) -> str | None:
    """
    Return the file with the results of the simulation that the html of the blocks shows, that may not exist. The html is
    another one when it changes. For a submodel it is the file of the model of the context, or None if there is not one.
    """
    if context and context.pslk_path and context.block_ids:
        pslk_path = context.pslk_path
    return None if is_submodel_file(pslk_path) else get_output_path(_load_system(pslk_path), pslk_path)

def get_block_html(
    toolkit_config_path: str | None, block_data: Dict[str, Any], pslk_path: str, parent_ids: Sequence[str] = (),
    context: SubmodelContext | None = None, theme: str = "light"
) -> str:
    """
    Return the html of a block, like the plot of a scope.

    parent_ids are the subsystems where the block is, from the outside to the inside. The results of the simulation have
    them as part of the id of the block.

    If pslk_path is a submodel, the context is the block whose results are shown.

    The theme is the one where the html is shown, "light" or "dark".
    """
    model_path = pslk_path
    block_id, parent_ids_in_file = str(block_data["id"]), parent_ids
    if context and context.pslk_path and context.block_ids:
        model_path = context.pslk_path
        parent_ids = [*context.block_ids, *parent_ids]
    block_data = {**block_data, "id": get_flattened_id(parent_ids, str(block_data["id"]))}
    toolkit_config = parse_toolkit_config(toolkit_config_path)

    parameter_environment_dict = _load_variables(pslk_path, context, use_block_values=True)

    if is_submodel_block(block_data):
        _check_submodel_block(block_data, parameter_environment_dict, os.path.dirname(os.path.abspath(pslk_path)))
        return f"No HTML for block {block_data['label']}"

    block_library_plugins = load_block_library_plugins_from_paths(toolkit_config.plugin_paths)
    try:
        block = _create_block(block_data, parameter_environment_dict, pslk_path, context)
    except ValueError as e:
        raise BlockHtmlError(str(e)) from e
    block.input_signal_names = get_input_signal_names(
        _load_system(pslk_path), parent_ids_in_file, block_id, block.input_ports
    )
    block.theme = theme
    for plugin in block_library_plugins:
        try:
            return plugin.get_block_html(block, model_path)
        except NotImplementedError:
            continue
        except BlockHtmlError:
            raise
        except Exception as e:
            raise RuntimeError(f"Error getting the html of block {block.description}: {e}") from e
    raise RuntimeError(f"No plugin could provide the html of block {block.description}")

from copy import deepcopy
import importlib
from importlib import resources
import inspect
import pathlib
from typing import Any, Dict, List, Tuple
import os
import glob
import yaml

from dacite import from_dict, Config

from pysyslink_toolkit.PortType import PortType
from pysyslink_toolkit.TextFileManager import load_yaml_file
from pysyslink_toolkit.block_libraries.BlockLibraryPlugin import BlockLibraryPlugin
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import (
    BlockLibraryPluginConfig,
    BlockLibraryPluginType,
    BlockLibraryConfig,
    BlockTypeConfig,
    ConfigurationValue
)
from pysyslink_toolkit.BlockRenderInformation import BlockShape
from pysyslink_toolkit.block_libraries.CoreBlockLibraryPlugin import CoreBlockLibraryPlugin
from pysyslink_toolkit.toolkit_config.ParseToolkitConfig import parse_toolkit_config
from pysyslink_toolkit.logs import get_logger

log = get_logger("libraries")

DACITE_CONFIG = Config(
    cast=[BlockLibraryPluginType, BlockShape],
    type_hooks={
        PortType: PortType.from_dict
    }
)


# Options of the property editor that can be written next to the type of a configuration value, or in its metadata
_PROPERTY_METADATA_KEYS = (
    "label", "description", "options", "min", "max", "step", "unit", "readonly", "language", "filters", "visibleWhen",
)


def normalize_block_type(block_type_dict: dict) -> dict:
    """Prepare block type dict so it matches BlockTypeConfig."""

    config_values = block_type_dict.get("configurationValues", [])
    config_dict = {}

    for cv in config_values:
        name = cv["name"]
        metadata = {key: cv.pop(key) for key in _PROPERTY_METADATA_KEYS if key in cv}
        if metadata:
            cv["metadata"] = {**metadata, **cv.get("metadata", {})}
        config_dict[name] = cv

    block_type_dict["configurationValues"] = config_dict

    if "description" in block_type_dict:
        block_type_dict["metadata"] = {"description": block_type_dict.pop("description"), **block_type_dict.get("metadata", {})}

    # Accept legacy shape configuration while preferring top-level fields.
    render_info = block_type_dict.pop("renderInformation", None)
    if render_info:
        for key in ("blockShape", "blockWidth", "blockHeight"):
            if key not in block_type_dict and key in render_info:
                block_type_dict[key] = render_info[key]

    return block_type_dict


def _normalize_plugin_dict(data: dict) -> dict:
    """Normalize YAML structure before dacite deserialization."""
    plugin_type = data.get("pluginType")

    for i, common_block_type in enumerate(data.get("commonBlocks", [])):
        data["commonBlocks"][i] = normalize_block_type(common_block_type)

    for library in data.get("blockLibraries", []):
        if plugin_type is not None and "pluginType" not in library:
            library["pluginType"] = plugin_type

        for i, block_type in enumerate(library.get("blockTypes", [])):
            library["blockTypes"][i] = normalize_block_type(block_type)

    return data

def _solve_block_library_config_common_blocks(plugin: BlockLibraryPluginConfig) -> BlockLibraryPluginConfig:
    """
    Resolve `commonBlocks` inheritance.

    A block type may declare:
        commonBlock: "<name>"

    Then the referenced common block acts as a base definition.

    Rules:
    - Child values override parent values
    - configurationValues are merged by key
    - metadata is merged (child overrides parent keys)
    - Missing scalar properties are inherited
    - Port type dictionaries are merged (child overrides same keys)
    """

    # ---------------------------------------------------------
    # Build lookup of common blocks by name
    # ---------------------------------------------------------
    common_map: dict[str, BlockTypeConfig] = {}

    for common in plugin.commonBlocks:
        common_map[common.name] = common

    # ---------------------------------------------------------
    # Resolve all libraries
    # ---------------------------------------------------------
    solved_libraries: list[BlockLibraryConfig] = []

    for library in plugin.blockLibraries:
        solved_blocks: list[BlockTypeConfig] = []

        for block in library.blockTypes:
            solved_blocks.append(
                _solve_single_block_with_common(block, common_map)
            )

        solved_libraries.append(
            BlockLibraryConfig(
                name=library.name,
                pluginType=plugin.pluginType,
                blockTypes=solved_blocks,
                metadata=deepcopy(library.metadata),
            )
        )

    return BlockLibraryPluginConfig(
        pluginName=plugin.pluginName,
        pluginType=plugin.pluginType,
        blockType=plugin.blockType,
        yaml_filename=plugin.yaml_filename,
        commonBlocks=deepcopy(plugin.commonBlocks),
        blockLibraries=solved_libraries,
        metadata=deepcopy(plugin.metadata),
    )


def _solve_single_block_with_common(block: BlockTypeConfig, common_map: dict[str, BlockTypeConfig]) -> BlockTypeConfig:
    """
    Resolve one block against its commonBlock base.
    """

    common_name = block.commonBlock

    if not common_name:
        return deepcopy(block)

    if common_name not in common_map:
        raise ValueError(
            f"Block '{block.name}' references unknown commonBlock "
            f"'{common_name}'"
        )

    base = common_map[common_name]

    # ---------------------------------------------------------
    # Merge configuration values
    # ---------------------------------------------------------
    merged_config = deepcopy(base.configurationValues)
    merged_config.update(deepcopy(block.configurationValues))

    # ---------------------------------------------------------
    # Merge metadata
    # ---------------------------------------------------------
    merged_metadata = deepcopy(base.metadata)
    merged_metadata.update(deepcopy(block.metadata))

    # ---------------------------------------------------------
    # Merge port type definitions
    # ---------------------------------------------------------
    merged_input_types = deepcopy(base.inputPortTypes)
    merged_input_types.update(deepcopy(block.inputPortTypes))

    merged_output_types = deepcopy(base.outputPortTypes)
    merged_output_types.update(deepcopy(block.outputPortTypes))

    merged_input_labels = deepcopy(block.inputPortLabels)

    merged_output_labels = deepcopy(block.outputPortLabels)
    
    # ---------------------------------------------------------
    # Child overrides parent when explicitly set
    # ---------------------------------------------------------
    solved = BlockTypeConfig(
        name=block.name,

        inputPortNumber=block.inputPortNumber,

        outputPortNumber=block.outputPortNumber,

        inputPortTypes=merged_input_types,
        outputPortTypes=merged_output_types,

        inputPortLabels=merged_input_labels,
        outputPortLabels=merged_output_labels,

        configurationValues=merged_config,

        blockShape=(
            block.blockShape
            if block.blockShape is not None
            else base.blockShape
        ),

        blockWidth=(
            block.blockWidth
            if block.blockWidth is not None
            else base.blockWidth
        ),

        blockHeight=(
            block.blockHeight
            if block.blockHeight is not None
            else base.blockHeight
        ),

        blockText=(
            block.blockText
            if block.blockText is not None
            else base.blockText
        ),

        blockTextExpression=(
            block.blockTextExpression
            if block.blockTextExpression is not None
            else base.blockTextExpression
        ),

        metadata=merged_metadata,
    )

    return solved


# The definitions of the plugins that were read, with the time and the size of their files. The editor needs the plugins
# for each block that it draws, and reading these files is most of the time of loading them.
_definitions: Dict[str, Tuple[Tuple[int, int], Dict[str, Any]]] = {}


def _load_plugin_definition(file_path: str) -> Dict[str, Any]:
    status = os.stat(file_path)
    version = (status.st_mtime_ns, status.st_size)
    if file_path not in _definitions or _definitions[file_path][0] != version:
        _definitions[file_path] = (version, load_yaml_file(file_path))
    return deepcopy(_definitions[file_path][1])  # The configurations are modified after reading them


def _parse_block_library_configs_from_paths(paths: List[str]) -> List[BlockLibraryPluginConfig]:

    plugin_configs: List[BlockLibraryPluginConfig] = []

    yaml_files: List[str] = []
    seen_yaml_paths: set[str] = set()

    for path in paths:
        log.debug("Looking for plugins in %s", path)
        for file_path in glob.glob(
            os.path.join(path, "**", "*.pslkblp.yaml"), recursive=True
        ):
            canonical_path = os.path.realpath(file_path)
            if canonical_path not in seen_yaml_paths:
                yaml_files.append(file_path)
                seen_yaml_paths.add(canonical_path)
    
    for file_path in yaml_files:
        data = _load_plugin_definition(file_path)

        data = _normalize_plugin_dict(data)

        try:
            plugin = from_dict(
                data_class=BlockLibraryPluginConfig,
                data=data,
                config=DACITE_CONFIG
            )
            plugin.yaml_filename = file_path
        except Exception as e:
            raise RuntimeError(f"Error wile loading plugin config from file: {file_path}. Error from dacite: {e}")
        
        solved_plugin = _solve_block_library_config_common_blocks(plugin)

        plugin_configs.append(solved_plugin)

    return plugin_configs

def _get_default_dir_from_package() -> str | None:
    try:
        pkg_files = resources.files("pysyslink_toolkit") / "block_libraries" / "system"
        # resources.files may not be a real filesystem path; use as_file to get a temp dir
        with resources.as_file(pkg_files) as p:
            if p.exists():
                return str(p)
    except Exception:
        return None

def load_block_library_plugins_from_paths(paths: List[str]) -> list[BlockLibraryPlugin]:
    default_path = _get_default_dir_from_package()
    all_paths = list(paths)
    if default_path:
        all_paths.insert(0, default_path)
    all_paths.append('/usr/local/lib/pysyslink_plugins/toolkit_block_libraries')
    all_paths.append('/usr/lib/pysyslink_plugins/toolkit_block_libraries')
    all_paths.append('~/.local/lib/pysyslink_plugins/toolkit_block_libraries')


    plugin_configs = _parse_block_library_configs_from_paths(all_paths)
    
    plugins: list[BlockLibraryPlugin] = []
    
    for plugin_config in plugin_configs:
        if plugin_config.pluginType in (BlockLibraryPluginType.HighLevelBlockLibrary, BlockLibraryPluginType.SystemLibrary):
            python_filename = plugin_config.metadata["pythonFilename"]
            py_path = pathlib.Path(plugin_config.yaml_filename).parent / python_filename
            module_name = py_path.stem # py_path.stem is correct, it returns the module name
            try: 
                plugins.append(load_high_level_plugin_from_file(py_path, module_name, plugin_config))
                log.debug("Loaded plugin: %s from %s", plugin_config.pluginName, py_path)
            except ImportError as e:
                log.warning("The plugin %s could not be loaded from %s, its blocks are not available: %s", plugin_config.pluginName, py_path, e.msg)
        elif plugin_config.pluginType == BlockLibraryPluginType.CoreBlockLibrary:
            plugins.append(CoreBlockLibraryPlugin(plugin_config))
            log.debug("Loaded core plugin: %s from %s", plugin_config.pluginName, plugin_config.yaml_filename)

            
    return plugins

def resolve_block_libraries(libraries: List[BlockLibraryConfig]) -> List[BlockLibraryConfig]:
    """
    Resolve block libraries, by calculating the default port numbers based on the default config values.
    This is needed for block rendering during instantiation, the frontend don't know to resolve port numbers.
    """
    resolved_libraries: List[BlockLibraryConfig] = []

    for lib in libraries:
        resolved_block_types: List[BlockTypeConfig] = []

        for block in lib.blockTypes:
            # 1. Build configuration values dict
            config_values: Dict[str, Any] = {}

            for name, cfg in block.configurationValues.items():
                if cfg.defaultValue is not None:
                    config_values[name] = cfg.defaultValue
                else:
                    # Fallbacks based on type
                    if cfg.type.endswith("[]"):
                        config_values[name] = [1]
                    elif cfg.type in ("int", "float"):
                        config_values[name] = 1
                    else:
                        config_values[name] = 1  # safe fallback

            # 2. Resolve ports
            try:
                input_ports, output_ports = block.get_port_number(config_values)
            except Exception as e:
                raise ValueError(
                    f"Error resolving block '{block.name}' in library '{lib.name}': {e}"
                )

            # 3. Create resolved copy
            resolved_block = BlockTypeConfig(
                name=block.name,
                inputPortNumber=input_ports,
                outputPortNumber=output_ports,
                configurationValues=block.configurationValues,
                blockShape=block.blockShape,
                blockWidth=block.blockWidth,
                blockHeight=block.blockHeight,
                blockText=block.blockText,
                blockTextExpression=block.blockTextExpression,
                metadata=block.metadata.copy(),
            )

            resolved_block_types.append(resolved_block)

        resolved_lib = BlockLibraryConfig(
            name=lib.name,
            pluginType=lib.pluginType,
            blockTypes=resolved_block_types,
            metadata=lib.metadata.copy(),
        )

        resolved_libraries.append(resolved_lib)

    return resolved_libraries

def load_high_level_plugin_from_file(path: pathlib.Path, module_name: str, plugin_config: BlockLibraryPluginConfig) -> BlockLibraryPlugin:

    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if not spec or not spec.loader:
        raise ImportError(f"Cannot load module from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    # Find a subclass of Plugin in the module
    for name, obj in inspect.getmembers(module, inspect.isclass):
        if issubclass(obj, BlockLibraryPlugin) and obj is not BlockLibraryPlugin:
            return obj(plugin_config)  # Instantiate and return the plugin

    raise ImportError(f"No subclass of Plugin found in {path}")
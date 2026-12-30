"""
Submodels: systems saved in their own .spslk file, that can be used as a block in other systems.

The file is like the one of a model, but instead of the paths of the simulation options, the toolkit configuration and
the initialization script, that are the ones of the model that uses it, it has:

- mask: text in YAML, with the parameters of the block and how it is drawn. The syntax is the one of a block type of a plugin.
- initialization_script: text in Python, that can compute more variables from the parameters.
"""
import copy
import json
import keyword
import os
import traceback
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

import numpy as np
import yaml
from dacite import from_dict

from pysyslink_toolkit.HighLevelBlock import describe_block_data
from pysyslink_toolkit.PropertyExpressions import (
    UnevaluatedExpression, evaluate_property, evaluate_property_to_draw, has_text_expression, is_path
)
from pysyslink_toolkit.block_libraries.BlockLibraryPluginConfig import BlockTypeConfig, ConfigurationValue
from pysyslink_toolkit.block_libraries.ParseBlockLibraries import DACITE_CONFIG, normalize_block_type

SUBMODEL_EXTENSION = ".spslk"
SUBMODEL_LIBRARY = "subsystems_library"
SUBMODEL_BLOCK_TYPE = "submodel"
SUBMODEL_PATH_PROPERTY = "SubmodelPath"

_MASK_KEYS = ("configurationValues", "blockText", "blockTextExpression", "blockShape", "blockWidth", "blockHeight")


def is_submodel_file(path: str) -> bool:
    return os.path.splitext(path)[1].lower() == SUBMODEL_EXTENSION


def is_submodel_block(block_data: Dict[str, Any]) -> bool:
    return block_data.get("blockLibrary") == SUBMODEL_LIBRARY and block_data.get("blockType") == SUBMODEL_BLOCK_TYPE


def make_paths_absolute(value: Any, property_type: str, directory: str) -> Any:
    """The value of a property, after resolving its relative paths if it has any"""
    if not is_path(property_type):
        return value
    if isinstance(value, (list, tuple)):
        return [make_paths_absolute(path, property_type, directory) for path in value]
    if not isinstance(value, str) or not value or value.startswith("~") or isinstance(value, UnevaluatedExpression):
        return value
    return os.path.normpath(os.path.join(directory, value))


def make_block_paths_absolute(properties: Dict[str, Dict[str, Any]], directory: str) -> None:
    """The plugins only know the folder of the model, and not the one of the submodel where the block is"""
    for entry in properties.values():
        entry["value"] = make_paths_absolute(entry["value"], entry["type"], directory)


def _parse_mask(text: str, name: str) -> BlockTypeConfig:
    try:
        data = yaml.safe_load(text) or {}
        if not isinstance(data, dict):
            raise ValueError("it must have a mapping, like 'configurationValues: [...]'")
        unknown_keys = [str(key) for key in data if key not in _MASK_KEYS]
        if unknown_keys:
            raise ValueError(f"unknown keys: {', '.join(unknown_keys)}. Allowed keys: {', '.join(_MASK_KEYS)}")

        values = data["configurationValues"] = data.get("configurationValues") or []
        if not isinstance(values, list):
            raise ValueError("'configurationValues' must be a list")
        defaults = {}
        for i, value in enumerate(values):
            if not isinstance(value, dict) or not isinstance(value.get("name"), str) or not isinstance(value.get("type"), str):
                raise ValueError(f"the parameter {i + 1} needs a name and a type")
            parameter = value["name"]
            if not parameter.isidentifier() or keyword.iskeyword(parameter) or parameter == SUBMODEL_PATH_PROPERTY:
                raise ValueError(f"'{parameter}' can not be the name of a parameter")
            if parameter in defaults:
                raise ValueError(f"there is more than one parameter named '{parameter}'")
            # Any value is valid, as the arrays can have both numbers and expressions
            defaults[parameter] = value.get("defaultValue")
            value["defaultValue"] = None

        mask = from_dict(
            data_class=BlockTypeConfig,
            data={"name": name, **normalize_block_type(data), "inputPortNumber": 0, "outputPortNumber": 0},
            config=DACITE_CONFIG,
        )
        for parameter, default in defaults.items():
            mask.configurationValues[parameter].defaultValue = default
        return mask
    except Exception as e:
        raise ValueError(f"Invalid mask: {e}") from e


def _get_port_labels(blocks: List[Dict[str, Any]], block_type: str) -> List[str]:
    """Labels of the input or output ports, sorted by their index"""
    ports = []
    for block in blocks:
        if block.get("blockLibrary") == SUBMODEL_LIBRARY and block.get("blockType") == block_type:
            index = block.get("properties", {}).get("PortIndex", {}).get("value")
            try:
                ports.append((int(index), str(block.get("label", ""))))
            except (TypeError, ValueError):
                raise ValueError(f"The PortIndex of block {describe_block_data(block)} must be an integer, but it is {index!r}") from None
    ports.sort()
    if [index for index, _ in ports] != list(range(len(ports))):
        raise ValueError(
            f"The {block_type.replace('_', ' ')}s need different indexes, from 0 to {len(ports) - 1}, "
            f"but they are: {', '.join(f'{label} ({index})' for index, label in ports)}"
        )
    return [label for _, label in ports]


def _copy_data(variables: Dict[str, Any]) -> Dict[str, Any]:
    """The variables, with copies of the arrays, so that a submodel does not change the ones of the others"""
    return {
        name: copy.deepcopy(value) if isinstance(value, (list, np.ndarray)) else value
        for name, value in variables.items()
        if not (name.startswith("__") and name.endswith("__"))
    }


@dataclass
class Submodel:
    path: str
    system: Dict[str, Any]  # With the same fields as the one of a model
    mask: BlockTypeConfig
    initialization_script: str

    @property
    def filename(self) -> str:
        return os.path.basename(self.path)

    @property
    def directory(self) -> str:
        return os.path.dirname(self.path)

    # Not checked until they are used, as the ports can have wrong indexes while the submodel is being edited
    @property
    def input_labels(self) -> List[str]:
        return self._get_port_labels("input_port")

    @property
    def output_labels(self) -> List[str]:
        return self._get_port_labels("output_port")

    def _get_port_labels(self, block_type: str) -> List[str]:
        try:
            return _get_port_labels(self.system["blocks"], block_type)
        except ValueError as e:
            raise ValueError(f"The submodel '{self.path}' is not valid: {e}") from e

    def get_parameters(
        self, properties: Dict[str, Dict[str, Any]], variables: Dict[str, Any], directory: str, only_to_draw: bool = False
    ) -> Dict[str, Any]:
        """
        Values of the parameters of the mask in a block.

        Args:
            properties: The ones of the block, as they are in the file.
            variables: The ones of the system where the block is.
            directory: Folder of the file where the block is.
            only_to_draw: Give the expressions that can not be evaluated as UnevaluatedExpression, instead of raising an error.
        """
        parameters = {}
        for name, definition in self.mask.configurationValues.items():
            has_value = name in properties
            # The type is the one of the mask, that may have changed since the block was saved
            entry = {
                "type": definition.type,
                "value": properties[name].get("value") if has_value else definition.defaultValue,
                "metadata": definition.metadata,
            }
            try:
                value = (evaluate_property_to_draw if only_to_draw else evaluate_property)(entry, variables)
            except Exception as e:
                raise ValueError(f"Error evaluating parameter '{name}', with value {entry['value']!r}: {e}") from e
            parameters[name] = make_paths_absolute(value, definition.type, directory if has_value else self.directory)
        return parameters

    def get_variables(self, parameters: Dict[str, Any], variables: Dict[str, Any]) -> Dict[str, Any]:
        """
        Variables for the blocks of the submodel: the ones of the system where it is used, replaced by its parameters,
        and these by the ones of its initialization script.
        """
        return self.run_initialization_script(parameters, variables)[0]

    def run_initialization_script(
        self, parameters: Dict[str, Any], variables: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """All the variables after running the script, and only the ones that it defined"""
        namespace = {**_copy_data(variables), **_copy_data(parameters), "__name__": "__submodel__", "__file__": self.path}
        previous = dict(namespace)
        script_name = f"<initialization script of {self.filename}>"
        try:
            exec(compile(self.initialization_script, script_name, "exec"), namespace)
        except SyntaxError as e:
            raise ValueError(f"Error in line {e.lineno} of the initialization script: {e.msg}") from e
        except Exception as e:
            lines = [frame.lineno for frame in traceback.extract_tb(e.__traceback__) if frame.filename == script_name]
            where = f"line {lines[-1]} of " if lines else ""
            raise ValueError(f"Error in {where}the initialization script: {type(e).__name__}: {e}") from e
        result = _copy_data(namespace)
        return result, {
            name: value for name, value in result.items()
            if name not in previous or previous[name] is not namespace[name]
        }

    def get_mask_parameters(self, directory: str) -> Dict[str, ConfigurationValue]:
        """The parameters of the mask, with default values that are valid for a block of a file of that folder"""
        parameters = copy.deepcopy(self.mask.configurationValues)
        for parameter in parameters.values():
            parameter.defaultValue = self._move_default_path(parameter.defaultValue, parameter.type, directory)
        return parameters

    def _move_default_path(self, value: Any, property_type: str, directory: str) -> Any:
        if not is_path(property_type):
            return value
        if isinstance(value, list):
            return [self._move_default_path(path, property_type, directory) for path in value]
        if not isinstance(value, str) or not value or os.path.isabs(value) or value.startswith("~") or has_text_expression(value):
            return value
        return os.path.relpath(os.path.join(self.directory, value), directory)


def load_submodel(path: str, mask: str | None = None, initialization_script: str | None = None) -> Submodel:
    """The mask and the script replace the ones of the file, if they are given"""
    if not is_submodel_file(path):
        raise ValueError(f"'{path}' is not a submodel, that is a {SUBMODEL_EXTENSION} file")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"The submodel '{path}' does not exist")
    path = os.path.abspath(path)
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        # The files are empty when they are created
        data = json.loads(text) if text.strip() else {}
        if not isinstance(data, dict):
            raise ValueError("it does not have a system")
        system = {
            "simulation_configuration": "", "initialization_python_script_path": "", "toolkit_configuration_path": "",
            **{key: data.get(key) or [] for key in ("blocks", "links", "subsystems")},
        }
        return Submodel(
            path=path,
            system=system,
            mask=_parse_mask(data.get("mask") or "" if mask is None else mask, os.path.splitext(os.path.basename(path))[0]),
            initialization_script=data.get("initialization_script") or "" if initialization_script is None else initialization_script,
        )
    except ValueError as e:
        raise ValueError(f"The submodel '{path}' is not valid: {e}") from e


def get_submodel_path_of_block(block_data: Dict[str, Any], variables: Dict[str, Any], directory: str) -> str | None:
    """Absolute path of the submodel of a block, or None if it was not chosen yet"""
    value = block_data.get("properties", {}).get(SUBMODEL_PATH_PROPERTY, {}).get("value")
    path = evaluate_property({"type": "file", "value": value or ""}, variables)
    return os.path.abspath(make_paths_absolute(path, "file", directory)) if path else None


def load_submodel_of_block(block_data: Dict[str, Any], variables: Dict[str, Any], directory: str) -> Submodel | None:
    """The submodel of a block, or None if it was not chosen yet"""
    path = get_submodel_path_of_block(block_data, variables, directory)
    return load_submodel(path) if path else None

import ast
import enum
import re
from typing import Any, Dict, Tuple
import yaml


from pysyslink_toolkit.HighLevelBlock import HighLevelBlock
from pysyslink_toolkit.PropertyExpressions import UnevaluatedExpression
from pysyslink_toolkit.BlockRenderInformation import BlockShape
from pysyslink_toolkit.LowLevelBlockStructure import LowLevelBlock, LowLevelBlockStructure


from dataclasses import dataclass, field
from typing import List, Optional, Union

from pysyslink_toolkit.PortType import FullySupportedSignalValueType, PortCategory, PortType, PortTypeConfig
from pysyslink_toolkit.block_libraries.SafeEvaluator import SafeEvaluator
from pysyslink_toolkit.logs import get_logger

ports_log = get_logger("ports")
render_log = get_logger("render")

@dataclass
class ConfigurationValue:
    name: str
    defaultValue: Union[float, int, str, complex, bool, 
                        List[float], List[int], List[str], List[complex], List[bool], 
                        List[List[float]], List[List[int]], List[List[str]], List[List[complex]], List[List[bool]], None]
    type: str
    metadata: dict = field(default_factory=dict)

    def to_dict(self):
        return {
            "name": self.name,
            "defaultValue": self.defaultValue,
            "type": self.type,
            "metadata": self.metadata
        }

@dataclass
class PortLabelConfig:
    labels: list[str] | None = None
    generator: str | None = None

@dataclass
class BlockTypeConfig:
    name: str
    inputPortNumber: int | str = "NullForCommonBlock"
    outputPortNumber: int | str = "NullForCommonBlock"

    inputPortTypes: dict[str | int, PortTypeConfig] = field(default_factory=dict)
    outputPortTypes: dict[str | int, PortTypeConfig] = field(default_factory=dict)

    inputPortLabels: PortLabelConfig = field(default_factory=PortLabelConfig)
    outputPortLabels: PortLabelConfig = field(default_factory=PortLabelConfig)

    commonBlock: str | None = None
    configurationValues: Dict[str, ConfigurationValue] = field(default_factory=dict)
    blockShape: BlockShape | None = None
    blockWidth: float | None = None
    blockHeight: float | None = None
    blockText: str | None = None
    blockTextExpression: str | None = None
    metadata: dict = field(default_factory=dict)

    def get_block_text(self, configuration_values: Dict[str, Any], fallback: str) -> str:
        render_log.debug("Getting block text for configuration values: %s", configuration_values)
        render_log.debug("Block text expression: %s, Block text: %s", self.blockTextExpression, self.blockText)
        if self.blockTextExpression is not None:
            try:
                expression = ast.parse(self.blockTextExpression, mode="eval")
                result = SafeEvaluator(dict(configuration_values)).visit(expression)
            except Exception as error:
                # For example, a condition with a variable that is not defined
                unevaluated = [value for value in configuration_values.values() if isinstance(value, UnevaluatedExpression)]
                if unevaluated:
                    return ", ".join(unevaluated)
                raise ValueError(
                    f"Error evaluating block text expression '{self.blockTextExpression}': {error}"
                ) from error

            if not isinstance(result, str):
                raise ValueError(
                    f"Block text expression must resolve to a string, got {type(result).__name__}."
                )
            return result

        return self.blockText if self.blockText is not None else fallback

    def get_port_number(self, configuration_values: Dict[str, any]) -> Tuple[int, int]:
        if self.inputPortNumber == "NullForCommonBlock" or self.outputPortNumber == "NullForCommonBlock":
            raise ValueError("get_port_number called on a common block, or specific block did not override the field correctly")
        
        result = [None, None]
        if type(self.inputPortNumber) is int:
            result[0] = self.inputPortNumber
        else:
            result[0] = self.parse_port_number_expression(self.inputPortNumber, configuration_values)
        
        if type(self.outputPortNumber) is int:
            result[1] = self.outputPortNumber
        else:
            result[1] = self.parse_port_number_expression(self.outputPortNumber, configuration_values)
        
        return tuple(result)
    
    def parse_port_number_expression(self, port_number_expression: str, configuration_values: Dict[str, any]) -> int:
        try:
            tree = ast.parse(port_number_expression, mode="eval")
            evaluator = SafeEvaluator(configuration_values)
            result = evaluator.visit(tree)

            if not isinstance(result, int):
                result = int(result)

            if result < 0:
                raise ValueError("Port number cannot be negative")

            return result

        except Exception as e:
            raise ValueError(
                f"Error parsing expression '{port_number_expression}': {e}"
            )

    def get_port_types(self, configuration_values: Dict[str, Any]) -> Tuple[List[PortType], List[PortType]]:
        """
        Resolve input/output PortTypeConfig into concrete PortType objects.
        Returns:
            (input_port_types, output_port_types)
        """
        input_count, output_count = self.get_port_number(configuration_values)

        input_types = self._resolve_port_type_dict(
            self.inputPortTypes, input_count, configuration_values
        )

        output_types = self._resolve_port_type_dict(
            self.outputPortTypes, output_count, configuration_values, inheritance_group_offset=input_count
        )

        return input_types, output_types

    def _resolve_port_type_dict(self, configs: Dict[str | int, PortTypeConfig], expected_count: int, configuration_values: Dict[str, Any], inheritance_group_offset: int = 0) -> List[PortType]:
        """
        Resolve a port-type dictionary into a list ordered by port index.

        Priority:
            explicit index > range > all > others for unresolved ports
        """

        if expected_count < 0:
            raise ValueError("Port count cannot be negative")

        # initialize unresolved ports
        result: List[PortType | None] = [None] * expected_count

        # Resolve defaults first
        all_cfg = configs.get("all")
        others_cfg = configs.get("others")
        by_configuration_cfg = configs.get("by_configuration")

        all_type = (
            self._resolve_port_type(all_cfg, configuration_values)
            if all_cfg is not None
            else None
        )

        others_type = (
            self._resolve_port_type(others_cfg, configuration_values)
            if others_cfg is not None
            else None
        )

        # Apply "all"
        if all_type is not None:
            for i in range(expected_count):
                result[i] = all_type

        # Apply "by_configuration"
        if by_configuration_cfg is not None:
            configuration_name = by_configuration_cfg.configuration_value

            if not isinstance(configuration_name, str):
                raise ValueError(
                    "'by_configuration' requires a string 'configuration_value'"
                )

            if configuration_name not in configuration_values:
                raise ValueError(
                    f"Configuration value '{configuration_name}' not found"
                )

            configured_values = configuration_values[configuration_name]

            if not isinstance(configured_values, (list, tuple)):
                raise ValueError(
                    f"Configuration value '{configuration_name}' must be a list"
                )

            if len(configured_values) != expected_count:
                raise ValueError(
                    f"Configuration value '{configuration_name}' contains "
                    f"{len(configured_values)} elements, but expected "
                    f"{expected_count}"
                )

            # The remaining properties define the common port configuration.
            base_port_cfg = PortTypeConfig(port_category=by_configuration_cfg.port_category)

            for idx, configured_value in enumerate(configured_values):
                port_type_cfg = base_port_cfg
                port_type_cfg.signal_value_type = configured_value if PortCategory(base_port_cfg.port_category) == PortCategory.fully_supported_signal_value else None
                port_type_cfg.enumeration_name = configured_value if PortCategory(base_port_cfg.port_category) == PortCategory.enumeration else None
                port_type_cfg.structure_name = configured_value if PortCategory(base_port_cfg.port_category) == PortCategory.structure else None
                port_type_cfg.pointing_object_class_name = configured_value if PortCategory(base_port_cfg.port_category) == PortCategory.pointer_to_object else None
                port_type_cfg.other_type_name = configured_value if PortCategory(base_port_cfg.port_category) == PortCategory.other_type else None
                port_type_cfg.supported_port_types_for_inheritance = [configured_value] if PortCategory(base_port_cfg.port_category) == PortCategory.inherited else None
                port_type_cfg.inheritance_group = idx + inheritance_group_offset

                result[idx] = self._resolve_port_type(
                    port_type_cfg,
                    configuration_values
                )


        range_configs: list[tuple[int, int, PortTypeConfig]] = []
        explicit_configs: list[tuple[int, PortTypeConfig]] = []

        for key, cfg in configs.items():
            if key in ("all", "others", "by_configuration"):
                continue

            if isinstance(key, int):
                idx = key
            elif isinstance(key, str) and key.isdigit():
                idx = int(key)
            elif isinstance(key, str):
                port_range = self._parse_port_type_range(key, configuration_values)
                if port_range is None:
                    raise ValueError(f"Invalid port type key: {key}")
                range_configs.append((*port_range, cfg))
                continue
            else:
                raise ValueError(f"Invalid port type key: {key}")

            explicit_configs.append((idx, cfg))

        # Apply ranges before explicit indexes so explicit definitions take precedence.
        for start, end, cfg in range_configs:
            for idx in range(start, end + 1):
                if idx < 0 or idx >= expected_count:
                    raise ValueError(
                        f"Port index {idx} out of range (0..{expected_count - 1})"
                    )
                result[idx] = self._resolve_port_type(cfg, configuration_values)

        # Apply explicit indexes
        for idx, cfg in explicit_configs:
            if idx < 0 or idx >= expected_count:
                raise ValueError(
                    f"Port index {idx} out of range (0..{expected_count - 1})"
                )

            result[idx] = self._resolve_port_type(cfg, configuration_values)

        # Apply "others" to still unresolved ports
        if others_type is not None:
            for i in range(expected_count):
                if result[i] is None:
                    result[i] = others_type

        # Validate all resolved
        unresolved = [i for i, v in enumerate(result) if v is None]
        if unresolved:
            raise ValueError(
                f"Missing port type definitions for ports: {unresolved}"
            )

        ports_log.debug("Resolved port types for configs %s: %s", configs, result)
        return result

    def _parse_port_type_range(
        self, key: str, configuration_values: Dict[str, Any]
    ) -> tuple[int, int] | None:
        for separator in re.finditer("-", key):
            start_expression = key[:separator.start()].strip()
            end_expression = key[separator.end():].strip()
            if not start_expression or not end_expression:
                continue

            try:
                start = SafeEvaluator(configuration_values).visit(
                    ast.parse(start_expression, mode="eval")
                )
                end = SafeEvaluator(configuration_values).visit(
                    ast.parse(end_expression, mode="eval")
                )
                return int(start), int(end)
            except (ArithmeticError, SyntaxError, TypeError, ValueError):
                continue

        return None

    def _resolve_port_type(self, cfg: PortTypeConfig, configuration_values: Dict[str, Any]) -> PortType:
        """
        Resolve one PortTypeConfig into one PortType.
        """

        category = PortCategory(self._resolve_string(cfg.port_category, configuration_values))
        ports_log.debug("Supported port types for inheritance config: %s", cfg.supported_port_types_for_inheritance)

        return PortType(
            port_category=category,
            signal_value_type=(
                self._evaluate_signal_value_type(cfg.signal_value_type_expression, configuration_values)
                if cfg.signal_value_type_expression is not None
                else self._resolve_signal_value_type(cfg.signal_value_type, configuration_values)
            ),
            enumeration_name=self._resolve_string(
                cfg.enumeration_name, configuration_values
            ),
            structure_name=self._resolve_string(
                cfg.structure_name, configuration_values
            ),
            pointing_object_class_name=self._resolve_string(
                cfg.pointing_object_class_name, configuration_values
            ),
            other_type_name=self._resolve_string(
                cfg.other_type_name, configuration_values
            ),
            supported_port_types_for_inheritance=
                [
                    self._resolve_port_type(x, configuration_values) if isinstance(x, PortTypeConfig) else x
                    for x in (cfg.supported_port_types_for_inheritance or [])
                ]
                if cfg.supported_port_types_for_inheritance
                else None
            ,
            inheritance_group=cfg.inheritance_group
        )

    def _resolve_signal_value_type(self, value: str | None, configuration_values: Dict[str, Any]) -> FullySupportedSignalValueType | None:
        if value is None:
            return None

        resolved = self._resolve_string(value, configuration_values)

        if isinstance(resolved, FullySupportedSignalValueType):
            return resolved

        return FullySupportedSignalValueType(resolved)

    def _evaluate_signal_value_type(self, expression: str, configuration_values: Dict[str, Any]) -> FullySupportedSignalValueType:
        try:
            result = SafeEvaluator(dict(configuration_values)).visit(ast.parse(expression, mode="eval"))
            return FullySupportedSignalValueType(result)
        except Exception as e:
            raise ValueError(f"Error evaluating port type expression '{expression}': {e}") from e

    def _resolve_string(self, value: str | None, configuration_values: Dict[str, Any]) -> str | None:
        if value is None:
            return None

        resolved = value

        # Replace every configuration variable occurrence
        for key, val in configuration_values.items():
            resolved = re.sub(rf"\b{re.escape(key)}\b", str(val), resolved)

        return resolved
    

    def get_parameter_types(self, configuration_values: Dict[str, Any]) -> Dict[str, str]:
        parameter_types = {}
        for param_name, config_value in self.configurationValues.items():
            resolved_type = self._resolve_string(config_value.type, configuration_values)
            parameter_types[param_name] = resolved_type
        return parameter_types

    def get_inherited_data_type(self, input_port_types: List[PortType], output_port_types: List[PortType]) -> str | None:
        """Type of the first port whose type is the DataType property, or None if it is not known yet."""
        for configs, port_types in ((self.inputPortTypes, input_port_types), (self.outputPortTypes, output_port_types)):
            for index, port_type in enumerate(port_types):
                config = next((configs[key] for key in (index, str(index), "all", "others") if key in configs), None)
                if config is None or config.signal_value_type != "DataType":
                    continue
                if port_type.port_category == PortCategory.fully_supported_signal_value and port_type.signal_value_type is not None:
                    return port_type.signal_value_type.value
        return None

    def get_port_labels(self, configuration_values):
        input_count, output_count = self.get_port_number(configuration_values)

        return (
            self._resolve_labels(
                self.inputPortLabels,
                input_count,
                configuration_values
            ),
            self._resolve_labels(
                self.outputPortLabels,
                output_count,
                configuration_values
            )
        )

    def _resolve_labels(self, cfg: PortLabelConfig, expected_count, configuration_values):
        ports_log.debug("Calling resolve labels with config %s, configuration values %s", cfg, configuration_values)
        variables = dict(configuration_values)
        variables["PortCount"] = expected_count

        # No labels specified
        if cfg is None:
            return [None] * expected_count

        # -----------------------------------------
        # Static labels
        # -----------------------------------------
        if cfg.labels is not None:
            result = cfg.labels[:expected_count]

        # -----------------------------------------
        # Generated labels
        # -----------------------------------------
        elif cfg.generator is not None:
            tree = ast.parse(cfg.generator, mode="eval")
            evaluator = SafeEvaluator(variables)
            result = evaluator.visit(tree)

        # -----------------------------------------
        # Nothing specified
        # -----------------------------------------
        else:
            return [None] * expected_count

        if not isinstance(result, list):
            raise ValueError("Port label generator must return a list.")

        if len(result) != expected_count:
            raise ValueError(
                f"Port label generator returned {len(result)} labels, "
                f"expected {expected_count}."
            )

        for i, x in enumerate(result):
            if x is not None and not isinstance(x, str):
                raise ValueError(
                    f"Label {i} must be a string or None, got {type(x).__name__}."
                )

        ports_log.debug("Result of resolve labels is: %s", result)
        return result

@dataclass
class BlockLibraryConfig:
    name: str
    pluginType: str
    blockTypes: List[BlockTypeConfig] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

class BlockLibraryPluginType(enum.Enum):
    CoreBlockLibrary = "coreBlockLibrary"
    HighLevelBlockLibrary = "highLevelBlockLibrary"
    SystemLibrary = "systemLibrary"


@dataclass
class BlockLibraryPluginConfig:
    pluginName: str
    pluginType: BlockLibraryPluginType
    blockType: str

    yaml_filename: str | None

    commonBlocks: List[BlockTypeConfig] = field(default_factory=list)

    blockLibraries: List[BlockLibraryConfig] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


    
    
    

    

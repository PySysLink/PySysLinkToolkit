from __future__ import annotations

from typing import Any, Dict, List, Optional

from pysyslink_toolkit.PortType import PortType
from pysyslink_toolkit.PropertyExpressions import evaluate_property, evaluate_property_to_draw


def describe_block(label: Any, block_type: Any, id: Any) -> str:
    """How the messages name a block: the label and the type are for the user, and the id is the only unique one."""
    return f"'{label}' ({block_type}, id {id})"


def describe_block_data(data: Dict[str, Any]) -> str:
    """The same for a block as it is in the file, that may not be valid"""
    return describe_block(data.get("label", ""), data.get("blockType", "unknown type"), data.get("id", "unknown"))


class HighLevelBlock:
    def __init__(
        self,
        id: str,
        label: str,
        input_ports: int,
        input_port_types: List[PortType],
        output_ports: int,
        output_port_types: List[PortType],
        block_library: str,
        block_type: str,
        properties: Dict[str, Dict[str, Any]]
    ):
        self.id = id
        self.label = label
        self.input_ports = input_ports
        self.input_port_types = input_port_types
        self.output_ports = output_ports
        self.output_port_types = output_port_types
        self.block_library = block_library
        self.block_type = block_type
        self.properties = properties
        self.is_in_submodel = False
        # Path and SubmodelContext of the submodel, when its file is open in the editor
        self.edited_submodel = None
        # A SignalName for each input, or None if it does not have a link. Only known by the plugins that give the html.
        self.input_signal_names = [None] * input_ports
        # The one of the editor, "light" or "dark". Only known by the plugins that give the html.
        self.theme = "light"

    @property
    def description(self) -> str:
        return describe_block(self.label, self.block_type, self.id)

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        parameter_environment_namespace: Dict[str, Any],
        only_to_draw: bool = False
    ) -> "HighLevelBlock":
        """
        With only_to_draw, the properties that can not be evaluated have their expression as an UnevaluatedExpression,
        instead of raising an error.
        """
        try:
            return cls._from_dict(data, parameter_environment_namespace, only_to_draw)
        except ValueError as e:
            raise ValueError(f"Error in block {describe_block_data(data)}: {e}") from e

    @classmethod
    def _from_dict(
        cls, data: Dict[str, Any], parameter_environment_namespace: Dict[str, Any], only_to_draw: bool
    ) -> "HighLevelBlock":
        # Required fields validation
        required_fields = [
            "id", "label", "inputPorts", "outputPorts", "inputPortTypes", "outputPortTypes",
            "blockLibrary", "blockType", "properties"
        ]
        missing = [field for field in required_fields if field not in data]
        if missing:
            raise ValueError(f"Missing required fields: {', '.join(missing)}")

        # Type and format checks
        try:
            block_id = str(data["id"])
            label = str(data["label"])
            input_ports = int(data["inputPorts"])
            input_port_types = [PortType.from_dict(data_i) for data_i in data["inputPortTypes"]]
            output_ports = int(data["outputPorts"])
            output_port_types = [PortType.from_dict(data_o) for data_o in data["outputPortTypes"]]
            block_library = str(data["blockLibrary"])
            block_type = str(data["blockType"])
        except (TypeError, ValueError) as e:
            raise ValueError(f"Invalid type for one of the fields: {e}")

        raw_props = data["properties"]
        if not isinstance(raw_props, dict):
            raise ValueError("`properties` must be a dictionary")

        parsed_props: Dict[str, Dict[str, Any]] = {}
        for key, entry in raw_props.items():
            if not isinstance(entry, dict) or "type" not in entry or "value" not in entry:
                raise ValueError(f"Property entry for '{key}' must be a dict with 'type' and 'value'")

            ptype = entry.get("type")
            if not isinstance(ptype, str):
                raise ValueError(f"Property type for '{key}' must be a string")

            try:
                evaluate = evaluate_property_to_draw if only_to_draw else evaluate_property
                evaluated = evaluate(entry, parameter_environment_namespace)
            except Exception as e:
                raise ValueError(f"Error evaluating property '{key}', with value {entry['value']!r}: {e}") from e

            parsed_props[key] = {**entry, "type": ptype, "value": evaluated}

        return cls(
            id=block_id,
            label=label,
            input_ports=input_ports,
            input_port_types=input_port_types,
            output_ports=output_ports,
            output_port_types=output_port_types,
            block_library=block_library,
            block_type=block_type,
            properties=parsed_props,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "inputPorts": self.input_ports,
            "inputPortTypes": self.input_port_types,
            "outputPorts": self.output_ports,
            "outputPortTypes": self.output_port_types,
            "blockLibrary": self.block_library,
            "blockType": self.block_type,
            "properties": self.properties,
        }
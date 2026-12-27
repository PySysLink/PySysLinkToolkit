from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Literal
from pysyslink_toolkit.logs import get_logger

log = get_logger("ports")

class FullySupportedSignalValueType(Enum):
    Int = "int"
    Double = "double"
    Bool = "bool"
    ComplexDouble = "complex_double"
    String = "string"
    IntMatrix = "matrix<int>"
    DoubleMatrix = "matrix<double>"
    BoolMatrix = "matrix<bool>"
    ComplexMatrix = "matrix<complex_double>"

class PortCategory(Enum):
    fully_supported_signal_value = "FullySupportedSignalValue"
    enumeration = "Enumeration"
    structure = "Structure"
    pointer_to_object = "PointerToObject"
    other_type = "OtherType"
    inherited = "Inherited"
    unknown = "Unknown"

@dataclass
class PortType:
    port_category: PortCategory = PortCategory.fully_supported_signal_value
    signal_value_type: FullySupportedSignalValueType | None = None
    enumeration_name: str | None = None
    structure_name: str | None = None
    pointing_object_class_name: str | None = None
    other_type_name: str | None = None
    supported_port_types_for_inheritance: list[PortType | Literal["FullySupportedSignalValueType.Any"]] | None = None
    inheritance_group: int = 0 # Ports with the same inheritance group within a block inherit at the same time, their types are the same

    def to_string(self):
        value = "Unknown"
        if self.port_category == PortCategory.fully_supported_signal_value:
            value = f"FullySupportedSignalValue.{self.signal_value_type.value}" if self.signal_value_type else "FullySupportedSignalValueType.Any"
        elif self.port_category == PortCategory.enumeration:
            value = f"Enumeration:{self.enumeration_name}"
        elif self.port_category == PortCategory.structure:
            value = f"Structure:{self.structure_name}"
        elif self.port_category == PortCategory.pointer_to_object:
            value = f"PointerToObject:{self.pointing_object_class_name}"
        elif self.port_category == PortCategory.other_type:
            value = f"OtherType:{self.other_type_name}"
        elif self.port_category == PortCategory.inherited: 
            if self.supported_port_types_for_inheritance is None:
                value = "Inherited:None"
            else:
                supported_types_str = ",".join(
                    [t.to_string() if isinstance(t, PortType) else t for t in self.supported_port_types_for_inheritance]
                )
                value = f"Inherited:[{supported_types_str}]"
        else:
            value = "Unknown"

        return value
    
    def to_dict(self):
        base = {
            "port_category": self.port_category.value,
            "inheritance_group": self.inheritance_group,
        }

        if self.port_category == PortCategory.fully_supported_signal_value:
            base["signal_value_type"] = (
                self.signal_value_type.value if self.signal_value_type else None
            )

        elif self.port_category == PortCategory.enumeration:
            base["enumeration_name"] = self.enumeration_name

        elif self.port_category == PortCategory.structure:
            base["structure_name"] = self.structure_name

        elif self.port_category == PortCategory.pointer_to_object:
            base["pointing_object_class_name"] = self.pointing_object_class_name

        elif self.port_category == PortCategory.other_type:
            base["other_type_name"] = self.other_type_name

        elif self.port_category == PortCategory.inherited: 
            base["supported_port_types_for_inheritance"] = [x.to_dict() if isinstance(x, PortType) else x for x in self.supported_port_types_for_inheritance] if self.supported_port_types_for_inheritance else None
        
        log.debug("PortType to_dict output: %s", base)
        return base
    
    @classmethod
    def from_dict(cls, data: dict):
        return cls(
            port_category=PortCategory(data.get("port_category")),
            signal_value_type=FullySupportedSignalValueType(data.get("signal_value_type")) if data.get("signal_value_type") else None,
            enumeration_name=data.get("enumeration_name"),
            structure_name=data.get("structure_name"),
            pointing_object_class_name=data.get("pointing_object_class_name"),
            other_type_name=data.get("other_type_name"),
            supported_port_types_for_inheritance=[
                PortType.from_dict(sub_data) if isinstance(sub_data, dict) else sub_data for sub_data in data.get("supported_port_types_for_inheritance", [])
            ] if data.get("supported_port_types_for_inheritance") else None,
            inheritance_group=data.get("inheritance_group", 0)
        )

@dataclass
class PortTypeConfig:
    port_category: str = "FullySupportedSignalValue"

    signal_value_type: str | None = None
    signal_value_type_expression: str | None = None # Python expression with the configuration values, instead of signal_value_type
    enumeration_name: str | None = None
    structure_name: str | None = None
    pointing_object_class_name: str | None = None
    other_type_name: str | None = None
    supported_port_types_for_inheritance: list[PortTypeConfig | Literal["FullySupportedSignalValueType.Any"]] | None = None

    inheritance_group: int = 0

    configuration_value: str | None = None



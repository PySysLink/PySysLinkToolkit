from typing import Any, Tuple

import numpy as np

_STRING_TYPES = {"string", "code", "multiline", "expression", "enum", "file", "directory", "color"}


def _as_bool(value: Any) -> bool:
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1"}:
            return True
        if normalized in {"false", "0"}:
            return False
    raise ValueError(f"Expected a boolean value, got {value!r}")


def _as_text_of_matrix(value: Any) -> str:
    """A number is a 1x1 matrix, and a list of numbers a matrix with one row."""
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, (int, float, complex, np.generic)):
        value = [[value]]
    elif isinstance(value, (list, tuple)):
        rows = [row.tolist() if isinstance(row, np.ndarray) else row for row in value]
        value = [list(row) for row in rows] if rows and all(isinstance(row, (list, tuple)) for row in rows) else [rows]
    else:
        return str(value)
    return str([[element.item() if isinstance(element, np.generic) else element for element in row] for row in value])


def _convert(value: Any, property_type: str) -> Tuple[str, Any]:
    if property_type in {"double", "float"}:
        return "double", float(value)
    if property_type == "int":
        if isinstance(value, (float, np.floating)) and not float(value).is_integer():
            raise ValueError("it is not an integer")
        return "int", int(value)
    if property_type == "bool":
        return "bool", _as_bool(value)
    if property_type in _STRING_TYPES:
        return "string", str(value)
    if property_type == "complex_double":
        return "complex_double", str(complex(value))
    if property_type.startswith("matrix<") and not property_type.endswith("[]"):
        return property_type, _as_text_of_matrix(value)

    is_vector = property_type.startswith("vector<") and property_type.endswith(">")
    if property_type.endswith("[]") or is_vector:
        if isinstance(value, np.ndarray):
            value = value.tolist()
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"Expected a list for property type {property_type}")
        element_type = property_type[len("vector<"):-1] if is_vector else property_type[:-2]
        # Also when there are no elements, to know their type
        low_level_type = {"float": "double"}.get(element_type, element_type)
        if low_level_type not in {"double", "int", "bool", "complex_double"} and not low_level_type.startswith("matrix<"):
            return "vector<string>", [str(element) for element in value]
        return f"vector<{low_level_type}>", [_convert(element, low_level_type)[1] for element in value]

    return "string", value


def convert_property(name: str, property_type: str, value: Any) -> Tuple[str, Any]:
    """Name and value of a property in the low level system: ("Gain[double]", 2.0) for ("Gain", "double", 2)."""
    try:
        low_level_type, low_level_value = _convert(value, property_type)
    except Exception as e:
        raise ValueError(f"Error converting type of property {name} to type {property_type}, value {value}: {e}") from e
    return f"{name}[{low_level_type}]", low_level_value
